"""Track 2 Non-Outcome Feasibility & Matching Balance Diagnostic (zero outcomes computed/inspected)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time
import numpy as np
import pandas as pd

STUDY_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDY_DIR.parents[1]
EL_DIR = REPO_ROOT / "research" / "emerging_leadership_2026_12"
for p in (str(REPO_ROOT), str(EL_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from evaluate_signals import V2_PANEL, load_benchmark_close, sha256_file
from research.eval_v2 import match_controls_v2
from research.volume_participation_2026_12 import features as vf

OUT_DIR = REPO_ROOT / "results" / "research" / "volume_participation_2026_12"


def _assign_stratum_cols(df: pd.DataFrame) -> pd.DataFrame:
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


def main() -> None:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    prep_dir = OUT_DIR / "phase1_2022_2026" / "_prepared"
    prep_dir.mkdir(parents=True, exist_ok=True)

    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= "2020-06-01") & (panel["date"] <= "2026-10-30")].sort_values(["symbol", "date"]).reset_index(drop=True)

    bench = load_benchmark_close()
    btbl = vf.compute_benchmark_regime_table(bench[bench.index >= "2020-01-01"])

    print(f"Computing Track 2 features across {panel['symbol'].nunique()} symbols (zero outcomes)...", flush=True)
    feat = pd.concat([vf.compute_symbol_volume_features(g, btbl) for _, g in panel.groupby("symbol", sort=False)], ignore_index=True)

    feat_p = prep_dir / "feat_all.parquet"
    feat_sig = {
        "panel_sha256": sha256_file(V2_PANEL),
        "features_sha256": sha256_file(STUDY_DIR / "features.py"),
        "eligibility_sha256": sha256_file(REPO_ROOT / "research/eval_v2/eligibility.py"),
        "protocol_sha256": sha256_file(STUDY_DIR / "PROTOCOL.md"),
    }
    feat.to_parquet(feat_p, index=False)
    (prep_dir / "feat_manifest.json").write_text(json.dumps(feat_sig, indent=2), encoding="utf-8")

    ev_win = feat[(feat["date"] >= "2022-01-01") & (feat["date"] <= "2026-10-30")].copy()
    cal_cols = ["ret_1d", "ret_21", "ret_63", "ret_252", "vol_63", "log_adt50m"]
    bal_cols = cal_cols + ["hist_n"]
    rvol_raw_cal = {"ret_1d": 0.015, "ret_21": 0.05, "ret_252": 0.15, "vol_63": 0.10, "log_adt50m": 0.35}

    report: dict = {
        "status": "NON_OUTCOME_FEASIBILITY_AND_BALANCE",
        "elapsed_sec": None,
        "hashes": feat_sig,
        "tiers": {},
    }

    for tier_lbl, min_adt in (("3Cr", vf.MIN_ADT_PRIMARY), ("10Cr", vf.MIN_ADT_ROBUST)):
        elig = _assign_stratum_cols(ev_win[(ev_win["base_elig"] == True) & (ev_win["adt50m"] >= min_adt)].copy())
        sigs = vf.extract_dedup_track2_signals(ev_win, btbl["date"], min_adt=min_adt, cooldown_bars=vf.COOLDOWN_SESSIONS)
        sigs = _assign_stratum_cols(sigs)

        arm_counts = {}
        for arm in vf.ARM_ORDER:
            sa = sigs[sigs["strategy"] == arm]
            raw_n = int((elig[vf.ARM_RAW_COL[arm]] == True).sum())
            by_yr = {str(int(k)): int(v) for k, v in sa["signal_date"].dt.year.value_counts().sort_index().items()}
            by_reg = {str(k): int(v) for k, v in sa["bench_regime"].value_counts().items()}
            arm_counts[arm] = {
                "raw_n": raw_n,
                "dedup40_n": int(len(sa)),
                "unique_syms": int(sa["symbol"].nunique()),
                "panel_max_vol_overlap_n": int((sa["is_panel_max_vol"] == True).sum()),
                "by_year": by_yr,
                "by_regime": by_reg,
            }

        # Non-outcome matching balance diagnostics for V01..V04
        elig_rvol = elig[elig["sig_v00_rvol2"] == True].copy()
        match_diag = {}
        for arm in ("V01_HV1", "V02_HT1", "V03_HV1_POS_DCR40", "V04_PERSIST_10D"):
            sa = sigs[sigs["strategy"] == arm].copy()
            raw_df = elig.loc[elig[vf.ARM_RAW_COL[arm]] == True, ["symbol", "date"]]
            raw_keys = set(zip(raw_df["symbol"].astype(str), pd.to_datetime(raw_df["date"])))
            # Exclude all HV1 raw triggers as well from DATE_RVOL2_MATCH
            hv1_df = elig.loc[elig["sig_v01_hv1"] == True, ["symbol", "date"]]
            hv1_keys = raw_keys | set(zip(hv1_df["symbol"].astype(str), pd.to_datetime(hv1_df["date"])))

            match_diag[arm] = {}
            for cname, ctrl_pool, rkeys, mcols, dcols, zc, rc, knn in (
                ("DATE_CALIPER_Z035", elig, raw_keys, ["_dt"], cal_cols, {c: 0.35 for c in cal_cols}, None, 5),
                ("DATE_CALIPER_Z050", elig, raw_keys, ["_dt"], cal_cols, {c: 0.50 for c in cal_cols}, None, 5),
                ("DATE_RVOL2_MATCH", elig_rvol, hv1_keys, ["_dt", "pos_day"], ["ret_1d", "ret_21", "ret_252", "vol_63", "log_adt50m"], None, rvol_raw_cal, 5),
                ("DATE_RS3_POS_MATCH", elig, raw_keys, ["_dt", "pos_day", "rs_t"], None, None, None, None),
            ):
                sa_m = sa.assign(_dt=pd.to_datetime(sa["signal_date"]))
                ctrl_m = ctrl_pool.assign(_dt=pd.to_datetime(ctrl_pool["date"]))
                res = match_controls_v2(
                    sa_m, ctrl_m, match_cols=mcols, raw_treatment_keys=rkeys,
                    distance_cols=dcols, z_calipers=zc, raw_calipers=rc, k_neighbors=knn,
                    balance_cols=bal_cols, smd_threshold=0.10, eval_horizons=(),
                )
                match_diag[arm][cname] = {
                    "total_signals": res["total_signals"],
                    "matched_n": res["matched_n"],
                    "coverage_pct": res["coverage_pct"],
                    "unique_controls": res["unique_controls"],
                    "ess": res["effective_control_n"],
                    "max_control_reuse": res["max_control_reuse"],
                    "max_abs_smd": round(float(res["balance"]["max_abs_smd"]), 3) if np.isfinite(res["balance"]["max_abs_smd"]) else None,
                    "balance_status": res["balance"]["balance_status"],
                }

        report["tiers"][tier_lbl] = {"arms": arm_counts, "matching_non_outcome": match_diag}

    report["elapsed_sec"] = round(time.time() - t0, 2)
    out_file = OUT_DIR / "non_outcome_feasibility.json"
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Completed Track 2 non-outcome feasibility in {report['elapsed_sec']}s -> {out_file}", flush=True)


if __name__ == "__main__":
    main()
