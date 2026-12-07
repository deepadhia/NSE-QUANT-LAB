"""
config.py -- Authoritative Configuration for Backtesting & Paper Trading
"""

from __future__ import annotations
import os
from dataclasses import dataclass, field, asdict
from typing import Dict, Any, Optional
import json

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


@dataclass
class BacktestConfig:
    """Universal backtest simulation configuration."""
    initial_capital: float = 1_000_000.0
    portfolio_size: int = 6
    max_open_positions: int = 6
    rebalance_hold_rank_buffer: int = 15        # Retain positions if rank <= 15 (Rank Hysteresis for 6 slots)
    rebalance_frequency: str = "MONTHLY"        # "MONTHLY" or "DAILY"
    enforce_lower_circuit_deferral: bool = True # Limit-down exits deferred
    enforce_upper_circuit_rejection: bool = True # Limit-up buys skipped
    unaffordable_policy: str = "TRY_NEXT"        # "TRY_NEXT" (queues backup slots) or "SKIP"
    execution_approach: str = "APPROACH_3"       # "APPROACH_3" (budget-gated + Day T+2 catchup), "APPROACH_1B", "APPROACH_1A", "BASELINE"
    # ENTRY-ONLY price cap (Rs per share, nominal close on the decision date); None = off. Applied to every strategy by
    # entry_filters.apply_entry_price_cap, identically in the backtest engine and the paper manager. Held names are exempt.
    max_entry_price: Optional[float] = None
    # RESEARCH-ONLY sensitivity policies. Default "strict" (what production and the registered results use): missing data or an unresolvable
    # share action stops the run. The other values give explicit BOUNDS for a held name whose bars end, never a certified treatment.
    missing_held_bar_policy: str = "strict"      # "strict" | "last_close" (optimistic bound) | "write_off" (pessimistic bound: proceeds 0)
    fractional_entitlement_policy: str = "strict"  # "strict" | "floor_no_cash" (round the new share count down, no cash: the live manager's behaviour)
    unverified_share_action_policy: str = "strict"  # "strict" | "accept_factor" (treat a price-factor jump with no matched official event as a split of that ratio)
    min_turnover_50d: float = 10_000_000.0       # Rs 1.0 Crore / day default (realistic production floor)
    min_price: float = 20.0                      # Rs 20 minimum stock price (filters penny stocks)
    enforce_pit_universe: bool = True            # Point-in-time constituent gating (Nifty 500)
    pit_top_n_liquidity: int = 200               # Top 200 stocks by 50-day ADT on decision date
    pit_max_universe_pct: float = 0.45           # Relative capacity cap (Top 45% of active pool)
    max_volume_participation_pct: float = 0.10   # Max 10% of 50-day ADT for single morning order
    deduct_annual_tax: bool = False              # Deduct statutory FY tax from cash on March 31
    tax_model: str = "india_fy"                  # "india_fy" (dated rates, tax_india.py) or "flat_legacy" (old 20%/12.5% every year)

    # Research ablation flags (V2-D: default False to preserve S0 baseline equivalence)
    skip_1m_reversal: bool = False
    require_ema200: bool = False

    # Execution limits & buffers
    slippage_pct: float = 0.0010                 # 0.10% per leg
    slippage_model: str = "strategy"             # "strategy" (cost_model hook if present) or "flat" (exact config.slippage_pct)
    execution_mode: str = "open_only"            # "open_only" (strict open <= cap) or "day_limit" (Pre-Open + intraday fade)
    sizing_basis: str = "open"                   # "open" (T open sizing) or "prev_close" (T-1 close deterministic AMO sizing)
    amo_cash_reserve_pct: float = 0.0            # Optional reserve subtracted from slot budget when sizing_basis='prev_close'
    round_limit_to_tick: bool = False            # Auto-enabled when execution_mode='day_limit'
    limit_cap_pct: float = 0.0200                # +2% gap limit cap
    gap_limit_cap_pct: Optional[float] = 0.02    # Alias
    gap_buffer_pct: float = 0.0150               # 1.5% sizing buffer
    fees_buffer_pct: float = 0.0020              # 0.20% fee buffer
    cash_buffer_pct: float = 0.018               # 1.8% cash buffer

    # Statutory cost model (NSE Cash Delivery)
    brokerage_per_order: float = 0.0            # Rs 0.00 equity delivery brokerage on Dhan
    stt_pct: float = 0.100                       # 0.100% on buy & sell gross
    stamp_duty_buy_pct: float = 0.015            # 0.015% on buy
    exchange_txn_pct_legacy: float = 0.00345     # Prior to Oct 1, 2024
    exchange_txn_pct_revised: float = 0.00297    # From Oct 1, 2024 onward
    sebi_pct: float = 0.0001                     # 0.0001% (Rs 10/Cr)
    gst_pct: float = 18.0                        # 18% on (Brokerage + Exch + SEBI)
    dp_charge_sell: float = 14.75                # Rs 12.50 + 18% GST on Dhan delivery sell

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> BacktestConfig:
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class PaperTradingConfig(BacktestConfig):
    """Configuration for forward paper trading on live daily updates."""
    mode: str = field(default_factory=lambda: os.environ.get("EXECUTION_MODE", "paper"))
    strategy_id: str = field(default_factory=lambda: os.environ.get("STRATEGY_ID", "trend_momentum"))
    rebalance_hold_rank_buffer: int = field(default_factory=lambda: int(os.environ.get("REBALANCE_HOLD_RANK_BUFFER", "15")))
    execution_approach: str = field(default_factory=lambda: os.environ.get("EXECUTION_APPROACH", "APPROACH_3"))
    initial_capital: float = field(default_factory=lambda: float(os.environ.get("INITIAL_CAPITAL", "100000.0")))
    portfolio_size: int = field(default_factory=lambda: int(os.environ.get("PORTFOLIO_SIZE", "6")))
    mongo_uri: str = field(default_factory=lambda: os.environ.get("MONGO_URI", "mongodb://localhost:27017/"))
    db_name: str = field(default_factory=lambda: os.environ.get("MONGO_DB") or os.environ.get("MONGO_DB_NAME", "stock_scanner"))
    # yfinance's fast_info has NO quote timestamp and its `open` is the last row of a 1y DAILY history (yesterday's open if today's row is
    # not there yet), so a stale price cannot be detected. Off by default; set ALLOW_YFINANCE_FALLBACK=true only for a deliberate emergency.
    allow_yfinance_fallback: bool = field(default_factory=lambda: os.environ.get("ALLOW_YFINANCE_FALLBACK", "false").lower() == "true")
    telegram_enabled: bool = field(default_factory=lambda: os.environ.get("TELEGRAM_ENABLED", "false").lower() == "true")
    telegram_bot_token: Optional[str] = field(default_factory=lambda: os.environ.get("TELEGRAM_BOT_TOKEN"))
    telegram_chat_id: Optional[str] = field(default_factory=lambda: os.environ.get("TELEGRAM_CHAT_ID"))
    notify_strategy_alerts: Optional[bool] = None  # None = resolve from TELEGRAM_NOTIFY_STRATEGIES env allowlist
    min_turnover_50d: float = field(default_factory=lambda: float(os.environ.get("MIN_TURNOVER_50D", "50000000.0")))
    min_price: float = field(default_factory=lambda: float(os.environ.get("MIN_PRICE", "20.0")))
    max_volume_participation_pct: float = field(default_factory=lambda: float(os.environ.get("MAX_VOLUME_PARTICIPATION_PCT", "0.10")))
    enforce_pit_universe: bool = field(default_factory=lambda: os.environ.get("ENFORCE_PIT_UNIVERSE", "true").lower() == "true")
    pit_top_n_liquidity: int = field(default_factory=lambda: int(os.environ.get("PIT_TOP_N_LIQUIDITY", "200")))
    pit_max_universe_pct: float = field(default_factory=lambda: float(os.environ.get("PIT_MAX_UNIVERSE_PCT", "0.45")))


def strategy_alerts_enabled(strategy_id: str, allowlist: Optional[str] = None) -> bool:
    """Return True if routine trade/report Telegram alerts are enabled for strategy_id.

    Reads comma-separated IDs from ``allowlist`` or ``TELEGRAM_NOTIFY_STRATEGIES``.
    When unset or blank, all strategies are enabled (preserving historical default).
    """
    raw = os.environ.get("TELEGRAM_NOTIFY_STRATEGIES", "") if allowlist is None else allowlist
    allowed = [item.strip() for item in raw.split(",") if item.strip()]
    if not allowed:
        return True
    return strategy_id in allowed
