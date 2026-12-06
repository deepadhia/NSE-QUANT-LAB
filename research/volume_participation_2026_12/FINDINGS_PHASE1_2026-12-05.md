# Track 2 Phase 1 Findings — Exceptional Volume & Turnover Participation (`HV1 / HT1`, `2022–2026`)

- **Date:** `2026-12-05`
- **Study Status:** **CLOSED `NO GO`** for standalone `HV1`/`HT1` (`V01–V04`) and production ranking overlays (`A_TM_HV1`, `A_MIN_HV1`) across all four objectives under [PROTOCOL.md](PROTOCOL.md) §4. (`HVE` / `HVIPO` true IPO-inception volume remains **DEFERRED / DATA-BLOCKED** pending verified NSE listing dates.)
- **Protocol & Provenance:**
  - Frozen protocol (`protocol_sha256: a115dd77884bcbe073141f071ebf8bc339a9ca08847733d4cde690830a3101e8`): [PROTOCOL.md](PROTOCOL.md)
  - Causal features (`features_sha256: 4a118d4024ed0061c470b2153c81e6ab4b69fea6db241bf451bc3217eba14253`): [features.py](features.py)
  - Runner (`runner_sha256: 3def8a7c87d11326cc9a3a64650d3fa01384d8c8ccc04760b04aee822900b9a5`, elapsed `1346.93s`): [run_phase1_study.py](run_phase1_study.py)
  - Evaluation engine (`eval_v2`): `eligibility_sha256: bd9cf328...`, `horizons_sha256: 4ef91492...`, `matching_sha256: a94b5f5e...`, `non_eq_policy: "quarantine"`, horizons `(5, 10, 20, 40, 60, 126, 252, 504)`
  - Authoritative panel: `clean_panel_execution_v2.parquet` (`panel_sha256: d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`, `3,448` total symbols, `1,607` liquid symbols in Phase 1 window `2022-01` – `2026-10`)
  - Artifacts: [manifest.json](../../results/research/volume_participation_2026_12/phase1_2022_2026/manifest.json), [`_prepared/`](../../results/research/volume_participation_2026_12/phase1_2022_2026/_prepared/) hash-cached feature/outcome parquets, and CSV summaries under `results/research/volume_participation_2026_12/phase1_2022_2026/`.
- **Terminology Guard:** Throughout this report, `HV1`/`HT1` denote **exceptional participation** (observed share volume or rupee turnover surges relative to trailing `250` sessions), never proof of "institutional accumulation."

---

## 1. Executive Summary — Four Independent Verdicts

| Research Objective | Primary Evidence Observed (`3Cr` & `10Cr`, Net `0.40%` RT Cost) | Frozen Gate Decision (`PROTOCOL.md` §4) |
| :--- | :--- | :--- |
| **1. Short-Term Swing (`5d–60d`)** | `V01–V04` have negative `60d` mean excess (`-0.84%` to `-0.19%` `3Cr`; `-0.89%` to `-0.26%` `10Cr`) vs `BRK_250` (`+1.05%` `q=0.044` / `+0.91%`), sub-threshold `up10_dn5_60d` barriers (`28.2%–30.6% < 35%`), **0/480** matched-control rows achieving `BH q < 0.10` (of `480` rows, `270` are balanced, `210` fail balance, and `288` have valid short-horizon inference; `60d Z050`: `p=0.69..0.99`, `q >= 0.94`), `2024`/`2026` & `BEAR_OR_CORR` underperformance, and inferior capped-budget (`K <= 10`) weekly drift vs `BRK_250` & `CTRL_STATIC_RS252`. | **CLOSED `NO GO`** |
| **2. Multibagger Discovery (`252d–504d`)** | Long-horizon cluster counts (`4–6` horizon blocks `< 15`) keep `252d–504d` stats **strictly exploratory/descriptive**, but point estimates fail all gates: `V01–V04` `252d` excess (`+0.65%..+3.08%`) is `43.9%–234.3%` Top-3 concentrated (`504d ex-Top3` negative everywhere: `-0.53%..-2.35%` `3Cr`, `-0.56%..-3.57%` `10Cr`), loses decisively to `BRK_250` (`252d ex-Top3 +3.40%/+3.44%`, `504d ex-Top3 +4.94%/+5.39%`) and capped-budget (`K <= 10`, repeated-issuer overlapping) `CTRL_STATIC_RS252` (`38.16%/42.36%` `252d`, `24.9%/25.4%` `touch_2x` vs `V01–V04` `11.3%–12.8%`), and yields only `5.28%–10.43%` early `252d` capture. (`HVIPO` remains **DATA-BLOCKED / DEFERRED**.) | **CLOSED `NO GO`** (`V01–V04` & `2006–2026` panel max; `HVIPO` untested/blocked) |
| **3. Complementary (`TrendMomentumPIT`-Missed Winners)** | At `>= ₹10 Cr`, `TrendMomentumPIT`'s eligible pool misses only **`4`** `252d 2x` episodes (`V01` catches `1/4`, `V02..V04` `0/4`). For `Top-15` rank-missed `2x` episodes (`673` `3Cr` / `376` `10Cr` at `252d`), `V01–V04` recall only `19.4%–32.4%` with `10.2%–12.3%` precision — worse recall and similar precision to `BRK_250` (`39.1%/37.2%`, `12.4%/11.9%`) and `V00_RVOL2` (`69.1%/63.6%`, `9.8%/9.0%`). | **CLOSED `NO GO`** |
| **4. Production Ranking Overlays (`A_TM_HV1`, `A_MIN_HV1`)** | Blending `HV1` participation 50/50 into `TrendMomentumPIT` and `Minervini` degrades `60d` and `252d` returns across budget tiers and causes **statistically significant `60d` harm**: `A_TM_HV1 K=15 60d delta_wo = -3.149 pp` (`[-5.284, -1.383]`, `p=0.002`), `K=5 = -5.279 pp` (`p=0.036`); `A_MIN_HV1 K=5 60d = -4.153 pp` (`p=0.038`), `252d = -12.846 pp`. | **CLOSED `NO GO`** — Keep production unchanged |

Per [PROTOCOL.md](PROTOCOL.md), because predictive-value and overlay gates closed negative/`NO GO`, downstream `fixed_r_execution.py` stop-target trading replays and `BacktestEngine` portfolio simulations were **not run**.

---

## 2. Data Provenance, Quarantine & Horizon Status Accounting

Phase 1 ran under `research/eval_v2/horizons.py` with strict `low <= open, close <= high` bounds checking, `ended_grace_days=25`, `max_hold_gap_sessions=10`, and `non_eq_policy="quarantine"`. Exact status counts from [`horizon_status_diagnostics.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/horizon_status_diagnostics.csv):

| Horizon | Tier | Total Signals (Dedup40) | `MATURE` | `RIGHT_CENSORED` | `RIGHT_CENSORED_RECENT_MISSING` | `NON_EQ_HOLD` | `ENDED_UNEXPLAINED_DISAPPEARANCE` | `UNVERIFIED_CA` | `ENTRY_MISSING / SUSP / GAP` |
| :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `5d` | `3Cr` | 39,302 | 38,828 (`98.79%`) | 155 (`0.39%`) | 27 (`0.07%`) | 211 (`0.54%`) | 7 (`0.02%`) | 2 (`0.01%`) | 72 (`0.18%`) |
| `20d` | `3Cr` | 39,302 | 37,955 (`96.57%`) | 595 (`1.51%`) | 37 (`0.09%`) | 601 (`1.53%`) | 36 (`0.09%`) | 4 (`0.01%`) | 74 (`0.19%`) |
| `60d` | `3Cr` | 39,302 | 35,854 (`91.23%`) | 2,180 (`5.55%`) | 54 (`0.14%`) | 1,045 (`2.66%`) | 78 (`0.20%`) | 11 (`0.03%`) | 80 (`0.20%`) |
| `252d` | `3Cr` | 39,302 | 27,720 (`70.53%`) | 9,068 (`23.07%`) | 40 (`0.10%`) | 2,070 (`5.27%`) | 227 (`0.58%`) | 35 (`0.09%`) | 142 (`0.36%`) |
| `504d` | `3Cr` | 39,302 | 19,878 (`50.58%`) | 16,422 (`41.78%`) | 32 (`0.08%`) | 2,347 (`5.97%`) | 409 (`1.04%`) | 48 (`0.12%`) | 166 (`0.42%`) |
| `5d` | `10Cr` | 25,291 | 25,028 (`98.96%`) | 107 (`0.42%`) | 21 (`0.08%`) | 84 (`0.33%`) | 7 (`0.03%`) | 0 (`0.00%`) | 44 (`0.17%`) |
| `60d` | `10Cr` | 25,291 | 23,204 (`91.75%`) | 1,452 (`5.74%`) | 29 (`0.11%`) | 504 (`1.99%`) | 49 (`0.19%`) | 7 (`0.03%`) | 46 (`0.18%`) |
| `252d` | `10Cr` | 25,291 | 18,133 (`71.70%`) | 6,002 (`23.73%`) | 26 (`0.10%`) | 914 (`3.61%`) | 131 (`0.52%`) | 22 (`0.09%`) | 63 (`0.25%`) |
| `504d` | `10Cr` | 25,291 | 12,951 (`51.21%`) | 10,958 (`43.33%`) | 17 (`0.07%`) | 1,020 (`4.03%`) | 248 (`0.98%`) | 26 (`0.10%`) | 71 (`0.28%`) |

- Zero `INVALID_OHLC` rows occurred across all evaluated paths.
- Conservative write-off checks (`ret_write_off` applying `-100%` to unexplained terminal disappearances) are reported alongside `ret_mature` and `ret_last_close`.

---

## 3. Standalone Forward Returns, Barriers, Tail Concentration & `is_panel_max_vol`

Exact figures from [`standalone_summary.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/standalone_summary.csv) (excess return is signal net return minus same-date `tier` eligible cross-sectional mean return):

### 3A. Short-Horizon Swing (`5d`, `10d`, `20d`, `40d`, `60d`) — Inferential Window (`dep_inf_valid = True`)

| Tier | Arm | Signals (`Dedup40`) | `5d` Exc `wo` (`q`) | `20d` Exc `wo` (`q`) | `60d` Mean `wo` / Exc `wo` (`p`, `q`) | `up5_dn5` (`20d`) | `up10_dn5` (`60d`) | `up20_dn10` (`60d`) |
| :---: | :--- | ---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `3Cr` | `V00_RVOL2` | 18,998 | `-0.248%` (`0.035`) | `-0.158%` (`0.270`) | `3.031%` / `-0.216%` (`0.249`, `0.425`) | `35.22%` | `27.41%` | `22.86%` |
| `3Cr` | `V01_HV1` | 3,831 | `-0.161%` (`0.426`) | `-0.125%` (`0.746`) | `2.740%` / `-0.784%` (`0.093`, `0.271`) | `35.73%` | `28.21%` | `24.64%` |
| `3Cr` | `V02_HT1` | 4,321 | `-0.180%` (`0.425`) | `+0.253%` (`0.544`) | `3.351%` / `-0.191%` (`0.612`, `0.746`) | `36.15%` | `28.66%` | `25.44%` |
| `3Cr` | `V03_HV1_POS_DCR40` | 2,794 | `+0.004%` (`0.979`) | `+0.219%` (`0.651`) | `2.579%` / `-0.839%` (`0.132`, `0.330`) | `36.51%` | `28.29%` | `25.56%` |
| `3Cr` | `V04_PERSIST_10D` | 2,507 | `+0.085%` (`0.740`) | `+0.088%` (`0.849`) | `3.016%` / `-0.597%` (`0.177`, `0.375`) | `37.45%` | `29.38%` | `25.69%` |
| `3Cr` | **`BRK_250`** | 6,851 | `+0.106%` (`0.514`) | `+0.445%` (`0.261`) | **`4.626%` / `+1.054%` (`0.004`, `0.044`)** | `37.05%` | `28.90%` | `26.37%` |
| `3Cr` | `V01_PANEL_MAX_VOL_2006_2026` | 1,398 | `-0.488%` (`0.261`) | `-0.574%` (`0.371`) | `1.392%` / **`-1.685%` (`0.007`, `0.049`)** | `33.21%` | `24.74%` | `23.53%` |
| `10Cr` | `V00_RVOL2` | 12,099 | `-0.279%` (`0.035`) | `-0.182%` (`0.364`) | `2.927%` / `-0.360%` (`0.139`, `0.374`) | `35.52%` | `27.23%` | `21.54%` |
| `10Cr` | `V01_HV1` | 2,365 | `-0.257%` (`0.364`) | `-0.082%` (`0.857`) | `2.809%` / `-0.887%` (`0.081`, `0.319`) | `36.21%` | `28.59%` | `23.42%` |
| `10Cr` | `V02_HT1` | 2,734 | `-0.198%` (`0.427`) | `+0.177%` (`0.705`) | `3.498%` / `-0.330%` (`0.467`, `0.605`) | `37.35%` | `29.53%` | `24.12%` |
| `10Cr` | `V03_HV1_POS_DCR40` | 1,662 | `-0.008%` (`0.998`) | `+0.355%` (`0.527`) | `2.920%` / `-0.806%` (`0.222`, `0.427`) | `37.10%` | `28.53%` | `24.62%` |
| `10Cr` | `V04_PERSIST_10D` | 1,534 | `+0.223%` (`0.413`) | `+0.409%` (`0.413`) | `3.494%` / `-0.257%` (`0.617`, `0.744`) | `38.90%` | `30.56%` | `24.95%` |
| `10Cr` | **`BRK_250`** | 4,897 | `+0.029%` (`0.857`) | `+0.473%` (`0.250`) | **`4.624%` / `+0.911%` (`0.021`, `0.152`)** | `37.44%` | `29.26%` | `25.09%` |
| `10Cr` | `V01_PANEL_MAX_VOL_2006_2026` | 787 | `-0.578%` (`0.319`) | `-0.576%` (`0.480`) | `1.567%` / **`-1.795%` (`0.022`, `0.152`)** | `34.79%` | `26.15%` | `22.10%` |

- Note on `40d`: `BRK_250` achieves `+0.794%` (`p=0.005, q=0.044`) `3Cr` and `+1.007%` (`p=0.005, q=0.058`) `10Cr`, while `V01_HV1` (`-0.630%` / `-0.485%`) and `V03` (`-0.332%` / `-0.038%`) are negative.
- `10d`: `V04_PERSIST_10D` hits `+0.477%` (`p=0.026, q=0.152`) in `10Cr` (`+0.235%` `q=0.375` in `3Cr`) before turning negative by `60d`.

### 3B. Long-Horizon (`126d`, `252d`, `504d`) & Tail Concentration — Strictly Exploratory (`4–10` Horizon Blocks `< 15`)

| Tier | Arm | `126d` Exc `wo` | `252d` Mean `wo` / Exc `wo` | `252d` Exc `lc` Ex-Top3 (`Top3 %`) | `252d` `term>=2x` / `touch_2x` / `3x` / `5x` | `504d` Exc `wo` (`Ex-Top3 lc`) | `504d` `term>=2x` / `touch_2x` / `3x` / `5x` |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `3Cr` | `V00_RVOL2` | `-0.195%` | `16.126%` / `-0.441%` | `-0.624%` (`-`) | `6.50%` / `9.83%` / `1.71%` / `0.17%` | `-1.066%` (`-1.621%`) | `17.92%` / `28.71%` / `9.88%` / `2.01%` |
| `3Cr` | `V01_HV1` | `-0.538%` | `18.870%` / `+0.645%` | `-0.445%` (`234.27%`) | `7.37%` / `11.02%` / `2.17%` / `0.27%` | `-0.508%` (`-2.354%`) | `15.76%` / `27.29%` / `8.95%` / `2.14%` |
| `3Cr` | `V02_HT1` | `+0.274%` | `19.855%` / `+1.843%` | `+0.899%` (`43.88%`) | `7.65%` / `11.77%` / `2.08%` / `0.27%` | `+1.013%` (`-0.616%`) | `15.78%` / `27.14%` / `8.71%` / `1.92%` |
| `3Cr` | `V03_HV1_POS_DCR40` | `-0.282%` | `19.476%` / `+1.271%` | `-0.250%` (`132.07%`) | `7.24%` / `11.37%` / `2.25%` / `0.38%` | `+2.301%` (`-0.526%`) | `15.85%` / `28.32%` / `9.09%` / `2.25%` |
| `3Cr` | `V04_PERSIST_10D` | `-0.461%` | `22.151%` / `+2.264%` | `+0.531%` (`69.92%`) | `8.93%` / `12.31%` / `2.63%` / `0.23%` | `+0.733%` (`-2.010%`) | `16.10%` / `28.80%` / `9.47%` / `2.18%` |
| `3Cr` | **`BRK_250`** | **`+1.705%`** | **`22.129%` / `+3.560%`** | **`+3.400%` (`9.55%`)** | `8.12%` / `12.43%` / `2.16%` / `0.16%` | **`+5.459%` (`+4.936%`)** | `16.50%` / `28.61%` / `9.00%` / `1.88%` |
| `3Cr` | `V01_PANEL_MAX_VOL_2006_2026` | `-1.482%` | `14.357%` / `-1.437%` | `-3.024%` (`-`) | `6.88%` / `10.37%` / `2.25%` / `0.23%` | `-4.118%` (`-7.313%`) | `16.50%` / `25.40%` / `8.90%` / `1.94%` |
| `10Cr` | `V00_RVOL2` | `-0.387%` | `15.878%` / `-0.363%` | `-0.564%` (`-`) | `6.05%` / `8.97%` / `1.65%` / `0.15%` | `-0.951%` (`-1.479%`) | `16.76%` / `26.68%` / `8.78%` / `1.56%` |
| `10Cr` | `V01_HV1` | `-0.682%` | `19.204%` / `+0.834%` | `-0.282%` (`140.45%`) | `7.16%` / `10.15%` / `2.39%` / `0.31%` | `-1.802%` (`-3.570%`) | `15.19%` / `25.11%` / `8.02%` / `1.90%` |
| `10Cr` | `V02_HT1` | `+0.048%` | `20.038%` / `+1.887%` | `+0.802%` (`54.65%`) | `7.52%` / `10.74%` / `2.39%` / `0.31%` | `+0.027%` (`-1.617%`) | `14.84%` / `25.16%` / `7.92%` / `1.77%` |
| `10Cr` | `V03_HV1_POS_DCR40` | `-0.367%` | `20.240%` / `+1.734%` | `-0.161%` (`113.51%`) | `7.14%` / `10.66%` / `2.38%` / `0.44%` | `+0.186%` (`-3.233%`) | `15.17%` / `26.02%` / `7.89%` / `1.97%` |
| `10Cr` | `V04_PERSIST_10D` | `+0.526%` | `22.713%` / `+3.082%` | `+1.256%` (`54.12%`) | `8.78%` / `11.89%` / `3.02%` / `0.27%` | `+2.046%` (`-0.563%`) | `17.22%` / `29.11%` / `10.13%` / `2.03%` |
| `10Cr` | **`BRK_250`** | **`+1.722%`** | **`22.456%` / `+3.840%`** | **`+3.440%` (`13.33%`)** | `8.22%` / `11.86%` / `2.31%` / `0.16%` | **`+6.000%` (`+5.387%`)** | `15.97%` / `27.06%` / `8.85%` / `1.70%` |
| `10Cr` | `V01_PANEL_MAX_VOL_2006_2026` | `-1.656%` | `14.850%` / `-0.827%` | `-2.928%` (`-`) | `7.30%` / `9.67%` / `2.92%` / `0.36%` | `-3.088%` (`-7.292%`) | `15.36%` / `23.96%` / `9.38%` / `2.08%` |

---

## 4. Same-Date Matched-Control Comparisons & Covariate Balance

Across all **`480`** arm × comparator × horizon × scenario rows in [`matched_comparisons.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/matched_comparisons.csv):
- **Balance & Inference Audit Breakdown:** Out of `480` total rows, **`270`** (`56.25%`) pass `BALANCED_ABS_SMD_LT_0.1`, **`210`** (`43.75%`) are `INCONCLUSIVE_IMBALANCE` (notably coarse `DATE_RS3_POS_MATCH`, `10Cr V01/V03 Z035`, `3Cr V02/V04 RVOL2`, and `10Cr V03/V04 RVOL2`), and **`288`** (`60.0%`, strictly `5d/20d/60d` horizons) have `inference_valid = True` (`192` rows at `126d/252d` are `DESCRIPTIVE_ONLY`).
- **Zero cells reach `BH q < 0.10` across all `480` rows (neither balanced nor imbalanced).** The minimum `bh_q` anywhere in the matching matrix is **`0.174`** (`10Cr V04_PERSIST_10D Z035` at `5d`/`20d`, `11.8%` coverage — low generalizability), followed by `0.252` (`10Cr V03 Z050 5d`, `7.76%` coverage) and `0.317` (`10Cr V02 Z050 5d`, `12.22%` coverage, which disappears under `ret_write_off_5d` at `+0.544%`, `p=0.243, q=0.715`).
- Balanced `DATE_CALIPER_Z035` and `DATE_CALIPER_Z050` rows suffer **low coverage (`2.3%–14.4%` on `V01–V03`)** because exceptional volume days rarely share exact `ret_1d`/`ret_21`/`ret_63`/`vol_63`/`log_adt50m` neighborhoods with non-event stocks (`DATE_RS3_POS_MATCH` shows extreme `ret_1d` imbalance `SMD = 0.71–2.20` without calipers). Accordingly, matched results have limited population generalizability alongside their null spreads.

Key balanced (`max|SMD| < 0.10`) and `RVOL2`-conditioned `20d` / `60d` / `252d` results (`ret_write_off` spreads):

| Tier | Arm | Comparator | Matched `n` (`Cov %`) | `max|SMD|` (All) | Balance Status | `20d wo` Spread (`95% CI`, `p`, `BH q`) | `60d wo` Spread (`95% CI`, `p`, `BH q`) | `252d wo` (Desc Only) |
| :---: | :--- | :--- | ---: | :---: | :--- | :---: | :---: | :---: |
| `3Cr` | `V01_HV1` | `DATE_CALIPER_Z050` | 550 (`14.4%`) | `0.063` | `BALANCED` | `+0.025%` (`[-1.28, +1.26]`, `p=0.944, q=0.993`) | `+0.160%` (`[-2.22, +2.46]`, `p=0.892, q=0.993`) | `+0.404%` |
| `3Cr` | `V01_HV1` | `DATE_RVOL2_MATCH` | 423 (`11.0%`) | `0.080` | `BALANCED` | `-0.101%` (`[-1.78, +1.51]`, `p=0.939, q=0.990`) | `+0.421%` (`[-2.61, +3.38]`, `p=0.760, q=0.990`) | `-1.658%` |
| `3Cr` | `V02_HT1` | `DATE_CALIPER_Z050` | 593 (`13.7%`) | `0.057` | `BALANCED` | `+0.113%` (`[-1.15, +1.30]`, `p=0.869, q=0.993`) | `+0.072%` (`[-2.29, +2.46]`, `p=0.955, q=0.993`) | `+3.021%` |
| `3Cr` | `V03_HV1_POS_DCR40` | `DATE_CALIPER_Z050` | 227 (`8.1%`) | `0.091` | `BALANCED` | `-0.615%` (`[-2.93, +1.60]`, `p=0.626, q=0.938`) | `-1.719%` (`[-4.86, +1.45]`, `p=0.281, q=0.938`) | `+0.084%` |
| `3Cr` | `V03_HV1_POS_DCR40` | `DATE_RVOL2_MATCH` | 231 (`8.3%`) | `0.099` | `BALANCED` | `-0.209%` (`[-2.56, +2.28]`, `p=0.889, q=0.990`) | `-0.572%` (`[-4.99, +3.94]`, `p=0.881, q=0.990`) | `-3.461%` |
| `3Cr` | `V04_PERSIST_10D` | `DATE_CALIPER_Z050` | 1,043 (`41.6%`) | `0.066` | `BALANCED` | `+0.122%` (`[-0.64, +0.87]`, `p=0.743, q=0.993`) | `-0.044%` (`[-1.58, +1.66]`, `p=0.992, q=0.993`) | `+2.779%` |
| `10Cr` | `V01_HV1` | `DATE_CALIPER_Z050` | 308 (`13.0%`) | `0.041` | `BALANCED` | `+0.339%` (`[-1.29, +1.83]`, `p=0.662, q=0.952`) | `+0.213%` (`[-2.20, +2.56]`, `p=0.859, q=0.999`) | `+1.741%` |
| `10Cr` | `V01_HV1` | `DATE_RVOL2_MATCH` | 225 (`9.5%`) | `0.077` | `BALANCED` | `+0.009%` (`[-1.81, +1.94]`, `p=0.990, q=0.990`) | `+0.507%` (`[-2.61, +4.01]`, `p=0.760, q=0.882`) | `-2.486%` |
| `10Cr` | `V02_HT1` | `DATE_CALIPER_Z050` | 334 (`12.2%`) | `0.041` | `BALANCED` | `-0.025%` (`[-1.68, +1.52]`, `p=0.999, q=0.999`) | `+0.052%` (`[-3.00, +3.07]`, `p=0.978, q=0.999`) | `+5.241%` |
| `10Cr` | `V02_HT1` | `DATE_RVOL2_MATCH` | 246 (`9.0%`) | `0.100` | `BALANCED` (`w=0.120`) | `+0.675%` (`[-1.52, +2.75]`, `p=0.529, q=0.780`) | `+1.734%` (`[-1.29, +4.93]`, `p=0.257, q=0.666`) | `+2.855%` |
| `10Cr` | `V03_HV1_POS_DCR40` | `DATE_CALIPER_Z050` | 129 (`7.8%`) | `0.097` | `BALANCED` | `+0.798%` (`[-2.18, +3.14]`, `p=0.512, q=0.888`) | `+0.652%` (`[-3.05, +4.24]`, `p=0.723, q=0.963`) | `+0.858%` |
| `10Cr` | `V04_PERSIST_10D` | `DATE_CALIPER_Z035` | 181 (`11.8%`) | `0.065` | `BALANCED` | `+1.764%` (`[+0.24, +3.39]`, `p=0.028, q=0.174`) | `+1.753%` (`[-0.86, +4.49]`, `p=0.186, q=0.694`) | `+2.973%` |
| `10Cr` | `V04_PERSIST_10D` | `DATE_CALIPER_Z050` | 590 (`38.5%`) | `0.060` | `BALANCED` | `+0.343%` (`[-0.63, +1.29]`, `p=0.503, q=0.888`) | `+0.310%` (`[-1.36, +2.01]`, `p=0.688, q=0.952`) | `-1.014%` |

- Note on `non_outcome_feasibility.json` vs final `matched_covariate_balance.csv`: [non_outcome_feasibility.json](../../results/research/volume_participation_2026_12/non_outcome_feasibility.json) captured an earlier pre-tightening balance pass (`protocol_sha256: 60692531...`); post-tightening `DATE_RVOL2_MATCH` raw-caliper balances (`ret_1d <= 0.015`, `ret_21 <= 0.05`, `ret_252 <= 0.15`, `vol_63 <= 0.10`, `log_adt50m <= 0.35`) are reflected in [`matched_covariate_balance.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/matched_covariate_balance.csv) (`max|SMD|` `0.077–0.099` on `V01`/`3Cr V03`; remaining `ret_63` imbalance `0.275` on `10Cr V04`).

---

## 5. Capped-Budget (`K <= 10`) Opportunity Selection, Multibagger & Missed-TM Capture

### 5A. Capped-Budget Weekly Opportunity Selection (`COMMON_MIN3_FRIDAYS`, `K <= 10` per Friday, `205` Dates `3Cr` / `178` Dates `10Cr`)

> [!IMPORTANT]
> [`equal_budget_weekly.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/equal_budget_weekly.csv) (historical filename preserved unchanged) evaluates **capped-budget opportunity selection** (`min(K=10, available_arm_candidates)` on common Fridays where core arms each had `>= 3` candidates), **NOT strictly equalized realized pick counts** or cash-aware idle capital. On `178` common `10Cr` Fridays, `CTRL_STATIC_RS252` selected `1,780` total rows across only `223` unique issuers, whereas `V04_PERSIST_10D` selected `1,256` rows across `684` unique issuers (`3Cr` `205` Fridays: `2,050` across `253` vs `1,756` across `968`). Because `CTRL_STATIC_RS252` repeatedly re-selects the same persistent leaders across consecutive Fridays with overlapping `252`-session horizons, its `24.92%–25.37%` `touch_2x_252d` rate (computed over non-censored `252d`-mature picks; `equal_budget_weekly.csv` did not emit a separate `mat_252d_n` column) is **NOT an independent-trade probability**. From [`equal_budget_weekly.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/equal_budget_weekly.csv):

| Tier | Selector | Picks (`Syms`) | `mean_wo_20d` | `mean_wo_60d` | `mean_wo_252d` | `touch_2x_252d` | `mean_mae_60d` |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `3Cr` | **`CTRL_STATIC_RS252`** | 2,050 (`253`) | `+0.779%` | `+3.588%` | **`+38.162%`** | **`24.92%`** | `-18.48%` |
| `3Cr` | `CTRL_RECENT_RET21` | 2,050 (`645`) | `+0.364%` | `+2.122%` | `+29.394%` | `17.19%` | `-18.26%` |
| `3Cr` | **`BRK_250`** | 1,933 (`947`) | **`+1.539%`** | **`+5.049%`** | `+24.582%` | `14.08%` | `-13.85%` |
| `3Cr` | `V00_RVOL2` | 2,050 (`936`) | `+0.283%` | `+2.613%` | `+16.913%` | `10.21%` | `-13.95%` |
| `3Cr` | `V01_HV1` | 1,974 (`970`) | `+0.502%` | `+2.186%` | `+18.818%` | `11.31%` | `-14.16%` |
| `3Cr` | `V02_HT1` | 1,988 (`967`) | `+0.506%` | `+2.293%` | `+20.098%` | `11.54%` | `-14.25%` |
| `3Cr` | `V03_HV1_POS_DCR40` | 1,804 (`927`) | `+1.233%` | `+2.617%` | `+19.678%` | `11.30%` | `-14.15%` |
| `3Cr` | `V04_PERSIST_10D` | 1,756 (`968`) | `+0.753%` | `+2.903%` | `+23.844%` | `12.81%` | `-13.94%` |
| `10Cr` | **`CTRL_STATIC_RS252`** | 1,780 (`223`) | `+1.561%` | `+5.192%` | **`+42.363%`** | **`25.37%`** | `-17.57%` |
| `10Cr` | `CTRL_RECENT_RET21` | 1,780 (`551`) | `+1.883%` | `+4.179%` | `+32.019%` | `19.13%` | `-16.70%` |
| `10Cr` | **`BRK_250`** | 1,677 (`730`) | `+1.855%` | **`+5.815%`** | `+27.187%` | `14.12%` | `-12.96%` |
| `10Cr` | `V00_RVOL2` | 1,780 (`723`) | `+0.424%` | `+3.332%` | `+20.066%` | `10.96%` | `-13.22%` |
| `10Cr` | `V01_HV1` | 1,570 (`728`) | `+1.324%` | `+2.989%` | `+19.576%` | `11.02%` | `-12.98%` |
| `10Cr` | `V02_HT1` | 1,625 (`727`) | `+1.403%` | `+3.567%` | `+21.277%` | `12.46%` | `-13.02%` |
| `10Cr` | `V03_HV1_POS_DCR40` | 1,315 (`680`) | `+1.687%` | `+3.037%` | `+20.171%` | `10.89%` | `-13.10%` |
| `10Cr` | `V04_PERSIST_10D` | 1,256 (`684`) | `+1.227%` | `+3.517%` | `+23.485%` | `12.27%` | `-13.00%` |

Every single `V01–V04` selector trails **both** `CTRL_STATIC_RS252` (`+14.3` to `+22.8 pp` gap at `252d`) and `BRK_250` on `60d`, `252d`, and `touch_2x_252d` in both liquidity tiers.

### 5B. Early `2x` Episode Capture & `TrendMomentumPIT`-Missed Winners (`252d` & `504d`)

From [`multibagger_and_missed_tm_capture.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/multibagger_and_missed_tm_capture.csv) (using `eval_v2.extract_multibagger_episodes_v2` with `min_spacing_sessions=252` and causal trailing-5-bar median `touch_2x`, capturing a `(symbol, base_sess)` episode whenever a selector includes `symbol` anywhere inside `[base_sess - 21 .. horizon_end_sess)`, evaluated on actual monthly `TrendMomentumPIT` rebalance dates vs daily deduplicated arm signals; early capture restricts strictly to `ext_low252_pct < 0.50`, whereas total capture spans both pre-breakout and mid-run appreciation):
- **`TrendMomentumPIT` Overall Capture Accounting (`252d`):** At `>= ₹10 Cr` (`530` total mature `2x` episodes across `392` issuers), `TrendMomentumPIT`'s monthly candidate pool captures **`526/530`** (`4` missed) while `Top-15` ranking captures **`154/530`** (`376` missed). At `>= ₹3 Cr` (`853` episodes across `607` issuers), the pool captures **`741/853`** (`112` missed) and `Top-15` captures **`180/853`** (`673` missed).

| Tier | Horizon | Arm | Total `2x` Eps | Ep Recall | Early Ep Recall (`ext < 0.50`) | `2x` Sig Precision | TM Top-15 Missed (`n`) -> Recall | TM Pool Missed (`n`) -> Recall |
| :---: | :---: | :--- | ---: | :---: | :---: | :---: | :---: | :---: |
| `3Cr` | `252d` | `V00_RVOL2` | 853 | `70.93%` | `38.69%` | `9.83%` | `673` -> `69.09%` | `112` -> `61.61%` |
| `3Cr` | `252d` | `BRK_250` | 853 | `42.79%` | `7.27%` | `12.43%` | `673` -> `39.08%` | `112` -> `41.07%` |
| `3Cr` | `252d` | `V01_HV1` | 853 | `28.96%` | `10.43%` | `11.02%` | `673` -> `28.97%` | `112` -> `19.64%` |
| `3Cr` | `252d` | `V02_HT1` | 853 | `33.76%` | `10.20%` | `11.77%` | `673` -> `32.39%` | `112` -> `26.79%` |
| `3Cr` | `252d` | `V03_HV1_POS_DCR40` | 853 | `23.09%` | `7.39%` | `11.37%` | `673` -> `23.48%` | `112` -> `16.07%` |
| `3Cr` | `252d` | `V04_PERSIST_10D` | 853 | `22.27%` | `6.80%` | `12.31%` | `673` -> `21.69%` | `112` -> `12.50%` |
| `10Cr` | `252d` | `V00_RVOL2` | 530 | `67.74%` | `30.75%` | `8.97%` | `376` -> `63.56%` | `4` -> `0.00%` |
| `10Cr` | `252d` | `BRK_250` | 530 | `44.34%` | `7.55%` | `11.86%` | `376` -> `37.23%` | `4` -> `0.00%` |
| `10Cr` | `252d` | `V01_HV1` | 530 | `26.79%` | `8.87%` | `10.15%` | `376` -> `27.13%` | `4` -> `25.00%` (`1/4`) |
| `10Cr` | `252d` | `V02_HT1` | 530 | `31.13%` | `8.87%` | `10.74%` | `376` -> `29.26%` | `4` -> `0.00%` |
| `10Cr` | `252d` | `V03_HV1_POS_DCR40` | 530 | `20.75%` | `5.28%` | `10.66%` | `376` -> `21.28%` | `4` -> `0.00%` |
| `10Cr` | `252d` | `V04_PERSIST_10D` | 530 | `21.13%` | `5.85%` | `11.89%` | `376` -> `19.41%` | `4` -> `0.00%` |
| `10Cr` | `504d` | `V01_HV1` / `V02_HT1` | 746 | `42.49%` / `46.92%` | `16.89%` / `17.56%` | `25.11%` / `25.16%` | `519` -> `39.69%` / `41.81%` | `4` -> `25.00%` |
| `10Cr` | `504d` | `V03` / `V04` | 746 | `34.05%` / `36.33%` | `10.99%` / `11.66%` | `26.02%` / `29.11%` | `519` -> `30.44%` / `32.18%` | `4` -> `25.00%` / `0.00%` |
| `10Cr` | `504d` | `BRK_250` | 746 | `63.00%` | `18.90%` | `27.06%` | `519` -> `55.11%` | `4` -> `25.00%` |

---

## 6. Annual & Market-Regime Stability

From [`annual_and_regime_stability.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/annual_and_regime_stability.csv) (`exc_wo_60d` unless noted):
- **`2022` & `2023`:** Mixed/modest positives on `V03` (`+0.675% / +0.526%` `3Cr`; `+2.052% / -0.116%` `10Cr`) and `V02` (`10Cr 2023: +0.881%`), negative or near-flat on `V01`.
- **`2024` & `2026`:** **Every `V01–V04` arm turns negative on `exc_wo_60d` in BOTH `2024` and `2026` across both `3Cr` (`-0.08%..-1.50%` in `2024`; `-1.97%..-3.02%` in `2026`) and `10Cr` (`-0.72%..-2.11%` in `2024`; `-1.29%..-2.25%` in `2026`)**, whereas `BRK_250` remains positive across all five calendar years (`+0.73%, +0.57%, +0.52%, +2.87%, +2.58%` in `3Cr`; `+1.13%, +0.65%, +0.15%, +1.67%, +2.61%` in `10Cr`).
- **`BEAR_OR_CORR` vs `BULL` Regime (`60d exc_wo`):** `V01–V04` suffer `-0.98%` to `-2.20%` (`3Cr`) and `-0.90%` to `-2.41%` (`10Cr`) underperformance in `BEAR_OR_CORR`, and remain flat/negative (`-0.73%` to `+0.23%` `3Cr`; `-0.81%` to `+0.15%` `10Cr`) even during `BULL` sessions (`BRK_250 BULL: +1.23%` `3Cr`, `+1.02%` `10Cr`).

---

## 7. Production Ranking Overlays (`A_TM_HV1`, `A_MIN_HV1`)

From [`overlay_summary.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/overlay_summary.csv) and [`overlay_deltas.csv`](../../results/research/volume_participation_2026_12/phase1_2022_2026/overlay_deltas.csv) (`CANDIDATE_RANKING_DIAGNOSTIC_ONLY_STATELESS_HOLDINGS`, `59` monthly dates, avg eligible pool `233.4` for `TrendMomentumPIT` and `114.8` for `Minervini`):

| Overlay | Budget `K` | Overlap | `20d` Paired `delta_wo` (`p`) | `60d` Paired `delta_wo` (`95% CI`, `p`) | `126d` Summary `Nat -> Ov` (`wo`) | `252d` Summary `Nat -> Ov` (`wo`) | `252d` Paired `delta_wo` (Desc Only) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `A_TM_HV1` | `K=5` | `17.3%` | `-1.936 pp` (`0.127`) | **`-5.279 pp`** (`[-10.315, -0.308]`, **`0.036`**) | `10.97% -> 8.65%` | `36.40% -> 27.68%` | `-1.947 pp` |
| `A_TM_HV1` | `K=10` | `20.7%` | `-0.291 pp` (`0.743`) | `-2.543 pp` (`[-5.603, +0.277]`, `0.082`) | `8.47% -> 8.70%` | `27.61% -> 27.17%` | `+2.212 pp` |
| `A_TM_HV1` | `K=15` | `28.9%` | `-0.320 pp` (`0.658`) | **`-3.149 pp`** (`[-5.284, -1.383]`, **`0.002`**) | `9.18% -> 7.99%` | `27.20% -> 26.36%` | `+1.241 pp` |
| `A_MIN_HV1` | `K=5` | `25.7%` | `+0.014 pp` (`0.994`) | **`-4.153 pp`** (`[-7.938, -0.260]`, **`0.038`**) | `17.04% -> 6.71%` | `48.33% -> 28.08%` | `-12.846 pp` |
| `A_MIN_HV1` | `K=10` | `37.0%` | `+0.069 pp` (`0.962`) | `-1.893 pp` (`[-4.443, +0.585]`, `0.162`) | `9.41% -> 8.00%` | `33.52% -> 27.93%` | `-2.331 pp` |
| `A_MIN_HV1` | `K=15` | `43.9%` | `+0.318 pp` (`0.670`) | `-1.273 pp` (`[-3.250, +0.589]`, `0.174`) | `8.04% -> 7.88%` | `29.39% -> 26.89%` | `-1.174 pp` |

Replacing 50% of `mom_6m` (`TrendMomentumPIT`) or `change_126` (`Minervini`) ranking weight with recent `HV1` participation intensity reliably shifts top-ranked picks toward worse `60d` and weaker `252d` summary outcomes. **Do not modify either production strategy.**

---

## 8. Key Limitations & Scope Boundaries

1. **Exploratory `2022–2026` statistical power at `126d–504d`:** `4–10` independent non-overlapping horizon blocks are insufficient for stationary long-horizon bootstrap p-values (`inference_valid = False`). Closing `HV1`/`HT1` rests on negative/inferior point estimates vs `BRK_250`/`CTRL_STATIC_RS252`, Top-3 collapse (`ex-Top3`), negative `504d` ex-Top3, balanced `20d`/`60d` null spreads, and statistically valid `60d` overlay degradation.
2. **Tight matched-caliper coverage (`2.3%–14.4%` for `V01–V03`):** Extreme volume spikes often co-occur with extreme 1-day/21-day price shocks that lack close non-event twins on the exact same session; however, when matched tightly (and across `41.6%` of `V04` events), no incremental edge exists.
3. **`HVIPO` / true inception-to-date `HVE` remains untested:** Requires an authoritative NSE exchange listing-date master (`917` Q1-2006 left-censored stocks in current panel); this closure applies strictly to `250d` `HV1`/`HT1` (`V01–V04`) and `is_panel_max_vol` (`2006–2026`).
4. **Next track in backlog:** Advance sequentially to **Track 3 (`RS_Line` Leading Price Highs `L00–L02`)** only under pre-registered frozen protocol and causal non-converting denominator accounting.
