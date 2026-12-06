"""Test 2 (see PREDECLARED.md): BASE_ATR4 portfolio vs the same portfolio with a pass-rate-matched random gate."""
import concurrent.futures, hashlib, os, sys
import numpy as np, pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scratch")); sys.path.insert(0, os.path.join(ROOT, "src"))
import falsify_eml as fe

HERE = os.path.dirname(os.path.abspath(__file__))
RUN_DIR = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "null_runs")
N_SEEDS = 40
ACTUAL_CAGR = 35.38

_rates = pd.read_csv(os.path.join(HERE, "gate_pass_rate.csv"), parse_dates=["date"]).set_index("date")["pass_rate"]
_SEED = 0

def _rate(d):
    prior = _rates.loc[:d]
    return float(prior.iloc[-1]) if len(prior) else float(_rates.mean())

def _random_gate(self, sym, decision_date):
    if self.exclude_financials and sym.upper() in self.financial_symbols:
        return False
    h = hashlib.md5(f"{_SEED}|{sym}|{pd.Timestamp(decision_date).date()}".encode()).hexdigest()
    return int(h[:12], 16) / float(16 ** 12) < _rate(pd.Timestamp(decision_date))

def _init():
    fe.OUT_DIR = RUN_DIR
    fe.EMLStressStrategy._passes_fundamental_inflection = _random_gate
    fe._init_shared()

def _one(seed):
    global _SEED
    _SEED = seed
    r = fe._run_case({"name": f"NULL_{seed:02d}", "group": "null", "stop_mode": "ATR4"}, "write_off")
    r["seed"] = seed
    return r

if __name__ == "__main__":
    os.makedirs(RUN_DIR, exist_ok=True)
    rows = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=3, initializer=_init) as pool:
        for r in pool.map(_one, range(N_SEEDS)):
            rows.append(r); print(r["name"], r["status"], r.get("cagr"), r.get("top1"), flush=True)
    df = pd.DataFrame(rows); df.to_csv(os.path.join(HERE, "test2_null_runs.csv"), index=False)
    c = df["cagr"].astype(float)
    p95 = float(np.percentile(c, 95))
    print(f"\nnull CAGR: median {c.median():.2f} | p5 {np.percentile(c,5):.2f} | p95 {p95:.2f} | max {c.max():.2f}")
    print(f"actual {ACTUAL_CAGR} beats {int((c < ACTUAL_CAGR).sum())}/{len(c)} nulls; one-sided p = {(1 + (c >= ACTUAL_CAGR).sum()) / (1 + len(c)):.3f}")
    print(f"nulls holding CGPOWER as top trade: {df['top1'].astype(str).str.startswith('CGPOWER').sum()}/{len(df)}")
    print("TEST 2:", "PASS" if ACTUAL_CAGR > p95 else "FAIL")
