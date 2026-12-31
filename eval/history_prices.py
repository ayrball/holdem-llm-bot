"""Audit final river prices in archived games. No fitting or new games."""
from collections import Counter, defaultdict
from itertools import product
import json

from eval import history_metrics as metrics
from eval.history_calls import closing_choice
from eval.history_pairs import ARMS, validated, check_pause
from eval.loss_audit import decisions

OUT = metrics.CANDIDATES / "history_prices01"
GROUPS = tuple(product(("small", "large"), ("bet", "raise"), ("call", "fold")))


def collect(rows):
    """Work entirely in chips. Earlier bets stay sunk for both alternatives."""
    groups = defaultdict(Counter)
    for row in rows:
        result = closing_choice(row)
        if result is None:
            continue
        move, gain = result
        trace = decisions(row["actions"])
        last = trace[-1]
        opening = next(x["prior"] for x in trace if x["street"] == 3)
        total = 2*(last["prior"]+last["call"])
        cost = last["call"]
        current = total-cost
        paid = last["prior"]-opening
        if paid < 0 or not 0 < cost < current or total > 40000:
            raise ValueError("Invalid river ledger")
        # Whether a call would win has no effect on the membership of the group.
        key = ("large" if current >= 2000 else "small", "raise" if paid else "bet", move)
        receipt = cost + (gain if move == "call" else -gain)
        if receipt not in (0, total//2, total):
            raise ValueError("Unrecognized showdown amount")
        groups[key].update(n=1, called_pot=total, price=cost, receipts=receipt, gain=gain,
                           wins=int(receipt == total), ties=int(receipt == total//2))
    return dict(groups)


def summarize(blocks):
    if not blocks:
        raise ValueError("No complete blocks")
    result = {}
    for key in GROUPS:
        entries = [b.get(key, Counter()) for b in blocks]
        totals = Counter()
        for entry in entries:
            totals.update(entry)
        count = totals["n"]
        volume = totals["called_pot"]
        margin = totals["receipts"] - totals["price"]
        if (totals["gain"] != (margin if key[2]=="call" else -margin) or
                not 0 <= totals["wins"]+totals["ties"] <= count or
                not 0 <= totals["receipts"] <= volume or
                not 0 <= 2*totals["price"] <= volume or bool(count) != bool(volume)):
            raise ValueError("Closing price totals differ")
        rates = [entry["gain"]/metrics.PAIR_SIZE for entry in entries]
        result["/".join(key)] = dict(
            decisions=count, wins=totals["wins"], ties=totals["ties"],
            blocks=sum(e["n"]>0 for e in entries), pot=volume,
            cost=totals["price"], receipts=totals["receipts"],
            required=totals["price"]/volume if volume else None,
            observed=totals["receipts"]/volume if volume else None,
            chips=totals["gain"], bb100=totals["gain"]/(len(blocks)*metrics.PAIR_SIZE),
            interval95=metrics.interval(rates) if count else None)
    return result


def reconcile(rows, reference, endings):
    for move in ("call","fold"):
        subset = [r for key,r in rows.items() if key.endswith("/"+move)]
        if (sum(r["decisions"] for r in subset) != reference[move]["decisions"] or
                sum(r["chips"] for r in subset) != reference[move]["chips"]):
            raise ValueError("Final moves disagree with archived comparison")
    raises = sum(v["decisions"] for k,v in rows.items() if k.endswith("/raise/fold"))
    if raises != endings["Riverlab folded"]["funded"]:
        raise ValueError("Earlier river investment does not match the street ledger")


def audit():
    results = {}
    for name, archive, samples, flags, root in validated(collect, OUT):
        results[name] = {}
        for view in ("all","retained"):
            check_pause(root, OUT)
            selected = [i for i,flag in enumerate(flags) if view=="all" or not flag]
            data = dict(blocks=len(selected),hands=metrics.PAIR_SIZE*len(selected))
            for arm in ARMS:
                if view=="retained" and not any(flags):
                    data[arm] = results[name]["all"][arm]
                    continue
                check_pause(root, OUT)
                data[arm] = summarize([samples[arm][i] for i in selected])
                if view=="all":
                    reconcile(data[arm],archive["river"][arm],archive["river_ends"][arm])
            results[name][view] = data
    return results


if __name__ == "__main__":
    result = audit()
    OUT.mkdir(exist_ok=True)
    path = OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != result:
            raise ValueError("Existing audit differs")
    else:
        with path.open("x",encoding="utf8") as output:
            json.dump(result,output,indent=2,allow_nan=False)
    print("Verified",path)

