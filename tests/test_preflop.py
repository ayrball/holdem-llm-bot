"""Exercise every branch of the checked-in 200 bb preflop tree."""
import pytest

from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from oracle.preflop_tree import PreflopTree


@pytest.fixture(scope="module")
def tree():
    return PreflopTree()


@pytest.mark.parametrize("bad", [
    "allin", "allin:1", "raise:20000", "raise:+250", "raise:0250", "raise:250.0",
    "raise:251", "bet:250", "fold:0", "call:55", "check", "raise:",
])
def test_unsupported_history(tree, bad):
    assert tree.path_for([bad]) is None
    assert tree.path_for(["raise:250", bad]) is None
    assert tree.strategy_for([bad], ("As", "Ah"), ["fold"]) is None


def test_opening_call_is_unsupported(tree):
    assert tree.path_for(["call"]) is None
    assert tree.path_for(["raise:250", "call"]) == (1, 1)


def test_all_branches(tree):
    pending = [((), [])]
    decisions = flops = allin_calls = 0
    while pending:
        path, tokens = pending.pop()
        h = Hand(make_deal(42, 0), 20_000, V1G)
        for token in tokens:
            h.apply(token)
        assert tree.path_for(tokens) == path
        node = tree.node(path)
        if node is None:
            assert tree.path_for(tokens + ["fold"]) is None
            if h.over:
                assert tree.flop_export(path) is None
                if tokens[-1] == "call":
                    assert h.tree is None and len(h.board) == 5
                    allin_calls += 1
            else:
                export = tree.flop_export(path)
                assert h.street == 1
                assert export["pot_bb"] * 100 == pytest.approx(h.tree.pot)
                assert export["eff_stack_bb"] * 100 == pytest.approx(h.tree.effective_stack)
                flops += 1
            continue

        decisions += 1
        assert h.street == 0 and node.actor_pos == ("BB", "SB")[h.actor]
        legal = h.legal()
        assert node.tokens() == [t for t in legal if path or t != "call"]
        hole = ("As", "Ah")
        probs = tree.strategy(path, hole)
        assert sum(probs) == pytest.approx(1)
        mapped = tree.strategy_for(tokens, hole, list(reversed(legal)))
        if not path:
            assert mapped["call"] is None
        for i, token in enumerate(node.tokens()):
            assert mapped[token] == probs[i]
            pending.append((path + (i,), tokens + [token]))
    assert (decisions, flops, allin_calls) == (9, 4, 4)
