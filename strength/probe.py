"""The weakness probe (docs/STRENGTH_TESTS.md section 6, exact rules in strength/README.md).

A "range bot" answers for every hand at once: range_mix(snapshot, holes). The probe only
asks that. It never sees the bot's cards and it works from its own Snapshot.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace
from functools import lru_cache
from itertools import combinations
import json
import math
import random
import time

import numpy as np

import riverlab
from engine.actions import parse_action
from engine.cards import CANONICAL_DECK
from engine.deal import Deal, make_deal
from engine.hand import Hand
from engine.menus import HALF_POT_LINES, V1G
from eval.hunl_progress import settle
from learning import strategy
from strength import records, stats
from strength.core import OUT, ROOT, STACK, Player, number, wager

IDS = {c: i for i, c in enumerate(CANONICAL_DECK)}
TIE = 1e-6           # values within this share of the pot are equal
RESULTS = OUT/"probe"
CFR_DATA = ROOT/"data/candidates/deep01"      # saved hands only. No candidate is loaded.


def cached(store: OrderedDict, key, make, size=64):
    """A small store of the most recent results. It only saves time."""
    if key in store:
        store.move_to_end(key)
        return store[key]
    value = store[key] = make()
    if len(store) > size:
        store.popitem(last=False)
    return value


@lru_cache(maxsize=1)
def cuda():
    from eval.cuda_equity import CudaEquity
    return CudaEquity()


def board_code(cards):
    """The board part of one card row for the GPU ranking (see CudaEquity.compare)."""
    return sum(IDS[c] << (12+6*i) for i, c in enumerate(cards))


def ids(hands):
    return np.array([[IDS[a], IDS[b]] for a, b in hands], dtype=np.int64)


# ------------------------------------------------------------------ chance to win
def win_chances(hole, board, hands) -> np.ndarray:
    """wp(h): share of wins of `hole` against each hand over all next board cards, ties one half."""
    import torch
    rank = cuda().rank
    used = [IDS[c] for c in (*hole, *board)]
    deck = [c for c in range(52) if c not in used]
    runs = list(combinations(deck, 5-len(board)))
    other = ids(hands)
    if np.isin(other, used).any():
        raise ValueError("A hand uses a probe card or a board card")
    full = np.array([[IDS[c] for c in board] + list(run) for run in runs], dtype=np.int64)
    boards = torch.as_tensor(full @ (1 << np.arange(12, 42, 6)), device="cuda")
    mine = rank(boards + IDS[hole[0]] + 64*IDS[hole[1]])
    cards = torch.as_tensor(other, device="cuda")
    theirs = rank(boards[None, :] + cards[:, 0:1] + 64*cards[:, 1:2])
    taken = torch.as_tensor([sum(1 << c for c in run) for run in runs], dtype=torch.int64, device="cuda")
    valid = (((1 << cards[:, 0]) | (1 << cards[:, 1]))[:, None] & taken[None, :]) == 0
    score = (mine > theirs).double() + .5*(mine == theirs).double()
    return ((score*valid).sum(1)/valid.sum(1)).cpu().numpy()


# ------------------------------------------------------------------ choice arithmetic
def choice_values(pot, call, weights, wp, bets=(), folds=None, can_fold=True, passive=None):
    """Chips of each choice, compared with a fold now, and the best one.

    bets: (token, a, r) in the order half pot, pot, all-in. a is what the probe adds and r is
    what a call by the bot adds. folds[token] is the bot's fold probability for each hand.
    The order of the returned dict is the order that wins a tie.
    """
    w = np.asarray(weights, dtype=float)
    if not w.sum() > 0 or (w < 0).any():
        raise ValueError("Every hand has weight 0")
    w = w/w.sum()
    wp = np.asarray(wp, dtype=float)
    values = {passive or ("call" if call else "check"): float(w @ wp)*(pot+call) - call}
    for token, a, r in bets:
        f = np.asarray(folds[token], dtype=float)
        values[token] = float(w @ (f*pot + (1-f)*(wp*(pot+a+r) - a)))
    if can_fold:
        values["fold"] = 0.
    top = max(values.values())
    best = next(t for t, v in values.items() if v >= top - TIE*pot)
    return values, best


def bet_totals(s):
    """Half pot, pot and all-in as street totals. Equal totals count once."""
    b = s.bounds
    if b.agg_min_to is None:
        return []
    own = s.bets[s.seat]
    totals = [min(max(own + b.call_add + round(x*(s.pot+b.call_add)), b.agg_min_to), b.agg_max_to)
              for x in (.5, 1)]
    return list(dict.fromkeys(totals + [b.agg_max_to]))


def p1(share: float) -> dict:
    """The small river game. The pot is 1 and the bot can bet 1.

    The bot has the best hand or a hopeless hand, one half each. It bets the best hand
    every time and `share` of the hopeless hands. The probe holds a hand between them.
    """
    prior = np.array([.5, .5])
    wp = np.array([0., 1.])                      # against the best hand, against the hopeless one
    bet = np.array([1., share])
    total = 0.
    out = {}
    for move, chance in (("bet", bet), ("check", 1-bet)):
        probability = float(prior @ chance)
        if not probability:
            continue
        weights = prior*chance                   # the same update as Probe: weight times probability
        facing = move == "bet"
        values, best = choice_values(2. if facing else 1., 1. if facing else 0, weights, wp, can_fold=facing)
        total += probability*values[best]
        out[move] = dict(probability=probability, values=values, best=best)
    return dict(share=share, win=total, moves=out)


# ------------------------------------------------------------------ range bots
class RangeBot(Player):
    """A bot that can say what it would do with every hand. Queries never change it."""

    def mixes(self, s, holes) -> list:
        """One dict {token: probability} for each hand, in the order the bot draws from."""
        raise NotImplementedError

    def range_mix(self, s, holes):
        rows = self.mixes(s, [tuple(h) for h in holes])
        tokens = list(dict.fromkeys(t for row in rows for t in row))
        matrix = np.array([[row.get(t, 0.) for t in tokens] for row in rows])
        return tokens, matrix

    def draw(self, mix, u):
        return riverlab.pick(mix, u)

    def act(self, s, u):
        return self.draw(self.mixes(s, [s.hole_own])[0], u), self.name


class RangeApp(RangeBot):
    """riverlab.decide for many hands: the same rules, grouped by board."""
    name = "app"

    def __init__(self):
        cuda()
        self.boards = OrderedDict()       # board -> what depends on hand and board only
        self.preflop = {}                 # canonical hole -> equity

    def board(self, board):
        return cached(self.boards, board, lambda: dict(equity={}, strength={}, key={}, table=None))

    # ---------------- equity against a random hand
    def sampled(self, keys) -> dict:
        """riverlab.random_hand_equity for flops, turns and preflop, all on the GPU at once."""
        rows = []
        for hole, board in keys:
            known = (*hole, *board)
            deck = [IDS[c] for c in CANONICAL_DECK if c not in known]
            rng = random.Random("".join(known))
            seen = [IDS[c] for c in board]
            for _ in range(riverlab.EQUITY_SAMPLES):
                sample = rng.sample(deck, 7-len(board))
                rows.append([IDS[hole[0]], IDS[hole[1]], sample[0], sample[1], *seen, *sample[2:]])
        signs = cuda().compare(rows).reshape(len(keys), -1)
        n = riverlab.EQUITY_SAMPLES
        return {key: (n + int(row.sum()))/(2*n) for key, row in zip(keys, signs)}

    def river(self, board):
        """Exact equity and cannot_lose for every hand on one river board."""
        import torch
        memo = self.board(board)
        if memo["table"] is None:
            hands = list(combinations([c for c in CANONICAL_DECK if c not in board], 2))
            cards = torch.as_tensor(ids(hands), device="cuda")
            rank = cuda().rank(board_code(board) + cards[:, 0] + 64*cards[:, 1])
            mask = (1 << cards[:, 0]) | (1 << cards[:, 1])
            valid = (mask[:, None] & mask[None, :]) == 0
            wins = ((rank[:, None] > rank[None, :]) & valid).sum(1)
            ties = ((rank[:, None] == rank[None, :]) & valid).sum(1)
            equity = ((wins + .5*ties.double())/valid.sum(1)).cpu().numpy()
            safe = (((rank[:, None] >= rank[None, :]) | ~valid).all(1)).cpu().numpy()
            memo["table"] = {frozenset(h): (float(e), bool(c)) for h, e, c in zip(hands, equity, safe)}
        return memo["table"]

    def equities(self, board, holes) -> np.ndarray:
        if len(board) == 5:
            table = self.river(board)
            return np.array([table[frozenset(h)][0] for h in holes])
        memo = self.board(board)
        store = self.preflop if not board else memo["equity"]
        keys = []
        for h in holes:
            key = memo["key"].get(h)
            if key is None:
                key = memo["key"][h] = riverlab.equity_cards(h, board)
            keys.append(key if board else key[0])
        missing = [k for k in dict.fromkeys(keys) if k not in store]
        if missing:
            found = self.sampled([k if board else (k, ()) for k in missing])
            for k in missing:
                store[k] = found[k if board else (k, ())]
        return np.array([store[k] for k in keys])

    # ---------------- the trained model
    @staticmethod
    @lru_cache(maxsize=1)
    def layers():
        from learning.portable import layers
        return [[(np.array(w), np.array(b)) for w, b in member] for member in layers()]

    @classmethod
    def network(cls, x, n) -> np.ndarray:
        """learning.portable.probabilities for many rows."""
        def scores(x, member):
            for i, (weights, bias) in enumerate(member):
                x = x @ weights.T + bias
                if i < 3:
                    x = x/(1 + np.exp(-x))
            return x

        pair = x[:, 17] != 0
        swapped = np.concatenate([x[:, :-10], x[:, -5:], x[:, -10:-5]], axis=1)
        flip = np.array([bool(p) and (r[-9], r[-6]) < (r[-4], r[-1]) for p, r in zip(pair, x.tolist())])
        x = np.where(flip[:, None], swapped, x)
        swapped = np.concatenate([x[:, :-10], x[:, -5:], x[:, -10:-5]], axis=1)
        base, first, second = cls.layers()
        a = scores(x, base)
        b = np.where(pair[:, None], scores(swapped, base), a)
        logits = ((a + b + scores(x, first) + scores(x, second))/4)[:, :n]
        if not np.isfinite(logits).all():
            raise ValueError("Bad network estimate")
        weights = np.exp(logits - logits.max(1, keepdims=True))
        return weights/weights.sum(1, keepdims=True)

    def model(self, s, holes):
        """The half-pot estimate or the postflop policy, or None when the backup rule plays."""
        probe = replace(s, hole_own=holes[0])
        cards = self.board(s.board)["strength"]

        def table(context):
            for h in holes:
                if h not in cards:
                    cards[h] = strategy.strength(s.board, h)
            rows = np.array([cards[h] for h in holes], dtype=float)
            return np.concatenate([np.tile(np.array(context, dtype=float), (len(holes), 1)), rows], axis=1)

        if strategy.half_pot_response(probe):
            base = HALF_POT_LINES[tuple(h.token for h in s.history[:-2])]
            raise_to = int(s.legal[2].split(":")[1])
            context = strategy.context(s.board, s.seat, base, s.pot, base//2, [0, base//2, raise_to], [0, 0])
            return s.legal[:3], self.network(table(context), 3), "Half-pot estimate"
        features = strategy.snapshot_features(probe)
        if features is None:
            return None
        context = features[:len(features) - len(strategy.strength(s.board, holes[0]))]
        return s.legal, self.network(table(context), len(s.legal)), "Strategy model"

    # ---------------- the whole decision
    def backup(self, s, holes) -> list:
        """riverlab.fallback for many hands."""
        equity = self.equities(s.board, holes)
        price = s.bounds.call_add/(s.pot+s.bounds.call_add)
        aggressive = [t for t in s.legal if ":" in t]
        passive = "call" if price else "check"
        margin = equity - price - (0.16 if price > .3 else .08)
        fold = np.clip(.5-4*margin, .02, .98) if price else np.zeros(len(holes))
        columns = {passive: 1-fold}
        if price:
            columns["fold"] = fold
        if aggressive:
            action = aggressive[0]
            risk = (int(action.split(":")[1])-s.bets[s.seat])/s.pot
            threshold = .82 if risk > 2 else .62
            rate = np.minimum(.86, (.01 if risk > 2 else .09) + np.maximum(0, equity-threshold)*3)
            columns[action] = rate*(1-fold)
            columns[passive] = columns[passive] - columns[action]
        return [dict(zip(columns, row)) for row in np.stack(list(columns.values()), axis=1).tolist()]

    def decisions(self, s, holes):
        """(mix, source) of riverlab.decide for each hand."""
        holes = [tuple(h) for h in holes]
        used = set(s.board)
        if any(len(set(h)) != 2 or used & set(h) for h in holes):
            raise ValueError("A hand uses a board card")
        if len(s.legal) == 1:
            out = [({s.legal[0]: 1.}, "Menu") for _ in holes]
        elif s.street == 0:
            out = self.opening(s, holes)
        else:
            found = self.model(s, holes)
            if found:
                tokens, matrix, source = found
                out = [(dict(zip(tokens, row)), source) for row in matrix.tolist()]
            else:
                out = [(row, "Equity fallback") for row in self.backup(s, holes)]
        if s.street == 3 and s.bounds.call_add:
            table = self.river(s.board)
            for i, (mix, source) in enumerate(out):
                if mix.get("fold", 0) > 0 and table[frozenset(holes[i])][1]:
                    mix = dict(mix)
                    mix["call"] = mix.get("call", 0.) + mix["fold"]
                    mix["fold"] = 0.
                    out[i] = mix, source
        return out

    def opening(self, s, holes):
        tokens = [a.token for a in s.history]
        table = riverlab.MINRAISE if tokens[:1] == ["raise:200"] and s.stack_chips == 20000 else riverlab.PREFLOP
        source = "Preflop Lab 2 BB" if table is riverlab.MINRAISE else "Preflop Lab"
        out, rest = [None]*len(holes), []
        for i, hole in enumerate(holes):
            dist = table.strategy_for(tokens, hole, s.legal)
            if dist and abs(sum(v or 0 for v in dist.values())-1) < 1e-5:
                out[i] = {k: v for k, v in dist.items() if v is not None}, source
            else:
                rest.append(i)
        if rest:
            for i, mix in zip(rest, self.backup(s, [holes[i] for i in rest])):
                out[i] = mix, "Equity fallback"
        return out

    def mixes(self, s, holes):
        return [mix for mix, _ in self.decisions(s, holes)]

    def act(self, s, u):
        mix, source = self.decisions(s, [s.hole_own])[0]
        return riverlab.pick(mix, u), source


class RangeCfr(RangeBot):
    """CFR-NLHE for many hands.

    Its hand enters the lookup only as the preflop class or the K=50 card group. So the
    model is asked once for each group, with one shared replay of the public hand.
    """
    name = "cfr"

    def __init__(self, cfr=None):
        from eval.hunl_rivals import Cfr
        self.cfr = cfr or Cfr()
        from src.blueprint.abstraction import EQUITY_SCHEMAS, _preflop
        if self.cfr.model.abstraction not in EQUITY_SCHEMAS:
            raise ValueError("Grouping needs a model with card buckets")
        self.preflop = _preflop
        self.buckets = OrderedDict()

    def files(self):
        from strength.opponents import CfrRival
        return CfrRival.files(self)

    def answer(self, view):
        menu, p, _, info = self.cfr.model.distribution_with_telemetry(view)
        if abs(sum(p)-1) > 1e-6 or not all(0 <= x <= 1 for x in p):
            raise ValueError("Bad CFR distribution")
        return menu, p, info["mode"]

    def decisions(self, s, holes):
        from eval.hunl_rivals import cfr_view, token
        holes = [tuple(h) for h in holes]
        view = cfr_view(replace(s, hole_own=holes[0]))
        if s.street:
            known = cached(self.buckets, s.board, dict)
            for h in holes:
                if h not in known:
                    known[h] = self.cfr.model.equity_cards.bucket(h, view.board)
            groups = [known[h] for h in holes]
        else:
            groups = [self.preflop(h) for h in holes]
        answers, out = {}, []
        for hole, group in zip(holes, groups):
            if group not in answers:
                menu, p, mode = self.answer(replace(view, hole_cards=hole))
                answers[group] = {token(s, c.action.kind.value, c.action.raise_to): prob
                                  for c, prob in zip(menu, p, strict=True)}, mode
            out.append(answers[group])
        return out

    def mixes(self, s, holes):
        return [mix for mix, _ in self.decisions(s, holes)]

    def draw(self, mix, u):
        """As eval.hunl_rivals.Cfr.act: the last choice when rounding leaves a rest."""
        for choice, p in mix.items():
            u -= p
            if u < 0:
                break
        return choice

    def act(self, s, u):
        mix, mode = self.decisions(s, [s.hole_own])[0]
        return self.draw(mix, u), mode


# ------------------------------------------------------------------ the probe
def shadow(s, hole, probe_seat):
    """The public hand again, with filler cards for the bot and for undealt cards."""
    free = [c for c in CANONICAL_DECK if c not in (*hole, *s.board)]
    other, rest = free[:2], free[2:]
    holes = (hole, other) if probe_seat == 0 else (other, hole)
    board = [*s.board, *rest[:5-len(s.board)]]
    return Hand(Deal("shadow:0", (*holes[0], *holes[1], *board)), s.stack_chips, V1G, action_key="shadow")


PUBLIC = ("seat", "hole_own", "board", "street", "pot", "stacks", "bets", "stack_chips", "history",
          "legal", "bounds", "over")


class Probe(Player):
    """Local best response: a fold, a call and three bets, then both check to the end."""
    name = "probe"

    def __init__(self, bot: RangeBot):
        self.bot = bot
        self.clear()

    def clear(self):
        self.rows, self.tables = OrderedDict(), OrderedDict()

    def start(self, seed):
        self.clear()                  # the range bot may be the one playing: leave it alone

    def query(self, snap, hole):
        """The bot's answers for all its possible hands at one state."""
        key = (tuple(h.token for h in snap.history), snap.board, hole)

        def ask():
            hands = list(combinations([c for c in CANONICAL_DECK if c not in (*hole, *snap.board)], 2))
            tokens, matrix = self.bot.range_mix(replace(snap, hole_own=()), hands)
            return {frozenset(h): i for i, h in enumerate(hands)}, list(tokens), matrix
        return cached(self.rows, key, ask)

    def column(self, snap, hole, token, holes, needed):
        """Probability of the exact token for each hand. Hands that are not needed get 0."""
        index, tokens, matrix = self.query(snap, hole)
        out = np.zeros(len(holes))
        if token in tokens:
            j = tokens.index(token)
            for i in np.flatnonzero(needed):
                out[i] = matrix[index[frozenset(holes[i])], j]
        return out

    def decision(self, s) -> dict:
        """Weights, chances, values and the chosen token. It depends on the Snapshot only."""
        hole = tuple(s.hole_own)
        holes = list(combinations([c for c in CANONICAL_DECK if c not in (*hole, *s.board)], 2))
        weights = np.ones(len(holes))
        game, past = shadow(s, hole, s.seat), []
        for item in s.history:
            if item.seat != s.seat:
                snap = game.snapshot(item.seat)
                weights = weights*self.column(snap, hole, item.token, holes, weights > 0)
                if not weights.sum() > 0:
                    raise ValueError(f"Every hand has weight 0 after {item.token}")
                weights = weights/weights.max()       # only the ratios matter
            game.apply(item.token)
            past.append(item.token)
        mine = game.snapshot(s.seat)
        if any(getattr(mine, f) != getattr(s, f) for f in PUBLIC):
            raise ValueError("The rebuilt public hand differs from the probe's Snapshot")
        passive = "check" if s.bounds.can_check else "call"
        if not s.street:
            return dict(holes=holes, weights=weights, wp=np.zeros(0), values={}, best=passive)
        wp = cached(self.tables, (hole, s.board), lambda: win_chances(hole, s.board, holes))
        bets, folds = [], {}
        for total in bet_totals(s):
            token = wager(s, total)
            after = shadow(s, hole, s.seat)
            for old in past:
                after.apply(old)
            after.apply(token)
            bets.append((token, total - s.bets[s.seat], total - s.bets[1-s.seat]))
            folds[token] = self.column(after.snapshot(1-s.seat), hole, "fold", holes, weights > 0)
        values, best = choice_values(s.pot, s.bounds.call_add, weights, wp, bets, folds,
                                     s.bounds.can_fold, passive)
        return dict(holes=holes, weights=weights, wp=wp, values=values, best=best)

    def act(self, s, u):
        if not s.street:
            return ("check" if s.bounds.can_check else "call"), "probe"
        return self.decision(s)["best"], "probe"


# ------------------------------------------------------------------ saved positions
def play_from(prefix_moves, deal, seat, probe, bot, key) -> int:
    """Play one hand from a saved public prefix. `seat` is the probe's seat. Returns its chips."""
    game = Hand(deal, STACK, V1G, action_key=key)
    for token in prefix_moves:
        game.apply(token)
    probe.start(number(key, "probe"))
    bot.start(number(key, "bot"))
    while not game.over:
        s = game.snapshot(game.actor)
        token, _ = (probe if s.seat == seat else bot).act(s, game.rng_u())
        game.apply(token)
    chips = game.payoffs()[seat]
    if sum(game.payoffs()) or settle(deal.deal_key, seat, game.canon_prefix()) != chips:
        raise RuntimeError(f"Wrong payoff for {deal.deal_key}")
    return chips


STREET_OF = {"overfold": 1, "overcall": 3}


def saved_rows():
    for folder in ("adaptive", "large"):
        for path in sorted((CFR_DATA/folder/"cfr").glob("block*.json")):
            yield from json.loads(path.read_text())["rows"]


def positions(kind: str, count: int, skip: int = 0) -> list[dict]:
    """Saved positions where the probe acts and may bet. All deals differ.

    The saved arm sat in `seat` and CFR-NLHE in the other one. So the probe takes `seat`.
    """
    street = STREET_OF[kind]
    seen, out = set(), []
    for row in saved_rows():
        if row["deal"] in seen:
            continue
        deal = make_deal(*map(int, row["deal"].split(":")))
        game = Hand(deal, STACK, V1G, action_key="positions")
        prefix = []
        for token in row["actions"].split("/"):
            if game.over:
                break
            if game.actor == row["seat"]:
                if game.street == street and game.bounds().agg_min_to is not None:
                    seen.add(row["deal"])
                    out.append(dict(deal=row["deal"], seat=row["seat"], prefix=prefix))
                    break
            elif kind == "overfold" and game.street == 1 and game.bounds().call_add:
                break       # a bot that always folds here cannot have made this move
            game.apply(token)
            prefix = [*prefix, token]
        if len(out) == skip + count:
            return out[skip:]
    raise ValueError(f"Only {max(0, len(out)-skip)} {kind} positions after skipping {skip}")


# ------------------------------------------------------------------ statistics
BLOCK = 20


def interval(chips) -> dict:
    """Mean chips per hand (equal to BB/100) with a t interval over blocks of 20 positions."""
    means = np.array([np.mean(chips[i:i+BLOCK]) for i in range(0, len(chips)-BLOCK+1, BLOCK)])
    if len(means) < 2:
        raise ValueError("Need at least 2 blocks")
    out = stats.interval(means)
    return dict(blocks=out["n"], mean=out["mean"], low=out["low"], high=out["high"], sd=out["sd"])


def needed_positions(pilot: dict) -> int | None:
    """Positions for a 90% chance of a lower limit above 0, if the pilot's mean is true."""
    if pilot["mean"] <= 0:
        return None
    blocks = 2
    for _ in range(100):
        again = max(2, math.ceil(((stats.t_critical(blocks-1)+1.2816)*pilot["sd"]/pilot["mean"])**2))
        if again == blocks:
            break
        blocks = again
    return BLOCK*max(blocks, 2)


# ------------------------------------------------------------------ long runs
_worker = None


def load_bots(kind, share):
    global _worker
    records.start()
    from strength.leaks import Leaky, leak_script
    normal = RangeCfr()
    planted = Leaky(normal, kind, share)
    _worker = dict(script=leak_script(kind), normal=(Probe(normal), normal), planted=(Probe(planted), planted))


def play_part(items):
    """One worker's positions, with the hash of every project file that it used."""
    rows = [play_position(item) for item in items]
    made = records.manifest(dict(bot=_worker["normal"][1]), exclude=[RESULTS])
    altered = records.recheck()
    if altered:
        raise RuntimeError(f"File changed during the run: {', '.join(altered[:5])}")
    return rows, made


def play_position(item):
    deal = make_deal(*map(int, item["deal"].split(":")))
    seat, prefix = item["seat"], item["prefix"]
    key = f"probe|{item['kind']}|{item['deal']}|{seat}"       # the same draws for every bot
    row = dict(item)
    for bot_name in ("normal", "planted"):
        probe, bot = _worker[bot_name]
        row[bot_name] = play_from(prefix, deal, seat, probe, bot, key)
        row[f"script_{bot_name}"] = play_from(prefix, deal, seat, _worker["script"], bot, key)
    return row


def leak_run(name, kind, share, count, skip, workers):
    records.start()
    picked = [dict(p, kind=kind) for p in positions(kind, count, skip)]
    parts = [picked[i:i+BLOCK] for i in range(0, count, BLOCK)]
    if workers > 1:
        from multiprocessing import get_context
        with get_context("spawn").Pool(workers, load_bots, (kind, share)) as pool:
            done = pool.map(play_part, parts, chunksize=1)
    else:
        load_bots(kind, share)
        done = [play_part(p) for p in parts]
    rows, files = [r for part, _ in done for r in part], records.manifest(exclude=[RESULTS])["files"]
    for _, made in done:
        if made["versions"] != done[0][1]["versions"]:
            raise RuntimeError("The workers have other library versions")
        for path, value in made["files"].items():
            if files.setdefault(path, value) != value:
                raise RuntimeError(f"The workers used different versions of {path}")
    label = f"{name}-{kind}-{int(share*100)}-{skip}-{count}"
    result = dict(test=name, kind=kind, share=share, count=count, skip=skip, files=dict(sorted(files.items())),
                  versions=done[0][1]["versions"], rows=rows)
    save(label, result)                       # the hands are safe before any calculation
    gain = interval([r["planted"]-r["normal"] for r in rows])
    result = dict(gain=gain, normal=interval([r["normal"] for r in rows]),
                  planted=interval([r["planted"] for r in rows]),
                  script_gain=interval([r["script_planted"]-r["script_normal"] for r in rows]),
                  needed_positions=needed_positions(gain), passed=gain["low"] > 0, **result)
    save(label, result)
    return {k: v for k, v in result.items() if k not in ("rows", "files")}


def right_moves(kind, bot, count=500, differ=100) -> dict:
    """The probe must make a best choice at each position that strength/values.py selected."""
    records.start()
    from strength.leaks import Leaky
    chosen = json.loads((RESULTS/f"leak_positions_{kind}.json").read_text())
    players = dict(normal=Probe(bot), planted=Probe(Leaky(bot, kind, 1.)))
    wrong, done, worst = [], 0, 0.
    for item in chosen["positions"]:
        game = Hand(make_deal(*map(int, item["deal"].split(":"))), STACK, V1G, action_key="moves")
        for token in filter(None, item["actions"].split("/")):
            game.apply(token)
        s = game.snapshot(item["seat"])
        for name, probe in players.items():
            got = probe.decision(s)
            theirs = item[f"{name}_values"]
            worst = max([worst] + [abs(got["values"][t]-x)/s.pot for t, x in theirs.items()])
            if got["best"] not in item[name] or set(got["values"]) != set(theirs):
                wrong.append(dict(id=item["id"], bot=name, probe=got["best"], best=item[name]))
            done += 1
    different = {p["id"] for p in chosen["positions"] if not set(p["normal"]) & set(p["planted"])}
    ids_, made = {p["id"] for p in chosen["positions"]}, records.manifest(dict(bot=bot), exclude=[RESULTS])
    return dict(kind=kind, positions=len(ids_), decisions=done, differ=len(different), wrong=wrong,
                worst_value_gap=worst, files=made["files"],
                passed=len(ids_) == count and done == 2*count and len(different) >= differ and not wrong)


def save(name, result):
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS/f"{name}.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result, indent=1))
    temp.replace(path)
    print("Saved", path)


# ------------------------------------------------------------------ equality with the normal bot
def random_states(seed: int):
    """Public states from random hands, with menu moves and other legal sizes."""
    rng = random.Random(seed)
    index = 0
    while True:
        game = Hand(make_deal(number("probe-states", seed), index), STACK, V1G, action_key="states")
        index += 1
        if rng.random() < .7:                      # most hands go to a flop that the model knows
            for token in (("raise:250", "call"), ("raise:250", "raise:875", "call"))[rng.random() < .3]:
                game.apply(token)
        while not game.over:
            s = game.snapshot(game.actor)
            yield s
            roll, b = rng.random(), s.bounds
            passive = "check" if b.can_check else "call"
            if roll < .55:
                token = passive
            elif roll < .60 and b.can_fold:
                token = "fold"
            elif roll < .88:
                token = rng.choice([t for t in s.legal if t != "fold"])
            elif b.agg_min_to is not None:
                size = round(s.pot*rng.choice((.2, .4, .5, .75, 1, 1.5)))
                total = min(max(s.bets[s.seat] + b.call_add + size, b.agg_min_to), b.agg_max_to)
                if rng.random() < .05:
                    total = b.agg_max_to
                token = wager(s, total)
            else:
                token = passive
            game.apply(token)


def reference(kind, bot):
    """The normal path for one hand, as (function giving (mix, source), function to close it)."""
    if kind == "app":
        from strength import bots
        app = bots.make("app")        # riverlab.decide, with CudaEquity for the hand comparisons
        return app.mix, app.close

    def cfr_answer(s):
        from eval.hunl_rivals import cfr_view, token
        menu, p, _, info = bot.cfr.model.distribution_with_telemetry(cfr_view(s))
        return {token(s, c.action.kind.value, c.action.raise_to): x for c, x in zip(menu, p, strict=True)}, info["mode"]
    return cfr_answer, lambda: None


def same_answers(used, fresh, snapshots, holes=4) -> int:
    """Queries must not change a bot. Ask `used` many questions, then compare it with `fresh`.

    Returns how many states gave a different answer. `fresh` can be the same object, but
    then only its second answer is compared with its first one.
    """
    rng = random.Random(number("probe-memory"))
    asked = []
    for s in snapshots:
        free = [c for c in CANONICAL_DECK if c not in (*s.board, *s.hole_own)]
        hands = [s.hole_own] + [tuple(rng.sample(free, 2)) for _ in range(holes-1)]
        asked.append((s, hands, used.range_mix(s, hands)))
    different = 0
    for s, hands, first in reversed(asked):
        again, other = used.range_mix(s, hands), fresh.range_mix(s, hands)
        moves = [used.act(s, u)[0] != fresh.act(s, u)[0] for u in (0, .37, .999)]
        different += any(moves) or any(
            first[0] != x[0] or not np.array_equal(first[1], x[1]) for x in (again, other))
    return different


def equality(kind, bot, count, seed=0, others=6, seconds=1e9, answer=None) -> dict:
    """Compare range_mix for several hands with the normal bot, one decision per state."""
    normal, close = (answer, lambda: None) if answer else reference(kind, bot)
    rng = random.Random(number("probe-equal", seed))
    counts, worst, different, done, rows, begin = {}, 0., 0, 0, 0, time.perf_counter()
    states = random_states(seed)
    try:
        while done < count and time.perf_counter()-begin < seconds:
            s = next(states)
            free = [c for c in CANONICAL_DECK if c not in (*s.board, *s.hole_own)]
            holes = [s.hole_own] + [tuple(rng.sample(free, 2)) for _ in range(others)]
            tokens, matrix = bot.range_mix(replace(s, hole_own=()), holes)
            for hole, row in zip(holes, matrix):
                mix, source = normal(replace(s, hole_own=hole))
                gap = max(abs(mix.get(t, 0.) - p) for t, p in zip(tokens, row))
                gap = max([gap] + [abs(p) for t, p in mix.items() if t not in tokens])
                worst = max(worst, float(gap))
                different += bool(gap > 1e-6)
                rows += 1
                label = f"{s.street}|{source}"
                counts[label] = counts.get(label, 0) + 1
            off = any(a.street and a.tree_token is None for a in s.history)
            counts["off menu"] = counts.get("off menu", 0) + off
            if kind == "app" and s.street == 3 and s.bounds.call_add and cuda().cannot_lose(
                    *riverlab.equity_cards(s.hole_own, s.board)):
                counts["cannot lose"] = counts.get("cannot lose", 0) + 1
            done += 1
    finally:
        close()
    return dict(kind=kind, seed=seed, decisions=done, rows=rows, different=different, worst=worst,
                counts=dict(sorted(counts.items())), seconds=round(time.perf_counter()-begin, 1))


def speed(kind, bot, hands, seed=0, seconds=80) -> dict:
    """Time probe decisions in real play against the bot."""
    probe = Probe(bot)
    times = {1: [], 2: [], 3: []}
    begin = time.perf_counter()
    played = 0
    bot.start(number("probe-speed", seed))
    while played < hands and time.perf_counter()-begin < seconds:
        deal = make_deal(number("probe-speed", seed), played)
        game = Hand(deal, STACK, V1G, action_key=f"speed|{kind}|{seed}|{played}")
        seat = played % 2
        probe.start(0)
        while not game.over:
            s = game.snapshot(game.actor)
            if s.seat == seat:
                start = time.perf_counter()
                token, _ = probe.act(s, game.rng_u())
                if s.street:
                    times[s.street].append(time.perf_counter()-start)
            else:
                token, _ = bot.act(s, game.rng_u())
            game.apply(token)
        played += 1
    every = [t for rows in times.values() for t in rows]
    report = {name: dict(decisions=len(rows), mean=round(float(np.mean(rows)), 3), max=round(max(rows), 3))
              for name, rows in zip(("flop", "turn", "river"), times.values()) if rows}
    return dict(kind=kind, seed=seed, hands=played, decisions=len(every),
                mean=round(float(np.mean(every)), 3) if every else None, streets=report)


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(prog="python -m strength.probe")
    parser.add_argument("test", choices=("speed", "equal", "p1", "moves", "p3", "p4", "p5"))
    parser.add_argument("--bot", choices=("app", "cfr"), default="app", help="speed and equal")
    parser.add_argument("--hands", type=int, default=100)
    parser.add_argument("--count", type=int, default=2000, help="decisions (equal) or positions (p3 to p5)")
    parser.add_argument("--skip", type=int, default=260, help="pilot: --skip 0 --count 200; main run: after position 259")
    parser.add_argument("--kind", choices=tuple(STREET_OF), help="moves and p5")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--seconds", type=float, default=1e9)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    if args.test == "p1":
        result = dict(normal=p1(.5), leak=p1(1.), small=p1(.625))
        result["passed"] = abs(result["normal"]["win"]-.25) <= .001 and abs(result["leak"]["win"]-.5) <= .001
        save("p1", result)
    elif args.test == "moves":
        result = right_moves(args.kind, RangeCfr())
        save(f"moves-{args.kind}", result)
    elif args.test in ("speed", "equal"):
        bot = RangeApp() if args.bot == "app" else RangeCfr()
        if args.test == "speed":
            result = speed(args.bot, bot, args.hands, args.seed, min(args.seconds, 1e9))
        else:
            result = equality(args.bot, bot, args.count, args.seed, seconds=args.seconds)
        save(f"{args.test}-{args.bot}-{args.seed}", result)
    else:
        kinds = dict(p3=("overfold",), p4=("overcall",), p5=(args.kind,) if args.kind else tuple(STREET_OF))[args.test]
        share = .25 if args.test == "p5" else 1.
        result = [leak_run(args.test, k, share, args.count, args.skip, args.workers) for k in kinds]
    print(json.dumps({k: v for k, v in result.items() if k != "files"} if isinstance(result, dict) else result, indent=1))


if __name__ == "__main__":
    main()
