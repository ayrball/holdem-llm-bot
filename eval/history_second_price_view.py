"""Validate archived second wagers before displaying the same matched sample."""


def validate_next(data,reference,bounds):
    n=reference["hands"]
    if type(data["hands"]) is not int or data["hands"]!=n:
        raise ValueError("Different second wager sample")
    fields=("net","first","between","fold_here","second")
    counts=("hands","fold","call","raise")
    for group in ("once","same","later","twice"):
        for arm in ("adaptive","large","delta"):
            item=data[group][arm]
            keys=fields[:2] if group=="once" else fields
            for k in keys:
                bounds(item[k],n)
            chips={k:item[k]["chips"] for k in keys}
            if arm=="delta":
                if any(chips[k]!=data[group]["large"][k]["chips"]-data[group]["adaptive"][k]["chips"]
                       for k in keys):
                    raise ValueError("Wrong second wager difference")
            else:
                if any(type(item[k]) is not int or not 0<=item[k]<=n
                       for k in (counts[:1] if group=="once" else counts)):
                    raise ValueError("Wrong second wager counts")
                if abs(chips["net"])>20000*item["hands"]:
                    raise ValueError("Invalid net chips")
                if group!="once" and (sum(item[k] for k in counts[1:])!=item["hands"]
                        or not item["hands"]<=chips["between"]<=-chips["fold_here"]<=20000*item["hands"]):
                    raise ValueError("Invalid second wager totals")
            if group!="once" and (chips["net"]!=chips["fold_here"]+chips["second"]
                    or chips["first"]+chips["between"]!=chips["second"]):
                raise ValueError("Inconsistent second wager costs")
    for arm in ("adaptive","large","delta"):
        twice,once=data["twice"][arm],data["once"][arm]
        first=reference["faced"][arm]
        if arm!="delta" and (twice["hands"]+once["hands"]!=first["hands"]
                or twice["hands"]>first["call"]+first["raise"]
                or any(twice[k]!=data["same"][arm][k]+data["later"][arm][k] for k in counts)):
            raise ValueError("Wrong hand counts")
        if any(twice[k]["chips"]!=data["same"][arm][k]["chips"]+data["later"][arm][k]["chips"] for k in fields):
            raise ValueError("Second wager street totals changed")
        if any(twice[k]["chips"]+once[k]["chips"]!=first[ref]["chips"]
               for k,ref in (("net","net"),("first","change"))):
            raise ValueError("First wager amounts changed")


def next_panel(data,arm,bounds):
    if data is None:
        return ""
    n=data["hands"]
    row=data["twice"][arm]
    delta=data["twice"]["delta"]["second"]
    lines=[]
    for group,label in (("same","Same street"),("later","Later street")):
        part=data[group][arm]
        lines.append(f"""<div class="counts"><div>{label} ({part["hands"]:,})</div>
            <b>{part["second"]["bb100"]:+.2f}</b></div>""")
    return f"""<details class="next-cost"><summary>Facing another wager</summary>
      <p>{row["hands"]:,} second decisions. Count the next wager Riverlab faced after the first large price.</p>
      <p>Fold {row["fold"]:,} &middot; Call {row["call"]:,} &middot; Raise {row["raise"]:,}</p>
      <div class="counts">Actual results <b>{row["net"]["bb100"]:+.2f}</b></div>
      <div class="counts">Fold second <b>{row["fold_here"]["bb100"]:+.2f}</b></div>
      <p>Difference from folding at the second wager, in BB per 100 match hands</p>
      {"".join(lines)}
      <div class="counts"><strong>Combined</strong><b>{row["second"]["bb100"]:+.2f}</b></div>
      <p>95% interval &middot; {bounds(row["second"],n)}</p>
      <div class="button-gain"><small>Difference vs folding second<br>Large-pot minus adaptive</small>
      <b>{delta["bb100"]:+.2f} BB/100</b><br>95% interval &middot; {bounds(delta,n)}</div>
      <p>Both comparisons can include the same hands. Do not add this difference to the first wager result.</p></details>"""
