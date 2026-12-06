# EML (Earnings-Momentum Leader) — Edge Audit Handoff

**Date:** 2026-11-30
**Scope:** an independent audit of the claims in `docs/EML_INDEPENDENT_VERIFICATION_DOSSIER_2026-11-30.md`, plus a predeclared edge test.
**Status:** the edge is **NOT ESTABLISHED**. Test 1 passed, but the signal fades to about zero from 2023. Test 2 (random-gate null) was **stopped by the user before any run finished**.
**Code touched:** none in `src/` or `scratch/`. New files are only under `research/eml_edge_test_2026-11-30/` plus this doc. Nothing is committed.

---

## 1. Verdict in one paragraph
The backtest is **mechanically honest**: it has no lookahead and the NAV reconciles. But the headline result (BASE_ATR4: 35.38% CAGR for 2019-05 to 2026-10 vs Nifty 500 price index at 11.6%) **depends on a handful of 2021-24 small/mid-cap winners**. Removing the top 5 stocks and re-running gives **15.2% CAGR with a -50% drawdown**. The earnings gate adds a real but modest stock-level lift (about +4pp of 6-month forward return), and **all of it comes from 2019-2022**; from 2023 to 2025 it is about 0. Treat EML as a regime-dependent momentum + earnings tilt, not a proven edge. The only clean test left is a forward paper ledger.

## 2. VERIFIED (checks actually run)

| Check | Result |
|---|---|
| PIT lookahead on all 135 BASE_ATR4 buys (`select_known_filings_asof` on the v5c store, decision = session before entry) | 0 buys used a filing with `effective_trade_date >= entry`. Release lag after period end: min 13 d, median 43 d, max 92 d. Timestamp sources: `FILING_PUBLISHED_AT` 115 and `NSE_LISTING_BROADCAST` 20 (none estimated or inferred). |
| Top winners' qualifying filings | CGPOWER: Q2 FY21 filing, eff 2020-11-04, entry 2021-01-01. APARINDS eff 2022-08-01, entry 2022-10-03. KIRLOSENG eff 2022-08-12, entry 2022-10-03. KALYANKJIL eff 2022-11-11, entry 2023-01-02. ANANTRAJ eff 2022-10-20, entry 2022-11-01. CUPID eff 2025-08-11, entry 2025-09-01. All are causal. (I did not cross-check them against the public BSE/NSE sites.) |
| NAV accounting, BASE_ATR4 `daily_nav.csv` | `cash + holdings_val - tax_payable - nav`: max abs diff 2.3e-10 |
| 1,425-symbol pre-filter cache (`falsify_eml._init_shared`, "ADT >= 10 Cr ever") | Harmless. A stock that is never liquid can never pass the decision-date ADT filter, so the RS cross-section is unchanged. |

## 3. FAILED / weak points in the dossier's evidence

1. **Profit concentration** (BASE_ATR4 `trades.csv`): CGPOWER (2021-01 to 2024-10, 15.3x) is **42.6%** of net P&L. The top 3 trades are 69.5%, the top 5 are 87.9%, and the top 10 are 117%. The median trade is -3.9%. BASE_FIXED: CGPOWER is 53%. PURE_RS: CGPOWER is 87%.
2. **Replays with stocks excluded** (exact BASE_ATR4 config, `write_off`, symbols removed from the universe; output in the session scratchpad, not kept):

   | Run | CAGR | MaxDD | PF | Bad years |
   |---|---|---|---|---|
   | BASE_ATR4 | 35.4% | -28.4% | 2.43 | 2022 -12.0, 2025 -4.9 |
   | ex CGPOWER | 29.3% | -40.7% | 2.14 | 2022 -25.3, 2025 -2.2 |
   | ex top 3 (CGPOWER, CUPID, APARINDS) | 20.1% | -44.3% | 1.67 | 2022 -27.7, 2025 -17.4, 2026 -3.3 |
   | ex top 5 (+ ANANTRAJ, KIRLOSENG) | 15.2% | -50.3% | 1.48 | 2022 -29.4, 2025 -20.9, 2026 -5.8 |
   | PURE_RS ex CGPOWER | 15.1% | -40.5% | 1.42 | 2022 -18.8 |

   The dossier's `cagr_ex1` (29.97%) only subtracts the P&L from the final NAV. The real replay above is the correct number.
3. **The RS cutoff never binds:** the RS75, RS80 and RS85 runs are byte-identical (FIXED and ATR4). Selection is in effect "top 6-month momentum among gate passers", so that "parameter robustness" check proves nothing.
4. **7 of 29 falsification cases were blocked** (MANGCHEFER, `MISSING_HELD_BAR`). With the write-off: ATR4_LAG_T2 gives 27.8% CAGR / -38.4% DD, and FIXED_SHIFT5D gives 25.9%. Shifting the rebalance day moves 2023 between +72% and +112%.
5. **The 2019-20 "OOS" window is weak and not virgin:** it has 25 trades, 2020 was the post-COVID V rally, and the window was already used in the multibagger study (R0 used the same PAT >= 25% / turnaround gate; see `MULTIBAGGER_STUDY_HANDOFF_2026-11-22.md`). The dossier itself says the rules were formed after looking at the 2025-26 winners. Several variants were tried before ATR4 was picked (FIXED, EMA100, ATR4, 5 Cr arm, and tax/slippage/missing-bar variants in `results/backtests/eml_*_20261130_*`).
6. **Sub-period CAGR** (from `daily_nav.csv`, vs `^CRSLDX` price):

   | Period | BASE_ATR4 | BASE_FIXED | PURE_RS | Nifty 500 |
   |---|---|---|---|---|
   | 2019-05 .. 2020-12 | 36.4% | 37.3% | 16.7% | 11.3% |
   | 2021-01 .. 2024-10 | 50.4% | 46.8% | 38.5% | 19.5% |
   | 2024-10 .. 2026-10 | 11.2% | 13.5% | 2.3% | -1.3% |
   | 2025-01 .. 2026-10 | 4.6% | 9.0% | -1.3% | -1.4% |

   Nifty 500 yearly: 2020 +16.7, 2021 +30.2, 2022 +3.0, 2023 +25.8, 2024 +15.2, 2025 +6.7, 2026 YTD -8.3.
7. **Capacity: not a concern at Rs 1 lakh to Rs 50 lakh** given the Rs 10 Cr ADT filter. This is inferred, not run.

## 4. Predeclared edge test (`research/eml_edge_test_2026-11-30/`)
The rules were written in `PREDECLARED.md` **before** any result was seen. The strategy was frozen as implemented; no retuning.

### Test 1 — stock-level, no portfolio path luck: **PASS (by the predeclared rule), but fading**
`test1_crosssection.py`, with output in `test1_output.txt`, `test1_rows.csv` and `gate_pass_rate.csv`. Setup: month-end decisions from 2019-04 to 2026-04, the strategy's own chart candidates (liquid EQ, above EMA200, RS >= 80th percentile), and 6-month forward returns from the next open. The statistic is gate-pass minus gate-fail, winsorized at 1/99, with a month-block bootstrap.

| Subset | Mean diff | 95% CI | Median diff | By year 2019 .. 2025 (pp) |
|---|---|---|---|---|
| **Primary: regime-on, all candidates** (64 months, 5,977 rows) | **+4.41pp** | [+1.79, +7.05] | +3.04 | 11.1, 15.6, 8.0, 2.3, **-0.4, 0.0, -0.7** |
| Regime-on, ex top-5 EML winners | +3.80pp | [+1.21, +6.48] | +2.74 | 11.1, 15.9, 7.5, -0.4, -1.1, 0.0, -1.2 |
| Regime-on, top-30 by momentum (roughly what is bought) | +4.17pp | [-0.21, +8.50] | +3.79 | 11.8, 13.0, 12.7, 9.4, **-7.0, -3.8, -2.0** |
| All months | +4.05pp | [+1.89, +6.20] | +2.63 | 6.9, 12.3, 8.0, 1.9, 0.9, 0.0, -0.8 (2026: +4.3) |

Criteria: (a) CI > 0 ✔, (b) median > 0 ✔, (c) years positive 5/7 ✔ (2024 only barely above 0), (d) ex-top5 CI > 0 ✔.

**Interpretation:** the gate carried real information in 2019-2022 and **none in 2023-2025**. Among the top-momentum names that actually get bought, it was negative in 2023-25 and its CI includes 0. Criterion (c) passed only because a year at ~0.0 counted as positive. The pass rate is about 0.53, so the gate drops roughly half of the candidates.

### Test 2 — portfolio vs pass-rate-matched random gate: **NOT RUN (stopped by the user)**
`test2_random_gate.py` is ready. It runs 40 seeds, with the gate replaced by a deterministic md5 hash of (seed, symbol, date) compared with that date's real pass rate, and passes if BASE_ATR4's 35.38% is above the null's 95th percentile. It was killed before the first seed finished, so there is no output. To resume:
```
python research/eml_edge_test_2026-11-30/test2_random_gate.py <out_dir>
```
This takes about 30-40 minutes with 3 workers and needs local MongoDB for `^CRSLDX`. Results go to `test2_null_runs.csv`.

**Verdict rule (predeclared):** the edge is "established in-sample" only if Test 1 AND Test 2 pass. With Test 2 not run and Test 1 fading after 2022, the edge is **NOT ESTABLISHED**.

## 5. Recommended next steps
1. If wanted, run Test 2 as is. Do not change the rules.
2. Whatever Test 2 shows, the 2023-25 fade can only be resolved forward: start a no-money forward ledger of the frozen EML (ATR4) rules from the next month-end.
3. Before any production onboarding: resolve MANGCHEFER with an evidenced `corporate_events` record, move the class into `src/` per `STRATEGY_ONBOARDING_AND_PARITY_PLAYBOOK.md`, and pass the parity and causal-truncation gates.
4. Do not tune thresholds on the 2019-2026 data again. It has now been used by the multibagger study, EML design, the falsification battery, and this test.
