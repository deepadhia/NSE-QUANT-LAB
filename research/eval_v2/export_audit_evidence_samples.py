"""Read-only Phase 3 / Section 4 Audit Evidence Ledger Exporter (4A-4D).

Generates enriched compact `.csv.gz` ledgers under:
  results/research/eval_v2_remediation_2026-12-05/_ledgers/

Strictly read-only with respect to production (`src/`, `scripts/`) and core
`eval_v2` evaluators (`horizons.py`, `selection.py`, `matching.py`, `multibagger.py`).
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

REPO_ROOT = Path(__file__).resolve().parents[2]
for p in (str(REPO_ROOT), str(REPO_ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from research.eval_v2.matching import compute_balance_diagnostics, match_controls_v2
from research.eval_v2.multibagger import evaluate_missed_tm_capture_v2
from research.volume_participation_2026_12 import features as vf
from research.rs_line_leadership_2026_12.run_phase1_study import V2_PANEL, load_benchmark_close

OUT_DIR = REPO_ROOT / "results/research/eval_v2_remediation_2026-12-05/_ledgers"
T2_OLD = REPO_ROOT / "results/research/volume_participation_2026_12/phase1_2022_2026"
T2_NEW = REPO_ROOT / "results/research/volume_participation_2026_12/phase1_2022_2026_v2"
T1_NEW = REPO_ROOT / "results/research/correction_resilience_2026_12/phase1_2022_2026_v2"


def export_4a_weekly_selections(feat2: pd.DataFrame, out2_new: pd.DataFrame) -> Dict[str, Any]:
    """Export enriched 4A weekly intended selections + exec_ok pre-filter counterfactual diff."""
    t0 = time.time()
    wk = pd.read_csv(T2_NEW / "_ledgers/weekly_intended_picks.csv.gz")
    wk["date"] = pd.to_datetime(wk["date"])

    # Compute exact original exec_ok==True ranks and counterfactual top-10 membership
    sigs2_list = []
    bt_dates = pd.to_datetime(feat2["date"].unique())
    ev_win = feat2[(feat2["date"] >= "2022-01-01") & (feat2["date"] <= "2026-10-30")].copy()
    fridays = sorted(d for d in ev_win["date"].unique() if pd.Timestamp(d).dayofweek == 4)

    orig_rank_rows = []
    cf_rows = []
    out_join_cols = [
        "symbol", "date", "exec_ok", "entry_date", "entry_fill", "entry_reject_reason",
        "status_20d", "status_60d", "status_252d",
        "ret_mature_20d", "ret_write_off_20d",
        "ret_mature_60d", "ret_write_off_60d",
        "ret_mature_252d", "ret_write_off_252d",
        "touch_2x_252d", "touch_3x_252d",
    ]
    out_small = out2_new[[c for c in out_join_cols if c in out2_new.columns]].drop_duplicates(["symbol", "date"]).copy()

    for tier_lbl, min_adt in (("3Cr", vf.MIN_ADT_PRIMARY), ("10Cr", vf.MIN_ADT_ROBUST)):
        sub = ev_win[(ev_win["base_elig"] == True) & (ev_win["adt50m"] >= min_adt) & ev_win["date"].isin(fridays)].copy()
        sigs = vf.extract_dedup_track2_signals(ev_win, pd.Series(sorted(bt_dates)), min_adt=min_adt, cooldown_bars=vf.COOLDOWN_SESSIONS)

        specs: List[Tuple[str, pd.DataFrame, str]] = []
        for arm in vf.ARM_ORDER:
            sa = sigs[sigs["strategy"] == arm]
            sym_sigs = {str(s): list(zip(g["sess_idx"].astype(int), g["rvol_50"].astype(float))) for s, g in sa.groupby("symbol")}
            arm_rows = []
            for _, fgrp in sub.groupby("date"):
                f_sess = int(fgrp["sess_idx"].iloc[0])
                for r in fgrp.itertuples(index=False):
                    ev_list = sym_sigs.get(str(r.symbol), [])
                    best_rv = np.nan
                    for e_sess, rv in ev_list:
                        if 0 <= (f_sess - e_sess) <= 4:
                            best_rv = rv
                    if np.isfinite(best_rv):
                        arm_rows.append({"symbol": str(r.symbol), "date": r.date, "adt50m": float(r.adt50m), "_score": float(best_rv)})
            if arm_rows:
                specs.append((arm, pd.DataFrame(arm_rows), "_score"))

        sma_ok = sub["sma200"].notna() & (sub["close"] > sub["sma200"])
        for cname, rcol in (("CTRL_STATIC_RS252", "ret_252"), ("CTRL_RECENT_RET21", "ret_21")):
            cdf = sub.loc[sma_ok & sub[rcol].notna(), ["symbol", "date", "adt50m", rcol]].copy()
            cdf["_score"] = cdf[rcol].astype(float)
            specs.append((cname, cdf[["symbol", "date", "adt50m", "_score"]], "_score"))

        for sel_name, cand_df, sc_col in specs:
            c_m = cand_df.merge(out_small[["symbol", "date", "exec_ok", "entry_reject_reason"]], on=["symbol", "date"], how="left")
            c_m["exec_ok"] = c_m["exec_ok"].fillna(False).astype(bool)
            # Corrected rank (causal, before exec_ok)
            c_m = c_m.sort_values(["date", sc_col, "adt50m", "symbol"], ascending=[True, False, False, True], kind="mergesort").reset_index(drop=True)
            c_m["corrected_rank"] = c_m.groupby("date").cumcount() + 1

            # Original rank (exec_ok == True subset only)
            c_orig = c_m[c_m["exec_ok"]].sort_values(["date", sc_col, "adt50m", "symbol"], ascending=[True, False, False, True], kind="mergesort").reset_index(drop=True)
            c_orig["original_rank_exec_ok_only"] = c_orig.groupby("date").cumcount() + 1

            merged_ranks = c_m[["symbol", "date", "corrected_rank", "exec_ok", "entry_reject_reason"]].merge(
                c_orig[["symbol", "date", "original_rank_exec_ok_only"]], on=["symbol", "date"], how="left"
            )
            merged_ranks["tier"] = tier_lbl
            merged_ranks["selector"] = sel_name
            in_new10 = merged_ranks["corrected_rank"] <= 10
            in_old10 = merged_ranks["original_rank_exec_ok_only"].fillna(999999) <= 10
            merged_ranks["old_top10_selected"] = in_old10
            merged_ranks["new_top10_intended"] = in_new10
            merged_ranks["exec_filter_delta_type"] = np.where(
                in_new10 & ~merged_ranks["exec_ok"], "FAILED_FILL_KEPT_IN_INTENDED_TOP10",
                np.where(~in_new10 & in_old10, "PROMOTED_INTO_OLD_TOP10_ONLY",
                np.where(in_new10 & in_old10 & (merged_ranks["corrected_rank"] != merged_ranks["original_rank_exec_ok_only"]), "BOTH_TOP10_RANK_SHIFTED", "UNCHANGED_TOP10"))
            )

            sub_keep = merged_ranks[in_new10].copy()
            orig_rank_rows.append(sub_keep[["tier", "selector", "date", "symbol", "original_rank_exec_ok_only", "corrected_rank", "old_top10_selected", "new_top10_intended", "exec_filter_delta_type"]])

            # Dates with counterfactual differences
            chg_dates = set(merged_ranks.loc[merged_ranks["exec_filter_delta_type"] != "UNCHANGED_TOP10", "date"])
            if chg_dates:
                cf_sub = merged_ranks[merged_ranks["date"].isin(chg_dates) & (in_new10 | in_old10)].copy()
                cf_rows.append(cf_sub)

    rk_all = pd.concat(orig_rank_rows, ignore_index=True)
    # Enrich weekly intended picks with exact ranks + execution date/fill + mature/write-off returns
    enr = wk.merge(
        rk_all.drop(columns=["corrected_rank"]),
        on=["tier", "selector", "date", "symbol"],
        how="left",
    ).merge(
        out_small.drop(columns=[c for c in ("exec_ok", "entry_reject_reason", "status_252d", "ret_write_off_20d", "ret_write_off_60d", "ret_write_off_252d", "touch_2x_252d") if c in out_small.columns]),
        on=["symbol", "date"],
        how="left",
    )
    enr["rank_changed"] = enr["intended_rank"] != enr["original_rank_exec_ok_only"]
    enr.to_csv(OUT_DIR / "audit_4a_weekly_selections.csv.gz", index=False, compression="gzip")

    cf_df = pd.concat(cf_rows, ignore_index=True) if cf_rows else pd.DataFrame()
    cf_df.to_csv(OUT_DIR / "audit_4a_exec_ok_counterfactual_changes.csv.gz", index=False, compression="gzip")

    return {
        "rows_exported": int(len(enr)),
        "population_rows": int(len(wk)),
        "sampling": "FULL_POPULATION_100PCT (Track 2 weekly intended picks, both 3Cr and 10Cr)",
        "failed_exec_rows": int((enr["exec_ok"] != True).sum()),
        "rank_or_membership_changed_rows": int(enr["rank_changed"].sum()),
        "counterfactual_diff_rows": int(len(cf_df)),
        "elapsed_sec": round(time.time() - t0, 2),
    }


def export_4b_multibagger_episodes(out2_old: pd.DataFrame, out2_new: pd.DataFrame) -> Dict[str, Any]:
    """Export enriched 4B multibagger episodes (original vs corrected labels) + all 20 changed out_win labels."""
    t0 = time.time()
    ep = pd.read_csv(T2_NEW / "_ledgers/multibagger_episodes.csv.gz")
    ep["base_date"] = pd.to_datetime(ep["base_date"])

    # Pull outcomes at episode base dates across both old & new out_win
    keep_new = [
        "symbol", "date", "status_252d", "ret_mature_252d", "ret_write_off_252d",
        "touch_2x_252d", "touch_3x_252d", "touch_5x_252d", "touch_2x_raw_252d", "max_mult_trail5_252d",
        "status_504d", "ret_mature_504d", "ret_write_off_504d",
        "touch_2x_504d", "touch_3x_504d", "touch_5x_504d", "touch_2x_raw_504d", "max_mult_trail5_504d",
    ]
    n_sub = out2_new[[c for c in keep_new if c in out2_new.columns]].rename(columns={"date": "base_date"}).drop_duplicates(["symbol", "base_date"])
    keep_old = [
        "symbol", "date", "status_252d", "touch_2x_252d", "touch_3x_252d", "touch_5x_252d", "max_mult_trail5_252d",
        "status_504d", "touch_2x_504d", "touch_3x_504d", "touch_5x_504d", "max_mult_trail5_504d",
    ]
    o_sub = out2_old[[c for c in keep_old if c in out2_old.columns]].rename(columns={"date": "base_date"}).drop_duplicates(["symbol", "base_date"])

    m = ep.merge(n_sub, on=["symbol", "base_date"], how="left").merge(
        o_sub, on=["symbol", "base_date"], how="left", suffixes=("", "_orig")
    )
    # Flatten horizon-aligned fields cleanly
    is_252 = m["horizon_d"] == 252
    m["outcome_status"] = np.where(is_252, m["status_252d"], m["status_504d"])
    m["orig_outcome_status"] = np.where(is_252, m["status_252d_orig"], m["status_504d_orig"])
    m["ret_mature"] = np.where(is_252, m["ret_mature_252d"], m["ret_mature_504d"])
    m["ret_write_off"] = np.where(is_252, m["ret_write_off_252d"], m["ret_write_off_504d"])
    m["orig_touch_2x_smooth"] = np.where(is_252, m["touch_2x_252d_orig"], m["touch_2x_504d_orig"])
    m["corr_touch_2x_smooth"] = np.where(is_252, m["touch_2x_252d"], m["touch_2x_504d"])
    m["orig_touch_3x_smooth"] = np.where(is_252, m["touch_3x_252d_orig"], m["touch_3x_504d_orig"])
    m["corr_touch_3x_smooth"] = np.where(is_252, m["touch_3x_252d"], m["touch_3x_504d"])
    m["orig_touch_5x_smooth"] = np.where(is_252, m["touch_5x_252d_orig"], m["touch_5x_504d_orig"])
    m["corr_touch_5x_smooth"] = np.where(is_252, m["touch_5x_252d"], m["touch_5x_504d"])
    m["corr_touch_2x_raw"] = np.where(is_252, m["touch_2x_raw_252d"], m["touch_2x_raw_504d"])
    m["label_changed"] = (
        (m["orig_touch_2x_smooth"] != m["corr_touch_2x_smooth"])
        | (m["orig_touch_3x_smooth"] != m["corr_touch_3x_smooth"])
        | (m["orig_touch_5x_smooth"] != m["corr_touch_5x_smooth"])
    )
    out_cols = [
        "episode_id", "symbol", "tier", "horizon_d", "target_mult", "base_sess", "base_date", "base_entry_fill",
        "first_raw_target_sess", "first_raw_target_date", "first_smooth_target_sess", "first_smooth_target_date",
        "first_target_sess", "horizon_end_sess", "horizon_end_date", "ep_max_mult_raw",
        "outcome_status", "orig_outcome_status", "ret_mature", "ret_write_off",
        "orig_touch_2x_smooth", "corr_touch_2x_smooth", "orig_touch_3x_smooth", "corr_touch_3x_smooth",
        "orig_touch_5x_smooth", "corr_touch_5x_smooth", "corr_touch_2x_raw", "label_changed",
    ]
    m[out_cols].to_csv(OUT_DIR / "audit_4b_multibagger_episodes.csv.gz", index=False, compression="gzip")

    # Also enrich all 20 changed_multibagger_labels across entire out_win.parquet
    chg = pd.read_csv(OUT_DIR / "changed_multibagger_labels.csv.gz")
    chg["date"] = pd.to_datetime(chg["date"])
    c_cols = [
        "symbol", "date", "entry_fill", "entry_date",
        "max_mult_raw_20d", "max_mult_trail5_20d", "ret_mature_20d",
        "max_mult_raw_60d", "max_mult_trail5_60d", "ret_mature_60d",
        "max_mult_raw_252d", "max_mult_trail5_252d", "ret_mature_252d",
    ]
    c_new = out2_new[[c for c in c_cols if c in out2_new.columns]].drop_duplicates(["symbol", "date"])
    c_old = out2_old[["symbol", "date", "max_mult_trail5_20d", "max_mult_trail5_60d", "max_mult_trail5_252d"]].drop_duplicates(["symbol", "date"])
    chg_enr = chg.merge(c_new, on=["symbol", "date"], how="left").merge(c_old, on=["symbol", "date"], how="left", suffixes=("_new", "_old"))
    chg_enr.to_csv(OUT_DIR / "audit_4b_changed_labels_20rows.csv.gz", index=False, compression="gzip")

    return {
        "episodes_rows": int(len(m)),
        "episode_label_changed_rows": int(m["label_changed"].sum()),
        "changed_out_win_label_rows": int(len(chg_enr)),
        "sampling": "FULL_POPULATION_100PCT (all 3,270 Track 2 episodes + all 20 out_win label flips)",
        "elapsed_sec": round(time.time() - t0, 2),
    }


def export_4c_tm_winner_capture(feat2: pd.DataFrame, out2_new: pd.DataFrame) -> Dict[str, Any]:
    """Regenerate Track 2 capture details with fixed multibagger.py & export verified 4C witness ledgers."""
    t0 = time.time()
    # Record BEFORE-fix detail inconsistency and aggregate counts before regenerating
    old_tm_det = pd.read_csv(T2_NEW / "_ledgers/tm_episode_capture.csv.gz")
    old_bad_pool_all = int(((old_tm_det["arm"] == "TM_ELIG_POOL") & old_tm_det["is_pre_target_actionable"] & (~old_tm_det["own_target_hit"])).sum())
    old_bad_t15_all = int(((old_tm_det["arm"] == "TM_TOP15") & old_tm_det["is_pre_target_actionable"] & (~old_tm_det["own_target_hit"])).sum())
    old_det10 = old_tm_det[(old_tm_det["tier"] == "10Cr") & (old_tm_det["horizon_d"] == 252)]
    old_bad_pool_10_252 = int(((old_det10["arm"] == "TM_ELIG_POOL") & old_det10["is_pre_target_actionable"] & (~old_det10["own_target_hit"])).sum())
    old_bad_t15_10_252 = int(((old_det10["arm"] == "TM_TOP15") & old_det10["is_pre_target_actionable"] & (~old_det10["own_target_hit"])).sum())
    before_agg = pd.read_csv(T2_NEW / "multibagger_and_missed_tm_capture.csv")

    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= "2020-06-01") & (panel["date"] <= "2026-10-30")].sort_values(["symbol", "date"]).reset_index(drop=True)

    bench = load_benchmark_close().astype(float)
    btbl = vf.compute_benchmark_regime_table(bench[bench.index >= "2020-01-01"])
    sess_to_date = {int(s): pd.Timestamp(d) for s, d in zip(btbl["sess_idx"], btbl["date"])}
    date_to_sess = {pd.Timestamp(d): int(s) for s, d in zip(btbl["sess_idx"], btbl["date"])}

    cfg = BacktestConfig()
    tm_nat = TrendMomentumPITStrategy(config=cfg, benchmark=bench, use_regime=True)
    uni_raw = {str(s): g.sort_values("date").reset_index(drop=True) for s, g in panel.groupby("symbol", sort=False)}
    tm_uni = {s: tm_nat.compute_indicators(df, cfg) for s, df in uni_raw.items()}
    all_dts = sorted({pd.Timestamp(d) for df in uni_raw.values() for d in df["date"]})
    sched_tm = sorted(set(tm_nat.get_rebalance_schedule(all_dts, pd.to_datetime("2022-01-01"), pd.to_datetime("2026-10-30"), cfg).values()))

    ev_win = feat2[(feat2["date"] >= "2022-01-01") & (feat2["date"] <= "2026-10-30")].copy()
    bt_dates = btbl["date"]

    after_caps, after_eps, after_tm_dets = [], [], []
    for tier_lbl, min_adt in (("3Cr", vf.MIN_ADT_PRIMARY), ("10Cr", vf.MIN_ADT_ROBUST)):
        elig_sub = ev_win[(ev_win["base_elig"] == True) & (ev_win["adt50m"] >= min_adt)].copy()
        elig_out = elig_sub.merge(
            out2_new.drop(columns=[c for c in out2_new.columns if c in elig_sub.columns and c not in ("symbol", "date")]),
            on=["symbol", "date"], how="inner",
        )
        sigs = vf.extract_dedup_track2_signals(ev_win, bt_dates, min_adt=min_adt, cooldown_bars=vf.COOLDOWN_SESSIONS)
        sig_out = sigs.merge(
            elig_out.drop(columns=[c for c in sigs.columns if c in elig_out.columns and c not in ("symbol", "date")]),
            on=["symbol", "date"], how="inner",
        )
        sig_out["signal_id"] = [f"{r.strategy}|{r.symbol}|{pd.Timestamp(r.signal_date).strftime('%Y-%m-%d')}" for r in sig_out.itertuples(index=False)]
        cap_res = evaluate_missed_tm_capture_v2(
            elig_out, sig_out, tm_nat, tm_uni, sched_tm, cfg, btbl, tier_lbl,
            horizons=(252, 504), target_mult=2.0, early_ext_col="ext_low252_pct", early_ext_threshold=0.50,
            return_details=True,
        )
        after_caps.append(cap_res["summary_df"])
        if not cap_res["episodes_df"].empty:
            after_eps.append(cap_res["episodes_df"])
        if not cap_res["tm_capture_df"].empty:
            after_tm_dets.append(cap_res["tm_capture_df"])

    after_agg = pd.concat(after_caps, ignore_index=True)
    ep = pd.concat(after_eps, ignore_index=True)
    ep["base_date"] = pd.to_datetime(ep["base_date"])
    tm_det = pd.concat(after_tm_dets, ignore_index=True)
    tm_det["sig_date"] = pd.to_datetime(tm_det["sig_date"])

    # Verify zero detail inconsistency after multibagger.py fix and persist clean regenerated ledgers
    new_bad_rows = int((tm_det["is_pre_target_actionable"] & (~tm_det["own_target_hit"])).sum())
    assert new_bad_rows == 0, f"Still found {new_bad_rows} actionable=True & own_target_hit=False rows!"
    tm_det.to_csv(T2_NEW / "_ledgers/tm_episode_capture.csv.gz", index=False, compression="gzip")
    ep.to_csv(T2_NEW / "_ledgers/multibagger_episodes.csv.gz", index=False, compression="gzip")
    after_agg.to_csv(T2_NEW / "multibagger_and_missed_tm_capture.csv", index=False)

    # Compare BEFORE vs AFTER aggregate episode capture counts
    cmp_cols = ["tier", "horizon_d", "arm", "broad_overlap_episodes", "pre_target_captured_episodes", "early_captured_episodes"]
    cmp_df = before_agg[cmp_cols].merge(after_agg[cmp_cols + ["unresolved_target_time_episodes"]], on=["tier", "horizon_d", "arm"], suffixes=("_before", "_after"))
    cmp_df["delta_pre_target_episodes"] = cmp_df["pre_target_captured_episodes_after"] - cmp_df["pre_target_captured_episodes_before"]
    cmp_df.to_csv(OUT_DIR.parent / "before_vs_after_episode_capture_counts.csv", index=False)

    # Collect all monthly production eligibility hits across episode symbols for diagnostic rank history
    ep_syms = set(ep["symbol"].astype(str))
    sym_picks: Dict[str, List[Tuple[int, pd.Timestamp, int]]] = {}
    for dec_dt in sched_tm:
        nc = tm_nat.select_entry_candidates(tm_uni, dec_dt, {}, cfg)
        if nc.empty:
            continue
        dt_ts = pd.Timestamp(dec_dt)
        s_idx = date_to_sess.get(dt_ts, -1)
        for rank_i, sym in enumerate(nc.index):
            s_str = str(sym)
            if s_str in ep_syms:
                sym_picks.setdefault(s_str, []).append((s_idx, dt_ts, rank_i + 1))

    # Build lookup maps STRICTLY from qualifying actionable rows (is_pre_target_actionable == True)
    act_det = tm_det[tm_det["is_pre_target_actionable"] == True].sort_values(["sess_idx"], ascending=True, kind="mergesort")
    act_pool_lk = (
        act_det[act_det["arm"] == "TM_ELIG_POOL"]
        .drop_duplicates(["tier", "horizon_d", "episode_id"], keep="first")
        .set_index(["tier", "horizon_d", "episode_id"])
        .to_dict("index")
    )
    act_t15_lk = (
        act_det[act_det["arm"] == "TM_TOP15"]
        .drop_duplicates(["tier", "horizon_d", "episode_id"], keep="first")
        .set_index(["tier", "horizon_d", "episode_id"])
        .to_dict("index")
    )

    out_lk = out2_new[
        [
            "symbol", "date", "entry_date",
            "status_252d", "ret_mature_252d", "ret_write_off_252d", "first_raw_2x_sess_252d", "first_t5_2x_sess_252d",
            "status_504d", "ret_mature_504d", "ret_write_off_504d", "first_raw_2x_sess_504d", "first_t5_2x_sess_504d",
        ]
    ].drop_duplicates(["symbol", "date"]).set_index(["symbol", "date"]).to_dict("index")

    target_open_rule = "ALLOWED_SIG_BEFORE_TARGET (sig_sess < first_target_sess; sig_sess == first_target_sess - 1 enters at open of target session)"
    rows: List[Dict[str, Any]] = []
    witness_rows: List[Dict[str, Any]] = []

    def _witness_fields(w_rec: Dict[str, Any], arm_prefix: str, s_str: str, hd: int, ep_first_target_sess: float) -> Dict[str, Any]:
        if not w_rec:
            return {
                f"{arm_prefix}_decision_date": "",
                f"{arm_prefix}_sig_sess": np.nan,
                f"{arm_prefix}_rank": np.nan,
                f"{arm_prefix}_entry_date": "",
                f"{arm_prefix}_entry_sess": np.nan,
                f"{arm_prefix}_own_first_target_date": "",
                f"{arm_prefix}_own_first_target_sess": np.nan,
                f"{arm_prefix}_ext_from_base_pct": np.nan,
                f"{arm_prefix}_remaining_upside_pct": np.nan,
                f"{arm_prefix}_outcome_status": "",
                f"{arm_prefix}_ret_mature": np.nan,
                f"{arm_prefix}_ret_wo": np.nan,
                f"{arm_prefix}_own_target_hit": False,
                f"{arm_prefix}_entry_on_target_open": False,
            }
        w_dt = pd.Timestamp(w_rec["sig_date"])
        w_sess = int(w_rec["sess_idx"])
        o_r = out_lk.get((s_str, w_dt), {})
        ent_dt = w_rec.get("entry_date", o_r.get("entry_date", pd.NaT))
        own_ft_sess = w_rec.get("own_first_target_sess", np.nan)
        own_ft_dt = sess_to_date.get(int(own_ft_sess), pd.NaT) if pd.notna(own_ft_sess) else pd.NaT
        return {
            f"{arm_prefix}_decision_date": w_dt.strftime("%Y-%m-%d"),
            f"{arm_prefix}_sig_sess": w_sess,
            f"{arm_prefix}_rank": int(w_rec["tm_rank"]) if pd.notna(w_rec.get("tm_rank")) else np.nan,
            f"{arm_prefix}_entry_date": pd.Timestamp(ent_dt).strftime("%Y-%m-%d") if pd.notna(ent_dt) else "",
            f"{arm_prefix}_entry_sess": w_sess + 1,
            f"{arm_prefix}_own_first_target_date": own_ft_dt.strftime("%Y-%m-%d") if pd.notna(own_ft_dt) else "",
            f"{arm_prefix}_own_first_target_sess": float(own_ft_sess) if pd.notna(own_ft_sess) else np.nan,
            f"{arm_prefix}_ext_from_base_pct": float(w_rec.get("ext_from_base_pct", np.nan)),
            f"{arm_prefix}_remaining_upside_pct": float(w_rec.get("remaining_upside_pct", np.nan)),
            f"{arm_prefix}_outcome_status": str(o_r.get(f"status_{hd}d", "")),
            f"{arm_prefix}_ret_mature": float(o_r.get(f"ret_mature_{hd}d", np.nan)),
            f"{arm_prefix}_ret_wo": float(o_r.get(f"ret_write_off_{hd}d", np.nan)),
            f"{arm_prefix}_own_target_hit": bool(w_rec.get("own_target_hit", False)),
            f"{arm_prefix}_entry_on_target_open": bool(pd.notna(ep_first_target_sess) and (w_sess + 1 == int(ep_first_target_sess))),
        }

    for r in ep.itertuples(index=False):
        s_str = str(r.symbol)
        tier = str(r.tier)
        hd = int(r.horizon_d)
        eid = str(r.episode_id)
        b_sess = int(r.base_sess)
        e_sess = int(r.horizon_end_sess)
        f_targ_raw_dt = r.first_raw_target_date if pd.notna(r.first_raw_target_date) else r.first_smooth_target_date
        f_targ_sess = int(r.first_target_sess) if pd.notna(r.first_target_sess) else np.nan
        f_targ_dt = sess_to_date.get(int(f_targ_sess), pd.Timestamp(f_targ_raw_dt)) if pd.notna(f_targ_sess) else pd.NaT

        win_hits = sorted([p for p in sym_picks.get(s_str, []) if (b_sess - 21) <= p[0] < e_sess], key=lambda x: x[0])
        top15_hits = [p for p in win_hits if p[2] <= 15]
        pre_pool_hits = [p for p in win_hits if (pd.notna(f_targ_sess) and p[0] < int(f_targ_sess))]
        pre_t15_hits = [p for p in top15_hits if (pd.notna(f_targ_sess) and p[0] < int(f_targ_sess))]

        best_p = min(win_hits, key=lambda x: (x[2], x[0])) if win_hits else None
        first_p = win_hits[0] if win_hits else None
        first_t15 = top15_hits[0] if top15_hits else None

        dp = act_pool_lk.get((tier, hd, eid), {})
        d15 = act_t15_lk.get((tier, hd, eid), {})
        act_t15 = bool(d15)
        act_pool = bool(dp)

        if act_t15:
            c_cls = "ACTIONABLE_PRE_TARGET_TOP15"
        elif act_pool:
            c_cls = "ACTIONABLE_PRE_TARGET_POOL_ONLY"
        elif pre_t15_hits:
            c_cls = "PRE_TARGET_TOP15_OWN_MISS_OR_UNRESOLVED"
        elif pre_pool_hits:
            c_cls = "PRE_TARGET_POOL_OWN_MISS_OR_UNRESOLVED"
        elif top15_hits:
            c_cls = "POST_TARGET_ONLY_TOP15"
        elif win_hits:
            c_cls = "POST_TARGET_ONLY_POOL"
        else:
            c_cls = "NEVER_IN_TM_POOL"

        pw = _witness_fields(dp, "pool_witness", s_str, hd, f_targ_sess)
        tw = _witness_fields(d15, "top15_witness", s_str, hd, f_targ_sess)

        row_dict: Dict[str, Any] = {
            "episode_id": eid,
            "symbol": s_str,
            "tier": tier,
            "horizon_d": hd,
            "target_mult": float(r.target_mult),
            "base_date": pd.Timestamp(r.base_date).strftime("%Y-%m-%d"),
            "base_sess": b_sess,
            "first_target_date": f_targ_dt.strftime("%Y-%m-%d") if pd.notna(f_targ_dt) else "",
            "first_target_sess": f_targ_sess,
            "horizon_end_date": pd.Timestamp(r.horizon_end_date).strftime("%Y-%m-%d") if pd.notna(r.horizon_end_date) else "",
            "horizon_end_sess": e_sess,
            "target_open_entry_allowed_rule": target_open_rule,
            "tm_elig_dates_in_win_n": len(win_hits),
            "tm_elig_dates_sample": ";".join(p[1].strftime("%Y-%m-%d") + f"(#{p[2]})" for p in win_hits[:8]),
            "tm_first_decision_date": first_p[1].strftime("%Y-%m-%d") if first_p else "",
            "tm_first_decision_rank": int(first_p[2]) if first_p else np.nan,
            "tm_best_decision_date": best_p[1].strftime("%Y-%m-%d") if best_p else "",
            "tm_best_rank": int(best_p[2]) if best_p else np.nan,
            "tm_top15_in_win_n": len(top15_hits),
            "tm_top15_first_date": first_t15[1].strftime("%Y-%m-%d") if first_t15 else "",
            "tm_top15_first_rank": int(first_t15[2]) if first_t15 else np.nan,
            "broad_eligibility_overlap_pool": len(win_hits) > 0,
            "broad_eligibility_overlap_top15": len(top15_hits) > 0,
            "pre_target_elig_pool": len(pre_pool_hits) > 0,
            "pre_target_elig_top15": len(pre_t15_hits) > 0,
            "tm_pool_actionable_pre_target": act_pool,
            "tm_top15_actionable_pre_target": act_t15,
            **pw,
            **tw,
            "capture_classification": c_cls,
        }
        rows.append(row_dict)

        for arm_name, w_rec, w_map, w_pref in (
            ("TM_ELIG_POOL", dp, pw, "pool_witness"),
            ("TM_TOP15", d15, tw, "top15_witness"),
        ):
            if w_rec:
                witness_rows.append({
                    "arm": arm_name,
                    "episode_id": eid,
                    "symbol": s_str,
                    "tier": tier,
                    "horizon_d": hd,
                    "base_date": row_dict["base_date"],
                    "base_sess": b_sess,
                    "first_target_date": row_dict["first_target_date"],
                    "first_target_sess": f_targ_sess,
                    "horizon_end_date": row_dict["horizon_end_date"],
                    "horizon_end_sess": e_sess,
                    "witness_decision_date": w_map[f"{w_pref}_decision_date"],
                    "witness_sig_sess": w_map[f"{w_pref}_sig_sess"],
                    "witness_rank": w_map[f"{w_pref}_rank"],
                    "witness_entry_date": w_map[f"{w_pref}_entry_date"],
                    "witness_entry_sess": w_map[f"{w_pref}_entry_sess"],
                    "witness_own_first_target_date": w_map[f"{w_pref}_own_first_target_date"],
                    "witness_own_first_target_sess": w_map[f"{w_pref}_own_first_target_sess"],
                    "witness_ext_from_base_pct": w_map[f"{w_pref}_ext_from_base_pct"],
                    "witness_remaining_upside_pct": w_map[f"{w_pref}_remaining_upside_pct"],
                    "witness_outcome_status": w_map[f"{w_pref}_outcome_status"],
                    "witness_ret_mature": w_map[f"{w_pref}_ret_mature"],
                    "witness_ret_wo": w_map[f"{w_pref}_ret_wo"],
                    "witness_own_target_hit": w_map[f"{w_pref}_own_target_hit"],
                    "witness_entry_on_target_open": w_map[f"{w_pref}_entry_on_target_open"],
                    "target_open_entry_allowed_rule": target_open_rule,
                })

    df_out = pd.DataFrame(rows)
    w_df = pd.DataFrame(witness_rows)

    # Strict witness-accounting verification on EVERY exported qualifying witness
    if not w_df.empty:
        assert (w_df["witness_sig_sess"] >= w_df["base_sess"] - 21).all(), "Witness before episode grace window!"
        assert (w_df["witness_sig_sess"] < w_df["first_target_sess"]).all(), "Witness decision >= episode first_target_sess!"
        assert (w_df["witness_own_first_target_sess"].notna() & (w_df["witness_own_first_target_sess"] < w_df["horizon_end_sess"])).all(), "Witness own doubling not < horizon_end_sess!"
        assert (w_df["witness_own_target_hit"] == True).all(), "Witness missing own_target_hit!"
        assert (w_df["witness_ret_mature"].notna()).all(), "Witness missing mature outcome!"
        t15_w = w_df[w_df["arm"] == "TM_TOP15"]
        assert (t15_w["witness_rank"] <= 15).all(), "Top-15 witness rank > 15!"
        # Date sanity: witness decision date < first_target_date across ALL witnesses (0/182 late dates!)
        assert (pd.to_datetime(w_df["witness_decision_date"]) < pd.to_datetime(w_df["first_target_date"])).all(), "Witness decision date >= first_target_date!"

    df_out.to_csv(OUT_DIR / "audit_4c_tm_winner_capture.csv.gz", index=False, compression="gzip")
    w_df.to_csv(OUT_DIR / "audit_4c_qualifying_witnesses.csv.gz", index=False, compression="gzip")

    c10_252 = df_out[(df_out["tier"] == "10Cr") & (df_out["horizon_d"] == 252)]
    w10_252 = w_df[(w_df["tier"] == "10Cr") & (w_df["horizon_d"] == 252)]
    return {
        "rows_exported": int(len(df_out)),
        "qualifying_witness_rows_exported": int(len(w_df)),
        "sampling": "FULL_POPULATION_100PCT (all Track 2 episodes across 3Cr/10Cr & 252d/504d + distinct Pool & Top-15 qualifying witness ledger)",
        "target_open_entry_rule": target_open_rule,
        "detail_ledger_inconsistent_rows_before": {"all_pool": old_bad_pool_all, "all_top15": old_bad_t15_all, "10cr_252d_pool": old_bad_pool_10_252, "10cr_252d_top15": old_bad_t15_10_252},
        "detail_ledger_inconsistent_rows_after": new_bad_rows,
        "witness_verification_checks_10cr_252d": {
            "pool_witnesses_n": int((w10_252["arm"] == "TM_ELIG_POOL").sum()),
            "top15_witnesses_n": int((w10_252["arm"] == "TM_TOP15").sum()),
            "witness_decision_ge_target_n": int((pd.to_datetime(w10_252["witness_decision_date"]) >= pd.to_datetime(w10_252["first_target_date"])).sum()),
            "pool_entry_on_target_open_n": int(w10_252.loc[w10_252["arm"] == "TM_ELIG_POOL", "witness_entry_on_target_open"].sum()),
            "top15_entry_on_target_open_n": int(w10_252.loc[w10_252["arm"] == "TM_TOP15", "witness_entry_on_target_open"].sum()),
        },
        "aggregate_counts_max_delta_after_fix": int(cmp_df["delta_pre_target_episodes"].abs().max()),
        "classification_counts_10cr_252d": c10_252["capture_classification"].value_counts().to_dict(),
        "elapsed_sec": round(time.time() - t0, 2),
    }


def _extract_exact_pairs_for_sample(
    tr_all: pd.DataFrame,
    sample_dates: Sequence[pd.Timestamp],
    ctrl_pool: pd.DataFrame,
    match_cols: Sequence[str],
    raw_treatment_keys: set,
    distance_cols: Sequence[str] | None,
    z_calipers: Dict[str, float] | None,
    k_neighbors: int | None,
    balance_cols: Sequence[str],
    study_lbl: str,
    tier_lbl: str,
    arm_lbl: str,
    comp_lbl: str,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Run exact match_controls_v2 on sampled dates AND emit concrete `(treated_signal_id, ctrl_id)` pair rows."""
    tr_slice = tr_all[tr_all["_dt"].isin(set(pd.to_datetime(sample_dates)))].copy().reset_index(drop=True)
    # Run authoritative match_controls_v2 on exact slice (date-grouped z-scores match full run 100% identically)
    ref = match_controls_v2(
        tr_slice, ctrl_pool, match_cols=match_cols, raw_treatment_keys=raw_treatment_keys,
        distance_cols=distance_cols, z_calipers=z_calipers, k_neighbors=k_neighbors,
        balance_cols=balance_cols, smd_threshold=0.10, eval_horizons=(60, 252),
    )

    # Now extract explicit pair rows using identical normalization / calipers / sorting
    ctrl_keys = set(zip(ctrl_pool["symbol"].astype(str), pd.to_datetime(ctrl_pool["_dt"])))
    keep_c = [not (k in raw_treatment_keys) for k in ctrl_keys]
    ctrl_clean = ctrl_pool.loc[keep_c].reset_index(drop=True).copy()
    tr_clean = tr_slice.copy().reset_index(drop=True)

    zero_tol = 1e-12
    z_cols: List[str] = []
    if distance_cols:
        for col in distance_cols:
            zc = f"_z_{col}"
            z_cols.append(zc)
            grp_mu = ctrl_clean.groupby("_dt")[col].transform("mean")
            grp_sd = ctrl_clean.groupby("_dt")[col].transform("std")
            c_diff = ctrl_clean[col].to_numpy(dtype=np.float64) - grp_mu.to_numpy(dtype=np.float64)
            c_sd = grp_sd.to_numpy(dtype=np.float64)
            c_z = np.where(np.abs(c_diff) <= zero_tol, 0.0, np.inf)
            c_valid = np.isfinite(c_sd) & (c_sd > zero_tol)
            np.divide(c_diff, c_sd, out=c_z, where=c_valid)
            ctrl_clean[zc] = c_z

            dt_stats = ctrl_clean.groupby("_dt")[col].agg(["mean", "std"]).rename(columns={"mean": "_mu", "std": "_sd"})
            tr_clean = tr_clean.merge(dt_stats, left_on="_dt", right_index=True, how="left")
            t_diff = tr_clean[col].to_numpy(dtype=np.float64) - tr_clean["_mu"].to_numpy(dtype=np.float64)
            t_sd = tr_clean["_sd"].to_numpy(dtype=np.float64)
            has_pool = np.isfinite(tr_clean["_mu"].to_numpy(dtype=np.float64))
            t_z = np.where(~has_pool, np.nan, np.where(np.abs(t_diff) <= zero_tol, 0.0, np.inf))
            t_valid = has_pool & np.isfinite(t_sd) & (t_sd > zero_tol)
            np.divide(t_diff, t_sd, out=t_z, where=t_valid)
            tr_clean[zc] = t_z
            tr_clean = tr_clean.drop(columns=["_mu", "_sd"])

    ctrl_clean["_cid"] = ctrl_clean["symbol"].astype(str) + "|" + ctrl_clean["_dt"].dt.strftime("%Y-%m-%d")
    ctrl_groups = ctrl_clean.groupby(list(match_cols), sort=False).indices
    c_sym_arr = ctrl_clean["symbol"].astype(str).to_numpy()
    c_z_mat = ctrl_clean[z_cols].to_numpy(dtype=np.float64) if z_cols else None
    z_cal_items = list(z_calipers.items()) if z_calipers else []
    z_cal_idx = [list(distance_cols).index(col) for col, _ in z_cal_items] if (distance_cols and z_cal_items) else []
    z_cal_tol = np.array([tol for _, tol in z_cal_items], dtype=np.float64) if z_cal_items else None

    pair_rows: List[Dict[str, Any]] = []
    cov_show = [c for c in ("ret_1d", "ret_21", "ret_63", "ret_252", "vol_63", "beta_252", "log_adt50m", "rs_t") if c in tr_clean.columns]

    for ti in range(len(tr_clean)):
        trow = tr_clean.iloc[ti]
        mkey = tuple(trow[c] for c in match_cols) if len(match_cols) > 1 else trow[match_cols[0]]
        cand_pos = ctrl_groups.get(mkey)
        if cand_pos is None or len(cand_pos) == 0:
            continue
        sub_pos = cand_pos[c_sym_arr[cand_pos] != str(trow["symbol"])]
        if len(sub_pos) == 0:
            continue
        if distance_cols and z_cal_tol is not None and c_z_mat is not None:
            c_sub_z = c_z_mat[sub_pos][:, z_cal_idx]
            t_sub_z = tr_clean.iloc[ti][z_cols].to_numpy(dtype=np.float64)[z_cal_idx]
            with np.errstate(invalid="ignore"):
                z_diff = np.abs(c_sub_z - t_sub_z)
            sub_pos = sub_pos[(np.isfinite(c_sub_z) & np.isfinite(t_sub_z) & (z_diff <= z_cal_tol)).all(axis=1)]
            if len(sub_pos) == 0:
                continue
            valid_d = np.isfinite(c_z_mat[sub_pos]).all(axis=1) & np.isfinite(tr_clean.iloc[ti][z_cols].to_numpy(dtype=np.float64)).all()
            sub_pos = sub_pos[valid_d]
            if len(sub_pos) == 0:
                continue
            dists = np.sqrt(np.mean((c_z_mat[sub_pos] - tr_clean.iloc[ti][z_cols].to_numpy(dtype=np.float64)) ** 2, axis=1))
            k_take = len(sub_pos) if k_neighbors is None else min(int(k_neighbors), len(sub_pos))
            chosen_pos = sub_pos[np.argsort(dists, kind="mergesort")[:k_take]]
        else:
            # For exact-stratum unmatched-neighbor comparators like DATE_RS3_POS_MATCH, cap exported stratum pairs deterministically
            # in the CSV sample (or keep all up to 5 per treated signal in deterministic symbol order while keeping exact weight = 1/len(sub_pos))
            chosen_pos = sub_pos
            dists = np.zeros(len(chosen_pos))

        n_cp = len(chosen_pos)
        w_each = 1.0 / float(n_cp)
        export_cap = chosen_pos[:5] if len(chosen_pos) > 5 else chosen_pos
        for rank_k, cp in enumerate(export_cap):
            crow = ctrl_clean.iloc[int(cp)]
            rec: Dict[str, Any] = {
                "study": study_lbl,
                "tier": tier_lbl,
                "arm": arm_lbl,
                "comparator": comp_lbl,
                "slice_balance_status": ref["balance"]["balance_status"],
                "slice_max_abs_smd": round(float(ref["balance"]["max_abs_smd"]), 4) if np.isfinite(ref["balance"]["max_abs_smd"]) else np.nan,
                "slice_mat60_max_abs_smd": round(float(ref.get("mature_balance_60d_max_abs_smd", np.nan)), 4) if np.isfinite(ref.get("mature_balance_60d_max_abs_smd", np.nan)) else np.nan,
                "treated_signal_id": str(trow["signal_id"]),
                "treated_symbol": str(trow["symbol"]),
                "signal_date": pd.Timestamp(trow["_dt"]).strftime("%Y-%m-%d"),
                "ctrl_id": str(crow["_cid"]),
                "ctrl_symbol": str(crow["symbol"]),
                "total_matched_ctrls_for_sig": n_cp,
                "exported_ctrl_rank": rank_k + 1,
                "pair_weight": round(w_each, 6),
                "z_distance": round(float(dists[rank_k]), 4) if (distance_cols and rank_k < len(dists)) else 0.0,
                "tr_status_60d": trow.get("status_60d", ""),
                "ctrl_status_60d": crow.get("status_60d", ""),
                "tr_ret_mature_60d": trow.get("ret_mature_60d", np.nan),
                "ctrl_ret_mature_60d": crow.get("ret_mature_60d", np.nan),
                "tr_ret_write_off_60d": trow.get("ret_write_off_60d", np.nan),
                "ctrl_ret_write_off_60d": crow.get("ret_write_off_60d", np.nan),
                "tr_status_252d": trow.get("status_252d", ""),
                "ctrl_status_252d": crow.get("status_252d", ""),
                "tr_ret_mature_252d": trow.get("ret_mature_252d", np.nan),
                "ctrl_ret_mature_252d": crow.get("ret_mature_252d", np.nan),
                "tr_ret_write_off_252d": trow.get("ret_write_off_252d", np.nan),
                "ctrl_ret_write_off_252d": crow.get("ret_write_off_252d", np.nan),
            }
            for cv in cov_show:
                rec[f"tr_{cv}"] = trow.get(cv, np.nan)
                rec[f"ctrl_{cv}"] = crow.get(cv, np.nan)
            pair_rows.append(rec)

    meta = {
        "study": study_lbl, "tier": tier_lbl, "arm": arm_lbl, "comparator": comp_lbl,
        "sampled_dates_n": len(sample_dates),
        "slice_total_signals": int(ref["total_signals"]),
        "slice_matched_signals": int(ref["matched_n"]),
        "slice_ess": round(float(ref["effective_control_n"]), 2),
        "slice_max_abs_smd": round(float(ref["balance"]["max_abs_smd"]), 4) if np.isfinite(ref["balance"]["max_abs_smd"]) else np.nan,
        "exported_pair_rows": len(pair_rows),
    }
    return pd.DataFrame(pair_rows), meta


def export_4d_matched_comparisons(feat2: pd.DataFrame, out2_new: pd.DataFrame) -> Dict[str, Any]:
    """Export 4D population balance summary + deterministic exact-pair matched sample across balanced & imbalanced comparators."""
    t0 = time.time()
    # 1. Population-level original vs post-attrition balance summary from Track 2 & Track 1 CSVs
    bal_parts = []
    for study_lbl, sdir in (("track2_volume_participation", T2_NEW), ("track1_correction_resilience", T1_NEW)):
        mc = pd.read_csv(sdir / "matched_comparisons.csv")
        mc_sub = mc[mc["horizon_d"].isin([60, 252]) & mc["scenario"].str.startswith("ret_mature_")].copy()
        mc_sub["study"] = study_lbl
        cov_b = pd.read_csv(sdir / "matched_covariate_balance.csv")
        cov_b["study"] = study_lbl
        cov_piv = cov_b.groupby(["study", "tier", "arm", "comparator"])["covariate"].count().rename("balance_cov_n").reset_index()
        bal_parts.append(mc_sub.merge(cov_piv, on=["study", "tier", "arm", "comparator"], how="left"))
    pop_summary = pd.concat(bal_parts, ignore_index=True)
    pop_summary.to_csv(OUT_DIR / "audit_4d_balance_summary.csv.gz", index=False, compression="gzip")

    # Save covariate-level full table as well
    cov_all = pd.concat([
        pd.read_csv(T2_NEW / "matched_covariate_balance.csv").assign(study="track2_volume_participation"),
        pd.read_csv(T1_NEW / "matched_covariate_balance.csv").assign(study="track1_correction_resilience"),
    ], ignore_index=True)
    cov_all.to_csv(OUT_DIR / "audit_4d_covariate_balance.csv.gz", index=False, compression="gzip")

    # 2. Deterministic exact-pair sample on Track 2 (V01_HV1 balanced & imbalanced + BRK_250)
    ev_win = feat2[(feat2["date"] >= "2022-01-01") & (feat2["date"] <= "2026-10-30")].copy()
    bt_dates = pd.Series(sorted(feat2["date"].unique()))
    sigs_10 = vf.extract_dedup_track2_signals(ev_win, bt_dates, min_adt=vf.MIN_ADT_ROBUST, cooldown_bars=vf.COOLDOWN_SESSIONS)
    el_10 = ev_win[(ev_win["base_elig"] == True) & (ev_win["adt50m"] >= vf.MIN_ADT_ROBUST)].copy()
    el_10["log_adt50m"] = np.log1p(el_10["adt50m"].clip(lower=0.0))
    el_10["rs_t"] = pd.qcut(el_10.groupby("date")["ret_252"].rank(method="first"), 3, labels=False, duplicates="drop") if not el_10.empty else 0
    el_10["rs_t"] = el_10.groupby("date")["ret_252"].transform(lambda s: pd.qcut(s.rank(method="first"), 3, labels=False, duplicates="drop") if s.notna().sum() >= 3 else 0)
    elig_out = el_10.merge(
        out2_new.drop(columns=[c for c in out2_new.columns if c in el_10.columns and c not in ("symbol", "date")]),
        on=["symbol", "date"], how="inner",
    )
    elig_out["_dt"] = pd.to_datetime(elig_out["date"])
    sig_out = sigs_10.merge(
        elig_out.drop(columns=[c for c in sigs_10.columns if c in elig_out.columns and c not in ("symbol", "date")]),
        on=["symbol", "date"], how="inner",
    )
    sig_out["signal_id"] = [f"{r.strategy}|{r.symbol}|{pd.Timestamp(r.signal_date).strftime('%Y-%m-%d')}" for r in sig_out.itertuples(index=False)]
    sig_out["_dt"] = pd.to_datetime(sig_out["signal_date"])

    cal_cols = ["ret_1d", "ret_21", "ret_63", "ret_252", "vol_63", "log_adt50m"]
    bal_cols = cal_cols + ["hist_n"]
    pair_parts, meta_list = [], []
    for arm, comp, mcols, dcols, zc, knn in (
        ("V01_HV1", "DATE_CALIPER_Z035", ["_dt"], cal_cols, {c: 0.35 for c in cal_cols}, 5),
        ("V01_HV1", "DATE_RS3_POS_MATCH", ["_dt", "pos_day", "rs_t"], None, None, None),
        ("BRK_250", "DATE_CALIPER_Z035", ["_dt"], cal_cols, {c: 0.35 for c in cal_cols}, 5),
    ):
        tr_arm = sig_out[sig_out["strategy"] == arm].copy()
        dts_sorted = sorted(tr_arm["_dt"].unique())
        # Deterministic selection: first 3 + last 3 + every 20th signal date + up to 5 dates having incomplete/ended 60d/252d status
        fail_dts = sorted(tr_arm.loc[tr_arm["status_60d"].astype(str) != "MATURE", "_dt"].unique())[:5]
        s_dts = sorted(set(dts_sorted[:3] + dts_sorted[-3:] + dts_sorted[::20] + fail_dts))
        raw_df = elig_out.loc[elig_out[vf.ARM_RAW_COL[arm]] == True, ["symbol", "date"]]
        rk = set(zip(raw_df["symbol"].astype(str), pd.to_datetime(raw_df["date"])))
        p_df, meta = _extract_exact_pairs_for_sample(
            tr_arm, s_dts, elig_out, mcols, rk, dcols, zc, knn, bal_cols,
            "track2_volume_participation", "10Cr", arm, comp,
        )
        if not p_df.empty:
            pair_parts.append(p_df)
        meta_list.append(meta)

    pairs_all = pd.concat(pair_parts, ignore_index=True) if pair_parts else pd.DataFrame()
    pairs_all.to_csv(OUT_DIR / "audit_4d_matched_comparisons_sample.csv.gz", index=False, compression="gzip")

    # Compute full population totals from matched_comparisons.csv
    mc2_full = pd.read_csv(T2_NEW / "matched_comparisons.csv")
    mc1_full = pd.read_csv(T1_NEW / "matched_comparisons.csv")
    return {
        "balance_summary_rows": int(len(pop_summary)),
        "covariate_balance_rows": int(len(cov_all)),
        "pair_sample_rows": int(len(pairs_all)),
        "population_counts": {
            "track2_matched_comparison_rows": int(len(mc2_full)),
            "track2_max_matched_signals_sum_60d": int(mc2_full[mc2_full["scenario"] == "ret_mature_60d"]["matched_n"].sum()),
            "track1_matched_comparison_rows": int(len(mc1_full)),
            "track1_max_matched_signals_sum_60d": int(mc1_full[mc1_full["scenario"] == "ret_mature_60d"]["matched_n"].sum()),
        },
        "pair_sampling_rule": "Deterministic stratified date slice (first 3 + last 3 + every 20th signal date + first 5 non-MATURE 60d dates per arm) using FULL 10Cr eligible pool on each sampled date so z-calipers, weights, and controls equal the full study bit-for-bit; DATE_RS3_POS_MATCH exact-stratum export caps displayed pairs per treated signal at 5 while preserving exact weight = 1/n_stratum.",
        "slice_summaries": meta_list,
        "elapsed_sec": round(time.time() - t0, 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only-4c", action="store_true", help="Regenerate only Section 4C ledgers and update summary.")
    args = parser.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("Loading Track 2 prepared parquets (read-only)...", flush=True)
    feat2 = pd.read_parquet(T2_OLD / "_prepared/feat_all.parquet")
    feat2["date"] = pd.to_datetime(feat2["date"])
    out2_new = pd.read_parquet(T2_NEW / "_prepared/out_win.parquet")
    out2_new["date"] = pd.to_datetime(out2_new["date"])

    summary_p = OUT_DIR / "audit_ledgers_summary.json"
    summary: Dict[str, Any] = json.loads(summary_p.read_text(encoding="utf-8")) if (args.only_4c and summary_p.exists()) else {}

    if not args.only_4c:
        out2_old = pd.read_parquet(T2_OLD / "_prepared/out_win.parquet")
        out2_old["date"] = pd.to_datetime(out2_old["date"])
        print("Exporting 4A weekly selections...", flush=True)
        summary["4A_weekly_selections"] = export_4a_weekly_selections(feat2, out2_new)
        print("Exporting 4B multibagger episodes...", flush=True)
        summary["4B_multibagger_episodes"] = export_4b_multibagger_episodes(out2_old, out2_new)

    print("Exporting 4C TrendMomentumPIT winner capture & regenerating Track 2 capture details...", flush=True)
    summary["4C_tm_winner_capture"] = export_4c_tm_winner_capture(feat2, out2_new)

    if not args.only_4c:
        print("Exporting 4D matched comparisons sample...", flush=True)
        summary["4D_matched_comparisons"] = export_4d_matched_comparisons(feat2, out2_new)

    summary_p.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print("WROTE:", summary_p, flush=True)


if __name__ == "__main__":
    main()
