"""Validate and display archived extra payments beside the first-wager comparison."""

ARMS = ("adaptive","large")
VALUES = ("gain","loss","price","extra","later","change")
COUNTS = ("hands","losses","paid_later")


def check_breakdown(data, ref, bounds):
    n = ref["hands"]
    if type(data["hands"]) is not int or data["hands"] != n:
        raise ValueError("Payment sample changed")
    for key in ("call","raise","both"):
        for arm in (*ARMS,"delta"):
            item = data[key][arm]
            anchor = ref["faced"][arm]
            for field in VALUES:
                bounds(item[field],n)
            chips = {field:item[field]["chips"] for field in VALUES}
            if arm == "delta":
                for field in VALUES:
                    if data[key]["large"][field]["chips"]-data[key]["adaptive"][field]["chips"] != chips[field]:
                        raise ValueError("Payment difference changed")
            else:
                expected = anchor[key] if key != "both" else anchor["call"]+anchor["raise"]
                if (any(type(item[c]) is not int for c in COUNTS) or item["hands"] != expected
                        or not 0 <= item["paid_later"] <= item["losses"] <= expected
                        or min(chips[k] for k in VALUES[:-1]) < 0
                        or chips["loss"] > 20000*item["losses"]
                        or chips["price"] < item["losses"] or chips["later"] < item["paid_later"]
                        or bool(chips["later"]) != bool(item["paid_later"])
                        or (key=="call" and chips["extra"]) or (key=="raise" and chips["extra"] < item["losses"])
                        or (key!="both" and chips["change"] != anchor[key+"_change"])):
                    raise ValueError("Invalid payment counts or costs")
            if (chips["price"]+chips["extra"]+chips["later"] != chips["loss"]
                    or chips["gain"]-chips["loss"] != chips["change"]):
                raise ValueError("Payment totals changed")
            if key=="both":
                if item["change"] != anchor["change"]:
                    raise ValueError("Payment interval changed")
                for field in VALUES:
                    if sum(data[g][arm][field]["chips"] for g in ("call","raise")) != chips[field]:
                        raise ValueError("Payment groups changed")
                if arm!="delta" and any(sum(data[g][arm][k] for g in ("call","raise"))!=item[k] for k in COUNTS):
                    raise ValueError("Payment groups changed")


def breakdown(data, arm):
    if data is None:
        return ""
    item = data["both"][arm]
    parts = (("price","First call price"), ("extra","Raise above the price"), ("later","Paid later"))
    total = item["loss"]["chips"]
    def share(field):
        return 100*item[field]["chips"]/total if total else 0
    bar = "".join(f'<i class="{k}" style="width:{share(k):.5f}%"></i>' for k,_ in parts)
    legend = "".join(f"""<div class="counts"><div><i class="{k}"></i>{label}</div>
        <b>{item[k]['bb100']:.2f} ({share(k):.1f}%)</b></div>""" for k,label in parts)
    cost = f"""<div class="cost-bar" aria-hidden="true">{bar}</div>{legend}""" if total else ""
    groups = "".join(f"""<div class="counts"><div>First {key} ({data[key][arm]['hands']:,})</div>
         <b>{data[key][arm]['change']['bb100']:+.2f}</b></div>""" for key in ("call","raise"))
    return f"""<details class="payment-costs"><summary>Where losses grew</summary>
        <p>Riverlab paid again in {item["paid_later"]:,} of {item["losses"]:,} losing continuations.
        The costs exclude earlier payments. A later payment can occur on the same street.</p>
        {cost}
        <p>Gains over folding were <b>{item["gain"]["bb100"]:.2f}</b>.
        Extra losses were <b>{item["loss"]["bb100"]:.2f}</b> BB/100.</p>
        <p>Net change against folding by first reply, including later moves and cards</p>
        {groups}
        <p>Each group uses the full match denominator. The groups contain different hands.</p></details>"""
