from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from tests.research import require_match_runtime

require_match_runtime(module=True)

from eval import flop_pair as fp


@pytest.mark.parametrize("street,amount,target", [
    (0, 1500, False), (1, 999, False), (1, 1000, True), (1, 1999, True),
    (1, 2000, False), (2, 1000, False), (3, 1750, False),
])
def test_gate(street, amount, target):
    base = Mock()
    policy = fp.SkipFlop(base, fp.lp.Net())
    s = SimpleNamespace(street=street, pot=amount-100, bounds=SimpleNamespace(call_add=100))
    with patch.object(fp.lp.Specialist, "decide") as normal:
        policy.decide(s, "calibrated")
        assert base.decide.called == target
        assert normal.called != target


def row(actions, seat=0, prior=4):
    return dict(actions=actions, chips=0, seat=seat, prior_hands=prior)


def test_first_change():
    prefix = "raise:250/call/check/bet:250/"
    a = row(prefix+"fold")
    b = row(prefix+"call/check/check/check/check")
    assert fp.origin(a, b) == "target"
    assert fp.origin(a, a) == "same"
    assert fp.origin(dict(a, seat=1), dict(b, seat=1)) == "opponent"
    with pytest.raises(ValueError):
        fp.origin(dict(a, prior_hands=3), b)
    with pytest.raises(ValueError):
        fp.origin(a, dict(a, chips=1))
    with pytest.raises(ValueError):
        fp.origin(row("raise:250/fold"), a)
    with pytest.raises(ValueError):
        fp.origin(a, row(prefix[:-1]))


def test_fresh_deals():
    keys = [k for i in range(fp.BLOCKS) for k in fp.expected_deals(fp.SEED+i)]
    assert len(set(keys)) == fp.BLOCKS * fp.cm.BLOCK
    assert not set(range(fp.SEED,fp.SEED+fp.BLOCKS)) & set(range(fp.deep.SEED,fp.deep.SEED+fp.cm.BLOCKS))


def test_paired_audit(monkeypatch):
    keys = fp.expected_deals(fp.SEED)
    rows = {arm:[dict(arm=arm, seat=(i+leg)%2, prior_hands=i, actions="fold",
                      chips=50 if (i+leg)%2 == 0 else -50, sources={}, deal=k)
                 for i,k in enumerate(keys) for leg in (0,1)] for arm in fp.ARMS}
    monkeypatch.setattr(fp, "expected_deals", lambda _:keys)
    assert fp.audit(rows, fp.SEED)["delta"] == 0
    rows["skip"][2]["prior_hands"] = 2
    with pytest.raises(ValueError):
        fp.audit(rows, fp.SEED)
    rows["skip"][2]["prior_hands"] = 1
    rows["skip"].reverse()
    with pytest.raises(ValueError):
        fp.audit(rows, fp.SEED)


def test_summary_keeps_blocks_without_changes():
    one = dict(control=0, skip=2000, delta=2000, first=dict(target=1,opponent=0), changed=1, short=1)
    zero = dict(one, skip=0, delta=0, short=0, first=dict(target=0,opponent=0), changed=0)
    result = fp.summarize([one]+[zero]*9)
    assert result["bb100"]["delta"] == 1
    assert result["hands_per_policy"] == 2000
    assert result["clean_blocks"] == 9 and result["clean_delta"] == 0
    assert result["changed"] == 1

