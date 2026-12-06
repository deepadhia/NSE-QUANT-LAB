"""Failure-mode checks for isolated pattern-entry/production-exit replay."""
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0,str(Path(__file__).parent))
from exit_compatibility import decorate, simulate_trend, ARMS
from swing_stage_a import cfg
from nse_quant_lab.strategies.trend_momentum_pit import TrendMomentumPITStrategy
from nse_quant_lab.strategies.minervini import MinerviniStrategy
from test_swing_stage_a import fixture


def setup():
    d,_,e=fixture()
    d["volume"]=1_000_000.
    d["share_action_verified"]=False
    dates=list(d.date)
    timeline={"dates":dates,"index":{x:i for i,x in enumerate(dates)}}
    return d,e,timeline,{"symbol":"TEST"}


def test_production_ema_predicate_queues_next_open_and_excludes_exit_day_range():
    d,e,t,r=setup()
    d.loc[261,["close","raw_close","low","raw_low"]]=[90.,90.,89.,89.]
    d.loc[262,["open","raw_open","high","raw_high","low","raw_low"]]=[88.,88.,180.,180.,10.,10.]
    d=decorate(d)
    x=simulate_trend(d,r,e,ARMS[0],t,TrendMomentumPITStrategy(config=cfg()))
    assert x["status"]=="FILLED" and x["exit_reason"]=="STRUCTURAL_EMA100"
    assert x["exit_date"]==d.date.iloc[262]
    assert x["mae_pct"]>-20 and x["mfe_pct"]<20


def test_production_sma_predicate_is_close_based():
    d,e,t,r=setup()
    d.loc[261,["close","raw_close","low","raw_low"]]=[90.,90.,89.,89.]
    d=decorate(d)
    x=simulate_trend(d,r,e,ARMS[1],t,MinerviniStrategy(config=cfg()))
    assert x["status"]=="FILLED" and x["exit_reason"]=="STRUCTURAL_SMA150"
    assert x["exit_date"]==d.date.iloc[262]


def test_missing_held_bar_cannot_be_skipped():
    d,e,t,r=setup()
    d=d.drop(index=261).reset_index(drop=True)
    d=decorate(d)
    x=simulate_trend(d,r,e,ARMS[0],t,TrendMomentumPITStrategy(config=cfg()))
    assert x["status"]=="MISSING_HELD_BAR"


def test_no_trigger_is_censored_without_fake_liquidation():
    d,e,t,r=setup()
    d=decorate(d)
    x=simulate_trend(d,r,e,ARMS[1],t,MinerviniStrategy(config=cfg()))
    assert x["status"]=="CENSORED_OPEN" and "net_pnl" not in x
