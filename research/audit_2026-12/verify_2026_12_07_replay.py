"""
verify_2026_12_07_replay.py -- Phase 5 Replay Audit for 2026-12-07 Live Divergence.

Replays the 2026-12-04 decision -> 2026-12-07 execution session for all 10
signals of live_trend_momentum_pit_50k_10slots_under1000 inside an isolated
ParityMockDb (read-only against MongoDB upstox_daily_ohlcv) using actual
Upstox historical OHLCV through 2026-12-04 and 2026-12-07 OHLC fetched from
Upstox at 13:49:26 IST.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from nse_quant_lab.config import PaperTradingConfig
from nse_quant_lab.db.mongo_client import MongoDatabase
from nse_quant_lab.execution import calc_prev_close_buy_shares, round_to_nse_tick
from nse_quant_lab.paper.manager import PaperTradingManager
from nse_quant_lab.reconciliation import DEC_07_LIVE_FILLS, DEC_07_NSE_OPENS
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from test_backtest_paper_parity import ParityMockDb

OUT_DIR = ROOT / "results" / "research" / "day_limit_audit_2026_12"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# Exact 2026-12-07 OHLC observed from Upstox live feed at 2026-12-07T13:49:26.218+05:30
DEC_07_OHLC_1349 = {
    "CUPID": {"open": 442.15, "high": 453.90, "low": 438.00, "close": 453.00},
    "SHREEJISPG": {"open": 934.00, "high": 938.50, "low": 929.10, "close": 935.30},
    "SBC": {"open": 71.30, "high": 74.33, "low": 71.30, "close": 73.47},
    "TFCILTD": {"open": 175.00, "high": 176.69, "low": 174.40, "close": 176.11},
    "GCSL": {"open": 873.00, "high": 884.50, "low": 873.00, "close": 881.20},
    "RATNAVEER": {"open": 482.35, "high": 491.95, "low": 468.40, "close": 475.50},
    "MBAPL": {"open": 195.99, "high": 197.12, "low": 193.30, "close": 193.30},
    "KRISHANA": {"open": 244.00, "high": 248.35, "low": 242.16, "close": 242.70},
    "SONACOMS": {"open": 958.40, "high": 994.00, "low": 950.60, "close": 981.35},
    "SETL": {"open": 415.70, "high": 427.10, "low": 406.05, "close": 411.55},
}

DEC_04_ORDERS = [
    ("CUPID", "RANK_1", 439.90),
    ("SHREEJISPG", "RANK_2", 929.70),
    ("SBC", "RANK_3", 71.06),
    ("TFCILTD", "RANK_4", 174.60),
    ("GCSL", "RANK_5", 869.55),
    ("RATNAVEER", "RANK_6", 480.05),
    ("SETL", "RANK_7", 413.45),
    ("MBAPL", "RANK_8", 194.99),
    ("KRISHANA", "RANK_9", 245.10),
    ("SONACOMS", "RANK_10", 958.50),
]


def load_replay_universe(db_live: MongoDatabase) -> Dict[str, pd.DataFrame]:
    import pyarrow.dataset as ds

    syms = [s for s, _, _ in DEC_04_ORDERS]
    panel = ROOT / "external" / "nse_archive" / "clean_panel_execution_v2_from2014.parquet"
    pdf = ds.dataset(str(panel)).to_table(filter=ds.field("symbol").isin(syms)).to_pandas()
    panel_by_sym = {s: g.copy() for s, g in pdf.groupby("symbol")}

    fulltier = db_live.get_collection("upstox_fulltier_daily")
    cursor = fulltier.find(
        {"symbol": {"$in": syms}, "date": {"$lte": "2026-12-04"}},
        {"_id": 0, "symbol": 1, "date": 1, "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1, "series": 1},
    )
    live_by_sym: Dict[str, list] = {s: [] for s in syms}
    for row in cursor:
        live_by_sym.setdefault(row["symbol"], []).append(row)

    universe: Dict[str, pd.DataFrame] = {}
    exec_dt = pd.Timestamp("2026-12-07")
    for s in syms:
        parts = []
        if s in panel_by_sym:
            parts.append(panel_by_sym[s])
        if live_by_sym.get(s):
            parts.append(pd.DataFrame(live_by_sym[s]))
        if not parts:
            raise RuntimeError(f"Missing historical OHLCV for {s} across parquet + upstox_fulltier_daily.")
        df = pd.concat(parts, ignore_index=True)
        df["date"] = pd.to_datetime(df["date"])
        df = df.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
        df["series"] = df.get("series", "EQ").fillna("EQ")
        df["turnover"] = df["close"].astype(float) * df["volume"].astype(float)
        o2 = DEC_07_OHLC_1349[s]
        row_07 = pd.DataFrame([{
            "symbol": s,
            "date": exec_dt,
            "open": o2["open"],
            "high": o2["high"],
            "low": o2["low"],
            "close": o2["close"],
            "volume": float(df["volume"].iloc[-1]),
            "series": "EQ",
            "turnover": o2["close"] * float(df["volume"].iloc[-1]),
        }])
        universe[s] = pd.concat([df, row_07], ignore_index=True)
    return universe


def run_replay(universe: Dict[str, pd.DataFrame], bench: pd.Series, amo_reserve_pct: float = 0.0):
    mock_db = ParityMockDb()
    sid = "replay_50k_10slots"
    cfg = PaperTradingConfig(
        strategy_id=sid,
        portfolio_size=10,
        max_open_positions=10,
        initial_capital=50_000.0,
        rebalance_hold_rank_buffer=1000,
        execution_approach="APPROACH_3",
        unaffordable_policy="TRY_NEXT",
        max_entry_price=1000.0,
        execution_mode="day_limit",
        sizing_basis="prev_close",
        amo_cash_reserve_pct=amo_reserve_pct,
        slippage_model="flat",
        slippage_pct=0.0,
        round_limit_to_tick=True,
        brokerage_per_order=0.0,
        dp_charge_sell=14.75,
        telegram_enabled=False,
    )
    strat = TrendMomentumPITStrategy(config=cfg, benchmark=bench)
    mgr = PaperTradingManager(strategy=strat, config=cfg, db=mock_db)
    mgr.initialize_portfolio()

    # Seed exact 2026-12-04 staged orders (identical ranks & closes as live 2026-12-04 pipeline)
    now_iso = datetime.now(timezone.utc).isoformat()
    mock_db.strategies.update_one(
        {"strategy_id": sid, "mode": "paper"},
        {"$set": {"last_signal_date": "2026-12-04"}},
    )
    for sym, rank_lbl, dec_close in DEC_04_ORDERS:
        limit_px = round_to_nse_tick(dec_close * (1.0 + cfg.limit_cap_pct), "down")
        sh = calc_prev_close_buy_shares(
            slot_budget=5000.0,
            prev_close=dec_close,
            limit_px=limit_px,
            amo_cash_reserve_pct=amo_reserve_pct,
            fees_buffer_pct=cfg.fees_buffer_pct,
        )
        mock_db.orders.insert_one({
            "order_id": f"ORD_BUY_{sid}_2026-12-04_{sym}",
            "strategy_id": sid,
            "mode": "paper",
            "symbol": sym,
            "action": "BUY",
            "shares": sh,
            "price": dec_close,
            "limit_price": limit_px,
            "order_type": "LIMIT_AMO",
            "status": "PENDING_OPEN",
            "reason": rank_lbl,
            "signal_date": "2026-12-04",
            "execution_date": None,
            "created_at": now_iso,
        })

    exec_res = mgr.execute_morning_fills(universe, pd.Timestamp("2026-12-07"))
    return mock_db, exec_res


def main() -> None:
    live_db = MongoDatabase.get_instance()
    if not live_db.ping():
        raise RuntimeError("Cannot connect to MongoDB Atlas (read-only load).")

    b_rows = list(live_db.get_collection("benchmark_ohlcv").find({"symbol": "^CRSLDX"}, {"_id": 0, "date": 1, "close": 1}))
    b_df = pd.DataFrame(b_rows)
    b_df["date"] = pd.to_datetime(b_df["date"])
    bench = b_df.drop_duplicates("date", keep="last").sort_values("date").set_index("date")["close"]

    universe = load_replay_universe(live_db)
    mock_db, exec_res = run_replay(universe, bench, amo_reserve_pct=0.0)

    dhan_by_sym = {f["symbol"]: f for f in DEC_07_LIVE_FILLS}
    exec_by_sym = {e["symbol"]: e for e in mock_db.executions.docs if e["action"] == "BUY"}
    pos_by_sym = {p["symbol"]: p for p in mock_db.positions.docs}

    rows = []
    tot_shortfall_num = 0.0
    tot_shortfall_den = 0.0
    for sym, _, dec_close in DEC_04_ORDERS:
        ex = exec_by_sym.get(sym)
        dh = dhan_by_sym[sym]
        nse_op = DEC_07_NSE_OPENS[sym]
        lim_px = round_to_nse_tick(dec_close * 1.02, "down")
        eng_qty = int(ex["shares"]) if ex else 0
        eng_raw = float(ex["raw_fill_price"]) if ex else None
        eng_type = ex["fill_type"] if ex else "SKIPPED"
        dh_qty = int(dh["qty"])
        dh_px = float(dh["price"])
        slip_bps = round((dh_px - nse_op) / nse_op * 10000.0, 2)
        tot_shortfall_num += (dh_px - nse_op) * dh_qty
        tot_shortfall_den += nse_op * dh_qty
        rows.append({
            "symbol": sym,
            "dec_close": dec_close,
            "tick_limit": lim_px,
            "nse_open": nse_op,
            "engine_qty": eng_qty,
            "dhan_qty": dh_qty,
            "qty_match": eng_qty == dh_qty,
            "engine_raw_px": eng_raw,
            "engine_fill_type": eng_type,
            "dhan_px": dh_px,
            "dhan_vs_open_bps": slip_bps,
        })

    df_out = pd.DataFrame(rows)
    df_out.to_csv(OUT_DIR / "replay_2026_12_07.csv", index=False)

    summary = {
        "ohlc_snapshot_ts": "2026-12-07T13:49:26.218+05:30",
        "filled_positions": len(pos_by_sym),
        "qty_exact_matches": int(df_out["qty_match"].sum()),
        "engine_cash_left": round(float(exec_res["cash"]), 2),
        "engine_holdings_val": round(float(exec_res["holdings_val"]), 2),
        "engine_nav": round(float(exec_res["nav"]), 2),
        "dhan_shortfall_vs_open_inr": round(tot_shortfall_num, 2),
        "dhan_shortfall_vs_open_bps": round(tot_shortfall_num / tot_shortfall_den * 10000.0, 2),
    }
    (OUT_DIR / "replay_2026_12_07_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== 2026-12-07 PRE-OPEN REPLAY AUDIT (day_limit + prev_close + tick rounding) ===")
    print(f"Snapshot: {summary['ohlc_snapshot_ts']} | Filled: {summary['filled_positions']}/10 | Qty matches: {summary['qty_exact_matches']}/10")
    print(f"Engine Cash Left: Rs {summary['engine_cash_left']:,.2f} | Holdings MTM: Rs {summary['engine_holdings_val']:,.2f} | NAV: Rs {summary['engine_nav']:,.2f}")
    print(f"Pure Broker Shortfall vs NSE Open: Rs {summary['dhan_shortfall_vs_open_inr']:+,.2f} ({summary['dhan_shortfall_vs_open_bps']:+.2f} bps)\n")
    print(df_out.to_string(index=False))


if __name__ == "__main__":
    main()
