"""Compare visible histories and the fractional prices used by solver drills."""
import json

import pytest

from learning import drills
from scripts import audit_practice as check


def test_fallback_questions_match_their_prices():
    for key,row in drills._FALLBACK.items():
        check.source(key,row)
        check.decision(row)


def example():
    return dict(pot_type="srp200_lab", street=1, seat=1, pot=1077.5, stacks=[19337.5,19585],
                actions=["Fold","Call"],history=["Flop seat 0 Check","Flop seat 1 Bet 165 (33%)",
                                                "Flop seat 0 Raise 412.50"])


@pytest.mark.parametrize("bad", [
    {"pot":1077}, {"stacks":[19337,19585.5]}, {"seat":0}, {"street":2},
    {"actions":["Check","Bet 100 (33%)"]}, {"actions":["Fold","Call","Raise 20100"]},
    {"history":["Flop seat 1 Check"]}, {"history":["Flop seat 0 Bet 165 (75%)"]},
    {"history":["Flop seat 0 Bet 165 (33%)","Flop seat 1 Fold"]},
])
def test_reject_inconsistent_history(bad):
    row = example()
    check.decision(row)
    with pytest.raises(ValueError):
        check.decision({**row, **bad})


def test_training_source_matches_visible_cards():
    key = next(iter(drills._FALLBACK))
    row = drills._FALLBACK[key]
    for changes in (dict(source_line=1),dict(source_file="train/../validation/data.jsonl.gz"),
                    dict(hole=[row["board"][0],row["hole"][1]]),dict(unrelated="private")):
        with pytest.raises(ValueError):
            check.source(key,{**row,**changes})


def test_predictions_refer_to_the_same_actions(tmp_path,monkeypatch):
    path = tmp_path/"drills.json"
    bank = drills._FALLBACK
    monkeypatch.setattr(drills,"BANK",path)
    path.write_text(json.dumps(bank))
    model = {k:dict(actions=r["actions"],mix=r["mix"]) for k,r in bank.items()}
    folds = {k:dict(acpc=0,trace=1) for k,r in bank.items() if "Fold" in r["actions"]}
    pred = tmp_path/"drill_predictions.json"
    pred.write_text(json.dumps(model))
    (tmp_path/"fold_predictions.json").write_text(json.dumps(folds))
    check.audit()
    row = next(iter(model.values()))
    row["actions"]=row["actions"][::-1]
    pred.write_text(json.dumps(model))
    with pytest.raises(ValueError,match="Invalid practice estimate"):
        check.audit()

@pytest.mark.parametrize("label", ["Raise 659.99", "Raise 412.5", "Fold", "Call"])
def test_minimum_reraise_and_passive_menu(label):
    row = example()
    # Paid 165, now facing 412.50. The last increase was 247.50.
    check.decision(dict(row, actions=["Fold","Call","Raise 660"]))
    with pytest.raises(ValueError):
        check.decision(dict(row, actions=["Fold","Call",label]))


def test_short_shove_is_the_only_exception():
    # A player has bet 10,000 into 500. The other has 19,750 chips left.
    row = dict(pot_type="srp200_lab", street=1, seat=1, pot=10500, stacks=[9750,19750],
               history=["Flop seat 0 Bet 10000 (2000%)"], actions=["Fold","Call","Raise 19750"])
    check.decision(row)
    with pytest.raises(ValueError, match="below minimum"):
        check.decision(dict(row, actions=["Fold","Call","Raise 19749"]))
    with pytest.raises(ValueError, match="below minimum"):
        check.check_price("Bet 95 (19%)",500,[0,0],0)
    with pytest.raises(ValueError, match="No decision"):
        check.decision(dict(row, history=row["history"]+["Flop seat 1 Raise 19750","Flop seat 0 Call"]))


def test_price_aliases_and_malformed_decisions():
    row = example()
    with pytest.raises(ValueError, match="Repeated wager size"):
        check.decision(dict(row, actions=["Fold","Call","Raise 660","Raise 660.00"]))
    for bad in (dict(street=True), dict(seat=True), dict(history=[None])):
        with pytest.raises(ValueError):
            check.decision(dict(row, **bad))


def test_payoff_bounds_respect_future_betting():
    row = dict(example(),street=3,evs=[0.0001,-247.5])
    check.payoffs(row)
    for bad in ([1,200], [0,-247.51], [0,1077.51], [0,50000]):
        with pytest.raises(ValueError):
            check.payoffs(dict(row, evs=bad))
    check.payoffs(dict(row, street=2, evs=[0,3000]))
    free = dict(row,stacks=[19750,19750],pot=500,actions=["Check","Bet 500 (100%)"],evs=[501,680])
    with pytest.raises(ValueError, match="showdown"):
        check.payoffs(free)
    check.payoffs(dict(free,seat=0))
    with pytest.raises(ValueError, match="showdown"):
        check.payoffs(dict(row,street=1,pot=39500,stacks=[0,500],evs=[-0.0009,39500.0009]))


@pytest.mark.parametrize("hole,board,limits",[
    ("3d 4c","Ah Kh Qh Jh Th",(415,415)),
    ("As 3d","Ah Ac Ad 2h 3s",(1077.5,1077.5)),
    ("3d 4c","2d 2c 2h 2s 5c",(-247.5,415)),
    ("As 3h","2d 2c 2h 2s 5c",(415,1077.5)),
    ("Ks Qc","2d 2c 2h 2s 5c",(-247.5,1077.5)),
])
def test_closing_call_requires_a_possible_showdown(hole,board,limits):
    row=dict(example(),hole=hole.split(),board=board.split(),street=3)
    low,high=limits
    assert check.showdown_limits(dict(row,evs=[0,(low+high)/2]))==limits
    for impossible in [low-.01,high+.01]:
        with pytest.raises(ValueError,match="visible cards"):
            check.showdown_limits(dict(row,evs=[0,impossible]))


def test_check_back_always_splits_on_royal_board_but_first_check_can_face_a_bet():
    row=dict(street=3,seat=1,hole=["2h","3s"],board="Ah Kh Qh Jh Th".split(),
             pot=501,stacks=[19749.5,19749.5],actions=["Check","Bet 501 (100%)"],evs=[250.5001,450])
    assert check.showdown_limits(row)==(250.5,250.5)
    with pytest.raises(ValueError,match="visible cards"):
        check.showdown_limits(dict(row,evs=[400,450]))
    assert check.showdown_limits(dict(row,seat=0,evs=[400,450])) is None
    assert check.showdown_limits(dict(row,street=2)) is None

