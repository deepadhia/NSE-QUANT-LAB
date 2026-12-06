# Five-year multibagger anatomy: frozen analysis protocol

Written 2026-11-28 before running this new analysis. The user then clarified, before the first successful run, to study **all common characteristics**, without a high-RS-focused test. The protocol below reflects that clarification. This is descriptive research, not an untouched holdout or a strategy backtest. Earlier studies inspected overlapping 2021–2025 outcomes, so all findings here are hypothesis-generating.

## Cohort and outcome

- Month-end decisions from 2021-01 through 2025-10, with a full 252-trading-session follow-up required for the primary comparison. Include only NSE panel stocks with a market-cap **proxy > Rs 3,000 crore at that month-end** and `pit=true` in the already-built `mcap_monthly.parquet`. The proxy uses only then-known strict filings, but it is inferred from PAT/EPS rather than an exchange-certified historical cap. Require at least 260 prior price sessions, raw close >= Rs 10, and 50-session average turnover >= Rs 20 lakh for the main investable cohort. Report counts before and after each gate, by calendar year.
- Use the local corrected v4 adjusted price panel, next-session adjusted open * 1.0035 as the reference, and subsequent adjusted closes for the following 252 trading sessions. A winner has any such close >= 2x the reference. Report peak-touch and 252-session end-return separately. No claim that a peak was captured. Require the same 252-session outcome window for winners and controls. Count/flag symbols whose price history ends early or whose action adjustment is unverified; give a conservative sensitivity that treats early endings without a prior 2x touch as failures.
- Keep all entry rows for matched comparisons; also report unique winners and use the first winning entry per stock for examples so repeated monthly opportunities do not masquerade as independent stocks.

## Entry-time features (no future bars)

- Prior price path: 63-, 126- and 252-session adjusted close returns; distance to the 52-week high and low; close versus EMA200; and 63-session realized volatility. Report their distributions without choosing a high-RS gate.
- Volume/participation: 20-session / 120-session mean **turnover** ratio and raw-volume ratio. High participation = turnover ratio >= 1.5; use turnover as the primary split-resistant measure. Report volume ratio separately because splits can distort share volume. Also show 50-session average turnover level.
- Size: PIT cap at entry, with bands Rs 3k–10k cr, 10k–30k cr, >30k cr.
- PIT fundamentals where the earlier `band_features` table has a matching symbol/month (principally Rs 3k–20k cr non-financials): revenue growth, PAT growth/turnaround, margin level/change, P/E, filing age. Report coverage and never extrapolate the subset to all >Rs 3k stocks.
- Fixed descriptive binary comparisons: 6-month return > 0, within 5% of 52-week high, above EMA200, turnover ratio >= 1.5, raw-volume ratio >= 1.5, volatility in the top 20% of the same month/cap band. Compare each with **all eligible non-winner entries in the same calendar month and cap band**. Report winner feature prevalence, matched non-winner prevalence, and winner rate/lift among signaled rows. These thresholds are summaries, not a selected strategy.

## Stability and interpretation

- Present 2021–2023 and 2024–2025 separately and each year individually. A pattern is called consistent only if the sign of the matched winner-vs-control gap is positive in at least four of five entry years and in both pooled eras. Report the gap for every predeclared feature, including negative results.
- Use month-block bootstrap intervals for the three fixed comparisons of near-high, turnover and above-EMA200. A feature is at most a research lead; the overlapping months/stocks and earlier study inspection mean its interval is not proof of a tradable edge. Report missing feature rates, censoring, cap-proxy limits, corporate actions, and no-dividend / impact-cost limits.
- Do not modify live strategy or use this same period to tune and then claim validation. Any proposed rule needs a frozen later forward test.

## Exploratory severity check added after the 2x first pass

After the main 2x results were inspected, repeat the **same fixed characteristic table** for a 3x touch within 756 subsequent symbol bars among matured 2021–2023 entries, with the same >Rs 3,000 crore entry proxy and tradeability gates. This is explicitly a post-result sensitivity, not independent validation. Report its smaller cohort, censoring, and whether 2x traits weaken or change sign. Preserve the original 2x output.

## Recent-IPO coverage check added after reconciliation

The main >=260-bar history gate excluded 20 of the prior 2024–2025 >Rs 3,000 crore winner stocks, almost all recent IPOs. To answer the user's request for all multibaggers without silently discarding them, analyze the <260-bar cap-proxy rows as a **separate cohort**, with >=60 history bars, raw price >=Rs 10 and turnover >=Rs 20 lakh based on up to 50 available bars. Reuse the identical 2x/252-bar outcome. Report counts and listing age; compare prior return/turnover only where enough bars exist. Do not pool IPO trait prevalences with the seasoned cohort or claim independent validation. Preserve the original result and disclose any remaining missing-cap/shorter-history names.
