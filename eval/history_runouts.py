"""Quantify the effect of later cards in the frozen paired matches. No training."""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations
import json

from engine.deal import make_deal
from eval import history_metrics as metrics
from eval import history_showdowns as show
from eval.cuda_equity import IDS
from eval.loss_audit import decisions
from eval.hunl_progress import winner


OUT = metrics.CANDIDATES / "history_runouts01"
STREETS = ("preflop","flop","turn")
ARMS = ("adaptive","large")
STACK = 20000
# Each average on 990 or 44 final boards is an integer in these units.
UNITS = 1980


def boards(known):
    """Two fixed pairs followed by the actual flop or the actual flop and turn."""
    if len(known) not in (7,8) or len(set(known))!=len(known) or not set(known)<=IDS.keys():
        raise ValueError("Invalid exposed cards")
    prefix = tuple(IDS[c] for c in known)
    unseen = [i for i in range(52) if i not in prefix]
    return [prefix+suffix for suffix in combinations(unseen,9-len(prefix))]


def payout(compare,known):
    """Return seat zero's average net payout, in units of 1/1980 chip."""
    rows = boards(known)
    signs = compare(rows)
    if len(signs)!=len(rows) or not all(s in (-1,0,1) for s in signs):
        raise ValueError("Invalid hand comparison")
    return sum(map(int,signs))*STACK*(UNITS//len(rows))


def stream(rows,estimate):
    """Accumulate changes by the street where betting stopped. Hold flops fixed."""
    result = Counter()
    for row in rows:
        chips = row["chips"]
        result["chips"] += chips
        if not row["actions"].endswith("/call"):
            continue
        trace = decisions(row["actions"])
        last = trace[-1]
        if last["kind"]!="call" or last["call"]<=0:
            raise ValueError("Invalid closing call")
        if last["street"]==3:
            continue
        if (last["street"] not in (0,1,2) or trace[-2]["kind"]!="allin"
                or last["prior"]+last["call"]!=STACK):
            raise ValueError("Unexpected early call")
        seat = row["seat"]
        key = row["deal"]
        if seat not in (0,1) or chips!=winner(key)*STACK*(1-2*seat):
            raise ValueError("Incorrect all-in settlement")
        # The validation protocol restricts flops. A preflop all-in therefore
        # keeps the recorded flop, instead of averaging over unrestricted flops.
        deal = make_deal(*map(int,key.split(":")))
        known = deal.deck[:8 if last["street"]==2 else 7]
        value = estimate(known)*(1-2*seat)
        if type(value) is not int or abs(value)>STACK*UNITS:
            raise ValueError("Invalid payout")
        street = STREETS[last["street"]]
        result[street] += 1
        result[street+"_actual"] += chips
        result[street+"_units"] += value
        result["correction"] += value-chips*UNITS
    return result


def pair(streams,estimate):
    left,right = streams
    if len(left)!=metrics.PAIR_SIZE or len(right)!=metrics.PAIR_SIZE:
        raise ValueError("Incomplete block")
    if any((a["deal"],a["seat"])!=(b["deal"],b["seat"]) for a,b in zip(left,right,strict=True)):
        raise ValueError("Unpaired deal")
    return stream(left,estimate),stream(right,estimate)


def summarize(blocks):
    if not blocks:
        raise ValueError("No complete blocks")
    n = len(blocks)*metrics.PAIR_SIZE
    data = dict(hands=n)
    for i,arm in enumerate(ARMS):
        total = Counter()
        for block in blocks:
            total.update(block[i])
        cells = {k:dict(hands=total[k],actual=total[k+"_actual"],units=total[k+"_units"])
                 for k in STREETS}
        if total["correction"]!=sum(c["units"]-c["actual"]*UNITS for c in cells.values()):
            raise ValueError("Inconsistent street totals")
        data[arm] = dict(chips=total["chips"],streets=cells,
                         actual_bb100=total["chips"]/n,
                         adjusted_bb100=(total["chips"]*UNITS+total["correction"])/(UNITS*n))
    delta = [b["chips"]-a["chips"] for a,b in blocks]
    correction = [b["correction"]-a["correction"] for a,b in blocks]
    adjusted = [d*UNITS+c for d,c in zip(delta,correction,strict=True)]
    data["paired"] = dict(actual_bb100=sum(delta)/n,adjusted_bb100=sum(adjusted)/(UNITS*n),
                          correction_bb100=sum(correction)/(UNITS*n),
                          actual95=metrics.interval([d/metrics.PAIR_SIZE for d in delta]),
                          adjusted95=metrics.interval([a/(UNITS*metrics.PAIR_SIZE) for a in adjusted]))
    return data


def audit(compare):
    estimate = lru_cache(maxsize=512)(lambda cards:payout(compare,cards))
    complete,retained,refs = defaultdict(list),defaultdict(list),{}
    for name,reference,streams,keep in show.paired_blocks(OUT):
        refs[name]=reference
        block = pair(streams,estimate)
        complete[name].append(block)
        if keep:
            retained[name].append(block)
        if len(complete[name])%100==0:
            print(name,len(complete[name]),"verified blocks",flush=True)
    if set(refs)!={"cfr","wiz"}:
        raise ValueError("Missing opponent")
    drift=json.loads((metrics.CANDIDATES/"history_drift01/report.json").read_text(encoding="utf8"))
    output={}
    for name,ref in refs.items():
        full=summarize(complete[name])
        if (ref["hands"],ref["old"],ref["new"])!=(full["hands"],full["adaptive"]["chips"],full["large"]["chips"]):
            raise ValueError("Reference results changed")
        output[name]=dict(all=full,retained=summarize(retained[name]))
        for key,report in output[name].items():
            prior=drift[name][key]
            if (prior["paired_hands"]!=report["hands"] or prior["bb100"]!=report["paired"]["actual_bb100"]
                    or prior["interval95"]!=report["paired"]["actual95"]):
                raise ValueError("Paired reference changed")
    return output


if __name__=="__main__":
    from eval.cuda_equity import CudaEquity
    gpu=CudaEquity()
    report=audit(gpu.compare)
    OUT.mkdir(exist_ok=True)
    path=OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8"))!=report:
            raise ValueError("Existing report differs")
    else:
        with path.open("x",encoding="utf8") as f:
            json.dump(report,f,indent=2,allow_nan=False)
    for name,data in report.items():
        print(name,data["all"]["paired"])
    print(gpu.samples,"card comparisons on CUDA")

