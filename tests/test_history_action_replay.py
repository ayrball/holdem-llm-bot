"""PokerKit versus the frozen action parser on newly dealt validation examples."""
import pytest

from engine.deal import make_deal
from engine.hand import IllegalAction
from eval import history_action_replay as replay
from eval.hunl_progress import settle
from oracle.clean_data import flop_class, split_for


def make(path, seat=1, index=21):
    deal = make_deal(202612292317, index)
    assert split_for(flop_class("".join(deal.flop))) == "validation"
    return dict(deal=deal.deal_key, seat=seat, actions=path,
                chips=settle(deal.deal_key,seat,path), prior_hands=4)


@pytest.mark.parametrize("index,tail,reply", [
    (21, "raise:2000/fold", "fold"),
    (33, "raise:2000/call/check/check/check/check", "call"),
    (55, "allin:19750/call", "call"),
    (60, "raise:2000/allin:19750/fold", "raise"),
    (64, "raise:2000/raise:4500/call/check/check/check/check", "raise"),
])
def test_fold_to_raise(index, tail, reply):
    path = "raise:250/call/bet:750/"
    a,b = (make(path+t,index=index) for t in ("fold",tail))
    assert replay.verify(a,b) == (("large","fold to raise"),reply)
    assert replay.verify(b,a) == (("large","raise to fold"),None)
    assert replay.verify(make(a["actions"],0,index),make(b["actions"],0,index)) == ("opponent",None)
    assert replay.verify(a,b)[0] == replay.prior.classify(a,b)[0]


def test_reraise_counts_only_new_chips():
    path = "raise:250/call/check/check/check/check/bet:400/raise:1200/"
    a,b = make(path+"fold",0),make(path+"raise:2200/fold",0)
    assert replay.verify(a,b) == (("large","fold to raise"),"fold")
    assert b["chips"]-a["chips"] == 2100
    with pytest.raises(ValueError, match="payoff"):
        replay.verify(a,dict(b,chips=0))
    with pytest.raises(IllegalAction):
        replay.verify(a,dict(b,actions=path+"raise:1300/fold"))


def test_single_block_effect_includes_zero_blocks():
    path = "raise:250/call/bet:750/"
    a,b = make(path+"fold"), make(path+"raise:1700/fold")
    batch = replay.block([a]*200, [b]+[a]*199)
    none = replay.block([a]*200, [a]*200)
    base = replay.prior.block([a]*200, [b]+[a]*199)
    same = replay.prior.block([a]*200, [a]*200)
    ref = replay.prior.summarize([base,same,same],
        dict(paired_hands=600,bb100=1250/600,interval95=None), dict(hands=600,closing=dict(hands=0,delta=0)))
    result = replay.summary([batch,none,none],ref)
    assert result["raises"]["omit_one_range"] == [0.0,1250/400]
    assert result["replayed"] == 2
    assert result["replies"]["fold"] == result["raises"]
    assert result["replies"]["call"]["omit_one_range"] is None
    batch["fold"]["delta"] += 1
    with pytest.raises(ValueError, match="Reply totals"):
        replay.summary([batch,none,none],ref)

