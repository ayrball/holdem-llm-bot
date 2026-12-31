"""Reconcile each contribution to the observed return over all hands."""
from collections import Counter

# Size refers to the final net transfer. A split pot counts as zero, regardless of size.
BANDS = ("under 10", "10 to <50", "50 to <200", "200")
SEATS = ("Big blind", "Button")
ENDINGS = ("Fold", "Showdown")
GROUPS = {"amount": BANDS, "seat": SEATS, "ending": ENDINGS}


def band(chips):
    if type(chips) is not int or abs(chips) > 20_000:
        raise ValueError("Invalid 200 BB hand result")
    return BANDS[sum(abs(chips) >= cutoff for cutoff in (1000, 5000, 20000))]


class Returns:
    def __init__(self):
        self.groups = {key: {label: Counter() for label in labels}
                       for key, labels in GROUPS.items()}

    def update(self, rows):
        for row in rows:
            chips = row["chips"]
            if row["seat"] not in (0, 1):
                raise ValueError("Invalid seat")
            groups = {"amount": band(chips), "seat": SEATS[row["seat"]],
                      "ending": "Fold" if row["actions"].split("/")[-1] == "fold" else "Showdown"}
            for key, label in groups.items():
                self.groups[key][label].update(hands=1, won=max(chips, 0), lost=max(-chips, 0),
                                               wins=int(chips>0), losses=int(chips<0))

    def summary(self, expected_hands, expected_chips, expected_wins):
        result = {}
        for key, groups in self.groups.items():
            totals = sum(groups.values(), Counter())
            if (totals["hands"] != expected_hands or totals["wins"] != expected_wins
                    or totals["won"]-totals["lost"] != expected_chips or not expected_hands):
                raise ValueError("Returns do not match the frozen comparison")
            result[key] = {label: dict(hands=v["hands"], won=v["won"], lost=v["lost"],
                                       wins=v["wins"], losses=v["losses"],
                                       contribution=(v["won"]-v["lost"])/expected_hands)
                           for label, v in groups.items()}
        return result

