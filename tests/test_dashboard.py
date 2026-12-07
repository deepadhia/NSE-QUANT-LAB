import base64
import json
import os
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts")))

from nse_quant_lab.dashboard import build_snapshot
import run_dashboard
from test_paper import InMemoryCollection


class FakeDb:
    def __init__(self):
        self.strategies = InMemoryCollection()
        self.positions = InMemoryCollection()
        self.daily_nav = InMemoryCollection()
        self.trades = InMemoryCollection()
        self.orders = InMemoryCollection()
        self.executions = InMemoryCollection()


def _seed():
    db = FakeDb()
    db.strategies.docs += [
        {"strategy_id": "A", "mode": "paper", "name": "Strat A", "status": "ACTIVE", "initial_capital": 1_000_000.0, "cash": 400_000.0},
        {"strategy_id": "B", "mode": "paper", "name": "Strat B", "status": "ACTIVE", "initial_capital": 500_000.0, "cash": 500_000.0},
        {"strategy_id": "OLD", "mode": "paper", "name": "Old", "status": "ARCHIVED", "initial_capital": 100.0, "cash": 100.0},
        {"strategy_id": "R", "mode": "real", "name": "Real", "status": "ACTIVE", "initial_capital": 1.0, "cash": 1.0},
    ]
    db.positions.docs += [
        # stored market_value is deliberately stale: the page must re-derive shares * last_close
        {"strategy_id": "A", "mode": "paper", "symbol": "WIN", "shares": 100, "entry_price": 99.0, "entry_fill_price": 100.0,
         "entry_date": "2026-10-01", "entry_outlay": 10_010.0, "last_close": 120.0, "market_value": 1.0, "unrealized_pnl": 0.0},
        {"strategy_id": "A", "mode": "paper", "symbol": "LOSE", "shares": 50, "entry_price": 200.0,
         "entry_date": "2026-10-05", "last_close": 180.0},
        {"strategy_id": "A", "mode": "paper", "symbol": "NOPX", "shares": 10, "entry_price": 50.0, "entry_date": "2026-10-06"},
        {"strategy_id": "R", "mode": "real", "symbol": "ZZ", "shares": 1, "entry_price": 1.0, "last_close": 1.0},
    ]
    db.daily_nav.docs.append({"strategy_id": "A", "mode": "paper", "date": "2026-11-07", "nav": 1.0, "cash": 1.0})
    return db


def test_snapshot_values_are_rederived_and_hand_checkable():
    db = _seed()
    db.positions.docs = [p for p in db.positions.docs if p.get("symbol") != "NOPX"]
    snap = build_snapshot(db, "paper")
    a = next(s for s in snap["strategies"] if s["strategy_id"] == "A")
    win = next(p for p in a["positions"] if p["symbol"] == "WIN")
    lose = next(p for p in a["positions"] if p["symbol"] == "LOSE")

    assert win["market_value"] == 12_000.0                       # 100 * 120, not the stale stored 1.0
    assert win["entry_price"] == 100.0                           # entry_fill_price preferred over entry_price
    assert win["gain_pct"] == pytest.approx(20.0)
    assert win["pnl"] == pytest.approx(12_000.0 - 10_010.0)      # net of entry fees
    assert lose["entry_price"] == 200.0                          # falls back to entry_price
    assert lose["gain_pct"] == pytest.approx(-10.0)
    assert lose["pnl"] == pytest.approx(50 * 180.0 - 50 * 200.0)

    assert a["holdings_value"] == pytest.approx(12_000.0 + 9_000.0)
    assert a["total_value"] == pytest.approx(400_000.0 + 21_000.0)
    assert a["cash_pct"] == pytest.approx(400_000.0 / 421_000.0 * 100.0)
    assert a["return_pct"] == pytest.approx((421_000.0 / 1_000_000.0 - 1) * 100.0)
    assert a["last_nav_date"] == "2026-11-07"
    assert win["weight_pct"] == pytest.approx(12_000.0 / 421_000.0 * 100.0)
    assert [p["symbol"] for p in a["positions"]][0] == "WIN"     # best gain first, unpriced last
    assert a["positions"][-1]["symbol"] == "LOSE"


def test_missing_price_is_flagged_not_zeroed():
    a = next(s for s in build_snapshot(_seed(), "paper")["strategies"] if s["strategy_id"] == "A")
    nopx = next(p for p in a["positions"] if p["symbol"] == "NOPX")
    assert nopx["last_close"] is None and nopx["gain_pct"] is None and nopx["market_value"] is None
    assert a["unpriced_symbols"] == ["NOPX"]
    assert a["holdings_value"] is None and a["total_value"] is None
    assert a["return_pct"] is None and a["unrealized_pnl"] is None
    assert build_snapshot(_seed(), "paper")["totals"]["total_value"] is None


def test_missing_peak_is_not_fabricated_from_last_close():
    a = next(s for s in build_snapshot(_seed(), "paper")["strategies"] if s["strategy_id"] == "A")
    win = next(p for p in a["positions"] if p["symbol"] == "WIN")
    assert win["peak_price"] is None and win["peak_gain_pct"] is None


def test_modes_are_isolated_and_archived_empty_hidden_and_totals_reconcile():
    db = _seed()
    db.positions.docs = [p for p in db.positions.docs if p.get("symbol") != "NOPX"]
    paper = build_snapshot(db, "paper")
    assert {s["strategy_id"] for s in paper["strategies"]} == {"A", "B"}   # no real-mode account, no empty archived one
    assert paper["totals"]["total_value"] == pytest.approx(421_000.0 + 500_000.0)
    assert paper["totals"]["cash"] == pytest.approx(900_000.0)
    assert paper["totals"]["open_positions"] == 2
    real = build_snapshot(db, "real")
    assert [s["strategy_id"] for s in real["strategies"]] == ["R"]
    with pytest.raises(ValueError):
        build_snapshot(db, "backtest")


def test_nan_and_garbage_never_become_numbers():
    db = FakeDb()
    db.strategies.docs.append({"strategy_id": "A", "mode": "paper", "status": "ACTIVE", "initial_capital": 100.0, "cash": float("nan")})
    db.positions.docs.append({"strategy_id": "A", "mode": "paper", "symbol": "X", "shares": 1, "entry_price": "abc", "last_close": float("nan")})
    snap = build_snapshot(db, "paper")
    json.dumps(snap, allow_nan=False)           # must be strictly serialisable
    assert snap["strategies"][0]["cash"] is None and snap["strategies"][0]["total_value"] is None


def test_auth_and_bind_rules():
    good = "Basic " + base64.b64encode(b"admin:pw").decode()
    bad = "Basic " + base64.b64encode(b"admin:nope").decode()
    assert run_dashboard.auth_ok(good, "admin", "pw")
    assert not run_dashboard.auth_ok(bad, "admin", "pw")
    assert not run_dashboard.auth_ok(None, "admin", "pw")
    assert not run_dashboard.auth_ok("Basic !!!notbase64", "admin", "pw")
    assert run_dashboard.auth_ok(None, "admin", "")          # open only when no password is configured
    assert run_dashboard.is_loopback("127.0.0.1") and run_dashboard.is_loopback("::1")
    assert not run_dashboard.is_loopback("0.0.0.0") and not run_dashboard.is_loopback("10.0.0.5")


def test_main_refuses_public_bind_without_password(monkeypatch):
    monkeypatch.setenv("DASHBOARD_HOST", "0.0.0.0")
    monkeypatch.delenv("DASHBOARD_PASSWORD", raising=False)
    assert run_dashboard.main() == 2


@pytest.fixture()
def served():
    db = _seed()
    handler = run_dashboard.make_handler(lambda: db, "admin", "pw")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def _get(url, auth=True, method="GET"):
    req = urllib.request.Request(url, method=method)
    if auth:
        req.add_header("Authorization", "Basic " + base64.b64encode(b"admin:pw").decode())
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_http_end_to_end(served):
    assert _get(served + "/api/portfolio", auth=False)[0] == 401
    code, body = _get(served + "/api/portfolio?mode=paper")
    assert code == 200 and json.loads(body)["totals"]["open_positions"] == 3
    code, body = _get(served + "/")
    assert code == 200 and b"Portfolio tracker" in body
    assert _get(served + "/api/portfolio?mode=evil")[0] == 400
    assert _get(served + "/nope")[0] == 404
    assert _get(served + "/api/portfolio", method="POST")[0] == 405     # read-only


def test_db_failure_returns_503_not_a_guess():
    class Boom:
        @property
        def strategies(self):
            raise RuntimeError("mongo down")

    handler = run_dashboard.make_handler(lambda: Boom(), "admin", "")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        code, _ = _get(f"http://127.0.0.1:{srv.server_address[1]}/api/portfolio", auth=False)
        assert code == 503
    finally:
        srv.shutdown()
        srv.server_close()


def test_peak_price_and_stop_cushion_derived_correctly():
    db = _seed()
    db.positions.docs.append({
        "strategy_id": "A",
        "mode": "paper",
        "symbol": "PEAKTEST",
        "shares": 10,
        "entry_price": 100.0,
        "entry_fill_price": 100.0,
        "last_close": 110.0,
        "peak_price": 125.0,
        "stop_loss_price": 95.0,
        "stop_buffer_pct": None,  # should be re-derived as (110 - 95)/110 * 100
    })
    snap = build_snapshot(db, "paper")
    a = next(s for s in snap["strategies"] if s["strategy_id"] == "A")
    pos = next(p for p in a["positions"] if p["symbol"] == "PEAKTEST")
    assert pos["peak_price"] == 125.0
    assert pos["peak_gain_pct"] == pytest.approx(25.0)
    assert pos["gain_pct"] == pytest.approx(10.0)
    assert pos["stop_loss_price"] == 95.0
    assert pos["stop_buffer_pct"] == pytest.approx((110.0 - 95.0) / 110.0 * 100.0, abs=0.01)


def test_closed_trades_and_realized_pnl_reconciliation():
    db = _seed()
    db.trades = InMemoryCollection()
    db.trades.docs.append({
        "strategy_id": "A",
        "mode": "paper",
        "symbol": "HFCL",
        "entry_date": "2026-11-06",
        "entry_price": 226.91,
        "exit_date": "2026-11-17",
        "exit_price": 188.44,
        "shares": 29,
        "hold_days": 11,
        "gross_pnl": -1083.2,
        "net_pnl": -1111.38,
        "return_pct": -16.95,
        "exit_reason": "STRUCTURAL_SMA150",
    })
    snap = build_snapshot(db, "paper")
    a = next(s for s in snap["strategies"] if s["strategy_id"] == "A")
    assert len(a["closed_trades"]) == 1
    t = a["closed_trades"][0]
    assert t["symbol"] == "HFCL"
    assert t["net_pnl"] == -1111.38
    assert a["realized_pnl"] == pytest.approx(-1111.38)
    assert a["total_pnl"] is None  # one open position has no price
    assert snap["totals"]["realized_pnl"] == pytest.approx(-1111.38)
    assert snap["totals"]["closed_trades_count"] == 1


def test_exited_position_peak_high_is_derived_only_before_open_exit():
    db = _seed()
    db.upstox_fulltier_daily = InMemoryCollection()
    db.upstox_fulltier_daily.docs += [
        {"symbol": "HFCL", "date": "2026-11-05", "high": 230.95},
        {"symbol": "HFCL", "date": "2026-11-16", "high": 220.0},
        {"symbol": "HFCL", "date": "2026-11-17", "high": 300.0},  # after the sell open
    ]
    db.trades.docs.append({
        "strategy_id": "A", "mode": "paper", "symbol": "HFCL",
        "entry_date": "2026-11-05", "entry_price": 225.79,
        "exit_date": "2026-11-17", "exit_price": 188.44,
        "shares": 29, "net_pnl": -1111.38, "return_pct": -16.95,
    })
    trade = next(s for s in build_snapshot(db, "paper")["strategies"] if s["strategy_id"] == "A")["closed_trades"][0]
    assert trade["peak_price"] == pytest.approx(230.95)
    assert trade["peak_gain_pct"] == pytest.approx((230.95 / 225.79 - 1) * 100)
    assert trade["peak_source"] == "DAILY_HIGH_ESTIMATE"


def test_closed_trade_return_uses_trade_models_percent_unit():
    db = _seed()
    db.trades.docs.append({
        "strategy_id": "A", "mode": "paper", "symbol": "SMALL",
        "entry_price": 100.0, "exit_price": 101.25,
        "exit_date": "2026-11-18", "shares": 10,
        "net_pnl": 12.5, "return_pct": 1.25,
        "peak_price": 104.0,
    })
    trade = next(s for s in build_snapshot(db, "paper")["strategies"] if s["strategy_id"] == "A")["closed_trades"][0]
    assert trade["return_pct"] == pytest.approx(1.25)
    assert trade["peak_gain_pct"] == pytest.approx(4.0)
    assert trade["peak_source"] == "RECORDED_POSITION_HIGH"


def test_realized_pnl_and_exit_count_use_full_ledger():
    db = _seed()
    db.trades.docs = [
        {"strategy_id": "A", "mode": "paper", "symbol": f"T{i}",
         "exit_date": f"2026-11-{i + 1:02d}", "net_pnl": 10.0}
        for i in range(25)
    ]
    a = next(s for s in build_snapshot(db, "paper")["strategies"] if s["strategy_id"] == "A")
    assert len(a["closed_trades"]) == 20
    assert a["closed_trades_count"] == 25
    assert a["realized_pnl"] == 250.0


def test_closed_trade_query_failure_is_not_hidden():
    db = _seed()
    class BrokenTrades:
        def find(self, *_args, **_kwargs):
            raise RuntimeError("trade ledger unavailable")
    db.trades = BrokenTrades()
    with pytest.raises(RuntimeError, match="trade ledger unavailable"):
        build_snapshot(db, "paper")


def test_recent_executions_show_ledger_values_and_stay_mode_isolated():
    db = _seed()
    db.executions.docs += [
        {"strategy_id": "A", "mode": "paper", "symbol": "HFCL", "action": "SELL",
         "shares": 29, "raw_price": 188.6, "fill_price": 188.4403,
         "fees": 8.0, "net_cash": 5456.77, "session_date": "2026-11-17",
         "executed_at": "2026-11-17T03:46:00Z"},
        {"strategy_id": "A", "mode": "real", "symbol": "SECRET", "action": "BUY",
         "shares": 1, "executed_at": "2026-11-18T03:46:00Z"},
    ]
    a = next(s for s in build_snapshot(db, "paper")["strategies"] if s["strategy_id"] == "A")
    assert len(a["recent_executions"]) == 1
    assert a["recent_executions"][0]["fill_price"] == pytest.approx(188.4403)
    assert a["recent_executions"][0]["session_date"] == "2026-11-17"


def test_pending_orders_tagging_on_open_positions():
    db = _seed()
    db.orders = InMemoryCollection()
    db.orders.docs.append({
        "strategy_id": "A",
        "mode": "paper",
        "symbol": "WIN",
        "action": "SELL",
        "shares": 100,
        "price": 120.0,
        "status": "PENDING_OPEN",
        "reason": "STRUCTURAL_EMA100",
        "signal_date": "2026-11-17",
    })
    snap = build_snapshot(db, "paper")
    a = next(s for s in snap["strategies"] if s["strategy_id"] == "A")
    assert len(a["pending_orders"]) == 1
    win = next(p for p in a["positions"] if p["symbol"] == "WIN")
    assert win["pending_order"] is not None
    assert win["pending_order"]["action"] == "SELL"
    assert win["pending_order"]["reason"] == "STRUCTURAL_EMA100"
    assert snap["totals"]["pending_orders_count"] == 1


def test_pending_buy_order_computes_limit_price_and_est_shares():
    db = FakeDb()
    db.strategies.docs.append({
        "strategy_id": "A",
        "mode": "paper",
        "status": "ACTIVE",
        "initial_capital": 50_000.0,
        "portfolio_size": 10,
        "cash": 50_000.0,
    })
    db.orders.docs.extend([
        {
            "strategy_id": "A",
            "mode": "paper",
            "symbol": "NEWBUY",
            "action": "BUY",
            "shares": 0,
            "price": 500.0,
            "status": "PENDING_OPEN",
            "reason": "RANK_1",
            "signal_date": "2026-12-04",
        },
        {
            "strategy_id": "A",
            "mode": "paper",
            "symbol": "OLDSELL",
            "action": "SELL",
            "shares": 12,
            "price": 300.0,
            "status": "PENDING_OPEN",
            "reason": "STRUCTURAL_EMA100",
            "signal_date": "2026-12-04",
        },
    ])
    snap = build_snapshot(db, "paper")
    a = snap["strategies"][0]
    by_sym = {o["symbol"]: o for o in a["pending_orders"]}

    buy = by_sym["NEWBUY"]
    assert buy["limit_price"] == pytest.approx(510.0)   # 500 * (1 + 0.02)
    assert buy["est_shares"] == 9                        # (50000/10) // (500 * 1.003)

    sell = by_sym["OLDSELL"]
    assert sell["limit_price"] is None
    assert sell["est_shares"] == 12


def test_pending_buy_order_leaves_est_shares_none_when_equity_unavailable():
    db = FakeDb()
    db.strategies.docs.append({
        "strategy_id": "A",
        "mode": "paper",
        "status": "ACTIVE",
        "initial_capital": 50_000.0,
        "portfolio_size": 10,
        "cash": 45_000.0,
    })
    db.positions.docs.append({
        "strategy_id": "A",
        "mode": "paper",
        "symbol": "NOPX",
        "shares": 10,
        "entry_price": 500.0,
    })
    db.orders.docs.append({
        "strategy_id": "A",
        "mode": "paper",
        "symbol": "NEWBUY",
        "action": "BUY",
        "shares": 0,
        "price": 500.0,
        "status": "PENDING_OPEN",
        "reason": "RANK_1",
        "signal_date": "2026-12-04",
    })
    snap = build_snapshot(db, "paper")
    buy = snap["strategies"][0]["pending_orders"][0]
    assert buy["limit_price"] == pytest.approx(510.0)
    assert buy["est_shares"] is None


def test_live_strategies_are_sorted_first_with_is_live_flag():
    db = FakeDb()
    db.strategies.docs += [
        {"strategy_id": "alpha_semivol_pit", "mode": "paper", "status": "ACTIVE", "initial_capital": 100_000.0, "cash": 100_000.0},
        {"strategy_id": "fwd_trend_momentum_pit_50k_10slots", "mode": "paper", "status": "ACTIVE", "initial_capital": 50_000.0, "cash": 50_000.0},
        {"strategy_id": "live_trend_momentum_pit_50k_10slots_under1000", "mode": "paper", "status": "ACTIVE", "initial_capital": 50_000.0, "cash": 50_000.0, "execution_mode": "day_limit", "sizing_basis": "prev_close"},
    ]
    snap = build_snapshot(db, "paper")
    ids = [s["strategy_id"] for s in snap["strategies"]]
    assert ids[0] == "live_trend_momentum_pit_50k_10slots_under1000"
    assert snap["strategies"][0]["is_live"] is True
    assert snap["strategies"][0]["execution_mode"] == "day_limit"
    assert snap["strategies"][1]["is_live"] is False
