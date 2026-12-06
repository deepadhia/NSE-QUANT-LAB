"""Research-only Stage A structural-stop swing study; no production strategy changes."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).parent))
from causal_pivots import detect_causal_pivots
from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from nse_quant_lab.price_basis import nominal_price
from nse_quant_lab.execution import is_locked_down, is_locked_up
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy

PANEL = ROOT / "external/nse_archive/clean_panel_execution_v2.parquet"
OUT = ROOT / "results/research/technical_patterns_2026_12/swing_stage_a_2024_26"
START, END = pd.Timestamp("2024-01-01"), pd.Timestamp("2026-10-30")
FAMILIES = ("P01_VCP", "P02_ASC_TRI", "P03_SYM_TRI", "P04_DOUBLE_BOTTOM", "P05_IHNS", "P06_BULL_FLAG")


def cfg():
    return BacktestConfig(initial_capital=100_000.0, portfolio_size=5, max_open_positions=5,
        rebalance_hold_rank_buffer=500, min_turnover_50d=0.0, min_price=0.0,
        slippage_pct=.002, unaffordable_policy="TRY_NEXT", enforce_pit_universe=False,
        pit_top_n_liquidity=0, brokerage_per_order=0.0, dp_charge_sell=14.75,
        max_volume_participation_pct=.10, deduct_annual_tax=False, execution_approach="APPROACH_3")


def hash_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(8*1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def last_sequence(pivots, kinds, earliest):
    """Latest strict alternating subsequence; pivot and confirmation order are causal."""
    candidates = [p for p in pivots if p[0] >= earliest]
    chosen = []
    bound = float("inf")
    for kind in reversed(kinds):
        full_kind = "high" if kind == "H" else "low" if kind == "L" else kind
        possible = [p for p in candidates if p[1] == full_kind and p[0] < bound]
        if not possible:
            return None
        p = max(possible, key=lambda z: z[0])
        chosen.append(p)
        bound = p[0]
    return list(reversed(chosen))


def detect_symbol(df):
    """Return all six fixed clean-room pattern signals plus B01 and control metadata."""
    d = df.sort_values("date").reset_index(drop=True).copy()
    n = len(d)
    dates = d.date.to_numpy()
    h, l, c = [d[x].to_numpy(float) for x in ("high", "low", "close")]
    raw = d.raw_close.to_numpy(float)
    adt = d.turnover.rolling(50, min_periods=50).median().to_numpy()
    mom = d.close.pct_change(126).to_numpy()
    d["adt_prev"] = d.turnover.rolling(50, min_periods=50).median().shift(1)
    d["sig_prev"] = d.close.pct_change().rolling(20, min_periods=10).std().shift(1)
    p = detect_causal_pivots(d, 5, 5)
    pv = sorted([(int(r.pivot_idx), str(r.kind), float(r.price), int(r.confirm_idx))
                 for r in p.itertuples(index=False)], key=lambda z: z[3])
    ptr = 0
    visible = []
    rows, elig_rows = [], []
    last_emit = {}
    for t in range(252, n):
        # Only confirmed pivots strictly before breakout close are used for geometry.
        while ptr < len(pv) and pv[ptr][3] < t:
            visible.append(pv[ptr])
            ptr += 1
        dt = pd.Timestamp(dates[t])
        if dt < START or dt > END:
            continue
        if not (str(d.series.iloc[t]) == "EQ" and np.isfinite(adt[t]) and adt[t] >= 3e7
                and np.isfinite(raw[t]) and raw[t] >= 20):
            continue
        lows = [v for v in visible if v[1] == "low" and v[0] >= t-40]
        swing_stop = max(lows, key=lambda z: z[0])[2] if lows else np.nan
        elig_rows.append({"symbol": str(d.symbol.iloc[t]), "signal_date": dt, "i": t,
                          "adt50": adt[t], "mom126": mom[t], "swing_stop": swing_stop,
                          "month": str(dt.to_period("M"))})
        possible = []
        q = last_sequence(visible, "HLHL", t-130)
        if q:
            h1, l1, h2, l2 = q
            dep1, dep2 = (h1[2]-l1[2])/h1[2], (h2[2]-l2[2])/h2[2]
            resistance = max(h1[2], h2[2])
            clear = bool(np.all(c[h2[0]+1:t] <= resistance))
            if (t-h1[0] >= 15 and dep1 > 0 and dep2 > 0 and dep2 <= .65*dep1 and dep2 <= .18
                    and clear and c[t-1] <= resistance < c[t]):
                possible.append(("P01_VCP", resistance, l2[2], h1[0]))
            if (t-h1[0] <= 110 and clear and abs(h2[2]/h1[2]-1) <= .025
                    and l2[2] >= 1.02*l1[2] and c[t-1] <= resistance < c[t]):
                possible.append(("P02_ASC_TRI", resistance, l2[2], h1[0]))
            su = (h2[2]-h1[2])/(h2[0]-h1[0])
            sl = (l2[2]-l1[2])/(l2[0]-l1[0])
            up = h2[2]+su*(t-h2[0]); up_prev = h2[2]+su*(t-1-h2[0])
            lowline = l2[2]+sl*(t-l2[0])
            path_x = np.arange(h2[0]+1,t)
            line_clear = bool(np.all(c[h2[0]+1:t] <= h2[2]+su*(path_x-h2[0])))
            if (t-h1[0] <= 110 and h2[2] <= .98*h1[2] and l2[2] >= 1.02*l1[2]
                    and up > lowline and line_clear and c[t-1] <= up_prev and c[t] > up):
                possible.append(("P03_SYM_TRI", up, min(lowline,l2[2]), h1[0]))
        q = last_sequence(visible, "LHL", t-120)
        if q:
            l1, hh, l2 = q
            res = hh[2]
            if (l2[0]-l1[0] >= 15 and abs(l2[2]/l1[2]-1) <= .05
                    and res >= 1.08*max(l1[2],l2[2]) and np.all(c[l2[0]+1:t] <= res)
                    and c[t-1] <= res < c[t]):
                possible.append(("P04_DOUBLE_BOTTOM", res, min(l1[2],l2[2]), l1[0]))
        q = last_sequence(visible, "LHLHL", t-130)
        if q:
            l1,h1,head,h2,l3 = q
            slope=(h2[2]-h1[2])/(h2[0]-h1[0]); neck=h2[2]+slope*(t-h2[0]); neck_prev=h2[2]+slope*(t-1-h2[0])
            clear = bool(np.all(c[l3[0]+1:t] <= h2[2]+slope*(np.arange(l3[0]+1,t)-h2[0])))
            if (head[2]<min(l1[2],l3[2]) and abs(l3[2]/l1[2]-1)<=.15
                    and min(h1[2],h2[2])>max(l1[2],l3[2]) and clear
                    and c[t-1]<=neck_prev and c[t]>neck):
                possible.append(("P05_IHNS",neck,l3[2],l1[0]))
        if t>=26:
            pole_ret=c[t-6]/c[t-26]-1 if c[t-26]>0 else np.nan
            fh=float(np.max(h[t-5:t])); fl=float(np.min(l[t-5:t]))
            if (pole_ret>=.20 and fl>0 and (fh-fl)/fh<=.12 and c[t-1]<h[t-6]
                    and c[t-1]<=c[t-5] and c[t-1]<=fh<c[t]):
                possible.append(("P06_BULL_FLAG",fh,fl,t-26))
        hi52=float(np.max(h[t-252:t]))
        if c[t-1]<=hi52<c[t] and np.isfinite(swing_stop):
            possible.append(("B01_52WH",hi52,swing_stop,t-252))
        for fam,res,stop,start in possible:
            if fam in last_emit and t-last_emit[fam]<63:
                continue
            last_emit[fam]=t
            rows.append({"symbol":str(d.symbol.iloc[t]),"pattern":fam,"signal_date":dt,
                         "signal_i":t,"resistance":res,"stop_adjusted":stop,"formation_start":pd.Timestamp(dates[start]),
                         "adt50":adt[t],"mom126":mom[t],"month":str(dt.to_period("M"))})
    return d, rows, elig_rows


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
    if event.startswith("STOP"):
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
            event="STOP_LOCK_DEFERRED"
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
    path=d.iloc[j:exit_i+1]
    mae=float(path.low.min()/entry["entry_adjusted"]-1)
    mfe=float(path.high.max()/entry["entry_adjusted"]-1)
    return {"status":"FILLED","exit_date":pd.Timestamp(dates[exit_i]),"exit_reason":event,
            "exit_nominal_fill":nominal_fill,"exit_fee":fee,"sell_slippage":slip,
            "shares_at_exit_analytic":analytic_shares,"fractional_entitlement":unresolved,
            "net_pnl":pnl,"net_r":net_r,"gross_r":(exit_adj-entry["entry_adjusted"])/entry["initial_r"],
            "hold_sessions":int(timeline[pd.Timestamp(dates[exit_i])][0]-g0),
            "mae_pct":100*mae,"mfe_pct":100*mfe,"ambiguous":ambiguous,
            "entry_day_touch":entry_day_touch,"gap_loss":gap_loss,
            "circuit_deferred_days":deferred}


def main(smoke=False):
    import pyarrow
    output=OUT/("smoke_v3" if smoke else "historical")
    if output.exists():raise FileExistsError(output)
    output.mkdir(parents=True)
    config=cfg(); strat=TrendMomentumPITStrategy(config=config,use_regime=False)
    manifest={"panel_sha256":hash_file(PANEL),"git_head":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
              "protocol_sha256":hash_file(Path(__file__).parent/"SWING_STAGE_A_PROTOCOL_2026-12-03.md"),
              "runner_sha256":hash_file(Path(__file__)),"python":platform.python_version(),"pandas":pd.__version__,
              "numpy":np.__version__,"pyarrow":pyarrow.__version__,"config":vars(config),"smoke":smoke,
              "started_utc":pd.Timestamp.utcnow().isoformat()}
    (output/"manifest.json").write_text(json.dumps(manifest,indent=2,default=str),encoding="utf-8")
    t0=time.time()
    cols=["symbol","date","series","open","high","low","close","volume","turnover","raw_open","raw_high","raw_low","raw_close",
          "price_adjustment_factor","share_action_verified","split_ratio","bonus_ratio"]
    panel=pd.read_parquet(PANEL,columns=cols)
    panel=panel[(panel.date>=pd.Timestamp("2022-01-01"))&(panel.date<=END)].copy()
    if smoke:panel=panel[panel.symbol.isin(["RAMASTEEL","TITAGARH","MAZDOCK","HINDALCO","IRCON"])].copy()
    dates=sorted(pd.to_datetime(panel.date.unique()).tolist())
    timeline={"dates":dates}
    timeline.update({d:(i,dates[i+1] if i+1<len(dates) else pd.NaT) for i,d in enumerate(dates)})
    all_sig=[];all_elig=[];frames={}
    for ix,(sym,g) in enumerate(panel.groupby("symbol",sort=False)):
        d,s,e=detect_symbol(g)
        frames[sym]=d;all_sig.extend(s);all_elig.extend(e)
        if ix and ix%500==0:print("symbols",ix,"signals",len(all_sig),"seconds",round(time.time()-t0),flush=True)
    sig=pd.DataFrame(all_sig); elig=pd.DataFrame(all_elig)
    if elig.empty: raise ValueError("No eligible rows in requested panel")
    last_dates={str(pd.Timestamp(d).to_period("M")):d for d in dates if START<=d<=END}
    monthend=elig[elig.signal_date==elig.month.map(last_dates)].copy()
    monthend=monthend[monthend.swing_stop.notna() & monthend.mom126.notna()].copy()
    monthend["mom_pct"] = monthend.groupby("signal_date").mom126.rank(pct=True)
    monthend["mq"] = np.minimum(4,(monthend["mom_pct"]*5).astype(int))
    monthend["aq"] = np.minimum(4,(monthend.groupby("signal_date").adt50.rank(pct=True)*5).astype(int))
    b02=monthend[monthend.mom_pct>=.8].sort_values(["symbol","signal_date"])
    b02rows=[]
    last_b02={}
    for r in b02.itertuples(index=False):
        gi=timeline[r.signal_date][0]
        if r.symbol in last_b02 and gi-last_b02[r.symbol]<63:continue
        last_b02[r.symbol]=gi
        b02rows.append({"symbol":r.symbol,"pattern":"B02_MOM","signal_date":r.signal_date,
            "signal_i":int(r.i),"resistance":np.nan,"stop_adjusted":float(r.swing_stop),
            "formation_start":pd.NaT,"adt50":float(r.adt50),"mom126":float(r.mom126),"month":r.month})
    sig=pd.concat([sig,pd.DataFrame(b02rows)],ignore_index=True)
    sig["signal_id"] = sig.pattern.astype(str)+"|"+sig.symbol.astype(str)+"|"+sig.signal_date.dt.strftime("%Y-%m-%d")
    sig.to_parquet(output/"raw_signals.parquet",index=False)
    elig.to_parquet(output/"eligible_rows.parquet",index=False)
    print("raw signals",len(sig),"eligible rows",len(elig),flush=True)
    trades=[]
    for r in sig.to_dict("records"):
        d=frames[r["symbol"]]
        entry=attempt_entry(d,r,timeline,strat,config)
        for rr in (2,3):
            res=simulate(d,entry,rr,timeline,strat,config)
            trades.append({**r,"rr":rr,"entry_status":entry["status"],
                           "stop_pct":entry.get("stop_pct",np.nan),"entry_date":entry.get("entry_date",pd.NaT),
                           "entry_fill":entry.get("entry_fill",np.nan),"entry_shares":entry.get("shares",np.nan),
                           "entry_fee":entry.get("buy_fee",np.nan),"initial_r":entry.get("initial_r",np.nan),
                           "retrospective_entry_locked":entry.get("retrospective_entry_locked",False),
                           "target_adjusted":entry.get("entry_adjusted",np.nan)+rr*entry.get("initial_r",np.nan),
                           **res})
    # B03 uses a fixed month-end control pool; calculate *actual* risk after next-open fill.
    pattern_dates=set(zip(sig.loc[sig.pattern.isin(FAMILIES),"symbol"],sig.loc[sig.pattern.isin(FAMILIES),"signal_date"]))
    control_pool=[]
    for r in monthend.itertuples(index=False):
        if (r.symbol,r.signal_date) in pattern_dates:continue
        rec={"symbol":r.symbol,"signal_i":int(r.i),"signal_date":r.signal_date,
             "stop_adjusted":float(r.swing_stop)}
        entry=attempt_entry(frames[r.symbol],rec,timeline,strat,config)
        if entry["status"]=="FILLED":
            control_pool.append({**rec,"entry":entry,"month":r.month,"mom126":float(r.mom126),
                                 "adt50":float(r.adt50),"mq":int(r.mq),"aq":int(r.aq),
                                 "stop_pct":float(entry["stop_pct"])})
    controls=pd.DataFrame([{k:v for k,v in r.items() if k!="entry"} for r in control_pool])
    if not controls.empty:controls.to_parquet(output/"b03_control_pool.parquet",index=False)
    pattern_rr2=[r for r in trades if r["pattern"] in FAMILIES and r["rr"]==2 and r["entry_status"]=="FILLED"]
    matched=[]
    control_by_month={m:g for m,g in controls.groupby("month")} if not controls.empty else {}
    entry_by_key={(q["symbol"],q["signal_date"]):q["entry"] for q in control_pool}
    for r in pattern_rr2:
        pool=control_by_month.get(r["month"])
        if pool is None:continue
        pool=pool[pool.symbol!=r["symbol"]].copy()
        if pool.empty:continue
        def quintile(series,value):
            return min(4,int(5*np.searchsorted(np.sort(series.to_numpy(float)),value,side="right")/len(series)))
        mq=quintile(monthend.loc[monthend.month==r["month"],"mom126"],r["mom126"])
        aq=quintile(monthend.loc[monthend.month==r["month"],"adt50"],r["adt50"])
        band=min(3,int(100*r["stop_pct"]//2))
        pool=pool[(pool.mq==mq)&(pool.aq==aq)&
                  (pool.stop_pct.apply(lambda v:min(3,int(100*v//2)))==band)]
        if pool.empty:continue
        pool=pool.assign(gap=(pool.stop_pct-r["stop_pct"]).abs()).sort_values(["gap","symbol"])
        selected=pool.iloc[0]
        selected_entry=entry_by_key[(selected.symbol,selected.signal_date)]
        for rr in (2,3):
            out=simulate(frames[selected.symbol],selected_entry,rr,timeline,strat,config)
            matched.append({"matched_pattern_id":r["signal_id"],"control_symbol":selected.symbol,
                "control_signal_date":selected.signal_date,"rr":rr,"pattern":r["pattern"],
                "control_stop_pct":selected.stop_pct,**out})
    pd.DataFrame(matched,columns=["matched_pattern_id","control_symbol","control_signal_date","rr","pattern",
                                  "control_stop_pct","status","net_r","exit_reason","exit_date"]).to_parquet(output/"b03_matched_trades.parquet",index=False)
    pd.DataFrame(trades).to_parquet(output/"trade_ledger.parquet",index=False)
    manifest.update({"raw_signals":len(sig),"eligible_rows":len(elig),"ledger_rows":len(trades),
                     "b03_pool":len(control_pool),"b03_matched_pairs":len(matched)//2,
                     "elapsed_seconds":round(time.time()-t0,1),"status":"SMOKE" if smoke else "STAGE_A_RAW"})
    (output/"manifest.json").write_text(json.dumps(manifest,indent=2,default=str),encoding="utf-8")
    print({k:manifest[k] for k in ("raw_signals","eligible_rows","ledger_rows","elapsed_seconds")},flush=True)

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--smoke",action="store_true")
    main(ap.parse_args().smoke)
