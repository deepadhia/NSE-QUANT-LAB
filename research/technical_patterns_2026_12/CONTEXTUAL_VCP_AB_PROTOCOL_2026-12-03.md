# Frozen A vs B Protocol — Contextual Minervini VCP (3–5 Year Exploratory Check: 2022–2026)

**Status:** Frozen prior to running any contextual VCP backtest (`2026-12-03`).  
**Scope limit:** User requested an immediate **3–5 year** run first (`2022-01-01` through `2026-10-30`, 4.83 years, warmed up from `2020-06-01`). Because `2022–2026` has been viewed in prior Learning Lab work, any result from this run is **exploratory / falsification evidence**, NOT untouched holdout proof and NOT a production deployment approval. Production files (`src/`, `scripts/`, `tests/`, MongoDB) remain completely untouched.

---

## 1. Common Universe, Regime, and Causal Execution Invariants

- **Data:** `external/nse_archive/clean_panel_execution_v2.parquet`, indicators warmed from `2020-06-01`, signal dates **`2022-01-01` through `2026-10-30`**.
- **Point-in-time stock eligibility on signal date `t`:**
  - `series == "EQ"`
  - `hist_n >= 252` exchange bars
  - Trailing 50-session median nominal turnover `adt50 >= ₹3 crore` (`3e7`)
  - `raw_close >= ₹20`
- **Market Regime (`^CRSLDX > SMA200`):** From MongoDB `stock_scanner.benchmark_ohlcv` (`symbol == "^CRSLDX"`). Must hold on the breakout signal date `j` for a new entry trigger to fire.
- **Minervini Stage 2 Trend Template (`TT8`, adjusted OHLC):**
  1. `close > sma50`
  2. `close > sma150`
  3. `close > sma200`
  4. `sma50 > sma150`
  5. `sma150 > sma200`
  6. `sma200 > sma200.shift(21)`
  7. `low252 > 0` and `close >= 1.30 * low252` (`low.rolling(252)`)
  8. `close >= 0.75 * high252` (`high.rolling(252)`)
- **Cross-sectional Relative Strength (`RS_252 >= 70.0`):** Percentile rank (`0..100`) of trailing `252`-bar adjusted return across all same-date `EQ` stocks with `hist_n >= 252`, `adt50 >= ₹1 Cr`, `raw_close >= ₹10`.
- **Breakout Volume Gate:** `volume[j] >= 1.5 * vol_ma50[j]`. Trigger is evaluated at **bar `j` close**; order fills at **bar `j+1` exchange open** (eliminating `phuazz`'s intra-bar EOD-volume look-ahead).
- **Per-Arm 63-Session Deduplication (Filter-First):** Filter all valid trigger conditions *first*, then keep at most 1 signal per `(arm, symbol)` every 63 symbol exchange sessions so earlier rejected triggers never suppress valid setups.
- **Execution & Costs (`swing_stage_a.py` / `APPROACH_3` exact mechanics):**
  - Intended notional `₹20,000` (`₹1,00,000 / 5` slots), capped at `10%` of lagged 50d median turnover (`adt_prev`, fail `PARTICIPATION` if `< 25%` of budget).
  - Integer shares sized after production `TrendMomentumPITStrategy.slippage_pct_for` (lagged ADT/volatility + observed opening price) and exact Indian delivery buy/sell fees (`calc_buy_fees_exact`, `calc_sell_fees_exact`, `dp_charge_sell = 14.75`).
  - `2%` opening gap cap above signal nominal close on adjusted share basis (`GAP_CAP`).
  - **Initial Risk Cap:** Structural `stop` is fixed in adjusted units at signal close; actual adjusted entry fill minus `stop` must satisfy `0 < R / entry_adjusted <= 10%` (`<= 8%` subset also flagged without tuning).

---

## 2. Two Preregistered Arms

- **Arm A (`A_ORD60_STAGE2`) — Ordinary Stage 2 Breakout Control:**
  - On bar `j`: `TT8[j]` & `RS_252[j] >= 70` & `^CRSLDX > SMA200` & `close[j-1] <= max(high[j-60:j]) < close[j]` & `volume[j] >= 1.5 * vol_ma50[j]`.
  - Structural stop: latest causal confirmed `5%` ZigZag swing low within `[j-130..j-1]` (`j` excluded from pivot confirmation; fallback to latest `L=5, R=5` causal low within `40` bars if none).

- **Arm B (`B_CTX_VCP_ZZ5`) — Full Contextual Minervini VCP (Armed `5%` ZigZag):**
  - On arming bar `t`: `TT8[t]` & `RS_252[t] >= 70` & trailing `130`-bar `[t-129..t]` passes causal stateful `5%` ZigZag VCP anchored at highest confirmed `H` swing:
    - `2 <= num_contractions <= 6`
    - Strictly decreasing contractions `tol_100` (`cur < prev`) as primary **`B1_STRICT`**, while capturing `cur <= 1.10 * prev` (`phuazz` tolerance) as **`B2_PHUAZZ_TOL110`** separately (`filter-first`, independent dedup).
    - `first_depth <= 35%`, `final_depth <= 10%`
    - `10`-day tight range `(max_high[-10:] - min_low[-10:]) / max_high[-10:] <= 10%`
    - Volume dry-up: `mean(vol[-10:]) / mean(vol[-130:]) <= 0.80`
    - Accumulation: `>= 1` pocket-pivot up day (`vol > max 10d down-day vol`) or `up day vol > 1.5 * vol_ma50` within trailing `120` bars
    - Base pivot above close within reach: `close[t] < pivot <= 1.15 * close[t]`, `last_low < pivot`.
  - Arms for up to `10` exchange bars `[t+1..t+10]` (disarmed early if `close` closes above `pivot` without volume/context pass, so only fresh breakouts enter, OR breakout requires `close[j-1] <= pivot <= close[j]`? Specifically: arm remains valid while no prior close `> pivot`, and triggers on the first bar `j in [t+1..t+10]` where `close[j] >= pivot` AND `volume[j] >= 1.5 * vol_ma50[j]` AND `TT8[j]` & `RS_252[j] >= 70` & `^CRSLDX > SMA200`; if `close[j] >= pivot` fails volume/context, disarm immediately so stale extended breakouts are not retried).
  - Structural stop: `last_low` confirmed ZigZag low from the armed base.

---

## 3. Identical Exit Lifecycle (Both Arms)

1. Entry at bar `j+1` nominal open (`entry_i = j+1`).
2. **Entry day (`k = entry_i`):** Check `low[k] <= stop` conservatively without intraday sequence — if touched, record `entry_day_touch=True` and queue next-session (`k+1`) open liquidation (zero same-bar close assumption).
3. **Subsequent sessions (`k > entry_i`):**
   - If `raw_open[k] * factor[k] <= stop`: exit at nominal open (`STOP_GAP`).
   - Else if `low[k] <= stop`: exit at nominal `stop / factor[k]` (`STOP`).
   - Else if `(session_idx[k] - session_idx[entry_i]) >= 5` and `close[k] < sma200[k]`: trigger `TRAIL_SMA200` and liquidate at `k+1` nominal open.
4. Any `STOP*` or `TRAIL_SMA200` opening fill that is retrospectively locked lower-circuit (`is_locked_down`) is deferred to the next non-locked open (`*_LOCK_DEFERRED`).
5. Missing held exchange sessions (`MISSING_HELD_BAR`), unverified factor transitions (`UNVERIFIED_ACTION`), fractional share entitlements (`FRACTIONAL_ENTITLEMENT`), and panel-end open holds (`CENSORED_OPEN`) are censored explicitly and never counted as realized trade wins.

---

## 4. Exploratory Pass / Fail Gates (3–5 Year Check)

Because this run covers only `2022-01-01..2026-10-30`, clearing these gates justifies **only** running the full 20-year (`2007–2026`) multi-era test — never production wiring:
1. `>= 100` mature executable Arm B trades over `2022–2026`.
2. Arm B mean net realized `R > 0` **and** mean net cash return `> 0`, remaining `> 0` under `2×` slippage & fees and across `2022–23` vs `2024–26` splits (no single-year fluke).
3. Paired/matched (`signal_month`, `RS_decile`, `stop_band`) Arm B minus Arm A mean net R `> 0` with conservative issuer/month cluster bootstrap 95% CI above `0` (with match coverage `>= 70%`).
4. Otherwise: immediate **`NO GO`** and permanent closure of VCP pattern research on NSE equities.
