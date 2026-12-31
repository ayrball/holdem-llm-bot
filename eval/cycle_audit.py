"""Audit the benchmark after collection. No imports from the trainer, no model updates."""
from collections import Counter,defaultdict
import csv
import json

from engine.deal import make_deal
from eval.cycle_match import ROOT,BENCH_SEED,BLOCKS,BLOCK,BLOCKED,publish
from eval.cycle_report import check,summarize,score
from eval.loss_audit import decisions
from oracle.clean_data import flop_class,split_for


def risk(trace,seat):
    # Token allin can mean an open bet. Count a raise only if a wager was outstanding.
    raises=[r for r in trace if r["street"] and r["actor"]!=seat and
            r["kind"] in ("raise","allin") and r["call"]>0]
    if raises:
        return "faced_raise"
    own=[r for r in trace if r["actor"]==seat and r["street"]]
    if not own:
        return "preflop"
    a=own[-1]
    return ("river" if a["street"]==3 else "flop_turn")+("_priced" if a["call"] else "_free")


def audit():
    names=("cfr","wiz")
    totals={n:[] for n in names}
    counts={n:defaultdict(Counter) for n in names}
    seen=set()
    tmp=ROOT/"losses.tmp"
    with tmp.open("w",newline="") as out:
        writer=csv.writer(out)
        writer.writerow(["opponent","deal","seat","net_chips","group","actions"])
        for i in range(BLOCKS):
            pair=None
            for name in names:
                data=json.loads((ROOT/"benchmark"/name/f"block{i:03d}.json").read_text())
                rows=data["rows"]
                check(rows,BENCH_SEED+i,["price01"])
                identities={(r["deal"],r["seat"]) for r in rows}
                if pair is None:
                    pair=identities
                    for k,seat in pair:
                        if seat:
                            continue
                        d=make_deal(*map(int,k.split(":")))
                        group=flop_class("".join(d.flop))
                        if k in seen or group in BLOCKED or split_for(group)!="validation":
                            raise ValueError(k)
                        seen.add(k)
                if pair!=identities:
                    raise ValueError("Opponents saw different cards")
                totals[name].append(score(rows))
                for r in rows:
                    trace=decisions(r["actions"])
                    group=risk(trace,r["seat"])
                    v=r["chips"]
                    c=counts[name][group]
                    c.update(hands=1,losses=int(v<0),net_chips=v,gross_lost_chips=max(-v,0))
                    if v<0:
                        writer.writerow([name,r["deal"],r["seat"],v,group,r["actions"]])
                    a=trace[-1]
                    if a["street"]==3 and a["actor"]==r["seat"] and a["kind"]=="call":
                        c.update(river_calls=1,call_vs_fold_chips=v+a["prior"])
    if len(seen)!=BLOCKS*BLOCK:
        raise ValueError("Unexpected deal count")
    baseline=json.loads((ROOT/"benchmark.json").read_text())
    for n in names:
        stats=summarize(totals[n])
        for field in ("hands","net","wins","ties","losses","short_samples","river_vs_fold"):
            if stats[field]!=baseline[n][field]:
                raise ValueError(field)
        for field in ("hands","losses"):
            if sum(c[field] for c in counts[n].values())!=stats[field]:
                raise ValueError(field)
    tmp.replace(ROOT/"losses.csv")
    publish(ROOT/"audit.json",dict(unique_deals=len(seen),groups=counts))
    print(len(seen),"matched deal pairs across opponents",flush=True)


if __name__=="__main__":
    audit()
