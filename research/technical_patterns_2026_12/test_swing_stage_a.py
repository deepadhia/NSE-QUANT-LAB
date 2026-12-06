"""Conservative synthetic failure-mode gates for structural-stop Stage A."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from swing_stage_a import simulate, attempt_entry, cfg, last_sequence, detect_symbol, PANEL
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy


def fixture(n=350):
    dates=pd.bdate_range("2023-01-02",periods=n)
    d=pd.DataFrame({"symbol":"TEST","date":dates,"series":"EQ",
                    "open":100.,"high":101.,"low":99.,"close":100.,"raw_open":100.,
                    "raw_high":101.,"raw_low":99.,"raw_close":100.,"turnover":1e9,"price_adjustment_factor":1.,
                    "adt_prev":1e9,"sig_prev":.02})
    timeline={"dates":list(dates)}
    timeline.update({v:(i,dates[i+1] if i+1<n else pd.NaT) for i,v in enumerate(dates)})
    entry={"status":"FILLED","entry_i":260,"entry_date":dates[260],"entry_raw_open":100.,
           "entry_fill":100.,"entry_adjusted":100.,"entry_factor":1.,"shares":100,
           "buy_fee":0.,"buy_slippage":0.,"stop_pct":.04,"initial_r":4.,
           "stop_adjusted":96.,"notional":10000.}
    return d,timeline,entry


def test_stop_first_on_ambiguous_day_and_gap_through_stop():
    d,t,e=fixture()
    d.loc[261,["high","low"]]=[110.,95.]
    r=simulate(d,e,2,t,TrendMomentumPITStrategy(config=cfg()),cfg())
    assert r["exit_reason"]=="STOP" and r["ambiguous"]
    d.loc[261,["raw_open","open","high","low"]]=[93.,93.,95.,92.]
    r=simulate(d,e,2,t,TrendMomentumPITStrategy(config=cfg()),cfg())
    assert r["exit_reason"]=="STOP_GAP" and r["exit_nominal_fill"]<96.


def test_entry_day_touch_exits_next_open():
    d,t,e=fixture()
    d.loc[260,"low"]=95.
    d.loc[261,"raw_open"]=92.
    r=simulate(d,e,2,t,TrendMomentumPITStrategy(config=cfg()),cfg())
    assert r["entry_day_touch"] and r["exit_reason"]=="ENTRY_DAY_TOUCH_NEXT_OPEN"
    assert r["exit_date"]==d.date.iloc[261]


def test_timeout_and_missing_held_session():
    d,t,e=fixture()
    r=simulate(d,e,2,t,TrendMomentumPITStrategy(config=cfg()),cfg())
    assert r["exit_reason"]=="TIME_40_OPEN" and r["hold_sessions"]==40
    d=d.drop(index=270).reset_index(drop=True)
    r=simulate(d,e,2,t,TrendMomentumPITStrategy(config=cfg()),cfg())
    assert r["status"]=="MISSING_HELD_BAR"


def test_first_order_rejection_and_stop_cap():
    d,t,_=fixture()
    rec={"symbol":"TEST","signal_i":259,"signal_date":d.date.iloc[259],"stop_adjusted":90.}
    s=TrendMomentumPITStrategy(config=cfg())
    r=attempt_entry(d,rec,t,s,cfg())
    assert r["status"]=="STOP_GT_8PCT"
    d.loc[260,"raw_open"]=110.
    r=attempt_entry(d,rec,t,s,cfg())
    assert r["status"]=="GAP_CAP"


def test_open_fill_ignores_complete_entry_day_ohlcv():
    d,t,_=fixture()
    rec={"symbol":"TEST","signal_i":259,"signal_date":d.date.iloc[259],"stop_adjusted":96.}
    s=TrendMomentumPITStrategy(config=cfg())
    a=attempt_entry(d,rec,t,s,cfg())
    changed=d.copy()
    changed.loc[260,["high","low","close","raw_high","raw_low","raw_close","turnover"]]=[150.,50.,80.,150.,50.,80.,1.]
    b=attempt_entry(changed,rec,t,s,cfg())
    assert a["status"]==b["status"]=="FILLED"
    assert (a["entry_fill"],a["shares"],a["buy_fee"])==(b["entry_fill"],b["shares"],b["buy_fee"])


def test_verified_split_basis_preserves_target_economics():
    d,t,e=fixture()
    d.loc[261,["open","high","low","close","raw_open","raw_high","raw_low","raw_close"]]=[100.,108.,99.,108.,100.,108.,99.,108.]
    base=simulate(d,e,2,t,TrendMomentumPITStrategy(config=cfg()),cfg())
    split=d.copy()
    split.loc[261,["raw_open","raw_high","raw_low","raw_close","price_adjustment_factor"]]=[50.,54.,49.5,54.,2.]
    action=simulate(split,e,2,t,TrendMomentumPITStrategy(config=cfg()),cfg())
    assert action["status"]==base["status"]=="FILLED"
    assert action["exit_reason"]==base["exit_reason"]=="TARGET"
    assert action["shares_at_exit_analytic"]==2*base["shares_at_exit_analytic"]
    # The adjusted gross payoff is identical. Nominal-price-dependent slippage
    # and rounded exchange fees can differ slightly across the split basis.
    assert np.isclose(action["gross_r"],base["gross_r"])
    assert abs(action["net_pnl"]-base["net_pnl"])<0.25


def test_pivot_sequence_strict_order():
    p=[(10,"high",110.,15),(20,"low",100.,25),(30,"high",108.,35),(40,"low",104.,45)]
    assert [x[0] for x in last_sequence(p,"HLHL",0)]==[10,20,30,40]
    assert last_sequence(p,"LHLHL",0) is None


def test_real_nonempty_pattern_prefix_and_future_perturbation():
    d=pd.read_parquet(PANEL,filters=[("symbol","=","HINDALCO")])
    d=d[(d.date>="2022-01-01")&(d.date<="2026-10-30")].reset_index(drop=True)
    cut=pd.Timestamp("2024-09-27")
    _,a,_=detect_symbol(d[d.date<=cut])
    assert any(z["pattern"]=="P05_IHNS" and z["signal_date"]==cut for z in a)
    changed=d.copy()
    changed.loc[changed.date>cut,["high","low","close","volume"]]*=3
    _,b,_=detect_symbol(changed)
    aa=sorted((z["pattern"],z["signal_date"]) for z in a)
    bb=sorted((z["pattern"],z["signal_date"]) for z in b if z["signal_date"]<=cut)
    assert aa==bb
