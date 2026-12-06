"""Non-mutating fixed-pre-episode-peak benchmark correction sensitivity helper (§7 Addendum)."""
from __future__ import annotations

import numpy as np
import pandas as pd


def compute_fixed_peak_benchmark_state(
    bench_close: pd.Series,
    enter_dd: float = -0.07,
    exit_dd: float = -0.02,
) -> pd.DataFrame:
    """Variant of causal correction state where exit `-2%` references the fixed episode-entry peak (`cur_peak`)
    rather than the rolling moving `bench_peak252`. Strictly causal; preserves `features.py` untouched.
    """
    if bench_close is None or bench_close.empty:
        return pd.DataFrame()
    s = bench_close.dropna().astype(float).sort_index()
    s = s[~s.index.duplicated(keep="last")]
    dates = pd.to_datetime(s.index)
    vals = s.to_numpy(float)
    n = len(vals)

    peak252 = pd.Series(vals).rolling(252, min_periods=1).max().to_numpy(float)
    dd252 = vals / peak252 - 1.0
    ema21 = pd.Series(vals).ewm(span=21, adjust=False, min_periods=21).mean().to_numpy(float)

    corr_active = np.zeros(n, dtype=bool)
    ep_id = np.zeros(n, dtype=np.int32)
    ep_peak_close = np.full(n, np.nan, dtype=float)
    ep_dd_fixed = np.full(n, np.nan, dtype=float)

    active = False
    cur_ep = 0
    cur_peak = np.nan

    for i in range(n):
        if not active and np.isfinite(dd252[i]) and dd252[i] <= enter_dd:
            active = True
            cur_ep += 1
            cur_peak = peak252[i]
        if active:
            corr_active[i] = True
            ep_id[i] = cur_ep
            ep_peak_close[i] = cur_peak
            dd_fix = vals[i] / cur_peak - 1.0 if cur_peak > 0 else np.nan
            ep_dd_fixed[i] = dd_fix
            if np.isfinite(dd_fix) and dd_fix > exit_dd:
                active = False

    return pd.DataFrame({
        "date": dates,
        "bench_close": vals,
        "bench_peak252": peak252,
        "corr_active_fixed": corr_active,
        "ep_id_fixed": ep_id,
        "ep_peak_close_fixed": ep_peak_close,
        "ep_dd_fixed": ep_dd_fixed,
        "bench_turn_ema21_fixed": corr_active & np.isfinite(ema21) & (vals >= ema21),
    })
