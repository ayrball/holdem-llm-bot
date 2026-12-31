from dataclasses import replace
import json

import pytest

from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from learning import strategy as st


def hand(*tokens):
    h = Hand(make_deal(42, 0), 20000, V1G)
    for token in tokens:
        h.apply(token)
    return h


def test_strength_uses_private_cards_and_is_suit_invariant():
    board = ["3d", "4d", "5h"]
    wheel = st.strength(board, ["Ad", "2d"])
    assert wheel[23] and wheel[25]
    assert not st.strength(board, ["As", "Ks"])[23]
    assert wheel == st.strength(["4c", "3c", "5s"], ["2c", "Ac"])


def test_disjoint_groups(tmp_path):
    for split in st.SPLITS:
        directory = tmp_path / split
        directory.mkdir()
        (directory / "manifest.jsonl").write_text(json.dumps(dict(split=split, flop_class="same")))
    with pytest.raises(ValueError, match="overlapping"):
        st.manifests(tmp_path)


def test_legal_zero_mass_and_rounded_menu():
    h = hand("raise:250", "call", "check", "bet:375")
    s = h.snapshot(0)
    node = dict(board=s.board, player=0, pot=875, put=[250, 625], path=[],
                actions=[{"amount": a} for a in (0, 375, 937.5)],
                hands=[dict(combo="".join(s.hole_own), strategy=[0, .7, .3], evs=[0, 35, 30])])
    data = st.examples([(500, node)])[0]
    assert list(data[-9:-6]) == [1, 1, 1]
    assert data[-6:-3] == pytest.approx([0, .7, .3])
    assert data[:-9] == pytest.approx(list(map(float, st.snapshot_features(s))), abs=.001)
    node["actions"].pop()
    node["hands"][0].update(strategy=[0, 1], evs=[0, 35])
    assert list(st.examples([(500, node)])[0][-9:-6]) == [1, 1, 0]


def test_prior_aggressor():
    h = hand("raise:250", "call", "check", "bet:375", "call", "check")
    path = [dict(type="action", index=i) for i in (0, 2, 1)]
    path.append(dict(type="card"))
    assert st.snapshot_features(h.snapshot(1))[11:13] == st.history_features(path) == [-1, 0]


def test_unsupported_and_absent_model(tmp_path, monkeypatch):
    assert st.policy(hand().snapshot(1)) is None
    assert st.policy(hand("call", "check").snapshot(0)) is None
    h = hand("raise:250", "call")
    s = h.snapshot(0)
    assert st.policy(replace(s, stack_chips=10000)) is None
    h.apply("bet:200")
    assert st.policy(h.snapshot(1)) is None
    monkeypatch.setattr(st, "MODEL", tmp_path / "absent.pt")
    assert not st.ready()
    assert st.policy(s) is None


def test_policy_masks_padding_and_preserves_order(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    model = st.network(54)
    with torch.no_grad():
        for p in model.parameters():
            p.zero_()
        model[-1].bias[2] = 20
    path = tmp_path / "test.pt"
    torch.save(dict(width=54, state=model.state_dict()), path)
    monkeypatch.setattr(st, "MODEL", path)
    monkeypatch.setattr(st, "_cached", None)
    assert st.ready()
    h = hand("raise:250", "raise:875", "call")
    assert st.policy(h.snapshot(0)) == {"check": .5, "bet:1313": .5}
    for token in ["check", "bet:578", "call", "check", "check", "check"]:
        h.apply(token)
        s = h.snapshot(h.actor)
        p = st.policy(s)
        if len(s.legal) == 1:
            assert p is None
        else:
            assert tuple(p) == s.legal
            assert sum(p.values()) == pytest.approx(1)
            assert min(p.values()) >= 0
