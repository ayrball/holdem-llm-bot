"""Score only complete paired blocks. Comparisons use matched deals, never pooled hands."""
from collections import Counter
from pathlib import Path
from statistics import mean
import json
import hashlib

import numpy as np
from eval import price_test as ab
from eval.loss_audit import decisions
from eval.hunl_progress import settle

ROOT=ab.ROOT


def compare(opp):
    files=sorted((ROOT/("paired_"+opp)).glob("block*.json"))
    if not files:
        return None
    seen=set()
    blocks=[]
    expected=hashlib.sha256(ab.MODEL.read_bytes()+Path(ab.__file__).read_bytes()).hexdigest()
    totals={arm:Counter() for arm in ab.ARMS}
    for path in files:
        index=int(path.stem[5:])
        block=json.loads(path.read_text())
        if block["fingerprint"]!=expected or index>=ab.N[opp]:
            raise ValueError("Version mismatch")
        pairs=Counter()
        net=Counter()
        for r in block["rows"]:
            arm,seat,key,chips=r["arm"],r["seat"],r["deal"],r["chips"]
            if (int(key.split(":")[0])!=ab.SEED+index or key in seen or seat not in (0,1)
                    or settle(key,seat,r["actions"])!=chips):
                raise ValueError("Invalid hand")
            pairs[key,arm,seat]+=1
            net[arm]+=chips
            stats=totals[arm]
            stats.update(hands=1,wins=int(chips>0),losses=int(chips<0),ties=int(chips==0),
                         stack_losses=int(chips==-20000),stack_wins=int(chips==20000),
                         adjusted=r["sources"].get("price_model",0),chips=chips)
            last=decisions(r["actions"])[-1]
            if last["actor"]==seat and last["street"]==3 and last["kind"]=="call":
                stats.update(river_calls=1,river_chips_vs_fold=chips+last["prior"])
        keys={t[0] for t in pairs}
        if len(keys)!=ab.BLOCK or any(pairs[k,a,s]!=1 for k in keys for a in ab.ARMS for s in (0,1)):
            raise ValueError("Unmatched deal")
        seen.update(keys)
        blocks.append((net["calibrated"]-net["prior"])/(2*ab.BLOCK))
    for stats in totals.values():
        stats["bb100"]=stats["chips"]/stats["hands"]
    ci=None
    if len(blocks)>=10:
        draws=np.random.default_rng(430).choice(blocks,(20000,len(blocks))).mean(1)
        ci=np.percentile(draws,[2.5,97.5]).tolist()
    return dict(arms=totals,delta_bb100=mean(blocks),interval95=ci,
                blocks=len(blocks),complete=len(blocks)==ab.N[opp])


if __name__=="__main__":
    report={opp:compare(opp) for opp in ab.N}
    print(json.dumps(report,indent=2))
    if all(r and r["complete"] for r in report.values()):
        (ROOT/"results.json").write_text(json.dumps(report,indent=2))

