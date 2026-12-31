"""Related questions must be answer-blind and independent of the original result."""
import json
from pathlib import Path

import pytest

from learning import drills
from serve import api

TARGET = dict(street=3, seat=1, pot=1600, call=400, strength="One pair")


def question(target):
    return api("/api/drill", {"related": target})


@pytest.mark.parametrize("bad", [None, [], {}, dict(TARGET, action="call"), dict(TARGET, seat=True),
    dict(TARGET, profit=-1000), dict(TARGET, street=0), dict(TARGET, street=2.0),
    dict(TARGET, call=-1), dict(TARGET, call=1600), dict(TARGET, seat=2),
    dict(TARGET, pot=39900), dict(TARGET, strength="pair"), dict(TARGET, strength=[])])
def test_reject_other_fields_and_bad_prices(bad):
    with pytest.raises(ValueError, match="Invalid review decision"):
        question(bad)


def test_minimal_installation(monkeypatch):
    monkeypatch.setattr(drills, "_bank", lambda: drills._FALLBACK)
    assert drills.related_choices() == ["1:free", "2:facing", "3:facing"]
    assert question(TARGET)["pool"] == 1
    with pytest.raises(ValueError, match="No related"):
        question(dict(TARGET, call=0))


def test_nearest_public_position(monkeypatch):
    bank = {}
    monkeypatch.setattr(drills, "_bank", lambda: bank)

    def add(key, total=2000, cost=400, seat=1, pair=True):
        stacks = [20000-total/2]*2
        stacks[seat] += cost
        row = next(iter(drills._FALLBACK.values()))
        bank[key] = dict({k: row[k] for k in drills.PUBLIC}, key=key, street=3,
                         board=["9c","7c","5d","2d","4d"], hole=["7h","Kh"] if pair else ["Ac","Qd"],
                         stacks=stacks, seat=seat, pot=total-cost, actions=["Fold","Call"])
        assert question(TARGET)["key"] == key

    add("small", total=1999)
    add("large", pair=False)
    add("same category", seat=0)
    add("same seat", cost=200)
    add("same price", total=3000, cost=600)
    add("same size")
    add("first by key")
    result = question(TARGET)
    for row in bank.values():
        row.update(mix=[.99, .01], evs=[0, -800])
    assert result == question(TARGET)
    assert set(result) == set(drills.PUBLIC) | {"choices","pool","alternatives"}
    assert [q["key"] for q in result["alternatives"]] == ["same size"]
    assert all(set(q) == set(drills.PUBLIC) for q in result["alternatives"])


@pytest.mark.parametrize("name", ["pots", "checkbacks"])
def test_recorded_decisions_match_public_drills(name):
    path = Path(__file__).resolve().parents[1]/"web"/(name+".json")
    for source in json.loads(path.read_text(encoding="utf8"))["items"]:
        target = dict(street=3, seat=source["seat"], pot=source["pot"],
                      call=source["call"], strength=source["ours"])
        if "3:free" not in drills.related_choices() and not target["call"]:
            with pytest.raises(ValueError, match="No related"):
                question(target)
            continue
        q = question(target)
        assert q["street"] == 3 and ("Call" in q["actions"]) == bool(target["call"])
        large = target["pot"] + target["call"] >= 2000
        n_large = q["choices"]["minimum"].get("20", 0)
        same_group_available = n_large > 0 if large else n_large < q["pool"]
        if same_group_available:
            assert (40000-2*min(q["stacks"]) >= 2000) == large
        assert sum(q["choices"]["strength"].values()) == q["pool"]
        assert q == question(target)
        assert q["key"] not in {a["key"] for a in q["alternatives"]}
        for alt in q["alternatives"]:
            assert set(alt) == set(drills.PUBLIC)
            assert alt["street"] == q["street"] and ("Call" in alt["actions"]) == bool(target["call"])

