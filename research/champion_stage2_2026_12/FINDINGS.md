# Champion `TrendMomentumPIT` — Stage 2 Combined Improvement Research Findings (`2026-12-06`)

**Status:** **STAGE 2 DIAGNOSTIC COMPLETE — STOPPED AT MANDATE BOUNDARY (0 Production Changes, 0 Stage 3 Portfolio Backtests Run)**  
**Workspace:** [`research/champion_stage2_2026_12/`](.) | **Results:** [`results/research/champion_stage2_2026_12/`](../../results/research/champion_stage2_2026_12/) | **Manifest:** [`manifest.json`](../../results/research/champion_stage2_2026_12/manifest.json)

> [!IMPORTANT]
> **Mandatory Research Disclaimers & Scope Boundaries:**
> 1. **Zero production code touched:** All 10 files across `src/` and `scripts/manage_strategy.py` remained byte-identical (verified via SHA-256 in [`manifest.json`](../../results/research/champion_stage2_2026_12/manifest.json)).
> 2. **Historical (`2007–2021`) validation label:** `DEV_2007_2015` and `VAL_2016_2021` are explicitly classified **`INSPECTED_HISTORICAL_VALIDATION_NOT_UNTOUCHED_OOS`** because `2007–2021` `HoldFix` / `Arm 2` / `APPROACH_3` behavior was previously inspected during `2026-10/11` development. Native strict-integrity `BacktestEngine` halted on `FRACTIONAL_ENTITLEMENT_UNRESOLVED: AEGISLOG on 2010-08-18`; Stage 2 ran under bounded research policies (`write_off`, `floor_no_cash`, `accept_factor`).
> 3. **Tracks B & C are diagnostic screens, not counterfactual portfolio backtests:** Track B is `ISOLATED_EXIT_PATH_DIAGNOSTIC_NOT_PORTFOLIO_BACKTEST` (ignores live slot crowding & cash feedback). Track C is `CONDITIONAL_OPPORTUNITY_DIAGNOSTIC_NOT_COUNTERFACTUAL_BACKTEST` (overlays weekly Bull Friday free-slot checks on fixed historical Champion states without cascading slot displacement). `504d` horizon stats are `DESCRIPTIVE_ONLY`.

---

## 1. Stage 1 Attribution Corrections Summary (§4)

Reused exact Stage 1 native replays & `eval_v2` Track 3 ledgers (`0` changes to Stage 1 simulations; `CAP_100K` closed P&L reconciled to `₹50,008.29`). See [`stage1_attribution_corrections.csv`](../../results/research/champion_stage2_2026_12/stage1_attribution_corrections.csv) and [`stage1_corrected_episode_ledger.csv.gz`](../../results/research/champion_stage2_2026_12/stage1_corrected_episode_ledger.csv.gz).

### A. Corrected Funnel & Horizon-Bounded `P1` Decomposition (`528` `252d 2x >= ₹10 Cr` Episodes)
- **`B5_RANKED_OUTSIDE_TOP15` (`414` in Stage 1) exact split (`CAP_100K`):**
  - **`P0_FILLED_AT_TARGET_OPEN`: `3`** (`0.57%`) — `ATGL|539`, `BAJAJCON|1380`, `SOLARINDS|511` decided on `first_target_sess - 1` & filled on `first_target_sess` open (`CAP_50K`: `1`).
  - **`B5A_TOP15_NEW_CROWDED_OUT`: `47`** (`8.90%`, `46` issuers; `CAP_50K`: `49`) — reached unheld `rank_new <= 15` pre-target, but failed overall `top-15` hold-protected cutoff.
  - **`B5B_NEVER_TOP15_ANY`: `364`** (`68.94%`, `311` issuers; both `CAP_100K` and `CAP_50K`) — never reached Top-15 new or overall.
- **Horizon-bounded `P1` split (`CAP_100K`):** Stage 1 reported `19` `P1` (`2x+` peak using full trade span including post-horizon rallies & close >= 2.0). Strictly bounding `in_horizon_peak_mult` and terminal marking to `[entry .. min(exit, horizon_end_sess)]` yields:
  - **`P1_IN_HORIZON_2X_REALIZED_OR_MTM`: `10`** (`1.89%`, `8` issuers; median in-horizon peak `3.71x`; `7` exited after `horizon_end_date`: `APARINDS|885`, `CUPID|1341`, `FACT|748`, `JINDALSAW|749`, `JSL|838`, `RVNL|752`, `TITAGARH|749`).
  - **`P1A_IN_HORIZON_2X_PEAK_ONLY`: `4`** (`0.76%`, `4` issuers: `ANANDRATHI|920`, `BECTORFOOD|801`, `CGPOWER|936`, `MIRZAINT|500`; in-horizon peaks `2.01x–2.29x`, terminal closed returns `+65.18%..+94.97%`).
  - **`P2_EXITED_EARLY_OR_IN_HORIZON_NON_2X`: `29`** (`5.49%`; `14` exited post-horizon after hitting `2x` *outside* episode horizon or stayed `<2x` in-horizon) and **`P3_STOPPED_OUT_LOSS_OR_FLAT`: `29`** (`5.49%`). Strictly deduplicated rupee P&L across the `74` unique matched trades/open positions remains **`+₹2,11,681.90`**.

### B. Exchange-Session Post-Exit Observability (§4C) & Daily Cadence (§4D)
- Across all `194` `CAP_100K` exits ([`stage1_exit_reentry_per_trade.csv.gz`](../../results/research/champion_stage2_2026_12/stage1_exit_reentry_per_trade.csv.gz)), at `20 / 60 / 126 / 252` **exchange sessions**:
  - Complete observable denominators: **`189 / 186 / 177 / 147`** (`5 / 8 / 17 / 47` right-censored near panel end or symbol-ended).
  - Post-exit `>= 1.5x` positive first-passage (`complete_obs`): **`3 (1.6%) / 16 (8.6%) / 37 (20.9%) / 64 (43.5%)`**, `2.0x`: `0 / 1 / 8 / 36`, while **`186 / 170 / 140 / 83`** complete observations remained strict non-events.
  - **`30` closed exits re-entered** (including **`1` still open at end (`LAURUSLABS`: exited `2026-01-30`, re-entered `2026-08-03` @ `₹1,822.51` fill, `+31.83%` MTM at `2026-10-30`)**, missed in Stage 1's closed-only re-entry count). The **`139`-exit** `GT_2X_ISSUER` slice (`108` complete at `252d`, `31` censored; Stage 1 had focused on its `130` `<+100%` subset) is explicitly labeled **hindsight-only issuer conditioning**.
- **Daily vs Scheduled Eligibility (§4D):** Out of `528` episodes, **`495 (93.75%)`** qualified on daily close (`>=1.03×EMA100 & ST==1`) strictly **before** the first Bull scheduled date (median wait **`13.0` exchange sessions**); **`266`** episodes had Bear-day technical passes pre-target.
- **Provenance (§4E):** Stage 1 pre-run checklist SHA-256 `5b2c03ef...` -> final verified `d6a31d43...`.

---

## 2. Track A — Fair Multi-Universe & Historical Ranking Audit (`R0` vs `R1` vs `R2`)

Sources: [`ranking_robustness_summary.csv`](../../results/research/champion_stage2_2026_12/ranking_robustness_summary.csv), [`ranking_concentration_and_dedup_summary.csv`](../../results/research/champion_stage2_2026_12/ranking_concentration_and_dedup_summary.csv), [`historical_stability_summary.csv`](../../results/research/champion_stage2_2026_12/historical_stability_summary.csv). `TRY_NEXT` fill substitutions match filled means within `<= 0.12 pp` on the primary `>= ₹10 Cr` / `A2 K=15 H=252d` slice (and within `<= 0.39 pp` across `252d` `10Cr` `K=5,10,15`, up to `0.56 pp` at `3Cr K=15` and `1.11 pp` on descriptive `504d` `K=5`), confirming fill failures (`~1.5%–2%`) do not alter score comparisons.

| Era | Universe (`K=15`, `H=252d`, `COMMON_VALID_SCORE`) | Score | `full_budget_mean_wo_pct` | `filled_med_wo_pct` | `win_pct` | `touch_2x_252d_pct` | `nonoverlap_mean_pct` | `equal_issuer_mean_pct` | `ex_top3_issuer_mean_pct` | `pre_target_2x_eps` |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`2022–2026`** | `A1_10CR_BULL_SCHED` (`60` dates) | **`R0`** | `29.78%` | `11.87%` | `58.04%` | `19.54%` | `27.98%` | `17.76%` | `12.12%` | **`29`** |
| **`2022–2026`** | `A1_10CR_BULL_SCHED` | `R1` | **`33.08%`** | `10.23%` | `58.44%` | `21.33%` | **`28.79%`** | **`20.23%`** | **`13.66%`** | `23` |
| **`2022–2026`** | `A1_10CR_BULL_SCHED` | `R2` | `30.79%` | `10.57%` | `58.76%` | `21.52%` | `28.24%` | `18.42%` | `11.47%` | `23` |
| **`2022–2026`** | **`A2_TM_NATIVE_BULL` (`60` dates)** | **`R0`** | `26.20%` | **`8.24%`** | **`57.10%`** | `17.82%` | **`29.92%`** | **`18.60%`** | `13.00%` | **`33`** |
| **`2022–2026`** | **`A2_TM_NATIVE_BULL`** | `R1` | **`28.20%`** | `6.18%` | `56.51%` | `18.69%` | `28.27%` | `17.63%` | `12.15%` | `24` |
| **`2022–2026`** | **`A2_TM_NATIVE_BULL`** | `R2` | `27.76%` | `7.51%` | `56.04%` | **`19.02%`** | `26.76%` | `18.18%` | **`13.08%`** | `28` |
| **`DEV_2007_2015`** | `A2_TM_NATIVE_BULL` (`95` dates) | **`R0`** | **`11.85%`** | **`9.11%`** | **`59.88%`** | `9.35%` | — | — | **`-4.40%`** | — |
| **`DEV_2007_2015`** | `A2_TM_NATIVE_BULL` | `R1` | `10.39%` | `5.70%` | `56.39%` | `10.29%` | — | — | `-4.23%` | — |
| **`DEV_2007_2015`** | `A2_TM_NATIVE_BULL` | `R2` | `10.87%` | `7.33%` | `57.44%` | `9.91%` | — | — | `-6.05%` | — |
| **`VAL_2016_2021`** | `A2_TM_NATIVE_BULL` (`72` dates) | **`R0`** | **`18.29%`** | **`4.96%`** | **`53.84%`** | `10.56%` | — | — | **`9.42%`** | — |
| **`VAL_2016_2021`** | `A2_TM_NATIVE_BULL` | `R1` | `17.58%` | `0.45%` | `50.35%` | `11.04%` | — | — | `7.55%` | — |
| **`VAL_2016_2021`** | `A2_TM_NATIVE_BULL` | `R2` | `17.05%` | `0.42%` | `50.18%` | `11.23%` | — | — | `5.36%` | — |

**Critical Scientific Conclusion on Track A:**
1. **`R1` (`0.5*raw_mom_6m + 0.5*mom_12m`) — `NO GO`:** In Stage 1/2 `2022–2026` broad `A1` pools (`>= ₹10 Cr`), `R1` boosted raw mean (`+39.37%` vs `R0`'s `+29.45%` at `K=10`), but inside the **actual Champion pool (`A2_TM_NATIVE_BULL`)** `R1` fell behind `R0` on `ex-Top3` (`12.15% < 13.00%`), `equal-issuer` (`17.63% < 18.60%`), `non-overlapping` (`28.27% < 29.92%`), median (`6.18% < 8.24%`), and captured **`24` vs `33`** `2x` episodes (`K=15`). Crucially, in `DEV_2007_2015`, `R1` collapsed (`A1_10CR_BULL K=10`: `+2.39%` vs `R0` `+10.38%`; `K=5`: `+0.11%` vs `+12.01%`) and trailed `R0` on `A2 K=15` in **both** `DEV` (`-1.45 pp`) and `VAL` (`-0.71 pp`). Volatility normalization (`R0`) protects Chop/Crash regimes (`2007–2015`, `2018–2019`).
2. **`R2` (`RS252` broad pct) — `LIMITED GO` (Non-Advancing / Do NOT Promote Over `R0` in Top-3 Stage 3 Slots):** Although `R2` passed our script's `+0.5pp / exTop3 > 0` `2022–2026` `A2` filter (`+1.56 pp` mean, `+0.08 pp` ex-Top3), it **lost to `R0` across ALL other rigor metrics**: `DEV_2007_2015` (`-0.98 pp`, ex-Top3 `-6.05%`), `VAL_2016_2021` (`-1.24 pp`, ex-Top3 `+5.36%` vs `R0`'s `+9.42%`), `equal-issuer` (`18.18% < 18.60%`), `non-overlapping` (`26.76% < 29.92%`), win rate (`56.04% < 57.10%`), and `2x` episodes (`28 < 33`). On `2007–2021` aggregate `A2 K=15`, `R2` `ex-Top3` even turned **negative (`-0.76%` vs `R0` `+1.49%`)**. **`R0` remains Champion.**

---

## 3. Track B — Exit Hysteresis (`E0` vs `E1` vs `E2`) & Accelerated Re-Entry

Sources: [`exit_hysteresis_comparison.csv`](../../results/research/champion_stage2_2026_12/exit_hysteresis_comparison.csv), [`track_b_exit_paths.csv.gz`](../../results/research/champion_stage2_2026_12/track_b_exit_paths.csv.gz), [`reentry_opportunity_summary.csv`](../../results/research/champion_stage2_2026_12/reentry_opportunity_summary.csv). Isolated `E0_NATIVE` parity verified to `₹0.03` (`50,008.26` vs `50,008.29`, `0` trades `> ₹0.01`) in `2022–2026` and `-₹0.11` (`1,258,946.95` vs `1,258,947.06` across `515` closed trades) in `2007–2021`.

| Era (`100K`) | Exit Rule (`ISOLATED_EXIT_PATH_DIAGNOSTIC`) | `N` | `total_net_pnl` | `Δ vs E0` | `ex_top3_pnl` (`Δ`) | `win%` | `med_hold` | `mean_max_dd` | Paired `med Δ` (`% > 0`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`2022–26` (`write_off`)** | `E0_NATIVE` | `205` | `₹1,72,535.80` | `₹0` | `₹51,201.93` | `38.54%` | `67d` | `-19.36%` | — |
| **`2022–26` (`write_off`)** | **`E1_TWO_CLOSE_EMA100`** | `205` | **`₹1,74,872.37`** | **`+₹2,336.57`** | `₹51,802.48` (**`+₹601`**) | `36.10%` | `77d` | `-20.85%` | `-₹30.52` (`31.2%`) |
| **`2022–26` (`write_off`)** | **`E2_THREE_PCT_EMA100`** | `205` | **`₹1,77,126.63`** | **`+₹4,590.83`** | `₹55,445.62` (**`+₹4,244`**) | `36.10%` | `85d` | `-21.39%` | `-₹82.83` (`13.2%`) |
| **`2022–26` (`last_close`)** | `E0 / E1 / E2` | `205` | `₹1.81L / ₹1.98L / ₹2.00L` | `+₹16,131 / +₹18,386` | `ex3 +₹14,395 / +₹18,039` | `~36.6%` | `67/77/85d` | — | Swung by `TATAMTRDVR` |
| **`2007–21` (`write_off`)** | `E0_NATIVE` | `527` | `₹15,25,921.90` | `₹0` | `₹11,36,473.13` | `43.45%` | `82d` | `-16.87%` | — |
| **`2007–21` (`write_off`)** | **`E1_TWO_CLOSE_EMA100`** | `527` | **`₹17,08,191.33`** | **`+₹1,82,269.43`** | `₹12,39,338.71` (**`+₹1,02,866`**) | `43.83%` | `100d` | `-18.42%` | `-₹91.14` (`37.2%`) |
| **`2007–21` (`write_off`)** | **`E2_THREE_PCT_EMA100`** | `527` | **`₹16,36,831.14`** | **`+₹1,10,909.24`** | `₹12,50,693.18` (**`+₹1,14,220`**) | `44.21%` | `116d` | `-19.05%` | `-₹210.06` (`19.0%`) |

**Key Audit Nuances (Must Disclose):**
1. **`E1` & `E2` clear Stage 2 (`GO`), driven by right-tail trend preservation:** Gains held in both `2022–2026` AND `2007–2021`, including `ex-Top3`. However, `> 53%–58%` of paired trades actually earned slightly less (`median Δ = -₹31 to -₹210`), and average in-trade max drawdown widened by `1.5–2.2 pp`. Total P&L rises because surviving single-bar/shallow whipsaws unlocks winners (`NCC +₹7,518`, `KALYANKJIL +₹6,195`, `KMEW +₹5,465`, `ADANIENSOL +₹20,796`, `APLAPOLLO +₹17,257`).
2. **Data-event & CA sensitivity check:** In `2022–2026`, `TATAMTRDVR` exited before suspension under `E0` (`-₹427`), whereas delayed exits pushed `E1`/`E2` past data end (`-₹11,461` write-off; hence `+₹16,131` under `last_close`). In `2007–2021`, `E1` stayed in `ADANIENT (2015-05-04)` across its `2015-06-03` unverified demerger jump (`+₹1,03,434` vs `E0`), yet removing `ADANIENT (2015-05-04)` still leaves `E1` ahead by **`+₹78,835`** and `E2` untouched ahead by **`+₹1,12,169`**.
3. **Portfolio crowding caveat:** Higher median hold (`67d -> 77/85d`, `82d -> 100/116d`) consumes slot-days. Full portfolio opportunity cost must be tested in Stage 3.
4. **Accelerated Technical Re-Entry (`LIMITED GO`):** Out of `193` (`2022–26`) / `515` (`2007–21`) non-ended exits, `117` (`60.6%`) / `338` (`65.6%`) re-qualified daily strictly before scheduled Bull dates (saving median **`15.0` / `14.0`** sessions). On vacant-slot instances (`n = 51` / `134`), `252d` conditional mean returns were **`+23.71%`** (`2022–26`) and **`+4.56%`** (`2007–21`; overall accelerated `252d` `24.68%` / `11.23%`, `win 56.5% / 53.8%`). Weak `2007–2021` vacant-slot follow-through limits conviction (`LIMITED GO`).

---

## 4. Track C — Conditional Weekly Bull Vacant-Slot Check (`NO GO`)

Source: [`vacant_slot_opportunity_summary.csv`](../../results/research/champion_stage2_2026_12/vacant_slot_opportunity_summary.csv), [`track_c_vacant_slot_events.csv.gz`](../../results/research/champion_stage2_2026_12/track_c_vacant_slot_events.csv.gz).

| Baseline State | Bear Days (`Mean Bear Cash%`) | Bull Days (`Vacant Slot Cash%` / `Residual%`) | Weekly Checks -> Filled Trades | DP Charges | Conditional Net P&L | `Mean Ret%` (`Win%`) | `ex-Top1 P&L` | `ex-Top3 P&L` | Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `2022–26 CAP_100K` | `326` (`49.97%`) | `871` (`7.90%` / `1.00%`) | `55` -> `78` (`19` skips) | `₹1,047.25` | `+₹1,13,917.36` | `+15.73%` (`38.46%`) | `+₹29,846.70` | **`-₹1,892.93`** | **`NO GO`** |
| `2022–26 CAP_50K` | `326` (`49.55%`) | `871` (`8.20%` / `1.61%`) | `53` -> `77` (`28` skips) | `₹1,047.25` | `+₹70,926.60` | `+19.48%` (`38.96%`) | `+₹23,093.19` | `+₹5,663.22` | Mix |
| `2007–21 CAP_100K` | `1,131` (`74.07%`) | `2,585` (`10.09%` / `2.39%`) | `151` -> `253` (`43` skips) | `₹3,584.25` | `+₹7,39,461.30` | `+11.22%` (`38.34%`) | `+₹6,29,701.19` | `+₹4,24,204.43` | Mix |

**Critical Track C Findings:**
1. **Cash-decomposition breakthrough:** Most of the Champion's headline `~20%` idle cash sits in **Bear regime (`49.97%` average cash across `326` Bear days in `2022–26`; `74.07%` across `1,131` Bear days in `2007–21`)**, NOT vacant Bull slots (`7.90%` / `10.09%` vacant-slot cash on Bull days + `1.0%–2.4%` uninvestable rounding residual).
2. **`2022–2026 CAP_100K` failed concentration (`NO GO`):** `73.8%` of `+₹1,13,917` came from **1 ticker (`CUPID = +₹84,071`)**; `ex-Top3 = -₹1,892.93` (and even in `2007–2021`, `CUPID`-like top tails drove much of the win rate `38.3%`). Weekly mid-month buying increases churn and DP charges (`₹1,047–₹3,584`) without broad ex-Top3 edge on `2022–26 CAP_100K`.

---

## 5. Independent Verdicts & Explicit Answers to All 8 Final Questions (§8–11)

See [`challenger_decision_register.csv`](../../results/research/champion_stage2_2026_12/challenger_decision_register.csv).

1. **Q1 — Why did Stage 1 show `78.41%` `Rank > 15`?** Cleanly decomposed into `B5A = 47` (`8.90%` reached unheld Top-15, blocked by held slots), `B5B = 364` (`68.94%` never Top-15 in `~196`-stock Bull pools -> mechanical `15/196` dilution), and `P0 = 3` (`0.57%` target-open fills). *Partly structural dilution (`B5B`), partly HoldFix slot lockup (`B5A`).*
2. **Q2 — Did unnormalized momentum or `RS252` generalize to native Bull eligibility and `2007–2021`?** **No for `R1` (`NO GO`), Failed robustness for `R2` (`LIMITED GO`, do not advance ahead of exit challengers).** Native volatility-adjusted `R0` beat both `R1` and `R2` across `2007–2015`, `2016–2021`, and `2022–2026 A2` `2x` episode capture (`33` vs `24 / 28`).
3. **Q3 — How many early `EMA100` exits rebounded `>= 1.5x` within exact exchange horizons after accounting for censoring?** Across `147` completely observed `252d` exits (`47` censored), **`64 (43.5%)` reached `>= 1.5x`** and **`36 (24.5%)` reached `>= 2.0x`**, while **`83 (56.5%)`** remained non-events (`+1` open `LAURUSLABS` re-entry tracked).
4. **Q4 — Do `E1` (2-close `< EMA100`) and `E2` (`< 0.97×EMA100`) improve P&L net of whipsaw losers?** **Yes on total P&L & `ex-Top3` in both `2022–2026` and `2007–2021` (`GO`)**, though `> 53%` of paired trades lose marginally more (`med Δ = -₹31 to -₹210`) and max DD widens by `1.5–2.2 pp`; net gains come purely from right-tail trend retention.
5. **Q5 — Does daily technical re-entry beat scheduled delays net of costs/slots?** **Mixed (`LIMITED GO`):** `51` (`2022–26`) & `134` (`2007–21`) vacant-slot accelerated signals save `14–15` sessions median, returning `+23.71%` (`2022–26`) and `+4.56%` (`2007–21`) over `252d` net of `0.2%` slippage.
6. **Q6 — How much idle cash is Bear cash vs deployable Bull cash?** Across `2022–26 CAP_100K`: **`49.97%`** on Bear days (`326d`) vs **`7.90%` vacant-slot + `1.00%` residual** on Bull days (`871d`); `2007–21`: **`74.07%`** Bear (`1,131d`) vs **`10.09%` + `2.39%`** Bull (`2,585d`).
7. **Q7 — Did weekly vacant-slot redeployment help across `2022–2026` (`100K`/`50K`) & `2007–2021` (`100K`)?** **`NO GO` (`CAP_100K 2022–26 ex-Top3 = -₹1,892.93`)** despite `+₹1,13,917` headline (driven `73.8%` by `CUPID`), `+₹5,663` at `50K`, and `+₹4,24,204` in `2007–21`.
8. **Q8 — Maximum of 3 isolated Stage 3 challengers (and which are `NO GO`):**
   - **Max 3 Advancing to Stage 3 (Pending Approval, Isolated 1-Rule Tests Only):**
     1. **`E1_TWO_CLOSE_EMA100`** (**Primary `GO`**) — Exit requires 2 consecutive closes `< EMA100` (with native `HoldFix` `series == "EQ"` checks intact).
     2. **`E2_THREE_PCT_EMA100`** (**Secondary `GO`**) — Exit requires `close < 0.97 * EMA100` (symmetric with `1.03x` entry buffer).
     3. **`ACCELERATED_TECH_REENTRY`** (**Tertiary `LIMITED GO` — Bounded Slot Only**) — Fast-track prior stopped holdings back on `d_re_tech` (or Bull Fridays) when slots/cash open.
   - **Rejected / Non-Advancing:** `R1` (**`NO GO`**), `Track C Weekly Bull Vacant-Slot Check` (**`NO GO`**), `R2` (**`LIMITED GO`, non-advancing behind E1/E2** due to negative `DEV/VAL` vs `R0` & lower `2x` capture).

---
**STOP BOUNDARY REACHED:** Stage 3 full portfolio challenger simulations require explicit approval and must run `E1`, `E2`, and (if desired) `ACCELERATED_TECH_REENTRY` separately against native `TrendMomentumPIT` using clean `BacktestEngine` across both `2022–2026` and `2007–2021`.
