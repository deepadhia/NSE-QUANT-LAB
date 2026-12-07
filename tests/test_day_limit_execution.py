"""
test_day_limit_execution.py -- Unit & Parity Tests for NSE Tick Rounding, DAY-Limit Fills,
PrevClose Sizing, and Raw Price vs. Slippage Decoupling.
"""

from decimal import Decimal
import numpy as np
import pandas as pd
import pytest

from nse_quant_lab.config import BacktestConfig, PaperTradingConfig
from nse_quant_lab.engine import BacktestEngine
from nse_quant_lab.holidays import is_trading_day
from nse_quant_lab.paper.manager import PaperTradingManager
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from test_backtest_paper_parity import ParityMockDb


def _assert_valid_nse_tick(px: float) -> None:
    from nse_quant_lab.execution import nse_tick_size

    tick = Decimal(str(nse_tick_size(px)))
    val = Decimal(str(round(px, 4)))
    assert val % tick == Decimal("0"), f"Price {px} is not on NSE tick {tick}"


def test_round_to_nse_tick_all_brackets_and_directions():
    from nse_quant_lab.execution import nse_tick_size, round_to_nse_tick

    assert nse_tick_size(71.06) == 0.01
    assert nse_tick_size(249.99) == 0.01
    assert nse_tick_size(250.00) == 0.05
    assert nse_tick_size(999.95) == 0.05
    assert nse_tick_size(1000.00) == 0.05
    assert nse_tick_size(1000.10) == 0.10
    assert nse_tick_size(5000.00) == 0.10
    assert nse_tick_size(5000.50) == 0.50
    assert nse_tick_size(10000.00) == 0.50
    assert nse_tick_size(10001.00) == 1.00
    assert nse_tick_size(20000.00) == 1.00
    assert nse_tick_size(20005.00) == 5.00

    # 2026-12-07 +2% caps rounded down
    assert round_to_nse_tick(71.06 * 1.02, "down") == 72.48
    assert round_to_nse_tick(413.45 * 1.02, "down") == 421.70
    assert round_to_nse_tick(439.90 * 1.02, "down") == 448.65
    assert round_to_nse_tick(245.10 * 1.02, "down") == 250.00
    assert round_to_nse_tick(958.50 * 1.02, "down") == 977.65

    # Sell floor / upper rounding & bracket tests
    assert round_to_nse_tick(413.41, "up") == 413.45
    assert round_to_nse_tick(1250.12, "up") == 1250.20
    assert round_to_nse_tick(6200.20, "up") == 6200.50
    assert round_to_nse_tick(15000.40, "nearest") == 15000.00
    assert round_to_nse_tick(25003.00, "nearest") == 25005.00

    with pytest.raises(ValueError):
        round_to_nse_tick(0.0, "down")
    with pytest.raises(ValueError):
        round_to_nse_tick(100.0, "sideways")


def test_resolve_buy_limit_fill_open_only_vs_day_limit():
    from nse_quant_lab.execution import resolve_buy_limit_fill

    # Strict open_only
    assert resolve_buy_limit_fill(415.70, 406.05, 421.70, "open_only") == (415.70, "FILLED_OPEN")
    assert resolve_buy_limit_fill(422.85, 420.15, 421.70, "open_only") == (None, "SKIPPED_GAP_LIMIT_EXCEEDED")

    # DAY-limit Pre-Open AMO semantics
    assert resolve_buy_limit_fill(415.70, 406.05, 421.70, "day_limit") == (415.70, "PREOPEN_FILL")
    assert resolve_buy_limit_fill(422.85, 420.15, 421.70, "day_limit") == (421.70, "INTRADAY_FADE_FILL")
    assert resolve_buy_limit_fill(422.85, 421.70, 421.70, "day_limit") == (421.70, "INTRADAY_FADE_FILL")
    assert resolve_buy_limit_fill(425.00, 422.00, 421.70, "day_limit") == (None, "SKIPPED_LOW_ABOVE_CAP")


def test_prev_close_sizing_matches_2026_12_07_quantities():
    from nse_quant_lab.execution import calc_prev_close_buy_shares, round_to_nse_tick

    expected = {
        "CUPID": (439.90, 11),
        "SHREEJISPG": (929.70, 5),
        "SBC": (71.06, 70),
        "TFCILTD": (174.60, 28),
        "GCSL": (869.55, 5),
        "RATNAVEER": (480.05, 10),
        "SETL": (413.45, 12),
        "MBAPL": (194.99, 25),
        "KRISHANA": (245.10, 20),
        "SONACOMS": (958.50, 5),
    }
    for sym, (prev_close, exp_qty) in expected.items():
        lim = round_to_nse_tick(prev_close * 1.02, "down")
        qty = calc_prev_close_buy_shares(
            slot_budget=5000.0,
            prev_close=prev_close,
            limit_px=lim,
            amo_cash_reserve_pct=0.0,
            fees_buffer_pct=0.002,
        )
        assert qty == exp_qty, f"{sym}: expected {exp_qty}, got {qty}"

    # With 2% cash reserve (Rs 4,900 effective budget), SBC sizes conservatively lower
    assert calc_prev_close_buy_shares(5000.0, 71.06, 72.48, amo_cash_reserve_pct=0.02, fees_buffer_pct=0.002) == 68


def _build_gap_and_fade_market():
    raw_dates = pd.bdate_range("2023-01-02", periods=320)
    dates = pd.DatetimeIndex([d for d in raw_dates if is_trading_day(d.strftime("%Y-%m-%d"))])[:275]
    n_days = len(dates)
    bench = pd.Series(1000.0 * np.exp(np.linspace(0.0, 0.25, n_days)), index=dates)

    # Identify first month-end execution session after >=226 history bars
    rebal_dec_idx = next(
        i for i in range(230, n_days - 2) if dates[i + 1].month != dates[i].month
    )
    exec_idx = rebal_dec_idx + 1

    # Stock A: opens <= cap (+0.5%), tests prev_close vs open sizing difference at ~Rs 71
    c_a = 50.0 * np.exp(np.linspace(0.0, 0.3514, n_days))
    df_a = pd.DataFrame({
        "date": dates,
        "open": c_a,
        "high": c_a * 1.01,
        "low": c_a * 0.99,
        "close": c_a,
        "volume": 3_000_000.0,
        "turnover": c_a * 3_000_000.0,
        "series": "EQ",
    })
    prev_a = float(df_a.loc[rebal_dec_idx, "close"])
    df_a.loc[exec_idx, "open"] = round(prev_a * 1.015, 2)  # < +2% cap, but shifts open-sized qty
    df_a.loc[exec_idx, "high"] = round(prev_a * 1.025, 2)
    df_a.loc[exec_idx, "low"] = round(prev_a * 0.995, 2)

    # Stock B: opens +2.4% (> +2% cap), then fades intraday to +0.5% (Low <= cap -> INTRADAY_FADE_FILL)
    c_b = 300.0 * np.exp(np.linspace(0.0, 0.32, n_days))
    df_b = pd.DataFrame({
        "date": dates,
        "open": c_b,
        "high": c_b * 1.01,
        "low": c_b * 0.99,
        "close": c_b,
        "volume": 3_000_000.0,
        "turnover": c_b * 3_000_000.0,
        "series": "EQ",
    })
    prev_b = float(df_b.loc[rebal_dec_idx, "close"])
    df_b.loc[exec_idx, "open"] = round(prev_b * 1.024, 2)
    df_b.loc[exec_idx, "high"] = round(prev_b * 1.03, 2)
    df_b.loc[exec_idx, "low"] = round(prev_b * 1.005, 2)

    # Stock C: opens +4.0% and Low stays +3.0% (> +2% cap -> SKIPPED_LOW_ABOVE_CAP)
    c_c = 200.0 * np.exp(np.linspace(0.0, 0.29, n_days))
    df_c = pd.DataFrame({
        "date": dates,
        "open": c_c,
        "high": c_c * 1.01,
        "low": c_c * 0.99,
        "close": c_c,
        "volume": 3_000_000.0,
        "turnover": c_c * 3_000_000.0,
        "series": "EQ",
    })
    prev_c = float(df_c.loc[rebal_dec_idx, "close"])
    df_c.loc[exec_idx, "open"] = round(prev_c * 1.04, 2)
    df_c.loc[exec_idx, "high"] = round(prev_c * 1.045, 2)
    df_c.loc[exec_idx, "low"] = round(prev_c * 1.03, 2)

    return {"LEAD_A": df_a, "FADE_B": df_b, "RUN_C": df_c}, bench, dates[rebal_dec_idx], dates[exec_idx], dates[-1]


def test_day_limit_prev_close_parity_and_raw_tick_decoupling():
    universe, bench, d_dec, d_exec, _ = _build_gap_and_fade_market()
    start_str = d_dec.strftime("%Y-%m-%d")
    end_str = d_exec.strftime("%Y-%m-%d")

    # 1. Baseline open_only skips FADE_B and RUN_C
    cfg_open = BacktestConfig(
        initial_capital=15_000.0,
        portfolio_size=3,
        max_open_positions=3,
        rebalance_hold_rank_buffer=300,
        execution_approach="APPROACH_3",
        unaffordable_policy="TRY_NEXT",
        execution_mode="open_only",
        sizing_basis="open",
        slippage_model="flat",
        slippage_pct=0.0,
        min_turnover_50d=0.0,
        min_price=0.0,
        enforce_pit_universe=False,
    )
    strat_open = TrendMomentumPITStrategy(cfg_open, benchmark=bench)
    _, _, orders_open, execs_open, _ = BacktestEngine(strat_open, cfg_open).run(universe, start_str, end_str)
    assert "FADE_B" not in set(execs_open["symbol"])
    assert "SKIPPED_GAP_LIMIT_EXCEEDED" in set(orders_open["status"])

    # 2. day_limit + prev_close fills LEAD_A (PREOPEN_FILL) and FADE_B (INTRADAY_FADE_FILL at tick cap), skips RUN_C
    cfg_day = BacktestConfig(
        initial_capital=15_000.0,
        portfolio_size=3,
        max_open_positions=3,
        rebalance_hold_rank_buffer=300,
        execution_approach="APPROACH_3",
        unaffordable_policy="TRY_NEXT",
        execution_mode="day_limit",
        sizing_basis="prev_close",
        slippage_model="flat",
        slippage_pct=0.0015,  # 15 bps modeled separately from raw_fill_price
        min_turnover_50d=0.0,
        min_price=0.0,
        enforce_pit_universe=False,
    )
    strat_day = TrendMomentumPITStrategy(cfg_day, benchmark=bench)
    _, _, orders_day, execs_day, nav_day = BacktestEngine(strat_day, cfg_day).run(universe, start_str, end_str)

    buys = execs_day[execs_day["action"] == "BUY"].set_index("symbol")
    assert "LEAD_A" in buys.index
    assert "FADE_B" in buys.index
    assert "RUN_C" not in buys.index

    assert buys.loc["LEAD_A", "fill_type"] == "PREOPEN_FILL"
    assert buys.loc["FADE_B", "fill_type"] == "INTRADAY_FADE_FILL"
    _assert_valid_nse_tick(float(buys.loc["FADE_B", "raw_fill_price"]))
    assert buys.loc["FADE_B", "raw_fill_price"] == buys.loc["FADE_B", "raw_price"]
    assert buys.loc["LEAD_A", "slippage_bps"] == pytest.approx(15.0)
    assert "SKIPPED_LOW_ABOVE_CAP" in set(orders_day["status"])

    # 3. Causal paper replay matches BacktestEngine shares & raw_fill_price 1-for-1
    db = ParityMockDb()
    p_cfg = PaperTradingConfig(
        strategy_id="parity_day_limit",
        initial_capital=15_000.0,
        portfolio_size=3,
        max_open_positions=3,
        rebalance_hold_rank_buffer=300,
        execution_approach="APPROACH_3",
        unaffordable_policy="TRY_NEXT",
        execution_mode="day_limit",
        sizing_basis="prev_close",
        slippage_model="flat",
        slippage_pct=0.0015,
        min_turnover_50d=0.0,
        min_price=0.0,
        enforce_pit_universe=False,
        telegram_enabled=False,
    )
    mgr = PaperTradingManager(TrendMomentumPITStrategy(p_cfg, benchmark=bench), p_cfg, db)
    mgr.initialize_portfolio()

    # Step up through execution session only (causal slices)
    u_dec = {s: df[df["date"] <= d_dec].copy() for s, df in universe.items()}
    sig_res = mgr.generate_post_market_signals(u_dec, d_dec)
    assert len(sig_res["buys"]) >= 2

    u_exec = {s: df[df["date"] <= d_exec].copy() for s, df in universe.items()}
    mgr.execute_morning_fills(u_exec, d_exec)

    paper_execs = {e["symbol"]: e for e in db.executions.docs if e["action"] == "BUY"}
    assert set(paper_execs.keys()) == {"LEAD_A", "FADE_B"}
    for sym in ("LEAD_A", "FADE_B"):
        assert paper_execs[sym]["shares"] == int(buys.loc[sym, "shares"])
        assert paper_execs[sym]["raw_fill_price"] == pytest.approx(float(buys.loc[sym, "raw_fill_price"]))
        assert paper_execs[sym]["fill_type"] == buys.loc[sym, "fill_type"]


def test_resting_day_limit_retains_at_0916_and_settles_at_eod():
    """Live 09:16 quote with open > cap must stay PENDING_OPEN (RESTING_DAY_LIMIT), then fade-fill on EOD bar."""
    universe, bench, d_dec, d_exec, _ = _build_gap_and_fade_market()
    db = ParityMockDb()
    p_cfg = PaperTradingConfig(
        strategy_id="resting_day_limit",
        initial_capital=15_000.0,
        portfolio_size=3,
        max_open_positions=3,
        rebalance_hold_rank_buffer=300,
        execution_approach="APPROACH_3",
        unaffordable_policy="TRY_NEXT",
        execution_mode="day_limit",
        sizing_basis="prev_close",
        slippage_model="flat",
        slippage_pct=0.0,
        min_turnover_50d=0.0,
        min_price=0.0,
        enforce_pit_universe=False,
        telegram_enabled=False,
    )
    mgr = PaperTradingManager(TrendMomentumPITStrategy(p_cfg, benchmark=bench), p_cfg, db)
    mgr.initialize_portfolio()

    u_dec = {s: df[df["date"] <= d_dec].copy() for s, df in universe.items()}
    mgr.generate_post_market_signals(u_dec, d_dec)

    def _morning_quote(sym):
        row = universe[sym][universe[sym]["date"] == d_exec].iloc[0]
        op = float(row["open"])
        # Simulate 09:16 IST before FADE_B's intraday dip occurred
        low_0916 = op if sym == "FADE_B" else float(row["low"])
        return {
            "open": op,
            "high": op,
            "low": low_0916,
            "ltp": op,
            "ask": op,
            "bid": op,
            "ts": d_exec.strftime("%Y-%m-%dT09:16:00+05:30"),
        }

    # Morning run must fill LEAD_A, retain FADE_B as RESTING_DAY_LIMIT, retain RUN_C as RESTING_DAY_LIMIT
    db.strategies.update_one({"strategy_id": "resting_day_limit", "mode": "paper"}, {"$set": {"is_catchup_session": True}})
    mgr.quote_provider = _morning_quote
    mgr.execute_morning_fills(u_dec, d_exec)
    fade_ord = next(o for o in db.orders.docs if o["symbol"] == "FADE_B" and o["action"] == "BUY")
    assert fade_ord["status"] == "PENDING_OPEN"
    assert fade_ord.get("note") == "RESTING_DAY_LIMIT"
    assert db.strategies.find_one({"strategy_id": "resting_day_limit", "mode": "paper"})["is_catchup_session"] is True

    # EOD settlement with completed bars fills FADE_B as INTRADAY_FADE_FILL and skips RUN_C
    u_eod = {s: df[df["date"] <= d_exec].copy() for s, df in universe.items()}
    mgr.execute_morning_fills(u_eod, d_exec)
    fade_exec = next(e for e in db.executions.docs if e["symbol"] == "FADE_B" and e["action"] == "BUY")
    run_ord = next(o for o in db.orders.docs if o["symbol"] == "RUN_C" and o["action"] == "BUY")
    assert fade_exec["fill_type"] == "INTRADAY_FADE_FILL"
    assert run_ord["status"] == "SKIPPED_LOW_ABOVE_CAP"
    assert db.strategies.find_one({"strategy_id": "resting_day_limit", "mode": "paper"})["catchup_eligible"] is False


def test_day_limit_live_quote_uses_official_open_even_when_0916_ask_exceeds_cap():
    """SETL 2026-12-07 regression: Open 415.70 <= Cap 421.70 while 09:17 ask=422.85 > Cap must PREOPEN_FILL at 415.70."""
    universe, bench, d_dec, d_exec, _ = _build_gap_and_fade_market()
    u_dec = {s: df[df["date"] <= d_dec].copy() for s, df in universe.items()}
    prev_c = float(u_dec["LEAD_A"].iloc[-1]["close"])
    cap_px = round(prev_c * 1.02, 2)
    nse_open = round(prev_c * 1.005, 2)
    spike_ask = round(cap_px + 2.00, 2)  # ask spiked past +2% cap by 09:16 IST, after pre-open matched at nse_open

    db = ParityMockDb()
    cfg = PaperTradingConfig(
        strategy_id="preopen_uses_official_open",
        initial_capital=15_000.0,
        portfolio_size=1,
        max_open_positions=1,
        rebalance_hold_rank_buffer=100,
        execution_approach="APPROACH_3",
        unaffordable_policy="TRY_NEXT",
        execution_mode="day_limit",
        sizing_basis="prev_close",
        slippage_model="flat",
        slippage_pct=0.0,
        round_limit_to_tick=True,
        min_turnover_50d=0.0,
        min_price=0.0,
        enforce_pit_universe=False,
        telegram_enabled=False,
    )
    mgr = PaperTradingManager(TrendMomentumPITStrategy(cfg, benchmark=bench), cfg, db)
    mgr.initialize_portfolio()
    mgr.generate_post_market_signals(u_dec, d_dec)

    mgr.quote_provider = lambda sym: {
        "open": nse_open,
        "high": spike_ask,
        "low": spike_ask,  # even if intraday tick above cap at 09:16 snapshot
        "ltp": spike_ask,
        "ask": spike_ask,
        "bid": nse_open,
        "ts": d_exec.strftime("%Y-%m-%dT09:16:00+05:30"),
    }
    res = mgr.execute_morning_fills(u_dec, d_exec)
    assert len(res["fills"]) == 1
    assert res["fills"][0]["fill_type"] == "PREOPEN_FILL"
    assert res["fills"][0]["raw_price"] == pytest.approx(nse_open)


def test_day_limit_sell_live_quote_uses_official_open_even_when_0916_bid_differs():
    """Symmetric SELL Pre-Open AMO path: day_limit SELL reads settled ohlc.open rather than 09:16 continuous bid."""
    universe, bench, d_dec, d_exec, _ = _build_gap_and_fade_market()
    u_dec = {s: df[df["date"] <= d_dec].copy() for s, df in universe.items()}
    nse_open = 104.00
    low_bid = 101.25  # continuous bid dropped after pre-open match

    db = ParityMockDb()
    cfg = PaperTradingConfig(
        strategy_id="preopen_sell_official_open",
        initial_capital=15_000.0,
        portfolio_size=1,
        max_open_positions=1,
        rebalance_hold_rank_buffer=100,
        execution_approach="APPROACH_3",
        unaffordable_policy="TRY_NEXT",
        execution_mode="day_limit",
        sizing_basis="prev_close",
        slippage_model="flat",
        slippage_pct=0.0,
        round_limit_to_tick=True,
        min_turnover_50d=0.0,
        min_price=0.0,
        enforce_pit_universe=False,
        telegram_enabled=False,
    )
    mgr = PaperTradingManager(TrendMomentumPITStrategy(cfg, benchmark=bench), cfg, db)
    mgr.initialize_portfolio()
    db.positions.docs.append({
        "strategy_id": cfg.strategy_id,
        "mode": "paper",
        "symbol": "LEAD_A",
        "shares": 10,
        "entry_price": 100.0,
        "entry_fill_price": 100.0,
        "entry_date": d_dec.strftime("%Y-%m-%d"),
        "entry_outlay": 1000.0,
        "entry_fees": 2.0,
        "last_close": 102.0,
        "market_value": 1020.0,
        "unrealized_pnl": 20.0,
    })
    db.orders.docs.append({
        "order_id": f"ORD_SELL_{cfg.strategy_id}_{d_dec.strftime('%Y-%m-%d')}_LEAD_A",
        "strategy_id": cfg.strategy_id,
        "mode": "paper",
        "symbol": "LEAD_A",
        "action": "SELL",
        "shares": 10,
        "price": 102.0,
        "order_type": "EXIT_AT_OPEN",
        "status": "PENDING_OPEN",
        "reason": "EMA100_EXIT",
        "signal_date": d_dec.strftime("%Y-%m-%d"),
    })
    mgr.quote_provider = lambda sym: {
        "open": nse_open,
        "high": nse_open,
        "low": low_bid,
        "ltp": low_bid,
        "ask": low_bid + 0.10,
        "bid": low_bid,
        "ts": d_exec.strftime("%Y-%m-%dT09:16:00+05:30"),
        "lower_circuit": 80.0,
        "upper_circuit": 130.0,
    }
    res = mgr.execute_morning_fills(u_dec, d_exec)
    sells = [f for f in res["fills"] if f["action"] == "SELL"]
    assert len(sells) == 1
    assert sells[0]["raw_price"] == pytest.approx(nse_open)
