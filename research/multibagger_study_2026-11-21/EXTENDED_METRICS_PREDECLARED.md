# Extended early-visible metrics: predeclared 2026-11-21 before any extended metric was computed

User question: maybe the metrics tested so far are the wrong ones. The raw XBRL files contain far more than the 7 P&L items used (revenue growth, OPM, OPM change, PAT growth, turnaround, P/E, size): quarterly cost structure (materials, purchases, inventory change, employee cost, other expenses, depreciation, finance costs, tax, exceptional items, associates, minorities) and, in ~43% of files (half-year and year-end filings), the balance sheet (borrowings, equity, cash, bank balances, receivables, inventories, payables, assets, paid-up capital). None of this has been extracted before.

## Metric list (fixed here; 26 metrics; nothing added after seeing results)
Quarterly (same-quarter-last-year comparisons use periods 330-390 days apart; consolidated preferred; first-release values):
1 gm: gross margin % = 1 - (materials + stock purchases + inventory change)/revenue;  2 gm_yoy_bps
3 emp_pct: employee cost / revenue;  4 emp_yoy_bps
5 oth_pct: other expenses / revenue;  6 oth_yoy_bps
7 intcov: EBITDA(clean, ex other income) / finance costs (capped at 50; no finance costs -> 50);  8 fin_yoy: finance-cost growth %
9 oplev: EBITDA(clean) YoY growth minus revenue YoY growth (prior EBITDA > 0 only)
10 opm: clean operating margin level;  11 opm_yoy_bps;  12 opm_qoq_bps;  13 opm_accel: opm_yoy_bps minus the previous quarter's opm_yoy_bps
14 rev_qoq %;  15 rev_accel: revenue YoY minus previous quarter's revenue YoY
16 pat_pbt: PAT(total) / PBT (earnings quality);  17 taxrate: total tax / PBT;  18 oi_share: other income / PBT;  19 exc_share: |exceptional| / |PBT|
Half-yearly (latest filing known that carries a balance sheet; prior-year = the balance sheet 330-390 days earlier):
20 nde: net debt / equity = (borrowings - cash - bank balances) / equity;  21 nde_chg: change vs prior year
22 roe: trailing-4-quarter PAT / equity;  23 roe_chg
24 wc_days: (receivables + inventories - payables) / trailing revenue x 365;  25 wc_chg: change vs prior year
26 dil: paid-up share capital YoY %

## Protocol (time-ordered; each metric judged only once on each stage)
Rows: band_features month-end rows (PIT Rs 2,000-20,000 cr). Outcome: 3x within 3 years (hit3); also loser L (terminal <= 0.5x and not W) for a W-vs-L view.
- DISCOVERY entries 2021-02..2022-06: AUC of each metric for hit3 (higher = more winners) with symbol-clustered bootstrap 95% CI, and the within-month rank version; metrics whose CI excludes 0.5 are CANDIDATES. Benjamini-Hochberg across the 26 reported.
- HOLDOUT entries 2022-07..2023-09: a candidate is CONFIRMED only if its sign matches and its 95% CI also excludes 0.5.
- EARLY entries 2018-06..2020-12 (when the 2017-2019 filings are parsed): a confirmed metric is VALIDATED only if sign matches and the CI excludes 0.5 again.
Then: the validated metrics, if any, are added to the zero-fit composite (equal-weight ranks, sign from DISCOVERY) and the paired selection test is rerun on HOLDOUT and EARLY; this is reported as "does it beat the existing composite", with the same pass rule as before (hit3 lift CI lower > 1 and XB excess CI lower > 0), compared against the old composite on the same rows.
Also the metrics that discriminate winners from the sample of stocks that show the same confirming results (c1/c2 of the anatomy study) are listed: the question the user asked is whether something EARLY visible separates real winners from look-alikes.
## Reading rules
26 metrics x 2 targets is a multiplicity burden; only metrics that survive DISCOVERY, HOLDOUT and EARLY in the same direction count. If none survives, the conclusion is: no extra early-visible metric among these 26.

## AMENDMENT 2026-11-21 (made after a web review of practitioner and academic work, BEFORE any extended metric was computed; the extraction had only just been written)
Sources reviewed (secondary summaries, not the primary papers; treat as pointers, not evidence): Yartseva, "The Alchemy of Multibagger Stocks", CAFE Working Paper 33 (2025, preliminary; 464 US stocks that rose >= 10x in 2009-2024: small at the start, cheaper, profitable measured by EBITDA margin and ROA, reinvesting only helps alongside profitability, most did not show strong EPS growth beforehand); Mayer, 100 Baggers (high return on capital plus growth, smaller size, reinvestment; no screen); Motilal Oswal wealth-creation material (low debt, scale, ROE); O'Neil / CAN SLIM (earnings acceleration, new highs, relative strength).
Five metrics are ADDED to the list (now 31): 27 roce = (PBT before exceptional + finance costs) / (equity + borrowings), annualised from trailing four quarters where a trailing figure exists else x4 of the latest quarter; 28 roa = trailing-4-quarter PAT / total assets; 29 asset_gr = total assets YoY %; 30 bm = equity / market cap (book-to-market); 31 ev_ebitda = (market cap + net debt) / trailing-4-quarter clean EBITDA (positive EBITDA only). Direction (higher = more winners) is NOT assumed; the AUC is two-sided. All other rules are unchanged; the existing relative-strength / 52-week-high / momentum features stay in the base set used for the "does it add to the composite" step.
Known contradiction to test explicitly: the existing composite favours LOW operating margin, whereas the academic summary says HIGH EBITDA margin and ROA predicted multibaggers.
Not testable with the data on disk: promoter holding / pledge and institutional ownership (shareholding-pattern filings were never downloaded), order books, float size in shares (O'Neil's float rule does not transfer across price scales).
