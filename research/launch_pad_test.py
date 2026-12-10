"""
launch_pad_test.py -- Quick Point-in-Time Empirical Audit of "The Launch Pad" Setup.

Tests the Telegram "Launch Pad" claim (21 SMA, 50 SMA, 65 EMA bunched within 1-3%,
watching for breakout out of the bunch) on canonical clean_panel_execution_v2.parquet
(2007-01-01 to 2026-10-30, delisted-inclusive PiT NSE equities) under identical
liquid-tier (ADT >= Rs 10 Cr), cost (15 bps flat + India statutory + DP + FY tax),
and execution rules (decision on Close[t], fill at Open[t+1]).

Variants tested:
  1. V1_Raw_LP3_NoTrend      : Literal post (spread_prev <= 3%, Close > high20_prev & > MAs), no trend/regime, exit Close < SMA50
  2. V2_LP3_TrendRegime      : Launch Pad 3% + Uptrend (Close > SMA200 rising, >= 0.75 * 52W High) + Nifty500 > SMA200 regime, exit Close < SMA50
  3. V3_LP1_Strict_TrendReg  : Strict 1% bunch threshold + same Uptrend + Regime + exit Close < SMA50
  4. V4_NoBunch_Control      : Exact same Breakout + Uptrend + Regime + exit Close < SMA50 WITHOUT MA bunching filter (ablation)
  5. V5_Minervini_Ref        : Repo reference Minervini Stage-2 monthly baseline under identical capital/cost/bound settings
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from nse_quant_lab.base_strategy import BaseStrategy
from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.data_loader import load_pit_universe
from nse_quant_lab.db.mongo_client import MongoDatabase
from nse_quant_lab.engine import BacktestEngine
from nse_quant_lab.price_basis import nominal_price
from nse_quant_lab.strategies.minervini import MinerviniStrategy

PANEL = ROOT / "external" / "nse_archive" / "clean_panel_execution_v2.parquet"
OUT_DIR = ROOT / "results" / "research" / "launch_pad_quick_check"
OUT_DIR.mkdir(parents=True, exist_ok=True)

START_DATE = "2007-01-01"
END_DATE = "2026-10-30"

MIN_ADT = 1.0e8
MIN_PRICE = 10.0
MIN_HISTORY = 252
REGIME_SMA = 200


def load_benchmark() -> pd.Series:
    db = MongoDatabase.get_instance()
    rows = list(db.get_collection("benchmark_ohlcv").find({"symbol": "^CRSLDX"}, {"_id": 0, "date": 1, "close": 1}))
    if not rows:
        raise RuntimeError("Benchmark ^CRSLDX not found in benchmark_ohlcv.")
    b = pd.DataFrame(rows)
    b["date"] = pd.to_datetime(b["date"])
    return b.drop_duplicates("date", keep="last").sort_values("date").set_index("date")["close"]


def compute_shared_lp_indicators(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame()
    src = df.sort_values("date").reset_index(drop=True)
    out = src.copy()
    close = out["close"]
    high = out["high"]
    low = out["low"]
    volume = out["volume"]
    turnover = src["turnover"] if "turnover" in src.columns else close * volume

    out["sma21"] = close.rolling(21, min_periods=21).mean()
    out["sma50"] = close.rolling(50, min_periods=50).mean()
    out["ema65"] = close.ewm(span=65, adjust=False, min_periods=65).mean()
    out["sma200"] = close.rolling(200, min_periods=200).mean()
    out["sma200_21d_ago"] = out["sma200"].shift(21)

    ma_stack = pd.concat([out["sma21"], out["sma50"], out["ema65"]], axis=1)
    ma_max = ma_stack.max(axis=1)
    ma_min = ma_stack.min(axis=1)
    out["ma_max"] = ma_max
    out["ma_spread"] = (ma_max / ma_min.replace(0.0, np.nan)) - 1.0
    out["ma_spread_prev"] = out["ma_spread"].shift(1)

    # Strictly causal breakout: close > prior 20-day high
    out["high20_prev"] = high.rolling(20, min_periods=20).max().shift(1)
    out["w52high"] = high.rolling(252, min_periods=200).max()
    out["change_126"] = close / close.shift(126) - 1.0

    adt = turnover.rolling(50, min_periods=50).median()
    out["adt50m"] = adt.values
    out["series"] = src["series"].astype(str).values if "series" in src.columns else "EQ"
    out["hist_n"] = np.arange(1, len(out) + 1)
    return out


class LaunchPadResearchStrategy(BaseStrategy):
    rebalance_frequency = "DAILY"

    def __init__(
        self,
        config: BacktestConfig,
        benchmark: pd.Series,
        shared_ind: Dict[str, pd.DataFrame],
        daily_breakout_index: Dict[pd.Timestamp, pd.DataFrame],
        daily_exit_index: Dict[str, Dict[pd.Timestamp, float]],
        max_spread: Optional[float],
        use_uptrend: bool,
        use_regime: bool,
        name_tag: str,
    ):
        super().__init__(config=config)
        self.name = name_tag
        self._bench = benchmark
        self._shared_ind = shared_ind
        self._daily_breakout_index = daily_breakout_index
        self._daily_exit_index = daily_exit_index
        self.max_spread = max_spread
        self.use_uptrend = use_uptrend
        self.use_regime = use_regime

        # Precompute bear-regime lookup once per benchmark series
        b_sma200 = benchmark.rolling(REGIME_SMA, min_periods=REGIME_SMA).mean()
        self._is_bear_map = {
            dt: bool(pd.isna(b_sma200.loc[dt]) or float(benchmark.loc[dt]) < float(b_sma200.loc[dt]))
            for dt in benchmark.index
        }

    def compute_indicators(self, df: pd.DataFrame, config=None) -> pd.DataFrame:
        if df.empty:
            return pd.DataFrame()
        k = id(df)
        if k in self._shared_ind:
            return self._shared_ind[k]
        return compute_shared_lp_indicators(df)

    def select_entry_candidates(
        self,
        universe: Dict[str, pd.DataFrame],
        decision_date: pd.Timestamp,
        current_holdings: Dict[str, Any],
        config: Any,
    ) -> pd.DataFrame:
        empty = pd.DataFrame(columns=["symbol", "close", "turnover_50d", "rank"])
        if len(current_holdings) >= int(config.portfolio_size):
            return empty
        if self.use_regime and self._is_bear_map.get(decision_date, True):
            return empty

        day_df = self._daily_breakout_index.get(decision_date)
        if day_df is None or day_df.empty:
            return empty

        mask = pd.Series(True, index=day_df.index)
        if self.max_spread is not None:
            # Allow bunching on decision bar OR immediately prior bar before breakout bar expanded MAs
            mask &= (day_df["ma_spread_prev"] <= self.max_spread) | (day_df["ma_spread"] <= self.max_spread)

        if self.use_uptrend:
            mask &= (
                (day_df["close"] > day_df["sma200"])
                & (day_df["sma200"] > day_df["sma200_21d_ago"])
                & (day_df["close"] >= 0.75 * day_df["w52high"])
            )

        sel = day_df.loc[mask].copy()
        if sel.empty:
            return empty

        # Prefer non-held, rank by 6M momentum descending (tie-break ADT)
        sel["sort_metric"] = sel["change_126"].fillna(-9999.0)
        sel = sel.sort_values(by=["sort_metric", "adt50m"], ascending=[False, False])

        out = pd.DataFrame(
            {
                "symbol": sel["symbol"].values,
                "close": sel["trade_close"].values,
                "turnover_50d": sel["adt50m"].values,
                "rank": np.arange(1, len(sel) + 1),
            },
            index=sel["symbol"].values,
        )
        out.index.name = None
        return out

    def evaluate_rebalance_exits(self, universe, decision_date, open_positions, target_symbols, config) -> Dict[str, str]:
        return {}

    def evaluate_daily_exits(self, universe, decision_date, open_positions, config) -> Dict[str, str]:
        exits: Dict[str, str] = {}
        for sym in sorted(open_positions):
            # Look up close < sma50 strictly on decision_date
            sym_map = self._daily_exit_index.get(sym)
            if sym_map is None:
                continue
            trig = sym_map.get(decision_date)
            if trig:
                exits[sym] = "CLOSE_BELOW_SMA50"
        return exits


def build_daily_indices(shared_ind: Dict[str, pd.DataFrame]):
    breakout_chunks: List[pd.DataFrame] = []
    exit_index: Dict[str, Dict[pd.Timestamp, float]] = {}

    total_liquid_bars = 0
    spread_3_bars = 0
    spread_1_bars = 0
    bo_total = 0
    bo_3pct = 0
    bo_1pct = 0

    for sym, df in shared_ind.items():
        if df.empty:
            continue
        liquid = (
            (df["series"] == "EQ")
            & (df["adt50m"] >= MIN_ADT)
            & (df["hist_n"] >= MIN_HISTORY)
            & df["sma50"].notna()
            & df["ema65"].notna()
        )
        t_close = df["raw_close"] if "raw_close" in df.columns else df["close"]
        liquid &= t_close >= MIN_PRICE
        total_liquid_bars += int(liquid.sum())

        s3 = liquid & ((df["ma_spread_prev"] <= 0.03) | (df["ma_spread"] <= 0.03))
        s1 = liquid & ((df["ma_spread_prev"] <= 0.01) | (df["ma_spread"] <= 0.01))
        spread_3_bars += int(s3.sum())
        spread_1_bars += int(s1.sum())

        # Base breakout: Close > prior 20-day high and Close > all 3 MAs (21SMA, 50SMA, 65EMA)
        bo = liquid & (df["close"] > df["high20_prev"]) & (df["close"] > df["ma_max"])
        bo_total += int(bo.sum())
        bo_3pct += int((bo & ((df["ma_spread_prev"] <= 0.03) | (df["ma_spread"] <= 0.03))).sum())
        bo_1pct += int((bo & ((df["ma_spread_prev"] <= 0.01) | (df["ma_spread"] <= 0.01))).sum())

        if bo.any():
            sub = df.loc[bo, [
                "date", "close", "sma200", "sma200_21d_ago", "w52high",
                "change_126", "adt50m", "ma_spread", "ma_spread_prev",
            ]].copy()
            sub["symbol"] = sym
            sub["trade_close"] = t_close.loc[bo].values
            breakout_chunks.append(sub)

        ex_mask = df["sma50"].notna() & (df["close"] < df["sma50"])
        if ex_mask.any():
            exit_index[sym] = {d: 1.0 for d in df.loc[ex_mask, "date"]}

    all_bo = pd.concat(breakout_chunks, ignore_index=True) if breakout_chunks else pd.DataFrame()
    by_date: Dict[pd.Timestamp, pd.DataFrame] = {}
    if not all_bo.empty:
        for dt, grp in all_bo.groupby("date"):
            by_date[pd.Timestamp(dt)] = grp

    funnel = {
        "total_liquid_eq_bars": total_liquid_bars,
        "spread_le_3pct_bars": spread_3_bars,
        "spread_le_1pct_bars": spread_1_bars,
        "breakout_20d_above_mas": bo_total,
        "breakout_with_3pct_bunch": bo_3pct,
        "breakout_with_1pct_bunch": bo_1pct,
    }
    return by_date, exit_index, funnel


def base_cfg(**overrides) -> BacktestConfig:
    params = dict(
        initial_capital=500_000.0,
        portfolio_size=10,
        max_open_positions=10,
        rebalance_hold_rank_buffer=1000,
        min_turnover_50d=0.0,
        min_price=0.0,
        unaffordable_policy="TRY_NEXT",
        execution_approach="APPROACH_3",
        execution_mode="open_only",
        sizing_basis="open",
        slippage_model="flat",
        slippage_pct=0.0015,
        enforce_pit_universe=False,
        pit_top_n_liquidity=0,
        max_volume_participation_pct=0.10,
        brokerage_per_order=0.0,
        dp_charge_sell=14.75,
        deduct_annual_tax=True,
        tax_model="india_fy",
        missing_held_bar_policy="write_off",
        fractional_entitlement_policy="floor_no_cash",
        unverified_share_action_policy="accept_factor",
    )
    params.update(overrides)
    return BacktestConfig(**params)


def summarize(name: str, metrics: Dict[str, Any], trades: pd.DataFrame, nav: pd.DataFrame) -> Dict[str, Any]:
    cagr = float(metrics["cagr_pct"])
    mdd = float(metrics["max_drawdown_pct"])
    calmar = round(cagr / abs(mdd), 2) if abs(mdd) > 0 else 0.0
    win_rate = float((trades["net_pnl"] > 0).mean() * 100.0) if not trades.empty else 0.0
    avg_hold = float(trades["hold_days"].mean()) if not trades.empty else 0.0
    pf = 0.0
    if not trades.empty:
        gp = float(trades.loc[trades["net_pnl"] > 0, "net_pnl"].sum())
        gl = abs(float(trades.loc[trades["net_pnl"] < 0, "net_pnl"].sum()))
        pf = round(gp / gl, 2) if gl > 0 else 99.0

    # Compute H1 (2007-2020) and H2 (2021-2026) CAGR from NAV curve
    nav_df = nav.copy()
    nav_df["date"] = pd.to_datetime(nav_df["date"])
    h1 = nav_df[nav_df["date"] <= "2020-12-31"]
    h2 = nav_df[nav_df["date"] >= "2021-01-01"]

    def _sub_cagr(sub: pd.DataFrame) -> float:
        if len(sub) < 2:
            return 0.0
        yrs = max((sub["date"].iloc[-1] - sub["date"].iloc[0]).days / 365.25, 1e-6)
        ratio = float(sub["nav"].iloc[-1]) / max(float(sub["nav"].iloc[0]), 1.0)
        return round(((ratio ** (1.0 / yrs)) - 1.0) * 100.0, 2) if ratio > 0 else -100.0

    return {
        "variant": name,
        "final_nav": round(float(nav_df["nav"].iloc[-1]), 2),
        "cagr_pct": round(cagr, 2),
        "h1_2007_2020_cagr": _sub_cagr(h1),
        "h2_2021_2026_cagr": _sub_cagr(h2),
        "max_dd_pct": round(mdd, 2),
        "sharpe": round(float(metrics["sharpe_ratio"]), 2),
        "calmar": calmar,
        "trades": int(len(trades)),
        "win_rate_pct": round(win_rate, 2),
        "profit_factor": pf,
        "avg_hold_days": round(avg_hold, 1),
    }


def main() -> None:
    t0 = time.time()
    print(f"Loading PiT universe from {PANEL} ...", flush=True)
    universe = load_pit_universe(END_DATE, panel_path=str(PANEL), include_live=False)
    bench = load_benchmark()
    print(f"Loaded {len(universe)} symbols in {time.time() - t0:.1f}s.", flush=True)

    t1 = time.time()
    shared_ind: Dict[str, pd.DataFrame] = {}
    shared_by_id: Dict[int, pd.DataFrame] = {}
    for sym, df in universe.items():
        ind = compute_shared_lp_indicators(df)
        if not ind.empty:
            ind["symbol"] = sym
            shared_ind[sym] = ind
            shared_by_id[id(df)] = ind
    by_date, exit_index, funnel = build_daily_indices(shared_ind)
    print(f"Precomputed Launch Pad indicators & daily index in {time.time() - t1:.1f}s.", flush=True)
    print("SIGNAL FUNNEL:", json.dumps(funnel), flush=True)

    specs = [
        ("V1_Raw_LP3_NoTrend", dict(max_spread=0.03, use_uptrend=False, use_regime=False)),
        ("V2_LP3_TrendRegime", dict(max_spread=0.03, use_uptrend=True, use_regime=True)),
        ("V3_LP1_Strict_TrendReg", dict(max_spread=0.01, use_uptrend=True, use_regime=True)),
        ("V4_NoBunch_Control", dict(max_spread=None, use_uptrend=True, use_regime=True)),
    ]

    results: List[Dict[str, Any]] = []
    for vname, kw in specs:
        ts = time.time()
        cfg = base_cfg(rebalance_frequency="DAILY")
        strat = LaunchPadResearchStrategy(
            config=cfg,
            benchmark=bench,
            shared_ind=shared_by_id,
            daily_breakout_index=by_date,
            daily_exit_index=exit_index,
            name_tag=vname,
            **kw,
        )
        metrics, trades, _, _, nav = BacktestEngine(strat, cfg).run(universe, START_DATE, END_DATE)
        row = summarize(vname, metrics, trades, nav)
        results.append(row)
        print(f"DONE {vname} ({time.time() - ts:.1f}s): {row}", flush=True)

    # Reference Minervini Stage-2 Monthly under identical Rs 5L / 10 slots / 15bps / write_off
    ts = time.time()
    m_cfg = base_cfg(rebalance_frequency="MONTHLY")
    m_strat = MinerviniStrategy(config=m_cfg, benchmark=bench, use_regime=True)
    m_metrics, m_trades, _, _, m_nav = BacktestEngine(m_strat, m_cfg).run(universe, START_DATE, END_DATE)
    m_row = summarize("V5_Minervini_Monthly_Ref", m_metrics, m_trades, m_nav)
    results.append(m_row)
    print(f"DONE V5_Minervini_Monthly_Ref ({time.time() - ts:.1f}s): {m_row}", flush=True)

    df_out = pd.DataFrame(results)
    df_out.to_csv(OUT_DIR / "launch_pad_summary.csv", index=False)
    (OUT_DIR / "launch_pad_funnel.json").write_text(json.dumps(funnel, indent=2), encoding="utf-8")
    print("\n=== SUMMARY TABLE ===")
    print(df_out.to_string(index=False))


if __name__ == "__main__":
    main()
