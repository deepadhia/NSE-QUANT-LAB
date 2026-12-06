# Track 3 Frozen Research Protocol — `RS_Line` Leading Price Highs (`L00–L02`)

- **Frozen Date:** `2026-12-05`
- **Status:** Frozen prior to any Phase 1–3 forward-outcome inspection (`eval_v2` infrastructure).
- **Canonical Panel & Benchmark:** `external/nse_archive/clean_panel_execution_v2.parquet` (`panel_sha256: d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`) + `^CRSLDX` (`stock_scanner.benchmark_ohlcv`, verified `100%` complete against `clean_panel_execution_v2` across all `5,163` exchange dates `2006-01-02` – `2026-10-30`, `0` missing in either direction; synthetic missing benchmark dates preserve gaps via authoritative `exchange_dates` without `sess_idx` compression).
- **Strict Separation Guard:** Keep `rs_line` (`stock_close / bench_close`) distinct from cross-sectional `RS_252` percentile rank (`rs_pct_252`), and never conflate an `RS_Line` 252d high with an absolute stock-price 252d high.

---

## 1. Phase 0 Data Hygiene & Causal Eligibility

- **Consistent Prices:** Uses retro-adjusted `close` for `rs_line = close / bench_close` and return/high calculations, and unadjusted nominal `raw_close >= ₹20.0` + nominal `turnover >= ₹3.0 Cr` / `₹10.0 Cr` (`adt50m`) for point-in-time tradeability.
- **Exact Benchmark-Session Alignment & Session Continuity:** Joins `^CRSLDX` by exact trading `date` (`how="left"`, indexed against canonical `exchange_dates` without `sess_idx` compression). **Never** forward-fills missing `bench_close` or missing symbol observations (`bench_close <= 0` or `NaN` renders `rs_line = NaN` and `base_elig = False`). Trailing `251`-prior-high and `252d` return windows require consecutive exchange sessions (`sess_idx - sess_idx.shift(251) == 251` and `sess_idx - sess_idx.shift(252) == 252`, excluding the `0.31%` `3Cr` / `0.13%` `10Cr` rows with intermediate missing stock sessions).
- **Unverified Corporate-Action Quarantine:** Quarantines any observation whose trailing `252` symbol bars contain an unverified `price_adjustment_factor` discontinuity (`eval_v2.compute_unverified_factor_flags(window=252)`, handling string `"False"` / nulls safely).
- **Identical Historical Eligibility (`MIN_HIST = 253`):**
  Every arm and control is restricted to identical eligible rows:
  `series == "EQ"`, `raw_close >= ₹20.0`, `hist_n >= 253` (ensuring `ret_252`, `prev_price_high_252`, and `prev_rs_line_high_252` span consecutive exchange sessions without lookahead), trailing `252`-bar CA verified, finite positive `volume`/`turnover`/`adt50m` (`>= ₹3.0 Cr` primary; `>= ₹10.0 Cr` robustness), exact `sess_idx` present, finite positive `bench_close`, and valid OHLC (`low <= open, close <= high`).

---

## 2. Phase 1 Causal Feature Definitions & Arms (`L00–L02`)

For each symbol at session `t` (strictly `[0..t]` data; prior-high thresholds exclude bar `t`):
- `rs_line[t] = close[t] / bench_close[t]`
- `prev_rs_line_high_252[t] = max(rs_line[t-251 : t-1])` (251 prior sessions, so exceeding it marks a strict `252`-session high at `t`)
- `prev_price_high_252[t] = max(close[t-251 : t-1])` (251 prior sessions; consistent adjusted-close basis matching `rs_line`)
- `is_rs_line_high_252[t] = base_elig[t] & (rs_line[t] > prev_rs_line_high_252[t])`
- `is_price_high_252[t] = base_elig[t] & (close[t] > prev_price_high_252[t])`
- `dist_52w_high_pct[t] = close[t] / prev_price_high_252[t] - 1.0` (exact causal proximity below/above prior 252d close high)
- `rs_pct_252[t]` = exact same-date cross-sectional percentile rank (`0..100`) of `ret_252` across active Broad-EQ stocks (`series == "EQ"`, `raw_close >= ₹10.0`, `hist_n >= 252`).

### Pre-Registered Hypothesis Arms (No Parameter Grid Search)
1. **`L01_RSLINE_LEAD` (Primary Hypothesis):** `is_rs_line_high_252 & (~is_price_high_252)` — `RS_Line` makes a new 252d high strictly *ahead* of an absolute closing-price 252d high (`dist_52w_high_pct <= 0`).
2. **`L01B_RSLINE_LEAD_UP` (Constructive Lead Isolation):** `L01_RSLINE_LEAD & (close > prev_close) & (ret_21 > 0)` — filters out falling-less-than-index defensive/low-beta RS-line highs during selloffs.
3. **`L02_SIMUL_BO` (Simultaneous RS + Price BO):** `is_rs_line_high_252 & is_price_high_252`.
4. **`L00_PRICE_BO` (All Price Breakouts Benchmark):** `is_price_high_252` (ordinary 252d closing breakout).
5. **`L00_PRICE_BO_ONLY` (Price-Only BO Without RS High):** `is_price_high_252 & (~is_rs_line_high_252)` (non-simultaneous breakout partition).

- **Deduplication (`filter-first`):** Deduplicate independently per `(symbol, arm)` on exact exchange session index `sess_idx` (`cooldown_bars = 40`, no cross-arm suppression).

---

## 3. Phase 2 Lead-Time Quality Specification

Evaluated on **every deduplicated `L01_RSLINE_LEAD` and `L01B_RSLINE_LEAD_UP` signal** over forward windows `W in (20, 40, 60, 126)` exchange sessions (`2022-01-01` – `2026-10-30`), explicitly separating censored signals from genuine non-conversions:

1. **Causal Breakout Reference Targets (`u in [sig_sess + 1 .. sig_sess + W]`):**
   - `conv_ref`: First valid `EQ`/verified session `u` where `close[u] > ref_price_high_252` (`prev_price_high_252` fixed at signal date `t`).
   - `conv_brk`: First valid `EQ`/verified session `u` where `close[u] > prev_price_high_252[u]` (true rolling 252d price breakout on bar `u`).
2. **Observability, Gap Continuity & Denominator Separation:**
   - Walk **every** exchange session `g in [sig_sess + 1 .. sig_sess + W]` explicitly. A missing intermediate stock session (`GAP_MISSING_SESSION`) invalidates exact first-occurrence lead times and full-window observability (a post-gap high is never reported as exact conversion timing).
   - Separate status fields govern (a) rolling breakout (`brk_status`, `brk_complete_n`), (b) fixed reference breakout (`ref_status`, `ref_complete_n`), (c) pre-breakout MAE (`mae_pre_brk_status`), and (d) full-window economic return, full-window MAE, and paired waiting return (`econ_status`, `mae_win_status`, `wait_status`, `econ_complete_n`). An observed rolling breakout at `u < W` NEVER overrides subsequent `CENSORED_UNVERIFIED_CA`, `CENSORED_NON_EQ`, `GAP_MISSING_SESSION`, or `CENSORED_RIGHT` censoring of full-window economic returns (`[sig_sess+1 .. sig_sess+W]`).
3. **Opportunity Cost vs Waiting for Price Breakout:** Evaluated strictly on `econ_status == WINDOW_COMPLETE` pairs, comparing `L01` at `t + 1` open vs waiting for confirmed `conv_brk` at `u + 1` open (`0%` return on genuine non-converters; breakout on final window bar `W` flagged `WAIT_NO_ENTRY_FINAL_BAR` with `0.0%` return inside `[1..W]`).

---

## 4. Phase 3 Objectives, Matching Coverage Rule, Overlays & Decision Gates

- **Horizons & Evaluation (`research/eval_v2`):** `(5, 10, 20, 40, 60, 126, 252, 504)` exchange sessions, `0.20%` one-way (`0.40%` RT) slippage, `non_eq_policy="quarantine"`, exact `ret_mature`, `ret_last_close`, `ret_write_off`, barriers, tail concentration (`ex-Top3`), early `2x` capture (`ext_low252_pct < 0.50`), and `TrendMomentumPIT`-missed `2x` capture.
- **Same-Date Matching & Generalizability Rule:**
  - Covariates: `["ret_21", "ret_63", "ret_252", "dist_52w_high_pct", "beta_252", "vol_63", "log_adt50m"]` (`bal_cols` adds `rs_pct_252`, `hist_n`).
  - Comparators:
    1. **`DATE_PROX_RAW_CAL` (Primary Balanced & `>=30%`-Coverage Comparator):** Same exact date, `k=5` NN using fixed `raw_calipers = {"dist_52w_high_pct": 0.012, "ret_21": 0.06, "ret_63": 0.12, "ret_252": 0.25, "beta_252": 0.30, "vol_63": 0.15, "log_adt50m": 0.60}` (pre-registered before any Phase 1–3 outcomes after pre-outcome audit proved pooled-SD z-calipers leave `dist_52w_high_pct` imbalanced at `SMD = 0.46–1.43`; achieves `31.1%–32.7%` coverage and `max|SMD| = 0.073–0.086` on `L01`/`L01B` across both `₹3 Cr` and `₹10 Cr`).
    2. `DATE_CALIPER_Z035` (`|dz|<=0.35`), `DATE_CALIPER_Z050` (`|dz|<=0.50`), `DATE_CALIPER_Z075` (`|dz|<=0.75`), and `DATE_RS3_PROX_MATCH` (exact date × `rs_t` × proximity-to-52w-high tertile).
  - **Generalizability Guard:** Matched subsets with **`coverage_pct < 30%`** are explicitly flagged **`LOW_COVERAGE_NOT_GENERALIZABLE`** even if `max|SMD| < 0.10`.
- **Production Rank Overlays (`50/50` blend inside identical native pools; weights frozen, never optimized):**
  - `A_TM_RSLINE` (`TrendMomentumPIT`): `0.5 * rank_pct(mom_6m) + 0.5 * rank_pct(rsline_overlay_score)`, where `rsline_overlay_score = 0.5 * max_10d(is_rs_line_high_252) + clip(rs_line / prev_rs_line_high_252 - 1.0, -0.25, 0.25)` (`-0.5` fallback if missing `rsline_overlay_score`, e.g. `hist_n = 226..252`), deterministic ties `["overlay_score", "mom_6m", "turnover_50d", symbol ASC]`.
  - `A_MIN_RSLINE` (`Minervini`): `0.5 * rank_pct(change_126) + 0.5 * rank_pct(rsline_overlay_score)`, deterministic ties `["overlay_score", "change_126", "turnover_50d", symbol ASC]`.
- **Four Separate Decision Verdicts (`ADVANCE` / `INCONCLUSIVE` / `CLOSED NO GO`):** Decided independently across (1) Short-Term Directional + Lead Actionability, (2) Multibagger Discovery (`126d–504d` remains `DESCRIPTIVE_ONLY` if blocks `< 15`), (3) `TrendMomentumPIT`-Missed Winners, and (4) Production Ranking Overlays. No fixed-R or `BacktestEngine` runs unless predictive-value gates pass.
