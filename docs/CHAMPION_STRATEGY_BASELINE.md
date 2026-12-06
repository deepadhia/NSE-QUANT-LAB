# Current Champion Strategy Reference Baseline (`TrendMomentumPIT`)

> **Scope & Truthfulness Notice:** This document describes the checked-in production implementation and default configurations inspected on disk (`2026-12-05`). **No live MongoDB server query or paper-account DB inspection was performed during this packaging session; therefore, live database runtime state (`strategies` documents, open paper holdings, cash, and active scheduler overrides) is explicitly marked `UNVERIFIED`.** Zero credentials, tokens, URIs, or account identifiers are included.

---

## 1. Authoritative Production Implementation
- **Registry Key / Class:** `"trend_momentum_pit"` -> `TrendMomentumPITStrategy` (`name = "TREND_MOMENTUM_PIT"`) in [src/nse_quant_lab/strategies/trend_momentum_pit.py](../src/nse_quant_lab/strategies/trend_momentum_pit.py)
- **Supporting Core Modules (packaged read-only):**
  - Indicators: [src/nse_quant_lab/indicators.py](../src/nse_quant_lab/indicators.py) (`compute_indicators`)
  - Backtest Engine: [src/nse_quant_lab/engine.py](../src/nse_quant_lab/engine.py)
  - Execution Rules: [src/nse_quant_lab/execution.py](../src/nse_quant_lab/execution.py)
  - Statutory Delivery Fees: [src/nse_quant_lab/fees.py](../src/nse_quant_lab/fees.py)
  - Configuration Dataclasses: [src/nse_quant_lab/config.py](../src/nse_quant_lab/config.py)
  - Strategy Seeding CLI: [scripts/manage_strategy.py](../scripts/manage_strategy.py)
  - Strategy Spec Note: [docs/STRATEGY_TREND_MOMENTUM_PIT.md](STRATEGY_TREND_MOMENTUM_PIT.md)
  - Companion Benchmark Reference (`"minervini_trend_template"`): [src/nse_quant_lab/strategies/minervini.py](../src/nse_quant_lab/strategies/minervini.py)

---

## 2. Exact `TrendMomentumPITStrategy` Decision, Ranking, Hold, and Exit Rules

All signals are computed strictly causally on the **decision date close**; order execution occurs at the **next trading session's open**.

1. **Decision Cadence & Macro Catch-Up (`get_rebalance_schedule` / `is_rebalance_decision_date`):**
   - **Standard:** Last NSE trading session of each calendar month (`rebalance_frequency = "MONTHLY"`).
   - **Arm 2 Event-Driven Catch-Up Rebalance:** When `use_regime=True`, any session where benchmark Nifty 500 (`^CRSLDX`) genuinely crosses from `Close_{t-1} < SMA200_{t-1}` to `Close_t >= SMA200_t` (with valid `>= 201` benchmark history in `is_regime_transition_bull`) triggers an extra decision date to fill open cash slots at the next open without rotating existing holdings.

2. **Macro Regime Gate (`regime_below`, `REGIME_SMA = 200`):**
   - When `use_regime=True` and `^CRSLDX` closes below its 200-session simple moving average on `decision_date`, **new entries are blocked** (`new_mask = False`).
   - Missing or stale benchmark data fails safe to Bear Regime (`return True`, blocking new entries).
   - Bear regime does **not** force-sell active holdings.

3. **New-Entry Eligibility Filters (`select_entry_candidates`):**
   - `series == "EQ"` on the decision date.
   - `adt50m >= 1.0e8` (**₹10 Crore** 50-session rolling **median** daily turnover `adt` computed on `turnover` if present else `close * volume`).
   - `nominal_price >= 10.0` (**₹10** close on unadjusted / trade-price basis `trade_close`).
   - `hist_n >= 226` sessions of point-in-time trading history strictly up to `decision_date` (`min_history_sessions=0` passed to `compute_indicators` so full history length is never judged from the future).
   - `close >= 1.03 * ema100` (`ENTRY_EMA_BUFFER = 1.03`, causal 100-session EMA seeded by 100-day SMA).
   - `supertrend_dir == 1` (`Supertrend(10, 3.0)` bullish).
   - `mom_6m` is finite (`notna()`).

4. **Candidate Ranking (`indicators.py:106-123`, `trend_momentum_pit.py:279-289`):**
   - `raw_mom_6m = close.pct_change(126)`
   - `mom_12m = close.pct_change(252)`
   - `vol_6m = daily_ret.rolling(126, min_periods=126).std() * sqrt(252)`
   - `blended_return = 0.5 * raw_mom_6m + 0.5 * mom_12m.fillna(raw_mom_6m)`
   - `mom_6m = np.where(vol_6m > 0, blended_return / vol_6m, raw_mom_6m)`
   - Sort descending by `mom_sort` (`mom_6m.fillna(-9999.0)`), breaking ties by `adt` (`adt50m`) descending.

5. **Hold Rule (`HoldFix`) & Backup Slots:**
   - Active holdings bypass the `1.03x EMA(100)` buffer, `Supertrend(10,3)` entry filter, bear-regime entry block, and rank drops (`rebalance_hold_rank_buffer = 100 * portfolio_size = 1500` in PIT seeding).
   - Held names remain eligible on month-end dates while `series == "EQ"`, `close >= ema100`, and `close > 0` (with up to 5 calendar days fallback lookback for held positions missing an intermediate bar).
   - `paper_backup_slots = 60` queues ranked backups in paper mode so `PENDING_OPEN` fills mirror backtest `TRY_NEXT`.

6. **Daily Exit Rule (`evaluate_daily_exits`):**
   - Daily post-market check: if `ema100` is finite and `close < ema100`, generate exit reason `"STRUCTURAL_EMA100"` for next-open execution.

7. **Variable Slippage & Statutory Cost Hooks:**
   - `slippage_pct_for` delegates to `cost_model.slippage_fraction(adt_prev, price, price * shares, sig_prev, self.cost_mult)` (using strictly prior-session `adt_prev` and `sig_prev = 20d std.shift(1)`).
   - Statutory fees in `fees.py`: delivery STT, stamp duty (buy), NSE exchange transaction fee (pre/post `2024-10-01` slab), SEBI turnover charge, GST (`18%` on brokerage + exchange + SEBI), and DP sell charge (`₹14.75`).

---

## 3. Code & CLI Initialization Defaults (vs Historical Research Settings)

| Parameter | `BacktestConfig` (`config.py`) | `PaperTradingConfig` (`config.py` env defaults) | `scripts/manage_strategy.py init` (`trend_momentum_pit`) | `UNVERIFIED` Live MongoDB Override? |
| :--- | :--- | :--- | :--- | :--- |
| **Strategy ID** | `TREND_MOMENTUM_PIT` | env / CLI `--strategy` | `"trend_momentum_pit"` (`mode="paper"`) | **UNVERIFIED** |
| **Initial Capital** | `₹1,000,000` (`1_000_000.0`) | `INITIAL_CAPITAL` default `100,000.0` | `--capital` (default `PaperTradingConfig`: `100,000.0`) | **UNVERIFIED** |
| **Portfolio Slots (`portfolio_size`)** | `6` (base dataclass default) | `PORTFOLIO_SIZE` default `6` | **`15`** (`portfolio_size or 15` for PIT strategies) | **UNVERIFIED** |
| **Hold Rank Buffer** | `15` | `REBALANCE_HOLD_RANK_BUFFER` default `15` | **`1500`** (`100 * p_size`; disables rank-based drops) | **UNVERIFIED** |
| **Execution Approach** | `"APPROACH_3"` | `"APPROACH_3"` | `"APPROACH_3"` | **UNVERIFIED** |
| **Unaffordable / Skip Policy** | `"TRY_NEXT"` | `"TRY_NEXT"` | `"TRY_NEXT"` | **UNVERIFIED** |
| **Engine-level Min Turnover / Price** | `10_000_000` / `20.0` (Note: `TrendMomentumPIT` enforces its own **`₹10 Cr` (`1e8`)** and **`₹10`** filters internally) | `50_000_000` / `20.0` (strategy still filters `>= ₹10 Cr` & `>= ₹10` in `select_entry_candidates`) | Inherited | **UNVERIFIED** |
| **PIT Liquidity Overlay (`BacktestConfig`)** | `enforce_pit_universe=True`, `pit_top_n_liquidity=200`, `pit_max_universe_pct=0.45`, `pit_min_equity_pct=0.80` | N/A | N/A | **UNVERIFIED** |
| **Engine Base Slippage / Limit Cap** | `slippage_pct=0.0010`, `limit_cap_pct=0.02`, `tax_rate=0.20` | `slippage_pct=0.0010`, `limit_cap_pct=0.02` | Inherited | **UNVERIFIED** |

> **Important Note on Historical Research Comparisons:**
> - Historical research runs in `results/research/` (`Track 0/1/2` `overlay_summary.csv` and `tm_episode_capture`) evaluate `TrendMomentumPITStrategy(config=BacktestConfig(), benchmark=..., use_regime=True)` under `K=5, 10, 15` candidate budgets and **`BacktestConfig` (`15`-slot overlay rank diagnostics or `evaluate_missed_tm_capture_v2` stateless `Top-15` rank / eligible pool)**.
> - Research event-study overlay diagnostics (`overlay_parity.py`) explicitly warn `CANDIDATE_RANKING_DIAGNOSTIC_ONLY_STATELESS_HOLDINGS` because stateless `Top-K` snapshots do not simulate multi-month `HoldFix` slot retention, cash exhaustion, `limit_cap_pct=0.02` gap/circuit skips, or `APPROACH_3` liquidation timing. Full portfolio results belong only to `BacktestEngine` runs recorded in [RESULTS_REGISTER.md](RESULTS_REGISTER.md) (e.g., `20.5%` post-tax 20Y CAGR `R11`, max DD `-41.4%`, planning range `15–18%`).
