"""Generic fixed-R research entry point must not need chart-pattern signals."""
import pandas as pd
import numpy as np
import pytest

from research.technical_patterns_2026_12.fixed_r_execution import (
    FixedRSignal, build_exchange_timeline, evaluate_fixed_r_signal,
)
from research.technical_patterns_2026_12.test_swing_stage_a import fixture, cfg
from research.technical_patterns_2026_12.swing_stage_a import attempt_entry as frozen_attempt, simulate as frozen_simulate
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy


def test_arbitrary_causal_signal_uses_frozen_next_open_and_stop_first_rules():
    frame, _, _ = fixture()
    frame.loc[261, ["high", "low"]] = [111., 95.]
    signal = FixedRSignal("TEST", frame.date.iloc[259], 96.)
    timeline = build_exchange_timeline(frame.date)
    result = evaluate_fixed_r_signal(frame, signal, timeline,
                                     TrendMomentumPITStrategy(config=cfg()), cfg(), 2)
    assert result["entry"]["status"] == "FILLED"
    assert result["entry"]["entry_date"] == frame.date.iloc[260]
    assert result["outcome"]["exit_reason"] == "STOP"
    assert result["outcome"]["ambiguous"]


def test_generic_entry_point_rejects_unsupported_target_and_missing_market_session():
    frame, _, _ = fixture()
    signal = FixedRSignal("TEST", frame.date.iloc[259], 96.)
    strategy = TrendMomentumPITStrategy(config=cfg())
    with pytest.raises(ValueError, match="2R or 3R"):
        evaluate_fixed_r_signal(frame, signal, build_exchange_timeline(frame.date), strategy, cfg(), 4)
    missing = frame.drop(index=260).reset_index(drop=True)
    result = evaluate_fixed_r_signal(missing, signal, build_exchange_timeline(frame.date), strategy, cfg(), 2)
    assert result["entry"]["status"] == "MISSING_EXCHANGE_BAR"


def test_unverified_split_is_not_reported_as_realized_profit():
    frame, _, _ = fixture()
    frame["share_action_verified"] = False
    frame.loc[261, ["raw_open", "raw_high", "raw_low", "raw_close", "price_adjustment_factor"]] = [50., 54., 49.5, 54., 2.]
    frame.loc[261, ["open", "high", "low", "close"]] = [100., 108., 99., 108.]
    signal = FixedRSignal("TEST", frame.date.iloc[259], 96.)
    result = evaluate_fixed_r_signal(frame, signal, build_exchange_timeline(frame.date),
                                     TrendMomentumPITStrategy(config=cfg()), cfg(), 2)
    assert result["outcome"]["status"] == "UNVERIFIED_ACTION"
    assert "net_pnl" not in result["outcome"]


def test_generic_core_matches_frozen_stage_a_execution_on_arbitrary_signal():
    from research.technical_patterns_2026_12.fixed_r_core import attempt_entry, simulate
    from research.technical_patterns_2026_12.fixed_r_execution import prepare_execution_frame
    frame, _, _ = fixture()
    frame.loc[261, ["high", "low"]] = [110., 95.]
    d = prepare_execution_frame(frame)
    timeline = build_exchange_timeline(frame.date)
    rec = {"symbol": "TEST", "signal_i": 259, "signal_date": frame.date.iloc[259], "stop_adjusted": 96.}
    strategy = TrendMomentumPITStrategy(config=cfg())
    old = frozen_attempt(d, rec, timeline, strategy, cfg())
    new = attempt_entry(d, rec, timeline, strategy, cfg())
    assert old["status"] == new["status"] == "FILLED"
    for key in ("entry_fill", "shares", "buy_fee", "initial_r", "notional"):
        assert np.isclose(old[key], new[key])
    old_exit = frozen_simulate(d, old, 2, timeline, strategy, cfg())
    new_exit = simulate(d, new, 2, timeline, strategy, cfg())
    assert old_exit["exit_reason"] == new_exit["exit_reason"] == "STOP"
    for key in ("exit_nominal_fill", "exit_fee", "net_pnl", "net_r", "hold_sessions"):
        assert np.isclose(old_exit[key], new_exit[key])


def test_unverified_action_between_signal_and_entry_is_not_economic_result():
    frame, _, _ = fixture()
    frame["share_action_verified"] = False
    frame.loc[260:, ["raw_open", "raw_high", "raw_low", "raw_close"]] /= 2
    frame.loc[260:, "price_adjustment_factor"] = 2.
    signal = FixedRSignal("TEST", frame.date.iloc[259], 96.)
    result = evaluate_fixed_r_signal(frame, signal, build_exchange_timeline(frame.date),
                                     TrendMomentumPITStrategy(config=cfg()), cfg(), 2)
    assert result["entry"]["status"] == "FILLED"
    assert result["outcome"]["status"] == "UNVERIFIED_ACTION"


@pytest.mark.parametrize("null_val", [np.nan, None, pd.NA])
def test_null_verification_rejected_signal_to_entry_holding_and_on_exit(null_val):
    strategy = TrendMomentumPITStrategy(config=cfg())

    # 1. Null share_action_verified between signal (259) and entry (260)
    f_entry, _, _ = fixture()
    f_entry["share_action_verified"] = pd.Series(True, index=f_entry.index, dtype=object)
    f_entry.loc[260, "share_action_verified"] = null_val
    f_entry.loc[260:, ["raw_open", "raw_high", "raw_low", "raw_close"]] /= 2
    f_entry.loc[260:, "price_adjustment_factor"] = 2.
    sig = FixedRSignal("TEST", f_entry.date.iloc[259], 96.)
    res_entry = evaluate_fixed_r_signal(f_entry, sig, build_exchange_timeline(f_entry.date), strategy, cfg(), 2)
    assert res_entry["outcome"]["status"] == "UNVERIFIED_ACTION"

    # 2. Null share_action_verified during holding period (262, before exit at 264)
    f_hold, _, _ = fixture()
    f_hold["share_action_verified"] = pd.Series(True, index=f_hold.index, dtype=object)
    f_hold.loc[262, "share_action_verified"] = null_val
    f_hold.loc[262:, ["raw_open", "raw_high", "raw_low", "raw_close"]] /= 2
    f_hold.loc[262:, "price_adjustment_factor"] = 2.
    f_hold.loc[264, ["high", "low"]] = [101., 95.]  # exit at 264
    res_hold = evaluate_fixed_r_signal(f_hold, sig, build_exchange_timeline(f_hold.date), strategy, cfg(), 2)
    assert res_hold["outcome"]["status"] == "UNVERIFIED_ACTION"

    # 3. Null share_action_verified right ON exit bar (262)
    f_exit, _, _ = fixture()
    f_exit["share_action_verified"] = pd.Series(True, index=f_exit.index, dtype=object)
    f_exit.loc[262, "share_action_verified"] = null_val
    f_exit.loc[262:, ["raw_open", "raw_high", "raw_low", "raw_close"]] /= 2
    f_exit.loc[262:, "price_adjustment_factor"] = 2.
    f_exit.loc[262, ["high", "low"]] = [101., 95.]  # STOP hit on exact corporate action exit bar 262
    res_exit = evaluate_fixed_r_signal(f_exit, sig, build_exchange_timeline(f_exit.date), strategy, cfg(), 2)
    assert res_exit["outcome"]["status"] == "UNVERIFIED_ACTION"


def test_open_exit_mae_mfe_excludes_post_exit_intraday_extremes():
    # Entry at 260 open=100; time exit at 300 open=102; bar 300 plunges intraday to low=60, high=150
    frame, _, _ = fixture()
    frame["share_action_verified"] = True
    frame.loc[300, ["open", "raw_open", "high", "raw_high", "low", "raw_low", "close", "raw_close"]] = [
        102., 102., 150., 150., 60., 60., 70., 70.
    ]
    sig = FixedRSignal("TEST", frame.date.iloc[259], 96.)
    res = evaluate_fixed_r_signal(frame, sig, build_exchange_timeline(frame.date),
                                TrendMomentumPITStrategy(config=cfg()), cfg(), 2)
    out = res["outcome"]
    assert out["exit_reason"] == "TIME_40_OPEN"
    # Before bar 300, lows=99, highs=101; bar 300 open=102 -> MAE >= -2%, MFE <= +3% (never -40% / +50%)
    assert out["mae_pct"] > -5.0
    assert out["mfe_pct"] < 5.0
    assert res["execution_semantics"]["executable_order_certified"] is False


def test_lower_circuit_deferral_on_entry_day_touch_and_time_exit():
    strategy = TrendMomentumPITStrategy(config=cfg())
    sig = FixedRSignal("TEST", fixture()[0].date.iloc[259], 96.)

    # 1. Entry-day touch (260 low=95 <= stop=96) -> queued 261 open, locked down on 261 -> defers to 262
    f1, _, _ = fixture()
    f1["share_action_verified"] = True
    f1.loc[260, "low"] = 95.
    f1.loc[261, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = 90.
    f1.loc[262, ["open", "raw_open", "high", "raw_high", "low", "raw_low", "close", "raw_close"]] = [
        88., 88., 91., 91., 87., 87., 89., 89.
    ]
    r1 = evaluate_fixed_r_signal(f1, sig, build_exchange_timeline(f1.date), strategy, cfg(), 2)
    assert r1["outcome"]["status"] == "FILLED"
    assert r1["outcome"]["circuit_deferred_days"] == 1
    assert r1["outcome"]["exit_date"] == f1.date.iloc[262]
    assert "LOCK_DEFERRED" in r1["outcome"]["exit_reason"]

    # 2. Time 40 open (300) locked down -> defers to 301
    f2, _, _ = fixture()
    f2["share_action_verified"] = True
    f2.loc[300, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = 90.
    f2.loc[301, ["open", "raw_open", "high", "raw_high", "low", "raw_low", "close", "raw_close"]] = [
        88., 88., 91., 91., 87., 87., 89., 89.
    ]
    r2 = evaluate_fixed_r_signal(f2, sig, build_exchange_timeline(f2.date), strategy, cfg(), 2)
    assert r2["outcome"]["status"] == "FILLED"
    assert r2["outcome"]["circuit_deferred_days"] == 1
    assert r2["outcome"]["exit_date"] == f2.date.iloc[301]
    assert "LOCK_DEFERRED" in r2["outcome"]["exit_reason"]


def test_missing_held_bar_terminal_histories_and_post_stop_mae_exclusion():
    strategy = TrendMomentumPITStrategy(config=cfg())

    # 1. Missing held bar inside holding period -> MISSING_HELD_BAR
    f1, _, _ = fixture()
    sig = FixedRSignal("TEST", f1.date.iloc[259], 96.)
    f_miss = f1.drop(index=270).reset_index(drop=True)
    r_miss = evaluate_fixed_r_signal(f_miss, sig, build_exchange_timeline(f1.date), strategy, cfg(), 2)
    assert r_miss["outcome"]["status"] == "MISSING_HELD_BAR"

    # 2. Terminal history ending before 40 sessions -> CENSORED_PANEL_END
    f2, _, _ = fixture(n=280)
    r_end = evaluate_fixed_r_signal(f2, FixedRSignal("TEST", f2.date.iloc[259], 96.),
                                    build_exchange_timeline(f2.date), strategy, cfg(), 2)
    assert r_end["outcome"]["status"] == "CENSORED_PANEL_END"

    # 3. Entry-day touch on last panel bar -> CENSORED_ENTRY_DAY_TOUCH
    f3, _, _ = fixture(n=261)
    f3.loc[260, "low"] = 95.
    r_edt = evaluate_fixed_r_signal(f3, FixedRSignal("TEST", f3.date.iloc[259], 96.),
                                    build_exchange_timeline(f3.date), strategy, cfg(), 2)
    assert r_edt["outcome"]["status"] == "CENSORED_ENTRY_DAY_TOUCH"

    # 4. Lower-circuit deferral extending beyond timeline -> CENSORED_CIRCUIT
    f4, _, _ = fixture(n=301)
    f4.loc[300, ["open", "high", "low", "close", "raw_open", "raw_high", "raw_low", "raw_close"]] = 90.
    r_circ = evaluate_fixed_r_signal(f4, FixedRSignal("TEST", f4.date.iloc[259], 96.),
                                     build_exchange_timeline(f4.date), strategy, cfg(), 2)
    assert r_circ["outcome"]["status"] == "CENSORED_CIRCUIT"

    # 5. Intraday STOP at 96 does not leak post-stop low=60 into MAE
    f5, _, _ = fixture()
    f5.loc[262, ["open", "raw_open", "high", "raw_high", "low", "raw_low"]] = [99., 99., 101., 101., 60., 60.]
    r_stop = evaluate_fixed_r_signal(f5, sig, build_exchange_timeline(f5.date), strategy, cfg(), 2)
    assert r_stop["outcome"]["exit_reason"] == "STOP"
    assert r_stop["outcome"]["mae_pct"] >= -4.5  # bounded at stop=96 (-4%), not -40% post-stop low=60
