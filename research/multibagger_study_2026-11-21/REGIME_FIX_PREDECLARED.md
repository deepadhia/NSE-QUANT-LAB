# Regime / volatility fix for rule R0: predeclared 2026-11-21 BEFORE it was run

## Problem
R0 (near 52-week high + improving earnings) beat random band picks by +22pp (2023) and +35pp (2024) but by -0.8pp (2025) and -4.7pp (2026 YTD), and trailed the Nifty 500 because the whole mid/small-cap universe fell. 7y (descriptive) found: the momentum / near-high premium vanished for entries in 2024H2-2025H1; the losing picks were the high-volatility ones (>50%) and the tiny-base earnings jumps (PAT growth >200%).

## The trap in "fixing" this
Any filter chosen by looking at 2024-07..2025-09 is fitted to that window. Its improvement there is NOT evidence. Evidence needs data the filter was not fitted on. Three independent sources exist:
1. 2007-2018 price-only history (the price component of R0, never used to pick R0 or the diagnosis; includes the 2008 crash, 2011, 2013 and 2018 small-cap drawdowns). No fundamentals exist there, so only price/regime/volatility ideas can be tested; the earnings-base idea cannot.
2. Entries 2025-10..2026-10 (never in any test; small, 6m outcomes only up to 2026-04 entries).
3. The forward log (the only truly unseen data).

## Candidates (five, all fixed now; none tuned; the multiplicity is disclosed)
Price-only near-high set NH = hi52 >= 0.95 inside the liquidity band (traded-value rank 101-700, price >= Rs 10, stopped names kept with the study's 50% haircut variant), non-financial, exit XB, costs as in the 20y study, outcome ret_XB_haircut. Excess for a state = mean over months of (mean NH return - mean band return that month), CI by month-block bootstrap (2000 draws).

Regime states, all measured at the month-end signal date with data up to that day only:
- G1 Nifty 500 above its own 200-day average (on / off).
- G2 Nifty 500 trailing 6-month return > 0 (on / off).
- G3 universe momentum: median 6-month return of the month's band rows > 0 (on / off). Meant to catch a small-cap sell-off that the Nifty 500 misses (2025).
- G4 volatility cap: NH picks with 3m volatility <= 0.50 vs > 0.50 (the 0.50 comes from 7y, so it is fitted there; the 2007-2018 run is its out-of-sample check).
- G5 fragility check of G4: same split at the 2007-2018 median volatility of NH picks (no fitted number).

## Eras
INDEP 2007-02..2018-12 (the verdict era, never used for any R0 choice); SEEN 2019-01..2025-09 (consistency only, already used); UNSEEN 2025-10..2026-04 (reported if rows exist; thin).

## Decision rule (frozen)
A candidate is called SUPPORTED only if, in INDEP: the "bad" state excess (G1-G3 off; G4/G5 high vol) is below the "good" state excess AND the difference has a month-block 95% CI that excludes 0 (so a fade-in-bad-state is real, not noise), AND the same sign holds in SEEN. If SUPPORTED it is ALSO applied (frozen, no retuning) as a gate to the R0 fundamentals picks 2019-02..2025-09 and to the unseen months, and reported next to ungated R0 (excess vs band, picks kept, loss share, and the worst year). Not SUPPORTED means: the filter is a hindsight fit, do not use it. A candidate that is SUPPORTED in INDEP but cuts R0's 2019-2025 edge by more than half is reported as such, not adopted.
Gates cost trades: report the share of months in the "off" state; if a gate is off more than 50% of months in INDEP it is a different strategy (mostly cash), say so.

## What stays open
Price-only regime evidence from a different liquidity universe than R0's market-cap band; no fundamentals before 2019, so the base-effect idea and the combined R0 gate cannot be tested before 2019; only the forward log can settle it.
