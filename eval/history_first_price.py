"""Audit the first large postflop wager faced on each archived hand."""
from collections import Counter
import json

from eval import history_metrics as metrics
from eval.history_pairs import ARMS, check_pause, validated
from eval.hunl_progress import settle
from eval.loss_audit import decisions

OUT = metrics.CANDIDATES / "history_first_price01"
STREETS = ("none", "flop", "turn", "river")
FIELDS = ("net", "baseline", "change")
MINIMUM = 2000  # chips in the pot if Riverlab calls


def first_price(row):
    """Return street and chips. Settled archive rows have already passed the match checks."""
    tokens = row["actions"].split("/")
    traces = decisions(row["actions"])
    seat, net = row["seat"], row["chips"]
    if seat not in (0, 1) or len(tokens) != len(traces) or abs(net) > 20000:
        raise ValueError("Invalid hand")
    for i, d in enumerate(traces):
        if not d["street"] or d["actor"] != seat or not d["call"]:
            continue
        pot = 2 * (d["prior"] + d["call"])
        if not 0 < d["call"] < pot <= 40000 or d["street"] > 3:
            raise ValueError("Invalid wager")
        if pot < MINIMUM:
            continue
        reply = "raise" if d["kind"] == "allin" else d["kind"]
        if reply not in ("fold", "call", "raise"):
            raise ValueError("Invalid reply")
        fold = settle(row["deal"], seat, "/".join(tokens[:i] + ["fold"]))
        if fold != -d["prior"] or (reply == "fold" and net != fold):
            raise ValueError("Fold payoff mismatch")
        return STREETS[d["street"]], Counter({
            "hands": 1, reply: 1, "baseline": fold, "net": net, "change": net - fold,
            reply + "_change": net - fold,
        })
    return "none", Counter(hands=1, baseline=net, net=net, change=0)


def collect(rows):
    if len(rows) != metrics.PAIR_SIZE:
        raise ValueError("Incomplete block")
    groups = {key: Counter() for key in (*STREETS, "faced", "all")}
    for row in rows:
        group, stats = first_price(row)
        groups[group].update(stats)
        groups["all"].update(stats)
        if group != "none":
            groups["faced"].update(stats)
    for key, v in groups.items():
        if (v["baseline"] + v["change"] != v["net"] or v["fold_change"] or
                v["call_change"] + v["raise_change"] != v["change"] or
                (key not in ("all", "none") and v["hands"] != v["fold"] + v["call"] + v["raise"])):
            raise ValueError("First wager accounting error")
    return groups


def score(values):
    n = len(values) * metrics.PAIR_SIZE
    chips = sum(values)
    return dict(chips=chips, bb100=chips/n,
                interval95=metrics.interval([v/metrics.PAIR_SIZE for v in values]))


def report(samples, indexes, reference):
    size = len(indexes) * metrics.PAIR_SIZE
    if not size or reference["paired_hands"] != size:
        raise ValueError("Incorrect scope")
    result = dict(hands=size)
    for group in (*STREETS, "faced", "all"):
        entries = {arm: [samples[arm][i][group] for i in indexes] for arm in ARMS}
        part = {}
        for arm, blocks in entries.items():
            totals = Counter()
            for b in blocks:
                totals.update(b)
            item = {key: totals[key] for key in ("hands", "fold", "call", "raise", "call_change", "raise_change")}
            item.update({f: score([b[f] for b in blocks]) for f in FIELDS})
            part[arm] = item
        pairs = list(zip(*(entries[arm] for arm in ARMS), strict=True))
        part["delta"] = {f: score([b[f]-a[f] for a, b in pairs]) for f in FIELDS}
        result[group] = part
    for arm in ARMS:
        if result["all"][arm]["hands"] != size or sum(result[s][arm]["hands"] for s in STREETS) != size:
            raise ValueError("Missing hand group")
    for key in (*ARMS, "delta"):
        for field in FIELDS:
            total = result["all"][key][field]["chips"]
            faced = result["faced"][key][field]["chips"]
            if (sum(result[s][key][field]["chips"] for s in STREETS) != total or
                    result["none"][key][field]["chips"] + faced != total):
                raise ValueError("Missing chips")
    delta = result["all"]["delta"]["net"]
    if delta["bb100"] != reference["bb100"] or delta["interval95"] != reference["interval95"]:
        raise ValueError("Paired results changed")
    return result


def audit():
    data = {}
    for name, archive, samples, flags, root in validated(collect, OUT):
        check_pause(root, OUT)
        full = report(samples, range(len(flags)), archive["all"])
        for arm in ARMS:
            if full["all"][arm]["net"]["chips"] != sum(s["net"] for s in archive["streets"][arm].values()):
                raise ValueError("Match totals changed")
        check_pause(root, OUT)
        keep = [i for i, flag in enumerate(flags) if not flag]
        retained = report(samples, keep, archive["retained"]) if any(flags) else full
        data[name] = dict(all=full, retained=retained)
    return data


if __name__ == "__main__":
    results = audit()
    check_pause(metrics.CANDIDATES/"deep01", OUT)
    OUT.mkdir(exist_ok=True)
    path = OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != results:
            raise ValueError("Existing report differs")
    else:
        with path.open("x", encoding="utf8") as stream:
            json.dump(results, stream, indent=2, allow_nan=False)
    print("Verified", path)

