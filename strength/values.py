"""A second, separate calculation of the weakness probe's values (strength/README.md).

It exists only to catch mistakes in strength/probe.py, so it shares no code with it.
It is plain and slow: every question to the bot rebuilds the hand from the start.

  python -m strength.values p2 [--street flop|turn|river] [--part i/n] [--only cfr|toy]
  python -m strength.values select overfold|overcall [--part i/n]

A snapshot is what one seat sees (engine.hand.Snapshot). "s" is always the probe's one.
A strategy is strategy(bot_snapshot) -> {token: probability}, one hand at a time.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from functools import lru_cache
import hashlib
from itertools import combinations, islice
import json
import math
from pathlib import Path
import random
import sys
import time

import numpy as np

from engine.deal import Deal, make_deal
from engine.hand import Hand, V1G

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"data/strength/probe"
MATCHES = [ROOT/"data/candidates/deep01"/arm/"cfr" for arm in ("adaptive", "large")]
STACK = 20000
STREETS = {"flop": 1, "turn": 2, "river": 3}
CARDS = [r+s for r in "23456789TJQKA" for s in "shdc"]      # number = 4*rank + suit
NUMBER = {c: i for i, c in enumerate(CARDS)}
CLOSE = 0.000001                                             # share of the pot


# ------------------------------------------------------------------ hand ranks
def score(cards: np.ndarray) -> np.ndarray:
    """One number for the best five of each row of 5 to 7 cards. Higher wins, equal ties."""
    N, k = cards.shape
    ranks, suits = cards//4, cards % 4
    row = np.arange(N)[:, None]*13
    n = np.bincount((row+ranks).ravel(), minlength=N*13).reshape(N, 13)     # cards of each rank
    per_suit = np.stack([(suits == x).sum(1) for x in range(4)], 1)
    in_flush = (suits == per_suit.argmax(1)[:, None]) & (per_suit.max(1) >= 5)[:, None]
    flush = np.bincount((row+ranks)[in_flush], minlength=N*13).reshape(N, 13) > 0

    def highest(has, count):
        """The highest ranks that are present, -1 when there are too few."""
        return -np.sort(-np.where(has, np.arange(13), -1), axis=1)[:, :count]

    def straight(has):
        top = np.full(N, -1)
        for high in range(3, 13):                            # 3 = five high, where the ace is low
            top[has[:, [(high-4+j) % 13 for j in range(5)]].all(1)] = high
        return top

    def without(has, *gone):
        for r in gone:
            has = has & (np.arange(13) != r[:, None])
        return has

    def value(category, *columns):
        v = np.full(N, category, dtype=np.int64)
        flat = [c for block in columns for c in (block.T if block.ndim == 2 else [block])]
        for i in range(5):
            v = v*14 + (flat[i]+1 if i < len(flat) else 0)
        return v

    have = n > 0
    result = value(0, highest(have, 5))
    pair, second = highest(n == 2, 2).T
    result = np.where(pair >= 0, value(1, pair, highest(without(have, pair), 3)), result)
    result = np.where(second >= 0, value(2, pair, second, highest(without(have, pair, second), 1)), result)
    trip = highest(n == 3, 1)[:, 0]
    result = np.where(trip >= 0, value(3, trip, highest(without(have, trip), 2)), result)
    top = straight(have)
    result = np.where(top >= 0, value(4, top), result)
    result = np.where(flush.any(1), value(5, highest(flush, 5)), result)
    other = highest(without(n >= 2, trip), 1)[:, 0]          # a second set of trips counts as a pair
    result = np.where((trip >= 0) & (other >= 0), value(6, trip, other), result)
    quad = highest(n == 4, 1)[:, 0]
    result = np.where(quad >= 0, value(7, quad, highest(without(have, quad), 1)), result)
    top = straight(flush)
    return np.where(top >= 0, value(8, top), result)


# ------------------------------------------------------------------ chance to win
@lru_cache(maxsize=64)
def chances(probe: tuple, board: tuple):
    """All hands of the bot, and the probe's share of wins against each (flop, turn or river)."""
    known = {NUMBER[c] for c in probe+board}
    rest = [c for c in range(52) if c not in known]
    holes = np.array(list(combinations(rest, 2)))
    base = [NUMBER[c] for c in board]
    runouts = np.array([base+list(x) for x in combinations(rest, 5-len(board))])
    mine = np.array([NUMBER[c] for c in probe])
    probe_score = score(np.hstack([np.tile(mine, (len(runouts), 1)), runouts]))
    won, total = np.zeros(len(holes)), np.zeros(len(holes))
    H = len(holes)
    for start in range(0, len(runouts), 64):
        full = runouts[start:start+64]
        B = len(full)
        hands = np.hstack([np.tile(holes, (B, 1)), np.repeat(full, H, axis=0)])
        theirs = score(hands).reshape(B, H)
        ok = ~(holes[None, :, :, None] == full[:, None, None, :]).any((2, 3))
        p = probe_score[start:start+64][:, None]
        won += (ok*((p > theirs) + 0.5*(p == theirs))).sum(0)
        total += ok.sum(0)
    return [(CARDS[a], CARDS[b]) for a, b in holes], won/total


# ------------------------------------------------------------------ the public hand again
def rebuild(s, hole) -> Hand:
    """A new hand with this bot hand, the probe's hand and the visible board."""
    used = set(hole) | set(s.hole_own) | set(s.board)
    spare = iter(c for c in CARDS if c not in used)
    deck = [None]*52
    deck[2*s.seat:2*s.seat+2] = s.hole_own
    deck[2*(1-s.seat):2*(1-s.seat)+2] = hole
    deck[4:4+len(s.board)] = s.board
    deck = tuple(c or next(spare) for c in deck)
    return Hand(Deal("values", deck), s.stack_chips, V1G, action_key="values")


def replay(s, hole, strategy=None):
    """Apply the public moves. With a strategy, also return the weight of this hand."""
    game, weight = rebuild(s, hole), 1.0
    for item in s.history:
        if strategy and weight and game.actor != s.seat:
            weight *= strategy(game.snapshot(game.actor)).get(item.token, 0.0)
        game.apply(item.token)
    return game, weight


def same_state(s, game):
    g = game.snapshot(s.seat)
    for name in ("board", "street", "pot", "stacks", "bets", "bounds"):
        if getattr(g, name) != getattr(s, name):
            raise ValueError(f"The rebuilt hand differs in {name}: {getattr(g, name)} != {getattr(s, name)}")


def bet_tokens(s) -> dict:
    """{total: token} for half pot, pot and all-in."""
    b = s.bounds
    if b.agg_min_to is None:
        return {}
    own, c = s.bets[s.seat], b.call_add
    totals = [min(max(own+c+round(x*(s.pot+c)), b.agg_min_to), b.agg_max_to) for x in (0.5, 1)]
    kind = "raise" if s.bets[1-s.seat] else "bet"
    return {t: f"{'allin' if t == b.agg_max_to else kind}:{t}" for t in totals+[b.agg_max_to]}


# ------------------------------------------------------------------ values
def check_values(s, strategy) -> dict:
    """holes, weights (they add up to 1), wp, values {token: chips} and the set of best tokens.

    Before the flop the probe always checks or calls, so no values are calculated there.
    """
    passive = "check" if s.bounds.can_check else "call"
    bot = 1-s.seat
    if s.street == 0:
        holes = list(combinations([c for c in CARDS if c not in s.hole_own], 2))
        wp = None
    else:
        holes, wp = chances(tuple(s.hole_own), tuple(s.board))
    w = np.zeros(len(holes))
    for i, hole in enumerate(holes):
        game, w[i] = replay(s, hole, strategy)
        if i == 0:
            same_state(s, game)
    if not w.sum():
        raise ValueError("All hand weights are 0")
    w = w/w.sum()
    if s.street == 0:
        return dict(holes=holes, weights=w.tolist(), wp=None, values={}, best={passive})
    c, pot = s.bounds.call_add, s.pot
    values = {passive: float((w*wp).sum()*(pot+c) - c)}
    if s.bounds.can_fold:
        values["fold"] = 0.0
    for total, token in bet_tokens(s).items():
        a, r = total-s.bets[s.seat], total-s.bets[bot]
        worth = 0.0
        for i, hole in enumerate(holes):
            if not w[i]:
                continue
            game, _ = replay(s, hole)
            game.apply(token)
            f = strategy(game.snapshot(bot)).get("fold", 0.0)
            worth += w[i]*(f*pot + (1-f)*(wp[i]*(pot+a+r) - a))
        values[token] = float(worth)
    top = max(values.values())
    return dict(holes=holes, weights=w.tolist(), wp=wp.tolist(), values=values,
                best={t for t, v in values.items() if top-v <= CLOSE*pot})


def best_choices(s, strategy) -> set:
    return check_values(s, strategy)["best"]


# ------------------------------------------------------------------ bots
def public_key(b) -> tuple:
    """Hand, board and public moves. hand_id is random, so it is never part of a key."""
    return (tuple(sorted(b.hole_own)), b.board, b.seat, tuple(h.token for h in b.history))


class Toy:
    """A simple artificial bot. It uses only its own cards and the public state.

    mix: a hash sets the probability of each move. station: the same, but it never folds.
    folder: folds to every bet after the flop. sparse: one move per hand, so many hands have 0.
    """

    def __init__(self, kind: str):
        self.kind = self.name = kind

    def strategy(self, b) -> dict:
        d = b.bounds
        passive = "check" if d.can_check else "call"
        if self.kind == "folder" and b.street and d.call_add:
            return {"fold": 1.0}
        moves = [passive]
        if d.can_fold and self.kind in ("mix", "sparse") and b.street:
            moves.append("fold")
        if d.agg_min_to is not None:
            other = "raise" if not b.street or b.bets[1-b.seat] else "bet"
            for t in (d.agg_min_to, b.bets[b.seat]+d.call_add+int(0.37*b.pot), b.bets[b.seat]+d.call_add+b.pot,
                      d.agg_max_to):
                t = min(max(t, d.agg_min_to), d.agg_max_to)
                token = f"{'allin' if t == d.agg_max_to else other}:{t}"
                if token not in moves:
                    moves.append(token)
        h = hashlib.sha256(repr((self.kind, public_key(b))).encode()).digest()
        if self.kind == "sparse":
            return {moves[h[0] % len(moves)]: 1.0}
        weights = [(1+h[i]) / (4 if m.startswith("allin") else 1) for i, m in enumerate(moves)]
        return {m: x/sum(weights) for m, x in zip(moves, weights)}

    def range_mix(self, s, holes):
        """The shape the probe asks for: (tokens, matrix with one row per hand)."""
        dists = [self.strategy(replace(s, hole_own=as_cards(h))) for h in holes]
        tokens = sorted(set().union(*dists))
        return tokens, np.array([[d.get(t, 0.0) for t in tokens] for d in dists])


def cfr_strategy(model):
    """The ordinary one-hand question to CFR-NLHE."""
    from eval.hunl_rivals import cfr_view, token

    def strategy(b):
        menu, p, _, _ = model.distribution_with_telemetry(cfr_view(b))
        out = {}
        for item, prob in zip(menu, p, strict=True):
            if prob:
                t = token(b, item.action.kind.value, item.action.raise_to)
                out[t] = out.get(t, 0.0) + prob
        return out
    return strategy


# ------------------------------------------------------------------ positions
@dataclass
class Position:
    bot: str            # "cfr" or the kind of a Toy
    group: str          # how it was made
    deal: str
    seat: int           # the probe's seat
    actions: str        # public moves before the decision
    s: object

    @property
    def id(self) -> str:
        return f"{self.bot}|{self.deal}|{self.seat}|{self.actions}"


def saved(street: int, seed: int):
    """Decisions of the probe's seat in saved matches against CFR-NLHE, each public line once."""
    files = sorted(f for folder in MATCHES for f in folder.glob("block*.json"))
    random.Random(seed).shuffle(files)
    seen = set()
    for path in files:
        rows = json.loads(path.read_text())["rows"]
        random.Random(f"{seed}|{path}").shuffle(rows)
        for row in rows:
            acts, seat = row["actions"].split("/"), row["seat"]
            game = Hand(make_deal(*map(int, row["deal"].split(":"))), STACK, V1G, action_key="values")
            for i, a in enumerate(acts):
                if game.actor == seat and game.street == street:
                    p = Position("cfr", "saved", row["deal"], seat, "/".join(acts[:i]), game.snapshot(seat))
                    if p.id not in seen:
                        seen.add(p.id)
                        yield p
                game.apply(a)


GROUPS = ("ties", "raise", "allin", "short", "offmenu", "plain")
TIE_BOARDS = (["As", "Kh", "Qd", "Jc", "Ts"], ["9s", "9h", "9d", "9c", "Ks"], ["Ts", "Js", "Qs", "Ks", "As"],
              ["5s", "4h", "3d", "2c", "As"])


def construct(street: int, group: str, rng: random.Random) -> Position | None:
    """Play one line against a toy bot. None when the line does not reach the wanted spot.

    The bot's moves are drawn from its own strategy, so its real hand keeps a weight above 0.
    """
    kinds = {"raise": ("mix", "station"), "allin": ("mix", "station", "folder")}
    bot = Toy(rng.choice(kinds.get(group, ("mix", "station", "folder", "sparse"))))
    deck = rng.sample(CARDS, 52)
    if group == "ties":
        board = rng.choice(TIE_BOARDS)
        rest = [c for c in deck if c not in board]
        deck = rest[:4]+board+rest[4:]
    seat = rng.randrange(2)
    deal = Deal(f"built:{rng.getrandbits(40)}", tuple(deck))
    game, acts = Hand(deal, STACK, V1G, action_key="values"), []
    while not game.over and game.street <= street:
        s = game.snapshot(game.actor)
        d = s.bounds
        if s.seat != seat:
            dist = bot.strategy(s)
            moves = list(dist)
            if group == "allin" and s.street == street and any(m.startswith("allin") for m in moves):
                move = next(m for m in moves if m.startswith("allin"))
            elif group == "raise" and s.street == street and d.call_add and any(":" in m for m in moves):
                move = rng.choice([m for m in moves if ":" in m])
            else:
                move = rng.choices(moves, [dist[m] for m in moves])[0]
        else:
            here = s.street == street
            raised = any(h.street == street and h.seat != seat and ":" in h.token for h in s.history)
            spot = {"raise": raised and bool(d.call_add) and s.bets[seat] > 0,
                    "allin": d.agg_min_to is None and bool(d.call_add),
                    "short": min(s.stacks) < s.pot/2,
                    "offmenu": any(h.street and ":" in h.token and h.tree_token is None for h in s.history)}
            if here and spot.get(group, True) and not (group in ("ties", "plain") and rng.random() < 0.3):
                return Position(bot.name, group, deal.deal_key, seat, "/".join(acts), s)
            move = "check" if d.can_check else "call"
            size = None
            if d.agg_min_to is not None:
                if group == "short" and (s.street == street-1 or here) and max(s.bets) < STACK//2:
                    size = rng.randrange(14000, 18000)
                elif group == "offmenu" and s.street and rng.random() < 0.7:
                    size = s.bets[seat]+d.call_add+int(rng.uniform(0.1, 1.8)*s.pot)
                elif (group == "raise" and here) or (group in ("plain", "ties") and rng.random() < 0.3):
                    size = s.bets[seat]+d.call_add+int(rng.uniform(0.3, 1)*s.pot)
            if size is not None:
                size = min(max(size, d.agg_min_to), d.agg_max_to)
                kind = "raise" if not s.street or s.bets[1-seat] else "bet"
                move = f"{'allin' if size == d.agg_max_to else kind}:{size}"
        game.apply(move)
        acts.append(move)
    return None


def constructed(count: int, street: int, seed: int) -> list:
    rng = random.Random(f"built|{street}|{seed}")
    out = []
    for i in range(count):
        group = GROUPS[i % len(GROUPS)]
        for _ in range(20000):
            p = construct(street, group, rng)
            if p:
                out.append(p)
                break
        else:
            raise RuntimeError(f"No {group} position on street {street}")
    return out


def make_positions(count: int, street, seed: int) -> list:
    """Half from saved CFR-NLHE matches (when data/ has them), the rest constructed."""
    street = STREETS.get(street, street)
    real = list(islice(saved(street, seed), count//2))
    return real+constructed(count-len(real), street, seed)


# ------------------------------------------------------------------ comparison with the probe
def as_cards(hole) -> tuple:
    """A hand as two card names. Accepts 'AsKd', two names, or two numbers of players/cards.py."""
    if isinstance(hole, str):
        return hole[:2], hole[2:]
    if isinstance(hole[0], (int, np.integer)):
        from strength.players.cards import DECK
        return DECK[hole[0]], DECK[hole[1]]
    return tuple(hole)


def compare(mine: dict, theirs: dict, pot: int) -> dict:
    """Largest differences. Hands are matched by their cards, and a missing hand has weight 0."""
    def table(result):
        holes = [frozenset(as_cards(h)) for h in result["holes"]]
        w = np.asarray(result["weights"], dtype=float)
        wp = result["wp"]
        return (dict(zip(holes, (w/w.sum()).tolist())),
                dict(zip(holes, np.asarray(wp, dtype=float).tolist())) if wp is not None else {})

    (w1, p1), (w2, p2) = table(mine), table(theirs)
    weights = max(abs(w1.get(h, 0.0)-w2.get(h, 0.0)) for h in w1.keys() | w2.keys())
    wp = 0.0
    for h in w1.keys() | w2.keys():
        if w1.get(h, 0.0) or w2.get(h, 0.0):
            diff = abs(p1.get(h, math.inf)-p2.get(h, math.inf))
            wp = max(wp, diff if math.isfinite(diff) else math.inf)
    values = 0.0
    for token in mine["values"].keys() | theirs["values"].keys():
        diff = abs(mine["values"].get(token, math.inf)-theirs["values"].get(token, math.inf))/pot
        values = max(values, diff if math.isfinite(diff) else math.inf)
    return dict(weights=weights, wp=wp, values=values, best_missed=int(theirs["best"] not in mine["best"]))


def tags(p: Position, mine: dict) -> list:
    s = p.s
    out = [p.group]
    if mine["wp"] and s.street == 3 and 0.5 in mine["wp"]:
        out.append("has_tie")
    if any(h.street == s.street and h.seat != s.seat and h.token.startswith("raise") for h in s.history):
        out.append("facing_raise")
    if s.bounds.call_add and s.bounds.agg_min_to is None:
        out.append("facing_allin")
    if s.bounds.agg_min_to is None:
        out.append("no_raise")
    if min(s.stacks) < s.pot/2:
        out.append("short_stack")
    if any(h.street and ":" in h.token and h.tree_token is None for h in s.history):
        out.append("off_menu")
    return out


def run_p2(positions, bots: dict) -> list:
    """bots: {name: (strategy, probe_decision)}. probe_decision(s) returns the probe's result."""
    rows = []
    for p in positions:
        strategy, decide = bots[p.bot]
        row = dict(id=p.id, street=p.s.street, bot=p.bot)
        try:
            mine = check_values(p.s, strategy)
            row.update(compare(mine, decide(p.s), p.s.pot), tags=tags(p, mine))
        except Exception as error:      # an error is a failed position, and the run goes on
            row["error"] = f"{type(error).__name__}: {error}"
        rows.append(row)
    return rows


def summary(rows: list) -> dict:
    good = [r for r in rows if "error" not in r]
    out = dict(positions=len(rows), compared=len(good), errors=len(rows)-len(good),
               best_missed=sum(r["best_missed"] for r in good),
               **{k: max((r[k] for r in good), default=None) for k in ("weights", "wp", "values")},
               per_street={n: sum(r["street"] == v for r in rows) for n, v in STREETS.items()}, tags={})
    for r in good:
        for t in r["tags"]:
            out["tags"][t] = out["tags"].get(t, 0)+1
    out["passed"] = bool(good) and not out["errors"] and not out["best_missed"] and all(
        out[k] <= CLOSE for k in ("weights", "wp", "values"))
    out["complete"] = all(n >= 200 for n in out["per_street"].values())
    return out


def part_of(text: str) -> tuple:
    i, n = map(int, text.split("/"))
    if not 0 <= i < n:
        raise argparse.ArgumentTypeError("--part is i/n with i from 0 to n-1")
    return i, n


def command_p2(args):
    from strength.probe import Probe, RangeCfr
    i, n = args.part
    positions = []
    for name in ([args.street] if args.street else STREETS):
        positions += make_positions(args.count, name, seed=2)[i::n]
    if args.only:
        positions = [p for p in positions if (p.bot == "cfr") == (args.only == "cfr")]
    bots = {}
    for kind in ("mix", "station", "folder", "sparse"):
        toy = Toy(kind)
        bots[kind] = (toy.strategy, lambda s, toy=toy: Probe(toy).decision(s))
    if any(p.bot == "cfr" for p in positions):
        from eval.hunl_rivals import Cfr
        cfr = Cfr()                                     # one copy of the 1.4 GB model for both sides
        ranged = RangeCfr(cfr)
        model = cfr.model
        bots["cfr"] = (cfr_strategy(model), lambda s: Probe(ranged).decision(s))
    start = time.monotonic()
    rows = run_p2(positions, bots)
    parts = OUT/"p2_parts"
    parts.mkdir(parents=True, exist_ok=True)
    (parts/f"{args.street or 'all'}_{args.only or 'both'}_{i}of{n}.json").write_text(json.dumps(rows))
    every = {}
    for path in sorted(parts.glob("*.json"), key=lambda f: f.stat().st_mtime):
        every.update({r["id"]: r for r in json.loads(path.read_text())})
    total = summary(list(every.values()))
    (OUT/"p2.json").write_text(json.dumps(dict(total, rows=list(every.values())), indent=1))
    print("This run:", json.dumps(summary(rows)), f"{time.monotonic()-start:.0f} s")
    print("All saved parts (p2.json):", json.dumps(total))
    return 0 if summary(rows)["passed"] else 1


# ------------------------------------------------------------------ positions for P3 and P4
def overfold(normal):
    """The planted bot: on the flop it always folds when the price is not above the rest of the pot."""
    return lambda b: {"fold": 1.0} if b.street == 1 and 0 < b.bounds.call_add <= b.pot/2 else normal(b)


def overcall(normal):
    """The planted bot: facing a bet on the river, its fold probability moves to call."""
    def strategy(b):
        out = dict(normal(b))
        if b.street == 3 and b.bounds.call_add:
            out["call"] = out.get("call", 0.0) + out.pop("fold", 0.0)
        return out
    return strategy


KINDS = {"overfold": (1, overfold), "overcall": (3, overcall)}


def memo(strategy):
    known = {}

    def ask(b):
        key = public_key(b)
        if key not in known:
            if len(known) >= 20000:     # answers are reused only inside one position
                known.clear()
            known[key] = strategy(b)
        return known[key]
    return ask


def select(kind: str, normal, planted, count: int, differ: int, part=(0, 1), seed: int = 3) -> list:
    """Saved positions where the probe acts and may bet, `differ` of them with no common best choice.

    Positions are taken in a fixed order. Positions with a common best choice are taken only
    until there are count-differ of them.
    """
    street = KINDS[kind][0]
    picked, same = [], 0
    spots = (p for p in saved(street, seed) if p.s.bounds.can_check and p.s.bounds.agg_min_to is not None)
    for p in islice(spots, part[0], None, part[1]):
        if len(picked) >= count:
            return picked
        a, b = check_values(p.s, normal), check_values(p.s, planted)
        apart = not (a["best"] & b["best"])
        if not apart:
            if same >= count-differ:
                continue
            same += 1
        picked.append(dict(id=p.id, deal=p.deal, seat=p.seat, actions=p.actions, differ=apart,
                           normal=sorted(a["best"]), planted=sorted(b["best"]),
                           normal_values=a["values"], planted_values=b["values"]))
    raise RuntimeError(f"Only {len(picked)} of {count} positions found")


def command_select(args):
    from eval.hunl_rivals import Cfr
    i, n = args.part
    count, differ = math.ceil(args.count_select/n), math.ceil(args.differ/n)
    ask = memo(cfr_strategy(Cfr().model))
    start = time.monotonic()
    rows = select(args.kind, ask, KINDS[args.kind][1](ask), count, differ, args.part)
    spent = time.monotonic()-start
    OUT.mkdir(parents=True, exist_ok=True)
    stem = f"leak_positions_{args.kind}"
    if n > 1:
        (OUT/f"{stem}.part{i}of{n}.json").write_text(json.dumps(rows))
        paths = [OUT/f"{stem}.part{j}of{n}.json" for j in range(n)]
        if not all(p.exists() for p in paths):
            print(f"Part {i} saved: {len(rows)} positions, {spent:.0f} s. The other parts are not all there.")
            return 0
        rows = [r for p in paths for r in json.loads(p.read_text())]
        common = [r for r in rows if not r["differ"]]
        extra = max(len(rows)-args.count_select, 0)
        drop = {r["id"] for r in common[len(common)-extra:]} if extra else set()
        rows = [r for r in rows if r["id"] not in drop]
    apart = sum(r["differ"] for r in rows)
    (OUT/f"{stem}.json").write_text(json.dumps(dict(kind=args.kind, count=len(rows), differ=apart,
                                                    needed=args.differ, positions=rows), indent=1))
    print(f"{args.kind}: {len(rows)} positions, {apart} with no common best choice, {spent:.0f} s "
          f"for this process. Saved in {OUT/f'{stem}.json'}")
    return 0


def main(argv=None):
    top = argparse.ArgumentParser(prog="python -m strength.values")
    sub = top.add_subparsers(dest="command", required=True)
    p = sub.add_parser("p2")
    p.add_argument("--street", choices=list(STREETS))
    p.add_argument("--part", type=part_of, default=(0, 1))
    p.add_argument("--only", choices=("cfr", "toy"))
    p.add_argument("--count", type=int, default=200, help="positions on each street")
    p = sub.add_parser("select")
    p.add_argument("kind", choices=list(KINDS))
    p.add_argument("--part", type=part_of, default=(0, 1))
    p.add_argument("--count", dest="count_select", type=int, default=500)
    p.add_argument("--differ", type=int, default=100)
    args = top.parse_args(argv)
    return (command_p2 if args.command == "p2" else command_select)(args)


if __name__ == "__main__":
    sys.exit(main())
