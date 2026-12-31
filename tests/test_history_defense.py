from collections import Counter

import pytest

from eval import history_button as button
from eval import history_defense as defense


@pytest.mark.parametrize("line,sign,chips,kind,change,receipts", [
    ("bet:500/fold",-1,1000,"fold",-2500,3000),
    ("bet:500/fold",0,1000,"fold",-1000,1500),
    ("bet:500/fold",1,1000,"fold",500,0),
    ("bet:500/call",-1,-1500,"call",2500,3000),
    ("bet:500/call",1,1500,"call",-500,0),
    ("bet:500/raise:3000/fold",1,-1500,"raise",3000,0),
    ("bet:500/raise:3000/call",0,0,"raise",0,1500),
    ("bet:500/raise:3000/allin:19000/fold",-1,4000,"raise",-5500,3000),
])
def test_response_is_from_defenders_seat(monkeypatch,line,sign,chips,kind,change,receipts):
    monkeypatch.setattr(button,"showdown",lambda key:sign)
    monkeypatch.setattr(button,"settle",lambda *args:sign*1000)
    row=dict(actions="raise:1000/call/check/check/check/check/check/"+line,
             seat=1,deal="1:0",chips=chips)
    band,move,counts=defense.reply(row)
    assert band=="large" and move==kind
    assert (counts["cost"],counts["pot"],counts["receipts"])==(500,3000,receipts)
    assert counts["chips"]==change
    assert defense.reply(dict(row,seat=0)) is None


def test_empty_and_mismatched_reference():
    base=dict(count=0,chips=0)
    row=defense.summarize([Counter()]*10,base)
    assert row["interval95"] is row["required"] is row["actual"] is None
    with pytest.raises(ValueError,match="population"):
        defense.summarize([Counter(count=1)],base)
    with pytest.raises(ValueError,match="population"):
        defense.summarize([Counter(button_chips=-1)],base)
    with pytest.raises(ValueError,match="chip totals"):
        defense.summarize([Counter(count=1,pot=1000,cost=501)],dict(base,count=1))
    with pytest.raises(ValueError,match="Reference size"):
        defense.report({},range(10),{"button_hands":2000})



def test_button_panel_keeps_perspectives_and_rejects_damage(monkeypatch):
    from copy import deepcopy
    from eval.history_button_view import table, validate

    monkeypatch.setattr(button,"showdown",lambda key:1)
    monkeypatch.setattr(button,"settle",lambda *args:1000)
    row=dict(actions="raise:1000/call/check/check/check/check/check/bet:500/fold",
             seat=1,deal="1:0",chips=1000)
    sample=[row]+[dict(actions="fold",seat=1)]*99
    button_rows=button.collect(sample)
    replies=defense.collect(sample)
    baseline=button.report({a:[button_rows]*10 for a in button.ARMS},range(10))
    data=defense.report({a:[replies]*10 for a in button.ARMS},range(10),baseline)
    scope=dict(blocks=10,paired_hands=2000)
    validate(baseline,data,scope)
    text=table("Example",baseline,data,"large","total")
    assert "10 replies" in text and "+0.00 BB/100" in text and "+5.00" in text
    assert "16.67%" in text and text.count("No cases")==2
    for invalid in (dict(required=.4),dict(actual=.3),dict(wins=11),dict(count=5),
                    dict(chips=0,bb100=0),dict(interval95=[8,2]),dict(cost=-1)):
        broken=deepcopy(data)
        broken["total"]["large"]["fold"].update(invalid)
        with pytest.raises(ValueError):
            validate(baseline,broken,scope)
    with pytest.raises(ValueError):
        validate(baseline,data,dict(scope,blocks=9))
    broken=deepcopy(baseline)
    broken["total"]["delta"].update(chips=500,bb100=.5)
    with pytest.raises(ValueError,match="paired"):
        validate(broken,data,scope)

