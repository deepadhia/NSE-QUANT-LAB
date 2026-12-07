"""
dashboard.py -- Read-only portfolio snapshot for the tracking dashboard.

Reads ONLY the collections the paper engine already maintains (`strategies`, `positions`,
`daily_nav`, `trades`, `orders`); it never writes and never fetches prices. "Current" prices
are therefore the `last_close` stored on each position by the last post-market pipeline run,
and the page says so.

Valuation is recomputed from the live books (cash + shares * last_close), not copied from a
stored NAV, so the page can never silently show a stale headline number. The date of the
newest `daily_nav` row is reported next to it so the viewer can see how fresh the marks are.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

VALID_MODES = ("paper", "real")


def _num(value: Any) -> Optional[float]:
    """Finite float or None. Never turns missing/garbage data into a silent 0."""
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _position_row(
    doc: Dict[str, Any],
    pending_by_sym: Optional[Dict[str, Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    shares = int(_num(doc.get("shares")) or 0)
    entry_px = _num(doc.get("entry_fill_price"))
    if entry_px is None or entry_px <= 0:
        entry_px = _num(doc.get("entry_price"))
    last_close = _num(doc.get("last_close"))

    # A stored market value can be stale after a share-count or price update.
    market_value = shares * last_close if last_close is not None else None
    outlay = _num(doc.get("entry_outlay"))
    if outlay is None and entry_px is not None:
        outlay = shares * entry_px

    pnl = market_value - outlay if market_value is not None and outlay is not None else None

    gain_pct = None
    if entry_px and last_close is not None and entry_px > 0:
        gain_pct = (last_close / entry_px - 1.0) * 100.0

    peak_px = _num(doc.get("peak_price"))

    peak_gain_pct = None
    if entry_px and peak_px is not None and entry_px > 0:
        peak_gain_pct = (peak_px / entry_px - 1.0) * 100.0

    stop_px = _num(doc.get("stop_loss_price"))
    stop_buf = _num(doc.get("stop_buffer_pct"))
    if (
        stop_buf is None
        and stop_px is not None
        and last_close is not None
        and last_close > 0
    ):
        stop_buf = round(((last_close - stop_px) / last_close) * 100.0, 2)

    sym = doc.get("symbol")
    pending = (pending_by_sym or {}).get(sym)

    return {
        "symbol": sym,
        "shares": shares,
        "entry_date": doc.get("entry_date"),
        "entry_price": entry_px,
        "last_close": last_close,
        "peak_price": peak_px,
        "peak_gain_pct": peak_gain_pct,
        "gain_pct": gain_pct,
        "pnl": pnl,
        "market_value": market_value,
        "days_held": doc.get("days_held"),
        "stop_loss_price": stop_px,
        "stop_buffer_pct": stop_buf,
        "pending_order": pending,
    }


def _trade_row(doc: Dict[str, Any], price_bars=None) -> Dict[str, Any]:
    # TradeModel.return_pct is already in percentage points. Guessing its unit
    # from magnitude turns a +1.25% return into +125%.
    ret_pct = _num(doc.get("return_pct"))
    entry_px = _num(doc.get("entry_price"))
    peak_px = _num(doc.get("peak_price"))
    peak_source = (doc.get("peak_source") or "RECORDED_POSITION_HIGH") if peak_px is not None else None
    if peak_px is None and price_bars is not None:
        entry_date = str(doc.get("entry_date") or "")[:10]
        exit_date = str(doc.get("exit_date") or "")[:10]
        if entry_date and exit_date and entry_date < exit_date:
            # Legacy trades did not persist the peak. An EOD high is an
            # estimate: the entry-day high could precede the 09:16 fill.
            bars = price_bars.find(
                {"symbol": doc.get("symbol"), "date": {"$gte": entry_date, "$lt": exit_date}}
            )
            highs = [_num(bar.get("high")) for bar in bars]
            highs = [value for value in highs if value is not None and value > 0]
            if highs:
                peak_px = max(highs + ([entry_px] if entry_px is not None and entry_px > 0 else []))
                peak_source = "DAILY_HIGH_ESTIMATE"

    peak_gain_pct = (
        (peak_px / entry_px - 1.0) * 100.0
        if peak_px is not None and entry_px is not None and entry_px > 0
        else None
    )

    return {
        "symbol": doc.get("symbol"),
        "entry_date": doc.get("entry_date"),
        "entry_price": entry_px,
        "exit_date": doc.get("exit_date"),
        "exit_price": _num(doc.get("exit_price")),
        "shares": int(_num(doc.get("shares")) or 0),
        "hold_days": doc.get("hold_days"),
        "gross_pnl": _num(doc.get("gross_pnl")),
        "net_pnl": _num(doc.get("net_pnl")),
        "return_pct": ret_pct,
        "peak_price": peak_px,
        "peak_gain_pct": peak_gain_pct,
        "peak_source": peak_source,
        "exit_reason": doc.get("exit_reason") or "EXIT",
    }


def _order_row(
    doc: Dict[str, Any],
    target_alloc: Optional[float] = None,
    limit_cap_pct: float = 0.02,
    slip_fees_pct: float = 0.003,
) -> Dict[str, Any]:
    """Format a pending order document, deriving the +2% buy limit cap and estimated slot shares."""
    action = doc.get("action") or doc.get("side") or "BUY"
    shares = int(_num(doc.get("shares")) or 0)
    price = _num(doc.get("price"))
    limit_price = None
    est_shares: Optional[int] = shares if shares > 0 else None
    if action == "BUY" and price is not None and price > 0:
        limit_price = round(price * (1.0 + limit_cap_pct), 2)
        if shares == 0 and target_alloc is not None and target_alloc > 0:
            denom = price * (1.0 + slip_fees_pct)
            if denom > 0:
                est_shares = int(target_alloc // denom)
    return {
        "order_id": doc.get("order_id"),
        "symbol": doc.get("symbol"),
        "action": action,
        "shares": shares,
        "est_shares": est_shares,
        "price": price,
        "limit_price": limit_price,
        "order_type": doc.get("order_type") or "MARKET_OPEN",
        "status": doc.get("status"),
        "reason": doc.get("reason") or "-",
        "signal_date": doc.get("signal_date"),
    }


def _execution_row(doc: Dict[str, Any]) -> Dict[str, Any]:
    action = doc.get("action")
    raw_px = _num(doc.get("raw_price"))
    fill_px = _num(doc.get("fill_price"))
    if action == "RECONCILE_ADJ":
        raw_px = None
        fill_px = None
    return {
        "session_date": doc.get("session_date") or str(doc.get("executed_at") or "")[:10],
        "symbol": "Cash Adj (Dhan)" if doc.get("symbol") == "CASH_ADJ" else doc.get("symbol"),
        "action": "SYNC ADJ" if action == "RECONCILE_ADJ" else action,
        "shares": int(_num(doc.get("shares")) or 0),
        "raw_price": raw_px,
        "fill_price": fill_px,
        "fill_type": doc.get("fill_type"),
        "fees": _num(doc.get("fees")),
        "net_cash": _num(doc.get("net_cash")),
    }


def _strategy_block(db, sdoc: Dict[str, Any], mode: str) -> Dict[str, Any]:
    sid = sdoc["strategy_id"]

    pos_docs = list(db.positions.find({"strategy_id": sid, "mode": mode}))
    rows = [_position_row(p) for p in pos_docs]

    trades_col = getattr(db, "trades", None)
    closed_trades = []
    if trades_col is not None:
        t_docs = list(trades_col.find({"strategy_id": sid, "mode": mode}))
        t_docs.sort(key=lambda t: str(t.get("exit_date") or ""), reverse=True)
        price_bars = getattr(db, "upstox_fulltier_daily", None)
        closed_trades = [_trade_row(t, price_bars) for t in t_docs[:20]]

    executions_col = getattr(db, "executions", None)
    recent_executions = []
    if executions_col is not None:
        e_docs = list(executions_col.find({"strategy_id": sid, "mode": mode})
                      .sort("executed_at", -1).limit(20))
        recent_executions = [_execution_row(e) for e in e_docs]

    unpriced = [r["symbol"] for r in rows if r["market_value"] is None]
    holdings = sum(r["market_value"] for r in rows) if not unpriced else None
    pnl_total = sum(r["pnl"] for r in rows) if all(r["pnl"] is not None for r in rows) else None

    cash = _num(sdoc.get("cash"))
    nav_rows = list(
        db.daily_nav.find({"strategy_id": sid, "mode": mode})
        .sort("date", -1)
        .limit(1)
    )
    last_nav = nav_rows[0] if nav_rows else None
    if cash is None and last_nav is not None:
        cash = _num(last_nav.get("cash"))

    initial = _num(sdoc.get("initial_capital"))
    total = (cash + holdings) if cash is not None and holdings is not None else None

    portfolio_size = _num(sdoc.get("portfolio_size"))
    target_alloc = (
        (total / portfolio_size)
        if (total is not None and portfolio_size is not None and portfolio_size > 0)
        else None
    )
    limit_cap_pct = _num(sdoc.get("limit_cap_pct"))
    if limit_cap_pct is None:
        limit_cap_pct = 0.02
    slip_pct = _num(sdoc.get("slippage_pct"))
    fees_buf_pct = _num(sdoc.get("fees_buffer_pct"))
    slip_fees_pct = (0.001 if slip_pct is None else slip_pct) + (0.002 if fees_buf_pct is None else fees_buf_pct)

    orders_col = getattr(db, "orders", None)
    pending_orders = []
    pending_by_sym = {}
    if orders_col is not None:
        o_docs = list(orders_col.find({"strategy_id": sid, "mode": mode, "status": "PENDING_OPEN"}))
        for o in o_docs:
            row = _order_row(
                o,
                target_alloc=target_alloc,
                limit_cap_pct=limit_cap_pct,
                slip_fees_pct=slip_fees_pct,
            )
            pending_orders.append(row)
            if row.get("symbol"):
                pending_by_sym[row["symbol"]] = row
    for r in rows:
        r["pending_order"] = pending_by_sym.get(r["symbol"])
    ret_pct = (
        ((total / initial - 1.0) * 100.0)
        if (total is not None and initial)
        else None
    )

    for r in rows:
        r["weight_pct"] = (
            (r["market_value"] / total * 100.0)
            if (total and r["market_value"] is not None)
            else None
        )
    rows.sort(key=lambda r: (r["gain_pct"] is None, -(r["gain_pct"] or 0.0)))

    realized = _num(sdoc.get("realized_pnl"))
    if trades_col is not None:
        amounts = [_num(t.get("net_pnl")) for t in t_docs]
        realized = sum(amounts) if all(a is not None for a in amounts) else None

    total_pnl = None
    if realized is not None and pnl_total is not None:
        total_pnl = realized + pnl_total

    is_live = bool(sdoc.get("is_live") or sid.startswith("live_") or mode == "real")

    return {
        "strategy_id": sid,
        "name": sdoc.get("name") or sid,
        "status": sdoc.get("status", "ACTIVE"),
        "is_live": is_live,
        "execution_mode": sdoc.get("execution_mode", "open_only"),
        "sizing_basis": sdoc.get("sizing_basis", "open"),
        "portfolio_size": int(portfolio_size) if portfolio_size is not None else None,
        "max_entry_price": _num(sdoc.get("max_entry_price")),
        "last_reconciled_date": sdoc.get("last_reconciled_date"),
        "initial_capital": initial,
        "cash": cash,
        "cash_pct": (cash / total * 100.0)
        if (cash is not None and total)
        else None,
        "holdings_value": holdings,
        "total_value": total,
        "return_pct": ret_pct,
        "unrealized_pnl": pnl_total,
        "realized_pnl": realized,
        "total_pnl": total_pnl,
        "open_positions": len(rows),
        "last_nav_date": last_nav.get("date") if last_nav else None,
        "last_signal_date": sdoc.get("last_signal_date"),
        "last_execution_date": sdoc.get("last_execution_date"),
        "unpriced_symbols": unpriced,
        "positions": rows,
        "closed_trades": closed_trades,
        "closed_trades_count": len(t_docs) if trades_col is not None else 0,
        "recent_executions": recent_executions,
        "pending_orders": pending_orders,
    }


def build_snapshot(db, mode: str = "paper") -> Dict[str, Any]:
    """Whole-dashboard payload (JSON-serialisable). `db` needs .strategies/.positions/.daily_nav."""
    if mode not in VALID_MODES:
        raise ValueError(f"mode must be one of {VALID_MODES}, got {mode!r}")

    sdocs = [
        s for s in db.strategies.find({"mode": mode}) if s.get("strategy_id")
    ]
    blocks = [_strategy_block(db, s, mode) for s in sdocs]
    # Live accounts first, then other ACTIVE strategies, paused next, archived last, then by id.
    blocks.sort(
        key=lambda b: (
            b["status"] == "ARCHIVED",
            b["status"] != "ACTIVE",
            not b.get("is_live", False),
            b["strategy_id"],
        )
    )
    visible = [
        b
        for b in blocks
        if b["status"] != "ARCHIVED"
        or b["open_positions"] > 0
        or len(b.get("closed_trades", [])) > 0
    ]

    def _sum(key: str) -> Optional[float]:
        vals = [b[key] for b in visible if b.get(key) is not None]
        return sum(vals) if vals else None

    total = _sum("total_value") if all(b["total_value"] is not None for b in visible) else None
    holdings_total = _sum("holdings_value") if all(b["holdings_value"] is not None for b in visible) else None
    initial = _sum("initial_capital")
    realized_sum = _sum("realized_pnl") if all(b["realized_pnl"] is not None for b in visible) else None
    unrealized_sum = _sum("unrealized_pnl") if all(b["unrealized_pnl"] is not None for b in visible) else None
    total_pnl_sum = None
    if realized_sum is not None and unrealized_sum is not None and all(b["total_pnl"] is not None for b in visible):
        total_pnl_sum = realized_sum + unrealized_sum

    totals = {
        "initial_capital": initial,
        "cash": _sum("cash"),
        "holdings_value": holdings_total,
        "total_value": total,
        "realized_pnl": realized_sum,
        "unrealized_pnl": unrealized_sum,
        "total_pnl": total_pnl_sum,
        "open_positions": sum(b["open_positions"] for b in visible),
        "closed_trades_count": sum(
            b["closed_trades_count"] for b in visible
        ),
        "pending_orders_count": sum(
            len(b.get("pending_orders", [])) for b in visible
        ),
        "return_pct": ((total / initial - 1.0) * 100.0)
        if (total is not None and initial)
        else None,
    }
    return {
        "mode": mode,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "totals": totals,
        "strategies": visible,
    }


PAGE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NSE Quant Lab - Portfolio</title>
<style>
:root{--bg:#0d1117;--card:#161b22;--card-soft:#1c222b;--line:#28313d;--fg:#e6edf3;--mut:#8b949e;--up:#3fb950;--down:#f85149;--warn:#d29922;--accent:#58a6ff}
@media (prefers-color-scheme:light){:root{--bg:#f5f7fa;--card:#fff;--card-soft:#f8fafc;--line:#d8dee6;--fg:#1b2430;--mut:#5d6b7c;--up:#1a7f37;--down:#cf222e;--warn:#9a6700;--accent:#0969da}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1280px;margin:0 auto;padding:18px 16px 32px}
.topbar{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;flex-wrap:wrap;margin-bottom:14px}
h1{font-size:20px;margin:0 0 3px;letter-spacing:-.01em}
.sub{color:var(--mut);font-size:12px}
.filters{display:flex;gap:6px;flex-wrap:wrap}
.fbtn{background:var(--card);color:var(--mut);border:1px solid var(--line);border-radius:999px;padding:5px 12px;font-size:12px;font-weight:500;cursor:pointer}
.fbtn.active{background:var(--accent);border-color:var(--accent);color:#fff}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:16px}
.card.live{border-color:rgba(63,185,80,.55);box-shadow:0 0 0 1px rgba(63,185,80,.15) inset}
.card-head{display:flex;justify-content:space-between;align-items:flex-start;gap:10px;flex-wrap:wrap;margin-bottom:12px}
.card h2{font-size:16px;margin:0;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.badge{font-size:11px;color:var(--mut);border:1px solid var(--line);border-radius:999px;padding:2px 9px;font-weight:500}
.badge.live{color:var(--up);border-color:rgba(63,185,80,.5);background:rgba(63,185,80,.14);font-weight:700}
.badge.mode{color:var(--accent);border-color:rgba(88,166,255,.35);background:rgba(88,166,255,.08)}
.badge.exit{color:var(--down);border-color:var(--down);background:rgba(248,81,73,.12);font-weight:600}
.badge.buy{color:var(--up);border-color:var(--up);background:rgba(63,185,80,.12);font-weight:600}
.badge.warn{color:var(--warn);border-color:var(--warn);background:rgba(210,153,34,.12);font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:8px;margin-bottom:14px}
.kpi{background:var(--card-soft);border:1px solid var(--line);border-radius:8px;padding:8px 10px}
.kpi .l{color:var(--mut);font-size:10.5px;text-transform:uppercase;letter-spacing:.05em;margin-bottom:2px}
.kpi .v{font-size:15px;font-weight:600;font-variant-numeric:tabular-nums}
.sect-title{font-size:11.5px;font-weight:700;color:var(--mut);text-transform:uppercase;letter-spacing:.05em;margin:14px 0 8px}
details.sect-box{margin-top:10px;border:1px solid var(--line);border-radius:8px;padding:8px 12px;background:var(--card-soft)}
details.sect-box summary{cursor:pointer;font-size:12px;font-weight:600;color:var(--mut);text-transform:uppercase;letter-spacing:.04em;user-select:none}
details.sect-box[open] summary{margin-bottom:8px;color:var(--fg)}
.tw{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;margin-bottom:4px;font-size:13px}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--mut);font-weight:600;font-size:11.5px;text-align:right;cursor:pointer;user-select:none}
tbody tr:hover{background:rgba(139,152,168,.08)}
td{text-align:right}
th:first-child,td:first-child{text-align:left;font-weight:600}
.up{color:var(--up)}.down{color:var(--down)}.warn{color:var(--warn)}.mut{color:var(--mut)}
.note{color:var(--mut);font-size:12px;margin-top:6px}
#err{display:none;border:1px solid var(--down);color:var(--down);border-radius:8px;padding:10px;margin-bottom:14px}
</style>
</head>
<body>
<main>
<div class="topbar">
  <div>
    <h1>NSE Quant Lab - Portfolio tracker</h1>
    <div class="sub" id="meta">loading...</div>
  </div>
  <div class="filters" id="filters">
    <button class="fbtn active" data-filter="all">All Strategies</button>
    <button class="fbtn" data-filter="live">🟢 Live Only</button>
    <button class="fbtn" data-filter="paper">🧪 Forward / Paper Models</button>
  </div>
</div>
<div id="err"></div>
<div id="root"></div>
<div class="note">Read-only view of the database. "Last close" is the price stored by the last post-market pipeline run
(about 18:00 IST on trading days), not a live quote. Peak is the highest intraday high reached since entry.
Stop cushion = distance above structural stop-loss (amber warning when &le; 2.5%). Gain % = last close vs entry fill price.
P&amp;L = market value minus entry outlay. Realised P&amp;L comes from closed trade ledgers.</div>
</main>
<script>
const MODE = new URLSearchParams(location.search).get("mode") === "real" ? "real" : "paper";
const inr = v => v == null ? "-" : v.toLocaleString("en-IN", {maximumFractionDigits: 0});
const px  = v => v == null ? "-" : v.toLocaleString("en-IN", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const pct = v => v == null ? "-" : (v >= 0 ? "+" : "") + v.toFixed(2) + "%";
const cls = v => v == null ? "mut" : (v > 0 ? "up" : (v < 0 ? "down" : ""));
const sortState = {};
let activeFilter = "all";
document.getElementById("filters").addEventListener("click", ev => {
  const btn = ev.target.closest(".fbtn");
  if (!btn) return;
  activeFilter = btn.dataset.filter || "all";
  for (const b of document.querySelectorAll(".fbtn")) b.classList.toggle("active", b === btn);
  if (window.__data) render(window.__data);
});

function el(tag, props, ...kids) {
  const e = document.createElement(tag);
  if (props) for (const [k, v] of Object.entries(props)) { if (k === "class") e.className = v; else e[k] = v; }
  for (const k of kids) if (k != null) e.append(k);
  return e;
}
function kpi(label, text, c) {
  return el("div", {class: "kpi"}, el("div", {class: "l"}, label), el("div", {class: "v " + (c || "")}, text));
}

const POS_COLS = [
  ["symbol", "Symbol", r => r.symbol, null, true],
  ["shares", "Shares", r => r.shares.toLocaleString("en-IN"), null],
  ["entry_date", "Entry date", r => r.entry_date || "-", null],
  ["entry_price", "Entry price", r => px(r.entry_price), null],
  ["last_close", "Last close", r => px(r.last_close), null],
  ["peak_price", "Peak (high)", r => px(r.peak_price), null],
  ["peak_gain_pct", "Peak %", r => pct(r.peak_gain_pct), r => cls(r.peak_gain_pct)],
  ["gain_pct", "Gain %", r => pct(r.gain_pct), r => cls(r.gain_pct)],
  ["pnl", "P&L (Rs)", r => (r.pnl == null ? "-" : (r.pnl >= 0 ? "+" : "") + inr(r.pnl)), r => cls(r.pnl)],
  ["stop_loss_price", "Stop loss", r => px(r.stop_loss_price), null],
  ["stop_buffer_pct", "Stop cushion", r => (r.stop_buffer_pct == null ? "-" : (r.stop_buffer_pct <= 2.5 ? "⚠️ " : "") + r.stop_buffer_pct.toFixed(1) + "%"), r => (r.stop_buffer_pct != null && r.stop_buffer_pct <= 2.5 ? "warn" : "")],
  ["market_value", "Value (Rs)", r => inr(r.market_value), null],
  ["weight_pct", "Weight", r => r.weight_pct == null ? "-" : r.weight_pct.toFixed(1) + "%", null],
  ["days_held", "Days", r => r.days_held == null ? "-" : String(r.days_held), null],
];

function posTable(s) {
  const key = sortState[s.strategy_id] || {k: "gain_pct", dir: -1};
  const rows = s.positions.slice().sort((a, b) => {
    const x = a[key.k], y = b[key.k];
    if (x == null && y == null) return 0;
    if (x == null) return 1;
    if (y == null) return -1;
    return (x < y ? -1 : x > y ? 1 : 0) * key.dir;
  });
  const head = el("tr");
  for (const [k, label] of POS_COLS) {
    const th = el("th", null, label + (key.k === k ? (key.dir > 0 ? " ^" : " v") : ""));
    th.onclick = () => { sortState[s.strategy_id] = {k, dir: key.k === k ? -key.dir : -1}; render(window.__data); };
    head.append(th);
  }
  const tb = el("tbody");
  for (const r of rows) {
    const tr = el("tr");
    for (const [k, , f, c, isSym] of POS_COLS) {
      if (isSym) {
        const td = el("td", null, r.symbol);
        if (r.pending_order) {
          const act = r.pending_order.action || "SELL";
          const rsn = r.pending_order.reason || "EXIT";
          const bClass = act === "SELL" ? "badge exit" : "badge buy";
          const text = act === "SELL" ? ("🛑 EXIT (" + rsn + ")") : "🟢 BUY";
          td.append(" ", el("span", {class: bClass, title: "Triggered at EOD, queued for next open"}, text));
        }
        tr.append(td);
      } else {
        tr.append(el("td", {class: c ? c(r) : ""}, f(r)));
      }
    }
    tb.append(tr);
  }
  return el("div", {class: "tw"}, el("table", null, el("thead", null, head), tb));
}

const ORDER_COLS = [
  ["symbol", "Symbol", r => r.symbol, null],
  ["action", "Action", r => r.action, r => r.action === "SELL" ? "down" : "up"],
  ["shares", "Shares / Est.", r => r.shares ? r.shares.toLocaleString("en-IN") : (r.est_shares != null ? "~" + r.est_shares.toLocaleString("en-IN") : "-"), null],
  ["price", "Signal Close", r => px(r.price), null],
  ["limit_price", "Max Limit (+2%)", r => r.limit_price != null ? px(r.limit_price) : "-", null],
  ["reason", "Reason", r => r.reason || "-", null],
  ["signal_date", "Signal Date", r => r.signal_date || "-", null],
  ["timing", "Execution Timing", () => "Queued for next Open (09:16 IST)", () => "warn"],
];

function pendingOrdersTable(orders) {
  const head = el("tr");
  for (const [, label] of ORDER_COLS) head.append(el("th", null, label));
  const tb = el("tbody");
  for (const r of orders) {
    const tr = el("tr");
    for (const [, , f, c] of ORDER_COLS) tr.append(el("td", {class: c ? c(r) : ""}, f(r)));
    tb.append(tr);
  }
  return el("div", {class: "tw"}, el("table", null, el("thead", null, head), tb));
}

const TRADE_COLS = [
  ["symbol", "Symbol", r => r.symbol, null],
  ["exit_date", "Exit Date", r => r.exit_date || "-", null],
  ["exit_price", "Exit Price", r => px(r.exit_price), null],
  ["shares", "Shares", r => r.shares.toLocaleString("en-IN"), null],
  ["entry_date", "Entry Date", r => r.entry_date || "-", null],
  ["entry_price", "Entry Price", r => px(r.entry_price), null],
  ["peak_price", "Peak high", r => px(r.peak_price), null],
  ["peak_gain_pct", "Peak %", r => pct(r.peak_gain_pct), r => cls(r.peak_gain_pct)],
  ["peak_source", "Peak source", r => r.peak_source === "DAILY_HIGH_ESTIMATE" ? "EOD estimate" : (r.peak_source ? "Held high" : "-"), r => r.peak_source === "DAILY_HIGH_ESTIMATE" ? "warn" : "mut"],
  ["hold_days", "Days", r => r.hold_days == null ? "-" : String(r.hold_days), null],
  ["net_pnl", "Net P&L (Rs)", r => (r.net_pnl == null ? "-" : (r.net_pnl >= 0 ? "+" : "") + inr(r.net_pnl)), r => cls(r.net_pnl)],
  ["return_pct", "Return %", r => pct(r.return_pct), r => cls(r.return_pct)],
  ["exit_reason", "Exit Reason", r => r.exit_reason || "EXIT", null],
];

const EXEC_COLS = [
  ["session_date", "Session", r => r.session_date || "-", null],
  ["symbol", "Symbol", r => r.symbol || "-", null],
  ["action", "Side", r => r.action || "-", r => r.action === "SELL" ? "down" : "up"],
  ["shares", "Shares", r => r.shares.toLocaleString("en-IN"), null],
  ["raw_price", "Open / quote", r => px(r.raw_price), null],
  ["fill_price", "Model fill", r => px(r.fill_price), null],
  ["fees", "Fees (Rs)", r => px(r.fees), null],
  ["net_cash", "Cash change (Rs)", r => inr(r.net_cash), r => cls(r.net_cash)],
];

function executionTable(executions) {
  const head = el("tr");
  for (const [, label] of EXEC_COLS) head.append(el("th", null, label));
  const tb = el("tbody");
  for (const r of executions) {
    const tr = el("tr");
    for (const [, , f, c] of EXEC_COLS) tr.append(el("td", {class: c ? c(r) : ""}, f(r)));
    tb.append(tr);
  }
  return el("div", {class: "tw"}, el("table", null, el("thead", null, head), tb));
}

function closedTradesTable(trades) {
  const head = el("tr");
  for (const [, label] of TRADE_COLS) head.append(el("th", null, label));
  const tb = el("tbody");
  for (const r of trades) {
    const tr = el("tr");
    for (const [, , f, c] of TRADE_COLS) tr.append(el("td", {class: c ? c(r) : ""}, f(r)));
    tb.append(tr);
  }
  return el("div", {class: "tw"}, el("table", null, el("thead", null, head), tb));
}

function render(d) {
  window.__data = d;
  const root = document.getElementById("root");
  root.replaceChildren();
  const visible = d.strategies.filter(s => {
    if (activeFilter === "live") return !!s.is_live;
    if (activeFilter === "paper") return !s.is_live;
    return true;
  });
  const t = d.totals;
  const sum = el("div", {class: "card"},
    el("div", {class: "card-head"}, el("h2", null, "Overview (" + d.mode.toUpperCase() + ")", el("span", {class: "badge"}, d.strategies.length + " strategies"))),
    el("div", {class: "kpis"},
      kpi("Total Value", "₹" + inr(t.total_value)),
      kpi("Cash", "₹" + inr(t.cash)),
      kpi("Holdings", "₹" + inr(t.holdings_value)),
      kpi("Return", pct(t.return_pct), cls(t.return_pct)),
      kpi("Realised P&L", "₹" + inr(t.realized_pnl), cls(t.realized_pnl)),
      kpi("Unrealised P&L", "₹" + inr(t.unrealized_pnl), cls(t.unrealized_pnl)),
      kpi("Total P&L", "₹" + inr(t.total_pnl), cls(t.total_pnl)),
      kpi("Positions", String(t.open_positions)),
      kpi("Queued", String(t.pending_orders_count || 0)),
      kpi("Closed", String(t.closed_trades_count || 0))));
  root.append(sum);

  for (const s of visible) {
    const badges = [el("span", {class: "badge"}, s.strategy_id), el("span", {class: "badge"}, s.status)];
    if (s.is_live) badges.unshift(el("span", {class: "badge live"}, "🟢 LIVE · DHAN SYNCED"));
    if (s.execution_mode === "day_limit") badges.push(el("span", {class: "badge mode"}, "Pre-Open DAY Limit"));
    if (s.sizing_basis === "prev_close") badges.push(el("span", {class: "badge mode"}, "PrevClose Sizing"));
    if (s.max_entry_price != null) badges.push(el("span", {class: "badge"}, "< ₹" + inr(s.max_entry_price)));

    const slotText = s.portfolio_size ? (s.open_positions + " / " + s.portfolio_size) : String(s.open_positions);
    const h = el("h2", null, s.is_live ? "Live Small-Cap Momentum (₹50k · 10 Slots)" : s.name, ...badges);
    const k = el("div", {class: "kpis"},
      kpi("NAV / Equity", "₹" + inr(s.total_value)),
      kpi("Cash", "₹" + inr(s.cash) + (s.cash_pct == null ? "" : " (" + s.cash_pct.toFixed(1) + "%)")),
      kpi("Holdings", "₹" + inr(s.holdings_value)),
      kpi("Net Return", pct(s.return_pct), cls(s.return_pct)),
      kpi("Realised P&L", "₹" + inr(s.realized_pnl), cls(s.realized_pnl)),
      kpi("Unrealised P&L (Net)", "₹" + inr(s.unrealized_pnl), cls(s.unrealized_pnl)),
      kpi("Total P&L", "₹" + inr(s.total_pnl), cls(s.total_pnl)),
      kpi("Slots Filled", slotText),
      kpi("Closed Exits", String(s.closed_trades_count)),
      kpi("Last EOD", s.last_nav_date || "-"),
      kpi(s.last_reconciled_date ? "Dhan Synced" : "Last Exec", s.last_reconciled_date || s.last_execution_date || "-"));
    const card = el("div", {class: s.is_live ? "card live" : "card"}, el("div", {class: "card-head"}, h), k);

    if (s.unpriced_symbols.length)
      card.append(el("div", {class: "warn"}, "Valuation unavailable: no last close for " + s.unpriced_symbols.join(", ")));

    card.append(el("div", {class: "sect-title"}, "Open Positions (" + s.positions.length + ")"));
    card.append(s.positions.length ? posTable(s) : el("div", {class: "mut"}, "No open positions - all cash."));

    if (s.pending_orders && s.pending_orders.length) {
      card.append(el("div", {class: "sect-title"}, "Queued Orders For Next Open (" + s.pending_orders.length + ")"));
      card.append(pendingOrdersTable(s.pending_orders));
    }

    if (s.recent_executions && s.recent_executions.length) {
      const detExec = el("details", {class: "sect-box"},
        el("summary", null, "Recent Executions (" + s.recent_executions.length + ")"),
        executionTable(s.recent_executions),
        el("div", {class: "note"}, s.is_live ? "Includes broker reconciliation adjustment rows alongside morning executions." : "Model fills and fees from the execution ledger."));
      card.append(detExec);
    }

    if (s.closed_trades && s.closed_trades.length) {
      const detTr = el("details", {class: "sect-box"},
        el("summary", null, "Recent Exits / Closed Trades (" + s.closed_trades.length + ")"),
        closedTradesTable(s.closed_trades),
        el("div", {class: "note"}, "Peak high is the highest recorded held-session daily high. Return % is net trade return after costs."));
      card.append(detTr);
    }

    root.append(card);
  }
  document.getElementById("meta").textContent = "Updated " + new Date(d.generated_at).toLocaleString("en-IN") + " · auto-refresh every 60s";
}

async function load() {
  const err = document.getElementById("err");
  try {
    const r = await fetch("api/portfolio?mode=" + MODE, {cache: "no-store"});
    if (!r.ok) throw new Error("HTTP " + r.status + ": " + (await r.text()).slice(0, 200));
    render(await r.json());
    err.style.display = "none";
  } catch (e) {
    err.textContent = "Could not load data: " + e.message;
    err.style.display = "block";
  }
}
load();
setInterval(load, 60000);
</script>
</body>
</html>
"""
