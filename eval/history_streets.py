"""Trace matched chips to the street where both players committed them."""
from collections import Counter

from eval.loss_audit import decisions


STREETS = ("Preflop", "Flop", "Turn", "River")


def matched(row):
    return _matched(row, decisions(row["actions"]))


def _matched(row, trace):
    last = trace[-1]
    folded = last["kind"] == "fold"
    if not folded and (last["kind"] not in ("check", "call") or
                       (last["street"] < 3 and last["prior"]+last["call"] != 20000)):
        raise ValueError("Missing final action")
    final = last["prior"] if folded else last["prior"]+last["call"]
    if not 0 < final <= 20_000 or (row["chips"] and abs(row["chips"]) != final):
        raise ValueError("Incorrect matched amount")
    if folded and row["chips"] != (-final if row["seat"]==last["actor"] else final):
        raise ValueError("Incorrect fold payout")
    amounts = [0]*4
    start, street = 0, 0
    for decision in trace:
        if decision["street"] != street:
            if decision["street"] != street+1 or decision["prior"] < start:
                raise ValueError("Unexpected street transition")
            amounts[street] = decision["prior"]-start
            start, street = decision["prior"], street+1
    amounts[street] = final-start
    if min(amounts)<0 or sum(amounts) != final:
        raise ValueError("Inconsistent matched investments")
    return amounts, folded


RIVER_ENDS = ("Riverlab called", "Rival called", "Riverlab folded", "Rival folded")


class StreetLedger:
    def __init__(self):
        self.ends = {key: Counter() for key in RIVER_ENDS}
        self.totals = {label: Counter() for label in STREETS}

    def update(self, rows):
        for row in rows:
            trace = decisions(row["actions"])
            amounts, folded = _matched(row, trace)
            sign = (row["chips"]>0)-(row["chips"]<0)
            last = trace[-1]
            if last["street"] == 3 and last["kind"] in ("fold","call"):
                who = "Riverlab" if last["actor"] == row["seat"] else "Rival"
                key = who + (" folded" if folded else " called")
                self.ends[key].update(decisions=1, funded=int(amounts[3]>0),
                                      net=sign*amounts[3], whole=row["chips"])
            elif amounts[3]:
                raise ValueError("River chips without a closing wager")
            for label, amount in zip(STREETS, amounts, strict=True):
                if amount:
                    self.totals[label].update(hands=1, matched=amount, net=sign*amount,
                                              showdown=0 if folded else sign*amount)

    def river_endings(self, observed):
        river = self.totals["River"]
        if (sum(v["net"] for v in self.ends.values()) != river["net"]
                or sum(v["funded"] for v in self.ends.values()) != river["hands"]
                or sum(self.ends[k]["net"] for k in RIVER_ENDS[:2]) != river["showdown"]
                or self.ends["Riverlab called"]["decisions"] != observed["call"]["decisions"]
                or self.ends["Riverlab folded"]["decisions"] != observed["fold"]["decisions"]):
            raise ValueError("Closing wager contributions disagree")
        return {label: {field:v[field] for field in ("decisions","funded","net","whole")}
                for label,v in self.ends.items()}

    def summary(self, hands, net, showdown):
        total = sum((v["net"] for v in self.totals.values()))
        if (self.totals["Preflop"]["hands"] != hands or net != total or
                sum(v["showdown"] for v in self.totals.values()) != showdown):
            raise ValueError("Street contributions disagree with the match")
        return {label: {field: v[field] for field in ("hands","matched","net","showdown")}
                for label, v in self.totals.items()}

