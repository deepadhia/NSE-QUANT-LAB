"""Independent saved-order reconciliation and fixed +1 exchange-session stress."""
from pathlib import Path
import sys
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from nse_quant_lab.price_basis import nominal_price
from nse_quant_lab.fees import calc_buy_fees_exact
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from phase1a2_entry_timing import config, outcome

PANEL = ROOT / "external/nse_archive/clean_panel_execution_v2.parquet"
OUT = ROOT / "results/research/technical_patterns_2026_12/phase1a_2_entry_timing/historical"


def fill_at(src, t, j, strat, cfg):
    if j >= len(src):
        return {"status": "NO_EXECUTION_BAR", "entry_i": None}
    signal, bar = src.iloc[t], src.iloc[j]
    if str(bar.series) != "EQ":
        return {"status": "NON_EQ_OPEN", "entry_i": None}
    op = float(bar.raw_open)
    if not np.isfinite(op) or op <= 0:
        return {"status": "INVALID_OPEN", "entry_i": None}
    if op > nominal_price(signal)/(float(bar.price_adjustment_factor)/float(signal.price_adjustment_factor))*(1+cfg.limit_cap_pct):
        return {"status": "GAP_CAP", "entry_i": None}
    budget = cfg.initial_capital/cfg.portfolio_size
    adt = float(src.adt_prev.iloc[j])
    sig = float(src.sig_prev.iloc[j])
    alloc = min(budget, .1*adt) if np.isfinite(adt) else 0.0
    if alloc < .25*budget:
        return {"status": "PARTICIPATION", "entry_i": None}
    slip = strat.slippage_pct_for(str(signal.symbol), {"adt_prev": adt, "sig_prev": sig}, op,
                                  max(1, int(alloc/op)), "BUY")
    px = op*(1+slip)
    shares = int(alloc//(px*(1+cfg.fees_buffer_pct)))
    if shares < 1:
        return {"status": "UNAFFORDABLE", "entry_i": None}
    fee = calc_buy_fees_exact(shares*px, pd.Timestamp(bar.date), cfg)["total"]
    while shares and shares*px+fee > budget:
        shares -= 1
        fee = calc_buy_fees_exact(shares*px, pd.Timestamp(bar.date), cfg)["total"]
    if shares < 1:
        return {"status": "UNAFFORDABLE", "entry_i": None}
    return {"status": "FILLED", "entry_i": j, "entry_date": bar.date, "raw_open": op,
            "fill_price": px, "shares": shares, "buy_fees": fee, "slippage": slip,
            "entry_factor": float(bar.price_adjustment_factor), "capital": budget,
            "cash": budget-shares*px-fee}


def main():
    cfg = config()
    x = pd.read_parquet(OUT / "entry_opportunities.parquet")
    panel = pd.read_parquet(PANEL, columns=["symbol", "date", "series", "open", "high", "low", "close",
                                              "raw_open", "raw_high", "raw_low", "raw_close", "turnover",
                                              "price_adjustment_factor"])
    timeline = sorted(pd.to_datetime(panel.date.unique()).tolist())
    timeline_ix = {d: i for i, d in enumerate(timeline)}
    selected = set(x.symbol)
    by_symbol = {sym: g.sort_values("date").reset_index(drop=True)
                 for sym, g in panel.groupby("symbol", sort=False) if sym in selected}
    del panel
    strat = {"trend_momentum_pit": TrendMomentumPITStrategy(config=cfg, use_regime=False),
             "minervini_trend_template": MinerviniStrategy(config=cfg, use_regime=False)}
    result = []
    for sym, group in x.groupby("symbol", sort=False):
        src = by_symbol[sym].copy()
        src["adt_prev"] = src.turnover.rolling(50, min_periods=50).median().shift(1)
        src["sig_prev"] = src.close.pct_change().rolling(20, min_periods=10).std().shift(1)
        date_ix = {d: i for i, d in enumerate(src.date)}
        for r in group.itertuples(index=False):
            if pd.isna(r.trigger_date):
                result.append({"strategy": r.strategy, "symbol": sym, "decision_date": r.decision_date,
                               "arm": r.arm, "recomputed_status": "NO_TRIGGER", "stress_status": "NO_TRIGGER",
                               "stress_net_liq_pct": 0.0, "saved_reconciles": r.status == "NO_TRIGGER"})
                continue
            t = date_ix.get(pd.Timestamp(r.trigger_date))
            if t is None:
                raise ValueError(f"Missing trigger bar {sym} {r.trigger_date}")
            gi = timeline_ix[pd.Timestamp(r.trigger_date)]
            normal_day = timeline[gi+1] if gi+1 < len(timeline) else None
            delayed_day = timeline[gi+2] if gi+2 < len(timeline) else None
            n = fill_at(src, t, date_ix[normal_day], strat[r.strategy], cfg) if normal_day in date_ix else {"status": "MISSING_EXCHANGE_SESSION_BAR"}
            s = fill_at(src, t, date_ix[delayed_day], strat[r.strategy], cfg) if delayed_day in date_ix else {"status": "MISSING_EXCHANGE_SESSION_BAR"}
            compatible = n["status"] == r.status
            if compatible and n["status"] == "FILLED":
                compatible = (pd.Timestamp(n["entry_date"]) == pd.Timestamp(r.entry_date)
                              and np.isclose(n["fill_price"], r.entry_fill, atol=1e-8)
                              and np.isclose(outcome(src,n,pd.Timestamp(r.endpoint),cfg)["net_liq_pct"],r.net_liq_pct,atol=1e-8))
            result.append({"strategy": r.strategy, "symbol": sym, "decision_date": r.decision_date,
                           "arm": r.arm, "recomputed_status": n["status"], "saved_reconciles": compatible,
                           "recomputed_shares": n.get("shares", np.nan), "recomputed_buy_fees": n.get("buy_fees", np.nan),
                           "stress_status": s["status"],
                           "stress_net_liq_pct": outcome(src,s,pd.Timestamp(r.endpoint),cfg)["net_liq_pct"]})
    audit = pd.DataFrame(result)
    audit.to_parquet(OUT / "execution_reconciliation_and_delay.parquet", index=False)
    print("rows", len(audit), "mismatches", int((~audit.saved_reconciles).sum()))
    print(audit.groupby(["strategy", "arm"])["stress_net_liq_pct"].mean().round(2).to_string())

if __name__ == "__main__":
    main()
