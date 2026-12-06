# High RS / ADR consolidation breakout: completed exploratory matrix

Protocol: `HIGH_RS_ADR_BREAKOUT_PROTOCOL_2026-11-25.md`. Eight cases were fixed before returns were inspected. All runs use the v3 SHARONBIO research panel (SHA-256 `12213a7d9ade3101493ef4cf1ecba317e90a5523f5ca328b2dbc15810934524e`), daily close decisions, next-session raw open fills, dated fees, 0.2% slippage per leg, integer shares, 10% participation proxy, 2% entry gap cap, 50-SMA exit, and 2007-01-01 to 2026-10-30 evaluation. `HIGH_RS_ADR_BREAKOUT_MATRIX_SUMMARY_2026-11-25.csv` is the small reviewable result table; full per-case ledgers are reproducible local artifacts excluded from Git.

## Results

| Start | Slots | Entry cap | CAGR | Max drawdown | 2025 | Avg invested | Closed trades |
|---:|---:|---|---:|---:|---:|---:|---:|
| ₹50k | 10 | None | 13.78% | -47.69% | -27.27% | 80.60% | 1,016 |
| ₹50k | 10 | <₹1,000 | 11.91% | -55.52% | -29.66% | 78.06% | 1,000 |
| ₹50k | 15 | None | 11.89% | -53.27% | -26.55% | 76.00% | 1,454 |
| ₹50k | 15 | <₹1,000 | 12.87% | -49.08% | -17.35% | 73.62% | 1,409 |
| ₹1L | 10 | None | 14.03% | -47.22% | -26.93% | 80.84% | 1,017 |
| ₹1L | 10 | <₹1,000 | 12.26% | -55.42% | -29.64% | 78.18% | 1,000 |
| ₹1L | 15 | None | 12.62% | -53.72% | -25.87% | 76.49% | 1,452 |
| ₹1L | 15 | <₹1,000 | 13.28% | -48.78% | -17.32% | 73.79% | 1,409 |

The uncapped 10-slot variant leads this fixed matrix on full-period CAGR and drawdown, but its 2025 loss is roughly 27%, and it lost a further ~9% in January–October 2026. Its top ten winning closed trades account for ~23% of *gross winning P&L* and ~121–123% of final net portfolio profit. Therefore the headline return is fragile to a small set of winners. The ₹1,000 cap hurts both 10-slot cases and helps both 15-slot cases; it is not a stable improvement across slot sizes. Fifteen slots leave more capital idle (about 74–76% average invested versus 78–81% for 10 slots).

Cash from initial capital plus all execution cash flows equals each NAV row's cash within ₹0.000000002; each NAV equals cash plus marked holdings within ₹0.000000001. All eight runs finished under strict unverified held-share-action policy after the SHARONBIO correction. This validates ledger arithmetic, not all economic assumptions.

## Data correction and remaining limits

The original execution v2 panel had SHARONBIO's 2014-02-20 adjustment transition at 8×, while the archived action subject says `Bonus 1:1 / Face Value Split From 10/- To Face Value 2/-`. The composite action is 10×. `scripts/patch_sharonbio_research_panel.py` wrote a separate v3 input, multiplying 555 pre-event adjusted OHLC rows by 0.8, adjusted volume by 1.25, and setting the dated event ratios 5 and 2. Raw prices and turnover are unchanged. SEBI's later Sharon order independently documents the 5:1 split; the archived action row supplies the bonus component. No return from the failed v2 replay was observed before this correction.

The panel still contained 62 *other* unverified factor transitions at the time of this run. A strict replay only caught them if a position was held across the transition; candidate ranking and screening could still be affected by an incorrect historical adjustment. The subsequent v4 amendment verified JSLL and added a 200-bar quarantine for the 61 remaining events; see `HIGH_RS_ADR_BREAKOUT_DATA_AMENDMENT_2026-11-25.md`.

**Terminal-holding correction (found in the ledger audit after this matrix):** BANKRAJAS was *not* held in any of these breakout runs. The research-only `write_off` policy instead assigned zero recovery to PRABHAT in all eight runs, JSLHISAR in six, and MAHINDUGIN in four. [NSE documented PRABHAT's ₹101 residual exit offer](https://archives.nseindia.com/corporate/PRABHAT_26042021164507_LOFRESIDUALSHAREHOLDERSINTIMATION.pdf); [Jindal documented a 195:100 JSL share exchange](https://www.jindalstainless.com/press-releases/mega-stainless-steel-entity-to-take-shape-with-merger-of-jindal-stainless-hisar-limited-into-jindal-stainless-limited/); [Mahindra CIE documented a 284:100 share exchange](https://www.cie-india.com/assets/pdf/ppi/Stock-Exchange-Communications/2014/10-05-2014%20-%20Notice%20of%20Postal%20Ballot.pdf). Zero recovery is therefore a pessimistic bound, **not actual settlement**. AEGISLOG fractional bonus cash is also omitted in two of the twelve main-plus-follow-up runs. These make full-history CAGR provisional even when cash reconciles. The runs omit dividends and investor capital gains tax, and there is no paper trading parity or untouched independent holdout.

**Research judgment:** keep this variant as an exploratory research candidate. Do not register it as a production strategy from these results. Resolve the remaining corporate-action and merger economics, audit the unverified adjustment transitions relevant to signals, then forward-test one frozen rule. Avoid choosing the apparent best of eight based on this same historical sample.

Follow-up 6/8-slot cases, selected after this matrix, are recorded separately in `HIGH_RS_ADR_BREAKOUT_FOLLOWUP_FINDINGS_2026-11-25.md`. Six slots marginally raises CAGR but worsens drawdown and winner concentration; eight slots does not improve the 10-slot reference.
