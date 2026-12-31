"""Hand symmetry, equity accounting and validation controls."""
from dataclasses import replace
from itertools import permutations
import math

import pytest

from engine.cards import CANONICAL_DECK, SUITS
from engine.hand import STREET_NAMES
from eval import consistency, fallback_equity
from riverlab import decide, equity_cards, random_hand_equity


@pytest.mark.parametrize("hole,board,expected", [
    (("3c", "7d"), ("Th", "Jh", "Qh", "Kh", "Ah"), .5),
    (("Ah", "Kh"), ("Qh", "Jh", "Th", "2d", "5c"), 1.),
    # Quads on board. Opponent ties with any of the three remaining kings.
    (("Kc", "3d"), ("Ac", "Ad", "Ah", "As", "2c"), (990 + math.comb(42, 2)) / 1980),
])
def test_exact_river(hole, board, expected):
    assert random_hand_equity(*equity_cards(hole, board)) == pytest.approx(expected, abs=1e-12)


def test_visible_cards_only_and_all_suits():
    reference = equity_cards(("Kh", "Ks"), ("Ac", "Ah", "7h", "Th"))
    for order in permutations(SUITS):
        table = str.maketrans(SUITS, "".join(order))
        hole = tuple(c.translate(table) for c in ("Ks", "Kh"))
        board = tuple(c.translate(table) for c in ("7h", "Ac", "Ah", "Th"))
        assert equity_cards(hole, board) == reference
    # Changing which cards are private must not collapse different situations.
    assert equity_cards(("Ah", "Ac"), ("Kh", "Ks", "7h", "Th")) != reference


@pytest.mark.parametrize("hole,board", [
    (("Ks", "Ks"), ()), (("Ks", "Kh"), ("Ks", "3c", "2c")),
    (("Kh", "Kd"), ("Tc",)), (("Xs", "Kd"), ()),
])
def test_reject_invalid_equity_cards(hole, board):
    with pytest.raises(ValueError):
        equity_cards(hole, board)


def test_validation_spots():
    deal = consistency.synthetic("5c6dAh")
    assert len(deal.deck) == 52 and set(deal.deck) == set(CANONICAL_DECK)
    assert deal == consistency.synthetic("5c6dAh")
    with pytest.raises(ValueError):
        consistency.synthetic("AcAdAh")
    snapshots = list(consistency.spots(deal))
    assert len(snapshots) == 10
    for script, s, u in snapshots:
        assert 0 <= u < 1
        if script not in ("limp", "custom"):
            continue
        expected = decide(s)
        assert expected[1] == "Equity fallback"
        assert decide(replace(s, hand_id="unrelated")) == expected
        for _, variant in consistency.variants(s):
            assert decide(variant) == expected
        assert ("all 990" if s.street == 3 else "192 samples") in expected[2]


def test_detect_changed_details_and_bad_actions(monkeypatch):
    s = next(s for script,s,_ in consistency.spots(consistency.synthetic("5c6dAh")) if script == "custom")
    for mix in ({"check": 1}, {"call": float("nan")}, {"call": .9}, {"call": 1.01, "fold": -.01}):
        monkeypatch.setattr(consistency, "decide", lambda s: (mix, "Equity fallback", "example"))
        with pytest.raises(ValueError):
            consistency.checked(s, .1, "Equity fallback")
    row = dict(texture="paired", source="Equity fallback", street="turn", transform="hole_order",
               script="custom", delta=0., mix_changed=False, action_changed=False, detail_changed=True)
    assert not consistency.aggregate([row])["passed"]


def test_equity_guard_checks_each_street_and_exact_river():
    rows = [dict(group="x", street=street, before=.4, after=.5, target=.5) for street in STREET_NAMES]
    assert fallback_equity.summarize(rows)["passed"]
    rows[-1]["after"] = .499
    assert not fallback_equity.summarize(rows)["passed"]
    rows[-1]["after"] = .5
    rows[0]["after"] = .39
    assert not fallback_equity.summarize(rows)["passed"]
    with pytest.raises(ValueError):
        fallback_equity.summarize(rows[:-1])
