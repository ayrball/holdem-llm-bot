"""Human bet limits, fold accounting, hidden cards and retry behavior."""
import pytest

from eval.bet_boundaries import amounts, check, start, verify_result, wager
from eval.consistency import synthetic
from riverlab import Match, Table, decide, explain

BOARD = "5c6dAh"


def play(prefix, seat):
    game = Match(seat, start(synthetic(BOARD), ()))
    for token in prefix:
        s = game.hand.snapshot(game.hand.actor)
        game.notes.append(explain(s, token, *decide(s)))
        game.hand.apply(token)
    result = game.view()
    verify_result(game, result)
    return result


@pytest.mark.parametrize("prefix,matched,returned,recipient", [
    (("fold",), 100, 50, 0),
    (("raise:249", "fold"), 200, 149, 1),
    (("raise:250", "call", "allin:19750", "fold"), 500, 19750, 0),
    (("raise:250", "call", "check", "bet:375", "raise:938", "fold"), 1250, 563, 0),
    (("allin:20000", "call"), 40000, 0, None),
    (("raise:250", "call") + ("check",)*6, 500, 0, None),
])
def test_contested_pot(prefix, matched, returned, recipient):
    for seat in (0, 1):
        result = play(prefix, seat)
        assert (result["pot"], result["returned"], result["returned_to"]) == (matched, returned, recipient)
        assert result["pot"] + result["returned"] == 150 + sum(h["add"] for h in result["history"])


def test_ongoing_hand_preserves_uncalled_chips_until_fold():
    h = start(synthetic(BOARD), ("raise:250", "call", "bet:374"))
    result = Match(h.actor, h).view()
    assert result["pot"] == 874 and result["call_add"] == 374
    assert result["returned"] == 0 and result["returned_to"] is None
    assert result["review"] == result["villain"] == []


def test_custom_bet_neighbours_and_token_kind():
    h = start(synthetic(BOARD), ("raise:250", "call", "check"))
    s = h.snapshot(h.actor)
    assert amounts(s) == [100,101,164,165,166,374,375,376,19749,19750]
    assert wager(s,19750) == "allin:19750"
    assert wager(s,374) == "bet:374"
    h.apply("bet:374")
    assert wager(h.snapshot(h.actor),748) == "raise:748"
    assert h.off_tree


def test_custom_bet_sweep_checks_retries_and_reply_source():
    counts = check((BOARD, ()))["counts"]
    assert counts["rejected"] == 2
    assert (counts["custom"], counts["menu"]) == (5, 2)
    assert counts["bot_folds"] + counts["human_folds"] + counts["showdowns"] == 7


def test_stale_action_after_fold_returns_identical_result():
    table = Table()
    game = Match(1, start(synthetic(BOARD), ()), seq=1)
    key = game.view()["id"]
    table.matches[key] = game
    response = table.play(dict(id=key, seq=1, action="fold"))
    for seq in (1, 2, 3):
        assert table.play(dict(id=key, seq=seq, action="allin:20000")) == response
    assert response["returned"] == 50 and len(response["history"]) == 1
