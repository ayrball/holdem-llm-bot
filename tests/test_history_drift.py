import pytest

from eval.history_drift import inspect, summarize


def histories():
    a = [dict(deal=f"3:{i}",prior_hands=i,seat=(i+leg)%2,actions="fold",chips=0)
         for i in range(10) for leg in (0,1)]
    return a, [row.copy() for row in a]


def test_late_drift_and_subsequent_change_in_same_stream():
    a,b = histories()
    b[12].update(actions="raise:250/fold", chips=50)
    b[16].update(actions="raise:250/fold", chips=50)
    data = inspect(a,b)
    assert data["events"] == [dict(deal="3:6",leg=0,hand=7,other_changed=False)]
    assert data["opponent_changes"] == 2
    assert data["delta"] == 100


def test_other_leg_cannot_excuse_change():
    a,b = histories()
    a[8].update(actions="raise:250/call/check/bet:500/fold")
    b[8].update(actions="raise:250/call/check/bet:500/call/check/check/check/check")
    b[12].update(actions="raise:250/fold")
    b[15].update(actions="raise:250/fold")
    data = inspect(a,b)
    assert data["events"] == [dict(deal="3:7",leg=1,hand=8,other_changed=True)]
    assert data["opponent_changes"] == 2


@pytest.mark.parametrize("change", [dict(seat=0), dict(deal="3:88"), dict(prior_hands=7), dict(chips=-1)])
def test_mismatched_pairs(change):
    a,b = histories()
    b[1].update(change)
    with pytest.raises(ValueError):
        inspect(a,b)


def test_denominators_and_no_retained_blocks():
    ok = dict(delta=200,short=0,events=[],opponent_changes=0)
    flagged = dict(delta=-400,short=0,events=[dict(other_changed=True)],opponent_changes=2)
    result = summarize([ok,flagged])
    assert result["retained"]["bb100"]==1 and result["all"]["bb100"]==-.5
    assert result["flagged_contribution"]==-1
    assert result["opponent_first_in_stream"]==1
    assert result["before_either_stream_changed"]==0
    assert summarize([flagged])["retained"]["bb100"] is None
    assert summarize([dict(ok,short=1)])["retained"]["blocks"]==0



def test_historical_metrics_match_frozen_sampler():
    from tests.research import require_match_runtime
    require_match_runtime()
    from eval import history_metrics as metrics, deep_report as reference
    assert metrics.PAIR_SIZE == 2*reference.cm.BLOCK
    for size in (9,10,43,500):
        values = [(i%13-7)/31 for i in range(size)]
        assert metrics.interval(values) == reference.interval(values)

