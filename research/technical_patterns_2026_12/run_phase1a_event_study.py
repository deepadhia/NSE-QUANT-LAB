"""
Phase 1A — Unconstrained Causal Technical Pattern Event Study (clean-room, MIT).
Evaluates signals, matched baselines, liquidity thresholds (1/3/5/10 Cr), chronological splits,
VCP component ablations, and 2x/3x/5x multibagger precision & recall on clean_panel_execution_v2.parquet.
"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Tuple

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "results" / "research" / "technical_patterns_2026_12"
PARQUET_PATH = ROOT / "external" / "nse_archive" / "clean_panel_execution_v2.parquet"
MCAP_PATH = ROOT / "research" / "multibagger_study_2026-11-21" / "cache" / "cache_2021plus" / "mcap_monthly.parquet"

sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from nse_quant_lab.indicators import compute_indicators as prod_mom_indicators
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from pattern_detectors import (
    detect_breakout_52wh,
    detect_ihns_breakouts,
    detect_triangle_breakouts,
    detect_vcp_breakouts,
)
from universe_and_outcomes import deduplicate_signals

TIERS = {"1Cr": 1.0e7, "3Cr": 3.0e7, "5Cr": 5.0e7, "10Cr": 1.0e8}
PERIODS = {
    "2007_2016_Discovery": ("2007-01-01", "2016-12-31"),
    "2017_2021_Validation": ("2017-01-01", "2021-12-31"),
    "2022_2026_Evaluation": ("2022-01-01", "2026-10-30"),
}
HORIZONS = (21, 63, 126, 252, 504, 756)
SLIP = 1.002  # 20 bps entry slippage proxy for event study open fill


def wilson_ci(k: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n <= 0:
        return (np.nan, np.nan)
    p = k / n
    denom = 1.0 + z * z / n
    ctr = (p + z * z / (2.0 * n)) / denom
    half = (z * np.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (max(0.0, ctr - half), min(1.0, ctr + half))


def _worker_symbol(args: Tuple[str, pd.DataFrame, pd.Timestamp]):
    sym, df, panel_end = args
    df = df.sort_values("date").reset_index(drop=True)
    if len(df) < 230:
        return None

    dates = pd.to_datetime(df["date"]).to_numpy()
    dates_d = dates.astype("datetime64[D]").astype(np.int64)
    n = len(df)
    sym_last = pd.Timestamp(dates[-1])
    ended_early = (panel_end - sym_last).days > 25

    opens = df["open"].to_numpy(np.float64)
    highs = df["high"].to_numpy(np.float64)
    lows = df["low"].to_numpy(np.float64)
    closes = df["close"].to_numpy(np.float64)
    vols = df["volume"].to_numpy(np.float64)
    raw_close = df["raw_close"].to_numpy(np.float64)
    turn = df["turnover"].to_numpy(np.float64)
    series_arr = df["series"].astype(str).to_numpy()

    adt50m = pd.Series(turn).rolling(50, min_periods=50).median().to_numpy()
    hist_n = np.arange(1, n + 1, dtype=np.int32)

    # Reuse exact production indicator logic
    mom_df = prod_mom_indicators(
        df[["date", "open", "high", "low", "close", "volume"]].copy(),
        SimpleNamespace(min_history_sessions=0),
    )
    min_strat = MinerviniStrategy()
    min_df = min_strat.compute_indicators(df)

    ema100 = mom_df["ema100"].to_numpy(np.float64)
    st_dir = mom_df["supertrend_dir"].to_numpy(np.int32)
    mom_6m = mom_df["mom_6m"].to_numpy(np.float64)
    prior_6m_ret = pd.Series(closes).pct_change(126).to_numpy(np.float64)
    ret_1y = min_df["ret_1y"].to_numpy(np.float64)
    sma50 = min_df["sma50"].to_numpy(np.float64)
    sma150 = min_df["sma150"].to_numpy(np.float64)
    sma200 = min_df["sma200"].to_numpy(np.float64)
    sma200_21 = min_df["sma200_21d_ago"].to_numpy(np.float64)
    w52low = min_df["w52low"].to_numpy(np.float64)
    w52high = min_df["w52high"].to_numpy(np.float64)

    base_elig = (series_arr == "EQ") & (raw_close >= 10.0) & (adt50m >= 1.0e7) & (hist_n >= 226)
    min_tech_ok = (
        (hist_n >= 252)
        & (closes > sma50)
        & (closes > sma150)
        & (closes > sma200)
        & (sma50 > sma150)
        & (sma150 > sma200)
        & (sma200 > sma200_21)
        & (closes >= 1.25 * w52low)
        & (closes >= 0.75 * w52high)
    )
    mom_tech_ok = (closes >= 1.03 * ema100) & (st_dir == 1) & np.isfinite(mom_6m)

    # Pattern detectors (once per symbol)
    d52 = detect_breakout_52wh(df)
    dvcp = detect_vcp_breakouts(df)
    dtrng = detect_triangle_breakouts(df)
    dihns = detect_ihns_breakouts(df)

    # Precompute forward outcomes for every eligible bar (or signal bar) fast via prefix/rolling extrema
    sm_close = pd.Series(closes).rolling(5, center=True, min_periods=1).median().to_numpy()
    # Entry index j = i + 1; fill = opens[j] * SLIP
    # Build vectorized arrays for horizons cleanly
    fill_arr = np.full(n, np.nan, dtype=np.float64)
    fill_arr[:-1] = opens[1:] * SLIP

    out_cols: Dict[str, np.ndarray] = {}
    for H in HORIZONS:
        tag = f"{H}d"
        ret_h = np.full(n, np.nan, dtype=np.float32)
        ret_wo = np.full(n, np.nan, dtype=np.float32)
        max_sm_h = np.full(n, np.nan, dtype=np.float32)
        mae_h = np.full(n, np.nan, dtype=np.float32)
        cens_h = np.ones(n, dtype=bool)
        ended_h = np.zeros(n, dtype=bool)
        t3_h = np.full(n, np.nan, dtype=np.float32)

        # Rolling forward max/min over [j .. j+H] starting at bar i (so j = i+1 -> window length H+1 over shifted series)
        # Specifically for i <= n - 2 - H: valid terminal close at j + H = i + 1 + H
        max_valid_i = n - 2 - H
        # Compute rolling forward window over sm_close and lows of length H+1 shifted backward by H+1
        fwd_sm_max = pd.Series(sm_close[::-1]).rolling(H + 1, min_periods=1).max().to_numpy()[::-1]
        fwd_low_min = pd.Series(lows[::-1]).rolling(H + 1, min_periods=1).min().to_numpy()[::-1]
        if max_valid_i >= 0:
            idx_v = np.arange(0, max_valid_i + 1)
            f = fill_arr[idx_v]
            ok = np.isfinite(f) & (f > 0)
            ret_h[idx_v[ok]] = closes[idx_v[ok] + 1 + H] / f[ok] - 1.0
            ret_wo[idx_v[ok]] = ret_h[idx_v[ok]]
            # Exact window [j .. j+H]: j = idx_v + 1. Rolling over reversed array at j gives max of [j .. j+H] when length = H+1!
            # Wait: reversed index k corresponds to original k; rolling ending at k in reversed = starting at k in forward [k .. k+H]!
            max_sm_h[idx_v[ok]] = fwd_sm_max[idx_v[ok] + 1] / f[ok]
            mae_h[idx_v[ok]] = fwd_low_min[idx_v[ok] + 1] / f[ok] - 1.0
            cens_h[idx_v[ok]] = False

        if ended_early:
            # Remaining bars [max(0, max_valid_i+1) .. n-2] vanished mid-window before panel end
            s_m = max(0, max_valid_i + 1)
            if s_m <= n - 2:
                idx_e = np.arange(s_m, n - 1)
                f = fill_arr[idx_e]
                ok = np.isfinite(f) & (f > 0)
                idx_ok = idx_e[ok]
                ret_h[idx_ok] = closes[-1] / f[ok] - 1.0
                ret_wo[idx_ok] = -1.0
                # For max_sm over partial slice up to end: compute cumulative suffix max from end
                suf_max = np.maximum.accumulate(sm_close[::-1])[::-1]
                suf_min = np.minimum.accumulate(lows[::-1])[::-1]
                max_sm_h[idx_ok] = suf_max[idx_ok + 1] / f[ok]
                mae_h[idx_ok] = suf_min[idx_ok + 1] / f[ok] - 1.0
                cens_h[idx_ok] = False
                ended_h[idx_ok] = True

        # time to 3x for 756d uncensored hits
        if H == 756:
            hits_idx = np.flatnonzero((~cens_h) & (max_sm_h >= 3.0))
            for ii in hits_idx:
                j0 = ii + 1
                j1 = min(n, j0 + H + 1)
                rel = np.flatnonzero(sm_close[j0:j1] / fill_arr[ii] >= 3.0)
                if len(rel):
                    t3_h[ii] = float(rel[0])

        out_cols[f"ret_{tag}"] = ret_h
        out_cols[f"ret_wo_{tag}"] = ret_wo
        out_cols[f"max_sm_{tag}"] = max_sm_h
        out_cols[f"mae_{tag}"] = mae_h
        out_cols[f"cens_{tag}"] = cens_h
        out_cols[f"ended_{tag}"] = ended_h
        if H == 756:
            out_cols["time_to_3x_756d"] = t3_h

    # Identify retrospective 3x multibagger winner episodes (purely for recall / entry-delay evaluation!)
    # Base low = rolling 126d min of sm_close; episode starts when a trough low achieves >= 3x within 756 bars while base_elig & >=252 bars
    base_low_126 = pd.Series(sm_close).rolling(126, min_periods=60).min().to_numpy()
    episodes = []
    # Only record distinct local 3x base starts spaced by >=252 bars
    if max(0, n - 252) > 0:
        w_ratio = out_cols["max_sm_756d"]  # using entry fill next open vs sm_close[i]
        # More cleanly: episode defined at bar b where sm_close[b] == base_low_126[b], eligible, hist >= 252, and suffix 756d sm_max >= 3 * sm_close[b]
        fwd756 = pd.Series(sm_close[::-1]).rolling(756, min_periods=1).max().to_numpy()[::-1]
        cand_ep = np.flatnonzero(
            base_elig
            & (hist_n >= 252)
            & (dates_d >= np.datetime64("2007-01-01", "D").astype(np.int64))
            & np.isfinite(base_low_126)
            & (sm_close <= base_low_126 * 1.005)
            & (np.arange(n) + 756 < n)
            & (fwd756 / np.maximum(sm_close, 1e-9) >= 3.0)
        )
        last_ep = -9999
        for b in cand_ep:
            if b - last_ep < 252:
                continue
            j_3x_rel = np.flatnonzero(sm_close[b : min(n, b + 756)] / sm_close[b] >= 3.0)
            if not len(j_3x_rel):
                continue
            t3x = b + int(j_3x_rel[0])
            episodes.append({
                "symbol": sym,
                "base_idx": int(b),
                "base_day": int(dates_d[b]),
                "base_date": pd.Timestamp(dates[b]),
                "base_price": float(sm_close[b]),
                "hit3x_day": int(dates_d[t3x]),
                "adt50m": float(adt50m[b]),
            })
            last_ep = b

    # Assemble compact eligible bar table for this symbol (2007+)
    keep_mask = base_elig & (dates_d >= np.datetime64("2007-01-01", "D").astype(np.int64)) & np.isfinite(fill_arr)
    if not keep_mask.any():
        return {"elig": None, "patterns": (d52, dvcp, dtrng, dihns), "episodes": episodes}

    idx_k = np.flatnonzero(keep_mask)
    elig_df = pd.DataFrame({
        "symbol": sym,
        "date_d": dates_d[idx_k],
        "bar_idx": idx_k.astype(np.int32),
        "entry_fill": fill_arr[idx_k].astype(np.float32),
        "adt50m": adt50m[idx_k].astype(np.float32),
        "hist_n": hist_n[idx_k],
        "ret_1y": ret_1y[idx_k].astype(np.float32),
        "prior_6m_ret": prior_6m_ret[idx_k].astype(np.float32),
        "mom_6m": mom_6m[idx_k].astype(np.float32),
        "mom_tech_ok": mom_tech_ok[idx_k],
        "min_tech_ok": min_tech_ok[idx_k],
        **{k: v[idx_k] for k, v in out_cols.items()},
    })

    # Attach closes array on pattern dates for false-breakout 10d/20d check
    def _attach_false_brk(pat_df: pd.DataFrame) -> pd.DataFrame:
        if pat_df.empty:
            return pat_df
        p = pat_df.copy()
        sdt = pd.to_datetime(p["signal_date"]).to_numpy().astype("datetime64[D]").astype(np.int64)
        pos = np.searchsorted(dates_d, sdt)
        fb20 = []
        valid = []
        for idx_p, pp in enumerate(pos):
            if pp >= n or dates_d[pp] != sdt[idx_p] or pp + 1 >= n:
                fb20.append(False)
                valid.append(False)
                continue
            valid.append(True)
            res = float(p["pivot_resistance"].iloc[idx_p])
            w = closes[pp + 1 : min(n, pp + 21)]
            fb20.append(bool(np.any(w < res)) if len(w) and np.isfinite(res) else False)
        p["false_brk_20d"] = fb20
        p["date_d"] = sdt
        return p[valid].reset_index(drop=True)

    return {
        "elig": elig_df,
        "patterns": (
            _attach_false_brk(d52),
            _attach_false_brk(dvcp),
            _attach_false_brk(dtrng),
            _attach_false_brk(dihns),
        ),
        "episodes": episodes,
    }


def summarize_signals(sig_df: pd.DataFrame, baseline_df: pd.DataFrame, strategy_name: str, tier_name: str, period_name: str) -> Dict[str, Any]:
    """Compute forward stats, Wilson CIs, and matched counterfactual lift for one (strategy, tier, period)."""
    n_sig = len(sig_df)
    n_sym = int(sig_df["symbol"].nunique()) if n_sig else 0
    row: Dict[str, Any] = {
        "period": period_name,
        "tier": tier_name,
        "strategy": strategy_name,
        "signals": n_sig,
        "symbols": n_sym,
        "false_brk_20d_pct": float(sig_df["false_brk_20d"].mean() * 100.0) if ("false_brk_20d" in sig_df and n_sig) else np.nan,
        "pit_mcap_cov_pct": float(sig_df["pit_mcap"].notna().mean() * 100.0) if ("pit_mcap" in sig_df and n_sig) else np.nan,
    }
    for H in HORIZONS:
        tag = f"{H}d"
        if n_sig == 0:
            row[f"n_{tag}"] = 0
            row[f"med_{tag}_pct"] = np.nan
            row[f"mean_{tag}_pct"] = np.nan
            row[f"mean_wo_{tag}_pct"] = np.nan
            row[f"mae_{tag}_pct"] = np.nan
            row[f"mfe_{tag}_pct"] = np.nan
            continue
        sub = sig_df[~sig_df[f"cens_{tag}"]]
        n_u = len(sub)
        row[f"n_{tag}"] = n_u
        if n_u == 0:
            row[f"med_{tag}_pct"] = np.nan
            row[f"mean_{tag}_pct"] = np.nan
            row[f"mean_wo_{tag}_pct"] = np.nan
            row[f"mae_{tag}_pct"] = np.nan
            row[f"mfe_{tag}_pct"] = np.nan
            continue
        row[f"med_{tag}_pct"] = float(sub[f"ret_{tag}"].median() * 100.0)
        row[f"mean_{tag}_pct"] = float(sub[f"ret_{tag}"].mean() * 100.0)
        row[f"mean_wo_{tag}_pct"] = float(sub[f"ret_wo_{tag}"].mean() * 100.0)
        row[f"mae_{tag}_pct"] = float(sub[f"mae_{tag}"].median() * 100.0)
        row[f"mfe_{tag}_pct"] = float((sub[f"max_sm_{tag}"] - 1.0).median() * 100.0)
        if H in (252, 504, 756):
            for k_m, lbl in ((2.0, "2x"), (3.0, "3x"), (5.0, "5x")):
                hits = int((sub[f"max_sm_{tag}"] >= k_m).sum())
                lo, hi = wilson_ci(hits, n_u)
                row[f"hit_{lbl}_{tag}_pct"] = hits / n_u * 100.0
                row[f"ci_lo_{lbl}_{tag}_pct"] = lo * 100.0
                row[f"ci_hi_{lbl}_{tag}_pct"] = hi * 100.0

    # Time to 3x median (bars)
    if n_sig and "time_to_3x_756d" in sig_df:
        t3 = sig_df["time_to_3x_756d"].dropna()
        row["med_time_to_3x_bars"] = float(t3.median()) if len(t3) else np.nan
    else:
        row["med_time_to_3x_bars"] = np.nan

    # Matched counterfactual comparison (756d 3x rate, 252d median return, 504d 2x rate)
    if n_sig and baseline_df is not None and not baseline_df.empty:
        for col, out_k in [("match_ret_252d", "lift_mean_252d_pp"), ("match_hit3_756d", "lift_3x_756d_pp"), ("match_hit2_504d", "lift_2x_504d_pp")]:
            pass
        for tag, target_col, scale in [("252d", "ret_252d", 100.0), ("504d", "hit_2x_504d", 100.0), ("756d", "hit_3x_756d", 100.0)]:
            sub = sig_df[~sig_df[f"cens_{tag}"]]
            mcol = f"base_{target_col}"
            if len(sub) and mcol in sub:
                valid = sub[mcol].notna()
                if valid.any():
                    if "hit_" in target_col:
                        mult = 2.0 if "2x" in target_col else 3.0
                        actual = float((sub.loc[valid, f"max_sm_{tag}"] >= mult).mean() * 100.0)
                    else:
                        actual = float(sub.loc[valid, target_col].mean() * 100.0)
                    base_val = float(sub.loc[valid, mcol].mean() * 100.0)
                    row[f"base_{target_col}_pct"] = base_val
                    row[f"lift_{target_col}_pp"] = actual - base_val
    return row


def main():
    t_start = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    print(f"Loading canonical panel: {PARQUET_PATH}", flush=True)
    df_all = con.execute(f"""
        SELECT symbol, date, series, open, high, low, close, volume, turnover, raw_close
        FROM read_parquet('{str(PARQUET_PATH)}')
        WHERE series = 'EQ' AND close > 0 AND open > 0 AND high >= low
        ORDER BY symbol, date
    """).fetchdf()
    df_all["date"] = pd.to_datetime(df_all["date"])
    panel_end = df_all["date"].max()
    print(f"Loaded {len(df_all):,} EQ rows across {df_all['symbol'].nunique():,} symbols (max date {panel_end.date()}) in {time.time()-t_start:.1f}s", flush=True)

    # Split by symbol for multiprocess worker execution
    syms = df_all["symbol"].to_numpy()
    bounds = np.flatnonzero(np.r_[True, syms[1:] != syms[:-1], True])
    tasks = [(str(syms[a]), df_all.iloc[a:b].copy(), panel_end) for a, b in zip(bounds[:-1], bounds[1:]) if (b - a) >= 230]
    del df_all

    print(f"Processing {len(tasks):,} symbols with >=230 bars across CPU workers...", flush=True)
    t_w = time.time()
    elig_parts = []
    p52_parts, pvcp_parts, ptrng_parts, pihns_parts = [], [], [], []
    ep_all = []

    workers = max(1, min(os.cpu_count() or 4, 8))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for res in ex.map(_worker_symbol, tasks, chunksize=40):
            if not res:
                continue
            if res["elig"] is not None:
                elig_parts.append(res["elig"])
            d52, dvcp, dtrng, dihns = res["patterns"]
            if not d52.empty: p52_parts.append(d52)
            if not dvcp.empty: pvcp_parts.append(dvcp)
            if not dtrng.empty: ptrng_parts.append(dtrng)
            if not dihns.empty: pihns_parts.append(dihns)
            if res["episodes"]:
                ep_all.extend(res["episodes"])

    print(f"Worker pass finished in {time.time()-t_w:.1f}s", flush=True)
    elig = pd.concat(elig_parts, ignore_index=True)
    del elig_parts, tasks
    p52 = pd.concat(p52_parts, ignore_index=True) if p52_parts else pd.DataFrame()
    pvcp = pd.concat(pvcp_parts, ignore_index=True) if pvcp_parts else pd.DataFrame()
    ptrng = pd.concat(ptrng_parts, ignore_index=True) if ptrng_parts else pd.DataFrame()
    pihns = pd.concat(pihns_parts, ignore_index=True) if pihns_parts else pd.DataFrame()
    ep_df = pd.DataFrame(ep_all)
    print(f"Eligible bar-rows: {len(elig):,} | Raw patterns: 52WH={len(p52):,} VCP={len(pvcp):,} TRNG={len(ptrng):,} IHNS={len(pihns):,} | 3x Episodes={len(ep_df):,}", flush=True)

    # Merge PIT monthly mcap where reliable (`pit == True` only!)
    if MCAP_PATH.exists():
        mc = pd.read_parquet(MCAP_PATH)
        mc = mc[mc["pit"] == True][["symbol", "me", "mcap", "rank"]].copy()
        elig["ym"] = pd.to_datetime(elig["date_d"], unit="D").dt.to_period("M").astype(str)
        mc["ym"] = pd.to_datetime(mc["me"], unit="D").dt.to_period("M").astype(str)
        mc = mc.drop_duplicates(["symbol", "ym"], keep="last").rename(columns={"mcap": "pit_mcap", "rank": "pit_mcap_rank"})
        elig = elig.merge(mc[["symbol", "ym", "pit_mcap", "pit_mcap_rank"]], on=["symbol", "ym"], how="left")
    else:
        elig["pit_mcap"] = np.nan
        elig["pit_mcap_rank"] = np.nan

    all_summary = []
    recall_rows = []
    ablation_rows = []
    matched_comp_rows = []

    for tier_name, min_adt in TIERS.items():
        t_tier = time.time()
        t_elig = elig[elig["adt50m"] >= min_adt].copy()
        if t_elig.empty:
            continue

        # Cross-sectional RS rank & mom_6m rank STRICTLY inside this liquidity tier on each date
        ok_rs = t_elig["ret_1y"].notna() & (t_elig["hist_n"] >= 252)
        t_elig["rs_rank"] = np.nan
        t_elig.loc[ok_rs, "rs_rank"] = t_elig.loc[ok_rs].groupby("date_d")["ret_1y"].rank(pct=True) * 100.0

        ok_mom = t_elig["mom_6m"].notna() & (t_elig["hist_n"] >= 226)
        t_elig["mom_rank"] = np.nan
        t_elig.loc[ok_mom, "mom_rank"] = t_elig.loc[ok_mom].groupby("date_d")["mom_6m"].rank(pct=True) * 100.0

        # Prior 6m return quintile (0..4) for matched counterfactuals
        ok_p6 = t_elig["prior_6m_ret"].notna()
        t_elig["mom_q"] = -1
        t_elig.loc[ok_p6, "mom_q"] = (
            np.floor(t_elig.loc[ok_p6].groupby("date_d")["prior_6m_ret"].rank(pct=True) * 4.999).astype(int)
        )

        # Flags for baseline technical strategies
        t_elig["sig_mom"] = t_elig["mom_tech_ok"] & (t_elig["mom_rank"] >= 80.0)
        t_elig["sig_min"] = t_elig["min_tech_ok"] & (t_elig["rs_rank"] >= 70.0)

        # Precompute matched expected outcomes grouped by (date_d, mom_q) for uncensored horizons 252d, 504d, 756d
        t_elig["hit_2x_504d_num"] = np.where(~t_elig["cens_504d"], (t_elig["max_sm_504d"] >= 2.0).astype(float), np.nan)
        t_elig["hit_3x_756d_num"] = np.where(~t_elig["cens_756d"], (t_elig["max_sm_756d"] >= 3.0).astype(float), np.nan)
        t_elig["ret_252d_num"] = np.where(~t_elig["cens_252d"], t_elig["ret_252d"].astype(float), np.nan)

        grp_dm = t_elig[t_elig["mom_q"] >= 0].groupby(["date_d", "mom_q"]).agg(
            base_ret_252d=("ret_252d_num", "mean"),
            base_hit_2x_504d=("hit_2x_504d_num", "mean"),
            base_hit_3x_756d=("hit_3x_756d_num", "mean"),
        ).reset_index()
        grp_d = t_elig.groupby("date_d").agg(
            d_ret_252d=("ret_252d_num", "mean"),
            d_hit_2x_504d=("hit_2x_504d_num", "mean"),
            d_hit_3x_756d=("hit_3x_756d_num", "mean"),
        ).reset_index()
        t_elig = t_elig.merge(grp_dm, on=["date_d", "mom_q"], how="left").merge(grp_d, on="date_d", how="left")

        # Build deduplicated signal datasets per strategy
        strat_dfs: Dict[str, pd.DataFrame] = {}

        # 1) MOM_SIMPLE
        m_df = t_elig[t_elig["sig_mom"]].copy()
        m_df["strategy"] = "MOM_SIMPLE"
        m_df["signal_date"] = pd.to_datetime(m_df["date_d"], unit="D")
        strat_dfs["MOM_SIMPLE"] = deduplicate_signals(m_df, cooldown_bars=63)

        # 2) MINERVINI_S2
        min_df = t_elig[t_elig["sig_min"]].copy()
        min_df["strategy"] = "MINERVINI_S2"
        min_df["signal_date"] = pd.to_datetime(min_df["date_d"], unit="D")
        strat_dfs["MINERVINI_S2"] = deduplicate_signals(min_df, cooldown_bars=63)

        # Helper to join pattern signals against eligible tier bars
        elig_keyed = t_elig[t_elig["hist_n"] >= 252]

        def _prep_pat(pat_tbl: pd.DataFrame, sname: str, extra_cols: List[str] = []):
            if pat_tbl.empty:
                return pd.DataFrame()
            cols_keep = ["symbol", "date_d", "pivot_resistance", "breakout_vol_ratio", "false_brk_20d"] + extra_cols
            merged = pat_tbl[[c for c in cols_keep if c in pat_tbl.columns]].merge(elig_keyed, on=["symbol", "date_d"], how="inner")
            if merged.empty:
                return merged
            merged["strategy"] = sname
            merged["signal_date"] = pd.to_datetime(merged["date_d"], unit="D")
            return deduplicate_signals(merged, cooldown_bars=63)

        strat_dfs["BREAKOUT_52WH"] = _prep_pat(p52, "BREAKOUT_52WH", ["days_since_prev_52wh"])
        vcp_dedup = _prep_pat(pvcp, "VCP_STANDALONE", [
            "n_contractions", "depth_1_pct", "depth_last_pct", "contraction_ratio",
            "base_duration_days", "vol_dryup_ratio", "atr_compression", "prior_trend_63d", "resistance_clearance_pct",
            "formation_start", "pivot_confirmed_date",
        ])
        strat_dfs["VCP_STANDALONE"] = vcp_dedup
        strat_dfs["MINERVINI_PLUS_VCP"] = vcp_dedup[vcp_dedup["sig_min"]].assign(strategy="MINERVINI_PLUS_VCP") if not vcp_dedup.empty else pd.DataFrame()

        trng_dedup = _prep_pat(ptrng, "TRIANGLE_STANDALONE", ["pattern_subtype", "base_duration_days"])
        strat_dfs["TRIANGLE_STANDALONE"] = trng_dedup
        strat_dfs["MINERVINI_PLUS_TRIANGLE"] = trng_dedup[trng_dedup["sig_min"]].assign(strategy="MINERVINI_PLUS_TRIANGLE") if not trng_dedup.empty else pd.DataFrame()

        strat_dfs["IHNS_STANDALONE"] = _prep_pat(pihns, "IHNS_STANDALONE", ["head_depth_pct", "shoulder_asym_pct", "base_duration_days"])

        # Evaluate each strategy across full sample AND chronological splits
        eval_windows = {"ALL_2007_2026": ("2007-01-01", "2026-10-30"), **PERIODS}
        for p_name, (p0, p1) in eval_windows.items():
            d0 = int(pd.Timestamp(p0).to_datetime64().astype("datetime64[D]").astype(np.int64))
            d1 = int(pd.Timestamp(p1).to_datetime64().astype("datetime64[D]").astype(np.int64))

            # Random monthly eligible cohort sample (1st valid session per month per stock? No: analytic full eligible population in window + 1-per-symbol-per-63d baseline)
            t_win = t_elig[(t_elig["date_d"] >= d0) & (t_elig["date_d"] <= d1)]
            # Sample 1 every 63 sessions per symbol deterministically (offset by hash/bar_idx % 63 == 0) for non-overlapping random eligible benchmark
            rand_win = t_win[t_win["bar_idx"] % 63 == 0].copy()
            rand_win["strategy"] = "RANDOM_ELIGIBLE_63D"
            all_summary.append(summarize_signals(rand_win, None, "RANDOM_ELIGIBLE_63D", tier_name, p_name))

            for sname, sdf in strat_dfs.items():
                if sdf.empty:
                    sub = pd.DataFrame()
                else:
                    sub = sdf[(sdf["date_d"] >= d0) & (sdf["date_d"] <= d1)]
                all_summary.append(summarize_signals(sub, t_elig, sname, tier_name, p_name))

                # Matched comparison record & Multibagger Recall on ALL_2007_2026 + periods
                if not sub.empty and not ep_df.empty:
                    ep_win = ep_df[(ep_df["adt50m"] >= min_adt) & (ep_df["base_day"] >= d0) & (ep_df["base_day"] <= d1)]
                    if len(ep_win):
                        # Join signals onto true 3x episodes of same symbol where signal occurs between [base_day - 10, hit3x_day]
                        m_ep = ep_win.merge(sub[["symbol", "date_d", "entry_fill"]], on="symbol", how="left")
                        in_win = m_ep[(m_ep["date_d"] >= m_ep["base_day"] - 10) & (m_ep["date_d"] <= m_ep["hit3x_day"])].copy()
                        if not in_win.empty:
                            in_win["ext_pct"] = (in_win["entry_fill"] / in_win["base_price"] - 1.0) * 100.0
                            in_win["delay_d"] = in_win["date_d"] - in_win["base_day"]
                            first_hit = in_win.sort_values(["symbol", "base_day", "date_d"]).drop_duplicates(["symbol", "base_day"])
                            recall_any = len(first_hit) / len(ep_win) * 100.0
                            recall_30 = (first_hit["ext_pct"] <= 30.0).sum() / len(ep_win) * 100.0
                            recall_20 = (first_hit["ext_pct"] <= 20.0).sum() / len(ep_win) * 100.0
                            med_ext = float(first_hit["ext_pct"].median())
                            med_delay = float(first_hit["delay_d"].median())
                        else:
                            recall_any = recall_30 = recall_20 = 0.0
                            med_ext = med_delay = np.nan
                        recall_rows.append({
                            "period": p_name, "tier": tier_name, "strategy": sname,
                            "true_3x_episodes": len(ep_win), "recall_before_3x_pct": recall_any,
                            "recall_within_30pct_base": recall_30, "recall_within_20pct_base": recall_20,
                            "med_entry_ext_pct": med_ext, "med_entry_delay_days": med_delay,
                        })

        # VCP Component Ablation on 3Cr and 10Cr (and 1Cr)
        if not vcp_dedup.empty and tier_name in ("1Cr", "3Cr", "10Cr"):
            cuts = [
                ("ALL_VCP", pd.Series(True, index=vcp_dedup.index)),
                ("n_contr == 2", vcp_dedup["n_contractions"] == 2),
                ("n_contr >= 3", vcp_dedup["n_contractions"] >= 3),
                ("contr_ratio <= 0.40", vcp_dedup["contraction_ratio"] <= 0.40),
                ("contr_ratio (0.40, 0.65]", (vcp_dedup["contraction_ratio"] > 0.40) & (vcp_dedup["contraction_ratio"] <= 0.65)),
                ("depth_last <= 8%", vcp_dedup["depth_last_pct"] <= 8.0),
                ("depth_last (8%, 12%]", (vcp_dedup["depth_last_pct"] > 8.0) & (vcp_dedup["depth_last_pct"] <= 12.0)),
                ("depth_last (12%, 18%]", (vcp_dedup["depth_last_pct"] > 12.0) & (vcp_dedup["depth_last_pct"] <= 18.0)),
                ("dur 15-40d", (vcp_dedup["base_duration_days"] >= 15) & (vcp_dedup["base_duration_days"] <= 40)),
                ("dur 41-80d", (vcp_dedup["base_duration_days"] > 40) & (vcp_dedup["base_duration_days"] <= 80)),
                ("dur 81-130d", vcp_dedup["base_duration_days"] > 80),
                ("vol_dryup < 0.75", vcp_dedup["vol_dryup_ratio"] < 0.75),
                ("vol_dryup >= 0.75", vcp_dedup["vol_dryup_ratio"] >= 0.75),
                ("atr_comp < 0.75", vcp_dedup["atr_compression"] < 0.75),
                ("atr_comp >= 0.75", vcp_dedup["atr_compression"] >= 0.75),
                ("prior_trend_3m >= 20%", vcp_dedup["prior_trend_63d"] >= 0.20),
                ("prior_trend_3m < 20%", vcp_dedup["prior_trend_63d"] < 0.20),
                ("rs_rank >= 70", vcp_dedup["rs_rank"] >= 70.0),
                ("rs_rank < 70", vcp_dedup["rs_rank"] < 70.0),
                ("brk_vol >= 1.5x", vcp_dedup["breakout_vol_ratio"] >= 1.5),
                ("brk_vol < 1.5x", vcp_dedup["breakout_vol_ratio"] < 1.5),
            ]
            for lbl, mask in cuts:
                sub_a = vcp_dedup[mask]
                ablation_rows.append(summarize_signals(sub_a, t_elig, f"VCP_ABL::{lbl}", tier_name, "ALL_2007_2026"))

        # Save representative sample VCP winners/failures for 10Cr tier
        if tier_name == "10Cr" and not vcp_dedup.empty:
            unc_vcp = vcp_dedup[~vcp_dedup["cens_756d"]].copy()
            if not unc_vcp.empty:
                top_w = unc_vcp.sort_values("max_sm_756d", ascending=False).head(10).assign(bucket="TOP_3X_WINNER")
                worst_f = unc_vcp[unc_vcp["false_brk_20d"]].sort_values("ret_252d").head(10).assign(bucket="FALSE_BREAKOUT_FAIL")
                ex_cols = [c for c in ["bucket", "symbol", "formation_start", "pivot_confirmed_date", "signal_date",
                                       "n_contractions", "depth_1_pct", "depth_last_pct", "contraction_ratio", "base_duration_days",
                                       "vol_dryup_ratio", "breakout_vol_ratio", "false_brk_20d", "ret_252d", "max_sm_756d", "mae_756d"] if c in unc_vcp.columns]
                pd.concat([top_w[ex_cols], worst_f[ex_cols]], ignore_index=True).to_csv(OUT_DIR / "representative_vcp_setups_10Cr.csv", index=False)

        print(f"Finished tier {tier_name} ({len(t_elig):,} rows) in {time.time()-t_tier:.1f}s", flush=True)

    pd.DataFrame(all_summary).to_csv(OUT_DIR / "event_study_summary.csv", index=False)
    pd.DataFrame(recall_rows).to_csv(OUT_DIR / "multibagger_recall_precision.csv", index=False)
    pd.DataFrame(ablation_rows).to_csv(OUT_DIR / "vcp_component_ablation.csv", index=False)
    print(f"\nALL PHASE 1A ARTIFACTS WRITTEN TO {OUT_DIR} in {time.time()-t_start:.1f}s total.", flush=True)


if __name__ == "__main__":
    main()
