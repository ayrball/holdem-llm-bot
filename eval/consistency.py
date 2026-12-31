"""Check policy consistency on synthetic validation deals without solver labels.

Keep turn and river chronology fixed. Change one irrelevant card presentation at
a time, with the same draw for action selection. A paid bet outside the practice
menu also exercises the fallback separately from the trained model.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from hashlib import sha256
from itertools import combinations
import json
import math
from pathlib import Path
import random

from engine.cards import CANONICAL_DECK, parse_cards
from engine.deal import Deal
from engine.hand import Hand, STREET_NAMES
from engine.menus import V1G
from eval.calibration import texture
from learning.portable import WEIGHTS
from oracle.clean_data import flop_class, split_for
from riverlab import decide, pick

SEED = 17203
TOLERANCE = 1e-10


def groups():
    classes = {flop_class("".join(cards)) for cards in combinations(CANONICAL_DECK, 3)}
    return sorted(g for g in classes if split_for(g) == "validation")


def synthetic(group):
    if flop_class(group) != group or split_for(group) != "validation":
        raise ValueError("Expected a canonical validation flop")
    board = parse_cards(group)
    remaining = [card for card in CANONICAL_DECK if card not in board]
    key = f"consistency-{SEED}-{group}"
    random.Random(key).shuffle(remaining)
    return Deal(key, tuple(remaining[:4] + board + remaining[4:]))


def spots(deal):
    for script, opening in (("single", ("raise:250", "call")),
                            ("three_bet", ("raise:250", "raise:875", "call")),
                            ("custom", ("raise:250", "call")),
                            ("limp", ("call",))):
        game = Hand(deal, 20000, V1G, action_key=deal.deal_key)
        for token in opening:
            game.apply(token)
        if script == "limp":
            yield script, game.snapshot(game.actor), game.rng_u()
            continue
        for street in (1, 2, 3):
            if game.street != street:
                raise ValueError("Unexpected street")
            if script == "custom":
                game.apply(f"bet:{game.snapshot(game.actor).pot//2}")
            elif script == "three_bet":
                game.apply("check")
                game.apply(next(t for t in game.legal() if t.startswith("bet:")))
            else:
                game.apply("check")
            yield script, game.snapshot(game.actor), game.rng_u()
            game.apply("check" if script == "single" else "call")
        if not game.over or sum(game.payoffs()) or sum(game.state.stacks) != 40000:
            raise ValueError("Incomplete hand or chip imbalance")


def variants(s):
    yield "hole_order", replace(s, hole_own=s.hole_own[::-1])
    rename = str.maketrans("cdhs", "dhsc")
    yield "suit_cycle", replace(s, hole_own=tuple(c.translate(rename) for c in s.hole_own),
                                board=tuple(c.translate(rename) for c in s.board))
    if s.board:
        yield "flop_order", replace(s, board=s.board[:3][::-1] + s.board[3:])


def checked(s, u, source):
    mix, actual, detail = decide(s)
    if actual != source:
        raise ValueError(f"Expected {source}, got {actual}")
    if not mix or not set(mix).issubset(s.legal) or any(not math.isfinite(v) or not 0 <= v <= 1 for v in mix.values()):
        raise ValueError("Illegal action or invalid probability")
    if abs(sum(mix.values()) - 1) > TOLERANCE:
        raise ValueError("Incorrect probability sum")
    return mix, pick(mix, u), detail


def check_group(group):
    rows = []
    for script, s, u in spots(synthetic(group)):
        source = "Equity fallback" if script in ("limp", "custom") else "Strategy model"
        base, choice, detail = checked(s, u, source)
        for transform, variant in variants(s):
            other, action, description = checked(variant, u, source)
            delta = max(abs(base.get(t, 0) - other.get(t, 0)) for t in s.legal)
            rows.append(dict(group=group, texture=texture(group), street=STREET_NAMES[s.street],
                             script=script, transform=transform, source=source, delta=delta,
                             mix_changed=delta > TOLERANCE, action_changed=choice != action,
                             detail_changed=description != detail))
    return rows


def aggregate(rows):
    def stats(items):
        return dict(comparisons=len(items), max_delta=max(x["delta"] for x in items),
                    **{name: sum(x[name] for x in items)
                       for name in ("mix_changed", "action_changed", "detail_changed")})
    totals = stats(rows)
    result = dict(overall=totals, passed=not any(totals[k] for k in ("mix_changed","action_changed","detail_changed")))
    for key in ("texture", "source", "street", "transform", "script"):
        buckets = defaultdict(list)
        for row in rows:
            buckets[row[key]].append(row)
        result[key] = {k: stats(items) for k, items in buckets.items()}
    return result


def run(out, workers):
    if workers < 1:
        raise ValueError("Expected at least one worker")
    digest = sha256(WEIGHTS.read_bytes()).hexdigest()
    out.mkdir(parents=True, exist_ok=False)
    classes = groups()
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as pool, (out / "checks.jsonl").open("x") as f:
        for checks in pool.map(check_group, classes):
            for row in checks:
                f.write(json.dumps(row, allow_nan=False) + "\n")
            rows.extend(checks)
    if sha256(WEIGHTS.read_bytes()).hexdigest() != digest:
        raise RuntimeError("Policy changed during evaluation")
    report = dict(weights=digest, split="validation", seed=SEED, groups=len(classes),
                  coverage=Counter(map(texture, classes)), **aggregate(rows))
    (out / "summary.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    print(report["groups"], report["overall"], report["source"])
    return report["passed"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if not run(args.out, args.workers):
        raise SystemExit("Inconsistent decisions. See summary.json")
