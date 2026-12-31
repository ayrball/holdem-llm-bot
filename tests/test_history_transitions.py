from copy import deepcopy
import pytest
from eval import history_transitions as transitions
from eval import history_showdowns as show


def rows(monkeypatch):
    monkeypatch.setattr(show,"scores",lambda _:((2,14,9,8),(1,14,9,8,7)))
    lost=dict(actions="fold",seat=1,deal="x",chips=-50)
    small=dict(lost,actions="call"+"/check"*7,chips=-100)
    large=dict(lost,actions="raise:1000/call"+"/check"*6,chips=-1000)
    bigger=dict(lost,actions="raise:2000/call"+"/check"*6,chips=-2000)
    left=[lost,small,large,large,large,bigger]+[lost]*194
    right=[large,large,lost,small,bigger,bigger]+[lost]*194
    ref=show.summarize([(show.count(left),show.count(right))])
    return left,right,ref


def test_threshold_crossings_keep_the_other_result(monkeypatch):
    left,right,ref=rows(monkeypatch)
    out=transitions.summarize([transitions.block(left,right)],ref)
    t=out["rows"]
    assert t["fold to large"]["paired_bb100"]==-950/200
    assert t["fold to large"]["large_bb100"]==-1000/200
    assert t["large to small"]["paired_bb100"]==900/200
    assert t["large to large"]["changed"]==1 and t["large to large"]["worse"]==1
    assert sum(g["hands"] for g in t.values())==200
    assert out["large_either"]==dict(hands=6,paired_bb100=-5,interval95=None)


def test_reverse_pair_and_constant_block_limits(monkeypatch):
    left,right,_=rows(monkeypatch)
    ref=show.summarize([(show.count(right),show.count(left))]*10)
    out=transitions.summarize([transitions.block(right,left)]*10,ref)
    assert out["large_either"]["interval95"]==[5,5]
    assert out["rows"]["large to large"]["better"]==10


@pytest.mark.parametrize("damage",["seat","deal","missing","payout","reference","count"])
def test_corruption(monkeypatch,damage):
    left,right,ref=rows(monkeypatch)
    right=deepcopy(right)
    if damage=="seat":
        right[0]["seat"]=0
    if damage=="deal":
        right[0]["deal"]="y"
    if damage=="missing":
        right.pop()
    if damage=="payout":
        right[0]["chips"]=1000
    if damage=="reference":
        ref["groups"]["fold"]["large"]["chips"]+=1
    if damage=="count":
        ref["groups"]["fold"]["adaptive"]["hands"]+=1
    with pytest.raises(ValueError):
        transitions.summarize([transitions.block(left,right)],ref)


def test_dashboard_rejects_wrong_baselines_and_changes(monkeypatch):
    from eval.history_dashboard import transition_table
    left,right,_=rows(monkeypatch)
    data=[transitions.block(left,right)]*10
    ref=show.summarize([(show.count(left),show.count(right))]*10)
    sample=transitions.summarize(data,ref)
    baseline=dict(paired_hands=2000,bb100=-5)
    html=transition_table("A & B",sample,baseline,ref)
    assert "A &amp; B" in html and "2,000 pairs" in html and "-5.00" in html
    for key,value in (("paired_hands",1999),("bb100",0)):
        with pytest.raises(ValueError):
            transition_table("test",sample,{**baseline,key:value},ref)
    for name,key,value in (("fold to large","large_bb100",0),("fold to large","old",100),
                           ("large to large","worse",500),("small to fold","paired_bb100",2)):
        bad=deepcopy(sample)
        bad["rows"][name][key]=value
        with pytest.raises(ValueError):
            transition_table("test",bad,baseline,ref)
    for key,value in (("hands",1),("interval95",[1,0]),("interval95",[1,float("nan")])):
        with pytest.raises(ValueError):
            transition_table("test",{**sample,"large_either":{**sample["large_either"],key:value}},baseline,ref)
    ref["groups"]["different types"]["large"]["chips"]+=1
    with pytest.raises(ValueError,match="ending totals"):
        transition_table("test",sample,baseline,ref)


def test_small_changes_keep_their_sign():
    from eval.history_dashboard import display_change
    assert [display_change(x) for x in (0,-0.00114,0.002,-.00001,3)]==[
        "0.00","-0.001","+0.002","-0.00001","+3.00"]

