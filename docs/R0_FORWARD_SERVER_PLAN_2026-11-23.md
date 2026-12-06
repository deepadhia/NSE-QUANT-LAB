# R0 forward test: data, compute, and server plan

**Status (2026-11-23): PLAN — not deployed or activated.** This is a no-money monthly signal and outcome study. It does not place orders, seed a production strategy, or certify a historical CAGR. The frozen screen is `R0-v2` in `scripts/forward_log_r0.py`; the earlier October 30 log is a pilot observation because it predates the next-month-session completeness gate.

## 1. Architecture decision

Build and run the R0 screen on the local research machine. Transfer only the accepted monthly result bundle to the server for durable storage, viewing, and missed-run alerts. Do not put the full price panel and XBRL ingestion workload on the current production VM.

Evidence: on 2026-11-23 the server had 2 CPUs, 954 MiB total RAM (about 460 MiB available), and 37 GB free disk. The local `study_multibagger_inflection.load_panel()` process used about **1,800 MiB resident memory** after loading the 3,989-symbol panel, before completing the R0 screen. The server lacks the panel, combined PIT store, and forward log. A file copy alone would not make that loader reliable there. The current runner reads Parquet, so writing filings to MongoDB would also require a new loader and would not remove the price/history memory requirement.

```text
Official price + filing + corporate-event sources
                 |
           Local immutable build
                 |
      Data and rule acceptance gates
                 |
     Frozen monthly result bundle
                 |
       Hash-verified transfer
                 |
       Server archive + dashboard
```

## 2. Data contract for each month

1. **Freeze a broad universe before looking at outcomes.** From the dated price panel, include all active names meeting R0's price and trailing 50-bar turnover floors, then fetch filings for that broad list. Do not first filter on earnings, market cap, future return, or eventual survival. The October 30 pilot generated 2,094 broad download symbols; the final R0 band is narrower.
2. **Price snapshot.** Download official daily bhavcopies through the signal month and at least the first next-month session. Preserve raw archives; build a new versioned canonical and execution panel. Validate session coverage, duplicates, OHLC, series, raw versus adjusted prices, and exceptional jumps. The existing panel ends 2026-10-30.
3. **Identity and actions.** Refresh the symbol-change map and split/bonus corporate-action evidence through the new panel date. The current action file's latest ex-date is 2026-10-23. No verified automated refresh exists yet. A missing source check blocks the monthly bundle; a price discontinuity is not silently treated as a sale or a signal.
4. **Filings.** Refresh NSE integrated listings for every broad-universe name, download new or revised XML files, record the exact source URL and file SHA-256, use `broadcast_Date` rather than `creation_Date`, and keep all revisions. Parse the declared period, basis, metrics, and context; missing facts stay unknown. Use the price-session calendar to assign the first usable session after publication. The strict downloader must exit nonzero on a failed XML or missing broadcast time. The previous combined store contains older creation-time rows; label this lineage limitation and rebuild the historical base as a new version if uniform broadcast provenance becomes a release gate.
5. **As-of selection.** Run the unchanged R0-v2 formula only at the completed month-end close. Exclude filings not yet available at that decision time and those older than the frozen 120-day freshness guard. Keep an exclusion ledger with reasons and counts; never patch a historical row after seeing its return.

## 3. Build, acceptance, and bundle

The versioned local work directory is `data/pit/r0_forward/YYYY-MM-DD/`. The source and build commands, including their versioned output flags, are in `docs/R0_FORWARD_TEST_SETUP.md`. A monthly run is accepted only after all of these pass:

- The price panel contains the signal session and a following-month session; the expected exchange sessions are present or an exception is documented from the source archive.
- Every broad-universe listing request completed; every new XML is downloaded or explicitly failed; all successful new XML hashes are accounted for by the parsed store or an exclusion ledger. No missing broadcast-time file is promoted to proven.
- The identity and corporate-action check is current. All new adjusted-price factor changes and large raw jumps are explained or quarantined.
- No duplicate `(security, filing hash, release time)` or `(symbol, date)` records; no metric period/basis mismatch on the checked sample; no filing becomes effective before broadcast.
- R0 selection is deterministic from the frozen panel/store and unchanged under removal of all post-decision inputs. The available September 30 research parity reference matched 46/46 R0 names and 608/608 eligible rows; October has no research-cache reference and cannot be called a parity check.
- The original October log stays untouched. A repeat of a later month either produces the same hashes and picks or fails and opens an explicit corrected revision; it never silently replaces the previous observation.

The accepted **server bundle** for one as-of month contains `manifest.json` (UTC build time, IST decision date, rule version, source URLs/versions, Git HEAD plus hashes of any uncommitted code, source and output SHA-256, row counts, exclusions and unresolved gates), `universe.csv`, `signals.csv`, `excluded.csv`, and a validation report. Store the full raw XML, Parquet price panel, and PIT store locally with a backup; the server does not need them to display the frozen result. Copy the bundle to a temporary server directory, verify every hash there, then atomically rename the directory to `r0_forward/YYYY-MM-DD/revision-1/`. Never overwrite an accepted revision.

## 4. Server behavior

- The server receives and serves the small immutable bundle; it does **not** download thousands of XML files, build the full panel, run the current Pandas R0 loader, or trade.
- A read-only R0 view should show signal date, rule version, input age, selected names and metrics, band-universe count, exclusions/data warnings, bundle hash, and whether a next-open mark is available. Keep it separate from portfolio NAV and broker/paper execution tables.
- A server timer may check for a missing accepted bundle after the monthly data window and alert the operator. It must never synthesize an empty signal list on timeout, use last month's list as current, or place an order.
- Run `--update` locally on later price snapshots to add next-open, six-month, and twelve-month outcomes against the same-month band. Transfer those outcome reports as **new derived revisions**; preserve the original selection bundle. Report the number of mature observations and uncertainty, not a headline CAGR from a few signals.
- No MongoDB write is required for this first version. If a database-backed view is later needed, use a dedicated append-only research collection with unique `(rule_version, asof_date, revision)` and source bundle hashes. Do not mix it with `strategies`, `positions`, `orders`, or `trades`.

## 5. Rollout sequence and gates

| Phase | Deliverable | Exit condition |
| --- | --- | --- |
| A. Source refresh | Versioned price panel, dated actions/renames, fresh NSE XML manifest | Every required source complete or a named blocker; no R0 log yet |
| B. Local dry run | Reproduce September parity and October pilot from frozen inputs; exercise missing-price, missing-filing, revision, and duplicate-run failures | Tests and independent counts match; no silent empty result |
| C. First new month | November 30 signal built only after a December price session and source checks | Frozen universe, signals, exclusions, hashes, and validation report inspected |
| D. Server archive | Small bundle transferred and verified in a new directory | Server hashes match local; read-only view shows same counts and names |
| E. Monitoring | Monthly missed-bundle alert and later outcome updates | No duplicate month, no unreported data gap; original signals immutable |

**Time estimate:** Roughly 1–2 focused days for the remaining verified corporate-action/identity refresh, bundle validator, and first end-to-end local cycle once the next completed month and following session exist; external-source or parser discrepancies can extend this. Budget another 1–2 days for the server's hash-verified archive, read-only view, and missed-bundle alert. A production paper-trading account is a larger separate project requiring an explicit portfolio, sizing, exit, and fee specification plus `docs/STRATEGY_ONBOARDING_AND_PARITY_PLAYBOOK.md` gates. Measure memory before considering a server-side full loader; the present VM is below the observed panel-load requirement.

The published [NSE 2026 capital-market holiday circular](https://nsearchives.nseindia.com/content/circulars/CMTR71775.pdf) lists November 24 as a holiday and does not list November 30. Confirm the actual November 30 and following-month bhavcopy sessions before freezing the date.

**Change control:** This plan does not authorize a deployment, production database migration, broker order, commit, or push. Those steps remain separate from preparing the local no-money evidence.
