"""Check archive payment splits against independently played validation deals."""
from copy import deepcopy

import pytest

from engine.deal import make_deal
from engine.hand import Hand,V1G
from eval import history_first_price as first
from eval.history_payments import collect, payments, report
from oracle.clean_data import flop_class, split_for


def deals():
    for index in range(5000):
        deal = make_deal(2912260952, index)
        if split_for(flop_class("".join(deal.flop))) == "validation":
            yield deal


def play(deal, actions):
    h = Hand(deal, 20000, V1G)
    first_price = {}
    paid = [[], []]
    for token in actions.split("/"):
        seat = h.actor
        snap = h.snapshot(seat)
        call = snap.bounds.call_add
        if call and snap.street and snap.pot+call >= 2000:
            first_price.setdefault(seat, (call, snap.stacks[seat]))
        move = h.apply(token)
        if seat in first_price:
            paid[seat].append(move.add)
    assert h.over
    for seat, net in enumerate(h.payoffs()):
        row = dict(actions=actions, deal=deal.deal_key, seat=seat, chips=net)
        item = payments(row)
        if not paid[seat] or not paid[seat][0]:
            assert item is None
            continue
        reply, stats = item
        price, stack = first_price[seat]
        delta = net+20000-stack
        assert reply == ("call" if price==paid[seat][0] else "raise")
        assert stats["gain"] == max(0,delta)
        assert stats["loss"] == max(0,-delta)
        if delta < 0:
            assert stats["price"] == price
            assert stats["extra"] == paid[seat][0]-price
            assert stats["later"] == sum(paid[seat][1:])
        yield row


@pytest.mark.parametrize("line",[
    "raise:250/call/bet:749/fold",
    "raise:250/call/bet:750/raise:1500/fold",
    "raise:250/call/bet:750/raise:1500/raise:4500/call/check/bet:5000/fold",
    "raise:250/call/bet:750/raise:1500/allin:19750/call",
    "raise:250/call/bet:750/call/bet:2100/call/check/bet:7900/fold",
    "raise:250/call/check/check/check/check/bet:900/raise:3400/call",
    "raise:19999/call/check/check/check/check/check/allin:1/call",
])
def test_price_split(line):
    generator = deals()
    for _ in range(14):
        list(play(next(generator), line))


def test_reconcile_and_reject_changed_groups():
    call, _ = list(play(next(deals()),"raise:250/call/bet:750/raise:1500/raise:4500/call/check/bet:5000/fold"))
    rows = [call]*200
    blocks = {arm:[collect(rows)] for arm in ("adaptive","large")}
    reference = first.report({arm:[first.collect(rows)] for arm in blocks},
                             [0],dict(paired_hands=200,bb100=0,interval95=None))
    result = report(blocks,[0],reference)
    assert result["both"]["delta"]["change"]["chips"] == 0
    changed = deepcopy(blocks)
    changed["large"][0]["both"]["later"] += 1
    with pytest.raises(ValueError,match="block accounting"):
        report(changed,[0],reference)
    with pytest.raises(ValueError,match="Unverified"):
        payments(dict(call,chips=call["chips"]+1))
    reference["faced"]["adaptive"]["raise_change"]+=1
    with pytest.raises(ValueError,match="report changed"):
        report(blocks,[0],reference)


def test_payment_panel_rejects_changed_costs_and_intervals():
    from eval.history_first_price_view import bounds
    from eval.history_payment_view import breakdown, check_breakdown

    hand, _ = list(play(next(deals()),"raise:250/call/bet:750/raise:1500/raise:4500/call/check/bet:5000/fold"))
    rows=[hand]*200
    samples={arm:[collect(rows)]*10 for arm in ("adaptive","large")}
    ref=first.report({arm:[first.collect(rows)]*10 for arm in samples},range(10),
                     dict(paired_hands=2000,bb100=0,interval95=[0,0]))
    data=report(samples,range(10),ref)
    check_breakdown(data,ref,bounds)
    assert "Where losses grew" in breakdown(data,"large")
    assert not breakdown(None,"large")
    for group,arm,key,field in [
        ("both","large","change","interval95"),
        ("raise","adaptive","price","chips"),
        ("call","large","extra","bb100"),
        ("raise","delta","later","chips"),
    ]:
        changed=deepcopy(data)
        changed[group][arm][key][field]=[-3,4] if field=="interval95" else 123
        with pytest.raises(ValueError):
            check_breakdown(changed,ref,bounds)
    data["both"]["large"]["paid_later"]=-1
    with pytest.raises(ValueError):
        check_breakdown(data,ref,bounds)
