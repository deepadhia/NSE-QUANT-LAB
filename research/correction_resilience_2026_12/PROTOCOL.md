# Frozen Experiment Protocol — Track 1: Correction Resilience & Recovery Strength (`correction_resilience_2026_12`)

**Status:** **FROZEN PRIOR TO OUTCOME EVALUATION** (`2026-12-05`). Zero forward-return or profitability outcomes have been computed or inspected.  
**Implementation Reference:** [features.py](features.py) (SHA-256 `e227a7ba4cabe66ffdeb215a8b033850893859c7e3ea6362c5554a5d1921b58e`)  
**Non-Outcome Readiness Artifact:** [non_outcome_feasibility.json](../../results/research/correction_resilience_2026_12/non_outcome_feasibility.json) (`304.8s`)

---

## 1. Primary Research Question
During causally observable `^CRSLDX` market corrections, do NSE `EQ` stocks demonstrating (a) multi-session relative outperformance (`R01`), (b) benchmark down-day resilience (`R02`), or (c) early causal bounce off correction lows as the benchmark reclaims `EMA21` (`R03`) earn positive incremental returns and stronger 2x winner capture **beyond** what is explained by low historical beta (`beta_252`), low volatility (`vol_63`), static `RS_252`, and recent momentum (`ret_21`/`ret_63`)?

---

## 2. Canonical Data, Eligibility & Window
- **Data:** `external/nse_archive/clean_panel_execution_v2.parquet` (SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`) + MongoDB `stock_scanner.benchmark_ohlcv` (`^CRSLDX`, `0` missing dates).
- **Window:** `2020-06-01` indicator warm-up; signal evaluation `2022-01-01` through `2026-10-30` (exploratory / previously inspected era; never labeled untouched OOS).
- **Base Eligibility (`base_elig` at decision date `t`):**
  - `series == "EQ"`, `raw_close >= ₹20.0`, `hist_n >= 252`.
  - Liquidity: `adt50m >= ₹3 Cr` (primary, `1,606` unique issuers) and `adt50m >= ₹10 Cr` (production-tier robustness, `1,212` unique issuers).
  - Unverified corporate-action quarantine: zero unverified `price_adjustment_factor` transitions (including `NaN`/`None` `share_action_verified`) in `[t-251 .. t]`.

---

## 3. Exact Causal Feature & Signal Arm Definitions (`features.py`)

### 3.1 Causal Benchmark Correction State (`^CRSLDX`)
- `bench_dd252(t) = bench_close(t) / max(bench_close[t-251 .. t]) - 1.0`
- **Episode State Machine:** `corr_active` enters `True` when `bench_dd252 <= -0.07` and exits (`False`) only when `bench_dd252 > -0.02`. Zero future troughs or recovery endpoints are used.
- Observed episodes in `2022–2026`: 6 active intervals satisfying adequate session depth (`2022-01-24..2022-09-12` `157d`, `2022-09-26..2022-11-01` `25d`, `2023-01-27..2023-05-26` `80d`, `2024-10-25..2025-10-10` `239d`, `2026-03-04..2026-08-03` `102d`, `2026-09-28..2026-10-30*` `23d`).

### 3.2 Signal Arms (`cooldown = 40` benchmark sessions per arm, filter-first)
Inside the current active episode capped at the trailing `60` benchmark sessions (`lo_r = max(ep_start, t - 59)`), requiring **`obs_corr_n >= 15`** valid adjacent return pairs and **`obs_dn_n >= 7`** valid benchmark down-day pairs (missing stock bars are never forward-filled):
1. **`R01_CORR_RESIL_ALL`:** `corr_ready & (close > sma200) & (resil_all >= 0.60) & (cum_excess_corr > 0.0)`
   *(Feasibility volume: `1,634` dedup signals / `841` issuers at `>= ₹3 Cr`; `1,212` / `609` at `>= ₹10 Cr`; non-outcome `beta_252` Spearman `-0.10`.)*
2. **`R02_CORR_RESIL_DOWN`:** `corr_ready & (close > sma200) & (resil_dn >= 0.60) & (cum_excess_dn > 0.0)`
   *(Feasibility volume: `2,898` / `983` at `>= ₹3 Cr`; `2,019` / `684` at `>= ₹10 Cr`; note strong non-outcome `beta_252` correlation **`-0.53` to `-0.54`** — must pass beta/volatility controls.)*
3. **`R03_CAUSAL_RECOV_TURN`:** `corr_ready & (bench_close >= bench_ema21) & (bars_since_obs_low >= 5) & (obs_recov_from_low >= 0.08) & (cum_excess_corr > 0.0) & (close >= sma50)`
   *(Causal observable low `min(close[ep_start..t])` only; `78.5%`/`75.6%` remain marked `not_recovered_flag=True` with no future duration assigned. Feasibility: `7,629` at `>= ₹3 Cr`, `5,058` at `>= ₹10 Cr`; strong `ret_21` correlation `+0.60`.)*

---

## 4. Baselines, Fair Controls & Outcomes
- **Deduplication & Selection:** Filter-first per arm (`40`-session cooldown using benchmark session index). Evaluate (1) standalone vs same-date eligible pool (`ALL` & `REGIME_ON`), (2) strict matched controls (`month × beta_252_tercile × vol_63_tercile`, `month × RS_252_quintile`, `month × ret_21_quintile`, and `month × beta_252_tercile × RS_252_tercile` — ZERO fallback relaxation, reporting coverage, unique controls, max reuse, and pre/post covariate balance), (3) equal-budget top-`K=10` weekly comparison vs `CTRL_LOW_BETA`, `CTRL_STATIC_RS252`, and `CTRL_RECENT_RET21`, and (4) `TrendMomentumPITStrategy` & `MinerviniStrategy` monthly candidate-ranking overlays (`A_TM_RESIL`, `A_MIN_RESIL`) preserving identical native eligibility sets (`K=5, 10, 15`).
- **Outcomes (next-session open fill `t+1`, `0.2%` slippage, censoring trailing unverified CA & endpoint):**
  - **Short/medium swing:** `5, 10, 20, 40, 60` trading sessions (mean, median, P10, MAE, MFE, `+5/+10/+20%`, conservative `+5/-5` `20d`, `+10/-5` & `+20/-10` `60d`, time to `+10%`).
  - **Long/leader capture:** `126, 252, 504` sessions (`2x/3x/5x` closed-horizon attainment, precision, recall, early capture `< 50%` off 252d low, lead time vs `TrendMomentumPIT` including non-converting triggers).
- **Inference:** Conservative two-way cluster bootstrap (symbol + month, worst-case 95% CI and max p-value), Benjamini-Hochberg FDR across `(arm × horizon)` families, year-by-year (`2022..2026`) stability, and concentration diagnostics.

---

## 5. Pre-Registered Advance, Limited-Advance & Rejection Gates
- **Minimum Sample & Coverage:** `>= 100` mature signals per tier AND strict matched-control coverage **`>= 70%`** with covariate balance verified (`|mean diff beta| <= 0.15`, `|mean diff vol| <= 5 pp`).
- **Advance Gate (to `fixed_r_execution.py` + `EMA100`/`SMA150` exit testing):**
  - At least one arm (`R01`, `R02`, or `R03`) achieves positive BH-significant (`q < 0.10`) incremental lift at **`>= ₹10 Cr` AND `>= ₹3 Cr`** against **BOTH** `(month × beta_252 × vol_63)` AND `(month × RS_252)`/`(month × ret_21)` matched controls, beats comparable equal-budget baselines (`CTRL_STATIC_RS252` / `CTRL_RECENT_RET21`), AND holds positive direction in `>= 3` calendar years / episodes.
- **Limited-Advance Gate (Ranking Overlay Only):**
  - Fails standalone gate **OR** shows promise strictly as a `TrendMomentumPIT` / `Minervini` tie-break (`K=10` `252d` or `60d` delta positive with `p < 0.05` and consistent sign across `K=5, 10, 15`) without reducing `2x` precision or `>= ₹10 Cr` recall.
- **Rejection Gate (`NO GO`):**
  - Lift vanishes (`q >= 0.10` or negative/flat spread) once `beta_252 × vol_63` or `ret_21`/`RS_252` controls are applied -> close Track 1 cleanly (`NO GO`), do NOT run `fixed_r_execution.py` or portfolio backtests, and move sequentially to Track 2 (`HV1`).

---

## 6. Pre-Outcome Protocol Addendum (`2026-12-05` Independent Review)

Frozen primary definitions in `features.py` (SHA-256 `e227a7ba4cabe66ffdeb215a8b033850893859c7e3ea6362c5554a5d1921b58e`) and §§1–5 above remain **unmodified**. This addendum freezes mandatory descriptive diagnostics and sensitivity comparators **prior to any Track 1 outcome inspection**.

### 6.1 Correction Episode Structure, Peak Reference & Signal Multiplicity
1. **Peak-reference clarification (`features.py` L55–56, L77, L94):** Both entry (`dd252 <= -0.07`) and exit (`dd252 > -0.02`) evaluate `bench_dd252 = bench_close / bench_peak252 - 1.0` against the **moving 252-session high (`bench_peak252`)**, not the fixed episode-start peak (`ep_peak_close`). Over episodes spanning > 1 year or rolling off an older peak, `bench_peak252` slips downward: `ep_id=4` (`15886.15 -> 15781.25`) and **`ep_id=6` (`24496.90 -> 23735.70`, `-3.11%`)**, ending `ep_id=6` at `-1.68%` below `bench_peak252` (`-4.73%` below `ep_peak_close`). Keep frozen definitions unchanged and report fixed-peak context alongside episode tables.
2. **Seven `ep_id` intervals inside `2022-01-01`..`2026-10-30`:** Because benchmark state warms from `2020-01-01`, late-2021 `ep_id=2` carries across `2022-01-03..2022-01-12` (`8` sessions) already meeting `obs_corr_n >= 15`, adding `ep_id=2` signals (`>= ₹3 Cr / >= ₹10 Cr`: `R01=55/35`, `R02=134/90`, `R03=387/234`) alongside the `6` episodes originating inside `2022–2026` (`ep_id=3..8`). `ep_id=8` (`2026-09-28..2026-10-30`, `23d`, `dd=-9.14%`) is incomplete at panel end and produces `R01`/`R02` (`111/197` at `3Cr`) with `0` `R03` (`bench_turn_ema21=0d`), and forward outcomes `> 20d` censored at `2026-10-30`.
3. **Why `R03` produces `7,629` (`>= ₹3 Cr`) / `5,058` (`>= ₹10 Cr`) signals across 6+1 episodes:** `bench_turn_ema21` is a sustained state (`bench_close >= bench_ema21` during `corr_active`, `311` sessions in `2022–2026`, including `123` days inside `239d` `ep_id=6`), not a one-day crossover event, and `40`-session benchmark cooldown permits re-triggering up to `5–6` times inside long episodes (`ep_id=6` accounts for `3,117 / 7,629` `R03` signals at `3Cr`: `1,127` first-in-episode + `1,990` repeats; across all arms min observed gap = `40` exact benchmark sessions). `bars_since_obs_low` counts stock sessions while cooldown uses benchmark `sess_idx`.

### 6.2 Predefined Episode-Dependence & Multiplicity Diagnostics (Descriptive)
Statistical power is strictly constrained by **`6` within-window macro episodes** (`1` incomplete) rather than `1,212–7,629` correlated stock rows. Every Phase 1 report must include:
- **Per-episode breakdown (`ep_id=2..8`)**: raw returns, matched-control lift, and `2x` rates separately per episode.
- **Equal-episode-weighted vs signal-weighted mean lift** (`ep_id=3..7` complete episodes + full `ep_id=2..8` summary).
- **First-in-episode (`1` signal per `(symbol, ep_id)`) sensitivity view** alongside full `40`-session deduplicated results (separating `ep_id=6` re-trigger leverage on `R03`).
- **Leave-one-episode-out (`LOEO`)** range (minimum/maximum lift when dropping each `ep_id`) and explicit **`excl_ep6` (`2024–2025`)** summary.
- **Incomplete episode & outcome-censoring split**: separate closed-horizon (`5d..252d`) mature signals vs truncated `ep_id=8` (`2026-09..10`).

### 6.3 Same-Date Sensitivity Comparators (Preserving Month-Based Primary)
Month-based matching (`month × ...`) pools all eligible stock-dates in the same calendar month when episode severity shifts intra-month (e.g., `-9%` panic early in the month vs `-3%` rebound later, leaving higher `dRet21` / within-month beta drift). Preserving `MONTH_BETA3_VOL3` and `MONTH_BETA3_VOL3_RS3` as the frozen primary comparators, Phase 1 also runs pre-registered **exact same-date (`date × ...`) sensitivity comparators** (verified non-outcome `>= 99.8%` coverage on `2022–2026`):
- **`DATE_BETA3_VOL3`** (`100.0%` / `99.98%` cov, `max_reuse <= 7`): isolates same-day beta/volatility regime without changing date (`dBeta` in `[-0.037, -0.001]`).
- **`DATE_BETA3_VOL3_RS3`** (`99.80%–99.93%` cov, `max_reuse <= 9`): tightest pre-signal covariate balance (`|dBeta| <= 0.039`, `|dVol| <= 0.68 pp`, cuts `R01`/`R02`/`R03` `dRet252` imbalance from `+34.8/+28.9/+17.4 pp` down to `+10.2/+6.4/+3.4 pp` and `R03` `dRet21` to `+6.7–6.8 pp`).
- **`DATE_RS5`** (`100.0%` cov on valid `ret_252`, `max_reuse <= 7`): checks pure cross-sectional RS control vs equal-date cohort (`note:` leaves `-0.26` `dBeta` imbalance on `R02`, confirming why `DATE_BETA3_VOL3_RS3` is stronger).
- Report covariate balance (`mean/median diff` for `beta_252`, `vol_63`, `ret_252`, `ret_21`, `adt50m`), unique controls, and max control reuse for every comparator. Any positive gate claim must hold directionally under `DATE_BETA3_VOL3_RS3` as well as frozen `MONTH_*` controls.

---

## 7. Pre-Outcome Infrastructure & Caliper Addendum (`2026-12-05`)

Frozen primary `R01–R03` rules in [features.py](features.py) (SHA-256 `e227a7ba4cabe66ffdeb215a8b033850893859c7e3ea6362c5554a5d1921b58e`) remain **untouched**. All Track 1 Phase 1 outcome, matching, episode, and statistical evaluations must run on `research/eval_v2/` (`horizons.py`, `matching.py`, `inference.py`, `multibagger.py`).

### 7.1 Pre-Registered Exact-Date Caliper Comparators (`DATE_CALIPER_Z035` & `DATE_CALIPER_Z050`)
Because `DATE_BETA3_VOL3_RS3` still leaves `+11.54 pp` `dRet21` and `+10.09 pp` `dRet252` imbalance on `R01`, Phase 1 adds two strict same-date `k=5` nearest-neighbor caliper comparators (`match_controls_v2`) across all `7` dimensions (`beta_252`, `vol_63`, `ret_252`, `ret_21`, `ret_63`, `log10(adt50m)`, plus `hist_n >= 252`), excluding all raw treatment `(symbol, date)` triggers (`sig_r0*`) and self-matches without unauthorized fallback:
- **`DATE_CALIPER_Z035` (Primary strict-balance caliper, `|dz| <= 0.35` on all `6` continuous z-features):**
  - Pre-outcome non-outcome audit (`>=3Cr` | `>=10Cr`):
    - `R01`: `7.65%` (`125/1,634`, `ESS=141.9`, `max|SMD|=0.074`, `dRet21=+0.17pp`) | `7.01%` (`85/1,212`, `ESS=94.3`, `max|SMD|=0.081`, `dRet21=+0.39pp`).
    - `R02`: `11.73%` (`340/2,898`, `ESS=395.3`, `max|SMD|=0.091`, `dRet21=+0.18pp`) | `9.16%` (`185/2,019`, `ESS=199.6`, `max|SMD|=0.101`, boundary — flagged `INCONCLUSIVE_IMBALANCE` if strict `< 0.10` applied).
    - `R03`: `3.79%` (`289/7,629`, `ESS=300.8`, `max|SMD|=0.082`, `dRet21=+0.22pp`) | `2.77%` (`140/5,058`, `ESS=143.8`, `max|SMD|=0.089`, `dRet21=+0.19pp`).
- **`DATE_CALIPER_Z050` (Sensitivity coverage caliper, `|dz| <= 0.50`):** Preserves higher `15.1%–40.1%` coverage (`R01` `30.48%` / `25.25%` achieves `max|SMD|=0.098 / 0.097 < 0.10`; `R02`/`R03` auto-tag `INCONCLUSIVE_IMBALANCE` with `max|SMD| = 0.115–0.130`).
- Report full SMD, median diff, quantile overlap, `ESS`, matched vs unmatched treatment outcomes, and `ret_last_close` + `ret_write_off` inference cleanly. If `max|SMD| >= 0.10` under both strict calipers or matched sample `< 100`, mark incremental causal inference **INCONCLUSIVE** rather than forcing matches.

### 7.2 Interpretation Disclosures & Fixed-Peak Sensitivity ([fixed_peak_sensitivity.py](fixed_peak_sensitivity.py))
- Moving `bench_peak252` governs both `-7%` entry and `-2%` exit in `features.py`; `R03` uses a sustained `bench_close >= bench_ema21` state (not a one-day crossover) and re-triggers after `40`-exchange-session cooldown (`ep_id=6` contributes `3,117 / 7,629 = 40.86%` of `R03` at `>=3Cr` and `2,183 / 5,058 = 43.16%` at `>=10Cr`).
- Pre-registered sensitivities: (a) `first-in-episode` (`1` signal per `(symbol, ep_id)`), and (b) causal `fixed-pre-episode-peak` exit sensitivity via `compute_fixed_peak_benchmark_state` (unchanged in `ep_id=2,3,5,7,8`; extends `ep_id=4` from `25d` to `29d` and `ep_id=6` from `239d` ending `2025-10-10` to `296d` ending `2026-01-02`).
- Macro episode statistical power (`N=6` within-window episodes) and `2022–2026` `504d` outcomes are governed strictly by `eval_v2.inference` safeguards (`LIMITED_EPISODE_SAMPLE_DESCRIPTIVE_ONLY`; no decisive macro significance claimed from `6` episodes).

---

## 8. Decision Taxonomy & Resolution of Frozen Criteria (`2026-12-05`)

Frozen §§1–5 promotion gates (`>= 70%` strict matched coverage **and** `BH q < 0.10` significance across `>= 3` episodes/years) are preserved **unchanged** for full strategy promotion — **no threshold relaxation** is permitted after inspecting outcomes. Because exact-date covariate-balanced matching (`DATE_CALIPER_Z035`: `2.8%–11.7%`; `R01 DATE_CALIPER_Z050`: `30.48%` / `25.25%`) narrows overlap below `70%` and `eval_v2.inference` withholds valid p-values across `N=6` macro episodes, Track 1 Phase 1 resolves each `(arm, tier)` outcome strictly into one of five distinct decision labels:

1. **Exploratory descriptive evidence:** Standalone returns, barrier probabilities, MAE/MFE, equal-budget top-`K=10` weekly portfolios vs `CTRL_STATIC_RS252` & `CTRL_RECENT_RET21`, per-episode (`ep_id=2..8`), `first-in-episode`, `LOEO`, and `504d` touch stats. Descriptive only (no causal attribution or strategy promotion).
2. **Incremental evidence on matched subpopulation:** Directional lift and `|SMD| < 0.10` balance on the matched slice (`R01 Z050`: `498` matches `30.48%` at `>= ₹3 Cr`, `306` matches `25.25%` at `>= ₹10 Cr`, `max|SMD| < 0.10`; plus `Z035` sensitivity). Reported alongside matched-vs-unmatched treatment differences to expose subpopulation selection.
3. **`INCONCLUSIVE` (insufficient overlap or statistical support):** Assigned whenever `inference_valid == False` (including `LIMITED_EPISODE_SAMPLE_DESCRIPTIVE_ONLY` or `horizon >= 504d` in `2022–2026`), OR balanced caliper matching fails `max|SMD| < 0.10` / `< 100` matches (`< 70%` coverage). Never coerced into fake significance, **and failure to produce a valid p-value is NEVER relabeled `NO GO` unless point estimates themselves fail**.
4. **Negative evidence (`NO GO`):** Assigned when standalone excess vs same-date eligible pool, equal-budget comparators (`CTRL_STATIC_RS252` / `CTRL_RECENT_RET21`), balanced matched-subpopulation spreads (`DATE_CALIPER_Z050`/`Z035`), or frozen `MONTH_*` comparators are flat/negative (including `ret_write_off`), OR production candidate ranking (`A_TM_RESIL` / `A_MIN_RESIL`) degrades or fails consistency across `K=5, 10, 15`. Closes Track 1 without running `fixed_r_execution.py` or portfolio backtests.
5. **Full strategy advancement:** Requires satisfying ALL frozen §5 gates (`>= 70%` balanced matched coverage, `BH q < 0.10` with valid multi-axis/episode inference, equal-budget superiority, and multi-episode stability). **Explicitly unreachable from the 2022–2026 exploratory sample alone** (`6` episodes); therefore no strategy promotion can occur from Phase 1 without separate pre-2022 validation or prospective observation.
