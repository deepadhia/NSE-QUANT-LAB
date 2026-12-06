# Frozen Protocol — Stage 3 Final Champion–Challenger Portfolio Validation (`champion_stage3_2026_12`)

**Study ID:** `champion_stage3_2026_12`  
**Stage:** Stage 3 (Final Controlled Price-Based `TrendMomentumPIT` Improvement Validation)  
**Frozen Date:** `2026-12-06` (Written and frozen strictly prior to executing E3 qualification or any Stage 3 `BacktestEngine` challenger runs)

---

## 1. Governance, Integrity & Prior Baseline Anchors

1. **Zero Production / `eval_v2` / Account Mutation:**
   - Do not modify any file in `src/`, `scripts/`, or `research/eval_v2/`. Do not query live brokerage/paper accounts (`stock_scanner.benchmark_ohlcv` `^CRSLDX` read-only only).
   - Verified production file SHA-256 hashes (from `manifest.json` / live workspace):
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
   - Canonical panel: `external/nse_archive/clean_panel_execution_v2.parquet` (SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`, `2006-01-01` – `2026-10-30`, `3,989` symbols).
2. **Closed Tracks (Do Not Reopen):** `R1` blended absolute momentum, `R2` Static `RS252` replacement, Track C weekly generic vacant-slot purchases, Tracks `0–3`, VCP, chart patterns, extra technical indicators, or further parameter sweeps.
3. **Inspection Caveat:** Both `2022–2026` (`2022-01-01`–`2026-10-30`) and `2007–2021` (`2007-01-01`–`2021-12-31`, warm-up from `2006-01-01`) have been historically inspected in prior work (`HoldFix`, `Arm 2`, `APPROACH_3`, Stage 1/2). Neither is untouched OOS; `2007–2021` is strictly labeled **`INSPECTED_HISTORICAL_VALIDATION`**.

---

## 2. Exact Effective Champion Configuration (`E0_NATIVE`)

Resolved directly from `src/nse_quant_lab/strategies/trend_momentum_pit.py`, `src/nse_quant_lab/engine.py`, `src/nse_quant_lab/config.py`, and Stage 1 `run_attribution_study.py`:
- **Strategy rules (`TrendMomentumPITStrategy`, `use_regime=True`):**
  - `series == "EQ"`, `hist_n >= 226` sessions, `adt50m >= ₹10 Cr` (`1.0e8`), `nominal_price >= ₹10.0`, `close >= 1.03 * ema100`, `supertrend_dir == 1` (`ATR(10), 3.0`), `mom_6m` finite (`0.5*raw_mom_6m + 0.5*mom_12m.fillna(raw_mom_6m)` divided by `vol_6m` with fallback `raw_mom_6m`), tie-break `adt50m` desc / index asc; `^CRSLDX >= SMA200` on decision date gates new buys (Bear->Bull transition triggers Arm-2 catch-up decision date).
  - **HoldFix monthly retention (`held_mask`):** `is_held & (series == "EQ") & (close >= ema100) & (close > 0)` (bypasses `1.03×EMA100`, `ST==1`, and Bear block).
  - **Daily structural exit (`E0_NATIVE`):** `close < ema100` (`STRUCTURAL_EMA100`) -> sell at next executable open (or lower-circuit deferred).
- **Engine `BacktestConfig` (exact Stage 1 parity):**
  - `portfolio_size=15`, `max_open_positions=15`, `rebalance_hold_rank_buffer=1500`, `execution_approach="APPROACH_3"`, `unaffordable_policy="TRY_NEXT"`, `limit_cap_pct=0.02`, `fees_buffer_pct=0.0020`, `max_volume_participation_pct=0.10`, `slippage_pct=0.0010` (overridden by strategy `slippage_fraction(..., cost_mult=1.0)`), `min_turnover_50d=0.0` (strategy-enforced), `min_price=0.0` (strategy-enforced), `enforce_pit_universe=False`, `deduct_annual_tax=True`, `tax_model="india_fy"`, `brokerage_per_order=0.0`, `dp_charge_sell=14.75`.
  - **Unresolved-data policy scenarios (since `strict` halts on `JBMA 2022-02-21`, `MANGCHEFER 2025-10-31`, `AEGISLOG 2010-08-18`):**
    1. **Primary (`write_off`):** `missing_held_bar_policy="write_off"`, `fractional_entitlement_policy="floor_no_cash"`, `unverified_share_action_policy="accept_factor"` (matches Stage 1 `CAP_100K: 23.12% CAGR / -29.34% MDD`, `CAP_50K: 25.54% / -28.16%`, Stage 2 `2007–21 CAP_100K: 19.84%`).
    2. **Sensitivity (`last_close`):** `missing_held_bar_policy="last_close"`, same fractional/unverified policies (optimistic ended-bar bound).
  - **Modeled slippage stress (`cost_mult=2.0`):** Doubles liquidity-tiered variable slippage inside `TrendMomentumPITStrategy` while keeping statutory taxes (`india_fy`) and statutory NSE/Dhan fees unchanged (`1×`).

---

## 3. Isolated Challenger Definitions (No Combinations, No Threshold Tuning)

Implemented exclusively as research-only subclasses of `TrendMomentumPITStrategy` under `research/champion_stage3_2026_12/`:

1. **`E1_TWO_CLOSE_EMA100` (`Stage3E1TwoCloseStrategy`):**
   - **Daily exit rule:** Triggers `STRUCTURAL_EMA100_2CLOSE` on held `sym` at completed session `t` iff:
     - `t >= entry_date`, `t` has a valid bar for `sym` with finite `ema100` and `close_t < ema100_t`;
     - The immediately preceding exchange session `t_prev` in `BacktestEngine`'s common timeline satisfies `t_prev >= entry_date` AND `sym` also had a valid bar on `t_prev` with finite `ema100` and `close_{t_prev} < ema100_{t_prev}`.
     - Missing intermediate session (`sym` has no bar on `t_prev`) breaks consecutive-session confirmation (never bridges a gap across missing bars).
   - **Monthly HoldFix consistency:** In `select_entry_candidates`, a held position remains in `held_mask` iff `(series == "EQ") & (close > 0) & (~e1_two_close_confirmed)` so month-end `REBALANCE_DROP` still exits non-`EQ` positions and cannot bypass `E1` on a single close `< EMA100`.
   - Everything else identical to `E0`.

2. **`E2_THREE_PCT_EMA100` (`Stage3E2ThreePctStrategy`):**
   - **Daily exit rule:** Triggers `STRUCTURAL_EMA97` when finite `ema100` exists and strict inequality `close_t < 0.97 * ema100_t` holds (exact equality `close_t == 0.97 * ema100_t` stays held).
   - **Monthly HoldFix consistency:** Held positions remain in `held_mask` iff `(series == "EQ") & (close >= 0.97 * ema100) & (close > 0)`. Entry filter remains `1.03 * ema100`.
   - Everything else identical to `E0`.

---

## 4. Conditional `E3` Qualification Gate (Run FIRST on Stage 2 Caches)

Prior to launching any `E3` full `BacktestEngine` run, execute `qualify_e3_paired`:
- Inputs: Stage 2 `track_b_reentry_paths.csv.gz` (`51` `2022–2026` and `134` `2007–2021` vacant-slot accelerated opportunities, plus overall non-vacant sensitivity) + `clean_panel_execution_v2.parquet` + native baselines.
- Compare on a **paired common calendar endpoint** (`min(d_re_tech + 252 exchange sessions, period_end)`):
  - **Accelerated leg (`E3`):** `d_re_tech + 1` open entry enforcing `2%` gap cap, upper/lower circuits, `series == "EQ"`, whole-share affordability at open, `cost_mult=1.0` slippage, statutory fees + `₹14.75` DP, `apply_share_action`, `E0_NATIVE` EMA100 exit, and `write_off` / `last_close` sensitivity.
  - **Native paired leg:** If executable `d_re_sched + 1` occurs on `d_re_sched <= T_end` (evaluated both unconstrained AND gated by native Top-15 candidate rank vs Stage 1/2 native portfolio), enter at `d_re_sched + 1` open with identical execution/exit rules (`0%` cash during wait `[t_0 .. d_re_sched]`); if no executable scheduled re-entry occurs before `T_end`, return = `0%` wait-in-cash (`CASH_WAIT`). Mark unresolved future horizons cleanly (`RIGHT_CENSORED_NEAR_END`), never treating censored outcomes as `0%` cash.
- **Advancement rule for `E3`:** Advance `E3` to full portfolio validation **only if** paired `Δ` (`E3 - NativeWait`) is credibly positive in **both** `2022–2026` and `2007–2021`, survives **Ex-Top-3 incremental observation exclusion** in both eras, and shows acceptable execution failure & downside tails. Otherwise close `E3` as **`REJECTED` / `INCONCLUSIVE`** without full `BacktestEngine` simulation.
- If qualified, freeze `E3` cleanly as specified in §7 (daily re-entry of prior completed `E0` exits on first qualifying Bull session into genuinely vacant slots using native ranking, max 1 attempt per exit, never selling healthy holdings, retaining `E0` exits).

---

## 5. Pre-Registered Stage 3 Portfolio Replay Matrix & Acceptance Gates

### Replay Matrix
- **Discovery (`2022-01-01` – `2026-10-30`, warm-up from `2020-01-01` / full indicators from `2006-01-01`):**
  - `CAP_100K` (`₹1,00,000`) & `CAP_50K` (`₹50,000`): `E0`, `E1`, `E2` (+ `E3` only if §4 passes) under **`write_off`** (primary) and **`last_close`** (sensitivity for E0/E1/E2) and **`2×` slippage (`cost_mult=2.0`)** (`CAP_100K`).
- **Historical Validation (`2007-01-01` – `2021-12-31`, warm-up `2006-01-01`, `INSPECTED_HISTORICAL_VALIDATION`):**
  - `CAP_100K` (`write_off`, `last_close` sensitivity, and `2×` slippage for finalists), continuously deriving `DEV_2007_2015` (`2007–2015`), `VAL_2016_2021` (`2016–2021`), annual, bull/bear cycle, and rolling `1Y/3Y` metrics without duplicate continuous runs.
  - Bounded `CAP_50K` `2007–2021` run **if and only if** a challenger clears `CAP_100K` `2007–2021` gates.
  - Targeted unresolved CA / `ADANIENT` exclusion sensitivity for any finalist whose historical incremental gain includes an `unverified_share_action` event (strictly labeled attribution/bounded portfolio sensitivity).

### Frozen Deployment-Candidate Acceptance Criteria (§12 — Do Not Relax Post-Hoc)
To earn **`ADVANCE TO PROSPECTIVE CHAMPION–CHALLENGER VALIDATION`**:
- **Primary return path (recent `2022–2026` `CAP_100K` `write_off`):** `CAGR >= E0 + 2.00 pp`, `|MDD| <= |E0 MDD| + 2.00 pp`, and `Calmar > E0 Calmar`; OR
- **Alternative defensive path:** `|MDD| <= |E0 MDD| - 3.00 pp`, `CAGR >= E0 - 1.00 pp`, and `Calmar > E0 Calmar`.
- **AND ALL mandatory robustness guards:**
  1. Does not reverse materially at `CAP_50K` (`2022–2026`);
  2. Supported (not consistently deteriorating) across `2007–2021` (`2007–2015` + `2016–2021`, incl. `CAP_50K` if applicable);
  3. Advantage survives `2×` modeled slippage sensitivity (`cost_mult=2.0`, `1×` taxes/fees);
  4. Verdict does not flip solely on `write_off` vs `last_close` policy or `ADANIENT` unverified corporate action;
  5. Survives all three concentration exclusions explicitly reported separately:
     - *(A)* Top-issuer exclusion per arm independently (descriptive),
     - *(B)* Excluding the same Champion top-profit issuers across arms,
     - *(C)* Excluding the issuers contributing the largest positive incremental challenger P&L (`Δ > 0`);
  6. Zero implementation/execution blockers.
- Mixed/inconclusive evidence classifies cleanly as **`INCONCLUSIVE`**, **`PAPER-TRADE-ONLY`**, or **`REJECTED`** — never force a winner. Stop completely after reconciling `RESULTS_REGISTER.md` and `RESEARCH_BACKLOG.md`.
