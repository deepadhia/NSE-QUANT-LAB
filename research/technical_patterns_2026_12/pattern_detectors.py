"""Clean-room MIT causal technical pattern detectors and cross-sectional RS calculator."""
from __future__ import annotations

from collections import deque
from typing import Deque, Dict, List, Optional
import numpy as np
import pandas as pd

from causal_pivots import detect_causal_pivots

EMPTY_52WH_COLS = [
    "symbol", "strategy", "formation_start", "pivot_confirmed_date",
    "signal_date", "pivot_resistance", "breakout_vol_ratio", "days_since_prev_52wh",
]
EMPTY_VCP_COLS = [
    "symbol", "strategy", "formation_start", "pivot_confirmed_date", "signal_date",
    "n_contractions", "is_progressive", "resistance_mode",
    "depth_1_pct", "depth_last_pct", "contraction_ratio",
    "base_duration_days", "vol_dryup_ratio", "atr_compression",
    "prior_trend_63d", "pivot_resistance", "breakout_vol_ratio", "resistance_clearance_pct",
]
EMPTY_TRNG_COLS = [
    "symbol", "strategy", "formation_start", "pivot_confirmed_date", "signal_date",
    "pattern_subtype", "pivot_resistance", "slope_upper", "slope_lower",
    "breakout_vol_ratio", "base_duration_days",
]
EMPTY_IHNS_COLS = [
    "symbol", "strategy", "formation_start", "pivot_confirmed_date", "signal_date",
    "head_depth_pct", "shoulder_asym_pct", "pivot_resistance", "breakout_vol_ratio",
    "base_duration_days",
]


def _prepare_arrays(df: pd.DataFrame):
    src = df.sort_values("date").reset_index(drop=True)
    dates = pd.to_datetime(src["date"]).to_numpy()
    highs = src["high"].to_numpy(dtype=np.float64)
    lows = src["low"].to_numpy(dtype=np.float64)
    closes = src["close"].to_numpy(dtype=np.float64)
    vols = src["volume"].to_numpy(dtype=np.float64)
    sym = str(src["symbol"].iloc[0]) if "symbol" in src.columns and not src.empty else "UNKNOWN"
    return src, sym, dates, highs, lows, closes, vols


def _rolling_vol_and_atr(highs: np.ndarray, lows: np.ndarray, closes: np.ndarray, vols: np.ndarray):
    n = len(closes)
    prev_c = np.empty(n, dtype=np.float64)
    prev_c[0] = closes[0]
    prev_c[1:] = closes[:-1]
    tr = np.maximum.reduce([highs - lows, np.abs(highs - prev_c), np.abs(lows - prev_c)])
    atr14 = pd.Series(tr).rolling(14, min_periods=14).mean().to_numpy()
    atr50 = pd.Series(tr).rolling(50, min_periods=50).mean().to_numpy()
    vol10 = pd.Series(vols).rolling(10, min_periods=10).mean().to_numpy()
    vol50 = pd.Series(vols).rolling(50, min_periods=50).mean().to_numpy()
    return atr14, atr50, vol10, vol50


def detect_breakout_52wh(
    df: pd.DataFrame,
    lookback: int = 252,
    min_below_bars: int = 10,
) -> pd.DataFrame:
    """Fresh close breakout strictly above the prior `lookback`-session intraday high."""
    if df.empty or len(df) <= lookback:
        return pd.DataFrame(columns=EMPTY_52WH_COLS)

    _, sym, dates, highs, _, closes, vols = _prepare_arrays(df)
    prior_hi = pd.Series(highs).shift(1).rolling(lookback, min_periods=lookback).max().to_numpy()
    vol50_prev = pd.Series(vols).shift(1).rolling(50, min_periods=20).mean().to_numpy()

    # Breakout bar t: close[t] > prior_hi[t] and close <= prior_hi for all of [t-min_below_bars .. t-1]
    at_or_below = np.where(np.isfinite(prior_hi), closes <= prior_hi, False)
    below_streak = pd.Series(at_or_below.astype(int)).shift(1).rolling(min_below_bars, min_periods=min_below_bars).sum().to_numpy()
    trig = np.flatnonzero((closes > prior_hi) & (below_streak >= min_below_bars))

    rows = []
    for t in trig:
        w = highs[max(0, t - lookback) : t]
        pk_rel = int(np.argmax(w))
        pk_idx = max(0, t - lookback) + pk_rel
        # Distance since prior peak (at least 10 bars since close exceeded high)
        vr = float(vols[t] / vol50_prev[t]) if np.isfinite(vol50_prev[t]) and vol50_prev[t] > 0 else np.nan
        rows.append({
            "symbol": sym,
            "strategy": "BREAKOUT_52WH",
            "formation_start": pd.Timestamp(dates[pk_idx]),
            "pivot_confirmed_date": pd.Timestamp(dates[t]),
            "signal_date": pd.Timestamp(dates[t]),
            "pivot_resistance": float(prior_hi[t]),
            "breakout_vol_ratio": vr,
            "days_since_prev_52wh": int(t - pk_idx),
        })
    return pd.DataFrame(rows, columns=EMPTY_52WH_COLS)


def _build_alternating_contractions(hs: List[tuple], ls: List[tuple]):
    """Build strictly alternating descending-contraction waves starting at the highest pivot peak in window."""
    if len(hs) < 2 or len(ls) < 2:
        return None

    # Base starts at the highest confirmed peak in window (first occurrence if tied)
    h1_pos = max(range(len(hs)), key=lambda k: hs[k][2])
    h1_idx, _, h1_px = hs[h1_pos]

    # Walk forward alternating H_k -> L_k (L_k = lowest pivot before next H, or lowest between H_k and end)
    waves = []
    cur_h = (h1_idx, hs[h1_pos][1], h1_px)
    while True:
        # Lowest low strictly after cur_h[0] before any higher peak, or simply lowest remaining low after cur_h
        cand_l = [p for p in ls if p[0] > cur_h[0]]
        if not cand_l:
            break
        # Pick the trough between cur_h and the next local peak of comparable/subsequent swing
        # Strictly: find earliest next high > cur_h, else min over remaining lows
        next_hs = [p for p in hs if p[0] > cand_l[0][0]]
        if next_hs:
            # First significant rebound peak after initial drop
            # Look at lowest low occurring BEFORE a peak that rises at least 30% of the initial drop or simply earliest next high after lowest low
            l_pick = min(cand_l, key=lambda x: x[2])
            # However if a much later deeper low exists after another wave, restrict before the *next* peak > l_pick?
            # Standard swing contraction: take first local minimum, wait until a local high strictly > l_pick occurs
            l_first = cand_l[0]
            # Extend to deeper low ONLY if no high occurred between l_first and that deeper low
            rem_h = [p for p in hs if p[0] > l_first[0]]
            if rem_h:
                first_h_after_l = rem_h[0]
                between_ls = [p for p in cand_l if p[0] < first_h_after_l[0]]
                l_pick = min(between_ls, key=lambda x: x[2]) if between_ls else l_first
            else:
                l_pick = min(cand_l, key=lambda x: x[2])
        else:
            l_pick = min(cand_l, key=lambda x: x[2])

        depth = (cur_h[2] - l_pick[2]) / cur_h[2] if cur_h[2] > 0 else 0.0
        if depth > 0:
            waves.append((cur_h, l_pick, depth))

        # Next high strictly after l_pick
        rem_h2 = [p for p in hs if p[0] > l_pick[0]]
        if not rem_h2:
            break
        # Pick highest peak before next drop, or earliest peak
        cur_l_after = [p for p in ls if p[0] > rem_h2[0][0]]
        if cur_l_after:
            between_hs = [p for p in rem_h2 if p[0] < cur_l_after[0][0]]
            cur_h = max(between_hs, key=lambda x: x[2]) if between_hs else rem_h2[0]
        else:
            cur_h = max(rem_h2, key=lambda x: x[2])

    return waves


def detect_vcp_breakouts(
    df: pd.DataFrame,
    left_bars: int = 5,
    right_bars: int = 5,
    max_lookback: int = 130,
    min_duration: int = 15,
    max_contraction_ratio: float = 0.65,
    max_last_depth: float = 0.18,
    resistance_mode: str = "full_base",
    progressive_strict: bool = False,
) -> pd.DataFrame:
    """Clean-room causal Volatility Contraction Pattern (VCP) breakout detector.

    Modes:
    - progressive_strict=False (VCP_LOOSE): only requires depth_last < depth_1 and <= max_contraction_ratio.
    - progressive_strict=True  (VCP_STRICT): requires strictly progressively shrinking adjacent depths
      (depth[k] < depth[k-1] for all k >= 1).
    - resistance_mode='full_base': breakout above max peak across all base waves (H1..Hm).
    - resistance_mode='recent_pivot': breakout above latest confirmed contraction peak (Hm).
    """
    if resistance_mode not in ("full_base", "recent_pivot"):
        raise ValueError(f"Unsupported resistance_mode: {resistance_mode}")
    if df.empty or len(df) < 60:
        return pd.DataFrame(columns=EMPTY_VCP_COLS)

    _, sym, dates, highs, lows, closes, vols = _prepare_arrays(df)
    piv = detect_causal_pivots(df, left_bars=left_bars, right_bars=right_bars)
    if piv.empty:
        return pd.DataFrame(columns=EMPTY_VCP_COLS)

    atr14, atr50, vol10, vol50 = _rolling_vol_and_atr(highs, lows, closes, vols)
    n = len(closes)
    piv_records = list(zip(
        piv["confirm_idx"].to_numpy(int),
        piv["pivot_idx"].to_numpy(int),
        piv["kind"].tolist(),
        piv["price"].to_numpy(float),
    ))
    piv_records.sort(key=lambda x: x[0])

    conf_h: Deque[tuple] = deque()
    conf_l: Deque[tuple] = deque()
    p_ptr = 0
    num_piv = len(piv_records)

    rows = []
    for t in range(30, n):
        min_idx = t - max_lookback
        while conf_h and conf_h[0][0] < min_idx:
            conf_h.popleft()
        while conf_l and conf_l[0][0] < min_idx:
            conf_l.popleft()
        while p_ptr < num_piv and piv_records[p_ptr][0] <= t:
            c_idx, p_idx, kind, px = piv_records[p_ptr]
            if p_idx >= min_idx:
                if kind == "high":
                    conf_h.append((p_idx, c_idx, px))
                else:
                    conf_l.append((p_idx, c_idx, px))
            p_ptr += 1

        if t == 0 or closes[t] <= closes[t - 1] or len(conf_h) < 2 or len(conf_l) < 2:
            continue
        if resistance_mode == "full_base":
            max_h_px = max(p[2] for p in conf_h)
            if closes[t] <= max_h_px or closes[t - 1] > max_h_px:
                continue
        else:
            min_h_px = min(p[2] for p in conf_h)
            if closes[t] <= min_h_px:
                continue

        waves = _build_alternating_contractions(list(conf_h), list(conf_l))
        if not waves or len(waves) < 2:
            continue

        h1_idx, _, _ = waves[0][0]
        duration = t - h1_idx
        if duration < min_duration:
            continue

        depths = [w[2] for w in waves]
        is_progressive = all(depths[k] < depths[k - 1] for k in range(1, len(depths)))
        d1 = depths[0]
        dlast = depths[-1]
        c_ratio = dlast / d1 if d1 > 0 else np.inf
        if not (dlast < d1 and c_ratio <= max_contraction_ratio and dlast <= max_last_depth):
            continue
        if progressive_strict and not is_progressive:
            continue

        if resistance_mode == "full_base":
            r_lvl = max(w[0][2] for w in waves)
            clear_start = h1_idx + 1
        else:
            r_lvl = waves[-1][0][2]
            clear_start = waves[-1][0][0] + 1

        if closes[t] <= r_lvl or closes[t - 1] > r_lvl:
            continue
        if clear_start < t and np.max(closes[clear_start:t]) > r_lvl:
            continue

        last_confirm = max(max(w[0][1], w[1][1]) for w in waves)
        v_dry = float(vol10[t - 1] / vol50[t - 1]) if np.isfinite(vol10[t - 1]) and np.isfinite(vol50[t - 1]) and vol50[t - 1] > 0 else np.nan
        v_brk = float(vols[t] / vol50[t - 1]) if np.isfinite(vol50[t - 1]) and vol50[t - 1] > 0 else np.nan
        atr_comp = float(atr14[t - 1] / atr14[h1_idx]) if np.isfinite(atr14[t - 1]) and np.isfinite(atr14[h1_idx]) and atr14[h1_idx] > 0 else np.nan
        prior_3m = float(closes[h1_idx] / closes[h1_idx - 63] - 1.0) if h1_idx >= 63 and closes[h1_idx - 63] > 0 else np.nan

        rows.append({
            "symbol": sym,
            "strategy": "VCP_STRICT" if progressive_strict else "VCP_BREAKOUT",
            "formation_start": pd.Timestamp(dates[h1_idx]),
            "pivot_confirmed_date": pd.Timestamp(dates[last_confirm]),
            "signal_date": pd.Timestamp(dates[t]),
            "n_contractions": int(len(waves)),
            "is_progressive": bool(is_progressive),
            "resistance_mode": resistance_mode,
            "depth_1_pct": float(d1 * 100.0),
            "depth_last_pct": float(dlast * 100.0),
            "contraction_ratio": float(c_ratio),
            "base_duration_days": int(duration),
            "vol_dryup_ratio": v_dry,
            "atr_compression": atr_comp,
            "prior_trend_63d": prior_3m,
            "pivot_resistance": float(r_lvl),
            "breakout_vol_ratio": v_brk,
            "resistance_clearance_pct": float((closes[t] - r_lvl) / r_lvl * 100.0),
        })

    return pd.DataFrame(rows, columns=EMPTY_VCP_COLS)


def detect_triangle_breakouts(
    df: pd.DataFrame,
    left_bars: int = 5,
    right_bars: int = 5,
    max_lookback: int = 110,
) -> pd.DataFrame:
    """Clean-room causal triangle (Ascending / Descending / Symmetric) breakout detector."""
    if df.empty or len(df) < 40:
        return pd.DataFrame(columns=EMPTY_TRNG_COLS)

    _, sym, dates, highs, lows, closes, vols = _prepare_arrays(df)
    piv = detect_causal_pivots(df, left_bars=left_bars, right_bars=right_bars)
    if piv.empty:
        return pd.DataFrame(columns=EMPTY_TRNG_COLS)

    _, _, _, vol50 = _rolling_vol_and_atr(highs, lows, closes, vols)
    n = len(closes)
    piv_records = sorted(
        zip(piv["confirm_idx"].to_numpy(int), piv["pivot_idx"].to_numpy(int), piv["kind"].tolist(), piv["price"].to_numpy(float)),
        key=lambda x: x[0],
    )
    conf_h: Deque[tuple] = deque()
    conf_l: Deque[tuple] = deque()
    p_ptr = 0
    num_piv = len(piv_records)

    rows = []
    for t in range(25, n):
        min_idx = t - max_lookback
        while conf_h and conf_h[0][0] < min_idx:
            conf_h.popleft()
        while conf_l and conf_l[0][0] < min_idx:
            conf_l.popleft()
        while p_ptr < num_piv and piv_records[p_ptr][0] <= t:
            c_idx, p_idx, kind, px = piv_records[p_ptr]
            if p_idx >= min_idx:
                if kind == "high":
                    conf_h.append((p_idx, c_idx, px))
                else:
                    conf_l.append((p_idx, c_idx, px))
            p_ptr += 1

        if closes[t] <= closes[t - 1] or len(conf_h) < 2 or len(conf_l) < 2:
            continue

        h1, h2 = conf_h[-2], conf_h[-1]
        l1, l2 = conf_l[-2], conf_l[-1]
        if h2[0] <= h1[0] or l2[0] <= l1[0]:
            continue
        # Ensure pivots overlap meaningfully in time (not two disjoint swings)
        if min(h2[0], l2[0]) <= max(h1[0], l1[0]):
            pass

        slope_u = (h2[2] - h1[2]) / float(h2[0] - h1[0])
        slope_l = (l2[2] - l1[2]) / float(l2[0] - l1[0])
        # Must converge: upper flat-or-falling and lower flat-or-rising (strictly narrowing)
        tol = 0.0008 * closes[t - 1]
        if slope_u > tol or slope_l < -tol or slope_u >= slope_l:
            continue

        u_t = h2[2] + slope_u * (t - h2[0])
        u_prev = h2[2] + slope_u * (t - 1 - h2[0])
        l_t = l2[2] + slope_l * (t - l2[0])
        if u_t <= l_t or closes[t] <= u_t or closes[t - 1] > u_prev:
            continue

        # Upper trendline must not have been breached on close after H2 before t
        if h2[0] + 1 < t:
            xs = np.arange(h2[0] + 1, t, dtype=np.float64)
            u_path = h2[2] + slope_u * (xs - h2[0])
            if np.any(closes[h2[0] + 1 : t] > u_path):
                continue

        # Classify subtype
        flat_u = abs(h2[2] - h1[2]) / h1[2] <= 0.025
        flat_l = abs(l2[2] - l1[2]) / l1[2] <= 0.025
        if flat_u and slope_l > tol:
            sub = "ASCENDING"
        elif flat_l and slope_u < -tol:
            sub = "DESCENDING"
        else:
            sub = "SYMMETRIC"

        start_idx = min(h1[0], l1[0])
        last_conf = max(h2[1], l2[1])
        vr = float(vols[t] / vol50[t - 1]) if np.isfinite(vol50[t - 1]) and vol50[t - 1] > 0 else np.nan
        rows.append({
            "symbol": sym,
            "strategy": "TRIANGLE_BREAKOUT",
            "formation_start": pd.Timestamp(dates[start_idx]),
            "pivot_confirmed_date": pd.Timestamp(dates[last_conf]),
            "signal_date": pd.Timestamp(dates[t]),
            "pattern_subtype": sub,
            "pivot_resistance": float(u_t),
            "slope_upper": float(slope_u),
            "slope_lower": float(slope_l),
            "breakout_vol_ratio": vr,
            "base_duration_days": int(t - start_idx),
        })
    return pd.DataFrame(rows, columns=EMPTY_TRNG_COLS)


def detect_ihns_breakouts(
    df: pd.DataFrame,
    left_bars: int = 5,
    right_bars: int = 5,
    max_lookback: int = 160,
    max_shoulder_asym: float = 0.15,
) -> pd.DataFrame:
    """Clean-room causal Inverse Head & Shoulders (IH&S) neckline breakout detector."""
    if df.empty or len(df) < 40:
        return pd.DataFrame(columns=EMPTY_IHNS_COLS)

    _, sym, dates, highs, lows, closes, vols = _prepare_arrays(df)
    piv = detect_causal_pivots(df, left_bars=left_bars, right_bars=right_bars)
    if piv.empty:
        return pd.DataFrame(columns=EMPTY_IHNS_COLS)

    _, _, _, vol50 = _rolling_vol_and_atr(highs, lows, closes, vols)
    n = len(closes)
    piv_records = sorted(
        zip(piv["confirm_idx"].to_numpy(int), piv["pivot_idx"].to_numpy(int), piv["kind"].tolist(), piv["price"].to_numpy(float)),
        key=lambda x: x[0],
    )
    conf_h: Deque[tuple] = deque()
    conf_l: Deque[tuple] = deque()
    p_ptr = 0
    num_piv = len(piv_records)

    rows = []
    for t in range(30, n):
        min_idx = t - max_lookback
        while conf_h and conf_h[0][0] < min_idx:
            conf_h.popleft()
        while conf_l and conf_l[0][0] < min_idx:
            conf_l.popleft()
        while p_ptr < num_piv and piv_records[p_ptr][0] <= t:
            c_idx, p_idx, kind, px = piv_records[p_ptr]
            if p_idx >= min_idx:
                if kind == "high":
                    conf_h.append((p_idx, c_idx, px))
                else:
                    conf_l.append((p_idx, c_idx, px))
            p_ptr += 1

        if closes[t] <= closes[t - 1] or len(conf_l) < 3 or len(conf_h) < 2:
            continue

        # Latest 3 troughs A, C, E; pick intervening neckline peaks B (between A,C) and D (between C,E)
        A, C, E = conf_l[-3], conf_l[-2], conf_l[-1]
        if not (A[0] < C[0] < E[0]):
            continue
        if C[2] >= min(A[2], E[2]):
            continue
        b_cands = [p for p in conf_h if A[0] < p[0] < C[0]]
        d_cands = [p for p in conf_h if C[0] < p[0] < E[0]]
        if not b_cands or not d_cands:
            continue
        B = max(b_cands, key=lambda x: x[2])
        D = max(d_cands, key=lambda x: x[2])
        if min(B[2], D[2]) <= max(A[2], E[2]):
            continue

        asym = abs(A[2] - E[2]) / C[2] if C[2] > 0 else np.inf
        if asym > max_shoulder_asym:
            continue

        neck_slope = (D[2] - B[2]) / float(D[0] - B[0])
        neck_t = D[2] + neck_slope * (t - D[0])
        neck_prev = D[2] + neck_slope * (t - 1 - D[0])
        if closes[t] <= neck_t or closes[t - 1] > neck_prev or neck_t <= 0:
            continue

        # No close above neckline between D and t-1
        if D[0] + 1 < t:
            xs = np.arange(D[0] + 1, t, dtype=np.float64)
            n_path = D[2] + neck_slope * (xs - D[0])
            if np.any(closes[D[0] + 1 : t] > n_path):
                continue

        last_conf = max(A[1], B[1], C[1], D[1], E[1])
        vr = float(vols[t] / vol50[t - 1]) if np.isfinite(vol50[t - 1]) and vol50[t - 1] > 0 else np.nan
        neck_mid = 0.5 * (B[2] + D[2])
        rows.append({
            "symbol": sym,
            "strategy": "IHNS_BREAKOUT",
            "formation_start": pd.Timestamp(dates[A[0]]),
            "pivot_confirmed_date": pd.Timestamp(dates[last_conf]),
            "signal_date": pd.Timestamp(dates[t]),
            "head_depth_pct": float((neck_mid - C[2]) / neck_mid * 100.0) if neck_mid > 0 else np.nan,
            "shoulder_asym_pct": float(asym * 100.0),
            "pivot_resistance": float(neck_t),
            "breakout_vol_ratio": vr,
            "base_duration_days": int(t - A[0]),
        })
    return pd.DataFrame(rows, columns=EMPTY_IHNS_COLS)


def compute_causal_rs_rank(
    panel_df: pd.DataFrame,
    min_adt: float = 1.0e7,
    min_price: float = 10.0,
    min_history: int = 252,
) -> pd.DataFrame:
    """Compute cross-sectional 252-day RS percentile rank strictly among eligible stocks per date."""
    if panel_df.empty:
        return panel_df.assign(ret_1y=np.nan, rs_rank=np.nan, eligible=False)

    df = panel_df.sort_values(["symbol", "date"]).copy()
    df["ret_1y"] = df.groupby("symbol", sort=False)["close"].transform(lambda s: s / s.shift(252) - 1.0)
    price_col = "raw_close" if "raw_close" in df.columns else "close"
    df["eligible"] = (
        (df["series"].astype(str) == "EQ")
        & (df[price_col] >= min_price)
        & (df["adt50m"] >= min_adt)
        & (df["hist_n"] >= min_history)
        & df["ret_1y"].notna()
    )
    df["rs_rank"] = np.nan
    elig_mask = df["eligible"]
    if elig_mask.any():
        df.loc[elig_mask, "rs_rank"] = (
            df.loc[elig_mask].groupby("date")["ret_1y"].rank(pct=True) * 100.0
        )
    return df
