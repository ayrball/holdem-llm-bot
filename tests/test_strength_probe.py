"""The weakness probe and the planted leaks. The long equality runs are on the command line:
python -m strength.probe equal --bot app|cfr --count 10000
"""
import json
import random
from dataclasses import replace
from itertools import combinations

import numpy as np
import pytest
from pokerkit import StandardHighHand

import riverlab
from engine.cards import CANONICAL_DECK
from engine.deal import Deal, make_deal
from engine.hand import Hand
from engine.menus import V1G
from learning import strategy
from strength import probe as P
from strength.leaks import Leaky, leak_script, plant


def gpu():
    try:
        P.cuda()
    except (ImportError, RuntimeError, OSError):
        pytest.skip("No GPU")


def model():
    if not strategy.MODEL.with_name("portable.json.gz").is_file():
        pytest.skip("No model file in data/")


def chance(s, hole):
    """The made-up bot's main probability. It depends on the hand and the public moves."""
    return .1 + .8*((3*P.IDS[hole[0]] + 3*P.IDS[hole[1]] + len(s.history)) % 11)/10


class Fake(P.RangeBot):
    name = "fake"

    def __init__(self):
        self.seen = []

    def mixes(self, s, holes):
        self.seen.append(s.hole_own)
        out = []
        for h in holes:
            p = chance(s, h)
            if s.bounds.call_add:
                out.append({"fold": p/2, "call": 1-p/2})
            else:
                first = next(t for t in s.legal if ":" in t)
                out.append({"check": p, first: 1-p})
        return out


class Recorder(P.RangeBot):
    """Wraps a range bot and records every query. The probe may only ask range_mix."""
    name = "recorder"

    def __init__(self, inner):
        self.inner, self.cards, self.draws = inner, [], 0

    def range_mix(self, s, holes):
        before = random.getstate()
        out = self.inner.range_mix(s, holes)
        self.cards.append(s.hole_own)
        self.draws += random.getstate() != before
        return out

    def act(self, s, u):
        raise AssertionError("The probe asked for a move, which takes a random draw")


def game_with(deal):
    return Hand(deal, 20000, V1G, action_key="test")


def test_p1_river_game():
    assert P.p1(.5)["win"] == pytest.approx(.25, abs=1e-9)
    assert P.p1(1.)["win"] == pytest.approx(.5, abs=1e-9)
    assert P.p1(1.)["moves"]["bet"]["best"] == "call"
    assert P.p1(.5)["moves"]["bet"]["best"] == "call"          # a tie: call comes before fold
    assert P.p1(.25)["moves"]["bet"]["best"] == "fold"


def test_choice_values_by_hand():
    bets = [("bet:50", 50, 50), ("bet:100", 100, 100)]
    folds = {"bet:50": [1, 0], "bet:100": [.5, .5]}
    values, best = P.choice_values(100, 0, [1, 3], [1., 0.], bets, folds, can_fold=False)
    assert values == pytest.approx({"check": 25, "bet:50": .25*100 + .75*-50,
                                    "bet:100": .25*(50 + .5*200) + .75*(50 - 50)})
    assert best == "bet:100"
    raised = P.choice_values(300, 100, [1], [.5], [("raise:700", 700, 500)], {"raise:700": [.2]})[0]
    assert raised["call"] == pytest.approx(.5*400 - 100)
    assert raised["raise:700"] == pytest.approx(.2*300 + .8*(.5*(300+700+500) - 700))
    assert P.choice_values(100, 100, [1], [.5])[1] == "call"   # both 0: call before fold
    with pytest.raises(ValueError):
        P.choice_values(100, 0, [0, 0], [1, 0])


def test_leaks():
    class S:
        street, bounds, pot = 1, type("B", (), {"call_add": 100}), 200        # a bet of the pot
    tokens, rows = ["fold", "call", "raise:600"], [[.2, .5, .3]]
    assert plant(S, tokens, rows, "overfold", 1.)[1].tolist() == [[1, 0, 0]]
    assert plant(S, tokens, rows, "overfold", .25)[1][0] == pytest.approx([.4, .375, .225])
    assert plant(S, tokens, rows, "overfold", 0)[1] == rows
    S.pot = 199
    assert plant(S, tokens, rows, "overfold", 1.)[1] == rows   # more than the pot: the normal answer
    assert plant(S, tokens, rows, "overcall", 1.)[1] == rows   # not the river
    S.street = 3
    assert plant(S, tokens, rows, "overcall", 1.)[1][0] == pytest.approx([0, .7, .3])
    assert plant(S, tokens, rows, "overcall", .25)[1][0] == pytest.approx([.15, .55, .3])
    assert plant(S, ["call"], [[1.]], "overcall", 1.)[0] == ["call", "fold"]
    S.bounds = type("B", (), {"call_add": 0})
    assert plant(S, tokens, rows, "overcall", 1.)[1] == rows   # no bet to face


def test_leaky_changes_act_and_range_mix_alike():
    base = Fake()
    leaky, none = Leaky(base, "overfold", 1.), Leaky(base, "overfold", 0)
    game = game_with(make_deal(5, 1))
    for token in ("raise:250", "call", "bet:250"):
        game.apply(token)
    s = game.snapshot(game.actor)
    for u in (0, .3, .99):
        assert leaky.act(s, u)[0] == "fold"
        assert none.act(s, u)[0] == base.act(s, u)[0]
    tokens, matrix = leaky.range_mix(s, [s.hole_own])
    assert dict(zip(tokens, matrix[0]))["fold"] == 1


def test_win_chances_match_pokerkit():
    gpu()
    hole = ("Ah", "Kh")
    for board in (("2h", "7h", "9c"), ("2h", "7h", "9c", "9d"), ("Ts", "Js", "Qs", "Ks", "As")):
        hands = [h for h in combinations(CANONICAL_DECK, 2) if not set(h) & {*hole, *board}]
        hands = random.Random(len(board)).sample(hands, 3)
        fast = P.win_chances(hole, board, hands)
        for h, got in zip(hands, fast):
            deck = [c for c in CANONICAL_DECK if c not in (*hole, *board, *h)]
            runs = list(combinations(deck, 5-len(board)))
            assert len(runs) == {3: 990, 4: 44, 5: 1}[len(board)]
            score = 0
            for run in runs:
                full = "".join((*board, *run))
                mine = StandardHighHand.from_game("".join(hole), full)
                other = StandardHighHand.from_game("".join(h), full)
                score += (mine > other) + .5*(mine == other)
            assert got == pytest.approx(score/len(runs), abs=1e-12)
    with pytest.raises(ValueError):
        P.win_chances(hole, ("2h", "7h", "9c"), [("2h", "3c")])


def play(deal, probe, bot_seat, script):
    """The bot's moves follow the script. Returns the probe's decisions."""
    game, seen, moves = game_with(deal), [], iter(script)
    probe.start(0)
    while not game.over:
        s = game.snapshot(game.actor)
        if s.seat == bot_seat:
            token = next(moves)
            if token == "passive":
                token = "check" if s.bounds.can_check else "call"
        else:
            d = probe.decision(s)
            seen.append(d)
            token = d["best"]
        game.apply(token)
    return seen


def swapped(deal, seat, cards):
    """The same deal with other hidden cards for one seat."""
    deck = list(deal.deck)
    for i, card in zip((2*seat, 2*seat+1), cards):
        j = deck.index(card)
        deck[i], deck[j] = deck[j], deck[i]
    return Deal(deal.deal_key, tuple(deck))


def test_probe_never_uses_the_bots_cards():
    gpu()
    deal = make_deal(11, 3)
    free = [c for c in CANONICAL_DECK if c not in deal.deck[:9]]
    other = swapped(deal, 0, free[:2])
    assert other.hole[0] != deal.hole[0] and other.hole[1] == deal.hole[1] and other.deck[4:9] == deal.deck[4:9]
    script = ["passive"]*8
    bot = Recorder(Fake())
    first = play(deal, P.Probe(bot), 0, script)
    second = play(other, P.Probe(bot), 0, script)
    assert bot.cards and set(bot.cards) == {()} and bot.draws == 0
    assert [d["best"] for d in first] == [d["best"] for d in second] and len(first) >= 2
    for a, b in zip(first, second):
        assert np.array_equal(a["weights"], b["weights"]) and a["values"] == b["values"]


def test_weights_follow_every_bot_move_and_need_no_memory():
    gpu()
    game = game_with(make_deal(21, 0))
    states = {}
    # The probe is the button and limps. The bot raises, checks, calls a bet and checks.
    for token in ("call", "raise:250", "call", "check", "bet:250", "call", "check"):
        states[len(game.history)] = game.snapshot(game.actor)
        game.apply(token)
    s = game.snapshot(game.actor)
    assert s.seat == 1 and s.street == 2
    d = P.Probe(Fake()).decision(s)
    assert set(d) == {"holes", "weights", "wp", "values", "best"}
    expected = np.ones(len(d["holes"]))
    for i, item in enumerate(s.history):
        if item.seat == 1:
            continue
        for j, h in enumerate(d["holes"]):
            row = Fake().mixes(states[i] if i in states else None, [h])[0]
            expected[j] *= row[item.token]
    assert d["weights"]/d["weights"].sum() == pytest.approx(expected/expected.sum(), abs=1e-12)
    assert len(d["holes"]) == 46*45/2 and len(d["wp"]) == len(d["holes"])
    assert not set(s.board) & {c for h in d["holes"] for c in h}
    # A probe that saw the earlier states gives the same answer as a new one.
    used = P.Probe(Fake())
    for earlier in states.values():
        if earlier.seat == 1:
            used.decision(earlier)
    assert used.decision(s)["values"] == d["values"]
    top = max(d["values"].values())
    assert d["values"][d["best"]] >= top - 1e-6*s.pot
    with pytest.raises(ValueError):
        P.Probe(Fake()).decision(replace(s, pot=s.pot+1))


def stacked(board):
    """A deal with this board, for one chosen river state."""
    rest = [c for c in CANONICAL_DECK if c not in board]
    return Deal("test:0", (*rest[:4], *board, *rest[4:47]))


def test_values_when_the_probe_faces_a_bet():
    gpu()
    game = game_with(make_deal(21, 0))
    for token in ("raise:250", "call"):                  # the probe is the button
        game.apply(token)
    bet = next(t for t in game.legal() if ":" in t)      # the made-up bot's first size
    game.apply(bet)
    s = game.snapshot(1)
    size = s.bets[0]
    d = P.Probe(Fake()).decision(s)
    w, wp = d["weights"]/d["weights"].sum(), d["wp"]
    assert d["values"]["call"] == pytest.approx(w @ wp*(s.pot+size) - size)
    assert d["values"]["fold"] == 0 and len(d["values"]) == 5
    for token, value in list(d["values"].items())[1:4]:
        total = int(token.split(":")[1])
        a, r = total - s.bets[1], total - s.bets[0]
        assert a == r + size
        later = replace(s, history=(*s.history, None))   # the made-up bot counts the moves
        f = np.array([chance(later, h)/2 for h in d["holes"]])
        assert value == pytest.approx(w @ (f*s.pot + (1-f)*(wp*(s.pot+a+r) - a)))


def test_range_app_never_folds_a_hand_that_cannot_lose():
    gpu()
    model()
    game = game_with(stacked(("As", "Ks", "Qs", "Js", "Ts")))     # everyone ties
    for token in ("raise:250", "call", "check", "check", "check", "check", "allin:19750"):
        game.apply(token)
    s = game.snapshot(game.actor)
    hands = [h for h in combinations(CANONICAL_DECK, 2) if not set(h) & set(s.board)][::40]
    tokens, matrix = P.RangeApp().range_mix(s, hands)
    assert not matrix[:, tokens.index("fold")].any()
    assert matrix.sum(1) == pytest.approx(1)


def test_range_app_equals_riverlab():
    gpu()
    model()
    bot = P.RangeApp()
    result = P.equality("app", bot, 250, seed=7, others=3)
    assert result["different"] == 0 and result["worst"] <= 1e-6
    assert {k[0] for k in result["counts"] if "|" in k} == set("0123")
    assert any("Strategy model" in k for k in result["counts"])
    # A small sample against riverlab.decide with nothing replaced (slow pokerkit comparisons).
    rng = random.Random(3)
    picked = {}
    for s in P.random_states(5):
        if len(s.legal) > 1:
            picked.setdefault((s.street, bool(s.bounds.call_add)), s)
        if len(picked) == 8:
            break
    for s in picked.values():
        draws = random.getstate()
        hole = rng.choice([h for h in combinations(CANONICAL_DECK, 2) if not set(h) & set(s.board)])
        first = bot.range_mix(s, [hole])
        again = bot.range_mix(s, [hole])
        assert first[0] == again[0] and np.array_equal(first[1], again[1])
        assert random.getstate() == draws
        mix = riverlab.decide(replace(s, hole_own=hole))[0]
        assert dict(zip(*[first[0], first[1][0]])) == pytest.approx(mix, abs=1e-6)
        own = riverlab.decide(s)[0]
        for u in (0, .37, .999):
            assert bot.act(s, u)[0] == riverlab.pick(own, u)


class Forgetful(Fake):
    """A planted fault: each question changes the later answers."""
    count = 0

    def mixes(self, s, holes):
        self.count += 1
        rows = super().mixes(s, holes)
        for row in rows:
            first, second = list(row)[:2]
            shift = row[first]*min(.5, self.count/100)
            row[first], row[second] = row[first]-shift, row[second]+shift
        return rows


def some_states(count):
    states = (s for s in P.random_states(9) if len(s.legal) > 1)
    return [next(states) for _ in range(count)]


def test_queries_do_not_change_the_bot():
    assert P.same_answers(Fake(), Fake(), some_states(20)) == 0
    assert P.same_answers(Forgetful(), Forgetful(), some_states(20)) == 20
    gpu()
    model()
    used, states = P.RangeApp(), some_states(60)
    assert {s.street for s in states} == {0, 1, 2, 3}
    assert P.same_answers(used, P.RangeApp(), states) == 0
    assert P.same_answers(Leaky(used, "overfold", .25), Leaky(P.RangeApp(), "overfold", .25), states) == 0


def test_scripts_play_legal_hands():
    for kind in ("overfold", "overcall"):
        for index in range(30):
            game = game_with(make_deal(31, index))
            script = leak_script(kind)
            while not game.over:
                s = game.snapshot(game.actor)
                game.apply(script.act(s, .5)[0])


def test_positions():
    if not (P.CFR_DATA/"adaptive/cfr").is_dir():
        pytest.skip("No saved hands in data/")
    for kind, street in P.STREET_OF.items():
        first, later = P.positions(kind, 5), P.positions(kind, 5, skip=5)
        assert first + later == P.positions(kind, 10)
        assert len({p["deal"] for p in first + later}) == 10
        for p in first:
            game = game_with(make_deal(*map(int, p["deal"].split(":"))))
            for token in p["prefix"]:
                if kind == "overfold" and game.actor != p["seat"] and game.street == 1:
                    assert not game.bounds().call_add
                game.apply(token)
            assert game.actor == p["seat"] and game.street == street and game.bounds().agg_min_to


def test_interval():
    r = P.interval([1]*20 + [3]*20)
    assert r["mean"] == 2 and r["low"] == pytest.approx(2 - 12.706, abs=.02)
    assert P.needed_positions(dict(mean=-1, sd=1)) is None
    assert P.needed_positions(dict(mean=1, sd=10)) > 20*1000


def test_right_moves_needs_the_whole_set(tmp_path, monkeypatch):
    gpu()
    monkeypatch.setattr(P, "RESULTS", tmp_path)

    class Small(Fake):
        def files(self):
            return []

    bot, chosen = Small(), []
    for index in range(4):
        game = game_with(make_deal(77, index))
        prefix = ["call", "raise:250", "call", "check"]      # the probe is the button
        for token in prefix:
            game.apply(token)
        s = game.snapshot(game.actor)
        got = {name: P.Probe(b).decision(s) for name, b in (("normal", bot), ("planted", Leaky(bot, "overfold", 1.)))}
        chosen.append(dict(id=str(index), deal=game.deal.deal_key, seat=s.seat, actions="/".join(prefix), differ=True,
                           **{n: [d["best"]] for n, d in got.items()},
                           **{f"{n}_values": d["values"] for n, d in got.items()}))
    def check(rows, **need):
        (tmp_path/"leak_positions_overfold.json").write_text(json.dumps(dict(positions=rows)))
        return P.right_moves("overfold", bot, **need)["passed"]
    assert check(chosen, count=4, differ=0)
    assert not check(chosen, count=5, differ=0) and not check(chosen, count=4, differ=5)
    chosen[0]["planted"] = ["fold"]
    assert not check(chosen, count=4, differ=0)
