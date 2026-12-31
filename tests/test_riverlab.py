import json
import math
import random

import pytest

from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from learning import drills, portable, strategy
from learning.ranges import charts
from riverlab import Match, Table, pick
from serve import api


def test_table_retry_and_malformed():
    table = Table()
    hand = table.play({"seat":1})
    assert hand["review"] == hand["villain"] == []
    assert not {"deal_key", "rng_u", "action_key"}.intersection(hand)
    req = dict(id=hand["id"],seq=1,action="allin:1")
    with pytest.raises(ValueError):
        table.play(req)
    req["action"]="fold"
    result = table.play(req)
    assert result == table.play(req)
    assert result["profit"]==-50 and not result["villain"]
    assert result["over"] and not result["legal"]
    with pytest.raises(ValueError):
        table.play(dict(req,id="other"))


def test_no_bot_review_leak_on_fold():
    h = Hand(make_deal(100,0),20000,V1G)
    game = Match(0,h)
    h.apply("raise:250")
    game.notes.append(dict(seat=1,street=0,action="raise:250",mix={"raise:250":1},source="model",reason="secret"))
    game.step("fold")
    response = game.view()
    assert response["villain"] == []
    assert "secret" not in json.dumps(response)
    assert response["review"][0]["mix"]=={}


def test_showdown_and_allin():
    for i in range(12):
        h = Hand(make_deal(i,0),20000,V1G,action_key=str(i))
        game=Match(1,h)
        game.step("allin:20000")
        view=game.view()
        assert view["over"] and sum(view["stacks"])==40000
        assert (len(view["villain"])==2)==(h.history[-1].token=="call")
        if view["villain"]:
            assert len(set((*view["villain"],*view["hole"],*view["board"])))==9


def test_all_drills():
    for key in drills._bank():
        q = api("/api/drill",dict(key=key))
        assert not {"evs","mix","best"}.intersection(q)
        for index in range(len(q["actions"])):
            result = api("/api/grade",dict(key=key,index=index))
            assert sum(result["mix"]) == pytest.approx(1)
            if "lm_mix" in result:
                assert len(result["lm_mix"])==len(q["actions"])
                assert sum(result["lm_mix"])==pytest.approx(1)
            if result["revisit"]:
                assert result["gap_bb"] > .05 and result["mix"][index] < .05
            if result.get("folds"):
                assert "Fold" in q["actions"] and all(0<=p<=1 for p in result["folds"].values())


def test_range_charts():
    assert len(charts())==9
    for chart in charts():
        assert len(chart["matrix"])==169
        assert sum(chart["aggregate"])==pytest.approx(1)
        for row in chart["matrix"].values():
            assert len(row)==len(chart["actions"])
            assert sum(row)==pytest.approx(1)


def test_sampling():
    mix={"check":.33,"bet:375":.67}
    assert sum(pick(mix,i/10000)=="check" for i in range(10000))==3300
    with pytest.raises(ValueError):
        pick(dict(check=math.nan),.5)


@pytest.mark.skipif(not portable.WEIGHTS.exists(), reason="portable weights unavailable")
def test_portable_equivalence():
    torch=pytest.importorskip("torch")
    models=[]
    for filename in portable.FILES:
        model = strategy.network(54)
        checkpoint = torch.load(portable.WEIGHTS.with_name(filename), map_location="cpu",weights_only=True)
        model.load_state_dict(checkpoint["state"])
        models.append(model.eval())
    rng=random.Random(11)
    with torch.inference_mode():
        for n in (2,3):
            for i in range(24):
                x=[rng.random() for _ in range(54)]
                x[17]=i%2
                features=strategy.canonical_pair(x)
                t=torch.tensor(features)
                swapped=torch.tensor(features[:-10]+features[-5:]+features[-10:-5]) if x[17] else t
                logits=(models[0](t)+models[0](swapped)+models[1](t)+models[2](t))/4
                assert portable.probabilities(x,n)==pytest.approx(logits[:n].softmax(0).tolist(),abs=1e-5)


@pytest.mark.parametrize("hole,board", [("AdAc","3d4d5h"), ("KhKc","JhQs5h9c"),
                                         ("6s6h","9s3h2d3d4d"), ("2h2c","5d6h4c8h9c")])
def test_all_suit_names(hole, board):
    from itertools import permutations
    suits="cdhs"
    def features(mapping):
        cards=[(hole+board)[i:i+2].translate(mapping) for i in range(0,len(hole+board),2)]
        return strategy.canonical_pair([0]*13+strategy.strength(cards[2:],cards[:2]))
    original=features({})
    for order in permutations(suits):
        assert features(str.maketrans(suits,"".join(order))) == original


def test_pair_training_matches_inference():
    torch=pytest.importorskip("torch")
    from learning.challenge import ordered
    rng=random.Random(73)
    inputs=[[rng.randrange(3) for _ in range(54)] for _ in range(512)]
    assert ordered(torch.tensor(inputs)).tolist()==[strategy.canonical_pair(row) for row in inputs]


def test_practice_filters():
    for d in list(drills._bank().values())[::7]:
        filters={k:str(d[k]) for k in ("street","seat","pot_type")}
        found=api("/api/drill",dict(filters=filters,previous=d["key"]))
        assert all(str(found[k])==v for k,v in filters.items())
        if found["pool"]>1:
            assert found["key"]!=d["key"]
        assert "mix" not in found
    with pytest.raises(ValueError):
        api("/api/drill",dict(filters={"mix":"1"},previous=""))


@pytest.mark.skipif(not portable.WEIGHTS.exists(), reason="portable weights unavailable")
def test_suit_invariance_deployed():
    from itertools import permutations
    for seed in range(6):
        h = Hand(make_deal(seed, 7), 20000, V1G)
        h.apply('raise:250')
        h.apply('call')
        from dataclasses import replace
        s = h.snapshot(h.actor)
        ranks = [r for r in "AKQJT23456789" if all(r!=c[0] for c in s.board)]
        s = replace(s,hole_own=(ranks[0]+'s',ranks[0]+'c'))
        base = strategy.policy(s)
        assert base and math.isclose(sum(base.values()),1.)
        for order in permutations("cdhs"):
            table = str.maketrans("cdhs","".join(order))
            other = replace(s,board=tuple(c.translate(table) for c in s.board),
                            hole_own=tuple(c.translate(table) for c in reversed(s.hole_own)))
            assert strategy.policy(other)==pytest.approx(base,abs=1e-10)


def test_full_preflop_mapping():
    from itertools import combinations
    from collections import Counter
    from engine.cards import CANONICAL_DECK
    from oracle.preflop_tree import class_index
    counts=Counter(class_index(a,b) for a,b in combinations(CANONICAL_DECK,2))
    assert Counter(counts.values())=={4:78,12:78,6:13}
    assert all(class_index(a,b)==class_index(b,a) for a,b in combinations(CANONICAL_DECK,2))
