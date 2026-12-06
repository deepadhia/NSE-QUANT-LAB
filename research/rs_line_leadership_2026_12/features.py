"""Causal Track 3 features & deduplicated signal extractors (L00-L02 RS Line Leading Highs).

Strictly preserves three distinctions:
1. `rs_line` = adjusted stock close / session-aligned ^CRSLDX close (time-series relative strength line).
2. `rs_pct_252` = same-date cross-sectional percentile rank (0..100) of 252-bar return across Broad-EQ.
3. `is_rs_line_high_252` != absolute stock price 252d high (`is_price_high_252`).

Never forward-fills missing benchmark bars or missing stock bars.
"""
from __future__ import annotations

from typing import Dict, Optional, Sequence
import numpy as np
import pandas as pd

from research.eval_v2.eligibility import (
    compute_unverified_factor_flags,
    deduplicate_signals_v2,
)
from research.eval_v2.horizons import _valid_ohlc_mask

MIN_PRICE = 20.0
MIN_HIST = 253
MIN_ADT_PRIMARY = 3.0e7
MIN_ADT_ROBUST = 1.0e8
COOLDOWN_SESSIONS = 40
LOOKBACK_PRIOR_HIGH = 251  # [t-251..t-1] strictly prior to bar t -> beating max = strict 252-session high

ARM_ORDER = (
    "L01_RSLINE_LEAD",
    "L01B_RSLINE_LEAD_UP",
    "L02_SIMUL_BO",
    "L00_PRICE_BO",
    "L00_PRICE_BO_ONLY",
)

ARM_RAW_COL: Dict[str, str] = {
    "L01_RSLINE_LEAD": "sig_l01_rsline_lead",
    "L01B_RSLINE_LEAD_UP": "sig_l01b_rsline_lead_up",
    "L02_SIMUL_BO": "sig_l02_simul_bo",
    "L00_PRICE_BO": "sig_l00_price_bo",
    "L00_PRICE_BO_ONLY": "sig_l00_price_bo_only",
}


def compute_benchmark_table(
    bench_close: pd.Series,
    exchange_dates: Optional[Sequence[pd.Timestamp]] = None,
) -> pd.DataFrame:
    """Build exact exchange-session table & ^CRSLDX SMA200 regime series without gap compression.

    If `exchange_dates` is provided, `sess_idx` indexes that authoritative calendar directly so any
    missing benchmark session stays `bench_close = NaN` rather than compressing `sess_idx`.
    """
    b = bench_close.dropna().sort_index().astype(float)
    b = b[b > 0.0]
    b_df = (
        pd.DataFrame({"date": pd.to_datetime(b.index), "bench_close": b.to_numpy()})
        .drop_duplicates("date", keep="last")
        .sort_values("date")
        .reset_index(drop=True)
    )
    if exchange_dates is not None and len(exchange_dates) > 0:
        cal = pd.DataFrame({"date": pd.DatetimeIndex(sorted(pd.to_datetime(list(exchange_dates)).unique()))})
        df = cal.merge(b_df, on="date", how="left")
    else:
        df = b_df
    df["sess_idx"] = np.arange(len(df), dtype=np.int64)
    df["bench_ret_1d"] = df["bench_close"] / df["bench_close"].shift(1) - 1.0
    df["bench_sma200"] = df["bench_close"].rolling(200, min_periods=200).mean()
    df["bench_regime"] = np.where(
        df["bench_sma200"].notna() & (df["bench_close"] >= df["bench_sma200"]),
        "BULL",
        np.where(df["bench_sma200"].notna(), "BEAR_OR_CORR", "WARMUP"),
    )
    return df


def compute_symbol_rsline_features(
    df_sym: pd.DataFrame,
    bench_tbl: pd.DataFrame,
) -> pd.DataFrame:
    """Compute strictly causal RS_Line, prior-high exclusion, and L00-L02 signals for one symbol."""
    if df_sym.empty:
        return df_sym.copy()
    if "symbol" in df_sym.columns and df_sym["symbol"].nunique(dropna=False) > 1:
        raise ValueError("compute_symbol_rsline_features requires a single-symbol DataFrame")

    g = df_sym.sort_values("date").reset_index(drop=True).copy()
    g["date"] = pd.to_datetime(g["date"])

    b_map = bench_tbl[["date", "sess_idx", "bench_close", "bench_ret_1d", "bench_regime"]]
    g = g.merge(b_map, on="date", how="left")

    unver_ev, unver_252 = compute_unverified_factor_flags(g, window=252)
    g["unverified_ca_event"] = unver_ev
    g["has_unverified_ca_252"] = unver_252

    raw_px = g["raw_close"].astype(float) if "raw_close" in g.columns else g["close"].astype(float)
    turn_raw = g["turnover"].astype(float) if "turnover" in g.columns else raw_px * g["volume"].astype(float)
    turn_pos = turn_raw.where(turn_raw > 0, np.nan)
    vol = g["volume"].astype(float).where(g["volume"].astype(float) > 0, np.nan)
    op = g["open"].astype(float)
    hi = g["high"].astype(float)
    lo = g["low"].astype(float)
    cls = g["close"].astype(float).where(g["close"].astype(float) > 0, np.nan)

    g["hist_n"] = np.arange(1, len(g) + 1, dtype=np.int32)
    g["raw_close_px"] = raw_px
    g["adt50m"] = turn_pos.rolling(50, min_periods=50).median()

    bench_cls = g["bench_close"].astype(float)
    bench_ok = bench_cls.notna() & (bench_cls > 0.0) & g["sess_idx"].notna()
    g["rs_line"] = np.where(bench_ok & cls.notna(), cls / bench_cls, np.nan)

    # Strictly causal trailing highs excluding bar t ([t-251..t-1], requiring all 251 finite)
    prev_rs_max = g["rs_line"].shift(1).rolling(LOOKBACK_PRIOR_HIGH, min_periods=LOOKBACK_PRIOR_HIGH).max()
    prev_px_max = cls.shift(1).rolling(LOOKBACK_PRIOR_HIGH, min_periods=LOOKBACK_PRIOR_HIGH).max()
    g["prev_rs_line_high_252"] = prev_rs_max
    g["prev_price_high_252"] = prev_px_max
    g["dist_52w_high_pct"] = np.where(
        prev_px_max.notna() & (prev_px_max > 0.0) & cls.notna(),
        cls / prev_px_max - 1.0,
        np.nan,
    )
    g["rs_line_ratio"] = np.where(
        prev_rs_max.notna() & (prev_rs_max > 0.0) & g["rs_line"].notna(),
        g["rs_line"] / prev_rs_max,
        np.nan,
    )

    prev_c = cls.shift(1)
    g["ret_1d"] = cls / prev_c - 1.0
    g["pos_day"] = cls.notna() & prev_c.notna() & (cls > prev_c)
    g["ret_21"] = cls / cls.shift(21) - 1.0
    g["ret_63"] = cls / cls.shift(63) - 1.0
    g["ret_252"] = cls / cls.shift(252) - 1.0
    g["sma200"] = cls.rolling(200, min_periods=200).mean()

    low_252 = lo.rolling(252, min_periods=252).min()
    g["ext_low252_pct"] = np.where(low_252.notna() & (low_252 > 0.0) & cls.notna(), cls / low_252 - 1.0, np.nan)

    g["vol_63"] = g["ret_1d"].rolling(63, min_periods=63).std() * np.sqrt(252.0)

    s_ret = g["ret_1d"]
    b_ret = g["bench_ret_1d"]
    both_fin = s_ret.notna() & b_ret.notna()
    s_clean = s_ret.where(both_fin, np.nan)
    b_clean = b_ret.where(both_fin, np.nan)
    cov_252 = s_clean.rolling(252, min_periods=126).cov(b_clean)
    var_252 = b_clean.rolling(252, min_periods=126).var()
    g["beta_252"] = np.where(var_252.notna() & (var_252 > 1e-12), cov_252 / var_252, np.nan)

    series_ok = (g["series"].astype(str) == "EQ") if "series" in g.columns else pd.Series(True, index=g.index)
    valid_ohlc = pd.Series(
        _valid_ohlc_mask(op.to_numpy(float), hi.to_numpy(float), lo.to_numpy(float), cls.to_numpy(float)),
        index=g.index,
    )

    # Exact consecutive exchange-session span check (never compresses missing stock sessions into 251 sym rows)
    s_idx_flt = g["sess_idx"].astype(float)
    miss_251 = (s_idx_flt - s_idx_flt.shift(LOOKBACK_PRIOR_HIGH)) != float(LOOKBACK_PRIOR_HIGH)
    miss_252 = (s_idx_flt - s_idx_flt.shift(252)) != 252.0
    g["has_missing_sess_252"] = (miss_251 | miss_252).fillna(True).to_numpy(dtype=bool)

    g["base_elig"] = (
        series_ok
        & raw_px.notna() & (raw_px >= MIN_PRICE)
        & (g["hist_n"] >= MIN_HIST)
        & (~unver_252)
        & (~g["has_missing_sess_252"])
        & g["adt50m"].notna()
        & vol.notna()
        & turn_pos.notna()
        & valid_ohlc
        & bench_ok
        & prev_rs_max.notna()
        & prev_px_max.notna()
        & g["ret_252"].notna()
    ).fillna(False)

    is_rs_high = g["base_elig"] & (g["rs_line"] > prev_rs_max)
    is_px_high = g["base_elig"] & (cls > prev_px_max)

    g["is_rs_line_high_252"] = is_rs_high.to_numpy(dtype=bool)
    g["is_price_high_252"] = is_px_high.to_numpy(dtype=bool)

    g["sig_l01_rsline_lead"] = (is_rs_high & (~is_px_high)).to_numpy(dtype=bool)
    g["sig_l01b_rsline_lead_up"] = (
        g["sig_l01_rsline_lead"] & g["pos_day"] & g["ret_21"].notna() & (g["ret_21"] > 0.0)
    ).to_numpy(dtype=bool)
    g["sig_l02_simul_bo"] = (is_rs_high & is_px_high).to_numpy(dtype=bool)
    g["sig_l00_price_bo"] = is_px_high.to_numpy(dtype=bool)
    g["sig_l00_price_bo_only"] = (is_px_high & (~is_rs_high)).to_numpy(dtype=bool)

    # Trailing 10-bar causal RS-line leadership strength score matching PROTOCOL.md §4 verbatim:
    # 0.5 * max_10d(is_rs_line_high_252) + clip(rs_line_ratio - 1.0, -0.25, 0.25)
    rsl_high_10d = (
        pd.Series(is_rs_high.to_numpy(dtype=np.float64), index=g.index)
        .rolling(10, min_periods=1)
        .max()
        .fillna(0.0)
    )
    g["rsline_overlay_score"] = np.where(
        g["base_elig"] & g["rs_line_ratio"].notna(),
        0.5 * rsl_high_10d + np.clip(g["rs_line_ratio"] - 1.0, -0.25, 0.25),
        np.nan,
    )
    return g


def attach_broad_eq_rs_rank(panel_feat: pd.DataFrame) -> pd.DataFrame:
    """Attach same-date Broad-EQ cross-sectional RS_252 percentile rank (strictly distinct from rs_line)."""
    if panel_feat.empty:
        return panel_feat.copy()
    out = panel_feat.copy()
    out["rs_pct_252"] = np.nan
    series_ok = (out["series"].astype(str) == "EQ") if "series" in out.columns else pd.Series(True, index=out.index)
    broad = (
        series_ok
        & (out["raw_close_px"] >= 10.0)
        & (out["hist_n"] >= 252)
        & out["ret_252"].notna()
    )
    if broad.any():
        out.loc[broad, "rs_pct_252"] = (
            out.loc[broad].groupby("date")["ret_252"].rank(pct=True, method="average") * 100.0
        )
    return out


def extract_dedup_track3_signals(
    feat_df: pd.DataFrame,
    exchange_dates: Sequence[pd.Timestamp],
    min_adt: float = MIN_ADT_PRIMARY,
    cooldown_bars: int = COOLDOWN_SESSIONS,
    start_date: str = "2022-01-01",
    end_date: str = "2026-10-30",
    arms: Sequence[str] = ARM_ORDER,
) -> pd.DataFrame:
    """Filter-first per-(symbol, arm) deduplication on exact exchange-session indices."""
    if feat_df.empty:
        return pd.DataFrame()
    s_dt = pd.Timestamp(start_date)
    e_dt = pd.Timestamp(end_date)

    elig = feat_df[
        feat_df["base_elig"]
        & (feat_df["adt50m"] >= float(min_adt))
        & (feat_df["date"] >= s_dt)
        & (feat_df["date"] <= e_dt)
    ].copy()
    if elig.empty:
        return pd.DataFrame()

    raw_parts = []
    for arm in arms:
        col = ARM_RAW_COL[arm]
        sub = elig[elig[col] == True].copy()
        if sub.empty:
            continue
        sub["strategy"] = arm
        sub["signal_date"] = pd.to_datetime(sub["date"])
        raw_parts.append(sub)

    if not raw_parts:
        return pd.DataFrame()
    raw = pd.concat(raw_parts, ignore_index=True)
    ded = deduplicate_signals_v2(
        raw,
        exchange_dates=exchange_dates,
        cooldown_bars=cooldown_bars,
        session_col="sess_idx",
    )
    ded["signal_id"] = ded["strategy"].astype(str) + "|" + ded["symbol"].astype(str) + "|" + ded["sess_idx"].astype(str)
    return ded.sort_values(["strategy", "symbol", "date"]).reset_index(drop=True)
