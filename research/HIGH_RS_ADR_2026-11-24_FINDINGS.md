# High RS + ADR exploratory backtest, 2026-11-24

**Status: INCOMPLETE historical simulation / exploratory research.** The strict replay stopped on unresolved corporate-action and ended-history data. The bounded runs below are descriptive, not a certified or forward return estimate. No strategy was registered, paper account initialized, order placed, database changed, or code deployed.

## Frozen rules for this experiment

- Universe: `external/nse_archive/clean_panel_execution_v2.parquet`, SHA-256 `d6c0ae64e4c54429fb2a0779623d702dd90b1290464e7ea1272edc3af44df9c3`; 2,668 symbols after a lossless ever-liquidity prefilter. Historical stopped symbols are retained. The execution panel ends 2026-10-30.
- Entry decision: monthly last trading close, using EQ series; at least 200 prior/current bars; nominal close at least ₹10; 50-session median turnover at least ₹1 crore; adjusted close > 200-session SMA; 50-session SMA > 200-session SMA; 63-session adjusted close return > 20%; 20-session mean of `(adjusted high - adjusted low) / adjusted close` > 4%. Rank qualifying names by 63-session return descending. No additional cross-sectional RS percentile or index regime gate.
- Exit: close below 50-session SMA on any day, sell at next eligible open. A held name is not sold for rank changes.
- Portfolio: ₹10 lakh starting cash, 6, 10, or 15 equal-weight slots, integer shares, no leverage, 10% turnover participation cap, 2% entry gap cap, upper/lower circuit handling, next-open fills, dated statutory delivery fees via `BacktestEngine`. Base slippage 0.2% **per leg**; 15-slot stress 0.4% per leg. No annual capital-gains tax deduction or dividends.
- Historical window: 2007-01-02 to 2026-10-30, 4,913 daily NAV observations, 1,615 closed trades. Code base HEAD at run: `471ab47`; research runner `scripts/study_high_rs_adr.py` was untracked and uncommitted.

## Actual attempts and results

| Run | Ended-history treatment | Slippage/leg | CAGR | Max drawdown | Win rate | Outcome |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Strict | Refuse missing held bar | 0.2% | — | — | — | Failed: `FRACTIONAL_ENTITLEMENT_UNRESOLVED: AEGISLOG` on 2010-08-18. |
| Strict, fractional shares rounded down with no cash | Refuse missing held bar | 0.2% | — | — | — | Failed: `MISSING_HELD_BAR: BANKRAJAS` on 2010-08-24. |
| Last close bound | Sell ended history at last recorded close | 0.2% | 17.36% | -47.05% | 37.34% | Completed; ending NAV ₹2.390 crore. |
| Zero recovery bound | Write ended history off | 0.2% | 16.93% | -47.05% | 37.28% | Completed; ending NAV ₹2.223 crore. |
| Zero recovery + cost stress | Write ended history off | 0.4% | 14.58% | -48.07% | 35.98% | Completed; ending NAV ₹1.484 crore. |

### Frozen slot comparison under the same conservative base assumptions

All rows use the same signals, ₹10 lakh starting cash, zero recovery for ended histories, fractional entitlements rounded down without cash, 0.2% slippage per leg, and the same fees and execution limits.

| Slots | CAGR | Max drawdown | Closed trades | Average invested share of NAV | 2025 return | Top 10 profitable symbols / realised net profit |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 15 | 16.93% | -47.05% | 1,615 | 68.3% | -11.37% | 75.3% |
| 10 | 18.89% | -48.02% | 1,092 | 69.4% | -24.47% | 106.5% |
| 6 | 19.60% | -56.31% | 653 | 70.6% | -9.21% | 103.1% |

A ratio above 100% means the rest of the symbols collectively lost money. The higher CAGR for fewer slots is accompanied by higher concentration; 6 slots had a materially deeper full-period drawdown. The slot count was varied only because the user explicitly requested 10 and 6 after the initial 15-slot run. Selecting the best of these on the same historical sample would add selection bias.

Only BANKRAJAS triggered the ended-history treatment. All completed runs rounded fractional entitlements down with **no** cash in lieu. That is a research bound, not a verified corporate-action settlement.

**Event evidence found after the first runs:** BANKRAJAS was amalgamated into ICICI Bank. [RBI](https://www.rbi.org.in/scripts/BS_ViewBulletin.aspx?Id=11522) records the effective close-of-business date as 2010-08-12. [ICICI's filed scheme](https://www.sec.gov/Archives/edgar/data/1103838/000095010315005827/dp57243_ex0101.htm) specifies 25 ICICI shares for every 118 BANKRAJAS shares and pooled fractional entitlements sold for the holders' benefit; [ICICI's annual report](https://www.bseindia.com/bseplus/AnnualReport/532174/5321740311.pdf) records allotment on 2010-08-26. The panel contains BANKRAJAS bars through 2010-08-23 and no bars thereafter. Thus `write_off` is a deliberately extreme lower bound, **not** the actual merger outcome. The engine does not yet carry a held position through this dated conversion and later fractional proceeds. Do not describe the full-period CAGR as certified until that path is implemented and verified.

For context, the local Nifty 500 **price** series (`^CRSLDX`) returned about 9.98% CAGR from 2007-01-02 to 2026-10-30, with about -64.26% maximum drawdown. This is not a total-return index or an exposure-matched benchmark. The strategy did not earn dividends either. Nifty Indices explains the [price versus total return distinction](https://www.niftyindices.com/resources/index-concepts/total-return-index).

## Cross-checks and limits

- The three 15-slot runs had 3,235 executions and 1,615 closed trades; 10 slots had 2,188 executions and 1,092 trades; 6 slots had 1,309 executions and 653 trades. Every completed run had 4,913 NAV rows. Cash plus holdings minus NAV differed by less than ₹0.00000001; there were no negative cash days.
- Five signal features passed a causal truncation check on a real RELIANCE history: values on 2007-03-16 were identical with and without later bars.
- In the zero-recovery base run, the ten most profitable symbols generated about 75% of realised net profit. Calendar 2025 was -11.4%. The result is concentrated and not stable in every year.
- Panel gaps, historical symbol identity, and corporate-event resolution remain open in `docs/PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md`. A strict run could not complete. No independent untouched holdout exists for this newly chosen rule on the heavily researched history.
- Required certification checks not run: 1.5x cost stress, one-session entry delay, benchmark TRI, full indicator edge-case tests, data-event resolution, and backtest-to-paper parity. No production interpretation follows.

## Reproduction

```text
python scripts/study_high_rs_adr.py --fractional-policy floor_no_cash --missing-policy last_close --out research/high_rs_adr_2026-11-24_last_close
python scripts/study_high_rs_adr.py --fractional-policy floor_no_cash --missing-policy write_off --out research/high_rs_adr_2026-11-24_write_off
python scripts/study_high_rs_adr.py --fractional-policy floor_no_cash --missing-policy write_off --slippage 0.004 --out research/high_rs_adr_2026-11-24_write_off_2x_slippage
python scripts/study_high_rs_adr.py --slots 10 --fractional-policy floor_no_cash --missing-policy write_off --out research/high_rs_adr_2026-11-24_10slots_write_off
python scripts/study_high_rs_adr.py --slots 6 --fractional-policy floor_no_cash --missing-policy write_off --out research/high_rs_adr_2026-11-24_6slots_write_off
```

The runner refuses to overwrite an existing output directory. Each completed run contains a config and data manifest, metrics, trade/order/execution ledgers, and daily NAV.
