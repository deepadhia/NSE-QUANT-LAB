"""Unit & correctness verification gates for clean-room MR validation."""
from __future__ import annotations

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from research.technical_patterns_2026_12.fixed_r_execution import (
    FixedRSignal,
    build_exchange_timeline,
    evaluate_fixed_r_signal,
)
from research.technical_patterns_2026_12.test_swing_stage_a import fixture as base_fixture
from research.external_mr_validation_2026_12.mr_cleanroom import (
    attempt_mr_entry,
    compute_mr_features,
    default_mr_config,
    simulate_mr_exit,
)


def _make_panel(n: int = 320, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2023-01-02", periods=n)
    rets = rng.normal(0.0005, 0.015, size=n)
    c = 200.0 * np.cumprod(1.0 + rets)
    o = c * (1.0 + rng.normal(0.0, 0.003, size=n))
    h = np.maximum(o, c) * (1.0 + np.abs(rng.normal(0.0, 0.008, size=n)))
    l = np.minimum(o, c) * (1.0 - np.abs(rng.normal(0.0, 0.008, size=n)))
    v = rng.integers(500_000, 1_500_000, size=n).astype(float)
    return pd.DataFrame({
        "symbol": "TESTMR",
        "date": dates,
        "series": "EQ",
        "open": o,
        "high": h,
        "low": l,
        "close": c,
        "volume": v,
        "turnover": c * v,
        "raw_open": o,
        "raw_high": h,
        "raw_low": l,
        "raw_close": c,
        "price_adjustment_factor": 1.0,
        "share_action_verified": True,
    })


def test_exact_parity_with_external_swing_indicators():
    ext_ml = ROOT / "external" / "market-lab"
    if not (ext_ml / "lab" / "swing.py").exists():
        pytest.skip("Gitignored external/market-lab clone not present in clean checkout")
    if str(ext_ml) not in sys.path:
        sys.path.insert(0, str(ext_ml))
    from lab import swing as ml_swing
    df = _make_panel(300, seed=11)
    d = compute_mr_features(df)

    # Compute directly using external lab/swing.py functions
    raw = df.set_index("date")
    nifty = pd.DataFrame({"c": np.full(len(df), 20000.0), "sma200": np.full(len(df), 19000.0), "roc63": np.full(len(df), 5.0)}, index=raw.index.date)
    f = ml_swing.features(raw, nifty)

    np.testing.assert_allclose(d["atr14"].to_numpy(), f["atr"], rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(d["rsi2"].to_numpy(), f["rsi2"], rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(d["sma5"].to_numpy(), f["sma5"], rtol=1e-12, atol=1e-12, equal_nan=True)
    np.testing.assert_allclose(d["bbl"].to_numpy(), f["bbl"], rtol=1e-12, atol=1e-12, equal_nan=True)
    np.testing.assert_allclose(d["sma200"].to_numpy(), f["sma200"], rtol=1e-12, atol=1e-12, equal_nan=True)
    np.testing.assert_allclose(d["ema20"].to_numpy(), f["ema20"], rtol=1e-12, atol=1e-12)

    s1, st1 = ml_swing.s_rsi2(f)
    s2, st2 = ml_swing.s_3down(f)
    s3, st3 = ml_swing.s_bb_low(f)
    assert np.array_equal(d["m1_sig"].to_numpy(bool), np.asarray(s1, bool))
    assert np.array_equal(d["m2_sig"].to_numpy(bool), np.asarray(s2, bool))
    assert np.array_equal(d["m3_sig"].to_numpy(bool), np.asarray(s3, bool))
    np.testing.assert_allclose(d["stop_adjusted_2p5atr"].to_numpy(), st1, rtol=1e-12)


def test_causal_truncation_invariance():
    df = _make_panel(280, seed=19)
    full = compute_mr_features(df)
    cutoff = 250
    trunc_src = df.iloc[: cutoff + 1].copy()
    trunc = compute_mr_features(trunc_src)

    for col in ("atr14", "rsi2", "sma5", "bbl", "sma50", "sma200", "ema20", "m1_sig", "m2_sig", "m3_sig", "stop_adjusted_2p5atr", "adt50m"):
        np.testing.assert_allclose(
            full[col].iloc[: cutoff + 1].to_numpy(float),
            trunc[col].to_numpy(float),
            rtol=1e-12,
            atol=1e-12,
            equal_nan=True,
        )


def test_mr5_10_uses_next_open_never_same_close_and_respects_stop_gap():
    df = _make_panel(280, seed=5)
    # Build clear uptrend with clean controlled bounce on bars 260..265
    df.loc[255:270, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = 200.0
    # Bar 259 dip below SMA5
    df.loc[259, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = [195.0, 196.0, 193.0, 194.0] * 2
    d = compute_mr_features(df)
    sma5_262 = float(d.loc[262, "sma5"])
    # Entry day 260 open = 195 (no stop touch since stop=170)
    df.loc[260, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = [195.0, 197.0, 194.0, 196.0] * 2
    df.loc[261, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = [196.0, 197.0, 195.0, 196.0] * 2
    # Bar 262 closes strictly above SMA5; Bar 263 opens at 208.0 -> MUST fill at Bar 263 open, NOT Bar 262 close!
    df.loc[262, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = [197.0, 206.0, 197.0, 205.0] * 2
    df.loc[263, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = [208.0, 212.0, 207.0, 211.0] * 2

    d = compute_mr_features(df)
    assert d.loc[262, "close"] > d.loc[262, "sma5"]
    cfg = default_mr_config()
    strat = TrendMomentumPITStrategy(config=cfg)
    tl = build_exchange_timeline(d.date)
    rec = {"symbol": "TESTMR", "signal_i": 259, "signal_date": d.date.iloc[259], "stop_adjusted": 170.0}
    entry = attempt_mr_entry(d, rec, tl, strat, cfg, max_stop_pct=0.25)
    assert entry["status"] == "FILLED"
    out = simulate_mr_exit(d, 259, entry, "MR5_10", tl, strat, cfg)
    assert out["status"] == "FILLED"
    assert out["exit_reason"] == "SMA5_NEXT_OPEN"
    assert out["exit_date"] == d.date.iloc[263]
    assert np.isclose(out["exit_nominal_raw"], 208.0)

    # Now test stop-gap overrides pending SMA5 exit at bar 263 open!
    df2 = df.copy()
    df2.loc[263, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = [165.0, 175.0, 162.0, 170.0] * 2
    d2 = compute_mr_features(df2)
    entry2 = attempt_mr_entry(d2, rec, tl, strat, cfg, max_stop_pct=0.25)
    out2 = simulate_mr_exit(d2, 259, entry2, "MR5_10", tl, strat, cfg)
    assert out2["exit_reason"] == "STOP_GAP"
    assert np.isclose(out2["exit_nominal_raw"], 165.0)


def test_rr3_40_exact_parity_with_frozen_fixed_r_core():
    frame, _, _ = base_fixture()
    frame["share_action_verified"] = True
    frame.loc[261, ["high", "low"]] = [115., 95.]  # Ambiguous stop + target -> stop-first
    cfg = default_mr_config()
    strat = TrendMomentumPITStrategy(config=cfg)
    tl = build_exchange_timeline(frame.date)

    frozen = evaluate_fixed_r_signal(
        frame, FixedRSignal("TEST", frame.date.iloc[259], 96.0), tl, strat, cfg, 3
    )
    d = compute_mr_features(frame)
    rec = {"symbol": "TEST", "signal_i": 259, "signal_date": d.date.iloc[259], "stop_adjusted": 96.0}
    ent = attempt_mr_entry(d, rec, tl, strat, cfg, max_stop_pct=0.08)
    out = simulate_mr_exit(d, 259, ent, "RR3_40", tl, strat, cfg)

    assert frozen["entry"]["status"] == ent["status"] == "FILLED"
    assert frozen["outcome"]["status"] == out["status"] == "FILLED"
    assert frozen["outcome"]["exit_reason"] == out["exit_reason"] == "STOP"
    assert out["ambiguous"] is True
    for k in ("net_pnl", "net_r", "hold_sessions", "exit_nominal_fill", "mae_pct", "mfe_pct"):
        assert np.isclose(frozen["outcome"][k], out[k], rtol=1e-12, atol=1e-12)


def test_missing_held_bar_unverified_ca_lower_circuit_and_censoring():
    df = _make_panel(270, seed=21)
    df.loc[258:269, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = 100.0
    cfg = default_mr_config()
    strat = TrendMomentumPITStrategy(config=cfg)

    # 1. Right censoring past panel end on MR5_10 (entry 265, only 5 sessions remain < 10)
    d = compute_mr_features(df)
    tl = build_exchange_timeline(d.date)
    rec_late = {"symbol": "TESTMR", "signal_i": 265, "signal_date": d.date.iloc[265], "stop_adjusted": 92.0}
    ent_late = attempt_mr_entry(d, rec_late, tl, strat, cfg, max_stop_pct=0.25)
    out_late = simulate_mr_exit(d, 265, ent_late, "MR5_10", tl, strat, cfg)
    assert out_late["status"] == "CENSORED_PANEL_END"

    # 2. Missing held bar quarantined
    d_miss = d.drop(index=263).reset_index(drop=True)
    rec = {"symbol": "TESTMR", "signal_i": 259, "signal_date": d.date.iloc[259], "stop_adjusted": 92.0}
    ent_miss = attempt_mr_entry(d_miss, rec, tl, strat, cfg, max_stop_pct=0.25)
    out_miss = simulate_mr_exit(d_miss, 259, ent_miss, "RR2_20", tl, strat, cfg)
    assert out_miss["status"] == "MISSING_HELD_BAR"

    # 3. Unverified split between entry and exit quarantined
    df_ca = df.copy()
    df_ca.loc[262:, ["raw_open", "raw_high", "raw_low", "raw_close"]] /= 2.0
    df_ca.loc[262:, "price_adjustment_factor"] = 2.0
    df_ca.loc[262, "share_action_verified"] = False
    df_ca.loc[264, "low"] = 90.0
    d_ca = compute_mr_features(df_ca)
    ent_ca = attempt_mr_entry(d_ca, rec, tl, strat, cfg, max_stop_pct=0.25)
    out_ca = simulate_mr_exit(d_ca, 259, ent_ca, "RR2_20", tl, strat, cfg)
    assert out_ca["status"] == "UNVERIFIED_ACTION"

    # 4. Lower-circuit exit deferral on stop day (bar 261 locked down 10%, opens next day at 82)
    df_lc = df.copy()
    df_lc.loc[261, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = [90.0, 90.0, 90.0, 90.0] * 2
    df_lc.loc[262, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = [82.0, 84.0, 81.0, 83.0] * 2
    d_lc = compute_mr_features(df_lc)
    ent_lc = attempt_mr_entry(d_lc, rec, tl, strat, cfg, max_stop_pct=0.25)
    out_lc = simulate_mr_exit(d_lc, 259, ent_lc, "MR5_10", tl, strat, cfg)
    assert out_lc["status"] == "FILLED"
    assert out_lc["exit_reason"] == "STOP_LOCK_DEFERRED"
    assert out_lc["circuit_deferred_days"] == 1
    assert out_lc["exit_date"] == d_lc.date.iloc[262]


def test_verified_split_preserves_pnl_and_analytics():
    df = _make_panel(290, seed=31)
    df.loc[258:289, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = 100.0
    # Entry at 260 open = 100; verified 2:1 split at 262 (raw becomes 55, factor=2, adjusted=110); exit time 280
    df.loc[262:, ["raw_open", "raw_high", "raw_low", "raw_close"]] = 55.0
    df.loc[262:, ["open", "high", "low", "close"]] = 110.0
    df.loc[262:, "price_adjustment_factor"] = 2.0
    df["share_action_verified"] = True

    d = compute_mr_features(df)
    cfg = default_mr_config()
    strat = TrendMomentumPITStrategy(config=cfg)
    tl = build_exchange_timeline(d.date)
    rec = {"symbol": "TESTMR", "signal_i": 259, "signal_date": d.date.iloc[259], "stop_adjusted": 92.0}
    ent = attempt_mr_entry(d, rec, tl, strat, cfg, max_stop_pct=0.25)
    out = simulate_mr_exit(d, 259, ent, "RR2_20", tl, strat, cfg)
    assert out["status"] == "FILLED"
    assert np.isclose(out["shares_at_exit_analytic"], 2.0 * ent["shares"])
    assert out["exit_nominal_fill"] < 60.0
    assert out["net_pnl"] > 0


def test_causal_matching_excludes_treated_and_computes_balance():
    from research.eval_v2.matching import match_controls_v2
    dates = pd.bdate_range("2024-01-02", periods=5)
    tr = pd.DataFrame({
        "signal_id": [f"M1|SYM{i}|{dates[0].date()}" for i in range(4)],
        "symbol": ["SYM0", "SYM1", "SYM2", "SYM3"],
        "signal_date": dates[0],
        "match_date": dates[0],
        "atr14_pct": [0.03, 0.031, 0.029, 0.030],
        "log_adt50m": [18.5, 18.6, 18.4, 18.5],
        "ret_63": [0.10, 0.12, 0.09, 0.11],
        "dist_sma200": [0.05, 0.06, 0.04, 0.05],
    })
    elig = pd.DataFrame({
        "symbol": ["SYM0", "SYM1", "SYM2", "SYM3", "CTRL0", "CTRL1", "CTRL2", "CTRL3", "EXCL_CD"],
        "date": dates[0],
        "match_date": dates[0],
        "atr14_pct": [0.03, 0.031, 0.029, 0.030, 0.0300, 0.0310, 0.0290, 0.0300, 0.03],
        "log_adt50m": [18.5, 18.6, 18.4, 18.5, 18.50, 18.60, 18.40, 18.50, 18.5],
        "ret_63": [0.10, 0.12, 0.09, 0.11, 0.100, 0.120, 0.090, 0.110, 0.10],
        "dist_sma200": [0.05, 0.06, 0.04, 0.05, 0.050, 0.060, 0.040, 0.050, 0.05],
    })
    res = match_controls_v2(
        sig_df=tr,
        elig_df=elig,
        match_cols=["match_date"],
        cooldown_keys={("EXCL_CD", dates[0])},
        distance_cols=["atr14_pct", "log_adt50m", "ret_63", "dist_sma200"],
        z_calipers={"atr14_pct": 0.50, "log_adt50m": 0.50, "ret_63": 0.50, "dist_sma200": 0.50},
        k_neighbors=1,
        balance_cols=["atr14_pct", "log_adt50m", "ret_63", "dist_sma200"],
        smd_threshold=0.10,
        date_col_sig="signal_date",
        date_col_elig="date",
    )
    assert res["matched_n"] == 4
    assert "EXCL_CD" not in set(res["c_pair_df"]["symbol"])
    assert res["balance"]["all_abs_smd_lt_threshold"] is True


def test_cached_and_uncached_execution_exact_parity():
    from research.external_mr_validation_2026_12.mr_cleanroom import build_symbol_cache
    df = _make_panel(290, seed=41)
    d = compute_mr_features(df)
    cfg = default_mr_config()
    strat = TrendMomentumPITStrategy(config=cfg)
    tl = build_exchange_timeline(d.date)
    sc = build_symbol_cache(d, tl)
    rec = {"symbol": "TESTMR", "signal_i": 259, "signal_date": d.date.iloc[259], "stop_adjusted": float(d["stop_adjusted_2p5atr"].iloc[259])}
    e1 = attempt_mr_entry(d, rec, tl, strat, cfg, max_stop_pct=0.25, cache=None)
    e2 = attempt_mr_entry(d, rec, tl, strat, cfg, max_stop_pct=0.25, cache=sc)
    assert e1 == e2
    for mode in ("MR5_10", "RR2_20", "RR3_40"):
        o1 = simulate_mr_exit(d, 259, e1, mode, tl, strat, cfg, cache=None)
        o2 = simulate_mr_exit(d, 259, e2, mode, tl, strat, cfg, cache=sc)
        assert o1 == o2
