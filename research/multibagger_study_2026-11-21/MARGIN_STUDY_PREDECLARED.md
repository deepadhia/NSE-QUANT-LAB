# Margin-expansion / operating-leverage study: predeclared 2026-11-21, before computing

User's observation: when margin expansion or operating leverage kicks in, the stock starts rallying. Test it as stated, at the horizon where a "rally" lives, against same-month peers.

## Sample
Every strict-filing results announcement (event) 2021-02 onward of a small/mid (PIT cap rank > 100), liquid (turnover >= Rs20L, price >= Rs10), non-financial symbol with >= 5 known filings and a prior-year quarter. Day 0 = first bar on/after the effective announcement date. Entry = open of day 1 x 1.0025 (a decision at day-0 close, as production). Events whose horizon runs past the data are excluded from that horizon only.

## Measures (latest quarter vs same quarter a year earlier unless stated; quarterly rows only)
- opm_yoy_bps: OPM now minus OPM a year earlier.
- opm_seq_bps: OPM now minus previous quarter.
- ebitda_yoy: EBITDA growth (prior EBITDA > 0).
- op_leverage: EBITDA growth minus revenue growth, in points (requires revenue YoY > 0, prior EBITDA > 0).
- streak: consecutive quarters (up to 4) with opm_yoy > 0.
- opm_vs_hist: OPM now minus mean OPM of the previous 4 quarters.
Groups (fixed): G1 opm_yoy >= 200 bps; G2 >= 400; G3 >= 800; G4 op_leverage >= 20 pts with rev YoY >= 10%; G5 streak >= 2 and opm_yoy >= 200; G6 opm_vs_hist >= 300 bps; G7 G1 and rev YoY >= 25% (the production growth gate); G8 G1 and EBITDA YoY >= 50%; G9 G1 and opm_seq >= 100 bps (margin still rising sequentially). Also quintiles of opm_yoy and op_leverage. Control = all events of the same announcement calendar month.

## Outcomes
- Forward return from the day-1 open at 21, 63, 126, 252 bars; excess = return minus the mean return of all events in the same announcement month.
- Share reaching >= +50% / >= 2x within 252 bars (touch); 3x within 3y (uncensored events).
- Timing split: day-0 reaction (close(day0)/close(day-1)-1) versus drift after the entry; pre-announcement run-up (close(day-1)/close(day-61)-1).
- Verdict: a group "supports the observation" if its mean excess return at 63 and 126 bars is positive with symbol-clustered bootstrap 95% CI excluding 0, in at least two of three sub-periods (2021-22, 2023, 2024-26). Nothing is tuned afterwards.
