"""Validation diagnostics and non-repeating practice rounds."""
import math

import pytest

from eval.hidden_size import score
from eval.size_diagnostics import coverage, decompose
from learning import drills
from serve import api


def example():
    hand = dict(strategy=[.1,.2,.7],evs=[0.,20.,40.])
    row = dict(file="a",combo="3d3h",hide="75",keep="33",strength="Three of a kind",
               target_raise="raise:800",source_raise="raise:400",solver_pot=100,
               solver=hand["strategy"],control=[.2,.1,.7],live=[.2,.7,.1],
               transfer=[.1,.1,.8],adjusted=[.1,.5,.4])
    other = dict(file="a",combo="3d3h",hide="33",keep="75",strength="Three of a kind",
                 target_raise="raise:400",source_raise="raise:800",transfer=[.1,.2,.7])
    for name, metrics in (("control","baseline"),("transfer","candidate"),("adjusted","capped")):
        row[metrics] = score(row[name],hand,100)
    return row, other, hand


def test_cap_cost_uses_exact_call_raise_difference_and_no_shove_ev():
    row, other, hand = example()
    data = decompose(row, other, hand)
    assert data["moved_to_call"] == pytest.approx(.4)
    assert data["cap_gap_delta"] == pytest.approx(.08)
    assert data["model_tv"] == 0
    assert data["live_menu_tv_delta"] == pytest.approx(.5)
    assert "live_gap" not in data
    assert math.isclose(data["model_tv_delta"]+data["size_tv_delta"]+data["cap_tv_delta"],
                        data["capped_tv"]-data["control_tv"])


@pytest.mark.parametrize("field,value", [("file","other"),("combo","4s4d"),("keep","33"),
                                         ("target_raise","raise:401")])
def test_incompatible_reversal(field,value):
    row, other, hand = example()
    other[field] = value
    with pytest.raises(ValueError):
        decompose(row,other,hand)


def test_reject_changed_predictions_and_labels():
    row, other, hand = example()
    with pytest.raises(ValueError):
        decompose(dict(row,adjusted=[.1,.1,.8]),other,hand)
    with pytest.raises(ValueError):
        decompose(row,other,dict(hand,evs=[0,10,20]))


def test_practice_counts_and_rounds():
    bank = drills._bank()
    summary = coverage(bank)
    assert sum(r["drills"] for r in summary.values())==len(bank)
    for filters in [{},*({"strength":s} for s in summary)]:
        keys,_ = drills.practice_pool(filters)
        previous = keys[0]
        for seed in (0,3,4294967295):
            cursor = dict(seed=seed,index=0,offset=0)
            seen = set()
            while cursor:
                req = dict(filters=filters,previous=previous,cursor=cursor)
                question = api("/api/drill",req)
                assert question == api("/api/drill",req)
                assert question["key"] not in seen
                if len(keys)>1:
                    assert question["key"] != previous
                assert question["position"] == len(seen)+1
                assert not {"best","mix","evs"} & set(question)
                previous = question["key"]
                seen.add(previous)
                cursor = question["cursor"]
            assert set(keys)==seen


def test_singleton_and_shifted_first():
    key, cursor = drills.round_pick(["a"],"a",dict(seed=5,index=0,offset=0))
    assert key=="a" and cursor is None
    trial=dict(seed=52,index=0,offset=0)
    first,_ = drills.round_pick(["a","b"],"",trial)
    other, cursor = drills.round_pick(["a","b"],first,trial)
    assert other != first
    assert drills.round_pick(["a","b"],other,cursor) == (first,None)
    with pytest.raises(ValueError,match="changed"):
        drills.round_pick(["a","b"],first,cursor)


@pytest.mark.parametrize("cursor", [None,{},dict(seed=True,index=0,offset=0),
                            dict(seed=0,index=-1,offset=0),dict(seed=0,index=0,offset=2),
                            dict(seed=0,index=2,offset=0),dict(seed=2**32,index=0,offset=0)])
def test_invalid_cursor(cursor):
    with pytest.raises(ValueError):
        drills.round_pick(["a","b"],"",cursor)
