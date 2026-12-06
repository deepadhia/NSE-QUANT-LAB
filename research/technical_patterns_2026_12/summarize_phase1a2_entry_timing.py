"""Frozen paired summaries for Phase 1A.2 timing opportunities."""
from __future__ import annotations

import argparse
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "results/research/technical_patterns_2026_12/phase1a_2_entry_timing"
PERIODS = {"DISCOVERY": ("2007-01-01", "2016-12-31"),
           "VALIDATION": ("2017-01-01", "2021-12-31"),
           "HISTORICAL_EVAL": ("2022-01-01", "2026-10-30")}
RANKS = {"ALL": (1, 15), "RANK_1_5": (1, 5), "RANK_6_10": (6, 10), "RANK_11_15": (11, 15)}


def basic_summary(g: pd.DataFrame) -> dict:
    n = len(g)
    filled = g[g.status == "FILLED"]
    ret = pd.to_numeric(g.net_liq_pct, errors="coerce")
    writeoff_ret = pd.Series(np.where(g.terminal_ended.fillna(False), g.writeoff_pct, g.net_liq_pct), index=g.index)
    r = {"n_original": n, "n_filled": len(filled), "fill_pct": 100*len(filled)/n if n else np.nan,
         "mean_common_net_liq_pct": ret.mean(), "median_common_net_liq_pct": ret.median(),
         "mean_writeoff_bound_pct": writeoff_ret.mean(),
         "p10_common_net_liq_pct": ret.quantile(.1), "mean_mark_pct": g.net_mark_pct.mean(),
         "mean_wait_sessions": g.wait_sessions.mean(), "never_entered_pct": 100*(g.status != "FILLED").mean(),
         "mean_invested_fraction_252_pct": 100*g.invested_fraction_252.mean(),
         "mean_entry_vs_e00_pct": g.entry_vs_e00_pct.mean(),
         "mean_mae_filled_pct": filled.mae_pct.mean(), "mean_mfe_filled_pct": filled.mfe_pct.mean(),
         "mean_initial_risk_pct": filled.initial_risk_pct.mean(),
         "median_reward_risk_common": filled.reward_risk_common.median(),
         "mean_double_cost_net_liq_pct": g.double_cost_net_liq_pct.mean(),
         "retrospective_eod_circuit_proxy_n": int(g.retrospective_eod_circuit_proxy.sum())}
    for threshold in (5, 10, 20):
        col = f"draw{threshold}"
        r[f"draw{threshold}_filled_pct"] = 100*filled[col].mean() if len(filled) else np.nan
        r[f"draw{threshold}_all_original_pct"] = 100*g[col].fillna(False).mean() if n else np.nan
    for threshold in (10, 20, 30):
        r[f"pre_fill_gain{threshold}_pct"] = 100*g[f"pre_fill_gain{threshold}"].mean()
    for h in (63, 252):
        m = filled[filled[f"post{h}_mae_pct"].notna()] if f"post{h}_mae_pct" in filled else filled.iloc[0:0]
        r[f"post{h}_mature_filled_n"] = len(m)
        r[f"post{h}_mae_mean_pct"] = m[f"post{h}_mae_pct"].mean() if len(m) else np.nan
        r[f"post{h}_mfe_mean_pct"] = m[f"post{h}_mfe_pct"].mean() if len(m) else np.nan
        r[f"post{h}_draw20_filled_pct"] = 100*m[f"post{h}_draw20"].mean() if len(m) else np.nan
    winners = g[g.e00_2x_504_hit == True]
    r["e00_2x_504_mature_n"] = int(g.e00_2x_504_mature.fillna(False).sum())
    r["e00_2x_winners_n"] = len(winners)
    r["e00_2x_missed_pct"] = 100*winners.missed_e00_2x.mean() if len(winners) else np.nan
    r["terminal_ended_n"] = int(g.terminal_ended.fillna(False).sum())
    return r


def paired_frame(raw: pd.DataFrame, strategy: str, period: str, arm: str) -> pd.DataFrame:
    start, end = PERIODS[period]
    x = raw[(raw.strategy == strategy) & raw.decision_date.between(start, end)]
    key = ["strategy", "symbol", "decision_date"]
    a = x[x.arm == arm].set_index(key)
    b = x[x.arm == "E00"].set_index(key)
    p = a[["net_liq_pct", "draw20", "missed_e00_2x"]].join(
        b[["net_liq_pct", "draw20"]], lsuffix="_arm", rsuffix="_base", how="inner").reset_index()
    p["delta"] = p.net_liq_pct_arm - p.net_liq_pct_base
    p["month_block"] = p.decision_date.dt.to_period("M").astype(str)
    return p


def bootstrap_paired(p: pd.DataFrame, seed: int = 1212, reps: int = 1000) -> dict:
    """Conservative envelope of issuer and 12-month calendar-block cluster intervals."""
    if len(p) < 30:
        return {"mean_delta_pp": p.delta.mean(), "ci_low_pp": np.nan, "ci_high_pp": np.nan,
                "p_upper_bound": np.nan, "n_pair": len(p)}
    rng = np.random.default_rng(seed)
    vals = []
    p = p.copy()
    p["year_block"] = p.decision_date.dt.year.astype(str)
    for unit in ("symbol", "year_block"):
        clusters = [v.delta.to_numpy(float) for _, v in p.groupby(unit)]
        k = len(clusters)
        means = np.empty(reps)
        for i in range(reps):
            sampled = rng.integers(k, size=k)
            arr = np.concatenate([clusters[j] for j in sampled])
            means[i] = np.mean(arr)
        vals.append(means)
    # Bonferroni simultaneous 95% coverage for the frozen eight-comparison family.
    lo = min(np.quantile(v, .003125) for v in vals)
    hi = max(np.quantile(v, .996875) for v in vals)
    observed = p.delta.mean()
    # Percentile-sign tail is a conservative descriptive bound, not an exact randomization p-value.
    p_bound = max((1 + (v <= 0).sum()) / (reps + 1) if observed > 0 else
                  (1 + (v >= 0).sum()) / (reps + 1) for v in vals)
    return {"mean_delta_pp": observed, "ci_low_pp": lo, "ci_high_pp": hi,
            "p_upper_bound": min(1.0, 2*p_bound), "n_pair": len(p)}


def summarize(raw: pd.DataFrame, output: Path) -> None:
    raw["decision_date"] = pd.to_datetime(raw.decision_date)
    rows = []
    for strat in sorted(raw.strategy.unique()):
        for period, (start, end) in PERIODS.items():
            for rank_name, (low, high) in RANKS.items():
                sub = raw[(raw.strategy == strat) & raw.decision_date.between(start, end) &
                          raw.selection_rank.between(low, high)]
                for arm, g in sub.groupby("arm"):
                    rows.append({"strategy": strat, "period": period, "rank_group": rank_name,
                                 "arm": arm, **basic_summary(g)})
    summary = pd.DataFrame(rows)
    summary.to_csv(output / "descriptive_summary.csv", index=False)
    pair_rows = []
    for strat in sorted(raw.strategy.unique()):
        for period in PERIODS:
            for arm in ("E01", "E02", "E03", "E04"):
                p = paired_frame(raw, strat, period, arm)
                stat = bootstrap_paired(p)
                pair_rows.append({"strategy": strat, "period": period, "arm": arm, **stat})
    paired = pd.DataFrame(pair_rows)
    # Holm adjustment in the predeclared eight-comparison family, separately per era.
    paired["holm_p_bound"] = np.nan
    for period, ids in paired.groupby("period").groups.items():
        ordered = sorted(ids, key=lambda i: paired.loc[i, "p_upper_bound"] if pd.notna(paired.loc[i, "p_upper_bound"]) else 1.)
        previous = 0.0
        for rank, idx in enumerate(ordered):
            p0 = paired.loc[idx, "p_upper_bound"]
            if not np.isfinite(p0):
                continue
            previous = max(previous, min(1., (len(ordered)-rank)*p0))
            paired.loc[idx, "holm_p_bound"] = previous
    paired.to_csv(output / "paired_uncertainty.csv", index=False)
    risk_rows = []
    for strat in sorted(raw.strategy.unique()):
        for period, (start, end) in PERIODS.items():
            x = raw[(raw.strategy == strat) & raw.decision_date.between(start, end)]
            base = x[(x.arm == "E00") & (x.status == "FILLED")].set_index(["symbol", "decision_date"])
            for arm in ("E01", "E02", "E03", "E04"):
                delayed = x[(x.arm == arm) & (x.status == "FILLED")].set_index(["symbol", "decision_date"])
                joined = delayed.join(base, lsuffix="_arm", rsuffix="_base", how="inner")
                row = {"strategy": strat, "period": period, "arm": arm, "both_filled_n": len(joined)}
                for field in ("mae_pct", "mfe_pct", "post63_mae_pct", "post63_mfe_pct",
                              "post252_mae_pct", "post252_mfe_pct", "net_liq_pct"):
                    a = pd.to_numeric(joined[f"{field}_arm"], errors="coerce")
                    b = pd.to_numeric(joined[f"{field}_base"], errors="coerce")
                    row[f"paired_delta_{field}"] = (a-b).mean()
                    row[f"paired_{field}_mature_n"] = int((a.notna() & b.notna()).sum())
                for field in ("draw5", "draw10", "draw20", "post63_draw20", "post252_draw20"):
                    a = joined[f"{field}_arm"].astype(float)
                    b = joined[f"{field}_base"].astype(float)
                    row[f"paired_delta_{field}_pp"] = 100*(a-b).mean()
                risk_rows.append(row)
    pd.DataFrame(risk_rows).to_csv(output / "paired_both_filled_risk.csv", index=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    args = ap.parse_args()
    output = BASE / ("smoke" if args.smoke else "historical")
    summarize(pd.read_parquet(output / "entry_opportunities.parquet"), output)
