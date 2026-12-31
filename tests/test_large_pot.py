import json
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

import pytest
from pokerkit import HandHistory
from engine.hand import Hand,V1G
from engine.deal import make_deal
from eval.hunl_progress import settle
from eval.history_metrics import first_diff
from tests.research import require_match_runtime
from serve import ASSETS,ROOT


class Passive:
    def __init__(self):
        from learning.patterns import Profile
        self.profile=Profile()

    def decide(self,s,arm):
        return {"call" if s.bounds.call_add else "check":1.},"old"


def test_small_pots_and_cold_start_bypass():
    require_match_runtime()
    from learning import large_pot as lp
    bot=lp.Specialist(Passive(),lp.Net())
    g=Hand(make_deal(555,0),20000,V1G)
    for a in ("raise:250","call","check"):
        g.apply(a)
    with patch.object(bot.net,"forward",side_effect=AssertionError):
        bot.profile.n=9
        assert bot.decide(g.snapshot(g.actor),"calibrated")[1]=="old"
        g.apply("bet:500")
        bot.profile.n=0
        assert bot.decide(g.snapshot(g.actor),"calibrated")[1]=="old"


def test_prefix_and_repeated_aggression():
    require_match_runtime()
    from learning import large_pot as lp
    x=lp.extra("raise:250/raise:1000/call/check/bet:500/call/check/bet:750",0,4500)
    assert len(x)==10 and x[1] and x[6] and x[7] and x[-1]
    with pytest.raises(ValueError):
        lp.extra("raise:250/raise:1000/call/check/bet:500",1,3000)
    with pytest.raises(ValueError):
        lp.extra("raise:250/raise:1000/call/check/bet:500",0,2000)


def test_history_effect_cannot_excuse_warmup_or_impossible_change():
    a=dict(actions="raise:250/call/check/bet:100/fold",seat=0,chips=-250)
    b=dict(actions="raise:250/call/check/bet:100/call/check/check/check/check",seat=0,chips=350,prior_hands=15)
    with pytest.raises(ValueError):
        first_diff(a,b)
    assert first_diff(a,b,True)=="prior history"
    b["prior_hands"]=2
    with pytest.raises(ValueError):
        first_diff(a,b,True)


def test_complete_pot_library_roundtrips():
    assert all((ROOT/"web"/ASSETS[k][0]).is_file() for k in ("/pots.js","/pots.json"))
    data=json.loads((ROOT/"web/pots.json").read_text())
    cases=set()
    for q in data["items"]:
        d=make_deal(*map(int,q["key"].split(":")))
        seat=q["seat"]
        assert list(d.hole[seat])==q["hole"] and q["board"]==list(d.deck[4:9])
        g=Hand(d,20000,V1G)
        for street,who,t in q["line"]:
            assert g.actor==who and g.street==street
            g.apply(t)
        assert g.actor==seat and g.street==3
        s=g.snapshot(seat)
        assert s.pot==q["pot"]>=2000 and s.bounds.call_add==q["call"]>0
        for token in ("call","fold"):
            assert q["outcomes"][token]==settle(d.deal_key,seat,g.canon_prefix()+"/"+token)
        g.apply(q["move"])
        assert g.over and list(HandHistory.loads(q["phh"]))[-1].stacks==g.state.stacks
        cases.add((q["opponent"],q["pot"]>=5000,q["move"]))
    assert len(cases)==8
