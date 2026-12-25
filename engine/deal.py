"""Deterministic deals and decision draws.

Deck: hand_history_schema.md section 3.2, algorithm 'sha256-fy-v1' (SHA-256 stream, Fisher-Yates with
rejection sampling; independent of Python/NumPy versions).
Draw u: solverbot_mvp.md section 2.1 item 2 (a pure function of the deal key and the public history).
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass

from .cards import CANONICAL_DECK

DEAL_ALGO = "sha256-fy-v1"
RNG_ALGO = "u1-sha256"


class _Stream:
    def __init__(self, seed: int, index: int):
        if not 0 <= seed < 2**64 or not 0 <= index < 2**64:
            raise ValueError("seed and index must fit in u64")
        self._prefix = b"hh-deal-v1" + struct.pack(">QQ", seed, index)
        self._k = 0
        self._words: list[int] = []

    def next_u32(self) -> int:
        if not self._words:
            block = hashlib.sha256(self._prefix + struct.pack(">I", self._k)).digest()
            self._k += 1
            self._words = list(struct.unpack(">8I", block))
        return self._words.pop(0)


def deck_order(seed: int, index: int) -> list[str]:
    deck = list(CANONICAL_DECK)
    st = _Stream(seed, index)
    for i in range(51, 0, -1):
        n = i + 1
        lim = (2**32 // n) * n
        while True:
            x = st.next_u32()
            if x < lim:
                break
        j = x % n
        deck[i], deck[j] = deck[j], deck[i]
    return deck


@dataclass(frozen=True)
class Deal:
    """deck[0:2] seat 0 (big blind), deck[2:4] seat 1 (button), deck[4:7] flop, deck[7] turn, deck[8] river."""
    deal_key: str
    deck: tuple[str, ...]

    @property
    def hole(self) -> tuple[tuple[str, str], tuple[str, str]]:
        d = self.deck
        return (d[0], d[1]), (d[2], d[3])

    @property
    def flop(self) -> tuple[str, str, str]:
        return self.deck[4], self.deck[5], self.deck[6]

    @property
    def turn(self) -> str:
        return self.deck[7]

    @property
    def river(self) -> str:
        return self.deck[8]

    def board_for_street(self, street: int) -> list[str]:
        """Board cards dealt on entering street 1, 2 or 3."""
        return {1: list(self.flop), 2: [self.turn], 3: [self.river]}[street]

    def deck_sha256(self) -> str:
        return hashlib.sha256("".join(self.deck).encode()).hexdigest()


def make_deal(seed: int, index: int) -> Deal:
    return Deal(deal_key=f"{seed}:{index}", deck=tuple(deck_order(seed, index)))


def draw_u(deal_key: str, canon_prefix: str) -> float:
    """u in [0, 1): first 53 bits of SHA-256('u1|deal_key|canon_prefix')."""
    h = hashlib.sha256(f"u1|{deal_key}|{canon_prefix}".encode()).digest()
    return (int.from_bytes(h[:8], "big") >> 11) / 2**53


def template_variant(hand_id: str, seq: int, n: int = 3) -> int:
    h = hashlib.sha256(f"var|{hand_id}|{seq}".encode()).digest()
    return int.from_bytes(h[:8], "big") % n
