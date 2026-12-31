"""Replay changed hands through PokerKit. Save aggregate counts and chip deltas only."""
from collections import Counter, defaultdict
from dataclasses import replace
import json

from engine.deal import make_deal
from engine.hand import Hand, V1G
from eval import history_action_changes as prior
from eval import history_metrics as metrics
from eval.history_pairs import check_pause
from eval.history_showdowns import paired_blocks

OUT = metrics.CANDIDATES / "history_action_replay01"
REPLIES = ("fold", "call", "raise")


def replay(row, index):
    deal = make_deal(*map(int, row["deal"].split(":")))
    game = Hand(deal, 20000, V1G)
    decision = None
    for j, token in enumerate(row["actions"].split("/")):
        if j == index:
            # Each replay draws a fresh opaque hand ID. Compare every other field.
            decision = replace(game.snapshot(game.actor), hand_id="")
        game.apply(token)
    if not game.over or decision is None or game.canon_prefix() != row["actions"]:
        raise ValueError("Incomplete hand replay")
    if (game.payoffs()[row["seat"]] != row["chips"] or sum(game.payoffs()) != 0
            or sum(game.state.stacks) != 40_000):
        raise ValueError("PokerKit payoff mismatch")
    return decision, game.history


def move(item, cost):
    if item.add > cost:
        return "raise" if cost else "bet"
    if item.add == cost:
        return "call" if cost else "check"
    return "fold"


def verify(old, new):
    if old["seat"] not in (0,1) or (old["seat"],old["deal"]) != (new["seat"],new["deal"]):
        raise ValueError("Different paired hands")
    if old["actions"] == new["actions"]:
        if old["chips"] != new["chips"]:
            raise ValueError("Same line with different outcome")
        return "same", None
    left, right = old["actions"].split("/"), new["actions"].split("/")
    index = next((i for i,(a,b) in enumerate(zip(left,right)) if a != b), None)
    if index is None:
        raise ValueError("Missing response")
    point, a = replay(old, index)
    other, b = replay(new, index)
    if point != other:
        raise ValueError("Different decisions")
    if point.seat != old["seat"]:
        return "opponent", None
    pot, price = point.pot, point.bounds.call_add
    band = "large" if pot+price >= 2000 else "small"
    before, after = move(a[index], price), move(b[index], price)
    change = before+" to "+after if before != after else "size"
    reply = None
    if band == "large" and change == "fold to raise":
        # The price facing the opponent is the unmatched part of the raise.
        response = b[index+1]
        reply = move(response, b[index].add-price)
        if response.seat == old["seat"] or reply not in REPLIES:
            raise ValueError("Missing answer to raise")
        if reply == "fold" and new["chips"] - old["chips"] != pot:
            raise ValueError("Uncalled chips inflated the gain")
    return (band,change), reply


def block(old, new):
    if len(old) != metrics.PAIR_SIZE or len(new) != len(old):
        raise ValueError("Incomplete block")
    data = defaultdict(Counter)
    for a,b in zip(old, new, strict=True):
        key, reply = verify(a,b)
        amount = b["chips"]-a["chips"]
        data[key].update(hands=1, delta=amount)
        if reply:
            data[reply].update(hands=1, delta=amount)
    return dict(data)


def summary(blocks, ref):
    n = metrics.PAIR_SIZE*len(blocks)
    if len(blocks) < 2 or n != ref["match"]["hands"]:
        raise ValueError("Unexpected paired sample")
    totals = defaultdict(Counter)
    for b in blocks:
        for key, row in b.items():
            totals[key].update(row)
    expected = {key:ref[key] for key in ("same","opponent")}
    for band in ("small","large"):
        for change in prior.CHANGES:
            expected[band,change] = ref[band][change]
    if set(totals)-set(expected)-set(REPLIES):
        raise ValueError("Unexpected group")
    for key, row in expected.items():
        if any(totals[key][k] != row[k] for k in ("hands","delta")):
            raise ValueError("Replay group mismatch")
    target = ("large","fold to raise")
    if any(sum(totals[key][k] for key in REPLIES) != totals[target][k] for k in ("hands","delta")):
        raise ValueError("Reply totals changed")

    def metric(key):
        stats = totals[key]
        values = [b.get(key, {}).get("delta",0) for b in blocks]
        omit = [(stats["delta"]-x)/(n-metrics.PAIR_SIZE) for x in values]
        return dict(hands=stats["hands"], delta=stats["delta"], bb100=stats["delta"]/n,
                    active_blocks=sum(key in b for b in blocks),
                    omit_one_range=[min(omit),max(omit)] if stats["hands"] else None)
    return dict(paired_hands=n, changed=n-totals["same"]["hands"],
                replayed=2*(n-totals["same"]["hands"]), raises=metric(target),
                replies={k:metric(k) for k in REPLIES})


def audit():
    reference = json.loads((prior.OUT/"report.json").read_text(encoding="utf8"))
    all_blocks, clean = defaultdict(list), defaultdict(list)
    for name, _, arms, keep in paired_blocks(OUT):
        check_pause(metrics.CANDIDATES/"deep01", OUT)
        batch = block(*arms)
        all_blocks[name].append(batch)
        if keep:
            clean[name].append(batch)
    if set(all_blocks) != {"cfr","wiz"}:
        raise ValueError("Incomplete replay")
    return {name:dict(all=summary(rows, reference[name]["all"]),
                      retained=summary(clean[name], reference[name]["retained"]))
            for name,rows in all_blocks.items()}


if __name__ == "__main__":
    data = audit()
    check_pause(metrics.CANDIDATES/"deep01", OUT)
    OUT.mkdir(exist_ok=True)
    path = OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != data:
            raise ValueError("Existing replay differs")
    else:
        with path.open("x", encoding="utf8") as f:
            json.dump(data, f, indent=2, allow_nan=False)
    for name, results in data.items():
        print(name, results["all"])

