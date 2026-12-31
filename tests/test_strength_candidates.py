"""The loaded candidates: the original moves, the right memory and the fast answers."""
import json

import pytest

from strength import core

pytest.importorskip("torch")
if not (core.ROOT/"data/candidates/deep01/model3.pt").exists():
    pytest.skip("No candidate files", allow_module_level=True)
try:
    from strength.probe import cuda, random_states
    cuda()
except (ImportError, RuntimeError):
    pytest.skip("No GPU", allow_module_level=True)
from strength import bots, candidates


@pytest.mark.parametrize("name", ("price01", "deep01"))
def test_the_same_moves_as_the_saved_matches(name):
    found = candidates.replay(name, 200)
    assert found["passed"], found["examples"]


@pytest.mark.parametrize("name", candidates.NAMES)
def test_answers_for_many_hands_equal_the_normal_ones(name):
    found = candidates.same_range(name, 150, seed=3)
    assert found["passed"], found


def test_memory_starts_empty_grows_and_can_be_fixed():
    memories = json.loads(candidates.MEMORY_FILE.read_text())
    assert {k: len(v) for k, v in memories.items()} == dict(cfr50=50, wiz50=50)
    bot, fixed = bots.make("deep01"), candidates.RangeCandidate("deep01-cfr50")
    try:
        assert bot.bot.profile.n == 0
        history = [type("Move", (), dict(token=t)) for t in ("raise:250", "fold")]
        bot.finish(history, 0, 1)
        assert bot.bot.profile.n == 1
        with pytest.raises(RuntimeError, match="another history"):
            bot.finish(history, 0, 1)
        bot.start(5)
        assert bot.bot.profile.n == 0
    finally:
        bot.close()
    before = fixed.adaptive.profile.vector()
    states = random_states(4)
    for _ in range(30):
        s = next(states)
        fixed.act(s, .5)
    fixed.finish([], 0, 1)
    assert fixed.adaptive.profile.n == 50 and fixed.adaptive.profile.vector() == before


def test_only_known_names():
    for name in ("deep02", "price01-cfr50", "deep01-other"):
        with pytest.raises(ValueError):
            candidates.RangeCandidate(name)


def test_a_broken_network_or_model_stops_the_probe(monkeypatch):
    import torch
    from learning import strategy
    from strength import weakness
    bot = candidates.RangeCandidate("price01")
    with torch.no_grad():
        next(bot.price.cal.parameters()).fill_(float("nan"))
    states = random_states(4)
    with pytest.raises(ValueError, match="Bad network"):
        for _ in range(300):
            s = next(states)
            bot.decisions(s, [s.hole_own])
    monkeypatch.setattr(strategy, "BACKUP_ON_DAMAGE", True)
    for name in ("app", "price01"):
        with pytest.raises(RuntimeError, match="BACKUP"):
            weakness.make_bot(name)


def test_the_frozen_runs(tmp_path, monkeypatch):
    from strength import report, runner
    monkeypatch.setattr(runner, "OUT", tmp_path)
    monkeypatch.setattr(core, "OUT", tmp_path)
    for kind in ("match", "exploit", "probe"):
        plan = dict(candidates.frozen(kind), count=100, repeat_of=None)
        plan.update(arms=runner.labels(plan["arms"]), opponents=runner.labels(plan["opponents"]))
        runner.check_plan(plan, tmp_path)               # it can be judged
        runner.write_json(tmp_path/plan["name"]/"plan.json", dict(plan=plan))
        candidates.check_frozen(kind)
        runner.write_json(tmp_path/plan["name"]/"plan.json", dict(plan=dict(plan, run_key="other")))
        with pytest.raises(report.Rejected, match="frozen plan"):
            candidates.check_frozen(kind)


def test_the_choice_from_three_runs(tmp_path, monkeypatch):
    """choose() itself, with made-up results in place of the three runs."""
    from strength import report, runner
    monkeypatch.setattr(runner, "OUT", tmp_path)
    monkeypatch.setattr(core, "OUT", tmp_path)
    plans = {}
    for kind in ("match", "exploit", "probe"):
        plan = dict(candidates.frozen(kind), count=100, repeat_of=None)
        plan.update(arms=runner.labels(plan["arms"]), opponents=runner.labels(plan["opponents"]))
        plans[plan["name"]] = plan
        runner.write_json(tmp_path/plan["name"]/"plan.json", dict(plan=plan))

    def choice(price=60, deep=60, price_exploit=0, wiz_memory=300):
        level = {"step4-match": dict(app=0, price01=price, deep01=deep),
                 "step4-exploit": dict(app=0, price01=price_exploit, deep01=0),
                 "step4-probe": {"app": -300, "price01": -300, "deep01": -300, "deep01-cfr50": -300,
                                 "deep01-wiz50": -wiz_memory}}

        def load(run, check_files=True):
            plan = plans[core.Path(run).name]
            return plan, {(o, arm, b): [dict(chips=level[plan["name"]][arm] + (40 if (b+i*(b//2)) % 2 else -40))]
                          for o in plan["opponents"] for i, arm in enumerate(plan["arms"]) for b in range(plan["blocks"])}
        monkeypatch.setattr(report, "load", load)
        found = candidates.choose()
        assert json.loads((tmp_path/"step4-match/report-price01.json").read_text())["candidate"] == "price01"
        return found["choice"]

    assert choice() == "price01"                       # both pass, no clear difference
    assert choice(deep=100) == "deep01"                # both pass, deep01 clearly better
    assert choice(deep=0) == "price01"
    assert choice(price=0) == "deep01"
    assert choice(price_exploit=-40) == "deep01"
    assert choice(deep=100, wiz_memory=600) == "price01"     # one alarm is enough
    assert choice(price=0, deep=0) is None
