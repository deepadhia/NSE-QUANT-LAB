# Bias and survivorship controls for rule R0: predeclared 2026-11-21 BEFORE they were run

User request: a bias-free and survivorship-free test. A fully bias-free retrospective test is impossible when the rule was chosen after looking at this data; what CAN be done is to measure each bias, remove what can be removed, and test on data and cross-sections the rule never touched. Four controls, plus an honest statement of what stays open. Reported as run.

## C1 Survivorship exposure and bound
Share of rows from symbols that later stopped trading (panel ends > 60 days before the data end): (a) price-only liquidity-band universe (traded-value rank 101-700, includes dead names) vs (b) the fundamentals band rows used in the tests, for entries 2019-02..2020-12 and 2021-02..2025-09, and among R0 picks. The gap is the exposure. Bound: insert synthetic missing stopped names so that their share matches the price-only universe, each with a 12-month return of -50%, let the rule select them at the same rate it selects stopped names that are present (or at the overall R0 rate if none are present), and recompute the pooled held-out 12m excess vs the band.
## C2 Data-snooping control (random-rule null)
20,000 random three-condition rules drawn from the same family of features (hi52, p_ema200, 3m / 6m / 12m return, PAT YoY, revenue YoY, margin YoY change, margin vs own history, turnover ratio, P/E, size, volatility, distance above the 52-week low) with random direction and a random threshold at the 20th-80th percentile of the pooled held-out distribution; each needs >= 150 selections. Report where R0's pooled held-out 12m excess (+14.0 pp) ranks among them (share of random rules at or above it) and the distribution of the random rules' excess. R0 is a meaningful finding only if it sits in the far tail; sitting in the middle would say any trend-like rule did as well in this period.
## C3 Untouched cross-section
Rule R0 unchanged on stocks the rule was never evaluated on: PIT market cap Rs 500-2,000 cr and below Rs 500 cr (same entry months, 12m return paid after the same costs, excess vs the same-bucket same-month average, month-block CI). A rule that is real should not need to be limited to the Rs 2,000-20,000 cr band.
## C4 Untouched period
Entries 2025-10..2026-04 (never in any earlier test, whose entries ended 2025-09): 6-month excess vs the band; 12-month for the 2025-10 entries only. Small and noisy; its purpose is to see whether the post-2023 fade continues. Data coverage is thin in 2025-26, so the rows are those with fresh filings in the store.
## C5 Release-lag bound (not a rebuild)
Share of R0 picks whose latest filing was released within 3 days before the month-end (the only rows a one-day lag in release times could change).
## What stays open after these controls
The rule was chosen after looking at related results (C2 measures how special it is, it cannot undo the choice); companies without NSE XBRL before 2019 are absent; the sample is a 2019-2026 small-cap rally; capacity, taxes and costs beyond those modelled; only a forward log gives unseen data and it needs fresh filings.
