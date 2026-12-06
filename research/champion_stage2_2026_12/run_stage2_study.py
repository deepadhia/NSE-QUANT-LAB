"""Stage 2 Combined Champion Improvement Research Runner (`champion_stage2_2026_12`).

Executes strictly within Stage 2 bounds (no production edits, no Stage 3 portfolio optimization):
1. §4 Targeted Stage 1 evidence corrections (A-E) reusing Stage 1 ledgers + Track 3 cached outcomes
2. §5 Track A: Static RS252 (`R2`) vs Native (`R0`) vs Unnormalized Blended (`R1`) across `A1` & `A2`, `2022-2026` & `2007-2021`
3. §6 Track B: Isolated paired exit hysteresis (`E0`, `E1`, `E2`) & re-entry screen across `2022-2026` & `2007-2021`
4. §7 Track C: Bull-regime weekly vacant-slot redeployment diagnostic (`CAP_100K` & `CAP_50K`, `2022-2026` & `2007-2021`)
5. §8 Independent track decision gates & manifest (`SHA-256`)
"""
from __future__ import annotations

import dataclasses
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
import pandas as pd

STUDY_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDY_DIR.parents[1]
S1_DIR = REPO_ROOT / "research" / "champion_winner_attribution_2026_12"
EL_DIR = REPO_ROOT / "research" / "emerging_leadership_2026_12"
for p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(STUDY_DIR), str(S1_DIR), str(EL_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.engine import BacktestEngine
from nse_quant_lab.execution import is_locked_down
from nse_quant_lab.fees import calc_buy_fees_exact
from nse_quant_lab.price_basis import adjustment_factor, apply_share_action, nominal_price
from nse_quant_lab.strategies.trend_momentum_pit import (
    ENTRY_EMA_BUFFER,
    MIN_ADT,
    MIN_HISTORY,
    MIN_PRICE,
    TrendMomentumPITStrategy,
)
from evaluate_signals import V2_PANEL, load_benchmark_close, sha256_file
from research.eval_v2.horizons import attach_exact_outcomes_v2
from research.eval_v2.multibagger import extract_multibagger_episodes_v2

import attribution_core as ac
import stage2_core as s2

OUT_DIR = REPO_ROOT / "results" / "research" / "champion_stage2_2026_12"
S1_OUT = REPO_ROOT / "results" / "research" / "champion_winner_attribution_2026_12"
T3_PREP = REPO_ROOT / "results" / "research" / "rs_line_leadership_2026_12" / "phase1_2022_2026" / "_prepared"
S1_PRE_CHECKLIST_SHA256 = "5b2c03ef484c80b556691c5524047d9273b3d3f753137c7f7a5955272a2fb87e"

PROD_FILES: Tuple[str, ...] = (
    "src/nse_quant_lab/strategies/trend_momentum_pit.py",
    "src/nse_quant_lab/indicators.py",
    "src/nse_quant_lab/engine.py",
    "src/nse_quant_lab/config.py",
    "src/nse_quant_lab/execution.py",
    "src/nse_quant_lab/cost_model.py",
    "src/nse_quant_lab/fees.py",
    "src/nse_quant_lab/price_basis.py",
    "src/nse_quant_lab/tax_india.py",
    "scripts/manage_strategy.py",
)


def _base_cfg(capital: float = 100_000.0) -> BacktestConfig:
    return BacktestConfig(
        initial_capital=float(capital),
        portfolio_size=15,
        max_open_positions=15,
        rebalance_hold_rank_buffer=1500,
        execution_approach="APPROACH_3",
        unaffordable_policy="TRY_NEXT",
        limit_cap_pct=0.02,
        fees_buffer_pct=0.0020,
        max_volume_participation_pct=0.10,
        slippage_pct=0.0010,
        min_turnover_50d=0.0,
        min_price=0.0,
        enforce_pit_universe=False,
        pit_top_n_liquidity=0,
        deduct_annual_tax=True,
        tax_model="india_fy",
        brokerage_per_order=0.0,
        dp_charge_sell=14.75,
        missing_held_bar_policy="write_off",
        fractional_entitlement_policy="floor_no_cash",
        unverified_share_action_policy="accept_factor",
    )


def _reconstruct_from_exec_ledger(
    exec_df: pd.DataFrame,
    universe_ind: Dict[str, pd.DataFrame],
    exchange_dates: Sequence[pd.Timestamp],
    initial_capital: float,
    cfg: BacktestConfig,
) -> Dict[str, Any]:
    """Deterministically reconstruct closed trades, entry positions, open positions, and daily states from execution_ledger."""
    ex = exec_df.sort_values("exec_id").copy()
    ex["date_ts"] = pd.to_datetime(ex["date"])

    # Build chronological open/closed position tracker walking exchange dates
    ex_by_dt: Dict[pd.Timestamp, List[Dict[str, Any]]] = {}
    for r in ex.to_dict("records"):
        ex_by_dt.setdefault(pd.Timestamp(r["date_ts"]), []).append(r)

    cash = float(initial_capital)
    open_pos: Dict[str, Dict[str, Any]] = {}
    all_entries: List[Dict[str, Any]] = []
    closed_trades: List[Dict[str, Any]] = []
    daily_states: List[Dict[str, Any]] = []
    miss_pol = getattr(cfg, "missing_held_bar_policy", "write_off")

    for dt in exchange_dates:
        # 1. Morning corporate action adjustment for still-held names (matching engine STEP 0)
        for sym in sorted(open_pos):
            df_s = universe_ind.get(sym)
            today_r = df_s.loc[df_s["date"] == dt] if df_s is not None else None
            if df_s is not None and not today_r.empty:
                apply_share_action(open_pos[sym], today_r.iloc[0], dt, "floor_no_cash", "ignore")

        # 2. Apply BUY/SELL executions on dt in exact exec_id order
        for r in ex_by_dt.get(dt, []):
            sym = str(r["symbol"])
            act = str(r["action"])
            sh = int(r["shares"])
            if act == "SELL" and sym in open_pos:
                pos = open_pos.pop(sym)
                cash += float(r["net_cash"])
                closed_trades.append({
                    "symbol": sym,
                    "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                    "entry_price": pos["entry_raw_price"],
                    "entry_fill_price": pos["entry_fill_price"],
                    "exit_date": dt.strftime("%Y-%m-%d"),
                    "exit_price": float(r["raw_price"]),
                    "exit_fill_price": float(r["fill_price"]),
                    "shares": sh,
                    "hold_days": (dt - pos["entry_date"]).days,
                    "net_pnl": float(r["net_cash"]) - pos["total_entry_outlay"],
                    "exit_reason": f"RESEARCH_{miss_pol.upper()}_DATA_ENDED" if float(r["raw_price"]) == 0.0 else "SELL_FILLED",
                })
            elif act == "BUY":
                cash += float(r["net_cash"])  # net_cash is negative outlay
                outlay = -float(r["net_cash"])
                slipped_val = sh * float(r["fill_price"])
                buy_fees = calc_buy_fees_exact(slipped_val, dt, cfg)
                df_s = universe_ind.get(sym)
                day_r = df_s.loc[df_s["date"] == dt].iloc[0]
                pos_obj = {
                    "symbol": sym, "shares": sh, "entry_date": dt,
                    "entry_raw_price": float(r["raw_price"]),
                    "entry_fill_price": float(r["fill_price"]),
                    "total_entry_outlay": outlay,
                    "buy_fees": buy_fees,
                    "entry_slip_loss": float(r["slippage"]),
                    "price_adjustment_factor": adjustment_factor(day_r),
                    "tax_lots": [{"shares": sh, "entry_date": dt, "outlay": outlay, "buy_stt": buy_fees["stt"]}],
                }
                open_pos[sym] = pos_obj
                all_entries.append(dict(pos_obj))

        # 3. EOD MTM
        h_val = 0.0
        for sym, pos in open_pos.items():
            df_s = universe_ind.get(sym)
            if df_s is not None:
                sub = df_s[df_s["date"] <= dt]
                c_px = nominal_price(sub.iloc[-1]) if not sub.empty else pos["entry_raw_price"]
            else:
                c_px = pos["entry_raw_price"]
            h_val += pos["shares"] * c_px
        daily_states.append({
            "date": dt,
            "cash": cash,
            "holdings_val": h_val,
            "nav": cash + h_val,
            "open_positions": len(open_pos),
            "held_symbols": set(open_pos.keys()),
        })

    return {
        "trades_df": pd.DataFrame(closed_trades),
        "all_entries": all_entries,
        "open_positions_end": open_pos,
        "daily_states": pd.DataFrame(daily_states),
    }


def _run_stage1_corrections(
    universe_ind: Dict[str, pd.DataFrame],
    bench: pd.Series,
    bench_sma200: pd.Series,
    f3: pd.DataFrame,
    o3: pd.DataFrame,
    ex_dates_22_26: np.ndarray,
    recon_100k: Dict[str, Any],
    recon_50k: Dict[str, Any],
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run Section 4 A-E Stage 1 corrections reusing saved ledgers & Track 3 cached episodes."""
    cand_all = pd.read_csv(S1_OUT / "decision_candidate_ledger.csv.gz")
    ep_s1 = pd.read_csv(S1_OUT / "episode_attribution.csv.gz")

    elig10 = f3[(f3["date"] >= "2022-01-01") & (f3["base_elig"] == True) & (f3["adt50m"] >= 1.0e8)]
    m_out = elig10.merge(o3.drop(columns=["sess_idx"]), on=["symbol", "date"], how="inner")
    sess_to_date = f3[["sess_idx", "date"]].drop_duplicates().set_index("sess_idx")["date"].to_dict()
    date_to_sess = {pd.Timestamp(v): int(k) for k, v in sess_to_date.items()}
    gt_252 = extract_multibagger_episodes_v2(m_out, target_mult=2.0, horizon=252, min_spacing_sessions=252, sess_to_date=sess_to_date)

    # Reconstruct decision_df cleanly from cand_all for both CAP_100K & CAP_50K
    corr_rows_all: List[Dict[str, Any]] = []
    ep_corr_parts: List[pd.DataFrame] = []
    exit_per_trade_parts: List[pd.DataFrame] = []

    for cap_lbl, rcn in (("CAP_100K_bounded_write_off", recon_100k), ("CAP_50K_bounded_write_off", recon_50k)):
        c_sub = cand_all[cand_all["replay"] == cap_lbl].copy()
        c_sub["decision_date"] = pd.to_datetime(c_sub["decision_date"])
        dec_sub = (
            c_sub[["decision_date", "is_catchup", "is_bear", "open_slots_before_buys"]]
            .drop_duplicates("decision_date")
            .rename(columns={"open_slots_before_buys": "open_slots"})
        )
        ep_c = s2.build_corrected_stage1_episode_attribution(
            gt_episodes=gt_252, cand_df=c_sub, dec_df=dec_sub,
            trades_df=rcn["trades_df"], open_positions_end=rcn["open_positions_end"],
            universe_raw=universe_ind, date_to_sess=date_to_sess,
        )
        ep_c["replay"] = cap_lbl
        ep_corr_parts.append(ep_c)

        vc = ep_c["corrected_bucket"].value_counts()
        assert int(vc.sum()) == len(gt_252), f"{cap_lbl} corrected count mismatch: {vc.sum()}"
        for bkt in s2.CORRECTED_BUCKET_ORDER:
            sub_b = ep_c[ep_c["corrected_bucket"] == bkt]
            corr_rows_all.append({
                "section": "4A_4B_CORRECTED_BLOCKERS_CAP_" + ("100K" if "100K" in cap_lbl else "50K"),
                "metric": bkt,
                "count_or_value": int(vc.get(bkt, 0)),
                "pct_or_secondary": round(100.0 * int(vc.get(bkt, 0)) / len(gt_252), 2),
                "detail": (
                    f"unique_iss={sub_b['symbol'].nunique() if not sub_b.empty else 0}, "
                    f"beyond_h_n={int(sub_b['exited_beyond_horizon'].sum()) if not sub_b.empty else 0}, "
                    f"med_in_h_pk={round(float(sub_b['in_horizon_peak_mult'].median()), 2) if (not sub_b.empty and sub_b['in_horizon_peak_mult'].notna().any()) else 'NA'}"
                ),
            })

        # §4C Exchange-session exit observability + open re-entry
        gt_syms = set(gt_252["symbol"].astype(str).unique())
        pt_ex = s2.build_exchange_exit_observability(
            trades_df=rcn["trades_df"], open_positions_end=rcn["open_positions_end"],
            universe_raw=universe_ind, exchange_dates=ex_dates_22_26,
            horizons=(20, 60, 126, 252), gt_2x_symbols=gt_syms,
        )
        pt_ex["replay"] = cap_lbl
        exit_per_trade_parts.append(pt_ex)

        for coh_lbl, sub_pt in (
            ("ALL_EXITS", pt_ex),
            ("GT_2X_ISSUER_HINDSIGHT_ONLY", pt_ex[pt_ex["is_gt_2x_issuer_hindsight"] == True]),
        ):
            for H in (20, 60, 126, 252):
                st_c = f"status_{H}d"
                t15_c, t20_c = f"touch_1_5x_{H}d", f"touch_2_0x_{H}d"
                obs_n = int((sub_pt[st_c] == "OBS_COMPLETE").sum())
                cens_n = int(sub_pt[st_c].isin(["RIGHT_CENSORED_NEAR_END", "ENDED_SYMBOL_NO_FUTURE_BARS", "MISSING_BAR_AT_ENDPOINT"]).sum())
                p15_n = int((sub_pt[t15_c] == 1.0).sum())
                p20_n = int((sub_pt[t20_c] == 1.0).sum())
                non_ev_15 = int(((sub_pt[st_c] == "OBS_COMPLETE") & (sub_pt[t15_c] == 0.0)).sum())
                corr_rows_all.append({
                    "section": f"4C_EXIT_OBSERVABILITY_{cap_lbl[:8]}_{coh_lbl}",
                    "metric": f"H{H}D",
                    "count_or_value": obs_n,
                    "pct_or_secondary": cens_n,
                    "detail": f"pos_1_5x={p15_n}, obs_non_event_1_5x={non_ev_15}, pos_2_0x={p20_n}, censored_or_ended={cens_n}, open_reentries={int(sub_pt['reentry_is_open_at_end'].sum())}, total_reentered={int(sub_pt['reentered_any'].sum())}",
                })

    # §4D Daily vs Decision-Date Cadence Audit on CAP_100K scheduled dates
    cfg0 = _base_cfg(100_000.0)
    strat0 = TrendMomentumPITStrategy(config=cfg0, benchmark=bench, use_regime=True)
    dts_22_26 = [pd.Timestamp(d) for d in ex_dates_22_26]
    sched_map_22_26 = strat0.get_rebalance_schedule(dts_22_26, pd.Timestamp("2022-01-01"), pd.Timestamp("2026-10-30"), cfg0)
    cad_df = s2.build_daily_vs_scheduled_cadence_audit(
        gt_episodes=gt_252, universe_ind=universe_ind, bench=bench, bench_sma200=bench_sma200,
        sched_dates=sorted(set(sched_map_22_26.values())), date_to_sess=date_to_sess,
    )
    for m_col, desc in (
        ("daily_liq_elig", "Episodes with >=1 daily liq/px/hist pass pre-target"),
        ("daily_tech_elig", "Episodes with >=1 daily 1.03xEMA+ST pass pre-target"),
        ("sched_any_elig", "Episodes eligible on >=1 scheduled decision date (any regime)"),
        ("sched_bull_elig", "Episodes eligible on >=1 Bull scheduled decision date"),
        ("daily_first_elig_before_sched", "Episodes qualifying on daily close strictly earlier than 1st Bull scheduled date"),
    ):
        cnt = int(cad_df[m_col].sum())
        corr_rows_all.append({
            "section": "4D_DAILY_VS_CADENCE_ELIGIBILITY",
            "metric": m_col,
            "count_or_value": cnt,
            "pct_or_secondary": round(100.0 * cnt / len(gt_252), 2),
            "detail": f"{desc}; bear_tech_eps={int((cad_df['daily_tech_bear_days'] > 0).sum())}, med_wait_daily_to_bull_sched_sess={round(float(cad_df['wait_daily_tech_to_sched_bull_sess'].dropna().median()), 1)}",
        })

    # §4E Provenance summary rows
    for pf in PROD_FILES:
        corr_rows_all.append({
            "section": "4E_PROVENANCE_PROD_HASH",
            "metric": pf,
            "count_or_value": 1,
            "pct_or_secondary": 0.0,
            "detail": f"sha256={sha256_file(REPO_ROOT / pf)}",
        })
    s1_chk_now = sha256_file(S1_DIR / "RESEARCH_COVERAGE_CHECKLIST.md")
    corr_rows_all.append({
        "section": "4E_PROVENANCE_CHECKLIST_DELTA",
        "metric": "S1_RESEARCH_COVERAGE_CHECKLIST_MD",
        "count_or_value": 1,
        "pct_or_secondary": 0.0,
        "detail": f"pre_run={S1_PRE_CHECKLIST_SHA256} -> final_verified={s1_chk_now}",
    })

    return (
        pd.DataFrame(corr_rows_all),
        pd.concat(ep_corr_parts, ignore_index=True),
        pd.concat(exit_per_trade_parts, ignore_index=True),
    )


def _build_track_a_pools_and_features(
    universe_ind: Dict[str, pd.DataFrame],
    bench: pd.Series,
    bench_sma200: pd.Series,
    sched_dates: Sequence[pd.Timestamp],
    date_to_sess: Dict[pd.Timestamp, int],
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Build causal A1 (Broad EQ close > SMA200) and A2 (TM Native Bull) pools across exact scheduled dates."""
    sched_set = {pd.Timestamp(d) for d in sched_dates}
    eq_rows_on_sched: List[pd.DataFrame] = []

    for sym, df in universe_ind.items():
        if df.empty:
            continue
        m_dt = pd.to_datetime(df["date"]).isin(sched_set)
        if not m_dt.any():
            continue
        c = pd.to_numeric(df["close"], errors="coerce")
        sma200 = c.rolling(200, min_periods=200).mean()
        ret_252 = c / c.shift(252) - 1.0
        raw_6m = pd.to_numeric(df["raw_mom_6m"], errors="coerce")
        mom_12m = c / c.shift(252) - 1.0
        unnorm_blended = 0.5 * raw_6m + 0.5 * mom_12m.fillna(raw_6m)

        sub = df.loc[m_dt, ["date", "series", "close", "raw_close", "ema100", "supertrend_dir", "mom_6m", "adt50m", "hist_n"]].copy()
        sub["symbol"] = sym
        sub["date"] = pd.to_datetime(sub["date"])
        sub["sma200"] = sma200.loc[m_dt].values
        sub["ret_252"] = ret_252.loc[m_dt].values
        sub["r0_score"] = pd.to_numeric(sub["mom_6m"], errors="coerce")
        sub["r1_score"] = unnorm_blended.loc[m_dt].values
        sub["ext_ema100_pct"] = ((sub["close"] / sub["ema100"]) - 1.0) * 100.0
        eq_rows_on_sched.append(sub)

    snap = pd.concat(eq_rows_on_sched, ignore_index=True)
    snap["sess_idx"] = snap["date"].map(date_to_sess)
    # Cross-sectional RS252 percentile rank (0..100) across Broad EQ with hist_n >= 253
    rs_mask = (snap["series"].astype(str) == "EQ") & (snap["hist_n"] >= 253) & snap["ret_252"].notna()
    snap["r2_score"] = np.nan
    if rs_mask.any():
        snap.loc[rs_mask, "r2_score"] = snap.loc[rs_mask].groupby("date")["ret_252"].rank(pct=True, method="average") * 100.0

    # Benchmark regime tag per scheduled date
    snap["is_bull_bench"] = [
        bool(pd.notna(bench.get(d, np.nan)) and pd.notna(bench_sma200.get(d, np.nan)) and float(bench.get(d)) >= float(bench_sma200.get(d)))
        for d in snap["date"]
    ]
    raw_px = snap["raw_close"].fillna(snap["close"]).astype(float)

    # Universe A1: Broad EQ close > SMA200, nominal >= 20, hist_n >= 253
    a1_base = (snap["series"].astype(str) == "EQ") & (raw_px >= 20.0) & (snap["hist_n"] >= 253) & (snap["close"] > snap["sma200"])
    a1_df = snap[a1_base & (snap["adt50m"] >= 3.0e7)].copy()

    # Universe A2: Exact native TrendMomentumPIT Bull new-entry candidate pool
    a2_base = (
        snap["is_bull_bench"]
        & (snap["series"].astype(str) == "EQ")
        & (snap["adt50m"] >= MIN_ADT)
        & (raw_px >= MIN_PRICE)
        & (snap["hist_n"] >= MIN_HISTORY)
        & (snap["close"] >= ENTRY_EMA_BUFFER * snap["ema100"])
        & (snap["supertrend_dir"] == 1)
        & snap["r0_score"].notna()
    )
    a2_df = snap[a2_base].copy()
    return a1_df, a2_df


def _summarize_track_b_exit_modes(exit_df: pd.DataFrame, era_label: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    e0 = exit_df[exit_df["exit_mode"] == "E0_NATIVE"].set_index("pos_id")
    for mode in ("E0_NATIVE", "E1_TWO_CLOSE_EMA100", "E2_THREE_PCT_EMA100"):
        sub = exit_df[exit_df["exit_mode"] == mode].set_index("pos_id")
        if sub.empty:
            continue
        delta_pnl = sub["net_pnl"] - e0["net_pnl"]
        delta_hold = sub["hold_days"] - e0["hold_days"]
        e0_loss_mask = e0["net_pnl"] <= 0
        e0_win_mask = e0["net_pnl"] > 0

        iss_sum = sub.groupby("symbol")["net_pnl"].sum().sort_values(ascending=False)
        tot_pnl = float(sub["net_pnl"].sum())
        ex1 = float(iss_sum.iloc[1:].sum()) if len(iss_sum) > 1 else 0.0
        ex3 = float(iss_sum.iloc[3:].sum()) if len(iss_sum) > 3 else 0.0
        ex5 = float(iss_sum.iloc[5:].sum()) if len(iss_sum) > 5 else 0.0
        top3_sh = round(100.0 * float(iss_sum.iloc[:3].sum()) / tot_pnl, 2) if (len(iss_sum) >= 3 and tot_pnl > 0) else np.nan
        # Avoided E0 whipsaws: E0 exited <= +5% or stopped, alternative retained & improved by > +₹200 (+5%)
        whip_avoided = int(((e0["exit_date"] != sub["exit_date"]) & (delta_pnl > 0.0)).sum())
        whip_changed = int((e0["exit_date"] != sub["exit_date"]).sum())

        rows.append({
            "era": era_label,
            "exit_mode": mode,
            "positions_n": int(len(sub)),
            "unique_issuers": int(sub["symbol"].nunique()),
            "win_pct": round(float((sub["net_pnl"] > 0).mean() * 100.0), 2),
            "total_net_pnl": round(tot_pnl, 2),
            "delta_pnl_vs_e0": round(float(delta_pnl.sum()), 2),
            "delta_pnl_on_e0_winners": round(float(delta_pnl.loc[e0_win_mask].sum()), 2),
            "delta_pnl_on_e0_losers_amp": round(float(delta_pnl.loc[e0_loss_mask].sum()), 2),
            "mean_ret_pct": round(float(sub["ret_pct"].dropna().mean()), 2),
            "med_hold_days": round(float(sub["hold_days"].median()), 1),
            "med_extra_hold_days_vs_e0": round(float(delta_hold.median()), 1),
            "mean_in_trade_max_dd_pct": round(float(sub["in_trade_max_dd_pct"].mean()), 2),
            "p10_in_trade_max_dd_pct": round(float(sub["in_trade_max_dd_pct"].quantile(0.10)), 2),
            "delayed_exit_n": whip_changed,
            "improved_delayed_n": whip_avoided,
            "top3_issuer_share_pct": top3_sh,
            "ex_top1_pnl": round(ex1, 2),
            "ex_top3_pnl": round(ex3, 2),
            "ex_top5_pnl": round(ex5, 2),
            "scope": "ISOLATED_EXIT_PATH_DIAGNOSTIC_NOT_PORTFOLIO_BACKTEST",
        })
    return rows


def _run_track_b_reentry_screen(
    trades_df: pd.DataFrame,
    universe_ind: Dict[str, pd.DataFrame],
    bench: pd.Series,
    bench_sma200: pd.Series,
    sched_dates: Sequence[pd.Timestamp],
    daily_states: pd.DataFrame,
    open_positions_end: Dict[str, Any],
    exchange_dates: np.ndarray,
    config: BacktestConfig,
    era_label: str,
) -> Tuple[Dict[str, Any], pd.DataFrame]:
    """Screen accelerated post-exit daily re-entry vs native monthly scheduled wait."""
    if trades_df.empty:
        return {}, pd.DataFrame()
    ex_arr = np.sort(np.unique(pd.to_datetime(exchange_dates).to_numpy()))
    sched_set = {pd.Timestamp(d) for d in sched_dates}
    state_map = daily_states.set_index("date").to_dict("index")
    t_sorted = trades_df.copy()
    t_sorted["entry_dt"] = pd.to_datetime(t_sorted["entry_date"])
    t_sorted["exit_dt"] = pd.to_datetime(t_sorted["exit_date"])
    t_sorted = t_sorted.sort_values(["symbol", "entry_dt"]).reset_index(drop=True)

    # Next actual entry per closed trade (closed OR open at end)
    next_act: Dict[int, Optional[pd.Timestamp]] = {}
    for sym, grp in t_sorted.groupby("symbol", sort=False):
        idxs = grp.index.tolist()
        op_d = pd.Timestamp(open_positions_end[sym]["entry_date"]) if sym in open_positions_end else None
        for p_i, r_i in enumerate(idxs):
            if p_i + 1 < len(idxs):
                next_act[r_i] = pd.Timestamp(t_sorted.loc[idxs[p_i + 1], "entry_dt"])
            elif op_d is not None and op_d > pd.Timestamp(t_sorted.loc[r_i, "exit_dt"]):
                next_act[r_i] = op_d
            else:
                next_act[r_i] = None

    rows: List[Dict[str, Any]] = []
    end_dt = pd.Timestamp(ex_arr[-1])
    for r_i, tr in t_sorted.iterrows():
        sym = str(tr["symbol"])
        ex_dt = pd.Timestamp(tr["exit_dt"])
        if "DATA_ENDED" in str(tr.get("exit_reason", "")):
            continue
        df_s = universe_ind.get(sym)
        if df_s is None or df_s.empty:
            continue

        after = df_s[(df_s["date"] > ex_dt) & (df_s["date"] <= end_dt)].sort_values("date").reset_index(drop=True)
        if after.empty:
            continue

        px_col = after["raw_close"] if "raw_close" in after.columns else after["close"]
        bull_v = np.array([
            bool(pd.notna(bench.get(pd.Timestamp(d), np.nan)) and pd.notna(bench_sma200.get(pd.Timestamp(d), np.nan)) and float(bench.get(pd.Timestamp(d))) >= float(bench_sma200.get(pd.Timestamp(d))))
            for d in after["date"]
        ], dtype=bool)
        elig_v = (
            bull_v
            & (after["series"].astype(str) == "EQ").to_numpy(bool)
            & (pd.to_numeric(after["adt50m"], errors="coerce").to_numpy(float) >= MIN_ADT)
            & (pd.to_numeric(px_col, errors="coerce").to_numpy(float) >= MIN_PRICE)
            & (pd.to_numeric(after["hist_n"], errors="coerce").to_numpy(float) >= MIN_HISTORY)
            & (pd.to_numeric(after["close"], errors="coerce").to_numpy(float) >= ENTRY_EMA_BUFFER * pd.to_numeric(after["ema100"], errors="coerce").to_numpy(float))
            & (pd.to_numeric(after["supertrend_dir"], errors="coerce").to_numpy(int) == 1)
            & pd.to_numeric(after["mom_6m"], errors="coerce").notna().to_numpy(bool)
        )
        d_re_tech = pd.Timestamp(after.loc[elig_v, "date"].iloc[0]) if elig_v.any() else pd.NaT
        sched_m = elig_v & after["date"].isin(sched_set).to_numpy(bool)
        d_re_sched = pd.Timestamp(after.loc[sched_m, "date"].iloc[0]) if sched_m.any() else pd.NaT

        # Conditional forward return of entering at open after d_re_tech (with 0.2% 2-sided slippage)
        accel_60 = accel_126 = accel_252 = np.nan
        wait_sess = np.nan
        accel_faster = False
        slots_at_tech = np.nan
        if pd.notna(d_re_tech):
            t_idx = int(np.searchsorted(ex_arr, np.datetime64(d_re_tech)))
            if pd.notna(d_re_sched):
                wait_sess = float(int(np.searchsorted(ex_arr, np.datetime64(d_re_sched))) - t_idx)
                accel_faster = bool(wait_sess > 0)
            st_tech = state_map.get(d_re_tech)
            if st_tech:
                slots_at_tech = max(0, int(config.portfolio_size) - int(st_tech["open_positions"]))

            k_tech = int(after.index[after["date"] == d_re_tech][0])
            if k_tech + 1 < len(after):
                ent_open = float(after.loc[k_tech + 1, "open"])
                if ent_open > 0:
                    fill_in = ent_open * 1.002
                    g_ent = t_idx + 1
                    for H, holder in ((60, "60"), (126, "126"), (252, "252")):
                        if g_ent + H < len(ex_arr):
                            tgt_d = pd.Timestamp(ex_arr[g_ent + H])
                            m_e = after["date"] == tgt_d
                            if m_e.any():
                                r_v = round(((float(after.loc[m_e, "close"].iloc[0]) * 0.998) / fill_in - 1.0) * 100.0, 2)
                                if H == 60: accel_60 = r_v
                                elif H == 126: accel_126 = r_v
                                else: accel_252 = r_v

        act_re = next_act.get(r_i)
        rows.append({
            "era": era_label,
            "symbol": sym,
            "exit_date": ex_dt,
            "d_re_tech": d_re_tech,
            "d_re_sched": d_re_sched,
            "wait_tech_to_sched_sess": wait_sess,
            "accel_available_sooner": accel_faster,
            "vacant_slots_at_d_re_tech": slots_at_tech,
            "actual_reentered": act_re is not None,
            "actual_reentry_date": act_re if act_re is not None else pd.NaT,
            "accel_60d_pct": accel_60,
            "accel_126d_pct": accel_126,
            "accel_252d_pct": accel_252,
        })

    df_out = pd.DataFrame(rows)
    if df_out.empty:
        return {}, df_out
    sub_acc = df_out[df_out["accel_available_sooner"] == True]
    sub_vac = sub_acc[sub_acc["vacant_slots_at_d_re_tech"] > 0]
    a60 = sub_acc["accel_60d_pct"].dropna()
    a126 = sub_acc["accel_126d_pct"].dropna()
    a252 = sub_acc["accel_252d_pct"].dropna()
    v252 = sub_vac["accel_252d_pct"].dropna()
    summary = {
        "era": era_label,
        "exits_evaluated_n": int(len(df_out)),
        "requalified_daily_tech_n": int(df_out["d_re_tech"].notna().sum()),
        "requalified_sched_bull_n": int(df_out["d_re_sched"].notna().sum()),
        "actual_reentered_n": int(df_out["actual_reentered"].sum()),
        "accel_sooner_than_sched_n": int(len(sub_acc)),
        "med_wait_sess_saved": round(float(sub_acc["wait_tech_to_sched_sess"].median()), 1) if not sub_acc.empty else np.nan,
        "accel_with_vacant_slot_n": int(len(sub_vac)),
        "accel_60d_obs_n": int(len(a60)),
        "accel_60d_mean_pct": round(float(a60.mean()), 2) if len(a60) else np.nan,
        "accel_126d_mean_pct": round(float(a126.mean()), 2) if len(a126) else np.nan,
        "accel_252d_obs_n": int(len(a252)),
        "accel_252d_mean_pct": round(float(a252.mean()), 2) if len(a252) else np.nan,
        "accel_252d_win_pct": round(float((a252 > 0).mean() * 100.0), 2) if len(a252) else np.nan,
        "accel_vacant_252d_mean_pct": round(float(v252.mean()), 2) if len(v252) else np.nan,
    }
    return summary, df_out


def _decide_stage2_gates(
    tr_a_22_26: pd.DataFrame,
    tr_a_22_26_ded: pd.DataFrame,
    tr_a_hist: pd.DataFrame,
    tr_b_ex: pd.DataFrame,
    tr_b_re: pd.DataFrame,
    tr_c: pd.DataFrame,
) -> pd.DataFrame:
    """Apply Stage 2 PROTOCOL.md §6 objective decision criteria cleanly across Tracks A, B, C."""
    rows: List[Dict[str, Any]] = []

    # Track A: compare R1 and R2 against R0 on A2_TM_NATIVE_BULL K=15 H=252 & A1_10CR_BULL K=15
    for sc in ("R1", "R2"):
        r0_22 = tr_a_22_26[(tr_a_22_26["universe"] == "A2_TM_NATIVE_BULL") & (tr_a_22_26["cohort"] == "COMMON_VALID_SCORE") & (tr_a_22_26["budget_k"] == 15) & (tr_a_22_26["horizon_d"] == 252) & (tr_a_22_26["score"] == "R0")].iloc[0]
        sc_22 = tr_a_22_26[(tr_a_22_26["universe"] == "A2_TM_NATIVE_BULL") & (tr_a_22_26["cohort"] == "COMMON_VALID_SCORE") & (tr_a_22_26["budget_k"] == 15) & (tr_a_22_26["horizon_d"] == 252) & (tr_a_22_26["score"] == sc)].iloc[0]
        r0_d = tr_a_22_26_ded[(tr_a_22_26_ded["universe"] == "A2_TM_NATIVE_BULL") & (tr_a_22_26_ded["cohort"] == "COMMON_VALID_SCORE") & (tr_a_22_26_ded["budget_k"] == 15) & (tr_a_22_26_ded["horizon_d"] == 252) & (tr_a_22_26_ded["score"] == "R0")].iloc[0]
        sc_d = tr_a_22_26_ded[(tr_a_22_26_ded["universe"] == "A2_TM_NATIVE_BULL") & (tr_a_22_26_ded["cohort"] == "COMMON_VALID_SCORE") & (tr_a_22_26_ded["budget_k"] == 15) & (tr_a_22_26_ded["horizon_d"] == 252) & (tr_a_22_26_ded["score"] == sc)].iloc[0]

        h_sub = tr_a_hist[(tr_a_hist["universe"] == "A2_TM_NATIVE_BULL") & (tr_a_hist["cohort"] == "COMMON_VALID_SCORE") & (tr_a_hist["budget_k"] == 15) & (tr_a_hist["horizon_d"] == 252)]
        h_r0_m = h_sub[h_sub["score"] == "R0"].set_index("era")["full_budget_mean_wo_pct"].to_dict()
        h_sc_m = h_sub[h_sub["score"] == sc].set_index("era")["full_budget_mean_wo_pct"].to_dict()

        diff_22 = float(sc_22["full_budget_mean_wo_pct"] - r0_22["full_budget_mean_wo_pct"])
        diff_ex3_22 = float(sc_d["ex_top3_issuer_mean_pct"] - r0_d["ex_top3_issuer_mean_pct"])
        diff_dev = float(h_sc_m.get("DEV_2007_2015", np.nan) - h_r0_m.get("DEV_2007_2015", np.nan))
        diff_val = float(h_sc_m.get("VAL_2016_2021", np.nan) - h_r0_m.get("VAL_2016_2021", np.nan))

        passes_all_eras = (diff_22 > 0.5) and (diff_ex3_22 > 0.0) and (diff_dev > 0.0) and (diff_val > 0.0)
        verdict = "LIMITED GO" if ((diff_22 > 0.5 or diff_val > 0.5) and diff_ex3_22 > 0.0 and not passes_all_eras) else ("GO" if passes_all_eras else "NO GO")
        rows.append({
            "track": "TRACK_A_RANKING",
            "candidate": f"{sc}_VS_R0_A2_K15",
            "verdict": verdict,
            "stage3_priority": "CANDIDATE" if verdict == "GO" else ("NON_ADVANCING" if verdict == "LIMITED GO" else "REJECTED"),
            "diff_2022_26_252d_pp": round(diff_22, 2),
            "diff_ex_top3_252d_pp": round(diff_ex3_22, 2),
            "diff_dev_2007_15_pp": round(diff_dev, 2),
            "diff_val_2016_21_pp": round(diff_val, 2),
            "notes": f"2022-26 exTop3={sc_d['ex_top3_issuer_mean_pct']:.2f}% vs R0 {r0_d['ex_top3_issuer_mean_pct']:.2f}%; DEV={diff_dev:+.2f}pp, VAL={diff_val:+.2f}pp",
        })

    # Track B: E1 and E2 paired exit hysteresis
    for mode in ("E1_TWO_CLOSE_EMA100", "E2_THREE_PCT_EMA100"):
        e0_22 = tr_b_ex[(tr_b_ex["era"] == "2022_2026_100K_WRITE_OFF") & (tr_b_ex["exit_mode"] == "E0_NATIVE")].iloc[0]
        m_22 = tr_b_ex[(tr_b_ex["era"] == "2022_2026_100K_WRITE_OFF") & (tr_b_ex["exit_mode"] == mode)].iloc[0]
        e0_h = tr_b_ex[(tr_b_ex["era"] == "HIST_2007_2021_100K_WRITE_OFF") & (tr_b_ex["exit_mode"] == "E0_NATIVE")].iloc[0]
        m_h = tr_b_ex[(tr_b_ex["era"] == "HIST_2007_2021_100K_WRITE_OFF") & (tr_b_ex["exit_mode"] == mode)].iloc[0]

        ex3_22_diff = float(m_22["ex_top3_pnl"] - e0_22["ex_top3_pnl"])
        ex3_h_diff = float(m_h["ex_top3_pnl"] - e0_h["ex_top3_pnl"])
        amp_bad = float(m_22["delta_pnl_on_e0_losers_amp"]) + float(m_h["delta_pnl_on_e0_losers_amp"]) < -0.5 * (float(m_22["delta_pnl_on_e0_winners"]) + float(m_h["delta_pnl_on_e0_winners"]))

        passes = (m_22["delta_pnl_vs_e0"] > 0) and (m_h["delta_pnl_vs_e0"] > 0) and (ex3_22_diff > 0) and (ex3_h_diff > 0)
        verdict = "GO" if passes else ("LIMITED GO" if (m_22["delta_pnl_vs_e0"] > 0 and ex3_22_diff > 0) or (m_h["delta_pnl_vs_e0"] > 0 and ex3_h_diff > 0) else "NO GO")
        rows.append({
            "track": "TRACK_B_EXIT",
            "candidate": mode,
            "verdict": verdict,
            "stage3_priority": "CANDIDATE" if verdict in ("GO", "LIMITED GO") else "REJECTED",
            "diff_2022_26_252d_pp": round(float(m_22["delta_pnl_vs_e0"]), 2),
            "diff_ex_top3_252d_pp": round(ex3_22_diff, 2),
            "diff_dev_2007_15_pp": round(float(m_h["delta_pnl_vs_e0"]), 2),
            "diff_val_2016_21_pp": round(ex3_h_diff, 2),
            "notes": f"22-26 dPnL=Rs{m_22['delta_pnl_vs_e0']:+.0f} (exTop3 {ex3_22_diff:+.0f}); 07-21 dPnL=Rs{m_h['delta_pnl_vs_e0']:+.0f} (exTop3 {ex3_h_diff:+.0f}); loser_amp_flag={amp_bad}",
        })

    # Track B: Accelerated Re-Entry
    r22 = tr_b_re[tr_b_re["era"] == "2022_2026_100K_WRITE_OFF"].iloc[0]
    rh = tr_b_re[tr_b_re["era"] == "HIST_2007_2021_100K_WRITE_OFF"].iloc[0]
    re_ok = (float(r22["accel_with_vacant_slot_n"]) >= 10) and (float(r22["accel_vacant_252d_mean_pct"]) > 0) and (float(rh["accel_vacant_252d_mean_pct"]) > 0)
    rows.append({
        "track": "TRACK_B_REENTRY",
        "candidate": "ACCELERATED_TECH_REENTRY",
        "verdict": "LIMITED GO" if re_ok else "NO GO",
        "stage3_priority": "CANDIDATE_3_BOUNDED" if re_ok else "REJECTED",
        "diff_2022_26_252d_pp": float(r22["accel_vacant_252d_mean_pct"]),
        "diff_ex_top3_252d_pp": float(r22["accel_with_vacant_slot_n"]),
        "diff_dev_2007_15_pp": float(rh["accel_vacant_252d_mean_pct"]),
        "diff_val_2016_21_pp": float(rh["accel_with_vacant_slot_n"]),
        "notes": f"22-26 vacant accel n={int(r22['accel_with_vacant_slot_n'])}, 252d={r22['accel_vacant_252d_mean_pct']}%; 07-21 n={int(rh['accel_with_vacant_slot_n'])}, 252d={rh['accel_vacant_252d_mean_pct']}%",
    })

    # Track C: Weekly Bull Vacant-Slot Check
    c100 = tr_c[tr_c["run"] == "2022_2026_CAP_100K"].iloc[0]
    c50 = tr_c[tr_c["run"] == "2022_2026_CAP_50K"].iloc[0]
    ch = tr_c[tr_c["run"] == "2007_2021_CAP_100K"].iloc[0]
    c_pass = (c100["conditional_ex_top3_pnl"] > 0) and (ch["conditional_ex_top3_pnl"] > 0) and (c50["conditional_ex_top3_pnl"] > 0)
    verdict_c = "GO" if c_pass else ("LIMITED GO" if (c100["conditional_ex_top3_pnl"] > 0 and ch["conditional_ex_top3_pnl"] > 0) else "NO GO")
    rows.append({
        "track": "TRACK_C_VACANT_SLOT",
        "candidate": "WEEKLY_BULL_FRIDAY_VACANT_CHECK",
        "verdict": verdict_c,
        "stage3_priority": "CANDIDATE" if verdict_c in ("GO", "LIMITED GO") else "REJECTED",
        "diff_2022_26_252d_pp": float(c100["conditional_total_net_pnl"]),
        "diff_ex_top3_252d_pp": float(c100["conditional_ex_top3_pnl"]),
        "diff_dev_2007_15_pp": float(ch["conditional_total_net_pnl"]),
        "diff_val_2016_21_pp": float(ch["conditional_ex_top3_pnl"]),
        "notes": f"22-26 100K n={c100['weekly_filled_trades_n']} exTop3=Rs{c100['conditional_ex_top3_pnl']:+.0f}; 50K exTop3=Rs{c50['conditional_ex_top3_pnl']:+.0f}; 07-21 exTop3=Rs{ch['conditional_ex_top3_pnl']:+.0f}",
    })
    return pd.DataFrame(rows)


def main() -> None:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    prep_hist_dir = OUT_DIR / "_prepared_hist"
    prep_hist_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading full canonical panel {V2_PANEL} (2006-01-01 .. 2026-10-30)...", flush=True)
    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= pd.Timestamp("2006-01-01")) & (panel["date"] <= pd.Timestamp("2026-10-30"))].sort_values(["symbol", "date"]).reset_index(drop=True)
    universe_raw_all: Dict[str, pd.DataFrame] = {
        str(sym): g.sort_values("date").reset_index(drop=True)
        for sym, g in panel.groupby("symbol", sort=False)
    }
    print(f"Loaded {len(universe_raw_all):,} symbols, {len(panel):,} rows in {time.time() - t0:.1f}s.", flush=True)

    bench = load_benchmark_close()
    bench_sma200 = bench.rolling(200, min_periods=200).mean()
    cfg100 = _base_cfg(100_000.0)
    cfg50 = _base_cfg(50_000.0)

    print("Computing TrendMomentumPIT indicators across full 2006-2026 universe...", flush=True)
    uni_ind_all = ac.build_champion_universe_indicators(universe_raw_all, bench, cfg100)
    print(f"Indicators computed across {len(uni_ind_all):,} symbols in {time.time() - t0:.1f}s.", flush=True)

    # ---- PART 1: §4 Stage 1 Evidence Corrections (2022-2026) ----
    print("Running §4 Stage 1 Corrections...", flush=True)
    f3 = pd.read_parquet(
        T3_PREP / "feat_all.parquet",
        columns=["symbol", "date", "sess_idx", "base_elig", "adt50m", "rs_pct_252", "ret_252", "vol_63"],
    )
    f3["date"] = pd.to_datetime(f3["date"])
    cols_o3 = [
        "symbol", "date", "sess_idx", "exec_ok", "entry_date", "entry_fill", "mae_60d", "mfe_high_60d",
        "ret_mature_20d", "ret_write_off_20d",
        "ret_mature_60d", "ret_write_off_60d",
        "ret_mature_126d", "ret_write_off_126d",
        "ret_mature_252d", "ret_write_off_252d",
        "ret_mature_504d", "ret_write_off_504d",
        "touch_2x_252d", "touch_3x_252d", "max_mult_raw_252d",
        "first_raw_2x_sess_252d", "first_t5_2x_sess_252d",
    ]
    o3 = pd.read_parquet(T3_PREP / "out_win.parquet", columns=cols_o3)
    o3["date"] = pd.to_datetime(o3["date"])

    ex_dates_22_26 = np.sort(pd.to_datetime(f3[f3["date"] >= "2022-01-01"]["date"].unique()).to_numpy())
    exec_all = pd.read_csv(S1_OUT / "execution_ledger.csv.gz")
    recon_100k = _reconstruct_from_exec_ledger(
        exec_all[exec_all["replay"] == "CAP_100K_bounded_write_off"], uni_ind_all,
        [pd.Timestamp(d) for d in ex_dates_22_26], 100_000.0, cfg100,
    )
    recon_50k = _reconstruct_from_exec_ledger(
        exec_all[exec_all["replay"] == "CAP_50K_bounded_write_off"], uni_ind_all,
        [pd.Timestamp(d) for d in ex_dates_22_26], 50_000.0, cfg50,
    )
    # Verify exact closed P&L match against Stage 1 champion_replay_summary.csv
    s1_sum = pd.read_csv(S1_OUT / "champion_replay_summary.csv")
    gt_pnl_100 = float(s1_sum.loc[s1_sum["replay"] == "CAP_100K_bounded_write_off", "tot_closed_pnl"].iloc[0])
    assert abs(recon_100k["trades_df"]["net_pnl"].sum() - gt_pnl_100) < 0.05, f"Recon 100K PnL mismatch: {recon_100k['trades_df']['net_pnl'].sum()} vs {gt_pnl_100}"

    corr_sum_df, ep_corr_df, exit_obs_df = _run_stage1_corrections(
        uni_ind_all, bench, bench_sma200, f3, o3, ex_dates_22_26, recon_100k, recon_50k
    )
    corr_sum_df.to_csv(OUT_DIR / "stage1_attribution_corrections.csv", index=False)
    ep_corr_df.to_csv(OUT_DIR / "stage1_corrected_episode_ledger.csv.gz", index=False, compression="gzip")
    exit_obs_df.to_csv(OUT_DIR / "stage1_exit_reentry_per_trade.csv.gz", index=False, compression="gzip")
    print(f"§4 Stage 1 Corrections written cleanly ({time.time() - t0:.1f}s).", flush=True)

    # ---- PART 2: Track A (2022-2026 Discovery + 2007-2021 Historical Validation) ----
    print("Running Track A (2022-2026 Discovery)...", flush=True)
    strat100 = TrendMomentumPITStrategy(config=cfg100, benchmark=bench, use_regime=True)
    all_dates_20_26 = sorted({pd.Timestamp(d) for df in uni_ind_all.values() for d in df["date"] if pd.Timestamp(d) >= pd.Timestamp("2020-06-01")})
    sched_map_22 = strat100.get_rebalance_schedule(all_dates_20_26, pd.Timestamp("2022-01-01"), pd.Timestamp("2026-10-30"), cfg100)
    sched_dts_22 = sorted(set(sched_map_22.values()))
    d2s_22 = {pd.Timestamp(d): int(s) for d, s in zip(f3["date"], f3["sess_idx"])}

    a1_22, a2_22 = _build_track_a_pools_and_features(uni_ind_all, bench, bench_sma200, sched_dts_22, d2s_22)
    # Augment o3 with any missing A1/A2 symbols (e.g., RPOWER < Rs 20) via attach_exact_outcomes_v2
    need_syms_22 = (set(a1_22["symbol"]) | set(a2_22["symbol"])) - set(o3["symbol"].unique())
    if need_syms_22:
        print(f"Attaching outcomes for {len(need_syms_22)} symbols absent from T3 cache...", flush=True)
        ex_dates_20_26 = np.sort(np.unique(np.concatenate([
            pd.to_datetime(bench[(bench.index >= "2020-06-01") & (bench.index <= "2026-10-30")].index).to_numpy(),
            panel.loc[panel["date"] >= "2020-06-01", "date"].unique(),
        ])))
        extra_panel = panel[(panel["date"] >= "2020-06-01") & (panel["symbol"].isin(need_syms_22))].copy()
        extra_o = attach_exact_outcomes_v2(
            extra_panel, exchange_dates=ex_dates_20_26, horizons=(20, 60, 126, 252, 504),
            slippage_pct=0.002, ended_grace_days=25, max_hold_gap_sessions=10, non_eq_policy="quarantine",
        )
        extra_o = extra_o[extra_o["date"] >= "2022-01-01"].copy()
        o3_full = pd.concat([o3, extra_o[[c for c in cols_o3 if c in extra_o.columns]]], ignore_index=True)
    else:
        o3_full = o3

    elig10 = f3[(f3["date"] >= "2022-01-01") & (f3["base_elig"] == True) & (f3["adt50m"] >= 1.0e8)]
    m_out = elig10.merge(o3.drop(columns=["sess_idx"]), on=["symbol", "date"], how="inner")
    sess_to_date = f3[["sess_idx", "date"]].drop_duplicates().set_index("sess_idx")["date"].to_dict()
    gt_ep_22 = extract_multibagger_episodes_v2(m_out, target_mult=2.0, horizon=252, min_spacing_sessions=252, sess_to_date=sess_to_date)

    ta_sum_parts, ta_ded_parts, ta_cap_parts = [], [], []
    a1_slices = (
        ("A1_10CR_BULL_SCHED", a1_22[(a1_22["adt50m"] >= 1.0e8) & (a1_22["is_bull_bench"] == True)]),
        ("A1_10CR_ALL_MONTH", a1_22[a1_22["adt50m"] >= 1.0e8]),
        ("A1_3CR_BULL_SCHED", a1_22[a1_22["is_bull_bench"] == True]),
        ("A1_3CR_ALL_MONTH", a1_22),
        ("A2_TM_NATIVE_BULL", a2_22),
    )
    for u_lbl, u_pool in a1_slices:
        res_u = s2.evaluate_track_a_universe_suite(
            u_pool, o3_full, universe_label=u_lbl, budgets=(5, 10, 15), horizons=(20, 60, 126, 252, 504), gt_episodes=gt_ep_22
        )
        if not res_u["summary_df"].empty:
            ta_sum_parts.append(res_u["summary_df"])
        if not res_u["dedup_df"].empty:
            ta_ded_parts.append(res_u["dedup_df"])
        if not res_u["capture_df"].empty:
            ta_cap_parts.append(res_u["capture_df"])

    tr_a_22_df = pd.concat(ta_sum_parts, ignore_index=True)
    tr_a_ded_df = pd.concat(ta_ded_parts, ignore_index=True)
    if ta_cap_parts:
        cap_df = pd.concat(ta_cap_parts, ignore_index=True)
        # Attach episode capture cleanly to ded_df on horizon=252
        cap_lk = cap_df[["universe", "cohort", "budget_k", "score", "pre_target_captured_episodes", "pre_target_captured_issuers"]].copy()
        cap_lk["horizon_d"] = 252
        tr_a_ded_df = tr_a_ded_df.merge(cap_lk, on=["universe", "cohort", "budget_k", "score", "horizon_d"], how="left")

    tr_a_22_df.to_csv(OUT_DIR / "ranking_robustness_summary.csv", index=False)
    tr_a_ded_df.to_csv(OUT_DIR / "ranking_concentration_and_dedup_summary.csv", index=False)
    pd.concat([a1_22.assign(pool="A1_BROAD_STATIC_RS"), a2_22.assign(pool="A2_TM_NATIVE_BULL")], ignore_index=True).to_csv(
        OUT_DIR / "track_a_picks_compact.csv.gz", index=False, compression="gzip"
    )
    print(f"Track A 2022-2026 complete ({time.time() - t0:.1f}s).", flush=True)

    # Track A 2007-2021 Historical Validation (INSPECTED_HISTORICAL_VALIDATION)
    print("Running Track A 2007-2021 Historical Validation (DEV 2007-15 & VAL 2016-21)...", flush=True)
    dates_06_21 = sorted({pd.Timestamp(d) for d in panel.loc[(panel["date"] >= "2006-01-01") & (panel["date"] <= "2021-12-31"), "date"].unique()})
    auth_06_21 = np.sort(np.unique(np.concatenate([
        pd.to_datetime(bench[(bench.index >= "2006-01-01") & (bench.index <= "2021-12-31")].index).to_numpy(),
        np.array([np.datetime64(d) for d in dates_06_21]),
    ])))
    d2s_06_21 = {pd.Timestamp(d): i for i, d in enumerate(auth_06_21)}
    sched_map_07_21 = strat100.get_rebalance_schedule(dates_06_21, pd.Timestamp("2007-01-01"), pd.Timestamp("2021-12-31"), cfg100)
    sched_dts_07_21 = sorted(set(sched_map_07_21.values()))

    a1_07, a2_07 = _build_track_a_pools_and_features(uni_ind_all, bench, bench_sma200, sched_dts_07_21, d2s_06_21)
    hist_syms = set(a1_07["symbol"].astype(str)) | set(a2_07["symbol"].astype(str))
    hist_o_p = prep_hist_dir / "out_hist_2007_2021.parquet"
    if hist_o_p.exists():
        o_hist = pd.read_parquet(hist_o_p)
        o_hist["date"] = pd.to_datetime(o_hist["date"])
    else:
        print(f"Attaching exact v2 outcomes across {len(hist_syms):,} historical 2007-2021 symbols...", flush=True)
        hist_panel = panel[(panel["date"] >= "2006-01-01") & (panel["date"] <= "2021-12-31") & (panel["symbol"].isin(hist_syms))].copy()
        o_hist_raw = attach_exact_outcomes_v2(
            hist_panel, exchange_dates=auth_06_21, horizons=(20, 60, 126, 252, 504),
            slippage_pct=0.002, ended_grace_days=25, max_hold_gap_sessions=10, non_eq_policy="quarantine",
        )
        o_hist = o_hist_raw[[c for c in cols_o3 if c in o_hist_raw.columns] + (["status_252d"] if "status_252d" in o_hist_raw.columns else [])].copy()
        o_hist.to_parquet(hist_o_p, index=False)

    hist_parts: List[pd.DataFrame] = []
    hist_slices = (
        ("DEV_2007_2015", pd.Timestamp("2007-01-01"), pd.Timestamp("2015-12-31")),
        ("VAL_2016_2021", pd.Timestamp("2016-01-01"), pd.Timestamp("2021-12-31")),
        ("HIST_2007_2021", pd.Timestamp("2007-01-01"), pd.Timestamp("2021-12-31")),
    )
    for era_lbl, dt_lo, dt_hi in hist_slices:
        for u_lbl, u_base in (
            ("A1_10CR_BULL_SCHED", a1_07[(a1_07["adt50m"] >= 1.0e8) & (a1_07["is_bull_bench"] == True)]),
            ("A1_10CR_ALL_MONTH", a1_07[a1_07["adt50m"] >= 1.0e8]),
            ("A1_3CR_ALL_MONTH", a1_07),
            ("A2_TM_NATIVE_BULL", a2_07),
        ):
            sub_u = u_base[(u_base["date"] >= dt_lo) & (u_base["date"] <= dt_hi)]
            res_h = s2.evaluate_track_a_universe_suite(
                sub_u, o_hist, universe_label=u_lbl, budgets=(5, 10, 15), horizons=(60, 252, 504)
            )
            if not res_h["summary_df"].empty:
                df_h = res_h["summary_df"].copy()
                df_h["era"] = era_lbl
                df_h["validation_scope"] = "INSPECTED_HISTORICAL_VALIDATION_NOT_UNTOUCHED_OOS"
                # Merge ex_top3 from dedup_df
                d_h = res_h["dedup_df"][["universe", "cohort", "budget_k", "score", "horizon_d", "ex_top3_issuer_mean_pct", "nonoverlap_mean_pct", "top3_issuer_share_pct"]]
                df_h = df_h.merge(d_h, on=["universe", "cohort", "budget_k", "score", "horizon_d"], how="left")
                hist_parts.append(df_h)

    tr_a_hist_df = pd.concat(hist_parts, ignore_index=True)
    tr_a_hist_df.to_csv(OUT_DIR / "historical_stability_summary.csv", index=False)
    print(f"Track A Historical Validation complete ({time.time() - t0:.1f}s).", flush=True)

    # ---- PART 3: Native 2007-2021 Baseline State + Track B (2022-26 & 2007-21) ----
    print("Running 2007-2021 native baseline BacktestEngine for Track B & Track C historical comparison...", flush=True)
    uni_raw_06_21 = {
        sym: df[(df["date"] >= "2006-01-01") & (df["date"] <= "2021-12-31")].reset_index(drop=True)
        for sym, df in universe_raw_all.items()
        if ((df["date"] >= "2006-01-01") & (df["date"] <= "2021-12-31")).any()
    }
    strict_07_cfg = dataclasses.replace(
        cfg100, missing_held_bar_policy="strict", fractional_entitlement_policy="strict", unverified_share_action_policy="strict"
    )
    strict_hist_blocker = "NONE"
    try:
        BacktestEngine(config=strict_07_cfg, strategy=TrendMomentumPITStrategy(config=strict_07_cfg, benchmark=bench, use_regime=True)).run(
            universe=uni_raw_06_21, eval_start_date="2007-01-01", eval_end_date="2021-12-31", save_results=False
        )
    except Exception as exc:
        strict_hist_blocker = str(exc)
        print(f"[HIST_2007_2021] strict policy halted explicitly: {strict_hist_blocker}", flush=True)

    gt_m_h, gt_tr_h, _, gt_ex_h, gt_nav_h = BacktestEngine(
        config=cfg100, strategy=TrendMomentumPITStrategy(config=cfg100, benchmark=bench, use_regime=True)
    ).run(universe=uni_raw_06_21, eval_start_date="2007-01-01", eval_end_date="2021-12-31", save_results=False)
    print(f"[HIST_2007_2021] Native write_off NAV={gt_m_h['ending_nav']:,.2f}, CAGR={gt_m_h['cagr_pct']:.2f}%, trades={len(gt_tr_h)}.", flush=True)

    uni_ind_06_21 = {sym: df[(df["date"] >= "2006-01-01") & (df["date"] <= "2021-12-31")].reset_index(drop=True) for sym, df in uni_ind_all.items() if sym in uni_raw_06_21}
    dates_07_21_eval = [pd.Timestamp(d) for d in sorted(gt_nav_h["date"].unique())]
    recon_hist = _reconstruct_from_exec_ledger(gt_ex_h, uni_ind_06_21, dates_07_21_eval, 100_000.0, cfg100)

    print("Running Track B Paired Exit Hysteresis (`E0/E1/E2`)...", flush=True)
    ex_22_df = s2.simulate_paired_exit_paths(
        recon_100k["all_entries"], uni_ind_all, strat100, cfg100, pd.Timestamp("2026-10-30")
    )
    # Assert E0 parity on 2022-2026 closed + open total PnL
    e0_closed = ex_22_df[(ex_22_df["exit_mode"] == "E0_NATIVE") & (~ex_22_df["is_open_end"])]["net_pnl"].sum()
    assert abs(e0_closed - gt_pnl_100) < 1.0, f"Track B E0 closed parity diff: {e0_closed} vs {gt_pnl_100}"

    ex_22_lc = s2.simulate_paired_exit_paths(
        recon_100k["all_entries"], uni_ind_all, strat100, dataclasses.replace(cfg100, missing_held_bar_policy="last_close"), pd.Timestamp("2026-10-30")
    )
    ex_07_df = s2.simulate_paired_exit_paths(
        recon_hist["all_entries"], uni_ind_06_21, strat100, cfg100, pd.Timestamp("2021-12-31")
    )
    tb_rows = (
        _summarize_track_b_exit_modes(ex_22_df, "2022_2026_100K_WRITE_OFF")
        + _summarize_track_b_exit_modes(ex_22_lc, "2022_2026_100K_LAST_CLOSE_SENS")
        + _summarize_track_b_exit_modes(ex_07_df, "HIST_2007_2021_100K_WRITE_OFF")
    )
    tr_b_ex_df = pd.DataFrame(tb_rows)
    tr_b_ex_df.to_csv(OUT_DIR / "exit_hysteresis_comparison.csv", index=False)
    pd.concat([
        ex_22_df.assign(era="2022_2026_100K_WRITE_OFF"),
        ex_07_df.assign(era="HIST_2007_2021_100K_WRITE_OFF"),
    ], ignore_index=True).to_csv(OUT_DIR / "track_b_exit_paths.csv.gz", index=False, compression="gzip")

    print("Running Track B Re-Entry Opportunity Screen...", flush=True)
    re_22_sum, re_22_df = _run_track_b_reentry_screen(
        recon_100k["trades_df"], uni_ind_all, bench, bench_sma200, sched_dts_22,
        recon_100k["daily_states"], recon_100k["open_positions_end"], ex_dates_22_26, cfg100, "2022_2026_100K_WRITE_OFF"
    )
    ex_dates_07_21 = np.sort(np.array([np.datetime64(d) for d in dates_07_21_eval]))
    re_07_sum, re_07_df = _run_track_b_reentry_screen(
        gt_tr_h, uni_ind_06_21, bench, bench_sma200, sched_dts_07_21,
        recon_hist["daily_states"], recon_hist["open_positions_end"], ex_dates_07_21, cfg100, "HIST_2007_2021_100K_WRITE_OFF"
    )
    tr_b_re_df = pd.DataFrame([re_22_sum, re_07_sum])
    tr_b_re_df.to_csv(OUT_DIR / "reentry_opportunity_summary.csv", index=False)
    pd.concat([re_22_df, re_07_df], ignore_index=True).to_csv(OUT_DIR / "track_b_reentry_paths.csv.gz", index=False, compression="gzip")

    # ---- PART 4: Track C Vacant-Slot Weekly Bull Check ----
    print("Running Track C Weekly Bull Vacant-Slot Diagnostic (2022-26 100K/50K & 2007-21 100K)...", flush=True)
    tc_rows: List[Dict[str, Any]] = []
    tc_events: List[pd.DataFrame] = []
    for run_lbl, st_df, sc_dts, u_ind, s_obj, c_obj, e_end in (
        ("2022_2026_CAP_100K", recon_100k["daily_states"], set(sched_dts_22), uni_ind_all, strat100, cfg100, pd.Timestamp("2026-10-30")),
        ("2022_2026_CAP_50K", recon_50k["daily_states"], set(sched_dts_22), uni_ind_all, TrendMomentumPITStrategy(config=cfg50, benchmark=bench, use_regime=True), cfg50, pd.Timestamp("2026-10-30")),
        ("2007_2021_CAP_100K", recon_hist["daily_states"], set(sched_dts_07_21), uni_ind_06_21, strat100, cfg100, pd.Timestamp("2021-12-31")),
    ):
        res_c = s2.diagnose_vacant_slot_weekly(
            daily_states=st_df, sched_decision_dates=sc_dts, universe_ind=u_ind,
            strategy=s_obj, bench=bench, bench_sma200=bench_sma200, config=c_obj, eval_end_date=e_end,
        )
        tc_rows.append({"run": run_lbl, "initial_capital": float(c_obj.initial_capital), "scope": "CONDITIONAL_OPPORTUNITY_DIAGNOSTIC_NOT_COUNTERFACTUAL_BACKTEST", **res_c["summary"]})
        if not res_c["trades_df"].empty:
            tc_events.append(res_c["trades_df"].assign(run=run_lbl))

    tr_c_df = pd.DataFrame(tc_rows)
    tr_c_df.to_csv(OUT_DIR / "vacant_slot_opportunity_summary.csv", index=False)
    (pd.concat(tc_events, ignore_index=True) if tc_events else pd.DataFrame()).to_csv(
        OUT_DIR / "track_c_vacant_slot_events.csv.gz", index=False, compression="gzip"
    )

    # ---- PART 5: §8 Challenger Decision Register & Manifest ----
    dec_reg = _decide_stage2_gates(tr_a_22_df, tr_a_ded_df, tr_a_hist_df, tr_b_ex_df, tr_b_re_df, tr_c_df)
    dec_reg.to_csv(OUT_DIR / "challenger_decision_register.csv", index=False)

    manifest = {
        "study": "champion_stage2_2026_12",
        "stage": "STAGE_2_COMBINED_DIAGNOSTIC_ONLY",
        "panel_path": str(V2_PANEL),
        "panel_sha256": sha256_file(V2_PANEL),
        "s1_manifest_sha256": sha256_file(S1_OUT / "manifest.json"),
        "s1_checklist_pre_run_sha256": S1_PRE_CHECKLIST_SHA256,
        "s1_checklist_final_sha256": sha256_file(S1_DIR / "RESEARCH_COVERAGE_CHECKLIST.md"),
        "hist_2007_2021_baseline_strict_blocker": strict_hist_blocker,
        "hist_2007_2021_write_off_nav": round(float(gt_m_h["ending_nav"]), 2),
        "hist_2007_2021_write_off_cagr_pct": round(float(gt_m_h["cagr_pct"]), 2),
        "prod_files_sha256": {pf: sha256_file(REPO_ROOT / pf) for pf in PROD_FILES},
        "stage2_files_sha256": {f.name: sha256_file(f) for f in sorted(STUDY_DIR.glob("*")) if f.is_file() and f.suffix in (".py", ".md")},
        "outputs_sha256": {f.name: sha256_file(f) for f in sorted(OUT_DIR.glob("*")) if f.is_file() and f.name != "manifest.json"},
        "elapsed_sec": round(time.time() - t0, 1),
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Stage 2 Study finished cleanly in {time.time() - t0:.1f}s -> {OUT_DIR}", flush=True)


if __name__ == "__main__":
    main()
