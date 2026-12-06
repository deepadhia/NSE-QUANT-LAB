"""Research-only controlled A vs B study: Ordinary Stage 2 vs Full Contextual Minervini VCP.

Executes the frozen protocol in CONTEXTUAL_VCP_AB_PROTOCOL_2026-12-03.md without
touching production src/, scripts/, tests/, or MongoDB writes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(Path(__file__).parent)]
from causal_pivots import detect_causal_pivots
from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.execution import is_locked_down, is_locked_up
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy

PANEL = ROOT / "external/nse_archive/clean_panel_execution_v2.parquet"
OUT = ROOT / "results/research/technical_patterns_2026_12/contextual_vcp_2022_26"
PROTOCOL = Path(__file__).parent / "CONTEXTUAL_VCP_AB_PROTOCOL_2026-12-03.md"

WARMUP_START = pd.Timestamp("2020-06-01")
START = pd.Timestamp("2022-01-01")
END = pd.Timestamp("2026-10-30")
ARMS = ("A_ORD60_STAGE2", "B1_VCP_ZZ5_STRICT", "B2_VCP_ZZ5_TOL110")


def cfg() -> BacktestConfig:
    return BacktestConfig(
        initial_capital=100_000.0,
        portfolio_size=5,
        max_open_positions=5,
        rebalance_hold_rank_buffer=500,
        min_turnover_50d=0.0,
        min_price=0.0,
        slippage_pct=0.002,
        unaffordable_policy="TRY_NEXT",
        enforce_pit_universe=False,
        pit_top_n_liquidity=0,
        brokerage_per_order=0.0,
        dp_charge_sell=14.75,
        max_volume_participation_pct=0.10,
        deduct_annual_tax=False,
        execution_approach="APPROACH_3",
    )


def hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_regime_map() -> dict[pd.Timestamp, bool]:
    col = MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=3000)["stock_scanner"]["benchmark_ohlcv"]
    b = pd.DataFrame(list(col.find({"symbol": "^CRSLDX"}, {"_id": 0, "date": 1, "close": 1})))
    if b.empty:
        raise ValueError("Nifty 500 benchmark ^CRSLDX missing in MongoDB")
    b["date"] = pd.to_datetime(b["date"])
    b = b.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    b["sma200"] = b["close"].rolling(200, min_periods=200).mean()
    b["ok"] = b["close"] > b["sma200"]
    return dict(zip(b["date"], b["ok"].fillna(False)))


def detect_swings_zz(highs: np.ndarray, lows: np.ndarray, reversal_pct: float = 0.05):
    """Causal stateful ZigZag on [highs, lows] within window; at most one extreme per bar."""
    n = len(highs)
    if n == 0:
        return []
    swings = []
    direction = 0
    hi_idx, hi_price = 0, float(highs[0])
    lo_idx, lo_price = 0, float(lows[0])
    for i in range(1, n):
        hi_i = float(highs[i])
        lo_i = float(lows[i])
        if direction >= 0:
            if hi_i >= hi_price:
                hi_price, hi_idx = hi_i, i
            elif lo_i <= hi_price * (1.0 - reversal_pct):
                swings.append((hi_idx, hi_price, "H"))
                direction = -1
                lo_price, lo_idx = lo_i, i
        else:
            if lo_i <= lo_price:
                lo_price, lo_idx = lo_i, i
            elif hi_i >= lo_price * (1.0 + reversal_pct):
                swings.append((lo_idx, lo_price, "L"))
                direction = 1
                hi_price, hi_idx = hi_i, i
    return swings


def analyse_vcp_window(highs: np.ndarray, lows: np.ndarray, rev_pct: float = 0.05) -> dict | None:
    """Evaluate 130-bar ZigZag VCP geometry up to current bar (strictly causal)."""
    if len(highs) < 130:
        return None
    tail_hi = float(np.max(highs[-10:]))
    tail_lo = float(np.min(lows[-10:]))
    if tail_hi <= 0:
        return None
    final_range_pct = (tail_hi - tail_lo) / tail_hi
    if final_range_pct > 0.10:
        return None

    swings = detect_swings_zz(highs, lows, rev_pct)
    high_swings = [s for s in swings if s[2] == "H"]
    if high_swings:
        base_high = max(high_swings, key=lambda s: s[1])
        base_swings = [s for s in swings if s[0] >= base_high[0]]
    else:
        base_swings = swings

    depths = []
    for a, b in zip(base_swings, base_swings[1:]):
        if a[2] == "H" and b[2] == "L" and a[1] > 0:
            depths.append((a[1] - b[1]) / a[1])

    num = len(depths)
    if num < 2 or num > 6:
        return None
    if not all(cur <= prev * 1.10 for prev, cur in zip(depths, depths[1:])):
        return None
    if depths[0] > 0.35 or depths[-1] > 0.10:
        return None

    tol_100 = all(cur < prev for prev, cur in zip(depths, depths[1:]))

    last_high = None
    last_low = None
    for s in reversed(base_swings):
        if last_high is None and s[2] == "H":
            last_high = s
        elif last_low is None and s[2] == "L":
            last_low = s
        if last_high is not None and last_low is not None:
            break
    if last_high is None or last_low is None or last_low[1] >= last_high[1]:
        return None

    return {
        "pivot": float(last_high[1]),
        "stop": float(last_low[1]),
        "num": num,
        "first_depth": depths[0],
        "final_depth": depths[-1],
        "final_range_pct": final_range_pct,
        "tol_100": tol_100,
    }


def prepare_panel_features(panel: pd.DataFrame, regime_map: dict[pd.Timestamp, bool]) -> pd.DataFrame:
    """Compute causal indicators and cross-sectional RS_252 rank on panel."""
    df = panel.sort_values(["symbol", "date"], kind="mergesort").reset_index(drop=True).copy()
    df["regime_ok"] = df["date"].map(regime_map).fillna(False).to_numpy()

    g = df.groupby("symbol", sort=False)
    df["hist_n"] = g.cumcount() + 1
    df["adt50"] = g["turnover"].rolling(50, min_periods=50).median().reset_index(level=0, drop=True)
    df["adt_prev"] = df.groupby("symbol", sort=False)["adt50"].shift(1)
    df["ret1"] = g["close"].pct_change()
    df["sig20"] = df.groupby("symbol", sort=False)["ret1"].rolling(20, min_periods=10).std().reset_index(level=0, drop=True)
    df["sig_prev"] = df.groupby("symbol", sort=False)["sig20"].shift(1)

    df["vol_ma50"] = g["volume"].rolling(50, min_periods=50).mean().reset_index(level=0, drop=True)
    df["vol_ma10"] = g["volume"].rolling(10, min_periods=10).mean().reset_index(level=0, drop=True)
    df["vol_ma130"] = g["volume"].rolling(130, min_periods=130).mean().reset_index(level=0, drop=True)

    df["sma50"] = g["close"].rolling(50, min_periods=50).mean().reset_index(level=0, drop=True)
    df["sma150"] = g["close"].rolling(150, min_periods=150).mean().reset_index(level=0, drop=True)
    df["sma200"] = g["close"].rolling(200, min_periods=200).mean().reset_index(level=0, drop=True)
    df["sma200_21"] = g["sma200"].shift(21)
    df["hi252"] = g["high"].rolling(252, min_periods=252).max().reset_index(level=0, drop=True)
    df["lo252"] = g["low"].rolling(252, min_periods=252).min().reset_index(level=0, drop=True)

    hi60 = g["high"].rolling(60, min_periods=60).max().reset_index(level=0, drop=True)
    df["hi60_prev"] = df.groupby("symbol", sort=False)[hi60.name if False else "high"].transform(lambda s: s) if False else pd.Series(hi60, index=df.index)
    df["_hi60"] = hi60
    df["hi60_prev"] = df.groupby("symbol", sort=False)["_hi60"].shift(1)

    hi10 = g["high"].rolling(10, min_periods=10).max().reset_index(level=0, drop=True)
    lo10 = g["low"].rolling(10, min_periods=10).min().reset_index(level=0, drop=True)
    df["range10_ok"] = ((hi10 - lo10) / hi10 <= 0.10).fillna(False)

    df["r252"] = g["close"].pct_change(252)
    df["prev_close"] = g["close"].shift(1)
    df["bo60"] = (df["prev_close"] <= df["hi60_prev"]) & (df["close"] > df["hi60_prev"])
    df["bo_vol15"] = (df["vol_ma50"] > 0) & (df["volume"] >= 1.5 * df["vol_ma50"])
    df["vol_dry"] = (df["vol_ma130"] > 0) & ((df["vol_ma10"] / df["vol_ma130"]) <= 0.80)

    df["tt8"] = (
        (df["hist_n"] >= 252)
        & (df["close"] > df["sma50"])
        & (df["close"] > df["sma150"])
        & (df["close"] > df["sma200"])
        & (df["sma50"] > df["sma150"])
        & (df["sma150"] > df["sma200"])
        & (df["sma200"] > df["sma200_21"])
        & (df["lo252"] > 0)
        & (df["close"] >= 1.30 * df["lo252"])
        & (df["close"] >= 0.75 * df["hi252"])
    ).fillna(False)

    # Cross-sectional RS_252 rank across broad eligible NSE pool
    rs_mask = (df["series"] == "EQ") & (df["hist_n"] >= 252) & (df["adt50"] >= 1e7) & (df["raw_close"] >= 10.0)
    df["rs252"] = np.nan
    df.loc[rs_mask, "rs252"] = df.loc[rs_mask].groupby("date")["r252"].rank(pct=True) * 100.0

    # Pocket pivot / 1.5x up-vol accumulation over trailing 120 bars
    up = df["close"] > df["prev_close"]
    down = df["close"] < df["prev_close"]
    df["_down_vol"] = np.where(down, df["volume"], np.nan)
    df["_max_down_10"] = df.groupby("symbol", sort=False)["_down_vol"].rolling(10, min_periods=1).max().reset_index(level=0, drop=True)
    max_down_10_prev = df.groupby("symbol", sort=False)["_max_down_10"].shift(1)
    is_acc = up & (
        (max_down_10_prev.notna() & (df["volume"] > max_down_10_prev))
        | (df["vol_ma50"].notna() & (df["volume"] > 1.5 * df["vol_ma50"]))
    )
    df["_is_acc"] = is_acc.astype(float)
    df["acc_cnt_120"] = df.groupby("symbol", sort=False)["_is_acc"].rolling(120, min_periods=1).sum().reset_index(level=0, drop=True)
    df.drop(columns=["_hi60", "_down_vol", "_max_down_10", "_is_acc", "ret1", "sig20"], inplace=True)
    return df


def dedup_63(rows: list[dict]) -> list[dict]:
    """Filter-first 63-session per-symbol deduplication using symbol-local bar index."""
    if not rows:
        return []
    rows_sorted = sorted(rows, key=lambda r: (r["symbol"], int(r["signal_i"])))
    kept = []
    last_sym = None
    last_i = -999
    for r in rows_sorted:
        sym = r["symbol"]
        si = int(r["signal_i"])
        if sym != last_sym or si - last_i >= 63:
            kept.append(r)
            last_sym = sym
            last_i = si
    return kept


def detect_symbol_signals(
    d: pd.DataFrame,
    start: pd.Timestamp = START,
    end: pd.Timestamp = END,
) -> dict[str, list[dict]]:
    """Detect raw triggers for A_ORD60_STAGE2, B1_VCP_ZZ5_STRICT, and B2_VCP_ZZ5_TOL110."""
    n = len(d)
    sym = str(d["symbol"].iloc[0])
    dates = d["date"].to_numpy()
    series = d["series"].to_numpy()
    hi = d["high"].to_numpy(float)
    lo = d["low"].to_numpy(float)
    cl = d["close"].to_numpy(float)
    adt = d["adt50"].to_numpy(float)
    rawc = d["raw_close"].to_numpy(float)
    tt8 = d["tt8"].to_numpy(bool)
    rs252 = d["rs252"].to_numpy(float)
    bo60 = d["bo60"].to_numpy(bool)
    bovol15 = d["bo_vol15"].to_numpy(bool)
    reg = d["regime_ok"].to_numpy(bool)
    vdry = d["vol_dry"].fillna(False).to_numpy(bool)
    acc_ok = (d["acc_cnt_120"].fillna(0.0) >= 1.0).to_numpy(bool)
    r10 = d["range10_ok"].to_numpy(bool)

    piv55 = detect_causal_pivots(d, 5, 5)
    pv_list = sorted(
        [(int(r.pivot_idx), str(r.kind), float(r.price), int(r.confirm_idx)) for r in piv55.itertuples(index=False)],
        key=lambda z: z[3],
    )
    ptr = 0
    visible_l5 = []

    raw_rows = {arm: [] for arm in ARMS}
    # Independent pending arming state per VCP variant so tol_110 vs tol_100 never contaminate each other
    pending_b1 = None  # tol_100 strict
    pending_b2 = None  # tol_110 phuazz

    for i in range(252, n):
        while ptr < len(pv_list) and pv_list[ptr][3] < i:
            visible_l5.append(pv_list[ptr])
            ptr += 1

        dt = pd.Timestamp(dates[i])
        in_win = start <= dt <= end
        elig_common = (
            in_win
            and str(series[i]) == "EQ"
            and np.isfinite(adt[i])
            and adt[i] >= 3e7
            and np.isfinite(rawc[i])
            and rawc[i] >= 20.0
            and np.isfinite(rs252[i])
        )
        gate_now = elig_common and bool(tt8[i]) and (rs252[i] >= 70.0) and bool(reg[i])

        # --- Arm A: Ordinary Stage 2 60d High Breakout ---
        if gate_now and bool(bo60[i]) and bool(bovol15[i]):
            # Causal stop from prior [i-130:i] (excluding breakout bar i)
            sw_pre = detect_swings_zz(hi[max(0, i - 130):i], lo[max(0, i - 130):i], 0.05)
            zz_lows = [s[1] for s in sw_pre if s[2] == "L"]
            if zz_lows:
                stop_a = zz_lows[-1]
            else:
                l5_lows = [v for v in visible_l5 if v[1] == "low" and v[0] >= i - 40]
                stop_a = max(l5_lows, key=lambda z: z[0])[2] if l5_lows else np.nan
            if np.isfinite(stop_a) and stop_a < cl[i]:
                raw_rows["A_ORD60_STAGE2"].append({
                    "arm": "A_ORD60_STAGE2",
                    "symbol": sym,
                    "signal_i": i,
                    "signal_date": dt,
                    "stop_adjusted": float(stop_a),
                    "pivot_level": np.nan,
                    "adt50": float(adt[i]),
                    "rs252": float(rs252[i]),
                    "month": str(dt.to_period("M")),
                    "contractions": np.nan,
                    "final_range_pct": np.nan,
                })

        # --- Check armed VCP triggers on close[i] >= pivot (strictly causal bar-close trigger -> next-open fill) ---
        for arm_name, pend_ref in (("B1_VCP_ZZ5_STRICT", "b1"), ("B2_VCP_ZZ5_TOL110", "b2")):
            pend = pending_b1 if pend_ref == "b1" else pending_b2
            if pend is not None:
                # Only allow triggering inside study window; if non-EQ or expired, clear
                pend["bars_left"] -= 1
                cleared = False
                if cl[i] >= pend["pivot"]:
                    if gate_now and bool(bovol15[i]) and str(series[i]) == "EQ":
                        raw_rows[arm_name].append({
                            "arm": arm_name,
                            "symbol": sym,
                            "signal_i": i,
                            "signal_date": dt,
                            "stop_adjusted": float(pend["stop"]),
                            "pivot_level": float(pend["pivot"]),
                            "adt50": float(adt[i]),
                            "rs252": float(rs252[i]),
                            "month": str(dt.to_period("M")),
                            "contractions": int(pend["num"]),
                            "final_range_pct": float(pend["final_range_pct"]),
                        })
                    # Whether triggered or extended on dry volume/weak context, disarm this breakout attempt
                    cleared = True
                elif pend["bars_left"] <= 0:
                    cleared = True
                if cleared:
                    if pend_ref == "b1":
                        pending_b1 = None
                    else:
                        pending_b2 = None

        # --- Arm new VCP bases on bar i (can arm slightly before START or inside window as long as entry >= START) ---
        arm_ctx = (
            dt <= end
            and str(series[i]) == "EQ"
            and np.isfinite(adt[i])
            and adt[i] >= 3e7
            and np.isfinite(rawc[i])
            and rawc[i] >= 20.0
            and bool(tt8[i])
            and np.isfinite(rs252[i])
            and rs252[i] >= 70.0
            and bool(vdry[i])
            and bool(acc_ok[i])
            and bool(r10[i])
            and i >= 130
        )
        if arm_ctx and (pending_b1 is None or pending_b2 is None):
            res = analyse_vcp_window(hi[i - 129:i + 1], lo[i - 129:i + 1], rev_pct=0.05)
            if res is not None:
                piv = res["pivot"]
                if piv > cl[i] and piv <= cl[i] * 1.15 and res["stop"] < piv:
                    payload = {
                        "pivot": piv,
                        "stop": res["stop"],
                        "bars_left": 10,
                        "num": res["num"],
                        "final_range_pct": res["final_range_pct"],
                    }
                    if pending_b2 is None:
                        pending_b2 = dict(payload)
                    if pending_b1 is None and res["tol_100"]:
                        pending_b1 = dict(payload)

    return {arm: dedup_63(v) for arm, v in raw_rows.items()}


def attempt_entry_contextual(
    d: pd.DataFrame,
    rec: dict,
    timeline: dict,
    strat: TrendMomentumPITStrategy,
    config: BacktestConfig,
    stop_cap_pct: float = 0.10,
    gap_cap_pct: float = 0.02,
    cost_factor: float = 1.0,
) -> dict:
    """Next-exchange-open entry sizing using lagged ADT/vol only; configurable stop cap."""
    t = int(rec["signal_i"])
    if t + 1 >= len(d):
        return {"status": "NO_NEXT_BAR"}
    ex_global = timeline.get(pd.Timestamp(rec["signal_date"]))
    if ex_global is None or pd.isna(ex_global[1]):
        return {"status": "NO_EXCHANGE_DATE"}
    expected = ex_global[1]
    if pd.Timestamp(d["date"].iloc[t + 1]) != expected:
        return {"status": "MISSING_EXCHANGE_BAR"}

    bar = d.iloc[t + 1]
    if str(bar.series) != "EQ":
        return {"status": "NON_EQ_ENTRY"}
    op = float(bar.raw_open)
    if not np.isfinite(op) or op <= 0:
        return {"status": "BAD_OPEN"}
    factor = float(bar.price_adjustment_factor)
    sig_factor = float(d["price_adjustment_factor"].iloc[t])
    if op > float(d["raw_close"].iloc[t]) / (factor / sig_factor) * (1.0 + gap_cap_pct):
        return {"status": "GAP_CAP"}

    budget = 20_000.0
    lag_adt = float(d["adt_prev"].iloc[t + 1])
    lag_sig = float(d["sig_prev"].iloc[t + 1])
    alloc = min(budget, 0.10 * lag_adt) if np.isfinite(lag_adt) else 0.0
    if alloc < 0.25 * budget:
        return {"status": "PARTICIPATION"}

    rough = max(1, int(alloc // op))
    slip = cost_factor * strat.slippage_pct_for(
        str(rec["symbol"]), {"adt_prev": lag_adt, "sig_prev": lag_sig}, op, rough, "BUY"
    )
    fill = op * (1.0 + slip)
    shares = int(alloc // (fill * (1.0 + config.fees_buffer_pct * cost_factor)))
    if shares < 1:
        return {"status": "UNAFFORDABLE"}
    fee = cost_factor * calc_buy_fees_exact(shares * fill, pd.Timestamp(bar.date), config)["total"]
    while shares > 0 and shares * fill + fee > budget:
        shares -= 1
        fee = cost_factor * calc_buy_fees_exact(shares * fill, pd.Timestamp(bar.date), config)["total"]
    if shares < 1:
        return {"status": "UNAFFORDABLE"}

    entry_adj = fill * factor
    risk = entry_adj - float(rec["stop_adjusted"])
    if risk <= 0:
        return {"status": "INVALID_R", "stop_pct": np.nan}
    stop_pct = risk / entry_adj
    if stop_pct > stop_cap_pct:
        return {"status": "STOP_GT_CAP", "stop_pct": float(stop_pct)}

    prev_close = float(d["raw_close"].iloc[t]) / (factor / sig_factor)
    locked_proxy = is_locked_up(op, float(bar.raw_high), float(bar.raw_low), float(bar.raw_close), prev_close)
    return {
        "status": "FILLED",
        "entry_i": t + 1,
        "entry_date": pd.Timestamp(bar.date),
        "entry_raw_open": op,
        "entry_fill": fill,
        "entry_adjusted": entry_adj,
        "entry_factor": factor,
        "shares": shares,
        "buy_fee": fee,
        "buy_slippage": slip,
        "stop_pct": float(stop_pct),
        "initial_r": float(risk),
        "stop_adjusted": float(rec["stop_adjusted"]),
        "notional": shares * fill + fee,
        "retrospective_entry_locked": bool(locked_proxy),
    }


def simulate_sma200_trail(
    d: pd.DataFrame,
    entry: dict,
    timeline: dict,
    strat: TrendMomentumPITStrategy,
    config: BacktestConfig,
    grace_bars: int = 5,
    cost_factor: float = 1.0,
) -> dict:
    """Chronological execution: hard protective stop + close < SMA200 trailing exit (next-open)."""
    if entry["status"] != "FILLED":
        return {"status": entry["status"]}

    j = int(entry["entry_i"])
    stop = float(entry["stop_adjusted"])
    dates = d["date"].to_numpy()
    factor = d["price_adjustment_factor"].to_numpy(float)
    lo = d["low"].to_numpy(float)
    cl = d["close"].to_numpy(float)
    sma200 = d["sma200"].to_numpy(float)
    raw_open = d["raw_open"].to_numpy(float)
    idx_map = timeline["index"]
    g0 = idx_map[pd.Timestamp(dates[j])]

    exit_i = None
    exit_adj = np.nan
    reason = ""
    entry_day_touch = False
    gap_loss = False
    pending_open_reason = None  # queued at prior close -> sell at k nominal open

    for k in range(j, len(d)):
        day = pd.Timestamp(dates[k])
        gi = idx_map.get(day)
        if gi is None:
            break
        if k > j:
            prev_day = pd.Timestamp(dates[k - 1])
            if prev_day not in idx_map or gi != idx_map[prev_day] + 1:
                return {"status": "MISSING_HELD_BAR", "entry_date": entry["entry_date"], "missing_date": day}

        # Execute queued next-open liquidation (entry-day touch OR SMA200 break)
        if pending_open_reason is not None:
            exit_i = k
            exit_adj = raw_open[k] * factor[k]
            reason = pending_open_reason
            break

        if k == j:
            if lo[k] <= stop:
                entry_day_touch = True
                pending_open_reason = "ENTRY_DAY_TOUCH_NEXT_OPEN"
            continue

        op_adj = raw_open[k] * factor[k]
        if op_adj <= stop:
            exit_i = k
            exit_adj = op_adj
            reason = "STOP_GAP"
            gap_loss = True
            break
        if lo[k] <= stop:
            exit_i = k
            exit_adj = stop
            reason = "STOP"
            break

        bars_held = gi - g0
        if bars_held >= grace_bars and np.isfinite(sma200[k]) and cl[k] < sma200[k]:
            pending_open_reason = "TRAIL_SMA200"

    if exit_i is None:
        last_dt = pd.Timestamp(dates[-1])
        last_cl = float(cl[-1])
        return {
            "status": "CENSORED_PENDING_EXIT" if pending_open_reason else "CENSORED_OPEN",
            "last_date": last_dt,
            "marked_return_pct": 100.0 * (last_cl / float(entry["entry_adjusted"]) - 1.0),
        }

    # Lower-circuit deferral check on any opening/stop exit
    deferred = 0
    while True:
        prev = max(0, exit_i - 1)
        prev_close = float(d["raw_close"].iloc[prev]) / (factor[exit_i] / factor[prev])
        locked = is_locked_down(
            float(d["raw_open"].iloc[exit_i]),
            float(d["raw_high"].iloc[exit_i]),
            float(d["raw_low"].iloc[exit_i]),
            float(d["raw_close"].iloc[exit_i]),
            prev_close,
        )
        if not locked:
            break
        gi_exit = idx_map[pd.Timestamp(dates[exit_i])]
        if gi_exit + 1 >= len(timeline["dates"]):
            return {"status": "CENSORED_CIRCUIT"}
        next_dt = timeline["dates"][gi_exit + 1]
        kk = int(np.searchsorted(dates, np.datetime64(next_dt)))
        if kk >= len(d) or pd.Timestamp(dates[kk]) != next_dt:
            return {"status": "MISSING_HELD_BAR", "entry_date": entry["entry_date"], "missing_date": next_dt}
        exit_i = kk
        exit_adj = float(d["raw_open"].iloc[kk]) * factor[kk]
        deferred += 1
        if not reason.endswith("_LOCK_DEFERRED"):
            reason = f"{reason}_LOCK_DEFERRED"

    verified_col = d["share_action_verified"]
    if any(
        not np.isclose(factor[idx], factor[idx - 1], rtol=1e-8)
        and (pd.isna(verified_col.iloc[idx]) or not isinstance(verified_col.iloc[idx], (bool, np.bool_)) or not bool(verified_col.iloc[idx]))
        for idx in range(j + 1, exit_i + 1)
    ):
        return {"status": "UNVERIFIED_ACTION"}

    ratio = factor[exit_i] / float(entry["entry_factor"])
    shares = float(entry["shares"]) * ratio
    if not np.isclose(shares, round(shares), atol=1e-7, rtol=0):
        return {"status": "FRACTIONAL_ENTITLEMENT"}

    nominal_exit = exit_adj / factor[exit_i]
    slip = cost_factor * strat.slippage_pct_for(
        str(d["symbol"].iloc[exit_i]),
        {"adt_prev": float(d["adt_prev"].iloc[exit_i]), "sig_prev": float(d["sig_prev"].iloc[exit_i])},
        nominal_exit,
        int(round(shares)),
        "SELL",
    )
    nominal_fill = nominal_exit * (1.0 - slip)
    proceeds = shares * nominal_fill
    fee = cost_factor * calc_sell_fees_exact(proceeds, pd.Timestamp(dates[exit_i]), config)["total"]
    pnl = proceeds - fee - float(entry["notional"])
    initial_cash_r = float(entry["shares"]) * float(entry["initial_r"]) / float(entry["entry_factor"])
    net_r = pnl / initial_cash_r if initial_cash_r > 0 else np.nan
    net_ret_pct = 100.0 * pnl / float(entry["notional"])

    # Exclude unknowable intraday high/low on opening-fill exits
    is_open_exit = reason.startswith("STOP_GAP") or reason.startswith("TRAIL_SMA200") or reason.startswith("ENTRY_DAY_TOUCH") or "LOCK_DEFERRED" in reason
    if is_open_exit:
        path = d.iloc[j:exit_i]
        lows_arr = np.r_[path["low"].to_numpy(float), raw_open[exit_i] * factor[exit_i]]
        highs_arr = np.r_[path["high"].to_numpy(float), raw_open[exit_i] * factor[exit_i]]
    else:
        path = d.iloc[j:exit_i + 1]
        lows_arr = path["low"].to_numpy(float)
        highs_arr = path["high"].to_numpy(float)

    mae = 100.0 * (float(np.min(lows_arr)) / float(entry["entry_adjusted"]) - 1.0)
    mfe = 100.0 * (float(np.max(highs_arr)) / float(entry["entry_adjusted"]) - 1.0)

    # Exact 2x cost stress on the IDENTICAL accepted trade & exit path
    notional_2x = float(entry["shares"]) * float(entry["entry_raw_open"]) * (1.0 + 2.0 * float(entry["buy_slippage"])) + 2.0 * float(entry["buy_fee"])
    proceeds_2x = shares * nominal_exit * (1.0 - 2.0 * slip)
    pnl_2x = proceeds_2x - 2.0 * fee - notional_2x
    net_r_2x = pnl_2x / initial_cash_r if initial_cash_r > 0 else np.nan

    return {
        "status": "FILLED",
        "exit_i": exit_i,
        "exit_date": pd.Timestamp(dates[exit_i]),
        "exit_reason": reason,
        "exit_nominal_raw": nominal_exit,
        "exit_nominal_fill": nominal_fill,
        "exit_fee": fee,
        "sell_slippage": slip,
        "shares_at_exit": shares,
        "factor_transition": bool(not np.isclose(ratio, 1.0, atol=1e-9)),
        "net_pnl": float(pnl),
        "net_r": float(net_r),
        "net_r_2x": float(net_r_2x),
        "net_return_pct": float(net_ret_pct),
        "hold_sessions": int(idx_map[pd.Timestamp(dates[exit_i])] - g0),
        "mae_pct": float(mae),
        "mfe_pct": float(mfe),
        "entry_day_touch": entry_day_touch,
        "gap_loss": gap_loss,
        "circuit_deferred_days": deferred,
    }


def cluster_bootstrap_mean(df: pd.DataFrame, col: str, n_boot: int = 1000, seed: int = 42):
    """Conservative issuer and month block bootstrap 95% CI on mean(col)."""
    if df.empty or col not in df.columns:
        return np.nan, np.nan
    rng = np.random.default_rng(seed)
    sym_groups = [g[col].to_numpy(float) for _, g in df.groupby("symbol", sort=False)]
    mon_groups = [g[col].to_numpy(float) for _, g in df.groupby("month", sort=False)]

    def boot(groups):
        if len(groups) < 2:
            return np.nan, np.nan
        means = np.empty(n_boot, dtype=float)
        for b in range(n_boot):
            idx = rng.integers(0, len(groups), size=len(groups))
            vals = np.concatenate([groups[i] for i in idx])
            means[b] = float(np.mean(vals))
        return float(np.quantile(means, 0.025)), float(np.quantile(means, 0.975))

    s_lo, s_hi = boot(sym_groups)
    m_lo, m_hi = boot(mon_groups)
    return min(s_lo, m_lo), max(s_hi, m_hi)


def matched_b_vs_a(
    mature_1x: pd.DataFrame,
    exclude_control_ids: set[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Strictly match mature Arm B trades against mature Arm A on exact (month, rs_dec, stop_band).

    Never relaxes RS decile or stop-distance band to manufacture coverage.
    """
    rows = []
    summaries = []
    a_pool = mature_1x[mature_1x["arm"] == "A_ORD60_STAGE2"].copy()
    if exclude_control_ids:
        a_pool = a_pool[~a_pool["signal_id"].isin(exclude_control_ids)].copy()
    if not a_pool.empty:
        a_pool["rs_dec"] = np.minimum(9, np.floor(a_pool["rs252"] / 10.0).astype(int))
        a_pool["sband"] = np.minimum(4, np.floor(a_pool["stop_pct"] * 100.0 / 2.0).astype(int))

    for arm_b in ("B1_VCP_ZZ5_STRICT", "B2_VCP_ZZ5_TOL110"):
        b_df = mature_1x[mature_1x["arm"] == arm_b].copy()
        if b_df.empty:
            continue
        b_df["rs_dec"] = np.minimum(9, np.floor(b_df["rs252"] / 10.0).astype(int))
        b_df["sband"] = np.minimum(4, np.floor(b_df["stop_pct"] * 100.0 / 2.0).astype(int))
        matched_n = 0
        if not a_pool.empty:
            for rec in b_df.to_dict("records"):
                cand = a_pool[
                    (a_pool["month"] == rec["month"])
                    & (a_pool["symbol"] != rec["symbol"])
                    & (a_pool["rs_dec"] == rec["rs_dec"])
                    & (a_pool["sband"] == rec["sband"])
                ]
                if cand.empty:
                    continue
                cand = cand.assign(
                    rs_gap=(cand["rs252"] - rec["rs252"]).abs(),
                    s_gap=(cand["stop_pct"] - rec["stop_pct"]).abs(),
                ).sort_values(["rs_gap", "s_gap", "symbol"])
                pick = cand.iloc[0]
                matched_n += 1
                rows.append({
                    "arm_b": arm_b,
                    "b_signal_id": rec["signal_id"],
                    "a_signal_id": pick["signal_id"],
                    "symbol": rec["symbol"],
                    "a_symbol": pick["symbol"],
                    "month": rec["month"],
                    "rs_dec": int(rec["rs_dec"]),
                    "stop_band": int(rec["sband"]),
                    "b_rs252": float(rec["rs252"]),
                    "a_rs252": float(pick["rs252"]),
                    "b_stop_pct": float(rec["stop_pct"]),
                    "a_stop_pct": float(pick["stop_pct"]),
                    "diff_r": float(rec["net_r"] - pick["net_r"]),
                    "diff_ret_pct": float(rec["net_return_pct"] - pick["net_return_pct"]),
                })
        sub_m = pd.DataFrame([r for r in rows if r["arm_b"] == arm_b])
        b_n = len(b_df)
        unmatched_n = b_n - matched_n
        if not sub_m.empty:
            ci_lo, ci_hi = cluster_bootstrap_mean(sub_m, "diff_r")
            counts = sub_m["a_signal_id"].value_counts()
            unique_ctrl = int(len(counts))
            repeated_ctrl = int((counts > 1).sum())
            max_reuse = int(counts.max())
            mean_diff_r = float(sub_m["diff_r"].mean())
            mean_diff_ret = float(sub_m["diff_ret_pct"].mean())
        else:
            ci_lo, ci_hi = np.nan, np.nan
            unique_ctrl = repeated_ctrl = max_reuse = 0
            mean_diff_r = mean_diff_ret = np.nan
        summaries.append({
            "arm_b": arm_b,
            "b_mature_n": b_n,
            "matched_n": matched_n,
            "unmatched_n": unmatched_n,
            "match_cov_pct": 100.0 * matched_n / b_n,
            "unique_controls": unique_ctrl,
            "repeated_controls_n": repeated_ctrl,
            "max_control_reuse": max_reuse,
            "mean_diff_r": mean_diff_r,
            "mean_diff_ret_pct": mean_diff_ret,
            "ci_95_lo_r": ci_lo,
            "ci_95_hi_r": ci_hi,
        })
    return pd.DataFrame(rows), pd.DataFrame(summaries)


def summarize_results(ledger: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute primary summary metrics across all arms and subperiods."""
    rows = []

    for arm in ARMS:
        all_a = ledger[ledger["arm"] == arm]
        filled = all_a[all_a["entry_status"] == "FILLED"]
        mature = filled[filled["status"] == "FILLED"].copy()
        censored = filled[filled["status"] != "FILLED"]

        def row_stats(lbl: str, m: pd.DataFrame, total_raw: int, acc_n: int, cens_df: pd.DataFrame):
            if m.empty:
                return {"arm": arm, "split": lbl, "raw_signals": total_raw, "accepted_entries": acc_n, "mature_trades": 0, "censored": len(cens_df)}
            r_vals = m["net_r"].to_numpy(float)
            ret_vals = m["net_return_pct"].to_numpy(float)
            wins = r_vals > 0
            gl_cash = abs(float(m.loc[m["net_pnl"] <= 0, "net_pnl"].sum()))
            gw_cash = float(m.loc[m["net_pnl"] > 0, "net_pnl"].sum())
            pf_cash = gw_cash / gl_cash if gl_cash > 0 else np.inf
            ci_lo, ci_hi = cluster_bootstrap_mean(m, "net_r")

            seq = m.sort_values("signal_date")["net_r"].to_numpy(float) <= 0
            streak = max_streak = 0
            for is_loss in seq:
                streak = streak + 1 if is_loss else 0
                if streak > max_streak:
                    max_streak = streak

            sorted_r = np.sort(r_vals)
            mean_ex1 = float(np.mean(sorted_r[:-1])) if len(sorted_r) > 1 else np.nan
            mean_ex3 = float(np.mean(sorted_r[:-3])) if len(sorted_r) > 3 else np.nan

            cens_open = cens_df[cens_df["status"] == "CENSORED_OPEN"]
            cens_marked = float(cens_open["marked_return_pct"].mean()) if not cens_open.empty else np.nan

            return {
                "arm": arm,
                "split": lbl,
                "raw_signals": total_raw,
                "accepted_entries": acc_n,
                "stop_gt_10pct_rej": int((all_a["entry_status"] == "STOP_GT_CAP").sum()) if lbl == "ALL_2022_26" else np.nan,
                "gap_cap_rej": int((all_a["entry_status"] == "GAP_CAP").sum()) if lbl == "ALL_2022_26" else np.nan,
                "mature_trades": len(m),
                "censored_total": len(cens_df),
                "censored_open": len(cens_open),
                "censored_open_marked_pct": cens_marked,
                "stop_pct_median": float(m["stop_pct"].median() * 100.0),
                "win_rate_pct": float(np.mean(wins) * 100.0),
                "mean_net_r": float(np.mean(r_vals)),
                "median_net_r": float(np.median(r_vals)),
                "ci_95_lo_r": ci_lo,
                "ci_95_hi_r": ci_hi,
                "mean_net_r_2x_cost": float(m["net_r_2x"].mean()),
                "mean_net_r_ex1": mean_ex1,
                "mean_net_r_ex3": mean_ex3,
                "mean_net_ret_pct": float(np.mean(ret_vals)),
                "median_net_ret_pct": float(np.median(ret_vals)),
                "profit_factor_cash": float(pf_cash),
                "avg_win_r": float(np.mean(r_vals[wins])) if np.any(wins) else np.nan,
                "avg_loss_r": float(np.mean(r_vals[~wins])) if np.any(~wins) else np.nan,
                "stop_exit_pct": float(m["exit_reason"].str.startswith("STOP").mean() * 100.0),
                "trail_sma200_exit_pct": float(m["exit_reason"].str.startswith("TRAIL_SMA200").mean() * 100.0),
                "entry_touch_exit_pct": float(m["exit_reason"].str.startswith("ENTRY_DAY_TOUCH").mean() * 100.0),
                "avg_hold_sessions": float(m["hold_sessions"].mean()),
                "max_loss_streak": max_streak,
                "mean_mae_pct": float(m["mae_pct"].mean()),
                "mean_mfe_pct": float(m["mfe_pct"].mean()),
                "stop_le_8pct_mean_r": float(m.loc[m["stop_pct"] <= 0.08, "net_r"].mean()) if (m["stop_pct"] <= 0.08).any() else np.nan,
                "stop_le_8pct_n": int((m["stop_pct"] <= 0.08).sum()),
            }

        rows.append(row_stats("ALL_2022_26", mature, len(all_a), len(filled), censored))
        for sp_lbl, mask_fn in [
            ("2022_2023", lambda df_: df_["signal_date"] <= pd.Timestamp("2023-12-31")),
            ("2024_2026", lambda df_: df_["signal_date"] >= pd.Timestamp("2024-01-01")),
        ]:
            m_sp = mature[mask_fn(mature)] if not mature.empty else mature
            c_sp = censored[mask_fn(censored)] if not censored.empty else censored
            r_sp = all_a[mask_fn(all_a)]
            f_sp = filled[mask_fn(filled)]
            rows.append(row_stats(sp_lbl, m_sp, len(r_sp), len(f_sp), c_sp))

    matched_df, matched_sum = matched_b_vs_a(ledger[(ledger["entry_status"] == "FILLED") & (ledger["status"] == "FILLED")].copy())
    return pd.DataFrame(rows), matched_sum


def build_timeline(panel: pd.DataFrame) -> dict:
    dates = sorted(pd.Timestamp(x) for x in panel.loc[(panel["date"] >= START) & (panel["date"] <= END), "date"].unique())
    index = {dt: i for i, dt in enumerate(dates)}
    out = {"dates": dates, "index": index}
    out.update({dt: (i, dates[i + 1] if i + 1 < len(dates) else pd.NaT) for i, dt in enumerate(dates)})
    return out


def main(smoke: bool = False):
    t0 = time.time()
    dest = OUT / ("smoke_v2" if smoke else "historical")
    dest.mkdir(parents=True, exist_ok=True)
    config = cfg()
    strat = TrendMomentumPITStrategy(config=config, use_regime=False)
    regime_map = load_regime_map()

    cols = [
        "symbol", "date", "series", "open", "high", "low", "close", "volume", "turnover",
        "raw_open", "raw_high", "raw_low", "raw_close", "price_adjustment_factor",
        "split_ratio", "bonus_ratio", "share_action_verified",
    ]
    panel = pd.read_parquet(PANEL, columns=cols)
    panel = panel[(panel["date"] >= WARMUP_START) & (panel["date"] <= END)].copy()
    if smoke:
        smoke_syms = ["TITAGARH", "MAZDOCK", "TRENT", "BEL", "HAL", "CGPOWER", "COCHINSHIP", "TVSMOTOR", "KPITTECH", "HINDALCO"]
        panel = panel[panel["symbol"].isin(smoke_syms)].copy()

    print(f"Prepared raw panel ({len(panel):,} rows, {panel['symbol'].nunique()} symbols); computing features...", flush=True)
    feat_df = prepare_panel_features(panel, regime_map)
    timeline = build_timeline(feat_df)

    all_signals = []
    frames = {}
    for sym, grp in feat_df.groupby("symbol", sort=False):
        if len(grp) < 252:
            continue
        frames[sym] = grp.reset_index(drop=True)
        sigs = detect_symbol_signals(frames[sym], START, END)
        for arm_rows in sigs.values():
            all_signals.extend(arm_rows)

    sig_df = pd.DataFrame(all_signals)
    if not sig_df.empty:
        sig_df["signal_id"] = sig_df["arm"] + "|" + sig_df["symbol"] + "|" + sig_df["signal_date"].dt.strftime("%Y-%m-%d")
        sig_df.to_parquet(dest / "raw_signals.parquet", index=False)
    print(f"Signals detected in {time.time() - t0:.1f}s: {sig_df['arm'].value_counts().to_dict() if not sig_df.empty else {}}", flush=True)

    ledger_1x = []
    for rec in sig_df.to_dict("records"):
        d = frames[rec["symbol"]]
        e1 = attempt_entry_contextual(d, rec, timeline, strat, config, stop_cap_pct=0.10, gap_cap_pct=0.02, cost_factor=1.0)
        r1 = simulate_sma200_trail(d, e1, timeline, strat, config, grace_bars=5, cost_factor=1.0)
        ledger_1x.append({
            **rec,
            "entry_status": e1["status"],
            "stop_pct": e1.get("stop_pct", np.nan),
            "entry_date": e1.get("entry_date", pd.NaT),
            "entry_fill": e1.get("entry_fill", np.nan),
            "entry_shares": e1.get("shares", np.nan),
            "entry_notional": e1.get("notional", np.nan),
            "buy_fee": e1.get("buy_fee", np.nan),
            "initial_r": e1.get("initial_r", np.nan),
            "retrospective_entry_locked": e1.get("retrospective_entry_locked", False),
            **r1,
        })

    l1_df = pd.DataFrame(ledger_1x)
    l1_df.to_parquet(dest / "trade_ledger.parquet", index=False)

    summary_df, matched_sum_df = summarize_results(l1_df)
    summary_df.to_csv(dest / "summary.csv", index=False)
    matched_sum_df.to_csv(dest / "matched_b_vs_a.csv", index=False)

    manifest = {
        "panel_sha256": hash_file(PANEL),
        "protocol_sha256": hash_file(PROTOCOL),
        "runner_sha256": hash_file(Path(__file__)),
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "python": platform.python_version(),
        "smoke": smoke,
        "window": f"{START.date()}..{END.date()}",
        "raw_signals": int(len(sig_df)),
        "ledger_rows": int(len(l1_df)),
        "elapsed_seconds": round(time.time() - t0, 1),
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(summary_df.to_string(index=False))
    if not matched_sum_df.empty:
        print("\n=== MATCHED B vs A ===")
        print(matched_sum_df.to_string(index=False))
    print(f"\nSaved to {dest} in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    main(ap.parse_args().smoke)
