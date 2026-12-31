"""Rebuild every counterfactual from the original public betting history in PokerKit."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from engine.deal import make_deal
from engine.hand import Hand, V1G

WEB=Path(__file__).resolve().parents[1]/"web"
pytestmark=pytest.mark.skipif(not shutil.which("node"),reason="Browser math needs Node")


def compute(items):
    source=(WEB/"pots.js").read_text(encoding="utf8")
    snippet=source[source.index("function riverTransfers("):source.index("function compareRiverSeats(")]
    snippet+="""
      const data=JSON.parse(require('fs').readFileSync(0,'utf8'));
      console.log(JSON.stringify(data.map(([pot,amounts,first,sign])=>{
        try {return riverTransfers(pot,amounts,first,sign)} catch {return null}
      })));
    """
    result=subprocess.run(["node","-e",snippet],input=json.dumps(items),text=True,
                          capture_output=True,check=True,timeout=10)
    return json.loads(result.stdout)


def test_all_recorded_and_possible_endings():
    bank=json.loads((WEB/"checkbacks.json").read_text())["items"]
    inputs=[]
    for item in bank:
        raise_to=int(item["finish"][1].split(":")[1]) if len(item["finish"])==3 else 0
        amounts=[item["bet"]]+([raise_to] if raise_to else [])
        inputs.append([item["pot"],amounts,1,item["outcomes"]["check"]//(item["pot"]//2)])
    tested=0
    for item,lines in zip(bank,compute(inputs),strict=True):
        deal=make_deal(*map(int,item["key"].split(":")))
        bet=item["finish"][0]
        alternatives={"check":["check"],"fold":[bet,"fold"],"call":[bet,"call"]}
        if len(item["finish"])==3:
            for choice in ("fold","call"):
                alternatives["raise-"+choice]=[bet,item["finish"][1],choice]
        assert [v["key"] for v in lines]==list(alternatives)
        for result in lines:
            hand=Hand(deal,20000,V1G)
            for _,_,token in item["line"]:
                hand.apply(token)
            prior=[20000-s for s in hand.state.stacks]
            added=[0,0]
            for token in alternatives[result["key"]]:
                move=hand.apply(token)
                added[move.seat]+=move.add
            assert hand.over
            assert result["total"]==sum(prior)+2*min(added)
            for seat,v in enumerate(result["sides"]):
                assert v["paid"]==prior[seat] and v["added"]==added[seat]
                assert v["returned"]==max(0,added[seat]-added[1-seat])
                assert v["payout"]==hand.payoffs()[seat]+prior[seat]+min(added)
                assert v["net"]==hand.payoffs()[seat]
                assert v["stack"]==hand.state.stacks[seat]
            tested+=1
    assert tested==391


def test_short_raises_unmatched_chips_and_bad_amounts():
    lines=compute([[39600,[150,200],1,0],[39998,[1],1,-1],[500,[150,299],1,1],[500,[150,19751],1,1],
                   [200,[99],1,-1],[500,[0],1,1],[501,[150],1,1],[500,[150],1,2]])
    assert lines[0][3]["sides"][0]["returned"]==50
    assert lines[0][4]["sides"][0]["stack"]==20000
    assert lines[1][-1]["sides"][0]["stack"]==40000
    assert lines[2:]==[None]*6



def test_either_seat_can_open_and_face_several_raises():
    # Independent validation deals, including a split and an odd preflop raise.
    cases=[(first,idx,sign) for first in (0,1) for idx,sign in ((0,-1),(4,1),(66,0))]
    amounts=[101,271,999,12000,19747]  # final all-in is less than a full raise
    ledgers=compute([[506,amounts,first,sign] for first,_,sign in cases])
    for (first,idx,sign),ledger in zip(cases,ledgers,strict=True):
        start=["raise:253","call"]+["check"]*(4+first)
        path=[]
        moves={"check":["check"]} if first else {}
        for i,total in enumerate(amounts):
            verb="allin" if total==19747 else "raise" if i else "bet"
            path.append(f"{verb}:{total}")
            prefix="" if not i else "raise-" if i==1 else f"raise{i}-"
            for end in ("fold","call"):
                moves[prefix+end]=path+[end]
        assert [row["key"] for row in ledger]==list(moves)
        for row in ledger:
            hand=Hand(make_deal(202612290838,idx),20000,V1G)
            for move in start+moves[row["key"]]:
                hand.apply(move)
            assert hand.over
            assert list(hand.state.stacks)==[s["stack"] for s in row["sides"]]
            assert list(hand.payoffs())==[s["net"] for s in row["sides"]]
            if row["key"].endswith("call"):
                assert hand.payoffs()[1]==sign*row["total"]//2
            assert sum(s["payout"] for s in row["sides"])==row["total"]

