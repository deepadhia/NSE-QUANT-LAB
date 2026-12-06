# Nifty 500 post-inclusion opportunity census — frozen protocol

Frozen before calculating results on 2026-11-27. This is a descriptive price-opportunity census, not a strategy backtest or proof of executable gains.

## Sources and population

- Use a byte-captured copy of `aditya-jha/nse-historical-membership` `index_membership_history.csv`, with SHA-256 and retrieval date. Retain only `index_name = Nifty 500`, `source = press_release`, and `valid_from > 2014-01-01`. These are documented additions, rather than a 2014 snapshot-floor treated as an invented inclusion date. Preserve the source URL on every row. Re-entry is a separate interval; report both intervals and unique stock symbols.
- Price source: local `external/nse_archive/clean_panel_execution_v4_jsll.parquet`, through 2026-10-30. For each addition, require a symbol-matched bar on or after effective `valid_from` and before `valid_to`, within three calendar sessions. Otherwise quarantine the interval, never assume the price from a renamed symbol.
- The entry reference is the first eligible member-session **adjusted open**, since an index change announced in advance could be acted on at the effective session's open. All subsequent outcomes use adjusted closes. This is price return, without dividends, transaction costs, or investor tax; the open/close convention is an observation benchmark, not an assumed fill. The adjusted price basis is not wholly certified.

## Outcomes

- End membership observation at the earliest of the day before `valid_to`, last panel date, or last available symbol bar. Both membership intervals and prices are date inclusive at the start and membership `valid_to` is exclusive.
- Report `end_return_pct` at the last observed member bar and `peak_return_pct` at the highest close after the entry session, plus its date. Also report 2×/3×/5× reach using `peak_close / entry_open >= threshold`.
- Report a second, comparable first-three-calendar-year horizon, ending at the earliest of three years after the addition, membership exit, or data end. Mark `three_year_censored` if the stock is still a member but the panel ends before three years; do not count censored failures in a full-three-year rate. A stock that exits the index before three years has a complete *while-member* outcome of shorter duration and is labelled as such.
- A future unverified `price_adjustment_factor` transition between the entry reference and observed peak/end makes the relevant return uncertain. Flag it and report clean and all-row counts separately; never silently call those values certified.
- Report no index return or investment CAGR. Include entry coverage, source types, missing symbols, and censoring counts. Multi-year opportunity counts are not portfolio returns.

## Secondary view

For stocks already in Nifty 500 on 2021-10-13, measure price returns from that date while they remain members over three calendar years, but label them **incumbents** and do not claim 2021-10-13 is their original index addition date. The main answer is the officially dated addition cohort above.

## Amendment after the first matching audit (before the second calculation)

The direct-symbol pass was preserved in `nifty500_post_inclusion_2026-11-27/` and exposed 34 unmatched addition intervals. The local NSE `lists/symbolchange.csv` maps many older index symbols to the panel's current canonical symbol, including all four unmatched 2021–2023 addition intervals. A second pass may follow a **single, explicit old→new NSE symbol-change row only when the target exists in the panel**, recording both symbols and the source effective date. Ambiguous or missing mappings remain quarantined. This is an identity repair, not a change to the return threshold or horizon. The second pass goes in a new folder; the first pass is not overwritten. The amendment was made after seeing the first pass's coverage and therefore both counts must be reported.
