import pytest

from sources.build import assign, features, fit
from sources.fetch import LOCK
from sources.importer import identity, record, replay, verify, split_for


def spot(**changes):
    row = record("trace", 1, "7s8s", "5c6c9d", "SB", "call", pot=500,
                 legal=["fold", "call"])
    row.update(changes)
    return row


def test_claims():
    result = verify("With Seven of Spade and Eight of Spade on Five of Club, "
                    "Six of Club, Nine of Diamond you have a flush. EV 10 chips",
                    "7s8s", "5c6c9d", "Your EV: 11 chips")
    assert result["made"] == "straight"
    assert result["checks"] == dict(hole=True, board=True, category0=False, EV0=False)
    assert result["status"] == "conflict"
    assert verify("You have a flush draw", "7s8s", "5c6c9d")["status"] == "unchecked"


def test_identity():
    a = spot()
    b = spot(hole="8h7h", board="9d6c5c", action="fold")
    assert identity(a) == identity(b)
    assert identity(a) != identity(spot(hole="7c8s"))
    assert features(a) == features(spot(action="fold", facts={"made": "flush"}))
    with pytest.raises(ValueError):
        record("trace", 1, "7s8s", "7s6c9d", "SB", "call")


def test_gate():
    assert sum(m["bytes"] for m in LOCK.values()) < 3_000_000_000
    for src in ["hu", "ai", "bench", "unseen"]:
        assert assign(spot(source=src), set())[0] == "audit"
    assert assign(spot(), {spot()["group"]})[0] == "audit"
    assert assign(spot(facts={"status": "conflict"}), set())[0] == "audit"
    for split in ["test", "train", "validation"]:
        g = next(str(i) for i in range(500) if split_for(str(i)) == split)
        assert assign(spot(group=g), set())[0] == ("audit" if split == "test" else split)


def test_replay():
    hand = dict(variant="NT", starting_stacks=[20000]*2, blinds_or_straddles=[50, 100],
                antes=[0, 0], actions=["d dh p1 5sJs", "d dh p2 5d2h", "p2 cc", "p1 cc",
                                      "d db 9c6c9h", "p1 cc", "p2 cbr 150", "p1 f"])
    rows = list(replay(hand, "demo"))
    assert [r["pot"] for r in rows] == [200, 200, 350]
    assert rows[-1]["action"] == "fold"
    assert "5d2h" not in str(rows[-1])


def test_fit():
    examples = [[1, -1, 0], [1, 1, 1]] * 5
    weights, metrics = fit(examples, examples)
    assert weights[1] > 0
    assert metrics["model"]["brier"] < metrics["baseline"]["brier"]


def test_saved_artifacts():
    import json
    import math
    from collections import Counter
    from sources.build import ROOT, check_inputs

    if not (ROOT / "manifest.json").exists():
        pytest.skip("run sources.build for the local integration test")
    check_inputs()
    manifest = json.loads((ROOT / "manifest.json").read_text())
    model = json.loads((ROOT / "model.json").read_text())
    metrics = json.loads((ROOT / "metrics.json").read_text())
    seen, reserved = set(), set(manifest["reserved"])
    counts, hits, errors = Counter(), Counter(), Counter()
    with (ROOT / "rows.jsonl").open(encoding="utf8") as stream:
        for line in stream:
            r = json.loads(line)
            assert r["id"] not in seen
            seen.add(r["id"])
            src, split = r["source"], r["split"]
            counts[src, split] += 1
            if src == "bench":
                assert r["group"] in reserved
            if split == "audit":
                continue
            assert src in {"trace", "acpc"}
            assert split in {"train", "validation"}
            assert split == split_for(r["group"])
            assert r["group"] not in reserved
            assert assign(r, reserved) == (split, r["reason"])
            if split == "validation":
                z = sum(x*w for x, w in zip(features(r), model["weights"][src], strict=True))
                y = r["action"] == "fold"
                hits[src] += (z >= 0) == y
                errors[src] += (1/(1+math.exp(-z))-y)**2
    assert len(seen) == sum(c["read"]-c.get("duplicate", 0) for c in manifest["counts"].values())
    for src in ("trace", "acpc"):
        m = metrics[src]
        assert counts[src, "train"] == m["train"]
        assert counts[src, "validation"] == m["validation"]
        assert hits[src]/m["validation"] == pytest.approx(m["model"]["accuracy"])
        assert errors[src]/m["validation"] == pytest.approx(m["model"]["brier"])
