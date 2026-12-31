import pytest

from scripts import check_history_prices as verifier


@pytest.mark.parametrize("line,seat,net,group,pot,cost,gain", [
    ("call/check/check/check/check/check/bet:1799/fold",1,-100,"small/bet/fold",3798,1799,1799),
    ("call/check/check/check/check/check/bet:1800/fold",1,-100,"large/bet/fold",3800,1800,1800),
    ("raise:250/call/check/bet:500/call/check/check/check/bet:500/call",
     0,1250,"large/bet/call",2500,500,2000),
    ("raise:250/call/check/check/check/check/bet:400/raise:1000/raise:2000/call",
     1,-2250,"large/raise/call",4500,1000,-1000),
    ("call/check/check/check/check/check/bet:200/allin:19900/fold",
     0,-300,"large/raise/fold",40000,19700,-20300),
])
def test_price_and_sign(monkeypatch,line,seat,net,group,pot,cost,gain):
    monkeypatch.setattr(verifier, "showdown", lambda _: 1)
    row = dict(actions=line, seat=seat, chips=net, deal="1:1")
    key, counts = verifier.replay(row)
    assert (key,counts["pot"],counts["cost"],counts["chips"]) == (group,pot,cost,gain)
    assert verifier.replay(dict(row,seat=1-seat)) is None
    with pytest.raises(ValueError,match="chips"):
        verifier.replay(dict(row,chips=net+1))


def test_no_pre_river_or_checked_decisions():
    for line in ("fold","call/check/check/check/bet:200/fold","raise:20000/call",
                 "call/check/check/check/check/check/check/check"):
        assert verifier.replay(dict(actions=line,seat=1)) is None


def test_split_pot(monkeypatch):
    monkeypatch.setattr(verifier,"showdown",lambda _:0)
    _, counts = verifier.replay(dict(actions="call/check/check/check/check/check/bet:200/call",
                                     seat=1,chips=0,deal="1:1"))
    assert counts["ties"] == 1 and counts["wins"] == 0
    assert counts["receipts"] == 300 and counts["chips"] == 100
