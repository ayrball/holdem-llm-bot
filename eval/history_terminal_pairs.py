"""Separate direct closing call/fold switches from other fold/showdown changes."""
from collections import Counter, defaultdict
import json

from eval import history_metrics as metrics
from eval import history_transitions as transitions
from eval.history_pairs import check_pause
from eval.history_showdowns import MIN_POT, paired_blocks
from eval.history_streets import matched
from eval.hunl_progress import settle
from eval.loss_audit import decisions

OUT = metrics.CANDIDATES / "history_terminal_pairs01"
PATHS = ("river", "earlier all-in", "continued", "opponent", "earlier change")
CELLS = ("fold to large", "large to fold", "fold to small", "small to fold")


def compare(old, new):
    """Check a paired hand. All archive hands pass the independent replay before this step."""
    if old["seat"] not in (0, 1) or (old["deal"], old["seat"]) != (new["deal"], new["seat"]):
        raise ValueError("Unmatched hands")
    a, b = old["actions"], new["actions"]
    if a == b and old["chips"] != new["chips"]:
        raise ValueError("Different returns for the same actions")
    added = a == "fold" or a.endswith("/fold")
    if added == (b == "fold" or b.endswith("/fold")):
        return None
    fold, show = (old, new) if added else (new, old)
    for hand in (fold, show):
        if settle(hand["deal"], hand["seat"], hand["actions"]) != hand["chips"]:
            raise ValueError("Incorrect payoff")
    paid, folded = matched(show)
    if folded or not matched(fold)[1]:
        raise ValueError("Missing fold or showdown")
    size = "large" if 2 * sum(paid) >= MIN_POT else "small"
    cell = "fold to " + size if added else size + " to fold"
    stats = Counter(hands=1, old=old["chips"], new=new["chips"], delta=new["chips"]-old["chips"])
    prefix = fold["actions"].split("/")[:-1]
    moves = show["actions"].split("/")
    if moves[:len(prefix)] != prefix:
        return cell, "earlier change", stats
    if len(moves) <= len(prefix):
        raise ValueError("Incomplete response")
    action = decisions(fold["actions"])[-1]
    if action["actor"] != fold["seat"]:
        return cell, "opponent", stats
    if len(moves) != len(prefix)+1:
        return cell, "continued", stats

    # The two actions close betting. Exclude sunk chips from the decision price.
    due, prior = action["call"], action["prior"]
    total = 2 * sum(paid)
    if (moves[-1] != "call" or due <= 0 or total != 2*(prior+due)
            or (action["street"] != 3 and total != 40_000)):
        raise ValueError("Invalid closing decision")
    receipt = show["chips"] + total//2
    if (receipt not in (0, total//2, total)
            or stats["delta"] != (receipt-due)*(1 if added else -1)):
        raise ValueError("Closing returns disagree")
    stats.update(wins=int(receipt == total), ties=int(receipt == total//2),
                 losses=int(receipt == 0), price=due, receipts=receipt)
    return cell, "river" if action["street"] == 3 else "earlier all-in", stats


def block(old, new):
    if len(old) != metrics.PAIR_SIZE or len(new) != len(old):
        raise ValueError("Incomplete paired block")
    cells = defaultdict(Counter)
    for left, right in zip(old, new, strict=True):
        result = compare(left, right)
        if result:
            cell, path, stats = result
            cells[cell, path].update(stats)
    return dict(cells)


def summarize(blocks, reference):
    n = len(blocks)*metrics.PAIR_SIZE
    if not n or reference["hands"] != n:
        raise ValueError("Incorrect block count")
    if any(cell not in CELLS or path not in PATHS for b in blocks for cell, path in b):
        raise ValueError("Unknown group")

    def measure(keys):
        totals = Counter(hands=0, old=0, new=0, delta=0)
        rates = []
        for b in blocks:
            change = 0
            for key in keys:
                if key in b:
                    totals.update(b[key])
                    change += b[key]["delta"]
            rates.append(change/metrics.PAIR_SIZE)
        if totals["delta"] != totals["new"]-totals["old"]:
            raise ValueError("Changed chip total")
        return dict(totals, bb100=totals["delta"]/n,
                    interval95=metrics.interval(rates) if totals["hands"] else None,
                    active_blocks=sum(any(key in b for key in keys) for b in blocks))

    rows = {}
    for cell in CELLS:
        paths = {path:measure([(cell, path)]) for path in PATHS}
        for field in ("hands", "old", "new"):
            if sum(row[field] for row in paths.values()) != reference["rows"][cell][field]:
                raise ValueError("Ending transition mismatch")
        rows[cell] = paths
    return dict(hands=n, rows=rows, closing=measure([(c,p) for c in CELLS for p in PATHS[:2]]),
                large_river=measure([(c,"river") for c in CELLS if "large" in c]))


def audit():
    reference = json.loads((transitions.OUT/"report.json").read_text(encoding="utf8"))
    blocks = defaultdict(list)
    retained = defaultdict(list)
    for name, _, arms, keep in paired_blocks(OUT):
        check_pause(metrics.CANDIDATES/"deep01", OUT)
        data = block(*arms)
        blocks[name].append(data)
        if keep:
            retained[name].append(data)
    if set(blocks) != set(reference) or set(blocks) != {"cfr", "wiz"}:
        raise ValueError("Opponent mismatch")
    result = {}
    for name, all_blocks in blocks.items():
        check_pause(metrics.CANDIDATES/"deep01", OUT)
        full = summarize(all_blocks, reference[name]["all"])
        clean = summarize(retained[name], reference[name]["retained"])
        result[name] = dict(all=full, retained=clean)
    return result


if __name__ == "__main__":
    results = audit()
    check_pause(metrics.CANDIDATES/"deep01", OUT)
    path = OUT/"report.json"
    OUT.mkdir(exist_ok=True)
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != results:
            raise ValueError("Existing report differs")
    else:
        with path.open("x", encoding="utf8") as f:
            json.dump(results, f, indent=2, allow_nan=False)
    for name, report in results.items():
        print(name, report["all"]["closing"])

