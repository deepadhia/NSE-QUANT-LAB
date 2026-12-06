# Frozen Protocol — Stage 2 Combined Champion Improvement Research (`champion_stage2_2026_12`)

**Study ID:** `champion_stage2_2026_12`  
**Stage:** Stage 2 (Stage 1 Evidence Corrections + Track A Ranking Robustness + Track B Exit/Re-Entry Screen + Track C Vacant-Slot Diagnostic)  
**Frozen Date:** `2026-12-06` (Written strictly prior to running or inspecting any Stage 2 outcome tables)

---

## 1. Immutable Champion Baseline & Governance Boundaries

1. **Zero Production or `eval_v2` Mutation:** Do not modify any file in `src/`, `scripts/`, or `research/eval_v2/`. Do not query live MongoDB paper-trading accounts (read-only `stock_scanner.benchmark_ohlcv` `^CRSLDX` only).
2. **Stage Boundary:** Do NOT execute Stage 3 full challenger portfolio `BacktestEngine` replays. Complete Stage 2 diagnostics and recommend at most **3 isolated challengers** (or retain incumbent champion).
3. **Baseline Production Hashes Verified (`2026-12-06`):**
   - `src/nse_quant_lab/strategies/trend_momentum_pit.py`: `34a774635932866ee6465e0dff4ab0cdcac2d0bd62908c8b47a19dcf5cb55a5e`
   - `src/nse_quant_lab/indicators.py`: `45e6e3adda35f52f88c5f6d94c0f950d4de97cc4a197c6403ca53fce82e0bd69`
   - `src/nse_quant_lab/engine.py`: `ea1693995e8544c604ef7f064eb086d88d30ca446afa97592e6c3035a280f6c2`
   - `src/nse_quant_lab/config.py`: `dea9d2359289182cb1561c2d313ca67fd617627620a233cb3805a631308d7358`
   - `src/nse_quant_lab/execution.py`: `f1624f43c52650bd1f5237d8129ad99f3bc0fc091d6d0630f323b62e7cede537`
   - `src/nse_quant_lab/cost_model.py`: `cfc9e6906604e8038ae375af6f1a61346ef24361278d999687359ee6f1edbca4`
   - `src/nse_quant_lab/fees.py`: `dff0735e471d0af02aedb27190ea9d256d0cc8c0df52eead8be4fc03daf005c7`
   - `src/nse_quant_lab/price_basis.py`: `5e99e7e5922f17e1e9c12b8bbceb84a7783b01b78d32bd9e9dd24d7fc4d3c49e`
   - `src/nse_quant_lab/tax_india.py`: `129d3857cdd81af17ef39a7e37efbb044922a8fc14b31572170f124501eb4eb9`
   - `scripts/manage_strategy.py`: `d8dda1ca9c71ff1c13477fd628ca2833a4dcaf015f411c009e1d859405c48a7f`
4. **Canonical Panel & Prior Inspects Notice:**
   - Panel: `external/nse_archive/clean_panel_execution_v2.parquet` (SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`, `3,989` symbols `2006–2026`, `621` symbols ended pre-`2022`).
   - Discovery period: `2022-01-01` – `2026-10-30`.
   - Historical stability validation period: `2007-01-01` – `2021-12-31` (warmup from `2006-01-02`), segmented into `DEV_2007_2015` and `VAL_2016_2021`. Because prior studies (`~180` configs, `HoldFix`, `Arm 2`, `RS55`) inspected `2007–2026`, `2007–2021` is strictly labeled **`INSPECTED_HISTORICAL_VALIDATION`**, never genuinely untouched OOS.

---

## 2. Targeted Stage 1 Evidence Corrections (§4, No Re-Run of Stage 1 Simulations)

Reusing `results/research/champion_winner_attribution_2026_12/` ledgers, Track 3 `eval_v2` parquets, and `clean_panel_execution_v2.parquet`, output [`stage1_attribution_corrections.csv`](../../results/research/champion_stage2_2026_12/stage1_attribution_corrections.csv) + [`stage1_corrected_episode_ledger.csv.gz`](../../results/research/champion_stage2_2026_12/stage1_corrected_episode_ledger.csv.gz) + [`stage1_exit_reentry_per_trade.csv.gz`](../../results/research/champion_stage2_2026_12/stage1_exit_reentry_per_trade.csv.gz):

1. **§4A Corrected Mutually Exclusive Blocker Taxonomy (`528` Primary `252d 2x >= ₹10 Cr` Episodes):**
   - Separate pre-target participation (`en_s < first_target_sess`) from `P0_FILLED_AT_TARGET_OPEN` (`en_s == first_target_sess` ordered on `first_target_sess - 1`: `ATGL|539`, `BAJAJCON|1380`, `SOLARINDS|511`).
   - Decompose old `B5` (`414`) cleanly into:
     - `B5A_TOP15_NEW_ONLY_CROWDED_BY_HELD_OR_CAPACITY` (`ever_top15_new == True & ever_top15_overall == False`, unavailable because existing holdings occupied rank/slot capacity)
     - `B5B_NEVER_TOP15_ANY` (neither `tm_rank_overall <= 15` nor `tm_rank_new <= 15`)
     - Distinguish explicit unaffordable / cash / slot-full / gap / circuit blocks (`B1..B4`) cleanly using exact recorded `candidate_df` queue positions and `open_slots_before_buys` (`B10_UNRESOLVED_ATTRIBUTION` for any unmapped edge).
2. **§4B Episode-Horizon Return & Peak Separation (No Multi-Horizon Conflation):**
   For every participated episode (`P1..P3` and `P0`), compute separately on corporate-action-consistent basis (`adj_close / ref_factor`):
   - `en_s < first_target_sess` pre-target flag
   - `in_horizon_peak_mult`: peak touch strictly within `[en_s .. min(exit_s, horizon_end_sess)]`
   - `ep_terminal_ret_pct` + `ep_terminal_status` (`MTM_HELD_AT_HORIZON_END`, `REALIZED_EXITED_AT_OR_BEFORE_HORIZON`, `RIGHT_CENSORED_OR_MISSING_BAR`)
   - `full_trade_ret_pct` + `exited_beyond_horizon` flag
   - Unique FIFO trades (`74`), unique issuers (`61`), and exact non-double-counted deduplicated rupee P&L (`₹2,11,681.90` at `CAP_100K`).
3. **§4C Exchange-Session Post-Exit & Re-Entry Observability:**
   - Replace compressed stock-bar indexing with exact `exchange_dates` horizons `s_exit + {20, 60, 126, 252}`.
   - Report per-horizon counts of: `POS_FIRST_PASSAGE_1_5X` / `2_0X`, `OBS_COMPLETE_NON_EVENT`, and `UNOBSERVED_OR_CENSORED` (`RIGHT_CENSORED_NEAR_END`, `ENDED_SYMBOL_NO_FUTURE_BARS`, `MISSING_BAR_IN_PATH`). Never classify incomplete/ended post-exit data as negative avoidance.
   - Include still-open re-entries (`open_positions_end`, e.g., `LAURUSLABS`) in re-entry tracking. Label `GT_2X_ISSUER_TRADES` explicitly as `ISSUER_CONDITIONED_HINDSIGHT_ONLY`.
4. **§4D Daily Eligibility vs Scheduled Decision-Date Cadence:**
   - Compute exact daily `TrendMomentumPIT` indicator flags across `[base_sess - 21, first_target_sess)` for all `528` episodes: earliest daily `(eq & adt>=10Cr & px>=10 & hist>=226)` date, earliest daily full technical date (`+ 1.03*ema100 & supertrend==1`), earliest Bear-day qualification vs Bull-only scheduled date (`^CRSLDX >= SMA200`), and inter-schedule waiting sessions (`d_sched_bull - d_daily_tech`).
5. **§4E Provenance Archive:**
   - Record Stage 1 pre-run checklist hash (`5b2c03ef...`) vs final post-run checklist hash (`d6a31d43...`) alongside all verified `src/`/`scripts/` baseline hashes. Stage 1 result files remain untouched.

---

## 3. Track A — Static `RS252` & Alternative Momentum Robustness (§5)

### Frozen Definitions (Exact, No Additional Tuning/Blends)
- **`R0`**: Native `TrendMomentumPIT` `mom_6m` (`blended / vol_6m`, fallback `raw_mom_6m` if `vol_6m <= 0` or `NaN`, tie-break `adt50m` desc, `symbol` asc).
- **`R1`**: Exact native blended absolute momentum without vol normalization (`0.5 * raw_mom_6m + 0.5 * mom_12m.fillna(raw_mom_6m)`), same tie-break.
- **`R2`**: Cross-sectional `RS252` percentile (`0..100`) of `ret_252 = close / close.shift(252) - 1.0` across same-date `series == "EQ"` stocks (`hist_n >= 253` required; preserved `NaN` when `< 253`).

### Separate Evaluation Universes
- **`A1_BROAD_STATIC_RS_SMA200`**: `series == "EQ"`, `nominal_price >= ₹20`, `hist_n >= 253`, `close > sma200` (evaluated at **`>= ₹10 Cr` primary** and **`>= ₹3 Cr` descriptive robustness**) on Champion scheduled dates (`ALL_MONTH_ENDS` and `BULL_SCHED_DATES` when `^CRSLDX >= SMA200`).
- **`A2_TM_NATIVE_ELIG`**: Exact Champion Bull new-entry candidate pool (`>= ₹10 Cr`, `nominal_price >= ₹10`, `hist_n >= 226`, `close >= 1.03*ema100`, `supertrend_dir == 1`, `mom_6m.notna()`, `^CRSLDX >= SMA200`) on Champion Bull scheduled dates (`2022–2026` AND `2007–2021`).

### Strict Fairness & Robustness Metrics
- Intended budgets **`K = 5, 10, 15`** on identical dates, with rankings frozen prior to outcome attachment.
- Separate **`ALL_ELIGIBLE`** vs **`COMMON_VALID_SCORE`** (`R0 & R1 & R2` all finite) comparisons + missing score & missing outcome counts preserved.
- Report BOTH:
  - `filled_only` outcomes (two-sided `0.2%` slippage via `eval_v2` / `attach_exact_outcomes_v2`)
  - **`full_budget_cash_wo`** (strict equal budget slots `K * N_dates`: assigns `0.0%` return to BOTH failed executions AND unfilled `< K` budget slots when `< K` eligible candidates exist!)
  - Native `TRY_NEXT` fillability sensitivity separately labeled `EVAL_V2_FILLABILITY_SENSITIVITY` (never called native portfolio execution).
- Repeated vs **non-overlapping issuer deduplication** (`symbol` cooldown = `H` sessions), **equal-issuer-weighted** mean, **episode-deduplicated actionable `2x` (`252d`) / `3x` capture**, **Ex-Top-1 / Ex-Top-3 / Ex-Top-5 issuer sensitivity**, median, P10/P25 lower tail, skewness, `win_pct`, `MAE`, `MFE`, remaining upside, entry extension, and `dependence_aware_inference` (marking `504d` as `DESCRIPTIVE_ONLY`).
- **Historical `2007–2021` (`INSPECTED_HISTORICAL_VALIDATION`):** Identical metrics evaluated across `DEV_2007_2015`, `VAL_2016_2021`, and combined `2007–2021`, with explicit `252`-bar unverified CA quarantine and delisting / survival summary.

---

## 4. Track B — Isolated Exit Hysteresis & Re-Entry Screen (§6)

- **Sample:** All native `CAP_100K_bounded_write_off` entries in `2022–2026` (`205` positions) AND `2007–2021` (`BacktestEngine` native `CAP_100K_bounded_write_off` baseline entries on historical panel for `INSPECTED_HISTORICAL_VALIDATION`, strictly not a Stage 1 modification!).
- **Exit Arms (Consistent Daily + Monthly `HoldFix`, Same Original Entry Fills/Shares, Realistic Costs + `last_close`/`write_off` sensitivity for ended bars):**
  - **`E0_NATIVE`**: Daily close `< 1.00 * ema100` (monthly `HoldFix`: `close >= ema100 & series == "EQ"`). Verify `E0` matches Stage 1 replay `194` closed trades / `11` open positions to `1e-9`!
  - **`E1_TWO_CLOSE_EMA100`**: Daily exit iff `t - 1 >= entry_date` and BOTH `close_{t-1} < ema100_{t-1}` AND `close_t < ema100_t` (monthly `HoldFix` drops ONLY when `E1` triggers or `series != "EQ"`).
  - **`E2_THREE_PCT_EMA100`**: Daily exit iff `t >= entry_date` and `close_t < 0.97 * ema100_t` (monthly `HoldFix`: `close >= 0.97 * ema100 & series == "EQ"`).
- **Required Screen Output (`exit_hysteresis_comparison.csv`):** Paired `Δ Net PnL`, extra profit retained on `E0` winners vs loss amplification on failed trends, extra max drawdown incurred while held longer, delayed liquidation sessions, avoided whipsaw `%`, holding duration change, Top-1/Top-3/Top-5 concentration & **Ex-Top-3 / Ex-Top-5 robustness**, and weak-regime (`^CRSLDX < SMA200` & `2008`/`2011`/`2015–16`/`2022`/`2025`) drawdown behavior. Labeled explicitly `ISOLATED_EXIT_PATH_DIAGNOSTIC_NOT_PORTFOLIO_BACKTEST`.
- **Re-Entry Diagnostic (`reentry_opportunity_summary.csv`):** Measure `d_re_tech` (first post-exit day passing full entry filter + Bull regime), `d_re_sched` (next native decision date), rank at `d_re_sched`, cash/slots, actual/open re-entry, and forward `60d/126d/252d` return of accelerated `d_re_tech + 1` open vs native wait (`2022–2026` and `2007–2021`).

---

## 5. Track C — Vacant-Slot & Cash Redeployment Diagnostic (§7)

- Evaluates adding **ONE fixed weekly Bull Friday free-slot check** (`open_slots > 0 & ^CRSLDX >= SMA200`) onto **fixed historical Champion daily portfolio states** (`CAP_100K` and `CAP_50K` `2022–2026`, plus `CAP_100K` `2007–2021`) without selling held names, using leverage, fractional shares, or changing existing entries/regime gates.
- Explicitly decomposes daily portfolio cash into:
  1. `BEAR_REGIME_CASH` (`^CRSLDX < SMA200` — untouchable under R1)
  2. `BULL_VACANT_SLOT_CASH` (`open_positions < 15` & `cash >= max(1000, 0.25 * target_alloc)`)
  3. `BULL_RESIDUAL_OR_FULL_SLOT_CASH` (slots `== 15` or whole-share residual `< 0.25 * target_alloc`)
- **Anti-Double-Counting Execution Rule:** Within each inter-rebalance period `[d_sched_m, d_sched_{m+1})`, weekly Friday slot checks consume the available `(vacant_slots, vacant_cash)` budget without re-counting the same empty slot on consecutive Fridays; intended picks must clear `nominal_close <= max_alloc_px`, `limit_cap_pct = 2%`, upper-circuit checks, `cost_model` variable slippage, Dhan/NSE statutory fees, and **`₹14.75` sell DP charges** at both `₹1,00,000` and `₹50,000`. Trades run until `min(next EMA100 exit, next_month_end_overlap_bound or trade exit, eval_end)`. Labeled strictly **`CONDITIONAL_OPPORTUNITY_DIAGNOSTIC_NOT_COUNTERFACTUAL_BACKTEST`**.

---

## 6. Stage 2 Track Decision Gates (`challenger_decision_register.csv`)

Each track (`A`, `B`, `C`) receives an independent verdict (`GO`, `LIMITED GO`, `NO GO`, `DATA-BLOCKED`) using pre-committed multi-period robustness criteria:
- **Pass criteria for Stage 3 `GO`:**
  1. Meaningful net improvement over incumbent baseline (`R0` / `E0` / Monthly-Only) across `2022–2026` **AND** consistent direction across `2007–2021` (`DEV_2007_2015` / `VAL_2016_2021`) — never driven by one cycle;
  2. **Concentration survival:** Positive incremental gain persists **excluding Top-1 and Top-3 winning issuers**, with acceptable lower-tail/drawdown risk (`no >3 pp severe loss amplification without compensating broad win`);
  3. **Execution/Cost realism:** Edge survives variable slippage + statutory fees + `₹14.75` DP charges at target retail capital (`₹1,00,000`, and explicitly check `₹50,000` degradation).
- Maximum **3 isolated challengers** selected for Stage 3 portfolio validation.
