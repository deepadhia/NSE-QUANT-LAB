"""Adversarial TDD and parity unit tests for Impulse + Buying Force -> Consolidation -> Breakout."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_DIR = Path(__file__).resolve().parent
for p in (str(REPO_ROOT / "src"), str(STUDY_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.engine import BacktestEngine
from detector import (
    ImpulseConsolidationStrategy,
    compute_impulse_consolidation_features,
    extract_deduplicated_signals,
)


def _make_impulse_consol_df(
    symbol: str = "SYNTH_S01",
    n_trend: int = 260,
    impulse_bars: int = 20,
    impulse_total_ret: float = 0.40,
    base_len: int = 12,
    base_amp: float = 0.04,
    base_to_mult: float = 0.45,
    impulse_up_to: float = 4.0e8,
    impulse_dn_to: float = 0.8e8,
    bo_to_mult: float = 2.5,
    tail_drop: bool = False,
    start_date: str = "2023-01-02",
) -> tuple[pd.DataFrame, pd.Timestamp]:
    """Build deterministic Stage-2 -> Buying-Force Impulse -> Consolidation -> Breakout synthetic bars."""
    total_days = n_trend + impulse_bars + base_len + 1 + (80 if tail_drop else 15)
    dates = pd.bdate_range(start=start_date, periods=total_days)

    prices = np.zeros(total_days, dtype=float)
    highs = np.zeros(total_days, dtype=float)
    lows = np.zeros(total_days, dtype=float)
    opens = np.zeros(total_days, dtype=float)
    turns = np.zeros(total_days, dtype=float)

    base_to = 1.5e8  # Rs 15 Cr steady pre-impulse turnover
    # Phase 1: calm Stage 2 uptrend (+0.12% per day)
    p = 100.0
    for i in range(n_trend):
        p *= 1.0012
        prices[i] = p
        opens[i] = p * 0.998
        highs[i] = p * 1.006
        lows[i] = p * 0.994
        turns[i] = base_to

    # Phase 2: Impulse leg with net positive buying force
    imp_step = (1.0 + impulse_total_ret) ** (1.0 / impulse_bars) - 1.0
    for j in range(impulse_bars):
        i = n_trend + j
        if j % 5 == 4:
            # Small red pause bar inside impulse so down_sum40 > 0
            p *= 0.995
            turns[i] = impulse_dn_to
        else:
            p *= 1.0 + imp_step * 1.28
            turns[i] = impulse_up_to
        prices[i] = p
        opens[i] = p * 0.992
        highs[i] = p * 1.01
        lows[i] = p * 0.99

    # Phase 3: Sideways tight consolidation (W = base_len)
    pivot_close = p
    for k in range(base_len):
        i = n_trend + impulse_bars + k
        osc = 1.0 + (base_amp * 0.4 if k % 2 == 0 else -base_amp * 0.4)
        c_val = pivot_close * osc
        prices[i] = c_val
        opens[i] = pivot_close
        highs[i] = pivot_close * (1.0 + base_amp * 0.5)
        lows[i] = pivot_close * (1.0 - base_amp * 0.5)
        turns[i] = base_to * base_to_mult

    # Phase 4: Breakout bar at bo_idx
    bo_idx = n_trend + impulse_bars + base_len
    prior_box_high = float(np.max(highs[n_trend + impulse_bars : bo_idx]))
    # Mean of 50 prior turns before bo_idx: compute exact threshold so bo_to_mult clears comfortably
    pre50_mean = float(np.mean(turns[bo_idx - 50 : bo_idx]))
    bo_close = prior_box_high * 1.04
    prices[bo_idx] = bo_close
    opens[bo_idx] = prior_box_high * 1.005
    highs[bo_idx] = bo_close * 1.01
    lows[bo_idx] = prior_box_high * 0.995
    turns[bo_idx] = pre50_mean * bo_to_mult

    # Phase 5: Post-breakout continuation or structural breakdown (to trigger EMA100 / SMA150 exit)
    p = bo_close
    for m in range(bo_idx + 1, total_days):
        step = m - bo_idx
        if tail_drop:
            if step <= 5:
                p *= 1.015  # hold briefly above breakout
            else:
                p *= 0.985  # persistent selloff crossing EMA100 first, then SMA150
        else:
            p *= 1.004
        prices[m] = p
        opens[m] = p * 1.002
        highs[m] = max(opens[m], p) * 1.005
        lows[m] = min(opens[m], p) * 0.995
        turns[m] = base_to * 1.1

    vols = np.maximum(np.round(turns / prices), 100.0)
    df = pd.DataFrame({
        "symbol": symbol,
        "series": "EQ",
        "date": dates,
        "open": opens,
        "high": highs,
        "low": lows,
        "close": prices,
        "raw_open": opens,
        "raw_high": highs,
        "raw_low": lows,
        "raw_close": prices,
        "volume": vols,
        "raw_volume": vols,
        "turnover": turns,
        "price_adjustment_factor": np.ones(total_days, dtype=float),
        "share_action_verified": np.ones(total_days, dtype=bool),
    })
    return df, pd.Timestamp(dates[bo_idx])


def test_causal_truncation_invariance() -> None:
    df, bo_dt = _make_impulse_consol_df()
    full_feat = compute_impulse_consolidation_features(df)

    cut_idx = df.index[df["date"] == bo_dt][0] + 1
    trunc_df = df.iloc[:cut_idx].copy()
    trunc_feat = compute_impulse_consolidation_features(trunc_df)

    sub_full = full_feat.iloc[:cut_idx].reset_index(drop=True)
    sub_trunc = trunc_feat.reset_index(drop=True)

    check_cols = [
        "sig_s01_full", "sig_s02_nobf", "sig_s03_bo20",
        "buying_force", "adt50m", "ud_to_40", "base_width_W",
        "base_low", "prior_impulse_ret", "ema100", "sma50",
        "sma150", "sma200", "has_unverified_factor_252d",
    ]
    for col in check_cols:
        pd.testing.assert_series_equal(sub_full[col], sub_trunc[col], check_exact=True)


def test_split_adjusted_turnover_invariance() -> None:
    df, bo_dt = _make_impulse_consol_df()
    feat_unsplit = compute_impulse_consolidation_features(df)

    # Simulate a 2:1 split at split_idx on back-adjusted OHLCV:
    # Back-adjusted open/high/low/close stay continuous, while pre-split raw prices double,
    # raw_volume halves, price_adjustment_factor=0.5, and nominal turnover remains invariant.
    df_split = df.copy()
    split_idx = df_split.index[df_split["date"] == bo_dt][0] - 25
    df_split.loc[: split_idx - 1, ["raw_open", "raw_high", "raw_low", "raw_close"]] *= 2.0
    df_split.loc[: split_idx - 1, "raw_volume"] /= 2.0
    df_split.loc[: split_idx - 1, "price_adjustment_factor"] = 0.5
    df_split["share_action_verified"] = True
    feat_split = compute_impulse_consolidation_features(df_split)

    for col in ("sig_s01_full", "sig_s02_nobf", "sig_s03_bo20", "adt50m", "ud_to_40", "buying_force"):
        pd.testing.assert_series_equal(feat_unsplit[col], feat_split[col], check_exact=False, rtol=1e-10, atol=1e-12)


def test_future_unverified_factor_does_not_suppress_past_signal() -> None:
    df, bo_dt = _make_impulse_consol_df()
    bo_idx = int(df.index[df["date"] == bo_dt][0])

    # Event at t + 5 (future relative to bo_idx): must NOT quarantine bo_idx
    df_fut = df.copy()
    df_fut.loc[bo_idx + 5 :, "price_adjustment_factor"] = 2.0
    df_fut.loc[bo_idx + 5, "share_action_verified"] = False
    feat_fut = compute_impulse_consolidation_features(df_fut)
    assert bool(feat_fut.loc[bo_idx, "sig_s01_full"]) is True
    assert bool(feat_fut.loc[bo_idx, "has_unverified_factor_252d"]) is False

    # Event at t - 10 (trailing relative to bo_idx): MUST quarantine bo_idx
    df_past = df.copy()
    df_past.loc[bo_idx - 10 :, "price_adjustment_factor"] = 2.0
    df_past.loc[bo_idx - 10, "share_action_verified"] = False
    feat_past = compute_impulse_consolidation_features(df_past)
    assert bool(feat_past.loc[bo_idx, "has_unverified_factor_252d"]) is True
    assert bool(feat_past.loc[bo_idx, "sig_s01_full"]) is False


def test_synthetic_s01_positive_and_negative_fixtures() -> None:
    # 1. Positive S01 fixture
    df_pos, bo_dt = _make_impulse_consol_df()
    f_pos = compute_impulse_consolidation_features(df_pos)
    row_bo = f_pos.loc[f_pos["date"] == bo_dt].iloc[0]
    assert bool(row_bo["sig_s01_full"]) is True
    assert bool(row_bo["sig_s02_nobf"]) is True
    assert int(row_bo["base_width_W"]) >= 12

    # 2. Negative fixture A: Impulse + tight base + breakout, NO volume dry-up (base turnover stays 1.3x) -> S02 True, S01 False
    df_nodry, bo_nodry = _make_impulse_consol_df(base_to_mult=1.30)
    f_nodry = compute_impulse_consolidation_features(df_nodry)
    row_nodry = f_nodry.loc[f_nodry["date"] == bo_nodry].iloc[0]
    assert bool(row_nodry["sig_s02_nobf"]) is True
    assert bool(row_nodry["sig_s01_full"]) is False

    # 3. Negative fixture B: Wide choppy consolidation (base_amp = 0.28 -> > 15% width) -> Both False
    df_wide, bo_wide = _make_impulse_consol_df(base_amp=0.28)
    f_wide = compute_impulse_consolidation_features(df_wide)
    row_wide = f_wide.loc[f_wide["date"] == bo_wide].iloc[0]
    assert bool(row_wide["sig_s01_full"]) is False
    assert bool(row_wide["sig_s02_nobf"]) is False

    # 4. Negative fixture C: Flat prior move (+5% instead of >= 25%) -> Both False
    df_flat, bo_flat = _make_impulse_consol_df(impulse_total_ret=0.05)
    f_flat = compute_impulse_consolidation_features(df_flat)
    row_flat = f_flat.loc[f_flat["date"] == bo_flat].iloc[0]
    assert bool(row_flat["sig_s01_full"]) is False
    assert bool(row_flat["sig_s02_nobf"]) is False


def test_subset_invariance_raw_and_dedup() -> None:
    df1, _ = _make_impulse_consol_df(symbol="SYM_S01")
    df2, _ = _make_impulse_consol_df(symbol="SYM_S02_ONLY", base_to_mult=1.30)
    panel = pd.concat([
        compute_impulse_consolidation_features(df1),
        compute_impulse_consolidation_features(df2),
    ], ignore_index=True)

    assert bool((panel["sig_s01_full"] <= panel["sig_s02_nobf"]).all())
    sigs = extract_deduplicated_signals(panel, min_adt=3.0e7, cooldown_bars=63)
    s1_syms = set(sigs.loc[sigs["strategy"] == "S01_FULL_IMPULSE_BASE_BO", "symbol"])
    s2_syms = set(sigs.loc[sigs["strategy"] == "S02_NO_BUYING_FORCE_CTRL", "symbol"])
    assert s1_syms == {"SYM_S01"}
    assert s1_syms.issubset(s2_syms)


def test_backtest_engine_daily_schedule_entry_and_exits() -> None:
    df_win, bo_dt = _make_impulse_consol_df(symbol="SYNTH_S01", tail_drop=True)
    # Benchmark ^CRSLDX staying monotonically above its 200-SMA
    dates = df_win["date"].tolist()
    bench = pd.Series(np.linspace(10000.0, 15000.0, len(dates)), index=pd.to_datetime(dates), name="close")

    cfg = BacktestConfig(
        initial_capital=100_000.0,
        portfolio_size=5,
        max_open_positions=5,
        rebalance_hold_rank_buffer=1500,
        rebalance_frequency="DAILY",
        min_turnover_50d=0.0,
        min_price=0.0,
        slippage_pct=0.002,
        unaffordable_policy="TRY_NEXT",
        enforce_pit_universe=False,
        pit_top_n_liquidity=0,
        brokerage_per_order=0.0,
        dp_charge_sell=14.75,
        max_volume_participation_pct=0.10,
        deduct_annual_tax=False,
        tax_model="india_fy",
    )

    strat_ema = ImpulseConsolidationStrategy(config=cfg, benchmark=bench, exit_mode="EMA100", use_regime=True)
    sched = strat_ema.get_rebalance_schedule(dates, dates[280], dates[-1], cfg)
    assert len(sched) == len(dates) - 280  # Must be DAILY, not monthly!

    # Evaluate BacktestEngine end-to-end
    metrics_ema, trades_ema, _, _, nav_ema = BacktestEngine(config=cfg, strategy=strat_ema).run(
        universe={"SYNTH_S01": df_win.copy()},
        eval_start_date=dates[280].strftime("%Y-%m-%d"),
        eval_end_date=dates[-1].strftime("%Y-%m-%d"),
    )
    assert len(trades_ema) >= 1
    first_trade = trades_ema.iloc[0]
    expected_entry_dt = dates[dates.index(bo_dt) + 1].strftime("%Y-%m-%d")
    assert first_trade["entry_date"] == expected_entry_dt
    assert first_trade["exit_reason"] == "STRUCTURAL_EMA100"

    # Cash + holdings reconciliation
    last_nav = nav_ema.iloc[-1]
    assert abs(float(last_nav["nav"]) - (float(last_nav["cash"]) + float(last_nav["holdings_val"]) - float(last_nav["tax_payable"]))) < 1e-4

    # SMA150 variant must exit on STRUCTURAL_SMA150 strictly later (or equal) than EMA100 in selloff
    strat_sma = ImpulseConsolidationStrategy(config=cfg, benchmark=bench, exit_mode="SMA150", use_regime=True)
    _, trades_sma, _, _, _ = BacktestEngine(config=cfg, strategy=strat_sma).run(
        universe={"SYNTH_S01": df_win.copy()},
        eval_start_date=dates[280].strftime("%Y-%m-%d"),
        eval_end_date=dates[-1].strftime("%Y-%m-%d"),
    )
    assert len(trades_sma) >= 1
    assert trades_sma.iloc[0]["exit_reason"] == "STRUCTURAL_SMA150"
    assert pd.Timestamp(trades_sma.iloc[0]["exit_date"]) >= pd.Timestamp(first_trade["exit_date"])
