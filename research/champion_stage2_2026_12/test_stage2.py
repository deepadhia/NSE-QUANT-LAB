"""TDD tests for Stage 2 Combined Champion Improvement Research (`champion_stage2_2026_12`)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_DIR = Path(__file__).resolve().parent
S1_DIR = REPO_ROOT / "research" / "champion_winner_attribution_2026_12"
for p in (str(REPO_ROOT), str(REPO_ROOT / "src"), str(STUDY_DIR), str(S1_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
import stage2_core as s2


def test_stage1_corrections_blocker_and_horizon_bounds():
    dates = pd.bdate_range("2023-01-02", periods=60, freq="B")
    d2s = {pd.Timestamp(d): 500 + i for i, d in enumerate(dates)}

    # Sym HORIZ: split-invariant in-horizon 1.4x, terminal at h_end +30%, exits later at +150%
    df_horiz = pd.DataFrame({
        "date": dates,
        "close": np.concatenate([np.linspace(100.0, 140.0, 20), np.linspace(140.0, 130.0, 15), np.linspace(132.0, 250.0, 25)]),
        "raw_close": np.concatenate([np.linspace(300.0, 420.0, 20), np.linspace(140.0, 130.0, 15), np.linspace(132.0, 250.0, 25)]),
        "price_adjustment_factor": np.concatenate([np.full(20, 1.0 / 3.0), np.ones(40)]),
    })
    uni_raw = {"HORIZ": df_horiz}

    gt_ep = pd.DataFrame([
        # Participated pre-target (`en_s=505 < first_target_sess=520`), h_end=534 (dates[34], close=130 -> +30%), exits at dates[55] (~233 -> +133%)
        {"episode_id": "HORIZ|502", "symbol": "HORIZ", "base_sess": 502, "base_date": dates[2], "base_entry_fill": 100.0, "first_target_sess": 520, "horizon_end_sess": 534, "horizon_end_date": dates[34], "ep_max_mult_raw": 2.2},
        # Filled AT target open (`exec_sess=520 == first_target_sess=520`), decided at sess 519 -> P0_FILLED_AT_TARGET_OPEN
        {"episode_id": "AT_TGT|500", "symbol": "AT_TGT", "base_sess": 500, "base_date": dates[0], "base_entry_fill": 100.0, "first_target_sess": 520, "horizon_end_sess": 545, "horizon_end_date": dates[45], "ep_max_mult_raw": 2.3},
        # Unheld Top-15 (`tm_rank_new=6`) but overall `#19` crowded by held stocks -> B5A
        {"episode_id": "CROWD|500", "symbol": "CROWD", "base_sess": 500, "base_date": dates[0], "base_entry_fill": 100.0, "first_target_sess": 530, "horizon_end_sess": 550, "horizon_end_date": dates[50], "ep_max_mult_raw": 2.1},
        # Never Top-15 either way (`tm_rank_new=24`, `tm_rank_overall=32`) -> B5B
        {"episode_id": "OUTRANK|500", "symbol": "OUTRANK", "base_sess": 500, "base_date": dates[0], "base_entry_fill": 100.0, "first_target_sess": 530, "horizon_end_sess": 550, "horizon_end_date": dates[50], "ep_max_mult_raw": 2.1},
    ])

    trades_df = pd.DataFrame([
        # On HORIZ, exit date factor=1.0 -> entry_fill_price on exit basis = 100.0 (after 3:1 bonus at i=20)
        {"symbol": "HORIZ", "entry_date": dates[5].strftime("%Y-%m-%d"), "exit_date": dates[55].strftime("%Y-%m-%d"), "entry_price": 100.0, "entry_fill_price": 100.0, "exit_price": 233.0, "exit_fill_price": 233.0, "shares": 60, "net_pnl": 7980.0, "exit_reason": "STRUCTURAL_EMA100"},
        {"symbol": "AT_TGT", "entry_date": dates[20].strftime("%Y-%m-%d"), "exit_date": dates[40].strftime("%Y-%m-%d"), "entry_price": 200.0, "entry_fill_price": 200.0, "exit_price": 240.0, "exit_fill_price": 240.0, "shares": 25, "net_pnl": 1000.0, "exit_reason": "STRUCTURAL_EMA100"},
    ])
    cand_df = pd.DataFrame([
        {"decision_date": dates[4], "exec_date": dates[5], "symbol": "HORIZ", "is_catchup": False, "is_bear": False, "is_held": False, "new_elig": True, "tm_rank_overall": 3.0, "tm_rank_new": 3.0, "replay_status": "FILLED", "open_slots_before_buys": 3, "fail_tech_sub": "", "fail_liq_sub": "", "ext_ema100_pct": 8.0, "nominal_close": 100.0, "adt50m": 2e8, "hist_n": 300, "supertrend_dir": 1, "mom_6m": 2.0, "vol_6m": 0.3},
        {"decision_date": dates[19], "exec_date": dates[20], "symbol": "AT_TGT", "is_catchup": False, "is_bear": False, "is_held": False, "new_elig": True, "tm_rank_overall": 4.0, "tm_rank_new": 4.0, "replay_status": "FILLED", "open_slots_before_buys": 2, "fail_tech_sub": "", "fail_liq_sub": "", "ext_ema100_pct": 12.0, "nominal_close": 195.0, "adt50m": 2e8, "hist_n": 300, "supertrend_dir": 1, "mom_6m": 2.0, "vol_6m": 0.3},
        {"decision_date": dates[10], "exec_date": dates[11], "symbol": "CROWD", "is_catchup": False, "is_bear": False, "is_held": False, "new_elig": True, "tm_rank_overall": 19.0, "tm_rank_new": 6.0, "replay_status": "RANK_OUTSIDE_TOP15", "open_slots_before_buys": 1, "fail_tech_sub": "", "fail_liq_sub": "", "ext_ema100_pct": 10.0, "nominal_close": 110.0, "adt50m": 2e8, "hist_n": 300, "supertrend_dir": 1, "mom_6m": 1.4, "vol_6m": 0.3},
        {"decision_date": dates[10], "exec_date": dates[11], "symbol": "OUTRANK", "is_catchup": False, "is_bear": False, "is_held": False, "new_elig": True, "tm_rank_overall": 32.0, "tm_rank_new": 24.0, "replay_status": "RANK_OUTSIDE_TOP15", "open_slots_before_buys": 1, "fail_tech_sub": "", "fail_liq_sub": "", "ext_ema100_pct": 10.0, "nominal_close": 110.0, "adt50m": 2e8, "hist_n": 300, "supertrend_dir": 1, "mom_6m": 1.1, "vol_6m": 0.3},
    ])
    dec_df = pd.DataFrame([
        {"decision_date": dates[4], "sess_idx": 504, "is_bear": False, "is_catchup": False, "open_slots": 3},
        {"decision_date": dates[10], "sess_idx": 510, "is_bear": False, "is_catchup": False, "open_slots": 1},
        {"decision_date": dates[19], "sess_idx": 519, "is_bear": False, "is_catchup": False, "open_slots": 2},
    ])

    corr = s2.build_corrected_stage1_episode_attribution(
        gt_episodes=gt_ep,
        cand_df=cand_df,
        dec_df=dec_df,
        trades_df=trades_df,
        open_positions_end={},
        universe_raw=uni_raw,
        date_to_sess=d2s,
    )
    by_ep = corr.set_index("episode_id").to_dict("index")
    assert by_ep["AT_TGT|500"]["corrected_bucket"] == "P0_FILLED_AT_TARGET_OPEN"
    assert by_ep["CROWD|500"]["corrected_bucket"] == "B5A_TOP15_NEW_CROWDED_OUT"
    assert by_ep["OUTRANK|500"]["corrected_bucket"] == "B5B_NEVER_TOP15_ANY"

    h = by_ep["HORIZ|502"]
    assert h["corrected_bucket"] == "P2_EXITED_EARLY_OR_IN_HORIZON_NON_2X"
    assert h["exited_beyond_horizon"] == True
    assert abs(h["in_horizon_peak_mult"] - 1.40) < 0.02
    assert abs(h["ep_terminal_ret_pct"] - 30.0) < 1.0
    assert abs(h["full_trade_ret_pct"] - 133.0) < 1.0


def test_exit_observability_censored_and_open_reentry():
    dates = pd.bdate_range("2025-01-01", periods=100, freq="B")
    ex_dates = np.array([pd.Timestamp(d) for d in dates])
    # Ended stock (data disappears after day 20), still-open re-entered stock (exits day 15, re-enters day 50 -> open)
    df_end = pd.DataFrame({
        "date": dates[:21],
        "close": np.full(21, 100.0),
        "raw_close": np.full(21, 100.0),
        "price_adjustment_factor": np.ones(21),
    })
    df_open_re = pd.DataFrame({
        "date": dates,
        "close": np.linspace(100.0, 175.0, 100),
        "raw_close": np.linspace(100.0, 175.0, 100),
        "price_adjustment_factor": np.ones(100),
    })
    trades_df = pd.DataFrame([
        {"symbol": "ENDED", "entry_date": dates[5].strftime("%Y-%m-%d"), "exit_date": dates[20].strftime("%Y-%m-%d"), "hold_days": 21, "exit_reason": "RESEARCH_WRITE_OFF_DATA_ENDED", "entry_fill_price": 100.0, "exit_fill_price": 0.0, "net_pnl": -5000.0},
        {"symbol": "REOPEN", "entry_date": dates[2].strftime("%Y-%m-%d"), "exit_date": dates[15].strftime("%Y-%m-%d"), "hold_days": 18, "exit_reason": "STRUCTURAL_EMA100", "entry_fill_price": 100.0, "exit_fill_price": 110.0, "net_pnl": 500.0},
    ])
    open_end = {"REOPEN": {"symbol": "REOPEN", "entry_date": dates[50], "shares": 50, "entry_fill_price": 135.0}}

    pt = s2.build_exchange_exit_observability(
        trades_df=trades_df,
        open_positions_end=open_end,
        universe_raw={"ENDED": df_end, "REOPEN": df_open_re},
        exchange_dates=ex_dates,
        horizons=(20, 60),
    )
    by_s = pt.set_index("symbol").to_dict("index")
    # Ended stock MUST be marked censored/ended (NEVER negative avoided loss!)
    assert by_s["ENDED"]["status_20d"] == "ENDED_SYMBOL_NO_FUTURE_BARS"
    assert pd.isna(by_s["ENDED"]["ret_obs_20d_pct"])
    assert by_s["ENDED"]["status_60d"] == "ENDED_SYMBOL_NO_FUTURE_BARS"
    # REOPEN closed trade re-entered via open_positions_end -> counted!
    assert by_s["REOPEN"]["reentered_any"] == True
    assert by_s["REOPEN"]["reentry_is_open_at_end"] == True
    assert by_s["REOPEN"]["status_60d"] == "OBS_COMPLETE"


def test_track_a_fair_ranking_common_valid_and_full_budget_cash():
    # Two decision dates; date 2 has only 2 stocks (< K=3) and 1 missing R2 score + 1 exec_ok=False
    d1, d2 = pd.Timestamp("2023-01-31"), pd.Timestamp("2023-02-28")
    cand = pd.DataFrame([
        # d1: 3 stocks, A highest R0, B missing R2, C failed exec
        {"date": d1, "symbol": "A", "r0_score": 3.0, "r1_score": 0.30, "r2_score": 80.0, "adt50m": 2e8, "ext_ema100_pct": 10.0},
        {"date": d1, "symbol": "B", "r0_score": 2.0, "r1_score": 0.40, "r2_score": np.nan, "adt50m": 2e8, "ext_ema100_pct": 12.0},
        {"date": d1, "symbol": "C", "r0_score": 1.0, "r1_score": 0.20, "r2_score": 90.0, "adt50m": 2e8, "ext_ema100_pct": 8.0},
        # d2: same issuer A repeated + D (< K=3 slots -> 1 unfilled slot earns 0.0% cash!)
        {"date": d2, "symbol": "A", "r0_score": 3.0, "r1_score": 0.35, "r2_score": 85.0, "adt50m": 2e8, "ext_ema100_pct": 11.0},
        {"date": d2, "symbol": "D", "r0_score": 1.5, "r1_score": 0.25, "r2_score": 70.0, "adt50m": 2e8, "ext_ema100_pct": 9.0},
    ])
    out = pd.DataFrame([
        {"symbol": "A", "date": d1, "sess_idx": 10, "exec_ok": True, "ret_write_off_60d": 0.30, "ret_mature_60d": 0.30, "mae_60d": -0.02, "mfe_high_60d": 0.35, "touch_2x_252d": 0.0, "ret_write_off_252d": 0.50, "ret_mature_252d": 0.50},
        {"symbol": "B", "date": d1, "sess_idx": 10, "exec_ok": True, "ret_write_off_60d": 0.15, "ret_mature_60d": 0.15, "mae_60d": -0.05, "mfe_high_60d": 0.20, "touch_2x_252d": 0.0, "ret_write_off_252d": 0.20, "ret_mature_252d": 0.20},
        {"symbol": "C", "date": d1, "sess_idx": 10, "exec_ok": False, "ret_write_off_60d": np.nan, "ret_mature_60d": np.nan, "mae_60d": np.nan, "mfe_high_60d": np.nan, "touch_2x_252d": np.nan, "ret_write_off_252d": np.nan, "ret_mature_252d": np.nan},
        {"symbol": "A", "date": d2, "sess_idx": 30, "exec_ok": True, "ret_write_off_60d": 0.60, "ret_mature_60d": 0.60, "mae_60d": -0.01, "mfe_high_60d": 0.65, "touch_2x_252d": 1.0, "ret_write_off_252d": 1.20, "ret_mature_252d": 1.20},
        {"symbol": "D", "date": d2, "sess_idx": 30, "exec_ok": True, "ret_write_off_60d": -0.10, "ret_mature_60d": -0.10, "mae_60d": -0.12, "mfe_high_60d": 0.02, "touch_2x_252d": 0.0, "ret_write_off_252d": -0.10, "ret_mature_252d": -0.10},
    ])
    res = s2.evaluate_track_a_universe_suite(
        pool_df=cand,
        outcomes_df=out,
        universe_label="TEST_U",
        budgets=(3,),
        horizons=(60, 252),
    )
    sum_df = res["summary_df"]
    # For R0 (ALL_ELIGIBLE K=3, 2 dates -> 6 full-budget slots):
    # intended = 3 (d1) + 2 (d2) = 5; 1 failed (C), 4 filled (0.30, 0.15, 0.60, -0.10 -> sum 0.95)
    # filled mean = 0.95/4 = 23.75%; full_budget mean = 0.95 / (2*3) = 15.833%
    r0_all = sum_df[(sum_df["score"] == "R0") & (sum_df["cohort"] == "ALL_ELIGIBLE") & (sum_df["budget_k"] == 3) & (sum_df["horizon_d"] == 60)].iloc[0]
    assert r0_all["intended_picks_n"] == 5
    assert r0_all["budget_slots_total"] == 6
    assert r0_all["filled_picks_n"] == 4
    assert r0_all["failed_exec_n"] == 1
    assert abs(r0_all["filled_mean_wo_pct"] - 23.75) < 0.01
    assert abs(r0_all["full_budget_mean_wo_pct"] - 15.833) < 0.02

    # Dedup summary removes repeat pick A at d2 (gap=20 < 60 -> 1 unique A non-overlapping for H=60!)
    ded = res["dedup_df"]
    r0_d = ded[(ded["score"] == "R0") & (ded["cohort"] == "ALL_ELIGIBLE") & (ded["budget_k"] == 3) & (ded["horizon_d"] == 60)].iloc[0]
    assert r0_d["nonoverlap_picks_n"] == 3  # A(d1), B(d1), D(d2) -> A(d2) dropped!
    assert r0_d["equal_issuer_n"] == 3


def test_track_b_exit_hysteresis_e0_e1_e2():
    dates = pd.bdate_range("2024-01-01", periods=30, freq="B")
    # Sym W: entry at i=2 (open=102). At i=4, close=97 < ema100=100 (and 97 >= 0.97*100=97 -> wait 97.5 so NOT <0.97*ema),
    # then recovers to 130 through i=25, drops sharply at i=26 (<90) so all exit.
    ema = np.full(30, 100.0)
    close = np.full(30, 108.0)
    close[4] = 98.0  # single day < ema100, >= 0.97*ema100 -> E0 exits i=5 open, E1/E2 survive!
    close[5:25] = np.linspace(105.0, 135.0, 20)
    close[25:] = 90.0  # deep crash < 0.97*ema100 -> E0 already out, E2 exits i=26, E1 waits i=26 (2 closes at 25,26 -> exits i=27)
    opn = close.copy()
    opn[0] = 100.0
    df_w = pd.DataFrame({
        "symbol": "W", "date": dates, "series": "EQ",
        "open": opn, "high": np.maximum(opn, close) * 1.01, "low": np.minimum(opn, close) * 0.99, "close": close,
        "raw_open": opn, "raw_high": np.maximum(opn, close) * 1.01, "raw_low": np.minimum(opn, close) * 0.99, "raw_close": close,
        "ema100": ema, "adt_prev": np.full(30, 2e8), "sig_prev": np.full(30, 0.02),
        "price_adjustment_factor": np.ones(30), "share_action_verified": np.ones(30, dtype=bool),
        "split_ratio": np.ones(30), "bonus_ratio": np.ones(30),
    })
    entries = [{
        "symbol": "W", "entry_date": dates[2], "entry_raw_price": opn[2],
        "entry_fill_price": opn[2] * 1.001, "shares": 50,
        "total_entry_outlay": 50 * opn[2] * 1.002,
        "buy_fees": {"stt": 5.0, "total": 10.0}, "entry_slip_loss": 5.0,
        "price_adjustment_factor": 1.0,
    }]
    cfg = BacktestConfig(deduct_annual_tax=False, missing_held_bar_policy="write_off", fractional_entitlement_policy="floor_no_cash", unverified_share_action_policy="ignore")
    from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
    strat = TrendMomentumPITStrategy(config=cfg, benchmark=pd.Series(15000.0, index=dates), use_regime=False)
    out = s2.simulate_paired_exit_paths(
        positions=entries,
        universe_ind={"W": df_w},
        strategy=strat,
        config=cfg,
        eval_end_date=dates[-1],
    )
    by_m = out.set_index("exit_mode").to_dict("index")
    assert pd.Timestamp(by_m["E0_NATIVE"]["exit_date"]) == dates[5]
    assert pd.Timestamp(by_m["E2_THREE_PCT_EMA100"]["exit_date"]) == dates[26]
    assert pd.Timestamp(by_m["E1_TWO_CLOSE_EMA100"]["exit_date"]) == dates[27]


def test_track_c_vacant_slot_no_double_count_and_dp_fees():
    dates = pd.bdate_range("2023-06-01", periods=25, freq="B")  # spans 4 Fridays inside June
    # Provide 210 benchmark warmup sessions prior to June so SMA200 is defined and strictly Bull
    b_warm = pd.bdate_range(end=dates[0] - pd.Timedelta(days=1), periods=210, freq="B")
    all_b_dates = b_warm.append(dates)
    bench = pd.Series(np.full(len(all_b_dates), 15000.0), index=all_b_dates)
    sma200 = bench.rolling(200, min_periods=200).mean()

    closes = np.full(25, 100.0)
    closes[18:] = 85.0  # trigger EMA100 exit inside window so DP charge Rs 14.75 realizes cleanly
    df_c = pd.DataFrame({
        "symbol": "CAND", "date": dates, "series": "EQ",
        "open": closes, "high": closes * 1.02, "low": closes * 0.99, "close": closes,
        "raw_open": closes, "raw_high": closes * 1.02, "raw_low": closes * 0.99, "raw_close": closes,
        "ema100": np.full(25, 90.0), "supertrend_dir": np.ones(25, dtype=int), "mom_6m": np.full(25, 2.0),
        "adt50m": np.full(25, 2e8), "adt_prev": np.full(25, 2e8), "sig_prev": np.full(25, 0.015),
        "hist_n": np.full(25, 300), "price_adjustment_factor": np.ones(25),
    })
    daily_states = pd.DataFrame({
        "date": dates,
        "cash": np.full(25, 10_000.0),
        "nav": np.full(25, 100_000.0),
        "open_positions": np.full(25, 14),  # 1 vacant slot all month!
        "held_symbols": [set() for _ in dates],
    })
    sched_dates = {dates[0]}  # only 1st day was monthly scheduled
    cfg = BacktestConfig(portfolio_size=15, initial_capital=100_000.0, slippage_pct=0.0010, dp_charge_sell=14.75)
    from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
    strat = TrendMomentumPITStrategy(config=cfg, benchmark=bench, use_regime=True)
    res = s2.diagnose_vacant_slot_weekly(
        daily_states=daily_states,
        sched_decision_dates=sched_dates,
        universe_ind={"CAND": df_c},
        strategy=strat,
        bench=bench,
        bench_sma200=sma200,
        config=cfg,
        eval_end_date=dates[-1],
    )
    # Even though 4+ Bull Fridays had vacant=1, ONLY ONE weekly fill is allowed before next sched date (no double count!)
    assert res["summary"]["weekly_filled_trades_n"] == 1
    assert res["trades_df"].iloc[0]["sell_dp_charge"] == pytest.approx(14.75)
