"""Independent PokerKit outcomes on fresh validation deals."""
import pytest

from engine.deal import make_deal
from engine.hand import Hand, V1G
from eval import history_terminal_pairs as pairs
from oracle.clean_data import flop_class, split_for


def play(path, seat=1, index=20):
    deal = make_deal(202612292309, index)
    assert split_for(flop_class("".join(deal.flop))) == "validation"
    hand = Hand(deal, 20000, V1G)
    for token in path.split("/"):
        hand.apply(token)
    assert hand.over
    return dict(seat=seat, deal=deal.deal_key, actions=path, chips=hand.payoffs()[seat])


RIVER = "raise:250/call/check/check/check/check/bet:750/"


@pytest.mark.parametrize("i,received", [(20, 0), (29, 2000), (40, 1000)])
def test_river_both_directions(i, received):
    folded = play(RIVER+"fold", index=i)
    called = play(RIVER+"call", index=i)
    cell, path, data = pairs.compare(folded, called)
    assert (cell, path) == ("fold to large", "river")
    assert data["price"] == 750
    assert data["receipts"] == received
    assert data["wins"]+data["ties"]+data["losses"] == 1
    assert data["delta"] == received-750 == called["chips"]-folded["chips"]
    cell, path, rev = pairs.compare(called, folded)
    assert (cell, path) == ("large to fold", "river")
    assert rev["delta"] == -data["delta"]


@pytest.mark.parametrize("prefix,seat,group", [
    ("raise:250/call/check/check/check/check/bet:749/", 1, "fold to small"),
    ("raise:250/call/check/check/check/check/bet:500/raise:1500/", 0, "fold to large"),
    ("raise:19999/call/check/check/check/check/allin:1/", 1, "fold to large"),
    ("call/check/check/check/check/check/check/bet:100/", 0, "fold to small"),
])
def test_sizes_and_raises(prefix, seat, group):
    left, right = (play(prefix+token, seat) for token in ("fold", "call"))
    assert pairs.compare(left, right)[:2] == (group, "river")
    assert pairs.compare(play(prefix+"fold", 1-seat), play(prefix+"call", 1-seat))[1] == "opponent"


@pytest.mark.parametrize("prefix", [
    "allin:20000/", "raise:250/call/allin:19750/", "call/check/check/check/allin:19900/",
])
def test_no_action_after_call(prefix):
    result = pairs.compare(play(prefix+"fold", 0 if prefix == "allin:20000/" else 1),
                           play(prefix+"call", 0 if prefix == "allin:20000/" else 1))
    assert result[:2] == ("fold to large", "earlier all-in")


def test_different_lines_do_not_count_as_closing_switches():
    folded = play(RIVER+"fold")
    assert pairs.compare(folded, play(RIVER+"raise:1500/call"))[1] == "continued"
    assert pairs.compare(folded, play(RIVER.replace("750","749")+"call"))[1] == "earlier change"
    assert pairs.compare(folded, folded) is None
    assert pairs.compare(play(RIVER+"call"), play(RIVER+"raise:1500/call")) is None
    with pytest.raises(ValueError, match="payoff"):
        pairs.compare(folded, dict(play(RIVER+"call"), chips=0))
    with pytest.raises(ValueError, match="Unmatched"):
        pairs.compare(folded, play(RIVER+"call", 0))
    with pytest.raises(ValueError, match="Unmatched"):
        pairs.compare(folded, play(RIVER+"call", index=29))
    with pytest.raises(ValueError, match="Incomplete"):
        pairs.block([folded], [folded])


def test_all_blocks_in_denominator_and_both_returns_checked():
    folded, called = play(RIVER+"fold"), play(RIVER+"call")
    unchanged = [folded]*199
    batch = pairs.block([folded]+unchanged, [called]+unchanged)
    batches = [batch] + [{}]*9
    rows = {cell:dict(hands=0, old=0, new=0) for cell in pairs.CELLS}
    rows["fold to large"] = dict(hands=1, old=-250, new=-1000)
    ref = dict(hands=2000, rows=rows)
    result = pairs.summarize(batches, ref)
    assert result["closing"] == result["large_river"]
    assert result["closing"]["bb100"] == -750/2000
    assert result["closing"]["active_blocks"] == 1
    assert result["closing"]["interval95"][1] == 0
    assert result["rows"]["large to fold"]["river"]["interval95"] is None
    with pytest.raises(ValueError, match="block count"):
        pairs.summarize(batches[:-1], ref)
    rows["fold to large"].update(old=-200, new=-950)
    with pytest.raises(ValueError, match="transition"):
        pairs.summarize(batches, ref)

