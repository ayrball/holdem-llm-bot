from dataclasses import replace
from types import SimpleNamespace

import pytest

from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from eval.external_matches import opponent, stats
from eval.flop_probe import generate, menu_for
from eval.slumbot_match import move, snapshot
from learning import strategy
from riverlab import cannot_lose, decide, equity_cards


def hand(*actions):
    h = Hand(make_deal(31, 1), 20000, V1G)
    for t in actions:
        h.apply(t)
    return h


@pytest.mark.parametrize("opening,bet,total", [
    (("raise:250","call"), 250, 625),
    (("raise:200","call"), 200, 500),
    (("raise:250","raise:875","call"), 875, 2188),
])
def test_real_price_and_ordinary_raise(opening, bet, total, monkeypatch):
    h = hand(*opening, "check", f"bet:{bet}")
    s = h.snapshot(0)
    assert h.off_tree and s.history[-1].tree_token is None
    assert s.legal == ("fold","call",f"raise:{total}",f"allin:{20000-bet}")
    assert strategy.snapshot_features(s) is None
    def fake(legal, features):
        assert legal == s.legal[:3]
        assert features[6] == pytest.approx(1/3)
        assert features[9] == pytest.approx(total/(3*bet))
        return {legal[0]:0., legal[1]:.1, legal[2]:.9}
    monkeypatch.setattr(strategy, "predict_mix", fake)
    assert strategy.half_pot_response(s)[f"raise:{total}"] == .9
    mix, source, reason = decide(s)
    assert mix == strategy.half_pot_response(s)
    assert source == "Half-pot estimate" and "No solver grade" in reason
    assert strategy.half_pot_response(replace(s, pot=s.pot+1)) is None
    h.apply(f"raise:{total}")
    h.apply("call")
    assert h.state.total_pot_amount == 2*(bet+total)
    assert h.off_tree and h.street == 2
    assert strategy.half_pot_response(h.snapshot(h.actor)) is None


@pytest.mark.parametrize("actions", [
    ("raise:250","call","check","bet:249"),
    ("raise:250","call","check","bet:251"),
    ("raise:250","call","bet:250"),
    ("raise:250","call","check","bet:375"),
    ("raise:200","call","check","bet:201"),
])
def test_other_paths_do_not_borrow_half_pot_estimate(actions):
    h = hand(*actions)
    assert strategy.half_pot_response(h.snapshot(h.actor)) is None


def test_unbeatable_river_keeps_raise_and_never_folds():
    h = hand("raise:250","call","check","check","check","check","check","bet:500")
    s = h.snapshot(0)
    def estimate(_):
        return {"fold":.32, "call":.2, s.legal[-1]:.48}
    for hole, board in [(("Ah","Kh"), ("Qh","Jh","Th","3s","2d")),
                        (("4c","3d"), ("Ah","Kh","Qh","Jh","Th"))]:
        view = replace(s, hole_own=hole, board=board)
        mix, _, why = decide(view, postflop=estimate)
        assert mix == {"fold":0., "call":.52, s.legal[-1]:.48}
        assert "win outright" in why
    beatable = replace(s, hole_own=("Ac","2d"), board=("Kh","Qh","Jh","Th","3s"))
    assert decide(beatable, postflop=estimate)[0] == estimate(beatable)
    with pytest.raises(ValueError):
        cannot_lose(*equity_cards(s.hole_own,s.board[:4]))


def test_probe_limits():
    assert menu_for("srp200_lab",50).ip[0].bet == ("50","75")
    assert menu_for("3bp200_lab",50).ip[0].bet == ("33","50","75")
    assert V1G.ip[0].bet == ("33","75")
    with pytest.raises(ValueError):
        generate("../outside",50)
    with pytest.raises(ValueError):
        generate("test",50,["Kc7d2c","Kc7d2c"])
    with pytest.raises(ValueError):
        menu_for("3bp200_lab",75)


def test_external_adapter():
    s = hand("call").snapshot(0)
    def action(verb, amount):
        player = SimpleNamespace(declare_action=lambda *args: (verb, amount))
        return opponent(s, player)
    assert action("fold", 0) == ("check", "fold")
    assert action("call", 100) == ("check", None)
    assert action("raise", 20000) == ("allin:20000", None)
    assert action("raise", 400) == ("raise:400", None)
    data = [dict(chips=v, group=k, sources={}, adjusted={}) for k,v in [(1,50),(1,-50),(2,0)]]
    assert stats(data)["interval95"] == [0.,0.]


def test_public_replay():
    state = dict(client_pos=0, board=["Ac","Ks","3h"], hole_cards=["Ad","Ah"],
                 action="b250c/kb250", bot_hole_cards=["2c","2h"])
    s = snapshot(state)
    assert s.seat == 0 and s.hole_own == ("Ad","Ah") and s.pot == 750
    assert s.legal[2] == "raise:625"
    assert move(s.legal[2]) == "b625"
    assert move("allin:1000") == "b1000"
    assert move("check") == "k"
    assert snapshot(dict(client_pos=1, board=[], hole_cards=["Kh","Jc"], action="")).seat == 1
    with pytest.raises(ValueError):
        snapshot(dict(state, client_pos=1))
    with pytest.raises(ValueError):
        snapshot(dict(state, hole_cards=["Ac","Ad"]))


def test_new_preflop_table_has_all_169_starting_hands():
    import json
    from itertools import combinations
    import math
    from engine.cards import CANONICAL_DECK
    from oracle.preflop_tree import class_index
    from riverlab import MINRAISE
    from oracle.precompute import LAB_FILE
    config = json.loads(LAB_FILE.with_name("hu200bb_minraise.json").read_text())
    assert config["config"] == MINRAISE.config
    status = config["status"]
    assert status["gpu"] and status["state"] == "done" and not status["error"]
    assert status["iteration"] == status["published_iteration"] > 0
    assert len(status["gaps"]) == 2 and all(0 <= g <= .002 for g in status["gaps"])
    s = hand("raise:200").snapshot(0)
    assert s.legal == ("fold", "call", "raise:875", "allin:20000")
    classes = {}
    for cards in combinations(CANONICAL_DECK, 2):
        mix, source, _ = decide(replace(s, hole_own=cards))
        assert source == "Preflop Lab 2 BB"
        assert tuple(mix) == s.legal and math.isclose(sum(mix.values()),1.)
        assert all(0 <= p <= 1 for p in mix.values())
        assert classes.setdefault(class_index(*cards), mix) == mix
    assert len(classes) == 169
    assert decide(hand("raise:250").snapshot(0))[1] == "Preflop Lab"
    assert decide(hand("raise:201").snapshot(0))[1] == "Equity fallback"


def test_half_pot_validation_readback():
    from eval.flop_probe import BOARDS, ROOT, pc
    from eval.half_pot import response
    if not pc.SERVER_EXE.is_file():
        pytest.skip("Local GPU solver missing")
    d = ROOT/"half01"/menu_for("3bp200_lab",50).menu_id
    if not (d/"manifest.jsonl").exists():
        pytest.skip("Local probe results missing")
    row = pc.latest_rows(d/"manifest.jsonl")[BOARDS[0]]
    s, hands = response(d, row)
    assert s.pot == 2625 and len(hands) > 0
    for key, value in [("pot",500),("range_ip","AA"),("gpu",False),
                       ("exploitability_pct_pot",1.),("dump_sha256","bad")]:
        with pytest.raises(ValueError):
            response(d, dict(row, **{key:value}))


@pytest.mark.parametrize("prefix, normal, shove", [
    ("b200c/kb200c/kb800", "raise:2000", "allin:19600"),
    ("b200c/b300b600c/", "bet:1056", "allin:19200"),
])
def test_deep_custom_turn_preserves_normal_size(prefix, normal, shove):
    # Real public betting sequences. Cards are synthetic.
    s = snapshot(dict(client_pos=0, board=["Ac","Ks","3h","8d"],
                      hole_cards=["Ad","Ah"], action=prefix))
    assert normal in s.legal and shove in s.legal
    mix, source, _ = decide(s)
    assert source == "Equity fallback"
    assert mix[normal] > 0 and mix.get(shove, 0) == 0
    assert sum(mix.values()) == pytest.approx(1.)
