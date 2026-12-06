"""Dependence-aware statistical inference, finite-sample guards, episode diagnostics, and BH FDR (v2)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence
import numpy as np
import pandas as pd


def finite_cluster_bootstrap_ci(
    values: np.ndarray,
    clusters: np.ndarray,
    weights: Optional[np.ndarray] = None,
    n_boot: int = 2000,
    seed: int = 42,
    min_clusters: int = 15,
) -> Dict[str, Any]:
    """Weighted cluster bootstrap with strict min-cluster safeguard and Phipson-Smyth add-one p-value.

    Never returns artificial p=0.0, and refuses to emit inferential CIs below `min_clusters`.
    """
    vals = np.asarray(values, dtype=np.float64)
    cl = np.asarray(clusters)
    w = np.ones_like(vals, dtype=np.float64) if weights is None else np.asarray(weights, dtype=np.float64)

    valid = np.isfinite(vals) & np.isfinite(w) & (w > 0) & pd.notna(cl)
    vals, cl, w = vals[valid], cl[valid], w[valid]
    n_obs = int(len(vals))
    if n_obs == 0:
        return {"n_obs": 0, "n_clusters": 0, "mean": np.nan, "ci_lo": np.nan, "ci_hi": np.nan,
                "p_val": np.nan, "valid_ci": False, "status": "EMPTY"}

    pt_mean = float(np.sum(vals * w) / np.sum(w))
    uniq, inv = np.unique(cl, return_inverse=True)
    n_cl = int(len(uniq))
    if n_cl < min_clusters:
        return {
            "n_obs": n_obs,
            "n_clusters": n_cl,
            "mean": pt_mean,
            "ci_lo": np.nan,
            "ci_hi": np.nan,
            "p_val": np.nan,
            "valid_ci": False,
            "status": f"INSUFFICIENT_CLUSTERS_{n_cl}_LT_{min_clusters}",
        }

    cl_wsums = np.bincount(inv, weights=vals * w, minlength=n_cl)
    cl_w = np.bincount(inv, weights=w, minlength=n_cl)

    rng = np.random.default_rng(seed)
    idx = rng.integers(0, n_cl, size=(n_boot, n_cl))
    boot_den = np.maximum(cl_w[idx].sum(axis=1), 1e-12)
    boot_means = cl_wsums[idx].sum(axis=1) / boot_den

    lo, hi = np.percentile(boot_means, [2.5, 97.5])
    # Finite-resampling add-one correction: strictly positive p > 0
    le_cnt = int(np.sum(boot_means <= 0.0))
    ge_cnt = int(np.sum(boot_means >= 0.0))
    p_le = (1.0 + le_cnt) / (1.0 + n_boot)
    p_ge = (1.0 + ge_cnt) / (1.0 + n_boot)
    pval = float(min(1.0, 2.0 * min(p_le, p_ge)))

    return {
        "n_obs": n_obs,
        "n_clusters": n_cl,
        "mean": pt_mean,
        "ci_lo": float(lo),
        "ci_hi": float(hi),
        "p_val": pval,
        "valid_ci": True,
        "status": "OK",
    }


def dependence_aware_inference(
    values: np.ndarray,
    horizon_d: int,
    sess_idx: np.ndarray,
    symbols: np.ndarray,
    control_symbols: Optional[np.ndarray] = None,
    episode_ids: Optional[np.ndarray] = None,
    weights: Optional[np.ndarray] = None,
    n_boot: int = 2000,
    seed: int = 42,
    min_clusters: int = 15,
    min_horizon_blocks_long: int = 4,
) -> Dict[str, Any]:
    """Horizon- and dependence-aware separate-axis bootstrap sensitivity diagnostic.

    Note: Combines separate one-axis cluster bootstraps (`min(ci_lo)`, `max(ci_hi)`, `max(p_val)` across
    issuer, horizon_block, optional control_symbol, optional episode) as a conservative sensitivity
    diagnostic rather than certified joint multiway dependence inference. Refuses inference when any
    active axis has `< min_clusters` clusters or `horizon_d >= 504` has `< min_horizon_blocks_long` blocks.
    """
    vals = np.asarray(values, dtype=np.float64)
    s_idx = np.asarray(sess_idx, dtype=np.int64)
    syms = np.asarray(symbols)
    w = np.ones_like(vals, dtype=np.float64) if weights is None else np.asarray(weights, dtype=np.float64)
    valid = np.isfinite(vals) & np.isfinite(w) & (w > 0)
    if not valid.any():
        return {"n_obs": 0, "mean": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "p_val": np.nan,
                "inference_valid": False, "inference_scope": "CONSERVATIVE_ONE_AXIS_SENSITIVITY",
                "status": "EMPTY", "axis_details": {}}

    pt_mean = float(np.sum(vals[valid] * w[valid]) / np.sum(w[valid]))
    block_len = max(21, int(horizon_d))
    horizon_blocks = s_idx // block_len

    axes: Dict[str, np.ndarray] = {
        "issuer": syms,
        "horizon_block": horizon_blocks,
    }
    if control_symbols is not None:
        axes["control_symbol"] = np.asarray(control_symbols)
    if episode_ids is not None:
        axes["episode"] = np.asarray(episode_ids)

    axis_details: Dict[str, Dict[str, Any]] = {}
    for offset, (ax_name, ax_arr) in enumerate(axes.items()):
        axis_details[ax_name] = finite_cluster_bootstrap_ci(
            vals, ax_arr, weights=w, n_boot=n_boot, seed=seed + offset, min_clusters=min_clusters
        )

    n_hblocks = axis_details["horizon_block"]["n_clusters"]
    if int(horizon_d) >= 504 and n_hblocks < min_horizon_blocks_long:
        return {
            "n_obs": int(valid.sum()),
            "mean": pt_mean,
            "ci_lo": np.nan,
            "ci_hi": np.nan,
            "p_val": np.nan,
            "inference_valid": False,
            "inference_scope": "CONSERVATIVE_ONE_AXIS_SENSITIVITY",
            "status": f"INSUFFICIENT_LONG_HORIZON_CYCLES_DESCRIPTIVE_ONLY (blocks={n_hblocks})",
            "axis_details": axis_details,
        }

    # Check if every active axis satisfies valid_ci
    failed_axes = [f"{k}:{v['status']}" for k, v in axis_details.items() if not v["valid_ci"]]
    if failed_axes:
        # Preserve descriptive status cleanly instead of returning invalid CIs
        return {
            "n_obs": int(valid.sum()),
            "mean": pt_mean,
            "ci_lo": np.nan,
            "ci_hi": np.nan,
            "p_val": np.nan,
            "inference_valid": False,
            "inference_scope": "CONSERVATIVE_ONE_AXIS_SENSITIVITY",
            "status": "DESCRIPTIVE_ONLY (" + "; ".join(failed_axes) + ")",
            "axis_details": axis_details,
        }

    ci_lo = float(min(v["ci_lo"] for v in axis_details.values()))
    ci_hi = float(max(v["ci_hi"] for v in axis_details.values()))
    p_val = float(max(v["p_val"] for v in axis_details.values()))
    return {
        "n_obs": int(valid.sum()),
        "mean": pt_mean,
        "ci_lo": ci_lo,
        "ci_hi": ci_hi,
        "p_val": p_val,
        "inference_valid": True,
        "inference_scope": "CONSERVATIVE_ONE_AXIS_SENSITIVITY",
        "status": "OK",
        "axis_details": axis_details,
    }


def episode_dependence_diagnostics(
    df: pd.DataFrame,
    value_col: str,
    ep_col: str = "ep_id",
    sym_col: str = "symbol",
    date_col: str = "signal_date",
    longest_ep_id: int = 6,
    complete_ep_ids: Optional[Sequence[int]] = None,
) -> Dict[str, Any]:
    """Compute per-episode, equal-episode vs signal-weighted, first-in-episode, LOEO, and ex-longest-episode views."""
    if df.empty or value_col not in df.columns:
        return {"per_episode": pd.DataFrame(), "summary": {}}

    sub = df.copy()
    valid = sub[sub[value_col].notna()].copy()
    cens_df = sub[sub[value_col].isna()]

    ep_rows: List[Dict[str, Any]] = []
    for ep, g in sub.groupby(ep_col, sort=True):
        gv = g[g[value_col].notna()]
        ep_rows.append({
            ep_col: ep,
            "signals_total": int(len(g)),
            "mature_n": int(len(gv)),
            "censored_n": int(len(g) - len(gv)),
            "unique_issuers": int(g[sym_col].nunique()),
            "mature_issuers": int(gv[sym_col].nunique()),
            "mean": float(gv[value_col].mean()) if len(gv) else np.nan,
            "median": float(gv[value_col].median()) if len(gv) else np.nan,
        })
    per_ep = pd.DataFrame(ep_rows)

    if valid.empty:
        return {"per_episode": per_ep, "summary": {"mature_n": 0, "censored_n": int(len(cens_df))}}

    sig_mean = float(valid[value_col].mean())
    ep_means = valid.groupby(ep_col)[value_col].mean()
    eq_ep_mean = float(ep_means.mean()) if len(ep_means) else np.nan

    if complete_ep_ids is not None:
        comp_means = ep_means.loc[ep_means.index.isin(list(complete_ep_ids))]
        eq_comp_mean = float(comp_means.mean()) if len(comp_means) else np.nan
    else:
        eq_comp_mean = np.nan

    first_ep = (
        valid.sort_values([ep_col, sym_col, date_col])
        .drop_duplicates([ep_col, sym_col], keep="first")
    )
    first_ep_mean = float(first_ep[value_col].mean()) if len(first_ep) else np.nan

    loeo_means = []
    for drop_ep in ep_means.index:
        rem = valid[valid[ep_col] != drop_ep]
        if len(rem):
            loeo_means.append(float(rem[value_col].mean()))
    loeo_min = min(loeo_means) if loeo_means else np.nan
    loeo_max = max(loeo_means) if loeo_means else np.nan

    ex_long = valid[valid[ep_col] != longest_ep_id]
    ex_long_mean = float(ex_long[value_col].mean()) if len(ex_long) else np.nan

    return {
        "per_episode": per_ep,
        "summary": {
            "episodes_with_mature": int(len(ep_means)),
            "mature_n": int(len(valid)),
            "censored_n": int(len(cens_df)),
            "signal_weighted_mean": sig_mean,
            "equal_episode_weighted_mean": eq_ep_mean,
            "equal_complete_episode_weighted_mean": eq_comp_mean,
            "first_in_episode_mean": first_ep_mean,
            "first_in_episode_n": int(len(first_ep)),
            "loeo_min": loeo_min,
            "loeo_max": loeo_max,
            "excl_longest_ep_mean": ex_long_mean,
            "excl_longest_ep_n": int(len(ex_long)),
        },
    }


def tail_concentration_summary(values: np.ndarray) -> Dict[str, float]:
    """Quantify top-1 / top-3 outlier contribution alongside positive-skew descriptive statistics."""
    vals = np.asarray(values, dtype=np.float64)
    vals = vals[np.isfinite(vals)]
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": np.nan, "median": np.nan, "iqr": np.nan,
                "ex_top1_mean": np.nan, "ex_top3_mean": np.nan, "top1_share_pct": np.nan, "top3_share_pct": np.nan, "skew": np.nan}
    s = np.sort(vals)[::-1]
    tot = float(np.sum(s))
    ex1 = float(np.mean(s[1:])) if n > 1 else np.nan
    ex3 = float(np.mean(s[3:])) if n > 3 else np.nan
    t1_sh = float(100.0 * s[0] / tot) if tot > 0 else np.nan
    t3_sh = float(100.0 * np.sum(s[:min(3, n)]) / tot) if tot > 0 else np.nan
    iqr = float(np.percentile(s, 75) - np.percentile(s, 25))
    skew = float(pd.Series(s).skew()) if n >= 3 else np.nan
    return {
        "n": int(n),
        "mean": float(np.mean(s)),
        "median": float(np.median(s)),
        "iqr": iqr,
        "ex_top1_mean": ex1,
        "ex_top3_mean": ex3,
        "top1_share_pct": t1_sh,
        "top3_share_pct": t3_sh,
        "skew": skew,
    }


def benjamini_hochberg_family(
    df: pd.DataFrame,
    family_cols: Optional[Sequence[str]] = None,
    p_col: str = "p_val",
    out_col: str = "bh_q",
) -> pd.DataFrame:
    """Apply Benjamini-Hochberg FDR consistently over pre-declared hypothesis families."""
    out = df.copy()
    if out.empty or p_col not in out.columns:
        out[out_col] = np.nan
        return out

    def _bh(arr_in: np.ndarray) -> np.ndarray:
        arr = np.asarray(arr_in, dtype=np.float64)
        q = np.full_like(arr, np.nan)
        valid = np.flatnonzero(np.isfinite(arr))
        m = len(valid)
        if m == 0:
            return q
        pv = arr[valid]
        order = np.argsort(pv)
        ranked = pv[order]
        adj = np.minimum(1.0, ranked * m / np.arange(1, m + 1))
        adj = np.minimum.accumulate(adj[::-1])[::-1]
        res = np.empty_like(pv)
        res[order] = adj
        q[valid] = res
        return q

    if not family_cols:
        out[out_col] = _bh(out[p_col].to_numpy(float))
    else:
        out[out_col] = np.nan
        for _, idx in out.groupby(list(family_cols), dropna=False).groups.items():
            pos = list(idx)
            out.loc[pos, out_col] = _bh(out.loc[pos, p_col].to_numpy(float))
    return out
