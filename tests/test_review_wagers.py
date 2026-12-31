"""Compare wager filters with actual PokerKit snapshots before the response."""
from pathlib import Path
from fractions import Fraction
import json
import shutil
import subprocess

import pytest

from engine.deal import make_deal
from engine.hand import Hand,V1G
from riverlab import Match


@pytest.mark.skipif(not shutil.which("node"),reason="Node required for browser logic")
def test_street_cost_and_wager_must_match_same_action():
    lines = [
        ("fold",),
        ("raise:300","call","bet:199","fold"),
        ("raise:300","call","bet:200","call","bet:999","fold"),
        ("raise:300","call","bet:600","fold"),
        ("call","raise:300","raise:900","fold"),
        ("allin:20000","fold"),
        ("call","check","check","allin:19900","fold"),
        ("call","check","bet:12000","allin:19900","fold"),
        ("raise:300","call","check","bet:400","call","check","check",
         "check","bet:2000","raise:5000","raise:9000","fold"),
        ("raise:300","call","check","bet:400","raise:2400","call",
         "bet:500","call","check","allin:16800","call"),
    ]
    hands, expected = [], []
    for i, actions in enumerate(lines):
        game = Hand(make_deal(2912260253,i),20000,V1G)
        choices = [[],[]]
        for j, move in enumerate(actions):
            snap = game.snapshot(game.actor)
            if j and snap.bounds.call_add:
                prev = actions[j-1].split(":")[0]
                raised = prev=="raise" or (prev=="allin" and
                          (snap.street==0 or actions[j-2].startswith(("bet:", "raise:"))))
                cost = snap.bounds.call_add
                share = Fraction(cost, snap.pot + cost)
                band = "low" if share < Fraction(1,5) else "middle" if share < Fraction(1,3) else "high"
                choices[game.actor].append((j,snap.street,cost,band,snap.pot+cost,
                                            "raise" if raised else "bet",prev=="allin",
                                            move if move in ("fold","call") else "raise"))
            game.apply(move)
        assert game.over
        for seat in range(2):
            hands.append(Match(seat,game).view())
            expected.append(choices[seat])
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=source[source.index("const defaultReviewFilters"):source.index("function startPrices(")]
    script = logic + """
    const hands=JSON.parse(require('fs').readFileSync(0,'utf8'));
    const runs=[];
    for (const street of ['any','0','1','2','3']) {
      for (const cost of ['0','5','20','100']) {
        for (const wager of ['any','bet','raise','allin']) {
          for (const afterCall of ['0','20','50','100','200','400'])
          for (const share of ['any','low','middle','high']) for (const response of ['any','fold','call','raise']) {
            const {rows,counts}=reviewDecisions(hands,{...defaultReviewFilters,street,cost,wager,share,response,afterCall});
            runs.push({street,cost,wager,share,response,afterCall,counts,matches:rows.map(r=>[r.index,r.matches]),
                       prices:priceQuestions(rows).map(q=>q.call)});
          }
        }
      }
    }
    console.log(JSON.stringify(runs))
    """
    result=subprocess.run(["node","-e",script],input=json.dumps(hands),text=True,
                          capture_output=True,timeout=15,check=True)
    runs=json.loads(result.stdout)
    assert len(runs)==7680
    for run in runs:
        rows,prices=[],[]
        counts = {"any":0, "fold":0, "call":0, "raise":0}
        for i,choices in enumerate(expected):
            matches=[]
            for j,street,cost,band,pot,kind,allin,response in choices:
                if (run["street"] in ("any",str(street)) and cost>=100*int(run["cost"])
                        and run["share"] in ("any",band) and pot>=100*int(run["afterCall"])
                        and (run["wager"] in ("any",kind) or (run["wager"]=="allin" and allin))):
                    counts["any"] += 1
                    counts[response] += 1
                    if run["response"] not in ("any",response):
                        continue
                    matches.append(j)
                    prices.append(cost)
            if all(run[k]=="any" for k in ("street","wager","response","share")) and run["cost"]==run["afterCall"]=="0":
                rows.append([i,None])
            elif matches:
                rows.append([i,matches])
        assert counts==run["counts"]
        assert rows==run["matches"]
        assert prices==run["prices"]



@pytest.mark.skipif(not shutil.which("node"),reason="Node required for browser logic")
def test_preflop_raise_groups_and_seats():
    lines = [
        (0, ("fold",)),
        (0, ("call", "check", "bet:300", "raise:800", "fold")),
        (1, ("allin:20000", "call")),
        (1, ("call", "raise:400", "fold")),
        (2, ("raise:250", "allin:20000", "fold")),
        (2, ("raise:250", "raise:900", "call", "allin:19100", "fold")),
        (3, ("raise:250", "raise:900", "raise:2100", "call", "bet:600", "fold")),
        (3, ("raise:250", "raise:900", "raise:2100", "allin:20000", "call")),
    ]
    hands = []
    for i, (_, moves) in enumerate(lines):
        game = Hand(make_deal(2912260938, i), 20000, V1G)
        for move in moves:
            game.apply(move)
        assert game.over
        hands.extend(Match(seat, game).view() for seat in range(2))
    hands.append({**hands[0], "history":[]})
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=source[source.index("const defaultReviewFilters"):source.index("function startPrices(")]
    script = logic + """
    const hands=JSON.parse(require('fs').readFileSync(0,'utf8'));
    const results=[];
    for (const seat of ['0','1','any']) for (const preRaises of ['0','1','2','3']) {
        const {rows}=reviewDecisions(hands,{...defaultReviewFilters,seat,preRaises});
        results.push(rows.map(r=>r.index));
    }
    console.log(JSON.stringify(results))
    """
    result=subprocess.run(["node","-e",script],input=json.dumps(hands),text=True,
                          capture_output=True,timeout=15,check=True)
    assert json.loads(result.stdout)==[
        [2*i+s for i,(n,_) in enumerate(lines) for s in range(2) if n==group and seat in (s,None)]
        for seat in (0,1,None) for group in range(4)
    ]
