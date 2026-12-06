# Proof battery, part 4 (live-honest walk-forward over the full data window): predeclared 2026-11-21 before running

Why part 4 exists: the user asked for "proper working proof from 2020 to 2026" after parts 1-3 (BAND_PROOF*_PREDECLARED.md, FINDINGS 7e) returned: overfit tests pass, winner catch modest, ten-slot portfolio FAILS the >=2x-share bar, profits concentrated in 3 trades, one regime.
Everything below is a NEW battery chosen AFTER seeing parts 1-3 results. It is therefore a follow-up, not an untouched holdout, and the number of batteries tried is disclosed in FINDINGS.

## Data limits that bound "2020-2026" (VERIFIED from band_features.parquet)
- Features need >= 5 strictly-timed filings, and filings start with the Dec-2019 quarter, so the first usable month-end is 2021-02. No 2020 entries exist. The usable window is entries 2021-02 .. 2026-09 (68 month-ends), PIT market cap Rs 2,000-20,000 cr.
- 3x/3y labels are matured only for entries <= 2023-09 (CENSORED beyond). Price paths for later entries are marked to the last close in the data (2026-09).
- A real 3x/3y model could not have been fitted live before ~2024 (labels need 3 years). So the walk-forward below uses a 12-month label that matures in a year.

## W0 Scorers (all frozen before running)
1. WF-logit: every 3 months starting at the 2023-02 month-end (2023-02, 2023-05, 2023-08, ... 2026-08; refit months as run), refit L1-logit (same FEATS, same monthly rank-normalisation, C chosen by 3-fold GroupKFold AUC exactly as study_band.fit_models) on rows with entry month <= M-13 months (so every training label's 12-month window is complete at decision time; purge gap 1 month), target = max12 >= 1.5 (touch 1.5x within 252 bars of the next-open fill). Score months M..M+2 with that fit. Training uses ONLY data knowable at M.
   Minimum training window 12 month-ends; first scored month 2023-02 (trained on 2021-02..2022-01).
2. Composite (zero-fit, signs from DEV logit directions): study_band_proof2.composite. Evaluated on all months >= 2022-07 (DEV-fit months excluded).
3. Frozen DEV logit (3x/3y label, supplementary only, same as parts 1-3), months >= 2022-07.
Selection = top 10% of band names by score within each month-end (same as before). Entry = next open + slippage/cost 0.35%.

## W1 Per-selection trade quality vs the same-month band average (paired, exit-aware)
For every band row simulate the trade under three exits fixed in advance (parts-2 definitions, close-based trigger, next-open fill, 756-bar max, 0.35% each side): XA trailing -50% from peak; XB -25% hard stop until +30% peak gain then trailing -35%; XC trailing -30% from entry.
Per row outcome r = trade return (open positions marked at last close).
Metrics (selected top-10% vs all band rows in the same month, pooled over test months, symbol-clustered bootstrap 2000 reps):
 a) winsorised mean return excess (returns capped at +400%, i.e. 5x, to stop one stock deciding) = mean_sel - mean_band
 b) share of trades >= +100% (2x) ratio sel/band
 c) median return excess
 d) win-rate (r>0) difference
Also each excess recomputed after removing the top 5 symbols by selected-trade return (leave-top-5-out) and by calendar half-year of entry.

PASS for a scorer on W1 requires ALL of:
 - (a) 95% CI lower bound > 0 under >= 2 of the 3 exits;
 - (b) 95% CI lower bound of the >=2x share ratio > 1 under >= 2 of the 3 exits;
 - (a) still > 0 (point estimate) after leaving the top 5 symbols out, under >= 2 of 3 exits;
 - in >= 60% of the calendar half-years that have >= 20 selected trades, winsorised-mean excess > 0 under the primary exit XB.
Supplementary (not part of the pass rule): the same metrics restricted to entries <= 2025-09 (>= 12 months of path available), because exit-simulated returns of 2026 entries are barely developed; the composite is also shown on the common window >= 2023-02 so it is comparable with WF-logit.
Reported honestly with multiplicity: 3 scorers x 3 exits x 4 metrics; WF-logit and Composite are the two primary scorers, so primary intervals are also shown at 97.5%.

## W2 Portfolio (user's use case: 10 slots, a minority doubling, ~half stopped, winners 50-60%)
SAME simulator as part 2 (SLOTS=10, MAX_NEW=3/month, equal weight of NAV, highest-score names first, no tax) from fixed start months: 2022-07 (composite only), 2023-02, 2023-08, 2024-02 (WF-logit and composite). Each run to the end of data.
Null: 60 fresh random band selectors per (start, exit) (random score re-drawn each month, i.e. an unskilled stock picker with the same slots/exits); reported per start: scorer terminal NAV multiple, null median and 90th percentile, rank of scorer in null; plus win rate / share >= 2x / stop share / mean winner / mean loser / profit factor / max drawdown, and the same stats with the single best trade removed.
PASS on W2: for a scorer, terminal NAV beats the null median in >= 70% of (start, exit) cells AND beats the null 75th percentile in >= 50% of cells AND stays above the null median with the top trade removed in the primary exit XB for >= 2 of the starts it has.

## W3 Verdict
Build the paper strategy only if a scorer passes W1 AND W2. If only W1 passes: report "selection edge shown, portfolio expression not proven" and propose the forward paper ledger as the next evidence, labelled unproven. If neither: report the evidence does not support building and what failed. The result is reported as run, including every failure.
