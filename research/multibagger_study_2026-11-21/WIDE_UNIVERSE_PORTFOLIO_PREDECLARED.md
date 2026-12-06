# Wide-universe price rules vs Nifty 500 and vs R0, as portfolios: predeclared 2026-11-22 BEFORE it was run

7af found modest same-group excess for five price-only rules (MICRO MOM, MICRO NEAR, MID NEAR, MID MOM, MID BREAKOUT) but never compared them with the Nifty 500, never looked at drawdowns, and never put them next to R0. This does that, with no new rules and no tuning.

## Design (frozen)
Universe and rule definitions exactly as in UNIVERSE_GAP_PREDECLARED.md (non-financial, turnover >= Rs 20 lakh, price >= Rs 10; groups by PIT market cap, G_MICRO < Rs 2,000 cr, G_MID >= Rs 2,000 cr; NEAR hi52 >= 0.95; MOM top decile of 63-day return within group-month; BREAKOUT near high and turnover ratio >= 1.5). Entries month-end 2019-02..2026-09, next-open fill, hold 252 trading days, 20 slots equal-weight on marked NAV, one position per stock, no new entry when slots are full or cash is short. Priority when more candidates than free slots: NEAR by hi52 descending, MOM by 63-day return descending, BREAKOUT by turnover ratio descending. Stopped names 50% haircut; open positions marked to the last close.
Costs: base 0.35% per side; STRESS 1.0% per side for MICRO (illiquid) and 0.5% per side for MID.
Portfolios: the five leads, plus R0 on the Rs 2,000-20,000 cr band (the same simulator and costs as 7aa, B bucket) and the Nifty 500 price index.
Reported per portfolio: calendar-year returns 2019..2026 (to data end), CAGR and maximum drawdown from the first entry date to data end (versus the Nifty 500 over the same dates), calendar years ahead of the Nifty 500, 2025 and 2026 gaps, ahead-of-random-same-group count (median of 20 random same-group portfolios under the same slot rules), the stress-cost version.
## Decision rule
A wide-universe portfolio is called better than the Nifty 500 only if it is ahead in at least 6 of 8 calendar years AND its CAGR beats the Nifty 500 CAGR by at least 5 points under STRESS costs AND its max drawdown is not more than 10 points worse than the Nifty 500's. It is called better than R0 only if it is ahead of R0 in 2025 and in 2026 to date AND its CAGR under stress costs is not below R0's CAGR. Otherwise it is reported as not better. All five are reported; nothing is chosen afterwards.
## Open
Same sample (5 of 12 combinations chosen by the 7af rule, so the sample was used to pick them), small-cap rally 2019-2025, impact cost of Rs 20-lakh-turnover names, no fundamentals, one run.
