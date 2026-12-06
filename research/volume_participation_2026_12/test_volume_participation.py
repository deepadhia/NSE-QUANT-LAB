"""Targeted causal correctness & invariance tests for Track 2 HV1/HT1/V04 features."""
from __future__ import annotations

from pathlib import Path
import sys
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from research.volume_participation_2026_12.features import (
    compute_benchmark_regime_table,
    compute_symbol_volume_features,
    extract_dedup_track2_signals,
)


def _make_sym_and_bench(n_days: int = 340, seed: int = 42):
    rng = np.random.default_rng(seed)
    dts = pd.bdate_range("2023-01-02", periods=n_days)
    b_cls = 1000.0 * np.cumprod(1.0 + rng.normal(0.0005, 0.008, n_days))
    bench_tbl = compute_benchmark_regime_table(pd.Series(b_cls, index=dts))

    cls = 100.0 * np.cumprod(1.0 + rng.normal(0.001, 0.015, n_days))
    op = cls * 0.995
    hi = np.maximum(op, cls) * 1.01
    lo = np.minimum(op, cls) * 0.99
    vol = rng.uniform(80_000, 120_000, n_days)
    turn = vol * cls
    df = pd.DataFrame({
        "symbol": "TESTEQ",
        "date": dts,
        "series": ["EQ"] * n_days,
        "open": op, "high": hi, "low": lo, "close": cls,
        "raw_close": cls,
        "volume": vol,
        "turnover": turn,
        "price_adjustment_factor": [1.0] * n_days,
        "share_action_verified": [True] * n_days,
    })
    return df, bench_tbl, dts


def test_causal_truncation_invariance_across_all_track2_arms():
    df, bench_tbl, _ = _make_sym_and_bench(340, seed=11)
    # Plant clean HV1/HT1/V03 at bar 275 and sustained 2x turnover through bar 285 -> V04 at 285
    df.loc[275, "close"] = df.loc[274, "close"] * 1.05
    df.loc[275, "raw_close"] = df.loc[275, "close"]
    df.loc[275, "high"] = df.loc[275, "close"] * 1.005
    df.loc[275, "low"] = df.loc[275, "close"] * 0.96
    df.loc[275, "open"] = df.loc[275, "low"] * 1.002
    df.loc[275, "volume"] = 600_000.0
    df.loc[275, "turnover"] = df.loc[275, "volume"] * df.loc[275, "close"]
    for idx in range(276, 286):
        df.loc[idx, "close"] = df.loc[275, "close"] * 1.01
        df.loc[idx, "raw_close"] = df.loc[idx, "close"]
        df.loc[idx, "high"] = df.loc[idx, "close"] * 1.01
        df.loc[idx, "low"] = df.loc[idx, "close"] * 0.99
        df.loc[idx, "open"] = df.loc[idx, "close"]
        df.loc[idx, "volume"] = 200_000.0
        df.loc[idx, "turnover"] = 200_000.0 * df.loc[idx, "close"]

    full = compute_symbol_volume_features(df, bench_tbl)
    trunc = compute_symbol_volume_features(df.iloc[:286].copy(), bench_tbl)

    check_cols = [
        "sig_v00_rvol2", "sig_v01_hv1", "sig_v02_ht1", "sig_v03_hv1_dcr40",
        "sig_v04_persist_10d", "sig_brk250", "ext_low252_pct", "hv1_rvol_63_causal",
        "is_panel_max_vol",
    ]
    for c in check_cols:
        assert np.allclose(
            full.loc[:285, c].astype(float), trunc.loc[:285, c].astype(float), equal_nan=True
        ), f"Future leakage detected in {c}"
    assert bool(full.loc[275, "is_panel_max_vol"]) is True
    assert bool(full.loc[280, "is_panel_max_vol"]) is False

    # Verify V04 fires strictly at bar 285 (never back-dated to 275!)
    assert bool(full.loc[275, "sig_v01_hv1"]) is True
    assert bool(full.loc[275, "sig_v03_hv1_dcr40"]) is True
    assert bool(full.loc[275, "sig_v04_persist_10d"]) is False
    assert bool(full.loc[284, "sig_v04_persist_10d"]) is False
    assert bool(full.loc[285, "sig_v04_persist_10d"]) is True

    # Truncating right before confirmation (at bar 284) MUST NOT see future turnover -> no V04!
    pre_conf = compute_symbol_volume_features(df.iloc[:285].copy(), bench_tbl)
    assert bool(pre_conf["sig_v04_persist_10d"].any()) is False


def test_unverified_ca_quarantine_and_null_string_safety():
    df, bench_tbl, _ = _make_sym_and_bench(320, seed=19)
    # Plant massive split jump at bar 270 with string 'False' / None share_action_verified and spiked volume
    df["share_action_verified"] = "True"
    df.loc[270:, "price_adjustment_factor"] = 0.5
    df.loc[270, "share_action_verified"] = "False"
    df.loc[271, "share_action_verified"] = None
    df.loc[270, "volume"] = 800_000.0
    df.loc[270, "turnover"] = df.loc[270, "volume"] * df.loc[270, "close"]
    df.loc[275, "volume"] = 900_000.0
    df.loc[275, "turnover"] = df.loc[275, "volume"] * df.loc[275, "close"]

    out = compute_symbol_volume_features(df, bench_tbl)
    assert bool(out.loc[269, "base_elig"]) is True
    assert bool(out.loc[270, "has_unverified_ca_252"]) is True
    assert bool(out.loc[275, "base_elig"]) is False
    assert bool(out.loc[275, "sig_v01_hv1"]) is False
    assert bool(out.loc[275, "sig_v02_ht1"]) is False


def test_multisym_rejection_and_hv1_vs_ht1_separation():
    df1, bench_tbl, _ = _make_sym_and_bench(290, seed=5)
    df2 = df1.copy()
    df2["symbol"] = "OTHER"
    with pytest.raises(ValueError, match="single-symbol"):
        compute_symbol_volume_features(pd.concat([df1, df2], ignore_index=True), bench_tbl)

    # Plant scenario where price jumps 2.5x vs 250d avg while share volume stays below max_vol -> HT1 without HV1!
    df_ht = df1.copy()
    df_ht.loc[275, "close"] = df_ht.loc[275, "close"] * 3.0
    df_ht.loc[275, "raw_close"] = df_ht.loc[275, "close"]
    df_ht.loc[275, "high"] = df_ht.loc[275, "close"] * 1.01
    df_ht.loc[275, "low"] = df_ht.loc[275, "close"] * 0.99
    df_ht.loc[275, "volume"] = 100_000.0  # normal share volume
    df_ht.loc[275, "turnover"] = 100_000.0 * df_ht.loc[275, "close"]
    out_ht = compute_symbol_volume_features(df_ht, bench_tbl)
    assert bool(out_ht.loc[275, "sig_v02_ht1"]) is True
    assert bool(out_ht.loc[275, "sig_v01_hv1"]) is False


def test_cooldown_uses_exact_exchange_sessions_and_no_cross_arm_suppression():
    df, bench_tbl, dts = _make_sym_and_bench(340, seed=23)
    # Bar 235 had high 350k vol so bar 270 (260k) triggers V00 (>=2x 50d avg) WITHOUT HV1; bar 275 (600k) triggers V01;
    # bar 290 (270k) is < 40 exchange sessions after 270 -> suppressed in V00 without suppressing V01 at 275.
    df.loc[235, "volume"] = 350_000.0
    df.loc[270, "volume"] = 260_000.0
    df.loc[275, "volume"] = 600_000.0
    df.loc[275, "turnover"] = 600_000.0 * df.loc[275, "close"]
    df.loc[290, "volume"] = 270_000.0

    feat = compute_symbol_volume_features(df, bench_tbl)
    feat["adt50m"] = 5.0e7  # ensure >=3Cr filter passes cleanly
    sigs = extract_dedup_track2_signals(
        feat, bench_tbl["date"], min_adt=3.0e7, cooldown_bars=40, start_date="2023-01-01", end_date="2026-10-30"
    )
    v00 = sigs[sigs["strategy"] == "V00_RVOL2"]
    v01 = sigs[sigs["strategy"] == "V01_HV1"]
    assert pd.Timestamp(df.loc[275, "date"]) in set(v01["signal_date"])
    assert pd.Timestamp(df.loc[270, "date"]) in set(v00["signal_date"])
    assert pd.Timestamp(df.loc[290, "date"]) not in set(v00["signal_date"])


def test_non_positive_turnover_and_v03_dcr_boundary():
    df, bench_tbl, _ = _make_sym_and_bench(300, seed=31)
    # Bar 275: High volume + DCR = 0.30 <= 0.40 -> V01 True, V03 False
    df.loc[275, "volume"] = 600_000.0
    df.loc[275, "turnover"] = 600_000.0 * df.loc[275, "close"]
    df.loc[275, "close"] = df.loc[274, "close"] * 1.02
    df.loc[275, "raw_close"] = df.loc[275, "close"]
    df.loc[275, "low"] = df.loc[275, "close"] - 3.0
    df.loc[275, "high"] = df.loc[275, "low"] + 10.0
    df.loc[275, "open"] = df.loc[275, "low"]
    # Bar 290: Zero turnover bar -> HT1 and base_elig both False
    df.loc[290, "turnover"] = 0.0

    out = compute_symbol_volume_features(df, bench_tbl)
    assert bool(out.loc[275, "sig_v01_hv1"]) is True
    assert bool(out.loc[275, "sig_v03_hv1_dcr40"]) is False
    assert bool(out.loc[290, "base_elig"]) is False
    assert bool(out.loc[290, "sig_v02_ht1"]) is False
