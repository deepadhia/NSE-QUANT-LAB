# Shared Evaluation Infrastructure Remediation & Verification Report (`2026-12-05`)

**Status:** Shared evaluation remediation (`P0.1–P0.4`, `P1.1–P1.2`, Track 3 `B1–B5`) implemented, tested, and quantified across preserved v2 reruns (`phase1_2022_2026_v2/` and `phase3_4_2022_2026_v2/`). **Full Track 3 (`RS_Line`) execution remains `HELD` pending independent audit review.** Production code (`src/`, `scripts/`, live MongoDB) and frozen historical outputs (`phase1_2022_2026/`, `phase3_4_2022_2026/`) remain untouched.

---

## 1. Summary of Defects Remediated

| Ticket | Module(s) Changed | Root Cause | Remediated Behavior |
| :--- | :--- | :--- | :--- |
| **`P0.1` Causal Weekly Selection** | [research/eval_v2/selection.py](../../../research/eval_v2/selection.py); Track 0–3 runners | Top-`K` weekly equal-budget selectors filtered candidates on next-session `exec_ok == True` before ranking, peeking at day `t+1` fills/halts. | Strips `exec_ok` / outcome columns prior to ranking, freezes `intended_picks_n`, reports `filled_picks_n`, `failed_exec_n`, `idle_cash_pct`, and `mean_cash_wo_*`, and isolates explicit execution-time `TRY_NEXT` queue substitution. |
| **`P0.2` Post-Entry `trail5` Labels** | [research/eval_v2/horizons.py](../../../research/eval_v2/horizons.py) | `trail5` 5-day rolling median overlapped pre-entry close bars inside initial holding days `[k_ent .. k_ent+3]`. | Computes 5-day trailing median strictly over post-entry holding bars `[k_ent .. k_end]` (`min_periods=1`), ensuring `max_mult_trail5 <= max_mult_raw` with zero pre-entry leakage. |
| **`P0.3` Symmetric Pre-Target Capture** | [research/eval_v2/multibagger.py](../../../research/eval_v2/multibagger.py) | Capture counts merged post-doubling entries in `[base-21 .. horizon_end)` and failed to enforce symmetric own-horizon maturity & pre-target attainment. | Records `first_raw_target_sess`, `first_smooth_target_sess`, and `horizon_end_sess`; separates `legacy_broad_overlap_*` from actionable pre-target capture (`base_sess - grace <= sig_sess < first_target_sess`, mature own entry, own target `< horizon_end_sess`). |
| **`P0.4` Two-Sided Execution Slippage** | [research/eval_v2/horizons.py](../../../research/eval_v2/horizons.py) | Mature endpoint return charged `entry_fill = open * (1 + s)` without exit-side slippage (`close * (1 - s)`). | Applies two-sided slippage `(close * (1 - s)) / (open * (1 + s)) - 1.0` (`-0.3992%` on constant `100.0` at `s=0.002`; excludes statutory brokerage/STT) while keeping `ENDED_*` last-close valuation marks and `-1.0` write-offs distinct. |
| **`P1.1` Holding-Path Observability** | [research/eval_v2/horizons.py](../../../research/eval_v2/horizons.py) | `MATURE` conflated zero-gap holding paths with endpoints that had missing intermediate sessions before maturity. | Separates strict `MATURE` (`path_complete == True`, `miss_cnt == 0`) from `MATURE_ENDPOINT_INCOMPLETE_PATH` (`miss_cnt > 0`: finite terminal return preserved while MAE/MFE/touch/ambiguous barriers mask to `NaN`). |
| **`P1.2` Overlay & Attrition Balance** | [research/eval_v2/overlay_parity.py](../../../research/eval_v2/overlay_parity.py), [research/eval_v2/matching.py](../../../research/eval_v2/matching.py), [research/eval_v2/inference.py](../../../research/eval_v2/inference.py) | Overlay diagnostics dropped missing outcomes silently (`[₹10, ₹20)` raw price or pre-window dates) without equal-count/cash-aware deltas; matched suite lacked per-horizon post-attrition balance & explicit axis scope. | Retains `intended_picks_n`, reports `missing_outcome_n`, `missing_raw_px_10_20_n`, `exec_failed_n`, adds `SAME_DATE_EQUAL_EXEC_COUNT` and `SAME_DATE_CASH_AWARE_INTENDED`, and logs `post_attrition_coverage_pct`, `post_attrition_max_abs_smd`, `post_attrition_ess`, and `CONSERVATIVE_ONE_AXIS_SENSITIVITY`. |
| **Track 3 `B1–B5` Gates** | [research/rs_line_leadership_2026_12/lead_time.py](../../../research/rs_line_leadership_2026_12/lead_time.py), [features.py](../../../research/rs_line_leadership_2026_12/features.py), [run_phase1_study.py](../../../research/rs_line_leadership_2026_12/run_phase1_study.py) | Intermediate session gaps, conversion after unverified CA/non-EQ/censor, `rolling` vs `fixed_ref`, benchmark gaps, and `L01` overlay parity ties. | Explicitly tracks `brk_status_*`, `econ_status_*`, `mae_win_status_*`, `GAP_MISSING_SESSION`, `CENSORED_UNVERIFIED_CA`, `conv_ref_rate_wc_pct`, and deterministic overlay rank parity. |

---

## 2. Historical Impact & Materiality Findings (Phase 2)

Source files: [phase2_impact_summary.csv](phase2_impact_summary.csv), [phase2_materiality_assessment.json](phase2_materiality_assessment.json), and Track 0/1/2 `v2` manifests.

1. **`P0.1` Causal Weekly `exec_ok` Decoupling:**
   - **Track 2:** `190 / 33,111` (`0.574%`) intended picks failed next-session execution; `385` intended rows had rank/membership shifts relative to `exec_ok`-filtered ranking (`24 / 2,370` = `1.013%` slots changed on `3Cr CTRL_STATIC_RS252`, `14 / 2,370` = `0.591%` on `10Cr`).
   - **Track 1:** `123 / 12,676` (`0.970%`) intended picks failed execution.
   - **Track 0 (`10Cr`):** `0.38%–0.59%` failed execution rate.
2. **`P0.2` Pre-Entry `trail5` Truncation (`1,705,671` aligned Track 2 `>= ₹3 Cr` `out_win` rows):**
   - Strictly `20` label flips across the entire matrix (`8 / 255` `touch_2x_20d`, `2 / 2` `touch_3x_20d`, `6 / 6,257` `touch_2x_60d`, `4 / 124,545` `touch_2x_252d`, `0` on `504d`), and **`0` flips** overlapping Track 1/2 weekly picks or `3,270` Track 2 multibagger episodes.
3. **`P0.4` Two-Sided Slippage & `P1.1` Missing Path (`1,705,671` Track 2 rows):**
   - Mean mature return shift: `-0.2017 pp` (`20d`), `-0.2073 pp` (`60d`), `-0.2391 pp` (`252d`), `-0.3035 pp` (`504d`); Track 1/2 matched-spread difference `<= 0.017 pp`.
   - `0` liquid `>= ₹3 Cr` endpoints reclassified from `MATURE` to `MATURE_ENDPOINT_INCOMPLETE_PATH`.
4. **`P1.2` Overlay Missing Outcomes:**
   - `NATIVE K=10` logged `10 / 600` (`1.67%`) missing outcomes (all on `2021-12-31` pre-window rebalance; `0` in `[₹10, ₹20)` raw price band) and `2 / 600` `NON_EQ_ENTRY` fails.
5. **Concluding Classifications:**
   - **Track 0 (`A00..A05`), Track 1 (`R01..R03` + overlays), Track 2 (`V00..V04` + `BRK_250` + overlays):** **`NUMERICALLY CHANGED, DECISION UNCHANGED`**. All `CLOSED NO GO` verdicts stand; `0` balanced matched comparisons reach `BH q < 0.10` (`Track 2` min `q = 0.174`).
   - **Preserved Discovery #3 (`TrendMomentumPIT` `252d 2x` Capture at `>= ₹10 Cr`):** **`MATERIAL CHANGE, CONCLUSION REQUIRES RE-EVALUATION`**. Legacy broad overlap (`526/530` pool, `4` missed; `154/530` `Top-15`, `376` missed) included post-doubling selections (`legacy_broad_tm_missed_pool = 2` / `top15 = 374` on remediated episodes). Under symmetric actionable pre-target rules (`528` mature `2x` episodes), **`TM_ELIG_POOL` captured `182` (`34.47%`, `346` missed) and `TM_TOP15` captured `33` (`6.25%`, `495` missed)**.

---

## 3. Row-Level Evidence Ledgers (`4A–4D`)

Consolidated under [\_ledgers/](_ledgers/) (`audit_ledgers_summary.json`):

| Section | Ledger File(s) | Coverage & Sampling Rule | Key Verified Counts |
| :--- | :--- | :--- | :--- |
| **4A Weekly Selections** | [audit_4a_weekly_selections.csv.gz](_ledgers/audit_4a_weekly_selections.csv.gz)<br>[audit_4a_exec_ok_counterfactual_changes.csv.gz](_ledgers/audit_4a_exec_ok_counterfactual_changes.csv.gz) | **100% Full Population** of Track 2 weekly intended picks (`3Cr` + `10Cr`) enriched with `original_rank_exec_ok_only` vs `corrected_rank`, fill status, reject reason, maturity, and forward outcomes. | `33,111 / 33,111` rows; `190` failed fills; `385` rank/membership shifts; `561` counterfactual diff rows. |
| **4B Multibagger Episodes** | [audit_4b_multibagger_episodes.csv.gz](_ledgers/audit_4b_multibagger_episodes.csv.gz)<br>[audit_4b_changed_labels_20rows.csv.gz](_ledgers/audit_4b_changed_labels_20rows.csv.gz) | **100% Full Population** of Track 2 episodes (`3Cr` + `10Cr`, `252d` + `504d`) comparing original vs corrected smooth/raw labels, plus **all 20** flipped rows across `1,705,671` `out_win` rows. | `3,270 / 3,270` episodes (`0` flips on episode rows) + `20 / 20` `out_win` label flip rows. |
| **4C Momentum Winner Capture** | [audit_4c_tm_winner_capture.csv.gz](_ledgers/audit_4c_tm_winner_capture.csv.gz) | **100% Full Population** of Track 2 episodes scored directly against `TrendMomentumPITStrategy` monthly decision dates, `tm_rank`, `Top-15` status, pre/post-target classification, extension from base, and own forward outcomes. | `3,270 / 3,270` rows. On `10Cr 252d` (`528` eps): `33` `ACTIONABLE_PRE_TARGET_TOP15`, `149` `ACTIONABLE_PRE_TARGET_POOL_ONLY`, `50` `PRE_TARGET_TOP15_OWN_MISS_OR_UNRESOLVED`, `292` `PRE_TARGET_POOL_OWN_MISS_OR_UNRESOLVED`, `2` `POST_TARGET_ONLY_POOL`, `2` `NEVER_IN_TM_POOL`. |
| **4D Matched Comparisons** | [audit_4d_balance_summary.csv.gz](_ledgers/audit_4d_balance_summary.csv.gz)<br>[audit_4d_covariate_balance.csv.gz](_ledgers/audit_4d_covariate_balance.csv.gz)<br>[audit_4d_matched_comparisons_sample.csv.gz](_ledgers/audit_4d_matched_comparisons_sample.csv.gz) | **Population balance** across Track 1 (`360` comparison rows; `67,179` max `60d` matched signals) & Track 2 (`480` comparison rows; `28,912` max `60d` matched signals). **Deterministic pair sample** across first 3 + last 3 + every 20th signal date + first 5 non-`MATURE` `60d` dates per arm (`V01_HV1` balanced `DATE_CALIPER_Z035` & imbalanced `DATE_RS3_POS_MATCH`; `BRK_250` `DATE_CALIPER_Z035`) against **full `10Cr` eligible pool** (`DATE_RS3_POS_MATCH` caps displayed pairs/signal at `5` with exact `weight = 1 / n_stratum`). | `124` summary rows, `434` covariate rows, `758` exact pair rows across `59` sampled dates per arm. |

---

## 4. Verification Evidence (Before-Fix RED vs After-Fix GREEN)

1. **Before-Fix TDD RED Failure Output (verbatim session logs in [before_fix_failing_tests_2026-12-05.log](before_fix_failing_tests_2026-12-05.log)):**
   - **Track 3 `B1–B5` RED run (`2026-12-05T17:31:17+05:30`):** `pytest research/rs_line_leadership_2026_12/test_rs_line_leadership.py` -> **`5 failed, 5 passed in 1.69s`** (`KeyError: 'brk_status_5d'`, `ImportError: summarize_lead_time_rows`, `KeyError: 'has_missing_sess_252'`, overlay score mismatch `1.0417 vs 0.5417`).
   - **`eval_v2 P0.1–P1.2` RED run (`2026-12-05T18:43:20+05:30`):** `pytest research/eval_v2/test_eval_v2.py` -> **`6 failed, 10 passed in 3.16s`**:
     - `test_p01_causal_weekly_selection_invariant_to_future_execution - ModuleNotFoundError: No module named 'research.eval_v2.selection'`
     - `test_p02_smoothed_multibagger_zero_pre_entry_contamination_and_invariance - assert 1.0 == 0.0`
     - `test_p04_round_trip_slippage_and_terminal_mark_distinction - isclose(-0.001996007984031989, -0.003992015968063978)`
     - `test_p03_episode_pre_target_capture_rejects_post_double_and_later_run - KeyError: 'first_raw_target_sess'`
     - `test_p11_holding_path_observability_vs_endpoint_return - AssertionError: 'MATURE' == 'MATURE_ENDPOINT_INCOMPLETE_PATH'`
     - `test_p12_overlay_missing_outcome_audit_and_post_attrition_balance - KeyError: 'intended_picks_n'`

2. **Post-Edit Static & Unit Test Verification (run after final script/doc additions, verbatim log in [after_fix_pytest_2026-12-05.log](after_fix_pytest_2026-12-05.log)):**
   - **Command 1 (`py_compile`):** Compiled all `.py` files in `research/eval_v2`, `research/rs_line_leadership_2026_12`, `research/volume_participation_2026_12`, `research/correction_resilience_2026_12`, and `research/emerging_leadership_2026_12` -> **exit `0`**.
   - **Command 2 (`pytest`):** `pytest research/eval_v2/test_eval_v2.py research/rs_line_leadership_2026_12/test_rs_line_leadership.py research/volume_participation_2026_12/test_volume_participation.py research/correction_resilience_2026_12/test_correction_resilience.py research/emerging_leadership_2026_12/test_correctness_gates.py tests/test_production_invariants.py -v` -> **`84 passed in 10.48s`** (`0` failures, `0` skips: `16` `eval_v2`, `11` Track 3, `5` Track 2, `6` Track 1, `10` Track 0, `36` production invariants).
   - **Legacy swing & impulse test run (prior run in `results/research/eval_v2/final_regression_test_execution_2026-12-05.log`, untouched modules):** `37 passed in 5.96s` (`technical_patterns_2026_12` + `impulse_consolidation_2026_12`).

3. **Track 3 Real-Data Smoke Execution (`smoke_phase1/`):**
   - **Command:** `python research/rs_line_leadership_2026_12/run_phase1_study.py --smoke --no-reuse`
   - **Result:** Exit `0` (`elapsed_sec: 377.76`, `120` top liquid symbols, all `10` summary tables + `_ledgers/` + manifests written under [results/research/rs_line_leadership_2026_12/smoke_phase1/manifest.json](../rs_line_leadership_2026_12/smoke_phase1/manifest.json)).

---

## 5. Remaining Blockers & Unresolved Items

1. **Track 3 Full Run (`phase1_2022_2026`) — `HELD`:** Full-universe execution remains paused pending external audit approval of `research/eval_v2/` remediation.
2. **`HVE / HVIPO` Volume Signals — `DATA-BLOCKED`:** Deferred pending verified NSE historical IPO/listing dates (`D08`).
3. **Queued Attribution & Static `RS252` Robustness Studies — `NOT EXECUTED`:** Candidate-to-Portfolio Winner Capture Attribution (`TrendMomentumPIT` `182 -> 33`) and issuer/episode-deduplicated equal-count `Static RS252` checks are documented in [RESEARCH_BACKLOG.md](../../../docs/research_knowledge/RESEARCH_BACKLOG.md) and intentionally unexecuted.
4. **Live MongoDB Paper Account / `strategies` State — `UNVERIFIED`:** Not queried during this offline packaging session ([CHAMPION_STRATEGY_BASELINE.md](../../../docs/CHAMPION_STRATEGY_BASELINE.md)).
