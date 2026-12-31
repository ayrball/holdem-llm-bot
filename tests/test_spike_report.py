import json

import pytest

from oracle.spike import report


def test_gpu_memory_columns(tmp_path, monkeypatch):
    base = dict(config="v1g", iterations=10, exploitability_pct_pot=0.4, solve_s=1)
    rows = [
        dict(base, phase="gpu_server", board="Ks7h2d", engine="server-gpu", vram_est_mb=1234.5),
        dict(base, phase="gpu_solve", board="Qd9c4s", peak_gpu_mb_total=9000,
             gpu_mb_baseline=600, vram_est_mb=8000),
        dict(base, phase="gpu_solve", board="Jc9c5c", peak_gpu_mb_total=0, gpu_mb_baseline=0),
    ]
    source = tmp_path / "results.jsonl"
    source.write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    output = tmp_path / "report.md"
    monkeypatch.setattr(report, "RESULTS", source)
    monkeypatch.setattr(report, "OUT", output)
    monkeypatch.setattr(report, "solver_commit", lambda: "test")
    report.main()

    lines = output.read_text(encoding="utf-8").splitlines()
    assert any("measured peak GPU MiB | baseline MiB | estimated VRAM MB" in line for line in lines)
    expected = {
        "Ks7h2d": ["N/A", "N/A", "1234.5"],
        "Qd9c4s": ["9000.0", "600.0", "8000.0"],
        "Jc9c5c": ["N/A", "N/A", "N/A"],
    }
    for board, cells in expected.items():
        line = next(line for line in lines if board in line)
        assert line.strip("| ").split(" | ")[-3:] == cells


@pytest.mark.parametrize(("row", "expected"), [
    (dict(completed=True, solved=False, target_met=False), "completed, target missed"),
    (dict(completed=True, solved=True, target_met=True), "solved"),
    (dict(solved=True, exploitability=3, target_exploitability=2), "completed, target missed"),
    (dict(solved=True, exploitability=None, target_exploitability=2), "completed, target unverified"),
    (dict(solved=True, exploitability=2, target_exploitability=2), "solved"),
    (dict(timed_out=True), "timeout"),
])
def test_solve_outcome(row, expected):
    assert report.outcome(row) == expected
