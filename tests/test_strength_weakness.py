import math

import pytest

from strength import report, stats, weakness


def fake(monkeypatch, app, other, **plan):
    base = dict(registry=weakness.REGISTRY, split="validation", blocks=len(app), count=1,
                repeat_of=None, arms=dict(app="app", rehearsal="rehearsal"),
                opponents=dict(probe="probe"))
    rows = {("probe", arm, b): [dict(chips=-x)] for arm, xs in (("app", app), ("rehearsal", other))
            for b, x in enumerate(xs)}
    monkeypatch.setattr(report, "load", lambda run, check_files=True: ({**base, **plan}, rows))


def test_size_from_known_numbers(monkeypatch):
    app = [400., 600.]*20
    other = [1.1*a + (50 if i % 4 < 2 else -50) for i, a in enumerate(app)]
    fake(monkeypatch, app, other)
    out = weakness.size("x")
    sd = 50*math.sqrt(40/39)
    assert out["app_loss"]["mean"] == 500 and out["extra"]["sd"] == pytest.approx(sd)
    # The loss is 500. A bot that loses 750 has an extra loss of 750 - 550 = 200.
    enough = lambda n: (stats.t_critical(n-1, .90)+1.2816)*sd/math.sqrt(n) <= 200
    n = out["needed"]
    assert enough(n) and not enough(n-1) and out["needed_careful"] >= n


def test_rule_needs_the_fixed_run(monkeypatch):
    fake(monkeypatch, [400., 600.]*20, [100., 200.]*20, count=100)
    with pytest.raises(report.Rejected, match="200 blocks"):
        weakness.rule("x", "app", "rehearsal")
    monkeypatch.setattr(weakness, "BLOCKS", 40)
    assert weakness.rule("x", "app", "rehearsal")["alarm"] is False
    with pytest.raises(report.Rejected):
        weakness.rule("x", "rehearsal", "app")


def test_candidates_are_locked():
    for name in ("price01", "deep01"):
        with pytest.raises(RuntimeError, match="locked"):
            weakness.make_bot(name)


def test_rehearsal_range_answers_equal_the_normal_bot():
    try:
        from strength.probe import cuda
        cuda()
    except (ImportError, RuntimeError):
        pytest.skip("No GPU")
    from strength import bots
    from tests.test_strength_probe import some_states
    many, one = weakness.make_bot("rehearsal"), bots.make("rehearsal")
    try:
        for s in some_states(80):
            mix, label = many.decisions(s, [s.hole_own])[0]
            right, right_label = one.mix(s)
            assert label == right_label
            assert {t: p for t, p in mix.items() if p} == pytest.approx({t: p for t, p in right.items() if p})
    finally:
        one.close()
