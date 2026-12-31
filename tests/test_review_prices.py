"""Compare the review and practice UI with local engine data."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from riverlab import Match


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser logic")
def test_review_prices():
    rng = random.Random(2912260150)
    rows, expected, snapshots = [], [], []
    for i in range(160):
        hand = Hand(make_deal(2912260150, i), 20000, V1G)
        by_seat = [[], []]
        frames = []
        while not hand.over:
            snap = hand.snapshot(hand.actor)
            frames.append(dict(actor=snap.seat, street=snap.street, board=list(snap.board),
                               stacks=list(snap.stacks), bets=list(snap.bets), pot=snap.pot,
                               call=snap.bounds.call_add))
            action = rng.choice(snap.legal)
            # Include enough calls to reach later streets.
            if rng.random() < .55:
                action = "call" if snap.bounds.call_add else "check"
            elif snap.bounds.agg_min_to and rng.random() < .35:
                lo, hi = snap.bounds.agg_min_to, snap.bounds.agg_max_to
                total = rng.randint(lo, hi)
                kind = "raise" if snap.street == 0 or snap.bounds.call_add else "bet"
                action = f"allin:{hi}" if total == hi else f"{kind}:{total}"
            if hand.history and snap.bounds.call_add:
                by_seat[snap.seat].append(dict(
                    seat=snap.seat, street=snap.street, hole=list(snap.hole_own),
                    board=list(snap.board), pot=snap.pot, call=snap.bounds.call_add,
                    mine=snap.bets[snap.seat], theirs=snap.bets[1-snap.seat], action=action,
                ))
            hand.apply(action)
        for seat in (0, 1):
            rows.append(dict(h=Match(seat, hand).view()))
            expected.extend(by_seat[seat])
            snapshots.append(frames)
    assert {q["street"] for q in expected} == {0, 1, 2, 3}
    assert {q["seat"] for q in expected} == {0, 1}
    # Ignore old saves with no complete public action history.
    rows.extend([{"h": {"over": True}}, {"h": {"over": True, "board": [], "history": [None]}}])
    source = (Path(__file__).resolve().parents[1] / "web/app.js").read_text(encoding="utf8")
    logic = source[source.index("function reviewTimeline("):source.index("function startPrices(")]
    script = logic + """
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify([priceQuestions(rows),rows.map(row=>reviewTimeline(row.h))]));
    """
    result = subprocess.run(["node", "-e", script], input=json.dumps(rows), text=True,
                            capture_output=True, check=True, timeout=15)
    questions, actual = json.loads(result.stdout)
    assert questions == expected
    assert actual == snapshots + [[], []]


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser logic")
def test_browser_accepts_all_local_preflop_charts():
    from learning.ranges import charts

    source = (Path(__file__).resolve().parents[1] / "web/app.js").read_text(encoding="utf8")
    logic = source[source.index("const ranks ="):source.index("async function fetchRanges(")]
    script = logic + "console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8')).map(validChart)))"
    data = charts()
    result = subprocess.run(["node", "-e", script], input=json.dumps(data), text=True,
                            capture_output=True, check=True, timeout=15)
    assert json.loads(result.stdout) == [True] * 9

@pytest.mark.parametrize("p,expected", [
    (0, "0%"), (.00003, "<0.1%"), (.001, "0.1%"), (.04949, "4.9%"),
    (.0495, "<5%"), (.049999, "<5%"), (.05, "5%"), (.1255, "12.6%"),
    (.999, "99.9%"), (.99997, ">99.9%"), (1, "100%"),
])
def test_frequency_precision(p, expected):
    from learning.display import frequency

    assert frequency(p) == expected


def test_drill_description_preserves_rare_actions(monkeypatch):
    from learning import drills

    row = dict(hole=["As", "Js"], board=["2h", "4s", "9d"],
               actions=["Check", "Bet 100"], mix=[.00003, .99997], evs=[0, 6])
    monkeypatch.setattr(drills, "_lookup", lambda key: row)
    answer = drills.grade("sample", 0)
    assert "Check <0.1%" in answer["reason"]
    assert answer["mix"] == row["mix"]
    assert "Bet 100 >99.9%" in drills.grade("sample", 1)["reason"]


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser logic")
def test_reject_unreliable_replay_frames():
    hand = Hand(make_deal(2912260205, 0), 20000, V1G)
    for action in ["call", "check", "check", "bet:105", "raise:357", "fold"]:
        hand.apply(action)
    view = Match(1, hand).view()
    moves = view["history"]
    shown=Hand(make_deal(2912260205, 1),20000,V1G)
    shown.apply("allin:20000")
    shown.apply("call")
    showdown=Match(0,shown).view()
    records = [view, dict(view,villain=view["hole"]), showdown,
               dict(showdown,board=[]), dict(showdown,villain=showdown["hole"]),
               dict(showdown,villain=showdown["board"][:1]),
               dict(view, history=moves[:-1]), dict(view, board=[]),
               dict(view, over=False), dict(view, history=moves+[moves[-1]]),
               dict(view, hole=["As","As"]), dict(view, board=["Kh","Kh","4c"]),
               dict(view, board=[*view["hole"],"Kd"]), dict(view, hole=["KX","Js"])]
    for i, changes in [(0, {"add": 100}), (1, {"seat": 1}), (2, {"street": 2}),
                       (3, {"token": "bet:104"}), (4, {"add": -1}), (5, {"add": 1})]:
        bad = moves.copy()
        bad[i] = dict(moves[i], **changes)
        records.append(dict(view, history=bad))
    source = (Path(__file__).resolve().parents[1] / "web/app.js").read_text(encoding="utf8")
    logic = source[source.index("function reviewTimeline("):source.index("function startPrices(")]
    script = logic + """
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(h=>[reviewTimeline(h).length,priceQuestions([{h}]).length])));
    """
    result = subprocess.run(["node", "-e", script], input=json.dumps(records), text=True,
                            capture_output=True, check=True, timeout=15)
    assert json.loads(result.stdout) == [[6, 1], [6, 1], [2, 1]] + [[0, 0]] * (len(records)-3)


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser logic")
def test_saved_live_hands_survive_validation():
    hands = []
    for i in range(18):
        hand = Hand(make_deal(2912260213, i), 20000, V1G, action_key=f"review-check/{i}")
        game = Match(1, hand)
        game.step(["fold","raise:317","allin:20000"][i%3])
        while not hand.over:
            game.step("call" if hand.bounds().call_add else "check")
        hands.append(dict(game.view(), time=1800000000000+i))
    state = dict(hands=hands, queue=[], count=18, otherField="preserve",
                 strengths={"One pair": {"n":5, "total":.05}})
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = source[source.index("const emptyProgress ="):source.index("let lastSave =")] + """
    readProgress(JSON.parse(require('fs').readFileSync(0,'utf8')));
    console.log(JSON.stringify({saved,storageWarning}));
    """
    result = subprocess.run(["node", "-e", script], input=json.dumps(state), text=True,
                            capture_output=True, check=True, timeout=15)
    output = json.loads(result.stdout)
    assert output["storageWarning"] == ""
    for k,v in state.items():
        assert output["saved"][k] == json.loads(json.dumps(v))



@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser logic")
def test_browser_accepts_all_local_questions():
    from learning import drills

    questions = [drills.drill(key) for key in drills.practice_keys()]
    questions.extend({k: row[k] for k in drills.PUBLIC} for row in drills._FALLBACK.values())
    source = (Path(__file__).resolve().parents[1] / "web/app.js").read_text(encoding="utf8")
    script = source[source.index("function validDrill("):source.index("function validGrade(")] + """
    const rows = JSON.parse(require('fs').readFileSync(0, 'utf8'));
    console.log(JSON.stringify(rows.filter(row=>!validDrill(row)).map(row=>row.key)));
    """
    result = subprocess.run(["node", "-e", script], input=json.dumps(questions), text=True,
                            capture_output=True, check=True, timeout=15)
    assert not json.loads(result.stdout)


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser logic")
def test_bluff_prices_follow_actual_chips_added(monkeypatch):
    # Generate real controller notes in both seats. Script the opponent moves
    # so raises, reraises and a river all-in reach the same review path.
    import riverlab
    lines = [
        ["raise:300", "call", "check", "check", "check", "check",
         "bet:300", "raise:900", "raise:1800", "fold"],
        ["call", "check", "check", "check", "check", "check",
         "check", "bet:157", "raise:431", "allin:19900", "call"],
    ]
    monkeypatch.setattr(riverlab, "decide", lambda s: ({}, "Test", "Scripted"))
    payload, expected = [], []
    for i, moves in enumerate(lines):
        for seat in (0, 1):
            hand = Hand(make_deal(2912260330, i), 20000, V1G)
            game = Match(seat, hand)
            monkeypatch.setattr(riverlab, "pick", lambda *_: moves[len(hand.history)])
            while not hand.over:
                game.step(moves[len(hand.history)] if hand.actor == seat else None)
            view = game.view()
            payload.append(view)
            for note, move in zip(view["review"], view["history"], strict=True):
                if "sizing" not in note:
                    continue
                add = move["add"]
                price = 100*add/note["sizing"]["pot"]
                expected.append(f"{add:,} chips at risk, {price:.2f}% folds" if note["street"]==3 else "")
    assert len(expected)==7
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = ("const number=n=>n.toLocaleString('en-US');" +
              source[source.index("function reviewTimeline("):source.index("function priceQuestions(")] +
              source[source.index("function priceDigits("):source.index("function updateComparison(")] + """
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    const output=[];
    for (const row of rows) {
      const frames=reviewTimeline(row);
      row.review.forEach(({action,sizing},i)=>{
        if (!sizing) return;
        const html=compareSizes(sizing,frames[i],action);
        if (!html) throw Error('Missing comparison '+action);
        output.push(html.match(/Played &middot; ([^<]+)/)?.[1] ?? '');
      });
    }
    console.log(JSON.stringify(output));
    """)
    result = subprocess.run(["node","-e",script],input=json.dumps(payload),text=True,
                            capture_output=True,check=True,timeout=15)
    assert json.loads(result.stdout)==expected


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser logic")
def test_range_returns_and_ties():
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = "const number=String;" + source[source.index("function priceDigits("):source.index("function reviewReason(")] + source[source.index("function rangeSummary("):source.index("function setupRange(")] + """
    const sets=[[],[{wins:0,ties:2,losses:2}],[{wins:1,ties:1,losses:2}],
                [{wins:0,ties:0,losses:4}],[{wins:1,ties:0,losses:0},{wins:0,ties:1,losses:0}]];
    console.log(JSON.stringify(sets.map(g=>rangeSummary(g,200,600)).concat(
        rangeSummary(sets[2],247.5,1077.5),rangeSummary(sets[2],0,0))));
    """
    result = subprocess.run(["node","-e",script],text=True,capture_output=True,check=True,timeout=10)
    empty,tie,call,fold,combo,fractional,unpriced=json.loads(result.stdout)
    assert "Select at least" in empty and "%" not in empty
    assert "25.00%" in tie and "equal value" in tie
    assert "37.50%" in call and "Calling returns 100 chips" in call
    assert "Folding returns 200 chips" in fold
    assert "75.00%" in combo and "Calling returns 400 chips" in combo
    assert "Calling returns 249.38 chips" in fractional
    assert "37.50%" in unpriced and "break even" not in unpriced

@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser logic")
def test_weighted_ranges_against_exact_fractions():
    from fractions import Fraction
    import re

    rng=random.Random(2912260439)
    cases=[]
    for _ in range(120):
        # Two, three or more types can have different relative likelihoods.
        groups=[dict(wins=rng.randrange(200),ties=0,losses=rng.randrange(200),
                     weight=rng.choice([1,5,10,25,50,75,100])) for i in range(rng.randrange(2,6))]
        groups[0]["ties"]=rng.randrange(30)
        cases.append([groups,rng.randrange(1,1000)/2,1800.5])
    for w in (1,25,100,0,101,0.5,None):
        cases.append([[dict(wins=1,ties=0,losses=0,weight=w),
                       dict(wins=0,ties=0,losses=3,weight=25)],200,600])
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script="const number=String;"+source[source.index("function priceDigits("):source.index("function reviewReason(")] + source[source.index("function rangeSummary("):source.index("function setupRange(")]+"""
    const tests=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(tests.map(row=>rangeSummary(...row))));
    """
    out=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,
                       capture_output=True,check=True,timeout=15)
    rows=json.loads(out.stdout)
    for (groups,price,pot),html in zip(cases[:-4],rows[:-4],strict=True):
        wins,ties,losses=[sum(g[k]*g["weight"] for g in groups) for k in ("wins","ties","losses")]
        share=Fraction(2*wins+ties,2*(wins+ties+losses))
        gap=share*Fraction(pot+price)-Fraction(price)
        assert abs(float(re.search(r"([0-9.]+)% share",html)[1])-100*float(share))<=.0050001
        if not gap:
            assert "equal value" in html
        else:
            assert ("Calling returns" if gap>0 else "Folding returns") in html
            if abs(gap)>=.01:
                assert abs(float(re.search(r"returns ([0-9.]+) chip",html)[1])-abs(float(gap)))<=.0050001
    assert "Folding returns" in rows[-7] and "equal value" in rows[-6] and "Calling returns" in rows[-5]
    assert all("valid weight" in h and "returns" not in h for h in rows[-4:])


@pytest.mark.skipif(not shutil.which("node"),reason="Node required for chip preview")
def test_wager_preview_against_independent_chip_movements():
    rng=random.Random(2912260649)
    inputs,expected=[],[]
    coverage=set()
    for i in range(120):
        hand=Hand(make_deal(2912260649,i),20000,V1G)
        while not hand.over:
            seat=hand.actor
            s=hand.snapshot(seat)
            low,high=s.bounds.agg_min_to,s.bounds.agg_max_to
            if low is None or rng.random()<.57:
                hand.apply("call" if s.bounds.call_add else "check")
                continue
            total=rng.choice((low,high,rng.randint(low,high)))
            frame=dict(pot=s.pot,stacks=list(s.stacks),bets=list(s.bets),seat=seat,min_to=low,max_to=high)
            inputs.extend([[frame,v] for v in [low-1,high+1,low+.5,total]])
            action="allin" if total==high else "raise" if s.street==0 or s.bounds.call_add else "bet"
            coverage.add((action,s.street))
            hand.apply(f"{action}:{total}")
            after=hand.snapshot(1-seat)
            price=after.bounds.call_add
            expected.extend([None,None,None,dict(added=s.stacks[seat]-after.stacks[seat],
                left=after.stacks[seat],reply=price,called=after.pot+price)])
    assert len(inputs)>400 and {street for _,street in coverage}=={0,1,2,3}
    assert {kind for kind,_ in coverage}=={"allin","raise","bet"}
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=source[source.index("function wagerChips("):source.index("function sizePreview(")]
    script=logic+"""
    const inputs=JSON.parse(require("fs").readFileSync(0,"utf8"));
    console.log(JSON.stringify(inputs.map(([h,n])=>wagerChips(h,n))));
    """
    out=subprocess.run(["node","-e",script],input=json.dumps(inputs),text=True,
                       check=True,capture_output=True,timeout=15)
    assert json.loads(out.stdout)==expected


@pytest.mark.skipif(not shutil.which("node"),reason="Node required for preset checks")
def test_pot_shortcuts_follow_the_engine_after_blinds_calls_and_reraises():
    from fractions import Fraction
    actions=[
        [],["call"],["raise:317"],["raise:317","raise:981"],
        ["raise:317","call"],["raise:317","call","check","bet:473"],
        ["raise:300","call","check","check","bet:200"],
        ["raise:300","call","check","check","bet:400","raise:1201"],
        ["raise:313","call","check","check","check","check","check"],
        ["raise:10000","call","check"],["raise:19999","call"],["allin:20000"]]
    cases=[]
    for i,line in enumerate(actions):
        game=Hand(make_deal(2912260651,i),20000,V1G)
        for move in line:
            game.apply(move)
        s=game.snapshot(game.actor)
        cases.append(dict(pot=s.pot,seat=s.seat,bets=list(s.bets),stacks=list(s.stacks),
                          call_add=s.bounds.call_add,min_to=s.bounds.agg_min_to,max_to=s.bounds.agg_max_to))
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=source[source.index("function fractionTotals("):source.index("function fractionPicker(")]
    result=subprocess.run(["node","-e",logic+"""
    console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0,'utf8')).map(fractionTotals)));
    """],input=json.dumps(cases),text=True,capture_output=True,check=True,timeout=10)
    options=json.loads(result.stdout)
    assert options[0][0]=={"total":200,"label":"50%"}
    assert {"total":700,"label":"50%"} in options[6]  # 200 plus half of 1,000
    assert options[-2:]==[[],[]]
    for i,(state,menu) in enumerate(zip(cases,options,strict=True)):
        before=state["bets"][1-state["seat"]]
        matched=40000-2*min(state["stacks"])
        for entry in menu:
            label=entry["label"]
            ratio=Fraction(label[:-1])/100 if label.endswith("%") else Fraction(label)
            risk=entry["total"]-before
            assert Fraction(-1,2)<=(matched*ratio-risk)<Fraction(1,2)
            replay=Hand(make_deal(2912260651,i),20000,V1G)
            for move in actions[i]:
                replay.apply(move)
            kind="raise" if not replay.street or state["call_add"] else "bet"
            if entry["total"]==state["max_to"]:
                kind="allin"
            replay.apply(f"{kind}:{entry['total']}")
            assert replay.snapshot(replay.actor).bounds.call_add==risk


@pytest.mark.skipif(not shutil.which("node"),reason="Node required for chip review")
def test_chip_lines_reconcile_to_final_matched_pot():
    rng=random.Random(2912260656)
    inputs,expected=[],[]
    for i in range(96):
        game=Hand(make_deal(2912260656,i),20000,V1G)
        while not game.over:
            s=game.snapshot(game.actor)
            action=rng.choice(s.legal)
            if rng.random()<.45:
                action="call" if s.bounds.call_add else "check"
            move=game.apply(action)
            inputs.append([dict(pot=s.pot,call=s.bounds.call_add),dict(add=move.add,token=move.token)])
            if move.token=="fold":
                matched=2*abs(game.payoffs()[0])
                expected.append(dict(before=s.pot,returned=s.pot-matched,after=matched))
            else:
                matched=40000-2*min(s.stacks)
                extra=move.pot_after-matched
                expected.append(dict(before=s.pot,added=move.pot_after-s.pot,call=matched-s.pot,
                                     after=move.pot_after,extra=extra,percent=100*extra/matched))
        assert expected[-1]["after"]==Match(0,game).view()["pot"]
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=source[source.index("function moveChips("):source.index("function chipLine(")]
    result=subprocess.run(["node","-e",logic+"""
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(pair=>moveChips(...pair))));
    """],input=json.dumps(inputs),text=True,capture_output=True,check=True,timeout=10)
    assert json.loads(result.stdout)==expected


@pytest.mark.skipif(not shutil.which("node"), reason="Requires Node")
def test_every_saved_river_price_before_raises_is_from_the_same_move():
    from oracle.clean_data import flop_class, split_for

    lines = [
        ("bet:300","raise:900","raise:1800","fold"),
        ("check","bet:200","raise:600","raise:2400","fold"),
        ("bet:300","raise:900","allin:19700","call"),
        ("check","bet:300","call"),
        ("bet:19699","allin:19700","call"),
        ("check","check"),
    ]
    deals=(make_deal(202612292256,i) for i in range(1000))
    valid=(d for d in deals if split_for(flop_class("".join(d.flop)))=="validation")
    hands,expected=[],[]
    for line in lines:
        game=Hand(next(valid),20000,V1G)
        by_seat=[[],[]]
        for i,token in enumerate(("raise:300","call","check","check","check","check",*line)):
            snap=game.snapshot(game.actor)
            if snap.street==3 and snap.bounds.call_add:
                by_seat[snap.seat].append(dict(index=i,cost=snap.bounds.call_add,pot=snap.pot,action=token))
            game.apply(token)
        for seat in (0,1):
            view=Match(seat,game).view()
            hands.extend([view,dict(view,profit=view["profit"]+1),
                          dict(view,pot=view["pot"]+1),dict(view,history=view["history"][1:])])
            expected.extend([by_seat[seat],[],[],[]])
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script=source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    script+=source[source.index("function endedByFold("):source.index("function replayBounds(")]
    script+=source[source.index("function savedRiverPrices("):source.index("function pricePicker(")]
    script+="""
    const hands=JSON.parse(require("fs").readFileSync(0,"utf8"));
    const filters=['any','raise','call','fold'].map(response=>
      reviewRows(hands,{...defaultReviewFilters,street:'river-repeat',response}).map(r=>[r.index,r.matches]));
    console.log(JSON.stringify([hands.map(h=>savedRiverPrices(h,reviewTimeline(h))),filters]));
    """
    out=subprocess.run(["node","-e",script],input=json.dumps(hands),text=True,capture_output=True,
                       check=True,timeout=10)
    results,filters=json.loads(out.stdout)
    assert results==expected
    for mode,rows in zip(("any","raise","call","fold"),filters,strict=True):
        matches=[]
        for i,events in enumerate(expected):
            if len(events)<2:
                continue
            moves=[e["index"] for e in events if mode=="any" or
                   mode==("raise" if ":" in e["action"] else e["action"])]
            if moves:
                matches.append([i,moves])
        assert rows==matches
    assert any(len(items)==2 for items in expected)
    assert any(item["cost"]==1 for items in expected for item in items)


@pytest.mark.skipif(not shutil.which("node"), reason="Requires Node")
def test_call_instead_of_a_river_raise_or_fold():
    from oracle.clean_data import flop_class, split_for

    games = (make_deal(202612292328,i) for i in range(2000))
    sample = (d for d in games if split_for(flop_class("".join(d.flop))) == "validation")
    views, expected = [], []
    results = set()
    for i,deal in zip(range(36),sample):
        river = [
            ("bet:300","raise:900","raise:1800","fold"),
            ("check","bet:200","raise:600","raise:2400","fold"),
            ("bet:19699","allin:19700","fold"),
            ("check","bet:150","raise:300","raise:450","raise:600","fold"),
        ][i%4]
        game = Hand(deal,20000,V1G)
        branches = []
        for token in ("raise:300","call","check","check","check","check",*river):
            if game.street==3 and game.bounds().call_add:
                fold,call = Hand(deal,20000,V1G),Hand(deal,20000,V1G)
                for m in game.history:
                    fold.apply(m.token)
                    call.apply(m.token)
                fold.apply("fold")
                call.apply("call")
                seat = game.actor
                assert fold.over and call.over
                branches.append((len(game.history),seat,fold.payoffs()[seat],call.payoffs()[seat]))
            game.apply(token)
        for step,seat,fold,call in branches:
            view = Match(seat,game).view()
            sign = (call>0)-(call<0)
            results.add(sign)
            views.append([view,step,sign])
            expected.append(dict(sign=sign,fold=fold,call=call,vsFold=call-fold,vsPlayed=call-view["profit"]))
    assert {-1,1} <= results
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script=source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    script+=source[source.index("function endedByFold("):source.index("function replayBounds(")]
    script+=source[source.index("function savedRiverPrices("):source.index("function setupFoldedRiver(")]
    script+="""
    const hands=JSON.parse(require("fs").readFileSync(0,"utf8"));
    const results=hands.map(([h,step,sign])=>{
        const price=savedRiverPrices(h,reviewTimeline(h)).find(p=>p.index===step);
        return foldedRiverOutcomes(price,h.profit,{wins:430,ties:20,losses:540}).find(r=>r.sign===sign);
    });
    const split=foldedRiverOutcomes({cost:1,pot:39999},-19999,{wins:0,ties:990,losses:0});
    console.log(JSON.stringify([results,split]));
    """
    out=subprocess.run(["node","-e",script],input=json.dumps(views),text=True,capture_output=True,
                       check=True,timeout=12)
    actual,split=json.loads(out.stdout)
    assert actual==expected
    assert split==[dict(sign=0,call=0,fold=-19999,vsFold=19999,vsPlayed=19999)]

