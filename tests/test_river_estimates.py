"""Verify river estimate feedback using separate integer chip arithmetic."""
from pathlib import Path
import json
import shutil
import subprocess

import pytest

WEB=Path(__file__).resolve().parents[1]/"web"
pytestmark=pytest.mark.skipif(not shutil.which("node"),reason="Browser checks need Node")


def run(data,script):
    source=(WEB/"pots.js").read_text(encoding="utf8")
    logic=source[source.index("function reviewEstimate("):source.index("// All hands are completed")]
    logic+="const data=JSON.parse(require('fs').readFileSync(0,'utf8'));"+script
    result=subprocess.run(["node","-e",logic],input=json.dumps(data),text=True,
                          capture_output=True,timeout=15,check=True)
    return json.loads(result.stdout)


def test_estimate_for_each_call_and_fold():
    hands=json.loads((WEB/"pots.json").read_text())["items"]
    cases=[]
    for h in hands:
        price=1000*h["call"]//(h["pot"]+h["call"])
        for prediction in (0,price-1,price,price+1,1000):
            for move in ("fold","call"):
                cases.append([h,prediction,move])
    values=run(cases,"console.log(JSON.stringify(data.map(args=>reviewEstimate(...args))))")
    seen=set()
    for (h,ticks,action),result in zip(cases,values,strict=True):
        pot=h["pot"]+h["call"]
        # The call result is a net from an equal investment of half the final pot.
        actual=(h["outcomes"]["call"]+pot//2)*1000//pot
        assert actual in (0,500,1000)
        seen.add(actual)
        call=ticks*pot
        fold=1000*h["call"]
        better="call" if call>fold else "fold" if fold>call else "either"
        assert result==dict(ticks=ticks,actual=actual,preferred=better,move=action,
                           consistent=better in ("either",action))
    assert seen=={0,500,1000}


def test_exact_indifference_and_invalid_input():
    data=dict(pot=3000,call=1000,outcomes=dict(call=0))
    values=run(data,"""
      const choices=[[250,"fold"],[250,"call"],[-1,"call"],[1001,"fold"],[.5,"fold"],[5,"check"]];
      console.log(JSON.stringify(choices.map(args=>{
        try {return reviewEstimate(data,...args)} catch {return null}
      })));
    """)
    assert all(v["preferred"]=="either" and v["consistent"] for v in values[:2])
    assert values[2:]==[None]*4



def test_all_bin_boundaries_and_zero_cases():
    rows=[[0,0],[249,500],[250,1000],[499,500],[500,1000],[749,0],[750,500],[1000,1000]]
    empty, summary=run(rows,"""
      const entries=data.map(([ticks,actual],i)=>({
        ticks,actual,preferred:i===1?"either":"fold",consistent:i<5
      }));
      console.log(JSON.stringify([estimateSummary([]),estimateSummary(entries)]));
    """)
    assert empty==dict(all=None,bins=[None]*4)
    assert summary["all"]["matched"]==5
    assert summary["all"]["indifferent"]==1
    for result,selection in zip([summary["all"],*summary["bins"]],
                                [rows,rows[:2],rows[2:4],rows[4:6],rows[6:]],strict=True):
        n=len(selection)
        assert result["count"]==n
        assert result["estimated"]==pytest.approx(sum(x/10 for x,y in selection)/n)
        assert result["observed"]==pytest.approx(sum(y/10 for x,y in selection)/n)
        assert result["rmse"]==pytest.approx((sum(((x-y)/10)**2 for x,y in selection)/n)**.5)



def test_price_retry_keeps_only_original_public_decision():
    hands=json.loads((WEB/"pots.json").read_text())["items"]
    rows=run(hands,"""
       console.log(JSON.stringify(data.map(h=>['call','fold'].map(a=>{
         const row=reviewEstimate(h,400,a);
         return estimatePrice(h,row);
       }))));
    """)
    for h, pair in zip(hands,rows,strict=True):
        gain=400*h["pot"]-600*h["call"]
        for question,action in zip(pair,("call","fold"),strict=True):
            assert question==dict(hole=h["hole"],board=h["board"],seat=h["seat"],street=3,
                                  action=action,call=h["call"],pot=h["pot"],ticks=400,
                                  gap=max(0,gain if action=="fold" else -gain))

