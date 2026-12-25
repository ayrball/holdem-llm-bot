"""The Python tree replica must reproduce every action list in the GTOpen GPU dumps.

Replays each dumped node's path from the flop root with engine.menus.TreeState and compares the
legal action kinds and amounts with what the solver reported. Skips if no dumps exist yet.
"""
import gzip
import json
from pathlib import Path

import pytest

from engine.menus import V1G, TreeState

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
    rows = [json.loads(l) for l in gzip.open(path, "rt", encoding="utf-8")]
    checked = 0
    for row in rows:
        st = TreeState.root(meta["pot"], meta["stack"])
        for step in row["path"]:
            if step["type"] == "card":
                assert st.terminal == "street_end", (row["path"], st)
                st = st.next_street()
                continue
            acts = st.legal(V1G)
            st = st.apply(acts[step["index"]])
        assert st.terminal is None
        assert st.to_act == row["player"]
        assert abs(st.pot - row["pot"]) < 1e-6 and all(abs(a - b) < 1e-6 for a, b in zip(st.put, row["put"]))
        mine = [(a.kind, a.to) for a in st.legal(V1G)]
        theirs = [(a["kind"], a["amount"]) for a in row["actions"]]
        assert len(mine) == len(theirs), (row["path"], mine, theirs)
        for (k1, t1), (k2, t2) in zip(mine, theirs):
            assert k1 == k2, (row["path"], mine, theirs)
            if k1 not in ("fold", "check"):
                assert abs(t1 - t2) < 1e-6, (row["path"], mine, theirs)
        checked += 1
    assert checked == len(rows) > 0
