# EML (`EarningsMomentumLeaderPITStrategy`) — Independent Verification & Audit Dossier

**Date:** `2026-11-30`  
**Status:** Research Prototype (`scratch/` isolated; `src/nse_quant_lab/` production strategies untouched)  
**Purpose:** Self-contained verification package enabling a fresh, adversarial agent or reviewer to independently audit every rule, execution flow step, dataset provenance record, CSV ledger, and statistical claim without trusting prior summaries.

---

## 1. Strategy Rules Under Audit (Exact Implemented Specification)

Implemented in [backtest_earnings_momentum_leader.py](file:///d:/Personal%20Projects/Learning-Lab/scratch/backtest_earnings_momentum_leader.py) (`EarningsMomentumLeaderPITStrategy`) and stress-tested in [falsify_eml.py](file:///d:/Personal%20Projects/Learning-Lab/scratch/falsify_eml.py) (`EMLStressStrategy`).

| Component | Exact Rule / Formula | Code Location |
|---|---|---|
| **Universe Filter** | `series == "EQ"`, bar history `hist_n >= 200`, 50-day median turnover `eml_adt50m >= ₹10 Cr` (`100_000_000.0`), nominal price `>= ₹10.0`, exclude `204` financial symbols in [financial_symbols.json](file:///d:/Personal%20Projects/Learning-Lab/data/metadata/financial_symbols.json) | `select_entry_candidates`, L304–327 |
| **Chart Core** | Analytical `close >= eml_ema200` (`ewm(span=200, adjust=False)`), cross-sectional 6M relative strength `eml_mom_6m = close / close.shift(126) - 1.0` ranked within eligible liquid EQ stocks `rs6_pct >= 80.0` (sorted descending by `eml_mom_6m`, tie-break `eml_adt50m`) | `compute_indicators` & `select_entry_candidates`, L142–144, L337–358 |
| **Strict PIT Fundamental Gate** | `select_known_filings_asof(..., include_unproven=False, include_quarantined=False)` as of `decision_date`. Latest filing `effective_trade_date` age `<= 150` calendar days; `pbt > 0` (or `pat > 0`); prior YoY filing matched `330–390` days earlier. Passes if **EITHER** `opm_delta_bps >= +100.0` (`evaluate_operational_growth`) **OR** `pat_yoy >= +25.0%` (or turnaround: `prior_pat <= 0` and `curr_pat > 0`) | `_passes_fundamental_inflection`, L242–291 |
| **Regime & Schedule** | Monthly last trading session (`Day T` close -> `Day T+1` open) PLUS 1-day Bear-to-Bull transition catch-up when Nifty 500 (`^CRSLDX`) crosses above `200`-day SMA. Entries blocked when `^CRSLDX < 200 SMA` (`regime_below`) | `get_rebalance_schedule` & `regime_below`, L188–240 |
| **Portfolio Sizing** | `10` equal-weight slots on `₹1,00,000` initial capital, `APPROACH_3` execution (`10%` of `50d ADT` cap, `+2%` max open-gap limit cap, upper-circuit rejection, 1-day `T+2` catch-up for skipped slots, `floor_no_cash` odd-lot share flooring) | `run_arm` & [engine.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/engine.py), L579–792 |
| **Decoupled Exits** | **Zero** rebalance-rank churn (`evaluate_rebalance_exits` returns `{}`). Evaluated daily on `Day T` Close → queued for `Day T+1` Open:<br>• **Tier 1 (before peak gain `>= +20%`):**<br>  - `FIXED`: exit if `curr_gain <= -12%`<br>  - `ATR4` (candidate winner): `stop_pct = clamp(4.0 * ref_atr14 / ref_close, 12%, 20%)` computed causally from the pre-entry session (`eml_atr14` 14-day rolling TR)<br>  - `EMA100` (rejected IS): exit if `curr_gain <= -20%` or `close < eml_ema100`<br>• **Tier 2 (once peak gain `>= +20%`):** monotonic trailing stop at `max(entry_px, peak_pr * 0.75)` (`-25%` off peak, floored at breakeven)<br>• **Structural Trend:** `close < 0.98 * eml_ema200`<br>• **Post-Entry Fundamental Thesis Break:** newer filing after `entry_date` shows `opm_delta_bps < -200` **AND** (`pbt <= 0` or `pat < prior_pat`) | `evaluate_daily_exits` & `evaluate_rebalance_exits`, L360–467 |
| **Costs & Tax** | `2.0x` liquidity-tiered square-root market impact slippage (`cost_mult=2.0`, [cost_model.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/cost_model.py)) + exact Indian brokerage/STT/stamp/exchange/SEBI/GST/DP charges + annual FY `india_fy` STCG/LTCG tax settlement with loss carryforward (`deduct_annual_tax=True`) | [engine.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/engine.py) L823–881, [cost_model.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/cost_model.py) |

---

## 2. End-to-End Execution Flow (`BacktestEngine.run`)

Every single run executes chronologically inside [engine.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/engine.py) without access to future rows:

```mermaid
flowchart TD
    A["Load Price Panel + PIT Filings + ^CRSLDX Benchmark"] --> B["Causal Indicator Precompute per Symbol<br/>(eml_ema200, eml_mom_6m, eml_atr14, eml_adt50m, hist_n)"]
    B --> C["Daily Session Loop: current_date = T"]
    C --> D["STEP 0: Check Held Positions for Missing Bars & Corporate Actions<br/>(missing_held_bar_policy: strict raises MISSING_HELD_BAR)"]
    D --> E["STEP 1: Retry Pending Lower-Circuit Exits at Day T Open<br/>(Re-defer if Open=Low=Close; else fill at Open * (1 - slip))"]
    E --> F["STEP 2: Execute Queued Daily Stop/Structural/Thesis Exits at Day T Open<br/>(Defer if lower circuit; record realized trade & FIFO tax lots)"]
    F --> G{"Is Day T a Rebalance Execution Date<br/>(Month-End+1 or Regime Bull Flip+1 or Catch-Up)?"}
    G -- Yes --> H["STEP 3: Evaluate Candidates on Day d_dec (T-1 Close)<br/>1. ^CRSLDX >= 200 SMA?<br/>2. Liquid EQ, hist>=200, Close>=EMA200<br/>3. Strict PIT Filing <=150d & OPM>=+100bps OR PAT>=+25%<br/>4. Size slots = Pretrade MTM Equity / 10 at d_dec close<br/>5. Execute Buys at Day T Open if Open <= d_dec*1.02 & not Upper Circuit"]
    G -- No --> I
    H --> I["STEP 4: Daily Structural Exit Check on Day T Close<br/>(Tier 1 FIXED/ATR4 or Tier 2 -25% Peak Trail, EMA200, New PIT Break)<br/>Queue triggered symbols for Day T+1 Open"]
    I --> J["STEP 5 & 6: Mark Holdings to Day T Nominal Close &<br/>Settle Annual FY Tax on March Close (Cash + Holdings - Tax = NAV)"]
    J --> K["Write Manifested Outputs:<br/>daily_nav.csv, trades.csv, orders.csv, executions.csv, metrics.json, config.json, manifest.json"]
```

### Critical Chronological Timing Rules to Verify
1. **No Same-Bar Fill:** Signals at `Day T-1` close fill strictly at `Day T` open (`actual_open`). Signals from `evaluate_daily_exits` at `Day T` close queue into `queued_structural_exits` and execute in `STEP 2` at `Day T+1` open (which is why `-12%` / `ATR4` stops can gap down to `-28.8%` on earnings gaps).
2. **Pre-Entry `ATR4` Causality:** In `evaluate_daily_exits` ([backtest_earnings_momentum_leader.py](file:///d:/Personal%20Projects/Learning-Lab/scratch/backtest_earnings_momentum_leader.py) L391–399), `ATR4` locks `stop_pct` using `pre_entry = c_rows.loc[c_rows["date"] < entry_dt]` (`eml_atr14 / close` on decision day before `entry_date`), never post-entry ATR.
3. **Resumable vs. Strict Missing-Bar Semantics:** In `STEP 0` ([engine.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/engine.py) L144–194), `strict` raises `ValueError("MISSING_HELD_BAR: ...")` the moment a held stock's bars end. `write_off` (used strictly as a conservative lower bound on blocked sensitivity runs) writes the ended holding to `₹0` (`-100%`).

---

## 3. Code, Datasets & Checksums (Observed Inventory)

### A. Strategy, Engine, and Test Files

| Artifact | Purpose | Size (bytes) | SHA-256 Prefix |
|---|---|---:|---|
| [backtest_earnings_momentum_leader.py](file:///d:/Personal%20Projects/Learning-Lab/scratch/backtest_earnings_momentum_leader.py) | `EarningsMomentumLeaderPITStrategy` & CLI runner | 29,045 | `0e9603cc237e221b` |
| [falsify_eml.py](file:///d:/Personal%20Projects/Learning-Lab/scratch/falsify_eml.py) | `EMLStressStrategy` & 29-case falsification runner | 18,695 | `bb65d88781e67386` |
| [test_earnings_momentum_leader.py](file:///d:/Personal%20Projects/Learning-Lab/tests/test_earnings_momentum_leader.py) | 4 TDD unit tests (`4 passed in 1.10s`) | 8,830 | `ec4d83df0e53c332` |
| [engine.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/engine.py) | Production simulation engine (`BacktestEngine`) | — | Read lines 1–964 |
| [cost_model.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/cost_model.py) | Liquidity-tiered square-root slippage model | — | Read lines 1–59 |
| [pit_ingestion.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/pit/pit_ingestion.py) | `PITFinancialStore` & `select_known_filings_asof` | — | Used by EML |

### B. Underlying Datasets & Provenance Status

| Dataset | Path | Coverage / Rows | Key Columns | Size & Hash Prefix | Caveat / Audit Status |
|---|---|---|---|---|---|
| **Execution Price Panel** | [clean_panel_execution_v2.parquet](file:///d:/Personal%20Projects/Learning-Lab/external/nse_archive/clean_panel_execution_v2.parquet) | `8,367,109` rows, `3,989` symbols (`2006-01-02 → 2026-10-30`) | `symbol, date, series, open, high, low, close, volume, turnover, raw_open..raw_close, price_adjustment_factor, split_ratio, bonus_ratio, share_action_verified` | `283,612,946` B (`head4MB: 93853fae857937c6`) | Ended symbols like `MANGCHEFER` (last bar `2025-10-30`) lack `corporate_events` payout records |
| **PIT Financials (Primary IS)** | [bitemporal_financials_v3.parquet](file:///d:/Personal%20Projects/Learning-Lab/data/pit/v3/bitemporal_financials_v3.parquet) | `46,239` rows (`timestamp_known: 2018-08-10 → 2026-11-14`) | `symbol, period_ending, timestamp_known, effective_trade_date, revenue_from_ops, ebitda, pbt, pat, opm_pct, is_quarantined, timestamp_source` | `6,770,623` B (`sha256: 0a3f46b596e0029d`) | Superseded in pre-2020 coverage; left `2020` in 100% cash until `2021-01-01` |
| **PIT Financials (Unified + OOS)** | [bitemporal_financials_v5c_plus_pre2020.parquet](file:///d:/Personal%20Projects/Learning-Lab/data/pit/v5c/bitemporal_financials_v5c_plus_pre2020.parquet) | `57,953` rows (`timestamp_known: 2018-05-21 → 2026-11-14`, `period_ending: 2017-03-31 → 2026-09-30`) | Same core + `identity_status, identity_isin, ebitda_clean, opm_pct_clean, release_join_method` | `17,098,273` B (`head4MB: f11f209503afd5a0`) | Research-only dataset; per [RESEARCH_CLOSEOUT_2026-11-22.md](file:///d:/Personal%20Projects/Learning-Lab/docs/RESEARCH_CLOSEOUT_2026-11-22.md), PIT v5 failed 7 audit gates (ended-symbol filings, ST/residual panel mismatches) |
| **Financial Sector Exclusion** | [financial_symbols.json](file:///d:/Personal%20Projects/Learning-Lab/data/metadata/financial_symbols.json) | `204` symbols | `{"financial_symbols": [...]}` | `3,357` B (`sha256: e6d720a03d006be3`) | Static exclusion list |
| **Benchmark (`^CRSLDX`)** | MongoDB `stock_scanner.benchmark_ohlcv` | `7,889` rows (`1995-01-01 → 2026-11-02`) | `symbol, date, close` | Local MongoDB | Price-return index (excludes dividends per closeout doc) |

---

## 4. Saved CSVs & Full Run Ledger Directory Index

Every completed engine run saves **7 files** (`daily_nav.csv`, `trades.csv`, `orders.csv`, `executions.csv`, `metrics.json`, `config.json`, plus cryptographic SHA-256 `manifest.json`):

### A. Single-Window Baseline & Stop Runs (`backtest_earnings_momentum_leader.py`)

| Run Tag | Window & PIT File | Key Result (Post-Tax `india_fy` + `2.0x` Slip, `strict` unless noted) | Directory |
|---|---|---|---|
| `EML_10CR [FIXED]` | `2020-01-01 → 2026-10-30` (`v3`) | `OK (strict)` \| NAV `₹6,12,147.56` (`30.39%` CAGR, `-28.21%` DD, `138` trades, PF `2.13`) | [eml_EML_10CR_20261130_135221](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_EML_10CR_20261130_135221) |
| `PURE_RS_10CR [FIXED]` | `2020-01-01 → 2026-10-30` (`v3`) | `OK (strict)` \| NAV `₹4,94,143.35` (`26.36%` CAGR, `-28.20%` DD, `173` trades, PF `1.77`) | [eml_PURE_RS_10CR_20261130_135524](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_PURE_RS_10CR_20261130_135524) |
| `EML_10CR [ATR4]` | `2020-01-01 → 2026-10-30` (`v3`) | `OK (strict)` \| NAV `₹6,36,238.89` (`31.13%` CAGR, `-29.32%` DD, `100` trades, PF `2.25`) | [eml_EML_10CR_ATR4_20261130_141341](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_EML_10CR_ATR4_20261130_141341) |
| `EML_10CR [EMA100]` | `2020-01-01 → 2026-10-30` (`v3`) | `strict` **BLOCKED** (`MANGCHEFER`); `write_off` = `26.73%`, `last_close` = `28.58%` | [write_off](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_EML_10CR_EMA100_20261130_141646) / [last_close](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_EML_10CR_EMA100_20261130_141702) |
| `EML_10CR [FIXED] OOS` | `2019-01-01 → 2020-12-31` (`v5c+pre2020`) | `OK (strict)` \| NAV `₹1,63,524.79` (`27.90%` CAGR, `-19.61%` DD, `25` trades, PF `1.83`) | [eml_EML_10CR_20261130_140159](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_EML_10CR_20261130_140159) |
| `EML_10CR [ATR4] OOS` | `2019-01-01 → 2020-12-31` (`v5c+pre2020`) | `OK (strict)` \| NAV `₹1,60,753.83` (`26.81%` CAGR, `-20.59%` DD, `24` trades, PF `1.70`) | [eml_EML_10CR_ATR4_20261130_141936](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_EML_10CR_ATR4_20261130_141936) |
| `PURE_RS_10CR OOS` | `2019-01-01 → 2020-12-31` (`v5c+pre2020`) | `OK (strict)` \| NAV `₹1,32,064.79` (`14.93%` CAGR, `-19.81%` DD, `35` trades, PF `1.13`) | [eml_PURE_RS_10CR_20261130_140253](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_PURE_RS_10CR_20261130_140253) |

### B. Unified 2019–2026 Falsification Battery (`results/backtests/eml_falsification_2019_2026/`)

* **Primary strict summary (`29` scenarios, `22 OK`, `7 BLOCKED` on `MANGCHEFER`):** [falsification_summary.csv](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_falsification_2019_2026/falsification_summary.csv)
* **Conservative `-100%` write-off bounds on the `7` blocked scenarios:** [falsification_blocked_writeoff.csv](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_falsification_2019_2026/falsification_blocked_writeoff.csv)
* **Per-scenario raw ledgers:** Subdirectories `PURE_RS_BASE`, `BASE_FIXED`, `BASE_ATR4`, `FIXED_*`, `ATR4_*`, `ATRN_*` inside [eml_falsification_2019_2026](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_falsification_2019_2026) each contain their own `daily_nav.csv`, `trades.csv`, `orders.csv`, `executions.csv`, `metrics.json`, `config.json`, `manifest.json`.
* *(Note: `0`-item folders `eml_*_133537`, `133633`, `133732`, `141329` are aborted/strict-blocked stubs without ledgers.)*

---

## 5. Independent Verification Protocol (How Another Agent Should Verify This)

Have the second agent run these **5 independent checks** from scratch (do NOT skip any check):

1. **Cryptographic & Accounting Conservation Check**
   * Verify `manifest.json` SHA-256 hashes match the CSV/JSON files on disk for `BASE_ATR4` and `BASE_FIXED`.
   * Recompute NAV independently from `executions.csv` + `trades.csv` + `metrics.json["fy_tax_ledger"]` + closing prices: confirm `cash + holdings_val - tax_payable == nav` on every row of `daily_nav.csv`, and `sum(net_pnl)` reconciles with realized cashflow + ending holdings.

2. **Point-in-Time & Zero-Lookahead Forensics**
   * Join every `BUY` in [BASE_ATR4/executions.csv](file:///d:/Personal%20Projects/Learning-Lab/results/backtests/eml_falsification_2019_2026/BASE_ATR4/executions.csv) against [bitemporal_financials_v5c_plus_pre2020.parquet](file:///d:/Personal%20Projects/Learning-Lab/data/pit/v5c/bitemporal_financials_v5c_plus_pre2020.parquet): assert that the qualifying filing's `effective_trade_date < buy_date` (strictly before entry), `is_quarantined == False`, `timestamp_source` is NOT unproven, and `0 <= (d_dec - effective_trade_date).days <= 150`.
   * Spot-check the top 5 profit drivers (`CGPOWER`, `CUPID`, `APARINDS`, `ANANTRAJ`, `KALYANKJIL`) against actual public BSE/NSE filing dates (`2020–2025`) to rule out timestamp backfill in `v5c_plus_pre2020`.
   * Verify `ATR4` stop width on every initial stop trade uses **only** `eml_atr14 / close` from the bar strictly before `entry_date`.

3. **Clean-Room Strategy Re-Implementation Check**
   * Pick 3 random rebalance dates (`2020-07-20`, `2023-01-02`, `2025-09-01`) and compute `EML_10CR` candidate rankings independently directly from raw [clean_panel_execution_v2.parquet](file:///d:/Personal%20Projects/Learning-Lab/external/nse_archive/clean_panel_execution_v2.parquet) + `v5c_plus_pre2020.parquet` without importing `scratch/backtest_earnings_momentum_leader.py` or using the `1,425`-symbol pre-filter cache; verify identical top-10 candidate order and entries.
   * Re-run `pytest tests/test_earnings_momentum_leader.py -v` and extend tests for `APPROACH_3` `T+1` open vs `T+2` catch-up causality.

4. **Known Weak-Spot & Capacity Stress Check (Not Yet Run)**
   * Run `BASE_ATR4` at **`capital=1_000_000` (`₹10L`)** and **`capital=5_000_000` (`₹50L`)** in `EMLStressStrategy` to measure non-linear market impact at higher live capital vs `₹1L`.
   * Inspect why `v5c_plus_pre2020` enabled `2020` entries while `v3` stayed flat throughout `2020`, and classify `v5` unresolved PIT audit items ([PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md](file:///d:/Personal%20Projects/Learning-Lab/docs/PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md)) affecting any held or candidate ticker in `BASE_ATR4`.
   * Inspect `MANGCHEFER` (`2025-10-31`) merger/delisting ratio (`Paradeep Phosphates` swap) so `strict` mode has an explicit factual resolution rather than skipping `MANGCHEFER` or writing it off to `₹0`.

5. **Adversarial Bias Classification**
   * Explicitly review `2020–2026` hypothesis-discovery leakage (`EML` rules were formulated after inspecting `2025–2026` rockets), survivorship coverage of ended NSE symbols in `clean_panel_execution_v2`, and flat/negative performance in `2022` (`-12.0%` vs Nifty `+3.0%`) and `2025` (`-4.9%` vs Nifty `+6.7%`).

---

## 6. Copy-Paste Prompt for the Verifying Agent

> Read [AGENTS.md](file:///d:/Personal%20Projects/Learning-Lab/AGENTS.md), [RESEARCH_CLOSEOUT_2026-11-22.md](file:///d:/Personal%20Projects/Learning-Lab/docs/RESEARCH_CLOSEOUT_2026-11-22.md), and [EML_INDEPENDENT_VERIFICATION_DOSSIER_2026-11-30.md](file:///d:/Personal%20Projects/Learning-Lab/docs/EML_INDEPENDENT_VERIFICATION_DOSSIER_2026-11-30.md).  
> Treat the claimed edge of `EML [ATR4]` (`35.38%` Cal CAGR, `29.97%` ex-Top1 on `2019-05 → 2026-10` vs Nifty 500 `11.57%`) as **UNVERIFIED AND POTENTIALLY BIASED**.  
> Independently audit the code ([backtest_earnings_momentum_leader.py](file:///d:/Personal%20Projects/Learning-Lab/scratch/backtest_earnings_momentum_leader.py), [falsify_eml.py](file:///d:/Personal%20Projects/Learning-Lab/scratch/falsify_eml.py), [engine.py](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/engine.py)), run all 5 checks in Section 5 against the raw parquet files and saved CSV ledgers (including `₹10L`–`₹50L` capacity impact, PIT `effective_trade_date` leakage verification on top winners, clean-room ranking reproduction without pre-filtering, and `MANGCHEFER` merger verification), and deliver an adversarial verdict separating **VERIFIED**, **FAILED**, and **UNVERIFIED** findings.
