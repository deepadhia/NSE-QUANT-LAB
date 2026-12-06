"""
Phase 1A.1 — Corrected Phase 1A, Narrow Feature Overlays (M00-M07), & Early Watchlist Study.
Preserves original Phase 1A CSVs untouched; writes corrected outputs to results/research/technical_patterns_2026_12/phase1a_1/.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
ORIG_OUT_DIR = ROOT / "results" / "research" / "technical_patterns_2026_12"
OUT_DIR = ORIG_OUT_DIR / "phase1a_1"
PARQUET_PATH = ROOT / "external" / "nse_archive" / "clean_panel_execution_v2.parquet"
MCAP_PATH = ROOT / "research" / "multibagger_study_2026-11-21" / "cache" / "cache_2021plus" / "mcap_monthly.parquet"
CA_PATH = ROOT / "external" / "nse_archive" / "all_corporate_actions.parquet"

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
from universe_and_outcomes import (
    benjamini_hochberg,
    cluster_bootstrap_ci,
    compute_false_breakout_metrics,
    compute_vectorized_outcomes_for_symbol,
    deduplicate_signals,
)

TIERS = {"1Cr": 1.0e7, "3Cr": 3.0e7, "5Cr": 5.0e7, "10Cr": 1.0e8}
PERIODS = {
    "2007_2016_Discovery": ("2007-01-01", "2016-12-31"),
    "2017_2021_Validation": ("2017-01-01", "2021-12-31"),
    "2022_2026_Evaluation": ("2022-01-01", "2026-10-30"),
}
HORIZONS = (21, 63, 126, 252, 504, 756)
SLIP_PCT = 0.002


def _worker_symbol(args: Tuple[str, pd.DataFrame, pd.Timestamp, Dict[int, int]]):
    sym, df, panel_end, date_to_sess = args
    df = df.sort_values("date").reset_index(drop=True)
    if len(df) < 230:
        return None

    dates = pd.to_datetime(df["date"]).to_numpy()
    dates_d = dates.astype("datetime64[D]").astype(np.int64)
    exch_sess = np.array([date_to_sess[int(d)] for d in dates_d], dtype=np.int32)
    n = len(df)

    highs = df["high"].to_numpy(np.float64)
    lows = df["low"].to_numpy(np.float64)
    closes = df["close"].to_numpy(np.float64)
    vols = df["volume"].to_numpy(np.float64)
    raw_close = df["raw_close"].to_numpy(np.float64)
    turn = df["turnover"].to_numpy(np.float64)
    series_arr = df["series"].astype(str).to_numpy()

    adt50m = pd.Series(turn).rolling(50, min_periods=50).median().to_numpy()
    hist_n = np.arange(1, n + 1, dtype=np.int32)

    # Continuous trading-bar technical indicators (includes non-EQ transition sessions cleanly)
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

    # Strictly causal pre-signal features for M01-M05 (vol50_prev uses strictly [t-50:t])
    vol50_prev = pd.Series(vols).shift(1).rolling(50, min_periods=20).mean().to_numpy(np.float64)
    vol10_prev = pd.Series(vols).shift(1).rolling(10, min_periods=10).mean().to_numpy(np.float64)
    vol_surge_ratio = np.where(vol50_prev > 0, vols / vol50_prev, np.nan)
    vol_dryup_pre = np.where(vol50_prev > 0, vol10_prev / vol50_prev, np.nan)

    prev_c = np.empty(n, dtype=np.float64)
    prev_c[0] = closes[0]
    prev_c[1:] = closes[:-1]
    tr = np.maximum.reduce([highs - lows, np.abs(highs - prev_c), np.abs(lows - prev_c)])
    atr14_prev = pd.Series(tr).shift(1).rolling(14, min_periods=14).mean().to_numpy(np.float64)
    atr50_prev = pd.Series(tr).shift(1).rolling(50, min_periods=50).mean().to_numpy(np.float64)
    atr_comp_pre = np.where(atr50_prev > 0, atr14_prev / atr50_prev, np.nan)

    hi10_prev = pd.Series(highs).shift(1).rolling(10, min_periods=10).max().to_numpy(np.float64)
    lo10_prev = pd.Series(lows).shift(1).rolling(10, min_periods=10).min().to_numpy(np.float64)
    hi50_prev = pd.Series(highs).shift(1).rolling(50, min_periods=50).max().to_numpy(np.float64)
    lo50_prev = pd.Series(lows).shift(1).rolling(50, min_periods=50).min().to_numpy(np.float64)
    rng10_prev = (hi10_prev - lo10_prev) / np.maximum(prev_c, 1e-9)
    rng50_prev = (hi50_prev - lo50_prev) / np.maximum(prev_c, 1e-9)
    range_comp_pre = np.where(rng50_prev > 0, rng10_prev / rng50_prev, np.nan)

    # Eligibility on bar t MUST NOT check next-day execution (`exec_ok`), only bar t observable state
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

    # Single source-of-truth outcome calculation (causal trail5 + raw, no centered smoothing!)
    vec = compute_vectorized_outcomes_for_symbol(
        df, horizons=HORIZONS, slippage_pct=SLIP_PCT, panel_end_date=panel_end
    )

    # Pattern detectors
    d52 = detect_breakout_52wh(df)
    dvcp_full_loose = detect_vcp_breakouts(df, resistance_mode="full_base", progressive_strict=False)
    dvcp_rec_strict = detect_vcp_breakouts(df, resistance_mode="recent_pivot", progressive_strict=True)
    dtrng = detect_triangle_breakouts(df)
    dihns = detect_ihns_breakouts(df)

    # Retrospective 3x episodes (purely for recall & entry-delay measurement; uses causal trail5_close & exact session indices)
    trail5 = vec["trail5_close"]
    base_low_126 = pd.Series(trail5).rolling(126, min_periods=60).min().to_numpy()
    episodes = []
    if max(0, n - 252) > 0:
        fwd756 = pd.Series(trail5[::-1]).rolling(756, min_periods=1).max().to_numpy()[::-1]
        cand_ep = np.flatnonzero(
            base_elig
            & (hist_n >= 252)
            & (dates_d >= np.datetime64("2007-01-01", "D").astype(np.int64))
            & np.isfinite(base_low_126)
            & (trail5 <= base_low_126 * 1.005)
            & (np.arange(n) + 756 < n)
            & (fwd756 / np.maximum(trail5, 1e-9) >= 3.0)
        )
        last_ep = -9999
        for b in cand_ep:
            if b - last_ep < 252:
                continue
            j_3x_rel = np.flatnonzero(trail5[b : min(n, b + 756)] / trail5[b] >= 3.0)
            if not len(j_3x_rel):
                continue
            t3x = b + int(j_3x_rel[0])
            episodes.append({
                "symbol": sym,
                "base_idx": int(b),
                "base_day": int(dates_d[b]),
                "base_sess": int(exch_sess[b]),
                "base_price": float(trail5[b]),
                "hit3x_day": int(dates_d[t3x]),
                "hit3x_sess": int(exch_sess[t3x]),
                "adt50m": float(adt50m[b]),
            })
            last_ep = b

    keep_mask = base_elig & (dates_d >= np.datetime64("2007-01-01", "D").astype(np.int64))
    if not keep_mask.any():
        return None

    idx_k = np.flatnonzero(keep_mask)
    elig_df = pd.DataFrame({
        "symbol": sym,
        "date_d": dates_d[idx_k],
        "exch_sess": exch_sess[idx_k],
        "bar_idx": idx_k.astype(np.int32),
        "exec_ok": vec["exec_ok"][idx_k],
        "entry_fill": vec["entry_fill"][idx_k].astype(np.float32),
        "ended_early": vec["ended_early"][idx_k],
        "adt50m": adt50m[idx_k].astype(np.float32),
        "hist_n": hist_n[idx_k],
        "ret_1y": ret_1y[idx_k].astype(np.float32),
        "prior_6m_ret": prior_6m_ret[idx_k].astype(np.float32),
        "mom_6m": mom_6m[idx_k].astype(np.float32),
        "mom_tech_ok": mom_tech_ok[idx_k],
        "min_tech_ok": min_tech_ok[idx_k],
        "vol_surge_ratio": vol_surge_ratio[idx_k].astype(np.float32),
        "vol_dryup_pre": vol_dryup_pre[idx_k].astype(np.float32),
        "atr_comp_pre": atr_comp_pre[idx_k].astype(np.float32),
        "range_comp_pre": range_comp_pre[idx_k].astype(np.float32),
        **{k: v[idx_k] for k, v in vec.items() if k not in ("exec_ok", "entry_fill", "ended_early", "trail5_close")},
    })

    def _enrich_pat(pat_df: pd.DataFrame) -> pd.DataFrame:
        if pat_df.empty:
            return pat_df
        p = pat_df.copy()
        sdt = pd.to_datetime(p["signal_date"]).to_numpy().astype("datetime64[D]").astype(np.int64)
        pos = np.searchsorted(dates_d, sdt)
        fb_rows = []
        keep_p = []
        for idx_p, pp in enumerate(pos):
            if pp >= n or dates_d[pp] != sdt[idx_p]:
                keep_p.append(False)
                fb_rows.append({"retest_10d": np.nan, "retest_20d": np.nan, "fail_5pct_20d": np.nan, "fail_10pct_20d": np.nan, "fail_10pct_no_rec_63d": np.nan})
                continue
            keep_p.append(True)
            res = float(p["pivot_resistance"].iloc[idx_p]) if "pivot_resistance" in p else np.nan
            fill = float(vec["entry_fill"][pp]) if vec["exec_ok"][pp] else np.nan
            fb_rows.append(compute_false_breakout_metrics(closes, pp, res, fill, n))
        p["date_d"] = sdt
        fb_df = pd.DataFrame(fb_rows, index=p.index)
        for col in fb_df.columns:
            p[col] = fb_df[col]
        return p[keep_p].reset_index(drop=True)

    return {
        "elig": elig_df,
        "patterns": (
            _enrich_pat(d52),
            _enrich_pat(dvcp_full_loose),
            _enrich_pat(dvcp_rec_strict),
            _enrich_pat(dtrng),
            _enrich_pat(dihns),
        ),
        "episodes": episodes,
        "meta": {"sym": sym, "last_d": int(dates_d[-1]), "ended_early": bool(vec["ended_early"][0])},
    }


def summarize_v2(
    sig_df: pd.DataFrame,
    strategy_name: str,
    tier_name: str,
    period_name: str,
    mom0_mean_252d: Optional[float] = None,
    mom0_hit3_756d: Optional[float] = None,
    compute_boot: bool = True,
) -> Dict[str, Any]:
    n_total = len(sig_df)
    exec_df = sig_df[sig_df["exec_ok"]] if (n_total and "exec_ok" in sig_df) else sig_df
    n_exec = len(exec_df)
    n_unfilled = n_total - n_exec
    row: Dict[str, Any] = {
        "period": period_name,
        "tier": tier_name,
        "strategy": strategy_name,
        "signals_total": n_total,
        "signals_exec": n_exec,
        "signals_unfilled": n_unfilled,
        "unfilled_pct": (n_unfilled / n_total * 100.0) if n_total else 0.0,
        "symbols": int(exec_df["symbol"].nunique()) if n_exec else 0,
        "pit_mcap_asof_cov_pct": float(exec_df["pit_mcap_asof"].notna().mean() * 100.0) if (n_exec and "pit_mcap_asof" in exec_df) else np.nan,
    }
    for fb_col in ("retest_10d", "retest_20d", "fail_5pct_20d", "fail_10pct_20d", "fail_10pct_no_rec_63d"):
        if n_exec and fb_col in exec_df:
            v = exec_df[fb_col].dropna()
            row[f"{fb_col}_n"] = len(v)
            row[f"{fb_col}_pct"] = float(v.astype(float).mean() * 100.0) if len(v) else np.nan
        else:
            row[f"{fb_col}_n"] = 0
            row[f"{fb_col}_pct"] = np.nan

    for H in HORIZONS:
        tag = f"{H}d"
        if n_exec == 0:
            row[f"n_{tag}"] = 0
            continue
        sub = exec_df[~exec_df[f"cens_{tag}"]]
        n_u = len(sub)
        row[f"n_{tag}"] = n_u
        if n_u == 0:
            continue
        row[f"med_{tag}_pct"] = float(sub[f"ret_{tag}"].median() * 100.0)
        row[f"mean_{tag}_pct"] = float(sub[f"ret_{tag}"].mean() * 100.0)
        row[f"mean_wo_{tag}_pct"] = float(sub[f"ret_wo_{tag}"].mean() * 100.0)
        row[f"mae_{tag}_pct"] = float(sub[f"mae_{tag}"].median() * 100.0)
        row[f"mfe_trail5_{tag}_pct"] = float((sub[f"max_trail5_{tag}"] - 1.0).median() * 100.0)
        row[f"mfe_raw_{tag}_pct"] = float((sub[f"max_raw_{tag}"] - 1.0).median() * 100.0)
        if H in (252, 504, 756):
            for k_m, lbl in ((2.0, "2x"), (3.0, "3x"), (5.0, "5x")):
                row[f"hit_{lbl}_trail5_{tag}_pct"] = float((sub[f"max_trail5_{tag}"] >= k_m).mean() * 100.0)
                row[f"hit_{lbl}_raw_{tag}_pct"] = float((sub[f"max_raw_{tag}"] >= k_m).mean() * 100.0)

    if n_exec and "time_to_3x_trail5_756d" in exec_df:
        t3 = exec_df["time_to_3x_trail5_756d"].dropna()
        row["med_time_to_3x_trail5_bars"] = float(t3.median()) if len(t3) else np.nan

    # Matched lift + issuer-clustered and calendar-block bootstrap CIs on 252d return and 756d 3x rate
    if n_exec and "base_ret_252d" in exec_df:
        sub252 = exec_df[(~exec_df["cens_252d"]) & exec_df["base_ret_252d"].notna()]
        if len(sub252):
            diff252 = (sub252["ret_252d"].to_numpy(float) - sub252["base_ret_252d"].to_numpy(float)) * 100.0
            row["lift_ret_252d_pp"] = float(np.mean(diff252))
            if compute_boot:
                ilo, ihi, ip = cluster_bootstrap_ci(diff252, sub252["symbol"].to_numpy(), n_boot=400, seed=42)
                blo, bhi, bp = cluster_bootstrap_ci(diff252, (sub252["exch_sess"] // 63).to_numpy(), n_boot=400, seed=43)
                row["lift_252d_iss_ci_lo"] = ilo
                row["lift_252d_iss_ci_hi"] = ihi
                row["lift_252d_blk_ci_lo"] = blo
                row["lift_252d_blk_ci_hi"] = bhi
                row["lift_252d_blk_p"] = bp

        sub756 = exec_df[(~exec_df["cens_756d"]) & exec_df["base_hit_3x_756d"].notna()]
        if len(sub756):
            actual3 = (sub756["max_trail5_756d"].to_numpy(float) >= 3.0).astype(float)
            diff3 = (actual3 - sub756["base_hit_3x_756d"].to_numpy(float)) * 100.0
            row["lift_3x_756d_pp"] = float(np.mean(diff3))
            if compute_boot:
                _, _, _, = cluster_bootstrap_ci(actual3 * 100.0, sub756["symbol"].to_numpy(), n_boot=400, seed=44)
                ilo, ihi, _ = cluster_bootstrap_ci(diff3, sub756["symbol"].to_numpy(), n_boot=400, seed=45)
                blo, bhi, bp = cluster_bootstrap_ci(diff3, (sub756["exch_sess"] // 63).to_numpy(), n_boot=400, seed=46)
                row["lift_3x_iss_ci_lo"] = ilo
                row["lift_3x_iss_ci_hi"] = ihi
                row["lift_3x_blk_ci_lo"] = blo
                row["lift_3x_blk_ci_hi"] = bhi
                row["lift_3x_blk_p"] = bp

    if mom0_mean_252d is not None and "mean_252d_pct" in row and np.isfinite(row["mean_252d_pct"]):
        row["delta_vs_m00_252d_pp"] = row["mean_252d_pct"] - mom0_mean_252d
    if mom0_hit3_756d is not None and "hit_3x_trail5_756d_pct" in row and np.isfinite(row["hit_3x_trail5_756d_pct"]):
        row["delta_vs_m00_3x_756d_pp"] = row["hit_3x_trail5_756d_pct"] - mom0_hit3_756d
    return row


def evaluate_recall(sub: pd.DataFrame, ep_win: pd.DataFrame, tier_name: str, p_name: str, sname: str) -> Dict[str, Any]:
    if ep_win.empty:
        return {}
    exec_sub = sub[sub["exec_ok"]].copy() if ("exec_ok" in sub and not sub.empty) else sub.copy()
    if exec_sub.empty:
        return {
            "period": p_name, "tier": tier_name, "strategy": sname,
            "true_3x_episodes": len(ep_win), "recall_exec_before_3x_pct": 0.0,
            "recall_within_30pct_base": 0.0, "recall_within_20pct_base": 0.0,
            "med_entry_ext_pct": np.nan, "med_entry_delay_sessions": np.nan,
        }
    exec_sub["exec_sess"] = exec_sub["exch_sess"] + 1
    m_ep = ep_win.merge(exec_sub[["symbol", "exec_sess", "entry_fill"]], on="symbol", how="inner")
    # Strictly executable BEFORE the 3x bar (`exec_sess < hit3x_sess`)!
    in_win = m_ep[(m_ep["exec_sess"] >= m_ep["base_sess"] - 10) & (m_ep["exec_sess"] < m_ep["hit3x_sess"])].copy()
    if not in_win.empty:
        in_win["ext_pct"] = (in_win["entry_fill"] / in_win["base_price"] - 1.0) * 100.0
        in_win["delay_sess"] = in_win["exec_sess"] - in_win["base_sess"]
        first_hit = in_win.sort_values(["symbol", "base_sess", "exec_sess"]).drop_duplicates(["symbol", "base_sess"])
        rec_any = len(first_hit) / len(ep_win) * 100.0
        rec_30 = (first_hit["ext_pct"] <= 30.0).sum() / len(ep_win) * 100.0
        rec_20 = (first_hit["ext_pct"] <= 20.0).sum() / len(ep_win) * 100.0
        med_ext = float(first_hit["ext_pct"].median())
        med_del = float(first_hit["delay_sess"].median())
    else:
        rec_any = rec_30 = rec_20 = 0.0
        med_ext = med_del = np.nan
    return {
        "period": p_name, "tier": tier_name, "strategy": sname,
        "true_3x_episodes": len(ep_win), "recall_exec_before_3x_pct": rec_any,
        "recall_within_30pct_base": rec_30, "recall_within_20pct_base": rec_20,
        "med_entry_ext_pct": med_ext, "med_entry_delay_sessions": med_del,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit-symbols", type=int, default=0, help="0 = all symbols; >0 = smoke test subset")
    args = ap.parse_args()

    t_start = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()
    print(f"Loading ALL series bars (avoiding EQ-only gap distortion) from {PARQUET_PATH}", flush=True)
    sym_lim = f"WHERE symbol IN (SELECT DISTINCT symbol FROM read_parquet('{str(PARQUET_PATH)}') ORDER BY symbol LIMIT {args.limit_symbols})" if args.limit_symbols > 0 else ""
    df_all = con.execute(f"""
        SELECT symbol, date, series, open, high, low, close, volume, turnover, raw_close
        FROM read_parquet('{str(PARQUET_PATH)}')
        {sym_lim}
        ORDER BY symbol, date
    """).fetchdf()
    df_all = df_all[(df_all["close"] > 0) & (df_all["open"] > 0) & (df_all["high"] >= df_all["low"])].copy()
    df_all["date"] = pd.to_datetime(df_all["date"])
    panel_end = df_all["date"].max()

    # Exact exchange trading-session lookup across all unique market dates
    all_dates_d = np.sort(df_all["date"].to_numpy().astype("datetime64[D]").astype(np.int64))
    uniq_dates_d = np.unique(all_dates_d)
    date_to_sess = {int(d): int(i) for i, d in enumerate(uniq_dates_d)}
    total_weeks = max(1.0, len(uniq_dates_d[uniq_dates_d >= np.datetime64("2007-01-01", "D").astype(np.int64)]) / 5.0)
    print(f"Loaded {len(df_all):,} rows, {df_all['symbol'].nunique():,} symbols, {len(uniq_dates_d):,} exchange sessions in {time.time()-t_start:.1f}s", flush=True)

    syms = df_all["symbol"].to_numpy()
    bounds = np.flatnonzero(np.r_[True, syms[1:] != syms[:-1], True])
    tasks = [(str(syms[a]), df_all.iloc[a:b].copy(), panel_end, date_to_sess) for a, b in zip(bounds[:-1], bounds[1:]) if (b - a) >= 230]
    del df_all

    workers = max(1, min(os.cpu_count() or 4, 8))
    elig_parts, p52_parts, pvcpl_parts, pvcpr_parts, ptrng_parts, pihns_parts, ep_all, meta_all = [], [], [], [], [], [], [], []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for res in ex.map(_worker_symbol, tasks, chunksize=40):
            if not res:
                continue
            elig_parts.append(res["elig"])
            d52, dv_fl, dv_rs, dtr, dih = res["patterns"]
            if not d52.empty: p52_parts.append(d52)
            if not dv_fl.empty: pvcpl_parts.append(dv_fl)
            if not dv_rs.empty: pvcpr_parts.append(dv_rs)
            if not dtr.empty: ptrng_parts.append(dtr)
            if not dih.empty: pihns_parts.append(dih)
            if res["episodes"]: ep_all.extend(res["episodes"])
            meta_all.append(res["meta"])
    del tasks

    elig = pd.concat(elig_parts, ignore_index=True)
    del elig_parts
    p52 = pd.concat(p52_parts, ignore_index=True) if p52_parts else pd.DataFrame()
    pvcp_full_loose = pd.concat(pvcpl_parts, ignore_index=True) if pvcpl_parts else pd.DataFrame()
    pvcp_rec_strict = pd.concat(pvcpr_parts, ignore_index=True) if pvcpr_parts else pd.DataFrame()
    ptrng = pd.concat(ptrng_parts, ignore_index=True) if ptrng_parts else pd.DataFrame()
    pihns = pd.concat(pihns_parts, ignore_index=True) if pihns_parts else pd.DataFrame()
    ep_df = pd.DataFrame(ep_all)
    meta_df = pd.DataFrame(meta_all)

    # Strictly as-of PIT market cap join: match against LATEST `me < signal_date` (prev month-end)
    if MCAP_PATH.exists():
        mc = pd.read_parquet(MCAP_PATH)
        mc = mc[mc["pit"] == True][["symbol", "me", "mcap"]].copy()
        mc = mc.sort_values(["symbol", "me"])
        # Convert `me` (epoch days) -> signal month match strictly after `me`:
        # Since `me` is month-end (e.g. 2024-04-30), assigning it to the FOLLOWING calendar month `2024-05`
        # guarantees `me < every trading day in 2024-05`!
        me_dt = pd.to_datetime(mc["me"], unit="D")
        mc["avail_ym"] = (me_dt.dt.to_period("M") + 1).astype(str)
        mc = mc.drop_duplicates(["symbol", "avail_ym"], keep="last").rename(columns={"mcap": "pit_mcap_asof"})
        elig["avail_ym"] = pd.to_datetime(elig["date_d"], unit="D").dt.to_period("M").astype(str)
        elig = elig.merge(mc[["symbol", "avail_ym", "pit_mcap_asof"]], on=["symbol", "avail_ym"], how="left")
    else:
        elig["pit_mcap_asof"] = np.nan

    # Universe audit (ended symbols & CA events)
    ca_syms = set()
    if CA_PATH.exists():
        ca_df = pd.read_parquet(CA_PATH)
        if "symbol" in ca_df.columns:
            ca_syms = set(ca_df["symbol"].astype(str).str.upper().unique())
    ended_meta = meta_df[meta_df["ended_early"]]
    pd.DataFrame([{
        "symbols_processed": len(meta_df),
        "ended_before_panel_end_25d": int(len(ended_meta)),
        "ended_with_any_ca_record": int(ended_meta["sym"].str.upper().isin(ca_syms).sum()),
        "ended_without_ca_record": int((~ended_meta["sym"].str.upper().isin(ca_syms)).sum()),
        "elig_rows_1Cr": int(len(elig)),
        "elig_unfilled_rows_1Cr": int((~elig["exec_ok"]).sum()),
        "pit_mcap_asof_cov_pct_1Cr": float(elig["pit_mcap_asof"].notna().mean() * 100.0),
    }]).to_csv(OUT_DIR / "universe_audit_summary.csv", index=False)

    summary_rows, recall_rows, overlay_rows, watchlist_rows = [], [], [], []

    for tier_name, min_adt in TIERS.items():
        t_elig = elig[elig["adt50m"] >= min_adt].copy()
        if t_elig.empty:
            continue

        # Cross-sectional ranks computed strictly on bar-t eligible rows (independent of T+1 exec_ok!)
        ok_rs = t_elig["ret_1y"].notna() & (t_elig["hist_n"] >= 252)
        t_elig["rs_rank"] = np.nan
        t_elig.loc[ok_rs, "rs_rank"] = t_elig.loc[ok_rs].groupby("date_d")["ret_1y"].rank(pct=True) * 100.0

        ok_mom = t_elig["mom_6m"].notna() & (t_elig["hist_n"] >= 226)
        t_elig["mom_rank"] = np.nan
        t_elig.loc[ok_mom, "mom_rank"] = t_elig.loc[ok_mom].groupby("date_d")["mom_6m"].rank(pct=True) * 100.0

        ok_p6 = t_elig["prior_6m_ret"].notna()
        t_elig["mom_q"] = -1
        t_elig.loc[ok_p6, "mom_q"] = np.floor(t_elig.loc[ok_p6].groupby("date_d")["prior_6m_ret"].rank(pct=True) * 4.999).astype(int)

        t_elig["sig_mom"] = t_elig["mom_tech_ok"] & (t_elig["mom_rank"] >= 80.0)
        t_elig["sig_min"] = t_elig["min_tech_ok"] & (t_elig["rs_rank"] >= 70.0)

        # Uncensored executable base averages per (date_d, mom_q)
        exec_mask = t_elig["exec_ok"]
        t_elig["hit_3x_756d_num"] = np.where(exec_mask & (~t_elig["cens_756d"]), (t_elig["max_trail5_756d"] >= 3.0).astype(float), np.nan)
        t_elig["ret_252d_num"] = np.where(exec_mask & (~t_elig["cens_252d"]), t_elig["ret_252d"].astype(float), np.nan)
        grp_dm = t_elig[t_elig["mom_q"] >= 0].groupby(["date_d", "mom_q"]).agg(
            base_ret_252d=("ret_252d_num", "mean"),
            base_hit_3x_756d=("hit_3x_756d_num", "mean"),
        ).reset_index()
        t_elig = t_elig.merge(grp_dm, on=["date_d", "mom_q"], how="left")

        elig_252 = t_elig[t_elig["hist_n"] >= 252]

        def _prep_raw_pat(pat_tbl: pd.DataFrame, sname: str, extra_cols: List[str] = [], minervini_only: bool = False, dedup: bool = True) -> pd.DataFrame:
            if pat_tbl.empty:
                return pd.DataFrame()
            cols_keep = ["symbol", "date_d", "pivot_resistance", "breakout_vol_ratio",
                         "retest_10d", "retest_20d", "fail_5pct_20d", "fail_10pct_20d", "fail_10pct_no_rec_63d"] + extra_cols
            merged = pat_tbl[[c for c in cols_keep if c in pat_tbl.columns]].merge(elig_252, on=["symbol", "date_d"], how="inner")
            if minervini_only and not merged.empty:
                merged = merged[merged["sig_min"]].copy()  # A.3 FIX: filter BEFORE deduplication!
            if merged.empty:
                return merged
            merged["strategy"] = sname
            merged["signal_date"] = pd.to_datetime(merged["date_d"], unit="D")
            return deduplicate_signals(merged, cooldown_bars=63, session_col="exch_sess") if dedup else merged

        def _prep_mom_sub(mask: pd.Series, sname: str) -> pd.DataFrame:
            sub = t_elig[mask].copy()
            if sub.empty:
                return sub
            sub["strategy"] = sname
            sub["signal_date"] = pd.to_datetime(sub["date_d"], unit="D")
            return deduplicate_signals(sub, cooldown_bars=63, session_col="exch_sess")

        # Main strategies (Phase 1A corrected + strict/loose/recent VCP)
        strat_dfs: Dict[str, pd.DataFrame] = {
            "MOM_SIMPLE": _prep_mom_sub(t_elig["sig_mom"], "MOM_SIMPLE"),
            "MINERVINI_S2": _prep_mom_sub(t_elig["sig_min"], "MINERVINI_S2"),
            "BREAKOUT_52WH": _prep_raw_pat(p52, "BREAKOUT_52WH"),
            "VCP_LOOSE_FULL": _prep_raw_pat(pvcp_full_loose, "VCP_LOOSE_FULL", ["is_progressive"]),
            "VCP_STRICT_FULL": _prep_raw_pat(pvcp_full_loose[pvcp_full_loose["is_progressive"]] if not pvcp_full_loose.empty else pd.DataFrame(), "VCP_STRICT_FULL"),
            "VCP_RECENT_STRICT": _prep_raw_pat(pvcp_rec_strict, "VCP_RECENT_STRICT"),
            "MINERVINI_PLUS_VCP_LOOSE": _prep_raw_pat(pvcp_full_loose, "MINERVINI_PLUS_VCP_LOOSE", minervini_only=True),
            "MINERVINI_PLUS_VCP_STRICT": _prep_raw_pat(pvcp_full_loose[pvcp_full_loose["is_progressive"]] if not pvcp_full_loose.empty else pd.DataFrame(), "MINERVINI_PLUS_VCP_STRICT", minervini_only=True),
            "MINERVINI_PLUS_VCP_RECENT": _prep_raw_pat(pvcp_rec_strict, "MINERVINI_PLUS_VCP_RECENT", minervini_only=True),
            "TRIANGLE_STANDALONE": _prep_raw_pat(ptrng, "TRIANGLE_STANDALONE"),
            "MINERVINI_PLUS_TRIANGLE": _prep_raw_pat(ptrng, "MINERVINI_PLUS_TRIANGLE", minervini_only=True),
            "IHNS_STANDALONE": _prep_raw_pat(pihns, "IHNS_STANDALONE"),
        }

        # Section C: M00-M07 Narrow Momentum Overlays (exact filter BEFORE deduplication!)
        m_vcp_strict_raw = pvcp_full_loose[pvcp_full_loose["is_progressive"]][["symbol", "date_d"]] if not pvcp_full_loose.empty else pd.DataFrame(columns=["symbol", "date_d"])
        m_vcp_recent_raw = pvcp_rec_strict[["symbol", "date_d"]] if not pvcp_rec_strict.empty else pd.DataFrame(columns=["symbol", "date_d"])
        t_elig_idx = pd.MultiIndex.from_frame(t_elig[["symbol", "date_d"]])
        is_m_vcp_strict = t_elig_idx.isin(pd.MultiIndex.from_frame(m_vcp_strict_raw)) if len(m_vcp_strict_raw) else pd.Series(False, index=t_elig.index)
        is_m_vcp_recent = t_elig_idx.isin(pd.MultiIndex.from_frame(m_vcp_recent_raw)) if len(m_vcp_recent_raw) else pd.Series(False, index=t_elig.index)

        overlay_dfs: Dict[str, pd.DataFrame] = {
            "M00_MOM_SIMPLE": strat_dfs["MOM_SIMPLE"],
            "M01_MOM_VOL_SURGE_1_5X": _prep_mom_sub(t_elig["sig_mom"] & (t_elig["vol_surge_ratio"] >= 1.5), "M01_MOM_VOL_SURGE_1_5X"),
            "M02_MOM_VOL_DRYUP_LT0_75": _prep_mom_sub(t_elig["sig_mom"] & (t_elig["vol_dryup_pre"] < 0.75), "M02_MOM_VOL_DRYUP_LT0_75"),
            "M03_MOM_ATR_COMP_LT0_80": _prep_mom_sub(t_elig["sig_mom"] & (t_elig["atr_comp_pre"] < 0.80), "M03_MOM_ATR_COMP_LT0_80"),
            "M04_MOM_DRYUP_THEN_SURGE": _prep_mom_sub(t_elig["sig_mom"] & (t_elig["vol_dryup_pre"] < 0.75) & (t_elig["vol_surge_ratio"] >= 1.5), "M04_MOM_DRYUP_THEN_SURGE"),
            "M05_MOM_RANGE_COMP_LT0_55": _prep_mom_sub(t_elig["sig_mom"] & (t_elig["range_comp_pre"] < 0.55), "M05_MOM_RANGE_COMP_LT0_55"),
            "M06_MOM_STRICT_VCP": _prep_mom_sub(t_elig["sig_mom"] & is_m_vcp_strict, "M06_MOM_STRICT_VCP"),
            "M07_MOM_RECENT_VCP": _prep_mom_sub(t_elig["sig_mom"] & is_m_vcp_recent, "M07_MOM_RECENT_VCP"),
        }

        eval_windows = {"ALL_2007_2026": ("2007-01-01", "2026-10-30"), **PERIODS}
        for p_name, (p0, p1) in eval_windows.items():
            d0 = int(pd.Timestamp(p0).to_datetime64().astype("datetime64[D]").astype(np.int64))
            d1 = int(pd.Timestamp(p1).to_datetime64().astype("datetime64[D]").astype(np.int64))
            ep_win = ep_df[(ep_df["adt50m"] >= min_adt) & (ep_df["base_day"] >= d0) & (ep_df["base_day"] <= d1)] if not ep_df.empty else pd.DataFrame()

            t_win = t_elig[(t_elig["date_d"] >= d0) & (t_elig["date_d"] <= d1)]
            rand_win = t_win[t_win["bar_idx"] % 63 == 0].copy()
            summary_rows.append(summarize_v2(rand_win, "RANDOM_ELIGIBLE_63D", tier_name, p_name, compute_boot=False))

            for sname, sdf in strat_dfs.items():
                sub = sdf[(sdf["date_d"] >= d0) & (sdf["date_d"] <= d1)] if not sdf.empty else pd.DataFrame()
                summary_rows.append(summarize_v2(sub, sname, tier_name, p_name, compute_boot=(p_name == "ALL_2007_2026")))
                rc = evaluate_recall(sub, ep_win, tier_name, p_name, sname)
                if rc:
                    recall_rows.append(rc)

            # Evaluate M00-M07 directly against M00 baseline in this (tier, period)
            m0_sub = overlay_dfs["M00_MOM_SIMPLE"]
            m0_win = m0_sub[(m0_sub["date_d"] >= d0) & (m0_sub["date_d"] <= d1)] if not m0_sub.empty else pd.DataFrame()
            m0_sum = summarize_v2(m0_win, "M00_MOM_SIMPLE", tier_name, p_name, compute_boot=(p_name == "ALL_2007_2026"))
            m0_ret = m0_sum.get("mean_252d_pct")
            m0_h3 = m0_sum.get("hit_3x_trail5_756d_pct")
            for oname, odf in overlay_dfs.items():
                osub = odf[(odf["date_d"] >= d0) & (odf["date_d"] <= d1)] if not odf.empty else pd.DataFrame()
                osum = summarize_v2(osub, oname, tier_name, p_name, mom0_mean_252d=m0_ret, mom0_hit3_756d=m0_h3, compute_boot=(p_name == "ALL_2007_2026"))
                orc = evaluate_recall(osub, ep_win, tier_name, p_name, oname)
                if orc:
                    osum["recall_30pct"] = orc["recall_within_30pct_base"]
                    osum["recall_20pct"] = orc["recall_within_20pct_base"]
                overlay_rows.append(osum)

        # Section D: Early Watchlist Study (Triangle alerts -> causal confirmation within W=20 or 40 sessions)
        tr_raw = _prep_raw_pat(ptrng, "TRIANGLE_ALERT", dedup=False)
        if not tr_raw.empty and tier_name in ("3Cr", "10Cr"):
            tr_dedup_alerts = deduplicate_signals(tr_raw, cooldown_bars=63, session_col="exch_sess")
            ep_all_tier = ep_df[ep_df["adt50m"] >= min_adt] if not ep_df.empty else pd.DataFrame()
            conf_mom_idx = t_elig[t_elig["sig_mom"]].copy()
            conf_volrs_idx = t_elig[(t_elig["vol_surge_ratio"] >= 1.5) & (t_elig["rs_rank"] >= 70.0)].copy()

            for conf_name, conf_pool in [("CONF_MOM", conf_mom_idx), ("CONF_VOL15_RS70", conf_volrs_idx)]:
                for W in (20, 40):
                    # Join triangle alerts to confirming bars of same symbol within [s0, s0 + W]
                    m_w = tr_dedup_alerts[["symbol", "exch_sess"]].rename(columns={"exch_sess": "alert_sess"}).merge(
                        conf_pool, on="symbol", how="inner"
                    )
                    m_w = m_w[(m_w["exch_sess"] >= m_w["alert_sess"]) & (m_w["exch_sess"] <= m_w["alert_sess"] + W)].copy()
                    first_conf = m_w.sort_values(["symbol", "alert_sess", "exch_sess"]).drop_duplicates(["symbol", "alert_sess"])
                    lead_med = float((first_conf["exch_sess"] - first_conf["alert_sess"]).median()) if not first_conf.empty else np.nan
                    first_conf["strategy"] = f"WL_TRNG_{conf_name}_W{W}"
                    first_conf["signal_date"] = pd.to_datetime(first_conf["date_d"], unit="D")
                    ded_conf = deduplicate_signals(first_conf, cooldown_bars=63, session_col="exch_sess")
                    wsum = summarize_v2(ded_conf, f"WL_TRNG_{conf_name}_W{W}", tier_name, "ALL_2007_2026", compute_boot=True)
                    wrc = evaluate_recall(ded_conf, ep_all_tier, tier_name, "ALL_2007_2026", f"WL_TRNG_{conf_name}_W{W}")
                    watchlist_rows.append({
                        "tier": tier_name,
                        "watchlist": f"TRIANGLE + {conf_name} (W={W})",
                        "unique_alerts": len(tr_dedup_alerts),
                        "alerts_per_week": len(tr_dedup_alerts) / total_weeks,
                        "confirmed_alerts": len(first_conf),
                        "conversion_pct": len(first_conf) / max(len(tr_dedup_alerts), 1) * 100.0,
                        "false_alert_pct": (1.0 - len(first_conf) / max(len(tr_dedup_alerts), 1)) * 100.0,
                        "med_lead_sessions": lead_med,
                        "dedup_trades_exec": wsum["signals_exec"],
                        "mean_252d_pct": wsum.get("mean_252d_pct"),
                        "hit_3x_trail5_756d_pct": wsum.get("hit_3x_trail5_756d_pct"),
                        "lift_3x_756d_pp": wsum.get("lift_3x_756d_pp"),
                        "recall_20pct_base": wrc.get("recall_within_20pct_base"),
                        "recall_30pct_base": wrc.get("recall_within_30pct_base"),
                    })
            # Compare against MOM_SIMPLE watchlist directly
            mom_all = strat_dfs["MOM_SIMPLE"]
            mom_sum_w = summarize_v2(mom_all, "MOM_SIMPLE", tier_name, "ALL_2007_2026", compute_boot=False)
            mom_rc_w = evaluate_recall(mom_all, ep_all_tier, tier_name, "ALL_2007_2026", "MOM_SIMPLE")
            watchlist_rows.append({
                "tier": tier_name,
                "watchlist": "BASELINE: MOM_SIMPLE",
                "unique_alerts": len(mom_all),
                "alerts_per_week": len(mom_all) / total_weeks,
                "confirmed_alerts": len(mom_all),
                "conversion_pct": 100.0,
                "false_alert_pct": 0.0,
                "med_lead_sessions": 0.0,
                "dedup_trades_exec": mom_sum_w["signals_exec"],
                "mean_252d_pct": mom_sum_w.get("mean_252d_pct"),
                "hit_3x_trail5_756d_pct": mom_sum_w.get("hit_3x_trail5_756d_pct"),
                "lift_3x_756d_pp": mom_sum_w.get("lift_3x_756d_pp"),
                "recall_20pct_base": mom_rc_w.get("recall_within_20pct_base"),
                "recall_30pct_base": mom_rc_w.get("recall_within_30pct_base"),
            })

        print(f"Completed tier {tier_name} in {time.time()-t_start:.1f}s elapsed", flush=True)

    sum_df = pd.DataFrame(summary_rows)
    if "lift_3x_blk_p" in sum_df.columns:
        mask_all = sum_df["period"] == "ALL_2007_2026"
        sum_df.loc[mask_all, "lift_3x_bh_q"] = benjamini_hochberg(sum_df.loc[mask_all, "lift_3x_blk_p"].to_numpy())
        sum_df.loc[mask_all, "lift_252d_bh_q"] = benjamini_hochberg(sum_df.loc[mask_all, "lift_252d_blk_p"].to_numpy())

    ov_df = pd.DataFrame(overlay_rows)
    if "lift_3x_blk_p" in ov_df.columns:
        mask_all = ov_df["period"] == "ALL_2007_2026"
        ov_df.loc[mask_all, "lift_3x_bh_q"] = benjamini_hochberg(ov_df.loc[mask_all, "lift_3x_blk_p"].to_numpy())
        ov_df.loc[mask_all, "lift_252d_bh_q"] = benjamini_hochberg(ov_df.loc[mask_all, "lift_252d_blk_p"].to_numpy())

    sum_df.to_csv(OUT_DIR / "event_study_summary_v2.csv", index=False)
    pd.DataFrame(recall_rows).to_csv(OUT_DIR / "multibagger_recall_precision_v2.csv", index=False)
    ov_df.to_csv(OUT_DIR / "momentum_feature_overlays.csv", index=False)
    pd.DataFrame(watchlist_rows).to_csv(OUT_DIR / "early_watchlist_study.csv", index=False)

    # Save strict vs loose VCP comparison slice cleanly
    vcp_cmp = sum_df[sum_df["strategy"].isin([
        "VCP_LOOSE_FULL", "VCP_STRICT_FULL", "VCP_RECENT_STRICT",
        "MINERVINI_PLUS_VCP_LOOSE", "MINERVINI_PLUS_VCP_STRICT", "MINERVINI_PLUS_VCP_RECENT",
    ])]
    vcp_cmp.to_csv(OUT_DIR / "strict_vs_loose_vcp_comparison.csv", index=False)

    # Side-by-side comparison against original Phase 1A CSV (Section B)
    orig_csv = ORIG_OUT_DIR / "event_study_summary.csv"
    if orig_csv.exists():
        orig = pd.read_csv(orig_csv)
        map_names = {
            "VCP_STANDALONE": "VCP_LOOSE_FULL",
            "MINERVINI_PLUS_VCP": "MINERVINI_PLUS_VCP_LOOSE",
        }
        orig["strategy_cmp"] = orig["strategy"].replace(map_names)
        v2_cmp = sum_df[sum_df["period"] == "ALL_2007_2026"].copy()
        orig_a = orig[orig["period"] == "ALL_2007_2026"]
        merged_cmp = orig_a.merge(
            v2_cmp, left_on=["tier", "strategy_cmp"], right_on=["tier", "strategy"],
            how="inner", suffixes=("_orig", "_v2")
        )
        keep_cmp = [c for c in [
            "tier", "strategy_orig", "strategy_v2",
            "signals", "signals_total", "signals_exec", "signals_unfilled",
            "mean_252d_pct_orig", "mean_252d_pct_v2",
            "hit_3x_756d_pct", "hit_3x_trail5_756d_pct", "hit_3x_raw_756d_pct",
            "lift_hit_3x_756d_pp", "lift_3x_756d_pp",
        ] if c in merged_cmp.columns]
        merged_cmp[keep_cmp].to_csv(OUT_DIR / "original_vs_corrected_comparison.csv", index=False)

    print(f"\nALL PHASE 1A.1 ARTIFACTS WRITTEN TO {OUT_DIR} in {time.time()-t_start:.1f}s.", flush=True)


if __name__ == "__main__":
    main()
