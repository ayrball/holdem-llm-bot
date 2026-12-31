"""Reconcile large-pot outcomes and export losses for review only."""
from collections import Counter
import csv
from eval.deep_report import ROOT,SEED,read,cm,ARMS,NAMES,first_diff,interval
from eval.loss_audit import decisions
from eval.hunl_progress import settle


def audit():
    report=read(ROOT/"results.json")
    if not report["done"]:
        raise RuntimeError("Incomplete match")
    parts={}
    tmp=ROOT/"losses.tmp"
    with tmp.open("w",newline="") as stream:
        out=csv.writer(stream)
        out.writerow(["opponent","deal","seat","new_chips","old_chips","first_difference","actions","old_actions"])
        for name in NAMES:
            sums=Counter()
            values=[]
            for i in range(cm.BLOCKS):
                a,b=[read(ROOT/arm/name/f"block{i:03d}.json")["rows"] for arm in ARMS]
                drift=[False,False]
                contribution=0
                for j,(old,new) in enumerate(zip(a,b,strict=True)):
                    for r in (old,new):
                        if (settle(r["deal"],r["seat"],r["actions"])!=r["chips"] or
                            old["deal"]!=new["deal"] or old["seat"]!=new["seat"]):
                            raise ValueError("Ledger error")
                    first=first_diff(old,new,drift[j%2])
                    drift[j%2]|=first!="same"
                    x,y=old["chips"],new["chips"]
                    sums.update(n=1,losses=int(y<0),old=x,new=y)
                    if first.startswith("20+/"):
                        sums.update(large_changed=1,large_delta=y-x)
                        contribution+=y-x
                    if y<0:
                        out.writerow([name,r["deal"],r["seat"],y,x,first,new["actions"],old["actions"]])
                values.append(contribution/200)
            if sums["n"]!=100000 or any(sums[k]!=report[name][k] for k in ("losses","old","new")):
                raise ValueError("Summary drift")
            parts[name]=dict(sums,contribution_per_100=sums["large_delta"]/sums["n"],
                             contribution_interval=interval(values))
    tmp.replace(ROOT/"losses.csv")
    cm.publish(ROOT/"loss_summary.json",parts)
    print(parts)


if __name__=="__main__":
    audit()
