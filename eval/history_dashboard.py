"""Build a local, offline comparison. No training or new hands."""
from decimal import Decimal, ROUND_HALF_UP
from html import escape
import json
import math
from pathlib import Path

from eval.history_action_view import panel as action_panel
from eval.history_button_view import panel as button_panel
from eval.history_first_price_view import panel as first_price_panel
from eval.history_returns import GROUPS
from eval.history_streets import STREETS, RIVER_ENDS

ROOT = Path(__file__).resolve().parents[1]/"data/candidates"
DEST = ROOT/"history_drift01"
NAMES = {"cfr":"CFR-NLHE", "wiz":"WizGTO"}


def load():
    original = json.loads((ROOT/"deep01/results.json").read_text(encoding="utf8"))
    audit = json.loads((DEST/"report.json").read_text(encoding="utf8"))
    if not original.get("done"):
        raise ValueError("Incomplete benchmark")
    for name in NAMES:
        base, stats = original[name], audit[name]
        n = base["hands"]
        if (n != sum(base[k] for k in ("wins","losses","ties")) or n != 100_000
                or stats["all"]["paired_hands"] != n
                or stats["all"]["bb100"] != base["scores"]["delta"]["bb100"]
                or stats["retained"]["blocks"]+stats["flagged_blocks"] != stats["all"]["blocks"]
                or stats["retained"]["paired_hands"] != stats["retained"]["blocks"]*200
                or len(stats["events"]) != stats["opponent_first_in_stream"]):
            raise ValueError("Source report mismatch")
        for view in ("all","retained"):
            r = stats[view]
            if not r["interval95"] or not all(math.isfinite(x) for x in [r["bb100"],*r["interval95"]]):
                raise ValueError("Insufficient data for a paired comparison")
        for arm, key in (("adaptive","old"), ("large","new")):
            entries = stats["streets"][arm]
            showdown = stats["returns"][arm]["ending"]["Showdown"]
            if (set(entries) != set(STREETS) or sum(r["net"] for r in entries.values()) != base[key]
                    or sum(r["showdown"] for r in entries.values()) != showdown["won"]-showdown["lost"]
                    or any(not 0 <= r["hands"] <= n or abs(r["net"]) > r["matched"] for r in entries.values())):
                raise ValueError("Street ledger changed")
            ends = stats["river_ends"][arm]
            if (set(ends)!=set(RIVER_ENDS) or sum(v["funded"] for v in ends.values())!=entries["River"]["hands"]
                    or sum(v["net"] for v in ends.values())!=entries["River"]["net"]
                    or any(not 0 <= v["funded"] <= v["decisions"] <= n for v in ends.values())):
                raise ValueError("Closing wagers changed")
            for move in ("call","fold"):
                case = stats["river"][arm][move]
                lo, hi = case["interval95"]
                if (not 0 < case["decisions"] <= n or case["chips"]/n != case["bb100"]
                        or not math.isfinite(lo) or not math.isfinite(hi) or lo > hi):
                    raise ValueError("Inconsistent river check")
            for dim, labels in GROUPS.items():
                view = stats["returns"][arm][dim]
                rows = list(view.values())
                if (set(view) != set(labels) or sum(r["hands"] for r in rows) != n
                        or sum(r["won"]-r["lost"] for r in rows) != base[key]
                        or any(r["contribution"] != (r["won"]-r["lost"])/n for r in rows)):
                    raise ValueError("Contribution totals changed")
    return original, audit


def plot(name, data, radius):
    estimate = data["bb100"]
    low, high = data["interval95"]
    pct = lambda value: 50+50*value/radius
    return f"""<article>
    <div class="line"><h3>{escape(name)}</h3><strong>{estimate:+.2f}</strong></div>
    <div class="axis" aria-hidden="true"><div class="interval" style="left:{pct(low):.4f}%;width:{pct(high)-pct(low):.4f}%"></div>
    <div class="dot" style="left:{pct(estimate):.4f}%"></div></div>
    <div class="ticks" aria-hidden="true"><span>-{radius}</span><span>0</span><span>+{radius}</span></div>
    <p>95% interval <b>{low:+.2f} to {high:+.2f}</b> &middot; {data['paired_hands']:,} pairs</p></article>"""


def outcome(name, data):
    n = data["hands"]
    def percent(key):
        return (Decimal(data[key])*100/n).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    rows = ""
    for k,label in (("old","Adaptive"),("new","Large pot")):
        score = data["scores"][k]
        a,b = score["interval"]
        rows += f'<tr><th>{label}</th><td>{score["bb100"]:+.2f}</td><td>{a:+.2f} to {b:+.2f}</td></tr>'
    counts = "".join(f'<div><b>{data[key]:,}</b><small>{label}</small></div>'
                     for key,label in (("wins","Wins"),("losses","Losses"),("ties","Ties")))
    return f"""<section><h3>{escape(name)}</h3>
    <table><thead><tr><th>Policy</th><th>BB/100</th><th>95% interval</th></tr></thead><tbody>{rows}</tbody></table>
    <p>Adaptive won {percent('previous_wins')}% of hands. Large pot won {percent('wins')}%.</p><div class="counts" aria-label="Large pot results" role="group">{counts}</div>
    <p>Full stacks lost &middot; {data['old_full_losses']} adaptive, {data['full_losses']} large pot</p></section>"""


def breakdown(name, stats):
    titles = {"amount":"Change in stack (BB)", "seat":"Seat", "ending":"Hand ending"}
    tables = ""
    for dim, labels in GROUPS.items():
        rows = ""
        for label in labels:
            old, new = (stats["returns"][arm][dim][label] for arm in ("adaptive","large"))
            rows += f"""<tr><th>{escape(label)}</th><td>{old['contribution']:+.2f}</td>
            <td>{new['contribution']:+.2f}</td></tr>"""
        tables += f"""<table><thead><tr><th>{titles[dim]}</th><th>Adaptive</th><th>Large pot</th></tr></thead>
        <tbody>{rows}</tbody></table>"""
    return f'<section><h3>{escape(name)}</h3>{tables}</section>'


def street_table(name, stats):
    n = stats["all"]["paired_hands"]
    body = ""
    for arm, label in (("adaptive","Adaptive"),("large","Large pot")):
        rows = ""
        for street in STREETS:
            data = stats["streets"][arm][street]
            rows += f"""<tr><th>{street}</th><td>{data['hands']:,}</td>
            <td>{data['net']/n:+.2f}</td><td>{data['showdown']/n:+.2f}</td></tr>"""
        body += f"""<table><thead><tr><th>{label}</th><th>Hands</th><th>Net</th>
            <th>Showdown</th></tr></thead><tbody>{rows}</tbody></table>"""
    return f'<section><h3>{escape(name)}</h3>{body}</section>'


def ending_table(name, stats):
    n=stats["all"]["paired_hands"]
    body=""
    for arm,label in (("adaptive","Adaptive"),("large","Large pot")):
        rows=""
        for ending in RIVER_ENDS:
            data=stats["river_ends"][arm][ending]
            rows+=f"""<tr><th>{ending}</th><td>{data['decisions']:,}</td><td>{data['funded']:,}</td>
                <td>{data['net']/n:+.2f}</td></tr>"""
        body+=f"""<table><thead><tr><th>{label}</th><th>Hands</th><th>Matched</th><th>Net</th></tr></thead>
        <tbody>{rows}</tbody></table>"""
    return f'<section><h3>{escape(name)}</h3>{body}</section>'


def river_table(name, stats):
    rows = ""
    for arm, label in (("adaptive","Adaptive"), ("large","Large pot")):
        for action in ("call","fold"):
            data = stats["river"][arm][action]
            lo, hi = data["interval95"]
            rows += f"""<tr><th>{label} &middot; {action}</th><td>{data['decisions']:,}</td>
            <td>{data['bb100']:+.2f}<br><span>{lo:+.2f} to {hi:+.2f}</span></td></tr>"""
    return f"""<section><h3>{escape(name)}</h3><table><thead><tr><th>Observed move</th>
    <th>Count</th><th>BB/100<br>95% interval</th></tr></thead><tbody>{rows}</tbody></table></section>"""


def history_table(label, data, baseline):
    n = data["blocks"]
    if not n or n != baseline["blocks"]:
        raise ValueError("Different sets of history blocks")
    rows, changes = [], {}
    for key, name, size in (("warmup","1 to 4",8), ("early","5 to 52",96),
                            ("late","53 to 100",96), ("late_minus_early","Late minus early",0)):
        row = data[key]
        if size:
            if row["hands"] != n*size:
                raise ValueError("Unequal history windows")
            changes[key] = row["new"]-row["old"]
            value = changes[key]/row["hands"]
        else:
            value = (changes["late"]-changes["early"])/(96*n)
        lo, hi = row["interval95"]
        if (not math.isclose(value, row["delta_bb100"], abs_tol=1e-10) or
                not all(math.isfinite(x) for x in (lo,hi,value)) or lo>hi):
            raise ValueError("Invalid history window estimate")
        rows.append(f"<tr><th>{name}</th><td>{value:+.2f}</td><td>{lo:+.2f} to {hi:+.2f}</td></tr>")
    if sum(changes.values())/(200*n) != baseline["bb100"]:
        raise ValueError("History totals differ from the comparison")
    direction = "The last interval includes zero." if lo<=0<=hi else "The last interval excludes zero."
    return f"""<section><h3>{escape(label)} &middot; {n} blocks</h3>
    <table><thead><tr><th>Hands</th><th>BB/100</th><th>95% interval</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table><p>{direction}</p></section>"""


def history_panel(audit):
    path = ROOT/"history_windows01/report.json"
    if not path.exists():
        return ""
    data = json.loads(path.read_text(encoding="utf8"))
    grids = []
    for mode, group in (("all","whole"), ("retained","retained")):
        tables = ''.join(history_table(label,data[k][mode],audit[k][mode]) for k,label in NAMES.items())
        grids.append(f'<div class="cols results {group}">{tables}</div>')
    return f"""<details id="windows"><summary>Did the advantage grow later in each match?</summary>
    <p>Each row shows the change from the adaptive policy to the large-pot policy.
    Both policies start with four hands before the specialist can act.
    The next two periods each contain 48 hands from each seat per block.</p>
    {''.join(grids)}
    <p>The last row compares the two periods inside each block.
    If its interval includes zero, the direction remains uncertain.
    Other differences between hands can affect these results.</p></details>"""


def display_change(value):
    if not value:
        return "0.00"
    if abs(value)<0.005:
        return f"{value:+.{max(3,-math.floor(math.log10(abs(value))))}f}"
    return f"{value:+.2f}"


def transition_table(label, data, baseline, reference):
    from eval.history_transitions import CELLS, ending
    from eval.history_showdowns import GROUPS

    n = data["hands"]
    rows, groups = data["rows"], reference["groups"]
    if (not n or n!=baseline["paired_hands"] or n!=reference["hands"]
            or set(rows)!={a+" to "+b for a,b in CELLS} or set(groups)!=set(GROUPS)
            or sum(c["hands"] for c in rows.values())!=n
            or sum(c["new"]-c["old"] for c in rows.values())/n!=baseline["bb100"]):
        raise ValueError("Different paired samples")
    for arm,field,j in (("adaptive","old",0),("large","new",1)):
        for kind in ("fold","small","large"):
            selected=[v for key,v in rows.items() if key.split(" to ")[j]==kind]
            sources=[v[arm] for key,v in groups.items() if ending(key)==kind]
            if (sum(v["hands"] for v in selected)!=sum(v.get("hands",0) for v in sources)
                    or sum(v[field] for v in selected)!=sum(v.get("chips",0) for v in sources)):
                raise ValueError("Different ending totals")

    lines, total, paired, large = [], 0, 0, 0
    for a,b in CELLS:
        c = rows[a+" to "+b]
        change=c["new"]-c["old"]
        restricted=(c["new"] if b=="large" else 0)-(c["old"] if a=="large" else 0)
        if (not 0<=c["better"]+c["worse"]<=c["changed"]<=c["hands"] or
                c["paired_bb100"]!=change/n or c["large_bb100"]!=restricted/n):
            raise ValueError("Invalid comparison row")
        if "large" not in (a,b):
            continue
        total+=c["hands"]
        paired+=change
        large+=restricted
        lines.append(f'<tr><th>{a.title()} &rarr; {b}</th><td>{c["hands"]:,}</td>'
                     f'<td>{display_change(restricted/n)}</td><td>{display_change(change/n)}</td></tr>')
    union=data["large_either"]
    lo,hi=union["interval95"]
    if (total!=union["hands"] or paired/n!=union["paired_bb100"] or
            not all(math.isfinite(v) for v in [lo,hi]) or lo>hi):
        raise ValueError("Invalid paired contribution")
    certainty="includes" if lo<=0<=hi else "excludes"
    return f"""<section><h3>{escape(label)} &middot; {n:,} pairs</h3>
    <table><thead><tr><th>Endings</th><th>Pairs</th><th>Large only</th><th>Paired</th></tr></thead>
    <tbody>{''.join(lines)}</tbody>
    <tfoot><tr><th>Combined</th><td>{total:,}</td><td>{display_change(large/n)}</td><td>{display_change(paired/n)}</td></tr></tfoot></table>
    <p>The paired 95% interval runs from <b>{display_change(lo)} to {display_change(hi)}</b> BB/100. It {certainty} zero.</p></section>"""


def transition_panel(audit):
    path = ROOT/"history_transitions01/report.json"
    if not path.exists():
        return ""
    data = json.loads(path.read_text(encoding="utf8"))
    show = json.loads((ROOT/"history_showdowns01/report.json").read_text(encoding="utf8"))
    grids=[]
    for mode,group in (("all","whole"),("retained","retained")):
        tables=''.join(transition_table(label,data[k][mode],audit[k][mode],show[k][mode])
                       for k,label in NAMES.items())
        grids.append(f'<div class="cols results {group}">{tables}</div>')
    return f"""<details id="transitions"><summary>Did large showdowns cost more on the same deals?</summary>
    <p>Each pair uses the same cards and seat. The arrow runs from the adaptive policy to the large-pot policy.
    Large means a showdown worth at least 20 BB. Small means a smaller showdown. Either player can fold.</p>
    <p><b>Large only</b> counts chips at large showdowns. <b>Paired</b> counts both results, including the cost of a fold.
    Both columns show the change in BB/100 across the entire sample. Positive favors the large-pot policy.</p>
    {''.join(grids)}
    <p>Each row requires a large showdown from at least one policy. The combined interval resamples complete blocks.
    These selected hands cannot establish which individual moves were mistakes.</p></details>"""


def correction_note(sample, report):
    from eval.history_metrics import PAIR_SIZE

    n = sample["hands"]
    counts = [sum(c["hands"] for c in sample[arm]["streets"].values()) for arm in ("adaptive","large")]
    if (report["hands"]!=n or report["blocks"]*PAIR_SIZE!=n
            or report["correction_bb100"]!=sample["paired"]["correction_bb100"]
            or any(type(report[k]) is not int for k in ("blocks","active_blocks","nonzero","both","one","positive"))
            or not 0<=report["both"]<=min(counts) or not 0<=report["one"]<=n-report["both"]
            or 2*report["both"]+report["one"]!=sum(counts)
            or not 0<=report["active_blocks"]<=min(report["blocks"],report["nonzero"])
            or not 0<=report["positive"]<=report["nonzero"]<=report["one"]+report["both"]):
        raise ValueError("Invalid card sensitivity sample")
    bounds=report["correction95"]
    if (not isinstance(bounds,list) or len(bounds)!=2 or
            not all(type(v) in (int,float) and math.isfinite(v) for v in bounds) or bounds[0]>bounds[1]):
        raise ValueError("Invalid correction interval")
    return f"""<p>Only {report['nonzero']:,} pairs in {report['active_blocks']:,} blocks changed the difference.
    The adjustment alone was <b>{display_change(report['correction_bb100'])}</b> BB/100.
    Its 95% interval was {display_change(bounds[0])} to {display_change(bounds[1])}.</p>"""


def runout_table(label, data, baseline, reference, influence=None):
    from eval.history_runouts import ARMS, STACK, STREETS, UNITS

    n,paired = data["hands"],data["paired"]
    if (type(n) is not int or n<=0 or n!=baseline["paired_hands"] or n!=reference["hands"]
            or paired["actual_bb100"]!=baseline["bb100"] or paired["actual95"]!=baseline["interval95"]):
        raise ValueError("All-in sample changed")
    lines,adjustments,recorded = [],[],[]
    for arm,name in zip(ARMS,("Adaptive","Large pots"),strict=True):
        row = data[arm]
        cells = row["streets"]
        chips = sum(v[arm]["chips"] for v in reference["groups"].values())
        if set(cells)!=set(STREETS) or row["chips"]!=chips or row["actual_bb100"]!=chips/n:
            raise ValueError("All-in baseline mismatch")
        count,change = 0,0
        for street,c in cells.items():
            hands,actual,units = c["hands"],c["actual"],c["units"]
            boards = 44 if street=="turn" else 990
            if (any(type(v) is not int for v in (hands,actual,units)) or not 0<=hands<=n
                    or abs(actual)>hands*STACK or actual%STACK
                    or abs(units)>hands*STACK*UNITS or units%(STACK*(UNITS//boards))):
                raise ValueError("Invalid all-in totals")
            count+=hands
            change+=units-actual*UNITS
        if count>n or row["adjusted_bb100"]!=(chips*UNITS+change)/(UNITS*n):
            raise ValueError("Incorrect card adjustment")
        recorded.append(chips)
        adjustments.append(change)
        lines.append(f'<tr><th>{name}</th><td>{count}</td><td>{display_change(chips/n)}</td>'
                     f'<td>{display_change(row["adjusted_bb100"])}</td></tr>')
    diff=recorded[1]-recorded[0]
    effect=adjustments[1]-adjustments[0]
    bounds=paired["adjusted95"]
    if (diff/n!=paired["actual_bb100"] or paired["correction_bb100"]!=effect/(n*UNITS)
            or paired["adjusted_bb100"]!=(diff*UNITS+effect)/(n*UNITS)
            or not isinstance(bounds,list) or len(bounds)!=2
            or not all(type(x) in (float,int) and math.isfinite(x) for x in bounds) or bounds[0]>bounds[1]):
        raise ValueError("Invalid paired all-in result")
    return f"""<section><h3>{escape(label)} &middot; {n:,} pairs</h3>
    <table><thead><tr><th>Policy</th><th>All-ins</th><th>Actual</th><th>Adjusted</th></tr></thead>
    <tbody>{''.join(lines)}</tbody><tfoot><tr><th colspan="2">Paired change</th>
    <td>{display_change(diff/n)}</td><td>{display_change(paired["adjusted_bb100"])}</td></tr></tfoot></table>
    <p>Adjusted 95% interval for the change<br><b>{display_change(bounds[0])} to {display_change(bounds[1])}</b> BB/100.</p>
    {correction_note(data,influence) if influence is not None else ''}</section>"""


def runout_panel(audit):
    path=ROOT/"history_runouts01/report.json"
    if not path.exists():
        return ""
    data=json.loads(path.read_text(encoding="utf8"))
    reference=json.loads((ROOT/"history_showdowns01/report.json").read_text(encoding="utf8"))
    note=ROOT/"runout_influence01/report.json"
    influence=json.loads(note.read_text(encoding="utf8")) if note.exists() else None
    grids=[]
    for mode,group in (("all","whole"),("retained","retained")):
        tables=''.join(runout_table(label,data[k][mode],audit[k][mode],reference[k][mode],
                                    influence[k][mode] if influence is not None else None)
                       for k,label in NAMES.items())
        grids.append(f'<div class="cols results {group}">{tables}</div>')
    return f"""<details id="runouts"><summary>How much did later cards affect all-ins?</summary>
    <p>We counted hands where both players went all-in before the river.
    We kept the actual flop and both hands. After a turn all-in, we also kept the turn.</p>
    <p>Adjusted scores average every possible remaining card combination.
    Other hands keep their original results. Both columns use BB/100 across the whole sample.</p>
    {''.join(grids)}
    <p>The recorded CFR-NLHE change interval still includes zero. Both policies lost chips to CFR-NLHE.
    This extra comparison keeps later decisions fixed. It cannot prove a strategy improved.</p></details>"""


def price_table(name, data, arm, tier):
    n=data["hands"]
    rows=[]
    for wager in ("bet","raise"):
        for move in ("call","fold"):
            r=data[arm][f"{tier}/{wager}/{move}"]
            size, pot, cost, paid=r["decisions"],r["pot"],r["cost"],r["receipts"]
            if (not all(type(k) is int for k in (size,pot,cost,paid,r["chips"],r["blocks"],r["wins"],r["ties"]))
                    or not 0 <= size <= n or not 0 <= r["blocks"] <= min(data["blocks"],size)
                    or not 0 <= r["wins"] <= size or not 0 <= r["ties"] <= size-r["wins"]
                    or not 0 <= paid <= pot <= 40000*size or cost < size or 2*cost>pot
                    or r["chips"] != (paid-cost if move=="call" else cost-paid)
                    or r["bb100"] != r["chips"]/n):
                raise ValueError("Invalid river price totals")
            if not size:
                if any(r[k] is not None for k in ("required","observed","interval95")):
                    raise ValueError("Empty group has a price")
                continue
            if (not r["blocks"] or (pot-cost>=2000*size)!=(tier=="large") or
                    r["required"]!=cost/pot or r["observed"]!=paid/pot):
                raise ValueError("River price does not match pot")
            bounds=r["interval95"]
            if (not isinstance(bounds,list) or len(bounds)!=2 or
                    not all(type(v) in (float,int) and math.isfinite(v) for v in bounds)
                    or bounds[0]>bounds[1]):
                raise ValueError("Invalid river price interval")
            rows.append(f"""<tr><th scope="row">{wager.title()} &rarr; {move}<br>
                <span>{size:,} moves</span></th>
                <td>{r['required']:.2%}<br><span>{r['observed']:.2%}</span></td>
                <td>{display_change(r['bb100'])}<br><span>{display_change(bounds[0])} to {display_change(bounds[1])}</span></td></tr>""")
    return f"""<section><h3>{escape(name)} &middot; {n:,} hands</h3>
        <table><thead><tr><th>Wager &rarr; move</th><th>Needed<br>Actual</th><th>BB/100<br>95% interval</th></tr></thead>
        <tbody>{''.join(rows)}</tbody></table></section>"""


def price_panel(audit):
    from eval.history_prices import GROUPS, ARMS, reconcile
    path=ROOT/"history_prices01/report.json"
    if not path.exists():
        return ""
    report=json.loads(path.read_text(encoding="utf8"))
    content=[]
    for mode,group in (("all","whole"),("retained","retained")):
        tables=[]
        for arm in ARMS:
            for tier in ("large","small"):
                body=[]
                for key,label in NAMES.items():
                    data=report[key][mode]
                    reference=audit[key][mode]
                    if (data["blocks"]!=reference["blocks"] or data["hands"]!=reference["paired_hands"]
                            or set(data[arm])!={"/".join(t) for t in GROUPS}
                            or sum(row["decisions"] for row in data[arm].values())>data["hands"]):
                        raise ValueError("Unexpected river decision sample")
                    if mode=="all":
                        reconcile(data[arm],audit[key]["river"][arm],audit[key]["river_ends"][arm])
                    elif data["blocks"]==report[key]["all"]["blocks"] and data!=report[key]["all"]:
                        raise ValueError("Unchanged sample has different river prices")
                    body.append(price_table(label,data,arm,tier))
                tables.append(f'<div class="cols results policy-{arm} pot-{tier}">{"".join(body)}</div>')
        content.append(f'<div class="price-view {group}">{"".join(tables)}</div>')
    return f"""<details id="prices"><summary>Did the last river move beat the alternative?</summary>
    <p>Bet and raise describe the wager Riverlab faced. Pot size includes that wager before the decision.
    A raise follows Riverlab's earlier bet or raise on this river.</p>
    <input type="radio" id="p-large" name="price-policy" checked><label for="p-large">Large-pot policy</label>
    <input type="radio" id="p-adaptive" name="price-policy"><label for="p-adaptive">Adaptive policy</label><br>
    <input type="radio" id="pot-big" name="price-band" checked><label for="pot-big">20 BB or more</label>
    <input type="radio" id="pot-small" name="price-band"><label for="pot-small">Below 20 BB</label>
    {''.join(content)}
    <p>Needed is the share required to call. Actual is the share at showdown if Riverlab called, even on folds.
    Both weight larger final pots more. A split earns half.</p>
    <p>A positive number favors the recorded action over switching all the listed decisions.
    Each rate uses all hands in the selected sample. These exploratory intervals cannot grade an individual hand.</p></details>"""


def render(original, audit):
    radius = math.ceil(max(abs(x) for stats in audit.values() for mode in ("all","retained")
                           for x in [stats[mode]["bb100"],*stats[mode]["interval95"]]))+1
    charts = {}
    for mode in ("all","retained"):
        charts[mode] = "".join(plot(label,audit[k][mode],radius) for k,label in NAMES.items())
    cards = "".join(outcome(label,original[k]) for k,label in NAMES.items())
    cuts = "".join(breakdown(label,audit[k]) for k,label in NAMES.items())
    endings = "".join(ending_table(label,audit[k]) for k,label in NAMES.items())
    streets = "".join(street_table(label,audit[k]) for k,label in NAMES.items())
    rivers = "".join(river_table(label,audit[k]) for k,label in NAMES.items())
    cfr = audit["cfr"]["returns"]["large"]
    fold = cfr["ending"]["Fold"]["contribution"]
    showdown = cfr["ending"]["Showdown"]["contribution"]
    worst = min(cfr["amount"], key=lambda k:cfr["amount"][k]["contribution"])
    if not (original["cfr"]["wins"] > 50_000 and original["cfr"]["new"] < 0
            and fold > 0 > showdown and worst == "10 to <50"
            and audit["cfr"]["all"]["interval95"][0] <= 0 <= audit["cfr"]["all"]["interval95"][1]):
        raise ValueError("Interpretation no longer matches the historical data")
    detail = ""
    for name,label in NAMES.items():
        stats = audit[name]
        detail += f"""<p><b>{label}</b> &middot; {stats['flagged_blocks']} of {stats['all']['blocks']} blocks flagged.
        In {stats['opponent_first_in_stream']} histories, the opponent changed its move first.</p>"""
        for e in stats["events"]:
            detail += f"""<div class="event">Block {e['block']} &middot; leg {e['leg']} &middot; hand {e['hand']}
            <code>{escape(e['deal'])}</code></div>"""
    return """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Riverlab | Large-pot comparison</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:32px 4vw 60px;max-width:1120px;background:#0a1113;color:#f2f7f4;font:16px/1.5 'Segoe UI',sans-serif}
header,section{margin-bottom:20px}header{border-bottom:1px solid #344246;padding:0 0 20px}
small{display:block;color:#84e7bf;font-size:12px;text-transform:uppercase;letter-spacing:1px}
h1,h2,h3,p{margin:0}h1,h2{font:normal clamp(30px,4vw,50px)/1.1 Georgia,serif;margin:12px 0}h2{font-size:27px}
p{color:#bdcdcb;font-size:14px;margin-top:10px}b{color:#f2f7f4}
section,details{background:#152124;padding:22px;border-radius:16px;border:1px solid #314142}
section h2{margin-top:0}.cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.line,.ticks,.counts,.event{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap}
.line{margin-top:22px}.line strong{font-size:23px;color:#84e7bf}
.axis{margin:15px auto 7px;height:6px;background:#354849;border-radius:6px;position:relative}
.axis:before{content:'';position:absolute;left:50%;top:-8px;height:22px;border-left:1px solid white}
.interval,.dot{position:absolute;height:100%;background:#84e7bf;border-radius:6px}
.dot{background:#ffc16a;box-shadow:0 0 0 2px #152124;width:14px;height:14px;border-radius:50%;transform:translate(-50%,-4px)}
.ticks{display:grid;grid-template-columns:1fr auto 1fr;color:#a6bbba;font-size:12px}.ticks span:last-child{text-align:right}fieldset{padding:0;border:none;margin:16px 0 0;min-width:0}
legend{font-weight:600;margin-bottom:6px}label{display:inline-block;margin-right:10px;padding:9px 0;font-size:14px;cursor:pointer}
input{accent-color:#84e7bf}.retained,#omit:checked~.whole{display:none}#omit:checked~.retained{display:grid}
.raise-replies{margin-top:16px;padding:12px;background:#0b1819;border-radius:12px}
.raise-replies h4{margin:0 0 8px;font-size:14px}.raise-replies p{font-size:13px}
.reply-row{display:grid;grid-template-columns:52px 1fr 40px 53px;gap:5px;align-items:center;text-align:right;
font-variant-numeric:tabular-nums;padding:5px 0;font-size:13px}
.reply-row span:first-child{text-align:left}.reply-row div{background:#304547;border-radius:4px;overflow:hidden}
.reply-row i{display:block;height:6px;background:#84e7bf}
#changes{margin:12px 0 0}
#changes th:first-child{width:auto}#changes td{padding:7px 0 7px 3px}
#changes span{color:#bdcdcb;font-size:12px}#changes tfoot{color:#84e7bf;font-weight:600}
#changes td:last-child{white-space:nowrap}#changes fieldset{margin-bottom:8px}
#omit:checked~#changes .retained{display:grid}
#omit:checked~#changes .whole,#changes #act-large:checked~.results:not(.act-large),
#changes #act-small:checked~.results:not(.act-small),#changes #act-both:checked~.results:not(.act-both){display:none}
@media(max-width:500px){#changes label{width:calc(100% - 40px);margin-right:0}}
#omit:checked~#windows .whole{display:none}#omit:checked~#windows .retained{display:grid}
#omit:checked~#transitions .whole{display:none}#omit:checked~#transitions .retained{display:grid}
#omit:checked~#runouts .whole{display:none}#omit:checked~#runouts .retained{display:grid}
#runouts{margin:12px 0 0}#runouts th:first-child{width:auto}#runouts td{padding-left:6px}
#runouts tfoot{color:#84e7bf;font-weight:600}
:is(.payment-costs,.next-cost){padding:12px;margin-top:14px;background:#101b1e}
:is(.payment-costs,.next-cost) .counts{font-size:14px;margin-top:8px}
.payment-costs i{display:inline-block;width:10px;height:10px;margin-right:6px}
.payment-costs .price{background:#89b8f5}
.payment-costs .extra{background:#f9c570}
.payment-costs .later{background:#dc97e3}
.cost-bar{display:flex;margin:16px 0 10px;border-radius:5px;overflow:hidden}
.cost-bar i{margin:0}
#first-price{margin:12px 0 0}#first-price th:first-child{width:auto}
#first-price tr:last-child td{color:#84e7bf;font-weight:600}
#first-price span{color:#bdcdcb;font-size:12px;font-weight:400}
#omit:checked~#first-price .retained{display:grid}
#omit:checked~#first-price .whole,#first-price #fp-adaptive:checked~.fp-large,
#first-price #fp-large:checked~.fp-adaptive{display:none}
@media(max-width:800px){#first-price .results{gap:24px}}
@media(max-width:500px){#first-price label{width:calc(100% - 40px);margin-right:0}}
#button-study{margin:12px 0 0}#button-study th:first-child{width:auto}
#button-study td span,#button-study th span{color:#bdcdcb;font-size:12px}
#button-study td:last-child{white-space:nowrap}#button-study td{padding-left:4px}
#button-study caption{text-align:left;font-size:15px;font-weight:600}
.button-gain{background:#0a1919;border-radius:10px;padding:14px;margin-top:10px;color:#bdcdcb;font-size:13px}
.button-gain b{font-size:20px}
#omit:checked~#button-study .whole,#b-large:checked~.button-view .policy-adaptive,
#b-adaptive:checked~.button-view .policy-large,#b-total:checked~.button-view .results:not(.tier-total),
#b-big:checked~.button-view .results:not(.tier-large),#b-small:checked~.button-view .results:not(.tier-small){display:none}
#omit:checked~#button-study .retained{display:block}
@media(max-width:500px){#button-study label{width:calc(100% - 40px);margin-right:0}}
@media(max-width:800px){.button-view .results{gap:28px}}
#prices{margin:12px 0 0}#prices th:first-child{width:auto}
@media(max-width:500px){#prices label{width:calc(100% - 40px);margin-right:0}}
#prices td span,#prices th span{color:#bdcdcb;font-size:12px}
#prices td:last-child{white-space:nowrap}#prices td{padding-left:4px}
#omit:checked~#prices .whole,#p-large:checked~.price-view .policy-adaptive,
#p-adaptive:checked~.price-view .policy-large,#pot-big:checked~.price-view .pot-small,
#pot-small:checked~.price-view .pot-large{display:none}
#omit:checked~#prices .retained{display:block}
#transitions{margin:12px 0 0}#transitions th:first-child{width:auto}
#transitions td{padding-left:6px;white-space:nowrap}#transitions tfoot{color:#84e7bf;font-weight:600}
#windows{margin:12px 0 0}#windows th:first-child{width:auto}#windows td:last-child{white-space:nowrap}
#windows tr:last-child{color:#84e7bf}#windows thead tr{color:inherit}
table{width:100%;font-size:14px;border-collapse:collapse}td,th{padding:10px 0;text-align:right;border-bottom:1px solid #314142}
th:first-child{text-align:left}th{font-weight:500}td,.event,.line{font-variant-numeric:tabular-nums}
details{margin-bottom:16px}.results{margin-top:14px}.results section{padding:0;border:none;margin:0}
.results table{margin-top:14px}.results thead th{color:#84e7bf}.results th:first-child{width:46%}
#funds th:first-child,#ending th:first-child{width:auto}#funds td,#funds th{padding-right:3px}
#river td span{color:#bdcdcb;font-size:12px}#river th:first-child{width:auto}#river td:last-child{white-space:nowrap}
.counts{margin-top:14px;font-size:20px}summary{cursor:pointer;color:#84e7bf}.event{font-size:13px;padding:5px 0}
@media(min-width:801px){fieldset .cols{column-gap:42px}}
@media(max-width:800px){.cols{grid-template-columns:1fr;gap:6px}section,details{padding:15px}table{font-size:13px}}
@media(max-width:390px){table{font-size:12px}body{padding:16px 10px 30px}}
</style></head>""" + f"""
<body><header><small>Riverlab &middot; deep01 &middot; Offline experiment</small>
<h1>Large-pot comparison</h1>
<p>400,000 simulated hand results. Each policy played 100,000 hands against each bot.
These research policies are separate from the playable opponent.</p></header>
<section><h2>Change in big blinds per 100 hands</h2>
<p>Positive values favor the large-pot policy over the adaptive policy.
The dot shows the average change. The bar shows a 95% interval from resampling complete blocks.</p>
<fieldset><legend>Paired comparison</legend>
<input id="all" type="radio" name="view" checked><label for="all">All blocks</label>
<input id="omit" type="radio" name="view"><label for="omit">Exclude flagged blocks</label>
<div class="cols whole">{charts["all"]}</div><div class="cols retained">{charts["retained"]}</div>
{action_panel(ROOT,audit,NAMES,display_change)}{history_panel(audit)}{transition_panel(audit)}{runout_panel(audit)}{first_price_panel(ROOT,audit,NAMES)}{price_panel(audit)}{button_panel(ROOT,audit,NAMES)}</fieldset>
<p>Each block contains 100 deals played from both seats. Removing blocks after observing results can bias the estimate.</p>
</section>
<h2>Original results for all blocks</h2><div class="cols">{cards}</div>
<details id="sources"><summary>Where did the chips go?</summary>
<p>Each table divides the same 100,000 hands into groups. The numbers show each group's contribution to the overall BB/100 score.
Add rows within one table only. Rounding can affect the total.</p>
<p>Stack change measures how much either player won, regardless of who won. A tie counts as zero.
A fold includes either player folding. A showdown means the cards decided the result.</p>
<div class="cols results">{cuts}</div></details>
<details id="funds"><summary>When did both players put chips in?</summary>
<p>Each row counts hands where both players added chips on that street. It excludes uncalled bets.
Each hand can appear on several streets. A split pot contributes zero to the score.</p>
<p>Net assigns each matched chip to the street where it entered the pot, using the final winner.
Showdown includes only the part of Net decided by the cards. Both columns use BB/100 across all 100,000 hands.</p>
<div class="cols results">{streets}</div>
<p>A later fold can lose chips committed earlier. The figures cannot grade individual decisions.</p></details>
<details id="ending"><summary>Who called or folded on the river?</summary>
<p>Hands counts every closing call or fold. Matched counts hands where both players put chips in on the river.
Folding to the first bet costs no new chips. Folding to a raise can lose an earlier river bet.</p>
<p>Net counts only chips matched on the river, in BB/100 across all 100,000 hands.
A negative result on calls can still beat folding because a call can recover earlier bets.</p>
<div class="cols results">{endings}</div></details>
<details id="river"><summary>Would switching the final river move have helped?</summary>
<p>For each final call, we replayed a fold. For each final fold, we replayed a call.
We used the same cards and kept all earlier actions fixed. These are separate tests.</p>
<p>Positive values favor the recorded move over its alternative across all 100,000 hands.
The intervals resample whole blocks. These differences do not measure total profit or the effect on future hands.</p>
<div class="cols results">{rivers}</div>
<p>This check skips raises. The two policies reached different decisions. Comparing their rows cannot rank the policies.</p></details>
<section><h2>What the scores mean</h2>
<p>Riverlab won more than half its hands against CFR-NLHE but lost chips overall. The large-pot policy gained {fold:.2f} BB/100 from folds and lost {-showdown:.2f} BB/100 at showdown.
The largest net loss came from transfers of 10 to under 50 big blinds.
These groups describe outcomes. They cannot tell us which calls were mistakes.</p>
<p>The CFR-NLHE change interval includes zero. The WizGTO matches shared cached data between histories.
Repeat that comparison with isolated histories before drawing a firm conclusion.</p>
<p>These tests do not measure performance against humans.</p></section>
<details id="drift"><summary>Inspect opponent consistency</summary>
<p>The audit tracks the first different action in each history. It flags a block when the opponent changed first
or sampling stopped early. Block and leg numbers start at zero.</p>{detail}</details>
</body></html>"""


if __name__ == "__main__":
    path = DEST/"comparison.html"
    path.write_text(render(*load()),encoding="utf8")
    print(path)

