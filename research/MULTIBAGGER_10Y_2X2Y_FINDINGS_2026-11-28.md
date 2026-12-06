# Ten-year multibagger anatomy: 2x within about two trading years

Run: 2026-11-28. **Descriptive, not a strategy backtest or an untouched holdout.** The target is an adjusted close at least 2x the next-symbol-session adjusted open plus 0.35% cost within the following **504 symbol trading bars**. The median completed window spans 745 calendar days; 460 of 135,662 completed rows span over 900 days because some symbols did not trade every session. Peak touch is not an executable exit, and this is not exactly two calendar years.

## Coverage: two distinct populations

| Population | Dated entry period | Complete entry rows | Distinct stocks with a 2x opportunity | Meaning |
|---|---|---:|---:|---|
| Liquid NSE price universe | **2014-10 through 2024-09**, 120 months | 135,662 | 1,729 | Price >= Rs 10, prior 50-bar turnover >= Rs 20 lakh/day, >=260 prior bars; **no market-cap gate** |
| PIT-cap-proxy subset >Rs 3,000 crore | **2018-05 through 2024-09**, 77 months | 34,656 | 611 | Same price filters plus then-known filing-derived cap proxy >Rs 3k crore; **not a ten-year cap-filtered result** |

The price panel contains 3,989 historical symbols, including stopped histories; 2,121 distinct symbols supply at least one complete, gate-passing entry in the ten-year price universe. The cap-proxy source has no `pit=true` rows before **2018-05**. Its shares outstanding are estimated from then-known PAT/EPS filings rather than exchange-certified historical market cap, and 2018 coverage starts sparsely. Therefore the ten-year result cannot answer a ten-year **>Rs 3,000 crore** question with certified PIT cap data. The cap subset is a separately disclosed post-result check.

## How frequently did a 2x opportunity occur?

The 10-year liquid-price cohort has **44,724 winning entry rows of 135,662 (33.0%)**, but the same stock can contribute many monthly entries, so this is not a per-stock success rate or a portfolio return. Entry-year rates varied sharply: 2014 (Oct–Dec) 22.1%, 2015 28.5%, 2016 36.5%, 2017 14.4%, **2018 6.1%**, 2019 34.0%, **2020 64.9%**, 2021 36.8%, 2022 47.9%, 2023 45.1%, and 2024 (Jan–Sep) 14.7%. The 2020 rebound is a major driver of the pooled rate. A strategy did not have advance knowledge of the best entry months or the later high.

Among complete rows in the >Rs 3k cap-proxy subset, 10,818 of 34,656 (31.2%) touched 2x. The rate declines by entry cap: **36.4%** at Rs 3k–10k crore, **29.6%** at Rs 10k–30k crore, **23.0%** above Rs 30k crore. This size gradient repeats the shorter-horizon finding, but each bucket's realized drawdown, implementation capacity and final return still require separate analysis.

## What was common before entry?

The following prevalences compare winners with non-winners from the **same entry month and prior-turnover band** in the full liquid-price universe. They describe frequency, not predictive accuracy after costs.

| Pre-entry condition | Winners | Matched non-winners | Unadjusted 2x-rate lift | Across years |
|---|---:|---:|---:|---|
| Top 20% 63-bar volatility within month/turnover band | 22.1% | 19.0% | 1.10x | Positive matched gap in every entry year, but often small |
| 20/120-bar turnover ratio >=1.5 | 22.9% | 21.2% | 1.09x | Negative matched gap in 2014, 2019, 2024 |
| 20/120-bar raw-volume ratio >=1.5 | 20.4% | 19.4% | 1.09x | Negative in 2014, 2019, 2021, 2024 |
| Positive prior 126-bar return | 60.9% | 57.2% | 0.99x | Matched gap negative in 2019–2020 |
| Above EMA200 | 60.1% | 56.2% | 0.98x | Matched gap negative in 2019–2020 |
| Within 5% of 252-bar high | 14.5% | 13.9% | **0.87x** | Not a stable 2x/2y characteristic |

The pooled prevalence gaps and unadjusted lifts can point in different directions because market regimes and turnover levels have different base rates; neither should be treated as a strategy estimate. At each of the **1,729 distinct winning stocks' first qualifying winning entry**, only **50.7%** had a positive prior six-month return, **48.6%** were above EMA200, **12.0%** were within 5% of a 52-week high, and about **31%** had a high turnover or raw-volume ratio. No tested pre-entry technical trait is shared by nearly all winners.

Higher relative volatility is the most consistent price-only *description*: its matched gap is positive in all entry years and in all three eras (2014–2017, 2018–2020, 2021–2024). Its unadjusted lift is only **1.10x** overall, and high volatility is a risk exposure, not evidence of positive expected portfolio returns. Excluding the unusually strong 2020 entry year and the 460 windows longer than 900 calendar days leaves the same direction (lift **1.11x**). The cap-proxy subset from 2018-05 also has a positive volatility gap (lift **1.17x**); turnover is modest (1.10x), near-high below the base (0.94x), and positive prior return / above-EMA200 roughly at the base (~1.0x). None establishes a useful selection rule.

## What changed from the one-year study?

The earlier 2021–2025, 2x-within-252-bars study found stronger prior-trend and volatility differences. Extending the target to 504 bars and adding 2014–2020 makes **prior momentum, above-EMA200 and near-high much less distinctive**. This is evidence that apparent “common characteristics” depend heavily on the chosen outcome horizon and regime. High volume does not become a universal requirement at the longer horizon.

## Limits and next decision

- Of 139,678 gate-passing ten-year candidate rows, 135,662 have complete, action-clean windows. **3,092** are censored without a prior 2x touch, **632** are censored after a 2x touch, **287** have an unverified adjustment event, and **5** lack a next open. Treating censored no-touch rows as failures changes the full-universe rate from 33.0% to 32.5%, but it does not reproduce delisting proceeds or cash accounting.
- The panel includes stopped names but is not an exhaustive certified NSE listing/security master. Corporate actions and demerger entitlements are not fully certified. Splits can distort raw share-volume ratios; rupee turnover is the safer participation measure. Dividends, market impact, failed orders, taxes and realized exits are absent.
- The 10-year analysis is **price only and not >Rs 3k-cap filtered**. PIT fundamentals and cap estimates do not span its first 3.5 years. Older fundamentals, sectors, delivery volume, order-book data and institutional holdings are not tested here.
- The ten-year check was requested after the 2021–2025 results were inspected. It is a robustness study, **not** independent out-of-sample proof. A trading rule must be frozen and evaluated with executable entries/exits and forward observations. No change to the live quant system is justified from these descriptive frequencies alone.

Reproducibility: `MULTIBAGGER_10Y_2X2Y_PROTOCOL_2026-11-28.md`, `scripts/study_multibagger_10y_2x2y.py`, `multibagger_10y_2x2y_2026-11-28/` (all price results), `scripts/study_multibagger_2x2y_cap_subset.py`, and `multibagger_2x2y_cap_subset_2026-11-28/` (shorter cap-proxy subset). Each stock's first winning entry is in the corresponding CSV; source hashes and full signal tables are in the output folders.
