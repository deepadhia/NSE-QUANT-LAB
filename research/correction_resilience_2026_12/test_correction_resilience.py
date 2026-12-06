"""Mandatory causal & integrity correctness tests (§11) for Track 1 Correction Resilience."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

STUDY_DIR = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("cr_features", STUDY_DIR / "features.py")
assert _spec is not None and _spec.loader is not None
_cr_feat = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_cr_feat)

compute_causal_benchmark_correction_state = _cr_feat.compute_causal_benchmark_correction_state
compute_symbol_correction_features = _cr_feat.compute_symbol_correction_features
extract_dedup_track1_signals = _cr_feat.extract_dedup_track1_signals


def _make_corr_synthetic(
    n_pre: int = 270,
    n_corr: int = 35,
    n_post: int = 20,
    stock_corr_alpha: float = 0.008,
    split_at: int | None = None,
) -> tuple[pd.Series, pd.DataFrame, pd.Timestamp]:
    total = n_pre + n_corr + n_post
    dates = pd.bdate_range("2023-01-02", periods=total)

    # Benchmark: steady +0.10%/d up, then alternating drawdown reaching -11%, then bounce off low
    b_vals = np.zeros(total, dtype=float)
    b = 10000.0
    for i in range(n_pre):
        b *= 1.0010
        b_vals[i] = b
    for j in range(n_corr):
        idx = n_pre + j
        if j < 22:
            step = -0.011 if j % 2 == 0 else +0.002
        else:
            step = +0.006 if j % 3 != 1 else -0.004
        b *= (1.0 + step)
        b_vals[idx] = b
    for k in range(n_post):
        idx = n_pre + n_corr + k
        b *= 1.005
        b_vals[idx] = b

    bench = pd.Series(b_vals, index=dates, name="close")

    # Stock: tracks benchmark + steady alpha during correction + strong bounce after day 20 of correction
    s_vals = np.zeros(total, dtype=float)
    s = 200.0
    for i in range(total):
        b_ret = (b_vals[i] / b_vals[i - 1] - 1.0) if i > 0 else 0.0
        if i < n_pre:
            s *= (1.0 + b_ret + 0.0005)
        elif i < n_pre + n_corr:
            j = i - n_pre
            extra = stock_corr_alpha if j < 22 else 0.012
            s *= (1.0 + b_ret + extra)
        else:
            s *= (1.0 + b_ret - 0.003)
        s_vals[i] = s

    af = np.ones(total, dtype=float)
    sav = np.ones(total, dtype=bool)
    raw_c = s_vals.copy()
    if split_at is not None and 0 < split_at < total:
        # 2:1 split at split_at -> pre-split raw prices 2x, adjusted prices smooth
        raw_c[:split_at] *= 2.0
        af[:split_at] = 0.5

    stock_df = pd.DataFrame({
        "symbol": "TEST_RESIL",
        "series": "EQ",
        "date": dates,
        "open": s_vals * 0.998,
        "high": s_vals * 1.008,
        "low": s_vals * 0.992,
        "close": s_vals,
        "raw_close": raw_c,
        "volume": np.full(total, 5.0e5),
        "turnover": np.full(total, 1.0e8),  # Rs 10 Cr >= 3 Cr
        "price_adjustment_factor": af,
        "share_action_verified": sav,
    })
    return bench, stock_df, pd.Timestamp(dates[n_pre + n_corr - 2])


def test_causal_truncation_and_no_future_endpoint_leak() -> None:
    bench, df, cut_dt = _make_corr_synthetic()
    b_full = compute_causal_benchmark_correction_state(bench)
    f_full = compute_symbol_correction_features(df, b_full)

    # Perturb future benchmark & stock catastrophically AFTER cut_dt (crash OR instant recovery)
    bench_pert = bench.copy()
    bench_pert.loc[bench_pert.index > cut_dt] *= 0.65
    df_pert = df.copy()
    df_pert.loc[df_pert["date"] > cut_dt, "close"] *= 2.0
    b_pert = compute_causal_benchmark_correction_state(bench_pert)
    f_pert = compute_symbol_correction_features(df_pert, b_pert)

    # Truncated exactly at cut_dt
    b_trunc = compute_causal_benchmark_correction_state(bench.loc[:cut_dt])
    f_trunc = compute_symbol_correction_features(df[df["date"] <= cut_dt].copy(), b_trunc)

    cols = [
        "corr_active", "ep_id", "obs_corr_n", "obs_dn_n",
        "resil_all", "resil_dn", "cum_excess_corr", "cum_excess_dn",
        "obs_recov_from_low", "bars_since_obs_low", "not_recovered_flag",
        "sig_r01_resil_all", "sig_r02_resil_dn", "sig_r03_recov",
    ]
    sub_full = f_full[f_full["date"] <= cut_dt].reset_index(drop=True)
    sub_pert = f_pert[f_pert["date"] <= cut_dt].reset_index(drop=True)
    sub_trunc = f_trunc.reset_index(drop=True)
    for c in cols:
        pd.testing.assert_series_equal(sub_full[c], sub_pert[c], check_exact=True)
        pd.testing.assert_series_equal(sub_full[c], sub_trunc[c], check_exact=True)


def test_missing_observations_no_forward_fill_and_session_alignment() -> None:
    bench, df, _ = _make_corr_synthetic()
    b_state = compute_causal_benchmark_correction_state(bench)

    # Drop 2 consecutive bars inside the correction window
    drop_idx = [282, 283]
    dropped_dates = df.loc[drop_idx, "date"].tolist()
    df_gap = df.drop(index=drop_idx).reset_index(drop=True)
    feat_gap = compute_symbol_correction_features(df_gap, b_state)

    # Missing dates must remain absent (never forward-filled)
    assert not set(dropped_dates).intersection(set(feat_gap["date"]))
    # First bar right after gap (284 in original -> now after 281) must have NaN stock_ret (non-adjacent session!)
    resumption_date = df.loc[284, "date"]
    r_row = feat_gap.loc[feat_gap["date"] == resumption_date].iloc[0]
    assert np.isnan(r_row["stock_ret"])


def test_null_safe_unverified_factor_quarantine() -> None:
    bench, df, cut_dt = _make_corr_synthetic(split_at=280)
    b_state = compute_causal_benchmark_correction_state(bench)

    # Verified split stays clean
    f_ver = compute_symbol_correction_features(df, b_state)
    row_v = f_ver.loc[f_ver["date"] == cut_dt].iloc[0]
    assert bool(row_v["has_unverified_factor_252d"]) is False
    assert bool(row_v["sig_r01_resil_all"]) is True

    # Null/NaN share_action_verified at split_at must fail safe (quarantined!)
    df_nan = df.copy()
    df_nan["share_action_verified"] = df_nan["share_action_verified"].astype(object)
    df_nan.loc[280, "share_action_verified"] = None
    f_nan = compute_symbol_correction_features(df_nan, b_state)
    row_n = f_nan.loc[f_nan["date"] == cut_dt].iloc[0]
    assert bool(row_n["has_unverified_factor_252d"]) is True
    assert bool(row_n["sig_r01_resil_all"]) is False

    # Future unverified split AFTER cut_dt must NOT taint cut_dt
    df_fut = df.copy()
    fut_idx = int(df_fut.index[df_fut["date"] == cut_dt][0]) + 4
    df_fut.loc[fut_idx:, "price_adjustment_factor"] = 0.25
    df_fut.loc[fut_idx, "share_action_verified"] = False
    f_fut = compute_symbol_correction_features(df_fut, b_state)
    assert bool(f_fut.loc[f_fut["date"] == cut_dt, "has_unverified_factor_252d"].iloc[0]) is False


def test_resilience_requires_adequate_session_count_and_recovers_causally() -> None:
    bench, df_good, cut_dt = _make_corr_synthetic(stock_corr_alpha=0.008)
    b_state = compute_causal_benchmark_correction_state(bench)
    f_good = compute_symbol_correction_features(df_good, b_state)

    # Early bars of episode (obs_corr_n < 15 or obs_dn_n < 7) must NEVER trigger R01/R02
    early = f_good[f_good["corr_active"] & ((f_good["obs_corr_n"] < 15) | (f_good["obs_dn_n"] < 7))]
    assert len(early) > 0
    assert not bool(early["sig_r01_resil_all"].any())
    assert not bool(early["sig_r02_resil_dn"].any())

    # Weak/lagging stock fails resilience
    _, df_weak, _ = _make_corr_synthetic(stock_corr_alpha=-0.010)
    f_weak = compute_symbol_correction_features(df_weak, b_state)
    assert not bool(f_weak["sig_r01_resil_all"].any())
    assert not bool(f_weak["sig_r02_resil_dn"].any())

    # Deterministic repeated execution + deduplication subset check
    d1 = extract_dedup_track1_signals(f_good, bench.index, min_adt=3.0e7, cooldown_bars=40)
    d2 = extract_dedup_track1_signals(f_good, bench.index, min_adt=3.0e7, cooldown_bars=40)
    pd.testing.assert_frame_equal(d1, d2)
    assert set(d1["strategy"]).issubset({"R01_CORR_RESIL_ALL", "R02_CORR_RESIL_DOWN", "R03_CAUSAL_RECOV_TURN"})


def test_universe_membership_invariance_and_tier_subset() -> None:
    bench, df_a, _ = _make_corr_synthetic(stock_corr_alpha=0.008)
    _, df_b, _ = _make_corr_synthetic(stock_corr_alpha=0.007)
    df_b["symbol"] = "NEW_LISTING"
    df_b = df_b.iloc[150:].copy()  # joins universe mid-way with 5 Cr turnover
    df_b["turnover"] = 5.0e7

    b_state = compute_causal_benchmark_correction_state(bench)
    f_a = compute_symbol_correction_features(df_a, b_state)
    f_b = compute_symbol_correction_features(df_b, b_state)
    panel = pd.concat([f_a, f_b], ignore_index=True)

    # Adding NEW_LISTING never alters TEST_RESIL features or signals
    sig_only_a = extract_dedup_track1_signals(f_a, bench.index, min_adt=1.0e8, cooldown_bars=40)
    sig_panel_10cr = extract_dedup_track1_signals(panel, bench.index, min_adt=1.0e8, cooldown_bars=40)
    pd.testing.assert_frame_equal(sig_only_a, sig_panel_10cr[sig_panel_10cr["symbol"] == "TEST_RESIL"].reset_index(drop=True))

    # Strict liquidity subset invariance: >=10 Cr symbols must subset >=3 Cr symbols per arm
    sig_3cr = extract_dedup_track1_signals(panel, bench.index, min_adt=3.0e7, cooldown_bars=40)
    for arm in sig_panel_10cr["strategy"].unique():
        s10 = set(sig_panel_10cr.loc[sig_panel_10cr["strategy"] == arm, "symbol"])
        s3 = set(sig_3cr.loc[sig_3cr["strategy"] == arm, "symbol"])
        assert s10.issubset(s3)


def test_cooldown_uses_exact_benchmark_exchange_sessions() -> None:
    b_dates = pd.bdate_range("2024-01-01", periods=90)
    # Build minimal feature table where stock skips 5 sessions between t=0 and t=40
    # while benchmark sess_idx advances by exactly 1 per date.
    keep_rows = [0, 39, 40, 80]
    sub_dates = [b_dates[idx] for idx in keep_rows]
    n = len(sub_dates)
    panel = pd.DataFrame({
        "symbol": ["GAP_SYM"] * n,
        "date": sub_dates,
        "close": [100.0] * n,
        "raw_close": [100.0] * n,
        "adt50m": [1.0e8] * n,
        "ret_21": [0.05] * n,
        "ret_63": [0.10] * n,
        "ret_252": [0.20] * n,
        "vol_63": [0.25] * n,
        "beta_252": [1.0] * n,
        "ep_id": [3] * n,
        "obs_corr_n": [20] * n,
        "obs_dn_n": [10] * n,
        "resil_all": [0.70] * n,
        "resil_dn": [0.70] * n,
        "cum_excess_corr": [0.05] * n,
        "cum_excess_dn": [0.04] * n,
        "obs_recov_from_low": [0.12] * n,
        "bars_since_obs_low": [6.0] * n,
        "recovered_to_pre_high": [False] * n,
        "not_recovered_flag": [True] * n,
        "regime_on": [False] * n,
        "base_elig": [True] * n,
        "sig_r01_resil_all": [True] * n,
        "sig_r02_resil_dn": [False] * n,
        "sig_r03_recov": [False] * n,
    })

    # Drop dates [0, 39, 40] gap check: benchmark index 0 vs 39 (gap 39 -> suppressed),
    # benchmark index 0 vs 40 (gap 40 -> accepted even though stock row count is only 2 rows!).
    # Remove intermediate stock bars in [1..38] so stock row count between idx 0 and 40 is 2, not 40.
    sig = extract_dedup_track1_signals(panel, pd.Series(b_dates), min_adt=3.0e7, cooldown_bars=40)
    r01 = sig[sig["strategy"] == "R01_CORR_RESIL_ALL"].sort_values("signal_date").reset_index(drop=True)
    assert list(r01["sess_idx"]) == [0, 40, 80]
    assert int(r01["sess_idx"].diff().dropna().min()) == 40
