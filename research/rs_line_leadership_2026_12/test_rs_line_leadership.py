"""TDD causal correctness, benchmark alignment, CA quarantine, and lead-time tests for Track 3."""
from __future__ import annotations

from pathlib import Path
import sys
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from research.rs_line_leadership_2026_12.features import (
    compute_benchmark_table,
    compute_symbol_rsline_features,
    extract_dedup_track3_signals,
)
from research.rs_line_leadership_2026_12.lead_time import (
    compute_lead_time_quality_for_symbol,
)


def _make_sym_and_bench(n_days: int = 360, seed: int = 7):
    rng = np.random.default_rng(seed)
    dts = pd.bdate_range("2023-01-02", periods=n_days)
    b_cls = pd.Series(1000.0 * np.cumprod(1.0 + rng.normal(0.0004, 0.006, n_days)), index=dts)
    bench_tbl = compute_benchmark_table(b_cls)

    cls = 100.0 * np.cumprod(1.0 + rng.normal(0.0005, 0.010, n_days))
    op = cls * 0.996
    hi = np.maximum(op, cls) * 1.008
    lo = np.minimum(op, cls) * 0.992
    vol = rng.uniform(100_000, 150_000, n_days)
    turn = vol * cls * 5.0  # comfortably > Rs 3 Cr & 10 Cr
    df = pd.DataFrame({
        "symbol": "RSEQ",
        "date": dts,
        "series": ["EQ"] * n_days,
        "open": op,
        "high": hi,
        "low": lo,
        "close": cls,
        "raw_close": cls,
        "volume": vol,
        "turnover": turn,
        "price_adjustment_factor": [1.0] * n_days,
        "share_action_verified": [True] * n_days,
    })
    return df, bench_tbl, dts


def test_causal_truncation_and_strict_prior_high_exclusion():
    df, bench_tbl, _ = _make_sym_and_bench(340, seed=11)
    # Force steady benchmark and flat-below-peak stock so ties do NOT fire, then RS-line lead fires cleanly.
    bench_tbl = bench_tbl.copy()
    bench_tbl["bench_close"] = 1000.0
    df["close"] = 100.0
    df["raw_close"] = 100.0
    df["open"] = 100.0
    df["high"] = 101.0
    df["low"] = 99.0

    # Put an old price peak of 120 at bar 100 while benchmark was 1000 -> rs_line peak = 0.120 at bar 100.
    df.loc[100, ["open", "high", "low", "close", "raw_close"]] = [120.0, 121.0, 119.0, 120.0, 120.0]

    # Case A: At bar 275 benchmark drops to 800, stock is 100 -> rs_line = 0.125 > 0.120, WHILE price 100 < 120!
    # So L01_RSLINE_LEAD=True, L02_SIMUL_BO=False, L00_PRICE_BO=False (proves RS-line high != price high).
    bench_tbl.loc[275, "bench_close"] = 800.0
    # Case B: Re-create rising stock L01B at 285 with positive day & positive 21d return (110/750 = 0.1467 > 0.125):
    for j in range(280, 286):
        bench_tbl.loc[j, "bench_close"] = 900.0 if j < 285 else 750.0
    df.loc[285, ["open", "high", "low", "close", "raw_close"]] = [108.0, 110.0, 107.0, 110.0, 110.0]

    full = compute_symbol_rsline_features(df, bench_tbl)
    trunc = compute_symbol_rsline_features(df.iloc[:286].copy(), bench_tbl)

    for col in (
        "rs_line", "prev_rs_line_high_252", "prev_price_high_252", "dist_52w_high_pct",
        "sig_l01_rsline_lead", "sig_l01b_rsline_lead_up", "sig_l02_simul_bo", "sig_l00_price_bo",
    ):
        assert np.allclose(
            full.loc[:285, col].astype(float), trunc.loc[:285, col].astype(float), equal_nan=True
        ), f"Future leak in {col}"

    assert bool(full.loc[274, "sig_l01_rsline_lead"]) is False
    assert bool(full.loc[275, "sig_l01_rsline_lead"]) is True
    assert bool(full.loc[275, "sig_l01b_rsline_lead_up"]) is False  # close[275]==100 not > prev_close
    assert bool(full.loc[275, "sig_l00_price_bo"]) is False
    assert bool(full.loc[285, "sig_l01_rsline_lead"]) is True
    assert bool(full.loc[285, "sig_l01b_rsline_lead_up"]) is True  # close 110 > prev_close 100 and ret_21 > 0
    assert bool(full.loc[285, "sig_l02_simul_bo"]) is False  # 110 < 120


def test_missing_benchmark_never_forward_fills_and_rejects_multisym():
    df, bench_tbl, _ = _make_sym_and_bench(300, seed=13)
    df2 = df.copy()
    df2["symbol"] = "OTHER"
    with pytest.raises(ValueError, match="single-symbol"):
        compute_symbol_rsline_features(pd.concat([df, df2], ignore_index=True), bench_tbl)

    # Drop benchmark row 270 -> NO silent ffill! rs_line at 270 MUST be NaN and base_elig False.
    bench_gap = bench_tbl[bench_tbl["sess_idx"] != 270].copy()
    out = compute_symbol_rsline_features(df, bench_gap)
    assert np.isnan(out.loc[270, "rs_line"])
    assert bool(out.loc[270, "base_elig"]) is False
    assert bool(out.loc[270, "sig_l01_rsline_lead"]) is False


def test_unverified_ca_quarantine_and_ipo_min_history():
    df, bench_tbl, _ = _make_sym_and_bench(310, seed=21)
    df["share_action_verified"] = "True"
    df.loc[260:, "price_adjustment_factor"] = 0.5
    df.loc[260, "share_action_verified"] = "False"
    df.loc[280, "close"] = df.loc[:279, "close"].max() * 1.15
    df.loc[280, "high"] = df.loc[280, "close"] * 1.01
    df.loc[280, "low"] = df.loc[280, "close"] * 0.99

    out = compute_symbol_rsline_features(df, bench_tbl)
    # Bars < 252 (hist_n < 253) are ineligible (IPO/warmup protection)
    assert not bool(out.loc[:251, "base_elig"].any())
    # Bar 280 is within 252 bars of unverified CA at 260 -> quarantined!
    assert bool(out.loc[280, "has_unverified_ca_252"]) is True
    assert bool(out.loc[280, "base_elig"]) is False
    assert bool(out.loc[280, "sig_l02_simul_bo"]) is False


def test_l00_l02_partition_and_exact_session_cooldown():
    df, bench_tbl, _ = _make_sym_and_bench(360, seed=5)
    bench_tbl = bench_tbl.copy()
    bench_tbl["bench_close"] = 1000.0
    df["close"] = 100.0
    df["raw_close"] = 100.0
    df["open"] = 100.0
    df["high"] = 101.0
    df["low"] = 99.0
    df.loc[100, ["open", "high", "low", "close", "raw_close"]] = [120.0, 121.0, 119.0, 120.0, 120.0]

    # Bar 270: Price breaks above 120 -> 130, while earlier bench spike made rs_line prev max huge? No, bench rises too ->
    # At bar 270 bench = 1500 so rs_line = 130/1500 = 0.0867 < 0.120 -> L00_PRICE_BO=True, L00_PRICE_BO_ONLY=True, L02=False!
    bench_tbl.loc[270, "bench_close"] = 1500.0
    df.loc[270, ["open", "high", "low", "close", "raw_close"]] = [129.0, 131.0, 128.0, 130.0, 130.0]
    # Bar 295 (< 40 sessions from 270): both price (150 > 130) & rs_line (0.15 > 0.12) high ->
    # L02 fires at 295 (independent cooldown from L00!) while L00 is suppressed by 40-bar cooldown.
    bench_tbl.loc[295, "bench_close"] = 1000.0
    df.loc[295, ["open", "high", "low", "close", "raw_close"]] = [149.0, 151.0, 148.0, 150.0, 150.0]

    feat = compute_symbol_rsline_features(df, bench_tbl)
    assert bool(feat.loc[270, "sig_l00_price_bo"]) is True
    assert bool(feat.loc[270, "sig_l00_price_bo_only"]) is True
    assert bool(feat.loc[270, "sig_l02_simul_bo"]) is False
    assert bool(feat.loc[295, "sig_l02_simul_bo"]) is True

    sigs = extract_dedup_track3_signals(
        feat, bench_tbl["date"], min_adt=3.0e7, cooldown_bars=40, start_date="2023-01-01", end_date="2026-10-30"
    )
    l00 = sigs[sigs["strategy"] == "L00_PRICE_BO"]
    l02 = sigs[sigs["strategy"] == "L02_SIMUL_BO"]
    assert pd.Timestamp(df.loc[270, "date"]) in set(l00["signal_date"])
    assert pd.Timestamp(df.loc[295, "date"]) not in set(l00["signal_date"])
    assert pd.Timestamp(df.loc[295, "date"]) in set(l02["signal_date"])


def test_lead_time_quality_includes_non_converters_and_separates_censoring():
    df, bench_tbl, dts = _make_sym_and_bench(420, seed=9)
    bench_tbl = bench_tbl.copy()
    bench_tbl["bench_close"] = 1000.0
    df["close"] = 100.0
    df["raw_close"] = 100.0
    df["open"] = 100.0
    df["high"] = 101.0
    df["low"] = 99.0
    df.loc[100, ["open", "high", "low", "close", "raw_close"]] = [120.0, 121.0, 119.0, 120.0, 120.0]

    # Signal 1 at bar 265: L01 fires cleanly (bench drops to 750), then converts to true breakout at bar 275 (10 sessions later).
    bench_tbl.loc[265, "bench_close"] = 750.0
    df.loc[266:274, ["open", "close", "raw_close", "high", "low"]] = [98.0, 98.0, 98.0, 99.0, 96.0]
    df.loc[275, ["open", "high", "low", "close", "raw_close"]] = [122.0, 124.0, 121.0, 123.0, 123.0]
    df.loc[276:345, ["open", "high", "low", "close", "raw_close"]] = [125.0, 126.0, 124.0, 125.0, 125.0]

    # Old peak of 140 at 280 so next L01 at bar 320 has ref=140 and NEVER converts inside window W=20 (genuine non-converter!)
    df.loc[280, ["open", "high", "low", "close", "raw_close"]] = [140.0, 141.0, 139.0, 140.0, 140.0]
    bench_tbl.loc[280, "bench_close"] = 1200.0
    bench_tbl.loc[320, "bench_close"] = 500.0  # L01 fires at 320 with close=125 < 140
    df.loc[321:350, ["open", "high", "low", "close", "raw_close"]] = [115.0, 116.0, 110.0, 115.0, 115.0]  # drops -8%, no BO

    # Signal 3 at bar 410 (only 9 bars left to 419): right-censored for W=20!
    bench_tbl.loc[410, "bench_close"] = 400.0

    feat = compute_symbol_rsline_features(df, bench_tbl)
    lt = compute_lead_time_quality_for_symbol(
        feat, arm="L01_RSLINE_LEAD", signal_bars=np.array([265, 320, 410]), windows=(20,)
    )
    assert len(lt) == 3
    by_bar = lt.set_index("sig_bar")
    assert by_bar.loc[265, "lt_status_20d"] == "WINDOW_COMPLETE"
    assert bool(by_bar.loc[265, "conv_brk_20d"]) is True
    assert int(by_bar.loc[265, "lead_days_brk_20d"]) == 10
    assert by_bar.loc[320, "lt_status_20d"] == "WINDOW_COMPLETE"
    assert bool(by_bar.loc[320, "conv_brk_20d"]) is False
    assert by_bar.loc[410, "lt_status_20d"] == "CENSORED_RIGHT"
    # Unconditional mature conversion rate across the 2 WINDOW_COMPLETE signals (265 converted, 320 did not) == 50%!
    mat = lt[lt["lt_status_20d"] == "WINDOW_COMPLETE"]
    assert np.isclose(mat["conv_brk_20d"].mean(), 0.50)


def _make_lead_time_frame(sessions: list[int], closes: list[float], prev_maxs: list[float],
                          unver_flags: list[bool] | None = None, series: list[str] | None = None) -> pd.DataFrame:
    dts = pd.bdate_range("2024-01-01", periods=max(sessions) + 2)
    n = len(sessions)
    return pd.DataFrame({
        "symbol": ["SYN"] * n,
        "date": [dts[s] for s in sessions],
        "sess_idx": sessions,
        "open": closes,
        "high": [c * 1.01 for c in closes],
        "low": [c * 0.99 for c in closes],
        "close": closes,
        "prev_price_high_252": prev_maxs,
        "is_price_high_252": [bool(c > pm) for c, pm in zip(closes, prev_maxs)],
        "series": series if series is not None else ["EQ"] * n,
        "unverified_ca_event": unver_flags if unver_flags is not None else [False] * n,
        "dist_52w_high_pct": [c / pm - 1.0 for c, pm in zip(closes, prev_maxs)],
        "rs_pct_252": [80.0] * n,
    })


def test_b1_missing_intermediate_session_before_and_without_conversion():
    # Exact reproduction: signal session 0, window W=5, stock sessions [0, 1, 3, 4, 5, 6] (missing session 2)
    df_conv = _make_lead_time_frame(
        sessions=[0, 1, 3, 4, 5, 6],
        closes=[100.0, 102.0, 115.0, 116.0, 117.0, 118.0],
        prev_maxs=[110.0] * 6,
    )
    lt_conv = compute_lead_time_quality_for_symbol(
        df_conv, arm="L01_RSLINE_LEAD", signal_bars=[0],
        exchange_dates=pd.bdate_range("2024-01-01", periods=8), windows=(5,),
    ).iloc[0]
    assert lt_conv["brk_status_5d"] == "GAP_MISSING_SESSION"
    assert lt_conv["econ_status_5d"] == "GAP_MISSING_SESSION"
    assert pd.isna(lt_conv["lead_days_brk_5d"])
    assert pd.isna(lt_conv["l01_entry_ret_5d"])

    # Missing intermediate session without conversion
    df_noconv = _make_lead_time_frame(
        sessions=[0, 1, 3, 4, 5, 6],
        closes=[100.0, 102.0, 103.0, 104.0, 105.0, 106.0],
        prev_maxs=[110.0] * 6,
    )
    lt_nc = compute_lead_time_quality_for_symbol(
        df_noconv, arm="L01_RSLINE_LEAD", signal_bars=[0],
        exchange_dates=pd.bdate_range("2024-01-01", periods=8), windows=(5,),
    ).iloc[0]
    assert lt_nc["brk_status_5d"] == "GAP_MISSING_SESSION"
    assert pd.isna(lt_nc["conv_brk_5d"])
    assert pd.isna(lt_nc["l01_entry_ret_5d"])


def test_b2_and_b5_conversion_before_unverified_ca_non_eq_or_right_censor():
    ex_dates = pd.bdate_range("2024-01-01", periods=8)
    # Exact B2 repro: sig=0, brk at session 2, unverified CA at session 3, valid endpoint at session 5
    df_ca = _make_lead_time_frame(
        sessions=[0, 1, 2, 3, 4, 5],
        closes=[100.0, 102.0, 112.0, 125.0, 125.0, 125.0],
        prev_maxs=[110.0] * 6,
        unver_flags=[False, False, False, True, False, False],
    )
    row = compute_lead_time_quality_for_symbol(
        df_ca, arm="L01_RSLINE_LEAD", signal_bars=[0], exchange_dates=ex_dates, windows=(5,),
    ).iloc[0]
    assert row["brk_status_5d"] == "WINDOW_COMPLETE"
    assert bool(row["conv_brk_5d"]) is True
    assert int(row["lead_days_brk_5d"]) == 2
    assert row["mae_pre_brk_status_5d"] == "WINDOW_COMPLETE"
    assert np.isfinite(row["mae_to_brk_5d"])
    assert row["econ_status_5d"] == "CENSORED_UNVERIFIED_CA"
    assert row["mae_win_status_5d"] == "CENSORED_UNVERIFIED_CA"
    assert row["wait_status_5d"] == "CENSORED_UNVERIFIED_CA"
    assert pd.isna(row["l01_entry_ret_5d"])
    assert pd.isna(row["mae_win_5d"])
    assert pd.isna(row["wait_brk_ret_5d"])
    assert pd.isna(row["l01_minus_wait_5d"])

    # B5: conversion followed by non-EQ transition
    df_neq = _make_lead_time_frame(
        sessions=[0, 1, 2, 3, 4, 5],
        closes=[100.0, 102.0, 112.0, 120.0, 120.0, 120.0],
        prev_maxs=[110.0] * 6,
        series=["EQ", "EQ", "EQ", "BE", "EQ", "EQ"],
    )
    r_neq = compute_lead_time_quality_for_symbol(
        df_neq, arm="L01_RSLINE_LEAD", signal_bars=[0], exchange_dates=ex_dates, windows=(5,),
    ).iloc[0]
    assert r_neq["brk_status_5d"] == "WINDOW_COMPLETE"
    assert int(r_neq["lead_days_brk_5d"]) == 2
    assert r_neq["econ_status_5d"] == "CENSORED_NON_EQ"
    assert pd.isna(r_neq["l01_entry_ret_5d"])

    # B5: conversion at session 2 followed by right-censoring before W=5
    df_rc = _make_lead_time_frame(
        sessions=[0, 1, 2, 3],
        closes=[100.0, 102.0, 112.0, 113.0],
        prev_maxs=[110.0] * 4,
    )
    r_rc = compute_lead_time_quality_for_symbol(
        df_rc, arm="L01_RSLINE_LEAD", signal_bars=[0], exchange_dates=ex_dates[:4], windows=(5,),
    ).iloc[0]
    assert r_rc["brk_status_5d"] == "WINDOW_COMPLETE"
    assert int(r_rc["lead_days_brk_5d"]) == 2
    assert r_rc["econ_status_5d"] == "CENSORED_RIGHT"
    assert pd.isna(r_rc["l01_entry_ret_5d"])


def test_b5_rolling_vs_fixed_ref_divergence_final_bar_and_denominators():
    from research.rs_line_leadership_2026_12.lead_time import summarize_lead_time_rows

    ex_dates = pd.bdate_range("2024-01-01", periods=8)
    # Signal 0: rolling prev_px_max drops to 105 on day 2 while fixed ref at sig=0 was 110.
    # Day 2 closes at 107 (>105 rolling BO, <=110 ref), then day 3 hits unverified CA -> ref stays unresolved!
    df_div = _make_lead_time_frame(
        sessions=[0, 1, 2, 3, 4, 5],
        closes=[100.0, 102.0, 107.0, 120.0, 120.0, 120.0],
        prev_maxs=[110.0, 110.0, 105.0, 105.0, 108.0, 108.0],
        unver_flags=[False, False, False, True, False, False],
    )
    r_div = compute_lead_time_quality_for_symbol(
        df_div, arm="L01_RSLINE_LEAD", signal_bars=[0], exchange_dates=ex_dates, windows=(5,),
    ).iloc[0]
    assert r_div["brk_status_5d"] == "WINDOW_COMPLETE"
    assert bool(r_div["conv_brk_5d"]) is True
    assert r_div["ref_status_5d"] == "CENSORED_UNVERIFIED_CA"
    assert pd.isna(r_div["conv_ref_5d"])
    assert pd.isna(r_div["lead_days_ref_5d"])
    assert r_div["econ_status_5d"] == "CENSORED_UNVERIFIED_CA"

    # Breakout on final window session (cur_g == W == 5): wait cannot enter before/at W -> WAIT_NO_ENTRY_FINAL_BAR & wait_ret = 0.0
    df_fin = _make_lead_time_frame(
        sessions=[0, 1, 2, 3, 4, 5],
        closes=[100.0, 102.0, 103.0, 104.0, 105.0, 115.0],
        prev_maxs=[110.0] * 6,
    )
    r_fin = compute_lead_time_quality_for_symbol(
        df_fin, arm="L01_RSLINE_LEAD", signal_bars=[0], exchange_dates=ex_dates, windows=(5,),
    ).iloc[0]
    assert r_fin["brk_status_5d"] == "WINDOW_COMPLETE"
    assert int(r_fin["lead_days_brk_5d"]) == 5
    assert r_fin["econ_status_5d"] == "WINDOW_COMPLETE"
    assert r_fin["wait_status_5d"] == "WAIT_NO_ENTRY_FINAL_BAR"
    assert np.isclose(r_fin["wait_brk_ret_5d"], 0.0)
    assert np.isfinite(r_fin["l01_entry_ret_5d"])
    assert np.isclose(r_fin["l01_minus_wait_5d"], r_fin["l01_entry_ret_5d"])

    # Separate denominators in aggregation: combine r_div (brk complete, econ censored) + r_fin (both complete)
    agg = summarize_lead_time_rows(pd.DataFrame([r_div, r_fin]), windows=(5,), tier_label="T").iloc[0]
    assert int(agg["brk_complete_n"]) == 2
    assert int(agg["econ_complete_n"]) == 1
    assert np.isclose(agg["conv_brk_rate_wc_pct"], 100.0)
    assert np.isclose(agg["l01_entry_ret_wc_pct"], r_fin["l01_entry_ret_5d"] * 100.0)


def test_b3_historical_session_consistency_stock_and_benchmark_gaps():
    df, bench_tbl, dts = _make_sym_and_bench(320, seed=41)
    # 1) Missing stock session at index 150 -> bars 270..319 span >251 exchange sessions across 251 sym rows!
    df_gap = df.drop(index=150).reset_index(drop=True)
    feat_gap = compute_symbol_rsline_features(df_gap, bench_tbl)
    # Row at date dts[275] has trailing 251 sym rows spanning back to dts[23] -> sess_diff = 252 != 251
    row_275 = feat_gap[feat_gap["date"] == dts[275]].iloc[0]
    assert bool(row_275["has_missing_sess_252"]) is True
    assert bool(row_275["base_elig"]) is False

    # 2) Missing benchmark session with authoritative calendar does NOT compress sess_idx!
    b_cls = pd.Series(bench_tbl["bench_close"].to_numpy(), index=bench_tbl["date"])
    b_missing = b_cls.drop(index=dts[200])
    btbl_auth = compute_benchmark_table(b_missing, exchange_dates=dts)
    assert len(btbl_auth) == len(dts)
    assert int(btbl_auth.loc[btbl_auth["date"] == dts[201], "sess_idx"].iloc[0]) == 201  # NOT compressed to 200!
    assert np.isnan(btbl_auth.loc[btbl_auth["date"] == dts[200], "bench_close"].iloc[0])

    feat_bm_gap = compute_symbol_rsline_features(df, btbl_auth)
    assert np.isnan(feat_bm_gap.loc[200, "rs_line"])
    assert bool(feat_bm_gap.loc[200, "base_elig"]) is False
    # Subsequent bar 255 has missing rs_line at 200 inside trailing 251 window -> prev_rs_line_high_252 NaN -> ineligible!
    assert np.isnan(feat_bm_gap.loc[255, "prev_rs_line_high_252"])
    assert bool(feat_bm_gap.loc[255, "base_elig"]) is False


def test_b4_overlay_formula_parity_ties_missing_and_budgets():
    from nse_quant_lab.config import BacktestConfig
    from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
    from research.eval_v2.overlay_parity import assert_overlay_candidate_parity
    from research.rs_line_leadership_2026_12.run_phase1_study import _TrendMomRSLineOverlay

    # 1) Exact formula check: 0.5 * rsl_high_10d + clip(rs_line_ratio - 1.0, -0.25, 0.25)
    df, bench_tbl, dts = _make_sym_and_bench(300, seed=17)
    bench_tbl = bench_tbl.copy()
    bench_tbl["bench_close"] = 1000.0
    df["close"] = 100.0
    df["raw_close"] = 100.0
    df["open"] = 100.0
    df["high"] = 101.0
    df["low"] = 99.0
    df.loc[100, ["open", "high", "low", "close", "raw_close"]] = [120.0, 121.0, 119.0, 120.0, 120.0]
    bench_tbl.loc[280, "bench_close"] = 800.0  # rs_line = 0.125 vs prev max 0.120 -> ratio = 0.125/0.120 = 1.041667
    feat = compute_symbol_rsline_features(df, bench_tbl)
    expected = 0.5 * 1.0 + (125.0 / 120.0 - 1.0)
    assert np.isclose(feat.loc[280, "rsline_overlay_score"], expected, atol=1e-9)

    # 2) Overlay candidate set identity, deterministic ties, missing feature handling, K=5/10/15 budgets
    cfg = BacktestConfig()
    b_series = pd.Series(1000.0 + np.arange(len(dts)) * 2.0, index=dts)  # uptrend > SMA200
    tm_nat = TrendMomentumPITStrategy(config=cfg, benchmark=b_series, use_regime=True)

    # Create 20 valid candidates, 2 with exact same mom_6m/overlay_score/turnover to test tie-breaking,
    # and 2 missing from rsl_map (simulating hist_n=235 qualifying in TM before RS_Line warmup=253).
    uni = {}
    rsl_map = {}
    dec_dt = pd.Timestamp(dts[270])
    base_cls = 100.0 * np.exp(np.linspace(0.0, 0.4, len(dts)))
    for k in range(20):
        sym = "AAA_TIE" if k == 0 else ("ZZZ_TIE" if k == 1 else f"SYM_{k:02d}")
        s_df = pd.DataFrame({
            "date": dts,
            "open": base_cls * 0.995,
            "high": base_cls * 1.01,
            "low": base_cls * 0.99,
            "close": base_cls * (1.0 + 0.001 * (0 if k < 2 else k)),
            "volume": np.full(len(dts), 500_000.0),
            "turnover": np.full(len(dts), 2.0e8),  # >= Rs 10 Cr
            "series": ["EQ"] * len(dts),
        })
        ind = tm_nat.compute_indicators(s_df, cfg)
        uni[sym] = ind
        if k < 18:
            rsl_map[(sym, dec_dt)] = 0.50 if k < 2 else 0.10 + 0.02 * k

    tm_ov = _TrendMomRSLineOverlay(config=cfg, benchmark=b_series, rsl_map=rsl_map)
    nc = tm_nat.select_entry_candidates(uni, dec_dt, {}, cfg)
    oc = tm_ov.select_entry_candidates(uni, dec_dt, {}, cfg)
    assert_overlay_candidate_parity(nc, oc, dec_dt, label="TEST_PARITY")
    assert len(oc) == 20
    # Missing-score symbols still appear cleanly in oc and deterministic tie puts AAA_TIE before ZZZ_TIE
    oc_list = list(oc.index)
    assert oc_list.index("AAA_TIE") < oc_list.index("ZZZ_TIE")
    assert len(oc.iloc[:5]) == 5 and len(oc.iloc[:10]) == 10 and len(oc.iloc[:15]) == 15


def test_p01_track3_weekly_selection_ignores_future_exec_ok():
    from research.rs_line_leadership_2026_12.run_phase1_study import _run_equal_budget_weekly

    fri = pd.Timestamp("2024-06-07")
    elig_causal = pd.DataFrame({
        "symbol": ["TOP_FAIL", "NEXT_OK", "THIRD_OK"],
        "date": [fri, fri, fri],
        "sess_idx": [500, 500, 500],
        "ret_252": [0.95, 0.70, 0.40],
        "ret_21": [0.20, 0.15, 0.10],
        "sma200": [90.0, 90.0, 90.0],
        "close": [100.0, 100.0, 100.0],
        "adt50m": [5e7, 5e7, 5e7],
    })
    sigs = pd.DataFrame({
        "strategy": ["L01_RSLINE_LEAD"] * 3,
        "symbol": ["TOP_FAIL", "NEXT_OK", "THIRD_OK"],
        "sess_idx": [500, 500, 500],
        "rs_line_ratio": [1.05, 1.03, 1.01],
    })
    out_fail = pd.DataFrame({
        "symbol": ["TOP_FAIL", "NEXT_OK", "THIRD_OK"],
        "date": [fri, fri, fri],
        "exec_ok": [False, True, True],
        "entry_reject_reason": ["MISSING_NEXT_EXCHANGE_BAR", "OK", "OK"],
        "ret_last_close_20d": [np.nan, 0.10, 0.20],
        "ret_write_off_20d": [np.nan, 0.10, 0.20],
        "ret_last_close_60d": [np.nan, 0.15, 0.25],
        "ret_write_off_60d": [np.nan, 0.15, 0.25],
        "ret_last_close_252d": [np.nan, 0.30, 0.50],
        "ret_write_off_252d": [np.nan, 0.30, 0.50],
        "touch_2x_252d": [np.nan, 0.0, 0.0],
        "mae_60d": [np.nan, -0.04, -0.02],
    })
    out_ok = out_fail.copy()
    out_ok.loc[0, ["exec_ok", "entry_reject_reason", "ret_write_off_252d"]] = [True, "OK", 0.90]

    sum_f, picks_f = _run_equal_budget_weekly(elig_causal, out_fail, sigs, "T", k=2)
    sum_o, picks_o = _run_equal_budget_weekly(elig_causal, out_ok, sigs, "T", k=2)
    for sel in ("L01_RSLINE_LEAD", "CTRL_STATIC_RS252"):
        pf = picks_f[picks_f["selector"] == sel].sort_values("intended_rank")
        po = picks_o[picks_o["selector"] == sel].sort_values("intended_rank")
        assert pf["symbol"].tolist() == ["TOP_FAIL", "NEXT_OK"]
        assert pf["symbol"].tolist() == po["symbol"].tolist()
    row_l01 = sum_f[sum_f["selector"] == "L01_RSLINE_LEAD"].iloc[0]
    assert int(row_l01["intended_picks_n"]) == 2 and int(row_l01["filled_picks_n"]) == 1 and int(row_l01["failed_exec_n"]) == 1


