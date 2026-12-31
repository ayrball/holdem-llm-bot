from unittest.mock import Mock

import pytest
from tests.research import require_match_runtime

require_match_runtime(module=True)

from eval.wiz_isolation import IsolatedWiz, compare


def test_process_per_independent_history():
    first, second, third = Mock(), Mock(), Mock()
    rival = IsolatedWiz(Mock(side_effect=[first, second, third]))
    rival.act("public", "leg0", 1, .2)
    rival.finish([], "leg0", 0, 1)
    rival.finish([], "leg1", 1, 1)
    first.act.assert_called_once_with("public", "leg0", 1, .2)
    first.finish.assert_called_once_with([], "leg0", 0, 1)
    second.finish.assert_called_once_with([], "leg1", 1, 1)
    rival.reset()
    first.close.assert_called_once()
    second.close.assert_called_once()
    assert rival.worker("leg1") is third
    rival.close()
    rival.close()
    third.close.assert_called_once()


def test_replay_includes_last_common_decision():
    x = ("7:3", 1, 1, "check", "check", "equity_check")
    y = ("7:3", 1, 1, "bet:300", "bet:300", "equity_bet")
    r = compare([[x, x], [x]], [[y, y], [x]])
    assert r["shared"] == 2 and r["differences"] == 1
    assert r["first"] == [dict(deal="7:3", left="check", right="bet:300")]


def test_ignore_unshared_history_and_human_decisions():
    a = ("7:3", 0, 1, "call", None, None)
    b = ("7:3", 0, 1, "raise:300", None, None)
    assert compare([[a], [a]], [[b], [a]])["shared"] == 0
    with pytest.raises(ValueError):
        compare([[a], []], [[a, a], []])
    with pytest.raises(ValueError):
        compare([[a], []], [[("7:4", *a[1:])], []])



def test_repeat_rejects_changed_replay(monkeypatch):
    from eval import flop_isolated as trial

    result = {"short": 0, "first": {"opponent": 0}}
    rows = {arm: [] for arm in trial.fp.ARMS}
    monkeypatch.setattr(trial.fp, "audit", lambda *_: result)
    step = ["1:2", 0, 0, "call", "call", "chart"]
    monkeypatch.setattr(trial.wi, "replay", lambda *_: [[step], []])
    assert trial.verify(rows, 1, None) == (result, 2)
    step[4] = "fold"
    with pytest.raises(ValueError, match="replay changed"):
        trial.verify(rows, 1, None)
    result["short"] = 1
    with pytest.raises(ValueError, match="Uncontrolled"):
        trial.verify(rows, 1, None)
    result["short"] = 0
    result["first"]["opponent"] = 1
    with pytest.raises(ValueError, match="Uncontrolled"):
        trial.verify(rows, 1, None)

