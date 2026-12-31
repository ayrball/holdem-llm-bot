"""The two candidates, price01 and deep01, for matches and for the probe.

    python -m strength.candidates memories        make the two fixed memories of deep01
    python -m strength.candidates replay <bot>    the loaded bot equals the bot of the saved matches
    python -m strength.candidates range <bot>     answers for all hands equal the normal answers
    python -m strength.candidates exploit <bot>   a loaded candidate does not change the exploit players
    python -m strength.candidates speed <bot>     time of a probe decision
    python -m strength.candidates play <run>      one of the three frozen runs: match, exploit or probe
    python -m strength.candidates choose          both verdicts and the choice, after the three runs

The matches call the original code. The probe needs answers for about 1,000 hands at a
time, so RangeCandidate does the same steps with the networks and equities in batches.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import numpy as np
import torch

import riverlab
from engine.deal import make_deal
from engine.hand import Hand, V1G
from eval import deep_match, hunl_paired, price_test
from eval.pattern_match import PREVIOUS, ROOT as PATTERNS
from learning import cycle_policy, large_pot, limp_train, patterns
from learning.price_model import MODEL, encode
from strength import core, probe
from strength.bots import App, check_model
from strength.probe import RangeApp

ROUND, PATTERN_ROUND = 3, 4
MEMORY_FILE = Path(__file__).with_name("memories.json")
MEMORIES = dict(cfr50="cfr", wiz50="wiz")       # name: opponent of the 50 hands
MEMORY_HANDS = 50
NAMES = ("price01", "deep01", *(f"deep01-{m}" for m in MEMORIES))
RESULTS = core.OUT/"candidates"


def load(name: str):
    """The original object, made in the same way as in the saved matches."""
    if name not in NAMES:
        raise ValueError(f"Unknown candidate {name!r}")
    if name == "price01":
        return price_test.Assessment()
    return large_pot.restore(deep_match.baseline(), ROUND)


def files(name: str) -> list[str]:
    paths = [MODEL, *hunl_paired.CHECKPOINTS, limp_train.ROOT/"preflop/hu200bb_tree.json"]
    if name.startswith("deep01"):
        paths += [PREVIOUS, PATTERNS/f"r{PATTERN_ROUND}/model.pt", large_pot.ROOT/f"model{ROUND}.pt"]
    if "-" in name:
        paths.append(MEMORY_FILE)
    return [str(p) for p in paths]


def remember(bot, name: str) -> None:
    """Give deep01 its fixed memory: the public moves of 50 finished hands."""
    bot.reset()
    bot.start("history")
    if "-" in name:
        for line, villain in json.loads(MEMORY_FILE.read_text())[name.split("-")[1]]:
            bot.observe(line, villain)


class Normal(App):
    """A candidate in a match. deep01 starts each history with an empty memory."""

    def __init__(self, name: str):
        super().__init__()
        self.name, self.bot = name, load(name)
        self.memory = name != "price01"
        self.start(0)

    def files(self):
        return files(self.name)

    def start(self, seed):
        super().start(seed)
        if self.memory:
            remember(self.bot, self.name)

    def mix(self, s):
        return self.bot.decide(s, "calibrated")

    def finish(self, history, seat, number):
        if self.memory and "-" not in self.name:
            self.bot.observe("/".join(h.token for h in history), 1-seat)
            if self.bot.profile.n != number:
                raise RuntimeError("deep01 has the memory of another history")


# ------------------------------------------------------------------ answers for many hands
class RangeCandidate(RangeApp):
    """The same steps as the original decide(), one public state and many hands."""

    def __init__(self, name: str):
        check_model()
        super().__init__()
        bot = load(name)
        if name != "price01":
            remember(bot, name)
        self.name, self.special, self.adaptive, self.cycle, self.price = name, None, None, None, bot
        if name != "price01":
            self.special, self.adaptive = bot, bot.base
            self.cycle, self.price = bot.base.base, bot.base.base.base

    def files(self):
        return files(self.name)

    def finish(self, history, seat, number):
        """The memory is fixed during a probe match."""

    @contextmanager
    def one_hand(self, s, holes):
        """Yields a function that sets the current hand. The original code then reads its
        exact river check from the table of this board."""
        table = self.river(s.board) if s.street == 3 else None
        now = [None]
        with (patch.object(riverlab, "equity_cards", lambda hole, board: (hole, board)),
              patch.object(riverlab, "cannot_lose", lambda *_: table[frozenset(holes[now[0]])][1])):
            yield lambda i: now.__setitem__(0, i)

    @staticmethod
    def rows(vector, columns, count):
        """Repeat one feature row and replace the columns that depend on the hand."""
        x = np.tile(np.asarray(vector, dtype=np.float64), (count, 1))
        for j, values in columns.items():
            x[:, j] = values
        return torch.tensor(x, dtype=torch.float32)

    @staticmethod
    def log_odds(raw):
        return np.log((raw+.003)/(1.003-raw))

    @staticmethod
    def finite(values):
        if not torch.isfinite(values).all():
            raise ValueError("Bad network estimate")
        return values

    def limp(self, s, holes):
        """The three networks for limped pots, or None when they do not know the line."""
        found = {}

        def keep(line, node):
            found.update(line=line, node=node)
            return np.zeros((1, 10), dtype=np.float32)
        with patch.object(limp_train, "features", keep):
            hunl_paired.live_features(replace(s, hole_own=holes[0]))
        if not found:
            return None
        n = len(s.legal)
        hands = [dict(combo="".join(h), strategy=[0]*n, evs=[0]*n) for h in holes]
        x = torch.from_numpy(limp_train.features(found["line"], dict(found["node"], hands=hands))[:, :-9])
        mix = torch.stack([self.finite(m(x)[:, :n]).softmax(1) for m in self.price.models]).mean(0)
        return [dict(zip(s.legal, row, strict=True)) for row in mix.tolist()]

    def first(self, s, holes):
        """hunl_paired.Candidate.decide with the arm "trained"."""
        out = [None]*len(holes)
        if not s.street:
            tokens = [a.token for a in s.history]
            if not tokens or tokens[0] == "call":
                for i, hole in enumerate(holes):
                    p = self.price.tree.strategy_for(tokens, hole, s.legal)
                    if p and all(x is not None for x in p.values()) and abs(sum(p.values())-1) < 1e-6:
                        out[i] = p, "new_preflop"
        else:
            mixes = self.limp(s, holes)
            if mixes:
                return [(mix, "new_postflop") for mix in mixes]
        rest = [i for i, x in enumerate(out) if x is None]
        if rest:
            for i, answer in zip(rest, super().decisions(s, [holes[i] for i in rest])):
                out[i] = answer
        return out

    @torch.inference_mode()
    def decisions(self, s, holes):
        holes = [tuple(h) for h in holes]
        out = self.first(s, holes)
        if not s.street:
            return out
        some = replace(s, hole_own=holes[0])
        raw = self.equities(s.board, holes)
        with self.one_hand(s, holes) as use:
            if s.bounds.call_add:
                x = self.rows(encode(some, .5), {0: self.log_odds(raw)}, len(holes))
                fair = self.finite(self.price.cal(x)).sigmoid().tolist()
                for i, (_, label) in enumerate(out):
                    if label == "Equity fallback":
                        use(i)
                        out[i] = price_test.response(some, fair[i]), "price_model"
            if self.cycle:
                out = self.learned(s, some, holes, raw, out, use)
        return out

    def learned(self, s, some, holes, raw, out, use):
        """Challenger, Adaptive and Specialist, in this order."""
        options = cycle_policy.choices(s)
        if not any(options[1:]):
            return out
        group, count = cycle_policy.category(s), len(holes)
        depends = {0: self.log_odds(raw), 13: raw, 14: raw**2}
        with patch.object(riverlab, "random_hand_equity", lambda *_: .5):
            plain = cycle_policy.features(some, options)
            line = patterns.inputs(some, options)

        def adjust(i, predicted, group):
            use(i)
            return cycle_policy.adjusted(some, out[i][0], options, predicted, group)
        if group:
            predicted = self.finite(self.cycle.net(self.rows(plain, depends, count))).tolist()
            for i in range(count):
                mix, strength = adjust(i, predicted[i], group)
                out[i] = mix, "cycle_"+group if strength else out[i][1]
        profile = self.adaptive.profile
        if profile.n < 4:
            return out
        group = group or "early_free"
        line = line+profile.vector()
        predicted = self.finite(self.adaptive.model(self.rows(line, depends, count))).tolist()
        reliability = profile.n/(12+profile.n)
        for i in range(count):
            p, label = out[i]
            better, _ = adjust(i, predicted[i], group)
            mix = {k: p.get(k, 0.)+reliability*(better.get(k, 0.)-p.get(k, 0.)) for k in dict.fromkeys([*p, *better])}
            out[i] = mix, "adapt_"+group if sum(abs(v-p.get(k, 0.)) for k, v in mix.items()) > .0001 else label
        scale = s.pot+s.bounds.call_add
        if scale < large_pot.MIN_POT:
            return out
        line = line+list(map(float, large_pot.extra("/".join(h.token for h in s.history), s.seat, scale)))
        predicted = self.finite(self.special.net(self.rows(line, depends, count))).tolist()
        closing = options[1] and (s.street == 3 or not options[2] and s.stacks[s.seat] == s.bounds.call_add)
        amount = .85 if scale >= large_pot.BIG_POT else .55
        for i in range(count):
            call, more, logit = predicted[i]
            if closing:
                call = 1/(1+np.exp(-max(-35, min(35, logit)))) - s.bounds.call_add/scale
            p = out[i][0]
            q, weight = adjust(i, [float(call), more, logit], group)
            if weight:
                out[i] = ({k: (1-amount)*p.get(k, 0.)+amount*q.get(k, 0.) for k in dict.fromkeys([*p, *q])},
                          "large_"+group)
        return out


# ------------------------------------------------------------------ memories and proofs
def save(name, result):
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS/f"{name}.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))


def make_memories():
    """The first 50 hands of one history in the saved deep01 matches of 29 December. No new hand
    is played. Only the public moves are kept, never a result."""
    if MEMORY_FILE.exists():
        raise SystemExit("The memories exist. They are fixed.")
    out = {}
    for name, opponent in MEMORIES.items():
        rows = json.loads((large_pot.ROOT/f"large/{opponent}/block000.json").read_text())["rows"][0::2][:MEMORY_HANDS]
        if [r["prior_hands"] for r in rows] != list(range(MEMORY_HANDS)):
            raise ValueError("These hands are not one history")
        out[name] = [[r["actions"], 1-r["seat"]] for r in rows]
    MEMORY_FILE.write_text(json.dumps(out, indent=0)+"\n", newline="\n")
    print("Saved", MEMORY_FILE)


SAVED = {"price01": "cycle01/benchmark/{}", "deep01": "deep01/large/{}"}


def replay(name: str, decisions: int = 5000) -> dict:
    """Ask the loaded bot again at every decision of saved matches: the same move and label?"""
    bot, count, wrong, labels = Normal(name), Counter(), [], Counter()
    try:
        for opponent in ("cfr", "wiz"):
            for path in sorted((core.ROOT/"data/candidates"/SAVED[name].format(opponent)).glob("block*.json")):
                if count[opponent] >= decisions/2:
                    break
                rows = json.loads(path.read_text())["rows"]
                for leg in (0, 1):
                    bot.start(0)
                    for number, row in enumerate(rows[leg::2], 1):
                        seat, seen = row["seat"], Counter()
                        game = Hand(make_deal(*map(int, row["deal"].split(":"))), core.STACK, V1G,
                                    action_key=f"hunl01/{row['deal']}/{seat}")
                        for token in row["actions"].split("/"):
                            if game.actor == seat:
                                got, label = bot.act(game.snapshot(seat), game.rng_u())
                                seen[label] += 1
                                count[opponent] += 1
                                if got != token:
                                    wrong.append(dict(deal=row["deal"], seat=seat, saved=token, now=got))
                            game.apply(token)
                        if seen != {k: v for k, v in row["sources"].items() if not k.startswith("opponent/")}:
                            wrong.append(dict(deal=row["deal"], seat=seat, saved=row["sources"], now=dict(seen)))
                        labels += seen
                        bot.finish(game.history, seat, number)
    finally:
        bot.close()
    return dict(bot=name, decisions=dict(count), different=len(wrong), examples=wrong[:5],
                labels=dict(labels.most_common()), passed=not wrong and sum(count.values()) >= decisions)


def same_range(name: str, count: int = 10_000, seed: int = 0) -> dict:
    """The answers for many hands against the original code, one hand at a time."""
    many, one = RangeCandidate(name), Normal(name)
    try:
        result = probe.equality(name, many, count, seed, others=2, answer=one.mix)
    finally:
        one.close()
    return dict(result, passed=result["different"] == 0 and result["decisions"] >= count)


def same_exploit(name: str, count: int = 5000) -> dict:
    """The exploit players in a fresh process, and here with a candidate loaded and used."""
    from strength import fresh, opponents
    path = RESULTS/f"fresh-{name}.json"
    RESULTS.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "strength.fresh", str(path), str(count)], cwd=core.ROOT, check=True)
    want = json.loads(path.read_text())
    bot, players, different = Normal(name), {n: opponents.make(n) for n in opponents.EXPLOIT}, 0
    try:
        for (player, s, u), right in zip(fresh.questions(count), want, strict=True):
            bot.act(s, u)
            different += fresh.answer(players[player], s, u) != right
    finally:
        for player in (bot, *players.values()):
            player.close()
    return dict(bot=name, decisions=count, different=different, passed=not different)


def play(kind: str) -> None:
    """Start the light runner in its own process. A worker imports the main module of its parent
    before it can record files, so this module must not be that main module."""
    plan = frozen(kind)
    command = [sys.executable, "-m", "strength.runner", "--name", plan["name"], "--run-key", plan["run_key"],
               "--split", plan["split"], "--blocks", str(plan["blocks"]), "--arms", *plan["arms"],
               "--opponents", *plan["opponents"]]
    if plan["registry"]:
        command += ["--registry", plan["registry"]]
    subprocess.run(command, cwd=core.ROOT, check=True)
    check_frozen(kind)


def frozen(kind: str) -> dict:
    """The arguments of one of the three runs of step 4. They are fixed in STRENGTH_TESTS.md."""
    from strength import report, weakness
    plan = dict(name=f"step4-{kind}", run_key=f"step4-{kind}", split="validation")
    if kind == "probe":
        return dict(plan, arms=["app", *NAMES], opponents=["probe"], blocks=weakness.BLOCKS, registry=weakness.REGISTRY)
    needed = report.NEEDED[dict(match="development", exploit="exploit")[kind]]
    return dict(plan, arms=["app", "price01", "deep01"], opponents=list(needed), blocks=500, registry=None)


def check_frozen(kind: str) -> None:
    from strength import report, runner
    want = frozen(kind)
    want.update(arms=runner.labels(want["arms"]), opponents=runner.labels(want["opponents"]), count=core.DEALS, repeat_of=None)
    if runner.read_json(core.OUT/want["name"]/"plan.json")["plan"] != want:
        raise report.Rejected(f"{want['name']} does not have the frozen plan")


def choose() -> dict:
    """Section 2 of the rules. It reads the verdicts that report.py makes from the three runs."""
    from strength import report, stats
    for kind in ("match", "exploit", "probe"):
        check_frozen(kind)
    run = core.OUT/"step4-match"
    plan, rows = report.load(run)
    passed = {}
    for name in report.CANDIDATES:
        found = report.report(run, "development", "app", name, core.OUT/"step4-probe", core.OUT/"step4-exploit")
        if found["not_judged"] or found["passed"] is None:
            raise report.Rejected(f"{name} has no verdict")
        passed[name] = found["passed"]
        for kind in ("json", "md"):
            (run/f"report.{kind}").replace(run/f"report-{name}.{kind}")
    over = {o: stats.paired(report._values(plan, rows, o, "price01"), report._values(plan, rows, o, "deep01"))
            for o in plan["opponents"]}
    return dict(passed=passed, deep01_over_price01=stats.measure(stats.across(over)),
                choice=stats.choose(passed["price01"], passed["deep01"], over))


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m strength.candidates")
    p.add_argument("command", choices=("memories", "replay", "range", "exploit", "speed", "play", "choose"))
    p.add_argument("bot", nargs="?", help="a bot, or match, exploit or probe for play")
    p.add_argument("--count", type=int)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args(argv)
    torch.set_num_threads(1)
    more = {} if a.count is None else dict(count=a.count)
    if a.command == "memories":
        make_memories()
    elif a.command == "choose":
        save("choice", choose())
    elif a.command == "play":
        play(a.bot)
    elif a.command == "replay":
        save(f"replay-{a.bot}", replay(a.bot))
    elif a.command == "range":
        save(f"range-{a.bot}-{a.seed}", same_range(a.bot, seed=a.seed, **more))
    elif a.command == "exploit":
        save(f"exploit-{a.bot}", same_exploit(a.bot, **more))
    else:
        save(f"speed-{a.bot}", probe.speed(a.bot, RangeCandidate(a.bot), a.count or 60, seed=7, seconds=100))


if __name__ == "__main__":
    main()
