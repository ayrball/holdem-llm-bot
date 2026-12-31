"""Offline checks using artificial decisions. No external strategy code needed."""
from copy import deepcopy
import pytest

from eval.loss_audit import decisions
from eval.wiz_button_replay import compare


def fixture():
    rows=[dict(seat=seat,actions="raise:250/call/check/check/check/check/check/bet:500/fold",deal="1:0")
          for seat in (0,1)]
    trace=[[],[]]
    for leg,r in enumerate(rows):
        for move,d in zip(r["actions"].split("/"),decisions(r["actions"]),strict=True):
            response=(move,"equity_"+move) if d["actor"]!=leg else (None,None)
            trace[leg].append((r["deal"],d["actor"],1-leg,move,*response))
    return rows,trace


def test_count_only_the_check_then_button_bet():
    rows,a=fixture()
    b=deepcopy(a)
    a[1][-1]=(*a[1][-1][:4],"call","equity_call:short")
    result=compare(rows,a,b)
    assert result["actions"]==9 and result["replies"]==1
    assert result["original_short"]==result["reply_short"]==1
    assert result["evaluator_changes"]==result["reply_changes"]==1
    assert not result["full_changes"] and not result["fast_archive_changes"]
    a[1][-1]=(*a[1][-1][:4],"call","equity_call")
    assert compare(rows,a,b)["full_changes"]==1


def test_mismatched_history_and_missing_choices():
    rows,a=fixture()
    b=deepcopy(a)
    b[1][-1]=(*a[1][-1][:4],None,None)
    with pytest.raises(ValueError,match="Missing"):
        compare(rows,a,b)
    b[1][-1]=("2:0",*a[1][-1][1:])
    with pytest.raises(ValueError,match="prefix"):
        compare(rows,a,b)
    with pytest.raises(ValueError,match="Excess"):
        compare(rows[:-1],a,a)

