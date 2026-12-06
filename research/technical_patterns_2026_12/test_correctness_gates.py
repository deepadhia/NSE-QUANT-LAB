"""TDD Mandatory Correctness Gates for Phase 1A Causal Pattern Research."""
from __future__ import annotations

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from causal_pivots import detect_causal_pivots, resample_completed_weeks
from pattern_detectors import (
    detect_breakout_52wh,
    detect_vcp_breakouts,
    detect_triangle_breakouts,
    detect_ihns_breakouts,
    compute_causal_rs_rank,
)
from universe_and_outcomes import (
    compute_forward_outcomes,
    deduplicate_signals,
    filter_eligible_bars,
)


def _make_vcp_ohlcv(n: int = 180) -> pd.DataFrame:
    """Deterministic uptrend -> 2-wave contracting VCP -> breakout on bar 155 -> post-breakout rally."""
    dates = pd.date_range("2022-01-03", periods=n, freq="B")
    close = np.full(n, 100.0)
    # 0..69: steady uptrend from 70 to 120
    close[:70] = np.linspace(70.0, 120.0, 70)
    # Wave 1 peak H1 at 70 (120) -> trough L1 at 82 (96, -20%) -> bounce H2 at 95 (119)
    close[70:83] = np.linspace(120.0, 96.0, 13)
    close[83:96] = np.linspace(96.0, 119.0, 13)
    # Wave 2 shallower: L2 at 107 (110, -7.6%) -> bounce H3 at 119 (118.5)
    close[96:108] = np.linspace(119.0, 110.0, 12)
    close[108:120] = np.linspace(110.0, 118.5, 12)
    # Wave 3 tight: L3 at 130 (115.0, -3.0%) -> tight coil 131..154 around 117..118.5
    close[120:131] = np.linspace(118.5, 115.0, 11)
    close[131:155] = np.linspace(115.2, 118.0, 24)
    # Bar 155: sharp breakout above 120.0 to 125.0 on 3x volume, followed by rally
    close[155:] = np.linspace(125.0, 240.0, n - 155)

    high = close * 1.01
    low = close * 0.99
    high[70] = 120.5
    low[82] = 95.5
    high[95] = 119.5
    low[107] = 109.5
    high[119] = 119.0
    low[130] = 114.8
    high[155] = 126.0

    vol = np.full(n, 500_000.0)
    vol[131:155] = 200_000.0  # volume dry-up
    vol[155] = 1_800_000.0    # breakout volume surge

    return pd.DataFrame({
        "symbol": "SYN_VCP",
        "date": dates,
        "series": "EQ",
        "open": close * 0.998,
        "high": high,
        "low": low,
        "close": close,
        "volume": vol,
        "turnover": close * vol,
        "raw_open": close * 0.998,
        "raw_high": high,
        "raw_low": low,
        "raw_close": close,
        "price_adjustment_factor": np.ones(n),
    })


def test_gate1_pivot_confirmation_delay_and_outside_bar_separation():
    """Pivot at bar c with right_bars=5 must remain invisible on c..c+4 and confirm strictly at c+5;
    outside bars must never collapse to zero-duration legs."""
    dates = pd.date_range("2023-01-02", periods=25, freq="B")
    high = np.full(25, 102.0)
    low = np.full(25, 98.0)
    # Bar 8 is outside bar (highest high AND lowest low)
    high[8] = 120.0
    low[8] = 80.0
    df = pd.DataFrame({"date": dates, "high": high, "low": low, "close": np.full(25, 100.0), "volume": 1e5})

    piv_at_12 = detect_causal_pivots(df.iloc[:13], left_bars=5, right_bars=5)  # up to bar 12 (< 8+5=13)
    assert piv_at_12.empty, "Pivot at bar 8 must NOT be visible before bar 13 (8 + right_bars=5)"

    piv_at_13 = detect_causal_pivots(df.iloc[:14], left_bars=5, right_bars=5)  # includes bar 13
    assert set(piv_at_13["kind"]) == {"high", "low"}
    assert (piv_at_13["pivot_idx"] == 8).all()
    assert (piv_at_13["confirm_idx"] == 13).all()


def test_gate2_and_gate3_prefix_invariance_and_future_perturbation():
    """Every detector must produce byte-identical outputs on [:T] regardless of adding or spiking future candles [T+1:]."""
    df = _make_vcp_ohlcv(210)
    cutoff = 160

    df_prefix = df.iloc[:cutoff].copy()
    df_spiked = df.copy()
    df_spiked.loc[cutoff:, ["open", "high", "low", "close"]] *= 10.0  # extreme future shock
    df_crashed = df.copy()
    df_crashed.loc[cutoff:, ["open", "high", "low", "close"]] *= 0.1

    for fn in (detect_breakout_52wh, detect_vcp_breakouts, detect_triangle_breakouts, detect_ihns_breakouts):
        out_full = fn(df)
        out_pref = fn(df_prefix)
        out_spik = fn(df_spiked)
        out_crsh = fn(df_crashed)

        # Restrict full/spiked/crashed outputs to signals dated < cutoff
        sub_full = out_full[out_full["signal_date"] <= df["date"].iloc[cutoff - 1]].reset_index(drop=True)
        sub_spik = out_spik[out_spik["signal_date"] <= df["date"].iloc[cutoff - 1]].reset_index(drop=True)
        sub_crsh = out_crsh[out_crsh["signal_date"] <= df["date"].iloc[cutoff - 1]].reset_index(drop=True)

        pd.testing.assert_frame_equal(out_pref.reset_index(drop=True), sub_full)
        pd.testing.assert_frame_equal(out_pref.reset_index(drop=True), sub_spik)
        pd.testing.assert_frame_equal(out_pref.reset_index(drop=True), sub_crsh)


def test_gate4_no_same_bar_execution_and_timestamp_ordering():
    """All emitted signals must preserve formation_date < confirmed_date <= signal_date < exec_date."""
    df = _make_vcp_ohlcv(190)
    vcp = detect_vcp_breakouts(df)
    assert not vcp.empty, "Expected synthetic VCP breakout around bar 155"
    row = vcp.iloc[0]
    assert row["formation_start"] < row["pivot_confirmed_date"] <= row["signal_date"]
    outcomes = compute_forward_outcomes(df, vcp, cooldown_bars=63)
    assert len(outcomes) == 1
    assert outcomes.iloc[0]["exec_date"] > outcomes.iloc[0]["signal_date"]


def test_gate5_weekly_aggregation_no_incomplete_week_leakage():
    """A mid-week Wednesday scan must never incorporate Thursday/Friday bars into the weekly series."""
    dates = pd.date_range("2024-01-01", periods=15, freq="B")  # Mon Jan 1 .. Fri Jan 19
    df = pd.DataFrame({
        "date": dates,
        "open": np.full(15, 100.0),
        "high": np.full(15, 105.0),
        "low": np.full(15, 95.0),
        "close": np.full(15, 102.0),
        "volume": np.full(15, 1000.0),
    })
    # Perturb Thu Jan 11 and Fri Jan 12 dramatically
    df_pert = df.copy()
    df_pert.loc[8:9, "high"] = 500.0
    df_pert.loc[8:9, "close"] = 450.0

    wed = pd.Timestamp("2024-01-10")
    wk_base = resample_completed_weeks(df, asof_date=wed)
    wk_pert = resample_completed_weeks(df_pert, asof_date=wed)
    pd.testing.assert_frame_equal(wk_base, wk_pert)
    assert wk_base["week_end"].max() <= pd.Timestamp("2024-01-05")  # only prior completed week!


def test_gate6_and_gate7_no_zero_duration_legs_and_deduplication():
    """Outside bars must not create zero-duration pattern legs; signals within cooldown_bars collapse to first trigger."""
    df = _make_vcp_ohlcv(220)
    # Add an outside bar mid-coil
    df.loc[145, "high"] = 119.2
    df.loc[145, "low"] = 113.0
    vcp = detect_vcp_breakouts(df)
    if not vcp.empty:
        assert (vcp["base_duration_days"] > 0).all()

    # Duplicate trigger rows 5 bars apart must deduplicate within 63-bar cooldown
    sig_dup = pd.DataFrame([
        {"symbol": "SYN_VCP", "signal_date": df["date"].iloc[155], "strategy": "VCP"},
        {"symbol": "SYN_VCP", "signal_date": df["date"].iloc[160], "strategy": "VCP"},
        {"symbol": "SYN_VCP", "signal_date": df["date"].iloc[165], "strategy": "VCP"},
    ])
    dedup = deduplicate_signals(sig_dup, date_index=df["date"], cooldown_bars=63)
    assert len(dedup) == 1
    assert dedup.iloc[0]["signal_date"] == df["date"].iloc[155]


def test_gate8_split_adjusted_signals_vs_nominal_eligibility():
    """A 10:1 split (raw_close drops from 50 to 5, below Rs 10 nominal floor, while adjusted close stays 50)
    must NOT trigger false breakout AND post-split eligibility must enforce raw_close >= 10."""
    df = _make_vcp_ohlcv(180)
    # Apply 20:1 nominal split at bar 160 so nominal raw_close stays Rs 4-7 (< Rs 10) while adjusted close stays 130-240
    df.loc[:159, "raw_close"] = df.loc[:159, "close"] * 10.0
    df.loc[160:, "raw_close"] = df.loc[160:, "close"] * 0.03
    df["price_adjustment_factor"] = np.where(df.index < 160, 0.1, 1.0)

    elig = filter_eligible_bars(df, min_adt=1e7, min_price=10.0, min_history=50)
    assert not elig.iloc[160:].any(), "Nominal price < Rs 10 post-split must be excluded by eligibility filter"
    assert elig.iloc[155], "Pre-split nominal price >= Rs 10 and sufficient ADT must be eligible"

    # Also verify a synthetic 2:1 split inside clean adjusted bars does not trigger a false 52WH breakout:
    n_s = 270
    dts_s = pd.date_range("2022-01-03", periods=n_s, freq="B")
    adj_px = np.full(n_s, 100.0)
    df_split = pd.DataFrame({
        "symbol": "SPLIT_SAFE", "date": dts_s, "series": "EQ",
        "open": adj_px, "high": adj_px * 1.01, "low": adj_px * 0.99, "close": adj_px,
        "raw_close": np.where(np.arange(n_s) < 260, 200.0, 100.0),
        "volume": np.where(np.arange(n_s) < 260, 5e5, 1e6),
        "turnover": np.full(n_s, 1e8),
    })
    assert detect_breakout_52wh(df_split).empty


def test_gate11_positive_triangle_and_ihns_breakout_detection():
    """Verify causal Triangle and Inverse H&S detectors actually fire cleanly on canonical patterns."""
    # 1) Canonical Ascending Triangle: H1=120@15, L1=95@27, H2=119.5@40, L2=106@53, breakout @ 68
    n_t = 90
    dts_t = pd.date_range("2023-01-02", periods=n_t, freq="B")
    cl_t = np.full(n_t, 112.0)
    cl_t[:16] = np.linspace(90.0, 120.0, 16)
    cl_t[16:28] = np.linspace(120.0, 95.0, 12)
    cl_t[28:41] = np.linspace(95.0, 119.5, 13)
    cl_t[41:54] = np.linspace(119.5, 106.0, 13)
    cl_t[54:68] = np.linspace(106.0, 117.5, 14)
    cl_t[68:] = np.linspace(123.0, 140.0, n_t - 68)
    df_t = pd.DataFrame({
        "symbol": "SYN_TRNG", "date": dts_t, "open": cl_t, "high": cl_t + 1.0,
        "low": cl_t - 1.0, "close": cl_t, "volume": np.full(n_t, 1e5),
    })
    res_t = detect_triangle_breakouts(df_t, left_bars=4, right_bars=4)
    assert not res_t.empty, "Expected Triangle breakout on canonical Ascending Triangle"
    assert res_t.iloc[0]["pattern_subtype"] == "ASCENDING"
    assert res_t.iloc[0]["pivot_confirmed_date"] <= res_t.iloc[0]["signal_date"]

    # 2) Canonical Inverse H&S: A=92@15, B=110@26, C=80@38, D=110@50, E=93@62, breakout @ 76
    n_h = 95
    dts_h = pd.date_range("2023-01-02", periods=n_h, freq="B")
    cl_h = np.full(n_h, 100.0)
    cl_h[:16] = np.linspace(115.0, 92.0, 16)
    cl_h[16:27] = np.linspace(92.0, 110.0, 11)
    cl_h[27:39] = np.linspace(110.0, 80.0, 12)
    cl_h[39:51] = np.linspace(80.0, 110.0, 12)
    cl_h[51:63] = np.linspace(110.0, 93.0, 12)
    cl_h[63:76] = np.linspace(93.0, 108.0, 13)
    cl_h[76:] = np.linspace(114.0, 135.0, n_h - 76)
    df_h = pd.DataFrame({
        "symbol": "SYN_IHNS", "date": dts_h, "open": cl_h, "high": cl_h + 1.0,
        "low": cl_h - 1.0, "close": cl_h, "volume": np.full(n_h, 1e5),
    })
    res_h = detect_ihns_breakouts(df_h, left_bars=4, right_bars=4)
    assert not res_h.empty, "Expected IH&S neckline breakout on canonical Inverse Head & Shoulders"
    assert res_h.iloc[0]["pivot_confirmed_date"] <= res_h.iloc[0]["signal_date"]


def test_gate9_cross_sectional_rs_historically_eligible_only():
    """Adding future-listed or ineligible (BE / illiquid) symbols must NEVER alter eligible stocks' RS percentiles."""
    dates = pd.date_range("2024-01-02", periods=260, freq="B")
    rows = []
    for sym, drift, series, liq in [
        ("AAA", 0.002, "EQ", 5e8),
        ("BBB", 0.001, "EQ", 5e8),
        ("CCC", 0.000, "EQ", 5e8),
        ("ILLIQ", 0.010, "EQ", 1e5),   # huge return but below Rs 1 Cr liquidity
        ("BESTOCK", 0.020, "BE", 5e8), # BE series
    ]:
        px = 100.0 * np.exp(np.arange(260) * drift)
        rows.append(pd.DataFrame({
            "symbol": sym, "date": dates, "series": series, "close": px,
            "raw_close": px, "adt50m": np.full(260, liq), "hist_n": np.arange(1, 261),
        }))
    panel_clean = pd.concat(rows[:3], ignore_index=True)
    panel_noisy = pd.concat(rows, ignore_index=True)

    rs_clean = compute_causal_rs_rank(panel_clean, min_adt=1e7, min_price=10.0, min_history=252)
    rs_noisy = compute_causal_rs_rank(panel_noisy, min_adt=1e7, min_price=10.0, min_history=252)

    sub_clean = rs_clean[rs_clean["symbol"].isin(["AAA", "BBB", "CCC"])].sort_values(["symbol", "date"]).reset_index(drop=True)
    sub_noisy = rs_noisy[rs_noisy["symbol"].isin(["AAA", "BBB", "CCC"])].sort_values(["symbol", "date"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(sub_clean, sub_noisy)


def test_gate10_right_censoring_vs_ended_symbol_bounds():
    """Panel-end truncated moves stay censored=True (not labeled losers); vanished symbols mid-window report both bounds."""
    dates = pd.date_range("2024-01-01", periods=100, freq="B")
    # Alive to panel end (day 99), signal at bar 60 -> 63d horizon exceeds bar 99 -> must be censored_63d=True!
    df_alive = pd.DataFrame({
        "symbol": "ALIVE_CENS", "date": dates, "open": np.full(100, 100.0),
        "high": np.full(100, 105.0), "low": np.full(100, 95.0), "close": np.full(100, 100.0),
    })
    sig = pd.DataFrame([{"symbol": "ALIVE_CENS", "signal_date": dates[60], "strategy": "TEST"}])
    out_alive = compute_forward_outcomes(df_alive, sig, horizons=(21, 63), panel_end_date=dates[-1])
    assert out_alive.iloc[0]["censored_21d"] == False
    assert out_alive.iloc[0]["censored_63d"] == True
    assert pd.isna(out_alive.iloc[0]["ret_63d"])

    # Vanished symbol: stops at bar 75 while panel_end_date is day 99 -> NOT panel-censored; terminal write_off = -1.0!
    df_dead = df_alive.iloc[:76].copy()
    df_dead["symbol"] = "VANISHED"
    sig_dead = pd.DataFrame([{"symbol": "VANISHED", "signal_date": dates[60], "strategy": "TEST"}])
    out_dead = compute_forward_outcomes(df_dead, sig_dead, horizons=(21, 63), panel_end_date=dates[-1])
    assert out_dead.iloc[0]["ended_mid_63d"] == True
    assert out_dead.iloc[0]["ret_63d_write_off"] == pytest.approx(-1.0)
