# High RS / ADR consolidation breakout: frozen exploratory protocol

Frozen **before** inspecting any breakout-variant return. This is a new user-requested entry design, separate from the monthly momentum-entry and SMA50-consistency experiments recorded in `HIGH_RS_ADR_2026-11-24_FINDINGS.md`.

## Signal, at completed session T close

The price-only execution panel is `external/nse_archive/clean_panel_execution_v2.parquet` (SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`). Adjusted OHLC is used for signals; raw nominal OHLC is used for execution. EQ series, at least 200 dated bars, nominal price >= ₹10, and 50-session median turnover >= ₹1 crore are required.

**Data amendment after the protocol was frozen, before any breakout return was observed:** the first replay stopped at SHARONBIO's 2014-02-20 unverified factor. The archive action subject explicitly records a 1:1 bonus plus a face-value split from ₹10 to ₹2 (10 shares after the combined event), while v2 adjusted the preceding history by only 8. `scripts/patch_sharonbio_research_panel.py` creates `clean_panel_execution_v3_sharonbio.parquet`, changing only 555 pre-event adjusted OHLC/volume rows and the event verification/ratios. Raw prices, dates, turnover, signal thresholds, and portfolio rules are unchanged. All completed matrix runs use this versioned input and record its hash. This is a source correction, not a parameter change.

1. Uptrend: `close > SMA200`, `SMA50 > SMA200`, and `close > SMA50`.
2. Momentum/volatility: current 63-session close return > 20%; ADR20 = mean of `(high-low)/close` for the last 20 completed bars > 4%.
3. Strong rally **before** the base: for a qualifying base of length W, 63-session return at T-W-1 > 20%. This prevents the breakout bar itself from creating the entire qualifying rally.
4. Consolidation: at least one W in 5..20 inclusive for which the *previous W bars* (T-W through T-1) have `(highest high / lowest low) - 1 <= 20%`, and at least one of those bars closed within 3% of its EMA10 or EMA20 (`abs(close/EMA-1) <= 0.03`). The same W must meet the pre-base rally rule.
5. Breakout: T close strictly exceeds the highest high of T-20 through T-1. T bar is never part of the breakout level or base.

Candidates are ranked by current 63-session return, highest first. Signals are checked **daily**. The exit remains close below SMA50, sold at the next eligible open. No rank-drop exit. No parameter search on the resulting performance.

## Frozen portfolio matrix

Cross 2 capital levels (₹50,000; ₹1,00,000), 2 slot counts (10; 15), and 2 entry-only nominal close caps (none; `< ₹1,000`), yielding 8 runs. All use the same ₹10 floor, integer share sizing, 2% entry gap cap, 10% 50-day turnover participation cap, circuit proxies, dated statutory delivery fees, 0.2% per-leg slippage, and `TRY_NEXT` candidate handling in `BacktestEngine`. Capital gains tax and dividends are excluded. Historical evaluation 2007-01-01 through 2026-10-30; any earlier bars are warm-up only.

Corporate-action research bound: fractional entitlement rounded down with no cash and an ended held history written off at zero. This is deliberately conservative but not actual settlement. BANKRAJAS→ICICIBANK conversion and AEGISLOG fractional proceeds remain unresolved in the engine; the full-period runs cannot be certified. Results must include trade count, invested exposure, CAGR, drawdown, profit concentration, 2025 performance, failed/blocked orders, and cash reconciliation. The matrix is a sizing/capacity comparison, not a strategy optimization grid.
