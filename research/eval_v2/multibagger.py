"""Isolated episode-keyed multibagger outcome extraction and symmetric pre-target capture evaluation (v2)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np
import pandas as pd


def extract_multibagger_episodes_v2(
    panel_elig_outcomes: pd.DataFrame,
    target_mult: float = 2.0,
    horizon: int = 504,
    min_spacing_sessions: int = 252,
    use_centered_smoothing: bool = False,
    sess_to_date: Optional[Dict[int, pd.Timestamp]] = None,
) -> pd.DataFrame:
    """Construct isolated ground-truth multibagger episodes uniquely keyed by `(symbol, base_sess)`.

    Records explicit `episode_start` (`base_sess`), `first_raw_target_sess`, `first_smooth_target_sess`,
    and `horizon_end_sess` separately so capture logic never conflates post-doubling overlaps with
    pre-target capture. Never pass outputs back into historical signal selection.
    """
    t_int = int(target_mult) if float(target_mult).is_integer() else None
    touch_col = f"touch_{t_int}x_{horizon}d" if t_int in (2, 3, 5) else None
    ret_col = f"ret_mature_{horizon}d"
    if panel_elig_outcomes.empty:
        return pd.DataFrame()
    req = {"symbol", "date", "sess_idx", "entry_fill", ret_col}
    missing = req.difference(panel_elig_outcomes.columns)
    if missing:
        raise ValueError(f"Missing required outcome columns for episode extraction: {sorted(missing)}")

    sub = panel_elig_outcomes[panel_elig_outcomes[ret_col].notna()].copy()
    if touch_col and touch_col in sub.columns:
        hit_mask = sub[touch_col] == 1.0
    else:
        hit_mask = sub[f"max_mult_trail5_{horizon}d"] >= target_mult
    hits = sub[hit_mask].sort_values(["symbol", "sess_idx"]).copy()
    if hits.empty:
        return pd.DataFrame()

    first_raw_col = f"first_raw_{t_int}x_sess_{horizon}d" if t_int in (2, 3, 5) else None
    first_t5_col = f"first_t5_{t_int}x_sess_{horizon}d" if t_int in (2, 3, 5) else None
    max_raw_col = f"max_mult_raw_{horizon}d"

    rows: List[Dict[str, Any]] = []
    for sym, grp in hits.groupby("symbol", sort=False):
        last_base_sess = -10**9
        for rec in grp.itertuples(index=False):
            s_idx = int(rec.sess_idx)
            if s_idx - last_base_sess < min_spacing_sessions:
                continue
            f_raw = getattr(rec, first_raw_col, np.nan) if first_raw_col and hasattr(rec, first_raw_col) else np.nan
            f_t5 = getattr(rec, first_t5_col, np.nan) if first_t5_col and hasattr(rec, first_t5_col) else np.nan
            f_raw_v = int(f_raw) if np.isfinite(f_raw) else np.nan
            f_t5_v = int(f_t5) if np.isfinite(f_t5) else np.nan
            cand_targets = [v for v in (f_raw_v, f_t5_v) if isinstance(v, int)]
            f_target = min(cand_targets) if cand_targets else np.nan
            end_s = s_idx + 1 + int(horizon)
            m_raw_ep = getattr(rec, max_raw_col, np.nan) if hasattr(rec, max_raw_col) else np.nan

            rows.append({
                "episode_id": f"{sym}|{s_idx}",
                "symbol": str(sym),
                "base_sess": s_idx,
                "base_date": pd.Timestamp(rec.date),
                "base_entry_fill": float(rec.entry_fill),
                "first_raw_target_sess": f_raw_v,
                "first_raw_target_date": pd.Timestamp(sess_to_date[f_raw_v]) if (sess_to_date and isinstance(f_raw_v, int) and f_raw_v in sess_to_date) else pd.NaT,
                "first_smooth_target_sess": f_t5_v,
                "first_smooth_target_date": pd.Timestamp(sess_to_date[f_t5_v]) if (sess_to_date and isinstance(f_t5_v, int) and f_t5_v in sess_to_date) else pd.NaT,
                "first_target_sess": f_target,
                "horizon_end_sess": end_s,
                "horizon_end_date": pd.Timestamp(sess_to_date[end_s]) if (sess_to_date and end_s in sess_to_date) else pd.NaT,
                "ep_max_mult_raw": float(m_raw_ep) if np.isfinite(m_raw_ep) else np.nan,
                "horizon_d": int(horizon),
                "target_mult": float(target_mult),
                "is_retrospective_centered": bool(use_centered_smoothing),
                "label_isolated_from_selection": True,
            })
            last_base_sess = s_idx
    return pd.DataFrame(rows)


def evaluate_episode_capture_v2(
    gt_episodes_df: pd.DataFrame,
    sig_out_df: pd.DataFrame,
    strategy_col: str = "strategy",
    horizon: int = 504,
    pre_base_grace_sessions: int = 21,
    early_ext_col: str = "ext_low252_pct",
    early_ext_threshold: float = 0.50,
    return_details: bool = False,
) -> pd.DataFrame | Tuple[pd.DataFrame, pd.DataFrame]:
    """Symmetric episode-capture evaluator separating broad overlap, actionable pre-target capture, and early capture.

    Definitions:
    - Broad overlap (legacy diagnostic): signal falls in `[base_sess - grace, horizon_end_sess)` regardless of
      whether the stock had already hit the target or whether its own doubling happened in a later cycle.
    - Actionable pre-target capture (strict per signal-episode row predicate):
      1) `base_sess - grace <= sig_sess < first_target_sess` (strictly requires finite `first_target_sess`;
         NO missing target-time fallback to `horizon_end_sess`. Because signals evaluate on `sig_sess` close and
         enter at `sig_sess + 1` open, `sig_sess == first_target_sess - 1` (entry at the open of the original
         target session) IS causally pre-target and allowed; `sig_sess >= first_target_sess` is forbidden.)
      2) Signal's own entry is executable & mature under identical horizon/maturity rules (`ret_mature_{H}d.notna()`)
      3) Signal's own entry achieves `target_mult` (`touch_{M}x_{H}d == 1.0`) AND has finite own first-passage
         target timestamp strictly `< horizon_end_sess` (`first_t5_*` / `first_raw_*` required; unresolved
         missing target-time rows are flagged `is_unresolved_target_time=True` and excluded from strict capture).
    """
    if gt_episodes_df.empty or sig_out_df.empty:
        return (pd.DataFrame(), pd.DataFrame()) if return_details else pd.DataFrame()

    t_mult = float(gt_episodes_df["target_mult"].iloc[0]) if "target_mult" in gt_episodes_df.columns else 2.0
    t_int = int(t_mult) if t_mult.is_integer() else 2
    ret_col = f"ret_mature_{horizon}d"
    touch_col = f"touch_{t_int}x_{horizon}d" if f"touch_{t_int}x_{horizon}d" in sig_out_df.columns else f"hit_{t_int}x_{horizon}d"
    sig_t5_sess_col = f"first_t5_{t_int}x_sess_{horizon}d"
    sig_raw_sess_col = f"first_raw_{t_int}x_sess_{horizon}d"

    if ret_col not in sig_out_df.columns:
        return (pd.DataFrame(), pd.DataFrame()) if return_details else pd.DataFrame()

    gt_ep_n = int(gt_episodes_df["episode_id"].nunique())
    gt_iss_n = int(gt_episodes_df["symbol"].nunique())

    rows: List[Dict[str, Any]] = []
    detail_parts: List[pd.DataFrame] = []

    for arm, sa in sig_out_df.groupby(strategy_col):
        s_mat = sa[sa[ret_col].notna()].copy()
        sig_prec_target = float((s_mat[touch_col] == 1.0).mean() * 100.0) if (len(s_mat) and touch_col in s_mat.columns) else np.nan

        if s_mat.empty:
            rows.append({
                "horizon_d": int(horizon), "target_mult": t_mult, "arm": str(arm), "mature_signals": 0,
                "gt_episodes": gt_ep_n, "gt_issuers": gt_iss_n,
                "broad_overlap_any_episodes": 0, "broad_overlap_episodes": 0, "broad_overlap_recall_pct": 0.0,
                "pre_target_captured_episodes": 0, "pre_target_episode_recall_pct": 0.0,
                "pre_target_captured_issuers": 0, "pre_target_issuer_recall_pct": 0.0,
                "captured_episodes": 0, "episode_recall_pct": 0.0,
                "captured_issuers": 0, "issuer_recall_pct": 0.0,
                "early_captured_episodes": 0, "early_episode_recall_pct": 0.0,
                "early_captured_issuers": 0, "early_issuer_recall_pct": 0.0,
                "unresolved_target_time_episodes": 0, "unresolved_target_time_rows": 0,
                "sig_prec_target_pct": np.nan, "sig_prec_2x_pct": np.nan,
                "med_pre_target_ext_from_base_pct": np.nan, "med_pre_target_rem_upside_pct": np.nan,
            })
            continue

        joined = gt_episodes_df.merge(s_mat, on="symbol", how="inner", suffixes=("_ep", "_sig"))
        in_broad_win = joined[
            (joined["sess_idx"] >= joined["base_sess"] - int(pre_base_grace_sessions))
            & (joined["sess_idx"] < joined["horizon_end_sess"])
        ].copy()

        broad_any_ep = set(in_broad_win["episode_id"].astype(str))
        own_hit_mask = (
            (in_broad_win[touch_col] == 1.0)
            if touch_col in in_broad_win.columns
            else pd.Series(True, index=in_broad_win.index, dtype=bool)
        )
        broad_ep_ids = set(in_broad_win.loc[own_hit_mask, "episode_id"].astype(str))

        # Strict per-row actionable predicate (NO permissive missing target-time fallbacks)
        ep_target_ts = (
            pd.to_numeric(in_broad_win["first_target_sess"], errors="coerce")
            if "first_target_sess" in in_broad_win.columns
            else pd.Series(np.nan, index=in_broad_win.index, dtype=float)
        )
        sig_t5 = (
            pd.to_numeric(in_broad_win[sig_t5_sess_col], errors="coerce")
            if sig_t5_sess_col in in_broad_win.columns
            else pd.Series(np.nan, index=in_broad_win.index, dtype=float)
        )
        sig_raw = (
            pd.to_numeric(in_broad_win[sig_raw_sess_col], errors="coerce")
            if sig_raw_sess_col in in_broad_win.columns
            else pd.Series(np.nan, index=in_broad_win.index, dtype=float)
        )
        sig_first_hit_sess = sig_t5.fillna(sig_raw)

        pre_ep_target_mask = ep_target_ts.notna() & (in_broad_win["sess_idx"] < ep_target_ts)
        within_ep_horizon_mask = sig_first_hit_sess.notna() & (sig_first_hit_sess < in_broad_win["horizon_end_sess"])
        row_actionable_mask = own_hit_mask & pre_ep_target_mask & within_ep_horizon_mask
        unresolved_mask = ep_target_ts.isna() | (own_hit_mask & sig_first_hit_sess.isna())

        pre_target = in_broad_win.loc[row_actionable_mask].copy()
        unresolved_ep_ids = set(in_broad_win.loc[unresolved_mask, "episode_id"].astype(str))
        unresolved_rows_n = int(unresolved_mask.sum())

        cap_ep_ids = set(pre_target["episode_id"].astype(str))
        cap_iss_ids = set(pre_target["symbol"].astype(str))

        if early_ext_col in pre_target.columns and not pre_target.empty:
            early_sub = pre_target[pre_target[early_ext_col] < early_ext_threshold]
            early_ep_ids = set(early_sub["episode_id"].astype(str))
            early_iss_ids = set(early_sub["symbol"].astype(str))
        else:
            early_ep_ids, early_iss_ids = set(), set()

        # Entry extension from episode base and remaining upside after selection date
        if not pre_target.empty and "base_entry_fill" in pre_target.columns and "entry_fill" in pre_target.columns:
            ext_base = (pre_target["entry_fill"] / pre_target["base_entry_fill"] - 1.0) * 100.0
            med_ext_base = round(float(ext_base.median()), 2) if ext_base.notna().any() else np.nan
            if "ep_max_mult_raw" in pre_target.columns and pre_target["ep_max_mult_raw"].notna().any():
                ep_peak_px = pre_target["base_entry_fill"] * pre_target["ep_max_mult_raw"]
                rem_up = (ep_peak_px / pre_target["entry_fill"] - 1.0) * 100.0
                med_rem_up = round(float(rem_up.median()), 2) if rem_up.notna().any() else np.nan
            else:
                med_rem_up = np.nan
        else:
            med_ext_base = np.nan
            med_rem_up = np.nan

        if return_details and not in_broad_win.empty:
            det = in_broad_win[["episode_id", "symbol", "base_sess", "horizon_end_sess", "sess_idx"]].copy()
            det["arm"] = str(arm)
            det["sig_date"] = in_broad_win["date"] if "date" in in_broad_win.columns else pd.NaT
            det["tm_rank"] = in_broad_win["tm_rank"] if "tm_rank" in in_broad_win.columns else np.nan
            det["entry_date"] = in_broad_win["entry_date"] if "entry_date" in in_broad_win.columns else pd.NaT
            det["first_target_sess"] = ep_target_ts
            det["own_first_t5_sess"] = sig_t5
            det["own_first_raw_sess"] = sig_raw
            det["own_first_target_sess"] = sig_first_hit_sess
            det["own_ret_mature"] = in_broad_win[ret_col]
            det["own_target_hit"] = own_hit_mask
            det["is_unresolved_target_time"] = unresolved_mask
            # Detail actionable flag MUST equal the exact per-row predicate (never episode-level membership)
            det["is_pre_target_actionable"] = row_actionable_mask
            if "base_entry_fill" in in_broad_win.columns and "entry_fill" in in_broad_win.columns:
                det["ext_from_base_pct"] = (in_broad_win["entry_fill"] / in_broad_win["base_entry_fill"] - 1.0) * 100.0
                if "ep_max_mult_raw" in in_broad_win.columns:
                    det["remaining_upside_pct"] = ((in_broad_win["base_entry_fill"] * in_broad_win["ep_max_mult_raw"]) / in_broad_win["entry_fill"] - 1.0) * 100.0
            detail_parts.append(det)

        rows.append({
            "horizon_d": int(horizon),
            "target_mult": t_mult,
            "arm": str(arm),
            "mature_signals": int(len(s_mat)),
            "gt_episodes": gt_ep_n,
            "gt_issuers": gt_iss_n,
            "broad_overlap_any_episodes": int(len(broad_any_ep)),
            "broad_overlap_episodes": int(len(broad_ep_ids)),
            "broad_overlap_recall_pct": round(100.0 * len(broad_ep_ids) / max(1, gt_ep_n), 2),
            "pre_target_captured_episodes": int(len(cap_ep_ids)),
            "pre_target_episode_recall_pct": round(100.0 * len(cap_ep_ids) / max(1, gt_ep_n), 2),
            "pre_target_captured_issuers": int(len(cap_iss_ids)),
            "pre_target_issuer_recall_pct": round(100.0 * len(cap_iss_ids) / max(1, gt_iss_n), 2),
            # Preserve standard columns pointing strictly to symmetric actionable pre-target capture
            "captured_episodes": int(len(cap_ep_ids)),
            "episode_recall_pct": round(100.0 * len(cap_ep_ids) / max(1, gt_ep_n), 2),
            "captured_issuers": int(len(cap_iss_ids)),
            "issuer_recall_pct": round(100.0 * len(cap_iss_ids) / max(1, gt_iss_n), 2),
            "early_captured_episodes": int(len(early_ep_ids)),
            "early_episode_recall_pct": round(100.0 * len(early_ep_ids) / max(1, gt_ep_n), 2),
            "early_captured_issuers": int(len(early_iss_ids)),
            "early_issuer_recall_pct": round(100.0 * len(early_iss_ids) / max(1, gt_iss_n), 2),
            "unresolved_target_time_episodes": int(len(unresolved_ep_ids)),
            "unresolved_target_time_rows": unresolved_rows_n,
            "sig_prec_target_pct": round(sig_prec_target, 2) if np.isfinite(sig_prec_target) else np.nan,
            "sig_prec_2x_pct": round(sig_prec_target, 2) if (t_int == 2 and np.isfinite(sig_prec_target)) else np.nan,
            "med_pre_target_ext_from_base_pct": med_ext_base,
            "med_pre_target_rem_upside_pct": med_rem_up,
        })

    sum_df = pd.DataFrame(rows)
    if return_details:
        det_df = pd.concat(detail_parts, ignore_index=True) if detail_parts else pd.DataFrame()
        return sum_df, det_df
    return sum_df


def evaluate_missed_tm_capture_v2(
    elig_out: pd.DataFrame,
    sig_out: pd.DataFrame,
    tm_nat: Any,
    tm_uni: Dict[str, pd.DataFrame],
    sched_tm: Sequence[pd.Timestamp],
    cfg: Any,
    btbl: pd.DataFrame,
    tier_label: str,
    horizons: Sequence[int] = (252, 504),
    target_mult: float = 2.0,
    early_ext_col: str = "ext_low252_pct",
    early_ext_threshold: float = 0.50,
    return_details: bool = False,
) -> pd.DataFrame | Dict[str, pd.DataFrame]:
    """Symmetric episode-capture comparison between research signal arms and production TrendMomentumPIT.

    Preserves the historical `legacy_broad_overlap_*` TM overlap metrics under explicit labels while
    evaluating BOTH TM (`TM_ELIG_POOL`, `TM_TOP15`) and candidate signals under identical executable entry,
    horizon maturity, and actionable pre-target (`sig_sess < first_target_sess`) rules.
    """
    pool_rows: List[Dict[str, Any]] = []
    top15_rows: List[Dict[str, Any]] = []
    tm_cand_dates: Dict[str, List[pd.Timestamp]] = {}
    tm_top15_dates: Dict[str, List[pd.Timestamp]] = {}

    for dec_dt in sched_tm:
        nc = tm_nat.select_entry_candidates(tm_uni, dec_dt, {}, cfg)
        if nc.empty:
            continue
        dt_ts = pd.Timestamp(dec_dt)
        for rank_i, sym in enumerate(nc.index):
            s_str = str(sym)
            tm_cand_dates.setdefault(s_str, []).append(dt_ts)
            pool_rows.append({"strategy": "TM_ELIG_POOL", "symbol": s_str, "date": dt_ts, "tm_rank": rank_i + 1})
            if rank_i < 15:
                tm_top15_dates.setdefault(s_str, []).append(dt_ts)
                top15_rows.append({"strategy": "TM_TOP15", "symbol": s_str, "date": dt_ts, "tm_rank": rank_i + 1})

    el_cols = [
        c for c in elig_out.columns
        if c in {"symbol", "date", "entry_date", "sess_idx", "entry_fill", early_ext_col}
        or c.startswith(("ret_mature_", "touch_", "first_t5_", "first_raw_"))
    ]
    el_lk = elig_out[el_cols].drop_duplicates(["symbol", "date"])
    tm_pool_df = pd.DataFrame(pool_rows).merge(el_lk, on=["symbol", "date"], how="inner") if pool_rows else pd.DataFrame()
    tm_top15_df = pd.DataFrame(top15_rows).merge(el_lk, on=["symbol", "date"], how="inner") if top15_rows else pd.DataFrame()

    sess_to_date = {int(s): pd.Timestamp(d) for s, d in zip(btbl["sess_idx"], btbl["date"])}
    max_date = pd.Timestamp(elig_out["date"].max())

    out_rows: List[Dict[str, Any]] = []
    ep_parts: List[pd.DataFrame] = []
    tm_cap_parts: List[pd.DataFrame] = []

    for cap_h in horizons:
        gt_ep = extract_multibagger_episodes_v2(
            elig_out, target_mult=target_mult, horizon=cap_h, min_spacing_sessions=252, sess_to_date=sess_to_date
        )
        if gt_ep.empty:
            continue
        gt_ep["tier"] = tier_label
        ep_parts.append(gt_ep)

        # Legacy broad-overlap counts preserved separately (NEVER relabeled as pre-target capture)
        legacy_missed_top15_ids, legacy_missed_pool_ids = set(), set()
        for ep in gt_ep.itertuples(index=False):
            b_dt = pd.Timestamp(sess_to_date.get(int(ep.base_sess) - 21, pd.Timestamp(ep.base_date) - pd.Timedelta(days=30)))
            e_dt = pd.Timestamp(sess_to_date.get(int(ep.horizon_end_sess), max_date))
            s_str = str(ep.symbol)
            if not any(b_dt <= d <= e_dt for d in tm_top15_dates.get(s_str, [])):
                legacy_missed_top15_ids.add(str(ep.episode_id))
            if not any(b_dt <= d <= e_dt for d in tm_cand_dates.get(s_str, [])):
                legacy_missed_pool_ids.add(str(ep.episode_id))

        # Actionable symmetric pre-target TM capture using identical maturity/horizon rules
        tm_comb = pd.concat([d for d in (tm_pool_df, tm_top15_df) if not d.empty], ignore_index=True) if (not tm_pool_df.empty or not tm_top15_df.empty) else pd.DataFrame()
        if not tm_comb.empty:
            tm_sum, tm_det = evaluate_episode_capture_v2(
                gt_ep, tm_comb, horizon=cap_h, early_ext_col=early_ext_col, early_ext_threshold=early_ext_threshold, return_details=True
            )
            if not tm_det.empty:
                tm_det["tier"] = tier_label
                tm_det["horizon_d"] = int(cap_h)
                tm_cap_parts.append(tm_det)
            tm_m15_cap_ids = set(tm_det.loc[(tm_det["arm"] == "TM_TOP15") & tm_det["is_pre_target_actionable"], "episode_id"].astype(str)) if not tm_det.empty else set()
            tm_mpool_cap_ids = set(tm_det.loc[(tm_det["arm"] == "TM_ELIG_POOL") & tm_det["is_pre_target_actionable"], "episode_id"].astype(str)) if not tm_det.empty else set()
        else:
            tm_sum = pd.DataFrame()
            tm_m15_cap_ids, tm_mpool_cap_ids = set(), set()

        all_ep_ids = set(gt_ep["episode_id"].astype(str))
        pre_missed_top15_ids = all_ep_ids - tm_m15_cap_ids
        pre_missed_pool_ids = all_ep_ids - tm_mpool_cap_ids

        # Evaluate research arms + TM arms together cleanly
        eval_df = sig_out if tm_comb.empty else pd.concat([sig_out, tm_comb], ignore_index=True)
        cap_all = evaluate_episode_capture_v2(gt_ep, eval_df, horizon=cap_h, early_ext_col=early_ext_col, early_ext_threshold=early_ext_threshold)

        gt_m15_leg = gt_ep[gt_ep["episode_id"].astype(str).isin(legacy_missed_top15_ids)]
        gt_mpool_leg = gt_ep[gt_ep["episode_id"].astype(str).isin(legacy_missed_pool_ids)]
        gt_m15_pre = gt_ep[gt_ep["episode_id"].astype(str).isin(pre_missed_top15_ids)]
        gt_mpool_pre = gt_ep[gt_ep["episode_id"].astype(str).isin(pre_missed_pool_ids)]

        c_m15_leg = evaluate_episode_capture_v2(gt_m15_leg, sig_out, horizon=cap_h, early_ext_col=early_ext_col, early_ext_threshold=early_ext_threshold) if not gt_m15_leg.empty else pd.DataFrame()
        c_mpool_leg = evaluate_episode_capture_v2(gt_mpool_leg, sig_out, horizon=cap_h, early_ext_col=early_ext_col, early_ext_threshold=early_ext_threshold) if not gt_mpool_leg.empty else pd.DataFrame()
        c_m15_pre = evaluate_episode_capture_v2(gt_m15_pre, sig_out, horizon=cap_h, early_ext_col=early_ext_col, early_ext_threshold=early_ext_threshold) if not gt_m15_pre.empty else pd.DataFrame()
        c_mpool_pre = evaluate_episode_capture_v2(gt_mpool_pre, sig_out, horizon=cap_h, early_ext_col=early_ext_col, early_ext_threshold=early_ext_threshold) if not gt_mpool_pre.empty else pd.DataFrame()

        lk_m15_leg = c_m15_leg.set_index("arm").to_dict("index") if not c_m15_leg.empty else {}
        lk_mpool_leg = c_mpool_leg.set_index("arm").to_dict("index") if not c_mpool_leg.empty else {}
        lk_m15_pre = c_m15_pre.set_index("arm").to_dict("index") if not c_m15_pre.empty else {}
        lk_mpool_pre = c_mpool_pre.set_index("arm").to_dict("index") if not c_mpool_pre.empty else {}

        for r in cap_all.to_dict("records"):
            arm = r["arm"]
            r["tier"] = tier_label
            r["inference_scope"] = "DESCRIPTIVE_ONLY_2022_2026" if cap_h >= 504 else "EXPLORATORY_COHORT"
            # Separately labeled legacy broad-overlap counts (never relabeled!)
            r["legacy_broad_tm_missed_top15_gt_episodes"] = int(len(gt_m15_leg))
            r["legacy_broad_tm_missed_top15_arm_pre_target_cap"] = int(lk_m15_leg.get(arm, {}).get("pre_target_captured_episodes", 0))
            r["legacy_broad_tm_missed_pool_gt_episodes"] = int(len(gt_mpool_leg))
            r["legacy_broad_tm_missed_pool_arm_pre_target_cap"] = int(lk_mpool_leg.get(arm, {}).get("pre_target_captured_episodes", 0))
            # Corrected symmetric actionable pre-target TM-missed counts
            r["pre_target_tm_missed_top15_gt_episodes"] = int(len(gt_m15_pre))
            r["pre_target_tm_missed_top15_captured"] = int(lk_m15_pre.get(arm, {}).get("pre_target_captured_episodes", 0))
            r["pre_target_tm_missed_top15_recall_pct"] = float(lk_m15_pre.get(arm, {}).get("pre_target_episode_recall_pct", np.nan))
            r["pre_target_tm_missed_pool_gt_episodes"] = int(len(gt_mpool_pre))
            r["pre_target_tm_missed_pool_captured"] = int(lk_mpool_pre.get(arm, {}).get("pre_target_captured_episodes", 0))
            r["pre_target_tm_missed_pool_recall_pct"] = float(lk_mpool_pre.get(arm, {}).get("pre_target_episode_recall_pct", np.nan))
            out_rows.append(r)

    summary_df = pd.DataFrame(out_rows)
    if return_details:
        return {
            "summary_df": summary_df,
            "episodes_df": pd.concat(ep_parts, ignore_index=True) if ep_parts else pd.DataFrame(),
            "tm_capture_df": pd.concat(tm_cap_parts, ignore_index=True) if tm_cap_parts else pd.DataFrame(),
        }
    return summary_df
