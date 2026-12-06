# Track 1 Phase 1 Findings — Correction Resilience & Causal Recovery (`2022–2026`)

- **Date:** `2026-12-05`
- **Study Runner:** [`run_phase1_study.py`](run_phase1_study.py) (`smoke=False`, elapsed `2062.59s`, panel `3,448` symbols, `1,606` liquid symbols `2022-01-01`–`2026-10-30`)
- **Provenance Hashes ([`manifest.json`](../../results/research/correction_resilience_2026_12/phase1_2022_2026/manifest.json)):**
  - `clean_panel_execution_v2.parquet`: `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`
  - [`features.py`](features.py) (frozen untouched): `e227a7ba4cabe66ffdeb215a8b033850893859c7e3ea6362c5554a5d1921b58e`
  - [`PROTOCOL.md`](PROTOCOL.md) (incl. pre-outcome §7 & §8): `a96842657489ff2f35dac26b71cac1b724f23a97c511c6e0a38c7bf028c3bab2`
- **Verdict under [`PROTOCOL.md` §8](PROTOCOL.md#L109-L117):** **CLOSED `NO GO`** for all three arms (`R01_CORR_RESIL_ALL`, `R02_CORR_RESIL_DOWN`, `R03_CAUSAL_RECOV_TURN`) across both **short-term swing (`5d–60d`)** and **long-horizon / multibagger (`126d–504d`)** objectives, and for **production overlays (`A_TM_RESIL`, `A_MIN_RESIL`)**. No `fixed_r_execution.py` or `BacktestEngine` portfolio backtest is justified.

---

## 1. Executive Decision Summary (`PROTOCOL.md` §8 Taxonomy)

Applying the frozen 5-way taxonomy resolved prior to outcome inspection:

| Arm / Variant | Causal Macro Inference (`N=6` Episodes) | Balanced Subpopulation (`DATE_CALIPER_Z035` / `Z050`) | Equal-Budget Weekly (`CTRL_STATIC_RS252` / `RET21`) | Production Ranking Overlays (`A_TM_RESIL`, `A_MIN_RESIL`) | Final Decision (`PROTOCOL.md` §8) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`R01_CORR_RESIL_ALL`** (`1,634` / `1,212` sigs) | `INCONCLUSIVE` (`DESCRIPTIVE_ONLY`; max `6–7` episode clusters `< 15`) | **Negative** across all 4 horizons under `Z035` (`-0.80%` to `-8.22%`) and under balanced `10Cr Z050` (`-1.83%` to `-5.21%`) | **Outperformed** by `CTRL_STATIC_RS252` at `20d`, `60d`, `touch_2x`, & `10Cr 252d`; `252d` standalone excess drops to `+0.21%..+0.64%` ex-top3 & **flips `-0.60% / -1.01%`** ex-`ep_id=6` | Degrades `TrendMomentumPIT` & `Minervini` at `126d/252d` across `K=5,10,15`; **stat. sig. harm** at `TM K=15 60d` (`-1.73 pp`, `p=0.028`) | **CLOSED `NO GO`** |
| **`R02_CORR_RESIL_DOWN`** (`2,898` / `2,019` sigs) | `INCONCLUSIVE` (`DESCRIPTIVE_ONLY`) | **Negative** across all 4 horizons (`Z035 3Cr: -1.10%` to `-8.67%`; `Z050` negative everywhere) | **Heavily outperformed** by `CTRL_STATIC_RS252` (`16.46%` vs `34.53%` at `10Cr 252d`; `touch_2x` only `3.56%–4.62%`) | Shared `resil_all` overlay failed | **CLOSED `NO GO`** |
| **`R03_CAUSAL_RECOV_TURN`** (`7,629` / `5,058` sigs) | `INCONCLUSIVE` (`DESCRIPTIVE_ONLY`) | **Negative** in `Z035` (`-0.04%` to `-1.76%` except `3Cr 126d +1.08%`) & negative at `60d/126d` in `MONTH_*` (`-0.67%..-2.30%`) | `20d/60d` **beaten** by `CTRL_STATIC_RS252`; `5d–60d` negative median excess & `first_in_episode` (`-0.14% / -0.34%` at `60d`) | Not promoted; shared overlay failed | **CLOSED `NO GO`** |

> [!IMPORTANT]
> Why both causal evidence and negative performance close Track 1:
> Lack of `inference_valid=True` across `N=6` macro episodes renders statistical macro significance `INCONCLUSIVE`, NOT automatically `NO GO`. The **`NO GO` closure** is triggered explicitly under §8 clause 4 because **point estimates fail across balanced matched subpopulations, equal-budget RS controls, episode/top-3 outlier checks, AND production candidate-ranking overlays**.

---

## 2. Standalone Performance (`standalone_summary.csv`)

Outcome status hygiene across all `12,161` (`>= ₹3 Cr`) / `8,289` (`>= ₹10 Cr`) signals ([`horizon_status_diagnostics.csv`](../../results/research/correction_resilience_2026_12/phase1_2022_2026/horizon_status_diagnostics.csv)):
- `INVALID_OHLC = 0` across all rows.
- `NON_EQ_HOLD` quarantined `26` (`0.21%`) at `5d` up to `368` (`3.03%`) at `252d` (`3Cr`) cleanly under `non_eq_policy="quarantine"`.
- `RIGHT_CENSORED_RECENT_MISSING` flagged `4` (`5d`) and `10` (`126d`) (`3Cr`) without turning trailing missing bars into `-100%` write-offs.
- Even under issuer-block BH adjustment (`bh_q_iss_blk`, ignoring macro episode clustering), **zero** cells at `5d..40d` achieved `BH q < 0.10` (`min q = 0.252` at `3Cr`, `0.6804` at `10Cr`).

### 2.1 Swing Horizons (`5d–60d`) & First-Passage Barriers
| Tier | Arm | `5d Exc LC` | `20d Exc LC` (`ex-Top3`) | `60d Exc LC` (`ex-Top3`) | `Win% 60d` (`Med 60d`) | `P(+5% before -5%)` (`20d`) | `P(+10% before -5%)` (`60d`) | `P(+20% before -10%)` (`60d`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `3Cr` | `R01_CORR_RESIL_ALL` | `-0.31%` | `+0.06%` (`-0.08%`) | `+0.69%` (`+0.40%`) | `50.3%` (`+0.22%`) | `40.45%` | `31.06%` | `26.00%` |
| `3Cr` | `R02_CORR_RESIL_DOWN` | `-0.22%` | `-0.29%` (`-0.36%`) | `+0.49%` (`+0.32%`) | `51.1%` (`+0.53%`) | `35.99%` | `28.74%` | `22.41%` |
| `3Cr` | `R03_CAUSAL_RECOV_TURN` | `-0.15%` | `-0.08%` (`-0.12%`) | `+0.09%` (`+0.02%`) | `48.2%` (`-0.74%`) | `42.60%` | `32.41%` | `24.15%` |
| `10Cr` | `R01_CORR_RESIL_ALL` | `-0.23%` | `+0.01%` (`-0.18%`) | `+0.37%` (`-0.02%`) | `50.5%` (`+0.45%`) | `40.18%` | `30.96%` | `25.21%` |
| `10Cr` | `R02_CORR_RESIL_DOWN` | `-0.10%` | `-0.28%` (`-0.37%`) | `-0.04%` (`-0.27%`) | `50.4%` (`+0.17%`) | `36.33%` | `28.61%` | `20.17%` |
| `10Cr` | `R03_CAUSAL_RECOV_TURN` | `-0.16%` | `-0.13%` (`-0.18%`) | `-0.01%` (`-0.10%`) | `48.6%` (`-0.56%`) | `42.36%` | `31.81%` | `22.03%` |

Every symmetric `(+5% / -5%)` barrier hit rate sits well below `50%` (`36.0%–42.6%`), and every `2:1` asymmetric barrier sits below `33.3%` before transaction costs.

### 2.2 Long Horizons (`126d, 252d, 504d`)
| Tier | Arm | `126d Exc LC / WO` (`ex-Top3`) | `252d Exc LC / WO` (`ex-Top3`) | `Top-3 Share 252d` | `504d Exc LC / WO` (`ex-Top3`) | `Touch 2x (252d / 504d)` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `3Cr` | `R01_CORR_RESIL_ALL` | `+1.55% / +1.01%` (`+1.02%`) | `+2.54% / +1.93%` (`+0.64%`) | `74.9%` | `+1.30% / +1.89%` (`-2.93%`) | `10.42% / 45.53%` |
| `3Cr` | `R02_CORR_RESIL_DOWN` | `+0.27% / -0.08%` (`-0.03%`) | `-0.16% / -0.53%` (`-1.08%`) | — | `-1.86% / -1.54%` (`-4.52%`) | `7.68% / 40.50%` |
| `3Cr` | `R03_CAUSAL_RECOV_TURN` | `+0.26% / +0.24%` (`+0.13%`) | `+1.08% / +1.08%` (`+0.68%`) | `36.8%` | `+1.63% / +1.58%` (`+0.17%`) | `8.49% / 42.29%` |
| `10Cr` | `R01_CORR_RESIL_ALL` | `+0.89% / +0.43%` (`+0.16%`) | `+2.79% / +2.19%` (`+0.21%`) | `92.6%` | `+0.35% / +0.81%` (`-3.48%`) | `8.96% / 42.39%` |
| `10Cr` | `R02_CORR_RESIL_DOWN` | `-0.60% / -0.93%` (`-1.04%`) | `-0.59% / -1.06%` (`-1.94%`) | — | `-5.97% / -5.72%` (`-7.51%`) | `6.03% / 37.94%` |
| `10Cr` | `R03_CAUSAL_RECOV_TURN` | `+0.37% / +0.41%` (`+0.20%`) | `+0.96% / +0.87%` (`+0.48%`) | `49.8%` | `+2.84% / +2.67%` (`+0.83%`) | `6.92% / 40.78%` |

Even the modest raw positive excess on `R01 252d` (`+2.54% / +2.79%`) is **75%–93% explained by the top-3 outlier observations**, and `504d ex-top3` turns `-2.93% / -3.48%`.

---

## 3. Matched-Control Inference, Confounding & Subpopulation Selection (`matched_comparisons.csv`, `matched_covariate_balance.csv`)

### 3.1 Why Unbalanced Frozen `MONTH_*` & `DATE_BETA3_VOL3_RS3` Fail Covariate Balance
All coarse-tercile comparators (`DATE_BETA3_VOL3_RS3`, `MONTH_BETA3_VOL3`, `MONTH_BETA3_VOL3_RS3`) report `INCONCLUSIVE_IMBALANCE` with `max|SMD| = 0.57–1.17` on **`ret_21` (`+6.5 to +12.0 pp`) and `ret_63` (`+12.0 to +21.0 pp`)** (even though `beta_252`, `vol_63`, `log_adt50m`, and `hist_n` balance cleanly). During market corrections, selecting high relative resilience mechanically selects stocks with strong contemporaneous `ret_21`/`ret_63`; coarse `ret_252` terciles do not equalize recent `21d/63d` momentum.

### 3.2 Strict Balance Subpopulation (`DATE_CALIPER_Z035` & `DATE_CALIPER_Z050`)
When recent momentum (`ret_21`, `ret_63`), 1y momentum (`ret_252`), `beta_252`, `vol_63`, and `log_adt50m` are actually balanced (`max|SMD| < 0.10`):

| Tier | Arm | Comparator | Matched `n` (`Cov%`) | `ESS` | `Max\|SMD\|` (`60d Mat`) | `20d Spread (Mat/WO)` | `60d Spread (Mat/WO)` | `126d Spread (Mat/WO)` | `252d Spread (Mat/WO)` | Matched vs Unmatched `20d` Tr Mean |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `3Cr` | `R01` | `DATE_CALIPER_Z035` | `125` (`7.65%`) | `141.9` | `0.074` (`0.077`) | `-0.98% / -0.98%` | `-2.10% / -2.10%` | `-5.80% / -5.80%` | `-3.93% / -4.19%` | `+0.16%` vs `+2.55%` |
| `3Cr` | `R01` | `DATE_CALIPER_Z050` | `498` (`30.48%`) | `678.8` | `0.098` (`0.100`) | `-1.16% / -1.12%` | `-0.58% / -0.53%` | `-0.86% / -0.85%` | `+3.01% / +2.46%` | `+0.28%` vs `+3.30%` |
| `10Cr` | `R01` | `DATE_CALIPER_Z035` | `85` (`7.01%`) | `94.3` | `0.081` (`0.076`) | `-0.80% / -0.80%` | `-1.05% / -1.05%` | `-5.94% / -5.94%` | `-8.22% / -6.54%` | `-0.83%` vs `+2.55%` |
| `10Cr` | `R01` | `DATE_CALIPER_Z050` | `306` (`25.25%`) | `406.1` | `0.097` (`0.099`) | `-2.27% / -2.48%` | `-1.83% / -1.25%` | `-3.78% / -3.47%` | `-5.21% / -4.95%` | `-0.78%` vs `+3.41%` |
| `3Cr` | `R02` | `DATE_CALIPER_Z035` | `340` (`11.73%`) | `395.3` | `0.091` (`0.094`) | `-1.10% / -1.10%` | `-1.72% / -1.72%` | `-3.38% / -3.38%` | `-8.54% / -8.67%` | `-0.41%` vs `+1.12%` |
| `3Cr` | `R02` | `DATE_CALIPER_Z050` (`IMB`) | `1,163` (`40.13%`) | `1,601.3` | `0.130` (`0.131`) | `-0.66% / -0.65%` | `-1.01% / -1.06%` | `-2.24% / -2.40%` | `-1.99% / -2.04%` | `+0.13%` vs `+1.50%` |
| `10Cr` | `R02` | `DATE_CALIPER_Z035` (`IMB`) | `185` (`9.16%`) | `199.6` | `0.101` (`0.101`) | `+0.21% / +0.21%` | `-0.48% / -0.48%` | `-2.51% / -2.51%` | `-2.86% / -3.73%` | `-0.48%` vs `+1.09%` |
| `10Cr` | `R02` | `DATE_CALIPER_Z050` (`IMB`) | `690` (`34.18%`) | `919.2` | `0.130` (`0.128`) | `-0.23% / -0.19%` | `-1.86% / -1.77%` | `-3.44% / -3.45%` | `-3.03% / -3.14%` | `+0.17%` vs `+1.36%` |
| `3Cr` | `R03` | `DATE_CALIPER_Z035` | `289` (`3.79%`) | `300.8` | `0.082` (`0.079`) | `-0.59% / -0.59%` | `-0.65% / -0.65%` | `+1.08% / +1.08%` | `-1.62% / -1.67%` | `+0.58%` vs `+1.57%` |
| `10Cr` | `R03` | `DATE_CALIPER_Z035` | `140` (`2.77%`) | `143.8` | `0.089` (`0.086`) | `-1.76% / -1.76%` | `-0.04% / -0.04%` | `-0.69% / -0.69%` | `-0.62% / -0.72%` | `-0.45%` vs `+1.42%` |

**Diagnosis:** Once comparable controls share the same `ret_21`/`ret_63`/`ret_252`/`beta_252`/`vol_63`, **correction resilience adds negative incremental alpha** across almost every balanced slice. The small positive unadjusted `MONTH_*` spreads for `R01` reflect short/medium momentum (`ret_21/ret_63`) rather than correction resilience per se, and even without caliper balancing, `R03` vs `MONTH_BETA3_VOL3_RS3` loses `-2.20%` (`3Cr`) / `-2.30%` (`10Cr`) at `60d`.

---

## 4. Equal-Budget Weekly Top-`K=10` Portfolios (`equal_budget_weekly.csv`)

Evaluated across `56` aligned Fridays (`COMMON_MIN3_FRIDAYS`, `>=3` active picks across all selectors; full `ALL_CORR_FRIDAYS` is consistent):

| Tier (`COMMON_MIN3_FRIDAYS`) | Selector | Dates | `20d LC / WO` | `60d LC / WO` | `252d LC / WO` | `Touch 2x (252d)` | `Mean MAE 60d` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `3Cr` | **`CTRL_STATIC_RS252`** (`>SMA200`) | `56` | **`+1.74% / +1.74%`** | **`+4.80% / +4.42%`** | `+28.19% / +27.69%` | `17.43%` | `-18.08%` |
| `3Cr` | `CTRL_RECENT_RET21` | `56` | `+1.37% / +1.37%` | `+2.30% / +2.30%` | `+27.21% / +26.29%` | `14.64%` | `-17.48%` |
| `3Cr` | `CTRL_LOW_BETA` | `56` | `+0.30% / +0.30%` | `+1.56% / +1.34%` | `+12.16% / +11.62%` | `1.36%` | `-10.47%` |
| `3Cr` | `R01_RESIL_ALL` | `56` | `+1.16% / +1.16%` | `+3.85% / +3.85%` | `+31.55% / +29.96%` | `12.88%` | `-13.20%` |
| `3Cr` | `R02_RESIL_DN` | `56` | `+1.41% / +1.41%` | `+3.12% / +2.92%` | `+18.41% / +17.35%` | `6.09%` | `-10.65%` |
| `3Cr` | `R03_RECOV_TURN` | `56` | `-0.07% / -0.07%` | `+0.71% / +0.52%` | `+33.13% / +30.67%` | `18.26%` | `-19.61%` |
| `10Cr` | **`CTRL_STATIC_RS252`** (`>SMA200`) | `56` | **`+2.10% / +1.91%`** | **`+7.08% / +6.31%`** | **`+34.53% / +33.28%`** | **`19.59%`** | `-16.85%` |
| `10Cr` | `CTRL_RECENT_RET21` | `56` | `+1.80% / +1.80%` | `+2.25% / +2.25%` | `+27.41% / +27.15%` | `17.10%` | `-16.72%` |
| `10Cr` | `R01_RESIL_ALL` | `56` | `+0.76% / +0.76%` | `+3.92% / +3.92%` | `+32.72% / +31.09%` | `13.67%` | `-13.14%` |
| `10Cr` | `R02_RESIL_DN` | `56` | `+1.17% / +1.17%` | `+2.05% / +1.85%` | `+16.46% / +15.16%` | `3.15%` | `-10.48%` |
| `10Cr` | `R03_RECOV_TURN` | `56` | `+0.64% / +0.64%` | `+3.15% / +2.97%` | `+37.77% / +34.79%` | `20.22%` | `-18.05%` |

Simple `CTRL_STATIC_RS252` (`close > SMA200`) beats `R01` & `R02` across every `10Cr` metric (and `3Cr` `20d/60d/touch_2x`), and strongly beats `R03` at `20d/60d` with tighter `60d` MAE.

---

## 5. Episode Dependence, Leave-One-Episode-Out & Fixed-Peak Sensitivity (`episode_sensitivity_summary.csv`, `episode_breakdown.csv`)

Across the `6` mature episodes (`ep_id = 2..7`; `ep_id = 8` is 100% censored at `60d`/`252d`; `ep_id = 7` is `99.5%` censored at `252d`):

| Tier | Arm | Horizon | `Sig-Weighted` | `Equal-Ep` | `First-in-Ep` | `LOEO Range` | `Excl Longest (ep_id=6)` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `3Cr` | `R01` | `60d` | `+0.69%` | `+0.43%` | `+0.44%` | `[+0.25%, +1.13%]` | `+1.13%` (`n=972`) |
| `10Cr` | `R01` | `60d` | `+0.37%` | **`-0.28%`** | **`-0.22%`** | `[-0.06%, +1.06%]` | `+1.06%` (`n=700`) |
| `3Cr` | `R01` | `252d` | `+2.54%` | `+0.61%` | `+1.06%` | `[-0.60%, +4.09%]` | **`-0.60%`** (`n=596`) |
| `10Cr` | `R01` | `252d` | `+2.79%` | `+0.38%` | `+0.21%` | `[-1.01%, +4.02%]` | **`-1.01%`** (`n=413`) |
| `3Cr` | `R02` | `60d / 252d` | `+0.49% / -0.16%` | **`-0.76% / -2.45%`** | **`-0.19% / -1.56%`** | `[-3.24%, +1.99%]` (`252d`) | `+0.27% / -3.24%` |
| `10Cr` | `R02` | `60d / 252d` | `-0.04% / -0.59%` | **`-1.54% / -3.61%`** | **`-0.57% / -1.79%`** | `[-4.69%, +1.23%]` (`252d`) | `-0.06% / -4.69%` |
| `3Cr` | `R03` | `60d / 252d` | `+0.09% / +1.08%` | `+0.30% / +1.08%` | **`-0.14%`** / `+0.01%` | `[-0.20%, +0.85%]` (`60d`) | `+0.85% / +1.32%` |
| `10Cr` | `R03` | `60d / 252d` | `-0.01% / +0.96%` | `+0.28% / +1.96%` | **`-0.34% / -0.10%`** | `[-0.44%, +0.92%]` (`60d`) | `+0.92% / +1.29%` |

- **Fixed-peak note:** [`run_phase1_study.py`](run_phase1_study.py#L397) intersects `bfix["corr_active_fixed"]` with signals already extracted under `moving_peak`, so fixed-peak sensitivity is **limited to existing extracted signals** (`fixed_peak_n == mature_n`; post-`2025-10-10` `ep_id=6` extension was not re-extracted).
- **Multibagger capture (`multibagger_capture.csv`):** At `252d`, `R01` captures only `11.49%` (`3Cr`) / `11.70%` (`10Cr`) of `2x` episodes (`sig_prec_2x_pct = 10.42% / 8.96%`, well below `CTRL_STATIC_RS252`'s `18.05% / 18.90%`). *Limitation:* `early_captured_episodes = 0` in CSV is **NOT MEASURED** (not zero early captures) because Track 1 signals did not populate the `ext_low252_pct` column checked by [`evaluate_episode_capture_v2`](../eval_v2/multibagger.py#L113-L118).

---

## 6. Production Candidate-Ranking Overlays (`overlay_summary.csv`, `overlay_deltas.csv`)

Evaluated across `59` monthly rebalance dates (`TrendMomentumPIT` avg pool `233.4`, `Minervini` avg pool `114.8`, full universe parity preserved, overlap `50.0%–63.4%`):

| Overlay Arm | Budget `K` | `Native -> Overlay 60d WO` | `Delta 60d WO` (`95% CI`, `p`) | `Native -> Overlay 126d WO` | `Native -> Overlay 252d WO` | `Delta 252d WO` (`Desc.`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`A_TM_RESIL`** | `K=5` | `+3.91% -> +3.64%` | `-0.35%` (`[-3.22, +2.44]`, `p=0.80`) | `+10.97% -> +8.89%` (`-2.17%`) | `+36.40% -> +25.77%` | **`-10.61 pp`** |
| **`A_TM_RESIL`** | `K=10` | `+2.79% -> +2.57%` | `-0.04%` (`[-1.75, +1.89]`, `p=0.99`) | `+8.47% -> +6.57%` (`-1.61%`) | `+27.61% -> +24.30%` | **`-2.58 pp`** |
| **`A_TM_RESIL`** | `K=15` | `+3.78% -> +1.91%` | **`-1.73%`** (`[-3.37, -0.19]`, **`p=0.028`**) | `+9.18% -> +7.02%` (`-1.80%`) | `+27.20% -> +23.41%` | **`-3.11 pp`** |
| **`A_MIN_RESIL`** | `K=5` | `+4.09% -> +4.14%` | `+0.58%` (`[-3.25, +5.00]`, `p=0.80`) | `+17.04% -> +9.56%` (`-8.67%`) | `+48.33% -> +36.37%` | **`-12.16 pp`** |
| **`A_MIN_RESIL`** | `K=10` | `+2.80% -> +1.74%` | `-0.99%` (`[-2.75, +0.91]`, `p=0.27`) | `+9.41% -> +6.65%` (`-3.78%`) | `+33.52% -> +29.85%` | **`-5.35 pp`** |
| **`A_MIN_RESIL`** | `K=15` | `+2.04% -> +1.34%` | `-0.82%` (`[-1.96, +0.22]`, `p=0.13`) | `+8.04% -> +7.42%` (`-1.46%`) | `+29.39% -> +27.73%` | **`-2.99 pp`** |

Adding `resil_latest_126` 50/50 rank weighting degrades BOTH `TrendMomentumPIT` and `Minervini` at every single medium/long horizon (`126d`, `252d`) across all three portfolio budgets (`K=5, 10, 15`), and inflicts statistically valid `60d` degradation at `A_TM_RESIL K=15` (`p=0.028`).

---

## 7. Next Recommendation

1. **Close Track 1 cleanly as `NO GO`** — do **not** run `fixed_r_execution.py` or production portfolio backtests on `R01–R03` or `A_TM_RESIL` / `A_MIN_RESIL`. Keep `TrendMomentumPIT` (`B0_PROD_TM`) untouched as production baseline.
2. **Proceed sequentially to Track 2 (`HV1_250d` Participation Character Change: `V01–V04`)** strictly on `research/eval_v2/` (`horizons.py` with `non_eq_policy="quarantine"`, `matching.py` with same-date `ret_21`/`ret_63`/`RS_252`/`turnover` balance checks), leaving `HVE`/`HVIPO` blocked until verified NSE listing dates are acquired.

---

## 8. Matching Compression Equivalence Verification & Artifact Reuse ([`matching_equivalence_audit.json`](../../results/research/correction_resilience_2026_12/matching_equivalence_audit.json))

Because full-stratum month matching triggered a `4.30 GiB` allocation error before vectorization (`task-8371`), [`matching.py`](../eval_v2/matching.py) aggregates weights per unique control row and compresses redundant `(treated_row, control_symbol)` cluster contributions above `pair_materialize_limit`. Equivalence against the naive uncompressed expanded reference was verified across `16` runs (`1` valid-CI synthetic run with `18` episodes/horizon-blocks, repeated controls, NaNs, and `-1.0` write-offs, plus all `15` `3Cr` arm × comparator runs on the `120`-symbol `smoke_phase1` real dataset; [`matching_equivalence_diffs.csv`](../../results/research/correction_resilience_2026_12/matching_equivalence_diffs.csv)):

| Dimension Checked | Observed Max Abs Diff (Compressed vs Materialized Naive Ref) | Notes |
| :--- | :---: | :--- |
| Matched / unmatched counts & exact `matched_signal_ids` | `0` (`100%` exact) | Identical eligible sets & `TR_UNMATCHED` handling |
| Control reuse (`max_control_reuse`), `ESS`, max weight share | `0.0` (`max_ctrl_weight_sum_diff = 1.14e-13`) | Normalized weights preserve `unique_controls` 1-for-1 |
| Return spreads (`ret_mature`, `ret_last_close`, `ret_write_off`), `matched_tr_mean` | `0.0` rounded (`1.25e-14` raw unrounded) | Write-off & mature outcomes match identically |
| Covariate means, `SMD`, & `mature_balance_60d_max_abs_smd` | `max_mean = 3.41e-13`, `max_smd = 1.22e-14`, `mat60 = 8.44e-15` | Zero balance drift |
| Bootstrap axis weights/sums (`issuer`, `horizon_block`, `control_symbol`, `episode`) | `max_axis_w = 3.69e-11`, `max_axis_ws = 1.68e-11`, `max_ci = 0.0`, `max_p = 0.0` | Valid CIs, p-values, and statuses (`0` mismatches) preserved |
| Covariate medians (`max_med_diff`) | `0.008277` (3 even-`N` real-smoke rows only: `N=368, 396, 688`) | Float `sum(1/n_c)` vs `1.0` `1e-16` tie at exact `50%` lower-median cutoff (`side="left"`); non-material, zero impact on SMD/outcomes |
| Descriptive `overlap_pct` | `37.50 pp` (synthetic), `0.00–21.00 pp` (real smoke) | **Intentional difference:** unweighted quantile histogram bin edges reflect unique controls (`c_used_df`) rather than pair multiplicity (`c_pair_df`); unused in inference/gating |

- **Lightweight Artifact Reuse:** [`run_phase1_study.py`](run_phase1_study.py#L473-L520) now persists `_prepared/{feat.parquet, out_win.parquet, manifest.json}` keyed by `(panel_sha256, features_sha256, horizons_sha256, protocol_sha256, horizons, non_eq_policy, smoke)` and supports `--reuse-prepared` (verified end-to-end on `--smoke`: `179.83s` fresh -> `122.77s` reuse; no standalone caching framework added). Given zero outcome/inference/balance discrepancy, no repeat of the `2062.59s` full Phase 1 run is required.
