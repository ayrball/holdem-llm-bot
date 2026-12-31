"""Human response frequencies for offline heads-up hand review. See docs/OPPONENTS.md."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1] / "data" / "opponents"
SOURCE = ROOT / "human-v0.3.jsonl.gz"
MODEL = ROOT / "responses-v1.json"
URL = "https://raw.githubusercontent.com/aipoker-bot/llm-poker-dataset/v0.3/data/human.jsonl.gz"
SHA = "6341763a5fa7c066ac52aea46c1ed53ad914a47f1a4dc548c0fae09a53381d91"
STREETS = ("preflop", "flop", "turn", "river")
ACTIONS = ("fold", "cc", "raise")
EMPTY = "No human comparison available. One hand cannot establish a player tendency."


def examples(rows):
    """Emit only human targets. Use both players' earlier actions to reconstruct the pot."""
    for hand, actions in groupby(rows, key=lambda r: r["hand"]):
        pot, street = 3, None
        for row in actions:
            if row["format"] != "hu_nlhe":
                continue
            s = STREETS.index(row["street"])
            if street != s:
                street = s
                paid = [2, 1] if s == 0 else [0, 0]
                raises = 0
            seat = {"BB": 0, "BTN/SB": 1}[row["position"]]
            action = ACTIONS.index(row["action"])
            # The source permits folding when a check is free. Hand.apply rejects it.
            if row["seat"] == "hero" and (action or paid[seat] < max(paid)):
                yield hand.split(":")[0], context(s, seat, raises, paid, pot), action
            if action:
                total = row["amount"] if action == 2 else max(paid)
                pot += total - paid[seat]
                paid[seat] = total
                raises += action == 2


def context(street, seat, raises, paid, pot):
    due = max(paid) - paid[seat]
    if not due:
        price = "free"
    elif not raises:
        price = "blind"
    else:
        # Bet relative to the pot before the unmatched chips went in.
        base = pot - due
        price = "small" if 2 * due <= base else "medium" if due <= base else "large"
    return (price, STREETS[street], str(seat), str(min(raises, 2)))


def fit(samples):
    counts = defaultdict(lambda: [0, 0, 0])
    for _, key, target in samples:
        for depth in range(len(key) + 1):
            counts["/".join(key[:depth])][target] += 1
    return dict(counts)


def predict(counts, key):
    """Smooth each more specific estimate toward its parent with 20 prior observations."""
    probs = [1/3] * 3
    for depth in range(len(key) + 1):
        n = counts.get("/".join(key[:depth]))
        if not n:
            break
        weight = 20 if depth else 3
        probs = [(x + weight * p) / (sum(n) + weight) for x, p in zip(n, probs)]
    if key and key[0] == "free":
        probs[0] = 0
        total = sum(probs)
        probs = [p / total for p in probs]
    return probs


def evaluate(samples):
    sessions = sorted({sid for sid, _, _ in samples})
    if len(sessions) < 5:
        raise ValueError("Need at least five sessions")
    scores = defaultdict(lambda: defaultdict(list))
    folds = []
    for i in range(5):
        held = set(sessions[i::5])
        counts = fit(x for x in samples if x[0] not in held)
        test = [x for x in samples if x[0] in held]
        folds.append(len(test))
        for sid, key, target in test:
            for name, features in (("constant", ()), ("price", key[:1]), ("model", key)):
                p = predict(counts, features)
                scores[name][sid].append((int(p.index(max(p)) == target), -math.log(p[target])))
    report = {"test_sizes": folds, "sessions": len(sessions)}
    for name, groups in scores.items():
        report[name] = {}
        for j, metric in enumerate(("accuracy", "log_loss")):
            report[name][metric] = mean(x[j] for group in groups.values() for x in group)
            report[name]["session_" + metric] = mean(mean(x[j] for x in group) for group in groups.values())
    return report


def display_mix(labels, probabilities):
    """Allocate rounding remainders without changing the probabilities used for play."""
    # Use at least one tenth of a percent. Increase precision for rare choices.
    scale = 10
    while scale < 1_000_000 and any(0 < p*100*scale < 1 for p in probabilities):
        scale *= 10
    raw = [p*100*scale for p in probabilities]
    units = [math.floor(n) for n in raw]
    left = 100*scale - sum(units)
    order = sorted(range(len(units)), key=lambda i: raw[i]-units[i], reverse=True)
    for i in order[:left]:
        units[i] += 1
    digits = len(str(scale))-1
    parts = []
    for label, value, p in zip(labels, units, probabilities, strict=True):
        if not p:
            continue
        text = f"{value / scale:.{digits}f}".rstrip("0").rstrip(".")
        if not value:
            text = "<0.000001"
        elif value == 100*scale and p < 1:
            text = ">99.999999"
        parts.append(f"{label} {text}%")
    return ", ".join(parts)


def comparison_size(counts, key):
    """Describe the most specific sample the smoothed estimate actually used."""
    group = counts[""]
    for depth in range(1, len(key)+1):
        child = counts.get("/".join(key[:depth]))
        if not child:
            n = sum(group)
            return f"No exact matches. A broader group has {n:,} " + ("decision" if n == 1 else "decisions")
        group = child
    n = sum(group)
    return f"{n:,} matching " + ("decision" if n == 1 else "decisions")


def tendencies(history: list[dict]) -> str:
    """Compare the last decision of each seat to human play after one complete hand."""
    if not history:
        return EMPTY
    try:
        counts = json.loads(MODEL.read_text(encoding="utf-8"))
        if not counts.get("") or any(
            not isinstance(v, list) or len(v) != 3 or any(type(x) is not int or x < 0 for x in v) or not sum(v)
            for v in counts.values()
        ):
            return EMPTY
        pot, street, last = 150, None, {}
        facing_allin = False
        for item in history:
            s, seat = item["street"], item["seat"]
            if seat not in (0, 1) or s not in range(4):
                return EMPTY
            if s != street:
                street = s
                paid = [100, 50] if s == 0 else [0, 0]
                raises = 0
            token = item["token"].split(":")[0]
            key = context(s, seat, raises, paid, pot)
            last[seat] = (key, token, facing_allin)
            facing_allin = token == "allin"
            paid[seat] += item["add"]
            pot += item["add"]
            raises += token in ("bet", "raise", "allin")
        lines = []
        for seat, (key, token, versus_allin) in sorted(last.items()):
            p = predict(counts, key)
            sample = comparison_size(counts, key)
            if key[0] == "free":
                labels = ("fold", "check", "raise" if key[1] == "preflop" else "bet")
            else:
                labels = ("fold", "call", "raise")
            if versus_allin:
                labels = ("fold", "continue")
                p = [p[0], 1 - p[0]]
            mix = display_mix(labels, p)
            lines.append(f"Seat {seat} ({key[1]}, {token}). {sample}. Estimated rates are {mix}.")
        if any(vs for _, _, vs in last.values()):
            lines.append("Continue combines calls and raises. The sample does not separate all-ins.")
        lines.append("These estimates combine similar situations across human players.")
        return "\n".join(lines)
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError, ArithmeticError):
        return EMPTY


def train(download=False):
    if download and not SOURCE.exists():
        import requests

        response = requests.get(URL, timeout=60)
        response.raise_for_status()
        if hashlib.sha256(response.content).hexdigest() != SHA:
            raise ValueError("Unexpected dataset digest")
        ROOT.mkdir(parents=True, exist_ok=True)
        SOURCE.write_bytes(response.content)
    if hashlib.sha256(SOURCE.read_bytes()).hexdigest() != SHA:
        raise ValueError("Unexpected dataset digest")
    with gzip.open(SOURCE) as f:
        samples = list(examples(json.loads(line) for line in f))
    report = evaluate(samples)
    counts = fit(samples)
    report["actions"] = counts[""]
    report["largest_session"] = max(Counter(x[0] for x in samples).values())
    MODEL.write_text(json.dumps(counts, sort_keys=True), encoding="utf-8")
    (ROOT / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Fetch the pinned archive if absent")
    train(parser.parse_args().download)
