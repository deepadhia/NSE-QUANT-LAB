"""Track 1 Phase 1 Exploratory Evaluation: Correction Resilience & Recovery Strength (2022-01 to 2026-10).

Strictly uses frozen causal rules (`correction_resilience_2026_12/features.py`) and the remediated `research/eval_v2/`
evaluation suite (`horizons.py`, `matching.py`, `inference.py`, `multibagger.py`, `overlay_parity.py`).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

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

# Explicit importlib load of frozen Track 1 features to avoid any `features` name collision
_fspec = importlib.util.spec_from_file_location("cr_features", STUDY_DIR / "features.py")
assert _fspec is not None and _fspec.loader is not None
cf = importlib.util.module_from_spec(_fspec)
_fspec.loader.exec_module(cf)

from research.correction_resilience_2026_12.fixed_peak_sensitivity import compute_fixed_peak_benchmark_state
from research.eval_v2 import (
    attach_exact_outcomes_v2,
    benjamini_hochberg_family,
    dependence_aware_inference,
    episode_dependence_diagnostics,
    evaluate_episode_capture_v2,
    evaluate_rank_overlay_diagnostics_v2,
    evaluate_weekly_capped_suite_v2,
    extract_multibagger_episodes_v2,
    match_controls_v2,
    tail_concentration_summary,
)
from research.emerging_leadership_2026_12.features import _extract_score_at_date

OUT_ROOT = REPO_ROOT / "results" / "research" / "correction_resilience_2026_12"
HORIZONS: Tuple[int, ...] = (5, 10, 20, 40, 60, 126, 252, 504)
SHORT_H: Tuple[int, ...] = (5, 10, 20, 40, 60)
LONG_H: Tuple[int, ...] = (126, 252, 504)
ARM_ORDER = ("R01_CORR_RESIL_ALL", "R02_CORR_RESIL_DOWN", "R03_CAUSAL_RECOV_TURN")
ARM_RAW_COL = {
    "R01_CORR_RESIL_ALL": "sig_r01_resil_all",
    "R02_CORR_RESIL_DOWN": "sig_r02_resil_dn",
    "R03_CAUSAL_RECOV_TURN": "sig_r03_recov",
}


def _assign_terciles_and_quintiles(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["ym"] = pd.to_datetime(out["date"]).dt.to_period("M").astype(str)
    out["log_adt50m"] = np.log10(np.clip(out["adt50m"].to_numpy(float), 1.0, None))
    for col, qn, cname in (
        ("beta_252", 3, "beta_t"),
        ("vol_63", 3, "vol_t"),
        ("ret_252", 3, "rs_t"),
        ("ret_252", 5, "rs_q"),
    ):
        out[cname] = np.nan
        m = out[col].notna()
        if m.any():
            out.loc[m, cname] = (
                out.loc[m].groupby("date")[col]
                .rank(pct=True, method="average")
                .mul(qn).apply(np.ceil).clip(1, qn)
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


def _summarize_standalone(
    sig_out: pd.DataFrame,
    elig_out: pd.DataFrame,
    tier_label: str,
    horizons: Sequence[int] = HORIZONS,
) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    for arm in ARM_ORDER:
        sa = sig_out[sig_out["strategy"] == arm].copy()
        for H in horizons:
            st_col = f"status_{H}d"
            rm_col, rlc_col, rwo_col = f"ret_mature_{H}d", f"ret_last_close_{H}d", f"ret_write_off_{H}d"
            mat = sa[sa[rm_col].notna()].copy()
            bnd = sa[sa[rlc_col].notna()].copy()

            bm_mat = elig_out[elig_out[rm_col].notna()].groupby("date")[rm_col].mean()
            bm_lc = elig_out[elig_out[rlc_col].notna()].groupby("date")[rlc_col].mean()
            bm_wo = elig_out[elig_out[rwo_col].notna()].groupby("date")[rwo_col].mean()

            mat["exc_mat"] = (mat[rm_col] - mat["signal_date"].map(bm_mat)) * 100.0
            bnd["exc_lc"] = (bnd[rlc_col] - bnd["signal_date"].map(bm_lc)) * 100.0
            bnd["exc_wo"] = (bnd[rwo_col] - bnd["signal_date"].map(bm_wo)) * 100.0
            bnd_lc = bnd[bnd["exc_lc"].notna()]
            bnd_wo = bnd[bnd["exc_wo"].notna()]

            inf_lc = dependence_aware_inference(
                bnd_lc["exc_lc"].to_numpy(float),
                horizon_d=H,
                sess_idx=bnd_lc["sess_idx"].to_numpy(np.int64),
                symbols=bnd_lc["symbol"].astype(str).to_numpy(),
                episode_ids=bnd_lc["ep_id"].to_numpy(),
            ) if not bnd_lc.empty else {"mean": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "p_val": np.nan, "inference_valid": False, "status": "EMPTY"}

            inf_wo = dependence_aware_inference(
                bnd_wo["exc_wo"].to_numpy(float),
                horizon_d=H,
                sess_idx=bnd_wo["sess_idx"].to_numpy(np.int64),
                symbols=bnd_wo["symbol"].astype(str).to_numpy(),
                episode_ids=bnd_wo["ep_id"].to_numpy(),
            ) if not bnd_wo.empty else {"mean": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "p_val": np.nan, "inference_valid": False, "status": "EMPTY"}

            # Also compute issuer + horizon_block CI separately (descriptive only — macro ep_id < 15 suppresses joint inf)
            inf_iss_blk = dependence_aware_inference(
                bnd_lc["exc_lc"].to_numpy(float),
                horizon_d=H,
                sess_idx=bnd_lc["sess_idx"].to_numpy(np.int64),
                symbols=bnd_lc["symbol"].astype(str).to_numpy(),
                episode_ids=None,
            ) if not bnd_lc.empty else {"ci_lo": np.nan, "ci_hi": np.nan, "p_val": np.nan, "inference_valid": False}

            tconc = tail_concentration_summary(bnd_lc["exc_lc"].to_numpy(float)) if not bnd_lc.empty else {}
            st_vc = sa[st_col].value_counts().to_dict() if st_col in sa.columns else {}

            rec: Dict[str, Any] = {
                "tier": tier_label,
                "arm": arm,
                "horizon_d": int(H),
                "signals_total": int(len(sa)),
                "mature_n": int(len(mat)),
                "ended_term_n": int(sa[f"ended_term_{H}d"].sum()) if f"ended_term_{H}d" in sa.columns else 0,
                "cens_ord_n": int(st_vc.get("RIGHT_CENSORED", 0) + st_vc.get("RIGHT_CENSORED_RECENT_MISSING", 0)),
                "non_eq_hold_n": int(st_vc.get("NON_EQ_HOLD", 0)),
                "unver_fwd_n": int(st_vc.get("UNVERIFIED_CA", 0)),
                "susp_n": int(st_vc.get("SUSPENDED_MISSING_ENDPOINT", 0) + st_vc.get("SUSPENDED_GAP_IN_HOLD", 0)),
                "unique_issuers_mat": int(mat["symbol"].nunique()) if not mat.empty else 0,
                "mean_mature_pct": round(float(mat[rm_col].mean() * 100.0), 3) if not mat.empty else np.nan,
                "mean_lc_pct": round(float(bnd[rlc_col].mean() * 100.0), 3) if not bnd.empty else np.nan,
                "mean_wo_pct": round(float(bnd[rwo_col].mean() * 100.0), 3) if not bnd.empty else np.nan,
                "med_mature_pct": round(float(mat[rm_col].median() * 100.0), 3) if not mat.empty else np.nan,
                "p10_mature_pct": round(float(mat[rm_col].quantile(0.10) * 100.0), 3) if not mat.empty else np.nan,
                "win_mature_pct": round(float((mat[rm_col] > 0).mean() * 100.0), 2) if not mat.empty else np.nan,
                "mae_mature_pct": round(float(mat[f"mae_{H}d"].mean() * 100.0), 2) if not mat.empty else np.nan,
                "exc_lc_pct": round(float(inf_lc["mean"]), 3) if np.isfinite(inf_lc["mean"]) else np.nan,
                "exc_wo_pct": round(float(inf_wo["mean"]), 3) if np.isfinite(inf_wo["mean"]) else np.nan,
                "exc_lc_ex_top3_pct": round(float(tconc.get("ex_top3_mean", np.nan)), 3) if np.isfinite(tconc.get("ex_top3_mean", np.nan)) else np.nan,
                "top3_exc_share_pct": round(float(tconc.get("top3_share_pct", np.nan)), 2) if np.isfinite(tconc.get("top3_share_pct", np.nan)) else np.nan,
                "ep_aware_valid": bool(inf_lc["inference_valid"]),
                "ep_aware_status": inf_lc["status"],
                "p_val_ep_aware": inf_lc["p_val"],
                "iss_blk_ci_lo": round(float(inf_iss_blk["ci_lo"]), 3) if np.isfinite(inf_iss_blk.get("ci_lo", np.nan)) else np.nan,
                "iss_blk_ci_hi": round(float(inf_iss_blk["ci_hi"]), 3) if np.isfinite(inf_iss_blk.get("ci_hi", np.nan)) else np.nan,
                "p_val_iss_blk": round(float(inf_iss_blk["p_val"]), 4) if np.isfinite(inf_iss_blk.get("p_val", np.nan)) else np.nan,
            }
            if H in SHORT_H and not mat.empty:
                rec["mfe_high_pct"] = round(float(mat[f"mfe_high_{H}d"].mean() * 100.0), 2)
                rec["touch_up5_pct"] = round(float(mat[f"touch_up5_{H}d"].mean() * 100.0), 2)
                rec["touch_up10_pct"] = round(float(mat[f"touch_up10_{H}d"].mean() * 100.0), 2)
                rec["touch_up20_pct"] = round(float(mat[f"touch_up20_{H}d"].mean() * 100.0), 2)
            elif H in LONG_H and not mat.empty:
                rec["touch_2x_pct"] = round(float(mat[f"touch_2x_{H}d"].mean() * 100.0), 2)
                rec["touch_3x_pct"] = round(float(mat[f"touch_3x_{H}d"].mean() * 100.0), 2)
                rec["touch_5x_pct"] = round(float(mat[f"touch_5x_{H}d"].mean() * 100.0), 2)
                rec["touch_2x_raw_pct"] = round(float(mat[f"touch_2x_raw_{H}d"].mean() * 100.0), 2)
            if H == 20 and not mat.empty:
                rec["up5_dn5_pct"] = round(float(mat["up5_dn5_20d"].mean() * 100.0), 2)
            if H == 60 and not mat.empty:
                rec["up10_dn5_pct"] = round(float(mat["up10_dn5_60d"].mean() * 100.0), 2)
                rec["up20_dn10_pct"] = round(float(mat["up20_dn10_60d"].mean() * 100.0), 2)
                t10 = mat["time_to_10pct_60d"].dropna()
                rec["med_days_to_10pct"] = round(float(t10.median()), 1) if len(t10) else np.nan
            rows.append(rec)

    res = pd.DataFrame(rows)
    res = benjamini_hochberg_family(res, family_cols=["tier"], p_col="p_val_iss_blk", out_col="bh_q_iss_blk")
    return res


def _run_matched_suite(
    sig_out: pd.DataFrame,
    elig_out: pd.DataFrame,
    tier_label: str,
    collect_ledger: Optional[List[pd.DataFrame]] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    dist_cols = ["beta_252", "vol_63", "ret_252", "ret_21", "ret_63", "log_adt50m"]
    bal_cols = ["beta_252", "vol_63", "ret_252", "ret_21", "ret_63", "log_adt50m", "hist_n"]
    match_horizons = (20, 60, 126, 252)

    outcome_cols_needed = [
        f"{scen}_{H}d"
        for H in match_horizons
        for scen in ("ret_mature", "ret_last_close", "ret_write_off")
    ]
    req_sig_cols = [
        c for c in dict.fromkeys(
            ["strategy", "symbol", "date", "signal_date", "signal_id", "sess_idx", "ep_id", "_dt", "ym", "beta_t", "vol_t", "rs_t"]
            + dist_cols + bal_cols + outcome_cols_needed
        )
        if c in sig_out.columns
    ]
    req_elig_cols = [
        c for c in dict.fromkeys(
            ["symbol", "date", "sess_idx", "_dt", "ym", "beta_t", "vol_t", "rs_t"]
            + dist_cols + bal_cols + outcome_cols_needed
        )
        if c in elig_out.columns
    ]
    elig_match = elig_out[req_elig_cols].copy()

    specs = [
        ("DATE_CALIPER_Z035", ["_dt"], dist_cols, {c: 0.35 for c in dist_cols}, 5),
        ("DATE_CALIPER_Z050", ["_dt"], dist_cols, {c: 0.50 for c in dist_cols}, 5),
        ("DATE_BETA3_VOL3_RS3", ["_dt", "beta_t", "vol_t", "rs_t"], None, None, None),
        ("MONTH_BETA3_VOL3", ["ym", "beta_t", "vol_t"], None, None, None),
        ("MONTH_BETA3_VOL3_RS3", ["ym", "beta_t", "vol_t", "rs_t"], None, None, None),
    ]

    out_rows: List[Dict[str, Any]] = []
    bal_rows: List[Dict[str, Any]] = []

    for arm in ARM_ORDER:
        raw_col = ARM_RAW_COL[arm]
        raw_df = elig_out.loc[elig_out[raw_col] == True, ["symbol", "date"]]
        raw_keys = set(zip(raw_df["symbol"].astype(str), pd.to_datetime(raw_df["date"])))
        sa = sig_out.loc[sig_out["strategy"] == arm, req_sig_cols].copy()
        if "signal_id" not in sa.columns:
            sa["signal_id"] = [f"{s}|{pd.Timestamp(d).strftime('%Y-%m-%d')}|{i}" for i, (s, d) in enumerate(zip(sa["symbol"], sa["signal_date"]))]

        for comp_name, m_cols, d_cols, z_cals, k_nn in specs:
            res = match_controls_v2(
                sa,
                elig_match,
                match_cols=m_cols,
                raw_treatment_keys=raw_keys,
                distance_cols=d_cols,
                z_calipers=z_cals,
                k_neighbors=k_nn,
                balance_cols=bal_cols,
                smd_threshold=0.10,
                eval_horizons=match_horizons,
                ep_col="ep_id",
                return_signal_outcomes=(collect_ledger is not None and comp_name == "DATE_CALIPER_Z035"),
            )
            if collect_ledger is not None and comp_name == "DATE_CALIPER_Z035" and not res["signal_outcomes_df"].empty:
                sl = res["signal_outcomes_df"].copy()
                sl["tier"] = tier_label
                sl["arm"] = arm
                sl["comparator"] = comp_name
                collect_ledger.append(sl)
            b_tbl = res["balance"]["cov_table"]
            if not b_tbl.empty:
                for br in b_tbl.to_dict("records"):
                    bal_rows.append({
                        "tier": tier_label, "arm": arm, "comparator": comp_name,
                        "coverage_pct": res["coverage_pct"], "matched_n": res["matched_n"],
                        "ess": res["effective_control_n"], "max_w_pct": res["max_control_weight_share_pct"],
                        "balance_status": res["balance"]["balance_status"], **br
                    })

            # Matched vs unmatched treatment return + outcome-mature covariate balance at 60d
            m_sids = res.get("matched_signal_ids", set())
            tr_m = sa[sa["signal_id"].isin(m_sids)]
            tr_u = sa[~sa["signal_id"].isin(m_sids)]
            mat60_smd = res.get("mature_balance_60d_max_abs_smd", np.nan)

            for o_r in res["outcome_results"]:
                H = o_r["horizon_d"]
                scen = o_r["scenario"]
                m_tr_mean = float(tr_m[scen].mean() * 100.0) if (not tr_m.empty and scen in tr_m.columns and tr_m[scen].notna().any()) else np.nan
                u_tr_mean = float(tr_u[scen].mean() * 100.0) if (not tr_u.empty and scen in tr_u.columns and tr_u[scen].notna().any()) else np.nan
                out_rows.append({
                    "tier": tier_label,
                    "arm": arm,
                    "comparator": comp_name,
                    "total_signals": res["total_signals"],
                    "matched_n": res["matched_n"],
                    "unmatched_n": res["unmatched_n"],
                    "coverage_pct": res["coverage_pct"],
                    "unique_controls": res["unique_controls"],
                    "ess": res["effective_control_n"],
                    "max_w_pct": res["max_control_weight_share_pct"],
                    "max_abs_smd_all": round(float(res["balance"]["max_abs_smd"]), 3) if np.isfinite(res["balance"]["max_abs_smd"]) else np.nan,
                    "max_abs_smd_60d_mat": round(float(mat60_smd), 3) if np.isfinite(mat60_smd) else np.nan,
                    "balance_status": res["balance"]["balance_status"],
                    "matched_tr_mean_pct": round(m_tr_mean, 3) if np.isfinite(m_tr_mean) else np.nan,
                    "unmatched_tr_mean_pct": round(u_tr_mean, 3) if np.isfinite(u_tr_mean) else np.nan,
                    **o_r,
                })

    return pd.DataFrame(out_rows), pd.DataFrame(bal_rows)


def _run_equal_budget_weekly(
    elig_causal: pd.DataFrame,
    elig_out: pd.DataFrame,
    tier_label: str,
    k: int = 10,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Causal weekly capped-budget comparison using decision-date data only BEFORE execution/outcome attachment."""
    c_df = elig_causal.copy()
    c_df["date"] = pd.to_datetime(c_df["date"])
    fridays = sorted(d for d in c_df.loc[c_df["corr_active"], "date"].unique() if pd.Timestamp(d).dayofweek == 4)
    if not fridays:
        fridays = sorted(c_df.loc[c_df["corr_active"], "date"].unique())

    sub = c_df[c_df["date"].isin(fridays)].copy()
    sub["low_beta_neg"] = -sub["beta_252"]
    selectors = {
        "R01_RESIL_ALL": ("resil_all", lambda d: d["sig_r01_resil_all"] == True),
        "R02_RESIL_DN": ("resil_dn", lambda d: d["sig_r02_resil_dn"] == True),
        "R03_RECOV_TURN": ("obs_recov_from_low", lambda d: d["sig_r03_recov"] == True),
        "CTRL_STATIC_RS252": ("ret_252", lambda d: d["ret_252"].notna() & d["sma200"].notna() & (d["close"] > d["sma200"])),
        "CTRL_RECENT_RET21": ("ret_21", lambda d: d["ret_21"].notna() & d["sma200"].notna() & (d["close"] > d["sma200"])),
        "CTRL_LOW_BETA": ("low_beta_neg", lambda d: d["beta_252"].notna() & d["sma200"].notna() & (d["close"] > d["sma200"])),
    }

    specs = []
    for sname, (sort_col, mask_fn) in selectors.items():
        cs = sub.loc[mask_fn(sub)].copy()
        if not cs.empty:
            specs.append((sname, cs, sort_col, ("adt50m",)))

    return evaluate_weekly_capped_suite_v2(
        specs,
        outcomes_df=elig_out,
        common_required_selectors=list(selectors.keys()),
        tier_label=tier_label,
        budget_k=k,
        min_common_picks=3,
        all_sample_label="ALL_CORR_FRIDAYS",
        common_sample_label="COMMON_MIN3_FRIDAYS",
        eval_try_next=True,
    )


def _run_episode_and_fixed_peak_diagnostics(
    sig_out: pd.DataFrame,
    elig_out: pd.DataFrame,
    bfix: pd.DataFrame,
    tier_label: str,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    per_ep_rows: List[Dict[str, Any]] = []
    sum_rows: List[Dict[str, Any]] = []
    bfix_map = bfix.set_index("date")["corr_active_fixed"].to_dict()
    bm_60 = elig_out[elig_out["ret_last_close_60d"].notna()].groupby("date")["ret_last_close_60d"].mean()
    bm_252 = elig_out[elig_out["ret_last_close_252d"].notna()].groupby("date")["ret_last_close_252d"].mean()

    for arm in ARM_ORDER:
        sa = sig_out[sig_out["strategy"] == arm].copy()
        if sa.empty:
            continue
        sa["exc_lc_60d"] = (sa["ret_last_close_60d"] - sa["signal_date"].map(bm_60)) * 100.0
        sa["exc_lc_252d"] = (sa["ret_last_close_252d"] - sa["signal_date"].map(bm_252)) * 100.0
        sa["in_fixed_peak"] = sa["signal_date"].map(lambda d: bool(bfix_map.get(pd.Timestamp(d), False)))

        for H, col in ((60, "exc_lc_60d"), (252, "exc_lc_252d")):
            diag = episode_dependence_diagnostics(
                sa, col, ep_col="ep_id", sym_col="symbol", date_col="signal_date",
                longest_ep_id=6, complete_ep_ids=(3, 4, 5, 6, 7),
            )
            if not diag["per_episode"].empty:
                for er in diag["per_episode"].to_dict("records"):
                    per_ep_rows.append({"tier": tier_label, "arm": arm, "horizon_d": H, **er})
            s_d = diag["summary"]
            fix_sub = sa.loc[sa["in_fixed_peak"] & sa[col].notna(), col]
            mv_only = sa.loc[sa[col].notna(), col]
            sum_rows.append({
                "tier": tier_label, "arm": arm, "horizon_d": H,
                **{k: round(float(v), 3) if isinstance(v, (int, float, np.floating)) and np.isfinite(v) else v for k, v in s_d.items()},
                "fixed_peak_n": int(len(fix_sub)),
                "fixed_peak_exc_mean": round(float(fix_sub.mean()), 3) if len(fix_sub) else np.nan,
                "moving_peak_exc_mean": round(float(mv_only.mean()), 3) if len(mv_only) else np.nan,
            })
    return pd.DataFrame(per_ep_rows), pd.DataFrame(sum_rows)


class _TrendMomResilOverlay(TrendMomentumPITStrategy):
    def __init__(self, config: Any, benchmark: pd.Series, resil_map: Dict[Tuple[str, pd.Timestamp], float]):
        super().__init__(config=config, benchmark=benchmark, use_regime=True)
        self._resil_map = resil_map

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        base = super().select_entry_candidates(universe, decision_date, current_holdings, config)
        if base.empty or len(base) == 1:
            return base
        out = base.copy()
        dt = pd.Timestamp(decision_date)
        out["mom_6m"] = _extract_score_at_date(universe, out.index, decision_date, "mom_6m")
        r_vals = pd.Series([self._resil_map.get((str(s), dt), np.nan) for s in out.index], index=out.index, dtype=float)
        r_med = float(r_vals.median()) if r_vals.notna().any() else 0.5
        r_fill = r_vals.fillna(r_med)
        out["overlay_score"] = 0.5 * out["mom_6m"].rank(pct=True) + 0.5 * r_fill.rank(pct=True)
        out["_sym"] = out.index.astype(str)
        out = out.sort_values(["overlay_score", "mom_6m", "turnover_50d", "_sym"], ascending=[False, False, False, True]).drop(columns=["_sym"])
        out["rank"] = np.arange(1, len(out) + 1)
        out.index.name = None
        return out


class _MinerviniResilOverlay(MinerviniStrategy):
    def __init__(self, config: Any, benchmark: pd.Series, resil_map: Dict[Tuple[str, pd.Timestamp], float]):
        super().__init__(config=config, benchmark=benchmark, use_regime=True)
        self._resil_map = resil_map

    def select_entry_candidates(self, universe, decision_date, current_holdings, config):
        base = super().select_entry_candidates(universe, decision_date, current_holdings, config)
        if base.empty or len(base) == 1:
            return base
        out = base.copy()
        dt = pd.Timestamp(decision_date)
        out["change_126"] = _extract_score_at_date(universe, out.index, decision_date, "change_126")
        r_vals = pd.Series([self._resil_map.get((str(s), dt), np.nan) for s in out.index], index=out.index, dtype=float)
        r_med = float(r_vals.median()) if r_vals.notna().any() else 0.5
        r_fill = r_vals.fillna(r_med)
        out["overlay_score"] = 0.5 * out["change_126"].rank(pct=True) + 0.5 * r_fill.rank(pct=True)
        out["_sym"] = out.index.astype(str)
        out = out.sort_values(["overlay_score", "change_126", "turnover_50d", "_sym"], ascending=[False, False, False, True]).drop(columns=["_sym"])
        out["rank"] = np.arange(1, len(out) + 1)
        out.index.name = None
        return out


def run_phase1(smoke: bool = False, reuse_prepared: bool = False, versioned_out: bool = True) -> Path:
    t0 = time.time()
    out_dir = OUT_ROOT / ("smoke_phase1" if smoke else ("phase1_2022_2026_v2" if versioned_out else "phase1_2022_2026"))
    out_dir.mkdir(parents=True, exist_ok=True)

    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= "2020-06-01") & (panel["date"] <= "2026-10-30")].sort_values(["symbol", "date"]).reset_index(drop=True)
    if smoke:
        top_syms = panel[panel["date"] >= "2022-01-01"].groupby("symbol")["turnover"].median().nlargest(120).index.tolist()
        panel = panel[panel["symbol"].isin(top_syms)].copy()

    bench = load_benchmark_close()
    bs = cf.compute_causal_benchmark_correction_state(bench[bench.index >= "2020-01-01"])
    bfix = compute_fixed_peak_benchmark_state(bench[bench.index >= "2020-01-01"])
    ex_dates = np.sort(bs["date"].unique())

    prep_dir = out_dir / "_prepared"
    prep_meta_p = prep_dir / "manifest.json"
    feat_p = prep_dir / "feat.parquet"
    out_p = prep_dir / "out_win.parquet"
    prep_sig = {
        "panel_sha256": sha256_file(V2_PANEL),
        "features_sha256": sha256_file(STUDY_DIR / "features.py"),
        "horizons_sha256": sha256_file(REPO_ROOT / "research/eval_v2/horizons.py"),
        "protocol_sha256": sha256_file(STUDY_DIR / "PROTOCOL.md"),
        "horizons": list(HORIZONS),
        "non_eq_policy": "quarantine",
        "smoke": bool(smoke),
    }

    loaded_prep = False
    if reuse_prepared and prep_meta_p.exists() and feat_p.exists() and out_p.exists():
        if json.loads(prep_meta_p.read_text(encoding="utf-8")) == prep_sig:
            print(f"Reusing hash-verified prepared features & outcomes from {prep_dir}...", flush=True)
            feat = pd.read_parquet(feat_p)
            feat["date"] = pd.to_datetime(feat["date"])
            out_win = pd.read_parquet(out_p)
            out_win["date"] = pd.to_datetime(out_win["date"])
            loaded_prep = True

    if not loaded_prep:
        print(f"Computing Track 1 features ({panel['symbol'].nunique()} syms, smoke={smoke})...", flush=True)
        feat = pd.concat([cf.compute_symbol_correction_features(grp, bs) for _, grp in panel.groupby("symbol", sort=False)], ignore_index=True)

        # Carry forward latest active-correction `resil_all` strictly within trailing 126 bars for bull-rebalance overlays
        feat = feat.sort_values(["symbol", "date"]).reset_index(drop=True)
        feat["resil_latest_126"] = feat.groupby("symbol")["resil_all"].transform(lambda s: s.ffill(limit=126))

        # Outcomes computed on symbols that ever pass base_elig & >=3Cr ADT in 2022–2026 (optimization only; overlays get FULL panel!)
        ev_tmp = feat[(feat["date"] >= "2022-01-01") & (feat["date"] <= "2026-10-30")]
        cand_syms = set(ev_tmp.loc[ev_tmp["base_elig"] & (ev_tmp["adt50m"] >= cf.MIN_ADT_PRIMARY), "symbol"].astype(str))
        shared_out_p = REPO_ROOT / "results/research/volume_participation_2026_12/phase1_2022_2026_v2/_prepared/out_win.parquet"
        shared_out_m = REPO_ROOT / "results/research/volume_participation_2026_12/phase1_2022_2026_v2/_prepared/out_manifest.json"
        shared_ok = False
        out_win = pd.DataFrame()
        if (not smoke) and shared_out_p.exists() and shared_out_m.exists():
            sm = json.loads(shared_out_m.read_text(encoding="utf-8"))
            if (
                sm.get("panel_sha256") == prep_sig["panel_sha256"]
                and sm.get("horizons_sha256") == prep_sig["horizons_sha256"]
                and sm.get("horizons") == prep_sig["horizons"]
                and sm.get("non_eq_policy") == prep_sig["non_eq_policy"]
            ):
                print(f"Checking shared hash-verified v2 outcomes at {shared_out_p}...", flush=True)
                cand_out = pd.read_parquet(shared_out_p)
                cand_out["date"] = pd.to_datetime(cand_out["date"])
                present_syms = set(cand_out["symbol"].astype(str))
                if cand_syms.issubset(present_syms):
                    out_win = cand_out[cand_out["symbol"].isin(cand_syms)].copy()
                    shared_ok = True
                    print(f"Reused hash-verified v2 outcomes for all {len(cand_syms)} symbols.", flush=True)
        if not shared_ok:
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
        prep_dir.mkdir(parents=True, exist_ok=True)
        feat.to_parquet(feat_p, index=False)
        out_win.to_parquet(out_p, index=False)
        prep_meta_p.write_text(json.dumps(prep_sig, indent=2), encoding="utf-8")

    ev_win = feat[(feat["date"] >= "2022-01-01") & (feat["date"] <= "2026-10-30")].copy()

    all_stand, all_matched, all_bal, all_eqb, all_eqb_picks, all_ep_per, all_ep_sum, all_cap, all_status = [], [], [], [], [], [], [], [], []
    ep_ledgers, match_ledgers = [], []
    sess_to_date = {int(i): pd.Timestamp(d) for i, d in enumerate(ex_dates)}
    for tier_lbl, min_adt in (("3Cr", cf.MIN_ADT_PRIMARY), ("10Cr", cf.MIN_ADT_ROBUST)):
        print(f"Evaluating tier {tier_lbl}...", flush=True)
        elig_sub = _assign_terciles_and_quintiles(ev_win[ev_win["base_elig"] & (ev_win["adt50m"] >= min_adt)].copy())
        elig_out = elig_sub.merge(out_win, on=["symbol", "date"], how="inner")

        sigs = cf.extract_dedup_track1_signals(ev_win, bs["date"], min_adt=min_adt, cooldown_bars=40)
        sig_out = sigs.merge(
            elig_out.drop(columns=[c for c in sigs.columns if c in elig_out.columns and c not in ("symbol", "date")]),
            on=["symbol", "date"],
            how="inner",
        )
        sig_out["signal_id"] = [f"{r.strategy}|{r.symbol}|{pd.Timestamp(r.signal_date).strftime('%Y-%m-%d')}" for r in sig_out.itertuples(index=False)]

        all_status.append(_status_diagnostics(sig_out, HORIZONS).assign(tier=tier_lbl))
        all_stand.append(_summarize_standalone(sig_out, elig_out, tier_lbl))
        m_df, b_df = _run_matched_suite(sig_out, elig_out, tier_lbl, collect_ledger=match_ledgers)
        all_matched.append(m_df)
        all_bal.append(b_df)
        eqb_df, eqb_picks = _run_equal_budget_weekly(elig_sub, elig_out, tier_lbl, k=10)
        all_eqb.append(eqb_df)
        if not eqb_picks.empty:
            all_eqb_picks.append(eqb_picks)
        ep_per, ep_sum = _run_episode_and_fixed_peak_diagnostics(sig_out, elig_out, bfix, tier_lbl)
        all_ep_per.append(ep_per)
        all_ep_sum.append(ep_sum)

        for cap_h in (252, 504):
            gt_ep = extract_multibagger_episodes_v2(elig_out, target_mult=2.0, horizon=cap_h, min_spacing_sessions=252, sess_to_date=sess_to_date)
            if not gt_ep.empty:
                gt_ep["tier"] = tier_lbl
                ep_ledgers.append(gt_ep)
                cap_df = evaluate_episode_capture_v2(gt_ep, sig_out, horizon=cap_h)
                if not cap_df.empty:
                    cap_df["tier"] = tier_lbl
                    cap_df["inference_scope"] = "DESCRIPTIVE_ONLY_2022_2026" if cap_h >= 504 else "EXPLORATORY_COHORT"
                    all_cap.append(cap_df)

    # Production candidate-ranking overlays (`A_TM_RESIL`, `A_MIN_RESIL`) preserving FULL universe cross-section
    print("Evaluating production candidate-ranking overlays (stateless holdings diagnostic)...", flush=True)
    cfg = BacktestConfig()
    b_series = bench.astype(float)
    uni_raw = {str(s): g.sort_values("date").reset_index(drop=True) for s, g in panel.groupby("symbol", sort=False)}
    tm_nat = TrendMomentumPITStrategy(config=cfg, benchmark=b_series, use_regime=True)
    mn_nat = MinerviniStrategy(config=cfg, benchmark=b_series, use_regime=True)

    resil_lk = feat.loc[feat["resil_latest_126"].notna(), ["symbol", "date", "resil_latest_126"]]
    resil_map = {(str(r.symbol), pd.Timestamp(r.date)): float(r.resil_latest_126) for r in resil_lk.itertuples(index=False)}
    tm_ov = _TrendMomResilOverlay(config=cfg, benchmark=b_series, resil_map=resil_map)
    mn_ov = _MinerviniResilOverlay(config=cfg, benchmark=b_series, resil_map=resil_map)

    tm_uni = {s: tm_nat.compute_indicators(df, cfg) for s, df in uni_raw.items()}
    mn_uni = {s: mn_nat.compute_indicators(df, cfg) for s, df in uni_raw.items()}
    all_dts = sorted({pd.Timestamp(d) for df in uni_raw.values() for d in df["date"]})
    sched_tm = sorted(set(tm_nat.get_rebalance_schedule(all_dts, pd.to_datetime("2022-01-01"), pd.to_datetime("2026-10-30"), cfg).values()))
    sched_mn = sorted(set(mn_nat.get_rebalance_schedule(all_dts, pd.to_datetime("2022-01-01"), pd.to_datetime("2026-10-30"), cfg).values()))

    min_panel_req = 100 if not smoke else 50
    tm_sum, tm_del, tm_picks = evaluate_rank_overlay_diagnostics_v2(
        tm_nat, tm_ov, tm_uni, tm_uni, out_win, sched_tm, cfg, budgets=(5, 10, 15), horizons=(20, 60, 126, 252),
        label="A_TM_RESIL", min_full_panel_symbols=min_panel_req, return_details=True,
    )
    mn_sum, mn_del, mn_picks = evaluate_rank_overlay_diagnostics_v2(
        mn_nat, mn_ov, mn_uni, mn_uni, out_win, sched_mn, cfg, budgets=(5, 10, 15), horizons=(20, 60, 126, 252),
        label="A_MIN_RESIL", min_full_panel_symbols=min_panel_req, return_details=True,
    )

    ledger_dir = out_dir / "_ledgers"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    if all_eqb_picks:
        eqp = pd.concat(all_eqb_picks, ignore_index=True)
        keep_eq_cols = [c for c in ("tier", "selector", "date", "symbol", "intended_rank", "exec_ok", "entry_reject_reason", "in_common_sample", "ret_write_off_20d", "ret_write_off_60d", "ret_write_off_252d", "touch_2x_252d", "status_252d") if c in eqp.columns]
        eqp[keep_eq_cols].to_csv(ledger_dir / "weekly_intended_picks.csv.gz", index=False, compression="gzip")
    if ep_ledgers:
        pd.concat(ep_ledgers, ignore_index=True).to_csv(ledger_dir / "multibagger_episodes.csv.gz", index=False, compression="gzip")
    ov_p_all = pd.concat([d for d in (tm_picks, mn_picks) if not d.empty], ignore_index=True)
    if not ov_p_all.empty:
        ov_p_all.to_csv(ledger_dir / "overlay_intended_picks.csv.gz", index=False, compression="gzip")
    if match_ledgers:
        pd.concat(match_ledgers, ignore_index=True).to_csv(ledger_dir / "matched_signal_outcomes.csv.gz", index=False, compression="gzip")

    pd.concat(all_stand, ignore_index=True).to_csv(out_dir / "standalone_summary.csv", index=False)
    matched_df = pd.concat(all_matched, ignore_index=True)
    matched_df = benjamini_hochberg_family(matched_df, family_cols=["tier", "comparator"], p_col="p_val", out_col="bh_q")
    matched_df.to_csv(out_dir / "matched_comparisons.csv", index=False)
    pd.concat(all_bal, ignore_index=True).to_csv(out_dir / "matched_covariate_balance.csv", index=False)
    pd.concat(all_eqb, ignore_index=True).to_csv(out_dir / "equal_budget_weekly.csv", index=False)
    pd.concat(all_ep_per, ignore_index=True).to_csv(out_dir / "episode_breakdown.csv", index=False)
    pd.concat(all_ep_sum, ignore_index=True).to_csv(out_dir / "episode_sensitivity_summary.csv", index=False)
    if all_cap:
        pd.concat(all_cap, ignore_index=True).to_csv(out_dir / "multibagger_capture.csv", index=False)
    pd.concat(all_status, ignore_index=True).to_csv(out_dir / "horizon_status_diagnostics.csv", index=False)
    pd.concat([d for d in (tm_sum, mn_sum) if not d.empty], ignore_index=True).to_csv(out_dir / "overlay_summary.csv", index=False)
    pd.concat([d for d in (tm_del, mn_del) if not d.empty], ignore_index=True).to_csv(out_dir / "overlay_deltas.csv", index=False)

    manifest = {
        "study": "correction_resilience_2026_12_phase1_v2" if versioned_out and not smoke else "correction_resilience_2026_12_phase1",
        "smoke": bool(smoke),
        "panel_sha256": sha256_file(V2_PANEL),
        "features_sha256": sha256_file(STUDY_DIR / "features.py"),
        "horizons_sha256": sha256_file(REPO_ROOT / "research/eval_v2/horizons.py"),
        "matching_sha256": sha256_file(REPO_ROOT / "research/eval_v2/matching.py"),
        "multibagger_sha256": sha256_file(REPO_ROOT / "research/eval_v2/multibagger.py"),
        "overlay_parity_sha256": sha256_file(REPO_ROOT / "research/eval_v2/overlay_parity.py"),
        "selection_sha256": sha256_file(REPO_ROOT / "research/eval_v2/selection.py"),
        "inference_sha256": sha256_file(REPO_ROOT / "research/eval_v2/inference.py"),
        "protocol_sha256": sha256_file(STUDY_DIR / "PROTOCOL.md"),
        "elapsed_sec": round(time.time() - t0, 2),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Completed Track 1 Phase 1 in {manifest['elapsed_sec']}s -> {out_dir}", flush=True)
    return out_dir


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--reuse-prepared", action="store_true")
    args = ap.parse_args()
    run_phase1(smoke=args.smoke, reuse_prepared=args.reuse_prepared)
