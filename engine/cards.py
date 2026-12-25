"""Card ids and 1,326-combo indexing shared with the solvers.

Card id = 4 * rank + suit, rank 2=0 ... A=12, suit c=0 d=1 h=2 s=3 (postflop-solver src/card.rs).
combo_index(lo, hi) = lo * (101 - lo) // 2 + hi - 1 for card ids lo < hi: 2d2c = 0, ..., AsAh = 1325.
"""
from __future__ import annotations

RANKS = "23456789TJQKA"
SUITS = "cdhs"
CANONICAL_DECK = [r + s for r in RANKS for s in SUITS]  # 2c 2d 2h 2s 3c ... As
NUM_COMBOS = 1326


def card_id(card: str) -> int:
    if len(card) != 2 or card[0] not in RANKS or card[1] not in SUITS:
        raise ValueError(f"bad card {card!r}")
    return 4 * RANKS.index(card[0]) + SUITS.index(card[1])


def card_str(cid: int) -> str:
    if not 0 <= cid < 52:
        raise ValueError(f"bad card id {cid}")
    return RANKS[cid // 4] + SUITS[cid % 4]


def combo_index(a: int, b: int) -> int:
    """Index of the unordered pair of card ids (a, b) in the 1,326-vector."""
    if a == b:
        raise ValueError("a combo needs two distinct cards")
    lo, hi = (a, b) if a < b else (b, a)
    return lo * (101 - lo) // 2 + hi - 1


def index_combo(idx: int) -> tuple[int, int]:
    """Inverse of combo_index: (lo, hi) card ids."""
    if not 0 <= idx < NUM_COMBOS:
        raise ValueError(f"bad combo index {idx}")
    for lo in range(51):
        start = lo * (101 - lo) // 2 + lo  # index of (lo, lo + 1)
        end = start + (51 - lo)
        if idx < end:
            return lo, idx - lo * (101 - lo) // 2 + 1
    raise AssertionError("unreachable")


def combo_str(idx: int) -> str:
    """Solver order string: high card first, e.g. 'AsAh', '2d2c'."""
    lo, hi = index_combo(idx)
    return card_str(hi) + card_str(lo)


def parse_cards(s: str) -> list[str]:
    s = "".join(s.split())
    if len(s) % 2:
        raise ValueError(f"odd-length card string {s!r}")
    cards = [s[i:i + 2] for i in range(0, len(s), 2)]
    for c in cards:
        card_id(c)
    if len(set(cards)) != len(cards):
        raise ValueError(f"duplicate card in {s!r}")
    return cards
