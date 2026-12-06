"""Research-only replay of frozen Stage A entries under production daily-exit predicates."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(Path(__file__).parent)]
from swing_stage_a import PANEL, OUT, START, END, FAMILIES, cfg, attempt_entry, hash_file
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from nse_quant_lab.execution import is_locked_down

HERE = Path(__file__).parent
DEST = OUT / "exit_compatibility"
PROTOCOL = HERE / "EXIT_COMPAT_PROTOCOL_2026-12-03.md"
ARMS = ("X02_EMA100", "X03_SMA150", "X04_ATR5")


def decorate(d):
    """Use exact production indicator functions, without selecting production candidates."""
    d = d.sort_values("date").reset_index(drop=True).copy()
    tm = TrendMomentumPITStrategy(config=cfg())
    mn = MinerviniStrategy(config=cfg())
    ind = tm.compute_indicators(d)
    mini = mn.compute_indicators(d)
    d["ema100"] = ind.ema100.to_numpy()
    d["atr10"] = ind.atr10.to_numpy()
    d["sma150"] = mini.sma150.to_numpy()
    d["adt_prev"] = ind.adt_prev.to_numpy()
    d["sig_prev"] = ind.sig_prev.to_numpy()
    return d


def timeline_from_panel(panel):
    dates = sorted(pd.Timestamp(x) for x in panel.loc[(panel.date >= START) & (panel.date <= END), "date"].unique())
    index = {dt: i for i, dt in enumerate(dates)}
    return {"dates": dates, "index": index, **{dt: (i, dates[i+1] if i+1 < len(dates) else pd.NaT) for i, dt in enumerate(dates)}}


def signal_entry(d, rec, timeline, strategy, wide=False):
    # The original Stage A opening model is authoritative for the <=8% cohort.
    a = attempt_entry(d, rec, timeline, strategy, cfg())
    if not wide or a["status"] != "STOP_GT_8PCT":
        return a
    risk_pct = float(a["stop_pct"])
    if not (.08 < risk_pct <= .20):
        return {"status": "WIDE_GT_20PCT", "stop_pct": risk_pct}
    # Reconstruct the same open/slippage/fees, with a 1%-of-100k risk budget.
    t = int(rec["signal_i"]); bar = d.iloc[t+1]
    op = float(bar.raw_open); factor = float(bar.price_adjustment_factor)
    lag_adt, lag_sig = float(bar.adt_prev), float(bar.sig_prev)
    allocation = min(20000.0, 1000.0/risk_pct, .10*lag_adt)
    if allocation < op:
        return {"status": "WIDE_UNAFFORDABLE", "stop_pct": risk_pct}
    rough = max(1, int(allocation//op))
    slip = strategy.slippage_pct_for(str(rec["symbol"]), {"adt_prev":lag_adt,"sig_prev":lag_sig}, op, rough, "BUY")
    fill = op*(1+slip)
    shares = int(allocation//(fill*(1+cfg().fees_buffer_pct)))
    if shares < 1:
        return {"status": "WIDE_UNAFFORDABLE", "stop_pct": risk_pct}
    fee = calc_buy_fees_exact(shares*fill, pd.Timestamp(bar.date), cfg())["total"]
    while shares and shares*fill+fee > allocation:
        shares -= 1
        fee = calc_buy_fees_exact(shares*fill, pd.Timestamp(bar.date), cfg())["total"]
    if not shares:
        return {"status": "WIDE_UNAFFORDABLE", "stop_pct": risk_pct}
    adjusted = fill*factor; risk = adjusted-float(rec["stop_adjusted"])
    pct = risk/adjusted
    if pct > .20:
        return {"status": "WIDE_GT_20PCT", "stop_pct": pct}
    return {"status":"FILLED", "entry_i":t+1, "entry_date":pd.Timestamp(bar.date), "entry_raw_open":op,
            "entry_fill":fill, "entry_adjusted":adjusted,"entry_factor":factor,"shares":shares,
            "buy_fee":fee,"buy_slippage":slip,"stop_pct":pct,"initial_r":risk,
            "stop_adjusted":float(rec["stop_adjusted"]),"notional":shares*fill+fee,
            "retrospective_entry_locked":False}


def simulate_trend(d, rec, entry, arm, timeline, strategy):
    if entry["status"] != "FILLED":
        return {"status":entry["status"]}
    j = int(entry["entry_i"]); dates = d.date.to_numpy(); factor=d.price_adjustment_factor.to_numpy(float)
    exit_idx = None; reason = ""; deferred = 0; triggered = None
    peak_close = float(d.close.iloc[j]); trail = -np.inf
    for k in range(j, len(d)):
        day = pd.Timestamp(dates[k]); global_i = timeline["index"].get(day)
        if global_i is None: break
        if k > j and (pd.Timestamp(dates[k-1]) not in timeline["index"] or
                      global_i != timeline["index"][pd.Timestamp(dates[k-1])]+1):
            return {"status":"MISSING_HELD_BAR", "missing_date":day}
        if triggered is not None:
            prev = k-1
            prev_close = float(d.raw_close.iloc[prev])/(factor[k]/factor[prev])
            if is_locked_down(float(d.raw_open.iloc[k]),float(d.raw_high.iloc[k]),float(d.raw_low.iloc[k]),
                              float(d.raw_close.iloc[k]),prev_close):
                deferred += 1
                continue
            exit_idx=k; break
        # The exact production predicates operate on close and prepared indicators.
        if arm == "X02_EMA100":
            call = strategy.evaluate_daily_exits({str(rec["symbol"]):d.iloc[[k]]},day,
                        {str(rec["symbol"]):{"entry_date":entry["entry_date"]}},cfg())
            hit = str(rec["symbol"]) in call
            if hit: reason=call[str(rec["symbol"]) ]
        elif arm == "X03_SMA150":
            call = strategy.evaluate_daily_exits({str(rec["symbol"]):d.iloc[[k]]},day,
                        {str(rec["symbol"]):{"entry_date":entry["entry_date"]}},cfg())
            hit = str(rec["symbol"]) in call
            if hit: reason=call[str(rec["symbol"]) ]
        else:
            hit = np.isfinite(trail) and float(d.close.iloc[k]) < trail
            if hit: reason="ATR5_TRAIL"
            peak_close=max(peak_close,float(d.close.iloc[k]))
            atr=float(d.atr10.iloc[k])
            if np.isfinite(atr):trail=max(trail,peak_close-5*atr)
        if hit:
            if k+1>=len(d) or timeline["index"].get(day,10**9)+1>=len(timeline["dates"]):
                return {"status":"CENSORED_PENDING_EXIT", "trigger_date":day}
            triggered=k
    if exit_idx is None:
        last=d.iloc[-1]
        return {"status":"CENSORED_OPEN", "last_date":pd.Timestamp(last.date),
                "last_adjusted_close":float(last.close), "marked_return_pct":100*(float(last.close)/entry["entry_adjusted"]-1)}
    fac=float(factor[exit_idx]); ratio=fac/float(entry["entry_factor"])
    shares=float(entry["shares"])*ratio
    if not np.isclose(shares,round(shares),atol=1e-7,rtol=0):
        return {"status":"FRACTIONAL_ENTITLEMENT"}
    if any(factor[k]!=factor[k-1] and not bool(d.share_action_verified.iloc[k]) for k in range(j+1,exit_idx+1)):
        return {"status":"UNVERIFIED_ACTION"}
    raw=float(d.raw_open.iloc[exit_idx])
    slip=strategy.slippage_pct_for(str(rec["symbol"]),{"adt_prev":float(d.adt_prev.iloc[exit_idx]),
          "sig_prev":float(d.sig_prev.iloc[exit_idx])},raw,int(round(shares)),"SELL")
    fill=raw*(1-slip); gross_proceeds=shares*raw; net_proceeds=shares*fill
    fee=calc_sell_fees_exact(net_proceeds,pd.Timestamp(dates[exit_idx]),cfg())["total"]
    pnl=net_proceeds-fee-float(entry["notional"])
    risk_cash=float(entry["shares"])*float(entry["initial_r"])/float(entry["entry_factor"])
    # Exclude unknowable high/low after an opening sale from MAE/MFE.
    path=d.iloc[j:exit_idx]
    lows=np.r_[path.low.to_numpy(float),raw*fac]
    highs=np.r_[path.high.to_numpy(float),raw*fac]
    mae=100*(lows.min()/float(entry["entry_adjusted"])-1)
    mfe=100*(highs.max()/float(entry["entry_adjusted"])-1)
    gross_pct=(100*(gross_proceeds-float(entry["shares"])*float(entry["entry_raw_open"]))
               /(float(entry["shares"])*float(entry["entry_raw_open"])))
    net_pct=100*pnl/float(entry["notional"])
    return {"status":"FILLED","exit_date":pd.Timestamp(dates[exit_idx]),"exit_reason":reason,
            "exit_raw_open":raw,"exit_nominal_fill":fill,"exit_fee":fee,"exit_slippage":slip,
            "shares_at_exit":shares,"net_pnl":pnl,"net_r_reference":pnl/risk_cash,
            "gross_return_pct":gross_pct,"net_return_pct":net_pct,"hold_sessions":timeline["index"][pd.Timestamp(dates[exit_idx])]-timeline["index"][pd.Timestamp(dates[j])],
            "mae_pct":mae,"mfe_pct":mfe,"mfe_retained_pct":100*(fill*fac/entry["entry_adjusted"]-1)/mfe if mfe>0 else np.nan,
            "circuit_deferred_days":deferred,"cost_drag_pct":gross_pct-net_pct}


def directional(d, rec, entry_status):
    t=int(rec["signal_i"]); out={"signal_id":rec["signal_id"],"symbol":rec["symbol"],"pattern":rec["pattern"],
                                  "signal_date":rec["signal_date"],"entry_status":entry_status}
    c0=float(d.close.iloc[t])
    for h in (5,10,20,40):
        end=t+h
        if end>=len(d):
            out[f"ret_{h}"]=np.nan
            continue
        out[f"ret_{h}"]=100*(float(d.close.iloc[end])/c0-1)
        hi=float(d.high.iloc[t+1:end+1].max())
        for threshold in (5,10,15,20):
            out[f"hit_{threshold}_{h}"]=hi>=c0*(1+threshold/100)
    return out


def main(smoke=False):
    dest=DEST/("smoke" if smoke else "historical")
    dest.mkdir(parents=True,exist_ok=True)
    source=OUT/"historical"
    raw=pd.read_parquet(source/"raw_signals.parquet")
    original=pd.read_parquet(source/"trade_ledger.parquet")
    if smoke: raw=raw[raw.symbol.isin(sorted(raw.symbol.unique())[:30])].copy()
    else: raw=raw[raw.pattern.isin((*FAMILIES,"B01_52WH","B02_MOM"))].copy()
    panel=pd.read_parquet(PANEL)
    timeline=timeline_from_panel(panel)
    symbol_groups={s:g for s,g in panel[panel.symbol.isin(raw.symbol.unique())].groupby("symbol",sort=False)}
    tm=TrendMomentumPITStrategy(config=cfg()); mn=MinerviniStrategy(config=cfg())
    ledger=[]; diag=[]
    for n,(sym,group) in enumerate(symbol_groups.items(),1):
        d=decorate(group)
        for rec in raw.loc[raw.symbol==sym].to_dict("records"):
            rec["signal_i"]=int(np.searchsorted(d.date.to_numpy(),np.datetime64(rec["signal_date"])))
            if rec["signal_i"]>=len(d) or pd.Timestamp(d.date.iloc[rec["signal_i"]])!=pd.Timestamp(rec["signal_date"]):
                raise ValueError(f"Signal missing from canonical panel: {rec['signal_id']}")
            e=signal_entry(d,rec,timeline,tm)
            diag.append(directional(d,rec,e["status"]))
            wide=(e["status"]=="STOP_GT_8PCT")
            ew=signal_entry(d,rec,timeline,tm,wide=True) if wide else None
            for cohort,entry in (("CORE",e),("WIDE",ew)):
                if entry is None or (cohort=="WIDE" and entry["status"]=="STOP_GT_8PCT"):
                    continue
                for arm,strategy in ((ARMS[0],tm),(ARMS[1],mn),(ARMS[2],tm)):
                    r=simulate_trend(d,rec,entry,arm,timeline,strategy)
                    ledger.append({"signal_id":rec["signal_id"],"symbol":sym,"pattern":rec["pattern"],
                                   "signal_date":rec["signal_date"],"cohort":cohort,"arm":arm,
                                   "entry_status":entry["status"],"entry_date":entry.get("entry_date"),
                                   "entry_fill":entry.get("entry_fill"),"entry_shares":entry.get("shares"),
                                   "entry_notional":entry.get("notional"),"reference_stop_pct":entry.get("stop_pct"),**r})
        if n%250==0: print("symbols",n,"of",len(symbol_groups),flush=True)
    pd.DataFrame(ledger).to_parquet(dest/"trade_ledger.parquet",index=False)
    pd.DataFrame(diag).to_parquet(dest/"directional.parquet",index=False)
    manifest={"panel_sha256":hash_file(PANEL),"source_manifest_sha256":hash_file(source/"manifest.json"),
              "protocol_sha256":hash_file(PROTOCOL),"runner_sha256":hash_file(Path(__file__)),
              "raw_signals":len(raw),"ledger_rows":len(ledger),"smoke":smoke}
    (dest/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    print(manifest)


if __name__=="__main__":
    main("--smoke" in sys.argv)
