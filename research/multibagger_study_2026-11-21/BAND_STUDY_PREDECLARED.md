# Band study (market cap Rs 2,000-20,000 cr at entry): predeclared 2026-11-21 before any outcome in the band was looked at

Why: the user wants a strategy only if there is proof, and only for companies "not too small, not too big" (micro-caps too risky): PIT market cap Rs 2,000-20,000 cr at the entry month-end. Earlier results (the Rs <= 3,200 cr leaf) are NOT reused as evidence for this band.

## Sample
Rows = month-ends 2021-02..2025-10 of the existing universe table (liquid: 50d turnover >= Rs20L, price >= Rs10, non-financial, >= 5 strict filings), keeping rows whose PIT market cap is within Rs 2,000-20,000 cr. Counted before outcomes: 33,000 rows, 933 symbols; DEV (entries 2021-02..2022-06) 5,851 rows / 487 symbols; HOLD (2022-07..2023-10) 7,097 / 607; LATE (2023-11..2025-10, only 12-month outcomes) 13,431 / 779. Median band turnover Rs 14.6 cr/day.

## Winners profile (descriptive, no testing)
Winner = row whose forward 3 years touched >= 3x (T1) or >= 2x (T1b). Report: count of distinct winning stocks in the band, band base rates by year, and median pre-entry features of winners vs non-winners (DEV+HOLD).

## Features (point in time)
The 20 features of SETUP_STUDY_PREDECLARED.md plus margin features from the latest known quarter: opm_yoy_bps, ebitda_yoy, op_leverage (EBITDA growth minus revenue growth), streak (consecutive quarters of YoY margin gain), opm_vs_hist_bps, opm_seq_bps.

## Tests (4 in total; this count sets the confidence level)
1. L1 logistic on monthly rank-normalised features, fitted on DEV (target T1).
2. Depth-3 tree, min leaf 250, fitted on DEV (target T1); selected leaves = DEV lift >= 1.3 and n >= 250.
3. H_user (NOT fitted, from the user's observation): latest known quarter has opm_yoy >= 200 bps AND ebitda_yoy >= 25%.
4. H_user2 (NOT fitted): streak >= 2 AND opm_yoy >= 200 bps AND the filing is <= 60 days old.
No other model or rule is tried. Because 4 tests are run, intervals are 99% (0.5th-99.5th percentile of a symbol-clustered bootstrap, 2,000 draws).

## Targets
T1 touch >= 3x within 756 bars (primary); T1b touch >= 2x within 756 bars; realised >= 2x under T50 (trailing -50% from peak close, no other exit) and under H3 (hold 3y); next-open fill x 1.0025.

## PASS rule (a test is "proven" only if all hold)
(a) HOLD (never used in fitting): T1 lift versus the HOLD band base, 99% CI lower bound > 1.0; (b) HOLD: T1b lift point estimate > 1.0 and realised >= 2x under T50 above the HOLD band base; (c) LATE (entries 2023-11..2025-10, 12-month outcomes): touch >= 1.5x within 12 months above the LATE band base in at least 60% of months, and overall lift > 1.0; (d) reverse direction (fit on HOLD, evaluate on DEV; for H_user/H_user2, simply evaluate on DEV): T1 lift point estimate > 1.0; (e) selected set >= 300 HOLD rows on >= 100 symbols.
Failing = no strategy is built from that test; the negative result is reported as is. The strategy (class + parity tests + paper ledger) is built only for a test that passes all of (a)-(e).
