"""After a hand: grade each of one player's decisions, with its cost and a reason built only from computed numbers.

    grades = Reviewer(client, library).review(hand, seat)

The cost of an action is the solver's best EV with this hand minus the EV of what was played. How far to trust it:

  solved     the flop was read from a real solution, or this is preflop: called a mistake, with its price
  estimate   turn or river after a flop without a solution. The ranges come from the flop stand-in, and eval/standin.py
             and docs/STATUS.md show that is too rough to call something a mistake: only "possible mistake"
  none       a flop without a solution (every limped pot, so far) and lines beyond the preflop tree: not graded

Limps, and everything before the flop after one, are graded in the game where the button may limp, with a higher bar.

Preflop EVs come from the solver's model of play after the flop. Where solved flops gave the real value of a call
(eval/preflop_prices.py), that decides between calling and folding, as it does for the bot; a call and a raise are still compared within the model,
because its error is on both sides there. Actions the solution almost never takes
(mostly all-in raises) have no price, because the solver never learnt the replies to them. After the flop the same goes for
a bet or raise made with under USED of the range: it is still called a mistake if it loses far more than those replies are off.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace

import numpy as np

from engine.cards import card_id
from engine.evaluator import category, strengths
from engine.hand import STREET_NAMES, Hand, Snapshot
from oracle.checkdown import find_action
from oracle.pfs_client import SolverError

from .preflop import Preflop, class_of, limp_tree
from .solverbot import SolverBot

MIN_COST = 30               # chips; solverbot_mvp.md section 7: 0.3 bb or twice the solve's own error, whichever is larger
MIN_COST_ESTIMATE = 100
MIN_COST_LIMPED = 30        # how much a limp is worth depends more on the model of play after the flop
MIN_COST_PREFLOP = 10       # repeat solves agree on opens, calls and 3-bets to about this much
NEVER, RARE = 0.02, 0.10    # how often the solver takes an action; above RARE it is never a mistake, whatever the EV noise says
USED = 0.005                # replies to a bet or raise made less often than this are off by a bb or more, above it by about 0.1 bb
CLOSE_SIZE = 1.5            # a bet this many times larger or smaller than the nearest solved size is not graded by it
MADE = ("no pair", "a pair", "two pair", "three of a kind", "a straight", "a flush", "a full house", "four of a kind", "a straight flush")


@dataclass(frozen=True)
class Grade:
    step: int                               # index in the hand's history
    street: str
    token: str                              # what was played
    verdict: str                            # good | rare | mistake | possible | ungraded
    trust: str                              # solved | estimate | none
    cost: int | None = None                 # chips
    best: str | None = None
    why: str = ""
    options: tuple[tuple[str, float, int | None], ...] = ()     # (action, how often the solver takes it, EV in chips)

    def as_dict(self) -> dict:
        return asdict(self)


class Reviewer(SolverBot):
    """Follows the hand exactly as the bot would in that seat, so it never sees the opponent's cards."""

    def review(self, hand: Hand, seat: int) -> list[Grade]:
        replay = Hand(hand.deal, hand.stack_chips, hand.menu, hand_id=f"review-{hand.hand_id}")
        out = []
        self._flop_solved = True
        for step, h in enumerate(hand.history):
            if h.seat == seat:
                snap = replay.snapshot(seat)
                out.append(self._grade(snap, step, h.token))
            replay.apply(h.token)
        self._drop_model()
        return out

    def _grade(self, snap: Snapshot, step: int, token: str) -> Grade:
        d = self.act(snap)
        g = Grade(step, STREET_NAMES[snap.street], token, "ungraded", "none")
        if snap.street == 0:
            return self._grade_preflop(snap, g, d)
        if snap.street == 1 and d.source != "library":
            self._flop_solved = False
            return replace(g, why="There is no solution for this flop line yet, so it is not graded.")
        if d.source == "solver" and d.evs is None:
            self._solve_from_here()         # this hand would not have played this way: put it here by force
        if d.source not in ("library", "solver") or self._source != d.source:
            return replace(g, why="The solver has no answer for this spot.")
        try:
            return self._grade_solved(snap, g)
        except SolverError as e:
            return replace(g, why=f"The solver could not grade this ({e.code}).")

    def _narrow(self, h) -> None:
        super()._narrow(h)
        if h.street == 1 and self._source != "library":
            self._flop_solved = False

    def _solve_from_here(self) -> None:
        self._drop_model()
        self._forced, self._path = len(self._raw), list(self._raw)
        self._ensure_model()

    # ---------------------------------------------------------------- preflop
    def _grade_preflop(self, snap: Snapshot, g: Grade, d) -> Grade:
        if d.source != "preflop":
            return replace(g, why="The preflop solution does not cover this line, so it is not graded.")
        limp = not self._pre.played and _to(g.token) is None and g.token != "fold"
        pre = Preflop(limp_tree()) if limp else self._pre
        toks, freqs = pre.play(snap.seat, class_of(snap.hole_own))
        i, amt = find_action(toks, g.token), _to(g.token)
        note = ""
        if i is None:
            sizes = [k for k, t in enumerate(toks) if t.startswith("raise")]
            if not sizes:
                return replace(g, why="The preflop solution has no raise here, so this is not graded.")
            i = min(sizes, key=lambda k: abs(_to(toks[k]) - amt))
            if not _close(_to(toks[i]), amt):
                return replace(g, why=f"The nearest size in the preflop solution is {_to(toks[i]):,}, too far from yours to grade it.")
            note = f" Your size is judged as {say(toks[i])}, the nearest one in the solution."
        p, j = float(freqs[i]), int(np.argmax(freqs))
        verdict = "mistake" if p < NEVER else "rare" if p < RARE else "good"
        evs, exact, real = pre.values(class_of(snap.hole_own), _close) or ({}, True, None)
        played, known = toks[i], {t: e for t, e in evs.items() if e is not None}
        mine, floor, measured = known.get(played), MIN_COST_LIMPED if limp or self._pre.limped else MIN_COST_PREFLOP, False
        cost, best = None, toks[j]
        if mine is not None:
            top = max(known, key=known.get)
            if real and played in ("fold", "call"):         # one of these two against the other: the measured value decides
                other = "call" if played == "fold" else "fold"
                pair = {"fold": 0.0, "call": real[0]}
                raises = {t: e for t, e in known.items() if ":" in t}
                up = max(raises, key=raises.get) if raises else None
                # after a fold the better action is the one the model prefers; its price is then the measured one if it is a call
                if up is None or (top != up if played == "fold" else pair[other] - pair[played] >= raises[up] - mine):
                    top, measured, floor = other, True, max(floor, real[1])
                    known = known | pair
                    mine = known[played]
                else:
                    top = up
            cost = 0 if verdict == "good" else max(0, round(known[top] - mine))
            if verdict == "mistake":
                if cost < floor:
                    verdict = "rare"
                else:
                    best = top
        options = tuple((t, float(f), round(known[t]) if t in known else None) for t, f in zip(toks, freqs))
        why = "" if verdict == "good" else f"With this hand the solution {_does(toks[j])} {_pct(freqs[j])} of the time and {_does(toks[i])} {_pct(p)}."
        if verdict != "good":
            if mine is None:
                why += " It has no reliable price for this."
            elif measured and cost < floor:
                why += f" But on solved flops calling earns about {_bb(known['call'])}, so " + (
                    "folding gives up nothing." if played == "fold" and known["call"] <= 0 else "the two are about equal.")
            elif cost < floor:
                why += f" The difference is under {_bb(floor)}."
            elif measured:
                why += f" On solved flops calling earns about {_bb(known['call'])} from here; folding earns 0.0 bb."
            else:
                why += f" {say(top).capitalize()} earns about {_bb(known[top])} from here; {say(toks[i])} earns {_bb(mine)}."
            if mine is not None and not exact:
                why += " Priced as if the earlier raises had the solution's sizes."
        return replace(g, verdict=verdict, trust="solved", cost=cost, best=best, why=(why + note).strip(), options=options)

    # ---------------------------------------------------------------- postflop
    def _grade_solved(self, snap: Snapshot, g: Grade) -> Grade:
        solve, node = self._model, self._model.node(self._path)
        i, own, note = find_action(node.actions, g.token), None, ""
        try:
            if i is None:
                if self._source == "library":
                    if not any(":" in t for t in node.actions):
                        return replace(g, why=f"The solution never {'raises' if max(snap.bets) else 'bets'} here, so this is not graded.")
                    i = self._nearest(node, g.token)
                    if not _close(_to(node.actions[i]), _to(g.token)):
                        return replace(g, why=f"The nearest size in the solution is {_to(node.actions[i]):,}, too far from yours to grade it.")
                    note = f" Your size is judged as {say(node.actions[i])}, the nearest one in the solution."
                else:                       # solve the street again with this size as one more option
                    solve = own = self._with_size(snap, g.token)
                    node = solve.node(self._path)
                    i = self._nearest(node, g.token)
                    if abs(_to(node.actions[i]) - _to(g.token)) > 0.02 * _to(g.token):      # the solver rounds a near-shove up
                        note = f" Your size is judged as {say(node.actions[i])}."
            v = node.hand(snap.hole_own)
            if v.evs is None:
                return replace(g, why="The solver's opponent never gets here, so this is not graded.")
            best = int(np.argmax(v.evs))
            cost = max(0, round(v.evs[best] - v.evs[i]))
            floor = max(MIN_COST, 2 * solve.exploitability_pct / 100 * self._pot)
            if v.freqs[i] >= RARE:
                cost = 0                    # part of the solver's own mix: its EVs differ only by solving error
            if self._flop_solved:
                trust, verdict = "solved", "mistake" if cost > floor else "good"
            else:
                trust, verdict = "estimate", "possible" if cost > max(floor, MIN_COST_ESTIMATE) else "good"
            thin = ":" in node.actions[i] and v.freqs[i] < RARE and self._usage(node, i) < USED
            error = self._reply_error(solve, node.actions[i]) if thin else 0.0
            if thin and (verdict != "good" or error > floor):       # even a small cost means nothing if the replies are wrong
                verdict = "mistake" if verdict == "mistake" and cost > floor + 3 * error else "possible"
            else:
                thin = False
            why = self._why(snap, solve, node, v, i, best, thin) if verdict != "good" else ""
            evs = [round(e) for e in v.evs]
            if thin:
                cost, evs[i] = None, None
            return replace(g, verdict=verdict, trust=trust, cost=cost, best=node.actions[best], why=(why + note).strip(),
                           options=tuple((t, float(f), e) for t, f, e in zip(node.actions, v.freqs, evs)))
        finally:
            if own is not None:
                own.release()

    @staticmethod
    def _usage(node, i: int) -> float:
        """Share of the player's whole range that takes action i."""
        w = np.array(node._d["seats"][node.player]["matchups"])
        return float((w * node.strategy(i)[node._d["seats"][node.player]["combos"]]).sum() / w.sum()) if w.sum() > 0 else 0.0

    def _reply_error(self, solve, tok: str) -> float:
        """Chips the opponent's range loses on average by the solve's own reply to this bet: large if it was never learnt."""
        try:
            n = solve.node([*self._path, tok])
        except SolverError:
            return float("inf")
        w = np.array(n._d["seats"][n.player]["matchups"])
        if w.sum() <= 0:
            return float("inf")
        ev, mix = np.array(n._d["action_ev"]), np.array(n._d["strategy"])
        return float((w * (ev.max(0) - (mix * ev).sum(0))).sum() / w.sum())

    @staticmethod
    def _nearest(node, token: str) -> int:
        sizes = [k for k, t in enumerate(node.actions) if ":" in t]
        if not sizes:
            raise SolverError("E_NOT_IN_TREE", "the solution has no bet here")
        return min(sizes, key=lambda k: abs(_to(node.actions[k]) - _to(token)))

    def _with_size(self, snap: Snapshot, token: str):
        to, faced = _to(token), max(snap.bets)
        name = ("turn" if snap.street == 2 else "river") + ("_raise" if faced else "_bet")
        extra = "a" if token.startswith("allin") else f"{to / faced:.5f}x" if faced else f"{100 * to / self._pot:.4f}%"
        sizes = replace(self.sizes, **{name: f"{getattr(self.sizes, name)}, {extra}"})
        return self.client.solve(replace(self._spot, sizes=sizes), target_pct=self.target_pct, time_limit_s=self.time_limit_s)

    # ---------------------------------------------------------------- the reason
    def _why(self, snap: Snapshot, solve, node, v, i: int, best: int, thin: bool = False) -> str:
        """Every number is read from the solve; a comparison is only worded after it has been computed."""
        mine, top = node.actions[i], node.actions[best]
        board = [card_id(c) for c in snap.board]
        made = _made([*board, *(card_id(c) for c in snap.hole_own)])
        have = MADE[made] if made > _made(board) or not made else "nothing better than the board"
        out = [f"You had {have} and {_pct(v.equity)} equity against their range."]
        call = snap.bounds.call_add
        if call and "fold" in (mine, top) or (mine == "call" and call):
            need = call / (snap.pot + call)
            out.append(f"Calling {call:,} into {snap.pot:,} needs {_pct(need)}, so you had {'enough' if v.equity >= need else 'too little'}"
                       f"{'' if snap.street == 3 else ' before counting later bets'}.")
        for tok, who in ((mine, "your"), (top, "a")):
            if ":" in tok and not (thin and who == "your"):
                r = self._reply(solve, tok)
                if r is not None:
                    kind = "raise" if max(snap.bets) else "bet"
                    text = f"They fold {_pct(r)} of the time to {who} {kind} {'to' if kind == 'raise' else 'of'} {_to(tok):,}"
                    if who == "your" and v.equity < 0.5:
                        risk = _to(tok) - snap.bets[snap.seat]
                        be = risk / (snap.pot + risk)
                        text += f"; a bluff with no equity needs {_pct(be)}"
                    out.append(text + ".")
        if thin:
            out.append(f"{say(top).capitalize()} earns {_bb(v.evs[best])} from here. The solution almost never plays {say(mine)}, so that has no reliable price.")
        else:
            out.append(f"{say(top).capitalize()} earns {_bb(v.evs[best])} from here; {say(mine)} earns {_bb(v.evs[i])}.")
        return " ".join(out)

    def _reply(self, solve, tok: str) -> float | None:
        """How often the opponent's whole range folds to this bet."""
        try:
            n = solve.node([*self._path, tok])
            if n.kind != "action" or "fold" not in n.actions:
                return None
            r = n.range(n.player)
            return float((r * n.strategy(n.actions.index("fold"))).sum() / r.sum()) if r.sum() > 0 else None
        except SolverError:
            return None


def _made(cards: list[int]) -> int:
    """Hand category from two hole cards (last) and three to five board cards."""
    ranks = sorted((c // 4 for c in cards), reverse=True)
    if len(cards) == 7:
        return category(int(strengths(np.array([cards[:5]]), np.array([sorted(cards[5:])]))[0, 0]))
    counts = sorted((ranks.count(r) for r in set(ranks)), reverse=True)
    suits = [[c // 4 for c in cards if c % 4 == s] for s in range(4)]
    straight = lambda rs: any(set(range(h - 4, h + 1)) <= set(rs) | ({-1} if 12 in rs else set()) for h in range(3, 13))
    if any(len(s) >= 5 and straight(s) for s in suits):
        return 8
    if counts[0] == 4:
        return 7
    if counts[0] == 3 and len(counts) > 1 and counts[1] >= 2:
        return 6
    if any(len(s) >= 5 for s in suits):
        return 5
    if straight(ranks):
        return 4
    return 3 if counts[0] == 3 else 2 if counts[:2] == [2, 2] else 1 if counts[0] == 2 else 0


def _close(a: int, b: int) -> bool:
    return max(a, b) <= CLOSE_SIZE * min(a, b)


def _to(token: str) -> int | None:
    return int(token.partition(":")[2]) if ":" in token else None


def say(token: str) -> str:
    kind, _, to = token.partition(":")
    names = {"fold": "folding", "check": "checking", "call": "calling", "bet": f"betting {int(to or 0):,}",
             "raise": f"raising to {int(to or 0):,}", "allin": "going all-in"}
    return names[kind]


def _does(token: str) -> str:
    kind, _, to = token.partition(":")
    return {"fold": "folds", "check": "checks", "call": "calls", "raise": f"raises to {int(to or 0):,}", "allin": "goes all-in"}[kind]


def _pct(x: float) -> str:
    return "under 1%" if 0 < x < 0.005 else f"{x:.0%}"


def _bb(chips: float) -> str:
    return f"{chips / 100:.1f} bb".replace("-0.0", "0.0")
