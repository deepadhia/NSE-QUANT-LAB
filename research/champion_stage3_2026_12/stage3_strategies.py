"""Research-only isolated Stage 3 strategy subclasses and focused E3 paired qualification.

Strictly read-only with respect to production `src/` and `scripts/`:
- Stage3E0NativeStrategy: unchanged TrendMomentumPIT logic (+ optional verified indicator cache)
- Stage3E1TwoCloseStrategy: isolated 2-consecutive-session close < EMA100 structural exit + consistent HoldFix
- Stage3E2ThreePctStrategy: isolated close < 0.97 * EMA100 structural exit + consistent HoldFix
- qualify_e3_paired: focused §7 paired qualification against native scheduled re-entry / cash wait
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
import pandas as pd

STUDY_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDY_DIR.parents[1]
SRC_DIR = REPO_ROOT / "src"
for p in (str(REPO_ROOT), str(SRC_DIR), str(STUDY_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.execution import is_locked_down, is_locked_up
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from nse_quant_lab.price_basis import (
    adjustment_factor,
    apply_share_action,
    execution_bar,
    nominal_price,
    previous_close,
)
from nse_quant_lab.strategies.trend_momentum_pit import (
    ENTRY_EMA_BUFFER,
    MIN_ADT,
    MIN_HISTORY,
    MIN_PRICE,
    TrendMomentumPITStrategy,
)

logger = logging.getLogger("stage3_strategies")
E2_EXIT_EMA_MULT = 0.97


class _CachedIndicatorMixin:
    """Optional verified indicator & snapshot array cache scoped exclusively to Stage 3 research instances."""

    def __init__(self, *args, precomputed_indicators: Optional[Dict[str, pd.DataFrame]] = None, **kwargs):
        self._precomputed_indicators = precomputed_indicators
        self._fast_snap_cache: Optional[Dict[str, Tuple[np.ndarray, ...]]] = None
        if precomputed_indicators is not None:
            self._fast_snap_cache = _build_fast_snap_cache(precomputed_indicators)
        super().__init__(*args, **kwargs)

    def compute_indicators(self, df: pd.DataFrame, config: Optional[Any] = None) -> pd.DataFrame:
        cache = getattr(self, "_precomputed_indicators", None)
        if cache is not None and df is not None and not df.empty and "symbol" in df.columns:
            sym = str(df["symbol"].iloc[0])
            cached = cache.get(sym)
            if cached is not None and len(cached) == len(df):
                d0_src = pd.Timestamp(df["date"].iloc[0])
                d1_src = pd.Timestamp(df["date"].iloc[-1])
                d0_c = pd.Timestamp(cached["date"].iloc[0])
                d1_c = pd.Timestamp(cached["date"].iloc[-1])
                if d0_src == d0_c and d1_src == d1_c:
                    return cached
        return super().compute_indicators(df, config)


def _build_fast_snap_cache(universe_ind: Dict[str, pd.DataFrame]) -> Dict[str, Tuple[np.ndarray, ...]]:
    out: Dict[str, Tuple[np.ndarray, ...]] = {}
    for sym, df in universe_ind.items():
        if df is None or df.empty:
            continue
        tc = df["raw_close"].to_numpy(dtype=np.float64) if "raw_close" in df.columns else df["close"].to_numpy(dtype=np.float64)
        out[sym] = (
            df["date"].to_numpy(),
            df["series"].to_numpy(),
            df["close"].to_numpy(dtype=np.float64),
            df["ema100"].to_numpy(dtype=np.float64),
            df["supertrend_dir"].to_numpy(dtype=np.int64),
            df["mom_6m"].to_numpy(dtype=np.float64),
            df["adt50m"].to_numpy(dtype=np.float64),
            df["hist_n"].to_numpy(dtype=np.int64),
            tc,
            df["date"].values,
        )
    return out


def _select_with_held_mask(
    strat: TrendMomentumPITStrategy,
    universe: Dict[str, pd.DataFrame],
    decision_date: pd.Timestamp,
    current_holdings: Dict[str, Any],
    held_keep_fn,
) -> pd.DataFrame:
    """Shared exact candidate selection structure matching TrendMomentumPITStrategy lines 222-291."""
    rows = []
    dec_64 = np.datetime64(decision_date)
    fast = getattr(strat, "_fast_snap_cache", None)
    if fast is not None:
        for sym in universe.keys():
            tup = fast.get(sym)
            if tup is None:
                continue
            dates, ser_a, c_a, ema_a, st_a, mom_a, adt_a, hist_a, tc_a, _ = tup
            n_d = len(dates)
            if n_d == 0:
                continue
            k = int(np.searchsorted(dates, dec_64))
            if k >= n_d or dates[k] != dec_64:
                if sym in current_holdings and k > 0:
                    idx = k - 1
                    if (decision_date - pd.Timestamp(dates[idx])).days > 5:
                        continue
                else:
                    continue
            else:
                idx = k
            rows.append((sym, ser_a[idx], float(c_a[idx]), float(ema_a[idx]), int(st_a[idx]),
                         float(mom_a[idx]), float(adt_a[idx]), int(hist_a[idx]), float(tc_a[idx])))
    else:
        for sym, df in universe.items():
            if df.empty:
                continue
            dates = df["date"].values
            k = int(np.searchsorted(dates, dec_64))
            if k >= len(dates) or dates[k] != dec_64:
                if sym in current_holdings and k > 0:
                    r = df.iloc[k - 1]
                    if (decision_date - pd.to_datetime(r["date"])).days > 5:
                        continue
                else:
                    continue
            else:
                r = df.iloc[k]
            rows.append((
                sym, r["series"], float(r["close"]), float(r["ema100"]), int(r["supertrend_dir"]),
                float(r["mom_6m"]), float(r["adt50m"]), int(r["hist_n"]), nominal_price(r),
            ))
    empty = pd.DataFrame(columns=["symbol", "close", "turnover_50d", "rank"])
    if not rows:
        return empty
    snap = pd.DataFrame(
        rows,
        columns=["symbol", "series", "close", "ema100", "st", "mom", "adt", "hist", "trade_close"],
    ).set_index("symbol")

    is_bear = strat.use_regime and strat.regime_below(decision_date)
    if is_bear:
        new_mask = pd.Series(False, index=snap.index)
    else:
        new_mask = (
            (snap["series"] == "EQ")
            & (snap["adt"] >= MIN_ADT)
            & (snap["trade_close"] >= MIN_PRICE)
            & (snap["hist"] >= MIN_HISTORY)
            & (snap["close"] >= ENTRY_EMA_BUFFER * snap["ema100"])
            & (snap["st"] == 1)
            & snap["mom"].notna()
        )

    is_held = snap.index.isin(list(current_holdings.keys()))
    held_ok = pd.Series(
        [
            bool(held_keep_fn(sym, row)) if bool(ih) else False
            for ih, (sym, row) in zip(is_held, snap.iterrows())
        ],
        index=snap.index,
        dtype=bool,
    )
    sel = snap[new_mask | held_ok].copy()
    if sel.empty:
        return empty

    sel["mom_sort"] = sel["mom"].fillna(-9999.0)
    sel = sel.sort_values(by=["mom_sort", "adt"], ascending=[False, False])
    out = pd.DataFrame({
        "symbol": sel.index,
        "close": sel["trade_close"].values,
        "turnover_50d": sel["adt"].values,
        "rank": np.arange(1, len(sel) + 1),
    }, index=sel.index)
    out.index.name = None
    return out


class Stage3E0NativeStrategy(_CachedIndicatorMixin, TrendMomentumPITStrategy):
    """Exact Champion strategy (E0_NATIVE) with optional verified indicator cache."""

    name = "TREND_MOMENTUM_PIT_E0"

    def select_entry_candidates(
        self,
        universe: Dict[str, pd.DataFrame],
        decision_date: pd.Timestamp,
        current_holdings: Dict[str, Any],
        config: Any,
    ) -> pd.DataFrame:
        return _select_with_held_mask(
            self, universe, decision_date, current_holdings,
            lambda _sym, row: (row["series"] == "EQ") and (row["close"] >= row["ema100"]) and (row["close"] > 0),
        )


class Stage3E1TwoCloseStrategy(_CachedIndicatorMixin, TrendMomentumPITStrategy):
    """Challenger E1: Exit ONLY on 2 consecutive completed exchange-session closes < EMA100 inside holding period."""

    name = "TREND_MOMENTUM_PIT_E1_TWO_CLOSE"

    def __init__(self, *args, exchange_timeline: Optional[Sequence[pd.Timestamp]] = None, **kwargs):
        super().__init__(*args, **kwargs)
        self._exchange_timeline: List[pd.Timestamp] = []
        self._ex_date_to_idx: Dict[pd.Timestamp, int] = {}
        if exchange_timeline is not None:
            self.set_exchange_timeline(exchange_timeline)

    def set_exchange_timeline(self, timeline: Sequence[pd.Timestamp]) -> None:
        ts = sorted({pd.Timestamp(d) for d in timeline})
        self._exchange_timeline = ts
        self._ex_date_to_idx = {d: i for i, d in enumerate(ts)}

    def get_rebalance_schedule(
        self,
        timeline: List[pd.Timestamp],
        eval_start: pd.Timestamp,
        eval_end: pd.Timestamp,
        config: Optional[Any] = None,
    ) -> Dict[pd.Timestamp, pd.Timestamp]:
        self.set_exchange_timeline(timeline)
        return super().get_rebalance_schedule(timeline, eval_start, eval_end, config)

    def _is_e1_two_close_confirmed(
        self,
        df: Optional[pd.DataFrame],
        decision_date: pd.Timestamp,
        entry_date: pd.Timestamp,
    ) -> bool:
        if not self._ex_date_to_idx:
            raise RuntimeError("Stage3E1TwoCloseStrategy requires authoritative exchange_timeline before evaluation")
        if df is None or df.empty:
            return False
        dec_ts = pd.Timestamp(decision_date)
        ent_ts = pd.Timestamp(entry_date)
        if dec_ts <= ent_ts:
            # Cannot have 2 holding-period sessions strictly after or including entry_date when only 1 session (entry_date itself) has occurred
            if dec_ts < ent_ts:
                return False
            return False
        g_curr = self._ex_date_to_idx.get(dec_ts)
        if g_curr is None or g_curr == 0:
            return False
        prev_ex_ts = self._exchange_timeline[g_curr - 1]
        if prev_ex_ts < ent_ts:
            # First observation must belong to actual holding period [entry_date .. t]
            return False

        dates = df["date"].values
        k = int(np.searchsorted(dates, np.datetime64(dec_ts)))
        if k >= len(dates) or pd.Timestamp(dates[k]) != dec_ts:
            return False
        if k == 0 or pd.Timestamp(dates[k - 1]) != prev_ex_ts:
            # Missing intermediate exchange session breaks consecutive-session confirmation
            return False

        c_curr = float(df["close"].iloc[k])
        ema_curr = float(df["ema100"].iloc[k])
        c_prev = float(df["close"].iloc[k - 1])
        ema_prev = float(df["ema100"].iloc[k - 1])
        if not (np.isfinite(c_curr) and np.isfinite(ema_curr) and np.isfinite(c_prev) and np.isfinite(ema_prev)):
            return False
        return (c_curr < ema_curr) and (c_prev < ema_prev)

    def evaluate_daily_exits(
        self,
        universe: Dict[str, pd.DataFrame],
        decision_date: pd.Timestamp,
        open_positions: Dict[str, Any],
        config: Any,
    ) -> Dict[str, str]:
        exits: Dict[str, str] = {}
        dec_ts = pd.Timestamp(decision_date)
        for sym in sorted(open_positions):
            pos = open_positions[sym]
            ent_ts = pd.Timestamp(pos["entry_date"])
            if self._is_e1_two_close_confirmed(universe.get(sym), dec_ts, ent_ts):
                exits[sym] = "STRUCTURAL_EMA100_2CLOSE"
        return exits

    def select_entry_candidates(
        self,
        universe: Dict[str, pd.DataFrame],
        decision_date: pd.Timestamp,
        current_holdings: Dict[str, Any],
        config: Any,
    ) -> pd.DataFrame:
        dec_ts = pd.Timestamp(decision_date)

        def _e1_hold(sym: str, row: pd.Series) -> bool:
            if row["series"] != "EQ" or row["close"] <= 0:
                return False
            ent_ts = pd.Timestamp(current_holdings[sym]["entry_date"])
            return not self._is_e1_two_close_confirmed(universe.get(sym), dec_ts, ent_ts)

        return _select_with_held_mask(self, universe, decision_date, current_holdings, _e1_hold)


class Stage3E2ThreePctStrategy(_CachedIndicatorMixin, TrendMomentumPITStrategy):
    """Challenger E2: Exit only on strict close < 0.97 * EMA100 (daily + monthly HoldFix)."""

    name = "TREND_MOMENTUM_PIT_E2_THREE_PCT"

    def evaluate_daily_exits(
        self,
        universe: Dict[str, pd.DataFrame],
        decision_date: pd.Timestamp,
        open_positions: Dict[str, Any],
        config: Any,
    ) -> Dict[str, str]:
        exits: Dict[str, str] = {}
        for sym in sorted(open_positions):
            df = universe.get(sym)
            if df is None or df.empty:
                continue
            sub = df.loc[df["date"] == decision_date]
            if sub.empty:
                continue
            bar = sub.iloc[0]
            ema = float(bar["ema100"])
            if np.isfinite(ema) and float(bar["close"]) < E2_EXIT_EMA_MULT * ema:
                exits[sym] = "STRUCTURAL_EMA97"
        return exits

    def select_entry_candidates(
        self,
        universe: Dict[str, pd.DataFrame],
        decision_date: pd.Timestamp,
        current_holdings: Dict[str, Any],
        config: Any,
    ) -> pd.DataFrame:
        def _e2_hold(_sym: str, row: pd.Series) -> bool:
            return (row["series"] == "EQ") and (row["close"] > 0) and (row["close"] >= E2_EXIT_EMA_MULT * row["ema100"])

        return _select_with_held_mask(self, universe, decision_date, current_holdings, _e2_hold)


def _simulate_single_entry_to_endpoint(
    sym: str,
    df_s: pd.DataFrame,
    d_sig: pd.Timestamp,
    d_end: pd.Timestamp,
    exchange_dates: Sequence[pd.Timestamp],
    ex_to_idx: Dict[pd.Timestamp, int],
    rebal_dec_dates: Set[pd.Timestamp],
    strategy: TrendMomentumPITStrategy,
    config: BacktestConfig,
    alloc_budget: float,
    miss_policy: str = "write_off",
) -> Dict[str, Any]:
    """Execute one BUY on d_sig+1 open and track with exact engine rules until E0 exit or d_end mark."""
    g_sig = ex_to_idx.get(pd.Timestamp(d_sig))
    if g_sig is None or g_sig + 1 >= len(exchange_dates):
        return {"exec_status": "PANEL_END", "ret_pct": np.nan, "end_status": "CENSORED"}
    d_ent = pd.Timestamp(exchange_dates[g_sig + 1])
    if d_ent > pd.Timestamp(d_end):
        return {"exec_status": "BEYOND_END", "ret_pct": 0.0, "end_status": "CASH_WAIT"}

    dates = df_s["date"].to_numpy()
    k_sig = int(np.searchsorted(dates, np.datetime64(d_sig)))
    k_ent = int(np.searchsorted(dates, np.datetime64(d_ent)))
    if k_sig >= len(dates) or pd.Timestamp(dates[k_sig]) != pd.Timestamp(d_sig):
        return {"exec_status": "MISSING_SIG_BAR", "ret_pct": 0.0, "end_status": "SKIPPED_CASH"}
    if k_ent >= len(dates) or pd.Timestamp(dates[k_ent]) != d_ent:
        return {"exec_status": "SKIPPED_MISSING_OPEN_BAR", "ret_pct": 0.0, "end_status": "SKIPPED_CASH"}

    sig_row = df_s.iloc[k_sig]
    ent_row = df_s.iloc[k_ent]
    if str(ent_row["series"]) != "EQ":
        return {"exec_status": "SKIPPED_NON_EQ_OPEN", "ret_pct": 0.0, "end_status": "SKIPPED_CASH"}

    bar_ent = execution_bar(ent_row)
    actual_open = float(bar_ent["open"])
    p_sig_close = nominal_price(sig_row)
    sig_ratio = adjustment_factor(ent_row) / adjustment_factor(sig_row)
    limit_cap = (p_sig_close / sig_ratio) * (1.0 + config.limit_cap_pct)
    if actual_open > limit_cap:
        return {"exec_status": "SKIPPED_GAP_GT_2PCT", "ret_pct": 0.0, "end_status": "SKIPPED_CASH"}

    prev_c = previous_close(df_s.iloc[k_ent - 1], ent_row) if k_ent > 0 else actual_open
    if config.enforce_upper_circuit_rejection and is_locked_up(
        actual_open, float(bar_ent["high"]), float(bar_ent["low"]), float(bar_ent["close"]), prev_c
    ):
        return {"exec_status": "SKIPPED_UPPER_CIRCUIT", "ret_pct": 0.0, "end_status": "SKIPPED_CASH"}

    max_vol_val = float(sig_row.get("adt50m", np.inf)) * config.max_volume_participation_pct
    alloc = min(float(alloc_budget), max_vol_val) if np.isfinite(max_vol_val) and max_vol_val > 0 else float(alloc_budget)
    buf_mult = 1.0 + config.fees_buffer_pct
    raw_sh = int(alloc // (actual_open * buf_mult))
    est_fill = actual_open * (1.0 + strategy.slippage_pct_for(sym, bar_ent, actual_open, max(raw_sh, 1), "BUY"))
    shares = int(alloc // (est_fill * buf_mult))
    if shares <= 0:
        return {"exec_status": "SKIPPED_UNAFFORDABLE", "ret_pct": 0.0, "end_status": "SKIPPED_CASH"}

    fill_px = actual_open * (1.0 + strategy.slippage_pct_for(sym, bar_ent, actual_open, shares, "BUY"))
    buy_fees = calc_buy_fees_exact(shares * fill_px, d_ent, config)
    outlay = shares * fill_px + buy_fees["total"]
    if outlay > alloc * 1.05 or shares * fill_px < 0.25 * float(alloc_budget):
        # Scale down 1 share if tiny fee overrun or check min 25% allocation threshold cleanly
        while outlay > alloc * 1.05 and shares > 0:
            shares -= 1
            if shares <= 0:
                break
            fill_px = actual_open * (1.0 + strategy.slippage_pct_for(sym, bar_ent, actual_open, shares, "BUY"))
            buy_fees = calc_buy_fees_exact(shares * fill_px, d_ent, config)
            outlay = shares * fill_px + buy_fees["total"]
        if shares <= 0 or shares * fill_px < 0.25 * float(alloc_budget):
            return {"exec_status": "SKIPPED_UNAFFORDABLE", "ret_pct": 0.0, "end_status": "SKIPPED_CASH"}

    pos = {
        "symbol": sym,
        "shares": shares,
        "entry_date": d_ent,
        "entry_raw_price": actual_open,
        "entry_fill_price": fill_px,
        "total_entry_outlay": outlay,
        "buy_fees": buy_fees,
        "price_adjustment_factor": adjustment_factor(ent_row),
        "tax_lots": [{"shares": shares, "entry_date": d_ent, "outlay": outlay, "buy_stt": buy_fees["stt"]}],
    }

    queued_exit: Optional[str] = None
    pending_circuit = False
    max_sym_dt = pd.Timestamp(df_s["date"].max())
    sym_date_map = {pd.Timestamp(d): i for i, d in enumerate(df_s["date"])}
    g_end = min(ex_to_idx[pd.Timestamp(d_end)], len(exchange_dates) - 1)
    last_known = ent_row
    unver_ca_flag = False
    peak_eq = outlay
    max_dd = 0.0

    for g in range(g_sig + 1, g_end + 1):
        d_curr = pd.Timestamp(exchange_dates[g])
        is_after = d_curr > d_ent
        k = sym_date_map.get(d_curr)
        if k is None:
            if d_curr > max_sym_dt:
                if miss_policy == "last_close":
                    raw_px = nominal_price(last_known)
                    f_sell = raw_px * (1.0 - strategy.slippage_pct_for(sym, last_known, raw_px, pos["shares"], "SELL_DELIST"))
                    sell_f = calc_sell_fees_exact(pos["shares"] * f_sell, d_curr, config)
                    proc = pos["shares"] * f_sell - sell_f["total"]
                else:
                    proc = 0.0
                ret_pct = (proc / outlay - 1.0) * 100.0
                return {
                    "exec_status": "FILLED", "ret_pct": ret_pct, "end_status": f"ENDED_{miss_policy.upper()}",
                    "exit_date": d_curr, "max_dd_pct": max_dd, "unver_ca": unver_ca_flag,
                }
            continue

        row = df_s.iloc[k]
        last_known = row
        if is_after:
            ev = apply_share_action(pos, row, d_curr, "floor_no_cash", "accept_factor")
            if ev is not None and not bool(row.get("share_action_verified", True)):
                unver_ca_flag = True

        bar = execution_bar(row)
        prev_r = df_s.iloc[k - 1] if k > 0 else row
        prev_px = previous_close(prev_r, row) if k > 0 else float(bar["close"])

        if is_after and (pending_circuit or queued_exit is not None):
            if config.enforce_lower_circuit_deferral and is_locked_down(bar["open"], bar["high"], bar["low"], bar["close"], prev_px):
                pending_circuit = True
            else:
                raw_px = float(bar["open"])
                f_sell = raw_px * (1.0 - strategy.slippage_pct_for(sym, bar, raw_px, pos["shares"], "SELL"))
                sell_f = calc_sell_fees_exact(pos["shares"] * f_sell, d_curr, config)
                proc = pos["shares"] * f_sell - sell_f["total"]
                ret_pct = (proc / outlay - 1.0) * 100.0
                return {
                    "exec_status": "FILLED", "ret_pct": ret_pct,
                    "end_status": f"{queued_exit}_UNLOCKED" if pending_circuit else str(queued_exit),
                    "exit_date": d_curr, "max_dd_pct": max_dd, "unver_ca": unver_ca_flag,
                }

        eq_curr = pos["shares"] * nominal_price(row)
        if eq_curr > peak_eq:
            peak_eq = eq_curr
        if peak_eq > 0:
            dd_curr = (eq_curr / peak_eq - 1.0) * 100.0
            if dd_curr < max_dd:
                max_dd = dd_curr

        if not pending_circuit and queued_exit is None:
            ema_v = float(row["ema100"])
            if np.isfinite(ema_v) and float(row["close"]) < ema_v:
                queued_exit = "STRUCTURAL_EMA100"
            elif d_curr in rebal_dec_dates and str(row["series"]) != "EQ":
                queued_exit = "REBALANCE_DROP"

    mtm_val = pos["shares"] * nominal_price(last_known)
    ret_pct = (mtm_val / outlay - 1.0) * 100.0
    return {
        "exec_status": "FILLED", "ret_pct": ret_pct, "end_status": "MTM_AT_COMMON_END",
        "exit_date": pd.Timestamp(exchange_dates[g_end]), "max_dd_pct": max_dd, "unver_ca": unver_ca_flag,
    }


def qualify_e3_paired(
    re_events: pd.DataFrame,
    universe_ind: Dict[str, pd.DataFrame],
    exchange_dates: Sequence[pd.Timestamp],
    strategy: TrendMomentumPITStrategy,
    config: BacktestConfig,
    era_label: str,
    eval_end_date: pd.Timestamp,
    sched_top15_map: Dict[pd.Timestamp, Set[str]],
    target_alloc_map: Dict[pd.Timestamp, float],
    horizon_sessions: int = 252,
    miss_policy: str = "write_off",
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Section 7 paired E3 qualification vs native scheduled re-entry / cash wait through a common endpoint."""
    ex_ts = sorted({pd.Timestamp(d) for d in exchange_dates if pd.Timestamp(d) <= pd.Timestamp(eval_end_date)})
    ex_to_idx = {d: i for i, d in enumerate(ex_ts)}
    all_u_dts = sorted({pd.Timestamp(d) for df in universe_ind.values() if not df.empty for d in df["date"]})
    sched_map = strategy.get_rebalance_schedule(all_u_dts, ex_ts[0], pd.Timestamp(eval_end_date), config)
    rebal_dec_dates = set(sched_map.values())

    rows: List[Dict[str, Any]] = []
    for _, ev in re_events.iterrows():
        sym = str(ev["symbol"])
        d_tech = pd.to_datetime(ev.get("d_re_tech"))
        d_sched = pd.to_datetime(ev.get("d_re_sched"))
        vacant = float(ev.get("vacant_slots_at_d_re_tech", 0.0))
        is_sooner = bool(ev.get("accel_available_sooner", False))
        # Also catch rows where d_re_tech occurred cleanly with vacant slot even if no d_re_sched occurred before panel end!
        no_sched_in_era = pd.notna(d_tech) and pd.isna(d_sched) and (vacant > 0)
        if not ((is_sooner and vacant > 0) or no_sched_in_era):
            continue

        df_s = universe_ind.get(sym)
        if df_s is None or df_s.empty or pd.isna(d_tech) or pd.Timestamp(d_tech) not in ex_to_idx:
            continue
        d_tech_ts = pd.Timestamp(d_tech)
        g_tech = ex_to_idx[d_tech_ts]
        g_ent = g_tech + 1
        g_common_end = g_ent + horizon_sessions - 1
        if g_ent >= len(ex_ts) or g_common_end >= len(ex_ts):
            rows.append({
                "era": era_label, "symbol": sym, "exit_date": ev["exit_date"],
                "d_re_tech": d_tech_ts, "d_re_sched": d_sched,
                "vacant_slots": vacant, "horizon_status": "RIGHT_CENSORED_NEAR_END",
                "e3_exec_status": "CENSORED", "e3_ret_pct": np.nan,
                "native_counterfactual_type": "CENSORED", "native_sched_ret_pct": np.nan,
                "native_rankgated_ret_pct": np.nan, "paired_delta_vs_cash_or_sched_pct": np.nan,
                "paired_delta_vs_rankgated_pct": np.nan, "e3_max_dd_pct": np.nan,
            })
            continue

        d_common_end = ex_ts[g_common_end]
        alloc_e3 = float(target_alloc_map.get(d_tech_ts, float(config.initial_capital) / float(config.portfolio_size)))

        res_e3 = _simulate_single_entry_to_endpoint(
            sym=sym, df_s=df_s, d_sig=d_tech_ts, d_end=d_common_end,
            exchange_dates=ex_ts, ex_to_idx=ex_to_idx, rebal_dec_dates=rebal_dec_dates,
            strategy=strategy, config=config, alloc_budget=alloc_e3, miss_policy=miss_policy,
        )

        # Native Leg B1: waits in 0% cash until d_re_sched; enters on d_re_sched+1 if d_re_sched < d_common_end and executable
        d_sched_ts = pd.Timestamp(d_sched) if pd.notna(d_sched) else pd.NaT
        sched_exec_valid = pd.notna(d_sched_ts) and (d_sched_ts in ex_to_idx) and (ex_to_idx[d_sched_ts] + 1 <= g_common_end)
        if sched_exec_valid:
            alloc_sched = float(target_alloc_map.get(d_sched_ts, alloc_e3))
            res_nat = _simulate_single_entry_to_endpoint(
                sym=sym, df_s=df_s, d_sig=d_sched_ts, d_end=d_common_end,
                exchange_dates=ex_ts, ex_to_idx=ex_to_idx, rebal_dec_dates=rebal_dec_dates,
                strategy=strategy, config=config, alloc_budget=alloc_sched, miss_policy=miss_policy,
            )
            nat_type = f"SCHED_{res_nat['exec_status']}" if res_nat["exec_status"] == "FILLED" else "CASH_WAIT_SCHED_FAIL"
            nat_sym_ret = float(res_nat["ret_pct"])
            in_nat_top15 = sym in sched_top15_map.get(d_sched_ts, set()) or bool(ev.get("actual_reentered", False))
            nat_rankgated_ret = nat_sym_ret if in_nat_top15 else 0.0
        else:
            nat_type = "CASH_WAIT"
            nat_sym_ret = 0.0
            nat_rankgated_ret = 0.0

        rows.append({
            "era": era_label,
            "symbol": sym,
            "exit_date": ev["exit_date"],
            "d_re_tech": d_tech_ts,
            "d_re_sched": d_sched_ts,
            "vacant_slots": vacant,
            "horizon_status": f"OBSERVED_{horizon_sessions}D",
            "e3_exec_status": res_e3["exec_status"],
            "e3_end_status": res_e3.get("end_status", "NA"),
            "e3_ret_pct": round(float(res_e3["ret_pct"]), 4) if pd.notna(res_e3["ret_pct"]) else np.nan,
            "native_counterfactual_type": nat_type,
            "native_sched_ret_pct": round(nat_sym_ret, 4),
            "native_rankgated_ret_pct": round(nat_rankgated_ret, 4),
            "paired_delta_vs_cash_or_sched_pct": round(float(res_e3["ret_pct"]) - nat_sym_ret, 4),
            "paired_delta_vs_rankgated_pct": round(float(res_e3["ret_pct"]) - nat_rankgated_ret, 4),
            "e3_max_dd_pct": round(float(res_e3.get("max_dd_pct", np.nan)), 2) if pd.notna(res_e3.get("max_dd_pct", np.nan)) else np.nan,
            "unver_ca": bool(res_e3.get("unver_ca", False)),
        })

    df_out = pd.DataFrame(rows)
    if df_out.empty:
        return df_out, {"era": era_label, "total_opps": 0, "obs_n": 0, "censored_n": 0}

    obs = df_out[df_out["horizon_status"] == f"OBSERVED_{horizon_sessions}D"].copy()
    cens = df_out[df_out["horizon_status"] == "RIGHT_CENSORED_NEAR_END"]
    d_sym = obs["paired_delta_vs_cash_or_sched_pct"].dropna()
    d_rk = obs["paired_delta_vs_rankgated_pct"].dropna()
    ex3_sym = d_sym.sort_values(ascending=False).iloc[3:] if len(d_sym) > 3 else pd.Series(dtype=float)
    ex3_rk = d_rk.sort_values(ascending=False).iloc[3:] if len(d_rk) > 3 else pd.Series(dtype=float)

    summary = {
        "era": era_label,
        "miss_policy": miss_policy,
        "total_opps": int(len(df_out)),
        "obs_n": int(len(obs)),
        "censored_n": int(len(cens)),
        "e3_filled_n": int((obs["e3_exec_status"] == "FILLED").sum()),
        "e3_exec_skip_n": int((obs["e3_exec_status"] != "FILLED").sum()),
        "native_cash_wait_n": int(obs["native_counterfactual_type"].str.startswith("CASH_WAIT").sum()),
        "e3_mean_ret_pct": round(float(obs["e3_ret_pct"].mean()), 2) if len(obs) else np.nan,
        "native_sched_mean_ret_pct": round(float(obs["native_sched_ret_pct"].mean()), 2) if len(obs) else np.nan,
        "paired_delta_sym_mean_pct": round(float(d_sym.mean()), 2) if len(d_sym) else np.nan,
        "paired_delta_sym_med_pct": round(float(d_sym.median()), 2) if len(d_sym) else np.nan,
        "paired_delta_sym_ex_top3_pct": round(float(ex3_sym.mean()), 2) if len(ex3_sym) else np.nan,
        "paired_delta_sym_pos_pct": round(float((d_sym > 0).mean() * 100.0), 1) if len(d_sym) else np.nan,
        "paired_delta_sym_p10_pct": round(float(np.percentile(d_sym, 10)), 2) if len(d_sym) else np.nan,
        "paired_delta_rankgated_mean_pct": round(float(d_rk.mean()), 2) if len(d_rk) else np.nan,
        "paired_delta_rankgated_ex_top3_pct": round(float(ex3_rk.mean()), 2) if len(ex3_rk) else np.nan,
    }
    return df_out, summary
