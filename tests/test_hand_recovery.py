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


@pytest.mark.parametrize("name", ["explain", "pick"])
def test_failure_after_the_bot_draws_its_move(table, monkeypatch, name):
    view = your_turn(table)
    before = table.matches[view["id"]]
    real = getattr(riverlab, name)

    def broken(*args):
        result = real(*args)
        if name == "pick" or args[0].seat != view["seat"]:
            raise RuntimeError("simulated")
        return result

    monkeypatch.setattr(riverlab, name, broken)
    body = dict(id=view["id"], seq=view["seq"], action="raise:250")
    with pytest.raises(RuntimeError):
        table.play(body)
    assert table.matches[view["id"]] is before and before.view() == view
    monkeypatch.setattr(riverlab, name, real)
    assert table.play(body)["seq"] == view["seq"]+1


def test_failure_after_the_bot_moves(table, monkeypatch):
    view = your_turn(table)
    before = table.matches[view["id"]]
    monkeypatch.setattr(riverlab.Match, "view", lambda self: 1/0)
    body = dict(id=view["id"], seq=view["seq"], action="raise:250")
    with pytest.raises(ZeroDivisionError):
        table.play(body)
    monkeypatch.undo()
    assert table.matches[view["id"]] is before and before.view() == view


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


def network(outputs, value=0., hidden=(128, 128, 64)):
    sizes = [54, *hidden, outputs]
    member = [([[value]*a for _ in range(b)], [value]*b) for a, b in zip(sizes, sizes[1:])]
    return gzip.compress(json.dumps(dict(members=[member]*3)).encode())


@pytest.fixture
def damaged(tmp_path, monkeypatch):
    weights = tmp_path/"portable.json.gz"
    monkeypatch.setattr(portable, "WEIGHTS", weights)
    monkeypatch.setattr(strategy, "MODEL", tmp_path/"strategy.pt")

    def clear():
        portable.layers.cache_clear()
        strategy._warn_damaged_once.cache_clear()

    def write(content):
        weights.write_bytes(content)
        clear()
    yield write
    clear()


def test_research_stops_on_a_damaged_model(damaged):
    from engine.deal import make_deal
    from engine.hand import Hand, V1G
    assert strategy.BACKUP_ON_DAMAGE is False
    hand = Hand(make_deal(5, 0), 20000, V1G)
    for token in ("raise:250", "call"):
        hand.apply(token)
    # Empty hidden layers used to give an even split and look like a real model.
    for content in (b"", network(1), network(3, hidden=(0, 0, 0)), network(3, hidden=(128, 127, 64))):
        damaged(content)
        with pytest.raises(strategy.DamagedModel):
            riverlab.decide(hand.snapshot(0))
    damaged(network(3))
    assert riverlab.decide(hand.snapshot(0))[1] == "Strategy model"


@pytest.mark.parametrize("content", [
    network(1), network(2), network(3, float("nan")), network(3, 1e200), network(3, hidden=(0, 0, 0)),
    b"", b"not gzip", gzip.compress(b"{}"), gzip.compress(b"not json"),
    gzip.compress(json.dumps(dict(members=[])).encode()),
    gzip.compress(json.dumps(dict(members=[[[[[1]], [0]]]*4]*3)).encode()),
    gzip.compress(json.dumps(dict(members=[1, 2, 3])).encode())[:-9],
    gzip.compress(b"x"*5000)[:40]])
def test_the_app_plays_on_with_a_damaged_model(damaged, monkeypatch, capsys, content):
    damaged(content)
    monkeypatch.setattr(strategy, "BACKUP_ON_DAMAGE", True)
    assert not strategy.ready()
    assert strategy.predict_mix(("fold", "call", "raise:100"), [0.]*54) is None
    # Raise to 250 and get called, on a covered line that needs the model.
    from engine.deal import make_deal
    from engine.hand import Hand, V1G
    hand = Hand(make_deal(5, 0), 20000, V1G)
    game = riverlab.Match(1, hand)
    for token in ("raise:250", "call"):
        hand.apply(token)
        game.notes.append(dict(seat=0, street=0, action=token, source="Fixture", reason="Fixture", mix={}))
    game.step()
    while not hand.over:
        game.step(next(t for t in hand.legal() if t in ("check", "call")))
    view = game.view()
    assert sum(view["stacks"]) == 40000
    assert {r["source"] for r in game.notes[2:]} == {"Equity fallback"}
    assert capsys.readouterr().err.count("cannot read its trained model") == 1


@pytest.mark.skipif(not portable.WEIGHTS.exists(), reason="portable weights unavailable")
def test_healthy_model_is_ready():
    assert strategy.ready()
