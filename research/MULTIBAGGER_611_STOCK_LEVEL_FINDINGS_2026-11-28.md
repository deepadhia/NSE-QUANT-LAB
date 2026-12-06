# Deep dive: 611 dated >Rs 3,000 crore 2x/2y stocks

Run: 2026-11-28. This extends the cohort in `MULTIBAGGER_10Y_2X2Y_FINDINGS_2026-11-28.md`. It uses each stock's **first qualifying month-end entry from which it later doubled within 504 symbol bars**. That entry is selected with hindsight; it is an observation anchor, **not** a signal a trader could have known in advance. The first-winning-entry file contains the exact decision date, next-open reference, first 2x close date, peak date/multiple, 252- and 504-bar returns, cap proxy, entry traits and then-known filing provenance for **all 611 stocks**.

## The paths are not one template

| Pre-entry price-path class | Stocks | Definition |
|---|---:|---|
| Established advance | 281 | Prior 126-bar return > 0 and close above EMA200 |
| Rebound | 280 | Prior 126-bar return <= 0 and close at/below EMA200 |
| Mixed | 50 | One condition positive, the other not |

The composition changes with regime. In the 2018–2020 first-winning-entry cohorts, **218 of 320** stocks were rebounds and **76** established advances. In 2021–2024, **205 of 291** were established advances and **62** rebounds. A mandatory high-momentum or near-high screen would systematically miss a large part of the earlier cycle. This split is descriptive; the same start-patterns also occurred among non-winners.

The median first 2x close occurred **366 trading bars after entry**. Only **54 of 611** doubled within 126 bars and **183** within 252 bars; most first touched 2x in the second trading year. Within the 504-bar window, **135** reached at least 3x and **29** reached at least 5x at a closing peak. At the 504th bar, only **335 (55%)** were still at least 2x after the simple exit-cost mark; **276** had faded below 2x, including **6** below the entry reference. This makes exit design and peak-to-realized capture central; the headline peak multiple is not a realized portfolio return.

First-winning-entry cap was Rs 3k–10k crore for **446 of 611** stocks, Rs 10k–30k crore for 104, and >Rs 30k crore for 61. The earlier full-entry denominator shows that the 2x rate declines with cap (36.4%, 29.6%, 23.0% respectively); this is a size tendency, not proof that a small-cap portfolio has superior risk-adjusted realized returns.

## Then-known filings: coverage and differences

The local bitemporal store was queried as of each entry date, rejecting quarantined or unproven-timestamp rows. Every winner had at least one strict known filing because the cap proxy itself needs it. The first pass found 386 prior-year period pairs, but **59 paired consolidated with standalone filings**; those are excluded from the corrected comparisons. Only **327 of 611** winners have a same-basis, valid prior-year comparison. **None of the 40 first-winning 2018 stocks** had such a pair; 2019 had 33/131 and 2020 had 45/149. Coverage becomes substantially better in 2021–2024 (66/75, 76/94, 72/82, 35/40). Missing or mismatched prior-year evidence is **unknown**, not zero growth. The first-pass output is preserved separately for audit.

The same as-of extraction was applied to all 34,656 completed eligible entry rows, then winners were compared with non-winners in the same month and cap band **only where that metric was available**:

| Entry-time filing trait | Winner rows | Matched non-winner rows | Difference |
|---|---:|---:|---:|
| Revenue growth >=20% | 38.0% | 36.3% | +1.7 percentage points |
| PAT growth >=50% or turnaround | 33.3% | 26.7% | +6.5 points |
| Operating-margin expansion >=200 bps | 35.5% | 31.5% | +4.0 points |

Profit growth/turnaround is a modest recurring difference in 2019 and 2021–2024; its 2020 matched gap is approximately zero. Margin expansion is negative in 2020 and small or variable otherwise. Revenue growth has negative matched gaps in 2019, 2020 and 2022, despite positive 2023–2024 gaps. None is a universal multibagger condition. These row-level differences also reuse stocks across months and are not independent stock-level prediction tests.

## Concrete path contrasts

The CSV allows every name to be inspected. A few contrasting entries illustrate why a single setup is misleading; they are **examples selected after outcomes were known**:

| Stock | First winning decision | Entry cap proxy | Start type | First 2x close | 2x time | 504-bar result |
|---|---|---:|---|---|---:|---:|
| ADANIPOWER | 2018-05-31 | Rs 7,782 cr | Rebound | 2018-10-29 | 100 bars | +90.6% |
| APARINDS | 2022-06-30 | Rs 3,541 cr | Established advance | 2023-02-01 | 146 bars | +845.0% |
| FORCEMOT | 2023-06-30 | Rs 3,184 cr | Established advance | 2024-02-19 | 82 bars | +546.9% |

FORCEMOT's **2023** winning entry precedes its **2025 Nifty 500 inclusion**, documented in the [NSE Indices August 2025 release](https://www.niftyindices.com/Press_Release/ind_prs22082025.pdf). Backfilling later index membership would hide the very universe gap under study. The APARINDS and FORCEMOT end results use adjusted closes and a simple 0.35% exit-cost mark; corporate-action economics and actual fills remain unverified.

## Limits and conclusion

- The 611 stocks come from the local **2018-05 through 2024-09** dated cap-proxy cohort, not a complete ten-year PIT-cap universe. The cap proxy infers shares from known PAT/EPS; it is not an official historical market-cap feed.
- Selecting each stock's first *winning* month with hindsight can make its price and filing setup look better than a live screen. Compare against all eligible month/cap controls and use a frozen future test before proposing a rule.
- A later closing peak of 2x, 3x or 5x does not establish achievable profit. Trading halts, circuits, transaction costs beyond the small benchmark, corporate actions, dividends, taxes, exits and position sizing require a separate portfolio test.
- Pre-2020 filings are particularly incomplete. No reliable PIT sector/theme, institutional-flow, delivery-volume or order-book variables were available for all names, so the study does not claim a common industry or accumulation signature.

**Finding:** these 611 winners came through at least two different start regimes, and the strongest available filing differences were modest and coverage-limited. The useful research direction is to preserve a broad dated universe and test *separate* rebound and established-advance hypotheses out of sample. This stock study does **not** justify adding either as a live strategy.

Files: `MULTIBAGGER_611_STOCK_LEVEL_PROTOCOL_2026-11-28.md`, `scripts/study_multibagger_611_stock_paths.py`, and corrected `multibagger_611_stock_paths_basis_checked_2026-11-28/` (`first_winning_stock_paths_and_filings.csv`, `fundamental_control_comparison.csv`, `summary.json`, and eligible-entry filing parquet). The prior `multibagger_611_stock_paths_2026-11-28/` is retained to show exactly what the basis check changed.
