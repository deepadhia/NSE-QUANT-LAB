"""Test 1 (see PREDECLARED.md): does the EML earnings gate add forward return inside the momentum candidate set?"""
import os, sys
import numpy as np, pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scratch")); sys.path.insert(0, os.path.join(ROOT, "src"))
import falsify_eml as fe
from backtest_earnings_momentum_leader import EarningsMomentumLeaderPITStrategy

OUT = os.path.dirname(os.path.abspath(__file__))
H = 126
TOP5 = {"CGPOWER", "CUPID", "APARINDS", "ANANTRAJ", "KIRLOSENG"}

fe._init_shared()
U, store, bench = fe._WORKER_UNIVERSE, fe._WORKER_STORE, fe._WORKER_BENCH
s = EarningsMomentumLeaderPITStrategy(pit_financials_store=store, benchmark=bench,
                                      require_fundamental_gate=False, use_regime=False)
all_dates = pd.DatetimeIndex(sorted(set().union(*[set(df["date"]) for df in U.values()])))
ms = pd.Series(all_dates, index=all_dates).groupby(all_dates.to_period("M")).max()
dec_dates = [d for d in ms if pd.Timestamp("2019-04-01") <= d <= pd.Timestamp("2026-04-30")]

rows = []
for d in dec_dates:
    regime_on = not s.regime_below(d)
    cand = s.select_entry_candidates(U, d, {})
    for sym, mrank in zip(cand["symbol"], cand["rank"]):
        df = U[sym]; dates = df["date"].to_numpy()
        k = int(np.searchsorted(dates, np.datetime64(d)))
        if k + 1 >= len(df):
            continue
        e = float(df["open"].iloc[k + 1]); j = min(k + H, len(df) - 1)
        x = float(df["close"].iloc[j])
        rows.append(dict(date=d, sym=sym, mom_rank=int(mrank), regime_on=regime_on,
                         gate=s._passes_fundamental_inflection(sym, d),
                         r6=x / e - 1.0, truncated=(k + H > len(df) - 1)))
    print(d.date(), len(cand), flush=True)

X = pd.DataFrame(rows)
X.to_csv(os.path.join(OUT, "test1_rows.csv"), index=False)
X.groupby("date")["gate"].mean().rename("pass_rate").to_csv(os.path.join(OUT, "gate_pass_rate.csv"))

lo, hi = X["r6"].quantile([0.01, 0.99])
X["r6w"] = X["r6"].clip(lo, hi)
rng = np.random.default_rng(20261130)

def monthly(df):
    g = df.groupby(["date", "gate"])["r6w"].agg(["mean", "median"]).unstack("gate").dropna()
    return pd.DataFrame({"mean_diff": g[("mean", True)] - g[("mean", False)],
                         "med_diff": g[("median", True)] - g[("median", False)]})

def boot(v, n=5000):
    v = np.asarray(v); b = rng.choice(v, size=(n, len(v)), replace=True).mean(1)
    return float(v.mean()), float(np.percentile(b, 2.5)), float(np.percentile(b, 97.5))

def report(df, label):
    m = monthly(df)
    mean, l, u = boot(m["mean_diff"])
    yrs = m["mean_diff"].groupby(m.index.year).mean()
    print(f"\n[{label}] months={len(m)} rows={len(df)} pass_rate={df.gate.mean():.2f}")
    print(f"  mean pass-fail 6m fwd (winsor): {mean*100:+.2f}pp  95% CI [{l*100:+.2f}, {u*100:+.2f}]")
    print(f"  median of monthly median-diff: {m['med_diff'].median()*100:+.2f}pp")
    print("  by year:", {int(k): round(v * 100, 1) for k, v in yrs.items()})
    print(f"  raw means: pass {df[df.gate].r6.mean()*100:.1f}%  fail {df[~df.gate].r6.mean()*100:.1f}%")
    return m, l, yrs

R = X[X.regime_on]
m, l, yrs = report(R, "PRIMARY regime-on, all RS>=80 candidates")
_, l_ex, _ = report(R[~R.sym.isin(TOP5)], "regime-on, excluding top-5 EML winners")
report(R[R.mom_rank <= 30], "secondary: regime-on, top-30 by momentum")
report(X, "secondary: all months")

yr_pos = int((yrs.loc[2019:2025] > 0).sum())
a, b, c, dd = l > 0, m["med_diff"].median() > 0, yr_pos >= 5, l_ex > 0
print(f"\nTEST 1 criteria: (a) CI>0 {a} | (b) median>0 {b} | (c) years+ {yr_pos}/7 {c} | (d) ex-top5 CI>0 {dd}")
print("TEST 1:", "PASS" if all([a, b, c, dd]) else "FAIL")
