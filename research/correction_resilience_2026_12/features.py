"""Strictly causal Track 1 Correction Resilience & Recovery Strength features.

ZERO forward-return or outcome code belongs in this module.
All benchmark correction states, active episodes, observed lows, recovery progress,
and stock resilience metrics at decision date `t` depend strictly on bars <= `t`.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
TP_DIR = REPO_ROOT / "research" / "technical_patterns_2026_12"
for p in (str(REPO_ROOT / "src"), str(TP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from universe_and_outcomes import deduplicate_signals

MIN_PRICE = 20.0
MIN_HISTORY = 252
MIN_ADT_PRIMARY = 3.0e7
MIN_ADT_ROBUST = 1.0e8
CORR_ENTER_DD = -0.07
CORR_EXIT_DD = -0.02
CORR_WINDOW_CAP = 60
MIN_OBS_SESSIONS = 15
MIN_OBS_DN_DAYS = 7
RESIL_THRESHOLD = 0.60


def compute_causal_benchmark_correction_state(
    bench_close: pd.Series,
    enter_dd: float = CORR_ENTER_DD,
    exit_dd: float = CORR_EXIT_DD,
) -> pd.DataFrame:
    """Build strictly causal benchmark drawdown & correction-episode table indexed by session date.

    An episode starts at bar `t` only when `corr_active` flips False -> True (`bench_dd252 <= enter_dd`),
    and ends only when `bench_dd252 > exit_dd` (new near-high recovery). No future troughs or endpoints
    are used anywhere.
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
    bret = pd.Series(vals).pct_change().to_numpy(float)
    ema21 = pd.Series(vals).ewm(span=21, adjust=False, min_periods=21).mean().to_numpy(float)
    sma50 = pd.Series(vals).rolling(50, min_periods=50).mean().to_numpy(float)
    sma200 = pd.Series(vals).rolling(200, min_periods=200).mean().to_numpy(float)

    corr_active = np.zeros(n, dtype=bool)
    ep_id = np.zeros(n, dtype=np.int32)
    ep_start_idx = np.full(n, -1, dtype=np.int32)
    ep_len = np.zeros(n, dtype=np.int32)
    ep_peak_close = np.full(n, np.nan, dtype=float)
    ep_trough_so_far = np.full(n, np.nan, dtype=float)
    ep_recov_bounce_pct = np.full(n, np.nan, dtype=float)

    active = False
    cur_ep = 0
    cur_start = -1
    cur_peak = np.nan
    cur_trough = np.nan

    for i in range(n):
        if not active and np.isfinite(dd252[i]) and dd252[i] <= enter_dd:
            active = True
            cur_ep += 1
            cur_start = i
            cur_peak = peak252[i]
            cur_trough = vals[i]
        elif active:
            cur_trough = min(cur_trough, vals[i])

        if active:
            corr_active[i] = True
            ep_id[i] = cur_ep
            ep_start_idx[i] = cur_start
            ep_len[i] = i - cur_start + 1
            ep_peak_close[i] = cur_peak
            ep_trough_so_far[i] = cur_trough
            ep_recov_bounce_pct[i] = (vals[i] / cur_trough - 1.0) if cur_trough > 0 else np.nan
            if np.isfinite(dd252[i]) and dd252[i] > exit_dd:
                active = False

    return pd.DataFrame({
        "date": dates,
        "bench_close": vals,
        "bench_ret": bret,
        "bench_peak252": peak252,
        "bench_dd252": dd252,
        "bench_ema21": ema21,
        "bench_sma50": sma50,
        "bench_sma200": sma200,
        "regime_on": (vals >= sma200) & np.isfinite(sma200),
        "corr_active": corr_active,
        "ep_id": ep_id,
        "ep_start_idx": ep_start_idx,
        "ep_len": ep_len,
        "ep_peak_close": ep_peak_close,
        "ep_trough_so_far": ep_trough_so_far,
        "ep_recov_bounce_pct": ep_recov_bounce_pct,
        "bench_turn_ema21": corr_active & np.isfinite(ema21) & (vals >= ema21),
    })


def compute_symbol_correction_features(
    df: pd.DataFrame,
    bench_state: pd.DataFrame,
    window_cap: int = CORR_WINDOW_CAP,
) -> pd.DataFrame:
    """Compute strictly causal correction-resilience & recovery features for one symbol.

    Handles missing sessions without silent forward-filling: returns require exact adjacent
    benchmark session alignment. O(n) prefix sums preserve bit-for-bit parity with loop sums.
    """
    if df.empty or bench_state.empty:
        return pd.DataFrame()

    g = df.sort_values("date").reset_index(drop=True)
    dts = pd.to_datetime(g["date"])
    if dts.duplicated().any():
        keep_mask = ~dts.duplicated(keep="last")
        g = g.loc[keep_mask].reset_index(drop=True)
        dts = dts.loc[keep_mask].reset_index(drop=True)

    b_index = bench_state.attrs.get("_b_dt_index")
    if b_index is None:
        b_index = pd.DatetimeIndex(pd.to_datetime(bench_state["date"]))
        bench_state.attrs["_b_dt_index"] = b_index

    b_pos = b_index.get_indexer(dts)
    in_b = b_pos >= 0
    if not in_b.any():
        return pd.DataFrame()

    merged = g.loc[in_b].reset_index(drop=True)
    b_pos = b_pos[in_b].astype(np.int32)
    for col in ("bench_close", "bench_ret", "bench_peak252", "bench_dd252", "bench_ema21", "bench_sma50", "bench_sma200", "regime_on", "corr_active", "ep_id", "ep_start_idx", "ep_len", "ep_peak_close", "ep_trough_so_far", "ep_recov_bounce_pct", "bench_turn_ema21"):
        merged[col] = bench_state[col].to_numpy()[b_pos]
    merged["date"] = pd.to_datetime(merged["date"])
    if "series" not in merged.columns:
        merged["series"] = "EQ"
    else:
        merged["series"] = merged["series"].astype(str)

    n = len(merged)
    close = merged["close"].to_numpy(dtype=float)
    raw_close = merged["raw_close"].to_numpy(dtype=float) if "raw_close" in merged.columns else close.copy()
    turn = merged["turnover"].to_numpy(dtype=float) if "turnover" in merged.columns else raw_close * merged["volume"].to_numpy(dtype=float)
    sym_b_idx = b_pos

    s_ret = np.full(n, np.nan, dtype=float)
    if n >= 2:
        adj_ok = (sym_b_idx[1:] - sym_b_idx[:-1]) == 1
        c_ok = (close[1:] > 0) & (close[:-1] > 0) & np.isfinite(close[1:]) & np.isfinite(close[:-1])
        valid_r = adj_ok & c_ok
        s_ret[1:] = np.where(valid_r, close[1:] / close[:-1] - 1.0, np.nan)

    # Trailing unverified corporate-action quarantine (252 symbol bars)
    if "price_adjustment_factor" in merged.columns:
        af = merged["price_adjustment_factor"].astype(float)
    else:
        af = pd.Series(np.where(raw_close > 0, close / raw_close, np.nan), index=merged.index)
    prev_af = af.shift(1)
    is_trans = prev_af.notna() & af.notna() & (prev_af > 0) & ((af / prev_af - 1.0).abs() > 1e-6)
    sav = merged["share_action_verified"].eq(True) if "share_action_verified" in merged.columns else pd.Series(True, index=merged.index)
    unver_ev = (is_trans & (~sav)).astype(np.int32)
    has_unver_252 = unver_ev.rolling(252, min_periods=1).sum().to_numpy() > 0

    # Standard causal price/liquidity/risk covariates
    s_close = pd.Series(close, index=merged.index)
    s_turn_pos = pd.Series(np.where(turn > 0, turn, np.nan), index=merged.index)
    adt50m = s_turn_pos.rolling(50, min_periods=50).median().to_numpy()
    sma50 = s_close.rolling(50, min_periods=50).mean().to_numpy()
    sma200 = s_close.rolling(200, min_periods=200).mean().to_numpy()
    ret_21 = s_close.div(s_close.shift(21)).sub(1.0).to_numpy()
    ret_63 = s_close.div(s_close.shift(63)).sub(1.0).to_numpy()
    ret_252 = s_close.div(s_close.shift(252)).sub(1.0).to_numpy()

    s_ret_ser = pd.Series(s_ret, index=merged.index)
    b_ret_ser = pd.Series(merged["bench_ret"].to_numpy(dtype=float), index=merged.index)
    vol_63 = (s_ret_ser.rolling(63, min_periods=40).std() * np.sqrt(252.0)).to_numpy()
    cov_252 = s_ret_ser.rolling(252, min_periods=126).cov(b_ret_ser)
    var_252 = b_ret_ser.rolling(252, min_periods=126).var()
    beta_252 = (cov_252 / var_252.replace(0.0, np.nan)).to_numpy()

    # Causal correction-resilience & observable recovery via O(n) prefix sums
    corr_active = merged["corr_active"].to_numpy(bool)
    ep_id = merged["ep_id"].to_numpy(np.int32)
    ep_start_bidx = merged["ep_start_idx"].to_numpy(np.int32)
    b_ret = b_ret_ser.to_numpy(float)

    obs_corr_n = np.zeros(n, dtype=np.int32)
    obs_dn_n = np.zeros(n, dtype=np.int32)
    resil_all = np.full(n, np.nan, dtype=float)
    resil_dn = np.full(n, np.nan, dtype=float)
    cum_excess_corr = np.full(n, np.nan, dtype=float)
    cum_excess_dn = np.full(n, np.nan, dtype=float)
    obs_dd_from_ep_pre = np.full(n, np.nan, dtype=float)
    obs_recov_from_low = np.full(n, np.nan, dtype=float)
    bars_since_obs_low = np.full(n, np.nan, dtype=float)
    recovered_to_pre_high = np.zeros(n, dtype=bool)
    not_recovered_flag = np.zeros(n, dtype=bool)

    valid_ret = np.isfinite(s_ret) & np.isfinite(b_ret) & (s_ret > -1.0) & (b_ret > -1.0)
    outperf = valid_ret & (s_ret > b_ret)
    is_dn_day = valid_ret & (b_ret < 0.0)
    outperf_dn = is_dn_day & (s_ret > b_ret)

    pref_obs = np.concatenate(([0], np.cumsum(valid_ret.astype(np.int32))))
    pref_out = np.concatenate(([0], np.cumsum(outperf.astype(np.int32))))
    pref_dn = np.concatenate(([0], np.cumsum(is_dn_day.astype(np.int32))))
    pref_odn = np.concatenate(([0], np.cumsum(outperf_dn.astype(np.int32))))
    sr_safe = np.where(valid_ret, np.log1p(np.where(valid_ret, s_ret, 0.0)), 0.0)
    br_safe = np.where(valid_ret, np.log1p(np.where(valid_ret, b_ret, 0.0)), 0.0)
    pref_s_log = np.concatenate(([0.0], np.cumsum(sr_safe)))
    pref_b_log = np.concatenate(([0.0], np.cumsum(br_safe)))
    pref_sd_log = np.concatenate(([0.0], np.cumsum(np.where(is_dn_day, sr_safe, 0.0))))
    pref_bd_log = np.concatenate(([0.0], np.cumsum(np.where(is_dn_day, br_safe, 0.0))))

    cur_ep = 0
    ep_row_start = 0
    lo_r = 0
    ep_pre_high = np.nan
    cur_low_val = np.inf
    cur_low_pos = 0

    for i in range(n):
        if not corr_active[i]:
            cur_ep = 0
            continue
        if ep_id[i] != cur_ep:
            cur_ep = int(ep_id[i])
            ep_row_start = i
            lo_r = i
            ep_pre_high = float(np.nanmax(close[max(0, i - 252) : i])) if i > 0 else np.nan
            cur_low_val = float(close[i]) if np.isfinite(close[i]) else np.inf
            cur_low_pos = i
        elif np.isfinite(close[i]) and close[i] < cur_low_val:
            cur_low_val = float(close[i])
            cur_low_pos = i

        w_min_bidx = max(int(ep_start_bidx[i]), int(sym_b_idx[i]) - window_cap + 1)
        while lo_r < i and sym_b_idx[lo_r] < w_min_bidx:
            lo_r += 1

        n_obs = int(pref_obs[i + 1] - pref_obs[lo_r])
        obs_corr_n[i] = n_obs
        if n_obs > 0:
            resil_all[i] = float((pref_out[i + 1] - pref_out[lo_r]) / n_obs)
            cum_excess_corr[i] = float(np.expm1(pref_s_log[i + 1] - pref_s_log[lo_r]) - np.expm1(pref_b_log[i + 1] - pref_b_log[lo_r]))

        n_dn = int(pref_dn[i + 1] - pref_dn[lo_r])
        obs_dn_n[i] = n_dn
        if n_dn > 0:
            resil_dn[i] = float((pref_odn[i + 1] - pref_odn[lo_r]) / n_dn)
            cum_excess_dn[i] = float(np.expm1(pref_sd_log[i + 1] - pref_sd_log[lo_r]) - np.expm1(pref_bd_log[i + 1] - pref_bd_log[lo_r]))

        bars_since_obs_low[i] = float(i - cur_low_pos)
        obs_recov_from_low[i] = (close[i] / cur_low_val - 1.0) if (np.isfinite(cur_low_val) and cur_low_val > 0 and cur_low_val < np.inf) else np.nan
        if np.isfinite(ep_pre_high) and ep_pre_high > 0:
            obs_dd_from_ep_pre[i] = close[i] / ep_pre_high - 1.0
            recovered_to_pre_high[i] = close[i] >= ep_pre_high
            not_recovered_flag[i] = not recovered_to_pre_high[i]
        else:
            not_recovered_flag[i] = True

    hist_n = np.arange(1, n + 1, dtype=np.int32)
    base_elig = (
        (merged["series"] == "EQ")
        & (hist_n >= MIN_HISTORY)
        & (raw_close >= MIN_PRICE)
        & np.isfinite(adt50m)
        & (~has_unver_252)
    )

    merged["hist_n"] = hist_n
    merged["adt50m"] = adt50m
    merged["sma50"] = sma50
    merged["sma200"] = sma200
    merged["ret_21"] = ret_21
    merged["ret_63"] = ret_63
    merged["ret_252"] = ret_252
    merged["vol_63"] = vol_63
    merged["beta_252"] = beta_252
    merged["stock_ret"] = s_ret
    merged["has_unverified_factor_252d"] = has_unver_252
    merged["obs_corr_n"] = obs_corr_n
    merged["obs_dn_n"] = obs_dn_n
    merged["resil_all"] = resil_all
    merged["resil_dn"] = resil_dn
    merged["cum_excess_corr"] = cum_excess_corr
    merged["cum_excess_dn"] = cum_excess_dn
    merged["obs_dd_from_ep_pre"] = obs_dd_from_ep_pre
    merged["obs_recov_from_low"] = obs_recov_from_low
    merged["bars_since_obs_low"] = bars_since_obs_low
    merged["recovered_to_pre_high"] = recovered_to_pre_high
    merged["not_recovered_flag"] = not_recovered_flag
    merged["base_elig"] = base_elig

    # Candidate Track 1 boolean arms (frozen pre-registered rules)
    corr_ready = base_elig & corr_active & (obs_corr_n >= MIN_OBS_SESSIONS) & (obs_dn_n >= MIN_OBS_DN_DAYS)
    trend_ok = np.isfinite(sma200) & (close > sma200)

    merged["sig_r01_resil_all"] = (
        corr_ready & trend_ok & (resil_all >= RESIL_THRESHOLD) & (cum_excess_corr > 0.0)
    )
    merged["sig_r02_resil_dn"] = (
        corr_ready & trend_ok & (resil_dn >= RESIL_THRESHOLD) & (cum_excess_dn > 0.0)
    )
    merged["sig_r03_recov"] = (
        corr_ready
        & merged["bench_turn_ema21"].to_numpy(bool)
        & (bars_since_obs_low >= 5.0)
        & (obs_recov_from_low >= 0.08)
        & (cum_excess_corr > 0.0)
        & np.isfinite(sma50)
        & (close >= sma50)
    )
    return merged


def extract_dedup_track1_signals(
    panel_feat: pd.DataFrame,
    bench_dates: pd.Series,
    min_adt: float = MIN_ADT_PRIMARY,
    cooldown_bars: int = 40,
) -> pd.DataFrame:
    """Filter-first Track 1 extraction with exact benchmark exchange-session indexing."""
    if panel_feat.empty:
        return pd.DataFrame()
    b_sorted = np.sort(pd.to_datetime(bench_dates).unique())
    dt_to_bidx = {pd.Timestamp(d): i for i, d in enumerate(b_sorted)}

    sub = panel_feat[(panel_feat["adt50m"] >= min_adt) & panel_feat["base_elig"]].copy()
    if sub.empty:
        return pd.DataFrame()
    sub["date"] = pd.to_datetime(sub["date"])
    sub["sess_idx"] = sub["date"].map(dt_to_bidx).astype(np.int32)

    arms = (
        ("R01_CORR_RESIL_ALL", "sig_r01_resil_all"),
        ("R02_CORR_RESIL_DOWN", "sig_r02_resil_dn"),
        ("R03_CAUSAL_RECOV_TURN", "sig_r03_recov"),
    )
    keep_cols = [
        "symbol", "date", "sess_idx", "close", "raw_close", "adt50m",
        "ret_21", "ret_63", "ret_252", "vol_63", "beta_252",
        "ep_id", "obs_corr_n", "obs_dn_n", "resil_all", "resil_dn",
        "cum_excess_corr", "cum_excess_dn", "obs_recov_from_low",
        "bars_since_obs_low", "recovered_to_pre_high", "not_recovered_flag", "regime_on",
    ]
    parts: List[pd.DataFrame] = []
    for arm_name, col in arms:
        part = sub.loc[sub[col], keep_cols].copy()
        if part.empty:
            continue
        part["strategy"] = arm_name
        part["signal_date"] = part["date"]
        parts.append(deduplicate_signals(part, cooldown_bars=cooldown_bars, session_col="sess_idx"))
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True).sort_values(["strategy", "signal_date", "symbol"]).reset_index(drop=True)
