"""Predeclared Stage A trade and matched-control summaries."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"results/research/technical_patterns_2026_12/swing_stage_a_2024_26/historical"
FAMILIES=("P01_VCP","P02_ASC_TRI","P03_SYM_TRI","P04_DOUBLE_BOTTOM","P05_IHNS","P06_BULL_FLAG")

def cluster_ci(frame, value, reps=1000, seed=2403):
    x=frame[frame[value].notna()]
    if len(x)<20:return (np.nan,np.nan,np.nan)
    rng=np.random.default_rng(seed)
    distributions=[]
    for unit in ("symbol","month"):
        chunks=[g[value].to_numpy(float) for _,g in x.groupby(unit)]
        if len(chunks)<3:return (np.nan,np.nan,np.nan)
        means=[]
        for _ in range(reps):
            sampled=rng.integers(len(chunks),size=len(chunks))
            values=np.concatenate([chunks[i] for i in sampled])
            means.append(values.mean())
        distributions.append(np.asarray(means))
    # Simultaneous Bonferroni family coverage: 12 pattern×RR decisions.
    tail=.05/(2*12)
    lo=min(np.quantile(d,tail) for d in distributions)
    hi=max(np.quantile(d,1-tail) for d in distributions)
    # Finite-bootstrap lower p bound; descriptive sign tail, not exact null test.
    p=min(1.,2*max((1+(d<=0).sum())/(reps+1) for d in distributions))
    return (lo,hi,p)

def streak(values):
    best=cur=0
    for v in values:
        cur=cur+1 if v<0 else 0
        best=max(best,cur)
    return best

def main():
    a=pd.read_parquet(OUT/"trade_ledger.parquet")
    a["signal_date"]=pd.to_datetime(a.signal_date)
    a["entry_date"]=pd.to_datetime(a.entry_date)
    a["month"]=a.signal_date.dt.to_period("M").astype(str)
    a["year"]=a.signal_date.dt.year
    valid=a[(a.entry_status=="FILLED")&(a.status=="FILLED")].copy()
    entry_opens=pd.read_parquet(ROOT/"external/nse_archive/clean_panel_execution_v2.parquet",
                                columns=["symbol","date","raw_open"])
    entry_opens=entry_opens[(entry_opens.date>=pd.Timestamp("2024-01-01"))&
                            (entry_opens.date<=pd.Timestamp("2026-10-30"))]
    valid=valid.merge(entry_opens,left_on=["symbol","entry_date"],right_on=["symbol","date"],how="left",validate="many_to_one")
    if valid.raw_open.isna().any():raise ValueError("Cannot reconstruct nominal entry opening prints")
    valid["buy_slippage"]=valid.entry_fill/valid.raw_open-1
    valid["ret_pct"]=100*valid.net_pnl/(valid.entry_shares*valid.entry_fill+valid.entry_fee)
    valid["win"]=valid.net_pnl>0
    valid["target_hit"]=valid.exit_reason.fillna("").str.startswith("TARGET")
    valid["stop_hit"]=valid.exit_reason.fillna("").str.startswith("STOP")
    valid["time_exit"]=valid.exit_reason=="TIME_40_OPEN"
    valid["buy_slip_cost"]=valid.entry_shares*(valid.entry_fill/(1+valid.buy_slippage))*valid.buy_slippage
    valid["exit_shares"]=valid.shares_at_exit_analytic
    valid["sell_slip_cost"]=valid.exit_shares*valid.exit_nominal_fill/(1-valid.sell_slippage)*valid.sell_slippage
    # Recompute initial cash risk directly from saved R and entry factor inferred from nominal/adjusted fill.
    # If the runner did not persist entry factor, use adjusted target and stop: target=entry_adjusted+rr*R.
    entry_adj=valid.target_adjusted-valid.rr*valid.initial_r
    factor=entry_adj/valid.entry_fill
    cash_r=valid.entry_shares*valid.initial_r/factor
    valid["double_cost_net_r"]=(valid.net_pnl-valid.entry_fee-valid.exit_fee-valid.buy_slip_cost-valid.sell_slip_cost)/cash_r
    summary=[];yearly=[]
    for (pattern,rr),g in a.groupby(["pattern","rr"]):
        v=valid[(valid.pattern==pattern)&(valid.rr==rr)]
        gains=v.loc[v.net_pnl>0,"net_pnl"].sum();loss=-v.loc[v.net_pnl<0,"net_pnl"].sum()
        ci=cluster_ci(v,"net_r") if pattern in FAMILIES else (np.nan,np.nan,np.nan)
        row={"pattern":pattern,"rr":rr,"raw_signals":len(g),"valid_entry":int((g.entry_status=="FILLED").sum()),
             "mature_trades":len(v),"stop_rejected":int((g.entry_status=="STOP_GT_8PCT").sum()),
             "gap_rejected":int((g.entry_status=="GAP_CAP").sum()),
             "other_rejected":int((~g.entry_status.isin(["FILLED","STOP_GT_8PCT","GAP_CAP"])).sum()),
             "censored_or_missing":int(((g.entry_status=="FILLED")&(g.status!="FILLED")).sum()),
             "stop_hit_pct":100*v.stop_hit.mean(),"target_hit_pct":100*v.target_hit.mean(),
             "time_exit_pct":100*v.time_exit.mean(),"win_pct":100*v.win.mean(),
             "avg_win_r":v.loc[v.win,"net_r"].mean(),"avg_loss_r":v.loc[~v.win,"net_r"].mean(),
             "mean_net_r":v.net_r.mean(),"median_net_r":v.net_r.median(),
             "mean_net_r_per_raw_signal_zero_if_unfilled":v.net_r.sum()/len(g) if len(g) else np.nan,
             "mean_double_cost_r":v.double_cost_net_r.mean(),
             "profit_factor":gains/loss if loss>0 else np.nan,"median_trade_return_pct":v.ret_pct.median(),
             "avg_hold_sessions":v.hold_sessions.mean(),"mean_mae_pct":v.mae_pct.mean(),"mean_mfe_pct":v.mfe_pct.mean(),
             "max_consecutive_losses":streak(v.sort_values(["entry_date","symbol"]).net_pnl),
             "gap_stop_count":int(v.gap_loss.sum()),"ambiguous_count":int(v.ambiguous.sum()),
             "entry_day_touch_count":int(v.entry_day_touch.sum()),
             "circuit_deferred_count":int((v.circuit_deferred_days>0).sum()),
             "retrospective_entry_lock_count":int(v.retrospective_entry_locked.sum()),
             "fractional_entitlement_count":int(v.fractional_entitlement.sum()),
             "total_buy_fees":v.entry_fee.sum(),"total_sell_fees":v.exit_fee.sum(),
             "ci_low_r_12family":ci[0],"ci_high_r_12family":ci[1],"bootstrap_sign_p_bound":ci[2]}
        summary.append(row)
        for year,gy in v.groupby("year"):
            yearly.append({"pattern":pattern,"rr":rr,"year":year,"n":len(gy),"mean_net_r":gy.net_r.mean(),
                           "win_pct":100*gy.win.mean(),"profit_factor":gy.loc[gy.net_pnl>0,"net_pnl"].sum()/
                           (-gy.loc[gy.net_pnl<0,"net_pnl"].sum()) if (gy.net_pnl<0).any() else np.nan})
    pd.DataFrame(summary).to_csv(OUT/"stage_a_summary.csv",index=False)
    pd.DataFrame(yearly).to_csv(OUT/"stage_a_yearly.csv",index=False)
    try:
        from pymongo import MongoClient
        col=MongoClient("mongodb://localhost:27017/",serverSelectionTimeoutMS=3000)["stock_scanner"]["benchmark_ohlcv"]
        b=pd.DataFrame(list(col.find({"symbol":"^CRSLDX"},{"_id":0,"date":1,"close":1})))
        b["date"]=pd.to_datetime(b.date)
        b=b.drop_duplicates("date",keep="last").sort_values("date")
        b["sma200"]=b.close.rolling(200,min_periods=200).mean()
        b["regime"]=np.where(b.close>=b.sma200,"ABOVE_SMA200","BELOW_SMA200")
        v=valid.merge(b[["date","regime"]],left_on="signal_date",right_on="date",how="left")
        regime=v.groupby(["pattern","rr","regime"],dropna=False).agg(n=("net_r","size"),
            mean_net_r=("net_r","mean"),win_pct=("win","mean")).reset_index()
        regime["win_pct"]*=100
        regime.to_csv(OUT/"stage_a_regime.csv",index=False)
    except Exception as exc:
        (OUT/"stage_a_regime_unavailable.txt").write_text(repr(exc),encoding="utf-8")
    matched=pd.read_parquet(OUT/"b03_matched_trades.parquet")
    pair_rows=[]
    if not matched.empty:
        p=valid[valid.pattern.isin(FAMILIES)].merge(matched,left_on=["signal_id","rr"],
            right_on=["matched_pattern_id","rr"],how="inner",suffixes=("_pattern","_control"))
        p=p[p.status_control=="FILLED"].copy()
        p["delta_r"]=p.net_r_pattern-p.net_r_control
        for (pattern,rr),g in p.groupby(["pattern_pattern","rr"]):
            ci=cluster_ci(g,"delta_r")
            mature=int(len(valid[(valid.pattern==pattern)&(valid.rr==rr)]))
            pair_rows.append({"pattern":pattern,"rr":rr,"matched_n":len(g),"mature_pattern_n":mature,
                "coverage_pct":100*len(g)/mature if mature else np.nan,"mean_delta_r":g.delta_r.mean(),
                "ci_low_r_12family":ci[0],"ci_high_r_12family":ci[1],"bootstrap_sign_p_bound":ci[2]})
    pd.DataFrame(pair_rows,columns=["pattern","rr","matched_n","mature_pattern_n","coverage_pct","mean_delta_r",
                                   "ci_low_r_12family","ci_high_r_12family","bootstrap_sign_p_bound"]).to_csv(
        OUT/"stage_a_matched_comparison.csv",index=False)
    print(pd.DataFrame(summary)[["pattern","rr","raw_signals","mature_trades","mean_net_r","mean_double_cost_r",
                                  "ci_low_r_12family","profit_factor"]].round(3).to_string(index=False))
    print("matched pairs",len(matched)//2)

if __name__=="__main__":main()
