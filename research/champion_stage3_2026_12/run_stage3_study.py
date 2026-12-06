"""Stage 3 Final Champion-Challenger Portfolio Validation Runner (`2022-2026` & `2007-2021`).

Executes E0_NATIVE, E1_TWO_CLOSE_EMA100, and E2_THREE_PCT_EMA100 inside untouched production
`BacktestEngine` across primary, capital, policy (`write_off` / `last_close`), `2x` slippage,
and targeted unresolved corporate-action sensitivity configurations. Exports all §14 deliverables.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from evaluate_signals import V2_PANEL, load_benchmark_close, sha256_file
import attribution_core as ac
import stage3_core as c3
import stage3_strategies as s3

OUT_DIR = REPO_ROOT / "results" / "research" / "champion_stage3_2026_12"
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


def _cfg(
    capital: float = 100_000.0,
    miss_policy: str = "write_off",
    unver_policy: str = "accept_factor",
) -> BacktestConfig:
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
        missing_held_bar_policy=miss_policy,
        fractional_entitlement_policy="floor_no_cash",
        unverified_share_action_policy=unver_policy,
    )


def _make_strat(
    arm: str,
    cfg: BacktestConfig,
    bench: pd.Series,
    cost_mult: float,
    ind_cache: Dict[str, pd.DataFrame],
):
    if arm == "E0":
        return s3.Stage3E0NativeStrategy(
            config=cfg, benchmark=bench, use_regime=True, cost_mult=cost_mult, precomputed_indicators=ind_cache
        )
    if arm == "E1":
        return s3.Stage3E1TwoCloseStrategy(
            config=cfg, benchmark=bench, use_regime=True, cost_mult=cost_mult, precomputed_indicators=ind_cache
        )
    if arm == "E2":
        return s3.Stage3E2ThreePctStrategy(
            config=cfg, benchmark=bench, use_regime=True, cost_mult=cost_mult, precomputed_indicators=ind_cache
        )
    raise ValueError(f"Unknown arm: {arm}")


def _extract_unresolved_events(
    arm: str,
    era: str,
    cap_tier: str,
    miss_pol: str,
    cost_mult: float,
    metrics: Dict[str, Any],
    tr_full: pd.DataFrame,
    uni_ind: Dict[str, pd.DataFrame],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    # 1. Data-ended closures (`RESEARCH_*_DATA_ENDED`)
    ended = tr_full[tr_full["exit_reason"].astype(str).str.contains("DATA_ENDED")]
    for _, r in ended.iterrows():
        rows.append({
            "era": era, "capital_tier": cap_tier, "miss_policy": miss_pol, "cost_mult": cost_mult, "arm": arm,
            "event_type": str(r["exit_reason"]), "symbol": str(r["symbol"]),
            "event_date": str(r["exit_date"]), "entry_date": str(r["entry_date"]),
            "outlay_inr": float(r["outlay"]), "net_pnl_inr": float(r["net_pnl"]),
            "detail": f"hold_days={r['hold_days']}",
        })
    # 2. Corporate action events (verified + unverified + fractional) during holding
    for ev in metrics.get("corporate_action_ledger", []):
        sym = str(ev["symbol"])
        dt = pd.Timestamp(ev["date"])
        df_s = uni_ind.get(sym)
        is_ver = False
        if df_s is not None:
            sub = df_s[df_s["date"] == dt]
            if not sub.empty and "share_action_verified" in sub.columns:
                is_ver = bool(sub["share_action_verified"].iloc[0])
        exact_new = float(ev["old_shares"]) * float(ev["ratio"])
        is_frac = not np.isclose(exact_new, round(exact_new), atol=1e-7)
        if (not is_ver) or is_frac:
            # Find position PnL if closed/open covering dt
            m_pos = tr_full[(tr_full["symbol"] == sym) & (tr_full["entry_date"] <= str(ev["date"])) & (tr_full["exit_date"] >= str(ev["date"]))]
            pos_pnl = float(m_pos["net_pnl"].iloc[0]) if not m_pos.empty else np.nan
            rows.append({
                "era": era, "capital_tier": cap_tier, "miss_policy": miss_pol, "cost_mult": cost_mult, "arm": arm,
                "event_type": "UNVERIFIED_SHARE_ACTION" if not is_ver else "FRACTIONAL_SHARE_ENTITLEMENT",
                "symbol": sym, "event_date": str(ev["date"]),
                "entry_date": str(m_pos["entry_date"].iloc[0]) if not m_pos.empty else "",
                "outlay_inr": float(m_pos["outlay"].iloc[0]) if not m_pos.empty else np.nan,
                "net_pnl_inr": pos_pnl,
                "detail": f"ratio={ev['ratio']:.4f}, old_sh={ev['old_shares']}->new_sh={ev['new_shares']}, ver={is_ver}, frac={is_frac}",
            })
    return rows


def main() -> None:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"Loading panel {V2_PANEL}...", flush=True)
    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= "2006-01-01") & (panel["date"] <= "2026-10-30")].sort_values(["symbol", "date"]).reset_index(drop=True)

    uni_raw_all: Dict[str, pd.DataFrame] = {str(s): g.reset_index(drop=True) for s, g in panel.groupby("symbol", sort=False)}
    bench = load_benchmark_close()
    bench_sma200 = bench.rolling(200, min_periods=200).mean()

    print("Computing TrendMomentumPIT indicators across full 2006-2026 universe...", flush=True)
    cfg_ref = _cfg(100_000.0)
    uni_ind_all = ac.build_champion_universe_indicators(uni_raw_all, bench, cfg_ref)
    print(f"Indicators computed across {len(uni_ind_all):,} symbols in {time.time() - t0:.1f}s.", flush=True)

    # Universe slices (note raw panels sliced cleanly for 2007-2021 so timeline ends cleanly at 2021-12-31)
    uni_raw_22 = {
        s: g[g["date"] >= "2020-01-01"].reset_index(drop=True)
        for s, g in uni_raw_all.items()
        if (g["date"] >= "2020-01-01").any()
    }
    uni_ind_22 = {
        s: g[g["date"] >= "2020-01-01"].reset_index(drop=True)
        for s, g in uni_ind_all.items()
        if s in uni_raw_22
    }
    uni_raw_07 = {
        s: g[(g["date"] >= "2006-01-01") & (g["date"] <= "2021-12-31")].reset_index(drop=True)
        for s, g in uni_raw_all.items()
        if ((g["date"] >= "2006-01-01") & (g["date"] <= "2021-12-31")).any()
    }
    uni_ind_07 = {
        s: g[(g["date"] >= "2006-01-01") & (g["date"] <= "2021-12-31")].reset_index(drop=True)
        for s, g in uni_ind_all.items()
        if s in uni_raw_07
    }

    # 1. Exact parity verification: Stage3E0NativeStrategy vs untouched TrendMomentumPITStrategy
    print("Verifying exact parity: Stage3E0NativeStrategy vs untouched TrendMomentumPITStrategy (2022-26 CAP_100K)...", flush=True)
    m_raw, tr_raw, ord_raw, ex_raw, nav_raw = BacktestEngine(
        TrendMomentumPITStrategy(config=cfg_ref, benchmark=bench, use_regime=True), cfg_ref
    ).run(uni_raw_22, eval_start_date="2022-01-01", eval_end_date="2026-10-30", save_results=False)
    m_e0p, tr_e0p, ord_e0p, ex_e0p, nav_e0p = BacktestEngine(
        _make_strat("E0", cfg_ref, bench, 1.0, uni_ind_22), cfg_ref
    ).run(uni_raw_22, eval_start_date="2022-01-01", eval_end_date="2026-10-30", save_results=False)
    assert abs(m_raw["ending_nav"] - m_e0p["ending_nav"]) < 1e-6, f"Parity diff: {m_raw['ending_nav']} vs {m_e0p['ending_nav']}"
    assert abs(m_e0p["ending_nav"] - 272535.81) < 0.02, f"Stage 1 baseline diff: {m_e0p['ending_nav']}"
    pd.testing.assert_frame_equal(ord_raw, ord_e0p)
    pd.testing.assert_frame_equal(ex_raw, ex_e0p)
    print(f"Parity verified exact: NAV={m_e0p['ending_nav']:,.2f}, CAGR={m_e0p['cagr_pct']:.2f}% ({time.time() - t0:.1f}s).", flush=True)

    summary_rows: List[Dict[str, Any]] = []
    dd_rows: List[Dict[str, Any]] = []
    annual_parts: List[pd.DataFrame] = []
    rolling_parts: List[pd.DataFrame] = []
    crowding_rows: List[Dict[str, Any]] = []
    conc_parts: List[pd.DataFrame] = []
    unres_rows: List[Dict[str, Any]] = []
    nav_exports: List[pd.DataFrame] = []
    trade_exports: List[pd.DataFrame] = []

    def _run_suite(
        era: str,
        cap_tier: str,
        cap_val: float,
        miss_pol: str,
        cost_mult: float,
        u_raw: Dict[str, pd.DataFrame],
        u_ind: Dict[str, pd.DataFrame],
        s_dt: str,
        e_dt: str,
        export_ledgers: bool = False,
        extra_tag: str = "",
    ) -> Dict[str, Dict[str, Any]]:
        c_obj = _cfg(cap_val, miss_policy=miss_pol)
        res_by_arm: Dict[str, Dict[str, Any]] = {}
        nav_by_arm: Dict[str, pd.DataFrame] = {}
        tr_by_arm: Dict[str, pd.DataFrame] = {}

        for arm in ("E0", "E1", "E2"):
            print(f"Running {era} {cap_tier} {miss_pol} slip={cost_mult:.1f}x{extra_tag} :: {arm}...", flush=True)
            st = _make_strat(arm, c_obj, bench, cost_mult, u_ind)
            m, tr, od, ex, nv = BacktestEngine(st, c_obj).run(
                u_raw, eval_start_date=s_dt, eval_end_date=e_dt, save_results=False
            )
            lbl_era = f"{era}{extra_tag}"
            sum_r, dd_r, tr_full = c3.compute_full_portfolio_metrics(
                arm_label=arm, era_label=lbl_era, capital_tier=cap_tier, miss_policy=miss_pol,
                cost_mult=cost_mult, cfg=c_obj, metrics=m, trades_df=tr, order_df=od, exec_df=ex,
                nav_df=nv, bench=bench, bench_sma200=bench_sma200, uni_ind=u_ind,
                eval_end_dt=pd.Timestamp(e_dt),
                extra_meta={"validation_scope": "INSPECTED_HISTORICAL_VALIDATION_NOT_UNTOUCHED_OOS" if "2007_2021" in era else "DISCOVERY_2022_2026_INSPECTED"},
            )
            summary_rows.append(sum_r)
            dd_rows.append(dd_r)
            nav_by_arm[arm] = nv
            tr_by_arm[arm] = tr_full
            unres_rows.extend(_extract_unresolved_events(arm, lbl_era, cap_tier, miss_pol, cost_mult, m, tr_full, u_ind))
            res_by_arm[arm] = {"metrics": m, "summary": sum_r, "tr_full": tr_full, "nav": nv}

            if export_ledgers:
                n_exp = nv[["date", "cash", "holdings_val", "nav", "open_positions"]].copy()
                n_exp["arm"] = arm; n_exp["era"] = lbl_era; n_exp["capital_tier"] = cap_tier
                n_exp["miss_policy"] = miss_pol; n_exp["cost_mult"] = cost_mult
                nav_exports.append(n_exp)
                t_exp = tr_full.copy()
                t_exp["arm"] = arm; t_exp["era"] = lbl_era; t_exp["capital_tier"] = cap_tier
                t_exp["miss_policy"] = miss_pol; t_exp["cost_mult"] = cost_mult
                trade_exports.append(t_exp)

        lbl_era = f"{era}{extra_tag}"
        annual_parts.append(c3.compute_annual_and_subperiod_rows(lbl_era, cap_tier, miss_pol, cost_mult, nav_by_arm, cap_val, bench, bench_sma200))
        if cost_mult == 1.0:
            roll = c3.compute_rolling_performance(lbl_era, cap_tier, miss_pol, nav_by_arm)
            if not roll.empty:
                rolling_parts.append(roll)
        for ch_arm in ("E1", "E2"):
            crowding_rows.append(c3.compute_exit_and_crowding_attribution(lbl_era, cap_tier, miss_pol, ch_arm, tr_by_arm["E0"], tr_by_arm[ch_arm]))
        conc_parts.append(c3.compute_three_way_issuer_concentration(lbl_era, cap_tier, miss_pol, cost_mult, tr_by_arm))
        return res_by_arm

    # 2. Primary Discovery (2022-2026) Suites
    _run_suite("2022_2026", "CAP_100K", 100_000.0, "write_off", 1.0, uni_raw_22, uni_ind_22, "2022-01-01", "2026-10-30", export_ledgers=True)
    _run_suite("2022_2026", "CAP_50K", 50_000.0, "write_off", 1.0, uni_raw_22, uni_ind_22, "2022-01-01", "2026-10-30", export_ledgers=True)
    _run_suite("2022_2026", "CAP_100K", 100_000.0, "last_close", 1.0, uni_raw_22, uni_ind_22, "2022-01-01", "2026-10-30", export_ledgers=False)
    _run_suite("2022_2026", "CAP_50K", 50_000.0, "last_close", 1.0, uni_raw_22, uni_ind_22, "2022-01-01", "2026-10-30", export_ledgers=False)
    _run_suite("2022_2026", "CAP_100K", 100_000.0, "write_off", 2.0, uni_raw_22, uni_ind_22, "2022-01-01", "2026-10-30", export_ledgers=False)

    # 3. Historical Validation (2007-2021 continuous) Suites
    res_07_wo = _run_suite("HIST_2007_2021", "CAP_100K", 100_000.0, "write_off", 1.0, uni_raw_07, uni_ind_07, "2007-01-01", "2021-12-31", export_ledgers=True)
    _run_suite("HIST_2007_2021", "CAP_100K", 100_000.0, "last_close", 1.0, uni_raw_07, uni_ind_07, "2007-01-01", "2021-12-31", export_ledgers=False)
    _run_suite("HIST_2007_2021", "CAP_100K", 100_000.0, "write_off", 2.0, uni_raw_07, uni_ind_07, "2007-01-01", "2021-12-31", export_ledgers=False)

    # 4. Bounded 2007-2021 CAP_50K sensitivity if E1 or E2 beat E0 in 2007-2021 CAP_100K
    e0_07_cagr = res_07_wo["E0"]["summary"]["cagr_pct"]
    if res_07_wo["E1"]["summary"]["cagr_pct"] > e0_07_cagr or res_07_wo["E2"]["summary"]["cagr_pct"] > e0_07_cagr:
        _run_suite("HIST_2007_2021", "CAP_50K", 50_000.0, "write_off", 1.0, uni_raw_07, uni_ind_07, "2007-01-01", "2021-12-31", export_ledgers=True)

    # 5. Bounded HINDSIGHT_CONDITIONED unresolved CA sensitivity (excluding ADANIENT in 2007-2021) per §9
    u_raw_07_no_ad = {k: v for k, v in uni_raw_07.items() if k != "ADANIENT"}
    u_ind_07_no_ad = {k: v for k, v in uni_ind_07.items() if k != "ADANIENT"}
    _run_suite(
        "HIST_2007_2021", "CAP_100K", 100_000.0, "write_off", 1.0, u_raw_07_no_ad, u_ind_07_no_ad,
        "2007-01-01", "2021-12-31", export_ledgers=False, extra_tag="_HINDSIGHT_EX_ADANIENT",
    )

    # Export all required deliverable CSVs
    sum_df = pd.DataFrame(summary_rows)
    dd_df = pd.DataFrame(dd_rows)
    ann_df = pd.concat(annual_parts, ignore_index=True)
    roll_df = pd.concat(rolling_parts, ignore_index=True) if rolling_parts else pd.DataFrame()
    crowd_df = pd.DataFrame(crowding_rows)
    conc_df = pd.concat(conc_parts, ignore_index=True)
    unres_df = pd.DataFrame(unres_rows)

    cap_sens_df = sum_df[np.isclose(sum_df["cost_mult"], 1.0) & (sum_df["miss_policy"] == "write_off") & (~sum_df["era"].str.contains("EX_ADANIENT"))].copy()
    exec_sens_df = sum_df[sum_df["capital_tier"] == "CAP_100K"].copy()

    e3_df = pd.read_csv(OUT_DIR / "e3_qualification.csv")
    reg_df = c3.evaluate_stage3_decision_gates(sum_df, conc_df, e3_df)

    sum_df.to_csv(OUT_DIR / "champion_challenger_summary.csv", index=False)
    ann_df.to_csv(OUT_DIR / "annual_returns.csv", index=False)
    roll_df.to_csv(OUT_DIR / "rolling_performance.csv", index=False)
    dd_df.to_csv(OUT_DIR / "drawdown_comparison.csv", index=False)
    crowd_df.to_csv(OUT_DIR / "trade_and_exit_attribution.csv", index=False)
    conc_df.to_csv(OUT_DIR / "incremental_issuer_contributions.csv", index=False)
    cap_sens_df.to_csv(OUT_DIR / "capital_sensitivity.csv", index=False)
    exec_sens_df.to_csv(OUT_DIR / "execution_and_cost_sensitivity.csv", index=False)
    unres_df.to_csv(OUT_DIR / "unresolved_data_events.csv", index=False)
    reg_df.to_csv(OUT_DIR / "challenger_decision_register.csv", index=False)

    pd.concat(nav_exports, ignore_index=True).to_csv(OUT_DIR / "stage3_daily_nav_compact.csv.gz", index=False, compression="gzip")
    pd.concat(trade_exports, ignore_index=True).to_csv(OUT_DIR / "stage3_trade_ledger_compact.csv.gz", index=False, compression="gzip")

    manifest = {
        "study": "champion_stage3_2026_12",
        "stage": "STAGE_3_FINAL_CHAMPION_CHALLENGER_PORTFOLIO_VALIDATION",
        "panel_path": str(V2_PANEL),
        "panel_sha256": sha256_file(V2_PANEL),
        "prod_files_sha256": {pf: sha256_file(REPO_ROOT / pf) for pf in PROD_FILES},
        "stage3_files_sha256": {f.name: sha256_file(f) for f in sorted(STUDY_DIR.glob("*")) if f.is_file() and f.suffix in (".py", ".md")},
        "outputs_sha256": {f.name: sha256_file(f) for f in sorted(OUT_DIR.glob("*")) if f.is_file() and f.name != "manifest.json"},
        "elapsed_sec": round(time.time() - t0, 1),
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"\nStage 3 Study complete in {time.time() - t0:.1f}s -> {OUT_DIR}", flush=True)
    print("\nDecision Register Preview:\n", reg_df.to_string(index=False), flush=True)


if __name__ == "__main__":
    main()
