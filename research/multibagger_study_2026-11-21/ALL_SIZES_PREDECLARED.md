# Rule R0 across all company sizes: predeclared 2026-11-21 BEFORE it was run

User request: "we need to beat it all the way". Not a promise anyone can keep by tuning, so this is the honest version: change nothing in the rule, widen the universe to sizes R0 was never tested on, and see whether the fade is a mid/small-cap-only problem.

## Why this one
7y found the 2025 lag was mostly universe (random Rs 2k-20k cr picks -8.8% vs Nifty 500 +6.7%), not the rule. If R0 works on larger companies too (never touched: C3 only checked smaller ones), a portfolio that picks R0 across sizes depends less on one size segment. If it does not, that is a plain result: R0 is a mid/small-cap bet.

## Test (frozen)
Rule R0 exactly as before: hi52 >= 0.95 AND (PAT YoY >= 25% OR turnaround) AND revenue YoY >= 10%, entries at the next open, 252-trading-day hold, costs 0.35% each way, stopped names 50% haircut. Rows: the setup-feature tables (all companies with a proven-timestamp point-in-time market cap and rank > 100, non-financial, liquid, >= 5 strict filings), entries 2019-02..2026-09 (2019-02..2020-12 from the early table, 2021-02+ from the rebuilt table).
Buckets by PIT market cap: A < Rs 2,000 cr, B Rs 2,000-20,000 cr (the original band), C > Rs 20,000 cr, ALL = A+B+C.
1. Per bucket, pooled 12-month paired excess vs the same-bucket same-month average over the held-out windows (2019-02..2020-12, 2022-07..2025-09), month-block 95% CI, and by window. C is the new information.
2. Per bucket and ALL: a 20-slot, 12-month, equal-weight portfolio (same simulator as the 7t / 7y calendar-year decomposition), calendar-year returns 2019..2026 YTD, versus Nifty 500 price index and versus the median of 40 random same-bucket portfolios; number of calendar years ahead of the Nifty 500; worst year.
## Decision rule
R0 is called size-robust only if bucket C 12m excess is positive with the CI above 0 AND positive in both windows. ALL is called an improvement over B only if it is ahead of the Nifty 500 in at least as many calendar years AND its 2025 and 2026 YTD gaps to the Nifty 500 are smaller than B's. Otherwise the answer is: the lag is a size-segment effect that this rule does not cure. No cherry-picking of which buckets to report; all four are reported.
## Open
Same sample, rule chosen after seeing mid/small-cap results; bucket C excludes the top 100 stocks by construction; large-cap rows before 2021 are thin (early table only covers the fixed universe); one run is multiplicity 4 buckets, disclosed.
