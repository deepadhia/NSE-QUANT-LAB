# Nifty 500 multibaggers after index inclusion

Run date: 2026-11-27. Price observations end: 2026-10-30. Status: descriptive research, **not** a certified point-in-time strategy backtest.

## Question and measurement

For each dated Nifty 500 addition in the historical membership table, use the effective addition date (`date_added`), take the adjusted open on its first eligible index session as the reference, and observe subsequent adjusted closes only while the stock remains in the index. A 2× stock reaches a later close at least twice the entry reference (+100%). The CSV also contains the highest subsequent close and its date, the close at membership exit or panel end, and the same outcomes within the first three calendar years. These are price returns, excluding dividends, trading costs and tax. They are **observed opportunity**, not executable portfolio profit or CAGR.

Source membership: `aditya-jha/nse-historical-membership` snapshot `index_membership_history_2026-11-27.csv`, SHA-256 `79a46c7cdd171ca47bc516a8f1aa1c4fc9e84b48ada428e9191ccf8017cbe0ee`. Price source: local `clean_panel_execution_v4_jsll.parquet`, SHA-256 recorded in `summary.json`. Every row retains its official index press-release URL. The 2014-01-01 snapshot-floor constituents are **not** treated as additions. The later NSE symbol-change table repaired unambiguous aliases in a second pass; the original direct-symbol result remains preserved for audit.

## Main result

| Cohort | Addition events | Matched events | Unique stocks that hit 2× while members | Qualification |
|---|---:|---:|---:|---|
| Officially dated additions, 2014-02-28 through 2026-09-30 | 632 | 621 | 223 | Unequal follow-up, including recent additions; 11 unmatched events |
| Additions 2021-10-13 through 2023-10-30 | 105 | 105 | 38 | 102 distinct symbols; 2× reached within at most three years while a member |

For the 2021–2023 cohort, 14 distinct symbols reached 3× and 4 reached 5× in the same window. Of 105 addition events, 44 left the index before three years; 4 of those hit 2× before exit. The other 61 had the full three-year membership window and 34 hit 2×. Accordingly, **38/105 is a count of observed while-member opportunities, not a uniform three-year success rate**. Re-entry is a separate event; the cohort contains 102 distinct stock symbols.

For the full dated-addition sample, 490 of the 621 matched intervals have a completed up-to-three-year while-member window; 131 are still too recent. Within the completed set, 165 distinct symbols reached 2×. Across each matched interval's entire observed membership, 223 distinct symbols reached 2×, 132 reached 3×, and 75 reached 5×. Different exposure lengths make these descriptive counts, not comparable rates.

The secondary 2021-10-13 **incumbent** view has 496 price-matched constituents, of which 184 reached 2× over the next three calendar years while members. That date is an observation anchor, **not their original index addition date**, so it must not be merged with the addition cohort as if it were.

## Examples: date added and subsequent return

The table shows selected 2021–2023 additions and Force Motors. `Peak` is the highest adjusted close within three years while still a member; `end` is the adjusted close on the last available member session within three years. These values need not match a realizable sale at the high.

| Stock | Date added | Peak date | Peak return | Three-year/exit end date | Return at end |
|---|---|---|---:|---|---:|
| TATAINVEST | 2022-03-31 | 2024-03-07 | +608.0% | 2025-03-28 | +358.5% |
| JBMA | 2022-09-30 | 2024-02-19 | +523.5% | 2025-09-30 | +250.9% |
| KFINTECH | 2023-03-31 | 2024-12-26 | +472.6% | 2026-03-30 | +215.2% |
| APARINDS | 2023-03-31 | 2025-01-07 | +407.6% | 2026-03-30 | +329.9% |
| ADANIPOWER | 2023-03-31 | 2024-06-03 | +359.2% | 2026-03-30 | +294.9% |
| FORCEMOT | 2025-09-30 | 2026-02-17 | +51.9% | 2026-10-30 | +2.3% |

Force Motors was added to Nifty 500 effective 2025-09-30. Its three-year window is still incomplete; the row ends at the price panel cutoff. It had previously joined Nifty Microcap 250, so it was already inside the Nifty Total Market union before its Nifty 500 inclusion. It is **not** a post-Nifty-500-inclusion doubler in this panel.

## Data quality and limits

- The historical membership compilation is reconstructed from public releases, with documented older-period gaps and inferred intervals. Each addition row used here has `source=press_release`, but this is not a fully certified bitemporal security master. Membership exit dates and re-entries still need independent validation before a production PIT backtest.
- The panel has no price for 11 of 632 addition intervals after alias repair: six have no post-entry close, four have no matching price history, and one starts late. All 105 events in the focused 2021–2023 cohort have a price match.
- The adjusted-price panel's corporate-action basis is not fully certified, particularly for demergers and entitlements. Its action flag found no *unverified factor transition* inside the 621 matched intervals, but that test alone does not prove economic total-return correctness. Extreme or discontinuous stock returns need event-level checking before using this census to validate a strategy or estimate capital growth.
- Peak return is an ex-post maximum. It does not mean an investor knew when to sell. Dividends, slippage, impact, delisting economics and failed orders are outside this census.
- The source dataset and local panel stop in 2026. Results after the panel cutoff are unknown; current or future Nifty 500 composition must not be substituted for historical membership.

## Files

- `nifty500_post_inclusion_alias_audited_2026-11-27/official_additions.csv`: all additions, with `date_added`, `date_removed_exclusive`, source URL, matching method, first eligible price date, peak date/return, end date/return, first-three-year outcomes and quality flags.
- `nifty500_post_inclusion_alias_audited_2026-11-27/incumbents_2021_10_13.csv`: separately labelled incumbent view.
- `nifty500_post_inclusion_alias_audited_2026-11-27/summary.json`: counts and source hashes.
- `NIFTY500_POST_INCLUSION_PROTOCOL_2026-11-27.md`: preregistered measurement and disclosed alias amendment.
