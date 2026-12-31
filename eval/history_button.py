"""Read-only comparison of recorded river bets and closing checks on the button."""
from collections import Counter
from functools import lru_cache
import json

from pokerkit import StandardHighHand

from engine.deal import make_deal
from eval import history_metrics as metrics
from eval.history_pairs import ARMS, check_pause, validated
from eval.hunl_progress import settle
from eval.loss_audit import decisions

OUT = metrics.CANDIDATES / "history_button01"
BUTTONS = metrics.PAIR_SIZE // 2
BANDS = ("small", "large")
REPLIES = ("fold", "call", "raise")


@lru_cache(maxsize=256)
def showdown(key):
    deal = make_deal(*map(int, key.split(":")))
    board = "".join(deal.deck[4:9])
    other, button = (StandardHighHand.from_game("".join(cards), board) for cards in deal.hole)
    return (button > other) - (button < other)


def compare(row):
    if row["seat"] != 1:
        return None
    actions = row["actions"]
    trace = decisions(actions)
    i = next((j for j, d in enumerate(trace) if d["street"] == 3), None)
    if i is None or trace[i]["kind"] != "check":
        return None
    tokens = actions.split("/")
    if len(trace) != len(tokens) or len(trace) < i+2:
        raise ValueError("Incomplete river")
    choice = trace[i+1]
    prior = choice["prior"]
    if (choice["actor"] != 1 or choice["call"] or trace[i]["prior"] != prior or
            not 100 <= prior < 20000):
        raise ValueError("Invalid button opportunity")
    sign = showdown(row["deal"])
    check = sign * prior
    if settle(row["deal"], 1, "/".join(tokens[:i+1]+["check"])) != check:
        raise ValueError("Checking payoff differs from PokerKit")
    band = "large" if prior >= 1000 else "small"
    if choice["kind"] == "check":
        if len(trace) != i+2 or row["chips"] != check:
            raise ValueError("Recorded check differs from showdown")
        return band, Counter(checked=1)
    if choice["kind"] not in ("bet", "allin") or len(trace) < i+3:
        raise ValueError("Expected a river bet and reply")
    reply = trace[i+2]
    response = "raise" if reply["kind"] in ("raise","allin") else reply["kind"]
    last = trace[-1]
    if (response not in REPLIES or reply["actor"] != 0 or reply["call"] <= 0 or
            last["kind"] not in ("fold","call") or last["call"] <= 0 or
            (response != "raise" and len(trace) != i+3)):
        raise ValueError("Invalid river reply")
    if last["kind"] == "call":
        payout = sign * (last["prior"] + last["call"])
    else:
        payout = (-1 if last["actor"] == 1 else 1) * last["prior"]
    if row["chips"] != payout or abs(payout)>20000:
        raise ValueError("Unexpected river payoff")
    gain = payout - check
    return band, Counter({"bets":1, response:1, response+"_chips":gain, "played":payout,
                          "check":check, "chips":gain})


def collect(rows):
    if sum(r["seat"]==1 for r in rows) != BUTTONS:
        raise ValueError("Incomplete button sample")
    data = {key:Counter() for key in BANDS}
    for row in rows:
        decision = compare(row)
        if decision is not None:
            group, stats = decision
            data[group].update(stats)
    data["total"] = data["small"].copy()
    data["total"].update(data["large"])  # Counter addition alone drops negative results.
    return data


def score(gains):
    if not gains:
        raise ValueError("Empty button sample")
    chips = sum(gains)
    return dict(chips=chips, bb100=chips/(BUTTONS*len(gains)),
                interval95=metrics.interval([x/BUTTONS for x in gains]))


def summarize(entries):
    stats = Counter()
    for entry in entries:
        stats.update(entry)
    if (stats["bets"] != sum(stats[k] for k in REPLIES) or
            stats["checked"]+stats["bets"] > len(entries)*BUTTONS or
            stats["chips"] != stats["played"]-stats["check"] or
            stats["chips"] != sum(stats[k+"_chips"] for k in REPLIES)):
        raise ValueError("Button totals disagree")
    result = score([v["chips"] for v in entries])
    result.update({k:stats[k] for k in ("bets","checked","played","check")})
    result["replies"] = {k:dict(count=stats[k],chips=stats[k+"_chips"]) for k in REPLIES}
    return result


def report(samples, indexes):
    data = dict(blocks=len(indexes), button_hands=BUTTONS*len(indexes))
    for band in (*BANDS,"total"):
        pairs = [[samples[arm][i][band] for i in indexes] for arm in ARMS]
        part = {k:summarize(entries) for k,entries in zip(ARMS,pairs,strict=True)}
        part["delta"] = score([b["chips"]-a["chips"] for a,b in zip(*pairs,strict=True)])
        data[band] = part
    return data


def audit():
    results = {}
    for name, _, samples, flags, root in validated(collect, OUT):
        check_pause(root, OUT)
        full = report(samples, range(len(flags)))
        retained = report(samples, [i for i,flag in enumerate(flags) if not flag]) if any(flags) else full
        results[name] = dict(all=full, retained=retained)
    return results


if __name__ == "__main__":
    results = audit()
    check_pause(metrics.CANDIDATES / "deep01", OUT)
    OUT.mkdir(exist_ok=True)
    path = OUT / "report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != results:
            raise ValueError("Existing button audit differs")
    else:
        with path.open("x",encoding="utf8") as fp:
            json.dump(results,fp,indent=2,allow_nan=False)
    print("Verified", path)
