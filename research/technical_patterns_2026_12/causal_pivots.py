"""Clean-room MIT causal pivot detection and completed-week aggregation."""
from __future__ import annotations

from typing import Optional
import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

PIVOT_COLUMNS = [
    "pivot_idx",
    "confirm_idx",
    "pivot_date",
    "confirm_date",
    "kind",
    "price",
    "volume",
]


def detect_causal_pivots(
    df: pd.DataFrame,
    left_bars: int = 5,
    right_bars: int = 5,
) -> pd.DataFrame:
    """Detect symmetric swing pivots strictly causally.

    A pivot at index `c` is a high (low) extremum across `[c - left_bars, c + right_bars]`
    (earliest index wins on exact ties) and is emitted with `confirm_idx = c + right_bars`.
    Outside bars emit separate `kind='high'` and `kind='low'` records.
    """
    if left_bars < 1 or right_bars < 1:
        raise ValueError("left_bars and right_bars must both be >= 1")
    if df.empty:
        return pd.DataFrame(columns=PIVOT_COLUMNS)

    src = df.sort_values("date").reset_index(drop=True)
    n = len(src)
    win = left_bars + 1 + right_bars
    if n < win:
        return pd.DataFrame(columns=PIVOT_COLUMNS)

    highs = src["high"].to_numpy(dtype=np.float64)
    lows = src["low"].to_numpy(dtype=np.float64)
    vols = src["volume"].to_numpy(dtype=np.float64)
    dates = pd.to_datetime(src["date"]).to_numpy()

    win_h = sliding_window_view(highs, win)
    win_l = sliding_window_view(lows, win)

    # argmax / argmin selects the first occurrence when tied; must be strictly at center `left_bars`
    is_ph = np.argmax(win_h, axis=1) == left_bars
    is_pl = np.argmin(win_l, axis=1) == left_bars

    ph_centers = np.flatnonzero(is_ph) + left_bars
    pl_centers = np.flatnonzero(is_pl) + left_bars

    frames = []
    if len(ph_centers):
        c_idx = ph_centers + right_bars
        frames.append(
            pd.DataFrame({
                "pivot_idx": ph_centers,
                "confirm_idx": c_idx,
                "pivot_date": dates[ph_centers],
                "confirm_date": dates[c_idx],
                "kind": "high",
                "price": highs[ph_centers],
                "volume": vols[ph_centers],
            })
        )
    if len(pl_centers):
        c_idx = pl_centers + right_bars
        frames.append(
            pd.DataFrame({
                "pivot_idx": pl_centers,
                "confirm_idx": c_idx,
                "pivot_date": dates[pl_centers],
                "confirm_date": dates[c_idx],
                "kind": "low",
                "price": lows[pl_centers],
                "volume": vols[pl_centers],
            })
        )

    if not frames:
        return pd.DataFrame(columns=PIVOT_COLUMNS)

    out = pd.concat(frames, ignore_index=True)
    return out.sort_values(["pivot_idx", "kind"]).reset_index(drop=True)


def resample_completed_weeks(
    df: pd.DataFrame,
    asof_date: Optional[pd.Timestamp] = None,
) -> pd.DataFrame:
    """Aggregate daily OHLCV into strictly completed Friday-ending weeks as of `asof_date`.

    Any calendar week whose Friday cutoff is strictly after `asof_date` is excluded so a
    mid-week scan can never observe future or partial-week extremes.
    """
    cols = ["week_end", "open", "high", "low", "close", "volume"]
    if df.empty:
        return pd.DataFrame(columns=cols)

    src = df.copy()
    src["date"] = pd.to_datetime(src["date"])
    cutoff = pd.Timestamp(asof_date) if asof_date is not None else src["date"].max()
    src = src[src["date"] <= cutoff].sort_values("date")
    if src.empty:
        return pd.DataFrame(columns=cols)

    # Calendar week end Friday for each trading session
    # weekday(): Mon=0..Fri=4, Sat=5, Sun=6 -> offset to Friday of that Mon-Fri week is (4 - weekday)
    # (for Sat/Sun, shift forward to next Friday as pandas W-FRI does)
    wd = src["date"].dt.weekday
    delta = np.where(wd <= 4, 4 - wd, 11 - wd)
    src["week_end"] = src["date"] + pd.to_timedelta(delta, unit="D")

    completed = src[src["week_end"] <= cutoff]
    if completed.empty:
        return pd.DataFrame(columns=cols)

    wk = (
        completed.groupby("week_end", sort=True)
        .agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum"))
        .reset_index()
    )
    return wk[cols]
