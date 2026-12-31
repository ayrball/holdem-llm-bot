"""Check the post-hand river counts with an independent five-card evaluator."""
from collections import Counter
from itertools import combinations

import pytest

from engine.cards import CANONICAL_DECK
from eval.hunl_progress import rank
from serve import api


def river(hole, board):
    return api("/api/river-review", dict(hole=hole.split(), board=board.split()))


def test_every_hand_splits_or_loses_on_royal():
    split = river("2h 3h", "As Ks Qs Js Ts")
    assert split == dict(rank="Straight flush",best=["As","Ks","Qs","Js","Ts"],
                         wins=0,ties=990,losses=0,stronger=[],
                         groups=[dict(rank="Straight flush",wins=0,ties=990,losses=0)])
    won = river("As Ts","Ks Qs Js 8d 8c")
    assert won["wins"] == 990 and won["losses"] == won["ties"] == 0
    won["best"].clear()
    assert len(river("Ts As","8d 8c Ks Qs Js")["best"]) == 5


@pytest.mark.parametrize("hole,board", [
    ("2d 3d","Ah 4s 5c 6h 7h"), ("Ac Ad","2d 3d Kc Ks 6h"),
    ("Ts 2d","Ad 2h 3c 4s 5d"), ("6s 6d","4d 4h 6h 4s 6c"),
])
def test_counts_against_independent_rank(hole,board):
    result = river(hole,board)
    shared = tuple(board.split())
    known = set(hole.split()+board.split())
    score = lambda pair: max(map(rank,combinations(pair+shared,5)))
    hero = score(tuple(hole.split()))
    assert len(set(result["best"]))==5 and set(result["best"])<=known
    assert rank(result["best"]) == hero
    ranks = ["High card","One pair","Two pair","Three of a kind","Straight",
             "Flush","Full house","Four of a kind","Straight flush"]
    other = list(map(score,combinations(set(CANONICAL_DECK)-known,2)))
    assert result["wins"] == sum(hero>r for r in other)
    assert result["ties"] == other.count(hero)
    assert result["losses"] == sum(hero<r for r in other)
    assert sum(result[k] for k in ("wins","ties","losses")) == 990
    groups=[]
    for n, label in enumerate(ranks):
        group=[r for r in other if r[0]==n]
        if group:
            groups.append(dict(rank=label, wins=sum(hero>r for r in group),
                               ties=group.count(hero), losses=sum(hero<r for r in group)))
    assert result["groups"] == groups
    assert {r["rank"]:r["count"] for r in result["stronger"]} == Counter(
        ranks[r[0]] for r in other if r>hero)


@pytest.mark.parametrize("invalid", [
    {"board":["2h","3s","4s","5s"]}, {"hole":["Ts","Ts"]}, {"hole":["2h","Ac"]},
    {"hole":["Xc","Ac"]}, {"hole":[{},"Ac"]}, {"board":None}, {"hole":"AsAd"},
    {"opponent":["3c","4c"]}, {"history":[]}, {"id":"private"},
])
def test_reject_private_fields_and_invalid_cards(invalid):
    request=dict(hole=["As","Ad"],board=["2h","3s","4s","5s","8d"])
    with pytest.raises(ValueError):
        api("/api/river-review",{**request,**invalid})


def test_same_pair_third_and_second_kickers():
    result=river("9c 7s","4d Ac Tc Qc Th")
    assert result["best"]==["Th","Tc","Ac","Qc","9c"]
    same=next(x for x in result["stronger"] if x["rank"]=="One pair")
    assert same["count"]==196
    assert {r["label"]:r["count"] for r in same["reasons"]}=={
        "Second kicker above queen":98,"Third kicker above 9":98}


def test_ace_low_and_shared_four_of_a_kind():
    wheel=river("Ts 2d","Ad 2h 3c 4s 5d")
    assert wheel["best"]==["5d","4s","3c","2d","Ad"]
    assert wheel["stronger"][0]["reasons"]==[dict(label="Straight ending above 5",count=170)]
    quads=river("Js 9s","4h 4c 4d 4s 2d")
    assert quads["stronger"][0]["reasons"]==[dict(label="Kicker above jack",count=462)]


@pytest.mark.parametrize("hole,board", [
    ("9c 7s","4d Ac Tc Qc Th"), ("7c 5h","9d 9h 8c 8h Jc"),
    ("9d 5d","9s 9h Ah 8c 2d"), ("Js 9s","2s 6s 8s Td Jd"),
    ("9c 7d","9s 9h 7c 7s Td"), ("Ah 2d","2c 3c 4c 5c 6c"),
    ("Ah 5d","Ks 7d 2s 3h 9s"),
])
def test_rank_reasons_partition_same_category(hole,board):
    result=river(hole,board)
    same=next(x for x in result["stronger"] if x["rank"]==result["rank"])
    assert sum(reason["count"] for reason in same["reasons"])==same["count"]
    assert all("reasons" not in group for group in result["stronger"] if group is not same)


def test_audit_catches_a_wrong_rank_and_relative_result():
    from scripts.audit_river_review import check
    split = dict(hole=["2h","3h"],board=["As","Ks","Qs","Js","Ts"],
                 rival=["4c","5d"],ours="Straight flush",theirs="Straight flush",
                 call=100,outcomes=dict(call=0))
    assert check(split)=="Straight flush"
    for bad in (dict(outcomes={"call":100}),dict(theirs="Flush")):
        with pytest.raises(ValueError,match="Recorded showdown differs"):
            check({**split,**bad})

def test_river_audit_checks_details_even_when_totals_still_match(monkeypatch):
    from copy import deepcopy
    from scripts import audit_river_review as audit
    spot=dict(hole=["9c","7s"],board="4d Ac Tc Qc Th".split())
    valid=audit.compare(**spot)
    assert audit.check(spot)=="One pair"
    result=deepcopy(valid)
    monkeypatch.setattr(audit,"compare",lambda *args:result)
    same=next(g for g in result["stronger"] if g["rank"]=="One pair")
    assert same["reasons"][0]["count"]==same["reasons"][1]["count"]
    same["reasons"][0]["label"]="First kicker above 10"
    with pytest.raises(ValueError,match="Tie-break labels"):
        audit.check(spot)
    result=deepcopy(valid)
    result["stronger"][0]["count"]+=1
    result["stronger"][1]["count"]-=1
    with pytest.raises(ValueError,match="Stronger hand counts"):
        audit.check(spot)
    result=deepcopy(valid)
    next(g for g in result["stronger"] if g["rank"]!="One pair")["reasons"]=[]
    with pytest.raises(ValueError,match="Unexpected tie-break reason"):
        audit.check(spot)
    result=deepcopy(valid)
    with pytest.raises(ValueError,match="opponent cards"):
        audit.check(dict(spot,rival=spot["hole"]))


def test_audit_independent_reason_labels():
    from scripts.audit_river_review import reason
    assert reason((8,5),1)=="Straight flush ending above 5"
    assert reason((5,14,11,10,6,2),3)=="Third card above 10"
    assert reason((6,9,13),2)=="Pair above king"
    assert reason((7,3,12),2)=="Kicker above queen"

