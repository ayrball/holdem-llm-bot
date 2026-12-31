"""Render the optional first-action panel in the local comparison."""
from html import escape
import json
from math import isfinite

from eval.history_action_changes import CHANGES
from eval.history_metrics import PAIR_SIZE

BANDS = {"large":"20 BB or more", "small":"Under 20 BB", "both":"All sizes"}


def validate(data, ref):
    n = ref["paired_hands"]
    if type(n) is not int or n <= 0:
        raise ValueError("Missing paired sample")

    def check(row):
        hands, chips, bounds = row["hands"], row["delta"], row["interval95"]
        if (type(hands) is not int or not 0 <= hands <= n or type(chips) is not int
                or abs(chips) > hands*40000 or type(row["bb100"]) not in (int,float)
                or row["bb100"] != chips/n):
            raise ValueError("Invalid action counts or rate")
        if not hands:
            if bounds is not None:
                raise ValueError("Interval without decisions")
        elif (not isinstance(bounds,list) or len(bounds)!=2
              or any(type(x) not in (float,int) or not isfinite(x) for x in bounds)
              or bounds[1] < bounds[0]):
            raise ValueError("Invalid action interval")

    def reconcile(row, parts):
        if any(row[k] != sum(p[k] for p in parts) for k in ("hands","delta")):
            raise ValueError("Inconsistent action breakdown")

    for key in ("same","opponent","match"):
        check(data[key])
    match = data["match"]
    if (match["hands"] != n or match["bb100"] != ref["bb100"]
            or match["interval95"] != ref["interval95"] or data["same"]["delta"]):
        raise ValueError("Different paired match")
    for band in BANDS:
        rows = data[band]
        if set(rows) != {*CHANGES, "total"}:
            raise ValueError("Unknown comparison group")
        for row in rows.values():
            check(row)
        reconcile(rows["total"], [rows[k] for k in CHANGES])
    for key in (*CHANGES, "total"):
        reconcile(data["both"][key], [data["large"][key], data["small"][key]])
    reconcile(match, [data["both"]["total"], data["same"], data["opponent"]])


def raise_replies(data, replay, fmt):
    """Show effects only for the large-pot fold-to-raise row."""
    n = data["match"]["hands"]
    changed = n-data["same"]["hands"]
    target = data["large"]["fold to raise"]
    total, replies = replay["raises"], replay["replies"]
    if (replay["paired_hands"] != n or replay["changed"] != changed or replay["replayed"] != 2*changed
            or set(replies) != {"fold","call","raise"}):
        raise ValueError("Incorrect replay coverage")
    for row in [total, *replies.values()]:
        count, active = row["hands"], row["active_blocks"]
        span = row["omit_one_range"]
        if (type(count) is not int or not 0 <= count <= n or type(active) is not int
                or not 0 <= active <= min(count, n//PAIR_SIZE) or bool(count) != bool(active)
                or type(row["delta"]) is not int or abs(row["delta"]) > count*40000
                or type(row["bb100"]) not in (float,int) or row["bb100"] != row["delta"]/n):
            raise ValueError("Invalid replay count or rate")
        if not count:
            if span is not None:
                raise ValueError("Range without observations")
        elif (not isinstance(span,list) or len(span)!=2
              or any(type(x) not in (float,int) or not isfinite(x) for x in span)
              or not span[0] <= row["bb100"] <= span[1]):
            raise ValueError("Invalid block sensitivity")
    for k in ("hands","delta"):
        if total[k] != target[k] or total[k] != sum(r[k] for r in replies.values()):
            raise ValueError("Incorrect reply totals")
    if not total["hands"]:
        return ""
    lo, hi = total["omit_one_range"]
    def line(key, label):
        row = replies[key]
        pct = 100*row["hands"]/total["hands"]
        return f"""<div class="reply-row"><span>{label}</span>
        <div aria-hidden="true"><i style="width:{pct:.3f}%"></i></div>
        <b>{row["hands"]:,}</b><span>{fmt(row["bb100"])}</span></div>"""
    rows = "".join(line(k,v) for k,v in (("fold","Fold"),("call","Call"),("raise","Re-raise")))
    return f"""<div class="raise-replies">
    <h4>After {total["hands"]:,} raises in place of folds</h4>
    <div class="reply-row"><span>Reply</span><span></span><span>Hands</span><span>BB/100</span></div>
    {rows}
    <p>These results include later moves. They divide the Fold &rarr; raise row above.</p>
    <p>Omitting one block at a time gave <b>{fmt(lo)} to {fmt(hi)} BB/100</b> for this row.
    This checks how much one block can change the result.</p>
    </div>"""


def table(name, data, band, fmt, replay=None):
    rows = data[band]
    def line(key):
        r = rows[key]
        label = {"total":"Riverlab total", "size":"Size only"}.get(key, key.capitalize().replace(" to ", " &rarr; "))
        if r["hands"]:
            lo, hi = r["interval95"]
            result = f'{fmt(r["bb100"])}<br><span>{fmt(lo)} to {fmt(hi)}</span>'
        else:
            result = "&mdash;<br><span>No hands</span>"
        return f'<tr><th scope="row">{label}</th><td>{r["hands"]:,}</td><td>{result}</td></tr>'

    rows_html = "".join(line(k) for k in CHANGES)
    opponent = data["opponent"]
    note = (f'The opponent changed first in {opponent["hands"]:,} hands '
            f'({fmt(opponent["bb100"])} BB/100).' if opponent["hands"] else
            "The opponent never changed first.")
    breakdown = raise_replies(data,replay,fmt) if band == "large" and replay is not None else ""
    return f"""<section><h3>{escape(name)}</h3>
    <p>{data["match"]["hands"]:,} paired hands &middot; {BANDS[band]}</p>
    <table><thead><tr><th>First change</th><th>Hands</th><th>BB/100<br><span>95% interval</span></th></tr></thead>
    <tbody>{rows_html}</tbody><tfoot>{line("total")}</tfoot></table>
    {breakdown}
    <p>Across all sizes, {data["same"]["hands"]:,} hands had identical actions. {note}</p></section>"""


def panel(root, audit, names, fmt):
    path = root/"history_action_changes01/report.json"
    if not path.exists():
        return ""
    report = json.loads(path.read_text(encoding="utf8"))
    if set(report) != set(names):
        raise ValueError("Missing comparison opponent")
    checks = root/"history_action_replay01/report.json"
    replay = json.loads(checks.read_text(encoding="utf8")) if checks.exists() else None
    if replay is not None and set(replay) != set(names):
        raise ValueError("Missing replay opponent")
    grids = []
    for mode, group in (("all","whole"), ("retained","retained")):
        for key in names:
            validate(report[key][mode], audit[key][mode])
        for band in BANDS:
            tables = "".join(table(name,report[key][mode],band,fmt,replay[key][mode] if replay else None)
                             for key,name in names.items())
            grids.append(f'<div class="cols results {group} act-{band}">{tables}</div>')
    options = "".join(
        f'<input type="radio" name="act-band" id="act-{k}"{" checked" if k=="large" else ""}>'
        f'<label for="act-{k}">{label}</label>' for k,label in BANDS.items())
    return f"""<details id="changes"><summary>Which move changed first?</summary>
    <p>Read each row from Adaptive to the large-pot policy. For example, Fold &rarr; raise means Adaptive folded
    and the large-pot policy raised. Both faced the same cards, seat and earlier moves in that hand.</p>
    <p>Use the pot after calling, or the current pot when a check costs nothing.
    Each row shows the final chip change per 100 hands across the full selected sample.</p>
    <fieldset><legend>Pot at the decision</legend>{options}{"".join(grids)}</fieldset>
    <p>Riverlab totals exclude hands where the opponent changed first.
    The intervals include later play and card luck. Earlier hands can differ.
    Compare rows with caution. These results cannot predict the value of a new strategy.</p></details>"""

