"""Validation boundaries, duplicate matching and uncertainty for scripted play."""
import itertools

import pytest

from eval import matches
from riverlab import decide, explain
from scripts import package


def test_validation_only():
    batch = list(matches.validation_deals(1684, 32))
    assert batch == list(matches.validation_deals(1684, 32))
    assert len({d.deal_key for d in batch}) == 32
    assert all(matches.split_for(matches.flop_class("".join(d.flop))) == "validation" for d in batch)
    other = next(d for d in (matches.make_deal(1684, i) for i in range(100))
                 if matches.split_for(matches.flop_class("".join(d.flop))) != "validation")
    with pytest.raises(ValueError, match="Only validation"):
        matches.play(other)


def test_duplicate_null(monkeypatch):
    # Separate callables ensure the cache cannot force equality across arms.
    def passive(s):
        if matches.strategy.snapshot_features(s) is None:
            return None
        return {"check" if "check" in s.legal else "call": 1.0}
    monkeypatch.setattr(matches, "original", lambda s: passive(s))
    monkeypatch.setattr(matches.strategy, "policy", passive)
    rows = matches.play(next(matches.validation_deals(1684, 1)))
    assert len(rows) == 8
    assert {(r["profile"], r["seat"]) for r in rows} == set(itertools.product(matches.PROFILES, (0, 1)))
    assert all(r["before"] == r["after"] and r["delta"] == 0 for r in rows)
    report = matches.summarize(rows)
    assert report["overall"]["cluster_interval95"] is None
    assert report["overall"]["changed_lines"] == 0
    h = matches.Hand(next(matches.validation_deals(1684, 1)), 20000, matches.V1G)
    h.apply("raise:250")
    h.apply("call")
    assert matches.scripted(h.snapshot(h.actor), "custom") == "bet:250"


@pytest.mark.skipif(not matches.portable.WEIGHTS.exists() or not matches.strategy.MODEL.exists(),
                    reason="local model files needed")
def test_original_matches_checkpoint():
    torch = pytest.importorskip("torch")
    h = matches.Hand(next(matches.validation_deals(1684, 1)), 20000, matches.V1G)
    h.apply("raise:250")
    h.apply("call")
    s = h.snapshot(h.actor)
    x = torch.tensor(matches.strategy.snapshot_features(s), dtype=torch.float32)
    with torch.inference_mode():
        expected = matches.strategy._load()(x)[:len(s.legal)].softmax(0).tolist()
    assert matches.original(s) == pytest.approx(dict(zip(s.legal, expected)), abs=1e-5)


def test_resample_whole_flop_groups():
    def row(group, delta):
        return dict(group=group, delta=delta, before=dict(chips=0, tokens="check"),
                    after=dict(chips=delta, tokens="call", sources={"Equity fallback": 1}))
    rows = [row("a", 200), row("a", -200), row("b", 60)]
    result = matches.estimate(rows)
    assert result["paired_delta_bb100"] == 20
    assert result["cluster_interval95"] == [0, 60]
    assert matches.estimate(rows * 100)["cluster_interval95"] == [0, 60]
    assert result["fallback_share"] == 1


@pytest.mark.parametrize("actions,reason", [
    (["call"], "button called first"),
    (["call", "check"], "button called first"),
    (["raise:375", "call"], "preflop sequence"),
    (["raise:250", "call", "bet:250"], "betting menu"),
])
def test_review_explains_unsupported_actions(actions, reason):
    h = matches.Hand(matches.make_deal(723, 4), 20000, matches.V1G)
    for action in actions:
        h.apply(action)
    s = h.snapshot(h.actor)
    mix, source, detail = decide(s)
    assert source == "Equity fallback"
    review = explain(s, next(iter(mix)), mix, source, detail)
    assert reason in review["reason"]
    assert "192 samples" in review["reason"] and "fallback rule" in review["reason"]


def test_versioned_build_protects_output(tmp_path, monkeypatch):
    monkeypatch.setattr(package, "ROOT", tmp_path)
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist/Riverlab-example.exe").write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        package.build("example")
    with pytest.raises(ValueError):
        package.build("../unsafe")
