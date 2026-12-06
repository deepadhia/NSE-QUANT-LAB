# Learning Lab — Emerging Leadership & Relative-Strength Acceleration Research Protocol

**Status:** Frozen prior to inspecting any post-signal returns (`2026-12-03`).  
**Scope:** Isolated under `research/emerging_leadership_2026_12/` (`results/research/emerging_leadership_2026_12/`). Production files (`src/`, `scripts/`, `tests/`, MongoDB) are **read-only / untouched**. All VCP and technical-pattern tracks remain **permanently closed** (`NO GO`).

---

## 1. Phase 0 Audit Findings & Constraints

### 1.1 Data Panel & Survivorship Scope
- **Primary Canonical Panel (`CANONICAL_PANEL.json`):** `external/nse_archive/clean_panel_execution_v2.parquet` (`8,367,109` rows, `3,989` symbols, `2006-01-02` to `2026-10-30`, SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`).
- **Secondary Verification Check Panel:** `clean_panel_execution_v4_jsll.parquet` (SHA-256 `24af836b906c48c925d14db6984d21bf294760f69e3870e01327ed197c0f32af`), fixing SHARONBIO (2014-02-20) and JSLL (2025-06-12).
- **Quarantine Rule for Unverified Factor Transitions:** `clean_panel_execution_v2.parquet` contains `1,446` `price_adjustment_factor` transitions, of which `63` have `share_action_verified == False` (`61` remaining in `v4`, including `29` in `2020–2026`). Any `252`-bar trailing feature window `[t-251..t]` or forward trade holding across an unverified factor transition (`abs(factor[k]/factor[k-1] - 1) > 1e-6` and `not share_action_verified[k]`) is **quarantined**, never treated as a valid signal or clean gain.
- **Not Fully Survivorship-Free:** Although historical ended bhavcopy symbols are retained (`85` eventually ended from `2022`, `54` from `2023`, `35` from `2024`, `19` from `2025`), `docs/RESULTS_REGISTER.md` (§5) records `~333` once-liquid historical symbols missing from the Upstox DB. All mid-horizon ended symbols must report BOTH `last_close` and `write_off (-100%)` terminal bounds.
- **Excluded Circular Features:** No current MongoDB sector/industry classifications (`symbols` only stores `500` static `2025-11-08` industry rows), no current index constituents, and no future market-cap backfills. `2022–2026` is explicitly labeled **exploratory / previously inspected history**, never untouched OOS.

### 1.2 Duplication Avoidance Ledger (Prior Rejected / Exhausted Hypotheses NOT Repeated)
1. **Static Nifty 500 `RS55` Entry Filter on `TrendMomentumPIT` (`research/audit_2026-10/scripts/ab_rs55_filter.py`, R21–R23):** Already tested (`RS55 > 0`, `RS55 >= 20`, `RS55 >= 40`) and **NOT ADOPTED**.
2. **`HighRsAdrResearch` (`ret63 > 20% & adr20 > 4%`, `CLOSE_BELOW_SMA50` exit, `scripts/study_high_rs_adr.py`):** Already tested (`-11.4%` to `-27%` in `2025`, top-10 winner concentration `75–123%`).
3. **1-Month Reversal Skip `12-1` (`research/momentum_enhancements/`):** Already tested (`18.11%` vs `20.50%` CAGR) and **REJECTED**.
4. **Momentum Feature Overlays on `MOM_SIMPLE` (`phase1a_1/momentum_feature_overlays.csv`):** `M01 vol_surge >= 1.5x`, `M02 vol_dryup`, `M03 atr_comp`, `M04 dryup+surge`, `M05 range_comp`, `M06/M07 VCP` already failed to show BH-significant incremental 3x or 252d edge.
5. **Standalone `20/120-bar turnover ratio >= 1.5` (`MULTIBAGGER_ANATOMY_5Y_FINDINGS_2026-11-28.md`):** Already showed pooled lift faded to `1.06x` (`0.98x` in 2024, `1.19x` in 2025).
6. **`alpha_semivol_pit`, `fip_momentum_pit`, `pocket_pivot_pit`, `uptrend_pullback_mr` (`candidate_evaluation/`):** All already tested against `TrendMomentumPIT` and underperformed.

---

## 2. Phase 1 Causal Feature Definitions (Zero Lookahead)

### 2.1 Point-in-Time Eligibility Filter (Date `t`)
A bar `(symbol, t)` is eligible in the primary liquidity tier iff:
- `series == "EQ"`, `raw_close >= ₹10.0`, `hist_n >= 252` prior+current bars
- `adt50m >= ₹3.0 Cr` (`3e7`) (with separate pre-declared `>= ₹10.0 Cr` production tier slice — not parameter-tuned)
- **Zero unverified `price_adjustment_factor` transitions** in trailing `[t-251..t]` (`has_unverified_factor_252d == False`). Forward post-entry factor transitions are **never** used to alter historical signal eligibility; unresolved forward holds are separated strictly inside outcome scoring.

### 2.2 Broad-EQ Cross-Sectional Relative Strength (`RS_L`) & Mechanism Audit
- Phase 1 diagnostics showed that ranking only within `>= ₹3 Cr` drops `11.17%` of `63`-day deltas on **newcomers whose liquidity just expanded above ₹3 Cr**.
- Therefore, on each exchange date `t`, `RS_L(i, t)` (`0..100` percentile rank, higher = stronger) is computed cross-sectionally across all **active Broad-EQ** stocks (`series == "EQ"`, `raw_close >= ₹10`, `hist_n >= 252`, finite `ret_L`), reducing missing `ΔRS252_63` on newcomers to `3.08%` (`>= 3 Cr`) / `2.34%` (`>= 10 Cr`).
- `ΔRS252_21(i, t) = RS_252(i, t) - RS_252(i, sess_idx[t] - 21)`
- `ΔRS252_63(i, t) = RS_252(i, t) - RS_252(i, sess_idx[t] - 63)`
- Strictly exact `(symbol, sess_idx - k)` join on exchange session index; **never** forward-filled if absent on `sess_idx - k`.
- **Verified Subset Invariance (`2022–2026`, no outcomes):** `A03_RS_ACCEL_TO` (`45 <= RS_252 < 85`, `ΔRS252_21 >= 15`, `ret_21 > 0`, `TO_EXP >= 1.5`) is a strict subset of `A01_RS_ACCEL` (`A03_raw ⊆ A01_raw`, `dedup_syms(A03) ⊆ dedup_syms(A01)`): `1,207 <= 1,307` (`>= ₹3 Cr`) and `812 <= 894` (`>= ₹10 Cr`). Earlier `860` vs `872` scratch counts resulted from omitting `< 80` on the scratch turnover test line and are fixed via runtime subset assertions.
- **Verified Causal Mechanism Decomposition (`2022–2026`, no outcomes):** Cross-sectional churn noise is negligible (Broad-EQ vs balanced-cohort paired `ΔRS252_21` Spearman `r = 0.99972`, median `|diff| = 0.252` rank pts). However, `ΔRS252_21` correlates `+0.502` with `ret_21`, **`-0.545`** with trailing base dropoff `ret_21_lag252`, and `+0.781` with `(ret_21 - ret_21_lag252)`; `76.6%` of raw `A01` rows have `ret_21_lag252 < 0` and `12.0%` have `ret_21 < +5%`. Section 4 therefore includes `ret_21`/`ret_63` matched controls, equal-budget pure `ret_21` comparators, and a descriptive base-dropoff split.

### 2.3 Split-Invariant Nominal Turnover Expansion (`TO_EXP`)
- Uses NSE nominal traded value (`turnover`), which is invariant to splits/bonuses (`0.7%` median difference vs raw exchange VWAP).
- `TO_EXP(i, t) = median(turnover[t-19..t]) / median(turnover[t-125..t-20])` (strictly non-overlapping 20d recent vs prior 106d baseline; Spearman `rho = 0.307` with `mom_6m`, `0.177` with `ΔRS252_21`).

---

## 3. Exploratory Evaluation Window & Pre-Registered Hypotheses (`A00..A05`)

- **Warmup:** Panel loaded from `2020-06-01` (for `>= 252` bars & prior `126d`/`252d` features).
- **Phase 3–4 Signal Evaluation Window:** `2022-01-01` through `2026-10-30` (exploratory / already inspected era; do **not** run 2007–2026 multi-decade replay unless Phase 4–7 justify continuation).
- **Deduplication (`filter-first`):** Apply each arm's complete predicates *before* per-`(arm, symbol)` `63`-session exchange cooldown (`cooldown_bars = 63`).
- **Execution Pricing:** Day `t` close signal -> Day `t+1` open fill + `0.2%` one-way entry slippage, requiring `exec_ok` (`gap <= 10 cal days`, `raw_open > 0`, next `series == "EQ"`).
- **Regime Transparency:** Primary slices report **both** Regime-ON (`^CRSLDX >= SMA200` on signal date `t`) and Regime-ALL (unconstrained) separately.

### Hypothesis Matrix (`A00..A05` — Zero Threshold Grid Search)
1. **`A00_STATIC_RS` (Conventional Static Momentum Baseline):**
   `close > sma200` AND `RS_252 >= 75.0` AND `ret_126 > 0.0` (standard static high-RS uptrend leader).
2. **`A01_RS_ACCEL` (Pure RS-Rank Acceleration):**
   `close > sma200` AND `45.0 <= RS_252 < 85.0` AND `ΔRS252_21 >= 15.0` AND `ret_21 > 0.0` (isolates fast RS rank climb *before* static saturation, guarding against 252d base-effect artifacts via `ret_21 > 0`).
3. **`A02_RS_INFLECT` (Multi-Horizon RS Overtake / Slower Acceleration):**
   `close > sma200` AND `40.0 <= RS_252 < 85.0` AND `(RS_63 - RS_252) >= 20.0` AND `ΔRS252_63 >= 15.0` AND `ret_63 > 0.0` (short/medium leadership overtaking slow 1Y rank).
4. **`A03_RS_ACCEL_TO` (RS Acceleration + Turnover Expansion):**
   `A01_RS_ACCEL` AND `TO_EXP >= 1.5` (clean marginal falsification test `A03 - A01` for institutional turnover confirmation).
5. **`A04_TM_RANK_OVERLAY` (Production `TrendMomentumPITStrategy` Rank Overlay):**
   Preserves 100% of `TrendMomentumPITStrategy` (`src/nse_quant_lab/strategies/trend_momentum_pit.py`) eligibility (`>= ₹10 Cr`, `EQ`, `hist >= 226`, `close >= 1.03*ema100`, `supertrend_dir == 1`, `^CRSLDX >= SMA200`), rebalance schedule (weekly Friday decision -> next open), and daily `EMA100` exit/HoldFix rules. Changes **only** candidate ordering among qualifying stocks from `mom_6m` alone to equal-weight average percentile rank of `[mom_6m, ΔRS252_21, log(TO_EXP)]` inside the qualifying pool (candidates missing `ΔRS252_21` or `TO_EXP` receive median pool fill or fallback `0.0` bonus — zero silent row drop).
   - **Phase 4 Candidate-Rank Evaluation:** Compares top-`15` newly selected vs displaced qualifying candidates on actual weekly `TrendMomentumPITStrategy` decision dates (`2022–2026`).
6. **`A05_MINERVINI_RANK_OVERLAY` (Production `MinerviniStrategy` Rank Overlay):**
   Preserves 100% of `MinerviniStrategy` (`src/nse_quant_lab/strategies/minervini.py`) eligibility (`>= ₹10 Cr`, TT8, `RS_252 >= 70`), weekly schedule, and daily `SMA150` exit rules. Changes **only** candidate ordering among qualifying stocks from `change_126` alone to equal-weight average percentile rank of `[change_126, ΔRS252_21, log(TO_EXP)]`.

---

## 4. Horizons, Fair Comparisons, Signal Metrics & Statistical Gates

- **Horizons:**
  - **Short-term directional:** `5d`, `10d`, `20d`, `40d`, `60d` trading sessions (mean, median, bottom-decile `p10`, win rate, `MAE`, closing & high `MFE`, `+5% / +10% / +20%` close attainment, conservative ambiguity-safe upside-before-downside probabilities for `(+5%/-5%)`, `(+10%/-5%)`, `(+20%/-10%)`, and sessions to first `+10%` close).
  - **Long-term opportunity:** `126d (6M)`, `252d (12M)`, `504d (24M)` (mean `last_close` & `write_off`, median, `p10`, mature `2x` / `3x` / `5x` via causal trailing-5d median close & raw peak close, entry extension `close/sma200 - 1` & `close/low252 - 1`, signal precision, issuer recall of `2x/504d` winners, early capture `< 1.5x` off 252d low, and missed future winners census).
- **Equal-Selection-Budget Comparisons (`A00..A03` + Pure `ret_21` Control):** Across weekly Friday decision dates where arms have candidates, evaluate fixed top-`10` (when available) picks per arm vs an identically bounded pure recent-momentum control (`close > sma200`, `45 <= RS_252 < 85`, `ret_21 > 0`, ranked by `ret_21`).
- **Production Rank Budgets (`A04` & `A05`):** On exact production Friday decision dates (`>= ₹10 Cr` native eligibility preserved 100%), compare **top-5, top-10, and top-15** native vs overlay selections on forward returns, `2x` precision, distinct winner capture, `MAE`, and rank overlap.
- **Matched-Control Baseline (`A01..A03` vs `ELIG`):** Exact `signal_month` × stratum matching WITHOUT fallback on: `RS_252` quintile, `ret_21` quintile (21d momentum control), `ret_63` quintile (63d momentum control), and `mom_6m` quintile — reporting exact `coverage_pct`, `unique_controls`, and max control reuse (`>= 70%` coverage gate).
- **Uncertainty & Multiple Testing:** Both symbol-cluster and month-cluster bootstrap 95% CIs (`n_boot = 1000`, conservative envelope `[min_lo, max_hi]`, `max_p`) and Benjamini-Hochberg FDR `q`-values across the primary family. Also report effective sample size, date concentration (`top1` / `top5` dates), annual (`2022–2026`), and regime (`^CRSLDX >= SMA200` ON vs OFF) splits.
- **Scope Boundary:** Phase 3–4 produces **Decisions A–F** ONLY. Do **not** execute Phase 5 (`fixed_r_execution.py` / `EMA100` / `SMA150` portfolio simulations), 20-year replay, or threshold changes inside this step.
