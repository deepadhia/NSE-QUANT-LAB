# Nifty 500 coverage of doublers above Rs 3,000 crore at entry

Run date: 2026-11-27. Entry cohort: 2024-01 through 2025-09. Outcome: a later adjusted close at least 2x the next-session adjusted open plus 0.35% cost within 252 trading sessions, as frozen in the pre-existing all-NSE doubler study. Only entries with a complete 252-session follow-up are included. This is a price opportunity census, not realized portfolio returns.

**The Rs 3,000 crore test is applied at each entry, not after the subsequent rally.** The market-cap field is a point-in-time *proxy* from price and shares inferred from already-known strict filings (PAT / EPS), with `pit = true`. It is not a certified exchange market-cap feed; corporate actions, stale shares and filing errors can move a name across the cutoff. The source code allows shares estimates up to 800 days old. This threshold was supplied by the user after the broader all-size census.

| Dated universe | Eligible entry rows | Rows that doubled within 252 sessions | Doubled-row rate |
|---|---:|---:|---:|
| In Nifty 500 at entry | 9,528 | 274 | 2.88% |
| Outside Nifty 500 at entry | 7,241 | 574 | 7.93% |

There were **213 distinct stocks** with at least one qualifying >Rs 3,000 crore entry that doubled. At the first such doubling entry, **74 (34.7%) were in Nifty 500** and **139 (65.3%) were outside**. Allowing any qualifying entry instead of only the first gives 78 stocks with an in-index doubling opportunity. This differs from the earlier 177-stock preliminary check, which applied the cutoff only at each stock's *first all-size* doubling entry and therefore missed stocks that crossed Rs 3,000 crore later.

Of the 139 outside-Nifty-500 first qualifying winners, **114** also had a price of at least Rs 10, 50-session average turnover of at least Rs 20 lakh, and at least 260 price bars at entry. The older study classified 109 of the 139 in its seasoned, filing-covered Rs 2,000–20,000 crore test rows. The outside opportunities are therefore not solely illiquid microcaps or fresh IPOs, though their distribution is smaller and less liquid than the Nifty 500 group.

Examples outside Nifty 500 at the qualifying entry: FORCEMOT (2024-07-31, estimated Rs 12,601 crore), INOXWIND (2024-01-31, Rs 15,550 crore), ANANTRAJ (2024-01-31, Rs 9,907 crore), GRSE (2024-01-31, Rs 10,661 crore), and BASF (2024-01-31, Rs 13,147 crore). These are *entry-date estimates*, not their market caps after doubling. The later Nifty 500 addition date must not be backfilled to the earlier entry.

**Universe decision:** Nifty 500 alone misses roughly two-thirds of the observed >Rs 3,000 crore first qualifying doubler opportunities in this cohort. A dated all-NSE screen with a >Rs 3,000 crore PIT-cap gate and explicit liquidity/history controls is more suitable for multibagger discovery. Whether it yields a better *strategy* still requires selection precision, execution costs, exits, drawdown, and forward testing on the same eligible universe.

Reproducibility: `scripts/audit_nifty500_doubler_3000cr.py`, `nifty500_over_3000cr_2026-11-27/summary.json`, and `nifty500_over_3000cr_2026-11-27/first_eligible_doubling_entry_by_stock.csv`. The membership reconstruction, security aliases, price adjustment and market-cap proxy remain research grade; the CSV records each stock's first qualifying winning month, entry session, estimated market cap and membership status.
