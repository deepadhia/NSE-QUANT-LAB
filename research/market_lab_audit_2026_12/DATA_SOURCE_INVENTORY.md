# Market Lab Data Source Inventory & Usage Audit

Verified directly against source files in `external/market-lab` (commit `ba3f771802010285f248ab634fc5044daf1974ac`) and bounded live probes recorded in [`nse_sample_probe.json`](nse_sample_probe.json).

---

## 1. External Network Endpoints Inventory

| Endpoint / Source | Caller Module & Function | Purpose | Refresh / Cache | Credentials / Rate-Limit Behavior | Legal / Usage & Historical Scope Restrictions |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `https://www.nseindia.com/api/NextApi/apiClient/GetQuoteApi?functionName=getIntegratedFilingData&symbol={sym}` | `lab/research.py:quarters()` (`L35`) | Last quarters' P&L (`gfrTotalIncome`, `gfrProBefTax`, `gfrNetProLoss`, `gfrErnPerShare`, `gfrConsolidated`) | Cached inside per-stock `data/research/{sym}.json` (`12h` TTL) | Public NSE JSON; `UA="Mozilla/5.0"`, `timeout=20s`, **no cookie warmup or retry** | **Only 7 quarters (`31 Mar 2025 .. 30 Sep 2026`) verified across all 8 sample stocks + `CUPID`** (post-SEBI Integrated Filing start); lacks `2019–2024` and delisted stocks. Also check NSE website Terms of Use for non-personal/redistribution use. |
| `https://www.nseindia.com/api/results-comparision?symbol={sym}` | `lab/research.py:balance()` (`L60`) | Older `D/E` (`re_debt_eqt_rat`), `ICR` (`re_int_ser_cov`), interest, depreciation | Cached `12h` in `research/{sym}.json` | Public NSE JSON; `timeout=20s`, silent `except Exception: return {}` | **Severely stale:** returned `re_to_dt = 31-DEC-2024` across all 8 probed stocks; `de=None, icr=None` on `TCS`/`HDFCBANK`/`MARUTI`/`SUNPHARMA`, `de=0, icr=0` on `HAL`/`TRENT`. |
| `https://www.nseindia.com/api/NextApi/apiClient/GetQuoteApi?functionName=getSymbolData&marketType=N&series=EQ&symbol={sym}` | `sx/universe.py:quote()` (`L62`) | NSE 4-level industry taxonomy (`macro`, `sector`, `industryInfo`, `basicIndustry`), `pdSymbolPe`, `pdSectorPe`, `mcap`, `ffmc`, `deliveryToTradedQuantity`, `high52`/`low52`, `ltp` | `classification.json` refreshed every `7d` (`L83`); live chart quote `30s` cache (`app.py:291`) | Public NSE JSON; `0.25s` sleep in `build_classification` loop; **no retries** | **Current point-in-time snapshot only** (`0` historical sector/PE/mcap time series; excludes delisted companies). |
| `https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv` | `sx/universe.py:nifty500()` (`L57`), `lab/bars.py:universe()` (`L30`), `sm/feed.py:industries()` (`L72`) | Constituent list (`Company Name`, `Industry`, `Symbol`, `Series`, `ISIN`) | Refreshed at boot (`app.py:447`) and daily in `sm/feed.py` | Public NSE Archives CSV | **500 current survivors (`20` coarse `Industry` labels)**; introduces survivorship bias if used for historical backtesting (`lab/swing.py`, `lab/bars.py`). |
| `https://www.nseindia.com/api/NextApi/apiClient/marketWatchApi?functionName=getIndicesData&symbol={index}` | `sx/live.py:watch()` (`L45`), `sm/feed.py:fno_list()` (`L64`), `lab/bars.py:universe()` (`L34`) | Live intraday stock quotes + index constituents (`NIFTY 500`, `SECURITIES IN F&O`, 20 sector indices) | Polled every `15s` (open) / `60s` (F&O) / `3600s` (sector members) | Public NSE JSON; `0.3s` sleep between sectors | Live/current state only; `"NIFTY INDIA RAILWAYS PSU"` unavailable so `sx/universe.py:24` hardcodes 13 symbols. |
| `https://www.nseindia.com/api/allIndices` | `sx/live.py:all_indices()` (`L31`) | Live index levels, `1d`, `1w`, `30d`, `365d` returns, index PE, advances/declines | Polled every `15s` (open) / `300s` (closed) | Public NSE JSON | Live/current summary only. |
| `https://www.nseindia.com/api/holiday-master?type=trading` | `sm/market.py:holidays()` (`L38`) | NSE CM trading holidays (`DD-Mon-YYYY`) | `7d` cache in `data/holidays.json` | Public NSE JSON; falls back silently to stale/empty `set()` | Learning Lab `holidays.py` already handles audited multi-year exchange holidays. |
| `https://query1.finance.yahoo.com/v8/finance/chart/{y}?interval={tf}&range={rng}` | `lab/bars.py`, `lab/live.py`, `lab/research.py:macro()`, `sx/universe.py`, `sm/feed.py` | `1d` (`5y`), `60m` (`730d`), `5m` (`60d`), `1m` (`5d`) OHLCV + global macro (`BZ=F`, `USDINR=X`, `HG=F`, `^GSPC`) | Disk `.pkl` cache (`6h–18h`) + `6h` RAM cache (`macro()`) | Unofficial Yahoo JSON endpoint; on HTTP `429` sleeps `90s` (`bars.py:88`) | Yahoo `1d` `.NS` series contain adjusted closes vs unadjusted opens/splits if incrementally appended unchecked (`save()` merges `old` + new without re-adjusting historical prices after splits!); current tickers only (zero delisted stocks). |
| `https://query2.finance.yahoo.com/v7/finance/spark?symbols={...}&range=1d&interval=1m` | `sx/live.py:spark()` (`L53`), `sm/feed.py:spark()` (`L76`) | Live 1-minute close stream (`20` symbols/call) | Polled every `5s` (`sx/live.py`) / `4s–12s` (`sm/feed.py`) | Unofficial Yahoo endpoint; `429` pauses polling `120s` | Produces close-only intraday ticks (`bars5()` sets `volume = 0.0`); check Yahoo Terms for automated polling. |
| `https://news.google.com/rss/search?q=...&hl=en-IN&gl=IN&ceid=IN:en` | `sx/news.py:search()` (`L34`) | India news RSS headlines by sector/company | `15m` in-memory dict (`_CACHE`) | Public RSS XML | Headlines & timestamps only; noisy keyword regex classification (`RESULTS`, `POLICY`, `NEWS`). |
| `https://en.wikipedia.org/w/api.php` & `/api/rest_v1/page/summary/` | `lab/research.py:wiki()` (`L74, L81`) | 3-sentence company business summary | Cached `12h` inside `research/{sym}.json` | Public Wikimedia API; matches top 3 search hits containing name tokens | Heuristic title match can mis-link similarly named entities on obscure small-caps; zero timestamp tracking of Wikipedia edit age. |

---

## 2. Frontend CDN Assets (`web/*.html`)

- `https://unpkg.com/lightweight-charts@4.2.0/dist/lightweight-charts.standalone.production.js` (Apache-2.0 licensed chart library loaded from public CDN)
- `https://fonts.googleapis.com` (`Barlow Condensed`, `Inter`, `JetBrains Mono`)
- Zero telemetry, zero analytics beacons, and zero user-credential submission endpoints found anywhere in Python or HTML/JS files.

---

## 3. Bounded 8-Stock Probe Summary (`lab/research.py` vs Raw NSE Response)

Probed `2026-12-06` via `probe_nse_samples.py` (`nse_sample_probe.json`) on `RELIANCE`, `TCS`, `HDFCBANK`, `BAJFINANCE`, `MARUTI`, `SUNPHARMA`, `HAL`, `TRENT` (plus `CUPID` outside Nifty 500):
- **Filing Timestamp Present Raw, Ignored by Market Lab:** Raw `getIntegratedFilingData` returns **`gfSystym`** (e.g., `RELIANCE`: `'30-Oct-2026 21:32'`, `HDFCBANK`: `'17-Oct-2026 17:47'`, `HAL`: `'12-Nov-2026 15:37'`) and **`gfrXbrlFname`** (direct XML link on `nsearchives.nseindia.com/corporate/xbrl/...`), plus `gfrAuditedUnaudited`. **`lab/research.py:quarters()` strips all three** and keys solely on quarter-end `gfrQuaterEnded`.
- **Units Confirmed:** All 8 stocks + `CUPID` report in **Rs lakh**, divided cleanly by `100` in `lab/research.py:53` to Rs crore (verified: `RELIANCE` `30 Sep 2026` Consolidated total income `33865400 -> ₹3,38,654 Cr`, PAT `2955000 -> ₹29,550 Cr`).
- **Historical Horizon:** Identical across all 9 probed stocks: **`7` quarters (`31 Mar 2025 .. 30 Sep 2026`)**, yielding only **`3` YoY pairs** for TTM-comparable growth (`Dec 2025` has no `Dec 2024` pair!).
- **Missing / Stale Ratios:** `results-comparision` returned `re_to_dt = 31-DEC-2024` on every probed symbol (`de = None` on `TCS`, `HDFCBANK`, `MARUTI`, `SUNPHARMA`; `de = 0, icr = 0` on `HAL`, `TRENT`).
