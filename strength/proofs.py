"""Proofs about the bots and opponents. Each one saves JSON in data/strength/proofs/.

    python -m strength.proofs app     the test path is the app's own path (6 processes)
    python -m strength.proofs cfr     one long-serving CFR-NLHE answers like a fresh one
    python -m strength.proofs shove   the shove and pressure scripts match the originals
    python -m strength.proofs wiz     strength/wiz.cjs matches variant.cjs of the review

Each command ends with an error when its proof fails.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from contextlib import closing
from dataclasses import asdict
import hashlib
from itertools import combinations
import json
import multiprocessing
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

import riverlab
from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from learning import strategy
from strength import bots, core, opponents
from strength.players import scripts
from strength.players.cards import IDS, rank

FOLDER = core.OUT/"proofs"
EVIDENCE = Path("E:/projects/holdem-review-20261230/evidence/match-tests")
SAVED = core.ROOT/"data/candidates/deep01"
PROCESSES = 6
STREETS = ("preflop", "flop", "turn", "river")


def save(name, result):
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER/f"{name}.json"
    path.write_text(json.dumps(result, indent=1))
    print(json.dumps({k: v for k, v in result.items() if k != "state"}, indent=1))
    print("Saved", path)
    if not result["passed"]:
        sys.exit(f"The {name} proof FAILED")


# ------------------------------------------------------------------ positions
def replay(seed, index, tokens):
    """A hand after the given moves. The action key, so also every draw, is fixed."""
    game = Hand(make_deal(seed, index), core.STACK, V1G, action_key=f"proof|{seed}:{index}")
    for token in tokens:
        game.apply(token)
    return game


def random_move(s, rng):
    """A legal move, with many bet sizes that no menu has."""
    b, x = s.bounds, rng.random()
    passive = "check" if b.can_check else "call"
    if b.can_fold and x < .07:
        return "fold"
    if x < .5 or b.agg_min_to is None:
        return passive
    if x < .68:
        menu = [t for t in s.legal if ":" in t and not t.startswith("allin")]
        return rng.choice(menu) if menu else passive
    if x < .70:
        total = b.agg_max_to
    elif x < .76:
        total = b.agg_min_to
    else:
        total = max(s.bets) + int(rng.uniform(.1, 2.2)*s.pot)
    return core.wager(s, max(b.agg_min_to, min(b.agg_max_to, total)))


def random_positions(name, count, per_street=0):
    """(seed, index, moves) before decisions of hands played with random legal moves."""
    rng, out, have, index = random.Random(core.number(name)), [], Counter(), 0
    seed = core.number(name, "deals")
    while len(out) < count or (per_street and min(have[i] for i in range(4)) < per_street):
        game, tokens = replay(seed, index, []), []
        while not game.over:
            s = game.snapshot(game.actor)
            if not per_street or have[s.street] < max(per_street, count//4):
                out.append((seed, index, tuple(tokens)))
                have[s.street] += 1
            tokens.append(random_move(s, rng))
            game.apply(tokens[-1])
        index += 1
    return out if per_street else out[:count]


def saved_positions(count):
    """Positions from hands of an earlier match. Only the deals and the public moves are read."""
    paths = sorted(p for arm in ("adaptive", "large") for p in (SAVED/arm).glob("*/block*.json"))
    if not paths:
        raise SystemExit(f"No saved hands in {SAVED}")
    rng, found = random.Random(core.number("app-proof")), {}
    rng.shuffle(paths)
    while len(found) < count:
        for path in paths:
            row = rng.choice(json.loads(path.read_text())["rows"])
            seed, index = map(int, row["deal"].split(":"))
            tokens = row["actions"].split("/")
            position = (seed, index, tuple(tokens[:rng.randrange(len(tokens))]))
            found[position] = None
            if len(found) == count:
                break
    return list(found)


# ------------------------------------------------------------------ app bot
class Reached(Exception):
    pass


def answer(s, model, mix, label, move):
    seen = asdict(s)
    del seen["hand_id"]  # a new random name for every Hand object, never used by decide
    return dict(snapshot=seen, model=model, label=label, mix=list(mix.items()), move=move)


def app_path(position):
    """One decision through riverlab.Table or riverlab.Match, as serve.py runs them."""
    seed, index, tokens = position
    for name, function in bots.PROCESSOR.items():
        if getattr(riverlab, name) is not function:
            raise RuntimeError("The app's path must use the processor")
    k, calls, decide = len(tokens), [], riverlab.decide
    actor = replay(seed, index, tokens).actor
    # When the other side moved last, the app gets that move through Table.play.
    table_route = bool(k) and replay(seed, index, tokens[:-1]).actor != actor
    wanted = 1 if table_route else 0  # Table first grades the player's own move

    def spy(s, **kwargs):
        if not table_route and len(calls) == 1:
            raise Reached  # the move under test is made and noted
        calls.append(s)
        return decide(s, **kwargs)

    with patch.object(riverlab, "decide", spy):
        if table_route:
            game = riverlab.Match(1-actor, replay(seed, index, tokens[:-1]))
            table = riverlab.Table()
            table.matches["x"] = game
            table.play(dict(id="x", seq=0, action=tokens[-1]))
            game = table.matches["x"]
        else:
            game = riverlab.Match(1-actor, replay(seed, index, tokens))
            try:
                game.step()
            except Reached:
                pass
    note = game.notes[wanted]
    weights = strategy.MODEL.with_name("portable.json.gz")
    out = answer(calls[wanted], hashlib.sha256(weights.read_bytes()).hexdigest(), note["mix"],
                 note["source"], game.hand.history[k].token)
    out["route"] = "Table.play" if table_route else "Match.step"
    out["cannot_lose"] = "No possible opponent hand can win" in note["reason"]
    return out


class Replayed(core.Player):
    """Plays the saved moves through core.play_hand, then asks the bot once."""

    def __init__(self, bot, model, tokens):
        self.bot, self.model, self.tokens, self.found = bot, model, tokens, None

    def act(self, s, u):
        if len(s.history) < len(self.tokens):
            return self.tokens[len(s.history)], "saved"
        mix, label = self.bot.mix(s)
        move, _ = self.bot.act(s, u)
        self.found = answer(s, self.model, mix, label, move)
        raise Reached


def test_path(bot, model, position):
    seed, index, tokens = position
    player = Replayed(bot, model, tokens)
    try:
        core.play_hand(make_deal(seed, index), 0, player, player, f"proof|{seed}:{index}")
    except Reached:
        return player.found
    raise RuntimeError("The saved hand ended before the decision")


FIELDS = ("snapshot", "model", "label", "mix", "move")


def differences(expected, got):
    return [key for key in FIELDS if expected[key] != got[key]]


def nuts(hole, board):
    """No other two cards beat this hand on a full board."""
    mine, public = [IDS[c] for c in hole], [IDS[c] for c in board]
    rest = [c for c in range(52) if c not in mine+public]
    best = rank(mine+public)
    return all(rank([a, b]+public) <= best for a, b in combinations(rest, 2))


def built_positions(count=100):
    """Rules that saved hands seldom reach: the half-pot estimate, and a river that cannot lose."""
    half, river, index = [], [], 0
    seed = core.number("app-built")
    while len(half) < count or len(river) < count:
        deal = make_deal(seed, index)
        if len(half) < count:
            half.append((seed, index, ("raise:250", "call", "check", "bet:250")))
        if len(river) < count and nuts(deal.hole[1], (*deal.flop, deal.turn, deal.river)):
            river.append((seed, index, ("call", "check", "check", "check", "check", "check", "bet:600")))
        index += 1
    return half+river


def app(processes=str(PROCESSES)):
    start = time.time()
    positions = saved_positions(5000)
    built = built_positions()
    with multiprocessing.get_context("spawn").Pool(int(processes)) as pool:
        expected = pool.map(app_path, positions, chunksize=20)
        extra = pool.map(app_path, built, chunksize=10)
    app_seconds = time.time()-start
    model = bots.files()["data/models/portable.json.gz"]
    result, changed, fields, first = {}, Counter(), Counter(), None
    with closing(bots.make("app")) as bot:
        gpu = bot.gpu
        extra_bad = sum(bool(differences(want, test_path(bot, model, position)))
                        for position, want in zip(built, extra))
        for position, want in zip(positions, expected):
            bad = differences(want, test_path(bot, model, position))
            fields.update(bad)
            if bad and first is None:
                first = dict(position=position, fields=bad)
    with closing(bots.make("rehearsal")) as other:
        for position, want in zip(positions, expected):
            bad = differences(want, test_path(other, model, position))
            changed.update(bad)
            changed["positions"] += bool(bad)
    labels = Counter(row["label"] for row in expected)
    result.update(
        passed=not fields and not extra_bad and changed["positions"] > 0, decisions=len(positions),
        differences={key: fields[key] for key in FIELDS}, first_difference=first,
        labels={k: v for k, v in labels.most_common()},
        streets=dict(sorted(Counter(STREETS[row["snapshot"]["street"]] for row in expected).items())),
        routes=dict(Counter(row["route"] for row in expected)),
        replaced_folds=sum(row["cannot_lose"] for row in expected),
        equity=dict(app_path="processor", test_path="GPU" if gpu else "processor"),
        model=model, files=bots.files(),
        built_positions=dict(count=len(built), differences=extra_bad,
                             labels=dict(Counter(row["label"] for row in extra)),
                             replaced_folds=sum(row["cannot_lose"] for row in extra)),
        processes=int(processes),
        planted_rehearsal_bot={key: changed[key] for key in ("positions", *FIELDS)},
        seconds=dict(app_path=round(app_seconds), total=round(time.time()-start)))
    save("app", result)


# ------------------------------------------------------------------ CFR-NLHE
CFR_SRC = core.ROOT/"data/validation/hunl01/cfr/src"
# (file, a line to find, what is stored, can it change a decision)
CFR_STATE = (
    ("game/showdown.py", "@lru_cache(maxsize=8192)", "Cache of hand values", "No. A pure function of the cards."),
    ("blueprint/cards_v2.py", "@lru_cache(maxsize=8192)", "Cache of card descriptors",
     "No. A pure function, and the K50 schema does not call it."),
    ("blueprint/equity_buckets.py", "_registered = None", "Process-wide card tables",
     "No. The policy passes its own tables to information_key."),
    ("blueprint/equity_buckets.py", 'np.memmap(Path(path), dtype=np.uint8, mode="r")', "Card tables mapped from disk",
     "No. Read only."),
    ("blueprint/policy_cache.py", "np.load(path, mmap_mode='r'", "The strategy arrays mapped from disk",
     "No. Read only."),
    ("blueprint/average.py", "self.entries,self.zero_mass,self.visits=cached", "Tables and options of the policy",
     "No. Set when it loads and not written again."),
    ("blueprint/average.py", "started = perf_counter()", "A timer", "No. Only the lookup_seconds record."),
    ("blueprint/average.py", "self.fallback_decisions_by_street[street] =", "Counters of _AveragePlayer",
     "No. The adapter calls distribution_with_telemetry, not this player."),
    ("blueprint/average.py", "self.random.choices(menu", "The random generator of _AveragePlayer",
     "No. Not used by the adapter."),
    ("blueprint/artifact.py", "self.random = Random(seed)", "The random generator of _Player",
     "No. Not used by the adapter."),
    ("blueprint/action_translation.py", "serial = count()", "A counter inside one translation",
     "No. New for every call. The search limit counts states, not time."),
    ("game/hand.py", "object.__setattr__(self, \"_acting_view\", view)", "The view kept on one Hand object",
     "No. The adapter builds a new Hand for every decision, with the fixed seed 73."),
    ("blueprint/solver.py", "_worker_state: tuple", "State of training workers", "No. Training only."),
)


def cfr_state():
    """The list of stored state. It fails when a listed line is no longer in the code."""
    out = []
    for name, text, what, change in CFR_STATE:
        lines = (CFR_SRC/name).read_text(encoding="utf8").splitlines()
        found = [i+1 for i, line in enumerate(lines) if text in line]
        if not found:
            raise RuntimeError(f"CFR-NLHE code changed: {text!r} is not in {name}")
        out.append(f"{name}:{found[0]} {what}. Can it change a decision? {change}")
    out.append("eval/hunl_rivals.py setup_cfr changes sys.path and sys.modules once when it loads.")
    out.append("The native pokers engine was not read. It is tested only by these results.")
    return out


def snapshot(position):
    game = replay(*position)
    return game.snapshot(game.actor)


def cfr_answer(rival, s, number):
    rows, label = rival.rows(s)
    move, _ = rival.act(s, core.number("cfr-draw", number)/2**64)
    return dict(rows=rows, label=label, move=move, key=rival.info["selected_key"])


def plain(row):
    return json.loads(json.dumps(row))  # lists for tuples. Floats stay exact.


class Stale(opponents.CfrRival):
    """A planted fault: a cache that forgets that the history matters."""

    def rows(self, s):
        self.saved = getattr(self, "saved", {})
        key = (s.hole_own, s.board)
        if key not in self.saved:
            out = super().rows(s)
            self.saved[key] = out, self.info
        out, self.info = self.saved[key]
        return out


class Drift(opponents.CfrRival):
    """A planted fault: after 2,000 decisions one probability moves by one part in 10^12."""
    calls = 0

    def rows(self, s):
        rows, label = super().rows(s)
        self.calls += 1
        if self.calls > 2000:
            rows = [(rows[0][0], rows[0][1]+1e-12), *rows[1:]]
        return rows, label


def cfr_count(reference, rival, s, number):
    return plain(cfr_answer(rival, s, number)) != reference[number]


def cfr_reference(out):
    """A fresh process: each position once, in the original order."""
    seen = [snapshot(p) for p in random_positions("cfr-proof", 5000)]
    rival = opponents.make("cfr")
    Path(out).write_text(json.dumps([cfr_answer(rival, s, i) for i, s in enumerate(seen)]))


def cfr_stress(source, out):
    """One process that serves a long time, against the answers of the fresh one."""
    seen = [snapshot(p) for p in random_positions("cfr-proof", 5000)]
    reference = json.loads(Path(source).read_text())
    first, second = opponents.make("cfr"), opponents.make("cfr")
    rng, start = random.Random(core.number("cfr-stress")), time.time()

    def ask(order):
        wrong = 0
        for turn, i in enumerate(order):
            arm = (first, second)[turn % 2]
            if turn % 200 < 2:
                arm.start(core.number("cfr-history", turn))
            wrong += cfr_count(reference, arm, seen[i], i)
        return wrong

    mixed = list(range(5000))
    rng.shuffle(mixed)
    mixed = [i for n, i in enumerate(mixed) for i in ([i, i] if n % 10 == 0 else [i])]
    runs = {}
    for name, order in (("shuffled_with_repeats", mixed),
                        ("long_run", [rng.randrange(5000) for _ in range(50000)]),
                        ("all_again", list(range(5000)))):
        began = time.time()
        runs[name] = dict(decisions=len(order), differences=ask(order), seconds=round(time.time()-began, 1))
        print(name, runs[name], flush=True)
    planted = {}
    for name, cls in (("stale_cache", Stale), ("drift_after_2000_decisions", Drift)):
        rival = cls(first.table)
        planted[name] = sum(cfr_count(reference, rival, seen[i], i) for i in mixed[:4000])
    Path(out).write_text(json.dumps(dict(runs=runs, planted=planted, seconds=round(time.time()-start))))


def unusual(position):
    """Has this hand a bet or raise of a size that the menu did not offer?"""
    game = replay(position[0], position[1], [])
    for token in position[2]:
        if ":" in token and token not in game.snapshot(game.actor).legal:
            return True
        game.apply(token)
    return False


def cfr():
    state, start = cfr_state(), time.time()
    positions = random_positions("cfr-proof", 5000)
    off_menu = sum(map(unusual, positions))
    with tempfile.TemporaryDirectory() as folder:
        reference, stress = Path(folder)/"reference.json", Path(folder)/"stress.json"
        for command in (["cfr-reference", reference], ["cfr-stress", reference, stress]):
            subprocess.run([sys.executable, "-m", "strength.proofs", *map(str, command)],
                           cwd=core.ROOT, check=True)
        rows = json.loads(reference.read_text())
        got = json.loads(stress.read_text())
    modes = Counter(row["label"] for row in rows)
    decisions = sum(r["decisions"] for r in got["runs"].values())
    wrong = sum(r["differences"] for r in got["runs"].values())
    save("cfr", dict(
        passed=not wrong and all(got["planted"].values()), positions=len(positions),
        positions_with_unusual_sizes=off_menu, modes=dict(modes),
        streets=dict(sorted(Counter(STREETS[replay(*p).street] for p in positions).items())),
        compared_decisions=decisions, differences=wrong, runs=got["runs"],
        planted_differences_in_4000=got["planted"], seconds=round(time.time()-start),
        cfr=opponents.hunl_rivals.CFR, state=state))


# ------------------------------------------------------------------ scripts
def review_shove():
    """Class Nit of nit.py, taken from the file without running the rest of it."""
    source = (EVIDENCE/"nit.py").read_text()
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == "Nit")
    names = dict(rl=riverlab, token=opponents.hunl_rivals.token)
    exec(compile(ast.Module([node], []), "nit.py", "exec"), names)
    return names["Nit"]()


def originals(position):
    """What riverlab and the original scripts say at one position."""
    from eval.matches import scripted
    game = replay(*position)
    s = game.snapshot(game.actor)
    nit = review_shove() if (EVIDENCE/"nit.py").is_file() else None
    cards = (s.hole_own, s.board)
    return dict(street=s.street,
                equity=(scripts.equity(*cards), riverlab.random_hand_equity(*riverlab.equity_cards(*cards))),
                shove=nit.act(s, None, 0, 0.)[0] if nit else None, pressure=scripted(s, "pressure"))


def shove():
    start = time.time()
    positions = random_positions("shove-proof", 2400, per_street=500)
    with multiprocessing.get_context("spawn").Pool(2) as pool:
        rows = pool.map(originals, positions, chunksize=10)
    wrong = Counter(equity=sum(a != b for a, b in (r["equity"] for r in rows)))
    moves = {}
    for name in ("shove", "pressure"):
        moves[name] = Counter()
        with closing(opponents.make(name)) as player:
            player.start(1)
            for position, row in zip(positions, rows):
                game = replay(*position)
                move = player.act(game.snapshot(game.actor), 0.)[0]
                moves[name][move.split(":")[0]] += 1
                wrong[name] += row[name] is not None and move != row[name]
    checked = all(r["shove"] is not None for r in rows)
    save("shove", dict(
        passed=checked and not sum(wrong.values()), positions=len(positions),
        streets={STREETS[k]: v for k, v in sorted(Counter(r["street"] for r in rows).items())},
        differences={k: wrong[k] for k in ("equity", "shove", "pressure")},
        moves={k: dict(v) for k, v in moves.items()}, compared_with_nit_py=checked,
        seconds=round(time.time()-start)))


# ------------------------------------------------------------------ WizGTO
def review_variant(folder, size, bluff):
    """variant.cjs of the review, with full paths, in a folder that is removed later."""
    text = (EVIDENCE/"variant.cjs").read_text()
    source = json.dumps(str(core.ROOT/"eval/wiz_cycle.cjs"))
    data = json.dumps(str(core.ROOT/"data/validation/hunl01"))
    for old, new in (("path.join(__dirname,'eval/wiz_cycle.cjs')", source),
                     ("""'"data/validation/hunl01"'""", json.dumps(data))):
        if old not in text:
            raise RuntimeError("variant.cjs changed")
        text = text.replace(old, new)
    path = Path(folder)/"variant.cjs"
    path.write_text(text)

    class Review(opponents.LocalWiz):
        def __init__(self):
            self.proc = subprocess.Popen(["node", str(path), str(size), str(bluff)], text=True,
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.reset()
    return Review()


def wiz_compare(rivals, hands, name="wiz-proof"):
    """Give each WizGTO the same states. Count how often each differs from the first."""
    rng, seed = random.Random(core.number(name)), core.number(name, "deals")
    count = Counter({key: 0 for key in rivals})
    first = next(iter(rivals))
    for number in range(1, hands+1):
        game = replay(seed, number, [])
        seat = number % 2
        while not game.over:
            s = game.snapshot(game.actor)
            if s.seat == seat:
                moves = {key: rival.act(s, "h", number, 0.) for key, rival in rivals.items()}
                count["decisions"] += 1
                count["short"] += any(label.endswith(":short") for _, label in moves.values())
                for key, (move, _) in moves.items():
                    count[key] += move != moves[first][0]
                game.apply(moves[first][0])
            else:
                game.apply(random_move(s, rng))
        for rival in rivals.values():
            rival.finish(game.history, "h", seat, number)
    return count


def wiz():
    start = time.time()
    size, bluff = opponents.WIZ75
    with tempfile.TemporaryDirectory() as folder:
        rivals = dict(ours=opponents.VariantWiz(size, bluff), review=review_variant(folder, size, bluff),
                      original=opponents.LocalWiz())
        try:
            count = wiz_compare(rivals, 300)
        finally:
            for rival in rivals.values():
                rival.close()
    save("wiz", dict(
        passed=count["review"] == 0 and count["original"] > 0 and count["short"] == 0,
        decisions=count["decisions"], different_from_variant_cjs=count["review"],
        different_from_original_wizgto=count["original"], short_decisions=count["short"],
        size=size, bluff=bluff, seconds=round(time.time()-start)))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("proof", choices=("app", "cfr", "shove", "wiz", "cfr-reference", "cfr-stress"))
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()
    dict(app=app, cfr=cfr, shove=shove, wiz=wiz, **{"cfr-reference": cfr_reference,
         "cfr-stress": cfr_stress})[args.proof](*args.paths)


if __name__ == "__main__":
    main()
