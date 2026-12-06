# EML (`eml_pit`) Forensic Validation Proof & Paper-Onboarding Implementation Plan

> **SUPERSEDED / DO NOT ACT ON (2026-12-02).** An independent audit and re-run contradict several "VERIFIED" labels below. The 36.03% CAGR depends on year-over-year comparisons that mix standalone and consolidated filings; with consistent bases EML returns about 19-22% CAGR with a -42% to -44% drawdown and trails `TrendMomentumPIT` in both sub-periods. The Test 1 year-by-year figures and the "3,150 vs 2,016" analysis in section 2 do not match the repo output, the "strict PBT" arm tested pre-exceptional PBT, and the 19-22 ex-top-5 row is omitted. **The implementation plan in section 3 is not recommended.** See `docs/EML_AUDIT_AND_STRATEGY_LEARNINGS_2026-12-02.md` and `docs/RESULTS_REGISTER.md` section 8.

> **Purpose:** Provide an auditable, zero-spin validation record of `EarningsMomentumLeaderPITStrategy` (`EML_ATR4_10`) for independent review, alongside the exact implementation plan locked via `/grill-me` before any `src/` or production MongoDB changes are made.
>
> **Status:** Research-validated across `2019–2026` only; **not** approved for real capital. Target deployment is strictly `mode="paper"` alongside existing active `TrendMomentumPIT` accounts.

---

## 1. Executive Honest Summary (What Is Proven vs. What Remains Unproven)

| Claim | Status | Quantitative Evidence |
|---|---|---|
| **Strategy math & execution accounting** | **VERIFIED** | Independent reconciliation in [`eml_full_reconciliation.csv`](file:///d:/Personal%20Projects/Learning-Lab/results/research/eml_forensic_v4/eml_full_reconciliation.csv) passes across all `1,861` trading days (`2019-05-01` → `2026-10-30`): max `cash + holdings - tax_payable - nav` = `₹0.00`, max FX/tax/cash drift = `₹0.0089` across ₹47,192.12 in FY taxes, `0` share-count mismatch days across `9–16` splits/bonuses. |
| **Zero price/filing lookahead** | **VERIFIED** | Causal truncation invariance passes `4/4` snapshot dates (`pd.testing.assert_frame_equal`, `task-6570`) + [`tests/test_earnings_momentum_leader.py`](file:///d:/Personal%20Projects/Learning-Lab/tests/test_earnings_momentum_leader.py). Artificial **`+15` calendar day filing delay** (`EML_ATR4_LAG15D`) scores **`36.67%` CAGR (`strict OK`, `ex3 = 28.13%`)** in `2019–2026`. |
| **Raw XBRL provenance** | **VERIFIED (`15/15`)** | Every Top-15 closed trade in [`eml_top15_xbrl_audit.csv`](file:///d:/Personal%20Projects/Learning-Lab/results/research/eml_forensic_v4/eml_top15_xbrl_audit.csv) traces to an XML file on disk (`xml_exists=True`, `xml_val_match=True`, `xml_period_ok=True`), filing age `4–87` days strictly before signal date (`13` `FILING_PUBLISHED_AT`, `1` `NSE_LISTING_BROADCAST`, `1` `NSE_INTEGRATED_CREATION`). |
| **Earnings gate beats chance & sector exclusion (`2019–2026`)** | **VERIFIED (in-era)** | On [`clean_panel_execution_v4_jsll.parquet`](file:///d:/Personal%20Projects/Learning-Lab/external/nse_archive/clean_panel_execution_v4_jsll.parquet), `EML_ATR4` (`36.03% / 37.07%`) beats `TRUE_PURE_RS_NONFIN` (`26.14% / 27.35%`, `0` fin trades) by **`+9.89 pp/yr`**, beats `38/38` valid pass-rate-matched random gates (`mean 19.22%`, `p95 26.77%`, `max 30.69%`, $p = 0.0256$), and crushes `INVERSE_EML_ATR4` (`4.76%` in `19–22`, `10.06%` in `23–26`). |
| **Full multi-cycle bear resilience (`2007–2019`)** | **UNPROVEN** | PIT XBRL data begins `2018-05-22`. In `2007–2019`, EML's pure-technical `ATR4` chassis (`TRUE_PURE_RS_NONFIN`) returned only **`6.44% / 8.93%` (`-52.16%` DD)** vs `TrendMomentumPIT`'s **`17.21%` (`18.08%` under `<= ₹1,000`)**. |
| **100% survivorship-free completeness** | **NOT CLAIMED** | Price panel omits `~333` once-liquid pre-bhavcopy symbols ([`RESULTS_REGISTER.md`](file:///d:/Personal%20Projects/Learning-Lab/docs/RESULTS_REGISTER.md)); ended-symbol DuckDB XBRL coverage is `36–74%` ([`PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md`](file:///d:/Personal%20Projects/Learning-Lab/docs/PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md)); `2025–2026` hits `MANGCHEFER` terminal disappearance (`write_off` vs `last_close` bounds reported). |

---

## 2. Reproducible Benchmark & Falsification Evidence Matrix

All runs use: `APPROACH_3`, `>= ₹10 Cr` 50d median turnover, `EQ` series, `price >= ₹10`, `india_fy` post-tax, `2.0x` liquidity-tiered slippage, `floor_no_cash`, `unverified_share_action_policy="strict"`, `Nifty 500 >= 200 SMA` entry regime gate.

### A. Primary Validation on `clean_panel_execution_v4_jsll.parquet` (`10` Slots, `2019-05-01` → `2026-10-30`)

Source: [`v4_jsll_summary.csv`](file:///d:/Personal%20Projects/Learning-Lab/results/research/eml_forensic_v4/v4_jsll_summary.csv) and [`eml_validation_nonfin_extop5.csv`](file:///d:/Personal%20Projects/Learning-Lab/results/research/eml_validation_nonfin_extop5/eml_validation_nonfin_extop5.csv)

| Arm | Capital | Cap | Strict Blocker | Final NAV (`write_off / last_close`) | CAGR (`write_off / last_close`) | `ex-Top1` | `ex-Top3` | Max DD | PF | Top-1 |
|---|---:|---|---|---:|---:|---:|---:|---:|---:|---|
| **`EML_ATR4` (`PBT>0 OR PAT>0`)** | ₹1.0L | None | `MANGCHEFER 2025-10-31` | ₹10,04,149 / ₹10,62,785 | **`36.03% / 37.07%`** | `30.81%` | `26.30%` | `-28.40%` | `2.19` | `CGPOWER(28%)` |
| **`EML_ATR4` (`PBT>0 OR PAT>0`)** | ₹60k | None | `MANGCHEFER 2025-10-31` | ₹6,04,876 / ₹6,41,869 | **`36.10% / 37.19%`** | `30.95%` | `26.69%` | `-27.60%` | `2.18` | `CGPOWER(28%)` |
| `EML_STRICT_PBT` (`PBT > 0` literal) | ₹1.0L | None | `MANGCHEFER 2025-10-31` | ₹7,19,908 / ₹7,62,784 | `30.13% / 31.13%` | `28.20% / 29.31%` | `24.57% / 25.90%` | **`-39.35%`** | — | `APARINDS` |
| `PROD_TM_10` (`TrendMomentumPIT`) | ₹1.0L | `<= ₹1k` | `MANGCHEFER 2025-10-31` | ₹6,58,101 / ₹7,04,042 | `28.58% / 29.74%` | `27.28%` | `25.17%` | `-29.40%` | `1.62` | `RVNL(9%)` |
| `PROD_TM_10` (`TrendMomentumPIT`) | ₹1.0L | None | `MANGCHEFER 2025-10-31` | ₹6,15,741 / ₹6,42,548 | `27.44% / 28.17%` | `26.03%` | `23.55%` | `-37.34%` | `1.53` | `RVNL(10%)` |
| `TRUE_PURE_RS_NONFIN` (`0` fin) | ₹1.0L | None | `MANGCHEFER 2025-10-31` | ₹5,70,140 / ₹6,12,325 | `26.14% / 27.35%` | `20.54%` | `15.97%` | `-32.39%` | `2.05` | `CGPOWER(35%)` |

*(Note: Adding `<= ₹1,000` entry cap to `EML_ATR4_10` on `v2` dropped CAGR to **`25.96%–27.31%`** (`-38.9%` DD, only `11.9%` in `2019–2022`), so `EML` must run **without** a share-price cap while `TrendMomentumPIT` handles capped small capital.)*

### B. Adversarial Stress & Anti-Bias Battery

1. **Sub-Period Split (`2019–2022` vs `2023–2026`, standalone fresh ₹1L):**
   - `19–22` (`strict OK`): `EML_ATR4` **`29.85%`** (`ex3 = 17.11%`) vs `TRUE_PURE_RS_NONFIN` `24.35%` vs `PROD_TM_10` `20.33%` (`ex3 = 9.65%`) vs `INVERSE_EML_ATR4` **`4.76%`** (`ex3 = -2.16%`, PF `0.75`).
   - `23–26`: `EML_ATR4` **`38.06% / 40.48%`** (`ex3 = 25.11%`, DD `-24.04%`) vs `TRUE_PURE_RS_NONFIN` `35.32% / 38.01%` vs `PROD_TM_10` `34.82% / 36.36%` (`ex3 = 27.55%`, DD `-30.07%`) vs `INVERSE_EML_ATR4` **`10.06%`** (`ex3 = -8.58%`, DD `-40.64%`).
2. **Release-Clock Leak Test (`EML_ATR4_LAG15D`, `+15` cal days delay on every filing):**
   - `19–26` (`strict OK`): **`36.67%`** (`ex1 = 31.88%`, `ex3 = 28.13%`, DD `-28.05%`, PF `2.50`).
   - `23–26` (`strict OK`): **`43.27%`** (`ex1 = 39.81%`, `ex3 = 32.33%`, DD `-26.74%`, PF `2.06`).
   - Confirms return does **not** rely on intraday broadcast-clock leakage.
3. **Pass-Rate-Matched Random-Gate Null (`Test 2`, 40 predeclared seeds in [`test2_null_runs.csv`](file:///d:/Personal%20Projects/Learning-Lab/research/eml_edge_test_2026-11-30/test2_null_runs.csv)):**
   - `38 / 38` valid seeds (`2` blocked on `SHANKARA 2025-09-24`) lost to actual `EML BASE_ATR4` (`35.38%`): Null Mean `19.22%`, Median `18.39%`, `p95 = 26.77%`, Max `30.69%`; `ex3` Null Mean `8.83%`, `p95 = 18.11%` vs EML `25.62%`. Empirical one-sided $p = 0.0256$ (worst-case bound if both blocked seeds exceeded `35.38%`: $p = 0.0732$).
4. **Cross-Sectional `Test 1` Decomposition ([`test1_rows.csv`](file:///d:/Personal%20Projects/Learning-Lab/research/eml_edge_test_2026-11-30/test1_rows.csv), `5,977` regime-on rows):**
   - Overall winsorized 6m fwd pass–fail spread: **`+4.41 pp`** (95% CI `[+1.79, +7.05]`), positive excluding Top-5 winners (`+3.80 pp`, CI `[+1.21, +6.48]`).
   - Restricting strictly to stocks WITH fresh `<= 150d` filings (`PASS_GATE` `3,150` rows vs `FAIL_FUNDAMENTAL` `2,016` rows, removing missing/stale filings): **`+4.30 pp`** (`+2.76 pp` median), proving missing/ended filings did not manufacture the spread.
   - **Disclosed weakness:** Year-by-year `PASS - FAIL` spread was `+16.9, +14.1, +7.5, +2.1 pp` (`2019–2022`) and flat **`-3.7, 0.0, +0.5 pp`** in `2023–2025`.
5. **Full Re-Simulation Excluding Top-5 Multibaggers (`CGPOWER`, `CUPID`, `APARINDS`, `ANANTRAJ`, `KIRLOSENG` removed):**
   - `19–26`: `EML_EX_TOP5` `16.13% / 18.11%` (**Max DD `-50.33%`**) vs `PROD_TM_EX_TOP5` `14.47% / 15.86%` (`-42.32%` DD).
   - `23–26`: `EML_EX_TOP5` `20.83% / 24.49%` (`-36.64%` DD) vs `PROD_TM_EX_TOP5` `11.56% / 13.58%` (`-41.13%` DD).
6. **Top-15 Trades Audit Catch (`CGPOWER`):**
   - Spec docstring stated `PBT > 0`, whereas [`backtest_earnings_momentum_leader.py`](file:///d:/Personal%20Projects/Learning-Lab/scratch/backtest_earnings_momentum_leader.py#L264) checks `if pbt <= 0 and pat <= 0` (`PBT > 0 OR PAT > 0`). On `2021-01-01`, `CGPOWER` (`28%` of net PnL) qualified on `2020-09-30` (`OPM +538.1 bps`, `PAT +109.37 Cr`, `PBT -37.45 Cr`). Per `/grill-me`, **the explicit turnaround rule (`PBT > 0 OR PAT > 0`) is retained and accurately documented**.

### C. Commands for Independent Verification

```powershell
# 1. Re-run v4_jsll validation + Top-15 XBRL audit + 1,861-day cash/tax/split reconciliation
python scratch/forensic_validate_eml_v4.py

# 2. Re-run Test 1 cross-sectional edge & bootstrap
python research/eml_edge_test_2026-11-30/test1_crosssection.py

# 3. Inspect saved 40-seed Test 2 null outputs
#    research/eml_edge_test_2026-11-30/test2_null_runs.csv
# 4. Run full unit suite on existing EML rules (will switch imports to src/ during onboarding)
pytest tests/test_earnings_momentum_leader.py -v
```

---

## 3. Locked Implementation & Onboarding Plan (`/grill-me` Specification)

### Locked Decisions
- **Role:** `mode="paper"` only (alongside existing `TrendMomentumPIT`, `Minervini`, and `AlphaSemivol` accounts).
- **Accounts:**
  1. `eml_pit`: **₹1,00,000**, `10` slots, `No Price Cap` (`rebalance_hold_rank_buffer=1000` / `1500` — zero rank drops)
  2. `fwd_eml_pit_60k_10slots_nocap`: **₹60,000**, `10` slots, `No Price Cap` (small-capital live budget mirror; validated `36.10%`)
- **Turnaround rule:** Explicit **`PBT > 0 OR PAT > 0`** (matching the validated `36.03%` backtest & docstring updated to match code).
- **XBRL data scope:** Only recent ~2+ years (`2024-01-01` → current) seeded into MongoDB `pit_financials` (sufficient for `<= 150d` latest filing + `330–390d` YoY prior quarter), caught up from `2026-11-17 → today` and updated incrementally.
- **Sync isolation:** Decoupled sync script [`scripts/sync_pit_financials.py`](file:///d:/Personal%20Projects/Learning-Lab/scripts/sync_pit_financials.py) on a separate schedule; `run_daily_pipeline.py` reads MongoDB `pit_financials` read-only and raises a fail-loud staleness error/alert **only for `eml_pit` accounts**, never blocking `TrendMomentumPIT`.

---

### Workstream 1 — Graduate `eml_pit` into Production `src/`

- **Create `src/nse_quant_lab/strategies/eml_pit.py` (`@register_strategy("eml_pit")`):**
  - Move `EarningsMomentumLeaderPITStrategy` from `scratch/backtest_earnings_momentum_leader.py` (delete duplicate class in research after graduation per [`STRATEGY_ONBOARDING_AND_PARITY_PLAYBOOK.md`](file:///d:/Personal%20Projects/Learning-Lab/docs/STRATEGY_ONBOARDING_AND_PARITY_PLAYBOOK.md) §3B).
  - Unconditionally compute formula-specific columns declared in `required_indicator_columns` (`eml_ema200`, `eml_ema100`, `eml_mom_6m`, `eml_atr14`, `eml_adt50m`, `eml_adt_prev`, `eml_sig_prev`, `series`, `hist_n`) with **zero** `if "col" not in out.columns:` guards (`test_production_invariants.py`).
  - Fix `exclude_financials`: enforce `financial_symbols.json` directly inside `select_entry_candidates()` regardless of `require_fundamental_gate`.
  - Document `PBT > 0 OR PAT > 0` explicitly in the class/method docstring.
  - Load `pit_financials_store` cleanly from injected dict (tests/backtest) or read-only MongoDB `pit_financials` helper (paper pipeline), **failing loudly** if Mongo/store is empty or stale instead of swallowing errors (`except Exception: pass` forbidden).
  - Expose `compute_position_stop(pos, known_rows, known_filings)` returning `(stop_price, stop_reason, tier_metadata)` cleanly so `BacktestEngine` and `PaperTradingManager` share identical exit logic.
- **Exports:** Update [`src/nse_quant_lab/strategies/__init__.py`](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/strategies/__init__.py) and `src/nse_quant_lab/__init__.py`.

---

### Workstream 2 — MongoDB `pit_financials` Store & Decoupled XBRL Sync (`scripts/sync_pit_financials.py`)

- **MongoDB Collection `pit_financials`:**
  - Unique composite key: `(symbol, period_ending, source_file_sha256)` (additive collection, zero mutation to existing collections).
  - Fields matching `PITFinancialStore` + `v5c` corrected margins (`revenue_from_ops`, `ebitda`, `ebitda_clean`, `opm_pct`, `opm_pct_clean`, `pbt`, `pat`, `eps`, `effective_trade_date`, `timestamp_known`, `timestamp_source`, `is_quarantined`, `basis`, `period_ending`, `source_file_sha256`, `synced_at`).
- **New Script `scripts/sync_pit_financials.py`:**
  1. `--seed-from-parquet`: Upserts `effective_trade_date >= 2024-01-01` (`~18–25k` rows) from `data/pit/v5c/bitemporal_financials_v5c_plus_pre2020_plus_recent.parquet` idempotently into `pit_financials`.
  2. `--sync-live`: Invokes [`scripts/download_nse_integrated.py`](file:///d:/Personal%20Projects/Learning-Lab/scripts/download_nse_integrated.py) (`--from-date <last_synced - 7d> --strict`) for active NSE liquid symbols, parses new XMLs using the `v5c` clean-OPM/ebitda extractor (`opm_clean` excluding other income/exceptionals), runs `PITFinancialStore` chronological quarantine checks, and upserts valid records into MongoDB `pit_financials` + records a sync heartbeat in a metadata doc (`db.pit_sync_status` or `db.portfolio_leases`/audit collection).
- **Staleness Guard:** When loading `eml_pit` in `run_daily_pipeline.py`, check latest sync heartbeat (`max_sync_age_days`, e.g., `<= 14` days, or fail loudly with `EML_PIT_STORE_STALE` inside `run_strategy_pipeline` ONLY for `eml_pit`, returning a non-zero problem for `eml_pit` while allowing `TrendMomentumPIT` / `Minervini` / `AlphaSemivol` runs to finish unaffected).

---

### Workstream 3 — Wire Dynamic Stops & Telemetry in `PaperTradingManager` + `PositionModel`

- Inspect & extend [`src/nse_quant_lab/db/models.py`](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/db/models.py#L55-L76) and [`src/nse_quant_lab/paper/manager.py`](file:///d:/Personal%20Projects/Learning-Lab/src/nse_quant_lab/paper/manager.py#L737-L782):
  - Persist/update dynamic `stop_loss_price` & `stop_buffer_pct` cleanly via strategy-provided stop state:
    - Unproven (`peak_gain < +20%`): `max(-disaster_stop 20%, min(-12%, -4 * ATR14 / entry_close))` AND `0.98 * EMA200`.
    - Proven (`peak_gain >= +20%`): `max(entry_close_basis, peak_close * 0.75, 0.98 * EMA200)`.
    - Mark fundamental thesis break reason in `exit_signals` / alerts (`FUNDAMENTAL_THESIS_BREAK_<bps>`).
  - Preserve **strict split/bonus parity**: `position_close_state(pos, known_rows)` applies `price_adjustment_factor` identically across `BacktestEngine` and `PaperTradingManager`, and `applied_actions` continues gating corporate actions once.

---

### Workstream 4 — Operational Scripts & Account Defaults

Wire `"eml_pit"` into all four Playbook Step 3 scripts (verified by `test_every_pit_strategy_is_wired_into_all_operational_scripts` in [`tests/test_production_invariants.py`](file:///d:/Personal%20Projects/Learning-Lab/tests/test_production_invariants.py#L110-L115)):
1. [`scripts/execute_paper_orders.py`](file:///d:/Personal%20Projects/Learning-Lab/scripts/execute_paper_orders.py#L34): Add `"eml_pit"` to `PIT_STRATEGY_IDS`.
2. [`scripts/run_daily_pipeline.py`](file:///d:/Personal%20Projects/Learning-Lab/scripts/run_daily_pipeline.py#L41): Add `"eml_pit"` to `is_pit` (inject Mongo `pit_financials` store ONLY for `"eml_pit"` / `"pead_pit"`, isolate sync staleness errors per-strategy so other strategies are never blocked).
3. [`scripts/manage_strategy.py`](file:///d:/Personal%20Projects/Learning-Lab/scripts/manage_strategy.py#L73): Add `"eml_pit"` (`default portfolio_size=10`, `rebalance_hold_rank_buffer=1000` when omitted, `max_entry_price=None`).
4. [`scripts/verify_production_health.py`](file:///d:/Personal%20Projects/Learning-Lab/scripts/verify_production_health.py#L59): Add `"eml_pit"` to `pit_strategies` + verify `pit_financials` doc count (`> 0`) and sync freshness when an `eml_pit` account is `ACTIVE`.

---

### Workstream 5 — Automated Verification & Parity Gate

Before any `manage_strategy.py --init` runs in MongoDB:
1. Update [`tests/test_earnings_momentum_leader.py`](file:///d:/Personal%20Projects/Learning-Lab/tests/test_earnings_momentum_leader.py) to import `EarningsMomentumLeaderPITStrategy` directly from `nse_quant_lab.strategies.eml_pit` (add unit tests for `PBT > 0 OR PAT > 0` turnaround, strict `exclude_financials`, fail-loud missing PIT store, and sync staleness error).
2. Add `"eml_pit"` to parametrized suites in `tests/test_order_id_isolation.py` and `tests/test_backtest_paper_parity.py` (covering **both** replay path with EOD bar present **and** `09:16` live-quote path with execution bar omitted, verifying 1-for-1 share counts and `< 1e-5` NAV delta).
3. Add targeted unit tests for `scripts/sync_pit_financials.py` (mocked XML parse + idempotent upsert + `v5c` OPM integrity, zero network).
4. Run mandatory gates:
   ```powershell
   pytest tests/test_production_invariants.py tests/test_paper_failure_modes.py tests/test_order_id_isolation.py tests/test_backtest_paper_parity.py tests/test_earnings_momentum_leader.py -v
   pytest -m "not live_upstox" -q
   ```

---

### Workstream 6 — Paper Account Rollout (Strictly After Gates Pass)

```powershell
# 1. Seed MongoDB pit_financials (>= 2024-01-01) and run initial incremental catch-up
python scripts/sync_pit_financials.py --seed-from-parquet --sync-live

# 2. Initialize both paper accounts (No Price Cap, 10 slots)
python scripts/manage_strategy.py --strategy eml_pit --init --capital 100000 --portfolio-size 10
python scripts/manage_strategy.py --strategy fwd_eml_pit_60k_10slots_nocap --strategy-class eml_pit --init --capital 60000 --portfolio-size 10

# 3. Verify production health (5 pre-flight checks)
python scripts/verify_production_health.py
```

---

## 4. Open Pre-Implementation Checkpoints for Reviewer / User Approval

1. Confirm the writeup & independent verification commands in Section 1–2 meet your bar once verified.
2. Confirm you approve executing **Workstreams 1–5** (editing `src/`, `scripts/`, `tests/` cleanly under TDD, plus adding MongoDB `pit_financials`) before initializing any `eml_pit` paper accounts.
