"""Phase 0 Data Correctness Audit & Pre-Outcome Feasibility / Overlap / Balance Check (Track 3).

Runs STRICTLY pre-outcome: verifies panel/benchmark alignment, split-adjustment consistency,
Track 2 `is_panel_max_vol` causal-history invariant, Track 3 candidate densities, cross-feature
overlaps (RS_252, dist_52w_high_pct, TrendMomentumPIT/Minervini pool overlap), and matched
control coverage + covariate balance (`max|SMD|`) without inspecting any forward return.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

STUDY_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDY_DIR.parents[1]
EL_DIR = REPO_ROOT / "research" / "emerging_leadership_2026_12"
for p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(EL_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from evaluate_signals import V2_PANEL, load_benchmark_close, sha256_file
from research.eval_v2 import match_controls_v2
from research.rs_line_leadership_2026_12 import features as rsf
from research.volume_participation_2026_12 import features as vf

OUT_ROOT = REPO_ROOT / "results" / "research" / "rs_line_leadership_2026_12"

# Pre-outcome matching covariates (no future outcome columns!)
MATCH_COV_FULL = ["ret_21", "ret_63", "ret_252", "dist_52w_high_pct", "beta_252", "vol_63", "log_adt50m"]
BAL_COV_COLS = ["ret_21", "ret_63", "ret_252", "dist_52w_high_pct", "rs_pct_252", "beta_252", "vol_63", "log_adt50m", "hist_n"]


def _verify_panel_max_vol_causality(panel: pd.DataFrame, bench_raw: pd.Series) -> Dict[str, Any]:
    """Verify Track 2 `is_panel_max_vol` matches chronological truncation at 2024-06-28 on real v2 stocks."""
    v2_btbl = vf.compute_benchmark_regime_table(bench_raw)
    cut_dt = pd.Timestamp("2024-06-28")
    top_syms = (
        panel[panel["date"] == cut_dt]
        .sort_values("turnover", ascending=False)["symbol"]
        .head(25)
        .astype(str)
        .tolist()
    )
    checked = 0
    mismatches = 0
    for sym in top_syms:
        g = panel[panel["symbol"] == sym].sort_values("date").reset_index(drop=True)
        full = vf.compute_symbol_volume_features(g, v2_btbl)
        trunc = vf.compute_symbol_volume_features(g[g["date"] <= cut_dt].copy(), v2_btbl)
        f_sub = full[full["date"] <= cut_dt]["is_panel_max_vol"].to_numpy(dtype=bool)
        t_sub = trunc["is_panel_max_vol"].to_numpy(dtype=bool)
        checked += len(f_sub)
        mismatches += int(np.sum(f_sub != t_sub))
    return {"symbols_checked": len(top_syms), "rows_checked": checked, "truncation_mismatches": mismatches}


def _assign_pre_outcome_strata(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["log_adt50m"] = np.log10(np.clip(out["adt50m"].to_numpy(float), 1.0, None))
    out["rs_t"] = np.nan
    m_rs = out["ret_252"].notna()
    if m_rs.any():
        out.loc[m_rs, "rs_t"] = (
            out.loc[m_rs].groupby("date")["ret_252"].rank(pct=True, method="average").mul(3).apply(np.ceil).clip(1, 3)
        )
    out["prox_b"] = np.nan
    m_px = out["dist_52w_high_pct"].notna()
    if m_px.any():
        out.loc[m_px, "prox_b"] = (
            out.loc[m_px].groupby("date")["dist_52w_high_pct"].rank(pct=True, method="average").mul(3).apply(np.ceil).clip(1, 3)
        )
    return out


def _compute_production_pool_overlap(
    panel: pd.DataFrame,
    bench_raw: pd.Series,
    sig_10cr: pd.DataFrame,
    btbl: pd.DataFrame,
) -> Dict[str, Any]:
    """Check how much Track 3 L01/L01B/L02 overlap native TrendMomentumPIT & Minervini candidate pools on Fridays."""
    cfg = BacktestConfig()
    tm_strat = TrendMomentumPITStrategy(config=cfg, benchmark=bench_raw)
    min_strat = MinerviniStrategy(config=cfg, benchmark=bench_raw)

    panel_22 = panel[panel["date"] >= pd.Timestamp("2020-06-01")].copy()
    liq_syms = set(sig_10cr["symbol"].unique())
    # Keep all Broad-EQ symbols for exact native Minervini RS percentile parity
    tm_uni: Dict[str, pd.DataFrame] = {}
    min_uni: Dict[str, pd.DataFrame] = {}
    for sym, grp in panel_22.groupby("symbol", sort=False):
        s = str(sym)
        g = grp.sort_values("date").reset_index(drop=True)
        if g["raw_close"].max() < 10.0 or len(g) < 226:
            continue
        tm_uni[s] = tm_strat.compute_indicators(g, cfg)
        if len(g) >= 252:
            min_uni[s] = min_strat.compute_indicators(g, cfg)

    all_dts = sorted(d for d in panel_22["date"].unique() if pd.Timestamp("2022-01-01") <= pd.Timestamp(d) <= pd.Timestamp("2026-10-30"))
    fridays = [pd.Timestamp(d) for d in all_dts if pd.Timestamp(d).dayofweek == 4]
    # Sample every 4th Friday cleanly (~60 dates covering 2022-2026, matching monthly/periodic cadence without selection bias)
    sample_dts = fridays[::4]

    tm_pools: Dict[pd.Timestamp, set[str]] = {}
    tm_top15: Dict[pd.Timestamp, set[str]] = {}
    min_pools: Dict[pd.Timestamp, set[str]] = {}
    print(f"Computing TM/Minervini pool overlap on {len(sample_dts)} sampled Fridays ({len(tm_uni)} syms)...", flush=True)
    for dt in sample_dts:
        tc = tm_strat.select_entry_candidates(tm_uni, dt, {}, cfg)
        tm_pools[dt] = set(map(str, tc.index)) if not tc.empty else set()
        tm_top15[dt] = set(map(str, tc.index[:15])) if not tc.empty else set()
        mc = min_strat.select_entry_candidates(min_uni, dt, {}, cfg)
        min_pools[dt] = set(map(str, mc.index)) if not mc.empty else set()

    # For each sampled Friday check trailing 5-session deduplicated signals vs TM & Minervini pools
    b_dates = sorted(pd.Timestamp(d) for d in bench_raw.index if pd.Timestamp("2022-01-01") <= pd.Timestamp(d) <= pd.Timestamp("2026-10-30"))
    dt_to_sess = {pd.Timestamp(d): int(s) for d, s in zip(btbl["date"], btbl["sess_idx"])}

    overlap_out: Dict[str, Any] = {}
    for arm in rsf.ARM_ORDER:
        sa = sig_10cr[sig_10cr["strategy"] == arm]
        by_sym = {str(s): g["sess_idx"].to_numpy(dtype=int) for s, g in sa.groupby("symbol")}
        tot_pairs = 0
        in_tm_pool = 0
        in_tm_t15 = 0
        in_min_pool = 0
        for dt in sample_dts:
            ds = dt_to_sess.get(dt)
            if ds is None:
                continue
            tp = tm_pools[dt]
            t15 = tm_top15[dt]
            mp = min_pools[dt]
            for s, s_arr in by_sym.items():
                if np.any((s_arr <= ds) & (s_arr >= ds - 4)):
                    tot_pairs += 1
                    if s in tp:
                        in_tm_pool += 1
                    if s in t15:
                        in_tm_t15 += 1
                    if s in mp:
                        in_min_pool += 1
        overlap_out[arm] = {
            "sampled_fridays": len(sample_dts),
            "trailing_5d_sig_friday_pairs": tot_pairs,
            "in_tm_pool_pct": round(100.0 * in_tm_pool / max(1, tot_pairs), 2),
            "in_tm_top15_pct": round(100.0 * in_tm_t15 / max(1, tot_pairs), 2),
            "in_minervini_pool_pct": round(100.0 * in_min_pool / max(1, tot_pairs), 2),
        }
    return overlap_out


def main() -> None:
    t0 = time.time()
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    bench_raw = load_benchmark_close()
    panel = pd.read_parquet(V2_PANEL)
    panel["date"] = pd.to_datetime(panel["date"])
    panel = panel[panel["date"] >= pd.Timestamp("2020-06-01")].sort_values(["symbol", "date"]).reset_index(drop=True)
    b_sub = bench_raw[(bench_raw.index >= "2020-01-01") & (bench_raw.index <= "2026-10-30")]
    auth_cal = np.sort(np.unique(np.concatenate([pd.to_datetime(b_sub.index).to_numpy(), panel["date"].unique()])))
    btbl = rsf.compute_benchmark_table(b_sub, exchange_dates=auth_cal)

    # Phase 0 alignment & split-consistency verification
    p_dates = set(panel["date"].unique())
    b_dates = set(btbl["date"].unique())
    missing_b_dates = sorted(p_dates - b_dates)

    # Check verified CA share-factor alignment in 2020-2026 warmup+eval slice
    has_sav = panel["share_action_verified"].map(lambda v: str(v).strip().lower() in ("true", "1", "yes"))
    unver_rows_total = int((~has_sav).sum())

    pmv_check = _verify_panel_max_vol_causality(panel, bench_raw)
    print(f"Panel-max-vol causality audit done in {time.time()-t0:.1f}s: {pmv_check}", flush=True)

    prep_dir = OUT_ROOT / "phase1_2022_2026" / "_prepared"
    prep_dir.mkdir(parents=True, exist_ok=True)
    feat_p = prep_dir / "feat_all.parquet"
    meta_p = prep_dir / "feat_manifest.json"
    feat_sig = {
        "panel_sha256": sha256_file(V2_PANEL),
        "features_sha256": sha256_file(STUDY_DIR / "features.py"),
        "eligibility_sha256": sha256_file(REPO_ROOT / "research/eval_v2/eligibility.py"),
        "horizons_sha256": sha256_file(REPO_ROOT / "research/eval_v2/horizons.py"),
    }
    if feat_p.exists() and meta_p.exists() and json.loads(meta_p.read_text(encoding="utf-8")) == feat_sig:
        print(f"Reusing hash-verified features from {feat_p}...", flush=True)
        feat_all = pd.read_parquet(feat_p)
        feat_all["date"] = pd.to_datetime(feat_all["date"])
    else:
        feat_parts: List[pd.DataFrame] = []
        for _, grp in panel.groupby("symbol", sort=False):
            if len(grp) < rsf.MIN_HIST:
                continue
            f_sym = rsf.compute_symbol_rsline_features(grp, btbl)
            feat_parts.append(f_sym)
        feat_all = pd.concat(feat_parts, ignore_index=True)
        feat_all = rsf.attach_broad_eq_rs_rank(feat_all)
        feat_all = _assign_pre_outcome_strata(feat_all)
        feat_all.to_parquet(feat_p, index=False)
        meta_p.write_text(json.dumps(feat_sig, indent=2), encoding="utf-8")
        print(f"Saved features in {time.time()-t0:.1f}s", flush=True)

    # Check symbol exchange-session gaps inside eligible rows & unverified CA quarantines
    elig_w = feat_all[(feat_all["date"] >= pd.Timestamp("2022-01-01")) & (feat_all["date"] <= pd.Timestamp("2026-10-30"))].copy()
    ca_quarantined_rows = int((elig_w["has_unverified_ca_252"] == True).sum())

    # Extract cooldown_bars=40 deduplicated signals per tier WITHOUT attaching outcomes!
    s_dt, e_dt = "2022-01-01", "2026-10-30"
    elig_3cr = elig_w[elig_w["base_elig"] & (elig_w["adt50m"] >= rsf.MIN_ADT_PRIMARY)].copy()
    elig_10cr = elig_w[elig_w["base_elig"] & (elig_w["adt50m"] >= rsf.MIN_ADT_ROBUST)].copy()

    sig_3cr = rsf.extract_dedup_track3_signals(feat_all, btbl["date"], min_adt=rsf.MIN_ADT_PRIMARY, start_date=s_dt, end_date=e_dt)
    sig_10cr = rsf.extract_dedup_track3_signals(feat_all, btbl["date"], min_adt=rsf.MIN_ADT_ROBUST, start_date=s_dt, end_date=e_dt)

    # Build pre-outcome matching specs (NO outcomes attached!)
    dcols_prox = ["dist_52w_high_pct", "ret_21", "ret_63", "ret_252", "beta_252", "vol_63", "log_adt50m"]
    prox_raw_cal = {
        "dist_52w_high_pct": 0.012,
        "ret_21": 0.06,
        "ret_63": 0.12,
        "ret_252": 0.25,
        "beta_252": 0.30,
        "vol_63": 0.15,
        "log_adt50m": 0.60,
    }
    comparators = (
        ("DATE_PROX_RAW_CAL", ["_dt"], dcols_prox, None, prox_raw_cal, 5),
        ("DATE_CALIPER_Z035", ["_dt"], MATCH_COV_FULL, {c: 0.35 for c in MATCH_COV_FULL}, None, 5),
        ("DATE_CALIPER_Z050", ["_dt"], MATCH_COV_FULL, {c: 0.50 for c in MATCH_COV_FULL}, None, 5),
        ("DATE_CALIPER_Z075", ["_dt"], MATCH_COV_FULL, {c: 0.75 for c in MATCH_COV_FULL}, None, 5),
        ("DATE_RS3_PROX_MATCH", ["_dt", "rs_t", "prox_b"], None, None, None, None),
    )

    tiers_report: Dict[str, Any] = {}
    for tname, sig_df, elig_df in (("3Cr", sig_3cr, elig_3cr), ("10Cr", sig_10cr, elig_10cr)):
        arm_density: Dict[str, Any] = {}
        raw_masks: Dict[str, int] = {}
        for arm in rsf.ARM_ORDER:
            col = rsf.ARM_RAW_COL[arm]
            raw_n = int((elig_df[col] == True).sum())
            raw_masks[arm] = raw_n
            sa = sig_df[sig_df["strategy"] == arm].copy()
            by_yr = sa.groupby(sa["signal_date"].dt.year).size().to_dict()
            by_reg = sa.groupby("bench_regime").size().to_dict()
            arm_density[arm] = {
                "raw_n": raw_n,
                "dedup40_n": int(len(sa)),
                "unique_syms": int(sa["symbol"].nunique()),
                "median_signals_per_sym": round(float(sa.groupby("symbol").size().median()), 2) if len(sa) else 0.0,
                "p90_signals_per_sym": round(float(sa.groupby("symbol").size().quantile(0.90)), 2) if len(sa) else 0.0,
                "max_signals_per_sym": int(sa.groupby("symbol").size().max()) if len(sa) else 0,
                "by_year": {str(k): int(v) for k, v in by_yr.items()},
                "by_regime": {str(k): int(v) for k, v in by_reg.items()},
                "overlap_rs_pct_252_ge75": round(float((sa["rs_pct_252"] >= 75.0).mean() * 100.0), 2) if len(sa) else 0.0,
                "overlap_close_gt_sma200_pct": round(float((sa["close"] > sa["sma200"]).mean() * 100.0), 2) if len(sa) else 0.0,
                "overlap_ret21_gt0_pct": round(float((sa["ret_21"] > 0.0).mean() * 100.0), 2) if len(sa) else 0.0,
                "overlap_within_10pct_52wh_pct": round(float((sa["dist_52w_high_pct"] >= -0.10).mean() * 100.0), 2) if len(sa) else 0.0,
                "overlap_within_25pct_52wh_pct": round(float((sa["dist_52w_high_pct"] >= -0.25).mean() * 100.0), 2) if len(sa) else 0.0,
                "median_dist_52w_high_pct": round(float(sa["dist_52w_high_pct"].median() * 100.0), 2) if len(sa) else np.nan,
                "median_rs_pct_252": round(float(sa["rs_pct_252"].median()), 2) if len(sa) else np.nan,
                "median_beta_252": round(float(sa["beta_252"].median()), 3) if len(sa) else np.nan,
            }

        # Check matching coverage + balance (strictly pre-outcome: empty eval_horizons, pruned columns)
        bal_diag: Dict[str, Any] = {}
        req_m_cols = ["symbol", "date", "sess_idx", "rs_t", "prox_b"] + list(dict.fromkeys(BAL_COV_COLS))
        elig_m = elig_df[req_m_cols].copy()
        for arm in ("L01_RSLINE_LEAD", "L01B_RSLINE_LEAD_UP", "L02_SIMUL_BO", "L00_PRICE_BO"):
            print(f"Pre-outcome matching balance: {tname} {arm} ({time.time()-t0:.1f}s)...", flush=True)
            sa = sig_df[sig_df["strategy"] == arm][["strategy", "symbol", "date", "signal_date", "signal_id", "sess_idx", "rs_t", "prox_b"] + list(dict.fromkeys(BAL_COV_COLS))].copy()
            rcol = rsf.ARM_RAW_COL[arm]
            r_sub = elig_df[elig_df[rcol] == True]
            raw_keys = set(zip(r_sub["symbol"].astype(str), pd.to_datetime(r_sub["date"])))
            arm_cd_keys = set()
            if not sa.empty and "sess_idx" in sa.columns:
                s_map = {str(s): list(g["sess_idx"].astype(int)) for s, g in sa.groupby("symbol")}
                e_sub = elig_df[elig_df["symbol"].isin(s_map.keys())][["symbol", "date", "sess_idx"]]
                for row_e in e_sub.itertuples(index=False):
                    es = int(row_e.sess_idx)
                    if any(0 <= es - ds <= rsf.COOLDOWN_SESSIONS for ds in s_map[str(row_e.symbol)]):
                        arm_cd_keys.add((str(row_e.symbol), pd.Timestamp(row_e.date)))

            bal_diag[arm] = {}
            for cname, mcols, dcols, zc, rawc, knn in comparators:
                res = match_controls_v2(
                    sa,
                    elig_m,
                    match_cols=mcols,
                    raw_treatment_keys=raw_keys,
                    cooldown_keys=arm_cd_keys,
                    distance_cols=dcols,
                    z_calipers=zc,
                    raw_calipers=rawc,
                    k_neighbors=knn,
                    balance_cols=BAL_COV_COLS,
                    eval_horizons=(),  # STRICTLY ZERO OUTCOMES INSPECTED!
                )
                bal_tbl = res["balance"].get("cov_table", pd.DataFrame())
                per_cov_smd = (
                    {str(r["covariate"]): round(float(r["abs_smd"]), 3) for _, r in bal_tbl.iterrows()}
                    if not bal_tbl.empty else {}
                )
                bal_diag[arm][cname] = {
                    "matched_n": int(res["matched_n"]),
                    "total_signals": int(res["total_signals"]),
                    "coverage_pct": float(res["coverage_pct"]),
                    "low_cov_warning_lt30": bool(res["coverage_pct"] < 30.0),
                    "unique_controls": int(res["unique_controls"]),
                    "ess": float(res["effective_control_n"]),
                    "max_abs_smd": round(float(res["balance"]["max_abs_smd"]), 4) if np.isfinite(res["balance"]["max_abs_smd"]) else None,
                    "balance_status": str(res["balance"]["balance_status"]),
                    "cov_abs_smd": per_cov_smd,
                }

        tiers_report[tname] = {
            "eligible_rows_2022_2026": int(len(elig_df)),
            "eligible_unique_syms": int(elig_df["symbol"].nunique()),
            "arm_density": arm_density,
            "matching_balance": bal_diag,
        }

    prod_overlap = _compute_production_pool_overlap(panel, bench_raw, sig_10cr, btbl)

    payload = {
        "status": "PHASE0_AND_PRE_OUTCOME_FEASIBILITY_COMPLETE",
        "elapsed_sec": round(time.time() - t0, 2),
        "hashes": {
            "panel_sha256": sha256_file(V2_PANEL),
            "features_sha256": sha256_file(STUDY_DIR / "features.py"),
            "lead_time_sha256": sha256_file(STUDY_DIR / "lead_time.py"),
            "protocol_sha256": sha256_file(STUDY_DIR / "PROTOCOL.md"),
        },
        "phase0_checks": {
            "panel_rows_loaded_2020_plus": int(len(panel)),
            "panel_symbols_2020_plus": int(panel["symbol"].nunique()),
            "v2_dates_missing_in_bench": len(missing_b_dates),
            "bench_nonpos": int((btbl["bench_close"] <= 0).sum()),
            "ca_quarantined_rows_2022_2026": ca_quarantined_rows,
            "panel_max_vol_causality_audit": pmv_check,
        },
        "production_pool_overlap_10cr": prod_overlap,
        "tiers": tiers_report,
    }

    out_path = OUT_ROOT / "non_outcome_feasibility.json"
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"WROTE {out_path} in {payload['elapsed_sec']:.2f}s")


if __name__ == "__main__":
    main()
