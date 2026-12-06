# Ten-year price/participation anatomy: 2x within two years

Written before the new ten-year run on 2026-11-28. Earlier 2021–2025 2x/1y findings have already been inspected, so this is a broader historical robustness check, **not** an untouched validation set.

## Data boundary

Use month-end entries **2014-10 through 2024-09** (120 months), with the local adjusted price panel through 2026-10-30. The panel contains historical and stopped symbols. Require >=260 prior symbol bars, raw close >= Rs 10, and 50-bar average rupee turnover >= Rs 20 lakh. This is a dated **liquid NSE price universe**, not a >Rs 3,000 crore universe: the local PIT market-cap proxy begins only in 2018-05, and older shares outstanding are not available. Do not call the ten-year cohort a PIT-cap-filtered result.

## Outcome and controls

Reference = next symbol-session adjusted open * 1.0035. Winner = a later adjusted close at least 2x the reference among the next **504 symbol trading bars**. Require all 504 subsequent bars for the primary sample and flag any factor transition not verified by the panel. Report censored, missing, and unverified-action counts. Show a conservative sensitivity treating censored no-touch rows as failures, without inventing terminal sale proceeds. Peak touch is not a realizable portfolio exit; dividends, impact and tax are excluded.

At each entry compute only prior-bar features: 63/126/252-bar returns, close versus EMA200, distance from trailing 252-bar high/low, 63-bar volatility, 20/120-bar rupee-turnover ratio, 20/120-bar share-volume ratio, and 50-bar turnover level. Form three turnover-level bands **within each entry month** and compare winners with non-winners from the same month/band. Do not test a high-RS rule. Fixed binary descriptions: prior 126-bar return > 0, above EMA200, within 5% of high, turnover ratio >= 1.5, volume ratio >= 1.5, and top 20% volatility in the month/turnover band.

Report all years, 2014–2017 / 2018–2020 / 2021–2024 eras, and per-year rates. A common trait should have the same signed matched winner/control gap in each era, not just in the pooled data. Count unique winning stocks by their first qualifying winning entry as well as monthly entry rows. This study answers whether prior price/participation traits persist across more regimes. Fundamentals and >Rs 3,000 crore PIT-cap conclusions remain limited to the shorter post-2018 cohorts.

## Post-result cap-proxy subset

After the ten-year all-liquid price results were seen, apply the user's standing >Rs 3,000 crore PIT-cap-proxy condition to the completed rows where the existing cap table has `pit=true` (earliest 2018-05). Recompute the same fixed feature contrasts within month and cap bands. This is a separately labelled, post-result subset analysis, **not** a ten-year >Rs 3k result or independent validation. Report cap-source coverage by year and any changed signs.
