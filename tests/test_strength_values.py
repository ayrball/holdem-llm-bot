"""The second calculation of the probe's values (strength/values.py)."""
from dataclasses import replace
from itertools import combinations
import random
import unittest

import numpy as np
from pokerkit import StandardHighHand

from engine.deal import Deal
from engine.hand import Hand, V1G
from eval.hunl_progress import rank
from strength import values as v


def nums(text):
    return [v.NUMBER[c] for c in text.split()]


def spot(probe, board, actions, seat=1):
    """The probe's snapshot after these moves."""
    probe, board = probe.split(), board.split()
    spare = [c for c in v.CARDS if c not in probe+board]
    deck = spare[:2]+probe+board+spare[2:] if seat == 1 else probe+spare[:2]+board+spare[2:]
    game = Hand(Deal("t", tuple(deck)), 20000, V1G, action_key="t")
    for a in actions.split("/"):
        game.apply(a)
    return game.snapshot(seat)


class Ranks(unittest.TestCase):
    def test_order_matches_pokerkit(self):
        special = ["As 2h 3d 4c 5s Kh Qd", "As 2s 3s 4s 5s Kh Qd", "6s 2s 3s 4s 5s Kh Qd",
                   "As Ks Qs Js Ts 2h 3d", "Ah Kd Qs Jc Th 2h 3d", "Ac Kh Qd Js Ts 4h 5d",
                   "As Ah Kd Kc 2s 2h 3d", "Ad Ac Ks Kh 3s 2c 2d", "As Ah Ad Kc Ks Kh 3d",
                   "As Ah Ad 2c 2s 2h Kd", "Ks Kh Kd 2c 2s 2h Ad", "9s 9h 9d 9c Ks Kh Kd",
                   "2s 3s 4s 5s 7s 6h 6d", "Ah Ad Ac As 2s 3s 4s"]
        rng = random.Random(1)
        hands = [h.split() for h in special]+[rng.sample(v.CARDS, 7) for _ in range(4000)]
        # Hands with few ranks or suits, so that rare kinds come up often.
        few = [c for c in v.CARDS if c[0] in "A2345K"]
        hands += [rng.sample(few, 7) for _ in range(1500)]
        hands += [rng.sample([c for c in v.CARDS if c[1] in "sh"], 7) for _ in range(500)]
        mine = v.score(np.array([[v.NUMBER[c] for c in h] for h in hands]))
        theirs = [StandardHighHand.from_game("".join(h[:2]), "".join(h[2:])) for h in hands]
        order = np.argsort(mine, kind="stable")
        for a, b in zip(order, order[1:]):
            if mine[a] == mine[b]:
                self.assertTrue(theirs[a] == theirs[b], (hands[a], hands[b]))
            else:
                self.assertTrue(theirs[a] < theirs[b], (hands[a], hands[b]))

    def test_flop_chances_match_a_direct_loop(self):
        probe, board = ("Ah", "5h"), ("2h", "3h", "9d")
        holes, wp = v.chances(probe, board)
        self.assertEqual(len(holes), 1081)

        def best(cards):
            return max(map(rank, combinations(cards, 5)))
        deck = [c for c in v.CARDS if c not in probe+board]
        mine = {}
        for hole in (("4h", "6h"), ("Ad", "5d")):
            total = count = 0
            for more in combinations([c for c in deck if c not in hole], 2):
                full = board+more
                if more not in mine:
                    mine[more] = best(probe+full)
                other = best(hole+full)
                total += (mine[more] > other) + 0.5*(mine[more] == other)
                count += 1
            self.assertEqual(count, 990)
            index = next(i for i, h in enumerate(holes) if set(h) == set(hole))
            self.assertAlmostEqual(wp[index], total/count, places=12)


# A river example by hand. Probe (button): Qh Qd. Board: 2s 7h 9d Jc 3s. Everyone only limps and checks.
# The bot's weights: Ah Ad checks before the flop half the time and on the river half the time: 0.25.
# 8c 5c always checks: 1. Qs Qc checks the river half the time: 0.5. All other hands never check.
# Sum of weights 1.75. wp: against aces 0, against eight-five 1, against queens 0.5.
# Facing a bet, the bot folds: aces 0, eight-five 0.8, queens 0.5. Pot 200, stacks 19900.
TABLE = {frozenset(("Ah", "Ad")): (0.5, 0.5, 0.0), frozenset(("8c", "5c")): (1.0, 1.0, 0.8),
         frozenset(("Qs", "Qc")): (1.0, 0.5, 0.5)}


def three_hands(b):
    first, river, fold = TABLE.get(frozenset(b.hole_own), (0.0, 0.0, 0.0))
    if b.bounds.call_add and b.street:
        return {"fold": fold, "call": 1-fold}
    return {"check": first if not b.street else river if b.street == 3 else 1.0}


LIMPED = "call/check/check/check/check/check/check"


class Values(unittest.TestCase):
    def test_river_example(self):
        s = spot("Qh Qd", "2s 7h 9d Jc 3s", LIMPED)
        out = v.check_values(s, three_hands)
        weights = {frozenset(h): w for h, w in zip(out["holes"], out["weights"]) if w}
        for hand, w in (("Ah Ad", 0.25), ("8c 5c", 1.0), ("Qs Qc", 0.5)):
            self.assertAlmostEqual(weights[frozenset(hand.split())], w/1.75)
        # Check: (0.25*0 + 1*1 + 0.5*0.5) / 1.75 * 200
        # Bet T: a = r = T, so a call is worth wp*(200+2T) - T.
        # 100: aces 0.25*-100 = -25. 85: 0.8*200 + 0.2*300 = 220. QQ: 0.5*(0.5*200 + 0.5*100) = 75.
        # 200: -50.              85: 160 + 0.2*400 = 240.       QQ: 0.5*(100 + 0.5*100) = 75.
        # 19900: -4975.          85: 160 + 0.2*20100 = 4180.    QQ: 75.
        expected = {"check": 1.25/1.75*200, "bet:100": 270/1.75, "bet:200": 265/1.75, "allin:19900": -720/1.75}
        self.assertEqual(set(out["values"]), set(expected))
        for token, value in expected.items():
            self.assertAlmostEqual(out["values"][token], value, places=8, msg=token)
        self.assertEqual(out["best"], {"bet:100"})
        # The planted bot that never folds on the river: a call is worth wp*(200+2T) - T for every hand.
        planted = v.check_values(s, v.overcall(three_hands))
        self.assertAlmostEqual(planted["values"]["bet:100"], (-25 + 300 + 0.5*100)/1.75, places=8)

    def test_facing_all_in_has_fold_and_no_raise(self):
        s = spot("Qh Qd", "2s 7h 9d Jc 3s", "call/check/check/check/check/check/allin:19900")

        def jams(b):
            if frozenset(b.hole_own) not in TABLE:
                return {}
            return {"allin:19900": 1.0} if b.street == 3 else {"check": 1.0}
        out = v.check_values(s, jams)
        self.assertEqual(set(out["values"]), {"call", "fold"})
        # Equal weights, wp 0, 1 and 0.5: share 0.5 of pot + call = 20100 + 19900, minus 19900.
        self.assertAlmostEqual(out["values"]["call"], 0.5*40000-19900, places=8)

    def test_no_weight_stops_with_an_error(self):
        with self.assertRaisesRegex(ValueError, "weights"):
            v.check_values(spot("Qh Qd", "2s 7h 9d Jc 3s", LIMPED), lambda b: {})

    def test_overfold_flop(self):
        s = spot("7c 2d", "As Kh 9d 4c 3s", "call/check/check")
        out = v.check_values(s, v.overfold(lambda b: {"check": 1.0} if b.hole_own[0][0] == "A" else {}))
        # The planted bot folds to a half-pot and a pot bet, so each wins the pot of 200.
        # It never folds to the all-in (the normal answer here), and 7-2 loses chips then.
        bets = {t: x for t, x in out["values"].items() if t.startswith("bet")}
        self.assertEqual(len(bets), 2)
        for value in bets.values():
            self.assertAlmostEqual(value, 200.0, places=8)
        self.assertEqual(out["best"], set(bets))
        self.assertLess(next(x for t, x in out["values"].items() if t.startswith("allin")), 0)


class Positions(unittest.TestCase):
    def test_constructed_positions_cover_the_groups(self):
        for street in (1, 3):
            positions = v.constructed(12, street, seed=5)
            for p in positions:
                self.assertEqual(p.s.street, street)
                self.assertEqual(p.s.seat, p.seat)
            by = {p.group: p for p in positions}
            self.assertEqual(set(by), set(v.GROUPS))
            self.assertIsNone(by["allin"].s.bounds.agg_min_to)
            self.assertGreater(by["raise"].s.bounds.call_add, 0)
            self.assertLess(min(by["short"].s.stacks), by["short"].s.pot/2)
        self.assertEqual([p.id for p in positions], [p.id for p in v.constructed(12, 3, seed=5)])

    def test_saved_positions(self):
        if not all(folder.is_dir() for folder in v.MATCHES):
            self.skipTest("No saved matches in data/")
        p = next(v.saved(1, 1))
        self.assertEqual((p.bot, p.s.street, p.s.seat), ("cfr", 1, p.seat))


class Comparison(unittest.TestCase):
    def test_a_planted_mistake_is_caught(self):
        s = spot("Qh Qd", "2s 7h 9d Jc 3s", LIMPED)       # the hand example, which holds a tie
        positions = [v.Position("mix", "ties", "t", 1, LIMPED, s)]
        good = v.check_values(s, three_hands)

        def stand_in(wrong):
            def decide(_):
                wp = [1.0 if wrong and x == 0.5 else x for x in good["wp"]]     # a tie counts as a win
                return dict(good, wp=wp, best="bet:100", holes=["".join(h) for h in good["holes"]])
            return decide
        for wrong in (False, True):
            total = v.summary(v.run_p2(positions, {"mix": (three_hands, stand_in(wrong))}))
            self.assertEqual((total["errors"], total["compared"]), (0, 1))
            self.assertEqual(total["passed"], not wrong, total)

    def test_range_mix_has_one_row_per_hand(self):
        s = spot("Qh Qd", "2s 7h 9d Jc 3s", "call/check/check/check/check/check")
        bot = replace(s, hole_own=("Ah", "Ad"))
        tokens, matrix = v.Toy("mix").range_mix(bot, [("Ah", "Ad"), "Ks2c"])
        self.assertEqual(matrix.shape, (2, len(tokens)))
        np.testing.assert_allclose(matrix.sum(1), 1)
        self.assertEqual(s.street, 3)


if __name__ == "__main__":
    unittest.main()
