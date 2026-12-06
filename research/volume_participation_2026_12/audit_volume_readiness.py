"""Track 2 Lightweight Volume-Data Readiness Audit (HV1 / HVE / HVIPO).

ZERO forward outcomes inspected. Checks split-adjusted volume integrity,
turnover vs (close * volume) discrepancies, unverified factor jump effects on 250d
record volume flags, consecutive history availability, and HVE/HVIPO left-censoring.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
EL_DIR = REPO_ROOT / "research" / "emerging_leadership_2026_12"
if str(EL_DIR) not in sys.path:
    sys.path.insert(0, str(EL_DIR))

from evaluate_signals import V2_PANEL, sha256_file

OUT_DIR = REPO_ROOT / "results" / "research" / "volume_participation_2026_12"


def main() -> None:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p = pd.read_parquet(V2_PANEL)
    p["date"] = pd.to_datetime(p["date"])
    p = p.sort_values(["symbol", "date"]).reset_index(drop=True)

    same_sym = p["symbol"] == p["symbol"].shift(1)
    af = p["price_adjustment_factor"].astype(float)
    prev_af = af.shift(1)
    af_jump = same_sym & af.notna() & prev_af.notna() & (prev_af > 0) & ((af / prev_af - 1.0).abs() > 1e-6)
    sav = p["share_action_verified"].fillna(False).astype(bool)
    unver_ev = (af_jump & (~sav)).astype(np.int32)

    p["hist_n"] = p.groupby("symbol").cumcount() + 1
    p["_unver_ev"] = unver_ev
    p["unver_250"] = p.groupby("symbol")["_unver_ev"].transform(lambda s: s.rolling(250, min_periods=1).sum() > 0)

    # Gap detection inside trailing 250 bars (>10 calendar days between consecutive bars)
    dt_gap = p.groupby("symbol")["date"].diff().dt.days.fillna(1)
    p["_big_gap"] = (dt_gap > 10).astype(np.int32)
    p["has_big_gap_250"] = p.groupby("symbol")["_big_gap"].transform(lambda s: s.rolling(250, min_periods=1).sum() > 0)

    # Adjusted share volume vs implied unadjusted volume vs nominal turnover
    vol = p["volume"].astype(float)
    p["raw_vol_implied"] = vol * af
    p["turn_pos"] = p["turnover"].where(p["turnover"] > 0, np.nan)
    p["adt20_turn"] = p.groupby("symbol")["turn_pos"].transform(lambda s: s.rolling(20, min_periods=20).mean())
    p["adt50m_turn"] = p.groupby("symbol")["turn_pos"].transform(lambda s: s.rolling(50, min_periods=50).median())
    p["max_vol_prev250"] = p.groupby("symbol")["volume"].transform(lambda s: s.shift(1).rolling(250, min_periods=250).max())
    p["max_rawvol_prev250"] = p.groupby("symbol")["raw_vol_implied"].transform(lambda s: s.shift(1).rolling(250, min_periods=250).max())
    p["max_turn_prev250"] = p.groupby("symbol")["turn_pos"].transform(lambda s: s.shift(1).rolling(250, min_periods=250).max())
    p["cum_max_vol_prev"] = p.groupby("symbol")["volume"].transform(lambda s: s.shift(1).cummax())

    # DCR = (close - low) / (high - low) on nonzero range bars
    rng = p["high"].astype(float) - p["low"].astype(float)
    p["dcr"] = np.where(rng > 0, (p["close"].astype(float) - p["low"].astype(float)) / rng, np.nan)
    prev_c = p.groupby("symbol")["close"].shift(1)
    p["pos_day"] = same_sym & (p["close"] > prev_c)

    # Evaluate readiness strictly inside 2022-01..2026-10 EQ slice (NO outcome returns!)
    ev = p[(p["date"] >= "2022-01-01") & (p["date"] <= "2026-10-30") & (p["series"] == "EQ")].copy()
    eq_price_20 = ev["raw_close"] >= 20.0
    liq_3cr = ev["adt50m_turn"] >= 3.0e7
    liq_10cr = ev["adt50m_turn"] >= 1.0e8
    hist_251 = ev["hist_n"] >= 251
    ca_clean = ~ev["unver_250"]

    hv1_adj = (ev["volume"] > ev["max_vol_prev250"]) & ev["max_vol_prev250"].notna()
    hv1_raw_imp = (ev["raw_vol_implied"] > ev["max_rawvol_prev250"]) & ev["max_rawvol_prev250"].notna()
    ht1_turn = (ev["turn_pos"] > ev["max_turn_prev250"]) & ev["max_turn_prev250"].notna()

    base_3cr = eq_price_20 & liq_3cr & hist_251
    clean_3cr = base_3cr & ca_clean
    clean_10cr = eq_price_20 & liq_10cr & hist_251 & ca_clean

    sym_spans = p.groupby("symbol")["date"].agg(["min", "max", "count"])

    report = {
        "status": "NON_OUTCOME_VOLUME_READINESS_AUDIT",
        "elapsed_sec": round(time.time() - t0, 2),
        "panel_sha256": sha256_file(V2_PANEL),
        "panel_schema": {
            "has_raw_volume_column": "raw_volume" in p.columns,
            "volume_le_zero_rows": int((vol <= 0).sum()),
            "factor_transitions_total": int(af_jump.sum()),
            "factor_transitions_verified": int((af_jump & sav).sum()),
            "factor_transitions_unverified": int((af_jump & (~sav)).sum()),
        },
        "listing_and_censoring": {
            "total_symbols": int(len(sym_spans)),
            "start_2006_q1_left_censored": int((sym_spans["min"] <= "2006-03-31").sum()),
            "start_post_2006": int((sym_spans["min"] > "2006-12-31").sum()),
            "start_2020_plus": int((sym_spans["min"] >= "2020-01-01").sum()),
            "ended_pre_2026_10": int((sym_spans["max"] < "2026-10-01").sum()),
            "has_independent_exchange_listing_date": False,
        },
        "readiness_2022_2026_eq": {
            "eq_rows_total": int(len(ev)),
            "eq_price20_3cr_hist251": int(base_3cr.sum()),
            "quarantined_unver_ca_250": int((base_3cr & (~ca_clean)).sum()),
            "has_gt10cal_gap_in_250_bars": int((clean_3cr & ev["has_big_gap_250"]).sum()),
            "hv1_adj_unclean_3cr": int((base_3cr & hv1_adj).sum()),
            "hv1_adj_clean_3cr": int((clean_3cr & hv1_adj).sum()),
            "hv1_adj_pos_dcr40_clean_3cr": int((clean_3cr & hv1_adj & ev["pos_day"] & (ev["dcr"] > 0.40)).sum()),
            "hv1_adj_clean_10cr": int((clean_10cr & hv1_adj).sum()),
            "hv1_adj_pos_dcr40_clean_10cr": int((clean_10cr & hv1_adj & ev["pos_day"] & (ev["dcr"] > 0.40)).sum()),
            "hv1_raw_implied_clean_3cr": int((clean_3cr & hv1_raw_imp).sum()),
            "hv1_adj_and_raw_overlap_3cr": int((clean_3cr & hv1_adj & hv1_raw_imp).sum()),
            "ht1_turnover_250_clean_3cr": int((clean_3cr & ht1_turn).sum()),
            "hv1_adj_and_ht1_overlap_3cr": int((clean_3cr & hv1_adj & ht1_turn).sum()),
            "highest_in_available_history_clean_3cr": int((clean_3cr & (ev["volume"] > ev["cum_max_vol_prev"]) & ev["cum_max_vol_prev"].notna()).sum()),
        },
    }
    out_file = OUT_DIR / "volume_readiness_audit.json"
    with out_file.open("w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
