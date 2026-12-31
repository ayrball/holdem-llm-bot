"""CPU-only limp validation with in-memory dumps and one optional validation board."""
import gzip
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

import riverlab
from eval.limp_audit import audit_file
from oracle.clean_data import hand_error


RAW = Path(__file__).resolve().parents[1] / "data/candidates/limp01/raw"
RAISE = RAW / "limp_raise/v1g/8c3h3d.jsonl.gz"
CHECK = RAW / "limp_check/limp_min100/8c3h3d.jsonl.gz"


def node(path, put, *actions):
    board = ["8c", "3h", "3d"]
    steps = []
    seat = 0
    for step in path:
        if isinstance(step, str):
            board.append(step)
            steps.append(dict(type="card", card=step))
            seat = 0
        else:
            steps.append(dict(type="action", index=step))
            seat = 1 - seat
    hand = dict(combo="AsKd", weight=1, valid=1, reach=1, eq=.5, ev=0,
                evs=[0] * len(actions), strategy=[1] + [0] * (len(actions) - 1))
    return dict(board=board, street=len(board)-3, path=steps, player=seat,
                pot=sum(put), put=put, hands=[hand],
                actions=[dict(kind=k, amount=a) for k, a in actions])


def dump(monkeypatch, *nodes):
    raw = b"".join(json.dumps(n).encode() + b"\n" for n in nodes)
    monkeypatch.setattr(gzip, "open", lambda path, mode: BytesIO(raw))


@pytest.fixture
def decisions(monkeypatch):
    monkeypatch.setattr(riverlab, "random_hand_equity", lambda hole, board: .5)
    monkeypatch.setattr(riverlab, "cannot_lose", lambda hole, board: True)
    spy = Mock(wraps=riverlab.decide)
    monkeypatch.setattr(riverlab, "decide", spy)
    return spy


def test_replays_cards_forced_check_and_river_protection(monkeypatch, decisions):
    turn = (0, 1, 1, "7d")
    river = turn + (0, 0, "Qc")
    last = node(river + (1,), [1245, 415], ("fold", 0), ("call", 830), ("raise", 2075))
    valid = last["hands"][0]
    last["hands"] = [dict(valid, reach=0), dict(valid, ev=1), valid]
    # Descendants can precede their parents. Preserve the original raw indices.
    dump(monkeypatch, last,
         node((), [250, 250], ("check", 0), ("bet", 375)),
         node((0,), [250, 250], ("check", 0), ("bet", 165), ("bet", 375)),
         node((0, 1), [250, 415], ("fold", 0), ("call", 165), ("raise", 412.5)),
         node(turn, [415, 415], ("check", 0)),
         node(turn + (0,), [415, 415], ("check", 0), ("bet", 547.8)),
         node(river, [415, 415], ("check", 0), ("bet", 830)))
    rows, summary = audit_file(RAISE)
    assert summary["excluded"] == {"forced_action": 1, "zero_reach": 1, "ev_mismatch": 1}
    assert summary["matched_rows"] == len(rows) == decisions.call_count == 6
    by_index = {(i, j): (mix, call.args[0])
                for (i, j, mix), call in zip(rows, decisions.call_args_list, strict=True)}
    assert by_index[2, 0][0] == pytest.approx([.91, .09, 0])
    assert by_index[3, 0][1].legal == ("fold", "call", "raise:413")
    mix, snap = by_index[0, 2]
    assert mix == pytest.approx([0, .9526, .0474])
    assert snap.hole_own == ("As", "Kd")
    assert snap.board == ("8c", "3h", "3d", "7d", "Qc")
    assert (snap.seat, snap.street, snap.pot, snap.bounds.call_add) == (1, 3, 1660, 830)
    assert [h.token for h in snap.history] == [
        "call", "raise:250", "call", "check", "bet:165", "call", "check", "check", "bet:830"]


@pytest.mark.parametrize("amount", [374, 376, 375.5])
def test_accepts_up_to_one_chip(monkeypatch, decisions, amount):
    dump(monkeypatch, node((), [250, 250], ("check", 0), ("bet", amount)))
    rows, _ = audit_file(RAISE)
    assert rows == [(0, 0, [.91, .09])]


@pytest.mark.parametrize("actions,reason", [
    ([("check", 0), ("bet", 376.01)], "amount_mismatch"),
    ([("bet", 375), ("check", 0)], "menu_order"),
    ([("check", 0), ("bet", 375), ("bet", 500)], "menu_length"),
])
def test_unmatched_menus_exclude_descendants(monkeypatch, decisions, actions, reason):
    dump(monkeypatch, node((), [250, 250], *actions),
         node((0,), [250, 250], ("check", 0), ("bet", 165), ("bet", 375)))
    rows, summary = audit_file(RAISE)
    assert not rows and not decisions.called
    assert summary["excluded"] == {reason: 1, "unmatched_ancestor": 1}


def test_rejects_illegal_path_wrong_state_and_large_raise_error(monkeypatch, decisions):
    dump(monkeypatch, node((), [250, 250], ("check", 0), ("bet", 375)),
         node((2,), [250, 250], ("check", 0), ("bet", 165), ("bet", 375)),
         node((0,), [240, 260], ("check", 0), ("bet", 165), ("bet", 375)),
         node((1,), [625, 250], ("fold", 0), ("call", 375), ("raise", 936.9)))
    rows, summary = audit_file(RAISE)
    assert len(rows) == decisions.call_count == 1
    assert summary["excluded"] == {"invalid_path": 1, "state_mismatch": 1, "amount_mismatch": 1}


def test_rejects_other_policy_sources(monkeypatch):
    dump(monkeypatch, node((), [250, 250], ("check", 0), ("bet", 375)))
    monkeypatch.setattr(riverlab, "decide", lambda snap: ({"check": 1}, "Strategy model", ""))
    with pytest.raises(ValueError, match="Equity fallback"):
        audit_file(RAISE)


def test_limp_check_uses_current_playing_menu(monkeypatch, decisions):
    dump(monkeypatch, node((), [100, 100], ("check", 0), ("bet", 150)),
         node((0,), [100, 100], ("check", 0), ("bet", 100), ("bet", 150)),
         node((0, 1), [100, 200], ("fold", 0), ("call", 100), ("raise", 250)))
    rows, summary = audit_file(CHECK)
    assert summary["excluded"] == {"menu_length": 1}
    assert len(rows) == 2
    snap = next(call.args[0] for call in decisions.call_args_list if call.args[0].seat == 1)
    assert [h.token for h in snap.history] == ["call", "check", "check"]
    assert snap.legal == ("check", "bet:100", "bet:150")


def test_rejects_stale_menu_and_nonvalidation_before_open(monkeypatch):
    monkeypatch.setattr(gzip, "open", lambda *args: pytest.fail("Unexpected archive read"))
    with pytest.raises(ValueError, match="menu"):
        audit_file(RAW / "limp_check/v1g/8c3h3d.jsonl.gz")
    with pytest.raises(ValueError, match="validation"):
        audit_file(RAISE.with_name("Ac8c3c.jsonl.gz"))


def test_rejects_mislabeled_board(monkeypatch):
    root = node((), [250, 250], ("check", 0), ("bet", 375))
    root["board"][0] = "8h"
    dump(monkeypatch, root)
    with pytest.raises(ValueError, match="validation"):
        audit_file(RAISE)


@pytest.mark.skipif(not RAISE.is_file(), reason="Optional validation fixture unavailable")
def test_validation_sample_is_balanced_repeatable_and_uses_raw_indices(decisions):
    rows, summary = audit_file(RAISE)
    assert summary["streets"] == {"flop": 32, "turn": 32, "river": 32}
    assert summary["seats"] == {0: 48, 1: 48}
    assert summary["rows"] == summary["matched_rows"] + sum(summary["excluded"].values())
    assert len({(i, j) for i, j, _ in rows}) == len(rows) == 96
    assert audit_file(RAISE) == (rows, summary)
    selected = {i for i, _, _ in rows}
    with gzip.open(RAISE, "rb") as stream:
        nodes = {i: json.loads(line) for i, line in enumerate(stream) if i in selected}
    for (i, j, mix), call in zip(rows, decisions.call_args_list[:96], strict=True):
        n = nodes[i]
        hand = n["hands"][j]
        snap = call.args[0]
        assert "".join(snap.hole_own) == hand["combo"]
        assert snap.seat == n["player"] and list(snap.board) == n["board"]
        assert hand_error(hand, set(n["board"]), len(n["actions"])) is None
        assert len(mix) == len(n["actions"]) and sum(mix) == pytest.approx(1)
