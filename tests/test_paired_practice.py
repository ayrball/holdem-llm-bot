"""Compare the stored first and latest attempts with a replay of the practice bank."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from learning import drills


pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Node needed for browser logic")


def run_pairs(exercise, payload):
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = source[source.index("const emptyProgress ="):source.index("let lastSave =")]
    script += source[source.index("async function practiceIdentity("):source.index("// Revisit a missed decision")]
    script += source[source.index("function pairStats("):source.index("function pairResults(")]
    script += """
      const crypto=require('node:crypto').webcrypto;
      const data=JSON.parse(require('fs').readFileSync(0,'utf8'));
      let drill,grade;
      async function answer(spot,solution,category='first') {
        drill=spot;
        grade=solution;
        const id=await practiceIdentity(drill,grade);
        recordPracticePair(id,1,40000-2*Math.min(...spot.stacks)>=2000?'atLeast20':'under20',category);
      }
      (async()=>{""" + exercise + """})().catch(e=>{console.error(e);process.exitCode=1;});"""
    reply = subprocess.run(["node", "-e", script], input=json.dumps(payload), text=True,
                           capture_output=True, check=True, timeout=15)
    return json.loads(reply.stdout)


def solution(row, choice):
    result = drills.grade(row["key"], choice)
    return {**result, "revisit": result["gap_bb"] > .05 + 1e-10 and result["mix"][choice] < .05}


def test_pairing_weights_each_repeated_drill_once():
    questions = [drills.drill(key) for key in drills.practice_keys()]
    payload, expected = [], []
    for i, spot in enumerate(questions):
        choices = [0] if i % 5 == 0 else [i % len(spot["actions"]), 0, 1, (i+1) % len(spot["actions"])]
        grades = [solution(spot, c) for c in choices]
        payload.append([spot, grades])
        if len(choices)>1:
            expected.append((grades[0], grades[2], grades[-1]))
    report = run_pairs("""
      for(const [h,answers] of data) {
        for(let i=0;i<answers.length;i++)
          await answer({...h,position:i},answers[i],['first','repeat','due','repeat'][i]);
      }
      const raw=JSON.stringify(saved);
      saved=emptyProgress();
      readProgress(JSON.parse(raw));
      const items=saved.pairedPractice.items;
      console.log(JSON.stringify([storageWarning,items.length,pairStats(items),pairStats(items,'due')]));
    """, payload)
    assert report[:2] == ["", len(questions)]
    for result, j in zip(report[2:], (2, 1), strict=True):
        for key, index in (("first", 0), ("latest", j)):
            assert result[key]["n"] == len(expected)
            assert result[key]["correct"] == sum(not r[index]["revisit"] for r in expected)
            assert result[key]["gap"] == pytest.approx(sum(r[index]["gap_bb"] for r in expected))
        delta = [row[j]["gap_bb"] - row[0]["gap_bb"] for row in expected]
        assert result["lower"] == sum(d < -1e-10 for d in delta)
        assert result["higher"] == sum(d > 1e-10 for d in delta)
        assert result["same"] == sum(abs(d) <= 1e-10 for d in delta)


def test_changed_question_or_solver_resets_the_pair():
    h = drills.drill(next(iter(drills.practice_keys())))
    g = solution(h, 0)
    observed = run_pairs("""
      const [h,g]=data;
      await answer(h,g);
      const count=()=>pairStats(saved.pairedPractice.items).first.n;
      const counts=[count()];
      await answer({...h,pool:99},{...g,reason:"new text",lm_mix:[]});
      counts.push(count());
      const update={...g,evs:g.evs.map(v=>v+0.01)};
      await answer(h,update);
      counts.push(count());
      await answer(h,update);
      counts.push(count());
      await answer({...h,board:h.board.slice().reverse()},update);
      counts.push(count());
      await answer(h,{...g,mix:g.mix.map(()=>1/g.mix.length)});
      counts.push(count());
      console.log(JSON.stringify(counts));
    """, [h, g])
    assert observed == [0, 1, 0, 1, 0, 0]
