"""Verify the offline exercise without reading any match history."""
import json

from pokerkit import HandHistory
import pytest
from engine.deal import make_deal
from engine.hand import Hand,V1G
from eval.hunl_progress import settle
from oracle.clean_data import flop_class,split_for
from scripts.checkback_library import ASSET, exercise


def test_replay_both_branches():
    data=json.loads(ASSET.read_text(encoding="utf8"))
    assert data["version"]==1 and len(data["items"])==125
    assert len({h["key"] for h in data["items"]})==125
    net=0
    for h in data["items"]:
        seed,num=map(int,h["key"].split(":"))
        d=make_deal(seed,num)
        assert 3071000000<=seed<3071000012
        assert split_for(flop_class("".join(d.flop)))=="train"
        assert list(d.hole[0])==h["rival"] and list(d.hole[1])==h["hole"]
        for kind,ending in (("check",["check"]),("bet",h["finish"])):
            game=Hand(d,20000,V1G)
            for street,seat,token in h["line"]:
                assert game.street==street and game.actor==seat
                game.apply(token)
            s=game.snapshot(1)
            assert s.street==3 and game.actor==1 and s.bounds.call_add==0 and list(s.board)==h["board"]
            assert s.pot==h["pot"] and list(s.stacks)==h["stacks"]
            assert h["finish"][0]=="bet:"+str(h["bet"])
            for action in ending:
                game.apply(action)
            assert game.over and game.payoffs()[1]==h["outcomes"][kind]==settle(h["key"],1,game.canon_prefix())
            if kind=="bet":
                assert list(HandHistory.loads(h["phh"]))[-1].stacks==game.state.stacks
        net+=h["outcomes"]["bet"]-h["outcomes"]["check"]
    assert net==12031


def test_builder_rejects_validation_seed():
    with pytest.raises(ValueError,match="training deal"):
        exercise(dict(seat=1,deal="3072000000:0"))



def test_responding_to_every_raise():
    n=0
    for h in json.loads(ASSET.read_text())["items"]:
        if len(h["finish"])!=3:
            continue
        for answer in ("fold","call"):
            d=make_deal(*map(int,h["key"].split(":")))
            game=Hand(d,20000,V1G)
            for _,_,token in h["line"]:
                game.apply(token)
            for token in h["finish"][:2]:
                game.apply(token)
            s=game.snapshot(1)
            paid=20000-s.stacks[1]
            expected=-paid
            if answer=="call":
                check=h["outcomes"]["check"]
                expected=(paid+s.bounds.call_add)*((check>0)-(check<0))
            game.apply(answer)
            assert game.over and game.payoffs()[1]==expected==settle(h["key"],1,game.canon_prefix())
            n+=1
    assert n==16

