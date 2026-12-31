from collections import Counter
import pytest
from eval import hunl_progress
from eval.history_calls import closing_choice, river_summary

PREFIX = "call/check/check/check/check/check/bet:150/"


def hand(move, chips, seat=1, prefix=PREFIX):
    return dict(deal="1:0", actions=prefix+move, seat=seat, chips=chips)


@pytest.mark.parametrize("result,payoff,gain", [(1,-250,-150), (0,0,100), (-1,250,350)])
def test_fold_and_call_are_opposites(monkeypatch,result,payoff,gain):
    monkeypatch.setattr(hunl_progress, "winner", lambda key: result)
    assert closing_choice(hand("call",payoff)) == ("call",gain)
    assert closing_choice(hand("fold",-100)) == ("fold",-gain)


def test_river_raise_price_counts_contribution(monkeypatch):
    monkeypatch.setattr(hunl_progress,"winner",lambda key: -1)
    assert closing_choice(hand("call",-500,0,PREFIX+"raise:400/")) == ("call",-250)


def test_skip_other_actions():
    assert closing_choice(hand("fold",100,0)) is None
    assert closing_choice(hand("call",-20000,prefix="allin:20000/")) is None
    assert closing_choice(hand("check",0,prefix=PREFIX.rsplit("bet",1)[0]+"check/")) is None


def test_wrong_ledger():
    with pytest.raises(ValueError):
        closing_choice(hand("fold",-150))


def test_preserve_empty_blocks():
    report = river_summary([Counter(call=1,call_gain=200),Counter()],list)
    assert report["call"] == dict(decisions=1,chips=200,bb100=.5,interval95=[1,0])
    assert report["fold"]["bb100"] == 0

