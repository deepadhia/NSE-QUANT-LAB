# Winner anatomy 2021-2023: descriptive, hypothesis-generating. Written 2026-11-21 before running.

Purpose (user request): take the 2020-2026 winners found in the database and study their fundamentals and price action. This is NOT a proof and not a scorer; every pattern found here is a hypothesis that must be tested on data this study did not use (entries 2019-07..2020-12 once the 2017-2019 NSE filings are parsed, or forward picks).

## Winners
Clean (no unexplained price-adjustment change, not newly listed, liquid at trough) 3x-within-3-years episodes from episodes_classified.csv, trough date 2021-02-01..2023-10-31 (all matured), PIT market cap at the trough month-end Rs 2,000-20,000 cr (the user's band). Trough = the date of the best entry for that episode, known only in hindsight, which is why controls are essential.

## Controls
For each winner, 5 random band stock-months from band_features.parquet in the SAME month-end as the trough month, that were not 3x winners (hit3 false, uncensored) and are a different symbol. Fixed seed.

## What is measured (same function for winners and controls)
- Price action at the trough date (winners) / month-end (controls): r3, r6, r12, distance below 52-week high, distance above 52-week low, days since the 52-week high, price vs EMA200 and EMA50, 3-month volatility, turnover ratio (20/120 bar), 50-bar traded value.
- Fundamentals known at that date (strict PIT filings only): revenue YoY, OPM level, OPM change YoY (bps), PAT YoY, turnaround flag, P/E on trailing PAT, count of consecutive quarters with revenue YoY >= 15%, days since last filing, ln market cap.
- For each feature: winners-vs-controls AUC with a symbol-clustered bootstrap 95% CI (20 features, so multiplicity is stated and intervals are not corrected).
- Event time: quarterly series (first-release values, consolidated preferred) aligned to the last quarter known at the trough (offset 0), offsets -4..+8: median OPM level, OPM YoY change, revenue YoY, PAT YoY and the share with OPM YoY > 0, for winners vs controls.
- Timing: for winners, price multiple already achieved at the first filing release after the trough that shows (c1) revenue YoY >= 20% AND OPM YoY >= +200 bps, and at the first release showing (c2) PAT YoY >= 50% or a turnaround; share of the trough-to-peak log gain already done at that release; share of winners that ever show c1 / c2 during the run, and the same share for controls over the same 8 quarters.
- Pattern groups at trough (mutually exclusive, in this order): TURNAROUND (prior-year PAT <= 0, now > 0), MARGIN (OPM YoY >= +200 bps, not turnaround), GROWTH (revenue YoY >= 20%, neither above), NONE VISIBLE. Prevalence among winners vs controls, with lift.

## Reading rules
Differences in medians / AUC between winners and controls are descriptive. Nothing here selects a scorer. Anything that looks promising goes into a new predeclared out-of-sample test; no feature chosen from this table is evaluated on the same 2021-2023 rows again.
