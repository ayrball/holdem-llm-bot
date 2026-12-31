"""Read-only match and training report from the completed audit and per-round files."""
from html import escape
import json
from pathlib import Path
import sys
import time

ROOT=Path(__file__).resolve().parents[1]/"data/candidates/cycle01"
NAMES={"cfr":"CFR-NLHE","wiz":"WizGTO"}
GROUPS={"preflop":"Preflop only","flop_turn_priced":"Flop or turn facing a bet",
        "flop_turn_free":"Flop or turn without a bet","river_priced":"River facing a bet",
        "river_free":"River without a bet","faced_raise":"Faced a postflop raise"}


def read(p):
    return json.loads(p.read_text())


def band(pair):
    return f"{pair[0]:+.2f} to {pair[1]:+.2f}" if pair else "Pending"


def table(columns,rows):
    header="".join(f"<th>{escape(s)}</th>" for s in columns)
    body=[]
    for row in rows:
        body.append("<tr>"+"".join(f"<td>{escape(str(x))}</td>" for x in row)+"</tr>")
    return f"<div><table><thead><tr>{header}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"


def build():
    state=read(ROOT/"training.json")
    stats=read(ROOT/"benchmark.json")
    audit=read(ROOT/"audit.json")
    overview=[]
    groups=[]
    for name,label in NAMES.items():
        s=stats[name]
        overview.append([label,f'{s["hands"]:,}',f'{s["wins"]:,}',f'{s["losses"]:,}',f'{s["ties"]:,}',
                         f'{s["bb100"]:+.2f}',band(s["interval95"])])
        for k,desc in GROUPS.items():
            g=audit["groups"][name][k]
            groups.append([label,desc,f'{g["hands"]:,}',f'{g["losses"]:,}',f'{g["net_chips"]/100:+,.2f}'])
    results=[]
    fits=[]
    details=[]
    for path in sorted(ROOT.glob("round??/fit.json")):
        folder=path.parent
        j=int(folder.name[-2:])
        fit=read(path)
        entry=folder/"decision.json"
        status="Testing"
        if entry.exists():
            d=read(entry)
            status=d["status"]
            for field,win in (("Initial",d),("Repeat",d.get("repeat"))):
                if win:
                    results.extend(measures(win,f'R{j} vs '+(f'R{d["parent"]}' if d["parent"] else "price01"),field))
        fits.append([j,f'{fit["examples"]:,}',f'{fit["dev"]:,}',f'{fit["brier"]:.4f}',status])
        details=[]
        for k,v in fit["audit"].items():
            name,tag=k.split("/")
            label={"early_facing":"Flop or turn facing a bet","vs_raise":"Facing a raise",
                   "river_free":"River without a bet","river_facing":"River facing a bet"}[tag]
            details.append([NAMES[name],label,f'{v["n"]:,}',f'{v["loss_spots"]:,}',
                            f'{v["better_alternative"]:,}',f'{fit["priority"][k]:.2f}'])
    if state.get("confirmation"):
        results.extend(measures(state["confirmation"],f'R{state["leader"]} vs price01',"Final"))
    content=[
        "<header><b>RIVERLAB &nbsp; / &nbsp; LOCAL EXPERIMENT 01</b><h1>Heads-up results</h1>",
        f'<p>{escape(state["message"])}</p><small>Updated {time.strftime("%Y-%m-%d %H:%M:%S")} local time</small></header>',
        '<section><h2>Starting model Â· price01</h2><p>Both opponents played the same 50,000 deals in both seats. Each player started with 200 big blinds.</p>',
        table(["Opponent","Hands","Won","Lost","Tied","BB/100","95% interval"],overview),
        '<p>BB/100 measures net big blinds per 100 hands. A positive value means our bot won chips.</p></section>',
        '<section><h2>New models</h2><p>Each round adds 5,000 training deals. The counts include all training decisions through that round.</p>',
        table(["Round","Training","Development","Brier score","Decision"],fits),
        '<p>The Brier score measures error in predicted showdown equity on separate development flops. Lower scores mean smaller errors.</p></section>',
        '<section><h2>Paired tests</h2><p>The bot plays the same cards from both seats. Change measures the new model minus its comparison model in BB/100.</p>',
        table(["Models","Test","Opponent","Hands each","Old","New","Change","95% interval"],results),
        '<p>Each interval resamples 200-hand groups. An interval that includes zero leaves the direction uncertain. Repeated testing increases the chance of a false gain.</p>',
        '<p>The research leader needs gains against both bots in two tests. The playable model stays unchanged.</p></section>',
        '<section><h2>Training decisions</h2><p>Each decision can have several moves. A higher return on one replay can result from luck. The model learns from wins and losses together.</p>',
        table(["Opponent","Situation","Decisions","In lost hands","Better move in replay","Weight"],sorted(details)),
        '<p>Weights apply to whole groups. One hand can contain several decisions.</p></section>',
        '<section><h2>Starting model losses</h2><p>Each hand appears once. Postflop raises take priority. Other rows use the last decision our bot made.</p>',
        table(["Opponent","Situation","Hands","Lost","Net BB"],groups),
        '<p>The group totals include earlier bets. They cannot measure the cost of the final decision.</p>',
        '<a href="losses.csv">All 91,780 losing hands (CSV)</a> &nbsp; <a href="training.json">Training data summary</a> &nbsp; <a href="benchmark.json">Benchmark totals</a></section>']
    refresh='' if state["done"] else '<meta http-equiv="refresh" content="15">'
    page="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Riverlab | Paired results</title><style>
    body{max-width:1080px;margin:28px auto;padding:0 14px;background:#edf2f4;color:#123247;font:16px/1.5 system-ui}
    header,section{padding:24px clamp(12px,3vw,34px);background:white;border-radius:14px;margin:16px 0}
    header{background:#102f40;color:white}header b{color:#81e4ca;letter-spacing:2px;font-size:.8rem}
    h1,h2{line-height:1.15;margin:8px 0}h1{font-size:2.3rem}p{max-width:88ch}
    div{overflow:auto}table{width:100%;border-collapse:collapse;margin:14px 0;font-variant-numeric:tabular-nums}
    td,th{padding:10px;border-bottom:1px solid #dce5e8;white-space:nowrap;text-align:right}
    th{background:#e7f5f1;color:#005a52;font-size:.9rem}td:first-child,th:first-child{text-align:left}
    a{color:#00685e;font-weight:600}small{color:#c1d2d8}
    </style>"""+refresh+"<body>"+"".join(content)+"</body></html>"
    tmp=ROOT/"review.tmp"
    tmp.write_text(page,encoding="utf-8")
    tmp.replace(ROOT/"review.html")
    return state["done"]


def measures(win,models,field):
    return [[models,field,label,f'{win[k]["old"]["hands"]:,}',f'{win[k]["old"]["bb100"]:+.2f}',
             f'{win[k]["new"]["bb100"]:+.2f}',f'{win[k]["delta"]:+.2f}',band(win[k]["interval95"])]
            for k,label in NAMES.items()]


if __name__=="__main__":
    for _ in range(1440):
        if build() or "--watch" not in sys.argv or (ROOT/"PAUSE").exists():
            break
        time.sleep(15)
