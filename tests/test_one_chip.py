"""Adjacent wager behavior and grounded post-hand pricing."""
from dataclasses import replace

import pytest

from engine.hand import Hand
from engine.menus import V1G
from eval.consistency import synthetic
from eval.one_chip import distribution, metrics, neighbors
from riverlab import Match, decide, explain


def play(*prefix):
    h = Hand(synthetic("5c6dAh"), 20000, V1G)
    for action in prefix:
        h.apply(action)
    return h


def test_neighbor_keeps_cards_and_real_price():
    game = play("raise:250", "call", "check", "bet:375")
    s = game.snapshot(game.actor)
    cases = list(neighbors(game))
    assert [offset for offset, _ in cases] == [-1,1]
    for offset, alt in cases:
        assert (alt.board, alt.hole_own, alt.seat) == (s.board, s.hole_own, s.seat)
        assert alt.history[-1].tree_token is None
        assert alt.pot == 875 + offset
        assert alt.bounds.call_add == 375 + offset
        normal = f"raise:{935 if offset == -1 else 940}"
        assert alt.legal == ("fold", "call", normal, "allin:19750")
        mix, source, _ = decide(alt)
        assert source == "Equity fallback"
        assert mix.get("allin:19750", 0) == 0 and mix[normal] > 0
        assert distribution(alt, source) == pytest.approx([mix["fold"], mix["call"], mix[normal]])
    assert s.legal == ("fold","call","raise:938")
    assert not game.off_tree


def test_neighbor_below_shove_reopens_raise():
    game = play("raise:250","raise:875","call","bet:1313","call",
                "bet:2888","raise:7219","call","check","allin:10593")
    cases = list(neighbors(game))
    assert len(cases) == 1
    offset, s = cases[0]
    assert offset == -1 and s.history[-1].token == "bet:10592"
    assert s.bounds.agg_min_to == 10593 and s.legal == ("fold","call","allin:10593")
    assert game.bounds().agg_min_to is None


def test_groups_raises_and_all_ins(monkeypatch):
    game = play("raise:250", "call", "bet:375")
    s = game.snapshot(game.actor)
    def policy(s):
        return ({"fold":.2, "call":.5, s.legal[-1]:.3}, "policy", "")
    monkeypatch.setattr("eval.one_chip.decide", policy)
    assert distribution(s,"policy") == distribution(replace(s, legal=("fold","call","allin:19750")), "policy")
    with pytest.raises(ValueError):
        distribution(s,"different")


def test_mean_distance_is_not_distance_between_means():
    rows = [dict(file="file",line=3,tv=.8,model=[.9,.1,0],fallback=[.1,.9,0]),
            dict(file="file",line=4,tv=.8,model=[.1,.9,0],fallback=[.9,.1,0])]
    result = metrics(rows)
    assert result["mean_tv"] == .8 and result["above_half"] == 2
    assert result["model"] == result["fallback"]


@pytest.mark.parametrize("prefix,token,nearest,direction", [
    ((), "raise:249", 250, "below"),
    (("raise:250","call"), "bet:376", 375, "above"),
    (("raise:250","call","check"), "bet:164", 165, "below"),
    (("raise:250","call","bet:375"), "raise:939", 938, "above"),
])
def test_custom_review_uses_actual_call_price(prefix,token,nearest,direction):
    game = play(*prefix)
    s = game.snapshot(game.actor)
    note = explain(s,token,*decide(s))
    game.apply(token)
    reply = game.snapshot(game.actor)
    info = note["custom"]
    assert info["nearest"] == nearest
    assert info["pot"] == reply.pot
    assert info["call"] == reply.bounds.call_add
    assert info["equity"] == pytest.approx(info["call"]/(reply.pot+info["call"]))
    assert f"1 chip {direction}" in note["reason"]
    assert "No grade." in note["reason"] and token not in note["mix"]
    assert Match(s.seat,game,notes=[note]).view()["review"] == []


def test_no_invented_nearby_wager_or_forced_price():
    h = play("raise:250","call","bet:375","raise:938")
    s = h.snapshot(h.actor)
    note = explain(s,"raise:1750",*decide(s))
    assert note["custom"]["nearest"] is None
    assert "nearest" not in note["reason"]
    assert "custom" not in explain(s,"call",*decide(s))
    assert "custom" not in explain(s,"fold",*decide(s))


def test_short_shove_has_no_legal_neighbor():
    prefix = "raise:250/raise:875/call/bet:1313/raise:3281/call/check/check/bet:8313"
    h = play(*prefix.split("/"))
    assert h.bounds().agg_min_to == h.bounds().agg_max_to == 15844
    h.apply("allin:15844")
    assert not list(neighbors(h))


def test_custom_price_matches_real_engine_across_all_supported_paths():
    from eval.bet_boundaries import amounts, paths, start, wager
    from riverlab import custom_price
    counts = [0, 0]
    for group, prefix in paths(["5c6dAh"]):
        deal = synthetic(group)
        h = start(deal, prefix)
        s = h.snapshot(h.actor)
        for total in amounts(s):
            token = wager(s, total)
            info = custom_price(s, token)
            if token in s.legal:
                assert info is None
                counts[0] += 1
                continue
            branch = start(deal, prefix)
            branch.apply(token)
            reply = branch.snapshot(branch.actor)
            assert info["total"] == total
            assert info["pot"] == reply.pot
            assert info["call"] == reply.bounds.call_add
            assert info["equity"] == pytest.approx(reply.bounds.call_add/(reply.pot+reply.bounds.call_add))
            if info["nearest"] is not None:
                kind = token.split(":")[0]
                assert f"{kind}:{info['nearest']}" in s.legal
            counts[1] += 1
    assert counts == [230, 1568]
