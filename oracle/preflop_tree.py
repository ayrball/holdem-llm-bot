"""Preflop strategy lookup from the GTOpen Preflop Lab dump (oracle/preflop/hu200bb_tree.json).

Maps an engine preflop history (tokens) onto a lab tree path, returns the acting hand's mixed strategy,
and returns the flop-root ranges (GTOpen range strings) for lines that reach the flop.
Lab units are big blinds; engine units are chips (1 bb = 100).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from engine.cards import RANKS

ROOT = Path(__file__).resolve().parent.parent
TREE_FILE = ROOT / "oracle" / "preflop" / "hu200bb_tree.json"
MEASURED_FILE = TREE_FILE.with_name("hu200bb_measured.json")      # eval/preflop_prices.py --save
LIMP_FILE = TREE_FILE.with_name("hu200bb_limp_tree.json")          # the game in which the button may limp
USED = 0.01        # below this share of the range an action is too rare for the solver to have learnt the replies to it


def class_index(c1: str, c2: str) -> int:
    """GTOpen 169-class index: pair r*13+r, suited hi*13+lo, offsuit lo*13+hi (ranks 2=0..A=12)."""
    r1, r2 = RANKS.index(c1[0]), RANKS.index(c2[0])
    hi, lo = max(r1, r2), min(r1, r2)
    if hi == lo:
        return hi * 13 + hi
    return hi * 13 + lo if c1[1] == c2[1] else lo * 13 + hi


@dataclass(frozen=True)
class PreflopNode:
    path: tuple[int, ...]
    actor_pos: str                 # "SB" or "BB"
    actions: tuple[dict, ...]      # label, kind (fold|call|raise|jam), to (bb), freq (range aggregate)

    def tokens(self) -> list[str]:
        out = []
        for a in self.actions:
            k = a["kind"]
            if k == "jam":
                out.append("allin")
            elif k == "raise":
                out.append(f"raise:{round(a['to'] * 100)}")
            else:
                out.append(k)
        return out


class PreflopTree:
    def __init__(self, path: Path = TREE_FILE):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        self.config = d["config"]
        self._nodes = {tuple(n["path"]): n for n in d["nodes"]}
        self._exports = {tuple(e["path"]): e for e in d["flop_exports"].values() if not e.get("error")}
        ev_file = Path(path).with_name(Path(path).name.replace("_tree", "_evs"))
        e = json.loads(ev_file.read_text(encoding="utf-8")) if ev_file.exists() else {}
        self._evs = {tuple(n["path"]): n["evs"] for n in e["nodes"]} if e.get("config") == self.config else {}
        real_file = Path(path).with_name(Path(path).name.replace("_tree", "_measured"))
        m = json.loads(real_file.read_text(encoding="utf-8")) if real_file.exists() else {}
        self._measured = {tuple(map(int, k.split(","))): v["hands"] for k, v in m["calls"].items()} if m.get("config") == self.config else {}

    def node(self, path: tuple[int, ...]) -> PreflopNode | None:
        n = self._nodes.get(tuple(path))
        if n is None:
            return None
        return PreflopNode(tuple(n["path"]), n["actor_pos"], tuple(n["actions"]))

    def path_for(self, tokens: list[str]) -> tuple[int, ...] | None:
        """Lab path for a preflop token history; None if the line leaves the lab tree (e.g. a limp or odd size)."""
        path: list[int] = []
        for tok in tokens:
            node = self.node(tuple(path))
            if node is None:
                return None
            kind, _, amt = tok.partition(":")
            idx = None
            for i, a in enumerate(node.actions):
                if kind == "fold" and a["kind"] == "fold":
                    idx = i
                elif kind == "call" and a["kind"] == "call":
                    idx = i
                elif kind == "allin" and a["kind"] == "jam":
                    idx = i
                elif kind == "raise" and a["kind"] == "raise" and round(a["to"] * 100) == int(amt):
                    idx = i
                elif kind == "raise" and a["kind"] == "jam" and round(a["to"] * 100) == int(amt):
                    idx = i
                if idx is not None:
                    break
            if idx is None:
                return None
            path.append(idx)
        return tuple(path)

    def strategy(self, path: tuple[int, ...], hole: tuple[str, str]) -> list[float] | None:
        """Mixed strategy of the hand `hole` at `path` (one probability per node action)."""
        n = self._nodes.get(tuple(path))
        if n is None or not n.get("strategy"):
            return None
        na = len(n["actions"])
        ci = class_index(*hole)
        strat = n["strategy"]
        probs = [strat[a * 169 + ci] for a in range(na)]
        s = sum(probs)
        return [p / s for p in probs] if s > 0 else None

    def evs(self, path: tuple[int, ...], ci: int) -> list[float | None] | None:
        """EV in bb of each action for hand class `ci`, folding = 0. None where the solver's own number is not reliable:
        actions it (almost) never takes, and every spot behind one, because nobody learnt to answer them."""
        path = tuple(path)
        if path not in self._evs or any(self._nodes[path[:k]]["actions"][a]["freq"] < USED for k, a in enumerate(path)):
            return None
        return [self._evs[path][a * 169 + ci] if act["kind"] == "fold" or act["freq"] >= USED else None
                for a, act in enumerate(self._nodes[path]["actions"])]

    def measured_call(self, path: tuple[int, ...], ci: int) -> tuple[float, float] | None:
        """(EV in chips with folding = 0, sampling error) of calling at `path`, averaged over really solved flops."""
        hit = self._measured.get(tuple(path), {}).get(str(ci))
        return tuple(hit) if hit else None

    def flop_export(self, path: tuple[int, ...]) -> dict | None:
        """{range_oop, range_ip, pot_bb, eff_stack_bb, ...} for a line that ends in a call to the flop."""
        return self._exports.get(tuple(path))
