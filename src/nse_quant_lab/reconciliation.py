"""
reconciliation.py -- Dual-Book Live Reconciliation, Execution Audit,
Dhan Tradebook CSV Parser, and DhanHQ v2 Client Scaffold.

Preserves deterministic model state in ``shadow_positions`` / ``shadow_state``
while reconciling ``positions``, ``strategies``, ``daily_nav``, and
``execution_audit`` strictly to actual broker truth (Dhan fills + cash).
"""

from __future__ import annotations

import csv
import json
import logging
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .config import BacktestConfig
from .db.models import ExecutionAuditModel, PositionModel
from .fees import calc_buy_fees_exact

logger = logging.getLogger("nse_quant_lab.reconciliation")

DEFAULT_STRATEGY_ID = "live_trend_momentum_pit_50k_10slots_under1000"

# Authoritative 2026-12-07 Dhan live fills & NSE official Open prices (10 entries).
DEC_07_LIVE_FILLS: List[Dict[str, Any]] = [
    {"symbol": "CUPID", "side": "BUY", "qty": 11, "price": 445.55, "decision_close": 439.90},
    {"symbol": "SHREEJISPG", "side": "BUY", "qty": 5, "price": 932.35, "decision_close": 929.70},
    {"symbol": "SBC", "side": "BUY", "qty": 70, "price": 71.82, "decision_close": 71.06},
    {"symbol": "TFCILTD", "side": "BUY", "qty": 28, "price": 174.99, "decision_close": 174.60},
    {"symbol": "GCSL", "side": "BUY", "qty": 5, "price": 877.65, "decision_close": 869.55},
    {"symbol": "RATNAVEER", "side": "BUY", "qty": 10, "price": 489.65, "decision_close": 480.05},
    {"symbol": "MBAPL", "side": "BUY", "qty": 25, "price": 195.84, "decision_close": 194.99},
    {"symbol": "KRISHANA", "side": "BUY", "qty": 20, "price": 244.64, "decision_close": 245.10},
    {"symbol": "SONACOMS", "side": "BUY", "qty": 5, "price": 953.95, "decision_close": 958.50},
    {"symbol": "SETL", "side": "BUY", "qty": 12, "price": 420.15, "decision_close": 413.45},
]

DEC_07_NSE_OPENS: Dict[str, float] = {
    "CUPID": 442.15,
    "SHREEJISPG": 934.00,
    "SBC": 71.30,
    "TFCILTD": 175.00,
    "GCSL": 873.00,
    "RATNAVEER": 482.35,
    "MBAPL": 195.99,
    "KRISHANA": 244.00,
    "SONACOMS": 958.40,
    "SETL": 415.70,
}


def _normalize_symbol(raw: str) -> str:
    sym = str(raw or "").strip().upper()
    for suffix in ("-EQ", "-BE", "-BZ", "-SM", ".NS", ".BO"):
        if sym.endswith(suffix):
            sym = sym[: -len(suffix)]
    return sym


def _pick_col(row_lower: Dict[str, str], candidates: Tuple[str, ...]) -> Optional[str]:
    for cand in candidates:
        if cand in row_lower and row_lower[cand] != "":
            return row_lower[cand]
    return None


def parse_dhan_tradebook_csv(
    csv_path: Path | str,
    trade_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Parse a Dhan Tradebook CSV and VWAP-aggregate fills by (symbol, side)."""
    path = Path(csv_path)
    agg: Dict[Tuple[str, str], Dict[str, Any]] = {}

    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            lower = {str(k).strip().lower(): str(v or "").strip() for k, v in row.items() if k is not None}
            row_date = _pick_col(lower, ("trade date", "date", "order date", "exchange time", "tradetime"))
            if trade_date and row_date:
                # Match YYYY-MM-DD prefix or exact DD-MM-YYYY normalized
                if not row_date.startswith(trade_date):
                    continue

            exch = (_pick_col(lower, ("exchange", "exch")) or "NSE").upper()
            if exch and exch not in ("NSE", "NSE_EQ", "ALL"):
                continue

            raw_sym = _pick_col(lower, ("trading symbol", "symbol", "scrip", "security name", "tradingsymbol"))
            if not raw_sym:
                continue
            sym = _normalize_symbol(raw_sym)

            raw_side = (_pick_col(lower, ("buy/sell", "side", "transaction type", "action", "type")) or "").upper()
            if raw_side in ("B", "BUY"):
                side = "BUY"
            elif raw_side in ("S", "SELL"):
                side = "SELL"
            else:
                continue

            qty_str = _pick_col(lower, ("quantity", "qty", "traded qty", "filled qty"))
            px_str = _pick_col(lower, ("trade price", "price", "avg price", "rate", "traded price"))
            if not qty_str or not px_str:
                continue

            qty = int(round(float(qty_str.replace(",", ""))))
            price = float(px_str.replace(",", ""))
            if qty <= 0 or price <= 0:
                continue

            bucket = agg.setdefault((sym, side), {"symbol": sym, "side": side, "qty": 0, "notional": 0.0})
            bucket["qty"] += qty
            bucket["notional"] += qty * price

    result: List[Dict[str, Any]] = []
    for (_, _), b in sorted(agg.items()):
        result.append({
            "symbol": b["symbol"],
            "side": b["side"],
            "qty": int(b["qty"]),
            "price": round(b["notional"] / b["qty"], 6),
        })
    return result


class DhanHQClient:
    """Lightweight DhanHQ v2 REST reader behind env/token configuration."""

    def __init__(
        self,
        access_token: Optional[str] = None,
        client_id: Optional[str] = None,
        base_url: str = "https://api.dhan.co",
        opener: Callable[..., Any] = urllib.request.urlopen,
    ):
        self.access_token = access_token or os.environ.get("DHAN_ACCESS_TOKEN", "")
        self.client_id = client_id or os.environ.get("DHAN_CLIENT_ID", "")
        self.base_url = base_url.rstrip("/")
        self._opener = opener

    def _get(self, endpoint: str) -> Any:
        if not self.access_token:
            raise RuntimeError("DHAN_ACCESS_TOKEN is not set; cannot call DhanHQ API.")
        url = f"{self.base_url}{endpoint}"
        headers = {
            "access-token": self.access_token,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if self.client_id:
            headers["client-id"] = self.client_id
        req = urllib.request.Request(url, headers=headers, method="GET")
        with self._opener(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def fetch_positions(self) -> List[Dict[str, Any]]:
        data = self._get("/v2/positions")
        return list(data) if isinstance(data, list) else []

    def fetch_holdings(self) -> List[Dict[str, Any]]:
        data = self._get("/v2/holdings")
        return list(data) if isinstance(data, list) else []

    def fetch_fund_limit(self) -> Dict[str, Any]:
        data = self._get("/v2/fundlimit")
        return dict(data) if isinstance(data, dict) else {}


def _sanitize_doc(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in doc.items() if k != "_id"}


def _compute_entry_stops_from_db(
    db: Any,
    symbol: str,
    exec_date: str,
    entry_price: float,
    strategy_doc: Dict[str, Any],
    pit_universe: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Best-effort computation of structural stops for a newly synced position."""
    stops: Dict[str, Any] = {
        "ema100_stop": None,
        "supertrend_stop": None,
        "sma150_stop": None,
        "stop_loss_price": None,
        "stop_buffer_pct": None,
        "peak_price": float(entry_price),
    }
    try:
        from types import SimpleNamespace
        import pandas as pd
        from .indicators import compute_indicators

        df = None
        if pit_universe and symbol in pit_universe:
            df = pit_universe[symbol].copy()
            df["date"] = pd.to_datetime(df["date"])
            df = df[df["date"] <= pd.Timestamp(exec_date)].sort_values("date").reset_index(drop=True)
        else:
            rows: List[Dict[str, Any]] = []
            for coll_name in ("upstox_fulltier_daily", "ohlcv"):
                coll = getattr(db, coll_name, None)
                if coll is None and hasattr(db, "get_collection"):
                    coll = db.get_collection(coll_name)
                if coll is not None and hasattr(coll, "find"):
                    rows.extend(list(coll.find({"symbol": symbol, "date": {"$lte": exec_date}})))
            if rows:
                df = pd.DataFrame(rows).sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
        if df is None or len(df) < 100:
            return stops
        for col in ("open", "high", "low", "close", "volume"):
            if col in df.columns:
                df[col] = df[col].astype(float)
        ind = compute_indicators(
            df[["date", "open", "high", "low", "close", "volume"]].copy(),
            SimpleNamespace(min_history_sessions=0),
        )
        if ind.empty or pd.isna(ind["ema100"].iloc[-1]):
            return stops
        ema100_r = round(float(ind["ema100"].iloc[-1]), 2)
        st_val = ind["supertrend_lower"].iloc[-1] if int(ind["supertrend_dir"].iloc[-1]) == 1 else ind["supertrend_upper"].iloc[-1]
        stops["ema100_stop"] = ema100_r
        stops["supertrend_stop"] = round(float(st_val), 2) if not pd.isna(st_val) else None
        stops["stop_loss_price"] = ema100_r
        if entry_price > 0:
            stops["stop_buffer_pct"] = round((entry_price - ema100_r) / entry_price * 100.0, 2)
        last_high = float(df["high"].iloc[-1]) if "high" in df.columns else float(entry_price)
        stops["peak_price"] = max(float(entry_price), last_high)
    except Exception as exc:
        logger.warning("Could not compute structural stops for %s (%s): %s", symbol, exec_date, exc)
    return stops


def format_reconciliation_telegram(
    strategy_id: str,
    exec_date: str,
    summary: Dict[str, Any],
    audit_rows: List[Dict[str, Any]],
    applied: bool,
) -> str:
    """Format a clean, mobile-readable HTML Telegram reconciliation report."""
    from html import escape as e

    icon = "✅" if applied else "🔍"
    mode_tag = "APPLIED" if applied else "DRY-RUN"
    nav_d = float(summary["nav_delta_inr"])
    sf_inr = float(summary["shortfall_inr"])
    nav_d_str = f"{'+' if nav_d >= 0 else '-'}₹{abs(nav_d):,.2f}"
    sf_str = f"{'+' if sf_inr >= 0 else '-'}₹{abs(sf_inr):,.2f}"
    lines = [
        f"{icon} <b>DHAN RECONCILIATION ({mode_tag}) · {e(exec_date)}</b>",
        f"<code>{e(strategy_id)}</code>",
        "",
        "<b>💰 Portfolio Summary</b>",
        f"  • <b>Live (Dhan):</b> ₹{summary['live_nav']:,.2f} <i>(Holdings ₹{summary['live_holdings_val']:,.2f} · Cash ₹{summary['live_cash']:,.2f} · {summary['live_positions']} pos)</i>",
        f"  • <b>Model (Engine):</b> ₹{summary['model_nav']:,.2f} <i>(Cash ₹{summary['model_cash']:,.2f} · {summary['model_positions']} pos)</i>",
        f"  • <b>NAV Delta:</b> {nav_d_str}",
        f"  • <b>Slippage vs NSE Open:</b> {sf_str} ({summary['shortfall_bps']:+.1f} bps)",
    ]

    outliers = summary.get("outliers") or []
    mismatches = [o for o in outliers if o.get("qty_diff", 0) != 0 or not o.get("status_match", True)]
    slip_outliers = sorted(
        [o for o in outliers if o not in mismatches],
        key=lambda x: abs(float(x.get("slippage_bps") or 0.0)),
        reverse=True,
    )

    if mismatches:
        lines.extend(["", f"<b>🚨 Qty / Status Mismatches ({len(mismatches)})</b>"])
        for o in mismatches:
            sym = e(str(o["symbol"]))
            if o["engine_qty"] == 0:
                eng_part = "<i>SKIPPED</i>"
            else:
                eng_part = f"{o['engine_qty']} sh"
            brk_px = f"₹{o['broker_price']:,.2f}" if o.get("broker_price") is not None else "NONE"
            slip = f" · {o['slippage_bps']:+.1f} bps vs Open" if o.get("slippage_bps") is not None else ""
            lines.append(
                f"  • <b>{sym}</b>: Engine {eng_part} → Dhan <b>{o['broker_qty']} @ {brk_px}</b> ({o['qty_diff']:+d} sh{slip})"
            )

    if slip_outliers:
        lines.extend(["", f"<b>⚠️ Slippage &gt; 25 bps vs NSE Open ({len(slip_outliers)})</b>"])
        for o in slip_outliers:
            sym = e(str(o["symbol"]))
            op_str = f"₹{o['nse_open']:,.2f}" if o.get("nse_open") is not None else "n/a"
            brk_str = f"₹{o['broker_price']:,.2f}" if o.get("broker_price") is not None else "NONE"
            slip = f"{o['slippage_bps']:+.1f} bps" if o.get("slippage_bps") is not None else "n/a"
            lines.append(f"  • <b>{sym}</b> ({o['broker_qty']} sh): Open {op_str} → Dhan {brk_str} (<b>{slip}</b>)")

    if not mismatches and not slip_outliers:
        lines.extend(["", "✅ <b>All fills matched within ±25 bps of NSE Open.</b>"])

    return "\n".join(lines)


def reconcile_portfolio(
    db: Any,
    strategy_id: str,
    mode: str,
    broker_fills: List[Dict[str, Any]],
    broker_cash: float,
    exec_date: str,
    nse_opens: Optional[Dict[str, float]] = None,
    apply: bool = False,
    backup_dir: Path | str = Path("results/reconcile_backups"),
    pit_universe: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Reconcile MongoDB live ledger to broker fills & cash, preserving shadow_state."""
    strat_doc = db.strategies.find_one({"strategy_id": strategy_id, "mode": mode})
    if not strat_doc:
        raise RuntimeError(f"Strategy '{strategy_id}' (mode='{mode}') not found in DB.")

    now_utc = datetime.now(timezone.utc).isoformat()
    nse_opens = {k.upper(): float(v) for k, v in (nse_opens or {}).items()}

    shadow_positions_coll = db.get_collection("shadow_positions")
    shadow_state_coll = db.get_collection("shadow_state")
    exec_audit_coll = db.get_collection("execution_audit")
    fill_audit_coll = db.get_collection("fill_audit") if hasattr(db, "fill_audit") else db.get_collection("fill_audit")

    existing_shadow_state = shadow_state_coll.find_one(
        {"strategy_id": strategy_id, "mode": mode, "exec_date": exec_date}
    )
    existing_shadow_pos = list(
        shadow_positions_coll.find({"strategy_id": strategy_id, "mode": mode, "reconcile_date": exec_date})
    )
    if not existing_shadow_pos:
        # Also allow tests checking all shadow_positions docs by (strategy_id, mode)
        existing_shadow_pos = list(shadow_positions_coll.find({"strategy_id": strategy_id, "mode": mode}))

    live_positions = list(db.positions.find({"strategy_id": strategy_id, "mode": mode}))
    model_positions = existing_shadow_pos if existing_shadow_pos else live_positions
    model_pos_by_sym = {p["symbol"]: p for p in model_positions}
    live_pos_by_sym = {p["symbol"]: p for p in live_positions}

    model_cash = float(
        existing_shadow_state["cash"] if existing_shadow_state else strat_doc.get("cash", 0.0)
    )
    model_nav = float(
        existing_shadow_state["current_nav"] if existing_shadow_state else strat_doc.get("current_nav", 0.0)
    )
    model_pos_count = int(
        existing_shadow_state["open_positions_count"]
        if existing_shadow_state
        else strat_doc.get("open_positions_count", len(model_positions))
    )

    orders_for_day = list(db.orders.find({"strategy_id": strategy_id, "mode": mode, "execution_date": exec_date}))
    open_orders = list(db.orders.find({
        "strategy_id": strategy_id,
        "mode": mode,
        "status": {"$in": ["PENDING_OPEN", "DEFERRED_LOWER_CIRCUIT"]},
    }))
    seen_oids = {o.get("order_id") for o in orders_for_day}
    orders_rows = orders_for_day + [o for o in open_orders if o.get("order_id") not in seen_oids]
    order_by_sym_side = {(o["symbol"], o.get("action", "BUY")): o for o in orders_rows}

    fa_rows = list(fill_audit_coll.find({"strategy_id": strategy_id, "mode": mode, "date": exec_date}))
    fa_by_sym_side = {(f["symbol"], f.get("side", "BUY")): f for f in fa_rows}

    broker_by_sym_side: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for bf in broker_fills:
        sym = _normalize_symbol(bf["symbol"])
        side = str(bf.get("side", "BUY")).upper()
        broker_by_sym_side[(sym, side)] = {
            "symbol": sym,
            "side": side,
            "qty": int(bf["qty"]),
            "price": float(bf["price"]),
            "decision_close": bf.get("decision_close"),
        }

    # Build ExecutionAudit rows
    audit_rows: List[Dict[str, Any]] = []
    shortfall_num = 0.0
    shortfall_den = 0.0

    all_keys = sorted(set(broker_by_sym_side.keys()) | {(o["symbol"], o.get("action", "BUY")) for o in orders_rows})
    for sym, side in all_keys:
        bf = broker_by_sym_side.get((sym, side))
        ord_doc = order_by_sym_side.get((sym, side))
        fa_doc = fa_by_sym_side.get((sym, side))
        mod_pos = model_pos_by_sym.get(sym) if side == "BUY" else None

        dec_close = float(
            (bf.get("decision_close") if bf and bf.get("decision_close") is not None else None)
            or (ord_doc.get("price") if ord_doc else None)
            or 0.0
        )
        nse_open = nse_opens.get(sym)
        if nse_open is None and fa_doc and isinstance(fa_doc.get("quote"), dict):
            q_open = fa_doc["quote"].get("open")
            if q_open is not None:
                nse_open = float(q_open)
        if nse_open is None and fa_doc and fa_doc.get("open_price") is not None:
            nse_open = float(fa_doc["open_price"])

        orig_status = str(ord_doc.get("original_status") or ord_doc.get("status", "")) if ord_doc else ""
        orig_shares = (
            int(ord_doc["original_shares"])
            if (ord_doc and ord_doc.get("original_shares") is not None)
            else (int(ord_doc["shares"]) if ord_doc else 0)
        )

        if side == "BUY":
            if mod_pos is not None:
                engine_qty = int(mod_pos.get("model_qty") if mod_pos.get("model_qty") is not None else mod_pos["shares"])
            elif orig_status.startswith("SKIPPED"):
                engine_qty = 0
            else:
                engine_qty = orig_shares
        else:
            engine_qty = int(fa_doc["shares"]) if fa_doc else orig_shares

        engine_price: Optional[float] = None
        if fa_doc and fa_doc.get("fill_price") is not None:
            engine_price = float(fa_doc["fill_price"])
        elif mod_pos is not None:
            engine_price = float(mod_pos.get("entry_fill_price") or mod_pos["entry_price"])

        if orig_status.startswith("SKIPPED"):
            engine_fill_type = orig_status
        elif fa_doc and fa_doc.get("fill_type"):
            engine_fill_type = str(fa_doc["fill_type"])
        elif engine_qty > 0:
            engine_fill_type = "FILLED"
        else:
            engine_fill_type = "NONE"

        broker_qty = int(bf["qty"]) if bf else 0
        broker_price = float(bf["price"]) if bf else None
        qty_diff = broker_qty - engine_qty
        status_match = (engine_qty > 0 and broker_qty > 0) or (engine_qty == 0 and broker_qty == 0)

        slippage_bps: Optional[float] = None
        if broker_price is not None and nse_open is not None and nse_open > 0:
            slippage_bps = round((broker_price - nse_open) / nse_open * 10000.0, 2)
            if side == "BUY" and broker_qty > 0:
                shortfall_num += (broker_price - nse_open) * broker_qty
                shortfall_den += nse_open * broker_qty

        is_outlier = (qty_diff != 0) or (not status_match) or (
            slippage_bps is not None and abs(slippage_bps) > 25.0
        )

        audit_model = ExecutionAuditModel(
            strategy_id=strategy_id,
            mode=mode,
            date=exec_date,
            symbol=sym,
            side=side,
            decision_close=round(dec_close, 4),
            nse_open=round(nse_open, 4) if nse_open is not None else None,
            engine_fill_type=engine_fill_type,
            engine_price=round(engine_price, 4) if engine_price is not None else None,
            engine_qty=engine_qty,
            broker_price=round(broker_price, 4) if broker_price is not None else None,
            broker_qty=broker_qty,
            qty_diff=qty_diff,
            status_match=status_match,
            slippage_bps=slippage_bps,
            updated_at=now_utc,
        )
        row = audit_model.to_dict()
        row["outlier"] = is_outlier
        audit_rows.append(row)

    # Compute projected live holdings & NAV (preserving unrelated existing positions)
    fee_cfg = BacktestConfig(initial_capital=float(strat_doc.get("initial_capital", 50_000.0)))
    exec_dt = datetime.strptime(exec_date, "%Y-%m-%d").date()

    projected_positions: Dict[str, Dict[str, Any]] = {
        sym: dict(pos) for sym, pos in live_pos_by_sym.items()
    }
    audit_by_sym_side = {(r["symbol"], r["side"]): r for r in audit_rows}

    sold_out_symbols: List[str] = []
    for (sym, side), bf in broker_by_sym_side.items():
        if side != "SELL":
            continue
        b_qty = int(bf["qty"])
        existing = projected_positions.get(sym)
        if existing is None:
            continue
        rem = int(existing.get("shares", 0)) - b_qty
        if rem <= 0:
            projected_positions.pop(sym, None)
            sold_out_symbols.append(sym)
        else:
            last_close = float(existing.get("last_close") or bf["price"])
            entry_ep = float(existing.get("entry_fill_price") or existing.get("entry_price") or bf["price"])
            mkt_val = round(rem * last_close, 2)
            updated = dict(existing)
            updated.update({
                "shares": rem,
                "broker_qty": rem,
                "market_value": mkt_val,
                "unrealized_pnl": round(mkt_val - rem * entry_ep, 2),
                "updated_at": now_utc,
            })
            projected_positions[sym] = updated

    for (sym, side), bf in broker_by_sym_side.items():
        if side != "BUY":
            continue
        aud = audit_by_sym_side[(sym, "BUY")]
        b_qty = bf["qty"]
        b_px = bf["price"]
        gross = b_qty * b_px
        fee_bd = calc_buy_fees_exact(gross, exec_dt, fee_cfg)
        entry_fees = round(float(fee_bd["total"]), 2)
        entry_outlay = round(gross + entry_fees, 2)

        existing = projected_positions.get(sym)
        if existing is not None:
            # Keep last_close unless unpopulated or pre-reconcile was synthetic ask on entry day
            prev_entry_date = existing.get("entry_date")
            last_close = float(existing.get("last_close") or b_px)
            if prev_entry_date == exec_date and aud.get("nse_open") is not None:
                # On entry day without post-close EOD bar yet, mark at broker fill price if last_close was morning mark
                old_ep = float(existing.get("entry_price", last_close))
                old_efp = float(existing.get("entry_fill_price", last_close))
                if existing.get("broker_avg_price") is None and (
                    abs(last_close - old_ep) < 1e-6 or abs(last_close - old_efp) < 1e-6
                ):
                    last_close = b_px
            mkt_val = round(b_qty * last_close, 2)
            unr_pnl = round(mkt_val - entry_outlay, 2)
            updated = dict(existing)
            updated.update({
                "shares": b_qty,
                "entry_price": b_px,
                "entry_fill_price": b_px,
                "entry_date": prev_entry_date or exec_date,
                "entry_outlay": entry_outlay,
                "entry_fees": entry_fees,
                "last_close": last_close,
                "market_value": mkt_val,
                "unrealized_pnl": unr_pnl,
                "entry_fill_type": updated.get("entry_fill_type") or aud["engine_fill_type"],
                "model_open_price": updated.get("model_open_price") if updated.get("model_open_price") is not None else aud["nse_open"],
                "model_qty": updated.get("model_qty") if updated.get("model_qty") is not None else aud["engine_qty"],
                "broker_avg_price": b_px,
                "broker_qty": b_qty,
                "entry_slippage_bps": aud["slippage_bps"],
                "updated_at": now_utc,
            })
            projected_positions[sym] = updated
        else:
            stops = _compute_entry_stops_from_db(db, sym, exec_date, b_px, strat_doc, pit_universe=pit_universe)
            if stops["peak_price"] is None:
                stops["peak_price"] = max(b_px, aud["nse_open"] or b_px)
            mkt_val = round(b_qty * b_px, 2)
            unr_pnl = round(mkt_val - entry_outlay, 2)
            pos_model = PositionModel(
                strategy_id=strategy_id,
                mode=mode,
                symbol=sym,
                shares=b_qty,
                entry_price=b_px,
                entry_fill_price=b_px,
                entry_date=exec_date,
                entry_outlay=entry_outlay,
                entry_fees=entry_fees,
                last_close=b_px,
                market_value=mkt_val,
                unrealized_pnl=unr_pnl,
                days_held=0,
                deferral_days=0,
                stop_loss_price=stops["stop_loss_price"],
                supertrend_stop=stops["supertrend_stop"],
                ema100_stop=stops["ema100_stop"],
                sma150_stop=stops["sma150_stop"],
                stop_buffer_pct=stops["stop_buffer_pct"],
                peak_price=stops["peak_price"],
                entry_fill_type="RECONCILED_BROKER_FILL",
                model_open_price=aud["nse_open"],
                model_qty=aud["engine_qty"],
                broker_avg_price=b_px,
                broker_qty=b_qty,
                entry_slippage_bps=aud["slippage_bps"],
                updated_at=now_utc,
            )
            projected_positions[sym] = pos_model.to_dict()

    live_holdings_val = round(sum(float(p["market_value"]) for p in projected_positions.values()), 2)
    live_cash = round(float(broker_cash), 2)
    live_nav = round(live_cash + live_holdings_val, 2)
    shortfall_bps = round((shortfall_num / shortfall_den * 10000.0) if shortfall_den > 0 else 0.0, 2)

    outliers = [r for r in audit_rows if r["outlier"]]
    summary = {
        "exec_date": exec_date,
        "live_cash": live_cash,
        "live_holdings_val": live_holdings_val,
        "live_nav": live_nav,
        "live_positions": len(projected_positions),
        "model_cash": round(model_cash, 2),
        "model_nav": round(model_nav, 2),
        "model_positions": model_pos_count,
        "nav_delta_inr": round(live_nav - model_nav, 2),
        "shortfall_inr": round(shortfall_num, 2),
        "shortfall_bps": shortfall_bps,
        "outliers": outliers,
    }

    backup_path_str: Optional[str] = None
    if apply:
        bdir = Path(backup_dir)
        bdir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        bpath = bdir / f"reconcile_backup_{strategy_id}_{exec_date}_{ts}.json"
        backup_payload = {
            "strategy_id": strategy_id,
            "mode": mode,
            "exec_date": exec_date,
            "captured_at": now_utc,
            "strategy": _sanitize_doc(strat_doc),
            "positions": [_sanitize_doc(p) for p in live_positions],
            "orders": [_sanitize_doc(o) for o in orders_rows],
            "daily_nav": [_sanitize_doc(n) for n in db.daily_nav.find({"strategy_id": strategy_id, "mode": mode, "date": exec_date})],
        }
        bpath.write_text(json.dumps(backup_payload, indent=2, default=str), encoding="utf-8")
        backup_path_str = str(bpath)

        # 1. Preserve pre-reconcile shadow_state & shadow_positions ONCE for exec_date
        if existing_shadow_state is None:
            shadow_state_coll.replace_one(
                {"strategy_id": strategy_id, "mode": mode, "exec_date": exec_date},
                {
                    "strategy_id": strategy_id,
                    "mode": mode,
                    "exec_date": exec_date,
                    "cash": float(strat_doc.get("cash", 0.0)),
                    "holdings_val": float(strat_doc.get("holdings_val", 0.0)),
                    "current_nav": float(strat_doc.get("current_nav", 0.0)),
                    "open_positions_count": int(strat_doc.get("open_positions_count", len(live_positions))),
                    "captured_at": now_utc,
                },
                upsert=True,
            )
            for p in live_positions:
                sp = _sanitize_doc(p)
                sp["reconcile_date"] = exec_date
                shadow_positions_coll.replace_one(
                    {"strategy_id": strategy_id, "mode": mode, "symbol": sp["symbol"], "reconcile_date": exec_date},
                    sp,
                    upsert=True,
                )

        # 2. Upsert broker-truth positions & remove any sold-out positions
        for sym in sold_out_symbols:
            if sym not in projected_positions:
                db.positions.delete_one({"strategy_id": strategy_id, "mode": mode, "symbol": sym})
        for sym, pos_doc in projected_positions.items():
            clean_pos = _sanitize_doc(pos_doc)
            db.positions.replace_one(
                {"strategy_id": strategy_id, "mode": mode, "symbol": sym},
                clean_pos,
                upsert=True,
            )

        # 3. Mark skipped orders filled if filled at broker, preserving original status & execution_audit trail
        for (sym, side), bf in broker_by_sym_side.items():
            ord_doc = order_by_sym_side.get((sym, side))
            if ord_doc and str(ord_doc.get("status", "")).startswith("SKIPPED"):
                db.orders.update_one(
                    {"order_id": ord_doc["order_id"], "strategy_id": strategy_id, "mode": mode},
                    {"$set": {
                        "original_status": ord_doc["status"],
                        "original_shares": ord_doc.get("shares", 0),
                        "status": "FILLED",
                        "shares": bf["qty"],
                        "fill_price": bf["price"],
                        "reconciled": True,
                        "reconciled_at": now_utc,
                    }},
                )

        # 4. Write deterministic execution_audit rows
        for row in audit_rows:
            clean_audit = {k: v for k, v in row.items() if k != "outlier"}
            exec_audit_coll.replace_one(
                {
                    "strategy_id": strategy_id,
                    "mode": mode,
                    "date": exec_date,
                    "symbol": clean_audit["symbol"],
                    "side": clean_audit["side"],
                },
                clean_audit,
                upsert=True,
            )

        # 5. Record idempotent execution cash adjustment so PaperTradingManager._reconcile_cash remains consistent
        rec_exec_id = f"EXEC_RECONCILE_{strategy_id}_{exec_date}"
        initial_cap = float(strat_doc.get("initial_capital", 50_000.0))
        existing_execs = [
            e for e in db.executions.find({"strategy_id": strategy_id, "mode": mode})
            if isinstance(e, dict) and e.get("exec_id") != rec_exec_id
        ]
        prior_ledger_cash = initial_cap + sum(float(e.get("net_cash", 0.0)) for e in existing_execs)
        reconcile_cash_delta = round(live_cash - prior_ledger_cash, 2)
        if abs(reconcile_cash_delta) > 1e-6:
            db.executions.replace_one(
                {"strategy_id": strategy_id, "mode": mode, "exec_id": rec_exec_id},
                {
                    "exec_id": rec_exec_id,
                    "order_id": f"RECONCILE_{strategy_id}_{exec_date}",
                    "strategy_id": strategy_id,
                    "mode": mode,
                    "symbol": "CASH_ADJ",
                    "action": "RECONCILE_ADJ",
                    "shares": 0,
                    "raw_price": 0.0,
                    "fill_price": 0.0,
                    "raw_fill_price": 0.0,
                    "fill_type": "BROKER_RECONCILIATION",
                    "gross_val": abs(reconcile_cash_delta),
                    "net_cash": reconcile_cash_delta,
                    "fees": 0.0,
                    "slippage": 0.0,
                    "slippage_bps": 0.0,
                    "slippage_cost": 0.0,
                    "session_date": exec_date,
                    "executed_at": now_utc,
                },
                upsert=True,
            )
        else:
            db.executions.delete_one({"strategy_id": strategy_id, "mode": mode, "exec_id": rec_exec_id})

        # 6. Update strategies + daily_nav strictly to broker truth
        strat_updates: Dict[str, Any] = {
            "cash": live_cash,
            "holdings_val": live_holdings_val,
            "current_nav": live_nav,
            "open_positions_count": len(projected_positions),
            "reconciled_at": now_utc,
            "last_reconciled_date": exec_date,
        }
        portfolio_slots = int(strat_doc.get("portfolio_size") or len(projected_positions))
        if len(projected_positions) >= portfolio_slots:
            strat_updates["catchup_eligible"] = False
            strat_updates["is_catchup_session"] = False
        db.strategies.update_one(
            {"strategy_id": strategy_id, "mode": mode},
            {"$set": strat_updates},
        )
        db.daily_nav.replace_one(
            {"strategy_id": strategy_id, "mode": mode, "date": exec_date},
            {
                "strategy_id": strategy_id,
                "mode": mode,
                "date": exec_date,
                "cash": live_cash,
                "holdings_val": live_holdings_val,
                "nav": live_nav,
                "open_positions_count": len(projected_positions),
                "updated_at": now_utc,
            },
            upsert=True,
        )

    telegram_text = format_reconciliation_telegram(
        strategy_id=strategy_id,
        exec_date=exec_date,
        summary=summary,
        audit_rows=audit_rows,
        applied=apply,
    )

    return {
        "applied": bool(apply),
        "backup_path": backup_path_str,
        "audit_rows": audit_rows,
        "projected_positions": list(projected_positions.values()),
        "summary": summary,
        "telegram_text": telegram_text,
    }
