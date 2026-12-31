"""Independent acceptance checks for real and damaged table replies."""
from copy import deepcopy
import json

import pytest

from engine.deal import make_deal
from engine.hand import Hand, V1G
import riverlab
from scripts.check_local_tables import audit


def views(monkeypatch, line, seat):
    hand = Hand(make_deal(2912260809, len(line)), 20000, V1G)
    game = riverlab.Match(seat, hand)
    monkeypatch.setattr(riverlab, "decide", lambda _: (
        {line[len(hand.history)]: 1}, "Example", "Fixed actions"))
    game.step()
    while True:
        yield json.loads(json.dumps(game.view()))
        if hand.over:
            return
        game.step(line[len(hand.history)])


@pytest.mark.parametrize("line", [
    ["raise:19999","call","allin:1","fold"],
    ["raise:317","raise:680","call","bet:420","raise:840","call","check","allin:18480","call"],
    ["call","check","bet:100","raise:19800","allin:19900","call"],
    ["call","raise:200","call","check","check","check","check","check","check"],
])
def test_endpoints_and_actual_wagers(monkeypatch,line):
    for seat in (0,1):
        for view in views(monkeypatch,line,seat):
            audit(view)


def test_bad_menu_and_price(monkeypatch):
    start, response, *_ = views(monkeypatch,["raise:317","raise:900","call","allin:19100","fold"],1)
    done = list(views(monkeypatch,["raise:317","fold"],1))[-1]
    audit(start)
    audit(response)
    audit(done)
    assert response["min_to"] == 1483
    for bad in [
        dict(start,legal=["check"]),dict(start,min_to=201),dict(start,max_to=19950),
        dict(start,legal=["fold","call","raise:300","raise:250"]),
        dict(response,min_to=1482),dict(response,legal=["fold","call","raise:1482"]),
        dict(response,legal=["fold","call","allin:1500"]),
        dict(done,legal=["call"]),dict(done,min_to=100)
    ]:
        with pytest.raises(AssertionError):
            audit(bad)
    for field,change in [
        ("sizing",dict(menu=[199,300])),("sizing",dict(low=201)),
        ("sizing",dict(call=218)),("sizing",dict(pot=418)),
        ("custom",dict(equity=0.5)),("custom",dict(nearest=199)),
        ("custom",dict(total=318)),("mix",{"raise:199":1}),
    ]:
        bad=deepcopy(done)
        if field=="mix":
            bad["review"][0][field]=change
        else:
            bad["review"][0][field].update(change)
        with pytest.raises(AssertionError):
            audit(bad)



def test_consistent_replies_cannot_replace_the_original_hand(monkeypatch):
    from scripts.check_local_tables import check_transition

    start,flop,turn,done=views(monkeypatch,["raise:317","call","check","bet:400",
                                          "call","check","allin:19283","fold"],1)
    check_transition(start,"raise:317",flop)
    check_transition(flop,"bet:400",turn)
    check_transition(turn,"allin:19283",done)
    audit(turn)
    # The current hand remains valid in isolation after changing the visible cards.
    for key in ("board","hole"):
        replacement=deepcopy(turn)
        replacement[key][:2]=replacement[key][:2][::-1]
        audit(replacement)
        with pytest.raises(AssertionError):
            check_transition(flop,"bet:400",replacement)
    with pytest.raises(AssertionError,match="Different action"):
        check_transition(flop,"bet:401",turn)
    with pytest.raises(AssertionError,match="Extra player"):
        check_transition(flop,"bet:400",dict(done,seq=turn["seq"]))
    for bad in [dict(turn,id="0"*32),dict(turn,seat=0),dict(turn,seq=flop["seq"]),
                dict(turn,history=turn["history"][1:])]:
        with pytest.raises(AssertionError):
            check_transition(flop,"bet:400",bad)


def explanation_hand(index, cost, final="call"):
    from oracle.clean_data import flop_class, split_for
    from serve import review_frequency

    for i in range(1000):
        deal = make_deal(202612292229+index, i)
        if split_for(flop_class("".join(deal.flop)))=="validation":
            break
    else:
        raise AssertionError("Missing validation deal")
    game = Hand(deal, 20000, V1G)
    moves = [f"raise:{20000-cost}", "call", "check", "check", f"allin:{cost}", final]
    def estimate(snap):
        i = len(game.history)
        prob = (1,.99999,1,.04999,.00001,.5)[i]
        token = moves[i]
        alt = next(a for a in snap.legal if a != token)
        return {token:prob, alt:1-prob}, "Equity fallback", "Example."
    match = riverlab.Match(1,game)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(riverlab, "decide", estimate)
        patch.setattr(Hand, "rng_u", lambda self: 0.)
        while not game.over:
            match.step(moves[len(game.history)])
    view = json.loads(json.dumps(match.view()))
    view["review"] = [review_frequency(note) for note in view["review"]]
    return view


@pytest.mark.parametrize("index,cost",list(enumerate([1, 19, 39, 40, 7998, 7999, 8000])))
def test_explanation_audit_checks_real_prices(index,cost):
    from scripts.check_local_tables import audit_explanations

    view = explanation_hand(index,cost)
    audit(view)
    audit_explanations(view)


def test_explanation_audit_rejects_wrong_price_strength_and_frequency():
    from scripts.check_local_tables import audit_explanations, HAND_LABEL

    view = explanation_hand(8,1)
    audit_explanations(view)
    def corrupt(i,old,new,error):
        bad = deepcopy(view)
        row = bad["review"][i]
        assert old in row["reason"]
        row["reason"] = row["reason"].replace(old,new)
        with pytest.raises(AssertionError,match=error):
            audit_explanations(bad)
    corrupt(5,"0.0025%","0.0000%","break-even")
    corrupt(5,"0.0025%","0.00%","precision")
    corrupt(5,"1 into 39999","2 into 39998","call or pot")
    corrupt(5,"Calling costs","No call","Missing")
    corrupt(4,"<0.1%","0%","Rare move")
    corrupt(3,"<5%","5%","threshold")
    corrupt(1,">99.9%","100%","certain")
    corrupt(5,"50%","51%","frequency")
    label = HAND_LABEL.findall(view["review"][2]["reason"])[0]
    corrupt(2,label,"Flush" if label!="Flush" else "One pair","hand at decision")
    bad = deepcopy(view)
    bad["review"][4]["mix"] = {"check":1,"allin:1":0}
    with pytest.raises(AssertionError,match="absent"):
        audit_explanations(bad)
    view = explanation_hand(9,1,"fold")
    audit_explanations(view)
    corrupt(4,"No showdown.","Private cards.","Private bot note")


def test_river_audit_recounts_possible_cards_and_ties():
    from scripts.check_local_tables import audit_river_claims, river_counts

    board = "Ts Js Qs Ks As".split()
    pair = ["2d","3c"]
    assert river_counts(tuple(pair+board)) == (0,990,0)
    note = dict(source="Equity fallback", mix={"call":1,"fold":0},
                reason="Showdown equity is 50.0% across all 990 possible opponent hands, weighted equally. "
                       "No possible opponent hand can win outright. The bot replaces folds with calls.")
    audit_river_claims(pair+board, 1, note)
    with pytest.raises(AssertionError,match="Wrong river equity"):
        audit_river_claims(pair+board, 1, dict(note,reason=note["reason"].replace("50.0%","100.0%")))
    with pytest.raises(AssertionError,match="cannot lose"):
        audit_river_claims(pair+board, 1, dict(note,mix={"fold":.01,"call":.99}))
    with pytest.raises(AssertionError,match="Unjustified"):
        audit_river_claims(pair+board, 0, note)
    with pytest.raises(AssertionError,match="Unjustified"):
        audit_river_claims(pair+board[:4]+["Ac"], 1, dict(note,source="Strategy model"))
    assert river_counts(tuple(["As","3c"]+board[:4]+["Ac"])) == (990,0,0)


def test_audit_uses_all_unseen_cards_even_after_showdown():
    from oracle.clean_data import flop_class, split_for
    from scripts.check_local_tables import river_counts

    count = 0
    for i in range(300):
        deal = make_deal(202612292230,i)
        if split_for(flop_class("".join(deal.flop)))!="validation":
            continue
        board = deal.deck[4:9]
        for hole in deal.hole:
            wins,ties,losses = river_counts(hole+board)
            assert wins+ties+losses == 990
            assert (wins+ties/2)/990 == riverlab.random_hand_equity(hole,board)
            assert (losses==0) == riverlab.cannot_lose(hole,board)
        count += 1
        if count == 3:
            break
    assert count == 3

