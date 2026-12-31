"""Run .venv/Scripts/python -m learning.drills to rebuild the offline practice bank."""
from __future__ import annotations

import gzip
import json
import math
import random
from functools import lru_cache
from pathlib import Path

from learning.display import frequency
from engine.cards import parse_cards

DATA = Path(__file__).resolve().parents[1] / "data"
BANK = DATA / "models" / "drills.json"
PUBLIC = ("key", "street", "seat", "hole", "board", "pot", "stacks", "history", "actions", "pot_type")
STREETS = ("Flop", "Turn", "River")
# A small snapshot of real train rows for installations without the data directory.
_FALLBACK = {row['key']: row for row in (
    {
        'key': 'srp200_lab-9c7c5d-2-7h6h',
        'street': 1,
        'seat': 1,
        'hole': ['7h', '6h'],
        'board': ['9c', '7c', '5d'],
        'pot': 500.0,
        'stacks': [19750.0, 19750.0],
        'history': ['Flop seat 0 Check'],
        'actions': ['Check', 'Bet 165 (33%)', 'Bet 375 (75%)'],
        'pot_type': 'srp200_lab',
        'mix': [0.95189524, 0.04353063, 0.004574147],
        'evs': [355.37946, 351.96304, 336.037],
        'source_file': 'train/srp200_lab/v1g/9c7c5d.jsonl.gz',
        'source_line': 2,
    },
    {
        'key': '3bp200_lab-Jc3d2c-16-8d6d',
        'street': 2,
        'seat': 1,
        'hole': ['8d', '6d'],
        'board': ['Jc', '3d', '2c', '2h'],
        'pot': 2905.0,
        'stacks': [17970.0, 19125.0],
        'history': ['Flop seat 0 Check', 'Flop seat 1 Check', 'Turn seat 0 Bet 1155 (66%)'],
        'actions': ['Fold', 'Call', 'Raise 2887.50'],
        'pot_type': '3bp200_lab',
        'mix': [0.99995315, 1.5590651e-05, 3.1181302e-05],
        'evs': [8.386596e-06, -290.5995, -552.3542],
        'source_file': 'train/3bp200_lab/v1g/Jc3d2c.jsonl.gz',
        'source_line': 16,
    },
    {
        'key': 'srp200_lab-9c7c5d-225-Kc6h',
        'street': 3,
        'seat': 0,
        'hole': ['Kc', '6h'],
        'board': ['9c', '7c', '5d', '2d', '4d'],
        'pot': 1000.0,
        'stacks': [19750.0, 19250.0],
        'history': ['Flop seat 0 Check', 'Flop seat 1 Check', 'Turn seat 0 Check', 'Turn seat 1 Check', 'River seat 0 Check', 'River seat 1 Bet 500 (100%)'],
        'actions': ['Fold', 'Call', 'Raise 1250'],
        'pot_type': 'srp200_lab',
        'mix': [0.99963343, 0.0003258125, 4.072656e-05],
        'evs': [1.4501313e-05, -66.41174, -75.250885],
        'source_file': 'train/srp200_lab/v1g/9c7c5d.jsonl.gz',
        'source_line': 225,
    },
)}


def _history(path, parents):
    history = []
    for i, step in enumerate(path):
        if step["type"] == "card":
            continue
        parent = parents[json.dumps(path[:i])]
        action = parent["actions"][step["index"]]
        history.append(f"{STREETS[parent['street']]} seat {parent['player']} {action['label']}")
    return history


def _pick(hands, target, rng):
    # Avoid very low reach. Rotate mixed decisions and clear EV differences.
    pool = [h for h in hands if h["reach"] >= .05 and h["valid"] >= 1]
    if not pool:
        return None
    if target is None:
        preferred = [h for h in pool if max(h["strategy"]) <= .8]
    else:
        preferred = [h for h in pool if h["strategy"][target] >= .85
                     and max(h["evs"]) - min(h["evs"]) >= 10]
    return rng.choice(preferred or pool)


def _sample(record, offset, rng):
    root = (DATA / "clean" / "train").resolve()
    path = (root.parent / record["file"]).resolve()
    if record["split"] != "train" or not path.is_relative_to(root):
        raise ValueError("Expected a train file")
    parents = {}
    seen = set()
    with gzip.open(path) as stream:
        for line in stream:
            # Read only the header until a new decision type appears.
            head, sep, _ = line.partition(b',"hands":')
            node = json.loads(head + b"}" if sep else line)
            parents[json.dumps(node["path"])] = node
            street, seat = node["street"], node["player"]
            facing = node["actions"][0]["kind"] == "fold"
            group = street, seat, facing
            if group in seen:
                continue
            node = json.loads(line)
            if len(node["actions"]) < 2:
                continue
            mode = (offset + street + seat + 2 * facing) % 4
            target = None if mode == 3 else mode % len(node["actions"])
            hand = _pick(node["hands"], target, rng)
            if not hand:
                continue
            try:
                history = _history(node["path"], parents)
            except KeyError:  # A filtered parent cannot supply an accurate action label.
                continue
            seen.add(group)
            run = record["run"]
            key = f"{run['pot_type']}-{run['board']}-{node['source_line']}-{hand['combo']}"
            yield dict(key=key, street=street + 1, seat=seat, hole=parse_cards(hand["combo"]),
                       board=node["board"], pot=node["pot"], stacks=[20000 - p for p in node["put"]],
                       history=history, actions=[a["label"] for a in node["actions"]],
                       pot_type=run["pot_type"], mix=hand["strategy"], evs=hand["evs"],
                       source_file=record["file"], source_line=node["source_line"])
            if len(seen) == 12:
                return


def build():
    rng = random.Random(723)
    with (DATA / "clean/train/manifest.jsonl").open() as stream:
        rows = list(map(json.loads, stream))
    bank = {}
    for pot in ("srp200_lab", "3bp200_lab"):
        group = [r for r in rows if r["run"]["pot_type"] == pot and r["run"]["menu"] == "v1g"]
        for offset, record in enumerate(rng.sample(group, 8)):
            for row in _sample(record, offset, rng):
                bank[row["key"]] = row
    if len(bank) < 100:
        raise ValueError("Insufficient train decisions")
    BANK.parent.mkdir(parents=True, exist_ok=True)
    temp = BANK.with_suffix(".json.tmp")
    temp.write_text(json.dumps(bank, allow_nan=False), encoding="utf-8")
    temp.replace(BANK)
    _load.cache_clear()
    return len(bank)


@lru_cache(maxsize=1)
def _load(path, modified):
    return json.loads(path.read_text(encoding="utf-8"))


def _bank():
    try:
        return _load(BANK, BANK.stat().st_mtime_ns)
    except FileNotFoundError:
        return _FALLBACK


def count():
    return len(_bank())


def practice_keys():
    """Public drill identifiers for browser-local progress. No solver answers."""
    return sorted(_bank())


def _lookup(key):
    if not isinstance(key, str) or key not in (bank := _bank()):
        raise ValueError("Unknown drill key")
    return bank[key]


def drill(key=None):
    if key is None:
        key = random.choice(tuple(_bank()))
    row = _lookup(key)
    return {k: row[k].copy() if isinstance(row[k], list) else row[k] for k in PUBLIC}


@lru_cache(maxsize=1024)
def made_hand(hole, board):
    """Classify only the cards visible in this exercise."""
    from pokerkit import StandardHighHand
    return StandardHighHand.from_game(hole, board).entry.label.value


def practice_pool(filters):
    """Count available choices while holding the other filters fixed."""
    base_fields = ("street", "seat", "pot_type")
    fields = (*base_fields, "strength", "situation", "minimum")
    if (not isinstance(filters, dict) or not set(filters) <= set(fields)
            or not all(isinstance(v, str) for v in filters.values())):
        raise ValueError("Invalid practice filter")
    # Return the additional dimensions only when requested by this client.
    thresholds = ("10","20","50")
    minimum = filters.get("minimum","")
    if minimum and minimum not in thresholds:
        raise ValueError("Invalid minimum pot")
    counts = {field: {} for field in fields if field in (*base_fields,"strength") or field in filters}
    keys = []
    for key, row in _bank().items():
        values = {field: str(row[field]) for field in base_fields}
        if "situation" in filters:
            values["situation"] = "facing" if "Call" in row["actions"] else "free"
        values["strength"] = made_hand("".join(row["hole"]), "".join(row["board"]))
        failed = {k for k,v in filters.items() if k!="minimum" and v and values[k]!=v}
        if "minimum" in filters:
            # The current pot includes the last wager. Add only the chips needed to call.
            seat = row["seat"]
            matched = row["pot"] + (row["stacks"][seat] - row["stacks"][1-seat])
            if not failed:
                for limit in thresholds:
                    if matched >= 100*int(limit):
                        bucket = counts["minimum"]
                        bucket[limit] = bucket.get(limit,0)+1
            if minimum and matched < 100*int(minimum):
                failed.add("minimum")
        if not failed:
            keys.append(key)
        for k, v in values.items():
            if not failed or failed == {k}:
                counts[k][v] = counts[k].get(v, 0) + 1
    return keys, counts


def related_choices():
    """Advertise only the street and decision types available in this installation."""
    return sorted({f"{r['street']}:{'facing' if 'Call' in r['actions'] else 'free'}"
                   for r in _bank().values()})


def related_drill(target):
    """Find a similar training example. Never infer a grade for the original hand."""
    strengths = ("High card", "One pair", "Two pair", "Three of a kind", "Straight",
                 "Flush", "Full house", "Four of a kind", "Straight flush")
    fields = {"street", "seat", "pot", "call"}
    if (not isinstance(target, dict) or set(target) != fields | {"strength"}
            or any(type(target[f]) is not int for f in fields)
            or target["street"] not in (1, 2, 3) or target["seat"] not in (0, 1)
            or target["strength"] not in strengths
            or not 0 <= target["call"] < target["pot"]
            or target["pot"] + target["call"] > 40000):
        raise ValueError("Invalid review decision")
    situation = "facing" if target["call"] else "free"
    keys, choices = practice_pool(dict(street=str(target["street"]), situation=situation, minimum=""))
    if not keys:
        raise ValueError("No related drill for this decision")
    total = target["pot"] + target["call"]
    price = target["call"] / total
    bank = _bank()

    def distance(key):
        row = bank[key]
        seat = row["seat"]
        cost = row["stacks"][seat] - row["stacks"][1-seat]
        matched = row["pot"] + cost
        strength = made_hand("".join(row["hole"]), "".join(row["board"]))
        # Keep large pots together. Resolve exact ties without consulting the answer.
        return ((matched >= 2000) != (total >= 2000), strength != target["strength"],
                seat != target["seat"], abs(cost/matched - price), abs(matched - total))

    # Let the browser prefer unseen questions locally. Never send its score history.
    ranked = sorted((distance(key), key) for key in keys)
    closest = [key for score, key in ranked if score == ranked[0][0]]
    return dict(drill(closest[0]), pool=len(keys), choices=choices,
                alternatives=[drill(key) for key in closest[1:]])


def round_pick(keys, previous, cursor):
    """Shuffle a filtered bank once. Replaying a request returns the same key."""
    n = len(keys)
    if (not isinstance(cursor, dict) or set(cursor) != {"seed","index","offset"}
            or not all(type(v) is int for v in cursor.values())
            or not 0 <= cursor["seed"] < 2**32 or not 0 <= cursor["index"] < n
            or not 0 <= cursor["offset"] < n):
        raise ValueError("Invalid practice round")
    order = sorted(keys)
    random.Random(cursor["seed"]).shuffle(order)
    index, offset = cursor["index"], cursor["offset"]
    if not index and n > 1 and order[offset] == previous:
        offset = (offset+1) % n
    if index and order[(offset+index-1) % n] != previous:
        raise ValueError("Practice round changed. Choose another filter.")
    key = order[(offset+index) % n]
    following = dict(cursor, index=index+1, offset=offset) if index+1 < n else None
    return key, following


def grade(key, index, *, question=None):
    from pokerkit import StandardHighHand

    row = _lookup(key)
    # A tab may still show the old bank. Check against the same row we grade.
    if question is not None and question != {k: row[k] for k in PUBLIC}:
        raise ValueError("This drill changed. Skip the drill to continue. Your score has not changed.")
    evs, mix = row.get("evs"), row.get("mix")
    actions = row.get("actions")
    if (not isinstance(actions, list) or len(actions) < 2 or not all(isinstance(a, str) and a for a in actions)
            or len(set(actions)) != len(actions)
            or not isinstance(evs, list) or len(evs) != len(actions)
            or not isinstance(mix, list) or len(mix) != len(actions)
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in evs)
            or any(type(p) not in (int, float) or not 0 <= p <= 1 for p in mix)
            or not math.isclose(sum(mix), 1., abs_tol=1e-5)):
        raise ValueError("Inconsistent solver result. Your score has not changed.")
    if type(index) is not int or not 0 <= index < len(evs):
        raise ValueError("Invalid action index")
    best = max(range(len(evs)), key=lambda i: (evs[i], mix[i]))
    gap = (evs[best] - evs[index]) / 100
    hand = StandardHighHand.from_game("".join(row["hole"]), "".join(row["board"]))
    cards = " ".join(map(repr, hand.cards))
    reason = (f"Your best five cards are {cards} ({hand.entry.label.value.lower()}). "
              f"The solver uses {row['actions'][index]} {frequency(mix[index])} of the time (EV {evs[index]:.2f} chips). "
              f"{row['actions'][best]} has the highest estimated EV ({evs[best]:.2f} chips). "
              "These estimates apply only to the solver ranges and bet sizes. Small EV differences may reflect solver error.")
    return dict(mix=mix.copy(), evs=evs.copy(), gap_bb=gap, reason=reason, best=best,
                strength=hand.entry.label.value)


if __name__ == "__main__":
    print(build())
