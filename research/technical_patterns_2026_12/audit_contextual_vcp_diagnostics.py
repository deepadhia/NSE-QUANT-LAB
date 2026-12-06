"""Targeted audit diagnostics on saved 2022-2026 contextual VCP study outputs.

Strictly preserves existing historical results (summary.csv, matched_b_vs_a.csv,
trade_ledger.parquet, manifest.json) and writes additive audit CSVs only.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(HERE)]

from contextual_vcp_ab import (
    END,
    PANEL,
    START,
    WARMUP_START,
    analyse_vcp_window,
    cluster_bootstrap_mean,
    load_regime_map,
    matched_b_vs_a,
    prepare_panel_features,
)

HIST = ROOT / "results/research/technical_patterns_2026_12/contextual_vcp_2022_26/historical"


def detect_un_deduped_vcp_and_arm_history(d: pd.DataFrame) -> tuple[set[int], set[int], dict]:
    """Trace every un-deduped VCP trigger index and armed->trigger low-breach metadata for one symbol."""
    dates = d["date"].to_numpy()
    series = d["series"].to_numpy()
    hi = d["high"].to_numpy(float)
    lo = d["low"].to_numpy(float)
    cl = d["close"].to_numpy(float)
    adt = d["adt50"].to_numpy(float)
    rawc = d["raw_close"].to_numpy(float)
    tt8 = d["tt8"].to_numpy(bool)
    rs252 = d["rs252"].to_numpy(float)
    bovol15 = d["bo_vol15"].to_numpy(bool)
    reg = d["regime_ok"].to_numpy(bool)
    vdry = d["vol_dry"].fillna(False).to_numpy(bool)
    acc_ok = (d["acc_cnt_120"].fillna(0.0) >= 1.0).to_numpy(bool)
    r10 = d["range10_ok"].to_numpy(bool)

    undedup_b1: set[int] = set()
    undedup_b2: set[int] = set()
    # Map (arm, trigger_i) -> arm_meta when emitted under exact contextual_vcp_ab rules
    emit_meta_b1: dict[int, dict] = {}
    emit_meta_b2: dict[int, dict] = {}
    # Also track un-deduped trigger history with invalidation-on-low-breach counter
    pend_b1 = None
    pend_b2 = None
    pend_b1_inv = None
    pend_b2_inv = None
    inv_triggers_b1: set[int] = set()
    inv_triggers_b2: set[int] = set()

    for i in range(252, len(d)):
        dt = pd.Timestamp(dates[i])
        in_win = START <= dt <= END
        elig_common = (
            in_win
            and str(series[i]) == "EQ"
            and np.isfinite(adt[i])
            and adt[i] >= 3e7
            and np.isfinite(rawc[i])
            and rawc[i] >= 20.0
            and np.isfinite(rs252[i])
        )
        gate_now = elig_common and bool(tt8[i]) and (rs252[i] >= 70.0) and bool(reg[i])

        # Exact runner state machine (recording arm_i and pre-breakout breach)
        for pend_name in ("b1", "b2"):
            pend = pend_b1 if pend_name == "b1" else pend_b2
            if pend is not None:
                pend["bars_left"] -= 1
                if cl[i] >= pend["pivot"]:
                    if gate_now and bool(bovol15[i]) and str(series[i]) == "EQ":
                        if pend_name == "b1":
                            undedup_b1.add(i)
                        else:
                            undedup_b2.add(i)
                        arm_i = pend["arm_i"]
                        stop_px = pend["stop"]
                        min_lo_pre = float(np.min(lo[arm_i + 1:i])) if i > arm_i + 1 else np.inf
                        min_cl_pre = float(np.min(cl[arm_i + 1:i])) if i > arm_i + 1 else np.inf
                        min_lo_inc = float(np.min(lo[arm_i + 1:i + 1]))
                        meta = {
                            "arm_i": arm_i,
                            "arm_date": pd.Timestamp(dates[arm_i]),
                            "wait_bars": i - arm_i,
                            "stop_px": stop_px,
                            "min_lo_pre": min_lo_pre,
                            "min_cl_pre": min_cl_pre,
                            "breached_stop_low_pre": bool(min_lo_pre < stop_px),
                            "breached_stop_close_pre": bool(min_cl_pre < stop_px),
                            "breached_stop_low_incl_sig": bool(min_lo_inc < stop_px),
                        }
                        if pend_name == "b1":
                            emit_meta_b1[i] = meta
                        else:
                            emit_meta_b2[i] = meta
                    pend = None
                elif pend["bars_left"] <= 0:
                    pend = None
            if pend_name == "b1":
                pend_b1 = pend
            else:
                pend_b2 = pend

        # Alternative counterfactual state machine: invalidate pending if low[i] < stop before breakout
        for pend_name in ("b1", "b2"):
            pend_i = pend_b1_inv if pend_name == "b1" else pend_b2_inv
            if pend_i is not None:
                pend_i["bars_left"] -= 1
                if lo[i] < pend_i["stop"]:
                    pend_i = None
                elif cl[i] >= pend_i["pivot"]:
                    if gate_now and bool(bovol15[i]) and str(series[i]) == "EQ":
                        if pend_name == "b1":
                            inv_triggers_b1.add(i)
                        else:
                            inv_triggers_b2.add(i)
                    pend_i = None
                elif pend_i["bars_left"] <= 0:
                    pend_i = None
            if pend_name == "b1":
                pend_b1_inv = pend_i
            else:
                pend_b2_inv = pend_i

        arm_ctx = (
            dt <= end_dt
            and str(series[i]) == "EQ"
            and np.isfinite(adt[i])
            and adt[i] >= 3e7
            and np.isfinite(rawc[i])
            and rawc[i] >= 20.0
            and bool(tt8[i])
            and np.isfinite(rs252[i])
            and rs252[i] >= 70.0
            and bool(vdry[i])
            and bool(acc_ok[i])
            and bool(r10[i])
            and i >= 130
        ) if False else (
            dt <= END
            and str(series[i]) == "EQ"
            and np.isfinite(adt[i])
            and adt[i] >= 3e7
            and np.isfinite(rawc[i])
            and rawc[i] >= 20.0
            and bool(tt8[i])
            and np.isfinite(rs252[i])
            and rs252[i] >= 70.0
            and bool(vdry[i])
            and bool(acc_ok[i])
            and bool(r10[i])
            and i >= 130
        )
        if arm_ctx and (pend_b1 is None or pend_b2 is None or pend_b1_inv is None or pend_b2_inv is None):
            res = analyse_vcp_window(hi[i - 129:i + 1], lo[i - 129:i + 1], rev_pct=0.05)
            if res is not None:
                piv = res["pivot"]
                if piv > cl[i] and piv <= cl[i] * 1.15 and res["stop"] < piv:
                    payload = {"pivot": piv, "stop": res["stop"], "bars_left": 10, "arm_i": i}
                    if pend_b2 is None:
                        pend_b2 = dict(payload)
                    if pend_b1 is None and res["tol_100"]:
                        pend_b1 = dict(payload)
                    if pend_b2_inv is None:
                        pend_b2_inv = dict(payload)
                    if pend_b1_inv is None and res["tol_100"]:
                        pend_b1_inv = dict(payload)

    return undedup_b1, undedup_b2, {
        "b1_meta": emit_meta_b1,
        "b2_meta": emit_meta_b2,
        "inv_b1": inv_triggers_b1,
        "inv_b2": inv_triggers_b2,
    }


def main():
    raw_sigs = pd.read_parquet(HIST / "raw_signals.parquet")
    ledger = pd.read_parquet(HIST / "trade_ledger.parquet")
    mature = ledger[(ledger["entry_status"] == "FILLED") & (ledger["status"] == "FILLED")].copy()

    # =========================================================================
    # 1. STRICT MATCHING RECALCULATION FROM SAVED LEDGER
    # =========================================================================
    strict_pairs, strict_sum = matched_b_vs_a(mature)
    strict_sum["control_pool"] = "A_ALL_ORD60"
    strict_pairs.to_parquet(HIST / "matched_b_vs_a_strict_pairs.parquet", index=False)

    print("=== 1. STRICT MATCHED B vs A (EXACT month + rs_dec + stop_band, SAVED LEDGER) ===")
    print(strict_sum.to_string(index=False))

    # =========================================================================
    # 2 & 3. PANEL DIAGNOSTIC FOR CONTAMINATION AND STALE FORMATION STATE
    # =========================================================================
    regime_map = load_regime_map()
    cols = [
        "symbol", "date", "series", "open", "high", "low", "close", "volume", "turnover",
        "raw_open", "raw_high", "raw_low", "raw_close", "price_adjustment_factor",
        "split_ratio", "bonus_ratio", "share_action_verified",
    ]
    panel = pd.read_parquet(PANEL, columns=cols)
    panel = panel[(panel["date"] >= WARMUP_START) & (panel["date"] <= END)].copy()
    feat_df = prepare_panel_features(panel, regime_map)

    target_syms = set(raw_sigs["symbol"].unique())
    sym_histories = {}
    for sym, grp in feat_df[feat_df["symbol"].isin(target_syms)].groupby("symbol", sort=False):
        if len(grp) < 252:
            continue
        d = grp.reset_index(drop=True)
        sym_histories[sym] = detect_un_deduped_vcp_and_arm_history(d)

    # Exact raw_signals overlap vs un-deduped same-day trigger overlap for A_ORD60_STAGE2
    b1_keys = set(zip(raw_sigs.loc[raw_sigs["arm"] == "B1_VCP_ZZ5_STRICT", "symbol"], raw_sigs.loc[raw_sigs["arm"] == "B1_VCP_ZZ5_STRICT", "signal_date"]))
    b2_keys = set(zip(raw_sigs.loc[raw_sigs["arm"] == "B2_VCP_ZZ5_TOL110", "symbol"], raw_sigs.loc[raw_sigs["arm"] == "B2_VCP_ZZ5_TOL110", "signal_date"]))

    a_raw = raw_sigs[raw_sigs["arm"] == "A_ORD60_STAGE2"].copy()
    a_raw["exact_saved_b1"] = [((s, dt) in b1_keys) for s, dt in zip(a_raw["symbol"], a_raw["signal_date"])]
    a_raw["exact_saved_b2"] = [((s, dt) in b2_keys) for s, dt in zip(a_raw["symbol"], a_raw["signal_date"])]
    a_raw["undedup_same_day_b1"] = [
        (int(si) in sym_histories[s][0]) if s in sym_histories else False
        for s, si in zip(a_raw["symbol"], a_raw["signal_i"])
    ]
    a_raw["undedup_same_day_b2"] = [
        (int(si) in sym_histories[s][1]) if s in sym_histories else False
        for s, si in zip(a_raw["symbol"], a_raw["signal_i"])
    ]

    a_mat = mature[mature["arm"] == "A_ORD60_STAGE2"].merge(
        a_raw[["signal_id", "exact_saved_b1", "exact_saved_b2", "undedup_same_day_b1", "undedup_same_day_b2"]],
        on="signal_id",
        how="left",
    )
    contaminated_ids = set(a_mat.loc[a_mat["undedup_same_day_b2"], "signal_id"])

    # Also check how many strict matched pairs used a contaminated Arm A trade
    if not strict_pairs.empty:
        strict_pairs["ctrl_is_vcp_b2"] = strict_pairs["a_signal_id"].isin(contaminated_ids)

    _, clean_sum = matched_b_vs_a(mature, exclude_control_ids=contaminated_ids)
    clean_sum["control_pool"] = "A_NON_VCP_CLEAN"
    combined_match = pd.concat([strict_sum, clean_sum], ignore_index=True)
    combined_match.to_csv(HIST / "matched_b_vs_a_strict.csv", index=False)

    contam_report = pd.DataFrame([
        {
            "cohort": "A_RAW_2595",
            "total_n": len(a_raw),
            "exact_saved_b1_n": int(a_raw["exact_saved_b1"].sum()),
            "exact_saved_b2_n": int(a_raw["exact_saved_b2"].sum()),
            "undedup_b1_n": int(a_raw["undedup_same_day_b1"].sum()),
            "undedup_b2_n": int(a_raw["undedup_same_day_b2"].sum()),
            "undedup_b2_pct": 100.0 * float(a_raw["undedup_same_day_b2"].mean()),
        },
        {
            "cohort": "A_MATURE_268",
            "total_n": len(a_mat),
            "exact_saved_b1_n": int(a_mat["exact_saved_b1"].sum()),
            "exact_saved_b2_n": int(a_mat["exact_saved_b2"].sum()),
            "undedup_b1_n": int(a_mat["undedup_same_day_b1"].sum()),
            "undedup_b2_n": int(a_mat["undedup_same_day_b2"].sum()),
            "undedup_b2_pct": 100.0 * float(a_mat["undedup_same_day_b2"].mean()),
        },
    ])
    contam_report.to_csv(HIST / "control_contamination_audit.csv", index=False)

    print("\n=== 2. CONTROL CONTAMINATION AUDIT ===")
    print(contam_report.to_string(index=False))
    print(
        f"  Mature Arm A clean non-VCP (n={int((~a_mat['undedup_same_day_b2']).sum())}) mean_net_r = "
        f"{a_mat.loc[~a_mat['undedup_same_day_b2'], 'net_r'].mean():+.3f} vs contaminated "
        f"(n={int(a_mat['undedup_same_day_b2'].sum())}) mean_net_r = "
        f"{a_mat.loc[a_mat['undedup_same_day_b2'], 'net_r'].mean():+.3f}"
    )
    if not strict_pairs.empty:
        print("  Strict matched pairs using VCP-contaminated Arm A control:")
        print(strict_pairs.groupby("arm_b")["ctrl_is_vcp_b2"].agg(["sum", "count"]).to_string())
    print("\n=== STRICT MATCHED COMPARISON: POLICY A vs CLEAN NON-VCP A ===")
    print(combined_match.to_string(index=False))

    # =========================================================================
    # 3. STALE FORMATION STATE AUDIT (breach of stored stop before breakout)
    # =========================================================================
    stale_rows = []
    stale_summary = []
    for arm_name, key in (("B1_VCP_ZZ5_STRICT", "b1_meta"), ("B2_VCP_ZZ5_TOL110", "b2_meta")):
        inv_key = "inv_b1" if key == "b1_meta" else "inv_b2"
        arm_raw = ledger[ledger["arm"] == arm_name].copy()
        records = []
        for rec in arm_raw.to_dict("records"):
            sym = rec["symbol"]
            si = int(rec["signal_i"])
            m = sym_histories[sym][2][key].get(si, {})
            in_inv = si in sym_histories[sym][2][inv_key]
            records.append({
                "arm": arm_name,
                "signal_id": rec["signal_id"],
                "symbol": sym,
                "signal_date": rec["signal_date"],
                "arm_date": m.get("arm_date", pd.NaT),
                "wait_bars": m.get("wait_bars", np.nan),
                "entry_status": rec["entry_status"],
                "status": rec["status"],
                "net_r": rec["net_r"],
                "breached_stop_low_pre": bool(m.get("breached_stop_low_pre", False)),
                "breached_stop_close_pre": bool(m.get("breached_stop_close_pre", False)),
                "breached_stop_low_incl_sig": bool(m.get("breached_stop_low_incl_sig", False)),
                "survived_invalidation": bool(in_inv),
            })
        df_s = pd.DataFrame(records)
        stale_rows.append(df_s)
        mat_s = df_s[(df_s["entry_status"] == "FILLED") & (df_s["status"] == "FILLED")]
        clean_low = mat_s[~mat_s["breached_stop_low_pre"]]
        clean_24_26 = clean_low[pd.to_datetime(clean_low["signal_date"]) >= pd.Timestamp("2024-01-01")]
        stale_summary.append({
            "arm": arm_name,
            "raw_n": len(df_s),
            "raw_low_breach_pre_n": int(df_s["breached_stop_low_pre"].sum()),
            "raw_close_breach_pre_n": int(df_s["breached_stop_close_pre"].sum()),
            "raw_low_breach_incl_sig_n": int(df_s["breached_stop_low_incl_sig"].sum()),
            "mature_n": len(mat_s),
            "mature_low_breach_pre_n": int(mat_s["breached_stop_low_pre"].sum()),
            "mature_close_breach_pre_n": int(mat_s["breached_stop_close_pre"].sum()),
            "mature_orig_mean_r": float(mat_s["net_r"].mean()),
            "mature_clean_mean_r": float(clean_low["net_r"].mean()),
            "mature_clean_24_26_n": len(clean_24_26),
            "mature_clean_24_26_mean_r": float(clean_24_26["net_r"].mean()) if not clean_24_26.empty else np.nan,
        })

    stale_df = pd.DataFrame(stale_summary)
    stale_df.to_csv(HIST / "stale_formation_audit.csv", index=False)
    print("\n=== 3. STALE FORMATION STATE AUDIT (PRE-BREAKOUT CONTRACTION LOW BREACH) ===")
    print(stale_df.to_string(index=False))

    # Print any affected mature trades concisely
    all_stale_trades = pd.concat(stale_rows, ignore_index=True)
    breached_mat = all_stale_trades[
        (all_stale_trades["entry_status"] == "FILLED")
        & (all_stale_trades["status"] == "FILLED")
        & all_stale_trades["breached_stop_low_pre"]
    ]
    if not breached_mat.empty:
        print("\nBreached mature trades:")
        print(breached_mat[["arm", "symbol", "arm_date", "signal_date", "wait_bars", "breached_stop_low_pre", "breached_stop_close_pre", "net_r"]].to_string(index=False))


if __name__ == "__main__":
    main()
