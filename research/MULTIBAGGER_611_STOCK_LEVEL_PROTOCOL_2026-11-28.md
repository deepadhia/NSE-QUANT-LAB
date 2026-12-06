# Stock-level anatomy of the 611 >Rs 3,000 crore 2x/2y winners

Written before this stock-level run on 2026-11-28. The cohort and aggregate trait results were already observed in `multibagger_2x2y_cap_subset_2026-11-28/`, so this is a **descriptive deep dive**, not a fresh holdout or rule discovery.

## Cohort and timing

Use each distinct winning symbol's **first** >Rs 3,000 crore PIT-cap-proxy, liquid, >=260-history, complete-window month-end entry that later reached 2x within 504 symbol trading bars. This first *winning* entry is chosen with hindsight; it is not an ex-ante signal. Retain its exact decision date, next-session adjusted open plus 0.35% reference, first adjusted close >=2x and date, highest adjusted close and date, 504th close return, and pre-entry price/turnover traits. No current-list membership substitution.

Report distinct-stock counts, time to double (<=126, <=252, 253–504 bars), peak 2–3x / 3–5x / >=5x, whether the 504th close remains >=2x, and whether it is below the entry reference. Summarize by first-winning-entry year and entry market-cap band. Describe how many had prior six-month positive return, above-EMA200, near high, turnover/volume >=1.5. Classify price-path starts into established advance (positive 126-bar return and above EMA200), rebound (both absent), and mixed. These are descriptive, with non-winner controls from the existing same-month/cap-band table; do not infer that a winner-only prevalence is predictive.

## Known-at-entry filings

For each first winning entry **and every eligible non-winner entry**, use the local `bitemporal_financials_v5c_plus_pre2020_plus_recent.parquet` store only where a strict, non-quarantined filing was effective by the entry date. Select then-known filings as of that date, use the latest fiscal period, and find a year-ago period 330–390 days earlier for revenue growth, PAT growth/turnaround and OPM change. Record filing date, fiscal period, source, basis, and whether prior-year comparison exists. Do not backfill unavailable filings or call missing evidence a zero. Report coverage by year and compare winner vs non-winner entries only in the **same month and cap band** where both have the relevant metric. Repeated monthly entries mean these are descriptive, not independent-stock tests.

## Integrity

Preserve the earlier output. Flag price-panel adjustment uncertainty, corporate-action economics, symbol mapping and incomplete pre-2020 filings. Verify a sample of entry/2x/peak arithmetic independently against source bars. Save a stock-level CSV, source hashes, summary JSON and a findings note. No live strategy or production data writes.

## Amendment after first filing audit

The first price-path pass was preserved in `multibagger_611_stock_paths_2026-11-28/`. An audit then found **59 of 386** winning-stock prior-year filing pairs used different reporting bases (consolidated versus standalone). This was observed before accepting the fundamental comparison. The second pass excludes mismatched-basis pairs from revenue, PAT and margin comparisons, and also rejects missing or non-positive revenue and missing OPM rather than letting the reused helper's zero fallback silently score them. The second output gets a separate folder. Price-path results are unchanged; report both the coverage loss and corrected comparisons.
