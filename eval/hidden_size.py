"""Hide one solved flop bet size at a time, using validation boards only.

The frozen model sees the remaining bet. Score the probability transfer on the
hidden size's own solver menu. This historical masked menu can only shove when
raising here. Its probabilities are compared by action class, never by EV.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random

import numpy as np

from engine.cards import parse_cards
from engine.hand import Hand
from engine.menus import V1G
from eval.calibration import checked_path
from eval.live_replay import OPENINGS, expected_menu, game_for
from learning import strategy
from learning.portable import WEIGHTS
from oracle.clean_data import hand_error
from oracle.decision import replay
from riverlab import decide, fallback

SEED = 3472
FRACTIONS = ("33", "75")
METRICS = ("gap_pot", "tv", "fold_error", "call_error", "raise_error")


def solved_sizes(root, record):
    run = record["run"]
    nodes = {}
    with gzip.open(checked_path(root, record)) as f:
        for line in f:
            node = json.loads(line)
            if node["street"]:
                break
            path = [a["index"] for a in node["path"]]
            if path not in ([0, 1], [0, 2]):
                continue
            tree = replay(node, run["pot"], run["stack"], set(parse_cards(run["board"])))
            game = game_for(node, run)
            s = game.snapshot(game.actor)
            if (tree != game.tree or s.seat != 0 or s.street != 1 or s.legal != expected_menu(tree, s)
                    or tuple(t.split(":")[0] for t in s.legal) != ("fold", "call", "raise")):
                raise ValueError("Unexpected solver response menu")
            size = FRACTIONS[path[1]-1]
            hands = {h["combo"]: h for h in node["hands"]}
            if size in nodes or len(hands) != len(node["hands"]):
                raise ValueError("Duplicate decision or hand")
            nodes[size] = (game, hands, node["pot"])
    if set(nodes) != set(FRACTIONS):
        raise ValueError("Both solved sizes are required")
    return nodes


def mask_bet(game, pot, keep):
    """Remove the target option before replaying either bet in PokerKit."""
    ip = V1G.ip
    menu = replace(V1G, ip=(replace(ip[0], bet=(keep,)), *ip[1:]))
    masked = Hand(game.deal, 20000, menu)
    for t in (*OPENINGS[pot], "check", game.history[-1].token):
        masked.apply(t)
    return masked.snapshot(masked.actor)


def check_pair(source, target, live):
    for field in ("seat", "board", "street", "stack_chips"):
        if getattr(source, field) != getattr(target, field):
            raise ValueError("Unmatched source and target")
    if (source.history[:-1] != target.history[:-1] or source.history[-1].tree_token is None
            or source.bounds.call_add == target.bounds.call_add or live.history[-1].tree_token is not None):
        raise ValueError("Missing or incorrect bet mask")
    for field in ("seat", "board", "street", "pot", "stacks", "bets", "bounds", "hole_own"):
        if getattr(target, field) != getattr(live, field):
            raise ValueError("Mask changed the price or legal bounds")
    for s, kind in ((source,"raise"), (target,"raise"), (live,"allin")):
        if tuple(t.split(":")[0] for t in s.legal) != ("fold","call",kind):
            raise ValueError("Unexpected response actions")
        total = int(s.legal[-1].split(":")[1])
        if not s.bounds.agg_min_to <= total <= s.bounds.agg_max_to:
            raise ValueError("Illegal response size")


def vector(s, decision, expected):
    mix, source, _ = decision
    p = [mix[t] for t in s.legal]
    if (source != expected or set(mix) != set(s.legal) or not math.isclose(sum(p), 1., abs_tol=1e-6)
            or not all(0 <= v <= 1 for v in p)):
        raise ValueError("Invalid policy")
    return p


def score(p, hand, pot):
    ev = hand["evs"]
    diff = [abs(a-b) for a,b in zip(p,hand["strategy"],strict=True)]
    return [sum(a*(max(ev)-v) for a,v in zip(p,ev,strict=True))/pot, sum(diff)/2, *diff]


def evaluate(case):
    root, record, limit = case
    nodes = solved_sizes(root, record)
    pot = record["run"]["pot"]
    common = sorted(set(nodes["33"][1]).intersection(nodes["75"][1]))
    if not common:
        raise ValueError("No common hands")
    chosen = Random(f"{SEED}-{record['file']}").sample(common, min(limit, len(common)))
    results = []
    for keep, hide in (FRACTIONS, FRACTIONS[::-1]):
        base = nodes[keep][0]
        exact, labels, solver_pot = nodes[hide]
        source = mask_bet(base, pot, keep)
        target = exact.snapshot(exact.actor)
        live = mask_bet(exact, pot, keep)
        check_pair(source, target, live)
        for combo in chosen:
            hole = tuple(parse_cards(combo))
            seen, benchmark, masked = [replace(s, hole_own=hole) for s in (source,target,live)]
            # Only the other size enters the model. Preserve the actual call
            # price for both fallback arms. Solver labels enter scoring below.
            transfer = vector(seen, decide(seen), "Strategy model")
            control = vector(benchmark, fallback(benchmark), "Equity fallback")
            actual = vector(masked, decide(masked), "Equity fallback")
            hand = labels[combo]
            if hand_error(hand, set(target.board), 3):
                raise ValueError("Invalid solver hand")
            results.append(dict(file=record["file"], group=record["flop_class"], combo=combo,
                    starting_pot=pot, hide=hide, keep=keep, solver_pot=solver_pot,
                    call=target.bounds.call_add, pot=target.pot,
                    bounds=[target.bounds.agg_min_to,target.bounds.agg_max_to],
                    source_raise=source.legal[-1], target_raise=target.legal[-1], live_raise=live.legal[-1],
                    solver=hand["strategy"], transfer=transfer, control=control, live=actual,
                    baseline=score(control,hand,solver_pot), candidate=score(transfer,hand,solver_pot),
                    live_grouped_tv=sum(abs(a-b) for a,b in zip(actual,hand["strategy"],strict=True))/2))
    return results


def summarize(rows):
    groups = sorted({r["group"] for r in rows})
    if len(groups) < 2:
        raise ValueError("Need multiple validation flop classes")
    before = np.array([r["baseline"] for r in rows])
    after = np.array([r["candidate"] for r in rows])
    delta = after-before
    keys = np.array([r["group"] for r in rows])
    sums = np.stack([delta[keys==g].sum(0) for g in groups])
    sizes = np.array([(keys==g).sum() for g in groups])
    ids = np.random.default_rng(SEED).integers(len(groups),size=(10000,len(groups)))
    draws = sums[ids].sum(1)/sizes[ids].sum(1)[:,None]
    lo, hi = np.quantile(draws,[.025,.975],axis=0)
    def mapping(values):
        return dict(zip(METRICS, values.tolist(), strict=True))
    return dict(rows=len(rows), groups=len(groups), baseline=mapping(before.mean(0)),
                candidate=mapping(after.mean(0)), delta=mapping(delta.mean(0)),
                lower=mapping(lo), upper=mapping(hi),
                live_grouped_tv=float(np.mean([r["live_grouped_tv"] for r in rows])))


def report(rows):
    overall = summarize(rows)
    slices = {}
    for pot in OPENINGS:
        for size in FRACTIONS:
            subset = [r for r in rows if r["starting_pot"]==pot and r["hide"]==size]
            slices[f"{pot}_hide_{size}"] = summarize(subset)
    # Exclude any direction with worse EV gap or probability error.
    passed = all(overall["upper"][k] < 0 for k in ("gap_pot","tv")) and all(
        cell["delta"][k] <= 0 for cell in slices.values() for k in METRICS)
    return dict(overall=overall, by_pot_and_hidden_size=slices, passes_screen=passed)


def run(out, workers, limit):
    root = strategy.ROOT / "clean"
    manifest = (root / "validation/manifest.jsonl").read_bytes()
    records = list(map(json.loads, manifest.splitlines()))
    paths = [checked_path(root, r) for r in records]
    if limit < 1 or not paths or len(set(paths)) != len(paths):
        raise ValueError("Invalid sample or duplicate file")
    digest = sha256(WEIGHTS.read_bytes()).hexdigest()
    out.mkdir(parents=True,exist_ok=False)
    rows = []
    with (out/"pairs.jsonl").open("x") as f, ProcessPoolExecutor(max_workers=workers) as pool:
        for results in pool.map(evaluate, ((root,r,limit) for r in records)):
            rows.extend(results)
            for row in results:
                f.write(json.dumps(row,allow_nan=False)+"\n")
    if digest != sha256(WEIGHTS.read_bytes()).hexdigest():
        raise ValueError("Installed weights changed during evaluation")
    result = dict(split="validation",seed=SEED,limit=limit,weights=digest,
                  manifest=sha256(manifest).hexdigest(), **report(rows))
    (out/"summary.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    print(result["passes_screen"],result["overall"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--limit", type=int, default=96)
    run(**vars(parser.parse_args()))
