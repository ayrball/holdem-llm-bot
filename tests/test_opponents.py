import json
from unittest.mock import Mock

import pytest

from learning import opponents as op


def row(action, *, human=True, street="preflop", amount=None, pos="BTN/SB"):
    return dict(hand="abc:2:3", format="hu_nlhe", street=street, position=pos,
                seat="hero" if human else "bot", action=action, amount=amount)


def test_source_filter_and_prefix():
    rows = [
        dict(row("cc"), format="hu_plo", hand="def:1:1"),
        row("raise", amount=6),
        row("cc", human=False, pos="BB"),
        row("raise", human=False, street="flop", pos="BB", amount=6),
        row("raise", street="flop", amount=18),
    ]
    assert list(op.examples(rows)) == [
        ("abc", ("blind", "preflop", "1", "0"), 2),
        ("abc", ("small", "flop", "1", "1"), 2),
    ]
    rows[-1].update(action="fold", payoff_bb=-3, showdown=False)
    assert list(op.examples(rows))[-1] == ("abc", ("small", "flop", "1", "1"), 0)


def test_free_fold_excluded():
    assert not list(op.examples([row("cc", human=False), row("fold", pos="BB")]))


def test_unseen_context_and_free_check():
    counts = op.fit([("s", ("free", "turn", "0", "0"), 1)])
    p = op.predict(counts, ("free", "river", "1", "0"))
    assert p[0] == 0 and p[1] > p[2] > 0
    assert sum(p) == pytest.approx(1)
    assert sum(op.predict(counts, ("large",))) == pytest.approx(1)


def test_session_split(monkeypatch):
    samples = [(str(i), ("blind",), i % 3) for i in range(5) for _ in range(i + 1)]
    original = op.fit
    seen = []

    def record(rows):
        rows = list(rows)
        seen.append({sid for sid, _, _ in rows})
        return original(rows)

    monkeypatch.setattr(op, "fit", record)
    report = op.evaluate(samples)
    assert report["test_sizes"] == [1, 2, 3, 4, 5]
    assert seen == [set("01234") - {str(i)} for i in range(5)]
    assert report["constant"]["accuracy"] == 0


def test_review(monkeypatch):
    history = [
        dict(seat=1, street=0, token="raise:300", add=250),
        dict(seat=0, street=0, token="call", add=200),
        dict(seat=0, street=1, token="bet:300", add=300),
        dict(seat=1, street=1, token="allin:5000", add=5000),
    ]
    assert op.tendencies([]) == op.EMPTY
    model = Mock()
    monkeypatch.setattr(op, "MODEL", model)
    model.read_text.side_effect = FileNotFoundError()
    assert op.tendencies(history) == op.EMPTY
    model.read_text.side_effect = None
    model.read_text.return_value = "{"
    assert op.tendencies(history) == op.EMPTY
    counts = op.fit([("abc", ("small", "flop", "1", "1"), 2)] * 7)
    model.read_text.return_value = json.dumps(counts)
    result = op.tendencies(history)
    assert "Seat 0 (flop, bet)" in result
    assert "Seat 1 (flop, allin)" in result
    assert "7 matching decisions" in result
    assert "preflop" not in result
    history.append(dict(seat=0, street=1, token="fold", add=0))
    assert "continue" in op.tendencies(history)

@pytest.mark.parametrize("use_local_model",[False,True])
def test_display_preserves_total_and_rare_actions(use_local_model):
    from decimal import Decimal
    import re

    if use_local_model:
        if not op.MODEL.is_file():
            pytest.skip("Optional comparison data is unavailable")
        counts = json.loads(op.MODEL.read_text(encoding="utf8"))
    else:
        counts = op.fit([("S", (price,street,str(seat),"1"),target)
                         for street in op.STREETS for seat in (0,1)
                         for price in ("free","small","medium","large")
                         for target in (1,2,1,0,1,2,1,1) if target or price!="free"])
    contexts = [k for k in counts if k.count("/") == 3]
    assert contexts
    for context in contexts:
        p = op.predict(counts, context.split("/"))
        for probs in (p, [p[0], 1-p[0]]):
            before = list(probs)
            text = op.display_mix(["fold","continue","raise"][:len(probs)], probs)
            values = list(map(Decimal, re.findall(r"([0-9.]+)%",text)))
            assert all(x>0 for x in values)
            assert sum(values) == 100
            assert len(values) == sum(x>0 for x in probs)
            assert probs == before
            assert all(abs(float(x)-100*y)<0.1 for x,y in zip(values,[y for y in probs if y]))
    assert op.display_mix(["a","b","c"],[1/3]*3) == "a 33.4%, b 33.3%, c 33.3%"
    assert op.display_mix(["a","b"],[0.00001,0.99999]) == "a 0.001%, b 99.999%"


def test_review_explains_backoff_and_all_in(monkeypatch):
    model = Mock()
    monkeypatch.setattr(op,"MODEL",model)
    counts = op.fit([("abc",("large","turn","1","2"),2)]*23)
    model.read_text.return_value = json.dumps(counts)
    history=[dict(seat=1,street=0,token="allin:20000",add=19950),
             dict(seat=0,street=0,token="fold",add=0)]
    text=op.tendencies(history)
    assert "No exact matches. A broader group has 23 decisions" in text
    assert "The sample does not separate all-ins." in text
    assert "continue" in text.splitlines()[0] and "raise" not in text.splitlines()[0]
    assert "across human players" in text
    for bad in ({"":[0,0,0]}, {"":[1,2,3],"large":{}}, {"":[10**499,2,3]}):
        model.read_text.return_value=json.dumps(bad)
        assert op.tendencies(history)==op.EMPTY

