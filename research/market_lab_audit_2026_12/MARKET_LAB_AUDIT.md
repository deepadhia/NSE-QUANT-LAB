# Market Lab Repository — Independent Correctness, Novelty & Reusability Audit

**Target Repository:** `https://github.com/heysanjeevv/market-lab`  
**Isolated Clone Path:** `external/market-lab` (`0` upstream edits; `0` install scripts executed; `0` Learning Lab production edits)  
**Git Provenance:** Branch `main` | Commit `ba3f771802010285f248ab634fc5044daf1974ac` (`2026-12-06` audit) | License: **MIT**  
**Artifact Provenance:** Complete file hashes in [`MANIFEST.json`](MANIFEST.json); module inventory in [`MODULE_INVENTORY.csv`](MODULE_INVENTORY.csv); 23-strategy matrix in [`STRATEGY_NOVELTY_MATRIX.csv`](STRATEGY_NOVELTY_MATRIX.csv); ranked opportunities in [`REUSABILITY_MATRIX.csv`](REUSABILITY_MATRIX.csv); defect report in [`CORRECTNESS_FINDINGS.md`](CORRECTNESS_FINDINGS.md); data source table in [`DATA_SOURCE_INVENTORY.md`](DATA_SOURCE_INVENTORY.md); live 8-stock + `CUPID` sample probe in [`nse_sample_probe.json`](nse_sample_probe.json); synthetic defect tests in [`test_market_lab_defects.py`](test_market_lab_defects.py) (`4 passed in 0.90s`, [`targeted_test_results.txt`](targeted_test_results.txt)).

> [!IMPORTANT]
> **Sibling Repository Availability Scope (`HONESTY CONTRACT`):**  
> Only `https://github.com/heysanjeevv/market-lab` was cloned and audited. Probing `https://github.com/heysanjeevv/{tuned-in-markets,sectordesk,sector-desk}` returned `Repository not found`, and neither `Tuned in Markets` (`breadth.py`, `scan.py`, `lt/yf.py`, `lt/screen.py`) nor `SectorDesk docs/` exists in `external/market-lab` or the workspace. All findings below reflect verified source code in `external/market-lab` only; sibling repo specifics are explicitly **`UNAVAILABLE / UNVERIFIED`**.

---

## 1. Executive Verdict

**Market Lab is best treated as a standalone discretionary local monitor (`app.py`) plus a tiny source of targeted metadata/live-endpoint patterns — NOT as a quantitative backtesting, SMC, or historical PIT data solution.**

1. **Backtesting & SMC Engine (`REJECT — SEVERE CORRECTNESS DEFECTS`):** Its daily Swing Lab backtester (`lab/swing.py`, `lab/swing_pf.py`, `lab/swing_an.py`, `lab/swing_live.py`) suffers from verified future-outcome trade deletion (`>35%` daily jump check applied *after* simulation), same-bar close fills on `mr5`/`ema20`, same-day close-to-open cash/slot reuse, `100%` survivor-only Nifty 500 + F&O data, entry-notional-only fee calculation, post-hoc OOS cherry-picking (`OOS_exc > 0`), and current market-cap/sector retrospective profiling. Meanwhile, **19/23 daily swing strategies duplicate Learning Lab hypotheses already closed `NO GO`** (`VCP`, `Flags`, `EMA/SMA pullbacks`, `Donchian`, `Pocket Pivot`, `RS dip-buys`). Its intraday library (`lab/strategies.py` + `lab/engine.py`) confirms **`0` profitable combinations** out of `9,080+` after Indian MIS costs (`lab/report.py`).
2. **Highest-Value Reusability Discovery (`lab/research.py` + `lab/industries.py` + `sx/universe.py`):**
   - NSE's `getIntegratedFilingData` (`lab/research.py:35`) + `getSymbolData` (`sx/universe.py:62`) + `lab/industries.py` (`161` basic-industry macro explainers) provide a clean, working **current/forward (`2025+`) fundamental & 4-level industry classification interface** covering any NSE EQ stock (including non-Nifty-500 smallcaps like `CUPID`).
   - Crucially, raw NSE `getIntegratedFilingData` returns **`gfSystym`** (exact exchange timestamp) and **`gfrXbrlFname`** (direct XML filing URL), which Market Lab drops!
   - **Critical PIT Boundary:** Because `getIntegratedFilingData` begins post-SEBI Integrated Filing (`31 Mar 2025`, only **`7` quarters** deep across all probed companies), and `getSymbolData` / `results-comparision` are current/stale (`31-DEC-2024`), **it CANNOT solve Learning Lab's `2016–2024` historical PIT v5 data gaps (`R1`/`R2b`/`R3`) or delisted coverage**.

---

## 2. Repository Architecture & Isolation Findings

`external/market-lab` comprises `28` Python files (`3` exact SHA-256 duplicates where `sx/{market,smc,structure}.py` mirror `sm/{market,smc,structure}.py`), `4` vanilla HTML/JS pages (`web/*.html`), minimal runtime dependencies (`numpy`, `pandas`, `tzdata` in `requirements.txt`), and zero `.env`/credential usage.

- **Security & Operational Safety:** `install.sh` / `install.bat` create `.venv`, install `numpy`/`pandas`/`tzdata`, and immediately execute `python -m lab.setup` (`10–20 min` bulk Yahoo download + full swing backtest). Neither script was executed. `web/*.html` load external CDNs (`lightweight-charts@4.2.0` on `unpkg.com` and Google Fonts), with zero telemetry or outbound data-exfiltration endpoints. HTTP client (`sm/market.py`) uses plain `urllib.request` with `UA="Mozilla/5.0"`, `timeout=15–30s`, **zero session cookies**, and **zero retry loops** on NSE endpoints (Yahoo `bars.py` retries HTTP `429` with `90s` sleep; `sm/feed.py` & `sx/live.py` back off `120s`).
- **License vs. Data Terms:** Source code is **MIT**; however, `README.md:92-93` explicitly warns that data comes from public NSE endpoints, Yahoo Finance unofficial v7/v8 APIs, Google News RSS, and Wikipedia — each governed by external site Terms of Service prohibiting automated commercial redistribution.

*(Full 28-module mapping: [`MODULE_INVENTORY.csv`](MODULE_INVENTORY.csv).)*

---

## 3. High-Priority Audit #1: Fundamental Data Acquisition (`lab/research.py`)

We audited `lab/research.py` line-by-line and executed a bounded read-only probe ([`probe_nse_samples.py`](probe_nse_samples.py)) across **8 diverse NSE stocks** (`RELIANCE`, `TCS`, `HDFCBANK`, `BAJFINANCE`, `MARUTI`, `SUNPHARMA`, `HAL`, `TRENT`) plus non-Nifty-500 small-cap **`CUPID`** ([`nse_sample_probe.json`](nse_sample_probe.json)):

| Dimension | Verified Behavior in `lab/research.py` | Raw NSE Endpoint Reality (`nse_sample_probe.json`) |
| :--- | :--- | :--- |
| **Primary Quarterly Endpoint** | `NextApi/apiClient/GetQuoteApi?functionName=getIntegratedFilingData&symbol={sym}` (`L35`) | Works for **both** Nifty 500 and non-Nifty-500 EQ stocks (`CUPID`: `14` rows); returns INDAS, BANKING, and NBFC schemas uniformly. |
| **Historical Coverage** | Hard-sliced to `[-8:]` sorted by quarter-end (`L54`) | **Only `7` quarters exist (`31 Mar 2025 .. 30 Sep 2026`)** on every probed stock (`14` rows = `7` Consolidated + `7` Standalone). **Zero `2019–2024` or delisted coverage.** |
| **Announcement / Filing Timestamp** | **DROPPED.** Stores `date = pd.Timestamp(gfrQuaterEnded).date()` (**quarter-end date**, e.g. `2026-09-30`!) (`L49–52`) | Raw JSON **DOES include `gfSystym`** (e.g., `RELIANCE`: `'30-Oct-2026 21:32'`, `HDFCBANK`: `'17-Oct-2026 17:47'`, `HAL`: `'12-Nov-2026 15:37'`) and **`gfrXbrlFname`** (`INTEGRATED_FILING_*_WEB.xml` URL). |
| **Consolidated vs Standalone & Revisions** | Deduplicates on `gfrQuaterEnded`; prefers `Consolidated` only if `_num(gfrNetProLoss)` is non-null; keeps **first** Consolidated entry if duplicates exist (`L42–43`) | Silent Standalone mixing risk if Consolidated PAT is missing; no revision ordering (`gfSystym` ignored). Example (`TRENT` `30 Sep 2026`): row 0 Standalone PAT `₹489.65 Cr` (`EPS 9.18`) vs Consolidated `₹468.09 Cr` (`EPS 8.70`). |
| **Units & Scaling** | Divides `gfrTotalIncome`, `gfrProBefTax`, `gfrNetProLoss` by `100` (`L53`) | **Verified accurate (`Rs lakh -> Rs crore`):** e.g., `RELIANCE` `Sep 2026` `33865400 -> ₹3,38,654 Cr` income, `2955000 -> ₹29,550 Cr` PAT; `RELIANCE` TTM PAT `₹95,625 Cr` matches quote `mcap / pe` (`18,15,525 / 18.99 = ₹95,604 Cr`). |
| **Growth & TTM Math** | Sums last 4 available quarters (`L165–166`); matches `fin[-4:]` to 1-year prior month (`L168–174`) | Because only `7` quarters exist on NSE, `n_pairs = 3` (`Dec 2025` lacks `Dec 2024`!), so `g_inc`/`g_pat` cover **only 3 quarters YoY** on all probed companies. |
| **Balance Sheet / Ratios** | `NSE/results-comparision?symbol={sym}` (`L60`) for `re_debt_eqt_rat`, `re_int_ser_cov`, `re_to_dt` | **Severely stale:** returned **`re_to_dt = 31-DEC-2024`** on all 8 stocks; `de = None, icr = None` on `TCS`, `HDFCBANK`, `MARUTI`, `SUNPHARMA`; `de = 0, icr = 0` on `HAL`, `TRENT`. |
| **Classification Against Learning Lab PIT v5** | **Suitable for current fundamental research ONLY (`2025+` live screening / monitoring).** | **UNSUITABLE for `2016–2024` historical PIT backtesting.** Does NOT fix Learning Lab PIT v5's historical XBRL missing files (`4,608`), pre-2025 `R3` broadcast clock, or ended-company coverage (`D15`). Does cleanly offer a post-`Mar 2025` structured live filing feed + `gfSystym` release verification for ongoing `SQGARP` / forward watchlists if modified to preserve `gfSystym` & separate Consolidated/Standalone cleanly. |

---

## 4. High-Priority Audit #2: Sector Rotation & Industry Leadership (`sx/universe.py` & `app.py`)

Audited `sx/universe.py`, `sx/live.py`, `app.py`, and validated against live `ind_nifty500list.csv` (`500` constituents, `20` unique NSE `Industry` strings) plus our 8-stock quote probe:

1. **A. Current Sector Monitoring (`PARTIALLY VALID / USABLE AS STANDALONE`):**
   - `sx/universe.py:quote()` cleanly extracts NSE's official 4-level taxonomy (`macro`, `sector`, `industry`, `basic`) from `getSymbolData` for any EQ stock.
   - **Coverage & Mapping Gaps Observed:** `build_classification()` (`L80–97`) iterates **only Nifty 500** (`ind_nifty500list.csv`). In `SECTORS` (`L22–45`), `6` of the `20` Nifty 500 `Industry` names (`Capital Goods` partially, `Consumer Services`, `Diversified`, `Services`, `Telecommunication`, `Textiles`) lack `.sector` entries — verified live: **`TRENT` (`Consumer Services / Retailing / Speciality Retail`) mapped to `SECTORS = []`**! `Railways` (`L24–25`) hardcodes `13` symbol names.
   - **Methodological Mixing (`app.py:51–56, 75–83`):** `6` of the `20` `SECTORS` (`Railways`, `Tourism`, `Defence`, `Chemicals`, `Cap Markets`, `Cement`) have no `U.YAHOO` ticker, causing `horizon` / `sector_view` / `rank_history` to mix **cap-weighted NSE official index returns** (`today`, `w1`, `m1` via `allIndices`) with **equal-weight Nifty-500 median paths** (`sector_series` for `m3` and weekly rank history).
2. **B. Historical PIT Sector Classification (`FAIL — ZERO HISTORICAL DATA`):** Uses `classification.json` (today's snapshot overwritten every 7 days) and today's Nifty 500 CSV. Zero historical index reconstitution, zero historical re-classifications, zero delisted symbols.
3. **C. Valid Historical Sector-Rotation Research (`REJECT / UNUSABLE`):** `rank_history()` (`app.py:100–113`) computes trailing ranks over only `~70` days using current surviving sector members and mixed index/median series. **Conclusion:** Does **NOT** resolve Learning Lab's deferred `D16` (`No PIT Sector Master` blocker). Only `getSymbolData`'s 4-level parser (`quote()`) is useful for forward/live tagging beyond coarse Nifty 500 `Industry`.

---

## 5. High-Priority Audit #3: Swing Lab 23 Strategies & Backtesting Correctness

### Strategy Taxonomy & Novelty (`lab/swing.py` vs `lab/strategies.py`)

We cleanly separated **`lab/swing.py` (`23` daily CNC strategies, long-only)** from **`lab/strategies.py` + `lab/engine.py` (`39` separate intraday 5m/60m strategies, symmetric long+short via `mirror(df)`)**:

- **19 / 23 Daily Strategies (`DUPLICATE` or `MINOR VARIATION`):** `s_breakout20`, `s_breakout55`, `s_52wk`, `s_pullback20`, `s_pullback50`, `s_squeeze`, `s_nr7`, `s_inside`, `s_flag`, `s_ema_cross`, `s_golden`, `s_macd`, `s_supertrend`, `s_adx`, `s_engulf`, `s_hammer`, `s_pocket`, `s_gap_go` *(pure price gap — NO earnings provenance!)*, `s_vcp` *(docstring says `1.8 * ATR` while code executes `1.8 * atr * 2 = 3.6 * ATR`)*, and `s_rs_leader` all repeat breakout, VCP/contraction, pocket-pivot, Supertrend, pullback, or RS-dip ideas already tested (or exceeded by `TrendMomentumPIT` / `Minervini`, or closed `NO GO` in `VCP`, `Impulse+BO`, `HighRsAdr`, `Tracks 0–3`).
- **3 / 23 Genuinely Distinct Hypotheses (`GENUINELY DISTINCT — Short-Term Daily Mean Reversion`):**
  1. `s_rsi2` (`RSI(2) < 10 & Close > SMA200`)
  2. `s_3down` (`3 consecutive lower closes in uptrend`)
  3. `s_bb_low` (`Close < SMA20 - 2*SD20 & Close > SMA200`)
  - *Assessment:* Distinct from Learning Lab's trend-following champion, **but unvalidated**: Market Lab tested them using defective `mr5` same-close exits (`c[j] > sma5[j]`) on survivor-only Yahoo pickles with understated delivery friction; short-term NSE delivery trades face `~0.25%–0.35%+` statutory STT/stamp/slippage + `₹14.75` DP drag per round trip. Worth small follow-up validation **only** if explicitly approved later (`DEFERRED`).
- **39 Intraday Strategies (`lab/strategies.py`):** Confirmed `0` profitable systems across 3 years after Indian MIS costs (`lab/report.py:101`); outside Learning Lab's daily EOD focus (`E. DUPLICATE / NOT USEFUL`).

### Reproduced Backtest Engine & Portfolio Simulation Defects ([`test_market_lab_defects.py`](test_market_lab_defects.py))

| Defect ID | Exact Location | Verified Mechanism & Impact | Status |
| :--- | :--- | :--- | :---: |
| **`C1` Future Exclusion** | `lab/swing.py:258, 277` | Drops completed trades **after** `follow()` if any bar inside future `[ie..j]` moves `>35%`, altering `busy` windows retroactively. | **Reproduced (`PASSED`)** |
| **`C2` Same-Close Exit** | `lab/swing.py:238–241, 248` | `mr5` (`c[j] > sma5[j]`), `ema20` (`c[j] < ema20[j]`), & max-hold fill at bar `j` **close `c[j]`**, skipping overnight execution gap. | **Reproduced (`PASSED`)** |
| **`C3` Close-to-Open Cash Reuse & Fee Basis** | `lab/swing_pf.py:35–53` | Pops `d_out <= d` exits **before** `d` morning open buys (allowing same-day close proceeds to fund same-day open buys); charges fixed `COST` once at exit on **`entry` notional** (`0` liquidity, impact, or tax slabs); 100% Nifty 500 + F&O survivor universe. | **Reproduced (`PASSED`)** |
| **`C4` Data Snooping & Current-Mcap Profiling** | `lab/swing_live.py:158, 189–191` | Selects best exit per strategy, filters winners by **`OOS_exc > 0`** post-hoc (`cut = 2024-07-01`), promotes `VCP rr3_40`, and maps today's `mcap`/`sector` retrospectively onto 2022–2026 trades. | **Verified in Source** |
| **`C5` Entry-Day Gap & Bench Mismatch** | `lab/swing.py:232–237`; `swing_an.py:21` | `o[j] <= st` gap-down guard skips `j == ie`; `j == ie` caps target at `tgt` if `o[ie] > tgt`; `swing_an.py` pairs open-entry trades against lagged close-only survivor EW index. | **Verified in Source** |

*(Detailed line-by-line analysis: [`CORRECTNESS_FINDINGS.md`](CORRECTNESS_FINDINGS.md).)*

---

## 6. Pattern Radar, Smart Money Concepts & Research Notes

1. **Pattern Radar (`lab/swing_live.py:43–62`):** Hardcoded exclusively to the VCP `CAND` (`tight < 3.6*ATR`, within `8%` of 52w high, above `SMA200/50/20`). Pure geometry from closed VCP family.
2. **Smart Money Concepts (`sm/structure.py`, `sm/smc.py`, `sm/feed.py`):**
   - `sm/structure.py:swings()` causally delays pivots by `n` bars (`confirmed_at = t + n`) before `BOS`/`CHoCH` detection (`PASSED` truncation invariance check in `test_market_lab_defects.py`).
   - However, `sm/smc.py` **non-causally scans future candles (`after = slice(i + 1, len(d))`)** to mark `fvgs` `filled` and `order_blocks` `broken`, pruning them from `read()` (`L98–99`) so historical chart zones vanish retroactively (`PASSED` reproduction in `test_market_lab_defects.py`).
   - Constructed 5m spark bars (`sm/feed.py:137`) have **`volume = 0.0`**, and `"buyers_pct"` (`sm/smc.py:128`) is solely the share of bar volume on `close >= open` candles — **zero actual institutional/FII/DII/client-flow evidence**.
3. **Company Research Notes (`lab/research.py`, `lab/industries.py`):** Deterministic weighted scoring (`W`), 161-industry macro explainer dictionary (`IND`), and clean plain-English/SWOT rendering — **useful conceptually and for current discretionary/SQGARP screening** once stale `results-comparision` (`31-DEC-2024`), dropped `gfSystym` timestamps, and 3-pair YoY quirks are fixed.

---

## 7. Answers to All 10 Final Audit Questions

1. **How useful is Market Lab for our actual investment objectives?**
   **Low-to-moderate incremental value.** It does **not** improve our Champion `TrendMomentumPIT` strategy, fix historical PIT backtesting, or provide trustworthy backtests. Its practical value is strictly as a **standalone live dashboard (`app.py`)** plus two lightweight metadata/live-feed patterns (`getIntegratedFilingData` + `getSymbolData` 4-level industry + `lab/industries.py`).
2. **Can its fundamental data extraction resolve any of our current data limitations?**
   **No for `2016–2024` historical PIT v5 (`R1`/`D15`); Yes (partially) for `2025+` live/forward research.** NSE's `getIntegratedFilingData` returns only **`7` quarters (`31 Mar 2025 .. 30 Sep 2026`)** and lacks delisted firms, while `results-comparision` stopped at `31-DEC-2024`. However, extracting raw `gfSystym` (exchange timestamp) and `gfrXbrlFname` from `getIntegratedFilingData` gives us a clean post-`Mar 2025` live/forward quarterly filing source (including small-caps like `CUPID`) to verify `2025+` release timestamps (`R3` recent check) and support live `SQGARP` watchlists.
3. **Can its sector map improve our manual sector research?**
   **Yes, for current monitoring (`A. USE AS STANDALONE TOOL`), not for historical research (`D16`).** NSE's `getSymbolData` 4-level taxonomy (`macro/sector/industry/basic`) is richer than raw Nifty 500 `Industry`, though note `TRENT` wasn't mapped in `SECTORS`, `Railways` is hardcoded, and `6/20` sectors fall back to Nifty-500 medians instead of cap-weighted indices.
4. **Are its backtesting results trustworthy?**
   **No (`G. REJECT DUE TO CORRECTNESS ISSUES`).** Reproducible bugs (`C1`–`C5`: future `>35%` trade deletion, same-close exits, close-to-open cash recycling, survivor bias, entry-notional fees, OOS `> 0` snooping, current-mcap historical grouping) invalidate all reported CAGR, win rates, and the promoted VCP system. Note: `lab/report.py`'s negative intraday conclusion (`0` combos beat Indian MIS costs) aligns with reality despite minor engine quirks.
5. **Are any of its 23 strategies genuinely novel relative to our prior work?**
   **19/23 are duplicates/minor variations** of Learning Lab's trend/breakout/VCP/pullback work (and `s_gap_go` is price-only without earnings dates). Only **3 short-term mean-reversion entries (`s_rsi2`, `s_3down`, `s_bb_low`)** represent a distinct daily hypothesis family not separately backtested in Learning Lab — and remain unproven under realistic NSE delivery friction.
6. **Are there material look-ahead or survivorship issues?**
   **Yes — multiple verified ones:** `bad[ie:j+1].any()` post-hoc trade dropping (`swing.py:277`), `classification.json` current `mcap`/`sector` applied to `2022–2026` trades (`swing_live.py:189`), Nifty 500 + F&O survivor-only pickles (`bars.py`, `swing_pf.py`), post-hoc `OOS_exc > 0` strategy selection (`swing_live.py:158`), same-day exit cash reuse (`swing_pf.py:35`), and future-candle `fvgs`/`order_blocks` pruning (`sm/smc.py:30–67`).
7. **Which modules would save us meaningful development effort?**
   Only three lightweight pieces: (1) `lab/industries.py` (`IND` 161-industry macro explainer dictionary), (2) `lab/research.py:quarters()` rewritten to preserve `gfSystym` & `gfrXbrlFname` for `2025+` live filings, and (3) `sx/universe.py:quote()` parser for NSE's 4-level `secInfo` (`macro`/`sector`/`industry`/`basic`).
8. **Should we use Market Lab separately or integrate selected functionality?**
   **Keep it separate as an optional standalone visual tool (`A`), and extract only tiny standalone parsers/dictionaries (`B`) if needed for live `2025+` `SQGARP`/metadata.** Never import `lab/swing*`, `lab/engine`, `lab/bars`, `sm/smc`, or the HTTP dashboard server into Learning Lab.
9. **What should we explicitly ignore?**
   - Entire Swing Lab backtester/portfolio sim/scanner (`lab/swing*.py`) and its promoted VCP system.
   - Entire intraday 5m/60m engine & 39-strategy library (`lab/bars.py`, `features.py`, `engine.py`, `strategies.py`, `analyze.py`, `panel.py`, `adaptive.py`, `gaps.py`, `regime.py`).
   - Smart Money overlays (`sm/smc.py`) and synthetic `volume=0` `bars5()` claims.
   - Stale `results-comparision` (`balance()`) debt/interest metrics and `lab/research.py` without `gfSystym` & Consolidated/Standalone separation fixes.
10. **What maximum three follow-up actions are justified?**
    1. **Add an isolated `2025+` NSE Integrated Filing (`gfSystym`-aware) & `getSymbolData` 4-level taxonomy utility (Deferred / Optional):** Reuse `getIntegratedFilingData` (preserving `gfSystym` broadcast timestamp, `gfrXbrlFname`, and Consolidated-only filter) + `lab/industries.py` (`IND`) strictly for live `SQGARP` / forward watchlists and PIT v5 `2025+` release-clock cross-checks — without altering historical `2016–2024` research.
    2. **Run Market Lab unmodified locally as a visual discretionary monitor only (Zero code integration):** Optional use of `run.bat` for live Sector Map / company note lookup, ignoring Swing Lab & SMC panels.
    3. **Record Daily Mean-Reversion (`RSI(2) < 10`, `3-Down`, `BB Lower` above `SMA200`) on the `RESEARCH_BACKLOG.md` Deferred Queue (DO NOT LAUNCH):** Keep strictly deferred pending explicit future approval; do **not** run backtests now.

---

## 8. Stopping Statement

Audit complete and self-contained inside [`research/market_lab_audit_2026_12/`](.). `TrendMomentumPIT` (`E0_NATIVE`) remains unchanged, production code and databases remain untouched (`0` edits), and no new backtests, optimizations, bulk ingestions, or research tracks were launched.
