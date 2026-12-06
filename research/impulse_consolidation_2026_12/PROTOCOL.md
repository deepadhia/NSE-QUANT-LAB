# Impulse + Buying Force → Quiet Consolidation → Breakout Protocol (`impulse_consolidation_2026_12`)

**Status:** Frozen prior to inspecting outcomes (`2026-12-04`).  
**Scope:** Isolated under `research/impulse_consolidation_2026_12/` (`results/research/impulse_consolidation_2026_12/`). Production (`src/`, `scripts/`, `tests/`, MongoDB) untouched.

---

## 1. Existing-Work Differentiation
Prior negative/weak tests already inspected in Phase 0:
- **`HighRsAdrBreakoutResearch`** (`ADR20 > 4%`, `ret63 > 20%`, `SMA50` exit): `14.03%` CAGR (`2007–2026`), `2025: -26.93%`, top-10 winner concentration `121–123%`.
- **`P06_BULL_FLAG`** (`>= 20%` 20d impulse, 5d flag, `<= 8%` stop, `2R/3R`): `-0.409R` (`2R`) / `-0.507R` (`3R`) in `2024–2026`.
- **`M04_MOM_DRYUP_THEN_SURGE`**: failed BH lift over simple momentum (`-0.24 pp` at `252d` in `2022–2026`).

**Novel isolated hypothesis tested here:** Genuine buying-force impulse (net green-day rupee turnover dominance `>= 1.5x` AND impulse turnover expansion `>= 1.25x`), followed by a quiet, tight sideways consolidation (`7–25` bars, height `<= 15%`, consolidation turnover dry-up `<= 0.75x` pre-base turnover), entered on a volume-confirmed breakout (`close > B_high`, breakout turnover `>= 1.5x` 50d mean) and trailed with production `EMA100` or `SMA150` stops (zero high-ADR chop requirement).

---

## 2. Canonical Panel & Eligibility (Date `t`)
- **Data:** `external/nse_archive/clean_panel_execution_v2.parquet` (`2020-06-01` warmup, signal window `2022-01-01` through `2026-10-30`, exploratory / inspected era).
- **Eligibility:** `series == "EQ"`, `raw_close >= ₹10.0`, `hist_n >= 252`, `adt50m >= ₹3 Cr` (event study primary + `>= ₹10 Cr` production tier slice; `BacktestEngine` runs strictly at `>= ₹10 Cr` matching `TrendMomentumPITStrategy`), and **zero trailing unverified `price_adjustment_factor` transitions in `[t-251..t]`**. Forward unresolved actions never alter historical eligibility; they quarantine only outcome evaluation (or halt `strict` `BacktestEngine` explicitly).
- **Trend Uptrend Context:** `close[t] > sma200[t]` and `close[t] >= sma50[t]`.

---

## 3. Fixed Definitions (`S01`, `S02`, `S03`)
All turnover measures use NSE nominal rupee `turnover` (split/bonus invariant). For any consolidation width `W in [7..25]` sessions ending on `t-1` (`[t-W .. t-1]`):
- **Consolidation Box:** `B_high = max(high[t-W : t])`, `B_low = min(low[t-W : t])`, `B_low > sma200[t-1]`, `(B_high / B_low - 1.0) <= 0.15`.
- **Consolidation Turnover Dry-Up:** `mean(turnover[t-W : t]) <= 0.75 * mean(turnover[t-W-50 : t-W])` (non-overlapping pre-base 50-bar mean).
- **Prior Impulse at `b0 = t - W - 1`:** `max(close[b0]/close[b0-20] - 1, close[b0]/close[b0-40] - 1) >= 0.25`.
- **Impulse Buying Force at `b0`:**
  1. `UD_TO_40 = sum(turnover[close > prev_close] over 40d) / max(1, sum(turnover[close < prev_close] over 40d)) >= 1.5`
  2. `IMP_TO_20 / PRE_IMP_TO_100 = mean(turnover[b0-19:b0+1]) / median(turnover[b0-119:b0-19]) >= 1.25`
- **Breakout Trigger at Close `t`:** `close[t] > B_high` AND `turnover[t] >= 1.5 * mean(turnover[t-50 : t])`.

**Three Pre-Registered Signal Arms (`cooldown = 63` sessions per arm after filtering):**
1. **`S01_FULL_IMPULSE_BASE_BO`:** Full 3-stage specification above (largest qualifying `W in [7..25]` recorded).
2. **`S02_NO_BUYING_FORCE_CTRL` (Component Ablation):** Same prior `>= 25%` price impulse + `<= 15%` sideways box (`W in [7..25]`) + `close > B_high` & `BO_TO >= 1.5x`, **omitting** impulse buying-force (`UD_TO`, `IMP_TO`) and consolidation dry-up (`S01 ⊆ S02` strictly).
3. **`S03_ORDINARY_BO20_CTRL` (Simple Breakout Control):** `close > sma200`, `close >= sma50`, `close[t] > max(high[t-20:t])`, `turnover[t] >= 1.5 * mean(turnover[t-50:t])` (`S01 ⊆ S03` when `W=20`, isolates impulse+consolidation value).

---

## 4. Two-Part 2022–2026 Evaluation & Go/No-Go Gate for 2007–2026
1. **Part 1 — Causal Signal Event Study (`2022-01` – `2026-10`):** Horizons `(5, 10, 20, 40, 60, 126, 252, 504)`, `>= ₹3 Cr` & `>= ₹10 Cr`, `ALL` & `^CRSLDX >= SMA200`, matched `month × RS_252 quintile` controls (`>= 70%` coverage), conservative two-cluster bootstrap CIs, BH FDR `q`-values across `(arm × horizon)`.
2. **Part 2 — `BacktestEngine` Portfolio Backtests (`2022-01-01` – `2026-10-30`, `>= ₹10 Cr`, `15` slots, `₹1,00,000`, `APPROACH_3`, `india_fy` tax, `TrendMomentumPIT` slippage & `^CRSLDX >= SMA200` regime):**
   - **`B0_PROD_TM`:** Exact production `TrendMomentumPITStrategy`.
   - **`B1_IMPULSE_BO_EMA100`:** `S01` daily signals ranked by `imp_20_40` (`HoldFix` daily `close < ema100` exit, `evaluate_rebalance_exits = {}`).
   - **`B2_IMPULSE_BO_SMA150`:** `S01` daily signals + daily `close < sma150` exit.
   - Start with `"strict"` `missing_held_bar_policy` / `unverified_share_action_policy` / `fractional_entitlement_policy`; if an ended holding halts strict replay, run explicit `"write_off"` and `"last_close"` bounds + cash reconciliation check (`error < ₹0.05`).
3. **Strict Go/No-Go Gate to Run `2007–2026`:** Advance ONLY IF (a) `S01` has `>= 100` mature signals (`>= 10 Cr` & `>= 3 Cr`), positive excess vs `SameDate_ELIG` and outperforms `S02` & `S03` / `RS_252` matched controls (`BH q < 0.10`), **AND** (b) `B1` or `B2` beats or materially improves risk-adjusted returns vs `B0_PROD_TM` in `2022–2026` without failing in `2025` or depending on top 1–3 trades (`ex-Top3` positive). Otherwise STOP (`NO GO`) and do NOT run 20-year simulations.
