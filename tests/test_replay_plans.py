"""Compare browser replay choices with legal PokerKit moves on new validation deals."""
import json
from pathlib import Path
import random
import shutil
import subprocess

import pytest

from engine.deal import make_deal
from engine.hand import Hand,V1G
from oracle.clean_data import flop_class,split_for
from riverlab import Match

pytestmark=pytest.mark.skipif(not shutil.which("node"),reason="Node required for browser math")


def browser(items):
    s=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=s[s.index("function wagerChips("):s.index("function fractionPicker(")]
    js+=s[s.index("function reviewTimeline("):s.index("// Score all 21")]
    js+=s[s.index("function replayBounds("):s.index("function startReplay(")]
    js+="""
    const hands=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(hands.map(hand=>reviewTimeline(hand).map(f=>{
      const h=replayBounds(f);
      const sizes=[h.min_to,h.max_to,...fractionTotals(h).map(v=>v.total)];
      const choices=['check','call','fold',...new Set(sizes)].map(m=>replayPlan(f,m)).filter(Boolean);
      for(const bad of [-1,0,h.min_to-1,h.min_to+0.01,h.max_to+1,'200',null]) {
        if(replayPlan(f,bad)) throw Error('Unsafe size');
      }
      return [h.min_to,h.max_to,choices];
    }))));
    """
    output=subprocess.run(["node","-e",js],input=json.dumps(items),text=True,
                          capture_output=True,check=True,timeout=12)
    return json.loads(output.stdout)


def test_replay_against_engine():
    rng=random.Random(202612290917)
    hands,views=[],[]
    for i in range(2000):
        deal=make_deal(202612290917,i)
        if split_for(flop_class("".join(deal.flop)))!="validation":
            continue
        hand=Hand(deal,20000,V1G)
        if not hands:
            path=["raise:19999","call","check","allin:1","call"]
        elif len(hands)==1:
            path=["call","check","bet:103","raise:11000","allin:19900","fold"]
        else:
            path=[]
        for token in path:
            hand.apply(token)
        while not hand.over:
            snap=hand.snapshot(hand.actor)
            b=snap.bounds
            token="call" if b.call_add else "check"
            if b.can_fold and rng.random()<.1:
                token="fold"
            elif b.agg_min_to and rng.random()<.4:
                lo,hi=b.agg_min_to,b.agg_max_to
                total=rng.choice([lo,rng.randint(lo,hi),hi])
                action="allin" if total==hi else "raise" if not hand.street or b.call_add else "bet"
                token=f"{action}:{total}"
            hand.apply(token)
        hands.append(hand)
        views.append(Match(i%2,hand).view())
        if len(hands)==36:
            break
    assert len(hands)==36
    seen=set()
    checked=0
    branched=0
    for index,(hand,frames) in enumerate(zip(hands,browser(views),strict=True)):
        current=Hand(hand.deal,20000,V1G)
        for move,(lo,hi,plans) in zip(hand.history,frames,strict=True):
            snap=current.snapshot(current.actor)
            b=snap.bounds
            assert (lo,hi)==(b.agg_min_to,b.agg_max_to)
            expected={"call","fold"} if b.call_add else {"check"}
            assert {p["token"] for p in plans if ":" not in p["token"]}==expected
            for p in plans:
                token=p["token"]
                seen.add(token.split(":")[0])
                assert p["left"]==snap.stacks[snap.seat]-p["added"]
                if ":" in token:
                    to=int(token.split(":")[1])
                    assert lo<=to<=hi
                    assert p["added"]==to-snap.bets[snap.seat]
                    assert p["reply"]==to-snap.bets[1-snap.seat]
                    assert p["called"]==p["pot"]+p["reply"]<=40000
                else:
                    assert p["added"]==(b.call_add if token=="call" else 0)
                assert p["returned"]==(b.call_add if token=="fold" else 0)
                assert p["pot"]==snap.pot+p["added"]-p["returned"]
                if index<6:
                    branch=Hand(hand.deal,20000,V1G)
                    for earlier in current.history:
                        branch.apply(earlier.token)
                    actual=branch.apply(token)
                    assert p["added"]==actual.add
                    assert p["pot"]==actual.pot_after-p["returned"]
                    if "reply" in p:
                        assert branch.bounds().call_add==p["reply"]
                        assert branch.apply("call").pot_after==p["called"]
                    branched+=1
                checked+=1
            current.apply(move.token)
    assert seen=={"fold","call","check","bet","raise","allin"}
    assert checked>500 and branched>100

