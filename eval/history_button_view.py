"""Offline report for river betting on the button and opponent responses."""
from html import escape
import json
import math

ARMS=("large","adaptive")
BANDS=("total","large","small")
REPLIES=("fold","call","raise")


def interval(data,n):
    bounds=data["interval95"]
    if (type(data["chips"]) is not int or data["bb100"]!=data["chips"]/n
            or not isinstance(bounds,list) or len(bounds)!=2 or bounds[0]>bounds[1] or
            not all(type(x) in (int,float) and math.isfinite(x) for x in bounds)):
        raise ValueError("Invalid button rate or interval")
    return f'{bounds[0]:+.2f} to {bounds[1]:+.2f}'


def validate(button,defense,reference):
    n=button["button_hands"]
    if (n<=0 or n!=defense["button_hands"] or 2*n!=reference["paired_hands"]
            or n!=100*button["blocks"] or button["blocks"]!=reference["blocks"]):
        raise ValueError("Different button samples")
    for band in BANDS:
        group=button[band]
        interval(group["delta"],n)
        if group["large"]["chips"]-group["adaptive"]["chips"]!=group["delta"]["chips"]:
            raise ValueError("Incorrect paired difference")
        for arm in ARMS:
            row=group[arm]
            interval(row,n)
            replies=row["replies"]
            if (set(replies)!=set(REPLIES) or not 0<=row["bets"]<=n or
                    not 0<=row["checked"]<=n-row["bets"] or
                    sum(r["count"] for r in replies.values())!=row["bets"] or
                    sum(r["chips"] for r in replies.values())!=row["chips"] or
                    row["played"]-row["check"]!=row["chips"]):
                raise ValueError("Invalid button chip totals")
            for move in REPLIES:
                r=defense[band][arm][move]
                count=r["count"]
                pot,cost,paid=r["pot"],r["cost"],r["receipts"]
                if (not all(type(r[k]) is int for k in ("count","pot","receipts","cost","chips","wins","ties"))
                        or count!=replies[move]["count"] or not 0<=count<=n
                        or not 0<=r["wins"]<=count or not 0<=r["ties"]<=count-r["wins"]
                        or not 0<=paid<=pot<=40000*count or cost<count or 2*cost>pot
                        or r["bb100"]!=r["chips"]/n or abs(r["chips"])>40000*count):
                    raise ValueError("Invalid reply totals")
                if not count:
                    if any(r[k] is not None for k in ("required","actual","interval95")):
                        raise ValueError("Rate without replies")
                    continue
                interval(r,n)
                if (r["required"]!=cost/pot or r["actual"]!=paid/pot
                        or (band!="total" and (pot-2*cost>=2000*count)!=(band=="large"))
                        or (move=="fold" and r["chips"]!=cost-paid)
                        or (move=="call" and r["chips"]!=paid-cost)):
                    raise ValueError("Unexpected opponent price")
    for arm in ARMS:
        for key in ("bets","checked","chips","played","check"):
            if button["total"][arm][key]!=sum(button[b][arm][key] for b in BANDS[1:]):
                raise ValueError("Button pot bands disagree")
        for move in REPLIES:
            for key in ("count","pot","receipts","cost","chips","wins","ties"):
                if defense["total"][arm][move][key]!=sum(defense[b][arm][move][key] for b in BANDS[1:]):
                    raise ValueError("Reply pot bands disagree")


def table(label,button,defense,arm,band):
    n=button["button_hands"]
    row=button[band][arm]
    lines=[]
    for move in REPLIES:
        r=defense[band][arm][move]
        label_move={"fold":"Fold vs call","call":"Call vs fold","raise":"Raise vs call"}[move]
        columns=(f"""<td>{r['required']:.2%}<br><span>{r['actual']:.2%}</span></td>
            <td>{r['bb100']:+.2f}<br><span>{interval(r,n)}</span></td>""" if r["count"]
            else '<td colspan="2">No cases</td>')
        lines.append(f"""<tr><th scope="row">{label_move}<br><span>{r['count']:,} replies</span></th>
                      {columns}</tr>""")
    return f"""<section><h3>{escape(label)}</h3>
    <p>{n:,} button hands &middot; {row['bets']:,} bets &middot; {row['checked']:,} checks</p>
    <div class="button-gain"><small>Riverlab &middot; Bet vs check</small>
    <b>{row['bb100']:+.2f} BB/100</b><br>95% interval &middot; {interval(row,n)}</div>
    <table><caption>{escape(label)} &middot; First reply</caption>
    <thead><tr><th>Reply</th><th>Needed<br>Actual</th><th>BB/100<br>95% interval</th></tr></thead>
    <tbody>{''.join(lines)}</tbody></table></section>"""


def panel(root,audit,names):
    paths=[root/name/"report.json" for name in ("history_button01","history_defense01")]
    if not all(p.exists() for p in paths):
        return ""
    button,defense=[json.loads(p.read_text(encoding="utf8")) for p in paths]
    views=[]
    for mode,css in (("all","whole"),("retained","retained")):
        for key in names:
            validate(button[key][mode],defense[key][mode],audit[key][mode])
            if (mode=="retained" and not audit[key]["flagged_blocks"] and
                    any(d[key][mode]!=d[key]["all"] for d in (button,defense))):
                raise ValueError("Unexpected reply changes in identical samples")
        tables=[]
        for arm in ARMS:
            for band in BANDS:
                content=''.join(table(label,button[key][mode],defense[key][mode],arm,band)
                                for key,label in names.items())
                tables.append(f'<div class="cols results policy-{arm} tier-{band}">{content}</div>')
        views.append(f'<div class="button-view {css}">{"".join(tables)}</div>')
    return f"""<details id="button-study"><summary>Did betting after a river check earn more?</summary>
    <p>Riverlab acts last on the button. Compare each recorded bet with checking to end the hand.
    Pot size excludes that bet. Every rate uses all button hands in the selected blocks.</p>
    <input id="b-large" type="radio" name="button-policy" checked><label for="b-large">Large-pot policy</label>
    <input id="b-adaptive" type="radio" name="button-policy"><label for="b-adaptive">Adaptive policy</label><br>
    <input id="b-total" type="radio" name="button-size" checked><label for="b-total">All pots</label>
    <input id="b-big" type="radio" name="button-size"><label for="b-big">20 BB or more</label>
    <input id="b-small" type="radio" name="button-size"><label for="b-small">Below 20 BB</label>
    <p>The first figure shows Riverlab's gain. Each table shows the <b>opponent's</b> gain.
    Positive values favor the first move listed. Compare each row separately.</p>
    {''.join(views)}
    <p>Needed is the opponent's break-even share for calling. Actual shows the share after a hypothetical call.
    Both weight larger final pots more. Splits earn half.</p>
    <p>Raises include every later response. These comparisons use known results.
    Neither player knew the other's cards before acting. The intervals do not predict a new policy's win rate.</p></details>"""
