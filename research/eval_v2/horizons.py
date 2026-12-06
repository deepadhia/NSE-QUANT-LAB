"""Exact exchange-calendar forward outcome, CA quarantine, and terminal-history evaluator (v2)."""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple
import numpy as np
import pandas as pd

from .eligibility import is_explicitly_verified_series

DEFAULT_HORIZONS_V2: Tuple[int, ...] = (5, 10, 20, 40, 60, 126, 252, 504)


def _valid_ohlc_mask(
    opens: np.ndarray,
    highs: np.ndarray,
    lows: np.ndarray,
    closes: np.ndarray,
    tol_rel: float = 1e-6,
) -> np.ndarray:
    """Validate finite positive OHLC ordering (`low <= open, close <= high`) within numeric factor tolerance."""
    eps = tol_rel * np.maximum(1.0, highs)
    return (
        np.isfinite(opens) & np.isfinite(highs) & np.isfinite(lows) & np.isfinite(closes)
        & (opens > 0.0) & (lows > 0.0) & (closes > 0.0)
        & (highs + eps >= lows)
        & (opens >= lows - eps) & (opens <= highs + eps)
        & (closes >= lows - eps) & (closes <= highs + eps)
    )


def _terminal_label(sym: str, terminal_event_map: Optional[Dict[str, str]]) -> str:
    if terminal_event_map and sym in terminal_event_map:
        kind = str(terminal_event_map[sym]).strip().upper()
        if kind in ("DELISTING", "MERGER", "SUSPENSION"):
            return f"ENDED_{kind}"
    return "ENDED_UNEXPLAINED_DISAPPEARANCE"


def compute_exact_outcomes_for_symbol_v2(
    df_sym: pd.DataFrame,
    exchange_dates: Sequence[pd.Timestamp],
    horizons: Sequence[int] = (5, 10, 20, 40, 60, 126, 252, 504),
    slippage_pct: float = 0.002,
    ended_grace_days: int = 25,
    max_hold_gap_sessions: Optional[int] = 10,
    non_eq_policy: str = "quarantine",
    terminal_event_map: Optional[Dict[str, str]] = None,
) -> pd.DataFrame:
    """Compute strictly exchange-session-aligned forward outcomes for one symbol.

    Holding-window convention:
    - Signal occurs at close of exchange session `g_sig`.
    - Entry fills at `g_entry = g_sig + 1` open * (1 + slippage_pct), requiring exact next exchange session,
      valid OHLC, `series == 'EQ'`, and CA verification across `g_sig -> g_entry`.
    - Horizon `H` completes strictly at global exchange session `g_end = g_sig + 1 + H` (`H` sessions after entry).
      Never extends `H` across missing/suspended bars.
    - Executable returns apply exit-side slippage (`closes[k_end] * (1.0 - slippage_pct) / entry_fill - 1.0`)
      explicitly modeling configured two-sided price slippage only (NOT brokerage, STT, GST, or statutory taxes).
      Terminal events (`ENDED_*`) set `ret_mature = NaN`, `ret_last_close = closes[k_hi] / entry_fill - 1.0`
      (unexecuted last-close valuation mark), and `ret_write_off = -1.0`.
    - Trailing 5-bar smoothing (`sl_t5`) is computed strictly within post-entry holding observations `[k_ent .. k_end]`
      with explicit `min_periods=1` over the initial 4 holding bars (zero pre-entry contamination, ensuring
      `max_mult_trail5 <= max_mult_raw` always holds).
    - Holding-path completeness (`miss_cnt == 0`) is separated from endpoint return observability:
      intermediate gaps `0 < miss_cnt` within `max_hold_gap_sessions` yield `status = 'MATURE_ENDPOINT_INCOMPLETE_PATH'`
      with finite terminal return while masking unresolved path-dependent metrics (`mae`, `mfe_high`, `max_mult_*`,
      unproven touches/barriers, `time_to_10pct_60d`) to `NaN`.
    - `non_eq_policy`: `'quarantine'` (default, rejects non-EQ hold bars for delivery-execution parity -> `NON_EQ_HOLD`,
      never sets `MATURE`) or `'allow_descriptive'` (sets `MATURE_WITH_NON_EQ_DESCRIPTIVE` and populates bounded
      price returns while keeping `ret_mature = NaN`).
    """
    if non_eq_policy not in ("quarantine", "allow_descriptive"):
        raise ValueError(f"Unsupported non_eq_policy: {non_eq_policy}")
    if df_sym.empty:
        return pd.DataFrame()
    if "symbol" in df_sym.columns and df_sym["symbol"].nunique(dropna=False) > 1:
        raise ValueError("compute_exact_outcomes_for_symbol_v2 expects a single symbol")

    ex_sorted = np.sort(pd.to_datetime(pd.Series(list(exchange_dates))).unique())
    n_ex = len(ex_sorted)
    if n_ex < 2:
        raise ValueError("exchange_dates must contain at least 2 sessions")
    dt_to_g = {pd.Timestamp(d): i for i, d in enumerate(ex_sorted)}
    panel_end_dt = pd.Timestamp(ex_sorted[-1])

    src = df_sym.sort_values("date").reset_index(drop=True).copy()
    src["date"] = pd.to_datetime(src["date"])
    if src["date"].duplicated().any():
        src = src.loc[~src["date"].duplicated(keep="last")].reset_index(drop=True)

    g_map = src["date"].map(dt_to_g)
    if g_map.isna().any():
        bad = src.loc[g_map.isna(), "date"].iloc[0]
        raise ValueError(f"Symbol date {bad} absent from global exchange_dates calendar")

    sym = str(src["symbol"].iloc[0]) if "symbol" in src.columns else "UNKNOWN"
    n = len(src)
    ex_idx = g_map.to_numpy(dtype=np.int64)
    g_to_local = {int(g): k for k, g in enumerate(ex_idx)}
    sym_last_dt = pd.Timestamp(src["date"].iloc[-1])
    sym_last_g = int(ex_idx[-1])
    sym_ended_early = (panel_end_dt - sym_last_dt).days > ended_grace_days

    opens = src["open"].to_numpy(dtype=np.float64)
    highs = src["high"].to_numpy(dtype=np.float64)
    lows = src["low"].to_numpy(dtype=np.float64)
    closes = src["close"].to_numpy(dtype=np.float64)
    series_arr = src["series"].astype(str).to_numpy() if "series" in src.columns else np.full(n, "EQ", dtype=object)

    ohlc_ok = _valid_ohlc_mask(opens, highs, lows, closes)
    if "raw_open" in src.columns:
        raw_o = src["raw_open"].to_numpy(dtype=np.float64)
        ohlc_ok = ohlc_ok & np.isfinite(raw_o) & (raw_o > 0.0)

    # Unverified corporate-action transitions per bar
    if "price_adjustment_factor" in src.columns:
        af = src["price_adjustment_factor"].to_numpy(dtype=np.float64)
    elif "raw_close" in src.columns:
        rc = src["raw_close"].to_numpy(dtype=np.float64)
        af = np.where(rc > 0, closes / rc, np.nan)
    else:
        af = np.ones(n, dtype=np.float64)

    unver_tr = np.zeros(n, dtype=bool)
    if n >= 2:
        tr = np.isfinite(af[1:]) & np.isfinite(af[:-1]) & (af[:-1] > 0) & (np.abs(af[1:] / af[:-1] - 1.0) > 1e-6)
        if "share_action_verified" in src.columns:
            sav = is_explicitly_verified_series(src["share_action_verified"]).to_numpy(dtype=bool)
        else:
            sav = np.zeros(n, dtype=bool)
        unver_tr[1:] = tr & (~sav[1:])

    pref_unver = np.concatenate(([0], np.cumsum(unver_tr.astype(np.int32))))
    pref_bad_ohlc = np.concatenate(([0], np.cumsum((~ohlc_ok).astype(np.int32))))
    pref_non_eq = np.concatenate(([0], np.cumsum((series_arr != "EQ").astype(np.int32))))

    # Precompute causal trailing 5-bar median on full close series (used ONLY at j >= 4 post-entry so zero pre-entry bars enter)
    trail5_close_full = pd.Series(closes).rolling(5, center=False, min_periods=1).median().to_numpy(dtype=np.float64)

    exec_ok = np.zeros(n, dtype=bool)
    entry_reject_reason = np.full(n, "OK", dtype=object)
    entry_fill = np.full(n, np.nan, dtype=np.float64)
    entry_dates = np.full(n, np.datetime64("NaT"), dtype="datetime64[ns]")

    for i in range(n):
        g_sig = int(ex_idx[i])
        g_ent = g_sig + 1
        if g_ent >= n_ex:
            entry_reject_reason[i] = "PANEL_END"
            continue
        k_ent = g_to_local.get(g_ent)
        if k_ent is None:
            entry_reject_reason[i] = "MISSING_NEXT_EXCHANGE_BAR"
            continue
        if series_arr[k_ent] != "EQ":
            entry_reject_reason[i] = "NON_EQ_ENTRY"
            continue
        if not ohlc_ok[k_ent]:
            entry_reject_reason[i] = "INVALID_ENTRY_OHLC"
            continue
        if unver_tr[k_ent]:
            entry_reject_reason[i] = "UNVERIFIED_ENTRY_CA"
            continue
        exec_ok[i] = True
        entry_dates[i] = pd.Timestamp(ex_sorted[g_ent]).to_datetime64()
        entry_fill[i] = opens[k_ent] * (1.0 + slippage_pct)

    res: Dict[str, Any] = {
        "symbol": np.full(n, sym, dtype=object),
        "date": src["date"].to_numpy(),
        "sess_idx": ex_idx.astype(np.int32),
        "exec_ok": exec_ok,
        "entry_reject_reason": entry_reject_reason,
        "entry_date": entry_dates,
        "entry_fill": entry_fill,
        "ended_early": np.full(n, sym_ended_early, dtype=bool),
    }

    short_barrier_specs = {
        20: (("up5_dn5_20d", 1.05, 0.95),),
        60: (("up10_dn5_60d", 1.10, 0.95), ("up20_dn10_60d", 1.20, 0.90)),
    }

    for H in horizons:
        tag = f"{H}d"
        status_arr = np.full(n, "ENTRY_NOT_OK", dtype=object)
        ret_mature = np.full(n, np.nan, dtype=np.float64)
        ret_lc = np.full(n, np.nan, dtype=np.float64)
        ret_wo = np.full(n, np.nan, dtype=np.float64)
        cens_ord = np.ones(n, dtype=bool)
        ended_term = np.zeros(n, dtype=bool)
        unver_fwd = np.zeros(n, dtype=bool)
        non_eq_hold = np.zeros(n, dtype=bool)
        endpoint_complete = np.zeros(n, dtype=bool)
        path_complete = np.zeros(n, dtype=bool)
        path_obs_status = np.full(n, "UNOBSERVED", dtype=object)
        susp_gap_n = np.zeros(n, dtype=np.int32)
        mae_arr = np.full(n, np.nan, dtype=np.float64)
        mfe_hi = np.full(n, np.nan, dtype=np.float64)
        max_trail5 = np.full(n, np.nan, dtype=np.float64)
        max_raw = np.full(n, np.nan, dtype=np.float64)
        touch_2x_t5 = np.full(n, np.nan, dtype=np.float64)
        touch_3x_t5 = np.full(n, np.nan, dtype=np.float64)
        touch_5x_t5 = np.full(n, np.nan, dtype=np.float64)
        touch_2x_raw = np.full(n, np.nan, dtype=np.float64)
        touch_3x_raw = np.full(n, np.nan, dtype=np.float64)
        touch_5x_raw = np.full(n, np.nan, dtype=np.float64)
        first_raw_2x = np.full(n, np.nan, dtype=np.float64)
        first_raw_3x = np.full(n, np.nan, dtype=np.float64)
        first_raw_5x = np.full(n, np.nan, dtype=np.float64)
        first_t5_2x = np.full(n, np.nan, dtype=np.float64)
        first_t5_3x = np.full(n, np.nan, dtype=np.float64)
        first_t5_5x = np.full(n, np.nan, dtype=np.float64)
        up5 = np.full(n, np.nan, dtype=np.float64)
        up10 = np.full(n, np.nan, dtype=np.float64)
        up20 = np.full(n, np.nan, dtype=np.float64)
        barriers = {b[0]: np.full(n, np.nan, dtype=np.float64) for b in short_barrier_specs.get(H, ())}
        t10_60 = np.full(n, np.nan, dtype=np.float64) if H == 60 else None

        term_lbl = _terminal_label(sym, terminal_event_map)

        for i in range(n):
            if not exec_ok[i]:
                status_arr[i] = f"ENTRY_{entry_reject_reason[i]}"
                continue
            k_ent = i + 1
            g_ent = int(ex_idx[k_ent])
            g_end = g_ent + H
            f = entry_fill[i]

            is_confirmed_terminal = bool(terminal_event_map and sym in terminal_event_map)
            if g_end > sym_last_g:
                if sym_ended_early or is_confirmed_terminal:
                    # Confirmed terminal event or prolonged unexplained absence (> ended_grace_days)
                    k_hi = n - 1
                    has_unver = (pref_unver[k_hi + 1] - pref_unver[k_ent]) > 0
                    has_bad_px = (pref_bad_ohlc[k_hi + 1] - pref_bad_ohlc[k_ent]) > 0
                    if has_unver:
                        unver_fwd[i] = True
                        status_arr[i] = "UNVERIFIED_CA"
                    elif has_bad_px:
                        status_arr[i] = "INVALID_OHLC"
                    else:
                        status_arr[i] = term_lbl
                        ended_term[i] = True
                        cens_ord[i] = False
                        ret_lc[i] = closes[k_hi] / f - 1.0
                        ret_wo[i] = -1.0
                elif g_end >= n_ex:
                    status_arr[i] = "RIGHT_CENSORED"
                    cens_ord[i] = True
                else:
                    # Recent trailing missing session(s) inside grace window (never infer -100% disappearance!)
                    status_arr[i] = "RIGHT_CENSORED_RECENT_MISSING"
                    cens_ord[i] = True
                continue

            k_end = g_to_local.get(g_end)
            if k_end is None:
                status_arr[i] = "SUSPENDED_MISSING_ENDPOINT"
                cens_ord[i] = True
                continue

            # Validate [k_ent .. k_end] path integrity
            if (pref_unver[k_end + 1] - pref_unver[k_ent]) > 0:
                unver_fwd[i] = True
                status_arr[i] = "UNVERIFIED_CA"
                cens_ord[i] = True
                continue
            if (pref_bad_ohlc[k_end + 1] - pref_bad_ohlc[k_ent]) > 0:
                status_arr[i] = "INVALID_OHLC"
                cens_ord[i] = True
                continue

            gaps = np.diff(ex_idx[k_ent : k_end + 1]) - 1
            max_gap = int(gaps.max()) if len(gaps) else 0
            miss_cnt = int((g_end - g_ent) - (k_end - k_ent))
            susp_gap_n[i] = miss_cnt
            if max_hold_gap_sessions is not None and max_gap > max_hold_gap_sessions:
                status_arr[i] = "SUSPENDED_GAP_IN_HOLD"
                cens_ord[i] = True
                continue

            has_non_eq = (pref_non_eq[k_end + 1] - pref_non_eq[k_ent]) > 0
            non_eq_hold[i] = has_non_eq
            if has_non_eq and non_eq_policy == "quarantine":
                status_arr[i] = "NON_EQ_HOLD"
                cens_ord[i] = True
                continue

            # Mature exchange-aligned endpoint return with two-sided execution slippage; path observability tracked separately
            cens_ord[i] = False
            r_mat = (closes[k_end] * (1.0 - slippage_pct)) / f - 1.0
            if has_non_eq:
                status_arr[i] = "MATURE_WITH_NON_EQ_DESCRIPTIVE"
                path_obs_status[i] = "INCOMPLETE_HOLD_GAP_NON_EQ_DESC" if miss_cnt > 0 else "PATH_COMPLETE_NON_EQ_DESC"
                ret_lc[i] = r_mat
                ret_wo[i] = r_mat
            elif miss_cnt == 0:
                status_arr[i] = "MATURE"
                endpoint_complete[i] = True
                path_complete[i] = True
                path_obs_status[i] = "PATH_COMPLETE"
                ret_mature[i] = r_mat
                ret_lc[i] = r_mat
                ret_wo[i] = r_mat
            else:
                status_arr[i] = "MATURE_ENDPOINT_INCOMPLETE_PATH"
                endpoint_complete[i] = True
                path_complete[i] = False
                path_obs_status[i] = "INCOMPLETE_HOLD_GAP"
                ret_mature[i] = r_mat
                ret_lc[i] = r_mat
                ret_wo[i] = r_mat

            sl_c = closes[k_ent : k_end + 1]
            sl_h = highs[k_ent : k_end + 1]
            sl_l = lows[k_ent : k_end + 1]
            obs_g_sl = ex_idx[k_ent : k_end + 1]

            # Post-entry-only trailing 5-bar median (`min_periods=1` strictly within [k_ent .. k_end])
            def _post_entry_trail5(c_arr: np.ndarray, offset_k: int) -> np.ndarray:
                L = len(c_arr)
                out_t5 = np.empty(L, dtype=np.float64)
                if L >= 1:
                    out_t5[0] = c_arr[0]
                if L >= 2:
                    out_t5[1] = 0.5 * (c_arr[0] + c_arr[1])
                if L >= 3:
                    out_t5[2] = float(np.median(c_arr[:3]))
                if L >= 4:
                    out_t5[3] = float(np.median(c_arr[:4]))
                if L >= 5:
                    out_t5[4:] = trail5_close_full[offset_k + 4 : offset_k + L]
                return out_t5

            if miss_cnt == 0:
                sl_t5 = _post_entry_trail5(sl_c, k_ent)
                mae_arr[i] = float(np.min(sl_l) / f - 1.0)
                mfe_hi[i] = float(np.max(sl_h) / f - 1.0)
                mt5 = float(np.max(sl_t5) / f)
                mraw = float(np.max(sl_c) / f)
                max_trail5[i] = mt5
                max_raw[i] = mraw

                touch_2x_t5[i] = 1.0 if mt5 >= 2.0 else 0.0
                touch_3x_t5[i] = 1.0 if mt5 >= 3.0 else 0.0
                touch_5x_t5[i] = 1.0 if mt5 >= 5.0 else 0.0
                touch_2x_raw[i] = 1.0 if mraw >= 2.0 else 0.0
                touch_3x_raw[i] = 1.0 if mraw >= 3.0 else 0.0
                touch_5x_raw[i] = 1.0 if mraw >= 5.0 else 0.0

                if mraw >= 2.0:
                    first_raw_2x[i] = float(obs_g_sl[int(np.flatnonzero(sl_c >= f * 2.0)[0])])
                if mraw >= 3.0:
                    first_raw_3x[i] = float(obs_g_sl[int(np.flatnonzero(sl_c >= f * 3.0)[0])])
                if mraw >= 5.0:
                    first_raw_5x[i] = float(obs_g_sl[int(np.flatnonzero(sl_c >= f * 5.0)[0])])
                if mt5 >= 2.0:
                    first_t5_2x[i] = float(obs_g_sl[int(np.flatnonzero(sl_t5 >= f * 2.0)[0])])
                if mt5 >= 3.0:
                    first_t5_3x[i] = float(obs_g_sl[int(np.flatnonzero(sl_t5 >= f * 3.0)[0])])
                if mt5 >= 5.0:
                    first_t5_5x[i] = float(obs_g_sl[int(np.flatnonzero(sl_t5 >= f * 5.0)[0])])

                mc_ret = mraw - 1.0
                up5[i] = 1.0 if mc_ret >= 0.05 else 0.0
                up10[i] = 1.0 if mc_ret >= 0.10 else 0.0
                up20[i] = 1.0 if mc_ret >= 0.20 else 0.0

                if H in short_barrier_specs:
                    for col_b, up_m, dn_m in short_barrier_specs[H]:
                        up_hits = np.flatnonzero(sl_c >= f * up_m)
                        dn_hits = np.flatnonzero(sl_l <= f * dn_m)
                        if len(up_hits) == 0:
                            barriers[col_b][i] = 0.0
                        elif len(dn_hits) == 0:
                            barriers[col_b][i] = 1.0
                        else:
                            # Strict conservative ordering: same-day touch resolves against upside
                            barriers[col_b][i] = 1.0 if int(up_hits[0]) < int(dn_hits[0]) else 0.0

                if H == 60 and t10_60 is not None:
                    hits10 = np.flatnonzero(sl_c >= f * 1.10)
                    if len(hits10):
                        t10_60[i] = float(obs_g_sl[int(hits10[0])] - g_ent)
            else:
                # Holding path had intermediate missing session(s): mask unresolved extrema/timings to NaN;
                # resolve only events strictly proven prior to the first missing exchange session `g_first_miss`.
                gap_pos = np.flatnonzero(np.diff(obs_g_sl) > 1)
                g_first_miss = int(obs_g_sl[int(gap_pos[0])] + 1) if len(gap_pos) else (g_end + 1)
                n_pre = int(np.sum(obs_g_sl < g_first_miss))
                sl_c_pre = sl_c[:n_pre]
                sl_t5_pre = _post_entry_trail5(sl_c_pre, k_ent) if n_pre else np.array([], dtype=np.float64)

                # Monotonic upside raw touches are definitely 1.0 if crossed anywhere on observed bars; else unresolved NaN
                mraw_obs = float(np.max(sl_c) / f)
                if mraw_obs >= 2.0:
                    touch_2x_raw[i] = 1.0
                    h_pre = np.flatnonzero(sl_c_pre >= f * 2.0)
                    if len(h_pre):
                        first_raw_2x[i] = float(obs_g_sl[int(h_pre[0])])
                if mraw_obs >= 3.0:
                    touch_3x_raw[i] = 1.0
                    h_pre = np.flatnonzero(sl_c_pre >= f * 3.0)
                    if len(h_pre):
                        first_raw_3x[i] = float(obs_g_sl[int(h_pre[0])])
                if mraw_obs >= 5.0:
                    touch_5x_raw[i] = 1.0
                    h_pre = np.flatnonzero(sl_c_pre >= f * 5.0)
                    if len(h_pre):
                        first_raw_5x[i] = float(obs_g_sl[int(h_pre[0])])

                if len(sl_t5_pre):
                    mt5_pre = float(np.max(sl_t5_pre) / f)
                    if mt5_pre >= 2.0:
                        touch_2x_t5[i] = 1.0
                        first_t5_2x[i] = float(obs_g_sl[int(np.flatnonzero(sl_t5_pre >= f * 2.0)[0])])
                    if mt5_pre >= 3.0:
                        touch_3x_t5[i] = 1.0
                        first_t5_3x[i] = float(obs_g_sl[int(np.flatnonzero(sl_t5_pre >= f * 3.0)[0])])
                    if mt5_pre >= 5.0:
                        touch_5x_t5[i] = 1.0
                        first_t5_5x[i] = float(obs_g_sl[int(np.flatnonzero(sl_t5_pre >= f * 5.0)[0])])

                mc_obs = mraw_obs - 1.0
                if mc_obs >= 0.05:
                    up5[i] = 1.0
                if mc_obs >= 0.10:
                    up10[i] = 1.0
                if mc_obs >= 0.20:
                    up20[i] = 1.0

                if H in short_barrier_specs:
                    for col_b, up_m, dn_m in short_barrier_specs[H]:
                        uh = np.flatnonzero(sl_c >= f * up_m)
                        dh = np.flatnonzero(sl_l <= f * dn_m)
                        g_up = int(obs_g_sl[int(uh[0])]) if len(uh) else None
                        g_dn = int(obs_g_sl[int(dh[0])]) if len(dh) else None
                        if g_dn is not None and g_dn < g_first_miss and (g_up is None or g_dn <= g_up):
                            barriers[col_b][i] = 0.0
                        elif g_up is not None and g_up < g_first_miss and (g_dn is None or g_up < g_dn):
                            barriers[col_b][i] = 1.0

                if H == 60 and t10_60 is not None and len(sl_c_pre):
                    h10_pre = np.flatnonzero(sl_c_pre >= f * 1.10)
                    if len(h10_pre):
                        t10_60[i] = float(obs_g_sl[int(h10_pre[0])] - g_ent)

        res[f"status_{tag}"] = status_arr
        res[f"endpoint_complete_{tag}"] = endpoint_complete
        res[f"path_complete_{tag}"] = path_complete
        res[f"path_obs_status_{tag}"] = path_obs_status
        res[f"ret_mature_{tag}"] = ret_mature
        res[f"ret_last_close_{tag}"] = ret_lc
        res[f"ret_write_off_{tag}"] = ret_wo
        res[f"cens_ord_{tag}"] = cens_ord
        res[f"ended_term_{tag}"] = ended_term
        res[f"unver_fwd_{tag}"] = unver_fwd
        res[f"non_eq_hold_{tag}"] = non_eq_hold
        res[f"susp_gap_bars_{tag}"] = susp_gap_n
        res[f"mae_{tag}"] = mae_arr
        res[f"mfe_high_{tag}"] = mfe_hi
        res[f"max_mult_trail5_{tag}"] = max_trail5
        res[f"max_mult_raw_{tag}"] = max_raw
        res[f"touch_2x_{tag}"] = touch_2x_t5
        res[f"touch_3x_{tag}"] = touch_3x_t5
        res[f"touch_5x_{tag}"] = touch_5x_t5
        res[f"touch_2x_raw_{tag}"] = touch_2x_raw
        res[f"touch_3x_raw_{tag}"] = touch_3x_raw
        res[f"touch_5x_raw_{tag}"] = touch_5x_raw
        res[f"first_raw_2x_sess_{tag}"] = first_raw_2x
        res[f"first_raw_3x_sess_{tag}"] = first_raw_3x
        res[f"first_raw_5x_sess_{tag}"] = first_raw_5x
        res[f"first_t5_2x_sess_{tag}"] = first_t5_2x
        res[f"first_t5_3x_sess_{tag}"] = first_t5_3x
        res[f"first_t5_5x_sess_{tag}"] = first_t5_5x
        res[f"touch_up5_{tag}"] = up5
        res[f"touch_up10_{tag}"] = up10
        res[f"touch_up20_{tag}"] = up20
        for col_b, arr_b in barriers.items():
            res[col_b] = arr_b
        if t10_60 is not None:
            res["time_to_10pct_60d"] = t10_60

    return pd.DataFrame(res)


def attach_exact_outcomes_v2(
    panel_df: pd.DataFrame,
    exchange_dates: Sequence[pd.Timestamp],
    horizons: Sequence[int] = (5, 10, 20, 40, 60, 126, 252, 504),
    slippage_pct: float = 0.002,
    ended_grace_days: int = 25,
    max_hold_gap_sessions: Optional[int] = 10,
    non_eq_policy: str = "quarantine",
    terminal_event_map: Optional[Dict[str, str]] = None,
) -> pd.DataFrame:
    """Attach exact exchange-session forward outcomes across a multi-symbol panel."""
    if panel_df.empty:
        return pd.DataFrame()
    parts = [
        compute_exact_outcomes_for_symbol_v2(
            grp,
            exchange_dates=exchange_dates,
            horizons=horizons,
            slippage_pct=slippage_pct,
            ended_grace_days=ended_grace_days,
            max_hold_gap_sessions=max_hold_gap_sessions,
            non_eq_policy=non_eq_policy,
            terminal_event_map=terminal_event_map,
        )
        for _, grp in panel_df.groupby("symbol", sort=False)
    ]
    return pd.concat(parts, ignore_index=True)
