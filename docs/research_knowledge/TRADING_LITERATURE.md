# Trading Literature & Hypothesis Knowledge Base

**Purpose:** Consolidated reference tracking extracted trading concepts alongside exact empirical provenance, proxy distinctions, existing Learning Lab overlaps, dataset readiness, controls, and current research status.  
**Evidence Standard:** Practitioner teachings and secondary summaries (including NotebookLM synthesis notes) are treated strictly as **hypothesis generators**, never proof of profitability. Page numbers or verbatim quotes not directly verified against primary checked-in texts are omitted rather than fabricated.

---

## 1. Core Books, Frameworks & Communities Reviewed

### 1.1 The Trader's Handbook (Momentum / Stage Analysis / Leadership Themes)
- **Original Reported Teaching:** Identifies emerging market leaders transitioning out of bases or showing relative strength during broader market weakness, pairing abnormal volume/participation ("highest volume ever / 1-year / IPO") and clean trend structure with trailing moving-average management and disciplined risk control.
- **Available Source References:** Internal user research notes & extracted hypothesis list (Learning Lab prompt spec §4–6; no checked-in primary book text in repo, so specific page citations are unverified and omitted).
- **Author-Defined Rules vs Researcher-Derived Proxies:**
  - *Author-inspired concepts:* RS leadership before price breakout, outperformance in corrections (~60%+ sessions), abnormal single-session volume (`HV1`/`HVE`/`HVIPO`), market breadth health (`% > 50/200 SMA`), two-close market cycle risk-off (`EMA21`), partial trims + breakeven stops.
  - *Researcher-derived proxies required:* Fixed lookbacks (`252d` high for `RS_Line`, `5%–10%` benchmark drawdown definitions for causal corrections, `₹3 Cr / ₹10 Cr` 50d median nominal turnover instead of US dollar volume thresholds, `252`-bar trailing volatility/beta matching).
- **Existing Research Overlap:** High-RS/ADR breakouts (`scripts/study_high_rs_adr.py`), multibagger anatomy (`research/MULTIBAGGER_ANATOMY_5Y_FINDINGS_2026-11-28.md`), `emerging_leadership_2026_12` (`ΔRS252_21`).
- **Data Readiness (`clean_panel_execution_v2.parquet`):** OHLCV + `^CRSLDX` ready for price/RS-line/correction/breadth rules; historical sector, fundamental surprise, and verified IPO listing dates are **not** ready for non-fundamental OHLCV tracks.
- **Appropriate Control Group:** `Same-month × RS_252 × beta/volatility × liquidity` matched eligible EQ stocks; `S03`-style ordinary price breakouts; incumbent `TrendMomentumPITStrategy` and `MinerviniStrategy`.
- **Intended Application:** Track 1 (Correction Resilience), Track 2 (HV1 Participation), Track 3 (RS-Line Leadership), Track 4 (Breadth Conditioning).
- **Known Limitations:** Thresholds (`60%`, `250d`, `40% DCR`) originate largely from US equities; importing US filters (e.g. `12-1` momentum skip) failed empirically on NSE (`-2.39 pp` CAGR drag).
- **Current Research Status:** Active hypothesis pipeline organized sequentially into Tracks 0–4 and §6 Deferred Backlog.

### 1.2 Mark Minervini — Volatility Contraction Pattern (VCP) & Stage 2 Trend Template
- **Original Reported Teaching:** Buy stocks already in a Stage 2 institutional uptrend (`Price > SMA50 > SMA150 > SMA200`, rising `SMA200`, off 52w low, near 52w high, `RS >= 70`) that form progressively tighter price contractions (`T1 > T2 > T3`) accompanied by volume contraction (`dry-up`) and break pivot resistance on above-average volume with tight initial risk (`<= 8%–10%`).
- **Available Source References:** Local codebase [`src/nse_quant_lab/strategies/minervini.py`](../../src/nse_quant_lab/strategies/minervini.py), audited upstream snapshots [`external/phase0_audit/`](../../external/phase0_audit/), [`docs/TECHNICAL_PATTERN_INDEPENDENT_REVIEW_2026-12-03.md`](../TECHNICAL_PATTERN_INDEPENDENT_REVIEW_2026-12-03.md).
- **Author-Defined vs Researcher Proxies:** Trend Template 8-criteria (`minervini.py`) closely matches published Trend Template rules; VCP contraction detection used clean-room ZigZag (`5%`) + pivot-state (`CONTEXTUAL_VCP_AB_PROTOCOL_2026-12-03.md`) and fixed-bar contraction tests (`PROTOCOL.md`).
- **Existing Research Overlap:** Completely covered across `MinerviniStrategy` (`R5`, `R13`: `18.02%` 20y CAGR vs `TrendMomentumPIT` `20.50%`), `technical_patterns_2026_12` Phase 1A/1A.1/1A.2, Stage A fixed-R swing (`+0.072R` unmatched), Exit Compatibility (`-1.62%/-1.75%`), and Audited Contextual VCP (`-0.817R` strict match vs ordinary Stage 2 breakouts, `61.4%` strict match coverage).
- **Data Readiness:** Fully supported (already executed on `v2`).
- **Control Group:** Ordinary Stage 2 breakouts (`A_ORD60_STAGE2`) and non-VCP momentum/Minervini entries (`E00`).
- **Intended Application:** Trend Template remains a live production baseline (`MinerviniStrategy`); geometric VCP entry filters rejected.
- **Known Limitations:** Delayed entry waits (`E01`) missed `75%–79%` of 2x winners; strict VCP matching coverage `< 70%`; VCP setups failed in `2024–2026`.
- **Current Research Status:** **`MinerviniStrategy`: DEPLOYED BASELINE (`R13`). VCP / Geometric Patterns: FORMALLY CLOSED (`NO GO`, Dec 3, 2026) — DO NOT REOPEN.**

### 1.3 Rocket Base (Explosive Momentum Retention & Tight Base)
- **Original Reported Teaching:** Stocks that stage an extreme multi-week/multi-month impulse and refuse to pull back deeply, holding tightly near highs before launching a secondary leg.
- **Available Source References:** Extracted literature themes (`§4` / `§6`), operationalized conceptually alongside High Tight Flags and Impulse-Consolidation breakouts.
- **Author-Defined vs Researcher Proxies:** Operationalized first via `P06_BULL_FLAG` (`>= 20%` 20d impulse, 5d flag) and `impulse_consolidation_2026_12` (`>= 25%` 20–40d impulse + buying-force `UD_TO_40 >= 1.5` + `7–25d` `<= 15%` box + `<= 0.75x` dry-up + `1.5x` breakout volume). Extreme `Rocket Base` retention (`+50%–100%+` surge variants) remains distinct in §6 backlog.
- **Existing Research Overlap:** Covered for moderate impulses (`>= 20%–25%`) by `P06_BULL_FLAG` (`-0.409R`/`-0.507R`) and `impulse_consolidation_2026_12` (`NO GO`: `0/144` matched BH wins, `10.59%` CAGR vs `B0_PROD_TM` `23.12%`).
- **Data Readiness:** Daily OHLCV ready; intraday ORB triggers unavailable without intraday history.
- **Control Group:** `S02` (impulse+box without buying force/dry-up) and `RS_252`-matched eligible pools.
- **Intended Application:** Swing/trend continuation (moderate-impulse version rejected; extreme retention deferred).
- **Known Limitations:** Buying after daily breakout close suffers immediate `5d` mean reversion (`-0.47%`) on NSE.
- **Current Research Status:** Moderate Impulse-Consolidation **`NO GO` (Dec 4, 2026)**; Extreme Rocket Base retention **DEFERRED (§6 Backlog)**.

### 1.4 IPO Base & Recent-Listing Lifecycles (`HVIPO`, EMA25 Support)
- **Original Reported Teaching:** Recent IPOs forming a shallow first consolidation ("IPO Base") or setting Highest Volume Since IPO (`HVIPO`) and riding short-term moving-average support (e.g., `EMA25`) often initiate major multi-year runs long before `200–252`-day indicators exist.
- **Available Source References:** Extracted notes (`§4`, `§6`) and local repo study [`research/MULTIBAGGER_ANATOMY_5Y_FINDINGS_2026-11-28.md`](../../research/MULTIBAGGER_ANATOMY_5Y_FINDINGS_2026-11-28.md) (`multibagger_anatomy_recent_ipo_2026-11-28/summary.json`).
- **Author-Defined vs Researcher Proxies:** Local study used `60–259` bars in panel (`1,772` rows, `53` 2x stocks, median first winning entry at `91` bars); lacked true NSE exchange listing dates or first-day IPO close anchors.
- **Existing Research Overlap:** `multibagger_anatomy_recent_ipo_2026-11-28` showed short-history winners exist (`10.05%` 1y 2x row rate) and `15/21` with `>= 120` bars lacked `1.5x` turnover ratio, proving `252`-bar gates miss early IPO moves.
- **Data Readiness:** **BLOCKED FOR PURE IPO STUDIES** — `clean_panel_execution_v2.parquet` has no `listing_date` column; first row in panel reflects database/archive start (`917` stocks start in Q1 `2006`), SME transfers (`SM` series), or coverage start rather than guaranteed IPO date.
- **Control Group:** Same-month seasoned vs short-history stocks with verified listing cohorts.
- **Intended Application:** Track 2 (`HVIPO` readiness audit only) and §6 Deferred IPO Lifecycle (`EMA25` support).
- **Known Limitations:** Left-censoring and missing exchange listing-date table prohibit naive `HVIPO` claims.
- **Current Research Status:** **DATA-BLOCKED** pending verified NSE listing-date master (`§6` Deferred Backlog; Track 2 audits readiness).

### 1.5 TraderLion & Deepvue Methodologies (RS Line New High Before Price, Breadth & Volume)
- **Original Reported Teaching:** Combine institutional-quality participation (`HV1`, `HVE`, `Pocket Pivot` / `Buying Force`), Relative Strength (`RS`) Line making new highs ahead of price (`RS Line Blue Dot`), market breadth cycles (`% > 50/200 SMA`), and earnings/sector sponsorship.
- **Available Source References:** Extracted hypothesis notes (`§4`, `§5` Tracks 2–4).
- **Author-Defined vs Researcher Proxies:**
  - *Researcher proxies needed:* Fixed `252d` lookback for `RS_Line(t) = AdjustedClose(t) / BenchmarkClose(t)` (`L01`), strict contemporaneous EQ liquidity denominator for breadth (`% > SMA50`, `% > SMA200`, `Price > EMA21 > SMA50 > SMA200`), rupee liquidity floor instead of USD `$3M`.
- **Existing Research Overlap:** `pocket_pivot_pit` in early candidate comparison (`10.59%` 20y CAGR, `R7`, non-authoritative copy); `AlphaSemivolPITStrategy` (`R12`: `19.71%` CAGR).
- **Data Readiness:** `RS_Line` (`^CRSLDX` 100% session match to `v2`) and market breadth (`EQ`, trailing `>= 200` bars) are **READY**. Volume `HV1` requires accounting for split-adjusted `volume` vs `turnover` mismatches and `63` unverified CA transitions (`29` in `2020–2026`).
- **Control Group:** `L00` (ordinary absolute-price breakout) and `L02` (simultaneous RS + price breakout); prior-momentum/beta/proximity controls.
- **Intended Application:** Track 2 (`V01–V04`), Track 3 (`L00–L02`), Track 4 (Breadth Conditioning).
- **Known Limitations:** RS-Line highs during bear rallies can just reflect low beta / slow decline unless controlled for benchmark direction and proximity to 52w high.
- **Current Research Status:** Track 2 audited for volume readiness in this phase; Tracks 3 & 4 queued sequentially after Track 1.

### 1.6 Qullamaggie & Stockbee Methodologies (`EP`, `HTF` / Breakout + Tight Trail, `10/20 EMA` / `EMA21` Swing)
- **Original Reported Teaching:** Buy explosive momentum breakouts after tight consolidations or catalyst gaps ("Episodic Pivots", "High Tight Flags") intraday via Opening Range Breakouts (`ORB`) with tight stop at day low (`LOD`) / `1× ADR`, trimming `30%–50%` into 3–5 day strength, and trailing fast `10/20 EMA` (or two-close `EMA21`) with rapid market-regime switches (`index 10 > 20 EMA`).
- **Available Source References:** Community/practitioner synthesis (`§4`), cross-checked against repo studies (`scripts/study_high_rs_adr.py`, `research/10_ema_pullback/`, `research/impulse_consolidation_2026_12/`).
- **Author-Defined vs Researcher Proxies:** Daily EOD bars require testing EOD signal -> `t+1` open fills rather than intraday `ORB`, losing breakout-day momentum and introducing overnight gap risk.
- **Existing Research Overlap:**
  - Retail `10 EMA` study suffered ~41% transaction friction drag (per `MOMENTUM_ENHANCEMENT_RESEARCH_REPORT.md` §1).
  - `HighRsAdrBreakout` (`ADR20 > 4%`, `EMA10/20` touch, `SMA50` exit): `14.03%` CAGR (`-47.22%` MDD, `2025: -26.93%`, top-10 trades = `121%–123%` of net profit).
  - `impulse_consolidation_2026_12`: `NO GO` (`10.59%` CAGR, `2025: -19.99%`, `ex-Top3 < 0`).
- **Data Readiness:** Daily EOD ready; **intraday ORB (`HVC Day 2` / `Oops Reversal` / intraday stop ordering) NOT supported** without intraday bar datasets.
- **Control Group:** EOD Trend Momentum (`TrendMomentumPITStrategy`); matched `RS_252` breakouts.
- **Intended Application:** Deferred trade-management diagnostics (`partial trims`, `2-close EMA21`) ONLY if an upstream entry signal passes Phase 3–4 gates first (§10).
- **Known Limitations:** High turnover incurs severe Indian STT + `₹14.75` DP + slippage drag on `₹50k–₹1L` accounts; EOD-confirmed entries underperform intraday claims.
- **Current Research Status:** Daily EOD breakout analogs **REJECTED (`NO GO`)**; Intraday/trade-management overlays **DEFERRED (§6)**.

### 1.7 Abnormal Volume, Momentum Quality & PEAD / Earnings Continuation
- **Original Reported Teaching:** Sustained institutional volume expansion, smooth trend quality / low downside volatility (`alpha_semivol`), and Post-Earnings Announcement Drift (`PEAD`: exceptional quarterly surprise + margin expansion + `3x` announcement volume + post-event consolidation entry).
- **Available Source References:** [`src/nse_quant_lab/strategies/alpha_semivol_pit.py`](../../src/nse_quant_lab/strategies/alpha_semivol_pit.py), [`src/nse_quant_lab/strategies/pead_pit.py`](../../src/nse_quant_lab/strategies/pead_pit.py), [`docs/EML_AUDIT_AND_STRATEGY_LEARNINGS_2026-12-02.md`](../EML_AUDIT_AND_STRATEGY_LEARNINGS_2026-12-02.md), [`research/emerging_leadership_2026_12/FINDINGS_PHASE3_4_2026-12-03.md`](../../research/emerging_leadership_2026_12/FINDINGS_PHASE3_4_2026-12-03.md).
- **Author-Defined vs Researcher Proxies:** `AlphaSemivolPITStrategy` uses `(0.5*mom_6m + 0.5*mom12_1)/semi_vol126` (`SMA150/200`); `PEADPITStrategy` requires 6-point forensic check + `YoY >= 20%` + `OPM +200 bps` + `Vol >= 3x SMA20`; `EML` audit used PIT v5c filings.
- **Existing Research Overlap:**
  - `AlphaSemivolPITStrategy` (`R12`): `19.71%` 20y CAGR (`-42.2%` DD), slightly behind `TrendMomentumPIT` (`20.50%`).
  - `ab_momentum_enhancements`: `skip_1m_reversal` rejected (`18.11%` < `20.50%`); `Inverse-ATR sizing` (`[0.5x, 1.5x]`) showed `22.04%` CAGR / `-38.3%` DD on `2007–2026` historical panel (in-sample; pending independent holdout & unresolved CA fixes per `RESEARCH_CLOSEOUT_2026-11-22.md`).
  - `EML` audit: `36%` headline retracted (mixed standalone/consolidated YoY comparison); consistent-basis runs `19.1%–22.2%` with `-42%` to `-44%` DD.
  - `emerging_leadership_2026_12` (`Track 0`): `A01–A03` (`ΔRS252_21`, `TO_EXP >= 1.5`) **`NO GO`** (`0` BH-significant improvements over recent return controls).
- **Data Readiness:** Price/volume (`v2`) ready for Track 2 (`V01–V04`); **fundamental PIT v5 store failed 7 integrity gates (`INCOMPLETE`)**, blocking historical earnings-acceleration backtests.
- **Current Research Status:** `AlphaSemivolPIT`: Live/paper (`R12`). `Track 0 RS Accel`: **CLOSED `NO GO`**. `Earnings/PEAD`: Separate fundamental-data remediation required (`§3` excluded from this OHLCV track).

---

## 2. Active Research Tracks (Tracks 0–4 Mapping)

| Track | Primary Question | Required Features | Control Group | Panel Readiness (`v2`) | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Track 0** | Does `ΔRS252_21` + turnover expansion predict leaders early or improve production ranking? | `A00..A05` (`45<=RS<85`, `ΔRS>=15`, `TO_EXP>=1.5`) | `ret21_q`, `ret63_q`, `CTRL_RECENT_RET21`, native `TM` / `Minervini` | Ready (`3,448` syms) | **COMPLETE — `NO GO` (Dec 3, 2026)** |
| **Track 1** | Do stocks outperforming / recovering fast during causal benchmark corrections outperform comparables? | `R01` (all corr sessions), `R02` (down-days), `R03` (observable recovery) | Matched `month × RS_252 × beta × vol_63 × liquidity` | **READY** (`^CRSLDX` 0 missing dates; 5–6 episodes `2022–2026`) | **AUDIT & PROTOCOL FROZEN NEXT (`§14.5`)** |
| **Track 2** | Does `HV1` (highest 250d share-adjusted vol + DCR/pos ret + persistent turnover) outperform? | `V01` (`RVOL`), `V02` (`HV1` adj), `V03` (`HV1+Pos+DCR`), `V04` (10d persistence) | Same-date `RS × liquidity × pos-day` controls | **READY for `HV1_250d` (with CA quarantine & turnover caveats); BLOCKED for `HVE`/`HVIPO`** | **COMPLETE — CLOSED `NO GO` (`2026-12-05`)** (`HVIPO` remains **DATA-BLOCKED**); 3 discoveries preserved (`§3`) |
| **Track 3** | Does `RS_Line` 252d high *ahead* of price high identify breakouts & leaders earlier? | `L00` (price BO), `L01` (`RS_Line` high, price below high), `L02` (simultaneous) | `L00`, `L02`, benchmark-regime × beta × high-proximity (`RS_252`, `ret_21/63`, `dist_52w_high`) | **READY** (`^CRSLDX` 100% aligned) | **APPROVED — PHASE 0–1 PROTOCOL & FEASIBILITY IN PROGRESS (`2026-12-05`)** |
| **Track 4** | Does contemporaneous EQ breadth / benchmark `EMA21` two-close state condition existing strategies? | `% > SMA50/200`, `% aligned`, `% 252d high`, causal `2-close < EMA21` | `^CRSLDX >= SMA200` (`R1`), unconditional baseline | **READY** | **QUEUED AFTER TRACK 3** |

---

## 3. Preserved Empirical Discoveries from Closed Tracks (Not Portfolio Edges)

> [!NOTE]
> The empirical observations below are signal/candidate-pool properties documented under research assumptions (`2022–2026` exploratory window, stateless forward marks, `eval_v2`). They are **NOT** certified production portfolio returns or standalone trading edges.

1. **Static `RS252` Capped-Budget Weekly Benchmark (`Track 2`, `2026-12-05`):** Under capped-budget (`K <= 10` picks/Friday on common `>=3`-candidate Fridays, NOT equal realized counts; pre-remediation `10Cr`: `1,780` picks across `223` syms on `178` Fridays vs `V04` `1,256` on `684` syms; `3Cr`: `2,050` across `253` syms on `205` Fridays), `CTRL_STATIC_RS252` (`close > SMA200`) achieved **`+38.162%`** (`>= ₹3 Cr`) and **`+42.363%`** (`>= ₹10 Cr`) descriptive `252d` mean `ret_write_off` with **`24.92%`–`25.37%`** `touch_2x_252d` in frozen outputs. After `eval_v2` remediation (`P0.1` no `exec_ok` pre-filter, `P0.4` round-trip slippage, `phase1_2022_2026_v2`): **`+37.974%`** (`37.250%` cash-aware, `24/2060` failed fills, `24.98%` `touch_2x`) at `>= ₹3 Cr` and **`+42.238%`** (`41.768%` cash-aware, `13/1790` failed fills, `25.44%` `touch_2x`) at `>= ₹10 Cr`. Repeated issuer selections overlap `252d` horizons (`NOT` independent-trade probability; `< 15` blocks `DESCRIPTIVE_ONLY`).
2. **`BRK_250` Short/Medium-Term Excess (`Track 2`, `2026-12-05`):** Pure 250-bar closing price breakout (`BRK_250`) produced positive `60`-session excess returns over same-date eligible EQ averages (`exc_wo_60d = +1.054% -> +1.052%` post-slippage, `p = 0.004`, `BH q = 0.044` at `>= ₹3 Cr`; `+0.911% -> +0.909%`, `p = 0.021`, `BH q = 0.152` at `>= ₹10 Cr`), whereas all `V01–V04` volume/turnover rules were negative at `60d`.
3. **`TrendMomentumPIT` Eligibility vs Top-15 Ranking Gap (`Track 2`, `2026-12-05`, MATERIALLY REVISED under `P0.3`):** Legacy `eval_v2` `252d` broad-window overlap (`[base_sess-21..horizon_end_sess)`, counting post-doubling monthly rebalances) reported `>= ₹10 Cr` pool capturing **`526/530`** (`4` missed) and `Top-15` **`154/530`** (`376` missed) (`>= ₹3 Cr`: `741/853` pool, `180/853` `Top-15`). Under symmetric **actionable pre-target capture** (`phase1_2022_2026_v2`: `sig_sess < first_target_sess`, executable mature own entry, own `2x` attained within `< horizon_end_sess`), **`TM_ELIG_POOL` captured `182` and missed `346` actionable `2x` episodes (`TM_TOP15`: `33` captured, `495` missed)** at `>= ₹10 Cr` (`>= ₹3 Cr`: pool `130` captured / `721` missed; `Top-15` `29` / `822`). Logged in [`RESEARCH_BACKLOG.md`](RESEARCH_BACKLOG.md).
