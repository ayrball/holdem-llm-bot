"""Measure changes in the local bot's response to a one-chip wager change.

Only the original paths have solver records. Compare the controller with itself
on adjacent legal wagers. Never use solver scores for the modified decisions.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random
from statistics import mean

from engine.actions import parse_action
from engine.cards import parse_cards
from engine.hand import Hand, STREET_NAMES
from engine.menus import V1G
from eval.bet_boundaries import wager
from eval.calibration import checked_path
from eval.live_replay import expected_menu, game_for
from learning import strategy
from learning.portable import WEIGHTS
from oracle.decision import replay
from riverlab import decide

BUCKETS = ("fold", "call", "aggressive")


def anchors(root, manifest, counts):
    records = list(map(json.loads, manifest.splitlines()))
    paths = [checked_path(root, r) for r in records]
    if not paths or len(set(paths)) != len(paths):
        raise ValueError("Empty or duplicate validation files")
    rng = Random(strategy.SEED + 1)
    for r, path in zip(records, paths, strict=True):
        for node in strategy.sample_file(path, rng):
            counts["sampled_nodes"] += 1
            if node["actions"][0]["kind"] != "fold":
                continue
            counts["facing_wager"] += 1
            # Strip all solver frequencies, values and reach before comparing.
            node = dict(node, hands=[dict(combo=node["hands"][0]["combo"])])
            yield r["flop_class"], r["file"], r["run"], node


def distribution(s, source):
    mix, actual, _ = decide(s)
    if actual != source or not set(mix) <= set(s.legal) or s.legal[:2] != ("fold", "call"):
        raise ValueError("Unexpected controller response")
    if not math.isclose(sum(mix.values()), 1., abs_tol=1e-7) or not all(0 <= p <= 1 for p in mix.values()):
        raise ValueError("Invalid probability")
    grouped = [mix.get("fold", 0.), mix.get("call", 0.),
               sum(v for t, v in mix.items() if t.startswith(("raise:", "allin:")))]
    if not math.isclose(sum(grouped), 1., abs_tol=1e-7):
        raise ValueError("Unrecognized reply")
    return grouped


def neighbors(game):
    prefix, last = game.history[:-1], game.history[-1]
    for delta in (-1, 1):
        branch = Hand(game.deal, 20000, V1G)
        for item in prefix:
            branch.apply(item.token)
        s = branch.snapshot(branch.actor)
        value = last.to + delta
        if not s.bounds.agg_min_to <= value <= s.bounds.agg_max_to:
            continue
        token = wager(s, value)
        if token in s.legal:
            raise ValueError("Neighbor belongs to the reference menu")
        branch.apply(token)
        if not branch.off_tree or branch.actor != game.actor or branch.over:
            raise ValueError("Wrong off-menu path")
        yield delta, branch.snapshot(branch.actor)


def compare(case):
    group, file, run, node = case
    tree = replay(node, run["pot"], run["stack"], set(parse_cards(run["board"])))
    game = game_for(node, run)
    s = game.snapshot(game.actor)
    if (game.off_tree or tree != game.tree or s.legal != expected_menu(tree, s)
            or list(s.board) != node["board"] or s.seat != node["player"]):
        raise ValueError("Invalid reference path")
    p = distribution(s, "Strategy model")
    rows = []
    for delta, other in neighbors(game):
        if (s.hole_own != other.hole_own or s.board != other.board or s.street != other.street
                or s.pot+delta != other.pot or s.bounds.call_add+delta != other.bounds.call_add):
            raise ValueError("Unmatched comparison")
        q = distribution(other, "Equity fallback")
        kinds = lambda snap: tuple(parse_action(t)[0] for t in snap.legal)
        diff = [b-a for a,b in zip(p, q, strict=True)]
        rows.append(dict(group=group, file=file, line=node["source_line"], combo="".join(s.hole_own),
                         street=STREET_NAMES[s.street], path=game.canon_prefix(),
                         anchor_kind=parse_action(s.history[-1].token)[0], delta=delta,
                         alternate=other.history[-1].token, menu=s.legal, alternate_menu=other.legal,
                         menu_changed=kinds(s) != kinds(other),
                         raise_right_changed=(s.bounds.agg_min_to is None) != (other.bounds.agg_min_to is None),
                         model=p, fallback=q, tv=sum(map(abs,diff))/2))
    if not rows:
        # A short all-in may be the only legal raise. Neither adjacent
        # amount is playable, so record the exclusion without inventing one.
        prior = Hand(game.deal, 20000, V1G)
        for item in game.history[:-1]:
            prior.apply(item.token)
        bounds = prior.bounds()
        if not bounds.agg_min_to == bounds.agg_max_to == game.history[-1].to:
            raise ValueError("Missing legal neighbor")
        return dict(file=file, line=node["source_line"], path=game.canon_prefix(),
                    reason="only_legal_raise", total=game.history[-1].to)
    return rows


def metrics(rows):
    if not rows:
        raise ValueError("No comparisons")
    def average(key):
        return {b: mean(r[key][i] for r in rows) for i,b in enumerate(BUCKETS)}
    return dict(pairs=len(rows), anchors=len({(r["file"],r["line"]) for r in rows}),
                mean_tv=mean(r["tv"] for r in rows), max_tv=max(r["tv"] for r in rows),
                above_half=sum(r["tv"] > .5 for r in rows),
                model=average("model"), fallback=average("fallback"))


def summarize(rows):
    result = {"overall": metrics(rows)}
    for field in ("street", "anchor_kind", "delta", "menu_changed", "raise_right_changed"):
        parts = defaultdict(list)
        for row in rows:
            parts[str(row[field])].append(row)
        result[field] = {key: metrics(items) for key,items in parts.items()}
    return result


def run(out, workers):
    root = strategy.ROOT / "clean"
    manifest = (root / "validation/manifest.jsonl").read_bytes()
    digest = sha256(WEIGHTS.read_bytes()).hexdigest()
    out.mkdir(parents=True, exist_ok=False)
    rows, counts, excluded = [], Counter(), []
    with ProcessPoolExecutor(max_workers=workers) as pool, (out / "pairs.jsonl").open("x") as f:
        for block in pool.map(compare, anchors(root, manifest, counts)):
            if isinstance(block, dict):
                excluded.append(block)
                continue
            for row in block:
                f.write(json.dumps(row, allow_nan=False)+"\n")
            rows.extend(block)
    report = dict(split="validation", weights=digest, seed=strategy.SEED+1, counts=counts,
                  manifest=sha256(manifest).hexdigest(), **summarize(rows))
    report["excluded"] = excluded
    if (counts["facing_wager"] != report["overall"]["anchors"] + len(excluded)
            or digest != sha256(WEIGHTS.read_bytes()).hexdigest()):
        raise ValueError("Incomplete or inconsistent evaluation")
    (out / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    print(counts, report["overall"], report["menu_changed"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    run(**vars(parser.parse_args()))
