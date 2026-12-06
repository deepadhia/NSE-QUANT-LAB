"""Isolated read-only evaluator for Sections 2, 3, and 7:
- Section 2: Current Sector Discovery on 2026-12-04 (Market Lab / Tuned-in-Markets vs SectorDesk vs Common Liquid EQ Universe)
- Section 3: Historical Official NSE Sector Index Signal Usefulness (non-optimized baselines vs Market Lab ranking metrics)
- Section 7: Market Breadth & ^CRSLDX SMA200 Comparison (historically dated Learning Lab EQ universe vs SectorDesk vs Tuned-in-Markets)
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
sys.path.insert(0, str(REPO_ROOT / "external" / "market-lab"))

load_dotenv(REPO_ROOT / ".env")
from nse_quant_lab.db.mongo_client import MongoDatabase  # noqa: E402
from sm import market as MLM  # noqa: E402
from sx import universe as MLU  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
AS_OF = "2026-12-04"


def parse_sectordesk_all():
    """Extract all pre-rendered sector index rows from SectorDesk docs/index.html #all + #top + swing.html."""
    html = (REPO_ROOT / "external" / "Market-Dashboard" / "docs" / "index.html").read_text(encoding="utf-8")
    m_all = re.search(r'<section[^>]*id="all"[^>]*>(.*?)</section>', html, re.S)
    rows_all = []
    if m_all:
        trs = re.findall(r"<tr[^>]*>(.*?)</tr>", m_all.group(1), re.S)
        for tr in trs:
            tds = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", td)).strip() for td in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
            if len(tds) >= 8 and tds[0].isdigit():
                rows_all.append({
                    "repo": "SectorDesk_AllIndices",
                    "rank": int(tds[0]),
                    "sector_or_group": tds[1],
                    "score": float(tds[2]) if tds[2].replace(".", "", 1).isdigit() else None,
                    "near_52w": tds[3],
                    "ret_1d": tds[4],
                    "ret_1w": tds[5],
                    "ret_1m": tds[6],
                    "ret_1y": tds[7],
                    "under_high": tds[8] if len(tds) > 8 else "",
                    "up_down": tds[9] if len(tds) > 9 else "",
                })
    sw = (REPO_ROOT / "external" / "Market-Dashboard" / "docs" / "swing.html").read_text(encoding="utf-8")
    payload = json.loads(re.search(r"<script[^>]*id=[\"']payload[\"'][^>]*>(.*?)</script>", sw, re.S).group(1))
    data_idx = json.loads(re.search(r'<script[^>]*id="data"[^>]*>(.*?)</script>', html, re.S).group(1))
    return rows_all, payload, data_idx


def fetch_yahoo_series(ticker, rng="5y"):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?interval=1d&range={rng}"
    d = MLM.get_json(url, 25)["chart"]["result"][0]
    q = d["indicators"]["quote"][0]
    idx = pd.to_datetime(d["timestamp"], unit="s", utc=True).tz_convert(MLM.IST).normalize().tz_localize(None)
    s = pd.Series(q["close"], index=idx, dtype=float).dropna()
    return s[~s.index.duplicated(keep="last")].sort_index()


def load_ll_panel_through_asof(db):
    """Load Learning Lab clean_panel.parquet + MongoDB upstox_fulltier_daily through 2026-12-04 (read-only)."""
    p_panel = REPO_ROOT / "external" / "nse_archive" / "clean_panel.parquet"
    df_hist = pd.read_parquet(p_panel, columns=["symbol", "date", "series", "open", "high", "low", "close", "volume", "turnover"])
    df_hist["date"] = pd.to_datetime(df_hist["date"]).dt.tz_localize(None)
    # Only keep recent ~420 calendar days from clean_panel + fulltier after 2026-10-30 for current 2026-12-04 analysis
    recent = df_hist[df_hist["date"] >= pd.Timestamp("2025-07-01")].copy()
    last_panel_dt = recent["date"].max()

    ft_rows = list(db.db["upstox_fulltier_daily"].find(
        {"date": {"$gt": last_panel_dt.strftime("%Y-%m-%d"), "$lte": AS_OF}},
        {"_id": 0, "symbol": 1, "date": 1, "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1, "turnover": 1, "series": 1}
    ))
    ft_df = pd.DataFrame(ft_rows)
    if not ft_df.empty:
        ft_df["date"] = pd.to_datetime(ft_df["date"])
        if "series" not in ft_df:
            ft_df["series"] = "EQ"
        ft_df["series"] = ft_df["series"].fillna("EQ")
        if "turnover" not in ft_df or ft_df["turnover"].isna().all():
            ft_df["turnover"] = ft_df["close"] * ft_df["volume"]
        else:
            ft_df["turnover"] = ft_df["turnover"].fillna(ft_df["close"] * ft_df["volume"])
        comb = pd.concat([recent, ft_df[recent.columns]], ignore_index=True)
    else:
        comb = recent
    comb = comb.sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"], keep="last").reset_index(drop=True)

    # Benchmark ^CRSLDX
    bench_rows = list(db.db["benchmark_ohlcv"].find({"symbol": "^CRSLDX", "date": {"$lte": AS_OF}}, {"_id": 0, "date": 1, "close": 1}))
    bench = pd.DataFrame(bench_rows)
    bench["date"] = pd.to_datetime(bench["date"])
    bench = bench.sort_values("date").drop_duplicates("date", keep="last").set_index("date")["close"].astype(float)

    # Symbols industry map from MongoDB + history counts from full clean_panel
    hist_counts = df_hist.groupby("symbol").size().to_dict()
    ft_extra_counts = ft_df.groupby("symbol").size().to_dict() if not ft_df.empty else {}
    sym_docs = {d["ticker"]: d for d in db.db["symbols"].find({"is_index": {"$ne": True}}, {"_id": 0, "ticker": 1, "industry": 1, "name": 1}) if d.get("ticker")}
    return comb, bench, hist_counts, ft_extra_counts, sym_docs


def main():
    db = MongoDatabase.get_instance(os.getenv("MONGO_URI"), "stock_scanner")
    print("[1/4] Parsing SectorDesk published 2026-12-04 datasets...")
    sd_all, sd_payload, sd_idx_data = parse_sectordesk_all()

    print("[2/4] Loading Learning Lab clean_panel + upstox_fulltier_daily through 2026-12-04...")
    comb, bench, hist_counts, ft_extra_counts, sym_docs = load_ll_panel_through_asof(db)
    asof_dt = pd.Timestamp(AS_OF)

    # Nifty 500 CSV list
    n500 = MLU.nifty500()
    print(f"   Nifty 500 CSV: {len(n500)} symbols; LL panel+ft symbols={comb['symbol'].nunique()}, max_date={comb['date'].max().date()}")

    # Compute per-stock stats as of 2026-12-04 from LL panel+fulltier
    per_stock = {}
    for sym, g in comb.groupby("symbol", sort=False):
        g = g.sort_values("date")
        if g["date"].iloc[-1] != asof_dt or len(g) < 30:
            continue
        c = g["close"].values.astype(float)
        h = g["high"].values.astype(float)
        v = g["volume"].values.astype(float)
        to = g["turnover"].values.astype(float)
        adt50m = float(np.median(to[-50:])) if len(to) >= 50 else np.nan
        r = lambda k: float((c[-1] / c[-1 - k] - 1) * 100) if len(c) > k and c[-1 - k] > 0 else np.nan
        sma50 = float(np.mean(c[-50:])) if len(c) >= 50 else np.nan
        sma200 = float(np.mean(c[-200:])) if len(c) >= 200 else np.nan
        hi252 = float(np.max(h[-252:])) if len(h) >= 252 else float(np.max(h))
        lo252 = float(np.min(g["low"].values[-252:])) if len(g) >= 252 else float(np.min(g["low"].values))
        total_hist = hist_counts.get(sym, 0) + ft_extra_counts.get(sym, 0)
        per_stock[sym] = {
            "sym": sym,
            "series": str(g["series"].iloc[-1]),
            "close": float(c[-1]),
            "ret_1d": r(1),
            "ret_1w": r(5),
            "ret_1m": r(21),
            "ret_3m": r(63),
            "ret_6m": r(126),
            "above_50": bool(np.isfinite(sma50) and c[-1] > sma50),
            "above_200": bool(np.isfinite(sma200) and c[-1] > sma200),
            "near_52w": bool(c[-1] >= 0.95 * hi252),
            "at_52w_hi": bool(c[-1] >= hi252 - 1e-9),
            "at_52w_lo": bool(c[-1] <= lo252 + 1e-9),
            "adt50m_cr": adt50m / 1e7 if np.isfinite(adt50m) else np.nan,
            "hist_n": total_hist,
            "n500_ind": (n500.get(sym) or {}).get("industry"),
            "ll_ind": (sym_docs.get(sym) or {}).get("industry"),
        }
    st_df = pd.DataFrame(per_stock.values())
    bench_1w = float((bench.loc[asof_dt] / bench.iloc[bench.index.get_loc(asof_dt) - 5] - 1) * 100)
    bench_1m = float((bench.loc[asof_dt] / bench.iloc[bench.index.get_loc(asof_dt) - 21] - 1) * 100)
    bench_3m = float((bench.loc[asof_dt] / bench.iloc[bench.index.get_loc(asof_dt) - 63] - 1) * 100)
    bench_6m = float((bench.loc[asof_dt] / bench.iloc[bench.index.get_loc(asof_dt) - 126] - 1) * 100)
    bench_sma200 = float(bench.iloc[-200:].mean())
    print(f"   ^CRSLDX (2026-12-04): close={bench.loc[asof_dt]:.2f}, SMA200={bench_sma200:.2f}, 1w={bench_1w:+.2f}%, 1m={bench_1m:+.2f}%, 3m={bench_3m:+.2f}%, 6m={bench_6m:+.2f}%")

    # Fetch Yahoo 5y official NSE sector index daily closes
    print("[3/4] Fetching official NSE sector index daily series from Yahoo (5y)...")
    idx_tickers = {**MLU.YAHOO, "NIFTY OIL & GAS": "NIFTY_OIL_AND_GAS.NS"}
    idx_series = {}
    for name, y in idx_tickers.items():
        try:
            s = fetch_yahoo_series(y, rng="5y")
            s = s[s.index <= asof_dt]
            idx_series[name] = s
        except Exception as e:
            print(f"   WARN Yahoo failed for {name} ({y}): {e}")
        time.sleep(0.25)

    n50 = idx_series.get("NIFTY 50")
    n50_3m = float((n50.iloc[-1] / n50.iloc[-64] - 1) * 100) if n50 is not None and len(n50) > 63 else np.nan
    n50_1m = float((n50.iloc[-1] / n50.iloc[-22] - 1) * 100) if n50 is not None and len(n50) > 21 else np.nan
    n50_1w = float((n50.iloc[-1] / n50.iloc[-6] - 1) * 100) if n50 is not None and len(n50) > 5 else np.nan
    n50_6m = float((n50.iloc[-1] / n50.iloc[-127] - 1) * 100) if n50 is not None and len(n50) > 126 else np.nan

    # Evaluate Market Lab 20 SECTORS on 2026-12-04 (index where YAHOO has it, else Nifty500 equity median per sx/universe.py)
    sector_rows = []
    # Map Nifty 500 Industry + Railways for native Market Lab comparison
    for sec in MLU.SECTORS:
        sname = sec["name"]
        ixname = sec["index"]
        # Match Nifty 500 stocks via industry/symbols (proxy where quote() isn't bulk-fetched for 500)
        if "symbols" in sec:
            mem = [s for s in sec["symbols"] if s in per_stock]
        else:
            targets = set(sec.get("sector", []) + sec.get("industry", []) + sec.get("basic", []))
            mem = st_df[(st_df["n500_ind"].isin(targets)) | (st_df["ll_ind"].isin(targets))]["sym"].tolist()
            # Filter Nifty 500 only for native Market Lab universe
            mem_n500 = [s for s in mem if s in n500]
            mem = mem_n500 if mem_n500 else mem

        sub = st_df[st_df["sym"].isin(mem)]
        s_idx = idx_series.get(ixname)
        src_type = "YAHOO_INDEX" if (s_idx is not None and len(s_idx) > 130) else "EW_MEDIAN_FALLBACK"
        if src_type == "YAHOO_INDEX":
            w1 = float((s_idx.iloc[-1] / s_idx.iloc[-6] - 1) * 100)
            m1 = float((s_idx.iloc[-1] / s_idx.iloc[-22] - 1) * 100)
            m3 = float((s_idx.iloc[-1] / s_idx.iloc[-64] - 1) * 100)
            m6 = float((s_idx.iloc[-1] / s_idx.iloc[-127] - 1) * 100)
            # 1w ago 1M return & 1m ago 1M return for rank delta
            m1_1w_ago = float((s_idx.iloc[-6] / s_idx.iloc[-27] - 1) * 100)
            m1_1m_ago = float((s_idx.iloc[-22] / s_idx.iloc[-43] - 1) * 100)
        else:
            w1 = float(sub["ret_1w"].median()) if len(sub) else np.nan
            m1 = float(sub["ret_1m"].median()) if len(sub) else np.nan
            m3 = float(sub["ret_3m"].median()) if len(sub) else np.nan
            m6 = float(sub["ret_6m"].median()) if len(sub) else np.nan
            m1_1w_ago = np.nan
            m1_1m_ago = np.nan

        top3 = sub.sort_values("ret_3m", ascending=False)["sym"].head(3).tolist() if len(sub) else []
        top2_share = np.nan
        if len(sub) >= 3 and sub["ret_3m"].notna().sum() >= 3:
            pos = sub["ret_3m"].clip(lower=0).sum()
            if pos > 0:
                top2_share = round(float(sub["ret_3m"].clip(lower=0).nlargest(2).sum() / pos * 100), 1)

        sector_rows.append({
            "repo": "MarketLab_20Sectors",
            "sector_or_group": sname,
            "source_type": src_type,
            "n_members": len(sub),
            "ret_1w": round(w1, 2) if np.isfinite(w1) else None,
            "ret_1m": round(m1, 2) if np.isfinite(m1) else None,
            "ret_3m": round(m3, 2) if np.isfinite(m3) else None,
            "ret_6m": round(m6, 2) if np.isfinite(m6) else None,
            "rs_3m_vs_n500": round(m3 - bench_3m, 2) if np.isfinite(m3) else None,
            "rs_1m_vs_n500": round(m1 - bench_1m, 2) if np.isfinite(m1) else None,
            "rs_accel_1m_minus_3m_ann": round(m1 - m3 / 3.0, 2) if np.isfinite(m1) and np.isfinite(m3) else None,
            "pct_above_sma50": round(float(sub["above_50"].mean() * 100), 1) if len(sub) else None,
            "pct_above_sma200": round(float(sub["above_200"].mean() * 100), 1) if len(sub) else None,
            "pct_near_52w_hi": round(float(sub["near_52w"].mean() * 100), 1) if len(sub) else None,
            "disp_iqr_3m": round(float(sub["ret_3m"].quantile(0.75) - sub["ret_3m"].quantile(0.25)), 1) if sub["ret_3m"].notna().sum() >= 4 else None,
            "top2_pos_contrib_pct": top2_share,
            "leaders": ",".join(top3),
            "m1_1w_ago": round(m1_1w_ago, 2) if np.isfinite(m1_1w_ago) else None,
        })

    ml_sec_df = pd.DataFrame(sector_rows).sort_values("ret_1m", ascending=False).reset_index(drop=True)
    ml_sec_df["rank_1m"] = np.arange(1, len(ml_sec_df) + 1)
    # Compute common-universe 1,110 liquid EQ basic-industry / Nifty500-industry rankings (>= ₹10 Cr, >= 5 stocks)
    liq = st_df[(st_df["series"] == "EQ") & (st_df["adt50m_cr"] >= 10.0) & (st_df["hist_n"] >= 226)].copy()
    print(f"   Common eligible liquid EQ pool (>=10Cr, >=226d) on 2026-12-04: {len(liq)} stocks")

    common_ind_rows = []
    for ind, grp in liq.groupby("ll_ind"):
        if not ind or len(grp) < 5:
            continue
        pos = grp["ret_3m"].clip(lower=0).sum()
        t2s = round(float(grp["ret_3m"].clip(lower=0).nlargest(2).sum() / pos * 100), 1) if pos > 0 else np.nan
        common_ind_rows.append({
            "repo": "CommonLiquid_1110_LL_Industry",
            "sector_or_group": ind,
            "source_type": "COMMON_EQ_MEDIAN",
            "n_members": len(grp),
            "ret_1w": round(float(grp["ret_1w"].median()), 2),
            "ret_1m": round(float(grp["ret_1m"].median()), 2),
            "ret_3m": round(float(grp["ret_3m"].median()), 2),
            "ret_6m": round(float(grp["ret_6m"].median()), 2),
            "rs_3m_vs_n500": round(float(grp["ret_3m"].median() - bench_3m), 2),
            "rs_1m_vs_n500": round(float(grp["ret_1m"].median() - bench_1m), 2),
            "rs_accel_1m_minus_3m_ann": round(float(grp["ret_1m"].median() - grp["ret_3m"].median() / 3.0), 2),
            "pct_above_sma50": round(float(grp["above_50"].mean() * 100), 1),
            "pct_above_sma200": round(float(grp["above_200"].mean() * 100), 1),
            "pct_near_52w_hi": round(float(grp["near_52w"].mean() * 100), 1),
            "disp_iqr_3m": round(float(grp["ret_3m"].quantile(0.75) - grp["ret_3m"].quantile(0.25)), 1),
            "top2_pos_contrib_pct": t2s,
            "leaders": ",".join(grp.sort_values("ret_3m", ascending=False)["sym"].head(3).tolist()),
        })
    ci_df = pd.DataFrame(common_ind_rows).sort_values("ret_3m", ascending=False).reset_index(drop=True)
    ci_df["rank_3m"] = np.arange(1, len(ci_df) + 1)

    # Combine CURRENT_SECTOR_RANKINGS.csv (MarketLab + SectorDesk #all + SectorDesk #top + CommonLiquid top/emerging)
    sd_top_df = pd.DataFrame([{
        "repo": "SectorDesk_TopGroups",
        "sector_or_group": x["sector"],
        "source_type": "PUBLISHED_BHAVCOPY_GROUP",
        "n_members": len(x.get("stocks", [])),
        "rank": x["rank"],
        "verdict": x.get("verdict"),
        "leaders": ",".join(s["sym"] for s in x.get("stocks", [])[:5]),
        "support": x.get("support"),
        "reason": x.get("reason"),
    } for x in sd_payload.get("top", [])])
    sd_all_df = pd.DataFrame(sd_all)
    combined_sec = pd.concat([ml_sec_df, sd_all_df, sd_top_df, ci_df.head(25)], ignore_index=True)
    combined_sec.to_csv(OUT_DIR / "CURRENT_SECTOR_RANKINGS.csv", index=False)

    # Section 3: Historical official NSE Sector Index Signal Evidence (non-overlapping & overlapping forward checks vs baselines)
    print("[4/4] Running historical official NSE sector index signal tests (Section 3) + historical breadth (Section 7)...")
    # Align YAHOO official indices with ^CRSLDX (Learning Lab benchmark)
    sec_px = pd.DataFrame({k: v for k, v in idx_series.items() if k != "NIFTY 50"}).sort_index()
    # Reindex to Trading days where bench is available
    common_dates = sec_px.index.intersection(bench.index)
    sec_px = sec_px.reindex(common_dates).ffill()
    b_aligned = bench.reindex(common_dates)

    # Compute rolling cross-sectional rank & forward 20/60/126d returns sampled every 21 sessions (monthly non-overlapping 20d)
    r1m = sec_px.pct_change(21)
    r3m = sec_px.pct_change(63)
    r6m = sec_px.pct_change(126)
    b_r1m = b_aligned.pct_change(21)
    b_r3m = b_aligned.pct_change(63)
    b_r6m = b_aligned.pct_change(126)
    rs1m = r1m.sub(b_r1m, axis=0)
    rs3m = r3m.sub(b_r3m, axis=0)
    rs_chg = rs1m - rs3m / 3.0  # Market Lab / RS-acceleration emerging climber metric

    fwd20 = sec_px.shift(-20) / sec_px - 1.0
    fwd60 = sec_px.shift(-60) / sec_px - 1.0
    fwd126 = sec_px.shift(-126) / sec_px - 1.0
    bf20 = b_aligned.shift(-20) / b_aligned - 1.0
    bf60 = b_aligned.shift(-60) / b_aligned - 1.0
    bf126 = b_aligned.shift(-126) / b_aligned - 1.0
    b_sma200_series = b_aligned.rolling(200).mean()

    rebal_idx = list(range(200, len(common_dates) - 21, 21))
    signals = {
        "ML_Trail_1M_Return": r1m,
        "Baseline_Trail_3M_Return": r3m,
        "Baseline_Trail_6M_Return": r6m,
        "Baseline_RS_3M_vs_N500": rs3m,
        "Emerging_RS_Change_1M_vs_3M": rs_chg,
    }
    hist_rows = []
    for sig_name, sig_df in signals.items():
        for h_name, fwd_df, b_fwd in (("20d", fwd20, bf20), ("60d", fwd60, bf60), ("126d", fwd126, bf126)):
            top3_rets, bot3_rets, ew_rets, bench_rets, ics, bull_sp, bear_sp = [], [], [], [], [], [], []
            prev_top3 = None
            pers_list = []
            for idx_pos in rebal_idx:
                dt = common_dates[idx_pos]
                sc = sig_df.loc[dt].dropna()
                fw = fwd_df.loc[dt].reindex(sc.index).dropna()
                sc = sc.reindex(fw.index)
                bf = float(b_fwd.loc[dt]) if np.isfinite(b_fwd.loc[dt]) else np.nan
                if len(sc) < 8 or not np.isfinite(bf):
                    continue
                order = sc.sort_values(ascending=False).index.tolist()
                t3 = order[:3]
                b3 = order[-3:]
                if prev_top3 is not None and h_name == "20d":
                    pers_list.append(len(set(t3) & set(prev_top3)) / 3.0)
                prev_top3 = t3
                r_t3 = float(fw.loc[t3].mean())
                r_b3 = float(fw.loc[b3].mean())
                r_ew = float(fw.mean())
                top3_rets.append(r_t3)
                bot3_rets.append(r_b3)
                ew_rets.append(r_ew)
                bench_rets.append(bf)
                ics.append(float(sc.corr(fw, method="spearman")))
                if b_aligned.loc[dt] >= b_sma200_series.loc[dt]:
                    bull_sp.append(r_t3 - r_b3)
                else:
                    bear_sp.append(r_t3 - r_b3)
            t3_arr = np.array(top3_rets) * 100
            b3_arr = np.array(bot3_rets) * 100
            ew_arr = np.array(ew_rets) * 100
            bn_arr = np.array(bench_rets) * 100
            sp_arr = t3_arr - b3_arr
            # Compound non-overlapping 20d path for MDD check
            dd_top3 = np.nan
            if h_name == "20d" and len(top3_rets):
                eq = pd.Series(np.cumprod(1 + np.array(top3_rets)))
                dd_top3 = round(float((eq / eq.cummax() - 1).min() * 100), 2)
            hist_rows.append({
                "signal": sig_name,
                "horizon": h_name,
                "n_rebal_dates": len(top3_rets),
                "top3_mean_pct": round(float(t3_arr.mean()), 2),
                "bot3_mean_pct": round(float(b3_arr.mean()), 2),
                "ew_all_sectors_pct": round(float(ew_arr.mean()), 2),
                "n500_bench_pct": round(float(bn_arr.mean()), 2),
                "top3_minus_bot3_pp": round(float(sp_arr.mean()), 2),
                "top3_minus_n500_pp": round(float((t3_arr - bn_arr).mean()), 2),
                "mean_spearman_ic": round(float(np.nanmean(ics)), 3),
                "bull_spread_pp": round(float(np.mean(bull_sp) * 100), 2) if bull_sp else None,
                "bear_spread_pp": round(float(np.mean(bear_sp) * 100), 2) if bear_sp else None,
                "top3_20d_chain_mdd_pct": dd_top3 if np.isfinite(dd_top3) else None,
                "top3_1m_retention_rate": round(float(np.mean(pers_list) * 100), 1) if pers_list else None,
            })

    # Add explicit DATA-BLOCKED row for custom sub-sectors without PIT membership
    hist_rows.append({
        "signal": "CUSTOM_SUBSECTOR_UNBIASED_PIT (MarketLab/SectorDesk/TunedInMarkets)",
        "horizon": "ALL",
        "n_rebal_dates": 0,
        "top3_mean_pct": None, "bot3_mean_pct": None, "ew_all_sectors_pct": None, "n500_bench_pct": None,
        "top3_minus_bot3_pp": None, "top3_minus_n500_pp": None, "mean_spearman_ic": None,
        "bull_spread_pp": None, "bear_spread_pp": None, "top3_20d_chain_mdd_pct": None, "top3_1m_retention_rate": None,
        "status_note": "DATA-BLOCKED: zero historical NSE 4-level/custom sector constituent history exists in any of the 3 repos",
    })
    hist_df = pd.DataFrame(hist_rows)
    hist_df.to_csv(OUT_DIR / "HISTORICAL_SIGNAL_EVIDENCE.csv", index=False)

    # Section 7: Dated Learning Lab EQ Breadth vs ^CRSLDX SMA200 (2025-10-30 .. 2026-12-04 + 2026-12-04 cross-check vs SectorDesk)
    eq_only = comb[comb["series"] == "EQ"].copy()
    pv_c = eq_only.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()
    pv_h = eq_only.pivot_table(index="date", columns="symbol", values="high", aggfunc="last").sort_index()
    pv_l = eq_only.pivot_table(index="date", columns="symbol", values="low", aggfunc="last").sort_index()
    pv_to = eq_only.pivot_table(index="date", columns="symbol", values="turnover", aggfunc="last").sort_index()
    # Restrict breadth cross-section dynamically on each date to symbols with >=200 sessions history & >=₹10Cr median 50d TO
    s50 = pv_c.rolling(50).mean()
    s200 = pv_c.rolling(200).mean()
    hi252 = pv_h.rolling(252, min_periods=200).max()
    lo252 = pv_l.rolling(252, min_periods=200).min()
    adt_m = pv_to.rolling(50).median()
    elig_mask = (adt_m >= 1e8) & s200.notna() & pv_c.notna()
    # Latest 2026-12-04 dated breadth (liquid >=10Cr EQ & Nifty500-matched EQ)
    n500_cols = [c for c in pv_c.columns if c in n500]
    def breadth_on(dt, cols_subset=None):
        cols = cols_subset if cols_subset is not None else pv_c.columns
        valid_200 = pv_c.loc[dt, cols].notna() & s200.loc[dt, cols].notna()
        valid_50 = pv_c.loc[dt, cols].notna() & s50.loc[dt, cols].notna()
        p_dt = pv_c.loc[dt, cols]
        p_prev = pv_c.iloc[pv_c.index.get_loc(dt) - 1][cols]
        return {
            "n_50": int(valid_50.sum()),
            "pct_above_50": round(float((p_dt[valid_50] > s50.loc[dt, cols][valid_50]).mean() * 100), 1),
            "n_200": int(valid_200.sum()),
            "pct_above_200": round(float((p_dt[valid_200] > s200.loc[dt, cols][valid_200]).mean() * 100), 1),
            "adv": int((p_dt[valid_50] > p_prev[valid_50]).sum()),
            "dec": int((p_dt[valid_50] < p_prev[valid_50]).sum()),
            "hi_52w": int((p_dt[valid_200] >= hi252.loc[dt, cols][valid_200] - 1e-9).sum()),
            "lo_52w": int((p_dt[valid_200] <= lo252.loc[dt, cols][valid_200] + 1e-9).sum()),
        }

    ll_all_br = breadth_on(asof_dt)
    ll_liq_cols = [c for c in pv_c.columns if elig_mask.loc[asof_dt, c]]
    ll_liq_br = breadth_on(asof_dt, ll_liq_cols)
    ll_n500_br = breadth_on(asof_dt, n500_cols)

    # Summary JSON for quick inspection
    summary = {
        "as_of": AS_OF,
        "crsldx": {"close": round(float(bench.loc[asof_dt]), 2), "sma200": round(bench_sma200, 2), "bull_regime": bool(bench.loc[asof_dt] >= bench_sma200),
                   "ret_1w": round(bench_1w, 2), "ret_1m": round(bench_1m, 2), "ret_3m": round(bench_3m, 2), "ret_6m": round(bench_6m, 2)},
        "breadth_2026_12_04": {
            "sectordesk_published": sd_idx_data["mkt"]["today"],
            "sectordesk_swing_vitals": sd_payload["sa"]["vitals"],
            "ll_nifty500_eq": ll_n500_br,
            "ll_liquid_10cr_eq": ll_liq_br,
            "ll_all_panel_eq": ll_all_br,
        },
        "sectordesk_top7_count": len(sd_payload.get("top", [])),
        "sectordesk_groups_counts": {k: len(v) for k, v in sd_payload.get("groups", {}).items()},
        "marketlab_top5_1m": ml_sec_df.head(5)[["sector_or_group", "source_type", "ret_1m", "ret_3m", "pct_above_sma50"]].to_dict("records"),
        "common_10cr_top5_3m": ci_df.head(5)[["sector_or_group", "n_members", "ret_1m", "ret_3m", "pct_above_sma50", "top2_pos_contrib_pct", "leaders"]].to_dict("records"),
        "hist_signal_rows": len(hist_df),
    }
    (OUT_DIR / "sector_breadth_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print("DONE! Saved CURRENT_SECTOR_RANKINGS.csv, HISTORICAL_SIGNAL_EVIDENCE.csv, sector_breadth_summary.json")
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
