"""Detector-independent adapter for the frozen Stage A fixed-R trade simulator.

The historical `swing_stage_a.py` source is intentionally unchanged because its
SHA-256 is pinned in the completed Stage A manifest. The fixed-R core was
extracted from its execution functions, and parity tests guard that copy.
Callers may supply *any* causal signal with a pre-entry adjusted structural stop;
no chart detector is imported or run.
This is an independent-trade research helper, not portfolio or live execution.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class FixedRSignal:
    symbol: str
    signal_date: pd.Timestamp
    stop_adjusted: float


def prepare_execution_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Add lagged cost inputs to one symbol's adjusted/nominal execution panel."""
    required = {"symbol", "date", "series", "open", "high", "low", "close",
                "raw_open", "raw_high", "raw_low", "raw_close", "turnover",
                "price_adjustment_factor"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"Missing execution columns: {sorted(missing)}")
    if frame.empty or frame.symbol.nunique() != 1:
        raise ValueError("Execution frame must contain exactly one nonempty symbol")
    d = frame.sort_values("date").reset_index(drop=True).copy()
    if d.date.duplicated().any():
        raise ValueError("Duplicate symbol/session dates")
    d["adt_prev"] = d.turnover.rolling(50, min_periods=50).median().shift(1)
    d["sig_prev"] = d.close.pct_change().rolling(20, min_periods=10).std().shift(1)
    return d


def build_exchange_timeline(exchange_dates: Iterable[pd.Timestamp]) -> dict:
    """Use the market's complete session calendar, not a held symbol's dates."""
    dates = sorted({pd.Timestamp(x) for x in exchange_dates})
    if not dates:
        raise ValueError("Exchange timeline is empty")
    timeline = {"dates": dates}
    timeline.update({day: (i, dates[i + 1] if i + 1 < len(dates) else pd.NaT)
                     for i, day in enumerate(dates)})
    return timeline


def _is_explicitly_verified(val: Any) -> bool:
    """Return True only for literal boolean True; reject False, NaN, None, pd.NA."""
    if val is None or pd.isna(val):
        return False
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    return False


def _execution_semantics(entry: dict) -> dict:
    return {
        "scope": "research_only_independent_trade",
        "fill_model": "modeled_opening_print_plus_lagged_tiered_slippage",
        "executable_order_certified": False,
        "retrospective_entry_locked_proxy": entry.get("retrospective_entry_locked"),
    }


def evaluate_fixed_r_signal(
    frame: pd.DataFrame,
    signal: FixedRSignal,
    exchange_timeline: dict,
    strategy: Any,
    config: Any,
    reward_multiple: int,
) -> dict:
    """Attempt once at next open, then apply frozen 2R/3R stop-first rules.

    `strategy` supplies the production slippage hook; `config` supplies dated
    Indian fees and the frozen 2% opening gap cap. The underlying historical
    simulator fixes ₹20,000 intended notional, 8% maximum stop distance, and
    40 exchange sessions. Results reflect modeled opening fillability, not
    certified live executable order-book fills or portfolio account returns.
    Corporate actions require explicit boolean verification (`True`).
    """
    if reward_multiple not in (2, 3):
        raise ValueError("Frozen simulator supports exactly 2R or 3R")
    if not np.isfinite(signal.stop_adjusted) or signal.stop_adjusted <= 0:
        raise ValueError("Structural stop must be positive and finite")
    d = prepare_execution_frame(frame)
    if str(d.symbol.iloc[0]) != signal.symbol:
        raise ValueError("Signal symbol differs from execution frame")
    day = pd.Timestamp(signal.signal_date)
    matches = np.flatnonzero(d.date.to_numpy() == np.datetime64(day))
    if len(matches) != 1:
        raise ValueError("Signal date must identify one bar in the symbol frame")
    rec = {"symbol": signal.symbol, "signal_i": int(matches[0]),
           "signal_date": day, "stop_adjusted": float(signal.stop_adjusted)}
    # Import only detector-independent execution functions.
    if __package__:
        from .fixed_r_core import attempt_entry, simulate
    else:
        from fixed_r_core import attempt_entry, simulate

    entry = attempt_entry(d, rec, exchange_timeline, strategy, config)
    semantics = _execution_semantics(entry)
    if entry.get("status") == "FILLED":
        signal_factor = float(d.price_adjustment_factor.iloc[int(matches[0])])
        entry_factor = float(entry["entry_factor"])
        if not (np.isfinite(signal_factor) and np.isfinite(entry_factor)):
            return {"signal": signal, "entry": entry, "execution_semantics": semantics,
                    "outcome": {"status": "UNVERIFIED_ACTION", "candidate_entry_date": entry["entry_date"]}}
        if not np.isclose(signal_factor, entry_factor, rtol=1e-8):
            entry_verified = (
                "share_action_verified" in d.columns
                and _is_explicitly_verified(d.share_action_verified.iloc[int(entry["entry_i"])])
            )
            if not entry_verified:
                return {"signal": signal, "entry": entry, "execution_semantics": semantics,
                        "outcome": {"status": "UNVERIFIED_ACTION", "candidate_entry_date": entry["entry_date"]}}
    outcome = simulate(d, entry, reward_multiple, exchange_timeline, strategy, config)
    if outcome.get("status") == "FILLED":
        start, end = int(entry["entry_i"]), int(np.flatnonzero(d.date.to_numpy() ==
            np.datetime64(outcome["exit_date"]))[0])
        factors = d.price_adjustment_factor.iloc[start:end + 1].to_numpy(float)
        if not np.all(np.isfinite(factors)):
            outcome = {"status": "UNVERIFIED_ACTION", "candidate_exit_date": outcome["exit_date"]}
        else:
            transitions = np.flatnonzero(~np.isclose(factors[1:], factors[:-1], rtol=1e-8)) + 1
            if len(transitions):
                if "share_action_verified" not in d.columns:
                    outcome = {"status": "UNVERIFIED_ACTION", "candidate_exit_date": outcome["exit_date"]}
                else:
                    ver_slice = d.share_action_verified.iloc[start:end + 1]
                    if not all(_is_explicitly_verified(ver_slice.iloc[int(idx)]) for idx in transitions):
                        outcome = {"status": "UNVERIFIED_ACTION", "candidate_exit_date": outcome["exit_date"]}
                    elif outcome.get("fractional_entitlement"):
                        outcome = {"status": "FRACTIONAL_ENTITLEMENT", "candidate_exit_date": outcome["exit_date"]}
    return {"signal": signal, "entry": entry, "outcome": outcome, "execution_semantics": semantics}
