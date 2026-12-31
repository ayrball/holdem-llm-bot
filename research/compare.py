"""Compare one shared flop decision against the local trace prefix. Read only."""
import gzip
import hashlib
import itertools
import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from oracle.clean_data import CARDS, SUITS, flop_class

ACTIONS = ("check", "bet 165", "bet 375")
TRACE = Path("data/external/trace.raw")


def cards(s):
    return tuple(sorted(s[i:i+2] for i in range(0, len(s), 2)))


def translations(board, hand, target):
    """Keep all suit mappings. Never choose one based on strategy agreement."""
    if len(hand) != 4 or len(set(cards(board + hand))) != 5 or not CARDS.issuperset(cards(hand)):
        raise ValueError("invalid private cards")
    result = set()
    for suits in itertools.permutations(SUITS):
        table = str.maketrans(SUITS, "".join(suits))
        if cards(board.translate(table)) == cards(target):
            result.add(cards(hand.translate(table)))
    return result


def check_cards(s, m):
    ranks = "Two Three Four Five Six Seven Eight Nine Ten Jack Queen King Ace".split()
    names = {r + " of " + suit: rank + suit[0].lower()
             for r, rank in zip(ranks, "23456789TJQKA")
             for suit in ("Club", "Diamond", "Heart", "Spade")}
    before, flop = s.split("The flop comes ")
    private = before.split("your holding is [")[1].split("]")[0].split(" and ")
    public = flop.split(", then ")[0].split(", ")
    if (tuple(sorted(names[c] for c in private)) != cards(m["hero_hand"])
            or tuple(sorted(names[c] for c in public)) != cards(m["board"])):
        raise ValueError("trace metadata disagrees with scenario")


def shared(d):
    m, s = d["metadata"], d["scenario"]
    return (d["ok"] is True and (m["matchup"], m["street"], m["to_act"]) == ("SRP", "flop", "SB")
            and d["gold_action"] in ACTIONS and 0 <= m["action_freq"] <= 1
            and re.search(r"^The flop comes [^,]+, [^,]+, [^,]+, then BB checked\.$", s, re.M)
            and all(x in s.splitlines() for x in (
                "The small blind is 50 chips and the big blind is 100 chips. Everyone started with 20000 chips.",
                "Before the flop, SB raised, BB called.",
                "Your current stack: 19750 chips.",
                "Legal actions: check, bet 165, bet 375."))
            and "the current pot size is 500 chips," in s)


@lru_cache(None)
def local(path):
    with gzip.open(path) as f:
        root, node = json.loads(next(f)), json.loads(next(f))
    if not (root["path"] == [] and root["player"] == 0 and root["actions"][0]["kind"] == "check"
            and root["board"] == node["board"] and "".join(node["board"]) == path.name[:6]
            and node["path"] == [{"type": "action", "index": 0}] and node["player"] == 1
            and node["put"] == [250, 250] and node["pot"] == 500 and node["street"] == 0
            and [(a["kind"], a["amount"]) for a in node["actions"]] ==
            [("check", 0), ("bet", 165), ("bet", 375)]):
        raise ValueError(f"unexpected local decision in {path}")
    return {cards(h["combo"]): h["strategy"] for h in node["hands"]}


def compare():
    files = {}
    for split in ("train", "validation"):
        for path in Path("data/clean", split, "srp200_lab/v1g").glob("*.jsonl.gz"):
            key = flop_class(path.name[:6])
            if key in files:
                raise ValueError("duplicate flop class")
            files[key] = path
    stats, labels, splits = Counter(), Counter(), Counter()
    seen, boards = set(), set()
    errors, probabilities, frequencies = [], [], []
    digest = hashlib.sha256()
    with TRACE.open("rb") as src:
        for line in src:
            digest.update(line)
            if not line.endswith(b"\n"):
                stats["partial"] += 1
                continue
            d = json.loads(line)
            stats["complete"] += 1
            if not shared(d):
                continue
            stats["shared"] += 1
            m = d["metadata"]
            check_cards(d["scenario"], m)
            key = flop_class(m["board"])
            if key not in files:
                stats["no_board"] += 1
                continue
            path = files[key]
            options = translations(m["board"], m["hero_hand"], path.name[:6])
            if (key, min(options)) in seen:
                stats["duplicate"] += 1
                continue
            seen.add((key, min(options)))
            strategies = local(path)
            if not options.issubset(strategies):
                stats["missing_hand"] += 1
                continue
            p = [sum(strategies[h][i] for h in sorted(options))/len(options) for i in range(3)]
            idx = ACTIONS.index(d["gold_action"])
            stats["matched"] += 1
            stats["top"] += p[idx] == max(p)
            stats["multiple"] += len(options) > 1
            boards.add(key)
            splits[path.parts[2]] += 1
            labels[d["gold_action"]] += 1
            probabilities.append(p[idx])
            frequencies.append(m["action_freq"])
            errors.append(abs(p[idx] - m["action_freq"]))
    if not errors:
        raise ValueError("no shared decisions")
    return dict(sha256=digest.hexdigest(), files=len(files), stats=stats, boards=len(boards),
                labels=labels, splits=splits, local_mean=sum(probabilities)/len(errors),
                trace_mean=sum(frequencies)/len(errors), mae=sum(errors)/len(errors))


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
