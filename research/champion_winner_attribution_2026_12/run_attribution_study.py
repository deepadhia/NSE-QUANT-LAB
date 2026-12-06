"""Stage 1 Champion TrendMomentumPIT Winner-Capture Attribution Runner (`2022-01` to `2026-10`).

Executes untouched production `BacktestEngine(TrendMomentumPITStrategy)` at `Rs 1,00,000`
and `Rs 50,000`, verifies 1e-9 parity with the shadow telemetry inspector, and produces
complete opportunity funnel, blocker, ranking, entry-delay, exit/re-entry, and capital
sensitivity attributions against Track 3 / `eval_v2` multibagger episode ground truth.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd

STUDY_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDY_DIR.parents[1]
EL_DIR = REPO_ROOT / "research" / "emerging_leadership_2026_12"
for p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(STUDY_DIR), str(EL_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.engine import BacktestEngine
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from evaluate_signals import V2_PANEL, load_benchmark_close, sha256_file
from research.eval_v2.multibagger import evaluate_episode_capture_v2, extract_multibagger_episodes_v2

import attribution_core as ac

OUT_DIR = REPO_ROOT / "results" / "research" / "champion_winner_attribution_2026_12"
T3_PREP_DIR = REPO_ROOT / "results" / "research" / "rs_line_leadership_2026_12" / "phase1_2022_2026" / "_prepared"
T3_LEDGER_DIR = REPO_ROOT / "results" / "research" / "rs_line_leadership_2026_12" / "phase1_2022_2026" / "_ledgers"
T2_LEDGER_DIR = REPO_ROOT / "results" / "research" / "volume_participation_2026_12" / "phase1_2022_2026_v2" / "_ledgers"


def _base_config(capital: float) -> BacktestConfig:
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
    )


def _summarize_replay(
    replay_label: str,
    capital_label: str,
    policy_label: str,
    strict_blocker: str,
    cfg: BacktestConfig,
    metrics: Dict[str, Any],
    trades_df: pd.DataFrame,
    exec_df: pd.DataFrame,
    nav_df: pd.DataFrame,
) -> Dict[str, Any]:
    max_nav_eq_err = float(
        (nav_df["nav"] - (nav_df["cash"] + nav_df["holdings_val"] - nav_df["tax_payable"])).abs().max()
    ) if not nav_df.empty else 0.0
    net_cash_sum = float(exec_df["net_cash"].sum()) if not exec_df.empty else 0.0
    expected_final_cash = float(cfg.initial_capital) + net_cash_sum - float(metrics.get("total_tax_paid", 0.0))
    actual_final_cash = float(nav_df["cash"].iloc[-1]) if not nav_df.empty else float(cfg.initial_capital)
    cash_recon_err = abs(actual_final_cash - expected_final_cash)
    assert max_nav_eq_err < 1e-2, f"{replay_label} NAV equation err={max_nav_eq_err}"
    assert cash_recon_err < 1e-2, f"{replay_label} cash recon err={cash_recon_err}"

    if not trades_df.empty:
        spnl = trades_df["net_pnl"].sort_values(ascending=False).to_numpy(float)
        tot_pnl = float(spnl.sum())
        ex1 = float(spnl[1:].sum()) if len(spnl) > 1 else 0.0
        ex3 = float(spnl[3:].sum()) if len(spnl) > 3 else 0.0
        top3_pct = round(100.0 * float(spnl[:3].sum()) / tot_pnl, 2) if tot_pnl > 0 else np.nan
        med_hold = round(float(trades_df["hold_days"].median()), 1)
        win_pct = round(float((trades_df["net_pnl"] > 0).mean() * 100.0), 2)
    else:
        tot_pnl = ex1 = ex3 = 0.0
        top3_pct = med_hold = win_pct = np.nan

    sortino = np.nan
    yr_map: Dict[int, float] = {}
    if not nav_df.empty and len(nav_df) > 1:
        dr = nav_df["nav"].pct_change().dropna().to_numpy(float)
        ds = np.minimum(0.0, dr - (0.06 / 252.0))
        ds_dev = float(np.sqrt(np.mean(ds ** 2)) * np.sqrt(252.0))
        if ds_dev > 0:
            sortino = round((float(np.mean(dr)) * 252.0 - 0.06) / ds_dev, 3)

        n2 = nav_df.copy()
        n2["date"] = pd.to_datetime(n2["date"])
        n2["year"] = n2["date"].dt.year
        prev_end = float(cfg.initial_capital)
        for yr, g in n2.groupby("year", sort=True):
            end_n = float(g["nav"].iloc[-1])
            yr_map[int(yr)] = round((end_n / prev_end - 1.0) * 100.0, 2) if prev_end > 0 else np.nan
            prev_end = end_n

    n_sell_fills = int((exec_df["action"] == "SELL").sum()) if not exec_df.empty else 0
    dp_est = round(n_sell_fills * float(cfg.dp_charge_sell), 2)
    stat_fees = float(metrics.get("total_statutory_fees", exec_df["fees"].sum() if not exec_df.empty else 0.0))

    return {
        "replay": replay_label,
        "capital_tier": capital_label,
        "initial_capital": float(cfg.initial_capital),
        "policy": policy_label,
        "strict_blocker": strict_blocker,
        "final_nav": round(float(nav_df["nav"].iloc[-1]), 2) if not nav_df.empty else float(cfg.initial_capital),
        "cagr_pct": round(float(metrics.get("cagr_pct", np.nan)), 2),
        "max_dd_pct": round(float(metrics.get("max_drawdown_pct", np.nan)), 2),
        "sharpe": round(float(metrics.get("sharpe_ratio", np.nan)), 3),
        "sortino": sortino,
        "total_trades": int(len(trades_df)),
        "buy_fills": int((exec_df["action"] == "BUY").sum()) if not exec_df.empty else 0,
        "sell_fills": n_sell_fills,
        "win_pct": win_pct,
        "profit_factor": round(float(metrics.get("profit_factor", np.nan)), 2),
        "med_hold_days": med_hold,
        "avg_open_pos": round(float(nav_df["open_positions"].mean()), 2) if not nav_df.empty else 0.0,
        "avg_cash_pct": round(float((nav_df["cash"] / nav_df["nav"]).mean() * 100.0), 2) if not nav_df.empty else 100.0,
        "skipped_orders": int(metrics.get("skipped_orders", 0)),
        "total_fees": round(stat_fees, 2),
        "est_dp_charges": dp_est,
        "total_slippage": round(float(metrics.get("total_slippage", 0.0)), 2),
        "total_tax_paid": round(float(metrics.get("total_tax_paid", 0.0)), 2),
        "tot_closed_pnl": round(tot_pnl, 2),
        "ex_top1_closed_pnl": round(ex1, 2),
        "ex_top3_closed_pnl": round(ex3, 2),
        "top3_profit_share_pct": top3_pct,
        "cash_recon_err": round(cash_recon_err, 6),
        "max_nav_eq_err": round(max_nav_eq_err, 6),
        "yr_2022_pct": yr_map.get(2022, np.nan),
        "yr_2023_pct": yr_map.get(2023, np.nan),
        "yr_2024_pct": yr_map.get(2024, np.nan),
        "yr_2025_pct": yr_map.get(2025, np.nan),
        "yr_2026_pct": yr_map.get(2026, np.nan),
    }


def _run_capital_suite(
    capital: float,
    capital_label: str,
    universe_raw: Dict[str, pd.DataFrame],
    universe_ind: Dict[str, pd.DataFrame],
    benchmark: pd.Series,
    start_date: str,
    end_date: str,
    track_symbols: Set[str],
) -> Dict[str, Any]:
    base_cfg = _base_config(capital)
    strict_cfg = dataclasses.replace(
        base_cfg,
        missing_held_bar_policy="strict",
        fractional_entitlement_policy="strict",
        unverified_share_action_policy="strict",
    )
    strict_blocker = "NONE"
    print(f"[{capital_label}] Testing strict integrity policy...", flush=True)
    try:
        st_strat = TrendMomentumPITStrategy(config=strict_cfg, benchmark=benchmark, use_regime=True)
        BacktestEngine(config=strict_cfg, strategy=st_strat).run(
            universe=universe_raw, eval_start_date=start_date, eval_end_date=end_date, save_results=False
        )
    except Exception as exc:
        strict_blocker = str(exc)
        print(f"[{capital_label}] Strict policy halted explicitly: {strict_blocker}", flush=True)

    runs: Dict[str, Any] = {}
    summary_rows: List[Dict[str, Any]] = []
    parity_rows: Dict[str, Any] = {}
    for pol in ("write_off", "last_close"):
        pol_label = f"bounded_{pol}"
        replay_name = f"{capital_label}_{pol_label}"
        print(f"[{replay_name}] Running parity-checked replay...", flush=True)
        cfg_b = dataclasses.replace(
            base_cfg,
            missing_held_bar_policy=pol,
            fractional_entitlement_policy="floor_no_cash",
            unverified_share_action_policy="ignore",
        )
        res = ac.run_parity_checked_replay(
            universe_raw=universe_raw,
            benchmark=benchmark,
            config=cfg_b,
            eval_start_date=start_date,
            eval_end_date=end_date,
            universe_ind=universe_ind,
            track_symbols=track_symbols,
        )
        assert res["parity"]["passed"] is True, f"Parity failure on {replay_name}: {res['parity']}"
        parity_rows[replay_name] = res["parity"]
        summary_rows.append(
            _summarize_replay(
                replay_name, capital_label, pol_label, strict_blocker,
                cfg_b, res["gt_metrics"], res["gt_trades"], res["gt_executions"], res["gt_nav"],
            )
        )
        runs[pol] = res
        print(
            f"[{replay_name}] OK (NAV={res['gt_metrics']['ending_nav']:,.2f}, CAGR={res['gt_metrics']['cagr_pct']:.2f}%, parity_nav_diff={res['parity']['max_nav_abs_diff']:.2e})",
            flush=True,
        )

    return {
        "strict_blocker": strict_blocker,
        "summary_rows": summary_rows,
        "parity": parity_rows,
        "runs": runs,
    }


def _reconcile_track2_vs_track3_and_eligibility(
    ep_primary: pd.DataFrame,
    ep_attr_100k: pd.DataFrame,
    cand_df: pd.DataFrame,
    date_to_sess: Dict[pd.Timestamp, int],
) -> Dict[str, Any]:
    t2_ep = pd.read_csv(T2_LEDGER_DIR / "multibagger_episodes.csv.gz")
    t2_tm = pd.read_csv(T2_LEDGER_DIR / "tm_episode_capture.csv.gz")
    t3_tm = pd.read_csv(T3_LEDGER_DIR / "tm_episode_capture.csv.gz")

    t2_10 = t2_tm[(t2_tm["tier"] == "10Cr") & (t2_tm["horizon_d"] == 252)]
    t3_10 = t3_tm[(t3_tm["tier"] == "10Cr") & (t3_tm["horizon_d"] == 252)]

    # Check Rs 10..20 vs >= Rs 20 boundary inside ep_attr_100k candidate rows
    sym_eps = set(ep_primary["symbol"].astype(str))
    c_ep = cand_df[cand_df["symbol"].astype(str).isin(sym_eps)].copy()
    sub20_elig = c_ep[(c_ep["new_elig"] == True) & (c_ep["nominal_close"] < 20.0)]
    hist_226_252 = c_ep[(c_ep["new_elig"] == True) & (c_ep["hist_n"] >= 226) & (c_ep["hist_n"] < 253)]

    return {
        "gt_primary_episodes_10cr_252d_2x": int(len(ep_primary)),
        "gt_primary_issuers_10cr_252d_2x": int(ep_primary["symbol"].nunique()),
        "t2_10cr_252d_total_episodes": int(len(t2_ep[(t2_ep["tier"] == "10Cr") & (t2_ep["horizon_d"] == 252)])),
        "t2_tm_pool_actionable_episodes": int(t2_10.loc[(t2_10["arm"] == "TM_ELIG_POOL") & t2_10["is_pre_target_actionable"], "episode_id"].nunique()),
        "t2_tm_top15_actionable_episodes": int(t2_10.loc[(t2_10["arm"] == "TM_TOP15") & t2_10["is_pre_target_actionable"], "episode_id"].nunique()),
        "t3_tm_pool_actionable_episodes": int(t3_10.loc[(t3_10["arm"] == "TM_ELIG_POOL") & t3_10["is_pre_target_actionable"], "episode_id"].nunique()),
        "t3_tm_top15_actionable_episodes": int(t3_10.loc[(t3_10["arm"] == "TM_TOP15") & t3_10["is_pre_target_actionable"], "episode_id"].nunique()),
        "champion_native_sub_rs20_ep_candidate_rows": int(len(sub20_elig)),
        "champion_native_sub_rs20_unique_syms": sorted(sub20_elig["symbol"].astype(str).unique().tolist()),
        "champion_native_hist226_252_ep_candidate_rows": int(len(hist_226_252)),
        "champion_native_hist226_252_unique_syms": sorted(hist_226_252["symbol"].astype(str).unique().tolist()),
        "note": (
            "Track 2 used MIN_HIST=251 vs Track 3 MIN_HIST=253 on identical exchange calendar (sess 500..1696), "
            "shifting newly seasoned base dates (e.g. KAYNES|969 vs KAYNES|971, ETERNAL, FORCEMOT, PPLPHARMA, PCBL) "
            "and causing 182 vs 183 TM_ELIG_POOL actionable difference while both yield 528 total episodes and 33 TM_TOP15."
        ),
    }


def _build_entry_delay_table(
    ep_attr: pd.DataFrame,
    gt_ep: pd.DataFrame,
    t3_tm: pd.DataFrame,
    cand_df: pd.DataFrame,
) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    # Build cohorts from episode attribution + Track 3 TM capture details
    def _agg_ep_slice(name: str, sub: pd.DataFrame) -> Dict[str, Any]:
        if sub.empty:
            return {"cohort": name, "episodes_n": 0}
        # Remaining upside from first eligible date if price known
        rem_up = ((sub["ep_max_mult_raw"] * 100.0) / (1.0 + sub["first_elig_ext_from_base_pct"] / 100.0) - 100.0)
        return {
            "cohort": name,
            "episodes_n": int(len(sub)),
            "unique_issuers": int(sub["symbol"].nunique()),
            "med_delay_to_first_elig_sess": round(float(sub["first_elig_delay_sess"].dropna().median()), 1) if sub["first_elig_delay_sess"].notna().any() else np.nan,
            "mean_delay_to_first_elig_sess": round(float(sub["first_elig_delay_sess"].dropna().mean()), 1) if sub["first_elig_delay_sess"].notna().any() else np.nan,
            "med_ext_from_base_pct": round(float(sub["first_elig_ext_from_base_pct"].dropna().median()), 2) if sub["first_elig_ext_from_base_pct"].notna().any() else np.nan,
            "p75_ext_from_base_pct": round(float(sub["first_elig_ext_from_base_pct"].dropna().quantile(0.75)), 2) if sub["first_elig_ext_from_base_pct"].notna().any() else np.nan,
            "med_ext_ema100_pct": round(float(sub["first_elig_ext_ema100_pct"].dropna().median()), 2) if sub["first_elig_ext_ema100_pct"].notna().any() else np.nan,
            "med_ep_max_mult_raw": round(float(sub["ep_max_mult_raw"].dropna().median()), 2) if sub["ep_max_mult_raw"].notna().any() else np.nan,
            "med_rem_upside_pct": round(float(rem_up.dropna().median()), 2) if rem_up.notna().any() else np.nan,
        }

    rows.append(_agg_ep_slice("ALL_CHAMPION_NEW_ELIG_PRE_TARGET", ep_attr[ep_attr["ever_new_elig_pre_target"] == True]))
    rows.append(_agg_ep_slice("REPLAY_100K_PARTICIPATED", ep_attr[ep_attr["participated_pre_target"] == True]))
    rows.append(_agg_ep_slice("REPLAY_100K_CAPTURED_2X_PLUS", ep_attr[ep_attr["primary_bucket"] == "P1_CAPTURED_2X_PLUS"]))
    rows.append(_agg_ep_slice("MISSED_RANKED_OUTSIDE_TOP15_B5", ep_attr[ep_attr["primary_bucket"] == "B5_RANKED_OUTSIDE_TOP15"]))
    rows.append(_agg_ep_slice("MISSED_SLOTS_FULL_B3", ep_attr[ep_attr["primary_bucket"] == "B3_PORTFOLIO_SLOTS_FULL"]))

    # Also summarize Track 3 pre-target vs post-target signal rows directly from t3_tm (10Cr H252)
    t3_h = t3_tm[(t3_tm["tier"] == "10Cr") & (t3_tm["horizon_d"] == 252)].copy()
    t3_h["delay_sess"] = t3_h["sess_idx"] - t3_h["base_sess"]
    t3_h["is_pre_target_sess"] = t3_h["sess_idx"] < t3_h["first_target_sess"]
    for arm in ("TM_ELIG_POOL", "TM_TOP15"):
        sa = t3_h[t3_h["arm"] == arm]
        for sub_tag, mask in (
            ("PRE_TARGET_ACTIONABLE", sa["is_pre_target_actionable"] == True),
            ("PRE_TARGET_NON_ACTIONABLE", (sa["is_pre_target_sess"] == True) & (sa["is_pre_target_actionable"] == False)),
            ("POST_TARGET_LATE_ARRIVAL", sa["sess_idx"] >= sa["first_target_sess"]),
        ):
            sg = sa[mask]
            rows.append({
                "cohort": f"{arm}_{sub_tag}",
                "episodes_n": int(sg["episode_id"].nunique()) if not sg.empty else 0,
                "unique_issuers": int(sg["symbol"].nunique()) if not sg.empty else 0,
                "med_delay_to_first_elig_sess": round(float(sg["delay_sess"].dropna().median()), 1) if not sg.empty else np.nan,
                "mean_delay_to_first_elig_sess": round(float(sg["delay_sess"].dropna().mean()), 1) if not sg.empty else np.nan,
                "med_ext_from_base_pct": round(float(sg["ext_from_base_pct"].dropna().median()), 2) if (not sg.empty and sg["ext_from_base_pct"].notna().any()) else np.nan,
                "p75_ext_from_base_pct": round(float(sg["ext_from_base_pct"].dropna().quantile(0.75)), 2) if (not sg.empty and sg["ext_from_base_pct"].notna().any()) else np.nan,
                "med_ext_ema100_pct": np.nan,
                "med_ep_max_mult_raw": np.nan,
                "med_rem_upside_pct": round(float(sg["remaining_upside_pct"].dropna().median()), 2) if (not sg.empty and sg["remaining_upside_pct"].notna().any()) else np.nan,
            })

    return pd.DataFrame(rows)


def _build_capital_sensitivity(
    sum_100k: Dict[str, Any],
    sum_50k: Dict[str, Any],
    res_100k: Dict[str, Any],
    res_50k: Dict[str, Any],
    ep_100k: pd.DataFrame,
    ep_50k: pd.DataFrame,
) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    for lbl, s, r, ep in (
        ("CAP_100K_bounded_write_off", sum_100k, res_100k, ep_100k),
        ("CAP_50K_bounded_write_off", sum_50k, res_50k, ep_50k),
    ):
        dec = r["decision_df"]
        cand = r["candidate_df"]
        unaff_cand = cand[cand["replay_status"] == "SKIPPED_UNAFFORDABLE_PRICE"]
        tot_gross_to = float(r["gt_executions"]["gross_val"].sum()) if not r["gt_executions"].empty else 1.0
        n_ep_b2 = int((ep["primary_bucket"] == "B2_EXEC_UNAFFORDABLE_PRICE").sum())
        n_ep_part = int(ep["participated_pre_target"].sum())
        n_ep_2x = int((ep["primary_bucket"] == "P1_CAPTURED_2X_PLUS").sum())
        rows.append({
            "replay": lbl,
            "initial_capital": s["initial_capital"],
            "final_nav": s["final_nav"],
            "cagr_pct": s["cagr_pct"],
            "max_dd_pct": s["max_dd_pct"],
            "sharpe": s["sharpe"],
            "total_trades": s["total_trades"],
            "buy_fills": s["buy_fills"],
            "avg_open_pos": s["avg_open_pos"],
            "avg_cash_pct": s["avg_cash_pct"],
            "med_target_slot_alloc_rs": round(float(dec["target_alloc_per_stock"].median()), 2) if not dec.empty else np.nan,
            "med_max_alloc_px_rs": round(float(dec["max_alloc_px"].median()), 2) if not dec.empty else np.nan,
            "unaffordable_cand_events": int(len(unaff_cand)),
            "unaffordable_unique_syms": int(unaff_cand["symbol"].nunique()) if not unaff_cand.empty else 0,
            "ep_252d_2x_b2_unaffordable": n_ep_b2,
            "ep_252d_2x_participated": n_ep_part,
            "ep_252d_2x_captured_2x": n_ep_2x,
            "est_dp_charges_rs": s["est_dp_charges"],
            "dp_drag_pct_of_init_cap": round(100.0 * float(s["est_dp_charges"]) / float(s["initial_capital"]), 2),
            "dp_drag_bps_of_turnover": round(10000.0 * float(s["est_dp_charges"]) / max(tot_gross_to, 1.0), 2),
            "total_fees_rs": s["total_fees"],
            "total_slippage_rs": s["total_slippage"],
            "top3_profit_share_pct": s["top3_profit_share_pct"],
            "ex_top3_closed_pnl_rs": s["ex_top3_closed_pnl"],
        })
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1 Champion TrendMomentumPIT Winner-Capture Attribution")
    parser.add_argument("--start-date", default="2022-01-01")
    parser.add_argument("--end-date", default="2026-10-30")
    parser.add_argument("--warmup-start", default="2020-06-01")
    args = parser.parse_args()

    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Loading canonical panel {V2_PANEL} ({args.warmup_start} .. {args.end_date})...", flush=True)
    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= pd.Timestamp(args.warmup_start)) & (panel["date"] <= pd.Timestamp(args.end_date))].copy()
    panel = panel.sort_values(["symbol", "date"]).reset_index(drop=True)
    universe_raw: Dict[str, pd.DataFrame] = {
        str(sym): g.sort_values("date").reset_index(drop=True)
        for sym, g in panel.groupby("symbol", sort=False)
    }
    print(f"Loaded {len(universe_raw):,} symbols, {len(panel):,} rows in {time.time() - t0:.1f}s.", flush=True)

    bench = load_benchmark_close()
    print(f"Loaded ^CRSLDX benchmark ({len(bench)} sessions: {bench.index.min().date()} .. {bench.index.max().date()}).", flush=True)

    print("Loading cached Track 3 features & outcomes (hash-verified eval_v2)...", flush=True)
    f3 = pd.read_parquet(
        T3_PREP_DIR / "feat_all.parquet",
        columns=["symbol", "date", "sess_idx", "base_elig", "adt50m", "rs_pct_252", "ret_252", "vol_63", "ext_low252_pct"],
    )
    f3["date"] = pd.to_datetime(f3["date"])
    cols_o3 = [
        "symbol", "date", "sess_idx", "exec_ok", "entry_date", "entry_fill", "mae_60d",
        "ret_mature_20d", "ret_write_off_20d", "ret_last_close_20d",
        "ret_mature_60d", "ret_write_off_60d", "ret_last_close_60d",
        "ret_mature_126d", "ret_write_off_126d", "ret_last_close_126d",
        "ret_mature_252d", "ret_write_off_252d", "ret_last_close_252d",
        "touch_2x_252d", "touch_3x_252d", "max_mult_raw_252d",
        "first_raw_2x_sess_252d", "first_t5_2x_sess_252d", "first_raw_3x_sess_252d", "first_t5_3x_sess_252d",
        "ret_mature_504d", "touch_2x_504d", "touch_3x_504d", "touch_5x_504d", "max_mult_raw_504d",
        "first_raw_2x_sess_504d", "first_t5_2x_sess_504d", "first_raw_3x_sess_504d", "first_t5_3x_sess_504d",
        "first_raw_5x_sess_504d", "first_t5_5x_sess_504d",
    ]
    o3 = pd.read_parquet(T3_PREP_DIR / "out_win.parquet", columns=cols_o3)
    o3["date"] = pd.to_datetime(o3["date"])
    t3_tm = pd.read_csv(T3_LEDGER_DIR / "tm_episode_capture.csv.gz")

    elig10 = f3[(f3["date"] >= "2022-01-01") & (f3["base_elig"] == True) & (f3["adt50m"] >= 1.0e8)]
    m_out = elig10.merge(o3.drop(columns=["sess_idx"]), on=["symbol", "date"], how="inner")
    sess_to_date = f3[["sess_idx", "date"]].drop_duplicates().set_index("sess_idx")["date"].to_dict()
    date_to_sess = {pd.Timestamp(v): int(k) for k, v in sess_to_date.items()}

    ep_specs = [
        (252, 2.0, True),
        (252, 3.0, False),
        (504, 2.0, False),
        (504, 3.0, False),
        (504, 5.0, False),
    ]
    gt_ep_map: Dict[Tuple[int, float], pd.DataFrame] = {}
    all_ep_syms: Set[str] = set()
    for h_d, mult, is_prim in ep_specs:
        ep = extract_multibagger_episodes_v2(m_out, target_mult=mult, horizon=h_d, min_spacing_sessions=252, sess_to_date=sess_to_date)
        gt_ep_map[(h_d, mult)] = ep
        if not ep.empty:
            all_ep_syms |= set(ep["symbol"].astype(str).unique())
        print(f"GT Episodes >=10Cr H={h_d} {mult}x: {len(ep)} episodes | {ep['symbol'].nunique() if not ep.empty else 0} issuers", flush=True)

    ep_primary = gt_ep_map[(252, 2.0)]

    print("Computing TrendMomentumPIT indicators once across full universe...", flush=True)
    cfg0 = _base_config(100_000.0)
    universe_ind = ac.build_champion_universe_indicators(universe_raw, bench, cfg0)
    print(f"Indicators ready across {len(universe_ind):,} symbols.", flush=True)

    suite_100k = _run_capital_suite(
        100_000.0, "CAP_100K", universe_raw, universe_ind, bench, args.start_date, args.end_date, all_ep_syms
    )
    suite_50k = _run_capital_suite(
        50_000.0, "CAP_50K", universe_raw, universe_ind, bench, args.start_date, args.end_date, all_ep_syms
    )

    # Combine replay summary & parity results
    replay_summary_df = pd.DataFrame(suite_100k["summary_rows"] + suite_50k["summary_rows"])
    replay_summary_df.to_csv(OUT_DIR / "champion_replay_summary.csv", index=False)

    parity_payload = {**suite_100k["parity"], **suite_50k["parity"]}
    (OUT_DIR / "parity_test_results.json").write_text(json.dumps(parity_payload, indent=2), encoding="utf-8")

    # Execution ledger (combining all 4 bounded runs cleanly tagged)
    exec_parts: List[pd.DataFrame] = []
    for cap_lbl, st in (("CAP_100K", suite_100k), ("CAP_50K", suite_50k)):
        for pol in ("write_off", "last_close"):
            ex = st["runs"][pol]["gt_executions"].copy()
            ex["replay"] = f"{cap_lbl}_bounded_{pol}"
            exec_parts.append(ex)
    exec_all_df = pd.concat(exec_parts, ignore_index=True)
    exec_all_df.to_csv(OUT_DIR / "execution_ledger.csv.gz", index=False, compression="gzip")

    # Primary & secondary episode attribution (write_off primary baseline)
    res_100k = suite_100k["runs"]["write_off"]
    res_50k = suite_50k["runs"]["write_off"]

    funnel_parts: List[pd.DataFrame] = []
    blocker_parts: List[pd.DataFrame] = []
    ep_attr_parts: List[pd.DataFrame] = []

    ep_100k_prim = pd.DataFrame()
    ep_50k_prim = pd.DataFrame()

    for (h_d, mult, is_prim) in ep_specs:
        gt_ep = gt_ep_map[(h_d, mult)]
        if gt_ep.empty:
            continue
        tag = f"H{h_d}_{int(mult)}X"
        a100 = ac.attribute_episodes_to_replay(
            gt_ep, res_100k["candidate_df"], res_100k["decision_df"], res_100k["gt_trades"],
            res_100k["gt_executions"], res_100k["open_positions_end"], universe_raw, date_to_sess
        )
        a50 = ac.attribute_episodes_to_replay(
            gt_ep, res_50k["candidate_df"], res_50k["decision_df"], res_50k["gt_trades"],
            res_50k["gt_executions"], res_50k["open_positions_end"], universe_raw, date_to_sess
        )
        if is_prim:
            ep_100k_prim, ep_50k_prim = a100, a50

        f100, b100 = ac.build_funnel_and_blocker_tables(a100, f"CAP_100K_bounded_write_off_{tag}")
        f50, b50 = ac.build_funnel_and_blocker_tables(a50, f"CAP_50K_bounded_write_off_{tag}")
        for d in (f100, f50, b100, b50):
            d["gt_horizon_d"] = h_d
            d["gt_target_mult"] = mult
            d["is_primary_gt"] = is_prim
        funnel_parts.extend([f100, f50])
        blocker_parts.extend([b100, b50])

        merged_ep = a100.merge(
            a50[["episode_id", "participated_pre_target", "primary_bucket", "replay_best_ret_pct", "replay_total_net_pnl"]].rename(
                columns={
                    "participated_pre_target": "cap50k_participated_pre_target",
                    "primary_bucket": "cap50k_primary_bucket",
                    "replay_best_ret_pct": "cap50k_best_ret_pct",
                    "replay_total_net_pnl": "cap50k_total_net_pnl",
                }
            ),
            on="episode_id",
            how="left",
        )
        merged_ep["gt_horizon_d"] = h_d
        merged_ep["gt_target_mult"] = mult
        merged_ep["is_primary_gt"] = is_prim
        ep_attr_parts.append(merged_ep)

    funnel_df = pd.concat(funnel_parts, ignore_index=True)
    blocker_df = pd.concat(blocker_parts, ignore_index=True)
    ep_attr_all = pd.concat(ep_attr_parts, ignore_index=True)
    funnel_df.to_csv(OUT_DIR / "opportunity_capture_funnel.csv", index=False)
    blocker_df.to_csv(OUT_DIR / "blocker_summary.csv", index=False)
    ep_attr_all.to_csv(OUT_DIR / "episode_attribution.csv.gz", index=False, compression="gzip")

    # Compact candidate ledger for CAP_100K + CAP_50K
    cand_parts: List[pd.DataFrame] = []
    for cap_lbl, r in (("CAP_100K", res_100k), ("CAP_50K", res_50k)):
        cd = r["candidate_df"].copy()
        cd["replay"] = f"{cap_lbl}_bounded_write_off"
        keep_mask = (cd["new_elig"] == True) | (cd["is_held"] == True) | (cd["symbol"].astype(str).isin(all_ep_syms))
        cand_parts.append(cd.loc[keep_mask])
    cand_ledger_df = pd.concat(cand_parts, ignore_index=True)
    cand_ledger_df.to_csv(OUT_DIR / "decision_candidate_ledger.csv.gz", index=False, compression="gzip")

    # Ranking diagnostics
    print("Running non-optimizing causal ranking diagnostics (R0..R3)...", flush=True)
    rank_comp_df, rank_dec_df = ac.evaluate_ranking_diagnostics(
        res_100k["candidate_df"], o3, f3, ep_primary, budget_k=15
    )
    rank_comp_df.to_csv(OUT_DIR / "ranking_comparison.csv", index=False)
    rank_dec_df.to_csv(OUT_DIR / "ranking_deciles.csv", index=False)

    # Entry delay & extension
    entry_delay_df = _build_entry_delay_table(ep_100k_prim, ep_primary, t3_tm, res_100k["candidate_df"])
    entry_delay_df.to_csv(OUT_DIR / "entry_delay_and_extension.csv", index=False)

    # Exit & re-entry attribution (both CAP_100K and CAP_50K)
    ex100_sum, _ = ac.analyze_exits_and_reentry(res_100k["gt_trades"], res_100k["candidate_df"], ep_primary, universe_raw, date_to_sess)
    ex100_sum["replay"] = "CAP_100K_bounded_write_off"
    ex50_sum, _ = ac.analyze_exits_and_reentry(res_50k["gt_trades"], res_50k["candidate_df"], ep_primary, universe_raw, date_to_sess)
    ex50_sum["replay"] = "CAP_50K_bounded_write_off"
    exit_re_df = pd.concat([ex100_sum, ex50_sum], ignore_index=True)
    exit_re_df.to_csv(OUT_DIR / "exit_and_reentry_attribution.csv", index=False)

    # Capital sensitivity summary
    cap_sens_df = _build_capital_sensitivity(
        suite_100k["summary_rows"][0], suite_50k["summary_rows"][0], res_100k, res_50k, ep_100k_prim, ep_50k_prim
    )
    cap_sens_df.to_csv(OUT_DIR / "capital_sensitivity_summary.csv", index=False)

    # Reconciliation summary
    recon = _reconcile_track2_vs_track3_and_eligibility(ep_primary, ep_100k_prim, res_100k["candidate_df"], date_to_sess)

    # Build SHA-256 manifest
    src_hashes = {
        f.name: sha256_file(f)
        for f in sorted(STUDY_DIR.glob("*"))
        if f.is_file() and f.suffix in (".py", ".md")
    }
    out_hashes = {
        f.name: sha256_file(f)
        for f in sorted(OUT_DIR.glob("*"))
        if f.is_file() and f.name != "manifest.json"
    }
    manifest = {
        "study": "champion_winner_attribution_2026_12",
        "stage": "STAGE_1_ATTRIBUTION_ONLY",
        "window": {"warmup_start": args.warmup_start, "start_date": args.start_date, "end_date": args.end_date},
        "panel_path": str(V2_PANEL),
        "panel_sha256": sha256_file(V2_PANEL),
        "t3_out_win_sha256": sha256_file(T3_PREP_DIR / "out_win.parquet"),
        "t3_feat_all_sha256": sha256_file(T3_PREP_DIR / "feat_all.parquet"),
        "track2_vs_track3_reconciliation": recon,
        "parity_all_passed": all(v["passed"] for v in parity_payload.values()),
        "files_sha256": src_hashes,
        "outputs_sha256": out_hashes,
        "elapsed_sec": round(time.time() - t0, 1),
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Stage 1 Attribution completed cleanly in {time.time() - t0:.1f}s -> {OUT_DIR}", flush=True)


if __name__ == "__main__":
    main()
