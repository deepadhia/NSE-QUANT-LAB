# Multibagger-vs-inflection study: predeclared definitions (written 2026-11-21 BEFORE any result was computed)

Goal (user, 2026-11-21): find small/mid-cap multibaggers from fundamental inflection. Multibagger = **3x within 3 years** or **5x within 5 years**.
Question: of every such winner in the panel, how many would the point-in-time inflection signal have caught, how early, why were the rest missed,
and how often does a signal turn into a multibagger (precision) versus a random small/mid stock (base rate / lift)?

Inputs: `data/pit/v5/bitemporal_financials_v5.parquet` (strict: only filings with exchange-proven release time, non-quarantined),
`external/nse_archive/clean_panel_execution_v2.parquet`. Status of both: INCOMPLETE (see docs/PIT_V5_STATUS_AND_OPEN_GATES_2026-11-20.md).

## 1. Small/mid-cap universe (PIT market-cap proxy)
- shares (current-share basis) = PAT / EPS from each strict filing, only where |EPS| >= 0.2 and PAT, EPS have the same sign, divided by the panel
  `price_adjustment_factor` on the filing date (makes estimates split/bonus invariant). Shares at date t = median of the last up to 4 estimates known at t.
- market cap(t) = adjusted close(t) x shares. Rank all estimated symbols at every month-end. Large cap = rank <= 100 (AMFI convention). Mid = 101-250. Small = 251+.
- Small/mid scope = rank > 100 at the last month-end on/before the signal or trough date. Signals/episodes with unknown cap are reported separately, never silently included.
- Validation of the proxy: against Nifty 50 / Nifty Midcap 150 membership lists in `external/nse_archive/lists/` (current constituents only) and a few shares counts known from memory (labelled as such).
- Liquidity/price floors identical to the production runs: 50d mean turnover >= Rs 20 lakh, nominal close >= Rs 10, financials excluded.

## 2. Multibagger episodes
- Price series: panel adjusted `close`, 5-day centred rolling median (suppresses single bad prints). 3 years = 756 trading bars, 5 years = 1260 bars.
- Day t is "marked" if max(price over the next N bars) / price(t) >= K. Marked days separated by <= 20 bars form one cluster = one episode;
  the episode start (trough) is the marked day with the largest forward ratio, the peak is the maximum inside its window.
- Sets: A = (K=3, N=756), B = (K=5, N=1260). B episodes are a subset-style view of longer runs; both reported.
- Artefact flags (episodes kept but tagged; the headline uses CLEAN only): unexplained adjustment-factor change without a recorded split/bonus,
  newly listed (< 250 bars of history at trough), illiquid at trough (50d turnover < Rs 20 lakh), single-day |return| > 35% inside the run (tag only, not excluded).
- Windows censored by the end of data (2026-10-30) are labelled censored; they can still be winners if the threshold was already reached.

## 3. Signal = production logic, unconstrained by portfolio slots
- Production class: `FundamentalInflectionStrategy` (scratch/backtest_inflection_portfolio.py) over `PEADPITStrategy`, parameter set `inflection_v1` with the `narrowed_unsourced` forensic policy used by the archived runs:
  rev YoY >= 25%, OPM delta >= 200 bps, forensic checks (unsourced ones omitted), SUE >= 0.8, day-0 volume >= 2.0x prior 20d mean, close >= EMA200 (structural gate),
  breakout close >= 0.995 x day-0 high, entry window 3-25 trading days, announcement 2-35 calendar days old, one entry per announcement.
- My event evaluator mirrors it with parametrised gates; it is only trusted if it reproduces the real class's signal set (parity check), and the real class's trades from the archived run are a subset of its signals.
- Signal date = decision date (close). Entry = next session open of the symbol x 1.0025 (slippage), adjusted basis. No stops, no slot limit, no sizing.

## 4. Outcome and classification rules
- Forward outcome of a signal: max 5-day-median price within 756 bars after entry / entry fill >= 3 ("hit 3x/3y"); within 1260 bars >= 5 ("hit 5x/5y"). Uncensored = full window inside the data.
- Episode vs signal (variant V0): a signal "covers" an episode if its entry date is in [trough - 90 days, peak). Entry multiple m = entry fill / trough price.
  EARLY: m <= 1.5. LATE: 1.5 < m <= 2.5. AFTER: no covering signal with m <= 2.5. Lead time = trough date to entry date.
- Evaluable at all = symbol has >= 5 strict filings and trough >= (effective date of the 5th filing) - 60 days; otherwise PRE_COVERAGE. Symbols with no strict filing = NO_FILINGS (split alive/ended).
- Blocker for a missed evaluable episode: take filings announced in [trough - 60d, date the price first reaches 2x trough or the peak]; for each, the first failing gate in order
  prior-year-missing, rev<25, OPM<200bps, forensic, SUE, day-0 volume, liquidity/price, trend(EMA200), breakout-in-window. The episode blocker = the failing gate of the event that got furthest. No filing in the window = NO_EVENT_IN_WINDOW.
- Base rate: every month-end 2021-02..censor date, every small/mid liquid non-financial symbol with >= 5 strict filings known (U1), and the subset with close >= EMA200 (U2); entry next open x 1.0025;
  same hit definition. Lift = signal precision / base rate weighted by the signals' own month distribution.

## 5. Variants (predeclared, no tuning, all evaluated; none is "the answer")
| id | change versus V0 |
| --- | --- |
| V0 | production inflection_v1, narrowed forensic |
| V0S | forensic strict (unknown checks block) |
| V1 | growth relaxed: rev >= 20%, OPM delta >= 100 bps |
| V2 | no day-0 volume gate |
| V3 | no forensic gate |
| V4 | no SUE gate |
| V5 | no EMA200 trend gate |
| V6 | growth + trend + breakout only (no forensic, SUE, volume) |
| V7 | growth + breakout only (no trend either) |
| V8 | wide window: 3-60 trading days, announcement 2-90 calendar days |
| V9 | alternative inflection: PAT YoY >= +50% (or turnaround from loss/zero), rev >= 15%, narrowed forensic, trend, breakout; no SUE/volume |

Multiple-testing note: 10 variants x 2 outcome definitions are read as descriptive sensitivity. Selecting the best-looking variant afterwards would be in-sample selection.
Samples are small (the PIT history is only 2020-2026), so intervals are reported, and nothing here is a validated edge.
