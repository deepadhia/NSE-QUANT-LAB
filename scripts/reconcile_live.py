#!/usr/bin/env python3
"""
reconcile_live.py -- Dry-Run / Apply Broker Reconciliation CLI (Dhan -> MongoDB).

Defaults to --dry-run (strictly read-only). Pass --apply explicitly to persist
broker truth to MongoDB (with automatic pre-write JSON backup + shadow_state snapshot).

Examples:
  # Mode A: Preview 2026-12-07 10-position sync (read-only)
  python scripts/reconcile_live.py --sync-2026-12-07 --dry-run --cash 1560.00

  # Mode A: Apply 2026-12-07 sync to MongoDB with exact broker ledger cash
  python scripts/reconcile_live.py --sync-2026-12-07 --apply --cash 1560.00

  # Mode B: EOD Dhan Tradebook CSV reconciliation
  python scripts/reconcile_live.py --csv path/to/dhan_tradebook.csv --date 2026-12-08 --cash 2500.00 --apply --notify
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

from nse_quant_lab.db.mongo_client import MongoDatabase
from nse_quant_lab.notifications.telegram import TelegramNotifier
from nse_quant_lab.reconciliation import (
    DEC_07_LIVE_FILLS,
    DEC_07_NSE_OPENS,
    DEFAULT_STRATEGY_ID,
    DhanHQClient,
    parse_dhan_tradebook_csv,
    reconcile_portfolio,
)


def _print_table(res: dict) -> None:
    s = res["summary"]
    mode_lbl = "APPLY (COMMITTED)" if res["applied"] else "DRY-RUN (READ-ONLY)"
    print(f"\n=== RECONCILIATION [{mode_lbl}] | {s['exec_date']} ===")
    if res.get("backup_path"):
        print(f"Backup written: {res['backup_path']}")
    print(
        f"Live  (Dhan)  : NAV=Rs {s['live_nav']:,.2f} | Holdings=Rs {s['live_holdings_val']:,.2f} "
        f"| Cash=Rs {s['live_cash']:,.2f} | Pos={s['live_positions']}"
    )
    print(
        f"Model (Engine): NAV=Rs {s['model_nav']:,.2f} | Cash=Rs {s['model_cash']:,.2f} | Pos={s['model_positions']}"
    )
    print(f"NAV Delta     : Rs {s['nav_delta_inr']:+,.2f}")
    print(f"Shortfall vs NSE Open: Rs {s['shortfall_inr']:+,.2f} ({s['shortfall_bps']:+.2f} bps)")
    print("-" * 106)
    print(
        f"{'Symbol':<12} {'Side':<4} {'DecClose':>8} {'NSEOpen':>8} {'EngQty':>6} "
        f"{'EngPx':>8} {'DhanQty':>7} {'DhanPx':>8} {'dQty':>5} {'Slip(bps)':>9} {'Status'}"
    )
    print("-" * 106)
    for r in res["audit_rows"]:
        eng_px = f"{r['engine_price']:.2f}" if r["engine_price"] is not None else "SKIPPED"
        nse_op = f"{r['nse_open']:.2f}" if r["nse_open"] is not None else "n/a"
        brk_px = f"{r['broker_price']:.2f}" if r["broker_price"] is not None else "n/a"
        slip = f"{r['slippage_bps']:+.2f}" if r["slippage_bps"] is not None else "n/a"
        flag = " [OUTLIER]" if r.get("outlier") else ""
        print(
            f"{r['symbol']:<12} {r['side']:<4} {r['decision_close']:>8.2f} {nse_op:>8} "
            f"{r['engine_qty']:>6d} {eng_px:>8} {r['broker_qty']:>7d} {brk_px:>8} "
            f"{r['qty_diff']:>+5d} {slip:>9} {r['engine_fill_type']}{flag}"
        )
    print("-" * 106)
    print("\n--- Telegram Summary Preview ---")
    print(res["telegram_text"])
    print("--------------------------------\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile NSE-QUANT-LAB MongoDB state against Dhan broker truth.")
    parser.add_argument("--strategy-id", default=DEFAULT_STRATEGY_ID)
    parser.add_argument("--mode", default=os.environ.get("EXECUTION_MODE", "paper"))
    parser.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"), help="Execution date YYYY-MM-DD")
    parser.add_argument("--cash", type=float, default=None, help="Exact post-charges Dhan ledger cash (INR)")
    parser.add_argument("--sync-2026-12-07", action="store_true", help="Mode A: apply authoritative 2026-12-07 10-position sync")
    parser.add_argument("--csv", default=None, help="Mode B: path to Dhan Tradebook CSV")
    parser.add_argument("--dhan-api", action="store_true", help="Mode B optional: query DhanHQ v2 endpoints for cash/holdings check")
    parser.add_argument("--backup-dir", default="results/reconcile_backups")
    parser.add_argument("--notify", action="store_true", help="Send Telegram reconciliation summary")

    grp = parser.add_mutually_exclusive_group()
    grp.add_argument("--dry-run", action="store_true", help="Preview changes without modifying MongoDB (default)")
    grp.add_argument("--apply", action="store_true", help="Persist broker truth to MongoDB")

    args = parser.parse_args()
    do_apply = bool(args.apply)

    db = MongoDatabase.get_instance()
    if not db.ping():
        print("CRITICAL: Cannot connect to MongoDB.")
        return 1

    nse_opens = None
    if args.sync_2026_12_07:
        exec_date = "2026-12-07"
        broker_fills = DEC_07_LIVE_FILLS
        nse_opens = DEC_07_NSE_OPENS
    elif args.csv:
        exec_date = args.date
        broker_fills = parse_dhan_tradebook_csv(args.csv, trade_date=exec_date)
        if not broker_fills:
            print(f"ERROR: No matching NSE fills found in CSV '{args.csv}' for {exec_date}.")
            return 1
    else:
        print("ERROR: Specify either --sync-2026-12-07 or --csv <dhan_tradebook.csv>.")
        return 1

    cash = args.cash
    if args.dhan_api:
        client = DhanHQClient()
        fund = client.fetch_fund_limit()
        if cash is None and "availabelBalance" in fund:
            cash = float(fund["availabelBalance"])
        elif cash is None and "availableBalance" in fund:
            cash = float(fund["availableBalance"])

    if cash is None:
        print("ERROR: --cash <float> is required (pass exact Dhan ledger cash, e.g. --cash 1560.00).")
        return 1

    # Load historical bars only for symbols not yet in positions so new entries (e.g. SETL) receive exact structural stops
    pit_universe = None
    existing_syms = {p["symbol"] for p in db.positions.find({"strategy_id": args.strategy_id, "mode": args.mode}, {"symbol": 1})}
    new_syms = [bf["symbol"] for bf in broker_fills if bf.get("side", "BUY") == "BUY" and bf["symbol"] not in existing_syms]
    if new_syms:
        import pandas as pd
        panel = Path(__file__).resolve().parents[1] / "external" / "nse_archive" / "clean_panel_execution_v2_from2014.parquet"
        pit_universe = {}
        panel_rows = {}
        if panel.exists():
            try:
                import pyarrow.dataset as ds
                tbl = ds.dataset(str(panel)).to_table(filter=ds.field("symbol").isin(new_syms))
                pdf = tbl.to_pandas()
                for sym, g in pdf.groupby("symbol"):
                    panel_rows[sym] = g
            except Exception:
                pass
        fulltier_coll = db.get_collection("upstox_fulltier_daily")
        for sym in new_syms:
            parts = [panel_rows[sym]] if sym in panel_rows else []
            live_docs = list(fulltier_coll.find({"symbol": sym, "date": {"$lte": exec_date}}, {"_id": 0}))
            if live_docs:
                parts.append(pd.DataFrame(live_docs))
            if parts:
                df_sym = pd.concat(parts, ignore_index=True)
                df_sym["date"] = pd.to_datetime(df_sym["date"])
                pit_universe[sym] = df_sym.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)

    res = reconcile_portfolio(
        db=db,
        strategy_id=args.strategy_id,
        mode=args.mode,
        broker_fills=broker_fills,
        broker_cash=cash,
        exec_date=exec_date,
        nse_opens=nse_opens,
        apply=do_apply,
        backup_dir=args.backup_dir,
        pit_universe=pit_universe,
    )
    _print_table(res)

    if args.notify:
        notifier = TelegramNotifier()
        sent = notifier.send_message(res["telegram_text"])
        print(f"Telegram notification sent: {sent}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
