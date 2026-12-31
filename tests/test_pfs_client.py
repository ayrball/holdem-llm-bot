"""Turn/river solver client against the real worker. Skipped when oracle/pfs-cli has not been built."""
import json
import random
from pathlib import Path

import numpy as np
import pytest

from engine.cards import NUM_COMBOS, card_id, combo_index, parse_cards
from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from oracle.pfs_client import (DEFAULT_EXE, HERO_FLOOR, PfsClient, Sizes, SolverError, Spot, decide, draw_action,
                               prepare_range, street_spot)

needs_solver = pytest.mark.skipif(not DEFAULT_EXE.exists(), reason="oracle/pfs-cli is not built")
FULL = np.ones(NUM_COMBOS)

# River toy game. OOP holds the nuts (77, 3 combos) or air (JTs, 4 combos); IP always holds a bluff-catcher (QQ).
TOY = Spot("KsKd7h4c2s", pot=100, stack=100, oop_range="77,JTs", ip_range="QQ",
           sizes=Sizes(river_bet="100%", river_raise="a"))


@pytest.fixture(scope="module")
def solver():
    with PfsClient() as c:
        yield c


def turn_hand(seed=42, index=0) -> Hand:
    """Raise, call; check, 75% bet, call: seat 0 to act on the turn with 1,250 in the pot."""
    h = Hand(make_deal(seed, index), 20_000, V1G)
    for tok in ("raise:250", "call", "check", "bet:375", "call"):
        h.apply(tok)
    return h


# ---------------------------------------------------------------- pure Python
def test_draw_action():
    assert draw_action((0.5, 0.5, 0.0), 0.9999999) == 1
    assert draw_action((0.25, 0.75), 0.25) == 1 and draw_action((0.25, 0.75), 0.2499) == 0
    assert draw_action((0.0, 1.0), 0.0) == 1                       # never an action with frequency 0
    assert draw_action((0.3, 0.3, 0.0), 0.999999999999) == 1       # rounding dust


def test_prepare_range():
    hero = ("Ah", "Qd")
    v = FULL * 0.5
    v[combo_index(card_id("Ah"), card_id("Qd"))] = 0.0
    out = prepare_range(v, "Ks9h4cTs", hero)
    assert out.max() == 1.0 and out[combo_index(card_id("Ah"), card_id("Qd"))] == HERO_FLOOR
    assert out[combo_index(card_id("Ks"), card_id("2c"))] == 0.0
    assert (out > 0).sum() == 48 * 47 // 2 and v.max() == 0.5      # input untouched
    with pytest.raises(ValueError):
        prepare_range(FULL[:-1], "Ks9h4cTs")


def test_street_spot_uses_start_of_street():
    h = turn_hand()
    h.apply("bet:825")
    spot, line = street_spot(h.snapshot(1), FULL, FULL)
    assert (spot.pot, spot.stack, line) == (1250, 19_375, ("bet:825",))


# ---------------------------------------------------------------- known answers
@needs_solver
def test_reference_spot(solver):
    """The solver README example, as measured on the original machine (avg equity 0.5306, EV 91.9)."""
    s = Sizes("60%, e, a", "2.5x", "60%, e, a", "2.5x")
    oop = "66+,A8s+,A5s-A4s,AJo+,K9s+,KQo,QTs+,JTs,96s+,85s+,75s+,65s,54s"
    ip = "QQ-22,AQs-A2s,ATo+,K5s+,KJo+,Q8s+,J8s+,T7s+,96s+,86s+,75s+,64s+,53s+"
    with solver.solve(Spot("Td9d6hQc", 200, 900, oop, ip, s)) as solve:
        assert solve.status == "converged" and solve.exploitability_pct <= 0.5
        n = solve.node()
        assert n.actions == ("check", "bet:120", "bet:216", "allin:900")
        assert n.average(0, "equity") == pytest.approx(0.5306, abs=1e-3)
        assert n.average(0, "ev") == pytest.approx(91.9, abs=1.0)
        assert n.average(0, "ev") + n.average(1, "ev") == pytest.approx(200, abs=0.1)


@needs_solver
def test_pot_bet_toy_game_matches_theory(solver):
    """Pot-sized bet: bluff half as often as value (1.5 of 4 air combos), bluff-catcher calls half the time."""
    with solver.solve(TOY, target_pct=0.02) as solve:
        root = solve.node()
        bet = root.actions.index("allin:100")
        assert root.hand(("7s", "7c")).freqs[bet] > 0.98
        air = [root.hand(("J" + s, "T" + s)).freqs[bet] for s in "cdhs"]
        assert sum(air) == pytest.approx(1.5, abs=0.1)
        facing = solve.node(["allin:100"])
        qq = [facing.hand(("Q" + a, "Q" + b)).freqs[facing.actions.index("call")] for a, b in ("cd", "ch", "cs", "dh", "ds", "hs")]
        assert np.mean(qq) == pytest.approx(0.5, abs=0.04)
        assert root.hand(("7s", "7c")).evs[bet] == pytest.approx(150, abs=4)   # pot + bet x 50% calls
        assert facing.range(0).sum() == pytest.approx(4.5, abs=0.15)           # range carried through the bet


@needs_solver
def test_forced_off_menu_bet_matches_hand_calculation(solver):
    """Everyone bets 60 into 100. QQ beats 4 of 7 combos: call EV = 4/7 x 160 - 3/7 x 60 = 65.71, fold = 0."""
    with solver.solve(Spot(**{**TOY.__dict__, "forced_line": ("bet:60",)}), target_pct=0.02) as solve:
        assert solve.node().actions == ("bet:60",)
        v = solve.node(["bet:60"]).hand(("Qc", "Qd"))
        call = v.actions.index("call")
        assert v.freqs[call] > 0.98
        assert v.evs[call] == pytest.approx(4 / 7 * 160 - 3 / 7 * 60, abs=0.5)
        assert v.evs[v.actions.index("fold")] == 0.0
        assert v.equity == pytest.approx(4 / 7, abs=1e-4)


@needs_solver
def test_turn_to_river_walk_and_range_carry(solver):
    spot = Spot("Ks9h4cTs", 1250, 19_375, FULL, FULL)
    spot = Spot(**{**spot.__dict__, "oop_range": prepare_range(FULL, spot.board), "ip_range": prepare_range(FULL, spot.board)})
    with solver.solve(spot, target_pct=2.0) as solve:
        assert solve.node().actions == ("check", "bet:825")
        assert solve.node(["check", "bet:825"]).actions == ("fold", "call", "raise:2063")
        assert solve.node(["bet:825", "call"]).kind == "chance"
        river = solve.node(["bet:825", "call", "deal:2d"])
        assert (river.pot, river.player, river.kind) == (2900, 0, "action")
        assert set(parse_cards(river.board)) == set(parse_cards("Ks9h4cTs2d"))   # the solver sorts the flop
        for seat in (0, 1):
            r = river.range(seat)
            assert 0 < r.sum() < 48 * 47 / 2 and r.max() <= 1.0
            assert r[combo_index(card_id("2d"), card_id("Ah"))] == 0.0
        assert solve.node(["bet:825", "call", "deal:2h"]).board.endswith("2h")
        with pytest.raises(SolverError, match="E_NOT_IN_TREE"):
            solve.node(["bet:825", "call", "deal:Ks"])
        with pytest.raises(SolverError, match="E_NOT_IN_TREE"):
            solve.node(["bet:500"])


# ---------------------------------------------------------------- decisions through the engine
@needs_solver
def test_decide_on_and_off_menu(solver):
    h = turn_hand()
    d = decide(solver, h.snapshot(0), FULL, FULL, target_pct=2.0)
    assert not d.forced and d.token in d.view.actions and d.view.evs is not None
    h.apply("bet:500")                                             # 40% pot: not on the menu
    d = decide(solver, h.snapshot(1), FULL, FULL, target_pct=2.0)
    assert d.forced and d.view.actions[:2] == ("fold", "call")
    assert d.view.evs[0] == 0.0 and 0 < d.view.equity < 1
    h.apply(d.token)


@needs_solver
def test_line_the_solver_never_takes_is_forced(solver):
    """A pure bluff-catcher never leads into nuts-or-air, so its range vanishes after a lead; decide() must force it."""
    h = Hand(make_deal(42, 0), 20_000, V1G)
    for tok in ("raise:250", "call", "check", "check", "check", "check"):
        h.apply(tok)
    assert h.street == 3
    assert h.board == ("3d", "8c", "5h", "7h", "9h")
    nuts, air = ("Jh", "Th"), ("2c", "2s")
    ip = np.zeros(NUM_COMBOS)
    for a, b in (nuts, air):
        ip[combo_index(card_id(a), card_id(b))] = 1.0
    oop = np.zeros(NUM_COMBOS)
    oop[combo_index(card_id("Ad"), card_id("Ac"))] = 1.0
    h.apply("bet:500")
    d = decide(solver, h.snapshot(1), oop, ip, target_pct=0.1)
    assert d.forced and sum(d.view.freqs) == pytest.approx(1.0, abs=1e-3)


@needs_solver
@pytest.mark.parametrize("seed", range(3))
def test_random_hands_stay_legal(solver, seed):
    """Solver vs a player who bets random sizes: every solver token must be legal and chips must balance."""
    rng = random.Random(seed)
    decisions = forced = 0
    for i in range(12):
        h = Hand(make_deal(500 + seed, i), 20_000, V1G)
        for tok in ("raise:250", "call", "check", "check"):
            h.apply(tok)
        if i % 4:                                                  # mostly rivers: full-range turns are slower
            h.apply("check"); h.apply("check")
        bot = i % 2
        while not h.over:
            if h.actor == bot:
                d = decide(solver, h.snapshot(bot), FULL, FULL, target_pct=3.0, time_limit_s=5.0)
                decisions += 1
                forced += d.forced
                h.apply(d.token)
            else:
                b = h.bounds()
                if b.agg_min_to is not None and rng.random() < 0.5:
                    to = rng.choice([b.agg_min_to, b.agg_max_to, rng.randint(b.agg_min_to, min(b.agg_max_to, 6 * b.agg_min_to))])
                    h.apply(f"{'raise' if h._facing() else 'bet'}:{to}")
                else:
                    h.apply("check" if b.can_check else "call")
        assert sum(h.payoffs()) == 0
    assert decisions >= 12 and forced > 0


@needs_solver
def test_preflop_lab_ranges_load(solver):
    """The exported preflop ranges feed the solver directly."""
    d = json.loads((Path(__file__).parents[1] / "oracle" / "preflop" / "hu200bb_tree.json").read_text(encoding="utf-8"))
    exports = [e for e in d["flop_exports"].values() if not e.get("error") and e["eff_stack_bb"] > 0]  # all-in lines have no betting
    assert len(exports) >= 2
    for e in exports:
        pot, stack = round(e["pot_bb"] * 100), round(e["eff_stack_bb"] * 100)
        with solver.solve(Spot("Ks7h2d5cJd", pot, stack, e["range_oop"], e["range_ip"])) as s:
            assert s.status == "converged"


# ---------------------------------------------------------------- failures
@needs_solver
def test_errors_do_not_kill_the_worker(solver):
    solver.call("ping")
    gen = solver.generation
    with pytest.raises(SolverError, match="E_FLOP"):
        solver.solve(Spot("Ks7h2d", 500, 19_750, "AA", "KK"))
    with pytest.raises(SolverError, match="E_BAD_SPOT"):
        solver.solve(Spot("AsAhAdAcKs", 500, 19_750, "AA", "KK"))
    with pytest.raises(SolverError, match="E_BAD_LINE"):
        solver.solve(Spot(**{**TOY.__dict__, "forced_line": ("call",)}))
    with solver.solve(TOY) as s, pytest.raises(SolverError, match="E_HERO_NOT_IN_RANGE"):
        s.node().hand(("Ah", "Ad"))
    assert solver.generation == gen


@needs_solver
def test_time_limit_is_reported(solver):
    with solver.solve(Spot("Ks9h4cTs", 1250, 19_375, prepare_range(FULL, "Ks9h4cTs"), prepare_range(FULL, "Ks9h4cTs")),
                      target_pct=0.0001, time_limit_s=0.5) as s:
        assert s.status == "time_limit" and s.exploitability_pct > 0.0001 and s.solve_ms < 5000


@needs_solver
def test_recovers_from_crash_and_hang():
    with PfsClient() as c:
        old = c.solve(TOY)
        c._proc.kill()
        c._proc.wait()
        with pytest.raises(SolverError, match="E_NO_HANDLE"):
            old.node()
        assert c.solve(TOY).node().player == 0                     # restarted by itself
        with pytest.raises(SolverError, match="E_TIMEOUT"):
            c.call("solve", timeout_s=0.2, board="Ks9h4cTs", starting_pot=1250, effective_stack=19_375,
                   oop_range=[1.0] * NUM_COMBOS, ip_range=[1.0] * NUM_COMBOS,
                   turn={"bet": "66%", "raise": "2.5x"}, river={"bet": "50%, 100%", "raise": "2.5x"},
                   target_exploitability_pct=0.0, time_limit_ms=20_000)
        assert c.solve(TOY).node().player == 0
