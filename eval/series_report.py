"""Build a local live report from the public aggregate counters. No web server."""
import argparse
from datetime import datetime
from html import escape
import json
import time
from pathlib import Path

import psutil

from eval.series import OUTPUT, RUNS, HANDS, publish


def running(data):
    try:
        return (data['status']=="Running" or data['status'].startswith("Waiting")) and (
            "eval.series" in psutil.Process(data["pid"]).cmdline())
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def remaining(data):
    hours = data["eta_hours"]
    if data["status"]=="Complete":
        return "Finished"
    if hours is None or data["hands"]<10:
        return "Measuring speed"
    if hours>=48:
        return f"{hours/24:.1f} days left"
    if hours<1:
        return f"{hours*60:.0f} minutes left"
    return f"{hours:.1f} hours left"


def render(states, refresh):
    total = sum(t["hands"] for t in states.values())
    target = sum(t["target"] for t in states.values())
    tiles = []
    for mode, data in states.items():
        active = running(data)
        state = data["status"]
        if not active and (state=="Running" or state.startswith("Waiting")):
            state = "Stopped"
        for name, t in data["opponents"].items():
            n, result = t["hands"], t["net_bb"]
            ratio = 100*n/(RUNS*HANDS)
            rate = t["bb100"]
            interval = t["interval95"]
            if interval is not None:
                note = f"95% interval {interval[0]:+.2f} to {interval[1]:+.2f} BB/100"
            else:
                note = f'{t["profitable_runs"]} profitable runs out of {t["complete_runs"]} complete'
            eta = remaining(data) if active else ""
            tiles.append(f"""<section><div class="row"><h2>{escape(name)}</h2><small>{escape(state)}</small></div>
              <div class="row"><strong>{n:,} <em> / {RUNS*HANDS:,}</em></strong><b>{ratio:.3f}%</b></div>
              <progress value="{n}" max="{RUNS*HANDS}"></progress>
              <div class="metrics"><div>Net BB<span>{result:+,.2f}</span></div>
              <div>BB / 100<span>{f'{rate:+,.2f}' if rate is not None else '&mdash;'}</span></div>
              <div>Runs<span>{t['complete_runs']} / {RUNS}</span></div></div>
              <p>{note}</p><div class="row"><a href="{mode}/runs.csv">Run details (CSV)</a><b>{eta}</b></div>
              <footer>Last save {escape(data['updated'][:19].replace('T',' '))} &middot; {data['errors']} service errors</footer></section>""")
    refresh_meta = '<meta http-equiv="refresh" content="30">' if refresh else ""
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">{refresh_meta}
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Riverlab | Match results</title>
<style>
*{{box-sizing:border-box}}body{{background:#09191c;color:#e5f2ed;font:16px/1.55 system-ui;margin:0}}
main{{max-width:1150px;padding:32px 20px;margin:auto}}h1{{font-size:clamp(1.7rem,5vw,3rem);letter-spacing:-.04em;margin:8px 0}}
h2{{margin:0;font-size:1.28rem}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(305px,100%),1fr));gap:16px}}
section{{background:#102729;border:1px solid #284143;border-radius:15px;padding:21px;min-width:0}}
.row,.metrics{{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap}}
.row:first-child{{margin-bottom:20px}}small,a,b,label{{color:#8ae6bc;font-weight:600}}
small{{padding:3px 10px;border-radius:32px;background:#1c3936}}em,p,footer,.metrics{{color:#afc4c5;font-style:normal}}
b,footer,p,.metrics,a{{font-size:.87rem}}span,strong{{font-size:1.25rem;font-weight:600;color:#fff;display:block}}
*{{font-variant-numeric:tabular-nums}}progress{{height:9px;width:100%;accent-color:#63dbb4;margin:11px 0 18px}}
footer{{border-top:1px solid #294346;padding-top:10px;margin-top:14px;font-size:.77rem}}
</style><main><label>RIVERLAB &nbsp; / &nbsp; HEADS-UP HOLD'EM</label>
<h1>{total:,} of {target:,} hands</h1><p>100 runs per opponent. Each run has 10,000 hands.
The three local bots play the same deals in both seats. Only local matches count.</p>
<div class="grid">{''.join(tiles)}</div>
<p>BB means big blinds. BB / 100 measures net big blinds per 100 hands.
Early results can change sharply. The 95% interval uses all 100 completed runs.
Time estimates assume continuous operation.</p>
<footer>Report updated {datetime.now().astimezone().isoformat(timespec='seconds')}. Check the last save time for each job.</footer>
</main></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch",action="store_true")
    args = parser.parse_args()
    while True:
        states = {name:json.loads((OUTPUT/name/"status.json").read_text())
                  for name in ("local",)}
        refresh = args.watch and any(running(s) for s in states.values())
        publish(OUTPUT/"Results.html",render(states,refresh))
        if not refresh:
            break
        time.sleep(20)


if __name__=="__main__":
    main()
