"""Exercise pilot boundaries without reading training artifacts or using CUDA."""
import json
from copy import deepcopy

import pytest

pytest.importorskip("torch")
import torch
import numpy as np

from learning import limp_train as lt
from eval.limp_compare import interval
from oracle.clean_data import split_for, flop_class


def test_group_resampling():
    result = interval([("A",2),("A",4),("B",-1)])
    assert result["mean"] == 1 and result["boards"] == 2
    assert result["ci95"] == [-1,3]


def test_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(lt,"ROOT",tmp_path)
    plan = dict(train=["Kc4h4d","AcQdJc"],validation=["8c3h3d"])
    path = tmp_path/"boards.json"
    path.write_text(json.dumps(plan))
    assert len(lt.selection(1)) == 6
    for bad in ("Kh4c4d", "8c3h3d"):
        plan["train"][1] = bad
        path.write_text(json.dumps(plan))
        with pytest.raises(ValueError):
            lt.selection(1)
    assert split_for(flop_class("8c3h3d")) == "validation"


def test_menus():
    before = deepcopy(lt.pc.MENUS["v1g"])
    assert lt.solver_menu("limp_check").ip[0].bet == ("50","75")
    assert lt.solver_menu("limp_raise").ip[0].bet == ("33","75")
    assert lt.pc.MENUS["v1g"] == before


def test_features_and_mask():
    node = dict(board=["8c","3h","3d"],player=0,path=[],pot=200,put=[100,100],
                actions=[dict(amount=0),dict(amount=150)],
                hands=[dict(combo="AsKd",strategy=[.8,.2],evs=[100,90])])
    rows = lt.features("limp_check",node)
    assert rows.shape == (1,85)
    data = torch.from_numpy(rows)
    x,mask,p,gap = lt.st.unpack(data)
    assert mask.tolist()==[[True,True,False]]
    np.testing.assert_allclose(gap,[[0,.05,0]])
    np.testing.assert_allclose(p,[[.8,.2,0]])
    probs = lt.predict(lt.st.network(x.shape[1]),data)
    assert probs[0,2].item()==0
    assert probs.sum().item()==pytest.approx(1)
    node["hands"][0]["evs"] = [30,40]
    node["hands"][0]["strategy"] = [.25,.75]
    np.testing.assert_equal(lt.features("limp_check",node)[:,:-9],x.numpy())
    node["path"] = [dict(type="action",index=0)]
    assert not np.array_equal(lt.features("limp_check",node)[:,:-9],x.numpy())

