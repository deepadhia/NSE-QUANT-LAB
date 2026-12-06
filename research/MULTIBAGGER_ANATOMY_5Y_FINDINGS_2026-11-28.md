# What recent multibaggers shared before their rise

Run: 2026-11-28. **Descriptive, hypothesis-generating research.** This examines all eligible stocks, with no high-RS selection rule. A winner is a later adjusted close at least 2× the next-session adjusted open plus 0.35% cost within 252 subsequent trading bars. The peak is an ex-post touch, not a sale. Decisions run from 2021-01 through the last fully matured month, 2025-09; the price panel ends 2026-10-30.

## Universe and controls

At each month end, require a then-known market-cap **proxy > Rs 3,000 crore** (`pit=true`), at least 260 prior price bars, raw price >= Rs 10, and 50-bar average turnover >= Rs 20 lakh. The proxy infers shares from strict, then-known PAT/EPS filings and multiplies by contemporaneous price; it is not an exchange-certified historical market cap. The corrected v4 panel supplies prices. Compare winners with **all other eligible entries from the same month and cap band** (Rs 3k–10k, 10k–30k, >30k crore) for binary trait prevalence. This controls for the biggest time and size differences, but still does not make winners and controls causally equivalent.

From 38,080 cap-proxy rows, 34,810 have complete, quality-passing 252-bar outcomes **in the seasoned cohort**. They represent 954 distinct stocks; 3,735 entry rows from **483 distinct stocks** reached 2×. A stock may contribute many monthly rows, so the 10.73% entry-row doubling rate is **not** the percentage of independent stocks that succeeded. `first_winning_entry_by_stock.csv` contains each winning stock once. Recent IPOs are analyzed separately below.

## Main characteristics, measured before entry

| Characteristic | Winner entries | Matched non-winner entries | Reading |
|---|---:|---:|---|
| Prior 6-month return > 0 | 76.8% | 66.6% | Positive in all five entry years; common, but also common in controls |
| Above 200-day EMA | 77.4% | 64.9% | Positive in all five years; not sufficient to identify winners |
| Top 20% 63-day volatility within month/cap band | 31.0% | 17.3% | Strongest consistent difference for 2×/1y, but is also a risk trait |
| Within 5% of 52-week high | 27.7% | 23.4% | Small gap; 2025 raw lift fell below 1 |
| 20/120-bar turnover ratio >= 1.5 | 23.7% | 18.7% | Pooled gap disappears in 2024–2025 |
| 20/120-bar share-volume ratio >= 1.5 | 17.7% | 15.7% | Weak; raw volume is split sensitive |

These percentages reweight non-winners to the winners' month/cap-band distribution. Pooled *unmatched* median prior returns were +11.5% vs +4.0% over 63 bars, +23.8% vs +9.8% over 126 bars, and +40.9% vs +24.5% over 252 bars. Winner entries had median cap Rs 7,686 crore versus Rs 12,932 crore for other entries. The 2× row rate falls monotonically by entry cap: **14.7%** for Rs 3k–10k crore, **8.7%** for Rs 10k–30k crore, and **6.5%** above Rs 30k crore. That size ordering holds in each year, though absolute rates move sharply with the market.

The vol/turnover distinction matters: winners' median 50-bar *absolute* turnover was **Rs 25.7 crore/day**, below controls' **Rs 34.7 crore/day**. Recent increased participation, when present, was more informative than simply being one of the largest-volume stocks. Even so, elevated turnover was **not** stable: matched prevalence gap was +2.4, +8.5, +7.0, **-2.2**, +2.4 percentage points in 2021–2025. For 2024–2025 together, high-turnover entry precision was 5.19% versus a 4.91% base rate (lift 1.06), and the matched prevalence gap was approximately zero. Raw-volume ratio was also negative in 2021 and 2024.

Counting each of the **483 winning stocks once**, at its first qualifying winning entry, **345 lacked** the high-turnover condition and **377 lacked** the high-share-volume condition. Another **122** had a non-positive prior six-month return. These traits can tilt frequencies, but none is necessary for a stock to double.

Entry-year base rates and the doubling-rate lift among stocks meeting each trait were:

| Entry year | Base 2× rate | High turnover lift | High volume lift | Near-high lift | High volatility lift |
|---|---:|---:|---:|---:|---:|
| 2021 | 10.8% | 1.27× | 1.17× | 1.00× | 1.50× |
| 2022 | 7.4% | 1.79× | 1.54× | 1.29× | 1.20× |
| 2023 | 26.0% | 1.26× | 1.18× | 1.04× | 1.62× |
| 2024 | 4.9% | **0.98×** | **0.99×** | 1.10× | 1.30× |
| 2025 | 4.9% | 1.19× | 1.08× | **0.83×** | 1.87× |

The 2023 rally contributes 1,899 of 3,735 winning rows, so any pooled feature result must be read alongside the year-by-year table. Positive prior return, above-EMA200 and within-band higher volatility have positive matched winner/control gaps in all five years. Near-high has only a negligible matched gap in 2025. No tested technical feature catches most winners *and* rejects most non-winners.

## Fundamentals where available

The existing strict-filing `band_features` table matches **20,165 of 34,810 rows (58%)** and 2,574 of 3,735 winning rows (69%). It mainly covers seasoned non-financial Rs 3k–20k crore stocks, so these differences **cannot** be asserted for every >Rs 3k crore multibagger. Among matched rows, winner vs non-winner medians are: revenue growth **16.4% vs 12.4%**, PAT growth **27.9% vs 12.4%**, year-on-year operating-margin change **+75 vs +2 basis points**, and P/E **24.6 vs 32.4**. Filing age is the same median, 46 days.

Within matched month/cap controls, revenue growth >=20% appeared in **43.0% vs 35.9%**, PAT growth >=50% or a turnaround in **41.4% vs 29.5%**, and margin expansion >=200 bps in **39.6% vs 29.7%**. Revenue and PAT-growth gaps are positive in every entry year. Margin's gap is positive but tiny in 2022 and 2025; P/E <=20 has a slightly negative gap in 2025. Crucially, **no single aggressive fundamental threshold covered a majority of winners** at the measured entry.

## More extreme winners: 3× within three years

An exploratory severity check on 2021–2023 entries has 16,678 complete 756-bar outcomes; 3,736 rows / **321 distinct stocks** touched 3×. Another 2,347 entries were censored and are excluded from this check. The same pre-entry near-high condition had **0.99×** the base 3× rate, above-EMA200 **1.03×**, high-turnover **1.18×**, and within-band high volatility **1.18×**. The 2×/1y characteristics weaken for the more extreme 3×/3y target. This check was added after viewing the 2× results and is **not** independent validation.

## Recent IPOs and the remaining coverage gap

The >=260-bar history gate would omit many new listings, so the separate 60–259-bar cohort was checked with the same >Rs 3,000 crore cap proxy and 2×/252-bar outcome. It has **1,772 complete entry rows, 178 winning rows, and 53 distinct winning stocks**. Twenty-six of those 53 also appear as later seasoned winners; the two cohorts together contain **510 distinct winners**. The median first winning entry in this short-history group came after only **91 trading bars**. Only 21 of its 53 first winning entries even have the 120-bar history needed for a like-for-like turnover ratio; among those, 15 had a ratio below 1.5. Consequently, a universal rule requiring long trading history or a turnover surge would miss or misclassify many IPO-stage opportunities.

Cross-check against the earlier 2024–2025 all-history Rs 3k+ census: that census found 213 distinct winners. The current seasoned and short-history cohorts recover **202 of those 213**. The remaining 11 are largely entries before 60 bars, censored observations or price/turnover exclusions; KESORAMIND fails the price/turnover gate. They are visible exclusions, **not** non-winners. The larger all-NSE universe also has stocks without a reliable PIT cap proxy, which this study cannot characterize under the user's Rs 3k threshold.

## What to do with this evidence

The clearest broad profile is **smaller within the Rs 3k+ universe, already off its lows, somewhat more volatile, and often showing improving earnings**. High volume is neither necessary nor consistently discriminative. This is a population description, **not** a profitable stock-picking rule. The pre-existing 2024–2025 winner-anatomy study also found that its best single entry-time feature reached only about AUC 0.62 and no rule reliably isolated doublers. Any proposed factor combination would need a frozen forward test, executed exits and position sizing; fitting it on these same winners would recycle the answer.

## Integrity and limitations

- The primary seasoned sample sets aside 2,087 short-history rows for the separate IPO check, and excludes 39 price/turnover failures, 22 missing entry bars, and 33 rows with unverified adjustment transitions. There are 1,031 censored entries without a prior 2× touch and 58 censored entries that had touched 2×. Treating every censored no-touch as a failure moves the seasoned row rate from 10.73% to 10.57%; the 2025 cohort is most affected by the panel end.
- The v4 price panel and PAT/EPS-derived cap proxy are research-grade, not certified for all demergers, delistings and economic entitlements. Dividends, market impact, exits, and terminal-event economics are not in this price-opportunity outcome.
- The 2021–2025 period is dominated by the 2023 rally and lacks an independent final holdout. Month-block bootstrap intervals for selected pooled lifts do not remove repeated-symbol dependence or prior research selection. The results should not be used to claim an unbiased future edge.
- Historical sector, order-book, shareholding, delivery-volume and institutional-flow data are incomplete here; no claim about those traits is made.

## Reproducible outputs

- `MULTIBAGGER_ANATOMY_5Y_PROTOCOL_2026-11-28.md` records the definitions and user clarification before the first successful run.
- `scripts/study_multibagger_anatomy_5y.py` writes the primary cohort and tables to `multibagger_anatomy_5y_2026-11-28/`.
- `scripts/study_multibagger_anatomy_3x_check.py` writes the disclosed secondary check to `multibagger_anatomy_3x_check_2026-11-28/`.
- `scripts/study_multibagger_anatomy_recent_ipo.py` writes the separately analyzed short-history cohort to `multibagger_anatomy_recent_ipo_2026-11-28/`.
