"""Scripted opponents (solverbot_mvp.md 11.2). Deterministic: every draw is a hash of the deal, the line and the bot's name.

    bot = make_bot("maniac");  token = bot.act(hand.snapshot(hand.actor)).token
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

from agent.preflop import class_of, class_percentile
from engine.cards import RANKS
from engine.evaluator import _straight
from engine.hand import Snapshot

NAMES = ("random_legal", "check_call", "always_fold", "calling_station", "maniac", "nit", "over_folder", "offmenu_prober")


@dataclass(frozen=True)
class Move:
    token: str
    source: str = "scripted"


def draw(snap: Snapshot, who: str) -> float:
    prefix = "/".join(h.token for h in snap.history)
    h = hashlib.sha256(f"u1|{snap.deal_key}|{prefix}|{who}".encode()).digest()
    return (int.from_bytes(h[:8], "big") >> 11) / 2**53


def made_hand(hole: tuple[str, str], board: tuple[str, ...]) -> bool:
    """A pair or better that uses at least one hole card."""
    ranks = [RANKS.index(c[0]) for c in (*hole, *board)]
    mine, table = set(ranks[:2]), set(ranks[2:])
    if ranks[0] == ranks[1] or mine & table or _straight(mine | table) > _straight(table):
        return True
    suits = [c[1] for c in (*hole, *board)]
    return any(suits.count(c[1]) >= 5 for c in hole)


class ScriptedBot:
    def __init__(self, name: str, limp: bool = False):
        if name not in NAMES:
            raise ValueError(f"unknown bot {name!r}; choose from {', '.join(NAMES)}")
        self.name, self.limp = name, limp

    def observe(self, snap: Snapshot) -> None:
        pass

    def act(self, snap: Snapshot) -> Move:
        legal, u = list(snap.legal), draw(snap, self.name)
        passive = "check" if "check" in legal else "call"
        aggs = [t for t in legal if ":" in t]
        sized = [t for t in aggs if not t.startswith("allin")]
        level = sum(1 for h in snap.history if h.street == 0 and ":" in h.token)
        fold = "fold" if "fold" in legal else passive
        jam = max(snap.bets) >= snap.stack_chips
        name = self.name

        if name == "random_legal":
            return Move(legal[int(u * len(legal))])
        if name == "always_fold":
            return Move(fold)
        opening = snap.street == 0 and snap.seat == 1 and level == 0
        if name == "offmenu_prober":
            return Move(self._odd_size(snap, sized) if u < 0.5 and snap.bounds.agg_min_to is not None
                        else (sized[0] if opening else passive))
        if opening:
            if name == "nit":
                return Move(sized[0] if class_percentile()[class_of(snap.hole_own)] < 0.15 else "fold")
            return Move("call" if self.limp else sized[0])
        if name == "check_call":
            return Move(passive)
        if name == "maniac":
            if u >= 0.6 or not aggs:
                return Move(passive)
            if snap.street == 0:
                return Move(sized[0] if sized and level < 3 else aggs[-1])
            fits = [t for t in sized if int(t.partition(":")[2]) <= snap.pot]
            if fits:
                return Move(fits[-1])
            return Move(aggs[-1] if aggs[-1].startswith("allin") else f"allin:{snap.bounds.agg_max_to}")
        if name == "nit" and snap.street == 0:
            p = class_percentile()[class_of(snap.hole_own)]
            if passive == "check":
                return Move("check")
            if jam:
                return Move("call" if p < 0.03 else "fold")
            keep, raise_ = {1: (0.15, 0.04), 2: (0.05, 0.02)}.get(level, (0.03, 0.01))
            if p >= keep:
                return Move("fold")
            if p < raise_ and aggs:
                return Move(sized[0] if sized and level < 3 else aggs[-1])
            return Move(passive)
        if snap.street == 0:                                    # calling_station, over_folder
            return Move(passive)
        made = made_hand(snap.hole_own, snap.board)
        if passive == "check":
            bets = made if name in ("nit", "over_folder") else u < 0.15
            return Move(sized[0] if bets and sized else "check")
        if name == "nit":
            return Move("call" if made else "fold")
        if name == "over_folder":
            return Move("call" if made or u >= 0.70 else "fold")
        return Move("call")                                     # calling_station

    def _odd_size(self, snap: Snapshot, sized: list[str]) -> str:
        lo, hi = snap.bounds.agg_min_to, snap.bounds.agg_max_to
        near = max(2, (5 * snap.pot + 500) // 1000)
        menu = [int(t.partition(":")[2]) for t in sized] + [hi]
        first = lo + int(draw(snap, self.name + "|size") * (hi - lo + 1))
        for k in range(hi - lo + 1):
            to = lo + (first - lo + k) % (hi - lo + 1)
            if all(abs(to - m) > near for m in menu):
                return f"{'raise' if snap.street == 0 or max(snap.bets) else 'bet'}:{to}"
        return f"allin:{hi}"


def make_bot(spec: str) -> ScriptedBot:
    """`maniac`, or `check_call+limp` for one that limps as the small blind."""
    name, _, opt = spec.partition("+")
    return ScriptedBot(name, limp=opt == "limp")
