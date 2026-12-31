import numpy as np
import pytest

from strength import stats


def test_t_values_match_tables():
    for df, t in ((1, 12.7062), (9, 2.2622), (49, 2.0096), (499, 1.9647)):
        assert stats.t_critical(df) == pytest.approx(t, abs=5e-5)


def test_words():
    assert stats.words(1, 30) == "Better"
    assert stats.words(-30, -1) == "Worse"
    assert stats.words(-5, 9) == "No useful gain"
    assert stats.words(-5, 10) == "Unclear"


def false_passes(level, trials=4000, blocks=500):
    """A bot with no gain: how often is the lower limit above 0? Half the trials have heavy tails."""
    rng = np.random.default_rng(20261231)
    rates = []
    for draw in (lambda: rng.normal(0, 220, (trials//2, blocks)),
                 lambda: 127*rng.standard_t(3, (trials//2, blocks))):
        rates.append(np.mean([stats.interval(row, level)["low"] > 0 for row in draw()]))
    return rates


def test_no_gain_passes_about_one_time_in_forty():
    # 2000 trials: one standard error is 0.0035.
    assert all(.015 < rate < .036 for rate in false_passes(.95))
    # Planted fault: a narrow interval fails the same check.
    assert all(rate > .1 for rate in false_passes(.68, trials=600))


def table(mean, spread=10, blocks=50, seed=1):
    x = np.random.default_rng(seed).normal(0, spread, blocks)
    return dict(enumerate(x-x.mean()+mean))


def test_development_rules():
    good = {f"o{i}": table(20, seed=i) for i in range(5)}
    six = {f"x{i}": table(0, seed=i) for i in range(6)}
    probe, direct = stats.probe_rule(table(100), table(100, seed=2)), stats.exploit(six)
    assert not probe["alarm"] and direct["passed"] is True
    assert stats.development(good, probe, direct)["passed"] is True
    assert stats.development(good, probe)["passed"] is None        # a missing part is never a pass
    assert stats.development(good, None, direct)["passed"] is None
    assert stats.development({**good, "o4": table(-1, seed=4)}, probe, direct)["passed"] is False
    alarm = stats.probe_rule(table(100), table(130, seed=2))
    assert alarm["alarm"] and stats.development(good, alarm, direct)["passed"] is False
    assert stats.exploit({**six, "x3": table(-40)})["passed"] is False
    assert stats.exploit({k: six[k] for k in list(six)[:5]})["passed"] is None
    assert list(stats.development({**good, "o3": table(5)}, probe, direct)["opponents"])[0] == "o3"  # worst first


def test_exam_rules():
    good = {f"e{i}": table(20, seed=i) for i in range(6)}
    assert stats.exam(good)["passed"] is True
    assert stats.exam({**good, "e0": table(-40)})["passed"] is False      # one style loses
    assert stats.exam({k: table(-5) for k in good})["passed"] is False    # average loses
    assert stats.exam({k: good[k] for k in list(good)[:5]})["passed"] is None


def test_blocks_are_matched_by_number():
    assert stats.paired({1: 1.0, 0: 5.0}, {0: 7.0, 1: 2.0}) == {0: 2.0, 1: 1.0}
    with pytest.raises(ValueError, match="block numbers"):
        stats.paired({0: 1.0, 1: 2.0}, {0: 1.0, 2: 2.0})
    with pytest.raises(ValueError, match="block numbers"):
        stats.across(dict(a={0: 1.0}, b={1: 1.0}))


def test_group_check_warns_for_linked_blocks():
    rng = np.random.default_rng(3)
    linked = dict(enumerate(np.repeat(rng.normal(0, 100, 50), 10)+rng.normal(0, 5, 500)))
    out = stats.measure(linked)
    assert out["group_check"]["warning"] and out["neighbour_correlation"] > .5
    assert stats.measure(table(0, blocks=505, seed=8))["group_check"]["blocks_left_out"] == 5
    assert stats.measure(table(0, blocks=500, seed=8))["group_check"]["warning"] is None


def test_choice_between_candidates():
    over = {f"o{i}": table(5, seed=i) for i in range(5)}
    assert stats.choose(False, False) is None
    assert stats.choose(True, False) == "price01"
    assert stats.choose(False, True) == "deep01"
    assert stats.choose(True, True, over) == "deep01"
    assert stats.choose(True, True, {k: table(0) for k in over}) == "price01"
