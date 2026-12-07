"""
engine.py -- Universal Event-Driven BacktestEngine for NSE Equities
===================================================================
Executes any quantitative strategy implementing BaseStrategy under strict
institutional Indian equity market invariants:
- Causal next-session Open execution with slippage
- +2.0% buy limit gap price protection
- Lower-circuit exit lock deferrals and persistent position retention
- Upper-circuit entry rejection
- Discrete whole-share position sizing with cash friction buffers
- Exact statutory Indian delivery charges (STT, Stamp Duty, Exchange tiers, SEBI, GST, DP)
- Machine-precision daily balance sheet reconciliation: NAV == Cash + Market_Value
- MongoDB run archiving with mode='backtest'
"""

from __future__ import annotations
import math
import os
import json
import hashlib
from typing import Dict, List, Tuple, Any, Optional, Set
from datetime import datetime
import numpy as np
import pandas as pd

from .base_strategy import BaseStrategy
from .entry_filters import apply_entry_price_cap
from .price_basis import execution_bar, previous_close, nominal_price, adjustment_factor, apply_share_action, sale_tax_lots
from .config import BacktestConfig
from .execution import (
    calc_prev_close_buy_shares,
    is_locked_down,
    is_locked_up,
    resolve_buy_limit_fill,
    round_to_nse_tick,
)
from .fees import calc_buy_fees_exact, calc_sell_fees_exact
from .metrics import calculate_financial_metrics as compute_metrics
from .tax_india import compute_fy_tax, LTCG_MIN_HOLD_DAYS


class BacktestEngine:
    """
    Universal event-driven backtesting engine for quantitative equity research.
    """

    def __init__(self, strategy: BaseStrategy, config: BacktestConfig):
        self.strategy = strategy
        self.config = config

    def _slip(self, sym: str, bar: Any, price: float, shares: int, side: str) -> float:
        """Per-leg slippage fraction. When config.slippage_model == 'flat', uses flat config.slippage_pct directly
        (allowing exact 0/15/35 bps sensitivity tests); otherwise calls strategy hook when present."""
        if getattr(self.config, "slippage_model", "strategy") == "flat":
            return float(self.config.slippage_pct)
        fn = getattr(self.strategy, "slippage_pct_for", None)
        if fn is None:
            return float(self.config.slippage_pct)
        return float(fn(sym, bar, float(price), int(shares), side))

    @staticmethod
    def _exec_record(
        exec_id: int,
        order_id: int,
        date_str: str,
        sym: str,
        action: str,
        shares: int,
        raw_price: float,
        fill_price: float,
        gross_val: float,
        net_cash: float,
        fees_dict: Dict[str, float],
        slip_loss: float,
        fill_type: str,
    ) -> Dict[str, Any]:
        slip_bps = round(abs(fill_price / raw_price - 1.0) * 1e4, 2) if raw_price > 0 else 0.0
        return {
            "exec_id": exec_id,
            "order_id": order_id,
            "date": date_str,
            "symbol": sym,
            "action": action,
            "shares": shares,
            "raw_price": raw_price,
            "raw_fill_price": raw_price,
            "fill_price": fill_price,
            "fill_type": fill_type,
            "gross_val": gross_val,
            "net_cash": net_cash,
            "fees": fees_dict["total"],
            "fees_breakdown": fees_dict,
            "slippage": slip_loss,
            "slippage_cost": slip_loss,
            "slippage_bps": slip_bps,
        }

    def run(
        self,
        universe: Dict[str, pd.DataFrame],
        eval_start_date: str = "2019-01-01",
        eval_end_date: Optional[str] = None,
        save_results: bool = False,
        output_dir: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        for sym, df in universe.items():
            if df.attrs.get("price_basis") == "adjusted_without_raw":
                raise ValueError("PRICE_BASIS_REQUIRED: build_execution_panel.py before historical simulation")
        # 1. Precompute indicators across all universe stocks
        universe_ind: Dict[str, pd.DataFrame] = {}
        for sym, df in universe.items():
            try:
                ind_df = self.strategy.compute_indicators(df, self.config)
            except TypeError:
                ind_df = self.strategy.compute_indicators(df)
            if not ind_df.empty:
                universe_ind[sym] = ind_df

        # 2. Build common sorted timeline
        all_dates = set()
        for df in universe_ind.values():
            all_dates.update(df["date"].tolist())
        timeline = sorted(list(all_dates))

        eval_start_dt = pd.to_datetime(eval_start_date)
        # No hardcoded calendar date: default to the last session in the supplied data.
        eval_end_dt = pd.to_datetime(eval_end_date) if eval_end_date else max(timeline)
        eval_end_date = eval_end_dt.strftime("%Y-%m-%d")
        eval_timeline = [d for d in timeline if eval_start_dt <= d <= eval_end_dt]

        if not eval_timeline:
            raise ValueError(f"No trading sessions in range {eval_start_date} to {eval_end_date}")

        # 3. Build rebalance execution schedule
        exec_to_decision_map = self.strategy.get_rebalance_schedule(
            timeline, eval_start_dt, eval_end_dt, self.config
        )
        exec_dates_set = set(exec_to_decision_map.keys())

        # 4. Simulation State
        cash = float(self.config.initial_capital)
        open_positions: Dict[str, Dict[str, Any]] = {}
        closed_trades: List[Dict[str, Any]] = []
        order_ledger: List[Dict[str, Any]] = []
        execution_ledger: List[Dict[str, Any]] = []
        daily_nav_history: List[Dict[str, Any]] = []

        order_id_counter = 0
        exec_id_counter = 0

        total_brokerage = 0.0
        total_stt = 0.0
        total_stamp_duty = 0.0
        total_exchange_txn = 0.0
        total_sebi = 0.0
        total_gst = 0.0
        total_dp_charges = 0.0
        total_slippage = 0.0
        total_turnover = 0.0
        skipped_orders_count = 0

        pending_circuit_exits: Dict[str, Dict[str, Any]] = {}
        queued_structural_exits: Dict[str, str] = {}
        scheduled_catchup_sessions: set = set()

        carried_forward_stcl = 0.0
        carried_forward_ltcl = 0.0
        cf_st_list: List[Tuple[int, float]] = []
        cf_lt_list: List[Tuple[int, float]] = []
        fy_tax_ledger: List[Dict[str, Any]] = []
        fy_tax_payable_accrued = 0.0
        last_tax_processed_trade_idx = 0
        share_events = []

        for idx, current_date in enumerate(eval_timeline):
            date_str = current_date.strftime("%Y-%m-%d")
            # Soft tax settlement from available cash without forced stock sales
            if fy_tax_payable_accrued > 0 and cash > 1000.0:
                tax_payment = min(cash - 1000.0, fy_tax_payable_accrued)
                cash -= tax_payment
                fy_tax_payable_accrued -= tax_payment


            # ------------------------------------------------------------------
            # STEP 0: Never infer a trade or delisting from a missing held bar (default "strict").
            # A real suspension/merger requires an explicit event treatment before research can continue.
            # RESEARCH-ONLY bounds (config.missing_held_bar_policy): a name whose bars have ENDED may be sold at its last close
            # ("last_close", optimistic) or written off ("write_off", pessimistic). A one-day gap while later bars exist is never a sale.
            missing_policy = getattr(self.config, "missing_held_bar_policy", "strict")
            frac_policy = getattr(self.config, "fractional_entitlement_policy", "strict")
            unverified_policy = getattr(self.config, "unverified_share_action_policy", "strict")
            for sym in sorted(open_positions):
                frame = universe_ind.get(sym)
                today_rows = frame.loc[frame["date"] == current_date] if frame is not None else None
                if frame is None or today_rows.empty:
                    ended = frame is not None and not frame.empty and current_date > frame["date"].max()
                    if missing_policy == "strict" or frame is None or frame.empty:
                        raise ValueError(f"MISSING_HELD_BAR: {sym} on {date_str}; no executable liquidation inferred")
                    if not ended:
                        continue                     # suspended/gap day: hold, valued at the last known price, exits wait for a bar
                    pos = open_positions[sym]
                    last_row = frame.iloc[-1]
                    shares = pos["shares"]
                    if missing_policy == "last_close":
                        raw_exit_price = nominal_price(last_row)
                        fill_price = raw_exit_price * (1.0 - self._slip(sym, last_row, raw_exit_price, shares, "SELL_DELIST"))
                        gross_proceeds, net_proceeds_slip = shares * raw_exit_price, shares * fill_price
                        slip_loss = gross_proceeds - net_proceeds_slip
                        sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, self.config)
                    else:  # write_off
                        raw_exit_price = fill_price = 0.0
                        gross_proceeds = net_proceeds_slip = slip_loss = 0.0
                        sell_fees = {"total": 0.0, "brokerage": 0.0, "stt": 0.0, "exchange_txn": 0.0, "sebi": 0.0, "gst": 0.0, "dp_charges": 0.0}
                    cash_received = net_proceeds_slip - sell_fees["total"]
                    cash += cash_received
                    total_brokerage += sell_fees["brokerage"]; total_stt += sell_fees["stt"]
                    total_exchange_txn += sell_fees["exchange_txn"]; total_sebi += sell_fees["sebi"]
                    total_gst += sell_fees["gst"]; total_dp_charges += sell_fees["dp_charges"]
                    total_slippage += slip_loss; total_turnover += gross_proceeds
                    reason = f"RESEARCH_{missing_policy.upper()}_DATA_ENDED"
                    order_id_counter += 1
                    order_ledger.append({"order_id": order_id_counter, "date": date_str, "symbol": sym, "action": "SELL", "shares": shares,
                                         "order_type": "EXIT_AT_OPEN", "status": "FILLED", "reason": reason, "deferral_days": 0})
                    exec_id_counter += 1
                    execution_ledger.append(self._exec_record(
                        exec_id_counter, order_id_counter, date_str, sym, "SELL", shares,
                        raw_exit_price, fill_price, gross_proceeds, cash_received, sell_fees, slip_loss,
                        reason,
                    ))
                    closed_trades.append({
                        "symbol": sym, "entry_date": pos["entry_date"].strftime("%Y-%m-%d"), "entry_price": pos["entry_raw_price"],
                        "entry_fill_price": pos["entry_fill_price"], "entry_fill_type": pos.get("entry_fill_type", "FILLED_OPEN"),
                        "exit_date": date_str, "exit_price": raw_exit_price,
                        "exit_fill_price": fill_price, "shares": shares, "hold_days": (current_date - pos["entry_date"]).days,
                        "tax_lots": sale_tax_lots(pos, shares, cash_received, current_date, fill_price, sell_fees),
                        "gross_pnl": (raw_exit_price - pos["entry_raw_price"]) * shares, "net_pnl": cash_received - pos["total_entry_outlay"],
                        "total_fees": pos["buy_fees"]["total"] + sell_fees["total"], "total_slippage": pos["entry_slip_loss"] + slip_loss,
                        "exit_reason": reason, "deferral_days": 0})
                    del open_positions[sym]
                    pending_circuit_exits.pop(sym, None)
                    queued_structural_exits.pop(sym, None)
                    continue
                event = apply_share_action(open_positions[sym], today_rows.iloc[0], current_date, frac_policy, unverified_policy)
                if event is not None:
                    share_events.append(event)

            # ------------------------------------------------------------------
            # STEP 1: RETRY LOWER-CIRCUIT DEFERRED EXITS AT TODAY'S OPEN
            # ------------------------------------------------------------------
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
                if self.config.enforce_lower_circuit_deferral and is_locked_down(
                    bar["open"], bar["high"], bar["low"], bar["close"], prev_close
                ):
                    pos["deferral_days"] = pos.get("deferral_days", 0) + 1
                    order_id_counter += 1
                    order_ledger.append({
                        "order_id": order_id_counter,
                        "date": date_str,
                        "symbol": sym,
                        "action": "SELL",
                        "shares": pos["shares"],
                        "order_type": "EXIT_AT_OPEN",
                        "status": "DEFERRED_LOWER_CIRCUIT",
                        "reason": f"Circuit lock deferral: {bar['low']}",
                        "deferral_days": pos["deferral_days"],
                    })
                    pending_circuit_exits[sym]["order_id"] = order_id_counter
                    continue

                raw_exit_price = float(bar["open"])
                fill_price = raw_exit_price * (1.0 - self._slip(sym, bar, raw_exit_price, pos["shares"], "SELL"))
                shares = pos["shares"]
                gross_proceeds = shares * raw_exit_price
                net_proceeds_slip = shares * fill_price
                slip_loss = gross_proceeds - net_proceeds_slip

                sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, self.config)
                cash_received = net_proceeds_slip - sell_fees["total"]
                cash += cash_received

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
                    "order_id": order_id_counter,
                    "date": date_str,
                    "symbol": sym,
                    "action": "SELL",
                    "shares": shares,
                    "order_type": "EXIT_AT_OPEN",
                    "status": "FILLED",
                    "reason": f"{orig_exit_reason}_UNLOCKED",
                    "deferral_days": pos.get("deferral_days", 0),
                })

                exec_id_counter += 1
                execution_ledger.append(self._exec_record(
                    exec_id_counter, order_id_counter, date_str, sym, "SELL", shares,
                    raw_exit_price, fill_price, gross_proceeds, cash_received, sell_fees, slip_loss,
                    "EXIT_AT_OPEN",
                ))

                gross_pnl = (raw_exit_price - pos["entry_raw_price"]) * shares
                net_pnl = cash_received - pos["total_entry_outlay"]
                closed_trades.append({
                    "symbol": sym,
                    "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                    "entry_price": pos["entry_raw_price"],
                    "entry_fill_price": pos["entry_fill_price"],
                    "entry_fill_type": pos.get("entry_fill_type", "FILLED_OPEN"),
                    "exit_date": date_str,
                    "exit_price": raw_exit_price,
                    "exit_fill_price": fill_price,
                    "shares": shares,
                    "hold_days": (current_date - pos["entry_date"]).days,
                    "tax_lots": sale_tax_lots(pos, shares, cash_received, current_date, fill_price, sell_fees),
                    "gross_pnl": gross_pnl,
                    "net_pnl": net_pnl,
                    "total_fees": pos["buy_fees"]["total"] + sell_fees["total"],
                    "total_slippage": pos["entry_slip_loss"] + slip_loss,
                    "exit_reason": f"{orig_exit_reason}_UNLOCKED",
                    "deferral_days": pos.get("deferral_days", 0),
                })

                del open_positions[sym]
                del pending_circuit_exits[sym]

            # ------------------------------------------------------------------
            # STEP 2: EXECUTE DAILY QUEUED STRUCTURAL EXITS AT OPEN
            # ------------------------------------------------------------------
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
                    # Missing morning bar; retain exit request for next session
                    continue
                bar = execution_bar(day_rows.iloc[0])
                prev_rows = df_sym.loc[df_sym["date"] < current_date]
                prev_close = previous_close(prev_rows.iloc[-1], day_rows.iloc[0]) if not prev_rows.empty else float(bar["close"])

                exit_reason = queued_structural_exits[sym]
                if self.config.enforce_lower_circuit_deferral and is_locked_down(
                    bar["open"], bar["high"], bar["low"], bar["close"], prev_close
                ):
                    pos["deferral_days"] = 1
                    order_id_counter += 1
                    order_ledger.append({
                        "order_id": order_id_counter,
                        "date": date_str,
                        "symbol": sym,
                        "action": "SELL",
                        "shares": pos["shares"],
                        "order_type": "EXIT_AT_OPEN",
                        "status": "DEFERRED_LOWER_CIRCUIT",
                        "reason": f"Lower circuit lock: Open=Low={bar['low']}",
                        "deferral_days": 1,
                    })
                    pending_circuit_exits[sym] = {"order_id": order_id_counter, "original_reason": exit_reason}
                    processed_structural_exits.append(sym)
                    continue

                raw_exit_price = float(bar["open"])
                fill_price = raw_exit_price * (1.0 - self._slip(sym, bar, raw_exit_price, pos["shares"], "SELL"))
                shares = pos["shares"]
                gross_proceeds = shares * raw_exit_price
                net_proceeds_slip = shares * fill_price
                slip_loss = gross_proceeds - net_proceeds_slip

                sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, self.config)
                cash_received = net_proceeds_slip - sell_fees["total"]
                cash += cash_received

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
                    "order_id": order_id_counter,
                    "date": date_str,
                    "symbol": sym,
                    "action": "SELL",
                    "shares": shares,
                    "order_type": "EXIT_AT_OPEN",
                    "status": "FILLED",
                    "reason": exit_reason,
                    "deferral_days": 0,
                })

                exec_id_counter += 1
                execution_ledger.append(self._exec_record(
                    exec_id_counter, order_id_counter, date_str, sym, "SELL", shares,
                    raw_exit_price, fill_price, gross_proceeds, cash_received, sell_fees, slip_loss,
                    "EXIT_AT_OPEN",
                ))

                gross_pnl = (raw_exit_price - pos["entry_raw_price"]) * shares
                net_pnl = cash_received - pos["total_entry_outlay"]
                closed_trades.append({
                    "symbol": sym,
                    "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                    "entry_price": pos["entry_raw_price"],
                    "entry_fill_price": pos["entry_fill_price"],
                    "entry_fill_type": pos.get("entry_fill_type", "FILLED_OPEN"),
                    "exit_date": date_str,
                    "exit_price": raw_exit_price,
                    "exit_fill_price": fill_price,
                    "shares": shares,
                    "hold_days": (current_date - pos["entry_date"]).days,
                    "tax_lots": sale_tax_lots(pos, shares, cash_received, current_date, fill_price, sell_fees),
                    "gross_pnl": gross_pnl,
                    "net_pnl": net_pnl,
                    "total_fees": pos["buy_fees"]["total"] + sell_fees["total"],
                    "total_slippage": pos["entry_slip_loss"] + slip_loss,
                    "exit_reason": exit_reason,
                    "deferral_days": 0,
                })

                del open_positions[sym]
                processed_structural_exits.append(sym)

            for sym in processed_structural_exits:
                queued_structural_exits.pop(sym, None)

            # ------------------------------------------------------------------
            # STEP 3: SCHEDULED REBALANCE (IF TODAY IS AN EXECUTION DATE)
            # ------------------------------------------------------------------
            if current_date in exec_dates_set:
                is_catchup_session = current_date in scheduled_catchup_sessions
                d_dec = exec_to_decision_map[current_date]
                unfiltered_ranked = self.strategy.select_entry_candidates(universe_ind, d_dec, open_positions, self.config)
                ranked_df = apply_entry_price_cap(unfiltered_ranked, open_positions, self.config)

                # Rank Hysteresis / Hold Buffer:
                # Retain held positions as long as their rank is within hold buffer (e.g. Top 16)
                hold_buf = getattr(self.config, "rebalance_hold_rank_buffer", self.config.portfolio_size)
                allowed_hold_symbols = list(unfiltered_ranked.head(hold_buf).index)
                target_symbols_list = list(ranked_df.head(self.config.portfolio_size).index)

                # Rebalance Exits: Only evaluate rebalance drops on standard rebalances (never on 1-day catch-up sessions)
                rebal_exits = {}
                if not is_catchup_session:
                    rebal_exits = self.strategy.evaluate_rebalance_exits(
                        universe_ind, d_dec, open_positions, allowed_hold_symbols, self.config
                    )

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

                    if self.config.enforce_lower_circuit_deferral and is_locked_down(
                        bar["open"], bar["high"], bar["low"], bar["close"], prev_close
                    ):
                        pos["deferral_days"] = 1
                        order_id_counter += 1
                        order_ledger.append({
                            "order_id": order_id_counter,
                            "date": date_str,
                            "symbol": sym,
                            "action": "SELL",
                            "shares": pos["shares"],
                            "order_type": "EXIT_AT_OPEN",
                            "status": "DEFERRED_LOWER_CIRCUIT",
                            "reason": f"Circuit lock on rebalance: {bar['low']}",
                            "deferral_days": 1,
                        })
                        pending_circuit_exits[sym] = {"order_id": order_id_counter, "original_reason": exit_reason}
                        continue

                    raw_exit_price = float(bar["open"])
                    fill_price = raw_exit_price * (1.0 - self._slip(sym, bar, raw_exit_price, pos["shares"], "SELL"))
                    shares = pos["shares"]
                    gross_proceeds = shares * raw_exit_price
                    net_proceeds_slip = shares * fill_price
                    slip_loss = gross_proceeds - net_proceeds_slip

                    sell_fees = calc_sell_fees_exact(net_proceeds_slip, current_date, self.config)
                    cash_received = net_proceeds_slip - sell_fees["total"]
                    cash += cash_received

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
                        "order_id": order_id_counter,
                        "date": date_str,
                        "symbol": sym,
                        "action": "SELL",
                        "shares": shares,
                        "order_type": "EXIT_AT_OPEN",
                        "status": "FILLED",
                        "reason": exit_reason,
                        "deferral_days": 0,
                    })

                    exec_id_counter += 1
                    execution_ledger.append(self._exec_record(
                        exec_id_counter, order_id_counter, date_str, sym, "SELL", shares,
                        raw_exit_price, fill_price, gross_proceeds, cash_received, sell_fees, slip_loss,
                        "EXIT_AT_OPEN",
                    ))

                    gross_pnl = (raw_exit_price - pos["entry_raw_price"]) * shares
                    net_pnl = cash_received - pos["total_entry_outlay"]
                    closed_trades.append({
                        "symbol": sym,
                        "entry_date": pos["entry_date"].strftime("%Y-%m-%d"),
                        "entry_price": pos["entry_raw_price"],
                        "entry_fill_price": pos["entry_fill_price"],
                        "entry_fill_type": pos.get("entry_fill_type", "FILLED_OPEN"),
                        "exit_date": date_str,
                        "exit_price": raw_exit_price,
                        "exit_fill_price": fill_price,
                        "shares": shares,
                        "hold_days": (current_date - pos["entry_date"]).days,
                        "tax_lots": sale_tax_lots(pos, shares, cash_received, current_date, fill_price, sell_fees),
                        "gross_pnl": gross_pnl,
                        "net_pnl": net_pnl,
                        "total_fees": pos["buy_fees"]["total"] + sell_fees["total"],
                        "total_slippage": pos["entry_slip_loss"] + slip_loss,
                        "exit_reason": exit_reason,
                        "deferral_days": 0,
                    })

                    del open_positions[sym]

                # Rebalance Entries:
                def _decision_value_per_share(sym, p):
                    """Decision-date close on TODAY's share basis. A split/bonus effective this morning has already multiplied
                    p["shares"] (STEP 0), so the pre-action close must be divided by the same ratio or equity is overstated."""
                    frame = universe.get(sym)
                    if frame is None:
                        return p["entry_raw_price"]
                    dec_rows = frame.loc[frame["date"] == d_dec]
                    if dec_rows.empty:
                        return p["entry_raw_price"]
                    today_rows = frame.loc[frame["date"] == current_date]
                    if today_rows.empty:
                        return nominal_price(dec_rows.iloc[0])
                    return previous_close(dec_rows.iloc[0], today_rows.iloc[0])

                holdings_est_val = sum(p["shares"] * _decision_value_per_share(sym, p) for sym, p in open_positions.items())
                pretrade_equity = cash + holdings_est_val
                target_alloc_per_stock = pretrade_equity / float(self.config.portfolio_size)

                # Settle accrued tax if fresh sales generated cash
                if fy_tax_payable_accrued > 0 and cash > 1000.0:
                    tax_payment = min(cash - 1000.0, fy_tax_payable_accrued)
                    cash -= tax_payment
                    fy_tax_payable_accrued -= tax_payment

                approach = getattr(self.config, "execution_approach", "APPROACH_3")
                just_sold_today = set(rebal_exits.keys())
                open_slots = max(0, self.config.portfolio_size - len(open_positions))
                if approach in ("APPROACH_1B", "APPROACH_3"):
                    # Budget-gating: filter out non-held candidates where close > target_alloc_per_stock
                    slip_cap = max(float(self.config.slippage_pct), 0.0025)
                    buffer_div = (1.0 + self.config.limit_cap_pct) * (1.0 + slip_cap) * (1.0 + self.config.fees_buffer_pct)
                    effective_slot_alloc = min(target_alloc_per_stock, cash / max(1, open_slots))
                    max_alloc_px = effective_slot_alloc / buffer_div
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
                elif getattr(self.config, "unaffordable_policy", "SKIP") == "TRY_NEXT":
                    candidate_pool = list(ranked_df.index)
                    new_buys = [s for s in candidate_pool if s not in open_positions and s not in just_sold_today and s not in pending_circuit_exits]
                else:
                    candidate_pool = target_symbols_list
                    new_buys = [s for s in candidate_pool if s not in open_positions and s not in just_sold_today and s not in pending_circuit_exits]

                had_rebal_skips = False
                for sym in new_buys:
                    if len(open_positions) >= self.config.portfolio_size or cash < 1000.0:
                        break

                    row_c = ranked_df.loc[sym]
                    p_decision_close = float(row_c["close"])

                    # Volume participation cap: max 10% of 50-day average daily turnover
                    max_vol_pct = getattr(self.config, "max_volume_participation_pct", 0.10)
                    to50 = float(row_c["turnover_50d"]) if "turnover_50d" in row_c else float("inf")
                    max_exec_val = to50 * max_vol_pct if to50 > 0 else float("inf")

                    open_slots_remain = max(1, self.config.portfolio_size - len(open_positions))
                    slot_cash_share = cash / float(open_slots_remain) if approach in ("APPROACH_1B", "APPROACH_3") else cash
                    alloc = min(target_alloc_per_stock, slot_cash_share, cash, max_exec_val)
                    if alloc < 0.25 * target_alloc_per_stock:
                        had_rebal_skips = True
                        continue

                    df_sym = universe_ind.get(sym)
                    if df_sym is None:
                        continue
                    day_rows = df_sym.loc[df_sym["date"] == current_date]
                    if day_rows.empty:
                        continue
                    bar = execution_bar(day_rows.iloc[0])
                    actual_open = float(bar["open"])
                    actual_low = float(bar["low"])
                    exec_mode = getattr(self.config, "execution_mode", "open_only")
                    sizing_basis = getattr(self.config, "sizing_basis", "open")
                    round_tick = getattr(self.config, "round_limit_to_tick", False) or (exec_mode == "day_limit")

                    # Buy limit price cap (+2%)
                    signal_bar = df_sym.loc[df_sym["date"] == d_dec].iloc[-1]
                    signal_ratio = adjustment_factor(day_rows.iloc[0]) / adjustment_factor(signal_bar)
                    prev_close_exec_basis = p_decision_close / signal_ratio
                    raw_cap_price = prev_close_exec_basis * (1.0 + self.config.limit_cap_pct)
                    limit_cap_price = round_to_nse_tick(raw_cap_price, "down") if round_tick else raw_cap_price

                    raw_buy_price, buy_fill_type = resolve_buy_limit_fill(
                        actual_open, actual_low, limit_cap_price, exec_mode
                    )
                    if raw_buy_price is None:
                        had_rebal_skips = True
                        skipped_orders_count += 1
                        order_id_counter += 1
                        skip_reason = (
                            f"Open {actual_open:.2f}, Low {actual_low:.2f} > Cap {limit_cap_price:.2f}"
                            if buy_fill_type == "SKIPPED_LOW_ABOVE_CAP"
                            else f"Open {actual_open:.2f} > Cap {limit_cap_price:.2f}"
                        )
                        order_ledger.append({
                            "order_id": order_id_counter,
                            "date": date_str,
                            "symbol": sym,
                            "action": "BUY",
                            "shares": 0,
                            "order_type": "DAY_LIMIT_AMO" if exec_mode == "day_limit" else "ENTRY_AT_OPEN",
                            "status": buy_fill_type,
                            "reason": skip_reason,
                            "deferral_days": 0,
                        })
                        continue

                    prev_rows = df_sym.loc[df_sym["date"] < current_date]
                    prev_close = previous_close(prev_rows.iloc[-1], day_rows.iloc[0]) if not prev_rows.empty else actual_open
                    if self.config.enforce_upper_circuit_rejection and is_locked_up(
                        actual_open, float(bar["high"]), float(bar["low"]), float(bar["close"]), prev_close
                    ):
                        had_rebal_skips = True
                        skipped_orders_count += 1
                        order_id_counter += 1
                        order_ledger.append({
                            "order_id": order_id_counter,
                            "date": date_str,
                            "symbol": sym,
                            "action": "BUY",
                            "shares": 0,
                            "order_type": "DAY_LIMIT_AMO" if exec_mode == "day_limit" else "ENTRY_AT_OPEN",
                            "status": "SKIPPED_UPPER_CIRCUIT",
                            "reason": "Locked upper circuit",
                            "deferral_days": 0,
                        })
                        continue

                    buffer_mult = 1.0 + self.config.fees_buffer_pct
                    if sizing_basis == "prev_close":
                        shares_submitted = calc_prev_close_buy_shares(
                            slot_budget=alloc,
                            prev_close=prev_close_exec_basis,
                            limit_px=limit_cap_price,
                            amo_cash_reserve_pct=getattr(self.config, "amo_cash_reserve_pct", 0.0),
                            fees_buffer_pct=self.config.fees_buffer_pct,
                        )
                        if math.isfinite(max_exec_val) and raw_buy_price > 0:
                            shares_submitted = min(shares_submitted, int(max_exec_val // raw_buy_price))
                    else:
                        sized_shares = int(alloc // (raw_buy_price * buffer_mult))
                        est_fill_px = raw_buy_price * (1.0 + self._slip(sym, bar, raw_buy_price, max(sized_shares, 1), "BUY"))
                        shares_submitted = int(alloc // (est_fill_px * buffer_mult))

                    if shares_submitted <= 0:
                        had_rebal_skips = True
                        skipped_orders_count += 1
                        continue

                    fill_price = raw_buy_price * (1.0 + self._slip(sym, bar, raw_buy_price, shares_submitted, "BUY"))
                    gross_buy_val = shares_submitted * raw_buy_price
                    slipped_buy_val = shares_submitted * fill_price
                    buy_slip_loss = slipped_buy_val - gross_buy_val
                    buy_fees = calc_buy_fees_exact(slipped_buy_val, current_date, self.config)
                    total_outlay = slipped_buy_val + buy_fees["total"]

                    # Scale down shares if fees/slippage caused outlay to slightly exceed available cash
                    while total_outlay > cash and shares_submitted > 0:
                        shares_submitted -= 1
                        # Re-price slippage at the reduced size (order-size-aware cost model), exactly as the paper manager does.
                        fill_price = raw_buy_price * (1.0 + self._slip(sym, bar, raw_buy_price, max(shares_submitted, 1), "BUY"))
                        gross_buy_val = shares_submitted * raw_buy_price
                        slipped_buy_val = shares_submitted * fill_price
                        buy_slip_loss = slipped_buy_val - gross_buy_val
                        buy_fees = calc_buy_fees_exact(slipped_buy_val, current_date, self.config)
                        total_outlay = slipped_buy_val + buy_fees["total"]

                    # Minimum-size test on the slipped value, matching PaperTradingManager (gross_val = shares * fill_price)
                    if shares_submitted <= 0 or slipped_buy_val < 0.25 * target_alloc_per_stock:
                        had_rebal_skips = True
                        skipped_orders_count += 1
                        order_id_counter += 1
                        order_ledger.append({
                            "order_id": order_id_counter,
                            "date": date_str,
                            "symbol": sym,
                            "action": "BUY",
                            "shares": shares_submitted,
                            "order_type": "DAY_LIMIT_AMO" if exec_mode == "day_limit" else "ENTRY_AT_OPEN",
                            "status": "REJECTED_INSUFFICIENT_CASH",
                            "reason": f"Required {total_outlay:.2f} > Cash {cash:.2f}",
                            "deferral_days": 0,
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
                        "order_id": order_id_counter,
                        "date": date_str,
                        "symbol": sym,
                        "action": "BUY",
                        "shares": shares_submitted,
                        "order_type": "DAY_LIMIT_AMO" if exec_mode == "day_limit" else "ENTRY_AT_OPEN",
                        "status": "FILLED",
                        "reason": f"RANK_{ranked_df.loc[sym, 'rank'] if 'rank' in ranked_df.columns else 1}",
                        "deferral_days": 0,
                    })

                    exec_id_counter += 1
                    execution_ledger.append(self._exec_record(
                        exec_id_counter, order_id_counter, date_str, sym, "BUY", shares_submitted,
                        raw_buy_price, fill_price, gross_buy_val, -total_outlay, buy_fees, buy_slip_loss,
                        buy_fill_type,
                    ))

                    open_positions[sym] = {
                        "symbol": sym,
                        "shares": shares_submitted,
                        "entry_date": current_date,
                        "price_adjustment_factor": adjustment_factor(day_rows.iloc[0]),
                        "tax_lots": [{"shares": shares_submitted, "entry_date": current_date,
                                      "outlay": total_outlay, "buy_stt": buy_fees["stt"]}],
                        "entry_raw_price": raw_buy_price,
                        "entry_fill_price": fill_price,
                        "entry_fill_type": buy_fill_type,
                        "entry_slip_loss": buy_slip_loss,
                        "buy_fees": buy_fees,
                        "total_entry_outlay": total_outlay,
                        "deferral_days": 0,
                    }

                # Approach 3 Catch-Up Scheduling:
                # If after rebalance entries, slots remain unfilled and today was NOT already a catchup session,
                # schedule Day T+2 morning open as a 1-day catch-up attempt!
                if (
                    approach == "APPROACH_3"
                    and len(open_positions) < self.config.portfolio_size
                    and had_rebal_skips
                    and not is_catchup_session
                ):
                    if idx + 1 < len(eval_timeline):
                        next_day = eval_timeline[idx + 1]
                        if next_day not in exec_dates_set:
                            exec_dates_set.add(next_day)
                            exec_to_decision_map[next_day] = current_date  # Decision based on Day T+1 close
                            scheduled_catchup_sessions.add(next_day)

            # ------------------------------------------------------------------
            # STEP 4: DAILY STRUCTURAL EXIT CHECK AT TODAY'S CLOSE
            # ------------------------------------------------------------------
            daily_structural = self.strategy.evaluate_daily_exits(
                universe_ind, current_date, open_positions, self.config
            )
            for sym, reason in daily_structural.items():
                if sym not in pending_circuit_exits:
                    queued_structural_exits[sym] = reason

            # ------------------------------------------------------------------
            # STEP 5: DAILY MARK-TO-MARKET & BALANCE SHEET RECONCILIATION
            # ------------------------------------------------------------------
            holdings_market_val = 0.0
            for sym in sorted(list(open_positions.keys())):
                pos = open_positions[sym]
                df_sym = universe_ind.get(sym)
                if df_sym is not None:
                    day_rows = df_sym.loc[df_sym["date"] <= current_date]
                    if not day_rows.empty:
                        c_price = nominal_price(day_rows.iloc[-1])
                        holdings_market_val += pos["shares"] * c_price
                    else:
                        holdings_market_val += pos["shares"] * pos["entry_raw_price"]
                else:
                    holdings_market_val += pos["shares"] * pos["entry_raw_price"]

            # ------------------------------------------------------------------
            # STEP 6: STATUTORY ANNUAL FINANCIAL YEAR TAX SETTLEMENT (SECTIONS 70 & 74)
            # ------------------------------------------------------------------
            if getattr(self.config, "deduct_annual_tax", False):
                is_last_day_of_march = (current_date.month == 3) and (
                    idx == len(eval_timeline) - 1 or eval_timeline[idx + 1].month != 3
                )
                is_terminal_partial_fy = idx == len(eval_timeline) - 1 and not is_last_day_of_march
                if is_last_day_of_march or is_terminal_partial_fy:
                    tax_year = current_date.year + (1 if current_date.month >= 4 else 0)
                    fy_name = f"FY{tax_year - 1}-{tax_year}"
                    fy_trades = closed_trades[last_tax_processed_trade_idx:]
                    last_tax_processed_trade_idx = len(closed_trades)

                    if getattr(self.config, "tax_model", "india_fy") == "flat_legacy":
                        stcg_gross = sum(t["net_pnl"] for t in fy_trades if t["hold_days"] < LTCG_MIN_HOLD_DAYS)
                        ltcg_gross = sum(t["net_pnl"] for t in fy_trades if t["hold_days"] >= LTCG_MIN_HOLD_DAYS)
                        net_stcg = stcg_gross - carried_forward_stcl
                        if net_stcg < 0:
                            carried_forward_stcl = abs(net_stcg)
                            taxable_stcg = 0.0
                        else:
                            taxable_stcg = net_stcg
                            carried_forward_stcl = 0.0
                        net_ltcg = ltcg_gross - carried_forward_ltcl
                        carried_forward_ltcl = abs(net_ltcg) if net_ltcg < 0 else 0.0
                        if carried_forward_stcl > 0 and net_ltcg > 0:
                            stcl_offset = min(carried_forward_stcl, net_ltcg)
                            net_ltcg -= stcl_offset
                            carried_forward_stcl -= stcl_offset
                        taxable_ltcg = max(0.0, net_ltcg - 125_000.0) if net_ltcg > 0 else 0.0
                        fy_tax = taxable_stcg * 0.20 + taxable_ltcg * 0.125
                    else:
                        fy_tax, cf_st_list, cf_lt_list, det = compute_fy_tax(
                            tax_year, fy_trades, cf_st_list, cf_lt_list
                        )
                        stcg_gross, ltcg_gross = det["stcg_gross"], det["ltcg_gross"]
                        taxable_stcg, taxable_ltcg = det["taxable_stcg"], det["taxable_ltcg"]
                        carried_forward_stcl = sum(a for _, a in cf_st_list)
                        carried_forward_ltcl = sum(a for _, a in cf_lt_list)

                    if fy_tax > 0:
                        fy_tax_payable_accrued += fy_tax
                        # Pay immediately from available cash up to Rs 1,000 reserve (never forces stock sales)
                        immediate_pay = min(max(0.0, cash - 1000.0), fy_tax_payable_accrued)
                        cash -= immediate_pay
                        fy_tax_payable_accrued -= immediate_pay

                    fy_tax_ledger.append({
                        "fy": fy_name,
                        "date": date_str,
                        "stcg_gross": round(stcg_gross, 2),
                        "ltcg_gross": round(ltcg_gross, 2),
                        "taxable_stcg": round(taxable_stcg, 2),
                        "taxable_ltcg": round(taxable_ltcg, 2),
                        "tax_paid": round(fy_tax, 2),
                        "carried_forward_stcl": round(carried_forward_stcl, 2),
                        "carried_forward_ltcl": round(carried_forward_ltcl, 2),
                        "cash_after_tax": round(cash, 2),
                        "accrued_unpaid_tax": round(fy_tax_payable_accrued, 2),
                    })

            # Accrued-but-unpaid tax is a liability: NAV is shown net of it (0 when taxes are off or fully paid)
            nav = cash + holdings_market_val - fy_tax_payable_accrued
            daily_nav_history.append({
                "date": current_date,
                "cash": cash,
                "holdings_val": holdings_market_val,
                "invested_val": holdings_market_val,
                "nav": nav,
                "tax_payable": fy_tax_payable_accrued,
                "open_positions": len(open_positions),
                "open_positions_count": len(open_positions),
            })

        # Compile result DataFrames
        order_cols = ["order_id", "date", "symbol", "action", "shares", "order_type", "status", "reason", "deferral_days"]
        order_ledger_df = pd.DataFrame(order_ledger)
        if order_ledger_df.empty:
            order_ledger_df = pd.DataFrame(columns=order_cols)

        exec_cols = [
            "exec_id", "order_id", "date", "symbol", "action", "shares",
            "raw_price", "raw_fill_price", "fill_price", "fill_type",
            "gross_val", "net_cash", "fees", "fees_breakdown",
            "slippage", "slippage_cost", "slippage_bps",
        ]
        exec_ledger_df = pd.DataFrame(execution_ledger)
        if exec_ledger_df.empty:
            exec_ledger_df = pd.DataFrame(columns=exec_cols)

        trade_cols = [
            "symbol", "entry_date", "entry_price", "entry_fill_price", "entry_fill_type",
            "exit_date", "exit_price", "exit_fill_price", "shares", "hold_days",
            "gross_pnl", "net_pnl", "total_fees", "total_slippage", "exit_reason", "deferral_days",
        ]
        trades_df = pd.DataFrame(closed_trades)
        if trades_df.empty:
            trades_df = pd.DataFrame(columns=trade_cols)

        nav_cols = ["date", "cash", "holdings_val", "invested_val", "nav", "open_positions", "open_positions_count"]
        nav_df = pd.DataFrame(daily_nav_history)
        if nav_df.empty:
            nav_df = pd.DataFrame(columns=nav_cols)

        stat_fees = float(total_brokerage + total_stt + total_stamp_duty + total_exchange_txn + total_sebi + total_gst + total_dp_charges)
        metrics = compute_metrics(
            initial_capital=float(self.config.initial_capital),
            nav_df=nav_df,
            trades_df=trades_df,
            closed_trades=closed_trades,
            stat_fees=stat_fees,
            slippage=float(total_slippage),
            skipped_orders=int(skipped_orders_count),
        )
        metrics["corporate_action_ledger"] = share_events
        metrics["strategy"] = getattr(self.strategy, "name", "STRATEGY")
        metrics["fy_tax_ledger"] = fy_tax_ledger
        metrics["total_tax_assessed"] = sum(x["tax_paid"] for x in fy_tax_ledger)
        metrics["tax_payable"] = fy_tax_payable_accrued
        metrics["total_tax_paid"] = metrics["total_tax_assessed"] - fy_tax_payable_accrued
        metrics["start_date"] = eval_start_date
        metrics["end_date"] = eval_end_date
        metrics["total_turnover"] = float(total_turnover)

        # Save to disk with cryptographic proof if requested
        if save_results:
            ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            s_name = getattr(self.strategy, "name", "strategy").lower().replace(" ", "_")
            out_path = output_dir or os.path.join("results", "backtests", f"{s_name}_{ts}")
            os.makedirs(out_path, exist_ok=True)

            nav_df.to_csv(os.path.join(out_path, "daily_nav.csv"), index=False)
            trades_df.to_csv(os.path.join(out_path, "trades.csv"), index=False)
            order_ledger_df.to_csv(os.path.join(out_path, "orders.csv"), index=False)
            exec_ledger_df.to_csv(os.path.join(out_path, "executions.csv"), index=False)

            with open(os.path.join(out_path, "metrics.json"), "w", encoding="utf-8") as f:
                json.dump(metrics, f, indent=2)

            with open(os.path.join(out_path, "config.json"), "w", encoding="utf-8") as f:
                json.dump(self.config.to_dict(), f, indent=2)

            # Generate SHA256 manifest
            manifest = {}
            for fn in ["daily_nav.csv", "trades.csv", "orders.csv", "executions.csv", "metrics.json", "config.json"]:
                fp = os.path.join(out_path, fn)
                with open(fp, "rb") as fh:
                    manifest[fn] = hashlib.sha256(fh.read()).hexdigest()

            with open(os.path.join(out_path, "manifest.json"), "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)

        return metrics, trades_df, order_ledger_df, exec_ledger_df, nav_df
