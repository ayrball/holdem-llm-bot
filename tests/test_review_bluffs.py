"""Check public river bluff lessons against the engine ledger before each wager."""
from pathlib import Path
import json
import shutil
import subprocess

import pytest

from engine.deal import make_deal
from engine.hand import Hand, V1G
from oracle.clean_data import flop_class, split_for
from riverlab import Match


@pytest.mark.skipif(not shutil.which("node"), reason="Requires Node")
def test_river_amount_at_risk_and_no_private_cards():
    examples = [
        (300, ["bet:300"]),
        (500, ["check", "bet:1000"]),
        (1200, ["bet:3600"]),
        (600, ["bet:600","raise:1800"]),
        (300, ["bet:300","raise:900","raise:1800"]),
        (3000, ["bet:2000","raise:5000","allin:17000"]),
        (19999, ["allin:1"]),
        (200, ["check","bet:500","raise:1200","raise:2450","allin:19800"]),
    ]
    deals = (make_deal(202612292241,i) for i in range(1000))
    valid = (d for d in deals if split_for(flop_class("".join(d.flop)))=="validation")
    hands, fixtures = [], []
    expected = {"you":[], "opponent":[]}
    for i,(preflop,line) in enumerate(examples):
        game = Hand(next(valid),20000,V1G)
        for move in [f"raise:{preflop}","call","check","check","check","check"]:
            game.apply(move)
        for action in line:
            s = game.snapshot(game.actor)
            wager = game.apply(action)
            if action=="check":
                continue
            hero = (s.seat == i%2)
            result = dict(street=3,seat=s.seat,paid=s.bets[s.seat],total=wager.to,
                          risk=wager.add,pot=s.pot,raise_=s.bounds.call_add>0,
                          allin=wager.add==s.stacks[s.seat],
                          player="Your wager" if hero else "Opponent wager")
            result["raise"] = result.pop("raise_")
            expected["opponent" if hero else "you"].append(result)
        if i < 6:
            fixtures.append(dict(result,player="Example wager"))
        game.apply("fold" if i%2 else "call")
        view = Match(i%2,game).view()
        hands.extend([view,dict(view,pot=view["pot"]+1)])
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script=source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    script+=source[source.index("function endedByFold("):source.index("function replayBounds(")]
    script+=source[source.index("function wagerResponses("):source.index("function filterReplies(")]
    script+=source[source.index("function bluffQuestions("):source.index("function bluffPrompt(")]
    script+="""
    const rows=reviewRows(JSON.parse(require("fs").readFileSync(0,"utf8")),defaultReviewFilters);
    const cards={};
    for (const side of ["you","opponent"]) {
      const {events}=wagerResponses(rows,side);
      cards[side]=bluffQuestions(rows,events);
    }
    console.log(JSON.stringify([bluffExamples(),cards]));
    """
    run = subprocess.run(["node","-e",script],input=json.dumps(hands),text=True,
                         capture_output=True,check=True,timeout=10)
    worked,saved = json.loads(run.stdout)
    assert worked == fixtures
    assert saved == expected
    assert any(q["risk"]==1 for q in saved["opponent"])


@pytest.mark.skipif(not shutil.which("node"), reason="Requires Node")
def test_minimum_wins_and_folds_use_exact_chip_totals():
    # Check every all-in threshold with both 20,000-chip stacks. Also vary the pot
    # for non-all-in bets, including earlier stakes on a re-raise.
    from fractions import Fraction

    cases = [(40000-cost, cost) for cost in range(1,20001)]
    cases.extend([(1800,1500),(650,1300),(601,1),(600,300),(39997,2),(13000,15000)])
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script=source[source.index("function priceTrials("):source.index("function trialPanel(")]
    script+="""
      const inputs=JSON.parse(require("fs").readFileSync(0,"utf8"));
      console.log(JSON.stringify(inputs.map(([pot,cost])=>[10,100,1000].map(n=>{
        const {target,net}=priceTrials(pot,cost,n);
        return [target,net(target-1),net(target),net(0),net(n)];
      }))));
    """
    run=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,
                        capture_output=True,check=True,timeout=15)
    for (pot,cost),rows in zip(cases,json.loads(run.stdout),strict=True):
        price=Fraction(cost,pot+cost)
        for n,(k,short,covered,none,all_won) in zip((10,100,1000),rows,strict=True):
            assert Fraction(k-1,n)<price<=Fraction(k,n)
            assert short<0<=covered and covered-short==pot+cost
            assert (none,all_won)==(-n*cost,n*pot)

