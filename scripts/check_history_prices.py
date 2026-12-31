"""Read-only verification of archived river prices. Run as python -m scripts.check_history_prices."""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import product
import json
from pathlib import Path

from pokerkit import StandardHighHand

from engine.deal import make_deal

BASE = Path(__file__).resolve().parents[1] / "data" / "candidates"
GAMES = BASE / "deep01"
PRICES = BASE / "history_prices01"
DRIFT = BASE / "history_drift01"


def check_pause():
    if any((p / "PAUSE").exists() for p in (GAMES, PRICES, DRIFT, BASE, BASE.parent, BASE.parent.parent)):
        raise SystemExit("Paused")


@lru_cache(maxsize=512)
def showdown(key):
    deal = make_deal(*map(int, key.split(":")))
    a, b = [StandardHighHand.from_game("".join(h), "".join(deal.deck[4:9])) for h in deal.hole]
    return (a > b) - (a < b)


def replay(row):
    # Split at closed betting rounds, without the report's action parser.
    tokens = row["actions"].split("/")
    move = tokens[-1]
    if move not in ("call", "fold"):
        return None
    end = 0
    invested = 0
    for street in range(3):
        start = end
        for end in range(start + 2, len(tokens) + 1):
            if tokens[end-1] in ("call", "check"):
                break
        else:
            return None
        if end == len(tokens):
            return None
        if tokens[end-1] == "call":
            invested += int(tokens[end-2].split(":")[1])
        elif street == 0:
            invested += 100  # Button limped and the big blind checked.
    river = tokens[end:]
    seat = row["seat"]
    if (len(river)-1) % 2 != seat:
        return None
    # Each amount is a total on this street. The last two wagers alone
    # determine the matched pot and the price to the last actor.
    matched = invested + int(river[-2].split(":")[1])
    raised = len(river) >= 3 and river[-3] != "check"
    sunk = invested + (int(river[-3].split(":")[1]) if raised else 0)
    if not 0 < sunk < matched <= 20000:
        raise ValueError("Invalid commitments")
    result = showdown(row["deal"]) * (1 - 2*seat)
    call, fold = result * matched, -sunk
    played, alternative = (call, fold) if move == "call" else (fold, call)
    if played != row["chips"]:
        raise ValueError("Recorded chips disagree with replay")
    key = "/".join(("large" if sunk + matched >= 2000 else "small",
                    "raise" if raised else "bet", move))
    return key, Counter(decisions=1, wins=int(result == 1), ties=int(result == 0),
                        pot=2*matched, cost=matched-sunk, receipts=matched+call,
                        chips=played-alternative)


def compare(data, sample, arm, blocks):
    if sample["blocks"] != blocks or sample["hands"] != blocks*200:
        raise ValueError("Unexpected sample size")
    expected = sample[arm]
    keys = {"/".join(k) for k in product(("small","large"), ("bet","raise"), ("fold","call"))}
    if set(expected) != keys or not set(data) <= keys:
        raise ValueError("Inconsistent groups")
    for key in keys:
        counts = data.get(key, Counter())
        for field in ("decisions", "wins", "ties", "pot", "cost", "receipts", "chips", "blocks"):
            if counts[field] != expected[key][field]:
                raise ValueError(f"{arm}/{key}/{field} differs")


def main():
    check_pause()
    reports = json.loads((PRICES / "report.json").read_text("utf8"))
    archive = json.loads((DRIFT / "report.json").read_text("utf8"))
    for name in ("cfr", "wiz"):
        excluded = {event["block"] for event in archive[name]["events"]}
        if len(excluded) != archive[name]["flagged_blocks"] or not excluded <= set(range(500)):
            raise ValueError("Cannot reproduce filtered sample")
        arms = ("adaptive", "large")
        totals = {(arm, view): defaultdict(Counter) for arm in arms for view in ("all","retained")}
        for index in range(500):
            check_pause()
            paired = None
            for arm in arms:
                block = json.loads((GAMES / arm / name / f"block{index:03d}.json").read_text("utf8"))
                if (block["index"], block["arm"], block["opponent"]) != (index, arm, name):
                    raise ValueError("Wrong block")
                rows = block["rows"]
                ids = {(r["deal"], r["seat"]) for r in rows}
                if (len(rows) != 200 or len(ids) != 200 or (paired is not None and paired != ids)
                        or any(s not in (0,1) or (d,1-s) not in ids for d,s in ids)):
                    raise ValueError("Unpaired deals")
                paired = ids
                group = defaultdict(Counter)
                for row in rows:
                    result = replay(row)
                    if result:
                        key, counts = result
                        group[key].update(counts)
                for key, counts in group.items():
                    counts["blocks"] = 1
                    totals[arm,"all"][key].update(counts)
                    if index not in excluded:
                        totals[arm,"retained"][key].update(counts)
        for arm in arms:
            for view, blocks in (("all",500), ("retained",500-len(excluded))):
                data = totals[arm,view]
                compare(data, reports[name][view], arm, blocks)
                print(name, arm, view, blocks*200, "hands,", sum(g["decisions"] for g in data.values()),
                      "final decisions verified", flush=True)


if __name__ == "__main__":
    main()
