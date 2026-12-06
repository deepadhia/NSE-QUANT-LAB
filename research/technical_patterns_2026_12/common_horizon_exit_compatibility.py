"""Common signal+40 exchange-session marked wealth; open holdings are not sold."""
from pathlib import Path
import numpy as np
import pandas as pd
from summarize_exit_compatibility import interval

ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/"results/research/technical_patterns_2026_12/swing_stage_a_2024_26"
OUT=BASE/"exit_compatibility/historical"
ARMS=("X00_2R","X01_3R","X02_EMA100","X03_SMA150","X04_ATR5")
FAMILIES=("P01_VCP","P02_ASC_TRI","P03_SYM_TRI","P04_DOUBLE_BOTTOM","P05_IHNS","P06_BULL_FLAG")


def main():
    d=pd.read_parquet(OUT/"directional_exact.parquet")
    d=d[d.pattern.isin(FAMILIES)&d.ret_40.notna()][["signal_id","ret_40"]]
    original=pd.read_parquet(BASE/"historical/trade_ledger.parquet")
    original=original[(original.rr==2)&original.pattern.isin(FAMILIES)&(original.entry_status=="FILLED")]
    original=original.merge(d,on="signal_id",how="inner",validate="one_to_one")
    panel=pd.read_parquet(ROOT/"external/nse_archive/clean_panel_execution_v2.parquet",columns=["symbol","date","close"])
    sig=original[["symbol","signal_date","signal_id"]].merge(panel,left_on=["symbol","signal_date"],right_on=["symbol","date"],validate="many_to_one")
    close_map=sig.set_index("signal_id").close.to_dict()
    orig_map=original.set_index("signal_id")
    comp=pd.read_parquet(OUT/"comparable_ledger.parquet")
    comp=comp[(comp.cohort=="CORE")&comp.pattern.isin(FAMILIES)&comp.arm.isin(ARMS)]
    dates=sorted(pd.Timestamp(x) for x in panel[panel.date>="2024-01-01"].date.unique())
    idx={dt:i for i,dt in enumerate(dates)}
    rows=[]
    for rec in comp.itertuples(index=False):
        if rec.signal_id not in orig_map.index:continue
        o=orig_map.loc[rec.signal_id]
        endpoint=dates[idx[pd.Timestamp(rec.signal_date)]+40]
        if rec.entry_status!="FILLED":continue
        if rec.status=="FILLED" and pd.Timestamp(rec.exit_date)<=endpoint:
            ret=float(rec.net_return_pct);kind="CASH_AFTER_EXIT"
        elif rec.status in ("FILLED","CENSORED_OPEN","CENSORED_PENDING_EXIT"):
            entry_adj=float(o.target_adjusted)-2*float(o.initial_r)
            fac=entry_adj/float(o.entry_fill)
            endpoint_close=close_map[rec.signal_id]*(1+float(o.ret_40)/100)
            marked_value=float(o.entry_shares)*endpoint_close/fac
            invested=float(o.entry_shares)*float(o.entry_fill)+float(o.entry_fee)
            ret=100*(marked_value/invested-1);kind="OPEN_MARK_NO_LIQUIDATION"
        else:
            ret=np.nan;kind="UNRESOLVED"
        rows.append({"signal_id":rec.signal_id,"pattern":rec.pattern,"arm":rec.arm,
                     "signal_date":rec.signal_date,"endpoint":endpoint,"wealth_return_pct":ret,"kind":kind})
    result=pd.DataFrame(rows)
    result.to_parquet(OUT/"common_40_wealth.parquet",index=False)
    result.groupby(["pattern","arm","kind"]).size().rename("n").reset_index().to_csv(OUT/"common_40_status.csv",index=False)
    result.groupby(["pattern","arm"]).agg(n=("wealth_return_pct","count"),mean_wealth_pct=("wealth_return_pct","mean"),
                                            median_wealth_pct=("wealth_return_pct","median")).reset_index().to_csv(OUT/"common_40_summary.csv",index=False)
    reference=result[result.arm=="X00_2R"][["signal_id","wealth_return_pct"]].rename(columns={"wealth_return_pct":"x00"})
    pairs=result[result.arm.isin(ARMS[2:])].merge(reference,on="signal_id",validate="many_to_one")
    pairs=pairs[pairs.wealth_return_pct.notna()&pairs.x00.notna()].copy()
    pairs["delta_pct"]=pairs.wealth_return_pct-pairs.x00
    pairs["symbol"]=pairs.signal_id.str.split("|",regex=False).str[1]
    pairs["month"]=pd.to_datetime(pairs.signal_date).dt.to_period("M").astype(str)
    out=[]
    for (pattern,arm),g in pairs.groupby(["pattern","arm"]):
        ci=interval(g,"delta_pct",12 if arm!="X04_ATR5" else 6)
        out.append({"pattern":pattern,"arm":arm,"paired_n":len(g),"mean_delta_pct":g.delta_pct.mean(),
                    "ci_low_pct":ci[0],"ci_high_pct":ci[1]})
    pd.DataFrame(out).to_csv(OUT/"common_40_paired.csv",index=False)
    print("common horizon rows",len(result),"mature signals",len(original))


if __name__=="__main__":main()
