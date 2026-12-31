"""Check calibration against small distributions with known answers."""
from copy import deepcopy

import numpy as np
import pytest

from eval import calibration as cal
from serve import api, practice_estimate
from learning import drills


def test_soft_labels_and_boundaries():
    p = np.array([0., .01, .05, .99, 1.])
    y = np.array([0., .02, .05, .90, .99])
    report = cal.frequencies(p, y)
    assert [b["count"] for b in report["bins"]] == [1, 1, 1, 2]
    assert report["ece"] == pytest.approx(.11 / 5)
    assert report["rare_solver"] == dict(count=1, model=.01, solver=.02)
    assert report["zero_solver"]["count"] == 1
    assert report["low_prediction"]["count"] == 2


def test_calibration_does_not_mask_decision_error():
    # Identical average frequencies can hide opposite errors on two hands.
    names = np.array([["fold", "call", ""]] * 2)
    p = np.array([[.5, .5, 0.]] * 2)
    y = np.array([[0., 1., 0.], [1., 0., 0.]])
    result = cal.measure(p, y, 1-y, names, ["g", "g"])
    assert result["flop_groups"] == 1
    assert result["options"]["count"] == 4
    assert result["options"]["ece"] == 0
    assert result["mean_tv"] == .5
    assert result["model_gap_pot"] == .5
    assert result["solver_gap_pot"] == 0
    assert result["actions"]["fold"]["count"] == 2
    assert cal.measure([], [], [], [], []) is None


@pytest.mark.parametrize("mix", [[.4, .5, .1], [0, .4, 0], [1.1, -.1, 0], [np.nan, 0, 0]])
def test_invalid_distributions(mix):
    with pytest.raises(ValueError, match="distribution"):
        cal.measure(np.array([mix]), np.array([[.5, .5, 0]]), np.zeros((1, 3)),
                    np.array([["a", "b", ""]]), ["g"])


def test_validation_guard(tmp_path):
    good = dict(run=dict(board="Ac6d5h", menu="v1g", pot_type="srp200_lab", pot=500),
                split="validation", flop_class="5c6dAh", file="validation/srp200_lab/v1g/Ac6d5h.jsonl.gz")
    assert cal.checked_path(tmp_path, good) == (tmp_path / good["file"]).resolve()
    for change in (dict(split="test"), dict(file="validation/../train/Ac6d5h.jsonl.gz"),
                   dict(flop_class="3c7dTc"), dict(run=dict(good["run"], pot=1750))):
        with pytest.raises(ValueError):
            cal.checked_path(tmp_path, {**good, **change})
    other = deepcopy(good)
    other["run"]["board"] = "AcAdAh"
    other["flop_class"] = cal.flop_class("AcAdAh")
    other["file"] = "validation/AcAdAh.jsonl.gz"
    assert cal.split_for(other["flop_class"]) != "validation"
    with pytest.raises(ValueError):
        cal.checked_path(tmp_path, other)


def test_flop_patterns():
    assert [cal.texture(x) for x in ("AcAdAs", "AcAdKd", "AcKcQc", "AcKdQc", "AcKdQh")] == list(cal.TEXTURES)


@pytest.mark.parametrize("mix", [None, [], [1], [True, False], [.2,.6], [-1,2], [1.,float("nan")]])
def test_ignore_invalid_qwen_mixes(mix):
    actions = ["Check", "Bet"]
    assert practice_estimate(dict(actions=actions, mix=mix), actions) is None
    assert practice_estimate(dict(actions=actions, mix=[.5,.5]), actions[::-1]) is None
    assert practice_estimate(dict(actions=actions, mix=[.5,.5]), actions) == [.5,.5]


def test_bad_cache_keeps_solver_grade(tmp_path, monkeypatch):
    import serve
    key = next(iter(drills._bank()))
    assert "lm_mix" not in api("/api/drill", dict(key=key))
    monkeypatch.setattr(serve, "ROOT", tmp_path)
    pred = tmp_path / "data/models/drill_predictions.json"
    pred.parent.mkdir(parents=True)
    pred.write_text("{")
    result = api("/api/grade", dict(key=key, index=0))
    assert "lm_mix" not in result
    assert result["mix"] == drills.grade(key, 0)["mix"]
