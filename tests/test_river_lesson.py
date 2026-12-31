"""Compare the browser explanation with each solver's archived river equity."""
from collections import defaultdict
import gzip
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from learning import drills


pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Browser arithmetic requires Node")


def calculate(pairs, *, shares=False):
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic = source[source.index("function riverCallFacts("):source.index("function riverCallLesson(")]
    script = logic + """
    const pairs=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(pairs.map(([s,g])=>riverCallFacts(s,g))));
    """
    if shares:
        script=script.replace("=>riverCallFacts(s,g)","=>solverRiverShare(s,g)")
    proc = subprocess.run(["node", "-e", script], input=json.dumps(pairs), text=True,
                          capture_output=True, check=True, timeout=15)
    return json.loads(proc.stdout)


def test_eligibility_and_rounding():
    row = dict(street=3, actions=["Call", "Raise", "Fold"], seat=1, pot=600, stacks=[19600,19800])
    close = dict(evs=[600.00005, 0, 0])
    values = calculate([(row,close), (row,dict(evs=[-200.00004,0,0])),
                        (row,dict(evs=[100,150,0])), (row,dict(evs=[750,0,0])),
                        (dict(row,street=2),close), (dict(row,seat=0),close),
                        (dict(row,actions=["Check","Bet"]),close), (row,None)])
    assert values[0]["share"] == 1 and values[1]["share"] == 0
    assert values[2] == dict(cost=200,finalPot=800,price=.25,share=.375,gain=100)
    assert values[3:] == [None]*5


@pytest.mark.skipif(not (drills.DATA/"clean/train/manifest.jsonl").exists(), reason="Needs local training archive")
def test_river_lesson_vs_saved_solver_equity():
    pairs = [(drills.drill(key),drills.grade(key,0)) for key in drills._bank()]
    by_file = defaultdict(dict)
    for row, facts,share in zip(drills._bank().values(), calculate(pairs),calculate(pairs,shares=True),strict=True):
        if row["street"] != 3 or ("Call" not in row["actions"] and row["seat"]==0):
            assert facts is None and share is None
            continue
        assert share is not None and row["source_file"].startswith("train/")
        if "Call" in row["actions"]:
            assert facts and share==facts["share"]
        else:
            assert facts is None and row["actions"][0]=="Check"
        by_file[row["source_file"]][row["source_line"],"".join(row["hole"])] = (facts,share)
    assert by_file
    for filename, pending in by_file.items():
        with gzip.open(drills.DATA/"clean"/filename) as stream:
            for line in stream:
                number = int(line.rsplit(b'"source_line":',1)[1].split(b"}")[0])
                if not any(n==number for n,_ in pending):
                    continue
                node = json.loads(line)
                cost = next((a["amount"] for a in node["actions"] if a["kind"]=="call"),0)
                for hand in node["hands"]:
                    data = pending.pop((number,hand["combo"]),None)
                    if data is None:
                        continue
                    facts,share=data
                    assert share==pytest.approx(hand["eq"],abs=1e-6)
                    if not cost:
                        assert facts is None
                        continue
                    assert facts["cost"] == cost
                    assert facts["price"] == pytest.approx(cost/(node["pot"]+cost))
                    assert facts["share"] == pytest.approx(hand["eq"],abs=1e-6)
                    assert facts["gain"] == pytest.approx(hand["eq"]*facts["finalPot"]-cost, abs=.001)
                if not pending:
                    break
        assert not pending


def test_facing_wager_round():
    from serve import api

    filters = dict(street="3", situation="facing")
    active = set()
    cursor = dict(seed=2912260210, index=0, offset=0)
    previous = ""
    while cursor:
        question = api("/api/drill", dict(filters=filters, previous=previous, cursor=cursor))
        assert question["street"] == 3 and "Call" in question["actions"]
        assert not set(question).intersection({"best", "evs", "mix", "strength"})
        assert question["key"] not in active
        active.add(question["key"])
        previous, cursor = question["key"], question["cursor"]
    assert active == {k for k,r in drills._bank().items() if r["street"] == 3 and "Call" in r["actions"]}
    assert len(active) == question["pool"] == question["choices"]["situation"]["facing"]


def test_situation_filter_counts_and_old_clients():
    from serve import api

    _, old = drills.practice_pool({})
    assert set(old) == {"street", "seat", "pot_type", "strength"}
    question = api("/api/drill", dict(key=next(iter(drills._bank()))))
    assert sum(question["choices"]["situation"].values()) == drills.count()
    for street in (1, 2, 3):
        for situation in ("facing", "free"):
            keys, counts = drills.practice_pool(dict(street=str(street), situation=situation))
            assert all(("Check" in drills._bank()[k]["actions"]) == (situation=="free") for k in keys)
            assert counts["situation"].get(situation, 0) == len(keys)
            assert sum(counts["situation"].values()) == sum(r["street"] == street for r in drills._bank().values())
    with pytest.raises(ValueError):
        api("/api/drill", dict(filters={"situation":"unknown"}, previous=""))


def test_solved_share_only_after_closing_check_or_call():
    check=dict(pot=600,seat=1,street=3,actions=["Check","Bet"],stacks=[19700,19700])
    rows=[(check,dict(evs=[v,0])) for v in [450,600.00001,-.00001,601]]
    rows.extend((dict(check,**delta),dict(evs=[450,0])) for delta in
                (dict(seat=0),dict(street=2),dict(stacks=[]),dict(stacks=[19600,19700])))
    assert calculate(rows,shares=True)==[.75,1,0,None,None,None,None,None]

