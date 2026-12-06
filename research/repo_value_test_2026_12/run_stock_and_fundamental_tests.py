"""Isolated evaluator for Sections 4, 5, 6, and 9:
- Section 4: Current Stock Discovery (A: Learning Lab TrendMomentumPIT, B: Market Lab, C: SectorDesk, D: Tuned in Markets) on 2026-12-04
- Section 5: 12-company Fundamental & Earnings-Inflection Validation (Market Lab NSE endpoints vs Tuned in Markets Yahoo endpoints vs raw NSE)
- Section 6: 5-company Research Note SQGARP Rubric & Time Evaluation
- Section 9: Prospective Discovery Snapshot 2026-12-04
Zero production mutations. Zero MongoDB writes.
"""
import csv
import io
import json
import os
import re
import sys
import time
import urllib.parse
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

load_dotenv(REPO_ROOT / ".env")
from nse_quant_lab.config import BacktestConfig  # noqa: E402
from nse_quant_lab.db.mongo_client import MongoDatabase  # noqa: E402
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy  # noqa: E402

# External modules (loaded dynamically in explicit order)
EXT_ML = str(REPO_ROOT / "external" / "market-lab")
EXT_TM = str(REPO_ROOT / "external" / "tuned-in-markets")

OUT_DIR = Path(__file__).resolve().parent
AS_OF = "2026-12-04"

FUND_SAMPLES = [
    "RELIANCE",    # Large Conglomerate (Cons/SA)
    "TCS",         # Large IT Net-Cash
    "HDFCBANK",    # Large Private Bank (Financial Services)
    "BAJFINANCE",  # Large NBFC (Financial Services)
    "MARUTI",      # Large Auto
    "SUNPHARMA",   # Large Pharma
    "HAL",         # Large Defence PSU
    "TRENT",       # Large Retail (missing in ML SECTORS)
    "LAURUSLABS",  # Mid/Large Pharma (TM live holding)
    "SAILIFE",     # Recent IPO Healthcare (< 4y annual history!)
    "RATNAVEER",   # Small Cap (TM live top holding)
    "CUPID",       # Small Cap FMCG / non-Nifty500!
]

NOTE_EVAL_SYMS = ["RELIANCE", "HDFCBANK", "TRENT", "HAL", "LAURUSLABS"]


def load_universe_and_bench(db):
    p_panel = REPO_ROOT / "external" / "nse_archive" / "clean_panel.parquet"
    df_hist = pd.read_parquet(p_panel, columns=["symbol", "date", "series", "open", "high", "low", "close", "volume", "turnover"])
    df_hist["date"] = pd.to_datetime(df_hist["date"]).dt.tz_localize(None)
    # Keep 2024-01-01 onward (~700 trading sessions, > 260 sessions for all indicators)
    recent = df_hist[df_hist["date"] >= pd.Timestamp("2024-01-01")].copy()
    last_panel_dt = recent["date"].max()

    ft_rows = list(db.db["upstox_fulltier_daily"].find(
        {"date": {"$gt": last_panel_dt.strftime("%Y-%m-%d"), "$lte": AS_OF}},
        {"_id": 0, "symbol": 1, "date": 1, "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1, "turnover": 1, "series": 1}
    ))
    ft_df = pd.DataFrame(ft_rows)
    if not ft_df.empty:
        ft_df["date"] = pd.to_datetime(ft_df["date"])
        ft_df["series"] = ft_df["series"].fillna("EQ") if "series" in ft_df else "EQ"
        if "turnover" not in ft_df:
            ft_df["turnover"] = ft_df["close"] * ft_df["volume"]
        else:
            ft_df["turnover"] = ft_df["turnover"].fillna(ft_df["close"] * ft_df["volume"])
        comb = pd.concat([recent, ft_df[recent.columns]], ignore_index=True)
    else:
        comb = recent
    comb = comb.sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"], keep="last").reset_index(drop=True)

    hist_counts = df_hist.groupby("symbol").size().to_dict()
    ft_counts = ft_df.groupby("symbol").size().to_dict() if not ft_df.empty else {}
    total_hist_map = {s: hist_counts.get(s, 0) + ft_counts.get(s, 0) for s in set(hist_counts) | set(ft_counts)}

    bench_rows = list(db.db["benchmark_ohlcv"].find({"symbol": "^CRSLDX", "date": {"$lte": AS_OF}}, {"_id": 0, "date": 1, "close": 1}))
    bench = pd.DataFrame(bench_rows)
    bench["date"] = pd.to_datetime(bench["date"])
    bench = bench.sort_values("date").drop_duplicates("date", keep="last").set_index("date")["close"].astype(float)
    sym_docs = {d["ticker"]: d for d in db.db["symbols"].find({"is_index": {"$ne": True}}, {"_id": 0, "ticker": 1, "industry": 1, "name": 1}) if d.get("ticker")}
    return comb, bench, total_hist_map, sym_docs


def main():
    db = MongoDatabase.get_instance(os.getenv("MONGO_URI"), "stock_scanner")
    asof_dt = pd.Timestamp(AS_OF)

    print("[1/5] Loading Learning Lab panel + upstox_fulltier_daily through 2026-12-04...")
    comb, bench, total_hist_map, sym_docs = load_universe_and_bench(db)

    sys.path.insert(0, EXT_ML)
    from sm import market as MLM  # noqa: E402
    from sx import universe as MLU  # noqa: E402
    from lab import swing as MLSW  # noqa: E402
    from lab import swing_live as MLSWL  # noqa: E402

    n500 = MLU.nifty500()
    fno_url = "https://www.nseindia.com/api/NextApi/apiClient/marketWatchApi?functionName=getIndicesData&symbol=" + urllib.parse.quote("SECURITIES IN F&O")
    try:
        fno_syms = {r["symbol"] for r in MLM.get_json(fno_url, 20)["data"]["data"] if r.get("series") == "EQ"}
    except Exception:
        fno_syms = set()
    ml_universe_syms = set(n500) | fno_syms

    # Fetch Nifty 50 daily series from Yahoo for Market Lab RS63 calculation
    n50_d = MLM.get_json("https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI?interval=1d&range=5y", 25)["chart"]["result"][0]
    n50_q = n50_d["indicators"]["quote"][0]
    n50_idx = pd.to_datetime(n50_d["timestamp"], unit="s", utc=True).tz_convert(MLM.IST).normalize().tz_localize(None)
    n50_c = pd.Series(n50_q["close"], index=n50_idx, dtype=float).dropna()
    n50_c = n50_c[~n50_c.index.duplicated(keep="last")].sort_index()
    n50_c = n50_c[n50_c.index <= asof_dt]
    ml_nifty = pd.DataFrame({"c": n50_c.values, "sma200": n50_c.rolling(200).mean().values, "roc63": n50_c.pct_change(63).values * 100},
                            index=[x.date() for x in n50_c.index])

    # Build TrendMomentumPITStrategy & compute indicators per symbol once
    print("[2/5] Running A (TrendMomentumPIT), B (Market Lab), D-price (Tuned in Markets _trend) across 2026-12-04...")
    tm_strat = TrendMomentumPITStrategy(config=BacktestConfig(), benchmark=bench, use_regime=True)

    # Import Tuned-in-Markets price trend helper without shadowing `lab`
    sys.path.insert(0, EXT_TM)
    import importlib.util
    spec_scr = importlib.util.spec_from_file_location("tm_lt_screen", Path(EXT_TM) / "lt" / "screen.py")
    tm_scr = None  # load clean inline helper matching lt/screen.py:100-144 directly to avoid pkg collision

    universe_ind = {}
    metrics_rows = {}
    ml_vcp_forming = []
    ml_rs63_candidates = []
    tm_screen_rows = []

    for sym, g in comb.groupby("symbol", sort=False):
        g = g.sort_values("date").reset_index(drop=True)
        if g["date"].iloc[-1] != asof_dt or len(g) < 60:
            continue
        # Fix hist_n to full panel length if symbol started before 2024
        ind = tm_strat.compute_indicators(g)
        if not ind.empty and sym in total_hist_map:
            shift_n = total_hist_map[sym] - len(ind)
            if shift_n > 0:
                ind["hist_n"] = ind["hist_n"] + shift_n
        universe_ind[sym] = ind

        c = g["close"].values.astype(float)
        h = g["high"].values.astype(float)
        l = g["low"].values.astype(float)
        n = len(c)
        hi252 = float(np.max(h[-252:])) if n >= 252 else float(np.max(h))
        dist_hi = float((c[-1] / hi252 - 1) * 100)
        ret1m = float((c[-1] / c[-22] - 1) * 100) if n > 21 else np.nan
        ret3m = float((c[-1] / c[-64] - 1) * 100) if n > 63 else np.nan
        ret6m = float((c[-1] / c[-127] - 1) * 100) if n > 126 else np.nan
        ret12_skip1 = float((c[-22] / c[-253] - 1) * 100) if n >= 253 else np.nan
        adt50m_cr = float(ind["adt50m"].iloc[-1]) / 1e7 if pd.notna(ind["adt50m"].iloc[-1]) else np.nan
        mom_6m = float(ind["mom_6m"].iloc[-1]) if pd.notna(ind["mom_6m"].iloc[-1]) else np.nan

        metrics_rows[sym] = {
            "sym": sym,
            "series": str(ind["series"].iloc[-1]),
            "close": float(c[-1]),
            "adt50m_cr": adt50m_cr,
            "hist_n": int(ind["hist_n"].iloc[-1]),
            "mom_6m": mom_6m,
            "ema100": float(ind["ema100"].iloc[-1]) if pd.notna(ind["ema100"].iloc[-1]) else np.nan,
            "supertrend_dir": int(ind["supertrend_dir"].iloc[-1]) if pd.notna(ind["supertrend_dir"].iloc[-1]) else 0,
            "ret_1m": ret1m,
            "ret_3m": ret3m,
            "ret_6m": ret6m,
            "ret_12m_skip1": ret12_skip1,
            "dist_hi252_pct": dist_hi,
            "in_n500": sym in n500,
            "in_ml_univ": sym in ml_universe_syms,
            "industry": (sym_docs.get(sym) or {}).get("industry") or (n500.get(sym) or {}).get("industry") or "",
        }

        # B. Market Lab swing features & VCP forming / RS leader / RS63 on >= 260 sessions
        if n >= 260 and str(ind["series"].iloc[-1]) == "EQ":
            d_ml = g.set_index(pd.to_datetime(g["date"]))[["open", "high", "low", "close", "volume"]]
            f_ml = MLSW.features(d_ml, ml_nifty)
            i_last = f_ml["n"] - 1
            rs63 = float(f_ml["rs63"][i_last]) if np.isfinite(f_ml["rs63"][i_last]) else np.nan
            st_vcp = MLSWL.setup_state(f_ml)
            sig_vcp, _ = MLSW.s_vcp(f_ml)
            sig_rs, _ = MLSW.s_rs_leader(f_ml)
            if sym in ml_universe_syms:
                if st_vcp["state"] == "FORMING" or bool(sig_vcp[i_last]):
                    ml_vcp_forming.append({"sym": sym, "rs63": rs63, "vcp_trig": bool(sig_vcp[i_last]), "state": "SIGNAL" if sig_vcp[i_last] else "FORMING", "dist_pct": st_vcp.get("dist_pct")})
                if np.isfinite(rs63) and f_ml["uptrend"][i_last]:
                    ml_rs63_candidates.append({"sym": sym, "rs63": rs63, "rs_trig": bool(sig_rs[i_last]), "vcp": st_vcp["state"]})

        # D. Tuned in Markets lt/screen.py exact _trend() math on Nifty 500
        if sym in n500 and n >= 235:
            s150 = float(np.mean(c[-150:]))
            s200 = float(np.mean(c[-200:]))
            s200_old = float(np.mean(c[-222:-22]))
            s50 = float(np.mean(c[-50:]))
            lo52 = float(np.min(l[-252:]))
            mino_base = sum([
                c[-1] > s150 and c[-1] > s200,
                s150 > s200,
                s200 > s200_old,
                s50 > s150 > s200,
                c[-1] > s50,
                c[-1] >= 1.25 * lo52,
                c[-1] >= 0.75 * hi252,
            ])
            parts = [(w, c[-1] / c[-1 - d] - 1) for d, w in ((63, .4), (126, .2), (189, .2), (min(n - 1, 251), .2)) if n > d + 1]
            rs_raw = sum(w * rr for w, rr in parts) / sum(w for w, _ in parts) * 100
            tm_screen_rows.append({"sym": sym, "rs_raw": rs_raw, "mino_base": mino_base, "ret12": ret12_skip1})

    # A. Exact Learning Lab TrendMomentumPIT ranking on 2026-12-04
    tm_cand_df = tm_strat.select_entry_candidates(universe_ind, asof_dt, {}, tm_strat.config)
    tm_eligible = tm_cand_df["symbol"].tolist() if not tm_cand_df.empty else []
    tm_rank_map = {s: idx + 1 for idx, s in enumerate(tm_eligible)}
    print(f"   A. TrendMomentumPIT eligible pool on {AS_OF}: {len(tm_eligible)} symbols; Top-5={tm_eligible[:5]}")

    # C. SectorDesk rs-data & plan.ready / others / top
    sw_html = (REPO_ROOT / "external" / "Market-Dashboard" / "docs" / "swing.html").read_text(encoding="utf-8")
    sd_payload = json.loads(re.search(r"<script[^>]*id=[\"']payload[\"'][^>]*>(.*?)</script>", sw_html, re.S).group(1))
    sd_rs = json.loads(re.search(r'<script[^>]*id="rs-data"[^>]*>(.*?)</script>', sw_html, re.S).group(1))["s"]

    # Fetch Yahoo market cap for all Top candidates so we can compare Mcap >= ₹3,000 Cr fairly!
    sys.path.insert(0, EXT_TM)
    from us import yahoo as TMY  # noqa: E402

    # Build top-20 per method (native + comparable >=₹10Cr & >=226d)
    tm_top20 = tm_eligible[:20]
    ml_top20_uptrend_rs63 = [r["sym"] for r in sorted(ml_rs63_candidates, key=lambda x: -x["rs63"])[:20]]
    # SectorDesk comparable (>=₹10Cr EQ in LL universe) vs raw all-cap RS>=99
    sd_comp_pool = sorted([s for s in sd_rs if s in metrics_rows and metrics_rows[s]["series"] == "EQ" and (metrics_rows[s]["adt50m_cr"] or 0) >= 10.0 and metrics_rows[s]["hist_n"] >= 226],
                          key=lambda s: (-sd_rs[s], -(metrics_rows[s]["ret_3m"] or -999)))[:20]
    sd_native_plan = []
    for p_item in sd_payload.get("plan", {}).get("ready", []):
        sd_native_plan.extend(p_item.get("stocks", []))
    for t_item in sd_payload.get("top", []):
        for st_obj in t_item.get("stocks", []):
            if st_obj["sym"] not in sd_native_plan:
                sd_native_plan.append(st_obj["sym"])
    sd_native_rs_top20 = sorted(sd_rs, key=lambda s: (-sd_rs[s], s))[:20]

    # Tuned in Markets lt/screen.py Top-20 by rs_raw (Nifty 500) & Minervini 8/8
    tm_scr_df = pd.DataFrame(tm_screen_rows)
    tm_scr_df["rs_rating"] = (tm_scr_df["rs_raw"].rank(pct=True) * 100).clip(1, 99).round(0).astype(int)
    tm_scr_df["mino"] = tm_scr_df["mino_base"] + (tm_scr_df["rs_rating"] >= 70).astype(int)
    tmi_top20_rs = tm_scr_df.sort_values(["rs_raw"], ascending=False)["sym"].head(20).tolist()
    tmi_mino8_top20 = tm_scr_df[tm_scr_df["mino"] == 8].sort_values(["rs_raw"], ascending=False)["sym"].head(20).tolist()

    # Fetch live Yahoo quotes (mcap) for union of all shortlist symbols + FUND_SAMPLES
    all_short_syms = sorted(set(tm_top20) | set(ml_top20_uptrend_rs63) | set(sd_comp_pool) | set(sd_native_plan[:20]) | set(tmi_top20_rs) | set(tmi_mino8_top20) | set(FUND_SAMPLES))
    mcap_map = {}
    try:
        yq = TMY.quotes([s + ".NS" for s in all_short_syms])
        for k, v in yq.items():
            mcap_map[k.replace(".NS", "")] = round((v.get("marketCap") or 0) / 1e7, 1) if v.get("marketCap") else None
    except Exception as e:
        print("   WARN Yahoo batch quote partial failure:", e)

    short_rows = []
    method_lists = {
        "A_LearningLab_TrendMomentumPIT_Top20": tm_top20,
        "B_MarketLab_Uptrend_RS63_Top20": ml_top20_uptrend_rs63,
        "C1_SectorDesk_Comparable10Cr_RS_Top20": sd_comp_pool,
        "C2_SectorDesk_Native_PlanAndTop_Top20": sd_native_plan[:20],
        "D1_TunedInMarkets_N500_RSRating_Top20": tmi_top20_rs,
        "D2_TunedInMarkets_N500_Minervini8_Top20": tmi_mino8_top20,
    }
    for m_name, syms in method_lists.items():
        for rk, s in enumerate(syms, 1):
            mr = metrics_rows.get(s) or {}
            short_rows.append({
                "method": m_name,
                "rank": rk,
                "sym": s,
                "industry": mr.get("industry", ""),
                "mcap_cr": mcap_map.get(s),
                "adt50m_cr": round(mr["adt50m_cr"], 2) if pd.notna(mr.get("adt50m_cr")) else None,
                "close": round(mr["close"], 2) if mr.get("close") else None,
                "ret_1m": round(mr["ret_1m"], 2) if pd.notna(mr.get("ret_1m")) else None,
                "ret_3m": round(mr["ret_3m"], 2) if pd.notna(mr.get("ret_3m")) else None,
                "ret_6m": round(mr["ret_6m"], 2) if pd.notna(mr.get("ret_6m")) else None,
                "dist_hi252_pct": round(mr["dist_hi252_pct"], 2) if pd.notna(mr.get("dist_hi252_pct")) else None,
                "tm_eligible": s in tm_rank_map,
                "tm_rank": tm_rank_map.get(s),
                "in_n500": mr.get("in_n500"),
                "sectordesk_rs": sd_rs.get(s),
            })
    pd.DataFrame(short_rows).to_csv(OUT_DIR / "CURRENT_STOCK_SHORTLISTS.csv", index=False)

    # Overlap matrix
    ov_rows = []
    m_keys = list(method_lists.keys())
    for m1 in m_keys:
        s1 = set(method_lists[m1])
        for m2 in m_keys:
            s2 = set(method_lists[m2])
            ov_rows.append({
                "method_a": m1,
                "method_b": m2,
                "n_a": len(s1),
                "n_b": len(s2),
                "overlap_n": len(s1 & s2),
                "jaccard": round(len(s1 & s2) / max(len(s1 | s2), 1), 3),
                "shared_syms": ",".join(sorted(s1 & s2)),
            })
    pd.DataFrame(ov_rows).to_csv(OUT_DIR / "CANDIDATE_OVERLAP.csv", index=False)

    # ------------------------------------------------------------------
    # Sections 5 & 6: Fundamental validation (12 stocks) + 5 company notes
    # ------------------------------------------------------------------
    print("[3/5] Running Section 5 Fundamental Validation across 12 companies (Market Lab NSE + Tuned in Markets Yahoo)...")
    # Load isolated functions via importlib so `lt` & `lab` don't collide
    from lab import research as MLRS  # noqa: E402
    from lt import yf as TMYF  # noqa: E402
    from lt import stock as TMLTS  # noqa: E402

    fund_rows = []
    note_rows = []
    for sym in FUND_SAMPLES:
        t0 = time.time()
        # 1) Market Lab research.py (NSE getIntegratedFilingData + results-comparision + getSymbolData)
        ml_err = None
        ml_note = None
        raw_integ = []
        try:
            raw_integ = MLM.get_json(f"{MLRS.NSE}/NextApi/apiClient/GetQuoteApi?functionName=getIntegratedFilingData&symbol={urllib.parse.quote(sym)}", 20) or []
            ml_note = MLRS.build(sym)
        except Exception as e:
            ml_err = f"{type(e).__name__}: {e}"
        ml_sec = round(time.time() - t0, 2)

        cons_rows = [r for r in raw_integ if r.get("gfrConsolidated") == "Consolidated"]
        sa_rows = [r for r in raw_integ if r.get("gfrConsolidated") != "Consolidated"]
        latest_cons = cons_rows[0] if cons_rows else (sa_rows[0] if sa_rows else {})
        raw_ts = latest_cons.get("gfSystym")
        raw_xbrl = latest_cons.get("gfrXbrlFname")

        # 2) Tuned in Markets lt/yf.py statements (Yahoo fundamentals-timeseries) + lt/stock.py ratios
        t1 = time.time()
        tm_err = None
        tm_ann = []
        tm_qs = []
        tm_ratios = {}
        try:
            st = TMYF.statements(sym + ".NS")
            tm_ann = st.get("annual", [])
            tm_qs = st.get("quarterly", [])
            # Scale MONEY fields to crore as lt/screen.py:312-320 does
            ann_cr = []
            for r in tm_ann:
                r2 = dict(r)
                for k in TMYF.MONEY:
                    if r2.get(k) is not None:
                        r2[k] = r2[k] / 1e7
                if r2.get("capex") is not None:
                    r2["capex"] = abs(r2["capex"])
                if r2.get("shares") is not None:
                    r2["shares"] = r2["shares"] / 1e6
                ann_cr.append(r2)
            is_fin = (ml_note or {}).get("macro") == "Financial Services"
            tm_ratios = TMLTS.ratios(ann_cr, financial=is_fin)
            latest_yf_ann = ann_cr[-1] if ann_cr else {}
        except Exception as e:
            tm_err = f"{type(e).__name__}: {e}"
            latest_yf_ann = {}
        tm_sec = round(time.time() - t1, 2)

        ml_ttm = (ml_note or {}).get("ttm") or {}
        ml_bal = (ml_note or {}).get("balance") or {}
        fund_rows.append({
            "sym": sym,
            "mcap_cr": mcap_map.get(sym),
            "macro": (ml_note or {}).get("macro"),
            "nse_integ_quarters": len((ml_note or {}).get("results") or []),
            "nse_latest_q_end": ((ml_note or {}).get("results") or [{}])[-1].get("date") if (ml_note or {}).get("results") else None,
            "nse_raw_gfSystym": raw_ts,
            "nse_has_xbrl_url": bool(raw_xbrl),
            "nse_ttm_inc_cr": round(ml_ttm["income"], 1) if ml_ttm.get("income") is not None else None,
            "nse_ttm_pat_cr": round(ml_ttm["profit"], 1) if ml_ttm.get("profit") is not None else None,
            "nse_yoy_pairs": ml_ttm.get("pairs"),
            "nse_g_inc_pct": ml_ttm.get("g_inc"),
            "nse_g_pat_pct": ml_ttm.get("g_pat"),
            "nse_pe": (ml_note or {}).get("pe"),
            "nse_rescmp_as_of": ml_bal.get("as_of"),
            "nse_rescmp_de": ml_bal.get("de"),
            "nse_rescmp_icr": ml_bal.get("icr"),
            "ml_score": (ml_note or {}).get("total"),
            "ml_grade": (ml_note or {}).get("grade"),
            "yf_annual_count": len(tm_ann),
            "yf_latest_fy_end": latest_yf_ann.get("end"),
            "yf_quarterly_count": len(tm_qs),
            "yf_fy_rev_cr": round(latest_yf_ann["revenue"], 1) if latest_yf_ann.get("revenue") is not None else None,
            "yf_fy_pat_cr": round(latest_yf_ann["net"], 1) if latest_yf_ann.get("net") is not None else None,
            "yf_fy_ocf_cr": round(latest_yf_ann["ocf"], 1) if latest_yf_ann.get("ocf") is not None else None,
            "yf_fy_fcf_cr": round(latest_yf_ann["fcf"], 1) if latest_yf_ann.get("fcf") is not None else None,
            "yf_roe_pct": tm_ratios.get("roe"),
            "yf_de": tm_ratios.get("debt_equity"),
            "yf_rev_cagr3": tm_ratios.get("rev_cagr3"),
            "ml_sec": ml_sec,
            "tm_sec": tm_sec,
            "ml_err": ml_err,
            "tm_err": tm_err,
        })

        if sym in NOTE_EVAL_SYMS and ml_note is not None:
            # Also time Tuned-in-Markets lt/stock.build("IN", sym)
            t2 = time.time()
            try:
                tm_detail = TMLTS.build("IN", sym)
                tm_det_err = None
            except Exception as e:
                tm_detail = {}
                tm_det_err = f"{type(e).__name__}: {e}"
            tm_det_sec = round(time.time() - t2, 2)
            (OUT_DIR / f"note_ml_{sym}.json").write_text(json.dumps(ml_note, indent=2, default=str))
            note_rows.append({
                "sym": sym,
                "ml_build_sec": ml_sec,
                "tm_lt_build_sec": tm_det_sec,
                "ml_total_score": ml_note.get("total"),
                "ml_grade": ml_note.get("grade"),
                "ml_wiki_title": (ml_note.get("wiki") or {}).get("title"),
                "ml_summary_lines": len(ml_note.get("summary") or []),
                "ml_bal_as_of": ml_bal.get("as_of"),
                "ml_bal_de": ml_bal.get("de"),
                "ml_pairs": ml_ttm.get("pairs"),
                "tm_lt_financial_flag": tm_detail.get("financial"),
                "tm_lt_annual_n": len(tm_detail.get("annual") or []),
                "tm_lt_quarterly_n": len(tm_detail.get("quarterly") or []),
                "tm_lt_pe_now": (tm_detail.get("pe_stats") or {}).get("now"),
                "tm_lt_err": tm_det_err,
            })
        time.sleep(0.35)

    pd.DataFrame(fund_rows).to_csv(OUT_DIR / "FUNDAMENTAL_VALIDATION.csv", index=False)
    pd.DataFrame(note_rows).to_csv(OUT_DIR / "COMPANY_NOTE_EVALUATION.csv", index=False)

    # ------------------------------------------------------------------
    # Section 9: Prospective Discovery Snapshot 2026-12-04
    # ------------------------------------------------------------------
    print("[4/5] Freezing Prospective Discovery Snapshot for 2026-12-04...")
    snapshot = {
        "snapshot_date": AS_OF,
        "captured_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "repo_commits": {
            "market_lab": "ba3f771802010285f248ab634fc5044daf1974ac",
            "sectordesk": "676f62d2afde2251a6fbfca856d28d646507dae0",
            "tuned_in_markets": "7133b98806604e65b12050f6065253837a5c717f",
        },
        "benchmark": {
            "symbol": "^CRSLDX",
            "close": round(float(bench.loc[asof_dt]), 2),
            "sma200": round(float(bench.iloc[-200:].mean()), 2),
            "bull_regime": bool(bench.loc[asof_dt] >= bench.iloc[-200:].mean()),
        },
        "eligible_pool_counts": {
            "ll_trend_momentum_pit": len(tm_eligible),
            "ml_uptrend_rs63": len(ml_rs63_candidates),
            "ml_vcp_forming_or_signal": len(ml_vcp_forming),
            "sectordesk_rs_count": len(sd_rs),
            "tuned_in_markets_n500_trend_ok": len(tm_scr_df),
        },
        "tm_full_ranked_pool": [{"rank": i + 1, "sym": s, "mom_6m": metrics_rows[s]["mom_6m"], "close": metrics_rows[s]["close"], "adt50m_cr": round(metrics_rows[s]["adt50m_cr"], 2)} for i, s in enumerate(tm_eligible)],
        "shortlists": method_lists,
        "ml_vcp_forming": ml_vcp_forming,
    }
    (OUT_DIR / "PROSPECTIVE_DISCOVERY_SNAPSHOT_2026-12-04.json").write_text(json.dumps(snapshot, indent=2, default=str))
    print("[5/5] COMPLETE!")


if __name__ == "__main__":
    main()
