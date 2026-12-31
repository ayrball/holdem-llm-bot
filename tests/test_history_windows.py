import pytest

from eval.history_windows import block, summarize


def sample():
    return [dict(prior_hands=i,seat=(i+leg)%2,deal=f"1:{i}",actions="fold",chips=50)
            for i in range(100) for leg in (0,1)]


def test_windows_keep_both_seats_and_boundaries():
    a=sample()
    b=[dict(row) for row in a]
    for j in [0, 7, 8, 103, 104, 199]:
        a[j]["chips"]=b[j]["chips"]=j
    result=block(a,b)
    for name, (i,j) in zip(("warmup","early","late"), ((0,7),(8,103),(104,199)),strict=True):
        assert result[name]==[i+j+50*(j-i-1)]*2
    assert not result["flagged"]
    assert block(a,b,short=1)["flagged"]
    with pytest.raises(ValueError):
        block(a[:-2],b[:-2])
    b[104]["prior_hands"]=0
    with pytest.raises(ValueError):
        block(a,b)


def test_paired_contrast_preserves_correlation_and_empty_windows():
    rows=[dict(warmup=[0,0],early=[0,96*i],late=[96,96*(i+3)]) for i in range(-5,5)]
    result=summarize(rows)
    assert result["early"]["hands"]==result["late"]["hands"]==960
    assert result["warmup"]["hands"]==80
    assert result["warmup"]["interval95"]==[0,0]
    assert result["early"]["delta_bb100"]==-0.5
    assert result["late"]["delta_bb100"]==1.5
    assert result["late_minus_early"]==dict(delta_bb100=2,interval95=[2,2])
    assert summarize(rows[:9])["late_minus_early"]["interval95"] is None


def test_opponent_changes_before_model_activation_flag_entire_block():
    a=sample()
    b=[dict(row) for row in a]
    b[0].update(actions="raise:300/fold",chips=-100)
    result=block(a,b)
    assert result["flagged"]
    assert result["warmup"]==[400,250]
    assert result["early"]==result["late"]==[4800,4800]


def test_dashboard_rejects_disconnected_or_inconsistent_results():
    from eval.history_dashboard import history_table

    rows=[dict(warmup=[0,0],early=[0,96*i],late=[96,96*(i+3)]) for i in range(-5,5)]
    summary=summarize(rows)
    baseline={"blocks":10, "bb100":0.48}
    assert "+2.00" in history_table("Sample", summary, baseline)
    with pytest.raises(ValueError, match="totals"):
        history_table("Sample", summary, dict(baseline, bb100=0))
    for key, bad in (("late", {"hands":0}), ("early", {"interval95":[1,-1]}),
                     ("late_minus_early", {"delta_bb100":0.5})):
        with pytest.raises(ValueError):
            history_table("Sample", {**summary,key:{**summary[key],**bad}}, baseline)
