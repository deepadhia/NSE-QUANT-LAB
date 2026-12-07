"""
models.py -- Unified Schema Models for Backtest, Paper Trading & Real Execution
"""

from __future__ import annotations
from dataclasses import dataclass, asdict, field
from typing import Optional, Dict, Any, List
from datetime import datetime, timezone


@dataclass
class OrderModel:
    order_id: str
    strategy_id: str
    mode: str                           # "paper", "real", "backtest"
    symbol: str
    action: str                         # "BUY", "SELL"
    shares: int
    price: float
    order_type: str                     # "ENTRY_AT_OPEN", "EXIT_AT_OPEN"
    status: str                         # "PENDING_OPEN", "FILLED", "DEFERRED_LOWER_CIRCUIT", "SKIPPED_GAP_LIMIT_EXCEEDED", "REJECTED_INSUFFICIENT_CASH"
    reason: str
    signal_date: str                    # YYYY-MM-DD
    execution_date: Optional[str] = None
    deferral_days: int = 0
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExecutionModel:
    exec_id: str
    order_id: str
    strategy_id: str
    mode: str                           # "paper", "real", "backtest"
    symbol: str
    action: str                         # "BUY", "SELL"
    shares: int
    raw_price: float
    fill_price: float
    gross_val: float
    net_cash: float
    fees: float
    slippage: float
    raw_fill_price: Optional[float] = None
    fill_type: Optional[str] = None     # "PREOPEN_FILL", "INTRADAY_FADE_FILL", "FILLED_OPEN", "EXIT_AT_OPEN"
    slippage_bps: Optional[float] = None
    slippage_cost: Optional[float] = None
    fees_breakdown: Optional[Dict[str, float]] = None
    executed_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    session_date: Optional[str] = None   # actual fill session; survives a later-day restart

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PositionModel:
    strategy_id: str
    mode: str                           # "paper", "real"
    symbol: str
    shares: int
    entry_price: float
    entry_fill_price: float
    entry_date: str
    entry_outlay: float
    entry_fees: float
    last_close: float
    market_value: float
    unrealized_pnl: float
    days_held: int = 0
    deferral_days: int = 0
    stop_loss_price: Optional[float] = None
    supertrend_stop: Optional[float] = None
    ema100_stop: Optional[float] = None
    sma150_stop: Optional[float] = None
    stop_buffer_pct: Optional[float] = None
    peak_price: Optional[float] = None
    entry_fill_type: Optional[str] = None
    model_open_price: Optional[float] = None
    model_qty: Optional[int] = None
    broker_avg_price: Optional[float] = None
    broker_qty: Optional[int] = None
    entry_slippage_bps: Optional[float] = None
    applied_actions: list = field(default_factory=list)   # corporate-action keys already applied to shares/prices
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TradeModel:
    strategy_id: str
    mode: str                           # "paper", "real", "backtest"
    symbol: str
    entry_date: str
    entry_price: float
    exit_date: str
    exit_price: float
    shares: int
    hold_days: int
    gross_pnl: float
    net_pnl: float
    total_fees: float
    total_slippage: float
    return_pct: float
    exit_reason: str
    exec_id: Optional[str] = None       # idempotency key: one trade per execution
    peak_price: Optional[float] = None  # highest recorded held-session high
    peak_gain_pct: Optional[float] = None
    peak_source: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DailyNavModel:
    strategy_id: str
    mode: str                           # "paper", "real", "backtest"
    date: str                           # YYYY-MM-DD
    cash: float
    holdings_val: float
    nav: float
    open_positions_count: int
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class StrategyModel:
    strategy_id: str
    name: str
    description: str
    mode: str                           # "paper", "real", "backtest"
    rebalance_frequency: str            # "MONTHLY", "DAILY"
    portfolio_size: int
    initial_capital: float
    current_nav: float
    cash: float
    holdings_val: float
    unrealized_pnl: float
    realized_pnl: float
    total_return_pct: float
    open_positions_count: int
    closed_trades_count: int
    win_rate_pct: float
    rebalance_hold_rank_buffer: int = 1500
    unaffordable_policy: str = "TRY_NEXT"
    execution_approach: str = "APPROACH_3"    # read by the operational scripts (they default to APPROACH_3 when absent)
    strategy_class: Optional[str] = None      # registry key of the logic when this account's strategy_id is an alias (None = strategy_id)
    max_entry_price: Optional[float] = None   # entry-only price cap (Rs, nominal close); None = off. Read by the operational scripts.
    status: str = "ACTIVE"              # "ACTIVE", "PAUSED", "ARCHIVED"
    last_signal_date: Optional[str] = None
    last_execution_date: Optional[str] = None
    last_run_at: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class DailyPortfolioAuditModel:
    strategy_id: str
    mode: str                           # "paper", "real", "backtest"
    date: str                           # YYYY-MM-DD
    nav: float
    cash: float
    holdings_val: float
    open_positions_count: int
    unrealized_pnl: float
    unrealized_pnl_pct: float
    positions: List[Dict[str, Any]]
    daily_fills: List[Dict[str, Any]]
    slippage_summary: Dict[str, Any]
    positions_snapshot: str = "CURRENT"   # "UNAVAILABLE_HISTORICAL": positions of a past date cannot be reconstructed from the live collection
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ExecutionAuditModel:
    """Tracks model execution vs. actual broker fill per order for slippage & parity auditing."""
    strategy_id: str
    mode: str
    date: str
    symbol: str
    side: str                           # "BUY", "SELL"
    decision_close: float
    nse_open: Optional[float]
    engine_fill_type: str
    engine_price: Optional[float]
    engine_qty: int
    broker_price: Optional[float]
    broker_qty: int
    qty_diff: int
    status_match: bool
    slippage_bps: Optional[float]
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
