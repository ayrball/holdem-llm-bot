"""Check grouping against fresh hands played through the independent engine."""
import pytest

from engine.deal import make_deal
from engine.hand import Hand, V1G
from eval import history_action_changes as changes
from oracle.clean_data import flop_class, split_for


def play(path, seat, index=11):
    deal = make_deal(202612292312, index)
    assert split_for(flop_class("".join(deal.flop))) == "validation"
    hand = Hand(deal, 20000, V1G)
    for token in path.split("/"):
        hand.apply(token)
    assert hand.over
    return dict(actions=path, seat=seat, chips=hand.payoffs()[seat], deal=deal.deal_key, prior_hands=8)


@pytest.mark.parametrize("prefix,left,right,seat,band,move,end", [
    ("raise:250/call/bet:749/", "fold", "call/bet:1500/fold", 1, "small", "fold to call", None),
    ("raise:250/call/bet:750/", "fold", "raise:1600/fold", 1, "large", "fold to raise", None),
    ("raise:250/call/bet:750/", "call/check/check/check/check", "allin:19750/call", 1, "large", "call to raise", None),
    ("raise:1000/call/", "check/bet:750/fold", "bet:750/fold", 0, "large", "check to bet", None),
    ("raise:999/call/", "bet:900/fold", "allin:19001/fold", 0, "small", "size", None),
    ("raise:250/call/check/check/check/check/bet:750/", "call", "fold", 1, "large", "call to fold", "river"),
    ("raise:250/call/check/check/allin:19750/", "call", "fold", 1, "large", "call to fold", "earlier all-in"),
])
def test_groups_ignore_later_actions(prefix, left, right, seat, band, move, end):
    a, b = play(prefix+left, seat), play(prefix+right, seat)
    reverse = " to ".join(reversed(move.split(" to ")))
    assert changes.classify(a,b) == ((band, move), end)
    assert changes.classify(b,a) == ((band, reverse), end)
    assert changes.classify(play(prefix+left, 1-seat), play(prefix+right, 1-seat))[0][0] == "opponent"
    assert changes.classify(a,a)[0][0] == "same"


def test_reject_misaligned_and_invalid_pairs():
    a = play("raise:250/call/bet:750/fold", 1)
    with pytest.raises(ValueError, match="Different hands"):
        changes.classify(a, play(a["actions"], 1, 16))
    with pytest.raises(ValueError, match="Missing paired"):
        changes.classify(a, dict(a,actions="raise:250/call"))
    with pytest.raises(ValueError, match="passive"):
        changes.classify(a, dict(a,actions="raise:250/call/bet:750/check"))
    with pytest.raises(ValueError, match="fold payoff"):
        changes.classify(dict(a,chips=0), play("raise:250/call/bet:750/call/check/check/check/check", 1))
    with pytest.raises(ValueError, match="Incomplete"):
        changes.block([a], [a])


def test_comparison_retains_zero_blocks_and_checks_source():
    prefix = "raise:250/call/check/check/check/check/bet:750/"
    a, b = play(prefix+"fold", 1), play(prefix+"call", 1)
    one = changes.block([a]*200, [b]+[a]*199)
    same = changes.block([a]*200, [a]*200)
    data = [one]+[same]*9
    delta = b["chips"]-a["chips"]
    switches = dict(hands=2000, closing=dict(hands=1, delta=delta))
    ref = dict(paired_hands=2000, bb100=delta/2000, interval95=changes.metrics.interval([delta/200]+[0]*9))
    report = changes.summarize(data, ref, switches)
    assert report["same"]["hands"] == 1999
    assert report["match"]["bb100"] == report["large"]["fold to call"]["bb100"]
    assert report["both"]["total"]["hands"] == 1
    assert report["small"]["total"]["interval95"] is None
    assert report["opponent"]["hands"] == 0
    with pytest.raises(ValueError, match="Closing"):
        changes.summarize(data, ref, dict(switches,closing=dict(hands=2, delta=delta)))
    with pytest.raises(ValueError, match="Paired change"):
        changes.summarize(data, dict(ref,bb100=0), switches)

