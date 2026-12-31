"""Describe paired outcomes and export adaptive losses for review, never for fitting."""
from collections import Counter,defaultdict
import csv
from eval.pattern_match import ROOT,read,cm,NAMES
from eval.cycle_deltas import first
from eval.hunl_progress import settle


def audit():
    results=read(ROOT/"results.json")
    if not results["done"]:
        raise RuntimeError("Wait for the primary match report")
    out={}
    temp=ROOT/"losses.tmp"
    with temp.open("w",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["opponent","deal","seat","prior_hands","chips","baseline_chips",
                         "first_difference","actions","baseline_actions"])
        for name in NAMES:
            groups=defaultdict(Counter)
            stages=defaultdict(Counter)
            check=Counter()
            for i in range(cm.BLOCKS):
                path=f"block{i:03d}.json"
                old,new=[read(ROOT/"holdout"/arm/name/path)["rows"] for arm in ("prior","adaptive")]
                for a,b in zip(old,new,strict=True):
                    for r in (a,b):
                        if (a["deal"]!=b["deal"] or a["seat"]!=b["seat"]
                                or settle(r["deal"],r["seat"],r["actions"])!=r["chips"]):
                            raise ValueError("Mismatched rows")
                    n=b["prior_hands"]
                    category=first(a["actions"],b["actions"],b["seat"])
                    if n<4 and category not in ("same_actions","opponent_changed_first"):
                        raise ValueError("Warm-up policy drift")
                    if category=="same_actions" and a["chips"]!=b["chips"]:
                        raise ValueError("Ledger disagreement")
                    segment="warmup" if n<4 else "4-24" if n<25 else "25-49" if n<50 else "50-99"
                    for c in (check,groups[category],stages[segment]):
                        c.update(hands=1,losses=int(b["chips"]<0),old_net=a["chips"],new_net=b["chips"],
                                 delta=b["chips"]-a["chips"])
                    if b["chips"]<0:
                        writer.writerow([name,b["deal"],b["seat"],n,b["chips"],a["chips"],category,
                                         b["actions"],a["actions"]])
            if (check["hands"]!=100000 or check["losses"]!=results[name]["adaptive"]["losses"] or
                    check["old_net"]!=results[name]["prior"]["net"] or
                    check["new_net"]!=results[name]["adaptive"]["net"]):
                raise ValueError("Report mismatch")
            out[name]=dict(totals=check,groups=groups,by_prior_hands=stages)
    temp.replace(ROOT/"losses.csv")
    cm.publish(ROOT/"differences.json",out)


if __name__=="__main__":
    audit()
