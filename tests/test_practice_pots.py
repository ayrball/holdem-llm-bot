"""Verify the after-call size filters without reading solver answers."""
from itertools import product

import pytest

from learning import drills
from serve import api


def size(row):
    # At equal stacks after a call, the shorter stack fixes the matched amount.
    return 40000 - 2*min(row["stacks"])


def test_filtered_pools_and_counts():
    source=drills._bank()
    for street,situation,limit in product(("","1","2","3"),("","facing","free"),("","10","20","50")):
        subset={k:h for k,h in source.items()
                if (not street or str(h["street"])==street)
                and (not situation or (situation=="facing")==("Call" in h["actions"]))}
        keys,choices=drills.practice_pool(dict(street=street,situation=situation,minimum=limit))
        assert set(keys)=={k for k,h in subset.items() if size(h)>=100*int(limit or 0)}
        for v in ("10","20","50"):
            assert choices["minimum"].get(v,0)==sum(size(h)>=100*int(v) for h in subset.values())
        assert sum(choices["strength"].values())==len(keys)
        assert sum(choices["situation"].values())==sum(
            size(h)>=100*int(limit or 0) and (not street or street==str(h["street"]))
            for h in source.values())
    for filters in ({},{"situation":""}):
        assert "minimum" not in drills.practice_pool(filters)[1]


def test_exact_boundary_and_both_seats(monkeypatch):
    bank={}
    for seat,amount,call in product((0,1),(999.5,1000,1999.5,2000,4999.5,5000),(0,122.25)):
        stack=20000-amount/2
        stacks=[stack,stack]
        stacks[seat]+=call
        bank[str(len(bank))]=dict(next(iter(drills._FALLBACK.values())),seat=seat,
            stacks=stacks,pot=amount-call,actions=["Fold","Call"] if call else ["Check","Bet 100"])
    monkeypatch.setattr(drills,"_bank",lambda:bank)
    for minimum,n in (("10",20),("20",12),("50",4)):
        keys,choices=drills.practice_pool(dict(minimum=minimum))
        assert choices["minimum"]=={"10":20,"20":12,"50":4}
        assert len(keys)==n
        assert all(size(bank[k])>=int(minimum)*100 for k in keys)


def test_full_large_pot_round_keeps_questions_private():
    rows={k for k,h in drills._bank().items() if size(h)>=2000}
    previous,cursor="",dict(seed=2912260449,index=0,offset=0)
    found=set()
    while cursor is not None:
        payload=dict(filters={"minimum":"20"},previous=previous,cursor=cursor)
        question=api("/api/drill",payload)
        assert api("/api/drill",payload)==question
        assert question["key"] not in found and question["pool"]==len(rows)
        assert size(question)>=2000 and not {"evs","mix","strength","best"} & question.keys()
        found.add(question["key"])
        previous,cursor=question["key"],question["cursor"]
    assert found==rows
    assert api("/api/drill",{"key":previous})["choices"]["minimum"]["20"]==len(rows)


@pytest.mark.parametrize("value",["-1","20.0",20,"0","15","200",None])
def test_bad_threshold(value):
    with pytest.raises(ValueError):
        api("/api/drill",{"filters":{"minimum":value},"previous":""})


def test_browser_rejects_otherwise_valid_questions_from_another_filter():
    import json
    from pathlib import Path
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("Browser checks require Node")
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=source[source.index("function matchesDrillRequest("):source.index("function validGrade(")]
    logic+=source[source.index("function showdownScores("):source.index("function sameDeal(")]
    cases=[]
    for key in drills.practice_keys():
        row=drills.drill(key)
        f=dict(street=str(row["street"]),seat=str(row["seat"]),pot_type=row["pot_type"],
               strength=drills.made_hand("".join(row["hole"]),"".join(row["board"])),
               situation="facing" if "Call" in row["actions"] else "free")
        cases.append([row,dict(filters=f),True])
        for field,value in (("strength","Flush"),("pot_type","3bp200_lab"),("seat","0"),
                            ("street","2"),("situation","free")):
            cases.append([row,dict(filters={**f,field:value}),f[field]==value])
        for cutoff in ("10","20","50"):
            cases.append([row,dict(filters=dict(minimum=cutoff)),size(row)>=100*int(cutoff)])
    payload=dict(filters={},cursor=dict(seed=292,index=1,offset=0),previous="prev")
    row=dict(drills.drill(),pool=4,position=2,cursor=dict(seed=292,index=2,offset=0))
    cases.append([row,payload,True])
    for change in (dict(key="prev"),dict(position=3),dict(cursor=dict(seed=293,index=2,offset=0)),
                   dict(cursor=dict(seed=292,index=2,offset=1))):
        cases.append([{**row,**change},payload,False])
    result=subprocess.run(["node","-e",logic+"""
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.filter(([h,b,v])=>matchesDrillRequest(h,b)!==v).slice(0,2)));
    """],input=json.dumps(cases),text=True,check=True,capture_output=True,timeout=10)
    assert json.loads(result.stdout)==[]


def test_grade_identifies_displayed_question_and_selected_action():
    for key in drills.practice_keys():
        public=drills.drill(key)
        for i in range(len(public["actions"])):
            answer=api("/api/grade",dict(key=key,index=i,question=public))
            assert (answer["key"],answer["index"])==(key,i)
            assert answer["strength"]==drills.made_hand("".join(public["hole"]),"".join(public["board"]))
            assert answer["reason"].strip()

