"""Read-only attribution core for Stage 1 Champion TrendMomentumPIT Winner-Capture Attribution.

Reuses production `BacktestEngine`, `TrendMomentumPITStrategy`, `fees`, `execution`,
`price_basis`, `tax_india`, and `metrics` without modifying any file under `src/` or `scripts/`.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np
import pandas as pd

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.engine import BacktestEngine, apply_entry_price_cap
from nse_quant_lab.execution import is_locked_down, is_locked_up
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from nse_quant_lab.metrics import calculate_financial_metrics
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
from research.eval_v2.multibagger import evaluate_episode_capture_v2
from research.eval_v2.selection import evaluate_weekly_capped_suite_v2

PRIMARY_BUCKET_ORDER: Tuple[str, ...] = (
    "P1_CAPTURED_2X_PLUS",
    "P2_EXITED_EARLY_PROFITABLE",
    "P3_STOPPED_OUT_LOSS_OR_FLAT",
    "B1_EXEC_GAP_OR_CIRCUIT_SKIP",
    "B2_EXEC_UNAFFORDABLE_PRICE",
    "B3_PORTFOLIO_SLOTS_FULL",
    "B4_CASH_EXHAUSTED_OR_SUBMIN",
    "B5_RANKED_OUTSIDE_TOP15",
    "B6_TECHNICAL_FILTER_FAIL",
    "B7_UNIVERSE_LIQ_PRICE_HIST_FAIL",
    "B8_REGIME_BEAR_BLOCKED",
    "B9_CADENCE_NO_SCHEDULED_DATE",
)


def build_champion_universe_indicators(
    universe_raw: Dict[str, pd.DataFrame],
    benchmark: pd.Series,
    config: BacktestConfig,
) -> Dict[str, pd.DataFrame]:
    """Compute native TrendMomentumPIT indicators unconditionally per symbol."""
    strat = TrendMomentumPITStrategy(config=config, benchmark=benchmark, use_regime=True)
    out: Dict[str, pd.DataFrame] = {}
    for sym, df in universe_raw.items():
        ind = strat.compute_indicators(df, config)
        if not ind.empty:
            out[sym] = ind
    return out


def _evaluate_candidate_snapshot(
    universe_ind: Dict[str, pd.DataFrame],
    strategy: TrendMomentumPITStrategy,
    decision_date: pd.Timestamp,
    open_positions: Dict[str, Any],
    ranked_df: pd.DataFrame,
    track_symbols: Optional[Set[str]] = None,
) -> Tuple[bool, List[Dict[str, Any]]]:
    """Inspect all tracked/eligible symbols at decision_date using exact champion logic."""
    is_bear = bool(strategy.use_regime and strategy.regime_below(decision_date))
    ranked_list = list(ranked_df.index)
    overall_rank_map = {str(s): i + 1 for i, s in enumerate(ranked_list)}

    new_only_list = [str(s) for s in ranked_list if str(s) not in open_positions]
    new_rank_map = {s: i + 1 for i, s in enumerate(new_only_list)}

    eval_syms = set(ranked_list) | set(open_positions.keys())
    if track_symbols is not None:
        eval_syms |= track_symbols

    dt64 = np.datetime64(decision_date)
    rows: List[Dict[str, Any]] = []
    for sym in sorted(eval_syms):
        df = universe_ind.get(sym)
        if df is None or df.empty:
            continue
        dates = df["date"].values
        k = int(np.searchsorted(dates, dt64))
        has_exact_bar = k < len(dates) and dates[k] == dt64
        used_fallback = False
        if not has_exact_bar:
            if sym in open_positions and k > 0:
                r = df.iloc[k - 1]
                if (decision_date - pd.to_datetime(r["date"])).days <= 5:
                    used_fallback = True
                else:
                    continue
            else:
                continue
        else:
            r = df.iloc[k]

        series = str(r["series"])
        close_v = float(r["close"])
        ema_v = float(r["ema100"])
        st_v = int(r["supertrend_dir"])
        mom_v = float(r["mom_6m"])
        raw_mom6_v = float(r["raw_mom_6m"]) if "raw_mom_6m" in r else np.nan
        vol6_v = float(r["vol_6m"]) if "vol_6m" in r else np.nan
        adt_v = float(r["adt50m"])
        hist_v = int(r["hist_n"])
        nom_px = nominal_price(r)

        mom_12m_v = np.nan
        if has_exact_bar and k >= 252 and np.isfinite(close_v):
            c_252 = float(df.iloc[k - 252]["close"])
            if np.isfinite(c_252) and c_252 > 0:
                mom_12m_v = close_v / c_252 - 1.0

        eq_ok = series == "EQ"
        adt_ok = np.isfinite(adt_v) and adt_v >= MIN_ADT
        price_ok = np.isfinite(nom_px) and nom_px >= MIN_PRICE
        hist_ok = hist_v >= MIN_HISTORY
        ema103_ok = np.isfinite(ema_v) and close_v >= ENTRY_EMA_BUFFER * ema_v
        ema100_ok = np.isfinite(ema_v) and close_v >= ema_v
        st_ok = st_v == 1
        mom_ok = bool(np.isfinite(mom_v))
        is_held = sym in open_positions

        raw_new_elig = eq_ok and adt_ok and price_ok and hist_ok and ema103_ok and st_ok and mom_ok
        new_elig = (not is_bear) and raw_new_elig
        held_elig = is_held and eq_ok and ema100_ok and close_v > 0.0

        liq_fails: List[str] = []
        if not eq_ok:
            liq_fails.append("NOT_EQ")
        if not adt_ok:
            liq_fails.append("ADT_LT_10CR")
        if not price_ok:
            liq_fails.append("PRICE_LT_10")
        if not hist_ok:
            liq_fails.append("HIST_LT_226")
        if not mom_ok and hist_ok:
            liq_fails.append("MOM_NA")

        tech_fails: List[str] = []
        if not ema103_ok:
            tech_fails.append("EMA100_103")
        if not st_ok:
            tech_fails.append("SUPERTREND")

        fail_liq_sub = "+".join(liq_fails)
        fail_tech_sub = "+".join(tech_fails) if not liq_fails else ""
        ext_ema = ((close_v / ema_v) - 1.0) * 100.0 if (np.isfinite(ema_v) and ema_v > 0) else np.nan

        rows.append({
            "decision_date": decision_date,
            "symbol": sym,
            "has_exact_bar": has_exact_bar,
            "used_fallback": used_fallback,
            "is_bear": is_bear,
            "is_held": is_held,
            "series": series,
            "nominal_close": nom_px,
            "adj_close": close_v,
            "ema100": ema_v,
            "ext_ema100_pct": ext_ema,
            "supertrend_dir": st_v,
            "mom_6m": mom_v,
            "raw_mom_6m": raw_mom6_v,
            "mom_12m": mom_12m_v,
            "vol_6m": vol6_v,
            "adt50m": adt_v,
            "hist_n": hist_v,
            "raw_new_elig": raw_new_elig,
            "new_elig": new_elig,
            "held_elig": held_elig,
            "tm_rank_overall": float(overall_rank_map[sym]) if sym in overall_rank_map else np.nan,
            "tm_rank_new": float(new_rank_map[sym]) if sym in new_rank_map else np.nan,
            "fail_liq_sub": fail_liq_sub,
            "fail_tech_sub": fail_tech_sub,
        })
    return is_bear, rows


def _shadow_replay_with_telemetry(
    universe_ind: Dict[str, pd.DataFrame],
    strategy: TrendMomentumPITStrategy,
    config: BacktestConfig,
    eval_start_date: str,
    eval_end_date: str,
    track_symbols: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Exact BacktestEngine mirror capturing candidate pool, slot, and execution telemetry."""
    all_dates = sorted({
        pd.Timestamp(d) for df in universe_ind.values() if not df.empty for d in df["date"]
    })
    eval_start = pd.to_datetime(eval_start_date)
    eval_end = pd.to_datetime(eval_end_date)
    eval_timeline = [d for d in all_dates if eval_start <= d <= eval_end]

    exec_to_decision_map = strategy.get_rebalance_schedule(all_dates, eval_start, eval_end, config)
    exec_dates_set = set(exec_to_decision_map.keys())

    def _slip(sym: str, bar: Any, price: float, shares: int, side: str) -> float:
        return strategy.slippage_pct_for(sym, bar, price, shares, side)

    cash = float(config.initial_capital)
    open_positions: Dict[str, Dict[str, Any]] = {}
    closed_trades: List[Dict[str, Any]] = []
    order_ledger: List[Dict[str, Any]] = []
    execution_ledger: List[Dict[str, Any]] = []
    daily_nav_history: List[Dict[str, Any]] = []
    decision_rows: List[Dict[str, Any]] = []
    candidate_rows: List[Dict[str, Any]] = []

    order_id_counter = 0
    exec_id_counter = 0
    total_brokerage = total_stt = total_stamp_duty = 0.0
    total_exchange_txn = total_sebi = total_gst = total_dp_charges = 0.0
    total_slippage = total_turnover = 0.0
    skipped_orders_count = 0

    pending_circuit_exits: Dict[str, Dict[str, Any]] = {}
    queued_structural_exits: Dict[str, str] = {}
    scheduled_catchup_sessions: set = set()

    carried_forward_stcl = carried_forward_ltcl = 0.0
    cf_st_list: List[Tuple[int, float]] = []
    cf_lt_list: List[Tuple[int, float]] = []
    fy_tax_payable_accrued = 0.0
    last_tax_processed_trade_idx = 0

    def _record_sell_trade(sym: str, pos: Dict[str, Any], raw_exit_price: float, fill_price: float,
                           sell_fees: Dict[str, float], cash_received: float, slip_loss: float,
                           reason: str, current_date: pd.Timestamp, date_str: str,
                           deferral_days: int = 0) -> None:
        nonlocal order_id_counter, exec_id_counter, total_brokerage, total_stt, total_exchange_txn
        nonlocal total_sebi, total_gst, total_dp_charges, total_slippage, total_turnover
        shares = pos["shares"]
        gross_proceeds = shares * raw_exit_price
        total_brokerage += sell_fees["brokerage"]
        total_stt += sell_fees["stt"]
        total_exchange_txn += sell_fees["exchange_txn"]
        total_sebi += sell_fees["sebi"]
        total_gst += sell_fees["gst"]
        total_dp_charges += sell_fees["dp_charges"]
        total_slippage += slip_loss
        total_turnover += gross_proceeds

        order_id_counter += 1
        order_ledger.append({
            "order_id": order_id_counter, "date": date_str, "symbol": sym,
            "action": "SELL", "shares": shares, "order_type": "EXIT_AT_OPEN",
            "status": "FILLED", "reason": reason, "deferral_days": deferral_days,
        })
        exec_id_counter += 1
        execution_ledger.append({
            "exec_id": exec_id_counter, "order_id": order_id_counter, "date": date_str,
            "symbol": sym, "action": "SELL", "shares": shares, "raw_price": raw_exit_price,
            "fill_price": fill_price, "gross_val": gross_proceeds, "net_cash": cash_received,
            "fees": sell_fees["total"], "slippage": slip_loss,
        })
        closed_trades.append({
            "symbol": sym,
            "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
            "entry_price": pos["entry_raw_price"],
            "entry_fill_price": pos["entry_fill_price"],
            "exit_date": date_str,
            "exit_price": raw_exit_price,
            "exit_fill_price": fill_price,
            "shares": shares,
            "hold_days": (current_date - pos["entry_date"]).days,
            "tax_lots": sale_tax_lots(pos, shares, cash_received, current_date, fill_price, sell_fees),
            "gross_pnl": (raw_exit_price - pos["entry_raw_price"]) * shares,
            "net_pnl": cash_received - pos["total_entry_outlay"],
            "total_fees": pos["buy_fees"]["total"] + sell_fees["total"],
            "total_slippage": pos["entry_slip_loss"] + slip_loss,
            "exit_reason": reason,
            "deferral_days": deferral_days,
        })

    for idx, current_date in enumerate(eval_timeline):
        date_str = current_date.strftime("%Y-%m-%d")
        if fy_tax_payable_accrued > 0 and cash > 1000.0:
            tax_payment = min(cash - 1000.0, fy_tax_payable_accrued)
            cash -= tax_payment
            fy_tax_payable_accrued -= tax_payment

        missing_policy = getattr(config, "missing_held_bar_policy", "strict")
        frac_policy = getattr(config, "fractional_entitlement_policy", "strict")
        unverified_policy = getattr(config, "unverified_share_action_policy", "strict")
        for sym in sorted(open_positions):
            frame = universe_ind.get(sym)
            today_rows = frame.loc[frame["date"] == current_date] if frame is not None else None
            if frame is None or today_rows.empty:
                ended = frame is not None and not frame.empty and current_date > frame["date"].max()
                if missing_policy == "strict" or frame is None or frame.empty:
                    raise ValueError(f"MISSING_HELD_BAR: {sym} on {date_str}; no executable liquidation inferred")
                if not ended:
                    continue
                pos = open_positions[sym]
                last_row = frame.iloc[-1]
                shares = pos["shares"]
                if missing_policy == "last_close":
                    raw_exit_price = nominal_price(last_row)
                    fill_price = raw_exit_price * (1.0 - _slip(sym, last_row, raw_exit_price, shares, "SELL_DELIST"))
                    net_proceeds_slip = shares * fill_price
                    slip_loss = shares * raw_exit_price - net_proceeds_slip
                    sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, config)
                else:
                    raw_exit_price = fill_price = 0.0
                    net_proceeds_slip = slip_loss = 0.0
                    sell_fees = {"total": 0.0, "brokerage": 0.0, "stt": 0.0, "exchange_txn": 0.0, "sebi": 0.0, "gst": 0.0, "dp_charges": 0.0}
                cash_received = net_proceeds_slip - sell_fees["total"]
                cash += cash_received
                _record_sell_trade(
                    sym, pos, raw_exit_price, fill_price, sell_fees, cash_received, slip_loss,
                    f"RESEARCH_{missing_policy.upper()}_DATA_ENDED", current_date, date_str, 0
                )
                del open_positions[sym]
                pending_circuit_exits.pop(sym, None)
                queued_structural_exits.pop(sym, None)
                continue
            apply_share_action(open_positions[sym], today_rows.iloc[0], current_date, frac_policy, unverified_policy)

        # STEP 1: RETRY LOWER-CIRCUIT DEFERRED EXITS
        for sym in sorted(list(pending_circuit_exits.keys())):
            if sym not in open_positions:
                del pending_circuit_exits[sym]
                continue
            pos = open_positions[sym]
            df_sym = universe_ind.get(sym)
            if df_sym is None:
                continue
            day_rows = df_sym.loc[df_sym["date"] == current_date]
            if day_rows.empty:
                continue
            bar = execution_bar(day_rows.iloc[0])
            prev_rows = df_sym.loc[df_sym["date"] < current_date]
            prev_close = previous_close(prev_rows.iloc[-1], day_rows.iloc[0]) if not prev_rows.empty else float(bar["close"])
            orig_exit_reason = pending_circuit_exits[sym].get("original_reason", "CIRCUIT_EXIT")
            if config.enforce_lower_circuit_deferral and is_locked_down(bar["open"], bar["high"], bar["low"], bar["close"], prev_close):
                pos["deferral_days"] = pos.get("deferral_days", 0) + 1
                order_id_counter += 1
                order_ledger.append({
                    "order_id": order_id_counter, "date": date_str, "symbol": sym, "action": "SELL",
                    "shares": pos["shares"], "order_type": "EXIT_AT_OPEN", "status": "DEFERRED_LOWER_CIRCUIT",
                    "reason": f"Circuit lock deferral: {bar['low']}", "deferral_days": pos["deferral_days"],
                })
                pending_circuit_exits[sym]["order_id"] = order_id_counter
                continue
            raw_exit_price = float(bar["open"])
            fill_price = raw_exit_price * (1.0 - _slip(sym, bar, raw_exit_price, pos["shares"], "SELL"))
            net_proceeds_slip = pos["shares"] * fill_price
            slip_loss = pos["shares"] * raw_exit_price - net_proceeds_slip
            sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, config)
            cash_received = net_proceeds_slip - sell_fees["total"]
            cash += cash_received
            _record_sell_trade(
                sym, pos, raw_exit_price, fill_price, sell_fees, cash_received, slip_loss,
                f"{orig_exit_reason}_UNLOCKED", current_date, date_str, pos.get("deferral_days", 0)
            )
            del open_positions[sym]
            del pending_circuit_exits[sym]

        # STEP 2: QUEUED STRUCTURAL EXITS
        processed_structural_exits = []
        for sym in sorted(list(queued_structural_exits.keys())):
            if sym not in open_positions or sym in pending_circuit_exits:
                processed_structural_exits.append(sym)
                continue
            pos = open_positions[sym]
            df_sym = universe_ind.get(sym)
            if df_sym is None:
                continue
            day_rows = df_sym.loc[df_sym["date"] == current_date]
            if day_rows.empty:
                continue
            bar = execution_bar(day_rows.iloc[0])
            prev_rows = df_sym.loc[df_sym["date"] < current_date]
            prev_close = previous_close(prev_rows.iloc[-1], day_rows.iloc[0]) if not prev_rows.empty else float(bar["close"])
            exit_reason = queued_structural_exits[sym]
            if config.enforce_lower_circuit_deferral and is_locked_down(bar["open"], bar["high"], bar["low"], bar["close"], prev_close):
                pos["deferral_days"] = 1
                order_id_counter += 1
                order_ledger.append({
                    "order_id": order_id_counter, "date": date_str, "symbol": sym, "action": "SELL",
                    "shares": pos["shares"], "order_type": "EXIT_AT_OPEN", "status": "DEFERRED_LOWER_CIRCUIT",
                    "reason": f"Lower circuit lock: Open=Low={bar['low']}", "deferral_days": 1,
                })
                pending_circuit_exits[sym] = {"order_id": order_id_counter, "original_reason": exit_reason}
                processed_structural_exits.append(sym)
                continue
            raw_exit_price = float(bar["open"])
            fill_price = raw_exit_price * (1.0 - _slip(sym, bar, raw_exit_price, pos["shares"], "SELL"))
            net_proceeds_slip = pos["shares"] * fill_price
            slip_loss = pos["shares"] * raw_exit_price - net_proceeds_slip
            sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, config)
            cash_received = net_proceeds_slip - sell_fees["total"]
            cash += cash_received
            _record_sell_trade(
                sym, pos, raw_exit_price, fill_price, sell_fees, cash_received, slip_loss,
                exit_reason, current_date, date_str, 0
            )
            del open_positions[sym]
            processed_structural_exits.append(sym)
        for sym in processed_structural_exits:
            queued_structural_exits.pop(sym, None)

        # STEP 3: SCHEDULED REBALANCE + TELEMETRY
        if current_date in exec_dates_set:
            is_catchup_session = current_date in scheduled_catchup_sessions
            d_dec = exec_to_decision_map[current_date]
            open_pos_snapshot = dict(open_positions)

            unfiltered_ranked = strategy.select_entry_candidates(universe_ind, d_dec, open_positions, config)
            ranked_df = apply_entry_price_cap(unfiltered_ranked, open_positions, config)
            hold_buf = getattr(config, "rebalance_hold_rank_buffer", config.portfolio_size)
            allowed_hold_symbols = list(unfiltered_ranked.head(hold_buf).index)

            rebal_exits = {}
            if not is_catchup_session:
                rebal_exits = strategy.evaluate_rebalance_exits(universe_ind, d_dec, open_positions, allowed_hold_symbols, config)

            for sym, exit_reason in rebal_exits.items():
                if sym not in open_positions or sym in pending_circuit_exits:
                    continue
                pos = open_positions[sym]
                df_sym = universe_ind.get(sym)
                if df_sym is None:
                    continue
                day_rows = df_sym.loc[df_sym["date"] == current_date]
                if day_rows.empty:
                    continue
                bar = execution_bar(day_rows.iloc[0])
                prev_rows = df_sym.loc[df_sym["date"] < current_date]
                prev_close = previous_close(prev_rows.iloc[-1], day_rows.iloc[0]) if not prev_rows.empty else float(bar["close"])
                if config.enforce_lower_circuit_deferral and is_locked_down(bar["open"], bar["high"], bar["low"], bar["close"], prev_close):
                    pos["deferral_days"] = 1
                    order_id_counter += 1
                    order_ledger.append({
                        "order_id": order_id_counter, "date": date_str, "symbol": sym, "action": "SELL",
                        "shares": pos["shares"], "order_type": "EXIT_AT_OPEN", "status": "DEFERRED_LOWER_CIRCUIT",
                        "reason": f"Circuit lock on rebalance: {bar['low']}", "deferral_days": 1,
                    })
                    pending_circuit_exits[sym] = {"order_id": order_id_counter, "original_reason": exit_reason}
                    continue
                raw_exit_price = float(bar["open"])
                fill_price = raw_exit_price * (1.0 - _slip(sym, bar, raw_exit_price, pos["shares"], "SELL"))
                net_proceeds_slip = pos["shares"] * fill_price
                slip_loss = pos["shares"] * raw_exit_price - net_proceeds_slip
                sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, config)
                cash_received = net_proceeds_slip - sell_fees["total"]
                cash += cash_received
                _record_sell_trade(
                    sym, pos, raw_exit_price, fill_price, sell_fees, cash_received, slip_loss,
                    exit_reason, current_date, date_str, 0
                )
                del open_positions[sym]

            def _decision_value_per_share(sym_k: str, p_v: Dict[str, Any]) -> float:
                frame = universe_ind.get(sym_k)
                if frame is None:
                    return p_v["entry_raw_price"]
                dec_rows = frame.loc[frame["date"] == d_dec]
                if dec_rows.empty:
                    return p_v["entry_raw_price"]
                today_rows = frame.loc[frame["date"] == current_date]
                if today_rows.empty:
                    return nominal_price(dec_rows.iloc[0])
                return previous_close(dec_rows.iloc[0], today_rows.iloc[0])

            holdings_est_val = sum(p["shares"] * _decision_value_per_share(s_k, p) for s_k, p in open_positions.items())
            pretrade_equity = cash + holdings_est_val
            target_alloc_per_stock = pretrade_equity / float(config.portfolio_size)
            if fy_tax_payable_accrued > 0 and cash > 1000.0:
                tax_payment = min(cash - 1000.0, fy_tax_payable_accrued)
                cash -= tax_payment
                fy_tax_payable_accrued -= tax_payment

            cash_before_buys = cash
            approach = getattr(config, "execution_approach", "APPROACH_3")
            just_sold_today = set(rebal_exits.keys())
            open_positions_before_buys = len(open_positions)
            open_slots = max(0, config.portfolio_size - len(open_positions))

            slip_cap = max(float(config.slippage_pct), 0.0025)
            buffer_div = (1.0 + config.limit_cap_pct) * (1.0 + slip_cap) * (1.0 + config.fees_buffer_pct)
            effective_slot_alloc = min(target_alloc_per_stock, cash / max(1, open_slots))
            max_alloc_px = effective_slot_alloc / buffer_div

            if approach in ("APPROACH_1B", "APPROACH_3"):
                candidate_pool = [
                    s for s in list(ranked_df.index)
                    if s not in open_positions and s not in just_sold_today and s not in pending_circuit_exits
                    and float(ranked_df.loc[s, "close"]) <= max_alloc_px
                ]
                new_buys = candidate_pool[:open_slots]
            elif approach == "APPROACH_1A":
                candidate_pool = [
                    s for s in list(ranked_df.index)
                    if s not in open_positions and s not in just_sold_today and s not in pending_circuit_exits
                ]
                new_buys = candidate_pool[:open_slots]
            else:
                candidate_pool = list(ranked_df.index)
                new_buys = [s for s in candidate_pool if s not in open_positions and s not in just_sold_today and s not in pending_circuit_exits]

            unheld_ranked_all = [
                s for s in list(ranked_df.index)
                if s not in open_positions and s not in just_sold_today and s not in pending_circuit_exits
            ]
            # Exact per-symbol replay disposition
            filled_syms: Set[str] = set()
            gap_skips: Set[str] = set()
            circuit_skips: Set[str] = set()
            cash_or_submin_skips: Set[str] = set()
            loop_broken_cash = False
            slots_full_during_loop = False

            had_rebal_skips = False
            for sym in new_buys:
                if len(open_positions) >= config.portfolio_size:
                    slots_full_during_loop = True
                    break
                if cash < 1000.0:
                    loop_broken_cash = True
                    break

                row_c = ranked_df.loc[sym]
                p_decision_close = float(row_c["close"])
                max_vol_pct = getattr(config, "max_volume_participation_pct", 0.10)
                to50 = float(row_c["turnover_50d"]) if "turnover_50d" in row_c else float("inf")
                max_exec_val = to50 * max_vol_pct if to50 > 0 else float("inf")

                open_slots_remain = max(1, config.portfolio_size - len(open_positions))
                slot_cash_share = cash / float(open_slots_remain) if approach in ("APPROACH_1B", "APPROACH_3") else cash
                alloc = min(target_alloc_per_stock, slot_cash_share, cash, max_exec_val)
                if alloc < 0.25 * target_alloc_per_stock:
                    had_rebal_skips = True
                    cash_or_submin_skips.add(sym)
                    continue

                df_sym = universe_ind.get(sym)
                if df_sym is None:
                    continue
                day_rows = df_sym.loc[df_sym["date"] == current_date]
                if day_rows.empty:
                    continue
                bar = execution_bar(day_rows.iloc[0])
                actual_open = float(bar["open"])

                signal_bar = df_sym.loc[df_sym["date"] == d_dec].iloc[-1]
                signal_ratio = adjustment_factor(day_rows.iloc[0]) / adjustment_factor(signal_bar)
                limit_cap_price = p_decision_close / signal_ratio * (1.0 + config.limit_cap_pct)
                if actual_open > limit_cap_price:
                    had_rebal_skips = True
                    skipped_orders_count += 1
                    gap_skips.add(sym)
                    order_id_counter += 1
                    order_ledger.append({
                        "order_id": order_id_counter, "date": date_str, "symbol": sym, "action": "BUY",
                        "shares": 0, "order_type": "ENTRY_AT_OPEN", "status": "SKIPPED_GAP_LIMIT_EXCEEDED",
                        "reason": f"Open {actual_open:.2f} > Cap {limit_cap_price:.2f}", "deferral_days": 0,
                    })
                    continue

                prev_rows = df_sym.loc[df_sym["date"] < current_date]
                prev_close = previous_close(prev_rows.iloc[-1], day_rows.iloc[0]) if not prev_rows.empty else actual_open
                if config.enforce_upper_circuit_rejection and is_locked_up(
                    actual_open, float(bar["high"]), float(bar["low"]), float(bar["close"]), prev_close
                ):
                    had_rebal_skips = True
                    skipped_orders_count += 1
                    circuit_skips.add(sym)
                    order_id_counter += 1
                    order_ledger.append({
                        "order_id": order_id_counter, "date": date_str, "symbol": sym, "action": "BUY",
                        "shares": 0, "order_type": "ENTRY_AT_OPEN", "status": "SKIPPED_UPPER_CIRCUIT",
                        "reason": "Locked upper circuit", "deferral_days": 0,
                    })
                    continue

                buffer_mult = 1.0 + config.fees_buffer_pct
                sized_shares = int(alloc // (actual_open * buffer_mult))
                est_fill_px = actual_open * (1.0 + _slip(sym, bar, actual_open, max(sized_shares, 1), "BUY"))
                shares_submitted = int(alloc // (est_fill_px * buffer_mult))
                if shares_submitted <= 0:
                    had_rebal_skips = True
                    skipped_orders_count += 1
                    cash_or_submin_skips.add(sym)
                    continue

                fill_price = actual_open * (1.0 + _slip(sym, bar, actual_open, shares_submitted, "BUY"))
                gross_buy_val = shares_submitted * actual_open
                slipped_buy_val = shares_submitted * fill_price
                buy_slip_loss = slipped_buy_val - gross_buy_val
                buy_fees = calc_buy_fees_exact(slipped_buy_val, current_date, config)
                total_outlay = slipped_buy_val + buy_fees["total"]

                while total_outlay > cash and shares_submitted > 0:
                    shares_submitted -= 1
                    fill_price = actual_open * (1.0 + _slip(sym, bar, actual_open, max(shares_submitted, 1), "BUY"))
                    gross_buy_val = shares_submitted * actual_open
                    slipped_buy_val = shares_submitted * fill_price
                    buy_slip_loss = slipped_buy_val - gross_buy_val
                    buy_fees = calc_buy_fees_exact(slipped_buy_val, current_date, config)
                    total_outlay = slipped_buy_val + buy_fees["total"]

                if shares_submitted <= 0 or slipped_buy_val < 0.25 * target_alloc_per_stock:
                    had_rebal_skips = True
                    skipped_orders_count += 1
                    cash_or_submin_skips.add(sym)
                    order_id_counter += 1
                    order_ledger.append({
                        "order_id": order_id_counter, "date": date_str, "symbol": sym, "action": "BUY",
                        "shares": shares_submitted, "order_type": "ENTRY_AT_OPEN", "status": "REJECTED_INSUFFICIENT_CASH",
                        "reason": f"Required {total_outlay:.2f} > Cash {cash:.2f}", "deferral_days": 0,
                    })
                    continue

                cash -= total_outlay
                total_brokerage += buy_fees["brokerage"]
                total_stt += buy_fees["stt"]
                total_stamp_duty += buy_fees["stamp_duty"]
                total_exchange_txn += buy_fees["exchange_txn"]
                total_sebi += buy_fees["sebi"]
                total_gst += buy_fees["gst"]
                total_slippage += buy_slip_loss
                total_turnover += gross_buy_val

                order_id_counter += 1
                order_ledger.append({
                    "order_id": order_id_counter, "date": date_str, "symbol": sym, "action": "BUY",
                    "shares": shares_submitted, "order_type": "ENTRY_AT_OPEN", "status": "FILLED",
                    "reason": f"RANK_{ranked_df.loc[sym, 'rank'] if 'rank' in ranked_df.columns else 1}", "deferral_days": 0,
                })
                exec_id_counter += 1
                execution_ledger.append({
                    "exec_id": exec_id_counter, "order_id": order_id_counter, "date": date_str,
                    "symbol": sym, "action": "BUY", "shares": shares_submitted, "raw_price": actual_open,
                    "fill_price": fill_price, "gross_val": gross_buy_val, "net_cash": -total_outlay,
                    "fees": buy_fees["total"], "slippage": buy_slip_loss,
                })
                filled_syms.add(sym)
                open_positions[sym] = {
                    "symbol": sym, "shares": shares_submitted, "entry_date": current_date,
                    "price_adjustment_factor": adjustment_factor(day_rows.iloc[0]),
                    "tax_lots": [{"shares": shares_submitted, "entry_date": current_date, "outlay": total_outlay, "buy_stt": buy_fees["stt"]}],
                    "entry_raw_price": actual_open, "entry_fill_price": fill_price,
                    "entry_slip_loss": buy_slip_loss, "buy_fees": buy_fees,
                    "total_entry_outlay": total_outlay, "deferral_days": 0,
                }

            # Exact attribution of unheld_ranked_all skipped by price cap vs slots/cash/rank
            unheld_pos_map = {s: idx_u for idx_u, s in enumerate(unheld_ranked_all)}
            max_filled_unheld_pos = max((unheld_pos_map[s] for s in filled_syms if s in unheld_pos_map), default=-1)
            remaining_slots_after = max(0, config.portfolio_size - len(open_positions))

            is_bear, snap_rows = _evaluate_candidate_snapshot(
                universe_ind, strategy, d_dec, open_pos_snapshot, ranked_df, track_symbols
            )
            unaff_count = 0
            for cr in snap_rows:
                s = str(cr["symbol"])
                cr["exec_date"] = current_date
                cr["is_catchup"] = is_catchup_session
                cr["open_slots_before_buys"] = open_slots
                cr["cash_before_buys"] = cash_before_buys
                cr["target_alloc_per_stock"] = target_alloc_per_stock
                cr["effective_slot_alloc"] = effective_slot_alloc
                cr["max_alloc_px"] = max_alloc_px

                if s in filled_syms:
                    rep_st = "FILLED"
                elif s in gap_skips:
                    rep_st = "SKIPPED_GAP_LIMIT_EXCEEDED"
                elif s in circuit_skips:
                    rep_st = "SKIPPED_UPPER_CIRCUIT"
                elif s in cash_or_submin_skips:
                    rep_st = "SKIPPED_SUBMIN_OR_CASH"
                elif s in open_pos_snapshot and s not in just_sold_today:
                    rep_st = "ALREADY_HELD"
                elif cr["new_elig"]:
                    u_pos = unheld_pos_map.get(s, 10**9)
                    over_px = float(cr["nominal_close"]) > max_alloc_px
                    bumped_for_price = over_px and open_slots > 0 and cash_before_buys >= 1000.0 and (
                        u_pos < max_filled_unheld_pos
                        or (remaining_slots_after > 0 and cash >= 1000.0 and u_pos < open_slots)
                    )
                    if bumped_for_price:
                        rep_st = "SKIPPED_UNAFFORDABLE_PRICE"
                        unaff_count += 1
                    elif open_slots > 0 and (loop_broken_cash or cash < 1000.0) and cr["tm_rank_overall"] <= config.portfolio_size:
                        rep_st = "BLOCKED_CASH_EXHAUSTED"
                    elif cr["tm_rank_overall"] <= config.portfolio_size:
                        rep_st = "BLOCKED_SLOTS_FULL"
                    else:
                        rep_st = "RANK_OUTSIDE_TOP15"
                elif cr["is_bear"]:
                    rep_st = "REGIME_BEAR_BLOCKED"
                else:
                    rep_st = "NOT_ELIGIBLE"

                cr["replay_status"] = rep_st
                candidate_rows.append(cr)

            decision_rows.append({
                "decision_date": d_dec,
                "exec_date": current_date,
                "is_catchup": is_catchup_session,
                "is_bear": is_bear,
                "cash_before_buys": cash_before_buys,
                "pretrade_equity": pretrade_equity,
                "target_alloc_per_stock": target_alloc_per_stock,
                "open_positions_before_buys": open_positions_before_buys,
                "open_slots": open_slots,
                "effective_slot_alloc": effective_slot_alloc,
                "max_alloc_px": max_alloc_px,
                "eligible_new_n": int(sum(1 for r in snap_rows if r["new_elig"])),
                "eligible_held_n": int(sum(1 for r in snap_rows if r["held_elig"])),
                "candidate_pool_n": len(candidate_pool),
                "new_buys_n": len(new_buys),
                "filled_n": len(filled_syms),
                "unaffordable_bumped_n": unaff_count,
                "gap_skip_n": len(gap_skips),
                "circuit_skip_n": len(circuit_skips),
                "cash_or_submin_skip_n": len(cash_or_submin_skips),
            })

            if approach == "APPROACH_3" and len(open_positions) < config.portfolio_size and had_rebal_skips and not is_catchup_session:
                if idx + 1 < len(eval_timeline):
                    next_day = eval_timeline[idx + 1]
                    if next_day not in exec_dates_set:
                        exec_dates_set.add(next_day)
                        exec_to_decision_map[next_day] = current_date
                        scheduled_catchup_sessions.add(next_day)

        # STEP 4: DAILY STRUCTURAL EXIT CHECK
        daily_structural = strategy.evaluate_daily_exits(universe_ind, current_date, open_positions, config)
        for sym, reason in daily_structural.items():
            if sym not in pending_circuit_exits:
                queued_structural_exits[sym] = reason

        # STEP 5: MTM
        holdings_market_val = 0.0
        for sym in sorted(list(open_positions.keys())):
            pos = open_positions[sym]
            df_sym = universe_ind.get(sym)
            if df_sym is not None:
                day_rows = df_sym.loc[df_sym["date"] <= current_date]
                c_price = nominal_price(day_rows.iloc[-1]) if not day_rows.empty else pos["entry_raw_price"]
            else:
                c_price = pos["entry_raw_price"]
            holdings_market_val += pos["shares"] * c_price

        # STEP 6: ANNUAL TAX
        if getattr(config, "deduct_annual_tax", False):
            is_last_day_of_march = (current_date.month == 3) and (idx == len(eval_timeline) - 1 or eval_timeline[idx + 1].month != 3)
            is_terminal_partial_fy = idx == len(eval_timeline) - 1 and not is_last_day_of_march
            if is_last_day_of_march or is_terminal_partial_fy:
                tax_year = current_date.year + (1 if current_date.month >= 4 else 0)
                fy_trades = closed_trades[last_tax_processed_trade_idx:]
                last_tax_processed_trade_idx = len(closed_trades)
                if getattr(config, "tax_model", "india_fy") == "flat_legacy":
                    stcg_gross = sum(t["net_pnl"] for t in fy_trades if t["hold_days"] < LTCG_MIN_HOLD_DAYS)
                    ltcg_gross = sum(t["net_pnl"] for t in fy_trades if t["hold_days"] >= LTCG_MIN_HOLD_DAYS)
                    net_stcg = stcg_gross - carried_forward_stcl
                    carried_forward_stcl = abs(net_stcg) if net_stcg < 0 else 0.0
                    taxable_stcg = 0.0 if net_stcg < 0 else net_stcg
                    net_ltcg = ltcg_gross - carried_forward_ltcl
                    carried_forward_ltcl = abs(net_ltcg) if net_ltcg < 0 else 0.0
                    if carried_forward_stcl > 0 and net_ltcg > 0:
                        stcl_offset = min(carried_forward_stcl, net_ltcg)
                        net_ltcg -= stcl_offset
                        carried_forward_stcl -= stcl_offset
                    taxable_ltcg = max(0.0, net_ltcg - 125_000.0) if net_ltcg > 0 else 0.0
                    fy_tax = taxable_stcg * 0.20 + taxable_ltcg * 0.125
                else:
                    fy_tax, cf_st_list, cf_lt_list, _ = compute_fy_tax(tax_year, fy_trades, cf_st_list, cf_lt_list)
                    carried_forward_stcl = sum(a for _, a in cf_st_list)
                    carried_forward_ltcl = sum(a for _, a in cf_lt_list)
                if fy_tax > 0:
                    fy_tax_payable_accrued += fy_tax
                    immediate_pay = min(max(0.0, cash - 1000.0), fy_tax_payable_accrued)
                    cash -= immediate_pay
                    fy_tax_payable_accrued -= immediate_pay

        nav = cash + holdings_market_val - fy_tax_payable_accrued
        daily_nav_history.append({
            "date": current_date, "cash": cash, "holdings_val": holdings_market_val,
            "invested_val": holdings_market_val, "nav": nav, "tax_payable": fy_tax_payable_accrued,
            "open_positions": len(open_positions), "open_positions_count": len(open_positions),
        })

    order_cols = ["order_id", "date", "symbol", "action", "shares", "order_type", "status", "reason", "deferral_days"]
    exec_cols = ["exec_id", "order_id", "date", "symbol", "action", "shares", "raw_price", "fill_price", "gross_val", "net_cash", "fees", "slippage"]
    orders_df = pd.DataFrame(order_ledger) if order_ledger else pd.DataFrame(columns=order_cols)
    execs_df = pd.DataFrame(execution_ledger) if execution_ledger else pd.DataFrame(columns=exec_cols)
    trades_df = pd.DataFrame(closed_trades) if closed_trades else pd.DataFrame()
    nav_df = pd.DataFrame(daily_nav_history)

    stat_fees = total_brokerage + total_stt + total_stamp_duty + total_exchange_txn + total_sebi + total_gst + total_dp_charges
    metrics = calculate_financial_metrics(
        float(config.initial_capital), nav_df, trades_df, closed_trades, stat_fees, total_slippage, skipped_orders_count
    )
    return {
        "metrics": metrics,
        "trades": trades_df,
        "orders": orders_df,
        "executions": execs_df,
        "nav": nav_df,
        "decision_df": pd.DataFrame(decision_rows),
        "candidate_df": pd.DataFrame(candidate_rows),
        "open_positions_end": open_positions,
    }


def _verify_parity(gt_tuple: Tuple[Any, ...], shadow: Dict[str, Any], tol: float = 1e-9) -> Dict[str, Any]:
    gt_m, gt_tr, gt_ord, gt_ex, gt_nav = gt_tuple
    reasons: List[str] = []

    if len(gt_ord) != len(shadow["orders"]):
        reasons.append(f"orders_len {len(gt_ord)} != {len(shadow['orders'])}")
    elif not gt_ord.empty:
        for col in ("date", "symbol", "action", "shares", "status", "reason"):
            if not (gt_ord[col].astype(str).values == shadow["orders"][col].astype(str).values).all():
                reasons.append(f"orders mismatch on {col}")
                break

    if len(gt_ex) != len(shadow["executions"]):
        reasons.append(f"exec_len {len(gt_ex)} != {len(shadow['executions'])}")
    elif not gt_ex.empty:
        for col in ("date", "symbol", "action", "shares"):
            if not (gt_ex[col].astype(str).values == shadow["executions"][col].astype(str).values).all():
                reasons.append(f"exec mismatch on {col}")
                break
        for col in ("raw_price", "fill_price", "gross_val", "net_cash", "fees", "slippage"):
            diff = float(np.max(np.abs(gt_ex[col].to_numpy(float) - shadow["executions"][col].to_numpy(float))))
            if diff > tol:
                reasons.append(f"exec numeric diff {col}={diff}")

    if len(gt_tr) != len(shadow["trades"]):
        reasons.append(f"trades_len {len(gt_tr)} != {len(shadow['trades'])}")
    elif not gt_tr.empty:
        for col in ("symbol", "entry_date", "exit_date", "shares", "exit_reason"):
            if not (gt_tr[col].astype(str).values == shadow["trades"][col].astype(str).values).all():
                reasons.append(f"trades mismatch on {col}")
                break
        diff_pnl = float(np.max(np.abs(gt_tr["net_pnl"].to_numpy(float) - shadow["trades"]["net_pnl"].to_numpy(float))))
        if diff_pnl > tol:
            reasons.append(f"trades net_pnl diff={diff_pnl}")

    nav_diff = float(np.max(np.abs(gt_nav["nav"].to_numpy(float) - shadow["nav"]["nav"].to_numpy(float)))) if not gt_nav.empty else 0.0
    if nav_diff > tol:
        reasons.append(f"nav diff={nav_diff}")

    return {
        "passed": len(reasons) == 0,
        "reasons": reasons,
        "gt_orders_n": int(len(gt_ord)),
        "sh_orders_n": int(len(shadow["orders"])),
        "gt_execs_n": int(len(gt_ex)),
        "sh_execs_n": int(len(shadow["executions"])),
        "gt_trades_n": int(len(gt_tr)),
        "sh_trades_n": int(len(shadow["trades"])),
        "gt_ending_nav": float(gt_m["ending_nav"]),
        "sh_ending_nav": float(shadow["metrics"]["ending_nav"]),
        "max_nav_abs_diff": nav_diff,
    }


def run_parity_checked_replay(
    universe_raw: Dict[str, pd.DataFrame],
    benchmark: pd.Series,
    config: BacktestConfig,
    eval_start_date: str,
    eval_end_date: str,
    universe_ind: Optional[Dict[str, pd.DataFrame]] = None,
    track_symbols: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """Run untouched BacktestEngine and parity-checked telemetry replay, asserting 1e-9 parity."""
    gt_strat = TrendMomentumPITStrategy(config=config, benchmark=benchmark, use_regime=True)
    gt_res = BacktestEngine(config=config, strategy=gt_strat).run(
        universe=universe_raw, eval_start_date=eval_start_date, eval_end_date=eval_end_date, save_results=False
    )
    ind = universe_ind if universe_ind is not None else build_champion_universe_indicators(universe_raw, benchmark, config)
    sh_strat = TrendMomentumPITStrategy(config=config, benchmark=benchmark, use_regime=True)
    shadow = _shadow_replay_with_telemetry(
        universe_ind=ind,
        strategy=sh_strat,
        config=config,
        eval_start_date=eval_start_date,
        eval_end_date=eval_end_date,
        track_symbols=track_symbols,
    )
    parity = _verify_parity(gt_res, shadow)
    shadow["parity"] = parity
    shadow["gt_metrics"] = gt_res[0]
    shadow["gt_trades"] = gt_res[1]
    shadow["gt_orders"] = gt_res[2]
    shadow["gt_executions"] = gt_res[3]
    shadow["gt_nav"] = gt_res[4]
    return shadow


def _position_peak_mult(
    sym: str,
    entry_date: pd.Timestamp,
    exit_date: Optional[pd.Timestamp],
    entry_fill: float,
    universe_raw: Dict[str, pd.DataFrame],
) -> float:
    df = universe_raw.get(sym)
    if df is None or df.empty or entry_fill <= 0:
        return np.nan
    sub = df[df["date"] >= entry_date]
    if exit_date is not None:
        sub = sub[sub["date"] <= exit_date]
    if sub.empty:
        return np.nan
    # entry_fill from BacktestEngine trades / open_positions is already adjusted onto the
    # exit (or end) date's share basis; sub["close"] / ref_factor brings all adjusted closes
    # onto that exact same share basis regardless of splits/bonuses before, during, or after hold.
    ref_row = sub.iloc[-1]
    ref_factor = adjustment_factor(ref_row)
    adj_c = sub["close"].to_numpy(float)
    eff_c = adj_c / ref_factor
    return float(np.nanmax(eff_c) / entry_fill)


def attribute_episodes_to_replay(
    gt_episodes: pd.DataFrame,
    cand_df: pd.DataFrame,
    dec_df: pd.DataFrame,
    trades_df: pd.DataFrame,
    exec_df: pd.DataFrame,
    open_positions_end: Dict[str, Any],
    universe_raw: Dict[str, pd.DataFrame],
    date_to_sess: Dict[pd.Timestamp, int],
    pre_base_grace_sessions: int = 21,
) -> pd.DataFrame:
    """Assign each ground-truth episode a deterministic funnel trace & mutually exclusive primary bucket."""
    if gt_episodes.empty:
        return pd.DataFrame()

    dec_map = dec_df.copy()
    dec_map["decision_date"] = pd.to_datetime(dec_map["decision_date"])
    if "sess_idx" not in dec_map.columns:
        dec_map["sess_idx"] = dec_map["decision_date"].map(date_to_sess)
    sched_dec = dec_map[dec_map["is_catchup"] == False].sort_values("decision_date")

    cand = cand_df.copy()
    cand["decision_date"] = pd.to_datetime(cand["decision_date"])
    if "exec_date" in cand.columns:
        cand["exec_date"] = pd.to_datetime(cand["exec_date"])
    cand["sess_idx"] = cand["decision_date"].map(date_to_sess)

    # Index trades and open positions by symbol
    tr_by_sym: Dict[str, List[Dict[str, Any]]] = {}
    if not trades_df.empty:
        t2 = trades_df.copy()
        t2["entry_dt"] = pd.to_datetime(t2["entry_date"])
        t2["exit_dt"] = pd.to_datetime(t2["exit_date"])
        for r in t2.to_dict("records"):
            tr_by_sym.setdefault(str(r["symbol"]), []).append(r)

    eval_min_sess = int(min(date_to_sess.values())) if date_to_sess else 0
    rows: List[Dict[str, Any]] = []
    for ep in gt_episodes.itertuples(index=False):
        sym = str(ep.symbol)
        b_sess = int(ep.base_sess)
        t_sess = int(ep.first_target_sess) if pd.notna(ep.first_target_sess) else None
        b_dt = pd.Timestamp(ep.base_date)
        t_dt = pd.Timestamp(ep.first_target_date) if hasattr(ep, "first_target_date") and pd.notna(ep.first_target_date) else pd.NaT
        h_dt = pd.Timestamp(ep.horizon_end_date) if hasattr(ep, "horizon_end_date") and pd.notna(ep.horizon_end_date) else pd.NaT

        win_lo = max(eval_min_sess, b_sess - pre_base_grace_sessions)
        win_hi = t_sess if t_sess is not None else int(ep.horizon_end_sess)

        # Scheduled decision dates inside [win_lo, win_hi)
        s_in = sched_dec[(sched_dec["sess_idx"] >= win_lo) & (sched_dec["sess_idx"] < win_hi)]
        has_sched = not s_in.empty
        has_bull_sched = bool((~s_in["is_bear"]).any()) if has_sched else False

        c_sym = cand[cand["symbol"] == sym].copy()
        c_win = c_sym[(c_sym["sess_idx"] >= win_lo) & (c_sym["sess_idx"] < win_hi)].sort_values("sess_idx") if not c_sym.empty else pd.DataFrame()

        # Check all closed/open positions covering or overlapping [win_lo_dt, t_dt)
        matched_pos: List[Dict[str, Any]] = []
        win_lo_dt = b_dt - pd.Timedelta(days=int(pre_base_grace_sessions * 1.6) + 3)
        for tr in tr_by_sym.get(sym, []):
            en_dt = pd.Timestamp(tr["entry_dt"])
            ex_dt = pd.Timestamp(tr["exit_dt"])
            en_s = date_to_sess.get(en_dt)
            ex_s = date_to_sess.get(ex_dt)
            pre_target_ok = (en_s < win_hi) if en_s is not None else (pd.notna(t_dt) and en_dt <= t_dt)
            overlap_ok = (ex_s >= win_lo) if ex_s is not None else (ex_dt >= win_lo_dt)
            if pre_target_ok and overlap_ok:
                matched_pos.append({
                    "entry_date": en_dt,
                    "exit_date": ex_dt,
                    "entry_fill_price": float(tr["entry_fill_price"]),
                    "exit_fill_price": float(tr["exit_fill_price"]),
                    "net_pnl": float(tr["net_pnl"]),
                    "exit_reason": str(tr["exit_reason"]),
                    "is_open_end": False,
                    "ret_pct": (float(tr["exit_fill_price"]) / float(tr["entry_fill_price"]) - 1.0) * 100.0 if float(tr["entry_fill_price"]) > 0 else np.nan,
                    "peak_mult": _position_peak_mult(sym, en_dt, ex_dt, float(tr["entry_fill_price"]), universe_raw),
                })
        if sym in open_positions_end:
            op = open_positions_end[sym]
            en_dt = pd.Timestamp(op["entry_date"])
            en_s = date_to_sess.get(en_dt)
            pre_target_ok = (en_s < win_hi) if en_s is not None else (pd.notna(t_dt) and en_dt <= t_dt)
            if pre_target_ok:
                df_s = universe_raw.get(sym)
                last_px = nominal_price(df_s.iloc[-1]) if (df_s is not None and not df_s.empty) else float(op["entry_fill_price"])
                matched_pos.append({
                    "entry_date": en_dt,
                    "exit_date": pd.NaT,
                    "entry_fill_price": float(op["entry_fill_price"]),
                    "exit_fill_price": last_px,
                    "net_pnl": (last_px - float(op["entry_fill_price"])) * int(op["shares"]),
                    "exit_reason": "OPEN_AT_END",
                    "is_open_end": True,
                    "ret_pct": (last_px / float(op["entry_fill_price"]) - 1.0) * 100.0 if float(op["entry_fill_price"]) > 0 else np.nan,
                    "peak_mult": _position_peak_mult(sym, en_dt, None, float(op["entry_fill_price"]), universe_raw),
                })

        participated = len(matched_pos) > 0
        already_held_at_base = any(p["entry_date"] < (b_dt - pd.Timedelta(days=1)) for p in matched_pos)

        best_ret_pct = max((p["ret_pct"] for p in matched_pos if pd.notna(p["ret_pct"])), default=np.nan)
        best_peak_mult = max((p["peak_mult"] for p in matched_pos if pd.notna(p["peak_mult"])), default=np.nan)
        total_ep_net_pnl = sum(p["net_pnl"] for p in matched_pos) if participated else 0.0

        c_new_elig = c_win[c_win["new_elig"] == True] if not c_win.empty else pd.DataFrame()
        ever_new_elig = not c_new_elig.empty
        ever_top15_overall = bool((c_new_elig["tm_rank_overall"] <= 15).any()) if ever_new_elig else False
        ever_top15_new = bool((c_new_elig["tm_rank_new"] <= 15).any()) if ever_new_elig else False
        best_rank_overall = float(c_new_elig["tm_rank_overall"].min()) if ever_new_elig else np.nan
        best_rank_new = float(c_new_elig["tm_rank_new"].min()) if ever_new_elig else np.nan

        statuses = set(c_win["replay_status"].astype(str)) if not c_win.empty else set()
        if participated:
            hit_2x_pos = (pd.notna(best_ret_pct) and best_ret_pct >= 100.0) or (pd.notna(best_peak_mult) and best_peak_mult >= 2.0)
            if hit_2x_pos:
                primary = "P1_CAPTURED_2X_PLUS"
            elif pd.notna(best_ret_pct) and best_ret_pct > 0.0:
                primary = "P2_EXITED_EARLY_PROFITABLE"
            else:
                primary = "P3_STOPPED_OUT_LOSS_OR_FLAT"
        else:
            # Exact highest-stage-reached classification (Group B)
            if "SKIPPED_GAP_LIMIT_EXCEEDED" in statuses or "SKIPPED_UPPER_CIRCUIT" in statuses:
                primary = "B1_EXEC_GAP_OR_CIRCUIT_SKIP"
            elif "SKIPPED_UNAFFORDABLE_PRICE" in statuses:
                primary = "B2_EXEC_UNAFFORDABLE_PRICE"
            elif "BLOCKED_SLOTS_FULL" in statuses:
                primary = "B3_PORTFOLIO_SLOTS_FULL"
            elif "BLOCKED_CASH_EXHAUSTED" in statuses or "SKIPPED_SUBMIN_OR_CASH" in statuses:
                primary = "B4_CASH_EXHAUSTED_OR_SUBMIN"
            elif ever_new_elig:
                primary = "B5_RANKED_OUTSIDE_TOP15"
            elif not has_sched:
                primary = "B9_CADENCE_NO_SCHEDULED_DATE"
            elif not has_bull_sched:
                primary = "B8_REGIME_BEAR_BLOCKED"
            else:
                c_bull = c_win[c_win["is_bear"] == False] if not c_win.empty else pd.DataFrame()
                liq_pass_bull = c_bull[c_bull["fail_liq_sub"].astype(str) == ""] if not c_bull.empty else pd.DataFrame()
                if not liq_pass_bull.empty:
                    primary = "B6_TECHNICAL_FILTER_FAIL"
                else:
                    primary = "B7_UNIVERSE_LIQ_PRICE_HIST_FAIL"

        # First & best pre-target eligible inspection metadata
        first_elig_row = c_new_elig.iloc[0] if ever_new_elig else None
        c_bull_all = c_win[c_win["is_bear"] == False] if not c_win.empty else pd.DataFrame()
        tech_fail_detail = ""
        liq_fail_detail = ""
        if not c_bull_all.empty and not ever_new_elig:
            tfs = [x for x in c_bull_all["fail_tech_sub"].astype(str) if x]
            lfs = [x for x in c_bull_all["fail_liq_sub"].astype(str) if x]
            tech_fail_detail = tfs[0] if tfs else ""
            liq_fail_detail = lfs[0] if lfs else ""

        rows.append({
            "episode_id": str(ep.episode_id),
            "symbol": sym,
            "base_sess": b_sess,
            "base_date": b_dt,
            "first_target_sess": t_sess if t_sess is not None else np.nan,
            "first_target_date": t_dt,
            "horizon_end_sess": int(ep.horizon_end_sess),
            "horizon_end_date": h_dt,
            "base_entry_fill": float(ep.base_entry_fill),
            "ep_max_mult_raw": float(ep.ep_max_mult_raw) if pd.notna(ep.ep_max_mult_raw) else np.nan,
            "has_sched_pre_target": has_sched,
            "has_bull_sched_pre_target": has_bull_sched,
            "ever_new_elig_pre_target": ever_new_elig,
            "ever_top15_overall": ever_top15_overall,
            "ever_top15_new": ever_top15_new,
            "participated_pre_target": participated,
            "already_held_at_base": already_held_at_base,
            "primary_bucket": primary,
            "best_rank_overall": best_rank_overall,
            "best_rank_new": best_rank_new,
            "first_elig_date": first_elig_row["decision_date"] if first_elig_row is not None else pd.NaT,
            "first_elig_delay_sess": (int(first_elig_row["sess_idx"]) - b_sess) if (first_elig_row is not None and pd.notna(first_elig_row["sess_idx"])) else np.nan,
            "first_elig_ext_ema100_pct": float(first_elig_row["ext_ema100_pct"]) if first_elig_row is not None else np.nan,
            "first_elig_ext_from_base_pct": ((float(first_elig_row["nominal_close"]) / float(ep.base_entry_fill) - 1.0) * 100.0) if (first_elig_row is not None and float(ep.base_entry_fill) > 0) else np.nan,
            "replay_entry_date": matched_pos[0]["entry_date"] if matched_pos else pd.NaT,
            "replay_exit_date": matched_pos[0]["exit_date"] if matched_pos else pd.NaT,
            "replay_exit_reason": matched_pos[0]["exit_reason"] if matched_pos else "",
            "replay_best_ret_pct": best_ret_pct,
            "replay_best_peak_mult": best_peak_mult,
            "replay_total_net_pnl": total_ep_net_pnl,
            "tech_fail_detail": tech_fail_detail,
            "liq_fail_detail": liq_fail_detail,
            "all_replay_statuses": "|".join(sorted(statuses)),
        })

    return pd.DataFrame(rows)


def evaluate_ranking_diagnostics(
    cand_df: pd.DataFrame,
    out_win: pd.DataFrame,
    rs_feat: pd.DataFrame,
    gt_episodes: pd.DataFrame,
    budget_k: int = 15,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Compare R0_CHAMPION_MOM_6M against R1_UNNORM_BLENDED, R2_STATIC_RS252, and R3_LOW_VOL
    on the EXACT same champion Bull new-entry candidate pool + rank-decile monotonicity.
    """
    sched_cand = cand_df[(cand_df["is_catchup"] == False) & (cand_df["new_elig"] == True)].copy()
    sched_cand["date"] = pd.to_datetime(sched_cand["decision_date"])
    sched_cand = sched_cand.drop_duplicates(["symbol", "date"])

    rs_lk = rs_feat[["symbol", "date", "rs_pct_252", "ret_252", "vol_63"]].drop_duplicates(["symbol", "date"])
    rs_lk["date"] = pd.to_datetime(rs_lk["date"])
    pool = sched_cand.merge(rs_lk, on=["symbol", "date"], how="left")
    pool["unnorm_blended"] = 0.5 * pool["raw_mom_6m"] + 0.5 * pool["mom_12m"].fillna(pool["raw_mom_6m"])
    pool["neg_vol_6m"] = -pool["vol_6m"]
    pool["mom_score"] = pool["mom_6m"]

    o_cols = [
        c for c in out_win.columns
        if c in {"symbol", "date", "sess_idx", "exec_ok", "entry_date", "entry_fill"}
        or c.startswith(("ret_mature_", "ret_write_off_", "ret_last_close_", "touch_2x_", "first_t5_2x_", "first_raw_2x_", "mae_60d"))
    ]
    o_lk = out_win[o_cols].drop_duplicates(["symbol", "date"]).copy()
    o_lk["date"] = pd.to_datetime(o_lk["date"])

    selectors = [
        ("R0_CHAMPION_MOM_6M", pool[pool["mom_score"].notna()].copy(), "mom_score", ["adt50m", "symbol"]),
        ("R1_UNNORM_BLENDED_6M_12M", pool[pool["unnorm_blended"].notna()].copy(), "unnorm_blended", ["adt50m", "symbol"]),
        ("R2_STATIC_RS252_PCT", pool[pool["rs_pct_252"].notna()].copy(), "rs_pct_252", ["adt50m", "symbol"]),
        ("R3_LOW_VOL_6M_ONLY", pool[pool["neg_vol_6m"].notna()].copy(), "neg_vol_6m", ["adt50m", "symbol"]),
    ]
    eq_sum, picks = evaluate_weekly_capped_suite_v2(
        selectors,
        outcomes_df=o_lk,
        common_required_selectors=[s[0] for s in selectors],
        tier_label="10Cr_TM_ELIG",
        budget_k=budget_k,
        min_common_picks=3,
        all_sample_label="ALL_SCHED_BULL_DATES",
        common_sample_label="COMMON_MIN3_BULL_DATES",
        eval_try_next=True,
    )

    # Pre-target actionable 528-episode capture for each selector Top-15 cohort
    picks_all = picks.copy()
    picks_all["strategy"] = picks_all["selector"]
    cap_df = evaluate_episode_capture_v2(gt_episodes, picks_all, strategy_col="strategy", horizon=252)

    # Correlation diagnostics inside pool + Decile monotonicity
    corr_rows: List[Dict[str, Any]] = []
    pool_out = pool.merge(o_lk, on=["symbol", "date"], how="inner")
    for sel_name, _, sc_col, _ in selectors:
        sub = pool_out[pool_out[sc_col].notna()].copy()
        sub["rank_pct"] = sub.groupby("date")[sc_col].rank(pct=True, ascending=True)
        # Top decile = D10 (highest score = rank_pct ~ 1.0), D1 = lowest
        sub["decile"] = np.ceil(sub["rank_pct"] * 10.0).clip(1, 10).astype(int)

        corr_vol = float(sub[sc_col].corr(sub["vol_6m"], method="spearman")) if sub["vol_6m"].notna().any() else np.nan
        corr_r6 = float(sub[sc_col].corr(sub["raw_mom_6m"], method="spearman")) if sub["raw_mom_6m"].notna().any() else np.nan
        corr_ext = float(sub[sc_col].corr(sub["ext_ema100_pct"], method="spearman")) if sub["ext_ema100_pct"].notna().any() else np.nan

        cap_row = cap_df[cap_df["arm"] == sel_name]
        cap_eps = int(cap_row["pre_target_captured_episodes"].iloc[0]) if not cap_row.empty else 0
        cap_iss = int(cap_row["pre_target_captured_issuers"].iloc[0]) if not cap_row.empty else 0

        com_r = eq_sum[(eq_sum["selector"] == sel_name) & (eq_sum["sample"] == "COMMON_MIN3_BULL_DATES")]
        d10 = sub[sub["decile"] == 10]
        d1 = sub[sub["decile"] == 1]

        rec: Dict[str, Any] = {
            "selector": sel_name,
            "sample": "COMMON_MIN3_BULL_DATES",
            "dates": int(com_r["dates"].iloc[0]) if not com_r.empty else 0,
            "intended_picks_n": int(com_r["intended_picks_n"].iloc[0]) if not com_r.empty else 0,
            "filled_picks_n": int(com_r["filled_picks_n"].iloc[0]) if not com_r.empty else 0,
            "mean_wo_20d_pct": float(com_r["mean_wo_20d_pct"].iloc[0]) if not com_r.empty else np.nan,
            "mean_wo_60d_pct": float(com_r["mean_wo_60d_pct"].iloc[0]) if not com_r.empty else np.nan,
            "mean_wo_126d_pct": float(com_r["mean_wo_126d_pct"].iloc[0]) if not com_r.empty else np.nan,
            "mean_wo_252d_pct": float(com_r["mean_wo_252d_pct"].iloc[0]) if not com_r.empty else np.nan,
            "touch_2x_252d_pct": float(com_r["touch_2x_252d_pct"].iloc[0]) if not com_r.empty else np.nan,
            "top15_pre_target_2x_episodes": cap_eps,
            "top15_pre_target_2x_recall_pct": round(100.0 * cap_eps / max(1, gt_episodes["episode_id"].nunique()), 2),
            "top15_pre_target_2x_issuers": cap_iss,
            "spearman_score_vs_vol6m": round(corr_vol, 3),
            "spearman_score_vs_raw_mom6m": round(corr_r6, 3),
            "spearman_score_vs_ext_ema100": round(corr_ext, 3),
            "d10_mean_wo_252d_pct": round(float(d10["ret_write_off_252d"].dropna().mean() * 100.0), 2) if d10["ret_write_off_252d"].notna().any() else np.nan,
            "d1_mean_wo_252d_pct": round(float(d1["ret_write_off_252d"].dropna().mean() * 100.0), 2) if d1["ret_write_off_252d"].notna().any() else np.nan,
            "d10_vs_d1_252d_pp": round(float((d10["ret_write_off_252d"].dropna().mean() - d1["ret_write_off_252d"].dropna().mean()) * 100.0), 2)
            if (d10["ret_write_off_252d"].notna().any() and d1["ret_write_off_252d"].notna().any()) else np.nan,
            "d10_touch_2x_252d_pct": round(float(d10["touch_2x_252d"].dropna().mean() * 100.0), 2) if d10["touch_2x_252d"].notna().any() else np.nan,
            "d1_touch_2x_252d_pct": round(float(d1["touch_2x_252d"].dropna().mean() * 100.0), 2) if d1["touch_2x_252d"].notna().any() else np.nan,
        }
        corr_rows.append(rec)

    # Full decile table across all 4 scores
    dec_rows: List[Dict[str, Any]] = []
    for sel_name, _, sc_col, _ in selectors:
        sub = pool_out[pool_out[sc_col].notna()].copy()
        sub["rank_pct"] = sub.groupby("date")[sc_col].rank(pct=True, ascending=True)
        sub["decile"] = np.ceil(sub["rank_pct"] * 10.0).clip(1, 10).astype(int)
        for d_val, g in sub.groupby("decile", sort=True):
            dec_rows.append({
                "selector": sel_name,
                "decile_1_low_10_high": int(d_val),
                "n_obs": int(len(g)),
                "mean_vol6m_pct": round(float(g["vol_6m"].dropna().mean() * 100.0), 2) if g["vol_6m"].notna().any() else np.nan,
                "mean_wo_60d_pct": round(float(g["ret_write_off_60d"].dropna().mean() * 100.0), 2) if g["ret_write_off_60d"].notna().any() else np.nan,
                "mean_wo_252d_pct": round(float(g["ret_write_off_252d"].dropna().mean() * 100.0), 2) if g["ret_write_off_252d"].notna().any() else np.nan,
                "touch_2x_252d_pct": round(float(g["touch_2x_252d"].dropna().mean() * 100.0), 2) if g["touch_2x_252d"].notna().any() else np.nan,
            })

    return pd.DataFrame(corr_rows), pd.DataFrame(dec_rows)


def build_funnel_and_blocker_tables(
    ep_attr: pd.DataFrame,
    replay_label: str,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Build monotonic opportunity capture funnel & mutually exclusive 100%-conserving blocker breakdown."""
    tot = max(1, len(ep_attr))
    iss_tot = max(1, int(ep_attr["symbol"].nunique())) if not ep_attr.empty else 1

    f0 = ep_attr
    f1 = ep_attr[ep_attr["has_sched_pre_target"] == True]
    f2 = f1[f1["has_bull_sched_pre_target"] == True]
    f3a = f2[f2["ever_new_elig_pre_target"] == True]
    f3b = ep_attr[(ep_attr["ever_new_elig_pre_target"] == True) | (ep_attr["already_held_at_base"] == True)]
    f4_top15_new = ep_attr[ep_attr["ever_top15_new"] == True]
    f5_top15_all = ep_attr[(ep_attr["ever_top15_overall"] == True) | (ep_attr["already_held_at_base"] == True)]
    f6_part = ep_attr[ep_attr["participated_pre_target"] == True]
    f7_2x = ep_attr[ep_attr["primary_bucket"] == "P1_CAPTURED_2X_PLUS"]
    f7_pos = ep_attr[ep_attr["primary_bucket"].isin(["P1_CAPTURED_2X_PLUS", "P2_EXITED_EARLY_PROFITABLE"])]

    stages = [
        ("F0_GT_EPISODES_10CR_252D_2X", f0),
        ("F1_HAS_SCHED_DECISION_PRE_TARGET", f1),
        ("F2_HAS_BULL_DECISION_PRE_TARGET", f2),
        ("F3A_CHAMPION_NEW_ELIG_PRE_TARGET", f3a),
        ("F3B_NEW_ELIG_OR_ALREADY_HELD", f3b),
        ("F4_TOP15_NEW_ONLY_CANDIDATE", f4_top15_new),
        ("F5_TOP15_OVERALL_OR_HELD", f5_top15_all),
        ("F6_ENTERED_OR_HELD_IN_REPLAY", f6_part),
        ("F7A_PROFITABLE_PARTICIPATION", f7_pos),
        ("F7B_ACHIEVED_2X_IN_POSITION", f7_2x),
    ]
    funnel_rows: List[Dict[str, Any]] = []
    for st_name, sub in stages:
        funnel_rows.append({
            "replay": replay_label,
            "stage": st_name,
            "episodes": int(len(sub)),
            "episode_pct_of_gt": round(100.0 * len(sub) / tot, 2),
            "unique_issuers": int(sub["symbol"].nunique()) if not sub.empty else 0,
            "issuer_pct_of_gt": round(100.0 * (sub["symbol"].nunique() if not sub.empty else 0) / iss_tot, 2),
        })

    # Mutually exclusive primary breakdown summing strictly to len(ep_attr)
    vc = ep_attr["primary_bucket"].value_counts()
    blocker_rows: List[Dict[str, Any]] = []
    for bkt in PRIMARY_BUCKET_ORDER:
        sub = ep_attr[ep_attr["primary_bucket"] == bkt]
        cnt = int(vc.get(bkt, 0))
        blocker_rows.append({
            "replay": replay_label,
            "primary_bucket": bkt,
            "group": "PARTICIPATED" if bkt.startswith("P") else "MISSED_PRE_TARGET",
            "episodes": cnt,
            "pct_of_gt": round(100.0 * cnt / tot, 2),
            "unique_issuers": int(sub["symbol"].nunique()) if not sub.empty else 0,
            "med_ep_max_mult": round(float(sub["ep_max_mult_raw"].median()), 2) if (not sub.empty and sub["ep_max_mult_raw"].notna().any()) else np.nan,
            "med_best_rank_overall": round(float(sub["best_rank_overall"].median()), 1) if (not sub.empty and sub["best_rank_overall"].notna().any()) else np.nan,
            "med_first_elig_delay_sess": round(float(sub["first_elig_delay_sess"].median()), 1) if (not sub.empty and sub["first_elig_delay_sess"].notna().any()) else np.nan,
            "med_ext_from_base_pct": round(float(sub["first_elig_ext_from_base_pct"].median()), 2) if (not sub.empty and sub["first_elig_ext_from_base_pct"].notna().any()) else np.nan,
            "total_replay_net_pnl": round(float(sub["replay_total_net_pnl"].sum()), 2) if not sub.empty else 0.0,
        })
    return pd.DataFrame(funnel_rows), pd.DataFrame(blocker_rows)


def analyze_exits_and_reentry(
    trades_df: pd.DataFrame,
    cand_df: pd.DataFrame,
    gt_episodes: pd.DataFrame,
    universe_raw: Dict[str, pd.DataFrame],
    date_to_sess: Dict[pd.Timestamp, int],
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Evaluate post-exit paths & re-entry friction for every closed replay trade."""
    if trades_df.empty:
        return pd.DataFrame(), pd.DataFrame()

    gt_syms = set(gt_episodes["symbol"].astype(str).unique()) if not gt_episodes.empty else set()
    t_sorted = trades_df.copy()
    t_sorted["entry_dt"] = pd.to_datetime(t_sorted["entry_date"])
    t_sorted["exit_dt"] = pd.to_datetime(t_sorted["exit_date"])
    t_sorted = t_sorted.sort_values(["symbol", "entry_dt"]).reset_index(drop=True)

    # Index future trade re-entry per symbol
    reentry_map: Dict[int, Optional[pd.Timestamp]] = {}
    for sym, grp in t_sorted.groupby("symbol", sort=False):
        idxs = grp.index.tolist()
        for pos_i, row_i in enumerate(idxs):
            reentry_map[row_i] = pd.Timestamp(t_sorted.loc[idxs[pos_i + 1], "entry_dt"]) if pos_i + 1 < len(idxs) else None

    cand = cand_df.copy()
    if not cand.empty:
        cand["decision_date"] = pd.to_datetime(cand["decision_date"])

    per_trade_rows: List[Dict[str, Any]] = []
    for row_i, tr in t_sorted.iterrows():
        sym = str(tr["symbol"])
        en_dt, ex_dt = pd.Timestamp(tr["entry_dt"]), pd.Timestamp(tr["exit_dt"])
        ret_trade_pct = (float(tr["exit_fill_price"]) / float(tr["entry_fill_price"]) - 1.0) * 100.0 if float(tr["entry_fill_price"]) > 0 else np.nan
        df_s = universe_raw.get(sym)
        r60 = r126 = r252 = post_max_mult = post_min_ret_126 = np.nan
        if df_s is not None and not df_s.empty:
            ex_mask = df_s["date"] >= ex_dt
            after = df_s.loc[ex_mask].reset_index(drop=True)
            if len(after) > 1:
                raw_exit = float(tr["exit_fill_price"]) if float(tr["exit_fill_price"]) > 0 else float(after.loc[0, "close"])
                f0 = adjustment_factor(after.iloc[0])
                base_px_adj = raw_exit * f0
                eff_c = after["close"].to_numpy(float)
                if base_px_adj > 0:
                    if len(eff_c) > 60:
                        r60 = (eff_c[60] / base_px_adj - 1.0) * 100.0
                    if len(eff_c) > 126:
                        r126 = (eff_c[126] / base_px_adj - 1.0) * 100.0
                    if len(eff_c) > 252:
                        r252 = (eff_c[252] / base_px_adj - 1.0) * 100.0
                    sub_252 = eff_c[1:min(len(eff_c), 253)]
                    if len(sub_252):
                        post_max_mult = float(np.nanmax(sub_252) / base_px_adj)
                    sub_126 = eff_c[1:min(len(eff_c), 127)]
                    if len(sub_126):
                        post_min_ret_126 = float((np.nanmin(sub_126) / base_px_adj - 1.0) * 100.0)

        re_dt = reentry_map.get(row_i)
        days_re = int((re_dt - ex_dt).days) if re_dt is not None else np.nan
        reentered_1y = bool(re_dt is not None and (re_dt - ex_dt).days <= 370)
        ex_r = str(tr["exit_reason"])
        was_premature_winner = bool(pd.notna(post_max_mult) and post_max_mult >= 1.50 and ex_r.startswith("STRUCTURAL_EMA100"))
        was_avoided_drop = bool(pd.notna(r126) and r126 < 0.0 and ex_r.startswith("STRUCTURAL_EMA100"))

        per_trade_rows.append({
            "symbol": sym,
            "is_gt_2x_issuer": sym in gt_syms,
            "entry_date": en_dt,
            "exit_date": ex_dt,
            "hold_days": int(tr["hold_days"]),
            "exit_reason": ex_r,
            "net_pnl": float(tr["net_pnl"]),
            "trade_ret_pct": round(ret_trade_pct, 2) if pd.notna(ret_trade_pct) else np.nan,
            "post_exit_60d_pct": round(r60, 2) if pd.notna(r60) else np.nan,
            "post_exit_126d_pct": round(r126, 2) if pd.notna(r126) else np.nan,
            "post_exit_252d_pct": round(r252, 2) if pd.notna(r252) else np.nan,
            "post_exit_252d_max_mult": round(post_max_mult, 3) if pd.notna(post_max_mult) else np.nan,
            "post_exit_126d_min_ret_pct": round(post_min_ret_126, 2) if pd.notna(post_min_ret_126) else np.nan,
            "reentered_within_1y": reentered_1y,
            "days_to_reentry": days_re,
            "premature_exit_1_5x_rebound": was_premature_winner,
            "avoided_126d_loss": was_avoided_drop,
        })

    pt_df = pd.DataFrame(per_trade_rows)
    sum_rows: List[Dict[str, Any]] = []
    for grp_lbl, g in [
        ("ALL_CLOSED_TRADES", pt_df),
        ("GT_2X_ISSUER_TRADES", pt_df[pt_df["is_gt_2x_issuer"] == True]),
        ("GT_2X_EXITED_LT_100PCT", pt_df[(pt_df["is_gt_2x_issuer"] == True) & (pt_df["trade_ret_pct"] < 100.0)]),
        ("NON_2X_ISSUER_TRADES", pt_df[pt_df["is_gt_2x_issuer"] == False]),
    ]:
        if g.empty:
            continue
        sum_rows.append({
            "cohort": grp_lbl,
            "trades_n": int(len(g)),
            "unique_symbols": int(g["symbol"].nunique()),
            "med_hold_days": round(float(g["hold_days"].median()), 1),
            "mean_trade_ret_pct": round(float(g["trade_ret_pct"].dropna().mean()), 2),
            "total_net_pnl": round(float(g["net_pnl"].sum()), 2),
            "med_post_exit_60d_pct": round(float(g["post_exit_60d_pct"].dropna().median()), 2) if g["post_exit_60d_pct"].notna().any() else np.nan,
            "mean_post_exit_126d_pct": round(float(g["post_exit_126d_pct"].dropna().mean()), 2) if g["post_exit_126d_pct"].notna().any() else np.nan,
            "mean_post_exit_252d_pct": round(float(g["post_exit_252d_pct"].dropna().mean()), 2) if g["post_exit_252d_pct"].notna().any() else np.nan,
            "post_exit_1_5x_rebound_n": int(g["premature_exit_1_5x_rebound"].sum()),
            "post_exit_1_5x_rebound_pct": round(100.0 * float(g["premature_exit_1_5x_rebound"].mean()), 2),
            "post_exit_2x_rebound_n": int((g["post_exit_252d_max_mult"] >= 2.0).sum()),
            "avoided_126d_neg_n": int(g["avoided_126d_loss"].sum()),
            "avoided_126d_neg_pct": round(100.0 * float(g["avoided_126d_loss"].mean()), 2),
            "reentered_1y_n": int(g["reentered_within_1y"].sum()),
            "reentered_1y_pct": round(100.0 * float(g["reentered_within_1y"].mean()), 2),
            "med_days_to_reentry": round(float(g["days_to_reentry"].dropna().median()), 1) if g["days_to_reentry"].notna().any() else np.nan,
        })
    return pd.DataFrame(sum_rows), pt_df

