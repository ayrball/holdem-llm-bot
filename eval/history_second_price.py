"""Check the next wager after the first large postflop price, one per archived hand."""
from collections import Counter
import json

from eval import history_first_price as first
from eval.history_first_price_view import validate
from eval.history_pairs import ARMS, check_pause, validated
from eval.hunl_progress import settle
from eval.loss_audit import decisions

OUT = first.metrics.CANDIDATES / "history_second_price01"
GROUPS = ("once", "same", "later", "twice")
FIELDS = ("net","first","between","fold_here","second")
COUNTS = ("hands","fold","call","raise")


def followup(row):
    group, initial = first.first_price(row)
    if group == "none":
        return None
    seat, net = row["seat"], row["chips"]
    if settle(row["deal"],seat,row["actions"]) != net:
        raise ValueError("Unverified hand result")
    base = Counter(hands=1,net=net,first=initial["change"])
    trace = decisions(row["actions"])
    hits = [(i,d) for i,d in enumerate(trace) if d["actor"]==seat and d["street"] and d["call"]
            and 2*(d["prior"]+d["call"]) >= first.MINIMUM]
    if len(hits) == 1:
        return "once", base
    i, d = hits[1]
    fold = settle(row["deal"],seat,"/".join(row["actions"].split("/")[:i]+["fold"]))
    paid = initial["baseline"]-fold
    change = net-fold
    kind = "raise" if d["kind"]=="allin" else d["kind"]
    if (kind not in ("call","fold","raise") or d["street"]>3 or fold!=-d["prior"]
            or not hits[0][1]["call"] <= paid <= 20000 or d["prior"]+d["call"]>20000
            or (kind=="fold" and change) or change-paid!=initial["change"]):
        raise ValueError("Second decision does not balance")
    base.update({kind:1,"between":paid,"fold_here":fold,"second":change})
    return ("same" if hits[0][1]["street"]==d["street"] else "later"),base


def collect(rows):
    if len(rows) != first.metrics.PAIR_SIZE:
        raise ValueError("Incomplete block")
    groups = {name:Counter() for name in GROUPS}
    for row in rows:
        result = followup(row)
        if result:
            name,item = result
            groups[name].update(item)
            if name != "once":
                groups["twice"].update(item)
    return groups


def report(samples,indexes,ref):
    size = len(indexes)*first.metrics.PAIR_SIZE
    if not size or size!=ref["hands"]:
        raise ValueError("Wrong scope")
    output = dict(hands=size)
    for name in GROUPS:
        fields = FIELDS[:2] if name=="once" else FIELDS
        blocks = {arm:[samples[arm][i][name] for i in indexes] for arm in ARMS}
        output[name] = {}
        for arm,values in blocks.items():
            totals = Counter()
            for item in values:
                if name!="once" and (item["hands"] != item["fold"]+item["call"]+item["raise"]
                        or item["first"]+item["between"]!=item["second"]
                        or item["net"]!=item["fold_here"]+item["second"]):
                    raise ValueError("Invalid follow-up block")
                totals.update(item)
            counts = COUNTS[:1] if name=="once" else COUNTS
            output[name][arm] = {k:totals[k] for k in counts}
            output[name][arm].update({k:first.score([b[k] for b in values]) for k in fields})
        output[name]["delta"] = {k:first.score([b[k]-a[k] for a,b in
            zip(*(blocks[arm] for arm in ARMS),strict=True)]) for k in fields}
    for arm in (*ARMS,"delta"):
        once,twice = output["once"][arm],output["twice"][arm]
        original = ref["faced"][arm]
        if arm!="delta" and (once["hands"]+twice["hands"]!=original["hands"]
                or twice["hands"]>original["call"]+original["raise"]
                or any(twice[k]!=output["same"][arm][k]+output["later"][arm][k] for k in COUNTS)):
            raise ValueError("Hand counts changed")
        for key in FIELDS:
            if twice[key]["chips"] != sum(output[g][arm][key]["chips"] for g in ("same","later")):
                raise ValueError("Invalid follow-up sum")
        for key,target in (("first","change"),("net","net")):
            if once[key]["chips"]+twice[key]["chips"]!=original[target]["chips"]:
                raise ValueError("First price totals changed")
    return output


def audit():
    ref=json.loads((first.OUT/"report.json").read_text(encoding="utf8"))
    results={}
    for name,archive,samples,flags,root in validated(collect,OUT):
        results[name]={}
        for mode in ("all","retained"):
            check_pause(root,OUT)
            if mode=="retained" and not any(flags):
                results[name][mode]=results[name]["all"]
                continue
            validate(ref[name][mode],archive[mode])
            indexes = [i for i,flag in enumerate(flags) if mode=="all" or not flag]
            results[name][mode]=report(samples,indexes,ref[name][mode])
    return results


if __name__=="__main__":
    data=audit()
    check_pause(first.metrics.CANDIDATES/"deep01",OUT)
    OUT.mkdir(exist_ok=True)
    path=OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8"))!=data:
            raise ValueError("Existing report differs")
    else:
        with path.open("x",encoding="utf8") as stream:
            json.dump(data,stream,indent=2,allow_nan=False)
    print("Verified",path)
