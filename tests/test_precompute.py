"""Exercise publication and restart without running the solver."""
from copy import deepcopy
import gzip
import json
import socket
import sys
from types import SimpleNamespace

import pytest

from oracle import precompute as pc
from oracle.gtopen_client import GTOpenServer, check_solution

BOARD = "Ks7h2d"


@pytest.fixture
def job(tmp_path, monkeypatch):
    lab = tmp_path / "lab.json"
    entry = dict(pot_bb=6.5, eff_stack_bb=196.75, range_oop="AA,22:0.01,33:0.05", range_ip="QQ")
    lab.write_text(json.dumps({"export_open_call": entry}))
    monkeypatch.setattr(pc, "LAB_FILE", lab)
    monkeypatch.setattr(pc, "SERVER_EXE", pc.ROOT / "oracle/gtopen_client.py")
    monkeypatch.setattr(pc.subprocess, "check_output", lambda *a, **kw: "revision")
    monkeypatch.setattr(pc, "canonical_flops", lambda n: [BOARD])
    directory = tmp_path / "srp200_lab/v1g"
    job = SimpleNamespace(directory=directory, dump=directory / f"{BOARD}.jsonl.gz",
                          manifest=directory / "manifest.jsonl", solves=0, starts=0,
                          result={}, change=None, fail=False, lab=lab)
    hand = dict(combo="AcAd", weight=1, reach=1, valid=1, eq=.8, ev=520,
                strategy=[.4, .6], evs=[520, 520])
    job.node = dict(node_type="action", player=0, board=["Ks", "7h", "2d"], street=0,
                    pot=650, put=[325, 325], players=[dict(hands=[hand]), dict(hands=[dict(hand, combo="QcQd")])],
                    actions=[dict(kind="check", amount=0), dict(kind="bet", amount=487.5)])

    class Server:
        def __init__(self, **kwargs):
            assert kwargs["gpu"]

        def start(self):
            job.starts += 1

        def build_spot(self, *args):
            self.request = pc.spot_request(*args)
            return dict(board=BOARD, nodes=3)

        def solve(self, *args):
            job.solves += 1
            self.st = dict(state="done", error="", iteration=10, elapsed_secs=.1, gpu=True,
                           exploit_pct=.2, spot_request=self.request, tree={"board": BOARD})
            self.st.update(job.result)
            return self.st

        def status(self):
            return self.st

        def node(self, path):
            if job.change:
                self.st = dict(self.st, spot_request=dict(self.request, **job.change))
            if path and job.fail:
                raise InterruptedError
            if len(path) == 1 and path[0]["index"] == 0 and hasattr(job, "child"):
                return job.child
            return dict(node_type="terminal_fold") if path else job.node

        def stop(self):
            pass

    monkeypatch.setattr(pc, "GTOpenServer", Server)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["precompute", "--out-root", str(tmp_path),
                                        "--pot-type", "srp200_lab", *args])
        pc.main()

    job.run = run
    return job


def test_resume_and_config(job):
    job.run()
    row = json.loads(job.manifest.read_bytes())
    assert row["config_fingerprint"] == pc.fingerprint(row["config"])
    assert row["config"]["sizing"] == pc.MENUS["v1g"]
    assert row["config"]["solver_revision"] == "revision"
    assert (row["pot"], row["stack"], row["range_oop"]) == (650, 19675, "AA,33:0.05")
    assert row["dump_sha256"] == pc.sha256(job.dump)
    assert row["dump_nodes"] == row["dump_hand_rows"] == 1
    assert json.loads(gzip.decompress(job.dump.read_bytes()))["hands"][0]["strategy"] == [.4, .6]
    with job.manifest.open("ab") as f:
        f.write(b'{"board":"partial')
    job.run()
    assert job.solves == job.starts == 1
    assert json.loads(job.manifest.read_bytes()) == row
    job.run("--target", "0.3")
    job.run("--target", "0.3", "--range-cutoff", "0")
    assert pc.latest_rows(job.manifest)[BOARD]["range_oop"] == "AA,22:0.01,33:0.05"
    job.lab.write_text(job.lab.read_text().replace("QQ", "KK"))
    job.run("--target", "0.3", "--range-cutoff", "0")
    job.run("--target", "0.3", "--range-cutoff", "0", "--max-nodes", "1")
    assert job.solves == 5


@pytest.mark.parametrize("damage", [None, b"", b"corrupt", gzip.compress(b"{}\n")])
def test_retry_damaged(job, damage):
    job.run()
    if damage is None:
        job.dump.unlink()
    else:
        job.dump.write_bytes(damage)
    job.run()
    job.run()
    assert job.solves == 2


@pytest.mark.parametrize("result", [
    dict(state="idle"), dict(state="ready"), dict(state="stopped"), dict(error="crashed"),
    dict(gpu=False), dict(iteration=0), dict(exploit_pct=None), dict(exploit_pct=float("nan")),
    dict(exploit_pct=float("inf")), dict(exploit_pct=-.1), dict(exploit_pct=.501),
    dict(tree={"board": "Ac2c3s"}),
])
def test_reject_solve(job, result):
    job.result = result
    with pytest.raises(RuntimeError):
        job.run()
    assert not job.dump.exists() and not job.manifest.read_bytes()
    job.result = {}
    job.run()
    assert job.solves == 2


def test_interrupted_export_preserves_previous(job):
    job.run()
    old = job.dump.read_bytes(), job.manifest.read_bytes()
    job.fail = True
    with pytest.raises(InterruptedError):
        job.run("--target", ".4")
    assert old == (job.dump.read_bytes(), job.manifest.read_bytes())
    assert not list(job.directory.glob("*.tmp.gz"))


@pytest.mark.parametrize("change", [dict(board="As7h2d"), dict(effective_stack=50), dict(range_ip="KK")])
def test_replaced_spot(job, change):
    job.change = change
    with pytest.raises(RuntimeError, match="configuration"):
        job.run()
    assert not job.dump.exists() and not job.manifest.read_bytes()


@pytest.mark.parametrize("bad", [dict(strategy=[1]), dict(strategy=[.6,.5]), dict(evs=[1]),
                                 dict(combo="KsAs"), dict(reach=0), dict(ev=None), dict(ev=0)])
def test_bad_decision(job, bad):
    job.node["players"][0]["hands"][0].update(bad)
    with pytest.raises(ValueError):
        job.run()
    assert not job.dump.exists() and not job.manifest.read_bytes()


def test_exclusive_workers(tmp_path):
    with pc.writer_lock(tmp_path):
        with pytest.raises(RuntimeError, match="lock"), pc.writer_lock(tmp_path):
            pytest.fail("second writer entered")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        srv = GTOpenServer(port=listener.getsockname()[1])
        with pytest.raises(RuntimeError, match="port"):
            srv.start()
        assert srv.proc is None


def test_gpu_fallback_stops(monkeypatch):
    srv = GTOpenServer()
    srv.request = dict(board=BOARD)
    calls = []
    states = iter([dict(state="ready", spot_request=srv.request, tree=dict(board=BOARD, gpu_available=True)),
                   dict(state="running", gpu=False, gpu_note="fallback")])
    monkeypatch.setattr(srv, "status", lambda: next(states))
    monkeypatch.setattr(srv, "_post", lambda path, body: calls.append(path))
    with pytest.raises(RuntimeError, match="fallback"):
        srv.solve()
    assert calls == ["/api/solve", "/api/stop"]
    check_solution(dict(state="done", gpu=False, iteration=2, exploit_pct=.5), .5, False)


def test_default_root():
    assert pc.OUT_ROOT == pc.ROOT / "data/precompute-v2"


def test_bad_temporary_file(job, monkeypatch):
    original = pc.dump_tree

    def corrupt(srv, path, *args):
        stats = original(srv, path, *args)
        path.write_bytes(gzip.compress(b""))
        return stats

    monkeypatch.setattr(pc, "dump_tree", corrupt)
    with pytest.raises(ValueError, match="incomplete"):
        job.run()
    assert not job.dump.exists() and not job.manifest.read_bytes()


def test_empty_tree(job):
    job.node = dict(node_type="terminal_fold")
    with pytest.raises(ValueError, match="root"):
        job.run()
    assert not job.dump.exists() and not job.manifest.read_bytes()


def test_retry_rejected_record(job):
    job.run()
    row = json.loads(job.manifest.read_bytes())
    row["gpu"] = False
    job.manifest.write_text(json.dumps(row) + "\n")
    job.run()
    assert job.solves == 2


def force(node):
    node["actions"] = node["actions"][:1]
    node["players"][0]["hands"][0].update(strategy=[1], evs=[520])


@pytest.mark.parametrize("forced", [False, True])
def test_keep_unreachable_child(job, forced):
    job.child = deepcopy(job.node)
    if forced:
        force(job.child)
    job.child["players"][0]["hands"][0].update(reach=0, eq=None, ev=None, strategy=None, evs=None)
    job.run()
    job.run()
    assert job.solves == 1
    row = json.loads(job.manifest.read_bytes())
    assert row["live_choice_nodes"] == 1 and row["dump_nodes"] == 2
    with gzip.open(job.dump) as f:
        root, child = map(json.loads, f)
    assert child["hands"][0]["reach"] == 0


def test_forced_root_requires_live_choice_elsewhere(job):
    job.child = deepcopy(job.node)
    force(job.node)
    with pytest.raises(ValueError, match="multiple actions"):
        job.run("--max-nodes", "1")
    assert not job.dump.exists() and not job.manifest.read_bytes()
    job.run()
    assert json.loads(job.manifest.read_bytes())["live_choice_nodes"] == 1


def test_dead_root_rejected_even_with_live_child(job):
    job.child = deepcopy(job.node)
    job.node["players"][0]["hands"][0].update(reach=0)
    with pytest.raises(ValueError, match="root"):
        job.run()
