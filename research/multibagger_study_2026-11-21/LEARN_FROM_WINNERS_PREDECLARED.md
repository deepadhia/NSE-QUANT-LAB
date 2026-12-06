# Learn from two years of winners, test on windows it never saw: predeclared 2026-11-21 BEFORE it was run

User idea: study the last two years' winners, extract the pattern, test the same pattern out of sample. That is the right shape; the risk is that hindsight-picked winners always show some pattern. So the protocol makes the pattern-learning procedure itself take the test, not just one fitted pattern.

## Procedure (fixed)
Rows: band_features (PIT market cap Rs 2,000-20,000 cr, rank > 100, liquid, >= 5 strict filings, non-financial), month-end entries, next-open fill, 0.35% cost, 252-trading-day outcome (stopped names 50% haircut). Only entries with a full 252-day outcome (<= 2025-10) are used for the 12-month verdicts.
Windows (disjoint): W1 2019-02..2020-12; W2 2021-02..2022-06; W3 2022-07..2023-12; W4 2024-01..2025-06 (the "last two years" discovery window); W5 2025-07..2025-10 (small, test only). Plus a forward 6-month check on entries 2025-10..2026-04 (partial, not a verdict).
Learner (one fixed procedure, no tuning): L2 logistic regression (C = 0.1, balanced classes) predicting "doubled within 252 days" from 12 features, each converted to its within-month percentile rank (missing = 0.5): hi52, lo52, r6, r12, p_ema200, vol3m, turn_ratio, ln(P/E) , pat_yoy, rev_yoy, opm_delta, ln_mcap. Selection in a test window: the top 5% of rows by model score each month (at least 3 per month).
Evaluation on each test window: (a) doubling precision lift = precision of selected rows / base rate; (b) pooled 12-month paired excess vs the same-month band average (capped at +300% per trade), month-block 95% bootstrap CI; (c) the same two numbers for rule R0 on the same test rows (the benchmark to beat; R0 itself was chosen after seeing some of these windows, which flatters R0 here).
Headline: fit on W4, frozen, tested on W1, W2, W3 (backward in time: windows it never saw) and W5. Control: the same procedure fit on each of W1, W2, W3 and tested on all other windows, to see whether a model learned from one window usually transfers.
## Decision rule
The W4 pattern is called transferable only if its 12m excess is positive with a CI above zero on at least two of W1-W3 pooled windows AND its pooled excess over W1-W3 is at least as large as R0's AND the control matrix shows that the procedure transfers in general (median off-diagonal excess > 0). If it fails, the conclusion is that the pattern in recent winners is mostly window-specific (hindsight), whatever it looks like in W4.
## Open
The windows overlap in time with data I have seen in earlier tests, so even W1-W3 are not pristine; the only pristine data are W5 (tiny), the 2025-10+ forward rows and the forward log. 12 features, one learner, one selection size: multiplicity disclosed (no other settings tried).
