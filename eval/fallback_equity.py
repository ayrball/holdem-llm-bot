"""Compare fallback equity with the previous 64-draw estimator on validation only.

Reference draws use independent seeds and unmodified card order. Enumerate the
river in the original suit frame. This tests random-hand equity, not poker EV.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
import json
from pathlib import Path
from random import Random
from statistics import mean

from pokerkit import StandardHighHand

from engine.cards import CANONICAL_DECK
from engine.hand import STREET_NAMES
from eval.consistency import groups, spots, synthetic
from riverlab import EQUITY_SAMPLES, equity_cards, random_hand_equity

REFERENCE_SAMPLES = 512


def reference(s, seed, count):
    known = (*s.hole_own, *s.board)
    deck = [c for c in CANONICAL_DECK if c not in known]
    rng = Random(seed)
    if count is None:
        if len(s.board) != 5:
            raise ValueError("Expected a river")
        draws = combinations(deck, 2)
    else:
        draws = (rng.sample(deck, 7 - len(s.board)) for _ in range(count))
    total = 0
    for n, sample in enumerate(draws, 1):
        board = "".join((*s.board, *sample[2:]))
        hero = StandardHighHand.from_game("".join(s.hole_own), board)
        villain = StandardHighHand.from_game("".join(sample[:2]), board)
        total += 2 if hero > villain else int(hero == villain)
    return total / (2*n)


def compare(group):
    result = []
    for script, s, _ in spots(synthetic(group)):
        if script not in ("limp", "custom"):
            continue
        seed = "".join((*s.hole_own, *s.board))
        before = reference(s, seed, 64)
        after = random_hand_equity(*equity_cards(s.hole_own, s.board))
        target = reference(s, f"reference-v1-{group}-{s.street}", None if s.street == 3 else REFERENCE_SAMPLES)
        result.append(dict(group=group, street=STREET_NAMES[s.street], before=before, after=after, target=target))
    return result


def summarize(rows):
    report = {}
    for street in STREET_NAMES:
        subset = [r for r in rows if r["street"] == street]
        if not subset or len({r["group"] for r in subset}) != len(subset):
            raise ValueError("Missing or duplicate cases")
        report[street] = dict(count=len(subset), **{
            arm: mean(abs(r[arm] - r["target"]) for r in subset)
            for arm in ("before", "after")})
    passed = all(r["after"] <= r["before"] for r in report.values()) and report["river"]["after"] == 0
    return dict(split="validation", passed=passed, draws=EQUITY_SAMPLES, reference_draws=REFERENCE_SAMPLES,
                mean_absolute_error=report)


def run(out, workers):
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    classes = groups()
    with ProcessPoolExecutor(max_workers=workers) as pool, (out / "errors.jsonl").open("x") as f:
        for checks in pool.map(compare, classes):
            rows.extend(checks)
            for row in checks:
                f.write(json.dumps(row, allow_nan=False) + "\n")
    report = summarize(rows)
    if any(r["count"] != len(classes) for r in report["mean_absolute_error"].values()):
        raise ValueError("Incomplete comparison")
    (out / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    print(report)
    return report["passed"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if not run(args.out, args.workers):
        raise SystemExit("Equity comparison failed")
