"""Compare every remaining card with independent PokerKit showdown results."""
import itertools
from pathlib import Path
import shutil

import pytest

from tests.browser_math import run_js
from pokerkit import StandardHighHand

from engine.cards import CANONICAL_DECK
from engine.deal import make_deal
from engine.hand import Hand,V1G
from riverlab import Match

pytestmark=pytest.mark.skipif(not shutil.which("node"),reason="Browser logic needs Node")


def browser(rows, expression):
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("function endingMatches("):source.index("function sameDeal(")]
    js+=source[source.index("function endedByFold("):source.index("function replayBounds(")]
    js+=source[source.index("function allInStreet("):source.index("function closingCallPanel(")]
    js+="""
    function count(args) {
      const steps=countFinishes(...args);
      let state=steps.next();
      while (!state.done) state=steps.next();
      return state.value;
    }
    const rows=testInput;
    console.log(JSON.stringify("""+expression+"));"
    return run_js(js, rows, timeout=20)


def exact(a,b,board):
    def tally():
        return dict(wins=0,ties=0,losses=0)
    deck=set(CANONICAL_DECK)-set(a+b+board)
    out=dict(**tally(),byCard={c:tally() for c in deck})
    for cards in itertools.combinations(deck,5-len(board)):
        shared="".join(board+list(cards))
        x,y=[StandardHighHand.from_game("".join(pair),shared) for pair in (a,b)]
        kind="wins" if x>y else "ties" if x==y else "losses"
        out[kind]+=1
        for card in cards:
            out["byCard"][card][kind]+=1
    return out


def test_exact_final_cards():
    examples=[
        (["As","Ad"],["Kd","Kh"],["Qh","Jh","Th","Ac"]),
        (["4h","5h"],["Ad","Ah"],["2h","3h","6h","7s"]),
        (["Jd","Jc"],["Ac","5s"],["3s","4h","2c","Kd"]),
        (["2d","3s"],["7c","8c"],["Ah","Ad","Ac","As"]),
    ]
    rows=[(a,b,board[:n]) for a,b,board in examples for n in (3,4)]
    results=browser(rows,"rows.map(count)")
    for (a,b,board),actual in zip(rows,results,strict=True):
        assert actual==exact(a,b,board)
        expected=990 if len(board)==3 else 44
        assert sum(actual[k] for k in ("wins","ties","losses"))==expected
        assert all(sum(r.values())==(44 if expected==990 else 1) for r in actual["byCard"].values())
    assert results[3]["wins"]==44


def test_invalid_inputs():
    a,b,board=["Ac","As"],["Ks","Kd"],["3c","4c","5s"]
    rows=[[a,a,board],[a,b,board[:2]],[a,b,board+["7h","8s"]],
          [a,b,board+["Ac"]],[a,b,board+["QcX"]],[a,None,board]]
    assert browser(rows,"rows.map(x=>{try{count(x);return false}catch(e){return true}})")==[True]*len(rows)


def test_show_only_verified_early_all_ins():
    lines=[
      (["allin:20000","call"],0),
      (["raise:317","call","allin:19683","call"],1),
      (["raise:19999","call","check","check","check","allin:1","call"],2),
      (["call","check","check","check","check","check","allin:19900","call"],None),
      (["call","check","allin:19900","fold"],None),
      (["call","check","bet:500","call","check","check","check","check"],None)]
    rows,expected=[],[]
    for i,(moves,street) in enumerate(lines):
        hand=Hand(make_deal(2912260527,i),20000,V1G)
        for action in moves:
            hand.apply(action)
        for actor in (0,1):
            rows.append(Match(actor,hand).view())
            expected.append(street)
    for bad in [dict(villain=[]),dict(profit=1),dict(pot=1000),dict(review=[dict(action="fold")])]:
        rows.append(dict(rows[0],**bad))
        expected.append(None)
    assert browser(rows,"rows.map(h=>allInStreet(h,reviewTimeline(h)))")==expected


def test_net_result_uses_unrounded_share_and_ties():
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("function allInBalance("):source.index("function setupFinishes(")]
    js+="""
    const tone=x=>'tone', number=String;
    const cases=[[990,0,0,20000],[0,990,0,0],[0,0,44,-20000],
                 [1,42,1,0],[1,42,1,20000],[0,1,43,-20000],[492,2,496,20000]];
    console.log(JSON.stringify(cases.map(([wins,ties,losses,net])=>
      Array.from(allInBalance({wins,ties,losses},net,1).matchAll(/<strong[^>]*>([^<]*)</g),m=>m[1]))));
    """
    values=run_js(js)
    assert values==[
        ["+200 BB","+200 BB","0 BB"],["0 BB","0 BB","0 BB"],
        ["-200 BB","-200 BB","0 BB"],["0 BB","0 BB","0 BB"],
        ["0 BB","+200 BB","+200 BB"],["-195.45 BB","-200 BB","-4.55 BB"],
        ["-0.81 BB","+200 BB","+200.81 BB"],
    ]



def test_price_counts_returns_only_from_the_call_street():
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("function allInPrice("):source.index("function allInPricePanel(")]
    js+="""
    const data=testInput;
    console.log(JSON.stringify(data.map(pair=>allInPrice(...pair))));
    """
    rows,answers=[],[]
    for street,n in [(1,990),(2,44)]:
        for w,t in [(0,0),(0,n),(n,0),(n//4,0),(0,n//2),(9,2)]:
            for cost in (1,9999,10000,10001,19900):
                rows.append([dict(wins=w,ties=t,losses=n-w-t),
                             dict(street=street,call=cost,finalPot=40000,fold=cost-20000)])
                # Net across all finishes, minus the loss from folding each time.
                net=20000*(w-(n-w-t))
                answers.append(dict(n=n,share=(w+t/2)/n,required=cost/40000,margin=net+n*(20000-cost)))
    counts,closing=rows[-1]
    for invalid in [None,dict(closing,street=0),dict(closing,street=1),dict(closing,street=3),
                    dict(closing,fold=-1),dict(closing,finalPot=39800),dict(closing,call=0,fold=-20000)]:
        rows.append([counts,invalid])
        answers.append(None)
    actual=run_js(js, rows)
    assert actual==answers



def test_average_call_changes_are_per_hand_not_per_card():
    from fractions import Fraction
    cases=[
        ["call","check","allin:19900","call"],
        ["raise:301","call","check","check","bet:701","allin:19699","call"],
        ["raise:19999","call","check","check","check","allin:1","call"],
        ["raise:390","call","bet:750","allin:19610","call"],
        ["call","check","check","check","check","check","allin:19900","call"],
        ["allin:20000","call"],
    ]
    rows=[]
    reference={}
    for i,actions in enumerate(cases):
        deal=make_deal(202612290851,i)
        hand=Hand(deal,20000,V1G)
        folded=Hand(deal,20000,V1G)
        for token in actions[:-1]:
            hand.apply(token)
            folded.apply(token)
        seat=hand.actor
        frame=hand.snapshot(seat)
        hand.apply("call")
        folded.apply("fold")
        assert hand.over and folded.over
        good=Match(seat,hand).view()
        if frame.street in (1,2):
            outcomes=exact(list(deal.hole[seat]),list(deal.hole[1-seat]),list(frame.board))
            n=sum(outcomes[k] for k in ("wins","ties","losses"))
            avg=Fraction(20000*(outcomes["wins"]-outcomes["losses"]),n)
            reference[len(rows)]=(hand.payoffs()[seat]-folded.payoffs()[seat],
                                  avg-folded.payoffs()[seat],frame.street,frame.bounds.call_add)
        rows.extend([(good,None),(Match(1-seat,hand).view(),None),
                     (dict(good,pot=39999),None),(dict(good,profit=1),None),
                     (good,[0]),(Match(seat,folded).view(),None)])
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("function endingMatches("):source.index("function sameDeal(")]
    js+=source[source.index("function endedByFold("):source.index("function replayBounds(")]
    js+=source[source.index("function closingCall("):source.index("function closingCallPanel(")]
    js+=source[source.index("function allInPrice("):source.index("function allInPricePanel(")]
    js+="""
      const data=testInput;
      const rows=data.map(([h,matches],index)=>({h,index,frames:reviewTimeline(h),matches}));
      function finish(items) {
        const steps=allInCallAudit(items);
        let result=steps.next();
        while (!result.done) result=steps.next();
        return result.value;
      }
      console.log(JSON.stringify([finish(rows),finish([])]));
    """
    total,empty=run_js(js, rows, timeout=12)
    assert empty==dict(scale=1980,calls=[],actual=0,expected=0,difference=0)
    assert [c["index"] for c in total["calls"]]==list(reference)
    scale=total["scale"]
    for item in total["calls"]:
        net,mean,street,cost=reference[item["index"]]
        assert item==dict(index=item["index"],street=street,call=cost,
                          actual=net*scale,expected=mean*scale,difference=(net-mean)*scale)
    assert total["actual"]==sum(v[0] for v in reference.values())*scale
    assert total["expected"]==sum(v[1] for v in reference.values())*scale
    assert total["difference"]==total["actual"]-total["expected"]



def test_card_changes_sum_to_net_and_average_to_zero():
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("function boardChanges("):source.index("function boardAmount(")]
    js+="""
      const data=testInput;
      const results=data.map(flop=>Object.values(flop.byCard).map(turn=>
        [20000,0,-20000,null].map(profit=>boardChanges(flop,turn,profit))));
      console.log(JSON.stringify(results));
    """
    examples=[
        (["As","Ad"],["Kd","Kh"],["Qh","Jh","Th"]),
        (["Jd","Jc"],["Ac","5s"],["3s","4h","2c"]),
        (["5d","6h"],["5s","6s"],["As","Ah","Ad"]),
    ]
    rows=[exact(*cards) for cards in examples]
    for flop,changes in zip(rows,run_js(js, rows, timeout=10),strict=True):
        assert len(changes)==45
        assert sum(case[0]["turn"] for case in changes)==0
        for outcomes,case in zip(flop["byCard"].values(),changes,strict=True):
            river_total=0
            for item,payoff,kind in zip(case[:3],[20000,0,-20000],["wins","ties","losses"],strict=True):
                assert item["before"]==40000*(flop["wins"]-flop["losses"])
                assert item["after"]==900000*(outcomes["wins"]-outcomes["losses"])
                assert item["before"]+item["turn"]==item["after"]
                assert item["turn"]+item["river"]==item["change"]
                assert item["before"]+item["change"]==payoff*item["scale"]
                river_total+=outcomes[kind]*item["river"]
            assert river_total==0
            assert case[3]["river"] is None and case[3]["change"] is None
            assert case[3]["turn"]==case[0]["turn"]



def test_turn_buckets_match_pokerkit_shares_in_descending_order():
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("function boardChanges("):source.index("function boardAmount(")]
    js+=source[source.index("function rankedTurns("):source.index("function turnMenu(")]
    js+="console.log(JSON.stringify(testInput.map(rankedTurns)));"
    # The second flop locks a royal flush. All 45 turns share one neutral group.
    rows=[exact(["As","Ad"],["Kd","Kh"],["Qh","Jh","Th"]),
          exact(["Ah","Kh"],["Qs","Jd"],["Qh","Jh","Th"])]
    results=run_js(js, rows, timeout=10)
    assert len(results[1])==1 and results[1][0]["turn"]==0
    for flop,groups in zip(rows,results,strict=True):
        assert [g["turn"] for g in groups]==sorted({g["turn"] for g in groups},reverse=True)
        assert sorted(c for g in groups for c in g["cards"])==sorted(flop["byCard"])
        for group in groups:
            for card in group["cards"]:
                counts=flop["byCard"][card]
                assert group["share"]==(counts["wins"]+counts["ties"]/2)/44
                assert group["turn"]==(counts["wins"]-counts["losses"])*900000-(
                    flop["wins"]-flop["losses"])*40000



def test_whole_chip_limits_cover_every_flop_and_turn_share():
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("function priceLimits("):source.index("function priceRangePanel(")]
    js+="""
    const list=[44,990].flatMap(n=>Array.from({length:2*n+1},(_,half)=>
       [n,half,priceLimits(20000*half,n)]));
    console.log(JSON.stringify(list));
    """
    cases=run_js(js, timeout=10)
    assert len(cases)==2070
    for n,half,limits in cases:
        whole,rest=divmod(20000*half,n)
        last=whole if rest else whole-1
        assert limits["call"]==(min(last,19900) if last>0 else None)
        assert limits["equal"]==(whole if rest==0 and 1<=whole<=19900 else None)
        assert limits["fold"]==(whole+1 if whole<19900 else None)

