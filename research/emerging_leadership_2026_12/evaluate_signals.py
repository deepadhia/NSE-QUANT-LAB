"""Phase 3-4 Signal Quality, Mechanism Controls, Equal-Budget Fairness, and Rank Overlay Evaluator.

Reuses canonical outcome/bootstrap infrastructure from `research/technical_patterns_2026_12/universe_and_outcomes.py`
and production strategy classes directly (`TrendMomentumPITStrategy`, `MinerviniStrategy`). Zero production files modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
TP_DIR = Path(__file__).resolve().parents[1] / "technical_patterns_2026_12"
for p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(TP_DIR), str(Path(__file__).resolve().parent)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from universe_and_outcomes import (
    benjamini_hochberg,
    cluster_bootstrap_ci,
    compute_vectorized_outcomes_for_symbol,
)
from research.eval_v2.selection import evaluate_weekly_capped_suite_v2
from features import (
    ARM_NAMES,
    MinerviniRankOverlayStrategy,
    TrendMomentumRankOverlayStrategy,
    compute_cross_sectional_features,
    compute_symbol_base_features,
    detect_arm_signals,
)

HORIZONS: Tuple[int, ...] = (5, 10, 20, 40, 60, 126, 252, 504)
SHORT_HORIZONS: Tuple[int, ...] = (5, 10, 20, 40, 60)
LONG_HORIZONS: Tuple[int, ...] = (126, 252, 504)
DEFAULT_WARMUP_START = "2020-06-01"
DEFAULT_START = "2022-01-01"
DEFAULT_END = "2026-10-30"
V2_PANEL = REPO_ROOT / "external" / "nse_archive" / "clean_panel_execution_v2.parquet"
OUT_DIR = REPO_ROOT / "results" / "research" / "emerging_leadership_2026_12"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def load_benchmark_close() -> pd.Series:
    """Load ^CRSLDX raw benchmark close series from MongoDB stock_scanner.benchmark_ohlcv (fails loudly)."""
    from pymongo import MongoClient

    col = MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=3000)["stock_scanner"]["benchmark_ohlcv"]
    b = pd.DataFrame(list(col.find({"symbol": "^CRSLDX"}, {"_id": 0, "date": 1, "close": 1})))
    if b.empty:
        raise RuntimeError("Benchmark ^CRSLDX missing from MongoDB stock_scanner.benchmark_ohlcv")
    b["date"] = pd.to_datetime(b["date"])
    return b.drop_duplicates("date", keep="last").sort_values("date").set_index("date")["close"].astype(float)


def load_regime_series(bench_close: Optional[pd.Series] = None) -> pd.Series:
    b = load_benchmark_close() if bench_close is None else bench_close
    sma200 = b.rolling(200, min_periods=200).mean()
    return (b >= sma200).rename("regime_on")


def _compute_barrier_and_time_for_symbol(
    closes: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    fill_arr: np.ndarray,
    exec_ok: np.ndarray,
    horizons: Sequence[int],
    cens_map: Dict[int, np.ndarray],
) -> Dict[str, np.ndarray]:
    """Causal short-term closing attainment (+5/10/20%), high MFE, ambiguity-safe up-before-down,
    and sessions to +10% inside 60d."""
    n = len(closes)
    out: Dict[str, np.ndarray] = {}

    for H in SHORT_HORIZONS:
        if H not in horizons:
            continue
        tag = f"{H}d"
        mfe_h = np.full(n, np.nan, dtype=np.float32)
        mc_h = np.full(n, np.nan, dtype=np.float32)
        fwd_high = pd.Series(highs[::-1]).rolling(H + 1, min_periods=1).max().to_numpy()[::-1] if n else np.array([])
        fwd_close = pd.Series(closes[::-1]).rolling(H + 1, min_periods=1).max().to_numpy()[::-1] if n else np.array([])
        cens = cens_map[H]
        valid_i = np.flatnonzero((~cens) & exec_ok & (np.arange(n) + 1 < n))
        if len(valid_i):
            f = fill_arr[valid_i]
            mfe_h[valid_i] = fwd_high[valid_i + 1] / f - 1.0
            mc_h[valid_i] = fwd_close[valid_i + 1] / f - 1.0
        out[f"mfe_high_{tag}"] = mfe_h
        out[f"up5_{tag}"] = np.where(np.isfinite(mc_h), (mc_h >= 0.05).astype(float), np.nan)
        out[f"up10_{tag}"] = np.where(np.isfinite(mc_h), (mc_h >= 0.10).astype(float), np.nan)
        out[f"up20_{tag}"] = np.where(np.isfinite(mc_h), (mc_h >= 0.20).astype(float), np.nan)

    # Ambiguity-safe barriers: closing upside vs intraday low downside (same-bar tie -> conservative False)
    specs = (("up5_dn5_20d", 20, 1.05, 0.95), ("up10_dn5_60d", 60, 1.10, 0.95), ("up20_dn10_60d", 60, 1.20, 0.90))
    for col_name, H, up_m, dn_m in specs:
        arr = np.full(n, np.nan, dtype=np.float32)
        if H in cens_map:
            valid_i = np.flatnonzero((~cens_map[H]) & exec_ok & (np.arange(n) + 1 + H < n))
            for idx in valid_i:
                f = fill_arr[idx]
                j0, j1 = idx + 1, min(n, idx + 2 + H)
                up_hits = np.flatnonzero(closes[j0:j1] >= f * up_m)
                dn_hits = np.flatnonzero(lows[j0:j1] <= f * dn_m)
                if len(up_hits) == 0:
                    arr[idx] = 0.0
                elif len(dn_hits) == 0:
                    arr[idx] = 1.0
                else:
                    # Conservative daily ordering: strict inequality up < dn required
                    arr[idx] = 1.0 if int(up_hits[0]) < int(dn_hits[0]) else 0.0
        out[col_name] = arr

    # Time to +10% close within 60d (among hits)
    t10 = np.full(n, np.nan, dtype=np.float32)
    if 60 in cens_map:
        valid_i = np.flatnonzero((~cens_map[60]) & exec_ok & (np.arange(n) + 1 < n))
        for idx in valid_i:
            j0 = idx + 1
            j1 = min(n, idx + 62)
            hits = np.flatnonzero(closes[j0:j1] >= fill_arr[idx] * 1.10)
            if len(hits):
                t10[idx] = float(hits[0])
    out["time_to_10pct_60d"] = t10
    return out


def attach_outcomes_to_panel(
    panel_df: pd.DataFrame,
    horizons: Sequence[int] = HORIZONS,
    slippage_pct: float = 0.002,
    panel_end_date: Optional[pd.Timestamp] = None,
) -> pd.DataFrame:
    """Attach canonical forward outcomes per symbol and quarantine forward holds crossing unverified
    corporate-action transitions cleanly WITHOUT altering historical signal generation."""
    if panel_df.empty:
        return pd.DataFrame()
    p_end = pd.Timestamp(panel_end_date) if panel_end_date is not None else pd.to_datetime(panel_df["date"]).max()

    enriched_parts: List[pd.DataFrame] = []
    for sym, grp in panel_df.groupby("symbol", sort=False):
        g = grp.sort_values("date").reset_index(drop=True)
        vec = compute_vectorized_outcomes_for_symbol(
            g, horizons=horizons, slippage_pct=slippage_pct, panel_end_date=p_end
        )
        n = len(g)
        rec_dict: Dict[str, Any] = {
            "symbol": np.full(n, str(sym), dtype=object),
            "date": pd.to_datetime(g["date"]).to_numpy(),
            "exec_ok": vec["exec_ok"],
            "ended_early": vec["ended_early"],
        }

        if "price_adjustment_factor" in g.columns and "share_action_verified" in g.columns:
            af = g["price_adjustment_factor"].to_numpy(float)
            sav = g["share_action_verified"].fillna(False).to_numpy(bool)
            unver = np.zeros(n, dtype=bool)
            if n >= 2:
                tr = np.isfinite(af[1:]) & np.isfinite(af[:-1]) & (af[:-1] > 0) & (np.abs(af[1:] / af[:-1] - 1.0) > 1e-6)
                unver[1:] = tr & (~sav[1:])
        else:
            unver = np.zeros(n, dtype=bool)
        pref_unver = np.concatenate([[0], np.cumsum(unver.astype(np.int32))])

        cens_map: Dict[int, np.ndarray] = {}
        for H in horizons:
            tag = f"{H}d"
            cross_unver = np.zeros(n, dtype=bool)
            if pref_unver[-1] > 0:
                hi_idx = np.minimum(n - 1, np.arange(n) + 1 + H)
                lo_idx = np.minimum(n - 1, np.arange(n) + 1)
                cross_unver = (pref_unver[hi_idx + 1] - pref_unver[lo_idx]) > 0
            cens = vec[f"cens_{tag}"].copy() | cross_unver
            cens_map[H] = cens

            rec_dict[f"cens_{tag}"] = cens
            rec_dict[f"ended_{tag}"] = vec[f"ended_{tag}"].copy()
            rec_dict[f"unver_fwd_{tag}"] = cross_unver
            rec_dict[f"ret_{tag}"] = np.where(~cens, vec[f"ret_{tag}"].astype(np.float64), np.nan)
            rec_dict[f"ret_wo_{tag}"] = np.where(~cens, vec[f"ret_wo_{tag}"].astype(np.float64), np.nan)
            rec_dict[f"mae_{tag}"] = np.where(~cens, vec[f"mae_{tag}"].astype(np.float64), np.nan)
            mt5 = vec[f"max_trail5_{tag}"].astype(np.float64)
            mraw = vec[f"max_raw_{tag}"].astype(np.float64)
            rec_dict[f"hit_2x_{tag}"] = np.where(~cens, (mt5 >= 2.0).astype(float), np.nan)
            rec_dict[f"hit_3x_{tag}"] = np.where(~cens, (mt5 >= 3.0).astype(float), np.nan)
            rec_dict[f"hit_5x_{tag}"] = np.where(~cens, (mt5 >= 5.0).astype(float), np.nan)
            rec_dict[f"hit_2x_raw_{tag}"] = np.where(~cens, (mraw >= 2.0).astype(float), np.nan)

        short_extra = _compute_barrier_and_time_for_symbol(
            g["close"].to_numpy(float),
            g["high"].to_numpy(float),
            g["low"].to_numpy(float),
            vec["entry_fill"],
            vec["exec_ok"],
            horizons,
            cens_map,
        )
        rec_dict.update(short_extra)
        enriched_parts.append(pd.DataFrame(rec_dict))

    return pd.concat(enriched_parts, ignore_index=True)


def conservative_two_cluster_ci(
    values: np.ndarray,
    symbols: np.ndarray,
    months: np.ndarray,
    n_boot: int = 1000,
    seed: int = 42,
) -> Tuple[float, float, float]:
    """Return worst-case CI `[min(lo_sym, lo_mo), max(hi_sym, hi_mo)]` and `max(p_sym, p_mo)`."""
    lo_s, hi_s, p_s = cluster_bootstrap_ci(values, symbols, n_boot=n_boot, seed=seed)
    lo_m, hi_m, p_m = cluster_bootstrap_ci(values, months, n_boot=n_boot, seed=seed + 1)
    if not (np.isfinite(p_s) and np.isfinite(p_m)):
        return (np.nan, np.nan, np.nan)
    return (float(min(lo_s, lo_m)), float(max(hi_s, hi_m)), float(max(p_s, p_m)))


def matched_control_spread(
    sig_df: pd.DataFrame,
    elig_outcomes_df: pd.DataFrame,
    strata_col: str,
    horizon: int,
    seed: int = 42,
) -> Dict[str, Any]:
    """Strict exact (`signal_month`, `strata_col`) matched control comparison WITHOUT fallback.

    Reports exact coverage, unique controls, and max single-control reuse.
    """
    ret_col = f"ret_{horizon}d"
    ret_wo_col = f"ret_wo_{horizon}d"
    if sig_df.empty or elig_outcomes_df.empty:
        return {"total_mature": 0, "matched_n": 0, "unmatched_n": 0, "coverage_pct": 0.0, "unique_controls": 0, "max_control_reuse": 0}

    tr_cols = ["symbol", "signal_date", strata_col, ret_col, ret_wo_col]
    tr = sig_df.loc[sig_df[ret_col].notna() & sig_df[strata_col].notna(), tr_cols].copy()
    if tr.empty:
        return {"total_mature": 0, "matched_n": 0, "unmatched_n": 0, "coverage_pct": 0.0, "unique_controls": 0, "max_control_reuse": 0}
    tr["ym"] = pd.to_datetime(tr["signal_date"]).dt.to_period("M").astype(str)

    ctrl_cols = ["symbol", "date", strata_col, ret_col, ret_wo_col]
    ctrl = elig_outcomes_df.loc[elig_outcomes_df[ret_col].notna() & elig_outcomes_df[strata_col].notna(), ctrl_cols].copy()
    ctrl["ym"] = pd.to_datetime(ctrl["date"]).dt.to_period("M").astype(str)

    rng = np.random.default_rng(seed)
    tr_syms_per_ym = tr.groupby("ym")["symbol"].apply(set).to_dict()

    ctrl_pools: Dict[Tuple[str, Any], Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
    for (ym, st), g in ctrl.groupby(["ym", strata_col]):
        excl = tr_syms_per_ym.get(ym, set())
        clean = g[~g["symbol"].isin(excl)]
        if not clean.empty:
            ctrl_pools[(ym, st)] = (
                clean[ret_col].to_numpy(float),
                clean[ret_wo_col].to_numpy(float),
                (clean["symbol"].astype(str) + "|" + pd.to_datetime(clean["date"]).dt.strftime("%Y-%m-%d")).to_numpy(),
            )

    diffs_last_parts, diffs_wo_parts, syms_parts, months_parts, used_ctrls_parts = [], [], [], [], []
    unmatched = 0
    for (ym, st), grp in tr.groupby(["ym", strata_col], sort=True):
        pool = ctrl_pools.get((ym, st))
        if pool is None:
            unmatched += len(grp)
            continue
        c_ret, c_wo, c_ids = pool
        idx_picks = rng.integers(0, len(c_ret), size=len(grp))
        diffs_last_parts.append(grp[ret_col].to_numpy(float) - c_ret[idx_picks])
        diffs_wo_parts.append(grp[ret_wo_col].to_numpy(float) - c_wo[idx_picks])
        syms_parts.append(grp["symbol"].astype(str).to_numpy())
        months_parts.append(np.full(len(grp), str(ym), dtype=object))
        used_ctrls_parts.append(c_ids[idx_picks])

    n_tot = len(tr)
    matched_n = n_tot - unmatched
    cov = 100.0 * matched_n / n_tot if n_tot else 0.0
    if matched_n == 0:
        return {"total_mature": n_tot, "matched_n": 0, "unmatched_n": unmatched, "coverage_pct": 0.0,
                "spread_mean_pct": np.nan, "spread_wo_mean_pct": np.nan, "ci_lo_pct": np.nan,
                "ci_hi_pct": np.nan, "p_val": np.nan, "unique_controls": 0, "max_control_reuse": 0}
    used_flat = np.concatenate(used_ctrls_parts)
    reuse_counts = Counter(used_flat.tolist())
    max_reuse = max(reuse_counts.values()) if reuse_counts else 0
    if matched_n < 5:
        return {
            "total_mature": n_tot, "matched_n": matched_n, "unmatched_n": unmatched,
            "coverage_pct": round(cov, 2), "spread_mean_pct": np.nan, "spread_wo_mean_pct": np.nan,
            "ci_lo_pct": np.nan, "ci_hi_pct": np.nan, "p_val": np.nan,
            "unique_controls": len(reuse_counts), "max_control_reuse": int(max_reuse),
        }

    arr = np.concatenate(diffs_last_parts) * 100.0
    arr_wo = np.concatenate(diffs_wo_parts) * 100.0
    syms_arr = np.concatenate(syms_parts)
    months_arr = np.concatenate(months_parts)
    lo, hi, pv = conservative_two_cluster_ci(arr, syms_arr, months_arr, n_boot=1000, seed=seed)
    return {
        "total_mature": n_tot,
        "matched_n": matched_n,
        "unmatched_n": unmatched,
        "coverage_pct": round(cov, 2),
        "spread_mean_pct": round(float(np.mean(arr)), 3),
        "spread_wo_mean_pct": round(float(np.mean(arr_wo)), 3),
        "ci_lo_pct": round(lo, 3) if np.isfinite(lo) else np.nan,
        "ci_hi_pct": round(hi, 3) if np.isfinite(hi) else np.nan,
        "p_val": round(pv, 4) if np.isfinite(pv) else np.nan,
        "unique_controls": len(reuse_counts),
        "max_control_reuse": int(max_reuse),
    }


def summarize_signal_arms(
    sig_out: pd.DataFrame,
    elig_out: pd.DataFrame,
    min_adt: float,
    regime_filter: str = "ALL",
    horizons: Sequence[int] = HORIZONS,
) -> pd.DataFrame:
    """Aggregate short- and long-term signal quality metrics with BH FDR and integrity stats."""
    tier_tag = ">=10Cr" if min_adt >= 1.0e8 else ">=3Cr"
    base_pool = elig_out.copy()
    sig_pool = sig_out.copy()
    if regime_filter == "REGIME_ON":
        sig_pool = sig_pool[sig_pool["regime_on"] == True].copy()
        base_pool = base_pool[base_pool["regime_on"] == True].copy()
    elif regime_filter == "REGIME_OFF":
        sig_pool = sig_pool[sig_pool["regime_on"] == False].copy()
        base_pool = base_pool[base_pool["regime_on"] == False].copy()

    rows: List[Dict[str, Any]] = []
    for arm in ARM_NAMES:
        s_arm = sig_pool[sig_pool["strategy"] == arm]
        for H in horizons:
            r_col, wo_col, c_col, e_col = f"ret_{H}d", f"ret_wo_{H}d", f"cens_{H}d", f"ended_{H}d"
            unver_col, mae_col = f"unver_fwd_{H}d", f"mae_{H}d"
            mature = s_arm[s_arm[r_col].notna()].copy()
            date_bm = base_pool[base_pool[r_col].notna()].groupby("date")[r_col].mean()
            mature["excess"] = mature[r_col] - mature["signal_date"].map(date_bm)
            mature = mature[mature["excess"].notna()].copy()

            n_tot = len(s_arm)
            n_exec_rej = int((~s_arm["exec_ok"]).sum()) if "exec_ok" in s_arm.columns else 0
            n_unver = int(s_arm[unver_col].sum()) if unver_col in s_arm.columns else 0
            n_cens = int(s_arm[c_col].sum()) if c_col in s_arm.columns else 0
            n_mat = len(mature)
            n_end = int(mature[e_col].sum()) if e_col in mature.columns else 0
            n_months = int(pd.to_datetime(mature["signal_date"]).dt.to_period("M").nunique()) if n_mat else 0
            date_counts = mature["signal_date"].value_counts() if n_mat else pd.Series(dtype=int)
            top1_pct = round(float(date_counts.iloc[0] / n_mat * 100.0), 2) if n_mat else 0.0
            top5_pct = round(float(date_counts.iloc[:5].sum() / n_mat * 100.0), 2) if n_mat else 0.0

            if n_mat >= 5:
                exc_pct = mature["excess"].to_numpy(float) * 100.0
                syms = mature["symbol"].astype(str).to_numpy()
                months = pd.to_datetime(mature["signal_date"]).dt.to_period("M").astype(str).to_numpy()
                ci_lo, ci_hi, pval = conservative_two_cluster_ci(exc_pct, syms, months, n_boot=1000, seed=42)
            else:
                ci_lo, ci_hi, pval = (np.nan, np.nan, np.nan)

            rec: Dict[str, Any] = {
                "tier": tier_tag,
                "regime": regime_filter,
                "arm": arm,
                "horizon_d": H,
                "signals_total": n_tot,
                "exec_rejected_n": n_exec_rej,
                "unver_fwd_excl_n": n_unver,
                "censored_n": n_cens,
                "mature_n": n_mat,
                "unique_issuers": int(mature["symbol"].nunique()) if n_mat else 0,
                "unique_dates": int(len(date_counts)),
                "distinct_months": n_months,
                "top1_date_pct": top1_pct,
                "top5_date_pct": top5_pct,
                "ended_mid_n": n_end,
                "mean_ret_pct": round(float(mature[r_col].mean() * 100.0), 3) if n_mat else np.nan,
                "mean_ret_wo_pct": round(float(mature[wo_col].mean() * 100.0), 3) if n_mat else np.nan,
                "median_ret_pct": round(float(mature[r_col].median() * 100.0), 3) if n_mat else np.nan,
                "p10_ret_pct": round(float(mature[r_col].quantile(0.10) * 100.0), 3) if n_mat else np.nan,
                "win_pct": round(float((mature[r_col] > 0).mean() * 100.0), 2) if n_mat else np.nan,
                "mean_mae_pct": round(float(mature[mae_col].mean() * 100.0), 2) if n_mat else np.nan,
                "excess_vs_samedate_pct": round(float(mature["excess"].mean() * 100.0), 3) if n_mat else np.nan,
                "ci_lo_pct": round(ci_lo, 3) if np.isfinite(ci_lo) else np.nan,
                "ci_hi_pct": round(ci_hi, 3) if np.isfinite(ci_hi) else np.nan,
                "p_val": round(pval, 4) if np.isfinite(pval) else np.nan,
            }
            if H in SHORT_HORIZONS:
                rec["mfe_high_pct"] = round(float(mature[f"mfe_high_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["up5_pct"] = round(float(mature[f"up5_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["up10_pct"] = round(float(mature[f"up10_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["up20_pct"] = round(float(mature[f"up20_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
            else:
                rec["hit_2x_pct"] = round(float(mature[f"hit_2x_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["hit_3x_pct"] = round(float(mature[f"hit_3x_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["hit_5x_pct"] = round(float(mature[f"hit_5x_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["hit_2x_raw_pct"] = round(float(mature[f"hit_2x_raw_{H}d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["med_ext_sma200_pct"] = round(float(mature["ext_sma200_pct"].median() * 100.0), 2) if (n_mat and "ext_sma200_pct" in mature.columns) else np.nan
                rec["med_ext_low252_pct"] = round(float(mature["ext_low252_pct"].median() * 100.0), 2) if (n_mat and "ext_low252_pct" in mature.columns) else np.nan
            if H == 20:
                rec["up5_dn5_pct"] = round(float(mature["up5_dn5_20d"].mean() * 100.0), 2) if n_mat else np.nan
            if H == 60:
                rec["up10_dn5_pct"] = round(float(mature["up10_dn5_60d"].mean() * 100.0), 2) if n_mat else np.nan
                rec["up20_dn10_pct"] = round(float(mature["up20_dn10_60d"].mean() * 100.0), 2) if n_mat else np.nan
                t10v = mature["time_to_10pct_60d"].dropna() if "time_to_10pct_60d" in mature.columns else pd.Series(dtype=float)
                rec["med_days_to_10pct"] = round(float(t10v.median()), 1) if len(t10v) else np.nan
            rows.append(rec)

    res = pd.DataFrame(rows)
    if not res.empty:
        res["bh_q"] = np.round(benjamini_hochberg(res["p_val"].to_numpy(float)), 4)
    return res


def evaluate_equal_budget_weekly(
    cs_elig: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    budget_k: int = 10,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Compare A00..A03 + recent ret_21 control on Fridays by freezing intended picks BEFORE execution/outcome attachment."""
    c_df = cs_elig.copy()
    c_df["date"] = pd.to_datetime(c_df["date"])
    fridays = sorted(d for d in c_df["date"].unique() if pd.Timestamp(d).dayofweek == 4)
    if not fridays:
        fridays = sorted(c_df["date"].unique())

    sub = c_df[c_df["date"].isin(fridays) & c_df["sma200"].notna() & (c_df["close"] > c_df["sma200"])].copy()
    selectors = {
        "A00_STATIC_RS": ("rs_252", lambda d: (d["rs_252"] >= 75.0) & (d["ret_126"] > 0.0)),
        "A01_RS_ACCEL": ("dRS252_21", lambda d: (d["rs_252"] >= 45.0) & (d["rs_252"] < 85.0) & d["dRS252_21"].notna() & (d["dRS252_21"] >= 15.0) & (d["ret_21"] > 0.0)),
        "A02_RS_INFLECT": ("rs_63_minus_252", lambda d: (d["rs_252"] >= 40.0) & (d["rs_252"] < 85.0) & (d["rs_63_minus_252"] >= 20.0) & d["dRS252_63"].notna() & (d["dRS252_63"] >= 15.0) & (d["ret_63"] > 0.0)),
        "A03_RS_ACCEL_TO": ("dRS252_21", lambda d: (d["rs_252"] >= 45.0) & (d["rs_252"] < 85.0) & d["dRS252_21"].notna() & (d["dRS252_21"] >= 15.0) & (d["ret_21"] > 0.0) & d["to_exp"].notna() & (d["to_exp"] >= 1.5)),
        "CTRL_RECENT_RET21": ("ret_21", lambda d: (d["rs_252"] >= 45.0) & (d["rs_252"] < 85.0) & (d["ret_21"] > 0.0)),
    }
    specs = []
    for name, (scol, mfn) in selectors.items():
        cs = sub.loc[mfn(sub)].copy()
        if not cs.empty:
            specs.append((name, cs, scol, ()))

    # Normalize outcome columns seamlessly to eval_v2 schema if Track 0 legacy names are passed
    out_norm = outcomes_df.copy()
    ren = {}
    for H in (20, 60, 126, 252):
        if f"ret_{H}d" in out_norm.columns and f"ret_last_close_{H}d" not in out_norm.columns:
            ren[f"ret_{H}d"] = f"ret_last_close_{H}d"
        if f"ret_wo_{H}d" in out_norm.columns and f"ret_write_off_{H}d" not in out_norm.columns:
            ren[f"ret_wo_{H}d"] = f"ret_write_off_{H}d"
    if "hit_2x_252d" in out_norm.columns and "touch_2x_252d" not in out_norm.columns:
        ren["hit_2x_252d"] = "touch_2x_252d"
    if ren:
        out_norm = out_norm.rename(columns=ren)

    sum_df, _ = evaluate_weekly_capped_suite_v2(
        specs,
        outcomes_df=out_norm,
        common_required_selectors=list(selectors.keys()),
        tier_label="TRACK0",
        budget_k=budget_k,
        min_common_picks=min(5, budget_k),
        all_sample_label="ALL_FRIDAYS",
        common_sample_label="COMMON_MIN5_FRIDAYS",
        eval_try_next=True,
    )
    if sum_df.empty:
        return pd.DataFrame(), pd.DataFrame()
    return sum_df[sum_df["sample"] == "ALL_FRIDAYS"].copy(), sum_df[sum_df["sample"] == "COMMON_MIN5_FRIDAYS"].copy()


def evaluate_multibagger_capture(
    cs_elig: pd.DataFrame,
    elig_out: pd.DataFrame,
    sig_out: pd.DataFrame,
    horizon: int = 504,
) -> pd.DataFrame:
    """Measure signal precision, issuer recall, early capture (<1.5x off low252), and entry extension
    across mature long-term cohorts without changing frozen signal rules."""
    h2_col = f"hit_2x_{horizon}d"
    h3_col = f"hit_3x_{horizon}d"
    ret_col = f"ret_{horizon}d"
    m_mat = elig_out[ret_col].notna() & elig_out[h2_col].notna()
    if not m_mat.any():
        return pd.DataFrame()
    mat_elig = elig_out.loc[m_mat, ["symbol", h2_col, h3_col]]

    # Ground-truth future 2x / 3x issuers inside mature window
    gt_2x_syms = set(mat_elig.loc[mat_elig[h2_col] == 1.0, "symbol"].astype(str))
    gt_3x_syms = set(mat_elig.loc[mat_elig[h3_col] == 1.0, "symbol"].astype(str))

    rows: List[Dict[str, Any]] = []
    for arm in ARM_NAMES:
        s_mat = sig_out[(sig_out["strategy"] == arm) & sig_out[ret_col].notna()].copy()
        win_sigs = s_mat[s_mat[h2_col] == 1.0]
        cap_2x_syms = set(win_sigs["symbol"].astype(str))
        cap_3x_syms = set(s_mat.loc[s_mat[h3_col] == 1.0, "symbol"].astype(str))
        early_2x_syms = set(win_sigs.loc[win_sigs["ext_low252_pct"] < 0.50, "symbol"].astype(str)) if "ext_low252_pct" in win_sigs.columns else set()
        missed_2x_syms = gt_2x_syms - cap_2x_syms

        rows.append({
            "horizon_d": horizon,
            "arm": arm,
            "mature_signals": len(s_mat),
            "gt_2x_issuers": len(gt_2x_syms),
            "gt_3x_issuers": len(gt_3x_syms),
            "sig_prec_2x_pct": round(float((s_mat[h2_col] == 1.0).mean() * 100.0), 2) if len(s_mat) else np.nan,
            "sig_prec_3x_pct": round(float((s_mat[h3_col] == 1.0).mean() * 100.0), 2) if len(s_mat) else np.nan,
            "captured_2x_issuers": len(cap_2x_syms),
            "recall_2x_pct": round(float(len(cap_2x_syms & gt_2x_syms) / max(1, len(gt_2x_syms)) * 100.0), 2),
            "early_cap_2x_lt50pct_off_low": len(early_2x_syms & gt_2x_syms),
            "recall_3x_pct": round(float(len(cap_3x_syms & gt_3x_syms) / max(1, len(gt_3x_syms)) * 100.0), 2),
            "missed_2x_issuers": len(missed_2x_syms),
            "med_ext_sma200_pct": round(float(s_mat["ext_sma200_pct"].median() * 100.0), 2) if (len(s_mat) and "ext_sma200_pct" in s_mat.columns) else np.nan,
            "med_ext_low252_pct": round(float(s_mat["ext_low252_pct"].median() * 100.0), 2) if (len(s_mat) and "ext_low252_pct" in s_mat.columns) else np.nan,
        })
    return pd.DataFrame(rows)


def evaluate_rank_overlay_candidates(
    universe_raw: Dict[str, pd.DataFrame],
    cs_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    benchmark: pd.Series,
    start_date: str = DEFAULT_START,
    end_date: str = DEFAULT_END,
    budgets: Sequence[int] = (5, 10, 15),
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Compare native production ranking (`A04` TrendMomentumPIT, `A05` Minervini) vs RS-accel+TO overlay
    at fixed top-5, top-10, and top-15 diagnostic selection budgets on identical native dates/eligibility."""
    config = BacktestConfig()
    b_series = benchmark.astype(float)
    tm_nat = TrendMomentumPITStrategy(config=config, benchmark=b_series, use_regime=True)
    mn_nat = MinerviniStrategy(config=config, benchmark=b_series, use_regime=True)

    cs_by_date: Dict[pd.Timestamp, pd.DataFrame] = {pd.Timestamp(dt): g for dt, g in cs_df.groupby("date")}
    tm_ov = TrendMomentumRankOverlayStrategy(config=config, benchmark=b_series, cs_by_date=cs_by_date)
    mn_ov = MinerviniRankOverlayStrategy(config=config, benchmark=b_series, cs_by_date=cs_by_date)

    tm_uni = {s: tm_nat.compute_indicators(df, config) for s, df in universe_raw.items()}
    mn_uni = {s: mn_nat.compute_indicators(df, config) for s, df in universe_raw.items()}

    all_dates = sorted({pd.Timestamp(d) for df in universe_raw.values() for d in df["date"]})
    eval_start, eval_end = pd.to_datetime(start_date), pd.to_datetime(end_date)
    sched_tm = tm_nat.get_rebalance_schedule(all_dates, eval_start, eval_end, config)
    sched_mn = mn_nat.get_rebalance_schedule(all_dates, eval_start, eval_end, config)

    out_lk = outcomes_df.set_index(["symbol", "date"])
    pick_rows: List[Dict[str, Any]] = []
    overlap_rows: List[Dict[str, Any]] = []

    for label, s_nat, s_ov, uni, sched in (
        ("A04_TM_RANK_OVERLAY", tm_nat, tm_ov, tm_uni, sched_tm),
        ("A05_MINERVINI_RANK_OVERLAY", mn_nat, mn_ov, mn_uni, sched_mn),
    ):
        for dec_dt in sorted(set(sched.values())):
            nc = s_nat.select_entry_candidates(uni, dec_dt, {}, config)
            oc = s_ov.select_entry_candidates(uni, dec_dt, {}, config)
            assert set(nc.index) == set(oc.index), f"{label} altered candidate eligibility on {dec_dt}!"
            if nc.empty:
                continue
            pool_sz = len(nc)
            for k in budgets:
                t_nat = list(nc.index[:k])
                t_ov = list(oc.index[:k])
                ov_pct = len(set(t_nat) & set(t_ov)) / max(1, min(k, pool_sz)) * 100.0
                overlap_rows.append({"arm": label, "budget_k": k, "decision_date": dec_dt, "pool_size": pool_sz, "overlap_pct": ov_pct})
                for rank_i, (variant, syms) in enumerate((("NATIVE", t_nat), ("OVERLAY", t_ov))):
                    for s in syms:
                        in_out = (s, dec_dt) in out_lk.index
                        if in_out:
                            o = out_lk.loc[(s, dec_dt)]
                            if isinstance(o, pd.DataFrame):
                                o = o.iloc[0]
                            ex_ok = bool(o["exec_ok"])
                        else:
                            o = None
                            ex_ok = False
                        pick_rows.append({
                            "arm": label,
                            "budget_k": k,
                            "variant": variant,
                            "decision_date": dec_dt,
                            "symbol": s,
                            "in_outcomes": bool(in_out),
                            "exec_ok": bool(ex_ok),
                            "ret_20d": o["ret_20d"] if (o is not None and ex_ok) else np.nan,
                            "ret_60d": o["ret_60d"] if (o is not None and ex_ok) else np.nan,
                            "ret_126d": o["ret_126d"] if (o is not None and ex_ok) else np.nan,
                            "ret_252d": o["ret_252d"] if (o is not None and ex_ok) else np.nan,
                            "ret_wo_252d": o["ret_wo_252d"] if (o is not None and ex_ok) else np.nan,
                            "mae_60d": o["mae_60d"] if (o is not None and ex_ok) else np.nan,
                            "hit_2x_252d": o["hit_2x_252d"] if (o is not None and ex_ok) else np.nan,
                            "hit_2x_504d": o["hit_2x_504d"] if (o is not None and ex_ok) else np.nan,
                        })

    picks_df = pd.DataFrame(pick_rows)
    ov_df = pd.DataFrame(overlap_rows)
    if picks_df.empty:
        return pd.DataFrame(), pd.DataFrame()

    summary_rows: List[Dict[str, Any]] = []
    delta_rows: List[Dict[str, Any]] = []
    for (arm, k), grp in picks_df.groupby(["arm", "budget_k"]):
        ov_pct_mean = float(ov_df[(ov_df["arm"] == arm) & (ov_df["budget_k"] == k)]["overlap_pct"].mean())
        pool_mean = float(ov_df[(ov_df["arm"] == arm) & (ov_df["budget_k"] == k)]["pool_size"].mean())
        for variant in ("NATIVE", "OVERLAY"):
            sub_all = grp[grp["variant"] == variant]
            sub = sub_all[sub_all["exec_ok"]]
            intended_n = int(len(sub_all))
            miss_n = int((~sub_all["in_outcomes"]).sum())
            fail_n = int((sub_all["in_outcomes"] & (~sub_all["exec_ok"])).sum())
            rec = {
                "arm": arm,
                "budget_k": int(k),
                "variant": variant,
                "decision_dates": int(sub_all["decision_date"].nunique()),
                "intended_picks_n": intended_n,
                "missing_outcome_n": miss_n,
                "exec_failed_n": fail_n,
                "picks_n": len(sub),
                "unique_syms": int(sub["symbol"].nunique()),
                "avg_pool_size": round(pool_mean, 1),
                "mean_overlap_pct": round(ov_pct_mean, 1),
                "mean_20d_pct": round(float(sub["ret_20d"].dropna().mean() * 100.0), 3) if sub["ret_20d"].notna().any() else np.nan,
                "mean_60d_pct": round(float(sub["ret_60d"].dropna().mean() * 100.0), 3) if sub["ret_60d"].notna().any() else np.nan,
                "mean_126d_pct": round(float(sub["ret_126d"].dropna().mean() * 100.0), 3) if sub["ret_126d"].notna().any() else np.nan,
                "mean_252d_pct": round(float(sub["ret_252d"].dropna().mean() * 100.0), 3) if sub["ret_252d"].notna().any() else np.nan,
                "mean_252d_wo_pct": round(float(sub["ret_wo_252d"].dropna().mean() * 100.0), 3) if sub["ret_wo_252d"].notna().any() else np.nan,
                "p10_60d_pct": round(float(sub["ret_60d"].dropna().quantile(0.10) * 100.0), 3) if sub["ret_60d"].notna().any() else np.nan,
                "mean_mae_60d_pct": round(float(sub["mae_60d"].dropna().mean() * 100.0), 2) if sub["mae_60d"].notna().any() else np.nan,
                "prec_2x_252d_pct": round(float(sub["hit_2x_252d"].dropna().mean() * 100.0), 2) if sub["hit_2x_252d"].notna().any() else np.nan,
                "winners_2x_252d": int(sub.loc[sub["hit_2x_252d"] == 1.0, "symbol"].nunique()),
            }
            summary_rows.append(rec)

        for h_col in ("ret_20d", "ret_60d", "ret_126d", "ret_252d"):
            nat_d = grp[(grp["variant"] == "NATIVE") & grp["exec_ok"]].groupby("decision_date")[h_col].mean()
            ov_d = grp[(grp["variant"] == "OVERLAY") & grp["exec_ok"]].groupby("decision_date")[h_col].mean()
            common_d = nat_d.index.intersection(ov_d.index)
            diff = (ov_d.loc[common_d] - nat_d.loc[common_d]).dropna() * 100.0
            if len(diff) >= 5:
                mos = pd.to_datetime(diff.index).to_period("M").astype(str).to_numpy()
                lo, hi, pv = cluster_bootstrap_ci(diff.to_numpy(float), mos, n_boot=1000, seed=42)
                delta_rows.append({
                    "arm": arm,
                    "budget_k": int(k),
                    "horizon": h_col,
                    "decision_dates": len(diff),
                    "avg_pool_size": round(pool_mean, 1),
                    "mean_overlap_pct": round(ov_pct_mean, 1),
                    "delta_mean_pct": round(float(diff.mean()), 3),
                    "delta_ci_lo_pct": round(lo, 3),
                    "delta_ci_hi_pct": round(hi, 3),
                    "delta_p_val": round(pv, 4),
                })

    return pd.DataFrame(summary_rows), pd.DataFrame(delta_rows)


def run_phase3_4(smoke: bool = False, max_smoke_syms: int = 35, versioned_out: bool = True) -> Path:
    t0 = time.time()
    out_dir = OUT_DIR / ("smoke_test" if smoke else ("phase3_4_2022_2026_v2" if versioned_out else "phase3_4_2022_2026"))
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading canonical v2 panel (smoke={smoke})...")
    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= DEFAULT_WARMUP_START) & (panel["date"] <= DEFAULT_END)].copy()
    if smoke:
        # Deterministic liquid slice: top symbols by average turnover in 2022
        top_syms = (
            panel[panel["date"] >= DEFAULT_START]
            .groupby("symbol")["turnover"]
            .median()
            .nlargest(max_smoke_syms)
            .index.tolist()
        )
        panel = panel[panel["symbol"].isin(top_syms)].copy()
    panel_end = panel["date"].max()

    bench_close = load_benchmark_close()
    regime = load_regime_series(bench_close)

    print(f"Computing causal symbol features ({panel['symbol'].nunique()} symbols)...")
    feat = pd.concat([compute_symbol_base_features(g) for _, g in panel.groupby("symbol", sort=False)], ignore_index=True)
    cs, breadth = compute_cross_sectional_features(feat)
    del feat
    cs["regime_on"] = cs["date"].map(lambda d: regime.get(pd.Timestamp(d), np.nan))
    breadth["regime_on"] = breadth["date"].map(lambda d: regime.get(pd.Timestamp(d), np.nan))

    print("Attaching causal forward outcomes & unverified forward quarantine...")
    # Optimization only: compute heavy outcomes on symbols that EVER meet >=3Cr ADT in 2022-2026
    # (never alters Broad-EQ cross-sectional RS or candidate eligibility/Minervini RS universe!)
    cand_syms = set(cs.loc[(cs["date"] >= DEFAULT_START) & (cs["adt50m"] >= 3.0e7), "symbol"].astype(str))
    outcomes = attach_outcomes_to_panel(
        panel[panel["symbol"].isin(cand_syms)], horizons=HORIZONS, slippage_pct=0.002, panel_end_date=panel_end
    )
    outcomes["regime_on"] = pd.Series(outcomes["date"].map(lambda d: regime.get(pd.Timestamp(d), np.nan)), index=outcomes.index)

    cs_win = cs[cs["date"] >= DEFAULT_START].copy()
    out_win = outcomes[outcomes["date"] >= DEFAULT_START].copy()
    del cs, outcomes

    all_summaries, all_matched, all_years, all_captures = [], [], [], []
    for min_adt, tier_lbl, elig_col in (
        (3.0e7, ">=3Cr", "elig_3cr"),
        (1.0e8, ">=10Cr", "elig_10cr"),
    ):
        print(f"Evaluating tier {tier_lbl}...")
        elig_base = cs_win[cs_win[elig_col]].merge(out_win, on=["symbol", "date"], how="inner")
        if "regime_on_x" in elig_base.columns:
            elig_base["regime_on"] = elig_base["regime_on_x"]
        sigs = detect_arm_signals(cs_win, min_adt=min_adt, cooldown_bars=63, regime_series=regime)
        sig_out = sigs.merge(out_win, on=["symbol", "date"], how="inner")
        if "regime_on_x" in sig_out.columns:
            sig_out["regime_on"] = sig_out["regime_on_x"]

        for reg in ("ALL", "REGIME_ON", "REGIME_OFF"):
            s_tbl = summarize_signal_arms(sig_out, elig_base, min_adt=min_adt, regime_filter=reg, horizons=HORIZONS)
            all_summaries.append(s_tbl)

        # Matched controls across RS252, ret_21 (recent 1M), ret_63 (recent 3M), mom_6m
        for strata in ("rs252_q_3cr", "ret21_q_3cr", "ret63_q_3cr", "mom6m_q_3cr"):
            for arm in ARM_NAMES:
                sa = sig_out[sig_out["strategy"] == arm]
                for H in (20, 60, 126, 252):
                    mc = matched_control_spread(sa, elig_base, strata_col=strata, horizon=H, seed=42)
                    mc.update({"tier": tier_lbl, "strata": strata, "arm": arm, "horizon_d": H})
                    all_matched.append(mc)

        # Year-by-year stability at 60d & 252d
        sig_out["year"] = pd.to_datetime(sig_out["signal_date"]).dt.year
        elig_base["year"] = pd.to_datetime(elig_base["date"]).dt.year
        for arm in ARM_NAMES:
            sa = sig_out[sig_out["strategy"] == arm]
            for yr, gy in sa.groupby("year"):
                for H in (20, 60, 126, 252):
                    rc = f"ret_{H}d"
                    m = gy[gy[rc].notna()]
                    eb = elig_base[(elig_base["year"] == yr) & elig_base[rc].notna()]
                    date_bm = eb.groupby("date")[rc].mean()
                    exc = m[rc] - m["signal_date"].map(date_bm)
                    all_years.append({
                        "tier": tier_lbl,
                        "arm": arm,
                        "year": int(yr),
                        "horizon_d": H,
                        "mature_n": len(m),
                        "mean_ret_pct": round(float(m[rc].mean() * 100.0), 3) if len(m) else np.nan,
                        "excess_pct": round(float(exc.mean() * 100.0), 3) if exc.notna().any() else np.nan,
                        "win_pct": round(float((m[rc] > 0).mean() * 100.0), 2) if len(m) else np.nan,
                    })

        # Multibagger recall / capture (504d and 252d)
        for cap_h in (252, 504):
            cap_df = evaluate_multibagger_capture(cs_win, elig_base, sig_out, horizon=cap_h)
            if not cap_df.empty:
                cap_df["tier"] = tier_lbl
                all_captures.append(cap_df)

        # Mechanism split inside A01: base-dropoff vs clean positive 21d
        a01_df = sig_out[sig_out["strategy"] == "A01_RS_ACCEL"].copy()
        if not a01_df.empty:
            a01_df["mech_bucket"] = np.where(a01_df["ret_21_lag252"] < 0.0, "NEG_LAG252_DROPOFF", "POS_LAG252_CLEAN")
            mech_rows = []
            for bkt, gb in a01_df.groupby("mech_bucket"):
                for H in (20, 60, 126, 252):
                    rc = f"ret_{H}d"
                    mv = gb[gb[rc].notna()]
                    mech_rows.append({
                        "tier": tier_lbl,
                        "mech_bucket": bkt,
                        "horizon_d": H,
                        "mature_n": len(mv),
                        "mean_ret_pct": round(float(mv[rc].mean() * 100.0), 3) if len(mv) else np.nan,
                        "hit_2x_pct": round(float(mv[f"hit_2x_{H}d"].mean() * 100.0), 2) if len(mv) else np.nan,
                    })
            pd.DataFrame(mech_rows).to_csv(out_dir / f"a01_mechanism_split_{'10cr' if min_adt >= 1e8 else '3cr'}.csv", index=False)

    # Equal-budget weekly comparison (`>=3Cr` and `>=10Cr`)
    eq_all_3, eq_com_3 = evaluate_equal_budget_weekly(cs_win[cs_win["elig_3cr"]], out_win, budget_k=10)
    eq_all_10, eq_com_10 = evaluate_equal_budget_weekly(cs_win[cs_win["elig_10cr"]], out_win, budget_k=10)

    # Production ranking quality A04 & A05
    print("Evaluating A04 & A05 production candidate rankings...")
    uni_raw = {str(s): g.sort_values("date").reset_index(drop=True) for s, g in panel.groupby("symbol", sort=False)}
    rank_summary, rank_deltas = evaluate_rank_overlay_candidates(
        uni_raw, cs_win, out_win, bench_close, start_date=DEFAULT_START, end_date=DEFAULT_END, budgets=(5, 10, 15)
    )

    pd.concat(all_summaries, ignore_index=True).to_csv(out_dir / "signal_quality_summary.csv", index=False)
    pd.DataFrame(all_matched).to_csv(out_dir / "matched_control_comparison.csv", index=False)
    pd.DataFrame(all_years).to_csv(out_dir / "annual_stability.csv", index=False)
    if all_captures:
        pd.concat(all_captures, ignore_index=True).to_csv(out_dir / "multibagger_capture.csv", index=False)
    pd.concat([df for df in (eq_all_3, eq_com_3) if not df.empty], ignore_index=True).to_csv(out_dir / "equal_budget_3cr.csv", index=False) if (not eq_all_3.empty or not eq_com_3.empty) else None
    pd.concat([df for df in (eq_all_10, eq_com_10) if not df.empty], ignore_index=True).to_csv(out_dir / "equal_budget_10cr.csv", index=False) if (not eq_all_10.empty or not eq_com_10.empty) else None
    rank_summary.to_csv(out_dir / "production_rank_overlay.csv", index=False)
    rank_deltas.to_csv(out_dir / "production_rank_deltas.csv", index=False)
    breadth.to_csv(out_dir / "daily_breadth.csv", index=False)

    manifest = {
        "smoke": smoke,
        "panel": str(V2_PANEL),
        "panel_sha256": sha256_file(V2_PANEL),
        "warmup_start": DEFAULT_WARMUP_START,
        "eval_start": DEFAULT_START,
        "eval_end": str(panel_end.date()),
        "symbols_loaded": int(panel["symbol"].nunique()),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    (out_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Completed in {manifest['elapsed_sec']}s -> {out_dir}")
    return out_dir


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true", help="Run small ~35-symbol real-data smoke test")
    args = ap.parse_args()
    run_phase3_4(smoke=args.smoke)
