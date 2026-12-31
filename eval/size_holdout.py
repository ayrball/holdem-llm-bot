"""Evaluate two frozen bet-size transfers on unsampled validation hands.

A key is (validation file, hole combination). The two hidden bet directions
stay together. This does not hold out new boards or provide human win rates.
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
from pokerkit import StandardHighHand

from engine.cards import parse_cards
from eval import hidden_size as experiment
from eval import raise_cap
from eval.calibration import checked_path
from learning import strategy, portable
from oracle.clean_data import hand_error
import riverlab

ROOT = strategy.ROOT / "clean"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def fingerprints():
    paths = [Path(m.__file__) for m in (experiment, raise_cap, strategy, portable, riverlab)]
    return dict(code={p.name:digest(p) for p in paths}, weights=digest(portable.WEIGHTS),
                manifest=digest(ROOT/"validation/manifest.jsonl"))


def pair_keys(rows):
    keys = defaultdict(set)
    for row in rows:
        key = row["file"], row["combo"]
        if ({row["keep"], row["hide"]} != set(experiment.FRACTIONS)
                or row["hide"] in keys[key]):
            raise ValueError("Invalid or repeated bet direction")
        keys[key].add(row["hide"])
    if not keys or any(len(sizes) != 2 for sizes in keys.values()):
        raise ValueError("Incomplete paired sample")
    return set(keys)


def partition(records, prior, seed, limit):
    blocks = []
    all_keys = set()
    expected = set()
    for record in records:
        nodes = experiment.solved_sizes(ROOT, record)
        name = record["file"]
        common = sorted(nodes["33"][1].keys() & nodes["75"][1].keys())
        excluded = set(Random(f"{seed}-{name}").sample(common, min(limit, len(common))))
        expected.update((name, h) for h in excluded)
        all_keys.update((name, h) for h in common)
        fresh = sorted(set(common)-excluded)
        if not fresh:
            raise ValueError("No unused hands in validation file")
        for i in range(0, len(fresh), 96):
            blocks.append((record, fresh[i:i+96]))
    if expected != prior:
        raise ValueError("Prior sample differs from its recorded seed and manifest")
    check_partition(all_keys, prior, {(r["file"], h) for r, block in blocks for h in block})
    return blocks, all_keys


def check_partition(available, prior, current):
    if not current or prior & current or prior | current != available:
        raise ValueError("Incomplete or overlapping holdout")


def evaluate_block(case):
    record, combos = case
    nodes = experiment.solved_sizes(ROOT, record)
    pot = record["run"]["pot"]
    output = []
    for keep, hide in (experiment.FRACTIONS, experiment.FRACTIONS[::-1]):
        shown = experiment.mask_bet(nodes[keep][0], pot, keep)
        exact, labels, solver_pot = nodes[hide]
        target = exact.snapshot(exact.actor)
        masked = experiment.mask_bet(exact, pot, keep)
        experiment.check_pair(shown, target, masked)
        for combo in combos:
            cards = tuple(parse_cards(combo))
            s, t, m = [replace(snap, hole_own=cards) for snap in (shown, target, masked)]
            direct = experiment.vector(s, riverlab.decide(s), "Strategy model")
            capped = raise_cap.cap_raise(direct, s.legal[-1], t.legal[-1])
            control = experiment.vector(t, riverlab.fallback(t), "Equity fallback")
            live = experiment.vector(m, riverlab.decide(m), "Equity fallback")
            hand = labels[combo]
            if hand_error(hand, set(t.board), 3):
                raise ValueError("Invalid solver label")
            strength = StandardHighHand.from_game(combo, "".join(t.board)).entry.label.value
            output.append(dict(file=record["file"], group=record["flop_class"], combo=combo,
                starting_pot=pot, hide=hide, keep=keep, strength=strength,
                source_raise=s.legal[-1], target_raise=t.legal[-1], live_raise=m.legal[-1],
                solver_pot=solver_pot, call=t.bounds.call_add, pot=t.pot, solver=hand["strategy"],
                control=control, transfer=direct, adjusted=capped, live=live,
                baseline=experiment.score(control,hand,solver_pot),
                candidate=experiment.score(direct,hand,solver_pot),
                capped=experiment.score(capped,hand,solver_pot),
                live_grouped_tv=sum(abs(a-b) for a,b in zip(live,hand["strategy"],strict=True))/2))
    return output


def slice_results(rows):
    result = {}
    for field in ("starting_pot", "hide", "group", "strength"):
        buckets = defaultdict(list)
        for row in rows:
            buckets[str(row[field])].append(row)
        result[field] = {}
        for key, subset in buckets.items():
            scores = {}
            for arm in ("baseline","candidate","capped"):
                avg = np.mean([r[arm] for r in subset],axis=0)
                scores[arm] = dict(zip(experiment.METRICS,avg.tolist(),strict=True))
            result[field][key] = dict(rows=len(subset), groups=len({r["group"] for r in subset}), **scores)
    return result


def review_slices(report):
    """Additional diagnostic after the original pot and direction screen."""
    result = {}
    for name,arm in (("direct","candidate"),("capped","capped")):
        flags = []
        for field, buckets in report["slices"].items():
            for label, scores in buckets.items():
                for metric in experiment.METRICS:
                    change = scores[arm][metric]-scores["baseline"][metric]
                    if change > 0:
                        flags.append(dict(field=field, label=label, rows=scores["rows"],
                                          metric=metric, increase=change))
        result[name] = dict(passes_original_screen=report[name]["passes_screen"], regressions=flags,
                            passes_slice_checks=report[name]["passes_screen"] and not flags)
    return result


def run(source, capped_source, out, workers):
    freeze = fingerprints()
    previous = json.loads((source/"summary.json").read_text())
    extra = json.loads((capped_source/"summary.json").read_text())
    if (previous["split"] != "validation" or extra["split"] != "validation"
            or freeze["weights"] != previous["weights"] or freeze["manifest"] != previous["manifest"]
            or extra["source_pairs"] != digest(source/"pairs.jsonl")):
        raise ValueError("Incompatible input reports")
    def load_keys(folder):
        with (folder/"pairs.jsonl").open() as stream:
            return pair_keys(map(json.loads,stream))
    prior = load_keys(source)
    if prior != load_keys(capped_source):
        raise ValueError("Candidate samples differ")
    records = list(map(json.loads,(ROOT/"validation/manifest.jsonl").read_text().splitlines()))
    paths = [checked_path(ROOT,r) for r in records]
    if not paths or len(paths)!=len(set(paths)):
        raise ValueError("Invalid validation files")
    blocks, available = partition(records, prior, previous["seed"], previous["limit"])
    out.mkdir(parents=True,exist_ok=False)
    plan = dict(split="validation", freeze=freeze, excluded_pairs=len(prior),
                remaining_pairs=len(available)-len(prior), source_pairs=extra["source_pairs"])
    (out/"plan.json").write_text(json.dumps(plan,indent=2))
    print("Disjoint pairs verified",plan["remaining_pairs"],flush=True)
    rows = []
    with (out/"pairs.jsonl").open("x") as f, ProcessPoolExecutor(max_workers=workers) as pool:
        for i, block in enumerate(pool.map(evaluate_block, blocks),1):
            for row in block:
                f.write(json.dumps(row, allow_nan=False)+"\n")
            rows.extend(block)
            if i%20==0:
                print(i,len(blocks),len(rows),flush=True)
    check_partition(available,prior,pair_keys(rows))
    if fingerprints() != freeze:
        raise ValueError("Candidate or validation input changed")
    direct = experiment.report(rows)
    capped = experiment.report([dict(r,candidate=r["capped"]) for r in rows])
    report = dict(**plan, direct=direct, capped=capped, slices=slice_results(rows))
    (out/"summary.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    review = review_slices(report)
    (out/"review.json").write_text(json.dumps(review,indent=2,allow_nan=False))
    print({arm:r["passes_slice_checks"] for arm,r in review.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("--source","--capped-source","--out"):
        parser.add_argument(arg,type=Path,required=True)
    parser.add_argument("--workers",type=int,default=6)
    run(**vars(parser.parse_args()))
