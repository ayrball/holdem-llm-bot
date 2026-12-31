"""The six exam styles E1 to E6. Each runs in its own process (see host.py).

A style sees its own cards and the public moves only. It judges its hand with the
code here. Never tune a style for or against a Riverlab bot.

start(seed, params) draws one player of the style. All later randomness comes from u.
act(state, u) returns (kind, total, note): kind is "fold", "passive" (check or call) or "raise".
finish(seat, number, history) returns the number of hands seen.
"""
from functools import lru_cache
from hashlib import sha256
import random

import cards

SB, BB = 50, 100


# ------------------------------------------------------------------ hand judgement
def _score(hi, lo, suited):
    """Chen's simple formula for a starting hand. Ranks: 0 = deuce, 12 = ace."""
    points = {12: 10, 11: 8, 10: 7, 9: 6}.get(hi, (hi+2)/2)
    if hi == lo:
        score = max(2*points, 5)
    else:
        gap = hi-lo-1
        score = points + 2*suited - (0, 1, 2, 4)[gap if gap < 4 else 3] - (gap >= 4)
        score += gap <= 1 and hi < 10
    return score + hi/100 + lo/1000


def _percentiles():
    """For each of the 169 hand types: the share of the 1326 starting hands that are weaker."""
    types = [(h, l, s) for h in range(13) for l in range(h+1) for s in ((False,) if h == l else (True, False))]
    out, below = {}, 0
    for h, l, s in sorted(types, key=lambda t: _score(*t)):
        count = 6 if h == l else 4 if s else 12
        out[h, l, s] = (below + count/2)/1326
        below += count
    return out


PREFLOP = _percentiles()


def preflop_rank(hole):
    """0 = worst starting hand, 1 = best."""
    a, b = (cards.IDS[c] for c in hole)
    ra, rb = a >> 2, b >> 2
    return PREFLOP[max(ra, rb), min(ra, rb), ra != rb and a & 3 == b & 3]


def _draw(mine, board):
    """The rough chance that a flush or straight draw comes in."""
    if len(board) == 5:
        return 0.0
    both = mine + board
    outs = 0
    for suit in range(4):
        if sum(c & 3 == suit for c in both) == 4 and any(c & 3 == suit for c in mine):
            outs = 9
    have = table = 0
    for c in both:
        have |= 1 << (c >> 2)
    for c in board:
        table |= 1 << (c >> 2)
    if cards.STRAIGHT[have] < 0:
        ends = sum(cards.STRAIGHT[have | 1 << r] >= 0 and cards.STRAIGHT[table | 1 << r] < 0
                   for r in range(13) if not have >> r & 1)
        outs += min(2, ends)*(3 if outs else 4)
    return min(.55, outs*(2 if len(board) == 3 else 1)/47)


@lru_cache(maxsize=4096)
def judge(hole, board):
    """After the flop: (share of other hands that it beats now, draw chance, no hand beats it)."""
    mine = [cards.IDS[c] for c in hole]
    table = [cards.IDS[c] for c in board]
    own = cards.rank(mine+table)
    rest = [c for c in range(52) if c not in mine and c not in table]
    wins = ties = total = 0
    rank = cards.rank
    for i, a in enumerate(rest):
        for b in rest[i+1:]:
            other = rank([a, b]+table)
            wins += other < own
            ties += other == own
            total += 1
    return (wins + ties/2)/total, _draw(mine, table), wins+ties == total


# ------------------------------------------------------------------ the table
class Spot:
    """What the state means, with the numbers that the styles use."""

    def __init__(self, s, u):
        self.s, self.u = s, u
        self.seat, self.street, self.call = s["seat"], s["street"], s["call"]
        self.button = self.seat == 1
        self.facing = self.call > 0
        self.pot = s["pot"]
        # The size of the bet that we face, as a share of the pot before it.
        self.size = self.call/max(1, self.pot-self.call)
        self.price = self.call/(self.pot+self.call)
        now = [h for h in s["history"] if h["street"] == self.street]
        self.raises = sum(h["kind"] in ("bet", "raise", "allin") for h in now)
        self.checked = any(h["seat"] == self.seat and h["kind"] == "check" for h in now)
        self.can_raise = s["min_to"] is not None
        self.allin = self.facing and (not self.can_raise or s["bets"][1-self.seat] >= .6*s["max_to"])
        if self.street:
            self.share, self.draw, self.nuts = judge(tuple(s["hole"]), tuple(s["board"]))
            self.power = self.share + (1-self.share)*self.draw
        else:
            self.rank = preflop_rank(s["hole"])

    def r(self, label):
        """An own random number in [0, 1) for each question in one decision."""
        return int.from_bytes(sha256(f"{self.u!r}|{label}".encode()).digest()[:7], "big")/2**56

    def passive(self, note):
        return "passive", None, note

    def fold(self, note):
        if not self.s["can_fold"] or (self.street and self.nuts):
            return "passive", None, note
        return "fold", None, note

    def to(self, total, note):
        """Bet or raise to about this total, moved into the legal range."""
        low, high = self.s["min_to"], self.s["max_to"]
        if low is None:
            return self.passive(note)
        total = max(low, min(high, int(round(total))))
        if total >= .85*high:
            total = high
        return "raise", total, note

    def pot_bet(self, x, note):
        """Bet or raise by x times the pot after a call."""
        return self.to(self.s["bets"][self.seat] + self.call + x*(self.pot+self.call), note)

    def times(self, x, note):
        """Raise to x times the other bet."""
        return self.to(x*self.s["bets"][1-self.seat], note)


class Style:
    def start(self, seed, params):
        self.hands = 0
        self.p = self.draw(random.Random(seed))
        self.p.update(params or {})
        return self.p

    def finish(self, seat, number, history):
        self.hands += 1
        return self.hands

    def act(self, s, u):
        x = Spot(s, u)
        if x.allin and x.price <= .25:
            # A cheap call of an all-in needs far less than a large one.
            chance = x.power if x.street else .3 + .5*x.rank
            if chance >= x.price + .25:
                return x.passive("cheap all-in")
        if x.street == 0:
            return self.preflop(x)
        if x.nuts and x.street == 3:
            # Nothing beats it: bet or raise, never fold.
            return x.pot_bet(self.nut_size(x), "nuts")
        return self.facing(x) if x.facing else self.first(x)

    def nut_size(self, x):
        return .75


# ------------------------------------------------------------------ E1
class Rock(Style):
    """Plays few hands. Bets only strong hands. Folds to pressure."""

    def draw(self, g):
        return dict(play=g.uniform(.22, .30), bet=g.uniform(.80, .85), fold=g.uniform(.60, .70),
                    open=g.choice((250, 300, 350)))

    def preflop(self, x):
        p = self.p
        entry = 1-p["play"]
        if x.allin:
            return x.passive("big pair") if x.rank >= .965 else x.fold("too weak")
        if x.raises == 0:
            if x.rank >= entry + (0 if x.facing else .12):
                return x.to(p["open"], "open")
            return x.fold("too weak") if x.facing else x.passive("free flop")
        if x.rank >= (.975 if x.raises == 1 else .985):
            return x.times(3, "premium raise")
        limit = entry + .04 if x.raises == 1 else .91
        if x.raises == 1 and x.s["bets"][1-x.seat] > 4*BB:
            limit = .85
        return x.passive("call good hand") if x.rank >= limit else x.fold("too weak")

    def first(self, x):
        if x.share >= self.p["bet"] + .03*(x.street == 3):
            return x.pot_bet(.6, "value bet")
        return x.passive("check")

    def facing(self, x):
        p = self.p
        need = p["fold"] + .10*min(x.size, 1.5) + .05*(x.street-1) + .07*(x.raises > 1)
        if x.allin:
            return x.passive("very strong") if x.share >= max(need, .93) else x.fold("pressure")
        if x.share >= .97 and not x.checked:
            return x.pot_bet(.75, "strong raise")
        if x.share >= min(need, .96) or (x.draw > .3 and x.price < .26):
            return x.passive("call")
        return x.fold("pressure")


# ------------------------------------------------------------------ E2
class Caller(Style):
    """Plays many hands. Calls too much. Almost never bluffs."""

    def draw(self, g):
        return dict(play=g.uniform(.80, .90), call=g.uniform(.18, .28), bet=g.uniform(.84, .89))

    def preflop(self, x):
        entry = 1-self.p["play"]
        if x.allin:
            return x.passive("call all-in") if x.rank >= .80 else x.fold("too weak")
        if x.rank >= .985:
            return x.times(3, "premium raise")
        if not x.facing:
            return x.passive("check")
        limit = entry if x.raises < 2 else entry + .25
        return x.passive("call") if x.rank >= limit else x.fold("trash")

    def first(self, x):
        if x.share >= self.p["bet"]:
            return x.pot_bet(.5, "value bet")
        return x.passive("check")

    def facing(self, x):
        need = self.p["call"] + .05*min(x.size, 2) + .03*(x.street-1) + .10*(x.raises > 1)
        if x.allin:
            need += .40
        elif x.share >= .97 and x.r("raise") < .3:
            return x.pot_bet(.6, "rare raise")
        return x.passive("call") if x.power >= need else x.fold("nothing")


# ------------------------------------------------------------------ E3
class Bluffer(Style):
    """Raises and bets often, with large overbets."""

    def draw(self, g):
        return dict(bluff=g.uniform(.55, .72), size=g.uniform(1.25, 2.0), play=g.uniform(.80, .90),
                    big=g.uniform(.70, .85))

    def preflop(self, x):
        entry = 1-self.p["play"]
        if x.allin:
            return x.passive("call all-in") if x.rank >= .82 else x.fold("too weak")
        if x.raises == 0:
            if x.rank >= entry and x.r("open") < .75:
                return x.to(x.r("size")*200+250, "raise")
            if not x.facing:
                return x.passive("check")
            return x.passive("limp") if x.rank >= entry else x.fold("trash")
        if x.raises < 3 and (x.rank >= .90 or x.r("3bet") < .08):
            return x.times(3.5, "raise again")
        limit = entry if x.raises == 1 else .60
        return x.passive("call") if x.rank >= limit else x.fold("too weak")

    def nut_size(self, x):
        return self.p["size"]

    def bet(self, x, note):
        size = self.p["size"] if x.r("big") < self.p["big"] else .6
        return x.pot_bet(size, note)

    def first(self, x):
        if x.share >= .65 or x.draw > .2:
            return self.bet(x, "bet strong or draw") if x.r("slow") < .9 else x.passive("check")
        if x.r("bluff") < self.p["bluff"]:
            return self.bet(x, "bluff")
        return x.passive("give up")

    def facing(self, x):
        need = .34 + .07*min(x.size, 2) + .04*(x.street-1) + .12*(x.raises > 1)
        if x.allin:
            return x.passive("call all-in") if x.share >= need+.35 else x.fold("too weak")
        if x.raises < 3 and x.share >= .93 and x.r("value") < .5:
            return x.pot_bet(self.p["size"], "value raise")
        if x.raises < 2 and x.r("raise") < .09:
            return x.pot_bet(self.p["size"] if x.r("big") < self.p["big"] else 1, "bluff raise")
        return x.passive("call") if x.power >= need else x.fold("too weak")


# ------------------------------------------------------------------ E4
class Trapper(Style):
    """Checks strong hands, then raises."""

    def draw(self, g):
        return dict(trap=g.uniform(.82, .95), size=g.uniform(.7, 1.3), play=g.uniform(.58, .68),
                    strong=g.uniform(.82, .86), raise_bluff=g.uniform(.12, .18))

    def preflop(self, x):
        entry = 1-self.p["play"]
        if x.allin:
            return x.passive("call all-in") if x.rank >= .94 else x.fold("too weak")
        if x.raises == 0:
            if x.rank >= .80 and x.r("slow") < .6:
                return x.to(250, "open")
            if not x.facing:
                return x.passive("check")
            return x.passive("limp") if x.rank >= entry else x.fold("too weak")
        if x.rank >= .96 and x.r("3bet") < .6:
            return x.times(3, "premium raise")
        limit = entry + .03 if x.raises == 1 else .80
        return x.passive("call") if x.rank >= limit else x.fold("too weak")

    def nut_size(self, x):
        return self.p["size"]

    def first(self, x):
        strong = x.share >= self.p["strong"]
        if strong:
            return x.passive("trap") if x.r("trap") < self.p["trap"] else x.pot_bet(.6, "bet strong")
        if x.share >= .55:
            return x.pot_bet(.5, "lead medium") if x.r("lead") < .5 else x.passive("check")
        return x.pot_bet(.5, "stab") if x.r("stab") < .12 else x.passive("check")

    def facing(self, x):
        p = self.p
        need = .50 + .08*min(x.size, 1.5) + .04*(x.street-1) + .10*(x.raises > 1)
        if x.allin:
            return x.passive("call all-in") if x.share >= need+.30 else x.fold("too weak")
        if x.checked and x.raises == 1:
            if x.share >= p["strong"] - .04:
                return x.pot_bet(p["size"], "spring the trap")
            if (x.draw > .2 and x.r("semi") < .6) or x.r("bluff") < p["raise_bluff"]:
                return x.pot_bet(p["size"], "check-raise bluff")
        elif x.share >= .96 and x.raises < 3:
            return x.pot_bet(p["size"], "raise strong")
        return x.passive("call") if x.power >= need else x.fold("too weak")


# ------------------------------------------------------------------ E5
class OddSizes(Style):
    """Limps, raises the minimum, leads into the raiser and uses unusual bet sizes."""

    def draw(self, g):
        low = g.uniform(.20, .45)
        return dict(limp=g.uniform(.78, .90), play=g.uniform(.72, .84), low=low, high=g.uniform(1.2, 1.8),
                    bluff=g.uniform(.28, .40))

    def size(self, x):
        p = self.p
        return p["low"] + x.r("size")*(p["high"]-p["low"])

    def preflop(self, x):
        entry = 1-self.p["play"]
        if x.allin:
            return x.passive("call all-in") if x.rank >= .90 else x.fold("too weak")
        if x.raises == 0:
            if x.button:
                if x.rank < entry:
                    return x.fold("trash")
                if x.r("limp") < self.p["limp"]:
                    return x.passive("limp")
                return x.to(x.s["min_to"], "min-raise")
            return x.to(x.s["min_to"], "min-raise") if x.rank >= .85 else x.passive("check")
        if x.rank >= .93 or (x.raises == 1 and x.r("3bet") < .05):
            return x.to(x.s["min_to"] or 0, "min-raise again")
        limit = entry if x.raises == 1 else .65
        return x.passive("call") if x.rank >= limit else x.fold("too weak")

    def nut_size(self, x):
        return self.size(x)

    def first(self, x):
        if x.share >= .62 or x.draw > .25:
            return x.pot_bet(self.size(x), "odd bet") if x.r("slow") < .85 else x.passive("check")
        if x.r("bluff") < self.p["bluff"]:
            return x.pot_bet(self.size(x), "odd bluff")
        return x.passive("check")

    def facing(self, x):
        need = .38 + .08*min(x.size, 2) + .04*(x.street-1) + .12*(x.raises > 1)
        if x.allin:
            return x.passive("call all-in") if x.share >= need+.33 else x.fold("too weak")
        if x.raises < 3 and (x.share >= .93 or (x.raises < 2 and x.r("raise") < .07)):
            if x.r("min") < .5:
                return x.to(x.s["min_to"], "min-raise")
            return x.pot_bet(self.size(x), "odd raise")
        return x.passive("call") if x.power >= need else x.fold("too weak")


# ------------------------------------------------------------------ E6
class Counter(Style):
    """Starts with sound pot odds. After 20 hands it attacks the habits that it has seen."""

    # What it expects before it has seen anything: (value, weight in observations).
    PRIOR = dict(fold=(.40, 6), bet=(.40, 6), raise_=(.10, 8))

    def draw(self, g):
        return dict(play=g.uniform(.64, .72), span=g.uniform(8, 30), attack=g.uniform(.8, 1.2))

    def start(self, seed, params):
        self.seen = {}
        return super().start(seed, params)

    def count(self, name, street, hit):
        for key in ((name, street), (name, None)):
            a, b = self.seen.get(key, (0, 0))
            self.seen[key] = (a+hit, b+1)

    def finish(self, seat, number, history):
        street, bets = None, [0, 0]
        for h in history:
            if h["street"] != street:
                street = h["street"]
                bets = [BB, SB] if street == 0 else [0, 0]      # seat 0 is the big blind
            facing = bets[1-h["seat"]] > bets[h["seat"]]
            aggressive = h["kind"] in ("bet", "raise", "allin")
            if h["seat"] != seat:
                # Before the flop the blind is not a bet: count folds to raises only.
                if facing and (street or max(bets) > BB):
                    self.count("fold", street, h["kind"] == "fold")
                    self.count("raise_", street, aggressive)
                elif not facing:
                    self.count("bet", street, aggressive)
            if aggressive or h["kind"] == "call":
                bets[h["seat"]] = h["to"]
        return super().finish(seat, number, history)

    def habit(self, name, street):
        """How far the other player is from what is normal. 0 before 20 hands."""
        if self.hands < 20:
            return 0.0
        value, weight = self.PRIOR[name]
        hits, n = self.seen.get((name, None), (0, 0))
        pooled = (hits + value*weight)/(n + weight)
        hits, n = self.seen.get((name, street), (0, 0))
        rate = (hits + pooled*weight)/(n + weight)
        speed = min(1.0, (self.hands-19)/self.p["span"])
        return (rate-value)*speed*self.p["attack"]

    def preflop(self, x):
        entry = 1-self.p["play"]
        steal = max(0.0, self.habit("fold", 0))
        if x.allin:
            return x.passive("call all-in") if x.rank >= .90 else x.fold("too weak")
        if x.raises == 0:
            if x.rank >= .72 - .3*steal:
                return x.to(250, "raise")
            if not x.facing:
                return x.passive("check")
            return x.passive("limp") if x.rank >= entry else x.fold("too weak")
        if x.raises < 3 and x.rank >= .92 - .2*steal:
            return x.times(3, "raise again")
        # Sound pot odds: a worse price needs a better hand.
        limit = entry + (x.price-.30) + .15*(x.raises-1) - .3*self.habit("raise_", 0)
        return x.passive("call") if x.rank >= limit else x.fold("price")

    def first(self, x):
        fold = self.habit("fold", x.street)
        passive = -self.habit("bet", x.street)
        value = .72 - .3*max(0.0, -fold) - .1*max(0.0, passive)
        if x.share >= value:
            return x.pot_bet(.7, "value bet")
        bluff = .16 + 2.0*fold + .3*max(0.0, passive)
        if x.draw > .25:
            bluff += .35
        if x.share < .55 and x.r("bluff") < min(.9, max(.01, bluff)):
            return x.pot_bet(.6, "bluff")
        return x.passive("check")

    def facing(self, x):
        # A bettor's hands are stronger than random hands: cut the share.
        equity = x.share**(1.8 + .5*(x.street-1) + .6*(x.raises > 1)) + x.draw*(1-x.share)
        equity += .35*self.habit("bet", x.street) + .2*self.habit("raise_", x.street)*(x.raises > 1)
        if x.allin:
            return x.passive("call all-in") if equity >= x.price+.12 and x.share >= .75 else x.fold("price")
        if x.raises < 3 and x.share >= .93:
            return x.pot_bet(.75, "value raise")
        if x.checked and x.raises == 1 and (x.share >= .83 or (x.draw > .2 and x.r("semi") < .6) or x.r("check-raise") < .04):
            return x.pot_bet(.75, "check-raise")
        if x.raises < 2 and x.r("raise") < min(.2, .05 + .25*max(0.0, self.habit("fold", x.street)) + .1*(x.draw > .25)):
            return x.pot_bet(.75, "bluff raise")
        return x.passive("call") if equity >= x.price else x.fold("price")
