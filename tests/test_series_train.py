from pathlib import Path

import numpy as np
import pytest

torch=pytest.importorskip("torch")

from learning import series_train as trainer
from learning import portable
from learning.series_data import prepare
from learning.strategy import network


def test_reject_test_split(tmp_path):
    with pytest.raises(ValueError):
        prepare("test", tmp_path, 0)


def test_reject_overlapping_validation_boards(tmp_path):
    for name in ("train","validation"):
        np.savez(tmp_path/(name+".npz"),rows=np.zeros((1,63)),groups=["same"])
    with pytest.raises(ValueError,match="overlap"):
        trainer.load_arrays(tmp_path)


def test_bad_solver_label(tmp_path):
    for name in ("train","validation"):
        np.savez(tmp_path/(name+".npz"),rows=np.zeros((1,63)),groups=[name])
    with pytest.raises(ValueError,match="probability"):
        trainer.load_arrays(tmp_path)


def test_difficult_examples():
    rows=torch.zeros((30,63))
    rows[:,54:56]=1
    rows[:,57:59]=.5
    rows[7:10,57]=1
    rows[7:10,58]=0
    model=lambda x:torch.zeros((len(x),3))
    assert set(trainer.difficult(model,rows).tolist())=={7,8,9}


@pytest.mark.skipif(not portable.WEIGHTS.is_file(),reason="requires frozen deployment")
def test_baseline_matches_served_weights():
    models=[]
    for name in portable.FILES:
        m=network(54)
        m.load_state_dict(torch.load(portable.WEIGHTS.with_name(name),map_location="cpu",weights_only=True)["state"])
        models.append(m)
    forward=trainer.benchmark(*models)
    data=torch.rand((10,54),generator=torch.Generator().manual_seed(87713))
    data[:5,17]=1
    data[5:,17]=0
    with torch.inference_mode():
        predictions=forward(data)
        for width in (2,3):
            expected=[portable.probabilities(x.tolist(),width) for x in data]
            assert predictions[:,:width].softmax(1).numpy()==pytest.approx(np.array(expected),abs=2e-5)
