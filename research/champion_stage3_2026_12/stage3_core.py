"""Stage 3 analytics, drawdown/rolling metrics, crowding/concentration attribution, and §12 decision gates."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd


def compute_full_portfolio_metrics(
    arm_label: str,
    era_label: str,
    capital_tier: str,
    miss_policy: str,
    cost_mult: float,
    cfg: Any,
    metrics: Dict[str, Any],
    trades_df: pd.DataFrame,
    order_df: pd.DataFrame,
    exec_df: pd.DataFrame,
    nav_df: pd.DataFrame,
    bench: pd.Series,
    bench_sma200: pd.Series,
    uni_ind: Dict[str, pd.DataFrame],
    eval_end_dt: pd.Timestamp,
    extra_meta: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any], pd.DataFrame]:
    """Extract all §10 portfolio, drawdown, regime, cost, multibagger, and open-MTM metrics."""
    nav = nav_df.sort_values("date").reset_index(drop=True).copy()
    nav["date"] = pd.to_datetime(nav["date"])
    init_cap = float(cfg.initial_capital)
    ending_nav = float(nav["nav"].iloc[-1]) if not nav.empty else init_cap

    max_nav_eq_err = float((nav["nav"] - (nav["cash"] + nav["holdings_val"] - nav["tax_payable"])).abs().max()) if not nav.empty else 0.0
    net_cash_sum = float(exec_df["net_cash"].sum()) if not exec_df.empty else 0.0
    exp_final_cash = init_cap + net_cash_sum - float(metrics.get("total_tax_paid", 0.0))
    act_final_cash = float(nav["cash"].iloc[-1]) if not nav.empty else init_cap
    cash_recon_err = abs(act_final_cash - exp_final_cash)
    assert max_nav_eq_err < 1e-2, f"{arm_label} NAV equation mismatch: {max_nav_eq_err}"
    # total_tax_paid sums 2-decimal rounded annual FY taxes in engine.py, accumulating ~₹0.01-0.05 rounding drift over 15 years
    assert cash_recon_err < 0.25, f"{arm_label} cash recon mismatch: {cash_recon_err}"

    cagr = float(metrics.get("cagr_pct", 0.0))
    mdd = float(metrics.get("max_drawdown_pct", 0.0))
    calmar = round(cagr / abs(mdd), 3) if abs(mdd) > 1e-9 else np.nan
    sharpe = float(metrics.get("sharpe_ratio", np.nan))
    dr = nav["nav"].pct_change().dropna().to_numpy(float) if len(nav) > 1 else np.array([], dtype=float)
    sortino = np.nan
    if len(dr) > 0:
        ds = np.minimum(0.0, dr - (0.06 / 252.0))
        ds_dev = float(np.sqrt(np.mean(ds ** 2)) * np.sqrt(252.0))
        if ds_dev > 0:
            sortino = round((float(np.mean(dr)) * 252.0 - 0.06) / ds_dev, 3)

    # Drawdown peak, trough, recovery & underwater duration
    peak_s = nav["nav"].cummax().clip(lower=init_cap)
    dd_s = (nav["nav"] - peak_s) / peak_s * 100.0
    trough_i = int(dd_s.idxmin()) if not dd_s.empty else 0
    trough_dt = pd.Timestamp(nav.loc[trough_i, "date"]) if not nav.empty else pd.NaT
    peak_val = float(peak_s.loc[trough_i]) if not nav.empty else init_cap
    pre_peak = nav.loc[:trough_i]
    pk_rows = pre_peak[pre_peak["nav"] >= peak_val - 1e-9]
    peak_dt = pd.Timestamp(pk_rows["date"].iloc[0]) if not pk_rows.empty else pd.Timestamp(nav["date"].iloc[0])
    post_trough = nav.loc[trough_i + 1 :] if trough_i + 1 < len(nav) else nav.iloc[0:0]
    rec_rows = post_trough[post_trough["nav"] >= peak_val - 1e-9]
    rec_dt = pd.Timestamp(rec_rows["date"].iloc[0]) if not rec_rows.empty else pd.NaT
    max_dd_dur_sess = int((dd_s < -1e-6).sum())
    # Longest contiguous underwater spell in sessions
    uw_len = max_uw_len = 0
    for val in (dd_s < -1e-6):
        uw_len = uw_len + 1 if val else 0
        if uw_len > max_uw_len:
            max_uw_len = uw_len

    # Reconstruct open positions at eval_end_dt directly from execution_ledger for exact unrealized PnL + open trade stats
    tr_full = _build_closed_plus_open_positions(trades_df, exec_df, uni_ind, eval_end_dt)
    closed_rows = tr_full[~tr_full["is_open_end"]]
    open_rows = tr_full[tr_full["is_open_end"]]
    realized_pnl = float(closed_rows["net_pnl"].sum()) if not closed_rows.empty else 0.0
    unrealized_pnl = float(open_rows["net_pnl"].sum()) if not open_rows.empty else 0.0

    # Bull vs Bear cash/exposure/return on daily nav
    b_close = np.array([float(bench.get(pd.Timestamp(d), np.nan)) for d in nav["date"]], dtype=float)
    b_sma = np.array([float(bench_sma200.get(pd.Timestamp(d), np.nan)) for d in nav["date"]], dtype=float)
    is_bull = np.isfinite(b_close) & np.isfinite(b_sma) & (b_close >= b_sma)
    is_bear = np.isfinite(b_close) & np.isfinite(b_sma) & (b_close < b_sma)
    cash_pct = (nav["cash"] / nav["nav"].clip(lower=1.0) * 100.0).to_numpy(float)
    inv_pct = (nav["holdings_val"] / nav["nav"].clip(lower=1.0) * 100.0).to_numpy(float)
    daily_ret_arr = nav["nav"].pct_change().fillna(0.0).to_numpy(float)
    bull_cagr_proxy = round(float(((1.0 + daily_ret_arr[is_bull]).prod() ** (252.0 / max(1, is_bull.sum())) - 1.0) * 100.0), 2) if is_bull.any() else np.nan
    bear_cagr_proxy = round(float(((1.0 + daily_ret_arr[is_bear]).prod() ** (252.0 / max(1, is_bear.sum())) - 1.0) * 100.0), 2) if is_bear.any() else np.nan

    avg_nav = float(nav["nav"].mean()) if not nav.empty else init_cap
    turnover_mult = round(float(metrics.get("total_turnover", 0.0)) / avg_nav, 2) if avg_nav > 0 else np.nan
    n_sells = int((exec_df["action"] == "SELL").sum()) if not exec_df.empty else 0
    dp_charges = round(n_sells * float(cfg.dp_charge_sell), 2)

    if not closed_rows.empty:
        c_ret = closed_rows["ret_pct"].dropna()
        win_pct = round(float((closed_rows["net_pnl"] > 0).mean() * 100.0), 2)
        mean_ret = round(float(c_ret.mean()), 2)
        med_ret = round(float(c_ret.median()), 2)
        avg_hold = round(float(closed_rows["hold_days"].mean()), 1)
        med_hold = round(float(closed_rows["hold_days"].median()), 1)
    else:
        win_pct = mean_ret = med_ret = avg_hold = med_hold = np.nan

    n_2x_closed = int((closed_rows["ret_pct"] >= 100.0).sum()) if not closed_rows.empty else 0
    n_3x_closed = int((closed_rows["ret_pct"] >= 200.0).sum()) if not closed_rows.empty else 0
    n_5x_closed = int((closed_rows["ret_pct"] >= 400.0).sum()) if not closed_rows.empty else 0
    n_2x_all = int((tr_full["ret_pct"] >= 100.0).sum()) if not tr_full.empty else 0
    n_3x_all = int((tr_full["ret_pct"] >= 200.0).sum()) if not tr_full.empty else 0
    n_5x_all = int((tr_full["ret_pct"] >= 400.0).sum()) if not tr_full.empty else 0

    skips = int(metrics.get("skipped_orders", 0))
    gap_skips = int((order_df["status"] == "SKIPPED_GAP_LIMIT_EXCEEDED").sum()) if not order_df.empty else 0
    uc_skips = int((order_df["status"] == "SKIPPED_UPPER_CIRCUIT").sum()) if not order_df.empty else 0
    cash_skips = int((order_df["status"] == "REJECTED_INSUFFICIENT_CASH").sum()) if not order_df.empty else 0
    lc_defs = int((order_df["status"] == "DEFERRED_LOWER_CIRCUIT").sum()) if not order_df.empty else 0

    summary = {
        "arm": arm_label,
        "era": era_label,
        "capital_tier": capital_tier,
        "miss_policy": miss_policy,
        "cost_mult": float(cost_mult),
        "initial_capital": init_cap,
        "final_nav": round(ending_nav, 2),
        "total_net_gain": round(ending_nav - init_cap, 2),
        "cagr_pct": round(cagr, 2),
        "max_dd_pct": round(mdd, 2),
        "calmar_ratio": calmar,
        "sharpe_ratio": round(sharpe, 3) if np.isfinite(sharpe) else np.nan,
        "sortino_ratio": sortino,
        "completed_trades_n": int(len(closed_rows)),
        "open_positions_end_n": int(len(open_rows)),
        "buy_fills_n": int((exec_df["action"] == "BUY").sum()) if not exec_df.empty else 0,
        "sell_fills_n": n_sells,
        "win_pct": win_pct,
        "profit_factor": round(float(metrics.get("profit_factor", np.nan)), 2),
        "mean_trade_ret_pct": mean_ret,
        "med_trade_ret_pct": med_ret,
        "avg_hold_days": avg_hold,
        "med_hold_days": med_hold,
        "turnover_multiple": turnover_mult,
        "total_fees": round(float(metrics.get("total_statutory_fees", 0.0)), 2),
        "dp_charges": dp_charges,
        "total_slippage": round(float(metrics.get("total_slippage", 0.0)), 2),
        "total_tax_assessed": round(float(metrics.get("total_tax_assessed", 0.0)), 2),
        "total_tax_paid": round(float(metrics.get("total_tax_paid", 0.0)), 2),
        "realized_net_pnl": round(realized_pnl, 2),
        "unrealized_open_pnl": round(unrealized_pnl, 2),
        "avg_invested_pct": round(float(inv_pct.mean()), 2),
        "avg_cash_pct": round(float(cash_pct.mean()), 2),
        "bull_avg_cash_pct": round(float(cash_pct[is_bull].mean()), 2) if is_bull.any() else np.nan,
        "bear_avg_cash_pct": round(float(cash_pct[is_bear].mean()), 2) if is_bear.any() else np.nan,
        "bull_ann_ret_pct": bull_cagr_proxy,
        "bear_ann_ret_pct": bear_cagr_proxy,
        "avg_occupied_slots": round(float(nav["open_positions"].mean()), 2),
        "skipped_orders_n": skips,
        "gap_skips_n": gap_skips,
        "uc_skips_n": uc_skips,
        "cash_skips_n": cash_skips,
        "lc_deferrals_n": lc_defs,
        "actual_2x_closed_n": n_2x_closed,
        "actual_2x_all_n": n_2x_all,
        "actual_3x_all_n": n_3x_all,
        "actual_5x_all_n": n_5x_all,
        "cash_recon_err": round(cash_recon_err, 6),
        "max_nav_eq_err": round(max_nav_eq_err, 6),
    }
    if extra_meta:
        summary.update(extra_meta)

    dd_info = {
        "arm": arm_label,
        "era": era_label,
        "capital_tier": capital_tier,
        "miss_policy": miss_policy,
        "cost_mult": float(cost_mult),
        "max_dd_pct": round(mdd, 2),
        "peak_date": peak_dt.strftime("%Y-%m-%d"),
        "trough_date": trough_dt.strftime("%Y-%m-%d"),
        "recovery_date": rec_dt.strftime("%Y-%m-%d") if pd.notna(rec_dt) else "UNRECOVERED",
        "recovery_sessions": int(rec_rows.index[0] - trough_i) if pd.notna(rec_dt) and not rec_rows.empty else -1,
        "max_contiguous_underwater_sess": int(max_uw_len),
        "total_underwater_sess": max_dd_dur_sess,
        "pct_sessions_underwater": round(100.0 * max_dd_dur_sess / max(1, len(nav)), 2),
    }
    return summary, dd_info, tr_full


def _build_closed_plus_open_positions(
    trades_df: pd.DataFrame,
    exec_df: pd.DataFrame,
    uni_ind: Dict[str, pd.DataFrame],
    eval_end_dt: pd.Timestamp,
) -> pd.DataFrame:
    """Reconcile all closed trades plus end-open FIFO buys with exact outlay & MTM net_pnl."""
    rows: List[Dict[str, Any]] = []
    if not trades_df.empty:
        for _, r in trades_df.iterrows():
            entry_dt = pd.Timestamp(r["entry_date"])
            # Find matching BUY outlay from exec_df
            m_buy = exec_df[(exec_df["symbol"] == r["symbol"]) & (exec_df["action"] == "BUY") & (pd.to_datetime(exec_df["date"]) == entry_dt)]
            outlay = abs(float(m_buy["net_cash"].iloc[0])) if not m_buy.empty else float(r["entry_fill_price"]) * float(r["shares"])
            ret_pct = (float(r["net_pnl"]) / outlay * 100.0) if outlay > 0 else np.nan
            rows.append({
                "symbol": str(r["symbol"]),
                "entry_date": entry_dt.strftime("%Y-%m-%d"),
                "exit_date": str(r["exit_date"]),
                "is_open_end": False,
                "exit_reason": str(r["exit_reason"]),
                "hold_days": int(r["hold_days"]),
                "outlay": round(outlay, 2),
                "net_pnl": round(float(r["net_pnl"]), 2),
                "ret_pct": round(float(ret_pct), 2) if pd.notna(ret_pct) else np.nan,
                "deferral_days": int(r.get("deferral_days", 0)),
            })

    # Identify open buys via latest BUY after last SELL per symbol (FIFO 1-position-per-symbol invariant in engine)
    if not exec_df.empty:
        ex2 = exec_df.copy()
        ex2["dt"] = pd.to_datetime(ex2["date"])
        for sym, grp in ex2.groupby("symbol", sort=False):
            grp = grp.sort_values(["dt", "exec_id"])
            last_action = grp.iloc[-1]
            if str(last_action["action"]) == "BUY":
                entry_dt = pd.Timestamp(last_action["dt"])
                outlay = abs(float(last_action["net_cash"]))
                df_s = uni_ind.get(str(sym))
                if df_s is not None and not df_s.empty:
                    sub_b = df_s[df_s["date"] <= eval_end_dt]
                    last_r = sub_b.iloc[-1] if not sub_b.empty else df_s.iloc[-1]
                    last_px = float(last_r.get("raw_close", last_r["close"]))
                    # Account for any verified/applied corporate action factor ratio from entry bar to eval_end
                    ent_b = df_s[df_s["date"] == entry_dt]
                    fac_ent = float(ent_b["price_adjustment_factor"].iloc[0]) if (not ent_b.empty and "price_adjustment_factor" in ent_b.columns) else 1.0
                    fac_end = float(last_r.get("price_adjustment_factor", 1.0)) if "price_adjustment_factor" in last_r else 1.0
                    ratio = fac_end / fac_ent if fac_ent > 0 else 1.0
                    sh_end = int(np.floor(float(last_action["shares"]) * ratio + 1e-9)) if not np.isclose(float(last_action["shares"]) * ratio, round(float(last_action["shares"]) * ratio), atol=1e-7) else int(round(float(last_action["shares"]) * ratio))
                    mtm = sh_end * last_px
                else:
                    mtm = outlay
                net_pnl = mtm - outlay
                ret_pct = (net_pnl / outlay * 100.0) if outlay > 0 else np.nan
                rows.append({
                    "symbol": str(sym),
                    "entry_date": entry_dt.strftime("%Y-%m-%d"),
                    "exit_date": eval_end_dt.strftime("%Y-%m-%d"),
                    "is_open_end": True,
                    "exit_reason": "OPEN_AT_END",
                    "hold_days": int((eval_end_dt - entry_dt).days),
                    "outlay": round(outlay, 2),
                    "net_pnl": round(float(net_pnl), 2),
                    "ret_pct": round(float(ret_pct), 2) if pd.notna(ret_pct) else np.nan,
                    "deferral_days": 0,
                })
    return pd.DataFrame(rows)


def compute_annual_and_subperiod_rows(
    era_label: str,
    capital_tier: str,
    miss_policy: str,
    cost_mult: float,
    nav_by_arm: Dict[str, pd.DataFrame],
    init_cap: float,
    bench: pd.Series,
    bench_sma200: pd.Series,
) -> pd.DataFrame:
    """Compute annual returns + key subperiod returns per arm and exact Challenger - E0 differences."""
    ref_arm = "E0" if "E0" in nav_by_arm else next(iter(nav_by_arm))
    years = sorted(pd.to_datetime(nav_by_arm[ref_arm]["date"]).dt.year.unique())

    windows: List[Tuple[str, pd.Timestamp, pd.Timestamp]] = [
        (f"YR_{int(y)}", pd.Timestamp(f"{int(y)}-01-01"), pd.Timestamp(f"{int(y)}-12-31"))
        for y in years
    ]
    if era_label.startswith("HIST_2007_2021"):
        windows.extend([
            ("SUB_DEV_2007_2015", pd.Timestamp("2007-01-01"), pd.Timestamp("2015-12-31")),
            ("SUB_VAL_2016_2021", pd.Timestamp("2016-01-01"), pd.Timestamp("2021-12-31")),
            ("CYCLE_GFC_2008", pd.Timestamp("2008-01-01"), pd.Timestamp("2008-12-31")),
            ("CYCLE_RECOVERY_2009_2010", pd.Timestamp("2009-01-01"), pd.Timestamp("2010-12-31")),
            ("CYCLE_CHOP_2011_2013", pd.Timestamp("2011-01-01"), pd.Timestamp("2013-12-31")),
            ("CYCLE_BEAR_2018_2019", pd.Timestamp("2018-01-01"), pd.Timestamp("2019-12-31")),
            ("CYCLE_COVID_POST_2020_2021", pd.Timestamp("2020-01-01"), pd.Timestamp("2021-12-31")),
        ])

    rows: List[Dict[str, Any]] = []
    # Compute benchmark return over identical boundaries for context
    for w_lbl, d0, d1 in windows:
        arm_rets: Dict[str, Dict[str, float]] = {}
        for arm, ndf in nav_by_arm.items():
            n2 = ndf.sort_values("date").copy()
            n2["date"] = pd.to_datetime(n2["date"])
            sub = n2[(n2["date"] >= d0) & (n2["date"] <= d1)]
            if sub.empty:
                continue
            pre = n2[n2["date"] < d0]
            start_nav = float(pre["nav"].iloc[-1]) if not pre.empty else init_cap
            end_nav = float(sub["nav"].iloc[-1])
            tot_r = (end_nav / start_nav - 1.0) * 100.0 if start_nav > 0 else np.nan
            yrs = max((pd.Timestamp(sub["date"].iloc[-1]) - (pd.Timestamp(pre["date"].iloc[-1]) if not pre.empty else pd.Timestamp(sub["date"].iloc[0]))).days / 365.25, 1.0 / 12.0)
            cagr_w = ((end_nav / start_nav) ** (1.0 / yrs) - 1.0) * 100.0 if w_lbl.startswith(("SUB_", "CYCLE_")) and start_nav > 0 and end_nav > 0 else np.nan
            pk_w = sub["nav"].cummax().clip(lower=start_nav)
            mdd_w = float(((sub["nav"] - pk_w) / pk_w * 100.0).min())
            arm_rets[arm] = {"ret_pct": round(tot_r, 2), "cagr_pct": round(cagr_w, 2) if np.isfinite(cagr_w) else np.nan, "mdd_pct": round(mdd_w, 2)}

        if ref_arm not in arm_rets:
            continue
        b_sub = bench[(bench.index >= d0) & (bench.index <= d1)]
        b_pre = bench[bench.index < d0]
        b_ret = ((float(b_sub.iloc[-1]) / float(b_pre.iloc[-1] if not b_pre.empty else b_sub.iloc[0])) - 1.0) * 100.0 if not b_sub.empty else np.nan

        for arm, vals in arm_rets.items():
            e0_v = arm_rets[ref_arm]
            rows.append({
                "era": era_label,
                "capital_tier": capital_tier,
                "miss_policy": miss_policy,
                "cost_mult": float(cost_mult),
                "window": w_lbl,
                "arm": arm,
                "ret_pct": vals["ret_pct"],
                "cagr_pct": vals["cagr_pct"],
                "mdd_pct": vals["mdd_pct"],
                "diff_ret_vs_e0_pp": round(vals["ret_pct"] - e0_v["ret_pct"], 2),
                "diff_cagr_vs_e0_pp": round(vals["cagr_pct"] - e0_v["cagr_pct"], 2) if np.isfinite(vals["cagr_pct"]) and np.isfinite(e0_v["cagr_pct"]) else np.nan,
                "diff_mdd_vs_e0_pp": round(vals["mdd_pct"] - e0_v["mdd_pct"], 2),
                "bench_ret_pct": round(b_ret, 2) if np.isfinite(b_ret) else np.nan,
            })
    return pd.DataFrame(rows)


def compute_rolling_performance(
    era_label: str,
    capital_tier: str,
    miss_policy: str,
    nav_by_arm: Dict[str, pd.DataFrame],
    horizons: Sequence[int] = (252, 756),
) -> pd.DataFrame:
    """Rolling 1Y (252d) & 3Y (756d) CAGR/total-return distributions and paired Challenger - E0 differences."""
    e0 = nav_by_arm["E0"].sort_values("date").reset_index(drop=True)
    rows: List[Dict[str, Any]] = []
    for H in horizons:
        if len(e0) <= H:
            continue
        e0_r = (e0["nav"].to_numpy(float)[H:] / e0["nav"].to_numpy(float)[:-H] - 1.0) * 100.0
        for arm, ndf in nav_by_arm.items():
            n2 = ndf.sort_values("date").reset_index(drop=True)
            if len(n2) != len(e0):
                continue
            r_arr = (n2["nav"].to_numpy(float)[H:] / n2["nav"].to_numpy(float)[:-H] - 1.0) * 100.0
            diff = r_arr - e0_r
            rows.append({
                "era": era_label,
                "capital_tier": capital_tier,
                "miss_policy": miss_policy,
                "horizon_sessions": int(H),
                "horizon_label": "1Y_252D" if H == 252 else "3Y_756D",
                "arm": arm,
                "windows_n": int(len(r_arr)),
                "mean_ret_pct": round(float(np.mean(r_arr)), 2),
                "med_ret_pct": round(float(np.median(r_arr)), 2),
                "p10_ret_pct": round(float(np.percentile(r_arr, 10)), 2),
                "worst_ret_pct": round(float(np.min(r_arr)), 2),
                "pct_positive_windows": round(float((r_arr > 0).mean() * 100.0), 1),
                "paired_diff_mean_pp": round(float(np.mean(diff)), 2),
                "paired_diff_med_pp": round(float(np.median(diff)), 2),
                "paired_diff_p10_pp": round(float(np.percentile(diff, 10)), 2),
                "paired_diff_worst_pp": round(float(np.min(diff)), 2),
                "paired_pct_beat_e0": round(float((diff > 0).mean() * 100.0), 1),
            })
    return pd.DataFrame(rows)


def compute_exit_and_crowding_attribution(
    era_label: str,
    capital_tier: str,
    miss_policy: str,
    challenger_name: str,
    tr_e0: pd.DataFrame,
    tr_ch: pd.DataFrame,
) -> Dict[str, Any]:
    """Decompose E0 vs Challenger PnL into shared-entry exit divergence, missed E0 entries (crowding), & substitute entries."""
    e0 = tr_e0.copy()
    ch = tr_ch.copy()
    e0["key"] = e0["symbol"].astype(str) + "|" + e0["entry_date"].astype(str)
    ch["key"] = ch["symbol"].astype(str) + "|" + ch["entry_date"].astype(str)

    shared_keys = sorted(set(e0["key"]) & set(ch["key"]))
    missed_e0_keys = sorted(set(e0["key"]) - set(ch["key"]))
    sub_ch_keys = sorted(set(ch["key"]) - set(e0["key"]))

    e0_map = e0.set_index("key")
    ch_map = ch.set_index("key")
    e0_sh = e0_map.loc[shared_keys] if shared_keys else e0.iloc[0:0]
    ch_sh = ch_map.loc[shared_keys] if shared_keys else ch.iloc[0:0]
    d_sh = (ch_sh["net_pnl"].to_numpy(float) - e0_sh["net_pnl"].to_numpy(float)) if shared_keys else np.array([], dtype=float)
    d_ret_sh = (ch_sh["ret_pct"].to_numpy(float) - e0_sh["ret_pct"].to_numpy(float)) if shared_keys else np.array([], dtype=float)

    e0_losers_mask = (e0_sh["net_pnl"].to_numpy(float) < 0) if shared_keys else np.array([], dtype=bool)
    avoided_whipsaws_n = int(np.sum((d_sh > 0) & e0_losers_mask & (ch_sh["net_pnl"].to_numpy(float) > 0)))
    extra_losses_delayed_n = int(np.sum((d_sh < -1e-2) & (ch_sh["net_pnl"].to_numpy(float) < 0)))
    winners_retained_longer_n = int(np.sum((d_sh > 1e-2) & (ch_sh["net_pnl"].to_numpy(float) > 0) & (ch_sh["hold_days"].to_numpy(int) > e0_sh["hold_days"].to_numpy(int))))

    missed_df = e0_map.loc[missed_e0_keys] if missed_e0_keys else e0.iloc[0:0]
    sub_df = ch_map.loc[sub_ch_keys] if sub_ch_keys else ch.iloc[0:0]

    # Classify missed E0 entries into still-holding-same-symbol vs slot/cash crowded-out
    held_same_sym_missed = 0
    for _, mr in missed_df.iterrows():
        s = str(mr["symbol"])
        ed = str(mr["entry_date"])
        overlap_same = ch[(ch["symbol"] == s) & (ch["entry_date"] < ed) & (ch["exit_date"] >= ed)]
        if not overlap_same.empty:
            held_same_sym_missed += 1

    e0_reentries = int(sum(max(0, c - 1) for c in e0["symbol"].value_counts()))
    ch_reentries = int(sum(max(0, c - 1) for c in ch["symbol"].value_counts()))

    sh_delta_sum = float(d_sh.sum()) if len(d_sh) else 0.0
    missed_pnl_sum = float(missed_df["net_pnl"].sum()) if not missed_df.empty else 0.0
    sub_pnl_sum = float(sub_df["net_pnl"].sum()) if not sub_df.empty else 0.0
    tot_pos_diff = float(ch["net_pnl"].sum() - e0["net_pnl"].sum())

    return {
        "era": era_label,
        "capital_tier": capital_tier,
        "miss_policy": miss_policy,
        "challenger": challenger_name,
        "e0_positions_n": int(len(e0)),
        "ch_positions_n": int(len(ch)),
        "shared_entries_n": int(len(shared_keys)),
        "shared_same_exit_n": int(np.sum(np.abs(d_sh) <= 1.0)) if len(d_sh) else 0,
        "shared_improved_n": int(np.sum(d_sh > 1.0)) if len(d_sh) else 0,
        "shared_worsened_n": int(np.sum(d_sh < -1.0)) if len(d_sh) else 0,
        "shared_pct_worsened": round(float((d_sh < -1.0).mean() * 100.0), 2) if len(d_sh) else 0.0,
        "shared_delta_pnl_inr": round(sh_delta_sum, 2),
        "shared_delta_med_pnl_inr": round(float(np.median(d_sh)), 2) if len(d_sh) else 0.0,
        "shared_delta_med_ret_pp": round(float(np.median(d_ret_sh)), 2) if len(d_ret_sh) else 0.0,
        "avoided_whipsaws_n": avoided_whipsaws_n,
        "extra_losses_from_delayed_exits_n": extra_losses_delayed_n,
        "winners_retained_longer_n": winners_retained_longer_n,
        "missed_e0_entries_n": int(len(missed_df)),
        "missed_e0_held_same_sym_n": int(held_same_sym_missed),
        "missed_e0_slot_crowded_n": int(len(missed_df) - held_same_sym_missed),
        "missed_e0_entries_pnl_inr": round(missed_pnl_sum, 2),
        "missed_e0_winners_2x_n": int((missed_df["ret_pct"] >= 100.0).sum()) if not missed_df.empty else 0,
        "substitute_ch_entries_n": int(len(sub_df)),
        "substitute_ch_entries_pnl_inr": round(sub_pnl_sum, 2),
        "net_crowding_substitution_inr": round(sub_pnl_sum - missed_pnl_sum, 2),
        "total_pos_pnl_diff_inr": round(tot_pos_diff, 2),
        "e0_repeat_entries_n": e0_reentries,
        "ch_repeat_entries_n": ch_reentries,
    }


def compute_three_way_issuer_concentration(
    era_label: str,
    capital_tier: str,
    miss_policy: str,
    cost_mult: float,
    tr_by_arm: Dict[str, pd.DataFrame],
) -> pd.DataFrame:
    """Compute exact §6 & §11 (A) per-arm top, (B) common Champion top, and (C) incremental top exclusions."""
    iss_pnl: Dict[str, pd.Series] = {}
    for arm, tdf in tr_by_arm.items():
        iss_pnl[arm] = tdf.groupby("symbol")["net_pnl"].sum().sort_values(ascending=False)

    all_syms = sorted({s for ser in iss_pnl.values() for s in ser.index})
    e0_iss = iss_pnl["E0"].reindex(all_syms, fill_value=0.0)
    champ_top1 = list(iss_pnl["E0"].head(1).index)
    champ_top3 = list(iss_pnl["E0"].head(3).index)
    champ_top5 = list(iss_pnl["E0"].head(5).index)

    rows: List[Dict[str, Any]] = []
    for arm, ser in iss_pnl.items():
        arm_tot = float(ser.sum())
        arm_top1 = list(ser.head(1).index)
        arm_top3 = list(ser.head(3).index)
        arm_top5 = list(ser.head(5).index)
        a_ex1 = float(ser.drop(labels=arm_top1, errors="ignore").sum())
        a_ex3 = float(ser.drop(labels=arm_top3, errors="ignore").sum())
        a_ex5 = float(ser.drop(labels=arm_top5, errors="ignore").sum())

        arm_aligned = ser.reindex(all_syms, fill_value=0.0)
        b_ex1 = float(arm_aligned.drop(labels=champ_top1, errors="ignore").sum())
        b_ex3 = float(arm_aligned.drop(labels=champ_top3, errors="ignore").sum())
        b_ex5 = float(arm_aligned.drop(labels=champ_top5, errors="ignore").sum())

        b_e0_ex1 = float(e0_iss.drop(labels=champ_top1, errors="ignore").sum())
        b_e0_ex3 = float(e0_iss.drop(labels=champ_top3, errors="ignore").sum())
        b_e0_ex5 = float(e0_iss.drop(labels=champ_top5, errors="ignore").sum())

        incr = (arm_aligned - e0_iss).sort_values(ascending=False)
        incr_tot = float(incr.sum())
        incr_pos = incr[incr > 0]
        c_top1 = list(incr_pos.head(1).index)
        c_top3 = list(incr_pos.head(3).index)
        c_top5 = list(incr_pos.head(5).index)
        c_ex1 = float(incr.drop(labels=c_top1, errors="ignore").sum())
        c_ex3 = float(incr.drop(labels=c_top3, errors="ignore").sum())
        c_ex5 = float(incr.drop(labels=c_top5, errors="ignore").sum())

        rows.append({
            "era": era_label,
            "capital_tier": capital_tier,
            "miss_policy": miss_policy,
            "cost_mult": float(cost_mult),
            "arm": arm,
            "total_pos_pnl_inr": round(arm_tot, 2),
            "top1_issuer": arm_top1[0] if arm_top1 else "NONE",
            "top3_issuers": ",".join(arm_top3),
            "top3_share_pct": round(100.0 * float(ser.head(3).sum()) / arm_tot, 2) if arm_tot > 0 else np.nan,
            "A_sep_ex_top1_pnl_inr": round(a_ex1, 2),
            "A_sep_ex_top3_pnl_inr": round(a_ex3, 2),
            "A_sep_ex_top5_pnl_inr": round(a_ex5, 2),
            "B_common_champ_top3_issuers": ",".join(champ_top3),
            "B_ex_champ_top1_pnl_diff_inr": round(b_ex1 - b_e0_ex1, 2),
            "B_ex_champ_top3_pnl_diff_inr": round(b_ex3 - b_e0_ex3, 2),
            "B_ex_champ_top5_pnl_diff_inr": round(b_ex5 - b_e0_ex5, 2),
            "C_incr_top3_issuers": ",".join(c_top3),
            "C_total_incr_pnl_diff_inr": round(incr_tot, 2),
            "C_ex_incr_top1_pnl_diff_inr": round(c_ex1, 2),
            "C_ex_incr_top3_pnl_diff_inr": round(c_ex3, 2),
            "C_ex_incr_top5_pnl_diff_inr": round(c_ex5, 2),
        })
    return pd.DataFrame(rows)


def evaluate_stage3_decision_gates(
    summary_df: pd.DataFrame,
    conc_df: pd.DataFrame,
    e3_df: pd.DataFrame,
) -> pd.DataFrame:
    """Apply frozen §12 deployment-candidate criteria with strict explicit unit labels."""
    def _pick(arm: str, era: str, cap: str, pol: str, cm: float) -> Optional[pd.Series]:
        sub = summary_df[
            (summary_df["arm"] == arm)
            & (summary_df["era"] == era)
            & (summary_df["capital_tier"] == cap)
            & (summary_df["miss_policy"] == pol)
            & (np.isclose(summary_df["cost_mult"], cm))
        ]
        return sub.iloc[0] if not sub.empty else None

    def _conc(arm: str, era: str, cap: str, pol: str, cm: float) -> Optional[pd.Series]:
        sub = conc_df[
            (conc_df["arm"] == arm)
            & (conc_df["era"] == era)
            & (conc_df["capital_tier"] == cap)
            & (conc_df["miss_policy"] == pol)
            & (np.isclose(conc_df["cost_mult"], cm))
        ]
        return sub.iloc[0] if not sub.empty else None

    rows: List[Dict[str, Any]] = []
    for arm in ("E1", "E2"):
        e0_22_100 = _pick("E0", "2022_2026", "CAP_100K", "write_off", 1.0)
        ch_22_100 = _pick(arm, "2022_2026", "CAP_100K", "write_off", 1.0)
        e0_22_50 = _pick("E0", "2022_2026", "CAP_50K", "write_off", 1.0)
        ch_22_50 = _pick(arm, "2022_2026", "CAP_50K", "write_off", 1.0)
        e0_22_lc = _pick("E0", "2022_2026", "CAP_100K", "last_close", 1.0)
        ch_22_lc = _pick(arm, "2022_2026", "CAP_100K", "last_close", 1.0)
        e0_22_2x = _pick("E0", "2022_2026", "CAP_100K", "write_off", 2.0)
        ch_22_2x = _pick(arm, "2022_2026", "CAP_100K", "write_off", 2.0)
        e0_07_100 = _pick("E0", "HIST_2007_2021", "CAP_100K", "write_off", 1.0)
        ch_07_100 = _pick(arm, "HIST_2007_2021", "CAP_100K", "write_off", 1.0)

        c_22 = _conc(arm, "2022_2026", "CAP_100K", "write_off", 1.0)
        c_07 = _conc(arm, "HIST_2007_2021", "CAP_100K", "write_off", 1.0)

        d_cagr_22 = round(float(ch_22_100["cagr_pct"] - e0_22_100["cagr_pct"]), 2)
        # Note: mdd is negative (e.g. -29.34). Mag increase = |ch_mdd| - |e0_mdd|
        d_mdd_mag_22 = round(abs(float(ch_22_100["max_dd_pct"])) - abs(float(e0_22_100["max_dd_pct"])), 2)
        d_calmar_22 = round(float(ch_22_100["calmar_ratio"] - e0_22_100["calmar_ratio"]), 3)
        d_cagr_50 = round(float(ch_22_50["cagr_pct"] - e0_22_50["cagr_pct"]), 2)
        d_cagr_lc = round(float(ch_22_lc["cagr_pct"] - e0_22_lc["cagr_pct"]), 2)
        d_cagr_2x = round(float(ch_22_2x["cagr_pct"] - e0_22_2x["cagr_pct"]), 2)
        d_cagr_07 = round(float(ch_07_100["cagr_pct"] - e0_07_100["cagr_pct"]), 2)
        d_mdd_mag_07 = round(abs(float(ch_07_100["max_dd_pct"])) - abs(float(e0_07_100["max_dd_pct"])), 2)
        d_calmar_07 = round(float(ch_07_100["calmar_ratio"] - e0_07_100["calmar_ratio"]), 3)

        prim_22_pass = (d_cagr_22 >= 2.0) and (d_mdd_mag_22 <= 2.0) and (d_calmar_22 > 0.0)
        def_22_pass = (d_mdd_mag_22 <= -3.0) and (d_cagr_22 >= -1.0) and (d_calmar_22 > 0.0)
        cap50_ok = d_cagr_50 >= 0.0
        hist_ok = (d_cagr_07 > 0.0) and (d_calmar_07 > 0.0)
        slip2x_ok = d_cagr_2x >= 1.5
        pol_ok = d_cagr_lc >= 1.0
        conc_ok = (float(c_22["C_ex_incr_top3_pnl_diff_inr"]) > 0.0) and (float(c_07["C_ex_incr_top3_pnl_diff_inr"]) > 0.0)

        if (prim_22_pass or def_22_pass) and cap50_ok and hist_ok and slip2x_ok and pol_ok and conc_ok:
            cls_verdict = "ADVANCE TO PROSPECTIVE CHAMPION-CHALLENGER VALIDATION"
        elif (d_cagr_22 > 0.5 and d_cagr_07 > 0.5) and not ((prim_22_pass or def_22_pass) and conc_ok):
            cls_verdict = "INCONCLUSIVE"
        else:
            cls_verdict = "REJECTED"

        rows.append({
            "challenger": arm,
            "classification": cls_verdict,
            "primary_or_defensive_22_26_gate": bool(prim_22_pass or def_22_pass),
            "cagr_22_26_100k_diff_pp": d_cagr_22,
            "mdd_mag_22_26_100k_diff_pp": d_mdd_mag_22,
            "calmar_22_26_100k_diff": d_calmar_22,
            "cagr_22_26_50k_diff_pp": d_cagr_50,
            "cagr_22_26_100k_last_close_diff_pp": d_cagr_lc,
            "cagr_22_26_100k_slip2x_diff_pp": d_cagr_2x,
            "cagr_07_21_100k_diff_pp": d_cagr_07,
            "mdd_mag_07_21_100k_diff_pp": d_mdd_mag_07,
            "calmar_07_21_100k_diff": d_calmar_07,
            "ex_champ_top3_22_26_diff_inr": float(c_22["B_ex_champ_top3_pnl_diff_inr"]),
            "ex_incr_top3_22_26_diff_inr": float(c_22["C_ex_incr_top3_pnl_diff_inr"]),
            "ex_champ_top3_07_21_diff_inr": float(c_07["B_ex_champ_top3_pnl_diff_inr"]),
            "ex_incr_top3_07_21_diff_inr": float(c_07["C_ex_incr_top3_pnl_diff_inr"]),
            "notes": f"22-26 100K={d_cagr_22:+.2f}pp (MDD_mag={d_mdd_mag_22:+.2f}pp, Calmar={d_calmar_22:+.3f}); 07-21 100K={d_cagr_07:+.2f}pp",
        })

    # Record E3 conditional qualification verdict explicitly (NaN in portfolio-CAGR/rupee columns to prevent unit mixing; see e3_qualification.csv)
    e3_22 = e3_df[(e3_df["era"] == "2022_2026_100K") & (e3_df["miss_policy"] == "write_off")].iloc[0]
    e3_07 = e3_df[(e3_df["era"] == "HIST_2007_2021_100K") & (e3_df["miss_policy"] == "write_off")].iloc[0]
    rows.append({
        "challenger": "E3_ACCEL_REENTRY",
        "classification": "REJECTED",
        "primary_or_defensive_22_26_gate": False,
        "cagr_22_26_100k_diff_pp": np.nan,
        "mdd_mag_22_26_100k_diff_pp": np.nan,
        "calmar_22_26_100k_diff": np.nan,
        "cagr_22_26_50k_diff_pp": np.nan,
        "cagr_22_26_100k_last_close_diff_pp": np.nan,
        "cagr_22_26_100k_slip2x_diff_pp": np.nan,
        "cagr_07_21_100k_diff_pp": np.nan,
        "mdd_mag_07_21_100k_diff_pp": np.nan,
        "calmar_07_21_100k_diff": np.nan,
        "ex_champ_top3_22_26_diff_inr": np.nan,
        "ex_incr_top3_22_26_diff_inr": np.nan,
        "ex_champ_top3_07_21_diff_inr": np.nan,
        "ex_incr_top3_07_21_diff_inr": np.nan,
        "notes": (
            f"Closed in §7 paired E3 qualification (no portfolio run): "
            f"22-26 n={int(e3_22['obs_n'])}+{int(e3_22['censored_n'])}cens sym_d={e3_22['paired_delta_sym_mean_pct']:+.2f}% "
            f"(rankgated exTop3={e3_22['paired_delta_rankgated_ex_top3_pct']:+.2f}%); "
            f"07-21 n={int(e3_07['obs_n'])}+{int(e3_07['censored_n'])}cens sym_d={e3_07['paired_delta_sym_mean_pct']:+.2f}% "
            f"(sym exTop3={e3_07['paired_delta_sym_ex_top3_pct']:+.2f}%, rankgated exTop3={e3_07['paired_delta_rankgated_ex_top3_pct']:+.2f}%)"
        ),
    })
    return pd.DataFrame(rows)
