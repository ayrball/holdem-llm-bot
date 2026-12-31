"""Locate the first action difference per final paired hand, without assigning causation."""
from collections import Counter,defaultdict
import json
from eval.loss_audit import decisions
from eval.cycle_match import ROOT,publish
from eval.cycle_report import check,interval


def first(a,b,seat):
    if a==b:
        return "same_actions"
    events=decisions(a)
    for idx,(t,u) in enumerate(zip(a.split("/"),b.split("/"))):
        if t==u:
            continue
        at=events[idx]
        if at["actor"]!=seat:
            return "opponent_changed_first"
        if not at["street"]:
            raise ValueError("Opening policy changed")
        street=("flop","turn","river")[at["street"]-1]
        play=lambda s:"wager" if ":" in s else s
        return "/".join([street,play(t),play(u)])
    raise ValueError("Unequal terminal paths with identical prefix")


def changes(root,model,name):
    groups=defaultdict(Counter)
    diffs=[]
    for b in range(50):
        path=root/f"confirm_{model}_{name}"/f"block{b:03d}.json"
        rs=json.loads(path.read_text())
        check(rs,2730000000+b,["old","new"])
        lookup={(r["arm"],r["deal"],r["seat"]):r for r in rs}
        diff=0
        for r in rs:
            if r["arm"]!="new":
                continue
            old=lookup["old",r["deal"],r["seat"]]
            key=first(old["actions"],r["actions"],r["seat"])
            x=r["chips"]-old["chips"]
            if key=="same_actions" and x:
                raise ValueError("Same choices, different outcome")
            groups[key].update(hands=1,old_losses=int(old["chips"]<0),new_losses=int(r["chips"]<0),
                               net_change_chips=x)
            diff+=x
        diffs.append(diff/200)
    return dict(groups=groups,change=sum(diffs)/50,interval95=interval(diffs))


if __name__=="__main__":
    config=json.loads((ROOT/"training.json").read_text())
    if not config["done"] or not config["leader"]:
        raise SystemExit("No final comparison")
    data={k:changes(ROOT,config["leader"],k) for k in ("cfr","wiz")}
    for k,v in data.items():
        if v["change"]!=config["confirmation"][k]["delta"]:
            raise ValueError("Mismatch")
    publish(ROOT/"action_changes.json",data)
