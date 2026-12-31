"""Reconcile the two policies and both opponents at the complete 200-hand block level."""
from collections import Counter
from html import escape
import sys
import time

from eval.cycle_report import check,interval
from eval.loss_audit import decisions
from eval.pattern_match import ROOT,read,SEED,NAMES,signature,cm

LABELS={"cfr":"CFR-NLHE v0.5.5","wiz":"WizGTO"}
ARMS=("prior","adaptive")


def verify(data,name,arm,index,sig):
    if (data["opponent"],data["arm"],data["index"],data["signature"])!=(name,arm,index,sig):
        raise ValueError("Wrong block")
    rows=data["rows"]
    check(rows,SEED+index,[arm])
    totals=Counter()
    keys=[]
    for j,r in enumerate(rows):
        keys.append((r["deal"],r["seat"]))
        if r["seat"]!=(j//2+j%2)%2:
            raise ValueError("Incorrect seat")
        if j%2==1 and r["deal"]!=rows[j-1]["deal"]:
            raise ValueError("Missing duplicate")
        n=j//2
        changed=sum(v for k,v in r["sources"].items() if k.startswith("adapt_"))
        if (arm=="adaptive" and r["prior_hands"]!=n) or (n<4 and changed):
            raise ValueError("Invalid opponent history")
        v=r["chips"]
        totals.update(hands=1,net=v,wins=int(v>0),losses=int(v<0),ties=int(v==0),
                      changed_hands=int(changed>0),adaptations=changed,
                      short_samples=sum(v for k,v in r["sources"].items() if k.endswith(":short")),
                      early=v if n<4 else 0)
    totals["opening"]=tuple((r["seat"],r["actions"]) for r in rows[:8])
    return totals,keys


def combine(totals):
    if not totals:
        return dict(hands=0)
    stats=Counter()
    for x in totals.values():
        stats.update({k:v for k,v in x.items() if k!="opening"})
    if stats["wins"]+stats["ties"]+stats["losses"]!=stats["hands"]:
        raise ValueError("Hand count")
    rates=[totals[k]["net"]/200 for k in sorted(totals)]
    return dict(stats,bb100=stats["net"]/stats["hands"],interval95=interval(rates))


def opening_differences(a,b):
    if "opening" not in a or "opening" not in b:
        raise ValueError("Missing warm-up paths")
    n=0
    for (s,left),(t,right) in zip(a["opening"],b["opening"],strict=True):
        if s!=t:
            raise ValueError("Changed warm-up seat")
        if left==right:
            continue
        trace=decisions(left)
        j=next((i for i,(u,v) in enumerate(zip(left.split("/"),right.split("/"))) if u!=v),None)
        if j is None or trace[j]["actor"]==s:
            raise ValueError("Our own policy changed during warm-up")
        n+=1
    return n


def compare(old,new):
    idx=sorted(old.keys()&new.keys())
    if not idx:
        return dict(hands=0)
    differences={k:opening_differences(old[k],new[k]) for k in idx}
    delta=[(new[k]["net"]-old[k]["net"])/200 for k in idx]
    clean=[d for d,k in zip(delta,idx) if not differences[k]]
    return dict(hands=200*len(delta),delta=sum(delta)/len(delta),interval95=interval(delta),
                opponent_first_changes=sum(differences.values()),
                excluded_blocks=[k for k,v in differences.items() if v],
                sensitivity_delta=sum(clean)/len(clean) if clean else None,
                sensitivity_interval95=interval(clean))


def band(pair):
    return f'{pair[0]:+.2f} to {pair[1]:+.2f}' if pair else 'Pending'


def report(info):
    sections=[]
    for name,label in LABELS.items():
        lines=[]
        for arm,title in zip(ARMS,("Round 1 from cycle 1","Adaptive")):
            s=info[name][arm]
            n=s["hands"]
            if n:
                lines.append(f"""<tr><td>{title}</td><td>{n:,}</td><td>{100*s['wins']/n:.2f}%</td>
                <td>{s['bb100']:+.2f}</td><td>{band(s['interval95'])}</td></tr>""")
        cmp=info[name]["paired"]
        txt="Waiting for matching deals"
        if cmp["hands"]:
            txt=f"""Change on {cmp['hands']:,} matched hands per model <b>{cmp['delta']:+.2f} BB/100</b>
            &nbsp; ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â· &nbsp; 95% interval {band(cmp['interval95'])}"""
            if cmp["opponent_first_changes"] and cmp["sensitivity_delta"] is not None:
                txt+=f"<br>Opponent changed first in {cmp['opponent_first_changes']} warm-up hands. Excluding those groups gives {cmp['sensitivity_delta']:+.2f} BB/100."
        sections.append(f"""<section><h2>{label}</h2><div><table><tr><th>Model</th><th>Hands</th><th>Won</th>
        <th>BB/100</th><th>95% interval</th></tr>{''.join(lines)}</table></div>
        <progress max="100000" value="{cmp['hands']}"></progress><p>{txt}</p>
        Changes to move probabilities in {info[name]['adaptive'].get('changed_hands',0):,} hands.</section>""")
    rows=[]
    for path in sorted(ROOT.glob("r*/fit.json")):
        fit=read(path)
        j=fit["round"]
        metrics=info.get("selected",{}).get("development",[])
        err=f"{metrics[j]['error']:.5f}" if metrics else "Pending"
        blind=f"{metrics[j]['no_history']:.5f}" if metrics else "Pending"
        title=("Initial" if not j else f"Round {j}")+(" (selected)" if info.get("selected",{}).get("round")==j else "")
        rows.append(f"""<tr><td>{title}</td><td>{fit['hands']:,}</td><td>{fit['train']:,}</td>
        <td>{err}</td><td>{blind}</td></tr>""")
    state=escape(read(ROOT/"training.json")["message"])
    extra=[]
    if info["done"]:
        state="Completed 100,000 hands per model against each opponent."
        controls=[]
        for name,label in LABELS.items():
            path=ROOT/"neutral"/name/"control.json"
            if path.exists():
                r=read(path)
                controls.append(f"""<tr><td>{label}</td><td>{r['neutral']['bb100']:+.2f}</td>
                <td>{r['history']['bb100']:+.2f}</td><td>{r['paired']['delta']:+.2f}</td>
                <td>{band(r['paired']['interval95'])}</td></tr>""")
        if controls:
            extra.append(f"""<section><h2>What did opponent history add?</h2>
            The same adaptive network played 10,000 of the matched hands per opponent with statistics set to zero.
            <div><table><tr><th>Opponent</th><th>History off</th><th>History on</th>
            <th>Change</th><th>95% interval</th></tr>{''.join(controls)}</table></div>
            Scores use BB/100. The smaller comparison separates opponent history from the other training changes.</section>""")
        track=ROOT/"successors/summary.json"
        if track.exists():
            summary=read(track)
            line=[]
            for r in summary["history"]:
                line.append(f"""<tr><td>{r['round']}</td><td>{r['fresh_dev']:,}</td>
                <td>{r['before']['error']:.5f}</td><td>{r['after']['error']:.5f}</td>
                <td>{'Pass' if r['accepted'] else 'Keep previous'}</td></tr>""")
            extra.append(f"""<section><h2>Further training</h2>
            Each row compares prediction error on fresh development decisions. These candidates have no match scores yet.
            <div><table><tr><th>Round</th><th>Decisions</th><th>Previous</th><th>Candidate</th><th>Decision</th>
            </tr>{''.join(line)}</table></div>
            Candidates must improve prediction error, beat their neutral version and maintain showdown accuracy.</section>""")
        if (ROOT/"losses.csv").exists():
            extra.append('<section><a href="losses.csv">All adaptive losses</a> &nbsp; <a href="differences.json">First move differences</a> &nbsp; <a href="audit.json">Profile checks</a></section>')
    refresh='' if info["done"] else '<meta http-equiv="refresh" content="15">'
    page="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Riverlab | Opponent patterns</title><style>
    body{font:16px/1.5 system-ui;color:#112e41;background:#eef3f6;margin:24px auto;max-width:980px;padding:0 16px}
    section,header{padding:22px clamp(15px,3vw,30px);background:white;border:1px solid #dfe9ec;border-radius:16px;margin:14px 0}
    header{background:#113247;color:white}h1,h2{margin:6px 0 12px}small{color:#b6f2dc}
    div{overflow:auto}table,progress{width:100%;accent-color:#167463;margin:12px 0;border-collapse:collapse}
    th,td{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums;border-bottom:1px solid #dce5e9;padding:9px}
    th:first-child,td:first-child{text-align:left}th{background:#edf6f3;color:#105952}a,b{color:#0c6e60}
    </style>"""+refresh+f"""<header><small>RIVERLAB &nbsp; / &nbsp; LOCAL RESEARCH</small>
    <h1>Opponent betting patterns</h1>{state}<br><small>{time.strftime('%Y-%m-%d %H:%M:%S')} local time</small></header>
    {''.join(sections)}<section><h2>Training</h2><div><table><tr><th>Version</th><th>Training pool</th><th>Fit decisions</th>
    <th>With history</th><th>Without history</th></tr>{''.join(rows)}</table></div>
    <p>The last two columns show prediction error on the same development decisions. Lower values mean smaller errors.
    The second test removes all prior betting history from the inputs.</p></section>
    {''.join(extra)}<section><h2>How to read the results</h2>Each model plays 50,000 deals from both seats per opponent.
    BB/100 measures net big blinds per 100 hands. Positive change favors the adaptive model.
    The 95% intervals resample complete groups of 100 paired deals. An interval crossing zero leaves the direction uncertain.
    <p>Only completed public actions update the profile. Each separate 100-hand opponent history starts empty.
    The first four hands use the previous model.</p><a href="results.json">Exact results</a></section></html>"""
    tmp=ROOT/"page.tmp"
    tmp.write_text(page,encoding="utf8")
    tmp.replace(ROOT/"results.html")


def monitor():
    records={(name,arm):{} for name in NAMES for arm in ARMS}
    signatures={}
    ordered={}
    for _ in range(1440):
        info={}
        if (ROOT/"selected.json").exists():
            info["selected"]=read(ROOT/"selected.json")
        for (name,arm),saved in records.items():
            if arm=="adaptive" and "selected" not in info:
                continue
            paths=sorted((ROOT/"holdout"/arm/name).glob("block*.json"))
            if not paths:
                continue
            if (name,arm) not in signatures:
                signatures[name,arm]=signature(name,arm)
            for path in paths:
                i=int(path.stem[5:])
                if not 0<=i<cm.BLOCKS or path.name!=f"block{i:03d}.json":
                    raise ValueError(path)
                if i in saved:
                    continue
                stats,keys=verify(read(path),name,arm,i,signatures[name,arm])
                if i not in ordered:
                    ordered[i]=[(d.deal_key,(k+j)%2) for k,d in enumerate(cm.deals(SEED+i,100,cm.BLOCKED)) for j in (0,1)]
                if keys!=ordered[i]:
                    raise ValueError("Deal sequence mismatch")
                saved[i]=stats
        for name in NAMES:
            info[name]={arm:combine(records[name,arm]) for arm in ARMS}
            info[name]["paired"]=compare(records[name,"prior"],records[name,"adaptive"])
        info["done"]=all(len(x)==cm.BLOCKS for x in records.values())
        cm.publish(ROOT/"results.json",info)
        report(info)
        print(time.ctime(),[len(r)*200 for r in records.values()],flush=True)
        if info["done"] or (ROOT/"PAUSE").exists() or "--once" in sys.argv:
            break
        time.sleep(12)


if __name__=="__main__":
    monitor()
