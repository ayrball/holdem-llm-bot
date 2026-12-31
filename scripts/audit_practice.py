"""Cross-check the local solver questions against visible betting and comparison data."""
import json
from decimal import Decimal
from itertools import combinations
import re

from pokerkit import StandardHighHand

from learning import drills
from oracle.clean_data import CARDS, flop_class, split_for
from serve import fold_estimates, practice_estimate

OPENING = {"srp200_lab":500, "3bp200_lab":1750}
ACTION = re.compile(r"(Check|Call|Fold)|Bet (\d+(?:\.\d+)?) \((\d+)%\)|Raise (\d+(?:\.\d+)?)")


def check_price(label, pot, paid, actor):
    """Return chips to add on this street. Bet and raise labels give totals."""
    parsed = ACTION.fullmatch(label)
    if not parsed:
        raise ValueError("Unknown solver action")
    passive, amount, percent, raised = parsed.groups()
    call = paid[1-actor]-paid[actor]
    if passive:
        if (passive == "Check") != (call == 0):
            raise ValueError("Wrong passive action")
        return call if passive == "Call" else 0
    total = Decimal(amount or raised)
    if amount and (call or max(paid) or 100*total != pot*int(percent)):
        raise ValueError("Incorrect bet price")
    if raised and (call<=0 or total<=max(paid)):
        raise ValueError("Incorrect raise price")
    matched = 2*total+pot-sum(paid)
    if total <= 0 or matched > 40000:
        raise ValueError("Wager outside stack")
    # Equal starting stacks. Only a shove can be smaller than a full bet or raise.
    # A raise must add at least the last increase above the outstanding price.
    if matched < 40000 and total - max(paid) < max(100, call):
        raise ValueError("Wager below minimum")
    return total-paid[actor]


def decision(row):
    """Use exact fractional chips for solver prices such as 412.50."""
    pot = OPENING[row["pot_type"]]
    stacks = [20000-pot//2]*2
    street, actor, paid = 1, 0, [0,0]
    if (type(row["seat"]) is not int or type(row["street"]) is not int
            or not isinstance(row["history"], list) or not isinstance(row["actions"], list)):
        raise ValueError("Invalid practice decision")
    for entry in row["history"]:
        if not isinstance(entry, str) or not stacks[actor]:
            raise ValueError("Invalid action after stack exhausted or malformed history")
        prefix = f"{drills.STREETS[street-1]} seat {actor} "
        if not entry.startswith(prefix):
            raise ValueError("Wrong action order")
        label = entry[len(prefix):]
        if label == "Fold":
            raise ValueError("Action after fold")
        add = check_price(label, pot, paid, actor)
        pot += add
        stacks[actor] -= add
        paid[actor] += add
        if label == "Call" or (label == "Check" and actor == 1):
            street, actor, paid = street+1, 0, [0,0]
            if street>3:
                raise ValueError("Action after showdown")
        else:
            actor = 1-actor
    if not stacks[actor]:
        raise ValueError("No decision after all-in call")
    if (row["street"],row["seat"],row["pot"],row["stacks"]) != (street,actor,pot,stacks):
        raise ValueError("Replayed question differs")
    expected = ["Check"] if paid[0]==paid[1] else ["Fold","Call"]
    if row["actions"][:len(expected)] != expected:
        raise ValueError("Wrong price options")
    wagers = set()
    for label in row["actions"][len(expected):]:
        if not isinstance(label, str) or label in ("Check", "Call", "Fold"):
            raise ValueError("Unexpected passive option")
        added = check_price(label, pot, paid, actor)
        if added in wagers:
            raise ValueError("Repeated wager size")
        wagers.add(added)


def payoffs(row):
    """Bound node-relative values. Earlier actions may lead to further betting."""
    seat = row["seat"]
    hero, other = row["stacks"][seat], row["stacks"][1-seat]
    call, pot = hero-other, row["pot"]
    # The solver exports small floating point residuals on zero-value folds.
    tolerance = 0.001
    for label, value in zip(row["actions"], row["evs"], strict=True):
        if not -hero-tolerance <= value <= pot+other+tolerance:
            raise ValueError("Value outside available chips")
        if label == "Fold" and abs(value) > tolerance:
            raise ValueError("Fold must have zero value at this decision")
        closes = (label == "Call" and (row["street"] == 3 or other == 0)
                  or label == "Check" and row["street"] == 3 and seat == 1)
        if closes:
            gain = value - (row["evs"][0] if call else 0)
            if not -call-tolerance <= gain <= pot+tolerance:
                raise ValueError("Impossible showdown value")


def showdown_limits(row):
    """A closing river action cannot earn outside the physically possible results."""
    if row["street"]!=3:
        return None
    if "Call" in row["actions"]:
        index=row["actions"].index("Call")
        price=row["stacks"][row["seat"]]-row["stacks"][1-row["seat"]]
        gain=row["evs"][index]-row["evs"][row["actions"].index("Fold")]
    elif row["seat"]==1 and "Check" in row["actions"]:
        price=0
        gain=row["evs"][row["actions"].index("Check")]
    else:
        return None
    # Every possible range is a weighted average of these three outcomes.
    # Once both a win and a loss exist, ties cannot expand the bounds.
    board="".join(row["board"])
    mine=StandardHighHand.from_game("".join(row["hole"]),board)
    available=sorted(CARDS.difference(row["board"]+row["hole"]))
    pot=row["pot"]
    lower,upper=pot,-price
    for a,b in combinations(available,2):
        rival=StandardHighHand.from_game(a+b,board)
        payout=pot if mine>rival else -price if mine<rival else (pot-price)/2
        lower=min(lower,payout)
        upper=max(upper,payout)
        if lower==-price and upper==pot:
            break
    if not lower-.001<=gain<=upper+.001:
        raise ValueError("River value conflicts with the visible cards")
    return lower,upper


def source(key, row):
    cards = row["hole"]+row["board"]
    board = "".join(row["board"][:3])
    if (set(row) != {*drills.PUBLIC,"source_line","source_file","evs","mix"} or
            len(row["hole"]) != 2 or len(row["board"]) != row["street"]+2 or
            len(set(cards)) != len(cards) or not CARDS.issuperset(cards) or
            key != row["key"] or type(row["source_line"]) is not int or row["source_line"]<1 or
            key != f'{row["pot_type"]}-{board}-{row["source_line"]}-{"".join(row["hole"])}' or
            row["source_file"] != f'train/{row["pot_type"]}/v1g/{board}.jsonl.gz' or
            split_for(flop_class(board)) != "train"):
        raise ValueError("Incorrect question identity or partition")


def audit():
    if not drills.BANK.is_file():
        raise ValueError("Missing release practice bank")
    bank = drills._bank()
    def predictions(name):
        return json.loads(drills.BANK.with_name(name+"_predictions.json").read_text(encoding="utf8"))
    model, folds = predictions("drill"), predictions("fold")
    facing = {k for k,r in bank.items() if "Fold" in r["actions"]}
    if not bank or set(model) != set(bank) or set(folds) != facing:
        raise ValueError("Different comparison and practice keys")
    for k,row in bank.items():
        try:
            source(k,row)
            decision(row)
            drills.grade(k,0)
            payoffs(row)
            showdown_limits(row)
            if set(model[k]) != {"actions","mix"} or practice_estimate(model[k],row["actions"]) is None:
                raise ValueError("Invalid practice estimate")
            if k in facing and (set(folds[k]) != {"acpc","trace"} or fold_estimates(folds[k]) is None):
                raise ValueError("Invalid fold estimates")
        except (KeyError, ValueError, TypeError) as error:
            raise ValueError(f"Drill {k}: {error}") from error
    print(f"Verified {len(bank)} questions and practice estimates, {len(folds)} pairs of fold estimates.")


if __name__=="__main__":
    audit()
