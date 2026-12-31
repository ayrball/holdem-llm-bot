"""Read-only benchmark audit. Each loss occurs once in each exclusive breakdown."""
import json
import sqlite3
from collections import Counter,defaultdict
from eval.hunl_progress import ROOT,settle
from engine.hand import STREET_NAMES


def decisions(actions):
    paid=[100,50]
    bets=paid.copy()
    actor,street,first=1,0,True
    rows=[]
    for t in actions.split("/"):
        call=bets[1-actor]-bets[actor]
        kind=t.split(":")[0]
        rows.append(dict(actor=actor,street=street,kind=kind,prior=paid[actor],call=call,
                         facing=round(call/(sum(paid)-call),4) if call else 0))
        if t=="fold":
            break
        if ":" in t:
            to=int(t.split(":")[1])
            paid[actor]+=to-bets[actor]
            bets[actor]=to
        elif t in ("call","check"):
            bets[actor]+=call
            paid[actor]+=call
            if not first:
                street+=1
                actor,first,bets=0,True,[0,0]
                continue
        else:
            raise ValueError(t)
        actor=1-actor
        first=False
    return rows


def opening(actions):
    parts=actions.split("/")
    if parts[0]=="call":
        return "limp"
    if parts[0]=="fold":
        return "fold"
    return "/".join(parts[:2])


def summarize(rows):
    groups=defaultdict(lambda:defaultdict(Counter))
    terminal=defaultdict(Counter)
    biggest=[]
    for key,seat,chips,actions,sources in rows:
        if settle(key,seat,actions)!=chips:
            raise ValueError("Unverified payoff")
        trace=decisions(actions)
        hero=[r for r in trace if r["actor"]==seat]
        size=abs(chips)
        band="200" if size==20000 else "50 to under 200" if size>=5000 else "10 to under 50" if size>=1000 else "under 10"
        last=hero[-1] if hero else None
        last_name=(STREET_NAMES[last["street"]]+" "+last["kind"]) if last else "won blind"
        cases={"all":"all","opening":opening(actions),"absolute_BB":band,
               "coverage":"fallback used" if "Equity fallback" in json.loads(sources) else "no fallback",
               "last_hero_action":last_name,"ended":"fold" if trace[-1]["kind"]=="fold" else "showdown"}
        for category,k in cases.items():
            groups[category][k].update(hands=1,wins=int(chips>0),losses=int(chips<0),
                net_chips=chips,gross_loss_chips=max(0,-chips),gross_win_chips=max(0,chips))
        if chips<0:
            biggest.append(dict(deal=key,seat=seat,chips=chips,actions=actions))
        final=trace[-1]
        if final["actor"]==seat and final["kind"]=="call":
            if final["street"]!=3 and final["prior"]+final["call"]!=20000:
                raise ValueError("Not a closing call")
            vs_fold=chips+final["prior"]
            for k in ("all",STREET_NAMES[final["street"]],"60pct" if abs(final["facing"]-.60)<.002 else "other sizes"):
                terminal[k].update(calls=1,vs_fold_chips=vs_fold,won=int(chips>0),lost=int(chips<0),
                                   amount_called=final["call"])
    return dict(groups=groups,closing_calls=terminal,largest_losses=sorted(biggest,key=lambda r:r["chips"])[:10])


def run():
    report={}
    for opp in ("wiz","cfr"):
        path=ROOT/opp/"hands.sqlite"
        report[opp]={}
        with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
            for arm in ("original","trained","pre_only"):
                rows=db.execute("SELECT deal,seat,chips,actions,sources FROM hands WHERE arm=? ORDER BY deal,seat",(arm,))
                report[opp][arm]=summarize(rows)
                if report[opp][arm]["groups"]["all"]["all"]["hands"]!=10000:
                    raise ValueError("Missing benchmark records")
    (ROOT/"losses.json").write_text(json.dumps(report,indent=2))
    for name in report:
        r=report[name]["trained"]
        print(name,dict(r["closing_calls"]))
        print(sorted((v["net_chips"],k,v["hands"]) for k,v in r["groups"]["last_hero_action"].items()))
        print({k:v["net_chips"] for k,v in r["groups"]["absolute_BB"].items()})


if __name__=="__main__":
    run()

