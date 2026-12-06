# EML audit, basis re-run and strategy learnings (2026-12-01 / 12-02)

**Label: research record, in-sample, not a result to quote as proof.** Nothing in `src/` or MongoDB was changed by this work. Evidence labels: VERIFIED = executed or read this session against files on disk; REGISTER = taken from `docs/RESULTS_REGISTER.md` and not re-verified here; JUDGMENT = my opinion.

## 1. Bottom line

1. **EML (`eml_pit`) is not worth building as a paper account.** Its 36.03% CAGR (2019-05 to 2026-10) depends on an undisclosed data choice. With consistent filing bases it falls to 19-22% with a drawdown of -42% to -44%, below `TrendMomentumPIT` in both sub-periods. (VERIFIED)
2. **A 30% CAGR is not a realistic expectation for any strategy here.** The register's own planning range for the deployed setup is **15-18% post-tax**, because the 20.5% backtest is not out-of-sample (about 180 configurations tried), one holding (CUPID) is 39% of NAV, and the 2021-26 edge over a no-skill basket was only 0-3pp. (REGISTER)
3. **Among the strategies tested, `TrendMomentumPIT` is the only one with a number that reproduces to the trade (R11, 709 trades).** The others are close but not recomputable or correlated with it (section 3). (REGISTER; JUDGMENT on "worth the time")
4. **The most useful next step is forward evidence**, not more tuning on 2019-26 data, which has been used for nearly everything.

## 2. EML audit findings (all VERIFIED unless stated)

| # | Finding | Evidence |
|---|---|---|
| F1 | The YoY gate can compare a standalone latest filing with a consolidated prior-year filing, because `select_known_filings_asof` prefers consolidated per period. 6.8% of 3,143 reproducible gate passes mix bases (45% in 2019). 13 of 140 trades did, carrying 49% of closed-trade P&L (CUPID, APARINDS, CARTRADE, SHAKTIPUMP, ALKYLAMINE). | basis audit over `test1_rows.csv` and the 140-trade ledger |
| F2 | The store's `pbt` is profit before exceptional items, not reported PBT. CGPOWER (28% of P&L): XML shows -37.45 Cr before exceptional items and +116.22 Cr reported PBT. 533 rows flip PBT sign. | raw XML, SHA-256 matches the store |
| F3 | The "strict PBT" arm (30.13%) tested pre-exceptional PBT, not the spec, and has no generator script. Correctly applied, the spec rule changes nothing (section 4). | `results/research/eml_forensic_v4`, re-run |
| F4 | Doc Test 1 year-by-year figures (+16.9, +14.1, +7.5, +2.1, -3.7, 0.0, +0.5) do not match the repo output (+11.1, +15.6, +8.0, +2.3, -0.4, 0.0, -0.7). The "3,150 vs 2,016" analysis has no script. Criterion (c), at least 5 of 7 years positive, passes only through 2024 at +0.02pp. | `test1_output.txt`, recompute |
| F5 | Test 2 (random gate) is dominated by CGPOWER: 22 of 38 nulls hold it as top trade. The null ignores data availability and passes 52.7% of candidates versus 61.7% for non-financials. | `test2_null_runs.csv` |
| F6 | The doc's ex-top-5 section omits the 19-22 row, where EML (15.63%) loses to TM (16.82%). Full-period gain over TM ex-top-5 is +1.7pp with -50% drawdown. | `eml_validation_nonfin_extop5.csv` |
| F7 | The +15-day filing-lag test improved results (36.67% vs 36.03%; 43.27% vs 38.06% in 23-26). That is noise larger than the claimed edge, not evidence of robustness. | adversarial summary |
| F8 | The "reconciliation" is mostly circular (NAV identity from the engine's own columns). "share_count_mismatch_days" compares position counts, not share counts. | `forensic_validate_eml_v4.py` |
| F9 | The XML audit covers only the top-15 winners and passes on any matching number in the file. | same script |
| F10 | ex-1 / ex-3 are NAV subtractions, not re-simulations. Final NAV is unliquidated (about 38% of P&L unrealized, no deferred tax). | same script, `daily_nav.csv` |
| F11 | v5c PIT data has no certification output, while the PIT status doc says no return on the incomplete v5 may be quoted and the release-clock gate (R3) is open. | `research/db_certification_*v5_*` |
| F12 | Production wiring: class default is `initial_stop_mode="FIXED"` and `cost_mult=1.0` (validated: ATR4, 2.0); the pipeline calls `get_strategy(class, cfg)` with no kwargs; `_bench()` swallows errors and returns "bear" (silent no-buys); a missing `financial_symbols.json` silently disables the financials exclusion; `is_unproven_timestamp` is a blacklist. Local `^CRSLDX` ended 2026-11-02 when checked on 2026-12-01 (local DB only). | code read, read-only Mongo query |

## 3. Strategy scoreboard (REGISTER, plus my EML rows)

| Strategy | Window | Post-tax CAGR | Max DD | Note |
|---|---|---|---|---|
| `trend_momentum_pit` (R11, deployed) | 2007-26 | 20.50% (20.75% calendar) | -41.4% | CUPID = 39% of NAV; planning range 15-18% |
| `alpha_semivol_pit` (R12) | 2007-26 | 19.71% | -42.2% | no saved NAV curve, not recomputable |
| `minervini_trend_template` (R13) | 2007-26 | 18.02% | -45.3% | 0.86 correlation with TM; not recomputable |
| `fip_momentum_pit`, `pocket_pivot_pit`, `uptrend_pullback_mr` (R7) | 2007-26 | 16.02% / 10.59% / failed | - | research-only |
| `pead_pit` / inflection | 2019-26 | about 10-11%, pre-tax, incomplete | -36.2% | closeout 2026-11-22: selections tripled less often than random (24.8% vs 31.9%) |
| EML as written | 2019-26 | 36.03% | -28.4% | not reliable (F1) |
| EML, consistent basis | 2019-26 | 19.1-22.2% | -42% to -44% | below TM in both sub-periods |

Caveat on comparisons: EML could only be tested over 2019-26, a bull stretch for TM (27-29%). TM's 20-year figure is 20.5%. The Reddit/blog archetype row (3.25-15.12% vs 17.21%, 2007-19) was not verified here.

## 4. Basis / PBT re-run (VERIFIED; `scratch/rerun_eml_basis_pbt.py`, `results/research/eml_rerun_basis_pbt/`)

Setup: ATR4, 10 slots, Rs 1L, 2x slippage, India-FY tax, v2 panel, v5c PIT store. The BASE arm reproduced the saved ledger exactly (19-22: NAV 260,332).

| Arm | 19-22 | 23-26 | 19-26 | PF (19-26) |
|---|---|---|---|---|
| BASE (mixed bases allowed) | 29.85% / -27.9% | 38.06% / -24.0% | 36.03% / -28.4% | 2.19 |
| Reported PBT, OR or strict | identical to BASE | identical | identical | 2.19 |
| Same-basis (strict) | 13.89% / -37.1% | 26.10% / -41.1% | 19.78% / -42.5% | 1.50 |
| Middle rule, 5% tolerance | 12.60% / -39.2% | 26.10% / -41.1% | 19.13% / -44.4% | 1.49 |
| Middle rule, 10% tolerance | 13.46% / -37.7% | 26.10% / -41.1% | 22.21% / -42.0% | 1.65 |

Reading: reported PBT changes nothing; the basis rule is the whole effect. Run-to-run noise from path changes is about +/-1.5pp. The equivalence test (revenue ratio) is my heuristic and not the only possible one.

## 5. Lessons for future research (JUDGMENT, grounded in the above)

1. **Pre-register data-handling choices**, not just parameters (basis, which PBT field, how ties are broken). Here one such choice was worth about 16pp.
2. **A single mega-winner can carry a result.** Report ex-top-N by re-simulation, not by subtracting P&L.
3. **A null test must use the same eligible set**, and its result should be reported with and without the top outlier.
4. **A "VERIFIED" check must test something other than the code's own output.** Row-level checks should sample losers and random trades, not only the winners, and should match tags, not just numbers.
5. **Same-window comparisons only.** Do not set a 2019-26 number against a 2007-26 number.
6. **Do not tune on 2019-26.** About 180 configurations are already tried. Judge changes on forward data.
7. **Docs must cite a script for every number.** Figures with no generator (F3, F4) cannot be trusted.

## 6. What is and is not worth doing (JUDGMENT)

- **Not worth it:** building `eml_pit` (WS1-WS6 of the 2026-12-01 plan), CAGR tuning of TM or EML, further challengers on daily NSE cash-equity momentum.
- **Possibly worth a few runs:** a pre-declared sizing or position-cap test aimed at TM's -41% drawdown and concentration, not at CAGR.
- **Worth continuing:** forward paper accounts for TM (and the existing alpha_semivol and Minervini accounts), with live fills compared to the backtest.
- **If EML is revisited:** only as a research-only shadow signal log with a pre-registered basis rule. It cannot be validated across 2007-19 because PIT filings do not exist before 2018.

## 7. Evidence index

- Audit and re-run script: `scratch/rerun_eml_basis_pbt.py`; results `results/research/eml_rerun_basis_pbt/` (`summary.csv`, `summary_mid.csv`, per-run ledgers).
- Original EML evidence: `results/research/eml_forensic_v4/`, `eml_adversarial_falsification/`, `eml_validation_nonfin_extop5/`, `research/eml_edge_test_2026-11-30/`.
- Superseded claims doc: `docs/EML_VALIDATION_PROOF_AND_IMPLEMENTATION_PLAN_2026-12-01.md` (do not rely on its "VERIFIED" labels without this file).
- Not re-run under the new basis rule: the null, ex-top-5 and lag tests.
