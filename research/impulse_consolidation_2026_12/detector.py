"""Causal Impulse + Buying Force -> Quiet Consolidation -> Volume Breakout detector & BacktestEngine adapter."""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
EL_DIR = Path(__file__).resolve().parents[1] / "emerging_leadership_2026_12"
TP_DIR = Path(__file__).resolve().parents[1] / "technical_patterns_2026_12"
for p in (str(REPO_ROOT / "src"), str(EL_DIR), str(TP_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.base_strategy import BaseStrategy
from nse_quant_lab.indicators import compute_indicators as compute_prod_indicators
from nse_quant_lab.price_basis import BASIS_COLUMNS, nominal_price
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from universe_and_outcomes import deduplicate_signals


ARM_NAMES: Tuple[str, ...] = (
    "S01_FULL_IMPULSE_BASE_BO",
    "S02_NO_BUYING_FORCE_CTRL",
    "S03_ORDINARY_BO20_CTRL",
)


def compute_impulse_consolidation_features(df: pd.DataFrame) -> pd.DataFrame:
    """Compute strictly causal features and boolean flags for S01, S02, S03 per symbol."""
    if df.empty:
        return df.copy()

    src = df.sort_values("date").reset_index(drop=True).copy()
    src["date"] = pd.to_datetime(src["date"])
    if "series" not in src.columns:
        src["series"] = "EQ"
    src["series"] = src["series"].astype(str)

    # Compute exact production EMA100 / ATR10 / mom_6m indicators
    needed = ["date", "open", "high", "low", "close", "volume"]
    ind = compute_prod_indicators(src[needed].copy(), SimpleNamespace(min_history_sessions=0))
    for col in BASIS_COLUMNS:
        if col in src.columns:
            ind[col] = src[col].values
    ind["series"] = src["series"].values
    ind["symbol"] = src["symbol"].values if "symbol" in src.columns else "TEST"

    close = ind["close"].astype(float)
    high = ind["high"].astype(float)
    low = ind["low"].astype(float)
    raw_close = ind["raw_close"].astype(float) if "raw_close" in ind.columns else close
    raw_vol = ind["raw_volume"].astype(float) if "raw_volume" in ind.columns else ind["volume"].astype(float)
    turn = src["turnover"].astype(float) if "turnover" in src.columns else raw_close * raw_vol
    turn_pos = turn.where(turn > 0, np.nan)

    n = len(ind)
    ind["hist_n"] = np.arange(1, n + 1, dtype=np.int32)
    ind["turnover"] = turn.values
    ind["raw_close_px"] = raw_close.values
    ind["sma50"] = close.rolling(50, min_periods=50).mean()
    ind["sma150"] = close.rolling(150, min_periods=150).mean()
    ind["sma200"] = close.rolling(200, min_periods=200).mean()

    adt50m = turn_pos.rolling(50, min_periods=50).median()
    ind["adt50m"] = adt50m.values
    ind["adt_prev"] = adt50m.shift(1).values
    ind["sig_prev"] = close.pct_change().rolling(20, min_periods=10).std().shift(1).values

    # Unverified corporate-action factor transition trailing quarantine (252 symbol bars)
    if "price_adjustment_factor" in ind.columns:
        af = ind["price_adjustment_factor"].astype(float)
    else:
        af = pd.Series(np.where(raw_close > 0, close / raw_close, np.nan), index=ind.index)
    prev_af = af.shift(1)
    is_trans = prev_af.notna() & af.notna() & (prev_af > 0) & ((af / prev_af - 1.0).abs() > 1e-6)
    sav = ind["share_action_verified"].fillna(False).astype(bool) if "share_action_verified" in ind.columns else pd.Series(True, index=ind.index)
    unver_ev = (is_trans & (~sav)).astype(int)
    ind["unverified_factor_event"] = unver_ev.astype(bool)
    ind["has_unverified_factor_252d"] = unver_ev.rolling(252, min_periods=1).sum() > 0

    # Trailing causal return & buying-force components (100% nominal-turnover split invariant)
    ind["ret_252"] = close.div(close.shift(252)).sub(1.0)
    ind["ret_126"] = close.div(close.shift(126)).sub(1.0)
    ind["ret_21"] = close.div(close.shift(21)).sub(1.0)
    ind["ret_63"] = close.div(close.shift(63)).sub(1.0)
    imp_20_40 = np.maximum(close.div(close.shift(20)).sub(1.0), close.div(close.shift(40)).sub(1.0))
    ind["imp_20_40"] = imp_20_40

    prev_c = close.shift(1)
    up_to = pd.Series(np.where(close > prev_c, turn_pos.fillna(0.0), 0.0), index=ind.index)
    dn_to = pd.Series(np.where(close < prev_c, turn_pos.fillna(0.0), 0.0), index=ind.index)
    up_sum40 = up_to.rolling(40, min_periods=20).sum()
    dn_sum40 = dn_to.rolling(40, min_periods=20).sum()
    ud_to_40 = up_sum40 / dn_sum40.clip(lower=1.0)

    imp_to20_mean = turn_pos.rolling(20, min_periods=20).mean()
    pre_imp_to100_med = turn_pos.shift(20).rolling(100, min_periods=60).median()
    buying_force = (
        up_sum40.notna()
        & dn_sum40.notna()
        & ((dn_sum40 > 0) | (up_sum40 > 0))
        & (ud_to_40 >= 1.5)
        & imp_to20_mean.notna()
        & pre_imp_to100_med.notna()
        & (pre_imp_to100_med > 0)
        & (imp_to20_mean >= 1.25 * pre_imp_to100_med)
    )
    ind["ud_to_40"] = ud_to_40.values
    ind["buying_force"] = buying_force.values

    # Breakout volume gate at bar t
    to_ma50_prev = turn_pos.shift(1).rolling(50, min_periods=50).mean()
    bo_to_ok = turn_pos.notna() & to_ma50_prev.notna() & (to_ma50_prev > 0) & (turn_pos >= 1.5 * to_ma50_prev)

    # Consolidation scan across fixed W in 7..25 sessions ending at t-1
    s01_any = pd.Series(False, index=ind.index)
    s02_any = pd.Series(False, index=ind.index)
    best_w = np.zeros(n, dtype=np.int32)
    best_base_low = np.full(n, np.nan, dtype=float)
    best_imp = np.full(n, np.nan, dtype=float)

    high_s1 = high.shift(1)
    low_s1 = low.shift(1)
    sma200_s1 = ind["sma200"].shift(1)
    turn_s1 = turn_pos.shift(1)

    for w in range(7, 26):
        b_high = high_s1.rolling(w, min_periods=w).max()
        b_low = low_s1.rolling(w, min_periods=w).min()
        box_ok = b_low.gt(0) & sma200_s1.notna() & b_low.gt(sma200_s1) & ((b_high / b_low - 1.0) <= 0.15)

        imp_prior = imp_20_40.shift(w + 1)
        imp_ok = imp_prior.notna() & (imp_prior >= 0.25)

        bo_cross = close > b_high
        m_s02 = box_ok & imp_ok & bo_cross & bo_to_ok

        base_to = turn_s1.rolling(w, min_periods=w).mean()
        pre_base_to = turn_pos.shift(w + 1).rolling(50, min_periods=50).mean()
        dryup_ok = base_to.notna() & pre_base_to.notna() & (pre_base_to > 0) & (base_to <= 0.75 * pre_base_to)
        bf_ok = buying_force.shift(w + 1).eq(True).to_numpy()

        m_s01 = m_s02 & dryup_ok & bf_ok
        s02_any |= m_s02.fillna(False)
        take = m_s01.fillna(False)
        s01_any |= take
        # Keep longest valid quiet consolidation width W deterministically
        idx_take = take.to_numpy()
        best_w[idx_take] = w
        best_base_low[idx_take] = b_low.to_numpy()[idx_take]
        best_imp[idx_take] = imp_prior.to_numpy()[idx_take]

    # S03 ordinary 20-bar volume breakout control
    h20_prev = high_s1.rolling(20, min_periods=20).max()
    m_s03 = h20_prev.notna() & (close > h20_prev) & bo_to_ok

    uptrend_ctx = (
        (ind["series"] == "EQ")
        & (ind["hist_n"] >= 252)
        & (ind["raw_close_px"] >= 10.0)
        & ind["sma200"].notna()
        & ind["sma50"].notna()
        & (close > ind["sma200"])
        & (close >= ind["sma50"])
        & (~ind["has_unverified_factor_252d"])
    )

    ind["sig_s01_full"] = (uptrend_ctx & s01_any).fillna(False).to_numpy()
    ind["sig_s02_nobf"] = (uptrend_ctx & s02_any).fillna(False).to_numpy()
    ind["sig_s03_bo20"] = (uptrend_ctx & m_s03).fillna(False).to_numpy()
    ind["base_width_W"] = best_w
    ind["base_low"] = best_base_low
    ind["prior_impulse_ret"] = best_imp

    # Enforce strict S01 <= S02 invariant at per-symbol bar level
    assert bool((ind["sig_s01_full"] <= ind["sig_s02_nobf"]).all()), "Subset invariant S01 <= S02 violated!"
    return ind


def extract_deduplicated_signals(
    panel_features: pd.DataFrame,
    min_adt: float = 3.0e7,
    cooldown_bars: int = 63,
    regime_series: Optional[pd.Series] = None,
) -> pd.DataFrame:
    """Filter-first extraction across S01..S03 with exact session-index deduplication."""
    if panel_features.empty:
        return pd.DataFrame()
    df = panel_features.copy()
    df["date"] = pd.to_datetime(df["date"])
    dates_sorted = np.sort(df["date"].unique())
    dt_to_idx = {pd.Timestamp(d): i for i, d in enumerate(dates_sorted)}
    df["sess_idx"] = df["date"].map(dt_to_idx).astype(np.int32)

    sub = df[df["adt50m"] >= min_adt].copy()
    if sub.empty:
        return pd.DataFrame()

    if regime_series is not None and not regime_series.empty:
        rmap = regime_series.to_dict()
        sub["regime_on"] = sub["date"].map(lambda d: rmap.get(pd.Timestamp(d), np.nan))
    else:
        sub["regime_on"] = np.nan

    # Compute within-date quintiles over this eligible pool (matches evaluate_signals matched control)
    for src_col, q_col in (("ret_252", "rs252_q_3cr"), ("ret_21", "ret21_q_3cr"), ("ret_63", "ret63_q_3cr"), ("mom_6m", "mom6m_q_3cr")):
        sub[q_col] = np.nan
        m = sub[src_col].notna()
        if m.any():
            sub.loc[m, q_col] = (
                sub.loc[m].groupby("date")[src_col].rank(pct=True, method="average").mul(5.0).apply(np.ceil).clip(1, 5)
            )

    keep_cols = [
        "symbol", "date", "sess_idx", "close", "raw_close_px", "adt50m",
        "ret_21", "ret_63", "ret_126", "ret_252", "mom_6m",
        "base_width_W", "base_low", "prior_impulse_ret", "ud_to_40",
        "rs252_q_3cr", "ret21_q_3cr", "ret63_q_3cr", "mom6m_q_3cr", "regime_on",
    ]
    arm_col_map = (
        ("S01_FULL_IMPULSE_BASE_BO", "sig_s01_full"),
        ("S02_NO_BUYING_FORCE_CTRL", "sig_s02_nobf"),
        ("S03_ORDINARY_BO20_CTRL", "sig_s03_bo20"),
    )
    parts: List[pd.DataFrame] = []
    for arm, col in arm_col_map:
        part = sub.loc[sub[col], keep_cols].copy()
        if part.empty:
            continue
        part["strategy"] = arm
        part["signal_date"] = part["date"]
        parts.append(deduplicate_signals(part, cooldown_bars=cooldown_bars, session_col="sess_idx"))

    if not parts:
        return pd.DataFrame()
    out = pd.concat(parts, ignore_index=True).sort_values(["strategy", "signal_date", "symbol"]).reset_index(drop=True)
    s1 = set(out.loc[out["strategy"] == "S01_FULL_IMPULSE_BASE_BO", "symbol"])
    s2 = set(out.loc[out["strategy"] == "S02_NO_BUYING_FORCE_CTRL", "symbol"])
    assert s1.issubset(s2), "Post-dedup symbol subset invariant violated: S01 must subset S02!"
    return out


class ImpulseConsolidationStrategy(TrendMomentumPITStrategy):
    """Daily S01 breakout strategy plugged into production BacktestEngine with EMA100 or SMA150 exit.

    Preserves TrendMomentumPITStrategy's liquidity floor (>= Rs 10 Cr), regime gate (^CRSLDX >= SMA200),
    order-size-aware slippage_pct_for, and HoldFix (never drops held winners for rank).
    """

    rebalance_frequency = "DAILY"

    def __init__(
        self,
        config: Any,
        benchmark: pd.Series,
        exit_mode: str = "EMA100",
        use_regime: bool = True,
    ):
        super().__init__(config=config, benchmark=benchmark, use_regime=use_regime)
        if exit_mode not in ("EMA100", "SMA150"):
            raise ValueError(f"Unsupported exit_mode: {exit_mode}")
        self.exit_mode = exit_mode
        self.name = f"IMPULSE_CONSOL_{exit_mode}"
        self._daily_candidates: Dict[pd.Timestamp, List[Tuple[str, float, float, float]]] = defaultdict(list)
        self._seen_syms: set[str] = set()

    def compute_indicators(self, df: pd.DataFrame, config: Optional[Any] = None) -> pd.DataFrame:
        out = compute_impulse_consolidation_features(df)
        if out.empty:
            return out
        sym = str(out["symbol"].iloc[0])
        if sym in self._seen_syms:
            return out
        self._seen_syms.add(sym)
        qual = out[out["sig_s01_full"] & (out["adt50m"] >= 1.0e8)]
        for row in qual.itertuples(index=False):
            px = float(row.raw_close) if hasattr(row, "raw_close") and np.isfinite(row.raw_close) else float(row.close)
            self._daily_candidates[pd.Timestamp(row.date)].append(
                (sym, float(row.prior_impulse_ret), float(row.adt50m), px)
            )
        return out

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        empty = pd.DataFrame(columns=["symbol", "close", "turnover_50d", "rank"])
        if self.use_regime and self.regime_below(decision_date):
            return empty
        rows = self._daily_candidates.get(pd.Timestamp(decision_date), [])
        if not rows:
            return empty
        snap = pd.DataFrame(rows, columns=["symbol", "imp", "turnover_50d", "close"])
        snap = snap.sort_values(["imp", "turnover_50d", "symbol"], ascending=[False, False, True])
        snap["rank"] = np.arange(1, len(snap) + 1)
        out = pd.DataFrame({
            "symbol": snap["symbol"].values,
            "close": snap["close"].values,
            "turnover_50d": snap["turnover_50d"].values,
            "rank": snap["rank"].values,
        }, index=snap["symbol"].values)
        out.index.name = None
        return out

    def evaluate_daily_exits(self, universe, decision_date, open_positions, config):
        if self.exit_mode == "EMA100":
            return super().evaluate_daily_exits(universe, decision_date, open_positions, config)
        exits: Dict[str, str] = {}
        for sym in sorted(open_positions):
            df = universe.get(sym)
            if df is None or df.empty:
                continue
            sub = df.loc[df["date"] == decision_date]
            if sub.empty:
                continue
            bar = sub.iloc[0]
            sma150 = float(bar.get("sma150", np.nan))
            if np.isfinite(sma150) and float(bar["close"]) < sma150:
                exits[sym] = "STRUCTURAL_SMA150"
        return exits

    def evaluate_rebalance_exits(self, universe, decision_date, open_positions, target_symbols, config):
        # HoldFix: daily EMA100 / SMA150 is the sole exit; rank never sells a held position
        return {}

    def is_rebalance_decision_date(self, timeline, decision_date, config):
        return BaseStrategy.is_rebalance_decision_date(self, timeline, decision_date, config)

    def get_rebalance_schedule(self, timeline, eval_start, eval_end, config=None):
        return BaseStrategy.get_rebalance_schedule(self, timeline, eval_start, eval_end, config)
