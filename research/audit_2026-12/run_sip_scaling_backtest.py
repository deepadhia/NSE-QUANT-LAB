"""
run_sip_scaling_backtest.py -- Cash-Flow / SIP Scaling Backtest for Live 50k Strategy.

Strictly read-only against canonical clean_panel_execution_v2.parquet (no edits to src/,
MongoDB, or VPS). Tests whether adding Rs 10,000/month (after a 3-month proving period)
dilutes Time-Weighted Return (TWR) or Money-Weighted Return (XIRR), comparing:

  S0_Lump50k          : Rs 50,000 static lump sum, 10 slots, < Rs 1,000 cap (parity control)
  A0_Monthly_WaitRot  : Rs 50k + Rs 30k at M3 + Rs 10k/mo M4+; expand 10->15 & drop <1k cap
                        at equity >= Rs 1.5L; NO top-ups (cash waits for EMA100 exits)
  A1_Rec_BatchTopUp   : Same schedule + Rs 1.5L expansion; if slots full & cash >= 1.25x slot,
                        top up underweight entry-qualified held leaders (>= Rs 2,500 min order)
  A2_Quarterly30k     : Rs 50k + Rs 30k every 3 months (M3, M6, M9...); same expansion & top-up
  A3_Monthly_ProRata  : Same Rs 50k + M3 Rs 30k + M4+ Rs 10k/mo; top up underweight leaders every
                        month-end whenever cash >= Rs 3,500 (>= Rs 2,500 min order)

Tested across FULL (2007-2026) and 4 five-year cohorts:
  C1_2007_2011 (crash + recovery), C2_2012_2016 (mid-cycle),
  C3_2016_2020 (flat chop + COVID), C4_2021_2026 (bull cycle)
Benchmarked against matched-cashflow Nifty 500 (^CRSLDX) SIP XIRR on identical deposit dates.
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.data_loader import load_pit_universe
from nse_quant_lab.entry_filters import apply_entry_price_cap
from nse_quant_lab.execution import (
    calc_prev_close_buy_shares,
    is_locked_down,
    is_locked_up,
    resolve_buy_limit_fill,
    round_to_nse_tick,
)
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from nse_quant_lab.price_basis import (
    adjustment_factor,
    apply_share_action,
    execution_bar,
    nominal_price,
    previous_close,
    sale_tax_lots,
)
from nse_quant_lab.strategies.trend_momentum_pit import (
    ENTRY_EMA_BUFFER,
    MIN_ADT,
    MIN_HISTORY,
    MIN_PRICE,
    TrendMomentumPITStrategy,
)
from nse_quant_lab.tax_india import LTCG_MIN_HOLD_DAYS, compute_fy_tax
from run_day_limit_sensitivity import PANEL, base_cfg, load_benchmark
from run_hold_buffer_ab import FastMemoTrendMomentum, precompute_universe_cache

OUT_DIR = ROOT / "results" / "research" / "day_limit_audit_2026_12" / "sip_scaling_ab"
OUT_DIR.mkdir(parents=True, exist_ok=True)
P4B_RUNS_DIR = ROOT / "results" / "research" / "day_limit_audit_2026_12" / "phase4b" / "runs"

COHORTS: Dict[str, Tuple[str, str]] = {
    "FULL": ("2007-01-01", "2026-10-30"),
    "C1_2007_2011": ("2007-01-01", "2011-12-31"),
    "C2_2012_2016": ("2012-01-01", "2016-12-31"),
    "C3_2016_2020": ("2016-01-01", "2020-12-31"),
    "C4_2021_2026": ("2021-01-01", "2026-10-30"),
}


def compute_xirr(cashflows: List[Tuple[pd.Timestamp, float]]) -> float:
    """Compute annualized XIRR (%) via robust bisection on (date, amount) list."""
    if len(cashflows) < 2:
        return 0.0
    t0 = cashflows[0][0]
    yrs = np.array([(dt - t0).days / 365.25 for dt, _ in cashflows], dtype=float)
    amts = np.array([float(a) for _, a in cashflows], dtype=float)
    if not (np.any(amts < 0) and np.any(amts > 0)):
        return 0.0

    def npv(rate: float) -> float:
        base = 1.0 + rate
        if base <= 1e-9:
            return 1e30
        return float(np.sum(amts / (base ** yrs)))

    lo, hi = -0.95, 5.0
    f_lo, f_hi = npv(lo), npv(hi)
    if f_lo * f_hi > 0:
        return 0.0
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        fm = npv(mid)
        if abs(fm) < 1e-6 or (hi - lo) < 1e-7:
            return round(mid * 100.0, 2)
        if f_lo * fm <= 0:
            hi, f_hi = mid, fm
        else:
            lo, f_lo = mid, fm
    return round(0.5 * (lo + hi) * 100.0, 2)


def compute_matched_index_sip(
    bench: pd.Series,
    cashflows_in: List[Tuple[pd.Timestamp, float]],
    end_date: pd.Timestamp,
) -> Dict[str, float]:
    """Simulate buying ^CRSLDX units on exact same deposit dates."""
    b = bench.sort_index()
    units = 0.0
    total_in = 0.0
    cfs: List[Tuple[pd.Timestamp, float]] = []
    for dt, amt in cashflows_in:
        if amt >= 0:
            continue
        dep = -amt
        sub = b.loc[b.index >= dt]
        px = float(sub.iloc[0]) if not sub.empty else float(b.iloc[-1])
        units += dep / px
        total_in += dep
        cfs.append((dt, -dep))
    sub_end = b.loc[b.index <= end_date]
    end_px = float(sub_end.iloc[-1]) if not sub_end.empty else float(b.iloc[-1])
    end_val = units * end_px
    cfs.append((end_date, end_val))
    return {
        "bench_final_val": round(end_val, 2),
        "bench_xirr_pct": compute_xirr(cfs),
        "bench_multiple": round(end_val / max(total_in, 1.0), 2),
    }


def build_fast_symbol_maps(ind_by_sym: Dict[str, pd.DataFrame]):
    """Build fast O(1) date lookup maps per symbol for BacktestEngine loop parity."""
    sym_date_idx: Dict[str, Dict[pd.Timestamp, int]] = {}
    sym_dates_arr: Dict[str, np.ndarray] = {}
    for sym, df in ind_by_sym.items():
        dts = pd.to_datetime(df["date"]).tolist()
        sym_date_idx[sym] = {d: i for i, d in enumerate(dts)}
        sym_dates_arr[sym] = df["date"].values
    return sym_date_idx, sym_dates_arr


def build_deposit_schedule(
    eval_timeline: List[pd.Timestamp],
    mode: str,
) -> Dict[pd.Timestamp, float]:
    """
    Build deterministic month-end cash deposits strictly before the final session.
    Modes:
      - none: {}
      - monthly_after_3m: Rs 30,000 on Month 3 close, then Rs 10,000 on Month 4, 5, ...
      - quarterly_30k: Rs 30,000 on Month 3, 6, 9, ... closes
    """
    if mode == "none" or len(eval_timeline) < 3:
        return {}
    df_d = pd.DataFrame({"date": eval_timeline})
    df_d["ym"] = df_d["date"].dt.to_period("M")
    month_ends = df_d.groupby("ym")["date"].max().tolist()
    last_session = eval_timeline[-1]
    deps: Dict[pd.Timestamp, float] = {}
    for m_idx, dt in enumerate(month_ends, start=1):
        if dt >= last_session:
            continue
        if mode == "monthly_after_3m":
            if m_idx == 3:
                deps[pd.Timestamp(dt)] = 30_000.0
            elif m_idx >= 4:
                deps[pd.Timestamp(dt)] = 10_000.0
        elif mode == "quarterly_30k":
            if m_idx >= 3 and (m_idx % 3 == 0):
                deps[pd.Timestamp(dt)] = 30_000.0
    return deps


def run_sip_simulation(
    strat: FastMemoTrendMomentum,
    cfg: BacktestConfig,
    universe_ind: Dict[str, pd.DataFrame],
    sym_date_idx: Dict[str, Dict[pd.Timestamp, int]],
    sym_dates_arr: Dict[str, np.ndarray],
    eval_start_date: str,
    eval_end_date: str,
    deposit_mode: str = "none",
    scale_at_150k: bool = False,
    scale_smooth_250k: bool = False,
    topup_mode: str = "none",  # none | batch_125 | prorata_always
    log_topups: bool = False,
) -> Dict[str, Any]:
    """Event-driven simulator preserving 1-for-1 parity with BacktestEngine when deposits=none."""
    all_dates = set()
    for df in universe_ind.values():
        all_dates.update(df["date"].tolist())
    timeline = sorted(list(all_dates))
    eval_start_dt = pd.to_datetime(eval_start_date)
    eval_end_dt = pd.to_datetime(eval_end_date)
    eval_timeline = [d for d in timeline if eval_start_dt <= d <= eval_end_dt]

    exec_to_decision_map = dict(strat.get_rebalance_schedule(timeline, eval_start_dt, eval_end_dt, cfg))
    exec_dates_set = set(exec_to_decision_map.keys())
    deposit_map = build_deposit_schedule(eval_timeline, deposit_mode)

    cash = float(cfg.initial_capital)
    open_positions: Dict[str, Dict[str, Any]] = {}
    closed_trades: List[Dict[str, Any]] = []
    pending_circuit_exits: Dict[str, Dict[str, Any]] = {}
    queued_structural_exits: Dict[str, str] = {}
    scheduled_catchup_sessions: set = set()
    queued_topups: Dict[pd.Timestamp, List[Tuple[str, float, float]]] = {}

    cf_st_list: List[Tuple[int, float]] = []
    cf_lt_list: List[Tuple[int, float]] = []
    fy_tax_payable_accrued = 0.0
    last_tax_processed_trade_idx = 0

    total_stat_fees = 0.0
    total_slippage = 0.0
    total_turnover = 0.0
    skipped_orders_count = 0
    total_topup_buys = 0
    order_id_counter = 0

    active_slots = int(cfg.portfolio_size)
    active_price_cap = cfg.max_entry_price
    expanded_to_15 = False

    # Accounting for TWR and XIRR
    cashflows: List[Tuple[pd.Timestamp, float]] = [(eval_timeline[0], -float(cfg.initial_capital))]
    total_contributed = float(cfg.initial_capital)
    prev_nav_post = float(cfg.initial_capital)
    twr_mult = 1.0
    twr_curve: List[float] = []
    daily_nav_vals: List[float] = []
    daily_cash_pcts: List[float] = []

    def _get_row(sym: str, dt: pd.Timestamp):
        df = universe_ind.get(sym)
        if df is None:
            return None, None
        i = sym_date_idx[sym].get(dt)
        if i is None:
            return df, None
        return df, i

    def _prev_row_before(sym: str, dt: pd.Timestamp):
        df = universe_ind.get(sym)
        if df is None or df.empty:
            return None
        arr = sym_dates_arr[sym]
        k = int(np.searchsorted(arr, np.datetime64(dt)))
        if k > 0:
            return df.iloc[k - 1]
        return None

    for idx, current_date in enumerate(eval_timeline):
        if fy_tax_payable_accrued > 0 and cash > 1000.0:
            tax_payment = min(cash - 1000.0, fy_tax_payable_accrued)
            cash -= tax_payment
            fy_tax_payable_accrued -= tax_payment

        # STEP 0: Missing held bar & corporate action handling
        missing_policy = getattr(cfg, "missing_held_bar_policy", "strict")
        frac_policy = getattr(cfg, "fractional_entitlement_policy", "strict")
        unverified_policy = getattr(cfg, "unverified_share_action_policy", "strict")
        for sym in sorted(open_positions):
            frame, row_idx = _get_row(sym, current_date)
            if frame is None or row_idx is None:
                ended = frame is not None and not frame.empty and current_date > frame["date"].max()
                if missing_policy == "strict" or frame is None or frame.empty:
                    raise ValueError(f"MISSING_HELD_BAR: {sym} on {current_date}")
                if not ended:
                    continue
                pos = open_positions[sym]
                last_row = frame.iloc[-1]
                shares = pos["shares"]
                if missing_policy == "last_close":
                    raw_exit_price = nominal_price(last_row)
                    fill_price = raw_exit_price * (1.0 - float(cfg.slippage_pct))
                    gross_proceeds, net_proceeds_slip = shares * raw_exit_price, shares * fill_price
                    slip_loss = gross_proceeds - net_proceeds_slip
                    sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, cfg)
                else:
                    raw_exit_price = fill_price = 0.0
                    gross_proceeds = net_proceeds_slip = slip_loss = 0.0
                    sell_fees = {"total": 0.0, "stt": 0.0}
                cash_received = net_proceeds_slip - sell_fees["total"]
                cash += cash_received
                total_stat_fees += sell_fees["total"]
                total_slippage += slip_loss
                total_turnover += gross_proceeds
                closed_trades.append({
                    "symbol": sym, "hold_days": (current_date - pos["entry_date"]).days,
                    "tax_lots": sale_tax_lots(pos, shares, cash_received, current_date, fill_price, sell_fees),
                    "net_pnl": cash_received - pos["total_entry_outlay"],
                })
                del open_positions[sym]
                pending_circuit_exits.pop(sym, None)
                queued_structural_exits.pop(sym, None)
                continue
            apply_share_action(open_positions[sym], frame.iloc[row_idx], current_date, frac_policy, unverified_policy)

        def _execute_sell(sym: str, pos: Dict[str, Any]):
            nonlocal cash, total_stat_fees, total_slippage, total_turnover
            frame, row_idx = _get_row(sym, current_date)
            row = frame.iloc[row_idx]
            bar = execution_bar(row)
            raw_exit_price = float(bar["open"])
            fill_price = raw_exit_price * (1.0 - float(cfg.slippage_pct))
            shares = pos["shares"]
            gross_proceeds = shares * raw_exit_price
            net_proceeds_slip = shares * fill_price
            slip_loss = gross_proceeds - net_proceeds_slip
            sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, cfg)
            cash_received = net_proceeds_slip - sell_fees["total"]
            cash += cash_received
            total_stat_fees += sell_fees["total"]
            total_slippage += slip_loss
            total_turnover += gross_proceeds
            closed_trades.append({
                "symbol": sym, "hold_days": (current_date - pos["entry_date"]).days,
                "tax_lots": sale_tax_lots(pos, shares, cash_received, current_date, fill_price, sell_fees),
                "net_pnl": cash_received - pos["total_entry_outlay"],
            })
            del open_positions[sym]

        # STEP 1: Retry lower-circuit deferred exits
        for sym in sorted(list(pending_circuit_exits.keys())):
            if sym not in open_positions:
                del pending_circuit_exits[sym]
                continue
            frame, row_idx = _get_row(sym, current_date)
            if row_idx is None:
                continue
            row = frame.iloc[row_idx]
            bar = execution_bar(row)
            prev_row = frame.iloc[row_idx - 1] if row_idx > 0 else None
            prev_c = previous_close(prev_row, row) if prev_row is not None else float(bar["close"])
            if cfg.enforce_lower_circuit_deferral and is_locked_down(bar["open"], bar["high"], bar["low"], bar["close"], prev_c):
                open_positions[sym]["deferral_days"] = open_positions[sym].get("deferral_days", 0) + 1
                continue
            _execute_sell(sym, open_positions[sym])
            del pending_circuit_exits[sym]

        # STEP 2: Daily structural exits
        processed_struct = []
        for sym in sorted(list(queued_structural_exits.keys())):
            if sym not in open_positions or sym in pending_circuit_exits:
                processed_struct.append(sym)
                continue
            frame, row_idx = _get_row(sym, current_date)
            if row_idx is None:
                continue
            row = frame.iloc[row_idx]
            bar = execution_bar(row)
            prev_row = frame.iloc[row_idx - 1] if row_idx > 0 else None
            prev_c = previous_close(prev_row, row) if prev_row is not None else float(bar["close"])
            if cfg.enforce_lower_circuit_deferral and is_locked_down(bar["open"], bar["high"], bar["low"], bar["close"], prev_c):
                open_positions[sym]["deferral_days"] = 1
                pending_circuit_exits[sym] = {"original_reason": queued_structural_exits[sym]}
                processed_struct.append(sym)
                continue
            _execute_sell(sym, open_positions[sym])
            processed_struct.append(sym)
        for sym in processed_struct:
            queued_structural_exits.pop(sym, None)

        # STEP 3: Scheduled rebalance
        if current_date in exec_dates_set:
            is_catchup = current_date in scheduled_catchup_sessions
            d_dec = exec_to_decision_map[current_date]

            # Dynamic config view for active_slots & active_price_cap
            step_cfg = BacktestConfig(**{**cfg.__dict__, "portfolio_size": active_slots, "max_open_positions": active_slots, "max_entry_price": active_price_cap})
            unfiltered_ranked = strat.select_entry_candidates(universe_ind, d_dec, open_positions, step_cfg)
            ranked_df = apply_entry_price_cap(unfiltered_ranked, open_positions, step_cfg)

            hold_buf = int(getattr(cfg, "rebalance_hold_rank_buffer", active_slots))
            allowed_hold_symbols = list(unfiltered_ranked.head(hold_buf).index)
            rebal_exits = {}
            if not is_catchup:
                rebal_exits = strat.evaluate_rebalance_exits(universe_ind, d_dec, open_positions, allowed_hold_symbols, step_cfg)

            for sym, exit_reason in rebal_exits.items():
                if sym not in open_positions or sym in pending_circuit_exits:
                    continue
                frame, row_idx = _get_row(sym, current_date)
                if row_idx is None:
                    continue
                row = frame.iloc[row_idx]
                bar = execution_bar(row)
                prev_row = frame.iloc[row_idx - 1] if row_idx > 0 else None
                prev_c = previous_close(prev_row, row) if prev_row is not None else float(bar["close"])
                if cfg.enforce_lower_circuit_deferral and is_locked_down(bar["open"], bar["high"], bar["low"], bar["close"], prev_c):
                    open_positions[sym]["deferral_days"] = 1
                    pending_circuit_exits[sym] = {"original_reason": exit_reason}
                    continue
                _execute_sell(sym, open_positions[sym])

            def _dec_val(sym: str, p: Dict[str, Any]) -> float:
                frame = universe_ind.get(sym)
                if frame is None:
                    return p["entry_raw_price"]
                _, dec_i = _get_row(sym, d_dec)
                if dec_i is None:
                    return p["entry_raw_price"]
                _, cur_i = _get_row(sym, current_date)
                if cur_i is None:
                    return nominal_price(frame.iloc[dec_i])
                return previous_close(frame.iloc[dec_i], frame.iloc[cur_i])

            holdings_est_val = sum(p["shares"] * _dec_val(sym, p) for sym, p in open_positions.items())
            pretrade_equity = cash + holdings_est_val

            # One-way expansion ratchet
            if scale_smooth_250k:
                if (not expanded_to_15) and pretrade_equity >= 250_000.0:
                    expanded_to_15 = True
                    active_slots = 15
                    active_price_cap = None
                elif not expanded_to_15:
                    active_price_cap = max(1000.0, (pretrade_equity / float(active_slots)) / 5.0)
                step_cfg = BacktestConfig(**{**cfg.__dict__, "portfolio_size": active_slots, "max_open_positions": active_slots, "max_entry_price": active_price_cap})
                ranked_df = apply_entry_price_cap(unfiltered_ranked, open_positions, step_cfg)
            elif scale_at_150k and (not expanded_to_15) and pretrade_equity >= 150_000.0:
                expanded_to_15 = True
                active_slots = 15
                active_price_cap = None
                step_cfg = BacktestConfig(**{**cfg.__dict__, "portfolio_size": active_slots, "max_open_positions": active_slots, "max_entry_price": active_price_cap})
                ranked_df = apply_entry_price_cap(unfiltered_ranked, open_positions, step_cfg)

            target_alloc_per_stock = pretrade_equity / float(active_slots)

            if fy_tax_payable_accrued > 0 and cash > 1000.0:
                tax_payment = min(cash - 1000.0, fy_tax_payable_accrued)
                cash -= tax_payment
                fy_tax_payable_accrued -= tax_payment

            just_sold_today = set(rebal_exits.keys())
            open_slots = max(0, active_slots - len(open_positions))
            slip_cap = max(float(cfg.slippage_pct), 0.0025)
            buffer_div = (1.0 + cfg.limit_cap_pct) * (1.0 + slip_cap) * (1.0 + cfg.fees_buffer_pct)
            effective_slot_alloc = min(target_alloc_per_stock, cash / max(1, open_slots))
            max_alloc_px = effective_slot_alloc / buffer_div
            candidate_pool = [
                s for s in list(ranked_df.index)
                if s not in open_positions and s not in just_sold_today and s not in pending_circuit_exits
                and float(ranked_df.loc[s, "close"]) <= max_alloc_px
            ]
            new_buys = candidate_pool[:open_slots]

            def _try_execute_buy(sym: str, alloc: float, p_decision_close: float, to50: float, is_topup: bool = False) -> bool:
                nonlocal cash, total_stat_fees, total_slippage, total_turnover, skipped_orders_count, total_topup_buys
                frame, row_idx = _get_row(sym, current_date)
                if row_idx is None:
                    return False
                row = frame.iloc[row_idx]
                bar = execution_bar(row)
                actual_open = float(bar["open"])
                actual_low = float(bar["low"])
                _, dec_i = _get_row(sym, d_dec)
                signal_bar = frame.iloc[dec_i] if dec_i is not None else row
                signal_ratio = adjustment_factor(row) / adjustment_factor(signal_bar)
                prev_close_exec = p_decision_close / signal_ratio
                raw_cap = prev_close_exec * (1.0 + cfg.limit_cap_pct)
                limit_cap_price = round_to_nse_tick(raw_cap, "down")

                raw_buy_price, buy_fill_type = resolve_buy_limit_fill(actual_open, actual_low, limit_cap_price, "day_limit")
                if raw_buy_price is None:
                    if not is_topup:
                        skipped_orders_count += 1
                    return False

                prev_row = frame.iloc[row_idx - 1] if row_idx > 0 else None
                prev_c = previous_close(prev_row, row) if prev_row is not None else actual_open
                if cfg.enforce_upper_circuit_rejection and is_locked_up(actual_open, float(bar["high"]), actual_low, float(bar["close"]), prev_c):
                    if not is_topup:
                        skipped_orders_count += 1
                    return False

                shares_submitted = calc_prev_close_buy_shares(
                    slot_budget=alloc,
                    prev_close=prev_close_exec,
                    limit_px=limit_cap_price,
                    amo_cash_reserve_pct=0.0,
                    fees_buffer_pct=cfg.fees_buffer_pct,
                )
                max_exec_val = to50 * float(cfg.max_volume_participation_pct) if to50 > 0 else float("inf")
                if math.isfinite(max_exec_val) and raw_buy_price > 0:
                    shares_submitted = min(shares_submitted, int(max_exec_val // raw_buy_price))
                if shares_submitted <= 0:
                    if not is_topup:
                        skipped_orders_count += 1
                    return False

                fill_price = raw_buy_price * (1.0 + float(cfg.slippage_pct))
                gross_buy_val = shares_submitted * raw_buy_price
                slipped_buy_val = shares_submitted * fill_price
                buy_slip_loss = slipped_buy_val - gross_buy_val
                buy_fees = calc_buy_fees_exact(slipped_buy_val, current_date, cfg)
                total_outlay = slipped_buy_val + buy_fees["total"]

                while total_outlay > cash and shares_submitted > 0:
                    shares_submitted -= 1
                    fill_price = raw_buy_price * (1.0 + float(cfg.slippage_pct))
                    gross_buy_val = shares_submitted * raw_buy_price
                    slipped_buy_val = shares_submitted * fill_price
                    buy_slip_loss = slipped_buy_val - gross_buy_val
                    buy_fees = calc_buy_fees_exact(slipped_buy_val, current_date, cfg)
                    total_outlay = slipped_buy_val + buy_fees["total"]

                min_thresh = 2500.0 if is_topup else 0.25 * target_alloc_per_stock
                if shares_submitted <= 0 or slipped_buy_val < min_thresh:
                    if not is_topup:
                        skipped_orders_count += 1
                    return False

                cash -= total_outlay
                total_stat_fees += buy_fees["total"]
                total_slippage += buy_slip_loss
                total_turnover += gross_buy_val

                if sym not in open_positions:
                    open_positions[sym] = {
                        "symbol": sym,
                        "shares": shares_submitted,
                        "entry_date": current_date,
                        "price_adjustment_factor": adjustment_factor(row),
                        "tax_lots": [{"shares": shares_submitted, "entry_date": current_date, "outlay": total_outlay, "buy_stt": buy_fees["stt"]}],
                        "entry_raw_price": raw_buy_price,
                        "entry_fill_price": fill_price,
                        "entry_fill_type": buy_fill_type,
                        "entry_slip_loss": buy_slip_loss,
                        "buy_fees": dict(buy_fees),
                        "total_entry_outlay": total_outlay,
                        "deferral_days": 0,
                    }
                else:
                    pos = open_positions[sym]
                    old_sh = pos["shares"]
                    new_sh = old_sh + shares_submitted
                    pos["entry_raw_price"] = ((old_sh * pos["entry_raw_price"]) + (shares_submitted * raw_buy_price)) / new_sh
                    pos["entry_fill_price"] = ((old_sh * pos["entry_fill_price"]) + (shares_submitted * fill_price)) / new_sh
                    pos["shares"] = new_sh
                    pos["tax_lots"].append({"shares": shares_submitted, "entry_date": current_date, "outlay": total_outlay, "buy_stt": buy_fees["stt"]})
                    pos["total_entry_outlay"] += total_outlay
                    pos["entry_slip_loss"] += buy_slip_loss
                    pos["buy_fees"]["total"] += buy_fees["total"]
                    pos["buy_fees"]["stt"] += buy_fees["stt"]
                    total_topup_buys += 1
                return True

            had_rebal_skips = False
            for sym in new_buys:
                if len(open_positions) >= active_slots or cash < 1000.0:
                    break
                row_c = ranked_df.loc[sym]
                p_dec_close = float(row_c["close"])
                to50 = float(row_c["turnover_50d"]) if "turnover_50d" in row_c else float("inf")
                max_exec_val = to50 * float(cfg.max_volume_participation_pct) if to50 > 0 else float("inf")
                open_rem = max(1, active_slots - len(open_positions))
                alloc = min(target_alloc_per_stock, cash / float(open_rem), cash, max_exec_val)
                if alloc < 0.25 * target_alloc_per_stock:
                    had_rebal_skips = True
                    continue
                ok = _try_execute_buy(sym, alloc, p_dec_close, to50, is_topup=False)
                if not ok:
                    had_rebal_skips = True

            # Optional top-ups on standard monthly non-catchup rebalances when slots full & Bull regime
            if (
                topup_mode != "none"
                and (not is_catchup)
                and len(open_positions) >= active_slots
                and (not strat.regime_below(d_dec))
            ):
                trigger_ok = (
                    (topup_mode == "batch_125" and cash >= 1.25 * target_alloc_per_stock)
                    or (topup_mode == "prorata_always" and cash >= 3500.0)
                )
                if trigger_ok:
                    def_cap = 0.90 if topup_mode == "batch_125" else 0.95
                    # Identify underweight held positions that still qualify as leaders (Close >= 1.03*EMA100 & Supertrend==1)
                    topup_cands = []
                    for sym, pos in open_positions.items():
                        if sym in pending_circuit_exits or sym in just_sold_today:
                            continue
                        frame, dec_i = _get_row(sym, d_dec)
                        if dec_i is None:
                            continue
                        r = frame.iloc[dec_i]
                        t_close = nominal_price(r)
                        if (
                            str(r["series"]) == "EQ"
                            and float(r["adt50m"]) >= MIN_ADT
                            and t_close >= MIN_PRICE
                            and (active_price_cap is None or t_close < float(active_price_cap))
                            and float(r["close"]) >= ENTRY_EMA_BUFFER * float(r["ema100"])
                            and int(r["supertrend_dir"]) == 1
                        ):
                            cur_val = pos["shares"] * _dec_val(sym, pos)
                            deficit = target_alloc_per_stock - cur_val
                            if cur_val < def_cap * target_alloc_per_stock and deficit >= 2500.0:
                                mom = float(r["mom_6m"]) if pd.notna(r["mom_6m"]) else -9999.0
                                topup_cands.append((mom, sym, deficit, t_close, float(r["adt50m"])))
                    topup_cands.sort(reverse=True)
                    for _, sym, deficit, p_dec_close, to50 in topup_cands:
                        if cash < 2600.0:
                            break
                        alloc = min(deficit, cash - 100.0)
                        if alloc < 2500.0:
                            continue
                        ok = _try_execute_buy(sym, alloc, p_dec_close, to50, is_topup=True)
                        if ok and log_topups:
                            print(f"   [TOPUP_EVENT] exec={current_date.strftime('%Y-%m-%d')} sym={sym} alloc=Rs {alloc:,.0f} slot_target=Rs {target_alloc_per_stock:,.0f} equity=Rs {pretrade_equity:,.0f}", flush=True)

            if len(open_positions) < active_slots and had_rebal_skips and (not is_catchup):
                if idx + 1 < len(eval_timeline):
                    next_day = eval_timeline[idx + 1]
                    if next_day not in exec_dates_set:
                        exec_dates_set.add(next_day)
                        exec_to_decision_map[next_day] = current_date
                        scheduled_catchup_sessions.add(next_day)

        # STEP 4: Daily structural exit check
        for sym in sorted(open_positions):
            frame, row_idx = _get_row(sym, current_date)
            if row_idx is None:
                continue
            r = frame.iloc[row_idx]
            ema = float(r["ema100"])
            if not np.isnan(ema) and float(r["close"]) < ema and sym not in pending_circuit_exits:
                queued_structural_exits[sym] = "STRUCTURAL_EMA100"

        # STEP 5: Daily mark-to-market
        holdings_market_val = 0.0
        for sym in sorted(open_positions):
            pos = open_positions[sym]
            frame, row_idx = _get_row(sym, current_date)
            if row_idx is not None:
                c_price = nominal_price(frame.iloc[row_idx])
                holdings_market_val += pos["shares"] * c_price
            else:
                prev_r = _prev_row_before(sym, current_date)
                c_price = nominal_price(prev_r) if prev_r is not None else pos["entry_raw_price"]
                holdings_market_val += pos["shares"] * c_price

        # STEP 6: FY tax settlement
        if getattr(cfg, "deduct_annual_tax", False):
            is_last_march = (current_date.month == 3) and (idx == len(eval_timeline) - 1 or eval_timeline[idx + 1].month != 3)
            is_term = (idx == len(eval_timeline) - 1) and (not is_last_march)
            if is_last_march or is_term:
                tax_year = current_date.year + (1 if current_date.month >= 4 else 0)
                fy_trades = closed_trades[last_tax_processed_trade_idx:]
                last_tax_processed_trade_idx = len(closed_trades)
                fy_tax, cf_st_list, cf_lt_list, _ = compute_fy_tax(tax_year, fy_trades, cf_st_list, cf_lt_list)
                if fy_tax > 0:
                    fy_tax_payable_accrued += fy_tax
                    imm = min(max(0.0, cash - 1000.0), fy_tax_payable_accrued)
                    cash -= imm
                    fy_tax_payable_accrued -= imm

        nav_pre = cash + holdings_market_val - fy_tax_payable_accrued
        if idx > 0 and prev_nav_post > 0:
            r_day = (nav_pre / prev_nav_post) - 1.0
            twr_mult *= (1.0 + r_day)
            twr_curve.append(twr_mult)

        dep_today = deposit_map.get(current_date, 0.0)
        if dep_today > 0:
            cash += dep_today
            total_contributed += dep_today
            cashflows.append((current_date, -dep_today))
        nav_post = nav_pre + dep_today
        prev_nav_post = nav_post

        daily_nav_vals.append(nav_post)
        daily_cash_pcts.append((cash / nav_post * 100.0) if nav_post > 0 else 0.0)

    # Terminal cashflow for XIRR
    end_dt = eval_timeline[-1]
    final_nav = daily_nav_vals[-1]
    cashflows.append((end_dt, final_nav))

    years = max((end_dt - eval_timeline[0]).days / 365.25, 1e-6)
    twr_cagr_pct = round(((twr_mult ** (1.0 / years)) - 1.0) * 100.0, 2)
    xirr_pct = compute_xirr(cashflows)

    # TWR Max Drawdown & Sharpe (uncontaminated by cash infusions)
    twr_s = pd.Series(twr_curve)
    if len(twr_s) > 2:
        roll_max = twr_s.cummax()
        twr_mdd = round(float(((twr_s / roll_max) - 1.0).min() * 100.0), 2)
        rets = twr_s.pct_change().dropna()
        rf_d = 0.06 / 252.0
        sharpe = round(float(((rets.mean() - rf_d) / rets.std()) * np.sqrt(252.0)), 2) if rets.std() > 0 else 0.0
    else:
        twr_mdd, sharpe = 0.0, 0.0

    return {
        "final_nav": round(final_nav, 2),
        "total_contributed": round(total_contributed, 2),
        "net_profit": round(final_nav - total_contributed, 2),
        "wealth_multiple": round(final_nav / max(total_contributed, 1.0), 2),
        "twr_cagr_pct": twr_cagr_pct,
        "xirr_pct": xirr_pct,
        "twr_mdd_pct": twr_mdd,
        "twr_sharpe": sharpe,
        "avg_cash_pct": round(float(np.mean(daily_cash_pcts)), 2),
        "trades": int(len(closed_trades)),
        "topup_buys": int(total_topup_buys),
        "stat_fees_inr": round(total_stat_fees, 2),
        "slippage_inr": round(total_slippage, 2),
        "friction_pct_of_contrib": round(((total_stat_fees + total_slippage) / max(total_contributed, 1.0)) * 100.0, 2),
        "skipped_orders": int(skipped_orders_count),
        "cashflows": cashflows,
        "end_date": end_dt,
    }


def main() -> None:
    t0 = time.time()
    print(f"Loading canonical PiT universe from {PANEL} ...", flush=True)
    universe = load_pit_universe("2026-10-30", panel_path=str(PANEL), include_live=False)
    bench = load_benchmark()
    print(f"Loaded {len(universe)} symbols in {time.time() - t0:.1f}s.", flush=True)

    t1 = time.time()
    memo, new_by_date, ind_by_sym = precompute_universe_cache(universe, bench)
    sym_date_idx, sym_dates_arr = build_fast_symbol_maps(ind_by_sym)
    bear_cache: Dict[pd.Timestamp, bool] = {}
    schedule_cache: Dict[Tuple[pd.Timestamp, pd.Timestamp], Dict[pd.Timestamp, pd.Timestamp]] = {}
    print(f"Precomputed cache + O(1) maps in {time.time() - t1:.1f}s.", flush=True)

    cfg0 = base_cfg(
        "write_off",
        rebalance_hold_rank_buffer=1000,
        execution_mode="day_limit",
        sizing_basis="prev_close",
        slippage_model="flat",
        slippage_pct=0.0015,
        round_limit_to_tick=True,
        limit_cap_pct=0.02,
        gap_limit_cap_pct=0.02,
        execution_approach="APPROACH_3",
    )
    strat0 = FastMemoTrendMomentum(cfg0, bench, memo, new_by_date, ind_by_sym, bear_cache, schedule_cache)

    # Mandatory exact parity check against BacktestEngine Phase 4B CAP_2PCT_V2 FULL pessimistic
    tp = time.time()
    p_res = run_sip_simulation(strat0, cfg0, ind_by_sym, sym_date_idx, sym_dates_arr, *COHORTS["FULL"], deposit_mode="none")
    p4b_ref = json.loads((P4B_RUNS_DIR / "CAP_2PCT_V2_FULL_pessimistic.json").read_text(encoding="utf-8"))
    if abs(p_res["final_nav"] - p4b_ref["final_nav"]) > 0.05 or p_res["trades"] != p4b_ref["trades"]:
        raise RuntimeError(f"SIP_ENGINE_PARITY_FAIL: fast={p_res} vs p4b={p4b_ref}")
    print(
        f"[PARITY PASS in {time.time() - tp:.1f}s] NAV={p_res['final_nav']:.2f} "
        f"TWR_CAGR={p_res['twr_cagr_pct']:.2f}% Trades={p_res['trades']}",
        flush=True,
    )

    arms = [
        ("S0_Lump50k", dict(deposit_mode="none", scale_at_150k=False, scale_smooth_250k=False, topup_mode="none", log_topups=False)),
        ("A0_Monthly_WaitRot", dict(deposit_mode="monthly_after_3m", scale_at_150k=True, scale_smooth_250k=False, topup_mode="none", log_topups=False)),
        ("A1_Rec_BatchTopUp", dict(deposit_mode="monthly_after_3m", scale_at_150k=True, scale_smooth_250k=False, topup_mode="batch_125", log_topups=False)),
        ("A1b_Smooth250k", dict(deposit_mode="monthly_after_3m", scale_at_150k=False, scale_smooth_250k=True, topup_mode="batch_125", log_topups=False)),
        ("A3_Monthly_ProRata", dict(deposit_mode="monthly_after_3m", scale_at_150k=True, scale_smooth_250k=False, topup_mode="prorata_always", log_topups=False)),
    ]

    summary_rows: List[Dict[str, Any]] = []
    for cohort, (s_dt, e_dt) in COHORTS.items():
        for arm_name, kw in arms:
            run_kw = dict(kw)
            if cohort == "FULL" and arm_name in ("A1_Rec_BatchTopUp", "A1b_Smooth250k"):
                run_kw["log_topups"] = True
            ts = time.time()
            res = run_sip_simulation(
                strat0, cfg0, ind_by_sym, sym_date_idx, sym_dates_arr, s_dt, e_dt, **run_kw
            )
            b_res = compute_matched_index_sip(bench, res["cashflows"], res["end_date"])
            row = {
                "cohort": cohort,
                "arm": arm_name,
                "contrib_inr": res["total_contributed"],
                "final_nav": res["final_nav"],
                "net_profit": res["net_profit"],
                "multiple": res["wealth_multiple"],
                "twr_cagr": res["twr_cagr_pct"],
                "xirr": res["xirr_pct"],
                "n500_sip_xirr": b_res["bench_xirr_pct"],
                "xirr_alpha_pp": round(res["xirr_pct"] - b_res["bench_xirr_pct"], 2),
                "n500_sip_val": b_res["bench_final_val"],
                "twr_mdd": res["twr_mdd_pct"],
                "twr_sharpe": res["twr_sharpe"],
                "avg_cash_pct": res["avg_cash_pct"],
                "trades": res["trades"],
                "topups": res["topup_buys"],
                "friction_pct": res["friction_pct_of_contrib"],
            }
            summary_rows.append(row)
            print(
                f"[{cohort:12s}] {arm_name:18s}: Contrib={row['contrib_inr']:>9,.0f} NAV={row['final_nav']:>11,.0f} "
                f"TWR={row['twr_cagr']:5.2f}% XIRR={row['xirr']:5.2f}% (N500={row['n500_sip_xirr']:5.2f}%) "
                f"Cash={row['avg_cash_pct']:4.1f}% TopUps={row['topups']:3d} ({time.time() - ts:.1f}s)",
                flush=True,
            )

    df = pd.DataFrame(summary_rows)
    df.to_csv(OUT_DIR / "sip_scaling_summary.csv", index=False)
    print("\n=== SIP SCALING SUMMARY ===")
    pd.set_option("display.width", 260)
    pd.set_option("display.max_columns", 25)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
