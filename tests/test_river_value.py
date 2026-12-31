"""Check the betting example with explicit call, fold and raise payouts."""
import json
from pathlib import Path
import random
import shutil
import subprocess

import pytest

ROOT=Path(__file__).resolve().parents[1]
pytestmark=pytest.mark.skipif(not shutil.which("node"),reason="Browser math needs Node")


def compute(items, *, threshold=False):
    source=(ROOT/"web/pots.js").read_text(encoding="utf8")
    script=source[source.index("function riverBetTotals("):source.index("// All hands are completed")]
    script+="""
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(r=>{
      try {return riverBetTotals(...r)} catch(e) {return null}
    })));
    """
    if threshold:
        script=script.replace("return riverBetTotals(...r)",
                              "return breakEvenAgainstCalls(r[1],r[2],riverBetTotals(...r))")
    result=subprocess.run(["node","-e",script],input=json.dumps(items),text=True,
                          capture_output=True,check=True,timeout=15)
    return json.loads(result.stdout)


def expected(pot,bet,rates):
    # Independently settle a group of 100 showdowns per opponent response.
    checking=betting=0
    changes={}
    for kind,frequency in (("fold",rates["fold"]),("call",100-rates["fold"]-rates["raise"]),
                           ("raise",rates["raise"])):
        wins=rates["vs"+kind.capitalize()]
        check=wins*pot
        if kind=="fold":
            paid=100*pot
        elif kind=="call":
            paid=wins*(pot+bet)-(100-wins)*bet
        else:
            paid=-100*bet
        checking+=frequency*check
        betting+=frequency*paid
        changes[kind]=frequency*(paid-check)
    return dict(checking=checking,betting=betting,difference=betting-checking,changes=changes)


def test_all_library_amounts_and_mixed_responses():
    rng=random.Random(2912260557)
    positions=json.loads((ROOT/"web/checkbacks.json").read_text(encoding="utf8"))["items"]
    examples=[]
    for h in positions:
        for _ in range(12):
            fold=rng.randrange(101)
            rates=dict(fold=fold,raise_=rng.randrange(101-fold),vsFold=rng.randrange(101),
                       vsCall=rng.randrange(101),vsRaise=rng.randrange(101))
            rates["raise"]=rates.pop("raise_")
            examples.append([h["pot"],h["bet"],rates])
    assert compute(examples)==[expected(*case) for case in examples]


def test_boundary_values_and_invalid_cases():
    zero={"fold":0,"raise":0,"vsFold":0,"vsCall":0,"vsRaise":0}
    cases=[zero,dict(zero,fold=50),dict(zero,fold=100,vsFold=100),
           dict(zero,vsCall=50),dict(zero,vsCall=100),
           {**zero,"raise":100,"vsRaise":100}]
    output=compute([[600,600,r] for r in cases])
    assert [r["difference"] for r in output]==[-6000000,0,0,0,6000000,-12000000]
    bad=[[600,600,{**zero,**fields}] for fields in (
        {"fold":50,"raise":51},{"vsRaise":-1},{"vsCall":0.2},{"fold":True},{"vsFold":125})]
    bad+=[[600,60,zero],[600,19701,zero],[600,19700,{**zero,"raise":1}],[600,600,{}]]
    assert compute(bad)==[None]*len(bad)
    assert compute([[600,19700,zero]])==[expected(600,19700,zero)]


def test_break_even_targets_are_inclusive_only_at_exact_endpoints():
    zero={"fold":0,"raise":0,"vsFold":0,"vsCall":0,"vsRaise":0}
    folds=dict(zero,fold=50)
    raises={**zero,"raise":50}
    cases=[[600,600,folds],[600,600,raises],[600,599,folds],[600,600,{**raises,"vsRaise":1}],
           [10000,10001,folds],[10204,2500,{**zero,"raise":49,"vsRaise":1}],
           [600,600,dict(folds,fold=100)]]
    messages=compute(cases,threshold=True)
    for msg,part in zip(messages,["tie at 0%","tie at 100%","lose every call","win every call",
                                  "under 0.01%","over 99.99%","no calls"],strict=True):
        assert part in msg


def test_estimated_break_even_matches_independent_settlements():
    positions=json.loads((ROOT/"web/checkbacks.json").read_text(encoding="utf8"))["items"]
    cases=[[h["pot"],h["bet"],{"fold":35,"raise":15,"vsFold":100,"vsCall":55,"vsRaise":20}]
           for h in positions]
    for (pot,bet,rates),message in zip(cases,compute(cases,threshold=True),strict=True):
        low=expected(pot,bet,dict(rates,vsCall=0))["difference"]
        high=expected(pot,bet,dict(rates,vsCall=100))["difference"]
        if high<0:
            assert "win every call" in message
        else:
            share=float(message.split("about ")[1].split("%")[0])
            assert abs(share-100*(-low)/(high-low))<=0.005000001


def test_short_stack_cannot_be_raised_and_always_caps_the_bet():
    rates={"fold":35,"raise":0,"vsCall":55,"vsFold":100,"vsRaise":0}
    for bet in (1,99,100,19700):
        pot=40000-2*bet
        cases=[[pot,bet,rates],[pot,bet,{**rates,"raise":1}],[pot,bet+1,rates]]
        assert compute(cases)==[expected(pot,bet,rates),None,None]
    assert compute([[39998,0,rates],[39996,1,rates]])==[None,None]

