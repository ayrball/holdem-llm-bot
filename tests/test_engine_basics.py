"""Golden vectors from solverbot_mvp.md section 2 / 2.1 and hand_history_schema.md section 3.2."""
from engine.cards import NUM_COMBOS, card_id, card_str, combo_index, combo_str, index_combo
from engine.deal import deck_order, draw_u, make_deal
from engine.util import round_half_away, round_half_up_dec


def test_rounding_golden():
    assert round_half_away(2.5) == 3
    assert round_half_away(-2.5) == -3
    assert round_half_away(2177.5) == 2178
    assert round_half_up_dec(0.415 * 100, 0) == 42
    assert round_half_up_dec(0.005, 2) == 0.01
    assert round_half_up_dec(-0.005, 2) == -0.01


def test_card_ids():
    assert card_id("2c") == 0 and card_id("As") == 51 and card_id("Td") == 4 * 8 + 1
    assert all(card_str(card_id(c)) == c for c in ("2c", "7h", "As", "Td"))


def test_combo_index_bijection():
    assert combo_index(card_id("2c"), card_id("2d")) == 0
    assert combo_index(card_id("2c"), card_id("2h")) == 1
    assert combo_index(card_id("Ah"), card_id("As")) == 1325
    seen = set()
    for a in range(52):
        for b in range(a + 1, 52):
            i = combo_index(a, b)
            assert index_combo(i) == (a, b)
            seen.add(i)
    assert seen == set(range(NUM_COMBOS))
    assert combo_str(0) == "2d2c" and combo_str(1325) == "AsAh"


def test_deck_golden_vector():
    deal = make_deal(42, 0)
    assert "".join(deal.deck[:9]) == "3sJc7sAs3d8c5h7h9h"
    assert deal.deck_sha256() == "67a1aac4881784af936ddaac9ca1fdd99a185c9c0bc96a7724e9acf271ffe4b9"
    assert deal.hole == (("3s", "Jc"), ("7s", "As"))
    assert deal.flop == ("3d", "8c", "5h") and deal.turn == "7h" and deal.river == "9h"
    assert sorted(deck_order(7, 3)) == sorted(deal.deck)


def test_draw_golden_values():
    assert draw_u("42:0", "") == 0.7683582699655918
    assert draw_u("42:0", "raise:250") == 0.5525652107581241
    assert draw_u("42:0", "raise:250/raise:900") == 0.044440680793982335
    assert draw_u("42:0", "raise:250/call/check/bet:165") == 0.7094764077268516
    assert draw_u("slumbot:ab12cd34:7", "") == 0.69924597859837
