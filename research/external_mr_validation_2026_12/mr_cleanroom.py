"""Clean-room daily mean-reversion feature, execution, and exit engine.

Preserves exact indicator & ATR(14) formulas from external/market-lab/lab/swing.py
(`ba3f7718`) & lab/features.py (`517d3dab`), paired with Learning Lab's causal
next-open fill, Indian CNC delivery fee/DP model, tiered slippage hook,
corporate-action verification, lower-circuit deferral, and right censoring.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.execution import is_locked_down, is_locked_up
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from research.technical_patterns_2026_12.fixed_r_execution import (
    _is_explicitly_verified,
    build_exchange_timeline,
    prepare_execution_frame,
)


def _rma(x: np.ndarray, n: int) -> np.ndarray:
    """Wilder's RMA matching external/market-lab/lab/features.py:rma."""
    return pd.Series(x, dtype="float64").ewm(alpha=1.0 / n, adjust=False).mean().to_numpy()


def _ema(x: np.ndarray, n: int) -> np.ndarray:
    """EMA matching external/market-lab/lab/features.py:ema."""
    return pd.Series(x, dtype="float64").ewm(span=n, adjust=False).mean().to_numpy()


def _shift(x: np.ndarray, k: int = 1, fill: float = np.nan) -> np.ndarray:
    """Array shift matching external/market-lab/lab/features.py:shift."""
    out = np.empty_like(x, dtype=float)
    if k > 0:
        out[:k] = fill
        out[k:] = x[:-k]
    else:
        out[:] = x
    return out


def default_mr_config() -> BacktestConfig:
    """Authoritative Learning Lab delivery fee/execution config for ₹20k slots."""
    return BacktestConfig(
        initial_capital=100_000.0,
        portfolio_size=5,
        max_open_positions=5,
        rebalance_hold_rank_buffer=500,
        min_turnover_50d=0.0,
        min_price=0.0,
        slippage_pct=0.002,
        limit_cap_pct=0.02,
        unaffordable_policy="TRY_NEXT",
        enforce_pit_universe=False,
        pit_top_n_liquidity=0,
        brokerage_per_order=0.0,
        dp_charge_sell=14.75,
        max_volume_participation_pct=0.10,
        deduct_annual_tax=False,
        execution_approach="APPROACH_3",
    )


def compute_mr_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Compute strictly causal features matching lab/swing.py on adjusted OHLC."""
    d = prepare_execution_frame(frame)
    c = d["close"].to_numpy(dtype=float)
    h = d["high"].to_numpy(dtype=float)
    l = d["low"].to_numpy(dtype=float)
    turn = d["turnover"].to_numpy(dtype=float)

    pc = _shift(c, 1, c[0])
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    atr14 = _rma(tr, 14)

    s = pd.Series(c, dtype="float64")
    sma5 = s.rolling(5).mean().to_numpy()
    sma20 = s.rolling(20).mean().to_numpy()
    sd20 = s.rolling(20).std().to_numpy()
    bbl = sma20 - 2.0 * sd20
    sma50 = s.rolling(50).mean().to_numpy()
    sma200 = s.rolling(200).mean().to_numpy()
    ema20 = _ema(c, 20)

    dlt = np.diff(c, prepend=c[0])
    up_move = np.maximum(dlt, 0.0)
    dn_move = np.maximum(-dlt, 0.0)
    rsi2 = 100.0 - 100.0 / (1.0 + _rma(up_move, 2) / np.maximum(_rma(dn_move, 2), 1e-12))

    uptrend = (c > sma200) & (sma50 > sma200) & (ema20 > sma50)
    c1 = _shift(c, 1)
    c2 = _shift(c, 2)
    c3 = _shift(c, 3)
    d3 = (c < c1) & (c1 < c2) & (c2 < c3)

    turn_pos = pd.Series(np.where(turn > 0, turn, np.nan), dtype="float64")
    adt50m = turn_pos.rolling(50, min_periods=50).median().to_numpy()

    d["atr14"] = atr14
    d["sma5"] = sma5
    d["sma20"] = sma20
    d["bbl"] = bbl
    d["sma50"] = sma50
    d["sma200"] = sma200
    d["ema20"] = ema20
    d["rsi2"] = rsi2
    d["uptrend"] = uptrend.astype(bool)
    d["m1_sig"] = ((rsi2 < 10.0) & (c > sma200)).astype(bool)
    d["m2_sig"] = (d3 & uptrend).astype(bool)
    d["m3_sig"] = ((c < bbl) & (c > sma200)).astype(bool)
    d["stop_adjusted_2p5atr"] = c - 2.5 * atr14

    d["adt50m"] = adt50m
    d["log_adt50m"] = np.where(np.isfinite(adt50m) & (adt50m > 0), np.log1p(adt50m), np.nan)
    d["atr14_pct"] = np.where(c > 0, atr14 / c, np.nan)
    d["ret_63"] = s.pct_change(63).to_numpy()
    d["dist_sma200"] = np.where(sma200 > 0, c / sma200 - 1.0, np.nan)
    d["hist_n"] = np.arange(1, len(d) + 1)
    return d


def build_symbol_cache(d: pd.DataFrame, timeline: Optional[Dict[Any, Any]] = None) -> Dict[str, Any]:
    """Pre-extract contiguous numpy arrays once per symbol for 30x+ faster simulation without changing results."""
    dates_ts = [pd.Timestamp(x) for x in d["date"]]
    dates_np = d["date"].to_numpy()
    date_to_g = {dt: i for i, dt in enumerate(timeline["dates"])} if timeline is not None else None
    g_arr = np.array([date_to_g[dt] for dt in dates_ts], dtype=np.int64) if date_to_g is not None else None
    has_ver = "share_action_verified" in d.columns
    if has_ver:
        ver_arr = np.array([_is_explicitly_verified(v) for v in d["share_action_verified"].tolist()], dtype=bool)
    else:
        ver_arr = np.zeros(len(d), dtype=bool)
    return {
        "n": len(d),
        "symbol": str(d["symbol"].iloc[0]),
        "dates_ts": dates_ts,
        "dates_np": dates_np,
        "g_arr": g_arr,
        "series": d["series"].astype(str).to_numpy(),
        "factor": d["price_adjustment_factor"].to_numpy(float),
        "ver_true": ver_arr,
        "has_ver_col": has_ver,
        "raw_open": d["raw_open"].to_numpy(float),
        "raw_high": d["raw_high"].to_numpy(float),
        "raw_low": d["raw_low"].to_numpy(float),
        "raw_close": d["raw_close"].to_numpy(float),
        "high": d["high"].to_numpy(float),
        "low": d["low"].to_numpy(float),
        "close": d["close"].to_numpy(float),
        "sma5": d["sma5"].to_numpy(float) if "sma5" in d.columns else np.full(len(d), np.nan),
        "adt_prev": d["adt_prev"].to_numpy(float),
        "sig_prev": d["sig_prev"].to_numpy(float),
    }


def attempt_mr_entry(
    d: pd.DataFrame,
    rec: Dict[str, Any],
    timeline: Dict[Any, Any],
    strat: Any,
    config: BacktestConfig,
    max_stop_pct: float = 0.25,
    budget: float = 20_000.0,
    cache: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Next-exchange-open entry execution matching fixed_r_core.py mechanics.

    `max_stop_pct=0.25` preserves lab/swing.py's original 2.5*ATR structural stop
    (~9.5% median) without truncating ~68-70% of signals under Stage A's 8% cap.
    Pass `max_stop_pct=0.08` for exact Stage A `fixed_r_core` parity tests.
    """
    sc = cache if cache is not None else build_symbol_cache(d, timeline)
    t = int(rec["signal_i"])
    stop_adj = float(rec["stop_adjusted"])
    if not np.isfinite(stop_adj) or stop_adj <= 0:
        return {"status": "INVALID_STOP"}
    if t + 1 >= sc["n"]:
        return {"status": "NO_NEXT_BAR"}
    sig_dt = sc["dates_ts"][t]
    ex_global = timeline.get(sig_dt)
    if ex_global is None:
        return {"status": "NO_EXCHANGE_DATE"}
    expected = ex_global[1]
    if pd.isna(expected):
        return {"status": "NO_NEXT_BAR"}
    ent_dt = sc["dates_ts"][t + 1]
    if ent_dt != expected:
        return {"status": "MISSING_EXCHANGE_BAR"}

    if sc["series"][t + 1] != "EQ":
        return {"status": "NON_EQ_ENTRY"}
    op = float(sc["raw_open"][t + 1])
    if not np.isfinite(op) or op <= 0:
        return {"status": "BAD_OPEN"}
    factor = float(sc["factor"][t + 1])
    signal_factor = float(sc["factor"][t])
    if not (np.isfinite(factor) and factor > 0 and np.isfinite(signal_factor) and signal_factor > 0):
        return {"status": "UNVERIFIED_FACTOR"}

    prev_close_adj_equiv = float(sc["raw_close"][t]) / (factor / signal_factor)
    if op > prev_close_adj_equiv * (1.0 + config.limit_cap_pct):
        return {"status": "GAP_CAP"}

    lag_adt = float(sc["adt_prev"][t + 1])
    lag_sig = float(sc["sig_prev"][t + 1])
    alloc = min(budget, config.max_volume_participation_pct * lag_adt) if np.isfinite(lag_adt) else 0.0
    if alloc < 0.25 * budget:
        return {"status": "PARTICIPATION"}

    rough = max(1, int(alloc // op))
    slip = strat.slippage_pct_for(rec["symbol"], {"adt_prev": lag_adt, "sig_prev": lag_sig}, op, rough, "BUY")
    fill = op * (1.0 + slip)
    shares = int(alloc // (fill * (1.0 + config.fees_buffer_pct)))
    if shares < 1:
        return {"status": "UNAFFORDABLE"}
    fee = calc_buy_fees_exact(shares * fill, ent_dt, config)["total"]
    while shares > 0 and shares * fill + fee > budget:
        shares -= 1
        fee = calc_buy_fees_exact(shares * fill, ent_dt, config)["total"]
    if shares < 1:
        return {"status": "UNAFFORDABLE"}

    entry_adj = fill * factor
    risk = entry_adj - stop_adj
    if risk <= 0:
        return {"status": "INVALID_R", "stop_pct": np.nan}
    stop_pct = risk / entry_adj
    if stop_pct > max_stop_pct:
        cap_label = "STOP_GT_8PCT" if abs(max_stop_pct - 0.08) < 1e-9 else "STOP_GT_CAP"
        return {"status": cap_label, "stop_pct": stop_pct}

    locked_proxy = is_locked_up(
        op,
        float(sc["raw_high"][t + 1]),
        float(sc["raw_low"][t + 1]),
        float(sc["raw_close"][t + 1]),
        prev_close_adj_equiv,
    )
    return {
        "status": "FILLED",
        "entry_i": t + 1,
        "entry_date": ent_dt,
        "entry_raw_open": op,
        "entry_fill": fill,
        "entry_adjusted": entry_adj,
        "entry_factor": factor,
        "signal_factor": signal_factor,
        "shares": shares,
        "buy_fee": fee,
        "buy_slippage": slip,
        "stop_pct": stop_pct,
        "gt_8pct_stop": bool(stop_pct > 0.08),
        "initial_r": risk,
        "stop_adjusted": stop_adj,
        "notional": shares * fill + fee,
        "raw_entry_notional": shares * op,
        "retrospective_entry_locked": locked_proxy,
    }


def _check_action_transitions_fast(sc: Dict[str, Any], start: int, end: int) -> Tuple[bool, str]:
    factors = sc["factor"][start : end + 1]
    if not np.all(np.isfinite(factors)):
        return False, "UNVERIFIED_ACTION"
    transitions = np.flatnonzero(~np.isclose(factors[1:], factors[:-1], rtol=1e-8)) + 1
    if len(transitions) == 0:
        return True, "OK"
    if not sc["has_ver_col"]:
        return False, "UNVERIFIED_ACTION"
    ver_slice = sc["ver_true"][start : end + 1]
    if not all(bool(ver_slice[int(idx)]) for idx in transitions):
        return False, "UNVERIFIED_ACTION"
    return True, "OK"


def simulate_mr_exit(
    d: pd.DataFrame,
    signal_i: int,
    entry: Dict[str, Any],
    mode: str,
    timeline: Dict[Any, Any],
    strat: Any,
    config: BacktestConfig,
    cache: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Simulate a causal trade outcome for `MR5_10`, `RR2_20`, or `RR3_40`."""
    if entry["status"] != "FILLED":
        return {"status": entry["status"]}

    sc = cache if cache is not None else build_symbol_cache(d, timeline)
    ok_ent, st_ent = _check_action_transitions_fast(sc, int(signal_i), int(entry["entry_i"]))
    if not ok_ent:
        return {"status": st_ent, "candidate_entry_date": entry["entry_date"]}

    if mode == "MR5_10":
        rr: Optional[float] = None
        max_hold = 10
    elif mode == "RR2_20":
        rr = 2.0
        max_hold = 20
    elif mode == "RR3_40":
        rr = 3.0
        max_hold = 40
    else:
        raise ValueError(f"Unsupported MR exit mode: {mode}")

    j = int(entry["entry_i"])
    stop = float(entry["stop_adjusted"])
    target = float(entry["entry_adjusted"] + rr * entry["initial_r"]) if rr is not None else np.inf

    n_bars = sc["n"]
    dates_ts = sc["dates_ts"]
    g_arr = sc["g_arr"]
    series_arr = sc["series"]
    factor = sc["factor"]
    h, l, c = sc["high"], sc["low"], sc["close"]
    raw_open = sc["raw_open"]
    sma5 = sc["sma5"]
    tl_dates = timeline["dates"]

    g0 = int(g_arr[j])
    event = ""
    exit_i: Optional[int] = None
    exit_adj = np.nan
    ambiguous = False
    entry_day_touch = False
    gap_loss = False
    pending_sma5_exit = False
    end_global = min(g0 + max_hold, len(tl_dates) - 1)

    for g in range(g0, end_global + 1):
        # Fast sequential offset check relative to entry index j:
        k = j + (g - g0)
        if k >= n_bars or int(g_arr[k]) != g:
            return {"status": "MISSING_HELD_BAR", "entry_date": entry["entry_date"], "missing_date": tl_dates[g]}
        if series_arr[k] != "EQ":
            return {"status": "NON_EQ_HELD_BAR", "entry_date": entry["entry_date"], "missing_date": tl_dates[g]}

        if g == g0:
            touch_stop = l[k] <= stop
            touch_tgt = (rr is not None) and (h[k] >= target)
            if touch_stop or touch_tgt:
                entry_day_touch = True
                ambiguous = bool(touch_stop and touch_tgt)
                if g + 1 >= len(tl_dates):
                    return {"status": "CENSORED_ENTRY_DAY_TOUCH"}
                kk = j + 1
                if kk >= n_bars or int(g_arr[kk]) != g + 1:
                    return {"status": "MISSING_HELD_BAR", "missing_date": tl_dates[g + 1]}
                if series_arr[kk] != "EQ":
                    return {"status": "NON_EQ_HELD_BAR", "missing_date": tl_dates[g + 1]}
                exit_i = kk
                exit_adj = raw_open[kk] * factor[kk]
                event = "ENTRY_DAY_TOUCH_NEXT_OPEN"
                break
            if mode == "MR5_10" and np.isfinite(sma5[k]) and c[k] > sma5[k]:
                pending_sma5_exit = True
            continue

        if not np.isfinite(raw_open[k]) or raw_open[k] <= 0 or not np.isfinite(factor[k]) or factor[k] <= 0:
            return {"status": "BAD_EXIT_BAR", "exit_date": dates_ts[k]}
        op_adj = raw_open[k] * factor[k]

        if g == g0 + max_hold:
            exit_i = k
            exit_adj = op_adj
            if mode == "MR5_10" and pending_sma5_exit and op_adj > stop:
                event = "SMA5_NEXT_OPEN"
            elif op_adj <= stop:
                event = "STOP_GAP"
                gap_loss = True
            else:
                event = f"TIME_{max_hold}_OPEN"
            break

        if op_adj <= stop:
            exit_i = k
            exit_adj = op_adj
            event = "STOP_GAP"
            gap_loss = True
            break

        if mode == "MR5_10" and pending_sma5_exit:
            exit_i = k
            exit_adj = op_adj
            event = "SMA5_NEXT_OPEN"
            break

        if rr is not None and op_adj >= target:
            exit_i = k
            exit_adj = op_adj
            event = "TARGET_GAP"
            break

        if rr is not None and l[k] <= stop and h[k] >= target:
            ambiguous = True
        if l[k] <= stop:
            exit_i = k
            exit_adj = stop
            event = "STOP"
            break
        if rr is not None and h[k] >= target:
            exit_i = k
            exit_adj = target
            event = "TARGET"
            break

        if mode == "MR5_10" and np.isfinite(sma5[k]) and c[k] > sma5[k]:
            pending_sma5_exit = True

    if exit_i is None:
        return {"status": "CENSORED_PANEL_END"}

    deferred = 0
    if event.startswith("STOP") or event in ("ENTRY_DAY_TOUCH_NEXT_OPEN", "SMA5_NEXT_OPEN", f"TIME_{max_hold}_OPEN"):
        while True:
            prev = max(0, exit_i - 1)
            prev_close = float(sc["raw_close"][prev]) / (factor[exit_i] / factor[prev])
            locked = is_locked_down(
                float(sc["raw_open"][exit_i]),
                float(sc["raw_high"][exit_i]),
                float(sc["raw_low"][exit_i]),
                float(sc["raw_close"][exit_i]),
                prev_close,
            )
            if not locked:
                break
            g_cur = int(g_arr[exit_i])
            g_next = g_cur + 1
            if g_next >= len(tl_dates):
                return {"status": "CENSORED_CIRCUIT"}
            kk = exit_i + 1
            if kk >= n_bars or int(g_arr[kk]) != g_next:
                return {"status": "MISSING_HELD_BAR", "missing_date": tl_dates[g_next]}
            if series_arr[kk] != "EQ":
                return {"status": "NON_EQ_HELD_BAR", "missing_date": tl_dates[g_next]}
            exit_i = kk
            exit_adj = float(raw_open[kk]) * factor[kk]
            deferred += 1
            if event.startswith("STOP"):
                event = "STOP_LOCK_DEFERRED"
            elif event == "ENTRY_DAY_TOUCH_NEXT_OPEN":
                event = "ENTRY_DAY_TOUCH_LOCK_DEFERRED"
            elif event.startswith("SMA5"):
                event = "SMA5_LOCK_DEFERRED"
            else:
                event = f"TIME_{max_hold}_LOCK_DEFERRED"

    if not np.isfinite(factor[exit_i]) or factor[exit_i] <= 0 or not np.isfinite(exit_adj) or exit_adj <= 0:
        return {"status": "BAD_EXIT_BAR", "exit_date": dates_ts[exit_i]}

    ok_hold, st_hold = _check_action_transitions_fast(sc, j, exit_i)
    if not ok_hold:
        return {"status": st_hold, "candidate_exit_date": dates_ts[exit_i]}

    nominal_exit = exit_adj / factor[exit_i]
    slip = strat.slippage_pct_for(
        sc["symbol"],
        {"adt_prev": float(sc["adt_prev"][exit_i]), "sig_prev": float(sc["sig_prev"][exit_i])},
        nominal_exit,
        int(entry["shares"]),
        "SELL",
    )
    nominal_fill = nominal_exit * (1.0 - slip)
    ratio = factor[exit_i] / entry["entry_factor"]
    analytic_shares = entry["shares"] * ratio
    unresolved = not np.isclose(analytic_shares, round(analytic_shares), atol=1e-7, rtol=0)
    if unresolved:
        return {"status": "FRACTIONAL_ENTITLEMENT", "candidate_exit_date": dates_ts[exit_i]}

    proceeds = analytic_shares * nominal_fill
    sell_fee_detail = calc_sell_fees_exact(proceeds, dates_ts[exit_i], config)
    fee = sell_fee_detail["total"]
    pnl = proceeds - fee - entry["notional"]

    # Ideal zero-slippage zero-fee gross comparison on the exact same open/stop/target levels
    gross_entry_adj = float(entry["entry_raw_open"]) * float(entry["entry_factor"])
    gross_pnl = analytic_shares * nominal_exit - entry["raw_entry_notional"]
    gross_pct = 100.0 * (gross_pnl / entry["raw_entry_notional"]) if entry["raw_entry_notional"] > 0 else np.nan
    net_pct = 100.0 * (pnl / entry["notional"]) if entry["notional"] > 0 else np.nan
    cost_burden_pct = gross_pct - net_pct

    initial_cash_r = entry["shares"] * entry["initial_r"] / entry["entry_factor"]
    net_r = pnl / initial_cash_r if initial_cash_r > 0 else np.nan
    gross_r = (exit_adj - gross_entry_adj) / entry["initial_r"] if entry["initial_r"] > 0 else np.nan

    # Exclude unknowable post-exit exit-bar intraday prices
    if event in ("STOP", "TARGET"):
        op_adj_exit = float(raw_open[exit_i] * factor[exit_i])
        lows_arr = np.r_[l[j:exit_i], op_adj_exit, exit_adj]
        highs_arr = np.r_[h[j:exit_i], op_adj_exit, exit_adj]
    else:
        lows_arr = np.r_[l[j:exit_i], exit_adj]
        highs_arr = np.r_[h[j:exit_i], exit_adj]
    mae = float(np.min(lows_arr) / entry["entry_adjusted"] - 1.0)
    mfe = float(np.max(highs_arr) / entry["entry_adjusted"] - 1.0)
    mfe_r = (float(np.max(highs_arr)) - entry["entry_adjusted"]) / entry["initial_r"] if entry["initial_r"] > 0 else np.nan
    mae_r = (float(np.min(lows_arr)) - entry["entry_adjusted"]) / entry["initial_r"] if entry["initial_r"] > 0 else np.nan

    return {
        "status": "FILLED",
        "exit_date": dates_ts[exit_i],
        "exit_reason": event,
        "exit_nominal_raw": nominal_exit,
        "exit_nominal_fill": nominal_fill,
        "exit_fee": fee,
        "dp_fee": sell_fee_detail["dp_charges"],
        "sell_slippage": slip,
        "shares_at_exit_analytic": analytic_shares,
        "gross_pnl": gross_pnl,
        "net_pnl": pnl,
        "gross_pct": gross_pct,
        "net_pct": net_pct,
        "cost_burden_pct": cost_burden_pct,
        "net_r": net_r,
        "gross_r": gross_r,
        "hold_sessions": int(g_arr[exit_i] - g0),
        "mae_pct": 100.0 * mae,
        "mfe_pct": 100.0 * mfe,
        "mae_r": mae_r,
        "mfe_r": mfe_r,
        "hit_2r_mfe": bool(mfe_r >= 2.0),
        "hit_3r_mfe": bool(mfe_r >= 3.0),
        "ambiguous": ambiguous,
        "entry_day_touch": entry_day_touch,
        "gap_loss": gap_loss,
        "circuit_deferred_days": deferred,
    }
