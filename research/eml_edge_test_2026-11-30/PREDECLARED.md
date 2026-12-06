# EML edge test — predeclared rules (written 2026-11-30, before any result was seen)

Question: does EML's earnings gate (latest PIT filing <= 150 days old, PBT > 0, and OPM >= +100 bps YoY or PAT >= +25% YoY / turnaround) add real information on top of 6-month momentum? Or did the 2019-26 backtest just catch a few lucky stocks?

The rules are frozen as implemented in `scratch/backtest_earnings_momentum_leader.py`: no parameter changes and no retuning after results. Data: `clean_panel_execution_v2.parquet` and `data/pit/v5c/bitemporal_financials_v5c_plus_pre2020.parquet`.

## Test 1 — stock-level, no portfolio path luck
- Decision dates: the last trading session of each month, 2019-04 to 2026-04. Only months where Nifty 500 is at or above its 200-day SMA are included, because EML only buys then.
- Candidates: the strategy's own chart filter (liquid EQ stocks above EMA200 with 6-month RS >= 80th percentile), with the gate turned off.
- Forward return: from the next session's open to the close 126 sessions later. If a stock stops trading first, its last close is used.
- Statistic: each month, the mean forward return of stocks that pass the gate minus the mean of stocks that fail it. Returns are winsorized at the pooled 1st and 99th percentiles. The 95% CI comes from a month-block bootstrap (5,000 resamples).
- **PASS requires all four:**
  - (a) the CI lower bound is > 0;
  - (b) the median of the monthly median-differences is > 0;
  - (c) the mean difference is positive in at least 5 of the 7 decision years 2019-2025;
  - (d) (a) still holds after dropping CGPOWER, CUPID, APARINDS, ANANTRAJ and KIRLOSENG.

## Test 2 — portfolio vs random gate
- The exact BASE_ATR4 configuration from `falsify_eml.py` (2019-05-01 to 2026-10-30, Rs 1 lakh, tax, 2x slippage), with MANGCHEFER written off (`write_off`).
- The gate is replaced by a random gate: at each date, each candidate passes with probability equal to that date's real gate pass rate from Test 1. The random draw is a deterministic hash of (seed, symbol, date). 40 seeds.
- **PASS:** actual BASE_ATR4 CAGR (35.38%) is above the 95th percentile of the 40 random-gate runs.

## Verdict rule
- If both tests pass, the edge is "established in-sample for 2019-2026". It is still a single small/mid-cap bull era, so a forward paper ledger is still required.
- If either test fails, the edge is NOT established, and no retuning is done.
