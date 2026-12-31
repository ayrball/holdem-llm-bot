from eval import history_showdowns as audit
import pytest


@pytest.mark.parametrize("a,b,group",[
    ((1,12,9,8,7),(1,12,9,8,6),"kicker"),
    ((2,14,10,7),(2,14,10,3),"kicker"),
    ((7,4,10),(7,4,3),"kicker"),
    ((3,8,14,6),(3,8,12,6),"kicker"),
    ((6,8,10),(6,8,7),"same type"),
    ((2,14,10,7),(2,14,8,7),"same type"),
    ((5,13,11,8,7,6),(5,13,11,8,7,5),"same type"),
    ((1,12,9,8,7),(2,12,9,8),"different types"),
    ((4,5),(4,5),"split"),
])
def test_groups(a,b,group):
    assert audit.margin(a,b)==audit.margin(b,a)==group


def test_pot_cutoff_payout_and_seat(monkeypatch):
    monkeypatch.setattr(audit,"scores",lambda _:((1,12,9,8,7),(1,12,9,8,6)))
    def row(n,seat=0):
        return dict(deal="example",seat=seat,actions=f"raise:{n}/call"+"/check"*6,
                    chips=n*(1-2*seat))
    assert audit.outcome(row(999))=="small showdown"
    assert audit.outcome(row(1000,1))=="kicker"
    with pytest.raises(ValueError,match="winner"):
        audit.outcome(dict(row(1000),chips=-1000))
    monkeypatch.setattr(audit,"scores",lambda _:((4,5),(4,5)))
    assert audit.outcome(dict(row(1000),chips=0))=="split"
    assert audit.outcome(dict(row(999),chips=0))=="small showdown"


def test_fold_no_hidden_cards_and_negative_net(monkeypatch):
    monkeypatch.setattr(audit,"scores",lambda _:pytest.fail("Read a folded hand"))
    lost=dict(actions="fold",seat=1,chips=-50)
    won=dict(actions="fold",seat=0,chips=50)
    block=(audit.count([won]*200),audit.count([lost]*200))
    result=audit.summarize([block])
    assert result["groups"]["fold"]["large"]["chips"]==-10000
    assert result["groups"]["fold"]["delta_bb100"]==-100
    with pytest.raises(ValueError,match="Incomplete"):
        audit.summarize([(audit.count([won]),audit.count([lost]))])

