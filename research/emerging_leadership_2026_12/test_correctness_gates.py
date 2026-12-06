"""Adversarial Phase 2 correctness gates for Emerging Leadership & RS Acceleration research."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
for p in (str(HERE), str(REPO_ROOT / "src")):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from nse_quant_lab.strategies.minervini import MinerviniStrategy

from features import (
    TrendMomentumRankOverlayStrategy,
    MinerviniRankOverlayStrategy,
    compute_cross_sectional_features,
    compute_symbol_base_features,
    detect_arm_signals,
    overlay_rank_candidates,
)
from evaluate_signals import (
    attach_outcomes_to_panel,
    matched_control_spread,
)


def _synth_symbol(
    symbol: str,
    n: int = 340,
    drift: float = 0.001,
    accel_from: int = 290,
    accel_step: float = 0.015,
    base_turn: float = 5.0e7,
    turn_mult_from: int | None = None,
    turn_mult: float = 2.0,
    gap_slice: tuple[int, int] | None = None,
) -> pd.DataFrame:
    dates = pd.bdate_range("2022-01-03", periods=n)
    rets = np.full(n, drift, dtype=float)
    if accel_from < n:
        rets[accel_from:] = accel_step
    close = 100.0 * np.cumprod(1.0 + rets)
    high = close * 1.015
    low = close * 0.985
    opn = close * 0.995
    turn = np.full(n, base_turn, dtype=float)
    if turn_mult_from is not None and turn_mult_from < n:
        turn[turn_mult_from:] = base_turn * turn_mult
    vol = turn / close
    df = pd.DataFrame({
        "symbol": symbol,
        "date": dates,
        "series": "EQ",
        "open": opn,
        "high": high,
        "low": low,
        "close": close,
        "volume": vol,
        "turnover": turn,
        "raw_open": opn,
        "raw_high": high,
        "raw_low": low,
        "raw_close": close,
        "price_adjustment_factor": np.ones(n, dtype=float),
        "share_action_verified": np.zeros(n, dtype=bool),
    })
    if gap_slice is not None:
        a, b = gap_slice
        df = df.drop(index=range(a, b)).reset_index(drop=True)
    return df


def _build_panel() -> pd.DataFrame:
    # Mix of steady laggards, steady high RS, and emerging accelerating symbols
    frames = [
        _synth_symbol("LAG1", drift=-0.0005, accel_step=-0.0005),
        _synth_symbol("LAG2", drift=0.0000, accel_step=0.0000),
        _synth_symbol("MID1", drift=0.0005, accel_step=0.0005),
        _synth_symbol("TOP1", drift=0.0030, accel_step=0.0030),
        _synth_symbol("ACC1", drift=0.0002, accel_from=285, accel_step=0.012, base_turn=4.5e7, turn_mult_from=295, turn_mult=2.2),
        _synth_symbol("ACC2", drift=0.0003, accel_from=290, accel_step=0.014, base_turn=1.5e7, turn_mult_from=275, turn_mult=4.0),
    ]
    return pd.concat(frames, ignore_index=True)


def test_gate1_causal_truncation_invariance():
    """Truncating the entire panel after date T must yield bit-for-bit identical features,
    cross-sectional RS ranks, RS deltas, TO_EXP, and signals for all dates <= T."""
    full_panel = _build_panel()
    dates = sorted(full_panel["date"].unique())
    T = dates[305]

    feat_full = pd.concat([compute_symbol_base_features(g) for _, g in full_panel.groupby("symbol")], ignore_index=True)
    cs_full, _ = compute_cross_sectional_features(feat_full)
    sig_full = detect_arm_signals(cs_full, min_adt=3.0e7, cooldown_bars=63)

    trunc_panel = full_panel[full_panel["date"] <= T].copy()
    feat_tr = pd.concat([compute_symbol_base_features(g) for _, g in trunc_panel.groupby("symbol")], ignore_index=True)
    cs_tr, _ = compute_cross_sectional_features(feat_tr)
    sig_tr = detect_arm_signals(cs_tr, min_adt=3.0e7, cooldown_bars=63)

    cols = ["symbol", "date", "rs_252", "rs_63", "dRS252_21", "dRS252_63", "to_exp", "mom_6m"]
    a = cs_full[cs_full["date"] <= T].sort_values(["symbol", "date"])[cols].reset_index(drop=True)
    b = cs_tr.sort_values(["symbol", "date"])[cols].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b, atol=1e-12, rtol=1e-12)

    sa = sig_full[sig_full["signal_date"] <= T].sort_values(["strategy", "symbol", "signal_date"]).reset_index(drop=True)
    sb = sig_tr.sort_values(["strategy", "symbol", "signal_date"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(sa[["strategy", "symbol", "signal_date"]], sb[["strategy", "symbol", "signal_date"]])


def test_gate2_unverified_factor_quarantine_vs_verified_vs_normal():
    """Normal non-transition rows (share_action_verified=False) must pass; unverified transition
    quarantines trailing 252 bars and forward outcomes; verified transition passes."""
    df_norm = _synth_symbol("NORM", n=320)
    f_norm = compute_symbol_base_features(df_norm)
    assert not f_norm["has_unverified_factor_252d"].any()

    # Verified transition on bar 260 (all other bars share_action_verified=False)
    df_ver = df_norm.copy()
    df_ver["symbol"] = "VER"
    df_ver.loc[260:, "price_adjustment_factor"] = 2.0
    df_ver.loc[260, "share_action_verified"] = True
    f_ver = compute_symbol_base_features(df_ver)
    assert not f_ver["has_unverified_factor_252d"].any()

    # Unverified transition on bar 270
    df_unv = df_norm.copy()
    df_unv["symbol"] = "UNV"
    df_unv.loc[270:, "price_adjustment_factor"] = 2.0
    f_unv = compute_symbol_base_features(df_unv)
    assert not f_unv.loc[269, "has_unverified_factor_252d"]
    assert f_unv.loc[270, "unverified_factor_event"]
    assert f_unv.loc[270:319, "has_unverified_factor_252d"].all()

    # Forward outcomes crossing bar 270 must be censored!
    out_unv = attach_outcomes_to_panel(df_unv, horizons=(21, 63), panel_end_date=df_unv["date"].max())
    # Bar 240 + 1 + 63 = 304 >= 270 -> crosses unverified transition -> censored
    row_240 = out_unv.iloc[240]
    assert bool(row_240["unver_fwd_63d"]) is True
    assert bool(row_240["cens_63d"]) is True
    assert np.isnan(row_240["ret_63d"])
    # Bar 271 -> transition is at 270, forward hold [272..] does not cross 270 -> not quarantined by fwd check
    row_271 = out_unv.iloc[271]
    assert bool(row_271["unver_fwd_21d"]) is False


def test_gate3_split_invariance_nominal_turnover_and_newcomer_preservation():
    """1) 2:1 split keeping nominal turnover invariant produces identical TO_EXP & RS_252.
    2) Newcomer surging across 3Cr threshold retains finite dRS252_21 via Broad-EQ ranking."""
    df_orig = _synth_symbol("SPLIT", n=330, base_turn=5.0e7, turn_mult_from=300, turn_mult=2.5)
    df_split = df_orig.copy()
    # Apply verified 2:1 split at bar 200: pre-split adjusted OHLC unchanged vs raw_close halved? Or simulate
    # historical rescaled adjusted prices & volume while keeping nominal turnover unchanged:
    df_split.loc[:199, ["open", "high", "low", "close"]] *= 0.5
    df_split.loc[200:, ["open", "high", "low", "close"]] *= 0.5
    df_split["volume"] *= 2.0
    # turnover remains raw nominal rupees -> identical to df_orig!
    f1 = compute_symbol_base_features(df_orig)
    f2 = compute_symbol_base_features(df_split)
    np.testing.assert_allclose(f1["ret_252"].dropna(), f2["ret_252"].dropna(), rtol=1e-12)
    np.testing.assert_allclose(f1["to_exp"].dropna(), f2["to_exp"].dropna(), rtol=1e-12)

    # Newcomer check: ACC2 starts at adt=1.5Cr (<3Cr) and jumps to 6.0Cr at bar 275 -> eligible at bar 320!
    panel = _build_panel()
    feat = pd.concat([compute_symbol_base_features(g) for _, g in panel.groupby("symbol")], ignore_index=True)
    cs, _ = compute_cross_sectional_features(feat)
    acc2 = cs[(cs["symbol"] == "ACC2") & cs["elig_3cr"]].sort_values("date")
    assert not acc2.empty
    first_elig = acc2.iloc[0]
    assert np.isfinite(first_elig["dRS252_21"]), "Newcomer crossing 3Cr must NOT lose prior RS rank!"


def test_gate4_absent_lag_never_forward_filled():
    """A symbol missing on sess_idx - 21 due to suspension gap must get NaN dRS252_21, never stale RS."""
    base = _synth_symbol("CONT", n=320)
    halted = _synth_symbol("HALT", n=320, gap_slice=(270, 290))
    panel = pd.concat([base, halted], ignore_index=True)
    feat = pd.concat([compute_symbol_base_features(g) for _, g in panel.groupby("symbol")], ignore_index=True)
    cs, _ = compute_cross_sectional_features(feat)
    dates_sorted = sorted(base["date"].unique())
    # Bar 299 corresponds to sess_idx = 299 -> sess_idx - 21 = 278 (inside halt gap!)
    target_dt = dates_sorted[299]
    row = cs[(cs["symbol"] == "HALT") & (cs["date"] == target_dt)]
    assert len(row) == 1
    assert np.isnan(row["dRS252_21"].iloc[0]), "Absent lag date must remain NaN, never forward-filled"


def test_gate5_filter_first_dedup_no_cross_arm_suppression():
    """Earlier A01_RS_ACCEL firing without TO_EXP must NOT suppress A03_RS_ACCEL_TO firing 8 bars later."""
    # 12 background symbols spread cross-sectionally from drift=-0.001 to +0.005 so BURST climbs from ~42 to ~77 (<85)
    frames = [
        _synth_symbol(f"BG{i:02d}", n=350, drift=-0.001 + 0.00055 * i, accel_step=-0.001 + 0.00055 * i)
        for i in range(12)
    ]
    # BURST starts around rank ~38 (drift=0.0008), accelerates modestly at bar 275 -> A01 fires ~bar 304
    # while turnover expands 3x starting bar 312 -> TO_EXP >= 1.5 triggers shortly after (< 63 bars)!
    frames.append(
        _synth_symbol("BURST", n=350, drift=0.0008, accel_from=275, accel_step=0.0085, base_turn=5.0e7, turn_mult_from=312, turn_mult=3.0)
    )
    panel = pd.concat(frames, ignore_index=True)
    feat = pd.concat([compute_symbol_base_features(g) for _, g in panel.groupby("symbol")], ignore_index=True)
    cs, _ = compute_cross_sectional_features(feat)
    sigs = detect_arm_signals(cs, min_adt=3.0e7, cooldown_bars=63)
    a01 = sigs[(sigs["symbol"] == "BURST") & (sigs["strategy"] == "A01_RS_ACCEL")]
    a03 = sigs[(sigs["symbol"] == "BURST") & (sigs["strategy"] == "A03_RS_ACCEL_TO")]
    assert not a01.empty and not a03.empty
    assert a03["signal_date"].iloc[0] > a01["signal_date"].iloc[0]
    gap_bars = int(a03["sess_idx"].iloc[0] - a01["sess_idx"].iloc[0])
    assert gap_bars < 63, "A03 fired within A01's 63-bar cooldown and was NOT suppressed"


def test_gate6_strict_matched_control_no_fallback_no_self_match():
    """Matched control must leave unmatched stratum empty without relaxing month or stratum."""
    sig_df = pd.DataFrame({
        "symbol": ["S1", "S2"],
        "signal_date": pd.to_datetime(["2023-01-15", "2023-01-15"]),
        "rs252_q_3cr": [5.0, 1.0],
        "ret_63d": [0.20, 0.15],
        "ret_wo_63d": [0.20, 0.15],
    })
    # Only S1 (treated!) in stratum 5, and S3 in stratum 2 -> neither S1 nor S2 has a valid clean control!
    elig_df = pd.DataFrame({
        "symbol": ["S1", "S3"],
        "date": pd.to_datetime(["2023-01-16", "2023-01-16"]),
        "rs252_q_3cr": [5.0, 2.0],
        "ret_63d": [0.10, 0.05],
        "ret_wo_63d": [0.10, 0.05],
    })
    res = matched_control_spread(sig_df, elig_df, strata_col="rs252_q_3cr", horizon=63)
    assert res["matched_n"] == 0 and res["coverage_pct"] == 0.0


def test_gate7_production_rank_overlay_preserves_eligibility_and_missing_safe():
    """A04 and A05 rank overlays must return the EXACT same candidate set as production strategies
    while altering ordering only (and safely handling missing overlay columns)."""
    n = 300
    dates = pd.bdate_range("2022-01-03", periods=n)
    bench = pd.Series(np.linspace(1000.0, 1600.0, n), index=dates)
    cfg = BacktestConfig()

    uni_raw = {}
    for sym, drift, to_mult in [("AAA", 0.0020, 1.0), ("BBB", 0.0018, 3.0), ("CCC", 0.0016, 2.0)]:
        c = 100.0 * np.exp(drift * np.arange(n))
        uni_raw[sym] = pd.DataFrame({
            "symbol": sym,
            "date": dates,
            "series": "EQ",
            "open": c * 0.995,
            "high": c * 1.01,
            "low": c * 0.99,
            "close": c,
            "volume": (2.0e8 * to_mult) / c,
            "turnover": np.full(n, 2.0e8 * to_mult),
            "raw_open": c * 0.995,
            "raw_high": c * 1.01,
            "raw_low": c * 0.99,
            "raw_close": c,
            "price_adjustment_factor": np.ones(n),
        })
    # Add 10 downtrending background symbols so AAA/BBB/CCC have Minervini rs_rank >= 70 cross-sectionally
    for i in range(10):
        c = 100.0 * np.exp((-0.001 + 0.0001 * i) * np.arange(n))
        sym = f"LAG{i}"
        uni_raw[sym] = pd.DataFrame({
            "symbol": sym,
            "date": dates,
            "series": "EQ",
            "open": c * 0.995,
            "high": c * 1.01,
            "low": c * 0.99,
            "close": c,
            "volume": 2.0e8 / c,
            "turnover": np.full(n, 2.0e8),
            "raw_open": c * 0.995,
            "raw_high": c * 1.01,
            "raw_low": c * 0.99,
            "raw_close": c,
            "price_adjustment_factor": np.ones(n),
        })

    cs_snap = pd.DataFrame({
        "symbol": ["AAA", "BBB"],  # CCC intentionally missing!
        "dRS252_21": [-5.0, 25.0],
        "to_exp": [0.9, 2.5],
    })
    cs_by_date = {dates[-1]: cs_snap}

    tm_nat = TrendMomentumPITStrategy(config=cfg, benchmark=bench, use_regime=True)
    tm_ov = TrendMomentumRankOverlayStrategy(config=cfg, benchmark=bench, cs_by_date=cs_by_date)
    tm_uni = {s: tm_nat.compute_indicators(d, cfg) for s, d in uni_raw.items()}
    c_nat = tm_nat.select_entry_candidates(tm_uni, dates[-1], {}, cfg)
    c_ov = tm_ov.select_entry_candidates(tm_uni, dates[-1], {}, cfg)
    assert set(c_nat.index) == set(c_ov.index) == {"AAA", "BBB", "CCC"}, "Must preserve eligibility & missing CCC"
    assert c_nat.index[0] == "AAA" and c_ov.index[0] == "BBB"

    mn_nat = MinerviniStrategy(config=cfg, benchmark=bench, use_regime=True)
    mn_ov = MinerviniRankOverlayStrategy(config=cfg, benchmark=bench, cs_by_date=cs_by_date)
    mn_uni = {s: mn_nat.compute_indicators(d, cfg) for s, d in uni_raw.items()}
    m_nat = mn_nat.select_entry_candidates(mn_uni, dates[-1], {}, cfg)
    m_ov = mn_ov.select_entry_candidates(mn_uni, dates[-1], {}, cfg)
    assert set(m_nat.index) == set(m_ov.index) == {"AAA", "BBB", "CCC"}
    assert m_nat.index[0] == "AAA" and m_ov.index[0] == "BBB"


def test_gate8_subset_invariance_and_post_dedup_symbols():
    """A03_RS_ACCEL_TO must strictly subset A01_RS_ACCEL pre-dedup and post-dedup on symbol set."""
    panel = _build_panel()
    feat = pd.concat([compute_symbol_base_features(g) for _, g in panel.groupby("symbol")], ignore_index=True)
    cs, _ = compute_cross_sectional_features(feat)
    sigs = detect_arm_signals(cs, min_adt=3.0e7, cooldown_bars=63)
    s1 = set(sigs.loc[sigs["strategy"] == "A01_RS_ACCEL", "symbol"])
    s3 = set(sigs.loc[sigs["strategy"] == "A03_RS_ACCEL_TO", "symbol"])
    assert s3.issubset(s1)


def test_gate9_future_unverified_factor_does_not_alter_historical_eligibility():
    """An unverified corporate-action factor transition occurring AFTER bar t MUST NOT suppress
    signal eligibility at bar t; it only marks the forward outcome window invalid."""
    panel = _build_panel()
    feat_clean = pd.concat([compute_symbol_base_features(g) for _, g in panel.groupby("symbol")], ignore_index=True)
    cs_clean, _ = compute_cross_sectional_features(feat_clean)
    sig_clean = detect_arm_signals(cs_clean, min_adt=3.0e7, cooldown_bars=63)

    # Inject an unverified factor transition at bar 320 on ACC1 (well after bar ~295 signal)
    panel_dirty = panel.copy()
    dates = sorted(panel["date"].unique())
    t_future = dates[320]
    m_acc1_fut = (panel_dirty["symbol"] == "ACC1") & (panel_dirty["date"] >= t_future)
    panel_dirty.loc[m_acc1_fut, "price_adjustment_factor"] = 2.0

    feat_dirty = pd.concat([compute_symbol_base_features(g) for _, g in panel_dirty.groupby("symbol")], ignore_index=True)
    cs_dirty, _ = compute_cross_sectional_features(feat_dirty)
    sig_dirty = detect_arm_signals(cs_dirty, min_adt=3.0e7, cooldown_bars=63)

    # Every signal strictly before t_future must remain IDENTICAL!
    a = sig_clean[sig_clean["signal_date"] < t_future][["strategy", "symbol", "signal_date"]].reset_index(drop=True)
    b = sig_dirty[sig_dirty["signal_date"] < t_future][["strategy", "symbol", "signal_date"]].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)


def test_gate10_short_term_barriers_conservative_same_day_tie():
    """If both upside target and downside low touch on the EXACT same day k, barrier up_before_dn
    must conservatively evaluate to False (never optimistic intraday ordering)."""
    df = _synth_symbol("BARR", n=40)
    # Entry on bar 11 open (~100 * (1.001**11) * 0.995): make bar 12 an outside bar hitting BOTH +5% close and -5% low
    entry_est = df.loc[11, "open"] * 1.002
    df.loc[12, "low"] = entry_est * 0.94   # -6% < -5%
    df.loc[12, "close"] = entry_est * 1.06 # +6% > +5% on same day -> AMBIGUOUS tie!
    df.loc[12, "high"] = entry_est * 1.07
    out = attach_outcomes_to_panel(df, horizons=(5, 10, 20), slippage_pct=0.002, panel_end_date=df["date"].max())
    assert out.loc[10, "up5_20d"] == 1.0
    assert out.loc[10, "up5_dn5_20d"] == 0.0, "Same-day ambiguous barrier touch must conservatively fail!"

