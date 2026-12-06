# Phase 3–4 Findings: Emerging Leadership & RS Acceleration (2022-01 to 2026-10)

**Status:** Complete exploratory feasibility evaluation (`2022-01-01` through `2026-10-30`, warmed from `2020-06-01`, `clean_panel_execution_v2.parquet`, SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`).  
**Scope & Boundaries:** Production (`src/`, `scripts/`, `tests/`, MongoDB) untouched. Because `2022–2026` has been previously inspected in Learning Lab work, results below are exploratory falsification evidence, not untouched OOS proof. Phase 5–7 (`fixed_r_execution.py`, `EMA100`/`SMA150` exit studies, 20-year replay) remain **NOT RUN**.

---

## 1. Pre-Outcome Correctness & Mechanism Resolutions

1. **Candidate-Count Consistency & Strict Subset Invariance (`A03 ⊆ A01`):**
   - Verified the earlier Phase 1 scratch discrepancy (`860` vs `872` unique symbols at `>= ₹10 Cr`) came solely from omitting the `< 80` upper RS bound on the scratch turnover test line.
   - On the frozen [`features.py`](features.py) definitions (`A01_RS_ACCEL`: `close > sma200`, `45 <= RS_252 < 85`, `ΔRS252_21 >= 15`, `ret_21 > 0`; `A03_RS_ACCEL_TO = A01 & TO_EXP >= 1.5`), subset invariance holds strictly (`0` exceptions, enforced at runtime & in [`test_correctness_gates.py`](test_correctness_gates.py)):
     - `>= ₹3 Cr`: `A01` = `42,399` raw (`4,328` dedup63, `1,307` syms) vs `A03` = `24,382` raw (`2,650` dedup63, `1,207` syms).
     - `>= ₹10 Cr`: `A01` = `26,063` raw (`2,788` dedup63, `894` syms) vs `A03` = `13,677` raw (`1,623` dedup63, `812` syms).
2. **Causal Mechanism of `ΔRS252_21` (`2022–2026` Non-Outcome Audit):**
   - Cross-sectional membership churn noise is negligible: Broad-EQ `ΔRS252_21` vs fixed balanced-cohort paired `ΔRS252_21` across 58 month-ends has Spearman `r = 0.99972`, median `|diff| = 0.252` rank pts.
   - However, `ΔRS252_21` is driven strongly by the **12-month-old dropoff leg**: Spearman correlation `+0.502` with `ret_21`, **`-0.545`** with `ret_21_lag252` (`P_{t-252}/P_{t-273}-1`), and `+0.781` with `(ret_21 - ret_21_lag252)`. Across `42,399` raw `A01` rows, **`76.6%`** had `ret_21_lag252 < 0` (`27.2%` `< -10%`), and `12.0%` had `ret_21 < +5%`.
   - Split outcome check (`a01_mechanism_split_3cr.csv`): `NEG_LAG252_DROPOFF` (`n=2,504` at `252d`) earned `21.384%` (`12.22%` `2x`) vs `POS_LAG252_CLEAN` (`n=875`) `17.942%` (`10.74%` `2x`).

---

## 2. Short-Term & Long-Term Signal Quality (`ALL` Regime, Both Liquidity Tiers)

Source: [`signal_quality_summary.csv`](../../results/research/emerging_leadership_2026_12/phase3_4_2022_2026/signal_quality_summary.csv)

| Tier | Arm | H | Mature N (Syms) | Mean / WO (%) | Med / P10 (%) | MAE / MFE_hi (%) | `Up5/10/20%` or `2x/3x/5x%` | Barrier (`+5/-5`, `+10/-5`, `+20/-10`) | Excess vs SameDate (95% 2-Way CI) | `BH q` |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `>=3Cr` | `A00_STATIC_RS` | `20d` | `6,874 (1,386)` | `1.23 / 1.16` | `-0.33 / -13.80` | `-9.48 / +11.66` | `53.8 / 33.6 / 12.8` | `+5/-5`: **`37.62%`** | `+0.626 [+0.268, +0.971]` | **`0.000`** |
| `>=3Cr` | `A01_RS_ACCEL` | `20d` | `4,275 (1,301)` | `0.83 / 0.75` | `-0.56 / -13.09` | `-8.88 / +10.59` | `49.6 / 29.1 / 10.1` | `+5/-5`: **`33.67%`** | `+0.282 [-0.159, +0.724]` | `0.287` |
| `>=3Cr` | `A02_RS_INFLECT` | `20d` | `2,518 (1,163)` | `0.75 / 0.62` | `-0.60 / -12.94` | `-8.97 / +10.61` | `51.9 / 30.0 / 9.7` | `+5/-5`: **`35.94%`** | `+0.024 [-0.525, +0.536]` | `0.916` |
| `>=3Cr` | `A03_RS_ACCEL_TO` | `20d` | `2,623 (1,201)` | `1.34 / 1.26` | `-0.07 / -14.04` | `-9.41 / +11.88` | `53.2 / 33.3 / 12.9` | `+5/-5`: **`35.37%`** | `+0.508 [-0.074, +1.129]` | `0.174` |
| `>=3Cr` | `A00_STATIC_RS` | `60d` | `6,527 (1,348)` | `4.56 / 4.36` | `+0.96 / -21.81` | `-14.60 / +22.03` | `72.4 / 56.8 / 34.4` | `+10/-5`: `28.89%`, `+20/-10`: `26.68%` | `+1.620 [+0.823, +2.362]` | **`0.000`** |
| `>=3Cr` | `A01_RS_ACCEL` | `60d` | `4,093 (1,280)` | `3.40 / 3.21` | `-0.03 / -20.69` | `-13.65 / +19.79` | `69.3 / 52.6 / 29.7` | `+10/-5`: `26.29%`, `+20/-10`: `23.87%` | `+0.729 [-0.008, +1.469]` | `0.111` |
| `>=3Cr` | `A02_RS_INFLECT` | `60d` | `2,429 (1,143)` | `3.45 / 3.08` | `+0.17 / -20.34` | `-13.66 / +19.76` | `70.1 / 54.1 / 29.7` | `+10/-5`: `26.57%`, `+20/-10`: `23.31%` | `+0.612 [-0.330, +1.602]` | `0.287` |
| `>=3Cr` | `A03_RS_ACCEL_TO` | `60d` | `2,518 (1,182)` | `4.44 / 4.21` | `+0.60 / -22.19` | `-14.15 / +22.31` | `71.2 / 56.8 / 34.6` | `+10/-5`: `28.03%`, `+20/-10`: `27.15%` | `+1.145 [+0.132, +2.160]` | `0.069` |
| `>=3Cr` | `A00_STATIC_RS` | `252d` | `5,234 (1,224)` | `23.47 / 22.66` | `+7.56 / -35.25` | `-24.38` | `2x: 14.62%, 3x: 3.46%` | — | `+4.875 [+2.262, +7.626]` | **`0.000`** |
| `>=3Cr` | `A01_RS_ACCEL` | `252d` | `3,379 (1,176)` | `20.49 / 19.70` | `+7.64 / -34.58` | `-22.66` | `2x: 11.84%, 3x: 2.46%` | — | `+1.555 [-0.810, +3.894]` | `0.259` |
| `>=3Cr` | `A02_RS_INFLECT` | `252d` | `2,025 (1,047)` | `22.11 / 20.90` | `+8.07 / -32.22` | `-22.37` | `2x: 12.79%, 3x: 2.32%` | — | `+3.406 [+0.957, +6.025]` | **`0.024`** |
| `>=3Cr` | `A03_RS_ACCEL_TO` | `252d` | `2,080 (1,073)` | `23.55 / 22.71` | `+7.58 / -35.88` | `-23.64` | `2x: 14.66%, 3x: 2.98%` | — | `+3.485 [+0.161, +7.331]` | `0.110` |
| `>=3Cr` | `A00_STATIC_RS` | `504d` | `3,792 (1,059)` | `52.35 / 50.32` | `+20.49 / -42.28` | `-27.74` | `2x: 35.31, 3x: 13.61, 5x: 3.61` | — | `+8.623 [+1.946, +15.560]` | **`0.024`** |
| `>=3Cr` | `A01_RS_ACCEL` | `504d` | `2,485 (1,055)` | `46.96 / 44.63` | `+18.99 / -41.22` | `-26.18` | `2x: 31.43, 3x: 11.07, 5x: 2.41` | — | `+3.220 [-1.747, +8.599]` | `0.287` |
| `>=3Cr` | `A02_RS_INFLECT` | `504d` | `1,504 (918)` | `52.70 / 49.58` | `+22.54 / -41.95` | `-25.55` | `2x: 32.78, 3x: 12.63, 5x: 3.59` | — | `+5.579 [-0.995, +12.684]` | `0.174` |
| `>=3Cr` | `A03_RS_ACCEL_TO` | `504d` | `1,640 (950)` | `47.88 / 45.63` | `+17.73 / -43.64` | `-27.49` | `2x: 32.13, 3x: 12.13, 5x: 3.11` | — | `+8.177 [+1.724, +15.340]` | **`0.043`** |

**`>= ₹10 Cr` Production-Liquidity Tier Summary (`ALL`):**
- `A00_STATIC_RS` (`252d / 504d`): `+5.101%` (`q=0.0`) and `+10.554%` (`q=0.013`).
- `A01_RS_ACCEL`: **`+0.065%` (`20d`, `q=0.846`), `+0.268%` (`60d`, `q=0.770`), `+0.766%` (`252d`, `q=0.770`), `+1.768%` (`504d`, `q=0.770`)** — zero statistical signal at any horizon `5d..504d`!
- `A02_RS_INFLECT`: every horizon `5d..504d` has `q >= 0.526` (none significant).
- `A03_RS_ACCEL_TO`: every horizon `5d..504d` has `q >= 0.494` (`504d` mean `43.12%` < `A01` `43.63%`, `q = 0.526`).
- Median days to `+10%` close within `60d` (`med_days_to_10pct`, conditional on hitting `+10%`): `16–17d` (`A00`), `18–19d` (`A01`), `18–20d` (`A02`), `16–17d` (`A03`).

---

## 3. Fair Mechanism Controls: Is ΔRS More Than Recent Momentum?

Sources: [`matched_control_comparison.csv`](../../results/research/emerging_leadership_2026_12/phase3_4_2022_2026/matched_control_comparison.csv), [`equal_budget_3cr.csv`](../../results/research/emerging_leadership_2026_12/phase3_4_2022_2026/equal_budget_3cr.csv), [`equal_budget_10cr.csv`](../../results/research/emerging_leadership_2026_12/phase3_4_2022_2026/equal_budget_10cr.csv)

1. **Matched-Control Results (`>= 99.93%`–`100.0%` exact `month x quintile` coverage, max single-control reuse `2–4` across `A01..A03`):**
   - Against **`rs252_q_3cr`** (`>= 3 Cr`, `252d`): `A02_RS_INFLECT` shows `+5.997%` (`p=0.000`, `10 Cr` `+3.545%`, `p=0.046`), `A01` shows `+1.967%` (`p=0.236`, `10 Cr` `+0.289%`, `p=0.832`), `A03` shows `+3.024%` (`p=0.198`).
   - **HOWEVER, against Recent Momentum Controls (`ret21_q_3cr` & `ret63_q_3cr`), ALL `A01..A03` edge vanishes completely:**
     - `A01_RS_ACCEL` vs `ret21_q_3cr` (`20d/60d/126d/252d`): **`-0.13%, -0.14%, +0.08%, -2.63%`** (`>= 3 Cr`); **`-0.04%, -0.56%, -0.73%, -1.45%`** (`>= 10 Cr`).
     - `A01_RS_ACCEL` vs `ret63_q_3cr`: **`+0.18%, -0.09%, +0.36%, -0.87%`** (`>= 3 Cr`); **`-0.04%, -0.26%, -0.09%, -0.26%`** (`>= 10 Cr`).
     - `A02_RS_INFLECT` vs `ret63_q_3cr`: **`+0.01%, +0.18%, -0.54%, -0.76%`** (`>= 3 Cr`); **`-0.55%, -0.79%, -1.48%, -0.83%`** (`>= 10 Cr`).
     - `A03_RS_ACCEL_TO` vs `ret21_q_3cr` at `>= 10 Cr`: **`-0.42%, -1.19%, -1.77%, +0.95%`** (`p >= 0.176`); vs `ret63_q_3cr`: **`-0.17%, -0.04%, -1.52%, -1.30%`**!
     - By contrast, static **`A00_STATIC_RS`** STILL beats `ret21_q_3cr` (`>= 3 Cr`: `+1.09%` to `+4.25%`, all `p <= 0.004`) and `ret63_q_3cr` (`+0.80%` to `+3.50%`, all `p <= 0.020`).
2. **Equal-Budget Weekly Top-10 (`COMMON_MIN5_FRIDAYS`, `221` Fridays `>=3Cr` / `197` Fridays `>=10Cr`):**
   - Pure recent-return control **`CTRL_RECENT_RET21`** (identical `45 <= RS_252 < 85`, `close > sma200`, `ret_21 > 0`, ranked by `ret_21`) **beats `A01_RS_ACCEL`** at `>= 3 Cr` on ALL 4 horizons (`20d`: `1.53%` vs `0.83%`; `60d`: `5.78%` vs `4.60%`; `126d`: `12.45%` vs `10.92%`; `252d`: `30.07%` vs `28.41%`; `2x`: `18.74%` vs `16.97%`) and beats `A01` at `>= 10 Cr` on `20d, 126d, 252d` and `2x` (`17.53%` vs `15.14%`). `A00_STATIC_RS` beats all emerging-RS arms on `126d`, `252d`, and `2x` (`23.64%` / `24.86%`).

---

## 4. Long-Term Opportunity Capture, Recall & Missed Winners

Sources: [`multibagger_capture.csv`](../../results/research/emerging_leadership_2026_12/phase3_4_2022_2026/multibagger_capture.csv)

- On the mature `504d` cohort (`786` distinct `2x` issuers at `>= 3 Cr`, `512` at `>= 10 Cr`):
  - **`A01_RS_ACCEL` (`>= 3 Cr`)** enters materially less extended (`+21.0%` above `sma200` and `+64.6%` above 252d low vs `A00` `+32.5%` / `+120.6%`), capturing **`215` vs `59`** future `2x` stocks `< 50%` off their 252d low (`504d` recall `57.89%` vs `56.74%`).
  - **Tradeoff:** Signal precision is **worse** than `A00_STATIC_RS` (`2x`: `31.43%` vs `35.31%` at `3 Cr`; `29.71%` vs `33.74%` at `10 Cr`; `252d` recall `42.15%` vs `50.37%`), AND adding `TO_EXP >= 1.5` (`A03`) reduces `504d` recall to `48.85%` (`3 Cr`) / `46.09%` (`10 Cr`) — losing `71` / `51` future `2x` winners (`82` / `59` early captures).
  - Among the `331` missed `2x` issuers for `A01` (`504d, >= 3 Cr`), `73.1%` passed `sma200`, `57.4%` passed `RS[45, 85)`, and **only `35.6%`** ever spiked `ΔRS252_21 >= 15` on a winning bar.

---

## 5. Production Candidate-Ranking Overlay (`A04` & `A05`, `>= ₹10 Cr`, `59` Native Monthly Decision Dates)

Sources: [`production_rank_overlay.csv`](../../results/research/emerging_leadership_2026_12/phase3_4_2022_2026/production_rank_overlay.csv), [`production_rank_deltas.csv`](../../results/research/emerging_leadership_2026_12/phase3_4_2022_2026/production_rank_deltas.csv)

| Arm | Budget `K` | Avg Pool | Overlap (%) | `20d` Delta (CI, `p`) | `60d` Delta (CI, `p`) | `126d` Delta (CI, `p`) | `252d` Delta (CI, `p`) | `2x/252d` Prec (Nat → Ov) |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `A04_TM_RANK` | `5` | `233.4` | `5.7%` | `+1.81 [-0.98, +4.70]` (`0.23`) | `+0.52 [-3.74, +5.13]` (`0.81`) | `+3.20 [-3.57, +9.82]` (`0.34`) | `-1.06 [-16.59, +14.17]` (`0.90`) | `16.67% → 17.52%` |
| `A04_TM_RANK` | `10` | `233.4` | `14.2%` | `+1.21 [-0.56, +2.95]` (`0.18`) | `+0.47 [-2.20, +3.50]` (`0.75`) | `+4.70 [-0.25, +9.77]` (`0.072`) | `+6.51 [-3.59, +16.39]` (`0.21`) | `16.99% → 17.70%` |
| `A04_TM_RANK` | `15` | `233.4` | `22.1%` | `+0.05 [-1.30, +1.28]` (`0.95`) | `-1.83 [-3.90, +0.26]` (`0.096`) | `+1.61 [-2.56, +5.57]` (`0.43`) | `+1.77 [-6.58, +8.51]` (`0.65`) | `17.75% → 15.91%` |
| `A05_MINERVINI` | `5` | `114.8` | `21.0%` | `+0.29 [-2.57, +2.81]` (`0.91`) | `-3.92 [-8.17, +0.55]` (`0.078`) | `-5.63 [-11.63, +0.33]` (`0.064`) | **`-12.71 [-23.99, -2.95]` (`0.010`)** | `26.32% → 18.80%` |
| `A05_MINERVINI` | `10` | `114.8` | `35.7%` | `-0.12 [-2.00, +1.48]` (`0.91`) | `-2.55 [-5.33, +0.17]` (`0.066`) | `-2.98 [-8.02, +1.48]` (`0.20`) | `-6.11 [-14.89, +1.30]` (`0.114`) | `20.92% → 17.99%` |
| `A05_MINERVINI` | `15` | `114.8` | `46.2%` | `+0.17 [-0.92, +1.20]` (`0.77`) | `-1.09 [-3.03, +0.68]` (`0.20`) | `-0.93 [-4.39, +1.97]` (`0.51`) | `-3.26 [-9.76, +2.05]` (`0.24`) | `20.75% → 18.03%` |

---

## 6. Data Integrity & Statistical Disclosures

- **Exclusions & Censoring (`>= 3 Cr ALL` example):** `A01_RS_ACCEL` (`4,328` dedup63 signals): `exec_rejected_n = 9`, `ended_mid_n = 2..46` across `5d..504d` (terminal gaps reported under both `last_close` and `write_off`, `< 2.3 pp` gap at `504d`), `unver_fwd_excl_n = 0..10` (`0..3` at `10 Cr`), `censored_n = 17` (`5d`) rising to `1,843` (`504d`).
- **Date Concentration & Dependence:** `top1_date_pct` = `0.32%–0.67%` and `top5_date_pct` = `1.48%–3.05%` across `A01..A03` (`48–58` distinct months). Because overlapping `126d`/`252d`/`504d` horizons correlate observations across consecutive months/symbols, effective sample size over a 4.8-year window is bounded by ~`4–19` non-overlapping horizon blocks, reflected in wide conservative symbol/month cluster CIs.
- **Annual & Regime Stability:** At `>= 10 Cr` (`252d`), `A01` excess vs same-date eligible was `+7.08%` (`2022`), `-1.76%` (`2023`), `-2.52%` (`2024`), `+3.15%` (`2025`), and failed to outperform `^CRSLDX`-gated `A00_STATIC_RS` in either `REGIME_ON` or `REGIME_OFF`.

---

## 7. Formal Decisions (A–F)

| Question | Decision | Concise Evidence Basis |
|---|---|---|
| **A. Standalone RS Acceleration (`A01`, `A02`)** | **`NO GO`** | Zero BH-significant signal at `>= ₹10 Cr` (`q >= 0.474`); completely explained/beaten by same-date `ret_21` & `ret_63` momentum controls (`-0.04%` to `-2.63%`) and equal-budget `CTRL_RECENT_RET21`; weaker than `A00_STATIC_RS`. |
| **B. Incremental Value of Turnover Expansion (`A03 - A01`)** | **`NO GO`** | Slightly lifts `>= 3 Cr` point returns (`+0.5` to `+3.1 pp`), but fails at `>= 10 Cr` (`504d` `43.1% < 43.6%`, `q >= 0.494`), fails vs `ret_21`/`ret_63` controls (`-0.04%` to `-1.77%`), and cuts `504d` `2x` issuer recall by `9–10 pp`. |
| **C. `TrendMomentumPIT` Rank Overlay (`A04`)** | **`NO GO` (Does not clear gate)** | All 12 `Overlay - Native` CIs cross zero (`p = 0.072..0.954`); inconsistent across budgets (`252d`: `-1.06 pp` at `K=5`, `+6.51 pp` at `K=10`, `+1.77 pp` at `K=15`), and `2x` precision falls at `K=15` (`15.91% < 17.75%`). Insufficient basis for Phase 5 simulation. |
| **D. `Minervini` Rank Overlay (`A05`)** | **`REJECTED` (`NO GO`)** | Degrades `60d/126d/252d` returns across all three budgets (`top-5` `252d` `-12.71 pp`, `p = 0.010`), dropping `2x` precision from `26.32% → 18.80%`. |
| **E. Short-Term Swing Trading (`5..60d`)** | **`NO GO`** | Negative median returns at `5d, 10d, 20d`; conservative `+5%/-5%` (`20d`) is `33.7%–36.8%` and `+10%/-5%` (`60d`) is `26.3%–28.8%`; negative vs matched `ret_21`/`ret_63` controls. |
| **F. Long-Term Multibagger Discovery (`126..504d`)** | **`NO GO` as standalone rule** | Enters earlier (`+64.6%` vs `+120.6%` off 252d low) with more early captures (`215` vs `59`), **but** lower `2x/3x` precision (`11.84%` vs `14.62%` at `252d`), lower `252d` recall (`42.2%` vs `50.4%`), and no edge beyond ordinary recent return momentum. |

**Track Disposition:** Close Phase 3–4 cleanly (**do NOT advance to Phase 5 execution, portfolio simulation, or 20-year replay**). Production strategies remain unchanged.
