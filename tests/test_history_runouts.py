"""Check the exact net chips assigned to later cards, both seats and the block weights."""
import json
from collections import Counter

import pytest
from pokerkit import StandardHighHand

from engine.cards import CANONICAL_DECK
from engine.deal import make_deal
from eval import history_runouts as runouts
from eval.hunl_progress import winner


def test_fixed_flop_and_turn():
    known=("As","Ad","Kd","Kh","Qh","Jh","Th","Ac")
    for n,count in ((7,990),(8,44)):
        rows=runouts.boards(known[:n])
        assert len(rows)==len(set(rows))==count
        for row in rows:
            assert len(set(row))==9 and tuple(CANONICAL_DECK[i] for i in row[:n])==known[:n]
    for bad in (known[:4],known+("Qc",),known[:7]+("As",),known[:7]+("Zc",)):
        with pytest.raises(ValueError):
            runouts.boards(bad)
    for invalid in ([],[3]*44,[0]*43):
        with pytest.raises(ValueError):
            runouts.payout(lambda _:invalid,known)


def test_gpu_matches_independent_showdowns():
    torch=pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("GPU unavailable")
    from eval.cuda_equity import CudaEquity
    gpu=CudaEquity()
    for n in (7,8):
        known=make_deal(2912260540,n).deck[:n]
        cards=runouts.boards(known)
        signs=[]
        for row in cards:
            values=[CANONICAL_DECK[i] for i in row]
            a,b=[StandardHighHand.from_game("".join(values[i:i+2]),"".join(values[4:])) for i in (0,2)]
            signs.append(int(a>b)-int(a<b))
        assert list(gpu.compare(cards))==signs
        assert runouts.payout(gpu.compare,known)==sum(signs)*20000*1980//len(cards)


def sample(actions="allin:20000/call",seat=0):
    deal="2912260540:18"
    return dict(deal=deal,seat=seat,actions=actions,chips=winner(deal)*20000*(1-2*seat))


def test_calls_by_each_seat_and_street():
    known=[]
    def estimate(cards):
        known.append(len(cards))
        return 12300*1980
    for seat in (0,1):
        for street,path in enumerate(("allin:20000","call/check/allin:19900",
                                     "call/check/check/check/check/allin:19900",
                                     "call/check/check/check/check/check/allin:19900")):
            row=sample(path+"/call",seat)
            result=runouts.stream([row],estimate)
            if street==3:
                assert result["correction"]==0
                continue
            assert result[runouts.STREETS[street]]==1
            assert result["correction"]==1980*(12300*(1-2*seat)-row["chips"])
    assert known==[7,7,8]*2
    folded=dict(sample("allin:20000/fold"),chips=-100)
    assert runouts.stream([folded],estimate)==Counter(chips=-100)


def test_weight_and_pairing(monkeypatch):
    monkeypatch.setattr(runouts.metrics,"PAIR_SIZE",2)
    rows=[sample(seat=0),sample(seat=1)]
    old=[dict(rows[0],actions="allin:20000/fold",chips=-100),rows[1]]
    pair=runouts.pair((old,rows),lambda _:0)
    report=runouts.summarize([pair]*10)
    assert report["paired"]["adjusted_bb100"]==50
    assert report["paired"]["adjusted95"]==[50,50]
    assert report["large"]["adjusted_bb100"]==0
    assert report["paired"]["actual_bb100"]==(rows[0]["chips"]+100)/2
    assert "2912260540" not in json.dumps(report)
    for bad in (rows[:1],rows[::-1],[dict(rows[0],chips=100),rows[1]]):
        with pytest.raises(ValueError):
            runouts.pair((old,bad),lambda _:0)
    with pytest.raises(ValueError):
        runouts.stream([sample("raise:200/call")],lambda _:0)
    with pytest.raises(ValueError):
        runouts.stream([sample()],lambda _:20001*1980)


def test_dashboard_checks_ledger_and_card_totals(monkeypatch):
    from copy import deepcopy
    from eval.history_dashboard import runout_table
    monkeypatch.setattr(runouts.metrics,"PAIR_SIZE",2)
    a=[sample(seat=0),sample(seat=1)]
    b=[dict(a[0],actions="allin:20000/fold",chips=-100),a[1]]
    data=runouts.summarize([runouts.pair((a,b),lambda _:0)]*10)
    prior=dict(paired_hands=20,bb100=data["paired"]["actual_bb100"],interval95=data["paired"]["actual95"])
    reference=dict(hands=20,groups={"combined":{arm:{"chips":data[arm]["chips"]} for arm in runouts.ARMS}})
    page=runout_table("A & B",data,prior,reference)
    assert "A &amp; B" in page and "20 pairs" in page and "-50.00" in page
    for field,value in (("hands",-1),("units",1),("actual",10),("hands",2.5)):
        bad=deepcopy(data)
        bad["large"]["streets"]["preflop"][field]=value
        with pytest.raises(ValueError):
            runout_table("bot",bad,prior,reference)
    for field,value in (("adjusted95",None),("adjusted95",[0,float("nan")]),("adjusted95",[8,3]),
                        ("actual95",[0,0]),("adjusted_bb100",5),("correction_bb100",5)):
        bad=deepcopy(data)
        bad["paired"][field]=value
        with pytest.raises(ValueError):
            runout_table("bot",bad,prior,reference)
    reference["groups"]["combined"]["large"]["chips"]+=1
    with pytest.raises(ValueError):
        runout_table("bot",data,prior,reference)


def test_few_hands_change_the_difference(monkeypatch):
    from eval import runout_influence as influence
    monkeypatch.setattr(runouts.metrics,"PAIR_SIZE",2)
    rows=[sample(seat=0),sample(seat=1)]
    old=[dict(rows[0],actions="allin:20000/fold",chips=-100),rows[1]]
    changed=(old,rows)
    same=(rows,rows)
    def estimate(cards):
        return 120*runouts.UNITS
    blocks=[changed,same,same]
    base=runouts.summarize([runouts.pair(b,estimate) for b in blocks])
    items=[influence.sensitivity(b,estimate) for b in blocks]
    stats=influence.summarize(items,base)
    assert stats["both"]==5 and stats["one"]==1
    assert stats["active_blocks"]==stats["nonzero"]==1
    assert stats["omit_range"]==sorted([0,(120-rows[0]["chips"])/4])
    with pytest.raises(ValueError):
        influence.summarize(items[1:],base)
    base["paired"]["correction_bb100"]+=1
    with pytest.raises(ValueError):
        influence.summarize(items,base)
    with pytest.raises(ValueError):
        influence.sensitivity((old,rows[::-1]),estimate)


def test_correction_note_checks_sparse_evidence():
    from eval.history_dashboard import correction_note
    model=dict(streets={"flop":{"hands":3}})
    sample=dict(hands=2000,adaptive=model,large=model,paired={"correction_bb100":.01})
    note=dict(hands=2000,blocks=10,nonzero=2,active_blocks=2,both=2,one=2,positive=1,
              correction95=[-.1,.12],correction_bb100=.01)
    assert "2 pairs in 2 blocks" in correction_note(sample,note)
    for invalid in (dict(nonzero=5),dict(positive=-1),dict(both=3),dict(one=0),dict(blocks=20),
                    dict(correction95=None),dict(active_blocks=3),dict(correction_bb100=.02)):
        with pytest.raises(ValueError):
            correction_note(sample,dict(note,**invalid))

