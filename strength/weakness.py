"""Probe matches: how much each bot loses to the weakness probe (STRENGTH_TESTS.md, sections 5 and 6).

    python -m strength.weakness play --name probe-pilot01 --run-key probe-pilot01 --bots app rehearsal --blocks 30
    python -m strength.weakness size data/strength/probe-pilot01

The normal runner plays the matches, so they have the same checks for deals, files and payoffs.
A block value is the mean loss per hand of the bot, in chips (equal to BB/100).
"""
from __future__ import annotations

import argparse
import math

from strength import report, runner, stats

BLOCKS = 200         # the fixed number of blocks for the alarm, from the pilot of 31 December 2026
SPLIT = "validation"
POWER = 1.2816       # 90% chance
WORSE = 1.5          # the alarm must find a bot that loses 1.5 times as much as the app bot
REGISTRY = "strength.weakness"
_bot = None          # the bot of this process. The probe asks it what it would do with every hand.


def _rehearsal():
    from strength.bots import BLEND
    from strength.probe import RangeApp

    class RangeRehearsal(RangeApp):
        """strength.bots.Rehearsal for many hands: 80% the app bot and 20% "call or check"."""
        name = "rehearsal"

        def decisions(self, s, holes):
            passive, out = "check" if s.bounds.can_check else "call", []
            for mix, label in super().decisions(s, holes):
                mix = {token: (1-BLEND)*p for token, p in mix.items()}
                mix[passive] = mix.get(passive, 0.) + BLEND
                out.append((mix, label))
            return out

    return RangeRehearsal()


def make_bot(name: str):
    global _bot
    from strength.bots import check_model
    from strength.probe import RangeApp
    check_model()
    if name.split("-")[0] in report.CANDIDATES:
        from strength.candidates import RangeCandidate
        _bot = RangeCandidate(name)
    elif name in ("app", "app-copy", "rehearsal"):
        _bot = _rehearsal() if name == "rehearsal" else RangeApp()
    else:
        raise ValueError(f"Unknown bot {name!r}")
    return _bot


def make_rival(name: str):
    from strength.probe import Probe
    if name != "probe" or _bot is None:
        raise ValueError("The only opponent here is the probe, and it needs the bot first")
    return Probe(_bot)


def play(name, run_key, bots, blocks, workers=runner.MAX_WORKERS, **more) -> dict:
    return runner.run(name, run_key, SPLIT, bots, ["probe"], blocks, workers, registry=REGISTRY, **more)


def losses(run) -> tuple[dict, dict]:
    """(plan, {arm: {block: chips lost per hand}}), after every check of the report tool."""
    plan, rows = report.load(run)
    if plan["registry"] != REGISTRY or plan["split"] != SPLIT:
        raise report.Rejected("This is not a run of probe matches")
    return plan, {arm: {b: -sum(h["chips"] for h in rows["probe", arm, b])/len(rows["probe", arm, b])
                        for b in range(plan["blocks"])} for arm in plan["arms"]}


def versions(name: str) -> tuple:
    """deep01 changes with its memory, so the probe plays it with three fixed ones (section 6)."""
    return ("deep01", "deep01-cfr50", "deep01-wiz50") if name == "deep01" else (name,)


def faults(plan: dict) -> list[str]:
    """Why a run of probe matches cannot be judged. The runner asks this before the first hand."""
    checks = [(plan["blocks"] == BLOCKS, f"it needs {BLOCKS} blocks"), (plan["count"] == 100, "it needs 100 deals"),
              (plan["split"] == SPLIT, f"it needs {SPLIT} flops"), (plan["repeat_of"] is None, "it is a repeat"),
              (plan["opponents"] == {"probe": "probe"}, "the only opponent must be the probe, with its own name"),
              ("app" in plan["arms"].values(), "there is no app bot"),
              (not any(n.startswith("deep01") for n in plan["arms"].values())
               or set(versions("deep01")) <= set(plan["arms"].values()), "deep01 needs its three memories")]
    return [why for ok, why in checks if not ok]


def rule(run, base: str, candidate: str) -> dict:
    """The probe alarm for step 4. It accepts only a full run with the fixed number of blocks.

    base and candidate are names of bots, not labels.
    """
    plan, table = losses(run)
    label = {name: arm for arm, name in plan["arms"].items()}
    if base not in label or not set(versions(candidate)) <= set(label):
        raise report.Rejected("The probe run has other bots")
    if faults(plan):
        raise report.Rejected(f"The probe run cannot be judged: {'; '.join(faults(plan))}")
    if base != "app":
        raise report.Rejected("The base arm is not the app bot")
    results = {name: stats.probe_rule(table[label[base]], table[label[name]]) for name in versions(candidate)}
    worst = max(results, key=lambda name: results[name]["extra_loss"]["low"])
    return dict(results[worst], version=worst, versions=results)


def size(run, base="app", other="rehearsal") -> dict:
    """Blocks for a 90% chance of an alarm when the other bot loses 1.5 times as much.

    Then the extra loss (other - 1.10*base) is 0.40*loss on average, and its one-sided 95%
    lower limit must be above 0. The spread comes from the measured paired difference. The
    careful number uses the low limit of the loss and the high limit of the spread.
    """
    _, table = losses(run)
    keys = sorted(table[base])
    app = stats.interval([table[base][k] for k in keys])
    extra = stats.interval([table[other][k]-stats.PROBE_MARGIN*table[base][k] for k in keys])
    n = len(keys)

    def blocks(loss, sd):
        if loss <= 0:
            return None
        gap = (WORSE-stats.PROBE_MARGIN)*loss
        enough = lambda k: (stats.t_critical(k-1, stats.ONE_SIDED)+POWER)*sd <= gap*math.sqrt(k)
        low, high = 1, 2
        while not enough(high):
            low, high = high, 2*high
        while high-low > 1:
            middle = (low+high)//2
            low, high = (low, middle) if enough(middle) else (middle, high)
        return high

    # 95% high limit of a spread from n normal values (Wilson-Hilferty form of chi-square).
    low = (n-1)*(1-2/(9*(n-1))-1.6449*math.sqrt(2/(9*(n-1))))**3
    high_sd = extra["sd"]*math.sqrt((n-1)/low)
    return dict(blocks_played=n, app_loss=app, other_loss=stats.interval([table[other][k] for k in keys]),
                difference=stats.interval([table[other][k]-table[base][k] for k in keys]), extra=extra,
                needed=blocks(app["mean"], extra["sd"]), needed_careful=blocks(app["low"], high_sd))


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m strength.weakness", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("play")
    a.add_argument("--name", required=True)
    a.add_argument("--run-key", required=True)
    a.add_argument("--bots", nargs="+", required=True)
    a.add_argument("--blocks", type=int, required=True)
    a.add_argument("--workers", type=int, default=runner.MAX_WORKERS)
    a.add_argument("--count", type=int, default=100)
    b = sub.add_parser("size")
    b.add_argument("run")
    args = p.parse_args(argv)
    if args.command == "play":
        play(args.name, args.run_key, args.bots, args.blocks, args.workers, count=args.count)
    else:
        import json
        print(json.dumps(size(args.run), indent=1))


if __name__ == "__main__":
    main()
