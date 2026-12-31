"""Render the first large wager comparison without replaying the matches."""
from html import escape
import json
from math import isfinite

from eval.history_payment_view import breakdown, check_breakdown
from eval.history_second_price_view import next_panel, validate_next

STREETS = ("flop", "turn", "river")
FIELDS = ("net", "baseline", "change")
ARMS = ("large", "adaptive")


def bounds(value, hands):
    span = value["interval95"]
    if (type(value["chips"]) is not int or type(value["bb100"]) not in (float,int) or value["bb100"] != value["chips"]/hands
            or not isinstance(span, list) or len(span) != 2
            or not all(type(x) in (int,float) and isfinite(x) for x in span) or span[0] > span[1]):
        raise ValueError("Invalid first price estimate")
    return f"{span[0]:+.2f} to {span[1]:+.2f}"


def validate(data, reference):
    n = data["hands"]
    delta = data["all"]["delta"]["net"]
    if (type(n) is not int or n <= 0 or n != reference["paired_hands"] or
            delta["bb100"] != reference["bb100"] or delta["interval95"] != reference["interval95"]):
        raise ValueError("Incorrect first price sample")
    for group in (*STREETS,"faced","none","all"):
        rows = data[group]
        for arm in (*ARMS,"delta"):
            r = rows[arm]
            for field in FIELDS:
                bounds(r[field],n)
            if r["baseline"]["chips"] + r["change"]["chips"] != r["net"]["chips"]:
                raise ValueError("Inconsistent first price result")
            if arm == "delta":
                for field in FIELDS:
                    if rows["large"][field]["chips"]-rows["adaptive"][field]["chips"] != r[field]["chips"]:
                        raise ValueError("Incorrect paired contribution")
                continue
            if any(type(r[k]) is not int or not 0 <= r[k] <= n for k in ("hands","fold","call","raise")):
                raise ValueError("Invalid price counts")
            actions = r["fold"]+r["call"]+r["raise"]
            expected = data["faced"][arm]["hands"] if group=="all" else 0 if group=="none" else r["hands"]
            if (actions != expected or r["call_change"]+r["raise_change"] != r["change"]["chips"]
                    or abs(r["net"]["chips"]) > 20000*r["hands"]
                    or (group in (*STREETS,"faced") and r["baseline"]["chips"] > -100*r["hands"])):
                raise ValueError("Invalid first wager totals")
    for arm in ARMS:
        if data["all"][arm]["hands"] != n or data["none"][arm]["change"]["chips"] != 0:
            raise ValueError("Wrong number of first wagers")
        for key in ("hands","fold","call","raise","call_change","raise_change",*FIELDS):
            def amount(group):
                value = data[group][arm][key]
                return value["chips"] if key in FIELDS else value
            subtotal = sum(amount(s) for s in STREETS)
            if subtotal != amount("faced") or subtotal+amount("none") != amount("all"):
                raise ValueError("Price groups do not reconcile")


def table(label,data,arm,payments=None,second=None):
    n = data["hands"]
    total = data["faced"][arm]
    delta = data["faced"]["delta"]["change"]
    rows = []
    for group in (*STREETS, "faced"):
        item = data[group][arm]
        title = "All" if group=="faced" else group.title()
        rows.append(f"""<tr><th scope="row">{title}<br><span>{item["hands"]:,}</span></th>
          <td>{item["net"]["bb100"]:+.2f}<br><span>{item["baseline"]["bb100"]:+.2f}</span></td>
          <td>{item["change"]["bb100"]:+.2f}<br><span>{bounds(item["change"],n)}</span></td></tr>""")
    return f"""<section><h3>{escape(label)}</h3>
      <p>{n:,} hands &middot; {total["hands"]:,} first wagers</p>
      <p>{total["fold"]:,} folds &middot; {total["call"]:,} calls &middot; {total["raise"]:,} raises</p>
      <table><thead><tr><th>Street<br>Hands</th><th>Played<br>Folded</th>
      <th>Difference<br>95% interval</th></tr></thead><tbody>{"".join(rows)}</tbody></table>
      <p>Hands outside this group contributed {data["none"][arm]["net"]["bb100"]:+.2f} BB/100.
      The match result was {data["all"][arm]["net"]["bb100"]:+.2f} BB/100.</p>
      <div class="button-gain"><small>Difference vs folding<br>Large-pot minus adaptive</small>
      <b>{delta["bb100"]:+.2f} BB/100</b><br>95% interval &middot; {bounds(delta,n)}</div>
      {breakdown(payments,arm)}{next_panel(second,arm,bounds)}</section>"""


def panel(root,audit,names):
    path = root/"history_first_price01"/"report.json"
    if not path.exists():
        return ""
    report = json.loads(path.read_text(encoding="utf8"))
    extra = root/"history_payments01"/"report.json"
    payments = json.loads(extra.read_text(encoding="utf8")) if extra.exists() else None
    next_path = root/"history_second_price01"/"report.json"
    second = json.loads(next_path.read_text(encoding="utf8")) if next_path.exists() else None
    views = []
    for mode, css in (("all","whole"),("retained","retained")):
        for key in names:
            data = report[key][mode]
            validate(data,audit[key][mode])
            if second is not None:
                validate_next(second[key][mode],data,bounds)
                if mode=="retained" and not audit[key]["flagged_blocks"] and second[key][mode]!=second[key]["all"]:
                    raise ValueError("Identical hands have different second wager results")
            if payments is not None:
                check_breakdown(payments[key][mode],data,bounds)
                if mode=="retained" and not audit[key]["flagged_blocks"] and payments[key][mode]!=payments[key]["all"]:
                    raise ValueError("Identical hands have different costs")
            if mode=="retained" and not audit[key]["flagged_blocks"] and data!=report[key]["all"]:
                raise ValueError("Identical hands have different prices")
            if mode=="all":
                for arm in ARMS:
                    if data["all"][arm]["net"]["chips"] != sum(v["net"] for v in audit[key]["streets"][arm].values()):
                        raise ValueError("Match and price totals differ")
        for arm in ARMS:
            content = "".join(table(label,report[key][mode],arm,
                                    payments[key][mode] if payments is not None else None,
                                    second[key][mode] if second is not None else None)
                              for key,label in names.items())
            views.append(f'<div class="cols results {css} fp-{arm}">{content}</div>')
    return f"""<details id="first-price"><summary>What if Riverlab folded at the first large wager?</summary>
      <p>Start on the flop. Count the first wager Riverlab faced where calling would make a pot of at least 20 BB.
      Each hand counts once. Compare the recorded result with folding immediately.</p>
      <input id="fp-large" type="radio" name="first-price" checked><label for="fp-large">Large-pot policy</label>
      <input id="fp-adaptive" type="radio" name="first-price"><label for="fp-adaptive">Adaptive policy</label>
      <p>All figures use BB per 100 hands across the full selected sample. A positive difference means
      Riverlab recovered more than it would have by folding. The result includes later bets and cards.</p>
      {"".join(views)}
      <p>Each policy can face different wagers on the same deals. These figures cannot grade individual calls.</p>
      </details>"""

