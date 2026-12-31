"""CPU-only replay checks with small, in-memory GTOpen trees."""
from collections import Counter
from copy import deepcopy

import numpy as np
import pytest

from learning import limp_replay as replay


OOP = "AdKd"
IP = "QhJh"


def node(path, combos, kinds=("check", "bet")):
    board = ["Ac", "8c", "3c"]
    steps = []
    player = 0
    for item in path:
        if isinstance(item, str):
            steps.append(dict(type="card", card=item))
            board.append(item)
            player = 0
        else:
            steps.append(dict(type="action", index=item))
            player = 1 - player
    hands = [dict(combo=c, reach=1, valid=1, weight=1,
                  strategy=[1.] + [0.] * (len(kinds) - 1)) for c in combos]
    return dict(path=steps, street=len(board)-3, board=board, player=player,
                put=[100, 100], pot=200, hands=hands,
                actions=[dict(kind=k, amount=0 if k in ("fold", "check") else 150)
                         for k in kinds])


def policies(nodes, *actions):
    return [np.tile(np.eye(len(n["actions"]), dtype=np.float32)[a], (len(n["hands"]), 1))
            for n, a in zip(nodes, actions, strict=True)]


def run(nodes, predictions, count=20):
    return replay.sample_visits(nodes, predictions, split="train", trajectories=count, seed=42)


def test_each_seat_follows_candidate_with_original_indices_and_fixed_cards():
    # Solver labels always select the first action. The candidate bets,
    # faces a raise and calls. The response lists the same hole cards in reverse.
    nodes = [
        node((1, 2), ["2d2h", "KdAd"], ("fold", "call")),
        node((), [OOP]),
        node((1,), [IP], ("fold", "call", "raise")),
        node((0,), [IP]),
        node((1, 2, 1, "7d"), [OOP], ("check",)),
        node((1, 2, 1, "7d", 0), ["9h9s", "JhQh"]),
    ]
    before = deepcopy(nodes)
    candidate = policies(nodes, 1, 1, 2, 0, 0, 0)
    for matrix in candidate:
        matrix.setflags(write=False)
    assert run(nodes, candidate) == {(1, 0): 20, (2, 0): 20, (0, 1): 20, (5, 1): 20}
    assert run(nodes, policies(nodes, 1, 1, 0, 0, 0, 0)) == {(1, 0): 20, (2, 0): 20}
    assert run(nodes, policies(nodes, 1, 0, 2, 0, 0, 0)) == {(1, 0): 20, (3, 0): 20}
    assert nodes == before


def test_raw_root_reach_and_blockers_define_joint_deals():
    root = node((), [OOP, "2s2h", "Ac8h", "7h7d"])
    root["hands"][0].update(reach=0.5, valid=100)
    root["hands"][3]["reach"] = 0
    root["opp_hands"] = [dict(combo=IP, reach=.25), dict(combo="Ad9c", reach=.75),
                         dict(combo="8c8d", reach=1), dict(combo="9s9d", reach=0)]
    nodes = [root, node((0,), [IP, "Ad9c", "9s9d"])]
    candidate = policies(nodes, 0, 0)
    visits = run(nodes, candidate, 9000)
    # Three legal pairs have masses .125, .25, .75. Root 'valid' must
    # not multiply those masses a second time.
    assert set(visits) == {(0, 0), (0, 1), (1, 0), (1, 1)}
    assert visits[0, 0] == pytest.approx(1000, abs=125)
    assert visits[1, 1] == pytest.approx(6000, abs=180)
    assert sum(visits.values()) == 18000
    assert visits == run(nodes, candidate, 9000)


def test_chance_uses_exact_history_and_excludes_both_seats_on_both_streets():
    turn = (0, 0, "7c")
    nodes = [node((), [OOP]), node((0,), [IP]),
             node((0, 0, "Qh"), [OOP]), node((0, 0, "Kd"), ["2d2s"]),
             node(turn, [OOP]), node(turn + (0,), [IP]),
             node(turn + (0, 0, "Jh"), [OOP]), node(turn + (0, 0, "Ad"), ["2d2s"]),
             node(turn + (0, 0, "9c"), [OOP]), node((1, 1, "7c"), [OOP])]
    assert run(nodes, policies(nodes, *([0] * len(nodes)))) == {
        (i, 0): 20 for i in (0, 1, 4, 5, 8)
    }
    assert run(nodes[:4], policies(nodes[:4], 0, 0, 0, 0)) == {(0, 0): 20, (1, 0): 20}


def test_clean_omitted_forced_check_but_no_jump_over_missing_decision():
    nodes = [node((), [OOP]), node((0,), [IP]), node((0, 1), [OOP], ("fold", "call")),
             node((0, 1, 1, "7d", 0), [IP]), node((0, 0, "7d", 0), [IP])]
    assert run(nodes, policies(nodes, 0, 1, 1, 0, 0)) == {(i, 0): 20 for i in range(4)}
    assert run(nodes, policies(nodes, 0, 0, 1, 0, 0)) == {(0, 0): 20, (1, 0): 20}


@pytest.mark.parametrize("changes", [
    dict(reach=0), dict(valid=0), dict(strategy=None), dict(strategy=[1.]),
    dict(strategy=[.3, .3]), dict(strategy=[None, 1.]), dict(combo="4h4d"),
])
def test_missing_or_unlabelled_row_ends_deal_without_replacing_cards(changes):
    nodes = [node((), [OOP]), node((0,), [IP]), node((0, 0, "5c"), [OOP, "9c9s"])]
    nodes[2]["hands"][0].update(changes)
    assert run(nodes, policies(nodes, 0, 0, 0)) == {(0, 0): 20, (1, 0): 20}


def test_train_guard_checks_argument_metadata_and_canonical_flop(monkeypatch):
    with pytest.raises(TypeError):
        replay.sample_visits([], [])
    with pytest.raises(ValueError, match="train"):
        replay.sample_visits([], [], split="validation")
    nodes = [node((), [OOP]), node((0,), [IP])]
    candidate = policies(nodes, 0, 0)
    nodes[1]["split"] = "validation"
    with pytest.raises(ValueError, match="train"):
        run(nodes, candidate)
    del nodes[1]["split"]
    monkeypatch.setattr(replay, "split_for", lambda key: "validation")
    with pytest.raises(ValueError, match="train"):
        run(nodes, candidate)


def test_rejects_mixed_boards_bad_chance_paths_duplicate_nodes_and_impossible_pairs():
    nodes = [node((), [OOP]), node((0,), [IP]), node((0, 0, "5c"), [OOP])]
    candidate = policies(nodes, 0, 0, 0)
    nodes[2]["board"][-1] = "5h"
    with pytest.raises(ValueError, match="invalid_path"):
        run(nodes, candidate)
    nodes[2]["board"][0] = "9d"
    with pytest.raises(ValueError, match="flop_mismatch"):
        run(nodes, candidate)
    nodes[2] = nodes[1]
    with pytest.raises(ValueError, match="Duplicate"):
        run(nodes, candidate)
    nodes[1]["hands"][0]["combo"] = "Kd9h"
    with pytest.raises(ValueError, match="compatible"):
        run(nodes[:2], candidate[:2])


@pytest.mark.parametrize("bad", [
    [[.1, .2]], [[-1., 2.]], [[np.nan, 0]], [[0, 1, 0]], [[1, 0], [0, 1]],
])
def test_invalid_candidate(bad):
    nodes = [node((), [OOP]), node((0,), [IP])]
    with pytest.raises(ValueError, match="policy"):
        run(nodes, [np.array(bad), np.array([[1., 0.]])])


def test_mixed_candidate_is_repeatable_and_zero_trajectories_give_no_visits():
    nodes = [node((), [OOP]), node((0,), [IP]), node((1,), [IP], ("fold", "call"))]
    p = policies(nodes, 0, 0, 0)
    p[0][0] = [.3, .7]
    assert run(nodes, p, 0) == Counter()
    counts = run(nodes, p, 3000)
    assert counts == run(nodes, p, 3000)
    assert counts[1, 0] == pytest.approx(900, abs=100)
    assert counts[1, 0] + counts[2, 0] == counts[0, 0] == 3000


def test_truncated_forced_checks_do_not_change_later_deals():
    nodes = [node((), [OOP]), node((0,), [IP]), node((1,), [IP], ("fold", "call")),
             node((0, 1), [OOP], ("fold", "call")),
             node((0, 1, 1, "4s"), [OOP], ("check",)),
             node((0, 1, 1, "5s"), [OOP], ("check",))]
    candidate = policies(nodes, 0, 1, 0, 1, 0, 0)
    candidate[0][0] = [.5, .5]
    raw = run(nodes, candidate, 500)
    assert raw == run(nodes[:4], candidate[:4], 500)
    assert 0 < raw[3, 0] < 500


def test_hand_specific_predictions_and_uniform_saved_turn_cards():
    nodes = [node((), [OOP, "9s9d"]), node((0,), [IP]),
             node((1,), [IP], ("fold", "call")),
             node((0, 0, "4h"), [OOP]), node((0, 0, "5h"), [OOP])]
    candidate = policies(nodes, 0, 0, 0, 0, 0)
    candidate[0][1] = [0., 1.]
    counts = run(nodes, candidate, 4000)
    assert counts[0, 1] == counts[2, 0]
    assert counts[0, 0] == counts[1, 0] == counts[3, 0] + counts[4, 0]
    assert counts[3, 0] == pytest.approx(counts[0, 0] / 2, abs=100)


def test_forced_check_needs_no_hand_label_when_candidate_deviates_from_solver():
    nodes = [node((), [OOP]), node((0,), [IP]), node((0, 1), [OOP], ("fold", "call")),
             node((0, 1, 1, "7d", 0), [IP])]
    forced = node((0, 1, 1, "7d"), [OOP], ("check",))
    forced["hands"][0].update(reach=0, strategy=None)
    clean = run(nodes, policies(nodes, 0, 1, 1, 0))
    assert clean[3, 0] == 20
    nodes.append(forced)
    assert run(nodes, policies(nodes, 0, 1, 1, 0, 0)) == clean


def test_rejects_implicit_random_seed_and_negative_counts():
    with pytest.raises(ValueError, match="seed"):
        replay.sample_visits([], [], split="train", seed=None)
    with pytest.raises(ValueError, match="trajectory"):
        replay.sample_visits([], [], split="train", trajectories=-1)
