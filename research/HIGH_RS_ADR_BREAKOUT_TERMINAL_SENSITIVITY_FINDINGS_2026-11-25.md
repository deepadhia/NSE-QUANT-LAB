# Breakout terminal-event sensitivity (2026-11-25)

**Status: exploratory; neither column is a certified or executable CAGR.** The protocol was frozen in `HIGH_RS_ADR_BREAKOUT_TERMINAL_SENSITIVITY_PROTOCOL_2026-11-25.md` before these runs. All cases use the verified JSLL v4 panel, the same signal rules, costs, next-open order model, and capital. Only the treatment of a held symbol after its price history ends differs. `Zero` writes the holding off; `last close` pretends to sell on the first missing day at its last recorded price, less modeled costs. The latter is a sensitivity calculation, not an actual available fill.

| Capital | Slots | Zero-recovery CAGR | Last-close CAGR | Difference | Zero / last-close max drawdown |
| ---: | ---: | ---: | ---: | ---: | ---: |
| ₹50,000 | 6 | 14.030% | 15.264% | +1.235 pp | −52.183% / −52.183% |
| ₹1,00,000 | 6 | 14.377% | 15.596% | +1.220 pp | −52.349% / −52.349% |
| ₹50,000 | 10 | 13.780% | 14.207% | +0.427 pp | −47.691% / −47.380% |
| ₹1,00,000 | 10 | 14.031% | 14.410% | +0.379 pp | −47.215% / −47.076% |

The sole ended holding in these four uncapped cases is **PRABHAT**. The [NSE residual-offer notice](https://archives.nseindia.com/corporate/PRABHAT_26042021164507_LOFRESIDUALSHAREHOLDERSINTIMATION.pdf) specifies ₹101 per share and an offer window from 2021-04-30 to 2022-04-29. The panel ends on 2021-04-22 at ₹99.60; the engine writes off the position on 2021-04-23. We have not verified when this hypothetical investor could tender or receive cash. A zero recovery is unduly pessimistic as a claim of actual economics; an immediate last-close sale is not a valid execution claim. Reinventing either as the realised settlement would bias the CAGR.

JSLHISAR and MAHINDUGIN appear as ended holdings in several capped/15-slot cases and have documented successor-share consideration; see `BREAKOUT_TERMINAL_EVENT_EVIDENCE_2026-11-25.json`. They are **outside this four-case sensitivity**. Their credit, tradability and fractional settlement dates remain unmodeled. AEGISLOG fractional bonus entitlement is also unmodeled in two of the 12 original matrix/followup cases.

All eight v4 main and four v4 followup zero-recovery runs have byte-identical `trades.csv`, `executions.csv`, and `nav.csv` to their original v3 counterparts. The v4 main matrix differs only in one skipped order in each of two capped 15-slot cases; neither changed a fill. Cash and NAV component reconciliation errors in the four sensitivity runs were below ₹0.000000001. The strict unverified-action guard has three passing synthetic tests, including a future-bar invariance check.

**Next gate:** add a dated, primary-source corporate-event ledger and event-aware settlement accounting, including cash/share availability and fractional consideration. Then rerun all cases. This research still lacks an untouched holdout and production paper parity. The fundamental PIT v5 dataset remains incomplete under `docs/PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md`; these breakout results do not certify that separate strategy or the overall quant system.

Saved summaries: `HIGH_RS_ADR_BREAKOUT_FOLLOWUP_VERIFIED_MATRIX_SUMMARY_2026-11-25.csv`, `HIGH_RS_ADR_BREAKOUT_VERIFIED_MATRIX_SUMMARY_2026-11-25.csv`, and `HIGH_RS_ADR_BREAKOUT_TERMINAL_LASTCLOSE_SUMMARY_2026-11-25.csv`. Run ledgers and manifests are in the corresponding ignored `research/high_rs_adr_breakout_*_2026-11-25/` folders.
