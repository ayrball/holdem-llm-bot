from dataclasses import replace
import pytest
import math

torch=pytest.importorskip("torch")
from eval.loss_audit import decisions,summarize
from eval.price_test import response
from engine.deal import make_deal
from engine.hand import Hand,V1G
from learning.price_deals import training_deals
from learning.price_model import bucket,encode,Calibrator,FEATURES
from oracle.clean_data import flop_class


def bet():
    g=Hand(make_deal(555,0),20000,V1G)
    for a in ("raise:250","call","check","bet:300"):
        g.apply(a)
    return g.snapshot(g.actor)


def test_matched_call_value():
    # River call to close a 500-chip pot + 300 wager.
    line="raise:250/call/check/check/check/check/check/bet:300/call"
    r=decisions(line)[-1]
    assert r["street"]==3 and r["prior"]==250 and r["call"]==300
    assert r["facing"]==.6
    from eval.hunl_progress import settle
    v=settle("555:0",0,line)
    result=summarize([("555:0",0,v,line,"{}")])
    assert result["closing_calls"]["river"]["vs_fold_chips"]==v+250
    assert v+250 in (-300,250,800)


def test_limp_and_reopening():
    r=decisions("call/check/bet:150/raise:375/call/check/bet:570/call/check/check")
    assert r[2]["actor"]==0 and r[2]["street"]==1
    assert r[4]["call"]==225 and r[4]["prior"]==250
    assert r[7]["street"]==2 and r[7]["call"]==570
    assert r[8]["street"]==3 and r[8]["prior"]==1045


def test_inputs_are_public_and_range_sensitive():
    s=bet()
    x=encode(s,.7)
    assert len(x)==len(FEATURES)
    assert x[FEATURES.index("size60")]
    assert encode(replace(s,hand_id="other"),.7)==x
    with pytest.raises(ValueError):
        encode(s,math.nan)
    with pytest.raises(ValueError):
        encode(replace(s,street=0),.7)


def test_monotone_estimate_and_legal_actions():
    s=bet()
    model=Calibrator()
    eq=torch.tensor([encode(s,p) for p in (0,.2,.4,.6,1)],dtype=torch.float32)
    assert (model(eq).diff()>0).all()
    for v in (0,.1,.5,1):
        p=response(s,v)
        assert all(a in s.legal and 0<=q<=1 for a,q in p.items())
        assert sum(p.values())==pytest.approx(1)
    assert response(s,.05)["fold"]>response(s,.65)["fold"]


def test_split_firewall():
    assert len(list(training_deals(999,20)))==20
    with pytest.raises(ValueError):
        bucket(flop_class("8c3h3d"))
    for d in training_deals(999,20):
        assert bucket(flop_class("".join(d.flop))) in {"train","dev"}

