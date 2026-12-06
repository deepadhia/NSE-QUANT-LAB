"""Retrospective share-action exposure audit; does not select trades by future events."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"results/research/technical_patterns_2026_12/swing_stage_a_2024_26/historical"
PANEL=ROOT/"external/nse_archive/clean_panel_execution_v2.parquet"

def main():
    x=pd.read_parquet(OUT/"trade_ledger.parquet")
    x=x[(x.rr==2)&(x.entry_status=="FILLED")].copy()
    panel=pd.read_parquet(PANEL,columns=["symbol","date","price_adjustment_factor","share_action_verified"])
    panel=panel[(panel.date>=pd.Timestamp("2023-01-01"))&(panel.date<=pd.Timestamp("2026-10-30"))]
    panel=panel.sort_values(["symbol","date"])
    prev=panel.groupby("symbol").price_adjustment_factor.shift()
    ev=panel[prev.notna()&~np.isclose(panel.price_adjustment_factor,prev,rtol=1e-8)].copy()
    by={s:g for s,g in ev.groupby("symbol")}
    rows=[]
    for r in x.itertuples(index=False):
        e=by.get(r.symbol)
        if e is None or pd.isna(r.entry_date): n=unverified=0
        else:
            terminal=pd.Timestamp(r.exit_date) if pd.notna(r.exit_date) else min(pd.Timestamp(r.entry_date)+pd.Timedelta(days=90),pd.Timestamp("2026-10-30"))
            f=e[(e.date>r.entry_date)&(e.date<=terminal)]
            n=len(f);unverified=int((~f.share_action_verified.fillna(False)).sum())
        rows.append({"signal_id":r.signal_id,"pattern":r.pattern,"actions":n,"unverified_actions":unverified,
                     "trade_status":r.status})
    result=pd.DataFrame(rows)
    result.to_csv(OUT/"stage_a_action_exposure.csv",index=False)
    print(result.groupby("pattern")[["actions","unverified_actions"]].sum().to_string())
    print("affected trades",int((result.actions>0).sum()),"unverified affected",int((result.unverified_actions>0).sum()))

if __name__=="__main__":main()
