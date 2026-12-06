# Phase 1A Pre-Registered Research Protocol (`technical_patterns_2026_12`)

**Date:** 2026-12-03  
**Scope:** Isolated discovery & validation (`research/technical_patterns_2026_12/`). Zero production files modified. Zero GPL-3.0 code reused; all detectors are clean-room MIT implementations derived from public mathematical definitions.

## 1. Chronological Splits
- **Discovery:** `2007-01-01` → `2016-12-31`
- **Validation:** `2017-01-01` → `2021-12-31`
- **Historical Evaluation:** `2022-01-01` → `2026-10-30` *(NOT described as untouched out-of-sample, as prior Learning Lab studies inspected 2019–2026.)*

## 2. Universe & Liquidity Sensitivity Grid
Applied strictly point-in-time on decision date `t` (using `raw_close >= Rs 10`, `series == 'EQ'`, `hist_n >= 252`):
- 50-session median daily turnover (`adt50m`) thresholds: `₹1 Cr` (`1e7`), `₹3 Cr` (`3e7`), `₹5 Cr` (`5e7`), `₹10 Cr` (`1e8`).
- Market cap: Only audited where PIT XBRL shares (`mcap_monthly.parquet`, `pit == True`) exist (~48% symbol-month coverage); never substituted with current market cap.

## 3. Clean-Room Causal Detector Specifications (Fixed Pre-Registration)
All indicators/patterns use split-adjusted `open, high, low, close, volume` up to close `t`; entry fills at `t+1` open.

1. **Symmetric Causal Pivots (`L=5, R=5` primary; `L=3, R=3` sensitivity check):**
   - Bar `c` is a pivot high iff `high[c] == max(high[c-L : c+R+1])` (strictly first index if tied within window); pivot low iff `low[c] == min(low[c-L : c+R+1])`.
   - `confirmed_idx = c + R`. Invisible before `c + R`.
   - Outside bars produce two independent `(c, kind="high")` and `(c, kind="low")` records; pattern leg builders require `idx_next > idx_prev` strictly (`> 0` bars separation).
2. **Simple Momentum (`MOM_SIMPLE`):** `TrendMomentumPIT` entry criteria (`hist>=226`, `EQ`, `close >= 1.03*ema100`, `supertrend(10,3)==1`, `mom_6m` top 20% cross-sectional among eligible tier stocks; fresh episode after cooldown).
3. **52-Week High Breakout (`BREAKOUT_52WH`):** `close[t] > max(high[t-252:t])` and `close[t-1] <= max(high[t-253:t-1])` (fresh breakout after >=10 sessions below 52WH).
4. **Minervini Stage 2 (`MINERVINI_S2`):** Exact 8 conditions from `MinerviniStrategy` (`sma50 > sma150 > sma200`, `sma200 > sma200[t-21]`, `close >= 1.25*w52low`, `close >= 0.75*w52high`, `cross_sectional_rs_rank >= 70.0`, no bear-regime gate in unconstrained event study + separate regime-gated check).
5. **Causal VCP (`VCP_BREAKOUT` + Component Ablation):**
   - Over confirmed pivots (`L=5, R=5`) inside `[t-130, t-R]`, build maximal non-overlapping high-to-low swings `(H_k, L_k)` with `idx(H_k) < idx(L_k) < idx(H_{k+1})`.
   - Require `m >= 2` swings, `base_duration >= 15` sessions, `depth_k = (H_k - L_k) / H_k`, last contraction strictly shallower than first (`depth_last <= 0.65 * depth_1` and `depth_last <= 0.18`), resistance `R_lvl = max(H_recent_highs_last_2)` never breached on `close` between `H_last` and `t-1`.
   - Breakout trigger: `close[t] > R_lvl` and `close[t-1] <= R_lvl`.
   - Record all 7 VCP sub-features on every signal (`n_contractions`, `depth_1`, `depth_last`, `contraction_ratio`, `base_duration`, `vol_dryup_ratio`, `atr_compression`, `breakout_vol_ratio`, `rs_rank`) for independent component ablation.
6. **Causal Triangle Breakout (`TRIANGLE_BREAKOUT`):**
   - Latest 4+ alternating confirmed pivots `H_1, L_1, H_2, L_2` inside `[t-110, t-R]` forming converging trendlines (`slope(upper) <= 0.001*price` & `slope(lower) >= -0.001*price`, strictly converging `upper(t) > lower(t)`), zero closes breaching upper trendline from `H_2` to `t-1`, trigger `close[t] > upper(t)`.
7. **Causal Inverse Head & Shoulders (`IHNS_BREAKOUT`):**
   - Confirmed 5-pivot sequence `A(low), B(high), C(low), D(high), E(low)` (`idx_A < idx_B < idx_C < idx_D < idx_E <= t-R`) with `C < min(A, E)`, `min(B, D) > max(A, E)`, shoulder balance `|A - E| / C <= 0.15`, neckline slope `B->D`, no close above neckline between `E` and `t-1`, trigger `close[t] > neckline(t)`.
8. **Matched Random Baseline (`RANDOM_MATCHED`):**
   - For each signal `(date=t, tier, prior_6m_ret)`, compare against (a) all eligible tier stocks on exact date `t`, and (b) eligible tier stocks in the same cross-sectional `prior_6m_ret` quintile on date `t`.

## 4. Episode Deduplication & Outcome Rules
- **Signal Deduplication:** `cooldown = 63` trading sessions per `(symbol, strategy)` so overlapping triggers inside one rally are collapsed to the earliest causal breakout.
- **Horizons:** `21d (1M)`, `63d (3M)`, `126d (6M)`, `252d (12M)`, `504d (24M)`, `756d (36M)`.
- **Right-censoring vs Vanished Symbols:** Panel-end truncated horizons (`entry + H >= len(sym_dates)` where symbol runs to end of panel `>= 2026-09-01`) are marked `censored = True` and excluded strictly per-horizon; symbols ending *before* `2026-09-01` mid-horizon are NOT silently dropped — reported under both `last_close` and `write_off (-100%)` terminal bounds.
