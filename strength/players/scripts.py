"""Development opponents D4 and D5. Standard library and cards.py only.

Shove is the limp-and-shove script of the review (class Nit in nit.py). Pressure is
the "pressure" profile of eval/matches.py. strength/proofs.py compares both with the
originals.
"""
from functools import lru_cache
from itertools import combinations, permutations
import random

try:  # in its own process this folder is the import path
    from cards import IDS, RANKS, rank
except ImportError:
    from strength.players.cards import IDS, RANKS, rank

SUITS = "cdhs"  # the order of engine.cards. random.sample picks by position, so it matters.
DECK = tuple(r+s for r in RANKS for s in SUITS)
SUIT_MAPS = tuple(str.maketrans(SUITS, "".join(order)) for order in permutations(SUITS))
SAMPLES = 192


def canonical(hole, board):
    return min((tuple(sorted(c.translate(table) for c in hole)),
                tuple(sorted(c.translate(table) for c in board))) for table in SUIT_MAPS)


@lru_cache(maxsize=256)
def seen(hole, board):
    """Share of wins against one random hand, with a tie as one half. Canonical cards only."""
    known = (*hole, *board)
    deck = [c for c in DECK if c not in known]
    mine, public = [IDS[c] for c in hole], [IDS[c] for c in board]
    score = 0
    if len(board) == 5:
        hero = rank(mine+public)
        for a, b in combinations(deck, 2):
            other = rank([IDS[a], IDS[b]]+public)
            score += (hero > other) + .5*(hero == other)
        return score / 990
    rng = random.Random("".join(known))
    for _ in range(SAMPLES):
        sample = rng.sample(deck, 7-len(board))
        runout = public + [IDS[c] for c in sample[2:]]
        hero = rank(mine+runout)
        other = rank([IDS[c] for c in sample[:2]]+runout)
        score += (hero > other) + .5*(hero == other)
    return score / SAMPLES


def equity(hole, board):
    return seen(*canonical(hole, board))


class Script:
    def start(self, seed, params):
        self.hands = 0
        return {}

    def finish(self, seat, number, history):
        self.hands += 1
        return self.hands


class Shove(Script):
    """Limps, calls with enough equity, moves all-in with a very strong hand. Never bluffs."""

    def act(self, s, u):
        eq, c = equity(s["hole"], s["board"]), s["call"]
        if not s["board"]:
            if (s["seat"] == 1 and c == 50) or not c:
                return "passive", None, "shove"
            need = .42 if c <= 400 and s["seat"] == 0 else (.55 if c <= 1000 else .75)
            return ("passive" if eq >= need else "fold"), None, "shove"
        if eq >= .85 and s["max_to"] is not None:
            return "raise", s["max_to"], "shove"
        if c:
            return ("passive" if eq >= .75 else "fold"), None, "shove"
        return "passive", None, "shove"


class Pressure(Script):
    """Opens, three-bets and takes the largest menu bet every time it may."""

    def act(self, s, u):
        if not s["history"]:
            return "raise", 250, "pressure"
        if not s["street"] and len(s["history"]) == 1 and "raise:875" in s["menu"]:
            return "raise", 875, "pressure"
        if s["street"] and not s["call"]:
            bets = [t for t in s["menu"] if t.startswith("bet:")]
            if bets:
                return "raise", int(bets[-1].split(":")[1]), "pressure"
        return "passive", None, "pressure"
