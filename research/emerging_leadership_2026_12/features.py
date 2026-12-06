"""Causal feature computation, cross-sectional RS acceleration, and A00..A05 definitions."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
TP_DIR = Path(__file__).resolve().parents[1] / "technical_patterns_2026_12"
if str(TP_DIR) not in sys.path:
    sys.path.insert(0, str(TP_DIR))

from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from universe_and_outcomes import deduplicate_signals


ARM_NAMES: Tuple[str, ...] = (
    "A00_STATIC_RS",
    "A01_RS_ACCEL",
    "A02_RS_INFLECT",
    "A03_RS_ACCEL_TO",
)


def compute_symbol_base_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute strictly causal per-symbol indicators, liquidity, and factor quarantine flags."""
    if df.empty:
        return df.copy()

    out = df.sort_values("date").reset_index(drop=True).copy()
    out["date"] = pd.to_datetime(out["date"])
    if "series" in out.columns:
        out["series"] = out["series"].astype(str)
    else:
        out["series"] = "EQ"

    close = out["close"].astype(float)
    high = out["high"].astype(float)
    low = out["low"].astype(float)
    raw_close = out["raw_close"].astype(float) if "raw_close" in out.columns else close
    if "turnover" in out.columns:
        turn = out["turnover"].astype(float)
    else:
        turn = raw_close * out["volume"].astype(float)

    n = len(out)
    out["hist_n"] = np.arange(1, n + 1, dtype=np.int32)
    out["raw_close_px"] = raw_close
    out["sma200"] = close.rolling(200, min_periods=200).mean()
    low_252 = low.rolling(252, min_periods=252).min()
    out["low_252"] = low_252
    out["ext_sma200_pct"] = np.where(out["sma200"] > 0, close / out["sma200"] - 1.0, np.nan)
    out["ext_low252_pct"] = np.where(low_252 > 0, close / low_252 - 1.0, np.nan)
    out["ret_21"] = close.div(close.shift(21)).sub(1.0)
    out["ret_21_lag252"] = close.shift(252).div(close.shift(273)).sub(1.0)
    out["ret_63"] = close.div(close.shift(63)).sub(1.0)
    out["ret_126"] = close.div(close.shift(126)).sub(1.0)
    out["ret_252"] = close.div(close.shift(252)).sub(1.0)

    dret = close.pct_change()
    vol_6m = dret.rolling(126, min_periods=126).std() * np.sqrt(252.0)
    blended = 0.5 * out["ret_126"] + 0.5 * out["ret_252"]
    out["mom_6m"] = np.where(vol_6m > 0, blended / vol_6m, np.nan)

    prev_c = close.shift(1)
    tr = np.maximum(high - low, np.maximum((high - prev_c).abs(), (low - prev_c).abs()))
    out["atr14"] = tr.rolling(14, min_periods=14).mean()

    turn_pos = turn.where(turn > 0, np.nan)
    out["adt20m"] = turn_pos.rolling(20, min_periods=20).median()
    out["adt50m"] = turn_pos.rolling(50, min_periods=50).median()
    out["prior_adt106m"] = turn_pos.shift(20).rolling(106, min_periods=106).median()
    out["to_exp"] = np.where(
        out["adt20m"].notna() & out["prior_adt106m"].notna() & (out["prior_adt106m"] > 0),
        out["adt20m"] / out["prior_adt106m"],
        np.nan,
    )

    # Unverified corporate-action factor transition quarantine over trailing 252 symbol bars.
    # NOTE: Non-transition bars normally carry share_action_verified=False and MUST NOT be quarantined.
    if "price_adjustment_factor" in out.columns:
        af = out["price_adjustment_factor"].astype(float)
    else:
        af = np.where(raw_close > 0, close / raw_close, np.nan)
        af = pd.Series(af, index=out.index)
    prev_af = af.shift(1)
    is_trans = prev_af.notna() & af.notna() & (prev_af > 0) & ((af / prev_af - 1.0).abs() > 1e-6)
    if "share_action_verified" in out.columns:
        sav = out["share_action_verified"].fillna(False).astype(bool)
    else:
        sav = pd.Series(True, index=out.index)
    unver_trans = (is_trans & (~sav)).astype(int)
    out["unverified_factor_event"] = unver_trans.astype(bool)
    out["has_unverified_factor_252d"] = (
        unver_trans.rolling(252, min_periods=1).sum() > 0
    )
    return out


def compute_cross_sectional_features(panel_features: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Compute strictly single-date Broad-EQ RS percentile ranks, session-aligned RS deltas,
    and daily eligible market breadth descriptors (zero lookahead)."""
    if panel_features.empty:
        return pd.DataFrame(), pd.DataFrame()

    df = panel_features.copy()
    df["date"] = pd.to_datetime(df["date"])

    broad_mask = (
        (df["series"] == "EQ")
        & (df["raw_close_px"] >= 10.0)
        & (df["hist_n"] >= 252)
        & df["ret_252"].notna()
        & df["ret_126"].notna()
        & df["ret_63"].notna()
    )
    broad = df.loc[broad_mask].copy()
    if broad.empty:
        return broad, pd.DataFrame()

    for ret_col, rs_col in (("ret_252", "rs_252"), ("ret_126", "rs_126"), ("ret_63", "rs_63")):
        broad[rs_col] = broad.groupby("date")[ret_col].rank(pct=True, method="average") * 100.0

    dates_sorted = np.sort(broad["date"].unique())
    dt_to_idx = {pd.Timestamp(d): i for i, d in enumerate(dates_sorted)}
    broad["sess_idx"] = broad["date"].map(dt_to_idx).astype(np.int32)
    broad = broad.sort_values(["symbol", "date"]).reset_index(drop=True)

    # Exact session-index lag joins on Broad-EQ universe (never forward-filled across absent lags)
    lk = broad.set_index(["symbol", "sess_idx"])["rs_252"]
    lag21_idx = pd.MultiIndex.from_arrays([broad["symbol"].to_numpy(), broad["sess_idx"].to_numpy() - 21])
    lag63_idx = pd.MultiIndex.from_arrays([broad["symbol"].to_numpy(), broad["sess_idx"].to_numpy() - 63])
    broad["rs_252_lag21"] = lk.reindex(lag21_idx).to_numpy()
    broad["rs_252_lag63"] = lk.reindex(lag63_idx).to_numpy()

    broad["dRS252_21"] = broad["rs_252"] - broad["rs_252_lag21"]
    broad["dRS252_63"] = broad["rs_252"] - broad["rs_252_lag63"]
    broad["rs_63_minus_252"] = broad["rs_63"] - broad["rs_252"]

    broad["elig_3cr"] = (broad["adt50m"] >= 3.0e7) & (~broad["has_unverified_factor_252d"])
    broad["elig_10cr"] = (broad["adt50m"] >= 1.0e8) & (~broad["has_unverified_factor_252d"])

    # Compute within-date quintiles over >=3Cr eligible stocks for matched-control stratification
    elig_mask = broad["elig_3cr"]
    for src_col, q_col in (
        ("ret_252", "rs252_q_3cr"),
        ("ret_21", "ret21_q_3cr"),
        ("ret_63", "ret63_q_3cr"),
        ("mom_6m", "mom6m_q_3cr"),
    ):
        broad[q_col] = np.nan
        q_mask = elig_mask & broad[src_col].notna()
        if q_mask.any():
            broad.loc[q_mask, q_col] = (
                broad.loc[q_mask].groupby("date")[src_col]
                .rank(pct=True, method="average")
                .mul(5.0)
                .apply(np.ceil)
                .clip(1, 5)
            )

    # Daily eligible breadth descriptors (>=3Cr tier)
    elig_sub = broad.loc[elig_mask].copy()
    if elig_sub.empty:
        breadth_df = pd.DataFrame()
    else:
        elig_sub["above_sma200"] = elig_sub["close"] > elig_sub["sma200"]
        elig_sub["is_rs70"] = elig_sub["rs_252"] >= 70.0
        elig_sub["is_to15"] = elig_sub["to_exp"] >= 1.5
        breadth_df = (
            elig_sub.groupby("date")
            .agg(
                elig_count=("symbol", "count"),
                pct_above_sma200=("above_sma200", "mean"),
                pct_rs_ge_70=("is_rs70", "mean"),
                pct_to_ge_1_5=("is_to15", "mean"),
                median_dRS252_21=("dRS252_21", "median"),
            )
            .reset_index()
        )
        breadth_df["pct_above_sma200"] *= 100.0
        breadth_df["pct_rs_ge_70"] *= 100.0
        breadth_df["pct_to_ge_1_5"] *= 100.0

    return broad, breadth_df


def detect_arm_signals(
    cs_df: pd.DataFrame,
    min_adt: float = 3.0e7,
    cooldown_bars: int = 63,
    regime_series: Optional[pd.Series] = None,
) -> pd.DataFrame:
    """Filter-first detection for A00..A03 across eligible tier rows, then per-(arm, symbol) deduplication."""
    if cs_df.empty:
        return pd.DataFrame()

    tier_col = "elig_10cr" if min_adt >= 1.0e8 else "elig_3cr"
    sub = cs_df.loc[
        cs_df[tier_col]
        & (cs_df["adt50m"] >= min_adt)
        & cs_df["sma200"].notna()
        & (cs_df["close"] > cs_df["sma200"])
    ].copy()
    if sub.empty:
        return pd.DataFrame()

    if regime_series is not None and not regime_series.empty:
        rmap = regime_series.to_dict()
        sub["regime_on"] = sub["date"].map(lambda d: rmap.get(pd.Timestamp(d), np.nan))
    else:
        sub["regime_on"] = np.nan

    conds = {
        "A00_STATIC_RS": (sub["rs_252"] >= 75.0) & (sub["ret_126"] > 0.0),
        "A01_RS_ACCEL": (
            (sub["rs_252"] >= 45.0)
            & (sub["rs_252"] < 85.0)
            & sub["dRS252_21"].notna()
            & (sub["dRS252_21"] >= 15.0)
            & (sub["ret_21"] > 0.0)
        ),
        "A02_RS_INFLECT": (
            (sub["rs_252"] >= 40.0)
            & (sub["rs_252"] < 85.0)
            & (sub["rs_63_minus_252"] >= 20.0)
            & sub["dRS252_63"].notna()
            & (sub["dRS252_63"] >= 15.0)
            & (sub["ret_63"] > 0.0)
        ),
        "A03_RS_ACCEL_TO": (
            (sub["rs_252"] >= 45.0)
            & (sub["rs_252"] < 85.0)
            & sub["dRS252_21"].notna()
            & (sub["dRS252_21"] >= 15.0)
            & (sub["ret_21"] > 0.0)
            & sub["to_exp"].notna()
            & (sub["to_exp"] >= 1.5)
        ),
    }
    if not bool((conds["A03_RS_ACCEL_TO"] <= conds["A01_RS_ACCEL"]).all()):
        raise AssertionError("Subset invariant violated: A03_RS_ACCEL_TO must be a subset of A01_RS_ACCEL")

    keep_cols = [
        "symbol", "date", "sess_idx", "close", "raw_close_px", "adt50m", "atr14",
        "ext_sma200_pct", "ext_low252_pct",
        "ret_21", "ret_21_lag252", "ret_63", "ret_126", "ret_252", "mom_6m",
        "rs_252", "rs_126", "rs_63", "dRS252_21", "dRS252_63",
        "rs_63_minus_252", "to_exp",
        "rs252_q_3cr", "ret21_q_3cr", "ret63_q_3cr", "mom6m_q_3cr", "regime_on",
    ]
    all_parts: List[pd.DataFrame] = []
    for arm, mask in conds.items():
        part = sub.loc[mask, keep_cols].copy()
        if part.empty:
            continue
        part["strategy"] = arm
        part["signal_date"] = part["date"]
        part_dedup = deduplicate_signals(
            part, cooldown_bars=cooldown_bars, session_col="sess_idx"
        )
        all_parts.append(part_dedup)

    if not all_parts:
        return pd.DataFrame()
    combined = pd.concat(all_parts, ignore_index=True).sort_values(["strategy", "signal_date", "symbol"]).reset_index(drop=True)
    s_a01 = set(combined.loc[combined["strategy"] == "A01_RS_ACCEL", "symbol"])
    s_a03 = set(combined.loc[combined["strategy"] == "A03_RS_ACCEL_TO", "symbol"])
    if not s_a03.issubset(s_a01):
        raise AssertionError("Post-dedup symbol subset invariant violated: syms(A03) must subset syms(A01)")
    return combined


def overlay_rank_candidates(
    candidates_df: pd.DataFrame,
    base_score_col: str,
    cs_snapshot: pd.DataFrame,
) -> pd.DataFrame:
    """Re-rank an ALREADY-ELIGIBLE candidate DataFrame (preserving every symbol, schedule, and exit rule).

    Composite score = mean(pct_rank(base_score_col), pct_rank(dRS252_21), pct_rank(log(to_exp))).
    Missing dRS252_21 or to_exp uses pool median (never silently drops eligible candidates).
    """
    if candidates_df.empty:
        return candidates_df.copy()

    out = candidates_df.copy()
    if len(out) == 1:
        out["overlay_score"] = 1.0
        out["overlay_rank"] = 1
        return out

    snap = cs_snapshot.set_index("symbol") if "symbol" in cs_snapshot.columns else cs_snapshot
    drs = pd.Series(
        [float(snap.loc[s, "dRS252_21"]) if s in snap.index else np.nan for s in out.index],
        index=out.index,
        dtype=float,
    )
    to_raw = pd.Series(
        [float(snap.loc[s, "to_exp"]) if s in snap.index else np.nan for s in out.index],
        index=out.index,
        dtype=float,
    )
    log_to = np.log(np.clip(to_raw, 1e-6, None))

    drs_med = float(drs.median()) if drs.notna().any() else 0.0
    to_med = float(log_to.median()) if log_to.notna().any() else 0.0
    drs_filled = drs.fillna(drs_med)
    to_filled = log_to.fillna(to_med)

    r_base = out[base_score_col].astype(float).rank(pct=True, method="average")
    r_drs = drs_filled.rank(pct=True, method="average")
    r_to = to_filled.rank(pct=True, method="average")

    out["overlay_score"] = (r_base + r_drs + r_to) / 3.0
    out["orig_rank"] = np.arange(1, len(out) + 1)
    out["_sym"] = out.index.astype(str)
    sort_cols = ["overlay_score", base_score_col]
    asc = [False, False]
    if "turnover_50d" in out.columns:
        sort_cols.append("turnover_50d")
        asc.append(False)
    sort_cols.append("_sym")
    asc.append(True)
    out = out.sort_values(sort_cols, ascending=asc)
    out = out.drop(columns=["_sym"])
    out["overlay_rank"] = np.arange(1, len(out) + 1)
    out.index.name = None
    return out


def _extract_score_at_date(
    universe: Dict[str, pd.DataFrame],
    symbols: pd.Index,
    decision_date: pd.Timestamp,
    score_col: str,
) -> pd.Series:
    """Lookup exact decision-date indicator value (or latest <=5d fallback for held names) cleanly."""
    dt = np.datetime64(pd.Timestamp(decision_date))
    vals: Dict[Any, float] = {}
    for sym in symbols:
        df = universe.get(sym)
        if df is None or df.empty:
            vals[sym] = -9999.0
            continue
        dates = df["date"].values
        k = int(np.searchsorted(dates, dt))
        if k < len(dates) and dates[k] == dt:
            v = float(df[score_col].iloc[k])
        elif k > 0 and (pd.Timestamp(decision_date) - pd.to_datetime(dates[k - 1])).days <= 5:
            v = float(df[score_col].iloc[k - 1])
        else:
            v = -9999.0
        vals[sym] = v if np.isfinite(v) else -9999.0
    return pd.Series(vals)


class TrendMomentumRankOverlayStrategy(TrendMomentumPITStrategy):
    """Production TrendMomentumPITStrategy preserving 100% of entry eligibility/schedule/exits,
    modifying only candidate ordering using cross-sectional RS acceleration & turnover expansion."""

    def __init__(self, config: Any, benchmark: pd.Series, cs_by_date: Dict[pd.Timestamp, pd.DataFrame]):
        super().__init__(config=config, benchmark=benchmark, use_regime=True)
        self._cs_by_date = cs_by_date

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        base = super().select_entry_candidates(universe, decision_date, current_holdings, config)
        if base.empty:
            return base
        base["mom_6m"] = _extract_score_at_date(universe, base.index, decision_date, "mom_6m")
        cs_snap = self._cs_by_date.get(pd.Timestamp(decision_date), pd.DataFrame())
        reranked = overlay_rank_candidates(base, "mom_6m", cs_snap)
        reranked["rank"] = reranked["overlay_rank"]
        return reranked


class MinerviniRankOverlayStrategy(MinerviniStrategy):
    """Production MinerviniStrategy preserving 100% of TT8/RS>=70 eligibility/schedule/exits,
    modifying only candidate ordering using cross-sectional RS acceleration & turnover expansion."""

    def __init__(self, config: Any, benchmark: pd.Series, cs_by_date: Dict[pd.Timestamp, pd.DataFrame]):
        super().__init__(config=config, benchmark=benchmark, use_regime=True)
        self._cs_by_date = cs_by_date

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        base = super().select_entry_candidates(universe, decision_date, current_holdings, config)
        if base.empty:
            return base
        base["change_126"] = _extract_score_at_date(universe, base.index, decision_date, "change_126")
        cs_snap = self._cs_by_date.get(pd.Timestamp(decision_date), pd.DataFrame())
        reranked = overlay_rank_candidates(base, "change_126", cs_snap)
        reranked["rank"] = reranked["overlay_rank"]
        return reranked
