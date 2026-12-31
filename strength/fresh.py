"""Answers of the exploit players in a process that never loads candidate code.

    python -m strength.fresh <file> <count>

strength.candidates starts this and compares the answers with its own process.
"""
import json
from pathlib import Path
import random
import sys


def questions(count, seed=5):
    """(exploit player, state, random number), always in the same order."""
    from strength import opponents, probe
    states, rng = probe.random_states(seed), random.Random(seed)
    for _ in range(count):
        yield rng.choice(opponents.EXPLOIT), next(states), rng.random()


def answer(player, s, u):
    return json.loads(json.dumps([player.mix(s), player.act(s, u)]))


def main(path, count):
    from strength import opponents
    players = {n: opponents.make(n) for n in opponents.EXPLOIT}
    out = [answer(players[name], s, u) for name, s, u in questions(int(count))]
    loaded = [m for m in sys.modules if m in ("strength.candidates", "learning.large_pot", "learning.patterns",
                                              "learning.cycle_policy", "learning.price_model", "eval.price_test")]
    if loaded:
        raise RuntimeError(f"Candidate code is loaded: {loaded}")
    Path(path).write_text(json.dumps(out))


if __name__ == "__main__":
    main(*sys.argv[1:])
