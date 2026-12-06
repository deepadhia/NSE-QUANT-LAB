# Handoff: close the evidence gaps, then improve the 2020–2026 fundamental-inflection result

**Written:** 2026-11-20 (independent re-check of the repo after the "all 16 findings fixed" summary).
**Read first:** `AGENTS.md`, `BACKTEST_VALIDATION.md`, `docs/PIT_DATA_HANDOFF_2026-11-20.md`, `docs/TRUE_PIT_BACKTEST_AND_DATA_PLAN_2026-11-19.md`.
**Change control:** nothing here authorizes a commit, push, deployment, broker/live-DB action or overwriting any existing Parquet. Nothing was changed by the review that produced this file except this document.
**Evidence labels:** VERIFIED = executed/inspected in this review; PROPOSAL = needs your approval before it is run; UNVERIFIED = needs a probe.

---

## 1. Where things really stand

### 1.1 What is genuinely done (VERIFIED)
- v3 dataset `data/pit/v3/bitemporal_financials_v3.parquet`: SHA-256 matches its manifest; 46,239 records, 2,128 symbols, 44,241 (95.7%) with exchange-published timestamps; 1,998 unproven (1,917 `FILENAME_INFERRED`, 81 `ESTIMATED_45D`) are excluded from the strict view (41,506 strict-eligible records, 2,061 symbols).
- Strict run archived in `results/backtests/inflection_4slots_100000_20261120_050444/` (8 ledgers). Metrics match the quoted figures: NAV ₹1,93,270.56, calendar CAGR 10.16%, max DD −36.42%, Sharpe 0.29, 52 trades, 27% win rate, PF 1.50.
- Code fixes for F01/F02/F04/F05/F07/F08/F09/F10/F12 exist and have tests. Quarantine no longer uses later quarters (`pit_ingestion.py`).
- `missing_held_bar_policy=strict`, `unverified_share_action_policy=strict`, `fractional_entitlement_policy=strict`; the run completed with no blockers.

### 1.2 What is NOT done, despite the summary
| # | Gap | Evidence |
| --- | --- | --- |
| G1 | **No golden-filing set** (300-filing comparison of stored facts and release times to source XML/exchange page). | No such file/script in repo; `run_manifest.json` `open_gates[0]` says "not performed". |
| G2 | **No independent NAV/CAGR recalculation and no benchmark comparison.** | `open_gates[4]`; no benchmark flag in the runner. |
| G3 | **No stress runs on this run** (1.5×/2× slippage, +1-day entry, blocked days). `--slippage-mult` exists but was not executed/archived; no entry-delay flag exists. | `results/backtests/` holds only the base run. |
| G4 | **Survivorship gap (F11) only disclosed.** 56 of 768 ended symbols have filings (7%); plan threshold was ≥80% or a survivorship-limited label on the result. | `pit_preflight_v3_2026-11-20.json` `panel_overlap`. |
| G5 | **Pre-tax result presented as "net".** `deduct_annual_tax=false`, `tax_payable=0`. | `run_manifest.json` config, `metrics.json`. |
| G6 | **Truncation-invariance test is near-tautological** (the selector already filters by release date; the test compares it with a pre-filtered copy). It does not cover strategy decisions or stored `is_quarantined` flags. | `tests/test_pit_truncation_invariance.py`. |
| G7 | **Docs inconsistent:** handoff §2 says 32,691/11,065/4,273; v3 manifest/preflight say 32,639/11,167/3,989. Section 10 thresholds still "proposals, not approved". | compare docs vs `research/pit_preflight_v3_2026-11-20.json`. |
| G8 | **F14 (20-year entitlements)** still open; **dated security master** and **corporate-event ledger** for held symbols not built. | handoff §4 steps 3–4; `corporate_action_ledger: []`. |
| G9 | **"106 of 106 tests" is a subset.** Full suite collects 476 tests; `pytest -m "not live_upstox" -q` on 2026-11-20 gave **475 passed, 1 skipped in 178 s, 0 failures** (VERIFIED). Record this number in the docs instead of 106. | pytest run. |
| G10 | **Full-run label is `INCOMPLETE`**, so no CAGR from it may be quoted as evidence (AGENTS.md / BACKTEST_VALIDATION.md). | `validation_label`. |

### 1.3 What the result actually says (VERIFIED from `trades.csv`, `daily_nav.csv`)
- Realised net P&L of 52 trades: **₹63,159**. The other ~₹30k of the ₹93k NAV gain is unrealised on 3 open positions (~₹1.43 lakh holdings at the end).
- **One trade, APARINDS (2023-02 → 2025-01), netted ₹71,503 – more than the whole realised total.** Excluding it: realised **−₹8,344**, PF **0.93**. Excluding the top 3 trades: **−₹50,383**.
- Payoff shape: 26 initial-10% stops lose ₹103k (avg −12% of cost, 33-day hold); 11 trailing-stop winners make ₹129k (avg +44% of cost, 171-day hold); 15 EMA200 exits make ₹37k (avg +12%, 184-day hold). Average win +53%, average loss −10% of cost.
- Trade-level bootstrap (20,000 resamples of the 52 trades): mean per-trade return +6.9%, 90% interval [−2.4%, +18.5%]; probability mean ≤ 0 is **14%**; PF 5th–95th percentile **0.70–3.80**. This is *not* statistically distinguishable from no edge, and the sample is 52 trades in one regime.
- By entry year (realised): 2021 +28k, 2022 −29k, 2023 +109k, 2024 −20k, 2025 −37k, 2026 +12k. Calendar NAV: +35%, −27%, +65%, +33%, −29%, +26% (YTD).
- Utilisation: average 61% invested; 25% of sessions have **zero** open positions; 34% of sessions are <50% invested. 19 of 126 orders (15%) were skipped for exceeding the +2% gap limit.
- Costs: fees ≈ ₹4.5k, slippage ≈ ₹8.5k on ₹34 lakh turnover (≈ 0.4% round-trip drag).

**Conclusion to carry forward:** the pipeline is now far more trustworthy than before, but the strategy result is an outlier-driven, wide-confidence, pre-tax, survivorship-limited number. Do not describe 10.16% as the strategy's expected return.

---

## 2. Goals and constraints (from memory/AGENTS.md)
Robust, scalable alpha; profit factor target near 2; stop-out streaks are accepted; **do not tighten stops** to improve the numbers; no tuning on the final holdout; eligibility rules fixed before looking at results; never remove a name/quarter after seeing its return; every tried configuration is logged, including failures.

---

## 3. Plan A — close the evidence gaps (do these before any improvement work)

Work in this order. Each item writes its numbers to `research/` and can only *lower or confirm* the headline; none may be tuned.

### A1. Approve and freeze thresholds (30 min, you)
Decide the handoff §10 thresholds in writing, in a dated file `research/thresholds_frozen_<date>.json` (strict coverage ≥95%/yr, ended-symbol coverage ≥80% or label, golden-set mismatch rules, stress pass/fail). Commit/freeze before the next run.

### A2. Independent recalculation and benchmark (small; do first)
- Write `scripts/recompute_run_metrics.py` that reads only `orders.csv`, `executions.csv`, `daily_nav.csv`, `trades.csv` and re-derives: cash ledger, NAV, realised/unrealised split, fees, calendar CAGR, drawdown, PF — and fails on any rupee-level mismatch with `metrics.json`. Do not import engine code.
- Add a benchmark sleeve: Nifty 50 TRI and Nifty 500 TRI (or best available total-return series from `scripts/ingest_benchmarks.py`), same dates, same capital, reported as excess CAGR, beta, up/down capture. Also an "equal-weight all strict-eligible signals, no slot limit" comparator to separate signal quality from slot selection.
- Output: `research/run_recompute_<runid>.json`. Update `open_gates[4]` only when it passes.

### A3. Stress and sensitivity suite on the same run (re-uses the runner)
Pre-declared, all archived with their own manifests:
1. `--slippage-mult 1.5` and `2.0`.
2. **New flag `--entry-delay-days N`** (N=1): enter one session later. Requires a small engine/runner change with a test.
3. **New flag `--blocked-day-pct p`**: deterministic, seeded random sessions where entry/exit cannot fill (defer to next session).
4. Gap limit sensitivity: `gap_limit_cap_pct` 1%, 2%, 4% (skipped orders were 15%, likely the strongest announcements – this tests adverse selection both ways).
5. Tax: enable `deduct_annual_tax=true` (`tax_model=india_fy`) and report pre-tax and post-tax side by side; verify short-term/long-term lot split on the 15 EMA200 and 11 trailing exits.
Report each as a row in one table; label any row with PF < 1 or CAGR < benchmark plainly.

### A4. Golden-filing set (the biggest outstanding gate)
- Script `scripts/build_golden_set.py` (seeded) draws ~300 filings, stratified by year (2020–2026), quarter (Mar vs other), basis, profit/loss, and **must include every filing that triggered a trade (52 entries) and the 5 largest contributors' full filing history**, plus a random sample of non-trade filings and ≥20 filings from ended symbols.
- For each: compare stored revenue, PBT, PAT, EBITDA proxy, EPS, CFO + period, basis, audit flag and `timestamp_known` against (a) the raw XML named by `raw_xbrl_hash` and (b) the exchange's human-readable result page / broadcast time. Output a mismatch table `research/golden_set_<date>.csv` and a summary JSON.
- Acceptance (from the handoff): zero unexplained material mismatches. Any systematic parser error → fix, rebuild v4, redo the whole set (no spot patches), re-run the strategy.
- **Priority within the set:** APARINDS 2022-Q3 and 2022-Q4 filings (the trade carrying the result), and release times for all three big winners. If the APARINDS entry signal is wrong, the whole headline changes.

### A5. Strengthen the as-of test (G6)
Add tests that (a) run the *strategy's candidate selection* on full vs physically truncated data for 1,000 `(symbol, date)` pairs and compare candidate lists, (b) assert `is_quarantined`/`quarantine_reason` for each record is reproducible from only records released on or before that record's own release date (rebuild quarantine on a truncated store and compare), (c) assert strict view never contains `FILENAME_INFERRED`/`ESTIMATED_45D`.

### A6. Survivorship closure (G4, G8) — largest effort, decides the claim
1. **Probe first (1–2 days):** can NSE/BSE still serve results for the 712 ended symbols without filings? Sample 30 (5 delisted per year-band). Record `NO_FILING_SOURCE` for those that cannot be served. Also send the one enquiry to NSE Data & Analytics / BSE about historical broadcast timestamps and delisted coverage (handoff §11).
2. **Build the dated security master** (ISIN, symbol history, first/last bar from the price panel, delisting/suspension reason). Report per-year coverage of filings and prices by outcome (survives / delisted / suspended) in `research/survivorship_coverage_<date>.json`.
3. **Bound the bias instead of guessing it:** run three predeclared scenarios on the same signals — (i) ended symbols with no filings simply unavailable (current), (ii) a conservative haircut: for each year, assume a fraction of eventual signals fall in untested ended names and take a loss-heavy payoff drawn from the observed ended-with-filings trades (needs ≥ ~20 such trades; if fewer, say so), (iii) restricting the claim to symbols with `price + filing` coverage ≥ threshold in that year. State the result as a range, not a point. Cross-check magnitude against the arXiv 2603.19380 estimate (~4.9pp/yr for smallcaps; leads only).
4. If ended-symbol coverage stays <80% in any year, **that year carries a "survivorship-limited" label in every report.**

### A7. Corporate-event ledger for held symbols (G8, F14)
Implement the handoff's "collect-all-blockers" mode (list every held symbol/date with a factor jump lacking a verified event or a missing held bar; do not stop at the first). Resolve each held-symbol event from NSE/BSE primary records into the ledger (ex/record dates, ratios, fractions, allotment/tradability, cash payment dates, tax basis). Re-run strict; expect `corporate_action_ledger` to be non-empty where events exist. F14's 20-year study (AEGISLOG, MANGCHEFER→PARADEEP, OIL) stays a separate track — do not merge it with 2020–2026.

### A8. Documentation hygiene (G7, G9)
Correct the stale counts in handoff §2, change "FIXED … certified" wording in `TRUE_PIT_BACKTEST_AND_DATA_PLAN` §2a for any item whose acceptance check above has not run (use **CODE-FIXED, EVIDENCE PENDING**), record the full test count (`pytest -m "not live_upstox" -q`) with date, and add one line to `docs/RESULTS_REGISTER.md` for this run with label `INCOMPLETE` and the three caveats (pre-tax, survivorship-limited, outlier-driven).

**Exit of Plan A:** manifest `open_gates` empty or each remaining item explicitly accepted; label may rise to at most `VALID_HISTORICAL_SIMULATION` (never "validated edge").

---

## 4. Plan B — improving the result (only after A2–A4 pass)

Principles: improvements must come from structure (diversification, utilisation, selection), not from tighter stops or parameter polishing. Develop on 2020-01 → 2023-12, validate on 2024-01 → 2025-06, keep **2025-07 → 2026-10 as the untouched holdout** (it is already visible in the current run, so it is *contaminated* for this strategy family; state this and, where possible, add forward paper evidence as the clean holdout). Log every configuration tried in `research/experiment_registry_inflection.csv`, including losers. Maximum **6 predeclared variants** below; no further variants after seeing results.

### B0. Diagnose first (cheap, no new backtests)
- Trade-level attribution table: year, sector, signal strength (SUE, revenue growth, OPM delta), market regime, exit reason → R-multiple. Does signal strength predict outcome monotonically? If not, the ranking is not adding value.
- Candidate-universe funnel per year: signals generated → passed forensic filter → affordable/liquid → gap-skipped → traded. Quantify how many valid signals the 4-slot limit discarded and what happened to them (needs a "shadow ledger" that simulates untaken signals with the same exit rules).
- Skipped-order study: outcomes of the 19 gap-skipped entries under the same exit rules (adverse-selection check).

### B1. Breadth and sizing (primary lever; addresses the one-trade dependence)
Test 4 (baseline), 8, 12, 20 slots with equal-capital slots and a fixed **risk-per-trade** variant (position size = risk budget / initial stop distance, capped). Report: PF, CAGR, DD, top-trade share of P&L, bootstrap interval. Target: top-trade share of realised P&L < 40% and bootstrap probability(mean ≤ 0) < 5%. Capacity check: position ≤ participation limit (already `max_volume_participation_pct=10%`) and report implied ₹ capacity.

### B2. Idle-cash policy (25% of sessions flat, 61% average invested)
Predeclared: park idle cash in a liquid-fund/overnight proxy (or Nifty BeES if tradable with costs) and recall it for entries with a one-session lag. Report return contribution separately from strategy P&L so it is not mistaken for alpha.

### B3. Signal ranking and selection
Replace first-come/first-signal selection with an explicit score (e.g. rank by SUE and revenue growth percentiles, or a composite) when signals exceed free slots. One scoring rule, declared up front; compare to random selection among eligible signals (permutation test: does the score beat random picks?).

### B4. Market-regime entry filter (2022 and 2025 were both −27–29% years)
One filter, entry-only, exits untouched: e.g. broad index (Nifty 500) above its 200-day average, or breadth (% of universe above 200DMA) above a floor. Predeclare the form and one parameter value before running; report with and without. Reject it if it only helps 2022/2025 by removing names after the fact.

### B5. Forensic filter coverage
Pledge, promoter selling, auditor opinion and gross margin are all `UNKNOWN` (omitted under `narrowed_unsourced`). Source the shareholding-pattern iXBRL (promoter pledge/encumbrance) with its own release times and reintroduce the check. Compare trades with/without; if the pledge check removes losers materially it is a real quality gain, otherwise drop it.

### B6. Longer sample for statistical power
52 trades cannot resolve the edge. Extend the strict run backwards (2016–2019) **only if** proven release times exist there (check coverage by year from the ledger; strict window starts where ≥95% is proven). Roughly doubles the number of trades and covers another regime. Do not extend by switching back to estimated timestamps.

### Decision rule for adopting any variant
Adopt only if, on the validation window *and* across all stress rows: PF ≥ 1.5, bootstrap probability(mean ≤ 0) < 10%, top-trade share < 50%, post-tax post-cost excess return vs benchmark > 0, and the result does not change sign under +1-day entry or 2× slippage. Otherwise report a valid negative result (consistent with the Finance-Guru and NSE-Quant-Lab audits). Do not "rescue" it by tuning.

### Explicitly rejected (do not do)
Tighter initial/trailing stops; relaxing the gap/circuit rules; re-including `ESTIMATED_45D`/`FILENAME_INFERRED` timestamps; dropping APARINDS or any ended name; adjusted prices for floors/fills; adding variants after viewing results.

---

## 5. Suggested session order
1. A8 doc fixes + full test run (record count) — 1 session.
2. A2 recompute + benchmark, A3 stress/tax — 1–2 sessions.
3. A4 golden set (APARINDS and big winners first) — 2 sessions; may force a v4 rebuild.
4. A5 stronger as-of tests — 1 session.
5. A6 probe → security master → bounded survivorship scenarios — multi-session; decides what may be claimed.
6. A7 event ledger for held symbols — alongside A6.
7. B0 diagnostics → B1 → B2 → remaining B items, one at a time, registry updated after each.
8. Update `docs/RESULTS_REGISTER.md`, handoff §1 and `AGENTS.md`-required report (changes, verification, assumptions, label).

## 6. Commands

```powershell
# full regression (record the total in the docs)
python -m pytest -m "not live_upstox" -q

# existing strict run (baseline reproduction; writes a new timestamped folder)
python scratch/backtest_inflection_portfolio.py --pit data/pit/v3/bitemporal_financials_v3.parquet --forensic-policy narrowed_unsourced --slots 4

# slippage stress (flag exists today)
python scratch/backtest_inflection_portfolio.py --pit data/pit/v3/bitemporal_financials_v3.parquet --forensic-policy narrowed_unsourced --slots 4 --slippage-mult 1.5
python scratch/backtest_inflection_portfolio.py --pit data/pit/v3/bitemporal_financials_v3.parquet --forensic-policy narrowed_unsourced --slots 4 --slippage-mult 2.0

# slot breadth (flag exists; --slots accepts several values)
python scratch/backtest_inflection_portfolio.py --pit data/pit/v3/bitemporal_financials_v3.parquet --forensic-policy narrowed_unsourced --slots 8 12 20

# preflight (read-only)
python scripts/pit_preflight.py --pit data/pit/v3/bitemporal_financials_v3.parquet --panel external/nse_archive/clean_panel_execution_v2.parquet --out research/pit_preflight_v3_recheck.json
```
New flags/scripts still to be written (with tests): `--entry-delay-days`, `--blocked-day-pct`, a benchmark option, `scripts/recompute_run_metrics.py`, `scripts/build_golden_set.py`, blocker-collection mode, shadow-ledger of untaken signals.

## 7. Rules for the next session
- A passing unit suite is not a validity claim; report the label from `BACKTEST_VALIDATION.md` with every number.
- Keep pre-tax and post-tax, gross and net, separate and named.
- Never state "survivorship-free", "unbiased" or "bug-free"; state measured coverage and the bounded range.
- Do not quote the 10.16% CAGR without "INCOMPLETE, pre-tax, outlier-driven (one trade > total realised P&L), survivorship-limited".
- Any rebuild writes a new versioned path (v4…), never in place, with before/after preflight.
- Do not commit or push; the user does that.

## 8. Definition of done
- `open_gates` empty or each remaining gate explicitly accepted by you in writing.
- Golden set: zero unexplained material mismatches; recompute script passes to the rupee; stress table and benchmark comparison archived; post-tax figures reported.
- Survivorship range reported per year with outcome coverage; limited years labelled.
- Improvement variants (if any) adopted only under the §4 decision rule, with the experiment registry complete.
