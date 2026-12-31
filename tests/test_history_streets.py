import pytest

from eval.history_streets import StreetLedger, matched


@pytest.mark.parametrize("line,chips,amounts", [
    ("fold", -50, [50,0,0,0]),
    ("raise:250/fold", 100, [100,0,0,0]),
    ("raise:250/call/bet:300/raise:900/fold", 550, [250,300,0,0]),
    ("call/check/check/check/bet:500/call/bet:5000/fold",-600,[100,0,500,0]),
    ("allin:20000/call",20000,[20000,0,0,0]),
    ("raise:250/call/check/check/allin:19750/call",0,[250,0,19750,0]),
    ("raise:300/call/check/check/check/check/bet:100/call",-400,[300,0,0,100]),
])
def test_matching(line,chips,amounts):
    row = dict(seat=1,actions=line,chips=chips)
    assert matched(row) == (amounts,line.endswith("fold"))
    ledger=StreetLedger()
    ledger.update([row])
    summary=ledger.summary(1,chips,0 if line.endswith("fold") else chips)
    assert [s["matched"] for s in summary.values()] == amounts
    assert [s["hands"] for s in summary.values()] == [int(v>0) for v in amounts]
    with pytest.raises(ValueError):
        ledger.summary(1,chips,1)


@pytest.mark.parametrize("actions,chips", [("fold",50),("fold",0),("call/check",0),
    ("raise:300/call/bet:200",500), ("allin:20000/call",19999)])
def test_bad_hand(actions,chips):
    with pytest.raises(ValueError):
        matched(dict(seat=1,actions=actions,chips=chips))



def test_fold_to_first_bet_vs_fold_to_raise():
    prefix = "call/check/check/check/check/check/"
    ledger = StreetLedger()
    ledger.update([dict(seat=1,actions=prefix+"bet:500/fold",chips=-100),
                   dict(seat=0,actions=prefix+"bet:500/raise:2000/fold",chips=-600),
                   dict(seat=1,actions=prefix+"bet:500/call",chips=-600),
                   dict(seat=0,actions=prefix+"bet:500/call",chips=0)])
    actual = ledger.river_endings({"fold":{"decisions":2},"call":{"decisions":1}})
    assert actual["Riverlab folded"] == dict(decisions=2,funded=1,net=-500,whole=-700)
    assert actual["Riverlab called"] == dict(decisions=1,funded=1,net=-500,whole=-600)
    assert actual["Rival called"] == dict(decisions=1,funded=1,net=0,whole=0)
    with pytest.raises(ValueError):
        ledger.river_endings({"fold":{"decisions":1},"call":{"decisions":1}})

