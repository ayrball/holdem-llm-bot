"""What betting on the turn and river is worth to each hand, learned from solved flops (eval/fit_later_streets.py).

When the flop betting ends, the flop stand-in gives each hand its equity share of the pot. Here is the correction for what
later betting adds or takes away: in pots, for button hand h against big-blind hand o,

    button gains   describe_hands[h] @ (theta @ describe_pot(stack / pot)) @ describe_hands[o],   big blind loses the same

A hand is described by its average rank among all hands over every turn and river, and by how much that rank still moves
(a made hand moves little, a draw a lot). Ranges enter only through these, so it also works for lines without solved flops.
Pots with little behind (4-bet pots) have numbers of their own: one set for all pots fits them badly.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from engine.cards import card_id, parse_cards
from engine.evaluator import COMBOS, runouts, strengths

FILE = Path(__file__).resolve().parent / "later_streets.json"
KNOTS = np.array([0.15, 0.35, 0.5, 0.62, 0.74, 0.84, 0.92, 0.98])
HANDS, POTS = 2 * len(KNOTS), 3
SPR = (3.0, 40.0)               # stack to pot ratios the solved flops cover; outside, the nearest end is used
SHORT = 7.2                     # stack to pot ratio at the flop, between 4-bet pots (4.7) and 3-bet pots (10.9)
SEEN = 0.92                     # share of the opponent's combos left by one's own two cards, about


@lru_cache(maxsize=8)
def describe_hands(board: str) -> np.ndarray:
    """(1326, HANDS); zeros for combos the board blocks."""
    ids = [card_id(c) for c in parse_cards(board)]
    live = np.flatnonzero(~np.isin(COMBOS, ids).any(1))
    s = strengths(runouts(ids), COMBOS[live])
    total, squares, seen = (np.zeros(len(live)) for _ in range(3))
    for row in s:
        count = np.bincount(row, minlength=7463)
        count[0] = 0                                                # combos this runout blocks
        rank = ((np.cumsum(count) - count / 2) / count.sum())[row]
        ok = row > 0
        total += rank * ok
        squares += rank * rank * ok
        seen += ok
    mean = total / seen
    spread = np.sqrt(np.maximum(squares / seen - mean * mean, 0))
    hats = np.stack([np.interp(mean, KNOTS, one) for one in np.eye(len(KNOTS))], 1)
    out = np.zeros((len(COMBOS), HANDS), np.float32)
    out[live] = np.concatenate([hats, hats * (spread[:, None] / 0.2 - 1)], 1)
    return out


def describe_pot(spr: float) -> np.ndarray:
    x = 2 * np.log(np.clip(spr, *SPR)) / np.log(SPR[1]) - 1
    return np.array([1, x, x * x])


@lru_cache(maxsize=1)
def _saved() -> dict[str, np.ndarray]:
    d = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    return {k: np.array(d[k]) for k in ("theta", "theta_short") if k in d}


def learned(spr: float) -> np.ndarray | None:
    """The numbers for a flop that starts with this stack to pot ratio."""
    s = _saved()
    return s["theta_short"] if spr < SHORT and "theta_short" in s else s.get("theta")
