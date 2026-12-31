"""Measure the impact of restoring the model on rounded all-in paths.

Limit the comparison to validation nodes whose previous controller actually
deferred. Check both replays against their saved first-hand probabilities.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from random import Random

import numpy as np

from engine.cards import parse_cards
from eval.calibration import checked_path
from eval.live_replay import game_for
from learning import strategy as st
from learning.portable import WEIGHTS
from riverlab import decide


def cases(before, after):
    root = st.ROOT / "clean"
    manifest = (root / "validation/manifest.jsonl").read_bytes()
    for folder in (before, after):
        report = json.loads((folder / "summary.json").read_text())
        if (report["weights"] != sha256(WEIGHTS.read_bytes()).hexdigest()
                or report["manifest"] != sha256(manifest).hexdigest()
                or report["split"] != "validation" or report["seed"] != st.SEED + 1):
            raise ValueError("Incompatible replay")
    if not report["passed"]:
        raise ValueError("New replay must pass")
    def rows(folder):
        return [json.loads(line) for line in (folder / "nodes.jsonl").read_text().splitlines()]
    old, new = rows(before), rows(after)
    rng = Random(st.SEED + 1)
    index = 0
    for r in map(json.loads, manifest.splitlines()):
        for n in st.sample_file(checked_path(root, r), rng):
            a, b = old[index], new[index]
            index += 1
            for row in (a, b):
                if (row["file"] != r["file"] or row["line"] != n["source_line"]
                        or row["combo"] != n["hands"][0]["combo"] or row["group"] != r["flop_class"]):
                    raise ValueError("Different validation node")
            if not a["off_tree"]:
                if a != b:
                    raise ValueError("Unaffected node changed")
                continue
            if (not a["path"].split("/")[-1].startswith("allin:") or a["source"] != "Equity fallback"
                    or b["source"] != "Strategy model" or a["path"] != b["path"]
                    or a["actions"] != b["actions"]):
                raise ValueError("Expected a restored all-in response")
            yield n, r["run"], a, b
    if index != len(old) or index != len(new):
        raise ValueError("Unmatched rows")


def compare(case):
    node, run, old, new = case
    game = game_for(node, run)
    s = game.snapshot(game.actor)
    if game.canon_prefix() != old["path"] or list(s.legal) != ["fold", "call"]:
        raise ValueError("Unexpected live path")
    # Before the change the rounded shove lost the link to the solver action.
    missing = s.history[:-1] + (replace(s.history[-1], tree_token=None, tree_to=None, tree_pot_after=None),)
    for i, h in enumerate(node["hands"]):
        current = replace(s, hole_own=tuple(parse_cards(h["combo"])))
        result = dict(group=old["group"], file=old["file"], line=old["line"], combo=h["combo"])
        for name, snapshot, row in (("before",replace(current, history=missing),old), ("after",current,new)):
            mix, source, _ = decide(snapshot)
            p = np.array([mix.get(t, 0) for t in s.legal])
            if source != row["source"] or (not i and p.tolist() != row["sample_probs"]):
                raise ValueError("Replay disagrees with recorded policy")
            gap = (max(h["evs"])-np.array(h["evs"])) / node["pot"]
            result[name] = [float(p @ gap), float(abs(p-h["strategy"]).sum() / 2)]
        yield result


def compare_node(case):
    return list(compare(case))


def summary(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(np.subtract(r["after"], r["before"]))
    if len(groups) < 2:
        raise ValueError("Too few flop classes")
    before = np.mean([r["before"] for r in rows], axis=0)
    after = np.mean([r["after"] for r in rows], axis=0)
    sums = np.stack([np.sum(g, axis=0) for g in groups.values()])
    sizes = np.array([len(g) for g in groups.values()])
    idx = np.random.default_rng(177).integers(len(groups), size=(10000, len(groups)))
    boot = sums[idx].sum(axis=1) / sizes[idx].sum(axis=1)[:, None]
    return dict(rows=len(rows), groups=len(groups), metrics=["gap_pot", "tv"],
                before=before.tolist(), after=after.tolist(), delta=(after-before).tolist(),
                cluster_interval95=np.quantile(boot, [.025,.975], axis=0).tolist(),
                passed=bool((after <= before).all()))


def run(before, after, out, workers):
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool, (out/"pairs.jsonl").open("x") as f:
        for block in pool.map(compare_node, cases(before, after)):
            for r in block:
                f.write(json.dumps(r, allow_nan=False)+"\n")
            rows.extend(block)
    report = summary(rows)
    (out/"summary.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    print(report)
    if not report["passed"]:
        raise SystemExit("Restored decisions regressed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    run(**vars(parser.parse_args()))
