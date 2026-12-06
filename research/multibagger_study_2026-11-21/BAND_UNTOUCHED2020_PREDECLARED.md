# One unbiased test: frozen rule on never-seen 2020 entries. Predeclared 2026-11-21 BEFORE any 2020 row was scored.

Purpose: the user asked for one unbiased test. Everything in parts 1-4 touched entries 2021-02..2026-09 (seen, with several batteries tried). Entries 2020-02..2021-01 were never featurised, scored, or looked at by any model or test, so they are the only untouched data. This test is run ONCE. Whatever the result, the scorer, universe and thresholds below are NOT changed afterwards; a failure is reported as a failure.

## Why a reduced scorer
Features that need a year-ago comparison (PAT growth, turnaround, margin vs own history, P/E on trailing profit) do not exist before Feb 2021 (the code needs >= 5 known quarterly filings). So the full composite cannot be run on 2020. The scorer is the strict subset of the composite's components that can be computed from information known at each 2020 month-end:
- low market cap: rank_pct(-ln_mcap)   (PIT market cap proxy, same construction as before)
- low latest-quarter OPM level: rank_pct(-opm_level) (OPM% of the latest strictly-known quarterly filing; missing -> 0.5)
- high 6-month return: rank_pct(r6)  (126-bar adjusted close return)
score = sum of the three monthly percentile ranks within the month's band, equal weights, nothing fitted. Selection = top 10% by score per month-end. This subset was chosen because these are the three non-history components of the composite (its signs came from the DEV logit directions in 2021-22); it was fixed here, before scoring 2020.

## Universe (same rules as the band study, one relaxation)
PIT market cap Rs 2,000-20,000 cr at the month-end; non-financial; liquid (50-bar mean turnover >= Rs 2m, price >= MIN_PRICE); mcap rank > 100; PIT-flagged mcap. Relaxation: at least 1 strictly-timed filing known (instead of >= 5), because the 5-filing rule is exactly what removes 2020. Month-ends 2020-02-29 .. 2021-01-29 (12 month-ends). Entry = next open + 0.25% slippage (labels) / 0.35% costs (trade paths), as before.

## Outcomes
hit3 (3x within 3y), hit2 (2x within 3y) from S.fwd_outcome (all matured by 2024); trade returns under XA / XB / XC (part-2 definitions), winsorised at +400%.

## Tests and verdict (ONE primary rule)
PRIMARY PASS requires BOTH:
 (P1) top-decile hit3 lift vs the band average of the same months has symbol-clustered 95% CI lower bound > 1.0;
 (P2) XB winsorised-mean excess return per selected trade vs the same-month band average has point estimate > 0 and 95% CI lower bound > 0.
PARTIAL: P1 passes but P2 does not, or the reverse. FAIL: neither.
Reported alongside (not part of the verdict): hit2 lift, XA and XC excess, 2x-share ratio, deciles, months better, and how the same reduced scorer does on the already-seen 2021-02..2023-09 window (descriptive only).

## Known weaknesses stated in advance
- 12 month-ends of one regime (COVID crash and recovery); base rates will be high because most small caps rose, so lifts are compressed and may be noisy.
- Roughly 25-40 selected names per month, about 300 selections, heavily overlapping outcomes; symbol-clustered CI accounts for repeats but not for the common market factor (the same-month paired comparison does).
- Universe uses current-symbol price history (survivorship disclosed in FINDINGS), and the reduced scorer is not the scorer that would be deployed, so a pass supports the style (small, low OPM, positive 6m momentum) rather than the full composite.
