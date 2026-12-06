"""Research-only paired entry timing. No strategy or production engine modifications."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from pymongo import MongoClient

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(Path(__file__).parent))
from nse_quant_lab.config import BacktestConfig
from nse_quant_lab.data_loader import load_pit_universe
from nse_quant_lab.fees import calc_buy_fees_exact, calc_sell_fees_exact
from nse_quant_lab.price_basis import nominal_price, previous_close
from nse_quant_lab.execution import is_locked_up
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from causal_pivots import detect_causal_pivots
from pattern_detectors import _build_alternating_contractions

PANEL = REPO / "external/nse_archive/clean_panel_execution_v2.parquet"
OUT = REPO / "results/research/technical_patterns_2026_12/phase1a_2_entry_timing"
WAIT = 40
ARMS = ("E00", "E01", "E02", "E03", "E04")
END = pd.Timestamp("2026-10-30")
START = pd.Timestamp("2007-01-01")


def config() -> BacktestConfig:
    return BacktestConfig(initial_capital=100_000.0, portfolio_size=15, max_open_positions=15,
        rebalance_hold_rank_buffer=1500, rebalance_frequency="MONTHLY", min_turnover_50d=0.0,
        min_price=0.0, slippage_pct=0.002, unaffordable_policy="TRY_NEXT", enforce_pit_universe=False,
        pit_top_n_liquidity=0, brokerage_per_order=0.0, dp_charge_sell=14.75,
        max_volume_participation_pct=0.10, deduct_annual_tax=True, tax_model="india_fy",
        execution_approach="APPROACH_3")


def benchmark() -> pd.Series:
    col = MongoClient("mongodb://localhost:27017/", serverSelectionTimeoutMS=3000)["stock_scanner"]["benchmark_ohlcv"]
    b = pd.DataFrame(list(col.find({"symbol": "^CRSLDX"}, {"_id": 0, "date": 1, "close": 1})))
    if b.empty:
        raise ValueError("Nifty 500 benchmark missing; production regime gate cannot be reproduced")
    b["date"] = pd.to_datetime(b["date"])
    return b.drop_duplicates("date", keep="last").sort_values("date").set_index("date")["close"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def prepare_indicators(uni: dict, cls, bench: pd.Series, cfg, timeline: list[pd.Timestamp]):
    strat = cls(config=cfg, benchmark=bench)
    ind = {}
    for sym, df in uni.items():
        v = strat.compute_indicators(df, cfg)
        if not v.empty:
            ind[sym] = v
    schedule = strat.get_rebalance_schedule(timeline, START, END, cfg)
    if len(schedule) != len(set(schedule.values())):
        raise AssertionError("Duplicate decision date in strategy schedule")
    return strat, ind, schedule


def candidate_signals(ind: dict, strat, schedule: dict, cfg, timeline: list[pd.Timestamp]) -> pd.DataFrame:
    ix = {d: i for i, d in enumerate(timeline)}
    rows, last = [], {}
    for ex, dec in sorted(schedule.items()):
        if ix[ex] != ix[dec] + 1:
            raise AssertionError("Nonadjacent strategy execution session")
        ranked = strat.select_entry_candidates(ind, dec, {}, cfg)
        assert ranked.index.is_unique
        for rank, sym in enumerate(ranked.head(15).index, 1):
            if sym in last and ix[dec] - last[sym] < 63:
                continue
            rows.append({"strategy": strat.name, "symbol": sym, "decision_date": dec,
                         "decision_idx": ix[dec], "selection_rank": rank, "planned_exec_date": ex})
            last[sym] = ix[dec]
    return pd.DataFrame(rows)


def formation_events(df: pd.DataFrame) -> pd.DataFrame:
    """Causal state/events on a local historical prefix+wait slice; no future success condition."""
    src = df.sort_values("date").reset_index(drop=True)
    n = len(src)
    piv = detect_causal_pivots(src, 5, 5)
    records = sorted(zip(piv.confirm_idx.astype(int), piv.pivot_idx.astype(int), piv.kind,
                         piv.price.astype(float)), key=lambda x: (x[0], x[1], x[2]))
    close = src.close.to_numpy(float)
    rows = []
    for t in range(15, n):
        visible = [p for p in records if p[0] <= t and p[1] >= t - 130]
        hs = sorted((p[1], p[0], p[3]) for p in visible if p[2] == "high")
        ls = sorted((p[1], p[0], p[3]) for p in visible if p[2] == "low")
        vcp = None
        if len(hs) >= 2 and len(ls) >= 2:
            waves = _build_alternating_contractions(hs, ls)
            if waves and len(waves) >= 2:
                w1, w2 = waves[0], waves[-1]
                if (15 <= t - w1[0][0] <= 130 and w2[2] <= .65 * w1[2]
                    and w2[2] <= .18 and w2[1][0] > w1[1][0]):
                    res = max(w[0][2] for w in waves[-2:])
                    low = w2[1][2]
                    last_high_i = waves[-1][0][0]
                    if res > low and not np.any(close[last_high_i + 1:t] > res):
                        vcp = (res, low, max(w[0][1] for w in waves[-2:]),
                               max(w[1][1] for w in waves[-2:]))
        formation = bool(vcp and close[t] < vcp[0] and close[t] > vcp[1])
        vb = bool(vcp and t > 0 and close[t] > vcp[0] and close[t - 1] <= vcp[0]
                  and max(vcp[2], vcp[3]) <= t - 1)
        tr = None
        if len(hs) >= 2 and len(ls) >= 2 and t > 0:
            h1, h2, l1, l2 = hs[-2], hs[-1], ls[-2], ls[-1]
            # Strict temporal interleaving; rejects disjoint pairs and same-index outside bars.
            if (h1[0] < l1[0] < h2[0] < l2[0] or l1[0] < h1[0] < l2[0] < h2[0]):
                su = (h2[2] - h1[2]) / (h2[0] - h1[0])
                sl = (l2[2] - l1[2]) / (l2[0] - l1[0])
                tol = .0008 * close[t - 1]
                up = h2[2] + su * (t - h2[0])
                lo = l2[2] + sl * (t - l2[0])
                up_prev = h2[2] + su * (t - 1 - h2[0])
                clear = True
                if h2[0] + 1 < t:
                    xs = np.arange(h2[0] + 1, t)
                    clear = bool(np.all(close[h2[0] + 1:t] <= h2[2] + su * (xs - h2[0])))
                if (su <= tol and sl >= -tol and su < sl and up > lo and clear
                    and max(h2[1], l2[1]) <= t - 1 and close[t] > up
                    and close[t - 1] <= up_prev):
                    tr = (up, lo)
        kind = "VCP+TRIANGLE" if vb and tr else "VCP" if vb else "TRIANGLE" if tr else None
        resistance = vcp[0] if vb else tr[0] if tr else np.nan
        low_ref = vcp[1] if vb else tr[1] if tr else np.nan
        rows.append({"i": t, "date": src.date.iloc[t], "formation": formation,
                     "formation_res": vcp[0] if vcp else np.nan,
                     "formation_low": vcp[1] if vcp else np.nan,
                     "breakout": kind, "breakout_res": resistance, "breakout_low": low_ref})
    return pd.DataFrame(rows).set_index("i") if rows else pd.DataFrame()


def first_trigger(src: pd.DataFrame, events: pd.DataFrame, t: int, arm: str) -> tuple[int | None, float, str]:
    close = src.close.to_numpy(float)
    low = src.low.to_numpy(float)
    ema20 = pd.Series(close).ewm(span=20, adjust=False, min_periods=20).mean().to_numpy()
    breakout_res = np.nan
    breakout_i = None
    for i in range(t, min(t + WAIT, len(src) - 1)):
        e = events.loc[i] if i in events.index else None
        if arm == "E00":
            return i, np.nan, "ORIGINAL"
        if arm == "E01" and e is not None and e.formation:
            return i, float(e.formation_low), "VCP_FORMATION"
        if arm in ("E02", "E03") and e is not None and isinstance(e.breakout, str):
            if arm == "E02":
                return i, float(e.breakout_low), e.breakout
            if not np.isfinite(breakout_res):
                breakout_res = float(e.breakout_res)
                breakout_i = i
        if arm == "E03" and np.isfinite(breakout_res):
            if close[i] < .97 * breakout_res:
                return None, breakout_res, "RETEST_INVALIDATED"
            if i > breakout_i and low[i] <= 1.02 * breakout_res and close[i] >= breakout_res:
                return i, breakout_res, "RETEST"
        if arm == "E04" and i > t and np.isfinite(ema20[i]) and low[i] <= ema20[i] <= close[i]:
            if np.any(close[t:i] > ema20[t:i]):
                return i, float(ema20[i]), "EMA20_PULLBACK"
    return None, np.nan, "NO_TRIGGER"


def attempt_fill(src: pd.DataFrame, t: int | None, cfg, strat, cost_factor: float = 1.0) -> dict:
    if t is None:
        return {"status": "NO_TRIGGER", "entry_i": None}
    j = t + 1
    if j >= len(src):
        return {"status": "NO_NEXT_SESSION", "entry_i": None}
    signal, row = src.iloc[t], src.iloc[j]
    if str(row.series) != "EQ":
        return {"status": "NON_EQ_OPEN", "entry_i": None}
    raw_open = float(row.raw_open)
    if not np.isfinite(raw_open) or raw_open <= 0:
        return {"status": "INVALID_OPEN", "entry_i": None}
    if raw_open > nominal_price(signal) / (float(row.price_adjustment_factor) / float(signal.price_adjustment_factor)) * (1 + cfg.limit_cap_pct):
        return {"status": "GAP_CAP", "entry_i": None}
    budget = cfg.initial_capital / cfg.portfolio_size
    prev = src.iloc[max(0, j-1)]
    # Production cost hook sees only lagged ADT/volatility plus this opening print.
    adt_prev = src.turnover.iloc[:j].rolling(50, min_periods=50).median().iloc[-1] if j >= 50 else np.nan
    sig_prev = src.close.pct_change().iloc[:j].rolling(20, min_periods=10).std().iloc[-1]
    cost_bar = {"adt_prev": adt_prev, "sig_prev": sig_prev}
    max_order = .10 * adt_prev if np.isfinite(adt_prev) else 0.0
    alloc = min(budget, max_order)
    if alloc < .25 * budget:
        return {"status": "PARTICIPATION", "entry_i": None}
    rough = max(1, int(alloc / raw_open))
    slip = cost_factor * strat.slippage_pct_for(str(signal.get("symbol", "")), cost_bar, raw_open, rough, "BUY")
    fill = raw_open * (1 + slip)
    shares = int(alloc // (fill * (1 + cfg.fees_buffer_pct)))
    if shares < 1:
        return {"status": "UNAFFORDABLE", "entry_i": None}
    fees = cost_factor * calc_buy_fees_exact(shares * fill, pd.Timestamp(row.date), cfg)["total"]
    while shares > 0 and shares * fill + fees > budget:
        shares -= 1
        fees = cost_factor * calc_buy_fees_exact(shares * fill, pd.Timestamp(row.date), cfg)["total"]
    if shares < 1:
        return {"status": "UNAFFORDABLE", "entry_i": None}
    return {"status": "FILLED", "entry_i": j, "entry_date": row.date, "raw_open": raw_open,
            "fill_price": fill, "shares": shares, "buy_fees": fees, "slippage": slip,
            "entry_factor": float(row.price_adjustment_factor), "capital": budget,
            "cash": budget - shares * fill - fees, "cost_factor": cost_factor}


def outcome(src: pd.DataFrame, fill: dict, endpoint: pd.Timestamp, cfg) -> dict:
    if fill["status"] != "FILLED":
        return {"net_mark_pct": 0.0, "mae_pct": np.nan, "mfe_pct": np.nan,
                "draw5": False, "draw10": False, "draw20": False, "net_liq_pct": 0.0,
                "terminal_ended": False}
    j = int(fill["entry_i"])
    sub = src[(src.date >= src.date.iloc[j]) & (src.date <= endpoint)]
    ended = bool(src.date.iloc[-1] < endpoint)
    if sub.empty:
        return {"net_mark_pct": np.nan, "mae_pct": np.nan, "mfe_pct": np.nan,
                "draw5": np.nan, "draw10": np.nan, "draw20": np.nan,
                "net_liq_pct": np.nan, "terminal_ended": ended}
    factor0 = fill["entry_factor"]
    entry_adjusted = fill["fill_price"] * factor0
    adjusted_close = float(sub.close.iloc[-1])
    mark = fill["cash"] + fill["shares"] * adjusted_close / factor0
    notional_exit = fill["shares"] * adjusted_close / factor0
    sell_fee = fill.get("cost_factor", 1.0) * calc_sell_fees_exact(notional_exit, endpoint, cfg)["total"]
    min_low = float(sub.low.min()) / entry_adjusted - 1
    max_high = float(sub.high.max()) / entry_adjusted - 1
    return {"net_mark_pct": 100 * (mark / fill["capital"] - 1),
            "net_liq_pct": 100 * ((mark - sell_fee) / fill["capital"] - 1),
            "mae_pct": 100 * min_low, "mfe_pct": 100 * max_high,
            "draw5": bool(min_low <= -.05), "draw10": bool(min_low <= -.10),
            "draw20": bool(min_low <= -.20), "terminal_ended": ended,
            "writeoff_pct": 100 * (fill["cash"] / fill["capital"] - 1) if ended else np.nan}


def evaluate_one(rec, src: pd.DataFrame, timeline: list[pd.Timestamp], cfg, strat) -> list[dict]:
    src = src.sort_values("date").reset_index(drop=True)
    d = pd.Timestamp(rec.decision_date)
    k = int(np.searchsorted(src.date.to_numpy(), np.datetime64(d)))
    if k >= len(src) or src.date.iloc[k] != d:
        raise ValueError(f"Original selected bar absent: {rec.symbol} {d}")
    global_idx = int(rec.decision_idx)
    if global_idx + 252 >= len(timeline):
        return []  # panel-end censoring, recorded in manifest/counts
    endpoint = timeline[global_idx + 252]
    # Local prefix contains enough causal history; future bars only enter after each t is decided.
    first = max(0, k - 200)
    ev_local = formation_events(src.iloc[first:min(len(src), k + WAIT + 1)].copy())
    ev = ev_local.copy()
    if not ev.empty:
        ev.index += first
    rows = []
    fills = {}
    for arm in ARMS:
        trigger, ref, kind = first_trigger(src, ev, k, arm)
        fill = attempt_fill(src, trigger, cfg, strat)
        # Require the exact following exchange session, not merely the symbol's next bar.
        if trigger is not None and fill["status"] == "FILLED":
            date_t = pd.Timestamp(src.date.iloc[trigger])
            loc = int(np.searchsorted(timeline, date_t))
            if loc + 1 >= len(timeline) or pd.Timestamp(fill["entry_date"]) != timeline[loc + 1]:
                fill = {"status": "MISSING_EXCHANGE_SESSION_BAR", "entry_i": None}
        out = outcome(src, fill, endpoint, cfg)
        stress_fill = attempt_fill(src, trigger, cfg, strat, 2.0)
        if trigger is not None and stress_fill["status"] == "FILLED":
            date_t = pd.Timestamp(src.date.iloc[trigger])
            loc = int(np.searchsorted(timeline, date_t))
            if loc + 1 >= len(timeline) or pd.Timestamp(stress_fill["entry_date"]) != timeline[loc + 1]:
                stress_fill = {"status": "MISSING_EXCHANGE_SESSION_BAR", "entry_i": None}
        stress_out = outcome(src, stress_fill, endpoint, cfg)
        fills[arm] = fill
        post = {}
        if fill["status"] == "FILLED":
            ie = int(np.searchsorted(timeline, pd.Timestamp(fill["entry_date"])))
            for h in (63, 252):
                if ie + h < len(timeline):
                    o = outcome(src, fill, timeline[ie + h], cfg)
                    for key in ("mae_pct", "mfe_pct", "draw5", "draw10", "draw20", "net_mark_pct"):
                        post[f"post{h}_{key}"] = o[key] if not o["terminal_ended"] else np.nan
                else:
                    for key in ("mae_pct", "mfe_pct", "draw5", "draw10", "draw20", "net_mark_pct"):
                        post[f"post{h}_{key}"] = np.nan
        risk_pct = np.nan
        reward_risk = np.nan
        circuit_proxy = False
        if fill["status"] == "FILLED":
            fj = int(fill["entry_i"])
            entry_adj = fill["fill_price"] * fill["entry_factor"]
            if arm == "E00":
                hist = src.iloc[:trigger+1]
                prev_c = hist.close.shift(1)
                tr = pd.concat([(hist.high-hist.low), (hist.high-prev_c).abs(),
                                (hist.low-prev_c).abs()], axis=1).max(axis=1)
                atr = tr.rolling(14, min_periods=14).mean().iloc[-1]
                ref = entry_adj - 2 * atr if np.isfinite(atr) else np.nan
            else:
                ref = ref
            if np.isfinite(ref) and entry_adj > ref:
                risk_pct = 100 * (entry_adj-ref)/entry_adj
                endpoint_px = float(src.loc[src.date <= endpoint, "close"].iloc[-1])
                reward_risk = (endpoint_px-entry_adj)/(entry_adj-ref)
            row = src.iloc[fj]
            prev = src.iloc[fj-1]
            circuit_proxy = is_locked_up(float(row.raw_open), float(row.raw_high), float(row.raw_low),
                                         float(row.raw_close), previous_close(prev, row))
        rows.append({"strategy": rec.strategy, "symbol": rec.symbol, "decision_date": d,
                     "selection_rank": rec.selection_rank, "arm": arm, "trigger_date": src.date.iloc[trigger] if trigger is not None else pd.NaT,
                     "trigger_kind": kind, "reference": ref, "status": fill["status"],
                     "entry_date": fill.get("entry_date", pd.NaT) if fill["status"] == "FILLED" else pd.NaT,
                     "entry_fill": fill.get("fill_price", np.nan) if fill["status"] == "FILLED" else np.nan,
                     "wait_sessions": trigger - k if trigger is not None else np.nan,
                     "invested_fraction_252": ((global_idx+252-int(np.searchsorted(timeline, pd.Timestamp(fill["entry_date"]))))/252
                         if fill["status"] == "FILLED" else 0.0),
                     "endpoint": endpoint, "initial_risk_pct": risk_pct,
                     "reward_risk_common": reward_risk,
                     "retrospective_eod_circuit_proxy": circuit_proxy,
                     "double_cost_net_liq_pct": stress_out["net_liq_pct"],
                     "double_cost_status": stress_fill["status"], **out, **post})
    base = fills["E00"]
    if base["status"] == "FILLED":
        bidx = int(base["entry_i"])
        base_adjusted = float(base["fill_price"]) * float(base["entry_factor"])
        horizon504 = (global_idx + 504 < len(timeline) and
                      src.date.iloc[-1] >= timeline[global_idx + 504])
        hit2_i = None
        if horizon504:
            until = src[src.date <= timeline[global_idx + 504]]
            if len(until) > bidx:
                hits = np.flatnonzero(until.high.to_numpy(float)[bidx:] >= 2 * base_adjusted)
                if len(hits):
                    hit2_i = bidx + int(hits[0])
        for row in rows:
            arm = row["arm"]
            f = fills[arm]
            last_i = int(f["entry_i"]) if f["status"] == "FILLED" else min(len(src)-1, k + WAIT)
            max_before = float(src.high.iloc[bidx:last_i].max()) if last_i > bidx else np.nan
            gain_before = max_before / base_adjusted - 1 if np.isfinite(max_before) else np.nan
            row["pre_fill_max_gain_pct"] = gain_before * 100 if np.isfinite(gain_before) else np.nan
            for threshold in (10, 20, 30):
                row[f"pre_fill_gain{threshold}"] = bool(gain_before >= threshold / 100) if np.isfinite(gain_before) else False
            row["e00_2x_504_mature"] = horizon504
            row["e00_2x_504_hit"] = bool(hit2_i is not None) if horizon504 else np.nan
            row["missed_e00_2x"] = bool(hit2_i is not None and (f["status"] != "FILLED" or int(f["entry_i"]) > hit2_i)) if horizon504 else np.nan
            row["entry_vs_e00_pct"] = (100 * (f["fill_price"] * f["entry_factor"] / base_adjusted - 1)
                                         if f["status"] == "FILLED" else np.nan)
    else:
        for row in rows:
            row.update({"pre_fill_max_gain_pct": np.nan, "pre_fill_gain10": np.nan,
                        "pre_fill_gain20": np.nan, "pre_fill_gain30": np.nan,
                        "e00_2x_504_mature": False, "e00_2x_504_hit": np.nan,
                        "missed_e00_2x": np.nan, "entry_vs_e00_pct": np.nan})
    return rows


def run(smoke: bool = False) -> None:
    import pyarrow
    cfg = config()
    b = benchmark()
    if b.index.max() < END:
        raise ValueError("Benchmark ends before historical panel")
    manifest = {"protocol": "ENTRY_TIMING_PROPOSAL_2026-12-03.md", "panel_sha256": sha256(PANEL),
                "panel": str(PANEL), "python": platform.python_version(), "platform": platform.platform(),
                "pandas": pd.__version__, "numpy": np.__version__, "pyarrow": pyarrow.__version__,
                "git_head": None, "smoke": smoke, "config": vars(cfg), "started_utc": pd.Timestamp.utcnow().isoformat()}
    source_files = [Path(__file__), Path(__file__).parent / "causal_pivots.py",
                    Path(__file__).parent / "pattern_detectors.py",
                    Path(__file__).parent / "ENTRY_TIMING_PROPOSAL_2026-12-03.md",
                    REPO / "src/nse_quant_lab/strategies/trend_momentum_pit.py",
                    REPO / "src/nse_quant_lab/strategies/minervini.py",
                    REPO / "src/nse_quant_lab/cost_model.py", REPO / "src/nse_quant_lab/fees.py"]
    manifest["source_sha256"] = {str(p.relative_to(REPO)): sha256(p) for p in source_files}
    manifest["benchmark_rows"] = len(b)
    manifest["benchmark_sha256"] = hashlib.sha256(b.to_csv().encode("utf-8")).hexdigest()
    import subprocess
    manifest["git_head"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / ("smoke_verified" if smoke else "historical")
    if target.exists():
        raise FileExistsError(f"Refusing to overwrite {target}")
    target.mkdir()
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    t0 = time.time()
    uni = load_pit_universe(END.strftime("%Y-%m-%d"), panel_path=str(PANEL), include_live=False)
    if smoke:
        # A dated real-data smoke window, clearly excluded from economic inference.
        uni = {s: d for s, d in uni.items() if d.date.max() >= pd.Timestamp("2024-12-31")}
    timeline = sorted(set(pd.concat([d.date for d in uni.values()]).tolist()))
    all_rows = []
    all_candidates = []
    for cls in (TrendMomentumPITStrategy, MinerviniStrategy):
        print("indicators", cls.__name__, flush=True)
        strat, ind, schedule = prepare_indicators(uni, cls, b, cfg, timeline)
        candidates = candidate_signals(ind, strat, schedule, cfg, timeline)
        if smoke:
            candidates = candidates[(candidates.decision_date >= "2023-01-01") &
                                    (candidates.decision_date <= "2023-12-31")].head(20).copy()
        all_candidates.append(candidates)
        print("candidates", cls.__name__, len(candidates), "seconds", round(time.time()-t0), flush=True)
        for z, rec in enumerate(candidates.itertuples(index=False)):
            all_rows.extend(evaluate_one(rec, uni[rec.symbol], timeline, cfg, strat))
            if z and z % 250 == 0:
                print("evaluated", cls.__name__, z, "seconds", round(time.time()-t0), flush=True)
        del ind
    pd.concat(all_candidates, ignore_index=True).to_parquet(target / "original_candidates.parquet", index=False)
    pd.DataFrame(all_rows).to_parquet(target / "entry_opportunities.parquet", index=False)
    manifest["candidate_count"] = sum(len(c) for c in all_candidates)
    manifest["result_rows"] = len(all_rows)
    manifest["elapsed_seconds"] = round(time.time()-t0, 1)
    manifest["status"] = "SMOKE_ONLY" if smoke else "HISTORICAL_RAW_COMPLETED"
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("candidate_count", "result_rows", "elapsed_seconds", "status")}), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    run(ap.parse_args().smoke)
