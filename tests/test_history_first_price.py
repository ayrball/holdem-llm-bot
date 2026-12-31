"""Validate the first large wager against independent PokerKit branches."""
import pytest

from tests.browser_math import run_js

from engine.deal import make_deal
from engine.hand import Hand, V1G
from eval.history_first_price import first_price, collect, report
from oracle.clean_data import flop_class, split_for


def play(index, path):
    deal = make_deal(202612290910, index)
    assert split_for(flop_class("".join(deal.flop))) == "validation"
    hand = Hand(deal, 20000, V1G)
    expected = {}
    prefix = []
    for action in path.split("/"):
        seat = hand.actor
        state = hand.snapshot(seat)
        cost = state.bounds.call_add
        if seat not in expected and cost and state.street and state.pot + cost >= 2000:
            alternative = Hand(deal, 20000, V1G)
            for token in prefix:
                alternative.apply(token)
            alternative.apply("fold")
            assert alternative.over
            expected[seat] = (("none","flop","turn","river")[state.street],
                              alternative.payoffs()[seat], action)
        prefix.append(action)
        hand.apply(action)
    assert hand.over
    rows = []
    for seat, net in enumerate(hand.payoffs()):
        row = dict(actions=path, deal=deal.deal_key, seat=seat, chips=net)
        street, stats = first_price(row)
        group, folded, reply = expected.get(seat, ("none", net, None))
        assert street == group
        assert stats["net"] == net
        assert stats["baseline"] == folded
        assert stats["change"] == net-folded
        if reply:
            assert stats[reply if reply in ("call","fold") else "raise"] == 1
        rows.append(row)
    return rows


@pytest.mark.parametrize("index,path", [
    (2, "allin:20000/call"),
    (5, "raise:250/call/bet:749/fold"),
    (14, "raise:250/call/bet:750/fold"),
    (26, "call/check/check/bet:900/raise:1800/call/check/bet:700/call/allin:17400/fold"),
    (27, "raise:250/call/bet:749/call/bet:100/call/check/bet:800/call"),
    (74, "raise:19999/call/check/check/check/check/allin:1/call"),
    (75, "call/check/check/check/bet:300/allin:19900/fold"),
    (77, "raise:250/call/check/check/check/check/check/bet:750/allin:19750/call"),
    (84, "raise:250/call/bet:100/call/bet:100/call/check/check"),
    (87, "raise:875/call/check/check/check/allin:19125/call"),
])
def test_price_boundaries_and_later_raises(index, path):
    play(index, path)


def test_paired_change_and_baseline():
    left = play(88, "raise:250/call/bet:750/fold")
    right = play(88, "raise:250/call/bet:750/call/check/check/check/check")
    # Only one seat is considered here, repeated to test the accounting identity.
    blocks = {"adaptive": [collect([left[1]]*200)], "large": [collect([right[1]]*200)]}
    delta = right[1]["chips"] - left[1]["chips"]
    result = report(blocks, [0], dict(paired_hands=200, bb100=delta, interval95=None))
    assert result["faced"]["delta"]["change"]["bb100"] == delta
    assert result["faced"]["delta"]["baseline"]["bb100"] == 0
    assert result["flop"]["adaptive"]["fold"] == result["flop"]["large"]["call"] == 200
    with pytest.raises(ValueError, match="Paired"):
        report(blocks, [0], dict(paired_hands=200, bb100=delta+1, interval95=None))


def test_inconsistent_chips_and_incomplete_history():
    record = play(121, "raise:250/call/bet:750/fold")[1]
    with pytest.raises(ValueError, match="payoff"):
        first_price(dict(record, chips=-251))
    with pytest.raises(ValueError, match="Invalid hand"):
        first_price(dict(record, actions=record["actions"]+"/call"))
    with pytest.raises(ValueError, match="Incomplete"):
        collect([record])



def test_browser_and_history_agree_on_first_large_price():
    from pathlib import Path
    import shutil

    from riverlab import Match

    if not shutil.which("node"):
        pytest.skip("Browser math needs Node")
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js = source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    js += source[source.index("function endedByFold("):source.index("function replayBounds(")]
    js += source[source.index("function firstWagers("):source.index("function firstWagerSummary(")]
    js += """
      const data=testInput;
      const rows=reviewRows(data,defaultReviewFilters);
      console.log(JSON.stringify(firstWagers(rows,2000).map(
        r=>[r.index,r.street,r.matches[0],r.reply,r.net,r.fold,r.change])));
    """
    views, expected = [], []
    for index,path in [
        (124,"raise:250/call/bet:749/fold"),
        (138,"raise:250/call/bet:750/raise:1600/allin:19750/call"),
        (84,"raise:250/call/check/check/check/bet:750/call/bet:2100/fold"),
        (87,"raise:19999/call/check/check/check/check/check/allin:1/call"),
        (5,"allin:20000/call"),
    ]:
        rows = play(index,path)
        hand = Hand(make_deal(202612290910,index),20000,V1G)
        steps = {}
        for step,token in enumerate(path.split("/")):
            snap = hand.snapshot(hand.actor)
            if snap.street and snap.bounds.call_add and snap.pot+snap.bounds.call_add>=2000:
                steps.setdefault(hand.actor, (step,token))
            hand.apply(token)
        for seat,row in enumerate(rows):
            group, stats = first_price(row)
            view = Match(seat,hand).view()
            if group!="none":
                step,token = steps[seat]
                reply=token.title() if token in ("call","fold") else "Raise"
                expected.append([len(views),("none","flop","turn","river").index(group),step,
                                 reply,stats["net"],stats["baseline"],stats["change"]])
            views.extend((view,dict(view,pot=1),dict(view,profit=1)))
    assert run_js(js, views, timeout=10)==expected



def test_dashboard_checks_each_street_and_pair():
    from copy import deepcopy
    from eval.history_first_price_view import validate

    left = play(88, "raise:250/call/bet:750/fold")
    right = play(88, "raise:250/call/bet:750/call/check/check/check/check")
    samples = {"adaptive": [collect(left*100)]*10, "large": [collect(right*100)]*10}
    reference = dict(paired_hands=2000, bb100=0, interval95=[0,0])
    data = report(samples,range(10),reference)
    validate(data,reference)
    for path,bad in [
        (("hands",), 1800),
        (("flop","large","hands"), 999),
        (("turn","adaptive","call"), -1),
        (("faced","large","raise_change"), 2),
        (("all","delta","net","bb100"), 0.1),
        (("all","large","change","chips"), -1),
        (("faced","delta","change","interval95"), [1,0]),
        (("flop","large","baseline","interval95"), [float("nan"),100]),
    ]:
        copy = deepcopy(data)
        item = copy
        for key in path[:-1]:
            item = item[key]
        item[path[-1]] = bad
        with pytest.raises(ValueError):
            validate(copy,reference)



def test_extra_loss_split_on_independent_deals():
    from pathlib import Path
    import shutil
    from riverlab import Match

    if not shutil.which("node"):
        pytest.skip("Browser math needs Node")
    paths = [
        "raise:250/call/bet:750/fold",
        "raise:250/call/bet:750/call/bet:1200/fold",
        "raise:250/call/bet:750/raise:1600/allin:19750/fold",
        "raise:250/call/bet:750/raise:1600/allin:19750/call",
        "raise:250/call/check/bet:750/raise:1600/raise:4400/call/check/bet:5500/fold",
        "raise:250/raise:900/call/bet:600/call/check/bet:1000/raise:3000/fold",
        "raise:250/call/check/check/check/check/check/allin:19750/call",
    ]
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    js+=source[source.index("function endedByFold("):source.index("function replayBounds(")]
    js+=source[source.index("function firstWagers("):source.index("function firstWagerSummary(")]
    js+="""
    const rows=reviewRows(testInput,defaultReviewFilters);
    const losses=lossPayments(firstWagers(rows,2000));
    console.log(JSON.stringify(losses.map(r=>[r.entry.index,r.call,r.raise,r.later,r.total,
        r.payments.map(p=>p.step)])));
    """
    expected,views=[],[]
    index=0
    for line in paths:
        while True:
            index+=1
            deal=make_deal(2912260948,index)
            if split_for(flop_class("".join(deal.flop)))=="validation":
                break
        game=Hand(deal,20000,V1G)
        first={}
        payments=[[],[]]
        for i,move in enumerate(line.split("/")):
            seat=game.actor
            snap=game.snapshot(seat)
            price=snap.bounds.call_add
            if snap.street and price and price+snap.pot>=2000:
                first.setdefault(seat,(price,snap.stacks[seat]))
            actual=game.apply(move)
            if seat in first and actual.add:
                payments[seat].append(i)
        for seat,net in enumerate(game.payoffs()):
            view=Match(seat,game).view()
            if seat in first and payments[seat] and net<0:
                price,stack=first[seat]
                risk=stack-(20000+net)
                first_paid=view["history"][payments[seat][0]]["add"]
                expected.append([len(views),price,first_paid-price,risk-first_paid,risk,payments[seat]])
            views.extend((view,dict(view,pot=1),dict(view,profit=1)))
    assert any(r[2] for r in expected) and any(r[3] for r in expected)
    assert run_js(js, views, timeout=10)==sorted(expected,key=lambda r:-r[4])


def test_browser_next_wager_matches_the_second_fold_branch():
    import shutil
    from pathlib import Path
    from riverlab import Match

    if not shutil.which("node"):
        pytest.skip("Browser math needs Node")
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    js+=source[source.index("function endedByFold("):source.index("function replayBounds(")]
    js+=source[source.index("function firstWagers("):source.index("function firstWagerSummary(")]
    js+="""
    const views=testInput;
    const rows=firstWagers(reviewRows(views,defaultReviewFilters),2000);
    const keep=firstWagers(reviewRows(views,{...defaultReviewFilters,street:'1'}),2000);
    function pack(items,timing='all') {
      return wagerTiming(secondWagers(items),timing).map(r=>[r.index,r.matches[0],r.firstStreet,r.street,
                                          r.call,r.between,r.fold,r.change]);
    }
    console.log(JSON.stringify([pack(rows),pack(keep),pack(rows,"same"),pack(rows,"later"),pack(rows,"bad")]));
    """
    lines=[
        "raise:250/call/bet:750/fold",
        "raise:250/call/bet:749/call/bet:1000/fold",
        "raise:250/call/bet:750/call/bet:1000/call/bet:2000/fold",
        "raise:250/call/bet:750/raise:1500/raise:4500/call/check/bet:5000/fold",
        "raise:250/call/bet:750/raise:1500/allin:19750/call",
        "raise:250/call/check/check/check/bet:750/call/bet:2100/fold",
        "raise:250/raise:900/call/bet:600/call/check/bet:1000/raise:3000/fold",
    ]
    from eval.history_second_price import followup
    views, expected = [], []
    index=0
    for line in lines:
        while True:
            index+=1
            deal=make_deal(2912261003,index)
            if split_for(flop_class("".join(deal.flop)))=="validation":
                break
        hand=Hand(deal,20000,V1G)
        hits=[[],[]]
        actions=line.split("/")
        for i,token in enumerate(actions):
            seat=hand.actor
            snap=hand.snapshot(seat)
            call=snap.bounds.call_add
            if snap.street and call and snap.pot+call>=2000:
                fork=Hand(deal,20000,V1G)
                for earlier in actions[:i]:
                    fork.apply(earlier)
                fork.apply("fold")
                hits[seat].append((i,snap.street,call,fork.payoffs()[seat]))
            hand.apply(token)
        for seat,events in enumerate(hits):
            item=followup(dict(actions=line,deal=deal.deal_key,seat=seat,chips=hand.payoffs()[seat]))
            if not events:
                assert item is None
            elif len(events)==1:
                assert item[0]=="once"
            else:
                kind,numbers=item
                assert kind==("same" if events[0][1]==events[1][1] else "later")
                assert numbers["fold_here"]==events[1][3]
                assert numbers["between"]==events[0][3]-events[1][3]
                assert numbers["second"]==hand.payoffs()[seat]-events[1][3]
            if len(events)>1:
                step,street,call,fold=events[1]
                expected.append([len(views),step,events[0][1],street,call,
                                 events[0][3]-fold,fold,hand.payoffs()[seat]-fold])
            h=Match(seat,hand).view()
            views.extend([h,dict(h,pot=1),dict(h,profit=1)])
    assert any(e[2]==e[3] for e in expected) and any(e[2]!=e[3] for e in expected)
    assert run_js(js, views, timeout=10)==[expected,[e for e in expected if e[2]==1],
                                       [e for e in expected if e[2]==e[3]],
                                       [e for e in expected if e[2]<e[3]],[]]


def test_followup_block_matches_first_price_totals():
    from eval.history_second_price import collect as next_block, report as next_report, followup

    hand=play(138,"raise:250/call/bet:750/raise:1600/allin:19750/call")
    rows=hand*100
    blocks={arm:[next_block(rows)] for arm in ("adaptive","large")}
    ref=report({arm:[collect(rows)] for arm in blocks},[0],dict(paired_hands=200,bb100=0,interval95=None))
    result=next_report(blocks,[0],ref)
    assert result["same"]["large"]["call"]==100
    assert result["later"]["large"]["hands"]==0
    assert result["once"]["adaptive"]["hands"]==100
    assert result["twice"]["delta"]["second"]["chips"]==0
    with pytest.raises(ValueError,match="Unverified"):
        followup(dict(hand[1],chips=1))
    with pytest.raises(ValueError,match="Incomplete"):
        next_block(rows[:2])
    with pytest.raises(ValueError,match="scope"):
        next_report(blocks,[],ref)
    blocks["large"][0]["twice"]["between"]+=1
    with pytest.raises(ValueError,match="follow-up"):
        next_report(blocks,[0],ref)


def test_second_wager_panel():
    from copy import deepcopy
    from eval.history_first_price_view import bounds
    from eval.history_second_price import collect as next_block, report as next_report
    from eval.history_second_price_view import next_panel, validate_next

    rows=play(138,"raise:250/call/bet:750/raise:1600/allin:19750/call")*100
    blocks={arm:[next_block(rows)]*10 for arm in ("adaptive","large")}
    ref=report({arm:[collect(rows)]*10 for arm in blocks},range(10),
               dict(paired_hands=2000,bb100=0,interval95=[0,0]))
    data=next_report(blocks,range(10),ref)
    validate_next(data,ref,bounds)
    assert not next_panel(None,"adaptive",bounds)
    assert "1,000 second decisions" in next_panel(data,"large",bounds)
    for group,arm,key,field,value in [
        ("same","adaptive","second","chips",500),
        ("later","delta","second","bb100",False),
        ("twice","large","net","interval95",[3,2]),
        ("twice","adaptive","fold",None,10),
        ("same","adaptive","hands",None,1.25),
        ("once","large","hands",None,10),
    ]:
        changed=deepcopy(data)
        item=changed[group][arm]
        if field:
            item[key][field]=value
        else:
            item[key]=value
        with pytest.raises(ValueError):
            validate_next(changed,ref,bounds)
