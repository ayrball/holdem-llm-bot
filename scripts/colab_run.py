"""Run the Colab smoke check and batch from the extracted project root."""
from __future__ import annotations

import gzip
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from engine.menus import TreeState, V1G
from oracle.clean_data import hand_error, node_error

TARGET = 0.5


def committed_bytes(directory: Path) -> int:
    """Ignore a partial final line that precompute will truncate on restart."""
    manifest = directory / "manifest.jsonl"
    if not manifest.exists():
        return 0
    with manifest.open("rb") as file:
        return sum(len(line) for line in file if line.endswith(b"\n"))


def results(directory: Path, pot: str, menu: str, start=0, config=None) -> dict:
    """Keep the last record per board for this pot and menu."""
    manifest = directory / "manifest.jsonl"
    rows = {}
    if manifest.exists():
        with manifest.open("rb") as file:
            file.seek(start)
            for line in file:
                if line.endswith(b"\n") and line.strip():
                    row = json.loads(line)
                    if (row["pot_type"] == pot and row["menu"] == menu
                            and (config is None or row["config"] == config)):
                        rows[row["board"]] = row
    return rows


def check_result(row: dict) -> None:
    if (row["gpu"] is not True or row["state"] != "done" or row.get("error")
            or not 0 <= row["exploitability_pct_pot"] <= TARGET
            or row["dump_nodes"] <= 0 or row["dump_hand_rows"] <= 0):
        raise ValueError(f"Expected a completed GPU export within target for {row['board']}")


def check_decision(directory: Path, row: dict) -> None:
    check_result(row)
    with gzip.open(directory / row["dump_file"], "rt", encoding="utf-8") as file:
        node = json.loads(next(file, "null"))
    root = TreeState.root(row["pot"], row["stack"])
    flop = {row["board"][i:i+2] for i in (0, 2, 4)}
    if (not node or node_error(node, flop) or node["path"] != [] or node["street"] != 0
            or node["player"] != root.to_act or node["pot"] != root.pot):
        raise ValueError("Missing or mismatched flop root")
    actions = node["actions"]
    expected = root.legal(V1G)
    if len(actions) != len(expected) or any(
        a["kind"] != e.kind or (e.kind != "check" and not math.isclose(a["amount"], e.to))
        for a, e in zip(actions, expected)
    ):
        raise ValueError("Exported actions do not match V1G")
    for hand in node["hands"]:
        if not hand_error(hand, node["board"], len(actions)):
            print("Verified GPU decision", row["board"], hand["combo"], flush=True)
            return
    raise ValueError("No usable strategy and action EVs at the flop root")


def run(pot: str, menu: str, flops: str, max_nodes: int, out_root: Path) -> None:
    if menu != V1G.menu_id or pot not in ("srp200_lab", "3bp200_lab"):
        raise ValueError("Select v1g and a supported Lab pot")
    common = [sys.executable, "oracle/precompute.py", "--pot-type", pot, "--menu", menu,
              "--range-cutoff", "0.05", "--target", str(TARGET), "--turn-cards", "3", "--river-cards", "2"]
    with TemporaryDirectory() as smoke:
        subprocess.run(common + ["--flops", "1", "--max-nodes", "1", "--port", "3750",
                                 "--out-root", smoke], check=True)
        directory = Path(smoke) / pot / menu
        row, = results(directory, pot, menu).values()
        check_decision(directory, row)

    directory = out_root / pot / menu
    config = dict(row["config"], max_nodes=max_nodes)
    start = committed_bytes(directory)
    subprocess.run(common + ["--flops", flops, "--max-nodes", str(max_nodes),
                             "--port", "3751", "--out-root", str(out_root)], check=True)
    new = results(directory, pot, menu, start, config).values()
    for row in new:
        check_result(row)
    print(f"This batch wrote {len(new)} flops and {sum(r['dump_hand_rows'] for r in new)} hand rows.")
    if new:
        print("Max exploitability (% pot)", max(r["exploitability_pct_pot"] for r in new))
        print("Total solve time (s)", sum(r["solve_s"] for r in new))


if __name__ == "__main__":
    pot, menu, flops, nodes, output = sys.argv[1:]
    run(pot, menu, flops, int(nodes), Path(output))
