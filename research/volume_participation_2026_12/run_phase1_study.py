"""Track 2 Phase 1 Study: HV1 / HT1 Exceptional Volume & Turnover Participation (2022-01 to 2026-10).

Uses frozen causal features (`volume_participation_2026_12/features.py`), frozen protocol (`PROTOCOL.md`),
`research/eval_v2/` evaluation suite, hash-verified `_prepared/` intermediate artifacts, and full-universe
production rank overlay diagnostics (`A_TM_HV1`, `A_MIN_HV1`).
"""
from __future__ import annotations

import argparse
import hashlib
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
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from evaluate_signals import V2_PANEL, load_benchmark_close, sha256_file
from research.emerging_leadership_2026_12.features import _extract_score_at_date
from research.eval_v2 import (
    attach_exact_outcomes_v2,
    benjamini_hochberg_family,
    dependence_aware_inference,
    evaluate_missed_tm_capture_v2,
    evaluate_rank_overlay_diagnostics_v2,
    evaluate_weekly_capped_suite_v2,
    finite_cluster_bootstrap_ci,
    match_controls_v2,
    tail_concentration_summary,
)
from research.volume_participation_2026_12 import features as vf

OUT_ROOT = REPO_ROOT / "results" / "research" / "volume_participation_2026_12"
HORIZONS: Tuple[int, ...] = (5, 10, 20, 40, 60, 126, 252, 504)


def _assign_strata(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["ym"] = pd.to_datetime(out["date"]).dt.to_period("M").astype(str)
    out["log_adt50m"] = np.log10(np.clip(out["adt50m"].to_numpy(float), 1.0, None))
    out["rs_t"] = np.nan
    m = out["ret_252"].notna()
    if m.any():
        out.loc[m, "rs_t"] = (
            out.loc[m].groupby("date")["ret_252"]
            .rank(pct=True, method="average").mul(3).apply(np.ceil).clip(1, 3)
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


def _summarize_standalone(sig_out: pd.DataFrame, elig_out: pd.DataFrame, tier_label: str) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    # Include secondary descriptive subset V01_PANEL_MAX_VOL (explicitly labeled available-history 2006-2026)
    v01_pm = sig_out[(sig_out["strategy"] == "V01_HV1") & (sig_out["is_panel_max_vol"] == True)].copy()
    v01_pm["strategy"] = "V01_PANEL_MAX_VOL_2006_2026"
    work = pd.concat([sig_out, v01_pm], ignore_index=True)
    arm_list = list(vf.ARM_ORDER) + ["V01_PANEL_MAX_VOL_2006_2026"]

    bm_cache: Dict[str, pd.Series] = {}
    for H in HORIZONS:
        for pref in ("ret_mature", "ret_last_close", "ret_write_off"):
            col = f"{pref}_{H}d"
            bm_cache[col] = elig_out[elig_out[col].notna()].groupby("date")[col].mean()

    for arm in arm_list:
        sa = work[work["strategy"] == arm].copy()
        if sa.empty:
            continue
        for H in HORIZONS:
            st_col = f"status_{H}d"
            rm_col, rlc_col, rwo_col = f"ret_mature_{H}d", f"ret_last_close_{H}d", f"ret_write_off_{H}d"
            mat = sa[sa[rm_col].notna()].copy()
            bnd = sa[sa[rlc_col].notna()].copy()
            mat["exc_mat"] = (mat[rm_col] - mat["signal_date"].map(bm_cache[rm_col])) * 100.0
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
            rec: Dict[str, Any] = {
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
            }
            rows.append(rec)

    res = pd.DataFrame(rows)
    res = benjamini_hochberg_family(res, family_cols=["tier"], p_col="p_val_wo_dep", out_col="bh_q_wo_dep")
    return res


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
        for arm in vf.ARM_ORDER:
            sa = work[work["strategy"] == arm]
            for sval, g in sa.groupby(col_s):
                rec: Dict[str, Any] = {
                    "tier": tier_label, "slice_type": slice_type, "slice_val": str(sval),
                    "arm": arm, "signals_n": int(len(g)), "unique_syms": int(g["symbol"].nunique()),
                }
                for H in (20, 60, 252):
                    lc = g[f"ret_last_close_{H}d"]
                    wo = g[f"ret_write_off_{H}d"]
                    m_lc = lc.notna()
                    rec[f"mat_{H}d_n"] = int(g[f"ret_mature_{H}d"].notna().sum())
                    rec[f"mean_wo_{H}d_pct"] = round(float(wo.dropna().mean() * 100.0), 3) if wo.notna().any() else np.nan
                    rec[f"exc_lc_{H}d_pct"] = round(float(((lc - g["signal_date"].map(bm[H][0])).dropna()).mean() * 100.0), 3) if m_lc.any() else np.nan
                    rec[f"exc_wo_{H}d_pct"] = round(float(((wo - g["signal_date"].map(bm[H][1])).dropna()).mean() * 100.0), 3) if wo.notna().any() else np.nan
                rec["touch_2x_252d_pct"] = round(float(g["touch_2x_252d"].dropna().mean() * 100.0), 2) if g["touch_2x_252d"].notna().any() else np.nan
                rows.append(rec)
    return pd.DataFrame(rows)


def _run_matched_suite(
    sig_out: pd.DataFrame, elig_out: pd.DataFrame, tier_label: str, collect_ledger: Optional[List[pd.DataFrame]] = None
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    cal_cols = ["ret_1d", "ret_21", "ret_63", "ret_252", "vol_63", "log_adt50m"]
    bal_cols = cal_cols + ["hist_n"]
    match_horizons = (5, 20, 60, 126, 252)
    out_needed = [f"{sc}_{H}d" for H in match_horizons for sc in ("ret_mature", "ret_last_close", "ret_write_off")]
    req_sig_cols = [c for c in dict.fromkeys(["strategy", "symbol", "date", "signal_date", "signal_id", "sess_idx", "_dt", "pos_day", "rs_t"] + bal_cols + out_needed) if c in sig_out.columns]
    req_el_cols = [c for c in dict.fromkeys(["symbol", "date", "sess_idx", "_dt", "pos_day", "rs_t", "sig_v00_rvol2"] + bal_cols + out_needed) if c in elig_out.columns]

    elig_m = elig_out[req_el_cols].copy()
    elig_m["_dt"] = pd.to_datetime(elig_m["date"])
    elig_rvol = elig_m[elig_m["sig_v00_rvol2"] == True].copy()
    rvol_raw_cal = {"ret_1d": 0.015, "ret_21": 0.05, "ret_252": 0.15, "vol_63": 0.10, "log_adt50m": 0.35}

    hv1_raw_df = elig_out.loc[elig_out["sig_v01_hv1"] == True, ["symbol", "date"]]
    hv1_raw_keys = set(zip(hv1_raw_df["symbol"].astype(str), pd.to_datetime(hv1_raw_df["date"])))

    specs = [
        ("DATE_CALIPER_Z035", elig_m, False, ["_dt"], cal_cols, {c: 0.35 for c in cal_cols}, None, 5),
        ("DATE_CALIPER_Z050", elig_m, False, ["_dt"], cal_cols, {c: 0.50 for c in cal_cols}, None, 5),
        ("DATE_RVOL2_MATCH", elig_rvol, True, ["_dt", "pos_day"], ["ret_1d", "ret_21", "ret_252", "vol_63", "log_adt50m"], None, rvol_raw_cal, 5),
        ("DATE_RS3_POS_MATCH", elig_m, False, ["_dt", "pos_day", "rs_t"], None, None, None, None),
    ]

    out_rows: List[Dict[str, Any]] = []
    bal_rows: List[Dict[str, Any]] = []
    for arm in ("V01_HV1", "V02_HT1", "V03_HV1_POS_DCR40", "V04_PERSIST_10D"):
        raw_df = elig_out.loc[elig_out[vf.ARM_RAW_COL[arm]] == True, ["symbol", "date"]]
        raw_keys = set(zip(raw_df["symbol"].astype(str), pd.to_datetime(raw_df["date"])))
        sa = sig_out.loc[sig_out["strategy"] == arm, req_sig_cols].copy()
        sa["_dt"] = pd.to_datetime(sa["signal_date"])

        for cname, ctrl_pool, incl_hv1, mcols, dcols, zc, rc, knn in specs:
            rk = (raw_keys | hv1_raw_keys) if incl_hv1 else raw_keys
            res = match_controls_v2(
                sa, ctrl_pool, match_cols=mcols, raw_treatment_keys=rk,
                distance_cols=dcols, z_calipers=zc, raw_calipers=rc, k_neighbors=knn,
                balance_cols=bal_cols, smd_threshold=0.10, eval_horizons=match_horizons,
                return_signal_outcomes=(collect_ledger is not None and cname == "DATE_CALIPER_Z035"),
            )
            if collect_ledger is not None and cname == "DATE_CALIPER_Z035" and not res["signal_outcomes_df"].empty:
                sl = res["signal_outcomes_df"].copy()
                sl["tier"] = tier_label
                sl["arm"] = arm
                sl["comparator"] = cname
                collect_ledger.append(sl)
            bt = res["balance"]["cov_table"]
            if not bt.empty:
                for br in bt.to_dict("records"):
                    bal_rows.append({
                        "tier": tier_label, "arm": arm, "comparator": cname,
                        "coverage_pct": res["coverage_pct"], "matched_n": res["matched_n"],
                        "ess": res["effective_control_n"], "balance_status": res["balance"]["balance_status"], **br,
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
                    "coverage_pct": res["coverage_pct"], "unique_controls": res["unique_controls"],
                    "ess": res["effective_control_n"], "max_w_pct": res["max_control_weight_share_pct"],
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
    for arm in vf.ARM_ORDER:
        sa = sig_causal[sig_causal["strategy"] == arm]
        sym_sigs = {str(s): list(zip(g["sess_idx"].astype(int), g["rvol_50"].astype(float))) for s, g in sa.groupby("symbol")}
        arm_rows = []
        for fdt, fgrp in sub.groupby("date"):
            f_sess = int(fgrp["sess_idx"].iloc[0])
            for r in fgrp.itertuples(index=False):
                ev_list = sym_sigs.get(str(r.symbol), [])
                best_rv = np.nan
                for e_sess, rv in ev_list:
                    if 0 <= (f_sess - e_sess) <= 4:
                        best_rv = rv
                if np.isfinite(best_rv):
                    d_row = r._asdict()
                    d_row["_rvol_score"] = float(best_rv)
                    arm_rows.append(d_row)
        if arm_rows:
            selector_specs.append((arm, pd.DataFrame(arm_rows), "_rvol_score", ("adt50m",)))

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
        common_required_selectors=("V01_HV1", "V02_HT1", "V03_HV1_POS_DCR40", "V04_PERSIST_10D", "BRK_250", "CTRL_STATIC_RS252"),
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


class _TrendMomHV1Overlay(TrendMomentumPITStrategy):
    def __init__(self, config: Any, benchmark: pd.Series, hv1_map: Dict[Tuple[str, pd.Timestamp], float]):
        super().__init__(config=config, benchmark=benchmark, use_regime=True)
        self._hv1_map = hv1_map

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        base = super().select_entry_candidates(universe, decision_date, current_holdings, config)
        if base.empty or len(base) == 1:
            return base
        out = base.copy()
        dt = pd.Timestamp(decision_date)
        out["mom_6m"] = _extract_score_at_date(universe, out.index, decision_date, "mom_6m")
        hv_vals = pd.Series([self._hv1_map.get((str(s), dt), 0.0) for s in out.index], index=out.index, dtype=float)
        # Preserve 100% candidate set parity; boost candidates with recent trailing-63d HV1 participation
        out["overlay_score"] = 0.5 * out["mom_6m"].rank(pct=True) + 0.5 * hv_vals.rank(pct=True)
        out["_sym"] = out.index.astype(str)
        out = out.sort_values(["overlay_score", "mom_6m", "turnover_50d", "_sym"], ascending=[False, False, False, True]).drop(columns=["_sym"])
        out["rank"] = np.arange(1, len(out) + 1)
        out.index.name = None
        return out


class _MinerviniHV1Overlay(MinerviniStrategy):
    def __init__(self, config: Any, benchmark: pd.Series, hv1_map: Dict[Tuple[str, pd.Timestamp], float]):
        super().__init__(config=config, benchmark=benchmark, use_regime=True)
        self._hv1_map = hv1_map

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        base = super().select_entry_candidates(universe, decision_date, current_holdings, config)
        if base.empty or len(base) == 1:
            return base
        out = base.copy()
        dt = pd.Timestamp(decision_date)
        out["change_126"] = _extract_score_at_date(universe, out.index, decision_date, "change_126")
        hv_vals = pd.Series([self._hv1_map.get((str(s), dt), 0.0) for s in out.index], index=out.index, dtype=float)
        out["overlay_score"] = 0.5 * out["change_126"].rank(pct=True) + 0.5 * hv_vals.rank(pct=True)
        out["_sym"] = out.index.astype(str)
        out = out.sort_values(["overlay_score", "change_126", "turnover_50d", "_sym"], ascending=[False, False, False, True]).drop(columns=["_sym"])
        out["rank"] = np.arange(1, len(out) + 1)
        out.index.name = None
        return out


def run_phase1(smoke: bool = False, reuse_prepared: bool = True, versioned_out: bool = True) -> Path:
    t0 = time.time()
    out_dir = OUT_ROOT / ("smoke_phase1" if smoke else ("phase1_2022_2026_v2" if versioned_out else "phase1_2022_2026"))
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
    btbl = vf.compute_benchmark_regime_table(bench[bench.index >= "2020-01-01"])
    ex_dates = np.sort(btbl["date"].unique())

    feat_sig = {
        "panel_sha256": sha256_file(V2_PANEL),
        "features_sha256": sha256_file(STUDY_DIR / "features.py"),
        "eligibility_sha256": sha256_file(REPO_ROOT / "research/eval_v2/eligibility.py"),
        "protocol_sha256": sha256_file(STUDY_DIR / "PROTOCOL.md"),
    }
    if smoke:
        feat_sig["smoke"] = True

    feat_p, feat_meta_p = prep_dir / "feat_all.parquet", prep_dir / "feat_manifest.json"
    hist_feat_p = OUT_ROOT / "phase1_2022_2026" / "_prepared" / "feat_all.parquet"
    hist_feat_meta = OUT_ROOT / "phase1_2022_2026" / "_prepared" / "feat_manifest.json"
    if reuse_prepared and feat_meta_p.exists() and feat_p.exists() and json.loads(feat_meta_p.read_text(encoding="utf-8")) == feat_sig:
        print(f"Reusing hash-verified Track 2 features from {feat_p}...", flush=True)
        feat = pd.read_parquet(feat_p)
        feat["date"] = pd.to_datetime(feat["date"])
    elif (not smoke) and reuse_prepared and hist_feat_meta.exists() and hist_feat_p.exists() and json.loads(hist_feat_meta.read_text(encoding="utf-8")) == feat_sig:
        print(f"Reusing hash-verified historical Track 2 features from {hist_feat_p}...", flush=True)
        feat = pd.read_parquet(hist_feat_p)
        feat["date"] = pd.to_datetime(feat["date"])
    else:
        print(f"Computing Track 2 features ({panel['symbol'].nunique()} syms, smoke={smoke})...", flush=True)
        feat = pd.concat([vf.compute_symbol_volume_features(g, btbl) for _, g in panel.groupby("symbol", sort=False)], ignore_index=True)
        feat.to_parquet(feat_p, index=False)
        feat_meta_p.write_text(json.dumps(feat_sig, indent=2), encoding="utf-8")

    out_sig = {
        **feat_sig,
        "horizons_sha256": sha256_file(REPO_ROOT / "research/eval_v2/horizons.py"),
        "horizons": list(HORIZONS),
        "non_eq_policy": "quarantine",
    }
    out_p, out_meta_p = prep_dir / "out_win.parquet", prep_dir / "out_manifest.json"
    if reuse_prepared and out_meta_p.exists() and out_p.exists() and json.loads(out_meta_p.read_text(encoding="utf-8")) == out_sig:
        print(f"Reusing hash-verified Track 2 outcomes from {out_p}...", flush=True)
        out_win = pd.read_parquet(out_p)
        out_win["date"] = pd.to_datetime(out_win["date"])
    else:
        ev_tmp = feat[(feat["date"] >= "2022-01-01") & (feat["date"] <= "2026-10-30")]
        cand_syms = set(ev_tmp.loc[ev_tmp["base_elig"] & (ev_tmp["adt50m"] >= vf.MIN_ADT_PRIMARY), "symbol"].astype(str))
        print(f"Attaching exact v2 exchange-calendar outcomes across {len(cand_syms)} liquid symbols...", flush=True)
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

    # Precompute production TrendMomentumPIT & Minervini indicators on FULL universe once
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

    all_stand, all_ann, all_matched, all_bal, all_eqb, all_eqb_picks, all_cap, all_status = [], [], [], [], [], [], [], []
    ep_ledgers, tm_ledgers, match_ledgers = [], [], []
    for tier_lbl, min_adt in (("3Cr", vf.MIN_ADT_PRIMARY), ("10Cr", vf.MIN_ADT_ROBUST)):
        print(f"Evaluating Track 2 tier {tier_lbl}...", flush=True)
        elig_sub = _assign_strata(ev_win[(ev_win["base_elig"] == True) & (ev_win["adt50m"] >= min_adt)].copy())
        elig_out = elig_sub.merge(
            out_win.drop(columns=[c for c in out_win.columns if c in elig_sub.columns and c not in ("symbol", "date")]),
            on=["symbol", "date"],
            how="inner",
        )

        sigs = vf.extract_dedup_track2_signals(ev_win, btbl["date"], min_adt=min_adt, cooldown_bars=vf.COOLDOWN_SESSIONS)
        sig_out = sigs.merge(
            elig_out.drop(columns=[c for c in sigs.columns if c in elig_out.columns and c not in ("symbol", "date")]),
            on=["symbol", "date"],
            how="inner",
        )
        sig_out["signal_id"] = [f"{r.strategy}|{r.symbol}|{pd.Timestamp(r.signal_date).strftime('%Y-%m-%d')}" for r in sig_out.itertuples(index=False)]

        all_status.append(_status_diagnostics(sig_out, HORIZONS).assign(tier=tier_lbl))
        all_stand.append(_summarize_standalone(sig_out, elig_out, tier_lbl))
        all_ann.append(_summarize_annual_and_regime(sig_out, elig_out, tier_lbl))
        m_df, b_df = _run_matched_suite(sig_out, elig_out, tier_lbl, collect_ledger=match_ledgers)
        all_matched.append(m_df)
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

    print("Evaluating production candidate-ranking overlays (A_TM_HV1, A_MIN_HV1)...", flush=True)
    hv_lk = feat.loc[feat["hv1_rvol_63_causal"] > 0, ["symbol", "date", "hv1_rvol_63_causal"]]
    hv1_map = {(str(r.symbol), pd.Timestamp(r.date)): float(r.hv1_rvol_63_causal) for r in hv_lk.itertuples(index=False)}
    tm_ov = _TrendMomHV1Overlay(config=cfg, benchmark=b_series, hv1_map=hv1_map)
    mn_ov = _MinerviniHV1Overlay(config=cfg, benchmark=b_series, hv1_map=hv1_map)

    min_panel_req = 100 if not smoke else 50
    tm_sum, tm_del, tm_picks = evaluate_rank_overlay_diagnostics_v2(
        tm_nat, tm_ov, tm_uni, tm_uni, out_win, sched_tm, cfg, budgets=(5, 10, 15), horizons=(20, 60, 126, 252),
        label="A_TM_HV1", min_full_panel_symbols=min_panel_req, return_details=True,
    )
    mn_sum, mn_del, mn_picks = evaluate_rank_overlay_diagnostics_v2(
        mn_nat, mn_ov, tm_uni, mn_uni, out_win, sched_mn, cfg, budgets=(5, 10, 15), horizons=(20, 60, 126, 252),
        label="A_MIN_HV1", min_full_panel_symbols=min_panel_req, return_details=True,
    ) if False else evaluate_rank_overlay_diagnostics_v2(
        mn_nat, mn_ov, mn_uni, mn_uni, out_win, sched_mn, cfg, budgets=(5, 10, 15), horizons=(20, 60, 126, 252),
        label="A_MIN_HV1", min_full_panel_symbols=min_panel_req, return_details=True,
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
    if match_ledgers:
        pd.concat(match_ledgers, ignore_index=True).to_csv(ledger_dir / "matched_signal_outcomes.csv.gz", index=False, compression="gzip")

    pd.concat(all_stand, ignore_index=True).to_csv(out_dir / "standalone_summary.csv", index=False)
    pd.concat(all_ann, ignore_index=True).to_csv(out_dir / "annual_and_regime_stability.csv", index=False)
    matched_df = pd.concat(all_matched, ignore_index=True)
    matched_df = benjamini_hochberg_family(matched_df, family_cols=["tier", "comparator"], p_col="p_val", out_col="bh_q")
    matched_df.to_csv(out_dir / "matched_comparisons.csv", index=False)
    pd.concat(all_bal, ignore_index=True).to_csv(out_dir / "matched_covariate_balance.csv", index=False)
    pd.concat([d for d in all_eqb if not d.empty], ignore_index=True).to_csv(out_dir / "equal_budget_weekly.csv", index=False)
    pd.concat([d for d in all_cap if not d.empty], ignore_index=True).to_csv(out_dir / "multibagger_and_missed_tm_capture.csv", index=False)
    pd.concat(all_status, ignore_index=True).to_csv(out_dir / "horizon_status_diagnostics.csv", index=False)
    pd.concat([d for d in (tm_sum, mn_sum) if not d.empty], ignore_index=True).to_csv(out_dir / "overlay_summary.csv", index=False)
    pd.concat([d for d in (tm_del, mn_del) if not d.empty], ignore_index=True).to_csv(out_dir / "overlay_deltas.csv", index=False)

    manifest = {
        "study": "volume_participation_2026_12_phase1_v2" if versioned_out and not smoke else "volume_participation_2026_12_phase1",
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
    print(f"Completed Track 2 Phase 1 in {manifest['elapsed_sec']}s -> {out_dir}", flush=True)
    return out_dir


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--no-reuse", action="store_true")
    args = ap.parse_args()
    run_phase1(smoke=args.smoke, reuse_prepared=not args.no_reuse)
