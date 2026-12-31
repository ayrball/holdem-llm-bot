"""A tab can read its hand after a reload without submitting another move."""
import pytest

import serve
from riverlab import Table


@pytest.fixture
def table(monkeypatch):
    instance = Table()
    monkeypatch.setattr(serve,"TABLE",instance)
    monkeypatch.setattr(serve,"DEALS",serve.DealRequests())
    return instance


def play(**body):
    return serve.api("/api/play", body)


def test_resume_is_read_only_and_keeps_seats_private(table):
    first,second = play(seat=1),play(seat=1)
    ids = list(table.matches)
    assert len(ids)==2 and first["id"] != second["id"]
    view = play(resume=first["id"])
    assert view == first == play(resume=first["id"])
    assert not view["villain"] and not view["review"]
    assert not {"deal_key","rng_u","action_key"}.intersection(view)
    assert play(resume=second["id"]) == second
    assert list(table.matches)==ids
    # Ignore the original action response. The next lookup must return the result.
    final = play(id=first["id"],seq=first["seq"],action="fold")
    assert final["over"] and final["profit"]==-50
    assert play(resume=first["id"]) == final
    assert play(resume=second["id"]) == second
    assert len(table.matches)==2


def test_resume_after_missing_intermediate_reply(table,monkeypatch):
    monkeypatch.setattr("riverlab.pick",lambda *_:"check")
    first=play(seat=1)
    flop=play(id=first["id"],seq=first["seq"],action="call")
    assert flop["street"]==1 and len(flop["board"])==3
    assert play(resume=first["id"]) == flop
    assert [event["token"] for event in flop["history"]] == ["call","check","check"]
    assert not flop["over"] and not flop["review"] and not flop["villain"]


@pytest.mark.parametrize("token",[True,None,{},[],"","missing"])
def test_no_implicit_deal_on_invalid_resume(table,token):
    with pytest.raises(ValueError):
        play(resume=token)
    assert not table.matches


def test_reload_cannot_submit_a_move_or_replace_an_expired_hand(table):
    first=play(seat=1)
    with pytest.raises(ValueError):
        play(resume=first["id"],action="fold",seq=first["seq"])
    assert play(resume=first["id"])==first
    table.matches.clear()
    with pytest.raises(ValueError,match="expired"):
        play(resume=first["id"])
    assert not table.matches



def test_first_deal_retries_share_one_hand(table):
    from concurrent.futures import ThreadPoolExecutor

    request = dict(deal="a"*32,seat=1)
    with ThreadPoolExecutor(max_workers=4) as pool:
        views = list(pool.map(lambda _: play(**request),range(8)))
    first=views[0]
    assert all(v==first for v in views)
    assert list(table.matches)==[first["id"]]
    with pytest.raises(ValueError,match="seat"):
        play(deal=request["deal"],seat=0)
    end=play(id=first["id"],seq=1,action="fold")
    assert play(**request)==end
    assert play(deal="b"*32,seat=1)["id"]!=first["id"]
    table.matches.clear()
    with pytest.raises(ValueError,match="expired"):
        play(**request)
    assert not table.matches


@pytest.mark.parametrize("bad", [
    {"deal":[]},{"deal":True},{"deal":"abcd"},{"deal":"G"*32},
    {"deal":"a"*32,"seat":None},{"deal":"a"*32,"seat":True},
    {"deal":"a"*32,"action":"fold"},{"deal":"a"*32,"resume":"abc"},
])
def test_bad_ticket_creates_no_match(table,bad):
    with pytest.raises(ValueError):
        play(**bad)
    assert not table.matches and not serve.DEALS.issued


def test_request_cache_is_bounded(table):
    for i in range(129):
        play(deal=f"{i:032x}",seat=1)
    assert len(serve.DEALS.issued)==128 and len(table.matches)==64
    assert "0"*32 not in serve.DEALS.issued
    assert all(type(v) is tuple and len(v)==2 for v in serve.DEALS.issued.values())
