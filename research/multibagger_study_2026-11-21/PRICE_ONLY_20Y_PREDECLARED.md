# 20-year price-only multibagger test: predeclared 2026-11-21 BEFORE any pre-2020 row was featurised or scored

Why: company financials exist only from Dec 2019 (VERIFIED, only 66 pre-Dec-2019 filings in v5), so the fundamental-inflection thesis cannot be tested earlier. Prices exist 2006-01..2026-10 for 3,989 symbols including 831 that stopped trading. This study asks a narrower question that the data CAN answer across several market regimes: does a price/volume-only ranking find stocks that go on to make 3x (and 2x) within 3 years?
It does NOT test the user's fundamental-inflection / margin-expansion idea. A pass here would support a price-based finder only.

## Universe (month-ends 2007-02 .. 2026-09; every month-end where the symbol traded on the last session)
Non-financial (data/metadata/financial_symbols.json excluded), raw close >= Rs 10, >= 260 bars of history, 50-bar mean traded value >= Rs 10 lakh, and 50-bar traded-value rank (within the month, among such names) between 101 and 700. This is a liquidity-rank stand-in for mid/small caps because market cap does not exist before 2020; it is NOT the Rs 2,000-20,000 cr band and will include smaller companies. Delisted/stopped names are INCLUDED. Rows with an unexplained price-adjustment-factor change between 252 bars before the month-end and 756 bars after entry are excluded (data-quality guard; counts reported).

## Outcomes
Entry = next open x 1.0025. hit3 = adjusted 5-bar-median price touches 3.0x within the next 756 bars; hit2 = touches 2.0x. Rows are CENSORED (excluded from hit-rate tests) only if the 756-bar window runs past the end of the panel while the stock is still trading; a stock that stopped trading is NOT censored (its truncated window is a complete, terminal outcome, so dead names count as non-winners unless they touched the multiple before stopping). Symbols that merely renamed would be a false "stop"; share of rows from stopped names reported.
Secondary: trade return under exit XB (-25% stop until +30% peak gain, then -35% trail from peak; close-based trigger, next-open fill, 756-bar cap, 0.35% each side) as in part 2, winsorised at +400%; sensitivity with a -50% terminal haircut for stopped names still held at their last bar.

## Features (price/volume only, all as of the month-end close)
r6 (126-bar return), mom12_1 (close[k-21]/close[k-252]-1), hi52 (close / 252-bar max), vol3m (63-bar annualised log-return std), turn_ratio (20-bar / 120-bar mean traded value), liq (50-bar traded-value rank, smaller = smaller company).

## Candidate scorers (equal-weight sum of within-month percentile ranks; NOTHING fitted; signs fixed here)
- SA Momentum: +r6 +mom12_1 +hi52
- SB Small momentum: -liq(smaller better) +r6
- SC Quiet breakout: +hi52 +turn_ratio -vol3m
- SD Small, strong, near high: -liq +r6 +hi52
Selection = top 10% by score per month-end.

## Eras (entries) and the protocol
- DEV 2007-02..2013-12: compute top-decile hit3 lift (symbol-clustered bootstrap 95% CI) for all 4 candidates. Choose the ONE candidate with the highest point lift among those whose CI lower bound is > 1.0. If none qualifies, STOP and report that no price-only candidate shows an edge in DEV.
- VAL 2014-01..2019-12: the chosen candidate only, run ONCE.
- TEST 2020-02..2023-09: the chosen candidate only, run ONCE. (SB/SD share their idea with the reduced composite that failed on 2020 entries in BAND_UNTOUCHED2020, so TEST is not independent information for them; disclosed.)
PASS = hit3 lift 95% CI lower bound > 1.0 in BOTH VAL and TEST. PARTIAL = in exactly one. FAIL = neither. Reported alongside (not in the verdict): hit2 lift, XB paired excess vs the same-month universe, deciles, months better, lift by calendar year, stopped-name share, all four candidates in all eras (labelled as not used for selection).
No parameter, scorer or threshold is changed after seeing VAL/TEST. Four candidates were tried in DEV; that multiplicity is disclosed. This is the sixth battery of the multibagger study.
