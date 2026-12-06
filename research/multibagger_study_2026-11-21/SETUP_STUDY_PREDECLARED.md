# Setup study (2020-2026 in-sample discovery with chronological holdout): predeclared 2026-11-21, before any model was fitted

Question: using only the data we have (PIT filings Dec-2019 onward, panel prices), which pre-run setups (fundamental + technical + size) precede full 3x / 2x moves in small/mid caps, and do they survive on entries the discovery never saw?

## Sample
Rows = every month-end 2021-02..2023-10 for a small/mid (PIT cap rank > 100), liquid (50d turnover >= Rs20L, price >= Rs10), non-financial symbol with >= 5 strict filings known (same as base-rate set U1, 30,811 uncensored rows). Entry = next open x 1.0025.
- DEV entries: month-ends 2021-02 .. 2022-06 (17 months). HOLDOUT entries: 2022-07 .. 2023-10 (16 months). Holdout is not used for any choice (feature list, threshold, model, top-fraction), only once for the verdict.
- Disclosed weakness: outcome windows overlap in calendar time (dev outcomes run to mid-2025, holdout outcomes to 2026-10), so the split removes selection on the same rows but not shared market regime. A pass is evidence, not proof.

## Features (all as of the month-end, point in time)
Technical: 3m/6m/12m return, price / 52w high, price / 52w low, price / EMA200, price / EMA50, 3m realised volatility, 20d / 120d turnover ratio, 50d turnover.
Fundamental (latest known strict filing, quarterly rows): revenue YoY, OPM delta bps, OPM level, PAT YoY (turnaround flagged), revenue-growth acceleration (YoY now minus YoY one quarter earlier), consecutive quarters with revenue YoY >= 15% (0-4), P/E = PIT market cap / sum of last 4 quarters PAT (NaN when TTM PAT <= 0), days since last filing.
Size: ln PIT market cap.

## Targets and exits
- T1 (primary): touch >= 3x within 756 bars (5-bar-median). T2: touch >= 2x.
- Realised under exits: H3 hold 3 years; T35 trailing -35% from peak close; T50 trailing -50% from peak close (no initial stop, no EMA exit; fills next open, 0.25% slippage). Secondary target: realised >= 2x under T50.

## Discovery (DEV only)
1. Univariate quintile table (monthly rank-normalised within the month) of T1 hit rate.
2. L1-penalised logistic regression on monthly rank-normalised features (C chosen by 3-fold CV grouped by symbol inside DEV).
3. Decision tree, depth 3, min leaf 400, on raw features.
No other model families are tried. Number of fitted models is recorded here: 2.

## Verdict rules (HOLDOUT, once)
Selection = top 10% of rows per month by model score (and tree leaves with DEV lift >= 1.3 and n >= 300). PASS only if, on HOLDOUT, (a) T1 hit rate lift versus the holdout base has a symbol-clustered bootstrap 95% CI lower bound > 1.0, and (b) realised >= 2x under T50 also exceeds the holdout base. Also report AUC and the reverse direction (fit on HOLDOUT, test on DEV). Failing = report a negative result; no re-fitting afterwards.
