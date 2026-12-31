"""Full-hand bot: preflop reading, range tracking, failures and scripted opponents."""
import dataclasses

import numpy as np
import pytest

from agent.preflop import CLASS, Preflop, class_of, class_percentile, harmonic, lab_tree
from agent.solverbot import SolverBot
from engine.cards import NUM_COMBOS, card_id, combo_index, parse_cards
from engine.deal import make_deal
from engine.evaluator import COMBOS
from engine.hand import Hand
from engine.menus import V1G
from eval.arena import play_hand
from eval.bots import NAMES, ScriptedBot, draw, made_hand, make_bot
from oracle.pfs_client import DEFAULT_EXE, PfsClient, SolverError

needs_solver = pytest.mark.skipif(not DEFAULT_EXE.exists(), reason="oracle/pfs-cli is not built")


@pytest.fixture(scope="module")
def client():
    with PfsClient(threads=4) as c:
        yield c


def hand(*tokens, seed=42, index=0) -> Hand:
    h = Hand(make_deal(seed, index), 20_000, V1G)
    for t in tokens:
        h.apply(t)
    return h


def export_weights(text: str) -> np.ndarray:
    """A GTOpen range string ('AA,AKs:0.54,...') as 1,326 weights."""
    from oracle.preflop_tree import class_index
    out = np.zeros(NUM_COMBOS)
    for part in text.split(","):
        name, _, w = part.strip().partition(":")
        a, b = name[0], name[1]
        c = class_index(a + "s", b + ("s" if name.endswith("s") else "h"))
        out[CLASS == c] = float(w or 1)
    return out


# ---------------------------------------------------------------- preflop
def test_harmonic_worked_examples():
    """action_translation.md 8.6, WE-1 to WE-3."""
    assert harmonic(0.33, 0.75, 0.5) == pytest.approx(0.5278, abs=1e-4)
    assert harmonic(0, 0.33, 0.2) == pytest.approx(0.3283, abs=1e-4)
    assert harmonic(0.75, 39.5, 2.0) == pytest.approx(0.5645, abs=1e-4)


@pytest.mark.parametrize("line", [["raise:250", "call"], ["raise:250", "raise:875", "call"],
                                  ["raise:250", "raise:875", "raise:1925", "call"]])
def test_tracked_preflop_ranges_match_gtopen_exports(line):
    p, seat = Preflop(), 1
    for tok in line:
        p.apply(seat, tok)
        seat = 1 - seat
    e = lab_tree().flop_export(lab_tree().path_for(line))
    for mine, text in zip(p.reach, (e["range_oop"], e["range_ip"])):
        theirs = export_weights(text)
        scale = mine.max() / theirs.max()            # exports may be scaled to a peak of 1
        assert np.abs(mine - theirs * scale).max() < 0.006


def test_odd_open_is_a_blend_of_its_neighbours():
    a, b = Preflop(), Preflop()
    a.apply(1, "raise:250")
    b.apply(1, "raise:300")                          # WE-7: 87.3% the 250 node, 12.7% the shove
    assert [round(w, 4) for _, w in b.nodes] == [0.8728, 0.1272]
    (ta, sa), (tb, sb) = a.strategy(0), b.strategy(0)
    aces = CLASS[combo_index(card_id("As"), card_id("Ah"))]
    assert ta == tb and np.allclose(sb.sum(0), 1)
    assert sb[0].mean() > sa[0].mean() and sb[tb.index("fold"), aces] < 0.01
    small = Preflop()
    small.apply(1, "raise:200")                      # below every size and nothing passive in the tree: read as 250
    assert small.nodes == [((1,), 1.0)]


def test_measured_values_settle_call_or_fold():
    def play(size, a, b):
        p = Preflop()
        p.apply(1, f"raise:{size}")
        toks, freqs = p.play(0, class_of((a, b)))
        assert sum(freqs) == pytest.approx(1)
        return dict(zip(toks, freqs)), p.strategy(0)[1][:, class_of((a, b))]
    f, tree = play(250, "Qs", "4h")                  # the tree calls; on all flops that loses 0.2 bb
    assert f["call"] == 0 and f["fold"] > 0.9 and tree[1] > 0.9
    assert play(300, "Qs", "4h")[0]["call"] == 0 and play(200, "Qs", "4h")[0]["call"] > 0.9     # a small raise is another matter
    f, tree = play(250, "7s", "6h")                  # the tree folds; calling earns 0.3 bb
    assert f["fold"] == 0 and f["call"] > 0.9 and tree[0] > 0.8
    assert play(300, "7s", "6h")[0]["fold"] > 0.8
    f, tree = play(250, "Ks", "4h")                  # about equal: the tree decides
    assert list(f.values()) == pytest.approx(list(tree))
    def against_3bet(opened, to, a, b):
        p = Preflop()
        p.apply(1, f"raise:{opened}"); p.apply(0, f"raise:{to}")
        return dict(zip(*p.play(1, class_of((a, b)))))
    assert against_3bet(250, 875, "As", "5h")["call"] == 0 and against_3bet(250, 875, "Ts", "9h")["fold"] == 0
    p = Preflop()
    for seat, tok in ((1, "raise:250"), (0, "raise:875"), (1, "raise:1925")):
        p.apply(seat, tok)
    assert dict(zip(*p.play(0, class_of(("As", "Qh")))))["call"] == 0 < dict(zip(*p.play(0, class_of(("Js", "Ts")))))["call"]
    assert against_3bet(400, 875, "As", "5h")["call"] > 0.5         # already in for more, so calling is cheaper


def test_limps_and_lines_beyond_the_tree():
    p = Preflop()
    p.apply(1, "call")
    toks, s = p.strategy(0)
    aces, junk = class_of(("As", "Ah")), class_of(("7s", "2h"))
    assert toks[:2] == ["check", "raise:350"] and s[1, aces] > 0.9 and s[0, junk] > 0.9
    limper = p.reach[1].copy()
    assert 0 < limper[CLASS == junk].min() < limper.max() == 1     # weak hands stay possible, whoever limps
    p.apply(0, "raise:350")
    assert p.reach[0].sum() < 0.6 * len(p.reach[0])
    toks, s = p.strategy(1)
    assert toks[0] == "fold" and s[0, junk] > 0.9 > 0.1 > s[0, aces]
    before = p.reach[1].copy()
    p.apply(1, "raise:1225")
    assert p.reach[1].sum() < 0.5 * before.sum()
    toks, s = p.strategy(0)
    assert toks[:2] == ["fold", "call"] and s[0, aces] < 0.01
    checked = Preflop()
    checked.apply(1, "call"); checked.apply(0, "check")
    assert np.array_equal(checked.reach[1], limper) and checked.reach[0].sum() < 1326
    odd = Preflop()                                  # a raise between the solved sizes counts as partly a check, partly a raise
    odd.apply(1, "call"); odd.apply(0, "raise:250")
    assert 0 < odd.reach[0][CLASS == junk].max() < odd.reach[0][CLASS == aces].min() < 1
    assert odd.strategy(1)[0][:2] == ["fold", "call"] and odd.nodes == [((1, 1), 1.0)]
    q = Preflop()
    for seat, tok in ((1, "raise:250"), (0, "raise:875"), (1, "raise:1925"), (0, "raise:4235"), (1, "allin:20000")):
        q.apply(seat, tok)
    assert q.strategy(0) is None                     # the tree has no jam over a 5-bet; the bot then uses equity


# ---------------------------------------------------------------- postflop tracking
@needs_solver
def test_range_follows_the_solvers_frequencies(client):
    h = hand("raise:250", "call", "check")
    bot = SolverBot(client, target_pct=2.0)
    bot.observe(h.snapshot(1))
    before, node = bot.ranges()[1], bot._model.node(["check"])
    i = node.actions.index("bet:375")
    h.apply("bet:375")
    bot.observe(h.snapshot(1))
    after = bot.ranges()[1]
    assert np.allclose(after, before * node.strategy(i), atol=1e-6) and 0 < after.sum() < before.sum()
    assert bot._path == ["check", "bet:375"]


@needs_solver
def test_odd_bet_narrows_the_range_then_resolves_with_the_real_size(client):
    h = hand("raise:250", "call", "check", "check")  # turn, 500 in the pot, seat 0 first
    bot = SolverBot(client, target_pct=1.0)
    bot.observe(h.snapshot(1))
    before, node = bot.ranges()[0], bot._model.node([])
    assert node.actions == ("check", "bet:330")
    h.apply("bet:200")
    d = bot.act(h.snapshot(1))
    f = harmonic(0, 0.66, 0.4)
    want = before * (f * node.strategy(0) + (1 - f) * node.strategy(1))
    got = bot.ranges()[0]
    assert np.allclose(got / got.max(), want / want.max(), atol=1e-6)
    assert d.source == "solver" and bot._model.node([]).actions == ("bet:200",)
    assert d.actions[:2] == ("fold", "call") and d.evs is not None and not d.errors


@needs_solver
def test_close_enough_size_is_read_as_the_menu_size(client):
    h = hand("raise:250", "call", "check", "check", "bet:332")
    bot = SolverBot(client, target_pct=2.0)
    bot.observe(h.snapshot(1))
    assert bot._path == ["bet:330"] and bot._raw == ["bet:332"]
    h.apply("call")
    bot.observe(h.snapshot(1))
    assert bot._pot == 1164 == h.state.total_pot_amount          # real chips carry on


@needs_solver
def test_ranges_stay_valid_through_a_whole_hand(client):
    h = hand("raise:250", "call", "check", "bet:375", "call", "check", "bet:825", "call", "check")
    for seat in (0, 1):
        bot = SolverBot(client, target_pct=2.0)
        bot.observe(h.snapshot(seat))
        dead = np.isin(COMBOS, [card_id(c) for c in h.board]).any(1)
        assert bot._pot == 2900 and bot._street == 3
        for r in bot.ranges():
            assert np.isfinite(r).all() and (r >= 0).all() and r[dead].sum() == 0 and r.sum() > 0
        mine = combo_index(*(card_id(c) for c in h.snapshot(seat).hole_own))
        assert bot.ranges()[seat][mine] > 0


def test_never_reads_the_opponents_cards():
    """Same public hand and same own cards, different opponent cards: same snapshot, so the same play."""
    h = hand("raise:250")
    deck = list(h.deal.deck)
    deck[2], deck[20] = deck[20], deck[2]
    other = Hand(dataclasses.replace(h.deal, deck=tuple(deck)), 20_000, V1G)
    other.apply("raise:250")
    assert h.snapshot(0) == other.snapshot(0) and h.snapshot(1) != other.snapshot(1)


# ---------------------------------------------------------------- failures
class BrokenClient:
    def solve(self, *a, **k):
        raise SolverError("E_WORKER_DEAD", "injected")


def test_plays_on_without_the_rust_solver():
    h = hand("raise:250", "call", "check", "check", "bet:200")
    d = SolverBot(BrokenClient()).act(h.snapshot(1))
    assert d.source == "checkdown" and len(d.errors) >= 1 and d.token.split(":")[0] in ("fold", "call", "raise")
    h.apply(d.token)


def test_equity_is_the_last_resort(monkeypatch):
    def broken(*a, **k):
        raise SolverError("E_BAD_SPOT", "injected")
    monkeypatch.setattr("agent.solverbot.CheckdownSolve", broken)
    h = hand("raise:250", "call", "check", "check", "bet:200")
    d = SolverBot(BrokenClient()).act(h.snapshot(1))
    assert d.source == "equity" and d.token in ("fold", "call") and 0 < d.equity < 1


@needs_solver
def test_survives_the_worker_dying_mid_street(client):
    h = hand("raise:250", "call", "check", "check")
    bot = SolverBot(client, target_pct=2.0)
    bot.observe(h.snapshot(1))
    client._proc.kill()
    client._proc.wait()
    h.apply("bet:330")
    d = bot.act(h.snapshot(1))
    assert d.source == "solver" and d.errors
    h.apply(d.token)


def test_rejects_other_stack_sizes():
    h = Hand(make_deal(1, 0), 10_000, V1G)
    with pytest.raises(ValueError, match="20000"):
        SolverBot(BrokenClient()).act(h.snapshot(1))


# ---------------------------------------------------------------- scripted bots
def test_scripted_draw_golden_value():
    snap = dataclasses.replace(hand("raise:250").snapshot(0), deal_key="42:0")
    assert draw(snap, "maniac") == 0.23246462870910956        # solverbot_mvp.md 11.2


def test_made_hand():
    b = tuple(parse_cards("KsKd7h4c2s"))
    assert made_hand(("7c", "3d"), b) and made_hand(("5c", "5d"), b) and made_hand(("Js", "Ts"), tuple(parse_cards("KsQd7s4s2c")))
    assert not made_hand(("Ac", "Qd"), b) and made_hand(("5c", "3d"), tuple(parse_cards("2s4c6hKd")))


def test_scripted_bots_play_legal_hands_against_each_other():
    specs = [*NAMES, "check_call+limp"]
    for i in range(300):
        a, b = make_bot(specs[i % len(specs)]), make_bot(specs[(i * 7 + i // 9) % len(specs)])
        h, _ = play_hand((a, b), 9, i)
        assert h.over and sum(h.payoffs()) == 0
    with pytest.raises(ValueError):
        ScriptedBot("nobody")


def test_class_percentile_is_sensible():
    p = class_percentile()
    at = lambda a, b: p[CLASS[combo_index(card_id(a), card_id(b))]]
    assert at("As", "Ah") == 0 and at("As", "Ks") < at("Kd", "Qh") < at("9s", "8s") < at("3s", "2h")
    assert at("3s", "2h") > 0.98


@needs_solver
def test_two_solver_bots_play_each_other(client):
    bots = [SolverBot(client, target_pct=3.0, time_limit_s=3.0) for _ in range(2)]
    for i in range(4):
        _, log = play_hand(bots, 77, i)
        assert all(not d.errors for _, _, d, _ in log)
