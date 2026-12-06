"""Phase 2 Lead-Time Quality & Breakout Conversion evaluator for Track 3 (L01 -> L00/L02).

Strictly decouples independent state timelines across exchange sessions [sig_sess+1 .. sig_sess+W]:
1. `brk_status_{W}d`: rolling 252d price breakout conversion (`conv_brk`, `lead_days_brk`) requiring
   exact exchange-session continuity and clean EQ/OHLC/verified-CA up to the first breakout bar.
2. `ref_status_{W}d`: fixed causal reference-level breakout (`conv_ref`, `lead_days_ref`) tracked
   independently against `prev_price_high_252` stored on the signal date.
3. `econ_status_{W}d` / `mae_win_status_{W}d` / `wait_status_{W}d`: full-window `[1..W]` integrity for
   economic return, full-window MAE, and paired early-entry vs waiting return (never overridden by an
   earlier breakout if an unverified CA, non-EQ transition, missing session, or right-censor follows).
4. `mae_pre_brk_status_{W}d`: pre-breakout downside validity matching `brk_status_{W}d` & `entry_ok`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple
import numpy as np
import pandas as pd

from research.eval_v2.horizons import _valid_ohlc_mask

DEFAULT_LT_WINDOWS: Tuple[int, ...] = (20, 40, 60, 126)


def compute_lead_time_quality_for_symbol(
    df_sym: pd.DataFrame,
    arm: str,
    signal_bars: Sequence[int],
    exchange_dates: Optional[Sequence[pd.Timestamp]] = None,
    windows: Sequence[int] = DEFAULT_LT_WINDOWS,
    slippage_pct: float = 0.002,
    ended_grace_days: int = 25,
) -> pd.DataFrame:
    """Evaluate exact exchange-session-continuous conversion, MAE, and premature-entry cost."""
    if df_sym.empty or len(signal_bars) == 0:
        return pd.DataFrame()
    if "symbol" in df_sym.columns and df_sym["symbol"].nunique(dropna=False) > 1:
        raise ValueError("compute_lead_time_quality_for_symbol requires single-symbol DataFrame")

    g_df = df_sym.sort_values("date").reset_index(drop=True)
    sym = str(g_df["symbol"].iloc[0]) if "symbol" in g_df.columns else "SYM"
    dates = pd.to_datetime(g_df["date"]).to_numpy()
    sess = g_df["sess_idx"].to_numpy(dtype=np.float64)
    opens = g_df["open"].to_numpy(dtype=np.float64)
    highs = g_df["high"].to_numpy(dtype=np.float64)
    lows = g_df["low"].to_numpy(dtype=np.float64)
    closes = g_df["close"].to_numpy(dtype=np.float64)
    prev_px_max = g_df["prev_price_high_252"].to_numpy(dtype=np.float64)
    series_eq = (
        (g_df["series"].astype(str) == "EQ").to_numpy(dtype=bool)
        if "series" in g_df.columns else np.ones(len(g_df), dtype=bool)
    )
    unver_ev = (
        g_df["unverified_ca_event"].to_numpy(dtype=bool)
        if "unverified_ca_event" in g_df.columns else np.zeros(len(g_df), dtype=bool)
    )
    valid_ohlc = _valid_ohlc_mask(opens, highs, lows, closes)

    n = len(g_df)
    sess_to_bar: Dict[int, int] = {}
    for idx_i, s_v in enumerate(sess):
        if np.isfinite(s_v):
            sess_to_bar[int(s_v)] = idx_i

    if exchange_dates is not None and len(exchange_dates) > 0:
        cal_dates = pd.to_datetime(list(exchange_dates))
        last_cal_g = len(cal_dates) - 1
        last_cal_dt = pd.Timestamp(cal_dates[-1])
    else:
        valid_s = sess[np.isfinite(sess)]
        last_cal_g = int(np.max(valid_s)) if len(valid_s) else -1
        last_cal_dt = pd.Timestamp(dates[-1])

    valid_s_all = sess[np.isfinite(sess)]
    sym_last_g = int(np.max(valid_s_all)) if len(valid_s_all) else -1
    sym_last_dt = pd.Timestamp(dates[-1])

    rows: List[Dict[str, Any]] = []
    for b_idx in signal_bars:
        i = int(b_idx)
        if i < 0 or i >= n or not np.isfinite(sess[i]):
            continue
        g_sig = int(sess[i])
        g_entry = g_sig + 1
        ref_lvl = float(prev_px_max[i])

        rec: Dict[str, Any] = {
            "arm": arm,
            "symbol": sym,
            "sig_bar": i,
            "signal_date": pd.Timestamp(dates[i]),
            "sess_idx": g_sig,
            "ref_price_high_252": ref_lvl,
            "dist_52w_high_pct": float(g_df["dist_52w_high_pct"].iloc[i]) if "dist_52w_high_pct" in g_df.columns else np.nan,
            "rs_pct_252": (
                float(g_df["rs_pct_252"].iloc[i])
                if "rs_pct_252" in g_df.columns and np.isfinite(g_df["rs_pct_252"].iloc[i]) else np.nan
            ),
        }

        entry_idx = sess_to_bar.get(g_entry)
        entry_ok = (
            entry_idx is not None
            and series_eq[entry_idx]
            and (not unver_ev[entry_idx])
            and valid_ohlc[entry_idx]
            and opens[entry_idx] > 0.0
        )
        entry_fill = float(opens[entry_idx] * (1.0 + slippage_pct)) if entry_ok else np.nan

        for W in windows:
            W = int(W)
            w_end_g = g_sig + W
            scan_end_g = min(w_end_g, last_cal_g)

            conv_brk = False
            brk_fail_reason: Optional[str] = None
            lead_brk = np.nan
            brk_wait_fill = np.nan
            brk_on_final_bar = False
            conv_brk_after_gap = False

            conv_ref = False
            ref_fail_reason: Optional[str] = None
            lead_ref = np.nan

            econ_fail_reason: Optional[str] = None
            min_low_to_brk = np.inf
            min_low_full_w = np.inf

            # Strictly walk every exchange session g in [g_sig+1 .. scan_end_g] (zero skipped gaps)
            for cur_g in range(g_sig + 1, scan_end_g + 1):
                bar = sess_to_bar.get(cur_g)
                step_fail: Optional[str] = None
                if bar is None:
                    if cur_g > sym_last_g:
                        gap_cal = (last_cal_dt - sym_last_dt).days
                        step_fail = "ENDED_DISAPPEARANCE" if gap_cal > ended_grace_days else "CENSORED_RIGHT"
                    else:
                        step_fail = "GAP_MISSING_SESSION"
                elif unver_ev[bar]:
                    step_fail = "CENSORED_UNVERIFIED_CA"
                elif not series_eq[bar]:
                    step_fail = "CENSORED_NON_EQ"
                elif not valid_ohlc[bar]:
                    step_fail = "CENSORED_INVALID_OHLC"

                if step_fail is not None:
                    if econ_fail_reason is None:
                        econ_fail_reason = step_fail
                    if (not conv_brk) and brk_fail_reason is None:
                        brk_fail_reason = step_fail
                    if (not conv_ref) and ref_fail_reason is None:
                        ref_fail_reason = step_fail
                    if step_fail == "GAP_MISSING_SESSION":
                        continue
                    # For non-gap hard breaks (CA/non-EQ/OHLC/disappearance), check if post-gap diagnostic applies
                    break

                # Bar is present and passes EQ, CA, OHLC continuity
                assert bar is not None
                if econ_fail_reason is None and lows[bar] < min_low_full_w:
                    min_low_full_w = lows[bar]

                if (not conv_brk) and brk_fail_reason is None:
                    if lows[bar] < min_low_to_brk:
                        min_low_to_brk = lows[bar]
                    if np.isfinite(prev_px_max[bar]) and closes[bar] > prev_px_max[bar]:
                        conv_brk = True
                        lead_brk = float(cur_g - g_sig)
                        if cur_g == w_end_g:
                            brk_on_final_bar = True
                        elif (cur_g + 1) <= scan_end_g:
                            wf_bar = sess_to_bar.get(cur_g + 1)
                            if (
                                wf_bar is not None
                                and series_eq[wf_bar]
                                and (not unver_ev[wf_bar])
                                and valid_ohlc[wf_bar]
                                and opens[wf_bar] > 0.0
                            ):
                                brk_wait_fill = float(opens[wf_bar] * (1.0 + slippage_pct))
                elif (not conv_brk) and brk_fail_reason == "GAP_MISSING_SESSION":
                    # Diagnostic audit only: record late breakout after gap without counting it as exact lead!
                    if np.isfinite(prev_px_max[bar]) and closes[bar] > prev_px_max[bar]:
                        conv_brk_after_gap = True

                if (not conv_ref) and ref_fail_reason is None:
                    if np.isfinite(ref_lvl) and closes[bar] > ref_lvl:
                        conv_ref = True
                        lead_ref = float(cur_g - g_sig)

            # Right censoring when requested window W extends beyond available exchange calendar
            if w_end_g > last_cal_g:
                if econ_fail_reason is None:
                    econ_fail_reason = "CENSORED_RIGHT"
                if (not conv_brk) and brk_fail_reason is None:
                    brk_fail_reason = "CENSORED_RIGHT"
                if (not conv_ref) and ref_fail_reason is None:
                    ref_fail_reason = "CENSORED_RIGHT"

            brk_status = "WINDOW_COMPLETE" if (conv_brk or brk_fail_reason is None) else brk_fail_reason
            ref_status = "WINDOW_COMPLETE" if (conv_ref or ref_fail_reason is None) else ref_fail_reason
            if econ_fail_reason is not None:
                econ_status = econ_fail_reason
            elif not entry_ok:
                econ_status = "CENSORED_INVALID_OHLC"
            else:
                econ_status = "WINDOW_COMPLETE"

            end_bar = sess_to_bar.get(w_end_g)
            exit_px = (
                float(closes[end_bar] * (1.0 - slippage_pct))
                if (econ_status == "WINDOW_COMPLETE" and end_bar is not None)
                else np.nan
            )

            # MAE separation: full-window MAE strictly requires full econ_status == WINDOW_COMPLETE;
            # pre-breakout MAE is valid whenever conversion path itself was continuous & entry was valid.
            mae_win_status = econ_status
            mae_window = (
                float(min_low_full_w / entry_fill - 1.0)
                if (mae_win_status == "WINDOW_COMPLETE" and entry_ok and np.isfinite(min_low_full_w))
                else np.nan
            )
            mae_pre_brk_status = brk_status if entry_ok else econ_status
            if mae_pre_brk_status == "WINDOW_COMPLETE":
                if conv_brk and np.isfinite(min_low_to_brk):
                    mae_to_brk = float(min_low_to_brk / entry_fill - 1.0)
                else:
                    mae_to_brk = mae_window
            else:
                mae_to_brk = np.nan

            # Economic return and paired L01 vs wait comparison strictly require econ_status == WINDOW_COMPLETE
            l01_ret = (
                float(exit_px / entry_fill - 1.0)
                if (econ_status == "WINDOW_COMPLETE" and np.isfinite(exit_px) and np.isfinite(entry_fill))
                else np.nan
            )
            if econ_status != "WINDOW_COMPLETE":
                wait_status = econ_status
                wait_ret = np.nan
            elif not conv_brk:
                wait_status = "WINDOW_COMPLETE"
                wait_ret = 0.0  # genuine non-converter remained uninvested in cash
            elif brk_on_final_bar:
                wait_status = "WAIT_NO_ENTRY_FINAL_BAR"
                wait_ret = 0.0  # breakout at final close of window W -> zero invested return inside [1..W]
            elif np.isfinite(brk_wait_fill) and np.isfinite(exit_px):
                wait_status = "WINDOW_COMPLETE"
                wait_ret = float(exit_px / brk_wait_fill - 1.0)
            else:
                wait_status = "WAIT_ENTRY_UNAVAILABLE"
                wait_ret = np.nan

            l01_minus_wait = (l01_ret - wait_ret) if (np.isfinite(l01_ret) and np.isfinite(wait_ret)) else np.nan

            rec[f"lt_status_{W}d"] = brk_status  # alias for rolling conversion denominator
            rec[f"brk_status_{W}d"] = brk_status
            rec[f"conv_brk_{W}d"] = bool(conv_brk) if brk_status == "WINDOW_COMPLETE" else np.nan
            rec[f"lead_days_brk_{W}d"] = lead_brk if (brk_status == "WINDOW_COMPLETE" and conv_brk) else np.nan
            rec[f"conv_brk_after_gap_{W}d"] = bool(conv_brk_after_gap)

            rec[f"ref_status_{W}d"] = ref_status
            rec[f"conv_ref_{W}d"] = bool(conv_ref) if ref_status == "WINDOW_COMPLETE" else np.nan
            rec[f"lead_days_ref_{W}d"] = lead_ref if (ref_status == "WINDOW_COMPLETE" and conv_ref) else np.nan

            rec[f"econ_status_{W}d"] = econ_status
            rec[f"mae_pre_brk_status_{W}d"] = mae_pre_brk_status
            rec[f"mae_win_status_{W}d"] = mae_win_status
            rec[f"wait_status_{W}d"] = wait_status
            rec[f"mae_to_brk_{W}d"] = mae_to_brk
            rec[f"mae_win_{W}d"] = mae_window
            rec[f"l01_entry_ret_{W}d"] = l01_ret
            rec[f"wait_brk_ret_{W}d"] = wait_ret
            rec[f"l01_minus_wait_{W}d"] = l01_minus_wait

        rows.append(rec)

    return pd.DataFrame(rows)


def summarize_lead_time_rows(
    lt_df: pd.DataFrame,
    windows: Sequence[int] = DEFAULT_LT_WINDOWS,
    tier_label: str = "ALL",
) -> pd.DataFrame:
    """Aggregate lead-time conversion, fixed-ref conversion, and full-window returns using explicit separate denominators."""
    if lt_df.empty:
        return pd.DataFrame()
    rows: List[Dict[str, Any]] = []
    for arm, grp in lt_df.groupby("arm"):
        n_sig = int(len(grp))
        n_iss = int(grp["symbol"].nunique())
        for W in windows:
            W = int(W)
            brk_st = grp[f"brk_status_{W}d"]
            ref_st = grp[f"ref_status_{W}d"]
            econ_st = grp[f"econ_status_{W}d"]
            mae_brk_st = grp[f"mae_pre_brk_status_{W}d"]

            vc_brk = brk_st.value_counts()
            wc_brk = grp[brk_st == "WINDOW_COMPLETE"]
            wc_brk_end = grp[brk_st.isin(["WINDOW_COMPLETE", "ENDED_DISAPPEARANCE"])]
            wc_ref = grp[ref_st == "WINDOW_COMPLETE"]
            wc_econ = grp[econ_st == "WINDOW_COMPLETE"]
            wc_mae_brk = grp[mae_brk_st == "WINDOW_COMPLETE"]

            conv_brk = wc_brk[wc_brk[f"conv_brk_{W}d"] == True]
            conv_brk_mae = wc_mae_brk[wc_mae_brk[f"conv_brk_{W}d"] == True]
            non_conv = wc_brk[wc_brk[f"conv_brk_{W}d"] == False]
            non_conv_econ = wc_econ[wc_econ[f"brk_status_{W}d"] == "WINDOW_COMPLETE"]
            non_conv_econ = non_conv_econ[non_conv_econ[f"conv_brk_{W}d"] == False]
            rep_nc = non_conv.groupby("symbol").size() if not non_conv.empty else pd.Series(dtype=int)

            rows.append({
                "tier": tier_label,
                "arm": arm,
                "window_d": W,
                "signals_total": n_sig,
                "unique_issuers": n_iss,
                "brk_complete_n": int(len(wc_brk)),
                "ref_complete_n": int(len(wc_ref)),
                "econ_complete_n": int(len(wc_econ)),
                "brk_gap_missing_n": int(vc_brk.get("GAP_MISSING_SESSION", 0)),
                "brk_censored_right_n": int(vc_brk.get("CENSORED_RIGHT", 0)),
                "brk_censored_non_eq_n": int(vc_brk.get("CENSORED_NON_EQ", 0)),
                "brk_censored_unver_ca_n": int(vc_brk.get("CENSORED_UNVERIFIED_CA", 0)),
                "brk_ended_disappearance_n": int(vc_brk.get("ENDED_DISAPPEARANCE", 0)),
                "econ_gap_missing_n": int((econ_st == "GAP_MISSING_SESSION").sum()),
                "econ_censored_unver_ca_n": int((econ_st == "CENSORED_UNVERIFIED_CA").sum()),
                "conv_brk_rate_wc_pct": round(float((wc_brk[f"conv_brk_{W}d"] == True).mean() * 100.0), 2) if len(wc_brk) else np.nan,
                "conv_brk_rate_incl_ended_pct": round(float((wc_brk_end[f"conv_brk_{W}d"] == True).fillna(False).mean() * 100.0), 2) if len(wc_brk_end) else np.nan,
                "non_conv_rate_wc_pct": round(float((wc_brk[f"conv_brk_{W}d"] == False).mean() * 100.0), 2) if len(wc_brk) else np.nan,
                "conv_ref_rate_wc_pct": round(float((wc_ref[f"conv_ref_{W}d"] == True).mean() * 100.0), 2) if len(wc_ref) else np.nan,
                "med_lead_days_brk": round(float(conv_brk[f"lead_days_brk_{W}d"].median()), 1) if len(conv_brk) else np.nan,
                "p25_lead_days_brk": round(float(conv_brk[f"lead_days_brk_{W}d"].quantile(0.25)), 1) if len(conv_brk) else np.nan,
                "p75_lead_days_brk": round(float(conv_brk[f"lead_days_brk_{W}d"].quantile(0.75)), 1) if len(conv_brk) else np.nan,
                "mean_non_conv_alerts_per_issuer": round(float(rep_nc.mean()), 2) if len(rep_nc) else 0.0,
                "mae_conv_to_brk_pct": round(float(conv_brk_mae[f"mae_to_brk_{W}d"].dropna().mean() * 100.0), 2) if len(conv_brk_mae) and conv_brk_mae[f"mae_to_brk_{W}d"].notna().any() else np.nan,
                "mae_non_conv_win_pct": round(float(non_conv_econ[f"mae_win_{W}d"].dropna().mean() * 100.0), 2) if len(non_conv_econ) and non_conv_econ[f"mae_win_{W}d"].notna().any() else np.nan,
                "l01_entry_ret_wc_pct": round(float(wc_econ[f"l01_entry_ret_{W}d"].dropna().mean() * 100.0), 3) if wc_econ[f"l01_entry_ret_{W}d"].notna().any() else np.nan,
                "wait_brk_ret_wc_pct": round(float(wc_econ[f"wait_brk_ret_{W}d"].dropna().mean() * 100.0), 3) if wc_econ[f"wait_brk_ret_{W}d"].notna().any() else np.nan,
                "l01_minus_wait_wc_pp": round(float(wc_econ[f"l01_minus_wait_{W}d"].dropna().mean() * 100.0), 3) if wc_econ[f"l01_minus_wait_{W}d"].notna().any() else np.nan,
            })
    return pd.DataFrame(rows)
