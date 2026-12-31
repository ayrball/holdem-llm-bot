"""Cross-check the browser's independent evaluator against PokerKit."""
import json
from pathlib import Path
import random
import shutil
import subprocess

from pokerkit import StandardHighHand
import pytest

from engine.cards import CANONICAL_DECK

WEB=Path(__file__).resolve().parents[1]/"web"
pytestmark=pytest.mark.skipif(not shutil.which("node"),reason="Browser logic needs Node")


def browser_scores(rows):
    source=(WEB/"app.js").read_text(encoding="utf8")
    logic=source[source.index("function compareShowdown("):source.index("function sameDeal(")]
    result=subprocess.run(["node","-e",logic+"""
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(row=>compareShowdown(...row))));
    """],input=json.dumps(rows),text=True,capture_output=True,check=True,timeout=20)
    return json.loads(result.stdout)


def test_banks_and_independent_showdowns():
    rows=[]
    for bank in ("pots","checkbacks"):
        items=json.loads((WEB/f"{bank}.json").read_text(encoding="utf8"))["items"]
        rows.extend((item["hole"],item["rival"],item["board"]) for item in items)
    assert len(rows)==189
    # These cards belong to the validator only, never training or strength tests.
    rng=random.Random(2912260416)
    for _ in range(1000):
        nine=rng.sample(CANONICAL_DECK,9)
        rows.append((nine[:2],nine[2:4],nine[4:]))
    for (ours,other,board),result in zip(rows,browser_scores(rows),strict=True):
        hands=[]
        for pair,side in ((ours,"ours"),(other,"theirs")):
            expected=StandardHighHand.from_game("".join(pair),"".join(board))
            hands.append(expected)
            cards=result[side]["cards"]
            assert len(set(cards))==len(cards)==5
            assert set(cards)<=set(board+pair)
            assert result[side]["label"]==expected.entry.label.value
            assert StandardHighHand.from_game("".join(cards))==expected
        assert result["sign"]==(hands[0]>hands[1])-(hands[0]<hands[1])


def test_group_order_low_aces_and_board_ties():
    rows=[
        ("As 4h","4c 6d","2s 3h 5d Kh Qd","Straight",1,-1),
        ("Ah Kh","Qd Qc","2h 3h 4h 5h Ks","Straight flush",0,1),
        ("Kh Qc","Kc Jh","Ac As 8h 7c 2d","One pair",3,1),
        ("Th Jh","Td 8s","Tc Js 8d Kd 3h","Two pair",1,1),
        ("As Ad","Kh Kd","Ac Ks 2d 2s 2h","Full house",1,1),
        ("Ad 5s","Kd 4d","8s 8h 8c 8d 9c","Four of a kind",2,1),
        ("5s 3s","4s Qd","As Ks Ts 9s 2d","Flush",5,1),
        ("Ah 4d","2d 5d","Ac Ks Qs Jc Td","Straight",-1,0),
        ("Ah 4d","Ad 5d","Ac Ks Qs Jc 9d","One pair",-1,0),
    ]
    inputs=[(a.split(),b.split(),board.split()) for a,b,board,*_ in rows]
    results=browser_scores(inputs)
    for result,(*_,label,index,sign) in zip(results,rows,strict=True):
        assert (result["ours"]["label"],result["index"],result["sign"])==(label,index,sign)
    assert results[0]["ours"]["cards"][-1]=="As"
    assert results[1]["ours"]["score"]==[8,5]
    assert set(results[-2]["ours"]["cards"])==set(inputs[-2][-1])
    assert results[-1]["ours"]["cards"]!=results[-1]["theirs"]["cards"]


def test_incomplete_or_repeated_cards():
    board=["As","Jh","7d","4s","9c"]
    assert browser_scores([(["As","Kc"],["2h","3s"],board),(["Ah","Kc"],[],board),
                           (["Ah","Kc"],["Qc","4d"],board[:-1]),(None,None,None)])==[None]*4


def test_review_reasons_and_privacy():
    source=(WEB/"app.js").read_text(encoding="utf8")
    logic=source[source.index("function compareShowdown("):source.index("function sameDeal(")]
    logic+=source[source.index("function endedByFold("):source.index("function startReplay(")]
    logic+=source[source.index("function showdownPanel("):source.index("function showReview(")]
    result=subprocess.run(["node","-e",logic+"""
    const card=code=>code;
    function explain(a,b,board,profit=1,change={}) {
      return showdownPanel({over:true,profit,hole:a.split(' '),villain:b.split(' '),board:board.split(' '),...change});
    }
    const draw=['Ah 4d','2d 5d','Ac Ks Qs Jc Td'];
    console.log(JSON.stringify([
      explain('Kh Qc','Kc Jh','Ac As 8h 7c 2d'),
      explain('Kh Qc','Ad 4d','Ac As 8h 7c 2d',-1),
      explain('As Ad','Kh Kd','Ac Ks 2d 2s 2h'),
      explain('As 4h','4c 6d','2s 3h 5d Kh Qd',-1),
      explain(...draw,0),explain('Ah 4d','Ad 5d','Ac Ks Qs Jc 9d',0),
      explain(...draw,1),explain(...draw,0,{over:false}),
      explain(...draw,0,{history:[{token:'fold'}]}),explain(...draw,0,{review:[{action:'fold'}]})
    ]));
    """],capture_output=True,text=True,check=True,timeout=10)
    answers=json.loads(result.stdout)
    assert "second kicker" in answers[0] and "Q beats J" in answers[0] and answers[0].count("deciding")==2
    assert "Three of a kind beats one pair" in answers[1] and "deciding" not in answers[1]
    assert "Three aces beat three kings" in answers[2] and answers[2].count("deciding")==6
    assert "6 beats 5" in answers[3] and "Your opponent wins" in answers[3]
    assert "all five board cards" in answers[4]
    assert "Suits do not break ties" in answers[5]
    assert "disagrees" in answers[6]
    assert answers[7:]==["","",""]


def test_public_rank_validation_accepts_equivalent_cards():
    from learning.river_review import compare

    payload=[]
    for a,b in [
        ("Ac 3d","Ah Ks Qs Jc Td"),("9c 7s","4d Ac Tc Qc Th"),
        ("As 4h","2s 3h 5d Kh Qd"),("7d 4s","Ad Kc Qh 8s 2c"),
        ("Ah Kh","2h 3h 4h 5h Ks"),("5s 3s","As Ks Ts 9s 2d"),
        ("Jd Jc","As Ad Ac 4s Th"),("7c 5h","9d 9h 8c 8h Jc"),
        ("Ac Ad","Ah Kc Qh 8s 2c"),("Ks Qd","3d 3s 3c 3h 6h")
    ]:
        visible=a.split()+b.split()
        payload.append([compare(a.split(),b.split()),visible])
    original,visible=payload[0]
    for ace in ("Ac","Ah"):
        payload.append([{**original,"best":[ace,"Ks","Qs","Jc","Td"]},visible])
    assert len({r["rank"] for r,_ in payload})==9
    source=(WEB/"app.js").read_text(encoding="utf8")
    logic=source[source.index("function showdownScores("):source.index("function sameDeal(")]
    logic+=source[source.index("function riverBreakdown("):source.index("function rangeSummary(")]
    logic+=source[source.index("async function verifyRiverGroups("):source.index("async function openRiverPanel(")]
    result=subprocess.run(["node","-e",logic+"""
    const esc=String,cards=String;
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    (async()=>{
      for (const [r,v] of rows) {
        if (!riverBreakdown(r,v).includes(r.rank)) throw Error('Missing rank');
        const groups=await verifyRiverGroups(r,v);
        const pairs=Array.from(groups.values()).flatMap(group=>Object.values(group).flat());
        if (new Set(pairs.map(pair=>pair.join(''))).size!==990 ||
            pairs.some(pair=>pair[0]===pair[1] || pair.some(c=>v.includes(c)))) throw Error('Invalid holding');
      }
      const [r,v]=rows.find(([r])=>r.stronger.some(s=>s.reasons));
      const invalid=structuredClone(r);
      invalid.stronger.find(s=>s.reasons).reasons[0].label='Wrong reason';
      let failed=false;
      try {await verifyRiverGroups(invalid,v)} catch(e) {failed=e.message.includes("visible cards")}
      if (!failed) throw Error('Accepted an unverified reason');
      if (await verifyRiverGroups(r,v,()=>false)!==null) throw Error('Continued after close');
      console.log(JSON.stringify(true));
    })();
    """],input=json.dumps(payload),text=True,capture_output=True,check=True,timeout=10)
    assert json.loads(result.stdout)


def test_every_possible_pick_matches_the_range_panel():
    """Exhaust the picker for one losing, one tied and one low-ace example."""
    from collections import Counter
    from itertools import combinations
    from learning.river_review import compare

    for hole,board in [
        ("9c 7s","4d Ac Tc Qc Th"),
        ("3h 2h","As Ks Qs Js Ts"),
        ("As 4h","2s 3h 5d Kh Qd"),
    ]:
        visible=hole.split()+board.split()
        cases=[(visible[:2],pair,visible[2:]) for pair in combinations(
            [c for c in CANONICAL_DECK if c not in visible],2)]
        assert len(cases)==990
        results=browser_scores(cases)
        counts=Counter((r["theirs"]["label"],r["sign"]) for r in results)
        expected=compare(visible[:2],visible[2:])
        assert len(results)==990
        assert all(r["ours"]["label"]==expected["rank"] for r in results)
        for row in expected["groups"]:
            assert [counts[row["rank"],sign] for sign in (1,0,-1)]==[
                row["wins"],row["ties"],row["losses"]]



def test_next_cards_and_improvements():
    from learning.drills import drill,practice_keys

    examples=[(["Ac","2c"],["3c","4c","Ks"]),(["2h","3s"],["As","Ks","Qs","Js"]),
              (["7h","7c"],["7s","2c","2s","3h"]),(["Ah","Th"],["Kh","Qh","Jh"])]
    for key in practice_keys():
        item=drill(key)
        if item["street"] in (1,2):
            examples.append((item["hole"],item["board"]))
    rng=random.Random(2912261018)
    for i in range(44):
        cards=rng.sample(CANONICAL_DECK,5+i%2)
        examples.append((cards[:2],cards[2:]))
    bad=[([],[]),(["As","As"],["Ad","Tc","Js"]),(["Ah","2d"],["2d","6s","9s"]),
         (["As","Kd"],["Ac","Kh","Qc","Th","Ts"]),(["As","Kd"],["Ac","Kh","11c"])]
    source=(WEB/"app.js").read_text(encoding="utf8")
    logic=source[source.index("function showdownScores("):source.index("function sameDeal(")]
    result=subprocess.run(["node","-e",logic+"""
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(row=>nextCardChoices(...row))));
    """],input=json.dumps(examples+bad),text=True,capture_output=True,check=True,timeout=20)
    all_results=json.loads(result.stdout)
    assert all_results[len(examples):]==[None]*len(bad)
    changes=set()
    for (hole,board),study in zip(examples,all_results[:len(examples)],strict=True):
        before=StandardHighHand.from_game("".join(hole),"".join(board))
        assert StandardHighHand.from_game("".join(study["before"]["cards"]))==before
        rows=study["entries"]
        assert len(rows)==50-len(board)
        assert {r["code"] for r in rows}==set(CANONICAL_DECK)-set(hole)-set(board)
        previous=None
        for r in rows:
            next_board=[*board,r["code"]]
            best=StandardHighHand.from_game("".join(hole),"".join(next_board))
            shown=r["best"]["cards"]
            assert len(set(shown))==len(shown)==5 and set(shown)<=set(hole)|set(next_board)
            assert StandardHighHand.from_game("".join(shown))==best
            assert best.entry.label.value==r["best"]["label"]
            assert previous is None or best<=previous
            previous=best
            assert r["sign"]==int(best>before)
            assert (r["index"]==0)==(best.entry.label!=before.entry.label)
            assert (r["index"]==-1)==(best==before)
            assert bool(r["part"])==(r["index"]>0)
            changes.add((r["index"]>0)-(r["index"]<0))
    assert changes=={-1,0,1}


def test_matchups_keep_opponent_pairs_fixed():
    from itertools import combinations
    examples=[
        (["Ad","Kc"],["2s","5s","7s"],"As"),
        (["Ac","2c"],["3c","4c","Ks"],"5c"),
        (["7h","7c"],["7s","2c","2s"],"2h"),
        (["2h","3s"],["As","Ks","Qs","Js"],"Ts"),
        (["5c","4c"],["7s","7h","9c","Kd"],"9s"),
        (["6s","7d"],["2h","3c","4c","As"],"5d"),
    ]
    bad=[(["As","Kd"],["5c","2s","Jc"],"As"),(["As","Kd"],["5c","2s","Jc"],"XX")]
    source=(WEB/"app.js").read_text(encoding="utf8")
    logic=source[source.index("function showdownScores("):source.index("function sameDeal(")]
    result=subprocess.run(["node","-e",logic+"""
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(row=>{
      const it=nextCardMatchups(...row);
      let step; do {step=it.next()} while (!step.done);
      return step.value;
    })));
    """],input=json.dumps(examples+bad),text=True,capture_output=True,check=True,timeout=20)
    results=json.loads(result.stdout)
    assert results[-len(bad):]==[None]*len(bad)
    for (hole,board,card),groups in zip(examples,results[:len(examples)],strict=True):
        remaining=sorted(set(CANONICAL_DECK)-set(hole+board+[card]))
        old=StandardHighHand.from_game("".join(hole),"".join(board))
        new=StandardHighHand.from_game("".join(hole),"".join(board)+card)
        branch={}
        for a,b in combinations(remaining,2):
            p=StandardHighHand.from_game(a+b,"".join(board))
            q=StandardHighHand.from_game(a+b,"".join(board)+card)
            branch[(a,b)]=3*(0 if old>p else 1 if old==p else 2)+(0 if new>q else 1 if new==q else 2)
        assert len(branch)==sum(map(len,groups))==(1035 if len(board)==3 else 990)
        for group,pairs in enumerate(groups):
            for cards in pairs:
                assert branch.pop(tuple(sorted(cards)))==group
        assert not branch
