"""Catch all-in mismatches caused by rounding earlier bets to whole chips."""
from dataclasses import replace

import pytest

from engine.hand import Hand
from engine.menus import V1G, TreeAction, TreeState
from eval.consistency import synthetic
from eval.live_replay import OPENINGS, expected_menu
from eval.replay_impact import summary
from learning.strategy import snapshot_features


def play(path):
    game = Hand(synthetic("5c6dAh"), 20000, V1G)
    for token in path:
        game.apply(token)
    return game


@pytest.mark.parametrize("path,exact,actual", [
    ("raise:250/call/bet:375/raise:938/call/check/bet:1568/raise:3919/call/bet:10213", 14893.75, 14893),
    ("raise:250/raise:875/call/bet:1313/call/bet:2888/raise:7219/call/check", 10593.75, 10593),
    ("raise:250/raise:875/call/bet:1313/call/bet:2888/call/bet:10150", 14925, 14924),
])
def test_shove_uses_real_stack_and_retains_exact_solver_value(path, exact, actual):
    game = play(path.split("/"))
    token = f"allin:{actual}"
    assert token == game.legal()[-1]
    step = game.apply(token)
    assert step.tree_to == pytest.approx(exact)
    assert step.to == actual and not game.off_tree
    assert game.legal() == ["fold", "call"]
    assert snapshot_features(game.snapshot(game.actor)) is not None
    game.apply("call")
    assert game.over and sum(game.payoffs()) == 0 and sum(game.state.stacks) == 40000


def test_distinguish_custom_shove_and_nearby_bet():
    game = play(OPENINGS[500])
    assert game.apply("allin:19750").tree_token is None
    assert game.off_tree and snapshot_features(game.snapshot(game.actor)) is None
    game = play("raise:250/raise:875/call/bet:1313/call/bet:2888/raise:7219/call/check".split("/"))
    assert game.apply("bet:10592").tree_token is None
    assert game.off_tree


def test_solver_shove_uses_street_total():
    state = replace(TreeState.root(500, 19750), street_bet=(375, 938), put=(625, 1188))
    assert state.is_allin(TreeAction("raise", 19750))
    assert not state.is_allin(TreeAction("raise", 19749.5))
    assert not state.is_allin(TreeAction("call", 19750))


@pytest.mark.parametrize("pot,nodes,shoves", [(500, 196, 5), (1750, 166, 32)])
def test_every_live_menu_path(pot, nodes, shoves):
    pending = [OPENINGS[pot]]
    count = allins = 0
    while pending:
        path = pending.pop()
        game = play(path)
        if game.over:
            assert sum(game.state.stacks) == 40000
            continue
        assert not game.off_tree and game.tree is not None
        s = game.snapshot(game.actor)
        assert s.legal == expected_menu(game.tree, s)
        count += 1
        for token in s.legal:
            allins += int(token.startswith("allin:"))
            if token != "fold":
                pending.append(path + (token,))
    assert (count, allins) == (nodes, shoves)


def test_paired_guard_rejects_regression_and_keeps_clusters():
    cases = [dict(group="a", before=[.5, .5], after=[.1, .1]),
             dict(group="b", before=[.3, .5], after=[.1, .1])]
    result = summary(cases)
    assert result["passed"] and result["delta"] == pytest.approx([-.3, -.4])
    assert result["cluster_interval95"][0] == pytest.approx([-.4, -.4])
    assert result["cluster_interval95"][1] == pytest.approx([-.2, -.4])
    assert summary(cases*2)["cluster_interval95"] == result["cluster_interval95"]
    cases[0]["after"][0] = .9
    assert not summary(cases)["passed"]
    with pytest.raises(ValueError):
        summary(cases[:1])
