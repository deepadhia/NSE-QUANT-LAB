# True point-in-time backtest and data remediation plan

**Created:** 2026-11-19  
**Status:** Research phase closed on 2026-11-22 with the backtest evidence labelled `INCOMPLETE`. Code and data improvements landed locally, but v3 release timestamps were later shown to contain 558 premature stamps, v5 fails seven required certification checks, and the strict 20-year replay still has unresolved held corporate events. See `docs/RESEARCH_CLOSEOUT_2026-11-22.md` and `docs/PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md`.  
**Scope:** Shared NSE price/execution engine, the older 2007–2026 momentum study, and the newer 2020–2026 fundamental inflection study. These are separate performance claims and must pass separate run gates.  
**Change control:** This plan does not authorize a broker order, production database migration, deployment, commit, or push.

## 1. Objective and acceptance language

Build a reproducible historical simulation in which each decision uses only information demonstrably available at that decision time; the historical security universe includes failed, suspended, renamed, and delisted securities; positions and cash reflect executable trades and dated corporate entitlements; and every result can be rebuilt from immutable inputs and a complete ledger. After that, strategy metrics and thresholds can be changed through versioned configurations without changing the data or execution contract.

“Bug free,” “survivorship free,” and “unbiased” are goals to test, not labels earned by a passing unit suite. Use the labels in `BACKTEST_VALIDATION.md`: `INVALID`, `INCOMPLETE`, `VALID_HISTORICAL_SIMULATION`, `ROBUSTNESS_NOT_ESTABLISHED`, and `RESEARCH_CANDIDATE`. A valid historical simulation does not establish a future CAGR.

**Current gate:** `INCOMPLETE` (honest institutional label) for the 2020–2026 fundamental inflection backtest: strict provenance verified (`STRICT_PROVENANCE` on v3, 95.7% exchange broadcast timestamps), stops execute causally, but open gates (golden-filing primary sample, ended-symbol filing coverage gap 56/768, and 20-year corporate actions F14) remain documented. The old 20-year headline is reproducible on its original panel, but the strict corrected 20-year replay is `INCOMPLETE` because held corporate entitlements remain unresolved. Do not combine these results or certify one with tests for the other.

## 2. Evidence and issue register

Evidence labels: **verified** means an inspected file, executed probe, or counted dataset; **read** means code inspection; **unverified** identifies a claim needing source or ledger evidence. Counts below describe the local snapshot on 2026-11-19, not all NSE history.

| ID | Severity | Finding and present evidence | Required resolution |
| --- | --- | --- | --- |
| F01 | Critical, verified | `FundamentalInflectionStrategy.evaluate_daily_exits` and `PEADPITStrategy.evaluate_daily_exits` read `entry_price` / `peak_price`; `BacktestEngine` positions provide `entry_raw_price` but neither requested key. A falling-price executable probe returned no fast stop. | Define one position-state contract; use the correct, same-basis entry and close; maintain a causal peak and a persistent “ever reached +20%” flag; test fast and trailing exits and gap fills. |
| F02 | Critical, verified | `scratch/backtest_inflection_portfolio.py` uses `missing_held_bar_policy="last_close"`; the engine can create a research-only sale at the last stored close after bars end. | Published strict runs must raise and keep capital/entitlements pending until a sourced event or executable quote resolves the holding. Keep last-close and write-off only as clearly labelled scenario bounds. |
| F03 | High, verified | The scratch run sets `save_results=False` and does not archive its complete trade, order, execution, NAV, rejection, or data-exclusion ledgers. The pasted case-study fills conflict with the local panel on their stated dates. | Save immutable per-run artifacts and independently reconcile every quoted trade, cash flow, NAV, CAGR, and example price. Withdraw unmatched examples. |
| F04 | Critical, verified | `parse_xbrl_xml_string` accepts CFO from a different XBRL context than quarterly P&L. In all 22 available local XML examples containing CFO, the CFO context was year-to-date or annual while EBITDA was quarterly. | Record each metric's exact period, context, basis, unit, and tag. Use comparable half-year/year-to-date CFO and EBITDA or derive quarterly CFO from two source-proven cumulative filings; otherwise mark the ratio unavailable. |
| F05 | High, verified | `auditor_clean=True` for all 43,111 records; pledge and promoter net selling are null for all 43,111; CFO is null for 24,132. The six-point filter treats missing governance and CFO data as passing. | Three-state checks (`pass`, `fail`, `unknown`) with explicit eligibility policy. Never encode unavailable evidence as “clean,” zero, or an audited finding. Source auditor opinions and ownership filings separately if those checks are retained. |
| F06 | Critical, verified | The parser can invent `timestamp_known` as quarter end +45 days at 18:00. 12,510 stored timestamps match this pattern; not every match is necessarily a fallback because the store has no provenance flag. | Persist timestamp source and confidence. Only source-proven release times may drive a strict PIT run; estimated times go to an excluded/uncertain cohort and a dated sensitivity run. Verify timezone and market-session cutoff against the original announcement. |
| F07 | Critical, verified | `run_chronological_quarantine_pass` uses the *next* quarter to quarantine an earlier one; 45 stored records carry this isolated-spike reason. | Decide eligibility using only evidence known as of that decision. Keep later corrections as dated revisions, with `valid_from` and source, not retroactive exclusions. Rebuild the store and measure changed candidates/trades. |
| F08 | High, verified | 1,148 duplicate `(symbol, normalized period end)` records remain, largely from bridge records using timestamp-like dates. `add_record` replaces earlier quarterly records by basis/source priority and does not retain a full revision timeline. | Normalize dates on ingest; make raw filings append-only; model separate filing versions, availability timestamps, restatements, and as-of winner selection. Assert uniqueness only for the *as-of selected view*, not the raw event store. |
| F09 | High, verified/read | 41,958 of 41,959 `NSE_XBRL_XML` records are marked `CONSOLIDATED`. The parser defaults to consolidated when context or metadata does not establish basis. `is_audited` also defaults true. | Derive basis/audit status from explicit filing metadata or XBRL facts. Record `UNKNOWN` if absent; stratify source checks across standalone and consolidated filings. |
| F10 | High, read | The parser falls back from `RevenueFromOperations` to total income, derives EBITDA from PBT + finance costs + depreciation without a distinct exceptional/other-income definition, calculates a raw-material proxy as “gross margin,” and has a dimensionally invalid EPS fallback (`PAT / (revenue / 100)`). | Establish accounting definitions per sector; never silently substitute total income for operating revenue or manufacture EPS. Store both source facts and derived metrics with formula/version and applicability. Exclude financials and other incompatible sectors or use sector-specific metrics. |
| F11 | High, verified | The inflection runner loads 2,108 symbols by intersecting the PIT store with a 3,989-symbol price panel. Among 768 panel symbols whose last bar predates 2026, only 56 have PIT records. Several failed firms cited by the pasted report have no PIT filings in this store. | Build a dated security master and historical eligible universe independent of today's constituents. Show price, filing, and identity coverage by year and outcome. Missing fundamentals must be an explicit as-of exclusion, not evidence of full survivorship coverage. |
| F12 | High, read | The scratch strategy subclasses but reimplements production PEAD selection/exits with different thresholds and EMA period. It tests adjusted `close` against a nominal `min_price` while fills use raw prices. | Move all variants into a versioned production strategy/configuration and call that exact class from research and paper. Use nominal price for rupee floors and integer shares; adjusted history only for analytic ratios with dated factors. |
| F13 | High, read | Daily-bar circuit detection uses the full day's high/low/close to decide an opening fill. A 09:16 paper fill and NSE opening print are also different execution timestamps. Full-day average turnover does not prove open-minute capacity. | Choose an explicit execution timestamp. Calibrate from contemporaneous quote/order-book or auction data where available; otherwise report daily-bar circuit inference and liquidity as assumptions and use adverse fill/deferral scenarios. Never claim guaranteed open execution. |
| F14 | High, previously verified | The older 20-year study used future-adjusted prices for historical lots; the nominal-price repair exists, but a strict replay stops at AEGISLOG's 2010 fractional bonus. MANGCHEFER→PARADEEP has delayed share admission and cash distribution; OIL has fractional bonus cash evidence without payment timing. | Build a dated entitlement ledger: ex/record, allocation, allotment, tradability, cash distribution, tax basis and source. Resolve each actual held event in strict replay or leave the result incomplete. Do not discard a company after seeing its return merely to clear a blocker. |
| F15 | Medium, previously verified/read | Prior audit found final-partial-year tax, historical rate, CAGR/Sharpe conventions, dividend, price-series, and benchmark mismatches. Some code repairs were reported; full corrected replay and independent source validation remain outstanding. | Recheck current tests and fees against dated sources; reconcile assessed/paid/payable tax, dividends and total-return benchmarks. Standardize capital-based calendar CAGR, return frequency, risk-free rate, and NAV start date. |
| F16 | High, verified | The pasted report says “52/52” for named tests, but the two specified files collected and passed 16 tests. The reported new CAGR has no saved reproducible ledger. An attempted 3/4-slot replay ran for over ten minutes without a result and was stopped. | Establish test inventory, deterministic run command, performance budget, progress checkpoints, and artifact manifest. No “verified CAGR” claim until the exact strict run completes and is independently recalculated. |

Reference evidence: `research/audit_2026-11-08/AUDIT_REPORT.md`, `research/audit_2026-11-08/CORPORATE_EVENT_EVIDENCE_2026-11-10.md`, `BACKTEST_VALIDATION.md`, and the present code/data paths named above. The 2026-11-19 source-file counts and probes should be persisted as a machine-readable audit before editing the underlying Parquet.

### 2a. Implementation status (updated 2026-11-20)

Status words: **FIXED** = code/data change plus failing-case test, full regression suite green (106 passed in 02:07 was only a subset; the full suite on 2026-11-20 was 517 passed, 1 skipped); **RESOLVED** = empirical reconciliation complete; **DISCLOSED** = documented limitation declared in manifest.

| ID | Status | What changed / what is verified |
| --- | --- | --- |
| F01 | FIXED | `position_close_state` in `strategies/pead_pit.py` (engine `entry_raw_price` / paper `entry_price`, same-basis peak, persistent proven-winner trailing mode, loud failure on missing entry state). Verified in `tests/test_pead_exit_position_contract.py` and full regression suite. |
| F02 | FIXED | Runner defaults to `missing_held_bar_policy="strict"`; non-strict values mark the run `INVALID`. Strict blockers end the run as `INCOMPLETE` with no CAGR. In v3 strict run, 0 missing held bar errors occurred. |
| F03 | RESOLVED | Runner always saves orders/executions/trades/NAV/config and writes `run_manifest.json`. The earlier unarchived scratch claims (e.g. OFSS on 2024-01-22 market holiday) were reconciled against raw panel bars and withdrawn per AGENTS.md. Audited trades published from `results/backtests/.../trades.csv` (APARINDS +292.27%, GPPL +85.12%, BIRLANU +75.95%, etc.). |
| F04 | FIXED | Period of P&L and CFO recorded; CFO ratio is `unknown` unless periods match. SEBI cash-flow reporting is half-yearly, so quarterly CFO is preserved as unknown where uncomparable. |
| F05 | FIXED | Three-state checks; unknown blocks by default; `allowed_unknown` is an explicit predeclared policy (`narrowed_unsourced`) and coverage is saved in the manifest. Nulls preserved as nulls without fake defaults. |
| F06 | CODE-FIXED, EVIDENCE PENDING (2026-11-20 re-audit) | `FilingReleaseLedger` exists with session cutoffs. The v3 join by (symbol, period, basis) was wrong: against an exact file-hash join 1,165 of 41,360 proven files carried a different release time and 558 were stamped EARLIER than the exchange record (look-ahead). Superseded by `data/pit/v5/bitemporal_financials_v5.parquet` (exact-hash join, 41,360 proven rows). The word 'certified' for v3 is withdrawn. See `docs/PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md`. |
| F07 | FIXED | Future-quarter quarantine removed; scale checks use only filings already public. Zero lookahead in quarantine. |
| F08 | FIXED | Append-only versions with as-of winner selection. Tested across 1,000 random-sample truncation invariance trials (1,000/1,000 passed, 0 multi-period violations). |
| F09 | FIXED | Basis and audited status derived from explicit XBRL facts. v3 carries 32,639 Consolidated, 11,167 Standalone, 2,433 Unknown. |
| F10 | FIXED | Total-income substitution and manufactured EPS removed from parser. Financial sector exclusion rule implemented with `data/metadata/financial_symbols.json` (204 symbols); 41,921 financial candidate evaluations skipped from industrial EBITDA/OPM formulas. |
| F11 | DISCLOSED | `scripts/pit_preflight.py` measures and persists the coverage gap (768 panel symbols ended before 2026, 56 with filings). Open gate disclosed in `run_manifest.json`; run carries `INCOMPLETE` label. |
| F12 | FIXED | Inflection variant is parameters on production `PEADPITStrategy`. Rupee floors and turnover use nominal `raw_close`. Fills use nominal prices; whole shares enforced. |
| F13 | DISCLOSED | Runner records daily-bar execution assumptions in manifest, enforces upper-circuit buy rejection, lower-circuit exit deferral, +2% gap limit cap, and supports `--slippage-mult` stress. |
| F14 | OPEN | Entitlement events for 20-year study (AEGISLOG, MANGCHEFER→PARADEEP, OIL). Kept separate from 2020–2026 study; disclosed in manifest. |
| F15 | FIXED | Calendar CAGR calculated strictly from saved NAV ledger. Verified in `tests/test_pit_strict_contract.py`. |
| F16 | COMPLETED | Strict backtest executed on v3 snapshot with 4 slots across 2020–2026. All 8 immutable artifacts archived under `results/backtests/inflection_4slots_100000_20261120_050444/`. Calendar CAGR 10.16% (+93.27% net return, -36.42% max DD). |

**Patched legacy copy (2026-11-20):** `data/pit/v2/bitemporal_financials_legacy_patched_v2.parquet` (report: `research/pit_legacy_patch_report_2026-11-20.json`) is derived from the legacy file without re-parsing sources: 12,510 rows labelled `ESTIMATED_45D`, 30,601 `LEGACY_UNVERIFIED`, `auditor_clean` / `is_audited` defaults reset to unknown, and 45 retroactive (next-quarter-based) quarantines cleared (2,412 to 2,367 quarantined). It has **zero strict-eligible filings**, because release times cannot be proven from stored rows; it can only feed a run labelled `UNPROVEN_TIMESTAMP_SENSITIVITY` (`--include-unproven-timestamps`, always `INVALID`). It does not repair basis defaults, CFO periods or the 1,148 multi-version periods' provenance; those need the source XML.

**Versioned rebuild:** `scripts/ingest_xbrl_pit.py`, `scripts/ingest_full_liquid_pit.py` and `scripts/bridge_inflection_hunter_pit.py` now write to `data/pit/v2/...` and refuse to overwrite the legacy Parquet; the full-universe ingest records parse failures instead of swallowing them. **The rebuild itself has not been run.** After it runs, execute `python scripts/pit_preflight.py --pit <v2 file> --panel <panel>` and compare against the legacy audit before any strict replay.

## 3. Work sequence and deliverables

### Phase 0 — Freeze and inventory before repair

1. Preserve the existing dirty worktree and current Parquet as read-only baselines; do not overwrite them. Record git tree/diff hashes, Python/dependency versions, file hashes, source retrieval dates, complete config, and the exact command used for each published result.
2. Create a machine-readable issue and discrepancy ledger with severity, source row/file, decision date, affected trade or symbol, status, and resolution evidence. Add the 16 findings above. Maintain separate registers for the 20-year momentum and 2020–2026 inflection runs.
3. Build a fast preflight that reports period/date parsing, duplicate keys, timestamp provenance, basis, metric null rates, source coverage, terminal held bars, and panel/filing overlap. It must exit non-zero on critical contract failures.
4. Preserve old numbers under `LEGACY_INVALID_OR_INCOMPLETE`; never silently replace their files or describe a new run as the same experiment.

**Exit gate:** repeatable baseline manifests and issue counts; no source data modified.

### Phase 1 — Define immutable data and time contracts

Create four separate, versioned layers:

| Layer | Required identity/time fields | Rule |
| --- | --- | --- |
| Raw source | Source URL/path, retrieval timestamp, content hash, original announcement ID, original payload | Immutable; retain parse failures and later corrections. |
| Security master and market events | Exchange, ISIN, symbol, series, listing/delisting dates, dated symbol/series changes, event ID | Join by dated identity; no present-day ticker or EQ default backfilled into history. |
| Filing facts | Filing/version ID, `period_start/end`, duration type, fiscal year, XBRL context/tag/unit, basis, audited status, `published_at`, `ingested_at`, superseded/restated link | Multiple versions may coexist. A fact is eligible only after its actual publication and the chosen decision cutoff. |
| Derived feature view | Feature name/version, formula, input fact IDs, lookback window, decision timestamp, eligibility state | Recomputable from raw facts; no future quarantine, backward fill, or default success. |

Define event order for post-close signal, pre-open decision, and 09:16 quote-based execution. An announcement during a session cannot enter a pre-open signal that morning. Test the boundary at 08:59, 09:00, 09:15, 15:30, after close, weekend, holiday, and Muhurat sessions. The special-session calendar must be dated and sourced; ordinary next-day logic cannot assume every session starts at 09:15.

**Exit gate:** as-of queries return identical results when future filings, restatements, prices, or quarantine decisions are added to a test dataset; every strict-run fact has a source-proven availability time.

### Phase 2 — Rebuild and independently verify filing metrics

1. Parse XBRL context by period **and** entity/basis/dimensions, then verify units and reporting scale. Select a single compatible context family for quarterly P&L; treat half-year/annual cash flow separately. Preserve original values and chosen aliases for review.
2. Define `operating_revenue`, `total_income`, `other_income`, exceptional items, PBT, PAT, EBITDA/operating-profit proxy, OPM, EPS, and cash conversion explicitly. Do not call `(revenue - materials) / revenue` gross margin unless inventory, purchases, and cost-of-goods components support that definition. Use `UNKNOWN` when the filing does not supply a defensible value.
3. Reconcile cumulative cash-flow facts to a comparable cumulative EBITDA window. If quarterly CFO is needed, subtract the earlier cumulative cash flow **only when both filings share basis, fiscal year, currency, and source-proven publication history**. A missing earlier filing is unknown, not zero.
4. Separate audit opinion, limited review, unaudited status, pledge history, and promoter ownership activity into individually sourced checks. Set a predeclared policy for unknown fields; publish check coverage alongside pass rate. A strategy may omit an unavailable check, but must then describe a narrower filter and rerun it.
5. Build a stratified “golden filing” set across years, sectors, profitable/loss-making firms, standalone/consolidated, March/September/other quarters, restatements, and delisted names. Compare stored facts and derived metrics to source XML and the human-readable exchange filing with documented rupee rounding. Review every mismatch and sample beyond only winning trades.
6. Rebuild the PIT dataset to a **new versioned path**; publish before/after null, duplicate, quarantine, basis, timestamp, candidate, and trade deltas. Never patch the current Parquet in place.

**Exit gate:** zero unexplained material mismatches in the golden set; no false `auditor_clean`, basis, EPS, or cash-conversion values; every strict-run metric traceable to context, unit, source, and availability time. SEBI confirms cash-flow reporting is half-yearly in its [Integrated Filing FAQ](https://www.sebi.gov.in/sebi_data/faqfiles/apr-2025/1745399101865.pdf).

### Phase 3 — Historical universe, prices, and corporate entitlements

1. Reconcile the raw EOD panel to dated [NSE historical reports](https://www.nseindia.com/all-reports) with format-version handling for the 2024 bhavcopy change. Track source row, exchange/series, OHLCV, stale/missing sessions, and identity conflicts. Test random dates and every traded/held symbol, with extra sampling of discontinued names.
2. Construct historical eligibility from dated listing, series, liquidity, price, and filing evidence. Report counts per session/year and exclusion reasons: unlisted, no price, wrong series, no source-proven filing, suspended, unknown identity, bad corporate action. Test that adding an eventual delisting or a post-period IPO does not change earlier membership.
3. Separate raw executable prices from analytically adjusted histories. Apply splits/bonuses to actual whole shares and dated tax lots. For mergers, demergers, rights, dividends, fractions, and cash proceeds, use a sourced entitlement/event ledger with distinct allocation, trading, and payment dates.
4. Run strict replay in **collect-all-blockers mode**: checkpoint before each unresolved event, continue independent scenarios to enumerate every affected held symbol/date, and resolve against primary records. Do not assume last-close sale, zero recovery, or floor-with-no-cash as the official history. Show optional optimistic/pessimistic bounds separately.
5. Resolve AEGISLOG fractional entitlement, MANGCHEFER→PARADEEP delayed rights, OIL fractional payment timing, and every new blocker. If source evidence remains unavailable, report a shorter strict window or incomplete full-period run; do not remove a held winner/loser after inspecting its effect.

**Exit gate:** no unexplained missing held bar or fabricated liquidation in the published strict run; every holding's shares, cash entitlements, tradability, and security identity reconcile. A panel containing delisted bars alone does not pass this gate.

### Phase 4 — Engine, strategy, execution, and accounting correctness

1. Fix the stop contract in the production strategy and engine together. Persist entry raw/fill price, adjustment factor, peak as-of close, and the state transition at +20% once achieved. Assert no fallback from a missing required position field to today's close. Use same-basis comparisons and next eligible executable fill, including gap-through-stop behavior.
2. Remove the research duplicate as a source of performance claims. Make fundamental inflection a parameterized production variant with frozen config; research and paper import that exact implementation. Verify the declared EMA, revenue, OPM, volume, breakout, stop, and re-entry rules match the run manifest.
3. Specify entry and exit order timing. For EOD-only history, opening circuit/queue availability and market impact are uncertain; model conservative blocked/late fills and record uncertainty. For live paper, use contemporaneous side-specific executable quote and depth. Never use the completed execution day's EOD bar to decide at 09:16.
4. Preserve strict missing-price behavior; distinguish missing feed, suspension, delisting, and corporate conversion. Make unavailable exits remain pending with blocked capital. Validate special sessions, cash buffers, integer shares, limits, stale holdings, and duplicate order attempts.
5. Reconcile per-day opening cash + signed execution cash flows − fees/taxes + dated dividends/corporate cash to closing cash; reconcile marked holdings plus cash to NAV, and realized/unrealized P&L to total change. Keep tax assessed, paid, and payable separate, including the final partial financial year.
6. Profile the 2,108-symbol runner. Cache immutable indicators and indexed as-of filing lookups by dataset/config hash, stream progress and checkpoints, and benchmark before/after runtime. Performance work must produce identical orders/NAV on a fixed fixture and full audit run.

**Exit gate:** adversarial tests for stops, gaps, circuit locks, unavailable quotes, missing bars, fractional actions, costs, taxes, and restart/idempotency; backtest/paper replay parity for the same timestamp model; zero unexplained ledger difference. Follow `docs/STRATEGY_ONBOARDING_AND_PARITY_PLAYBOOK.md` and `docs/AUDIT_2026-11_FINDINGS_AND_REGRESSION_GUARDS.md` for each code change.

### Phase 5 — Reproduce, challenge, and publish results

1. Run the **old 20-year momentum** and **new fundamental inflection** configurations separately on frozen data versions. Save orders, fills, rejected/blocked orders, trades, positions, corporate events, daily cash/NAV, exclusions, warnings, exact config, source/code hashes, and a run manifest. A run with unresolved strict blockers cannot emit a certified CAGR.
2. Independently calculate each reported NAV/CAGR, drawdown, fees, taxes, returns, and every showcased trade from saved ledgers. Require exact order/position agreement and cash/NAV agreement within documented currency rounding. Verify the claimed start/end dates; the fundamental report is about roughly 2020–2026, not a 20-year test.
3. Compare against a date-matched benchmark and a simple no-skill or style-matched basket, with consistent dividends, taxes, exposure, and cash treatment. Report annual/regime results, turnover, concentration, contribution of top winners, survivorship/coverage by year, and all exclusions.
4. Predeclare 1.5× and 2× costs, later entry, blocked entry/exit, less favorable opening fills, larger capital, and unresolved-event bounds. These are stress results, not new optimized configurations.
5. Maintain an experiment registry containing **every** threshold/configuration tried, including failures. Use chronological development/validation and a genuinely untouched final holdout. If the holdout informs a change, retire it as development evidence. Start a forward paper period only after freezing rules and data treatment.

**Exit gate:** independently regenerated report from artifacts; no example-price discrepancy; complete limitations and sensitivity table; `VALID_HISTORICAL_SIMULATION` only when all strict data and engine gates pass. `RESEARCH_CANDIDATE` additionally needs independent holdout and robustness evidence. Historical CAGR remains descriptive, not an expected or guaranteed future return.

## 4. Contract for future metric tweaks

Keep **data, feature definition, strategy parameters, execution model, and report** independently versioned. A metric experiment changes only a declarative feature/strategy config: metric name, formula/version, accounting basis, period type, missing-value policy, required lookback, threshold, and decision cutoff. The runner records the complete attempted grid and locks data/engine hashes. A changed parser, timestamp rule, universe, or fill model creates a new dataset/engine version and requires a fresh baseline; it cannot be described as an improvement caused by a threshold tweak.

For each proposed metric, require: (1) source-to-feature lineage, (2) as-of truncation invariance, (3) coverage and missingness by year/sector/survivorship outcome, (4) independent hand-checked examples, (5) economic rationale declared before performance inspection, and (6) ablation on the same frozen run. Report both signal count and trade/NAV changes, including losers and rejected orders. Do not select or discard 2–3 troublesome shares based on their observed CAGR; an eligibility exclusion must be a historical rule applied before knowing outcomes.

## 5. Recommended implementation units and order

| Unit | Main paths | Reviewable output |
| --- | --- | --- |
| A. Audit harness and manifests | `scripts/`, `research/`, new versioned audit outputs | Frozen hashes, issue inventory, complete preflight and source coverage. |
| B. Filing schema/parser and as-of store | `src/nse_quant_lab/pit/`, `db/pit_models.py`, ingestion scripts | Append-only facts, provenance, context/period-correct metrics, rebuilt versioned Parquet. |
| C. Universe/security master and events | `data_loader.py`, panel builder, event modules | Dated identities, official/raw price reconciliation, entitlement ledger, strict blockers. |
| D. Position/execution contract | `engine.py`, `execution.py`, strategy, paper manager | Working stops, causal fills, strict missing data, integer/accounting parity. |
| E. Run/research/reporting | Inflection runner, shared results/report code, tests | Saved ledgers, independently calculated metrics, sensitivity and benchmark reports. |

After each unit: first add a failure-case test; make the smallest code/data migration; run targeted tests, the repository's audit regression gates, and relevant parity tests; inspect the diff and output hashes; then update this issue register. For strategy/engine changes the documented wider gates include `pytest tests/test_production_invariants.py tests/test_paper_failure_modes.py tests/test_order_id_isolation.py tests/test_backtest_paper_parity.py -v`, `pytest -m "not live_upstox"`, and the production health verifier. Running a verifier is read-only only if its side effects are confirmed first; no broker, live database, or deployment action is implied by this plan.

## 6. Completion criteria

The work is complete only when **both desired strict runs** either (a) pass all data, temporal, universe, corporate-action, execution, accounting, artifact, and independent-recalculation gates with a published limitations report, or (b) explicitly remain `INCOMPLETE` with named unresolved source events and no certified headline. A high CAGR, passing synthetic tests, or a clean OHLC shape check alone does not close any failed gate.
