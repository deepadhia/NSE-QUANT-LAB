# Phase A Findings — Impulse + Buying Force → Quiet Consolidation → Breakout (`2022-01` – `2026-10`)

**Verdict:** **NO GO — DO NOT ADVANCE TO 2007–2026.**  
Tested strictly per frozen [PROTOCOL.md](PROTOCOL.md) across `3,448` NSE symbols (`3,373,432` rows from `2020-06-01` warmup; `2,682,909` evaluation rows in `2022-01-01` – `2026-10-30`). Production (`src/`, `scripts/`, `tests/`, MongoDB) remained completely untouched.

---

## 1. Go/No-Go Gate Scorecard (`PROTOCOL.md` §4.3)

| Criterion | Protocol Requirement | Observed Result | Status |
| :--- | :--- | :--- | :--- |
| Mature signal sample | `>= 100` mature `S01` signals (`>= ₹10 Cr` & `>= ₹3 Cr`) | `895` (`>= ₹10 Cr`, `893` mature 5d / `716` at 252d); `1,343` (`>= ₹3 Cr`, `1,340` mature 5d / `1,087` at 252d) | PASS |
| Matched-control coverage | `>= 70%` exact `month × quintile` coverage | `95.90%` – `100.0%` across all 144 cells | PASS |
| Event-study alpha vs `S02` / `S03` / `RS_252` | Positive incremental spread with `BH q < 0.10` | **0 of 144** matched comparisons positive at `BH q < 0.10`; `S01` vs `S02` (`REGIME_ON`, `>= ₹10 Cr`) negative at every horizon (`10d–252d`) | **FAIL** |
| Portfolio comparison vs `B0_PROD_TM` | `B1` or `B2` improves return or risk-adjusted performance | `B1` CAGR `10.59%` (Sharpe `0.324`), `B2` CAGR `10.26%–12.34%` (Sharpe `0.301–0.406`) vs `B0_PROD_TM` CAGR `23.12%–24.37%` (Sharpe `0.842–0.897`) | **FAIL** |
| Robustness in `2025` & `ex-Top3` concentration | No `2025` collapse and `ex-Top3` positive | `B1` fell `-19.99%` in `2025` (`B2`: `-14.45%` / `-13.25%`; `B0`: `-7.24%` / `-2.73%`; `^CRSLDX`: `+6.69%`). `ex-Top3` closed P&L negative in `B1` (`-₹3,216`, Top-3 = `107.63%`) and `B2` write-off (`-₹2,347`, Top-3 = `108.63%`) | **FAIL** |

---

## 2. Part 1 — Causal Signal Event Study (`2022-01` – `2026-10`)

### 2.1 Unmatched Signal Performance (`signal_event_study_summary.csv`)

- **Top-1 / Top-5 date concentration:** `<= 1.60%` / `<= 6.60%` across all arms and horizons (no single crash/rally cluster drives averages).
- **Short & Medium Follow-Through (`5d–60d`, `>= ₹10 Cr`):** Immediate post-breakout drift is negative to flat:
  - `ALL` (`895` signals): `5d: -0.423%` (`-0.257 pp` vs same-date `>= ₹10 Cr` average), `10d: -0.068%` (`-0.108 pp`), `20d: +1.030%` (`+0.090 pp`), `40d: +2.752%` (`+0.639 pp`), `60d: +5.002%` (`+1.315 pp`, `CI [-0.377, +2.886]`, `bh_q = 0.260`).
  - `REGIME_ON` (`805` signals): `5d: -0.471%`, `10d: -0.176%`, `20d: +0.993%`, `60d: +4.627%` (`+1.221 pp`, `bh_q = 0.371`).
  - `>= ₹3 Cr ALL` (`1,343` signals): `5d` excess `-0.452 pp` (`CI [-0.846, -0.049]`, `p = 0.032`, `bh_q = 0.068`) — statistically negative short-term mean reversion right after the volume breakout day.
- **Long Horizon (`252d`, `>= ₹10 Cr`):**
  - `S01` (`ALL`, `716` mature): mean `+29.202%` (`+7.517 pp` vs same-date eligible average, `p = 0.012`, `bh_q = 0.144`). Under `REGIME_ON` (`693` mature): `+28.985%` (`+7.749 pp`, `p = 0.006`, `bh_q = 0.072`).
  - However, `S02_NO_BUYING_FORCE_CTRL` (omitting buying force and volume dry-up) delivers nearly identical `252d` return (`+26.904%`, `+6.573 pp` `ALL`; `+26.763%`, `+6.696 pp` `REGIME_ON`), and `S03_ORDINARY_BO20_CTRL` delivers `+20.624%` (`+2.478 pp`).

### 2.2 Strict `Month × Quintile` Matched Controls (`matched_control_comparison.csv`)

Across all `144` exact `(tier × regime × control_type × horizon)` cells:

| Tier & Regime | Control (`month × strata`) | `10d` Spread (`pp`) | `20d` Spread (`pp`) | `60d` Spread (`pp`) | `126d` Spread (`pp`) | `252d` Spread (`pp`) [95% CI] | Min `bh_q` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `>= ₹3 Cr`, `ALL` | `ELIG_RS252_Q` (all eligible) | `-1.045` | `-1.040` | `-1.497` | `-2.102` | `-0.681` `[-6.81, +5.19]` | `0.312` |
| `>= ₹3 Cr`, `ALL` | `S02_ABLATION_RS252_Q` (no BF/dry-up) | `-0.428` | `-0.080` | `-0.978` | `-2.309` | `+2.480` `[-4.36, +8.88]` | `0.542` |
| `>= ₹3 Cr`, `ALL` | `S03_BO20_RS252_Q` (20d breakout) | `-0.378` | `-0.592` | `-0.251` | `-1.285` | `+2.526` `[-3.51, +9.05]` | `0.610` |
| `>= ₹10 Cr`, `ALL` | `ELIG_RS252_Q` (all eligible) | `-0.680` | `-0.496` | `-0.785` | `-1.020` | `+1.767` `[-5.02, +9.26]` | `0.859` |
| `>= ₹10 Cr`, `ALL` | `S02_ABLATION_RS252_Q` (no BF/dry-up) | `-0.001` | `+0.193` | `+0.149` | `-0.534` | `-0.560` `[-11.23, +8.44]` | `0.859` |
| `>= ₹10 Cr`, `ALL` | `S03_BO20_RS252_Q` (20d breakout) | `-0.375` | `-1.007` | `-0.511` | `+0.566` | `-0.487` `[-8.70, +7.93]` | `0.859` |
| `>= ₹10 Cr`, `REGIME_ON` | `S02_ABLATION_RS252_Q` (no BF/dry-up) | `-1.050` | `-1.159` | `-1.400` | `-2.718` | `-0.253` `[-8.15, +8.69]` | `0.488` |
| `>= ₹10 Cr`, `REGIME_ON` | `S03_BO20_RS252_Q` (20d breakout) | `+0.086` | `-0.094` | `-0.320` | `+2.248` | `+2.364` `[-5.50, +10.55]` | `0.693` |

- The **buying-force + volume dry-up filter (`S01` vs `S02`) adds no edge** (and was negative across every tested horizon under `REGIME_ON` `>= ₹10 Cr`).
- Matching on `RET21_Q`, `RET63_Q`, and `MOM6M_Q` similarly produced zero significant positive spreads (`minimum positive bh_q >= 0.488`).
- **Interpretation:** The unmatched `+29%` 252d return comes purely from conditioning on already-trending `Stage 2` / elevated `RS_252` stocks in the 2023–2024 mid/small-cap bull phase, not from the impulse-consolidation breakout geometry or volume pattern.

---

## 3. Part 2 — `BacktestEngine` 15-Slot Portfolio Results (`2022-01-01` – `2026-10-30`, `>= ₹10 Cr`, `₹1,00,000`)

Strict policy (`missing_held_bar="strict"`, `fractional_entitlement="strict"`, `unverified_share_action="strict"`) halted deterministically across all three arms on `FRACTIONAL_ENTITLEMENT_UNRESOLVED: JBMA on 2022-02-21`; explicit bounded sensitivity runs (`write_off` and `last_close` with `floor_no_cash` and `ignore`) all reconciled cash and NAV (`max cash_recon_err = ₹0.00472`, `max_nav_eq_err = 0.0`).

| Arm (`Policy`) | Final NAV (`₹`) | CAGR (`%`) | Max DD (`%`) | Sharpe | Sortino | Trades | Win (`%`) | PF | Med Hold (`d`) | Closed P&L (`₹`) | `ex-Top3` P&L (`₹`) | Top-3 Share (`%`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `^CRSLDX` Benchmark | — | `7.86` | `-18.84` | — | — | — | — | — | — | — | — | — |
| **`B0_PROD_TM`** (`write_off`) | **`272,535.81`** | **`23.12`** | `-29.34` | `0.842` | `1.127` | `194` | `36.60` | `1.33` | `64.0` | `+50,008.29` | `+2,642.23` | `94.72` |
| **`B0_PROD_TM`** (`last_close`) | **`286,179.43`** | **`24.37`** | **`-27.47`** | **`0.897`** | **`1.207`** | `194` | `36.60` | **`1.44`** | `64.0` | `+62,485.01` | **`+14,951.76`** | **`76.07`** |
| `B1_IMPULSE_BO_EMA100` (`write_off`) | `162,465.18` | `10.59` | `-31.93` | `0.324` | `0.425` | `169` | `31.36` | `1.39` | `76.0` | `+42,134.44` | **`-3,216.23`** | `107.63` |
| `B1_IMPULSE_BO_EMA100` (`last_close`) | `162,465.18` | `10.59` | `-31.93` | `0.324` | `0.425` | `169` | `31.36` | `1.39` | `76.0` | `+42,134.44` | **`-3,216.23`** | `107.63` |
| `B2_IMPULSE_BO_SMA150` (`write_off`) | `160,141.60` | `10.26` | `-32.71` | `0.301` | `0.398` | `116` | `37.93` | `1.27` | `128.0` | `+27,198.48` | **`-2,347.35`** | `108.63` |
| `B2_IMPULSE_BO_SMA150` (`last_close`) | `175,268.03` | `12.34` | `-28.44` | `0.406` | `0.544` | `115` | `38.26` | `1.38` | `129.0` | `+37,788.26` | `+7,169.52` | `81.03` |

Ended holdings observed in bounded sensitivity:
- `B0_PROD_TM`: `MANGCHEFER` (`2025-09-01` -> `2025-10-31`, `write_off = -₹10,026.05`).
- `B1_IMPULSE_BO_EMA100`: zero ended holdings (`write_off` and `last_close` identical).
- `B2_IMPULSE_BO_SMA150`: `TATAMTRDVR` (`2023-06-06` -> `2024-08-30`, `write_off = -₹5,782.71`, `last_close = +₹9,546.49`).

### Calendar-Year Returns (`backtest_yearly_returns.csv`)

| Arm (`Policy`) | `2022` | `2023` | `2024` | `2025` | `2026` (thru Oct 30) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `^CRSLDX` | `+1.61%` | `+25.76%` | `+15.16%` | `+6.69%` | `-8.28%` |
| `B0_PROD_TM` (`write_off` / `last_close`) | `-7.36%` | `+74.34%` | `+19.20%` | **`-7.24%` / `-2.73%`** | **`+52.60%` / `+52.82%`** |
| `B1_IMPULSE_BO_EMA100` | `-10.39%` | `+62.61%` | `+18.66%` | **`-19.99%`** | `+17.43%` |
| `B2_IMPULSE_BO_SMA150` (`write_off` / `last_close`) | `-8.59%` | `+61.91%` | `+8.81%` / `+19.38%` | **`-14.45%` / `-13.25%`** | `+16.23%` / `+14.34%` |

---

## 4. Why It Underperformed & Conclusion

1. **Higher volatility & whipsaw on breakout entries during choppy regimes (`2022` and `2025`):** Entering directly after a `+25%` impulse + consolidation breakout in `2025` caused `-19.99%` (`B1`) and `-13.25% to -14.45%` (`B2`) drawdowns while `B0_PROD_TM` (`-7.24% / -2.73%`) and `^CRSLDX` (`+6.69%`) fared far better.
2. **Severe winner concentration (`ex-Top3` negative in `B1` & `B2 write_off`):** Nearly all net realized gain came from `KIRLOSENG` (`+₹20,885`), `ACE` (`+₹14,726`), and `JSL` (`+₹9,739`) in `B1`. Without those 3 trades, closed P&L is `-₹3,216`.
3. **Half the CAGR and less than half the Sharpe of production `TrendMomentumPITStrategy` (`10.59%` vs `23.12%–24.37%` CAGR; `0.324` vs `0.842–0.897` Sharpe), despite still carrying `-31.93%` max drawdown.**

**Recommendation:** Close `impulse_consolidation_2026_12` cleanly as **NO GO**. Do not spend compute on a 2007–2026 replay and do not modify production strategies.
