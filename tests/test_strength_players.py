"""Bots and opponents of the strength tests. Long proofs are in strength/proofs.py.

Every check here also meets a planted fault, to show that it can fail.
"""
from contextlib import closing
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import riverlab
from eval.matches import scripted
from learning import strategy
from strength import bots, core, opponents, proofs
from strength.players import scripts

WIZ = shutil.which("node") and (opponents.RIVALS/"wiz/bots/hu/src").is_dir() \
    and (opponents.RIVALS/"buildwiz/node_modules/esbuild").is_dir()
MODEL = strategy.MODEL.with_name("portable.json.gz").is_file()


def spread(count):
    """Positions on all four streets, with a few on the slow river."""
    rows = [(p, proofs.replay(*p)) for p in proofs.random_positions("test", 400)]
    out = []
    for street in range(4):
        out += [p for p, game in rows if game.street == street][:count if street < 3 else 4]
    return out


snapshot = proofs.snapshot


class Scripts(unittest.TestCase):
    def equities(self):
        rows = []
        for position in spread(8):
            s = snapshot(position)
            want = riverlab.random_hand_equity(*riverlab.equity_cards(s.hole_own, s.board))
            rows.append((scripts.equity(s.hole_own, s.board), want))
        return rows

    def test_equity_is_riverlabs(self):
        self.assertEqual([a for a, _ in self.equities()], [b for _, b in self.equities()])
        # A deck in the suit order of cards.py draws other cards.
        wrong = tuple(r+s for r in scripts.RANKS for s in "shdc")
        with patch.object(scripts, "DECK", wrong):
            scripts.seen.cache_clear()
            self.assertTrue(any(a != b for a, b in self.equities()))
        scripts.seen.cache_clear()

    def moves(self, name, positions):
        with closing(opponents.make(name)) as player:
            player.start(1)
            return [player.act(snapshot(p), 0.)[0] for p in positions]

    def test_pressure_in_its_own_process(self):
        positions = proofs.random_positions("test-moves", 300)
        want = [scripted(snapshot(p), "pressure") for p in positions]
        self.assertEqual(self.moves("pressure", positions), want)
        self.assertNotEqual(self.moves("folder", positions), want)

    @unittest.skipUnless((proofs.EVIDENCE/"nit.py").is_file(), "the review evidence is not here")
    def test_shove_matches_nit(self):
        positions = spread(20)
        nit = proofs.review_shove()
        want = [nit.act(snapshot(p), None, 0, 0.)[0] for p in positions]
        self.assertEqual(self.moves("shove", positions), want)
        self.assertNotEqual(self.moves("pressure", positions), want)

    def test_names(self):
        for name in opponents.EXAM:
            player = opponents.make(name)
            self.assertEqual((player.module, player.cls, player.name), ("styles", opponents.STYLES[name], name))
        self.assertEqual(len(opponents.DEVELOPMENT), 5)
        with self.assertRaises(ValueError):
            opponents.make("nobody")


class Bots(unittest.TestCase):
    def test_candidates_are_locked(self):
        for name in bots.CANDIDATES:
            with self.assertRaisesRegex(RuntimeError, "step 3"):
                bots.make(name)

    def test_refuses_a_damaged_model_rule(self):
        with patch.object(strategy, "BACKUP_ON_DAMAGE", True), self.assertRaisesRegex(RuntimeError, "BACKUP"):
            bots.make("app")
        with patch.object(strategy, "ready", lambda: False), self.assertRaisesRegex(RuntimeError, "not ready"):
            bots.make("app")

    @unittest.skipUnless(MODEL, "no trained model")
    def test_test_path_is_the_app_path(self):
        positions = [p for p in proofs.random_positions("test-app", 120) if len(p[2]) < 4][:40]
        want = [proofs.app_path(p) for p in positions]
        model = bots.files()["data/models/portable.json.gz"]
        first, second = bots.make("app"), bots.make("app-copy")
        with closing(second):
            with closing(first):
                self.assertIsNot(first, second)
            # Closing one must not change the other: the GPU stays in use.
            self.assertEqual(riverlab.cannot_lose is not bots.PROCESSOR["cannot_lose"], second.gpu)
            for position, row in zip(positions, want):
                self.assertEqual(proofs.differences(row, proofs.test_path(second, model, position)), [])
        self.assertIs(riverlab.random_hand_equity, bots.PROCESSOR["random_hand_equity"])
        with closing(bots.make("rehearsal")) as other:
            found = [proofs.differences(row, proofs.test_path(other, model, p)) for p, row in zip(positions, want)]
            self.assertTrue(all("mix" in bad for bad, row in zip(found, want) if len(row["mix"]) > 1))
            for p in positions:
                s = snapshot(p)
                mix, _ = other.mix(s)
                self.assertLessEqual(set(mix), set(s.legal))
                riverlab.pick(mix, .999999)  # raises unless the mix adds to 1

    def test_comparison_sees_each_field(self):
        row = dict(snapshot=1, model="a", label="b", mix=[("call", .5)], move="call")
        for key in proofs.FIELDS:
            self.assertEqual(proofs.differences(row, {**row, key: "changed"}), [key])


class Item:
    def __init__(self, kind, to):
        self.action = type("A", (), dict(kind=type("K", (), dict(value=kind)), raise_to=to))


class Stub:
    """A CFR table that answers call or fold, so no 1.4 GB load."""
    def __init__(self):
        self.model = self

    def distribution_with_telemetry(self, view):
        return [Item("fold", None), Item("call", None)], (.25, .75), True, dict(mode="exact", selected_key="k")


class Cfr(unittest.TestCase):
    def setUp(self):
        self.view = patch.object(opponents.hunl_rivals, "cfr_view", lambda s: s)
        self.view.start()
        self.addCleanup(self.view.stop)
        self.position = (proofs.random_positions("test-cfr", 1))[0]

    def test_cumulative_rule(self):
        rival, s = opponents.CfrRival(Stub()), snapshot(self.position)
        self.assertEqual(rival.mix(s), ({"fold": .25, "call": .75}, "cfr-exact"))
        self.assertEqual([rival.act(s, u)[0] for u in (0., .2499, .25, .9999999)], ["fold", "fold", "call", "call"])

    def test_comparison_sees_a_stateful_rival(self):
        fresh = proofs.plain(proofs.cfr_answer(opponents.CfrRival(Stub()), snapshot(self.position), 0))
        self.assertFalse(proofs.cfr_count([fresh], opponents.CfrRival(Stub()), snapshot(self.position), 0))
        drifted = proofs.Drift(Stub())
        drifted.calls = 2000
        self.assertTrue(proofs.cfr_count([fresh], drifted, snapshot(self.position), 0))


class Fake:
    """A WizGTO that answers with a set label and counts hands as Wiz.finish does."""
    def __init__(self, label="x"):
        self.label, self.numbers = label, []

    def act(self, s, key, number, u):
        self.numbers.append(number)
        return ("check" if s.bounds.can_check else "call"), self.label

    def finish(self, history, key, seat, number):
        self.numbers.append(-number)


class Wiz(unittest.TestCase):
    def test_hand_numbers_and_short_decisions(self):
        rival, s = opponents.WizRival(), snapshot(proofs.random_positions("test-wiz", 1)[0])
        rival.wiz = fake = Fake()
        rival.act(s, 0.)
        rival.finish((), s.seat, 1)
        rival.act(s, 0.)
        self.assertEqual(fake.numbers, [1, -1, 2])
        rival.wiz = Fake("equity_bet:short")
        with self.assertRaises(core.Void):
            rival.act(s, 0.)

    @unittest.skipUnless(WIZ, "node or the WizGTO checkout is not here")
    def test_wiz75_differs_and_a_missing_text_fails(self):
        with closing(opponents.make("wiz")) as base, closing(opponents.make("wiz75")) as changed:
            base.start(1), changed.start(1)
            count = proofs.wiz_compare(dict(base=base.wiz, changed=changed.wiz), 20)
        self.assertEqual(count["base"], 0)
        self.assertGreater(count["changed"], 0)
        # A checkout whose text changed must stop wiz.cjs, not give the original bot.
        with tempfile.TemporaryDirectory() as folder:
            for name in ("strength", "eval"):
                (Path(folder)/name).mkdir()
            shutil.copy(core.ROOT/"strength/wiz.cjs", Path(folder)/"strength")
            (Path(folder)/"eval/wiz_cycle.cjs").write_text("// no marker")
            done = subprocess.run(["node", str(Path(folder)/"strength/wiz.cjs"), "0.75", "0.5"],
                                  capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("Expected exactly one", done.stderr)

    @unittest.skipUnless(WIZ, "node or the WizGTO checkout is not here")
    def test_manifest_lists(self):
        names = {p.replace("\\", "/").split("/")[-1] for p in opponents.make("wiz75").files()}
        self.assertLessEqual({"strategy.ts", "nlheEval.ts", "wiz.cjs", "wiz_cycle.cjs", "package.json"}, names)
        self.assertEqual(opponents.make("cfr").revision()["commit"], opponents.hunl_rivals.CFR)


if __name__ == "__main__":
    unittest.main()


def test_exploit_players_force_only_their_bet():
    from strength import bots, exploit, opponents
    from strength.core import STACK
    from engine.deal import make_deal
    from engine.hand import Hand, V1G
    app = bots.make("app")
    try:
        forced = {}
        for name in opponents.EXPLOIT:
            street, size, only_strong = exploit.PLAYERS[name]
            player = opponents.make(name)
            for index in range(150):
                game = Hand(make_deal(91, index), STACK, V1G, action_key="exploit")
                while not game.over:
                    s = game.snapshot(game.actor)
                    token, label = player.act(s, .4)
                    if label == "forced bet":
                        total = int(token.split(":")[1])
                        assert s.street == street and not s.bounds.call_add
                        assert total == min(max(round(size*s.pot), s.bounds.agg_min_to), s.bounds.agg_max_to)
                        assert not only_strong or exploit.strong(s.hole_own, s.board)
                        forced[name] = forced.get(name, 0)+1
                    else:
                        assert (token, label) == app.act(s, .4)
                    passive = "check" if s.bounds.can_check else "call"
                    game.apply(token if label == "forced bet" else passive)
            player.close()
        assert set(forced) == set(opponents.EXPLOIT)
    finally:
        app.close()
    assert not exploit.strong(("2c", "3d"), ("Ah", "As", "Ad", "Kc", "Qc"))      # only the board has trips
    assert exploit.strong(("Ac", "3d"), ("Ah", "As", "7d", "Kc", "Qc"))
