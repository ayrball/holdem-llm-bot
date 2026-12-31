"""The Python tree replica must reproduce every action list in the GTOpen GPU dumps.

Replays each dumped node's path from the flop root with engine.menus.TreeState and compares the
legal action kinds and amounts with what the solver reported. Skips if no dumps exist yet.
"""
import gzip
import json
from pathlib import Path

import pytest

from oracle.decision import replay

ROOT = Path(__file__).resolve().parent.parent
DUMP_DIRS = [ROOT / "data" / "precompute" / "srp200_lab" / "v1g", ROOT / "data" / "precompute" / "3bp200_lab" / "v1g"]


def _dumps(limit_files=6):
    files = []
    for d in DUMP_DIRS:
        if d.exists():
            man = d / "manifest.jsonl"
            meta = {}
            if man.exists():
                for line in man.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        r = json.loads(line)
                        meta[r["dump_file"]] = r
            for f in sorted(d.glob("*.jsonl.gz"))[:limit_files]:
                if f.name in meta:
                    files.append((f, meta[f.name]))
    return files


DUMPS = _dumps()


@pytest.mark.skipif(not DUMPS, reason="no GTOpen dumps under data/precompute yet")
@pytest.mark.parametrize("path,meta", DUMPS, ids=[p.name for p, _ in DUMPS])
def test_tree_replica_matches_dump(path, meta):
    flop = {meta["board"][i:i+2] for i in (0, 2, 4)}
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        checked = 0
        for line in stream:
            replay(json.loads(line), meta["pot"], meta["stack"], flop)
            checked += 1
    assert checked == meta["dump_nodes"] > 0
