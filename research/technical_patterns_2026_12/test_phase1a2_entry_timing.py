"""Failure-oriented gates for the research-only timing comparison."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from phase1a2_entry_timing import attempt_fill, first_trigger, formation_events, evaluate_one, config
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from nse_quant_lab.strategies.minervini import MinerviniStrategy


def bars(n=90):
    date = pd.bdate_range("2023-01-02", periods=n)
    c = np.full(n, 100.0)
    return pd.DataFrame({"symbol": "TEST", "date": date, "series": "EQ", "open": c,
        "high": c + 1, "low": c - 1, "close": c, "raw_open": c, "raw_close": c,
        "volume": np.full(n, 1000000), "turnover": np.full(n, 1e9),
        "price_adjustment_factor": np.ones(n)})


def test_first_trigger_rejection_cannot_retry():
    df = bars()
    e = pd.DataFrame({"formation": [True, True], "formation_low": [90., 90.],
        "breakout": [None, None], "breakout_res": [np.nan, np.nan],
        "breakout_low": [np.nan, np.nan]}, index=[50, 51])
    i, _, _ = first_trigger(df, e, 50, "E01")
    assert i == 50
    df.loc[51, "raw_open"] = 110.0  # >2% opening gap
    result = attempt_fill(df, i, config(), TrendMomentumPITStrategy(config=config()))
    assert result["status"] == "GAP_CAP"
    assert result["entry_i"] is None


def test_retest_needs_later_close_and_not_future_open():
    df = bars()
    e = pd.DataFrame({"formation": [False], "formation_low": [np.nan],
        "breakout": ["VCP"], "breakout_res": [100.], "breakout_low": [90.]}, index=[50])
    assert first_trigger(df, e, 50, "E03")[0] == 51
    df.loc[52, "raw_open"] = 999.0
    assert first_trigger(df, e, 50, "E03")[0] == 51


def test_no_later_available_bar_fill_on_non_eq_or_missing():
    df = bars()
    df.loc[51, "series"] = "BE"
    r = attempt_fill(df, 50, config(), TrendMomentumPITStrategy(config=config()))
    assert r["status"] == "NON_EQ_OPEN"
    assert r["entry_i"] is None


def test_open_decision_ignores_complete_execution_day_ohlcv():
    df = bars()
    strat = TrendMomentumPITStrategy(config=config())
    a = attempt_fill(df, 50, config(), strat)
    altered = df.copy()
    altered.loc[51, ["high", "low", "close", "volume", "turnover"]] = [999., 1., 2., 1., 1.]
    b = attempt_fill(altered, 50, config(), strat)
    assert a == b


def test_formation_prefix_and_future_perturbation():
    df = bars(110)
    for i, x in [(28, 120), (37, 90), (46, 115), (55, 99), (64, 108)]:
        df.loc[i, "high"] = x + 1
        df.loc[i, "low"] = x - 1
        df.loc[i, "close"] = x
    a = formation_events(df.iloc[:80])
    assert a.formation.sum() > 0
    b = df.copy()
    b.loc[80:, ["high", "low", "close"]] *= 5
    full = formation_events(b)
    pd.testing.assert_frame_equal(a, full.loc[full.index < 80], check_dtype=False)


def test_real_nonempty_formation_prefix():
    panel = Path(__file__).resolve().parents[2] / "external/nse_archive/clean_panel_execution_v2.parquet"
    d = pd.read_parquet(panel, filters=[("symbol", "=", "RAMASTEEL")],
                        columns=["date", "open", "high", "low", "close", "volume"])
    d = d[(d.date >= "2022-01-01") & (d.date <= "2023-05-31")].reset_index(drop=True)
    cut = int((d.date <= "2023-03-06").sum())
    a = formation_events(d.iloc[:cut])
    assert len(a) and a.formation.sum() > 0
    b = d.copy()
    b.loc[cut:, ["high", "low", "close", "volume"]] *= 7
    full = formation_events(b)
    pd.testing.assert_frame_equal(a, full.loc[full.index < cut], check_dtype=False)


def test_production_empty_holdings_selector_is_repeatable_and_schedule_unique():
    d = bars(320)
    d["close"] = np.linspace(50., 150., len(d))
    for col in ("open", "raw_open", "raw_close"):
        d[col] = d.close
    d["high"] = d.close * 1.01
    d["low"] = d.close * .99
    bench = pd.Series(np.linspace(100., 200., len(d)), index=d.date)
    for cls in (TrendMomentumPITStrategy, MinerviniStrategy):
        strat = cls(config=config(), benchmark=bench)
        ind = strat.compute_indicators(d, config())
        universe = {"TEST": ind}
        date = d.date.iloc[-3]
        before = ind.copy(deep=True)
        a = strat.select_entry_candidates(universe, date, {}, config())
        b = strat.select_entry_candidates(universe, date, {}, config())
        pd.testing.assert_frame_equal(a, b)
        pd.testing.assert_frame_equal(ind, before)
        schedule = strat.get_rebalance_schedule(list(d.date), d.date.iloc[200], d.date.iloc[-1], config())
        assert len(schedule) == len(set(schedule.values()))
        assert all(ex > dec for ex, dec in schedule.items())


def test_missing_next_exchange_bar_is_rejected_not_delayed():
    full = bars(600)
    d = full.drop(index=251).reset_index(drop=True)
    rec = pd.Series({"strategy": "trend_momentum_pit", "symbol": "TEST",
                     "decision_date": full.date.iloc[250], "decision_idx": 250,
                     "selection_rank": 1})
    result = evaluate_one(rec, d, list(full.date), config(),
                          TrendMomentumPITStrategy(config=config()))
    assert result[0]["arm"] == "E00"
    assert result[0]["status"] == "MISSING_EXCHANGE_SESSION_BAR"
    assert pd.isna(result[0]["entry_date"])
