"""Preflop strategy lookup from the GTOpen Preflop Lab dump (oracle/preflop/hu200bb_tree.json).

Maps an engine preflop history (tokens) onto a lab tree path, returns the acting hand's mixed strategy,
and returns the flop-root ranges (GTOpen range strings) for lines that reach the flop.
Lab units are big blinds; engine units are chips (1 bb = 100).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from engine.actions import IllegalAction, parse_action
from engine.cards import RANKS
from engine.menus import engine_amount

ROOT = Path(__file__).resolve().parent.parent
TREE_FILE = ROOT / "oracle" / "preflop" / "hu200bb_tree.json"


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
            if k in ("jam", "raise"):
                kind = "allin" if k == "jam" else k
                out.append(f"{kind}:{engine_amount(a['to'] * 100)}")
            else:
                out.append(k)
        return out


class PreflopTree:
    def __init__(self, path: Path = TREE_FILE):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        self.config = d["config"]
        self._nodes = {tuple(n["path"]): n for n in d["nodes"]}
        self._exports = {tuple(e["path"]): e for e in d["flop_exports"].values() if not e.get("error") and e["eff_stack_bb"] > 0}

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
            try:
                parse_action(tok)
            except IllegalAction:
                return None
            choices = node.tokens()
            if tok not in choices:
                return None
            path.append(choices.index(tok))
        return tuple(path)

    def strategy_for(self, tokens: list[str], hole: tuple[str, str],
                     legal: list[str] | tuple[str, ...]) -> dict[str, float | None] | None:
        """Map engine tokens to probabilities. None marks an unsupported action or missing strategy."""
        path = self.path_for(tokens)
        if path is None:
            return None
        node = self.node(path)
        probs = self.strategy(path, hole)
        if node is None or probs is None:
            return None
        by_token = dict(zip(node.tokens(), probs, strict=True))
        return {token: by_token.get(token) for token in legal}

    def strategy(self, path: tuple[int, ...], hole: tuple[str, str]) -> list[float] | None:
        """Mixed strategy of the hand `hole` at `path` (solver order only, use strategy_for for engine actions)."""
        n = self._nodes.get(tuple(path))
        if n is None or not n.get("strategy"):
            return None
        na = len(n["actions"])
        ci = class_index(*hole)
        strat = n["strategy"]
        probs = [strat[a * 169 + ci] for a in range(na)]
        s = sum(probs)
        return [p / s for p in probs] if s > 0 else None

    def flop_export(self, path: tuple[int, ...]) -> dict | None:
        """{range_oop, range_ip, pot_bb, eff_stack_bb, ...} for a line that ends in a call to the flop."""
        return self._exports.get(tuple(path))
