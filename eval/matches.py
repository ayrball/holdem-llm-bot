"""Duplicate-deal benchmark for the released ensemble and its original member.

Use synthetic validation flops only. Each policy receives the same private cards,
action draws and opponents. Store raw paired outcomes, not just the two means.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import math
from pathlib import Path

import numpy as np

from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from learning import portable, strategy
from oracle.clean_data import flop_class, split_for
from riverlab import decide, pick

PROFILES = ("passive", "open_call", "pressure", "custom")


def validation_deals(seed, count):
    if not 0 <= seed < 2**64 or count < 1:
        raise ValueError("Invalid deal seed or count")
    index = 0
    while count:
        deal = make_deal(seed, index)
        group = flop_class("".join(deal.flop))
        if split_for(group) == "validation":
            yield deal
            count -= 1
        index += 1


def original(s):
    """Use the unchanged first network in the installed portable weights."""
    features = strategy.snapshot_features(s)
    if features is None:
        return None
    logits = portable.scores(features, portable.layers()[0])[:len(s.legal)]
    w = [math.exp(v-max(logits)) for v in logits]
    return {k:v/sum(w) for k,v in zip(s.legal,w,strict=True)}


def scripted(s, profile):
    if profile not in PROFILES:
        raise ValueError("Unknown script")
    passive = "check" if "check" in s.legal else "call"
    if profile == "passive":
        return passive
    if not s.history:
        return "raise:250"
    if profile == "open_call":
        return passive
    if profile == "pressure":
        if s.street == 0 and len(s.history) == 1 and "raise:875" in s.legal:
            return "raise:875"
        if s.street and not s.bounds.call_add:
            bets = [t for t in s.legal if t.startswith("bet:")]
            if bets:
                return bets[-1]
    elif s.street and not s.bounds.call_add and s.bounds.agg_min_to is not None:
        amount = max(s.bounds.agg_min_to, s.pot//2)
        if amount < s.bounds.agg_max_to:
            return f"bet:{amount}"
    return passive


def opening(history):
    tokens = [a.token for a in history if a.street == 0]
    if tokens[-1] == "fold":
        return "preflop_fold"
    if tokens[0] == "call":
        return "limped"
    if tokens == ["raise:250", "call"]:
        return "single_raise"
    if tokens == ["raise:250", "raise:875", "call"]:
        return "three_bet"
    return "other"


def leg(deal, seat, profile, policy, decisions):
    game = Hand(deal, 20000, V1G, action_key=f"validation-v1-{deal.deal_key}-{seat}")
    sources = Counter()
    while not game.over:
        s = game.snapshot(game.actor)
        if s.seat == seat:
            # The cache belongs to one deal. History determines visible state.
            key = (seat, policy, game.canon_prefix())
            if key not in decisions:
                mix, source, _ = decide(s, postflop=policy)
                decisions[key] = pick(mix, game.rng_u()), source
            token, source = decisions[key]
            if token not in s.legal:
                raise ValueError("Illegal policy action")
            sources[source] += 1
        else:
            token = scripted(s, profile)
        game.apply(token)
    if sum(game.payoffs()) or sum(game.state.stacks) != 40000:
        raise ValueError("Chip conservation failure")
    return dict(chips=game.payoffs()[seat], sources=sources, opening=opening(game.history),
                tokens=game.canon_prefix())


def play(deal):
    group = flop_class("".join(deal.flop))
    if split_for(group) != "validation":
        raise ValueError("Only validation flops can be used")
    cache = {}
    records = []
    for profile in PROFILES:
        for seat in (0,1):
            before = leg(deal,seat,profile,original,cache)
            after = leg(deal,seat,profile,strategy.policy,cache)
            if before["opening"] != after["opening"]:
                raise ValueError("Preflop strategies must match")
            records.append(dict(deal=deal.deal_key, group=group, profile=profile, seat=seat,
                                before=before, after=after, delta=after["chips"]-before["chips"]))
    return records


def estimate(rows):
    # 100 chips per BB, so mean chips per hand equals BB/100. Resample whole
    # flop classes, preserving all deals, seat swaps and scripts within them.
    clusters = defaultdict(list)
    sources = Counter()
    for row in rows:
        clusters[row["group"]].append(row["delta"])
        sources.update(row["after"]["sources"])
    sums = np.array([sum(x) for x in clusters.values()],dtype=float)
    sizes = np.array([len(x) for x in clusters.values()])
    interval = None
    if len(clusters) >= 2:
        rng = np.random.default_rng(9187)
        # Batch draws to keep memory bounded for large simulations.
        samples = []
        for _ in range(100):
            ids = rng.integers(len(sizes),size=(100,len(sizes)))
            samples.extend(sums[ids].sum(1) / sizes[ids].sum(1))
        interval = np.quantile(samples,[.025,.975]).tolist()
    return dict(hands=len(rows), flop_groups=len(clusters), changed_lines=sum(
        r["before"]["tokens"] != r["after"]["tokens"] for r in rows),
        original_bb100=sum(r["before"]["chips"] for r in rows)/len(rows),
        released_bb100=sum(r["after"]["chips"] for r in rows)/len(rows),
        paired_delta_bb100=float(sums.sum()/len(rows)), cluster_interval95=interval,
        decisions=sources, fallback_share=sources["Equity fallback"]/max(1,sources.total()))


def summarize(rows):
    def group_by(key):
        groups = defaultdict(list)
        for row in rows:
            groups[key(row)].append(row)
        return {k:estimate(g) for k,g in groups.items()}
    return dict(overall=estimate(rows), profiles=group_by(lambda r:r["profile"]),
                openings=group_by(lambda r:r["after"]["opening"]))


def run(seed, deals, workers, destination):
    if workers < 1 or deals < 2 or not portable.WEIGHTS.is_file():
        raise ValueError("Need portable weights, at least two deals and one worker")
    digest = sha256(portable.WEIGHTS.read_bytes()).hexdigest()
    destination.mkdir(parents=True,exist_ok=False)
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool, (destination/"pairs.jsonl").open("x") as out:
        for i,legs in enumerate(pool.map(play,validation_deals(seed,deals)),1):
            for leg_row in legs:
                out.write(json.dumps(leg_row)+"\n")
            rows.extend(legs)
            if i%32 == 0:
                print(i,"deals completed",flush=True)
    if sha256(portable.WEIGHTS.read_bytes()).hexdigest()!=digest:
        raise RuntimeError("Weights changed during comparison")
    report = dict(seed=seed,deals=deals,weights=digest,**summarize(rows))
    (destination/"summary.json").write_text(json.dumps(report,indent=2))
    print(report["overall"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deals",type=int,default=256)
    parser.add_argument("--seed",type=int,default=1684)
    parser.add_argument("--workers",type=int,default=4)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    run(args.seed,args.deals,args.workers,args.out)
