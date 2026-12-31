"""Account for both results on each deal when a policy changes how the hand ends."""
from collections import Counter, defaultdict
import json

from eval import history_showdowns as show
from eval import history_metrics as metrics

OUT = metrics.CANDIDATES / "history_transitions01"
ENDINGS = ("fold","small","large")
CELLS = tuple((old,new) for old in ENDINGS for new in ENDINGS)


def ending(group):
    if group not in show.GROUPS:
        raise ValueError("Unknown result")
    return "fold" if group=="fold" else "small" if group=="small showdown" else "large"


def block(control,candidate):
    if len(control)!=metrics.PAIR_SIZE or len(candidate)!=metrics.PAIR_SIZE:
        raise ValueError("Incomplete block")
    table = {key:Counter() for key in CELLS}
    for a,b in zip(control,candidate,strict=True):
        if a["deal"]!=b["deal"] or a["seat"]!=b["seat"]:
            raise ValueError("Different hands")
        x,y = a["chips"],b["chips"]
        left,right = show.outcome(a),show.outcome(b)
        old,new = ending(left),ending(right)
        if old==new=="large" and left!=right:
            raise ValueError("Hand rankings changed on identical cards")
        if "fold" not in (old,new) and (x>0)-(x<0)!=(y>0)-(y<0):
            raise ValueError("Winner changed on identical cards")
        table[old,new].update(hands=1,old=x,new=y,better=int(y>x),worse=int(y<x),
                              changed=int(a["actions"]!=b["actions"]))
    return table


def summarize(blocks,reference):
    n = len(blocks)*metrics.PAIR_SIZE
    if not n or reference["hands"]!=n:
        raise ValueError("Inconsistent sample size")
    totals = {}
    rows = {}
    for key in CELLS:
        old,new = key
        t = Counter(hands=0,old=0,new=0,better=0,worse=0,changed=0)
        for b in blocks:
            t.update(b[key])
        if not 0<=t["better"]+t["worse"]<=t["changed"]<=t["hands"]:
            raise ValueError("Invalid change counts")
        totals[key]=t
        # The category change drops a prior or current fold from the calculation.
        # The paired change keeps both results, even across ending categories.
        large_change=(t["new"] if new=="large" else 0)-(t["old"] if old=="large" else 0)
        paired=[(b[key]["new"]-b[key]["old"])/metrics.PAIR_SIZE for b in blocks]
        rows[old+" to "+new]=dict(t,paired_bb100=(t["new"]-t["old"])/n,
            large_bb100=large_change/n,interval95=metrics.interval(paired))
    for j,(arm,field) in enumerate((("adaptive","old"),("large","new"))):
        for kind in ENDINGS:
            expected=[c[arm] for k,c in reference["groups"].items() if ending(k)==kind]
            for a,b in (("hands","hands"),(field,"chips")):
                actual=sum(c[a] for key,c in totals.items() if key[j]==kind)
                if actual!=sum(c.get(b,0) for c in expected):
                    raise ValueError("Reference ending totals changed")
    if sum(t["hands"] for t in totals.values())!=n:
        raise ValueError("Missing transition")
    related=[k for k in CELLS if "large" in k]
    rates=[sum(b[k]["new"]-b[k]["old"] for k in related)/metrics.PAIR_SIZE for b in blocks]
    return dict(hands=n,rows=rows,large_either=dict(
        hands=sum(totals[k]["hands"] for k in related),
        paired_bb100=sum(totals[k]["new"]-totals[k]["old"] for k in related)/n,
        interval95=metrics.interval(rates)))


def audit():
    reference=json.loads((show.OUT/"report.json").read_text(encoding="utf8"))
    blocks,clean = defaultdict(list),defaultdict(list)
    for name,expected,streams,keep in show.paired_blocks(OUT):
        batch=block(*streams)
        blocks[name].append(batch)
        if keep:
            clean[name].append(batch)
    if not blocks or set(blocks)!=set(reference):
        raise ValueError("Reference opponents changed")
    return {name:dict(all=summarize(blocks[name],ref["all"]),
                      retained=summarize(clean[name],ref["retained"]) if clean[name] else None)
            for name,ref in reference.items()}


if __name__=="__main__":
    results=audit()
    OUT.mkdir(exist_ok=True)
    path=OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8"))!=results:
            raise ValueError("Existing report differs")
    else:
        with path.open("x",encoding="utf8") as f:
            json.dump(results,f,indent=2,allow_nan=False)
    for opponent,info in results.items():
        print(opponent,info["all"]["large_either"])

