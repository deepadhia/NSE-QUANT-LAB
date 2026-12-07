"""
test_telegram.py -- Tests for Institutional Telegram Alerting and Order Ticket Formatting
"""

import html
import urllib.parse
from unittest.mock import MagicMock, patch
from nse_quant_lab.notifications.telegram import TelegramNotifier, chunk_telegram_text


def test_telegram_mock_and_formatting():
    notifier = TelegramNotifier(bot_token=None, chat_id=None, enabled=False)
    # Should safely return False without raising exceptions
    assert not notifier.send_message("Test message")

    buys = [{"symbol": "INFY.NS", "alloc": 100000}]
    exits = [{"symbol": "TCS.NS", "reason": "STOP_LOSS"}]
    res = notifier.send_signal_alert("trend_momentum", "2026-10-24", buys, exits)
    assert res is False


def test_telegram_traceback_escaping():
    """Verify tracebacks containing <module>, <stdin>, and special chars escape safely for HTML mode."""
    notifier = TelegramNotifier(bot_token="fake_token", chat_id="12345", enabled=True)
    raw_traceback = 'Traceback (most recent call last):\n  File "<stdin>", line 1, in <module>\nKeyError: <class \'str\'> & > 5'
    escaped = html.escape(raw_traceback)

    # Verify no raw angle brackets or unescaped ampersands remain
    assert "<module>" not in escaped
    assert "&lt;module&gt;" in escaped
    assert "&lt;stdin&gt;" in escaped
    assert "&amp;" in escaped

    # Verify message formatting matches daemon fail_msg
    job_id = "test_job"
    fail_msg = (
        f"🚨 <b>ALERT: Job Failure in NSE Quant Lab</b>\n"
        f"Job: <code>{html.escape(job_id)}</code>\n"
        f"Exit Code: <code>1</code>\n"
        f"Error Snippet:\n<pre>{escaped}</pre>"
    )

    with patch("urllib.request.urlopen") as mock_url:
        mock_response = MagicMock()
        mock_response.status = 200
        mock_url.return_value.__enter__.return_value = mock_response

        ok = notifier.send_message(fail_msg)
        assert ok is True
        # Check payload sent to urllib
        call_args = mock_url.call_args[0][0]
        payload = call_args.data.decode("utf-8")
        assert "parse_mode=HTML" in payload
        assert "lt%3Bmodule%3Bgt" in payload or "&lt;module&gt;" in urllib.parse.unquote(payload)


def test_send_signal_alert_ticket_formatting():
    """Verify 15:45 IST post-market alert formats broker-ready order tickets with shares, close, and limit price."""
    notifier = TelegramNotifier(bot_token="fake_token", chat_id="12345", enabled=True)

    sent_messages = []

    def mock_send(text, parse_mode="HTML"):
        sent_messages.append(text)
        return True

    notifier.send_message = mock_send

    exits = [
        {"symbol": "TCS.NS", "shares": 50, "close": 3520.50, "reason": "Supertrend(10,3)"},
        {"symbol": "RELIANCE.NS", "reason": "STOP_LOSS"},  # Fallback test without shares/close
    ]
    buys = [
        {
            "symbol": "INFY.NS",
            "alloc": 100000.0,
            "close": 1750.00,
            "limit_price": 1785.00,
            "est_shares": 57,
            "reason": "RANK_1",
        },
        {"symbol": "HDFCBANK.NS", "alloc": 80000.0, "reason": "RANK_2"},  # Fallback test without close
    ]

    ok = notifier.send_signal_alert("trend_momentum", "2026-10-24", buys, exits)
    assert ok is True
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    # Verify exit details
    assert "TCS.NS" in msg
    assert "(50 sh @ ₹3,520.50)" in msg
    assert "Supertrend(10,3) -> <i>Sell at next Open</i>" in msg
    assert "RELIANCE.NS" in msg
    assert "STOP_LOSS -> <i>Sell at next Open</i>" in msg

    # Verify buy details
    assert "INFY.NS" in msg
    assert "~57 sh | Close ₹1,750.00 | Max Limit ₹1,785.00 (RANK_1)" in msg
    assert "HDFCBANK.NS" in msg
    assert "Target ₹80,000 (RANK_2)" in msg


def test_send_execution_alert_deferred_and_skipped_orders():
    """Verify 09:16 IST morning execution alert renders skipped gap/circuit orders clearly."""
    notifier = TelegramNotifier(bot_token="fake_token", chat_id="12345", enabled=True)

    sent_messages = []

    def mock_send(text, parse_mode="HTML"):
        sent_messages.append(text)
        return True

    notifier.send_message = mock_send

    fills = [{"action": "BUY", "symbol": "INFY.NS", "shares": 57, "fill_price": 1752.00}]
    reason_gap = "Skipped: Open ₹1,050.00 > +2% Cap ₹1,020.00"
    deferred = [
        {"symbol": "TATAMOTORS.NS", "reason": reason_gap},
        {"symbol": "TITAN.NS", "reason": "Skipped: Upper Circuit Lock (Open ₹3,400.00)"},
        {"symbol": "BEL.NS", "days": 2},  # Lower circuit exit deferral
    ]

    ok = notifier.send_execution_alert(
        strategy_id="trend_momentum",
        date_str="2026-10-25",
        fills=fills,
        deferred=deferred,
        nav=1050000.0,
        cash=950000.0,
    )
    assert ok is True
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    assert "⚠️ DEFERRALS & SKIPPED ORDERS (3):" in msg
    assert "TATAMOTORS.NS" in msg
    # Verify that reason string with '>' was safely escaped to '&gt;' in the HTML output
    assert html.escape(reason_gap) in msg
    assert "TITAN.NS" in msg
    assert "Skipped: Upper Circuit Lock (Open ₹3,400.00)" in msg
    assert "BEL.NS" in msg
    assert "Lower circuit locked (deferral day 2)" in msg
    assert "<b>Portfolio NAV:</b> ₹1,050,000.00  |  <b>Cash:</b> ₹950,000.00" in msg


def test_chunking_utility():
    """Verify message chunking respects character boundary."""
    long_text = "\n".join([f"Line {i}: Some dummy content for telegram alert test" for i in range(200)])
    chunks = chunk_telegram_text(long_text, max_chars=500)
    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk) <= 500


def test_send_signal_alert_active_holdings_and_near_stop():
    """Verify 15:45 IST alert renders active trailing stops and triggers risk warning when near stop."""
    notifier = TelegramNotifier(bot_token="fake_token", chat_id="12345", enabled=True)

    sent_messages = []

    def mock_send(text, parse_mode="HTML"):
        sent_messages.append(text)
        return True

    notifier.send_message = mock_send

    active_holdings = [
        {"symbol": "INFY.NS", "shares": 50, "close": 1850.00, "stop_loss_price": 1780.00, "stop_buffer_pct": 3.78},
        {"symbol": "TATAMOTORS.NS", "shares": 100, "close": 960.00, "stop_loss_price": 945.00, "stop_buffer_pct": 1.56},  # <= 2.5% NEAR STOP
    ]

    # Even with 0 buys and 0 exits, NEAR STOP condition triggers alert (Zero-Spam exception)
    ok = notifier.send_signal_alert(
        strategy_id="trend_momentum",
        date_str="2026-10-25",
        buys=[],
        exits=[],
        active_holdings=active_holdings,
    )
    assert ok is True
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    assert "🛡️ ACTIVE HOLDINGS & TRAILING STOPS (2):" in msg
    assert "INFY.NS" in msg
    assert "Stop ₹1,780.00 (+3.8% cushion)" in msg
    assert "TATAMOTORS.NS" in msg
    assert "Stop ₹945.00 (+1.6% cushion)" in msg
    assert "<b>NEAR STOP</b>" in msg


def test_send_weekly_summary_formatting():
    """Verify weekly performance digest formats accurately."""
    notifier = TelegramNotifier(bot_token="fake_token", chat_id="12345", enabled=True)

    sent_messages = []

    def mock_send(text, parse_mode="HTML"):
        sent_messages.append(text)
        return True

    notifier.send_message = mock_send

    open_positions = [
        {"symbol": "INFY.NS", "entry_price": 1700.0, "last_close": 1750.0, "stop_loss_price": 1680.0},
    ]
    closed_trades = [
        {"symbol": "TCS.NS", "net_pnl": 5200.0, "return_pct": 0.052, "exit_reason": "REBALANCE_DROP"},
        {"symbol": "WIPRO.NS", "net_pnl": -1200.0, "return_pct": -0.025, "exit_reason": "STRUCTURAL_SUPERTREND"},
    ]

    ok = notifier.send_weekly_summary(
        strategy_id="trend_momentum",
        start_date="2026-10-19",
        end_date="2026-10-23",
        start_nav=1000000.0,
        end_nav=1025000.0,
        cash=250000.0,
        holdings_val=775000.0,
        open_positions=open_positions,
        closed_trades=closed_trades,
    )
    assert ok is True
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    assert "📊 NSE-QUANT-LAB | WEEKLY DIGEST" in msg
    assert "Week:</b> 2026-10-19 to 2026-10-23" in msg
    assert "+2.50% this week" in msg
    assert "Trades Closed This Week (2):" in msg
    assert "1W / 1L" in msg
    assert "+₹4,000.00" in msg
    assert "INFY.NS" in msg
    assert "+2.9%" in msg


def test_send_monthly_summary_formatting():
    """Verify monthly performance report formats accurately."""
    notifier = TelegramNotifier(bot_token="fake_token", chat_id="12345", enabled=True)

    sent_messages = []

    def mock_send(text, parse_mode="HTML"):
        sent_messages.append(text)
        return True

    notifier.send_message = mock_send

    closed_trades = [
        {"symbol": "TCS.NS", "net_pnl": 15000.0},
        {"symbol": "INFY.NS", "net_pnl": 22000.0},
        {"symbol": "RELIANCE.NS", "net_pnl": -5000.0},
    ]

    ok = notifier.send_monthly_summary(
        strategy_id="trend_momentum",
        month_str="October 2026",
        start_nav=1000000.0,
        end_nav=1045000.0,
        initial_capital=1000000.0,
        cash=300000.0,
        holdings_val=745000.0,
        closed_trades=closed_trades,
        ytd_ret_pct=18.50,
        benchmark_ret_pct=1.20,
    )
    assert ok is True
    assert len(sent_messages) == 1
    msg = sent_messages[0]

    assert "🏆 NSE-QUANT-LAB | MONTHLY PERFORMANCE REPORT" in msg
    assert "Month:</b> October 2026" in msg
    assert "+4.50%" in msg
    assert "YTD Return:</b> <b>+18.50%</b>" in msg
    assert "Nifty 500:</b> +1.20%" in msg
    assert "Alpha:</b> +3.30%" in msg
    assert "Closed Trades: 3 (2W / 1L)" in msg
    assert "Win Rate: <b>66.7%</b>" in msg


def test_strategy_alerts_enabled_allowlist(monkeypatch):
    """TELEGRAM_NOTIFY_STRATEGIES restricts routine strategy alerts when non-empty, defaulting to all when unset/empty."""
    from nse_quant_lab.config import strategy_alerts_enabled

    monkeypatch.delenv("TELEGRAM_NOTIFY_STRATEGIES", raising=False)
    assert strategy_alerts_enabled("trend_momentum_pit") is True
    assert strategy_alerts_enabled("fwd_trend_momentum_pit_50k_10slots_under1000") is True

    monkeypatch.setenv("TELEGRAM_NOTIFY_STRATEGIES", "  ")
    assert strategy_alerts_enabled("trend_momentum_pit") is True

    monkeypatch.setenv("TELEGRAM_NOTIFY_STRATEGIES", "fwd_trend_momentum_pit_50k_10slots_under1000")
    assert strategy_alerts_enabled("fwd_trend_momentum_pit_50k_10slots_under1000") is True
    assert strategy_alerts_enabled("trend_momentum_pit") is False
    assert strategy_alerts_enabled("fwd_trend_momentum_pit_50k_15slots_under1000") is False

    monkeypatch.setenv("TELEGRAM_NOTIFY_STRATEGIES", " strat_a , strat_b ")
    assert strategy_alerts_enabled("strat_a") is True
    assert strategy_alerts_enabled("strat_b") is True
    assert strategy_alerts_enabled("strat_c") is False


def test_muted_strategy_suppresses_trade_alerts_but_keeps_critical_alerts(monkeypatch):
    """Muted strategies skip post-market signal and morning fill alerts while still sending CRITICAL _alert messages."""
    from nse_quant_lab.config import PaperTradingConfig
    from nse_quant_lab.data_loader import make_synthetic_stock
    from nse_quant_lab.paper.manager import PaperTradingManager
    from nse_quant_lab.strategies.trend_momentum import TrendMomentumStrategy
    from test_paper import MockMongoDbWrapper

    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("TELEGRAM_NOTIFY_STRATEGIES", "fwd_trend_momentum_pit_50k_10slots_under1000")

    s1 = make_synthetic_stock("STOCK1.NS", n_days=300, start_price=100.0, daily_ret=0.002, start_date="2024-01-01")
    s2 = make_synthetic_stock("STOCK2.NS", n_days=300, start_price=200.0, daily_ret=0.001, start_date="2024-01-01")
    universe = {"STOCK1.NS": s1, "STOCK2.NS": s2}
    dates = sorted(s1["date"].tolist())
    decision_date, execution_date = dates[239], dates[240]

    sent_payloads = []

    def _run_lifecycle(strategy_id):
        db = MockMongoDbWrapper()
        cfg = PaperTradingConfig(
            initial_capital=500_000.0,
            portfolio_size=2,
            strategy_id=strategy_id,
            telegram_enabled=True,
            telegram_bot_token="fake_token",
            telegram_chat_id="12345",
            min_turnover_50d=0.0,
            min_price=0.0,
            enforce_pit_universe=False,
        )
        mgr = PaperTradingManager(strategy=TrendMomentumStrategy(cfg), config=cfg, db=db)
        mgr.notifier.send_message = lambda text, parse_mode="HTML": (sent_payloads.append((strategy_id, text)) or True)
        mgr.initialize_portfolio()
        sig_res = mgr.generate_post_market_signals(universe, decision_date)
        assert len(sig_res["buys"]) > 0
        exec_res = mgr.execute_morning_fills(universe, execution_date)
        assert len(exec_res["fills"]) > 0
        mgr._alert("CRITICAL: missing bar check")

    _run_lifecycle("trend_momentum_pit")
    muted_msgs = [txt for sid, txt in sent_payloads if sid == "trend_momentum_pit"]
    assert not any("PAPER PIPELINE" in m for m in muted_msgs)
    assert not any("MORNING EXECUTIONS" in m for m in muted_msgs)
    assert any("CRITICAL: missing bar check" in m for m in muted_msgs)

    sent_payloads.clear()
    _run_lifecycle("fwd_trend_momentum_pit_50k_10slots_under1000")
    allowed_msgs = [txt for sid, txt in sent_payloads if sid == "fwd_trend_momentum_pit_50k_10slots_under1000"]
    assert any("PAPER PIPELINE" in m for m in allowed_msgs)
    assert any("MORNING EXECUTIONS" in m for m in allowed_msgs)
    assert any("CRITICAL: missing bar check" in m for m in allowed_msgs)


def test_send_periodic_report_all_respects_allowlist(monkeypatch):
    """Periodic report --strategy all skips muted accounts when TELEGRAM_NOTIFY_STRATEGIES is set."""
    import os
    import sys
    sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts")))
    import send_periodic_report
    from test_paper import MockMongoDbWrapper

    db = MockMongoDbWrapper()
    db.strategies.docs += [
        {"strategy_id": "fwd_trend_momentum_pit_50k_10slots_under1000", "mode": "paper", "status": "ACTIVE"},
        {"strategy_id": "trend_momentum_pit", "mode": "paper", "status": "ACTIVE"},
    ]

    reported = []
    monkeypatch.setenv("TELEGRAM_NOTIFY_STRATEGIES", "fwd_trend_momentum_pit_50k_10slots_under1000")
    monkeypatch.setattr(send_periodic_report.MongoDatabase, "get_instance", classmethod(lambda cls, *_a, **_kw: db))
    monkeypatch.setattr(send_periodic_report, "generate_weekly_report", lambda _db, sid, _mode: reported.append(sid) or True)
    monkeypatch.setattr(sys, "argv", ["send_periodic_report.py", "--period", "weekly", "--strategy", "all"])

    send_periodic_report.main()
    assert reported == ["fwd_trend_momentum_pit_50k_10slots_under1000"]


def test_send_signal_alert_amo_ticket_and_raw_execution_alert():
    """Verify AMO order sheet includes exact qty, PrevClose, limit, est value, route tag, and morning alert keeps raw tick separate from slippage."""
    notifier = TelegramNotifier(bot_token="fake_token", chat_id="12345", enabled=True)
    sent_messages = []
    notifier.send_message = lambda text, parse_mode="HTML": (sent_messages.append(text) or True)

    buys = [
        {
            "symbol": "SBC",
            "action": "BUY",
            "alloc": 5000.0,
            "close": 71.06,
            "limit_price": 72.48,
            "est_shares": 70,
            "est_value": 4974.20,
            "reason": "RANK_3",
            "route_tag": "Route: Dhan Pre-Open AMO",
        }
    ]
    assert notifier.send_signal_alert("live_trend_momentum_pit_50k_10slots_under1000", "2026-12-04", buys, []) is True
    sig_msg = sent_messages[-1]
    assert "BUY" in sig_msg
    assert "70 sh" in sig_msg
    assert "PrevClose ₹71.06" in sig_msg or "Close ₹71.06" in sig_msg
    assert "Limit ₹72.48" in sig_msg
    assert "Est. ₹4,974" in sig_msg
    assert "Route: Dhan Pre-Open AMO" in sig_msg

    fills = [
        {
            "action": "BUY",
            "symbol": "SETL",
            "shares": 12,
            "raw_price": 421.70,
            "fill_price": 422.33,
            "fill_type": "INTRADAY_FADE_FILL",
            "slippage_bps": 15.0,
            "fees": 5.90,
        }
    ]
    assert notifier.send_execution_alert("live_trend_momentum_pit_50k_10slots_under1000", "2026-12-07", fills, [], nav=50000.0, cash=44933.70) is True
    exec_msg = sent_messages[-1]
    assert "₹421.70" in exec_msg
    assert "INTRADAY_FADE_FILL" in exec_msg
    assert "15.0 bps" in exec_msg
    assert "₹422.33" not in exec_msg  # Raw tick shown, synthetic slipped price not printed as primary fill
