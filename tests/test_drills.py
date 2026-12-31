import gzip
import json
from collections import defaultdict

import pytest

from learning import drills


def test_missing_bank(monkeypatch, tmp_path):
    monkeypatch.setattr(drills, "BANK", tmp_path / "missing.json")
    assert drills.count() == 3
    prompt = drills.drill()
    key = prompt["key"]
    assert set(prompt) == {"key", "seat", "street", "board", "hole", "actions",
                           "stacks", "pot", "history", "pot_type"}
    assert drills.drill(key) == prompt
    prompt["actions"].clear()
    assert drills.drill(key)["actions"]
    pair = drills.grade("srp200_lab-9c7c5d-2-7h6h", 2)
    assert "one pair" in pair["reason"]
    assert pair["best"] == 0
    assert pair["gap_bb"] == pytest.approx((355.37946 - 336.037) / 100)
    pair["mix"].clear()
    assert drills.grade("srp200_lab-9c7c5d-2-7h6h", 0)["mix"]


@pytest.mark.parametrize("bad", [-1, 99, True, None, 1.0, "1", []])
def test_bad_input(bad):
    with pytest.raises(ValueError):
        drills.grade(drills.drill()["key"], bad)
    with pytest.raises(ValueError):
        drills.grade(bad, 0)
    with pytest.raises(ValueError):
        drills.drill("unknown")


def test_train_only():
    for path in ("validation/x.gz", "test/x.gz", "train/../test/x.gz"):
        with pytest.raises(ValueError, match="train"):
            list(drills._sample({"file": path, "split": "train"}, 0, None))


@pytest.mark.skipif(not drills.BANK.exists(), reason="No local practice bank")
def test_bank():
    bank = drills._bank()
    assert len(bank) == drills.count() >= 100
    assert {r["pot_type"] for r in bank.values()} == {"3bp200_lab", "srp200_lab"}
    assert {(r["seat"], r["street"]) for r in bank.values()} == {
        (seat, street) for seat in range(2) for street in range(1, 4)}
    assert len({tuple(r["board"][:3]) for r in bank.values()}) >= 10
    assert any(max(r["mix"]) < .8 for r in bank.values())
    kinds = set()
    for key, row in bank.items():
        prompt = drills.drill(key)
        assert prompt["key"] == key
        assert row["source_file"].startswith("train/")
        assert len(set(row["hole"] + row["board"])) == row["street"] + 4
        assert sum(row["stacks"]) + row["pot"] == pytest.approx(40000)
        assert len(row["actions"]) == len(row["mix"]) == len(row["evs"])
        assert sum(row["mix"]) == pytest.approx(1, abs=1e-5)
        for i, ev in enumerate(row["evs"]):
            result = drills.grade(key, i)
            assert result["evs"] == row["evs"]
            assert result["mix"] == row["mix"]
            assert result["gap_bb"] == pytest.approx((max(row["evs"]) - ev) / 100)
            assert row["evs"][result["best"]] == max(row["evs"])
            kinds.add(row["actions"][result["best"]].split()[0])
    assert kinds == {"Check", "Bet", "Call", "Fold", "Raise"}


@pytest.mark.skipif(not (drills.DATA / "clean/train/manifest.jsonl").exists(),
                    reason="No local train archive")
def test_saved_solver_values():
    grouped = defaultdict(dict)
    for row in list(drills._bank().values()) + list(drills._FALLBACK.values()):
        grouped[row["source_file"]][row["source_line"], "".join(row["hole"])] = row
    for filename, pending in grouped.items():
        assert filename.startswith("train/")
        with gzip.open(drills.DATA / "clean" / filename) as stream:
            for line in stream:
                # Clean exports put the original solver line number after the hands.
                number = int(line.rsplit(b'"source_line":', 1)[1].split(b"}")[0])
                if not any(n == number for n, _ in pending):
                    continue
                node = json.loads(line)
                for hand in node["hands"]:
                    row = pending.pop((number, hand["combo"]), None)
                    if row:
                        assert row["actions"] == [a["label"] for a in node["actions"]]
                        assert row["mix"] == hand["strategy"]
                        assert row["evs"] == hand["evs"]
                        assert row["board"] == node["board"]
                        assert row["seat"] == node["player"]
                if not pending:
                    break
        assert not pending
