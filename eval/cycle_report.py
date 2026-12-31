"""Summarize verified blocks, including closing-call opportunity cost."""
from collections import Counter,defaultdict
import html
import json
import time

import numpy as np

from eval.cycle_match import ROOT, BENCH_SEED, BLOCK, BLOCKS, fingerprint, publish
from eval.hunl_progress import settle
from eval.loss_audit import decisions


def check(rows,seed,arms):
    counts=Counter()
    keys=set()
    for r in rows:
        k=r["deal"]
        seat=r["seat"]
        if (int(k.split(":")[0])!=seed or seat not in (0,1) or r["arm"] not in arms
                or settle(k,seat,r["actions"])!=r["chips"]):
            raise ValueError(f"Mismatch {k}")
        counts[k,seat,r["arm"]]+=1
        keys.add(k)
    if len(keys)!=BLOCK or any(counts[k,s,a]!=1 for k in keys for s in (0,1) for a in arms):
        raise ValueError("Incomplete duplicate group")


def score(rows):
    stats=Counter()
    cases=defaultdict(Counter)
    for r in rows:
        v=r["chips"]
        stats.update(hands=1,net=v,wins=int(v>0),ties=int(v==0),losses=int(v<0),
                     bust=int(v==-20000),stack_wins=int(v==20000),
                     corrected=r["sources"].get("price_model",0),
                     short_samples=sum(n for k,n in r["sources"].items() if k.endswith(":short")))
        trace=decisions(r["actions"])
        last=trace[-1]
        if last["actor"]==r["seat"] and last["kind"]=="call" and last["street"]==3:
            stats.update(river_calls=1,river_vs_fold=v+last["prior"])
        own=[x for x in trace if x["actor"]==r["seat"] and x["street"]]
        if own:
            a=own[-1]
            group=("river" if a["street"]==3 else "early")+("_facing" if a["call"] else "_free")
            if any(x["kind"] in ("raise","allin") and x["actor"]!=r["seat"] and x["street"] for x in trace):
                group="vs_raise"
            cases[group].update(hands=1,net=v,lost=max(-v,0),losses=int(v<0))
    return stats,cases


def interval(x):
    if len(x)<10:
        return None
    rng=np.random.default_rng(931717)
    means=np.concatenate([rng.choice(x,(500,len(x))).mean(1) for _ in range(20)])
    return np.quantile(means,[.025,.975]).tolist()


def summarize(items):
    stats=Counter()
    cases=defaultdict(Counter)
    rates=[]
    for totals,categories in items:
        stats.update(totals)
        for name,values in categories.items():
            cases[name].update(values)
        rates.append(totals["net"]/totals["hands"])
    return dict(stats,bb100=stats["net"]/stats["hands"],interval95=interval(rates),cases=cases)


def dashboard(info):
    sections=[]
    for opp,name in (("cfr","CFR-NLHE v0.5.5"),("wiz","WizGTO")):
        a=info.get(opp)
        if not a:
            continue
        n=a["hands"]
        ci=a["interval95"]
        band="Waiting for 10 groups" if not ci else f'{ci[0]:+.2f} to {ci[1]:+.2f}'
        sections.append(f"""<section><h2>{name}</h2><b>{n:,} / 100,000 hands</b>
        <progress max="100000" value="{n}"></progress><table>
        <tr><td>Net big blinds per 100 hands</td><th>{a['bb100']:+.2f}</th></tr>
        <tr><td>95% interval</td><th>{band}</th></tr>
        <tr><td>Hands won</td><th>{100*a['wins']/n:.2f}%</th></tr>
        <tr><td>Full stacks won / lost</td><th>{a["stack_wins"]} / {a["bust"]}</th></tr>
        <tr><td>Closing river calls vs folding, BB</td><th>{a.get("river_vs_fold",0)/100:+,.2f}</th></tr>
        </table></section>""")
    path=ROOT/"training.json"
    train=json.loads(path.read_text()) if path.exists() else {}
    msg=html.escape(train.get("message","Preparing the first training round."))
    table=""
    for x in train.get("history",[]):
        table+=f"""<tr><td>{x['round']}</td><td>{x['examples']:,}</td><td>{x['cfr']['delta']:+.2f}</td>
        <td>{x['wiz']['delta']:+.2f}</td><td>{html.escape(x['status'])}</td></tr>"""
    doc=f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="refresh" content="20"><title>Riverlab | 200,000 hands</title>
    <style>body{{font:16px/1.5 system-ui;background:#eff4f4;color:#163142;max-width:1050px;margin:3rem auto;padding:0 18px}}
    main{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(395px,100%),1fr));gap:18px}}
    section{{background:white;border:1px solid #dfe7ea;border-radius:14px;padding:22px;overflow:auto}}
    h2{{margin:0 0 10px}}table,progress{{width:100%;accent-color:#157e6f;margin:12px 0}}td,th{{font-variant-numeric:tabular-nums;text-align:right;padding:9px;border-bottom:1px solid #dde4e7}}td:first-child,th:first-child{{text-align:left}}small{{color:#466073}}b{{color:#075b51}}</style>
    <b>RIVERLAB / LOCAL VALIDATION</b><h1>200,000 hands</h1>
    <p>Fixed model price01 Â· 200 BB Â· {time.strftime("%Y-%m-%d %H:%M:%S")} local time</p><main>{''.join(sections)}</main>
    <h2 style="margin-top:32px">Training on separate deals</h2><section>{msg}
    <table><tr><th>Round</th><th>Examples</th><th>CFR change</th><th>WizGTO change</th><th>Decision</th></tr>{table}</table>
    <small>Changes measure BB/100 against the incumbent on fresh paired hands. Positive values favor the challenger.
    The benchmark uses identical deals in both seats. The intervals resample groups of 100 paired deals.</small></section></html>"""
    tmp=ROOT/"page.tmp"
    tmp.write_text(doc,encoding="utf-8")
    tmp.replace(ROOT/"results.html")


def monitor():
    signatures={k:fingerprint(k) for k in ("cfr","wiz")}
    saved={k:{} for k in signatures}
    for _ in range(1440):
        report={}
        for name,sig in signatures.items():
            for p in sorted((ROOT/"benchmark"/name).glob("block*.json")):
                if p.name in saved[name]:
                    continue
                block=json.loads(p.read_text())
                i=block["index"]
                if (block["signature"]!=sig or block["opponent"]!=name or p.name!=f"block{i:03d}.json"
                        or not 0<=i<BLOCKS):
                    raise ValueError(p)
                check(block["rows"],BENCH_SEED+i,["price01"])
                saved[name][p.name]=score(block["rows"])
            if saved[name]:
                report[name]=summarize(saved[name].values())
        publish(ROOT/"benchmark.json",report)
        dashboard(report)
        print(time.ctime(),[(k,v["hands"],round(v["bb100"],2)) for k,v in report.items()],flush=True)
        p=ROOT/"training.json"
        if ((ROOT/"PAUSE").exists() or
            (all(len(x)==BLOCKS for x in saved.values()) and p.exists() and json.loads(p.read_text()).get("done"))):
            return
        time.sleep(15)


if __name__=="__main__":
    monitor()

