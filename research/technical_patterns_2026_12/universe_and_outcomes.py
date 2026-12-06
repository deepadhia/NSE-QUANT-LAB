"""Causal eligibility filtering, episode deduplication, unified outcome engine, and cluster statistics."""
from __future__ import annotations

from typing import Dict, Optional, Sequence, Tuple
import numpy as np
import pandas as pd

DEFAULT_HORIZONS: Tuple[int, ...] = (21, 63, 126, 252, 504, 756)


def filter_eligible_bars(
    df: pd.DataFrame,
    min_adt: float = 1.0e7,
    min_price: float = 10.0,
    min_history: int = 252,
) -> pd.Series:
    """Boolean mask per row for single-symbol point-in-time eligibility using nominal price & 50d median turnover."""
    if df.empty:
        return pd.Series(dtype=bool)
    if "symbol" in df.columns and df["symbol"].nunique(dropna=False) > 1:
        raise ValueError("filter_eligible_bars expects single-symbol input; multi-symbol panels must group by symbol")
    src = df.sort_values("date").reset_index(drop=True)
    raw_px = src["raw_close"] if "raw_close" in src.columns else src["close"]
    turn = (src["turnover"] if "turnover" in src.columns else src["close"] * src["volume"]).astype(float)
    turn_pos = turn.where(turn > 0, np.nan)
    adt50m = src["adt50m"] if "adt50m" in src.columns else turn_pos.rolling(50, min_periods=50).median()
    hist_n = src["hist_n"] if "hist_n" in src.columns else pd.Series(np.arange(1, len(src) + 1), index=src.index)
    series_ok = (src["series"].astype(str) == "EQ") if "series" in src.columns else pd.Series(True, index=src.index)
    return (
        series_ok
        & (raw_px >= min_price)
        & (adt50m >= min_adt)
        & (hist_n >= min_history)
    ).fillna(False)


def deduplicate_signals(
    signals: pd.DataFrame,
    date_index: Optional[pd.Series] = None,
    cooldown_bars: int = 63,
    session_col: Optional[str] = None,
) -> pd.DataFrame:
    """Collapse overlapping triggers within `cooldown_bars` trading sessions per (symbol, strategy).

    Uses exact integer `session_col` if present (preferred across multi-symbol panels), else looks up
    position in `date_index`. Only falls back to calendar heuristic if neither is supplied.
    """
    if signals.empty:
        return signals.copy()

    sig = signals.copy()
    sig["signal_date"] = pd.to_datetime(sig["signal_date"])
    sig = sig.sort_values(["symbol", "strategy", "signal_date"]).reset_index(drop=True)

    all_dts = np.sort(pd.to_datetime(date_index).unique()) if date_index is not None else None
    use_session_col = session_col is not None and session_col in sig.columns

    keep = []
    last_bar: dict = {}
    for idx, row in sig.iterrows():
        key = (str(row["symbol"]), str(row.get("strategy", "DEFAULT")))
        dt = row["signal_date"]
        if use_session_col:
            pos = int(row[session_col])
            eff_cd = cooldown_bars
        elif all_dts is not None:
            pos = int(np.searchsorted(all_dts, np.datetime64(dt)))
            eff_cd = cooldown_bars
        else:
            pos = int(dt.value // (86400 * 10**9))
            eff_cd = int(cooldown_bars * 1.45)

        if key not in last_bar or (pos - last_bar[key]) >= eff_cd:
            keep.append(idx)
            last_bar[key] = pos

    return sig.loc[keep].reset_index(drop=True)


def compute_vectorized_outcomes_for_symbol(
    df_sym: pd.DataFrame,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    slippage_pct: float = 0.002,
    panel_end_date: Optional[pd.Timestamp] = None,
    ended_grace_days: int = 25,
    max_exec_gap_days: int = 10,
) -> Dict[str, np.ndarray]:
    """Single canonical vectorized forward outcome & execution-validity calculator per symbol.

    STRICTLY CAUSAL: Uses raw closes and TRAILING 5-session median (`center=False`), never centered smoothing.
    Enforces executable next-bar checks (`open[i+1] > 0`, series == 'EQ' if present, date gap <= max_exec_gap_days).
    """
    src = df_sym.sort_values("date").reset_index(drop=True)
    n = len(src)
    dates = pd.to_datetime(src["date"]).to_numpy()
    dates_d = dates.astype("datetime64[D]").astype(np.int64)
    opens = src["open"].to_numpy(dtype=np.float64)
    highs = src["high"].to_numpy(dtype=np.float64)
    lows = src["low"].to_numpy(dtype=np.float64)
    closes = src["close"].to_numpy(dtype=np.float64)
    series_arr = src["series"].astype(str).to_numpy() if "series" in src.columns else np.full(n, "EQ", dtype=object)

    # Strictly causal trailing 5-session median (zero look-ahead past horizon j+H)
    trail5_close = pd.Series(closes).rolling(5, center=False, min_periods=1).median().to_numpy()

    sym_last_dt = pd.Timestamp(dates[-1]) if n else pd.Timestamp("1970-01-01")
    p_end = pd.Timestamp(panel_end_date) if panel_end_date is not None else sym_last_dt
    ended_early = bool(n > 0 and (p_end - sym_last_dt).days > ended_grace_days)

    exec_ok = np.zeros(n, dtype=bool)
    fill_arr = np.full(n, np.nan, dtype=np.float64)
    if n >= 2:
        gap_ok = (dates_d[1:] - dates_d[:-1]) <= max_exec_gap_days
        open_ok = np.isfinite(opens[1:]) & (opens[1:] > 0)
        ser_ok = (series_arr[1:] == "EQ")
        valid_next = gap_ok & open_ok & ser_ok
        exec_ok[:-1] = valid_next
        fill_arr[:-1] = np.where(valid_next, opens[1:] * (1.0 + slippage_pct), np.nan)

    out: Dict[str, np.ndarray] = {
        "exec_ok": exec_ok,
        "entry_fill": fill_arr,
        "ended_early": np.full(n, ended_early, dtype=bool),
        "trail5_close": trail5_close,
    }

    suf_max_trail5 = np.maximum.accumulate(trail5_close[::-1])[::-1] if n else np.array([])
    suf_max_raw = np.maximum.accumulate(closes[::-1])[::-1] if n else np.array([])
    suf_min_low = np.minimum.accumulate(lows[::-1])[::-1] if n else np.array([])

    for H in horizons:
        tag = f"{H}d"
        ret_h = np.full(n, np.nan, dtype=np.float32)
        ret_wo = np.full(n, np.nan, dtype=np.float32)
        max_trail5_h = np.full(n, np.nan, dtype=np.float32)
        max_raw_h = np.full(n, np.nan, dtype=np.float32)
        mae_h = np.full(n, np.nan, dtype=np.float32)
        cens_h = np.ones(n, dtype=bool)
        ended_h = np.zeros(n, dtype=bool)

        fwd_trail5 = pd.Series(trail5_close[::-1]).rolling(H + 1, min_periods=1).max().to_numpy()[::-1] if n else np.array([])
        fwd_raw = pd.Series(closes[::-1]).rolling(H + 1, min_periods=1).max().to_numpy()[::-1] if n else np.array([])
        fwd_low = pd.Series(lows[::-1]).rolling(H + 1, min_periods=1).min().to_numpy()[::-1] if n else np.array([])

        max_valid_i = n - 2 - H
        if max_valid_i >= 0:
            idx_v = np.arange(0, max_valid_i + 1)
            ok = exec_ok[idx_v]
            idx_ok = idx_v[ok]
            if len(idx_ok):
                f = fill_arr[idx_ok]
                ret_h[idx_ok] = closes[idx_ok + 1 + H] / f - 1.0
                ret_wo[idx_ok] = ret_h[idx_ok]
                max_trail5_h[idx_ok] = fwd_trail5[idx_ok + 1] / f
                max_raw_h[idx_ok] = fwd_raw[idx_ok + 1] / f
                mae_h[idx_ok] = fwd_low[idx_ok + 1] / f - 1.0
                cens_h[idx_ok] = False

        if ended_early:
            s_m = max(0, max_valid_i + 1)
            if s_m <= n - 2:
                idx_e = np.arange(s_m, n - 1)
                ok = exec_ok[idx_e]
                idx_ok = idx_e[ok]
                if len(idx_ok):
                    f = fill_arr[idx_ok]
                    ret_h[idx_ok] = closes[-1] / f - 1.0
                    ret_wo[idx_ok] = -1.0
                    max_trail5_h[idx_ok] = suf_max_trail5[idx_ok + 1] / f
                    max_raw_h[idx_ok] = suf_max_raw[idx_ok + 1] / f
                    mae_h[idx_ok] = suf_min_low[idx_ok + 1] / f - 1.0
                    cens_h[idx_ok] = False
                    ended_h[idx_ok] = True

        out[f"ret_{tag}"] = ret_h
        out[f"ret_wo_{tag}"] = ret_wo
        out[f"max_trail5_{tag}"] = max_trail5_h
        out[f"max_raw_{tag}"] = max_raw_h
        out[f"mae_{tag}"] = mae_h
        out[f"cens_{tag}"] = cens_h
        out[f"ended_{tag}"] = ended_h

        if H == 756:
            t3_trail5 = np.full(n, np.nan, dtype=np.float32)
            t3_raw = np.full(n, np.nan, dtype=np.float32)
            for ii in np.flatnonzero((~cens_h) & (max_trail5_h >= 3.0)):
                j0 = ii + 1
                j1 = min(n, j0 + H + 1)
                rel = np.flatnonzero(trail5_close[j0:j1] / fill_arr[ii] >= 3.0)
                if len(rel):
                    t3_trail5[ii] = float(rel[0])
            for ii in np.flatnonzero((~cens_h) & (max_raw_h >= 3.0)):
                j0 = ii + 1
                j1 = min(n, j0 + H + 1)
                rel = np.flatnonzero(closes[j0:j1] / fill_arr[ii] >= 3.0)
                if len(rel):
                    t3_raw[ii] = float(rel[0])
            out["time_to_3x_trail5_756d"] = t3_trail5
            out["time_to_3x_raw_756d"] = t3_raw

    return out


def compute_false_breakout_metrics(
    closes: np.ndarray,
    idx: int,
    res: float,
    fill: float,
    n: int,
) -> Dict[str, Any]:
    """Separate resistance retest from -5% / -10% breakout failures, returning NaN when window incomplete."""
    out: Dict[str, Any] = {
        "retest_10d": np.nan,
        "retest_20d": np.nan,
        "fail_5pct_20d": np.nan,
        "fail_10pct_20d": np.nan,
        "fail_10pct_no_rec_63d": np.nan,
    }
    if not (np.isfinite(res) and res > 0 and np.isfinite(fill) and fill > 0):
        return out
    j = idx + 1
    if j + 10 <= n:
        out["retest_10d"] = bool(np.any(closes[j : j + 10] < res))
    if j + 20 <= n:
        w20 = closes[j : j + 20]
        out["retest_20d"] = bool(np.any(w20 < res))
        out["fail_5pct_20d"] = bool(np.any((w20 < 0.95 * res) | (w20 < 0.95 * fill)))
        f10 = bool(np.any((w20 < 0.90 * res) | (w20 < 0.90 * fill)))
        out["fail_10pct_20d"] = f10
        if j + 63 <= n:
            out["fail_10pct_no_rec_63d"] = bool(f10 and (closes[j + 62] < res))
    return out


def compute_forward_outcomes(
    df_sym: pd.DataFrame,
    signals_sym: pd.DataFrame,
    horizons: Sequence[int] = DEFAULT_HORIZONS,
    cooldown_bars: int = 63,
    slippage_pct: float = 0.002,
    panel_end_date: Optional[pd.Timestamp] = None,
    ended_grace_days: int = 25,
) -> pd.DataFrame:
    """Signal-level wrapper directly backed by `compute_vectorized_outcomes_for_symbol` (zero duplicated math)."""
    if df_sym.empty or signals_sym.empty:
        return pd.DataFrame()

    src = df_sym.sort_values("date").reset_index(drop=True)
    dates = pd.to_datetime(src["date"]).to_numpy()
    closes = src["close"].to_numpy(dtype=np.float64)
    n = len(dates)

    sig = deduplicate_signals(signals_sym, date_index=src["date"], cooldown_bars=cooldown_bars)
    if sig.empty:
        return pd.DataFrame()

    vec = compute_vectorized_outcomes_for_symbol(
        src,
        horizons=horizons,
        slippage_pct=slippage_pct,
        panel_end_date=panel_end_date,
        ended_grace_days=ended_grace_days,
    )

    out_rows = []
    for _, srow in sig.iterrows():
        sdt = np.datetime64(pd.Timestamp(srow["signal_date"]))
        i_sig = int(np.searchsorted(dates, sdt))
        if i_sig >= n or dates[i_sig] != sdt:
            continue
        if not vec["exec_ok"][i_sig]:
            continue

        j_exec = i_sig + 1
        fill = float(vec["entry_fill"][i_sig])
        rec = dict(srow)
        rec["exec_date"] = pd.Timestamp(dates[j_exec])
        rec["entry_fill"] = fill

        fb = compute_false_breakout_metrics(
            closes, i_sig, float(rec.get("pivot_resistance", np.nan)), fill, n
        )
        rec.update(fb)

        for H in horizons:
            tag = f"{H}d"
            rec[f"censored_{tag}"] = bool(vec[f"cens_{tag}"][i_sig])
            rec[f"ended_mid_{tag}"] = bool(vec[f"ended_{tag}"][i_sig])
            rec[f"ret_{tag}"] = float(vec[f"ret_{tag}"][i_sig]) if np.isfinite(vec[f"ret_{tag}"][i_sig]) else np.nan
            rec[f"ret_{tag}_write_off"] = float(vec[f"ret_wo_{tag}"][i_sig]) if np.isfinite(vec[f"ret_wo_{tag}"][i_sig]) else np.nan
            rec[f"max_mult_trail5_{tag}"] = float(vec[f"max_trail5_{tag}"][i_sig]) if np.isfinite(vec[f"max_trail5_{tag}"][i_sig]) else np.nan
            rec[f"max_mult_raw_{tag}"] = float(vec[f"max_raw_{tag}"][i_sig]) if np.isfinite(vec[f"max_raw_{tag}"][i_sig]) else np.nan
            rec[f"mae_{tag}"] = float(vec[f"mae_{tag}"][i_sig]) if np.isfinite(vec[f"mae_{tag}"][i_sig]) else np.nan
            if not vec[f"cens_{tag}"][i_sig]:
                m_t = vec[f"max_trail5_{tag}"][i_sig]
                m_r = vec[f"max_raw_{tag}"][i_sig]
                rec[f"hit_2x_{tag}"] = bool(m_t >= 2.0)
                rec[f"hit_3x_{tag}"] = bool(m_t >= 3.0)
                rec[f"hit_5x_{tag}"] = bool(m_t >= 5.0)
                rec[f"hit_2x_raw_{tag}"] = bool(m_r >= 2.0)
                rec[f"hit_3x_raw_{tag}"] = bool(m_r >= 3.0)
                rec[f"hit_5x_raw_{tag}"] = bool(m_r >= 5.0)
            else:
                for col in (f"hit_2x_{tag}", f"hit_3x_{tag}", f"hit_5x_{tag}", f"hit_2x_raw_{tag}", f"hit_3x_raw_{tag}", f"hit_5x_raw_{tag}"):
                    rec[col] = np.nan
        out_rows.append(rec)

    return pd.DataFrame(out_rows)


def cluster_bootstrap_ci(
    values: np.ndarray,
    clusters: np.ndarray,
    n_boot: int = 500,
    seed: int = 42,
) -> Tuple[float, float, float]:
    """Fast vectorized cluster bootstrap 95% CI and two-sided p-value around 0.0."""
    valid = np.isfinite(values)
    vals = values[valid]
    cl = clusters[valid]
    if len(vals) < 5:
        return (np.nan, np.nan, np.nan)
    uniq, inv = np.unique(cl, return_inverse=True)
    n_cl = len(uniq)
    if n_cl < 3:
        return (np.nan, np.nan, np.nan)
    cl_sums = np.bincount(inv, weights=vals, minlength=n_cl)
    cl_cnts = np.bincount(inv, minlength=n_cl).astype(np.float64)

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n_cl, size=(n_boot, n_cl))
    boot_means = cl_sums[idx].sum(axis=1) / np.maximum(cl_cnts[idx].sum(axis=1), 1.0)
    lo, hi = np.percentile(boot_means, [2.5, 97.5])
    # Two-sided bootstrap p-value relative to zero
    p_le = float(np.mean(boot_means <= 0.0))
    p_ge = float(np.mean(boot_means >= 0.0))
    pval = min(1.0, 2.0 * min(p_le, p_ge))
    return (float(lo), float(hi), pval)


def benjamini_hochberg(pvals: Sequence[float]) -> np.ndarray:
    """Benjamini-Hochberg FDR q-values, ignoring NaNs."""
    arr = np.asarray(pvals, dtype=np.float64)
    q = np.full_like(arr, np.nan)
    valid = np.flatnonzero(np.isfinite(arr))
    m = len(valid)
    if m == 0:
        return q
    pv = arr[valid]
    order = np.argsort(pv)
    ranked = pv[order]
    adj = np.minimum(1.0, ranked * m / np.arange(1, m + 1))
    adj = np.minimum.accumulate(adj[::-1])[::-1]
    out_v = np.empty_like(pv)
    out_v[order] = adj
    q[valid] = out_v
    return q
