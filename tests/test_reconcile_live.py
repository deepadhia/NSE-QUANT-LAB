"""
test_reconcile_live.py -- TDD Tests for Dual-Book Live Reconciliation,
Execution Audit, Dhan CSV/API Parsing, Dry-Run Safety, and Idempotency.
"""

import json
import os
import sys
from pathlib import Path
import pytest

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
from test_backtest_paper_parity import ParityMockDb


def _seed_2026_12_07_mock_db() -> ParityMockDb:
    db = ParityMockDb()
    sid = "live_trend_momentum_pit_50k_10slots_under1000"
    db.strategies.docs.append({
        "strategy_id": sid,
        "mode": "paper",
        "status": "ACTIVE",
        "initial_capital": 50_000.0,
        "portfolio_size": 10,
        "cash": 6786.44,
        "holdings_val": 43162.36,
        "current_nav": 49948.80,
        "open_positions_count": 9,
        "last_signal_date": "2026-12-04",
        "last_execution_date": "2026-12-07",
        "applied_execs": [f"EXEC_ORD_BUY_{sid}_2026-12-04_{s}" for s in (
            "CUPID", "SHREEJISPG", "SBC", "TFCILTD", "GCSL", "RATNAVEER", "MBAPL", "KRISHANA", "SONACOMS"
        )],
    })
    nine = [
        ("CUPID", 11, 446.0, 446.37, 439.90, 442.15),
        ("SHREEJISPG", 5, 931.5, 932.26, 929.70, 934.00),
        ("SBC", 69, 71.53, 71.59, 71.06, 71.30),
        ("TFCILTD", 28, 175.29, 175.43, 174.60, 175.00),
        ("GCSL", 5, 876.9, 877.63, 869.55, 873.00),
        ("RATNAVEER", 10, 480.55, 480.96, 480.05, 482.35),
        ("MBAPL", 25, 195.23, 195.40, 194.99, 195.99),
        ("KRISHANA", 20, 244.43, 244.64, 245.10, 244.00),
        ("SONACOMS", 5, 951.95, 952.73, 958.50, 958.40),
    ]
    for idx, (sym, sh, ask_px, fill_px, dec_close, nse_open) in enumerate(nine, start=1):
        db.positions.docs.append({
            "strategy_id": sid,
            "mode": "paper",
            "symbol": sym,
            "shares": sh,
            "entry_price": ask_px,
            "entry_fill_price": fill_px,
            "entry_date": "2026-12-07",
            "entry_outlay": sh * fill_px,
            "entry_fees": 5.5,
            "last_close": ask_px,
            "market_value": sh * ask_px,
            "unrealized_pnl": 0.0,
        })
        db.orders.docs.append({
            "order_id": f"ORD_BUY_{sid}_2026-12-04_{sym}",
            "strategy_id": sid,
            "mode": "paper",
            "symbol": sym,
            "action": "BUY",
            "shares": sh,
            "price": dec_close,
            "status": "FILLED",
            "reason": f"RANK_{idx}",
            "signal_date": "2026-12-04",
            "execution_date": "2026-12-07",
        })
        db.fill_audit.docs.append({
            "strategy_id": sid,
            "mode": "paper",
            "date": "2026-12-07",
            "symbol": sym,
            "side": "BUY",
            "shares": sh,
            "open_price": ask_px,
            "fill_price": fill_px,
            "quote": {"open": nse_open, "ask": ask_px, "bid": ask_px - 0.1},
        })
    db.orders.docs.append({
        "order_id": f"ORD_BUY_{sid}_2026-12-04_SETL",
        "strategy_id": sid,
        "mode": "paper",
        "symbol": "SETL",
        "action": "BUY",
        "shares": 0,
        "price": 413.45,
        "status": "SKIPPED_GAP_LIMIT_EXCEEDED",
        "reason": "RANK_7",
        "signal_date": "2026-12-04",
        "execution_date": "2026-12-07",
    })
    db.daily_nav.docs.append({
        "strategy_id": sid,
        "mode": "paper",
        "date": "2026-12-07",
        "cash": 6786.44,
        "holdings_val": 43162.36,
        "nav": 49948.80,
        "open_positions_count": 9,
    })
    return db


def test_reconcile_dry_run_is_readonly_and_apply_is_idempotent(tmp_path):
    from nse_quant_lab.reconciliation import DEC_07_LIVE_FILLS, DEC_07_NSE_OPENS, reconcile_portfolio

    db = _seed_2026_12_07_mock_db()
    sid = "live_trend_momentum_pit_50k_10slots_under1000"

    # 1. Dry-run must mutate ZERO collections
    dry = reconcile_portfolio(
        db=db,
        strategy_id=sid,
        mode="paper",
        broker_fills=DEC_07_LIVE_FILLS,
        broker_cash=1560.00,
        exec_date="2026-12-07",
        nse_opens=DEC_07_NSE_OPENS,
        apply=False,
        backup_dir=tmp_path,
    )
    assert len(dry["audit_rows"]) == 10
    assert db.strategies.docs[0]["cash"] == 6786.44
    assert len(db.positions.docs) == 9
    assert len(db.get_collection("execution_audit").docs) == 0
    assert len(db.get_collection("shadow_positions").docs) == 0

    # 2. Apply syncs all 10 positions + exact cash + creates shadow snapshot + backup + execution_audit
    res1 = reconcile_portfolio(
        db=db,
        strategy_id=sid,
        mode="paper",
        broker_fills=DEC_07_LIVE_FILLS,
        broker_cash=1560.00,
        exec_date="2026-12-07",
        nse_opens=DEC_07_NSE_OPENS,
        apply=True,
        backup_dir=tmp_path,
    )
    assert res1["applied"] is True
    assert Path(res1["backup_path"]).exists()
    assert len(db.positions.docs) == 10
    pos_by_sym = {p["symbol"]: p for p in db.positions.docs}
    assert pos_by_sym["SETL"]["shares"] == 12
    assert pos_by_sym["SETL"]["entry_price"] == pytest.approx(420.15)
    assert pos_by_sym["SBC"]["shares"] == 70
    assert pos_by_sym["SBC"]["broker_avg_price"] == pytest.approx(71.82)
    assert db.strategies.docs[0]["cash"] == pytest.approx(1560.00)
    assert db.strategies.docs[0]["open_positions_count"] == 10
    assert len(db.get_collection("shadow_positions").docs) == 9  # preserved pre-reconcile model book
    assert len(db.get_collection("execution_audit").docs) == 10

    rat_audit = next(a for a in db.get_collection("execution_audit").docs if a["symbol"] == "RATNAVEER")
    assert rat_audit["slippage_bps"] == pytest.approx((489.65 - 482.35) / 482.35 * 10000.0, abs=0.05)
    assert any(o["symbol"] == "SETL" and o["outlier"] for o in res1["summary"]["outliers"])
    assert any(o["symbol"] == "RATNAVEER" and o["outlier"] for o in res1["summary"]["outliers"])
    assert any(o["symbol"] == "SBC" and o["outlier"] for o in res1["summary"]["outliers"])

    # 3. Re-running apply is 100% idempotent (no duplicate positions, no double cash change, shadow preserved)
    res2 = reconcile_portfolio(
        db=db,
        strategy_id=sid,
        mode="paper",
        broker_fills=DEC_07_LIVE_FILLS,
        broker_cash=1560.00,
        exec_date="2026-12-07",
        nse_opens=DEC_07_NSE_OPENS,
        apply=True,
        backup_dir=tmp_path,
    )
    assert len(db.positions.docs) == 10
    assert db.strategies.docs[0]["cash"] == pytest.approx(1560.00)
    assert len(db.get_collection("execution_audit").docs) == 10
    assert len(db.get_collection("shadow_positions").docs) == 9
    assert res2["summary"]["live_nav"] == pytest.approx(res1["summary"]["live_nav"])
    setl_audit2 = next(a for a in db.get_collection("execution_audit").docs if a["symbol"] == "SETL")
    assert setl_audit2["engine_qty"] == 0
    assert setl_audit2["status_match"] is False
    assert "DHAN RECONCILIATION" in res1["telegram_text"]
    assert "Qty / Status Mismatches" in res1["telegram_text"]
    assert "match=" not in res1["telegram_text"]


def test_parse_dhan_tradebook_csv_vwap_aggregation(tmp_path):
    from nse_quant_lab.reconciliation import parse_dhan_tradebook_csv

    csv_file = tmp_path / "dhan_tradebook.csv"
    csv_file.write_text(
        "Trade Date,Exchange,Trading Symbol,Buy/Sell,Quantity,Trade Price\n"
        "2026-12-07,NSE,SBC,BUY,40,71.80\n"
        "2026-12-07,NSE,SBC,BUY,30,71.85\n"
        "2026-12-07,NSE,SETL-EQ,BUY,12,420.15\n",
        encoding="utf-8",
    )
    fills = parse_dhan_tradebook_csv(csv_file, trade_date="2026-12-07")
    by_sym = {(f["symbol"], f["side"]): f for f in fills}
    assert by_sym[("SBC", "BUY")]["qty"] == 70
    assert by_sym[("SBC", "BUY")]["price"] == pytest.approx((40 * 71.80 + 30 * 71.85) / 70.0)
    assert by_sym[("SETL", "BUY")]["qty"] == 12
    assert by_sym[("SETL", "BUY")]["price"] == pytest.approx(420.15)


def test_dhanhq_client_mocked_endpoints():
    from nse_quant_lab.reconciliation import DhanHQClient

    class FakeResp:
        def __init__(self, payload):
            self._b = json.dumps(payload).encode("utf-8")
        def read(self):
            return self._b
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False

    seen_urls = []
    def fake_opener(req, timeout=15):
        seen_urls.append(req.full_url)
        if req.full_url.endswith("/v2/fundlimit"):
            return FakeResp({"availabelBalance": 1560.0})
        return FakeResp([])

    client = DhanHQClient(access_token="tok", client_id="cid", opener=fake_opener)
    assert client.fetch_fund_limit()["availabelBalance"] == 1560.0
    client.fetch_positions()
    client.fetch_holdings()
    assert any(u.endswith("/v2/positions") for u in seen_urls)
    assert any(u.endswith("/v2/holdings") for u in seen_urls)


def test_reconcile_preserves_cash_ledger_and_handles_sell_fills(tmp_path):
    """Post-reconcile PaperTradingManager._reconcile_cash must not alert, and SELL fills must close positions."""
    from nse_quant_lab.config import PaperTradingConfig
    from nse_quant_lab.paper.manager import PaperTradingManager
    from nse_quant_lab.reconciliation import DEC_07_LIVE_FILLS, DEC_07_NSE_OPENS, reconcile_portfolio
    from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy

    db = _seed_2026_12_07_mock_db()
    sid = "live_trend_momentum_pit_50k_10slots_under1000"
    # Seed prior BUY executions matching pre-reconcile cash (6786.44 = 50000 - 43213.56)
    db.executions.docs.append({
        "exec_id": f"EXEC_ORD_BUY_{sid}_2026-12-04_PRE",
        "strategy_id": sid,
        "mode": "paper",
        "net_cash": -43213.56,
    })

    reconcile_portfolio(
        db=db, strategy_id=sid, mode="paper",
        broker_fills=DEC_07_LIVE_FILLS, broker_cash=1560.00,
        exec_date="2026-12-07", nse_opens=DEC_07_NSE_OPENS,
        apply=True, backup_dir=tmp_path,
    )

    cfg = PaperTradingConfig(strategy_id=sid, initial_capital=50_000.0, telegram_enabled=False)
    mgr = PaperTradingManager(TrendMomentumPITStrategy(cfg), cfg, db=db)
    alerts = []
    mgr._alert = lambda msg: alerts.append(msg)
    mgr._reconcile_cash(1560.00)
    assert alerts == [], f"Unexpected cash drift alerts after reconcile: {alerts}"

    # Next day Mode B: broker fills SELL for CUPID (11 sh @ 455.00), while model missed it
    res_sell = reconcile_portfolio(
        db=db, strategy_id=sid, mode="paper",
        broker_fills=[{"symbol": "CUPID", "side": "SELL", "qty": 11, "price": 455.00}],
        broker_cash=6560.00, exec_date="2026-12-08",
        nse_opens={"CUPID": 454.00}, apply=True, backup_dir=tmp_path,
    )
    assert res_sell["summary"]["live_positions"] == 9
    assert not any(p["symbol"] == "CUPID" for p in db.positions.docs)
    mgr._reconcile_cash(6560.00)
    assert alerts == [], f"Unexpected cash drift alerts after SELL reconcile: {alerts}"
