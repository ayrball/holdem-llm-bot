"""Test the private comparison list with independently scored opponent hands."""
from itertools import combinations
import json
from pathlib import Path
import shutil
import subprocess

from pokerkit import StandardHighHand
import pytest

from engine.cards import CANONICAL_DECK
from learning.river_review import compare


@pytest.mark.skipif(not shutil.which("node"),reason="Browser logic requires Node")
def test_review_list_in_both_orders_with_independent_weights():
    hole,board="9c 7s".split(),"4d Ac Tc Qc Th".split()
    snapshot=compare(hole,board)
    public=hole+board
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script="const number=String;"
    for start,end in [
        ("function showdownScores(","function sameDeal("),
        ("function priceDigits(","function reviewReason("),
        ("function rangeSummary(","function setupRange("),
        ("function callSensitivity(","function setupExample("),
        ("async function verifyRiverGroups(","async function openRiverPanel(")
    ]:
        script+=source[source.index(start):source.index(end)]
    script+="""
    const assert=require('node:assert/strict');
    const [r,v]=JSON.parse(require('fs').readFileSync(0,'utf8'));
    (async()=>{
      const groups=await verifyRiverGroups(r,v), list=riverList(groups), other=riverList(groups);
      assert.equal(list.add('9c7s'),false);
      for (const group of groups.values()) for (const pairs of Object.values(group)) for (const pair of pairs) {
        const id=list.find([...pair].reverse()).id;
        assert.equal(list.add(id),true);
        assert.equal(list.add(list.find(pair).id),false);
        for (const bad of [0,101,2.5,null,true]) assert.equal(list.weight(id,bad),false);
        assert.equal(list.weight(id,pair.includes('As')?25:100),true);
      }
      const rows=list.rows(), summary=rangeSummary(rows,200,600);
      assert.equal(list.sensitivity(0,0),null);
      assert.equal(list.sensitivity(200,600).remaining,0);
      assert.equal(list.sensitivity(200,600).example,undefined);
      assert.equal(other.sensitivity(200,600),null);
      const loss=rows.find(row=>row.losses);
      other.add(loss.id);
      const first=other.sensitivity(200,600);
      assert.equal(first.outcome,"wins");
      assert.equal(first.needed,1);
      assert.equal(first.exact,false);
      const win=other.find(first.example);
      assert.equal(win.result,"wins");
      other.add(win.id);
      assert.equal(other.sensitivity(200,600).needed,2);
      assert.equal(other.sensitivity(200,600).exact,true);
      assert.deepEqual(other.sensitivity(600,600),{needed:0});
      other.clear();
      assert.equal(list.remove(rows[0].id),true);
      assert.equal(list.has(rows[0].id),false);
      assert.equal(list.rows().length,989);
      list.clear();
      assert.equal(list.rows().length+other.rows().length,0);
      console.log(JSON.stringify({rows,summary}));
    })();
    """
    raw=subprocess.run(["node","-e",script],input=json.dumps([snapshot,public]),text=True,
                       check=True,capture_output=True,timeout=15)
    result=json.loads(raw.stdout)
    rows=result["rows"]
    remaining=set(CANONICAL_DECK)-set(public)
    expected={"".join(sorted(pair)) for pair in combinations(remaining,2)}
    assert len(rows)==990 and {row["id"] for row in rows}==expected
    hero=StandardHighHand.from_game("".join(hole),"".join(board))
    total=share=0
    for row in rows:
        rival=StandardHighHand.from_game("".join(row["pair"]),"".join(board))
        sign=int(hero>rival)-int(hero<rival)
        weight=25 if "As" in row["pair"] else 100
        assert row["weight"]==weight
        assert row["result"]=={1:"wins",0:"ties",-1:"losses"}[sign]
        assert row["rank"]==rival.entry.label.value
        total+=weight
        share+=(sign+1)*weight/2
    assert f"{100*share/total:.2f}% share" in result["summary"]
    assert f"{abs(800*share/total-200):.2f} chips" in result["summary"]


@pytest.mark.skipif(not shutil.which("node"),reason="Browser logic requires Node")
def test_minimum_extra_hands_against_repeated_additions():
    from fractions import Fraction
    import random
    rng=random.Random(2912260634)
    cases=[]
    expected=[]
    for _ in range(400):
        pot=rng.randrange(1000,40000)/2
        cost=rng.randrange(1,int(2*pot)+1)/2
        rows=[]
        value=Fraction(0)
        for _ in range(rng.randrange(1,17)):
            outcome=rng.choice(["wins","ties","losses"])
            weight=rng.choice([1,5,10,25,50,75,100])
            rows.append({**dict(wins=0,ties=0,losses=0),outcome:1,"weight":weight})
            paid={"wins":pot,"ties":(pot-cost)/2,"losses":-cost}[outcome]
            value+=Fraction(paid)*Fraction(weight,100)
        cases.append([rows,cost,pot])
        if not value:
            expected.append(dict(needed=0))
            continue
        step=Fraction(-cost if value>0 else pot)
        count=0
        while value*step<0:
            value+=step
            count+=1
        expected.append(dict(needed=count,exact=not value,outcome="wins" if step>0 else "losses"))
    src=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script=src[src.index("function callSensitivity("):src.index("function riverList(")]
    script+="""
    const tests=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(tests.map(test=>callSensitivity(...test))));
    """
    out=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,
                       check=True,capture_output=True,timeout=10)
    assert json.loads(out.stdout)==expected


@pytest.mark.skipif(not shutil.which("node"),reason="Browser logic requires Node")
def test_one_downweighted_hand_never_becomes_a_certain_win():
    # Only Jc Tc beats four aces. At 1% weight the straight flush still has mass.
    result = compare(["As","Ad"], ["Ac","Ah","Kc","Qc","4h"])
    assert (result["wins"],result["ties"],result["losses"])==(989,0,1)
    groups = [dict(r,weight=1 if r["losses"] else 100) for r in result["groups"]]
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = "const number=String;"
    script += source[source.index("function priceDigits("):source.index("function reviewReason(")]
    script += source[source.index("function rangeSummary("):source.index("function setupRange(")]
    script += """
    const selected=JSON.parse(require("fs").readFileSync(0,"utf8"));
    const inverse=selected.map(g=>({...g,wins:g.losses,losses:g.wins}));
    const tied=inverse.map(g=>({...g,ties:g.wins,wins:0}));
    console.log(JSON.stringify([rangeSummary(selected,200,600,1e-7),
      rangeSummary(inverse,200,600,1-1e-7),rangeSummary(tied,200,600),
      rangeSummary(selected.slice(0,-1),200,600,1),rangeSummary(selected.slice(-1),200,600,0)]));
    """
    run=subprocess.run(["node","-e",script],input=json.dumps(groups),text=True,
                       capture_output=True,check=True,timeout=10)
    win,loss,tie,always,never=json.loads(run.stdout)
    assert "99.9990% share" in win and "Losses 0.0010%" in win and "100.00%" not in win
    assert "under 0.0001%" in win and "99.9990 percentage points higher" in win
    assert "0.0010% share" in loss and "over 99.9999%" in loss
    assert "0.0005% share" in tie and "Ties 0.0010%" in tie
    assert "100.00% share" in always and "0.00% share" in never


@pytest.mark.skipif(not shutil.which("node"),reason="Browser logic requires Node")
def test_range_omissions_against_independent_fractions():
    from fractions import Fraction
    import random
    from engine.deal import make_deal
    from oracle.clean_data import flop_class, split_for

    rng=random.Random(202612292253)
    cases=[]
    deals=(make_deal(202612292253,i) for i in range(1000))
    valid=(d for d in deals if split_for(flop_class("".join(d.flop)))=="validation")
    for _ in range(6):
        deal=next(valid)
        for hole in deal.hole:
            groups=compare(list(hole),list(deal.deck[4:9]))["groups"]
            if len(groups)<2:
                continue
            for price,pot in [(200,800),(1,39999),(247.5,1077.5),(19900,20100)]:
                subset=[dict(g,index=i,weight=rng.choice((1,5,10,25,50,75,100))) for i,g in enumerate(groups)]
                if len(subset)>3:
                    del subset[1]
                cases.append([subset,price,pot])
    win=dict(index=0,rank="One pair",wins=1,losses=0,ties=0,weight=25)
    loss=dict(index=3,rank="Flush",wins=0,losses=1,ties=0,weight=100)
    tie=dict(index=2,rank="Two pair",wins=0,losses=0,ties=1,weight=1)
    cases.extend([[[win,loss],200,800],[[win,loss,tie],200,800]])
    invalid=[[[win],200,800],[[win,loss],0,800],[[win,loss],1000,800],
             [[win,dict(loss,weight=0)],200,800],[[win,dict(loss,weight=None)],200,800]]
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script=source[source.index("function rangeOmissions("):source.index("function omissionPanel(")]
    script+="""
    const cases=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(cases.map(row=>rangeOmissions(...row))));
    """
    output=subprocess.run(["node","-e",script],input=json.dumps(cases+invalid),text=True,
                          capture_output=True,check=True,timeout=10)
    result=json.loads(output.stdout)
    assert result[len(cases):]==[None]*len(invalid)
    assert len(cases)>=40
    coverage=set()
    for (rows,price,pot),data in zip(cases,result[:len(cases)],strict=True):
        def expected(excluded):
            kept=[r for r in rows if r["index"]!=excluded]
            wins,ties,losses=[sum(r["weight"]*r[key] for r in kept) for key in ("wins","ties","losses")]
            share=Fraction(2*wins+ties,2*(wins+ties+losses))
            return share*Fraction(price+pot)-Fraction(price)
        before=expected(None)
        sign=lambda n:(n>0)-(n<0)
        assert data["current"]==float(before)
        assert {r["index"] for r in data["rows"]}=={r["index"] for r in rows}
        order=[]
        for row in data["rows"]:
            after=expected(row["index"])
            assert row["after"]==float(after)
            assert row["changed"]==(sign(before)!=sign(after))
            coverage.add((sign(before),sign(after)))
            order.append((row["changed"],abs(after-before)))
        assert order==sorted(order,reverse=True)
    assert {(0,-1),(0,1),(1,0),(1,-1)}<=coverage


@pytest.mark.skipif(not shutil.which("node"),reason="Browser logic requires Node")
def test_same_weighted_range_at_every_river_price():
    from fractions import Fraction
    import random

    rng=random.Random(202612292258)
    prices=[dict(index=6,pot=800,cost=200),dict(index=8,pot=3600,cost=1800),
            dict(index=10,pot=39999,cost=1)]
    examples=[(1,0,5),(1,0,3),(0,1,20000),(0,0,1),(1,0,1)]
    for _ in range(180):
        w,t,l=[rng.randrange(1,30000) for _ in range(3)]
        examples.append((w,t,w+t+l))
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script=source[source.index("function rangePrices("):source.index("function rangeOmissions(")]
    script+="""
    const [prices,cases]=JSON.parse(require("fs").readFileSync(0,"utf8"));
    console.log(JSON.stringify(cases.map(c=>rangePrices(prices,...c))));
    """
    run=subprocess.run(["node","-e",script],input=json.dumps([prices,examples]),text=True,
                       capture_output=True,check=True,timeout=10)
    for rows,(wins,ties,total) in zip(json.loads(run.stdout),examples,strict=True):
        for row,expected in zip(rows,prices,strict=True):
            p,c=expected["pot"],expected["cost"]
            assert row["index"]==expected["index"]
            assert row["required"]==float(Fraction(100*c,p+c))
            losses=total-wins-ties
            net=wins*p-losses*c+Fraction(ties*(p-c),2)
            assert row["gain"]==float(net/total)

