# Live Strategy Playbook, Empirical Audit & Honest Assessment

**Strategy ID:** `live_trend_momentum_pit_50k_10slots_under1000`  
**Core Engine Class:** `TrendMomentumPITStrategy` (`src/nse_quant_lab/strategies/trend_momentum_pit.py`)  
**Execution & Accounting:** `BacktestEngine` (`src/nse_quant_lab/engine.py`) / `PaperTradingManager` (`src/nse_quant_lab/paper/manager.py`)  
**Document Date:** `2026-12-09`  
**Disclaimer:** Nothing in this document is investment advice or a guarantee of future returns. Historical backtests, even with Point-in-Time (PiT) data and realistic fees, cannot guarantee future performance.

---

## 1. Executive Verdict: How Good Is This System?

- **Compared to typical retail / GitHub / Telegram algos:** **Significantly more trustworthy**, not because of a secret indicator, but because it survives the real-world frictions and biases that break almost every retail equity script (`next-morning open fills`, `+2%` pre-open gap cap, `15 bps+` slippage, `₹14.75` DP sell charges, `STT/GST/SEBI/stamp duty`, `FY STCG tax`, liquidity floors, and `768` delisted/ended stocks).
- **Compared to institutional quant benchmarks:** **Simple, disciplined long-only equity momentum** (~`0.76` Sharpe, `-41.91%` backtested max drawdown). Expect **`15%–18%` realistic long-term CAGR** (conservative planning range below the `20.5%–22.0%` historical backtest) alongside real `-30%` to `-45%` drawdowns and multi-year periods where returns hug `Nifty 500`.
- **Job Compatibility:** **High.** Runs completely End-of-Day (`18:00 IST` alerts) with next-morning pre-open `DAY` limit orders (`09:00–09:08 IST`) and zero intraday chart watching (`~23` trades/year average on `₹50k`).

---

## 2. Exact Live Configuration & Strategy Rules

### 2.1 Production Parameters (`strategies` DB on `quantlab`)
| Parameter | Live Value | Purpose |
|---|---|---|
| `initial_capital` | `₹50,000.00` | Starting proving-ground capital |
| `portfolio_size` | `10` | Target equal-weight equity slots (`~₹5,000`/slot) |
| `max_entry_price` | `₹1,000.00` | Entry-only nominal price cap so `~₹5,000` slots afford `>= 5` whole shares |
| `rebalance_frequency` | `MONTHLY` + `Arm 2` | Scheduled on month-end close + Bear→Bull `^CRSLDX` crossover |
| `rebalance_hold_rank_buffer` | `1000` (`100 × slots`) | Disables rank-drop churn; held winners trail `EMA(100)` instead |
| `execution_mode` | `day_limit` (`+2%` cap) | Places pre-open `DAY` limit orders rounded down to NSE tick |
| `sizing_basis` | `prev_close` | Sizes integer shares from decision close (`+2%` limit + fee/slip buffer) |
| `execution_approach` | `APPROACH_3` | Cash-bounded slot sizing + Day `T+2` catch-up without oversizing |

### 2.2 Universe, Entry & Ranking Rules (Evaluated Strictly on Decision-Date Close)
1. **Liquidity & Data Hygiene:**
   - `series == "EQ"` on the decision date
   - At least `226` sessions of Point-in-Time trading history (`hist_n >= 226`)
   - 50-session median daily turnover `>= ₹10 Crore` (`adt50m >= 1.0e8`)
   - Nominal close `>= ₹10.00` (and `< ₹1,000.00` for **new** entries only)
2. **Trend & Technical Entry Filters:**
   - `Close >= 1.03 × EMA(100)` (at least 3% above 100-day EMA)
   - `Supertrend(10, 3) == +1` (bullish)
   - Valid `mom_6m` momentum score
3. **Ranking Formula (`indicators.mom_6m`):**
   - `(0.5 × 6M return + 0.5 × 12M return) / 6M annualized volatility` (highest first; ties broken by 50d median turnover).
4. **Macro Market Regime Gate (`R1` + `Arm 2`):**
   - **New entries blocked** if `Nifty 500 (^CRSLDX)` closes `< 200-day SMA` (missing/stale benchmark fails safe to Bear mode).
   - **Arm 2 Catch-Up:** When `Nifty 500` genuinely crosses from `< 200 SMA` to `>= 200 SMA`, an event-driven rebalance fills vacant cash slots at next morning's open without rotating out existing winners.

### 2.3 Hold & Exit Rules (`HoldFix` — Decoupled Exits)
- **Daily EOD Stop (`STRUCTURAL_EMA100`):** Checked every trading day after market close (`18:00 IST`). If `Close < EMA(100)`, stage a `SELL` at next morning's open (`09:15`).
- **Month-End Hold Rule (`HoldFix`):** Already-held stocks bypass `1.03 × EMA(100)`, `Supertrend`, Bear-regime entry blocks, `< ₹1,000` price caps, and momentum rank cutoffs — they remain held as long as `series == "EQ"` and `Close >= EMA(100)`.
- **Lower-Circuit Protection:** If locked down at open, exits defer cleanly to the next tradable open.

---

## 3. Verified Empirical Performance (`clean_panel_execution_v2.parquet`, `2007–2026`)

All tests below ran on `3,402` delisted-inclusive NSE symbols (`2007-01-01` to `2026-10-30`, **pessimistic `write_off` bound = `₹0` loss on permanently ended held symbols**), with `₹50,000` capital, `10` slots, `< ₹1,000` cap, `APPROACH_3`, India statutory charges, `₹14.75` DP sell charge, and annual FY STCG/LTCG tax.

### 3.1 Execution & Slippage Sensitivity (`Phase 4` & `Phase 4B`)
| Variant | Fill / Slippage / Gap Rules | Final NAV (from ₹50k) | Full CAGR | `2007–2020` | `2021–2026` | Max DD | Sharpe | Calmar | Trades |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `V0_Baseline` | `open_only`, strategy slippage | ₹28,60,291 | 22.64% | — | — | -43.37% | 0.77 | 0.52 | 469 |
| `V1_RuleParity` | `day_limit +2%`, `0 bps` slip | ₹29,05,230 | 22.74% | — | — | -41.52% | 0.79 | 0.55 | 471 |
| **`V2_LivePreOpen_15bps`** | **`day_limit +2%`, `15 bps` slip (Live)** | **₹25,93,995** | **22.04%** | **19.14%** | **35.09%** | **-41.91%** | **0.76** | **0.53** | **471** |
| `V3_SweepStress_35bps` | `day_limit +2%`, `35 bps` stress | ₹22,53,133 | 21.18% | — | — | -42.87% | 0.73 | 0.49 | 471 |

- **Gap-Cap & Same-Day Rank #11+ Fallback Sweep (`Phase 4B`):** Widening the gap cap (`+3%`, `+5%`, `Uncapped`) and same-day `Rank #11+` substitution (`20.05%`) **all failed split-half consistency** against `+2%` `CAP_2PCT_V2`.
- **Fixed-Capital Rolling Friction Drag (`Phase 4B`):** Across `20` rolling 1-year `₹50,000` windows (`mean = 23.1` trades/year), statutory + `₹14.75` DP fees cost **`1.53%/yr` of CAGR** (`₹608/yr`), vs **`0.76%–0.77%/yr`** at `₹5,00,000`.
- **15-Slot Uncapped Liquid Baseline (`R11`, `docs/RESULTS_REGISTER.md`):** **`20.50%` CAGR** (`-41.4%` Max DD, `709` trades) vs `Nifty 500` price index `9.98%` (`-64.3%` Max DD).

### 3.2 Hold-Rank Buffer Sensitivity (`Top 20/30/50/75` vs Live `1000`)
*Directly answers: "Should we sell at month-end if a stock drops out of Top 30?"*

| Buffer | Rule | Final NAV | Full CAGR | Δ vs `1000` | `2007–20` | `2021–26` | Max DD | Sharpe | Trades | Forced Drops | Turnover/Yr | Verdict |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `BUF_20` | Keep Top 20 | ₹10,80,897 | 16.77% | `-5.27 pp` | 15.52% | 23.62% | -46.10% | 0.52 | 732 | 336 | 360.6% | **REJECT** |
| `BUF_30` | Keep Top 30 | ₹14,90,454 | 18.68% | `-3.36 pp` | 17.68% | 22.22% | -42.01% | 0.60 | 585 | 172 | 288.3% | **REJECT** |
| `BUF_50` | Keep Top 50 | ₹20,86,209 | 20.71% | `-1.33 pp` | 19.01% | 26.68% | -41.91% | 0.69 | 507 | 64 | 237.8% | **REJECT** |
| `BUF_75` | Keep Top 75 | ₹21,81,651 | 20.98% | `-1.06 pp` | 19.00% | 31.76% | -41.91% | 0.71 | 495 | 40 | 228.1% | **REJECT** |
| **`BUF_1000`** | **No Rank Drop (Live)** | **₹25,93,995** | **22.04%** | **`0.00 pp`** | **19.14%** | **35.09%** | **-41.91%** | **0.76** | **471** | **16** | **209.3%** | **KEEP** |

**Conclusion:** Tightening rank cutoffs **lost monotonically in both halves (`2007–2020` and `2021–2026`)**, inflated turnover (`209% → 361%`), shook out compounding winners during short pauses (`-12.87 pp/yr` in `2021–2026` for `Top 30`), and never reduced Max DD.

---

## 4. Why Tested Challenger & Retail/Reddit Strategies Were Rejected

### 4.1 Tested Under Identical `₹50k` Live Rules (`research/audit_2026-12/run_new_eod_candidates.py` & `launch_pad_test.py`)
| Strategy | Type | Full CAGR | `2007–20` | `2021–26` | Max DD | Sharpe | Trades | Verdict |
|---|---|---:|---:|---:|---:|---:|---:|---|
| **`CHAMPION_TM_PIT`** | **Live Strategy** | **22.04%** | **19.14%** | **35.09%** | **-41.91%** | **0.76** | **471** | **KEEP** |
| `S2_52WHigh_Prox` | 52W-High rank swap | 14.17% | 7.62% | 28.10% | -44.90% | 0.47 | 485 | **REJECT** |
| `S1_Clenow_SlopeR2` | 90d exp slope × R² | 11.66% | 5.36% | 28.65% | -58.04% | 0.34 | 566 | **REJECT** |
| `S4_Donchian_50_20_Reg` | 50d high / 20d low + regime | 8.59% | 7.05% | 13.26% | -48.67% | 0.22 | 702 | **REJECT** |
| `S3_TightFlag_EOD` | EOD tight-flag breakout (`SMA20` exit) | 4.07% | 1.71% | 9.06% | -32.31% | -0.07 | 1,168 | **REJECT** |
| `Launch Pad` (`V1`–`V3`)* | `21SMA/50SMA/65EMA` within `1–3%` | 1.81%–4.74% | 3.51%–5.80% | -3.74%–4.44% | -30% to -47% | -0.29 to 0.03 | 651–1,226 | **REJECT** |
| `V4_NoBunch_Control`* | `20d High + 50 SMA` *without* MA bunch | 8.38% | 4.84% | 17.19% | -44.43% | 0.21 | 968 | **REJECT** |

*\*`Launch Pad` and `V4_NoBunch_Control` were tested on `₹5,00,000`, `10` slots, `open_only`, `15 bps`.*

### 4.2 Earlier Repo Challengers & External Audits (`docs/RESULTS_REGISTER.md`)
- **`AlphaSemivolPIT` (`R12`, `15` slots `APPROACH_3`):** `19.71%` CAGR (`-42.2%` DD) — solid parallel tracker, slightly trails `TrendMomentumPIT` (`20.50%`), `~0.86`-correlated in crashes.
- **`MinerviniStage2` (`R13`, `15` slots `APPROACH_3`):** `18.02%` CAGR (`-45.3%` DD).
- **`FIP Momentum` (`R7`):** `16.02%`; **`Pocket Pivot` (`R7`):** `10.59%`; **`UptrendPullbackMR` (`R7`):** `-20.78%`.
- **Daily Mean-Reversion (`M1_RSI2`, `M2_3DOWN`, `M3_BBLOW`, `2022–2026`):** **`0/9` passed** primary screening after slippage and delivery costs.
- **Price-Based Exit Tweaks (`E1` 2-close `< EMA100`, `E2` `< 0.97×EMA100`, `E3` accelerated re-entry):** All three **REJECTED** in Stage 3 validation (`2026-12-06`) due to worse drawdowns/Calmar and `-58%` to `-62%` paired trade degradation.

---

## 5. Survivorship Bias & Comparison to `amanpatial/nse-momentum-backtest`

`amanpatial/nse-momentum-backtest` dropped from **`39.5%` CAGR (`-48.7%` DD)** on today's Nifty 500 survivors to **`8.9%` CAGR (`-71.6%` DD)** on a 2015 Nifty 500 list followed to 2026 (`§6.9`). Why ours did not collapse the same way — and what caveats still apply to us:

1. **Why `amanpatial` broke:**
   - Ranked by raw 3-month return with no volatility normalization, no `>= ₹10` price floor, no `>= ₹10 Cr` turnover gate, no `EMA(100)`/`Supertrend` filter, no `Nifty 500 > 200 SMA` regime filter, and `Top 20 / Drop < 30` churn.
   - Bought volume-spiking dead-cat bounces in bankrupt/distressed stocks (`JPPOWER`, `JPINFRA`, `RPOWER`, `GTLINFRA`, `KSK`, `SIMPLEXINF`, `HUBTOWN`, `CASTEXTECH`) and froze the 2015 list (zero post-2015 IPOs).
2. **How ours is tested:**
   - `clean_panel_execution_v2.parquet` (`3,989` total symbols; `3,402` evaluated `2007–2026`) contains **`768` symbols ending before `2026`** — including `9` of the exact `amanpatial` distressed names (`ABGSHIP`, `AMTEKAUTO`, `CASTEXTECH`, `KSK`, `GTLINFRA`, `JPPOWER`, `RPOWER`, `HUBTOWN`, `SIMPLEXINF`) plus `DHFL`, `JETAIRWAYS`, `RELCAPITAL`, `SREINFRA`, `COX&KINGS`, `ROLTA`, and `MANGCHEFER` — and enforces `-100%` (`write_off`) on permanently halted holdings.
3. **Our Remaining Honest Limitations (`NOT 100%` Survivorship-Free):**
   - Early pre-bhavcopy failures such as `SATYAM` and `IL&FST` (`~333` once-liquid pre-bhavcopy names) remain missing from the panel.
   - `2016–2020` lagged/hugged the index (`RESULTS_REGISTER.md §5`), and long-term CAGR depends partly on big multi-bagger winners.
   - Overnight gap risk & lower-circuit risk (`EMA(100)` sells execute next morning, not intraday).

---

## 6. Live Production Snapshot (`quantlab` VPS as of `2026-12-09` Close)

- **Services:** `nse-quant-lab.service` (`active`) & `nse-quant-lab-dashboard.service` (`active`, HTTP `200` on `127.0.0.1:8787`, live strategy sorted first).
- **2026-12-09 Automated Jobs (`journalctl`):** `09:16 morning_execution`, `17:45 fulltier_ingestion`, `17:55 benchmark_ingestion`, `18:00 daily_pipeline`, `18:05 daily_portfolio_audit`, `23:00 nightly_catchup_ingestion` — all succeeded (`Exit code: 0`).
- **Live Portfolio:** NAV **₹50,308.87** (`+0.62%` since `2026-12-07` entry | Unrealized P&L **₹+252.15** | Realized P&L **₹0**) | Holdings **₹48,684.55** (`10/10` slots, `0` unpriced) + Cash **₹1,624.32** (`last_reconciled_date: 2026-12-07`).
- **Pending Orders / Alerts:** `0` pending orders for `2026-12-10` | `0` system alerts today (`ALERTS_COUNT_TODAY = 0`).

---

## 7. Capital Growth Plan & Our Honest Recommendation

### 7.1 Compounding Reality (`₹50k` Static vs `+₹10,000/month`)
| Horizon | Static `₹50k` (`15%` / `18%`) | `+₹10k/mo` (`15%`) | `+₹10k/mo` (`18%`) | Total Cash Contributed |
|---|---|---|---|---|
| 3 Years | ₹76,044 / ₹82,152 | **₹5,20,669** | **₹5,45,150** | ₹4,10,000 |
| 5 Years | ₹1,00,568 / ₹1,14,388 | **₹9,63,875** | **₹10,41,604** | ₹6,50,000 |
| 10 Years | ₹2,02,278 / ₹2,61,692 | **₹28,02,004** | **₹33,10,154** | ₹12,50,000 |
| 15 Years | ₹4,06,853 / ₹5,98,687 | **₹64,99,138** | **₹85,00,047** | ₹18,50,000 |
| 20 Years | ₹8,18,327 / ₹13,69,652 | **₹1.39 Cr** | **₹2.04 Cr** | ₹24,50,000 |

### 7.2 Clean SIP Backtest Verification (`A1b_Smooth250k`, Bug-Fixed `run_sip_scaling_backtest.py`)
All SIP arms start at `₹50,000`, park `₹10k/mo` for 3 months (`+₹30,000` at M3), then add `₹10k/mo`:
- **`FULL (2007–2026)`:** `S0_Lump50k` (**₹25,93,995**, `22.04%` XIRR) vs **`A1b_Smooth250k`** (**₹2,48,91,888**, `19.08%` TWR, **`19.82%` XIRR** vs `11.01%` matched `Nifty 500` SIP `₹83.19L`).
- **Why `A1b_Smooth250k` (`10` slots until `₹2.5L`, `max_entry_price = max(1000, slot_budget / 5)`) is preferred:** Recovered `+0.64 pp` XIRR in `2012–2016` (`14.29%`) and `+0.95 pp` XIRR (`+1.20 pp` TWR) in `2016–2020` (`17.36%` XIRR / `17.53%` TWR), while matching `A1` in `2021–2026` (`31.41%` TWR, `27.31%` XIRR vs `8.06%` Nifty 500 SIP).
- **Real-life top-up timing (`TOPUP_EVENT` log):** Top-ups occurred only during Months `4–7` while slots scaled from `₹5k` to `₹14k` (`6` top-ups total in 20 years). Once slots pass `₹15k–₹25k`, normal `EMA(100)` exits absorb `₹10k/month` organically.

### 7.3 Why You Should NOT Simply Deposit ₹10k/Month Into Dhan Today Without Accounting Support
- In the current codebase (`PaperTradingManager`):
  1. When `10/10` slots are full, extra cash sits idle until an `EMA(100)` exit opens a slot (`candidate_pool` skips held symbols).
  2. `_reconcile_cash` expects `cash == initial_capital + sum(executions)`, and `tot_ret_pct` divides `(nav - initial_capital)` by `initial_capital` — so an unlogged ₹10k deposit fires cash-drift alerts and falsely inflates `% Return` as if it were trading profit.

### 7.4 Step-by-Step Operational Plan
1. **Freeze all production code & strategy rules for the next 3 months (`quantlab` untouched):** Execution consistency matters far more than parameter tweaks.
2. **Months 1–3 (`Option C` — Prove Live Operations at `₹50,000`):**
   - Keep Dhan at `₹50,000` while parking **`₹10,000/month`** in a Direct Liquid Mutual Fund (`₹30,000` built up by Month 3).
   - Note SEBI Instant Access Facility limit: instant IMPS payout is capped at **`min(₹50,000, 90% of folio)`** per day (`₹27,000` on a `₹30,000` folio), so keep a small `~₹5,000` bank buffer in the Dhan-linked account.
3. **Month 3+ (`A1b_Smooth250k` via external Liquid Fund bucket):**
   - Implement clean deposit + XIRR accounting (`Section 8`), track Liquid Fund cash as `queued_cash`, and redeem tranches at `18:00 IST` only when a rotation slot, `Arm 2` Bull crossover, or `>= 1.25× slot_target` top-up stages Pre-Open AMOs.
   - Stay at **`10` slots until `₹2,50,000`** (`max_entry_price = max(1000, slot_budget / 5)`), then expand to **`15` uncapped slots** at `>= ₹2,50,000`.
   - Do **not** override Bear-regime cash holds (`Nifty 500 < 200 SMA`) just to force deposits into stocks.
4. **Risk Diversification Beyond Equities:**
   - Equity momentum strategies correlate `~0.86` in crashes (`RESULTS_REGISTER.md` `R5`). Keep emergency reserves / debt / gold separate rather than stacking a second equity momentum algo.

---

## 8. Month-3 Engineering Backlog (`March 2027` — Deferred Until Live Proving Ends)

Production `src/nse_quant_lab/` audit (`2026-12-09`) confirmed **zero shared mutable-dict schedule cache bugs** (`get_rebalance_schedule` builds fresh dicts on every call; `_benchmark` caches are read-only `pd.Series`). Production remains locked until Month 3 (`~March 2027`), when these `4` items are queued:

1. **`CAPITAL_DEPOSIT` / `CAPITAL_WITHDRAWAL` Ledger + TWR / XIRR Reporting:**
   - Record cash inflows/outflows cleanly (handling monthly Liquid Fund transfers & SEBI quarterly running-account sweeps) without triggering `_reconcile_cash` false alerts, plus true TWR unitization and XIRR on [dashboard.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/dashboard.py).
2. **`A1b_Smooth250k` + `queued_cash` Allocation Automation:**
   - Track external Liquid Fund cash alongside Dhan cash; keep `10` slots until `equity >= ₹2,50,000` with `max_entry_price = max(1000, slot_budget / 5)`, trigger batch top-ups on underweight qualifying held leaders (`Close >= 1.03×EMA100 & Supertrend == 1`, min `₹2,500`) only when full and `deployable_cash >= 1.25 × slot_target`, and expand cleanly to `15` uncapped slots at `₹2.5L`.
3. **Explicit Overnight `>22%` Unadjusted Corporate-Action Circuit-Breaker in `run_daily_pipeline.py`:**
   - While NSE corporate-action sync (`sync_corporate_actions`) and ingestion discontinuity rescaling (`ingest_upstox_fulltier.py`) already exist, add an explicit pipeline halt/guard before staging `STRUCTURAL_EMA100` exits if an unverified `>22%` overnight price jump/drop occurs on a held symbol (e.g., demergers).
4. **FY Realized STCG (`<= 365d`) / LTCG (`> 365d`) Tax Dashboard Summary:**
   - Surface realized financial-year short-term vs long-term gain totals in `dashboard.py` ahead of March advance-tax / FY closeout.

### 8.1 Edge-Case Coverage: Backtested vs. Month-3 Operational Spec
| # | Edge Case / Behavior | Status | Details & Month-3 Action |
|---|---|---|---|
| 1 | Bear hard-freeze, `HoldFix` & whipsaws (`2008`, `2011`, `2016`, `2020`) | **Backtested** | `Nifty 500 < 200 SMA` blocks new entries and `A1b` top-ups, trails held winners via `Close < EMA(100)`, and fires `Arm 2` on every Bull crossover (`run_sip_scaling_backtest.py`). |
| 2 | One-way slot ratchet (`10 → 15` at `₹2.5L`, no shrink on drawdown) | **Backtested** | `expanded_to_15` flips once at `pretrade_equity >= ₹2,50,000` and never reverts to `10` (`A1b_Smooth250k`, lines `430–438`). |
| 3 | Top-up skip when zero held stocks qualify as leaders | **Backtested** | `TOPUP_EVENT` skips if no underweight holding passes `Close >= 1.03 × EMA(100)` and `Supertrend == 1` (`>= ₹2,500` deficit, lines `598–618`). |
| 4 | `Arm 2` Instant-Redemption cap (`min(₹50,000, 90% of folio)`) | **Month-3 Ops Spec** | Backtest assumes 100% of `cash` is spendable at `09:00 AM`; in prolonged Bear regimes (`C1 2007–2011` averaged `41.2%` cash), split across `2–3` Liquid Fund schemes or stage `T+1` redemptions on the Bear → Bull signal evening. |
| 5 | Liquid Fund cash yield (`0.0%` assumed in backtest) | **Month-3 Ops Spec** | All backtests credit `0.0%` on idle Bear/queued cash (conservative); any real Liquid Fund yield (post-tax) is unmodeled upside. |
| 6 | Broker vs. Reserve cash split & SEBI quarterly sweeps | **Month-3 Ops Spec** | Separate `CAPITAL_DEPOSIT` (mints/burns TWR units) from `INTERNAL_TRANSFER` (`dhan_cash ↔ reserve_cash`) in `PaperTradingManager` and `dashboard.py`. |
