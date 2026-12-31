"""Check the alternative final river action on the same historical showdown cards."""
from collections import Counter
from eval.hunl_progress import settle
from eval.loss_audit import decisions


def closing_choice(row):
    """Return the payoff difference of the observed move minus the alternative."""
    actions = row["actions"]
    if not actions.endswith(("/call", "/fold")):
        return None
    d = decisions(actions)[-1]
    if d["street"] != 3 or d["actor"] != row["seat"]:
        return None
    if d["call"] <= 0 or d["prior"]+d["call"] > 20_000:
        raise ValueError("Invalid river price")
    prefix = actions.rsplit("/",1)[0]+"/"
    pay = {k:settle(row["deal"], row["seat"], prefix+k) for k in ("call","fold")}
    observed = d["kind"]
    if (pay[observed] != row["chips"] or pay["fold"] != -d["prior"]
            or abs(pay["call"]) not in (0,d["prior"]+d["call"])):
        raise ValueError("Incorrect river settlement")
    gain = pay["call"] - pay["fold"]
    return observed, gain if observed == "call" else -gain


def river_block(rows):
    total = Counter()
    for row in rows:
        choice = closing_choice(row)
        if choice:
            key, gain = choice
            total.update({key:1, key+"_gain":gain})
    return total


def river_summary(blocks, interval):
    if not blocks:
        raise ValueError("Missing complete blocks")
    result = {}
    for key in ("call", "fold"):
        rates = [block[key+"_gain"]/200 for block in blocks]
        n = sum(b[key] for b in blocks)
        chips = sum(b[key+"_gain"] for b in blocks)
        result[key] = dict(decisions=n, chips=chips, bb100=chips/(200*len(blocks)), interval95=interval(rates))
    return result

