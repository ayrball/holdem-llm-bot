"""Measure how many paired results contribute to the all-in card adjustment."""
from collections import Counter,defaultdict
from functools import lru_cache
import json

from eval import history_runouts as hr

OUT = hr.metrics.CANDIDATES / "runout_influence01"


def sensitivity(streams,estimate):
    a,b=streams
    if len(a)!=hr.metrics.PAIR_SIZE or len(b)!=len(a):
        raise ValueError("Incomplete paired block")
    stats=Counter()
    for old,new in zip(a,b,strict=True):
        if old["deal"]!=new["deal"] or old["seat"]!=new["seat"]:
            raise ValueError("Paired hands differ")
        if not (old["actions"].endswith("/call") or new["actions"].endswith("/call")):
            continue
        x,y=(hr.stream([r],estimate) for r in (old,new))
        early=[any(c[s] for s in hr.STREETS) for c in (x,y)]
        if not any(early):
            continue
        delta=y["correction"]-x["correction"]
        stats.update(adaptive=int(early[0]),large=int(early[1]),both=int(all(early)),
                     nonzero=int(delta!=0),positive=int(delta>0),change=delta)
    return stats


def summarize(blocks,reference):
    n=len(blocks)*hr.metrics.PAIR_SIZE
    if len(blocks)<2 or n!=reference["hands"]:
        raise ValueError("Different comparison size")
    total=Counter()
    for row in blocks:
        total.update(row)
    for arm in hr.ARMS:
        if total[arm]!=sum(v["hands"] for v in reference[arm]["streets"].values()):
            raise ValueError("Changed all-in counts")
    units=hr.UNITS
    delta=total["change"]
    if delta/(n*units)!=reference["paired"]["correction_bb100"]:
        raise ValueError("Different paired change")
    changes=[r["change"] for r in blocks]
    omitted=[(delta-c)/((n-hr.metrics.PAIR_SIZE)*units) for c in changes]
    return dict(hands=n,both=total["both"],one=total["adaptive"]+total["large"]-2*total["both"],
                nonzero=total["nonzero"],positive=total["positive"],blocks=len(changes),
                active_blocks=sum(c!=0 for c in changes),correction_bb100=delta/(n*units),
                omit_range=[min(omitted),max(omitted)],
                correction95=hr.metrics.interval([c/(units*hr.metrics.PAIR_SIZE) for c in changes]))


def audit(compare):
    baseline=json.loads((hr.OUT/"report.json").read_text(encoding="utf8"))
    estimate=lru_cache(maxsize=512)(lambda cards:hr.payout(compare,cards))
    data=defaultdict(lambda:dict(all=[],retained=[]))
    for name,_,streams,keep in hr.show.paired_blocks(OUT):
        stats=sensitivity(streams,estimate)
        data[name]["all"].append(stats)
        if keep:
            data[name]["retained"].append(stats)
    if set(data)!=set(baseline):
        raise ValueError("Opponents differ")
    return {k:{m:summarize(v,baseline[k][m]) for m,v in groups.items()} for k,groups in data.items()}


if __name__=="__main__":
    from eval.cuda_equity import CudaEquity
    results=audit(CudaEquity().compare)
    OUT.mkdir(exist_ok=True)
    path=OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8"))!=results:
            raise ValueError("Existing report differs")
    else:
        with path.open("x",encoding="utf8") as f:
            json.dump(results,f,indent=2,allow_nan=False)
    for bot,views in results.items():
        print(bot,views["all"])

