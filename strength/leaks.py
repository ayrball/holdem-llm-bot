"""Bots with a planted leak, and simple scripts that know the leak (tests P3 to P5).

overfold: facing a bet of at most the pot on the flop, the bot folds more. Larger bets get the
          normal answer: CFR-NLHE has a larger weakness there, and more folds would remove it.
overcall: facing a bet on the river, the bot folds less and calls more.
"""
from __future__ import annotations

import numpy as np
from pokerkit import StandardHighHand

from strength.core import Player, wager
from strength.probe import RangeBot, bet_totals

KINDS = ("overfold", "overcall")


def plant(s, tokens, matrix, kind, share):
    """The leaky answers: the same change for range_mix and act."""
    street = 1 if kind == "overfold" else 3
    if s.street != street or not s.bounds.call_add or not share:
        return tokens, matrix
    if kind == "overfold" and s.bounds.call_add > s.pot-s.bounds.call_add:
        return tokens, matrix                 # the pot before the bet is smaller than the bet
    tokens, matrix = list(tokens), np.array(matrix, dtype=float)
    for name in ("fold",) if kind == "overfold" else ("fold", "call"):
        if name not in tokens:
            tokens.append(name)
            matrix = np.column_stack([matrix, np.zeros(len(matrix))])
    fold = tokens.index("fold")
    if kind == "overfold":
        moved = share*(matrix.sum(1) - matrix[:, fold])
        keep = matrix[:, fold] + moved
        matrix *= 1-share
        matrix[:, fold] = keep
    else:
        moved = share*matrix[:, fold]
        matrix[:, fold] -= moved
        matrix[:, tokens.index("call")] += moved
    return tokens, matrix


class Leaky(RangeBot):
    """A range bot with a planted leak of one size. Share 0 changes nothing."""

    def __init__(self, range_bot: RangeBot, kind: str, share: float):
        if kind not in KINDS or not 0 <= share <= 1:
            raise ValueError("Unknown leak")
        self.base, self.kind, self.share = range_bot, kind, share
        self.name = f"{range_bot.name}-{kind}-{share}"

    def start(self, seed):
        self.base.start(seed)

    def finish(self, history, seat, number):
        self.base.finish(history, seat, number)

    def close(self):
        self.base.close()

    def range_mix(self, s, holes):
        return plant(s, *self.base.range_mix(s, holes), self.kind, self.share)

    def mixes(self, s, holes):
        tokens, matrix = self.range_mix(s, holes)
        return [dict(zip(tokens, row)) for row in matrix.tolist()]

    def draw(self, mix, u):
        return self.base.draw(mix, u)

    def act(self, s, u):
        """The bot's own order of choices, so that share 0 gives the same move for the same u."""
        mix = self.base.mixes(s, [s.hole_own])[0]
        tokens, matrix = plant(s, list(mix), [list(mix.values())], self.kind, self.share)
        return self.draw(dict(zip(tokens, np.asarray(matrix)[0].tolist())), u), self.name


def category(cards) -> int:
    """0 high card, 1 pair, 2 two pair, up to 8 straight flush."""
    best = StandardHighHand.from_game("".join(cards[:2]), "".join(cards[2:]))
    order = ("High card", "One pair", "Two pair", "Three of a kind", "Straight", "Flush",
             "Full house", "Four of a kind", "Straight flush")
    return order.index(best.entry.label.value)


def board_category(board) -> int:
    """What the board gives to both players. Fewer than 5 cards: only pairs count."""
    if len(board) == 5:
        return category(board)
    counts = sorted((sum(c[0] == r for c in board) for r in {c[0] for c in board}), reverse=True)
    if counts[0] >= 3:
        return 7 if counts[0] == 4 else 3
    return 2 if counts[:2] == [2, 2] else 1 if counts[0] == 2 else 0


class Script(Player):
    """A short rule that knows the leak. It sees only its own Snapshot."""

    def __init__(self, kind: str):
        if kind not in KINDS:
            raise ValueError("Unknown leak")
        self.kind, self.name = kind, f"script-{kind}"

    def act(self, s, u):
        passive = "check" if s.bounds.can_check else "call"
        price = s.bounds.call_add
        if not s.street:
            return passive, "script"
        mine, shared = category((*s.hole_own, *s.board)), board_category(s.board)
        good, strong = mine > shared, mine >= 2 and mine > shared
        totals = bet_totals(s)
        if self.kind == "overfold":
            bet_already = any(a.street == 1 and a.seat == s.seat and ":" in a.token for a in s.history)
            if s.street == 1 and not bet_already and totals:
                return wager(s, totals[0]), "script"          # half pot on every flop
        elif s.street == 3 and strong and totals:
            return wager(s, totals[1] if len(totals) > 2 else totals[-1]), "script"     # a big value bet
        if not price:
            return "check", "script"
        return ("call" if good else "fold"), "script"


def leak_script(kind: str) -> Player:
    return Script(kind)
