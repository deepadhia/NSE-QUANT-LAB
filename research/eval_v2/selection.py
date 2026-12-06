"""Causal decision-date weekly candidate selection and decoupled execution/outcome attribution (v2)."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import numpy as np
import pandas as pd


def _aggregate_pick_slice(
    df: pd.DataFrame,
    selector_name: str,
    sample_label: str,
    tier_label: str = "",
    try_next_df: Optional[pd.DataFrame] = None,
) -> Dict[str, Any]:
    """Compute transparent intended vs filled vs failed vs cash-aware metrics on a weekly pick slice."""
    if df.empty:
        return {}
    intended_n = int(len(df))
    has_out = df["in_outcomes"].fillna(False).to_numpy(dtype=bool) if "in_outcomes" in df.columns else np.ones(intended_n, dtype=bool)
    exec_arr = (df["exec_ok"] == True).to_numpy(dtype=bool) & has_out
    filled = df.loc[exec_arr]
    filled_n = int(len(filled))
    miss_out_n = int((~has_out).sum())
    failed_n = int((has_out & (df["exec_ok"] != True)).sum())
    idle_cash_pct = round(100.0 * (intended_n - filled_n) / max(1, intended_n), 2)

    rec: Dict[str, Any] = {
        "tier": tier_label,
        "sample": sample_label,
        "selector": selector_name,
        "dates": int(df["date"].nunique()),
        "intended_picks_n": intended_n,
        "filled_picks_n": filled_n,
        "failed_exec_n": failed_n,
        "missing_outcome_n": miss_out_n,
        "fill_rate_pct": round(100.0 * filled_n / max(1, intended_n), 2),
        "idle_cash_pct": idle_cash_pct,
        "cash_metric_scope": "FAILED_INTENDED_FILLS_ONLY_NOT_UNUSED_BUDGET_SLOTS",
        "picks_n": filled_n,
        "unique_syms": int(df["symbol"].nunique()),
        "unique_filled_syms": int(filled["symbol"].nunique()),
    }

    for H in (20, 60, 126, 252):
        wo_col = f"ret_write_off_{H}d"
        lc_col = f"ret_last_close_{H}d"
        if wo_col not in df.columns:
            continue
        f_wo = pd.to_numeric(filled[wo_col], errors="coerce") if not filled.empty else pd.Series(dtype=float)
        mat_n = int(f_wo.notna().sum())
        rec[f"mat_{H}d_n"] = mat_n
        rec[f"mean_wo_{H}d_pct"] = round(float(f_wo.dropna().mean() * 100.0), 3) if mat_n else np.nan
        if lc_col in df.columns:
            f_lc = pd.to_numeric(filled[lc_col], errors="coerce") if not filled.empty else pd.Series(dtype=float)
            rec[f"mean_lc_{H}d_pct"] = round(float(f_lc.dropna().mean() * 100.0), 3) if f_lc.notna().any() else np.nan
        # Intended-fill-adjusted slot mean: resolved failed intended fills earn 0.0 idle cash; excludes missing-outcome
        # uncertainty and does NOT assign cash to unfilled budget slots (< K candidates). Full-budget K=10 & strict
        # equal-count comparisons are deferred to the queued Static RS robustness study.
        known_slot = has_out & ((~exec_arr) | pd.to_numeric(df[wo_col], errors="coerce").notna().to_numpy(dtype=bool))
        if known_slot.any():
            slot_vals = np.where(exec_arr[known_slot], pd.to_numeric(df.loc[known_slot, wo_col], errors="coerce").to_numpy(dtype=float), 0.0)
            rec[f"mean_cash_wo_{H}d_pct"] = round(float(np.mean(slot_vals) * 100.0), 3)
        else:
            rec[f"mean_cash_wo_{H}d_pct"] = np.nan

    t2_col = "touch_2x_252d"
    if t2_col in df.columns:
        t2_vals = pd.to_numeric(filled[t2_col], errors="coerce").dropna() if not filled.empty else pd.Series(dtype=float)
        rec["touch_2x_252d_n"] = int(len(t2_vals))
        rec["touch_2x_252d_pct"] = round(float(t2_vals.mean() * 100.0), 2) if len(t2_vals) else np.nan
    mae_col = "mae_60d"
    if mae_col in df.columns:
        m60 = pd.to_numeric(filled[mae_col], errors="coerce").dropna() if not filled.empty else pd.Series(dtype=float)
        rec["mean_mae_60d_pct"] = round(float(m60.mean() * 100.0), 2) if len(m60) else np.nan

    if try_next_df is not None:
        if not df.empty and not try_next_df.empty:
            tn_sub = try_next_df[try_next_df["date"].isin(df["date"].unique())]
        else:
            tn_sub = try_next_df
        tn_filled = int(len(tn_sub)) if not tn_sub.empty else 0
        tn_subs = int((tn_sub["intended_rank"] > int(tn_sub["budget_k"].iloc[0])).sum()) if (not tn_sub.empty and "budget_k" in tn_sub.columns) else 0
        rec["try_next_filled_n"] = tn_filled
        rec["try_next_subs_n"] = tn_subs
        rec["try_next_idle_cash_pct"] = round(100.0 * max(0, intended_n - tn_filled) / max(1, intended_n), 2)
        if not tn_sub.empty and "ret_write_off_252d" in tn_sub.columns:
            tn_252 = pd.to_numeric(tn_sub["ret_write_off_252d"], errors="coerce").dropna()
            rec["try_next_wo_252d_pct"] = round(float(tn_252.mean() * 100.0), 3) if len(tn_252) else np.nan
        else:
            rec["try_next_wo_252d_pct"] = np.nan

    return rec


def select_equal_budget_weekly_candidates(
    causal_candidates_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    score_col: str,
    selector_name: str,
    budget_k: int = 10,
    tie_cols: Sequence[str] = (),
    eval_try_next: bool = False,
    tier_label: str = "",
) -> Dict[str, Any]:
    """Freeze Friday top-K intended selections cleanly using decision-date data only, BEFORE attaching outcomes.

    1) `causal_candidates_df` MUST contain strictly decision-date features (`symbol`, `date`, `score_col`, optional `tie_cols`).
       Outcome columns (`exec_ok`, `ret_*`) are stripped if accidentally present before ranking.
    2) Ranks full predeclared daily queue deterministically: `(-score, *tie_cols, +symbol)`.
    3) Freezes top-`budget_k` `intended_df`, then merges `outcomes_df` on `(symbol, date)` preserving failed fills.
    4) If `eval_try_next=True`, simulates execution along the frozen ordered queue up to `budget_k` fills.
    """
    if causal_candidates_df.empty:
        return {"intended_df": pd.DataFrame(), "try_next_df": pd.DataFrame(), "queue_df": pd.DataFrame(), "summary_row": {}}

    # Strip any outcome columns BEFORE ranking so future bar information can NEVER affect intended selection
    # (Preserve causal backward features such as ret_1d, ret_21, ret_63, ret_252!)
    fwd_ret_exact = {f"ret_{h}d" for h in (5, 10, 20, 40, 60, 126, 252, 504, 756)}
    out_only_cols = {
        c for c in causal_candidates_df.columns
        if c in {"exec_ok", "entry_reject_reason", "entry_date", "entry_fill"}
        or c in fwd_ret_exact
        or c.startswith((
            "ret_mature_", "ret_last_close_", "ret_write_off_", "ret_wo_",
            "mae_", "mfe_", "max_mult_", "touch_", "cens_", "ended_",
            "status_", "susp_gap_", "endpoint_complete_", "path_complete_",
            "path_obs_status_", "first_raw_", "first_t5_",
        ))
    }
    cand = causal_candidates_df.drop(columns=list(out_only_cols)).copy()
    cand["date"] = pd.to_datetime(cand["date"])
    cand = cand[cand[score_col].notna()].copy()
    if cand.empty:
        return {"intended_df": pd.DataFrame(), "try_next_df": pd.DataFrame(), "queue_df": pd.DataFrame(), "summary_row": {}}

    sort_cols: List[str] = ["date", score_col]
    asc: List[bool] = [True, False]
    for tc in tie_cols:
        if tc in cand.columns and tc not in sort_cols:
            sort_cols.append(tc)
            asc.append(False)
    sort_cols.append("symbol")
    asc.append(True)

    cand = cand.sort_values(sort_cols, ascending=asc, kind="mergesort").reset_index(drop=True)
    cand["intended_rank"] = cand.groupby("date").cumcount() + 1
    cand["selector"] = str(selector_name)
    cand["budget_k"] = int(budget_k)

    # Attach outcomes AFTER ranking & intended queue freeze
    out_clean = outcomes_df.copy()
    out_clean["date"] = pd.to_datetime(out_clean["date"])
    out_clean["in_outcomes"] = True
    drop_dup_cols = [c for c in cand.columns if c in out_clean.columns and c not in ("symbol", "date")]
    merged_q = cand.merge(out_clean.drop(columns=drop_dup_cols), on=["symbol", "date"], how="left")
    merged_q["in_outcomes"] = merged_q["in_outcomes"].fillna(False)
    if "exec_ok" not in merged_q.columns:
        merged_q["exec_ok"] = False
    else:
        merged_q["exec_ok"] = merged_q["exec_ok"].fillna(False).astype(bool)

    intended_df = merged_q[merged_q["intended_rank"] <= int(budget_k)].copy().reset_index(drop=True)

    try_next_df = pd.DataFrame()
    if eval_try_next:
        tn_parts: List[pd.DataFrame] = []
        for _, grp in merged_q.groupby("date", sort=False):
            filled_g = grp[grp["in_outcomes"] & (grp["exec_ok"] == True)].head(int(budget_k)).copy()
            if not filled_g.empty:
                filled_g["exec_slot"] = np.arange(1, len(filled_g) + 1)
                tn_parts.append(filled_g)
        try_next_df = pd.concat(tn_parts, ignore_index=True) if tn_parts else pd.DataFrame()

    summary_row = _aggregate_pick_slice(
        intended_df,
        selector_name=selector_name,
        sample_label="ALL",
        tier_label=tier_label,
        try_next_df=try_next_df if eval_try_next else None,
    )
    return {
        "intended_df": intended_df,
        "try_next_df": try_next_df,
        "queue_df": merged_q,
        "summary_row": summary_row,
    }


def evaluate_weekly_capped_suite_v2(
    selector_candidates: Sequence[Tuple[str, pd.DataFrame, str, Sequence[str]]],
    outcomes_df: pd.DataFrame,
    common_required_selectors: Sequence[str],
    tier_label: str,
    budget_k: int = 10,
    min_common_picks: int = 3,
    all_sample_label: str = "ALL_EVENT_FRIDAYS",
    common_sample_label: str = "COMMON_MIN3_FRIDAYS",
    eval_try_next: bool = True,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Run causal weekly capped-budget comparison across all selectors cleanly.

    Returns `(summary_df, intended_picks_df)`. Preserves failed executions in `intended_picks_df`
    and reports `intended_picks_n`, `filled_picks_n`, `failed_exec_n`, `idle_cash_pct`,
    and optional `TRY_NEXT` execution metrics cleanly.
    """
    intended_parts: List[pd.DataFrame] = []
    tn_map: Dict[str, pd.DataFrame] = {}
    date_sets: Dict[str, set[pd.Timestamp]] = {}

    for sel_name, cand_df, score_col, tie_cols in selector_candidates:
        if cand_df.empty:
            continue
        res = select_equal_budget_weekly_candidates(
            cand_df,
            outcomes_df=outcomes_df,
            score_col=score_col,
            selector_name=sel_name,
            budget_k=budget_k,
            tie_cols=tie_cols,
            eval_try_next=eval_try_next,
            tier_label=tier_label,
        )
        idf = res["intended_df"]
        if idf.empty:
            continue
        intended_parts.append(idf)
        if eval_try_next:
            tn_map[sel_name] = res["try_next_df"]
        dt_cnts = idf.groupby("date").size()
        date_sets[sel_name] = set(dt_cnts[dt_cnts >= int(min_common_picks)].index)

    if not intended_parts:
        return pd.DataFrame(), pd.DataFrame()

    all_df = pd.concat(intended_parts, ignore_index=True)
    if common_required_selectors and all(s in date_sets for s in common_required_selectors):
        common_dts = set.intersection(*(date_sets[s] for s in common_required_selectors))
    else:
        common_dts = set()
    com_df = all_df[all_df["date"].isin(common_dts)].copy() if common_dts else pd.DataFrame()

    rows: List[Dict[str, Any]] = []
    for sample_lbl, df_in in ((all_sample_label, all_df), (common_sample_label, com_df)):
        if df_in.empty:
            continue
        for sel, g in df_in.groupby("selector"):
            row = _aggregate_pick_slice(
                g,
                selector_name=str(sel),
                sample_label=sample_lbl,
                tier_label=tier_label,
                try_next_df=tn_map.get(str(sel)) if eval_try_next else None,
            )
            if row:
                rows.append(row)

    all_df["tier"] = tier_label
    all_df["in_common_sample"] = all_df["date"].isin(common_dts)
    return pd.DataFrame(rows), all_df
