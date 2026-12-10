"""
run_hold_buffer_ab.py -- Pre-specified Hold-Rank Buffer Sensitivity Study on Live 50k Setup.

Strictly read-only against canonical clean_panel_execution_v2.parquet (no production edits).
Compares rebalance_hold_rank_buffer = 20, 30, 50, 75 vs. 1000 (live baseline = 100x slots)
under the exact live_trend_momentum_pit_50k_10slots_under1000 configuration:
  - Capital: Rs 50,000 | Slots: 10 | Max entry price: < Rs 1,000
  - Fill mode: day_limit (+2% cap), sizing_basis: prev_close, 15 bps flat slippage,
    tick rounding, APPROACH_3, full statutory + Rs 14.75 DP + FY tax
  - Periods: FULL (2007-2026), H1 (2007-2020), H2 (2021-2026)
  - Bounds: pessimistic (write_off) & optimistic (last_close)

First verifies 1-for-1 parity of FastMemoTrendMomentum against Phase 4B CAP_2PCT_V2
(FULL pessimistic: final_nav=2593995.04, cagr=22.04%, trades=471).
"""

from __future__ import annotations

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
from nse_quant_lab.price_basis import nominal_price
from nse_quant_lab.strategies.trend_momentum_pit import (
    ENTRY_EMA_BUFFER,
    MIN_ADT,
    MIN_HISTORY,
    MIN_PRICE,
    TrendMomentumPITStrategy,
)
from run_day_limit_sensitivity import PANEL, base_cfg, load_benchmark, summarize_run
from run_phase4b_grid import BOUND_MAP, PERIODS

OUT_DIR = ROOT / "results" / "research" / "day_limit_audit_2026_12" / "hold_buffer_ab"
RUNS_DIR = OUT_DIR / "runs"
OUT_DIR.mkdir(parents=True, exist_ok=True)
RUNS_DIR.mkdir(parents=True, exist_ok=True)

P4B_RUNS_DIR = ROOT / "results" / "research" / "day_limit_audit_2026_12" / "phase4b" / "runs"

BUFFERS = [
    ("BUF_20", 20),
    ("BUF_30", 30),
    ("BUF_50", 50),
    ("BUF_75", 75),
    ("BUF_1000", 1000),
]


def precompute_universe_cache(
    universe: Dict[str, pd.DataFrame],
    bench: pd.Series,
) -> Tuple[Dict[int, pd.DataFrame], Dict[pd.Timestamp, pd.DataFrame], Dict[str, pd.DataFrame]]:
    probe = TrendMomentumPITStrategy(config=base_cfg("write_off"), benchmark=bench)
    memo: Dict[int, pd.DataFrame] = {}
    ind_by_sym: Dict[str, pd.DataFrame] = {}
    new_chunks: List[pd.DataFrame] = []

    for sym, df in universe.items():
        ind = probe.compute_indicators(df)
        memo[id(df)] = ind
        if ind.empty:
            continue
        ind_by_sym[sym] = ind
        t_close = ind["raw_close"] if "raw_close" in ind.columns else ind["close"]
        new_mask = (
            (ind["series"] == "EQ")
            & (ind["adt50m"] >= MIN_ADT)
            & (t_close >= MIN_PRICE)
            & (ind["hist_n"] >= MIN_HISTORY)
            & (ind["close"] >= ENTRY_EMA_BUFFER * ind["ema100"])
            & (ind["supertrend_dir"] == 1)
            & ind["mom_6m"].notna()
        )
        if new_mask.any():
            sub = pd.DataFrame({
                "date": ind.loc[new_mask, "date"].values,
                "symbol": sym,
                "mom": ind.loc[new_mask, "mom_6m"].astype(float).values,
                "adt": ind.loc[new_mask, "adt50m"].astype(float).values,
                "trade_close": t_close.loc[new_mask].astype(float).values,
            })
            new_chunks.append(sub)

    all_new = pd.concat(new_chunks, ignore_index=True) if new_chunks else pd.DataFrame()
    new_by_date: Dict[pd.Timestamp, pd.DataFrame] = {}
    if not all_new.empty:
        for dt, grp in all_new.groupby("date"):
            new_by_date[pd.Timestamp(dt)] = grp.set_index("symbol", drop=False)

    return memo, new_by_date, ind_by_sym


class FastMemoTrendMomentum(TrendMomentumPITStrategy):
    def __init__(
        self,
        config,
        benchmark: pd.Series,
        memo: Dict[int, pd.DataFrame],
        new_by_date: Dict[pd.Timestamp, pd.DataFrame],
        ind_by_sym: Dict[str, pd.DataFrame],
        bear_cache: Dict[pd.Timestamp, bool],
        schedule_cache: Dict[Tuple[pd.Timestamp, pd.Timestamp], Dict[pd.Timestamp, pd.Timestamp]],
    ):
        super().__init__(config=config, benchmark=benchmark)
        self._memo = memo
        self._new_by_date = new_by_date
        self._ind_by_sym = ind_by_sym
        self._bear_cache = bear_cache
        self._schedule_cache = schedule_cache

    def compute_indicators(self, df: pd.DataFrame, config=None) -> pd.DataFrame:
        k = id(df)
        if k not in self._memo:
            self._memo[k] = super().compute_indicators(df, config)
        return self._memo[k]

    def regime_below(self, decision_date: pd.Timestamp) -> bool:
        if decision_date not in self._bear_cache:
            self._bear_cache[decision_date] = super().regime_below(decision_date)
        return self._bear_cache[decision_date]

    def get_rebalance_schedule(self, timeline, eval_start, eval_end, config=None):
        key = (pd.Timestamp(eval_start), pd.Timestamp(eval_end))
        if key not in self._schedule_cache:
            self._schedule_cache[key] = super().get_rebalance_schedule(timeline, eval_start, eval_end, config)
        return dict(self._schedule_cache[key])

    def select_entry_candidates(
        self,
        universe: Dict[str, pd.DataFrame],
        decision_date: pd.Timestamp,
        current_holdings: Dict[str, Any],
        config: Any,
    ) -> pd.DataFrame:
        empty = pd.DataFrame(columns=["symbol", "close", "turnover_50d", "rank"])
        is_bear = self.use_regime and self.regime_below(decision_date)
        parts: List[pd.DataFrame] = []

        if not is_bear:
            ndf = self._new_by_date.get(decision_date)
            if ndf is not None and not ndf.empty:
                parts.append(ndf[["mom", "adt", "trade_close"]])

        seen_new = set(parts[0].index) if parts else set()
        held_rows: List[Tuple[str, float, float, float]] = []
        dec_np = np.datetime64(decision_date)

        for sym in current_holdings:
            if sym in seen_new:
                continue
            df = self._ind_by_sym.get(sym)
            if df is None or df.empty:
                continue
            dates = df["date"].values
            k = int(np.searchsorted(dates, dec_np))
            if k >= len(dates) or dates[k] != dec_np:
                if k > 0:
                    r = df.iloc[k - 1]
                    if (decision_date - pd.to_datetime(r["date"])).days > 5:
                        continue
                else:
                    continue
            else:
                r = df.iloc[k]
            close_v = float(r["close"])
            ema_v = float(r["ema100"])
            if str(r["series"]) == "EQ" and close_v >= ema_v and close_v > 0:
                held_rows.append((sym, float(r["mom_6m"]), float(r["adt50m"]), nominal_price(r)))

        if held_rows:
            hdf = pd.DataFrame(held_rows, columns=["symbol", "mom", "adt", "trade_close"]).set_index("symbol")
            parts.append(hdf)

        if not parts:
            return empty

        sel = pd.concat(parts, axis=0) if len(parts) > 1 else parts[0].copy()
        sel["mom_sort"] = sel["mom"].fillna(-9999.0)
        sel = sel.sort_values(by=["mom_sort", "adt"], ascending=[False, False])

        out = pd.DataFrame(
            {
                "symbol": sel.index,
                "close": sel["trade_close"].values,
                "turnover_50d": sel["adt"].values,
                "rank": np.arange(1, len(sel) + 1),
            },
            index=sel.index,
        )
        out.index.name = None
        return out


def run_one(
    v_name: str,
    buf_val: int,
    bound: str,
    period: str,
    s_dt: str,
    e_dt: str,
    universe: Dict[str, pd.DataFrame],
    bench: pd.Series,
    memo: Dict[int, pd.DataFrame],
    new_by_date: Dict[pd.Timestamp, pd.DataFrame],
    ind_by_sym: Dict[str, pd.DataFrame],
    bear_cache: Dict[pd.Timestamp, bool],
    schedule_cache: Dict[Tuple[pd.Timestamp, pd.Timestamp], Dict[pd.Timestamp, pd.Timestamp]],
) -> Dict[str, Any]:
    cfg = base_cfg(
        BOUND_MAP[bound],
        rebalance_hold_rank_buffer=buf_val,
        execution_mode="day_limit",
        sizing_basis="prev_close",
        slippage_model="flat",
        slippage_pct=0.0015,
        round_limit_to_tick=True,
        limit_cap_pct=0.02,
        gap_limit_cap_pct=0.02,
        execution_approach="APPROACH_3",
    )
    strat = FastMemoTrendMomentum(cfg, bench, memo, new_by_date, ind_by_sym, bear_cache, schedule_cache)
    metrics, trades, _, execs, nav = BacktestEngine(strat, cfg).run(universe, s_dt, e_dt)
    row = summarize_run(v_name, bound, metrics, trades, execs, nav)
    row["period"] = period
    row["hold_buffer"] = buf_val
    if not trades.empty and "exit_reason" in trades.columns:
        vc = trades["exit_reason"].value_counts().to_dict()
        row["rebalance_drops"] = int(vc.get("REBALANCE_DROP", 0))
        row["ema_exits"] = int(vc.get("STRUCTURAL_EMA100", 0))
    else:
        row["rebalance_drops"] = 0
        row["ema_exits"] = 0
    return row


def seed_baseline_1000() -> None:
    for period in PERIODS:
        for bound in BOUND_MAP:
            src = P4B_RUNS_DIR / f"CAP_2PCT_V2_{period}_{bound}.json"
            dst = RUNS_DIR / f"BUF_1000_{period}_{bound}.json"
            if src.exists() and not dst.exists():
                row = json.loads(src.read_text(encoding="utf-8"))
                row["variant"] = "BUF_1000"
                row["hold_buffer"] = 1000
                dst.write_text(json.dumps(row, indent=2), encoding="utf-8")


def main() -> None:
    seed_baseline_1000()

    t0 = time.time()
    print(f"Loading canonical PiT universe from {PANEL} ...", flush=True)
    universe = load_pit_universe("2026-10-30", panel_path=str(PANEL), include_live=False)
    bench = load_benchmark()
    print(f"Loaded {len(universe)} symbols in {time.time() - t0:.1f}s.", flush=True)

    t1 = time.time()
    memo, new_by_date, ind_by_sym = precompute_universe_cache(universe, bench)
    bear_cache: Dict[pd.Timestamp, bool] = {}
    schedule_cache: Dict[Tuple[pd.Timestamp, pd.Timestamp], Dict[pd.Timestamp, pd.Timestamp]] = {}
    print(f"Precomputed indicators + date index in {time.time() - t1:.1f}s.", flush=True)

    # Parity check against Phase 4B CAP_2PCT_V2 FULL pessimistic
    tp = time.time()
    p_row = run_one(
        "BUF_1000", 1000, "pessimistic", "FULL", *PERIODS["FULL"],
        universe, bench, memo, new_by_date, ind_by_sym, bear_cache, schedule_cache,
    )
    p4b_ref = json.loads((P4B_RUNS_DIR / "CAP_2PCT_V2_FULL_pessimistic.json").read_text(encoding="utf-8"))
    if abs(p_row["final_nav"] - p4b_ref["final_nav"]) > 0.05 or p_row["trades"] != p4b_ref["trades"]:
        raise RuntimeError(f"PARITY_FAIL: fast={p_row} vs p4b={p4b_ref}")
    (RUNS_DIR / "BUF_1000_FULL_pessimistic.json").write_text(json.dumps(p_row, indent=2), encoding="utf-8")
    print(
        f"[PARITY PASS in {time.time() - tp:.1f}s] NAV={p_row['final_nav']:.2f} "
        f"CAGR={p_row['cagr_pct']:.2f}% Trades={p_row['trades']} Drops={p_row['rebalance_drops']}",
        flush=True,
    )

    all_rows: List[Dict[str, Any]] = []
    for bound in ("pessimistic", "optimistic"):
        for period, (s_dt, e_dt) in PERIODS.items():
            for v_name, buf_val in BUFFERS:
                out_file = RUNS_DIR / f"{v_name}_{period}_{bound}.json"
                if out_file.exists():
                    row = json.loads(out_file.read_text(encoding="utf-8"))
                    all_rows.append(row)
                    print(f"[CACHED] {bound:11s} {period:12s} {v_name:8s}: CAGR={row['cagr_pct']:6.2f}%", flush=True)
                    continue

                ts = time.time()
                row = run_one(
                    v_name, buf_val, bound, period, s_dt, e_dt,
                    universe, bench, memo, new_by_date, ind_by_sym, bear_cache, schedule_cache,
                )
                out_file.write_text(json.dumps(row, indent=2), encoding="utf-8")
                all_rows.append(row)
                print(
                    f"[{bound:11s}] {period:12s} {v_name:8s}: CAGR={row['cagr_pct']:6.2f}% "
                    f"DD={row['max_dd_pct']:6.2f}% Sh={row['sharpe']:4.2f} Tr={row['trades']:4d} "
                    f"Drops={row['rebalance_drops']:4d} ({time.time() - ts:.1f}s)",
                    flush=True,
                )

    df = pd.DataFrame(all_rows)
    base_map = {
        (r["bound"], r["period"]): r["cagr_pct"]
        for r in all_rows if r["variant"] == "BUF_1000"
    }
    df["delta_vs_1000_pp"] = [
        round(float(r["cagr_pct"]) - float(base_map[(r["bound"], r["period"])]), 2)
        for r in all_rows
    ]
    df.to_csv(OUT_DIR / "hold_buffer_ab_summary.csv", index=False)

    split_rows = []
    for bound in ("pessimistic", "optimistic"):
        for v_name, buf_val in BUFFERS:
            sub = df[(df["bound"] == bound) & (df["variant"] == v_name)]
            if len(sub) < 3:
                continue
            full_r = sub[sub["period"] == "FULL"].iloc[0]
            h1_r = sub[sub["period"] == "H1_2007_2020"].iloc[0]
            h2_r = sub[sub["period"] == "H2_2021_2026"].iloc[0]
            d1 = float(h1_r["delta_vs_1000_pp"])
            d2 = float(h2_r["delta_vs_1000_pp"])
            if v_name == "BUF_1000":
                verdict = "BASELINE"
            elif d1 > 0 and d2 > 0:
                verdict = "BEAT_BOTH_HALVES"
            elif d1 < 0 and d2 < 0:
                verdict = "LOSE_BOTH_HALVES"
            else:
                verdict = "MIXED_SPLIT_HALF"
            split_rows.append({
                "variant": v_name,
                "hold_buffer": buf_val,
                "bound": bound,
                "full_cagr": full_r["cagr_pct"],
                "delta_full": full_r["delta_vs_1000_pp"],
                "h1_cagr": h1_r["cagr_pct"],
                "delta_h1": d1,
                "h2_cagr": h2_r["cagr_pct"],
                "delta_h2": d2,
                "full_mdd": full_r["max_dd_pct"],
                "full_calmar": full_r["calmar"],
                "full_sharpe": full_r["sharpe"],
                "full_trades": full_r["trades"],
                "rebalance_drops": full_r.get("rebalance_drops", None),
                "stat_fees_inr": full_r["stat_fees_inr"],
                "verdict": verdict,
            })

    df_split = pd.DataFrame(split_rows)
    df_split.to_csv(OUT_DIR / "hold_buffer_split_half.csv", index=False)
    print("\n=== SPLIT-HALF CONSISTENCY TABLE ===")
    print(df_split.to_string(index=False))


if __name__ == "__main__":
    main()
