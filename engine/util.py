"""Rounding helpers (solverbot_mvp.md section 2, "Rounding").

Python's built-in round() is banker's rounding and is forbidden for chip amounts.
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal


def round_half_away(x: float) -> int:
    """Round to the nearest integer, halves away from zero (Rust f64::round)."""
    if x >= 0:
        return int(math.floor(x + 0.5))
    return -int(math.floor(-x + 0.5))


def round_half_up_dec(x: float, ndigits: int = 0) -> float:
    """Round a printed number half-up on its decimal repr (0.415 * 100 -> 42, not 41)."""
    q = Decimal(1).scaleb(-ndigits)
    if x >= 0:
        return float(Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP))
    return -float(Decimal(repr(-x)).quantize(q, rounding=ROUND_HALF_UP))
