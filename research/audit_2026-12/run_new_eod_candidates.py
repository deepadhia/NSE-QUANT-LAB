"""
run_new_eod_candidates.py -- Empirical Evaluation of Untested Daily EOD-Only Candidates
from Reddit / Quant Literature on Live 50k Setup.

Strictly read-only against canonical clean_panel_execution_v2.parquet (no production edits).
Evaluates 4 genuinely distinct, job-friendly EOD-only daily strategies under identical
live_trend_momentum_pit_50k_10slots_under1000 rules:
  - Capital: Rs 50,000 | Slots: 10 | Max entry price: < Rs 1,000
  - Universe: EQ series, 50d median ADT >= Rs 10 Cr, nominal price >= Rs 10, >= 252d history
  - Execution: day_limit (+2% cap), sizing_basis: prev_close, 15 bps flat slippage,
    tick rounding, APPROACH_3, full India statutory + Rs 14.75 DP + FY tax
  - Bound: pessimistic (write_off) across FULL (2007-2026), H1 (2007-2020), H2 (2021-2026)

Candidates tested vs. Champion Baseline (TrendMomentumPIT CAP_2PCT_V2 = 22.04% FULL):
  S1_Clenow_SlopeR2      : Monthly+Arm2, Close >= 1.03*EMA100, ranked by 90d exp slope * R^2, exit Close < EMA100
  S2_52WHigh_Prox        : Monthly+Arm2, Close >= 1.03*EMA100 & Supertrend==1, ranked by Close / 52W High, exit Close < EMA100
  S3_TightFlag_EOD       : Daily EOD breakout (63d ret >= +30%, Close > SMA50 > SMA200, 10d range <= 12%,
                           Close > high10_prev & Vol >= 1.25x med50), exit Close < SMA20 (no rank drops)
  S4_Donchian_50_20_Reg  : Daily EOD breakout (Close > high50_prev & Close > SMA200), exit Close < low20_prev (no rank drops)
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from nse_quant_lab.base_strategy import BaseStrategy
from nse_quant_lab.data_loader import load_pit_universe
from nse_quant_lab.engine import BacktestEngine
from nse_quant_lab.indicators import compute_indicators as compute_base_indicators
from nse_quant_lab.price_basis import BASIS_COLUMNS, nominal_price
from run_day_limit_sensitivity import PANEL, base_cfg, load_benchmark, summarize_run
from run_phase4b_grid import PERIODS

OUT_DIR = ROOT / "results" / "research" / "day_limit_audit_2026_12" / "new_eod_candidates"
RUNS_DIR = OUT_DIR / "runs"
OUT_DIR.mkdir(parents=True, exist_ok=True)
RUNS_DIR.mkdir(parents=True, exist_ok=True)

P4B_RUNS_DIR = ROOT / "results" / "research" / "day_limit_audit_2026_12" / "phase4b" / "runs"

MIN_ADT = 1.0e8
MIN_PRICE = 10.0
MIN_HISTORY = 252
REGIME_SMA = 200
CLENOW_WIN = 90


def rolling_clenow_score(close: pd.Series, window: int = CLENOW_WIN) -> np.ndarray:
    """Vectorized 90d annualized exponential regression slope * R^2 on log(close)."""
    n = len(close)
    out = np.full(n, np.nan, dtype=float)
    if n < window:
        return out
    y = np.log(np.where(close.values > 0, close.values, np.nan))
    x = np.arange(window, dtype=float)
    xc = x - x.mean()
    ss_xx = float(np.sum(xc ** 2))
    # Build sliding windows cleanly (pure numpy view, zero copy)
    win_y = np.lib.stride_tricks.sliding_window_view(y, window)
    valid = np.all(np.isfinite(win_y), axis=1)
    if not valid.any():
        return out
    vy = win_y[valid]
    y_mean = vy.mean(axis=1, keepdims=True)
    yc = vy - y_mean
    sum_xy = vy @ xc
    ss_yy = np.sum(yc ** 2, axis=1)
    slope = sum_xy / ss_xx
    ann_slope = np.exp(np.clip(slope * 252.0, -5.0, 5.0)) - 1.0
    r2 = np.where(ss_yy > 1e-12, (sum_xy ** 2) / (ss_xx * ss_yy), 0.0)
    out[window - 1 :][valid] = ann_slope * np.clip(r2, 0.0, 1.0)
    return out


def compute_all_eod_indicators(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    src = df.sort_values("date").reset_index(drop=True)
    needed = ["date", "open", "high", "low", "close", "volume"]
    out = compute_base_indicators(src[needed].copy(), SimpleNamespace(min_history_sessions=0))
    if out.empty:
        return out
    out = out.sort_values("date").reset_index(drop=True)
    for col in BASIS_COLUMNS:
        if col in src:
            out[col] = src[col].values

    c = out["close"]
    h = out["high"]
    l = out["low"]
    v = out["volume"]
    to = src["turnover"] if "turnover" in src.columns else c * v

    out["adt50m"] = to.rolling(50, min_periods=50).median().values
    out["vol50m"] = v.rolling(50, min_periods=50).median().values
    out["series"] = src["series"].astype(str).values if "series" in src.columns else "EQ"
    out["hist_n"] = np.arange(1, len(out) + 1)

    out["sma20"] = c.rolling(20, min_periods=20).mean()
    out["sma50"] = c.rolling(50, min_periods=50).mean()
    out["sma200"] = c.rolling(200, min_periods=200).mean()
    out["w52high"] = h.rolling(252, min_periods=200).max()
    out["prox_52w"] = c / out["w52high"].replace(0.0, np.nan)
    out["ret_63"] = c / c.shift(63) - 1.0
    out["ret_126"] = c / c.shift(126) - 1.0
    out["clenow_90"] = rolling_clenow_score(c, CLENOW_WIN)

    # Strictly causal prior windows (shift(1)) for breakout / exit triggers
    out["high10_prev"] = h.rolling(10, min_periods=10).max().shift(1)
    out["low10_prev"] = l.rolling(10, min_periods=10).min().shift(1)
    out["flag_range_prev"] = (out["high10_prev"] / out["low10_prev"].replace(0.0, np.nan)) - 1.0
    out["high50_prev"] = h.rolling(50, min_periods=50).max().shift(1)
    out["low20_prev"] = l.rolling(20, min_periods=20).min().shift(1)
    return out


class MonthlyHoldFixCandidate(BaseStrategy):
    rebalance_frequency = "MONTHLY"

    def __init__(
        self,
        name_tag: str,
        config,
        benchmark: pd.Series,
        memo: Dict[int, pd.DataFrame],
        new_by_date: Dict[pd.Timestamp, pd.DataFrame],
        ind_by_sym: Dict[str, pd.DataFrame],
        bear_cache: Dict[pd.Timestamp, bool],
        schedule_cache: Dict[Tuple[pd.Timestamp, pd.Timestamp], Dict[pd.Timestamp, pd.Timestamp]],
        score_col: str,
        tie_col: str,
    ):
        super().__init__(config=config)
        self.name = name_tag
        self._bench = benchmark
        self._memo = memo
        self._new_by_date = new_by_date
        self._ind_by_sym = ind_by_sym
        self._bear_cache = bear_cache
        self._schedule_cache = schedule_cache
        self.score_col = score_col
        self.tie_col = tie_col

    def compute_indicators(self, df: pd.DataFrame, config=None) -> pd.DataFrame:
        return self._memo[id(df)]

    def _is_bear(self, dt: pd.Timestamp) -> bool:
        return self._bear_cache.get(dt, True)

    def get_rebalance_schedule(self, timeline, eval_start, eval_end, config=None):
        key = ("MONTHLY_ARM2", pd.Timestamp(eval_start), pd.Timestamp(eval_end))
        if key in self._schedule_cache:
            return self._schedule_cache[key]
        date_to_idx = {d: i for i, d in enumerate(timeline)}
        df_dates = pd.DataFrame({"date": timeline})
        df_dates["year_month"] = df_dates["date"].dt.to_period("M")
        month_last_sessions = df_dates.groupby("year_month")["date"].max().tolist()
        decision_to_exec_map: Dict[pd.Timestamp, pd.Timestamp] = {}
        for d_dec in month_last_sessions:
            if d_dec in date_to_idx:
                idx = date_to_idx[d_dec]
                if idx + 1 < len(timeline):
                    d_exec = timeline[idx + 1]
                    if eval_start <= d_exec <= eval_end:
                        decision_to_exec_map[d_dec] = d_exec
        for i in range(1, len(timeline)):
            d_prev, d_curr = timeline[i - 1], timeline[i]
            if self._is_bear(d_prev) and (not self._is_bear(d_curr)) and d_curr not in decision_to_exec_map:
                if i + 1 < len(timeline):
                    d_exec = timeline[i + 1]
                    if eval_start <= d_exec <= eval_end:
                        decision_to_exec_map[d_curr] = d_exec
        res = {v: k for k, v in decision_to_exec_map.items()}
        self._schedule_cache[key] = res
        return res

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        empty = pd.DataFrame(columns=["symbol", "close", "turnover_50d", "rank"])
        parts: List[pd.DataFrame] = []
        if not self._is_bear(decision_date):
            ndf = self._new_by_date.get(decision_date)
            if ndf is not None and not ndf.empty:
                parts.append(ndf[["score", "tie", "adt", "trade_close"]])
        seen_new = set(parts[0].index) if parts else set()
        held_rows = []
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
                sc = float(r[self.score_col])
                tv = float(r[self.tie_col])
                held_rows.append((sym, sc if np.isfinite(sc) else -9999.0, tv if np.isfinite(tv) else 0.0, float(r["adt50m"]), nominal_price(r)))
        if held_rows:
            parts.append(pd.DataFrame(held_rows, columns=["symbol", "score", "tie", "adt", "trade_close"]).set_index("symbol"))
        if not parts:
            return empty
        sel = pd.concat(parts, axis=0) if len(parts) > 1 else parts[0].copy()
        sel["s_sort"] = sel["score"].fillna(-9999.0)
        sel["t_sort"] = sel["tie"].fillna(-9999.0)
        sel = sel.sort_values(by=["s_sort", "t_sort", "adt"], ascending=[False, False, False])
        out = pd.DataFrame(
            {"symbol": sel.index, "close": sel["trade_close"].values, "turnover_50d": sel["adt"].values, "rank": np.arange(1, len(sel) + 1)},
            index=sel.index,
        )
        out.index.name = None
        return out

    def evaluate_daily_exits(self, universe, decision_date, open_positions, config) -> Dict[str, str]:
        exits: Dict[str, str] = {}
        for sym in sorted(open_positions):
            df = self._ind_by_sym.get(sym)
            if df is None or df.empty:
                continue
            dates = df["date"].values
            k = int(np.searchsorted(dates, np.datetime64(decision_date)))
            if k < len(dates) and dates[k] == np.datetime64(decision_date):
                r = df.iloc[k]
                ema = float(r["ema100"])
                if not np.isnan(ema) and float(r["close"]) < ema:
                    exits[sym] = "STRUCTURAL_EMA100"
        return exits


class DailyBreakoutCandidate(BaseStrategy):
    rebalance_frequency = "DAILY"

    def __init__(
        self,
        name_tag: str,
        config,
        memo: Dict[int, pd.DataFrame],
        new_by_date: Dict[pd.Timestamp, pd.DataFrame],
        exit_index: Dict[str, Dict[pd.Timestamp, float]],
        exit_reason: str,
        bear_cache: Dict[pd.Timestamp, bool],
    ):
        super().__init__(config=config)
        self.name = name_tag
        self._memo = memo
        self._new_by_date = new_by_date
        self._exit_index = exit_index
        self._exit_reason = exit_reason
        self._bear_cache = bear_cache

    def compute_indicators(self, df: pd.DataFrame, config=None) -> pd.DataFrame:
        return self._memo[id(df)]

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        empty = pd.DataFrame(columns=["symbol", "close", "turnover_50d", "rank"])
        if len(current_holdings) >= int(config.portfolio_size):
            return empty
        if self._bear_cache.get(decision_date, True):
            return empty
        ndf = self._new_by_date.get(decision_date)
        if ndf is None or ndf.empty:
            return empty
        sel = ndf.sort_values(by=["score", "adt"], ascending=[False, False])
        out = pd.DataFrame(
            {"symbol": sel["symbol"].values, "close": sel["trade_close"].values, "turnover_50d": sel["adt"].values, "rank": np.arange(1, len(sel) + 1)},
            index=sel["symbol"].values,
        )
        out.index.name = None
        return out

    def evaluate_rebalance_exits(self, universe, decision_date, open_positions, target_symbols, config) -> Dict[str, str]:
        return {}

    def evaluate_daily_exits(self, universe, decision_date, open_positions, config) -> Dict[str, str]:
        exits: Dict[str, str] = {}
        for sym in sorted(open_positions):
            smap = self._exit_index.get(sym)
            if smap is not None and smap.get(decision_date):
                exits[sym] = self._exit_reason
        return exits


def build_candidate_indices(ind_by_sym: Dict[str, pd.DataFrame]):
    s1_chunks, s2_chunks, s3_chunks, s4_chunks = [], [], [], []
    s3_exits: Dict[str, Dict[pd.Timestamp, float]] = {}
    s4_exits: Dict[str, Dict[pd.Timestamp, float]] = {}

    for sym, df in ind_by_sym.items():
        t_close = df["raw_close"] if "raw_close" in df.columns else df["close"]
        base_liq = (
            (df["series"] == "EQ")
            & (df["adt50m"] >= MIN_ADT)
            & (t_close >= MIN_PRICE)
            & (df["hist_n"] >= MIN_HISTORY)
        )

        # S1: Clenow 90d Slope * R^2 + Close >= 1.03 * EMA100
        m1 = base_liq & (df["close"] >= 1.03 * df["ema100"]) & df["clenow_90"].notna()
        if m1.any():
            s1_chunks.append(pd.DataFrame({
                "date": df.loc[m1, "date"].values,
                "symbol": sym,
                "score": df.loc[m1, "clenow_90"].astype(float).values,
                "tie": df.loc[m1, "mom_6m"].fillna(0.0).astype(float).values,
                "adt": df.loc[m1, "adt50m"].astype(float).values,
                "trade_close": t_close.loc[m1].astype(float).values,
            }))

        # S2: 52W High Proximity + Close >= 1.03 * EMA100 & Supertrend == 1
        m2 = base_liq & (df["close"] >= 1.03 * df["ema100"]) & (df["supertrend_dir"] == 1) & df["prox_52w"].notna()
        if m2.any():
            s2_chunks.append(pd.DataFrame({
                "date": df.loc[m2, "date"].values,
                "symbol": sym,
                "score": df.loc[m2, "prox_52w"].astype(float).values,
                "tie": df.loc[m2, "mom_6m"].fillna(0.0).astype(float).values,
                "adt": df.loc[m2, "adt50m"].astype(float).values,
                "trade_close": t_close.loc[m2].astype(float).values,
            }))

        # S3: EOD Tight Flag Breakout (prior 63d surge >= 30%, Stage-2 SMA50>SMA200, 10d range <= 12%, Close > high10_prev, Vol >= 1.25x med50)
        m3 = (
            base_liq
            & (df["ret_63"] >= 0.30)
            & (df["close"] > df["sma50"])
            & (df["sma50"] > df["sma200"])
            & (df["flag_range_prev"] <= 0.12)
            & (df["close"] > df["high10_prev"])
            & (df["volume"] >= 1.25 * df["vol50m"])
        )
        if m3.any():
            s3_chunks.append(pd.DataFrame({
                "date": df.loc[m3, "date"].values,
                "symbol": sym,
                "score": df.loc[m3, "ret_63"].astype(float).values,
                "adt": df.loc[m3, "adt50m"].astype(float).values,
                "trade_close": t_close.loc[m3].astype(float).values,
            }))
        ex3 = df["sma20"].notna() & (df["close"] < df["sma20"])
        if ex3.any():
            s3_exits[sym] = {d: 1.0 for d in df.loc[ex3, "date"]}

        # S4: Donchian 50d High Breakout + Close > SMA200
        m4 = base_liq & (df["close"] > df["sma200"]) & (df["close"] > df["high50_prev"]) & df["ret_126"].notna()
        if m4.any():
            s4_chunks.append(pd.DataFrame({
                "date": df.loc[m4, "date"].values,
                "symbol": sym,
                "score": df.loc[m4, "ret_126"].astype(float).values,
                "adt": df.loc[m4, "adt50m"].astype(float).values,
                "trade_close": t_close.loc[m4].astype(float).values,
            }))
        ex4 = df["low20_prev"].notna() & (df["close"] < df["low20_prev"])
        if ex4.any():
            s4_exits[sym] = {d: 1.0 for d in df.loc[ex4, "date"]}

    def _to_date_dict(chunks: List[pd.DataFrame]) -> Dict[pd.Timestamp, pd.DataFrame]:
        if not chunks:
            return {}
        big = pd.concat(chunks, ignore_index=True)
        return {pd.Timestamp(dt): g.set_index("symbol", drop=False) for dt, g in big.groupby("date")}

    return _to_date_dict(s1_chunks), _to_date_dict(s2_chunks), _to_date_dict(s3_chunks), s3_exits, _to_date_dict(s4_chunks), s4_exits


def main() -> None:
    t0 = time.time()
    print(f"Loading PiT universe from {PANEL} ...", flush=True)
    universe = load_pit_universe("2026-10-30", panel_path=str(PANEL), include_live=False)
    bench = load_benchmark()
    print(f"Loaded {len(universe)} symbols in {time.time() - t0:.1f}s.", flush=True)

    t1 = time.time()
    memo: Dict[int, pd.DataFrame] = {}
    ind_by_sym: Dict[str, pd.DataFrame] = {}
    for sym, df in universe.items():
        ind = compute_all_eod_indicators(df)
        memo[id(df)] = ind
        if not ind.empty:
            ind_by_sym[sym] = ind
    s1_bd, s2_bd, s3_bd, s3_ex, s4_bd, s4_ex = build_candidate_indices(ind_by_sym)

    b_sma200 = bench.rolling(REGIME_SMA, min_periods=REGIME_SMA).mean()
    bear_cache: Dict[pd.Timestamp, bool] = {
        pd.Timestamp(dt): bool(pd.isna(b_sma200.loc[dt]) or float(bench.loc[dt]) < float(b_sma200.loc[dt]))
        for dt in bench.index
    }
    schedule_cache: Dict[Tuple[Any, ...], Dict[pd.Timestamp, pd.Timestamp]] = {}
    print(
        f"Precomputed all EOD indicators in {time.time() - t1:.1f}s. "
        f"(Signal dates: S1={len(s1_bd)}, S2={len(s2_bd)}, S3={len(s3_bd)}, S4={len(s4_bd)})",
        flush=True,
    )

    all_rows: List[Dict[str, Any]] = []
    # Seed Champion reference (CAP_2PCT_V2 pessimistic)
    for period in PERIODS:
        src = P4B_RUNS_DIR / f"CAP_2PCT_V2_{period}_pessimistic.json"
        if src.exists():
            r = json.loads(src.read_text(encoding="utf-8"))
            r["variant"] = "CHAMPION_TM_PIT"
            r["period"] = period
            all_rows.append(r)

    specs = [
        ("S1_Clenow_SlopeR2", "MONTHLY", dict(bd=s1_bd, score="clenow_90", tie="mom_6m")),
        ("S2_52WHigh_Prox", "MONTHLY", dict(bd=s2_bd, score="prox_52w", tie="mom_6m")),
        ("S3_TightFlag_EOD", "DAILY", dict(bd=s3_bd, ex=s3_ex, ex_reason="CLOSE_BELOW_SMA20")),
        ("S4_Donchian_50_20_Reg", "DAILY", dict(bd=s4_bd, ex=s4_ex, ex_reason="CLOSE_BELOW_LOW20")),
    ]

    for v_name, freq, sp in specs:
        for period, (s_dt, e_dt) in PERIODS.items():
            out_file = RUNS_DIR / f"{v_name}_{period}_pessimistic.json"
            if out_file.exists():
                row = json.loads(out_file.read_text(encoding="utf-8"))
                all_rows.append(row)
                print(f"[CACHED] {period:12s} {v_name:22s}: CAGR={row['cagr_pct']:6.2f}%", flush=True)
                continue

            ts = time.time()
            cfg = base_cfg(
                "write_off",
                rebalance_frequency=freq,
                rebalance_hold_rank_buffer=1000,
                execution_mode="day_limit",
                sizing_basis="prev_close",
                slippage_model="flat",
                slippage_pct=0.0015,
                round_limit_to_tick=True,
                limit_cap_pct=0.02,
                gap_limit_cap_pct=0.02,
                execution_approach="APPROACH_3",
            )
            if freq == "MONTHLY":
                strat = MonthlyHoldFixCandidate(
                    v_name, cfg, bench, memo, sp["bd"], ind_by_sym, bear_cache, schedule_cache, sp["score"], sp["tie"]
                )
            else:
                strat = DailyBreakoutCandidate(
                    v_name, cfg, memo, sp["bd"], sp["ex"], sp["ex_reason"], bear_cache
                )

            metrics, trades, _, execs, nav = BacktestEngine(strat, cfg).run(universe, s_dt, e_dt)
            row = summarize_run(v_name, "pessimistic", metrics, trades, execs, nav)
            row["period"] = period
            out_file.write_text(json.dumps(row, indent=2), encoding="utf-8")
            all_rows.append(row)
            print(
                f"[{period:12s}] {v_name:22s}: CAGR={row['cagr_pct']:6.2f}% "
                f"DD={row['max_dd_pct']:6.2f}% Sh={row['sharpe']:4.2f} Cal={row['calmar']:4.2f} "
                f"Tr={row['trades']:4d} Skip={row['skipped_orders']:3d} ({time.time() - ts:.1f}s)",
                flush=True,
            )

    df = pd.DataFrame(all_rows)
    base_map = {r["period"]: float(r["cagr_pct"]) for r in all_rows if r["variant"] == "CHAMPION_TM_PIT"}
    df["delta_vs_champ_pp"] = [round(float(r["cagr_pct"]) - base_map[r["period"]], 2) for r in all_rows]
    df.to_csv(OUT_DIR / "new_eod_summary.csv", index=False)

    split_rows = []
    for v_name in ["CHAMPION_TM_PIT", "S1_Clenow_SlopeR2", "S2_52WHigh_Prox", "S3_TightFlag_EOD", "S4_Donchian_50_20_Reg"]:
        sub = df[df["variant"] == v_name]
        if len(sub) < 3:
            continue
        fr = sub[sub["period"] == "FULL"].iloc[0]
        h1 = sub[sub["period"] == "H1_2007_2020"].iloc[0]
        h2 = sub[sub["period"] == "H2_2021_2026"].iloc[0]
        d1, d2 = float(h1["delta_vs_champ_pp"]), float(h2["delta_vs_champ_pp"])
        if v_name == "CHAMPION_TM_PIT":
            verdict = "CHAMPION_BASELINE"
        elif d1 > 0 and d2 > 0:
            verdict = "WORTHY_BEAT_BOTH"
        elif d1 < 0 and d2 < 0:
            verdict = "REJECT_LOSE_BOTH"
        else:
            verdict = "REJECT_MIXED"
        split_rows.append({
            "variant": v_name,
            "full_nav": fr["final_nav"],
            "full_cagr": fr["cagr_pct"],
            "d_full": fr["delta_vs_champ_pp"],
            "h1_cagr": h1["cagr_pct"],
            "d_h1": d1,
            "h2_cagr": h2["cagr_pct"],
            "d_h2": d2,
            "mdd": fr["max_dd_pct"],
            "sharpe": fr["sharpe"],
            "calmar": fr["calmar"],
            "trades": fr["trades"],
            "win_pct": fr["win_rate_pct"],
            "hold_d": fr["avg_hold_days"],
            "turn_pct": fr["ann_oneway_turnover_pct"],
            "skipped": fr["skipped_orders"],
            "verdict": verdict,
        })

    df_s = pd.DataFrame(split_rows)
    df_s.to_csv(OUT_DIR / "new_eod_split_half.csv", index=False)
    pd.set_option("display.width", 260)
    pd.set_option("display.max_columns", 25)
    print("\n=== NEW DAILY EOD CANDIDATES vs CHAMPION ===")
    print(df_s.to_string(index=False))


if __name__ == "__main__":
    main()
