"""Attribute previously played pots. Never export cards, decisions or training labels."""
from collections import Counter
from functools import lru_cache
from itertools import combinations
import json

from engine.deal import make_deal
from eval import history_metrics as metrics
from eval.history_drift import inspect
from eval.history_streets import matched
from eval.hunl_progress import rank

OUT = metrics.CANDIDATES / "history_showdowns01"
MIN_POT = 2_000
GROUPS = ("fold", "small showdown", "different types", "same type", "kicker", "split")


@lru_cache(maxsize=400)
def scores(key):
    deal = make_deal(*map(int, key.split(":")))
    return tuple(max(map(rank, combinations(pair+deal.deck[4:9], 5))) for pair in deal.hole)


def margin(a, b):
    if a == b:
        return "split"
    if a[0] != b[0]:
        return "different types"
    # Compare the pair, two pairs, trips or quads before the spare cards.
    groups = {1:1, 2:2, 3:1, 7:1}.get(a[0])
    if groups and a[1:1+groups] == b[1:1+groups]:
        return "kicker"
    return "same type"


def outcome(row):
    amounts, folded = matched(row)
    if folded:
        return "fold"
    put_in = sum(amounts)
    hands = scores(row["deal"])
    seat = row["seat"]
    a, b = hands[seat], hands[1-seat]
    if ((a>b)-(a<b))*put_in != row["chips"]:
        raise ValueError("Incorrect showdown winner")
    # A split pot still has a positive matched investment.
    return margin(a,b) if 2*put_in >= MIN_POT else "small showdown"


def count(rows):
    cells = {k:Counter() for k in GROUPS}
    for row in rows:
        chips = row["chips"]
        cells[outcome(row)].update(hands=1, chips=chips, wins=int(chips>0), losses=int(chips<0))
    return cells


def summarize(blocks):
    if not blocks:
        raise ValueError("No paired blocks")
    n = metrics.PAIR_SIZE*len(blocks)
    out = {}
    for label in GROUPS:
        totals = [Counter(),Counter()]
        delta = []
        for old,new in blocks:
            totals[0].update(old[label])
            totals[1].update(new[label])
            delta.append((new[label]["chips"]-old[label]["chips"])/metrics.PAIR_SIZE)
        out[label] = dict(adaptive=totals[0], large=totals[1], interval95=metrics.interval(delta),
                          delta_bb100=(totals[1]["chips"]-totals[0]["chips"])/n)
    for policy in ("adaptive","large"):
        if sum(row[policy]["hands"] for row in out.values())!=n:
            raise ValueError("Incomplete hand counts")
    return dict(hands=n,groups=out)


def paired_blocks(out):
    """Yield verified two-policy blocks without writing the archived matches."""
    from eval import deep_report as report
    source = report.read(report.ROOT/"results.json")
    if not source.get("done") or report.ARMS != ("adaptive","large") or report.cm.BLOCK != 100:
        raise ValueError("Unexpected reference")
    signatures = {(a,n):report.signature(n,a) for a in report.ARMS for n in report.NAMES}
    seen = {}
    for name in report.NAMES:
        for i in range(report.cm.BLOCKS):
            if any((p/"PAUSE").exists() for p in (out,report.ROOT,*list(out.parents)[:3])):
                raise SystemExit("Paused")
            checked = report.pair(name,i,signatures,seen)
            if checked is None:
                raise ValueError("Missing source block")
            totals = checked[0]
            rows = [report.read(report.ROOT/arm/name/f"block{i:03d}.json")["rows"]
                    for arm in report.ARMS]
            for stream,field in zip(rows,("old","new"),strict=True):
                if sum(row["chips"] for row in stream)!=totals[field]:
                    raise ValueError("Mismatched block returns")
            clean = not inspect(*rows)["events"] and not totals["timeouts"]
            yield name, source[name], rows, clean


def audit():
    result, source, batches, clean = {}, {}, {}, {}
    for name,expected,rows,keep in paired_blocks(OUT):
        source[name] = expected
        block = tuple(count(stream) for stream in rows)
        batches.setdefault(name,[]).append(block)
        if keep:
            clean.setdefault(name,[]).append(block)
    for name,blocks in batches.items():
        full = summarize(blocks)
        for arm,field in (("adaptive","old"),("large","new")):
            cells = full["groups"].values()
            if (full["hands"]!=source[name]["hands"] or
                    sum(g[arm]["chips"] for g in cells)!=source[name][field]):
                raise ValueError("Mismatched reference")
        result[name] = {"all":full,"retained":summarize(clean[name]) if name in clean else None}
        print(name,full["hands"],"hands per policy verified",flush=True)
    return result


if __name__=="__main__":
    results = audit()
    OUT.mkdir(exist_ok=True)
    path = OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != results:
            raise ValueError("Existing report differs")
    else:
        with path.open("x",encoding="utf8") as f:
            json.dump(results,f,indent=2,allow_nan=False)

