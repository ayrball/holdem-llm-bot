"""PokerKit wrapper: seats, legality, menu tokens, chip conservation, snapshots."""
import random
from dataclasses import asdict

import pytest

from engine.deal import Deal, make_deal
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
    h = Hand(make_deal(42, 0), STACK, V1G, action_key="replay")
    other = Hand(make_deal(17, 5), STACK, V1G, action_key="replay")
    first = h.rng_u()
    assert first == other.rng_u()
    assert new_hand().action_key != new_hand().action_key
    for hand in (h, other):
        hand.apply("raise:250")
    assert h.canon_prefix() == "raise:250"
    assert first != h.rng_u() == other.rng_u()


@pytest.mark.parametrize("seat", [0, 1])
def test_snapshot_only_depends_on_visible_information(seat):
    h = new_hand()
    deck = list(h.deal.deck)
    i = 2 * (1 - seat)
    deck[i:i+2], deck[7:9] = deck[7:9], deck[i:i+2]
    other = Hand(Deal("different", tuple(deck)), STACK, V1G)
    public_id = h.snapshot(seat).hand_id
    assert public_id not in (h.hand_id, h.snapshot(1-seat).hand_id, other.snapshot(seat).hand_id)
    for token in ("raise:250", "call", "check", "bet:375"):
        h.apply(token)
        other.apply(token)
        a, b = asdict(h.snapshot(seat)), asdict(other.snapshot(seat))
        assert not {"deal_key", "rng_u", "action_key"} & a.keys()
        assert a.pop("hand_id") == public_id
        b.pop("hand_id")
        assert a == b


FLOP = ("raise:250", "call")


@pytest.mark.parametrize("prefix,bad", [
    ((), token) for token in ("allin:1", "allin", "call:55", "fold:", "check", "bet:250",
                             "raise:199", "raise:20001", "raise:20000", "raise:+250", "raise:0250")
] + [(FLOP, "raise:375"), (FLOP, "check:0"), (FLOP, "call"),
     (FLOP + ("bet:375",), "bet:938"), (FLOP + ("bet:375",), "allin:938")])
def test_rejection_is_atomic(prefix, bad):
    h = new_hand()
    for token in prefix:
        h.apply(token)

    def state():
        return h.snapshot(0), h.snapshot(1), h.actor, h.tree, h.off_tree, len(h.state.operations)

    before = state()
    with pytest.raises(IllegalAction):
        h.apply(bad)
    assert state() == before


@pytest.mark.parametrize("line", [
    ("fold",), ("raise:250", "fold"), FLOP + ("check",) * 6,
    ("allin:20000", "call"), FLOP + ("allin:19750", "call"),
])
def test_terminal_snapshots(line):
    h = new_hand()
    for token in line:
        h.apply(token)
    assert h.over and h.actor is None
    for seat in (0, 1):
        snap = h.snapshot(seat)
        assert snap.over and snap.hole_own == snap.legal == ()
        assert not snap.bounds.can_fold and not snap.bounds.can_check
        assert snap.bounds.agg_min_to is None and snap.bounds.call_add == 0
        assert sum(snap.stacks) == 2 * STACK


def test_call_and_rounding_history():
    limp = new_hand().apply("call")
    assert (limp.to, limp.add) == (100, 50)
    h = new_hand()
    for token in FLOP + ("bet:375",):
        h.apply(token)
    raised = h.apply("raise:938")
    called = h.apply("call")
    assert raised.to == called.to == 938
    assert raised.tree_to == called.tree_to == 937.5
    assert called.add == 563
    assert called.pot_after == h.state.total_pot_amount == 2376
    assert called.tree_pot_after == h.tree.pot == 2375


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
                to = rng.randint(b.agg_min_to, b.agg_max_to)
                kind = "raise" if h.street == 0 or h._facing() else "bet"
                tok = f"allin:{to}" if to == b.agg_max_to else f"{kind}:{to}"
            h.apply(tok)
            steps += 1
            assert steps < 100
        assert sum(h.payoffs()) == 0
        assert sum(h.state.stacks) == 2 * STACK
