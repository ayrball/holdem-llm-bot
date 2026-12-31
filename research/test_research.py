import json
import unittest

from research.compare import check_cards, shared, translations
from research.compress import decode, encode


class CompressionTests(unittest.TestCase):
    def setUp(self):
        hand = dict(combo="AcKd", weight=1, reach=.12, valid=2, eq=.4,
                    ev=1, strategy=[.005, .995], evs=[200, 0])
        self.node = dict(actions=["check", "bet"], hands=[hand], source_line=3)

    def test_preserve_all_values(self):
        self.assertEqual(decode(encode(self.node)), self.node)

    def test_threshold(self):
        decoded = decode(encode(self.node, .995))
        self.assertEqual(decoded["hands"][0]["strategy"], [0, 1])
        self.assertEqual(decode(encode(self.node, .996)), self.node)

    def test_corrupt_columns(self):
        bad = json.loads(encode(self.node))
        bad["hands"]["ev"] = []
        with self.assertRaises(ValueError):
            decode(json.dumps(bad))

    def test_invalid_index(self):
        bad = json.loads(encode(self.node))
        bad["hands"]["strategy"] = [2]
        with self.assertRaises(ValueError):
            decode(json.dumps(bad))


class AlignmentTests(unittest.TestCase):
    def test_unused_suits(self):
        self.assertEqual(translations("2h3h5s", "AcKh", "5d3c2c"),
                         {("Ah", "Kc"), ("As", "Kc")})

    def test_non_equivalent_board(self):
        self.assertFalse(translations("2h3h5s", "AcKh", "5d3c2h"))

    def test_blocked_card(self):
        with self.assertRaises(ValueError):
            translations("2h3h5s", "Ac2h", "5d3c2c")

    def test_shared_and_mismatch(self):
        s = """The small blind is 50 chips and the big blind is 100 chips. Everyone started with 20000 chips.
In this hand, your position is SB, and your holding is [Ace of Club and King of Heart].
Before the flop, SB raised, BB called.
The flop comes Two of Heart, Three of Heart, Five of Spade, then BB checked.
To remind you, the current pot size is 500 chips,
Your current stack: 19750 chips.
Legal actions: check, bet 165, bet 375."""
        m = dict(matchup="SRP", street="flop", to_act="SB", action_freq=.4,
                 board="2h3h5s", hero_hand="AcKh")
        d = dict(scenario=s, metadata=m, ok=True, gold_action="check")
        self.assertTrue(shared(d))
        check_cards(s, m)
        for change in ("165", "20000", "BB checked", "500 chips"):
            self.assertFalse(shared(dict(d, scenario=s.replace(change, "other"))))
        with self.assertRaises(ValueError):
            check_cards(s, dict(m, hero_hand="AcKc"))
