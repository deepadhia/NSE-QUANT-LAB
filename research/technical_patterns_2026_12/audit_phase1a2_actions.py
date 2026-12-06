"""Count share-basis transitions during Phase 1A.2 counterfactual holds."""
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "external/nse_archive/clean_panel_execution_v2.parquet"
OUT = ROOT / "results/research/technical_patterns_2026_12/phase1a_2_entry_timing/historical"

def main():
    x = pd.read_parquet(OUT / "entry_opportunities.parquet")
    held = x[x.status == "FILLED"].copy()
    panel = pd.read_parquet(PANEL, columns=["symbol", "date", "price_adjustment_factor",
                                              "share_action_verified", "split_ratio", "bonus_ratio"])
    panel = panel.sort_values(["symbol", "date"])
    previous = panel.groupby("symbol").price_adjustment_factor.shift()
    events = panel[previous.notna() & ~np.isclose(panel.price_adjustment_factor, previous, rtol=1e-8)].copy()
    events["ratio"] = events.price_adjustment_factor / previous.loc[events.index]
    by_symbol = {s: g for s, g in events.groupby("symbol")}
    rows = []
    for r in held.itertuples(index=False):
        e = by_symbol.get(r.symbol)
        if e is None:
            n = nu = nf = 0
        else:
            w = e[(e.date > r.entry_date) & (e.date <= r.endpoint)]
            n = len(w)
            nu = int((~w.share_action_verified.fillna(False)).sum())
            nf = int((~np.isclose(w.ratio, np.round(w.ratio), atol=1e-7, rtol=0)).sum())
        rows.append({"strategy": r.strategy, "symbol": r.symbol, "decision_date": r.decision_date,
                     "arm": r.arm, "action_transitions": n, "unverified_transitions": nu,
                     "noninteger_factor_ratios": nf})
    result = pd.DataFrame(rows)
    result.to_csv(OUT / "corporate_action_exposure.csv", index=False)
    print(result.groupby(["strategy", "arm"])[["action_transitions", "unverified_transitions",
                                                  "noninteger_factor_ratios"]].sum().to_string())
    print("affected filled opportunities", (result.action_transitions > 0).sum(),
          "unverified affected", (result.unverified_transitions > 0).sum())

if __name__ == "__main__":
    main()
