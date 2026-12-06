"""Phase A (2022-01 to 2026-10) Signal Event Study + BacktestEngine Runner
for Impulse + Buying Force -> Quiet Consolidation -> Breakout (`impulse_consolidation_2026_12`).

Reuses:
- `evaluate_signals.attach_outcomes_to_panel`, `conservative_two_cluster_ci`, `matched_control_spread`,
  `load_benchmark_close`, `load_regime_series`, `sha256_file`, `HORIZONS`, `SHORT_HORIZONS`, `V2_PANEL`
- `universe_and_outcomes.benjamini_hochberg`
- Production `BacktestConfig`, `BacktestEngine`, `TrendMomentumPITStrategy`
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_DIR = Path(__file__).resolve().parent
EL_DIR = REPO_ROOT / "research" / "emerging_leadership_2026_12"
TP_DIR = REPO_ROOT / "research" / "technical_patterns_2026_12"
for p in (str(REPO_ROOT / "src"), str(STUDY_DIR), str(EL_DIR), str(TP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.engine import BacktestEngine
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from evaluate_signals import (
    HORIZONS,
    SHORT_HORIZONS,
    V2_PANEL,
    attach_outcomes_to_panel,
    conservative_two_cluster_ci,
    load_benchmark_close,
    load_regime_series,
    matched_control_spread,
    sha256_file,
)
from universe_and_outcomes import benjamini_hochberg
from detector import (
    ARM_NAMES,
    ImpulseConsolidationStrategy,
    compute_impulse_consolidation_features,
    extract_deduplicated_signals,
)

OUT_DIR = REPO_ROOT / "results" / "research" / "impulse_consolidation_2026_12"


def summarize_tier_regime(
    sig_out: pd.DataFrame,
    elig_out: pd.DataFrame,
    min_adt: float,
    regime_filter: str,
    horizons: Sequence[int] = HORIZONS,
) -> pd.DataFrame:
    """Aggregate S01..S03 short- and long-horizon outcomes with two-cluster CIs and BH FDR."""
    tier_tag = ">=10Cr" if min_adt >= 1.0e8 else ">=3Cr"
    base_pool = elig_out.copy()
    sig_pool = sig_out.copy()
    if regime_filter == "REGIME_ON":
        sig_pool = sig_pool[sig_pool["regime_on"] == True].copy()
        base_pool = base_pool[base_pool["regime_on"] == True].copy()
    elif regime_filter == "REGIME_OFF":
        sig_pool = sig_pool[sig_pool["regime_on"] == False].copy()
        base_pool = base_pool[base_pool["regime_on"] == False].copy()

    rows: List[Dict[str, Any]] = []
    for arm in ARM_NAMES:
        s_arm = sig_pool[sig_pool["strategy"] == arm]
        for H in horizons:
            r_col, wo_col, c_col, e_col = f"ret_{H}d", f"ret_wo_{H}d", f"cens_{H}d", f"ended_{H}d"
            unver_col, mae_col = f"unver_fwd_{H}d", f"mae_{H}d"
            mature = s_arm[s_arm[r_col].notna()].copy()
            date_bm = base_pool[base_pool[r_col].notna()].groupby("date")[r_col].mean()
            mature["excess"] = mature[r_col] - mature["signal_date"].map(date_bm)
            mature = mature[mature["excess"].notna()].copy()

            n_tot = len(s_arm)
            n_exec_rej = int((~s_arm["exec_ok"]).sum()) if "exec_ok" in s_arm.columns else 0
            n_unver = int(s_arm[unver_col].sum()) if unver_col in s_arm.columns else 0
            n_cens = int(s_arm[c_col].sum()) if c_col in s_arm.columns else 0
            n_mat = len(mature)
            n_end = int(mature[e_col].sum()) if e_col in mature.columns else 0
            n_months = int(pd.to_datetime(mature["signal_date"]).dt.to_period("M").nunique()) if n_mat else 0
            date_counts = mature["signal_date"].value_counts() if n_mat else pd.Series(dtype=int)
            top1_pct = round(float(date_counts.iloc[0] / n_mat * 100.0), 2) if n_mat else 0.0
            top5_pct = round(float(date_counts.iloc[:5].sum() / n_mat * 100.0), 2) if n_mat else 0.0

            if n_mat >= 5:
                exc_pct = mature["excess"].to_numpy(float) * 100.0
                syms = mature["symbol"].astype(str).to_numpy()
                months = pd.to_datetime(mature["signal_date"]).dt.to_period("M").astype(str).to_numpy()
                ci_lo, ci_hi, pval = conservative_two_cluster_ci(exc_pct, syms, months, n_boot=1000, seed=42)
            else:
                ci_lo, ci_hi, pval = (np.nan, np.nan, np.nan)

            bw_valid = mature.loc[mature["base_width_W"] > 0, "base_width_W"] if n_mat else pd.Series(dtype=float)
            imp_valid = mature["prior_impulse_ret"].dropna() if n_mat else pd.Series(dtype=float)
            rec: Dict[str, Any] = {
                "tier": tier_tag,
                "regime": regime_filter,
                "arm": arm,
                "horizon_d": H,
                "signals_total": n_tot,
                "exec_rejected_n": n_exec_rej,
                "unver_fwd_excl_n": n_unver,
                "censored_n": n_cens,
                "mature_n": n_mat,
                "unique_issuers": int(mature["symbol"].nunique()) if n_mat else 0,
                "unique_dates": int(len(date_counts)),
                "distinct_months": n_months,
                "top1_date_pct": top1_pct,
                "top5_date_pct": top5_pct,
                "ended_mid_n": n_end,
                "mean_ret_pct": round(float(mature[r_col].mean() * 100.0), 3) if n_mat else np.nan,
                "mean_ret_wo_pct": round(float(mature[wo_col].mean() * 100.0), 3) if n_mat else np.nan,
                "median_ret_pct": round(float(mature[r_col].median() * 100.0), 3) if n_mat else np.nan,
                "p10_ret_pct": round(float(mature[r_col].quantile(0.10) * 100.0), 3) if n_mat else np.nan,
                "win_pct": round(float((mature[r_col] > 0).mean() * 100.0), 2) if n_mat else np.nan,
                "mean_mae_pct": round(float(mature[mae_col].mean() * 100.0), 2) if n_mat else np.nan,
                "excess_vs_samedate_pct": round(float(mature["excess"].mean() * 100.0), 3) if n_mat else np.nan,
                "ci_lo_pct": round(ci_lo, 3) if np.isfinite(ci_lo) else np.nan,
                "ci_hi_pct": round(ci_hi, 3) if np.isfinite(ci_hi) else np.nan,
                "p_val": round(pval, 4) if np.isfinite(pval) else np.nan,
                "mean_base_width_W": round(float(bw_valid.mean()), 2) if len(bw_valid) else np.nan,
                "mean_prior_imp_pct": round(float(imp_valid.mean() * 100.0), 2) if len(imp_valid) else np.nan,
            }
            if H in SHORT_HORIZONS:
                rec["mfe_high_pct"] = round(float(mature[f"mfe_high_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["up5_pct"] = round(float(mature[f"up5_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["up10_pct"] = round(float(mature[f"up10_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["up20_pct"] = round(float(mature[f"up20_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
            else:
                rec["hit_2x_pct"] = round(float(mature[f"hit_2x_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["hit_3x_pct"] = round(float(mature[f"hit_3x_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["hit_5x_pct"] = round(float(mature[f"hit_5x_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["hit_2x_raw_pct"] = round(float(mature[f"hit_2x_raw_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
            if H == 20:
                rec["up5_dn5_pct"] = round(float(mature["up5_dn5_20d"].mean() * 100.0), 2) if n_mat else np.nan
            if H == 60:
                rec["up10_dn5_pct"] = round(float(mature["up10_dn5_60d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["up20_dn10_pct"] = round(float(mature["up20_dn10_60d"].mean() * 100.0), 2) if n_mat else np.nan
                t10v = mature["time_to_10pct_60d"].dropna() if "time_to_10pct_60d" in mature.columns else pd.Series(dtype=float)
                rec["med_days_to_10pct"] = round(float(t10v.median()), 1) if len(t10v) else np.nan
            rows.append(rec)

    res = pd.DataFrame(rows)
    if not res.empty:
        res["bh_q"] = np.round(benjamini_hochberg(res["p_val"].to_numpy(float)), 4)
    return res


def _run_matched_battery(
    sig_out: pd.DataFrame,
    elig_out: pd.DataFrame,
    min_adt: float,
    regime_filter: str,
) -> pd.DataFrame:
    tier_tag = ">=10Cr" if min_adt >= 1.0e8 else ">=3Cr"
    s_pool = sig_out if regime_filter == "ALL" else sig_out[sig_out["regime_on"] == True]
    e_pool = elig_out if regime_filter == "ALL" else elig_out[elig_out["regime_on"] == True]

    s01 = s_pool[s_pool["strategy"] == "S01_FULL_IMPULSE_BASE_BO"].copy()
    s02 = s_pool[s_pool["strategy"] == "S02_NO_BUYING_FORCE_CTRL"].copy()
    s03 = s_pool[s_pool["strategy"] == "S03_ORDINARY_BO20_CTRL"].copy()

    # Non-S01 ablation / ordinary breakout control pools keyed on ("symbol", "date")
    s01_keys = set(zip(s01["symbol"].astype(str), pd.to_datetime(s01["signal_date"])))
    s02_clean = s02.drop(columns=["date"], errors="ignore").rename(columns={"signal_date": "date"}).copy()
    if not s02_clean.empty:
        k2 = [k not in s01_keys for k in zip(s02_clean["symbol"].astype(str), pd.to_datetime(s02_clean["date"]))]
        s02_clean = s02_clean.loc[k2].copy()
    s03_clean = s03.drop(columns=["date"], errors="ignore").rename(columns={"signal_date": "date"}).copy()
    if not s03_clean.empty:
        k3 = [k not in s01_keys for k in zip(s03_clean["symbol"].astype(str), pd.to_datetime(s03_clean["date"]))]
        s03_clean = s03_clean.loc[k3].copy()

    match_specs = [
        ("ELIG_RS252_Q", "rs252_q_3cr", e_pool),
        ("ELIG_RET21_Q", "ret21_q_3cr", e_pool),
        ("ELIG_RET63_Q", "ret63_q_3cr", e_pool),
        ("ELIG_MOM6M_Q", "mom6m_q_3cr", e_pool),
        ("S02_ABLATION_RS252_Q", "rs252_q_3cr", s02_clean),
        ("S03_BO20_RS252_Q", "rs252_q_3cr", s03_clean),
    ]
    rows: List[Dict[str, Any]] = []
    for ctrl_name, strata_col, ctrl_df in match_specs:
        for H in (10, 20, 40, 60, 126, 252):
            m = matched_control_spread(s01, ctrl_df, strata_col=strata_col, horizon=H, seed=42)
            rows.append({
                "tier": tier_tag,
                "regime": regime_filter,
                "arm": "S01_FULL_IMPULSE_BASE_BO",
                "control_type": ctrl_name,
                "strata_col": strata_col,
                "horizon_d": H,
                **m,
            })
    df = pd.DataFrame(rows)
    if not df.empty:
        df["bh_q"] = np.round(benjamini_hochberg(df["p_val"].to_numpy(float)), 4)
    return df


def _reconcile_and_summarize_backtest(
    arm_name: str,
    policy_label: str,
    strict_blocker: str,
    cfg: BacktestConfig,
    metrics: Dict[str, Any],
    trades_df: pd.DataFrame,
    exec_df: pd.DataFrame,
    nav_df: pd.DataFrame,
) -> Tuple[Dict[str, Any], pd.DataFrame]:
    # 1. Exact cash + NAV reconciliation check
    max_nav_eq_err = float(
        (nav_df["nav"] - (nav_df["cash"] + nav_df["holdings_val"] - nav_df["tax_payable"])).abs().max()
    ) if not nav_df.empty else 0.0
    net_cash_sum = float(exec_df["net_cash"].sum()) if not exec_df.empty else 0.0
    expected_final_cash = float(cfg.initial_capital) + net_cash_sum - float(metrics.get("total_tax_paid", 0.0))
    actual_final_cash = float(nav_df["cash"].iloc[-1]) if not nav_df.empty else float(cfg.initial_capital)
    cash_recon_err = abs(actual_final_cash - expected_final_cash)
    assert max_nav_eq_err < 1e-2, f"{arm_name} NAV accounting equation mismatch: {max_nav_eq_err}"
    assert cash_recon_err < 1e-2, f"{arm_name} final cash mismatch: {actual_final_cash} vs {expected_final_cash} (err={cash_recon_err})"

    # 2. Ex-Top1 and Ex-Top3 concentration stats
    if not trades_df.empty:
        sorted_pnl = trades_df["net_pnl"].sort_values(ascending=False).to_numpy(float)
        tot_trade_pnl = float(sorted_pnl.sum())
        ex_top1_pnl = float(sorted_pnl[1:].sum()) if len(sorted_pnl) > 1 else 0.0
        ex_top3_pnl = float(sorted_pnl[3:].sum()) if len(sorted_pnl) > 3 else 0.0
        top3_share_pct = round(100.0 * float(sorted_pnl[:3].sum()) / tot_trade_pnl, 2) if tot_trade_pnl > 0 else np.nan
        med_hold = round(float(trades_df["hold_days"].median()), 1)
    else:
        tot_trade_pnl, ex_top1_pnl, ex_top3_pnl, top3_share_pct, med_hold = 0.0, 0.0, 0.0, np.nan, np.nan

    # 3. Calendar-year returns table
    yearly_rows: List[Dict[str, Any]] = []
    if not nav_df.empty:
        n2 = nav_df.copy()
        n2["date"] = pd.to_datetime(n2["date"])
        n2["year"] = n2["date"].dt.year
        prev_end = float(cfg.initial_capital)
        for yr, g in n2.groupby("year", sort=True):
            end_nav = float(g["nav"].iloc[-1])
            peak = g["nav"].cummax()
            yr_mdd = float(((g["nav"] - peak) / peak).min() * 100.0)
            yr_ret = (end_nav / prev_end - 1.0) * 100.0 if prev_end > 0 else np.nan
            yearly_rows.append({
                "arm": arm_name,
                "policy": policy_label,
                "year": int(yr),
                "ret_pct": round(yr_ret, 2),
                "mdd_pct": round(yr_mdd, 2),
                "end_nav": round(end_nav, 2),
            })
            prev_end = end_nav
    yearly_df = pd.DataFrame(yearly_rows)
    yr_map = {r["year"]: r["ret_pct"] for r in yearly_rows}

    sortino_val = np.nan
    if not nav_df.empty and len(nav_df) > 1:
        dr = nav_df["nav"].pct_change().dropna().to_numpy(float)
        rf_d = 0.06 / 252.0
        ds = np.minimum(0.0, dr - rf_d)
        ds_dev = float(np.sqrt(np.mean(ds ** 2)) * np.sqrt(252.0))
        if ds_dev > 0:
            sortino_val = round((float(np.mean(dr)) * 252.0 - 0.06) / ds_dev, 3)

    stat_fees_val = float(metrics.get("total_statutory_fees", exec_df["fees"].sum() if not exec_df.empty else 0.0))

    summary = {
        "arm": arm_name,
        "policy": policy_label,
        "strict_blocker": strict_blocker,
        "final_nav": round(float(nav_df["nav"].iloc[-1]), 2) if not nav_df.empty else float(cfg.initial_capital),
        "cagr_pct": round(float(metrics.get("cagr_pct", np.nan)), 2),
        "max_dd_pct": round(float(metrics.get("max_drawdown_pct", metrics.get("max_dd_pct", np.nan))), 2),
        "sharpe": round(float(metrics.get("sharpe_ratio", metrics.get("sharpe", np.nan))), 3),
        "sortino": sortino_val,
        "total_trades": int(len(trades_df)),
        "win_pct": round(float((trades_df["net_pnl"] > 0).mean() * 100.0), 2) if not trades_df.empty else np.nan,
        "profit_factor": round(float(metrics.get("profit_factor", np.nan)), 2),
        "med_hold_days": med_hold,
        "avg_open_pos": round(float(nav_df["open_positions"].mean()), 2) if not nav_df.empty else 0.0,
        "skipped_orders": int(metrics.get("skipped_orders", 0)),
        "total_fees": round(stat_fees_val, 2),
        "total_slippage": round(float(metrics.get("total_slippage", 0.0)), 2),
        "total_tax_paid": round(float(metrics.get("total_tax_paid", 0.0)), 2),
        "tot_closed_pnl": round(tot_trade_pnl, 2),
        "ex_top1_closed_pnl": round(ex_top1_pnl, 2),
        "ex_top3_closed_pnl": round(ex_top3_pnl, 2),
        "top3_profit_share_pct": top3_share_pct,
        "cash_recon_err": round(cash_recon_err, 6),
        "max_nav_eq_err": round(max_nav_eq_err, 6),
        "yr_2022_pct": yr_map.get(2022, np.nan),
        "yr_2023_pct": yr_map.get(2023, np.nan),
        "yr_2024_pct": yr_map.get(2024, np.nan),
        "yr_2025_pct": yr_map.get(2025, np.nan),
        "yr_2026_pct": yr_map.get(2026, np.nan),
    }
    return summary, yearly_df


def _run_portfolio_arm(
    arm_name: str,
    strat_factory: Any,
    base_cfg: BacktestConfig,
    universe_raw: Dict[str, pd.DataFrame],
    start_date: str,
    end_date: str,
) -> Tuple[List[Dict[str, Any]], List[pd.DataFrame], Dict[str, pd.DataFrame], Dict[str, pd.DataFrame]]:
    summaries: List[Dict[str, Any]] = []
    yearlies: List[pd.DataFrame] = []
    saved_trades: Dict[str, pd.DataFrame] = {}
    saved_navs: Dict[str, pd.DataFrame] = {}

    # 1. Always attempt strict production-integrity policies FIRST
    strict_cfg = dataclasses.replace(
        base_cfg,
        missing_held_bar_policy="strict",
        fractional_entitlement_policy="strict",
        unverified_share_action_policy="strict",
    )
    strict_blocker = "NONE"
    print(f"[{arm_name}] Trying strict policy...", flush=True)
    try:
        strat = strat_factory(strict_cfg)
        metrics, trades, _, execs, nav = BacktestEngine(config=strict_cfg, strategy=strat).run(
            universe=universe_raw, eval_start_date=start_date, eval_end_date=end_date, save_results=False
        )
        s_row, y_df = _reconcile_and_summarize_backtest(arm_name, "strict", strict_blocker, strict_cfg, metrics, trades, execs, nav)
        summaries.append(s_row)
        yearlies.append(y_df)
        saved_trades[f"{arm_name}_strict"] = trades
        saved_navs[f"{arm_name}_strict"] = nav
        return summaries, yearlies, saved_trades, saved_navs
    except Exception as exc:
        strict_blocker = str(exc)
        print(f"[{arm_name}] strict policy halted explicitly: {strict_blocker}", flush=True)

    # 2. Explicit bounded research sensitivity ONLY after recording exact strict blocker
    for miss_pol in ("write_off", "last_close"):
        t_pol = time.time()
        print(f"[{arm_name}] Running bounded_{miss_pol} sensitivity...", flush=True)
        cfg_b = dataclasses.replace(
            base_cfg,
            missing_held_bar_policy=miss_pol,
            fractional_entitlement_policy="floor_no_cash",
            unverified_share_action_policy="ignore",
        )
        pol_label = f"bounded_{miss_pol}"
        strat_b = strat_factory(cfg_b)
        metrics, trades, _, execs, nav = BacktestEngine(config=cfg_b, strategy=strat_b).run(
            universe=universe_raw, eval_start_date=start_date, eval_end_date=end_date, save_results=False
        )
        s_row, y_df = _reconcile_and_summarize_backtest(arm_name, pol_label, strict_blocker, cfg_b, metrics, trades, execs, nav)
        summaries.append(s_row)
        yearlies.append(y_df)
        saved_trades[f"{arm_name}_{pol_label}"] = trades
        saved_navs[f"{arm_name}_{pol_label}"] = nav
        print(f"[{arm_name}] {pol_label} done in {time.time() - t_pol:.1f}s (NAV={s_row['final_nav']}, trades={s_row['total_trades']}).", flush=True)

    return summaries, yearlies, saved_trades, saved_navs


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase A (2022-2026) Impulse Consolidation study.")
    parser.add_argument("--warmup-start", default="2020-06-01")
    parser.add_argument("--start-date", default="2022-01-01")
    parser.add_argument("--end-date", default=None)
    parser.add_argument("--smoke", action="store_true", help="Run fast smoke test on top 40 liquid symbols (through 2023-09-30).")
    args = parser.parse_args()
    if args.end_date is None:
        args.end_date = "2023-09-30" if args.smoke else "2026-10-30"

    t0 = time.time()
    out_dir = OUT_DIR / ("smoke" if args.smoke else "phase_a_2022_2026")
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading panel {V2_PANEL} ({args.warmup_start} .. {args.end_date})...", flush=True)
    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= pd.Timestamp(args.warmup_start)) & (panel["date"] <= pd.Timestamp(args.end_date))].copy()
    panel = panel.sort_values(["symbol", "date"]).reset_index(drop=True)

    if args.smoke:
        med_to = panel[panel["date"] >= pd.Timestamp(args.start_date)].groupby("symbol")["turnover"].median().sort_values(ascending=False)
        keep_syms = set(med_to.head(40).index.tolist())
        panel = panel[panel["symbol"].isin(keep_syms)].copy()
        print(f"[SMOKE] Filtered to top {len(keep_syms)} symbols through {args.end_date} ({len(panel):,} rows).", flush=True)
    else:
        print(f"Panel slice loaded: {panel['symbol'].nunique():,} symbols, {len(panel):,} rows ({time.time() - t0:.1f}s).", flush=True)

    bench_close = load_benchmark_close()
    regime_series = load_regime_series(bench_close)

    # Compute features per symbol cleanly & assemble raw BacktestEngine universe dict
    feat_parts: List[pd.DataFrame] = []
    universe_raw: Dict[str, pd.DataFrame] = {}
    t_feat = time.time()
    for sym, grp in panel.groupby("symbol", sort=False):
        g_raw = grp.sort_values("date").reset_index(drop=True)
        universe_raw[str(sym)] = g_raw
        feat_parts.append(compute_impulse_consolidation_features(g_raw))
    panel_feat = pd.concat(feat_parts, ignore_index=True)
    print(f"Causal features computed in {time.time() - t_feat:.1f}s.", flush=True)

    # Slice strictly to evaluation start date for event study signal extraction + forward outcomes
    panel_eval = panel_feat[panel_feat["date"] >= pd.Timestamp(args.start_date)].copy()
    t_out = time.time()
    outcomes_df = attach_outcomes_to_panel(panel_eval, horizons=HORIZONS, slippage_pct=0.002, panel_end_date=pd.Timestamp(args.end_date))
    print(f"Canonical outcomes attached across {len(outcomes_df):,} rows in {time.time() - t_out:.1f}s.", flush=True)

    # Part 1: Event study across >=3Cr and >=10Cr, ALL and REGIME_ON
    summary_parts: List[pd.DataFrame] = []
    matched_parts: List[pd.DataFrame] = []
    for tier_adt, tier_name in ((3.0e7, "3cr"), (1.0e8, "10cr")):
        sigs = extract_deduplicated_signals(panel_eval, min_adt=tier_adt, cooldown_bars=63, regime_series=regime_series)
        if sigs.empty:
            print(f"[WARN] Zero signals for tier {tier_name}", flush=True)
            continue
        sig_out = sigs.merge(outcomes_df.rename(columns={"date": "signal_date"}), on=["symbol", "signal_date"], how="left")
        sig_out.to_csv(out_dir / f"signals_ledger_{tier_name}.csv", index=False)

        elig_pool = panel_eval.loc[panel_eval["adt50m"] >= tier_adt, ["symbol", "date", "ret_252", "ret_21", "ret_63", "mom_6m"]].copy()
        rmap = regime_series.to_dict()
        elig_pool["regime_on"] = elig_pool["date"].map(lambda d: rmap.get(pd.Timestamp(d), np.nan))
        for src_c, q_c in (("ret_252", "rs252_q_3cr"), ("ret_21", "ret21_q_3cr"), ("ret_63", "ret63_q_3cr"), ("mom_6m", "mom6m_q_3cr")):
            elig_pool[q_c] = np.nan
            m = elig_pool[src_c].notna()
            if m.any():
                elig_pool.loc[m, q_c] = (
                    elig_pool.loc[m].groupby("date")[src_c].rank(pct=True, method="average").mul(5.0).apply(np.ceil).clip(1, 5)
                )
        elig_out = elig_pool.merge(outcomes_df, on=["symbol", "date"], how="inner")

        for reg_filter in ("ALL", "REGIME_ON"):
            summary_parts.append(summarize_tier_regime(sig_out, elig_out, tier_adt, reg_filter, HORIZONS))
            matched_parts.append(_run_matched_battery(sig_out, elig_out, tier_adt, reg_filter))

    event_summary_df = pd.concat(summary_parts, ignore_index=True) if summary_parts else pd.DataFrame()
    matched_df = pd.concat(matched_parts, ignore_index=True) if matched_parts else pd.DataFrame()
    event_summary_df.to_csv(out_dir / "signal_event_study_summary.csv", index=False)
    matched_df.to_csv(out_dir / "matched_control_comparison.csv", index=False)
    print(f"Saved Part 1 event-study CSVs ({len(event_summary_df)} summary rows, {len(matched_df)} matched rows).", flush=True)

    # Part 2: BacktestEngine portfolio comparisons (>= Rs 10 Cr)
    base_common = BacktestConfig(
        initial_capital=100_000.0,
        portfolio_size=15,
        max_open_positions=15,
        rebalance_hold_rank_buffer=1500,
        rebalance_frequency="MONTHLY",
        min_turnover_50d=0.0,
        min_price=0.0,
        slippage_pct=0.002,
        unaffordable_policy="TRY_NEXT",
        enforce_pit_universe=False,
        pit_top_n_liquidity=0,
        brokerage_per_order=0.0,
        dp_charge_sell=14.75,
        max_volume_participation_pct=0.10,
        deduct_annual_tax=True,
        tax_model="india_fy",
    )
    cfg_daily = dataclasses.replace(base_common, rebalance_frequency="DAILY")

    bt_specs = [
        ("B0_PROD_TM", base_common, lambda c: TrendMomentumPITStrategy(config=c, benchmark=bench_close, use_regime=True)),
        ("B1_IMPULSE_BO_EMA100", cfg_daily, lambda c: ImpulseConsolidationStrategy(config=c, benchmark=bench_close, exit_mode="EMA100", use_regime=True)),
        ("B2_IMPULSE_BO_SMA150", cfg_daily, lambda c: ImpulseConsolidationStrategy(config=c, benchmark=bench_close, exit_mode="SMA150", use_regime=True)),
    ]
    bt_summaries: List[Dict[str, Any]] = []
    bt_yearlies: List[pd.DataFrame] = []
    for arm_name, cfg_arm, factory in bt_specs:
        t_bt = time.time()
        print(f"Running BacktestEngine for {arm_name}...", flush=True)
        s_rows, y_dfs, tr_map, nv_map = _run_portfolio_arm(
            arm_name, factory, cfg_arm, universe_raw, args.start_date, args.end_date
        )
        bt_summaries.extend(s_rows)
        bt_yearlies.extend(y_dfs)
        for tag, df_tr in tr_map.items():
            df_tr.to_csv(out_dir / f"trades_{tag}.csv", index=False)
        for tag, df_nv in nv_map.items():
            df_nv.to_csv(out_dir / f"nav_{tag}.csv", index=False)
        print(f"Finished {arm_name} in {time.time() - t_bt:.1f}s.", flush=True)

    bt_sum_df = pd.DataFrame(bt_summaries)
    bt_yr_df = pd.concat(bt_yearlies, ignore_index=True) if bt_yearlies else pd.DataFrame()
    bt_sum_df.to_csv(out_dir / "backtest_summary.csv", index=False)
    bt_yr_df.to_csv(out_dir / "backtest_yearly_returns.csv", index=False)

    # Save SHA-256 provenance manifest
    manifest: Dict[str, Any] = {
        "study": "impulse_consolidation_2026_12",
        "smoke": bool(args.smoke),
        "window": {"warmup_start": args.warmup_start, "start_date": args.start_date, "end_date": args.end_date},
        "panel_path": str(V2_PANEL),
        "panel_sha256": sha256_file(V2_PANEL),
        "files_sha256": {
            "PROTOCOL.md": sha256_file(STUDY_DIR / "PROTOCOL.md"),
            "detector.py": sha256_file(STUDY_DIR / "detector.py"),
            "run_phase_a_study.py": sha256_file(STUDY_DIR / "run_phase_a_study.py"),
            "test_impulse_consolidation.py": sha256_file(STUDY_DIR / "test_impulse_consolidation.py"),
        },
        "outputs_sha256": {},
    }
    for fp in sorted(out_dir.glob("*")):
        if fp.is_file() and fp.name != "manifest.json":
            manifest["outputs_sha256"][fp.name] = sha256_file(fp)
    with (out_dir / "manifest.json").open("w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)

    print(f"Done in {time.time() - t0:.1f}s -> {out_dir}", flush=True)


if __name__ == "__main__":
    main()
