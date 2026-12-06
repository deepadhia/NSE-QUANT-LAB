# Stage 3 Final Champion–Challenger Portfolio Validation Findings (`champion_stage3_2026_12`)

**Final Executive Verdict: RETAIN EXISTING `TrendMomentumPIT` (`E0_NATIVE`) UNCHANGED — REJECT `E1`, `E2`, AND `E3`; CLOSE PRICE-BASED IMPROVEMENT RESEARCH CYCLE (`2026-12-06`)**

**Workspace:** [`research/champion_stage3_2026_12/`](.) | **Results:** [`results/research/champion_stage3_2026_12/`](../../results/research/champion_stage3_2026_12/) | **Manifest:** [`manifest.json`](../../results/research/champion_stage3_2026_12/manifest.json)

> [!IMPORTANT]
> **Governance & Historical Validation Caveats:**
> 1. **Zero production, live account, or `eval_v2` mutation:** All 10 production files under `src/` and `scripts/manage_strategy.py` remained byte-identical (verified via SHA-256 in [`manifest.json`](../../results/research/champion_stage3_2026_12/manifest.json)). Challengers ran strictly via isolated research subclasses in [`stage3_strategies.py`](stage3_strategies.py) inside untouched `BacktestEngine`.
> 2. **Historical (`2007–2021`) & (`2022–2026`) classification:** Both partitions were previously inspected in prior research (`HoldFix`, `Arm 2`, `APPROACH_3`, Stage 1–2) and are explicitly labeled **`INSPECTED_HISTORICAL_VALIDATION_NOT_UNTOUCHED_OOS`** / **`DISCOVERY_2022_2026_INSPECTED`**.
> 3. **Bounded scenario policies:** Strict integrity halted on `JBMA` (`2022-02-21` fractional), `MANGCHEFER` (`2025-10-31` missing held bar), and `AEGISLOG` (`2010-08-18` fractional). Results preserve both `write_off` (pessimistic) and `last_close` (optimistic) scenario policies (`floor_no_cash`, `accept_factor`); neither is a mathematical certainty bound on actual recovery.
> 4. **Closeout stop boundary:** No parameter sweeps, combined challengers, indicator additions, or further technical tracks are authorized after this report.

---

## 1. Decision Summary Register (`§12` Frozen Gates)

Source: [`challenger_decision_register.csv`](../../results/research/champion_stage3_2026_12/challenger_decision_register.csv) & [`e3_qualification.csv`](../../results/research/champion_stage3_2026_12/e3_qualification.csv).

| Challenger | Final Classification | `2022–26 100K` `Δ CAGR` (`pp`) | `2022–26 100K` `Δ |MDD|` (`pp`) | `2022–26 100K` `Δ Calmar` | `2022–26 50K` `Δ CAGR` (`pp`) | `2007–21 100K` `Δ CAGR` (`pp`) | `2007–21 100K` `Δ Calmar` | `2022–26` / `2007–21` Ex-Incr-Top3 `Δ` (`₹`) | Decisive Failure Reason(s) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`E1_TWO_CLOSE_EMA100`** | **`REJECTED`** | `+1.60` *(fails `>=+2.0`)* | **`+4.47`** *(fails `<=+2.0`)* | **`-0.057`** *(worse)* | `+0.47` *(MDD `+6.56`)* | `+0.22` *(DEV `-0.13`)* | **`-0.020`** *(worse)* | **`-₹11,520`** / **`-₹79,626`** | Misses `+2pp` CAGR, widens MDD `+4.47pp`, degrades Calmar in both eras, negative `C`-concentration |
| **`E2_THREE_PCT_EMA100`** | **`REJECTED`** | `+2.16` | **`+3.74`** *(fails `<=+2.0`)* | **`-0.024`** *(worse)* | **`-3.03`** *(reverses!)* | `+0.16` *(VAL `-0.21`)* | **`-0.004`** *(worse)* | **`-₹4,008`** / **`-₹65,568`** | Widens MDD `+3.74pp`, degrades Calmar in both eras, reverses `-3.03pp` at `₹50k`, negative `C`-conc & `-₹58k` 07–21 crowding |
| **`E3_ACCEL_REENTRY`** | **`REJECTED`** | Closed §7 Gate | — | — | — | — | — | — | Negative in `2007–21` (`-0.83%` sym / `-1.36%` rank-gated, ex-Top3 `-1.45%/-2.10%`); `2022–26` rank-gated ex-Top3 `-4.51%` |

---

## 2. Conditional `E3` (`ACCELERATED_TECH_REENTRY`) Qualification Gate (§7)

Prior to launching any `E3` portfolio replay, [`run_e3_qualification.py`](run_e3_qualification.py) evaluated every Stage 2 accelerated vacant-slot opportunity on exact next-exchange-session fills, `2%` opening gap cap, upper/lower circuits, `EQ` series, whole-share affordability, corporate actions, `E0` daily EMA100 exit, `cost_mult=1.0` slippage, statutory fees + `₹14.75` DP across a common `252`-session endpoint (`write_off` and `last_close`), preserving unresolved right-censored near-end horizons separately from `0%` wait-in-cash:

- **`2022–2026` (`54` opportunities: `39` observed `252d`, `15` right-censored; `36` E3 fills, `3` exec skips):**
  - E3 returned **`+8.21%`** vs symbol-scheduled/cash-wait **`+4.44%`** (paired `Δ = +3.77%`, med `+1.92%`, Ex-Top-3 **`+1.19%`**, `P10 = -8.94%`).
  - **Against actual native Top-15 rank gating or `0%` cash wait (`rankgated`):** paired `Δ = +5.31%` (`+8.24%` `last_close`), **but Ex-Top-3 fell to `-4.51%` (`-1.34%` `last_close`)**.
- **`2007–2021` (`142` opportunities: `122` observed `252d`, `20` right-censored; `118` E3 fills, `4` exec skips):**
  - E3 returned **`+2.29%`** vs symbol-scheduled/cash-wait **`+3.12%`** — **NEGATIVE paired incremental value** both against symbol-scheduled (`-0.83%`, med `+0.47%`, Ex-Top-3 **`-1.45%`**, `P10 = -11.51%`) and rank-gated waiting (**`-1.36%`**, Ex-Top-3 **`-2.10%`**) identically under `write_off` and `last_close`.

Per §7 ("Otherwise close E3 without a full portfolio simulation"), **`E3` was closed as `REJECTED`**.

---

## 3. Stateful Portfolio Comparison (`§8–§10`)

Sources: [`champion_challenger_summary.csv`](../../results/research/champion_stage3_2026_12/champion_challenger_summary.csv), [`drawdown_comparison.csv`](../../results/research/champion_stage3_2026_12/drawdown_comparison.csv), [`annual_returns.csv`](../../results/research/champion_stage3_2026_12/annual_returns.csv), [`rolling_performance.csv`](../../results/research/champion_stage3_2026_12/rolling_performance.csv). Untouched `TrendMomentumPITStrategy` parity against cached `Stage3E0NativeStrategy` verified to exact `₹0.00` (`₹2,72,535.81`, `23.12%` CAGR).

| Era / Capital / Policy / Slippage | Arm | Final NAV (`₹`) | CAGR (`%`) | Max DD (`%`) [Rec Sess] | Calmar | Sharpe | Sortino | Trades (`Win%`) | Avg/Med Hold | Fees+DP / Slip / Tax (`₹`) | Avg Inv / Bull / Bear Cash (`%`) | Realized / Unrealized P&L (`₹`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `2022–26 CAP_100K write_off 1x` | **`E0`** | `2,72,535.81` | `23.12%` | **`-29.34%`** [`71`] | **`0.788`** | `0.842` | `1.127` | `194` (`36.60%`) | `99.5 / 64d` | `6,512`+`2,862` / `2,984` / `0` | `79.9%` / `8.9%` / `50.0%` | `50,008` / `1,22,528` |
| `2022–26 CAP_100K write_off 1x` | `E1` | `2,90,126.36` | `24.72%` | `-33.81%` [`89`] | `0.731` | `0.894` | `1.205` | `173` (`32.37%`) | `112.0 / 71d` | `5,995`+`2,552` / `2,829` / `0` | `80.8%` / `8.9%` / `47.0%` | `48,785` / `1,41,341` |
| `2022–26 CAP_100K write_off 1x` | `E2` | `2,96,459.00` | `25.28%` | `-33.08%` [`85`] | `0.764` | `0.929` | `1.253` | `162` (`35.19%`) | `120.0 / 79d` | `5,618`+`2,390` / `2,655` / `0` | `81.4%` / `8.3%` / `46.0%` | `46,586` / `1,49,874` |
| `2022–26 CAP_50K write_off 1x` | **`E0`** | `1,49,677.00` | `25.54%` | **`-28.16%`** [`65`] | **`0.907`** | `0.939` | `1.258` | `192` (`36.46%`) | `101.0 / 63.5d` | `4,656`+`2,832` / `1,460` / `0` | `79.4%` / `9.8%` / `49.6%` | `29,243` / `70,434` |
| `2022–26 CAP_50K write_off 1x` | `E1` | `1,52,448.80` | `26.01%` | `-34.72%` [`90`] | `0.749` | `0.947` | `1.279` | `169` (`34.91%`) | `114.6 / 73d` | `4,246`+`2,493` / `1,410` / `26` | `80.2%` / `9.4%` / `47.5%` | `26,942` / `75,532` |
| `2022–26 CAP_50K write_off 1x` | `E2` | `1,33,062.79` | **`22.51%`** | `-35.16%` [`95`] | **`0.640`** | `0.829` | `1.113` | `156` (`36.54%`) | `125.1 / 82.5d` | `3,846`+`2,301` / `1,240` / `0` | `81.0%` / `8.4%` / `47.5%` | `23,966` / `59,097` |
| `2022–26 CAP_100K last_close 1x` | `E0 / E1 / E2` | `2.86L / 2.99L / 3.02L` | `24.37 / 25.48 / 25.80` | `-27.47 / -30.51 / -29.72` | `0.887 / 0.835 / 0.868` | — | — | `194 / 173 / 163` | — | `453 / 0 / 0` tax | — | `62.5 / 56.8 / 56.2k` real |
| `2022–26 CAP_100K write_off 2x` | `E0 / E1 / E2` | `2.65L / 2.88L / 2.91L` | `22.40 / 24.54 / 24.77` | `-30.88 / -34.37 / -33.78` | `0.725 / 0.714 / 0.733` | — | — | `194 / 173 / 162` | — | `5.87 / 5.66 / 5.24k` slip | — | — |
| `2007–21 CAP_100K write_off 1x` | **`E0`** | `15,08,421.26` | `19.84%` | **`-41.19%`** [`133`] | **`0.482`** | `0.718` | `1.003` | `515` (`42.14%`) | `110.7 / 83d` | `36.9`+`7.6k` / `26.4k` / `117.5k` | `72.0%` / `8.6%` / `72.5%` | `12.59L` / `2.67L` |
| `2007–21 CAP_100K write_off 1x` | `E1` | `15,51,729.91` | `20.06%` | **`-43.45%`** [`303`] | `0.462` | `0.719` | `1.003` | `463` (`44.28%`) | `126.5 / 100d` | `33.1`+`6.8k` / `23.8k` / `123.8k` | `74.0%` / `7.6%` / `68.2%` | `12.70L` / `3.06L` |
| `2007–21 CAP_100K write_off 1x` | `E2` | `15,38,891.56` | `20.00%` | `-41.82%` [`134`] | `0.478` | `0.731` | `1.024` | `403` (`43.18%`) | `147.6 / 120d` | `28.8`+`5.9k` / `20.8k` / `90.3k` | `75.5%` / `6.5%` / `65.7%` | `11.11L` / `4.18L` |
| `2007–21 CAP_100K 2x` | `E0 / E1 / E2` | `14.28L / 14.78L / 14.75L` | `19.40 / 19.68 / 19.66` | `-41.33 / -43.67 / -41.91` | `0.469 / 0.451 / 0.469` | — | — | `515 / 463 / 403` | — | `50.9 / 45.9 / 40.7k` slip | — | — |
| `2007–21 CAP_50K write_off 1x` | `E0 / E1 / E2` | `7.15L / 7.37L / 7.95L` | `19.41 / 19.66 / 20.26` | `-41.11 / -43.29 / -41.11` | `0.472 / 0.454 / 0.493` | — | — | `516 / 462 / 402` | — | — | — | — |
| `2007–21 Hindsight ex-ADANIENT` | `E0 / E1 / E2` | `15.04L / 15.31L / 15.24L` | `19.81 / 19.96 / 19.92` | `-40.31 / -42.48 / -42.33` | `0.492 / 0.470 / 0.471` | — | — | `514 / 462 / 403` | — | — | — | — |

### Subperiod, Regime, Rolling & Realized-Multibagger Observations
- **Historical Subperiods (`2007–2021` continuous `CAP_100K`):**
  - **`DEV_2007_2015`:** `E0 = 16.56%` CAGR (`-41.19%` MDD), **`E1 = 16.43%` (worse than E0)** (`-43.45%` MDD, GFC post-trough recovery **`303` sessions** to `2010-07-16` vs `E0` `133` sessions to `2009-11-10`), `E2 = 16.95%` (`-41.82%` MDD).
  - **`VAL_2016_2021`:** `E0 = 24.92%` (`-38.00%` MDD), `E1 = 25.72%` (`-39.24%` MDD), **`E2 = 24.71%` (worse than E0)**.
  - **`GFC 2008` / `2018–19 Bear` / `2025`:** Under `E0` vs `E1` vs `E2`: `2008` `-36.37% / -38.44% / -36.64%`; `2025` `-7.24% / -10.66% / -8.98%` (`CAP_50K`: `-6.60% / -11.66% / -13.77%`).
- **Rolling `1Y` / `3Y` Windows (`rolling_performance.csv` — descriptive overlapping distributions):**
  - `2022–26 CAP_100K`: `1Y` paired `E1 - E0` median **`-1.45 pp`** (beat `E0` only **`40.1%`** of `945` windows, `P10 -5.16 pp`); `E2 - E0` mean **`-0.37 pp`**. On **`CAP_50K`**, BOTH `1Y` (`-0.32 pp` / `-4.31 pp`) and `3Y` (`-4.55 pp` beating `E0` `33.6%` / `-14.90 pp` beating `E0` `14.1%`) were **NEGATIVE**!
  - `2007–21 CAP_100K`: `1Y` (`3,464` windows) paired median **`-0.11 pp`** (`E1`, beat `E0` `49.1%`) and **`-0.17 pp`** (`E2`, mean `-0.22 pp`, beat `E0` `48.0%`).
- **Observed `2x/3x/5x` Trades:** In `2022–26 CAP_100K`, `E0 = 11` (`9` closed), `E1 = 13` (`11` closed), `E2 = 11` (`9` closed); in `2007–21 CAP_100K`, `E0 = 27`, `E1 = 30`, `E2 = 25` (`5x`: `1` across all).
- **Slippage & Fees (`2×` Slippage Sensitivity):** Doubling variable slippage reduced `E0` `2022–26` CAGR `-0.72 pp` (`23.12% -> 22.40%`), vs `E1` `-0.18 pp` and `E2` `-0.51 pp` because wider stops reduced turnover (`21.57x -> 19.38x / 18.01x`), confirming Stage 2's friction-saving intuition — **yet net Calmar still worsened vs `E0`** (`0.714 / 0.733` vs `0.788` baseline; `0.451 / 0.469` vs `0.469` in `2007–21`).

---

## 4. Exit Crowding & 3-Way Issuer Concentration Audit (§6, §9, §10, §11)

Sources: [`trade_and_exit_attribution.csv`](../../results/research/champion_stage3_2026_12/trade_and_exit_attribution.csv), [`incremental_issuer_contributions.csv`](../../results/research/champion_stage3_2026_12/incremental_issuer_contributions.csv), [`unresolved_data_events.csv`](../../results/research/champion_stage3_2026_12/unresolved_data_events.csv).

1. **Why Isolated Track B Gains Evaporated in Full `BacktestEngine`:**
   - **Shared Entries Worsened Majority of Trades:** In `2022–26 CAP_100K`, `59.28%` (`99/167`, `E1`, med `-₹72.37`) and `62.50%` (`100/160`, `E2`, med `-₹105.03`) did worse (`E1`: only `2` avoided whipsaws turning losses into profits vs `76` extra delayed-exit losses; `E2`: `4` avoided whipsaws vs `80` delayed losses). In `2007–21`, `58.57%` (`246/420`, `E1`, med `-₹98.88`) and `62.05%` (`224/361`, `E2`, med `-₹223.99`) did worse (`139` / `141` delayed losses vs `18` / `20` avoided whipsaws).
   - **Portfolio Slot Crowding Cost:** In `2022–26 CAP_50K` `E2`, holding longer blocked **`54` `E0` entries** (including **`3` `2x+` winners**, `+₹57,695` total) replaced by `20` substitute entries (`+₹37,618`), creating **`-₹20,077.38`** crowding drag (`total Δ = -₹16,614`). In `2007–21 CAP_100K` `E2`, holding `37d` longer (`147.6d` vs `110.7d`) blocked **`166` `E0` entries (`5` `2x+` winners, `+₹1,77,329`)** vs `54` substitutes (`+₹1,19,100`), wiping out `+₹61,458` shared gain (`net crowding -₹58,228`, leaving only **`+₹3,229`** total)! Repeat symbol re-entries fell `30 -> 21/19` (`2022–26`) and `233 -> 191/151` (`2007–21`).
2. **Three-Way Issuer Concentration Audit (Distinguishing `A`, `B`, `C`):**
   - **(A) Separate top-3 per arm & (B) Common Champion Top-3 (`CUPID,TITAGARH,RVNL` in 2022–26; `LAURUSLABS,HEGAM,ALKYLAMINE` in 2007–21):** Positive at `CAP_100K` (`B`: `E1 +₹2,170 / +₹57,289`; `E2 +₹8,661 / +₹13,511`), **negative at `CAP_50K 2022–26`** (`-₹5,689` / `-₹6,312`).
   - **(C) Excluding Top-3 Positive Incremental `Δ` Issuers vs `E0`:** **FAILS (`NEGATIVE`) across BOTH `2022–2026` AND `2007–2021` for BOTH `E1` and `E2`!**
     - `E1`: **`-₹11,520.26`** (`2022–26`, ex `CUPID,NCC,KMEW`) and **`-₹79,626.18`** (`2007–21`, ex `ATGL,TANLA,ADANIENSOL`).
     - `E2`: **`-₹4,008.29`** (`2022–26`, ex `CUPID,PREMEXPLN,VBL`) and **`-₹65,567.58`** (`2007–21`, ex `IGL,BAJFINANCE,ADANIENSOL`).
3. **Unresolved Data & CA Sensitivity:**
   - `2022–26`: `MANGCHEFER` data-end write-off hit `-₹10,026` (`E0`) vs `-₹11,063` (`E1`/`E2`); switching to `last_close` shrank `E1`/`E2` CAGR spread (`+1.60 -> +1.11 pp`, `+2.16 -> +1.43 pp`). `JBMA` (`2.5x` fractional split `12.5->12`) occurred in all three arms.
   - `2007–21`: `E1` `HINDSIGHT_EX_ADANIENT` reduced `E1` CAGR edge (`+0.22 -> +0.15 pp`, Calmar `0.470 < 0.492`), proving zero CA rescue.

---

## 5. Explicit Answers to All 8 Final Decision Questions (§15)

1. **Did either exit alternative improve CAGR and risk?** Headline CAGR rose slightly at `CAP_100K` (`E1 +1.60 pp`, `E2 +2.16 pp` recent; `+0.22 / +0.16 pp` historical), **but portfolio Max DD worsened in EVERY `CAP_100K` run (`+4.47 / +3.74 pp` recent; `+2.26 / +0.63 pp` historical) and Calmar fell in both eras** -> **No risk-adjusted improvement.**
2. **Did retaining winners longer compensate for additional losing-trade drawdown?** **Not reliably:** `58.6%–62.5%` of shared entries performed worse (median `-₹72 to -₹224`), `1Y` rolling medians were negative (`-1.45 / -0.11 pp` `E1`), GFC recovery lengthened from `133` to `303` sessions (`E1`), and net incremental gains vanished outside top 3 incremental outliers.
3. **Did longer holding periods create meaningful slot crowding?** **Yes:** holding `12–37` days longer cut closed trades (`515 -> 403` `E2`), blocked **`166` `E0` entries** (`-₹58,228` crowding drag in `2007–21 CAP_100K` `E2`, `-₹20,077` in `2022–26 CAP_50K` `E2`), and turned `2022–26 CAP_50K` CAGR strongly negative (`-3.03 pp`).
4. **Does the advantage survive concentration and unresolved-data sensitivities?** **No:** Test *(C)* (ex top-3 incremental issuers vs `E0`) was negative in **both** eras for **both** `E1` (`-₹11.5k` / `-₹79.6k`) and `E2` (`-₹4.0k` / `-₹65.6k`), and `last_close` cut `2022–26` CAGR edges (`+1.11 / +1.43 pp`).
5. **Does the improvement generalize across earlier historical periods?** **No:** `2007–2021` net CAGR edges were trivial (`+0.22 pp` `E1`, `+0.16 pp` `E2`), `DEV_2007_2015` fell under `E1` (`16.43% < 16.56%`), `VAL_2016_2021` fell under `E2` (`24.71% < 24.92%`), and `Calmar` deteriorated for both (`0.462 / 0.478 < 0.482`).
6. **Does it work with ₹50k and ₹1 lakh?** **No:** `E2` collapsed `-3.03 pp` (`22.51%` vs `25.54%`) at `2022–26 CAP_50K`; `E1` dropped to `+0.47 pp` while worsening MDD `-6.56 pp` (`-34.72%` vs `-28.16%`) and `3Y` rolling mean `-4.55 pp`.
7. **Is faster re-entry sufficiently supported?** **No:** §7 paired qualification (`e3_qualification.csv`) showed `2007–2021` was negative (`-0.83%` vs symbol-scheduled, `-1.36%` vs rank-gated, ex-Top3 `-1.45% / -2.10%`) and `2022–2026` rank-gated Ex-Top-3 was `-4.51%`. Closed `REJECTED` without portfolio simulation.
8. **Should we retain the original champion unchanged?** **YES — UNEQUIVOCALLY RETAIN `TrendMomentumPIT` (`E0_NATIVE`) UNCHANGED.** Do NOT deploy or advance `E1`, `E2`, or `E3` to prospective parallel paper trading; recommend **0** challengers (`retaining E0`).

---

## 6. Research Cycle Closure (`§16`)

This concludes the systematic price-based improvement research cycle (`Tracks 0–3` and `Champion Attribution Stages 1–3`). **`TrendMomentumPIT` (`E0_NATIVE`) remains the sole authoritative Champion strategy (`23.12%` CAGR `2022–26` `100K` `write_off`, `25.54%` `50K`, `19.84%` `2007–21` `100K`)**, with its single-close `< EMA100` exit shown to protect drawdown depth, recovery speed, and slot turnover better than `2-close` (`E1`), `-3% EMA100` (`E2`), or accelerated daily re-entry (`E3`). Do not launch further parameter tuning, indicator combinations, or sector/fundamental studies automatically.
