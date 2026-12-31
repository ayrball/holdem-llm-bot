"""Read committed pilot blocks, independently settle every pot and show paired results."""
from collections import Counter
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path
import sqlite3
import time
from engine.deal import make_deal

ROOT = Path(__file__).resolve().parents[1]/"data/validation/hunl01/pilot"
ARMS = {"original":"Original", "pre_only":"New opening strategy only","trained":"New opening strategy + trained model"}


def rank(cards):
    counts=Counter("23456789TJQKA".index(c[0])+2 for c in cards)
    order=sorted(counts,key=lambda x:(counts[x],x),reverse=True)
    groups=tuple(counts[x] for x in order)
    flush=len({c[1] for c in cards})==1
    if groups==(1,)*5 and (order[0]-order[-1]==4 or order==[14,5,4,3,2]):
        return (8 if flush else 4,5 if order[-1]==2 and order[0]==14 else order[0])
    score={(4,1):7,(3,2):6,(3,1,1):3,(2,2,1):2,(2,1,1,1):1}.get(groups,0)
    return (5 if flush else score,*order)


@lru_cache(maxsize=12000)
def winner(key):
    deal=make_deal(*map(int,key.split(":")))
    a,b=[max(map(rank,combinations(h+deal.deck[4:9],5))) for h in deal.hole]
    return (a>b)-(a<b)


def settle(key,seat,actions):
    # Exact chip ledger independent of PokerKit. Both players start with 20,000.
    bets=[100,50]
    prior=0
    actor=1
    open_round=True
    for t in actions.split("/"):
        if t=="fold":
            return bets[actor]+prior if seat!=actor else -bets[actor]-prior
        if t in ("check","call"):
            if t=="call":
                bets[actor]=bets[1-actor]
            if not open_round:
                if bets[0]!=bets[1]:
                    raise ValueError("Unmatched close")
                prior+=bets[0]
                bets=[0,0]
                actor=0
                open_round=True
                continue
        else:
            bets[actor]=int(t.split(":")[1])
        open_round=False
        actor=1-actor
    if not open_round or prior>20000:
        raise ValueError("Incomplete showdown")
    return winner(key)*prior*(1-2*seat)


def audit(path,first,stop):
    with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
        rows=db.execute("select deal,seat,arm,chips,actions from hands where block>=? and block<?",
                        (first,stop)).fetchall()
    seen=set()
    for key,seat,arm,chips,actions in rows:
        if seat not in (0,1) or arm not in ARMS or chips!=settle(key,seat,actions):
            raise ValueError((key,seat,arm,chips,actions))
        seen.add(key)
    if len(seen)!=(stop-first)*100 or len(rows)!=6*len(seen):
        raise ValueError("Unpaired deals")


def page():
    done={"wiz":0,"cfr":0}
    start=time.monotonic()
    while time.monotonic()-start<4*3600:
        sections=[]
        for opp,title in (("cfr","CFR-NLHE v0.5.5"),("wiz","WizGTO")):
            folder=ROOT/opp
            d=json.loads((folder/"summary.json").read_text())
            n=d["arms"]["trained"]["hands"]
            blocks=n//200
            if done[opp]<blocks:
                audit(folder/"hands.sqlite",done[opp],blocks)
                print(time.ctime(),opp,n*3,"verified hands",flush=True)
                done[opp]=blocks
            rows=""
            for a,label in ARMS.items():
                r=d["arms"][a]
                rows+=f'<tr><td>{label}</td><td>{r["wins"]:,}</td><td>{100*r["wins"]/n:.1f}%</td><td>{r["bb100"]:+.2f}</td></tr>'
            delta=""
            for name,label in (("original","original"),("pre_only","opening strategy only")):
                item=d["deltas"]["trained_minus_"+name]
                ci=item["block_ci95"]
                band=f'95% interval {ci[0]:+.2f} to {ci[1]:+.2f}' if ci else "Interval available after 2,000 hands"
                delta+=f'<p>Trained vs {label} <b>{item["bb100"]:+.2f} BB/100</b> &nbsp; {band}</p>'
            sections.append(f"""<section><h2>{title}</h2><b>{n:,} / 10,000 hands per version</b>
            <progress max="10000" value="{n}"></progress>
            <table><tr><th>Riverlab version</th><th>Wins</th><th>Hands won</th><th>BB/100</th></tr>{rows}</table>
            {delta}<small>Verified {3*n:,} payoffs independently. The new postflop model made {d["arms"]["trained"]["sources"].get("new_postflop",0):,} decisions.</small></section>""")
        final=min(done.values())==50
        refresh="" if final else '<meta http-equiv="refresh" content="30">'
        html=f"""<!doctype html><html lang="en"><meta charset="utf-8">{refresh}
        <meta name="viewport" content="width=device-width,initial-scale=1"><title>Riverlab | Paired matches</title>
        <style>body{{font:16px/1.5 system-ui;background:#f2f5f6;color:#172f3b;max-width:880px;margin:3rem auto;padding:0 18px}}
        section{{background:white;border:1px solid #dfe7ea;border-radius:14px;padding:24px;margin:20px 0;overflow:auto}}
        h2{{margin:0 0 10px}}table,progress{{width:100%;accent-color:#157e6f;margin:12px 0}}td,th{{font-variant-numeric:tabular-nums;text-align:right;padding:9px;border-bottom:1px solid #dde4e7}}td:first-child,th:first-child{{text-align:left}}small{{color:#466073}}b{{color:#075b51}}</style>
        <b>RIVERLAB &nbsp; / &nbsp; {"COMPLETE" if final else "PRELIMINARY"}</b>
        <h1>Heads-up match results</h1><p>Saved {time.strftime("%Y-%m-%d %H:%M:%S")} local time. Each version plays the same deals from both seats.</p>
        {''.join(sections)}<p>BB/100 measures big blinds earned per 100 hands. A positive difference favors the trained version.
        The intervals resample groups of 100 deals. Wait for the full run before drawing conclusions.</p></html>"""
        temp=ROOT/"results.tmp"
        temp.write_text(html,encoding="utf8")
        temp.replace(ROOT/"results.html")
        if final:
            return
        time.sleep(15)


if __name__=="__main__":
    page()

