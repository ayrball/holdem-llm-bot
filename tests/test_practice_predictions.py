"""Optional model comparisons must never prevent a solver grade."""
import json

import pytest

import serve
from learning import drills


@pytest.fixture
def exercise(tmp_path, monkeypatch):
    monkeypatch.setattr(serve, "ROOT", tmp_path)
    models = tmp_path / "data/models"
    models.mkdir(parents=True)
    key = next(iter(drills._bank()))
    request = {"key": key, "index": 0}
    grade = serve.api("/api/grade", request)
    actions = drills.drill(key)["actions"]
    pred = {key: {"mix": grade["mix"], "actions": actions}}
    (models / "drill_predictions.json").write_text(json.dumps(pred))
    grade["lm_mix"] = grade["mix"]
    return models / "fold_predictions.json", request, grade


@pytest.mark.parametrize("bad", [b"{", b"[]", b"null", b"\xff", b"1"])
def test_unreadable_comparison(exercise, bad):
    path, request, expected = exercise
    path.write_bytes(bad)
    assert serve.api("/api/grade", request) == expected


@pytest.mark.parametrize("row", [
    None, [], {}, {"trace": .42}, {"trace": True, "acpc": .1},
    {"trace": float("nan"), "acpc": .1}, {"trace": 1.01, "acpc": .2},
    {"trace": .45, "acpc": -.03}, {"trace": .45, "acpc": "0.1"},
])
def test_invalid_fold_probabilities(exercise, row):
    path, request, expected = exercise
    path.write_text(json.dumps({request["key"]: row}))
    assert serve.api("/api/grade", request) == expected


def test_valid_extremes_and_independent_caches(exercise):
    path, request, expected = exercise
    row = {"trace": 0, "acpc": 1}
    path.write_text(json.dumps({request["key"]: dict(row, extra=float("nan"))}))
    expected["folds"] = row
    assert serve.api("/api/grade", request) == expected
    path.with_name("drill_predictions.json").write_text("[]")
    del expected["lm_mix"]
    assert serve.api("/api/grade", request) == expected
    json.dumps(expected, allow_nan=False)



def test_play_review_uses_public_mix_without_mutating_notes(monkeypatch):
    note = {"action": "fold", "reason": "The reference uses this action 0.0% of the time.",
            "mix": {"fold": .00001, "call": .99999}}
    hidden = {"action": "call", "reason": "Hidden hand.", "mix": {}}
    raw = {"review": [note, hidden]}
    monkeypatch.setattr(serve.TABLE, "play", lambda _: raw)
    result = serve.api("/api/play", {})
    assert "<0.1%" in result["review"][0]["reason"]
    assert result["review"][1] == hidden
    assert "0.0%" in raw["review"][0]["reason"]
    assert serve.api("/api/play", {}) == result



@pytest.mark.parametrize("changes", [
    {"evs": [0]}, {"evs": [0, float("inf")]}, {"evs": [None, 50]},
    {"mix": [.3, .5]}, {"mix": [-.2, 1.2]}, {"mix": [float("nan"), 0]},
    {"mix": [True, False]}, {"mix": None}, {"actions": ["Fold", "Fold"]},
])
def test_reject_invalid_solver_results(monkeypatch, changes):
    row = dict(actions=["Fold", "Call"], mix=[.3,.7], evs=[0,100])
    row.update(changes)
    monkeypatch.setattr(drills, "_lookup", lambda _: row)
    with pytest.raises(ValueError, match="Inconsistent solver result"):
        drills.grade("sample", 0)



def test_stale_practice_question(monkeypatch):
    key = next(iter(drills._FALLBACK))
    bank = {key: dict(drills._FALLBACK[key])}
    monkeypatch.setattr(drills, "_bank", lambda: bank)
    question = drills.drill(key)
    original = {"key": key, "index": 0}
    request = dict(original, question=question)
    assert serve.api("/api/grade", request) == serve.api("/api/grade", original)
    for field, value in (("actions", question["actions"][::-1]), ("history", []),
                         ("seat", 1-question["seat"]), ("pot", question["pot"]+1),
                         ("board", ["2h", "3d", "4c"])):
        bank[key] = dict(drills._FALLBACK[key], **{field: value})
        with pytest.raises(ValueError, match="This drill changed"):
            serve.api("/api/grade", request)
    for invalid in (None, [], False, {}):
        with pytest.raises(ValueError):
            serve.api("/api/grade", dict(original, question=invalid))


def test_question_fits_local_request_limit():
    for key in drills.practice_keys():
        payload = {"key": key, "index": 0, "question": drills.drill(key)}
        assert len(json.dumps(payload).encode()) <= 2048
