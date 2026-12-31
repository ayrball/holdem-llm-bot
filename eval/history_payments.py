"""Verify the cost of continuing after the first large wager on frozen paired hands."""
from collections import Counter
import json

from eval import history_first_price as first
from eval.history_first_price_view import validate
from eval.history_pairs import ARMS, check_pause, validated
from eval.hunl_progress import settle
from eval.loss_audit import decisions

OUT = first.metrics.CANDIDATES / "history_payments01"
GROUPS = ("call", "raise")
CHIPS = ("gain", "loss", "price", "extra", "later", "change")
COUNTS = ("hands", "losses", "paid_later")


def payments(row):
    """Count contributions above folding. Final losses never contain uncalled chips."""
    street, result = first.first_price(row)
    if street == "none" or result["fold"]:
        return None
    reply = "call" if result["call"] else "raise"
    seat, net = row["seat"], row["chips"]
    if settle(row["deal"], seat, row["actions"]) != net:
        raise ValueError("Unverified result")
    change = result["change"]
    if change >= 0:
        return reply, Counter(hands=1, gain=change, change=change)
    # First payment is the difference in paid chips between our first two
    # decisions. If we never act again, all the loss was paid immediately.
    own = [d for d in decisions(row["actions"]) if d["actor"] == seat]
    i = next(j for j, d in enumerate(own) if d["street"] and d["call"]
             and 2*(d["prior"]+d["call"]) >= first.MINIMUM)
    initial = own[i]
    after = own[i+1]["prior"] if i+1 < len(own) else -net
    price = initial["call"]
    extra = after - initial["prior"] - price
    later = -net - after
    if (min(later, extra) < 0 or (extra > 0) != (reply == "raise")
            or price + extra + later != -change):
        raise ValueError("Inconsistent payment ledger")
    return reply, Counter(hands=1, losses=1, paid_later=int(later > 0),
                          loss=-change, price=price, extra=extra, later=later, change=change)


def collect(rows):
    if len(rows) != first.metrics.PAIR_SIZE:
        raise ValueError("Incomplete block")
    groups = {key: Counter() for key in (*GROUPS, "both")}
    for row in rows:
        record = payments(row)
        if record:
            reply, stats = record
            groups[reply].update(stats)
            groups["both"].update(stats)
    return groups


def report(samples, indexes, reference):
    size = len(indexes) * first.metrics.PAIR_SIZE
    if not size or size != reference["hands"]:
        raise ValueError("Sample size changed")
    result = {"hands": size}
    for group in (*GROUPS, "both"):
        blocks = {arm: [samples[arm][i][group] for i in indexes] for arm in ARMS}
        result[group] = {}
        for arm, values in blocks.items():
            ref = reference["faced"][arm]
            expected_n = ref[group] if group in GROUPS else ref["call"] + ref["raise"]
            expected = ref[group+"_change"] if group in GROUPS else ref["change"]["chips"]
            totals = Counter()
            for b in values:
                if (not 0 <= b["paid_later"] <= b["losses"] <= b["hands"] <= first.metrics.PAIR_SIZE
                        or min(b[k] for k in CHIPS[:-1]) < 0
                        or b["loss"] != b["price"]+b["extra"]+b["later"]
                        or b["gain"]-b["loss"] != b["change"]):
                    raise ValueError("Invalid block accounting")
                totals.update(b)
            if totals["hands"] != expected_n or totals["change"] != expected:
                raise ValueError("First price report changed")
            result[group][arm] = {k: totals[k] for k in COUNTS}
            result[group][arm].update({k:first.score([b[k] for b in values]) for k in CHIPS})
        result[group]["delta"] = {k:first.score([new[k]-old[k] for old,new in
            zip(*(blocks[a] for a in ARMS),strict=True)]) for k in CHIPS}
    for arm in (*ARMS,"delta"):
        both = result["both"][arm]
        if both["change"] != reference["faced"][arm]["change"]:
            raise ValueError("Paired estimates changed")
        for k in CHIPS:
            if sum(result[g][arm][k]["chips"] for g in GROUPS) != both[k]["chips"]:
                raise ValueError("Incorrect reply sum")
    return result


def audit():
    ref = json.loads((first.OUT/"report.json").read_text(encoding="utf8"))
    results = {}
    for name, archive, samples, flags, root in validated(collect, OUT):
        results[name] = {}
        for scope in ("all", "retained"):
            check_pause(root, OUT)
            if scope == "retained" and not any(flags):
                results[name][scope] = results[name]["all"]
                continue
            validate(ref[name][scope], archive[scope])
            indexes = [i for i,flag in enumerate(flags) if scope=="all" or not flag]
            results[name][scope] = report(samples, indexes, ref[name][scope])
    return results


if __name__ == "__main__":
    results = audit()
    check_pause(first.metrics.CANDIDATES/"deep01", OUT)
    OUT.mkdir(exist_ok=True)
    path = OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != results:
            raise ValueError("Existing report differs")
    else:
        with path.open("x", encoding="utf8") as stream:
            json.dump(results, stream, indent=2, allow_nan=False)
    print("Verified", path)
