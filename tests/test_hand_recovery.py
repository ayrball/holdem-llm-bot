"""A failure after the player's move must leave the hand exactly as it was."""
import gzip
import json

import pytest

import riverlab
import serve
from learning import portable, strategy


@pytest.fixture
def table(monkeypatch):
    fresh = riverlab.Table()
    monkeypatch.setattr(serve, "TABLE", fresh)
    return fresh


def your_turn(table):
    """Deal until the player acts and the bot must answer."""
    while True:
        view = table.play({"seat": 1})
        if not view["over"]:
            return view


@pytest.mark.parametrize("failure", [RuntimeError, ValueError, OSError])
def test_failed_reply_changes_nothing_and_the_same_move_works_later(table, monkeypatch, failure):
    view = your_turn(table)
    before = table.matches[view["id"]]
    notes, moves, state = list(before.notes), list(before.hand.history), repr(before.hand.state)
    real = riverlab.decide
    calls = []

    def broken(snapshot, **kwargs):
        # The first decision is the player's own review. The second is the bot's reply.
        calls.append(snapshot.seat)
        if snapshot.seat != view["seat"]:
            raise failure("simulated")
        return real(snapshot, **kwargs)

    monkeypatch.setattr(riverlab, "decide", broken)
    body = dict(id=view["id"], seq=view["seq"], action="raise:250")
    for _ in range(3):
        with pytest.raises(failure):
            table.play(body)
        kept = table.matches[view["id"]]
        assert kept is before and kept.seq == view["seq"]
        assert kept.notes == notes and kept.hand.history == moves and repr(kept.hand.state) == state
        assert serve.resume_hand(view["id"]) == view
    assert 0 in calls
    monkeypatch.setattr(riverlab, "decide", real)
    after = table.play(body)
    assert after["seq"] == view["seq"]+1
    assert [m["token"] for m in after["history"]][:1] == ["raise:250"]
    assert [m["seat"] for m in after["history"]][:2] == [1, 0]
    # A repeated request still returns the finished step, not a second move.
    assert table.play(body) == after


def test_retry_draws_the_same_reply_as_an_undisturbed_hand(table, monkeypatch):
    from copy import deepcopy
    view = your_turn(table)
    twin = deepcopy(table.matches[view["id"]])
    real = riverlab.decide
    monkeypatch.setattr(riverlab, "decide", lambda s, **k: 1/0)
    with pytest.raises(ZeroDivisionError):
        table.play(dict(id=view["id"], seq=view["seq"], action="call"))
    monkeypatch.setattr(riverlab, "decide", real)
    twin.step("call")
    assert table.play(dict(id=view["id"], seq=view["seq"], action="call")) == twin.view()


@pytest.mark.parametrize("content", [
    b"", b"not gzip", gzip.compress(b"{}"), gzip.compress(b"not json"),
    gzip.compress(json.dumps(dict(members=[])).encode()),
    gzip.compress(json.dumps(dict(members=[[[[[1]], [0]]]*4]*3)).encode()),
    gzip.compress(json.dumps(dict(members=[1, 2, 3])).encode())[:-9],
    gzip.compress(b"x"*5000)[:40]])
def test_damaged_model_uses_the_backup_rule(tmp_path, monkeypatch, capsys, content):
    weights = tmp_path/"portable.json.gz"
    weights.write_bytes(content)
    monkeypatch.setattr(portable, "WEIGHTS", weights)
    monkeypatch.setattr(strategy, "MODEL", tmp_path/"strategy.pt")
    portable.layers.cache_clear()
    strategy._warn_damaged_once.cache_clear()
    try:
        assert not strategy.ready()
        assert strategy.predict_mix(("check", "bet:100"), [0.]*54) is None
        table = riverlab.Table()
        view = table.play({"seat": 0})
        while not view["over"]:
            view = table.play(dict(id=view["id"], seq=view["seq"], action=view["legal"][-2 if view["street"] == 0 else 0]))
        assert sum(view["stacks"]) == 40000
        assert all(r["source"] != "Strategy model" for r in view["review"])
        assert capsys.readouterr().err.count("cannot read its trained model") == 1
    finally:
        portable.layers.cache_clear()
        strategy._warn_damaged_once.cache_clear()


@pytest.mark.skipif(not portable.WEIGHTS.exists(), reason="portable weights unavailable")
def test_healthy_model_is_ready():
    assert strategy.ready()
