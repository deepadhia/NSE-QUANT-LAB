"""Summarize frozen pattern-entry and production-exit research outcomes."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/"results/research/technical_patterns_2026_12/swing_stage_a_2024_26"
FAMILIES=("P01_VCP","P02_ASC_TRI","P03_SYM_TRI","P04_DOUBLE_BOTTOM","P05_IHNS","P06_BULL_FLAG")


def interval(frame, col, family=12, reps=1000, seed=20261203):
    if len(frame)<20:return (np.nan,np.nan)
    rng=np.random.default_rng(seed)
    vals=[]
    for key in ("symbol","month"):
        groups=[g[col].to_numpy(float) for _,g in frame.groupby(key)]
        if len(groups)<3:return (np.nan,np.nan)
        boot=np.empty(reps)
        for i in range(reps):
            idx=rng.integers(len(groups),size=len(groups))
            boot[i]=np.concatenate([groups[j] for j in idx]).mean()
        vals.append(boot)
    q=.05/(2*family)
    return (min(np.quantile(x,q) for x in vals),max(np.quantile(x,1-q) for x in vals))


def streak(x):
    best=cur=0
    for v in x:
        cur=cur+1 if v<0 else 0
        best=max(best,cur)
    return best


def summarize(out=BASE/"exit_compatibility/historical"):
    l=pd.read_parquet(out/"trade_ledger.parquet")
    l["signal_date"]=pd.to_datetime(l.signal_date)
    l["month"]=l.signal_date.dt.to_period("M").astype(str)
    l["year"]=l.signal_date.dt.year
    a=pd.read_parquet(BASE/"historical/trade_ledger.parquet")
    base=a[(a.pattern.isin(FAMILIES))&(a.entry_status=="FILLED")].copy()
    base["arm"]=base.rr.map({2:"X00_2R",3:"X01_3R"})
    base["cohort"]="CORE"
    base["net_return_pct"]=100*base.net_pnl/(base.entry_shares*base.entry_fill+base.entry_fee)
    base["net_r_reference"]=base.net_r
    base["entry_notional"]=base.entry_shares*base.entry_fill+base.entry_fee
    base["gross_return_pct"]=100*(base.gross_r*base.initial_r)/(base.target_adjusted-base.rr*base.initial_r)
    base["cost_drag_pct"]=base.gross_return_pct-base.net_return_pct
    base["mfe_retained_pct"]=np.nan
    base["month"]=pd.to_datetime(base.signal_date).dt.to_period("M").astype(str)
    base["year"]=pd.to_datetime(base.signal_date).dt.year
    cols=["signal_id","symbol","pattern","signal_date","month","year","cohort","arm","entry_status","status","exit_date","net_return_pct","gross_return_pct","net_r_reference","net_pnl","entry_notional","hold_sessions","mae_pct","mfe_pct","mfe_retained_pct","exit_reason","cost_drag_pct"]
    b=pd.concat([l.reindex(columns=cols),base.reindex(columns=cols)],ignore_index=True)
    b.to_parquet(out/"comparable_ledger.parquet",index=False)
    summary=[];yearly=[];paired=[]
    for (pattern,cohort,arm),allrows in b.groupby(["pattern","cohort","arm"]):
        v=allrows[(allrows.entry_status=="FILLED")&(allrows.status=="FILLED")].copy()
        if v.empty:continue
        pnl=v.net_pnl.to_numpy(float)
        sorted_wins=v.sort_values("net_return_pct",ascending=False)
        ex3=sorted_wins.iloc[3:].net_return_pct.mean() if len(v)>3 else np.nan
        ci=interval(v,"net_return_pct",12 if arm in ("X02_EMA100","X03_SMA150") else 6)
        summary.append({"pattern":pattern,"cohort":cohort,"arm":arm,"raw_rows":len(allrows),
          "entry_attempts":int((allrows.entry_status=="FILLED").sum()),"mature":len(v),
          "censored":int(((allrows.entry_status=="FILLED")&(allrows.status!="FILLED")).sum()),
          "mean_net_pct":v.net_return_pct.mean(),"median_net_pct":v.net_return_pct.median(),
          "mean_gross_pct":v.gross_return_pct.mean(),"mean_net_r_reference":v.net_r_reference.mean(),
          "mean_cost_drag_pct":v.cost_drag_pct.mean(),"profit_factor":pnl[pnl>0].sum()/-pnl[pnl<0].sum() if (pnl<0).any() else np.nan,
          "win_pct":100*(pnl>0).mean(),"mean_win_pct":v.loc[v.net_pnl>0,"net_return_pct"].mean(),
          "mean_loss_pct":v.loc[v.net_pnl<=0,"net_return_pct"].mean(),"mean_hold":v.hold_sessions.mean(),
          "mean_mae_pct":v.mae_pct.mean(),"mean_mfe_pct":v.mfe_pct.mean(),
          "mean_mfe_retained_pct":v.mfe_retained_pct.replace([np.inf,-np.inf],np.nan).mean(),
          "max_losing_streak":streak(v.sort_values(["signal_date","symbol"]).net_return_pct),
          "ex_top3_mean_net_pct":ex3,"double_cost_mean_net_pct":(v.net_return_pct-v.cost_drag_pct).mean(),
          "ci_low_pct":ci[0],"ci_high_pct":ci[1]})
        for year,g in v.groupby("year"):
            yearly.append({"pattern":pattern,"cohort":cohort,"arm":arm,"year":year,"n":len(g),
                           "mean_net_pct":g.net_return_pct.mean(),"median_net_pct":g.net_return_pct.median()})
    pd.DataFrame(summary).to_csv(out/"summary.csv",index=False)
    pd.DataFrame(yearly).to_csv(out/"yearly.csv",index=False)
    exits=b[(b.status=="FILLED")].groupby(["pattern","cohort","arm","exit_reason"]).size().rename("n").reset_index()
    exits.to_csv(out/"exit_reasons.csv",index=False)
    # Exactly same original entry and original risk denominator for primary exit comparisons.
    for reference in ("X00_2R","X01_3R"):
        orig=b[(b.cohort=="CORE")&(b.arm==reference)][["signal_id","status","net_return_pct","net_r_reference"]].rename(columns={"status":"reference_status","net_return_pct":"reference_net_pct","net_r_reference":"reference_r"})
        paired=[]
        for (pattern,arm),g in b[(b.cohort=="CORE")&(b.arm.isin(("X02_EMA100","X03_SMA150","X04_ATR5")))].groupby(["pattern","arm"]):
            x=g.merge(orig,on="signal_id",validate="one_to_one")
            x=x[(x.status=="FILLED")&(x.reference_status=="FILLED")].copy()
            if x.empty:continue
            x["delta_pct"]=x.net_return_pct-x.reference_net_pct
            x["delta_r"]=x.net_r_reference-x.reference_r
            ci=interval(x,"delta_pct",12 if arm!="X04_ATR5" else 6)
            paired.append({"pattern":pattern,"arm":arm,"both_mature":len(x),"mean_delta_pct":x.delta_pct.mean(),
                           "mean_delta_r":x.delta_r.mean(),"ci_low_pct":ci[0],"ci_high_pct":ci[1]})
        pd.DataFrame(paired).to_csv(out/("paired_x00.csv" if reference=="X00_2R" else "paired_x01.csv"),index=False)
    match_path=out/"same_date_control_trades.parquet"
    if match_path.exists():
        controls=pd.read_parquet(match_path)
        ms=pd.read_parquet(out/"same_date_match_status.parquet")
        matched=[]
        for (pattern,arm),g in l[(l.cohort=="CORE")&(l.pattern.isin(FAMILIES))].groupby(["pattern","arm"]):
            c=controls[(controls.pattern==pattern)&(controls.arm==arm)].copy()
            both=g.merge(c,left_on="signal_id",right_on="matched_pattern_id",suffixes=("_pattern","_control"),validate="one_to_one")
            both=both[(both.status_pattern=="FILLED")&(both.status_control=="FILLED")].copy()
            if not both.empty:
                both["delta_pct"]=both.net_return_pct_pattern-both.net_return_pct_control
                both["month"]=pd.to_datetime(both.signal_date_pattern).dt.to_period("M").astype(str)
                both["symbol"]=both.symbol
                ci=interval(both,"delta_pct",12 if arm!="X04_ATR5" else 6)
            else:ci=(np.nan,np.nan)
            denom=int((g.entry_status=="FILLED").sum())
            matched.append({"pattern":pattern,"arm":arm,"original_filled":denom,
                            "controls_matched":len(c),"both_mature":len(both),
                            "match_coverage_pct":100*len(c)/denom if denom else np.nan,
                            "mean_delta_pct":both.delta_pct.mean() if not both.empty else np.nan,
                            "ci_low_pct":ci[0],"ci_high_pct":ci[1]})
        pd.DataFrame(matched).to_csv(out/"same_date_matched_comparison.csv",index=False)
    d=pd.read_parquet(out/("directional_exact.parquet" if (out/"directional_exact.parquet").exists() else "directional.parquet"))
    directions=[]
    for (pattern,status),g in d.groupby(["pattern","entry_status"]):
        row={"pattern":pattern,"entry_status":status,"raw":len(g)}
        for h in (5,10,20,40):
            row[f"mature_{h}"]=int(g[f"ret_{h}"].notna().sum())
            row[f"mean_ret_{h}"]=g[f"ret_{h}"].mean()
            for k in (5,10,15,20):row[f"hit_{k}_{h}_pct"]=100*g[f"hit_{k}_{h}"].dropna().mean()
        directions.append(row)
    pd.DataFrame(directions).to_csv(out/"directional_summary.csv",index=False)
    print("summarized",len(b),"trade rows")


if __name__=="__main__":summarize()
