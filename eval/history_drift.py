"""Recheck which player changed each public history first in the frozen deep01 results."""
from collections import Counter

from eval import history_metrics as metrics
from eval.history_returns import Returns
from eval.history_streets import StreetLedger
from eval.history_calls import river_block, river_summary


OUT = metrics.CANDIDATES / "history_drift01"


def inspect(control, candidate):
    """The two streams alternate seats. The stream identifier is the leg, not the seat."""
    previous = [False, False]
    events = []
    totals = Counter()
    for j,(a,b) in enumerate(zip(control,candidate,strict=True)):
        i,leg = divmod(j,2)
        if (a["deal"]!=b["deal"] or a["seat"]!=b["seat"] or a["seat"]!=(i+leg)%2
                or a["prior_hands"]!=i or b["prior_hands"]!=i):
            raise ValueError("Incorrect history or seat")
        if leg and a["deal"]!=control[j-1]["deal"]:
            raise ValueError("Different cards across legs")
        totals["delta"] += b["chips"]-a["chips"]
        if a["actions"]==b["actions"]:
            if a["chips"]!=b["chips"]:
                raise ValueError("Identical actions with different payoffs")
            continue
        key = metrics.first_diff(a,b,previous[leg])
        if key=="opponent":
            totals["opponent_changes"] += 1
            if not previous[leg]:
                events.append(dict(deal=a["deal"],leg=leg,hand=i+1,other_changed=previous[1-leg]))
        previous[leg] = True
    if len(control)%2 or not control:
        raise ValueError("Incomplete duplicate pair")
    return dict(delta=totals["delta"], opponent_changes=totals["opponent_changes"], events=events)


def summarize(blocks):
    if not blocks:
        raise ValueError("Missing histories")
    kept, flagged, events = [], [], []
    for i,block in enumerate(blocks):
        (flagged if block["events"] or block["short"] else kept).append(block["delta"])
        events.extend(dict(block=i,**event) for event in block["events"])
    size = metrics.PAIR_SIZE
    def score(values):
        rates = [v/size for v in values]
        return dict(blocks=len(values), paired_hands=len(values)*size,
                    bb100=sum(values)/(len(values)*size) if values else None,
                    interval95=metrics.interval(rates))
    return dict(all=score([r["delta"] for r in blocks]), retained=score(kept),
                flagged_blocks=len(flagged), flagged_contribution=sum(flagged)/(len(blocks)*size),
                opponent_first_in_hand=sum(b["opponent_changes"] for b in blocks),
                opponent_first_in_stream=len(events), before_either_stream_changed=sum(
                    not e["other_changed"] for e in events), events=events)


def audit():
    from eval import deep_report as report
    if metrics.PAIR_SIZE != 2*report.cm.BLOCK:
        raise ValueError("The match protocol changed")
    source = report.read(report.ROOT/"results.json")
    if not source.get("done"):
        raise ValueError("Missing completed reference")
    signatures = {(a,n):report.signature(n,a) for n in report.NAMES for a in report.ARMS}
    result,seen = {},{}
    for name in report.NAMES:
        blocks = []
        old, new = Returns(), Returns()
        river = {arm:[] for arm in report.ARMS}
        streets = {arm:StreetLedger() for arm in report.ARMS}
        for i in range(report.cm.BLOCKS):
            if any((path/"PAUSE").exists() for path in (OUT,report.ROOT,*list(OUT.parents)[:3])):
                raise SystemExit("Paused")
            audited = report.pair(name,i,signatures,seen)
            if audited is None:
                raise ValueError("Missing reference block")
            totals = audited[0]
            rows = [report.read(report.ROOT/arm/name/f"block{i:03d}.json")["rows"] for arm in report.ARMS]
            block = inspect(*rows)
            old.update(rows[0])
            new.update(rows[1])
            for arm, hands in zip(report.ARMS,rows,strict=True):
                river[arm].append(river_block(hands))
                streets[arm].update(hands)
            if block["opponent_changes"]!=totals["opponent_first"] or block["delta"]!=totals["delta"]:
                raise ValueError("Block totals changed")
            blocks.append(dict(block,short=totals["timeouts"]))
        stats = summarize(blocks)
        if (stats["all"]["bb100"] != source[name]["scores"]["delta"]["bb100"]
                or stats["opponent_first_in_hand"] != source[name]["opponent_first"]
                or stats["all"]["paired_hands"] != source[name]["hands"]):
            raise ValueError("Reference totals changed")
        base = source[name]
        stats["returns"] = {
            "adaptive": old.summary(base["hands"], base["old"], base["previous_wins"]),
            "large": new.summary(base["hands"], base["new"], base["wins"]),
        }
        stats["river"] = {arm:river_summary(group,report.interval) for arm,group in river.items()}
        stats["streets"] = {}
        for arm, key in zip(report.ARMS, ("old","new"), strict=True):
            sums = stats["returns"][arm]["ending"]["Showdown"]
            stats["streets"][arm] = streets[arm].summary(base["hands"],base[key],sums["won"]-sums["lost"])
        stats["river_ends"] = {arm:ledger.river_endings(stats["river"][arm]) for arm,ledger in streets.items()}
        result[name] = stats
        print(name, {k:v for k,v in stats.items() if k not in ("events", "returns", "river", "streets", "river_ends")},flush=True)
    return result


if __name__=="__main__":
    from eval import deep_report as report
    OUT.mkdir(exist_ok=True)
    with report.cm.lt.pc.writer_lock(OUT):
        report.cm.publish(OUT/"report.json",audit())

