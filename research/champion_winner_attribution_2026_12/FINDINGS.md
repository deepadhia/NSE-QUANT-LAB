# Stage 1 Findings — Champion `TrendMomentumPIT` Winner-Capture Attribution (`2022-01` to `2026-10`)

**Study ID:** `champion_winner_attribution_2026_12`  
**Classification:** Exploratory Cohort Attribution (`2022-01` – `2026-10` on `clean_panel_execution_v2.parquet`, SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`). Stage 1 attribution only — **zero production modifications**, **zero parameter sweeps**, and **no Stage 2/3 challenger portfolio runs**.

---

## 1. Authoritative Champion Replay Performance & Integrity Verification

All four bounded production-engine replays passed **exact bit-for-bit parity (`max_nav_abs_diff = 0.0`, `0` order/execution/trade discrepancies)** against untouched `BacktestEngine(TrendMomentumPITStrategy)` ([`parity_test_results.json`](../../../results/research/champion_winner_attribution_2026_12/parity_test_results.json)), alongside `5/5` passing unit tests in [`test_winner_attribution.py`](test_winner_attribution.py) and `max_nav_eq_err = 0.0`, `cash_recon_err <= ₹0.005`.

| Replay | Initial Capital | Policy | Strict Policy Blocker | Final NAV | CAGR % | Max DD % | Sharpe | Sortino | Trades (Win%) | Avg Open Slots | Avg Cash % | Fees / DP / Slippage (₹) | Tax Paid (₹) | Ex-Top3 Closed P&L (₹) | Top-3 Share % |
| :--- | ---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `CAP_100K_bounded_write_off` **(Primary)** | ₹1,00,000 | `write_off` | `FRACTIONAL_ENTITLEMENT_UNRESOLVED: JBMA on 2022-02-21` | **₹2,72,535.81** | **23.12%** | **-29.34%** | **0.842** | **1.127** | 194 (36.60%) | 11.98 | 20.09% | 6,512 / 2,862 / 2,984 | ₹0.00 | **₹2,642.23** | **94.72%** |
| `CAP_100K_bounded_last_close` | ₹1,00,000 | `last_close` | Same (`JBMA`) | ₹2,86,179.43 | 24.37% | -27.47% | 0.897 | 1.207 | 194 (36.60%) | 11.98 | 20.04% | 6,608 / 2,862 / 3,053 | ₹452.92 | ₹14,951.76 | 76.07% |
| `CAP_50K_bounded_write_off` | ₹50,000 | `write_off` | `MISSING_HELD_BAR: MANGCHEFER on 2025-10-31` | **₹1,49,677.00** | **25.54%** | **-28.16%** | **0.939** | **1.258** | 192 (36.46%) | 12.05 | 20.64% | 4,656 / 2,832 / 1,460 | ₹0.00 | ₹5,581.40 | 80.91% |
| `CAP_50K_bounded_last_close` | ₹50,000 | `last_close` | Same (`MANGCHEFER`) | ₹1,55,108.84 | 26.47% | -26.61% | 0.984 | 1.325 | 192 (36.46%) | 12.05 | 20.58% | 4,710 / 2,832 / 1,491 | ₹106.62 | ₹10,727.07 | 68.81% |

**Calendar-Year Returns (`CAP_100K write_off` / `CAP_50K write_off`):**
- `2022`: `-7.36%` / `-6.91%` | `2023`: `+74.34%` / `+75.67%` | `2024`: `+19.20%` / `+22.83%` | `2025`: `-7.24%` / `-6.60%` | `2026 (to Oct 30)`: `+52.60%` / `+59.58%` (open `CUPID` unrealized `+₹88,432` on `CAP_100K` drives 2026 surge; closed P&L is **94.72% Top-3 concentrated** (`TITAGARH +₹18,444`, `RVNL +₹15,526`, `APARINDS +₹13,395`), with **`MANGCHEFER`** costing `-₹10,026.05` under `write_off` vs `-₹1,104.31` net P&L at `+₹8,921.73` proceeds under `last_close`—an `-₹8,921.73` incremental write-off penalty where `ex-Top3` closed P&L rises from `+₹2,642.23` to `+₹14,951.76`).

---

## 2. Opportunity Capture Funnel & Mutually Exclusive Primary Blocker Attribution (`528` Ground-Truth `252d 2x` Episodes, `>= ₹10 Cr`)

### Cross-Track & Definition Reconciliation (`VERIFIED`)
- **Primary Denominator:** **`528`** `252d 2.0x` episodes across **`391`** unique issuers (`>= ₹10 Cr`, Track 3 hash-verified `eval_v2` `out_win.parquet` + `feat_all.parquet`).
- **Track 2 (`182`) vs Track 3 (`183`) Reconciliation:** Both produced **exact `528`** `>= ₹10 Cr` `252d 2x` episodes and **exact `33`** `TM_TOP15` actionable pre-target captures on the exact same session grid (`sess_idx 500..1696`). Track 2 (`phase1_2022_2026_v2`) used `MIN_HIST=251` while Track 3 (`phase1_2022_2026`) used `MIN_HIST=253`, shifting the eligible start date by 1–3 sessions for 9 newly seasoned tickers (`ETERNAL`, `FORCEMOT`, `KAYNES|969->971`, `KFINTECH`, `KPIGREEN`, `LLOYDSME`, `PCBL`, `POLICYBZR`, `PPLPHARMA`), changing `TM_ELIG_POOL` actionable count from `182` to `183`. Both supersede pre-remediation legacy broad-overlap citations (`4/376`, post-remediation `legacy_broad_tm_missed_pool = 2`, `Top15 = 373`), which included post-doubling selections.
- **Research Eligibility (`₹20`, `MIN_HIST=253`, CA quarantine) vs Native Champion (`₹10`, `MIN_HIST=226`, no CA block):** Only `4` episode symbols (`BAJAJHIND`, `HCC`, `IFCI`, `SBC`, 21 candidate rows) appeared in `new_elig` under `₹20`, and `7` (`DATAPATTNS`, `KFINTECH`, `LLOYDSME`, `NETWEB`, `PARAS`, `SAMHI`, `SYRMA`, 8 candidate rows) qualified 1 month earlier under `226..252` sessions. In actual `CAP_100K` portfolio fills, only **2 of 205** buys used these looser native gates (`RPOWER` on `2022-01-31` at `₹14.80`, and `CPPLUS` on `2026-07-09` at `hist_n = 228`). (`SBC` actually entered `2026-01-01` from its `2025-12-31` signal at `nominal_close = ₹28.20 >= ₹20` and `hist_n = 1021 >= 253`; it was absent from Track 3 `tm_episode_capture.csv.gz` only due to horizon right-censoring at `sess 1491 + 252 > 1696`.) Meanwhile `TM_ELIG_POOL` in `eval_v2` matched Track 3 `out_win` mature rows (`508` overlap / `183` actionable own-doubling before episode target), whereas champion's native pre-target eligibility (`nominal >= ₹10`, `hist >= 226`, any Bull date prior to `first_target_sess`) reached **`524 / 528`** (`99.24%`) + `1` already held = **`525 / 528` (`99.43%`)**.

### Primary `252d 2x` Funnel & Mutually Exclusive Breakdown (`CAP_100K_bounded_write_off`, Sums Strictly to `528`)

| Funnel / Primary Lifecycle Stage | Episodes | % of `528` | Unique Issuers | Med Ep Max Mult | Med Best Rank | Med Delay (sess) | Med Ext vs Base | Replay Net P&L (₹)* |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **F0: Ground-Truth `252d 2x >= ₹10 Cr` Episodes** | **528** | **100.00%** | **391** | — | — | — | — | — |
| **F1–F2: Scheduled Bull Decision Date Pre-Target** | 528 | 100.00% | 391 | — | — | — | — | — |
| **F3B: Champion New-Eligible or Already Held Pre-Target** | **525** | **99.43%** | **389** | — | — | — | — | — |
| **F4: Reached Top-15 Among Unheld New Candidates** | 148 | 28.03% | 126 | — | — | — | — | — |
| **F5: Reached Top-15 Overall (Incl. Held Stocks) or Held** | 114 | 21.59% | 94 | — | — | — | — | — |
| **F6: Actually Entered / Held Pre-Target in `CAP_100K`** | **72** | **13.64%** | **61** | — | — | — | — | — |
| ↳ `P1_CAPTURED_2X_PLUS` (`13` realized/open `>=+100%`, `6` touched `2x` peak & trailed) | **19** | **3.60%** | **15** | 2.51x | #5.0 | +10.0 | +5.59% | +₹2,55,640.67 *(ep sum)* |
| ↳ `P2_EXITED_EARLY_PROFITABLE` (positive exit `<+100%` before `2x`) | **24** | **4.55%** | **22** | 2.21x | #7.0 | +4.5 | +22.54% | +₹35,799.52 *(ep sum)* |
| ↳ `P3_STOPPED_OUT_LOSS_OR_FLAT` (`EMA100` whipsaw `<=0%` on pre-target entry) | **29** | **5.49%** | **27** | 2.12x | #7.5 | +11.0 | +29.45% | **-₹29,416.51** *(ep sum)* |
| **Missed Pre-Target Entry (`F0 - F6 = 456` Episodes)** | **456** | **86.36%** | **—** | — | — | — | — | — |
| ↳ `B5_RANKED_OUTSIDE_TOP15` **(Dominant Bottleneck)** | **414** | **78.41%** | **338** | 2.11x | **#58.0** | **+24.0** | +15.89% | ₹0.00 |
| ↳ `B3_PORTFOLIO_SLOTS_FULL` (Ranked Top-15, blocked by `15/15` full slots) | **32** | **6.06%** | **30** | **2.39x** | #10.0 | +9.5 | +14.11% | ₹0.00 |
| ↳ `B4_CASH_EXHAUSTED_OR_SUBMIN` (Open slots existed but `<0.25x` target alloc / cash) | **7** | **1.33%** | **7** | 2.10x | #12.0 | -8.0 | +9.37% | ₹0.00 |
| ↳ `B6_TECHNICAL_FILTER_FAIL` (`BFUTILITIE`, `DHANI` failed `1.03*EMA100` / `Supertrend`) | **2** | **0.38%** | **2** | 2.11x | — | — | — | ₹0.00 |
| ↳ `B7_UNIVERSE_LIQ_PRICE_HIST_FAIL` (`DHANBANK` `< ₹10 Cr` ADT on prior Bull dates) | **1** | **0.19%** | **1** | 2.15x | — | — | — | ₹0.00 |
| ↳ `B1_EXEC_GAP_OR_CIRCUIT_SKIP` / `B2_UNAFFORDABLE` / `B8_BEAR` / `B9_CADENCE` | **0** each | **0.00%** | 0 | — | — | — | — | ₹0.00 |

*\*Note: Episode-attributed P&L sums in the table (`+₹2,62,023.68` across `72` rows) overlap because multi-year holdings (`TITAGARH`, `RVNL`, `CGPOWER`, `KIRLOSENG`, `ADANIENT`, `VBL`) span two spaced `252d` episodes. Strictly deduplicating across all **`74` unique matched trades / open positions** (`61` unique issuers) from `execution_ledger.csv.gz` plus open MTM (`CUPID +₹88,432.25`, `SBC +₹13,518.73`) equals **`+₹2,11,681.90`**.*

### Secondary Descriptive Ground Truth Scaling (`CAP_100K_bounded_write_off`)
Notice that `TrendMomentumPIT` captures a **much larger fraction of extreme right-tail compounders**:
- `252d 2x` (`528` eps): Participated **`13.64%`** (`72`), `P1 2x+` **`3.60%`** (`19`), `B3 Slots Full` **`6.06%`** (`32`), `B5 Rank>15` **`78.41%`** (`414`)
- `252d 3x` (`120` eps): Participated **`22.50%`** (`27`), `P1 2x+` **`8.33%`** (`10`), `B3 Slots Full` **`15.00%`** (`18`), `B5 Rank>15` **`60.00%`** (`72`)
- `504d 2x` (`744` eps): Participated **`10.89%`** (`81`), `P1 2x+` **`2.82%`** (`21`), `B3 Slots Full` **`4.70%`** (`35`), `B5 Rank>15` **`82.93%`** (`617`)
- `504d 3x` (`289` eps): Participated **`23.18%`** (`67`), `P1 2x+` **`5.54%`** (`16`), `B3 Slots Full` **`12.46%`** (`36`), `B5 Rank>15` **`62.98%`** (`182`)
- **`504d 5x` (`68` eps)**: Participated **`45.59%`** (`31/68`), `P1 2x+` **`14.71%`** (`10/68`), `B3 Slots Full` **`23.53%`** (`16/68`), `B5 Rank>15` drops to **`30.88%`** (`21/68`)!

---

## 3. Direct Answers to All 14 Research Questions

### Q1. How many of the 528 1-year 2x episodes are missed vs captured at each funnel stage?
- **Pre-target eligibility:** Virtually NONE are missed at eligibility — **`525 / 528` (`99.43%`)** were champion new-eligible (`524`) or already held (`1`) on at least one Bull decision date before `first_target_sess`. Only **`3` (`0.57%`)** failed eligibility (`BFUTILITIE`, `DHANI` on technicals; `DHANBANK` on ADT).
- **Top-15 ranking bottleneck:** Filtering to Top-15 unheld shrinks the pool from `525` (`99.43%`) to **`148` (`28.03%`)**, and including held stocks occupying Top-15 ranks shrinks it to **`114` (`21.59%`)**. **`414` (`78.41%`)** eligible winners **never reached Top-15** before hitting 2x (`B5`).
- **Execution / slot allocation:** Out of `114` Top-15 episodes, **`32` (`6.06%`)** were blocked by full portfolio slots (`B3`) and **`7` (`1.33%`)** by cash/minimum allocation (`B4`), leaving **`72` (`13.64%`)** actually entered or held in `CAP_100K_bounded_write_off`.
- **Realized holding & 2x retention:** Among the `72` entered/held episodes, **`29` (`5.49%`)** stopped out flat/negative (`-₹29,417`), **`24` (`4.55%`)** exited early at a modest profit (`+₹35,800`), and only **`19` (`3.60%`, `15` unique issuers; `13` realized/open `>= +100%`)** retained a `>= 2.0x` winner (`+₹2,55,641`, `> 100%` of portfolio closed net profit). Under `eval_v2` Top-15 actionable rules (`TM_TOP15`), actionable pre-target capture is **`33 / 528` (`6.25%`)**.

### Q2. Rank the biggest bottlenecks by measurable lost opportunity
1. **`#1: Cross-Sectional Rank Dilution / Top-15 Concentration (`B5`: `414 / 528 = 78.41%`, `med_best_rank = #58.0`)** — Median eligible Bull pool size is **`196` stocks** (up to **`476`**!), yet only `15` names sit in the portfolio (`~3.1` open slots on average on Bull dates). Crucially, `B5` winners still had **`+84.57%` median remaining upside** from their first champion-eligible date (`med_ext_from_base = +15.89%`).
2. **`#2: Post-Entry `EMA100` Premature Whipsaws & Low Re-Entry (`P2 + P3`: `53 / 72` entered `2x` episodes = `73.6%` of participated winners)** — Among `130` closed trades on `2x`-episode issuers that exited `< +100%`, mean trade return was **`-0.31%`** (`-₹22,206` net P&L!), yet **`44.62%` (`58` trades)** subsequently rallied **`>= 1.5x`** and **`38` trades** doubled (`>= 2.0x`) within `252d` post-exit (`+39.78%` mean post-exit `252d` return), while **only `12.31%` (`16/130`) ever re-entered within 1 year**! Furthermore, **`29` (`5.49%` of `528`)** entered late (`med_ext = +29.45%` from base) and were stopped out for losses (`-₹29,417`).
3. **`#3: Full Portfolio Slot Lockup (`B3`: `32 / 528 = 6.06%`, `16 / 68 = 23.53%` of `504d 5x` episodes!)** — Even when a Top-10 (`med_best_rank = #10.0`, `med_ep_max_mult = 2.39x`) winner qualified early (`+9.5` sessions, `+109.3%` remaining upside), `15/15` slots were full (largely held positions buffered by `HoldFix` / no rank drops), locking out `ANANTRAJ`, `TRENT`, `HAL`, etc.
4. **Minor / Secondary Bottlenecks:** `B4` Cash/sub-min (`7`, `1.33%`), `B6/B7` Eligibility (`3`, `0.57%`), and Small-Capital `₹50k` Affordability (`B2`: `6`, `1.14%` -> `0%` at `₹1L`; gap/circuit `B1`: `0` at `₹1L`, `1` at `₹50k`). Regime Bear `B8` (`0`) and Cadence `B9` (`0`) did NOT cause standalone zero-opportunity misses (`F1=F2=528`). *(Important caveat: though `B8` caused 0 standalone episode exclusions over the whole pre-target window, Bear regime `20%–55%` cash drag delays individual entry timing—addressed in Q9).*

### Q3. Why did Track 2/3 find TM eligible pool missed very few 2x winners broadly yet Top-15 captured only 33 (6.25%) actionable? Is it eligibility, ranking, cadence, regime, or slots?
**Verified root cause:**
- **`Eligibility` is NOT the cause:** Champion rules pass **`525 / 528` (`99.43%`)** pre-target (and Track 3's stricter `₹20`/`253d`/non-CA research `TM_ELIG_POOL` still overlapped **`508 / 528` (`96.21%`)** broadly).
- **The gap between `508` (`any pre-target overlap`) -> `183` (`TM_ELIG_POOL` actionable) -> `33` (`TM_TOP15` actionable)** decomposes cleanly into two distinct layers:
  1. **Late/Insufficient Run Remaining (`508 -> 183`, `-325` episodes):** Inside `TM_ELIG_POOL`, on **`483` episode records** a `2x` stock was already eligible pre-target (`med_delay = +112` sessions, **`+42.19%` above base**) with only `+53.95%` remaining upside — so its *own* remaining move inside the original `252d` window did not reach another `2.0x`! Another `302` records were post-target arrivals (`+110.8%` extended).
  2. **Ranking Dilution (`525 -> 114/148`, `-377..411` episodes; `183 -> 33` on `eval_v2` Top-15):** With a median `196` eligible Bull stocks per decision date (`64–476` range), `Top-15` retains only **`~7.6%`** of the eligible cross-section! Even switching `Top-15` score from `mom_6m` to `R1` or `R2` stays in the `24–33` actionable `2x` range (`4.55%–6.25%`) — proving **fixed Top-15 slot sparsity against a `~200`-stock pool** dominates individual rank formula tweaks.

### Q4. Does `mom_6m = blended_return / vol_6m` rank too late, too extended, or over-penalize healthy volatility in explosive winners?
**Nuanced, mixed empirical answer (`ranking_comparison.csv`, `ranking_deciles.csv` across `60` common Bull dates, `budget_k=15`):**
- **Pure low volatility is destructive (`R3_LOW_VOL_6M_ONLY`):** Ranking by `-vol_6m` collapses `252d` Top-15 mean from `+26.94%` to **`+13.84%`**, `2x` touch from `17.82%` to **`4.04%`**, and Top-15 actionable `2x` capture to just **`2 / 528` (`0.38%`)**. Healthy high-volatility expansion is strongly correlated with `252d 2x` doubling (D10 highest raw momentum has `53%–54%` annualized vol vs `34%–38%` in D2–D5).
- **Comparing `R0_CHAMPION_MOM_6M` (`blended / vol_6m`) vs unnormalized `R1_UNNORM_BLENDED_6M_12M` & `R2_STATIC_RS252_PCT`:**
  - Dividing by `vol_6m` **DOES NOT cause `R0` to under-capture early `2x` winners (`R0` captures `33` actionable `2x` vs `R1 = 24` and `R2 = 28`!)**, AND `R0` outperforms **`20d/60d/126d`** (`+3.571%` `60d` vs `R1 +2.313%`, `R2 +3.457%`). Why? Unnormalized `R1` correlates more strongly with both `vol_6m` (`0.422` vs `R0 0.155`) AND `ext_ema100` (`0.668` vs `R0 0.603`), picking slightly more extended spikes that suffer short-term pullbacks!
  - **HOWEVER**, dividing by `vol_6m` **DOES trade away `~1.6–2.1 pp` of `252d` mean return (`+26.942%` vs `R1 +29.001%` / `R2 +28.564%`) and `~0.9–1.2 pp` of `2x` touch (`17.82%` vs `18.69% / 19.02%`)**, and creates non-monotonicity at the very top decile (`R0` Decile `D7 = +25.81%` outperforms `D10 = +24.01%`, whereas `R1` & `R2` peak at `D10 = +26.26%` / `+26.44%`).

### Q5. When `TrendMomentumPIT` first sees an eventual 2x winner, how late and extended is it? How often is it already post-2x?
- Across the `524` `252d 2x` episodes where Champion is new-eligible pre-target:
  - Median first-eligible delay from `base_sess`: **`+19.0` sessions** (`mean = 34.6`); median extension above `base_entry_fill`: **`+16.08%`** (`p75 = +39.27%`); median extension above `EMA100`: **`+13.80%`**; median remaining upside to episode peak: **`+84.13%`**.
  - On **Track 3 actionable `TM_ELIG_POOL` (`183`)**: `+27.0` median sessions, only **`+7.48%`** above base (`+136.87%` remaining upside).
  - Conversely, across all **`TM_ELIG_POOL` appearances** (`t3_tm`): **`302` episodes** had late **post-target** arrivals (`+205` sessions, `+110.84%` above base, **`+10.44%` remaining upside**), and inside `CAP_100K` **`29` pre-target entries (`P3`)** entered at **`+29.45%`** median extension and stopped out `-₹29,417`! Meanwhile **`P1` winners (`19`)** were caught early (`+10.0` sessions, **`+5.59%`** median extension from base, `+102.48%` remaining upside!). Extension hurts *late* entries (`P3`), not early-cycle high-rank leaders (`P1`).

### Q6. Does `TrendMomentumPIT` systematically wait too long (already extended) vs too-early weak-breakout whipsaws?
**Both happen depending on market phase, with late/extended entry dominating `P3` losses:**
- Look at `P1` vs `P2` vs `P3` extension at first eligibility (`CAP_100K`):
  - `P1_CAPTURED_2X_PLUS` (`19` eps): `+5.59%` median extension from base (**early!**)
  - `P2_EXITED_EARLY_PROFITABLE` (`24` eps): `+22.54%` median extension from base
  - `P3_STOPPED_OUT_LOSS_OR_FLAT` (`29` eps): **`+29.45%` median extension from base**!
- Across all `194` closed trades (`CAP_100K`), win rate is **`36.60%`**, **`55` trades (`-₹21,716`)** never doubled at all (`NON_2X_ISSUER_TRADES`: `-5.0%` mean return, `41.82%` followed by negative 126d paths -> genuine whipsaw / false-trend risk), while **`139` closed trades** were on actual `2x` issuers (`130` exited `<+100%` for `-0.31%` mean net return before rolling on to massive post-exit gains!). Note prior research (`Phase 1A.2` & `Impulse Consolidation`) proved naive delay/tight-filter rules fail because waiting cuts capture even more; thus any entry timing fix must address **extension vs pullback/early leadership** without shrinking coverage (`S01/E01` failure mode).

### Q7. How much winner value is lost via premature `STRUCTURAL_EMA100` exits vs post-exit re-entry friction/eligibility gating?
**Massive quantified leakage, balanced carefully against real crash avoidance (`exit_and_reentry_attribution.csv`):**
- Across all `194` closed trades (`CAP_100K`): median hold **`64.0` days**, mean trade return `+7.59%`.
- Among the **`130` closed trades on `2x` episode issuers that exited `< +100%`** (`GT_2X_EXITED_LT_100PCT`):
  - Realized cumulative net P&L was **negative: `-₹22,205.68` (`-0.31%` mean return)**!
  - Post-exit, **`58 / 130` (`44.62%`) rebounded `>= 1.5x`** and **`38 / 130` (`29.23%`) doubled (`>= 2.0x`)** within `252` sessions (`mean post-exit 252d = +39.78%`, `126d = +16.51%`).
  - **Re-entry rate was ONLY `12.31%` (`16 / 130`, median `105` days to re-enter)!**
  - **Why didn't those early-exited winners re-enter?** Checking all `50` unique `(symbol, exit_date)` closed `P2/P3` winner exits across scheduled AND `T+2` catch-up Bull/Bear decision dates through `horizon_end_date`:
    - `11` (`22.0%`) re-entered (10 on standard scheduled dates + 1 on `T+2` catch-up), `10` had no remaining decision date before horizon end;
    - Of the **`29` non-reentered** with decision dates: **`21` (`72.4%`) passed `1.03*EMA100` + `Supertrend` again (`new_elig == True`) but were BLOCKED BY `Rank > 15` (`ELIG_RANK_OUTSIDE_TOP15`)**, `6` (`20.7%`) failed to re-qualify on technicals/liquidity, and `2` (`6.9%`) were blocked by full slots!
- **Balanced Counter-Evidence (Do Not Blindly Loosen `EMA100`!):** On **`37 / 130` (`28.46%`)** of those `2x`-issuer exits AND **`23 / 55` (`41.82%`)** of non-2x exits, `126d` post-exit returns were **negative**, protecting capital (`NON_2X_ISSUER_TRADES` averaged `-4.80%` over the next `252d`). A naive wide trailing stop (`SMA150`) was NOT directly tested on `TrendMomentumPIT` here (`B2` in `impulse_consolidation_2026_12` used a different entry), so Stage 2 must explicitly test drawdown protection vs premature whipsaw (`ex-CUPID`).

### Q8. How sensitive is opportunity capture and P&L to starting capital (`₹1,00,000` vs `₹50,000`)?
**Strong structural friction at `₹50k`, masked in 2022–2026 by lucky `TRY_NEXT` path-dependent substitution (`capital_sensitivity_summary.csv`):**
- **Structural Penalties on `₹50,000`:**
  - Median target slot size halves (`₹10,815.61 -> ₹5,660.44`), halving `max_alloc_px` (`₹8,910.64 -> ₹4,441.43`).
  - Unaffordable price rejections (`SKIPPED_UNAFFORDABLE_PRICE`) jump **2.5× (`13` events / `7` symbols at `₹1L` -> `33` events / `21` symbols at `₹50k`)**, directly blocking **`6` pre-target `252d 2x` episodes (`ATGL`, `BSE`, `POWERMECH`, `SCHAEFFLER`, `SOLARINDS`, `VOLTAMP`)** vs `0` at `₹1L`! Even at `₹1L`, high-ticket leaders (`TATAELXSI` ₹7.6k, `NEULANDLAB` ₹15.6k, `DIXON` ₹17.9k, `OFSS` ₹12.8k, `FORCEMOT` ₹20.6k, `MARUTI` ₹16.7k, `POWERINDIA` ₹33.4k -> `3x` `H252` `B2=1`) were blocked.
  - Statutory **DP charge (`₹14.75/sell`) doubles as a % drag**: `₹2,832` out of `₹50,000` = **`5.66%` of initial capital (`17.16 bps` of turnover)** vs **`2.86%` (`8.70 bps`)** at `₹1L`. Total fees consumed **`9.31%`** of `₹50k` initial capital (`₹4,656 / ₹50,000`) vs `6.51%` at `₹1L`.
- **Why `CAP_50K` still returned `25.54%` CAGR (`₹1,49,677`) vs `CAP_100K` `23.12%` (`₹2,72,536`):**
  - Skipping expensive pre-target winners that later whipsawed in `CAP_100K` (`VOLTAMP -₹996`, `BSE -₹48`, `SOLARINDS -₹568`, `MCX -₹752`) freed portfolio slots at `₹50k` for `ANANTRAJ` (`P1 +₹2,591`, blocked by `B3 Slots Full` at `₹1L`), `TRENT` (`+₹1,012`), and `HAL` (`+₹381`). That gain is **idiosyncratic slot substitution noise**, NOT a systematic small-capital edge — shrinking `ex-Top3` robustness and `2x` DP drag make `₹50k` structurally fragile unless slot count / DP turnover are respected.

### Q9. How much does cash sit idle due to Bear regime (`^CRSLDX < SMA200`), intramonth exits, slot sizing, or skipped orders?
- Average invested utilization is only **`79.9%`** (`avg_open_pos = 11.98 / 15` slots, **`avg_cash_pct = 20.09%`** across all `1,197` sessions; virtually identical at `₹50k`: `12.05 / 15`, `20.64%`).
- Decomposing scheduled/catch-up decision dates (`89` total in `CAP_100K`):
  - **Bear Regime (`16 / 89` dates = `18.0%`):** Mean open slots = **`8.69 / 15` empty (`~6.3` held)** -> **`55.25%` idle cash**!
  - **Bull Regime (`73 / 89` dates = `82.0%`):** Mean open slots = **`3.07 / 15` empty (`~11.9` held)** -> **`20.10%` cash waiting on rebalance open** (mainly freed by **intramonth `STRUCTURAL_EMA100` daily exits** sitting in cash until month-end close, plus `13` `T+2` catch-up retries after gap/unaffected skips!).

### Q10. Are `HoldFix` + `portfolio_size = 15` crowding out fresh leaders (`B3`)?
**Yes — demonstrably (`6.06%` of `2x`, `15.00%` of `3x`, and `23.53%` of `504d 5x` episodes!):**
- Look at `F4` vs `F5` vs `F6` in `opportunity_capture_funnel.csv`:
  - At `252d 2x`: `148` reach Top-15 among NEW candidates (`F4`), `114` reach Top-15 INCLUDING held names (`F5`), and **`32` (`6.06%`) Top-15 new leaders (`med_ep_max_mult = 2.39x`, `#10.0` rank, `+109.3%` remaining upside)** are explicitly blocked because all `15/15` slots are filled (`B3`), including `ANANTRAJ` and `TRENT` (`₹1L` full-slot misses that `₹50k` entered).
  - At `504d 5x` (`68` elite compounders): **`16 / 68` (`23.53%`)** reached Top-15 (`med_best_rank = #8.0`, **`5.84x` median move!**) and were locked out purely by **`15/15` full slots (`B3`)**! Note carefully: `HoldFix` (`no rank-drop`) is ALSO what lets `TrendMomentumPIT` hold `CUPID (+838%)`, `TITAGARH (+310%)`, and `RVNL (+324%)` long term — so blindly lowering `rebalance_hold_rank_buffer` risks breaking long-winner retention (`R2` documented `HoldFix` lift). Any slot/turnover fix must look at **mid-month re-deployment of freed cash (`~20%` idle!)** or **weak/dead-weight slot recycling (`< +X%` stagnation)** rather than blindly dumping Top winners!

### Q11. Does non-rank-based `STRUCTURAL_EMA100` help keep multibaggers OR suffer avoidable whipsaw/late exits?
**Both sides are proven cleanly in the ledger (`exit_and_reentry_attribution.csv`):**
- **Benefit:** When trend persists cleanly (`TITAGARH +310%`, `RVNL +324%`, `APARINDS +289%`, `JINDALSAW +193%`, `KIRLOSENG +183%`, `SBC +135%`, `CUPID +838%`), `EMA100` trails multi-year compounding (**`14.71%` (`10/68`)** of all `504d 5x` captured `2x+`, `45.59%` participated!) and protects against post-peak crashes (`41.82%` of non-2x exits and `28.46%` of 2x-issuer exits had negative `126d` post-exit drift).
- **Cost:** Because `EMA100` is a single daily close cross (`< 1.00 * EMA100`, NO confirmation close / ATR hysteresis) AND re-entry requires `close >= 1.03 * EMA100` + `Supertrend` + cracking **Top-15**, **single-day volatility dips shake out `44.6%` (`58/130`) of `2x` issuers into `>= 1.5x` rebounds (`-₹22,206` net realized on early `2x`-issuer trades)** and `Rank > 15` locks out **`72.4%` (`21/29`)** of decision-window re-qualifying rebounds!

### Q12. Compare champion (`₹10`, `hist >= 226`, no CA block) vs Track 2/3 research (`₹20`, `hist >= 253`, CA quarantine)
- Differences are **small in both episode overlap (`21` `< ₹20` candidate rows across `4` episode tickers; `8` `hist 226..252` rows across `7` tickers)** and **portfolio execution (`2` of `205` actual `CAP_100K` buys: `RPOWER` at `₹14.80` and `CPPLUS` at `hist_n = 228`)**. (Note: `SBC`'s `2026-01-01` entry at `+134.8%` open return occurred above both thresholds at `₹28.20` and `hist_n = 1021`, differing from `t3_tm` only by endpoint right-censoring.)
- `Track 2 (182)` vs `Track 3 (183)` `TM_ELIG_POOL` actionable `2x` discrepancy is 100% traced to **`MIN_HIST=251` vs `253`** shifting IPO seasoning dates by 1–3 days on 9 tickers (`KAYNES|969->971` etc.) across identical exchange dates (`500..1696`).

### Q13. Which 3 root weaknesses explain the largest share of unrealized wealth creation?
1. **`W1` — Top-15 Rank Dilution & Score Volatility/Decay Tradeoff (`B5`: `78.41%` = `414/528` episodes missed, `med rank #58`):** Fixed 15-slot rank cap selects `~7.6%` of a median `196`-stock Bull pool; `R0` (`blended / vol_6m`) further gives up `~1.6–2.1 pp` `252d` return vs unnormalized `6M/12M` or `RS252` (`D7 > D10` inversion).
2. **`W2` — Premature Single-Close `EMA100` Whipsaws Without Anti-Shakeout / Re-Entry Priority (`P2+P3`: `53/72` entered `2x` episodes, `58/130` rebounded `>= 1.5x`, only `12.3%` re-entered, `94.7%` Top-3 profit concentration & `ex-Top3 = ₹2,642`):** Selling on one `< EMA100` touch turns potential `2x` compounders into `-0.31%` churn and locks them out behind `Rank > 15`.
3. **`W3` — `~20.1%` Structural Cash Drag & Intramonth Redeployment Gap + `B3` Slot Lockup (`20.1%` idle cash, `55.3%` in Bear, `23.5%` of `504d 5x` locked out by full slots):** Daily exits sit uninvested until month-end while `15/15` full-slot weeks lock out `#8–#15` leaders (`B3`), and small-capital `₹50k` suffers `2x` DP fee drag (`5.66%` vs `2.86%`) and `21` price-capped tickers (`B2`). *(Note `MANGCHEFER` / `JBMA` also flags data/corporate-action sensitivity: `-₹10,026` single-stock write-off difference!)*

### Q14. Maximum 3 Concrete Hypotheses Ranked by Expected Impact & Feasibility for Stage 2

| Priority | Hypothesis (Stage 2 Candidate Only — Not Yet Tested) | Exact Root Bottleneck Addressed | Required Control & Falsification Criteria |
| :---: | :--- | :--- | :--- |
| **H1 (Highest)** | **Two-Close / Buffer Structural Exit Hysteresis (`< 0.97*EMA100` or 2-close `< EMA100` / Chandelier floor) + Re-Entry Fast-Track / Cooldown Priority** | **`W2`** (`53/72` entered `2x` clipped early, `44.6%` rebounded `>=1.5x`, `ex-Top3 = ₹2,642`) | Must beat `B0_PROD_TM` (`23.12%` CAGR, `-29.34%` DD, `Sharpe 0.842`) on **both** `2022–2026` AND pre-2022 out-of-sample (`2007–2021`) **ex-Top3 P&L** and **MDD / Bear-market loss control** (`2022/2025` must not worsen vs `NON_2X` crash protection!). |
| **H2** | **Mid-Month Cash / Slot Utilization Unlock (Weekly or Threshold-Triggered Cash-Sweep Replacement of `open_slots > 0` without dropping healthy `HoldFix` winners) + Adaptive High-Ticket Fractional/Weight Guard Sensitivity** | **`W3`** (`20.1%` idle cash from intramonth exits, `B3` `6.06%–23.53%` slot lockups, `B2` unaffordable leaders) | Compare exact `APPROACH_3` month-end vs intramonth free-slot fill against same `mom_6m` candidates; must pass after **realistic statutory + DP fee drag** (`₹50k` & `₹1L`) and verify `Sharpe`, turnover, and `2022/2025` bear-transition whipsaw risk (`regime_below` still enforced!). |
| **H3** | **Hybrid Momentum-RS Ranking (`blended` / capped-vol or `RS252`-weighted tie-blend) vs `mom_6m` + Stale/Extended Entry Cap Sensitivity** | **`W1`** (`78.41%` `B5` rank misses, `R0 D7 > D10` vol-penalty inversion, `P3 +29.5%` extended late-entry stops) | Test causal `R0` vs fixed rank rule on both `eval_v2` (`196`-stock Bull pool) **and** untouched `BacktestEngine` (`₹1L` & `₹50k`), checking `2022–2026` AND pre-2022 `2007–2021` out-of-sample parity without parameter mining (`<= 2` pre-registered variants!). |

---

## 4. Explicit Limitations & Unresolved Uncertainties
- **Exploratory Window Overfitting Guard:** `2022-01` – `2026-10` is our repeatedly inspected exploratory window; no Stage 2 finding may be promoted without strictly separated out-of-sample verification (`2007–2021` historical panel, which is verified present in `clean_panel_execution_v2.parquet` for `1,217–1,756` symbols/year!).
- **Strict Policy Unresolved Events:** Both `JBMA (2022-02-21 fractional entitlement)` and `MANGCHEFER (2025-10-31 ended bars)` halt `strict` mode (`₹12,477` P&L / `1.25 pp` CAGR spread between `write_off` and `last_close` at `₹1L`, shifting `ex-Top3` closed P&L from `₹2,642` to `₹14,952`).
- **Tail Concentration:** `CAP_100K_bounded_write_off` closed P&L relies `94.72%` on Top-3 closed winners (`TITAGARH`, `RVNL`, `APARINDS`) plus `+₹88,432` open `CUPID` gain at `2026-10-30`.
- **Execution Assumptions:** Next-open fills with modeled `cost_model.slippage_fraction` + `limit_cap_pct=2%` + `dp_charge_sell=₹14.75`; real NSE T+1 delivery, illiquid open spread tails, and corporate-action tax timing are modeled approximations, not broker-certified fills.
- **Data-Blocked Attribution:** PIT fundamentals (`PIT v5`), PIT NSE sector classification, and true NSE exchange listing dates remain unavailable in repo caches and are excluded.
