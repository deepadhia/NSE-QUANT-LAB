"""
run_day_limit_sensitivity.py -- Phase 4 Empirical Sensitivity Matrix &
INTRADAY_FADE_FILL vs PREOPEN_FILL Adverse-Selection Audit.

Evaluates live_trend_momentum_pit_50k_10slots_under1000 parameters
(Rs 50,000 capital, 10 slots, < Rs 1,000 entry price cap, APPROACH_3)
on canonical clean_panel_execution_v2.parquet across:
  V0_Baseline        : open_only, open sizing, strategy cost_model
  V1_RuleParity      : day_limit, prev_close sizing, 0 bps flat, full Stat+DP
  V2_LivePreOpen_15  : day_limit, prev_close sizing, 15 bps flat, full Stat+DP
  V3_SweepStress_35  : day_limit, prev_close sizing, 35 bps flat, full Stat+DP
Plus counterfactual zero-slip / zero-stat-fee baselines for exact CAGR drag
decomposition, under both "pessimistic" (write_off) and "optimistic"
(last_close) missing-bar research bounds.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.data_loader import load_pit_universe
from nse_quant_lab.db.mongo_client import MongoDatabase
from nse_quant_lab.engine import BacktestEngine
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy

OUT_DIR = ROOT / "results" / "research" / "day_limit_audit_2026_12"
OUT_DIR.mkdir(parents=True, exist_ok=True)
PANEL = ROOT / "external" / "nse_archive" / "clean_panel_execution_v2.parquet"

START_DATE = "2007-01-01"
END_DATE = "2026-10-30"


def load_benchmark() -> pd.Series:
    db = MongoDatabase.get_instance()
    rows = list(db.get_collection("benchmark_ohlcv").find({"symbol": "^CRSLDX"}, {"_id": 0, "date": 1, "close": 1}))
    if not rows:
        raise RuntimeError("Benchmark ^CRSLDX not found in benchmark_ohlcv.")
    b = pd.DataFrame(rows)
    b["date"] = pd.to_datetime(b["date"])
    return b.drop_duplicates("date", keep="last").sort_values("date").set_index("date")["close"]


def make_memo_strategy(cfg: BacktestConfig, bench: pd.Series, memo: Dict[int, pd.DataFrame]):
    class MemoTrendMomentum(TrendMomentumPITStrategy):
        def compute_indicators(self, df: pd.DataFrame, config=None) -> pd.DataFrame:
            k = id(df)
            if k not in memo:
                memo[k] = super().compute_indicators(df, config)
            return memo[k]

    return MemoTrendMomentum(config=cfg, benchmark=bench)


def base_cfg(bound_policy: str, **overrides) -> BacktestConfig:
    params = dict(
        initial_capital=50_000.0,
        portfolio_size=10,
        max_open_positions=10,
        rebalance_hold_rank_buffer=1000,
        rebalance_frequency="MONTHLY",
        min_turnover_50d=0.0,
        min_price=0.0,
        unaffordable_policy="TRY_NEXT",
        execution_approach="APPROACH_3",
        max_entry_price=1000.0,
        enforce_pit_universe=False,
        pit_top_n_liquidity=0,
        max_volume_participation_pct=0.10,
        brokerage_per_order=0.0,
        dp_charge_sell=14.75,
        deduct_annual_tax=True,
        tax_model="india_fy",
        missing_held_bar_policy=bound_policy,
        fractional_entitlement_policy="floor_no_cash",
        unverified_share_action_policy="accept_factor",
    )
    params.update(overrides)
    return BacktestConfig(**params)


def summarize_run(
    name: str,
    bound: str,
    metrics: Dict[str, Any],
    trades: pd.DataFrame,
    execs: pd.DataFrame,
    nav: pd.DataFrame,
) -> Dict[str, Any]:
    nav_s = pd.to_datetime(nav["date"])
    years = max((nav_s.iloc[-1] - nav_s.iloc[0]).days / 365.25, 1e-6)
    cagr = float(metrics["cagr_pct"])
    max_dd = float(metrics["max_drawdown_pct"])
    calmar = round(cagr / abs(max_dd), 2) if abs(max_dd) > 0 else 0.0

    buy_to = float(execs.loc[execs["action"] == "BUY", "gross_val"].sum()) if not execs.empty else 0.0
    sell_to = float(execs.loc[execs["action"] == "SELL", "gross_val"].sum()) if not execs.empty else 0.0
    avg_nav = float(nav["nav"].mean()) if not nav.empty else 50_000.0
    ann_oneway_turnover_pct = (0.5 * (buy_to + sell_to) / max(avg_nav, 1.0)) / years * 100.0

    stat_fees_inr = float(execs["fees"].sum()) if not execs.empty else 0.0
    slip_cost_inr = float(execs["slippage_cost"].sum()) if ("slippage_cost" in execs.columns and not execs.empty) else 0.0

    win_rate = float((trades["net_pnl"] > 0).mean() * 100.0) if not trades.empty else 0.0
    avg_hold = float(trades["hold_days"].mean()) if not trades.empty else 0.0

    buys = execs[execs["action"] == "BUY"] if not execs.empty else pd.DataFrame()
    fill_counts = buys["fill_type"].value_counts().to_dict() if ("fill_type" in buys.columns and not buys.empty) else {}

    return {
        "variant": name,
        "bound": bound,
        "start_date": metrics["start_date"],
        "end_date": metrics["end_date"],
        "years": round(years, 2),
        "final_nav": round(float(nav["nav"].iloc[-1]), 2),
        "cagr_pct": round(cagr, 2),
        "max_dd_pct": round(max_dd, 2),
        "sharpe": round(float(metrics["sharpe_ratio"]), 2),
        "calmar": calmar,
        "trades": int(len(trades)),
        "win_rate_pct": round(win_rate, 2),
        "avg_hold_days": round(avg_hold, 1),
        "ann_oneway_turnover_pct": round(ann_oneway_turnover_pct, 1),
        "stat_fees_inr": round(stat_fees_inr, 2),
        "slippage_cost_inr": round(slip_cost_inr, 2),
        "tax_assessed_inr": round(float(metrics.get("total_tax_assessed", 0.0)), 2),
        "fill_counts": fill_counts,
        "skipped_orders": int(metrics.get("skipped_orders", 0)),
    }


def adverse_selection_breakdown(variant: str, bound: str, trades: pd.DataFrame, execs: pd.DataFrame) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    if trades.empty or "entry_fill_type" not in trades.columns:
        return rows
    buys = execs[execs["action"] == "BUY"].copy() if not execs.empty else pd.DataFrame()
    tr = trades.copy()
    if "return_pct" in tr.columns:
        tr["_ret_pct"] = tr["return_pct"].astype(float)
    else:
        basis = (tr["entry_fill_price"].astype(float) * tr["shares"].astype(float)).replace(0.0, np.nan)
        tr["_ret_pct"] = (tr["net_pnl"].astype(float) / basis) * 100.0
    for fill_type in ("PREOPEN_FILL", "INTRADAY_FADE_FILL"):
        sub = tr[tr["entry_fill_type"] == fill_type]
        n_exec_buys = int((buys["fill_type"] == fill_type).sum()) if ("fill_type" in buys.columns and not buys.empty) else 0
        if sub.empty:
            rows.append({
                "variant": variant,
                "bound": bound,
                "fill_type": fill_type,
                "buy_executions": n_exec_buys,
                "closed_trades": 0,
                "win_rate_pct": None,
                "mean_return_pct": None,
                "median_return_pct": None,
                "mean_hold_days": None,
            })
            continue
        rows.append({
            "variant": variant,
            "bound": bound,
            "fill_type": fill_type,
            "buy_executions": n_exec_buys,
            "closed_trades": int(len(sub)),
            "win_rate_pct": round(float((sub["net_pnl"] > 0).mean() * 100.0), 2),
            "mean_return_pct": round(float(sub["_ret_pct"].dropna().mean()), 2),
            "median_return_pct": round(float(sub["_ret_pct"].dropna().median()), 2),
            "mean_hold_days": round(float(sub["hold_days"].mean()), 1),
        })
    return rows


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Phase 4 PiT Sensitivity Matrix Runner")
    parser.add_argument("--variants", default=None, help="Comma-separated variant names to run")
    parser.add_argument("--bounds", default="pessimistic,optimistic", help="Comma-separated bounds: pessimistic,optimistic")
    parser.add_argument("--merge-only", action="store_true", help="Rebuild sensitivity_summary & adverse_selection_audit from per-run files")
    args = parser.parse_args()

    variants_spec = [
        ("V0_Baseline", dict(execution_mode="open_only", sizing_basis="open", slippage_model="strategy", slippage_pct=0.002, round_limit_to_tick=False)),
        ("V0_ZeroSlip", dict(execution_mode="open_only", sizing_basis="open", slippage_model="flat", slippage_pct=0.0, round_limit_to_tick=False)),
        ("V1_RuleParity", dict(execution_mode="day_limit", sizing_basis="prev_close", slippage_model="flat", slippage_pct=0.0, round_limit_to_tick=True)),
        ("V1_ZeroStatFee", dict(
            execution_mode="day_limit", sizing_basis="prev_close", slippage_model="flat", slippage_pct=0.0, round_limit_to_tick=True,
            brokerage_per_order=0.0, stt_pct=0.0, stamp_duty_buy_pct=0.0,
            exchange_txn_pct_legacy=0.0, exchange_txn_pct_revised=0.0, sebi_pct=0.0, gst_pct=0.0, dp_charge_sell=0.0,
        )),
        ("V2_LivePreOpen_15bps", dict(execution_mode="day_limit", sizing_basis="prev_close", slippage_model="flat", slippage_pct=0.0015, round_limit_to_tick=True)),
        ("V3_SweepStress_35bps", dict(execution_mode="day_limit", sizing_basis="prev_close", slippage_model="flat", slippage_pct=0.0035, round_limit_to_tick=True)),
    ]

    runs_dir = OUT_DIR / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    if not args.merge_only:
        sel_variants = set(v.strip() for v in args.variants.split(",")) if args.variants else {v for v, _ in variants_spec}
        sel_bounds = [b.strip() for b in args.bounds.split(",")]
        bound_map = {"pessimistic": "write_off", "optimistic": "last_close"}

        t0 = time.time()
        print(f"Loading canonical PiT universe from {PANEL} ...", flush=True)
        universe = load_pit_universe(END_DATE, panel_path=str(PANEL), include_live=False)
        bench = load_benchmark()
        print(f"Loaded {len(universe)} symbols in {time.time() - t0:.1f}s.", flush=True)

        memo: Dict[int, pd.DataFrame] = {}

        for bound_name in sel_bounds:
            bound_policy = bound_map[bound_name]
            for v_name, ov in variants_spec:
                if v_name not in sel_variants:
                    continue
                sum_file = runs_dir / f"{v_name}_{bound_name}_summary.json"
                need_adv = v_name in ("V1_RuleParity", "V2_LivePreOpen_15bps", "V3_SweepStress_35bps")
                adv_file = runs_dir / f"{v_name}_{bound_name}_adverse.json"
                if sum_file.exists() and (not need_adv or adv_file.exists()):
                    print(f"[SKIP cached] {bound_name} {v_name}", flush=True)
                    continue
                ts = time.time()
                cfg = base_cfg(bound_policy, **ov)
                strat = make_memo_strategy(cfg, bench, memo)
                metrics, trades, _, execs, nav = BacktestEngine(strat, cfg).run(universe, START_DATE, END_DATE)
                row = summarize_run(v_name, bound_name, metrics, trades, execs, nav)

                sum_file.write_text(json.dumps(row, indent=2), encoding="utf-8")
                if v_name in ("V1_RuleParity", "V2_LivePreOpen_15bps", "V3_SweepStress_35bps"):
                    adv = adverse_selection_breakdown(v_name, bound_name, trades, execs)
                    (runs_dir / f"{v_name}_{bound_name}_adverse.json").write_text(json.dumps(adv, indent=2), encoding="utf-8")

                if v_name in ("V0_Baseline", "V1_RuleParity", "V2_LivePreOpen_15bps", "V3_SweepStress_35bps"):
                    trades.drop(columns=[c for c in ("tax_lots",) if c in trades.columns]).to_csv(
                        OUT_DIR / f"{v_name}_{bound_name}_trades.csv", index=False
                    )
                    execs.to_csv(OUT_DIR / f"{v_name}_{bound_name}_execs.csv", index=False)
                    nav.to_csv(OUT_DIR / f"{v_name}_{bound_name}_nav.csv", index=False)

                print(
                    f"[{bound_name:11s}] {v_name:22s}: CAGR={row['cagr_pct']:6.2f}% DD={row['max_dd_pct']:6.2f}% "
                    f"Sh={row['sharpe']:4.2f} Cal={row['calmar']:4.2f} Tr={row['trades']:4d} Win={row['win_rate_pct']:5.1f}% "
                    f"Turn={row['ann_oneway_turnover_pct']:5.1f}% ({time.time() - ts:.1f}s)",
                    flush=True,
                )

    # Merge all completed per-run summaries & adverse selection files
    summary_rows: List[Dict[str, Any]] = []
    adverse_rows: List[Dict[str, Any]] = []
    for bound_name in ("pessimistic", "optimistic"):
        for v_name, _ in variants_spec:
            sf = runs_dir / f"{v_name}_{bound_name}_summary.json"
            if sf.exists():
                summary_rows.append(json.loads(sf.read_text(encoding="utf-8")))
            af = runs_dir / f"{v_name}_{bound_name}_adverse.json"
            if af.exists():
                adverse_rows.extend(json.loads(af.read_text(encoding="utf-8")))

    cagr_lookup = {(r["bound"], r["variant"]): r["cagr_pct"] for r in summary_rows}
    for r in summary_rows:
        b = r["bound"]
        stat_drag = (
            round(cagr_lookup[(b, "V1_ZeroStatFee")] - cagr_lookup[(b, "V1_RuleParity")], 2)
            if (b, "V1_ZeroStatFee") in cagr_lookup and (b, "V1_RuleParity") in cagr_lookup
            else None
        )
        if r["variant"] == "V0_Baseline":
            slip_drag = (
                round(cagr_lookup[(b, "V0_ZeroSlip")] - cagr_lookup[(b, "V0_Baseline")], 2)
                if (b, "V0_ZeroSlip") in cagr_lookup
                else None
            )
        elif r["variant"] in ("V2_LivePreOpen_15bps", "V3_SweepStress_35bps"):
            slip_drag = (
                round(cagr_lookup[(b, "V1_RuleParity")] - r["cagr_pct"], 2)
                if (b, "V1_RuleParity") in cagr_lookup
                else None
            )
        else:
            slip_drag = 0.0
        r["stat_dp_cagr_drag_pct"] = stat_drag
        r["slippage_cagr_drag_pct"] = slip_drag

    pd.DataFrame(summary_rows).to_csv(OUT_DIR / "sensitivity_summary.csv", index=False)
    pd.DataFrame(adverse_rows).to_csv(OUT_DIR / "adverse_selection_audit.csv", index=False)
    (OUT_DIR / "sensitivity_summary.json").write_text(json.dumps(summary_rows, indent=2), encoding="utf-8")
    (OUT_DIR / "adverse_selection_audit.json").write_text(json.dumps(adverse_rows, indent=2), encoding="utf-8")
    print(f"\nMerged {len(summary_rows)} summary rows and {len(adverse_rows)} adverse-selection rows into {OUT_DIR}", flush=True)


if __name__ == "__main__":
    main()
