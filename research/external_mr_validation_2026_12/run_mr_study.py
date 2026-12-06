"""Clean-room historical evaluation of external daily MR strategies (M1, M2, M3).

Strictly follows research/external_mr_validation_2026_12/PROTOCOL.md:
- Completed-session causal signal definitions matching external/market-lab/lab/swing.py
- Next-exchange-open fills on clean_panel_execution_v2.parquet (2022-01-01..2026-10-30)
- Native Indian CNC fees, DP charges, lagged tiered slippage (1x and 2x)
- 2.5*ATR structural stops (nominal-to-adjusted mapped cleanly), CA quarantine, lower-circuit deferral
- Frozen exit modes: MR5_10 (next open on close > sma5, max 10), RR2_20 (2R, max 20), RR3_40 (3R, max 40)
- Same-date trend/volatility/liquidity-matched controls via eval_v2.matching
- Dependence-aware CIs & Benjamini-Hochberg FDR via eval_v2.inference
- TrendMomentumPIT signal-timing & symbol complementarity comparison
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from research.eval_v2.inference import (
    benjamini_hochberg_family,
    dependence_aware_inference,
)
from research.eval_v2.matching import match_controls_v2
from research.technical_patterns_2026_12.fixed_r_execution import build_exchange_timeline
from research.external_mr_validation_2026_12.mr_cleanroom import (
    attempt_mr_entry,
    build_symbol_cache,
    compute_mr_features,
    default_mr_config,
    simulate_mr_exit,
)

PANEL_PATH = ROOT / "external" / "nse_archive" / "clean_panel_execution_v2.parquet"
OUT_DIR = ROOT / "results" / "research" / "external_mr_validation_2026_12"
START_DT = pd.Timestamp("2022-01-01")
END_DT = pd.Timestamp("2026-10-30")
WARMUP_DT = pd.Timestamp("2020-06-01")
STRATEGIES = ("M1_RSI2", "M2_3DOWN", "M3_BBLOW")
EXIT_MODES = ("MR5_10", "RR2_20", "RR3_40")
COOLDOWN_SESS = 10


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_benchmark_regime(timeline_dates: List[pd.Timestamp]) -> pd.DataFrame:
    client = MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=4000)
    b = pd.DataFrame(
        list(client["stock_scanner"]["benchmark_ohlcv"].find({"symbol": "^CRSLDX"}, {"_id": 0, "date": 1, "close": 1}))
    )
    client.close()
    if b.empty:
        raise RuntimeError("Missing ^CRSLDX benchmark in local MongoDB stock_scanner.benchmark_ohlcv")
    b["date"] = pd.to_datetime(b["date"])
    b = b.drop_duplicates("date", keep="last").sort_values("date").reset_index(drop=True)
    b["sma200"] = b["close"].rolling(200, min_periods=200).mean()
    b["bench_bull"] = (b["close"] >= b["sma200"]).fillna(False)
    return b.set_index("date")[["close", "sma200", "bench_bull"]]


def _cooldown_select(indices: np.ndarray, global_sess: np.ndarray, cooldown: int) -> np.ndarray:
    if len(indices) == 0:
        return np.array([], dtype=np.int64)
    chosen = []
    last_s = -10**9
    for idx in indices:
        s = int(global_sess[idx])
        if s - last_s >= cooldown:
            chosen.append(idx)
            last_s = s
    return np.array(chosen, dtype=np.int64)


def _compute_tm_pit_exposure(frames: Dict[str, pd.DataFrame], bench_series: pd.Series, tl_dates: List[pd.Timestamp]) -> Dict[pd.Timestamp, Dict[str, Any]]:
    """Compute historical monthly TrendMomentumPIT candidate pool and Top-15 symbols (causal, no outcomes)."""
    tm = TrendMomentumPITStrategy(config=default_mr_config(), benchmark=bench_series, use_regime=True)
    # Build month-end decision dates in 2022-01-01 .. 2026-10-30
    in_win = [d for d in tl_dates if START_DT <= d <= END_DT]
    month_ends = []
    for i, d in enumerate(in_win):
        if i + 1 == len(in_win) or in_win[i + 1].month != d.month:
            month_ends.append(d)

    # Precompute TrendMomentumPIT indicators per eligible symbol in batches
    # Reuse native compute_indicators once per symbol
    tm_ind: Dict[str, pd.DataFrame] = {}
    for sym, df in frames.items():
        if len(df) >= 226 and float(df["adt50m"].max() if df["adt50m"].notna().any() else 0.0) >= 1e8:
            sub = df[["date", "open", "high", "low", "close", "volume", "turnover", "series", "raw_close", "price_adjustment_factor"]].copy()
            ind = tm.compute_indicators(sub)
            if not ind.empty:
                tm_ind[sym] = ind.set_index("date", drop=False)

    monthly_state: Dict[pd.Timestamp, Dict[str, Any]] = {}
    for dt in month_ends:
        is_bear = tm.regime_below(dt)
        if is_bear:
            monthly_state[dt] = {"bull": False, "eligible": set(), "top15": set()}
            continue
        cands = []
        for sym, ind in tm_ind.items():
            if dt not in ind.index:
                continue
            r = ind.loc[dt]
            if (
                str(r["series"]) == "EQ"
                and float(r["adt50m"]) >= 1.0e8
                and float(r["raw_close"]) >= 10.0
                and int(r["hist_n"]) >= 226
                and float(r["close"]) >= 1.03 * float(r["ema100"])
                and int(r["supertrend_dir"]) == 1
                and pd.notna(r["mom_6m"])
            ):
                cands.append((sym, float(r["mom_6m"]), float(r["adt50m"])))
        cands.sort(key=lambda x: (x[1], x[2]), reverse=True)
        elig_set = {x[0] for x in cands}
        top15_set = {x[0] for x in cands[:15]}
        monthly_state[dt] = {"bull": True, "eligible": elig_set, "top15": top15_set}
    return monthly_state


def _summarize_trades(
    df_arm: pd.DataFrame,
    sig_count_raw: int,
    sig_count_cd: int,
    strat_name: str,
    exit_mode: str,
    tier: str,
    slip_mult: float,
    horizon_d: int,
) -> Dict[str, Any]:
    """Compute complete evaluation metrics & dependence-aware inference from saved trade rows."""
    filled_entry = df_arm[df_arm["entry_status"] == "FILLED"]
    mature = df_arm[df_arm["status"] == "FILLED"].copy()
    censored = df_arm[df_arm["status"].astype(str).str.startswith("CENSORED")].copy()
    quarantined = df_arm[df_arm["status"].isin(["MISSING_HELD_BAR", "NON_EQ_HELD_BAR", "UNVERIFIED_ACTION", "FRACTIONAL_ENTITLEMENT", "BAD_EXIT_BAR"])].copy()

    n_mature = int(len(mature))
    base_row: Dict[str, Any] = {
        "tier": tier,
        "slip_mult": slip_mult,
        "strategy": strat_name,
        "exit_mode": exit_mode,
        "raw_trigger_bars": int(sig_count_raw),
        "intended_signals_cd10": int(sig_count_cd),
        "filled_entries": int(len(filled_entry)),
        "failed_entries": int(sig_count_cd - len(filled_entry)),
        "entry_fill_rate_pct": round(100.0 * len(filled_entry) / sig_count_cd, 2) if sig_count_cd else 0.0,
        "censored_n": int(len(censored)),
        "quarantined_n": int(len(quarantined)),
        "mature_trades": n_mature,
    }
    if n_mature == 0:
        return base_row

    # Rejection breakdown
    rej_counts = df_arm.loc[df_arm["entry_status"] != "FILLED", "entry_status"].value_counts().to_dict()
    base_row["fail_gap_cap"] = int(rej_counts.get("GAP_CAP", 0))
    base_row["fail_stop_gt_cap"] = int(rej_counts.get("STOP_GT_CAP", 0))
    base_row["fail_invalid_r"] = int(rej_counts.get("INVALID_R", 0))
    base_row["fail_participation"] = int(rej_counts.get("PARTICIPATION", 0))
    base_row["fail_missing_eq"] = int(rej_counts.get("MISSING_EXCHANGE_BAR", 0) + rej_counts.get("NON_EQ_ENTRY", 0))

    pct_gt8 = float(mature["gt_8pct_stop"].mean() * 100.0)
    net_r = mature["net_r"].to_numpy(float)
    gross_r = mature["gross_r"].to_numpy(float)
    net_pct = mature["net_pct"].to_numpy(float)
    gross_pct = mature["gross_pct"].to_numpy(float)
    pnl = mature["net_pnl"].to_numpy(float)

    wins = pnl[pnl > 0]
    losses = pnl[pnl < 0]
    pf = float(wins.sum() / abs(losses.sum())) if len(losses) and abs(losses.sum()) > 0 else np.inf
    win_rate = float((pnl > 0).mean() * 100.0)
    win_r_rate = float((net_r > 0).mean() * 100.0)

    turnover_rs = float((mature["entry_notional"] + mature["shares_at_exit_analytic"] * mature["exit_nominal_fill"]).sum())
    cost_rs = float((mature["gross_pnl"] - mature["net_pnl"]).sum())

    # Issuer concentration & ex-Top-1/3/5 sensitivity
    iss_pnl = mature.groupby("symbol")["net_pnl"].sum().sort_values(ascending=False)
    tot_pnl = float(pnl.sum())
    top1_sym = str(iss_pnl.index[0]) if len(iss_pnl) else ""
    top1_sh = float(iss_pnl.iloc[0] / tot_pnl * 100.0) if (tot_pnl > 0 and len(iss_pnl) >= 1) else np.nan
    top3_sh = float(iss_pnl.iloc[:3].sum() / tot_pnl * 100.0) if (tot_pnl > 0 and len(iss_pnl) >= 3) else np.nan
    top5_sh = float(iss_pnl.iloc[:5].sum() / tot_pnl * 100.0) if (tot_pnl > 0 and len(iss_pnl) >= 5) else np.nan

    def _ex_top(k: int) -> Tuple[float, float]:
        drop_syms = set(iss_pnl.index[:k])
        sub = mature[~mature["symbol"].isin(drop_syms)]
        if sub.empty:
            return np.nan, np.nan
        return float(sub["net_r"].mean()), float(sub["net_pct"].mean())

    ex1_r, ex1_pct = _ex_top(1)
    ex3_r, ex3_pct = _ex_top(3)
    ex5_r, ex5_pct = _ex_top(5)

    # Annual & Regime stability
    yr_means = {}
    yr_min_n = 999999
    yr_pos_cnt = 0
    for yr in (2022, 2023, 2024, 2025, 2026):
        sub_y = mature[mature["year"] == yr]
        yr_min_n = min(yr_min_n, int(len(sub_y)))
        ym = float(sub_y["net_r"].mean()) if len(sub_y) else np.nan
        yr_means[f"y{yr}_n"] = int(len(sub_y))
        yr_means[f"y{yr}_net_r"] = round(ym, 4) if np.isfinite(ym) else np.nan
        yr_means[f"y{yr}_net_pct"] = round(float(sub_y["net_pct"].mean()), 3) if len(sub_y) else np.nan
        if np.isfinite(ym) and ym > 0:
            yr_pos_cnt += 1

    bull_sub = mature[mature["bench_bull"] == True]
    bear_sub = mature[mature["bench_bull"] == False]

    # Dependence-aware inference across issuer and horizon_block
    inf_r = dependence_aware_inference(
        values=net_r,
        horizon_d=horizon_d,
        sess_idx=mature["global_sig_sess"].to_numpy(np.int64),
        symbols=mature["symbol"].to_numpy(),
        n_boot=1000,
        seed=42,
        min_clusters=15,
    )
    inf_pct = dependence_aware_inference(
        values=net_pct,
        horizon_d=horizon_d,
        sess_idx=mature["global_sig_sess"].to_numpy(np.int64),
        symbols=mature["symbol"].to_numpy(),
        n_boot=1000,
        seed=142,
        min_clusters=15,
    )

    # Overlap / streak sensitivity check
    streak_sub = mature[mature["is_streak_start"] == True]
    cd40_sub = mature[mature["is_cd40"] == True]

    base_row.update({
        "gt_8pct_stop_share": round(pct_gt8, 1),
        "med_stop_pct": round(float(mature["stop_pct"].median() * 100.0), 2),
        "gross_mean_pct": round(float(np.mean(gross_pct)), 3),
        "gross_med_pct": round(float(np.median(gross_pct)), 3),
        "net_mean_pct": round(float(np.mean(net_pct)), 3),
        "net_med_pct": round(float(np.median(net_pct)), 3),
        "gross_mean_r": round(float(np.mean(gross_r)), 4),
        "net_mean_r": round(float(np.mean(net_r)), 4),
        "net_med_r": round(float(np.median(net_r)), 4),
        "win_rate_pct": round(win_rate, 2),
        "win_r_pct": round(win_r_rate, 2),
        "profit_factor": round(pf, 3),
        "mean_hold_sess": round(float(mature["hold_sessions"].mean()), 2),
        "med_hold_sess": round(float(mature["hold_sessions"].median()), 1),
        "mean_mae_pct": round(float(mature["mae_pct"].mean()), 2),
        "med_mae_pct": round(float(mature["mae_pct"].median()), 2),
        "mean_mfe_pct": round(float(mature["mfe_pct"].mean()), 2),
        "med_mfe_pct": round(float(mature["mfe_pct"].median()), 2),
        "pct_mfe_ge_2r": round(float(mature["hit_2r_mfe"].mean() * 100.0), 2),
        "pct_mfe_ge_3r": round(float(mature["hit_3r_mfe"].mean() * 100.0), 2),
        "pct_target_exit": round(float(mature["exit_reason"].isin(["TARGET", "TARGET_GAP"]).mean() * 100.0), 2),
        "pct_sma5_exit": round(float(mature["exit_reason"].astype(str).str.startswith("SMA5").mean() * 100.0), 2),
        "pct_stop_exit": round(float(mature["exit_reason"].astype(str).str.startswith("STOP").mean() * 100.0), 2),
        "pct_time_exit": round(float(mature["exit_reason"].astype(str).str.startswith("TIME").mean() * 100.0), 2),
        "pct_gap_stop": round(float(mature["gap_loss"].mean() * 100.0), 2),
        "pct_ambiguous": round(float(mature["ambiguous"].mean() * 100.0), 2),
        "deferred_lock_n": int((mature["circuit_deferred_days"] > 0).sum()),
        "total_turnover_rs": round(turnover_rs, 0),
        "total_cost_rs": round(cost_rs, 0),
        "mean_cost_burden_pct": round(float(mature["cost_burden_pct"].mean()), 3),
        "tot_net_pnl_rs": round(tot_pnl, 1),
        "top1_issuer": top1_sym,
        "top1_pnl_share_pct": round(top1_sh, 1) if np.isfinite(top1_sh) else np.nan,
        "top3_pnl_share_pct": round(top3_sh, 1) if np.isfinite(top3_sh) else np.nan,
        "top5_pnl_share_pct": round(top5_sh, 1) if np.isfinite(top5_sh) else np.nan,
        "ex_top1_net_r": round(ex1_r, 4) if np.isfinite(ex1_r) else np.nan,
        "ex_top3_net_r": round(ex3_r, 4) if np.isfinite(ex3_r) else np.nan,
        "ex_top5_net_r": round(ex5_r, 4) if np.isfinite(ex5_r) else np.nan,
        "ex_top3_net_pct": round(ex3_pct, 3) if np.isfinite(ex3_pct) else np.nan,
        "ex_top5_net_pct": round(ex5_pct, 3) if np.isfinite(ex5_pct) else np.nan,
        "bull_n": int(len(bull_sub)),
        "bull_net_r": round(float(bull_sub["net_r"].mean()), 4) if len(bull_sub) else np.nan,
        "bear_n": int(len(bear_sub)),
        "bear_net_r": round(float(bear_sub["net_r"].mean()), 4) if len(bear_sub) else np.nan,
        "yr_min_n": yr_min_n,
        "yr_pos_cnt": yr_pos_cnt,
        "r_ci_lo": round(float(inf_r["ci_lo"]), 4) if np.isfinite(inf_r["ci_lo"]) else np.nan,
        "r_ci_hi": round(float(inf_r["ci_hi"]), 4) if np.isfinite(inf_r["ci_hi"]) else np.nan,
        "r_p_val": round(float(inf_r["p_val"]), 6) if np.isfinite(inf_r["p_val"]) else np.nan,
        "r_inf_valid": bool(inf_r["inference_valid"]),
        "pct_ci_lo": round(float(inf_pct["ci_lo"]), 3) if np.isfinite(inf_pct["ci_lo"]) else np.nan,
        "pct_ci_hi": round(float(inf_pct["ci_hi"]), 3) if np.isfinite(inf_pct["ci_hi"]) else np.nan,
        "streak_start_n": int(len(streak_sub)),
        "streak_start_net_r": round(float(streak_sub["net_r"].mean()), 4) if len(streak_sub) else np.nan,
        "cd40_n": int(len(cd40_sub)),
        "cd40_net_r": round(float(cd40_sub["net_r"].mean()), 4) if len(cd40_sub) else np.nan,
        **yr_means,
    })
    return base_row


def main() -> None:
    t0 = time.time()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cols = [
        "symbol", "date", "series", "open", "high", "low", "close",
        "volume", "turnover", "raw_open", "raw_high", "raw_low", "raw_close",
        "price_adjustment_factor", "share_action_verified",
    ]
    print("[1/6] Loading clean_panel_execution_v2.parquet (>= 2020-06-01 warmup)...", flush=True)
    panel = pd.read_parquet(PANEL_PATH, columns=cols)
    panel = panel[(panel["date"] >= WARMUP_DT) & (panel["date"] <= END_DT)].copy()
    tl = build_exchange_timeline(panel["date"].unique())
    tl_dates = tl["dates"]
    bench_df = _load_benchmark_regime(tl_dates)

    print(f"[2/6] Computing causal MR features across {panel['symbol'].nunique()} symbols...", flush=True)
    frames: Dict[str, pd.DataFrame] = {}
    caches: Dict[str, Dict[str, Any]] = {}
    sig_col_map = {"M1_RSI2": "m1_sig", "M2_3DOWN": "m2_sig", "M3_BBLOW": "m3_sig"}

    # Containers per tier
    raw_trigger_counts = {tier: {s: 0 for s in STRATEGIES} for tier in ("10CR", "3CR")}
    raw_keys_map: Dict[Tuple[str, str], set] = {(t, s): set() for t in ("10CR", "3CR") for s in STRATEGIES}
    cd_keys_map: Dict[Tuple[str, str], set] = {(t, s): set() for t in ("10CR", "3CR") for s in STRATEGIES}
    signals_list: Dict[str, List[Dict[str, Any]]] = {"10CR": [], "3CR": []}
    elig_parts_10cr: List[pd.DataFrame] = []
    elig_parts_3cr: List[pd.DataFrame] = []

    date_to_g = {d: i for i, d in enumerate(tl_dates)}
    bench_bull_map = bench_df["bench_bull"].to_dict()

    for idx_sym, (sym, g) in enumerate(panel.groupby("symbol", sort=False)):
        if len(g) < 226:
            continue
        d = compute_mr_features(g)
        frames[sym] = d
        caches[sym] = build_symbol_cache(d, tl)
        dates_s = pd.to_datetime(d["date"])
        g_idx_arr = np.array([date_to_g[dt] for dt in dates_s], dtype=np.int64)
        in_win = (dates_s >= START_DT) & (dates_s <= END_DT)
        fin_cov = (
            np.isfinite(d["atr14_pct"])
            & np.isfinite(d["log_adt50m"])
            & np.isfinite(d["ret_63"])
            & np.isfinite(d["dist_sma200"])
            & np.isfinite(d["sma5"])
            & np.isfinite(d["stop_adjusted_2p5atr"])
            & (d["stop_adjusted_2p5atr"] > 0)
        )
        base_elig = (
            in_win.to_numpy(bool)
            & (d["series"].astype(str).to_numpy() == "EQ")
            & (d["raw_close"].to_numpy(float) >= 10.0)
            & (d["hist_n"].to_numpy() >= 226)
            & fin_cov.to_numpy(bool)
        )
        elig_3 = base_elig & (d["adt50m"].to_numpy(float) >= 3.0e7)
        elig_10 = elig_3 & (d["adt50m"].to_numpy(float) >= 1.0e8)

        # Save trend-eligible snapshots for matching (requires c > sma200; M2 checks uptrend on merge/pool)
        m_pool_3 = elig_3 & (d["close"].to_numpy(float) > d["sma200"].to_numpy(float))
        if m_pool_3.any():
            sub_e = d.loc[m_pool_3, ["symbol", "date", "adt50m", "log_adt50m", "atr14_pct", "ret_63", "dist_sma200", "uptrend", "stop_adjusted_2p5atr"]].copy()
            sub_e["signal_i"] = np.flatnonzero(m_pool_3)
            elig_parts_3cr.append(sub_e)
            sub_e10 = sub_e[d.loc[m_pool_3, "adt50m"].to_numpy(float) >= 1.0e8]
            if not sub_e10.empty:
                elig_parts_10cr.append(sub_e10)

        for tier, e_mask in (("10CR", elig_10), ("3CR", elig_3)):
            if not e_mask.any():
                continue
            for st_name, col_sig in sig_col_map.items():
                s_raw = e_mask & d[col_sig].to_numpy(bool)
                if not s_raw.any():
                    continue
                raw_pos = np.flatnonzero(s_raw)
                raw_trigger_counts[tier][st_name] += len(raw_pos)
                for p in raw_pos:
                    dt_p = pd.Timestamp(dates_s.iloc[p])
                    raw_keys_map[(tier, st_name)].add((sym, dt_p))
                    gp = int(g_idx_arr[p])
                    for off in range(COOLDOWN_SESS):
                        if gp + off < len(tl_dates):
                            cd_keys_map[(tier, st_name)].add((sym, tl_dates[gp + off]))
                cd_pos = _cooldown_select(raw_pos, g_idx_arr, COOLDOWN_SESS)
                cd40_pos = set(_cooldown_select(raw_pos, g_idx_arr, 40).tolist())
                sig_vec = d[col_sig].to_numpy(bool)
                for p in cd_pos:
                    dt_p = pd.Timestamp(dates_s.iloc[p])
                    is_streak = bool(p == 0 or not sig_vec[p - 1])
                    signals_list[tier].append({
                        "signal_id": f"{st_name}|{sym}|{dt_p.strftime('%Y-%m-%d')}",
                        "tier": tier,
                        "strategy": st_name,
                        "symbol": sym,
                        "signal_date": dt_p,
                        "signal_i": int(p),
                        "global_sig_sess": int(g_idx_arr[p]),
                        "year": int(dt_p.year),
                        "bench_bull": bool(bench_bull_map.get(dt_p, False)),
                        "stop_adjusted": float(d["stop_adjusted_2p5atr"].iloc[p]),
                        "atr14_pct": float(d["atr14_pct"].iloc[p]),
                        "log_adt50m": float(d["log_adt50m"].iloc[p]),
                        "adt50m": float(d["adt50m"].iloc[p]),
                        "ret_63": float(d["ret_63"].iloc[p]),
                        "dist_sma200": float(d["dist_sma200"].iloc[p]),
                        "is_streak_start": is_streak,
                        "is_cd40": int(p) in cd40_pos,
                    })

    elig_3cr = pd.concat(elig_parts_3cr, ignore_index=True)
    elig_3cr["match_date"] = pd.to_datetime(elig_3cr["date"])
    elig_10cr = pd.concat(elig_parts_10cr, ignore_index=True)
    elig_10cr["match_date"] = pd.to_datetime(elig_10cr["date"])

    cfg = default_mr_config()
    strat_base = TrendMomentumPITStrategy(config=cfg, cost_mult=1.0)
    strat_2x = TrendMomentumPITStrategy(config=cfg, cost_mult=2.0)

    print(f"[3/6] Simulating trades: 10CR signals={len(signals_list['10CR'])}, 3CR signals={len(signals_list['3CR'])}...", flush=True)

    all_trade_rows: List[Dict[str, Any]] = []
    summary_rows: List[Dict[str, Any]] = []
    horizon_map = {"MR5_10": 10, "RR2_20": 20, "RR3_40": 40}

    for tier, slip_mult, strat_obj in (("10CR", 1.0, strat_base), ("10CR", 2.0, strat_2x), ("3CR", 1.0, strat_base)):
        sig_df_tier = pd.DataFrame(signals_list[tier])
        tier_rows: List[Dict[str, Any]] = []
        for rec in sig_df_tier.to_dict("records"):
            sym = rec["symbol"]
            d = frames[sym]
            sc = caches[sym]
            ent = attempt_mr_entry(d, rec, tl, strat_obj, cfg, max_stop_pct=0.25, cache=sc)
            for mode in EXIT_MODES:
                out = simulate_mr_exit(d, int(rec["signal_i"]), ent, mode, tl, strat_obj, cfg, cache=sc)
                row = {
                    **rec,
                    "slip_mult": slip_mult,
                    "exit_mode": mode,
                    "entry_status": ent["status"],
                    "entry_date": ent.get("entry_date", pd.NaT),
                    "entry_fill": ent.get("entry_fill", np.nan),
                    "entry_shares": ent.get("shares", np.nan),
                    "entry_notional": ent.get("notional", np.nan),
                    "raw_entry_notional": ent.get("raw_entry_notional", np.nan),
                    "buy_fee": ent.get("buy_fee", np.nan),
                    "buy_slippage": ent.get("buy_slippage", np.nan),
                    "stop_pct": ent.get("stop_pct", np.nan),
                    "gt_8pct_stop": ent.get("gt_8pct_stop", False),
                    "initial_r": ent.get("initial_r", np.nan),
                    **out,
                }
                tier_rows.append(row)
        df_tier = pd.DataFrame(tier_rows)
        if tier == "10CR" and slip_mult == 1.0:
            df_tier.to_parquet(OUT_DIR / "trade_ledger_10cr_base.parquet", index=False)
            # Also save compact CSV for deliverables
            compact_cols = [
                "signal_id", "strategy", "exit_mode", "symbol", "signal_date", "entry_date", "exit_date",
                "entry_status", "status", "exit_reason", "hold_sessions", "stop_pct", "gt_8pct_stop",
                "gross_pct", "net_pct", "gross_r", "net_r", "cost_burden_pct", "mae_pct", "mfe_pct",
                "hit_2r_mfe", "hit_3r_mfe", "bench_bull", "year", "is_streak_start",
            ]
            df_tier[compact_cols].to_csv(OUT_DIR / "compact_trade_ledger_10cr.csv", index=False)

        for st_name in STRATEGIES:
            for mode in EXIT_MODES:
                sub = df_tier[(df_tier["strategy"] == st_name) & (df_tier["exit_mode"] == mode)]
                summary_rows.append(
                    _summarize_trades(
                        sub,
                        sig_count_raw=raw_trigger_counts[tier][st_name],
                        sig_count_cd=int(len(sig_df_tier[sig_df_tier["strategy"] == st_name])),
                        strat_name=st_name,
                        exit_mode=mode,
                        tier=tier,
                        slip_mult=slip_mult,
                        horizon_d=horizon_map[mode],
                    )
                )
        all_trade_rows.append(df_tier)

    # Apply Benjamini-Hochberg across primary 9 hypotheses (10CR base) and across robustness subsets
    summary_df = pd.DataFrame(summary_rows)
    summary_df = benjamini_hochberg_family(summary_df, family_cols=["tier", "slip_mult"], p_col="r_p_val", out_col="bh_q")
    summary_df.to_csv(OUT_DIR / "strategy_comparison.csv", index=False)

    print("[4/6] Running strict causal matched-control comparison on 10CR base...", flush=True)
    sig_10cr_df = pd.DataFrame(signals_list["10CR"])
    sig_10cr_df["match_date"] = pd.to_datetime(sig_10cr_df["signal_date"])
    df_10cr_base = all_trade_rows[0]

    # Lookup map of treated (signal_id, exit_mode) -> outcome row
    t_lookup = {}
    for r in df_10cr_base.to_dict("records"):
        t_lookup[(r["signal_id"], r["exit_mode"])] = r

    matched_summary_rows = []
    # Cache control executions by (symbol, signal_date, exit_mode)
    ctrl_sim_cache: Dict[Tuple[str, pd.Timestamp], Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]] = {}

    for st_name in STRATEGIES:
        tr_st = sig_10cr_df[sig_10cr_df["strategy"] == st_name].copy()
        pool = elig_10cr if st_name in ("M1_RSI2", "M3_BBLOW") else elig_10cr[elig_10cr["uptrend"] == True].copy()
        mres = match_controls_v2(
            sig_df=tr_st,
            elig_df=pool,
            match_cols=["match_date"],
            raw_treatment_keys=raw_keys_map[("10CR", st_name)],
            cooldown_keys=cd_keys_map[("10CR", st_name)],
            distance_cols=["atr14_pct", "log_adt50m", "ret_63", "dist_sma200"],
            z_calipers={"atr14_pct": 0.50, "log_adt50m": 0.50, "ret_63": 0.50, "dist_sma200": 0.50},
            k_neighbors=1,
            balance_cols=["atr14_pct", "log_adt50m", "ret_63", "dist_sma200"],
            smd_threshold=0.10,
            date_col_sig="signal_date",
            date_col_elig="date",
            pair_materialize_limit=500_000,
        )
        t_pair_df = mres["t_pair_df"]
        c_pair_df = mres["c_pair_df"]
        bal_ok = bool(mres["balance"]["all_abs_smd_lt_threshold"])
        max_smd = float(mres["balance"]["max_abs_smd"])
        cov_pct = float(mres["coverage_pct"])

        # Simulate each unique control signal across all 3 exits
        for r_c in c_pair_df.itertuples(index=False):
            ck = (str(r_c.symbol), pd.Timestamp(r_c.date))
            if ck not in ctrl_sim_cache:
                dc = frames[ck[0]]
                sc_c = caches[ck[0]]
                rec_c = {"symbol": ck[0], "signal_i": int(r_c.signal_i), "signal_date": ck[1], "stop_adjusted": float(r_c.stop_adjusted_2p5atr)}
                ent_c = attempt_mr_entry(dc, rec_c, tl, strat_base, cfg, max_stop_pct=0.25, cache=sc_c)
                outs_c = {m: simulate_mr_exit(dc, int(r_c.signal_i), ent_c, m, tl, strat_base, cfg, cache=sc_c) for m in EXIT_MODES}
                ctrl_sim_cache[ck] = (ent_c, outs_c)

        t_sids = t_pair_df["signal_id"].tolist()
        t_syms = t_pair_df["symbol"].tolist()
        t_gsess = t_pair_df["global_sig_sess"].tolist()
        c_syms = c_pair_df["symbol"].tolist()
        c_dates = [pd.Timestamp(x) for x in c_pair_df["date"]]

        for mode in EXIT_MODES:
            paired_diffs_r = []
            paired_diffs_pct = []
            tr_vals_r = []
            ct_vals_r = []
            pair_syms = []
            pair_ctrl_syms = []
            pair_gsess = []
            both_filled_n = 0
            for sid, tsym, tgs, csym, cdt in zip(t_sids, t_syms, t_gsess, c_syms, c_dates):
                tr_out = t_lookup[(sid, mode)]
                _, outs_c = ctrl_sim_cache[(str(csym), cdt)]
                ct_out = outs_c[mode]
                if tr_out["status"] == "FILLED" and ct_out["status"] == "FILLED":
                    both_filled_n += 1
                    dr = float(tr_out["net_r"] - ct_out["net_r"])
                    dp = float(tr_out["net_pct"] - ct_out["net_pct"])
                    paired_diffs_r.append(dr)
                    paired_diffs_pct.append(dp)
                    tr_vals_r.append(float(tr_out["net_r"]))
                    ct_vals_r.append(float(ct_out["net_r"]))
                    pair_syms.append(str(tsym))
                    pair_ctrl_syms.append(str(csym))
                    pair_gsess.append(int(tgs))

            if both_filled_n:
                inf_diff = dependence_aware_inference(
                    values=np.array(paired_diffs_r, dtype=float),
                    horizon_d=horizon_map[mode],
                    sess_idx=np.array(pair_gsess, dtype=np.int64),
                    symbols=np.array(pair_syms),
                    control_symbols=np.array(pair_ctrl_syms),
                    n_boot=1000,
                    seed=77,
                    min_clusters=15,
                )
            else:
                inf_diff = {"ci_lo": np.nan, "ci_hi": np.nan, "p_val": np.nan, "inference_valid": False}

            matched_summary_rows.append({
                "strategy": st_name,
                "exit_mode": mode,
                "total_signals": int(len(tr_st)),
                "matched_signals": int(mres["matched_n"]),
                "match_cov_pct": round(cov_pct, 2),
                "max_abs_smd": round(max_smd, 4) if np.isfinite(max_smd) else np.nan,
                "balance_ok": bal_ok,
                "unique_controls": int(mres["unique_controls"]),
                "paired_both_mature": both_filled_n,
                "treated_paired_net_r": round(float(np.mean(tr_vals_r)), 4) if both_filled_n else np.nan,
                "control_paired_net_r": round(float(np.mean(ct_vals_r)), 4) if both_filled_n else np.nan,
                "diff_net_r": round(float(np.mean(paired_diffs_r)), 4) if both_filled_n else np.nan,
                "diff_net_pct": round(float(np.mean(paired_diffs_pct)), 3) if both_filled_n else np.nan,
                "diff_ci_lo": round(float(inf_diff["ci_lo"]), 4) if np.isfinite(inf_diff["ci_lo"]) else np.nan,
                "diff_ci_hi": round(float(inf_diff["ci_hi"]), 4) if np.isfinite(inf_diff["ci_hi"]) else np.nan,
                "diff_p_val": round(float(inf_diff["p_val"]), 6) if np.isfinite(inf_diff["p_val"]) else np.nan,
            })

    matched_df = pd.DataFrame(matched_summary_rows)
    matched_df = benjamini_hochberg_family(matched_df, family_cols=None, p_col="diff_p_val", out_col="diff_bh_q")
    matched_df.to_csv(OUT_DIR / "matched_control_comparison.csv", index=False)

    print("[5/6] Evaluating TrendMomentumPIT exposure & signal timing complementarity...", flush=True)
    tm_monthly = _compute_tm_pit_exposure(frames, bench_df["close"], tl_dates)
    me_dates = sorted(tm_monthly.keys())
    # Map every trading session in 2022..2026 to the active latest completed month-end
    me_arr = np.array(me_dates, dtype="datetime64[ns]")
    comp_rows = []
    for st_name in STRATEGIES:
        sub_s = sig_10cr_df[sig_10cr_df["strategy"] == st_name]
        in_tm_elig = 0
        in_tm_top15 = 0
        bull_signals = 0
        bear_signals = 0
        eligible_sym_set = set(sub_s["symbol"])
        for r_s in sub_s.itertuples(index=False):
            dt_np = np.datetime64(r_s.signal_date)
            pos = int(np.searchsorted(me_arr, dt_np, side="right")) - 1
            if pos >= 0:
                st_me = tm_monthly[me_dates[pos]]
                if r_s.symbol in st_me["eligible"]:
                    in_tm_elig += 1
                if r_s.symbol in st_me["top15"]:
                    in_tm_top15 += 1
            if r_s.bench_bull:
                bull_signals += 1
            else:
                bear_signals += 1
        # Monthly unique symbols vs TM monthly unique symbols
        all_tm_top15_syms = set().union(*(v["top15"] for v in tm_monthly.values())) if tm_monthly else set()
        all_tm_elig_syms = set().union(*(v["eligible"] for v in tm_monthly.values())) if tm_monthly else set()
        comp_rows.append({
            "strategy": st_name,
            "intended_signals_10cr": int(len(sub_s)),
            "unique_symbols": len(eligible_sym_set),
            "bull_regime_share_pct": round(100.0 * bull_signals / len(sub_s), 1) if len(sub_s) else 0.0,
            "bear_regime_share_pct": round(100.0 * bear_signals / len(sub_s), 1) if len(sub_s) else 0.0,
            "overlap_prior_me_tm_eligible_pct": round(100.0 * in_tm_elig / len(sub_s), 2) if len(sub_s) else 0.0,
            "overlap_prior_me_tm_top15_pct": round(100.0 * in_tm_top15 / len(sub_s), 2) if len(sub_s) else 0.0,
            "sym_jaccard_vs_tm_top15_universe": round(len(eligible_sym_set & all_tm_top15_syms) / max(len(eligible_sym_set | all_tm_top15_syms), 1), 3),
            "sym_jaccard_vs_tm_elig_universe": round(len(eligible_sym_set & all_tm_elig_syms) / max(len(eligible_sym_set | all_tm_elig_syms), 1), 3),
        })
    comp_df = pd.DataFrame(comp_rows)
    comp_df.to_csv(OUT_DIR / "complementarity_timing_overlap.csv", index=False)

    print("[6/6] Evaluating frozen advancement gates & writing manifest...", flush=True)
    # Attach matched control columns onto primary 10CR base rows for gate verdict
    merged_gates = summary_df[(summary_df["tier"] == "10CR") & (summary_df["slip_mult"] == 1.0)].merge(
        matched_df[["strategy", "exit_mode", "match_cov_pct", "max_abs_smd", "balance_ok", "diff_net_r", "diff_ci_lo", "diff_p_val", "diff_bh_q"]],
        on=["strategy", "exit_mode"],
        how="left",
    )
    # Also join 2x slippage and 3CR sensitivity
    s2x = summary_df[(summary_df["tier"] == "10CR") & (summary_df["slip_mult"] == 2.0)][["strategy", "exit_mode", "net_mean_r", "net_mean_pct"]].rename(
        columns={"net_mean_r": "slip2x_net_r", "net_mean_pct": "slip2x_net_pct"}
    )
    s3cr = summary_df[(summary_df["tier"] == "3CR") & (summary_df["slip_mult"] == 1.0)][["strategy", "exit_mode", "mature_trades", "net_mean_r", "net_mean_pct"]].rename(
        columns={"mature_trades": "r3cr_mature", "net_mean_r": "r3cr_net_r", "net_mean_pct": "r3cr_net_pct"}
    )
    merged_gates = merged_gates.merge(s2x, on=["strategy", "exit_mode"]).merge(s3cr, on=["strategy", "exit_mode"])

    verdicts = []
    for r in merged_gates.itertuples(index=False):
        g_sample = r.mature_trades >= 100 and r.yr_min_n >= 15
        g_econ = r.net_mean_r > 0.05 and r.net_mean_pct > 0.25
        g_stat = r.r_inf_valid and np.isfinite(r.r_ci_lo) and r.r_ci_lo > 0 and np.isfinite(r.bh_q) and r.bh_q < 0.05
        g_ctrl = r.balance_ok and r.match_cov_pct >= 70.0 and np.isfinite(r.diff_net_r) and r.diff_net_r > 0.03 and np.isfinite(r.diff_ci_lo) and r.diff_ci_lo > 0 and r.diff_bh_q < 0.10
        g_rob = np.isfinite(r.slip2x_net_r) and r.slip2x_net_r > 0 and np.isfinite(r.r3cr_net_r) and r.r3cr_net_r > 0 and np.isfinite(r.ex_top3_net_r) and r.ex_top3_net_r > 0 and np.isfinite(r.ex_top5_net_r) and r.ex_top5_net_r > 0 and r.yr_pos_cnt >= 4 and (np.isfinite(r.bull_net_r) and r.bull_net_r > 0)
        passes_all = bool(g_sample and g_econ and g_stat and g_ctrl and g_rob)
        classification = "LIMITED GO" if passes_all else ("INCONCLUSIVE" if not g_sample else "NO GO")
        verdicts.append({
            "strategy": r.strategy,
            "exit_mode": r.exit_mode,
            "gate_sample": g_sample,
            "gate_econ": g_econ,
            "gate_stat": g_stat,
            "gate_ctrl": g_ctrl,
            "gate_robust": g_rob,
            "passes_2022_26_screening": passes_all,
            "classification": classification,
        })
    gates_df = pd.DataFrame(verdicts)
    gates_df.to_csv(OUT_DIR / "advancement_gates.csv", index=False)

    manifest = {
        "as_of_panel_end": str(END_DT.date()),
        "signal_window": [str(START_DT.date()), str(END_DT.date())],
        "warmup_start": str(WARMUP_DT.date()),
        "panel_path": str(PANEL_PATH.relative_to(ROOT)),
        "panel_sha256": _sha256(PANEL_PATH),
        "external_swing_py_sha256": _sha256(ROOT / "external" / "market-lab" / "lab" / "swing.py"),
        "external_features_py_sha256": _sha256(ROOT / "external" / "market-lab" / "lab" / "features.py"),
        "protocol_sha256": _sha256(ROOT / "research" / "external_mr_validation_2026_12" / "PROTOCOL.md"),
        "cleanroom_sha256": _sha256(ROOT / "research" / "external_mr_validation_2026_12" / "mr_cleanroom.py"),
        "any_passes_2022_26_screening": bool(gates_df["passes_2022_26_screening"].any()),
        "run_pre2022_historical_check": bool(gates_df["passes_2022_26_screening"].any()),
        "elapsed_seconds": round(time.time() - t0, 2),
    }
    (OUT_DIR / "run_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("DONE in", manifest["elapsed_seconds"], "s. Any passing hypothesis?", manifest["any_passes_2022_26_screening"], flush=True)


if __name__ == "__main__":
    main()
