"""Verify the shipped river exercises without private or frozen match archives."""
import json
from pathlib import Path

from eval.hunl_progress import settle
from oracle.clean_data import flop_class, split_for
from scripts.checkback_library import exercise
from scripts.pot_library import question

WEB = Path(__file__).resolve().parents[1] / "web"


def verify_item(item, *, betting):
    """Regenerate every field, including the full PHH and the unplayed outcome."""
    key, seat = item["key"], item["seat"]
    seed, index = map(int, key.split(":"))
    if key != f"{seed}:{index}" or type(seat) is not int or seat not in (0, 1):
        raise ValueError("Invalid deal or seat")
    if item["opponent"] not in ("cfr", "wiz"):
        raise ValueError("Invalid opponent")
    if not betting and seed not in range(2930000000, 2930000500):
        raise ValueError("Expected a historical evaluation deal")
    ending = item["finish"] if betting else [item["move"]]
    actions = "/".join([token for _, _, token in item["line"]] + ending)
    row = dict(deal=key, seat=seat, actions=actions, chips=settle(key, seat, actions))
    rebuilt = exercise(row) if betting else question(row, item["opponent"])
    if not rebuilt:
        raise ValueError("Wrong river decision")
    group = flop_class("".join(rebuilt["board"][:3]))
    if split_for(group) != ("train" if betting else "validation"):
        raise ValueError("Incorrect flop partition")
    # JSON arrays may originate from tuples. Keep number types and PHH contents exact.
    if json.dumps(rebuilt, sort_keys=True) != json.dumps(item, sort_keys=True):
        raise ValueError("Exercise differs from replay")
    return group


def verify_bank(data, *, betting):
    size, unique = (125, 125) if betting else (64, 60)
    if data["version"] != 1 or len(data["items"]) != size or (not betting and data["arm"] != "large"):
        raise ValueError("Unexpected river library")
    seen, deals, groups = set(), set(), set()
    for i, item in enumerate(data["items"]):
        try:
            identity = item["key"], item["opponent"], item["seat"]
            if identity in seen:
                raise ValueError("Duplicate exercise export")
            seen.add(identity)
            deals.add(item["key"])
            groups.add(verify_item(item, betting=betting))
        except (KeyError, ValueError, TypeError, IndexError, AssertionError) as error:
            raise ValueError(f"Exercise {i+1}: {error}") from error
    if len(deals) != unique:
        raise ValueError("Unexpected number of distinct river deals")
    return groups


def audit(folder=WEB):
    def load(name):
        return json.loads((folder/name).read_text(encoding="utf8"))
    calls = verify_bank(load("pots.json"), betting=False)
    bets = verify_bank(load("checkbacks.json"), betting=True)
    if calls & bets:
        raise ValueError("Training and evaluation flop classes overlap")
    print(f"189 exports verified. Disjoint flop classes: {len(calls)} historical, {len(bets)} training.")


if __name__ == "__main__":
    audit()
