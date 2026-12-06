# PIT v5 status and open gates (2026-11-20 / 21)

**Label: INCOMPLETE.** `data/pit/v5/bitemporal_financials_v5.parquet` (SHA-256 `e0cd4a66a4d78e36…`, rebuild byte-identical) passes all 12 CRITICAL integrity checks and fails 7 REQUIRED checks. No return from any run on it may be quoted as a result. Certification output: `research/db_certification_bitemporal_financials_v5_<date>.json` (`scripts/db_certify.py`).
**Change control:** nothing committed or pushed; v2/v3/v4 untouched (v4 kept for the delta; v5 differs from v4 in one row after the inline-period fix). Evidence labels: VERIFIED = executed this session; UNVERIFIED = needs access or a probe.

## 1. What was done (VERIFIED)
| Step | Result |
| --- | --- |
| S0 frozen sources | `data/pit/sources/`: raw manifest (46,553 files, byte SHA-256), DuckDB release-time export, symbol map, symbol history (bhavcopy). |
| S1 parser | Flat-format files with undefined `OneD`/`FourD` contexts were read as zeros (2,433 "shells"); 2,354 recovered. Absent tag = null + `parse_status`; `period_kind`; inline reporting-period dates override defined contexts (golden-set finding). No non-zero v3 revenue/PBT/PAT/EBITDA value changed. |
| S2 release join | Exact file-hash join only. v3 had mis-stamped 1,165 of 41,360 proven files, 558 EARLIER than the exchange record. 41,360 rows proven in v5. |
| S3 identity | Pseudo-symbols excluded (102 rows); dated symbol history; identity status recorded, not used to exclude (approved). |
| S4 selector | Quarantined later versions no longer shadow valid ones; deterministic tie-break; truncation invariance on 1,000 pairs and quarantine reproducibility on 150 symbols. |
| S6 golden set | 715 filings (seeded stratified + 267 in the 14 months before the 50 baseline trades + APARINDS + revisions + ended + recovered shells): 715 / 715 match an independent second extractor (shares the inline-date rule by design). |
| S7 prices | 4,998 sampled panel rows vs raw bhavcopy: 4,997 explained (exact, split-adjusted volume, or symbol re-named to current), 1 not in raw. 3,756 held symbol-days: all match. |
| Recompute | `scripts/recompute_run_metrics.py` re-derives cash, NAV, per-trade P&L, fees and metrics from the ledgers only: PASSED on the v3 and v4-baseline runs. |
| Tests | Full suite 518 passed, 1 skipped (2026-11-21). |

## 2. Baseline on v4 (INCOMPLETE, pre-tax, descriptive only)
NAV 2,00,733 (+100.7%), calendar CAGR 10.78%, max drawdown −36.2%, 50 trades, win rate 28%. APARINDS = 103% of realised P&L; without it realised −2,246, PF 0.98; bootstrap P(mean trade ≤ 0) = 11.9%. Local equal-weight liquid-universe proxy (no costs; NOT Nifty TRI) returned about 23% a year over the same window. Stress runs (slippage 1.5×/2×, tax, gap limits) were started on v5 and **stopped by decision**: they cannot make an incomplete dataset's number real.

## 3. Open gates and what closes each
| Gate | Evidence | What is needed |
| --- | --- | --- |
| R1 coverage | strict-eligible share of price-eligible symbols 76–87% (2020–25); ended-symbol 36–74%; financials 55–63% | Filings the local DuckDB lacks (4,608 files, 168 conflicts); NSE/BSE probe or data subscription; delisted names may be unobtainable → survivorship-limited label |
| R2b exchange page | not performed | network access to NSE/BSE results pages |
| R3 release clock | stored exchange time is later than the file-name upload time in 99.8% of 29,402 comparable filings; 2020–24 only 30–60% same date; 2025+ agree | exchange enquiry/probe: which clock is the broadcast time; consider an announcement-time clock |
| R4/R4b panel gaps | 94 of 663 large moves come from sessions missing in the panel: series **ST** (SME trade-for-trade, ~31 symbol-days/day, ~15 liquid) is excluded by the bhavcopy parquet ingest | re-ingest raw zips including ST, rebuild `raw_canon_cache` → `clean_panel` → execution panel as a NEW version, re-run reconciliation |
| R4 residual | 1 unexplained rebase; R5: 1 panel row not in raw | inspect the two rows |
| Not implemented | `--entry-delay-days`, `--blocked-day-pct`, held-symbol corporate-event ledger (F14), dated security master for ended names | engine change + tests; primary-source corporate actions |
| Benchmark | no index TRI locally | ingest Nifty 50/500 TRI |

## 4. Side effects to review before any rerun
- NaN→None in `PITFinancialStore`: a missing CFO now registers as unknown (before, NaN passed the CFO check silently). v3 numbers are therefore not reproducible with current code.
- Panel volume is split-adjusted (raw volume / price_adjustment_factor); the 10% participation cap uses it. Turnover equals the exchange value (94% of matched rows).
- Panel symbols are the CURRENT symbol for the whole history (MOHOTAIND 2006 = raw RAIREKMOH).
- The 10-minute two-observation tolerance and "no identity exclusion" were approved 2026-11-20 (`research/decisions_pit_v4_2026-11-20.json`). All other thresholds are proposals.

## 5. Draft enquiry (not sent)
To NSE Data & Analytics / BSE: for historical financial-results XBRL filings 2019–2026, is a broadcast/dissemination timestamp available per filing, how does it relate to the XBRL upload time in the file name, and are filings of delisted/suspended companies retained? Please state the licence terms for research use.
