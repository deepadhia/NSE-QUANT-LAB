"""Independent overnight opening-gap audit for completed trend exits."""
from pathlib import Path
import pandas as pd
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"results/research/technical_patterns_2026_12/swing_stage_a_2024_26/exit_compatibility/historical"


def main():
    l=pd.read_parquet(OUT/"trade_ledger.parquet")
    v=l[(l.status=="FILLED")&l.arm.isin(("X02_EMA100","X03_SMA150","X04_ATR5"))].copy()
    p=pd.read_parquet(ROOT/"external/nse_archive/clean_panel_execution_v2.parquet",
                      columns=["symbol","date","close","raw_open","price_adjustment_factor"])
    p=p[p.symbol.isin(v.symbol.unique())].sort_values(["symbol","date"])
    p["prior_close"]=p.groupby("symbol").close.shift(1)
    p["open_adjusted"]=p.raw_open*p.price_adjustment_factor
    v=v.merge(p[["symbol","date","prior_close","open_adjusted"]],left_on=["symbol","exit_date"],
              right_on=["symbol","date"],how="left",validate="many_to_one")
    if v.prior_close.isna().any():raise ValueError("Missing previous close for completed exit")
    v["overnight_gap_pct"]=100*(v.open_adjusted/v.prior_close-1)
    v["adverse_gap"]=v.overnight_gap_pct<0
    v[["signal_id","cohort","arm","pattern","exit_date","overnight_gap_pct","adverse_gap"]].to_parquet(OUT/"exit_gap_ledger.parquet",index=False)
    v.groupby(["pattern","cohort","arm"]).agg(mature=("signal_id","size"),adverse_gap_pct=("adverse_gap",lambda x:100*x.mean()),
                                                  mean_gap_pct=("overnight_gap_pct","mean"),worst_gap_pct=("overnight_gap_pct","min")).reset_index().to_csv(OUT/"exit_gap_summary.csv",index=False)
    print("gap audited",len(v))


if __name__=="__main__":main()
