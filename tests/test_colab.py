"""Offline checks for the generated Colab notebook and its batch gate."""
import gzip
import json
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

from scripts import colab_run, make_colab_notebook, pack_for_colab

POT = "srp200_lab"
MENU = "v1g"


def test_generated_notebook(tmp_path, monkeypatch):
    expected = make_colab_notebook.OUT.read_text(encoding="utf-8")
    monkeypatch.setattr(make_colab_notebook, "OUT", tmp_path / "test.ipynb")
    make_colab_notebook.main()
    assert make_colab_notebook.OUT.read_text(encoding="utf-8") == expected
    cells = json.loads(expected)["cells"]
    assert len({c["id"] for c in cells}) == len(cells)
    for cell in cells:
        if cell["cell_type"] == "code":
            compile("".join(cell["source"]), cell["id"], "exec")
    source = "".join("".join(c["source"]) for c in cells)
    assert "check=True" in source and "set -euo pipefail" in source
    assert 'MENU = "v1g"' in source and '"-m", "scripts.colab_run"' in source
    assert 'OUT_ROOT = DRIVE_DIR / "precompute-v2"' in source
    assert "no licence file" not in source and "compute units" not in source


def test_bundle(tmp_path, monkeypatch):
    root = pack_for_colab.ROOT
    for pattern in pack_for_colab.INCLUDE:
        for path in root.glob(pattern):
            copy = tmp_path / path.relative_to(root)
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(path.read_bytes())
    monkeypatch.setattr(pack_for_colab, "ROOT", tmp_path)
    pack_for_colab.main()
    with zipfile.ZipFile(tmp_path / "dist/holdem_colab.zip") as archive:
        archive.extractall(tmp_path / "project")
        # Reject the menu before any solve. This also checks imports in the extracted zip.
        result = subprocess.run([sys.executable, "-m", "scripts.colab_run", POT, "auto", "10", "600", "out"],
                                cwd=tmp_path / "project", capture_output=True, text=True)
        assert result.returncode != 0 and "Select v1g" in result.stderr
        assert {"scripts/colab_run.py", "oracle/precompute.py", "oracle/clean_data.py",
                "oracle/preflop/hu200bb.json", "tests/test_engine_basics.py", "tests/test_hand.py",
                "NOTICE", "licenses/GTOpen-Apache-2.0.txt"} <= set(archive.namelist())


def export(directory, **changes):
    directory.mkdir(parents=True, exist_ok=True)
    row = dict(config={"max_nodes": 1}, board="Ks7h2d", pot_type=POT, menu=MENU, pot=500, stack=19750, state="done",
               gpu=True, error="", exploitability_pct_pot=0.3, solve_s=5, dump_nodes=1,
               dump_hand_rows=1, dump_file="Ks7h2d.jsonl.gz")
    row.update(changes)
    with (directory / "manifest.jsonl").open("a") as file:
        print(json.dumps(row), file=file)
    return row


def decision(directory, **hand_changes):
    hand = dict(combo="AsAh", reach=1, weight=1, valid=20, eq=0.8, strategy=[0.5, 0.5],
                evs=[300, 400], ev=350)
    hand.update(hand_changes)
    node = dict(board=["Ks", "7h", "2d"], street=0, path=[], player=0, pot=500, put=[250, 250],
                actions=[dict(kind="check", amount=0), dict(kind="bet", amount=375)], hands=[hand])
    with gzip.open(directory / "Ks7h2d.jsonl.gz", "wt") as file:
        print(json.dumps(node), file=file)


@pytest.mark.parametrize("changes", [dict(gpu=False), dict(state="stopped"), dict(error="failed"),
                                     dict(exploitability_pct_pot=0.6), dict(dump_nodes=0)])
def test_failed_smoke_blocks_batch(tmp_path, monkeypatch, changes):
    calls = []

    def fake(args, check):
        calls.append(args)
        assert check
        export(Path(args[args.index("--out-root") + 1]) / POT / MENU, **changes)

    monkeypatch.setattr(subprocess, "run", fake)
    with pytest.raises(ValueError, match="GPU export"):
        colab_run.run(POT, MENU, "10", 600, tmp_path)
    assert len(calls) == 1


@pytest.mark.parametrize("changes", [dict(strategy=[0.1, 0.2]), dict(reach=0), dict(evs=[1]),
                                     dict(ev=10), dict(combo="KsAh")])
def test_invalid_decision(tmp_path, changes):
    row = export(tmp_path)
    decision(tmp_path, **changes)
    with pytest.raises(ValueError, match="No usable"):
        colab_run.check_decision(tmp_path, row)


@pytest.mark.parametrize("resume", [True, False])
def test_batch_uses_current_flags_and_only_new_rows(tmp_path, monkeypatch, capsys, resume):
    help_text = subprocess.check_output([sys.executable, "oracle/precompute.py", "--help"],
                                        cwd=pack_for_colab.ROOT, text=True)
    batch = tmp_path / POT / MENU
    export(batch, board="Ac8c3c", gpu=False)
    calls = []

    def fake(args, check):
        assert check
        flags = dict(zip(args[2::2], args[3::2]))
        assert all(flag in help_text for flag in flags)
        assert flags["--menu"] == MENU and flags["--pot-type"] == POT
        calls.append(flags["--flops"])
        directory = Path(flags["--out-root"]) / POT / MENU
        if directory != batch:
            export(directory)
            decision(directory)
        elif not resume:
            export(batch, config={"max_nodes": 600})
            export(batch, board="Kh8c3c", gpu=False)
            export(batch, menu="other", gpu=False)

    monkeypatch.setattr(subprocess, "run", fake)
    colab_run.run(POT, MENU, "10", 600, tmp_path)
    assert calls == ["1", "10"]
    assert f"This batch wrote {int(not resume)} flops" in capsys.readouterr().out

def test_partial_final_line(tmp_path):
    export(tmp_path)
    path = tmp_path / "manifest.jsonl"
    size = path.stat().st_size
    with path.open("ab") as file:
        file.write(b'{"board":')
    start = colab_run.committed_bytes(tmp_path)
    assert start == size
    assert list(colab_run.results(tmp_path, POT, MENU)) == ["Ks7h2d"]
    with path.open("r+b") as file:
        file.truncate(size)
    export(tmp_path, board="Ac8c3c")
    assert list(colab_run.results(tmp_path, POT, MENU, start)) == ["Ac8c3c"]


def test_unsupported_menu(tmp_path):
    with pytest.raises(ValueError, match="v1g"):
        colab_run.run(POT, "auto", "10", 600, tmp_path)


def test_wrong_root_pot(tmp_path):
    row = export(tmp_path)
    decision(tmp_path)
    row["pot"] = 1750
    with pytest.raises(ValueError, match="root"):
        colab_run.check_decision(tmp_path, row)
