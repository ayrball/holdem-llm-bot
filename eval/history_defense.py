"""Audit historical responses to a river bet after checking. Read-only except for totals."""
from collections import Counter
import json

from eval import history_button as button
from eval import history_metrics as metrics
from eval.history_pairs import ARMS, check_pause, validated
from eval.loss_audit import decisions

OUT = metrics.CANDIDATES / "history_defense01"


def reply(row):
    decision = button.compare(row)
    if decision is None:
        return None
    band, result = decision
    if not result["bets"]:
        return None
    trace = decisions(row["actions"])
    opening = next(i for i, d in enumerate(trace) if d["street"] == 3)
    response = trace[opening+2]
    kind = next(k for k in button.REPLIES if result[k])
    prior, cost = response["prior"], response["call"]
    matched = prior + cost
    if prior != trace[opening]["prior"] or not 0 < cost < matched <= 20000:
        raise ValueError("Invalid call price")
    # Positive values below refer to the player facing the bet.
    sign = -button.showdown(row["deal"])
    call = sign * matched
    fold = -prior
    played = -row["chips"]
    if (kind=="call" and call!=played) or (kind=="fold" and fold!=played):
        raise ValueError("Reply does not match payout")
    if result["chips"]+played-call != -sign*cost:
        raise ValueError("Bet and reply comparisons disagree")
    change = played - (fold if kind=="call" else call)
    return band, kind, Counter(count=1, wins=int(sign>0), ties=int(sign==0), cost=cost,
                               pot=2*matched, receipts=call+matched, chips=change,
                               button_chips=result["chips"])


def collect(rows):
    if sum(r["seat"]==1 for r in rows) != button.BUTTONS:
        raise ValueError("Incomplete block")
    data = {band:{k:Counter() for k in button.REPLIES} for band in (*button.BANDS,"total")}
    for row in rows:
        move=reply(row)
        if move:
            band,kind,entry=move
            data[band][kind].update(entry)
            data["total"][kind].update(entry)
    return data


def summarize(entries,reference):
    if not entries:
        raise ValueError("No paired blocks")
    values=Counter()
    for entry in entries:
        values.update(entry)
    if values["count"]!=reference["count"] or values["button_chips"]!=reference["chips"]:
        raise ValueError("Different button population")
    pot = values["pot"]
    if not (0 <= values["receipts"] <= pot and 0 <= 2*values["cost"] <= pot and
            0 <= values["wins"]+values["ties"] <= values["count"] and bool(values["count"])==bool(pot)):
        raise ValueError("Invalid chip totals")
    data = {k:values[k] for k in ("count","wins","ties","cost","pot","receipts","chips")}
    data.update(required=values["cost"]/pot if pot else None,
                actual=values["receipts"]/pot if pot else None,
                bb100=values["chips"]/(len(entries)*button.BUTTONS),
                interval95=metrics.interval([x["chips"]/button.BUTTONS for x in entries]) if pot else None)
    return data


def report(samples, indexes, reference):
    n = len(indexes)*button.BUTTONS
    if reference["button_hands"]!=n:
        raise ValueError("Reference size differs")
    data = dict(button_hands=n)
    for band in (*button.BANDS,"total"):
        data[band] = {}
        for arm in ARMS:
            group = {}
            for kind in button.REPLIES:
                entries = [samples[arm][i][band][kind] for i in indexes]
                row = summarize(entries,reference[band][arm]["replies"][kind])
                value = row["receipts"]-row["cost"]
                if (kind=="call" and row["chips"]!=value) or (kind=="fold" and row["chips"]!=-value):
                    raise ValueError("Wrong payoff direction")
                group[kind]=row
            data[band][arm]=group
    return data


def audit():
    results={}
    reference=json.loads((button.OUT/"report.json").read_text(encoding="utf8"))
    for name,_,samples,flags,root in validated(collect,OUT):
        check_pause(root,OUT)
        all_rows=report(samples,range(len(flags)),reference[name]["all"])
        check_pause(root,OUT)
        kept=[i for i,flag in enumerate(flags) if not flag]
        filtered=report(samples,kept,reference[name]["retained"]) if any(flags) else all_rows
        results[name]=dict(all=all_rows,retained=filtered)
    return results


if __name__=="__main__":
    result=audit()
    check_pause(metrics.CANDIDATES/"deep01",OUT)
    OUT.mkdir(exist_ok=True)
    path=OUT/"report.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf8"))!=result:
            raise ValueError("Existing defense audit differs")
    else:
        with path.open("x",encoding="utf8") as output:
            json.dump(result,output,indent=2,allow_nan=False)
    print("Verified",path)
