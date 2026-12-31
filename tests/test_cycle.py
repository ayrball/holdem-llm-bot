from dataclasses import replace
from unittest.mock import patch

import pytest
from tests.research import require_match_runtime

require_match_runtime(module=True)


from engine.deal import make_deal
from engine.hand import Hand,V1G
from eval.cycle_report import score,check,interval,summarize
from eval.hunl_progress import winner
from learning import cycle_policy as cp
from learning.cycle_loop import gains
from learning.price_deals import training_deals


def snap(*line):
    g=Hand(make_deal(333,1),20000,V1G)
    for a in line:
        g.apply(a)
    return g.snapshot(g.actor)


def test_raises_and_legal_mix():
    s=snap("raise:250","call","bet:200","raise:600")
    assert cp.category(s)=="vs_raise"
    options=cp.choices(s)
    assert options[:2]==["fold","call"]
    for v in [-.8,.9]:
        p,weight=cp.adjusted(s,{"call":.5,"fold":.5},options,[v,-1.,0],"vs_raise")
        assert 0<weight<=.42
        assert sum(p.values())==pytest.approx(1.)
        assert set(p)<=set(s.legal)
        assert (p["call"]>.5)==(v>0)
    with pytest.raises(ValueError):
        cp.adjusted(s,{"fold":1},options,[float("nan"),0,1],"vs_raise")


def test_free_and_priced_features():
    river=["raise:250","call"]+["check"]*4
    a=snap(*river)
    b=snap(*river,"bet:300")
    assert cp.category(a)=="river_free"
    assert cp.category(b)=="river_facing"
    with patch.object(cp.riverlab,"random_hand_equity",return_value=.75):
        for s in (a,b):
            options=cp.choices(s)
            x=cp.features(s,options)
            assert len(x)==cp.WIDTH
            assert x==cp.features(replace(s,hand_id="new"),options)
    with patch.object(cp.riverlab,"cannot_lose",return_value=True):
        p,_=cp.adjusted(b,{"fold":1},cp.choices(b),[-1,-2,-30],"river_facing")
        assert p=={"call":1}


def test_branches_do_not_update_opponent():
    class Passive:
        observed=0
        def act(self,s,*args):
            return ("call" if s.bounds.call_add else "check"),"passive"
        def decide(self,s,*args):
            return {self.act(s)[0]:1.},"passive"
        def finish(self,*args):
            self.observed+=1

    bot=Passive()
    d=next(training_deals(99119,1))
    with patch.object(cp.riverlab,"random_hand_equity",return_value=.5):
        hand=cp.rollout(d,1,bot,bot,"train",1)
    assert bot.observed==1
    assert hand["win"]==(1-winner(d.deal_key))/2
    assert len(hand["samples"])==1
    s=hand["samples"][0]
    assert s["returns"][0]==hand["chips"]
    assert s["returns"][1] is None
    assert s["returns"][2] is not None


def test_paired_checker_detects_missing_or_wrong_legs():
    rows=[dict(arm="a",deal=f"345:{i}",seat=s,actions="fold",sources={},
               chips=50 if s==0 else -50) for i in range(100) for s in (0,1)]
    check(rows,345,["a"])
    result=summarize([score(rows)]*10)
    assert result["net"]==0 and result["losses"]==1000
    assert result["interval95"]==[0.,0.]
    assert interval([1]*9) is None
    with pytest.raises(ValueError):
        check(rows[:-1],345,["a"])
    with pytest.raises(ValueError):
        check(rows,344,["a"])
    rows[0]["chips"]=-50
    with pytest.raises(ValueError):
        check(rows,345,["a"])


def test_no_single_opponent_promotion():
    assert not gains({"cfr":{"delta":100},"wiz":{"delta":-.01}})
    assert not gains({"cfr":{"delta":0},"wiz":{"delta":1}})
    assert gains({"cfr":{"delta":2},"wiz":{"delta":1}})


def test_all_in_can_open_the_betting():
    from eval.cycle_audit import risk
    from eval.loss_audit import decisions
    assert risk(decisions("raise:250/call/allin:19750/fold"),1)=="flop_turn_priced"
    assert risk(decisions("raise:250/call/bet:250/allin:19750/fold"),0)=="faced_raise"


def test_split_between_fits_and_benchmark():
    from eval.cycle_match import BENCH_SEED,BLOCKED,deals
    from oracle.clean_data import split_for,flop_class
    def groups(ds):
        return {flop_class("".join(d.flop)) for d in ds}
    fit=groups(training_deals(2710001000,100))
    hold=groups(deals(BENCH_SEED,100,BLOCKED))
    assert {split_for(g) for g in fit}=={"train"}
    assert {split_for(g) for g in hold}=={"validation"}
    assert not fit & hold



def test_first_changed_action():
    from eval.cycle_deltas import first
    old="raise:250/call/check/bet:200/fold"
    new="raise:250/call/check/bet:200/call/check/check/check/check"
    assert first(old,new,0)=="flop/fold/call"
    assert first(old,new,1)=="opponent_changed_first"
    assert first(old,old,0)=="same_actions"
    with pytest.raises(ValueError):
        first(old,"fold",1)

