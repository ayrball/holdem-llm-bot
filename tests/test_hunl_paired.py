"""Check new match interfaces with public card states only."""
from dataclasses import replace
import gzip
import json
import numpy as np
import pytest

pytest.importorskip("torch")
from engine.deal import make_deal
from engine.hand import Hand,V1G
from eval.hunl_paired import live_features,lt,deals,flop_class
from eval.hunl_rivals import ROOT,token,setup_cfr,cfr_view,public


def sample(actions):
    g=Hand(make_deal(18,1),20000,V1G)
    for a in actions:
        g.apply(a)
    return g.snapshot(g.actor)


def test_legal_wagers():
    s=sample(["call"])
    assert token(s,"raise",250)=="raise:250"
    assert token(s,"raise",20000)=="allin:20000"
    with pytest.raises(ValueError):
        token(s,"raise",150)
    with pytest.raises(ValueError):
        token(s,"fold")
    s=sample(["call","check"])
    assert token(s,"raise",120)=="bet:120"
    assert public(s.history)[0]["action"]=="call"


def test_limits():
    assert live_features(sample(["raise:250","call"])) is None
    assert live_features(sample(["call","check","bet:120"])) is None
    checked=sample(["call","check","check"])
    assert checked.legal==("check","bet:100","bet:150")
    assert len(live_features(checked))==76
    assert live_features(replace(checked,legal=("check","bet:150"))) is None
    assert len(live_features(sample(["call","check"])))==76
    assert len(live_features(sample(["call","raise:250","call"])))==76


def test_deal_exclusion():
    first=next(deals(8123,1,set()))
    blocked={flop_class("".join(first.flop))}
    pack=list(deals(8123,30,blocked))
    assert len({d.deal_key for d in pack})==30
    assert not blocked.intersection(flop_class("".join(d.flop)) for d in pack)


@pytest.mark.skipif(not (ROOT/"runtime/pokers").exists(),reason="needs local pinned CFR engine")
@pytest.mark.parametrize("actions",[[],["call"],["raise:250","call","check","bet:165"],
    ["call","check","check","check","check","bet:132","call"],["raise:250","raise:750","call","bet:900"]])
def test_cfr_replay(actions):
    setup_cfr()
    s=sample(actions)
    v=cfr_view(s)
    assert v.hole_cards==s.hole_own and v.board==s.board
    assert v.pot==s.pot and v.actor==s.seat and v.button==1
    assert not any(p.shown_cards for p in v.players)
    with pytest.raises(ValueError):
        cfr_view(replace(s,pot=s.pot+1))


@pytest.mark.skipif(not (lt.ROOT/"boards.json").exists(),reason="needs pilot labels")
@pytest.mark.parametrize("line",list(lt.LINES))
def test_live_encoder_matches_training(line):
    from eval.limp_audit import _reconstruct
    board=json.loads((lt.ROOT/"boards.json").read_text())["validation"][0]
    path,_=lt.source(board,line)
    menus={}
    streets=set()
    with gzip.open(path) as f:
        for raw in f:
            node=json.loads(raw)
            steps=tuple(st["index"] if st["type"]=="action" else st["card"] for st in node["path"])
            s,error=_reconstruct(line,node,steps,menus)
            if error:
                continue
            menus[steps]=s.legal
            h=next((h for h in node["hands"] if not {h["combo"][:2],h["combo"][2:]} & set(s.board)),None)
            if not h:
                continue
            actual=live_features(replace(s,hole_own=(h["combo"][:2],h["combo"][2:])))
            if actual is not None:
                expected=lt.features(line,dict(node,hands=[h]))[0,:-9]
                np.testing.assert_array_equal(actual,expected)
                streets.add(s.street)
    assert streets=={1,2,3}


def test_independent_payoffs():
    from eval.hunl_progress import settle,rank
    assert settle("5:1",1,"fold")==-50
    assert settle("5:1",0,"raise:250/raise:875/fold")==250
    assert settle("5:1",0,"call/check/bet:150/call/check/bet:300/fold")==-250
    assert settle("5:1",1,"allin:20000/call")==-settle("5:1",0,"allin:20000/call")
    assert rank("Ac 2d 3d 4d 5s".split()) < rank("2s 3d 4h 5d 6c".split())
    assert rank("2c 2d 2h 4s 4h".split()) > rank("Ac 2c 4c 5c 9c".split())

