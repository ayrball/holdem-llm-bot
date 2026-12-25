"""PokerKit wrapper: seats, legality, menu tokens, chip conservation, snapshots."""
import random

import pytest

from engine.deal import make_deal
from engine.hand import Hand, IllegalAction
from engine.menus import V1G

STACK = 20_000


def new_hand(seed=42, index=0):
    return Hand(make_deal(seed, index), STACK, V1G, hand_id=f"t-{seed}-{index}")


def test_seats_and_blinds():
    h = new_hand()
    assert tuple(h.state.bets) == (100, 50)          # seat 0 = big blind
    assert h.actor == 1                              # button / small blind acts first preflop
    assert h.snapshot(0).hole_own == ("3s", "Jc") and h.snapshot(1).hole_own == ("7s", "As")
    assert h.legal() == ["fold", "call", "raise:250", "allin:20000"]


def test_preflop_menu_levels_and_flop_tree():
    h = new_hand()
    h.apply("raise:250")
    assert h.legal() == ["fold", "call", "raise:875", "allin:20000"]
    h.apply("call")
    assert h.street == 1 and h.board == ("3d", "8c", "5h")
    assert h.actor == 0                              # big blind acts first postflop
    assert h.legal() == ["check", "bet:375"]         # v1g: OOP flop 75% only, no fold at a free check
    with pytest.raises(IllegalAction):
        h.apply("fold")
    h.apply("check")
    assert h.legal() == ["check", "bet:165", "bet:375"]  # IP flop 33/75%
    item = h.apply("bet:375")
    assert item.tree_token == "bet:375" and item.add == 375
    assert h.legal() == ["fold", "call", "raise:938"]    # 2.5x = 937.5 -> 938 chips; max_raises 1
    h.apply("call")
    assert h.street == 2 and h.state.total_pot_amount == 1250
    assert h.legal() == ["check"]                    # no donk sizes in v1g: OOP cannot lead into the flop bettor


def test_off_tree_bet_is_recorded_and_leaves_tree():
    h = new_hand()
    h.apply("raise:250"); h.apply("call")
    item = h.apply("bet:300")                         # not a v1g size
    assert item.tree_token is None and h.off_tree
    assert h.legal()[:2] == ["fold", "call"]


def test_canon_prefix_and_draw():
    h = new_hand()
    assert h.rng_u() == 0.7683582699655918
    h.apply("raise:250")
    assert h.canon_prefix() == "raise:250" and h.rng_u() == 0.5525652107581241


def test_snapshot_hides_opponent_cards():
    for i in range(200):
        h = new_hand(7, i)
        opp = "".join(h.snapshot(1).hole_own)
        assert opp[:2] not in repr(h.snapshot(0)) and opp[2:] not in repr(h.snapshot(0))


@pytest.mark.parametrize("seed", range(5))
def test_random_play_conserves_chips(seed):
    rng = random.Random(seed)
    for i in range(200):
        h = new_hand(1000 + seed, i)
        steps = 0
        while not h.over:
            legal = h.legal()
            tok = rng.choice(legal)
            if rng.random() < 0.15 and h.bounds().agg_min_to is not None:  # sometimes an off-menu size
                b = h.bounds()
                tok = f"{'raise' if h.street == 0 or h._facing() else 'bet'}:{rng.randint(b.agg_min_to, b.agg_max_to)}"
            h.apply(tok)
            steps += 1
            assert steps < 100
        assert sum(h.payoffs()) == 0
        assert sum(h.state.stacks) == 2 * STACK
