# Fundamental + technical combinations for forward AVERAGE return (not multibaggers): predeclared 2026-11-21 BEFORE any combination was evaluated

User hypothesis: price action plus fundamental change is a strong combination for catching good moves early. Target changed from 3x/3y to the forward return of the stock over 6 and 12 months. This is the sixth+ battery on this data; multiplicity is disclosed and the pass rule is strict.

## Universe and windows
Band rows (PIT market cap Rs 2,000-20,000 cr, mcap rank > 100, liquid, >= 5 strict filings, non-financial), month-end reference, entry next open, corrected margins (v5c) for 2021+ and the combined v5c + 2017-2019 store for early rows.
- DISCOVERY entries 2021-02..2022-06 (reported for completeness, never used to pick)
- HOLDOUT entries 2022-07..2023-09
- LATE entries 2023-10..2025-09 (12-month outcomes mature by 2026-09)
- EARLY entries 2019-02..2020-12, original-list universe only (the hindsight-biased universe disclosed in FINDINGS 7p)
## Outcome
Buy-and-hold forward return from the next-open fill (+0.35% cost) to the close 126 bars (6m) and 252 bars (12m) later (-0.35% cost), no stops; returns winsorised at +300% for means; a stock that stopped trading before the horizon is marked at its last close with a further -50% haircut; rows whose horizon runs past the end of data while still trading are excluded.
## Combinations (rule screens; all must hold; rows with a missing input are not selected; nothing is fitted)
C1 value + trend: 0 < P/E <= 25 and price >= EMA200 and 6m return > 0
C2 growth + trend: (PAT YoY >= 25% or turnaround) and revenue YoY >= 15% and price >= EMA200 and price >= 0.85 x 52w high
C3 margin inflection + trend: margin above its own history (opm_vs_hist_bps > 0) and margin YoY >= +100 bps and revenue YoY >= 10% and price >= EMA200 and 3m return > 0
C4 growth at a reasonable price + trend: 0 < P/E <= 25 and PAT YoY >= 15% and price >= EMA200 and 6m return > 0
C5 earnings + breakout (CAN SLIM-like): price >= 0.95 x 52w high and turnover ratio (20/120 bar) >= 1.2 and PAT YoY >= 25%
C6 cheap + small + trend: 0 < P/E <= 25 and market cap < Rs 8,000 cr and price >= EMA200
BASELINE T (technical only): price >= EMA200 and 6m return > 0.   BASELINE B: all band rows of the month.
## Statistics
For each window and combination: mean 12m (and 6m) return of the selected rows minus the mean of all band rows in the same month (paired by month), symbol-clustered bootstrap 95% CI; the same versus baseline T (does adding fundamentals beat trend alone?); share of selected rows with +50% or more within 12 months (touch of the adjusted close at any of the 252 bars) versus the band; selection counts (a window with fewer than 100 selections is reported as insufficient and cannot pass).
## Pass rule (a combination must clear ALL)
(1) 12m excess return vs the band: point estimate > 0 and 95% CI lower bound > 0 in HOLDOUT and in EARLY; (2) point estimate > 0 in LATE; (3) 12m excess vs baseline T: point estimate > 0 in HOLDOUT, LATE and EARLY (fundamentals must add to trend alone). Six combinations x several windows is a multiplicity burden, so a single pass is weak evidence and would only justify a no-money forward ledger.
If no combination passes, the conclusion is that fundamental + technical combinations of these kinds show no robust edge in this data, and the project stops.
