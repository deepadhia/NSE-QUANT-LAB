"""TDD tests for Stage 1 Champion TrendMomentumPIT Winner-Capture Attribution."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_DIR = Path(__file__).resolve().parent
for p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(STUDY_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.engine import BacktestEngine
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy

import attribution_core as ac


def _make_synthetic_market() -> tuple[Dict[str, pd.DataFrame], pd.Series, str, str]:
    dates = pd.bdate_range("2020-01-01", periods=320, freq="B")
    rng = np.random.default_rng(7)

    # Benchmark: dips below SMA200 around day 255-268 then crosses back bull (~day 270)
    b_vals = np.linspace(10000.0, 14500.0, len(dates))
    b_vals[252:268] = b_vals[251] * 0.86
    bench = pd.Series(b_vals, index=dates, name="close")

    def _mk_sym(sym: str, base_px: float, drift: float, vol_scale: float = 0.012) -> pd.DataFrame:
        n = len(dates)
        px = np.empty(n, dtype=float)
        px[0] = base_px
        for i in range(1, n):
            px[i] = px[i - 1] * (1.0 + drift + rng.normal(0.0, vol_scale))
        opn = px * (1.0 + rng.uniform(-0.004, 0.004, n))
        hi = np.maximum(opn, px) * 1.01
        lo = np.minimum(opn, px) * 0.99
        vol = np.full(n, 2_000_000.0 / max(base_px / 100.0, 0.5))
        return pd.DataFrame({
            "symbol": sym,
            "date": dates,
            "series": "EQ",
            "open": opn,
            "high": hi,
            "low": lo,
            "close": px,
            "raw_open": opn.copy(),
            "raw_high": hi.copy(),
            "raw_low": lo.copy(),
            "raw_close": px.copy(),
            "volume": vol,
            "turnover": np.full(n, 2.5e8),
            "price_adjustment_factor": np.ones(n, dtype=float),
            "split_ratio": np.ones(n, dtype=float),
            "bonus_ratio": np.ones(n, dtype=float),
            "share_action_verified": np.zeros(n, dtype=bool),
        })

    uni: Dict[str, pd.DataFrame] = {}
    # Affordable winners + high-priced stock (for small-capital TRY_NEXT affordability check)
    uni["LEAD_A"] = _mk_sym("LEAD_A", 120.0, 0.0045)
    uni["LEAD_B"] = _mk_sym("LEAD_B", 180.0, 0.0040)
    uni["EXPENSIVE_C"] = _mk_sym("EXPENSIVE_C", 4500.0, 0.0050)
    uni["GAP_D"] = _mk_sym("GAP_D", 200.0, 0.0038)
    uni["CIRC_E"] = _mk_sym("CIRC_E", 160.0, 0.0036)
    uni["EXIT_F"] = _mk_sym("EXIT_F", 150.0, 0.0035)

    # Inject realistic market events inside eval window (idx >= 235):
    # 1) Verified 3:2 split/bonus on LEAD_A to test fractional entitlement handling
    split_idx = 275
    uni["LEAD_A"].loc[split_idx:, "price_adjustment_factor"] = 1.5
    uni["LEAD_A"].loc[split_idx, "bonus_ratio"] = 1.5
    uni["LEAD_A"].loc[split_idx, "share_action_verified"] = True
    uni["LEAD_A"].loc[split_idx:, ["raw_open", "raw_high", "raw_low", "raw_close"]] /= 1.5

    # 2) Sharp drop forcing EXIT_F below EMA100 on day 272 -> structural exit next open
    uni["EXIT_F"].loc[272:, ["close", "raw_close", "low", "raw_low", "open", "raw_open", "high", "raw_high"]] *= 0.68

    # 3) Find first month-end in eval range and inject a +3.5% opening gap on GAP_D next session
    eval_start_dt = dates[235]
    eval_end_dt = dates[-1]
    me_mask = pd.Series(dates).dt.to_period("M") != pd.Series(dates).shift(-1).dt.to_period("M")
    eval_mes = [i for i, flag in enumerate(me_mask) if flag and 235 <= i < len(dates) - 2]
    if eval_mes:
        g_idx = eval_mes[0] + 1
        uni["GAP_D"].loc[g_idx, ["open", "raw_open"]] = uni["GAP_D"].loc[g_idx - 1, "close"] * 1.045
        uni["GAP_D"].loc[g_idx, ["high", "raw_high"]] = uni["GAP_D"].loc[g_idx, "open"] * 1.01
        # Upper circuit lock on CIRC_E at same open
        c_px = uni["CIRC_E"].loc[g_idx - 1, "close"] * 1.20
        uni["CIRC_E"].loc[g_idx, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = c_px

    return uni, bench, eval_start_dt.strftime("%Y-%m-%d"), eval_end_dt.strftime("%Y-%m-%d")


def test_instrumented_replay_matches_untouched_backtest_engine():
    uni, bench, s_dt, e_dt = _make_synthetic_market()
    for cap in (100_000.0, 50_000.0):
        cfg = BacktestConfig(
            initial_capital=cap,
            portfolio_size=4,
            max_open_positions=4,
            rebalance_hold_rank_buffer=400,
            execution_approach="APPROACH_3",
            unaffordable_policy="TRY_NEXT",
            min_turnover_50d=0.0,
            min_price=0.0,
            enforce_pit_universe=False,
            pit_top_n_liquidity=0,
            deduct_annual_tax=True,
            tax_model="india_fy",
            missing_held_bar_policy="write_off",
            fractional_entitlement_policy="floor_no_cash",
            unverified_share_action_policy="ignore",
        )
        gt_strat = TrendMomentumPITStrategy(config=cfg, benchmark=bench, use_regime=True)
        gt_metrics, gt_trades, gt_orders, gt_execs, gt_nav = BacktestEngine(config=cfg, strategy=gt_strat).run(
            universe=uni, eval_start_date=s_dt, eval_end_date=e_dt, save_results=False
        )
        res = ac.run_parity_checked_replay(
            universe_raw=uni,
            benchmark=bench,
            config=cfg,
            eval_start_date=s_dt,
            eval_end_date=e_dt,
        )
        parity = res["parity"]
        assert parity["passed"] is True, f"Parity failed for cap={cap}: {parity}"
        assert abs(res["metrics"]["ending_nav"] - gt_metrics["ending_nav"]) < 1e-9
        assert len(res["orders"]) == len(gt_orders)
        assert len(res["executions"]) == len(gt_execs)
        assert len(res["trades"]) == len(gt_trades)
        assert not res["decision_df"].empty
        assert not res["candidate_df"].empty


def test_causal_indicator_and_ranking_no_future_leak():
    uni, bench, s_dt, e_dt = _make_synthetic_market()
    t_cut = pd.Timestamp(s_dt) + pd.Timedelta(days=35)
    uni_cut = {s: df[df["date"] <= t_cut].copy() for s, df in uni.items()}
    uni_mut = {s: df.copy() for s, df in uni.items()}
    for s, df in uni_mut.items():
        m = df["date"] > t_cut
        df.loc[m, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] *= 2.75
        df.loc[m, "volume"] *= 9.0
        df.loc[m, "turnover"] *= 24.75

    cfg = BacktestConfig(min_turnover_50d=0.0, min_price=0.0)
    f_cut = ac.build_champion_universe_indicators(uni_cut, bench[bench.index <= t_cut], cfg)
    f_mut = ac.build_champion_universe_indicators(uni_mut, bench, cfg)

    dec_dt = f_cut["LEAD_A"][f_cut["LEAD_A"]["date"] <= t_cut]["date"].max()
    strat = TrendMomentumPITStrategy(config=cfg, benchmark=bench[bench.index <= t_cut], use_regime=True)
    sel_cut = strat.select_entry_candidates(f_cut, dec_dt, {}, cfg)
    strat_mut = TrendMomentumPITStrategy(config=cfg, benchmark=bench, use_regime=True)
    sel_mut = strat_mut.select_entry_candidates(f_mut, dec_dt, {}, cfg)

    assert list(sel_cut["symbol"]) == list(sel_mut["symbol"])
    for col in ("ema100", "supertrend_dir", "mom_6m", "raw_mom_6m", "vol_6m", "adt50m"):
        a = f_cut["LEAD_A"][col].to_numpy(float)
        b = f_mut["LEAD_A"][f_mut["LEAD_A"]["date"] <= t_cut][col].to_numpy(float)
        np.testing.assert_allclose(a, b, rtol=1e-12, atol=1e-12, equal_nan=True)


def test_blocker_precedence_mutually_exclusive_sums_to_total():
    # Minimal deterministic fixture covering all 9 missed + 3 captured lifecycle states
    gt_ep = pd.DataFrame([
        {"episode_id": "E_P1|10", "symbol": "E_P1", "base_sess": 10, "base_date": "2023-01-10", "base_entry_fill": 100.0, "first_target_sess": 60, "first_target_date": "2023-03-20", "horizon_end_sess": 263, "horizon_end_date": "2024-01-10", "ep_max_mult_raw": 2.4},
        {"episode_id": "E_B5|10", "symbol": "E_B5", "base_sess": 10, "base_date": "2023-01-10", "base_entry_fill": 100.0, "first_target_sess": 60, "first_target_date": "2023-03-20", "horizon_end_sess": 263, "horizon_end_date": "2024-01-10", "ep_max_mult_raw": 2.2},
        {"episode_id": "E_B2|10", "symbol": "E_B2", "base_sess": 10, "base_date": "2023-01-10", "base_entry_fill": 100.0, "first_target_sess": 60, "first_target_date": "2023-03-20", "horizon_end_sess": 263, "horizon_end_date": "2024-01-10", "ep_max_mult_raw": 2.3},
        {"episode_id": "E_B9|10", "symbol": "E_B9", "base_sess": 10, "base_date": "2023-01-10", "base_entry_fill": 100.0, "first_target_sess": 15, "first_target_date": "2023-01-17", "horizon_end_sess": 263, "horizon_end_date": "2024-01-10", "ep_max_mult_raw": 2.1},
    ])
    # Date mapping: sess 20 = bull dec date (E_B5 passes rank 22 -> B5; E_P1 rank 3 -> filled; E_B2 rank 4 -> unaffordable; E_B9 target at sess 15 so sess 20 is POST-target!)
    date_to_sess = {pd.Timestamp("2023-01-31"): 20, pd.Timestamp("2023-02-28"): 40}
    cand_df = pd.DataFrame([
        # E_P1: rank 3 -> FILLED
        {"decision_date": pd.Timestamp("2023-01-31"), "exec_date": pd.Timestamp("2023-02-01"), "symbol": "E_P1", "is_bear": False, "is_held": False, "new_elig": True, "tm_rank_overall": 3, "tm_rank_new": 3, "replay_status": "FILLED", "fail_tech_sub": "", "fail_liq_sub": "", "ext_ema100_pct": 12.0, "nominal_close": 110.0, "adt50m": 2e8, "hist_n": 300, "supertrend_dir": 1, "mom_6m": 2.0, "vol_6m": 0.3},
        # E_B5: failed EMA on Jan 31, PASSED on Feb 28 at rank 22 -> MUST be B5 (highest stage reached), NOT B6!
        {"decision_date": pd.Timestamp("2023-01-31"), "exec_date": pd.Timestamp("2023-02-01"), "symbol": "E_B5", "is_bear": False, "is_held": False, "new_elig": False, "tm_rank_overall": np.nan, "tm_rank_new": np.nan, "replay_status": "NOT_ELIGIBLE", "fail_tech_sub": "EMA100_103", "fail_liq_sub": "", "ext_ema100_pct": 1.0, "nominal_close": 102.0, "adt50m": 2e8, "hist_n": 300, "supertrend_dir": 1, "mom_6m": 1.1, "vol_6m": 0.3},
        {"decision_date": pd.Timestamp("2023-02-28"), "exec_date": pd.Timestamp("2023-03-01"), "symbol": "E_B5", "is_bear": False, "is_held": False, "new_elig": True, "tm_rank_overall": 22, "tm_rank_new": 18, "replay_status": "RANK_OUTSIDE_TOP15", "fail_tech_sub": "", "fail_liq_sub": "", "ext_ema100_pct": 8.0, "nominal_close": 108.0, "adt50m": 2e8, "hist_n": 320, "supertrend_dir": 1, "mom_6m": 1.4, "vol_6m": 0.3},
        # E_B2: rank 4 -> SKIPPED_UNAFFORDABLE_PRICE
        {"decision_date": pd.Timestamp("2023-01-31"), "exec_date": pd.Timestamp("2023-02-01"), "symbol": "E_B2", "is_bear": False, "is_held": False, "new_elig": True, "tm_rank_overall": 4, "tm_rank_new": 4, "replay_status": "SKIPPED_UNAFFORDABLE_PRICE", "fail_tech_sub": "", "fail_liq_sub": "", "ext_ema100_pct": 10.0, "nominal_close": 8000.0, "adt50m": 2e8, "hist_n": 300, "supertrend_dir": 1, "mom_6m": 1.9, "vol_6m": 0.25},
        # E_B9: only seen on Jan 31 (sess 20 > first_target_sess 15) -> post-target must NOT count as pre-target!
        {"decision_date": pd.Timestamp("2023-01-31"), "exec_date": pd.Timestamp("2023-02-01"), "symbol": "E_B9", "is_bear": False, "is_held": False, "new_elig": True, "tm_rank_overall": 1, "tm_rank_new": 1, "replay_status": "FILLED", "fail_tech_sub": "", "fail_liq_sub": "", "ext_ema100_pct": 45.0, "nominal_close": 210.0, "adt50m": 2e8, "hist_n": 300, "supertrend_dir": 1, "mom_6m": 3.0, "vol_6m": 0.4},
    ])
    dec_df = pd.DataFrame([
        {"decision_date": pd.Timestamp("2023-01-31"), "sess_idx": 20, "is_bear": False, "is_catchup": False},
        {"decision_date": pd.Timestamp("2023-02-28"), "sess_idx": 40, "is_bear": False, "is_catchup": False},
    ])
    trades_df = pd.DataFrame([
        {"symbol": "E_P1", "entry_date": "2023-02-01", "exit_date": "2023-12-01", "entry_price": 100.0, "entry_fill_price": 100.1, "exit_price": 230.0, "exit_fill_price": 229.5, "shares": 60, "net_pnl": 7700.0, "exit_reason": "STRUCTURAL_EMA100"},
    ])
    ep_attr = ac.attribute_episodes_to_replay(
        gt_episodes=gt_ep,
        cand_df=cand_df,
        dec_df=dec_df,
        trades_df=trades_df,
        exec_df=pd.DataFrame(),
        open_positions_end={},
        universe_raw={},
        date_to_sess=date_to_sess,
    )
    assert len(ep_attr) == 4
    by_ep = ep_attr.set_index("episode_id")["primary_bucket"].to_dict()
    assert by_ep["E_P1|10"] == "P1_CAPTURED_2X_PLUS"
    assert by_ep["E_B5|10"] == "B5_RANKED_OUTSIDE_TOP15"
    assert by_ep["E_B2|10"] == "B2_EXEC_UNAFFORDABLE_PRICE"
    assert by_ep["E_B9|10"] == "B9_CADENCE_NO_SCHEDULED_DATE"

    funnel_df, blocker_df = ac.build_funnel_and_blocker_tables(ep_attr, "SYNTH_TEST")
    assert int(blocker_df["episodes"].sum()) == len(ep_attr)
    assert int(funnel_df.loc[funnel_df["stage"] == "F0_GT_EPISODES_10CR_252D_2X", "episodes"].iloc[0]) == len(ep_attr)


def test_analyze_exits_and_reentry_handles_whipsaw_and_avoided_drop():
    dates = pd.bdate_range("2023-01-02", periods=300, freq="B")
    d2s = {pd.Timestamp(d): i for i, d in enumerate(dates)}
    # Sym A: rallies +120% after EMA100 exit; Sym B: crashes -40% after exit
    df_a = pd.DataFrame({
        "date": dates,
        "close": np.linspace(100.0, 260.0, len(dates)),
        "raw_close": np.linspace(100.0, 260.0, len(dates)),
        "price_adjustment_factor": np.ones(len(dates)),
    })
    px_b = np.concatenate([np.full(40, 100.0), np.linspace(100.0, 50.0, len(dates) - 40)])
    df_b = pd.DataFrame({
        "date": dates,
        "close": px_b,
        "raw_close": px_b,
        "price_adjustment_factor": np.ones(len(dates)),
    })
    trades = pd.DataFrame([
        {"symbol": "A", "entry_date": dates[5].strftime("%Y-%m-%d"), "exit_date": dates[25].strftime("%Y-%m-%d"), "hold_days": 28, "exit_reason": "STRUCTURAL_EMA100", "entry_fill_price": 100.0, "exit_fill_price": 110.0, "net_pnl": 1000.0},
        {"symbol": "A", "entry_date": dates[120].strftime("%Y-%m-%d"), "exit_date": dates[200].strftime("%Y-%m-%d"), "hold_days": 110, "exit_reason": "STRUCTURAL_EMA100", "entry_fill_price": 160.0, "exit_fill_price": 210.0, "net_pnl": 5000.0},
        {"symbol": "B", "entry_date": dates[5].strftime("%Y-%m-%d"), "exit_date": dates[40].strftime("%Y-%m-%d"), "hold_days": 49, "exit_reason": "STRUCTURAL_EMA100", "entry_fill_price": 100.0, "exit_fill_price": 95.0, "net_pnl": -500.0},
    ])
    gt_ep = pd.DataFrame([{"episode_id": "A|5", "symbol": "A"}])
    sum_df, pt_df = ac.analyze_exits_and_reentry(trades, pd.DataFrame(), gt_ep, {"A": df_a, "B": df_b}, d2s)
    assert len(pt_df) == 3
    a_first = pt_df[(pt_df["symbol"] == "A")].iloc[0]
    b_row = pt_df[(pt_df["symbol"] == "B")].iloc[0]
    assert a_first["reentered_within_1y"] == True
    assert b_row["avoided_126d_loss"] == True
    assert not sum_df.empty


def test_position_peak_mult_is_split_and_bonus_invariant():
    # Mirrors BSE 3:1 bonus during hold: adjusted close flat ~2400 -> 2750 -> 2333,
    # factor jumps 1/3 -> 1.0, BacktestEngine entry_fill already adjusted from 7200 -> 2400.
    dates = pd.bdate_range("2025-05-12", periods=6, freq="B")
    df = pd.DataFrame({
        "date": dates,
        "close": [2400.0, 2500.0, 2750.0, 2600.0, 2400.0, 2333.0],
        "raw_close": [7200.0, 7500.0, 2750.0, 2600.0, 2400.0, 2333.0],
        "price_adjustment_factor": [1.0 / 3.0, 1.0 / 3.0, 1.0, 1.0, 1.0, 1.0],
    })
    pk = ac._position_peak_mult("BSE_SYN", dates[0], dates[-1], 2400.0, {"BSE_SYN": df})
    assert abs(pk - (2750.0 / 2400.0)) < 1e-6
