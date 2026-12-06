# Proof battery, part 2: predeclared 2026-11-21 before running (after part 1 results were seen)

Part 1 (BAND_PROOF_PREDECLARED.md) result summary that motivates this: P1-P4 passed; the zero-fit composite lifted HOLD 3x frequency more (1.85) than the fitted logit (1.48); P5a/P5b "failed" against an unfair null (independent random stock-months spread over many more distinct stocks than a persistent score that re-selects the same names). Part 2 fixes the null and tests the user's actual use case. Part-1 failures are reported as failures; part 2 does not replace them, it re-measures them fairly.

## F1 Fair null for winner catch
Persistence-matched random selector: each band symbol gets one random constant score (300 draws); same top-10%/month rule. Re-run P5a (stock-level winner catch), row-level recall and P5b (episode early/late catch) for the frozen logit AND the zero-fit composite against that null. PASS (per scorer) if the observed stock-level recall and the episode early+late share each exceed the null's 97.5th percentile.

## F2 Composite across all periods
Zero-fit composite (equal-weight sum of monthly ranks: low P/E, low ln mcap, low OPM level, high opm_vs_hist_bps, high 6m return, high PAT YoY, high turnaround flag) vs the frozen logit on DEV, HOLD (3x/3y lift) and LATE (12m touch >= 1.5x, 2x lift), top 10%/month. The composite's signs came from the DEV logit's coefficient directions only (7 binary choices, no weights).

## F3 Ten-slot portfolio simulation (user's use case: "10 slots, some doubles, about half stop out, winners average 50-60%")
Entries from 2022-07 (out of sample for the DEV fit) to the end of data (open positions marked to the last close, flagged). 10 slots, equal weight of NAV at entry, at most 3 new buys per month, buy the highest-score band names not already held at the next open after the month-end; slippage + costs 0.35% each side; no tax. Exits fixed in advance (close-based trigger, next-open fill, max hold 756 bars):
- XA trailing -50% from peak close; XB hard stop -25% until peak gain >= +30%, then trailing -35% from peak; XC trailing -30% from peak from entry.
Scorers: frozen logit, zero-fit composite; null = 100 persistence-matched random selectors under the same slots/exits. Metrics: mean trade return, share of trades >= 2x, win rate, stop-hit share, mean winner / mean loser, profit factor, CAGR, max drawdown.
PASS (per scorer) if it beats at least 90% of the null draws on BOTH mean trade return AND share of >= 2x trades under at least 2 of the 3 exit rules.
The user's expectation to check explicitly: win rate 40-60% with some >= 2x trades and positive expectancy.

Decision rule: build the strategy only around a scorer that passes F1 (both measures) and F3, and prefer the zero-fit composite if it passes (nothing fitted). If neither passes, report that the evidence does not support building.
