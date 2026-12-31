"""Explain frozen paired deltas without selecting on how a hand ended."""
from collections import Counter, defaultdict
import json

from eval import history_metrics as metrics
from eval import history_terminal_pairs as terminal
from eval.history_drift import OUT as DRIFT
from eval.history_pairs import check_pause
from eval.history_showdowns import paired_blocks, MIN_POT
from eval.loss_audit import decisions

OUT = metrics.CANDIDATES / "history_action_changes01"
CHANGES = ("fold to call", "call to fold", "fold to raise", "raise to fold",
           "call to raise", "raise to call", "check to bet", "bet to check", "size")
BANDS = ("large", "small")


def action(token, cost):
    if ":" in token:
        kind, amount = token.split(":")
        if kind not in ("raise", "bet", "allin") or not amount.isdigit() or int(amount) <= cost:
            raise ValueError("Invalid wager")
        return "raise" if cost else "bet"
    if token not in (("fold", "call") if cost else ("check",)):
        raise ValueError("Incompatible passive move")
    return token


def classify(old, new):
    if (old["deal"], old["seat"]) != (new["deal"], new["seat"]) or old["seat"] not in (0, 1):
        raise ValueError("Different hands")
    if old["actions"] == new["actions"]:
        if old["chips"] != new["chips"]:
            raise ValueError("Mismatched return")
        return ("same", "same"), None
    left, right = old["actions"].split("/"), new["actions"].split("/")
    i = next((j for j, (a,b) in enumerate(zip(left,right)) if a != b), None)
    if i is None:
        raise ValueError("Missing paired action")
    point = decisions(old["actions"])[i]
    if point["actor"] != old["seat"]:
        return ("opponent", "opponent"), None
    due = point["call"]
    pot = 2*(point["prior"]+due)
    if not 1 <= point["street"] <= 3 or not 0 <= due < pot <= 40000:
        raise ValueError("Invalid first change")
    a, b = action(left[i], due), action(right[i], due)
    change = "size" if a == b else a+" to "+b
    if change not in CHANGES:
        raise ValueError("Unrecognized change")
    band = "large" if pot >= MIN_POT else "small"
    closing = None
    if {a,b} == {"fold", "call"}:
        folded = old if a == "fold" else new
        if folded["chips"] != -point["prior"]:
            raise ValueError("Invalid fold payoff")
        if point["street"] == 3 or pot == 40000:
            if len(left) != i+1 or len(right) != i+1:
                raise ValueError("Action after closing call")
            closing = "river" if point["street"] == 3 else "earlier all-in"
    return (band, change), closing


def block(old, new):
    if len(old) != metrics.PAIR_SIZE or len(new) != len(old):
        raise ValueError("Incomplete paired block")
    groups, cases, closed = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    changed = [False, False]
    for j,(a,b) in enumerate(zip(old, new, strict=True)):
        key, end = classify(a, b)
        source = metrics.first_diff(a, b, changed[j%2])
        changed[j%2] |= a["actions"] != b["actions"]
        expected = source if source in ("same","opponent") else (
            "large" if source.startswith("20+/") else "small")
        if key[0] != expected:
            raise ValueError("Price band mismatch")
        amount = b["chips"] - a["chips"]
        groups[key].update(hands=1, delta=amount)
        cases[source].update(hands=1, delta=amount)
        if end:
            closed[end].update(hands=1, delta=amount)
    return dict(groups), dict(cases), dict(closed)


def combine(blocks):
    result = defaultdict(Counter)
    for rows in blocks:
        for key, stats in rows.items():
            result[key].update(stats)
    return dict(result)


def summarize(batches, ref, switches):
    n = len(batches)*metrics.PAIR_SIZE
    if not n or n != ref["paired_hands"] or n != switches["hands"]:
        raise ValueError("Inconsistent hand count")
    blocks = [batch[0] for batch in batches]
    closed = combine(batch[2] for batch in batches)
    for k in ("hands", "delta"):
        if sum(x[k] for x in closed.values()) != switches["closing"][k]:
            raise ValueError("Closing switches changed")
    keys = [(band, change) for band in BANDS for change in CHANGES]
    extra = [("same","same"), ("opponent","opponent")]
    if any(key not in keys+extra for b in blocks for key in b):
        raise ValueError("Unknown action group")

    def measure(selected):
        totals = Counter()
        rates = []
        for b in blocks:
            chips = 0
            for key in selected:
                if key in b:
                    totals.update(b[key])
                    chips += b[key]["delta"]
            rates.append(chips/metrics.PAIR_SIZE)
        return dict(hands=totals["hands"], delta=totals["delta"], bb100=totals["delta"]/n,
                    interval95=metrics.interval(rates) if totals["hands"] else None)

    match = measure(keys+extra)
    if (match["hands"], match["bb100"], match["interval95"]) != (n, ref["bb100"], ref["interval95"]):
        raise ValueError("Paired change mismatch")
    result = dict(match=match, same=measure(extra[:1]), opponent=measure(extra[1:]))
    for band in (*BANDS, "both"):
        choices = [key for key in keys if band == "both" or band == key[0]]
        result[band] = {name:measure([k for k in choices if k[1] == name]) for name in CHANGES}
        result[band]["total"] = measure(choices)
    return result


def audit():
    drift = json.loads((DRIFT/"report.json").read_text(encoding="utf8"))
    switches = json.loads((terminal.OUT/"report.json").read_text(encoding="utf8"))
    data = defaultdict(list)
    retained = defaultdict(list)
    source = {}
    for name, ref, arms, keep in paired_blocks(OUT):
        check_pause(metrics.CANDIDATES/"deep01", OUT)
        source[name] = ref
        batch = block(*arms)
        data[name].append(batch)
        if keep:
            retained[name].append(batch)
    if set(data) != {"cfr","wiz"}:
        raise ValueError("Opponent mismatch")
    reports = {}
    for name, batches in data.items():
        if combine(batch[1] for batch in batches) != source[name]["cases"]:
            raise ValueError("First differences changed")
        reports[name] = {}
        for sample, chosen in (("all", batches), ("retained", retained[name])):
            check_pause(metrics.CANDIDATES/"deep01", OUT)
            reports[name][sample] = summarize(chosen, drift[name][sample], switches[name][sample])
    return reports


if __name__ == "__main__":
    results = audit()
    check_pause(metrics.CANDIDATES/"deep01", OUT)
    OUT.mkdir(exist_ok=True)
    path = OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != results:
            raise ValueError("Existing report differs")
    else:
        with path.open("x", encoding="utf8") as f:
            json.dump(results, f, indent=2, allow_nan=False)
    for name, samples in results.items():
        print(name, samples["all"]["large"]["total"])

