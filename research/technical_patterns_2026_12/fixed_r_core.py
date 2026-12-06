"""Detector-independent fixed-R opening and exit execution.

Function bodies are extracted unchanged from the frozen Stage A runner; keep
parity tests against that archived source when changing this module.
"""
from __future__ import annotations
import sys
from pathlib import Path
import numpy as np
import pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from nse_quant_lab.execution import is_locked_down, is_locked_up

def attempt_entry(d, rec, timeline, strat, config):
    t=int(rec["signal_i"])
    if t+1>=len(d): return {"status":"NO_NEXT_BAR"}
    ex_global=timeline.get(pd.Timestamp(rec["signal_date"]))
    if ex_global is None: return {"status":"NO_EXCHANGE_DATE"}
    expected=ex_global[1]
    if pd.Timestamp(d.date.iloc[t+1])!=expected: return {"status":"MISSING_EXCHANGE_BAR"}
    bar=d.iloc[t+1]
    if str(bar.series)!="EQ": return {"status":"NON_EQ_ENTRY"}
    op=float(bar.raw_open)
    if not np.isfinite(op) or op<=0: return {"status":"BAD_OPEN"}
    factor=float(bar.price_adjustment_factor)
    signal_factor=float(d.price_adjustment_factor.iloc[t])
    if op>float(d.raw_close.iloc[t])/(factor/signal_factor)*(1+config.limit_cap_pct):
        return {"status":"GAP_CAP"}
    budget=20000.0
    lag_adt=float(d.adt_prev.iloc[t+1]); lag_sig=float(d.sig_prev.iloc[t+1])
    alloc=min(budget,.10*lag_adt) if np.isfinite(lag_adt) else 0.0
    if alloc<.25*budget: return {"status":"PARTICIPATION"}
    rough=max(1,int(alloc//op))
    slip=strat.slippage_pct_for(rec["symbol"],{"adt_prev":lag_adt,"sig_prev":lag_sig},op,rough,"BUY")
    fill=op*(1+slip)
    shares=int(alloc//(fill*(1+config.fees_buffer_pct)))
    if shares<1: return {"status":"UNAFFORDABLE"}
    fee=calc_buy_fees_exact(shares*fill,pd.Timestamp(bar.date),config)["total"]
    while shares>0 and shares*fill+fee>budget:
        shares-=1; fee=calc_buy_fees_exact(shares*fill,pd.Timestamp(bar.date),config)["total"]
    if shares<1:return {"status":"UNAFFORDABLE"}
    entry_adj=fill*factor
    risk=entry_adj-float(rec["stop_adjusted"])
    if risk<=0:return {"status":"INVALID_R","stop_pct":np.nan}
    stop_pct=risk/entry_adj
    if stop_pct>.08:return {"status":"STOP_GT_8PCT","stop_pct":stop_pct}
    previous_close=float(d.raw_close.iloc[t])/(factor/signal_factor)
    locked_proxy=is_locked_up(op,float(bar.raw_high),float(bar.raw_low),float(bar.raw_close),previous_close)
    return {"status":"FILLED","entry_i":t+1,"entry_date":pd.Timestamp(bar.date),"entry_raw_open":op,
            "entry_fill":fill,"entry_adjusted":entry_adj,"entry_factor":factor,"shares":shares,
            "buy_fee":fee,"buy_slippage":slip,"stop_pct":stop_pct,"initial_r":risk,
            "stop_adjusted":float(rec["stop_adjusted"]),"notional":shares*fill+fee,
            "retrospective_entry_locked":locked_proxy}


def simulate(d, entry, rr, timeline, strat, config):
    if entry["status"]!="FILLED":return {"status":entry["status"]}
    j=int(entry["entry_i"]); stop=float(entry["stop_adjusted"])
    target=float(entry["entry_adjusted"]+rr*entry["initial_r"])
    dates=d.date.to_numpy(); factor=d.price_adjustment_factor.to_numpy(float)
    o,h,l,c=[d[x].to_numpy(float) for x in ("open","high","low","close")]
    raw_open=d.raw_open.to_numpy(float)
    g0=timeline[pd.Timestamp(dates[j])][0]
    event=""; exit_i=None; exit_adj=np.nan; ambiguous=False; entry_day_touch=False; gap_loss=False
    end_global=min(g0+40,len(timeline["dates"])-1)
    for g in range(g0,end_global+1):
        dt=timeline["dates"][g]
        k=int(np.searchsorted(dates,np.datetime64(dt)))
        if k>=len(d) or pd.Timestamp(dates[k])!=dt:
            return {"status":"MISSING_HELD_BAR","entry_date":entry["entry_date"],"missing_date":dt}
        if g==g0:
            if l[k]<=stop or h[k]>=target:
                entry_day_touch=True
                ambiguous=bool(l[k]<=stop and h[k]>=target)
                if g+1>=len(timeline["dates"]):return {"status":"CENSORED_ENTRY_DAY_TOUCH"}
                next_dt=timeline["dates"][g+1]
                kk=int(np.searchsorted(dates,np.datetime64(next_dt)))
                if kk>=len(d) or pd.Timestamp(dates[kk])!=next_dt:return {"status":"MISSING_HELD_BAR","missing_date":next_dt}
                exit_i=kk;exit_adj=raw_open[kk]*factor[kk];event="ENTRY_DAY_TOUCH_NEXT_OPEN"
                break
            continue
        if g==g0+40:
            exit_i=k;exit_adj=raw_open[k]*factor[k];event="TIME_40_OPEN";break
        op_adj=raw_open[k]*factor[k]
        if op_adj<=stop:
            exit_i=k;exit_adj=op_adj;event="STOP_GAP";gap_loss=True;break
        if op_adj>=target:
            exit_i=k;exit_adj=op_adj;event="TARGET_GAP";break
        if l[k]<=stop and h[k]>=target:ambiguous=True
        if l[k]<=stop:
            exit_i=k;exit_adj=stop;event="STOP";break
        if h[k]>=target:
            exit_i=k;exit_adj=target;event="TARGET";break
    if exit_i is None:return {"status":"CENSORED_PANEL_END"}
    deferred=0
    if event.startswith("STOP") or event in ("ENTRY_DAY_TOUCH_NEXT_OPEN","TIME_40_OPEN"):
        while True:
            prev=max(0,exit_i-1)
            prev_close=float(d.raw_close.iloc[prev])/(factor[exit_i]/factor[prev])
            locked=is_locked_down(float(d.raw_open.iloc[exit_i]),float(d.raw_high.iloc[exit_i]),
                                  float(d.raw_low.iloc[exit_i]),float(d.raw_close.iloc[exit_i]),prev_close)
            if not locked:break
            g_next=timeline[pd.Timestamp(dates[exit_i])][0]+1
            if g_next>=len(timeline["dates"]):return {"status":"CENSORED_CIRCUIT"}
            next_dt=timeline["dates"][g_next]
            kk=int(np.searchsorted(dates,np.datetime64(next_dt)))
            if kk>=len(d) or pd.Timestamp(dates[kk])!=next_dt:
                return {"status":"MISSING_HELD_BAR","missing_date":next_dt}
            exit_i=kk;exit_adj=float(d.raw_open.iloc[kk])*factor[kk]
            deferred+=1
            if event.startswith("STOP"):
                event="STOP_LOCK_DEFERRED"
            elif event=="ENTRY_DAY_TOUCH_NEXT_OPEN":
                event="ENTRY_DAY_TOUCH_LOCK_DEFERRED"
            else:
                event="TIME_40_LOCK_DEFERRED"
    if not np.isfinite(factor[exit_i]) or factor[exit_i]<=0 or not np.isfinite(exit_adj) or exit_adj<=0:
        return {"status":"BAD_EXIT_BAR","exit_date":pd.Timestamp(dates[exit_i])}
    # Model sale slippage from lagged information; adjusted price maps back to nominal share basis.
    nominal_exit=exit_adj/factor[exit_i]
    slip=strat.slippage_pct_for(str(d.symbol.iloc[exit_i]),
        {"adt_prev":float(d.adt_prev.iloc[exit_i]),"sig_prev":float(d.sig_prev.iloc[exit_i])},
        nominal_exit,int(entry["shares"]),"SELL")
    nominal_fill=nominal_exit*(1-slip)
    ratio=factor[exit_i]/entry["entry_factor"]
    analytic_shares=entry["shares"]*ratio
    unresolved=not np.isclose(analytic_shares,round(analytic_shares),atol=1e-7,rtol=0)
    proceeds=analytic_shares*nominal_fill
    fee=calc_sell_fees_exact(proceeds,pd.Timestamp(dates[exit_i]),config)["total"]
    pnl=proceeds-fee-entry["notional"]
    initial_cash_r=entry["shares"]*entry["initial_r"]/entry["entry_factor"]
    net_r=pnl/initial_cash_r if initial_cash_r>0 else np.nan
    # Intentional correctness fix over frozen Stage A: exclude unknowable post-exit exit-day prices.
    pre=d.iloc[j:exit_i]
    if event in ("STOP","TARGET"):
        op_adj_exit=float(raw_open[exit_i]*factor[exit_i])
        lows_arr=np.r_[pre.low.to_numpy(float),op_adj_exit,exit_adj]
        highs_arr=np.r_[pre.high.to_numpy(float),op_adj_exit,exit_adj]
    else:
        lows_arr=np.r_[pre.low.to_numpy(float),exit_adj]
        highs_arr=np.r_[pre.high.to_numpy(float),exit_adj]
    mae=float(np.min(lows_arr)/entry["entry_adjusted"]-1)
    mfe=float(np.max(highs_arr)/entry["entry_adjusted"]-1)
    return {"status":"FILLED","exit_date":pd.Timestamp(dates[exit_i]),"exit_reason":event,
            "exit_nominal_fill":nominal_fill,"exit_fee":fee,"sell_slippage":slip,
            "shares_at_exit_analytic":analytic_shares,"fractional_entitlement":unresolved,
            "net_pnl":pnl,"net_r":net_r,"gross_r":(exit_adj-entry["entry_adjusted"])/entry["initial_r"],
            "hold_sessions":int(timeline[pd.Timestamp(dates[exit_i])][0]-g0),
            "mae_pct":100*mae,"mfe_pct":100*mfe,"ambiguous":ambiguous,
            "entry_day_touch":entry_day_touch,"gap_loss":gap_loss,
            "circuit_deferred_days":deferred}
