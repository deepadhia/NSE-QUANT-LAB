# Track 3 Phase 1–3 Findings — `RS_Line` Leading Price Highs (`2022–2026`)

**Status:** **`CLOSED NO GO`** independently across all four pre-registered objectives (`Short-Term Directional + Lead Actionability`, `Multibagger Discovery`, `Complementary Capture of TrendMomentumPIT-Missed Winners`, and `Production Ranking Overlays`). Per frozen [PROTOCOL.md](PROTOCOL.md) §4, no fixed-R simulations, parameter tuning, or `BacktestEngine` portfolio replays are executed.

---

## 1. Execution Provenance, Hash-Verified Infrastructure & Interpretation Boundaries

- **Command Executed:** `python research/rs_line_leadership_2026_12/run_phase1_study.py --no-reuse` (`elapsed_sec = 3228.95`, exit `0`).
- **Inputs & Sample:** Canonical panel `clean_panel_execution_v2.parquet` (`3,448` total symbols; `1,596` liquid `>= ₹3 Cr` symbols evaluated on exact `2022-01-01` – `2026-10-30` NSE/CRSLDX sessions; `MIN_HIST = 253`, unverified-CA 252-bar quarantine, `non_eq_policy="quarantine"`, two-sided `0.20%` per-side slippage).
- **Manifest Hashes ([manifest.json](../../results/research/rs_line_leadership_2026_12/phase1_2022_2026/manifest.json)):**
  - `panel_sha256`: `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`
  - `features_sha256`: `b29b73979135519406da5f3b9954134d7041d6f193689c69fd28e04b1bf588b0`
  - `protocol_sha256`: `677937a8d38e5a1dcb6910fc5f79a11c11f95236702ccef57be0c434d9abadcd`
  - `lead_time_sha256`: `5cd1bc1b642618d28c91c437773dbb8ba7d2c29434d28154dbc4e425240d5383`
  - `multibagger_sha256`: `4685f015e28ab270d036ff381dc898603870cb76442efc03b79029a45f0b286f` (with post-fix per-row actionable predicate)
  - `selection_sha256`: `1ea8fab55cddfcaa0d53bbb60b9aa8d4fcf7d191deb502eab9ecdc201c5ca52a` (`FAILED_INTENDED_FILLS_ONLY_NOT_UNUSED_BUDGET_SLOTS`)
- **Explicit Interpretation Boundaries:**
  1. `mean_cash_wo_*` in `equal_budget_weekly.csv` charges `0%` only to **failed intended fills** among selected names and does **not** assign cash to unfilled `< K` budget slots when a Friday has fewer than `K=10` signals (full-budget `K=10` and strict equal-count comparisons are deferred to the queued Static RS252 robustness study).
  2. Episode capture strictly separates **broad eligibility overlap**, **pre-target eligibility**, **own-entry actionable pre-target doubling**, and **stateless vs real portfolio realization** (`CANDIDATE_RANKING_DIAGNOSTIC_ONLY_STATELESS_HOLDINGS`).

---

## 2. Phase 2 Lead-Time Quality (`lead_time_summary.csv`)

Evaluated across `2,967` `L01_RSLINE_LEAD` (`1,073` issuers) and `2,520` `L01B_RSLINE_LEAD_UP` (`1,021` issuers) signals at `>= ₹3 Cr`, and `2,221` / `1,889` signals at `>= ₹10 Cr`, strictly separating censoring (`RIGHT`, `NON_EQ`, `UNVERIFIED_CA`, `GAP_MISSING_SESSION`, `ENDED`) from `WINDOW_COMPLETE` denominators:

| Tier & Arm | Window | Complete (`brk` / `econ`) | Conv `brk` (`excl ended` / `incl ended`) | Non-Conv Rate (`mean alerts/iss`) | Med Lead (IQR) Days | Conv Pre-BO MAE | Non-Conv Window MAE | Early `L01` Return | Wait-for-BO Return | Early - Wait Diff |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`3Cr` `L01`** | `20d` | `2,914 / 2,859` | `75.60%` / `75.57%` | `24.40%` (`1.41`) | `2.0` (`1–6`) | `-3.43%` | `-14.59%` | `+1.179%` | `+0.246%` | **`+0.933 pp`** |
| **`3Cr` `L01`** | `60d` | `2,849 / 2,592` | `87.29%` / `87.26%` | `12.71%` (`1.19`) | `3.0` (`1–9`) | `-4.46%` | `-25.02%` | `+4.895%` | `+3.057%` | **`+1.838 pp`** |
| **`3Cr` `L01`** | `126d` | `2,831 / 2,298` | `92.19%` / `92.16%` | `7.81%` (`1.09`) | `3.0` (`1–11`) | `-5.24%` | `-32.98%` | `+11.307%` | `+8.694%` | **`+2.613 pp`** |
| **`10Cr` `L01`** | `20d` | `2,185 / 2,148` | `76.02%` / `76.02%` | `23.98%` (`1.40`) | `2.0` (`1–6`) | `-3.34%` | `-13.83%` | `+1.370%` | `+0.350%` | **`+1.020 pp`** |
| **`10Cr` `L01`** | `60d` | `2,135 / 1,949` | `87.82%` / `87.82%` | `12.18%` (`1.19`) | `3.0` (`1–9`) | `-4.31%` | `-23.95%` | `+4.816%` | `+2.912%` | **`+1.905 pp`** |
| **`10Cr` `L01`** | `126d` | `2,120 / 1,730` | `92.69%` / `92.69%` | `7.31%` (`1.09`) | `3.0` (`1–11`) | `-5.01%` | `-32.19%` | `+11.431%` | `+8.771%` | **`+2.660 pp`** |
| **`10Cr` `L01B`** | `60d` | `1,804 / 1,639` | `87.80%` / `87.80%` | `12.20%` (`1.14`) | `3.0` (`1–10`) | `-4.40%` | `-24.57%` | `+4.829%` | `+3.019%` | **`+1.809 pp`** |
| **`10Cr` `L01B`** | `126d` | `1,793 / 1,459` | `92.86%` / `92.86%` | `7.14%` (`1.06`) | `3.0` (`1–11`) | `-5.17%` | `-33.08%` | `+11.262%` | `+8.622%` | **`+2.640 pp`** |

- **Interpretation:** `L01`/`L01B` convert to ordinary 252d breakouts rapidly (`75.5%–76.0%` within `20d`, median `2–3` sessions, `~92%` by `126d`). Fixed-reference `conv_ref_rate_wc_pct` is nearly identical (`75.46%–92.86%`). Genuine non-converters (`7%–24%`) suffer deep drawdowns (`-14%` to `-33%` MAE). Paired early entry beats waiting for the price breakout by `+0.84` to `+2.66 pp` solely because waiting misses ~2–3 days and sits in `0%` cash on non-converters — **which does not imply incremental alpha over non-RS-high stocks at identical proximity and RS.**

---

## 3. Objective-by-Objective Evaluation & Frozen Decision Verdicts

### Objective 1 — Short-Term Directional Value (`5d–60d`): **`CLOSED NO GO`**
- **Standalone (`standalone_summary.csv`):**
  - On `>= ₹3 Cr`, `L01` `20d` excess reaches `+0.719%` (`bh_q_wo_dep = 0.085`), `40d` `+0.962%` (`q = 0.114`), `60d` `+1.264%` (`p = 0.111`, `q = 0.163`); `L01B` fails BH across all short horizons (`min q = 0.114`).
  - On `>= ₹10 Cr`, `L01` `10d / 20d / 40d` reach `+0.579% / +0.750% / +1.172%` (`q = 0.069 / 0.069 / 0.038`), then fade at **`60d`** (`+1.096%`, `p = 0.166`, `q = 0.218`, `ex_top3 = +0.812%`, `up10_dn5_60d = 30.63%`, `up5_dn5_20d = 39.31%`); `L01B` fails all `5d–60d` horizons at `10Cr` (`min q = 0.102`).
  - Ordinary price breakout benchmark `L00_PRICE_BO` matches or exceeds `L01`/`L01B` on `40d/60d` (`3Cr`: `q = 0.033/0.033`; `10Cr`: `40d q = 0.038`, `60d q = 0.069`).
- **Causal Matched-Control Test (`matched_comparisons.csv`, `600` total rows):**
  - **Only the pre-registered primary comparator `DATE_PROX_RAW_CAL` passes both covariate balance (`max|SMD| < 0.10`) and coverage (`>= 30%`) on `L01` / `L01B`** (`60` balanced rows total; `0 / 60` survive `BH q < 0.10`):
    - **`10Cr` `DATE_PROX_RAW_CAL` (`L01`: `31.16%` cov, `ESS = 837.98`, `max|SMD| = 0.086`; `L01B`: `32.45%` cov, `ESS = 746.27`, `max|SMD| = 0.077`):**
      - `L01` write-off spread: `5d = +0.003% (p=0.9995, q=0.9995)`, `20d = -0.016% (p=0.9705, q=0.9995)`, **`60d = -0.651% (p=0.4468, q=0.9995)`** (`ret_mature_60d = -1.007%`, `p=0.2329`; `post_attrition_max_abs_smd = 0.104`).
      - `L01B` write-off spread: `5d = -0.244% (p=0.4368)`, `20d = -0.356% (p=0.4898)`, `60d = +0.677% (p=0.5047, q=0.9995; ret_mature_60d = +0.216% p=0.8246)`.
    - **`3Cr` `DATE_PROX_RAW_CAL` (`L01`: `31.51%`, `ESS = 1144.06`, `max|SMD| = 0.074`; `L01B`: `32.86%`, `ESS = 1031.63`, `max|SMD| = 0.073`):**
      - `L01`: `5d = +0.083% (p=0.782)`, `20d = +0.074% (p=0.894)`, `60d = +0.456% (p=0.636, q=0.9195)`.
      - `L01B`: `5d = -0.120% (p=0.684)`, `20d = +0.311% (p=0.582)`, `60d = +2.475%` write-off (`p=0.008`, **`bh_q = 0.288` FAILS BH**, `ret_mature_60d = +1.525% p=0.067`, fails at `10Cr`).
  - Across the entire `600`-row matched suite, the only `BH q < 0.10` cells (`6` rows) were **negative** (`-0.420% / -0.469% 5d`, `q = 0.012`) on `L02_SIMUL_BO` under imbalanced `DATE_RS3_PROX_MATCH` (`max|SMD| = 2.08–2.14`).
- **Conclusion:** At equal date, liquidity, volatility, beta, momentum, RS, and distance to 52-week high, `RS_Line` reaching a new high ahead of price contributes **zero statistically reliable directional edge**.

### Objective 2 — Early Multibagger Discovery (`126d–504d`): **`CLOSED NO GO`**
- `252d` and `504d` cluster inference (`6` and `4` horizon blocks `< 15`) is strictly **`DESCRIPTIVE_ONLY`**.
- `10Cr` `DATE_PROX_RAW_CAL` descriptive `252d` matched spreads are **`-0.386%` (`L01`)** and **`+0.435%` (`L01B`)**.
- **Weekly Capped-Budget (`K <= 10`, Common Fridays, failed-intended-fill adjusted only):**
  - `3Cr` (`188` common Fridays): `L01` `252d = 26.103%` (`13.22% touch_2x`), `L01B` `25.515%` (`13.28%`), `L00` `26.482%` (`15.37%`) vs **`CTRL_STATIC_RS252 35.543%` (`24.65%`)**.
  - `10Cr` (`170` common Fridays): `L01` `24.628%` (`12.07%`), `L01B` `24.069%` (`12.11%`), `L00` `26.134%` (`15.53%`) vs **`CTRL_STATIC_RS252 40.802%` (`26.34%`)** and **`CTRL_RECENT_RET21 33.915%` (`19.33%`)**.
- **Actionable Pre-Target Episode Capture (`multibagger_and_missed_tm_capture.csv`, `0` unresolved target-time rows):**
  - At `10Cr 252d` (`528` episodes): `L01` captures **`60` (`11.36%`)**, `L01B` **`53` (`10.04%`)** vs `L00` **`120` (`22.73%`)**, `L02` **`108` (`20.45%`)**, and `TM_ELIG_POOL` **`183` (`34.66%`)**.
  - Early pre-target `2x` capture (`ext_low252_pct < 0.50`) at `252d` is virtually non-existent: **`2` / `528` (`0.38%`)** at `10Cr` (`4`–`5` / `848` = `0.47%–0.59%` at `3Cr`). Even on `504d` (`744` `10Cr` episodes), `L01` captures `27.55%` vs `L00` `48.79%` and `TM_ELIG_POOL` `61.16%`.

### Objective 3 — Complementary Capture of `TrendMomentumPIT`-Missed Winners: **`CLOSED NO GO`**
- Separating capture layers cleanly on `10Cr 252d` (`528` episodes):
  - `TM_ELIG_POOL` broad overlap `313` (`59.28%`) -> actionable pre-target **`183` (`34.66%`)** (`345` missed).
  - `TM_TOP15` broad overlap `52` (`9.85%`) -> actionable pre-target **`33` (`6.25%`)** (`495` missed; legacy broad overlap missed `373`).
- On the **`495` `TM_TOP15`-missed `10Cr 252d` episodes**: `L01` captures only **`42` (`8.48%`)** and `L01B` **`36` (`7.27%`)**, both underperforming ordinary breakout **`L00_PRICE_BO` (`92`, `18.59%`)** and **`L02_SIMUL_BO` (`84`, `16.97%`)**.
- On the **`345` `TM_ELIG_POOL`-missed `10Cr 252d` episodes**: `L01` captures **`5` (`1.45%`)** and `L01B` **`4` (`1.16%`)**, adding near-zero discovery beyond `TrendMomentumPIT`'s existing candidate pool.

### Objective 4 — Production Candidate-Ranking Overlays (`overlay_summary.csv`, `overlay_deltas.csv`): **`CLOSED NO GO`**
- Scope: `CANDIDATE_RANKING_DIAGNOSTIC_ONLY_STATELESS_HOLDINGS` across `60` monthly `2022–2026` dates (`A_TM_RSLINE` avg pool `233.4`; `A_MIN_RSLINE` avg pool `114.8`).
- **`0` valid positive deltas** (`p < 0.05`) across all `96` comparison rows (`20d`, `60d`, `126d`, `252d`, `K=5/10/15`, all 3 comparison modes):
  - **`A_TM_RSLINE`:** `K=5` degrades `-1.242 pp` (`20d`), `-1.779 pp` (`60d`), **`-17.563 pp` (`252d` descriptive)**; `K=10` `60d +0.710 pp (p=0.515)` / `252d +0.596 pp`; **`K=15`** degrades `-0.408 pp` (`20d`, `p=0.441`), `-0.449 pp` (`60d`, `p=0.585`), `-1.899 pp` (`252d`, `26.94% -> 24.25%`).
  - **`A_MIN_RSLINE`:** `K=5` `-0.845 pp` (`20d`), `-0.307 pp` (`60d`), `-9.549 pp` (`252d`); `K=10` `-0.564 pp` (`20d`), `-0.110 pp` (`60d`), `-4.280 pp` (`252d`); `K=15` `-0.119 pp` (`20d`), `+0.635 pp` (`60d`, `p=0.450`), `-3.193 pp` (`252d`).

---

## 4. Final Track 3 Decision

- **Verdict:** **`CLOSED NO GO`** across all four pre-registered objectives (`L01`, `L01B`, `L02`, `A_TM_RSLINE`, `A_MIN_RSLINE`).
- **Next Action:** Do not tune `RS_Line` thresholds or run `fixed_r_execution` / portfolio backtests on Track 3. Stop and await approval before starting **Track 4 (`Market Breadth & Cycle Conditioning`)** or the queued **Candidate-to-Portfolio Winner Capture Attribution** and **Static `RS252` Robustness** studies.
