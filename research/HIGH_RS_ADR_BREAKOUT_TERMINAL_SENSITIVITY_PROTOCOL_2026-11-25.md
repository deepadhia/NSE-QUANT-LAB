# Terminal-history sensitivity, frozen before run

Ledger inspection of the original 12 breakout cases found automatic zero-recovery exits for PRABHAT, JSLHISAR and MAHINDUGIN. Primary-source records prove a ₹101 residual exit offer for PRABHAT and share consideration for the two mergers, so the zero-recovery portfolio path is economically incomplete.

Run a **counterfactual sensitivity**, not an executable backtest: on the first session after a held symbol's recorded price history ends, sell its original shares at the last recorded close with the engine's ordinary sell slippage/fees. This is not a claim that such a trade was possible or that it equals the corporate consideration. Keep all other v4 panel, signal, cost, and exit assumptions unchanged. Test ₹50k and ₹1L, each with 6 and 10 uncapped slots. Compare CAGR, drawdown, ended-history events, and NAV to the zero-recovery reference. The purpose is to measure how sensitive the headline is to the terminal-event assumption, not to pick the better number.

Actual settlement still requires an event ledger with effective dates, successor-share entitlement, fractional treatment, offer mechanics, and cash/share availability dates. Neither the zero-recovery nor last-close scenario may be promoted as the true CAGR.
