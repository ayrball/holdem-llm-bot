import pytest
from eval.pot_sensitivity import TARGET, sensitivity


def test_zero_groups_contribute_to_denominator():
    blocks={i:({}, {}) for i in range(10)}
    blocks[5][1][TARGET]={"hands":2,"delta":1000}
    blocks[9][1][TARGET]={"hands":1,"delta":-200}
    out=sensitivity(blocks,TARGET,{"hands":3,"delta":800})
    assert out["contribution"]==pytest.approx(.4)
    assert out["active_blocks"]==2
    assert out["omit_one_range"]==pytest.approx([-200/1800,1000/1800])
    assert out["interval95"][0]<=0<out["interval95"][1]


def test_reject_incomplete_or_changed_totals():
    blocks={i:({}, {}) for i in range(10)}
    with pytest.raises(ValueError,match="totals"):
        sensitivity(blocks,TARGET,{"hands":1,"delta":50})
    blocks[10]=blocks.pop(3)
    with pytest.raises(ValueError,match="contiguous"):
        sensitivity(blocks,TARGET,{"hands":0,"delta":0})

