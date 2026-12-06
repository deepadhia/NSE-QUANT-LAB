"""Outcome-blind same-date nonpattern matching and equivalent exit replay."""
from pathlib import Path
import numpy as np
import pandas as pd

from exit_compatibility import PANEL, OUT, DEST, FAMILIES, cfg, decorate, timeline_from_panel, simulate_trend, ARMS
from swing_stage_a import attempt_entry, hash_file
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from nse_quant_lab.strategies.minervini import MinerviniStrategy


def main():
    source=OUT/"historical"; dest=DEST/"historical"
    raw=pd.read_parquet(source/"raw_signals.parquet")
    a=pd.read_parquet(source/"trade_ledger.parquet")
    patterns=a[(a.pattern.isin(FAMILIES))&(a.rr==2)&(a.entry_status=="FILLED")].copy()
    elig=pd.read_parquet(source/"eligible_rows.parquet")
    panel=pd.read_parquet(PANEL)
    close=panel[["symbol","date","close"]].rename(columns={"date":"signal_date","close":"signal_close"})
    elig=elig.merge(close,on=["symbol","signal_date"],how="left",validate="one_to_one")
    elig["risk_signal"]=(elig.signal_close-elig.swing_stop)/elig.signal_close
    elig=elig[(elig.risk_signal>0)&(elig.risk_signal<=.20)&elig.mom126.notna()].copy()
    elig["mq"]=elig.groupby("signal_date").mom126.rank(pct=True).mul(5).apply(np.ceil).clip(1,5).astype("int8")
    elig["aq"]=elig.groupby("signal_date").adt50.rank(pct=True).mul(5).apply(np.ceil).clip(1,5).astype("int8")
    elig["band"]=(elig.risk_signal/.02).astype("int8")
    meta=elig[["symbol","signal_date","mq","aq","risk_signal","band"]].rename(columns={"risk_signal":"pattern_risk_signal","band":"pattern_band"})
    occupied=set(zip(raw.loc[raw.pattern.isin(FAMILIES),"signal_date"],raw.loc[raw.pattern.isin(FAMILIES),"symbol"]))
    elig=elig[[not (r.signal_date,r.symbol) in occupied for r in elig.itertuples(index=False)]]
    patterns=patterns.merge(meta,on=["symbol","signal_date"],how="left",validate="many_to_one")
    pool={dt:g for dt,g in elig.groupby("signal_date",sort=False)}
    panel_groups={s:g for s,g in panel.groupby("symbol",sort=False)}
    tm=TrendMomentumPITStrategy(config=cfg());mn=MinerviniStrategy(config=cfg())
    timeline=timeline_from_panel(panel)
    # Correct directional horizons to exchange sessions and censor missing held bars.
    status=a[a.rr==2].set_index("signal_id").entry_status.to_dict()
    directional=[]
    for rec in raw[raw.pattern.isin(FAMILIES)].itertuples(index=False):
        d=panel_groups[rec.symbol]
        dates=d.date.to_numpy(); t=int(np.searchsorted(dates,np.datetime64(rec.signal_date)))
        if t>=len(d) or pd.Timestamp(dates[t])!=pd.Timestamp(rec.signal_date):raise ValueError("Signal/date mismatch")
        g=timeline["index"][pd.Timestamp(rec.signal_date)]; c0=float(d.close.iloc[t])
        row={"signal_id":rec.signal_id,"pattern":rec.pattern,"signal_date":rec.signal_date,
             "entry_status":status[rec.signal_id]}
        for horizon in (5,10,20,40):
            want=timeline["dates"][g+1:g+horizon+1]
            if len(want)!=horizon:
                row[f"ret_{horizon}"]=np.nan;continue
            part=d.iloc[t+1:t+horizon+1]
            if len(part)!=horizon or list(part.date)!=want:
                row[f"ret_{horizon}"]=np.nan;continue
            row[f"ret_{horizon}"]=100*(float(part.close.iloc[-1])/c0-1)
            high=float(part.high.max())
            for threshold in (5,10,15,20):row[f"hit_{threshold}_{horizon}"]=high>=c0*(1+threshold/100)
        directional.append(row)
    pd.DataFrame(directional).to_parquet(dest/"directional_exact.parquet",index=False)
    post_stop=[]
    stopped=a[(a.pattern.isin(FAMILIES))&(a.status=="FILLED")&a.exit_reason.fillna("").str.startswith("STOP")]
    for rec in stopped.itertuples(index=False):
        d=panel_groups[rec.symbol]; g=timeline["index"][pd.Timestamp(rec.signal_date)]
        x=timeline["index"][pd.Timestamp(rec.exit_date)]
        horizon=g+40
        want=timeline["dates"][x+1:min(horizon+1,len(timeline["dates"]))]
        part=d[(d.date>rec.exit_date)&(d.date<=timeline["dates"][min(horizon,len(timeline["dates"])-1)])]
        mature=horizon<len(timeline["dates"]) and len(part)==len(want) and list(part.date)==want
        post_stop.append({"signal_id":rec.signal_id,"pattern":rec.pattern,"rr":rec.rr,
                          "exit_date":rec.exit_date,"mature":mature,
                          "later_target_hit":bool((part.high>=rec.target_adjusted).any()) if mature else np.nan})
    pd.DataFrame(post_stop).to_parquet(dest/"post_stop_target.parquet",index=False)
    cached={}; rows=[]; matches=[]
    for n,p in enumerate(patterns.itertuples(index=False),1):
        x=pool.get(p.signal_date)
        if x is None or pd.isna(p.mq):
            matches.append({"matched_pattern_id":p.signal_id,"reason":"NO_POOL_OR_FEATURE"});continue
        x=x[(x.mq==p.mq)&(x.aq==p.aq)&(x.band==p.pattern_band)]
        if x.empty:
            matches.append({"matched_pattern_id":p.signal_id,"reason":"NO_EXACT_BIN"});continue
        x=x.assign(gap=(x.risk_signal-p.pattern_risk_signal).abs()).sort_values(["gap","symbol"])
        found=False
        for c in x.itertuples(index=False):
            if c.symbol not in cached:
                if len(cached)>=64:
                    cached.pop(next(iter(cached)))
                cached[c.symbol]=decorate(panel_groups[c.symbol])
            d=cached[c.symbol]
            rec={"symbol":c.symbol,"signal_date":c.signal_date,"signal_i":int(c.i),
                 "stop_adjusted":float(c.swing_stop)}
            entry=attempt_entry(d,rec,timeline,tm,cfg())
            if entry["status"]!="FILLED" or not (0<entry["stop_pct"]<=.08):continue
            matches.append({"matched_pattern_id":p.signal_id,"reason":"MATCHED","control_symbol":c.symbol,
                            "control_signal_date":c.signal_date,"control_stop_pct":entry["stop_pct"]})
            for arm,strategy in ((ARMS[0],tm),(ARMS[1],mn),(ARMS[2],tm)):
                outcome=simulate_trend(d,rec,entry,arm,timeline,strategy)
                rows.append({"matched_pattern_id":p.signal_id,"pattern":p.pattern,"pattern_symbol":p.symbol,
                             "signal_date":p.signal_date,"control_symbol":c.symbol,"arm":arm,
                             "control_stop_pct":entry["stop_pct"],"control_entry_date":entry["entry_date"],
                             **outcome})
            found=True;break
        if not found:matches.append({"matched_pattern_id":p.signal_id,"reason":"NO_EXECUTABLE_CONTROL"})
        if n%250==0:print("matching",n,"of",len(patterns),flush=True)
    pd.DataFrame(matches).to_parquet(dest/"same_date_match_status.parquet",index=False)
    pd.DataFrame(rows).to_parquet(dest/"same_date_control_trades.parquet",index=False)
    print("patterns",len(patterns),"matched",sum(z["reason"]=="MATCHED" for z in matches),"control rows",len(rows))


if __name__=="__main__":main()
