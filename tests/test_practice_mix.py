"""Check strategy editing against independent expected values for all stored solver questions."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from learning import drills


pytestmark=pytest.mark.skipif(not shutil.which("node"),reason="Practice mix needs Node")


def run_js(script,data):
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    functions=source[source.index("function mixUnits("):source.index("function setupPracticeMix(")]
    code=functions+"const data=JSON.parse(require('fs').readFileSync(0,'utf8'));"+script
    out=subprocess.run(["node","-e",code],input=json.dumps(data),text=True,
                       check=True,capture_output=True,timeout=15)
    return json.loads(out.stdout)


def test_every_question_and_slider():
    questions=[drills.grade(k,0) for k in drills.practice_keys()]
    results=run_js("""
    console.log(JSON.stringify(data.map(result=>{
      const before=JSON.stringify(result);
      const solver=mixUnits(result.mix);
      const models=[solver,mixUnits(solver.map(()=>1))];
      for(const i of solver.keys()) {
        for(const value of [0,1,250,503,999,1000]) {
          const next=adjustMix(solver,i,value);
          if (next[i]!==value) throw Error('Slider did not retain chosen value');
          models.push(next);
        }
      }
      if (JSON.stringify(result)!==before) throw Error('Changed the grade');
      return models.map(units=>({units,...mixValues(units,result)}));
    })));
    """,questions)
    for q,rows in zip(questions,results,strict=True):
        evs=q["evs"]
        solver=q["mix"]
        total=sum(solver)
        assert all(abs(t/1000-w/total)<.001 for t,w in zip(rows[0]["units"],solver))
        for row in rows:
            u=row["units"]
            assert sum(u)==1000 and all(type(t) is int and 0<=t<=1000 for t in u)
            expected=sum(x*v for x,v in zip(u,evs))/1000
            assert row["value"]==pytest.approx(expected)
            assert row["reference"]==pytest.approx(sum(x*v for x,v in zip(solver,evs))/total)
            assert row["gap"]==pytest.approx(max(evs)-expected,abs=1e-9)
            for cost,tick,v in zip(row["contributions"],u,evs,strict=True):
                assert cost==pytest.approx((max(evs)-v)*tick/1000)
            assert sum(row["contributions"])==pytest.approx(row["gap"])
            moved=sum(max(0,x/1000-y/total) for x,y in zip(u,solver))
            assert row["distance"]==pytest.approx(moved)


def test_equal_values_can_have_different_frequencies():
    result=run_js("""
    const even=adjustMix([1000,0,0],0,0);
    const moved=adjustMix(even,1,1000);
    console.log(JSON.stringify([even,moved,mixValues(moved,data)]));
    """,dict(mix=[1,0,0],evs=[-3,-3,-9],best=0))
    assert result==[[0,500,500],[0,1000,0],dict(value=-3,reference=-3,gap=0,distance=1,contributions=[0,0,0])]

