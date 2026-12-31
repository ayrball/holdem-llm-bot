from dataclasses import replace
import pytest
from tests.research import require_match_runtime

require_match_runtime(module=True)
import torch

from engine.hand import Hand,V1G
from engine.deal import make_deal
from eval.pattern_report import compare
from learning import patterns as pat
from learning import pattern_train as pt


def test_denominators_and_amounts():
    p=pat.Profile()
    assert p.vector()==[0.]*len(pat.PRIORS)
    line="raise:250/call/check/bet:300/call/check/bet:330/fold"
    p.update(line,1)
    assert p.n==1 and p.hits["open"]==1 and p.ops["limp"]==1
    assert p.hits["sixty"]==1 and p.ops["sixty"]==2
    assert p.hits["small"]==1 and p.hits["barrel"]==1
    assert p.ops["bet_river"]==0
    assert p.ops["fold_bet"]==0
    p=pat.Profile()
    p.update(line,0)
    assert p.ops["fold_bet"]==2 and p.hits["fold_bet"]==1
    assert p.ops["threebet"]==1 and p.hits["threebet"]==0


def test_raises_are_not_bets():
    p=pat.Profile()
    p.update("call/check/check/bet:100/raise:300/fold",0)
    assert p.hits["check_raise"]==p.hits["raise_bet"]==1
    assert p.ops["sixty"]==0
    p=pat.Profile()
    p.update("raise:250/raise:1100/fold",0)
    assert p.hits["threebet"]==1 and p.hits["pre_raise"]==1


def test_history_isolation_and_reset():
    bot=pat.Profiles()
    bot.reset()
    bot.start("left")
    bot.observe("call/check/check/check/check/check/check/check",1)
    one=bot.profile.vector()
    bot.start("right")
    assert bot.profile.n==0
    bot.observe("fold",1)
    assert bot.profile.vector()!=one
    bot.start("left")
    assert bot.profile.n==1 and bot.profile.vector()==one
    bot.reset()
    bot.start("left")
    assert bot.profile.n==0


class Passive:
    def decide(self,s,arm):
        return {"call" if s.bounds.call_add else "check":1.},"passive"


class Other:
    def __init__(self):
        self.seen=0

    def act(self,s,key,num,u):
        return ("call" if s.bounds.call_add else "check"),"passive"

    def finish(self,*args):
        self.seen+=1


def test_warmup_and_visible_inputs(monkeypatch):
    monkeypatch.setattr(pat.cp.riverlab,"random_hand_equity",lambda *a:.61)
    g=Hand(make_deal(321,5),20000,V1G)
    g.apply("raise:250")
    g.apply("call")
    s=g.snapshot(g.actor)
    options=pat.cp.choices(s)
    assert options[2] and pat.inputs(s,options)[1:4]==[1.,0.,0.]
    assert pat.inputs(replace(s,hand_id="different"),options)==pat.inputs(s,options)
    net=pat.Estimator()
    with torch.no_grad():
        net.shared[-1].weight.zero_()
        net.shared[-1].bias.copy_(torch.tensor([0.,1.,0.]))
    bot=pat.Adaptive(Passive(),net)
    bot.start(0)
    for _ in range(4):
        assert bot.decide(s,"calibrated")[0]=={"check":1.}
        bot.observe("fold",1)
    p,source=bot.decide(s,"calibrated")
    assert source=="adapt_early_free"
    assert 0<p[options[2]]<.42 and set(p)<=set(s.legal)
    assert abs(sum(p.values())-1)<1e-6


def test_no_branch_observations(monkeypatch):
    monkeypatch.setattr(pat.cp.riverlab,"random_hand_equity",lambda *a:.51)
    bot=pat.Adaptive(Passive(),pat.Estimator())
    bot.start("train")
    other=Other()
    d=next(pt.cp.training_deals(886,1))
    row=pt.generate(d,0,bot,other,1,"train")
    assert len(row["samples"])==3
    assert row["profile"]==[0.]*len(pat.PRIORS)
    assert other.seen==bot.profile.n==1
    assert all(s["returns"][0]==row["chips"] for s in row["samples"])


def test_matched_groups_only():
    old={j:{"net":500,"early":10,"opening":((1,"fold"),)} for j in range(15)}
    new={j:{"net":600,"early":10,"opening":((1,"fold"),)} for j in range(10)}
    result=compare(old,new)
    assert result["hands"]==2000
    assert result["delta"]==.5 and result["interval95"]==[.5,.5]


def test_warmup_difference_must_start_with_opponent():
    def sample(seat,path,v):
        return {"opening":((seat,path),),"net":v}
    old={0:sample(1,"call/check/bet:120/fold",-100),1:sample(0,"fold",50)}
    new={0:sample(1,"call/raise:200/fold",-100),1:sample(0,"fold",50)}
    c=compare(old,new)
    assert c["opponent_first_changes"]==1 and c["excluded_blocks"]==[0]
    assert c["sensitivity_delta"]==0
    new[0]=sample(1,"fold",-50)
    with pytest.raises(ValueError,match="own policy"):
        compare(old,new)



def test_reduced_history_keeps_one_direction_and_no_lookahead():
    from learning.pattern_refine import projection
    x=torch.randn(50,pat.cp.WIDTH+len(pat.PRIORS))
    proj=projection(x)
    assert torch.allclose(proj,proj.T)
    assert torch.allclose(proj@proj,proj,atol=1e-6)
    assert torch.linalg.matrix_rank(proj)==1
    assert torch.count_nonzero(torch.zeros(len(pat.PRIORS))@proj)==0


def test_successor_requires_all_three_checks():
    from learning.pattern_followup import accept
    old=dict(error=.8,brier=.17)
    assert accept(old,dict(error=.79,neutral=.80,brier=.16))
    assert not accept(old,dict(error=.80,neutral=.82,brier=.16))
    assert not accept(old,dict(error=.79,neutral=.78,brier=.16))
    assert not accept(old,dict(error=.79,neutral=.80,brier=.18))

