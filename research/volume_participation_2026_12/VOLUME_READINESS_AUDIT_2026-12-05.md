# Track 2 Volume-Data Readiness Audit (`HV1` / `HVE` / `HVIPO`)

**Status:** Lightweight Non-Outcome Data Readiness Audit Completed (`2026-12-05`). **Zero forward returns or profitability metrics inspected.**  
**Script:** [audit_volume_readiness.py](audit_volume_readiness.py) -> [volume_readiness_audit.json](../../results/research/volume_participation_2026_12/volume_readiness_audit.json)  
**Canonical Panel:** `external/nse_archive/clean_panel_execution_v2.parquet` (SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`, `8,367,109` rows, `3,989` symbols, `2006-01-02` to `2026-10-30`).

---

## 1. Volume Schema & Corporate-Action Audit

| Property | Observed Result (`v2` Panel) | Research Implication |
| :--- | :--- | :--- |
| Separate `raw_volume` column | **Absent** (`has_raw_volume_column: false`) | `volume` is share-split/bonus-adjusted (`raw_volume` implied = `volume * price_adjustment_factor`). |
| Zero / negative `volume` rows | `0` across all `8,367,109` rows | No zero-volume fill corruption on active bars; missing sessions remain absent rather than padded. |
| `(close / raw_close) / price_adjustment_factor` mismatch | `0` rows `> 1e-3` (`[1.0, 1.0, 1.0, 1.0, 1.0]`) | Back-adjustment factor math is numerically consistent across the panel. |
| `(close * volume) / turnover` vs exchange turnover | Median `0.998` (`[p1, p99] = [0.9475, 1.0562]`); `2.48%` overall (`3.68%` in `2020–2026`) differ `> 5%`; `22 / 3,373,432` rows differ `<0.7` or `>1.4` | Normal intraday VWAP vs closing price differences + `22` extreme rows mostly on sub-₹1 `BE/BZ` ticks or `SM`/high-intraday-range sessions; confirms nominal `turnover` and `close * volume` are close but non-identical. |
| Corporate-action factor transitions | `1,446` total (`1,383` verified matched to `all_corporate_actions.parquet`: `699` bonus + `684` split; **`63` unverified**; **`29` unverified** in `2020–2026`) | Trailing 250-session unverified-CA quarantine **mandatory** before running `HV1` (removes `509` of `1,033,451` eligible `2022–2026 EQ` rows). Pre-ex-date `(volume * price_adjustment_factor) / (turnover / raw_close)` median = `0.9983` (`[p1, p99] = [0.9500, 1.0489]`; ex-date `0.9981`), confirming `volume` is scaled UP pre-ex-date by `1 / af` so `volume * af` equals exchange unadjusted shares. |

---

## 2. `HV1_250d` vs Unadjusted Volume vs Nominal Turnover (`2022-01` – `2026-10`, `EQ`, Zero Outcomes)

| Metric (`raw_close >= ₹20`, `hist_n >= 251`, CA-clean unless noted) | `>= ₹3 Cr` (`adt50m`) | `>= ₹10 Cr` (`adt50m`) | Finding |
| :--- | ---: | ---: | :--- |
| Eligible `EQ` bars (`2022–2026`) | `1,032,942` clean (`509` CA-quarantined) | — | Only `1,545` clean rows (`0.15%`) contain a `>10` calendar-day gap inside trailing 250 bars. |
| `HV1` split-adjusted `volume > max(prev 250d)` (unclean vs CA-clean) | `5,095` -> `5,090` | `3,098` | Large event count (`3,098–5,090` raw signals) before deduplication. |
| `HV1` + `pos_day` + `DCR > 40%` (`V03` candidate pool) | `3,564` | `2,073` | Strong sample size without needing relaxed liquidity filters. |
| Implied raw-volume `HV1` (`volume * af`) | `5,454` (`5,090` overlap) | — | Exact set identity: **`adj \ raw = 0`**, **`raw \ adj = 364`** (e.g., `ADANIPOWER`, `360ONE`, `ACUTAAS`, `AGIIL`, `AIIL`), and **`364 / 364` (`100.0%`)** of `raw \ adj` events occur within trailing `250` bars after a verified split/bonus jump (`af` drops pre-ex-date unadjusted share counts below post-ex-date highs). |
| `HT1` nominal rupee turnover `> max(prev 250d)` | `6,152` (`4,541` overlap with `HV1`) | — | **`1,611`** turnover records are *not* share-volume records (driven by price appreciation) and **`549`** share-volume records are *not* turnover records. Never conflate `HT1` with `HV1`. |

---

## 3. Listing Completeness & `HVE` / `HVIPO` Gate

- **Left-censoring (`2006-01-02` start):** `917` of `3,989` symbols already trade in Q1 `2006`; `863` symbols end before `2026-10`. True all-time pre-2006 listing volume is unobserved, so full-history records (`1,279` clean events in `2022–2026` at `>= ₹3 Cr`) must be labeled strictly **"highest volume in available panel history (`2006–2026`)"**, **not** literal all-time `HVE`.
- **Missing listing-date metadata (`HVIPO`):** `clean_panel_execution_v2.parquet` lacks an independent exchange IPO listing-date field (`has_independent_exchange_listing_date: false`). First panel appearance (`1,623` symbols starting `2020+`) conflates true IPOs with SME (`SM`) migrations, ticker/ISIN mappings, or backfill starts. **`HVIPO` remains DATA-BLOCKED** until an authoritative NSE listing-date master is integrated.

## 4. Verdict for Track 2 Execution (Queued Strictly After Track 1)
- **Ready now (after Track 1 completes):** `V01` (`RVOL >= 2.0` baseline), `V02` (`HV1_250d` CA-clean adjusted share volume), `V03` (`HV1_250d + pos_day + DCR > 40%`), `V04` (10-session persistent turnover expansion evaluated strictly at `t + 10`), using `₹3 Cr` primary + `₹10 Cr` robustness liquidity tiers.
- **Label/Defer:** Label `2006–2026` max volume strictly as available-history maximum; keep true `HVIPO` deferred (`§6` Backlog `D08`).
