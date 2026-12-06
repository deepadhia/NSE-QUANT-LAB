"""Phase 1A.1 TDD Audit & Correctness Gates (reproduces A.1-A.9 defects and validates corrected pipeline)."""
from __future__ import annotations

import sys
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
PARQUET_PATH = ROOT / "external" / "nse_archive" / "clean_panel_execution_v2.parquet"

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "src"))

import pattern_detectors as pd_mod
import universe_and_outcomes as uo_mod


def _make_long_multi_pattern_ohlcv(n: int = 400) -> pd.DataFrame:
    """>=380-bar deterministic fixture that triggers NON-EMPTY 52WH, VCP_STRICT, VCP_RECENT_RES, and Triangle breakouts."""
    dates = pd.date_range("2021-01-04", periods=n, freq="B")
    close = np.full(n, 100.0)
    close[:60] = np.linspace(85.0, 110.0, 60)
    close[60:260] = 95.0 + 8.0 * np.sin(np.linspace(0, 8 * np.pi, 200))
    close[260:275] = np.linspace(105.0, 130.0, 15)
    # Wave 1: 130@275 -> 104@288 (-20%) -> 126@300
    close[275:289] = np.linspace(130.0, 104.0, 14)
    close[289:301] = np.linspace(104.0, 126.0, 12)
    # Wave 2: 113.4@313 (-10%) -> 125@325
    close[301:314] = np.linspace(126.0, 113.4, 13)
    close[314:326] = np.linspace(113.4, 125.0, 12)
    # Wave 3: 120@336 (-4%) -> coil 337..347
    close[326:337] = np.linspace(125.0, 120.0, 11)
    close[337:348] = np.linspace(120.5, 123.5, 11)
    close[348:351] = np.array([127.5, 128.5, 129.0])
    close[351:] = np.linspace(133.0, 180.0, n - 351)

    high = close * 1.008
    low = close * 0.992
    high[60] = 115.0
    high[275] = 130.5
    low[288] = 103.5
    high[300] = 126.2
    low[313] = 113.0
    high[325] = 125.2
    low[336] = 119.5
    high[348] = 128.0
    high[351] = 134.0

    vol = np.full(n, 400_000.0)
    vol[337:348] = 160_000.0
    vol[348] = 900_000.0
    vol[351] = 1_200_000.0

    return pd.DataFrame({
        "symbol": "FIX_LONG",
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
    })


def _naive_scalar_outcomes(df: pd.DataFrame, horizons=(21, 63), slip=0.002, panel_end=None, ended_grace_days=25, max_gap=10):
    """Brute-force scalar loop reference implementation for A.4 parity testing."""
    src = df.sort_values("date").reset_index(drop=True)
    n = len(src)
    dates = pd.to_datetime(src["date"]).to_numpy()
    trail5 = pd.Series(src["close"].to_numpy(float)).rolling(5, center=False, min_periods=1).median().to_numpy()
    ended_early = (pd.Timestamp(panel_end) - pd.Timestamp(dates[-1])).days > ended_grace_days if panel_end else False

    rows = []
    for i in range(n):
        j = i + 1
        exec_ok = (
            j < n
            and (pd.Timestamp(dates[j]) - pd.Timestamp(dates[i])).days <= max_gap
            and np.isfinite(src["open"].iloc[j])
            and src["open"].iloc[j] > 0
            and str(src["series"].iloc[j]) == "EQ"
        )
        fill = src["open"].iloc[j] * (1.0 + slip) if exec_ok else np.nan
        r = {"i": i, "exec_ok": exec_ok, "entry_fill": fill}
        for H in horizons:
            tag = f"{H}d"
            if not exec_ok:
                r[f"cens_{tag}"] = True
                r[f"ret_{tag}"] = np.nan
                r[f"max_trail5_{tag}"] = np.nan
                r[f"max_raw_{tag}"] = np.nan
                continue
            if j + H < n:
                r[f"cens_{tag}"] = False
                r[f"ended_{tag}"] = False
                r[f"ret_{tag}"] = src["close"].iloc[j + H] / fill - 1.0
                r[f"ret_wo_{tag}"] = r[f"ret_{tag}"]
                r[f"max_trail5_{tag}"] = float(np.max(trail5[j : j + H + 1]) / fill)
                r[f"max_raw_{tag}"] = float(np.max(src["close"].iloc[j : j + H + 1]) / fill)
            elif ended_early:
                r[f"cens_{tag}"] = False
                r[f"ended_{tag}"] = True
                r[f"ret_{tag}"] = src["close"].iloc[-1] / fill - 1.0
                r[f"ret_wo_{tag}"] = -1.0
                r[f"max_trail5_{tag}"] = float(np.max(trail5[j:]) / fill)
                r[f"max_raw_{tag}"] = float(np.max(src["close"].iloc[j:]) / fill)
            else:
                r[f"cens_{tag}"] = True
                r[f"ended_{tag}"] = False
                r[f"ret_{tag}"] = np.nan
                r[f"ret_wo_{tag}"] = np.nan
                r[f"max_trail5_{tag}"] = np.nan
                r[f"max_raw_{tag}"] = np.nan
        rows.append(r)
    return pd.DataFrame(rows)


def test_a1_strict_vs_loose_vcp_progressive_contraction():
    """A.1: VCP_STRICT rejects expanding middle contraction (20% -> 26% -> 5.5%) while VCP_LOOSE accepts it."""
    dates = pd.date_range("2022-01-03", periods=170, freq="B")
    close = np.full(170, 100.0)
    close[:50] = np.linspace(70.0, 120.0, 50)
    close[50:63] = np.linspace(120.0, 96.0, 13)
    close[63:75] = np.linspace(96.0, 119.0, 12)
    close[75:88] = np.linspace(119.0, 88.0, 13)
    close[88:100] = np.linspace(88.0, 118.5, 12)
    close[100:113] = np.linspace(118.5, 112.0, 13)
    close[113:130] = np.linspace(112.5, 117.5, 17)
    close[130:] = np.linspace(123.0, 150.0, 170 - 130)

    df = pd.DataFrame({
        "symbol": "NON_MONO", "date": dates, "series": "EQ",
        "open": close * 0.999, "high": close * 1.005, "low": close * 0.995, "close": close,
        "volume": np.full(170, 5e5),
    })
    loose = pd_mod.detect_vcp_breakouts(df, resistance_mode="full_base", progressive_strict=False)
    strict = pd_mod.detect_vcp_breakouts(df, resistance_mode="full_base", progressive_strict=True)
    assert not loose.empty and bool(loose.iloc[0]["is_progressive"]) is False
    assert strict.empty

    long_df = _make_long_multi_pattern_ohlcv()
    strict_pos = pd_mod.detect_vcp_breakouts(long_df, resistance_mode="full_base", progressive_strict=True)
    assert not strict_pos.empty and bool(strict_pos.iloc[0]["is_progressive"]) is True


def test_a2_vcp_recent_vs_full_base_resistance():
    """A.2: recent_pivot clears H2/H3 at bar 348 before full_base clears H1 at bar 351."""
    long_df = _make_long_multi_pattern_ohlcv()
    full_vcp = pd_mod.detect_vcp_breakouts(long_df, resistance_mode="full_base", progressive_strict=True)
    rec_vcp = pd_mod.detect_vcp_breakouts(long_df, resistance_mode="recent_pivot", progressive_strict=True)
    assert not full_vcp.empty and not rec_vcp.empty
    assert rec_vcp["signal_date"].min() < full_vcp["signal_date"].min()


def test_a3_combined_filter_before_dedup_vs_old_bug():
    """A.3: Reproduces how standalone dedup first dropped a valid combined signal within 63 bars, and proves filter-before-dedup keeps it."""
    dates = pd.date_range("2023-01-02", periods=100, freq="B")
    raw_sigs = pd.DataFrame([
        {"symbol": "ABC", "signal_date": dates[10], "sig_min": False, "strategy": "VCP"},
        {"symbol": "ABC", "signal_date": dates[35], "sig_min": True, "strategy": "VCP"},
    ])
    # Buggy Phase 1A order (dedup -> filter): loses bar 35!
    old_buggy = uo_mod.deduplicate_signals(raw_sigs, date_index=dates, cooldown_bars=63)
    old_buggy = old_buggy[old_buggy["sig_min"]]
    assert old_buggy.empty

    # Fixed Phase 1A.1 order (filter -> dedup): retains bar 35!
    fixed = uo_mod.deduplicate_signals(
        raw_sigs[raw_sigs["sig_min"]].assign(strategy="MINERVINI_PLUS_VCP"),
        date_index=dates,
        cooldown_bars=63,
    )
    assert len(fixed) == 1 and fixed.iloc[0]["signal_date"] == dates[35]


def test_a4_vectorized_vs_scalar_parity_and_no_centered_leakage():
    """A.4: Exact bar-for-bar parity between vectorized runner outcome engine and scalar reference across gaps, invalid opens, series switches, vanished symbols, and trailing smoothing."""
    dates = pd.date_range("2023-01-02", periods=90, freq="B")
    # Inject a 15-day missing gap after bar 12, invalid open=0 at bar 30, BE series at bar 45
    dates_gapped = dates.delete(slice(13, 22))
    n = len(dates_gapped)
    rng = np.random.default_rng(7)
    closes = 100.0 + np.cumsum(rng.normal(0.3, 1.5, n))
    opens = closes * 0.998
    opens[22] = 0.0  # bar 21 -> invalid open at j=22!
    series = np.full(n, "EQ", dtype=object)
    series[35] = "BE"  # bar 34 -> non-EQ next open at j=35!

    df = pd.DataFrame({
        "symbol": "PARITY_SYM", "date": dates_gapped, "series": series,
        "open": opens, "high": closes + 2.0, "low": closes - 2.0, "close": closes,
        "raw_close": closes, "volume": np.full(n, 1e5),
    })

    for p_end in (dates_gapped[-1], dates_gapped[-1] + pd.Timedelta(days=60)):
        vec = uo_mod.compute_vectorized_outcomes_for_symbol(df, horizons=(21, 63), panel_end_date=p_end)
        ref = _naive_scalar_outcomes(df, horizons=(21, 63), panel_end=p_end)
        np.testing.assert_array_equal(vec["exec_ok"], ref["exec_ok"].to_numpy())
        np.testing.assert_allclose(vec["entry_fill"], ref["entry_fill"].to_numpy(), equal_nan=True)
        for H in (21, 63):
            t = f"{H}d"
            np.testing.assert_array_equal(vec[f"cens_{t}"], ref[f"cens_{t}"].to_numpy())
            np.testing.assert_allclose(vec[f"ret_{t}"], ref[f"ret_{t}"].to_numpy(), rtol=1e-5, equal_nan=True)
            np.testing.assert_allclose(vec[f"max_trail5_{t}"], ref[f"max_trail5_{t}"].to_numpy(), rtol=1e-5, equal_nan=True)
            np.testing.assert_allclose(vec[f"max_raw_{t}"], ref[f"max_raw_{t}"].to_numpy(), rtol=1e-5, equal_nan=True)

    # Anti-centered leakage proof: shock bars strictly after 21d end (j+21)
    df_clean = _make_long_multi_pattern_ohlcv(400).iloc[:100].copy()
    sig = pd.DataFrame([{"symbol": "FIX_LONG", "signal_date": df_clean["date"].iloc[20], "strategy": "X"}])
    # 21d ends at j + 21 = 21 + 21 = 42 -> bars 43, 44 are strictly after horizon
    df_shock = df_clean.copy()
    df_shock.loc[43:44, ["open", "high", "low", "close", "raw_close"]] = 999.0
    o1 = uo_mod.compute_forward_outcomes(df_clean, sig, horizons=(21,), cooldown_bars=5)
    o2 = uo_mod.compute_forward_outcomes(df_shock, sig, horizons=(21,), cooldown_bars=5)
    assert o1.iloc[0]["max_mult_trail5_21d"] == pytest.approx(o2.iloc[0]["max_mult_trail5_21d"])
    assert o1.iloc[0]["max_mult_raw_21d"] == pytest.approx(o2.iloc[0]["max_mult_raw_21d"])


def test_a5_and_a6_cooldown_sessions_and_cluster_bootstrap():
    """A.5 exact trading-session cooldown & A.6 cluster bootstrap + BH FDR math."""
    dates = pd.bdate_range("2023-01-02", periods=70)
    sig = pd.DataFrame([
        {"symbol": "S1", "signal_date": dates[0], "strategy": "MOM"},
        {"symbol": "S1", "signal_date": dates[62], "strategy": "MOM"},
        {"symbol": "S1", "signal_date": dates[63], "strategy": "MOM"},
    ])
    dedup = uo_mod.deduplicate_signals(sig, date_index=dates, cooldown_bars=63)
    assert list(dedup["signal_date"]) == [dates[0], dates[63]]

    vals = np.array([0.05, 0.06, 0.04, 0.03, 0.05, 0.07, 0.02, 0.04])
    cl = np.array(["A", "A", "B", "C", "D", "E", "F", "G"])
    lo, hi, p = uo_mod.cluster_bootstrap_ci(vals, cl, n_boot=300, seed=1)
    assert lo > 0 and hi > lo and p < 0.05
    q = uo_mod.benjamini_hochberg([0.001, 0.04, 0.50])
    assert q[0] < q[1] < q[2] and q[0] == pytest.approx(0.003)


def test_a7_and_a8_rs_nextbar_independence_and_false_breakout():
    """A.7 missing T+1 cannot alter day T RS percentiles; A.8 separates retest from -10% fail & censors incomplete windows."""
    dates = pd.date_range("2023-01-02", periods=260, freq="B")
    rows = []
    for sym, drift in [("S1", 0.003), ("S2", 0.002), ("S3", 0.001)]:
        px = 100.0 * np.exp(np.arange(260) * drift)
        rows.append(pd.DataFrame({
            "symbol": sym, "date": dates, "series": "EQ", "open": px, "high": px * 1.01,
            "low": px * 0.99, "close": px, "raw_close": px, "adt50m": np.full(260, 5e8),
            "hist_n": np.arange(1, 261),
        }))
    panel_full = pd.concat(rows, ignore_index=True)
    panel_trunc = panel_full[~((panel_full["symbol"] == "S1") & (panel_full["date"] == dates[259]))].copy()

    rs_f = pd_mod.compute_causal_rs_rank(panel_full, min_adt=1e7, min_price=10.0, min_history=252)
    rs_t = pd_mod.compute_causal_rs_rank(panel_trunc, min_adt=1e7, min_price=10.0, min_history=252)
    np.testing.assert_allclose(
        rs_f[rs_f["date"] == dates[258]].sort_values("symbol")["rs_rank"].to_numpy(),
        rs_t[rs_t["date"] == dates[258]].sort_values("symbol")["rs_rank"].to_numpy(),
    )

    closes = np.full(50, 100.0)
    closes[20] = 105.0
    closes[25] = 103.0
    closes[30:] = 108.0
    df = pd.DataFrame({
        "symbol": "RTST", "date": dates[:50], "series": "EQ", "open": closes,
        "high": closes + 0.5, "low": closes - 0.5, "close": closes, "raw_close": closes, "volume": np.full(50, 1e5),
    })
    sig = pd.DataFrame([
        {"symbol": "RTST", "signal_date": dates[20], "pivot_resistance": 104.0, "strategy": "VCP"},
        {"symbol": "RTST", "signal_date": dates[42], "pivot_resistance": 104.0, "strategy": "VCP"},
    ])
    out = uo_mod.compute_forward_outcomes(df, sig, horizons=(21,), cooldown_bars=5)
    assert out.iloc[0]["retest_20d"] == True and out.iloc[0]["fail_10pct_20d"] == False
    assert pd.isna(out.iloc[1]["retest_20d"])


def test_a9_non_vacuous_prefix_invariance_synthetic_and_real_nse():
    """A.9 non-vacuous prefix invariance on >=380 bar fixture AND 3 real NSE stocks across multiple cutoffs."""
    df = _make_long_multi_pattern_ohlcv(400)
    for name, fn in [
        ("52WH", lambda d: pd_mod.detect_breakout_52wh(d)),
        ("VCP_LOOSE", lambda d: pd_mod.detect_vcp_breakouts(d, resistance_mode="full_base", progressive_strict=False)),
        ("VCP_STRICT", lambda d: pd_mod.detect_vcp_breakouts(d, resistance_mode="full_base", progressive_strict=True)),
        ("VCP_RECENT", lambda d: pd_mod.detect_vcp_breakouts(d, resistance_mode="recent_pivot", progressive_strict=True)),
    ]:
        full = fn(df)
        assert not full.empty, f"{name} returned empty on 400-bar fixture"
        for cut in (275, 355, 380):
            pref = fn(df.iloc[:cut].copy())
            sub = full[full["signal_date"] <= df["date"].iloc[cut - 1]].reset_index(drop=True)
            if pref.empty and sub.empty:
                assert list(pref.columns) == list(sub.columns)
            else:
                pd.testing.assert_frame_equal(pref.reset_index(drop=True), sub)
        assert not fn(df.iloc[:380].copy()).empty, f"{name} must emit >=1 signal by bar 380"

    if PARQUET_PATH.exists():
        con = duckdb.connect()
        real_df = con.execute(f"""
            SELECT symbol, date, series, open, high, low, close, volume, turnover, raw_close
            FROM read_parquet('{str(PARQUET_PATH)}')
            WHERE symbol IN ('RELIANCE', 'CGPOWER', 'CUPID') AND close > 0 AND open > 0 AND high >= low
            ORDER BY symbol, date
        """).fetchdf()
        real_df["date"] = pd.to_datetime(real_df["date"])
        for sym, g in real_df.groupby("symbol"):
            g = g.reset_index(drop=True)
            cut = int(len(g) * 0.7)
            for fn in (
                pd_mod.detect_breakout_52wh,
                lambda d: pd_mod.detect_vcp_breakouts(d, resistance_mode="full_base", progressive_strict=True),
                lambda d: pd_mod.detect_vcp_breakouts(d, resistance_mode="recent_pivot", progressive_strict=True),
                pd_mod.detect_triangle_breakouts,
                pd_mod.detect_ihns_breakouts,
            ):
                f_out = fn(g)
                p_out = fn(g.iloc[:cut].copy())
                sub = f_out[f_out["signal_date"] <= g["date"].iloc[cut - 1]].reset_index(drop=True)
                pd.testing.assert_frame_equal(p_out.reset_index(drop=True), sub)
