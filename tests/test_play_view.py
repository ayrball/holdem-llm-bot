"""Exercise the browser's public table validation against full PokerKit games."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

import riverlab
from engine.deal import make_deal
from engine.hand import Hand, V1G

pytestmark=pytest.mark.skipif(not shutil.which("node"), reason="Browser logic needs Node")


def accept(views):
    app=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=app[app.index("function reviewTimeline("):app.index("function priceQuestions(")]
    result=subprocess.run(["node","-e",logic+"""
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(validHandView)));
    """],input=json.dumps(views),text=True,capture_output=True,check=True,timeout=10)
    return json.loads(result.stdout)


def test_public_states_at_both_seats(monkeypatch):
    lines = [
        ["fold"],
        ["allin:20000","call"],
        ["raise:19999","call","allin:1","fold"],
        ["call","check","bet:100","raise:19800","allin:19900","call"],
        ["raise:250","raise:875","call","bet:578","raise:1734","fold"],
        ["raise:317","call","check","check","check","check","check","check"],
        ["raise:250","call","check","bet:165","call","bet:150","call","bet:320","raise:1020","fold"],
    ]
    views=[]
    for i,moves in enumerate(lines):
        for seat in (0,1):
            hand=Hand(make_deal(2912260401,i),20000,V1G)
            game=riverlab.Match(seat,hand)
            monkeypatch.setattr(riverlab,"decide",lambda _:({moves[len(hand.history)]:1},"Test","Scripted"))
            game.step()
            views.append(game.view())
            while not hand.over:
                game.step(moves[len(hand.history)])
                views.append(game.view())
    results=accept(views)
    assert all(results), [view for ok,view in zip(results,views) if not ok]


def test_reject_inconsistent_hands_and_private_fields():
    table=riverlab.Table()
    view=table.play({"seat":1})
    variants=[dict(view,**change) for change in (
        dict(hole=["Ac","Ac"]),dict(villain=["Ac","Ad"]),dict(stacks=[19901,19949]),
        dict(seq=5),dict(min_to=201),dict(max_to=19950),dict(legal=["check"]),
        dict(legal=["fold","call","bet:250"]),dict(legal=["fold","call","raise:199"]),
        dict(legal="fold"),dict(board=["Ah"]),dict(tip="private"),dict(history=[None]),
        dict(pot=149),dict(bets=[101,49]),dict(call_add=49),dict(returned=50),dict(over=True),
    )]
    end=table.play(dict(id=view["id"],seq=1,action="fold"))
    variants.extend(dict(end,**change) for change in (
        dict(profit=0),dict(returned=0),dict(returned_to=1),dict(pot=150),
        dict(bets=[50,50]),dict(min_to=100),dict(max_to=20000),dict(showdown=None),
        dict(stacks=[20000,20000]),dict(showdown="Private"),dict(review=[]),
        dict(villain=["Ah","Qd"]),dict(history=[]),dict(review=[None]),
        dict(review=[dict(end["review"][0],mix={"bad":1})]),
    ))
    assert accept([view,end,*variants])==[True,True]+[False]*len(variants)


def test_explanations_follow_the_actual_response():
    from learning import strategy

    data=[]
    expected=[]
    for opening in (200,250,317):
        h=Hand(make_deal(2912260408,opening),20000,V1G)
        for token in (f"raise:{opening}","call","check",f"bet:{opening}"):
            actor=h.actor
            snap=h.snapshot(actor)
            price=riverlab.custom_price(snap,token)
            h.apply(token)
            if not price:
                continue
            _,source,_=riverlab.decide(h.snapshot(h.actor))
            if token=="raise:200":
                assert source=="Preflop Lab 2 BB"
            if token in ("bet:200","bet:250") and strategy.ready():
                assert source=="Half-pot estimate"
            data.append([dict(action=token,custom=price),
                         dict(actor=actor,bets=snap.bets,pot=snap.pot),dict(source=source)])
            expected.append({"Preflop Lab 2 BB":"200-chip opening raise",
                             "Half-pot estimate":"half-pot flop estimate",
                             "Equity fallback":"random hand"}[source])
    app=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=app[app.index("function priceDigits("):app.index("function callOdds(")]
    output=subprocess.run(["node","-e","const number=String,percent=String;"+logic+"""
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(([item,frame,response])=>[
      customPrice(item,frame,response),customPrice(item,frame,null),
      customPrice(item,{...frame,pot:frame.pot+1},response)])));
    """],input=json.dumps(data),text=True,check=True,capture_output=True,timeout=15)
    for (actual,unknown,mismatch),label in zip(json.loads(output.stdout),expected,strict=True):
        assert label in actual
        assert ("random hand" in actual)==(label=="random hand")
        assert label not in unknown and "random hand" not in unknown
        assert not mismatch

def test_continuity_of_hand_before_scoring():
    app=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic=app[app.index("function sameDeal("):app.index("function validHandView(")]
    result=subprocess.run(["node","-e",logic+"""
    const saved={id:"a",seat:0,seq:2,hole:["Ah","3s"],board:["Ac","Qs","Jd"],
      history:[{seat:1,street:0,token:"raise:250",add:200},{seat:0,street:0,token:"call",add:150}]};
    const reply={...saved,seq:3,board:[...saved.board,"Qh"],history:[...saved.history,
      {seat:0,street:1,token:"check",add:0},{seat:1,street:1,token:"check",add:0}]};
    const agrees=changes=>sameDeal(saved,{id:"a"},{...reply,...changes});
    console.log(JSON.stringify([agrees({}),sameDeal(null,{resume:"a"},reply),
      sameDeal(null,{seat:0},reply),sameDeal(null,{seat:1},reply),
      agrees({id:"b"}),agrees({seat:1}),agrees({seq:1}),agrees({hole:["Ad","3s"]}),
      agrees({board:["Ac","Qs","Js","Qh"]}),agrees({history:[]}),
      agrees({history:[{...saved.history[0],token:"raise:200"},...reply.history.slice(1)]})]));
    """],text=True,capture_output=True,check=True,timeout=10)
    assert json.loads(result.stdout)==[True]*3+[False]*8


def test_showdown_rejects_balanced_but_incorrect_payout(monkeypatch):
    hand=Hand(make_deal(2912260416,0),20000,V1G)
    game=riverlab.Match(1,hand)
    monkeypatch.setattr(riverlab,"decide",lambda _:({"call":1},"Test","Scripted"))
    game.step()
    game.step("allin:20000")
    result=game.view()
    false_profit=0 if result["profit"] else 20000
    wrong=dict(result,profit=false_profit,stacks=[20000-false_profit,20000+false_profit])
    corrupt = [
        wrong, dict(result,bets=[20000,20000]), dict(result,min_to=100), dict(result,max_to=20000),
        dict(result,showdown=""), dict(result,showdown=["damaged"]),
        dict(result,showdown="You held one pair. Your opponent held four of a kind."
             if "four of a kind" not in result["showdown"] else
             "You held high card. Your opponent held one pair."),
    ]
    assert accept([result,*corrupt])==[True]+[False]*len(corrupt)


def test_reject_illegal_frequencies_even_when_they_add_up_to_one(monkeypatch):
    # The player raises to 317, then faces a half-pot bet.
    moves=["raise:317","call","bet:317","raise:951","call","check","check","check","check"]
    hand=Hand(make_deal(2912260653,0),20000,V1G)
    game=riverlab.Match(1,hand)
    monkeypatch.setattr(riverlab,"decide",lambda _:({moves[len(hand.history)]:1},"Test","Scripted"))
    game.step()
    while not hand.over:
        game.step(moves[len(hand.history)])
    view=game.view()
    def changed(i,**fields):
        items=list(view["review"])
        items[i]=dict(items[i],**fields)
        return dict(view,review=items)
    good=[view,changed(0,mix={"fold":0,"raise:200":.5,"allin:20000":.5}),
          changed(3,mix={"call":.4,"raise:634":.6}),
          changed(4,mix={"raise:1585":.5,"call":.5})]
    bad=[changed(i,mix={token:1}) for i,token in (
        (0,"check"),(0,"raise:199"),(0,"raise:20000"),(0,"bet:250"),
        (1,"raise:533"),(1,"check"),(2,"call"),(2,"fold"),(2,"raise:317"),
        (2,"bet:99"),(2,"allin:19682"),(3,"raise:633"),(4,"raise:1584"),
        (5,"bet:20000"),(6,"raise:200"),(8,"fold"))]
    bad.extend([changed(0,source=""),changed(1,reason=None),changed(2,mix={"bet:317":1,"call":0})])
    assert accept(good+bad)==[True]*len(good)+[False]*len(bad)


def test_accept_all_engine_menu_options_including_unselected_actions(monkeypatch):
    import random
    rng=random.Random(2912260654)
    rows=[]
    def menu(snapshot):
        return ({token:1/len(snapshot.legal) for token in snapshot.legal},"Menu","Every legal option")
    monkeypatch.setattr(riverlab,"decide",menu)
    for i in range(96):
        game=riverlab.Match(i%2,Hand(make_deal(2912260654,i),20000,V1G))
        game.step()
        while not game.hand.over:
            s=game.hand.snapshot(game.seat)
            action="call" if s.bounds.call_add else "check"
            if rng.random()<.45 and s.bounds.agg_min_to is not None:
                n=rng.randint(s.bounds.agg_min_to,s.bounds.agg_max_to)
                verb="raise" if s.bounds.call_add or not s.street else "bet"
                if n==s.bounds.agg_max_to:
                    verb="allin"
                action=f"{verb}:{n}"
            game.step(action)
        rows.append(game.view())
    assert all(accept(rows))


def test_reject_zero_bot_probability_and_nonstandard_fold_text(monkeypatch):
    from copy import deepcopy
    from oracle.clean_data import flop_class, split_for

    deals = (make_deal(202612292236,i) for i in range(300))
    valid = (d for d in deals if split_for(flop_class("".join(d.flop)))=="validation")
    views = []
    for response in ("call","fold"):
        game=riverlab.Match(1,Hand(next(valid),20000,V1G))
        def estimate(s):
            if s.seat==1:
                # A valid human choice outside the strategy must still be accepted.
                return {"fold":1,"allin:20000":0},"Preflop Lab","Example."
            return {response:1},"Preflop Lab","Example."
        monkeypatch.setattr(riverlab,"decide",estimate)
        game.step()
        game.step("allin:20000")
        view=game.view()
        views.append(view)
        bad=deepcopy(view)
        if response=="call":
            bad["review"][1]["mix"]={"fold":1,"call":0}
        else:
            bad["review"][1]["reason"]="The opponent had two aces."
        views.append(bad)
    assert accept(views)==[True,False,True,False]

