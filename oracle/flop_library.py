"""Solved flops from oracle/precompute.py, for the bot to play from.

    library = FlopLibrary("data/precompute")            # <pot type>/<menu>/<board>.jsonl.gz plus manifest.jsonl
    solve = library.find(board, ("raise:250", "call"), hole, seat)      # None if this spot was not solved

Boards are stored once per suit pattern, so a dealt flop is matched by renaming its suits. That is exact because the
preflop ranges treat all suits alike. Only the flop decisions are read; later streets are solved live.
"""
from __future__ import annotations

import gzip
import json
from functools import lru_cache
from itertools import permutations
from pathlib import Path

import numpy as np

from engine.cards import SUITS, card_id, combo_index, parse_cards
from engine.menus import engine_amount

from .pfs_client import NodeView, SolverError

LINES = {("raise:250", "call"): "srp200_lab", ("raise:250", "raise:875", "call"): "3bp200_lab",
         ("raise:250", "raise:875", "raise:1925", "call"): "4bp200_lab", ("call", "check"): "limp200_lab",
         ("call", "raise:350", "call"): "limpraise200_lab"}


class FlopLibrary:
    def __init__(self, root: Path | str):
        self.root, self._read = Path(root), None
        self.files: dict[tuple[str, frozenset[str]], tuple[Path, float]] = {}
        self._refresh()

    def _refresh(self) -> None:
        """Pick up flops that a running precompute has added."""
        manifests = sorted(self.root.glob("*/*/manifest.jsonl"))             # a later menu name wins
        state = [(m, m.stat().st_size) for m in manifests]
        if state == self._read:
            return
        self._read = state
        for manifest in manifests:
            pot_type = manifest.parent.parent.name
            text = manifest.read_text(encoding="utf-8")
            for line in text[:text.rfind("\n") + 1].splitlines():            # the last line may be half written
                row = json.loads(line) if line.strip() else None
                if row and row.get("state") == "done":
                    path = manifest.parent / row["dump_file"]
                    if path.exists():
                        self.files[pot_type, frozenset(parse_cards(row["board"]))] = path, row["exploitability_pct_pot"]

    def __len__(self) -> int:
        return len(self.files)

    def find(self, board: tuple[str, ...], preflop: tuple[str, ...], hole: tuple[str, str], seat: int) -> "LibrarySolve | None":
        pot_type = LINES.get(tuple(preflop))
        if pot_type is None:
            return None
        self._refresh()
        for suits in permutations(SUITS):
            to = dict(zip(SUITS, suits))                                     # dealt suit -> stored suit
            hit = self.files.get((pot_type, frozenset(c[0] + to[c[1]] for c in board)))
            if hit:
                solve = LibrarySolve(_load(hit[0]), {v: k for k, v in to.items()}, "".join(board), hit[1])
                return solve if solve.holds(hole, seat) else None
        return None


class LibrarySolve:
    """The same node(history) as oracle.pfs_client.Solve, for flop actions only."""
    status, solve_ms = "library", 0

    def __init__(self, nodes: dict, suits: dict[str, str], board: str, exploitability_pct: float):
        self.nodes, self.suits, self.board, self.exploitability_pct = nodes, suits, board, exploitability_pct

    def _combo(self, text: str) -> int:
        a, b = (card_id(c[0] + self.suits[c[1]]) for c in (text[:2], text[2:]))
        return combo_index(a, b)

    def holds(self, hole: tuple[str, str], seat: int) -> bool:
        root = self.nodes[()]
        want = combo_index(card_id(hole[0]), card_id(hole[1]))
        return any(self._combo(h["combo"]) == want for h in root["hands" if root["player"] == seat else "opp_hands"])

    def node(self, history=()) -> NodeView:
        path: tuple[int, ...] = ()
        for tok in history:
            rec = self.nodes.get(path)
            acts = _tokens(rec) if rec else []
            if tok not in acts:
                raise SolverError("E_NOT_IN_TREE", f"{tok} is not one of {', '.join(acts)}")
            path = (*path, acts.index(tok))
        rec = self.nodes.get(path)
        if rec is None:
            raise SolverError("E_NOT_IN_TREE", "the library has no decision after this line")
        me = rec["player"]
        rows = {me: rec["hands"], 1 - me: rec["opp_hands"]}
        seats = [{"combos": [self._combo(h["combo"]) for h in rows[p]], "reach": [h["reach"] for h in rows[p]],
                  "matchups": [h["reach"] * h["valid"] for h in rows[p]],
                  "live": [h["valid"] if h["ev"] is not None else 0 for h in rows[p]], "equity": [h["eq"] or 0 for h in rows[p]],
                  "ev": [h["ev"] or 0 for h in rows[p]]} for p in (0, 1)]
        n = len(rec["actions"])
        strategy = np.array([h["strategy"] or [1 / n] * n for h in rows[me]]).T
        ev = np.array([[x or 0 for x in (h["evs"] or [0] * n)] for h in rows[me]]).T
        return NodeView({"kind": "action", "board": self.board, "pot": round(rec["pot"]), "player": me, "actions": _tokens(rec),
                         "seats": seats, "strategy": strategy, "action_ev": ev})                 # GTOpen counts from here on, so fold is already 0

    def release(self) -> None:
        pass


def _tokens(rec: dict) -> list[str]:
    return [a["kind"] if a["kind"] in ("fold", "check", "call") else f"{a['kind']}:{engine_amount(a['amount'])}" for a in rec["actions"]]


@lru_cache(maxsize=4)
def _load(path: Path) -> dict[tuple[int, ...], dict]:
    nodes = {}
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            if '"card"' not in line.partition('"street"')[0]:                # no card dealt yet: still the flop
                rec = json.loads(line)
                nodes[tuple(step["index"] for step in rec["path"])] = rec
    return nodes
