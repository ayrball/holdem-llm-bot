"""Grading a player's decisions after a hand."""
import dataclasses
import re

import numpy as np
import pytest

from agent.preflop import CLASS, Preflop
from agent.review import Reviewer, _made
from agent.solverbot import SolverBot
from engine.cards import card_id
from engine.deal import make_deal
from engine.evaluator import category, strengths
from engine.hand import Hand
from engine.menus import V1G
from oracle.checkdown import CheckdownSolve
from oracle.pfs_client import DEFAULT_EXE, PfsClient, Spot

needs_solver = pytest.mark.skipif(not DEFAULT_EXE.exists(), reason="oracle/pfs-cli is not built")
THREE_BET = ("raise:250", "raise:875", "call")


class FakeLibrary:
    """Stands for a library that holds every 3-bet-pot flop, so grading can be tested without data/."""

    def find(self, board, preflop, hole, seat):
        if tuple(preflop) != THREE_BET:
            return None
        p = Preflop()
        for s, t in zip((1, 0, 1), preflop):
            p.apply(s, t)
        return CheckdownSolve(Spot("".join(board), 1750, 19125, *(np.where(r >= 0.003, r, 0) for r in p.reach)))


@pytest.fixture(scope="module")
def client():
    with PfsClient(threads=4) as c:
        yield c


def deal_with(holes, board="Ks7h2d4c9s"):
    b = tuple(board[i:i + 2] for i in range(0, 10, 2))
    base = make_deal(1, 0)
    used = [*holes[0], *holes[1], *b]
    rest = [c for c in base.deck if c not in used]
    for cut in range(1):
        deck = tuple([holes[0][0], holes[1][0], holes[0][1], holes[1][1], *b, *rest])
        d = dataclasses.replace(base, deck=deck)
        if set(d.hole[0]) == set(holes[0]) and "".join(d.board_for_street(1)) == board[:6]:
            return d
    deck = tuple([*holes[0], *holes[1], *b, *rest])
    d = dataclasses.replace(base, deck=deck)
    assert set(d.hole[0]) == set(holes[0]) and "".join(d.board_for_street(1)) == board[:6]
    return d


def play(holes, *tokens, board="Ks7h2d4c9s"):
    h = Hand(deal_with(holes, board), 20_000, V1G)
    for t in tokens:
        h.apply(t)
    return h


def grades(client, hand, seat, library=None):
    return Reviewer(client, library=library, time_limit_s=60).review(hand, seat)     # finished solves repeat exactly, cut-off ones do not


def test_made_hands_agree_with_the_evaluator():
    rng = np.random.default_rng(0)
    for _ in range(300):
        cards = [int(c) for c in rng.permutation(52)[:7]]
        want = category(int(strengths(np.array([cards[:5]]), np.array([sorted(cards[5:])]))[0, 0]))
        assert _made(cards) == want
        five = _made(cards[:5])
        assert five <= _made(cards[:6]) or five == 6          # more cards never make it worse
    c = lambda s: [card_id(s[i:i + 2]) for i in range(0, len(s), 2)]
    assert [_made(c(x)) for x in ("As2d3c4h5s", "KsKd7h7c2s", "KsKdKh", "2s5s9sJsKs", "9sTsJsQsKs", "KsQd7h")] == [4, 2, 3, 5, 8, 0]


def test_preflop_grades(client):
    aces, junk = ("As", "Ah"), ("7c", "2s")
    g, = grades(client, play((("Qd", "Jd"), aces), "fold"), 1)
    assert g.verdict == "mistake" and g.cost > 300 and g.best == "raise:250" and "raises to 250" in g.why
    assert {a: e for a, _, e in g.options}["fold"] == 0 and "folding earns 0.0 bb" in g.why
    g, = grades(client, play((("Qd", "Jd"), junk), "raise:250", "fold"), 1)
    assert g.verdict == "mistake" and g.best == "fold" and 10 <= g.cost < 100
    g, = grades(client, play((("Qd", "Jd"), aces), "raise:300", "fold"), 1)
    assert g.verdict == "good" and "judged as raising to 250" in g.why
    g, *_ = grades(client, play((("Qd", "Jd"), aces), "raise:5000"), 1)     # a size nowhere near the solution's
    assert g.verdict == "ungraded" and g.trust == "none"


def test_limped_hands_are_graded_in_the_game_with_limps(client):
    aces, junk = ("As", "Ah"), ("7c", "2s")
    g, *_ = grades(client, play((("Qd", "Jd"), junk), "call"), 1)
    assert g.trust == "solved" and g.cost is not None and [a for a, *_ in g.options][:3] == ["fold", "call", "raise:250"]
    g, *_ = grades(client, play((aces, ("Qd", "Jd")), "call", "check"), 0)
    assert g.verdict == "mistake" and g.cost >= 30 and g.best == "raise:350"
    g, *_ = grades(client, play((junk, ("Qd", "Jd")), "call", "check"), 0)
    assert g.verdict == "good"
    first, second = grades(client, play((("Qd", "Jd"), aces), "call", "raise:350", "fold"), 1)
    assert second.verdict == "mistake" and second.cost > 300
    g, *_ = grades(client, play((junk, aces), "call", "raise:350", "raise:1225", "fold"), 0)[1:]
    assert g.verdict == "good"


def test_preflop_prices_are_left_out_where_the_solver_never_learnt_the_replies(client):
    aces = ("As", "Ah")
    g, = grades(client, play((("Qd", "Jd"), aces), "allin:20000", "fold"), 1)              # an open shove
    assert g.verdict == "mistake" and g.cost is None and "no reliable price" in g.why
    g, = grades(client, play((("7c", "2s"), aces), "allin:20000", "call"), 0)              # and the reply to one
    assert g.verdict == "mistake" and g.cost is None
    g, = grades(client, play((aces, ("Qd", "Jd")), "raise:300", "fold"), 0)                # close to the solved size
    assert g.verdict == "mistake" and g.cost > 300 and "as if the earlier raises" in g.why
    g, = grades(client, play((aces, ("Qd", "Jd")), "raise:600", "fold"), 0)                # too far from it
    assert g.verdict == "mistake" and g.cost is None


def test_a_measured_call_value_replaces_the_model_between_calling_and_folding(client, monkeypatch):
    from agent.preflop import class_of, lab_tree
    tree, hole = lab_tree(), ("Kh", "4d")                               # K4o: the solution always calls an open
    measured = lambda ev, err: monkeypatch.setattr(tree, "_measured", {(1,): {str(class_of(hole)): [ev, err]}})
    fold = lambda size="raise:250": grades(client, play((hole, ("Qd", "Jd")), size, "fold"), 0)[0]
    monkeypatch.setattr(tree, "_measured", {})
    before = fold()
    assert before.verdict == "mistake" and "solved flops" not in before.why
    measured(60, 12)
    g = fold()
    assert g.verdict == "mistake" and g.cost == 60 and g.best == "call" and "On solved flops calling earns about 0.6 bb" in g.why
    assert {a: e for a, _, e in g.options}["call"] == 60
    measured(5, 1)                                                      # never the modelled 3-bet: K4o does not 3-bet
    assert fold().cost == 5 and fold().verdict == "rare"
    measured(20, 25)                                                    # within its own sampling error
    g = fold()
    assert g.verdict == "rare" and "about equal" in g.why
    measured(-15, 5)
    assert fold().verdict == "good"                                     # now folding is the solution
    g, *_ = grades(client, play((hole, ("Qd", "Jd")), "raise:250", "call"), 0)
    assert g.verdict == "mistake" and g.cost == 15 and g.best == "fold" and "On solved flops calling earns about -0.1 bb" in g.why


def test_a_measured_call_is_not_set_against_a_modelled_raise(client, monkeypatch):
    from agent.preflop import class_of, lab_tree
    kings = ("Kd", "Kc")
    call = lambda: grades(client, play((kings, ("As", "Ah")), "raise:250", "call"), 0)[0]
    monkeypatch.setattr(lab_tree(), "_measured", {})
    before = call()
    monkeypatch.setattr(lab_tree(), "_measured", {(1,): {str(class_of(kings)): [100.0, 5.0]}})
    after = call()
    assert (after.verdict, after.cost, after.best, after.why) == (before.verdict, before.cost, before.best, before.why)
    assert before.verdict == "mistake" and before.best == "raise:875"


def test_the_saved_preflop_prices_agree_with_the_saved_strategy():
    p = Preflop()
    for path, limit in (((), 1), ((1,), 1), ((1, 2), 2)):               # chips lost on average by playing the saved strategy
        toks, probs = p._table(path)
        reach = np.array(p.tree._nodes[path]["reach"]) * np.bincount(CLASS, minlength=169)
        evs = np.array([[np.nan if e is None else 100 * e for e in p.tree.evs(path, c)] for c in range(169)]).T
        known = np.where(np.isnan(evs), 0, probs)                       # aces sometimes shove, which has no price
        loss = np.nanmax(evs, 0) - np.nansum(evs * known, 0) / known.sum(0)
        assert (loss * reach).sum() / reach.sum() < limit, path


@needs_solver
def test_an_unsolved_flop_never_leads_to_a_firm_mistake(client):
    h = play((("Ks", "Kd"), ("8c", "6c")), "raise:250", "call", "check", "check", "check", "bet:330", "fold", board="Kh7h2d4c9s")
    pre, flop, turn, fold = grades(client, h, 0)
    assert flop.verdict == "ungraded" and "no solution" in flop.why
    assert fold.verdict == "possible" and fold.trust == "estimate" and fold.cost > 100       # folded three kings
    assert {turn.trust} == {"estimate"} and turn.verdict != "mistake"


@needs_solver
def test_a_solved_flop_gives_priced_mistakes_and_true_reasons(client):
    h = play((("Ks", "Kd"), ("As", "Kc")), *THREE_BET, "check", "check", "check", "bet:1155", "fold", board="Kh7h2d4c9s")
    *_, fold = grades(client, h, 0, FakeLibrary())
    assert fold.verdict == "mistake" and fold.trust == "solved" and fold.cost > 1000
    evs = {a: e for a, _, e in fold.options}
    assert evs["fold"] == 0 and fold.cost == pytest.approx(max(evs.values()), abs=1) and evs[fold.best] == max(evs.values())
    assert "three of a kind" in fold.why and "Calling 1,155 into 2,905 needs 28%, so you had enough" in fold.why
    assert re.search(r"folding earns 0\.0 bb", fold.why)


@needs_solver
def test_an_odd_size_is_priced_by_adding_it_to_the_solve(client):
    h = play((("Ks", "Kd"), ("As", "Qc")), *THREE_BET, "check", "check", "bet:4000", "fold", board="Kh7h2d4c9s")
    *_, bet = grades(client, h, 0, FakeLibrary())
    assert "bet:4000" in [a for a, _, _ in bet.options] and bet.trust == "solved" and bet.cost is not None


@needs_solver
def test_a_bet_the_solution_never_makes_has_no_price(client, monkeypatch):
    h = play((("Ac", "Jc"), ("As", "Qc")), *THREE_BET, "check", "check", "bet:9000", "fold", board="Kh7h2d4c9s")
    bet = lambda: [g for g in grades(client, h, 0, FakeLibrary()) if g.token == "bet:9000"][0]
    monkeypatch.setattr(Reviewer, "_usage", staticmethod(lambda node, i: 1.0))
    priced = bet()
    assert priced.verdict == "mistake" and priced.cost > 30
    monkeypatch.setattr(Reviewer, "_usage", staticmethod(lambda node, i: 0.0))
    monkeypatch.setattr(Reviewer, "_reply_error", lambda *a: 0.0)
    g = bet()
    assert g.verdict == "mistake" and g.cost is None and "no reliable price" in g.why
    assert {a: e for a, _, e in g.options}["bet:9000"] is None
    monkeypatch.setattr(Reviewer, "_reply_error", lambda *a: float("inf"))
    assert bet().verdict == "possible" and bet().cost is None
    monkeypatch.undo()                                                  # a shove nobody makes: its small price is made up
    shove = play((("Qs", "Jd"), ("As", "Qc")), *THREE_BET, "check", "check", "allin:19125", "fold", board="Kh7h2d4c9s")
    g = grades(client, shove, 0, FakeLibrary())[-1]
    assert g.token == "allin:19125" and g.verdict == "possible" and g.cost is None


@needs_solver
def test_grades_do_not_depend_on_the_opponents_cards(client):
    line = (*THREE_BET, "check", "check", "check", "bet:1155", "fold")
    a, b = (grades(client, play((("Qs", "Qd"), opp), *line), 0, FakeLibrary()) for opp in (("As", "Kc"), ("8c", "6c")))
    assert [(g.token, g.verdict, g.cost) for g in a] == [(g.token, g.verdict, g.cost) for g in b]


@needs_solver
def test_the_solvers_own_play_is_not_called_a_mistake(client):
    lib, seen = FakeLibrary(), 0
    bots = [SolverBot(client, library=lib), SolverBot(client, library=lib)]
    for index in range(400):
        h = Hand(make_deal(31, index), 20_000, V1G)
        if any(Preflop_weight(h, s) < 0.05 for s in (0, 1)):
            continue
        for t in THREE_BET:
            h.apply(t)
        while not h.over:
            h.apply(bots[h.actor].act(h.snapshot(h.actor)).token)
        for seat in (0, 1):
            for g in grades(client, h, seat, lib):
                if g.street != "preflop":
                    assert g.verdict != "mistake", g
                    seen += 1
        if seen >= 25:
            return
    raise AssertionError("too few hands reached a flop")


def Preflop_weight(h, seat) -> float:
    p = Preflop()
    for s, t in zip((1, 0, 1), THREE_BET):
        p.apply(s, t)
    from engine.cards import combo_index
    return float(p.reach[seat][combo_index(*map(card_id, h.snapshot(seat).hole_own))])
