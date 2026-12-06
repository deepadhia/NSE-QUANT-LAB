# Pristine database: audit of v3 + the steps to certify it (before any strategy work)

**Later status (2026-11-22):** This records the initial v3 audit. Later work rebuilt the PIT store as v5 and reconciled 4,998 sampled price rows to raw bhavcopy (4,997 explained, one unresolved); 3,756 held symbol-days matched. v5 nevertheless remains `INCOMPLETE` with seven required checks failed. See `docs/PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md` and `docs/RESEARCH_CLOSEOUT_2026-11-22.md` for the current verdict.

**Written:** 2026-11-20. **Scope:** `data/pit/v3/bitemporal_financials_v3.parquet` (fundamentals / release times) and `external/nse_archive/clean_panel_execution_v2.parquet` (prices). The live Mongo DB and paper-trading tables were **not** examined (UNVERIFIED, out of scope here).
**Change control:** nothing here authorizes a commit, push, deployment or in-place overwrite. Rebuilds go to a new versioned path (`v4`). Nothing was modified by this audit except this document.
**Evidence labels:** VERIFIED = measured in this session on the files named; UNVERIFIED = needs a probe.

## 1. Verdict

**v3 is not pristine.** It is much better than the legacy snapshot (no duplicate rows, no impossible timestamps, no look-ahead found in the selector), but the audit found structural problems the earlier "certified" label did not catch. The price panel is structurally clean but has never been reconciled to an independent source. Strategy results (including the 10.16% CAGR) should be treated as provisional until the steps in §4 pass.

## 2. Findings (VERIFIED)

### 2.1 Fundamentals / PIT store (v3)

| ID | Severity | Finding | Evidence |
| --- | --- | --- | --- |
| D1 | **Critical** | **Release times are joined by key, not by file, and revisions collapse onto one timestamp.** `scripts/build_pit_v3.py` looks up DuckDB `filing_published_at` by `(symbol, period, basis)`, falls back to `(symbol, period)` **ignoring basis**, and a dict overwrite keeps one timestamp per key. DuckDB has 41,308 keys; **461 keys have >1 file and >1 distinct timestamp** (real revisions), yet v3 holds only **1** group with different timestamps and values. **2,326** proven keys have >1 file but a single timestamp; **147 keys** (strict: revenue/EBITDA/PBT/PAT differ; 13 with >5% revenue difference; up to 188 under looser comparison) carry the same release time on files with different values. A revised filing can therefore be stamped with the original's release time (look-ahead) or vice versa; the selector's tie-break then decides arbitrarily. Magnitude of mis-stamping: UNVERIFIED until the exact-hash join is rebuilt. | `build_pit_v3.py` lines ~88–135; DuckDB `financial_facts`; v3 group counts |
| D2 | **Critical** | **v3's `raw_xbrl_hash` is not the file's SHA-256, so lineage cannot be proven.** In a 400-file random sample of the 46,553 raw XML files, **89%** of file-byte hashes match DuckDB's `source_file_sha256` but only **17%** match v3's `raw_xbrl_hash`; only **6.2%** of v3 hashes appear in DuckDB at all. An exact file-hash join was available and was not used. v3 also stores no source path. | hash sampling; `financial_facts.source_file_sha256` |
| D3 | **Critical** | **Parse failures stored as zeros.** **2,433 rows (basis `UNKNOWN`) have revenue = 0, PAT = 0 and PBT = 0 (99.9%)**; 1,519 of them still carry an exchange timestamp. Coverage reports "0% null" for revenue/EBITDA/PBT/PAT because zeros were written instead of nulls. These are quarantined, but they are fabricated values, not missing values. | `basis == UNKNOWN` slice; null-rate table in preflight |
| D4 | High | **Zero-revenue hole concentrated in 2019–2021.** 3,631 rows have revenue exactly 0 (7.9% overall; **15.2% / 15.3% / 16.3%** of 2019 / 2020 / 2021 rows; 2.3–2.9% from 2023). Beyond the 2,433 shells, **1,198 non-financial rows with a known basis** are zero (e.g. loss-making names with EBITDA and PAT populated); some may be genuine, but the parser cannot distinguish "tag absent" from "value zero". Strict-eligible share is **81–83% in 2019–2021, 90% in 2022, 87% in 2026** versus the 95% plan; financials only 64%. | `research/pit_v3_coverage_and_crosschecks_report.json`; zero-revenue by year |
| D5 | Medium | **Quarantine shadowing.** `select_known_filings_asof` picks the preferred version first and drops it if quarantined; it does not fall back to an earlier valid version. 4 periods (PGEL 2020-09-30, RAJESHEXPO 2021-03-31, SUULD 2021-03-31, ZOTA 2022-03-31) vanish entirely because a later zero shell wins. Small now, but a design flaw. | selector run on 1,454 shell/valid overlaps |
| D6 | Medium | **Pseudo-symbols.** 102 rows / 18 symbols (`*_LEGACY_AUDIT`, `*_INTEGRATED`, `*_INTEGRATED_AUDIT`), all `FILENAME_INFERRED`, none in the price panel. They inflate "2,128 symbols" (real: 2,110) and duplicate real filings (26 shared hashes). Excluded from strict view but must not exist in a canonical store. | symbol scan |
| D7 | Medium | **Non-quarterly periods labelled as quarters.** 37 un-quarantined rows span 6–12 months (e.g. AARTIIND period ending 2026-09-30 starting 2026-04-01). Used in year-on-year growth/SUE they would corrupt signals. (99.92% discrete-quarter claim is correct but the 37 remain.) | `pnl_period_start` durations |
| D8 | Medium | **Empty fields presented as populated schema:** gross margin, promoter pledge, promoter selling are 100% null; CFO 57% null; `auditor_clean` never true. Correctly unknown, but every consumer must treat them as unavailable (already done via `narrowed_unsourced`). | null-rate table |
| D9 | Medium | **No reproducible lineage.** Build depends on absolute paths into another project (`Earnings/inflection-hunter/data/raw/xbrl`, `data/pit_study/pit.duckdb`, `observed_equity_isins.csv`); no raw-file manifest, no rebuild-twice hash test; company→symbol mapping uses `symbol_last_seen_this_run`. | `build_pit_v3.py` constants |
| D10 | Medium | **Ended-symbol filing coverage 56/768 (7%).** Disclosed, not closed. | preflight `panel_overlap` |
| D11 | Low | 46 rows have effective date 2026-11-08 (a Sunday; Diwali Muhurat session). Verify against the dated holiday/special-session list and that the panel will contain that bar. | effective-date scan |
| D12 | Low | Truncation-invariance test is near-tautological and does not cover quarantine flags or strategy decisions. | `tests/test_pit_truncation_invariance.py` |

Passed (VERIFIED): 0 duplicate `(symbol, period, basis, hash)`; 0 filings released before period end; 0 effective dates before release; symbols upper-case/trimmed; every record has timestamp and hash; period ends are quarter ends; `opm_pct` consistent with EBITDA/revenue (but both derive from the same parsed fields, so this is not an independent check).

### 2.2 Price panel (`clean_panel_execution_v2.parquet`, 8.37M rows, 3,989 symbols, 2006-01-02 → 2026-10-30)

| ID | Severity | Finding | Evidence |
| --- | --- | --- | --- |
| P1 | High | **No independent reconciliation.** The panel has never been compared with raw bhavcopy on sampled days or on every symbol the strategy trades. | handoff §4 Step 4 not done |
| P2 | High | **663 daily raw moves >50% with `share_action_verified = False`** (287 symbols, 253 on EQ series; 2020+ ≈ 228). Some are genuine (YESBANK March 2020, sub-₹1 tick moves), some may be unadjusted corporate actions. Not classified. | return scan vs `share_action_verified` |
| P3 | Medium | **`turnover` is mostly derived**: median `turnover / (raw_close × volume)` = 1.000 in every year, so it is not independent liquidity evidence; the ₹20-lakh turnover floor therefore tests `raw_close × volume`. | ratio by year |
| P4 | Medium | **Session gaps:** 1,630 symbols have >5 missing sessions inside their traded life (1,268 have >60; 1,033 symbols >5 gaps since 2020). Likely illiquid non-trading days, but unproven versus bhavcopy; they matter for the strict held-bar policy. | session-index gap count |
| P5 | Medium | **Several competing panels** (`clean_panel`, `_FAST_DEBUG`, `execution_v2`, `_from2014`, `raw_canon_cache`, `lab_universe`, `augmented_lab_universe`) with no declared canonical one; only `execution_v2` is hashed in run manifests. | directory listing |

Passed (VERIFIED): 0 duplicate `(symbol, date)`; no null or ≤0 prices/volumes; 0 raw or adjusted OHLC violations; adjusted close = raw close × adjustment factor on every row; ~245–252 sessions per full year; no duplicate series on a symbol-day.

## 3. Definition of "pristine" (acceptance contract; thresholds are PROPOSALS needing your approval before the certifying run)

1. **Lineage:** every row has `source_file_sha256` (SHA-256 of the file bytes) that exists in a committed raw-file manifest, plus a recorded source path/URL.
2. **Release time:** every strict-eligible row's timestamp is joined by exact file hash (or by `(company, period, basis, revision)` with an explicit `join_method` column); **zero** cross-basis fallbacks; revisions each carry their own release time; conflicts are listed and excluded.
3. **No fabricated values:** absent XBRL tag → null with `parse_status`, never 0; zero is stored only when the source states zero.
4. **Period integrity:** quarterly view contains only 3-month discrete periods; others carry `period_kind` and are excluded or explicitly de-cumulated.
5. **Identity:** no pseudo-symbols; a dated symbol-history map; one canonical symbol per security-date.
6. **Selector:** deterministic tie-break; falls back to the latest valid non-quarantined version; truncation-invariance test covers selection *and* quarantine *and* candidate lists.
7. **Coverage:** per year and sector, strict-eligible share of price-eligible symbols ≥ 95% or the year is labelled limited with reasons; ended-symbol coverage ≥ 80% or the claim is labelled survivorship-limited.
8. **Golden set:** ≥ 300 stratified filings reconciled to source XML and the exchange page with zero unexplained material mismatches.
9. **Prices:** reconciled to bhavcopy on 5,000 random symbol-days and **every symbol-day a backtest trades/holds**; all >50% raw moves classified (genuine vs corporate action vs error); one canonical panel declared and hashed.
10. **Reproducibility:** rebuilding from the manifest twice gives byte-identical output (or identical sorted-row hash); no absolute paths in the builder.
11. **Certification:** `scripts/db_certify.py` runs every check, writes `research/db_certification_<version>.json`, exits non-zero on any critical failure.

## 4. Steps, in order

**S0. Freeze and inventory the sources (½ day).**
Hash and list all 46,553 raw XML files (`data/raw_manifest_<date>.parquet`: path, size, byte SHA-256, mtime). Export DuckDB `financial_facts` (the release-time columns) to a versioned parquet in this repo with its own SHA-256 and the query used. Record the `observed_equity_isins.csv` hash. After this the builder no longer reads from the other project's folders directly.

**S1. Fix the parser, then re-parse everything (D3, D4, D7).**
Absent tag → null. Add `parse_status` per metric (`SOURCED`, `TAG_ABSENT`, `CONTEXT_MISMATCH`). Re-parse the 2,433 shells and the 1,198 non-financial zero-revenue rows; classify each as genuine zero, wrong taxonomy/tag, or unreadable, and fix the parser for older taxonomies/contexts. Add `period_kind` (`Q`, `H1`, `9M`, `FY`) from `pnl_period_start`; quarterly view only keeps `Q`. Output a before/after table of the 3,661 zero-revenue rows. Every parser fix gets a failing-case test with a real XML fixture.

**S2. Rebuild the release-time join by file hash (D1, D2).**
Join `source_file_sha256` (file bytes) ↔ DuckDB. Where a file is not in DuckDB, use `(company_id, period, basis)` **only** if exactly one DuckDB timestamp exists, mark `join_method`, and never match across basis. Keep **one row per file** with that file's own timestamp; revisions keep their own times. Report counts by `join_method`; unmatched files stay `UNPROVEN` and excluded from strict. Measure the D1 mis-stamping retrospectively: compare v3 timestamps with exact-hash timestamps and report how many differ, in which direction, and how many would have changed any trade.

**S3. Clean identity and symbols (D6, D9).**
Drop all `_LEGACY_AUDIT`/`_INTEGRATED` pseudo-symbols from the canonical file (keep them only in a separate quarantine file with reason). Replace `symbol_last_seen_this_run` with a dated symbol-history table (ISIN, symbol, valid_from/valid_to) derived from the panel and corporate-action files; assert every filing maps to exactly one security on its release date.

**S4. Version model and selector (D5, D12).**
Primary key `(symbol, period_end, basis, source_file_sha256)`. Selector: among versions known as of the decision date, prefer declared-basis rule then latest release, **skipping quarantined versions rather than dropping the period**. Add tests: (a) shell cannot shadow a valid version; (b) restatement invisible before its release; (c) 1,000-pair truncation test applied to candidate lists and to quarantine flags recomputed on truncated data.

**S5. Coverage and survivorship closure (D4, D10).**
Per-year, per-sector table (strict-eligible, quarantined, unproven, `NO_FILING_SOURCE`), measured for **price-eligible** symbols. Probe 30 ended symbols for retrievable filings (handoff Step 0.3). Anything the exchanges no longer serve gets `NO_FILING_SOURCE`. Years below threshold are labelled "limited" in every downstream report.

**S6. Golden-filing reconciliation (D1, D3, D4).**
Seeded stratified 300 (+ every filing used by a trade of the current run, + all shell/zero-revenue exemplars, + 20 ended-symbol filings + 20 revisions). Compare stored facts, period, basis and release time to the raw XML and the exchange page; publish the full mismatch table. Any systematic error → fix parser/join, rebuild v4, repeat the **whole** set.

**S7. Price-panel certification (P1–P5).**
(a) Pick one canonical panel; archive the others under `external/nse_archive/_deprecated/` with a README; hash it. (b) Reconcile to raw bhavcopy: 5,000 random symbol-days (both bhavcopy formats around 2024) plus every symbol-day the strategy buys or holds, comparing OHLC, volume, series. (c) Classify all 663 unverified >50% moves against `all_corporate_actions.parquet` and `external/nse_archive/ca/`; each becomes `GENUINE_MOVE`, `ACTION_VERIFIED`, `ACTION_MISSING` (fix factor) or `DATA_ERROR`; none may remain unclassified. (d) Compare missing sessions with the bhavcopy to separate "did not trade" from "missing from the panel". (e) Decide whether `turnover` should be NSE-reported turnover rather than `raw_close × volume`; if not available, rename the liquidity floor in docs as a `price × volume` proxy. (f) Dated holiday/special-session calendar, including Muhurat 2026-11-08.

**S8. Build v4 and certify (D9).**
New `scripts/build_pit_v4.py`: reads only the S0 manifests; paths from a config file; writes `data/pit/v4/` + manifest (inputs, code, parser hashes). Run twice; content hashes must be identical. Write `scripts/db_certify.py` (§3 items) and run it; archive `research/db_certification_v4_<date>.json`. Only if every critical check passes does the dataset get the label **PRISTINE-v4**; otherwise the report lists each blocker and the dataset stays `INCOMPLETE`.

**S9. Freeze.**
Make v4 + canonical panel read-only (hash recorded in `RESULTS_REGISTER.md`); any later change creates v5 with a before/after certification. Only then re-run the baseline strategy to measure how much the cleanups moved results (report the delta; it is expected to change, and a drop is a valid outcome), and start Plan B from `docs/PIT_VALIDATION_AND_RESULT_IMPROVEMENT_HANDOFF_2026-11-20.md`.

## 5. Suggested order and effort
S0 → S3 (drop pseudo-symbols) → S1 → S2 → S4 → S8 dry run → S6 → S5 → S7 → S8 final → S9. S1/S2 are the core (parser + exact-hash join); S5 (ended-symbol sourcing) and S7(b) (bhavcopy reconciliation) are the longest and decide what can be claimed.

## 6. Rules
- Do not describe any dataset as "pristine", "unbiased" or "survivorship-free" without the `db_certify` report and the survivorship coverage table.
- Never fix a record by hand; fix the parser/join, rebuild, and re-run the whole golden set.
- Never drop or keep a symbol/period because of its backtest return.
- New versioned paths only; never overwrite v2/v3; keep v3 for the before/after delta.
- Do not commit or push; the user does that.
