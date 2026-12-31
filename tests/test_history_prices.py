from collections import Counter

import pytest

from eval import hunl_progress
from eval.history_prices import collect, reconcile, summarize

RIVER="call/check/check/check/check/check/"


def row(line,seat,chips):
    return dict(actions=RIVER+line,seat=seat,chips=chips,deal="1:0")


def test_current_pot_boundary_and_both_shove_types(monkeypatch):
    monkeypatch.setattr(hunl_progress,"winner",lambda key: 1)
    data=collect([row("bet:1799/call",1,-1899),row("bet:1800/fold",1,-100),
                  row("allin:19900/call",1,-20000),row("bet:100/allin:19900/fold",0,-200)])
    table=summarize([data,{}])
    assert table["small/bet/call"]["pot"]==3798
    assert table["large/bet/fold"]["chips"]==1800
    assert table["large/bet/call"]["chips"]==-19900
    assert table["large/raise/fold"]["chips"]==-20200
    assert table["large/raise/fold"]["cost"]==19800
    assert table["small/raise/fold"]["observed"] is None
    assert table["large/bet/fold"]["bb100"]==1800/400
    assert table["large/bet/fold"]["blocks"]==1


def test_weighted_receipts_with_tie_and_reraise(monkeypatch):
    monkeypatch.setattr(hunl_progress,"winner",lambda key: 0)
    ties=collect([row("bet:100/call",1,0),row("bet:100/raise:300/raise:800/call",1,0)])
    monkeypatch.setattr(hunl_progress,"winner",lambda key: -1)
    won=collect([row("bet:600/call",1,700)])
    table=summarize([ties,won]+[{} for _ in range(8)])
    group=table["small/bet/call"]
    assert group["observed"]==1600/1800
    assert group["required"]==700/1800
    assert group["chips"]==900 and group["ties"]==group["wins"]==1
    assert len(group["interval95"])==2
    assert table["small/raise/call"]["cost"]==500
    assert table["small/raise/call"]["chips"]==400


def test_folds_against_raises_reconcile(monkeypatch):
    monkeypatch.setattr(hunl_progress,"winner",lambda key: -1)
    data=collect([row("bet:100/raise:300/fold",0,-200),row("bet:100/fold",0,100)])
    table=summarize([data])
    reference={"call":dict(decisions=0,chips=0),"fold":dict(decisions=1,chips=200)}
    reconcile(table,reference,{"Riverlab folded":{"funded":1}})
    with pytest.raises(ValueError,match="investment"):
        reconcile(table,reference,{"Riverlab folded":{"funded":0}})
    with pytest.raises(ValueError,match="Closing price"):
        summarize([{("small","raise","fold"):Counter(n=1,gain=900,receipts=200,called_pot=400,price=125)}])
    with pytest.raises(ValueError,match="No complete"):
        summarize([])



def test_dashboard_rejects_impossible_display_values(monkeypatch):
    from eval.history_dashboard import price_table
    monkeypatch.setattr(hunl_progress,"winner",lambda key: -1)
    group=collect([row("bet:1800/fold",1,-100)])
    values=summarize([group]+[{} for _ in range(9)])
    sample=dict(blocks=10,hands=2000,large=values)
    text=price_table("Example",sample,"large","large")
    assert "47.37%" in text and "100.00%" in text and "-1.00" in text
    entry=values["large/bet/fold"]
    for change in [dict(chips=2000),dict(cost=-1),dict(required=.1),dict(observed=.5),
                   dict(ties=1),dict(blocks=2),dict(bb100=1),dict(interval95=[2,0])]:
        changed={**values,"large/bet/fold":{**entry,**change}}
        with pytest.raises(ValueError):
            price_table("Example",dict(sample,large=changed),"large","large")

