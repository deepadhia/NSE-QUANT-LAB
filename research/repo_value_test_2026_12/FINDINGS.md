# Practical Value & Predictive Feasibility Assessment: Market Lab, SectorDesk & Tuned in Markets

**Date / Common Anchor Session:** `2026-12-04` (evaluated `2026-12-06`)  
**Audited Clones (Strictly Read-Only, No Install Scripts / Production Mutations):**
- **Market Lab:** `https://github.com/heysanjeevv/market-lab` (`external/market-lab`, `main`, commit `ba3f771802010285f248ab634fc5044daf1974ac`, MIT)
- **SectorDesk:** `https://github.com/sectordesk/Market-Dashboard` (`external/Market-Dashboard`, `main`, commit `676f62d2afde2251a6fbfca856d28d646507dae0`, static `docs/` site — backend generation scripts closed/absent from repo)
- **Tuned in Markets:** `https://github.com/atomicpillar/tuned-in-markets` (`external/tuned-in-markets`, `main`, commit `7133b98806604e65b12050f6065253837a5c717f`, MIT — forks Market Lab with `21` byte-identical files, adding `breadth.py`, `scan.py`, `in_flows.py`, and `lt/*` long-term screener via Yahoo Finance)

**Authoritative Benchmark Anchor (`2026-12-04`):** `^CRSLDX` (Nifty 500) close `24,066.25` >= `SMA200` `22,825.49` (`Bull Regime`, `1w +0.49%`, `1m +5.70%`, `3m +3.63%`, `6m +6.97%`). Learning Lab `TrendMomentumPIT` (`E0_NATIVE`) qualified **`252` eligible liquid EQ stocks**.

---

## 1. Executive Summary & Practical Value Classifications

**Core Conclusion:** None of the three repositories improves our quantitative trading system (`TrendMomentumPIT`), provides trustworthy backtesting or historical PIT data, or justifies engineering integration into Learning Lab.
- **Best Standalone Visual Monitor (`GO` as standalone webpage only):** **SectorDesk** (`docs/` site) cleanly monitors full-NSE bhavcopy breadth (`r = 0.993` against Learning Lab `>=₹10 Cr` breadth over `270` sessions), emerging sub-sector setups, and recent IPOs without touching our codebase. However, its data-generation scripts are absent from GitHub and no historical predictive edge is proven (`NO` integration).
- **Best Rejected Ideas (`NO GO`):** Market Lab & Tuned in Markets' Swing Lab backtester, Smart Money overlays (`sm/smc.py`), Nifty-500-only Yahoo `lt/screen.py`, Market Lab's unverified research notes (`D/E = 0` errors, `HDFC Bank -> HDFC Life` wiki bug), and intraday 5m/60m bots.
- **Only Lightweight Technical Pattern Worth Noting (`LIMITED GO`, Strictly Optional Later):** Extracting NSE `getIntegratedFilingData`'s **`gfSystym`** exchange broadcast timestamp + `gfrXbrlFname` XML URL (`2025+` live filings only) and `getSymbolData` 4-level NSE industry tags (`macro/sector/industry/basic`), **only** after discarding Market Lab's buggy parser/scoring logic.

---

## 2. Actual Sector Discovery Test (`2026-12-04`, Section 2)

Detailed rankings: [`CURRENT_SECTOR_RANKINGS.csv`](CURRENT_SECTOR_RANKINGS.csv) & [`sector_breadth_summary.json`](sector_breadth_summary.json).

### How Method & Universe Diverge (`2026-12-04`)

| System / View | Top 5 Strongest on `2026-12-04` | Emerging / Top Climbers | Key Drivers & Coverage Diagnostics |
| :--- | :--- | :--- | :--- |
| **Market Lab / Tuned in Markets (`20 SECTORS`, Nifty 500 + Yahoo)** | `1. PSU Bank (+16.45% 1m, 90.9% >SMA50)`, `2. Bank (+15.45% 1m)`, `3. Realty (+13.48% 1m)`, `4. Fin Services (+13.31% 1m)`, `5. Pharma (+9.63% 1m)` | `Auto` (`+6.69% 1m` vs `-1.88% 3m`, `RS accel +7.32 pp`), `Realty` (`+13.48% 1m`, `90.9% >SMA50`), `Defence` (`+5.67% 1m` vs `-2.72% 3m`, `84.5%` top-2 concentration in `HAL, ZENTEC`) | **Flaws:** `Cap Markets` (`n=0` missing index), `Bank` (`0` matched via `n500_ind` in script without quote cache), **`TRENT` & 6 Nifty 500 industries unmapped**, and **`6/20` sectors mix EW stock medians with cap-weighted Yahoo indices**. |
| **SectorDesk `#all` (Official NSE Sector Indices)** | `1. Private Bank (88, ▲9)`, `2. Bank (84, ▲12)`, `3. Capital Markets (82, ▲4)`, `4. Pharma (80, ▼2)`, `5. PSU Bank (80, ▲20)` | `IT (▲23 to #18)`, `PSU Bank (▲20 to #5)`, `FMCG (▲16 to #17)`, `Bank (▲12 to #2)`, `Reits & Realty (▲11 to #15)` | Official cap-weighted NSE indices closely match Market Lab's `1m` banking/realty/pharma rankings (`PSU Bank +15.6%`, `Private Bank +15.2%`), proving Market Lab adds little over SectorDesk's NSE index table. |
| **SectorDesk `#top` & `broad` (Custom Bhavcopy Groups)** | `1. Industrial machinery (89, Hot, 10/25 leaders, "thin" support)`, `2. Textiles (82, Hot, 4/8)`, `3. Pharma (82, Hot, 12/50)`, `4. Defence & aerospace (77, Hot, 3/5)`, `5. Chemicals (64, Hot, 3/7)` | `Early` groups (`36` total, e.g. `Logistics 5/5 up 100%`, `Real estate 10/13 up 77%`, `Apparel Retail`), `avoid` losing steam (`Real estate #1 -> #6`, `Chemicals #3 -> #5`) | **Major Algorithm Divergence:** `#top` diverges sharply from `#all` because custom sub-groups score small-cap momentum leader counts (`3/5`, `4/8`, e.g., `FILATEX`, `MACPOWER`, `SIGMAADV`) rather than market-cap index returns. |
| **Common Eligible Liquid EQ (`699` stocks `>=₹10 Cr, >=226d`, 126 LL `industry` groups >=5 stocks)** | *(3M)* `1. Public Sector Bank (+11.11% 3m, 39% top-2)`, `2. Resid. Comm. Projects (+5.54% 3m)`, `3. Personal Care (+5.27% 3m, 70.2% top-2 HONASA/EMAMI)`, `4. Pharma (+4.05% 3m, 24.7% top-2)`, `5. 2/3 Wheelers (+3.15% 3m)` | `Private Sector Bank (+12.0% 1m vs +1.19% 3m)`, `Aerospace & Defence (+6.50% 1m vs +0.64% 3m, 84.5% top-2)`, `Hospital (+5.26% 1m, 100% >SMA50)` | Removing Nifty 500 ceiling + enforcing `>= ₹10 Cr` shows why `Personal Care` (`HONASA`, `CUPID` excluded if `<5` peers) & `Aerospace & Defence` (`84.5%` top-2 concentrated) look stronger in equal-weight sub-groups than in cap-weighted indices. |

---

## 3. Historical Sector-Signal Usefulness (Section 3)

Evidence file: [`HISTORICAL_SIGNAL_EVIDENCE.csv`](HISTORICAL_SIGNAL_EVIDENCE.csv).

- **Unbiased Custom Sub-Sector Testing (`Market Lab` / `SectorDesk` / `Tuned in Markets`):** **`DATA-BLOCKED`** (`0` historical point-in-time sector constituent files exist in any of the three repos).
- **Official NSE Sector Indices (`15` Yahoo NSE sector indices aligned to `^CRSLDX`, `49` monthly rebalances, `2021–2026`):**

| Signal Tested | `20d` Top3-Bot3 Spread (`pp`) | `60d` Top3-Bot3 Spread (`pp`) | `126d` Top3-Bot3 Spread (`pp`) | `20d` Top3 Chain MDD | `1m` Top3 Retention | Bull / Bear `60d` Spread |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`ML_Trail_1M_Return`** *(Market Lab `rank_history`)* | `+0.57` (`IC 0.037`) | **`+0.21`** (`IC 0.035`) | `+2.77` (`IC 0.070`) | `-17.65%` | `33.3%` | `+0.48` / `-0.65` |
| **`Emerging_RS_Change_1M_vs_3M`** | `+0.64` (`IC 0.057`) | **`-0.61`** (`IC -0.027`) | `+0.44` (`IC 0.030`) | `-13.25%` | `20.8%` | `-1.24` / `+1.46` |
| **`Baseline_Trail_3M_Return` / `RS_3M_vs_N500`** | `-0.04` (`IC 0.025`) | `+1.22` (`IC 0.063`) | `+2.37` (`IC 0.042`) | `-14.66%` | `63.2%` | `+2.68` / `-3.56` |
| **`Baseline_Trail_6M_Return`** *(Simple Baseline)* | `+0.37` (`IC 0.030`) | **`+1.63`** (`IC 0.034`) | **`+3.55`** (`IC 0.051`) | `-15.70%` | `76.4%` | `+3.42` / `-4.22` |

**Finding (Descriptive Historical Diagnostic, Not an Executable Portfolio Simulation):** Market Lab's trailing 1M index ranking (`+0.21 pp` at `60d`, `-17.65%` peak-to-trough sequence on chained uninvested 20d periods, negative in Bear markets) and `1M-vs-3M` emerging RS acceleration (`-0.61 pp` `60d`) **underperformed simple trailing 6M sector return** (`+1.63 pp` `60d`, `+3.55 pp` `126d`). Note: these chained monthly index spreads are descriptive rankings formed strictly at each historical rebalance close *before* attaching forward index returns — they are not executable portfolio simulations (no integer sizing, slippage, Indian taxes, or constituent rebalancing friction). Custom sub-sector history remains **`DATA-BLOCKED`**.

---

## 4. Actual Stock Discovery Test (`2026-12-04`, Top 20 Shortlists — Section 4)

Full candidate tables: [`CURRENT_STOCK_SHORTLISTS.csv`](CURRENT_STOCK_SHORTLISTS.csv) & [`CANDIDATE_OVERLAP.csv`](CANDIDATE_OVERLAP.csv).

| Method (`Top 20` on `2026-12-04`) | `Non-Nifty500` Stocks | `Mcap >= ₹3,000 Cr` / `ADT >= ₹10 Cr` | Median Mcap (`₹ Cr`) | Median `1M` / `3M` / `6M` Return | Median Dist. 52W High | Already Eligible in `TrendMomentumPIT` (`252` pool) | Overlap w/ `TM Top-20` (`Jaccard`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`A` Learning Lab `TrendMomentumPIT`** | **`10`** | `18/20` / `20/20` | `20,939` | `+9.7% / +33.4% / +95.7%` | `-1.66%` | `20 / 20` *(Ranks `#1..#20`)* | `20` (`1.000`) |
| **`B` Market Lab `Uptrend RS63`** | **`0`** | `20/20` / `20/20` | `37,318` | `+15.7% / +33.6% / +39.6%` | `-2.21%` | **`20 / 20`** *(Ranks `#1..#185`)* | `5` (`0.143`) |
| **`D1` Tuned in Markets `RSRating`** | **`0`** | `20/20` / `20/20` | `45,544` | `+14.7% / +21.2% / +62.3%` | `-3.05%` | `19 / 20` *(`WELCORP` failed)* | `9` (`0.290`) |
| **`D2` Tuned in Markets `Minervini 8/8`** | **`0`** | `20/20` / `20/20` | `45,544` | `+15.2% / +25.2% / +60.2%` | `-2.25%` | **`20 / 20`** *(All already in pool)* | `9` (`0.290`) |
| **`C1` SectorDesk Comparable `>=₹10 Cr` RS** | **`17`** | `14/20` / `20/20` | `6,493` | `+23.4% / +52.2% / +103.9%` | `-2.38%` | **`19 / 20`** *(`STLNETWORK` failed)* | **`11` (`0.379`)** |
| **`C2` SectorDesk Native `Plan + Top`** | **`13`** | `17/20` / `16/20` | `9,214` | `+20.2% / +35.4% / +77.7%` | `-3.84%` | `16 / 20` *(`2` recent IPOs + `2` failed)* | `5` (`0.143`) |

**Key Discovery Verdict (Cross-Sectional Snapshot Diagnostics):**
- **Market Lab (`B`) & Tuned in Markets (`D1`/`D2`) Top-20 lists sit inside Nifty 500 large/mid-caps:** Both had `0` non-Nifty-500 discoveries, whereas `TrendMomentumPIT` surfaced **10 liquid non-Nifty-500 stocks** (`SHREEJISPG`, `SBC`, `TFCILTD`, `GCSL`, `RATNAVEER`, `SETL`, `RAYMOND`, `MBAPL`, `MACPOWER`, `KRISHANA`). While all `20/20` of `B` (`RS63`) and `D2` (`Minervini 8/8`) Top-20 stocks passed `TrendMomentumPIT`'s entry eligibility on `2026-12-04`, **current candidate-pool membership overlap (`#1..#185` inside `252`) does NOT establish predictive ranking equivalence**: external rank order (`B`/`D1`/`D2`) diverges materially from `TrendMomentumPIT` Top-20 (`Jaccard = 0.143–0.290`), and snapshot overlap carries no forward return validation.
- **SectorDesk (`C1`/`C2`) surfaces overlapping small/mid-cap names (`11/20` Top-20 overlap on `C1`),** plus two recent listings (`SYMBIOTEC`, `SIGMAADV`, among `13` IPOs) excluded by Learning Lab's `MIN_HISTORY = 226` gate, and `1M`-burst sub-sector leaders (`GREAVESCOT`, `FILATEX`, `ICIL`, `STYLEBAAZA` ranking `#25–#60` in `TrendMomentumPIT`).
- **Snapshot Scope Note:** [`PROSPECTIVE_DISCOVERY_SNAPSHOT_2026-12-04.json`](PROSPECTIVE_DISCOVERY_SNAPSHOT_2026-12-04.json) preserves the champion's full `252`-stock ranked pool and the external Top-20 shortlists, **not** every external repository's complete eligible universe, full cross-sectional scores, or per-symbol missing-data audit log.

---

## 5. Fundamental Screening Validation (`12` Companies — Section 5)

Full metrics: [`FUNDAMENTAL_VALIDATION.csv`](FUNDAMENTAL_VALIDATION.csv).

1. **Market Lab (`lab/research.py`, NSE `getIntegratedFilingData` + `results-comparision` + `getSymbolData`):**
   - **Verified Strengths:** Raw `getIntegratedFilingData` returns genuine exchange filing timestamps (`gfSystym`, e.g. `30-Oct-2026 21:32` on `RELIANCE`, `11-Nov-2026 18:45` on small-cap `CUPID`) + direct XML URLs (`gfrXbrlFname`), and covers non-Nifty-500 smallcaps (`CUPID`, `RATNAVEER`). Monetary scaling (`Rs lakh / 100 = Rs crore`) aligned with Yahoo/NSE market-cap PE cross-checks across the `12` sampled symbols (note: cross-vendor NSE-vs-Yahoo agreement checks unit/order-of-magnitude consistency only and does **not** establish independent primary XBRL/filing-level accounting accuracy).
   - **Critical Failures:** (a) Limited to **`7` quarters (`31 Mar 2025 .. 30 Sep 2026`)**, yielding only **`3` YoY pairs** (no full 4-quarter TTM YoY growth); (b) discards `gfSystym`; (c) `results-comparision` is stale at **`31-DEC-2024`** on every company, returning **`D/E = 0.0` for `RELIANCE`, `HAL`, `TRENT`, `LAURUSLABS`** and `None` on `TCS`, `HDFCBANK`, `BAJFINANCE`, `MARUTI`, `SUNPHARMA`, `RATNAVEER`, `SAILIFE`, `CUPID`; (d) **zero operating cash flow** check — missed **`RATNAVEER`'s negative OCF (`-₹48.2 Cr`) and FCF (`-₹162.6 Cr`)** despite flagging `+44.4%` PAT growth!
2. **Tuned in Markets (`lt/yf.py:statements` + `lt/stock.py:ratios` + `lt/screen.py`):**
   - **Verified Strengths:** Yahoo `fundamentals-timeseries` returned `4–5` fiscal years (`FY23–FY26`) including real balance sheets and cash flows (`RELIANCE D/E = 0.44`, `TRENT D/E = 0.37`, `LAURUSLABS D/E = 0.48`, `RATNAVEER OCF = -₹48.2 Cr`, `SAILIFE FCF = -₹83.8 Cr`).
   - **Critical Failures:** (a) Quarterly Yahoo feed **erratically drops quarters** (`HDFCBANK` returned only `4` quarters skipping Q1/Q2 FY27; `TCS` `5` quarters; `RELIANCE` skipped Q2 FY26); (b) `lt/stock.py:125` hardcodes **`financial = False` for ALL Indian stocks**, treating `HDFCBANK` as a non-financial industrial (`FCF = ₹1,06,578 Cr`); (c) `lt/screen.py` runs **Nifty 500 only**, completely excluding small-caps like `CUPID` and `RATNAVEER`.
   - **Verdict vs Screener.in / Official Filings:** Neither implementation replaces `Screener.in` or manual XBRL verification for fundamental inflection / SQGARP research. Only NSE's raw `getIntegratedFilingData` (`gfSystym` + `gfrXbrlFname`) has value as an isolated `2025+` live quarterly supplement.

---

## 6. Research Note Time & SQGARP Evaluation (`5` Companies — Section 6)

Verified on `RELIANCE`, `HDFCBANK`, `TRENT`, `HAL`, `LAURUSLABS` ([`COMPANY_NOTE_EVALUATION.csv`](COMPANY_NOTE_EVALUATION.csv)):
- Runtime is fast (`1.9s–3.6s` per company in `Market Lab`; `1.66s–1.87s` in `Tuned in Markets`), **but fact-checking cost destroys the time saving**:
  1. **`HDFCBANK` Wrong Entity (`CRITICAL`):** `lab/research.py:wiki()` returned **"HDFC Life"** (an insurance subsidiary) inside HDFC Bank's research note!
  2. **False Balance-Sheet Safety (`CRITICAL`):** All 5 companies received **`10.0 / 10` Financial Health** and `"No obvious weak spot in the numbers"`, falsely labeling `RELIANCE` (`D/E 0.44`), `TRENT` (`D/E 0.37`), and `LAURUSLABS` (`D/E 0.48`) as `"Very little debt (31-DEC-2024)"`.
  3. **Misleading Valuation Claims (`CRITICAL`):** NSE `pdSectorPe` echoed the stock's own P/E (`RELIANCE` `19x vs 19x`, `HAL` `38x vs 38x`, `LAURUSLABS` `105x vs 105x`), causing Market Lab to award `LAURUSLABS` (`105x` P/E) a **`7.5 / 10` Valuation (`83 Strong`)** and miss `105x`/`96x` multiple risk in SWOT Weaknesses!
  4. **SQGARP Gaps (`5/5` Misses):** Zero **ROCE / ROE / ROIC** metrics, zero **OCF/EBITDA cash conversion** (`Reinvestment Returns` & `Cash Conversion` pillars absent in Market Lab; broken `financial=False` on `HDFCBANK` in Tuned in Markets).
- **Verdict:** **Requires MORE verification & correction than inspecting `Screener.in` directly** (`~2–3 min` to fact-check & unwind errors vs `<2 min` clean `Screener.in` scan). **Time-saving verdict: `NO GO`**.

---

## 7. Market Breadth Comparison (Section 7)

Verified across **`2,707` dated sessions (`2016-01-01 .. 2026-12-04`)** in [`breadth_historical_context.json`](breadth_historical_context.json):
- **Cross-Check (`2026-12-04`):** SectorDesk's `126`-session `p50` (`% > SMA50`) correlates **`r = 0.993`** against Learning Lab's dated `>= ₹10 Cr` EQ breadth (`r = 0.984` all EQ) across `270` aligned dates (`49.0%` vs `47.5%` all EQ / `53.3% >= ₹10 Cr`, intraday 52w highs/lows `59/25` SectorDesk vs `37/10` `>= ₹10 Cr`).
- **Context vs `^CRSLDX >= SMA200` (`2016–2026`):** `^CRSLDX` was Bullish in `74.1%` of sessions (`mean % > SMA200 = 69.8%` vs Bear `35.3%`). Only **`2.0%`** of Bull days had narrow participation (`% > SMA200 < 40%`), whereas **`12.1%` of Bear days occurred while `> 50%` of liquid stocks were already above `SMA200`** (early post-correction breadth recoveries before the cap-weighted index crossed `SMA200`).
- **Practical Verdict:** Useful **discretionary context** (especially SectorDesk's pre-built live breadth + Learning Lab's `674` liquid EQ metrics), **`NOT`** a reason to modify `^CRSLDX SMA200` or launch Track 4 without explicit approval.

---

## 8. Swing Novelty & Final Decision Summary (Sections 8, 12, 13)

- **Swing Novelty:** Excluding `19/23` duplicate/closed rules (`VCP`, `Flags`, `Breakouts`, `Pullbacks`, `Pocket Pivot`, `RS dip-buy`) and price-only `s_gap_go` (no earnings provenance), only **short-term daily mean reversion inside uptrends** (`s_rsi2`: `RSI(2) < 10 & C > SMA200`; `s_3down` / `s_bb_low`) is genuinely distinct and **causally triggered** at `t` close -> `t+1` open. However, `lab/swing.py`'s claimed results are completely untrustworthy (`>35%` future exclusion, `mr5` same-close fill, close-to-open cash reuse, survivor bias), and NSE CNC delivery friction makes low-target MR difficult. Keep **strictly deferred**.

### Answers to Final Questions (`1–9`) & Component Classifications

| # | Question | Verified Answer |
| :---: | :--- | :--- |
| **1** | **Genuine new sectors/stocks missed?** | Market Lab & Tuned in Markets: **No** (`0` non-Nifty-500 stocks; `100%` of `B` and `D2` Top-20 already inside `TrendMomentumPIT`). SectorDesk: **Marginal only** (`2` recent IPOs `<226d` + `1M`-burst sub-groups ranking `#25–#60` in `TrendMomentumPIT`). |
| **2** | **Fundamental screens accurate/actionable?** | **No.** `Market Lab` omits cash flows, has stale `31-DEC-2024` D/E=`0` errors, and `7` quarters (`3` YoY pairs). `Tuned in Markets` Yahoo feed drops quarterly periods & misclassifies banks as industrials (`lt/stock.py`). |
| **3** | **Historical predictive sector value?** | **No.** `ML_Trail_1M_Return` (`+0.21 pp` `60d`) & `Emerging_RS_Change` (`-0.61 pp` `60d`) lagged `Baseline_Trail_6M_Return` (`+1.63 pp` `60d`); custom sub-groups are **`DATA-BLOCKED`** (`0` PIT sector history). |
| **4** | **Company notes save time?** | **No.** Wrong Wiki entity (`HDFCBANK` -> `"HDFC Life"`), `10/10` health with false zero debt, and echoed `sector_pe` require more manual auditing than `Screener.in` directly. |
| **5** | **Breadth indicators practically useful?** | **Yes for manual context only** (`SectorDesk` `p50` `r = 0.993` vs LL; `12.1%` Bear recovery divergence context), without changing `^CRSLDX SMA200`. |
| **6** | **Any distinct swing hypothesis worth investigating?** | Only **`s_rsi2` / `s_3down` (short-term daily MR in uptrends)** is genuinely distinct; untrusted externally — hold **strictly deferred** unless approved later inside `BacktestEngine`. |
| **7** | **Greatest practical value repository?** | **SectorDesk (`sectordesk/Market-Dashboard`)** as a zero-install standalone visual monitor; secondarily `Market Lab`'s raw `getIntegratedFilingData` (`gfSystym` + `gfrXbrlFname`) & `getSymbolData` 4-level pattern. |
| **8** | **Is using them independently sufficient?** | **Yes.** Using SectorDesk standalone (for breadth/recent-IPO sub-group scan) + `Screener.in` + Learning Lab (`TrendMomentumPIT`) beats integrating these repos. |
| **9** | **Is any code integration justified by evidence?** | **No major integration is justified.** Do **not** build a unified dashboard or import Screener/Swing/SMC code. |

### Final Component Verdict Register (`GO` / `LIMITED GO` / `NO GO` / `DATA-BLOCKED`)
- **SectorDesk Static Dashboard (`standalone URL`):** **`GO`** *(Strictly standalone manual monitor; `NO` repo integration — backend closed/missing; custom historical rotation `DATA-BLOCKED`)*.
- **Market Lab Raw `getIntegratedFilingData` (`gfSystym` + `gfrXbrlFname`) & `getSymbolData` 4-Level + `IND` Table:** **`LIMITED GO`** *(Pattern only if ever needed for `2025+` live watchlists; `2016–2024` PIT remains `DATA-BLOCKED`)*.
- **Market Breadth Contextual Divergence Monitoring:** **`LIMITED GO`** *(Manual context via SectorDesk / existing LL DB; Track 4 remains **DEFERRED**).*
- **Daily Mean-Reversion Hypothesis (`s_rsi2` / `s_3down`):** **`LIMITED GO`** *(Concept logged **DEFERRED**; external engine **`NO GO`**).*
- **Market Lab Research Notes, `swing*.py`, `sm/smc.py`, `Tuned in Markets` `lt/*`, `scan.py`, Intraday Lab:** **`NO GO`**.
- **Unbiased Historical Sub-Sector Rotation Research:** **`DATA-BLOCKED`**.

### Maximum Three Recommended Follow-Up Actions
1. **Use SectorDesk purely as a standalone external monitor (`0` integration work):** Bookmark SectorDesk alongside `Screener.in` for daily market breadth & recent-IPO sector bursts while leaving Learning Lab untouched.
2. **Close external dashboard integration exploration (`No Unified Dashboard Build`):** Record this evaluation in `RESEARCH_BACKLOG.md` / closeout notes without importing `market-lab` or `tuned-in-markets` codebases.
3. **Optional Future Micro-Utility (`Only If Later Requested`):** If building live `2025+` fundamental/SQGARP screening later, write a tiny clean Learning Lab parser around NSE `getIntegratedFilingData` (preserving `gfSystym` + `gfrXbrlFname`) + `getSymbolData` 4-level industry tags — never reuse `results-comparision`, Market Lab's notes/scores, or Yahoo quarterly statements.

---

## 9. Methodological Scope & Interpretation Limitations (`Audit Amendment 2026-12-06`)

1. **Candidate-Pool Overlap != Ranking Equivalence:** The observation that `20/20` of Market Lab `RS63` (`B`) and Tuned in Markets `Minervini 8/8` (`D2`) Top-20 stocks sat inside `TrendMomentumPIT`'s `252`-stock eligible pool on `2026-12-04` shows eligibility inclusion only — **not** predictive ranking equivalence (`Jaccard = 0.143–0.290` vs `TrendMomentumPIT` Top-20).
2. **Historical Sector Results Are Descriptive Only:** The `2021–2026` NSE sector index metrics (`CURRENT_SECTOR_RANKINGS.csv`, `HISTORICAL_SIGNAL_EVIDENCE.csv`) summarize descriptive signal rankings formed causally at each historical decision date *before* attaching forward index returns; they are **not** executable portfolio simulations and omit trading costs, rebalancing slippage, and custom constituent history (`DATA-BLOCKED`).
3. **Prospective Snapshot Scope:** `PROSPECTIVE_DISCOVERY_SNAPSHOT_2026-12-04.json` freezes `TrendMomentumPIT`'s complete `252`-stock ranked pool and the evaluated external shortlists, but does **not** persist every external repository's complete eligible universe, full cross-sectional scores, or per-symbol missing-data audit log.
4. **Cross-Vendor Fundamental Comparisons:** Cross-checking NSE `getIntegratedFilingData` against Yahoo `fundamentals-timeseries` verifies gross unit/sign consistency and exposes overt omissions (`D/E=0`, missing cash flows, dropped quarters), **not** independent XBRL/filing-level accounting certification.
5. **Follow-Up Swing Validation:** The empirical evaluation of the three genuinely distinct daily mean-reversion strategies (`M1`, `M2`, `M3`) deferred in §8 is completed separately in [`../external_mr_validation_2026_12/FINDINGS.md`](../external_mr_validation_2026_12/FINDINGS.md).
