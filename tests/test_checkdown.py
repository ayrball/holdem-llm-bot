"""Hand evaluator, equities and the check-down street solver against independent references."""
import random

import numpy as np
import pytest
from pokerkit import StandardHighHand

from engine.cards import CANONICAL_DECK, NUM_COMBOS, card_id, combo_index
from engine.evaluator import COMBOS, category, equity_matrix, equity_vs_range, strengths
from oracle.checkdown import CheckdownSolve
from oracle.later_streets import KNOTS, describe_hands
from oracle.pfs_client import DEFAULT_EXE, PfsClient, SolverError, Spot, prepare_range

FULL = np.ones(NUM_COMBOS)


def weights(*hands: str) -> np.ndarray:
    v = np.zeros(NUM_COMBOS)
    for h in hands:
        v[combo_index(card_id(h[:2]), card_id(h[2:]))] = 1.0
    return v


def test_strengths_agree_with_pokerkit():
    rng = random.Random(1)
    for _ in range(1500):
        c = rng.sample(CANONICAL_DECK, 9)
        ids = [card_id(x) for x in c]
        a, b = strengths(np.array([ids[4:]]), np.array([ids[:2], ids[2:4]]))[0]
        ka, kb = (StandardHighHand.from_game("".join(h), "".join(c[4:])) for h in (c[:2], c[2:4]))
        assert (a > b, a == b) == (ka > kb, ka == kb), c


def test_categories_and_clashes():
    board = np.array([[card_id(x) for x in ("Ks", "Kd", "7h", "4c", "2s")]])
    row = strengths(board)[0]
    cat = lambda h: category(row[combo_index(card_id(h[:2]), card_id(h[2:]))])
    assert [cat(h) for h in ("AhQd", "AhAd", "Kh3c", "7c7d", "KhKc")] == [1, 2, 3, 6, 7]
    assert row[combo_index(card_id("Ks"), card_id("Ah"))] == 0


def test_known_equities():
    ids = lambda *h: np.array([[card_id(x[:2]), card_id(x[2:])] for x in h])
    turn = equity_matrix([card_id(x) for x in ("Ks", "9h", "4c", "2s")], ids("AsQs"), ids("KhKd"))
    assert turn[0, 0] == pytest.approx(7 / 44)     # nine spades, minus the two that pair the board (9s, 4s)
    river = equity_matrix([card_id(x) for x in ("As", "Ks", "Qs", "Js", "Ts")], ids("2c2d", "2cAh"), ids("3c3d", "AhAd"))
    assert river.tolist() == [[0.5, 0.5], [0.5, 0.0]]                                           # board plays; Ah clashes
    v = equity_vs_range((card_id("As"), card_id("Ah")), [], FULL)
    assert v == pytest.approx(0.852, abs=0.02)


def test_pot_bet_toy_game_matches_theory():
    """Pot-sized all-in, nuts or air against a bluff-catcher: bluff half as often as value, call half the time."""
    oop = weights("7c7d", "7c7s", "7d7s", "JcTc", "JdTd", "JhTh", "JsTs")
    spot = Spot("KsKd7h4c2s", 100, 75, oop, weights("QcQd", "QcQh", "QcQs", "QdQh", "QdQs", "QhQs"))
    s = CheckdownSolve(spot, iterations=2000, target_pct=0.02)                                     # stack = the 75% bet
    root = s.node()
    bet = root.actions.index("allin:75")
    assert root.hand(("7c", "7d")).freqs[bet] > 0.98
    air = sum(root.hand(("J" + x, "T" + x)).freqs[bet] for x in "cdhs")
    assert air == pytest.approx(3 * 75 / 175, abs=0.1)                                             # b / (P + b) per value combo
    f = s.node(["allin:75"])
    assert f.hand(("Qc", "Qd")).evs[0] == 0.0
    calls = np.mean([f.hand(("Q" + a, "Q" + b)).freqs[1] for a, b in ("cd", "ch", "cs", "dh", "ds", "hs")])
    assert calls == pytest.approx(100 / 175, abs=0.05)                                             # P / (P + b)


def test_flop_values_are_consistent():
    r = prepare_range(FULL, "Ks9h4c")
    s = CheckdownSolve(Spot("Ks9h4c", 500, 19_750, r, r), target_pct=1.0, later=False)
    assert s.status == "converged" and s.node().actions == ("check", "bet:165", "bet:375")
    assert s.node().average(0, "ev") + s.node().average(1, "ev") == pytest.approx(500, abs=0.5)
    n = s.node(["check", "bet:375"])
    assert n.player == 0 and n.actions == ("fold", "call", "raise:938")
    row = np.array(n._d["strategy"])
    assert row.sum(0) == pytest.approx(1, abs=1e-4)
    best, worst = n.hand(("Kh", "Kd")), n.hand(("3d", "2h"))
    assert best.freqs[0] < 0.01 and worst.freqs[0] > 0.5 and best.evs[1] > worst.evs[1]


def test_later_streets_move_chips_but_make_none():
    r = prepare_range(FULL, "Ks9h4c")
    s = CheckdownSolve(Spot("Ks9h4c", 500, 19_750, r, r), target_pct=1.0)
    assert s.status == "converged" and s.node().actions == ("check",)                       # the big blind never bets first
    assert s.node().average(0, "ev") + s.node().average(1, "ev") == pytest.approx(500, abs=0.5)
    plain = CheckdownSolve(Spot("Ks9h4c", 500, 19_750, r, r), target_pct=1.0, later=False)
    gain = {h: s.node(["check"]).hand(h).evs[0] - plain.node(["check"]).hand(h).evs[0] for h in (("9d", "9c"), ("7d", "7h"), ("3d", "2h"))}
    assert gain["9d", "9c"] > gain["3d", "2h"] > gain["7d", "7h"]      # a set gets paid later, air can bluff, a middling hand can do neither


def test_later_streets_are_left_out_after_the_flop_and_when_all_in():
    river = CheckdownSolve(Spot("Ks9h4c2d3s", 500, 19_750, FULL, FULL), iterations=20)
    assert not river.later and "bet:375" in river.node().actions
    r = prepare_range(FULL, "Ks9h4c")
    s = CheckdownSolve(Spot("Ks9h4c", 500, 400, r, r), iterations=20)
    assert s.later and all(s.ends[j].bets[0] < 400 for j in s.later)


def test_hand_descriptions():
    d = describe_hands("Ks9h4c")
    row = lambda h: d[combo_index(card_id(h[:2]), card_id(h[2:]))]
    k = len(KNOTS)
    assert d[:, :k].sum(1) == pytest.approx((d.any(1)) * 1.0, abs=1e-5) and not row("KsAh").any()
    assert row("KhKd")[:k] @ KNOTS > row("AhKd")[:k] @ KNOTS > row("3d2h")[:k] @ KNOTS
    assert row("QhJh")[k:].sum() > row("AhKd")[k:].sum()                                   # a draw still moves, a pair less
    suits = str.maketrans("shdc", "hdcs")
    assert describe_hands("Ks9h4c".translate(suits))[combo_index(card_id("Qd"), card_id("Jd"))] == pytest.approx(row("QhJh"), abs=1e-5)


def test_forced_line_and_errors():
    r = prepare_range(FULL, "Ks9h4c")
    led = CheckdownSolve(Spot("Ks9h4c", 500, 19_750, r, r, forced_line=("bet:300",)), iterations=20)
    assert led.node().actions == ("bet:300",) and led.node(["bet:300"]).actions == ("fold", "call", "raise:750")
    s = CheckdownSolve(Spot("Ks9h4c", 500, 19_750, r, r, forced_line=("check", "bet:250")), iterations=50)
    assert s.node().actions == ("check",) and s.node(["check"]).actions == ("bet:250",)
    assert s.node(["check", "bet:250"]).actions == ("fold", "call", "raise:625")
    with pytest.raises(SolverError, match="E_NOT_IN_TREE"):
        s.node(["bet:165"])
    with pytest.raises(SolverError, match="E_BAD_LINE"):
        CheckdownSolve(Spot("Ks9h4c", 500, 19_750, r, r, forced_line=("call",)))
    with pytest.raises(SolverError, match="E_BAD_SPOT"):
        CheckdownSolve(Spot("Ks9h4c", 500, 19_750, weights("Ks2c"), r))


@pytest.mark.skipif(not DEFAULT_EXE.exists(), reason="oracle/pfs-cli is not built")
def test_agrees_with_the_rust_solver_on_the_same_flop_game():
    """Same tree (flop bets only) in both solvers: same value of the game."""
    rng = np.random.default_rng(3)
    a, b = (prepare_range((rng.random(NUM_COMBOS) < 0.15) * 1.0, "Jc9c5c") for _ in range(2))
    mine = CheckdownSolve(Spot("Jc9c5c", 500, 2_000, a, b), iterations=1000, target_pct=0.1, later=False)
    none = {"bet": "", "raise": ""}
    with PfsClient() as c:
        x = c.call("solve", board="Jc9c5c", starting_pot=500, effective_stack=2_000, oop_range=a.tolist(), ip_range=b.tolist(),
                   flop={"bet": "33%, 75%", "raise": "2.5x"}, turn=none, river=none, add_allin_threshold=0.0,
                   target_exploitability_pct=0.2, time_limit_ms=15_000)
        theirs = c.call("node", handle=x["handle"], history=[])
    from oracle.pfs_client import NodeView
    v = NodeView(theirs)
    assert v.average(0, "equity") == pytest.approx(mine.node().average(0, "equity"), abs=1e-4)
    assert v.average(0, "ev") == pytest.approx(mine.node().average(0, "ev"), abs=3.0)             # 0.6% of the pot
