"""The six exam styles and their checks. The styles never meet a bot of Riverlab here."""
import ast
import json
import random
import subprocess
import sys
import time

import pytest

from engine.deal import CANONICAL_DECK, Deal, make_deal
from engine.hand import Hand, V1G
from strength import core, habits
import styles  # strength/habits.py puts the players folder on the import path

DATA = core.ROOT/"data/candidates"


def people(seed=1):
    out = [getattr(styles, name)() for name in habits.EXAM]
    for person in out:
        person.start(seed, {})
    return out


def random_token(game, rng):
    b = game.bounds()
    options = ["check" if b.can_check else "call"]*4 + (["fold"] if b.can_fold else [])
    if b.agg_min_to is not None:
        to = rng.choice((b.agg_min_to, b.agg_max_to, min(b.agg_max_to, b.agg_min_to*2)))
        options += [core.wager(game.snapshot(game.actor), to)]*2
    return rng.choice(options)


def random_states(hands, seed=1):
    rng = random.Random(seed)
    for index in range(hands):
        game = Hand(make_deal(seed, index), core.STACK, V1G, action_key="test")
        while not game.over:
            yield game.snapshot(game.actor), rng.random()
            game.apply(random_token(game, rng))


def test_moves_are_legal_and_fast_in_random_states():
    group, count, start = people(), 0, time.perf_counter()
    for s, u in random_states(120):
        for person in group:
            kind, total, note = person.act(core.state(s), u)
            habits.move_token(s, kind, total)      # raises for an illegal move
            assert kind == "raise" or total is None
            assert isinstance(note, str) and note
            count += 1
    assert count > 2000
    assert (time.perf_counter()-start)/count < .01


def test_the_legality_test_can_fail():
    s = next(s for s, _ in random_states(5) if s.bounds.can_check)
    for kind, total in (("fold", None), ("raise", 1), ("raise", core.STACK+1), ("shout", None)):
        with pytest.raises(ValueError):
            habits.move_token(s, kind, total)


def best_hand_state(style, call):
    """The river with a royal flush in the style's hand."""
    bet = [dict(street=3, seat=0, kind="bet", to=call, add=call, pot_after=1000+call)] if call else []
    return dict(seat=1, hole=["As", "Ks"], board=["Qs", "Js", "Ts", "2d", "3c"], street=3, pot=1000+call,
                stacks=[19500-call, 19500], bets=[call, 0], can_fold=bool(call), can_check=not call, call=call,
                min_to=None if call == 19500 else max(100, 2*call), max_to=None if call == 19500 else 19500,
                menu=[], history=bet)


def test_no_style_folds_the_best_hand_on_the_river():
    for person in people():
        for call in (0, 100, 1000, 19500):
            for u in (0.0, .3, .7, .999):
                kind, total, _ = person.act(best_hand_state(person, call), u)
                assert kind != "fold"
                if call < 19500:
                    assert kind == "raise" and total > call


def test_reactions_to_an_all_in_before_the_flop():
    def facing(hole):
        deck = [c for c in CANONICAL_DECK if c not in hole]     # seat 0 gets the first two cards
        game = Hand(Deal("x", (*hole, *deck)), core.STACK, V1G, action_key="test")
        game.apply(f"allin:{core.STACK}")
        return core.state(game.snapshot(0))

    for person in people():
        for u in (.1, .5, .9):
            assert person.act(facing(["As", "Ad"]), u)[0] == "passive"
            assert person.act(facing(["7s", "2d"]), u)[0] == "fold"


def test_same_seed_and_state_give_the_same_move():
    states = list(random_states(15, seed=3))
    for first, second in zip(people(7), people(7)):
        assert first.p == second.p
        assert [first.act(core.state(s), u) for s, u in states] == [second.act(core.state(s), u) for s, u in states]
    for one, other in zip(people(7), people(8)):
        assert one.p != other.p


def test_a_new_history_forgets_everything():
    used, fresh = styles.Counter(), styles.Counter()
    used.start(1, {})
    fresh.start(1, {})
    folds = [dict(street=0, seat=1, kind="raise", to=250, add=200, pot_after=350),
             dict(street=0, seat=0, kind="fold", to=0, add=0, pot_after=350)]
    for number in range(1, 61):
        used.finish(1, number, folds)
    assert used.habit("fold", 0) > .2 and fresh.habit("fold", 0) == 0
    used.start(1, {})
    assert used.hands == 0 and used.seen == {} and used.habit("fold", 0) == 0


def test_the_counter_puncher_waits_20_hands():
    person = styles.Counter()
    person.start(1, {})
    calls = [dict(street=1, seat=1, kind="bet", to=300, add=300, pot_after=800),
             dict(street=1, seat=0, kind="call", to=300, add=300, pot_after=1100)]
    for number in range(1, 20):
        person.finish(1, number, calls)
    assert person.habit("fold", 1) == 0
    for number in range(20, 80):
        person.finish(1, number, calls)
    assert person.habit("fold", 1) < -.2


def test_a_style_process_cannot_load_riverlab_or_numpy():
    code = ("import sys; sys.path.insert(0, '.'); import styles\n"
            "for name in ('riverlab', 'numpy', 'engine', 'strength'):\n"
            "    try:\n        __import__(name)\n    except ImportError:\n        continue\n"
            "    raise SystemExit(name)\n")
    done = subprocess.run([sys.executable, "-S", "-E", "-B", "-c", code], cwd=core.PLAYERS,
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    tree = ast.parse((core.PLAYERS/"styles.py").read_text())
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names <= {"functools", "hashlib", "random", "cards"}


# ------------------------------------------------------------------ the measurement
def row(line, seat, deal="5:0", hand=0):
    return dict(deal=deal, seat=seat, actions=line, hand=hand)


def test_habit_counts_of_known_hands():
    # The button raises, is called, bets 375 into 500 (in the menu) and wins.
    line = "raise:250/call/check/bet:375/fold"
    button, blind = habits.measure([row(line, 1)]), habits.measure([row(line, 0)])
    assert button["played"] == [1, 1] and button["limps"] == [0, 1]
    assert button["bets"] == [1, 1] and button["outside"] == [0, 1] and button["overbets"] == [0, 1]
    assert blind["bets"] == [0, 1] and blind["folds"] == [1, 1] and blind["check_raise"] == [0, 1]
    # Planted faults: each changed move changes its own count.
    odd = habits.measure([row("raise:250/call/check/bet:137/fold", 1)])
    assert odd["outside"] == [1, 1]
    big = habits.measure([row("raise:250/call/check/bet:1500/fold", 1)])
    assert big["overbets"] == [1, 1]
    raised = habits.measure([row("call/check/check/bet:150/raise:600/fold", 0)])
    assert raised["check_raise"] == [1, 1] and raised["raises"] == [1, 1] and raised["folds"] == [0, 1]
    limp = habits.measure([row("call/check/check/check/check/check/check/check", 1)])
    assert limp["limps"] == [1, 1] and limp["played"] == [1, 1] and limp["bets"] == [0, 3]
    walk = habits.measure([row("fold", 0)])
    assert walk["played"] == [0, 0] and walk["played_all"] == [0, 1]
    assert habits.measure([row(line, 1, hand=49)], late=True)["bets"] == [0, 0]


def test_weak_and_strong_hands():
    board = ("Qs", "Js", "2d")
    assert habits.hand_kind(("3c", "4h"), board) == (True, False)
    assert habits.hand_kind(("Qd", "Qh"), board) == (False, True)
    assert habits.hand_kind(("3s", "4s"), board) == (False, False)      # a flush draw is not weak
    assert habits.hand_kind(("Kc", "Th"), board) == (False, False)      # open-ended straight draw
    assert habits.hand_kind(("Kc", "9h"), board) == (True, False)       # one card short of nothing


def test_a_rate_outside_its_target_or_from_few_cases_fails():
    good = dict(played=[25, 100], folds=[65, 100], bets=[20, 100], check_raise=[0, 100], weak_bets=[1, 100])
    assert all(r["ok"] for r in habits.judge_habits("Rock", good).values())
    for habit, wrong in (("played", [40, 100]), ("folds", [20, 100]), ("weak_bets", [5, 100]),
                         ("check_raise", [6, 100]), ("bets", [2, 9]), ("bets", [0, 0])):
        assert not habits.judge_habits("Rock", {**good, habit: wrong})[habit]["ok"]
    counter = dict(played=[60, 100], check_raise=[10, 100], folder=[20, 40], caller=[10, 40])
    assert habits.judge_habits("Counter", counter)["bluff_ratio"]["ok"]
    assert not habits.judge_habits("Counter", {**counter, "caller": [11, 40]})["bluff_ratio"]["ok"]
    assert not habits.judge_habits("Counter", {**counter, "folder": [0, 40], "caller": [0, 40]})["bluff_ratio"]["ok"]


def test_the_difference_measure():
    one = [[1, 0, 0, 0, 0], [0, 1, 0, 0, 0]]
    other = [[0, 1, 0, 0, 0], [1, 0, 0, 0, 0]]
    assert habits.apart(one, one) == (0, 0)
    assert habits.apart(one, other) == (1, 0)     # opposite answers, the same overall rates


@pytest.mark.skipif(not (DATA/"deep01/adaptive/cfr").exists(), reason="no saved matches")
def test_saved_positions():
    spots = habits.positions(total=80, blocks=2)
    assert len(spots) == 80
    assert [sum(s.street == street for s in spots) for street in range(4)] == [20]*4
    assert 30 <= sum(s.bounds.call_add > 0 for s in spots) <= 50
    again = habits.positions(total=80, blocks=2)
    assert [(s.hole_own, s.board, s.pot) for s in spots] == [(s.hole_own, s.board, s.pot) for s in again]


@pytest.mark.skipif(not (DATA/"limp01/boards.json").exists(), reason="no data folder")
def test_saved_blocks_hold_no_chips(tmp_path):
    rows = habits.block_rows(habits.Caller(), "Rock", "styles-test", 0, tmp_path)
    assert len(rows) == 200 and set(rows[0]) == {"hand", "deal", "seat", "actions"}
    assert [r["hand"] for r in rows[98:102]] == [98, 99, 0, 1]
    assert json.loads((tmp_path/"Rock-caller-000.json").read_text()) == rows


def test_freeze_needs_passing_results_for_this_code(tmp_path):
    target = tmp_path/"styles.sha256"
    good = dict(check=dict(hashes=habits.hashes(), run=habits.RUN, blocks=habits.BLOCKS, passed=True),
                difference=dict(hashes=habits.hashes(), positions=habits.POSITIONS, complete=True, passed=True))

    def save(results):
        for name, value in results.items():
            (tmp_path/f"{name}.json").write_text(json.dumps(value))

    assert not habits.verify(target)
    with pytest.raises(SystemExit):
        habits.freeze(tmp_path, target)            # nothing saved
    for name, change in (("check", dict(passed=False)), ("check", dict(blocks=3)), ("check", dict(run="tune")),
                         ("difference", dict(complete=False)), ("difference", dict(positions=200)),
                         ("difference", dict(hashes={"styles.py": "0", "cards.py": "0"}))):
        save({**good, name: {**good[name], **change}})
        with pytest.raises(SystemExit):
            habits.freeze(tmp_path, target)
    assert not target.exists()
    save(good)
    habits.freeze(tmp_path, target)
    assert habits.verify(target)
    target.write_text(target.read_text().replace(habits.hashes()["styles.py"], "0"*64))
    assert not habits.verify(target)


def test_a_cheap_all_in_is_called_with_a_good_hand():
    """2,000 to call into a pot of 36,000, with a pair of kings on the river."""
    call = 2000
    shove = dict(street=3, seat=0, kind="allin", to=call, add=call, pot_after=36000)
    spot = dict(seat=1, hole=["Ks", "9d"], board=["Kh", "Qc", "7s", "2d", "3c"], street=3, pot=36000,
                stacks=[0, call], bets=[call, 0], can_fold=True, can_check=False, call=call,
                min_to=None, max_to=None, menu=[], history=[shove])
    for person in people():
        for u in (0.0, .4, .8):
            assert person.act(spot, u)[0] == "passive", type(person).__name__
    weak = dict(spot, hole=["4s", "5d"])
    for person in people():
        assert person.act(weak, .5)[0] == "fold", type(person).__name__


def test_the_counter_puncher_stays_legal_after_it_has_adapted():
    folds = [dict(street=1, seat=1, kind="bet", to=300, add=300, pot_after=800),
             dict(street=1, seat=0, kind="fold", to=0, add=0, pot_after=800)]
    calls = [folds[0], dict(street=1, seat=0, kind="call", to=300, add=300, pot_after=1100)]
    for history in (folds, calls):
        person = styles.Counter()
        person.start(1, {})
        for number in range(1, 61):
            person.finish(1, number, history)
        for s, u in random_states(40, seed=9):
            kind, total, _ = person.act(core.state(s), u)
            habits.move_token(s, kind, total)
