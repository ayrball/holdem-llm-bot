"""Check the live practice guard against local solver questions and exact payouts."""
from pathlib import Path
import json
import shutil
import subprocess

import pytest

from learning import drills

pytestmark=pytest.mark.skipif(not shutil.which("node"),reason="Browser checks need Node")


def accepted(rows):
    src=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic="".join(src[src.index(a):src.index(b)] for a,b in [
        ("function validPracticePayoffs(","async function request("),
        ("function showdownScores(","function sameDeal("),
        ("function possibleChecks(","function openingGroups("),
    ])
    script=logic+"""
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(q=>validPracticePayoffs(q,q.evs))));
    """
    result=subprocess.run(["node","-e",script],input=json.dumps(rows),check=True,
                          text=True,capture_output=True,timeout=15)
    return json.loads(result.stdout)


def test_solver_bank_and_fallback_pass():
    rows=list(drills._bank().values())+list(drills._FALLBACK.values())
    assert all(accepted(rows))


def test_card_and_chip_limits():
    board="As Ks Qs Js Ts".split()
    # Everyone plays the board. Calling 200 to split 800 returns 200 net.
    tie=dict(hole=["2d","9d"],board=board,seat=0,street=3,pot=600,stacks=[19800,19600])
    check=dict(tie,stacks=[19700,19700],seat=1)
    nuts=dict(tie,board="As Ks Qs Js 2h".split(),hole=["Ts","3d"])
    quads_tie=dict(tie,board="2c 2d 2s 2h Ac".split())
    # Calling an all-in on the turn is bounded by remaining chips and current pot.
    turn=dict(tie,street=2,board=board[:4],stacks=[16000,0],pot=24000)
    flop=dict(tie,street=1,board=board[:3])
    valid=[(tie,[.00001,200]),(check,[300,450]),(nuts,[0,600.0005]),
           (quads_tie,[0,200]),(turn,[0,-16000]),(turn,[0,24000]),(flop,[0,-19800,20200]),
           (dict(check,seat=0),[-100,0])]
    invalid=[(tie,[0,201]),(tie,[0,199]),(check,[301,410]),(nuts,[0,599]),
             (quads_tie,[0,100]),(turn,[0,-16001]),(turn,[0,24001]),
             (flop,[.01,10,20]),(flop,[0,-19801,0]),(flop,[0,200,20201])]
    assert accepted([dict(q,evs=v) for q,v in valid+invalid])==[True]*len(valid)+[False]*len(invalid)



def test_practice_replays_fractional_prices_and_unmatched_chips():
    from copy import deepcopy
    src=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=src[src.index("function validDrill("):src.index("function matchesDrillRequest(")]
    rows=[{k:r[k] for k in drills.PUBLIC} for r in [*drills._bank().values(), *drills._FALLBACK.values()]]
    invalid=[]
    for source in rows:
        # Keep total chips unchanged so that a sum check alone cannot catch it.
        bad=deepcopy(source)
        bad["pot"]+=.50
        bad["stacks"]=[v-.25 for v in bad["stacks"]]
        invalid.append(bad)
        invalid.append(dict(source,actions=source["actions"]+["Raise 20001"]))
        if source["history"]:
            invalid.append(dict(source,history=source["history"][1:]))
        invalid.append(dict(source,history=None))
    flop=dict(key="clip",pot_type="srp200_lab",street=1,seat=1,hole=["9s","7d"],
              board=["8s","4d","2c"],pot=20250,stacks=[0,19750],
              history=["Flop seat 0 Bet 19750 (3950%)"],actions=["Fold","Call"])
    turn=dict(flop,seat=0,street=2,board=flop["board"]+["3h"],pot=830,stacks=[19585,19585],
              history=["Flop seat 0 Bet 165 (33%)","Flop seat 1 Call"],actions=["Check","Bet 273.90 (33%)"])
    rows.extend([flop,turn])
    invalid.extend([dict(flop,actions=["Fold","Call","Raise 19800"]),
                    dict(flop,history=flop["history"]+["Flop seat 1 Call"],street=2,seat=0,
                         board=turn["board"],pot=40000,stacks=[0,0],actions=["Check","Bet 40000 (100%)"]),
                    dict(turn,actions=["Check","Bet 83 (10%)"]),
                    dict(turn,actions=["Check","Bet 273.91 (33%)"]),
                    dict(turn,history=["Flop seat 0 Bet 165 (33%)","Flop seat 1 Fold"])])
    script=logic+"console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8')).map(validDrill)))"
    result=subprocess.run(["node","-e",script],input=json.dumps(rows+invalid),text=True,
                          capture_output=True,check=True,timeout=10)
    assert json.loads(result.stdout)==[True]*len(rows)+[False]*len(invalid)



def test_every_street_bet_matches_latest_move():
    src=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=src[src.index("function drillStreetBets("):src.index("function matchesDrillRequest(")]
    rows=list(drills._bank().values())+list(drills._FALLBACK.values())
    script=logic+"console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8')).map(drillStreetBets)))"
    output=subprocess.run(["node","-e",script],input=json.dumps(rows),text=True,
                          capture_output=True,check=True,timeout=10)
    for row,bets in zip(rows,json.loads(output.stdout),strict=True):
        expected=[0,0]
        for entry in row["history"]:
            if entry.startswith(drills.STREETS[row["street"]-1]+" "):
                _,_,seat,action,*parts=entry.split()
                if action in ("Raise","Bet"):
                    expected[int(seat)]=float(parts[0])
        assert bets==expected
        seat=row["seat"]
        assert bets[1-seat]-bets[seat]==row["stacks"][seat]-row["stacks"][1-seat]



def test_compare_chip_totals_without_reading_grades():
    src=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    code=src[src.index("function drillStreetBets("):src.index("function matchesDrillRequest(")]
    code+=src[src.index("function drillAmounts("):src.index("function practiceChips(")]
    rows=[{k:r[k] for k in drills.PUBLIC} for r in [*drills._bank().values(),*drills._FALLBACK.values()]]
    script=code+"console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8')).map(drillAmounts)))"
    output=subprocess.run(["node","-e",script],input=json.dumps(rows),text=True,
                          capture_output=True,check=True,timeout=10)
    for q,amounts in zip(rows,json.loads(output.stdout),strict=True):
        mine=q["stacks"][q["seat"]]
        other=q["stacks"][1-q["seat"]]
        for action,result in zip(q["actions"],amounts,strict=True):
            if action=="Fold":
                assert result["returned"]==mine-other
                assert result["pot"]==40000-2*mine
                assert result["added"]==result["reply"]==0
            else:
                assert result["returned"]==0
                assert result["left"]==other-result["reply"]
                assert result["pot"]==40000-2*result["left"]
                if action in ("Call","Check"):
                    assert result["added"]==mine-other and result["reply"]==0
                else:
                    assert result["reply"]>0
            assert mine-result["added"]==result["left"]>=0

