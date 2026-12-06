"""Core reusable analytical engines for Stage 2 Champion Improvement Research (`champion_stage2_2026_12`).

Sections covered cleanly without mutating `src/`, `scripts/`, or `research/eval_v2/`:
- §4 Stage 1 Evidence Corrections (Blocker split B5A/B5B/P0, in-horizon capture, exchange-session exit observability, daily eligibility trace)
- §5 Track A Static RS252 & Alternative Momentum Robustness (`R0`, `R1`, `R2` on `A1` Broad EQ > SMA200 and `A2` TM Native Eligible)
- §6 Track B Isolated Exit Hysteresis (`E0`, `E1`, `E2`) & Accelerated Re-Entry Screen
- §7 Track C Vacant-Slot & Bull Cash Weekly Redeployment Diagnostic
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
import pandas as pd

from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.execution import is_locked_down, is_locked_up
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from nse_quant_lab.price_basis import (
    adjustment_factor,
    apply_share_action,
    execution_bar,
    nominal_price,
    previous_close,
)
from nse_quant_lab.strategies.trend_momentum_pit import (
    ENTRY_EMA_BUFFER,
    MIN_ADT,
    MIN_HISTORY,
    MIN_PRICE,
)
from research.eval_v2.inference import dependence_aware_inference
from research.eval_v2.multibagger import evaluate_episode_capture_v2

CORRECTED_BUCKET_ORDER: Tuple[str, ...] = (
    "P1_IN_HORIZON_2X_REALIZED_OR_MTM",
    "P1A_IN_HORIZON_2X_PEAK_ONLY",
    "P2_EXITED_EARLY_OR_IN_HORIZON_NON_2X",
    "P3_STOPPED_OUT_LOSS_OR_FLAT",
    "P0_FILLED_AT_TARGET_OPEN",
    "B1_EXEC_GAP_OR_CIRCUIT_SKIP",
    "B2_EXEC_UNAFFORDABLE_PRICE",
    "B3_PORTFOLIO_SLOTS_FULL",
    "B4_CASH_EXHAUSTED_OR_SUBMIN",
    "B5A_TOP15_NEW_CROWDED_OUT",
    "B5B_NEVER_TOP15_ANY",
    "B6_TECHNICAL_FILTER_FAIL",
    "B7_UNIVERSE_LIQ_PRICE_HIST_FAIL",
    "B8_REGIME_BEAR_BLOCKED",
    "B9_CADENCE_NO_SCHEDULED_DATE",
    "B10_UNRESOLVED_ATTRIBUTION",
)


def _ca_peak_and_terminal_in_window(
    sym: str,
    en_dt: pd.Timestamp,
    trade_end_dt: Optional[pd.Timestamp],
    h_end_dt: Optional[pd.Timestamp],
    entry_fill: float,
    universe_raw: Dict[str, pd.DataFrame],
) -> Tuple[float, float, str]:
    """Compute corporate-action-consistent peak & endpoint return strictly inside [en_dt, h_end_dt].

    `entry_fill` is in `trade_end_dt` (exit date or end-of-panel date) share units, so dividing
    continuous `df["close"]` by `factor(trade_end_dt)` maps every bar onto the exact `entry_fill` basis.
    """
    df = universe_raw.get(sym)
    if df is None or df.empty or entry_fill <= 0:
        return np.nan, np.nan, "UNRESOLVED_NO_BARS"
    sub_trade = df[df["date"] >= en_dt]
    if trade_end_dt is not None and pd.notna(trade_end_dt):
        sub_trade = sub_trade[sub_trade["date"] <= trade_end_dt]
    if sub_trade.empty:
        return np.nan, np.nan, "UNRESOLVED_EMPTY_HOLD"

    ref_factor = adjustment_factor(sub_trade.iloc[-1])
    if h_end_dt is not None and pd.notna(h_end_dt):
        win_end = min(pd.Timestamp(trade_end_dt), pd.Timestamp(h_end_dt)) if (trade_end_dt is not None and pd.notna(trade_end_dt)) else pd.Timestamp(h_end_dt)
        sub_h = sub_trade[sub_trade["date"] <= win_end]
        if sub_h.empty:
            return np.nan, np.nan, "UNRESOLVED_BEFORE_HORIZON"
        eff_h = sub_h["close"].to_numpy(float) / ref_factor
        pk_mult = float(np.nanmax(eff_h) / entry_fill)
        if trade_end_dt is not None and pd.notna(trade_end_dt) and pd.Timestamp(trade_end_dt) <= pd.Timestamp(h_end_dt):
            term_ret = np.nan
            status = "EXITED_BEFORE_OR_AT_HORIZON"
        else:
            # Check exact bar at h_end_dt
            if (df["date"] == pd.Timestamp(h_end_dt)).any():
                c_h = float(df.loc[df["date"] == pd.Timestamp(h_end_dt), "close"].iloc[-1]) / ref_factor
                term_ret = (c_h / entry_fill - 1.0) * 100.0
                status = "MTM_HELD_AT_HORIZON_END"
            elif pd.Timestamp(h_end_dt) > df["date"].max():
                term_ret = np.nan
                status = "RIGHT_CENSORED_OR_ENDED"
            else:
                term_ret = (float(eff_h[-1]) / entry_fill - 1.0) * 100.0
                status = "MTM_PRIOR_BAR_AT_HORIZON"
        return pk_mult, term_ret, status

    eff_all = sub_trade["close"].to_numpy(float) / ref_factor
    return float(np.nanmax(eff_all) / entry_fill), np.nan, "UNRESOLVED_HORIZON_DATE"


def build_corrected_stage1_episode_attribution(
    gt_episodes: pd.DataFrame,
    cand_df: pd.DataFrame,
    dec_df: pd.DataFrame,
    trades_df: pd.DataFrame,
    open_positions_end: Dict[str, Any],
    universe_raw: Dict[str, pd.DataFrame],
    date_to_sess: Dict[pd.Timestamp, int],
    pre_base_grace_sessions: int = 21,
) -> pd.DataFrame:
    """Section 4A/4B corrected episode attribution: separates B5A/B5B/P0 and horizon-bounded capture."""
    if gt_episodes.empty:
        return pd.DataFrame()

    dec_map = dec_df.copy()
    dec_map["decision_date"] = pd.to_datetime(dec_map["decision_date"])
    if "sess_idx" not in dec_map.columns:
        dec_map["sess_idx"] = dec_map["decision_date"].map(date_to_sess)
    sched_dec = dec_map[dec_map["is_catchup"] == False].sort_values("decision_date")

    cand = cand_df.copy()
    cand["decision_date"] = pd.to_datetime(cand["decision_date"])
    if "exec_date" in cand.columns:
        cand["exec_date"] = pd.to_datetime(cand["exec_date"])
    cand["sess_idx"] = cand["decision_date"].map(date_to_sess)

    tr_by_sym: Dict[str, List[Dict[str, Any]]] = {}
    if not trades_df.empty:
        t2 = trades_df.copy()
        t2["entry_dt"] = pd.to_datetime(t2["entry_date"])
        t2["exit_dt"] = pd.to_datetime(t2["exit_date"])
        for r in t2.to_dict("records"):
            tr_by_sym.setdefault(str(r["symbol"]), []).append(r)

    eval_min_sess = int(min(date_to_sess.values())) if date_to_sess else 0
    rows: List[Dict[str, Any]] = []
    for ep in gt_episodes.itertuples(index=False):
        sym = str(ep.symbol)
        b_sess = int(ep.base_sess)
        t_sess = int(ep.first_target_sess) if pd.notna(ep.first_target_sess) else None
        h_sess = int(ep.horizon_end_sess)
        b_dt = pd.Timestamp(ep.base_date)
        h_dt = pd.Timestamp(ep.horizon_end_date) if hasattr(ep, "horizon_end_date") and pd.notna(ep.horizon_end_date) else pd.NaT

        win_lo = max(eval_min_sess, b_sess - pre_base_grace_sessions)
        win_hi = t_sess if t_sess is not None else h_sess

        s_in = sched_dec[(sched_dec["sess_idx"] >= win_lo) & (sched_dec["sess_idx"] < win_hi)]
        has_sched = not s_in.empty
        has_bull_sched = bool((~s_in["is_bear"]).any()) if has_sched else False
        c_sym = cand[cand["symbol"] == sym].copy()
        c_win = c_sym[(c_sym["sess_idx"] >= win_lo) & (c_sym["sess_idx"] < win_hi)].sort_values("sess_idx") if not c_sym.empty else pd.DataFrame()

        # Collect pre-target positions (en_s < win_hi) AND target-open positions (en_s == t_sess decided on t_sess-1)
        pre_pos: List[Dict[str, Any]] = []
        at_tgt_pos: List[Dict[str, Any]] = []
        for tr in tr_by_sym.get(sym, []):
            en_dt, ex_dt = pd.Timestamp(tr["entry_dt"]), pd.Timestamp(tr["exit_dt"])
            en_s, ex_s = date_to_sess.get(en_dt), date_to_sess.get(ex_dt)
            if en_s is None or ex_s is None or ex_s < win_lo:
                continue
            pk_h, term_ret, term_st = _ca_peak_and_terminal_in_window(
                sym, en_dt, ex_dt, h_dt, float(tr["entry_fill_price"]), universe_raw
            )
            full_ret = (float(tr["exit_fill_price"]) / float(tr["entry_fill_price"]) - 1.0) * 100.0 if float(tr["entry_fill_price"]) > 0 else np.nan
            ep_end_ret = full_ret if term_st == "EXITED_BEFORE_OR_AT_HORIZON" else term_ret
            rec = {
                "entry_date": en_dt, "exit_date": ex_dt, "exit_sess": ex_s,
                "full_ret_pct": full_ret, "ep_terminal_ret_pct": ep_end_ret,
                "ep_terminal_status": term_st, "in_horizon_peak_mult": pk_h,
                "exited_beyond_horizon": bool(ex_s > h_sess),
                "net_pnl": float(tr["net_pnl"]),
            }
            if en_s < win_hi:
                pre_pos.append(rec)
            elif t_sess is not None and en_s == t_sess:
                at_tgt_pos.append(rec)

        if sym in open_positions_end:
            op = open_positions_end[sym]
            en_dt = pd.Timestamp(op["entry_date"])
            en_s = date_to_sess.get(en_dt)
            if en_s is not None:
                df_s = universe_raw.get(sym)
                last_dt = pd.Timestamp(df_s["date"].max()) if (df_s is not None and not df_s.empty) else pd.NaT
                last_px = nominal_price(df_s.iloc[-1]) if (df_s is not None and not df_s.empty) else float(op["entry_fill_price"])
                pk_h, term_ret, term_st = _ca_peak_and_terminal_in_window(
                    sym, en_dt, last_dt, h_dt, float(op["entry_fill_price"]), universe_raw
                )
                full_ret = (last_px / float(op["entry_fill_price"]) - 1.0) * 100.0 if float(op["entry_fill_price"]) > 0 else np.nan
                rec = {
                    "entry_date": en_dt, "exit_date": pd.NaT, "exit_sess": None,
                    "full_ret_pct": full_ret, "ep_terminal_ret_pct": term_ret,
                    "ep_terminal_status": term_st, "in_horizon_peak_mult": pk_h,
                    "exited_beyond_horizon": bool(pd.notna(h_dt) and pd.notna(last_dt) and last_dt > h_dt),
                    "net_pnl": (last_px - float(op["entry_fill_price"])) * int(op["shares"]),
                }
                if en_s < win_hi:
                    pre_pos.append(rec)
                elif t_sess is not None and en_s == t_sess:
                    at_tgt_pos.append(rec)

        c_new_elig = c_win[c_win["new_elig"] == True] if not c_win.empty else pd.DataFrame()
        ever_new_elig = not c_new_elig.empty
        ever_top15_overall = bool((c_new_elig["tm_rank_overall"] <= 15).any()) if ever_new_elig else False
        ever_top15_new = bool((c_new_elig["tm_rank_new"] <= 15).any()) if ever_new_elig else False
        best_rank_overall = float(c_new_elig["tm_rank_overall"].min()) if ever_new_elig else np.nan
        best_rank_new = float(c_new_elig["tm_rank_new"].min()) if ever_new_elig else np.nan
        statuses = set(c_win["replay_status"].astype(str)) if not c_win.empty else set()

        participated_pre = len(pre_pos) > 0
        chosen = pre_pos if participated_pre else at_tgt_pos
        best_ep_term_ret = max((p["ep_terminal_ret_pct"] for p in chosen if pd.notna(p["ep_terminal_ret_pct"])), default=np.nan)
        best_in_h_pk = max((p["in_horizon_peak_mult"] for p in chosen if pd.notna(p["in_horizon_peak_mult"])), default=np.nan)
        best_full_ret = max((p["full_ret_pct"] for p in chosen if pd.notna(p["full_ret_pct"])), default=np.nan)
        any_beyond_h = any(p["exited_beyond_horizon"] for p in chosen)

        if participated_pre:
            if pd.notna(best_ep_term_ret) and best_ep_term_ret >= 100.0:
                bkt = "P1_IN_HORIZON_2X_REALIZED_OR_MTM"
            elif pd.notna(best_in_h_pk) and best_in_h_pk >= 2.0:
                bkt = "P1A_IN_HORIZON_2X_PEAK_ONLY"
            elif pd.notna(best_full_ret) and best_full_ret > 0.0:
                bkt = "P2_EXITED_EARLY_OR_IN_HORIZON_NON_2X"
            else:
                bkt = "P3_STOPPED_OUT_LOSS_OR_FLAT"
        elif len(at_tgt_pos) > 0:
            bkt = "P0_FILLED_AT_TARGET_OPEN"
        elif "SKIPPED_GAP_LIMIT_EXCEEDED" in statuses or "SKIPPED_UPPER_CIRCUIT" in statuses:
            bkt = "B1_EXEC_GAP_OR_CIRCUIT_SKIP"
        elif "SKIPPED_UNAFFORDABLE_PRICE" in statuses:
            bkt = "B2_EXEC_UNAFFORDABLE_PRICE"
        elif "BLOCKED_SLOTS_FULL" in statuses:
            bkt = "B3_PORTFOLIO_SLOTS_FULL"
        elif "BLOCKED_CASH_EXHAUSTED" in statuses or "SKIPPED_SUBMIN_OR_CASH" in statuses:
            bkt = "B4_CASH_EXHAUSTED_OR_SUBMIN"
        elif ever_top15_new and not ever_top15_overall:
            bkt = "B5A_TOP15_NEW_CROWDED_OUT"
        elif ever_new_elig:
            bkt = "B5B_NEVER_TOP15_ANY"
        elif not has_sched:
            bkt = "B9_CADENCE_NO_SCHEDULED_DATE"
        elif not has_bull_sched:
            bkt = "B8_REGIME_BEAR_BLOCKED"
        else:
            c_bull = c_win[c_win["is_bear"] == False] if not c_win.empty else pd.DataFrame()
            liq_ok_bull = c_bull[c_bull["fail_liq_sub"].astype(str) == ""] if not c_bull.empty else pd.DataFrame()
            if not liq_ok_bull.empty:
                bkt = "B6_TECHNICAL_FILTER_FAIL"
            elif not c_bull.empty:
                bkt = "B7_UNIVERSE_LIQ_PRICE_HIST_FAIL"
            else:
                bkt = "B10_UNRESOLVED_ATTRIBUTION"

        rows.append({
            "episode_id": str(ep.episode_id),
            "symbol": sym,
            "base_sess": b_sess,
            "base_date": b_dt,
            "first_target_sess": t_sess if t_sess is not None else np.nan,
            "horizon_end_sess": h_sess,
            "horizon_end_date": h_dt,
            "participated_pre_target": participated_pre,
            "filled_at_target_open": len(at_tgt_pos) > 0 and not participated_pre,
            "corrected_bucket": bkt,
            "ever_top15_overall": ever_top15_overall,
            "ever_top15_new": ever_top15_new,
            "best_rank_overall": best_rank_overall,
            "best_rank_new": best_rank_new,
            "in_horizon_peak_mult": round(best_in_h_pk, 4) if pd.notna(best_in_h_pk) else np.nan,
            "ep_terminal_ret_pct": round(best_ep_term_ret, 2) if pd.notna(best_ep_term_ret) else np.nan,
            "ep_terminal_status": chosen[0]["ep_terminal_status"] if chosen else "",
            "full_trade_ret_pct": round(best_full_ret, 2) if pd.notna(best_full_ret) else np.nan,
            "exited_beyond_horizon": any_beyond_h,
            "replay_entry_date": chosen[0]["entry_date"] if chosen else pd.NaT,
            "replay_exit_date": chosen[0]["exit_date"] if chosen else pd.NaT,
            "all_replay_statuses": "|".join(sorted(statuses)),
        })
    return pd.DataFrame(rows)


def build_exchange_exit_observability(
    trades_df: pd.DataFrame,
    open_positions_end: Dict[str, Any],
    universe_raw: Dict[str, pd.DataFrame],
    exchange_dates: np.ndarray,
    horizons: Sequence[int] = (20, 60, 126, 252),
    gt_2x_symbols: Optional[Set[str]] = None,
) -> pd.DataFrame:
    """Section 4C exchange-session forward observability after every closed exit + open re-entry."""
    if trades_df.empty:
        return pd.DataFrame()
    ex_arr = np.sort(np.unique(pd.to_datetime(exchange_dates).to_numpy()))
    t_sorted = trades_df.copy()
    t_sorted["entry_dt"] = pd.to_datetime(t_sorted["entry_date"])
    t_sorted["exit_dt"] = pd.to_datetime(t_sorted["exit_date"])
    t_sorted = t_sorted.sort_values(["symbol", "entry_dt"]).reset_index(drop=True)

    # Next entry date per symbol combining closed future trades + still-open positions
    reentry_info: Dict[int, Tuple[Optional[pd.Timestamp], bool]] = {}
    for sym, grp in t_sorted.groupby("symbol", sort=False):
        idxs = grp.index.tolist()
        op_dt = pd.Timestamp(open_positions_end[sym]["entry_date"]) if sym in open_positions_end else None
        for pos_i, row_i in enumerate(idxs):
            if pos_i + 1 < len(idxs):
                reentry_info[row_i] = (pd.Timestamp(t_sorted.loc[idxs[pos_i + 1], "entry_dt"]), False)
            elif op_dt is not None and op_dt > pd.Timestamp(t_sorted.loc[row_i, "exit_dt"]):
                reentry_info[row_i] = (op_dt, True)
            else:
                reentry_info[row_i] = (None, False)

    rows: List[Dict[str, Any]] = []
    for row_i, tr in t_sorted.iterrows():
        sym = str(tr["symbol"])
        ex_dt = pd.Timestamp(tr["exit_dt"])
        ex_idx = int(np.searchsorted(ex_arr, np.datetime64(ex_dt)))
        df_s = universe_raw.get(sym)
        is_ended_exit = "DATA_ENDED" in str(tr.get("exit_reason", ""))
        raw_exit = float(tr["exit_fill_price"])

        rec: Dict[str, Any] = {
            "symbol": sym,
            "is_gt_2x_issuer_hindsight": (sym in gt_2x_symbols) if gt_2x_symbols is not None else False,
            "entry_date": pd.Timestamp(tr["entry_dt"]),
            "exit_date": ex_dt,
            "hold_days": int(tr.get("hold_days", (ex_dt - pd.Timestamp(tr["entry_dt"])).days)),
            "exit_reason": str(tr["exit_reason"]),
            "net_pnl": float(tr["net_pnl"]),
            "trade_ret_pct": round((raw_exit / float(tr["entry_fill_price"]) - 1.0) * 100.0, 2) if float(tr["entry_fill_price"]) > 0 else np.nan,
        }
        re_dt, is_open_re = reentry_info.get(row_i, (None, False))
        rec["reentered_any"] = re_dt is not None
        rec["reentered_within_252ex"] = bool(
            re_dt is not None and (int(np.searchsorted(ex_arr, np.datetime64(re_dt))) - ex_idx <= 252)
        )
        rec["reentry_is_open_at_end"] = is_open_re
        rec["reentry_date"] = re_dt if re_dt is not None else pd.NaT

        if df_s is not None and not df_s.empty:
            ex_row = df_s[df_s["date"] == ex_dt]
            max_sym_dt = pd.Timestamp(df_s["date"].max())
            if not ex_row.empty and raw_exit > 0:
                base_adj = raw_exit * adjustment_factor(ex_row.iloc[0])
            else:
                base_adj = np.nan
            s_dates = df_s["date"].to_numpy()
            s_close = df_s["close"].to_numpy(float)
        else:
            max_sym_dt, base_adj, s_dates, s_close = pd.NaT, np.nan, np.array([]), np.array([])

        for H in horizons:
            if is_ended_exit or pd.isna(base_adj) or df_s is None or df_s.empty:
                st = "ENDED_SYMBOL_NO_FUTURE_BARS"
                ret_h = np.nan
                hit15 = hit20 = np.nan
            elif ex_idx + H >= len(ex_arr):
                st = "RIGHT_CENSORED_NEAR_END"
                ret_h = np.nan
                hit15 = hit20 = np.nan
            else:
                tgt_dt = pd.Timestamp(ex_arr[ex_idx + H])
                if max_sym_dt < tgt_dt:
                    st = "ENDED_SYMBOL_NO_FUTURE_BARS"
                    ret_h = np.nan
                    hit15 = hit20 = np.nan
                else:
                    # Check post-exit slice (ex_dt, tgt_dt]
                    m_win = (s_dates > np.datetime64(ex_dt)) & (s_dates <= np.datetime64(tgt_dt))
                    c_win = s_close[m_win]
                    end_match = s_dates == np.datetime64(tgt_dt)
                    if end_match.any() and len(c_win) > 0:
                        c_end = float(s_close[end_match][0])
                        ret_h = round((c_end / base_adj - 1.0) * 100.0, 2)
                        mx_m = float(np.nanmax(c_win) / base_adj)
                        hit15 = float(mx_m >= 1.50)
                        hit20 = float(mx_m >= 2.00)
                        st = "OBS_COMPLETE"
                    else:
                        st = "MISSING_BAR_AT_ENDPOINT"
                        ret_h = np.nan
                        hit15 = hit20 = np.nan

            # Also track positive first-passage observed even inside censored windows
            if not is_ended_exit and pd.notna(base_adj) and len(s_dates) > 0 and (ex_idx + H < len(ex_arr)):
                upper_dt = pd.Timestamp(ex_arr[min(ex_idx + H, len(ex_arr) - 1)])
                c_part = s_close[(s_dates > np.datetime64(ex_dt)) & (s_dates <= np.datetime64(upper_dt))]
                if len(c_part) > 0:
                    mx_p = float(np.nanmax(c_part) / base_adj)
                    if pd.isna(hit15) and mx_p >= 1.50:
                        hit15 = 1.0
                    if pd.isna(hit20) and mx_p >= 2.00:
                        hit20 = 1.0

            rec[f"status_{H}d"] = st
            rec[f"ret_obs_{H}d_pct"] = ret_h
            rec[f"touch_1_5x_{H}d"] = hit15
            rec[f"touch_2_0x_{H}d"] = hit20
        rows.append(rec)
    return pd.DataFrame(rows)


def _apply_nonoverlap_dedup(picks_df: pd.DataFrame, horizon_d: int) -> pd.DataFrame:
    """Select strictly non-overlapping picks per symbol spaced >= `horizon_d` exchange sessions apart."""
    if picks_df.empty:
        return picks_df
    p = picks_df.sort_values(["date", "symbol"]).copy()
    keep_idx: List[Any] = []
    last_s: Dict[str, int] = {}
    for idx, r in p.iterrows():
        sym = str(r["symbol"])
        s_i = int(r["sess_idx"]) if pd.notna(r.get("sess_idx")) else -10**9
        if s_i - last_s.get(sym, -10**9) >= int(horizon_d):
            keep_idx.append(idx)
            last_s[sym] = s_i
    return p.loc[keep_idx].copy()


def _skewness(arr: np.ndarray) -> float:
    a = arr[np.isfinite(arr)]
    if len(a) < 3:
        return np.nan
    s = float(np.std(a, ddof=1))
    if s <= 0:
        return 0.0
    m = float(np.mean(a))
    return float(np.mean(((a - m) / s) ** 3))


def evaluate_track_a_universe_suite(
    pool_df: pd.DataFrame,
    outcomes_df: pd.DataFrame,
    universe_label: str,
    budgets: Sequence[int] = (5, 10, 15),
    horizons: Sequence[int] = (20, 60, 126, 252, 504),
    gt_episodes: Optional[pd.DataFrame] = None,
) -> Dict[str, pd.DataFrame]:
    """Section 5 fair comparison across R0, R1, R2 for TOP K=5,10,15 on ALL_ELIGIBLE vs COMMON_VALID_SCORE."""
    if pool_df.empty or outcomes_df.empty:
        return {"summary_df": pd.DataFrame(), "dedup_df": pd.DataFrame(), "capture_df": pd.DataFrame()}

    base = pool_df.copy()
    base["date"] = pd.to_datetime(base["date"])
    out = outcomes_df.copy()
    out["date"] = pd.to_datetime(out["date"])
    drop_cols = [c for c in base.columns if c in out.columns and c not in ("symbol", "date")]
    merged_base = base.merge(out.drop(columns=drop_cols), on=["symbol", "date"], how="left")
    merged_base["exec_ok"] = merged_base["exec_ok"].fillna(False).astype(bool)

    score_cols = {"R0": "r0_score", "R1": "r1_score", "R2": "r2_score"}
    sum_rows: List[Dict[str, Any]] = []
    ded_rows: List[Dict[str, Any]] = []
    cap_parts: List[pd.DataFrame] = []

    all_common_mask = base["r0_score"].notna() & base["r1_score"].notna() & base["r2_score"].notna()
    cohorts = [("ALL_ELIGIBLE", merged_base), ("COMMON_VALID_SCORE", merged_base.loc[all_common_mask.values].copy())]

    for coh_lbl, cdf in cohorts:
        if cdf.empty:
            continue
        # Count dates with >= 1 valid row; enforce equal dates across R0/R1/R2 per budget
        for K in budgets:
            picks_by_score: Dict[str, pd.DataFrame] = {}
            trynext_by_score: Dict[str, pd.DataFrame] = {}
            date_sets: List[Set[pd.Timestamp]] = []

            for sc_name, sc_col in score_cols.items():
                valid_sc = cdf[cdf[sc_col].notna()].copy()
                if valid_sc.empty:
                    date_sets.append(set())
                    continue
                valid_sc = valid_sc.sort_values(["date", sc_col, "adt50m", "symbol"], ascending=[True, False, False, True])
                intended = valid_sc.groupby("date", sort=False).head(int(K)).copy()
                intended["selector"] = sc_name
                picks_by_score[sc_name] = intended
                tn = valid_sc[valid_sc["exec_ok"] == True].groupby("date", sort=False).head(int(K)).copy()
                trynext_by_score[sc_name] = tn
                date_sets.append(set(intended["date"].unique()))

            common_dts = set.intersection(*date_sets) if date_sets else set()
            if not common_dts:
                continue

            for sc_name in score_cols:
                pk = picks_by_score.get(sc_name, pd.DataFrame())
                pk = pk[pk["date"].isin(common_dts)].copy()
                tn = trynext_by_score.get(sc_name, pd.DataFrame())
                tn = tn[tn["date"].isin(common_dts)].copy() if not tn.empty else tn

                n_dates = int(len(common_dts))
                intended_n = int(len(pk))
                budget_total = int(n_dates * K)
                empty_budget_slots = max(0, budget_total - intended_n)
                exec_arr = pk["exec_ok"].to_numpy(dtype=bool)
                filled = pk.loc[exec_arr].copy()
                filled_n = int(len(filled))
                failed_n = int((~exec_arr).sum())

                if gt_episodes is not None and not gt_episodes.empty and not filled.empty and int(K) >= 5:
                    f_ep = filled.copy()
                    f_ep["strategy"] = f"{universe_label}|{coh_lbl}|K{K}|{sc_name}"
                    if "ret_mature_252d" in f_ep.columns:
                        cap_h = evaluate_episode_capture_v2(gt_episodes, f_ep, strategy_col="strategy", horizon=252)
                        if not cap_h.empty:
                            cap_h["universe"] = universe_label
                            cap_h["cohort"] = coh_lbl
                            cap_h["budget_k"] = K
                            cap_h["score"] = sc_name
                            cap_parts.append(cap_h)

                for H in horizons:
                    wo_col = f"ret_write_off_{H}d"
                    mat_col = f"ret_mature_{H}d"
                    if wo_col not in pk.columns:
                        continue
                    f_vals = pd.to_numeric(filled[wo_col], errors="coerce") if not filled.empty else pd.Series(dtype=float)
                    obs_mask = f_vals.notna()
                    f_obs = filled.loc[obs_mask].copy() if not filled.empty else pd.DataFrame()
                    arr = f_vals.dropna().to_numpy(float) * 100.0
                    unobs_filled_n = int((exec_arr.sum()) - len(arr))
                    tn_arr = pd.to_numeric(tn[wo_col], errors="coerce").dropna().to_numpy(float) * 100.0 if (not tn.empty and wo_col in tn.columns) else np.array([])

                    # Strict full-budget cash mean: resolved filled returns + 0.0 for (failed_n + empty_budget_slots)
                    denom_full = len(arr) + failed_n + empty_budget_slots
                    full_budget_mean = float(np.sum(arr) / denom_full) if denom_full > 0 else np.nan

                    inf = dependence_aware_inference(
                        arr, horizon_d=H,
                        sess_idx=f_obs["sess_idx"].to_numpy(dtype=np.int64) if len(arr) else np.array([], dtype=np.int64),
                        symbols=f_obs["symbol"].astype(str).to_numpy() if len(arr) else np.array([]),
                    ) if len(arr) else {"inference_valid": False, "status": "EMPTY", "ci_lo": np.nan, "ci_hi": np.nan}

                    sum_rows.append({
                        "universe": universe_label, "cohort": coh_lbl, "budget_k": int(K), "score": sc_name, "horizon_d": int(H),
                        "dates_n": n_dates, "budget_slots_total": budget_total, "intended_picks_n": intended_n,
                        "empty_budget_slots": empty_budget_slots, "filled_picks_n": filled_n, "failed_exec_n": failed_n,
                        "obs_wo_n": int(len(arr)), "unobs_filled_n": unobs_filled_n,
                        "filled_mean_wo_pct": round(float(np.mean(arr)), 3) if len(arr) else np.nan,
                        "full_budget_mean_wo_pct": round(full_budget_mean, 3) if np.isfinite(full_budget_mean) else np.nan,
                        "trynext_mean_wo_pct": round(float(np.mean(tn_arr)), 3) if len(tn_arr) else np.nan,
                        "filled_med_wo_pct": round(float(np.median(arr)), 3) if len(arr) else np.nan,
                        "win_pct": round(float(np.mean(arr > 0.0) * 100.0), 2) if len(arr) else np.nan,
                        "p10_pct": round(float(np.percentile(arr, 10)), 2) if len(arr) else np.nan,
                        "p25_pct": round(float(np.percentile(arr, 25)), 2) if len(arr) else np.nan,
                        "skew": round(_skewness(arr), 2) if len(arr) >= 3 else np.nan,
                        "mean_mae_60d_pct": round(float(pd.to_numeric(filled["mae_60d"], errors="coerce").dropna().mean() * 100.0), 2) if ("mae_60d" in filled.columns and not filled.empty) else np.nan,
                        "mean_mfe_60d_pct": round(float(pd.to_numeric(filled["mfe_high_60d"], errors="coerce").dropna().mean() * 100.0), 2) if ("mfe_high_60d" in filled.columns and not filled.empty) else np.nan,
                        "med_ext_ema100_pct": round(float(pd.to_numeric(filled["ext_ema100_pct"], errors="coerce").dropna().median()), 2) if ("ext_ema100_pct" in filled.columns and not filled.empty and filled["ext_ema100_pct"].notna().any()) else np.nan,
                        "touch_2x_252d_pct": round(float(pd.to_numeric(filled["touch_2x_252d"], errors="coerce").dropna().mean() * 100.0), 2) if ("touch_2x_252d" in filled.columns and not filled.empty and filled["touch_2x_252d"].notna().any()) else np.nan,
                        "inf_status": inf["status"],
                        "inf_valid": bool(inf["inference_valid"]),
                        "ci_lo": round(float(inf["ci_lo"]), 2) if np.isfinite(inf.get("ci_lo", np.nan)) else np.nan,
                        "ci_hi": round(float(inf["ci_hi"]), 2) if np.isfinite(inf.get("ci_hi", np.nan)) else np.nan,
                        "scope": "DESCRIPTIVE_ONLY" if H >= 504 else "EXPLORATORY_CLUSTER_CI",
                    })

                    # Deduplication & concentration sensitivity on observed filled outcomes
                    if not f_obs.empty:
                        ded = _apply_nonoverlap_dedup(f_obs, horizon_d=H)
                        d_arr = pd.to_numeric(ded[wo_col], errors="coerce").dropna().to_numpy(float) * 100.0
                        iss_means = f_obs.assign(ret_v=pd.to_numeric(f_obs[wo_col], errors="coerce") * 100.0).groupby("symbol")["ret_v"].mean().sort_values(ascending=False)
                        iss_arr = iss_means.to_numpy(float)
                        tot_sum = float(np.sum(iss_arr))
                        top1_sh = round(100.0 * float(iss_arr[0]) / tot_sum, 2) if (len(iss_arr) >= 1 and tot_sum > 0) else np.nan
                        top3_sh = round(100.0 * float(np.sum(iss_arr[:3])) / tot_sum, 2) if (len(iss_arr) >= 3 and tot_sum > 0) else np.nan
                        ded_rows.append({
                            "universe": universe_label, "cohort": coh_lbl, "budget_k": int(K), "score": sc_name, "horizon_d": int(H),
                            "repeated_obs_n": int(len(arr)), "nonoverlap_picks_n": int(len(d_arr)), "equal_issuer_n": int(len(iss_arr)),
                            "nonoverlap_mean_pct": round(float(np.mean(d_arr)), 3) if len(d_arr) else np.nan,
                            "nonoverlap_med_pct": round(float(np.median(d_arr)), 3) if len(d_arr) else np.nan,
                            "equal_issuer_mean_pct": round(float(np.mean(iss_arr)), 3) if len(iss_arr) else np.nan,
                            "ex_top1_issuer_mean_pct": round(float(np.mean(iss_arr[1:])), 3) if len(iss_arr) > 1 else np.nan,
                            "ex_top3_issuer_mean_pct": round(float(np.mean(iss_arr[3:])), 3) if len(iss_arr) > 3 else np.nan,
                            "ex_top5_issuer_mean_pct": round(float(np.mean(iss_arr[5:])), 3) if len(iss_arr) > 5 else np.nan,
                            "top1_issuer_share_pct": top1_sh, "top3_issuer_share_pct": top3_sh,
                        })

    return {
        "summary_df": pd.DataFrame(sum_rows),
        "dedup_df": pd.DataFrame(ded_rows),
        "capture_df": pd.concat(cap_parts, ignore_index=True) if cap_parts else pd.DataFrame(),
    }


def simulate_paired_exit_paths(
    positions: Sequence[Dict[str, Any]],
    universe_ind: Dict[str, pd.DataFrame],
    strategy: Any,
    config: BacktestConfig,
    eval_end_date: pd.Timestamp,
    exit_modes: Sequence[str] = ("E0_NATIVE", "E1_TWO_CLOSE_EMA100", "E2_THREE_PCT_EMA100"),
) -> pd.DataFrame:
    """Section 6 isolated paired exit-path diagnostic across E0, E1, E2 using exact entry fills."""
    end_dt = pd.Timestamp(eval_end_date)
    all_dates = sorted({pd.Timestamp(d) for df in universe_ind.values() if not df.empty for d in df["date"]})
    # Exact rebalance decision dates (month-ends + Arm-2 Bear->Bull catch-up transitions) for HoldFix parity
    df_dts = pd.DataFrame({"date": [d for d in all_dates if d <= end_dt]})
    df_dts["ym"] = df_dts["date"].dt.to_period("M")
    rebalance_decision_dates = set(df_dts.groupby("ym")["date"].max().tolist())
    if positions and hasattr(strategy, "get_rebalance_schedule"):
        min_ent = min(pd.Timestamp(p["entry_date"]) for p in positions)
        sched_map = strategy.get_rebalance_schedule(all_dates, min_ent, end_dt, config)
        rebalance_decision_dates = set(sched_map.values())

    frac_pol = getattr(config, "fractional_entitlement_policy", "floor_no_cash")
    unver_pol = getattr(config, "unverified_share_action_policy", "accept_factor")
    miss_pol = getattr(config, "missing_held_bar_policy", "write_off")

    rows: List[Dict[str, Any]] = []
    for p_idx, pos0 in enumerate(positions):
        sym = str(pos0["symbol"])
        en_dt = pd.Timestamp(pos0["entry_date"])
        df_s = universe_ind.get(sym)
        if df_s is None or df_s.empty:
            continue
        df_sub = df_s[(df_s["date"] >= en_dt) & (df_s["date"] <= end_dt)].sort_values("date").reset_index(drop=True)
        if df_sub.empty:
            continue

        for mode in exit_modes:
            pos = {
                "symbol": sym,
                "shares": int(pos0["shares"]),
                "entry_date": en_dt,
                "entry_raw_price": float(pos0["entry_raw_price"]),
                "entry_fill_price": float(pos0["entry_fill_price"]),
                "total_entry_outlay": float(pos0["total_entry_outlay"]),
                "buy_fees": dict(pos0.get("buy_fees", {"stt": 0.0, "total": 0.0})),
                "entry_slip_loss": float(pos0.get("entry_slip_loss", 0.0)),
                "price_adjustment_factor": float(pos0.get("price_adjustment_factor", adjustment_factor(df_sub.iloc[0]))),
                "tax_lots": [{"shares": int(pos0["shares"]), "entry_date": en_dt, "outlay": float(pos0["total_entry_outlay"]), "buy_stt": float(pos0.get("buy_fees", {}).get("stt", 0.0))}],
            }
            queued_exit: Optional[str] = None
            pending_circuit = False
            below_ema_streak = 0
            exited = False
            exit_dt_out = pd.NaT
            exit_reason_out = "OPEN_AT_END"
            cash_received = np.nan
            net_pnl = np.nan
            deferral_days = 0
            peak_equity = pos["total_entry_outlay"]
            max_dd_pct = 0.0
            last_known_row = df_sub.iloc[0]

            # Iterate chronological dates from entry_date..end_dt so ended data is detected via exchange dates > max date
            max_sym_dt = pd.Timestamp(df_sub["date"].max())
            sym_idx_map = {pd.Timestamp(r["date"]): i for i, r in df_sub.iterrows()}

            for d_curr in [d for d in all_dates if en_dt <= d <= end_dt]:
                is_after_entry = d_curr > en_dt
                if d_curr not in sym_idx_map:
                    if d_curr > max_sym_dt:
                        if miss_pol == "last_close":
                            raw_px = nominal_price(last_known_row)
                            fill_px = raw_px * (1.0 - strategy.slippage_pct_for(sym, last_known_row, raw_px, pos["shares"], "SELL_DELIST"))
                            net_slip = pos["shares"] * fill_px
                            sell_f = calc_sell_fees_exact(net_slip, d_curr, config)
                        else:
                            fill_px = 0.0
                            net_slip = 0.0
                            sell_f = {"total": 0.0}
                        cash_received = net_slip - sell_f["total"]
                        net_pnl = cash_received - pos["total_entry_outlay"]
                        exit_dt_out = d_curr
                        exit_reason_out = f"RESEARCH_{miss_pol.upper()}_DATA_ENDED"
                        exited = True
                        break
                    continue

                k = sym_idx_map[d_curr]
                row = df_sub.iloc[k]
                last_known_row = row
                if is_after_entry:
                    apply_share_action(pos, row, d_curr, frac_pol, unver_pol)

                bar = execution_bar(row)
                prev_r = df_sub.iloc[k - 1] if k > 0 else row
                prev_c = previous_close(prev_r, row) if k > 0 else float(bar["close"])

                # Attempt open exit if queued or pending circuit
                if is_after_entry and (pending_circuit or queued_exit is not None):
                    if config.enforce_lower_circuit_deferral and is_locked_down(bar["open"], bar["high"], bar["low"], bar["close"], prev_c):
                        deferral_days += 1
                        pending_circuit = True
                    else:
                        raw_px = float(bar["open"])
                        fill_px = raw_px * (1.0 - strategy.slippage_pct_for(sym, bar, raw_px, pos["shares"], "SELL"))
                        net_slip = pos["shares"] * fill_px
                        sell_f = calc_sell_fees_exact(net_slip, d_curr, config)
                        cash_received = net_slip - sell_f["total"]
                        net_pnl = cash_received - pos["total_entry_outlay"]
                        exit_dt_out = d_curr
                        exit_reason_out = f"{queued_exit}_UNLOCKED" if pending_circuit else str(queued_exit)
                        exited = True
                        break

                # MTM drawdown tracking during hold
                eq_t = pos["shares"] * nominal_price(row)
                if eq_t > peak_equity:
                    peak_equity = eq_t
                if peak_equity > 0:
                    dd_t = (eq_t / peak_equity - 1.0) * 100.0
                    if dd_t < max_dd_pct:
                        max_dd_pct = dd_t

                # Daily exit signal at close (consistent across daily + monthly HoldFix!)
                c_val = float(row["close"])
                ema_val = float(row["ema100"])
                ser_val = str(row["series"])
                if np.isfinite(ema_val):
                    below_ema_streak = (below_ema_streak + 1) if c_val < ema_val else 0
                else:
                    below_ema_streak = 0

                if not pending_circuit and queued_exit is None:
                    if mode == "E0_NATIVE":
                        if np.isfinite(ema_val) and c_val < ema_val:
                            queued_exit = "STRUCTURAL_EMA100"
                        elif d_curr in rebalance_decision_dates and ser_val != "EQ":
                            queued_exit = "REBALANCE_DROP"
                    elif mode == "E1_TWO_CLOSE_EMA100":
                        # Requires 2 consecutive completed daily closes < EMA100 within [entry_date..t]
                        if below_ema_streak >= 2:
                            queued_exit = "STRUCTURAL_EMA100_2CLOSE"
                        elif d_curr in rebalance_decision_dates and ser_val != "EQ":
                            queued_exit = "REBALANCE_DROP"
                    elif mode == "E2_THREE_PCT_EMA100":
                        if np.isfinite(ema_val) and c_val < 0.97 * ema_val:
                            queued_exit = "STRUCTURAL_EMA97"
                        elif d_curr in rebalance_decision_dates and ser_val != "EQ":
                            queued_exit = "REBALANCE_DROP"

            if not exited:
                last_mtm = pos["shares"] * nominal_price(last_known_row)
                net_pnl = last_mtm - pos["total_entry_outlay"]
                ret_pct = (last_mtm / pos["total_entry_outlay"] - 1.0) * 100.0 if pos["total_entry_outlay"] > 0 else np.nan
                hold_d = (end_dt - en_dt).days
            else:
                ret_pct = (cash_received / pos["total_entry_outlay"] - 1.0) * 100.0 if pos["total_entry_outlay"] > 0 else np.nan
                hold_d = (pd.Timestamp(exit_dt_out) - en_dt).days

            rows.append({
                "pos_id": p_idx,
                "symbol": sym,
                "exit_mode": mode,
                "entry_date": en_dt,
                "exit_date": exit_dt_out,
                "is_open_end": not exited,
                "exit_reason": exit_reason_out,
                "hold_days": hold_d,
                "deferral_days": deferral_days,
                "net_pnl": round(float(net_pnl), 2),
                "ret_pct": round(float(ret_pct), 2) if pd.notna(ret_pct) else np.nan,
                "in_trade_max_dd_pct": round(float(max_dd_pct), 2),
            })
    return pd.DataFrame(rows)


def diagnose_vacant_slot_weekly(
    daily_states: pd.DataFrame,
    sched_decision_dates: Set[pd.Timestamp],
    universe_ind: Dict[str, pd.DataFrame],
    strategy: Any,
    bench: pd.Series,
    bench_sma200: pd.Series,
    config: BacktestConfig,
    eval_end_date: pd.Timestamp,
) -> Dict[str, Any]:
    """Section 7 conditional diagnostic: add ONE fixed weekly Bull Friday free-slot check without double-counting."""
    states = daily_states.sort_values("date").reset_index(drop=True).copy()
    states["date"] = pd.to_datetime(states["date"])
    end_dt = pd.Timestamp(eval_end_date)
    all_dates = [pd.Timestamp(d) for d in states["date"] if d <= end_dt]
    date_to_idx = {d: i for i, d in enumerate(all_dates)}
    slip_cap = max(float(config.slippage_pct), 0.0025)
    buffer_div = (1.0 + config.limit_cap_pct) * (1.0 + slip_cap) * (1.0 + config.fees_buffer_pct)

    # Decompose daily cash buckets
    bear_cash_vals, bull_vacant_vals, bull_res_vals = [], [], []
    bear_days = bull_days = 0
    for r in states.itertuples(index=False):
        dt = pd.Timestamp(r.date)
        b_c = float(bench.get(dt, np.nan))
        b_s = float(bench_sma200.get(dt, np.nan))
        is_bear = (np.isnan(b_c) or np.isnan(b_s) or b_c < b_s)
        tgt = float(r.nav) / float(config.portfolio_size)
        vac = max(0, int(config.portfolio_size) - int(r.open_positions))
        c_val = float(r.cash)
        if is_bear:
            bear_days += 1
            bear_cash_vals.append(c_val / max(float(r.nav), 1.0) * 100.0)
        else:
            bull_days += 1
            if vac > 0 and c_val >= max(1000.0, 0.25 * tgt):
                bull_vacant_vals.append(c_val / max(float(r.nav), 1.0) * 100.0)
                bull_res_vals.append(0.0)
            else:
                bull_vacant_vals.append(0.0)
                bull_res_vals.append(c_val / max(float(r.nav), 1.0) * 100.0)

    # Simulate non-double-counted weekly Friday fills up to each next scheduled native decision date
    used_slots_this_cycle = 0
    used_cash_this_cycle = 0.0
    virtual_syms_this_cycle: Set[str] = set()
    trades_out: List[Dict[str, Any]] = []
    opp_checks = 0
    skipped_unaff = skipped_gap = skipped_circ = skipped_cash = 0

    for i, r in states.iterrows():
        dt = pd.Timestamp(r["date"])
        if dt in sched_decision_dates:
            used_slots_this_cycle = 0
            used_cash_this_cycle = 0.0
            virtual_syms_this_cycle.clear()
            continue

        # Check Fridays only
        if dt.weekday() != 4 or dt >= end_dt:
            continue
        b_c = float(bench.get(dt, np.nan))
        b_s = float(bench_sma200.get(dt, np.nan))
        if np.isnan(b_c) or np.isnan(b_s) or b_c < b_s:
            continue

        vac_raw = max(0, int(config.portfolio_size) - int(r["open_positions"]))
        avail_slots = max(0, vac_raw - used_slots_this_cycle)
        avail_cash = max(0.0, float(r["cash"]) - used_cash_this_cycle)
        tgt_alloc = float(r["nav"]) / float(config.portfolio_size)
        if avail_slots <= 0 or avail_cash < max(1000.0, 0.25 * tgt_alloc):
            continue

        opp_checks += 1
        held_now = set(r["held_symbols"]) | virtual_syms_this_cycle
        ranked = strategy.select_entry_candidates(universe_ind, dt, {s: True for s in held_now}, config)
        if ranked.empty:
            continue

        next_dt = all_dates[i + 1] if i + 1 < len(all_dates) else None
        if next_dt is None:
            continue

        eff_alloc = min(tgt_alloc, avail_cash / max(1, avail_slots))
        max_px = eff_alloc / buffer_div
        unheld = [str(s) for s in ranked.index if str(s) not in held_now]

        filled_here = 0
        for s in unheld:
            if filled_here >= avail_slots or avail_cash < 1000.0:
                break
            close_s = float(ranked.loc[s, "close"])
            if close_s > max_px:
                skipped_unaff += 1
                continue
            df_s = universe_ind.get(s)
            if df_s is None:
                continue
            d_rows = df_s[df_s["date"] == next_dt]
            if d_rows.empty:
                continue
            bar = execution_bar(d_rows.iloc[0])
            act_open = float(bar["open"])
            sig_bar = df_s[df_s["date"] == dt].iloc[-1]
            sig_rat = adjustment_factor(d_rows.iloc[0]) / adjustment_factor(sig_bar)
            if act_open > (close_s / sig_rat * (1.0 + config.limit_cap_pct)):
                skipped_gap += 1
                continue
            prev_r = df_s[df_s["date"] < next_dt]
            prev_c = previous_close(prev_r.iloc[-1], d_rows.iloc[0]) if not prev_r.empty else act_open
            if config.enforce_upper_circuit_rejection and is_locked_up(act_open, float(bar["high"]), float(bar["low"]), float(bar["close"]), prev_c):
                skipped_circ += 1
                continue

            alloc_now = min(tgt_alloc, avail_cash / max(1, avail_slots - filled_here), avail_cash)
            sh = int(alloc_now // (act_open * (1.0 + config.fees_buffer_pct)))
            est_f = act_open * (1.0 + strategy.slippage_pct_for(s, bar, act_open, max(sh, 1), "BUY"))
            sh = int(alloc_now // (est_f * (1.0 + config.fees_buffer_pct)))
            if sh <= 0 or (sh * est_f) < 0.25 * tgt_alloc:
                skipped_cash += 1
                continue
            fill_buy = act_open * (1.0 + strategy.slippage_pct_for(s, bar, act_open, sh, "BUY"))
            slipped_buy = sh * fill_buy
            buy_fees = calc_buy_fees_exact(slipped_buy, next_dt, config)
            outlay = slipped_buy + buy_fees["total"]
            if outlay > avail_cash:
                sh = max(0, int((avail_cash - buy_fees["total"]) // fill_buy))
                if sh <= 0 or (sh * fill_buy) < 0.25 * tgt_alloc:
                    skipped_cash += 1
                    continue
                slipped_buy = sh * fill_buy
                buy_fees = calc_buy_fees_exact(slipped_buy, next_dt, config)
                outlay = slipped_buy + buy_fees["total"]

            avail_cash -= outlay
            used_cash_this_cycle += outlay
            used_slots_this_cycle += 1
            filled_here += 1
            virtual_syms_this_cycle.add(s)

            # Bound conditional trade forward through min(EMA100 exit, end_dt) using native exit path
            pos_dict = {
                "symbol": s, "shares": sh, "entry_date": next_dt,
                "entry_raw_price": act_open, "entry_fill_price": fill_buy,
                "total_entry_outlay": outlay, "buy_fees": buy_fees,
                "entry_slip_loss": slipped_buy - sh * act_open,
                "price_adjustment_factor": adjustment_factor(d_rows.iloc[0]),
            }
            ep_out = simulate_paired_exit_paths([pos_dict], {s: df_s}, strategy, config, end_dt, exit_modes=("E0_NATIVE",))
            tr_r = ep_out.iloc[0]
            sell_dp = float(config.dp_charge_sell) if not bool(tr_r["is_open_end"]) else 0.0
            trades_out.append({
                "decision_date": dt, "entry_date": next_dt, "symbol": s, "shares": sh,
                "outlay": round(outlay, 2), "exit_date": tr_r["exit_date"],
                "is_open_end": bool(tr_r["is_open_end"]), "hold_days": int(tr_r["hold_days"]),
                "net_pnl": float(tr_r["net_pnl"]), "ret_pct": float(tr_r["ret_pct"]),
                "sell_dp_charge": sell_dp,
            })

    t_df = pd.DataFrame(trades_out)
    tot_pnl = float(t_df["net_pnl"].sum()) if not t_df.empty else 0.0
    iss_pnl = t_df.groupby("symbol")["net_pnl"].sum().sort_values(ascending=False) if not t_df.empty else pd.Series(dtype=float)
    summary = {
        "bear_days": bear_days,
        "bull_days": bull_days,
        "mean_bear_cash_pct_on_bear_days": round(float(np.mean(bear_cash_vals)), 2) if bear_cash_vals else 0.0,
        "mean_bull_vacant_cash_pct_on_bull_days": round(float(np.mean(bull_vacant_vals)), 2) if bull_vacant_vals else 0.0,
        "mean_bull_residual_cash_pct_on_bull_days": round(float(np.mean(bull_res_vals)), 2) if bull_res_vals else 0.0,
        "weekly_bull_vacant_checks": opp_checks,
        "weekly_filled_trades_n": int(len(t_df)),
        "skipped_unaffordable_n": skipped_unaff,
        "skipped_gap_n": skipped_gap,
        "skipped_circuit_n": skipped_circ,
        "skipped_cash_submin_n": skipped_cash,
        "conditional_total_net_pnl": round(tot_pnl, 2),
        "conditional_mean_ret_pct": round(float(t_df["ret_pct"].mean()), 2) if not t_df.empty else np.nan,
        "conditional_win_pct": round(float((t_df["net_pnl"] > 0).mean() * 100.0), 2) if not t_df.empty else np.nan,
        "conditional_ex_top1_pnl": round(float(iss_pnl.iloc[1:].sum()), 2) if len(iss_pnl) > 1 else 0.0,
        "conditional_ex_top3_pnl": round(float(iss_pnl.iloc[3:].sum()), 2) if len(iss_pnl) > 3 else 0.0,
        "total_dp_charges_paid": round(float(t_df["sell_dp_charge"].sum()), 2) if not t_df.empty else 0.0,
    }
    return {"summary": summary, "trades_df": t_df}


def build_daily_vs_scheduled_cadence_audit(
    gt_episodes: pd.DataFrame,
    universe_ind: Dict[str, pd.DataFrame],
    bench: pd.Series,
    bench_sma200: pd.Series,
    sched_dates: Sequence[pd.Timestamp],
    date_to_sess: Dict[pd.Timestamp, int],
    pre_base_grace_sessions: int = 21,
) -> pd.DataFrame:
    """Section 4D: Daily liquidity/price/hist and technical eligibility vs scheduled decision-date eligibility."""
    if gt_episodes.empty:
        return pd.DataFrame()
    sched_set = {pd.Timestamp(d) for d in sched_dates}
    eval_min = int(min(date_to_sess.values())) if date_to_sess else 0
    rows: List[Dict[str, Any]] = []

    for ep in gt_episodes.itertuples(index=False):
        sym = str(ep.symbol)
        b_sess = int(ep.base_sess)
        t_sess = int(ep.first_target_sess) if pd.notna(ep.first_target_sess) else int(ep.horizon_end_sess)
        win_lo = max(eval_min, b_sess - pre_base_grace_sessions)
        df = universe_ind.get(sym)
        if df is None or df.empty:
            continue

        d_s = pd.to_datetime(df["date"]).map(date_to_sess)
        sub = df[(d_s >= win_lo) & (d_s < t_sess)].copy()
        if sub.empty:
            continue
        sub["sess_idx"] = pd.to_datetime(sub["date"]).map(date_to_sess)
        sub = sub.sort_values("sess_idx")

        eq_ok = sub["series"].astype(str) == "EQ"
        adt_ok = pd.to_numeric(sub["adt50m"], errors="coerce") >= MIN_ADT
        px_col = sub["raw_close"] if "raw_close" in sub.columns else sub["close"]
        px_ok = pd.to_numeric(px_col, errors="coerce") >= MIN_PRICE
        hist_ok = pd.to_numeric(sub["hist_n"], errors="coerce") >= MIN_HISTORY
        liq_ok = eq_ok & adt_ok & px_ok & hist_ok

        ema_ok = pd.to_numeric(sub["close"], errors="coerce") >= ENTRY_EMA_BUFFER * pd.to_numeric(sub["ema100"], errors="coerce")
        st_ok = pd.to_numeric(sub["supertrend_dir"], errors="coerce") == 1
        mom_ok = pd.to_numeric(sub["mom_6m"], errors="coerce").notna()
        tech_ok = liq_ok & ema_ok & st_ok & mom_ok

        dts = pd.to_datetime(sub["date"])
        is_bull = [
            bool(pd.notna(bench.get(d, np.nan)) and pd.notna(bench_sma200.get(d, np.nan)) and float(bench.get(d)) >= float(bench_sma200.get(d)))
            for d in dts
        ]
        bull_arr = pd.Series(is_bull, index=sub.index, dtype=bool)
        is_sched = dts.isin(sched_set)

        liq_first = sub.loc[liq_ok, "sess_idx"].min() if liq_ok.any() else np.nan
        tech_first = sub.loc[tech_ok, "sess_idx"].min() if tech_ok.any() else np.nan
        tech_bull_first = sub.loc[tech_ok & bull_arr, "sess_idx"].min() if (tech_ok & bull_arr).any() else np.nan
        sched_any_first = sub.loc[tech_ok & is_sched, "sess_idx"].min() if (tech_ok & is_sched).any() else np.nan
        sched_bull_first = sub.loc[tech_ok & is_sched & bull_arr, "sess_idx"].min() if (tech_ok & is_sched & bull_arr).any() else np.nan

        bear_tech_days = int((tech_ok & (~bull_arr)).sum())
        gap_wait_sess = (float(sched_bull_first - tech_first)) if (pd.notna(sched_bull_first) and pd.notna(tech_first)) else np.nan

        rows.append({
            "episode_id": str(ep.episode_id),
            "symbol": sym,
            "daily_liq_elig": bool(liq_ok.any()),
            "daily_tech_elig": bool(tech_ok.any()),
            "daily_tech_bear_days": bear_tech_days,
            "daily_first_elig_before_sched": bool(pd.notna(tech_first) and (pd.isna(sched_bull_first) or tech_first < sched_bull_first)),
            "sched_any_elig": bool(pd.notna(sched_any_first)),
            "sched_bull_elig": bool(pd.notna(sched_bull_first)),
            "first_daily_liq_delay": float(liq_first - b_sess) if pd.notna(liq_first) else np.nan,
            "first_daily_tech_delay": float(tech_first - b_sess) if pd.notna(tech_first) else np.nan,
            "first_sched_bull_delay": float(sched_bull_first - b_sess) if pd.notna(sched_bull_first) else np.nan,
            "wait_daily_tech_to_sched_bull_sess": gap_wait_sess,
        })
    return pd.DataFrame(rows)

