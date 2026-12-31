from collections import Counter

import pytest

from eval import history_button as button


def row(line, chips, prior=1000, seat=1):
    return dict(actions=f"raise:{prior}/call/check/check/check/check/check/"+line,
                deal="1:0",seat=seat,chips=chips)


def cards(monkeypatch, sign):
    monkeypatch.setattr(button,"showdown",lambda key:sign)
    monkeypatch.setattr(button,"settle",lambda key,seat,line:sign*int(line.split("/")[0][6:]))


@pytest.mark.parametrize("line,sign,chips,reply,gain", [
    ("bet:500/fold",-1,1000,"fold",2000),
    ("bet:500/fold",0,1000,"fold",1000),
    ("bet:500/fold",1,1000,"fold",0),
    ("bet:500/call",-1,-1500,"call",-500),
    ("allin:19000/call",1,20000,"call",19000),
    ("bet:500/raise:3000/fold",1,-1500,"raise",-2500),
    ("bet:500/raise:3000/call",0,0,"raise",0),
    ("bet:500/raise:3000/allin:19000/fold",-1,4000,"raise",5000),
    ("bet:500/allin:19000/call",-1,-20000,"raise",-19000),
])
def test_all_replies_against_same_check(monkeypatch,line,sign,chips,reply,gain):
    cards(monkeypatch,sign)
    band,stats=button.compare(row(line,chips))
    assert band=="large" and stats["chips"]==stats[reply+"_chips"]==gain
    assert stats["played"]==chips and stats["check"]==1000*sign
    assert stats["bets"]==stats[reply]==1


def test_scope_and_failed_checks(monkeypatch):
    cards(monkeypatch,-1)
    assert button.compare(row("check",-999,999))==("small",Counter(checked=1))
    assert button.compare(row("bet:500/call",-1500,seat=0)) is None
    assert button.compare(dict(actions="raise:1000/fold",seat=1)) is None
    assert button.compare(dict(actions="raise:1000/call/check/check/check/check/bet:100/call",seat=1)) is None
    for line in ["bet:500","bet:500/call","check","bet:500/check","bet:500/fold/call"]:
        with pytest.raises(ValueError):
            button.compare(row(line,0))
    with pytest.raises(ValueError,match="Incomplete button"):
        button.collect([])


def test_pairing_and_negative_subtotals(monkeypatch):
    cards(monkeypatch,-1)
    blanks=[dict(actions="fold",seat=1)]*99
    old=button.collect(blanks+[row("bet:500/call",-1500)])
    new=button.collect(blanks+[row("bet:200/call",-1199,999)])
    empty=button.collect(blanks+[row("check",-1000)])
    pairs=dict(adaptive=[old,empty]*5,large=[new,empty]*5)
    result=button.report(pairs,range(10))
    assert result["button_hands"]==1000
    assert result["total"]["large"]["chips"]==-1000
    assert result["total"]["adaptive"]["checked"]==5
    assert result["total"]["delta"]["bb100"]==1.5
    assert result["total"]["delta"]["interval95"]==button.metrics.interval([3,0]*5)
    assert button.report(pairs,[0])["large"]["delta"]["bb100"]==5
    with pytest.raises(ValueError,match="disagree"):
        button.summarize([Counter(bets=1)])
