# Market Lab Correctness & Biases Audit Findings

All findings below were verified by direct source inspection in `external/market-lab` (commit `ba3f771802010285f248ab634fc5044daf1974ac`) and reproduced via isolated synthetic tests in [`test_market_lab_defects.py`](test_market_lab_defects.py) (`4 passed in 0.90s`, [`targeted_test_results.txt`](targeted_test_results.txt)).

---

## Severity 1 — Critical Backtesting & Causality Defects (Reject Simulation Modules)

### C1. Future-Dependent Trade Exclusion (`lab/swing.py:258, 276–278`)
- **Defect:** `run_symbol()` defines `bad = np.abs(np.nan_to_num(f["chg"])) > 35` across the full time series, runs `j, px = follow(f, ie, stop[i], mode)`, and **afterward discards the entire trade** if `bad[ie:j + 1].any()` is `True`, without advancing `busy = j`!
- **Impact:** Any real trade experiencing a `>35%` single-day gap-up, upper-circuit expansion, or crash/gap-down **during** the future holding window `[ie .. j]` is silently deleted from the ledger, while also freeing `busy` so a subsequent signal gets taken instead. Reproduced deterministically by `test_swing_future_bad_bar_exclusion`: a causal bar-300 breakout followed by a bar-304 `+45%` jump vanished completely from `SURGE` results while remaining present in `CLEAN`.

### C2. Same-Bar Close Execution on Close-Evaluated Signals (`lab/swing.py:238–241, 247–248`)
- **Defect:** In `follow()`, `mr5` exits when `c[j] > f["sma5"][j]` and `ema20` exits when `c[j] < f["ema20"][j]` (`j > ie`), filling **both at `c[j]`** (that exact bar's closing price), rather than next-session open `o[j + 1]`. Horizon truncations (`maxd`) also close at `c[j]`.
- **Impact:** Assumes trader observes exact EOD `close >= indicator` AND executes at that same closing price without next-open overnight gap slippage. Reproduced deterministically by `test_swing_same_close_exit_mr5_and_ema20`.

### C3. Instantaneous Cash & Slot Recycling + Distorted Exit Fee Basis (`lab/swing_pf.py:35–53`)
- **Defect 1 (Close-to-Open Cash Teleportation):** On day `d`, `simulate()` iterates exits with `p["d_out"] <= d` **before** entries on `d`. When `p` exited at `c[d]` (close-of-day `ema20`, `mr5`, or time exit), its freed slot and cash immediately fund a brand-new buy at `O.at[d, r.sym]` (that **same morning's open**)! Reproduced in `test_swing_pf_same_day_exit_cash_reuse_and_cost_basis`.
- **Defect 2 (Flat Entry-Notional Fee Charge):** Line 38–39 charges `S.COST * sh * p["entry"]` exclusively on exit (`0` entry charge, `0` scaling on sell price `px`, `0` liquidity/impact slippage, `0` STCG/LTCG taxes, and `dp=₹15.93/₹1,00,000` fixed regardless of small-capital order size).
- **Defect 3 (100% Survivorship Bias):** `panels()` (`L11–22`) reads only surviving `Nifty 500 + F&O` pickles, acknowledged in `swing_pf.py:3` (`"same survivorship bias as the tests"`).

### C4. Post-Hoc OOS Selection, Data Snooping & Look-Ahead Stock Profiling (`lab/swing_live.py:80–85, 158, 189–191`)
- **Defect 1 (OOS Cherry-Picking):** `build_summary()` searches across `23 strategies × 6–7 exits`, selects each strategy's single highest `excess%` exit (`L154`), and retains `"working"` systems using **`v["OOS_exc"] > 0` (`cut = 2024-07-01`)** (`L158`) — turning the nominal OOS split into an explicit selection filter! Meanwhile `CAND` hardcodes `VCP tightening break + rr3_40`.
- **Defect 2 (Current Classification Mapped onto 2022–2026 Trades):** `stock_profile()` (`L189–191`) maps current `classification.json` `sector` and `mcap` onto historical `2022–2026` trades (e.g., today's winners appear as "Large cap" retrospectively).
- **Defect 3 (Live/Backtest Parity Break):** `trades_for()` (`L92`) omits `swing.py`'s `bad` (`>35%`) trade-dropping filter, and `SIGNAL` bars (`L81`) provisionally log `e = c[i]` instead of next open.
- **Defect 4 (VCP Docstring vs Code Bug, `lab/swing.py:195–199`):** Docstring specifies `"10-day range under 1.8 ATR"`, whereas code computes `X(r10 < 1.8 * f["atr"] * 2)` (**`3.6 × ATR`**, matching `swing_live.py:49`'s `3.6 * atr` description!).

### C5. Entry-Day Gap-Through-Stop Edge Case (`lab/swing.py:232–237`) & Benchmark Mismatch (`lab/swing_an.py:21`)
- In `swing.py:follow()`, gap-through-stop fills at `o[j]` only when `j > ie` (`L232`), and `tgt` caps `j == ie` target fills at `tgt` rather than `max(tgt, o[ie])` if the stock opens above target (`L237`).
- In `swing_an.py:21`, benchmark returns compare `t.d_out` close against `t.d_in - 1 calendar day` (`ffill` over holidays) on an equal-weight survivor universe excluding `>35%` daily moves, mismatched against open-entry trade returns.
- In `lab/engine.py:80–88` (intraday engine), after `1R` is reached on bar `k1`, `L[j] <= e` breakeven check skips `j == k1` while `H[j] >= e + target * r` still checks `j == k1`. (Still, `lab/report.py` honestly reports **`0` profitable intraday combos** across 3 years after costs.)

### C6. Non-Causal Historical Pruning in Smart Money Concepts (`sm/smc.py:30–41, 64–67, 98–99`)
- **Causal Structure Engine (`sm/structure.py:33–89`):** `swings(df, n=3)` sets `confirmed_at = df.index[i + n]` and `structure_events()` activates pivots only when `confirmed_at <= t` — **causally sound** (verified in `test_smc_future_candle_pruning_non_causal`). Note `zones()` (`L92–123`) is snapshot-only (uses final `df["atr"].iloc[-1]` and final timestamp `end`).
- **Non-Causal SMC Overlays (`sm/smc.py`):** `fvgs()` and `order_blocks()` inspect **`after = slice(i + 1, len(d))`** over future candles to set `filled` / `broken`, and `read()` drops filled FVGs and broken OBs (`L98–99`). Historical zones therefore vanish retroactively as new bars arrive (`test_smc_future_candle_pruning_non_causal`). Moreover, `sm/feed.py:bars5()` builds 5m bars from 1m closes with `volume = 0.0`, and `buyers_pct` (`sm/smc.py:128`) is simply the percentage of session volume occurring on `close >= open` bars — **not institutional order flow**.

---

## Severity 2 — Data & Methodology Limitations (Require Modification Before Current Reuse)

### D1. Fundamental Endpoint Missing Broadcast Timestamp, Pre-2025 Depth & Revision Precedence (`lab/research.py:33–65`)
- `quarters()` discards `gfSystym` (available in raw NSE `getIntegratedFilingData` response!), keys records by quarter-end `gfrQuaterEnded`, keeps the **first** `Consolidated` row (ignoring revisions if duplicate), and falls back silently to `Standalone` if `gfrNetProLoss` is null.
- Endpoint depth is capped at **7 quarters (`31 Mar 2025 .. 30 Sep 2026`)**, yielding only `3` YoY quarter pairs (`Dec 2025` lacks `Dec 2024`). Zero delisted coverage.
- `balance()` queries `results-comparision`, which returned **`31-DEC-2024`** stale records with `None` or `0` D/E & ICR across probed stocks.

### D2. Incomplete & Methodologically Mixed Sector Rotation Taxonomy (`sx/universe.py:22–52, 171–177`, `app.py:51–56`)
- `SECTORS` leaves `6` Nifty 500 `Industry` categories uncovered in `.sector` mappings (verified: `TRENT` returned `SECTORS = []`), hardcodes `Railways` (`13` symbols), and relies on `ind_nifty500list.csv` current snapshot only (`0` historical membership).
- `6` of the `20` sectors (`Railways`, `Tourism`, `Defence`, `Chemicals`, `Cap Markets`, `Cement`) have no `YAHOO` ticker, causing `app.py` to mix **cap-weighted NSE official index moves** (`today`/`w1`/`m1`) with **equal-weight Nifty-500 median paths** (`sector_series` for `m3` and `rank_history`).
- Incremental Yahoo `1d` pickle appending (`lab/bars.py:58–66`) mixes pre-split historical series with post-split prices whenever Yahoo retro-adjusts history without refreshing full files.

### D3. Sibling Repository Availability Gap (`UNVERIFIED`)
- Neither **Tuned in Markets** (`breadth.py`, `scan.py`, `lt/yf.py`, `lt/screen.py`) nor **SectorDesk `docs/`** exists inside `heysanjeevv/market-lab` or at `https://github.com/heysanjeevv/{tuned-in-markets,sectordesk,sector-desk}` (returned `Repository not found`). All audit claims here apply strictly to verified source in `external/market-lab`.
