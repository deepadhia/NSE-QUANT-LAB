# Fixed-universe re-test of rule R0 on 2019-02..2020-12 entries: predeclared 2026-11-21 BEFORE it was run

Problem being fixed (FINDINGS 7p, 7s, 7t): the early-window universe was "symbols that were in the band at some point in 2020-2026", i.e. chosen with hindsight; companies that shrank or vanished before 2020 were missing, which flatters a small/cheap rule.
Fix: every symbol that was in the LIQUIDITY band (50-bar traded-value rank 101-700, price-only, non-financial, no unexplained price adjustment) in any month 2018-06..2020-12 now has its 2017-2019 NSE filings downloaded (847 already held + 121 downloaded 2026-11-21, 28 of which later stopped trading). The early universe for this re-test = ALL symbols with downloaded filings; no restriction to the original 2020-2026 list. Residual bias that remains and is stated: companies without NSE XBRL results before 2019 (e.g. some smaller non-Ind-AS reporters) are absent; the PIT market-cap band is computed as before from filings.
## What is re-run (rules, statistics, windows and pass conditions unchanged; only the early universe differs)
1. SINGLE_RULE_PREDECLARED.md (rule R0, pooled held-out HOLDOUT + LATE + EARLY, month-block bootstrap, offsets, sensitivity grid, five pass conditions).
2. PORTFOLIO_SIM_PREDECLARED.md (P20, 20 slots, 12-month hold, 0.35% each way, vs Nifty 500 price index and 200 random-pick portfolios, four pass conditions).
Results are reported next to the original ones (same code, a different universe file) and the change is described, whichever way it goes. If the early-window effect shrinks or disappears, that is the more credible number.
## Not changed / not fixed
The rule was chosen after related results had been seen; 2019-2026 is one small-cap rally; costs beyond those modelled, capacity and taxes are not part of the pass rules; only a forward log gives genuinely unseen data.
