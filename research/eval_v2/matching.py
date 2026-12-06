"""Strict matched-control evaluator supporting exact-date matching, calipers, causal exclusion, and SMD balance (v2)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np
import pandas as pd

from .inference import dependence_aware_inference


def _weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    order = np.argsort(values)
    v = values[order]
    w = weights[order]
    cw = np.cumsum(w)
    cutoff = q * cw[-1]
    idx = int(np.searchsorted(cw, cutoff, side="left"))
    return float(v[min(idx, len(v) - 1)])


def compute_balance_diagnostics(
    treated_df: pd.DataFrame,
    control_df: pd.DataFrame,
    control_weights: np.ndarray,
    balance_cols: Sequence[str],
    treated_weights: Optional[np.ndarray] = None,
    smd_threshold: float = 0.10,
) -> Dict[str, Any]:
    """Compute SMD, raw mean diff, median diff, and empirical distribution overlap across covariates."""
    if treated_df.empty or control_df.empty:
        return {"cov_table": pd.DataFrame(), "max_abs_smd": np.nan, "all_abs_smd_lt_threshold": False,
                "balance_status": "EMPTY_OR_UNMATCHED"}

    tw = np.ones(len(treated_df), dtype=np.float64) if treated_weights is None else np.asarray(treated_weights, dtype=np.float64)
    cw = np.asarray(control_weights, dtype=np.float64)
    rows: List[Dict[str, Any]] = []
    missing_covs: List[str] = []

    for col in balance_cols:
        if col not in treated_df.columns or col not in control_df.columns:
            missing_covs.append(col)
            continue
        tv = treated_df[col].to_numpy(dtype=np.float64)
        cv = control_df[col].to_numpy(dtype=np.float64)
        mt = np.isfinite(tv) & (tw > 0)
        mc = np.isfinite(cv) & (cw > 0)
        if not (mt.any() and mc.any()):
            missing_covs.append(col)
            continue
        tv_m, tw_m = tv[mt], tw[mt]
        cv_m, cw_m = cv[mc], cw[mc]

        mu_t = float(np.sum(tv_m * tw_m) / np.sum(tw_m))
        mu_c = float(np.sum(cv_m * cw_m) / np.sum(cw_m))
        var_t = float(np.sum(tw_m * (tv_m - mu_t) ** 2) / np.sum(tw_m))
        var_c = float(np.sum(cw_m * (cv_m - mu_c) ** 2) / np.sum(cw_m))
        pooled_sd = float(np.sqrt(0.5 * (var_t + var_c)))
        smd = (mu_t - mu_c) / pooled_sd if pooled_sd > 1e-12 else (0.0 if abs(mu_t - mu_c) <= 1e-12 else np.inf)

        med_t = _weighted_quantile(tv_m, tw_m, 0.5)
        med_c = _weighted_quantile(cv_m, cw_m, 0.5)

        # Distributional overlap over 10 pooled-quantile histogram bins
        qs = np.linspace(0.0, 1.0, 11)
        edges = np.unique(np.quantile(np.concatenate([tv_m, cv_m]), qs))
        if len(edges) >= 2:
            edges[0] -= 1e-9
            edges[-1] += 1e-9
            ht, _ = np.histogram(tv_m, bins=edges, weights=tw_m)
            hc, _ = np.histogram(cv_m, bins=edges, weights=cw_m)
            pt = ht / max(ht.sum(), 1e-12)
            pc = hc / max(hc.sum(), 1e-12)
            overlap_pct = float(100.0 * np.sum(np.minimum(pt, pc)))
        else:
            overlap_pct = 100.0

        rows.append({
            "covariate": col,
            "treated_mean": mu_t,
            "control_mean": mu_c,
            "mean_diff": mu_t - mu_c,
            "treated_median": med_t,
            "control_median": med_c,
            "median_diff": med_t - med_c,
            "smd": smd,
            "abs_smd": abs(smd),
            "overlap_pct": overlap_pct,
        })

    cov_df = pd.DataFrame(rows)
    if missing_covs:
        max_smd = float(cov_df["abs_smd"].max()) if not cov_df.empty else np.nan
        return {
            "cov_table": cov_df,
            "max_abs_smd": max_smd,
            "all_abs_smd_lt_threshold": False,
            "missing_covariates": missing_covs,
            "balance_status": f"MISSING_MANDATORY_COVARIATE:{','.join(missing_covs)}",
        }
    if cov_df.empty:
        return {"cov_table": cov_df, "max_abs_smd": np.nan, "all_abs_smd_lt_threshold": False,
                "missing_covariates": [], "balance_status": "NO_COVARIATES"}
    max_smd = float(cov_df["abs_smd"].max())
    ok = bool(np.isfinite(max_smd) and max_smd < smd_threshold)
    return {
        "cov_table": cov_df,
        "max_abs_smd": max_smd,
        "all_abs_smd_lt_threshold": ok,
        "missing_covariates": [],
        "balance_status": f"BALANCED_ABS_SMD_LT_{smd_threshold}" if ok else "INCONCLUSIVE_IMBALANCE",
    }


def match_controls_v2(
    sig_df: pd.DataFrame,
    elig_df: pd.DataFrame,
    match_cols: Sequence[str],
    raw_treatment_keys: Optional[set[tuple[str, pd.Timestamp]]] = None,
    cooldown_keys: Optional[set[tuple[str, pd.Timestamp]]] = None,
    distance_cols: Optional[Sequence[str]] = None,
    z_calipers: Optional[Dict[str, float]] = None,
    raw_calipers: Optional[Dict[str, float]] = None,
    k_neighbors: Optional[int] = None,
    balance_cols: Sequence[str] = ("beta_252", "vol_63", "ret_252", "ret_21", "ret_63", "adt50m"),
    smd_threshold: float = 0.10,
    date_col_sig: str = "signal_date",
    date_col_elig: str = "date",
    eval_horizons: Sequence[int] = (),
    ep_col: Optional[str] = None,
    pair_materialize_limit: int = 200_000,
    return_signal_outcomes: bool = False,
) -> Dict[str, Any]:
    """Strict causal decision-date control matching without unauthorized fallback.

    1) Separates decision-date matching from forward-outcome availability: controls are NEVER filtered
       on future outcomes or future treatments.
    2) Excludes self and all `(symbol, date)` in `raw_treatment_keys` and `cooldown_keys`.
    3) Supports deterministic full-stratum weighting (`distance_cols=None`, k-to-1 equal weights) OR
       same-date z-standardized nearest-neighbor matching strictly obeying all `z_calipers` / `raw_calipers`.
    4) Evaluates balance (`|SMD| < 0.10`, median diffs, quantile overlap, ESS) BEFORE any outcome step,
       and attaches dual `ret_last_close` / `ret_write_off` inference when `eval_horizons` are requested.
    """
    empty_res = {
        "total_signals": int(len(sig_df)), "matched_n": 0, "unmatched_n": int(len(sig_df)),
        "coverage_pct": 0.0, "unique_controls": 0, "effective_control_n": 0.0,
        "max_control_weight_share_pct": 0.0, "max_control_reuse": 0,
        "balance": {"cov_table": pd.DataFrame(), "max_abs_smd": np.nan, "all_abs_smd_lt_threshold": False,
                    "balance_status": "UNMATCHED"},
        "mature_balance_60d_max_abs_smd": np.nan,
        "matched_signal_ids": set(),
        "pairs_df": pd.DataFrame(), "t_pair_df": pd.DataFrame(), "c_pair_df": pd.DataFrame(),
        "weights": np.array([], dtype=np.float64), "outcome_results": [], "signal_outcomes_df": pd.DataFrame(),
    }
    if sig_df.empty or elig_df.empty:
        return empty_res

    tr = sig_df.copy()
    tr["_dt"] = pd.to_datetime(tr[date_col_sig])
    if "signal_id" not in tr.columns:
        tr["signal_id"] = [f"{s}|{d.strftime('%Y-%m-%d')}|{i}" for i, (s, d) in enumerate(zip(tr["symbol"], tr["_dt"]))]

    ctrl = elig_df.copy()
    ctrl["_dt"] = pd.to_datetime(ctrl[date_col_elig])

    # Strictly causal exclusion at decision date: raw treatment triggers + active cooldown + self-symbol keys
    excl_keys: set[tuple[str, pd.Timestamp]] = set(zip(tr["symbol"].astype(str), tr["_dt"]))
    if raw_treatment_keys:
        excl_keys |= {(str(s), pd.Timestamp(d)) for s, d in raw_treatment_keys}
    if cooldown_keys:
        excl_keys |= {(str(s), pd.Timestamp(d)) for s, d in cooldown_keys}

    if excl_keys:
        c_keys = list(zip(ctrl["symbol"].astype(str), ctrl["_dt"]))
        ctrl = ctrl.loc[[k not in excl_keys for k in c_keys]].copy()

    # Drop only rows missing required match columns (NEVER drop on outcome columns!)
    tr_req = list(match_cols) + (list(distance_cols) if distance_cols else [])
    tr_clean = tr.dropna(subset=list(dict.fromkeys(tr_req))).copy()
    ctrl_clean = ctrl.dropna(subset=list(dict.fromkeys(tr_req))).copy()
    n_tot = int(len(tr))
    if tr_clean.empty or ctrl_clean.empty:
        return empty_res

    # Precompute causal same-date cross-sectional z-scores when distance_cols are specified.
    # On zero-variance dates (`sd == 0` or single-row pool), unequal values MUST be rejected (`z = +inf`),
    # never silently collapsed to `0.0`.
    z_cols: List[str] = []
    if distance_cols:
        zero_tol = 1e-12
        for col in distance_cols:
            zc = f"_z_{col}"
            z_cols.append(zc)
            grp_mu = ctrl_clean.groupby("_dt")[col].transform("mean")
            grp_sd = ctrl_clean.groupby("_dt")[col].transform("std")
            c_diff = ctrl_clean[col].to_numpy(dtype=np.float64) - grp_mu.to_numpy(dtype=np.float64)
            c_sd = grp_sd.to_numpy(dtype=np.float64)
            c_valid = np.isfinite(c_sd) & (c_sd > zero_tol)
            c_z = np.where(np.abs(c_diff) <= zero_tol, 0.0, np.inf)
            np.divide(c_diff, c_sd, out=c_z, where=c_valid)
            ctrl_clean[zc] = c_z

            dt_stats = ctrl_clean.groupby("_dt")[col].agg(["mean", "std"]).rename(columns={"mean": "_mu", "std": "_sd"})
            tr_clean = tr_clean.merge(dt_stats, left_on="_dt", right_index=True, how="left")
            t_diff = tr_clean[col].to_numpy(dtype=np.float64) - tr_clean["_mu"].to_numpy(dtype=np.float64)
            t_sd = tr_clean["_sd"].to_numpy(dtype=np.float64)
            has_pool = np.isfinite(tr_clean["_mu"].to_numpy(dtype=np.float64))
            t_valid = has_pool & np.isfinite(t_sd) & (t_sd > zero_tol)
            t_z = np.where(~has_pool, np.nan, np.where(np.abs(t_diff) <= zero_tol, 0.0, np.inf))
            np.divide(t_diff, t_sd, out=t_z, where=t_valid)
            tr_clean[zc] = t_z
            tr_clean = tr_clean.drop(columns=["_mu", "_sd"])

    ctrl_clean["_cid"] = ctrl_clean["symbol"].astype(str) + "|" + ctrl_clean["_dt"].dt.strftime("%Y-%m-%d")
    ctrl_groups = ctrl_clean.groupby(list(match_cols), sort=False).indices

    c_sym_arr = ctrl_clean["symbol"].astype(str).to_numpy()
    c_z_mat = ctrl_clean[z_cols].to_numpy(dtype=np.float64) if z_cols else None
    raw_cal_items = list(raw_calipers.items()) if raw_calipers else []
    c_raw_cal_cols = {col: ctrl_clean[col].to_numpy(dtype=np.float64) for col, _ in raw_cal_items}
    z_cal_items = list(z_calipers.items()) if z_calipers else []
    z_cal_idx = [distance_cols.index(col) for col, _ in z_cal_items] if (distance_cols and z_cal_items) else []
    z_cal_tol = np.array([tol for _, tol in z_cal_items], dtype=np.float64) if z_cal_items else None

    tr_records = tr_clean.reset_index(drop=True)
    tr_syms_arr = tr_records["symbol"].astype(str).to_numpy()
    tr_sig_ids = tr_records["signal_id"].to_numpy()
    tr_mkeys = [
        tuple(vals) if len(match_cols) > 1 else vals[0]
        for vals in zip(*(tr_records[c].tolist() for c in match_cols))
    ]
    tr_z_mat = tr_records[z_cols].to_numpy(dtype=np.float64) if z_cols else None
    tr_raw_cal_cols = {col: tr_records[col].to_numpy(dtype=np.float64) for col, _ in raw_cal_items}

    tr_keep_idx: List[int] = []
    tr_pos_chunks: List[np.ndarray] = []
    ctrl_pos_chunks: List[np.ndarray] = []
    w_chunks: List[np.ndarray] = []

    for ti in range(len(tr_records)):
        cand_pos = ctrl_groups.get(tr_mkeys[ti])
        if cand_pos is None or len(cand_pos) == 0:
            continue

        valid_mask = c_sym_arr[cand_pos] != tr_syms_arr[ti]
        if not valid_mask.any():
            continue
        sub_pos = cand_pos[valid_mask]

        if distance_cols:
            if raw_cal_items:
                cal_ok = np.ones(len(sub_pos), dtype=bool)
                for col, tol in raw_cal_items:
                    cal_ok &= np.abs(c_raw_cal_cols[col][sub_pos] - tr_raw_cal_cols[col][ti]) <= tol
                sub_pos = sub_pos[cal_ok]
                if len(sub_pos) == 0:
                    continue
            if z_cal_tol is not None and c_z_mat is not None and tr_z_mat is not None:
                c_sub_z = c_z_mat[sub_pos][:, z_cal_idx]
                t_sub_z = tr_z_mat[ti, z_cal_idx]
                with np.errstate(invalid="ignore"):
                    z_diff = np.abs(c_sub_z - t_sub_z)
                cal_ok = (np.isfinite(c_sub_z) & np.isfinite(t_sub_z) & (z_diff <= z_cal_tol)).all(axis=1)
                sub_pos = sub_pos[cal_ok]
                if len(sub_pos) == 0:
                    continue

            assert c_z_mat is not None and tr_z_mat is not None
            # Equal zero-variance features (0.0 vs 0.0) yield 0.0 distance; mismatched inf rows fail finite check
            z_c_sel = c_z_mat[sub_pos]
            z_t_row = tr_z_mat[ti]
            valid_dist = np.isfinite(z_c_sel).all(axis=1) & np.isfinite(z_t_row).all()
            sub_pos = sub_pos[valid_dist]
            if len(sub_pos) == 0:
                continue
            dists = np.sqrt(np.mean((c_z_mat[sub_pos] - z_t_row) ** 2, axis=1))
            k_take = len(sub_pos) if k_neighbors is None else min(int(k_neighbors), len(sub_pos))
            best_rel = np.argsort(dists, kind="mergesort")[:k_take]
            chosen_pos = sub_pos[best_rel]
        else:
            chosen_pos = sub_pos

        n_cp = len(chosen_pos)
        w_each = 1.0 / float(n_cp)
        tr_keep_idx.append(ti)
        tr_pos_chunks.append(np.full(n_cp, ti, dtype=np.int32))
        ctrl_pos_chunks.append(np.asarray(chosen_pos, dtype=np.int32))
        w_chunks.append(np.full(n_cp, w_each, dtype=np.float64))

    matched_tr_positions = sorted(set(tr_keep_idx))
    matched_n = len(matched_tr_positions)
    unmatched_n = n_tot - matched_n
    cov_pct = 100.0 * matched_n / n_tot if n_tot else 0.0
    if matched_n == 0:
        return empty_res

    tr_pos_arr = np.concatenate(tr_pos_chunks)
    ctrl_pos_arr = np.concatenate(ctrl_pos_chunks)
    w_arr = np.concatenate(w_chunks)
    del tr_pos_chunks, ctrl_pos_chunks, w_chunks

    n_pairs = int(len(tr_pos_arr))
    t_matched_df = tr_records.iloc[matched_tr_positions].reset_index(drop=True)
    matched_signal_ids = set(tr_sig_ids[matched_tr_positions])

    # Exact aggregated balance diagnostics: each matched signal sums to weight 1.0; each control row receives sum of pair weights.
    c_agg_w = np.bincount(ctrl_pos_arr, weights=w_arr, minlength=len(ctrl_clean))
    c_reuse_arr = np.bincount(ctrl_pos_arr, minlength=len(ctrl_clean))
    used_c = c_agg_w > 0
    c_used_df = ctrl_clean.loc[used_c].reset_index(drop=True)
    c_used_w = c_agg_w[used_c]
    t_unit_w = np.ones(len(t_matched_df), dtype=np.float64)

    bal = compute_balance_diagnostics(
        t_matched_df, c_used_df, c_used_w, balance_cols=balance_cols, treated_weights=t_unit_w, smd_threshold=smd_threshold
    )

    # Outcome-mature balance check at 60d computed via exact row weight aggregation (avoids giant DataFrames)
    mat60_smd = np.nan
    if "ret_mature_60d" in tr_records.columns and "ret_mature_60d" in ctrl_clean.columns:
        tr_fin60 = np.isfinite(tr_records["ret_mature_60d"].to_numpy(dtype=np.float64))
        c_fin60 = np.isfinite(ctrl_clean["ret_mature_60d"].to_numpy(dtype=np.float64))
        m60 = tr_fin60[tr_pos_arr] & c_fin60[ctrl_pos_arr]
        if m60.any():
            t_w60 = np.bincount(tr_pos_arr[m60], weights=w_arr[m60], minlength=len(tr_records))
            c_w60 = np.bincount(ctrl_pos_arr[m60], weights=w_arr[m60], minlength=len(ctrl_clean))
            t_u60 = t_w60 > 0
            c_u60 = c_w60 > 0
            mat60_smd = compute_balance_diagnostics(
                tr_records.loc[t_u60], ctrl_clean.loc[c_u60], c_w60[c_u60],
                balance_cols=balance_cols, treated_weights=t_w60[t_u60], smd_threshold=smd_threshold,
            )["max_abs_smd"]

    c_weights_by_id: Dict[str, float] = {}
    c_reuse_by_id: Dict[str, int] = {}
    for cid, ww, rc in zip(c_used_df["_cid"].astype(str), c_used_w, c_reuse_arr[used_c]):
        c_weights_by_id[cid] = c_weights_by_id.get(cid, 0.0) + float(ww)
        c_reuse_by_id[cid] = c_reuse_by_id.get(cid, 0) + int(rc)
    w_vec = np.array(list(c_weights_by_id.values()), dtype=np.float64)
    tot_w = float(w_vec.sum())
    ess = float((tot_w ** 2) / np.sum(w_vec ** 2)) if tot_w > 0 else 0.0
    max_w_share = float(100.0 * w_vec.max() / tot_w) if tot_w > 0 else 0.0

    # Attach non-outcome metadata for selection-bias audit (matched vs unmatched treatment covariates)
    unmatched_mask = np.ones(len(tr_records), dtype=bool)
    unmatched_mask[matched_tr_positions] = False
    t_unmatched_df = tr_records.iloc[unmatched_mask].reset_index(drop=True)
    unmatched_check = {}
    for col in balance_cols:
        if col in tr_records.columns and not t_unmatched_df.empty and t_unmatched_df[col].notna().any():
            unmatched_check[f"{col}_matched_minus_unmatched"] = float(t_matched_df[col].mean() - t_unmatched_df[col].mean())

    tr_sig_codes, tr_uniq_sids = pd.factorize(tr_sig_ids, sort=False)
    n_sig_codes = int(len(tr_uniq_sids))
    tr_sidx_all = (
        tr_records["sess_idx"].to_numpy(dtype=np.int64)
        if "sess_idx" in tr_records.columns
        else np.arange(len(tr_records), dtype=np.int64)
    )
    tr_ep_all = tr_records[ep_col].to_numpy() if (ep_col and ep_col in tr_records.columns) else None
    c_sym_unique, c_sym_codes = np.unique(c_sym_arr, return_inverse=True)
    n_csym = int(len(c_sym_unique))

    outcome_results: List[Dict[str, Any]] = []
    sig_ledger_cols: Dict[str, Any] = {}
    if return_signal_outcomes:
        # First matched control ID per signal + mean matched weight (`1 / n_ctrl_all`)
        first_cid = np.full(len(tr_records), "", dtype=object)
        first_w = np.full(len(tr_records), np.nan, dtype=np.float64)
        c_cid_arr = ctrl_clean["_cid"].astype(str).to_numpy()
        seen_t = set()
        for t_i, c_i, w_i in zip(tr_pos_arr, ctrl_pos_arr, w_arr):
            ti_int = int(t_i)
            if ti_int not in seen_t:
                seen_t.add(ti_int)
                first_cid[ti_int] = c_cid_arr[int(c_i)]
                first_w[ti_int] = float(w_i)
        sig_ledger_cols = {
            "signal_id": tr_sig_ids[matched_tr_positions],
            "symbol": tr_syms_arr[matched_tr_positions],
            "signal_date": tr_records.loc[matched_tr_positions, "_dt"].to_numpy(),
            "sess_idx": tr_sidx_all[matched_tr_positions],
            "sample_ctrl_id": first_cid[matched_tr_positions],
            "sample_ctrl_weight": first_w[matched_tr_positions],
        }

    for H in eval_horizons:
        for scen in (f"ret_mature_{H}d", f"ret_last_close_{H}d", f"ret_write_off_{H}d"):
            if scen not in tr_records.columns or scen not in ctrl_clean.columns:
                continue
            vt_all = tr_records[scen].to_numpy(dtype=np.float64)
            vc_all = ctrl_clean[scen].to_numpy(dtype=np.float64)
            valid_p = np.isfinite(vt_all)[tr_pos_arr] & np.isfinite(vc_all)[ctrl_pos_arr]
            if not valid_p.any():
                outcome_results.append({
                    "horizon_d": H, "scenario": scen, "mature_pairs": 0, "matched_signals": 0,
                    "post_attrition_coverage_pct": 0.0, "post_attrition_ess": 0.0,
                    "post_attrition_max_abs_smd": np.nan, "post_attrition_balance_status": "NO_MATURE_PAIRS",
                    "spread_pct": np.nan, "ci_lo_pct": np.nan, "ci_hi_pct": np.nan, "p_val": np.nan,
                    "inference_valid": False, "inference_scope": "CONSERVATIVE_ONE_AXIS_SENSITIVITY",
                    "status": "NO_MATURE_PAIRS",
                })
                continue

            vp_tr = tr_pos_arr[valid_p]
            vp_cp = ctrl_pos_arr[valid_p]
            vp_w = w_arr[valid_p]
            n_valid_pairs = int(len(vp_tr))

            sig_c_vp = tr_sig_codes[vp_tr]
            sig_w_sum = np.bincount(sig_c_vp, weights=vp_w, minlength=n_sig_codes)
            s_w = sig_w_sum[sig_c_vp]
            vp_w_norm = np.where(s_w > 0, vp_w / s_w, vp_w)
            n_mat_sigs = int(np.count_nonzero(sig_w_sum > 0))
            diffs_raw = (vt_all[vp_tr] - vc_all[vp_cp]) * 100.0

            # Post-attrition coverage, ESS, and covariate balance for this horizon & scenario
            pa_t_w = np.bincount(vp_tr, weights=vp_w_norm, minlength=len(tr_records))
            pa_c_w = np.bincount(vp_cp, weights=vp_w_norm, minlength=len(ctrl_clean))
            pa_tu = pa_t_w > 0
            pa_cu = pa_c_w > 0
            pa_cw_u = pa_c_w[pa_cu]
            pa_tot_cw = float(pa_cw_u.sum())
            pa_ess = float((pa_tot_cw ** 2) / np.sum(pa_cw_u ** 2)) if pa_tot_cw > 0 else 0.0
            pa_bal = compute_balance_diagnostics(
                tr_records.loc[pa_tu], ctrl_clean.loc[pa_cu], pa_cw_u,
                balance_cols=balance_cols, treated_weights=pa_t_w[pa_tu], smd_threshold=smd_threshold,
            )

            if return_signal_outcomes and scen in (f"ret_write_off_60d", f"ret_write_off_252d", f"ret_mature_60d", f"ret_mature_252d"):
                tr_wsum = np.bincount(vp_tr, weights=vp_w_norm, minlength=len(tr_records))
                cw_sum = np.bincount(vp_tr, weights=vc_all[vp_cp] * vp_w_norm, minlength=len(tr_records))
                n_ctrl_m = np.bincount(vp_tr, minlength=len(tr_records))
                c_exp = np.full_like(cw_sum, np.nan, dtype=np.float64)
                np.divide(cw_sum, tr_wsum, out=c_exp, where=tr_wsum > 0)
                sig_ledger_cols[f"tr_{scen}"] = vt_all[matched_tr_positions]
                sig_ledger_cols[f"ctrl_wmean_{scen}"] = c_exp[matched_tr_positions]
                sig_ledger_cols[f"n_ctrl_{scen}"] = n_ctrl_m[matched_tr_positions]

            if n_valid_pairs > pair_materialize_limit:
                # Merge pairs sharing identical (treated_row, control_symbol) cleanly: identical across all 4 bootstrap axes
                pair_keys = vp_tr.astype(np.int64) * np.int64(n_csym) + c_sym_codes[vp_cp].astype(np.int64)
                uniq_keys, inv_k = np.unique(pair_keys, return_inverse=True)
                n_uk = int(len(uniq_keys))
                w_inf = np.bincount(inv_k, weights=vp_w_norm, minlength=n_uk)
                wd_inf = np.bincount(inv_k, weights=diffs_raw * vp_w_norm, minlength=n_uk)
                diffs_inf = np.where(w_inf > 0, wd_inf / w_inf, 0.0)
                tr_c = (uniq_keys // np.int64(n_csym)).astype(np.int64)
                csym_c = (uniq_keys % np.int64(n_csym)).astype(np.int64)
                s_idx = tr_sidx_all[tr_c]
                syms_t = tr_syms_arr[tr_c]
                syms_c = c_sym_unique[csym_c]
                ep_arr = tr_ep_all[tr_c] if tr_ep_all is not None else None
                del pair_keys, uniq_keys, inv_k, wd_inf, tr_c, csym_c
            else:
                diffs_inf = diffs_raw
                w_inf = vp_w_norm
                s_idx = tr_sidx_all[vp_tr]
                syms_t = tr_syms_arr[vp_tr]
                syms_c = c_sym_arr[vp_cp]
                ep_arr = tr_ep_all[vp_tr] if tr_ep_all is not None else None

            inf = dependence_aware_inference(
                diffs_inf,
                horizon_d=H,
                sess_idx=s_idx,
                symbols=syms_t,
                control_symbols=syms_c,
                episode_ids=ep_arr,
                weights=w_inf,
            )
            outcome_results.append({
                "horizon_d": H,
                "scenario": scen,
                "mature_signals": n_mat_sigs,
                "matched_pairs": n_valid_pairs,
                "post_attrition_coverage_pct": round(100.0 * n_mat_sigs / max(1, n_tot), 2),
                "post_attrition_ess": round(pa_ess, 2),
                "post_attrition_max_abs_smd": round(float(pa_bal["max_abs_smd"]), 4) if np.isfinite(pa_bal["max_abs_smd"]) else np.nan,
                "post_attrition_balance_status": pa_bal["balance_status"],
                "spread_pct": round(float(inf["mean"]), 3) if np.isfinite(inf["mean"]) else np.nan,
                "ci_lo_pct": round(float(inf["ci_lo"]), 3) if np.isfinite(inf["ci_lo"]) else np.nan,
                "ci_hi_pct": round(float(inf["ci_hi"]), 3) if np.isfinite(inf["ci_hi"]) else np.nan,
                "p_val": round(float(inf["p_val"]), 4) if np.isfinite(inf["p_val"]) else np.nan,
                "inference_valid": bool(inf["inference_valid"]),
                "inference_scope": inf.get("inference_scope", "CONSERVATIVE_ONE_AXIS_SENSITIVITY"),
                "balance_status": bal["balance_status"],
                "status": inf["status"],
            })

    if n_pairs <= pair_materialize_limit:
        pairs_df = pd.DataFrame({
            "signal_id": tr_sig_ids[tr_pos_arr],
            "tr_pos": tr_pos_arr,
            "ctrl_pos": ctrl_pos_arr,
            "weight": w_arr,
        })
        t_pair_df = tr_records.iloc[tr_pos_arr].reset_index(drop=True)
        c_pair_df = ctrl_clean.iloc[ctrl_pos_arr].reset_index(drop=True)
        w_out = w_arr
    else:
        pairs_df = pd.DataFrame()
        t_pair_df = pd.DataFrame()
        c_pair_df = pd.DataFrame()
        w_out = np.array([], dtype=np.float64)

    return {
        "total_signals": n_tot,
        "matched_n": matched_n,
        "unmatched_n": unmatched_n,
        "coverage_pct": round(cov_pct, 2),
        "unique_controls": int(len(c_weights_by_id)),
        "effective_control_n": round(ess, 2),
        "max_control_weight_share_pct": round(max_w_share, 2),
        "max_control_reuse": int(max(c_reuse_by_id.values())),
        "balance": bal,
        "mature_balance_60d_max_abs_smd": mat60_smd,
        "matched_signal_ids": matched_signal_ids,
        "unmatched_bias_check": unmatched_check,
        "pairs_df": pairs_df,
        "t_pair_df": t_pair_df,
        "c_pair_df": c_pair_df,
        "weights": w_out,
        "outcome_results": outcome_results,
        "signal_outcomes_df": pd.DataFrame(sig_ledger_cols) if return_signal_outcomes else pd.DataFrame(),
    }
