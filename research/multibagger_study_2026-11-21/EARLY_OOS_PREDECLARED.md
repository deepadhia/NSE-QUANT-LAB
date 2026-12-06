# Early out-of-sample test of the frozen composite on 2018-06..2020-12 entries. Predeclared 2026-11-21 BEFORE any early-window row was featurised.

Why: the composite (zero-fit equal-weight ranks: low P/E, low market cap, low OPM level, high OPM vs own history, high 6m return, high PAT YoY, turnaround) was developed and tested only on 2021-2026 entries. The 2017-2019 NSE filings now allow its full feature set on earlier entries it has never seen.

## Data and scorer (frozen)
- Filings: v5c (existing v5 filings, margins re-extracted from the raw xml: OPM = (PBT before exceptional + finance costs + depreciation - other income) / revenue, validated by two independent formulas agreeing within 0.5 pp on 100% of 44,810 comparable files) plus the downloaded 2017-2019 NSE xml with NSE listing broadcast time as release time (validated against DuckDB-proven times where they overlap; agreement reported).
- Market cap proxy: same method as before (PAT/EPS share-count estimate x adjusted close), recomputed on the combined store; band Rs 2,000-20,000 cr; mcap rank > 100; liquidity, price, history and >= 5 strictly-timed filings rules as before. Non-financial.
- Scorer: study_band_proof2.composite on the month's band rows; selection = top 10% by score per month-end. NOTHING is refit or retuned.
- Universe for the TEST = symbols in the ORIGINAL download list (stocks that were in the PIT band at some point in 2020-2026, i.e. chosen independently of their 2018-2020 outcomes). Winner/control symbols downloaded for the anatomy study are EXCLUDED from this test because they were picked by outcome. Disclosed bias: companies that disappeared before 2020 are absent.
- Entries: month-ends from the first month with >= 5 strict filings known (about 2018-09) to 2020-12; 3x/3y labels are matured for all of them.

## Primary test (one run; verdict rule fixed here)
PASS requires BOTH: (P1) top-decile 3x/3y lift over the same-month band average with symbol-clustered 95% CI lower bound > 1.0; (P2) exit-XB winsorised paired excess return per selected trade vs the same-month band average with 95% CI lower bound > 0. PARTIAL = one of the two. FAIL = neither.
Reported with it: 2x lift, XA/XC excess, months better, loser (terminal <= 0.5x) share of the top decile vs the band, winners-vs-losers fundamentals AUC in this window next to the 2021-23 table (do the same features separate winners from losers in both eras?).
## Anatomy (descriptive)
Winners (clean 3x/3y troughs 2018-06..2020-12, liquidity-rank band) vs their same-month controls, price action + fundamentals + event-time, as in WINNER_ANATOMY_PREDECLARED.md. Hindsight-trough caveat applies.
## Known weaknesses stated in advance
One crash-and-rebound regime for 2020 entries; coverage limited to companies with NSE xml from 2017 (Ind-AS adopters; smaller non-Ind-AS companies may be under-covered); release-time source for the early filings is the NSE listing time, not the DuckDB-proven time.
