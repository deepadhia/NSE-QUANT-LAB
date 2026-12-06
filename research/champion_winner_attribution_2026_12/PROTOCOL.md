# Stage 1 Frozen Protocol — Champion `TrendMomentumPIT` Winner-Capture Attribution

**Study ID:** `champion_winner_attribution_2026_12`  
**Stage:** Stage 1 (Diagnostic Attribution Only — Read-Only Relative to Production `src/` & `scripts/`)  
**Champion Baseline:** `TrendMomentumPITStrategy` (`src/nse_quant_lab/strategies/trend_momentum_pit.py`)  
**Frozen Date:** `2026-12-06`

---

## 1. Governing Rules & Scope Restrictions

1. **Zero Production Mutation:** Do not modify any file under `src/`, `scripts/`, or `research/eval_v2/`. Do not query live MongoDB paper-trading accounts (`strategies`, `orders`, `positions`, `trades`, `daily_nav`); only read-only market benchmark `^CRSLDX` from `stock_scanner.benchmark_ohlcv` is permitted.
2. **Stage 1 Only:** This protocol covers failure/bottleneck attribution and causal ranking diagnostics only. No parameter sweeps, indicator threshold optimization, or challenger portfolio grid searches may be run.
3. **Evaluation Period & Panel:**
   - Panel: `external/nse_archive/clean_panel_execution_v2.parquet` (expected SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`)
   - Indicator Warmup Start: `2020-06-01` (provides `>= 390` sessions prior to `2022-01-03`, satisfying both `MIN_HISTORY = 226` and `mom_12m = 252`)
   - Evaluation Window: `2022-01-01` to `2026-10-30` (`2022-01-03` .. `2026-10-30` exchange sessions)
   - No external capital injections (`cashflows = 0.0`).
   - Prior historical feasibility note (`2006–2021`): `clean_panel_execution_v2.parquet` spans `2006–2026` (`^CRSLDX` spans `1995–2026`), so 2022–2026 Stage 1 serves as the primary exploratory attribution sample aligned to existing `eval_v2` episode ledgers; pre-2022 windows are reserved cleanly for out-of-sample checks in later stages if warranted.

---

## 2. Exact Champion Simulation Specification (`BacktestEngine`)

Two exact historical portfolio replays are executed directly through production `BacktestEngine` + `TrendMomentumPITStrategy`:

| Setting | Primary Run (`CAP_100K`) | Capital Sensitivity Run (`CAP_50K`) | Production Parity Source |
| :--- | :--- | :--- | :--- |
| `initial_capital` | `₹1,00,000.00` | `₹50,000.00` | Protocol requirement |
| `portfolio_size` / `max_open_positions` | `15` / `15` | `15` / `15` | `scripts/manage_strategy.py`, `impulse_consolidation_2026_12` |
| `rebalance_hold_rank_buffer` | `1500` (`100 * 15`, no rank drop) | `1500` | `trend_momentum_pit.py`, `manage_strategy.py` |
| `execution_approach` | `"APPROACH_3"` (`max_alloc_px`, `TRY_NEXT`, `T+2` catch-up) | `"APPROACH_3"` | `config.py`, `engine.py` |
| `unaffordable_policy` | `"TRY_NEXT"` | `"TRY_NEXT"` | `manage_strategy.py`, `engine.py` |
| `limit_cap_pct` / `fees_buffer_pct` | `0.02` / `0.0020` | `0.02` / `0.0020` | `config.py` |
| `max_volume_participation_pct` | `0.10` | `0.10` | `config.py` |
| `slippage_pct` (engine buffer baseline) | `0.0010` (note `max(slippage_pct, 0.0025) == 0.0025` in `buffer_div`; fills use `cost_model.slippage_fraction`) | `0.0010` | `config.py`, `engine.py` |
| `min_turnover_50d` / `min_price` | `0.0` / `0.0` (delegated cleanly to strategy's `MIN_ADT=1e8`, `MIN_PRICE=10.0`) | `0.0` / `0.0` | `config.py`, `impulse_consolidation_2026_12` |
| `enforce_pit_universe` / `pit_top_n_liquidity` | `False` / `0` (`BacktestEngine` does not apply external PIT override) | `False` / `0` | Verified in `engine.py` |
| `deduct_annual_tax` / `tax_model` | `True` / `"india_fy"` | `True` / `"india_fy"` | `config.py`, `tax_india.py` |
| `brokerage_per_order` / `dp_charge_sell` | `₹0.00` / `₹14.75` | `₹0.00` / `₹14.75` | `config.py`, `fees.py` |

### Strict vs Bounded Accounting Policy Sequence
- Each capital run first attempts `strict` (`missing_held_bar_policy="strict"`, `fractional_entitlement_policy="strict"`, `unverified_share_action_policy="strict"`).
- Any strict blocker exception (expected: `FRACTIONAL_ENTITLEMENT_UNRESOLVED: JBMA on 2022-02-21`, as established in `impulse_consolidation_2026_12`) is logged verbatim.
- Both `bounded_write_off` and `bounded_last_close` sensitivity runs (both using `fractional_entitlement_policy="floor_no_cash"` and `unverified_share_action_policy="ignore"`) are executed and reconciled (`max_nav_eq_err < 1e-2`, `cash_recon_err < 1e-2`).
- **`CAP_100K_bounded_write_off`** is the conservative Primary Attribution Baseline; **`CAP_100K_bounded_last_close`** quantifies boundary/delisting uncertainty; **`CAP_50K_bounded_write_off`** (plus `last_close`) quantifies small-capital impact.

### Bit-for-Bit Parity Gate
- Our read-only attribution inspector replays the decision & execution trace while logging full candidate pools, ranks, slot capacities, `max_alloc_px`, and exact skip/deferral reasons.
- It MUST match untouched `BacktestEngine(config, TrendMomentumPITStrategy).run(...)` **1-for-1** on:
  - Total orders, exact `order_ledger` rows (`symbol, date, action, shares, status`)
  - Total fills, exact `execution_ledger` rows (`fill_price, gross_val, net_cash, fees, slippage` within `1e-9`)
  - Total closed trades (`symbol, entry_date, exit_date, shares, net_pnl, exit_reason` within `1e-9`)
  - Daily `cash`, `holdings_val`, `tax_payable`, and `nav` across every session within `1e-9`.

---

## 3. Authoritative Multibagger Ground Truth & Cross-Track Reconciliation

1. **Primary Ground Truth (`>= ₹10 Cr`, `252d 2.0x`):**
   - Source: Hash-verified Track 3 `eval_v2` outputs (`results/research/rs_line_leadership_2026_12/phase1_2022_2026/_prepared/feat_all.parquet` + `out_win.parquet`) using `research/eval_v2/multibagger.extract_multibagger_episodes_v2(..., target_mult=2.0, horizon=252, min_spacing_sessions=252)` on `base_elig == True & adt50m >= 1.0e8`.
   - Known benchmark denominator: **`528` episodes across `391` unique issuers**.
2. **Track 2 (`v2`) vs Track 3 (`eval_v2`) Reconciliation Rule:**
   - Reconcile explicitly why Track 2 reported **`182 / 528`** actionable `TM_ELIG_POOL` captures (`33 / 528` Top-15) while Track 3 reported **`183 / 528`** (`33 / 528` Top-15), AND contrast both with pre-remediation legacy broad-overlap citations (`4` missed pool / `376` missed Top-15 vs post-remediation `legacy_broad_tm_missed_pool = 2` / `373`).
   - Also audit the boundary difference between `eval_v2` research eligibility (`raw_close >= ₹20`, `MIN_HIST=253`, `252d` unverified CA quarantine) and native champion eligibility (`nominal_price >= ₹10`, `MIN_HISTORY=226`, no `252d` unverified CA block).
3. **Secondary Descriptive Ground Truth (Zero Redundant Heavy Recomputation):**
   - Extracted directly from cached Track 3 `out_win.parquet` at `>= ₹10 Cr`:
     - `252d 3.0x` (`120` episodes, `112` issuers)
     - `504d 2.0x` (`744` episodes, `455` issuers)
     - `504d 3.0x` (`289` episodes, `211` issuers)
     - `504d 5.0x` (`68` episodes, `57` issuers)

---

## 4. Opportunity Funnel & Mutually Exclusive Primary Blocker Taxonomy

For every `252d 2x` episode `(symbol, base_sess)` with pre-target signal/decision window `[max(eval_start_sess, base_sess - 21), first_target_sess)`:
Note that signals evaluated at `d_dec` (`sess_idx`) fill at `d_dec + 1` open (`sess_idx + 1`), so `sess_idx < first_target_sess` is strictly pre-target.

### Cumulative Funnel Stages (`opportunity_capture_funnel.csv`)
1. `F0_GT_EPISODES`: All `528` `252d 2x` episodes (`>= ₹10 Cr`).
2. `F1_SCHEDULED_DATE_IN_PRE_TARGET`: At least one scheduled champion decision date (`month_end` or `Arm 2` bull-transition) falls inside `[base_sess - 21, first_target_sess)`. *(T+2 catch-up dates are tracked separately as portfolio-execution events).*
3. `F2_BULL_REGIME_PRE_TARGET`: At least one pre-target scheduled decision date has Bull regime (`^CRSLDX >= SMA200`).
4. `F3_CHAMPION_ELIGIBLE_OR_HELD_PRE_TARGET`: Either stock is already held entering the window OR stock passes `TrendMomentumPIT` entry filter on at least one Bull pre-target decision date. *(Report both `F3a_NEW_ELIGIBLE` and `F3b_ALREADY_HELD_OR_ELIGIBLE`)*
5. `F4_OWN_ACTIONABLE_DOUBLING`: Champion eligible candidate satisfies `eval_v2` actionable rule (`exec_ok == True`, mature, `touch_2x_252d == 1.0`, `own_first_target_sess < horizon_end_sess`).
6. `F5_TOP15_OVERALL_PRE_TARGET`: Stock reaches champion rank `<= 15` (among all selected new + held) on at least one Bull pre-target date OR was already held.
7. `F6_ALLOCATED_FOR_BUY_OR_HELD`: Under exact replay (`CAP_100K` / `CAP_50K`), portfolio either already held the stock entering the window OR had an open slot (`< 15`), sufficient cash, passed `TRY_NEXT` `nominal_price <= max_alloc_px`, and generated a `BUY` order pre-target (incl. `T+2` catch-up).
8. `F7_FILLED_PRE_TARGET`: Actual `BUY` execution completed before `first_target_date` (or already held entering window).
9. `F8_REALIZED_OR_OPEN_2X_CAPTURE`: Portfolio position associated with the episode achieved `>= +100%` (`>= 2.0x` MTM/closed gain from its fill price, or realized `>= +100%`).

### Mutually Exclusive Primary Lifecycle & Blocker Assignment (`blocker_summary.csv`, Sums Strictly to `F0 = 528`)
Every episode is assigned ONE deterministic primary bucket (`CAP_100K` primary; also computed for `CAP_50K`):

**Group A — Portfolio Participated Pre-Target (`F7 == True`):**
- `P1_CAPTURED_2X_PLUS`: Entered pre-target (or held entering) and achieved `>= +100%` (`2.0x+`) from portfolio fill price (realized or still open at end).
- `P2_EXITED_EARLY_PROFITABLE`: Entered pre-target (or held entering), exited before `2x` via `EMA100`/missing-bar/end with positive trade return (`> 0%` and `< 100%`).
- `P3_STOPPED_OUT_LOSS_OR_FLAT`: Entered pre-target (or held entering), exited via `EMA100` with `<= 0%` trade return before reaching `2x`.

**Group B — Missed Pre-Target Entry (`F7 == False`, Classified by Highest Funnel Stage Reached Before Failure):**
- `B1_EXEC_GAP_OR_CIRCUIT_SKIP`: Allocated an order on a pre-target decision/catch-up date, skipped due to `open > 1.02 * ref_close` (`GAP_OVER_2PCT`) or `UPPER_CIRCUIT`.
- `B2_EXEC_UNAFFORDABLE_PRICE`: Reached Top-`open_slots` queue with open slot & cash available on a pre-target Bull date, skipped strictly because `nominal_price > max_alloc_px` (`TRY_NEXT` small-capital share price barrier) or `shares_submitted == 0`.
- `B3_PORTFOLIO_SLOTS_FULL`: Reached `rank <= 15` (and was not price-blocked if slots were open), blocked because all `15` portfolio slots were already occupied (`open_slots == 0`) or higher-priority held/ranked names consumed remaining free slots!
- `B4_CASH_EXHAUSTED_OR_SUBMIN`: Reached unheld queue with `open_slots > 0`, blocked by `cash < ₹1,000` or `alloc < 0.25 * target_alloc`.
- `B5_RANKED_OUTSIDE_TOP15`: Passed champion entry filter on at least one Bull pre-target scheduled date, but NEVER ranked `<= 15` (best rank `>= 16`).
- `B6_TECHNICAL_FILTER_FAIL`: Stock was liquid (`adt50m >= 1e8`), `series==EQ`, `nominal_price >= 10`, `hist_n >= 226` on at least one Bull pre-target date, but failed `close >= 1.03 * ema100` and/or `supertrend_dir == 1` on ALL of them (decompose exact sub-reason: `EMA100_ONLY`, `SUPERTREND_ONLY`, `BOTH`).
- `B7_UNIVERSE_LIQ_PRICE_HIST_FAIL`: Existed on a Bull pre-target scheduled date, failed `series == EQ`, `adt50m >= 1e8`, `nominal_price >= 10`, or `hist_n >= 226` across ALL of them.
- `B8_REGIME_BEAR_BLOCKED`: Scheduled pre-target decision date(s) existed, ALL fell under `BEAR` regime (`^CRSLDX < SMA200`).
- `B9_CADENCE_NO_SCHEDULED_DATE`: Window `[base_sess - 21, first_target_sess)` contained ZERO scheduled month-end or Arm-2 decision dates (fast pre-target explosion between monthly dates).

*Note:* If an episode failed `B1..B5` on one date and `B6` on another, **highest reached stage determines primary bucket** (`B1 > B2 > B3 > B4 > B5 > B6 > B7 > B8 > B9`), so an episode that passed eligibility cleanly at Rank `#32` (`B5`) is NEVER misattributed to failing technicals (`B6`) at a different date! All secondary/co-occurring blockers are also recorded in `episode_attribution.csv.gz`!

---

## 5. Ranking, Entry Delay/Extension, Exit/Re-Entry, and Capital Diagnostics

1. **Ranking Diagnostic (`ranking_comparison.csv`):**
   On identical `TrendMomentumPIT` Bull-regime **NEW-entry eligible candidate pools** across all scheduled decision dates (`2022-01` .. `2026-10`), compare four causal scores using `research/eval_v2/selection.py` (`budget_k = 15`, `TRY_NEXT`) + full-pool Rank-Decile monotonicity (`D1` highest rank vs `D10` lowest rank):
   - `R0_CHAMPION_MOM_6M`: `(0.5*raw_mom_6m + 0.5*mom_12m.fillna(raw_mom_6m)) / vol_6m`
   - `R1_UNNORM_BLENDED_6M_12M`: `0.5*raw_mom_6m + 0.5*mom_12m.fillna(raw_mom_6m)`
   - `R2_STATIC_RS252_PCT`: `rs_pct_252` (Broad-EQ cross-sectional percentile rank of 252-bar return)
   - `R3_LOW_VOL_6M_ONLY`: `-vol_6m`
   Report `20d`, `60d`, `126d`, `252d` mature/write-off returns, `252d 2x` touch rate, actionable pre-target `528`-episode capture, and rank correlation with `vol_6m`, `raw_mom_6m`, and `ext_ema100_pct`.

2. **Entry Delay & Extension (`entry_delay_and_extension.csv`):**
   Compare candidate-pool actionable winners (`TM_ELIG_POOL`), `TM_TOP15`, `CAP_100K` entered episodes, and missed episodes on: sessions elapsed from `base_sess`, `%` extension from `base_entry_fill`, `%` above `EMA100`, `%` above 252d low, and remaining upside to episode peak.

3. **Exit & Re-Entry Attribution (`exit_and_reentry_attribution.csv`):**
   Evaluate every portfolio trade on a `252d 2x` (or `504d 2x`) issuer that closed pre-horizon: realized return vs post-exit forward path (`ret_20d`, `ret_60d`, `ret_252d`, post-exit `2x` touch, saved-crash share where post-exit `min` / terminal return was negative), re-entry frequency, days to re-entry, and exact gate preventing re-entry.

4. **Capital Sensitivity (`capital_sensitivity_summary.csv`):**
   Quantify exact differences between `₹1,00,000` (`₹6,667`/slot) and `₹50,000` (`₹3,333`/slot) on affordability blocks (`nominal_price > max_alloc_px`), forced `TRY_NEXT` downgrades, cash drag, DP fee drag (`₹14.75`), total trades, win rate, Top-3 profit concentration, `528`-episode capture, CAGR, and MDD.

---

## 6. Required Deliverables
- Code & docs under `research/champion_winner_attribution_2026_12/`: `PROTOCOL.md`, `RESEARCH_COVERAGE_CHECKLIST.md`, `test_winner_attribution.py`, `run_attribution_study.py`, `FINDINGS.md`.
- Results under `results/research/champion_winner_attribution_2026_12/`: `manifest.json`, `parity_test_results.json`, `champion_replay_summary.csv`, `opportunity_capture_funnel.csv`, `blocker_summary.csv`, `ranking_comparison.csv`, `capital_sensitivity_summary.csv`, `entry_delay_and_extension.csv`, `exit_and_reentry_attribution.csv`, `episode_attribution.csv.gz`, `decision_candidate_ledger.csv.gz`, `execution_ledger.csv.gz`.
- Registry updates: `docs/RESULTS_REGISTER.md` and `docs/research_knowledge/RESEARCH_BACKLOG.md`.
