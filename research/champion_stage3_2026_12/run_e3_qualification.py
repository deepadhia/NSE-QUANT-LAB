"""Focused §7 E3 Paired Qualification on Stage 2 caches & ledgers (run before any Stage 3 E3 replay)."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Set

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
from evaluate_signals import V2_PANEL, load_benchmark_close
import attribution_core as ac
import stage3_strategies as s3

OUT_DIR = REPO_ROOT / "results" / "research" / "champion_stage3_2026_12"
S2_OUT = REPO_ROOT / "results" / "research" / "champion_stage2_2026_12"
S1_OUT = REPO_ROOT / "results" / "research" / "champion_winner_attribution_2026_12"


def _cfg(cap: float = 100_000.0) -> BacktestConfig:
    return BacktestConfig(
        initial_capital=float(cap),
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


def main() -> None:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    re_df = pd.read_csv(S2_OUT / "track_b_reentry_paths.csv.gz")
    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= "2006-01-01") & (panel["date"] <= "2026-10-30")].sort_values(["symbol", "date"]).reset_index(drop=True)
    uni_raw = {str(s): g.reset_index(drop=True) for s, g in panel.groupby("symbol", sort=False)}
    bench = load_benchmark_close()
    cfg = _cfg(100_000.0)
    uni_ind = ac.build_champion_universe_indicators(uni_raw, bench, cfg)
    print(f"Indicators ready across {len(uni_ind):,} symbols in {time.time() - t0:.1f}s.", flush=True)

    # 2022-2026 top-15 scheduled candidate map & daily target_alloc from Stage 1 ledgers
    cand22 = pd.read_csv(S1_OUT / "decision_candidate_ledger.csv.gz")
    cand22 = cand22[cand22["replay"] == "CAP_100K_bounded_write_off"]
    cand22["decision_date"] = pd.to_datetime(cand22["decision_date"])
    top15_22: Dict[pd.Timestamp, Set[str]] = {
        dt: set(grp.loc[grp["tm_rank_overall"] <= 15, "symbol"].astype(str))
        for dt, grp in cand22.groupby("decision_date")
    }

    strat_e0 = s3.Stage3E0NativeStrategy(config=cfg, benchmark=bench, use_regime=True, precomputed_indicators=uni_ind)
    _, _, _, _, nav22 = BacktestEngine(strat_e0, cfg).run(
        uni_raw, eval_start_date="2022-01-01", eval_end_date="2026-10-30", save_results=False
    )
    nav22["date"] = pd.to_datetime(nav22["date"])
    alloc22 = {pd.Timestamp(r["date"]): float(r["nav"]) / 15.0 for _, r in nav22.iterrows()}
    ex22 = [pd.Timestamp(d) for d in sorted(nav22["date"].unique())]

    # 2007-2021 native baseline states & top-15 map on d_re_sched dates
    uni_raw_07 = {
        s: g[(g["date"] >= "2006-01-01") & (g["date"] <= "2021-12-31")].reset_index(drop=True)
        for s, g in uni_raw.items()
        if ((g["date"] >= "2006-01-01") & (g["date"] <= "2021-12-31")).any()
    }
    uni_ind_07 = {
        s: g[(g["date"] >= "2006-01-01") & (g["date"] <= "2021-12-31")].reset_index(drop=True)
        for s, g in uni_ind.items()
        if s in uni_raw_07
    }
    strat_07 = s3.Stage3E0NativeStrategy(config=cfg, benchmark=bench, use_regime=True, precomputed_indicators=uni_ind_07)
    _, _, _, _, nav07 = BacktestEngine(strat_07, cfg).run(
        uni_raw_07, eval_start_date="2007-01-01", eval_end_date="2021-12-31", save_results=False
    )
    nav07["date"] = pd.to_datetime(nav07["date"])
    alloc07 = {pd.Timestamp(r["date"]): float(r["nav"]) / 15.0 for _, r in nav07.iterrows()}
    ex07 = [pd.Timestamp(d) for d in sorted(nav07["date"].unique())]

    re_07 = re_df[re_df["era"] == "HIST_2007_2021_100K_WRITE_OFF"].copy()
    sched_dts_07_need = sorted({pd.Timestamp(d) for d in pd.to_datetime(re_07["d_re_sched"]).dropna()})
    top15_07: Dict[pd.Timestamp, Set[str]] = {}
    for dt in sched_dts_07_need:
        sel = strat_07.select_entry_candidates(uni_ind_07, dt, {}, cfg)
        top15_07[dt] = set(sel.head(15).index.astype(str)) if not sel.empty else set()

    all_rows, sum_rows = [], []
    re_22 = re_df[re_df["era"] == "2022_2026_100K_WRITE_OFF"].copy()
    for pol in ("write_off", "last_close"):
        df_22, s_22 = s3.qualify_e3_paired(
            re_22, uni_ind, ex22, strat_e0, cfg, "2022_2026_100K", pd.Timestamp("2026-10-30"),
            top15_22, alloc22, horizon_sessions=252, miss_policy=pol,
        )
        df_07, s_07 = s3.qualify_e3_paired(
            re_07, uni_ind_07, ex07, strat_07, cfg, "HIST_2007_2021_100K", pd.Timestamp("2021-12-31"),
            top15_07, alloc07, horizon_sessions=252, miss_policy=pol,
        )
        sum_rows.extend([s_22, s_07])
        all_rows.extend([df_22.assign(miss_policy=pol), df_07.assign(miss_policy=pol)])

    sum_df = pd.DataFrame(sum_rows)
    rows_df = pd.concat(all_rows, ignore_index=True)
    sum_df.to_csv(OUT_DIR / "e3_qualification.csv", index=False)
    rows_df.to_csv(OUT_DIR / "e3_qualification_rows.csv.gz", index=False, compression="gzip")
    print(f"\nE3 Paired Qualification Complete ({time.time() - t0:.1f}s):")
    print(sum_df.to_string(index=False))


if __name__ == "__main__":
    main()
