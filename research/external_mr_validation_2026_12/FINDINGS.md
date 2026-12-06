# External Repository Daily Mean-Reversion Validation (`M1`, `M2`, `M3`) — Findings & Closure

**Date / Study Window:** `2022-01-01` through `2026-10-30` (warm-up from `2020-06-01`, completed `2026-12-06`)  
**Frozen Protocol:** [`PROTOCOL.md`](PROTOCOL.md) (SHA-256 `611aa0445913263ef6effce8bb8f7032a5942fab49b20ed4bc531e3281162899`)  
**Clean-Room Engine & Tests:** [`mr_cleanroom.py`](mr_cleanroom.py), [`run_mr_study.py`](run_mr_study.py), [`test_mr_cleanroom.py`](test_mr_cleanroom.py) (`19/19` targeted tests passed across `test_mr_cleanroom.py` + `test_fixed_r_execution.py`)  
**Saved Outputs (`results/research/external_mr_validation_2026_12/`):** [`strategy_comparison.csv`](../../results/research/external_mr_validation_2026_12/strategy_comparison.csv), [`matched_control_comparison.csv`](../../results/research/external_mr_validation_2026_12/matched_control_comparison.csv), [`advancement_gates.csv`](../../results/research/external_mr_validation_2026_12/advancement_gates.csv), [`complementarity_timing_overlap.csv`](../../results/research/external_mr_validation_2026_12/complementarity_timing_overlap.csv), [`compact_trade_ledger_10cr.csv`](../../results/research/external_mr_validation_2026_12/compact_trade_ledger_10cr.csv), [`run_manifest.json`](../../results/research/external_mr_validation_2026_12/run_manifest.json)

---

## 1. Executive Classification & Closure Decision

**Formal Outcome: ALL THREE STRATEGIES (`M1_RSI2`, `M2_3DOWN`, `M3_BBLOW`) CLASSIFIED `NO GO`. ZERO HYPOTHESES PASS `2022–2026` SCREENING (`0/9` PASS). EXTERNAL STRATEGY EVALUATION FORMALLY CLOSED.**

Per the pre-registered stopping rule ([`PROTOCOL.md`](PROTOCOL.md) §5), earlier historical backtests (`2016–2021`) were **not** executed, `TrendMomentumPIT` remains unchanged, and no stateful portfolio simulation or parameter sweeps were launched.

| Tested Rule (`lab/swing.py` `ba3f7718`) | Native `MR5_10` Net Mean (R / %) | `RR2_20` Net Mean (R / %) | `RR3_40` Net Mean (R / %) | Best `BH q` vs Zero / vs Matched Control | Primary Rejection Reasons | Final Classification |
| :--- | :---: | :---: | :---: | :---: | :--- | :---: |
| **`M1_RSI2`** (`RSI2 < 10 & C > SMA200`) | `-0.0122R` (`-0.065%`) | `+0.0082R` (`+0.084%`) | `+0.0418R` (`+0.389%`) | `0.859` / `0.018` (`MR5 diff +0.024R`, **net `-0.022R`**) | Negative net `MR5_10` (`PF 0.968`); `1/5` positive yrs (`2023` only); `ci_lo < 0`; fails `BH q` vs 0 | **`NO GO`** |
| **`M2_3DOWN`** (`3 down closes & Uptrend`) | `-0.0129R` (`-0.067%`) | `+0.0190R` (`+0.189%`) | `+0.0690R` (`+0.644%`) | `0.859` / `0.027` (`MR5 diff +0.019R`, **net `-0.016R`**) | Negative net `MR5_10` (`PF 0.965`); `1/5` positive yrs; `RR2`/`RR3` **underperform matched controls** (`-0.013R`) | **`NO GO`** |
| **`M3_BBLOW`** (`C < BBL(20,2) & C > SMA200`) | `+0.0224R` (`+0.163%`) | `+0.0290R` (`+0.384%`) | `+0.0651R` (`+0.769%`) | `0.859` / `0.804` (`RR2/RR3` diff **negative**) | `MR5` loses `79%` of R ex-Top1 & turns **negative at 2× slip (`-0.019%`)**; `ci_lo < 0`; fails `BH q` & controls | **`NO GO`** |
| **`s_gap_go`** (`Gap > 3% & Vol > 2.5x & C > O & C > SMA50`) | *Not run (outside MR scope)* | — | — | — | **No materially equivalent Learning Lab test exists** (`PEAD_PIT` requires earnings surprises & `D06` is Deferred) | **`UNRESOLVED`** |

---

## 2. Exact Upstream Formulas, Prior Audit Verification & Clean-Room Fidelity

- **Extracted Definitions (`external/market-lab/lab/swing.py` `ba3f7718` & `features.py` `517d3dab`):**
  - `ATR14 = RMA(TR, 14)` (`ewm(alpha=1/14, adjust=False)` on adjusted OHLC), `RSI2` (`RMA` period `2`), `BBL = SMA20 - 2*SD20`, `Uptrend = (C > SMA200) & (SMA50 > SMA200) & (EMA20 > SMA50)`.
  - Signal-time structural stop basis: **`stop_adjusted = close[t] - 2.5 * ATR14[t]`** in adjusted price units; entry at next exchange open `t+1` (`entry_adjusted = raw_open[t+1] * (1 + buy_slip) * factor[t+1]`), initial risk `R = entry_adjusted - stop_adjusted`. Because `~67%–70%` of `2.5*ATR` stops exceed Stage A's `8%` chart-pattern cap (median `9.3%–10.1%`), we preserved the original `25%` sanity bound (`STOP_GT_CAP` only `6–7` signals) and tracked `>8%` share explicitly (`67%–75%`).
- **Critical Upstream Defects Removed:**
  1. `MR5_10`: Fixed `lab/swing.py`'s same-close exit (`c[j] > sma5[j]` sold at `c[j]`) to **next-exchange-open (`j+1` open)** with gap-stop override & lower-circuit deferral.
  2. Removed outcome-dependent `busy = j` filtering and future `>35%` bar exclusion; applied causal fixed `10`-session signal cooldown (`cd10`) identically before entry execution across all 3 exit arms.
- **Verification of `s_gap_go`:** Inspection of `src/`, `scripts/`, `research/`, `docs/RESULTS_REGISTER.md`, and `RESEARCH_BACKLOG.md` confirmed **no prior test** of pure price-only `s_gap_go` (`PEAD_PIT` requires fundamental earnings surprises; `D06` is Deferred). Documented honestly as **`UNRESOLVED`** rather than rejected. Prior `uptrend_pullback_mr` (`R7`) combined `M1+M2` in an ultra-liquid (`>= ₹25 Cr`) `-7%`-stop portfolio run (`-20.78%` CAGR).

---

## 3. Primary Results (`2022–2026`, `>= ₹10 Cr` Primary Tier, Base 1× Modeled Slippage)

Full table (including `2×` slippage & `>= ₹3 Cr`): [`strategy_comparison.csv`](../../results/research/external_mr_validation_2026_12/strategy_comparison.csv).

| Strategy & Exit Mode | Raw Bars / `cd10` Intended | Filled (`Fail %`) | Cens. / Quar. | Mature Trades | Gross Mean (`%` / `R`) | **Net Mean (`%` / `R`)** | Net Med (`%` / `R`) | Win% / PF | Avg Hold | Cost Burden (`%` / `₹`) | `2×` Slip Net (`%` / `R`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`M1_RSI2` `MR5_10`** | `43,368` / `17,796` | `17,130` (`3.74%`) | `14` / `28` | `17,088` | `+0.424%` / `+0.044R` | **`-0.065%` / `-0.0122R`** | `+0.677%` / `+0.079R` | `58.7%` / **`0.968`** | `3.64d` | `0.489%` / `₹94.1` | `-0.253%` / `-0.033R` |
| **`M1_RSI2` `RR2_20`** | `43,368` / `17,796` | `17,130` (`3.74%`) | `238` / `66` | `16,826` | `+0.575%` / `+0.065R` | **`+0.084%` / `+0.0082R`** | `-1.568%` / `-0.171R` | `44.4%` / `1.022` | `15.1d` | `0.491%` / `₹94.5` | `-0.104%` / `-0.013R` |
| **`M1_RSI2` `RR3_40`** | `43,368` / `17,796` | `17,130` (`3.74%`) | `351` / `95` | `16,684` | `+0.883%` / `+0.099R` | **`+0.389%` / `+0.0418R`** | `-5.756%` / `-1.023R` | `39.1%` / `1.073` | `25.2d` | `0.494%` / `₹94.9` | `+0.205%` / `+0.021R` |
| **`M2_3DOWN` `MR5_10`** | `30,039` / `13,293` | `12,830` (`3.48%`) | `12` / `26` | `12,792` | `+0.423%` / `+0.043R` | **`-0.067%` / `-0.0129R`** | `+0.683%` / `+0.078R` | `59.3%` / **`0.965`** | `3.47d` | `0.490%` / `₹94.3` | `-0.256%` / `-0.034R` |
| **`M2_3DOWN` `RR2_20`** | `30,039` / `13,293` | `12,830` (`3.48%`) | `126` / `66` | `12,638` | `+0.681%` / `+0.075R` | **`+0.189%` / `+0.0190R`** | `-1.491%` / `-0.156R` | `44.9%` / `1.045` | `15.2d` | `0.491%` / `₹94.4` | `+0.005%` / `-0.001R` |
| **`M2_3DOWN` `RR3_40`** | `30,039` / `13,293` | `12,830` (`3.48%`) | `209` / `95` | `12,526` | `+1.138%` / `+0.125R` | **`+0.644%` / `+0.0690R`** | `-5.497%` / `-1.019R` | `39.5%` / `1.119` | `25.3d` | `0.494%` / `₹94.9` | `+0.462%` / `+0.049R` |
| **`M3_BBLOW` `MR5_10`** | `11,983` / `5,817` | `5,468` (`6.00%`) | `10` / `4` | `5,454` | `+0.650%` / `+0.077R` | **`+0.163%` / `+0.0224R`** | `+0.926%` / `+0.104R` | `60.4%` / `1.093` | `3.71d` | `0.487%` / `₹93.8` | **`-0.019%`** / `+0.064R*` |
| **`M3_BBLOW` `RR2_20`** | `11,983` / `5,817` | `5,468` (`6.00%`) | `147` / `14` | `5,307` | `+0.876%` / `+0.084R` | **`+0.384%` / `+0.0290R`** | `-1.254%` / `-0.138R` | `45.5%` / `1.099` | `15.2d` | `0.492%` / `₹94.6` | `+0.197%` / `+0.073R*` |
| **`M3_BBLOW` `RR3_40`** | `11,983` / `5,817` | `5,468` (`6.00%`) | `187` / `22` | `5,259` | `+1.264%` / `+0.121R` | **`+0.769%` / `+0.0651R`** | `-5.382%` / `-0.706R` | `40.1%` / `1.149` | `25.8d` | `0.496%` / `₹95.2` | `+0.603%` / `+0.113R*` |

*\*Gap-to-Stop `1/R` Denominator Singularity Explains `2×` `M3` `R` Jump:* On `2025-04-04` (`KAMATHOTEL`), an overnight gap down landed `-0.01%` below `stop_adjusted` under `1×` slippage (`INVALID_R`), whereas `2×` slippage pushed `entry_adjusted` `+0.0735%` above `stop_adjusted` (`R ≈ ₹0.15`), producing a spurious **`+355.88R`** (`+26.13%`) outlier (`+0.065R` across all 5,455 trades) even as **`M3 MR5_10` net % turned negative (`-0.019%`)**! Similarly in `1×` `M3 MR5_10`, `AVANTIFEED` (`2025-04-04`, `stop_pct = 0.39%`) contributed `+96.03R`, causing `ex_top1_net_r` to collapse by **79%** (`0.0224R -> 0.0046R`).

### Path, Execution Rejection, Cost & Stability Diagnostics
- **Why Short-Term MR (`MR5_10`) Fails Net of Indian CNC Costs:** `MR5_10` exits `86.0%–87.4%` via `SMA5_NEXT_OPEN` in `3.0` median sessions (`~59%–60%` win rate), capturing only `~0.42%–0.65%` gross per round trip while `~0.49%` statutory CNC fees + `₹14.75` DP sell charge + `~9 bps/side` slippage consume **>100% of gross edge on `M1`/`M2` and 75% on `M3`**.
- **Why `RR2_20` / `RR3_40` Are Unsuitable for Mean Reversion:** Fixed `+2R`/`+3R` targets demand `~19%–29%` rallies (`~10%–13%` actual target attainment; `0.18%–0.24%` `2R MFE` during `MR5_10`). On `RR3_40`, `48%–51%` stop out (`2.3%–3.5%` gap-stops) and `37%–40%` time-exit, leaving median returns **`-5.38%` to `-5.76%`**.
- **Annual & Regime Instability (`10CR` Base):** `M1` & `M2` had **only `1/5` positive calendar years (`2023` solely)** — `2022`, `2024`, `2025`, and `2026` were negative in `RR3_40` (`M2 2022 -0.197R, 2024 -0.039R, 2025 -0.157R, 2026 -0.098R`) and `MR5_10`! In `Bear` regimes (`^CRSLDX < SMA200`), `M1` was negative in all 3 exits (`-0.010R..-0.047R`), `M2` negative in `MR5`/`RR2` (`-0.049R/-0.034R`), and `M3` negative in `RR2`/`RR3` (`-0.017R/-0.041R`).
- **`>= ₹3 Cr` Secondary Liquidity Tier:** Slightly lower mean net returns on `MR5_10` (`M1 -0.103%`, `M2 -0.080%`, `M3 +0.162%`, cost burden `0.544%–0.555%`), failing `bh_q >= 0.746` across every row. `cd40` and `streak_start` sensitivities matched the negative/insignificant results.
- **Failed Entries & Quarantines (`10CR` Base):** Failed entries `3.5%–6.0%` (`GAP_CAP`: `432` M1, `302` M2, `268` M3; `UNAFFORDABLE`: `186`/`134`/`63`; `INVALID_R`: `16`/`4`/`4`; `STOP_GT_CAP`: `6` each; `MISSING/NON_EQ`: `3..17`); post-fill `CENSORED_PANEL_END`: `10–351`; CA/missing/non-EQ quarantined: `4–95`. MAE averaged `-3.9%` (`MR5`) to `-7.4%` (`RR3_40`), MFE `+3.1%` to `+11.8%`.

---

## 4. Matched-Control Inference, Multiple Testing & Complementarity

Full matched-control table: [`matched_control_comparison.csv`](../../results/research/external_mr_validation_2026_12/matched_control_comparison.csv); complementarity: [`complementarity_timing_overlap.csv`](../../results/research/external_mr_validation_2026_12/complementarity_timing_overlap.csv).

- **Same-Date Trend / Volatility / Liquidity Matched Controls (`10CR` Base):** Every strategy achieved `73.3%–84.9%` matching with tight covariate balance (`max|SMD| = 0.029–0.031 < 0.10`):
  - Standalone `bh_q` (9 primary tests vs 0): **`0.859–0.945`** (`0/9` significant; every `r_ci_lo` negative: `-0.023` to `-0.138`).
  - Paired control spreads (`diff_net_r`): Only `M1 MR5_10` (`+0.0239R`, `bh_q = 0.018`) and `M2 MR5_10` (`+0.0189R`, `bh_q = 0.027`) beat weak trend controls marginally — **yet both remained NET NEGATIVE (`-0.0218R` and `-0.0158R`!)**, failing absolute profitability! Meanwhile **`M2 RR3_40` (`-0.0125R`) and `M3 RR2/RR3` (`-0.0059R / -0.0045R`) trailed same-day matched controls!**
- **Descriptive Timing vs `TrendMomentumPIT` (`2022–2026`):** `51.0%–61.3%` of M1/M2/M3 triggers occur on `TrendMomentumPIT`-eligible stocks, though only **`3.3%–4.1%`** occur during active `TrendMomentumPIT` `Top-15` month-end slots (and `15.9%–23.6%` during `^CRSLDX` Bear regimes). While structurally distinct in pullback timing, none establishes a net positive trading edge over Indian delivery friction.

---

## 5. Companion Report Audit Corrections (`Section 6`)

All five interpretive clarifications required by Section 6 have also been directly amended into [`../repo_value_test_2026_12/FINDINGS.md`](../repo_value_test_2026_12/FINDINGS.md) (§§3, 4, 5, and new §9) without rerunning unrelated studies:
1. Current candidate-pool overlap (`20/20` inside `TrendMomentumPIT`’s `252`-stock pool) does **not** establish predictive ranking equivalence (`Jaccard = 0.143–0.290` vs `Top-20`).
2. Historical `2021–2026` NSE sector index results are descriptive statistics formed strictly before forward outcomes — **not** executable portfolio simulations.
3. Historical rankings were formed causally before attaching forward outcomes.
4. `PROSPECTIVE_DISCOVERY_SNAPSHOT_2026-12-04.json` freezes the champion's ranked pool and external Top-20 shortlists, **not** every external eligible universe, score, and missing-data log.
5. Cross-vendor NSE-vs-Yahoo fundamental checks verify unit/consistency anomalies and do **not** establish independent primary XBRL/filing-level accuracy.
