# Portfolio simulation of rule R0 vs Nifty 500: predeclared 2026-11-21 BEFORE it was run

Question (user): can the near-52-week-high + improving-fundamentals rule be run as a full portfolio, and does it beat the Nifty 500? Data available: Nifty 500 PRICE index (^CRSLDX in Mongo nse_clean_archive, clean, 1995-2026; dividends are not included).

## Portfolio P20 (fixed)
- Signal: rule R0 at each month-end (hi52 >= 0.95 AND (PAT YoY >= 25% or turnaround) AND revenue YoY >= 10%), same universe and rows as SINGLE_RULE_PREDECLARED.md (2019-02..2020-12 original-list universe + 2021-02..2025-09 band rows). Entries month-ends 2019-02..2025-09.
- Up to 20 positions, equal slot = 1/20 of current NAV (marked at the previous close), cash earns 0, entry at the next open +0.35%; if more than the free slots qualify the ones with the highest hi52 (ties: higher PAT YoY) are taken; a symbol already held is not bought again.
- Exit: fixed 12-month hold (the 252nd bar after entry, at that close -0.35%); a stock that stopped trading is marked at its last close with a -50% haircut. No stops.
- NAV marked daily at adjusted closes, from the first entry day to 2026-10-30 (all positions closed or marked). Starting NAV 1.0.
## Comparisons
(a) Nifty 500 price index over the same dates (a flat +1.3%/yr is shown as an ASSUMED dividend uplift; it is an assumption, not data); (b) 200 random-pick portfolios: same slots, same hold and cost, same universe rows (all band stocks each month), random picks (does the rule beat luck of picking from the same universe?); (c) equal-weight "every R0 pick, no slot limit" is reported but not used for the verdict.
## Metrics
Total return, CAGR, max drawdown, monthly volatility, beta and alpha vs Nifty 500 (monthly regression), calendar-year returns vs Nifty 500, share of months beating the index, average invested fraction, number of trades, holding period.
## Sensitivities (reported, never used to choose)
cost 0.75% each way; 10 and 30 slots; ranking by PAT YoY instead of hi52.
## Pass rule (all required)
(1) CAGR of P20 exceeds the Nifty 500 price-index CAGR by at least 3 percentage points; (2) P20 CAGR is above the median of the 200 random-pick portfolios; (3) P20 max drawdown is not worse than the index's by more than 10 percentage points; (4) P20 beats the index in at least 3 of the 6 full calendar years 2020-2025.
PASS means only: the rule survives a portfolio view in this period; it is not evidence of a tradable strategy (same limits as FINDINGS 7s: rule seen earlier, hindsight-biased early universe, 2019-2026 only, small-cap rally, costs beyond 0.35% each way not modelled, capacity).
