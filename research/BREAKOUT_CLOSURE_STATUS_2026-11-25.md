# Breakout research closure audit — 2026-11-25

**Overall label: INCOMPLETE.** This closes specific exposure and evidence questions, not the historical CAGR or readiness for paper/live trading. No strategy threshold, shared backtest engine, paper manager, database, or existing run ledger was changed.

## Closed with checks

1. **Unverified factor exposure in saved breakout fills:** the corrected v4 panel has 61 still-unverified factor transitions. `python scripts/audit_breakout_unverified_actions.py --verified-data --assert-clean` inspected all 12 saved main/followup trade ledgers using the *decision bar before each entry fill* and a 200-bar window; it found **zero** entry-lookback, fill-day, or held-event exposures. This is a gate for these saved filled trades only. It does not verify the source events or certify other strategies.
2. **Ended-position inventory:** `python scripts/audit_breakout_terminal_entitlements.py` found **22** forced zero-recovery exits across the 12 verified runs: PRABHAT 12, JSLHISAR 6, MAHINDUGIN 4. It saved every run/position in `HIGH_RS_ADR_BREAKOUT_TERMINAL_ENTITLEMENTS_2026-11-25.csv` and fails if an unknown ended symbol appears. All 10 merger positions have nonzero fractional successor-share entitlements. The values in this file are *gross contractual entitlements*, not cash credited or realised P&L.
3. **PRABHAT offer terms and schedule:** the [NSE-filed residual exit letter](https://archives.nseindia.com/corporate/PRABHAT_26042021164507_LOFRESIDUALSHAREHOLDERSINTIMATION.pdf) establishes a ₹101/share offer, an April 30, 2021–April 29, 2022 exit window, and an intended monthly payment cycle commencing within 10 working days after each month end; the first follows May 31, 2021. The same filing says trading stopped April 23. The backtest bought PRABHAT on April 13, after the public delisting announcement, and its zero write-off on April 23 is therefore not the documented economic consideration. The offer schedule is verified; a specific investor's valid tender and bank credit are not.
4. **JSLHISAR cessation and earliest supported successor listing:** [NSE/CML/55885](https://archives.nseindia.com/content/circulars/CML55885.pdf) establishes trading suspension from March 9, 2023. [JSL's exchange-filed earnings-call transcript](https://nsearchives.nseindia.com/corporate/JSL_23052023150028_TRANSCRIPT.pdf) reports listing approval for the merger shares on April 11, 2023. The 195:100 share ratio is documented in the earlier event evidence. April 11 is a listing approval date, not proof that every investor's shares were credited and sellable that day.
5. **MAHINDUGIN fractional treatment:** the [Mahindra CIE scheme](https://www.cie-india.com/assets/pdf/ppi/Stock-Exchange-Communications/2014/10-05-2014%20-%20Notice%20of%20Postal%20Ballot.pdf) specifies 284 successor shares per 100 old shares and states that fractional entitlements are pooled, sold by a trustee, and the net proceeds distributed after taxes and expenses. The [company annual report](https://www.cie-india.com/assets/pdf/ppi/annual%20reports/Annual%20Reports/MCIE-Annual%20Reports/Annual%20Report%202014%20-%202015.pdf) confirms allotment on January 2, 2015. The actual fractional cash amount and receipt date remain unknown.

## Still open

- **Executable event-aware replay:** determine and encode PRABHAT tender/cash timing, JSL and CIE account-level successor-share availability, and both mergers' fraction cash values/dates. The existing zero-recovery and last-close paths are sensitivities only. Do not select a date or cash amount to improve returns.
- **Broader data quality:** 61 unverified factor transitions remain in the panel; the zero-exposure result applies only to these 12 filled ledgers. The PIT v5 fundamental dataset still has seven required failures as recorded in `docs/PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md`.
- **Strategy validation:** no untouched independent holdout, realistic benchmark parity, or breakout paper replay. The exploratory breakout cannot be registered as a production strategy from these results.

## Verification

- `pytest tests/test_breakout_action_exposure_audit.py tests/test_breakout_terminal_entitlements.py tests/test_high_rs_adr_unverified_action_guard.py -q`: **7 passed**.
- `python scripts/audit_breakout_unverified_actions.py --verified-data --assert-clean`: **61 unverified transitions; 12 runs; zero exposed fills; exit 0**.
- `python scripts/audit_breakout_terminal_entitlements.py`: **22 ended holdings; 10 fractional merger entitlements; exit 0**.
- `python -m py_compile` for both audit scripts and JSON syntax validation: **exit 0**.
- Full suite and production health check: **not run**; no production or shared engine code was changed in this closure audit.
