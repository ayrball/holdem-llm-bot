import json
import sqlite3
import time
from types import SimpleNamespace

import pytest

from eval import series as s


def mock_rows(deal):
    return [dict(seat=i, opponent=r, chips=(-1)**i*100, deal=deal.deal_key, group='c',
                 actions='check', sources={}) for i in (0,1) for r in s.PROFILES]


def test_series_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(s, 'RUNS', 2)
    monkeypatch.setattr(s, 'HANDS', 6)
    monkeypatch.setattr(s, 'STEP', 1)
    monkeypatch.setattr(s, 'play', mock_rows)
    db = s.database(tmp_path, {"version":1})
    fake = SimpleNamespace(map=map)
    first = next(s.local(1,0,fake))
    s.store_rows(db,1,first)
    with pytest.raises(sqlite3.IntegrityError):
        s.store_rows(db,1,first)
    db.close()
    with pytest.raises(RuntimeError):
        s.database(tmp_path,{"version":2})
    db = s.database(tmp_path,{"version":1})
    result = s.standings(db,s.PROFILES)
    assert s.resume_point(result,s.PROFILES)==(1,2)
    for run in (1,2):
        for batch in s.local(run,2 if run==1 else 0,fake):
            s.store_rows(db,run,batch)
            s.update(result,run,batch)
    assert s.standings(db,s.PROFILES)==result
    assert s.resume_point(result,s.PROFILES)==(3,0)
    assert db.execute("SELECT count(distinct deal) FROM hands").fetchone()[0]==6
    assert db.execute("SELECT count(*) FROM hands").fetchone()[0]==36
    db.close()
    s.report(tmp_path,result,s.PROFILES,"Complete",0,0,time.monotonic()-10)
    stats = json.loads((tmp_path/"status.json").read_text())
    assert stats['target']==stats['hands']==36
    assert stats['opponents']['HonestPlayer']['interval95']==[0,0]
    assert len((tmp_path/'runs.csv').read_text().splitlines())==7


def test_invalid_seats_and_counts():
    deal = SimpleNamespace(deal_key="different")
    with pytest.raises(ValueError):
        s.local_rows(0,deal,mock_rows(deal)[:-1])
    with pytest.raises(ValueError):
        s.local_rows(1,deal,mock_rows(deal))
    with pytest.raises(ValueError):
        s.resume_point({(1,s.PROFILES[0]):dict(n=2)},s.PROFILES)
    with pytest.raises(ValueError):
        s.validate(dict(chips=20001,seat=1,actions=""))


def test_retry_after():
    assert s.backoff(s.ServiceError(SimpleNamespace(status_code=429,headers={"Retry-After":"1200"})),1)==1200
    assert s.backoff(s.ServiceError(SimpleNamespace(status_code=503,headers={})),3)==240
    with pytest.raises(s.ServiceError):
        s.backoff(s.ServiceError(SimpleNamespace(status_code=403,headers={})),1)


def test_remote_recovers_without_duplicate_actions(monkeypatch):
    delays, failed = [], []
    monkeypatch.setattr(s.time,"sleep",delays.append)
    monkeypatch.setattr(s,"HANDS",3)
    def sequence():
        yield s.requests.Timeout()
        yield dict(chips=50,seat=0,action="f",sources={})
        yield dict(chips=-50,seat=1,action="f",sources={"Preflop Lab":1})
    items=sequence()
    def deal(session,rng):
        result=next(items)
        if isinstance(result,Exception):
            raise result
        return result
    monkeypatch.setattr(s,"play_one",deal)
    batches=list(s.online(1,1,lambda *a:failed.append(a)))
    assert delays==[60] and failed==[(1,1,"Timeout",60)]
    assert [batch[0][0] for batch in batches]==[1,2]
    assert [batch[0][1]["chips"] for batch in batches]==[50,-50]


def test_pause_then_finish_online(tmp_path,monkeypatch):
    monkeypatch.setattr(s,"RUNS",2)
    monkeypatch.setattr(s,"HANDS",4)
    monkeypatch.setattr(s,"fingerprint",lambda mode:dict(mode=mode))
    folder=tmp_path/"slumbot"
    seen=[]
    def fake(run,offset,failed):
        for i in range(offset,4):
            seen.append((run,i))
            if len(seen)==2:
                (folder/"PAUSE").touch()
            yield [(i,dict(seat=i%2, chips=50, opponent="Slumbot",actions="f",sources={}))]
    monkeypatch.setattr(s,"online",fake)
    s.run_series("slumbot",1,tmp_path)
    assert json.loads((folder/"status.json").read_text())["status"]=="Paused"
    (folder/"PAUSE").unlink()
    s.run_series("slumbot",1,tmp_path)
    assert len(seen)==len(set(seen))==8
    stats=json.loads((folder/"status.json").read_text())
    assert stats["hands"]==8 and stats["status"]=="Complete"
    assert stats["opponents"]["Slumbot"]["bb100"]==50
