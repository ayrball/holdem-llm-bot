"""Stand-in street solver: full betting on this street, then a fixed value for each hand instead of more betting.

Used for flops without a real solution (oracle/flop_library.py), and for any street if the Rust worker fails.
It solves that simplified game properly (CFR+ on both whole ranges), so pot odds, bluffing and the reaction to odd bet
sizes are sound for one street. After a flop, a hand is worth its equity plus what later betting adds, as learned from solved
flops (oracle/later_streets.py). On the turn, or with later=False, both players just check to showdown.
eval/standin.py measures how good this is; its EVs are rougher than its choices.

A CheckdownSolve offers the same node(history) as oracle.pfs_client.Solve, so callers need not know which one they hold.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np

from engine.cards import card_id, parse_cards
from engine.evaluator import COMBOS, compatible, equity_matrix
from engine.util import round_half_away

from .later_streets import describe_hands, describe_pot, learned
from .pfs_client import NodeView, SolverError, Spot, prepare_range

BETS, RAISE, MAX_RAISES = (0.33, 0.75), 2.5, 2
FORCE_ALLIN = 0.15      # as in postflop-solver: a bet leaving less than 15% of the new pot behind is all-in
MIN_BET = 100


@dataclass
class _Node:
    history: tuple[str, ...]
    bets: tuple[int, int]
    player: int | None = None           # None at the end of the street
    folded: int | None = None
    actions: list[str] = field(default_factory=list)
    children: list["_Node"] = field(default_factory=list)
    regret: np.ndarray | None = None
    total: np.ndarray | None = None

    def current(self) -> np.ndarray:
        s = self.regret.sum(0)
        return np.where(s > 0, self.regret / np.where(s > 0, s, 1), 1 / len(self.actions)).astype(np.float32)

    def average(self) -> np.ndarray:
        s = self.total.sum(0)
        return np.where(s > 0, self.total / np.where(s > 0, s, 1), 1 / len(self.actions)).astype(np.float32)


def _menu(pot: int, stack: int, bets: tuple[int, int], me: int, raises: int) -> list[str]:
    faced, pot_called = bets[1 - me], pot + 2 * bets[1 - me]
    if faced > bets[me]:
        out, tos = ["fold", "call"], [round_half_away(faced * RAISE)] if raises < MAX_RAISES else []
    else:
        out, tos = ["check"], [max(MIN_BET, round_half_away(pot * b)) for b in BETS]
    if faced >= stack:
        return out
    for to in sorted(set(tos)):
        allin = to + round_half_away(FORCE_ALLIN * (pot_called + 2 * (to - faced))) >= stack
        tok = f"allin:{stack}" if allin else f"{'raise' if faced else 'bet'}:{to}"
        if tok not in out:
            out.append(tok)
    return out


def _amount(tok: str) -> int | None:
    return int(tok.partition(":")[2]) if ":" in tok else None


def find_action(actions: list[str] | tuple[str, ...], tok: str) -> int | None:
    """Bets and raises match by amount: one side may call all-in what the other calls a bet."""
    amt = _amount(tok)
    for i, a in enumerate(actions):
        if a == tok or (amt is not None and _amount(a) == amt):
            return i
    return None


class CheckdownSolve:
    def __init__(self, spot: Spot, iterations: int = 300, target_pct: float = 0.5, later: "bool | np.ndarray" = True):
        """`later`: use the learned value of later streets (flops only); an array stands for other learned numbers."""
        t0 = time.perf_counter()
        self.pot, self.stack, self.board = int(spot.pot), int(spot.stack), spot.board
        board = [card_id(c) for c in parse_cards(spot.board)]
        ranges = [prepare_range(r, spot.board) for r in (spot.oop_range, spot.ip_range)]
        if any(isinstance(r, str) for r in ranges):
            raise SolverError("E_BAD_REQUEST", "ranges must be weight vectors here")
        self.idx = [np.flatnonzero(r > 0) for r in ranges]
        self.w = [r[i].astype(np.float32) for r, i in zip(ranges, self.idx)]
        cards = [COMBOS[i] for i in self.idx]
        if not all(len(i) for i in self.idx):
            raise SolverError("E_BAD_SPOT", "a range is empty")
        ok = compatible(*cards)
        self.mass = float(self.w[0] @ ok @ self.w[1])
        if self.mass <= 0:
            raise SolverError("E_BAD_SPOT", "the ranges share every card")
        eq = _equity(tuple(board))[np.ix_(*self.idx)]
        self.ok, self.eq = (ok, ok.T), (eq, ok.T - eq.T)     # [p]: rows are p's combos, columns the opponent's
        self.nodes: dict[tuple[str, ...], _Node] = {}
        theta = learned(self.stack / self.pot) if later is True else later
        # On solved flops the big blind loses almost nothing by never betting first, and this solver picks the wrong hands for it.
        self.lead = len(board) != 3 or theta is None or theta is False
        self.root = self._build((), (0, 0), 0, 0, tuple(spot.forced_line))
        self.ends = [n for n in self.nodes.values() if n.player is None]
        self.later: dict[int, np.ndarray] = {}               # index in ends -> what the button gains, by kinds of hand
        if not self.lead:
            self.kinds = [describe_hands(spot.board)[i] for i in self.idx]
            self.later = {j: (theta @ describe_pot((self.stack - n.bets[0]) / (self.pot + sum(n.bets)))).astype(np.float32)
                          for j, n in enumerate(self.ends) if n.folded is None and n.bets[0] < self.stack}
        self.iterations = 0
        for t in range(1, iterations + 1):
            for p in (0, 1):
                self._walk(self.root, p, self.w[p], self._end_values(p, _Node.current), t)
            self.iterations = t
            if t % 50 == 0 and self._gap() <= target_pct:
                break
        self.exploitability_pct = self._gap()
        self.status = "converged" if self.exploitability_pct <= target_pct else "max_iterations"
        self.solve_ms = round((time.perf_counter() - t0) * 1000)

    # ---------------------------------------------------------------- tree
    def _build(self, hist, bets, me, raises, forced) -> _Node:
        n = self.nodes[hist] = _Node(hist, bets, me)
        n.actions = _menu(self.pot, self.stack, bets, me, raises) if hist or self.lead else ["check"]
        if len(hist) < len(forced):
            tok = forced[len(hist)]
            i = find_action(n.actions, tok)
            if i is None and (_amount(tok) is None or not bets[1 - me] < _amount(tok) <= self.stack or bets[1 - me] >= self.stack):
                raise SolverError("E_BAD_LINE", f"{tok} is not playable")
            n.actions = [tok if i is None else n.actions[i]]
        for a in n.actions:
            h, amt = (*hist, a), _amount(a)
            if amt is not None:
                new = (amt, bets[1]) if me == 0 else (bets[0], amt)
                n.children.append(self._build(h, new, 1 - me, raises + (bets[1 - me] > 0), forced))
            elif a == "check" and me == 0:
                n.children.append(self._build(h, bets, 1, raises, forced))
            else:
                end = (max(bets),) * 2 if a == "call" else bets
                self.nodes[h] = _Node(h, end, folded=me if a == "fold" else None)
                n.children.append(self.nodes[h])
        k = len(self.idx[me])
        n.regret, n.total = np.zeros((len(n.actions), k), np.float32), np.zeros((len(n.actions), k), np.float32)
        return n

    # ---------------------------------------------------------------- CFR+
    def _reaches(self, p: int, strategy) -> dict[tuple[str, ...], np.ndarray]:
        """Player p's reach at every node."""
        out = {(): self.w[p]}
        for h, n in self.nodes.items():              # parents come before children
            if n.player is None:
                continue
            s = strategy(n) if n.player == p else None
            for i, c in enumerate(n.children):
                out[c.history] = out[h] * s[i] if s is not None else out[h]
        return out

    def _end_values(self, p: int, strategy) -> dict[tuple[str, ...], np.ndarray]:
        """Chips won from the start of the street at each end, times the opponent's reach, for each combo of p."""
        r = self._reaches(1 - p, strategy)
        mat = np.stack([r[n.history] for n in self.ends], axis=1)
        live, share = self.ok[p] @ mat, self.eq[p] @ mat
        if self.later:
            theirs = self.kinds[1 - p].T @ mat
            for j, gain in self.later.items():
                share[:, j] += self.kinds[1] @ (gain @ theirs[:, j]) if p == 1 else -self.kinds[0] @ (gain.T @ theirs[:, j])
        out = {}
        for j, n in enumerate(self.ends):
            total = self.pot + sum(n.bets)
            won = share[:, j] if n.folded is None else live[:, j] * (n.folded != p)
            out[n.history] = total * won - n.bets[p] * live[:, j]
        return out

    def _walk(self, n: _Node, p: int, mine: np.ndarray, ends: dict, t: int) -> np.ndarray:
        if n.player is None:
            return ends[n.history]
        if n.player != p:
            return sum(self._walk(c, p, mine, ends, t) for c in n.children)
        s = n.current()
        v = np.stack([self._walk(c, p, mine * s[i], ends, t) for i, c in enumerate(n.children)])
        ev = (s * v).sum(0)
        n.regret = np.maximum(n.regret + v - ev, 0)
        n.total += t * mine * s
        return ev

    def _value(self, n: _Node, p: int, ends: dict, best: bool) -> np.ndarray:
        if n.player is None:
            return ends[n.history]
        v = [self._value(c, p, ends, best) for c in n.children]
        if n.player != p:
            return sum(v)
        return np.max(v, axis=0) if best else (n.average() * np.stack(v)).sum(0)

    def _gap(self) -> float:
        """Average gain of a perfect counter-strategy, in percent of the pot."""
        best = sum(float(self.w[p] @ self._value(self.root, p, self._end_values(p, _Node.average), True)) for p in (0, 1))
        return 100 * (best / self.mass - self.pot) / 2 / self.pot

    # ---------------------------------------------------------------- queries
    def node(self, history: tuple[str, ...] | list[str] = ()) -> NodeView:
        n = self.root
        for tok in history:
            i = find_action(n.actions, tok) if n.player is not None else None
            if i is None:
                raise SolverError("E_NOT_IN_TREE", f"{tok} is not one of {', '.join(n.actions)}")
            n = n.children[i]
        reach = [self._reaches(p, _Node.average)[n.history] for p in (0, 1)]
        d = {"kind": "action" if n.player is not None else "terminal", "board": self.board, "pot": self.pot + sum(n.bets), "seats": []}
        for p in (0, 1):
            live = self.ok[p] @ reach[1 - p]
            safe = np.where(live > 0, live, 1)
            ends = self._end_values(p, _Node.average)
            ev = np.where(live > 0, self._value(n, p, ends, False) / safe + n.bets[p], 0)
            d["seats"].append({"combos": self.idx[p].tolist(), "reach": reach[p], "matchups": reach[p] * live,
                               "equity": np.where(live > 0, self.eq[p] @ reach[1 - p] / safe, 0), "ev": ev})
            if n.player == p:
                d["action_ev"] = [np.where(live > 0, self._value(c, p, ends, False) / safe + n.bets[p], 0) for c in n.children]
                d.update(player=p, actions=n.actions, strategy=list(n.average()))
        return NodeView(d)

    def release(self) -> None:
        pass


@lru_cache(maxsize=2)
def _equity(board: tuple[int, ...]) -> np.ndarray:
    """All 1,326 x 1,326 matchups; kept because a street is often solved again after an odd bet size."""
    out = np.zeros((len(COMBOS), len(COMBOS)), dtype=np.float32)
    live = np.flatnonzero(~np.isin(COMBOS, board).any(1))
    out[np.ix_(live, live)] = equity_matrix(list(board), COMBOS[live], COMBOS[live])
    return out
