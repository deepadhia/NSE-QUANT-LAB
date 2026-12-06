"""Section 7 Historical Dated Market Breadth Context Check (2016-2026):
Compares dated Learning Lab EQ breadth (% > SMA50, % > SMA200, intraday 252d Hi/Lo, A/D)
against ^CRSLDX >= SMA200 and SectorDesk's 126-session published breadth series (2025-10-30 .. 2026-12-04).
Descriptive & contextual only — NO Track 4 optimization.
"""
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))
load_dotenv(REPO_ROOT / ".env")
from nse_quant_lab.db.mongo_client import MongoDatabase  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent
AS_OF = "2026-12-04"


def main():
    db = MongoDatabase.get_instance(os.getenv("MONGO_URI"), "stock_scanner")
    p_panel = REPO_ROOT / "external" / "nse_archive" / "clean_panel_execution_v2.parquet"
    df = pd.read_parquet(p_panel, columns=["symbol", "date", "series", "high", "low", "close", "turnover"])
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
    df = df[(df["series"] == "EQ") & (df["date"] >= pd.Timestamp("2015-01-01"))].copy()
    last_panel = df["date"].max()

    ft = pd.DataFrame(list(db.db["upstox_fulltier_daily"].find(
        {"date": {"$gt": last_panel.strftime("%Y-%m-%d"), "$lte": AS_OF}},
        {"_id": 0, "symbol": 1, "date": 1, "high": 1, "low": 1, "close": 1, "turnover": 1, "volume": 1, "series": 1}
    )))
    if not ft.empty:
        ft["date"] = pd.to_datetime(ft["date"])
        ft["series"] = ft["series"].fillna("EQ") if "series" in ft else "EQ"
        if "turnover" not in ft:
            ft["turnover"] = ft["close"] * ft["volume"]
        else:
            ft["turnover"] = ft["turnover"].fillna(ft["close"] * ft["volume"])
        ft = ft[ft["series"] == "EQ"]
        comb = pd.concat([df, ft[df.columns]], ignore_index=True)
    else:
        comb = df
    comb = comb.sort_values(["symbol", "date"]).drop_duplicates(["symbol", "date"], keep="last")

    pv_c = comb.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()
    pv_h = comb.pivot_table(index="date", columns="symbol", values="high", aggfunc="last").sort_index()
    pv_l = comb.pivot_table(index="date", columns="symbol", values="low", aggfunc="last").sort_index()
    pv_to = comb.pivot_table(index="date", columns="symbol", values="turnover", aggfunc="last").sort_index()

    s50 = pv_c.rolling(50).mean()
    s200 = pv_c.rolling(200).mean()
    # Intraday 252d rolling high/low PRIOR to today (t-1..t-252) to detect fresh intraday breakouts high[t] > max(high[t-252:t-1])
    hi252_prev = pv_h.rolling(252, min_periods=200).max().shift(1)
    lo252_prev = pv_l.rolling(252, min_periods=200).min().shift(1)
    adt_m = pv_to.rolling(50).median()

    # Strictly dated >= ₹10 Cr liquid EQ universe on each trading date (2016..2026)
    elig = (adt_m >= 1e8) & pv_c.notna() & s200.notna()
    n_elig = elig.sum(axis=1)
    p50_liq = ((pv_c > s50) & elig).sum(axis=1) / n_elig.replace(0, np.nan) * 100
    p200_liq = ((pv_c > s200) & elig).sum(axis=1) / n_elig.replace(0, np.nan) * 100
    nh52_liq = ((pv_h > hi252_prev) & elig).sum(axis=1)
    nl52_liq = ((pv_l < lo252_prev) & elig).sum(axis=1)

    # All-EQ intraday hi/lo for SectorDesk comparison
    elig_all50 = pv_c.notna() & s50.notna()
    p50_all = ((pv_c > s50) & elig_all50).sum(axis=1) / elig_all50.sum(axis=1).replace(0, np.nan) * 100
    nh52_all = ((pv_h > hi252_prev) & elig_all50).sum(axis=1)
    nl52_all = ((pv_l < lo252_prev) & elig_all50).sum(axis=1)

    bench = pd.DataFrame(list(db.db["benchmark_ohlcv"].find({"symbol": "^CRSLDX", "date": {"$lte": AS_OF}}, {"_id": 0, "date": 1, "close": 1})))
    bench["date"] = pd.to_datetime(bench["date"])
    bench = bench.sort_values("date").drop_duplicates("date", keep="last").set_index("date")["close"].astype(float)
    b_s200 = bench.rolling(200).mean()
    b_bull = (bench >= b_s200).reindex(p200_liq.index)

    sub = pd.DataFrame({
        "n_liq10": n_elig, "p50_liq10": p50_liq, "p200_liq10": p200_liq, "nh52_liq10": nh52_liq, "nl52_liq10": nl52_liq,
        "p50_all": p50_all, "nh52_all": nh52_all, "nl52_all": nl52_all, "crsldx_bull": b_bull
    }).loc["2016-01-01":AS_OF].dropna(subset=["p200_liq10", "crsldx_bull"])

    # Compare SectorDesk published 126d p50 series vs our p50_liq10 & p50_all
    html = (REPO_ROOT / "external" / "Market-Dashboard" / "docs" / "index.html").read_text(encoding="utf-8")
    sd_mkt = json.loads(re.search(r'<script[^>]*id="data"[^>]*>(.*?)</script>', html, re.S).group(1))["mkt"]
    sd_dates = pd.to_datetime(sd_mkt["dates"], format="%d/%m/%y")
    sd_df = pd.DataFrame({"sd_p50": sd_mkt["p50"], "sd_n52": sd_mkt["n52"]}, index=sd_dates).join(sub, how="inner")

    asof_dt = pd.Timestamp(AS_OF)
    out = {
        "window": "2016-01-01 .. 2026-12-04",
        "sessions_n": int(len(sub)),
        "as_of_2026_12_04": {
            "n_liq10": int(sub.loc[asof_dt, "n_liq10"]),
            "p50_liq10": round(float(sub.loc[asof_dt, "p50_liq10"]), 1),
            "p200_liq10": round(float(sub.loc[asof_dt, "p200_liq10"]), 1),
            "nh52_liq10_intraday": int(sub.loc[asof_dt, "nh52_liq10"]),
            "nl52_liq10_intraday": int(sub.loc[asof_dt, "nl52_liq10"]),
            "p50_all_eq": round(float(sub.loc[asof_dt, "p50_all"]), 1),
            "nh52_all_intraday": int(sub.loc[asof_dt, "nh52_all"]),
            "nl52_all_intraday": int(sub.loc[asof_dt, "nl52_all"]),
            "crsldx_bull": bool(sub.loc[asof_dt, "crsldx_bull"]),
        },
        "regime_breadth_divergence_2016_2026": {
            "bull_sessions_pct": round(float(sub["crsldx_bull"].mean() * 100), 1),
            "bull_mean_p200": round(float(sub.loc[sub["crsldx_bull"], "p200_liq10"].mean()), 1),
            "bear_mean_p200": round(float(sub.loc[~sub["crsldx_bull"], "p200_liq10"].mean()), 1),
            "pct_bull_with_p200_below_40": round(float((sub.loc[sub["crsldx_bull"], "p200_liq10"] < 40).mean() * 100), 1),
            "pct_bear_with_p200_above_50": round(float((sub.loc[~sub["crsldx_bull"], "p200_liq10"] > 50).mean() * 100), 1),
        },
        "sectordesk_126d_cross_check": {
            "aligned_sessions": int(len(sd_df)),
            "corr_sd_p50_vs_ll_p50_all": round(float(sd_df["sd_p50"].corr(sd_df["p50_all"])), 3),
            "corr_sd_p50_vs_ll_p50_liq10": round(float(sd_df["sd_p50"].corr(sd_df["p50_liq10"])), 3),
            "mean_abs_diff_sd_vs_all": round(float((sd_df["sd_p50"] - sd_df["p50_all"]).abs().mean()), 2),
        },
    }
    (OUT_DIR / "breadth_historical_context.json").write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
