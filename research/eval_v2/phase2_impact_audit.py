"""Phase 2 Targeted Historical Impact & Materiality Audit across Tracks 0, 1, and 2 (read-only comparator)."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (str(REPO_ROOT), str(REPO_ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

OUT_AUDIT = REPO_ROOT / "results" / "research" / "eval_v2_remediation_2026-12-05"
LEDGER_DIR = OUT_AUDIT / "_ledgers"
OUT_AUDIT.mkdir(parents=True, exist_ok=True)
LEDGER_DIR.mkdir(parents=True, exist_ok=True)


def audit_out_win_diffs() -> Dict[str, Any]:
    """Compare original Track 2 out_win.parquet vs v2 out_win.parquet across all rows."""
    p_old = REPO_ROOT / "results/research/volume_participation_2026_12/phase1_2022_2026/_prepared/out_win.parquet"
    p_new = REPO_ROOT / "results/research/volume_participation_2026_12/phase1_2022_2026_v2/_prepared/out_win.parquet"

    need_cols = ["symbol", "date", "exec_ok"]
    for H in (20, 60, 252, 504):
        need_cols.extend([f"status_{H}d", f"ret_mature_{H}d", f"ret_write_off_{H}d", f"touch_2x_{H}d", f"touch_3x_{H}d", f"touch_5x_{H}d", f"touch_2x_raw_{H}d"])
    need_cols = list(dict.fromkeys(need_cols))
    import pyarrow.parquet as pq
    old_schema = set(pq.read_schema(p_old).names)
    new_schema = set(pq.read_schema(p_new).names)
    common_cols = [c for c in need_cols if c in old_schema and c in new_schema]
    new_extra = [f"path_complete_{H}d" for H in (20, 60, 252, 504) if f"path_complete_{H}d" in new_schema]

    d_old = pd.read_parquet(p_old, columns=common_cols)
    d_new = pd.read_parquet(p_new, columns=list(dict.fromkeys(common_cols + new_extra)))
    d_old["date"] = pd.to_datetime(d_old["date"])
    d_new["date"] = pd.to_datetime(d_new["date"])

    m = d_old.merge(d_new, on=["symbol", "date"], suffixes=("_old", "_new"), how="inner")
    n_rows = int(len(m))
    summary: Dict[str, Any] = {"aligned_out_win_rows": n_rows}

    status_changes = []
    for H in (20, 60, 252, 504):
        so = m[f"status_{H}d_old"].astype(str)
        sn = m[f"status_{H}d_new"].astype(str)
        n_mat_old = int((so == "MATURE").sum())
        n_mat_new = int((sn == "MATURE").sum())
        n_inc_path = int((sn == "MATURE_ENDPOINT_INCOMPLETE_PATH").sum())
        n_mat_to_inc = int(((so == "MATURE") & (sn == "MATURE_ENDPOINT_INCOMPLETE_PATH")).sum())
        status_changes.append({
            "horizon_d": H,
            "old_mature_n": n_mat_old,
            "new_mature_strict_n": n_mat_new,
            "new_incomplete_path_n": n_inc_path,
            "mature_to_incomplete_path_n": n_mat_to_inc,
            "mature_to_incomplete_path_pct": round(100.0 * n_mat_to_inc / max(1, n_mat_old), 4),
        })
    summary["missing_path_status_changes"] = status_changes

    slip_stats = []
    for H in (20, 60, 252, 504):
        ro = m[f"ret_mature_{H}d_old"]
        rn = m[f"ret_mature_{H}d_new"]
        both = ro.notna() & rn.notna()
        diff_pp = (rn[both] - ro[both]) * 100.0
        slip_stats.append({
            "horizon_d": H,
            "common_mature_n": int(both.sum()),
            "old_mean_ret_pct": round(float(ro[both].mean() * 100.0), 4),
            "new_mean_ret_pct": round(float(rn[both].mean() * 100.0), 4),
            "mean_diff_pp": round(float(diff_pp.mean()), 4),
            "median_diff_pp": round(float(diff_pp.median()), 4),
        })
    summary["exit_slippage_out_win"] = slip_stats

    label_summary = []
    changed_rows_parts = []
    for H in (20, 60, 252, 504):
        for mult_lbl in ("2x", "3x", "5x"):
            col = f"touch_{mult_lbl}_{H}d"
            if f"{col}_old" not in m.columns or f"{col}_new" not in m.columns:
                continue
            vo = m[f"{col}_old"]
            vn = m[f"{col}_new"]
            old_pos = int((vo == 1.0).sum())
            new_pos = int((vn == 1.0).sum())
            both_val = vo.notna() & vn.notna()
            flips = both_val & (vo != vn)
            flip_1_to_0 = int((flips & (vo == 1.0) & (vn == 0.0)).sum())
            flip_0_to_1 = int((flips & (vo == 0.0) & (vn == 1.0)).sum())
            masked_to_nan = int((vo.notna() & vn.isna()).sum())
            label_summary.append({
                "horizon_d": H,
                "label": col,
                "old_non_na_n": int(vo.notna().sum()),
                "old_positive_n": old_pos,
                "new_positive_n": new_pos,
                "strict_both_finite_n": int(both_val.sum()),
                "value_flip_1_to_0_n": flip_1_to_0,
                "value_flip_0_to_1_n": flip_0_to_1,
                "value_flip_pct_of_old_pos": round(100.0 * flip_1_to_0 / max(1, old_pos), 4),
                "masked_incomplete_path_nan_n": masked_to_nan,
            })
            if flips.any():
                sub_f = m.loc[flips, ["symbol", "date", f"status_{H}d_old", f"status_{H}d_new"]].copy()
                sub_f["horizon_d"] = H
                sub_f["label"] = col
                sub_f["old_val"] = vo[flips].to_numpy()
                sub_f["new_val"] = vn[flips].to_numpy()
                sub_f["change_type"] = "PRE_ENTRY_CONTAMINATION_OR_TRUNCATED_T5"
                sub_f.rename(columns={f"status_{H}d_old": "old_status", f"status_{H}d_new": "new_status"}, inplace=True)
                changed_rows_parts.append(sub_f)

    summary["multibagger_label_changes"] = label_summary
    if changed_rows_parts:
        chg_df = pd.concat(changed_rows_parts, ignore_index=True)
        chg_df.to_csv(LEDGER_DIR / "changed_multibagger_labels.csv.gz", index=False, compression="gzip")
        summary["changed_multibagger_ledger_rows"] = int(len(chg_df))
    else:
        pd.DataFrame(columns=["symbol", "date", "horizon_d", "label", "old_val", "new_val", "change_type"]).to_csv(
            LEDGER_DIR / "changed_multibagger_labels.csv.gz", index=False, compression="gzip"
        )
        summary["changed_multibagger_ledger_rows"] = 0
    return summary


def compare_weekly_exec_filtering(study_name: str, new_ledgers_path: Path) -> Dict[str, Any]:
    """Quantify top-K selections changed by future exec_ok filtering and failed execution frequency."""
    wk_p = new_ledgers_path / "weekly_intended_picks.csv.gz"
    if not wk_p.exists():
        return {"error": f"missing {wk_p}"}
    intended = pd.read_csv(wk_p)
    tot_intended = int(len(intended))
    failed_n = int((intended["exec_ok"] != True).sum())
    by_sel = []
    for (tier, sel), g in intended.groupby(["tier", "selector"]):
        n_tot = int(len(g))
        n_fail = int((g["exec_ok"] != True).sum())
        n_dates_with_fail = int(g.loc[g["exec_ok"] != True, "date"].nunique())
        by_sel.append({
            "study": study_name, "tier": tier, "selector": sel,
            "intended_picks_n": n_tot, "failed_exec_n": n_fail,
            "failed_exec_pct": round(100.0 * n_fail / max(1, n_tot), 3),
            "dates_affected_by_exec_fail": n_dates_with_fail,
        })
    return {
        "study": study_name,
        "total_intended_picks": tot_intended,
        "failed_exec_n": failed_n,
        "failed_exec_pct": round(100.0 * failed_n / max(1, tot_intended), 3),
        "dates_with_failed_pick": int(intended.loc[intended["exec_ok"] != True, "date"].nunique()),
        "by_selector": by_sel,
    }


def main() -> None:
    report: Dict[str, Any] = {}
    report["out_win_diffs"] = audit_out_win_diffs()
    report["track2_weekly_exec"] = compare_weekly_exec_filtering(
        "track2_volume_participation",
        REPO_ROOT / "results/research/volume_participation_2026_12/phase1_2022_2026_v2/_ledgers",
    )
    report["track1_weekly_exec"] = compare_weekly_exec_filtering(
        "track1_correction_resilience",
        REPO_ROOT / "results/research/correction_resilience_2026_12/phase1_2022_2026_v2/_ledgers",
    )
    t2_old = REPO_ROOT / "results/research/volume_participation_2026_12/phase1_2022_2026"
    t2_new = REPO_ROOT / "results/research/volume_participation_2026_12/phase1_2022_2026_v2"
    cap_old = pd.read_csv(t2_old / "multibagger_and_missed_tm_capture.csv")
    cap_new = pd.read_csv(t2_new / "multibagger_and_missed_tm_capture.csv")
    report["track2_tm_capture_252d_diff"] = {
        "old_252d_rows": cap_old[cap_old["horizon_d"] == 252][["tier", "arm", "captured_episodes", "tm_missed_top15_gt_episodes", "tm_missed_pool_gt_episodes"]].to_dict("records"),
        "new_252d_rows": cap_new[cap_new["horizon_d"] == 252][["tier", "arm", "broad_overlap_episodes", "pre_target_captured_episodes", "legacy_broad_tm_missed_top15_gt_episodes", "pre_target_tm_missed_top15_gt_episodes", "legacy_broad_tm_missed_pool_gt_episodes", "pre_target_tm_missed_pool_gt_episodes"]].to_dict("records"),
    }
    mc_old = pd.read_csv(t2_old / "matched_comparisons.csv")
    mc_new = pd.read_csv(t2_new / "matched_comparisons.csv")
    report["track2_matched_bh_summary"] = {
        "old_valid_bh_lt_010": int((mc_old["inference_valid"] & (mc_old["bh_q"] < 0.10)).sum()),
        "new_valid_bh_lt_010": int((mc_new["inference_valid"] & (mc_new["bh_q"] < 0.10)).sum()),
        "old_min_q": float(mc_old.loc[mc_old["inference_valid"], "bh_q"].min()),
        "new_min_q": float(mc_new.loc[mc_new["inference_valid"], "bh_q"].min()),
    }
    report["track2_overlay_coverage"] = pd.read_csv(t2_new / "overlay_summary.csv").to_dict("records")
    t1_old = REPO_ROOT / "results/research/correction_resilience_2026_12/phase1_2022_2026"
    t1_new = REPO_ROOT / "results/research/correction_resilience_2026_12/phase1_2022_2026_v2"
    t1_mc_old = pd.read_csv(t1_old / "matched_comparisons.csv")
    t1_mc_new = pd.read_csv(t1_new / "matched_comparisons.csv")
    report["track1_matched_bh_summary"] = {
        "old_valid_bh_lt_010": int((t1_mc_old["inference_valid"] & (t1_mc_old["bh_q"] < 0.10)).sum()),
        "new_valid_bh_lt_010": int((t1_mc_new["inference_valid"] & (t1_mc_new["bh_q"] < 0.10)).sum()),
        "old_balanced_rows": int((t1_mc_old["balance_status"] == "BALANCED_ABS_SMD_LT_0.1").sum()),
        "new_balanced_rows": int((t1_mc_new["balance_status"] == "BALANCED_ABS_SMD_LT_0.1").sum()),
    }
    report["track1_overlay_coverage"] = pd.read_csv(t1_new / "overlay_summary.csv").to_dict("records")
    (OUT_AUDIT / "phase2_materiality_assessment.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print("WROTE:", OUT_AUDIT / "phase2_materiality_assessment.json")


if __name__ == "__main__":
    main()
