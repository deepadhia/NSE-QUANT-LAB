# Track 2 Frozen Research Protocol — Exceptional Volume & Turnover Participation (`HV1 / HT1`)

- **Frozen Date:** `2026-12-05`
- **Status:** Frozen prior to any Phase 1 outcome inspection (`eval_v2` infrastructure).
- **Authoritative Panel:** `data/market/clean_panel_execution_v2.parquet` (SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`) + `^CRSLDX` benchmark.
- **Prior Readiness Basis:** [VOLUME_READINESS_AUDIT_2026-12-05.md](VOLUME_READINESS_AUDIT_2026-12-05.md) (`509` unverified-CA rows quarantined; `HV1` split-adjusted `volume` vs `HT1` nominal `turnover` isolated; `HVIPO` deferred/data-blocked for missing NSE listing dates).
- **Non-Institutional Claim Rule:** Volume/turnover spikes are described strictly as **exceptional participation**, never as proof of "institutional accumulation".

---

## 1. Original Practitioner Concepts vs Indian-Market NSE Adaptations

| Dimension | Original Practitioner Spec | Frozen NSE Adaptation (`v2` Panel) |
| :--- | :--- | :--- |
| **Liquidity & Price Floors** | US liquid equities (`$3M+` dollar volume, nominal `$10–$20+`) | Nominal `raw_close >= ₹20.0`, `series == "EQ"`, `hist_n >= 251`, causal 50d median nominal `adt50m >= ₹3 Cr` (primary) and `>= ₹10 Cr` (robustness) |
| **Corporate Action Hygiene** | Assumes clean split-adjusted data | Mandatory trailing `252`-bar unverified CA quarantine (`compute_unverified_factor_flags` via `eval_v2`) |
| **`HV1` (Share Volume Record)** | Highest volume in ~1 trading year | `V01_HV1`: split/bonus-adjusted `volume[t] > max(volume[t-250:t-1])` (raw unadjusted volume excluded — causes `364` post-split false records) |
| **`HT1` (Rupee Turnover Record)** | Exceptional dollar volume | `V02_HT1`: `turnover[t] > max(turnover[t-250:t-1])` with `turnover > 0` |
| **`HV1 + Strength` (`V03`)** | Positive close + closing range `DCR > 40%` | `V03_HV1_POS_DCR40`: `V01_HV1` AND `close > prev_close` AND `(high > low)` AND `(close - low)/(high - low) > 0.40` |
| **Persistent Participation (`V04`)** | Sustained elevated turnover post-event | `V04_PERSIST_10D`: Trigger `V01_HV1` at `t - 10`, confirmed **strictly at `t` (`t_trigger + 10`)** where post-trigger `10`-bar mean turnover (`[t-9..t]`, excluding trigger bar) `>= 1.25x` pre-trigger `adt20` (`[t-30..t-11]`) AND `close[t] >= 0.95 * close[t-10]`; entry begins at `t + 1` open |
| **All-Time High Volume (`HVE`)** | Highest volume since IPO (`HVE`/`HVIPO`) | Secondary descriptive tag ONLY: **`is_panel_max_vol` ("highest in available 2006–2026 panel history")** (`917` symbols left-censored Q1 2006); **`HVIPO` remains DATA-BLOCKED / DEFERRED** |

---

## 2. Frozen Arms, Baselines & Deduplication (`2022-01` – `2026-10`)

- **Primary Arms Tested:**
  - `V00_RVOL2`: `volume[t] >= 2.0 * mean(volume[t-50:t-1])` (conventional relative-volume baseline).
  - `V01_HV1`: `volume[t] > max(volume[t-250:t-1])`.
  - `V02_HT1`: `turnover[t] > max(turnover[t-250:t-1])`.
  - `V03_HV1_POS_DCR40`: `V01_HV1 & (close > prev_close) & (dcr > 0.40)`.
  - `V04_PERSIST_10D`: Causal `t_trigger + 10` persistence confirmation (`>= 1.25x` post-10d turnover & `close >= 0.95 * close[t-10]`).
  - `BRK_250`: Ordinary price breakout (`close[t] > max(close[t-250:t-1])`).
- **Deduplication Rule:** Filter-first eligibility (`base_elig & tier_adt`), deduplicated independently per `(symbol, strategy)` using `deduplicate_signals_v2(..., cooldown_bars=40)` strictly on exact `^CRSLDX` exchange session indices (`no` cross-arm suppression).

---

## 3. Outcomes, Matching Comparators, Overlays & Diagnostics

- **Exact Outcomes (`research/eval_v2/horizons.py`):**
  - Exploratory window: `2022-01-01` to `2026-10-30`, next-exchange-session open fill + `0.20%` one-way slippage (`0.40%` round-trip conservative check), `ended_grace_days=25`, `max_hold_gap_sessions=10`, `non_eq_policy="quarantine"`.
  - Horizons: **`(5, 10, 20, 40, 60, 126, 252, 504)`** exchange sessions.
  - Swing metrics: means/medians/`p10`/win%/MAE/MFE + first-passage barriers `(+5%/-5% @ 20d)`, `(+10%/-5% @ 60d)`, `(+20%/-10% @ 60d)`.
  - Multibagger & long-horizon metrics: `ret_mature`, `ret_last_close`, `ret_write_off`, `touch_2x`, `touch_3x`, `touch_5x` at `252d` and `504d` (explicit peak-touch vs terminal return comparison), tail concentration (`ex-Top3`, `Top-3 share`), plus **early multibagger episode capture (`evaluate_episode_capture_v2` using causal `ext_low252_pct < 0.50`)** AND **`TrendMomentumPIT`-missed `2x` winner capture**!
- **Same-Date Matched Comparators (`research/eval_v2/matching.py`, `|SMD| < 0.10` balance gate):**
  1. `DATE_CALIPER_Z035`: Same exact date, `k=5` NN, `|dz| <= 0.35` across `["ret_1d", "ret_21", "ret_63", "ret_252", "vol_63", "log_adt50m"]` (`bal_cols` includes `hist_n`). Excludes active arm & 40-bar cooldown `(symbol, date)` keys.
  2. `DATE_CALIPER_Z050`: Same covariates with `|dz| <= 0.50` sensitivity caliper.
  3. `DATE_RVOL2_MATCH`: Same exact date & `pos_day` against non-`HV1` `V00_RVOL2` controls using fixed `raw_calipers` (`ret_1d <= 0.015`, `ret_21 <= 0.05`, `ret_252 <= 0.15`, `vol_63 <= 0.10`, `log_adt50m <= 0.35`, avoiding small-subpool z-standardization noise on quiet days) ranked by distance — tests `HV1` specifically beyond generic `2x` RVOL!
  4. `DATE_RS3_POS_MATCH`: Exact date × `pos_day` × `rs_t` coarse stratum comparator (balance diagnostic baseline).
- **Equal-Budget Weekly Cohort (`K=10` Fridays):** `V00_RVOL2`, `V01_HV1`, `V02_HT1`, `V03_HV1_POS_DCR40`, `V04_PERSIST_10D`, `BRK_250` ranked by trailing `5`-bar event `rvol_50` vs `CTRL_STATIC_RS252` (`>SMA200`) and `CTRL_RECENT_RET21` (`>SMA200`).
- **Annual & Regime Stability:** Breakdown across years (`2022..2026`) and benchmark `^CRSLDX` regime (`BULL: bench >= SMA200` vs `BEAR_OR_CORR: bench < SMA200`).
- **Production Rank Overlays (`evaluate_rank_overlay_diagnostics_v2`):**
  - `A_TM_HV1` (`TrendMomentumPIT` reranked 50% `mom_6m` rank + 50% causal trailing-63d `HV1` max-`rvol_50` rank, with `0.0` score when absent so candidate set is 100% unchanged).
  - `A_MIN_HV1` (`Minervini` reranked 50% `change_126` rank + 50% causal trailing-63d `HV1` participation score).
  - Tested at `K = 5, 10, 15` across `H = 20, 60, 126, 252` under `ret_last_close` and `ret_write_off`.

---

## 4. Frozen Decision Criteria (Applied Independently per Objective)

Each objective (`1. Swing Trading`, `2. Multibagger Discovery`, `3. Complementary Missed-Winner Detection`, `4. Production Ranking Overlay`) is decided separately:

1. **`ADVANCE TO TARGETED EXECUTION / PORTFOLIO TEST`:**
   - **Swing (`V01–V04`):** Positive net excess (`60d` and barrier `up10_dn5 > 35%`), **strict balanced matched lift (`|SMD| < 0.10`, valid CI & `BH q < 0.10`, directionally positive under `ret_write_off`)** vs same-date controls AND `DATE_RVOL2_MATCH`, superior/competitive equal-budget `K=10` returns vs `CTRL_STATIC_RS252` / `BRK_250`, and no collapse in `2024–2025` or ex-Top3.
   - **Multibagger (`252d–504d`):** Meaningful `2x` episode recall & precision above `CTRL_STATIC_RS252` / `BRK_250` on balanced controls, non-trivial early capture (`ext_low252_pct < 0.50`), and positive ex-Top3 excess under `ret_write_off` (noting `2022–2026` `504d` statistical inference has `< 4` independent blocks and stays `EXPLORATORY / DESCRIPTIVE_ONLY` until pre-2022 validation).
   - **Complementary Detection:** Captures a meaningful share of `TrendMomentumPIT`-missed `2x` winners with positive precision and balanced incremental lift rather than pure high-churn noise.
   - **Production Overlay (`A_TM_HV1`, `A_MIN_HV1`):** Consistent positive delta (`> +1 pp` at `60d/126d/252d` or statistically valid positive CI across `K=5, 10, 15` under `ret_write_off`) without hurting any budget tier.
2. **`INCONCLUSIVE`:** Valid statistical clusters (`horizon_block < 15` or `episode < 15`), strict-caliper coverage (`< 100` matched or `max|SMD| >= 0.10`), or long-horizon (`504d`) independent blocks prevent decisive inference, **and** point estimates are positive/mixed without clear failure across comparators.
3. **`CLOSED NO GO`:** Point estimates vs balanced same-date / `RVOL2` / `BRK_250` / `CTRL_STATIC_RS252` controls are flat or negative (under `ret_write_off`), ex-Top3 collapses, OR overlays degrade native `TrendMomentumPIT`/`Minervini` across budgets.
