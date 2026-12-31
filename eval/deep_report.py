"""Audit every completed pair. Attribute chip differences to disjoint first-change groups."""
from collections import Counter,defaultdict
import csv
import time
from eval.deep_match import ROOT,SEED,NAMES,ARMS,cm,read,signature
from eval.cycle_report import check,interval
from eval.history_metrics import first_diff
from engine.deal import make_deal
from oracle.clean_data import split_for


def pair(name,i,signatures,seen):
    docs=[]
    for arm in ARMS:
        path=ROOT/arm/name/f"block{i:03d}.json"
        if not path.exists():
            return None
        doc=read(path)
        if (doc["signature"],doc["index"],doc["arm"],doc["opponent"])!=(signatures[arm,name],i,arm,name):
            raise ValueError("Unexpected checkpoint")
        check(doc["rows"],SEED+i,[arm])
        docs.append(doc["rows"])
    identities=[(r["deal"],r["seat"]) for r in docs[0]]
    if i not in seen:
        for k,_ in identities[::2]:
            d=make_deal(*map(int,k.split(":")))
            group=cm.flop_class("".join(d.flop))
            if split_for(group)!="validation" or group in cm.BLOCKED:
                raise ValueError("Data split mismatch")
        seen[i]=identities
    if seen[i]!=identities:
        raise ValueError("Opponents did not get identical deals")
    block=Counter()
    cases=defaultdict(Counter)
    diverged=[False,False]
    for j,(a,b) in enumerate(zip(*docs,strict=True)):
        if ((b["deal"],b["seat"])!=identities[j] or b["seat"]!=(j//2+j%2)%2 or
            a["prior_hands"]!=j//2 or b["prior_hands"]!=j//2 or
            j%2 and b["deal"]!=identities[j-1][0]):
            raise ValueError("Incorrect paired legs")
        x,y=a["chips"],b["chips"]
        key=first_diff(a,b,diverged[j%2])
        diverged[j%2]|=a["actions"]!=b["actions"]
        cases[key].update(hands=1,delta=y-x)
        count=sum(v for k,v in b["sources"].items() if k.startswith("large_"))
        if count and j<8:
            raise ValueError("Warmup violated")
        block.update(old=x,new=y,delta=y-x,wins=int(y>0),losses=int(y<0),ties=int(y==0),
            previous_wins=int(x>0),full_losses=int(y==-20000),old_full_losses=int(x==-20000),
            adjusted=int(count>0),adjustments=count,opponent_first=int(key=="opponent"),
            drift=int(j<8 and key=="opponent"),
            timeouts=sum(v for r in (a,b) for k,v in r["sources"].items() if k.endswith(":short")))
    return block,cases


def summarize(blocks):
    totals=Counter()
    groups=defaultdict(Counter)
    rates={k:[] for k in ("old","new","delta")}
    clean=[]
    for i in sorted(blocks):
        b,c=blocks[i]
        totals.update(b)
        for g,v in c.items():
            groups[g].update(v)
        for key in rates:
            rates[key].append(b[key]/200)
        if not b["drift"] and not b["timeouts"]:
            clean.append(b["delta"]/200)
    n=len(blocks)*200
    return dict(totals,hands=n,cases=groups,
        scores={k:dict(bb100=totals[k]/n,interval=interval(v)) for k,v in rates.items()},
        clean_blocks=len(clean),clean_delta=sum(clean)/len(clean) if clean else None)


def render(info):
    parts=[]
    for name,label in (("cfr","CFR-NLHE"),("wiz","WizGTO")):
        if name not in info:
            continue
        d=info[name]
        n=d["hands"]
        rows=[]
        for k,title in (("old","Previous model"),("new","Large-pot model"),("delta","Paired change")):
            rate=d["scores"][k]
            ci=rate["interval"]
            band=f"{ci[0]:+.2f} to {ci[1]:+.2f}" if ci else "Pending"
            rows.append(f'<tr><td>{title}</td><td>{rate["bb100"]:+.2f}</td><td>{band}</td></tr>')
        risk=[]
        for key,v in sorted(d["cases"].items()):
            risk.append(f'<tr><td>{key}</td><td>{v["hands"]:,}</td><td>{v["delta"]/n:+.2f}</td></tr>')
        parts.append(f"""<section><h2>{label}</h2>{n:,} / 100,000 matched hands per model
        <progress value="{n}" max="100000"></progress>
        <table><tr><th>Model</th><th>BB/100</th><th>95% interval</th></tr>{''.join(rows)}</table>
        <p>New model won {100*d['wins']/n:.2f}% of hands. It changed probabilities in {d['adjusted']:,} hands.</p>
        <p>Full stacks lost &nbsp; {d['old_full_losses']} before &nbsp; / &nbsp; {d['full_losses']} now</p>
        <table><tr><th>First difference</th><th>Hands</th><th>BB/100</th></tr>{''.join(risk)}</table></section>""")
    refresh='' if info["done"] else '<meta http-equiv="refresh" content="15">'
    html="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Riverlab | Large pots</title><style>
    body{font:16px/1.5 system-ui;background:#0b1516;color:#edf6f5;max-width:1060px;padding:22px;margin:auto}
    main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(375px,100%),1fr));gap:18px}
    section{padding:18px;background:#152425;border-radius:16px;overflow:auto}
    table,progress{width:100%;accent-color:#72e9bb;margin:10px 0;border-collapse:collapse}
    th,td{text-align:right;white-space:nowrap;border-bottom:1px solid #304342;padding:8px;font-variant-numeric:tabular-nums}
    th:first-child,td:first-child{text-align:left}a,small,th{color:#72e9bb}h2{margin:4px 0}p{color:#c3d6d2}
    </style>"""+refresh+f"""<small>RIVERLAB / {time.strftime('%Y-%m-%d %H:%M:%S')}</small><h1>Large pots</h1>
    <p>200 big blinds per player. BB/100 measures net big blinds per 100 hands.</p><main>{''.join(parts)}</main>
    <p>Paired change compares both models on identical deals and seats. Positive values favor the new model.
    The intervals resample 200-hand groups. An interval containing zero leaves the direction uncertain.</p>
    <p>First difference groups show the pot size after calling and the street of the first different action.
    The opponent group includes changes in opponent behavior. Prior history covers smaller pots after earlier hands diverged. Contributions use all hands as the denominator.
    They include later moves and luck.</p><a href="results.json">Detailed results</a></html>"""
    p=ROOT/"page.tmp"
    p.write_text(html,encoding="utf8")
    p.replace(ROOT/"results.html")


def monitor():
    sig={(a,n):signature(n,a) for a in ARMS for n in NAMES}
    seen={}
    groups={n:{} for n in NAMES}
    for _ in range(1300):
        report={}
        for n in NAMES:
            for i in range(cm.BLOCKS):
                if i not in groups[n]:
                    result=pair(n,i,sig,seen)
                    if result:
                        groups[n][i]=result
            if groups[n]:
                report[n]=summarize(groups[n])
        report["done"]=all(len(g)==cm.BLOCKS for g in groups.values())
        cm.publish(ROOT/"results.json",report)
        render(report)
        print(time.ctime(),[(k,len(v)*200) for k,v in groups.items()],flush=True)
        if report["done"] or (ROOT/"PAUSE").exists():
            return
        time.sleep(12)


if __name__=="__main__":
    monitor()
