"""
run_phase4b_grid.py -- Phase 4B Read-Only Execution Research Grid.

Strictly read-only research against canonical clean_panel_execution_v2.parquet
(no edits to production code, MongoDB, or VPS). Evaluates:
  Study 1 (Gap-Up Cap Sweep): +2% (V2 baseline), +3%, +5%, Uncapped across
      Full (2007-01-01..2026-10-30), H1 (2007-01-01..2020-12-31), and
      H2 (2021-01-01..2026-10-30), under both pessimistic & optimistic bounds,
      with explicit split-half consistency flag.
  Study 2 (Rank #11+ Same-Day Fallback vs. APPROACH_3 Day T+2 Catch-Up):
      RANK11_SAME_DAY (BASELINE + TRY_NEXT) vs V2 (APPROACH_3) across Full,
      H1, H2 (both bounds) with split-half consistency check.
  Study 3 (Rolling 1-Year & 3-Year Fixed-Capital Friction Drag: Rs 50k vs Rs 5L):
      Compares Net CAGR and Statutory+DP CAGR drag (V2 vs V2_ZeroStatFee)
      from fixed starting capital across rolling 1Y (annual 2007..2025+2026YTD)
      and stepped 3Y windows so multi-decade compounding never dilutes Rs 14.75 DP.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from nse_quant_lab.data_loader import load_pit_universe
from nse_quant_lab.engine import BacktestEngine
from run_day_limit_sensitivity import PANEL, base_cfg, load_benchmark, make_memo_strategy, summarize_run

OUT_DIR = ROOT / "results" / "research" / "day_limit_audit_2026_12" / "phase4b"
RUNS_DIR = OUT_DIR / "runs"
OUT_DIR.mkdir(parents=True, exist_ok=True)
RUNS_DIR.mkdir(parents=True, exist_ok=True)

P4_SUMMARY_JSON = ROOT / "results" / "research" / "day_limit_audit_2026_12" / "sensitivity_summary.json"

PERIODS: Dict[str, Tuple[str, str]] = {
    "FULL": ("2007-01-01", "2026-10-30"),
    "H1_2007_2020": ("2007-01-01", "2020-12-31"),
    "H2_2021_2026": ("2021-01-01", "2026-10-30"),
}

BOUND_MAP = {"pessimistic": "write_off", "optimistic": "last_close"}

CAP_RANK_SPECS: Dict[str, Dict[str, Any]] = {
    "CAP_2PCT_V2": dict(
        execution_mode="day_limit", sizing_basis="prev_close", slippage_model="flat", slippage_pct=0.0015,
        round_limit_to_tick=True, limit_cap_pct=0.02, gap_limit_cap_pct=0.02, execution_approach="APPROACH_3",
    ),
    "CAP_3PCT": dict(
        execution_mode="day_limit", sizing_basis="prev_close", slippage_model="flat", slippage_pct=0.0015,
        round_limit_to_tick=True, limit_cap_pct=0.03, gap_limit_cap_pct=0.03, execution_approach="APPROACH_3",
    ),
    "CAP_5PCT": dict(
        execution_mode="day_limit", sizing_basis="prev_close", slippage_model="flat", slippage_pct=0.0015,
        round_limit_to_tick=True, limit_cap_pct=0.05, gap_limit_cap_pct=0.05, execution_approach="APPROACH_3",
    ),
    "CAP_UNCAPPED": dict(
        execution_mode="day_limit", sizing_basis="prev_close", slippage_model="flat", slippage_pct=0.0015,
        round_limit_to_tick=True, limit_cap_pct=10.0, gap_limit_cap_pct=10.0, execution_approach="APPROACH_3",
    ),
    "RANK11_SAME_DAY": dict(
        execution_mode="day_limit", sizing_basis="prev_close", slippage_model="flat", slippage_pct=0.0015,
        round_limit_to_tick=True, limit_cap_pct=0.02, gap_limit_cap_pct=0.02,
        execution_approach="BASELINE", unaffordable_policy="TRY_NEXT",
    ),
}


def seed_cached_v2_full() -> None:
    """Reuse verified Phase 4 V2_LivePreOpen_15bps FULL runs so identical configs aren't recomputed."""
    if not P4_SUMMARY_JSON.exists():
        return
    rows = json.loads(P4_SUMMARY_JSON.read_text(encoding="utf-8"))
    for r in rows:
        if r.get("variant") == "V2_LivePreOpen_15bps":
            b = r["bound"]
            dst = RUNS_DIR / f"CAP_2PCT_V2_FULL_{b}.json"
            if not dst.exists():
                cloned = dict(r)
                cloned["variant"] = "CAP_2PCT_V2"
                cloned["period"] = "FULL"
                dst.write_text(json.dumps(cloned, indent=2), encoding="utf-8")


def run_cap_rank(
    universe: Dict[str, pd.DataFrame],
    bench: pd.Series,
    memo: Dict[int, pd.DataFrame],
    sel_variants: List[str],
    sel_periods: List[str],
    sel_bounds: List[str],
) -> None:
    seed_cached_v2_full()
    for bound in sel_bounds:
        bp = BOUND_MAP[bound]
        for period in sel_periods:
            s_dt, e_dt = PERIODS[period]
            for v_name in sel_variants:
                if v_name not in CAP_RANK_SPECS:
                    continue
                out_file = RUNS_DIR / f"{v_name}_{period}_{bound}.json"
                if out_file.exists():
                    print(f"[SKIP cached] {v_name} {period} {bound}", flush=True)
                    continue
                ts = time.time()
                cfg = base_cfg(bp, **CAP_RANK_SPECS[v_name])
                strat = make_memo_strategy(cfg, bench, memo)
                metrics, trades, _, execs, nav = BacktestEngine(strat, cfg).run(universe, s_dt, e_dt)
                row = summarize_run(v_name, bound, metrics, trades, execs, nav)
                row["period"] = period
                out_file.write_text(json.dumps(row, indent=2), encoding="utf-8")
                print(
                    f"[{bound:11s}] {period:12s} {v_name:16s}: CAGR={row['cagr_pct']:6.2f}% "
                    f"DD={row['max_dd_pct']:6.2f}% Sh={row['sharpe']:4.2f} Tr={row['trades']:4d} "
                    f"Skip={row['skipped_orders']:3d} ({time.time() - ts:.1f}s)",
                    flush=True,
                )


def rolling_windows() -> List[Tuple[str, str, str]]:
    """Build all 1Y non-overlapping calendar windows (2007..2026) and stepped 3Y windows."""
    wins: List[Tuple[str, str, str]] = []
    # 1-Year fixed-capital windows (full calendar years 2007..2025 + trailing 1Y 2025-11..2026-10)
    for yr in range(2007, 2026):
        wins.append(("1Y", f"{yr}-01-01", f"{yr}-12-31"))
    wins.append(("1Y", "2025-11-01", "2026-10-30"))
    # 3-Year fixed-capital windows stepped every 2 years across 2007..2026
    for yr in range(2007, 2024, 2):
        wins.append(("3Y", f"{yr}-01-01", f"{yr + 2}-12-31"))
    wins.append(("3Y", "2023-11-01", "2026-10-30"))
    return wins


def run_rolling_friction(
    universe: Dict[str, pd.DataFrame],
    bench: pd.Series,
    memo: Dict[int, pd.DataFrame],
    capitals: List[int],
    bounds: List[str],
) -> None:
    wins = rolling_windows()
    for bound in bounds:
        bp = BOUND_MAP[bound]
        for cap in capitals:
            for fee_mode in ("V2_FULL_FEE", "V2_ZERO_STAT_DP"):
                out_file = RUNS_DIR / f"ROLLING_{cap}_{fee_mode}_{bound}.json"
                if out_file.exists():
                    print(f"[SKIP cached] {out_file.name}", flush=True)
                    continue
                t0 = time.time()
                extra = dict(
                    initial_capital=float(cap),
                    execution_mode="day_limit",
                    sizing_basis="prev_close",
                    slippage_model="flat",
                    slippage_pct=0.0015,
                    round_limit_to_tick=True,
                )
                if fee_mode == "V2_ZERO_STAT_DP":
                    extra.update(
                        brokerage_per_order=0.0, stt_pct=0.0, stamp_duty_buy_pct=0.0,
                        exchange_txn_pct_legacy=0.0, exchange_txn_pct_revised=0.0,
                        sebi_pct=0.0, gst_pct=0.0, dp_charge_sell=0.0,
                    )
                cfg = base_cfg(bp, **extra)
                rows: List[Dict[str, Any]] = []
                for h_lbl, w_start, w_end in wins:
                    strat = make_memo_strategy(cfg, bench, memo)
                    metrics, trades, _, execs, nav = BacktestEngine(strat, cfg).run(universe, w_start, w_end)
                    r = summarize_run(f"{cap}_{fee_mode}", bound, metrics, trades, execs, nav)
                    r["horizon"] = h_lbl
                    r["capital"] = cap
                    r["fee_mode"] = fee_mode
                    rows.append(r)
                out_file.write_text(json.dumps(rows, indent=2), encoding="utf-8")
                one_y = [x["cagr_pct"] for x in rows if x["horizon"] == "1Y"]
                three_y = [x["cagr_pct"] for x in rows if x["horizon"] == "3Y"]
                print(
                    f"[ROLLING {bound:11s}] Cap=Rs {cap:>7,d} {fee_mode:15s}: "
                    f"1Y_med={np.median(one_y):6.2f}% 3Y_med={np.median(three_y):6.2f}% ({time.time() - t0:.1f}s)",
                    flush=True,
                )


def merge_phase4b() -> None:
    seed_cached_v2_full()

    # 1. Merge Study 1 + Study 2 (Gap-Up Cap Sweep & Rank #11 Fallback)
    cap_rows: List[Dict[str, Any]] = []
    for p in RUNS_DIR.glob("*.json"):
        if p.name.startswith("ROLLING_"):
            continue
        cap_rows.append(json.loads(p.read_text(encoding="utf-8")))

    if cap_rows:
        df_cap = pd.DataFrame(cap_rows)
        # Attach delta vs V2 baseline per (bound, period) + split-half consistency check
        base_map = {
            (r["bound"], r["period"]): r["cagr_pct"]
            for r in cap_rows if r["variant"] == "CAP_2PCT_V2"
        }
        for r in cap_rows:
            b_cagr = base_map.get((r["bound"], r["period"]))
            r["cagr_delta_vs_v2_pct"] = round(r["cagr_pct"] - b_cagr, 2) if b_cagr is not None else None

        # Check split-half consistency per (variant, bound)
        cagr_by_key = {(r["variant"], r["bound"], r["period"]): r["cagr_pct"] for r in cap_rows}
        split_flags: List[Dict[str, Any]] = []
        for v_name in ("CAP_2PCT_V2", "CAP_3PCT", "CAP_5PCT", "CAP_UNCAPPED", "RANK11_SAME_DAY"):
            for b in ("pessimistic", "optimistic"):
                h1 = cagr_by_key.get((v_name, b, "H1_2007_2020"))
                h2 = cagr_by_key.get((v_name, b, "H2_2021_2026"))
                full = cagr_by_key.get((v_name, b, "FULL"))
                v2_h1 = cagr_by_key.get(("CAP_2PCT_V2", b, "H1_2007_2020"))
                v2_h2 = cagr_by_key.get(("CAP_2PCT_V2", b, "H2_2021_2026"))
                v2_full = cagr_by_key.get(("CAP_2PCT_V2", b, "FULL"))
                if None not in (h1, h2, v2_h1, v2_h2):
                    d_h1 = round(h1 - v2_h1, 2)
                    d_h2 = round(h2 - v2_h2, 2)
                    d_full = round(full - v2_full, 2) if None not in (full, v2_full) else None
                    consistent = (d_h1 > 0.0) and (d_h2 > 0.0)
                    verdict = "BASELINE" if v_name == "CAP_2PCT_V2" else ("PASS_BOTH_HALVES" if consistent else "REJECT_SPLIT_HALF_FAIL")
                    split_flags.append({
                        "variant": v_name, "bound": b,
                        "full_cagr_pct": full, "delta_full_pct": d_full,
                        "h1_cagr_pct": h1, "delta_h1_pct": d_h1,
                        "h2_cagr_pct": h2, "delta_h2_pct": d_h2,
                        "split_half_verdict": verdict,
                    })

        df_cap = pd.DataFrame(cap_rows).sort_values(["bound", "period", "variant"])
        df_split = pd.DataFrame(split_flags)
        df_cap.to_csv(OUT_DIR / "cap_and_rank_sweep_full.csv", index=False)
        df_split.to_csv(OUT_DIR / "split_half_consistency.csv", index=False)
        print(f"Saved Study 1+2: {len(df_cap)} run rows, {len(df_split)} split-half rows -> {OUT_DIR}", flush=True)

    # 2. Merge Study 3 (Rolling 1Y & 3Y Fixed-Capital Friction Drag)
    roll_rows: List[Dict[str, Any]] = []
    for p in RUNS_DIR.glob("ROLLING_*.json"):
        roll_rows.extend(json.loads(p.read_text(encoding="utf-8")))

    if roll_rows:
        df_r = pd.DataFrame(roll_rows)
        df_r.to_csv(OUT_DIR / "rolling_50k_vs_500k_windows.csv", index=False)

        # Pair V2_FULL_FEE vs V2_ZERO_STAT_DP on exact (bound, capital, horizon, start_date, end_date)
        paired: List[Dict[str, Any]] = []
        full_df = df_r[df_r["fee_mode"] == "V2_FULL_FEE"]
        zero_df = df_r[df_r["fee_mode"] == "V2_ZERO_STAT_DP"]
        m = full_df.merge(
            zero_df,
            on=["bound", "capital", "horizon", "start_date", "end_date"],
            suffixes=("_full", "_zerostat"),
        )
        m["stat_dp_cagr_drag_pct"] = (m["cagr_pct_zerostat"] - m["cagr_pct_full"]).round(2)
        m["stat_fees_pct_of_start"] = (m["stat_fees_inr_full"] / m["capital"] * 100.0).round(2)
        m.to_csv(OUT_DIR / "rolling_friction_paired.csv", index=False)

        summary_rows: List[Dict[str, Any]] = []
        for (bound, horizon, cap), g in m.groupby(["bound", "horizon", "capital"]):
            summary_rows.append({
                "bound": bound,
                "horizon": horizon,
                "capital": int(cap),
                "windows": int(len(g)),
                "mean_net_cagr_pct": round(float(g["cagr_pct_full"].mean()), 2),
                "median_net_cagr_pct": round(float(g["cagr_pct_full"].median()), 2),
                "mean_zerostat_cagr_pct": round(float(g["cagr_pct_zerostat"].mean()), 2),
                "mean_stat_dp_drag_pct": round(float(g["stat_dp_cagr_drag_pct"].mean()), 2),
                "median_stat_dp_drag_pct": round(float(g["stat_dp_cagr_drag_pct"].median()), 2),
                "mean_stat_fees_inr": round(float(g["stat_fees_inr_full"].mean()), 2),
                "mean_stat_fees_pct_of_cap": round(float(g["stat_fees_pct_of_start"].mean()), 2),
                "mean_slippage_inr": round(float(g["slippage_cost_inr_full"].mean()), 2),
                "mean_trades": round(float(g["trades_full"].mean()), 1),
            })
        df_rs = pd.DataFrame(summary_rows).sort_values(["bound", "horizon", "capital"])
        df_rs.to_csv(OUT_DIR / "rolling_friction_summary.csv", index=False)
        print(f"Saved Study 3: {len(m)} paired rolling windows, {len(df_rs)} summary rows -> {OUT_DIR}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 4B Read-Only Execution Research Grid")
    parser.add_argument("--study", choices=["cap_rank", "rolling", "all", "merge"], required=True)
    parser.add_argument("--variants", default="CAP_2PCT_V2,CAP_3PCT,CAP_5PCT,CAP_UNCAPPED,RANK11_SAME_DAY")
    parser.add_argument("--periods", default="FULL,H1_2007_2020,H2_2021_2026")
    parser.add_argument("--capitals", default="50000,500000")
    parser.add_argument("--bounds", default="pessimistic,optimistic")
    args = parser.parse_args()

    if args.study == "merge":
        merge_phase4b()
        return

    t0 = time.time()
    print(f"Loading canonical PiT universe from {PANEL} ...", flush=True)
    universe = load_pit_universe("2026-10-30", panel_path=str(PANEL), include_live=False)
    bench = load_benchmark()
    print(f"Loaded {len(universe)} symbols in {time.time() - t0:.1f}s.", flush=True)

    memo: Dict[int, pd.DataFrame] = {}
    bounds = [b.strip() for b in args.bounds.split(",")]

    if args.study in ("cap_rank", "all"):
        sel_v = [v.strip() for v in args.variants.split(",")]
        sel_p = [p.strip() for p in args.periods.split(",")]
        run_cap_rank(universe, bench, memo, sel_v, sel_p, bounds)

    if args.study in ("rolling", "all"):
        caps = [int(c.strip()) for c in args.capitals.split(",")]
        run_rolling_friction(universe, bench, memo, caps, bounds)

    merge_phase4b()


if __name__ == "__main__":
    main()
