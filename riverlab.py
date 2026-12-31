"""Private local game controller. A policy receives only its acting seat's snapshot."""
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import combinations, permutations
from math import isfinite
from pathlib import Path
import random
import secrets
from threading import Lock

from pokerkit import StandardHighHand
from engine.actions import parse_action
from engine.cards import CANONICAL_DECK, SUITS
from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from learning import strategy
from learning.opponents import tendencies
from oracle.preflop_tree import PreflopTree

PREFLOP = PreflopTree()
MINRAISE = PreflopTree(Path(__file__).resolve().parent / "oracle/preflop/hu200bb_minraise_tree.json")


def fallback_reason(s):
    opening = tuple(a.token for a in s.history if a.street == 0)
    if opening[:1] == ("call",):
        return "The button called first. The strategy tables exclude this opening."
    if not s.street:
        return "The preflop table has no complete strategy for this decision."
    if opening not in strategy.POSTFLOP_POTS:
        return "The postflop model does not cover this preflop sequence."
    if any(a.street and a.tree_token is None for a in s.history):
        return "An earlier action went outside the model's betting menu."
    return "The model has no estimate for this decision."


SUIT_MAPS = tuple(str.maketrans(SUITS, "".join(order)) for order in permutations(SUITS))
EQUITY_SAMPLES = 192


def equity_cards(hole, board):
    """Normalize suit names and order within each set of visible cards."""
    if (len(hole) != 2 or len(board) not in (0, 3, 4, 5)
            or len(set((*hole, *board))) != 2 + len(board)
            or any(card not in CANONICAL_DECK for card in (*hole, *board))):
        raise ValueError("Invalid equity cards")
    return min((tuple(sorted(c.translate(table) for c in hole)),
                tuple(sorted(c.translate(table) for c in board))) for table in SUIT_MAPS)


@lru_cache(maxsize=256)
def random_hand_equity(hole, board):
    """Use only canonical visible cards. Split ties equally with one opponent."""
    known = (*hole, *board)
    deck = [c for c in CANONICAL_DECK if c not in known]
    own, public = "".join(hole), "".join(board)
    score = 0
    if len(board) == 5:
        hero = StandardHighHand.from_game(own, public)
        for a, b in combinations(deck, 2):
            other = StandardHighHand.from_game(a+b, public)
            score += (hero > other) + .5*(hero == other)
        return score / 990
    rng = random.Random("".join(known))
    for _ in range(EQUITY_SAMPLES):
        sample = rng.sample(deck, 7-len(board))
        runout = public + "".join(sample[2:])
        hero = StandardHighHand.from_game(own, runout)
        other = StandardHighHand.from_game("".join(sample[:2]), runout)
        score += (hero > other) + .5*(hero == other)
    return score / EQUITY_SAMPLES


def fallback(s):
    equity = random_hand_equity(*equity_cards(s.hole_own, s.board))
    price = s.bounds.call_add/(s.pot+s.bounds.call_add)
    aggressive = [t for t in s.legal if ":" in t]
    passive = "call" if price else "check"
    # Penalize large bets by opponents. Random-hand equity overstates the
    # strength of bluff catchers when an opponent represents a strong range.
    margin = equity - price - (0.16 if price > .3 else .08)
    fold = max(.02, min(.98, .5-4*margin)) if price else 0.
    mix = {passive:1-fold}
    if price:
        mix["fold"] = fold
    if aggressive:
        action = aggressive[0]
        amount = int(action.split(":")[1])
        risk = (amount-s.bets[s.seat])/s.pot
        threshold = .82 if risk > 2 else .62
        rate = min(.86, (.01 if risk>2 else .09)+max(0, equity-threshold)*3)
        mix[action] = rate*(1-fold)
        mix[passive] -= mix[action]
    if len(s.board) == 5:
        basis = f"Showdown equity is {equity:.1%} across all 990 possible opponent hands, weighted equally."
    else:
        basis = f"Estimated {equity:.1%} showdown equity in {EQUITY_SAMPLES} samples against a random hand."
    detail = f"{fallback_reason(s)} {basis}"
    return mix, "Equity fallback", detail


@lru_cache(maxsize=512)
def cannot_lose(hole, board):
    """No unseen two cards can beat this hand. Ties remain possible."""
    if len(board) != 5:
        raise ValueError("A complete board is required")
    public = "".join(board)
    hero = StandardHighHand.from_game("".join(hole), public)
    unseen = [c for c in CANONICAL_DECK if c not in (*hole, *board)]
    return all(hero >= StandardHighHand.from_game(a+b, public)
               for a, b in combinations(unseen, 2))


def decide(s, *, postflop=None):
    mix, source, detail = _estimate(s, postflop)
    if (s.street == 3 and s.bounds.call_add and mix.get("fold", 0) > 0
            and cannot_lose(*equity_cards(s.hole_own, s.board))):
        mix = dict(mix)
        mix["call"] = mix.get("call", 0.) + mix["fold"]
        mix["fold"] = 0.
        detail += " No possible opponent hand can win outright. The bot replaces folds with calls."
    return mix, source, detail


def _estimate(s, postflop):
    if len(s.legal)==1:
        return {s.legal[0]:1.}, "Menu", "Only one action is available in this practice menu."
    if s.street == 0:
        tokens = [a.token for a in s.history]
        table = MINRAISE if tokens[:1] == ["raise:200"] and s.stack_chips == 20000 else PREFLOP
        dist = table.strategy_for(tokens, s.hole_own, s.legal)
        if dist and abs(sum(v or 0 for v in dist.values())-1)<1e-5:
            if table is MINRAISE:
                return {k:v for k,v in dist.items() if v is not None}, "Preflop Lab 2 BB", (
                    "This table models a 200-chip opening raise at 200 big blinds. "
                    "It estimates later play and excludes opening calls.")
            return {k:v for k,v in dist.items() if v is not None}, "Preflop Lab", "The table uses 200 big blinds and excludes opening calls."
    else:
        if postflop is None:
            response = strategy.half_pot_response(s)
            if response:
                return response, "Half-pot estimate", (
                    "The model uses the actual half-pot bet and a regular raise to 2.5 times that bet. "
                    "This estimate excludes a direct all-in. No solver grade.")
        dist = (strategy.policy if postflop is None else postflop)(s)
        if dist:
            return dist, "Strategy model", "This estimate comes from the learned postflop policy. It can differ from the solver."
    return fallback(s)


def pick(mix, u):
    if not all(isfinite(p) and p>=0 for p in mix.values()) or abs(sum(mix.values())-1)>1e-5:
        raise ValueError("Invalid strategy")
    for token, prob in mix.items():
        u -= prob
        if u < 0:
            return token
    return max(mix, key=mix.get)


def custom_price(s, token):
    """Describe an actual custom wager without borrowing another action's EV."""
    if token in s.legal or s.bounds.agg_min_to is None:
        return None
    kind, total = parse_action(token)
    if kind not in ("bet", "raise", "allin") or not s.bounds.agg_min_to <= total <= s.bounds.agg_max_to:
        return None
    call = total - s.bets[1-s.seat]
    pot = s.pot + total - s.bets[s.seat]
    if call <= 0 or pot <= 0:
        return None
    candidates = [n for k, n in map(parse_action, s.legal) if k == kind]
    nearest = min(candidates, key=lambda n: abs(n-total), default=None)
    return dict(total=total, nearest=nearest, pot=pot, call=call, equity=call/(pot+call))


def explain(s, token, mix, source, detail):
    price = s.bounds.call_add
    if price:
        detail += f" Calling costs {price} into {s.pot}. Break-even equity without future bets is {price/(price+s.pot):.1%}."
    if s.street:
        category = StandardHighHand.from_game("".join(s.hole_own), "".join(s.board)).entry.label.value
        detail = f"{category}. " + detail
    custom = custom_price(s, token)
    if custom:
        context = "Custom size. No grade."
        if custom["nearest"] is not None:
            diff = custom["total"] - custom["nearest"]
            unit = "chip" if abs(diff) == 1 else "chips"
            direction = "above" if diff > 0 else "below"
            context += f" This is {abs(diff)} {unit} {direction} the nearest menu size of {custom['nearest']}."
        detail = context + " " + detail
    elif token not in mix:
        detail = "This action has no reference frequency. No grade. " + detail
    elif len(mix)>1:
        label = "The fallback rule" if source == "Equity fallback" else "The reference"
        detail += f" {label} uses this action {mix[token]:.1%} of the time."
    row = dict(seat=s.seat, street=s.street, action=token, source=source, reason=detail, mix=mix)
    if custom:
        row["custom"] = custom
    return row


@dataclass
class Match:
    seat: int
    hand: Hand
    notes: list = field(default_factory=list)
    seq: int = 0

    def step(self, action=None):
        h = self.hand
        while not h.over:
            human = h.actor == self.seat
            if human and action is None:
                break
            s = h.snapshot(h.actor)
            dist, source, detail = decide(s)
            token = action if human else pick(dist, h.rng_u())
            note = explain(s, token, dist, source, detail)
            move = h.apply(token)
            if human and ":" in token and s.bounds.agg_min_to < s.bounds.agg_max_to:
                # Public amounts only. Reviews can compare legal alternatives
                # without sending a second move or assigning unsupported EVs.
                note["sizing"] = dict(total=move.to, pot=move.pot_after,
                                      call=move.to-s.bets[1-s.seat],
                                      low=s.bounds.agg_min_to, high=s.bounds.agg_max_to,
                                      menu=[parse_action(t)[1] for t in s.legal if ":" in t])
            self.notes.append(note)
            action = None
        self.seq += 1

    def view(self):
        h = self.hand
        s = h.snapshot(self.seat)
        showdown = h.over and h.history[-1].token != "fold"
        hist = [dict(seat=a.seat,street=a.street,token=a.token,add=a.add) for a in h.history]
        notes = []
        if h.over:
            for row in self.notes:
                if not showdown and row["seat"] != self.seat:
                    # Never reveal the bot's hand class or private policy after a fold.
                    row = dict(row, mix={}, source="Hidden hand",
                               reason="No showdown. The opponent's cards and private strategy stay hidden.")
                notes.append(row)
        profit = h.payoffs()[self.seat] if h.over else 0
        pot = h.history[-1].pot_after if h.over else s.pot
        returned, returned_to = 0, None
        if h.over and not showdown:
            # Heads-up with no rake. The loser matched exactly the winner's
            # net gain. The final bet above that amount was never contested.
            matched = 2 * abs(profit)
            returned = pot - matched
            if returned:
                returned_to = 1 - h.history[-1].seat
            pot = matched
        summary = ""
        if showdown:
            def made(seat):
                return StandardHighHand.from_game("".join(h.deal.hole[seat]), "".join(h.board)).entry.label.value
            summary = f"You held {made(self.seat).lower()}. Your opponent held {made(1-self.seat).lower()}."
        return dict(showdown=summary,id=s.hand_id,seq=self.seq,seat=self.seat,hole=h.deal.hole[self.seat],
                    villain=h.deal.hole[1-self.seat] if showdown else [],board=s.board,
                    pot=pot, returned=returned, returned_to=returned_to, stacks=s.stacks,bets=s.bets,
                    street=s.street,legal=s.legal,call_add=s.bounds.call_add,
                    min_to=s.bounds.agg_min_to,max_to=s.bounds.agg_max_to,history=hist,
                    over=s.over,profit=profit,review=notes,
                    tip=tendencies(hist).replace(f"Seat {self.seat}", "You").replace(f"Seat {1-self.seat}", "Opponent") if h.over else "")


class Table:
    def __init__(self):
        self.matches = OrderedDict()
        self.lock = Lock()

    def play(self, body):
        with self.lock:
            if set(body) <= {"seat"}:
                seat = body.get("seat", secrets.randbelow(2))
                if type(seat) is not int or seat not in (0,1):
                    raise ValueError("Invalid seat")
                game = Match(seat, Hand(make_deal(secrets.randbits(64), 0), 20000, V1G))
                game.step()
                view = game.view()
                self.matches[view["id"]] = game
                if len(self.matches)>64:
                    self.matches.popitem(last=False)
                return view
            if set(body)!={"id","seq","action"} or not isinstance(body["id"],str) or type(body["seq"]) is not int:
                raise ValueError("Invalid move")
            game = self.matches.get(body["id"])
            if not game:
                raise ValueError("Hand expired. Deal a new hand.")
            if game.seq!=body["seq"] or game.hand.over:
                return game.view()  # retry after lost reply
            if not isinstance(body["action"],str):
                raise ValueError("Choose an action")
            # Play on a copy. If the bot fails after the player's move, the saved
            # hand stays as it was and the player can send the move again.
            trial = deepcopy(game)
            trial.step(body["action"])
            view = trial.view()
            self.matches[body["id"]] = trial
            self.matches.move_to_end(body["id"])
            return view
