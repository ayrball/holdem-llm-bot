"""Offline tests. No solver, private archive or network required."""
import gzip
import hashlib
import itertools
import json
import subprocess
import sys

import pytest

from oracle import clean_data as cd


def hand(**changes):
    return dict(combo="Ah2s", reach=.3, weight=.5, valid=12, eq=.5, ev=7,
                strategy=[.25, .75], evs=[4, 8]) | changes


def node(board="9c5d3h", **changes):
    cards = [board[i:i+2] for i in range(0, len(board), 2)]
    return dict(board=cards, street=len(cards)-3, pot=500, put=[250, 250], player=0,
                path=[dict(type="card", card=c) for c in cards[3:]],
                actions=[dict(kind="check", amount=0), dict(kind="bet", amount=375)],
                hands=[hand()], opp_hands=[{}]) | changes


@pytest.mark.parametrize("change,reason", [
    ({"combo": "AdAd"}, "duplicate_private_card"),
    ({"combo": "Ad1d"}, "invalid_combo"),
    ({"combo": "3d2d", "reach": 0, "eq": None}, "board_conflict"),
    ({"combo": "AcKh"}, "board_conflict"),
    ({"weight": 0}, "zero_weight"),
    ({"reach": 0}, "zero_reach"),
    ({"valid": 0}, "zero_valid"),
    ({"valid": False}, "invalid_valid"),
    ({"reach": -1}, "invalid_reach"),
    ({"eq": None}, "invalid_equity"),
    ({"ev": float("nan")}, "invalid_ev"),
    ({"strategy": None}, "action_length"),
    ({"evs": [1]}, "action_length"),
    ({"strategy": [1]}, "action_length"),
    ({"strategy": [.2, .7]}, "probability_sum"),
    ({"strategy": [1.1, -.1]}, "invalid_probability"),
    ({"evs": [float("inf"), 0]}, "invalid_action_ev"),
    ({"ev": 7.02}, "ev_mismatch"),
])
def test_row_exclusion(change, reason):
    assert cd.hand_error(hand(**change), {"9c", "5d", "3h", "2d", "Kh"}, 2) == reason


@pytest.mark.parametrize("record,reason", [
    (node("9c5d3h9c"), "duplicate_board_card"),
    (node("9c5d3s"), "flop_mismatch"),
    (node("9c5d3hKh", path=[]), "invalid_path"),
    (node(pot=None), "invalid_context"),
    (node(actions=[]), "invalid_actions"),
    (node(actions=[dict(kind="check", amount=0)]*2), "duplicate_action"),
    (node(actions=[dict(kind="check", amount=0)],
          hands=[hand(strategy=[1], evs=[7])]), "forced_action"),
])
def test_node_exclusion(record, reason):
    stats = cd.counters()
    assert cd.clean_node(record, {"9c", "5d", "3h"}, stats) is None
    assert stats["excluded"] == {reason: 1}


def test_class_with_paired_ranks():
    assert cd.flop_class("AcAdKc") == cd.flop_class("KsAhAs")
    assert cd.flop_class("AcAdKc") != cd.flop_class("KsAcAd")


def archive(root, pot, board, **changes):
    folder = root / pot / "v1g"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (board + ".jsonl.gz")
    with gzip.open(path, "wt") as out:
        for extra in ("", "Jc", "JcTs"):
            out.write(json.dumps(node(board + extra, hands=[hand(), hand(valid=0)])) + "\n")
    run = dict(board=board, pot_type=pot, menu="v1g", dump_file=path.name, state="done", gpu=True,
               error="", exploitability_pct_pot=.4, dump_nodes=3, dump_hand_rows=6,
               range_ip="AA", range_oop="KK", pot=500, stack=19750, config={"target": .5}) | changes
    with (folder / "manifest.jsonl").open("a") as out:
        out.write(json.dumps(run) + "\n")
    return path


def test_cli_split_and_counts(tmp_path):
    root, out = tmp_path / "raw", tmp_path / "clean"
    inputs = {}
    for pot, flop in [("srp200_lab", "9c5d3h"), ("3bp200_lab", "3s5h9d")]:
        for board in (flop, "KcQh3h", "7s4c2h"):
            path = archive(root, pot, board)
            inputs[path] = path.read_bytes()
    subprocess.run([sys.executable, "-m", "oracle.clean_data", "--input-root", str(root),
                    "--out-root", str(out), "--workers", "2"], cwd=cd.ROOT, check=True)
    assert all(p.read_bytes() == data for p, data in inputs.items())
    stats = json.loads((out / "stats.json").read_text())
    groups = [set(stats["classes"][s]) for s in cd.SPLITS]
    assert all(len(g) == 1 for g in groups)
    assert all(x.isdisjoint(y) for x, y in itertools.combinations(groups, 2))
    assert stats["total"]["excluded"] == {"zero_valid": 18}
    assert stats["total"]["counts"]["kept_rows"] == 18
    assert stats["total"]["streets"]["river.rows"] == 12
    assert stats["total"]["action_nodes"]["flop.bet"] == 6
    assert stats["total"]["action_mass"]["turn.bet"] == 4.5
    for split in cd.SPLITS:
        lines = (out / split / "manifest.jsonl").read_text().splitlines()
        assert len(lines) == 2
        for line in lines:
            rec = json.loads(line)
            assert rec["run"]["config"] == {"target": .5}
            assert rec["flop_class"] in stats["classes"][split]
            with gzip.open(out / rec["file"]) as f:
                records = list(map(json.loads, f))
            assert [r["source_line"] for r in records] == [1, 2, 3]
            assert all(r["hands"] == [hand()] and "opp_hands" not in r for r in records)
    with pytest.raises(FileExistsError):
        cd.build(root, out, ["srp200_lab"], "v1g", 1)


@pytest.mark.parametrize("changes", [{"state": "stopped"}, {"dump_nodes": 4}, {"dump_hand_rows": 7}])
def test_failed_archive_has_no_completion_marker(tmp_path, changes):
    archive(tmp_path, "pot", "9c5d3h", **changes)
    out = tmp_path / "out"
    with pytest.raises(ValueError):
        cd.build(tmp_path, out, ["pot"], "v1g", 1)
    assert not (out / "stats.json").exists()


def test_worker_retry_and_digests(tmp_path):
    args = (tmp_path, "pot", "9c5d3h")
    path = archive(*args, gpu=False)
    manifest = path.parent / "manifest.jsonl"
    latest = json.loads(manifest.read_text())
    latest.update(gpu=True, config={"target": .4}, config_fingerprint="worker",
                  dump_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                  content_sha256=hashlib.sha256(gzip.decompress(path.read_bytes())).hexdigest())
    with manifest.open("ab") as f:
        f.write(json.dumps(latest).encode() + b'\n{"board":')
    original = manifest.read_bytes()
    job, = cd.jobs(tmp_path, ["pot"], "v1g")
    assert cd.build_file((*job, tmp_path / "out"))["run"] == latest
    assert manifest.read_bytes() == original
    latest["content_sha256"] = "bad"
    manifest.write_text(json.dumps(latest) + "\n")
    job, = cd.jobs(tmp_path, ["pot"], "v1g")
    with pytest.raises(ValueError, match="Content digest"):
        cd.build_file((*job, tmp_path / "bad"))
    latest["dump_sha256"] = "bad"
    manifest.write_text(json.dumps(latest) + "\n")
    with pytest.raises(ValueError, match="File digest"):
        list(cd.jobs(tmp_path, ["pot"], "v1g"))


@pytest.mark.parametrize("changes", [
    {"gpu": False}, {"gpu": 1}, {"config": {"target": .39}},
    {"config": {"target": float("nan")}}, {"exploitability_pct_pot": .50001},
    {"exploitability_pct_pot": float("nan")}, {"error": "failed"},
])
def test_no_fallback_to_superseded_record(tmp_path, changes):
    path = archive(tmp_path, "pot", "9c5d3h")
    manifest = path.parent / "manifest.jsonl"
    legacy = json.loads(manifest.read_text())
    del legacy["config"]
    manifest.write_text(json.dumps(legacy) + "\n")
    assert len(list(cd.jobs(tmp_path, ["pot"], "v1g"))) == 1
    with manifest.open("a") as stream:
        stream.write(json.dumps(legacy | changes) + "\n")
    with pytest.raises(ValueError, match="Invalid manifest"):
        list(cd.jobs(tmp_path, ["pot"], "v1g"))
