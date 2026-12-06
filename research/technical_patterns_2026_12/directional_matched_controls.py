"""Same-date pattern/control forward-return diagnostic on exchange-session horizons."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"results/research/technical_patterns_2026_12/swing_stage_a_2024_26/exit_compatibility/historical"


def main():
    match=pd.read_parquet(OUT/"same_date_match_status.parquet")
    match=match[match.reason=="MATCHED"]
    pattern=pd.read_parquet(OUT/"directional_exact.parquet").set_index("signal_id")
    panel=pd.read_parquet(ROOT/"external/nse_archive/clean_panel_execution_v2.parquet",columns=["symbol","date","close","high"])
    panel=panel[panel.symbol.isin(match.control_symbol.unique())]
    groups={s:g.sort_values("date").reset_index(drop=True) for s,g in panel.groupby("symbol",sort=False)}
    dates=sorted(pd.Timestamp(x) for x in pd.read_parquet(ROOT/"external/nse_archive/clean_panel_execution_v2.parquet",columns=["date"]).date.unique() if pd.Timestamp(x)>=pd.Timestamp("2024-01-01"))
    index={dt:i for i,dt in enumerate(dates)}
    rows=[]
    for rec in match.itertuples(index=False):
        p=pattern.loc[rec.matched_pattern_id]
        d=groups[rec.control_symbol]; dt=pd.Timestamp(rec.control_signal_date)
        t=int(np.searchsorted(d.date.to_numpy(),np.datetime64(dt)))
        if t>=len(d) or pd.Timestamp(d.date.iloc[t])!=dt:raise ValueError("Control signal absent")
        g=index[dt]; c0=float(d.close.iloc[t])
        row={"matched_pattern_id":rec.matched_pattern_id,"pattern":p.pattern,"control_symbol":rec.control_symbol}
        for h in (5,10,20,40):
            want=dates[g+1:g+h+1]; part=d.iloc[t+1:t+h+1]
            if len(want)!=h or len(part)!=h or list(part.date)!=want or pd.isna(p[f"ret_{h}"]):
                row[f"delta_ret_{h}"]=np.nan;continue
            control_ret=100*(float(part.close.iloc[-1])/c0-1)
            row[f"delta_ret_{h}"]=float(p[f"ret_{h}"])-control_ret
            row[f"pattern_ret_{h}"]=float(p[f"ret_{h}"])
            row[f"control_ret_{h}"]=control_ret
        rows.append(row)
    z=pd.DataFrame(rows);z.to_parquet(OUT/"directional_matched.parquet",index=False)
    z.groupby("pattern").agg(matched=("matched_pattern_id","size"),n40=("delta_ret_40","count"),
                             mean_pattern40=("pattern_ret_40","mean"),mean_control40=("control_ret_40","mean"),
                             mean_delta40=("delta_ret_40","mean")).reset_index().to_csv(OUT/"directional_matched_summary.csv",index=False)
    print("directional pairs",len(z))


if __name__=="__main__":main()
