"""Offline sensitivity check. Cap the expected chips devoted to raising.

Reuse paired validation predictions from eval.hidden_size. Do not change live
weights or estimate an EV for a shove that the solver did not include.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from engine.actions import parse_action
from eval.calibration import checked_path
from eval.hidden_size import FRACTIONS, report, score, solved_sizes
from learning import strategy
from learning.portable import WEIGHTS


def cap_raise(mix, source, target):
    # First flop bet after a check. The responder has put in no chips this
    # street, so the raise-to amount is also the incremental investment.
    a, small = parse_action(source)
    b, large = parse_action(target)
    if a != "raise" or b != "raise" or not small or not large:
        raise ValueError("Expected two ordinary raises")
    fold, call, aggressive = mix
    if any(not 0 <= x <= 1 for x in mix) or abs(sum(mix)-1)>1e-6:
        raise ValueError("Invalid distribution")
    adjusted = aggressive * min(1., small/large)
    return [fold, call + (aggressive-adjusted), adjusted]


def run(source, out):
    root = strategy.ROOT / "clean"
    manifest = (root / "validation/manifest.jsonl").read_bytes()
    previous = json.loads((source/"summary.json").read_text())
    if (previous["split"] != "validation"
            or previous["manifest"] != sha256(manifest).hexdigest()
            or previous["weights"] != sha256(WEIGHTS.read_bytes()).hexdigest()):
        raise ValueError("Incompatible source comparison")
    records = list(map(json.loads, manifest.splitlines()))
    by_file = {r["file"]:r for r in records}
    for r in records:
        checked_path(root,r)
    raw = (source/"pairs.jsonl").read_bytes()
    rows = list(map(json.loads, raw.splitlines()))
    if report(rows)["overall"] != previous["overall"]:
        raise ValueError("Invalid input summary")
    seen = set()
    last = None
    changes = []
    for row in rows:
        name = row["file"]
        if name != last:
            nodes = solved_sizes(root, by_file[name])
            last = name
        hidden, keep = row["hide"], row["keep"]
        key = name, hidden, row["combo"]
        if key in seen or {hidden,keep} != set(FRACTIONS) or row["group"] != by_file[name]["flop_class"]:
            raise ValueError("Invalid paired record")
        seen.add(key)
        target, labels, pot = nodes[hidden]
        if (row["source_raise"] != nodes[keep][0].legal()[-1] or row["target_raise"] != target.legal()[-1]
                or row["call"] != target.bounds().call_add or row["pot"] != target.snapshot(0).pot):
            raise ValueError("Wager mismatch")
        proposed = cap_raise(row["transfer"], row["source_raise"], row["target_raise"])
        hand = labels[row["combo"]]
        if (score(row["control"],hand,pot) != row["baseline"] or score(row["transfer"],hand,pot) != row["candidate"]
                or row["solver"] != hand["strategy"]):
            raise ValueError("Solver score mismatch")
        changes.append(dict(row, adjusted=proposed, candidate=score(proposed,hand,pot)))
    if not all((n, s, c) in seen for n,_,c in seen for s in FRACTIONS):
        raise ValueError("Incomplete pairs")
    result = dict(split="validation", source_pairs=sha256(raw).hexdigest(), **report(changes))
    out.mkdir(parents=True, exist_ok=False)
    with (out/"pairs.jsonl").open("x") as f:
        for r in changes:
            f.write(json.dumps(r,allow_nan=False)+"\n")
    (out/"summary.json").write_text(json.dumps(result,indent=2,allow_nan=False))
    print(result["passes_screen"],result["overall"]["candidate"])
    for name, cell in result["by_pot_and_hidden_size"].items():
        print(name,cell["delta"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    run(**vars(parser.parse_args()))
