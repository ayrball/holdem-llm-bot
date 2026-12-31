"""Runner, records and report tool. This module is also the registry that the workers import."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from strength import core, records, report, runner

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = "tests.test_strength_runner"

# Without the data folder there is no list of trained flops. Spawned workers import this too.
if not (ROOT/"data/candidates/limp01/boards.json").exists():
    core.trained_boards = lambda: frozenset()


# ------------------------------------------------------------------ players for the workers
def flag(name) -> Path:
    return Path(os.environ["STRENGTH_TEST_DIR"])/name


class Mix(core.Player):
    """Calls, and sometimes raises the minimum. Flag files make it misbehave."""

    def start(self, seed):
        if flag("pause.once").exists():
            flag("pause.once").unlink()
            Path(flag("pause.once.path").read_text()).touch()

    def act(self, s, u):
        if flag("void.count").exists() and (left := int(flag("void.count").read_text())):
            flag("void.count").write_text(str(left-1))
            raise core.Void("clock")
        if flag("crash").exists():
            raise KeyError("planted crash")
        if flag("edit").exists():          # same size and time, other content
            path, before = flag("weights"), flag("weights").stat()
            path.write_text("B")
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        if s.bounds.agg_min_to is not None and u < .25:
            return core.wager(s, s.bounds.agg_min_to), "mix"
        return "check" if s.bounds.can_check else "call", "mix"

    def files(self):
        return [flag("weights")] if flag("weights").exists() else []


def make_bot(name):
    return {"mix": Mix}[name]()


def make_rival(name):
    if name == "folder":
        return core.Hosted("rehearsal", "Folder")
    return {"mix": Mix}[name]()


# ------------------------------------------------------------------ helpers
ARGS = dict(run_key="test-key", split="validation", arms=["a=mix", "b=mix"], opponents=["folder", "mix"],
            blocks=2, count=4, registry=REGISTRY)


def go(out, name="base", workers=1, **kw):
    return runner.run(name, out=out, workers=workers, **{**ARGS, **kw})


SMALL = dict(arms=["a=mix"], opponents=["mix"])


def hashes(out, name="base"):
    return {p.relative_to(out/name).as_posix(): json.loads(p.read_text())["hash"]
            for p in (out/name).glob("*/a/b*.json")}


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    os.environ["STRENGTH_TEST_DIR"] = str(tmp_path_factory.mktemp("flags"))
    out = tmp_path_factory.mktemp("base")
    assert go(out)["complete"]
    return out


@pytest.fixture(autouse=True)
def flags(tmp_path, monkeypatch):
    (tmp_path/"flags").mkdir()
    monkeypatch.setenv("STRENGTH_TEST_DIR", str(tmp_path/"flags"))
    return tmp_path/"flags"


# ------------------------------------------------------------------ records
def test_records_find_opened_files(tmp_path):
    records.start()
    for name in ("read.bin", "written.txt", ".venv/x", "run/block"):
        (tmp_path/name).parent.mkdir(exist_ok=True)
        (tmp_path/name).write_text("1")
    for name in ("read.bin", ".venv/x", "run/block"):
        (tmp_path/name).read_bytes()
    made = records.manifest(root=tmp_path, exclude=[tmp_path/"run"])
    assert list(made["files"]) == ["read.bin"] and made["digest"] == records.digest(made)
    assert records.changed(made["files"], tmp_path) == []
    (tmp_path/"read.bin").write_text("2")
    assert records.changed(made["files"], tmp_path) == ["read.bin"]


# ------------------------------------------------------------------ runner
def test_run_saves_blocks_and_manifests(base):
    folder = base/"base"
    block = json.loads((folder/"folder/a/b0000.json").read_text())
    made = runner.load_manifest(folder, block["manifest"])
    assert len(block["rows"]) == 8 and block["attempts"] == 1
    assert {"strength/core.py", "strength/players/rehearsal.py", "strength/players/host.py"} <= set(made["files"])
    assert report.compare_arms(folder, "a", "b") == 0


def test_three_workers_reverse_order_give_the_same_hands(base, capfd):
    go(base, "again", workers=3, repeat_of="base", order="reverse")
    lines = capfd.readouterr().out.split()
    assert lines == [str(i) for i in range(1, 9)]          # only the number of finished blocks
    assert hashes(base, "again") == hashes(base) and len(hashes(base)) == 4
    assert report.compare(base/"base", base/"again") == 0


def test_pause_resume_and_changed_file(tmp_path, flags, base):
    out = tmp_path/"out"
    (flags/"weights").write_text("A")
    (flags/"pause.once.path").write_text(str(out/"base/PAUSE"))
    (flags/"pause.once").touch()
    args = dict(SMALL, blocks=3)
    first = go(out, **args)
    assert not first["complete"] and 0 < first["finished"] < first["total"]
    with pytest.raises(report.Rejected, match="not complete"):
        report.load(out/"base")
    (out/"base/PAUSE").unlink()
    (flags/"weights").write_text("changed")
    with pytest.raises(ValueError, match="manifest does not match.*weights"):
        go(out, **args)
    (flags/"weights").write_text("A")
    assert go(out, **args)["complete"]
    # The first two blocks of arm a against "mix" are the same hands as in the base run.
    resumed = hashes(out)
    assert len(resumed) == 3 and {k: v for k, v in hashes(base).items() if k in resumed}.items() <= resumed.items()
    assert sum(k in resumed for k in hashes(base)) == 2
    with pytest.raises(ValueError, match="another plan"):
        go(out, **dict(args, blocks=4))
    with pytest.raises(ValueError, match="already used"):
        go(out, "other", **args)


def test_cancelled_blocks(tmp_path, flags, base):
    (flags/"void.count").write_text("2")
    assert go(tmp_path, **SMALL)["complete"]
    assert len(runner.read_json(tmp_path/"base/voids.json")) == 2
    assert runner.read_json(tmp_path/"base/mix/a/b0000.json")["attempts"] == 3
    (flags/"void.count").write_text("9")
    with pytest.raises(RuntimeError, match="4 cancelled blocks"):
        go(tmp_path/"many", **SMALL)
    (flags/"void.count").unlink()
    with pytest.raises(RuntimeError, match="4 cancelled blocks"):
        go(tmp_path/"many", **SMALL)


def test_crash_and_change_during_a_run_stop_it(tmp_path, flags):
    (flags/"crash").touch()
    with pytest.raises(RuntimeError, match="(?s)opponent mix, arm a, block 0.*planted crash"):
        go(tmp_path/"crash", **SMALL)
    (flags/"crash").unlink()
    (flags/"weights").write_text("A")
    (flags/"edit").touch()
    # One block: only the check at the end of the worker can see this change.
    go_args = dict(SMALL, blocks=1)
    with pytest.raises(RuntimeError, match="File changed during the run"):
        go(tmp_path/"edit", **go_args)
    with pytest.raises(report.Rejected, match="failed"):
        report.load(tmp_path/"edit/base")
    with pytest.raises(RuntimeError, match="This run failed"):
        go(tmp_path/"edit", **go_args)


def test_command_line():
    for module in ("strength.runner", "strength.report"):
        done = subprocess.run([sys.executable, "-m", module, "--help"], cwd=ROOT, capture_output=True, text=True)
        assert done.returncode == 0 and "usage" in done.stdout


# ------------------------------------------------------------------ report
def test_report_of_a_rehearsal_is_never_a_pass(base, tmp_path):
    shutil.copytree(base, tmp_path/"copy")
    out = report.report(tmp_path/"copy/base")
    assert out["passed"] is None and out["not_judged"]
    assert [r["gain"]["mean"] for r in out["opponents"]] == [0, 0]
    assert "NOT JUDGED" in (tmp_path/"copy/base/report.md").read_text()


def test_only_the_real_setup_is_judged():
    real = dict(registry=None, repeat_of=None, blocks=500, count=100, split="validation",
                arms={"app": "app", "new": "price01"}, opponents={n: n for n in report.NEEDED["development"]})
    judged = lambda base="app", new="new", **change: report._not_judged({**real, **change}, "development", base, new,
                                                                                 runner.OUT/"x")
    assert judged() == []
    swapped = {**real["opponents"], "cfr": "folder"}           # wrong opponent behind a good label
    twice = {**real["opponents"], "cfr": "wiz"}
    for fault in (dict(opponents=swapped), dict(opponents=twice)):
        assert "exactly these opponents" in judged(**fault)[0]
    assert judged("new", "app") == ["the base arm is not the app bot", "the new arm is not a candidate"]
    assert judged(arms={"app": "app", "new": "app-copy"}) == ["the new arm is not a candidate"]


def test_records_see_scripts_on_a_command_line(tmp_path):
    records.start()
    (tmp_path/"tool.py").write_text("pass")
    subprocess.run([sys.executable, "tool.py"], cwd=tmp_path, check=True)
    assert "tool.py" in records.manifest(root=tmp_path)["files"]


def edit(run, opponent, arm, change, rehash=True):
    path = run/opponent/arm/"b0000.json"
    data = json.loads(path.read_text())
    change(data["rows"])
    if rehash:
        data["hash"] = runner.text_hash(data["rows"])
    path.write_text(json.dumps(data))


def both(change):
    return lambda run: [edit(run, "folder", arm, change) for arm in "ab"]


def other_split(rows):
    pack = core.deals("elsewhere", 0, "test", 1)
    rows[0]["deal"] = pack[0].deal_key


def other_manifest(run):
    path = run/"mix/a/b0000.json"
    data = json.loads(path.read_text())
    data["manifest"] = runner.read_json(run/"complete.json")["manifests"]["folder/a"][::-1]
    path.write_text(json.dumps(data))


def changed_manifest(run):
    name = runner.read_json(run/"complete.json")["manifests"]["mix/a"]
    path = run/"manifests"/f"{name}.json"
    made = json.loads(path.read_text())
    made["files"]["strength/core.py"] = "0"*64
    path.write_text(json.dumps(made))


def second_use(run):
    plan = runner.read_json(run/"plan.json")
    plan["plan"]["name"] = "intruder"
    runner.write_json(run.parent/"intruder/plan.json", plan)


def change_rows(change, rehash=True, arm="a"):
    return lambda run: edit(run, "folder", arm, change, rehash)


FAULTS = {
    "Missing block": lambda run: (run/"mix/b/b0001.json").unlink(),
    "Extra block": lambda run: shutil.copy(run/"mix/a/b0000.json", run/"mix/a/b0002.json"),
    "Changed row": change_rows(lambda r: r[0].update(chips=r[0]["chips"]+100), rehash=False),
    "Changed manifest": changed_manifest,
    "different manifests": other_manifest,
    "Repeated deal": both(lambda r: r[1].update(deal=r[0]["deal"])),
    "Deals differ between arms": change_rows(other_split, arm="b"),
    "Wrong split": both(other_split),
    "Wrong payoff": change_rows(lambda r: r[0].update(chips=r[0]["chips"]+100)),
    "Wrong seat order": change_rows(lambda r: r[0].update(seat=1-r[0]["seat"])),
    "Run key used twice": second_use,
}


@pytest.mark.parametrize("message", FAULTS)
def test_planted_fault_is_rejected(base, tmp_path, message):
    shutil.copytree(base/"base", tmp_path/"base")
    shutil.copy(base/"run_keys.json", tmp_path)
    report.load(tmp_path/"base", check_files=False)
    FAULTS[message](tmp_path/"base")
    with pytest.raises(report.Rejected, match=message):
        report.load(tmp_path/"base", check_files=False)


def test_changed_file_after_the_run_and_compare(base, tmp_path, flags):
    (flags/"weights").write_text("A")
    go(tmp_path, **SMALL)
    report.load(tmp_path/"base")
    (flags/"weights").write_text("B")
    with pytest.raises(report.Rejected, match="Changed file since the run.*weights"):
        report.load(tmp_path/"base")
    shutil.copytree(base, tmp_path/"copy")
    edit(tmp_path/"copy/base", "folder", "b", lambda r: r[0]["sources"].update(extra=1))
    assert report.compare_arms(tmp_path/"copy/base", "a", "b") == 1
    assert report.compare(base/"base", tmp_path/"copy/base") == 1
