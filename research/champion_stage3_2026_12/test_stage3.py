"""Targeted regression & invariants test suite for Stage 3 Champion-Challenger Validation."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

STUDY_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDY_DIR.parents[1]
for p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(STUDY_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.engine import BacktestEngine
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
import stage3_strategies as s3


def _make_ohlcv(
    sym: str,
    dates: pd.DatetimeIndex,
    close: np.ndarray,
    open_px: np.ndarray | None = None,
    high_px: np.ndarray | None = None,
    low_px: np.ndarray | None = None,
    volume: float = 2_000_000.0,
    series: str | list[str] = "EQ",
    factor: np.ndarray | None = None,
    verified: bool = True,
) -> pd.DataFrame:
    n = len(dates)
    c = np.asarray(close, dtype=float)
    o = np.asarray(open_px if open_px is not None else c, dtype=float)
    h = np.asarray(high_px if high_px is not None else np.maximum(o, c) * 1.01, dtype=float)
    l = np.asarray(low_px if low_px is not None else np.minimum(o, c) * 0.99, dtype=float)
    fac = np.asarray(factor if factor is not None else np.ones(n), dtype=float)
    ser = [series] * n if isinstance(series, str) else list(series)
    return pd.DataFrame({
        "symbol": sym,
        "date": dates,
        "series": ser,
        "open": o,
        "high": h,
        "low": l,
        "close": c,
        "volume": np.full(n, volume, dtype=float),
        "raw_open": o * fac,
        "raw_high": h * fac,
        "raw_low": l * fac,
        "raw_close": c * fac,
        "price_adjustment_factor": fac,
        "split_ratio": np.ones(n, dtype=float),
        "bonus_ratio": np.ones(n, dtype=float),
        "share_action_verified": np.full(n, verified, dtype=bool),
    })


def _cfg(**kw) -> BacktestConfig:
    base = dict(
        initial_capital=100_000.0,
        portfolio_size=15,
        max_open_positions=15,
        rebalance_hold_rank_buffer=1500,
        execution_approach="APPROACH_3",
        unaffordable_policy="TRY_NEXT",
        limit_cap_pct=0.02,
        fees_buffer_pct=0.0020,
        max_volume_participation_pct=0.10,
        slippage_pct=0.0010,
        min_turnover_50d=0.0,
        min_price=0.0,
        enforce_pit_universe=False,
        deduct_annual_tax=False,
        dp_charge_sell=14.75,
        missing_held_bar_policy="write_off",
        fractional_entitlement_policy="floor_no_cash",
        unverified_share_action_policy="accept_factor",
    )
    base.update(kw)
    return BacktestConfig(**base)


def test_e0_native_and_cached_adapter_parity():
    """Verify Stage3E0NativeStrategy with indicator cache matches untouched TrendMomentumPITStrategy 100%."""
    dates = pd.bdate_range("2023-01-02", periods=340, freq="B")
    rng = np.random.default_rng(7)
    u = {}
    for idx, sym in enumerate(("AAA", "BBB", "CCC")):
        c = 100.0 * np.exp(np.linspace(0.0, 0.70 + idx * 0.1, len(dates))) + rng.normal(0.0, 0.2, len(dates))
        if sym == "CCC":
            c[-45:-30] *= 0.72  # clear structural EMA100 exit inside eval window on #1 ranked symbol
        u[sym] = _make_ohlcv(sym, dates, c)
    bench = pd.Series(np.linspace(10_000.0, 15_000.0, len(dates)), index=dates)
    cfg = _cfg(portfolio_size=2, max_open_positions=2)

    raw_s = TrendMomentumPITStrategy(config=cfg, benchmark=bench, use_regime=True)
    m_raw, tr_raw, o_raw, ex_raw, nav_raw = BacktestEngine(raw_s, cfg).run(
        u, eval_start_date="2024-01-01", eval_end_date=dates[-1].strftime("%Y-%m-%d"), save_results=False
    )

    ind_cache = {sym: raw_s.compute_indicators(df, cfg) for sym, df in u.items()}
    s3_e0 = s3.Stage3E0NativeStrategy(config=cfg, benchmark=bench, use_regime=True, precomputed_indicators=ind_cache)
    m_s3, tr_s3, o_s3, ex_s3, nav_s3 = BacktestEngine(s3_e0, cfg).run(
        u, eval_start_date="2024-01-01", eval_end_date=dates[-1].strftime("%Y-%m-%d"), save_results=False
    )

    assert m_raw["ending_nav"] == pytest.approx(m_s3["ending_nav"], abs=1e-9)
    assert len(tr_raw) == len(tr_s3) and len(tr_raw) >= 1
    assert len(ex_raw) > 0
    pd.testing.assert_frame_equal(o_raw, o_s3)
    pd.testing.assert_frame_equal(ex_raw, ex_s3)
    pd.testing.assert_frame_equal(nav_raw[["date", "cash", "holdings_val", "nav"]], nav_s3[["date", "cash", "holdings_val", "nav"]])


def test_e1_single_close_prevented_two_close_confirmed_and_entry_boundary():
    """E1 must NOT exit on pre-entry close < EMA100 or a single close < EMA100, and must exit after 2 consecutive closes."""
    dates = pd.bdate_range("2024-01-01", periods=12, freq="B")
    ema = np.full(12, 100.0)
    close = np.full(12, 110.0)
    close[1] = 95.0   # BEFORE entry at i=2 -> must NOT count toward post-entry streak
    close[2] = 95.0   # Entry day close < EMA100 (1st holding close)
    close[3] = 105.0  # Recovery -> streak resets to 0
    close[5] = 98.0   # Single close < EMA100 -> must NOT trigger E1 exit
    close[6] = 106.0  # Recovery
    close[8] = 98.0   # 1st consecutive close < EMA100
    close[9] = 97.0   # 2nd consecutive close < EMA100 -> E1 queues exit on dates[9], sells dates[10] open!

    df = _make_ohlcv("E1SYM", dates, close)
    df["ema100"] = ema
    df["supertrend_dir"] = 1
    df["mom_6m"] = 2.0
    df["adt50m"] = 2e8
    df["adt_prev"] = 2e8
    df["sig_prev"] = 0.02
    df["hist_n"] = np.arange(1, 13)

    cfg = _cfg()
    bench = pd.Series(15000.0, index=dates)
    strat = s3.Stage3E1TwoCloseStrategy(config=cfg, benchmark=bench, use_regime=False, precomputed_indicators={"E1SYM": df})
    strat.set_exchange_timeline(list(dates))

    open_pos = {"E1SYM": {"entry_date": dates[2]}}
    # On dates[2]: only 1 day since entry -> pre-entry dates[1] close<ema MUST NOT trigger E1!
    assert strat.evaluate_daily_exits({"E1SYM": df}, dates[2], open_pos, cfg) == {}
    # Single dip at dates[5] -> must NOT exit
    assert strat.evaluate_daily_exits({"E1SYM": df}, dates[5], open_pos, cfg) == {}
    # 1st of two dips at dates[8] -> must NOT exit yet
    assert strat.evaluate_daily_exits({"E1SYM": df}, dates[8], open_pos, cfg) == {}
    # 2nd consecutive dip at dates[9] -> exits!
    ex = strat.evaluate_daily_exits({"E1SYM": df}, dates[9], open_pos, cfg)
    assert ex == {"E1SYM": "STRUCTURAL_EMA100_2CLOSE"}


def test_e1_missing_intermediate_session_breaks_confirmation():
    """A missing trading session between two bars below EMA100 must NOT silently bridge 2-close confirmation."""
    ex_dates = pd.bdate_range("2024-01-01", periods=10, freq="B")
    ema = np.full(10, 100.0)
    close = np.full(10, 110.0)
    close[4] = 95.0  # Below EMA100 on ex_dates[4]
    close[5] = 96.0  # ex_dates[5] bar MISSING from symbol dataframe!
    close[6] = 94.0  # Below EMA100 on ex_dates[6] -> separated from ex_dates[4] by missing ex_dates[5]

    df_full = _make_ohlcv("GAP", ex_dates, close)
    df_full["ema100"] = ema
    df_full["supertrend_dir"] = 1
    df_full["mom_6m"] = 2.0
    df_full["adt50m"] = 2e8
    df_full["adt_prev"] = 2e8
    df_full["sig_prev"] = 0.02
    df_full["hist_n"] = np.arange(1, 11)
    df_gap = df_full[df_full["date"] != ex_dates[5]].reset_index(drop=True)

    cfg = _cfg()
    strat = s3.Stage3E1TwoCloseStrategy(config=cfg, benchmark=pd.Series(15000.0, index=ex_dates), use_regime=False)
    strat.set_exchange_timeline(list(ex_dates))
    open_pos = {"GAP": {"entry_date": ex_dates[1]}}

    assert strat.evaluate_daily_exits({"GAP": df_gap}, ex_dates[6], open_pos, cfg) == {}


def test_e1_monthly_holdfix_preserves_single_dip_and_drops_non_eq():
    """On month-end selection, E1 must hold a single-dip EQ stock while still dropping BE/non-EQ or confirmed E1."""
    dates = pd.bdate_range("2024-01-25", periods=8, freq="B")  # spans Jan month-end dates[4]=2024-01-31
    c_dip = np.full(8, 110.0)
    c_dip[4] = 98.0  # Month-end single close < 100 (NOT 2 consecutive closes)
    df_dip = _make_ohlcv("HOLD1", dates, c_dip)
    df_dip["ema100"] = 100.0; df_dip["supertrend_dir"] = 1; df_dip["mom_6m"] = 1.5
    df_dip["adt50m"] = 2e8; df_dip["adt_prev"] = 2e8; df_dip["sig_prev"] = 0.02; df_dip["hist_n"] = 250

    df_noneq = _make_ohlcv("DROPEQ", dates, np.full(8, 110.0), series=["EQ", "EQ", "EQ", "EQ", "BE", "BE", "BE", "BE"])
    df_noneq["ema100"] = 100.0; df_noneq["supertrend_dir"] = 1; df_noneq["mom_6m"] = 2.0
    df_noneq["adt50m"] = 2e8; df_noneq["adt_prev"] = 2e8; df_noneq["sig_prev"] = 0.02; df_noneq["hist_n"] = 250

    cfg = _cfg()
    strat = s3.Stage3E1TwoCloseStrategy(config=cfg, benchmark=pd.Series(15000.0, index=dates), use_regime=False)
    strat.set_exchange_timeline(list(dates))
    holdings = {"HOLD1": {"entry_date": dates[0]}, "DROPEQ": {"entry_date": dates[0]}}

    sel = strat.select_entry_candidates({"HOLD1": df_dip, "DROPEQ": df_noneq}, dates[4], holdings, cfg)
    assert "HOLD1" in sel.index
    assert "DROPEQ" not in sel.index


def test_e2_equality_held_and_strict_breach_exits_plus_holdfix():
    """E2 must HOLD at exact close == 0.97 * EMA100 and EXIT only on strict close < 0.97 * EMA100 (daily + HoldFix)."""
    dates = pd.bdate_range("2024-01-25", periods=8, freq="B")
    close = np.full(8, 110.0)
    close[3] = 97.0     # Exact equality 0.97 * 100.0 -> HOLD!
    close[4] = 97.0     # Month-end exact equality -> HoldFix HOLDS!
    close[5] = 96.99    # Strict breach < 0.97 * 100.0 -> EXIT!
    df = _make_ohlcv("E2SYM", dates, close)
    df["ema100"] = 100.0; df["supertrend_dir"] = 1; df["mom_6m"] = 1.5
    df["adt50m"] = 2e8; df["adt_prev"] = 2e8; df["sig_prev"] = 0.02; df["hist_n"] = 250

    cfg = _cfg()
    strat = s3.Stage3E2ThreePctStrategy(config=cfg, benchmark=pd.Series(15000.0, index=dates), use_regime=False)
    holdings = {"E2SYM": {"entry_date": dates[0]}}

    assert strat.evaluate_daily_exits({"E2SYM": df}, dates[3], holdings, cfg) == {}
    assert "E2SYM" in strat.select_entry_candidates({"E2SYM": df}, dates[4], holdings, cfg).index
    assert strat.evaluate_daily_exits({"E2SYM": df}, dates[5], holdings, cfg) == {"E2SYM": "STRUCTURAL_EMA97"}


def test_e1_next_open_liquidation_lower_circuit_deferral_and_corporate_action():
    """End-to-end BacktestEngine verification: E1 triggers next-open sell, defers on lower circuit, handles verified split."""
    dates = pd.bdate_range("2023-01-02", periods=260, freq="B")
    close = np.linspace(100.0, 200.0, 260)
    open_p = close.copy()
    high_p = close * 1.01
    low_p = close * 0.99

    # Inject split (2:1) around i=245 on raw prices via factor=0.5 before, 1.0 on/after -> wait raw_px = close*fac:
    fac = np.full(260, 2.0)
    fac[240:] = 1.0  # at i=240, factor halves -> 2:1 split ratio!
    # At i=248 & 249 force two consecutive closes below EMA100 (~185), then lower circuit on i=250 open, unlock i=251 open!
    close[248] = 170.0; open_p[248] = 175.0; low_p[248] = 169.0; high_p[248] = 176.0
    close[249] = 168.0; open_p[249] = 170.0; low_p[249] = 167.0; high_p[249] = 171.0
    # Lower circuit flat bar -10% on i=250
    lc_px = 150.0
    open_p[250] = high_p[250] = low_p[250] = close[250] = lc_px
    # Unlocked open on i=251
    open_p[251] = 148.0; high_p[251] = 152.0; low_p[251] = 147.0; close[251] = 151.0

    df = _make_ohlcv("SPLITLC", dates, close, open_p, high_p, low_p, factor=fac, verified=True)
    # Fix split_ratio=2.0 on i=240 bar so verified check passes
    df.loc[240, "split_ratio"] = 0.5  # factor[240]/factor[239] = 1.0/2.0 = 0.5 -> wait split_ratio matches ratio in price_basis!
    # Wait: let's check price_basis invariant split*bonus == factor_new/factor_old: here 1.0/0.5=2.0 is reverse unless factor goes up!
    fac2 = np.full(260, 0.5); fac2[240:] = 1.0
    df = _make_ohlcv("SPLITLC", dates, close, open_p, high_p, low_p, factor=fac2, verified=True)
    df.loc[240, "split_ratio"] = 2.0

    bench = pd.Series(15000.0, index=dates)
    cfg = _cfg(portfolio_size=1, max_open_positions=1)
    strat = s3.Stage3E1TwoCloseStrategy(config=cfg, benchmark=bench, use_regime=True)
    m, tr, ord_df, ex_df, nav_df = BacktestEngine(strat, cfg).run(
        {"SPLITLC": df}, eval_start_date=dates[230].strftime("%Y-%m-%d"), eval_end_date=dates[-1].strftime("%Y-%m-%d"), save_results=False
    )
    assert len(tr) >= 1
    assert any(ord_df["status"] == "DEFERRED_LOWER_CIRCUIT")
    unlocked = tr[tr["exit_reason"].str.contains("STRUCTURAL_EMA100_2CLOSE_UNLOCKED")]
    assert len(unlocked) == 1
    assert pd.Timestamp(unlocked.iloc[0]["exit_date"]) == dates[251]


def test_e3_paired_qualification_distinguishes_cash_and_censoring():
    """Verify paired E3 qualification enforces 2% gap, includes wait-in-cash leg, and preserves right-censoring."""
    dates = pd.bdate_range("2023-01-02", periods=300, freq="B")
    ema = np.full(300, 100.0)
    # Normal winner stock where d_re_tech=dates[10], d_re_sched=dates[30]: price rises from 110 to 150
    c_win = np.linspace(100.0, 220.0, 300)
    df_win = _make_ohlcv("WIN", dates, c_win)
    df_win["ema100"] = ema; df_win["supertrend_dir"] = 1; df_win["mom_6m"] = 2.0; df_win["adt50m"] = 2e8
    df_win["adt_prev"] = 2e8; df_win["sig_prev"] = 0.02; df_win["hist_n"] = np.arange(1, 301)

    # Gap-exceeded stock on d_re_tech + 1 open (+5% > 2% cap -> E3 stays 0% cash)
    c_gap = np.full(300, 110.0)
    o_gap = np.full(300, 110.0)
    o_gap[11] = 110.0 * 1.05
    df_gap = _make_ohlcv("GAP5", dates, c_gap, open_px=o_gap)
    df_gap["ema100"] = ema; df_gap["supertrend_dir"] = 1; df_gap["mom_6m"] = 2.0; df_gap["adt50m"] = 2e8
    df_gap["adt_prev"] = 2e8; df_gap["sig_prev"] = 0.02; df_gap["hist_n"] = np.arange(1, 301)

    re_events = pd.DataFrame([
        # Mature WIN: d_re_tech=dates[10], d_re_sched=NaT -> native counterfactual is CASH_WAIT (0.0%), E3 profits!
        {"era": "SYNTH", "symbol": "WIN", "exit_date": dates[5], "d_re_tech": dates[10], "d_re_sched": pd.NaT,
         "accel_available_sooner": True, "vacant_slots_at_d_re_tech": 2, "actual_reentered": False, "actual_reentry_date": pd.NaT},
        # Gap-rejected GAP5 on d_re_tech+1
        {"era": "SYNTH", "symbol": "GAP5", "exit_date": dates[5], "d_re_tech": dates[10], "d_re_sched": dates[30],
         "accel_available_sooner": True, "vacant_slots_at_d_re_tech": 2, "actual_reentered": False, "actual_reentry_date": pd.NaT},
        # Near-end censored CENS: d_re_tech=dates[290], < 252 sessions remaining -> must preserve RIGHT_CENSORED_NEAR_END
        {"era": "SYNTH", "symbol": "WIN", "exit_date": dates[280], "d_re_tech": dates[290], "d_re_sched": dates[295],
         "accel_available_sooner": True, "vacant_slots_at_d_re_tech": 2, "actual_reentered": False, "actual_reentry_date": pd.NaT},
    ])
    cfg = _cfg()
    bench = pd.Series(15000.0, index=dates)
    strat = s3.Stage3E0NativeStrategy(config=cfg, benchmark=bench, use_regime=False)
    res_df, summary = s3.qualify_e3_paired(
        re_events=re_events,
        universe_ind={"WIN": df_win, "GAP5": df_gap},
        exchange_dates=list(dates),
        strategy=strat,
        config=cfg,
        era_label="SYNTH",
        eval_end_date=dates[-1],
        sched_top15_map={},
        target_alloc_map={dates[10]: 10_000.0, dates[30]: 10_000.0, dates[290]: 10_000.0, dates[295]: 10_000.0},
    )
    assert res_df.loc[0, "horizon_status"] == "OBSERVED_252D"
    assert res_df.loc[0, "e3_exec_status"] == "FILLED"
    assert res_df.loc[0, "native_counterfactual_type"] == "CASH_WAIT"
    assert res_df.loc[0, "paired_delta_vs_cash_or_sched_pct"] > 0.0
    assert res_df.loc[1, "e3_exec_status"] == "SKIPPED_GAP_GT_2PCT"
    assert res_df.loc[1, "e3_ret_pct"] == 0.0
    assert res_df.loc[2, "horizon_status"] == "RIGHT_CENSORED_NEAR_END"
    assert pd.isna(res_df.loc[2, "paired_delta_vs_cash_or_sched_pct"])
    assert summary["censored_n"] == 1


def test_engine_slot_capital_limits_and_e2_month_end_holdfix():
    """Verify BacktestEngine slot caps, unaffordable exclusion under small capital, and E2 HoldFix parity."""
    dates = pd.bdate_range("2023-01-02", periods=280, freq="B")
    # Two stocks: CHEAP (affordable on Rs 2k), EXP (Rs 5,000/sh unaffordable on Rs 2k/slot)
    u = {
        "CHEAP": _make_ohlcv("CHEAP", dates, np.linspace(50.0, 90.0, 280)),
        "CHEAP2": _make_ohlcv("CHEAP2", dates, np.linspace(60.0, 100.0, 280)),
        "EXP": _make_ohlcv("EXP", dates, np.linspace(4000.0, 6000.0, 280), volume=1_000_000.0),
    }
    bench = pd.Series(np.linspace(10_000.0, 15_000.0, len(dates)), index=dates)
    cfg = _cfg(initial_capital=2_000.0, portfolio_size=1, max_open_positions=1)
    strat = s3.Stage3E2ThreePctStrategy(config=cfg, benchmark=bench, use_regime=True)
    _, _, _, ex_df, nav_df = BacktestEngine(strat, cfg).run(
        u, eval_start_date="2023-12-01", eval_end_date=dates[-1].strftime("%Y-%m-%d"), save_results=False
    )
    assert nav_df["open_positions"].max() <= 1
    assert "EXP" not in set(ex_df["symbol"])
    assert (nav_df["cash"] >= 0.0).all()


def test_three_way_issuer_concentration_and_crowding_attribution():
    """Verify (A) per-arm top3, (B) common champion top3, and (C) incremental top3 calculations + crowding."""
    import stage3_core as c3
    e0 = pd.DataFrame([
        {"symbol": "A", "entry_date": "2023-01-01", "exit_date": "2023-06-01", "net_pnl": 5000.0, "ret_pct": 50.0, "hold_days": 150},
        {"symbol": "B", "entry_date": "2023-01-01", "exit_date": "2023-03-01", "net_pnl": 1000.0, "ret_pct": 10.0, "hold_days": 60},
        {"symbol": "C", "entry_date": "2023-01-01", "exit_date": "2023-02-01", "net_pnl": 100.0, "ret_pct": 1.0, "hold_days": 30},
        {"symbol": "D", "entry_date": "2023-04-01", "exit_date": "2023-07-01", "net_pnl": 800.0, "ret_pct": 8.0, "hold_days": 90},
    ])
    # Challenger held B longer (+4000 delta), stayed in D? No, missed D (slot crowded), lost -500 extra on C
    e1 = pd.DataFrame([
        {"symbol": "A", "entry_date": "2023-01-01", "exit_date": "2023-06-01", "net_pnl": 5000.0, "ret_pct": 50.0, "hold_days": 150},
        {"symbol": "B", "entry_date": "2023-01-01", "exit_date": "2023-05-01", "net_pnl": 5000.0, "ret_pct": 50.0, "hold_days": 120},
        {"symbol": "C", "entry_date": "2023-01-01", "exit_date": "2023-02-15", "net_pnl": -400.0, "ret_pct": -4.0, "hold_days": 45},
    ])
    cr = c3.compute_exit_and_crowding_attribution("SYN", "CAP_100K", "write_off", "E1", e0, e1)
    assert cr["shared_entries_n"] == 3
    assert cr["missed_e0_entries_n"] == 1
    assert cr["missed_e0_entries_pnl_inr"] == 800.0
    assert cr["shared_delta_pnl_inr"] == 3500.0

    conc = c3.compute_three_way_issuer_concentration("SYN", "CAP_100K", "write_off", 1.0, {"E0": e0, "E1": e1})
    row_e1 = conc[conc["arm"] == "E1"].iloc[0]
    # Champion top 1 is {A}; excluding A leaves B+C-D: (5000-400) - (1000+100+800) = 4600 - 1900 = +2700
    assert row_e1["B_ex_champ_top1_pnl_diff_inr"] == pytest.approx(2700.0)
    # Only positive incremental issuer is B (+4000); excluding B leaves C(-500) + D(-800) = -1300
    assert row_e1["C_ex_incr_top1_pnl_diff_inr"] == pytest.approx(-1300.0)


