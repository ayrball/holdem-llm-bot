"""Validate size masking and keep archived EV labels on their own actions."""
from dataclasses import replace

import pytest

from engine.hand import Hand
from engine.menus import V1G
from eval.consistency import synthetic
from eval.hidden_size import OPENINGS, check_pair, mask_bet, report, score, summarize, vector


def dealt(pot, total):
    h = Hand(synthetic("5c6dAh"), 20000, V1G)
    for t in (*OPENINGS[pot], "check", f"bet:{total}"):
        h.apply(t)
    return h


@pytest.mark.parametrize("pot,small,big", [(500,165,375),(1750,578,1313)])
@pytest.mark.parametrize("hidden", ["33","75"])
def test_mask_hides_only_requested_size(pot,small,big,hidden):
    keep = "75" if hidden == "33" else "33"
    totals = {"33":small, "75":big}
    a,b = dealt(pot,totals[keep]), dealt(pot,totals[hidden])
    left = mask_bet(a,pot,keep)
    target = b.snapshot(0)
    live = mask_bet(b,pot,keep)
    check_pair(left,target,live)
    assert live.legal[:2] == target.legal[:2] == ("fold","call")
    assert live.legal[-1].startswith("allin:") and target.legal[-1].startswith("raise:")
    assert left.legal[-1] != target.legal[-1]
    assert live.bounds.call_add == totals[hidden] and left.bounds.call_add == totals[keep]
    with pytest.raises(ValueError):
        check_pair(left,target,replace(live, pot=live.pot+1))
    with pytest.raises(ValueError):
        check_pair(left,target,target)


def test_target_ev_scoring_and_order():
    s = dealt(500,165).snapshot(0)
    p = vector(s, ({"raise:413":.3,"fold":.2,"call":.5}, "model", ""), "model")
    assert p == [.2,.5,.3]
    assert score(p, dict(evs=[0,100,50],strategy=[.1,.7,.2]),500) == pytest.approx([.07,.2,.1,.2,.1])
    with pytest.raises(ValueError):
        vector(s, ({"raise:413":.3,"fold":.2,"call":.6}, "model", ""), "model")


def test_screen_rejects_single_direction_regression():
    rows = [dict(starting_pot=p, hide=h, group=g, baseline=[.2]*5, candidate=[.1]*5, live_grouped_tv=.2)
            for p in OPENINGS for h in ("33","75") for g in ("a","b")]
    assert report(rows)["passes_screen"]
    assert summarize(rows)["upper"]["tv"] == pytest.approx(-.1)
    for r in rows[:2]:
        r["candidate"][4] = .25
    result = report(rows)
    assert result["overall"]["delta"]["raise_error"] < 0
    assert not result["passes_screen"]
    with pytest.raises(ValueError):
        summarize(rows[:1])

def test_raise_cap_preserves_fold_and_no_more_chips():
    from eval.raise_cap import cap_raise
    p = [.25,.45,.30]
    assert cap_raise(p, "raise:400", "raise:800") == pytest.approx([.25,.60,.15])
    assert cap_raise(p, "raise:800", "raise:400") == pytest.approx(p)
    with pytest.raises(ValueError):
        cap_raise(p, "raise:400", "allin:800")


@pytest.mark.parametrize("prefix,move", [
    ((), "raise:249"),
    (("raise:250","call","check"), "bet:165"),
    (("raise:250","call","bet:375"), "raise:938"),
    (("raise:250","call","bet:375"), "allin:19750"),
])
def test_review_price_alternatives_follow_real_bets(prefix, move):
    from riverlab import Match
    def start():
        h = Hand(synthetic("5c6dAh"), 20000, V1G, action_key="test")
        for t in prefix:
            h.apply(t)
        return h
    h = start()
    game = Match(h.actor, h)
    game.step(move)
    data = game.notes[0]["sizing"]
    assert not any("sizing" in note for note in game.notes[1:])
    if not h.over:
        assert not game.view()["review"]
    for n in [data["low"],*data["menu"],data["high"]]:
        other = start()
        kind = "allin" if n == data["high"] else "raise" if other.street == 0 or other.bounds().call_add else "bet"
        other.apply(f"{kind}:{n}")
        delta = n-data["total"]
        assert other.bounds().call_add == data["call"] + delta
        assert other.snapshot(other.actor).pot == data["pot"] + delta
