import json
from types import SimpleNamespace
from contextlib import closing
import pytest

from eval import cuda_series as gpu


def test_local_cuda_restart_and_drift(tmp_path, monkeypatch):
    s = gpu.s
    monkeypatch.setattr(gpu,"ROOT",tmp_path)
    monkeypatch.setattr(s,"RUNS",2)
    monkeypatch.setattr(s,"HANDS",6)
    monkeypatch.setattr(s,"STEP",1)
    folder = tmp_path/"local"
    folder.mkdir()
    cfg = dict(gpu="Test",reference_counts={"1":4})
    monkeypatch.setattr(gpu,"config",lambda limits:cfg)
    fake = SimpleNamespace(samples=0)

    def mock(deal):
        return [dict(seat=i,opponent=r,chips=(-1)**i*100,deal=deal.deal_key,group="c",
                     actions="check",sources={},adjusted={}) for i in (0,1) for r in s.PROFILES]

    monkeypatch.setattr(s,"play",mock)
    expected = {(i,row["opponent"]):row for batch in s.local(1,0,gpu.LocalMap())
                for i,row in batch if i<4}
    monkeypatch.setattr(gpu,"reference",lambda run,count:expected)
    with closing(s.database(folder,cfg)) as db:
        key = (0,s.PROFILES[0])
        expected[key]["chips"] += 1
        with pytest.raises(ValueError,match="replay mismatch"):
            gpu.run(db,cfg,fake)
        assert not s.standings(db,s.PROFILES)
        expected[key]["chips"] -= 1
        s.store_rows(db,1,next(s.local(1,0,gpu.LocalMap())))
        (folder/"PAUSE").touch()
        gpu.run(db,cfg,fake)
        assert json.loads((folder/"status.json").read_text())["status"]=="Paused"
        (folder/"PAUSE").unlink()
        gpu.run(db,cfg,fake)
        status = json.loads((folder/"status.json").read_text())
        assert status["status"]=="Complete" and status["hands"]==36
        assert json.loads((tmp_path/"replay.json").read_text())["checked"]==12
        assert "12 of 12 CPU hands verified" in (tmp_path/"Results.html").read_text()
