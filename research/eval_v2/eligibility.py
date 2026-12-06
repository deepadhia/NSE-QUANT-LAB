"""Causal point-in-time eligibility, null/string-safe CA quarantine, and exact exchange-session cooldown."""
from __future__ import annotations

from typing import Optional, Sequence
import numpy as np
import pandas as pd


def is_explicitly_verified_series(s: pd.Series) -> pd.Series:
    """Strictly parse share_action_verified flags without coercing string 'False' or null values to True."""
    if s is None or len(s) == 0:
        return pd.Series(dtype=bool)
    if pd.api.types.is_bool_dtype(s.dtype):
        return s.fillna(False).astype(bool)

    def _parse(v: object) -> bool:
        if v is None or pd.isna(v):
            return False
        if isinstance(v, (bool, np.bool_)):
            return bool(v)
        if isinstance(v, (int, float, np.integer, np.floating)):
            return bool(np.isfinite(v) and v == 1)
        if isinstance(v, str):
            norm = v.strip().lower()
            if norm in ("true", "1", "yes"):
                return True
            return False
        return False

    return s.map(_parse).astype(bool)


def compute_unverified_factor_flags(
    df_sym: pd.DataFrame,
    window: int = 252,
) -> tuple[np.ndarray, np.ndarray]:
    """Identify unverified factor jumps and trailing `window`-bar quarantine on a sorted single-symbol frame."""
    n = len(df_sym)
    if n == 0:
        return np.zeros(0, dtype=bool), np.zeros(0, dtype=bool)
    if "price_adjustment_factor" in df_sym.columns:
        af = df_sym["price_adjustment_factor"].astype(float)
    elif "raw_close" in df_sym.columns:
        raw_c = df_sym["raw_close"].astype(float).replace(0.0, np.nan)
        af = df_sym["close"].astype(float) / raw_c
    else:
        return np.zeros(n, dtype=bool), np.zeros(n, dtype=bool)

    prev_af = af.shift(1)
    is_trans = prev_af.notna() & af.notna() & (prev_af > 0) & ((af / prev_af - 1.0).abs() > 1e-6)
    if "share_action_verified" in df_sym.columns:
        sav = is_explicitly_verified_series(df_sym["share_action_verified"])
    else:
        # Missing verification column cannot certify factor transitions as verified
        sav = pd.Series(False, index=df_sym.index, dtype=bool)
    unver_ev = (is_trans & (~sav)).to_numpy(dtype=np.int32)
    unver_252 = (pd.Series(unver_ev, index=df_sym.index).rolling(window, min_periods=1).sum() > 0).to_numpy(dtype=bool)
    return unver_ev.astype(bool), unver_252


def filter_eligible_bars_v2(
    df: pd.DataFrame,
    min_adt: float = 1.0e7,
    min_price: float = 10.0,
    min_history: int = 252,
    require_verified_ca_252d: bool = True,
) -> pd.Series:
    """Single-symbol point-in-time eligibility mask. Rejects multi-symbol frames loudly."""
    if df.empty:
        return pd.Series(dtype=bool)
    if "symbol" in df.columns and df["symbol"].nunique(dropna=False) > 1:
        raise ValueError(
            "filter_eligible_bars_v2 rejects multi-symbol input; use filter_eligible_panel_v2 instead"
        )
    src = df.sort_values("date").reset_index(drop=True)
    raw_px = src["raw_close"].astype(float) if "raw_close" in src.columns else src["close"].astype(float)
    turn = (src["turnover"] if "turnover" in src.columns else raw_px * src["volume"].astype(float)).astype(float)
    turn_pos = turn.where(turn > 0, np.nan)
    adt50m = src["adt50m"].astype(float) if "adt50m" in src.columns else turn_pos.rolling(50, min_periods=50).median()
    hist_n = src["hist_n"] if "hist_n" in src.columns else pd.Series(np.arange(1, len(src) + 1), index=src.index)
    series_ok = (src["series"].astype(str) == "EQ") if "series" in src.columns else pd.Series(True, index=src.index)

    mask = (
        series_ok
        & raw_px.notna() & (raw_px >= min_price)
        & adt50m.notna() & (adt50m >= min_adt)
        & (hist_n >= min_history)
    )
    if require_verified_ca_252d:
        _, unver_252 = compute_unverified_factor_flags(src, window=252)
        mask = mask & (~pd.Series(unver_252, index=src.index))
    return mask.fillna(False)


def filter_eligible_panel_v2(
    panel: pd.DataFrame,
    min_adt: float = 1.0e7,
    min_price: float = 10.0,
    min_history: int = 252,
    require_verified_ca_252d: bool = True,
) -> pd.DataFrame:
    """Apply `filter_eligible_bars_v2` safely per symbol across a multi-symbol panel."""
    if panel.empty:
        return panel.copy()
    if "symbol" not in panel.columns:
        raise ValueError("Multi-symbol panel eligibility requires a 'symbol' column")

    parts = []
    for _, grp in panel.groupby("symbol", sort=False):
        g = grp.sort_values("date").reset_index(drop=True).copy()
        turn = (g["turnover"] if "turnover" in g.columns else g["raw_close"].astype(float) * g["volume"].astype(float)).astype(float)
        turn_pos = turn.where(turn > 0, np.nan)
        if "adt50m" not in g.columns:
            g["adt50m"] = turn_pos.rolling(50, min_periods=50).median()
        if "hist_n" not in g.columns:
            g["hist_n"] = np.arange(1, len(g) + 1, dtype=np.int32)
        _, unver_252 = compute_unverified_factor_flags(g, window=252)
        g["has_unverified_factor_252d"] = unver_252
        g["base_elig"] = filter_eligible_bars_v2(
            g,
            min_adt=min_adt,
            min_price=min_price,
            min_history=min_history,
            require_verified_ca_252d=require_verified_ca_252d,
        ).to_numpy(dtype=bool)
        parts.append(g)
    return pd.concat(parts, ignore_index=True)


def deduplicate_signals_v2(
    signals: pd.DataFrame,
    exchange_dates: Optional[Sequence[pd.Timestamp]] = None,
    cooldown_bars: int = 63,
    session_col: Optional[str] = "sess_idx",
) -> pd.DataFrame:
    """Filter-first per-(symbol, strategy) deduplication strictly via exact exchange-session integers.

    Calendar-day approximations are forbidden: either `session_col` or `exchange_dates` MUST be supplied.
    """
    if signals.empty:
        return signals.copy()
    sig = signals.copy()
    sig["signal_date"] = pd.to_datetime(sig["signal_date"])

    use_sess_col = session_col is not None and session_col in sig.columns
    if not use_sess_col:
        if exchange_dates is None:
            raise ValueError(
                "deduplicate_signals_v2 requires exact exchange session indices via `session_col` or `exchange_dates` (no calendar approximation)"
            )
        ex_sorted = np.sort(pd.to_datetime(pd.Series(list(exchange_dates))).unique())
        dt_to_idx = {pd.Timestamp(d): i for i, d in enumerate(ex_sorted)}
        mapped = sig["signal_date"].map(dt_to_idx)
        if mapped.isna().any():
            bad_dt = sig.loc[mapped.isna(), "signal_date"].iloc[0]
            raise ValueError(f"Signal date {bad_dt} missing from global exchange_dates calendar")
        sig["_sess_pos"] = mapped.astype(np.int64)
        pos_col = "_sess_pos"
    else:
        if sig[session_col].isna().any():
            raise ValueError(f"Null values in `{session_col}` are not allowed for exchange cooldown")
        pos_col = session_col

    sig = sig.sort_values(["symbol", "strategy", "signal_date"]).reset_index(drop=True)
    keep = []
    last_bar: dict[tuple[str, str], int] = {}
    for idx, row in sig.iterrows():
        key = (str(row["symbol"]), str(row.get("strategy", "DEFAULT")))
        pos = int(row[pos_col])
        if key not in last_bar or (pos - last_bar[key]) >= cooldown_bars:
            keep.append(idx)
            last_bar[key] = pos

    out = sig.loc[keep].reset_index(drop=True)
    if "_sess_pos" in out.columns:
        out = out.drop(columns=["_sess_pos"])
    return out
