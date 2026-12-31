"""Fast hand strength and equity on NumPy arrays (combos in engine.cards.combo_index order).

A seven-card hand without a flush is a multiset of ranks, so it is looked up by the sum of one key per card (the keys
make every multiset's sum unique, checked when the table is built). A flush is looked up by its 13-bit rank mask.
Strengths are 1..7462, higher is better, equal strengths split the pot.
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import combinations, combinations_with_replacement

import numpy as np

from .cards import NUM_COMBOS, index_combo

_KEYS = np.array([0, 1, 5, 22, 98, 453, 2031, 8698, 22854, 83661, 262349, 636345, 1479181], dtype=np.int64)
THREADS = max(1, min(8, (os.cpu_count() or 2) // 2))
COMBOS = np.array([index_combo(i) for i in range(NUM_COMBOS)], dtype=np.int64)     # (1326, 2) card ids, low first


def _straight(ranks: set[int]) -> int:
    for high in range(12, 3, -1):
        if all(r in ranks for r in range(high - 4, high + 1)):
            return high
    return 3 if {12, 0, 1, 2, 3} <= ranks else -1


def _score(ranks: tuple[int, ...]) -> tuple:
    """Best five-card value of a flushless multiset of ranks."""
    groups = sorted(((ranks.count(r), r) for r in set(ranks)), reverse=True)
    singles = sorted(set(ranks), reverse=True)
    n, r = groups[0]
    if n == 4:
        return (7, r, max(x for x in singles if x != r))
    pairs = sorted((x for c, x in groups if c >= 2 and x != r), reverse=True)
    if n == 3 and pairs:
        return (6, r, pairs[0])
    st = _straight(set(ranks))
    if st >= 0:
        return (4, st)
    if n == 3:
        return (3, r, *[x for x in singles if x != r][:2])
    if n == 2 and pairs:
        return (2, r, pairs[0], max(x for x in singles if x not in (r, pairs[0])))
    if n == 2:
        return (1, r, *[x for x in singles if x != r][:3])
    return (0, *singles[:5])


@lru_cache(maxsize=1)
def _tables() -> tuple[np.ndarray, np.ndarray, list[int]]:
    plain = {sum(int(_KEYS[r]) for r in m): _score(m) for m in combinations_with_replacement(range(13), 7)
             if all(m.count(r) <= 4 for r in m)}
    assert len(plain) == 49_205, "rank keys collide"
    flush = {}
    for n in (5, 6, 7):
        for m in combinations(range(13), n):
            st = _straight(set(m))
            flush[sum(1 << r for r in m)] = (8, st) if st >= 0 else (5, *sorted(m, reverse=True)[:5])
    values = sorted(set(plain.values()) | set(flush.values()))
    strength = {v: i + 1 for i, v in enumerate(values)}
    by_key = np.zeros(7 * int(_KEYS[-1]) + 1, dtype=np.int16)      # covers clashing combos too; those are zeroed later
    for k, v in plain.items():
        by_key[k] = strength[v]
    by_mask = np.zeros(1 << 13, dtype=np.int16)
    for k, v in flush.items():
        by_mask[k] = strength[v]
    first = [next(i + 1 for i, v in enumerate(values) if v[0] == c) for c in range(9)]
    return by_key, by_mask, first


def strengths(boards: np.ndarray, combos: np.ndarray = COMBOS) -> np.ndarray:
    """Strength of every combo on every five-card board: (boards, combos); 0 where they share a card."""
    by_key, by_mask, _ = _tables()
    boards = np.asarray(boards, dtype=np.int64)
    out = by_key[_KEYS[boards // 4].sum(1)[:, None] + _KEYS[combos // 4].sum(1)[None]]
    for s in range(4):
        on_board = boards % 4 == s
        rows = np.flatnonzero(on_board.sum(1) >= 3)
        if not len(rows):
            continue
        hand = combos % 4 == s
        count = on_board[rows].sum(1)[:, None] + hand.sum(1)[None]
        mask = (on_board[rows] << (boards[rows] // 4)).sum(1)[:, None] | (hand << (combos // 4)).sum(1)[None]
        out[rows] = np.where(count >= 5, by_mask[mask], out[rows])
    clash = (boards[:, :, None, None] == combos[None, None]).any((1, 3))
    out[clash] = 0
    return out


def category(strength: int) -> int:
    """0 high card, 1 pair, 2 two pair, 3 trips, 4 straight, 5 flush, 6 full house, 7 quads, 8 straight flush."""
    return sum(strength >= f for f in _tables()[2]) - 1


def runouts(board: tuple[int, ...] | list[int]) -> np.ndarray:
    """Every way to complete the board to five cards."""
    rest = [c for c in range(52) if c not in board]
    return np.array([(*board, *x) for x in combinations(rest, 5 - len(board))], dtype=np.int64)


def compatible(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """1.0 where combo a[i] and combo b[j] share no card."""
    return (~(a[:, None, :, None] == b[None, :, None, :]).any((2, 3))).astype(np.float32)


def equity_matrix(board: list[int], a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Exact all-in share of the pot of combos a[i] against b[j] on this board (3 to 5 cards); 0 if they share a card."""
    full = runouts(board)
    sa, sb = strengths(full, a), strengths(full, b)
    sb = np.where(sb == 0, np.int16(32767), sb)     # a combo blocked by the runout (0) never scores and is never beaten

    def points(rows: range) -> np.ndarray:          # 2 for a win, 1 for a tie
        total = np.zeros((len(a), len(b)), dtype=np.int32)
        part, hit = np.zeros(total.shape, dtype=np.int8), np.zeros(total.shape, dtype=bool)
        for k, i in enumerate(rows, 1):
            for compare in (np.greater, np.greater_equal):
                compare(sa[i][:, None], sb[i][None], out=hit)
                np.add(part, hit.view(np.int8), out=part)
            if k % 60 == 0 or k == len(rows):       # before int8 can overflow
                total += part
                part[:] = 0
        return total

    workers = min(THREADS, len(full))
    with ThreadPoolExecutor(workers) as pool:       # NumPy releases the GIL here
        total = sum(pool.map(points, [range(k, len(full), workers) for k in range(workers)]))
    n = {3: 990, 4: 44, 5: 1}[len(board)]           # runouts left once both hands are known
    return total.astype(np.float32) / (2 * n) * compatible(a, b)


def equity_vs_range(hole: tuple[int, int], board: list[int], weights: np.ndarray, samples: int = 600, seed: int = 0) -> float:
    """Share of the pot against a 1,326-weight range, by sampling runouts (every opposing combo is used on each one)."""
    rng = np.random.default_rng(seed)
    rest = np.array([c for c in range(52) if c not in board and c not in hole])
    need = 5 - len(board)
    draws = np.argsort(rng.random((samples if need else 1, len(rest))), axis=1)[:, :need]
    full = np.concatenate([np.tile(np.array(board, dtype=np.int64), (len(draws), 1)), rest[draws]], axis=1)
    mine = strengths(full, np.array([hole]))
    theirs = strengths(full)
    w = weights * ~np.isin(COMBOS, hole).any(1) * (theirs > 0)
    return float((w * ((mine > theirs) + 0.5 * (mine == theirs))).sum() / w.sum()) if w.sum() > 0 else 0.5
