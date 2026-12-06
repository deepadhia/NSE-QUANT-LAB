"""Comprehensive regression gates for research/eval_v2 infrastructure & historical bug fixes."""
from __future__ import annotations

import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (str(ROOT / "src"), str(ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

from research.technical_patterns_2026_12.universe_and_outcomes import filter_eligible_bars
from research.eval_v2.eligibility import (
    compute_unverified_factor_flags,
    deduplicate_signals_v2,
    filter_eligible_bars_v2,
    filter_eligible_panel_v2,
    is_explicitly_verified_series,
)
from research.eval_v2.horizons import compute_exact_outcomes_for_symbol_v2
from research.eval_v2.matching import match_controls_v2
from research.eval_v2.multibagger import evaluate_episode_capture_v2, extract_multibagger_episodes_v2
from research.eval_v2.inference import (
    benjamini_hochberg_family,
    dependence_aware_inference,
    episode_dependence_diagnostics,
    finite_cluster_bootstrap_ci,
    tail_concentration_summary,
)
from research.eval_v2.overlay_parity import assert_overlay_candidate_parity


def test_eligibility_rejects_multisym_masks_zero_turn_and_parses_strings():
    dts = pd.bdate_range("2024-01-01", periods=55)
    df_a = pd.DataFrame({"symbol": "ILLIQ", "date": dts, "close": 100.0, "raw_close": 100.0, "turnover": 1.0e5, "volume": 1000.0, "series": "EQ"})
    df_b = pd.DataFrame({"symbol": "LIQ", "date": dts, "close": 100.0, "raw_close": 100.0, "turnover": 1.0e9, "volume": 1.0e7, "series": "EQ"})
    combined = pd.concat([df_a, df_b], ignore_index=True)

    with pytest.raises(ValueError):
        filter_eligible_bars(combined, min_adt=1e7, min_price=10.0, min_history=60)
    with pytest.raises(ValueError):
        filter_eligible_bars_v2(combined, min_adt=1e7, min_price=10.0, min_history=60)

    # Panel wrapper isolates symbols cleanly -> 55 < 60 bars -> 0 eligible!
    pan = filter_eligible_panel_v2(combined, min_adt=1e7, min_price=10.0, min_history=60, require_verified_ca_252d=False)
    assert int(pan["base_elig"].sum()) == 0

    # Non-positive turnover must become NaN rather than distorting rolling medians (with 10 zero-turn rows, valid < 50 -> ineligible)
    df_zero = df_b.copy()
    df_zero.loc[:9, "turnover"] = 0.0
    mask_z = filter_eligible_bars_v2(df_zero, min_adt=1e7, min_price=10.0, min_history=50, require_verified_ca_252d=False)
    assert not bool(mask_z.iloc[49])
    assert not bool(mask_z.iloc[54])
    df_zero2 = pd.concat([df_zero, df_b.iloc[:5].assign(date=pd.bdate_range(dts[-1] + pd.Timedelta(days=1), periods=5))], ignore_index=True)
    mask_z2 = filter_eligible_bars_v2(df_zero2, min_adt=1e7, min_price=10.0, min_history=50, require_verified_ca_252d=False)
    assert bool(mask_z2.iloc[-1])

    # String-valued booleans and nulls in share_action_verified
    sav = pd.Series(["False", "false", None, np.nan, pd.NA, "True", "true", True, False], dtype=object)
    parsed = is_explicitly_verified_series(sav)
    assert parsed.tolist() == [False, False, False, False, False, True, True, True, False]

    # Trailing 252-bar quarantine triggered by string "False" on factor jump
    df_str = df_b.copy()
    df_str["price_adjustment_factor"] = 1.0
    df_str.loc[50:, "price_adjustment_factor"] = 0.5
    df_str["share_action_verified"] = pd.Series(["False"] * len(df_str), dtype=object)
    _, q_str = compute_unverified_factor_flags(df_str)
    assert bool(q_str[50]) is True and bool(q_str[49]) is False


def test_dedup_requires_exact_exchange_dates_and_rejects_calendar_fallback():
    dts = pd.bdate_range("2024-01-01", periods=30)
    sig = pd.DataFrame([
        {"symbol": "GAP", "signal_date": dts[0], "strategy": "S"},
        {"symbol": "GAP", "signal_date": dts[9], "strategy": "S"},
        {"symbol": "GAP", "signal_date": dts[10], "strategy": "S"},
    ])
    with pytest.raises(ValueError, match="exact exchange session"):
        deduplicate_signals_v2(sig, exchange_dates=None, cooldown_bars=10, session_col=None)

    # Gap of 9 exchange bars suppressed, gap of 10 allowed regardless of symbol's missing intermediate dates
    out = deduplicate_signals_v2(sig, exchange_dates=dts, cooldown_bars=10, session_col=None)
    assert list(out["signal_date"]) == [dts[0], dts[10]]


def test_horizons_v2_missing_endpoint_terminal_and_barrier_consistency():
    ex_dates = pd.bdate_range("2024-01-01", periods=35)
    # Alive symbol missing exact endpoint date ex_dates[1 + 10] = ex_dates[11] for signal at bar 0!
    df_miss_ep = pd.DataFrame({
        "symbol": "SUSP_EP", "date": ex_dates, "series": "EQ",
        "open": 100.0, "high": 103.0, "low": 98.0, "close": 102.0,
        "raw_open": 100.0, "raw_close": 102.0, "price_adjustment_factor": 1.0, "share_action_verified": False,
    }).drop(index=[11]).reset_index(drop=True)
    o_susp = compute_exact_outcomes_for_symbol_v2(df_miss_ep, exchange_dates=ex_dates, horizons=(10,))
    assert o_susp.loc[0, "status_10d"] == "SUSPENDED_MISSING_ENDPOINT"
    assert np.isnan(o_susp.loc[0, "ret_mature_10d"])
    assert np.isnan(o_susp.loc[0, "ret_last_close_10d"])

    # Invalid OHLC inside hold
    df_bad = df_miss_ep.copy()
    df_bad.loc[5, "low"] = 105.0  # high(103) < low(105)
    df_bad_full = pd.DataFrame({
        "symbol": "BAD_OHLC", "date": ex_dates, "series": "EQ",
        "open": 100.0, "high": 103.0, "low": 98.0, "close": 102.0,
        "raw_open": 100.0, "raw_close": 102.0, "price_adjustment_factor": 1.0, "share_action_verified": False,
    })
    df_bad_full.loc[5, "low"] = 105.0
    o_bad = compute_exact_outcomes_for_symbol_v2(df_bad_full, exchange_dates=ex_dates, horizons=(10,))
    assert o_bad.loc[0, "status_10d"] == "INVALID_OHLC"

    # Terminal ended early symbol: separate ret_mature=NaN, ret_last_close vs ret_write_off=-1, barriers NaN!
    df_term = df_bad_full.iloc[:15].copy()
    df_term["symbol"] = "MERGED_SYM"
    df_term["low"] = 99.0
    df_term["close"] = np.linspace(100.0, 112.0, 15)
    df_term["high"] = df_term["close"] * 1.01
    o_term = compute_exact_outcomes_for_symbol_v2(
        df_term, exchange_dates=ex_dates, horizons=(20,), terminal_event_map={"MERGED_SYM": "MERGER"}
    )
    assert o_term.loc[0, "status_20d"] == "ENDED_MERGER"
    assert np.isnan(o_term.loc[0, "ret_mature_20d"])
    assert np.isclose(o_term.loc[0, "ret_write_off_20d"], -1.0)
    assert o_term.loc[0, "ret_last_close_20d"] > 0.0
    assert np.isnan(o_term.loc[0, "touch_up5_20d"]) and np.isnan(o_term.loc[0, "up5_dn5_20d"])


def test_matching_v2_excludes_raw_cooldown_keeps_future_and_computes_smd():
    dts = pd.bdate_range("2024-01-01", periods=3)
    sig_df = pd.DataFrame({
        "symbol": ["T1"], "signal_date": [dts[0]], "strata": [1],
        "beta_252": [1.0], "vol_63": [0.30], "ret_252": [0.20], "ret_21": [0.08], "ret_63": [0.15], "adt50m": [5e7],
    })
    elig_df = pd.DataFrame({
        "symbol": ["RAW_SUPP", "CD_ACT", "FUT_TR", "CLEAN_GOOD", "OUTSIDE_CAL"],
        "date": [dts[0]] * 5,
        "strata": [1] * 5,
        "beta_252": [1.0, 1.0, 1.0, 1.02, 2.5],
        "vol_63": [0.30, 0.30, 0.30, 0.31, 0.30],
        "ret_252": [0.20, 0.20, 0.20, 0.21, 0.20],
        "ret_21": [0.08, 0.08, 0.08, 0.075, 0.08],
        "ret_63": [0.15, 0.15, 0.15, 0.145, 0.15],
        "adt50m": [5e7, 5e7, 5e7, 5e7, 5e7],
    })
    raw_keys = {("RAW_SUPP", dts[0])}
    cd_keys = {("CD_ACT", dts[0])}
    # FUT_TR only triggers on dts[2] -> MUST NOT be excluded on dts[0]!
    # Match with distance_cols & caliper on beta_252 -> excludes OUTSIDE_CAL
    res = match_controls_v2(
        sig_df, elig_df,
        match_cols=["signal_date", "strata"] if False else ["_dt", "strata"],
        raw_treatment_keys=raw_keys,
        cooldown_keys=cd_keys,
        distance_cols=["beta_252", "vol_63", "ret_21"],
        raw_calipers={"beta_252": 0.25},
        k_neighbors=1,
    )
    chosen_syms = set(res["c_pair_df"]["symbol"])
    assert "RAW_SUPP" not in chosen_syms and "CD_ACT" not in chosen_syms
    assert chosen_syms == {"FUT_TR"}
    assert "cov_table" in res["balance"] and not res["balance"]["cov_table"].empty


def test_multibagger_episodes_and_statistical_safeguards():
    # Two distinct 2x episodes for SAME symbol AAA at non-overlapping sess 10 and sess 700
    rows = []
    for sym, s_list in [("AAA", [10, 700]), ("BBB", [20])]:
        for s in s_list:
            rows.append({
                "symbol": sym, "date": pd.Timestamp("2022-01-03") + pd.Timedelta(days=s),
                "sess_idx": s, "entry_fill": 100.0, "ret_mature_504d": 1.2, "touch_2x_504d": 1.0,
                "first_t5_2x_sess_504d": s + 80,
            })
    gt_df = pd.DataFrame(rows)
    eps = extract_multibagger_episodes_v2(gt_df, target_mult=2.0, horizon=504, min_spacing_sessions=252)
    assert len(eps) == 3 and eps["episode_id"].nunique() == 3

    # Signal only fires before AAA|700 (at sess 690), well after AAA|10 ended (515), missing AAA|10 and BBB|20
    sigs = pd.DataFrame([
        {
            "strategy": "ARM1", "symbol": "AAA", "sess_idx": 690,
            "ret_mature_504d": 1.2, "touch_2x_504d": 1.0, "first_t5_2x_sess_504d": 780,
            "ext_low252_pct": 0.20,
        }
    ])
    cap = evaluate_episode_capture_v2(eps, sigs, horizon=504)
    assert int(cap.loc[0, "captured_episodes"]) == 1 and int(cap.loc[0, "gt_episodes"]) == 3
    assert int(cap.loc[0, "captured_issuers"]) == 1 and int(cap.loc[0, "gt_issuers"]) == 2
    assert np.isclose(float(cap.loc[0, "early_episode_recall_pct"]), 33.33, atol=0.05)

    # Bootstrap guards: < 15 clusters -> invalid CI; >= 15 clusters -> p > 0 (never 0.0!)
    small = finite_cluster_bootstrap_ci(np.ones(10), np.arange(10), min_clusters=15)
    assert small["valid_ci"] is False and np.isnan(small["p_val"])
    ok_b = finite_cluster_bootstrap_ci(np.ones(20), np.arange(20), n_boot=200, min_clusters=15)
    assert ok_b["valid_ci"] is True and ok_b["p_val"] > 0.0

    # Long horizon (>=504d) with only 2 blocks -> refuses invalid CI
    inf_504 = dependence_aware_inference(
        np.ones(30), horizon_d=504, sess_idx=np.repeat([100, 700], 15), symbols=np.array([f"S{i}" for i in range(30)])
    )
    assert inf_504["inference_valid"] is False and "DESCRIPTIVE_ONLY" in inf_504["status"]

    # Tail & episode dependence diagnostics
    ep_df = pd.DataFrame({"ep_id": [1, 1, 2, 3], "symbol": ["A", "A", "B", "C"], "signal_date": pd.bdate_range("2024-01-01", periods=4), "v": [10.0, 2.0, 4.0, 6.0]})
    ep_diag = episode_dependence_diagnostics(ep_df, "v", complete_ep_ids=[1, 2, 3], longest_ep_id=2)
    assert np.isclose(ep_diag["summary"]["equal_episode_weighted_mean"], (6.0 + 4.0 + 6.0) / 3.0)
    assert np.isclose(ep_diag["summary"]["first_in_episode_mean"], (10.0 + 4.0 + 6.0) / 3.0)

    tconc = tail_concentration_summary(np.array([100.0, 1.0, 1.0, 1.0, 1.0]))
    assert tconc["top1_share_pct"] > 90.0 and np.isclose(tconc["ex_top1_mean"], 1.0)
    bh = benjamini_hochberg_family(pd.DataFrame({"fam": ["F", "F"], "p_val": [0.005, 0.20]}), family_cols=["fam"])
    assert np.isclose(bh.loc[0, "bh_q"], 0.01)


def test_overlay_parity_catches_all_empty_nonempty_asymmetry_cases():
    dt = pd.Timestamp("2024-06-28")
    df_one = pd.DataFrame({"rank": [1]}, index=["AAA"])
    df_two = pd.DataFrame({"rank": [1, 2]}, index=["BBB", "AAA"])
    df_empty = pd.DataFrame()

    # 1. Native non-empty vs overlay empty -> MUST fail!
    with pytest.raises(AssertionError):
        assert_overlay_candidate_parity(df_one, df_empty, dt, label="NAT_VS_EMPTY")
    # 2. Native empty vs overlay non-empty -> MUST fail!
    with pytest.raises(AssertionError):
        assert_overlay_candidate_parity(df_empty, df_one, dt, label="EMPTY_VS_OV")
    # 3. Both empty -> passes!
    assert_overlay_candidate_parity(df_empty, df_empty, dt, label="BOTH_EMPTY")
    # 4. Same set, different ranking -> passes!
    df_one2 = pd.DataFrame({"rank": [1, 2]}, index=["AAA", "BBB"])
    assert_overlay_candidate_parity(df_one2, df_two, dt, label="RERANKED")


def test_fixed_peak_sensitivity_diverges_from_moving_peak_after_252_bars():
    from research.correction_resilience_2026_12.fixed_peak_sensitivity import compute_fixed_peak_benchmark_state
    import importlib.util

    sp = importlib.util.spec_from_file_location("cr_f", ROOT / "research/correction_resilience_2026_12/features.py")
    cf = importlib.util.module_from_spec(sp)
    sp.loader.exec_module(cf)

    dts = pd.bdate_range("2022-01-03", periods=310)
    vals = np.concatenate([
        np.array([100.0] * 25 + [120.0] + [115.0] * 20),  # peak=120 at idx 25
        np.array([108.0] * 240),                           # -10% drawdown enters correction (~idx 46)
        np.array([117.0] * 24),                            # exits -2% off rolling peak (after peak 120 aged >252d!), STILL -2.5% < fixed 120!
    ])
    b = pd.Series(vals, index=dts)
    mv = cf.compute_causal_benchmark_correction_state(b)
    fx = compute_fixed_peak_benchmark_state(b)
    # Near end: moving peak rolled to 117 -> exited (`corr_active=False`), while fixed peak 120 keeps `corr_active_fixed=True`
    assert bool(mv["corr_active"].iloc[-1]) is False
    assert bool(fx["corr_active_fixed"].iloc[-1]) is True


def test_horizons_v2_ohlc_bounds_recent_missing_grace_and_non_eq_policy():
    ex_dates = pd.bdate_range("2024-01-01", periods=30)
    base = pd.DataFrame({
        "symbol": "OHLC_TST", "date": ex_dates, "series": "EQ",
        "open": 100.0, "high": 103.0, "low": 98.0, "close": 102.0,
        "raw_open": 100.0, "raw_close": 102.0, "price_adjustment_factor": 1.0, "share_action_verified": False,
    })

    # 1A: close=150 > high=103 and open=90 < low=98 MUST both fail as INVALID_OHLC!
    bad_c = base.copy()
    bad_c.loc[5, "close"] = 150.0
    assert compute_exact_outcomes_for_symbol_v2(bad_c, exchange_dates=ex_dates, horizons=(10,)).loc[0, "status_10d"] == "INVALID_OHLC"

    bad_o = base.copy()
    bad_o.loc[5, "open"] = 90.0
    bad_o.loc[5, "raw_open"] = 90.0
    assert compute_exact_outcomes_for_symbol_v2(bad_o, exchange_dates=ex_dates, horizons=(10,)).loc[0, "status_10d"] == "INVALID_OHLC"

    # Tiny 1e-8 float drift stays tolerated cleanly
    tiny_eps = base.copy()
    tiny_eps.loc[5, "close"] = 103.0 + 1e-8
    assert compute_exact_outcomes_for_symbol_v2(tiny_eps, exchange_dates=ex_dates, horizons=(10,)).loc[0, "status_10d"] == "MATURE"

    # 1B: Symbol missing ONLY final exchange session ex_dates[-1] (`sym_ended_early == False`)
    miss_last = base.iloc[:-1].copy()
    o_last = compute_exact_outcomes_for_symbol_v2(miss_last, exchange_dates=ex_dates, horizons=(10,))
    # Signal at idx 18 -> entry idx 19, endpoint ex_idx 29 (the missing last exchange date!)
    assert o_last.loc[18, "status_10d"] == "RIGHT_CENSORED_RECENT_MISSING"
    assert bool(o_last.loc[18, "ended_term_10d"]) is False
    assert np.isnan(o_last.loc[18, "ret_write_off_10d"])

    # 1C: Non-EQ transition during hold
    non_eq = base.copy()
    non_eq.loc[6, "series"] = "BE"
    o_q = compute_exact_outcomes_for_symbol_v2(non_eq, exchange_dates=ex_dates, horizons=(10,), non_eq_policy="quarantine")
    assert o_q.loc[0, "status_10d"] == "NON_EQ_HOLD"
    assert bool(o_q.loc[0, "non_eq_hold_10d"]) is True
    assert bool(o_q.loc[0, "cens_ord_10d"]) is True
    assert np.isnan(o_q.loc[0, "ret_mature_10d"]) and np.isnan(o_q.loc[0, "ret_last_close_10d"])

    o_desc = compute_exact_outcomes_for_symbol_v2(non_eq, exchange_dates=ex_dates, horizons=(10,), non_eq_policy="allow_descriptive")
    assert o_desc.loc[0, "status_10d"] == "MATURE_WITH_NON_EQ_DESCRIPTIVE"
    assert np.isnan(o_desc.loc[0, "ret_mature_10d"]) and np.isfinite(o_desc.loc[0, "ret_last_close_10d"])


def test_matching_v2_zero_variance_z_rejects_unequal_and_guards_missing_balance_cov():
    dt = pd.Timestamp("2024-06-03")
    # Treatment has feature f=100 while ALL controls on dt have f=1.0 (zero std) -> MUST NOT match!
    sig_bad = pd.DataFrame({"symbol": ["T_MISMATCH"], "signal_date": [dt], "f": [100.0], "b1": [1.0]})
    elig_zv = pd.DataFrame({
        "symbol": ["C1", "C2", "C3"], "date": [dt, dt, dt],
        "f": [1.0, 1.0, 1.0], "b1": [1.0, 1.0, 1.0],
    })
    res_bad = match_controls_v2(
        sig_bad, elig_zv, match_cols=["_dt"],
        distance_cols=["f"], z_calipers={"f": 0.50}, balance_cols=["f"],
    )
    assert res_bad["matched_n"] == 0

    # Equal treatment f=1.0 vs controls all f=1.0 SHOULD match, yet missing mandatory balance col fails BALANCED
    sig_ok = pd.DataFrame({"symbol": ["T_EQUAL"], "signal_date": [dt], "f": [1.0], "b1": [1.0]})
    res_miss_cov = match_controls_v2(
        sig_ok, elig_zv, match_cols=["_dt"],
        distance_cols=["f"], z_calipers={"f": 0.50}, balance_cols=["f", "MISSING_COV"],
    )
    assert res_miss_cov["matched_n"] == 1
    assert res_miss_cov["balance"]["all_abs_smd_lt_threshold"] is False
    assert "MISSING_MANDATORY_COVARIATE" in res_miss_cov["balance"]["balance_status"]


def test_matching_v2_compressed_large_stratum_equivalence():
    from research.eval_v2.matching import compute_balance_diagnostics
    from research.eval_v2.inference import dependence_aware_inference

    rng = np.random.default_rng(7)
    dts = pd.bdate_range("2024-01-01", periods=25)
    sig_rows = []
    elig_rows = []
    # 18 distinct treated issuers, 18 distinct horizon_blocks, 18 distinct episodes -> inference_valid=True on ALL 4 axes!
    for i in range(18):
        dt = dts[i % 5]
        s_sym = f"TR_{i}"
        m_val = float(rng.normal(0.08, 0.05))
        sig_rows.append({
            "symbol": s_sym, "signal_date": dt, "sess_idx": 100 + i * 70, "ym": "2024-01", "ep_id": i + 1,
            "beta_252": 0.9 + 0.05 * (i % 4), "vol_63": 0.25 + 0.02 * (i % 3),
            "ret_mature_60d": np.nan if i == 17 else m_val,
            "ret_last_close_60d": -0.35 if i == 17 else m_val,
            "ret_write_off_60d": -1.00 if i == 17 else m_val,
        })
    # Add 1 unmatched treatment signal (different ym) to verify unmatched counts and IDs match
    sig_rows.append({
        "symbol": "TR_UNMATCHED", "signal_date": pd.Timestamp("2024-02-15"), "sess_idx": 2000, "ym": "2024-02", "ep_id": 99,
        "beta_252": 1.0, "vol_63": 0.30,
        "ret_mature_60d": 0.05, "ret_last_close_60d": 0.05, "ret_write_off_60d": 0.05,
    })
    for d_i, d in enumerate(dts[:10]):
        for c_i in range(16):
            miss = (c_i == 0 and d_i < 2)
            base_v = float(rng.normal(0.03, 0.04))
            elig_rows.append({
                "symbol": f"CTRL_{c_i}", "date": d, "sess_idx": 100, "ym": "2024-01",
                "beta_252": 0.85 + 0.03 * (c_i % 5), "vol_63": 0.24 + 0.02 * (c_i % 4),
                "ret_mature_60d": np.nan if miss else base_v,
                "ret_last_close_60d": 0.02 if miss else base_v,
                "ret_write_off_60d": -1.0 if miss else base_v,
            })
    sig_df = pd.DataFrame(sig_rows)
    elig_df = pd.DataFrame(elig_rows)

    res_exp = match_controls_v2(
        sig_df, elig_df, match_cols=["ym"], balance_cols=["beta_252", "vol_63"],
        eval_horizons=(60,), ep_col="ep_id", pair_materialize_limit=100_000,
    )
    res_cmp = match_controls_v2(
        sig_df, elig_df, match_cols=["ym"], balance_cols=["beta_252", "vol_63"],
        eval_horizons=(60,), ep_col="ep_id", pair_materialize_limit=5,
    )
    # 1. Exact IDs, counts, reuse, ESS, max weight share
    assert res_exp["matched_n"] == res_cmp["matched_n"] == 18
    assert res_exp["unmatched_n"] == res_cmp["unmatched_n"] == 1
    assert res_exp["matched_signal_ids"] == res_cmp["matched_signal_ids"]
    assert res_exp["unique_controls"] == res_cmp["unique_controls"] == 160
    assert res_exp["max_control_reuse"] == res_cmp["max_control_reuse"] == 18
    assert res_exp["effective_control_n"] == res_cmp["effective_control_n"]
    assert res_exp["max_control_weight_share_pct"] == res_cmp["max_control_weight_share_pct"]

    # 2. Naive materialized reference for balance & mature balance & cluster bootstrap on all 4 axes
    tp, cp, w_arr = res_exp["t_pair_df"], res_exp["c_pair_df"], res_exp["weights"]
    naive_bal = compute_balance_diagnostics(tp, cp, w_arr, balance_cols=["beta_252", "vol_63"], treated_weights=w_arr)
    for col_b in ("treated_mean", "control_mean", "mean_diff", "treated_median", "control_median", "median_diff", "smd", "abs_smd"):
        assert np.allclose(naive_bal["cov_table"][col_b], res_cmp["balance"]["cov_table"][col_b], atol=1e-12)
    assert np.isclose(naive_bal["max_abs_smd"], res_cmp["balance"]["max_abs_smd"], atol=1e-12)
    assert np.isclose(res_exp["mature_balance_60d_max_abs_smd"], res_cmp["mature_balance_60d_max_abs_smd"], atol=1e-12)

    assert res_cmp["pairs_df"].empty and res_cmp["t_pair_df"].empty and res_cmp["c_pair_df"].empty
    assert any(r["inference_valid"] for r in res_cmp["outcome_results"])
    for r1, r2 in zip(res_exp["outcome_results"], res_cmp["outcome_results"]):
        scen = r1["scenario"]
        # Compare against raw uncompressed dependence_aware_inference + exact treated/control mean check
        vp = tp[scen].notna() & cp[scen].notna()
        wp = w_arr[vp]
        sids = tp.loc[vp, "signal_id"].to_numpy()
        sw = pd.Series(wp).groupby(sids).transform("sum").to_numpy(dtype=np.float64)
        wpn = wp / sw
        diffs = (tp.loc[vp, scen].to_numpy() - cp.loc[vp, scen].to_numpy()) * 100.0
        ref_inf = dependence_aware_inference(
            diffs, horizon_d=60, sess_idx=tp.loc[vp, "sess_idx"].to_numpy(dtype=np.int64),
            symbols=tp.loc[vp, "symbol"].astype(str).to_numpy(),
            control_symbols=cp.loc[vp, "symbol"].astype(str).to_numpy(),
            episode_ids=tp.loc[vp, "ep_id"].to_numpy(), weights=wpn,
        )
        assert r1["scenario"] == r2["scenario"]
        assert r1["matched_pairs"] == r2["matched_pairs"] == int(vp.sum())
        assert r1["mature_signals"] == r2["mature_signals"]
        assert r1["inference_valid"] == r2["inference_valid"] == ref_inf["inference_valid"]
        assert r1["status"] == r2["status"] == ref_inf["status"]
        assert np.isclose(r2["spread_pct"], round(float(ref_inf["mean"]), 3), atol=1e-3)
        assert np.isclose(r1["spread_pct"], r2["spread_pct"], atol=1e-12)
        if np.isfinite(ref_inf["ci_lo"]):
            assert np.isclose(r1["ci_lo_pct"], r2["ci_lo_pct"], atol=1e-3)
            assert np.isclose(r1["ci_hi_pct"], r2["ci_hi_pct"], atol=1e-3)
            assert np.isclose(r1["p_val"], r2["p_val"], atol=1e-4)


def test_p01_causal_weekly_selection_invariant_to_future_execution():
    from research.eval_v2.selection import select_equal_budget_weekly_candidates

    dt = pd.Timestamp("2024-06-07")  # Friday
    base = pd.DataFrame({
        "symbol": ["SYM_TOP1", "SYM_2", "SYM_3"],
        "date": [dt, dt, dt],
        "sess_idx": [500, 500, 500],
        "ret_252": [0.90, 0.70, 0.50],
        "ret_21": [0.15, 0.10, 0.05],
        "adt50m": [5e7, 5e7, 5e7],
    })
    out_fail = pd.DataFrame({
        "symbol": ["SYM_TOP1", "SYM_2", "SYM_3"],
        "date": [dt, dt, dt],
        "exec_ok": [False, True, True],
        "entry_reject_reason": ["MISSING_NEXT_EXCHANGE_BAR", "OK", "OK"],
        "ret_mature_20d": [np.nan, 0.10, 0.20],
        "ret_last_close_20d": [np.nan, 0.10, 0.20],
        "ret_write_off_20d": [np.nan, 0.10, 0.20],
        "ret_mature_60d": [np.nan, 0.12, 0.24],
        "ret_last_close_60d": [np.nan, 0.12, 0.24],
        "ret_write_off_60d": [np.nan, 0.12, 0.24],
        "ret_mature_252d": [np.nan, 0.30, 0.60],
        "ret_last_close_252d": [np.nan, 0.30, 0.60],
        "ret_write_off_252d": [np.nan, 0.30, 0.60],
        "touch_2x_252d": [np.nan, 0.0, 0.0],
        "mae_60d": [np.nan, -0.05, -0.02],
    })
    out_ok = out_fail.copy()
    out_ok.loc[0, ["exec_ok", "entry_reject_reason", "ret_mature_20d", "ret_last_close_20d", "ret_write_off_20d"]] = [True, "OK", 0.40, 0.40, 0.40]

    sel_fail = select_equal_budget_weekly_candidates(
        base, out_fail, score_col="ret_252", selector_name="TEST_SEL", budget_k=2, eval_try_next=True
    )
    sel_ok = select_equal_budget_weekly_candidates(
        base, out_ok, score_col="ret_252", selector_name="TEST_SEL", budget_k=2, eval_try_next=True
    )
    # Historical intended top-2 ranking MUST be 100% invariant to next-day execution outcome
    ind_f = sel_fail["intended_df"].sort_values("intended_rank")
    ind_o = sel_ok["intended_df"].sort_values("intended_rank")
    assert ind_f["symbol"].tolist() == ["SYM_TOP1", "SYM_2"]
    assert ind_f["symbol"].tolist() == ind_o["symbol"].tolist()
    assert ind_f["intended_rank"].tolist() == [1, 2]
    assert int((ind_f["exec_ok"] == True).sum()) == 1
    assert int((ind_f["exec_ok"] == False).sum()) == 1
    # Cash-aware intended mean treats failed slot conservatively as 0.0 idle cash -> (0.0 + 0.10) / 2 = 5.0%
    sum_row = sel_fail["summary_row"]
    assert int(sum_row["intended_picks_n"]) == 2
    assert int(sum_row["filled_picks_n"]) == 1
    assert int(sum_row["failed_exec_n"]) == 1
    assert np.isclose(float(sum_row["idle_cash_pct"]), 50.0)
    assert np.isclose(float(sum_row["mean_cash_wo_20d_pct"]), 5.0)
    # Explicit predeclared queue TRY_NEXT fills SYM_2 + SYM_3 without overwriting intended_df
    tn_df = sel_fail["try_next_df"]
    assert tn_df["symbol"].tolist() == ["SYM_2", "SYM_3"]


def test_p02_smoothed_multibagger_zero_pre_entry_contamination_and_invariance():
    ex_dates = pd.bdate_range("2024-01-01", periods=14)
    closes = np.array([300.0] * 5 + [100.0] * 9, dtype=np.float64)
    df = pd.DataFrame({
        "symbol": "PRE_CONTAM", "date": ex_dates, "series": "EQ",
        "open": closes, "high": closes, "low": closes, "close": closes,
        "raw_open": closes, "raw_close": closes, "price_adjustment_factor": 1.0, "share_action_verified": False,
    })
    out = compute_exact_outcomes_for_symbol_v2(df, exchange_dates=ex_dates, horizons=(5,), slippage_pct=0.002)
    # Signal at idx 4, entry at idx 5 @ 100.20, hold bars 5..10 all close @ 100 -> ZERO 2x/3x/5x touch!
    assert out.loc[4, "touch_2x_5d"] == 0.0
    assert out.loc[4, "touch_3x_5d"] == 0.0
    assert out.loc[4, "touch_5x_5d"] == 0.0
    assert out.loc[4, "touch_2x_raw_5d"] == 0.0
    assert out.loc[4, "max_mult_trail5_5d"] <= out.loc[4, "max_mult_raw_5d"] + 1e-12
    assert out.loc[4, "max_mult_trail5_5d"] < 1.0

    # Brief early spike + sustained 5x check: smoothed peak MUST NEVER exceed raw close peak
    ex2 = pd.bdate_range("2024-01-01", periods=25)
    c2 = np.array([100.0] * 5 + [550.0, 550.0, 120.0] + [320.0] * 6 + [150.0] * 11)
    df2 = pd.DataFrame({
        "symbol": "SPIKE_INV", "date": ex2, "series": "EQ",
        "open": c2, "high": c2, "low": c2, "close": c2,
        "raw_open": c2, "raw_close": c2, "price_adjustment_factor": 1.0, "share_action_verified": False,
    })
    out2 = compute_exact_outcomes_for_symbol_v2(df2, exchange_dates=ex2, horizons=(10,), slippage_pct=0.0)
    # Entry at bar 5 (550)... signal at bar 3 enters at bar 4 (100): hold bars [4..14] = [100, 550, 550, 120, 320*6, 150]
    assert out2.loc[3, "max_mult_trail5_10d"] <= out2.loc[3, "max_mult_raw_10d"] + 1e-12
    assert out2.loc[3, "touch_2x_10d"] >= out2.loc[3, "touch_3x_10d"] >= out2.loc[3, "touch_5x_10d"]
    assert out2.loc[3, "touch_2x_raw_10d"] >= out2.loc[3, "touch_2x_10d"]


def test_p04_round_trip_slippage_and_terminal_mark_distinction():
    ex_dates = pd.bdate_range("2024-01-01", periods=15)
    df_const = pd.DataFrame({
        "symbol": "CONST100", "date": ex_dates, "series": "EQ",
        "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0,
        "raw_open": 100.0, "raw_close": 100.0, "price_adjustment_factor": 1.0, "share_action_verified": False,
    })
    o_c = compute_exact_outcomes_for_symbol_v2(df_const, exchange_dates=ex_dates, horizons=(5,), slippage_pct=0.002)
    intended_const = 100.0 * 0.998 / (100.0 * 1.002) - 1.0  # -0.003992015968063872
    assert np.isclose(float(o_c.loc[0, "ret_mature_5d"]), intended_const, atol=1e-12)
    assert np.isclose(float(o_c.loc[0, "ret_last_close_5d"]), intended_const, atol=1e-12)
    assert np.isclose(float(o_c.loc[0, "ret_write_off_5d"]), intended_const, atol=1e-12)
    # Raw peak touch metric excludes exit slippage (100 / 100.2)
    assert np.isclose(float(o_c.loc[0, "max_mult_raw_5d"]), 100.0 / 100.2, atol=1e-12)

    # Positive & negative endpoint returns
    df_pn = df_const.copy()
    df_pn.loc[6, ["open", "high", "low", "close"]] = 120.0
    o_p = compute_exact_outcomes_for_symbol_v2(df_pn, exchange_dates=ex_dates, horizons=(5,), slippage_pct=0.002)
    assert np.isclose(float(o_p.loc[0, "ret_mature_5d"]), (120.0 * 0.998) / (100.0 * 1.002) - 1.0, atol=1e-12)

    df_pn.loc[6, ["open", "high", "low", "close"]] = 80.0
    o_n = compute_exact_outcomes_for_symbol_v2(df_pn, exchange_dates=ex_dates, horizons=(5,), slippage_pct=0.002)
    assert np.isclose(float(o_n.loc[0, "ret_mature_5d"]), (80.0 * 0.998) / (100.0 * 1.002) - 1.0, atol=1e-12)

    # Terminal event keeps unexecuted last-close mark distinct from executable exit & write-off
    ex_long = pd.bdate_range("2024-01-01", periods=50)
    df_term = pd.DataFrame({
        "symbol": "TERM_END", "date": ex_long[:12], "series": "EQ",
        "open": 100.0, "high": 112.0, "low": 99.0, "close": 110.0,
        "raw_open": 100.0, "raw_close": 110.0, "price_adjustment_factor": 1.0, "share_action_verified": False,
    })
    o_t = compute_exact_outcomes_for_symbol_v2(
        df_term, exchange_dates=ex_long, horizons=(20,), slippage_pct=0.002, terminal_event_map={"TERM_END": "DELISTING"}
    )
    assert o_t.loc[0, "status_20d"] == "ENDED_DELISTING"
    assert np.isnan(o_t.loc[0, "ret_mature_20d"])
    assert np.isclose(float(o_t.loc[0, "ret_last_close_20d"]), 110.0 / 100.2 - 1.0, atol=1e-12)
    assert np.isclose(float(o_t.loc[0, "ret_write_off_20d"]), -1.0, atol=1e-12)


def test_p03_episode_pre_target_capture_rejects_post_double_and_later_run():
    # Synthetic episode: base at sess 0 (price 100), hits 2x (close >= 200) cleanly by sess 5..10,
    # horizon 20d ends at sess 21. After sess 21, stock has a separate later run at sess 28..35!
    ex_dates = pd.bdate_range("2024-01-01", periods=55)
    px = np.concatenate([
        np.full(5, 100.0),         # 0..4 (base sess 0, entry=100, price flat at 100)
        np.full(8, 220.0),         # 5..12 -> hits 2x raw at 5, t5 at 7 (WELL before end=21)
        np.full(15, 220.0),        # 13..27 -> stalls at 220 past ep1 end (21)
        np.full(10, 460.0),        # 28..37 -> separate 2nd run to 460 (doubles from 220 ONLY after sess 27!)
        np.full(17, 460.0),
    ])
    df = pd.DataFrame({
        "symbol": "TWICE", "date": ex_dates, "series": "EQ",
        "open": px, "high": px, "low": px, "close": px,
        "raw_open": px, "raw_close": px, "price_adjustment_factor": 1.0, "share_action_verified": False,
    })
    out = compute_exact_outcomes_for_symbol_v2(df, exchange_dates=ex_dates, horizons=(20,), slippage_pct=0.0)
    # Extract episode from sess 0 only (one isolated ground-truth episode for ep1)
    ep_base = out.iloc[[0]].copy()
    eps = extract_multibagger_episodes_v2(ep_base, target_mult=2.0, horizon=20, min_spacing_sessions=25)
    assert len(eps) == 1
    assert pd.notna(eps.loc[0, "first_raw_target_sess"]) and int(eps.loc[0, "first_raw_target_sess"]) == 5
    assert pd.notna(eps.loc[0, "first_smooth_target_sess"]) and int(eps.loc[0, "first_smooth_target_sess"]) == 7
    assert int(eps.loc[0, "horizon_end_sess"]) == 21

    # Case A: TM picks at sess 10 (AFTER ep1 already hit 2x at sess 5/7, BEFORE end 21) -> broad overlap YES, pre-target NO!
    sig_post = out.iloc[[10]].copy()
    sig_post["strategy"] = "TM_LATE_PICK"
    cap_post = evaluate_episode_capture_v2(eps, sig_post, horizon=20)
    assert int(cap_post.loc[0, "broad_overlap_episodes"]) == 1
    assert int(cap_post.loc[0, "pre_target_captured_episodes"]) == 0

    # Case B: Signal fires at sess 3 (entry open at bar 4 = 100.0, jumps to 220 at bar 5 < ep end 21) -> pre-target capture YES!
    sig_early = out.iloc[[3]].copy()
    sig_early["strategy"] = "EARLY_PICK"
    cap_early = evaluate_episode_capture_v2(eps, sig_early, horizon=20)
    assert int(cap_early.loc[0, "pre_target_captured_episodes"]) == 1

    # Case C: Signal near end of old episode (say sess 2 before a late ep1 hit? Construct ep starting at 0 hitting 2x at 18, end=21;
    # signal at sess 16 misses ep1's 2x peak at 18 and only doubles on its own entry at sess 30 > 21!)
    px2 = np.concatenate([
        np.full(18, 100.0),        # 0..17
        np.full(5, 220.0),         # 18..22 -> ep1 hits 2x raw at 18, t5=20 (end=21)
        np.full(10, 460.0),        # 23..32 -> signal at sess 16 (entry 100) vs sig at sess 17 (entry 220 -> doubles at 25 > 21!)
        np.full(22, 460.0),
    ])
    # Use sig at sess 16 vs sig at sess 17: at sess 17 (entry at bar 18 = 220, hits 460 only at bar 25 >= 21)
    # Better: ep1 base sess 0 entry=100, hits 2x raw+t5 by sess 15 (px=220 at 11..16 -> t5=220 by 13!), ep1 end=21;
    # signal at sess 14 (BEFORE first_target? no, put first_target at sess 18: px=220 at 14..22 -> first_raw=14, first_t5=16):
    px3 = np.concatenate([
        np.full(14, 100.0),        # 0..13
        np.full(9, 220.0),         # 14..22 -> ep0 hits 2x raw at 14, t5 at 16, ep0 end=21
        np.full(15, 460.0),        # 23..37 -> separate run! Signal at sess 15 (between raw=14 & t5=16, entry=220) doubles at 23 >= 21!
        np.full(17, 460.0),
    ])
    df3 = pd.DataFrame({
        "symbol": "SEP_RUN", "date": ex_dates, "series": "EQ",
        "open": px3, "high": px3, "low": px3, "close": px3,
        "raw_open": px3, "raw_close": px3, "price_adjustment_factor": 1.0, "share_action_verified": False,
    })
    out3 = compute_exact_outcomes_for_symbol_v2(df3, exchange_dates=ex_dates, horizons=(20,), slippage_pct=0.0)
    ep3 = extract_multibagger_episodes_v2(out3.iloc[[0]].copy(), target_mult=2.0, horizon=20, min_spacing_sessions=25)
    sig_late_run = out3.iloc[[15]].copy()
    sig_late_run["strategy"] = "LATE_RUN_SIG"
    # Even though LATE_RUN_SIG at sess 15 has own touch_2x_20d == 1.0 (at sess 23/25), that doubling happened AFTER ep0 ended (21)!
    cap_lr = evaluate_episode_capture_v2(ep3, sig_late_run, horizon=20)
    assert int(cap_lr.loc[0, "pre_target_captured_episodes"]) == 0

    # Target-specific 3x consistency (not hardcoded touch_2x)
    out40 = compute_exact_outcomes_for_symbol_v2(df, exchange_dates=ex_dates, horizons=(40,), slippage_pct=0.0)
    ep40_3x = extract_multibagger_episodes_v2(out40.iloc[[0]].copy(), target_mult=3.0, horizon=40, min_spacing_sessions=25)
    assert len(ep40_3x) == 1 and float(ep40_3x.loc[0, "target_mult"]) == 3.0
    sig40_e = out40.iloc[[3]].copy()
    sig40_e["strategy"] = "PICK_3X"
    cap40_3x = evaluate_episode_capture_v2(ep40_3x, sig40_e, horizon=40)
    assert np.isclose(float(cap40_3x.loc[0, "sig_prec_target_pct"]), 100.0)
    assert int(cap40_3x.loc[0, "pre_target_captured_episodes"]) == 1


def test_p11_holding_path_observability_vs_endpoint_return():
    ex_dates = pd.bdate_range("2024-01-01", periods=30)
    df = pd.DataFrame({
        "symbol": "GAP_HOLD", "date": ex_dates, "series": "EQ",
        "open": 100.0, "high": 102.0, "low": 99.0, "close": 100.0,
        "raw_open": 100.0, "raw_close": 100.0, "price_adjustment_factor": 1.0, "share_action_verified": False,
    })
    # Drop 1 intermediate session during H=5 hold for signal at idx 4 (entry=5, end=10 -> drop ex_dates[7]!)
    df_gap = df.drop(index=[7]).reset_index(drop=True)
    o_gap = compute_exact_outcomes_for_symbol_v2(df_gap, exchange_dates=ex_dates, horizons=(5,), slippage_pct=0.002)
    # Signal 4 has valid endpoint close at ex_dates[10] -> endpoint return valid, BUT incomplete path!
    assert o_gap.loc[4, "status_5d"] == "MATURE_ENDPOINT_INCOMPLETE_PATH"
    assert bool(o_gap.loc[4, "endpoint_complete_5d"]) is True
    assert bool(o_gap.loc[4, "path_complete_5d"]) is False
    assert np.isfinite(float(o_gap.loc[4, "ret_mature_5d"]))
    # Unresolved path metrics MUST be NaN when a missing session could change min/max/first-passage!
    assert np.isnan(o_gap.loc[4, "mae_5d"])
    assert np.isnan(o_gap.loc[4, "mfe_high_5d"])
    assert np.isnan(o_gap.loc[4, "max_mult_raw_5d"])
    assert np.isnan(o_gap.loc[4, "touch_2x_5d"])

    # Exact barrier ordering: if up +5% hits cleanly BEFORE missing bar (bar 6 < missing bar 7), barrier=1.0;
    # if neither hit before bar 7 and up only hits at bar 8, barrier MUST be unresolved NaN!
    df_b = df.copy()
    df_b.loc[6, "close"] = 107.0
    df_b.loc[6, "high"] = 107.0
    o_b1 = compute_exact_outcomes_for_symbol_v2(df_b.drop(index=[7]).reset_index(drop=True), exchange_dates=ex_dates, horizons=(20,))
    assert o_b1.loc[4, "up5_dn5_20d"] == 1.0

    df_b2 = df.copy()
    df_b2.loc[8, "close"] = 107.0
    df_b2.loc[8, "high"] = 107.0
    o_b2 = compute_exact_outcomes_for_symbol_v2(df_b2.drop(index=[7]).reset_index(drop=True), exchange_dates=ex_dates, horizons=(20,))
    assert np.isnan(o_b2.loc[4, "up5_dn5_20d"])


def test_p12_overlay_missing_outcome_audit_and_post_attrition_balance():
    from research.eval_v2.overlay_parity import evaluate_rank_overlay_diagnostics_v2

    dts = pd.bdate_range("2024-01-01", periods=5)
    dt0, dt1 = dts[2], dts[3]
    # Build 105-symbol mock universe + 2 simple mock strategy objects preserving candidate parity
    uni = {}
    out_rows = []
    for i in range(105):
        sym = "LOWPX" if i == 0 else ("FAIL_EXEC" if i == 1 else f"S{i:03d}")
        rpx = 15.0 if i == 0 else 100.0
        df_s = pd.DataFrame({
            "date": dts, "open": rpx, "high": rpx * 1.02, "low": rpx * 0.99, "close": rpx,
            "raw_close": rpx, "score_nat": 200.0 - i, "score_ov": float(i) if i < 2 else (200.0 - i),
        })
        if sym == "LOWPX":
            df_s.loc[df_s["date"] == dt1, ["score_nat", "score_ov"]] = -999.0  # Not in top-5 on dt1
        uni[sym] = df_s
        for dt_cur, s_idx in ((dt0, 2), (dt1, 3)):
            if sym == "LOWPX" and dt_cur == dt0:
                continue  # Intentionally absent from outcomes (raw price in Rs 10..20)
            is_ok = sym != "FAIL_EXEC"
            out_rows.append({
                "symbol": sym, "date": dt_cur, "sess_idx": s_idx, "exec_ok": is_ok,
                "entry_reject_reason": "OK" if is_ok else "MISSING_NEXT_EXCHANGE_BAR",
                "ret_mature_20d": 0.10 if is_ok else np.nan,
                "ret_last_close_20d": 0.10 if is_ok else np.nan,
                "ret_write_off_20d": 0.10 if is_ok else np.nan,
            })

    class _MockStrat:
        def __init__(self, col):
            self.col = col
        def select_entry_candidates(self, universe, dec_dt, holdings, cfg):
            rows = []
            for sym, df in universe.items():
                r = df[df["date"] == dec_dt]
                if not r.empty:
                    rows.append((sym, float(r[self.col].iloc[0]), float(r["raw_close"].iloc[0])))
            rows.sort(key=lambda x: (-x[1], x[0]))
            return pd.DataFrame({"rank": np.arange(1, len(rows) + 1), "raw_close": [r[2] for r in rows]}, index=[r[0] for r in rows])

    out_df = pd.DataFrame(out_rows)
    ov_sum, ov_del = evaluate_rank_overlay_diagnostics_v2(
        _MockStrat("score_nat"), _MockStrat("score_ov"), uni, uni, out_df, [dt0, dt1], None, budgets=(5,), horizons=(20,), label="TST_OV"
    )
    nat_r = ov_sum[ov_sum["variant"] == "NATIVE"].iloc[0]
    ov_r = ov_sum[ov_sum["variant"] == "OVERLAY"].iloc[0]
    assert int(nat_r["intended_picks_n"]) == 10 and int(ov_r["intended_picks_n"]) == 10
    assert int(nat_r["missing_outcome_n"]) == 1 and int(nat_r["missing_raw_px_10_20_n"]) == 1
    assert int(nat_r["exec_failed_n"]) == 2
    assert int(ov_r["missing_outcome_n"]) == 0 and int(ov_r["exec_failed_n"]) == 0
    assert int(nat_r["exec_ok_n"]) == 7 and int(ov_r["exec_ok_n"]) == 10
    # Verify both standard AND equal-count/cash-aware deltas exist with coverage metadata
    modes = set(ov_del["comparison_mode"])
    assert {"FILLED_EXECUTABLE_UNWEIGHTED_DATES", "SAME_DATE_EQUAL_EXEC_COUNT", "SAME_DATE_CASH_AWARE_INTENDED"}.issubset(modes)

    # Matching P1.2: verify initial decision-date match count invariant + post-attrition balance/coverage metrics reported
    sig_m = pd.DataFrame({
        "symbol": ["T1", "T2", "T3"], "signal_date": [dt0, dt0, dt0], "strata": [1, 1, 1],
        "beta_252": [1.0, 1.0, 1.0], "vol_63": [0.25, 0.25, 0.25],
        "ret_mature_60d": [0.10, 0.12, np.nan], "ret_last_close_60d": [0.10, 0.12, -0.20], "ret_write_off_60d": [0.10, 0.12, -1.0],
    })
    elig_m = pd.DataFrame({
        "symbol": ["C1", "C2", "C3"], "date": [dt0, dt0, dt0], "strata": [1, 1, 1],
        "beta_252": [1.0, 1.02, 2.5], "vol_63": [0.25, 0.25, 0.25],
        "ret_mature_60d": [0.05, 0.06, np.nan], "ret_last_close_60d": [0.05, 0.06, -0.10], "ret_write_off_60d": [0.05, 0.06, -1.0],
    })
    rm = match_controls_v2(sig_m, elig_m, match_cols=["_dt", "strata"], balance_cols=["beta_252", "vol_63"], eval_horizons=(60,))
    assert rm["matched_n"] == 3  # Initial matching NEVER drops C3/T3 on missing ret_mature_60d!
    r_mat60 = [r for r in rm["outcome_results"] if r["scenario"] == "ret_mature_60d"][0]
    assert np.isclose(r_mat60["post_attrition_coverage_pct"], round(200.0 / 3.0, 2), atol=0.05)
    assert np.isfinite(r_mat60["post_attrition_max_abs_smd"])
    assert r_mat60["inference_scope"] == "CONSERVATIVE_ONE_AXIS_SENSITIVITY"


def test_multibagger_detail_row_actionable_and_missing_timestamps():
    # Exact reproduction of row-level capture leakage + missing target-time fallback removal
    eps = pd.DataFrame([{
        "episode_id": "SYN|10",
        "symbol": "SYN",
        "base_sess": 10,
        "base_date": pd.Timestamp("2024-01-15"),
        "base_entry_fill": 100.0,
        "first_raw_target_sess": 20,
        "first_smooth_target_sess": 22,
        "first_target_sess": 20,
        "horizon_end_sess": 50,
        "ep_max_mult_raw": 3.0,
        "horizon_d": 20,
        "target_mult": 2.0,
    }])
    sigs = pd.DataFrame([
        # Signal A: pre-target, mature return 0.10, did NOT hit 2x -> MUST be is_pre_target_actionable=False!
        {
            "strategy": "ARM", "symbol": "SYN", "sess_idx": 12, "date": pd.Timestamp("2024-01-17"),
            "entry_fill": 105.0, "ret_mature_20d": 0.10, "touch_2x_20d": 0.0,
            "first_t5_2x_sess_20d": np.nan, "first_raw_2x_sess_20d": np.nan,
        },
        # Signal B: pre-target, mature return 1.20, own first target sess=30 (<50) -> MUST be True!
        {
            "strategy": "ARM", "symbol": "SYN", "sess_idx": 14, "date": pd.Timestamp("2024-01-19"),
            "entry_fill": 108.0, "ret_mature_20d": 1.20, "touch_2x_20d": 1.0,
            "first_t5_2x_sess_20d": 30.0, "first_raw_2x_sess_20d": 28.0,
        },
        # Signal C: pre-target, own_target_hit=True, but doubled OUTSIDE episode horizon (55 >= 50) -> MUST be False!
        {
            "strategy": "ARM", "symbol": "SYN", "sess_idx": 16, "date": pd.Timestamp("2024-01-23"),
            "entry_fill": 110.0, "ret_mature_20d": 1.15, "touch_2x_20d": 1.0,
            "first_t5_2x_sess_20d": 55.0, "first_raw_2x_sess_20d": 53.0,
        },
        # Signal D: fires at sess 19 (T-1, enters at target session 20 open) -> allowed pre-target True!
        {
            "strategy": "ARM", "symbol": "SYN", "sess_idx": 19, "date": pd.Timestamp("2024-01-26"),
            "entry_fill": 120.0, "ret_mature_20d": 1.05, "touch_2x_20d": 1.0,
            "first_t5_2x_sess_20d": 35.0, "first_raw_2x_sess_20d": 32.0,
        },
    ])

    sum_df, det_df = evaluate_episode_capture_v2(eps, sigs, horizon=20, return_details=True)
    assert int(sum_df.loc[0, "captured_episodes"]) == 1
    det_by_s = det_df.set_index("sess_idx")
    assert bool(det_by_s.loc[12, "own_target_hit"]) is False
    assert bool(det_by_s.loc[12, "is_pre_target_actionable"]) is False
    assert bool(det_by_s.loc[14, "is_pre_target_actionable"]) is True
    assert bool(det_by_s.loc[16, "is_pre_target_actionable"]) is False
    assert bool(det_by_s.loc[19, "is_pre_target_actionable"]) is True

    # Missing target-time timestamps MUST NOT fall back permissively; unresolved cases preserved separately
    eps_missing_ts = eps.copy()
    eps_missing_ts["first_target_sess"] = np.nan
    s_miss_ep, d_miss_ep = evaluate_episode_capture_v2(eps_missing_ts, sigs.iloc[[1]].copy(), horizon=20, return_details=True)
    assert int(s_miss_ep.loc[0, "captured_episodes"]) == 0
    assert int(s_miss_ep.loc[0, "unresolved_target_time_rows"]) >= 1
    assert bool(d_miss_ep.loc[0, "is_pre_target_actionable"]) is False
    assert bool(d_miss_ep.loc[0, "is_unresolved_target_time"]) is True

    sigs_missing_ts = sigs.iloc[[1]].copy()
    sigs_missing_ts["first_t5_2x_sess_20d"] = np.nan
    sigs_missing_ts["first_raw_2x_sess_20d"] = np.nan
    s_miss_sig, d_miss_sig = evaluate_episode_capture_v2(eps, sigs_missing_ts, horizon=20, return_details=True)
    assert int(s_miss_sig.loc[0, "captured_episodes"]) == 0
    assert int(s_miss_sig.loc[0, "unresolved_target_time_rows"]) >= 1
    assert bool(d_miss_sig.loc[0, "is_pre_target_actionable"]) is False
    assert bool(d_miss_sig.loc[0, "is_unresolved_target_time"]) is True


