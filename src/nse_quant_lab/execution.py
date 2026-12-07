"""
execution.py -- Indian Equity Market Circuit, Tick-Size & Limit Execution Rules
==============================================================================
Shared between BacktestEngine and PaperTradingManager so backtest and live/paper
simulation never drift on NSE tick sizes, Pre-Open / DAY-limit fills, or PrevClose sizing.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
import math
from typing import Optional, Tuple

VALID_EXECUTION_MODES = ("open_only", "day_limit")
VALID_SIZING_BASES = ("open", "prev_close")

# NSE Capital Market equity tick brackets (Circular NSE/CMTR/67133, effective 2025-04-15)
_NSE_TICK_BRACKETS = (
    (250.0, 0.01),
    (1000.0, 0.05),
    (5000.0, 0.10),
    (10000.0, 0.50),
    (20000.0, 1.00),
)
_NSE_MAX_TICK = 5.00


def nse_tick_size(price: float) -> float:
    """Return official NSE equity tick size in Rs for ``price``.

    Note: `< 250` -> 0.01; `250..1000` -> 0.05; `>1000..5000` -> 0.10;
    `>5000..10000` -> 0.50; `>10000..20000` -> 1.00; `>20000` -> 5.00.
    """
    p = float(price)
    if not math.isfinite(p) or p <= 0.0:
        raise ValueError(f"price must be finite and positive, got {price!r}")
    if p < 250.0:
        return 0.01
    for ceiling, tick in _NSE_TICK_BRACKETS[1:]:
        if p <= ceiling:
            return tick
    return _NSE_MAX_TICK


def round_to_nse_tick(price: float, direction: str = "nearest") -> float:
    """Round ``price`` to a valid NSE equity tick bracket.

    Uses Decimal arithmetic to avoid IEEE-754 floor/ceil artifacts at exact multiples.
    """
    p = float(price)
    if not math.isfinite(p) or p <= 0.0:
        raise ValueError(f"price must be finite and positive, got {price!r}")
    rounding_map = {
        "down": ROUND_FLOOR,
        "up": ROUND_CEILING,
        "nearest": ROUND_HALF_UP,
    }
    if direction not in rounding_map:
        raise ValueError(f"direction must be one of ('down', 'up', 'nearest'), got {direction!r}")

    tick_float = nse_tick_size(p)
    tick = Decimal(str(tick_float))
    d_price = Decimal(repr(p))
    steps = (d_price / tick).to_integral_value(rounding=rounding_map[direction])
    rounded = float(steps * tick)
    # Guard against rounding down to 0 on tiny positive inputs
    if rounded <= 0.0:
        rounded = tick_float
    # Verify bracket consistency if rounding crossed down across a bracket edge (e.g. 250.00 -> 250.00)
    return round(rounded, 2)


def resolve_buy_limit_fill(
    open_px: float,
    low_px: Optional[float],
    limit_px: float,
    execution_mode: str = "open_only",
) -> Tuple[Optional[float], str]:
    """Resolve raw execution price and fill tag for a BUY limit order at ``limit_px``.

    Returns ``(raw_fill_price, fill_tag)`` where ``raw_fill_price`` is None if unfilled.
    """
    if execution_mode not in VALID_EXECUTION_MODES:
        raise ValueError(f"execution_mode must be one of {VALID_EXECUTION_MODES}, got {execution_mode!r}")
    o = float(open_px)
    lim = float(limit_px)
    if not (math.isfinite(o) and o > 0.0 and math.isfinite(lim) and lim > 0.0):
        return None, "SKIPPED_INVALID_PRICE"

    if execution_mode == "open_only":
        if o <= lim:
            return o, "FILLED_OPEN"
        return None, "SKIPPED_GAP_LIMIT_EXCEEDED"

    # execution_mode == "day_limit": Pre-Open equilibrium fill if Open <= Cap, else intraday fade to Cap
    if o <= lim:
        return o, "PREOPEN_FILL"
    if low_px is not None and math.isfinite(float(low_px)) and float(low_px) > 0.0 and float(low_px) <= lim:
        return lim, "INTRADAY_FADE_FILL"
    return None, "SKIPPED_LOW_ABOVE_CAP"


def calc_prev_close_buy_shares(
    slot_budget: float,
    prev_close: float,
    limit_px: float,
    amo_cash_reserve_pct: float = 0.0,
    fees_buffer_pct: float = 0.002,
    check_limit_affordability: bool = False,
) -> int:
    """Compute integer equity shares sized strictly off T-1 ``prev_close``.

    Used for night-before AMOs so live quantities are deterministic prior to T Open.
    """
    budget = float(slot_budget) * max(0.0, 1.0 - float(amo_cash_reserve_pct))
    px = float(prev_close)
    lim = float(limit_px)
    if not (math.isfinite(budget) and budget > 0.0 and math.isfinite(px) and px > 0.0):
        return 0
    denom_px = max(px, lim) if (check_limit_affordability and math.isfinite(lim) and lim > 0.0) else px
    denom = denom_px * (1.0 + max(0.0, float(fees_buffer_pct)))
    if denom <= 0.0:
        return 0
    return max(0, int(budget // denom))


def is_locked_down(open_px: float, high_px: float, low_px: float, close_px: float, prev_close: float) -> bool:
    """
    Checks if bar is locked limit-down (Lower Circuit).
    Conditions:
    1. Price drop from prev_close must meet or exceed minimum exchange circuit threshold (4.8%).
    2. Entire bar traded at single price: Open == High == Low == Close OR opened at low with negligible range.
    """
    if open_px <= 0 or prev_close <= 0:
        return False
    pct_down = (prev_close - close_px) / prev_close
    if pct_down < 0.048:
        return False
    is_flat_bar = (open_px == high_px == low_px == close_px)
    is_open_low_lock = (open_px == low_px and abs(high_px - low_px) / prev_close < 0.001)
    return is_flat_bar or is_open_low_lock


def is_locked_up(open_px: float, high_px: float, low_px: float, close_px: float, prev_close: float) -> bool:
    """
    Checks if bar is locked limit-up (Upper Circuit).
    Conditions:
    1. Price rise from prev_close must meet or exceed minimum exchange circuit threshold (4.8%).
    2. Entire bar traded at single price: Open == High == Low == Close OR opened at high with negligible range.
    """
    if open_px <= 0 or prev_close <= 0:
        return False
    pct_up = (close_px - prev_close) / prev_close
    if pct_up < 0.048:
        return False
    is_flat_bar = (open_px == high_px == low_px == close_px)
    is_open_high_lock = (open_px == high_px and abs(high_px - low_px) / prev_close < 0.001)
    return is_flat_bar or is_open_high_lock
