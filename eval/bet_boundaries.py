"""Exercise human chip totals and retries against the local heads-up controller.

Enumerate both supported postflop betting trees. Assign a validation deal to
each decision with a legal wager. Run the real bot after each human action.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

from engine.actions import IllegalAction
from engine.hand import BB, SB, Hand, STREET_NAMES
from engine.menus import V1G
from eval.consistency import groups, synthetic
from eval.live_replay import OPENINGS
from learning.portable import WEIGHTS
from riverlab import Table, Match, decide, explain


def require(value, message):
    if not value:
        raise ValueError(message)


def start(deal, prefix):
    hand = Hand(deal, 20000, V1G, action_key="boundaries-" + deal.deal_key)
    for token in prefix:
        hand.apply(token)
    return hand


def paths(classes):
    """Preflop raises and limps, then every nonterminal supported bet sequence."""
    sample = synthetic(classes[0])
    levels = tuple(f"raise:{v}" for v in V1G.preflop_levels)
    paths_to_test = [levels[:i] for i in range(len(levels)+1)] + [("call",)]
    queue = list(OPENINGS.values())
    while queue:
        prefix = queue.pop()
        game = start(sample, prefix)
        if game.over:
            continue
        if game.bounds().agg_min_to is not None:
            paths_to_test.append(prefix)
        queue.extend(prefix + (t,) for t in game.legal() if t != "fold")
    for i, prefix in enumerate(paths_to_test):
        yield classes[i % len(classes)], prefix


def amounts(snapshot):
    low, high = snapshot.bounds.agg_min_to, snapshot.bounds.agg_max_to
    menu = {int(t.split(":")[1]) for t in snapshot.legal if ":" in t}
    targets = {low, high, low+1, high-1}
    for value in menu:
        targets.update((value-1, value, value+1))
    return sorted(v for v in targets if low <= v <= high)


def wager(snapshot, total):
    if total == snapshot.bounds.agg_max_to:
        return f"allin:{total}"
    kind = "raise" if not snapshot.street or snapshot.bounds.call_add else "bet"
    return f"{kind}:{total}"


def submit(table, game, token):
    """Send one move. Return the reply and the saved game, which is a new object after each move."""
    view = game.view()
    request = dict(id=view["id"], seq=view["seq"], action=token)
    result = table.play(request)
    game = table.matches[view["id"]]
    hand = game.hand
    length = len(hand.history)
    require(result["seq"] == view["seq"] + 1, "Incorrect sequence")
    require(table.play(request) == result, "Duplicate request changed response")
    require(table.play(dict(request, action="fold")) == result, "Stale request changed response")
    require(table.matches[view["id"]] is game and len(hand.history) == length, "Duplicate request changed history")
    if not hand.over:
        require(not result["villain"] and not result["review"] and not result["showdown"], "Premature reveal")
    return result, game


def verify_result(game, result):
    hand = game.hand
    require(hand.over and sum(hand.payoffs()) == 0 and sum(result["stacks"]) == 40000, "Chip imbalance")
    require(result["profit"] == result["stacks"][game.seat]-20000, "Incorrect payoff")
    totals = [BB, SB]
    for item in hand.history:
        totals[item.seat] += item.add
    require(len(result["review"]) == len(hand.history), "Incomplete review")
    if hand.history[-1].token == "fold":
        require(not result["villain"] and not result["showdown"], "Cards revealed after fold")
        for note in result["review"]:
            if note["seat"] != game.seat:
                require(note["mix"] == {} and note["source"] == "Hidden hand" and
                        note["reason"] == "No showdown. The opponent's cards and private strategy stay hidden.",
                        "Private strategy revealed")
        winner = 1 - hand.history[-1].seat
        require(result["stacks"][winner] == 20000 + min(totals), "Incorrect fold payout")
    else:
        require(totals[0] == totals[1] and len(result["villain"]) == 2, "Incomplete showdown")
    require(result["pot"] == 2 * min(totals), "Displayed pot includes uncalled chips")
    require(result["returned"] == abs(totals[0]-totals[1]), "Incorrect uncalled amount")
    recipient = totals.index(max(totals)) if totals[0] != totals[1] else None
    require(result["returned_to"] == recipient, "Incorrect uncalled recipient")


def check(case):
    group, prefix = case
    deal = synthetic(group)
    base = start(deal, ())
    notes = []
    for token in prefix:
        s = base.snapshot(base.actor)
        notes.append(explain(s, token, *decide(s)))
        base.apply(token)
    s = base.snapshot(base.actor)
    tally = Counter()
    for total in amounts(s):
        hand = start(deal, prefix)
        game = Match(s.seat, hand, notes.copy(), seq=1)
        table = Table()
        initial = game.view()
        table.matches[initial["id"]] = game
        if not tally:
            for bad in (s.bounds.agg_min_to-1, s.bounds.agg_max_to+1):
                try:
                    table.play(dict(id=initial["id"], seq=1, action=wager(s, bad)))
                except IllegalAction:
                    kept = table.matches[initial["id"]]
                    require(kept.view() == initial and kept.notes == notes, "Rejected wager mutated the table")
                else:
                    raise ValueError("Invalid wager accepted")
                tally["rejected"] += 1
        token = wager(s, total)
        result, game = submit(table, game, token)
        hand = game.hand
        offset = len(prefix)
        step = hand.history[offset]
        require(step.to == total and step.add == total-s.bets[s.seat], "Wager changed")
        custom = token not in s.legal
        if s.street:
            require((step.tree_token is None) == custom, "Menu mismatch")
        if custom:
            require("No grade." in game.notes[offset]["reason"], "Unsupported action graded")
            expected = "Equity fallback"
            if not prefix and token == "raise:200":
                expected = "Preflop Lab 2 BB"
            require(game.notes[offset+1]["source"] == expected, "Wrong custom wager response")
        require(hand.history[offset+1].seat != game.seat, "Missing reply")
        tally["custom" if custom else "menu"] += 1
        while not hand.over:
            # Complete each hand. Raise responses give us human folds to check.
            result, game = submit(table, game, "fold" if "fold" in result["legal"] else "check")
            hand = game.hand
        verify_result(game, result)
        if hand.history[-1].token == "fold":
            tally["human_folds" if hand.history[-1].seat == game.seat else "bot_folds"] += 1
        else:
            tally["showdowns"] += 1
        tally["requests"] += game.seq-1
    return dict(group=group, street=STREET_NAMES[s.street], path=prefix, counts=tally)


def run(out, workers):
    digest = sha256(WEIGHTS.read_bytes()).hexdigest()
    classes = groups()
    totals, streets = Counter(), Counter()
    seen = set()
    out.mkdir(parents=True, exist_ok=False)
    with (out/"paths.jsonl").open("x") as f, ProcessPoolExecutor(max_workers=workers) as pool:
        for row in pool.map(check, paths(classes)):
            totals.update(row["counts"])
            streets[row["street"]] += 1
            seen.add(row["group"])
            f.write(json.dumps(row)+"\n")
    require(seen == set(classes), "Missing validation classes")
    require(totals["custom"] + totals["menu"] == totals["human_folds"] + totals["bot_folds"] + totals["showdowns"],
            "Missing outcomes")
    require(digest == sha256(WEIGHTS.read_bytes()).hexdigest(), "Weights changed")
    report = dict(split="validation", groups=len(seen), weights=digest, paths=streets, totals=totals)
    (out/"summary.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    run(**vars(parser.parse_args()))
