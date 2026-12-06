"""Track 3 Phase 1-3 Study Runner: RS_Line Leading Price Highs (L00-L02, 2022-01 to 2026-10).

Uses frozen causal features (`features.py`), frozen protocol (`PROTOCOL.md`), causal lead-time
quality (`lead_time.py`), `research/eval_v2/` evaluation suite, hash-verified `_prepared/`
artifacts, and full-universe production rank overlay diagnostics (`A_TM_RSLINE`, `A_MIN_RSLINE`).
Supports `--smoke` (120 liquid symbols end-to-end verification) without touching production.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
import pandas as pd

STUDY_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDY_DIR.parents[1]
EL_DIR = REPO_ROOT / "research" / "emerging_leadership_2026_12"
for p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(EL_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from evaluate_signals import V2_PANEL, load_benchmark_close, sha256_file
from research.emerging_leadership_2026_12.features import _extract_score_at_date
from research.eval_v2 import (
    attach_exact_outcomes_v2,
    benjamini_hochberg_family,
    dependence_aware_inference,
    evaluate_missed_tm_capture_v2,
    evaluate_rank_overlay_diagnostics_v2,
    evaluate_weekly_capped_suite_v2,
    match_controls_v2,
    tail_concentration_summary,
)
from research.rs_line_leadership_2026_12 import features as rsf
from research.rs_line_leadership_2026_12.lead_time import (
    DEFAULT_LT_WINDOWS,
    compute_lead_time_quality_for_symbol,
    summarize_lead_time_rows,
)

OUT_ROOT = REPO_ROOT / "results" / "research" / "rs_line_leadership_2026_12"
HORIZONS: Tuple[int, ...] = (5, 10, 20, 40, 60, 126, 252, 504)
MATCH_COV_FULL = ["ret_21", "ret_63", "ret_252", "dist_52w_high_pct", "beta_252", "vol_63", "log_adt50m"]
BAL_COV_COLS = ["ret_21", "ret_63", "ret_252", "dist_52w_high_pct", "rs_pct_252", "beta_252", "vol_63", "log_adt50m", "hist_n"]


def _assign_strata(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["log_adt50m"] = np.log10(np.clip(out["adt50m"].to_numpy(float), 1.0, None))
    out["rs_t"] = np.nan
    m_rs = out["ret_252"].notna()
    if m_rs.any():
        out.loc[m_rs, "rs_t"] = (
            out.loc[m_rs].groupby("date")["ret_252"].rank(pct=True, method="average").mul(3).apply(np.ceil).clip(1, 3)
        )
    out["prox_b"] = np.nan
    m_px = out["dist_52w_high_pct"].notna()
    if m_px.any():
        out.loc[m_px, "prox_b"] = (
            out.loc[m_px].groupby("date")["dist_52w_high_pct"].rank(pct=True, method="average").mul(3).apply(np.ceil).clip(1, 3)
        )
    return out


def _status_diagnostics(df: pd.DataFrame, horizons: Sequence[int]) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    for H in horizons:
        col = f"status_{H}d"
        if col not in df.columns:
            continue
        vc = df[col].value_counts(dropna=False)
        tot = max(1, len(df))
        for st, cnt in vc.items():
            rows.append({"horizon_d": H, "status": str(st), "count": int(cnt), "pct": round(100.0 * int(cnt) / tot, 3)})
    return pd.DataFrame(rows)


def _summarize_lead_time(
    feat_ev: pd.DataFrame,
    sigs: pd.DataFrame,
    ex_dates: Sequence[pd.Timestamp],
    tier_label: str,
) -> pd.DataFrame:
    lt_parts: List[pd.DataFrame] = []
    for arm in ("L01_RSLINE_LEAD", "L01B_RSLINE_LEAD_UP"):
        sa = sigs[sigs["strategy"] == arm]
        if sa.empty:
            continue
        sig_by_sym = {str(s): g["sess_idx"].astype(int).to_numpy() for s, g in sa.groupby("symbol")}
        for sym, sym_df in feat_ev[feat_ev["symbol"].isin(sig_by_sym.keys())].groupby("symbol", sort=False):
            s_df = sym_df.sort_values("date").reset_index(drop=True)
            s_sess_set = set(sig_by_sym[str(sym)])
            sig_bars = np.where(s_df["sess_idx"].isin(s_sess_set))[0]
            if len(sig_bars) == 0:
                continue
            lt = compute_lead_time_quality_for_symbol(
                s_df, arm=arm, signal_bars=sig_bars, exchange_dates=ex_dates, windows=DEFAULT_LT_WINDOWS
            )
            if not lt.empty:
                lt_parts.append(lt)
    if not lt_parts:
        return pd.DataFrame()

    lt_df = pd.concat(lt_parts, ignore_index=True)
    return summarize_lead_time_rows(lt_df, windows=DEFAULT_LT_WINDOWS, tier_label=tier_label)


def _summarize_standalone(sig_out: pd.DataFrame, elig_out: pd.DataFrame, tier_label: str) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    bm_cache: Dict[str, pd.Series] = {}
    for H in HORIZONS:
        for pref in ("ret_mature", "ret_last_close", "ret_write_off"):
            col = f"{pref}_{H}d"
            bm_cache[col] = elig_out[elig_out[col].notna()].groupby("date")[col].mean()

    for arm in rsf.ARM_ORDER:
        sa = sig_out[sig_out["strategy"] == arm].copy()
        if sa.empty:
            continue
        for H in HORIZONS:
            st_col = f"status_{H}d"
            rm_col, rlc_col, rwo_col = f"ret_mature_{H}d", f"ret_last_close_{H}d", f"ret_write_off_{H}d"
            mat = sa[sa[rm_col].notna()].copy()
            bnd = sa[sa[rlc_col].notna()].copy()
            bnd["exc_lc"] = (bnd[rlc_col] - bnd["signal_date"].map(bm_cache[rlc_col])) * 100.0
            bnd["exc_wo"] = (bnd[rwo_col] - bnd["signal_date"].map(bm_cache[rwo_col])) * 100.0
            bnd_lc = bnd[bnd["exc_lc"].notna()]
            bnd_wo = bnd[bnd["exc_wo"].notna()]

            tc_lc = tail_concentration_summary(bnd_lc["exc_lc"].to_numpy(float)) if len(bnd_lc) else {}
            inf_dep = dependence_aware_inference(
                bnd_wo["exc_wo"].to_numpy(float),
                horizon_d=H,
                sess_idx=bnd_wo["sess_idx"].to_numpy(dtype=np.int64),
                symbols=bnd_wo["symbol"].astype(str).to_numpy(),
            ) if len(bnd_wo) else {"inference_valid": False, "status": "EMPTY", "ci_lo": np.nan, "ci_hi": np.nan, "p_val": np.nan}

            term_gt_100 = float((mat[rm_col] >= 1.0).mean() * 100.0) if (len(mat) and H in (252, 504)) else np.nan
            t2x_val = round(float(mat[f"touch_2x_{H}d"].mean() * 100.0), 2) if (f"touch_2x_{H}d" in mat.columns and len(mat)) else np.nan
            rows.append({
                "tier": tier_label,
                "arm": arm,
                "horizon_d": H,
                "signals_total": int(len(sa)),
                "mature_n": int(len(mat)),
                "ended_term_n": int((sa[f"ended_term_{H}d"] == True).sum()),
                "cens_ord_n": int((sa[f"cens_ord_{H}d"] == True).sum()),
                "non_eq_hold_n": int((sa[st_col] == "NON_EQ_HOLD").sum()),
                "unique_issuers_mat": int(mat["symbol"].nunique()),
                "mean_mature_pct": round(float(mat[rm_col].mean() * 100.0), 3) if len(mat) else np.nan,
                "mean_lc_pct": round(float(bnd[rlc_col].mean() * 100.0), 3) if len(bnd) else np.nan,
                "mean_wo_pct": round(float(bnd[rwo_col].mean() * 100.0), 3) if len(bnd) else np.nan,
                "med_mature_pct": round(float(mat[rm_col].median() * 100.0), 3) if len(mat) else np.nan,
                "p10_mature_pct": round(float(mat[rm_col].quantile(0.10) * 100.0), 3) if len(mat) else np.nan,
                "win_mature_pct": round(float((mat[rm_col] > 0).mean() * 100.0), 2) if len(mat) else np.nan,
                "mae_mature_pct": round(float(mat[f"mae_{H}d"].mean() * 100.0), 2) if (len(mat) and f"mae_{H}d" in mat.columns) else np.nan,
                "mfe_high_pct": round(float(mat[f"mfe_high_{H}d"].mean() * 100.0), 2) if (len(mat) and f"mfe_high_{H}d" in mat.columns) else np.nan,
                "exc_lc_pct": round(float(bnd_lc["exc_lc"].mean()), 3) if len(bnd_lc) else np.nan,
                "exc_wo_pct": round(float(bnd_wo["exc_wo"].mean()), 3) if len(bnd_wo) else np.nan,
                "exc_lc_ex_top3_pct": round(float(tc_lc.get("ex_top3_mean", np.nan)), 3) if tc_lc else np.nan,
                "top3_exc_share_pct": round(float(tc_lc.get("top3_share_pct", np.nan)), 2) if tc_lc else np.nan,
                "dep_inf_valid": bool(inf_dep["inference_valid"]),
                "dep_inf_status": inf_dep["status"],
                "dep_ci_lo_pct": round(float(inf_dep["ci_lo"]), 3) if np.isfinite(inf_dep["ci_lo"]) else np.nan,
                "dep_ci_hi_pct": round(float(inf_dep["ci_hi"]), 3) if np.isfinite(inf_dep["ci_hi"]) else np.nan,
                "p_val_wo_dep": round(float(inf_dep["p_val"]), 4) if np.isfinite(inf_dep["p_val"]) else np.nan,
                "term_ge_2x_pct": round(term_gt_100, 2) if np.isfinite(term_gt_100) else np.nan,
                "touch_2x_pct": t2x_val,
                "touch_3x_pct": round(float(mat[f"touch_3x_{H}d"].mean() * 100.0), 2) if (f"touch_3x_{H}d" in mat.columns and len(mat)) else np.nan,
                "touch_5x_pct": round(float(mat[f"touch_5x_{H}d"].mean() * 100.0), 2) if (f"touch_5x_{H}d" in mat.columns and len(mat)) else np.nan,
                "up5_dn5_pct": round(float(mat["up5_dn5_20d"].mean() * 100.0), 2) if (H == 20 and len(mat)) else np.nan,
                "up10_dn5_pct": round(float(mat["up10_dn5_60d"].mean() * 100.0), 2) if (H == 60 and len(mat)) else np.nan,
                "up20_dn10_pct": round(float(mat["up20_dn10_60d"].mean() * 100.0), 2) if (H == 60 and len(mat)) else np.nan,
                "med_days_to_10pct": round(float(mat["time_to_10pct_60d"].dropna().median()), 1) if (H == 60 and mat["time_to_10pct_60d"].notna().any()) else np.nan,
            })
    res = pd.DataFrame(rows)
    if res.empty:
        return res
    return benjamini_hochberg_family(res, family_cols=["tier"], p_col="p_val_wo_dep", out_col="bh_q_wo_dep")


def _summarize_annual_and_regime(sig_out: pd.DataFrame, elig_out: pd.DataFrame, tier_label: str) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    work = sig_out.copy()
    work["year"] = pd.to_datetime(work["signal_date"]).dt.year.astype(str)
    bm: Dict[int, Tuple[pd.Series, pd.Series]] = {}
    for H in (20, 60, 252):
        bm[H] = (
            elig_out[elig_out[f"ret_last_close_{H}d"].notna()].groupby("date")[f"ret_last_close_{H}d"].mean(),
            elig_out[elig_out[f"ret_write_off_{H}d"].notna()].groupby("date")[f"ret_write_off_{H}d"].mean(),
        )
    for slice_type, col_s in (("YEAR", "year"), ("REGIME", "bench_regime")):
        for arm in rsf.ARM_ORDER:
            sa = work[work["strategy"] == arm]
            for sval, g in sa.groupby(col_s):
                rec: Dict[str, Any] = {
                    "tier": tier_label, "slice_type": slice_type, "slice_val": str(sval),
                    "arm": arm, "signals_n": int(len(g)), "unique_syms": int(g["symbol"].nunique()),
                }
                for H in (20, 60, 252):
                    lc = g[f"ret_last_close_{H}d"]
                    wo = g[f"ret_write_off_{H}d"]
                    rec[f"mat_{H}d_n"] = int(g[f"ret_mature_{H}d"].notna().sum())
                    rec[f"mean_wo_{H}d_pct"] = round(float(wo.dropna().mean() * 100.0), 3) if wo.notna().any() else np.nan
                    rec[f"exc_lc_{H}d_pct"] = round(float(((lc - g["signal_date"].map(bm[H][0])).dropna()).mean() * 100.0), 3) if lc.notna().any() else np.nan
                    rec[f"exc_wo_{H}d_pct"] = round(float(((wo - g["signal_date"].map(bm[H][1])).dropna()).mean() * 100.0), 3) if wo.notna().any() else np.nan
                rec["touch_2x_252d_pct"] = round(float(g["touch_2x_252d"].dropna().mean() * 100.0), 2) if g["touch_2x_252d"].notna().any() else np.nan
                rows.append(rec)
    return pd.DataFrame(rows)


def _run_matched_suite(sig_out: pd.DataFrame, elig_out: pd.DataFrame, tier_label: str) -> Tuple[pd.DataFrame, pd.DataFrame]:
    match_horizons = (5, 20, 60, 126, 252)
    out_needed = [f"{sc}_{H}d" for H in match_horizons for sc in ("ret_mature", "ret_last_close", "ret_write_off")]
    req_sig = [c for c in dict.fromkeys(["strategy", "symbol", "date", "signal_date", "signal_id", "sess_idx", "rs_t", "prox_b"] + BAL_COV_COLS + out_needed) if c in sig_out.columns]
    req_el = [c for c in dict.fromkeys(["symbol", "date", "sess_idx", "rs_t", "prox_b"] + BAL_COV_COLS + out_needed) if c in elig_out.columns]

    elig_m = elig_out[req_el].copy()
    dcols_prox = ["dist_52w_high_pct", "ret_21", "ret_63", "ret_252", "beta_252", "vol_63", "log_adt50m"]
    prox_raw_cal = {
        "dist_52w_high_pct": 0.012,
        "ret_21": 0.06,
        "ret_63": 0.12,
        "ret_252": 0.25,
        "beta_252": 0.30,
        "vol_63": 0.15,
        "log_adt50m": 0.60,
    }
    specs = [
        ("DATE_PROX_RAW_CAL", ["_dt"], dcols_prox, None, prox_raw_cal, 5),
        ("DATE_CALIPER_Z035", ["_dt"], MATCH_COV_FULL, {c: 0.35 for c in MATCH_COV_FULL}, None, 5),
        ("DATE_CALIPER_Z050", ["_dt"], MATCH_COV_FULL, {c: 0.50 for c in MATCH_COV_FULL}, None, 5),
        ("DATE_CALIPER_Z075", ["_dt"], MATCH_COV_FULL, {c: 0.75 for c in MATCH_COV_FULL}, None, 5),
        ("DATE_RS3_PROX_MATCH", ["_dt", "rs_t", "prox_b"], None, None, None, None),
    ]

    out_rows: List[Dict[str, Any]] = []
    bal_rows: List[Dict[str, Any]] = []
    for arm in ("L01_RSLINE_LEAD", "L01B_RSLINE_LEAD_UP", "L02_SIMUL_BO", "L00_PRICE_BO"):
        raw_df = elig_out.loc[elig_out[rsf.ARM_RAW_COL[arm]] == True, ["symbol", "date"]]
        raw_keys = set(zip(raw_df["symbol"].astype(str), pd.to_datetime(raw_df["date"])))
        sa = sig_out.loc[sig_out["strategy"] == arm, req_sig].copy()
        if sa.empty:
            continue

        for cname, mcols, dcols, zc, rc, knn in specs:
            res = match_controls_v2(
                sa, elig_m, match_cols=mcols, raw_treatment_keys=raw_keys,
                distance_cols=dcols, z_calipers=zc, raw_calipers=rc, k_neighbors=knn,
                balance_cols=BAL_COV_COLS, smd_threshold=0.10, eval_horizons=match_horizons,
            )
            cov_pct = float(res["coverage_pct"])
            low_cov_flag = bool(cov_pct < 30.0)
            bt = res["balance"]["cov_table"]
            if not bt.empty:
                for br in bt.to_dict("records"):
                    bal_rows.append({
                        "tier": tier_label, "arm": arm, "comparator": cname,
                        "coverage_pct": cov_pct, "low_coverage_lt30": low_cov_flag,
                        "matched_n": res["matched_n"], "ess": res["effective_control_n"],
                        "balance_status": res["balance"]["balance_status"], **br,
                    })
            m_sids = res.get("matched_signal_ids", set())
            tr_m = sa[sa["signal_id"].isin(m_sids)]
            tr_u = sa[~sa["signal_id"].isin(m_sids)]
            mat60_smd = res.get("mature_balance_60d_max_abs_smd", np.nan)
            for o_r in res["outcome_results"]:
                sc = o_r["scenario"]
                m_tr = float(tr_m[sc].mean() * 100.0) if (not tr_m.empty and sc in tr_m.columns and tr_m[sc].notna().any()) else np.nan
                u_tr = float(tr_u[sc].mean() * 100.0) if (not tr_u.empty and sc in tr_u.columns and tr_u[sc].notna().any()) else np.nan
                out_rows.append({
                    "tier": tier_label, "arm": arm, "comparator": cname,
                    "total_signals": res["total_signals"], "matched_n": res["matched_n"], "unmatched_n": res["unmatched_n"],
                    "coverage_pct": cov_pct, "low_coverage_lt30": low_cov_flag,
                    "unique_controls": res["unique_controls"], "ess": res["effective_control_n"],
                    "max_w_pct": res["max_control_weight_share_pct"],
                    "max_abs_smd_all": round(float(res["balance"]["max_abs_smd"]), 3) if np.isfinite(res["balance"]["max_abs_smd"]) else np.nan,
                    "max_abs_smd_60d_mat": round(float(mat60_smd), 3) if np.isfinite(mat60_smd) else np.nan,
                    "matched_tr_mean_pct": round(m_tr, 3) if np.isfinite(m_tr) else np.nan,
                    "unmatched_tr_mean_pct": round(u_tr, 3) if np.isfinite(u_tr) else np.nan,
                    **o_r,
                })
    return pd.DataFrame(out_rows), pd.DataFrame(bal_rows)


def _run_equal_budget_weekly(
    elig_causal: pd.DataFrame,
    elig_out: pd.DataFrame,
    sig_causal: pd.DataFrame,
    tier_label: str,
    k: int = 10,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Causal weekly capped-budget comparison using decision-date data only BEFORE execution/outcome attachment."""
    el = elig_causal.sort_values(["symbol", "date"]).copy()
    el["date"] = pd.to_datetime(el["date"])
    fridays = sorted(d for d in el["date"].unique() if pd.Timestamp(d).dayofweek == 4)
    if not fridays:
        fridays = sorted(el["date"].unique())
    sub = el[el["date"].isin(fridays)].copy()

    selector_specs: List[Tuple[str, pd.DataFrame, str, Sequence[str]]] = []
    for arm in rsf.ARM_ORDER:
        sa = sig_causal[sig_causal["strategy"] == arm]
        sym_sigs = {str(s): list(zip(g["sess_idx"].astype(int), g["rs_line_ratio"].astype(float))) for s, g in sa.groupby("symbol")}
        arm_rows = []
        for fdt, fgrp in sub.groupby("date"):
            f_sess = int(fgrp["sess_idx"].iloc[0])
            for r in fgrp.itertuples(index=False):
                ev_list = sym_sigs.get(str(r.symbol), [])
                best_ratio = np.nan
                for e_sess, ratio_v in ev_list:
                    if 0 <= (f_sess - e_sess) <= 4 and np.isfinite(ratio_v):
                        best_ratio = ratio_v
                if np.isfinite(best_ratio):
                    d_row = r._asdict()
                    d_row["_rs_ratio_score"] = float(best_ratio)
                    arm_rows.append(d_row)
        if arm_rows:
            selector_specs.append((arm, pd.DataFrame(arm_rows), "_rs_ratio_score", ("adt50m",)))

    sma_ok = sub["sma200"].notna() & (sub["close"] > sub["sma200"])
    c_rs = sub[sma_ok & sub["ret_252"].notna()].copy()
    c_r21 = sub[sma_ok & sub["ret_21"].notna()].copy()
    if not c_rs.empty:
        selector_specs.append(("CTRL_STATIC_RS252", c_rs, "ret_252", ("adt50m",)))
    if not c_r21.empty:
        selector_specs.append(("CTRL_RECENT_RET21", c_r21, "ret_21", ("adt50m",)))

    return evaluate_weekly_capped_suite_v2(
        selector_specs,
        outcomes_df=elig_out,
        common_required_selectors=("L01_RSLINE_LEAD", "L00_PRICE_BO", "L02_SIMUL_BO", "CTRL_STATIC_RS252"),
        tier_label=tier_label,
        budget_k=k,
        min_common_picks=3,
        eval_try_next=True,
    )


def _evaluate_missed_tm_capture(
    elig_out: pd.DataFrame,
    sig_out: pd.DataFrame,
    tm_nat: TrendMomentumPITStrategy,
    tm_uni: Dict[str, pd.DataFrame],
    sched_tm: Sequence[pd.Timestamp],
    cfg: BacktestConfig,
    btbl: pd.DataFrame,
    tier_label: str,
    return_details: bool = False,
) -> pd.DataFrame | Dict[str, pd.DataFrame]:
    return evaluate_missed_tm_capture_v2(
        elig_out, sig_out, tm_nat, tm_uni, sched_tm, cfg, btbl, tier_label,
        horizons=(252, 504), target_mult=2.0, early_ext_col="ext_low252_pct", early_ext_threshold=0.50,
        return_details=return_details,
    )


class _TrendMomRSLineOverlay(TrendMomentumPITStrategy):
    def __init__(self, config: Any, benchmark: pd.Series, rsl_map: Dict[Tuple[str, pd.Timestamp], float]):
        super().__init__(config=config, benchmark=benchmark, use_regime=True)
        self._rsl_map = rsl_map

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        base = super().select_entry_candidates(universe, decision_date, current_holdings, config)
        if base.empty or len(base) == 1:
            return base
        out = base.copy()
        dt = pd.Timestamp(decision_date)
        out["mom_6m"] = _extract_score_at_date(universe, out.index, decision_date, "mom_6m")
        rsl_vals = pd.Series([self._rsl_map.get((str(s), dt), -0.5) for s in out.index], index=out.index, dtype=float)
        out["overlay_score"] = 0.5 * out["mom_6m"].rank(pct=True) + 0.5 * rsl_vals.rank(pct=True)
        out["_sym"] = out.index.astype(str)
        out = out.sort_values(["overlay_score", "mom_6m", "turnover_50d", "_sym"], ascending=[False, False, False, True]).drop(columns=["_sym"])
        out["rank"] = np.arange(1, len(out) + 1)
        out.index.name = None
        return out


class _MinerviniRSLineOverlay(MinerviniStrategy):
    def __init__(self, config: Any, benchmark: pd.Series, rsl_map: Dict[Tuple[str, pd.Timestamp], float]):
        super().__init__(config=config, benchmark=benchmark, use_regime=True)
        self._rsl_map = rsl_map

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        base = super().select_entry_candidates(universe, decision_date, current_holdings, config)
        if base.empty or len(base) == 1:
            return base
        out = base.copy()
        dt = pd.Timestamp(decision_date)
        out["change_126"] = _extract_score_at_date(universe, out.index, decision_date, "change_126")
        rsl_vals = pd.Series([self._rsl_map.get((str(s), dt), -0.5) for s in out.index], index=out.index, dtype=float)
        out["overlay_score"] = 0.5 * out["change_126"].rank(pct=True) + 0.5 * rsl_vals.rank(pct=True)
        out["_sym"] = out.index.astype(str)
        out = out.sort_values(["overlay_score", "change_126", "turnover_50d", "_sym"], ascending=[False, False, False, True]).drop(columns=["_sym"])
        out["rank"] = np.arange(1, len(out) + 1)
        out.index.name = None
        return out


def run_phase1(smoke: bool = False, reuse_prepared: bool = True) -> Path:
    t0 = time.time()
    out_dir = OUT_ROOT / ("smoke_phase1" if smoke else "phase1_2022_2026")
    out_dir.mkdir(parents=True, exist_ok=True)
    prep_dir = out_dir / "_prepared"
    prep_dir.mkdir(parents=True, exist_ok=True)

    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= "2020-06-01") & (panel["date"] <= "2026-10-30")].sort_values(["symbol", "date"]).reset_index(drop=True)
    if smoke:
        top_syms = panel[panel["date"] >= "2022-01-01"].groupby("symbol")["turnover"].median().nlargest(120).index.tolist()
        panel = panel[panel["symbol"].isin(top_syms)].copy()

    bench = load_benchmark_close()
    b_sub = bench[(bench.index >= "2020-01-01") & (bench.index <= "2026-10-30")]
    auth_cal = np.sort(np.unique(np.concatenate([pd.to_datetime(b_sub.index).to_numpy(), panel["date"].unique()])))
    btbl = rsf.compute_benchmark_table(b_sub, exchange_dates=auth_cal)
    ex_dates = np.sort(btbl["date"].unique())

    feat_sig = {
        "panel_sha256": sha256_file(V2_PANEL),
        "features_sha256": sha256_file(STUDY_DIR / "features.py"),
        "eligibility_sha256": sha256_file(REPO_ROOT / "research/eval_v2/eligibility.py"),
        "horizons_sha256": sha256_file(REPO_ROOT / "research/eval_v2/horizons.py"),
    }
    if smoke:
        feat_sig["smoke"] = True

    feat_p, feat_meta_p = prep_dir / "feat_all.parquet", prep_dir / "feat_manifest.json"
    if reuse_prepared and feat_meta_p.exists() and feat_p.exists() and json.loads(feat_meta_p.read_text(encoding="utf-8")) == feat_sig:
        print(f"Reusing hash-verified Track 3 features from {feat_p}...", flush=True)
        feat = pd.read_parquet(feat_p)
        feat["date"] = pd.to_datetime(feat["date"])
    else:
        print(f"Computing Track 3 features ({panel['symbol'].nunique()} syms, smoke={smoke})...", flush=True)
        parts = [rsf.compute_symbol_rsline_features(g, btbl) for _, g in panel.groupby("symbol", sort=False) if len(g) >= rsf.MIN_HIST]
        feat = pd.concat(parts, ignore_index=True)
        feat = rsf.attach_broad_eq_rs_rank(feat)
        feat = _assign_strata(feat)
        feat.to_parquet(feat_p, index=False)
        feat_meta_p.write_text(json.dumps(feat_sig, indent=2), encoding="utf-8")

    out_sig = {
        **feat_sig,
        "protocol_sha256": sha256_file(STUDY_DIR / "PROTOCOL.md"),
        "lead_time_sha256": sha256_file(STUDY_DIR / "lead_time.py"),
        "horizons": list(HORIZONS),
        "non_eq_policy": "quarantine",
    }
    out_p, out_meta_p = prep_dir / "out_win.parquet", prep_dir / "out_manifest.json"
    if reuse_prepared and out_meta_p.exists() and out_p.exists() and json.loads(out_meta_p.read_text(encoding="utf-8")) == out_sig:
        print(f"Reusing hash-verified outcomes from {out_p}...", flush=True)
        out_win = pd.read_parquet(out_p)
        out_win["date"] = pd.to_datetime(out_win["date"])
    else:
        ev_tmp = feat[(feat["date"] >= "2022-01-01") & (feat["date"] <= "2026-10-30")]
        cand_syms = set(ev_tmp.loc[ev_tmp["base_elig"] & (ev_tmp["adt50m"] >= rsf.MIN_ADT_PRIMARY), "symbol"].astype(str))
        print(f"Attaching exact v2 outcomes across {len(cand_syms)} liquid symbols...", flush=True)
        outcomes = attach_exact_outcomes_v2(
            panel[panel["symbol"].isin(cand_syms)],
            exchange_dates=ex_dates,
            horizons=HORIZONS,
            slippage_pct=0.002,
            ended_grace_days=25,
            max_hold_gap_sessions=10,
            non_eq_policy="quarantine",
        )
        out_win = outcomes[outcomes["date"] >= "2022-01-01"].copy()
        out_win.to_parquet(out_p, index=False)
        out_meta_p.write_text(json.dumps(out_sig, indent=2), encoding="utf-8")

    ev_win = feat[(feat["date"] >= "2022-01-01") & (feat["date"] <= "2026-10-30")].copy()

    print("Preparing full-universe production TrendMomentumPIT & Minervini indicators...", flush=True)
    cfg = BacktestConfig()
    b_series = bench.astype(float)
    uni_raw = {str(s): g.sort_values("date").reset_index(drop=True) for s, g in panel.groupby("symbol", sort=False)}
    tm_nat = TrendMomentumPITStrategy(config=cfg, benchmark=b_series, use_regime=True)
    mn_nat = MinerviniStrategy(config=cfg, benchmark=b_series, use_regime=True)
    tm_uni = {s: tm_nat.compute_indicators(df, cfg) for s, df in uni_raw.items()}
    mn_uni = {s: mn_nat.compute_indicators(df, cfg) for s, df in uni_raw.items()}
    all_dts = sorted({pd.Timestamp(d) for df in uni_raw.values() for d in df["date"]})
    sched_tm = sorted(set(tm_nat.get_rebalance_schedule(all_dts, pd.to_datetime("2022-01-01"), pd.to_datetime("2026-10-30"), cfg).values()))
    sched_mn = sorted(set(mn_nat.get_rebalance_schedule(all_dts, pd.to_datetime("2022-01-01"), pd.to_datetime("2026-10-30"), cfg).values()))

    all_stand, all_ann, all_matched, all_bal, all_eqb, all_eqb_picks, all_cap, all_status, all_lt = [], [], [], [], [], [], [], [], []
    ep_ledgers, tm_ledgers = [], []
    for tier_lbl, min_adt in (("3Cr", rsf.MIN_ADT_PRIMARY), ("10Cr", rsf.MIN_ADT_ROBUST)):
        print(f"Evaluating Track 3 tier {tier_lbl}...", flush=True)
        elig_sub = ev_win[(ev_win["base_elig"] == True) & (ev_win["adt50m"] >= min_adt)].copy()
        elig_out = elig_sub.merge(
            out_win.drop(columns=[c for c in out_win.columns if c in elig_sub.columns and c not in ("symbol", "date")]),
            on=["symbol", "date"], how="inner",
        )
        sigs = rsf.extract_dedup_track3_signals(feat, btbl["date"], min_adt=min_adt, cooldown_bars=rsf.COOLDOWN_SESSIONS)
        sig_out = sigs.merge(
            elig_out.drop(columns=[c for c in sigs.columns if c in elig_out.columns and c not in ("symbol", "date")]),
            on=["symbol", "date"], how="inner",
        )
        sig_out["signal_id"] = [f"{r.strategy}|{r.symbol}|{pd.Timestamp(r.signal_date).strftime('%Y-%m-%d')}" for r in sig_out.itertuples(index=False)]

        all_lt.append(_summarize_lead_time(feat[feat["date"] >= "2022-01-01"], sigs, ex_dates, tier_lbl))
        all_status.append(_status_diagnostics(sig_out, HORIZONS).assign(tier=tier_lbl))
        all_stand.append(_summarize_standalone(sig_out, elig_out, tier_lbl))
        all_ann.append(_summarize_annual_and_regime(sig_out, elig_out, tier_lbl))
        m_df, b_df = _run_matched_suite(sig_out, elig_out, tier_lbl)
        if not m_df.empty:
            all_matched.append(m_df)
        if not b_df.empty:
            all_bal.append(b_df)
        eqb_df, eqb_picks = _run_equal_budget_weekly(elig_sub, elig_out, sigs, tier_lbl, k=10)
        all_eqb.append(eqb_df)
        if not eqb_picks.empty:
            all_eqb_picks.append(eqb_picks)
        cap_res = _evaluate_missed_tm_capture(elig_out, sig_out, tm_nat, tm_uni, sched_tm, cfg, btbl, tier_lbl, return_details=True)
        all_cap.append(cap_res["summary_df"])
        if not cap_res["episodes_df"].empty:
            ep_ledgers.append(cap_res["episodes_df"])
        if not cap_res["tm_capture_df"].empty:
            tm_ledgers.append(cap_res["tm_capture_df"])

    print("Evaluating production candidate-ranking overlays (A_TM_RSLINE, A_MIN_RSLINE)...", flush=True)
    rsl_lk = feat.loc[feat["rsline_overlay_score"].notna(), ["symbol", "date", "rsline_overlay_score"]]
    rsl_map = {(str(r.symbol), pd.Timestamp(r.date)): float(r.rsline_overlay_score) for r in rsl_lk.itertuples(index=False)}
    tm_ov = _TrendMomRSLineOverlay(config=cfg, benchmark=b_series, rsl_map=rsl_map)
    mn_ov = _MinerviniRSLineOverlay(config=cfg, benchmark=b_series, rsl_map=rsl_map)

    min_panel_req = 100
    tm_sum, tm_del, tm_picks = evaluate_rank_overlay_diagnostics_v2(
        tm_nat, tm_ov, tm_uni, tm_uni, out_win, sched_tm, cfg, budgets=(5, 10, 15), horizons=(20, 60, 126, 252),
        label="A_TM_RSLINE", min_full_panel_symbols=min_panel_req, return_details=True,
    )
    mn_sum, mn_del, mn_picks = evaluate_rank_overlay_diagnostics_v2(
        mn_nat, mn_ov, mn_uni, mn_uni, out_win, sched_mn, cfg, budgets=(5, 10, 15), horizons=(20, 60, 126, 252),
        label="A_MIN_RSLINE", min_full_panel_symbols=min_panel_req, return_details=True,
    )

    ledger_dir = out_dir / "_ledgers"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    if all_eqb_picks:
        eqp = pd.concat(all_eqb_picks, ignore_index=True)
        keep_eq_cols = [c for c in ("tier", "selector", "date", "symbol", "intended_rank", "exec_ok", "entry_reject_reason", "in_common_sample", "ret_write_off_20d", "ret_write_off_60d", "ret_write_off_252d", "touch_2x_252d", "status_252d") if c in eqp.columns]
        eqp[keep_eq_cols].to_csv(ledger_dir / "weekly_intended_picks.csv.gz", index=False, compression="gzip")
    if ep_ledgers:
        pd.concat(ep_ledgers, ignore_index=True).to_csv(ledger_dir / "multibagger_episodes.csv.gz", index=False, compression="gzip")
    if tm_ledgers:
        pd.concat(tm_ledgers, ignore_index=True).to_csv(ledger_dir / "tm_episode_capture.csv.gz", index=False, compression="gzip")
    ov_p_all = pd.concat([d for d in (tm_picks, mn_picks) if not d.empty], ignore_index=True)
    if not ov_p_all.empty:
        ov_p_all.to_csv(ledger_dir / "overlay_intended_picks.csv.gz", index=False, compression="gzip")

    pd.concat([d for d in all_lt if not d.empty], ignore_index=True).to_csv(out_dir / "lead_time_summary.csv", index=False) if any(not d.empty for d in all_lt) else pd.DataFrame().to_csv(out_dir / "lead_time_summary.csv", index=False)
    pd.concat([d for d in all_stand if not d.empty], ignore_index=True).to_csv(out_dir / "standalone_summary.csv", index=False)
    pd.concat([d for d in all_ann if not d.empty], ignore_index=True).to_csv(out_dir / "annual_and_regime_stability.csv", index=False)
    if all_matched:
        matched_df = pd.concat(all_matched, ignore_index=True)
        matched_df = benjamini_hochberg_family(matched_df, family_cols=["tier", "comparator"], p_col="p_val", out_col="bh_q")
        matched_df.to_csv(out_dir / "matched_comparisons.csv", index=False)
    if all_bal:
        pd.concat(all_bal, ignore_index=True).to_csv(out_dir / "matched_covariate_balance.csv", index=False)
    pd.concat([d for d in all_eqb if not d.empty], ignore_index=True).to_csv(out_dir / "equal_budget_weekly.csv", index=False)
    pd.concat([d for d in all_cap if not d.empty], ignore_index=True).to_csv(out_dir / "multibagger_and_missed_tm_capture.csv", index=False)
    pd.concat([d for d in all_status if not d.empty], ignore_index=True).to_csv(out_dir / "horizon_status_diagnostics.csv", index=False)
    pd.concat([d for d in (tm_sum, mn_sum) if not d.empty], ignore_index=True).to_csv(out_dir / "overlay_summary.csv", index=False)
    pd.concat([d for d in (tm_del, mn_del) if not d.empty], ignore_index=True).to_csv(out_dir / "overlay_deltas.csv", index=False)

    manifest = {
        "study": "rs_line_leadership_2026_12_phase1",
        "smoke": bool(smoke),
        **out_sig,
        "matching_sha256": sha256_file(REPO_ROOT / "research/eval_v2/matching.py"),
        "multibagger_sha256": sha256_file(REPO_ROOT / "research/eval_v2/multibagger.py"),
        "overlay_parity_sha256": sha256_file(REPO_ROOT / "research/eval_v2/overlay_parity.py"),
        "selection_sha256": sha256_file(REPO_ROOT / "research/eval_v2/selection.py"),
        "inference_sha256": sha256_file(REPO_ROOT / "research/eval_v2/inference.py"),
        "runner_sha256": sha256_file(STUDY_DIR / "run_phase1_study.py"),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Completed Track 3 run (smoke={smoke}) in {manifest['elapsed_sec']}s -> {out_dir}", flush=True)
    return out_dir


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--no-reuse", action="store_true")
    args = ap.parse_args()
    run_phase1(smoke=args.smoke, reuse_prepared=not args.no_reuse)
