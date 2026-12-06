"""Targeted synthetic defect-reproduction and parity tests for external/market-lab (read-only audit)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

EXT_ML = Path(__file__).resolve().parents[2] / "external" / "market-lab"
sys.path.insert(0, str(EXT_ML))

from lab import swing as SW  # noqa: E402
from lab import swing_pf as PF  # noqa: E402
from lab import swing_an as AN  # noqa: E402
from sm import smc as SMC  # noqa: E402
from sm import structure as ST  # noqa: E402


def _make_daily_df(n=450, surge_bar=None, surge_mult=1.40):
    dates = pd.bdate_range("2022-01-03", periods=n, tz="Asia/Kolkata")
    close = np.full(n, 100.0)
    # Build smooth uptrend: price rising gently so sma50 > sma200 and ema20 > sma50
    for i in range(1, n):
        close[i] = close[i - 1] * 1.0012
    opn = close * 0.998
    high = close * 1.01
    low = close * 0.99
    vol = np.full(n, 100000.0)
    if surge_bar is not None:
        # On day surge_bar (inside holding window), apply single-day jump/drop >35%
        close[surge_bar:] *= surge_mult
        opn[surge_bar + 1:] *= surge_mult
        high[surge_bar:] *= surge_mult
        low[surge_bar:] *= surge_mult
    return pd.DataFrame({"open": opn, "high": high, "low": low, "close": close, "volume": vol}, index=dates)


def _make_nifty(n=450):
    dates = pd.bdate_range("2022-01-03", periods=n, tz="Asia/Kolkata")
    c = np.linspace(15000.0, 22000.0, n)
    return pd.DataFrame(
        {"c": c, "sma200": pd.Series(c).rolling(200).mean().values, "roc63": pd.Series(c).pct_change(63).values * 100},
        index=[d.date() for d in dates],
    )


def test_swing_future_bad_bar_exclusion(tmp_path, monkeypatch):
    """Verify lab/swing.py drops trades AFTER follow() if a >35% daily move occurs during [ie..j]."""
    nifty = _make_nifty(450)
    # Base panel: 20-day breakout triggers without >35% move
    df_clean = _make_daily_df(450, surge_bar=None)
    # Force a breakout signal at bar 300 on clean and surged panels identically pre-signal
    for df in (df_clean,):
        pass
    df_surge = _make_daily_df(450, surge_bar=None)
    # Make bar 300 break above 20d high cleanly on both
    df_clean.iloc[300, df_clean.columns.get_loc("close")] = df_clean["high"].iloc[280:300].max() * 1.02
    df_clean.iloc[300, df_clean.columns.get_loc("high")] = df_clean["close"].iloc[300] * 1.005
    df_surge = df_clean.copy()
    # Inject a +45% jump AFTER entry (at bar 304) — causal observer at bar 300 cannot know bar 304 jumps >35%!
    df_surge.iloc[304:, df_surge.columns.get_loc("open")] *= 1.45
    df_surge.iloc[304:, df_surge.columns.get_loc("high")] *= 1.45
    df_surge.iloc[304:, df_surge.columns.get_loc("low")] *= 1.45
    df_surge.iloc[304:, df_surge.columns.get_loc("close")] *= 1.45

    monkeypatch.setattr(SW.B, "load", lambda sym, tf="1d": df_clean if sym == "CLEAN" else df_surge)
    rows_clean = [r for r in SW.run_symbol("CLEAN", nifty) if r[1] == "20-day breakout" and r[2] == "rr3_40"]
    rows_surge = [r for r in SW.run_symbol("SURGE", nifty) if r[1] == "20-day breakout" and r[2] == "rr3_40"]

    d301 = df_clean.index[301].date()
    assert any(r[3] == d301 for r in rows_clean), "Expected entry on day 301 in clean series"
    assert not any(r[3] == d301 for r in rows_surge), "Future +45% move on bar 304 retroactively erased the day-301 entry!"


def test_swing_same_close_exit_mr5_and_ema20():
    """Verify lab/swing.py executes mr5 and ema20 exits at day j's close c[j] using day j's closing indicator."""
    c = np.array([100.0, 95.0, 94.0, 93.0, 92.0, 91.0, 99.0])
    o = np.array([100.0, 96.0, 95.0, 94.0, 93.0, 92.0, 91.5])
    h = np.maximum(o, c) + 0.5
    l = np.minimum(o, c) - 0.5
    sma5 = pd.Series(c).rolling(5).mean().values
    ema20 = pd.Series(c).ewm(span=20, adjust=False).mean().values
    f = {
        "o": o, "h": h, "l": l, "c": c,
        "atr": np.full(len(c), 1.0), "sma5": sma5, "ema20": ema20, "n": len(c),
    }
    # At j=6: c[6]=99.0 > sma5[6]=93.8 -> mr5 closes and fills at exact c[6]=99.0 (same-day close!)
    j_mr, px_mr = SW.follow(f, ie=5, stop=80.0, mode="mr5")
    assert j_mr == 6 and px_mr == 99.0

    # For ema20: if c[6]=75.0 < ema20[6] (but l[6] > stop=70), fills at exact close c[6]=75.0
    c2 = np.array([100.0, 100.0, 100.0, 100.0, 100.0, 101.0, 75.0])
    f2 = {
        "o": np.full(7, 100.0), "h": np.full(7, 102.0), "l": np.full(7, 74.0), "c": c2,
        "atr": np.full(7, 1.0), "sma5": pd.Series(c2).rolling(5).mean().values,
        "ema20": pd.Series(c2).ewm(span=20, adjust=False).mean().values, "n": 7,
    }
    j_ema, px_ema = SW.follow(f2, ie=5, stop=70.0, mode="ema20")
    assert j_ema == 6 and px_ema == 75.0


def test_swing_pf_same_day_exit_cash_reuse_and_cost_basis():
    """Verify lab/swing_pf.py recycles day-d exit proceeds at day-d open and charges S.COST on entry notional."""
    d1, d2, d3 = pd.bdate_range("2024-01-02", periods=3).date
    O = pd.DataFrame({"AAA": [100.0, 120.0, 120.0], "BBB": [50.0, 100.0, 100.0]}, index=[d1, d2, d3])
    C = O.copy()
    # AAA enters d1 @ 100 and exits d2 @ 120 (gross=+20%); BBB enters d2 @ 100 with rs63=10
    trades = pd.DataFrame([
        {"sym": "AAA", "strat": "Test", "d_in": d1, "d_out": d2, "gross": 20.0, "rs63": 5.0},
        {"sym": "BBB", "strat": "Test", "d_in": d2, "d_out": d3, "gross": 0.0, "rs63": 10.0},
    ])
    # Single slot k=1, capital=100: AAA takes the sole slot on d1. On d2, AAA is popped FIRST, freeing cash and slot
    # BEFORE BBB enters at d2's open! Also exit cost = 1 * 100 * S.COST (based on entry 100, NOT exit 120!).
    eq, log = PF.simulate(trades, O, C, k=1, capital=100.0)
    assert len(log) == 2
    assert list(log["sym"]) == ["AAA", "BBB"], "AAA closing exit on d2 immediately funded BBB opening entry on d2!"
    expected_aaa_pnl = 1 * (120.0 - 100.0) - 1 * 100.0 * SW.COST
    assert np.isclose(log.iloc[0]["pnl"], expected_aaa_pnl)


def test_smc_future_candle_pruning_non_causal():
    """Verify sm/smc.py read() hides prior FVGs/Order Blocks once future candles fill/break them."""
    idx = pd.date_range("2025-01-01 09:15", periods=40, freq="5min", tz="Asia/Kolkata").tz_convert("UTC")
    # Build steady prices with an explicit bullish FVG at bars 10..12
    o = np.full(40, 100.0)
    h = np.full(40, 101.0)
    l = np.full(40, 99.0)
    c = np.full(40, 100.5)
    # Bar 10 high = 101, Bar 12 low = 105 -> Bullish FVG [101, 105] at bar 12
    o[12:], h[12:], l[12:], c[12:] = 105.5, 107.0, 105.0, 106.5
    df_pre_fill = pd.DataFrame({"open": o, "high": h, "low": l, "close": c, "volume": np.full(40, 1000.0)}, index=idx)

    # At bar 15 (truncated before fill), FVG [101, 105] is untouched and returned
    fvgs_before = [x for x in SMC.fvgs(df_pre_fill.iloc[:16]) if not x["filled"]]
    assert any(x["lo"] == 101.0 and x["hi"] == 105.0 for x in fvgs_before)

    # Now at bar 35, price crashes down through 100 (filling FVG); look at bar 12's historical FVG status!
    df_filled = df_pre_fill.copy()
    df_filled.iloc[35:, df_filled.columns.get_loc("low")] = 99.0
    fvgs_after = SMC.fvgs(df_filled)
    match = [x for x in fvgs_after if x["lo"] == 101.0 and x["hi"] == 105.0][0]
    assert match["filled"] is True, "Future bar 35 mutates bar 12's FVG 'filled' flag backward in time"

    # Verify causal swing confirmation in sm/structure.py DOES hold truncation invariance on confirmed_at <= T
    sw_trunc = ST.swings(df_filled.iloc[:20], n=3)
    sw_full = ST.swings(df_filled, n=3)
    t_cut = df_filled.index[19]
    conf_trunc = sw_trunc[sw_trunc["confirmed_at"] <= t_cut].reset_index(drop=True)
    conf_full = sw_full[sw_full["confirmed_at"] <= t_cut].reset_index(drop=True)
    pd.testing.assert_frame_equal(conf_trunc, conf_full)
