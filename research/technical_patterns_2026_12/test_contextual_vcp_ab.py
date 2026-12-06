"""Failure-mode and causal-invariance tests for contextual_vcp_ab.py."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(HERE)]

from contextual_vcp_ab import (
    attempt_entry_contextual,
    build_timeline,
    cfg,
    detect_symbol_signals,
    prepare_panel_features,
    simulate_sma200_trail,
)
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy


def _synthetic_vcp_df(n: int = 330, symbol: str = "SYNTH") -> pd.DataFrame:
    """Build deterministic Stage-2 + 2-contraction ZigZag VCP followed by breakout & exit."""
    dates = pd.bdate_range("2022-01-03", periods=n)
    cl = np.linspace(100.0, 220.0, n)
    # Construct two clean >5% contractions in [260..308], then tight 10d coil and breakout at 310
    # Left base peak at idx 265 = 240.0
    cl[260:266] = [215.0, 220.0, 226.0, 232.0, 237.0, 240.0]
    # First contraction H1(240) -> L1(200) ~ -16.7%
    cl[266:276] = np.linspace(235.0, 200.0, 10)
    # Rally to H2(236) at idx 285
    cl[276:286] = np.linspace(203.0, 236.0, 10)
    # Second contraction H2(236) -> L2(222) ~ -5.9%
    cl[286:295] = np.linspace(233.0, 222.0, 9)
    # Tight right-edge coil 295..309 strictly below H2(236) and above 225 (<5% range in last 10d)
    cl[295:310] = np.linspace(225.0, 234.0, 15)
    # Breakout bar 310 closes above pivot (236+), follow-through then drop below SMA200 later
    cl[310] = 242.0
    cl[311:325] = np.linspace(242.0, 260.0, 14)
    cl[325:n] = np.linspace(255.0, 170.0, n - 325)

    hi = cl * 1.008
    lo = cl * 0.992
    op = cl.copy()
    # Accentuate highs/lows on contraction pivots cleanly
    hi[265] = 240.0
    lo[275] = 200.0
    hi[285] = 236.0
    lo[294] = 222.0

    vol = np.full(n, 2_000_000.0)
    # Dry up last 15 bars before breakout & high volume pocket pivot at 296 + breakout at 310
    vol[295:310] = 800_000.0
    vol[296] = 3_200_000.0  # pocket pivot / accumulation
    vol[310] = 5_000_000.0  # >=1.5x avg50 breakout volume

    turnover = cl * vol
    return pd.DataFrame({
        "symbol": symbol,
        "date": dates,
        "series": "EQ",
        "open": op,
        "high": hi,
        "low": lo,
        "close": cl,
        "volume": vol,
        "turnover": turnover,
        "raw_open": op,
        "raw_high": hi,
        "raw_low": lo,
        "raw_close": cl,
        "price_adjustment_factor": np.ones(n),
        "split_ratio": np.ones(n),
        "bonus_ratio": np.ones(n),
        "share_action_verified": np.ones(n, dtype=bool),
    })


def test_causal_zigzag_and_future_perturbation_invariance():
    base = _synthetic_vcp_df(330, "AAA")
    peer = _synthetic_vcp_df(330, "BBB")
    peer["close"] = np.linspace(150.0, 130.0, 330)
    peer["high"] = peer["close"] * 1.01
    peer["low"] = peer["close"] * 0.99
    panel = pd.concat([base, peer], ignore_index=True)
    reg = {pd.Timestamp(d): True for d in panel["date"].unique()}

    f1 = prepare_panel_features(panel, reg)
    g1 = f1[f1["symbol"] == "AAA"].reset_index(drop=True)
    s1 = detect_symbol_signals(g1, pd.Timestamp("2022-01-03"), pd.Timestamp(base["date"].iloc[310]))

    # Corrupt all future bars after index 310 heavily
    panel2 = panel.copy()
    cutoff = pd.Timestamp(base["date"].iloc[310])
    panel2.loc[panel2["date"] > cutoff, ["open", "high", "low", "close"]] *= 0.25
    panel2.loc[panel2["date"] > cutoff, "volume"] = 10.0

    f2 = prepare_panel_features(panel2, reg)
    g2 = f2[f2["symbol"] == "AAA"].reset_index(drop=True)
    s2 = detect_symbol_signals(g2, pd.Timestamp("2022-01-03"), cutoff)

    assert len(s1["B1_VCP_ZZ5_STRICT"]) >= 1
    assert s1["B1_VCP_ZZ5_STRICT"] == s2["B1_VCP_ZZ5_STRICT"]


def test_execution_day_ohlcv_invariance_and_open_entry_accounting():
    base = _synthetic_vcp_df(330, "AAA")
    peer = _synthetic_vcp_df(330, "BBB")
    peer["close"] = np.linspace(120.0, 100.0, 330)
    panel = pd.concat([base, peer], ignore_index=True)
    reg = {pd.Timestamp(d): True for d in panel["date"].unique()}
    feat = prepare_panel_features(panel, reg)
    d = feat[feat["symbol"] == "AAA"].reset_index(drop=True)
    tl = build_timeline(feat)
    strat = TrendMomentumPITStrategy(config=cfg(), use_regime=False)
    sigs = detect_symbol_signals(d, pd.Timestamp("2022-01-03"), pd.Timestamp(d["date"].iloc[-1]))
    rec = sigs["B1_VCP_ZZ5_STRICT"][0]

    e1 = attempt_entry_contextual(d, rec, tl, strat, cfg(), stop_cap_pct=0.10)
    assert e1["status"] == "FILLED"

    # Modify execution day's completed high/low/close/volume (keeping raw_open fixed)
    d2 = d.copy()
    ei = e1["entry_i"]
    d2.loc[ei, ["high", "raw_high", "low", "raw_low", "close", "raw_close", "volume"]] = [500.0, 500.0, 10.0, 10.0, 450.0, 450.0, 9e9]
    e2 = attempt_entry_contextual(d2, rec, tl, strat, cfg(), stop_cap_pct=0.10)
    assert e1["entry_fill"] == e2["entry_fill"]
    assert e1["shares"] == e2["shares"]
    assert e1["notional"] == e2["notional"]

    # Simulate trade on clean df: verify exact P&L arithmetic and SMA200 or STOP exit
    out = simulate_sma200_trail(d, e1, tl, strat, cfg(), grace_bars=5)
    assert out["status"] == "FILLED"
    expected_pnl = out["shares_at_exit"] * out["exit_nominal_fill"] - out["exit_fee"] - e1["notional"]
    assert np.isclose(out["net_pnl"], expected_pnl, atol=1e-8)


def test_failure_modes_gap_stop_missing_bar_circuit_and_split():
    d = _synthetic_vcp_df(330, "TEST").iloc[:330].copy()
    d["adt_prev"] = 1e9
    d["sig_prev"] = 0.015
    d["sma200"] = 220.0
    dates = d["date"].to_list()
    tl = {"dates": dates, "index": {pd.Timestamp(dt): idx for idx, dt in enumerate(dates)}}
    tl.update({pd.Timestamp(dt): (idx, dates[idx + 1] if idx + 1 < len(dates) else pd.NaT) for idx, dt in enumerate(dates)})
    strat = TrendMomentumPITStrategy(config=cfg(), use_regime=False)

    entry = {
        "status": "FILLED",
        "entry_i": 311,
        "entry_date": pd.Timestamp(dates[311]),
        "entry_raw_open": 242.0,
        "entry_fill": 242.5,
        "entry_adjusted": 242.5,
        "entry_factor": 1.0,
        "shares": 80,
        "buy_fee": 25.0,
        "buy_slippage": 0.002,
        "stop_pct": 0.08,
        "initial_r": 20.0,
        "stop_adjusted": 222.5,
        "notional": 80 * 242.5 + 25.0,
        "retrospective_entry_locked": False,
    }

    # 1. Gap down through stop -> STOP_GAP at open
    d_gap = d.copy()
    d_gap.loc[312, ["open", "raw_open", "low", "raw_low", "close", "raw_close"]] = [200.0, 200.0, 198.0, 198.0, 202.0, 202.0]
    res_gap = simulate_sma200_trail(d_gap, entry, tl, strat, cfg())
    assert res_gap["exit_reason"] == "STOP_GAP"
    assert res_gap["exit_nominal_raw"] == 200.0

    # 2. Entry-day low <= stop -> ENTRY_DAY_TOUCH_NEXT_OPEN at next open
    d_edt = d.copy()
    d_edt.loc[311, "low"] = 210.0
    d_edt.loc[312, ["open", "raw_open"]] = [235.0, 235.0]
    res_edt = simulate_sma200_trail(d_edt, entry, tl, strat, cfg())
    assert res_edt["exit_reason"] == "ENTRY_DAY_TOUCH_NEXT_OPEN"
    assert res_edt["exit_nominal_raw"] == 235.0

    # 3. Missing held session -> MISSING_HELD_BAR
    d_miss = d.drop(index=313).reset_index(drop=True)
    d_miss["low"] = 240.0
    d_miss["close"] = 245.0
    res_miss = simulate_sma200_trail(d_miss, entry, tl, strat, cfg())
    assert res_miss["status"] == "MISSING_HELD_BAR"

    # 4. Lower-circuit lock on stop day -> STOP_GAP_LOCK_DEFERRED next open
    d_circ = d.copy()
    d_circ.loc[312, ["low", "open", "high", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = 215.0
    d_circ.loc[311, "raw_close"] = 240.0
    d_circ.loc[313, ["open", "raw_open", "high", "raw_high", "low", "raw_low", "close", "raw_close"]] = [212.0, 212.0, 216.0, 216.0, 211.0, 211.0, 214.0, 214.0]
    res_circ = simulate_sma200_trail(d_circ, entry, tl, strat, cfg())
    assert res_circ["exit_reason"] == "STOP_GAP_LOCK_DEFERRED"
    assert res_circ["circuit_deferred_days"] == 1
    assert res_circ["exit_nominal_raw"] == 212.0

    # 5. Trailing SMA200 grace check: bars_held < 5 ignored; bars_held >= 5 triggers next-open TRAIL_SMA200
    d_gr = d.copy()
    d_gr["low"] = 230.0
    d_gr["raw_low"] = 230.0
    d_gr["sma200"] = 250.0
    d_gr.loc[311:315, "close"] = 235.0  # bars_held 0..4 < 5: below SMA200 must NOT trigger exit
    d_gr.loc[316, "close"] = 255.0      # bars_held 5 recovers above SMA200
    d_gr.loc[317, "close"] = 232.0      # bars_held 6 < SMA200 triggers exit at bar 318 open
    d_gr.loc[318, ["open", "raw_open"]] = [231.0, 231.0]
    res_gr = simulate_sma200_trail(d_gr, entry, tl, strat, cfg(), grace_bars=5)
    assert res_gr["exit_reason"] == "TRAIL_SMA200"
    assert res_gr["hold_sessions"] == 7
    assert res_gr["exit_nominal_raw"] == 231.0

    # 6. Unverified split transition -> UNVERIFIED_ACTION; verified 2:1 split -> doubles shares
    d_unv = d.copy()
    d_unv.loc[312:, "price_adjustment_factor"] = 2.0
    d_unv.loc[312, "share_action_verified"] = False
    d_unv.loc[312, ["open", "raw_open", "low", "raw_low", "close", "raw_close"]] = [120.0, 60.0, 100.0, 50.0, 120.0, 60.0]
    d_unv.loc[313:, ["low", "close"]] = [200.0, 200.0]
    res_unv = simulate_sma200_trail(d_unv, entry, tl, strat, cfg())
    assert res_unv["status"] == "UNVERIFIED_ACTION"

    d_ver = d_unv.copy()
    d_ver.loc[312, "share_action_verified"] = True
    res_ver = simulate_sma200_trail(d_ver, entry, tl, strat, cfg())
    assert res_ver["status"] == "FILLED"
    assert res_ver["shares_at_exit"] == 160.0
    assert res_ver["factor_transition"] is True


def test_strict_matching_enforces_rs_decile_and_stop_band():
    from contextual_vcp_ab import matched_b_vs_a

    # Reproduce audit bug: RS 99 / 3% stop must NOT match RS 71 / 9% stop
    mismatch = pd.DataFrame([
        {
            "arm": "B1_VCP_ZZ5_STRICT", "signal_id": "B1|AAA|2024-01-10", "symbol": "AAA",
            "month": "2024-01", "rs252": 99.0, "stop_pct": 0.03, "net_r": 2.0, "net_return_pct": 6.0,
        },
        {
            "arm": "A_ORD60_STAGE2", "signal_id": "A|BBB|2024-01-12", "symbol": "BBB",
            "month": "2024-01", "rs252": 71.0, "stop_pct": 0.09, "net_r": -1.0, "net_return_pct": -9.0,
        },
    ])
    pairs_mis, sum_mis = matched_b_vs_a(mismatch)
    assert pairs_mis.empty
    assert int(sum_mis.loc[0, "matched_n"]) == 0
    assert int(sum_mis.loc[0, "unmatched_n"]) == 1
    assert float(sum_mis.loc[0, "match_cov_pct"]) == 0.0

    # Exact (month, rs_decile, stop_band) pair must match cleanly and track reuse
    exact = pd.DataFrame([
        {
            "arm": "B1_VCP_ZZ5_STRICT", "signal_id": "B1|AAA|2024-01-10", "symbol": "AAA",
            "month": "2024-01", "rs252": 95.0, "stop_pct": 0.031, "net_r": 2.0, "net_return_pct": 6.2,
        },
        {
            "arm": "B1_VCP_ZZ5_STRICT", "signal_id": "B1|CCC|2024-01-15", "symbol": "CCC",
            "month": "2024-01", "rs252": 92.0, "stop_pct": 0.035, "net_r": 1.0, "net_return_pct": 3.5,
        },
        {
            "arm": "A_ORD60_STAGE2", "signal_id": "A|BBB|2024-01-12", "symbol": "BBB",
            "month": "2024-01", "rs252": 94.0, "stop_pct": 0.034, "net_r": 0.5, "net_return_pct": 1.7,
        },
    ])
    pairs_ok, sum_ok = matched_b_vs_a(exact)
    assert len(pairs_ok) == 2
    assert int(sum_ok.loc[0, "unique_controls"]) == 1
    assert int(sum_ok.loc[0, "repeated_controls_n"]) == 1
    assert int(sum_ok.loc[0, "max_control_reuse"]) == 2
    assert np.isclose(float(sum_ok.loc[0, "mean_diff_r"]), 1.0)
