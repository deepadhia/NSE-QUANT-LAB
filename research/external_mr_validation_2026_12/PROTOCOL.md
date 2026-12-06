# Frozen Protocol — External Repository Mean-Reversion Validation (`M1`, `M2`, `M3`)

**Date Frozen:** `2026-12-06` *(Prior to running ANY historical P&L simulation or outcome inspection)*  
**Status:** Bounded follow-up to the External Repository Audit (`market-lab` @ `ba3f771802010285f248ab634fc5044daf1974ac`, `tuned-in-markets` @ `7133b98806604e65b12050f6065253837a5c717f`, `Market-Dashboard` @ `676f62d2afde2251a6fbfca856d28d646507dae0`).  
**Scope Boundaries:**
- Zero changes to `src/`, `scripts/`, `TrendMomentumPIT`, `research/eval_v2/`, `research/technical_patterns_2026_12/`, MongoDB, or external clones.
- Evaluate ONLY the three genuinely distinct daily mean-reversion hypotheses (`M1`, `M2`, `M3`) across their three frozen exit definitions (`MR5_10`, `RR2_20`, `RR3_40`) without sweeping RSI thresholds, Bollinger bands, ATR multipliers, or hold horizons.

---

## 1. Audited Upstream Sources & Exact Prior Learning Lab Verification

- **Audited Source Files:**
  - `external/market-lab/lab/swing.py` (SHA-256: `8b8637429191de1c12d51e92e61399a22cd06b94e2e2e0fa01139219ed64bdfe`)
  - `external/market-lab/lab/features.py` (SHA-256: `517d3dabddb04104f875097b61c7949e9ea4bdfeeba585709239abe54b53bbcf`)
  - Diff verification vs `external/tuned-in-markets/lab/swing.py` (`2570b3c76a8b0cd637c0c5440234b190a8432797330c36d03b70eb50e967d881`) confirms zero signal, indicator, stop, or `follow()` exit differences (`tuned-in-markets` only swaps `mk.COST` / `mk.BENCH` / `mk.VAL` / `mk.TRADES` config hooks).
- **Authoritative Market Data:** `external/nse_archive/clean_panel_execution_v2.parquet` (SHA-256: `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`), primary signal window **`2022-01-01` through `2026-10-30`** (with `2020-06-01` onward loaded solely for causal indicator warm-up). Benchmark regime reference: `^CRSLDX` (`stock_scanner.benchmark_ohlcv` read-only).
- **Verification of `s_gap_go` Prior Status:**
  - Search across `src/`, `scripts/`, `research/`, `docs/RESULTS_REGISTER.md`, and `docs/research_knowledge/RESEARCH_BACKLOG.md` confirms **NO materially equivalent prior Learning Lab test** of pure price/volume `s_gap_go` (`gap > 3% & volume > 2.5 * vavg50 & close > open & close > sma50` without earnings provenance). Learning Lab's `PEADPITStrategy` requires verified quarterly fundamental earnings surprises (Revenue YoY `>= 20%`, OPM expansion `>= 200 bps`, 6-point forensic check) and 5–12d consolidation, while `D06` (`High Volume Close Day-2 Continuation`) is Deferred. Accordingly, `s_gap_go` is formally classified **`UNRESOLVED`** (out of scope for empirical testing here; never falsely claimed as empirically rejected).
- **Verification of Prior `uptrend_pullback_mr` (`R7`):**
  - `research/audit_2026-10/scripts/candidate_backtests.py` previously tested a multi-slot daily portfolio rule `UptrendPullbackMRCandidate` (`close > ma200 & 3d down & rsi2 < 10`, `adt50m >= ₹25 Cr`, `-7%` close stop, `close > sma5` or `10d`, ranked by lowest RSI2), failing at `-20.78%` CAGR (NAV `₹987`). Standalone `M1`, `M2`, `M3` across `2.5 ATR` structural stops and `MR5_10` / `RR2_20` / `RR3_40` on `clean_panel_execution_v2.parquet` (`₹10 Cr` & `₹3 Cr`) have not been isolated under `eval_v2`.

---

## 2. Frozen Entry Definitions & Indicator Basis (`lab/swing.py` Parity)

All indicators are computed strictly causally on split/bonus-adjusted OHLC (`open, high, low, close`) up through completed session `t`:
- `TR[t] = max(h[t] - l[t], |h[t] - c[t-1]|, |l[t] - c[t-1]|)` with `c[-1] := c[0]`.
- `ATR14 = ewm(TR, alpha=1/14, adjust=False).mean()`.
- `RSI2 = 100 - 100 / (1 + RMA(max(dlt, 0), 2) / max(RMA(max(-dlt, 0), 2), 1e-12))`, `dlt = diff(c, prepend=c[0])`, `RMA = ewm(alpha=1/2, adjust=False)`.
- `SMA5 = rolling(5).mean()`, `SMA20 = rolling(20).mean()`, `SD20 = rolling(20).std(ddof=1)`, `BBL = SMA20 - 2 * SD20`.
- `SMA50 = rolling(50).mean()`, `SMA200 = rolling(200).mean()`, `EMA20 = ewm(c, span=20, adjust=False).mean()`.
- `Uptrend = (c > SMA200) & (SMA50 > SMA200) & (EMA20 > SMA50)`.

Frozen Strategy Entry Predicates at Session `t` Close (`raw_close[t] >= ₹10.0`, `series[t] == 'EQ'`, `hist_n[t] >= 226`, `adt50m[t] >= ₹10 Cr` primary / `>= ₹3 Cr` secondary):
1. **`M1_RSI2` (`s_rsi2`):** `(RSI2[t] < 10.0) & (c[t] > SMA200[t])`
2. **`M2_3DOWN` (`s_3down`):** `(c[t] < c[t-1]) & (c[t-1] < c[t-2]) & (c[t-2] < c[t-3]) & Uptrend[t]`
3. **`M3_BBLOW` (`s_bb_low`):** `(c[t] < BBL[t]) & (c[t] > SMA200[t])`

**Signal-Time Structural Stop Basis:**
- At completed signal bar `t` close, **`stop_adjusted = c[t] - 2.5 * ATR14[t]`** in the panel's split/bonus-adjusted analytical price units.
- Pre-execution signal cooldown: strictly causal **10-exchange-session signal-to-signal cooldown** per `(symbol, strategy)` from prior *intended signal* (never dependent on future execution outcome or holding duration, guaranteeing identical intended cohorts across `MR5_10`, `RR2_20`, and `RR3_40` plus zero `exec_ok` pre-filtering). Streak-entry (first bar entering condition) & `40`-session cooldown are computed strictly as overlap-robustness sensitivities alongside all raw triggers.

---

## 3. Clean-Room Execution & Exit Definitions

Reusing `BacktestConfig`, `TrendMomentumPITStrategy.slippage_pct_for`, `calc_buy_fees_exact`, `calc_sell_fees_exact`, `is_locked_up`, `is_locked_down`, and exact corporate-action verification (`fixed_r_core.py` semantics):
- **Next-Open Entry (`t+1`):**
  - Strictly the next global NSE exchange session `timeline[signal_date][1]`. Missing bar (`MISSING_EXCHANGE_BAR`), `series != 'EQ'` (`NON_EQ_ENTRY`), invalid open (`BAD_OPEN`), upward opening gap `> +2%` (`GAP_CAP`), `min(₹20,000, 0.10 * adt_prev) < ₹5,000` (`PARTICIPATION`), `shares < 1` (`UNAFFORDABLE`), or corporate-action jump where `share_action_verified != True` (`UNVERIFIED_ACTION`) are recorded explicitly and never retried or silently dropped.
  - Modeled entry fill: `entry_fill_nominal = raw_open[t+1] * (1 + buy_slippage)`, `entry_adjusted = entry_fill_nominal * factor[t+1]`, `initial_r = entry_adjusted - stop_adjusted`. Reject `initial_r <= 0` (`INVALID_R`) or `initial_r / entry_adjusted > 0.25` (`STOP_GT_25PCT`, preserving `lab/swing.py`'s 25% cap rather than truncating `~68–70%` of valid `2.5 ATR` signals under Stage A's `8%` chart-pattern cap; fraction exceeding `8%` is reported transparently).
- **Three Frozen Exit Modes (All Evaluated on Same Accepted Entry):**
  1. **`MR5_10`** *(Causal Fix to `lab/swing.py:mr5`)*: Original `2.5 ATR` structural stop + maximum `10` exchange sessions held (`g0 .. g0+9`). If on any held bar close `g` (`g >= g0`, `g <= g0+9`) `close > sma5`, queue exit for the **next available exchange open (`g+1` open)** — fixing the external engine's lookahead same-close exit! On each next session `g`: open gap `<= stop` triggers `STOP_GAP` before SMA5 exit; intraday `low <= stop` triggers `STOP`; entry-day (`g0`) touch cannot exit intraday (`ENTRY_DAY_TOUCH_NEXT_OPEN`); surviving past `g0+9` closes out at `g0+10` open (`TIME_10_OPEN`, or `SMA5_NEXT_OPEN` if triggered on `g0+9` close).
  2. **`RR2_20`**: Target `+2R`, max `20` exchange sessions (`TIME_20_OPEN` at `g0+20` open), stop-first same-bar ambiguity resolution, gap-through stop/target at open, lower-circuit deferral.
  3. **`RR3_40`**: Target `+3R`, max `40` exchange sessions (`TIME_40_OPEN` at `g0+40` open), bit-for-bit identical exit loop to frozen `fixed_r_core.py:simulate`.
- **Sensitivity:** Base modeled slippage (`cost_mult = 1.0`) AND doubled modeled slippage (`cost_mult = 2.0`).

---

## 4. Matched Controls & Statistical Inference

- For each strategy (`M1`, `M2`, `M3`), construct same-date trend/volatility/liquidity-matched controls strictly BEFORE attaching entry execution or outcomes via `eval_v2.matching.match_controls_v2`:
  - Candidate pool on `signal_date`: eligible EQ stocks matching the strategy's trend filter (`c > SMA200` for `M1`/`M3`; `Uptrend` for `M2`), excluding active signal/cooldown `(symbol, date)` keys.
  - Match `k=1` nearest neighbor within `z_calipers = {"atr14_pct": 0.50, "log_adt50m": 0.50, "ret_63": 0.50, "dist_sma200": 0.50}` requiring pooled covariate balance `max|SMD| < 0.10`.
- Report dependence-aware cluster bootstrap CIs (`eval_v2.inference.dependence_aware_inference` across `issuer` and `horizon_block` axes) and **Benjamini-Hochberg `bh_q`** across the `9`-hypothesis primary family (`3` strategies × `3` exit modes).

---

## 5. Frozen Advancement & Classification Criteria

A `(strategy, exit_mode)` hypothesis advances beyond exploratory screening (`2022–2026`, `>= ₹10 Cr`) ONLY if ALL criteria hold simultaneously:
1. **Sample Adequacy:** `>= 100` mature executable trades total AND `>= 15` mature executable trades in each year `2022, 2023, 2024, 2025, 2026`.
2. **Economic Net Edge:** Mean net realized **`R > +0.05R`** AND mean net cash return **`> +0.25%`** (positive net profit meaningfully above Indian delivery STT/stamp/DP + slippage).
3. **Statistical Significance:** Conservative dependence-aware 95% lower bound **`ci_lo > 0`** on net `R` AND family-adjusted **`bh_q < 0.05`**.
4. **Matched-Control Lift:** Balanced matching coverage `>= 70%` (`max|SMD| < 0.10`), paired net `R` difference `> +0.03R`, `ci_lo > 0`, and **`bh_q < 0.10`**.
5. **Robustness:** Survives `2×` modeled slippage (`mean net R > 0`), `>= ₹3 Cr` liquidity tier, ex-Top-3 and ex-Top-5 issuer removal (`mean net R > 0`), and positive net expectancy in `>= 4/5` calendar years plus Bull regime.

Earlier historical periods (`2016–2021`) are ONLY executed for hypotheses clearing the primary `2022–2026` gates. If zero hypotheses pass, formally classify accordingly (`NO GO` / `INCONCLUSIVE`) and close external strategy evaluation.
