"""Production candidate-ranking overlay parity checks and diagnostics (v2)."""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple
import numpy as np
import pandas as pd

from .inference import dependence_aware_inference


def assert_overlay_candidate_parity(
    native_df: pd.DataFrame,
    overlay_df: pd.DataFrame,
    decision_date: pd.Timestamp,
    label: str = "OVERLAY",
) -> None:
    """Strictly verify candidate set equality BEFORE any empty skip."""
    nat_set = set(native_df.index) if not native_df.empty else set()
    ov_set = set(overlay_df.index) if not overlay_df.empty else set()
    if nat_set != ov_set:
        only_nat = sorted(map(str, nat_set - ov_set))[:5]
        only_ov = sorted(map(str, ov_set - nat_set))[:5]
        raise AssertionError(
            f"{label} altered candidate eligibility on {pd.Timestamp(decision_date).date()}: "
            f"only_native={only_nat}, only_overlay={only_ov}"
        )


def _lookup_raw_close(uni: Dict[str, pd.DataFrame], sym: str, dec_dt: pd.Timestamp) -> float:
    df = uni.get(str(sym))
    if df is None or df.empty:
        return np.nan
    sub = df.loc[pd.to_datetime(df["date"]) == dec_dt]
    if sub.empty:
        return np.nan
    if "raw_close" in sub.columns:
        v = pd.to_numeric(sub["raw_close"].iloc[0], errors="coerce")
        return float(v) if np.isfinite(v) else np.nan
    if "close" in sub.columns:
        v = pd.to_numeric(sub["close"].iloc[0], errors="coerce")
        return float(v) if np.isfinite(v) else np.nan
    return np.nan


def evaluate_rank_overlay_diagnostics_v2(
    s_nat: Any,
    s_ov: Any,
    universe_nat: Dict[str, pd.DataFrame],
    universe_ov: Dict[str, pd.DataFrame],
    outcomes_df: pd.DataFrame,
    decision_dates: Sequence[pd.Timestamp],
    config: Any,
    budgets: Sequence[int] = (5, 10, 15),
    horizons: Sequence[int] = (20, 60, 126, 252),
    label: str = "RANK_OVERLAY",
    min_full_panel_symbols: int = 100,
    return_details: bool = False,
) -> Tuple[pd.DataFrame, pd.DataFrame] | Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Evaluate candidate ranking changes transparently under BOTH outcome coverage asymmetry and cash-aware/equal-count controls.

    Preserves all intended candidate selections rather than silently dropping missing-outcome symbols (including
    Rs 10-20 native candidates absent from stricter >=Rs 20 standalone outcome panels) or failed next-day executions.
    Explicitly labeled `CANDIDATE_RANKING_DIAGNOSTIC_ONLY_STATELESS_HOLDINGS` (NOT portfolio performance).
    """
    if len(universe_nat) < min_full_panel_symbols:
        raise ValueError(
            f"{label} received only {len(universe_nat)} symbols (< {min_full_panel_symbols}); "
            "pass full cross-sectional universe to preserve native RS percentile rank parity."
        )

    out_c = outcomes_df.copy()
    out_c["date"] = pd.to_datetime(out_c["date"])
    out_lk = out_c.set_index(["symbol", "date"])
    pick_rows: List[Dict[str, Any]] = []
    overlap_rows: List[Dict[str, Any]] = []

    for dec_dt in sorted(pd.to_datetime(list(decision_dates))):
        nc = s_nat.select_entry_candidates(universe_nat, dec_dt, {}, config)
        oc = s_ov.select_entry_candidates(universe_ov, dec_dt, {}, config)
        # Mandatory BEFORE checking empty: catches native-empty vs overlay-nonempty & vice-versa!
        assert_overlay_candidate_parity(nc, oc, dec_dt, label=label)
        if nc.empty:
            continue

        pool_sz = len(nc)
        for k in budgets:
            t_nat = list(nc.index[:k])
            t_ov = list(oc.index[:k])
            ov_pct = len(set(t_nat) & set(t_ov)) / max(1, min(k, pool_sz)) * 100.0
            overlap_rows.append({
                "arm": label, "budget_k": k, "decision_date": dec_dt,
                "pool_size": pool_sz, "overlap_pct": ov_pct,
            })
            for variant, syms, uni_ref in (("NATIVE", t_nat, universe_nat), ("OVERLAY", t_ov, universe_ov)):
                for rank_i, s in enumerate(syms, start=1):
                    s_str = str(s)
                    in_out = (s_str, dec_dt) in out_lk.index
                    raw_px = _lookup_raw_close(uni_ref, s_str, dec_dt)
                    if in_out:
                        o = out_lk.loc[(s_str, dec_dt)]
                        if isinstance(o, pd.DataFrame):
                            o = o.iloc[0]
                        ex_ok = bool(o["exec_ok"])
                        pick_status = "EXEC_OK" if ex_ok else "EXEC_FAILED"
                        s_idx = int(o["sess_idx"]) if "sess_idx" in o.index else -1
                        rej_reason = str(o["entry_reject_reason"]) if "entry_reject_reason" in o.index else ("OK" if ex_ok else "FAILED")
                    else:
                        o = None
                        ex_ok = False
                        pick_status = "MISSING_FROM_OUTCOMES"
                        s_idx = -1
                        rej_reason = "MISSING_FROM_OUTCOMES"

                    miss_10_20 = bool((not in_out) and np.isfinite(raw_px) and (10.0 <= raw_px < 20.0))
                    row: Dict[str, Any] = {
                        "arm": label,
                        "diagnostic_scope": "CANDIDATE_RANKING_DIAGNOSTIC_ONLY_STATELESS_HOLDINGS",
                        "budget_k": int(k),
                        "variant": variant,
                        "decision_date": dec_dt,
                        "sess_idx": s_idx,
                        "pick_rank": rank_i,
                        "symbol": s_str,
                        "cand_raw_close": raw_px,
                        "in_outcomes": bool(in_out),
                        "exec_ok": bool(ex_ok),
                        "pick_status": pick_status,
                        "entry_reject_reason": rej_reason,
                        "missing_raw_px_10_20": miss_10_20,
                    }
                    for H in horizons:
                        for prefix in ("ret_mature", "ret_last_close", "ret_write_off", "touch_2x"):
                            col = f"{prefix}_{H}d"
                            row[col] = o[col] if (o is not None and col in o.index) else np.nan
                    pick_rows.append(row)

    picks_df = pd.DataFrame(pick_rows)
    ov_df = pd.DataFrame(overlap_rows)
    if picks_df.empty:
        return (pd.DataFrame(), pd.DataFrame(), pd.DataFrame()) if return_details else (pd.DataFrame(), pd.DataFrame())

    summary_rows: List[Dict[str, Any]] = []
    delta_rows: List[Dict[str, Any]] = []
    for k, grp in picks_df.groupby("budget_k"):
        ov_pct_mean = float(ov_df[ov_df["budget_k"] == k]["overlap_pct"].mean())
        pool_mean = float(ov_df[ov_df["budget_k"] == k]["pool_size"].mean())
        date_sidx = grp[grp["sess_idx"] >= 0].groupby("decision_date")["sess_idx"].first().to_dict()

        for variant in ("NATIVE", "OVERLAY"):
            sub = grp[grp["variant"] == variant]
            intended_n = int(len(sub))
            miss_n = int((~sub["in_outcomes"]).sum())
            miss_10_20_n = int(sub["missing_raw_px_10_20"].sum())
            fail_n = int((sub["in_outcomes"] & (~sub["exec_ok"])).sum())
            ok_sub = sub[sub["exec_ok"]]
            ok_n = int(len(ok_sub))
            rec: Dict[str, Any] = {
                "arm": label,
                "diagnostic_scope": "CANDIDATE_RANKING_DIAGNOSTIC_ONLY_STATELESS_HOLDINGS",
                "budget_k": int(k),
                "variant": variant,
                "decision_dates": int(sub["decision_date"].nunique()),
                "intended_picks_n": intended_n,
                "missing_outcome_n": miss_n,
                "missing_outcome_pct": round(100.0 * miss_n / max(1, intended_n), 2),
                "missing_raw_px_10_20_n": miss_10_20_n,
                "exec_failed_n": fail_n,
                "exec_ok_n": ok_n,
                "picks_n": ok_n,
                "avg_pool_size": round(pool_mean, 1),
                "mean_overlap_pct": round(ov_pct_mean, 1),
            }
            for H in horizons:
                wo_col = f"ret_write_off_{H}d"
                lc_col = f"ret_last_close_{H}d"
                rec[f"mature_{H}d_n"] = int(ok_sub[f"ret_mature_{H}d"].notna().sum()) if f"ret_mature_{H}d" in ok_sub.columns else 0
                for tag_k, col_k in (("lc", lc_col), ("wo", wo_col)):
                    if col_k in ok_sub.columns:
                        rec[f"mean_{tag_k}_{H}d_pct"] = round(float(ok_sub[col_k].dropna().mean() * 100.0), 3) if ok_sub[col_k].notna().any() else np.nan
                # Cash-aware mean over resolved outcome slots (exec_ok=False gets 0.0 idle cash; excludes missing outcomes)
                if wo_col in sub.columns:
                    known = sub["in_outcomes"] & ((~sub["exec_ok"]) | sub[wo_col].notna())
                    if known.any():
                        vals = np.where(sub.loc[known, "exec_ok"], sub.loc[known, wo_col].to_numpy(dtype=float), 0.0)
                        rec[f"mean_cash_wo_{H}d_pct"] = round(float(np.mean(vals) * 100.0), 3)
                    else:
                        rec[f"mean_cash_wo_{H}d_pct"] = np.nan
            summary_rows.append(rec)

        for H in horizons:
            for col_k in (f"ret_last_close_{H}d", f"ret_write_off_{H}d"):
                if col_k not in grp.columns:
                    continue
                nat_ok = grp[(grp["variant"] == "NATIVE") & grp["exec_ok"]]
                ov_ok = grp[(grp["variant"] == "OVERLAY") & grp["exec_ok"]]
                nat_d = nat_ok.groupby("decision_date")[col_k].mean()
                ov_d = ov_ok.groupby("decision_date")[col_k].mean()
                common_d = nat_d.index.intersection(ov_d.index)
                diff = (ov_d.loc[common_d] - nat_d.loc[common_d]).dropna() * 100.0

                nat_cov = float(len(nat_ok) / max(1, len(grp[grp["variant"] == "NATIVE"])) * 100.0)
                ov_cov = float(len(ov_ok) / max(1, len(grp[grp["variant"] == "OVERLAY"])) * 100.0)
                if len(diff):
                    s_arr = np.array([date_sidx.get(d, -1) for d in diff.index], dtype=np.int64)
                    inf = dependence_aware_inference(
                        diff.to_numpy(float), horizon_d=H, sess_idx=s_arr, symbols=diff.index.astype(str).to_numpy()
                    )
                    delta_rows.append({
                        "arm": label,
                        "diagnostic_scope": "CANDIDATE_RANKING_DIAGNOSTIC_ONLY_STATELESS_HOLDINGS",
                        "comparison_mode": "FILLED_EXECUTABLE_UNWEIGHTED_DATES",
                        "budget_k": int(k),
                        "metric": col_k,
                        "decision_dates": int(len(diff)),
                        "nat_outcome_cov_pct": round(nat_cov, 2),
                        "ov_outcome_cov_pct": round(ov_cov, 2),
                        "avg_pool_size": round(pool_mean, 1),
                        "mean_overlap_pct": round(ov_pct_mean, 1),
                        "delta_mean_pct": round(float(inf["mean"]), 3) if np.isfinite(inf["mean"]) else np.nan,
                        "delta_ci_lo_pct": round(float(inf["ci_lo"]), 3) if np.isfinite(inf["ci_lo"]) else np.nan,
                        "delta_ci_hi_pct": round(float(inf["ci_hi"]), 3) if np.isfinite(inf["ci_hi"]) else np.nan,
                        "delta_p_val": round(float(inf["p_val"]), 4) if np.isfinite(inf["p_val"]) else np.nan,
                        "inference_valid": bool(inf["inference_valid"]),
                        "inference_scope": inf.get("inference_scope", "CONSERVATIVE_ONE_AXIS_SENSITIVITY"),
                        "status": inf["status"],
                    })

            # Same-date EQUAL_EXEC_COUNT comparison (trim both sides to identical n_common resolved picks per date)
            wo_col = f"ret_write_off_{H}d"
            if wo_col in grp.columns:
                eq_diffs: List[Tuple[pd.Timestamp, float]] = []
                cash_diffs: List[Tuple[pd.Timestamp, float]] = []
                for dt, gdt in grp.groupby("decision_date"):
                    gn = gdt[(gdt["variant"] == "NATIVE") & gdt["in_outcomes"]].sort_values("pick_rank")
                    go = gdt[(gdt["variant"] == "OVERLAY") & gdt["in_outcomes"]].sort_values("pick_rank")
                    gn_ok = gn[gn["exec_ok"] & gn[wo_col].notna()]
                    go_ok = go[go["exec_ok"] & go[wo_col].notna()]
                    nc_n = min(len(gn_ok), len(go_ok))
                    if nc_n > 0:
                        d_eq = (float(go_ok.iloc[:nc_n][wo_col].mean()) - float(gn_ok.iloc[:nc_n][wo_col].mean())) * 100.0
                        eq_diffs.append((dt, d_eq))
                    # Cash-aware only on dates where BOTH sides have zero MISSING_FROM_OUTCOMES and all fills resolved or failed cleanly
                    gn_all = gdt[gdt["variant"] == "NATIVE"]
                    go_all = gdt[gdt["variant"] == "OVERLAY"]
                    if bool(gn_all["in_outcomes"].all()) and bool(go_all["in_outcomes"].all()):
                        gn_res = (~gn_all["exec_ok"]) | gn_all[wo_col].notna()
                        go_res = (~go_all["exec_ok"]) | go_all[wo_col].notna()
                        if bool(gn_res.all()) and bool(go_res.all()):
                            vn = np.where(gn_all["exec_ok"], gn_all[wo_col].to_numpy(dtype=float), 0.0)
                            vo = np.where(go_all["exec_ok"], go_all[wo_col].to_numpy(dtype=float), 0.0)
                            cash_diffs.append((dt, (float(np.mean(vo)) - float(np.mean(vn))) * 100.0))

                for mode_lbl, pair_list in (("SAME_DATE_EQUAL_EXEC_COUNT", eq_diffs), ("SAME_DATE_CASH_AWARE_INTENDED", cash_diffs)):
                    if not pair_list:
                        continue
                    dts_m = [x[0] for x in pair_list]
                    vals_m = np.array([x[1] for x in pair_list], dtype=np.float64)
                    s_arr = np.array([date_sidx.get(d, -1) for d in dts_m], dtype=np.int64)
                    inf_m = dependence_aware_inference(vals_m, horizon_d=H, sess_idx=s_arr, symbols=np.array([str(d) for d in dts_m]))
                    delta_rows.append({
                        "arm": label,
                        "diagnostic_scope": "CANDIDATE_RANKING_DIAGNOSTIC_ONLY_STATELESS_HOLDINGS",
                        "comparison_mode": mode_lbl,
                        "budget_k": int(k),
                        "metric": wo_col,
                        "decision_dates": int(len(pair_list)),
                        "nat_outcome_cov_pct": round(nat_cov, 2),
                        "ov_outcome_cov_pct": round(ov_cov, 2),
                        "avg_pool_size": round(pool_mean, 1),
                        "mean_overlap_pct": round(ov_pct_mean, 1),
                        "delta_mean_pct": round(float(inf_m["mean"]), 3) if np.isfinite(inf_m["mean"]) else np.nan,
                        "delta_ci_lo_pct": round(float(inf_m["ci_lo"]), 3) if np.isfinite(inf_m["ci_lo"]) else np.nan,
                        "delta_ci_hi_pct": round(float(inf_m["ci_hi"]), 3) if np.isfinite(inf_m["ci_hi"]) else np.nan,
                        "delta_p_val": round(float(inf_m["p_val"]), 4) if np.isfinite(inf_m["p_val"]) else np.nan,
                        "inference_valid": bool(inf_m["inference_valid"]),
                        "inference_scope": inf_m.get("inference_scope", "CONSERVATIVE_ONE_AXIS_SENSITIVITY"),
                        "status": inf_m["status"],
                    })

    if return_details:
        return pd.DataFrame(summary_rows), pd.DataFrame(delta_rows), picks_df
    return pd.DataFrame(summary_rows), pd.DataFrame(delta_rows)
