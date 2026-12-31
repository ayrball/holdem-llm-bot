"""Preflop play and range tracking from the solved GTOpen tree (oracle/preflop/hu200bb_tree.json, 200bb).

Sizes the tree lacks are read as a blend of the two nearest tree sizes (pseudo-harmonic weights,
action_translation.md 8.1). Instead of picking one of the two at random, the bot plays the blended strategy: the same
play on average, and its own range stays consistent with it. After a limp the hand is followed in a second tree in which
the button may limp (hu200bb_limp_tree.json); the bot itself never limps.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from engine.cards import NUM_COMBOS, card_id, card_str, combo_index, index_combo
from oracle.preflop_tree import LIMP_FILE, PreflopTree, class_index

STACK = 20_000
CLASS = np.array([class_index(*map(card_str, index_combo(i))) for i in range(NUM_COMBOS)])
RANK_FILE = Path(__file__).resolve().parent / "class_rank.json"
MIN_MASS = 0.01                                  # an action the tree takes with under 1% of a range says nothing about it
CLEAR = 5                                        # chips; flop solutions are off by about half of this
LIMP_SOLVED = 0.5                                # share of a limper's range read from the solution, see _limp_range


def harmonic(a: float, b: float, x: float) -> float:
    """Weight of the smaller size `a` for a bet of `x` with a <= x <= b, all in pots."""
    return (b - x) * (1 + a) / ((b - a) * (1 + x))


@lru_cache(maxsize=1)
def class_percentile() -> np.ndarray:
    """Per 169-class: share of classes that are stronger against a random hand (0 = aces)."""
    order = json.loads(RANK_FILE.read_text(encoding="utf-8"))["order"]
    out = np.empty(169)
    out[order] = np.arange(169) / 169
    return out


@lru_cache(maxsize=1)
def lab_tree() -> PreflopTree:
    return PreflopTree()


@lru_cache(maxsize=1)
def limp_tree() -> PreflopTree:
    return PreflopTree(LIMP_FILE)


class Preflop:
    """Follows one hand's preflop betting. `reach[seat]` are the 1,326-combo ranges so far."""

    def __init__(self, tree: PreflopTree | None = None):
        self.tree = tree or lab_tree()
        self.reach = [np.ones(NUM_COMBOS), np.ones(NUM_COMBOS)]
        self.nodes: list[tuple[tuple[int, ...], float]] = [((), 1.0)]   # tree nodes this spot is read as, with weights
        self.bets = [100, 50]                                           # seat 0 = big blind
        self.limped = False
        self.played: list[int | None] = []                              # the real raise sizes so far; None for a call

    # ---------------------------------------------------------------- strategy
    def _table(self, path) -> tuple[list[str], np.ndarray] | None:
        n = self.tree.node(path)
        if n is None:
            return None
        toks = [f"allin:{STACK}" if t == "allin" else t for t in n.tokens()]
        s = np.array(self.tree._nodes[path]["strategy"], dtype=float).reshape(len(toks), 169)
        total = s.sum(0)
        return toks, np.where(total > 0, s / np.where(total > 0, total, 1), 1 / len(toks))

    def strategy(self, seat: int) -> tuple[list[str], np.ndarray] | None:
        """(tokens, probabilities [action][169 classes]) for the seat to act; None beyond the solved tree."""
        tables = [(self._table(p), w) for p, w in self.nodes]
        tables = [(t, w) for t, w in tables if t is not None]
        if not tables:
            return None
        blend: dict[str, np.ndarray] = {}
        for (toks, s), w in tables:
            for tok, row in zip(toks, s):
                blend[tok] = blend.get(tok, 0) + w * row
        toks = sorted(blend, key=lambda t: ("fold", "check", "call").index(t) if ":" not in t else 2 + _to(t))
        probs = np.stack([blend[t] for t in toks])
        return toks, probs / probs.sum(0)

    def play(self, seat: int, ci: int) -> tuple[list[str], list[float]] | None:
        """(tokens, how often to take each) for one hand: the tree's strategy, except that measured values settle call or fold.
        The ranges keep following the tree, because the solved flops were solved with its ranges."""
        s = self.strategy(seat)
        if s is None:
            return None
        toks, freqs = s[0], [float(p) for p in s[1][:, ci]]
        better = self.call_or_fold(ci) if "fold" in toks and "call" in toks else None
        if better:
            i, j = toks.index(better), toks.index("fold" if better == "call" else "call")
            freqs[i], freqs[j] = freqs[i] + freqs[j], 0.0
        return toks, freqs

    def values(self, ci: int, close) -> tuple[dict[str, float | None], bool, tuple[float, float] | None] | None:
        """({token: EV in chips, folding = 0}, whether the raises so far had exactly the tree's sizes, the measured EV of a
        call and its error if solved flops gave one) for hand class `ci`.

        Read from the one tree line nearest to the real one; None if `close(size, size)` rejects a raise on it."""
        if not self.nodes:
            return None
        path = max(self.nodes, key=lambda n: n[1])[0]
        exact = True
        for k, amt in enumerate(self.played):
            tok = self.tree.node(path[:k]).tokens()[path[k]]
            to = STACK if tok == "allin" else _to(tok)
            if to != amt:
                if to is None or amt is None or not close(to, amt):
                    return None
                exact = False
        evs = self.tree.evs(path, ci)
        if evs is None:
            return None
        toks = [f"allin:{STACK}" if t == "allin" else t for t in self.tree.node(path).tokens()]
        return {t: None if e is None else 100 * e for t, e in zip(toks, evs)}, exact, self.tree.measured_call(path, ci)

    def call_or_fold(self, ci: int) -> str | None:
        """Which of the two solved flops say is better with this hand, by more than CLEAR and the measuring error; else None.
        A larger raise than the measured one only makes calling worse and a smaller one better, so each answer holds on one side."""
        if not self.nodes or any(a is None for a in self.played):
            return None
        path = max(self.nodes, key=lambda n: n[1])[0]
        real = self.tree.measured_call(path, ci)
        if real is None:
            return None
        tos = [100, *(_to(self.tree.node(path[:k]).tokens()[a]) or STACK for k, a in enumerate(path))]
        size, price = max(self.bets), abs(self.bets[0] - self.bets[1])
        if real[0] + real[1] < -CLEAR and size >= tos[-1] and price >= tos[-1] - tos[-2]:
            return "fold"
        return "call" if real[0] - real[1] > CLEAR and size <= tos[-1] and price <= tos[-1] - tos[-2] else None

    @staticmethod
    def _limp_range() -> np.ndarray:
        """Hands the button limps with. How many hands a solved button limps depends a lot on how play after the flop is
        priced, and people limp for other reasons. So half the range is the solution's and half is what the solution
        without limps folds, plus half as often what it opens."""
        toks, s = Preflop()._table(())
        solved_toks, solved = Preflop(limp_tree())._table(())
        weak, limps = s[toks.index("fold")] + 0.5 * s[toks.index("raise:250")], solved[solved_toks.index("call")]
        combos = np.bincount(CLASS, minlength=169)
        mix = LIMP_SOLVED * limps / (combos @ limps) + (1 - LIMP_SOLVED) * weak / (combos @ weak)
        return mix / mix.max()

    # ---------------------------------------------------------------- tracking
    def apply(self, seat: int, token: str) -> None:
        kind, amt = token.partition(":")[0], _to(token)
        if kind == "fold":
            return
        if seat == 1 and kind == "call" and max(self.bets) == 100:
            self._narrow(seat, self._limp_range())
            self.limped, self.tree = True, limp_tree()
            self.nodes = [((self._table(())[0].index("call"),), 1.0)]
        elif self.nodes:
            factor, after = np.zeros(169), []
            for path, w in self.nodes:
                table = self._table(path)
                if table is None:
                    continue
                for i, part in self._read(table[0], amt).items():
                    factor += w * part * table[1][i]
                    # a raise is answered as a raise, even when its size is read as partly a call
                    j = i if amt is None or ":" in table[0][i] else self._next_up(table[0])
                    if j is not None:
                        after.append(((*path, j), w * part))
            self._narrow(seat, factor)
            merged: dict[tuple[int, ...], float] = {}
            for path, w in after:
                merged[path] = merged.get(path, 0) + w
            total = sum(merged.values())
            self.nodes = [(p, w / total) for p, w in merged.items()] if total > 0 else []
        self.bets[seat] = amt if amt is not None else max(self.bets)
        self.played.append(amt)

    def _read(self, toks: list[str], amt: int | None) -> dict[int, float]:
        """Which tree actions a real action counts as, with weights summing to 1."""
        passive = next((i for i, t in enumerate(toks) if t in ("check", "call")), None)
        if amt is None:
            return {} if passive is None else {passive: 1.0}
        tos = {i: _to(t) for i, t in enumerate(toks) if ":" in t}
        for i, to in tos.items():
            if to == amt:
                return {i: 1.0}
        faced = max(self.bets)
        x = lambda to: (to - faced) / (2 * faced)                       # increment over the pot after calling
        below = [i for i, to in tos.items() if to < amt]
        above = [i for i, to in tos.items() if to > amt]
        lo = max(below, key=tos.get) if below else passive
        hi = min(above, key=tos.get) if above else None
        if lo is None or hi is None:
            return {i: 1.0 for i in (lo, hi) if i is not None}
        f = harmonic(x(tos[lo]) if lo in tos else 0.0, x(tos[hi]), x(amt))
        return {lo: f, hi: 1 - f}

    @staticmethod
    def _next_up(toks: list[str]) -> int | None:
        raises = [i for i, t in enumerate(toks) if ":" in t]
        return min(raises, key=lambda i: _to(toks[i])) if raises else None

    def _narrow(self, seat: int, by_class: np.ndarray) -> None:
        new = self.reach[seat] * by_class[CLASS]
        if new.sum() >= MIN_MASS * self.reach[seat].sum():
            self.reach[seat] = new


def _to(token: str) -> int | None:
    return int(token.partition(":")[2]) if ":" in token else None


def class_of(hole: tuple[str, str]) -> int:
    return int(CLASS[combo_index(card_id(hole[0]), card_id(hole[1]))])
