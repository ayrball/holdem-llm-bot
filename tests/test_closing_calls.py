"""Check the value of a closing call against a second PokerKit branch that folds."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from engine.deal import make_deal
from engine.hand import Hand, V1G
from riverlab import Match

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Browser logic needs Node")


def browser(rows, expression):
    app = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic = app[app.index("function targetsWager("):app.index("function sameDeal(")]
    logic += app[app.index("function endedByFold("):app.index("function startReplay(")]
    logic += app[app.index("function closingCall("):app.index("function closingCallPanel(")]
    result = subprocess.run(["node","-e",logic+"""
      const rows=JSON.parse(require("fs").readFileSync(0,"utf8"));
      console.log(JSON.stringify("""+expression+"));"], input=json.dumps(rows),
      text=True, capture_output=True, check=True, timeout=15)
    return json.loads(result.stdout)


def branch(i, moves):
    deal = make_deal(2912260523, i)
    played, folded = (Hand(deal,20000,V1G) for _ in range(2))
    for action in moves:
        played.apply(action)
        folded.apply(action)
    seat = played.actor
    price = played.snapshot(seat)
    played.apply("call")
    folded.apply("fold")
    assert played.over and folded.over
    fold = folded.payoffs()[seat]
    actual = played.payoffs()[seat]
    view = Match(seat,played).view()
    return view, Match(1-seat,played).view(), Match(seat,folded).view(), dict(
        street=price.street, call=price.bounds.call_add, finalPot=view["pot"],
        fold=fold, net=actual, change=actual-fold)


def test_call_and_fold_on_identical_deals():
    lines = [
        ["allin:20000"],
        ["raise:19999","call","allin:1"],
        ["call","check","check","bet:500","call","check","allin:19400"],
        ["raise:250","call","check","check","check","check","bet:500"],
        ["raise:317","call","check","check","check","check","check","bet:100"],
        ["call","check","check","check","check","check","bet:200","raise:500"],
    ]
    rows, expected = [], []
    for i in range(120):
        a,b,c,d = branch(i, lines[i%len(lines)])
        rows.extend([a,b,c])
        expected.extend([d,None,None])
    assert {v["street"] for v in expected if v} == set(range(4))
    assert {v["net"]>0 for v in expected if v} == {True,False}
    assert any(v and v["net"]==0 and v["change"]>0 for v in expected)
    assert browser(rows,"rows.map(h=>closingCall(h,reviewTimeline(h)))") == expected


def test_damaged_or_out_of_scope_hands():
    h,_,_,_ = branch(1001, ["allin:20000"])
    rows = [dict(h,**bad) for bad in (
        dict(profit=h["profit"]+1), dict(over=False), dict(villain=h["hole"]), dict(pot=39990),
        dict(review=[{"action":"fold"}]), dict(history=[]), dict(villain=[]))]
    assert browser(rows,"rows.map(h=>closingCall(h,reviewTimeline(h)))") == [None]*len(rows)
    assert browser([h],"closingCall(rows[0],reviewTimeline(rows[0]),[0])") is None


def test_call_groups_and_decision_filters():
    # A 600 chip pot reaches the river. 200 costs 20%, 600 costs one third.
    rows = []
    for i, amount in enumerate([199,200,599,600,601,19700]):
        prefix = ["raise:300","call","check","check","check","check"]
        wager = f"bet:{amount}" if amount<19700 else "allin:19700"
        rows.append(branch(1200+i, prefix+[wager])[0])
    # The same player calls on the flop and again on the river.
    rows.append(branch(1250, ["call","check","bet:300","call","check","check","bet:500"])[0])
    rows.append(dict(rows[-1],profit=999))
    script = """[{}, {street:"1"}, {street:"3",cost:"5"}, {wager:"allin"}, {response:"raise"},
        {minimum:"20"},{order:"size"}].map(extra=>{
        const q=reviewRows(rows,{result:'all',minimum:'0',order:'recent',ending:'any',
          street:'any',cost:'0',wager:'any',response:'any',...extra});
        return Object.values(closingGroups(q)).map(a=>a.map(r=>r.index));
    })"""
    assert browser(rows,script) == [
        [[0],[1,2,6],[3,4,5]],
        [[],[],[]],
        [[],[2,6],[3,4,5]],
        [[],[],[5]],
        [[],[],[]],
        [[],[],[5]],
        [[0],[6,2,1],[5,4,3]],
    ]


def opening_branch(i, ending, start=300):
    deal=make_deal(2912260613,i)
    played,checked=(Hand(deal,20000,V1G) for _ in range(2))
    for move in (f"raise:{start}","call","check","check","check","check","check"):
        played.apply(move)
        checked.apply(move)
    checked.apply("check")
    for action in ending:
        played.apply(action)
    assert checked.over and played.over
    net=played.payoffs()[1]
    check=checked.payoffs()[1] if ending[-1]!="fold" else None
    expected=dict(pot=2*start,bet=int(ending[0].split(":")[1]),net=net,raised=len(ending)>2,
                  check=check,change=None if check is None else net-check)
    return (Match(1,played).view(),Match(0,played).view(),Match(1,checked).view(),expected)


def test_river_opening_against_actual_check_in_pokerkit():
    lines=[
        ["bet:180","call"],["bet:100","fold"],["allin:19700","call"],
        ["allin:19700","fold"],["bet:200","raise:600","call"],
        ["bet:250","raise:700","fold"],["bet:200","raise:600","raise:2000","call"],
        ["bet:600","raise:1200","allin:19700","fold"],["bet:19699","allin:19700","call"]]
    rows,expected=[],[]
    for i in range(180):
        a,b,c,d=opening_branch(i,lines[i%len(lines)])
        rows.extend([a,b,c])
        expected.extend([d,None,None])
    a,_,_,d=opening_branch(250,["allin:1","call"],19999)
    rows.append(a)
    expected.append(d)
    assert {v["check"] for v in expected if v} >= {None,-300,0,300}
    assert browser(rows,"rows.map(h=>riverOpening(h,reviewTimeline(h)))")==expected


def test_river_opening_never_uses_folded_cards_or_corrupt_shows():
    folded,_,_,expected=opening_branch(311,["bet:100","raise:200","fold"])
    seen,_,_,_=opening_branch(311,["bet:100","raise:200","call"])
    rows=[dict(folded,villain=seen["villain"]),dict(folded,villain=folded["hole"])]
    bad=[dict(seen,**change) for change in [dict(over=False),dict(pot=1),dict(profit=1),
         dict(villain=[]),dict(villain=seen["hole"]),dict(review=[dict(action="fold")])]]
    bad.extend([dict(folded,profit=0),dict(folded,board=["2h"]*5)])
    assert browser(rows+bad,"rows.map(h=>riverOpening(h,reviewTimeline(h)))")==[expected,expected]+[None]*len(bad)


def test_possible_checks_match_every_public_holding():
    from itertools import combinations
    from pokerkit import StandardHighHand
    from engine.cards import CANONICAL_DECK
    rows=[["2d3d","TsJsQsKsAs"],["AsKs","QsJsTs4c8h"],["2c3s","4h7d8c9cTh"]]
    for i in range(6):
        deal=make_deal(2912260615,i)
        rows.append(["".join(deal.hole[1]),"".join(deal.deck[4:9])])
    expected=[]
    to_cards=lambda value:[value[i:i+2] for i in range(0,len(value),2)]
    for hole,board in rows:
        known=set(to_cards(hole+board))
        own=StandardHighHand.from_game(hole,board)
        signs=set()
        for pair in combinations(set(CANONICAL_DECK)-known,2):
            rival=StandardHighHand.from_game("".join(pair),board)
            signs.add(int(own>rival)-int(own<rival))
        expected.append(sorted(signs,reverse=True))
    assert expected[:2]==[[0],[1]]
    cards=[[to_cards(hole),to_cards(board)] for hole,board in rows]
    assert browser(cards,"rows.map(([hole,board])=>possibleChecks(hole,board))")==expected


def test_opening_groups_preserve_indices_and_exclude_earlier_wagers():
    endings=[["bet:100","call"],["bet:100","raise:500","call"],["bet:100","fold"],
             ["allin:19700","call"],["bet:200","raise:1200","fold"]]
    hands=[opening_branch(420+i,moves)[0] for i,moves in enumerate(endings)]
    hands.append(dict(hands[2],profit=-1))
    script="""[{}, {street:"0"}, {street:"3"}, {wager:"raise",response:"call"},
       {response:"fold"}, {cost:"10"}, {order:"size"},{ending:"showdown"}].map(extra=>{
       const data=reviewRows(rows,{result:'all',minimum:'0',order:'recent',ending:'any',
           street:'any',cost:'0',wager:'any',response:'any',...extra});
       return Object.values(openingGroups(data)).map(a=>a.map(r=>r.index));
    })"""
    assert browser(hands,script)==[
        [[0,3],[1],[2,4]], [[],[],[]], [[],[1],[4]], [[],[1],[]],
        [[],[],[4]], [[],[],[4]], [[3,0],[1],[4,2]], [[0,3],[1],[]]]


def test_half_pot_example_cannot_exceed_remaining_stack():
    frames=[]
    for i,start in enumerate((200,300,9999,10000,10001,19999)):
        wager=f"allin:{20000-start}"
        played,other,checked,_=opening_branch(501+i,[wager,"call"],start)
        frames.extend([played,other,checked])
    bad=[dict(checked,**change) for change in [dict(pot=0),dict(villain=[]),dict(profit=1),dict(seat=0)]]
    examples=browser(frames+bad,"rows.map(h=>checkedRiverExample(h,reviewTimeline(h)))")
    assert examples==[x for p in (200,300,9999,10000,10001,19999)
                      for x in (None,None,dict(pot=2*p,bet=min(20000-p,p)))]+[None]*len(bad)



def test_saved_all_in_prices_hide_later_cards_and_respect_filters():
    questions,expected=[],[]
    for i,moves in enumerate([
        ["allin:20000"],
        ["raise:19999","call","allin:1"],
        ["call","check","check","bet:500","call","check","allin:19400"],
        ["call","check","bet:500","allin:19900"],
        ["call","check","check","check","check","check","allin:19900"],
    ]):
        caller,shover,folded,cost=branch(2000+i,moves)
        for h in (caller,shover,folded,dict(caller,villain=[]),dict(caller,profit=1),
                  dict(caller,hole=caller["hole"][::-1],villain=caller["villain"][::-1])):
            questions.append({"h":h,"matches":None})
        if cost["street"] in (1,2):
            codes=" ".join(caller["hole"]+caller["villain"]+caller["board"][:2+cost["street"]])
            expected.append([codes,None,cost["call"]])
    expression="savedAllInPrices(rows.map(r=>({...r,frames:reviewTimeline(r.h)})))"
    assert browser(questions,expression)==expected
    assert browser([dict(q,matches=[1]) for q in questions],expression)==[]

