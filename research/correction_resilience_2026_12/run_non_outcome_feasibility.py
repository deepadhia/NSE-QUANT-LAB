"""Non-outcome feasibility & covariate diagnostic check for Track 1 Correction Resilience.

STRICT RULE: This script NEVER loads, computes, or joins forward returns or future outcomes.
It verifies causal sample sizes, active episodes, session-count thresholds, and non-outcome
correlations with beta_252, vol_63, ret_252, and ret_21 on clean_panel_execution_v2.parquet.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_DIR = Path(__file__).resolve().parent
EL_DIR = REPO_ROOT / "research" / "emerging_leadership_2026_12"
for p in (str(EL_DIR), str(STUDY_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from evaluate_signals import V2_PANEL, load_benchmark_close, sha256_file
sys.path.insert(0, str(STUDY_DIR))
import importlib.util as _ilu
_spec = _ilu.spec_from_file_location("cr_features", STUDY_DIR / "features.py")
_cr_feat = _ilu.module_from_spec(_spec)
assert _spec is not None and _spec.loader is not None
_spec.loader.exec_module(_cr_feat)
MIN_ADT_PRIMARY = _cr_feat.MIN_ADT_PRIMARY
MIN_ADT_ROBUST = _cr_feat.MIN_ADT_ROBUST
compute_causal_benchmark_correction_state = _cr_feat.compute_causal_benchmark_correction_state
compute_symbol_correction_features = _cr_feat.compute_symbol_correction_features
extract_dedup_track1_signals = _cr_feat.extract_dedup_track1_signals

OUT_DIR = REPO_ROOT / "results" / "research" / "correction_resilience_2026_12"


def main() -> None:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    bench_close = load_benchmark_close()
    bench_state = compute_causal_benchmark_correction_state(bench_close[bench_close.index >= pd.Timestamp("2020-01-01")])

    print("Loading canonical v2 panel (2020-06-01 .. 2026-10-30, zero future outcomes)...", flush=True)
    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[(panel["date"] >= pd.Timestamp("2020-06-01")) & (panel["date"] <= pd.Timestamp("2026-10-30"))].copy()
    panel = panel.sort_values(["symbol", "date"]).reset_index(drop=True)

    feat_parts = []
    n_syms = int(panel["symbol"].nunique())
    for idx_s, (_, grp) in enumerate(panel.groupby("symbol", sort=False), start=1):
        feat_parts.append(compute_symbol_correction_features(grp, bench_state))
        if idx_s % 700 == 0 or idx_s == n_syms:
            print(f"  features progress: {idx_s}/{n_syms} ({time.time() - t0:.1f}s)", flush=True)
    feat = pd.concat(feat_parts, ignore_index=True)

    ev = feat[(feat["date"] >= pd.Timestamp("2022-01-01")) & (feat["date"] <= pd.Timestamp("2026-10-30"))].copy()
    b_ev = bench_state[(bench_state["date"] >= pd.Timestamp("2022-01-01")) & (bench_state["date"] <= pd.Timestamp("2026-10-30"))]

    ep_summary = (
        b_ev[b_ev["corr_active"]]
        .groupby("ep_id")
        .agg(
            start=("date", "min"),
            end=("date", "max"),
            sessions=("date", "size"),
            dn_days=("bench_ret", lambda s: int((s < 0).sum())),
            min_dd_pct=("bench_dd252", lambda s: round(float(s.min() * 100.0), 2)),
            turn_ema21_days=("bench_turn_ema21", "sum"),
        )
        .reset_index()
    )
    ep_summary["start"] = ep_summary["start"].dt.strftime("%Y-%m-%d")
    ep_summary["end"] = ep_summary["end"].dt.strftime("%Y-%m-%d")

    tier_stats = {}
    cov_corrs = {}
    for tier_name, min_adt in (("3cr", MIN_ADT_PRIMARY), ("10cr", MIN_ADT_ROBUST)):
        elig = ev[ev["base_elig"] & (ev["adt50m"] >= min_adt)].copy()
        corr_pool = elig[elig["corr_active"] & (elig["obs_corr_n"] >= 15) & (elig["obs_dn_n"] >= 7)].copy()
        sigs = extract_dedup_track1_signals(ev, bench_state["date"], min_adt=min_adt, cooldown_bars=40)
        tier_stats[tier_name] = {
            "eligible_rows": int(len(elig)),
            "eligible_symbols": int(elig["symbol"].nunique()),
            "corr_ready_rows": int(len(corr_pool)),
            "corr_ready_symbols": int(corr_pool["symbol"].nunique()),
            "raw_counts": {
                "R01_CORR_RESIL_ALL": int(elig["sig_r01_resil_all"].sum()),
                "R02_CORR_RESIL_DOWN": int(elig["sig_r02_resil_dn"].sum()),
                "R03_CAUSAL_RECOV_TURN": int(elig["sig_r03_recov"].sum()),
            },
            "dedup40_counts": sigs["strategy"].value_counts().to_dict() if not sigs.empty else {},
            "dedup40_unique_syms": sigs.groupby("strategy")["symbol"].nunique().to_dict() if not sigs.empty else {},
            "r03_not_recovered_pct": round(float(sigs.loc[sigs["strategy"] == "R03_CAUSAL_RECOV_TURN", "not_recovered_flag"].mean() * 100.0), 2) if (not sigs.empty and (sigs["strategy"] == "R03_CAUSAL_RECOV_TURN").any()) else None,
        }

        # Non-outcome covariate Spearman correlations to verify overlap with low-beta / momentum
        corr_cols = ["resil_all", "resil_dn", "obs_recov_from_low", "beta_252", "vol_63", "ret_252", "ret_21", "adt50m"]
        sub_c = corr_pool[corr_cols].dropna()
        if not sub_c.empty:
            sp = sub_c.corr(method="spearman")
            cov_corrs[tier_name] = {
                f: {k: round(float(sp.loc[f, k]), 4) for k in ("beta_252", "vol_63", "ret_252", "ret_21", "adt50m")}
                for f in ("resil_all", "resil_dn", "obs_recov_from_low")
            }

    payload = {
        "status": "NON_OUTCOME_FEASIBILITY_ONLY",
        "elapsed_sec": round(time.time() - t0, 2),
        "panel_sha256": sha256_file(V2_PANEL),
        "features_sha256": sha256_file(STUDY_DIR / "features.py"),
        "episodes_2022_2026": ep_summary.to_dict(orient="records"),
        "tier_stats": tier_stats,
        "non_outcome_spearman_corrs": cov_corrs,
    }
    out_path = OUT_DIR / "non_outcome_feasibility.json"
    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
