"""Local duplicate-seat matches against three upstream PyPokerEngine players."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import json
from pathlib import Path
import random
import subprocess
import sys

import numpy as np

from engine.hand import Hand
from engine.menus import V1G
from eval.matches import validation_deals
from learning.portable import WEIGHTS
from oracle.clean_data import flop_class, split_for
from oracle.precompute import sha256
from riverlab import decide, pick

UPSTREAM = Path(__file__).resolve().parents[1]/"data/validation/PyPokerEngine"
REVISION = "a52a048a15da276005eca4acae96fb6eeb4dc034"
PROFILES = ("FishPlayer", "HonestPlayer", "RandomPlayer")


@lru_cache(maxsize=1)
def players():
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=UPSTREAM, text=True).strip()
    if revision != REVISION or subprocess.check_output(["git", "status", "--porcelain"], cwd=UPSTREAM):
        raise ValueError("Need the clean pinned PyPokerEngine checkout")
    sys.path.insert(0, str(UPSTREAM))
    from examples.players.fish_player import FishPlayer
    from examples.players.honest_player import HonestPlayer
    from examples.players.random_player import RandomPlayer
    return {cls.__name__:cls for cls in (FishPlayer, HonestPlayer, RandomPlayer)}


def opponent(s, player):
    b = s.bounds
    def cards(seq):
        return [c[1].upper()+c[0] for c in seq]
    actions = [dict(action="fold", amount=0), dict(action="call", amount=s.bets[s.seat]+b.call_add),
               dict(action="raise", amount={"min":b.agg_min_to or -1, "max":b.agg_max_to or -1})]
    verb, amount = player.declare_action(actions, cards(s.hole_own), dict(community_card=cards(s.board)))
    if verb == "fold" and b.can_fold:
        return "fold", None
    if verb == "raise" and b.agg_min_to is not None:
        kind = "raise" if not s.street or b.call_add else "bet"
        return f"{'allin' if amount == b.agg_max_to else kind}:{amount}", None
    if verb not in ("call", "fold", "raise"):
        raise ValueError("Invalid player action")
    # PokerKit forbids folding when checking is free. A closed raise
    # opportunity also needs a legal passive response.
    return ("check" if b.can_check else "call"), (verb if verb != "call" else None)


def play(deal):
    group = flop_class("".join(deal.flop))
    if split_for(group) != "validation":
        raise ValueError("Expected validation board")
    rows = []
    for profile in PROFILES:
        for seat in (0,1):
            key = f"external-v1-{deal.deal_key}-{seat}"
            random.seed(key + profile)
            game = Hand(deal, 20000, V1G, action_key=key)
            rival = players()[profile]()
            rival.receive_game_start_message({"player_num":2})
            sources, adjusted = Counter(), Counter()
            while not game.over:
                s = game.snapshot(game.actor)
                if s.seat == seat:
                    mix, source, _ = decide(s)
                    token = pick(mix, game.rng_u())
                    if token not in s.legal:
                        raise ValueError("Illegal bot action")
                    sources[source] += 1
                else:
                    token, changed = opponent(s, rival)
                    if changed:
                        adjusted[changed] += 1
                game.apply(token)
            if sum(game.payoffs()) != 0 or sum(game.state.stacks) != 40000:
                raise ValueError("Chip conservation error")
            rows.append(dict(deal=deal.deal_key, group=group, seat=seat, opponent=profile,
                             chips=game.payoffs()[seat], actions=game.canon_prefix(),
                             sources=sources, adjusted=adjusted))
    return rows


def stats(rows):
    totals, counts, adjusted, sources = Counter(), Counter(), Counter(), Counter()
    for r in rows:
        totals[r["group"]] += r["chips"]
        counts[r["group"]] += 1
        adjusted.update(r["adjusted"])
        sources.update(r["sources"])
    values = np.array(list(totals.values()))
    sizes = np.array([counts[k] for k in totals])
    ci = None
    if len(sizes) > 1:
        draws = np.random.default_rng(8835).integers(len(sizes), size=(10000,len(sizes)))
        ci = np.quantile(values[draws].sum(1)/sizes[draws].sum(1), [.025,.975]).tolist()
    return dict(hands=len(rows), chips=totals.total(), bb100=totals.total()/len(rows),
                interval95=ci, groups=len(counts), adjusted=adjusted, sources=sources)


def run(folder, count, workers, seed):
    players()
    digest = sha256(WEIGHTS)
    folder.mkdir(parents=True, exist_ok=False)
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool, (folder/"hands.jsonl").open("x") as out:
        for legs in pool.map(play, validation_deals(seed, count)):
            for r in legs:
                out.write(json.dumps(r)+"\n")
            out.flush()
            rows.extend(legs)
    if sha256(WEIGHTS) != digest:
        raise ValueError("Weights changed")
    report = dict(seed=seed, revision=REVISION, weights=digest,
                  results={k:stats([r for r in rows if r["opponent"] == k]) for k in PROFILES})
    (folder/"summary.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--deals", type=int, default=256)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--seed", type=int, default=84613)
    a = p.parse_args()
    run(a.out, a.deals, a.workers, a.seed)
