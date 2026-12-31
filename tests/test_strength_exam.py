import hashlib
import json
from pathlib import Path
import re

import pytest

from strength import exam, habits, runner

ROOT = Path(__file__).resolve().parents[1]
STYLES = ["rock", "caller", "bluffer", "trapper", "oddsizes", "counter"]
FIVE = ["cfr", "wiz", "wiz75", "shove", "pressure"]


def go(tmp_path, arms, opponents, name="exam01", key="k", split="test", blocks=500, **more):
    return runner.run(name, key, split, arms, opponents, blocks, 1, out=tmp_path, **more)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(exam, "ENTRIES", tmp_path/"entries")
    monkeypatch.setattr(exam, "LIST", tmp_path/"list.md")
    monkeypatch.setattr(exam, "KEYS", tmp_path/"keys")
    monkeypatch.setattr(habits, "verify", lambda: True)
    return tmp_path


def test_exam_styles_are_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "OUT", tmp_path)
    for arms in (["app"], ["app", "price01"], ["rehearsal"]):
        with pytest.raises(exam.Locked):
            go(tmp_path, arms, STYLES)
        with pytest.raises(exam.Locked):
            go(tmp_path, arms, ["Rock"], split="validation", blocks=1, registry="tests.test_strength_runner")
    assert not (tmp_path/"exam01").exists() and not (tmp_path/"run_keys.json").exists()


def test_candidate_plans_are_checked_before_play(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="must be in"):
        go(tmp_path, ["app", "price01"], FIVE, split="validation")
    monkeypatch.setattr(runner, "OUT", tmp_path)
    for change in (dict(blocks=499), dict(split="test"), dict(count=50), dict(opponents=FIVE[:4]),
                   dict(arms=["price01"]), dict(registry="tests.test_strength_runner")):
        given = dict(arms=["app", "price01"], opponents=FIVE, split="validation", blocks=500) | change
        with pytest.raises(ValueError):
            go(tmp_path, given.pop("arms"), given.pop("opponents"), **given)
    old = dict(name="first", arms=dict(app="app", price01="price01"), registry=None, repeat_of=None,
               opponents={n: n for n in FIVE})
    runner.write_json(tmp_path/"first/plan.json", dict(plan=old))
    with pytest.raises(ValueError, match="no second try"):
        go(tmp_path, ["app", "price01"], FIVE, split="validation")


def test_an_exam_from_entry_to_key(desk, monkeypatch):
    now = exam.GENESIS + 1_000_000
    entry = exam.register("exam01", "price01", ["riverlab.py"], minutes=10, now=now)
    assert now+600 < exam.round_time(entry["round"]) <= now+660
    assert {"strength/players/styles.py", "oracle/clean_data.py", "engine/deal.py", "eval/hunl_progress.py",
            "data/candidates/limp01/boards.json"} <= set(entry["files"]) and "| exam01 | price01 |" in exam.LIST.read_text()
    with pytest.raises(exam.Locked, match="used up"):
        exam.register("exam02", "deep01", ["riverlab.py"], now=now)

    signature = "ab"*48
    value = hashlib.sha256(bytes.fromhex(signature)).hexdigest()
    monkeypatch.setattr(exam, "fetch", lambda number: value)
    late = exam.round_time(entry["round"])
    monkeypatch.setattr(exam, "pushed", lambda name: (exam.text(entry), late+1))
    with pytest.raises(exam.Locked, match="received the entry after"):
        exam.open_exam("exam01")
    monkeypatch.setattr(exam, "pushed", lambda name: (exam.text({**entry, "candidate": "deep01"}), late-1))
    with pytest.raises(exam.Locked, match="different"):
        exam.open_exam("exam01")
    monkeypatch.setattr(exam, "pushed", lambda name: (exam.text(entry), late-1))
    key = exam.open_exam("exam01")
    assert key == exam.key(entry, value) != exam.key(entry, "0"*64)

    plan = dict(name="exam01", run_key=key, split="test", arms=dict(a="app", b="price01"),
                opponents={s: s for s in STYLES}, blocks=500, count=100, registry=None, repeat_of=None)
    exam.gate(plan)
    for change in (dict(run_key="k"), dict(split="validation"), dict(blocks=100), dict(repeat_of="x"),
                   dict(opponents=dict(rock="rock")), dict(arms=dict(a="app", b="deep01"))):
        with pytest.raises(exam.Locked):
            exam.gate({**plan, **change})
    file = exam.ENTRIES/"exam01.json"
    file.write_text(json.dumps({**entry, "files": {**entry["files"], "riverlab.py": "0"}}))
    with pytest.raises(exam.Locked):
        exam.gate(plan)


def test_fetch_checks_the_value(monkeypatch):
    class Reply:
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self, *a): return json.dumps(self.body).encode()

    good = dict(round=5, signature="ab"*48, randomness=hashlib.sha256(bytes.fromhex("ab"*48)).hexdigest())
    other = dict(round=5, signature="cd"*48, randomness=hashlib.sha256(bytes.fromhex("cd"*48)).hexdigest())
    for replies, ok in (([good, good], True), ([good, other], False), ([dict(good, round=6)], False),
                        ([dict(good, randomness="0"*64)], False)):
        left = iter(replies)
        exam.fetch.cache_clear()
        monkeypatch.setattr(exam.urllib.request, "urlopen", lambda ask, timeout: Reply(next(left)))
        if ok:
            assert exam.fetch(5) == good["randomness"]
        else:
            with pytest.raises(exam.Locked):
                exam.fetch(5)


def test_training_code_cannot_see_the_exam():
    """Training code and the app never name the strength tests, their results or their styles."""
    word = re.compile(r"(from|import)\s+strength\b|import_module\(.strength|data[/\\]+strength"
                      r"|strength[./\\]+(players|exam|report|runner)|players[./\\]+styles|STRENGTH_EXAMS")
    files = [*(ROOT/"learning").rglob("*.py"), *(ROOT/"engine").rglob("*.py"), *(ROOT/"oracle").rglob("*.py"),
             ROOT/"riverlab.py", ROOT/"serve.py"]
    bad = [f"{p.name}:{i}: {line.strip()}" for p in files
           for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if word.search(line)]
    assert not bad, bad


def test_a_candidate_may_play_each_kind_of_test_once(tmp_path, monkeypatch):
    from strength import report
    monkeypatch.setattr(runner, "OUT", tmp_path)
    plan = dict(name="now", split="validation", blocks=500, count=100, registry=None, repeat_of=None,
                arms=dict(app="app", price01="price01"), opponents={n: n for n in report.NEEDED["exploit"]})
    old = dict(plan, name="old", opponents={n: n for n in FIVE})
    runner.write_json(tmp_path/"old/plan.json", dict(plan=old))
    runner.check_plan(plan, tmp_path)                       # another kind of test
    with pytest.raises(ValueError, match="no second try"):
        runner.check_plan(dict(old, name="now"), tmp_path)


def test_a_wrong_probe_run_is_refused_before_play(tmp_path, monkeypatch):
    from strength import weakness
    monkeypatch.setattr(runner, "OUT", tmp_path)
    plan = dict(name="probe", split="validation", blocks=weakness.BLOCKS, count=100, registry=weakness.REGISTRY,
                repeat_of=None, arms=dict(app="app", price01="price01"), opponents=dict(probe="probe"))
    runner.check_plan(plan, tmp_path)
    for change in (dict(blocks=100), dict(count=50), dict(split="test"), dict(arms=dict(price01="price01"))):
        with pytest.raises(ValueError, match="could not be judged"):
            runner.check_plan({**plan, **change}, tmp_path)


def test_the_whole_development_verdict(tmp_path, monkeypatch):
    """One report from the three runs: the match, the exploit players and the probe."""
    from strength import report, weakness
    monkeypatch.setattr(runner, "OUT", tmp_path)

    def verdict(gain=60, against_exploit=0, probe_loss=300, **left_out):
        common = dict(split="validation", count=100, repeat_of=None, arms=dict(a="app", b="price01"))
        five, six = report.NEEDED["development"], report.NEEDED["exploit"]
        plans = {"match": dict(common, name="match", run_key="k", blocks=500, registry=None, opponents={n: n for n in five}),
                 "exploit": dict(common, name="exploit", run_key="e", blocks=500, registry=None, opponents={n: n for n in six}),
                 "probe": dict(common, name="probe", run_key="p", blocks=weakness.BLOCKS, registry=weakness.REGISTRY,
                               opponents=dict(probe="probe"))}
        level = {"match": (0, gain), "exploit": (0, against_exploit), "probe": (-300, -probe_loss)}

        def load(run, check_files=True):
            name = Path(run).name
            plan = plans[name]
            return plan, {(o, arm, b): [dict(chips=level[name][i] + (40 if (b+i*(b//2)) % 2 else -40))]
                          for o in plan["opponents"] for i, arm in enumerate("ab") for b in range(plan["blocks"])}
        monkeypatch.setattr(report, "load", load)
        (tmp_path/"match").mkdir(exist_ok=True)
        runs = dict(probe_run=tmp_path/"probe", exploit_run=tmp_path/"exploit") | left_out
        return report.report(tmp_path/"match", **runs)["passed"]

    assert verdict() is True
    assert verdict(gain=0) is False
    assert verdict(against_exploit=-40) is False
    assert verdict(probe_loss=600) is False
    assert verdict(probe_run=None) is None and verdict(exploit_run=None) is None
