# Single-rule test: near 52-week high + improving fundamentals. Predeclared 2026-11-21 BEFORE it was run

Context: in COMBO_RETURN_TEST (FINDINGS 7q) the screens closest to this idea (C5 earnings+breakout, C2 growth+trend) showed a few points of 12-month edge but did not clear the rule. This test removes the multiplicity of six screens by fixing ONE rule and judging it on pooled held-out data with a more conservative resampling. It cannot remove the fact that C5/C2 results were already seen; that is stated, not fixed.

## The rule R0 (fixed)
At a month-end reference date, select a band stock if ALL hold: close >= 0.95 x its 252-bar high (hi52 >= 0.95); AND (PAT YoY >= 25% OR turnaround from a loss); AND revenue YoY >= 10%. (Revenue condition added versus C5 to make the fundamentals "improving" on both lines; volume condition dropped.) Rows with a missing input are not selected. Nothing is fitted.
Same universe, windows, outcomes, costs and treatment of stopped names as COMBO_RETURN_TEST_PREDECLARED.md: 12-month buy-and-hold after 0.35% each way, winsorised at +300%; HOLDOUT 2022-07..2023-09, LATE 2023-10..2025-09, EARLY 2019-02..2020-12 (original-list universe), DISCOVERY 2021-02..2022-06 reported separately.
## Statistics (all pre-fixed)
- Primary: pooled held-out (HOLDOUT + LATE + EARLY) mean 12m excess return of the selected rows vs the same-month band average (paired by month). 95% CI by a month-block bootstrap (resample months with replacement, 5,000 draws) because stocks move together within a month; the symbol-clustered CI is shown beside it.
- Versus trend-only (close >= EMA200 and 6m return > 0): same pooled statistic.
- Non-overlapping check: 12-month holding periods overlap across monthly entries, so the pooled statistic is also computed for each of the 12 calendar-month offsets (entries every 12th month only); report how many of the 12 are positive, and the range.
- Sensitivity grid (reported, never used to choose): hi52 threshold {0.90, 0.95, 0.98} x PAT YoY threshold {15, 25, 40} with revenue YoY >= 10: pooled held-out excess for each of the 9 cells vs the band and vs trend-only.
- Also reported: 6m excess, share touching +50% within 12 months vs band, per-window numbers, selection counts, the share of band months with at least 5 selections.
## Pass rule (all required)
(1) pooled held-out excess vs band: point > 0 and the month-block 95% CI lower bound > 0; (2) pooled held-out excess vs trend-only: point > 0; (3) at least 8 of the 12 non-overlapping offsets positive; (4) at least 7 of the 9 sensitivity cells positive vs the band; (5) positive in at least two of the three held-out windows. 
## Outcome handling
PASS means only: "worth a no-money forward log", never "tradable". FAIL or PARTIAL means the idea shows no robust edge in this data. Known limits: hindsight-biased early universe, 2019-2026 only, small-cap bull-run dominated, rule seen in earlier test.
