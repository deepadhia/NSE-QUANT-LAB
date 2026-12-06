# Breakout follow-up: 6 and 8 slots

Protocol: `HIGH_RS_ADR_BREAKOUT_FOLLOWUP_PROTOCOL_2026-11-25.md`. This follow-up was chosen after seeing the first matrix and is **adaptive**, so a better historical result is not independent validation. The strategy rules, panel SHA-256 (`12213a7d9ade3101493ef4cf1ecba317e90a5523f5ca328b2dbc15810934524e`), date range, costs, fills, and no-price-cap condition match the original 10-slot reference. `HIGH_RS_ADR_BREAKOUT_FOLLOWUP_MATRIX_SUMMARY_2026-11-25.csv` is the reviewable result table; full ledgers remain locally in `high_rs_adr_breakout_followup_2026-11-25/` and are excluded from Git.

| Capital | Slots | CAGR | Max drawdown | 2025 | 2026 through Oct | Avg invested | Top 10 winners / gross winning P&L |
|---:|---:|---:|---:|---:|---:|---:|---:|
| ₹50k | 6 | 14.03% | -52.18% | -17.93% | -6.23% | 84.40% | 32.54% |
| ₹50k | 8 | 12.93% | -54.16% | -18.44% | -4.85% | 82.45% | 25.86% |
| ₹50k | **10 reference** | 13.78% | **-47.69%** | -27.27% | -9.00% | 80.60% | **23.22%** |
| ₹1L | 6 | **14.38%** | -52.35% | -17.37% | -6.51% | 84.69% | 32.71% |
| ₹1L | 8 | 13.15% | -54.15% | -18.64% | -4.87% | 82.65% | 25.92% |
| ₹1L | **10 reference** | 14.03% | **-47.22%** | -26.93% | -8.67% | 80.84% | **23.20%** |

Six slots improves full-period CAGR over 10 by only 0.25 percentage point at ₹50k and 0.35 point at ₹1L, while maximum drawdown worsens by 4.5 and 5.1 points, respectively. Its 2025 and 2026 results are less negative, but still negative. Concentration rises: the ten largest winning trades contribute about one-third of gross positive closed-trade P&L and ~134% of final net portfolio profit. Eight slots is inferior to 10 on both full-period CAGR and drawdown at both starting capitals.

Cash from initial capital plus execution cash flows reconciles to each NAV row within ₹0.000000001; NAV reconciles to cash plus holdings within the same rounding scale. The follow-up retains the original limitations. The ledger audit found **no BANKRAJAS holding** in this strategy; the relevant zero-recovery ended histories are PRABHAT and, in some cases, JSLHISAR and MAHINDUGIN, whose actual consideration is documented in the main findings. Some fractional corporate-action cash is omitted; dividends and investor capital gains tax are omitted; no independent untouched holdout or paper parity exists for this strategy.

**Decision:** 6 slots is a higher-return, higher-risk research variant, not a robustly superior combination. Keep 6 and 10 slots as comparison arms in a frozen forward test if this strategy proceeds. Do not tune further on the same 2007–2026 history or register a production strategy from this adaptive result.
