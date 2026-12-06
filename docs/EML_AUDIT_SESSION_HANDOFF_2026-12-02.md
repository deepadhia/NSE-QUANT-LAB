# Session handoff: EML audit, basis re-run and docs cleanup (2026-12-01 / 12-02)

**Label: nothing committed or pushed; nothing in `src/` or production MongoDB changed.** Evidence labels: VERIFIED = executed or read this session; NOT RUN = not executed; UNVERIFIED = needs access I did not have.

## 1. Outcome (one paragraph)
The 2026-12-01 EML proof doc's 36.03% CAGR depends on an undisclosed data choice: the YoY gate can compare standalone with consolidated filings. With consistent bases EML returns about 19-22% CAGR with a -42% to -44% drawdown and trails `TrendMomentumPIT` in both sub-periods. Decision (agreed with the user): **do not build the `eml_pit` paper account**; do not tune TM or EML for CAGR; keep TM and the existing paper accounts as the forward evidence. A 30% CAGR is unrealistic; the register's planning range for the deployed setup is 15-18% post-tax.

## 2. What was done
| Step | Result | Status |
| --- | --- | --- |
| Audit of the 2026-12-01 proof doc against code, ledgers and raw XML | 13 findings (F1-F13), see `docs/EML_AUDIT_AND_STRATEGY_LEARNINGS_2026-12-02.md` section 2 | VERIFIED |
| Raw XML spot-check, 4 filings (CGPOWER, CARTRADE, SHAKTIPUMP, ANANTRAJ) | SHA-256 matches the store; values match; CGPOWER's store `pbt` is pre-exceptional (-37.45 Cr vs reported +116.22 Cr) | VERIFIED |
| Basis-mix replay over 3,143 gate passes and 140 trades | 6.8% of passes and 13 trades (about 49% of closed-trade P&L) mix bases | VERIFIED |
| Re-run, 6 arms x 3 windows (BASE, reported PBT x2, same-basis x3) | BASE reproduces the saved ledger exactly; reported PBT changes nothing; same-basis 19.78% / -42.5% (19-26) | VERIFIED |
| Middle-rule re-run (revenue within 5% / 10%) | 19.13% / 22.21%, DD -44.4% / -42.0% | VERIFIED |
| Server health check (`./venv/bin/python scripts/verify_production_health.py`) | All 5 checks passed; `^CRSLDX` latest 2026-12-01 (1d old); 6 active accounts | VERIFIED (user-pasted output) |
| Benchmark guard review | Daily ingest 17:55, pipeline decision-date check (exit 4), health check; TM fails safe to bear | VERIFIED in code |

## 3. Files created or changed
Created:
- `docs/EML_AUDIT_AND_STRATEGY_LEARNINGS_2026-12-02.md` (findings, re-run tables, strategy scoreboard, lessons, evidence index).
- `docs/EML_AUDIT_SESSION_HANDOFF_2026-12-02.md` (this file).
- `scratch/rerun_eml_basis_pbt.py` (re-run; `python scratch/rerun_eml_basis_pbt.py <windows> <arms>`, defaults to all; arms `BASE,PBT_OR,PBT_STRICT,SB,SB_PBT_OR,SB_PBT_STRICT,MID5,MID10`).
- `scratch/audit_eml_basis_mix.py` (basis-mix replay; writes `basis_audit_rows.csv` next to itself) and `scratch/audit_eml_xml_spotcheck.py` (XML check). Both were copied from the session scratchpad so the numbers stay reproducible; they hard-code `d:\Personal Projects\Learning-Lab` paths and the v5c PIT file.
- `results/research/eml_rerun_basis_pbt/` (`summary.csv`, `summary_mid.csv`, per-run ledgers; the per-run folders are now git-ignored).

Edited:
- `docs/EML_VALIDATION_PROOF_AND_IMPLEMENTATION_PLAN_2026-12-01.md`: superseded banner at the top only.
- `docs/RESULTS_REGISTER.md`: pointer line at the top and new section 8 (the file already had other uncommitted edits).
- `.gitignore`: appended `results/research/*/*/` and `research/eml_edge_test_2026-11-30/null_runs/` (cut uncommitted files from 1,819 to 336; nothing deleted).
- Memory: `learning-lab-eml-audit.md` and its `MEMORY.md` line.

## 4. Not done
- Item 3 (make R12/R13 recomputable): skipped by decision. Recording the MANGCHEFER event is explicitly not allowed yet (see `docs/AUDIT_2026-11_FINDINGS_AND_REGRESSION_GUARDS.md`); the alternative, bounded `write_off` / `last_close` re-simulations of R12/R13 (about 1 hour), was declined.
- Not re-run under the new basis rule: the random-gate null, ex-top-5 and filing-lag tests.
- Not checked: the server's `MONGO_DB` (run `grep -E '^MONGO_DB' .env` in `~/NSE-QUANT-LAB`; if it prints a name other than `stock_scanner`, the pipeline benchmark guard and the strategies' hardcoded `stock_scanner` read could differ). UNVERIFIED.
- Not run: pytest, and any comparison of the laptop's uncommitted `src/` changes (13 entries) with the server's deployed code. The server registry lists 5 strategies and no `pead_pit`.
- Optional items left from my list: tighten `test_every_pit_strategy_is_wired_into_all_operational_scripts` (it only checks that the id string appears in each file); pre-register acceptance criteria for the TM forward accounts; copy the research caches in `~/.gemini/antigravity/brain/.../scratch/*.pkl` somewhere durable.

## 5. Caveats to carry forward
- The same-basis rule is strict (it rejects stocks with no same-basis prior); the middle rule uses a revenue-ratio equivalence test I chose. The honest range for EML is roughly 19-22%, not a point estimate.
- Re-runs use the v2 panel and the uncertified v5c PIT store; headline v4_jsll rows were not re-run.
- All EML figures are in-sample over a single bull-leaning 2019-26 window.
- The old proof doc's "VERIFIED" labels must not be trusted without the learnings doc.
- A pasted summary from another assistant compared EML against TM on mixed windows and labelled a pre-tax row as post-tax; the corrections are in this session's transcript, not in the docs.

## 6. Commit state (user decision)
Everything above is uncommitted. Suggested grouping if you commit: (a) docs (`docs/EML_*`, `docs/RESULTS_REGISTER.md`), (b) `scratch/` scripts, (c) `.gitignore` and the summary CSVs under `results/research/`. Never push without your own review; pushing is yours.
