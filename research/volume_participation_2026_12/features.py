"""Causal Track 2 features & deduplicated signal extractors (HV1 / HT1 / RVOL / V03 / V04 / BRK250).

Strictly uses only [0..t] per-symbol history + aligned ^CRSLDX close, trailing 252-bar unverified
corporate-action quarantine via `research/eval_v2/eligibility.py`, and exact exchange-session deduplication.
Never back-dates V04 persistence confirmation to the trigger date.
"""
from __future__ import annotations

from typing import Dict, Optional, Sequence
import numpy as np
import pandas as pd

from research.eval_v2.eligibility import (
    compute_unverified_factor_flags,
    deduplicate_signals_v2,
)

MIN_PRICE = 20.0
MIN_HIST = 251
MIN_ADT_PRIMARY = 3.0e7
MIN_ADT_ROBUST = 1.0e8
COOLDOWN_SESSIONS = 40

ARM_ORDER = (
    "V00_RVOL2",
    "V01_HV1",
    "V02_HT1",
    "V03_HV1_POS_DCR40",
    "V04_PERSIST_10D",
    "BRK_250",
)

ARM_RAW_COL: Dict[str, str] = {
    "V00_RVOL2": "sig_v00_rvol2",
    "V01_HV1": "sig_v01_hv1",
    "V02_HT1": "sig_v02_ht1",
    "V03_HV1_POS_DCR40": "sig_v03_hv1_dcr40",
    "V04_PERSIST_10D": "sig_v04_persist_10d",
    "BRK_250": "sig_brk250",
}


def compute_benchmark_regime_table(bench_close: pd.Series) -> pd.DataFrame:
    """Build exact exchange-session index & causal ^CRSLDX SMA200 regime series."""
    b = bench_close.dropna().sort_index().astype(float)
    df = pd.DataFrame({"date": pd.to_datetime(b.index), "bench_close": b.to_numpy()})
    df["sess_idx"] = np.arange(len(df), dtype=np.int64)
    df["bench_ret_1d"] = df["bench_close"] / df["bench_close"].shift(1) - 1.0
    df["bench_sma200"] = df["bench_close"].rolling(200, min_periods=200).mean()
    df["bench_regime"] = np.where(
        df["bench_sma200"].notna() & (df["bench_close"] >= df["bench_sma200"]),
        "BULL",
        np.where(df["bench_sma200"].notna(), "BEAR_OR_CORR", "WARMUP"),
    )
    return df


def compute_symbol_volume_features(
    df_sym: pd.DataFrame,
    bench_tbl: pd.DataFrame,
) -> pd.DataFrame:
    """Compute strictly causal HV1/HT1/V03/V04/RVOL features for a single symbol."""
    if df_sym.empty:
        return df_sym.copy()
    if "symbol" in df_sym.columns and df_sym["symbol"].nunique(dropna=False) > 1:
        raise ValueError("compute_symbol_volume_features requires a single-symbol DataFrame")

    g = df_sym.sort_values("date").reset_index(drop=True).copy()
    g["date"] = pd.to_datetime(g["date"])

    b_map = bench_tbl[["date", "sess_idx", "bench_ret_1d", "bench_regime"]]
    g = g.merge(b_map, on="date", how="left")

    # Corporate action 252-bar unverified factor quarantine (null/string-safe via eval_v2)
    unver_ev, unver_252 = compute_unverified_factor_flags(g, window=252)
    unver_ev_11 = (pd.Series(unver_ev.astype(np.int32), index=g.index).rolling(11, min_periods=1).sum() > 0).to_numpy(dtype=bool)
    g["has_unverified_ca_252"] = unver_252

    raw_px = g["raw_close"].astype(float) if "raw_close" in g.columns else g["close"].astype(float)
    turn_raw = g["turnover"].astype(float) if "turnover" in g.columns else raw_px * g["volume"].astype(float)
    turn_pos = turn_raw.where(turn_raw > 0, np.nan)
    vol = g["volume"].astype(float).where(g["volume"].astype(float) > 0, np.nan)
    cls = g["close"].astype(float).where(g["close"].astype(float) > 0, np.nan)
    hi = g["high"].astype(float)
    lo = g["low"].astype(float)

    g["hist_n"] = np.arange(1, len(g) + 1, dtype=np.int32)
    g["adt50m"] = turn_pos.rolling(50, min_periods=50).median()
    g["adt20_prev"] = turn_pos.shift(1).rolling(20, min_periods=20).mean()
    g["vol_prev50_mean"] = vol.shift(1).rolling(50, min_periods=50).mean()
    g["rvol_50"] = vol / g["vol_prev50_mean"]

    max_vol_prev250 = vol.shift(1).rolling(250, min_periods=250).max()
    max_turn_prev250 = turn_pos.shift(1).rolling(250, min_periods=250).max()
    cum_max_vol_prev = vol.shift(1).cummax()
    g["is_panel_max_vol"] = vol.notna() & cum_max_vol_prev.notna() & (vol > cum_max_vol_prev)

    prev_c = cls.shift(1)
    g["ret_1d"] = cls / prev_c - 1.0
    g["pos_day"] = cls.notna() & prev_c.notna() & (cls > prev_c)
    rng = hi - lo
    g["dcr"] = np.where((rng > 0) & cls.notna() & lo.notna(), (cls - lo) / rng, np.nan)

    g["ret_5d"] = cls / cls.shift(5) - 1.0
    g["ret_21"] = cls / cls.shift(21) - 1.0
    g["ret_63"] = cls / cls.shift(63) - 1.0
    g["ret_252"] = cls / cls.shift(252) - 1.0
    g["sma200"] = cls.rolling(200, min_periods=200).mean()

    low_252 = lo.rolling(252, min_periods=252).min()
    g["ext_low252_pct"] = np.where(low_252.notna() & (low_252 > 0) & cls.notna(), cls / low_252 - 1.0, np.nan)
    max_close_prev250 = cls.shift(1).rolling(250, min_periods=250).max()

    g["vol_63"] = g["ret_1d"].rolling(63, min_periods=63).std() * np.sqrt(252.0)

    # Exact trailing 252-bar causal beta vs ^CRSLDX (NaN-safe, zero future leakage)
    s_ret = g["ret_1d"]
    b_ret = g["bench_ret_1d"]
    both_fin = s_ret.notna() & b_ret.notna()
    s_clean = s_ret.where(both_fin, np.nan)
    b_clean = b_ret.where(both_fin, np.nan)
    cov_252 = s_clean.rolling(252, min_periods=126).cov(b_clean)
    var_252 = b_clean.rolling(252, min_periods=126).var()
    g["beta_252"] = np.where(var_252.notna() & (var_252 > 1e-12), cov_252 / var_252, np.nan)

    series_ok = (g["series"].astype(str) == "EQ") if "series" in g.columns else pd.Series(True, index=g.index)
    valid_ohlc = cls.notna() & (hi > 0) & (lo > 0) & (lo <= cls) & (cls <= hi)
    g["base_elig"] = (
        series_ok
        & raw_px.notna() & (raw_px >= MIN_PRICE)
        & (g["hist_n"] >= MIN_HIST)
        & (~unver_252)
        & g["adt50m"].notna()
        & vol.notna()
        & turn_pos.notna()
        & valid_ohlc
        & g["sess_idx"].notna()
    ).fillna(False)

    # Primary & baseline causal triggers strictly observable at bar t close
    g["sig_v00_rvol2"] = (g["base_elig"] & g["rvol_50"].notna() & (g["rvol_50"] >= 2.0)).to_numpy(dtype=bool)
    g["sig_v01_hv1"] = (g["base_elig"] & max_vol_prev250.notna() & (vol > max_vol_prev250)).to_numpy(dtype=bool)
    g["sig_v02_ht1"] = (g["base_elig"] & max_turn_prev250.notna() & (turn_pos > max_turn_prev250)).to_numpy(dtype=bool)
    g["sig_v03_hv1_dcr40"] = (
        g["sig_v01_hv1"] & g["pos_day"] & g["dcr"].notna() & (g["dcr"] > 0.40)
    ).to_numpy(dtype=bool)
    g["sig_brk250"] = (
        g["base_elig"] & max_close_prev250.notna() & (cls > max_close_prev250)
    ).to_numpy(dtype=bool)

    # V04: causal delayed persistence confirmation at bar t = t_trigger + 10
    # Uses ONLY post-trigger 10-bar mean turnover [t-9..t] (excluding trigger t-10) vs pre-trigger adt20 [t-30..t-11]
    post10_mean_turn = turn_pos.rolling(10, min_periods=10).mean()
    pre20_adt_at_trig = g["adt20_prev"].shift(10)
    turn_persist_ratio = post10_mean_turn / pre20_adt_at_trig
    price_hold_ratio = cls / cls.shift(10)
    sess_gap_10 = g["sess_idx"] - g["sess_idx"].shift(10)
    trig_10_ago = (g["sig_v01_hv1"].shift(10) == True).to_numpy(dtype=bool)
    g["v04_persist_ratio"] = turn_persist_ratio
    g["sig_v04_persist_10d"] = (
        g["base_elig"].to_numpy(dtype=bool)
        & trig_10_ago
        & (~unver_ev_11)
        & (sess_gap_10.notna() & (sess_gap_10 <= 12)).to_numpy(dtype=bool)
        & (turn_persist_ratio.notna() & (turn_persist_ratio >= 1.25)).to_numpy(dtype=bool)
        & (price_hold_ratio.notna() & (price_hold_ratio >= 0.95)).to_numpy(dtype=bool)
    )

    # Trailing 63-bar causal HV1 participation intensity for production overlay ranking (score=0 if no clean HV1 in 63 bars)
    hv1_rvol_masked = g["rvol_50"].where(g["sig_v01_hv1"], 0.0).fillna(0.0)
    g["hv1_rvol_63_causal"] = hv1_rvol_masked.rolling(63, min_periods=1).max()
    return g


def extract_dedup_track2_signals(
    feat_df: pd.DataFrame,
    exchange_dates: Sequence[pd.Timestamp],
    min_adt: float = MIN_ADT_PRIMARY,
    cooldown_bars: int = COOLDOWN_SESSIONS,
    start_date: str = "2022-01-01",
    end_date: str = "2026-10-30",
) -> pd.DataFrame:
    """Filter-first, per-(symbol, strategy) exact-exchange-session signal extraction (no cross-arm suppression)."""
    dt_s = pd.to_datetime(feat_df["date"])
    base_pool = feat_df.loc[
        (feat_df["base_elig"] == True)
        & (feat_df["adt50m"] >= float(min_adt))
        & (dt_s >= pd.Timestamp(start_date))
        & (dt_s <= pd.Timestamp(end_date))
    ].copy()

    parts = []
    for arm in ARM_ORDER:
        col = ARM_RAW_COL[arm]
        raw_arm = base_pool[base_pool[col] == True].copy()
        if raw_arm.empty:
            continue
        raw_arm["strategy"] = arm
        raw_arm["signal_date"] = pd.to_datetime(raw_arm["date"])
        deduped = deduplicate_signals_v2(
            raw_arm,
            exchange_dates=exchange_dates,
            cooldown_bars=cooldown_bars,
            session_col="sess_idx" if "sess_idx" in raw_arm.columns else None,
        )
        parts.append(deduped)
    if not parts:
        return pd.DataFrame()
    return pd.concat(parts, ignore_index=True).sort_values(["strategy", "symbol", "signal_date"]).reset_index(drop=True)
