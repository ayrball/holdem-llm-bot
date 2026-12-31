"""SolverBot: plays complete heads-up hands and tracks both players' ranges through every action.

    bot = SolverBot(client)                 # one client can serve several bots, one after another
    d = bot.act(hand.snapshot(hand.actor))
    hand.apply(d.token)

Preflop comes from the solved tree (agent/preflop.py). Each postflop street is solved from the ranges that reach it:
flops from a precomputed library if it has the spot, else the check-down stand-in (oracle/checkdown.py); turns and
rivers by the Rust solver. After every action the acting player's range is multiplied by how often the solver takes that
action with each hand. A bet size that is not in the solved tree narrows the range as a blend of the two nearest sizes,
then the street is solved again with the real size (action_translation.md 6 and 7).

If a solve fails the check-down solver takes over, and if that fails too the bot compares equity with pot odds, so it
always answers. BotDecision.source says which one was used.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from engine.cards import card_id, combo_index
from engine.evaluator import COMBOS, equity_vs_range
from engine.hand import HistoryItem, Snapshot
from oracle.checkdown import CheckdownSolve, find_action
from oracle.pfs_client import HERO_FLOOR, NodeView, PfsClient, Sizes, SolverError, Spot, draw_action, prepare_range

from .preflop import MIN_MASS, STACK, Preflop, class_of, harmonic

PRUNE = 0.003               # combos below this share of the heaviest one are left out of a solve
BOARD_CARDS = (0, 3, 4, 5)


@dataclass(frozen=True)
class BotDecision:
    token: str
    source: str                             # preflop | library | checkdown | solver | equity
    actions: tuple[str, ...] = ()
    freqs: tuple[float, ...] = ()
    evs: tuple[float, ...] | None = None    # chips, fold = 0
    equity: float | None = None
    status: str = ""
    exploitability_pct: float | None = None
    solve_ms: int = 0
    errors: tuple[str, ...] = ()            # solver failures met on the way to this decision


class SolverBot:
    name = "solverbot"

    def __init__(self, client: PfsClient, *, target_pct: float = 0.5, time_limit_s: float = 10.0, library=None,
                 sizes: Sizes = Sizes()):
        self.client, self.target_pct, self.time_limit_s = client, target_pct, time_limit_s
        self.library, self.sizes = library, sizes
        self._key = None
        self._model = None

    # ---------------------------------------------------------------- public
    def act(self, snap: Snapshot) -> BotDecision:
        if not snap.legal:
            raise ValueError(f"seat {snap.seat} is not to act")
        self.observe(snap)
        d = self._preflop(snap) if snap.street == 0 else self._postflop(snap)
        self._errors = []
        return d

    def observe(self, snap: Snapshot) -> None:
        """Catch up with the hand. Call it while the opponent thinks and the next decision is mostly solved already."""
        key = (snap.hand_id, snap.deal_key, snap.seat, snap.hole_own)
        if key != self._key or snap.history[:len(self._seen)] != tuple(self._seen):
            self._new_hand(snap, key)
        self._all_cards = snap.board
        for h in snap.history[len(self._seen):]:
            self._start_street(h.street)
            self._apply(h)
            self._seen.append(h)
        self._start_street(snap.street)
        if snap.street and min(snap.stacks) > 0:
            self._ensure_model()

    def ranges(self) -> tuple[np.ndarray, np.ndarray]:
        """Both tracked ranges, big blind first (weights relative to the start of the hand or street)."""
        r = self._pre.reach if self._street == 0 else self._reach
        return r[0].copy(), r[1].copy()

    # ---------------------------------------------------------------- following the hand
    def _new_hand(self, snap: Snapshot, key) -> None:
        if snap.stack_chips != STACK:
            raise ValueError(f"the preflop solution is for {STACK}-chip stacks, not {snap.stack_chips}")
        self._drop_model()
        self._key, self._seat, self._hole = key, snap.seat, snap.hole_own
        self._hero = combo_index(card_id(snap.hole_own[0]), card_id(snap.hole_own[1]))
        self._seen: list[HistoryItem] = []
        self._errors: list[str] = []
        self._pre = Preflop()
        self._reach: list[np.ndarray] = []
        self._street, self._pot, self._bets = 0, 0, [100, 50]
        self._raw: list[str] = []           # this street's real actions
        self._path: list[str] = []          # the same line in the solved tree
        self._forced = 0                    # how many of them the current solve was forced to contain
        self._tree_line = True              # every action so far is one the flop library can contain

    def _start_street(self, street: int) -> None:
        if street > self._street and self._street == 0:
            self._reach = list(self._pre.reach)
        while self._street < street:
            self._street += 1
            self._drop_model()
            self._pot += sum(self._bets)
            self._bets, self._raw, self._path, self._forced = [0, 0], [], [], 0

    @property
    def _board(self) -> tuple[str, ...]:
        """The board of the street being followed (the snapshot may be a street ahead)."""
        return self._all_cards[:BOARD_CARDS[self._street]]

    def _apply(self, h: HistoryItem) -> None:
        if h.street == 0:
            self._pre.apply(h.seat, h.token)
        elif h.token != "fold":
            self._narrow(h)
        self._raw.append(h.token)
        self._bets[h.seat] += h.add

    def _narrow(self, h: HistoryItem) -> None:
        """Update the acting player's range, and move along the solved tree or leave it."""
        self._ensure_model()
        try:
            node = self._model.node(self._path) if self._model else None
        except SolverError as e:
            self._errors.append(str(e))
            node = None
        if node is None:                    # nothing to learn from this action; solve afresh from after it
            self._leave_tree(h)
            return
        weights, on_tree = self._read(node, h)
        factor = sum(w * node.strategy(i) for i, w in weights.items())
        new = self._reach[h.seat] * factor
        informative = new.sum() >= MIN_MASS * self._reach[h.seat].sum()
        if informative:
            self._reach[h.seat] = new
        if on_tree is not None and informative:
            self._path.append(node.actions[on_tree])
        else:                               # solve again with the real line, from the ranges as they now stand
            self._leave_tree(h)

    def _leave_tree(self, h: HistoryItem) -> None:
        self._drop_model()
        self._forced, self._path = len(self._raw) + 1, [*self._raw, h.token]
        self._tree_line = False

    def _read(self, node: NodeView, h: HistoryItem) -> tuple[dict[int, float], int | None]:
        """Tree actions a real action counts as (weights sum to 1), and the one it equals, if any."""
        i = find_action(node.actions, h.token)
        if i is not None:
            return {i: 1.0}, i
        faced = self._bets[1 - h.seat]
        pot = self._pot + 2 * faced         # after calling
        x = lambda to: (to - faced) / pot
        tos = {i: int(a.partition(":")[2]) for i, a in enumerate(node.actions) if ":" in a}
        passive = next((i for i, a in enumerate(node.actions) if a in ("check", "call")), None)
        near = max(2, (5 * (self._pot + sum(self._bets)) + 500) // 1000)
        for i, to in tos.items():
            if abs(to - h.to) <= near and not node.actions[i].startswith("allin"):
                return {i: 1.0}, i
        below, above = [i for i in tos if tos[i] < h.to], [i for i in tos if tos[i] > h.to]
        lo = max(below, key=tos.get) if below else passive
        hi = min(above, key=tos.get) if above else None
        if lo is None or hi is None:
            return {i: 1.0 for i in (lo, hi) if i is not None}, None
        f = harmonic(x(tos[lo]) if lo in tos else 0.0, x(tos[hi]), x(h.to))
        return {lo: f, hi: 1 - f}, None

    # ---------------------------------------------------------------- solving
    def _drop_model(self) -> None:
        if self._model is not None:
            try:
                self._model.release()
            except SolverError:
                pass                        # the worker is gone, and its memory with it
        self._model = None

    def _fail(self, e: Exception) -> None:
        self._errors.append(str(e))
        self._drop_model()
        self._forced, self._path = len(self._raw), list(self._raw)

    def _ensure_model(self) -> None:
        if self._model is not None:
            return
        board = "".join(self._board)
        dead = np.isin(COMBOS, [card_id(c) for c in self._board]).any(1)
        for s in (0, 1):
            self._reach[s] = np.where(dead, 0.0, self._reach[s])
            if self._reach[s].max() <= 0:   # every hand of a tiny range is on the board: start over
                self._reach[s] = np.where(dead, 0.0, 1.0)
            self._reach[s] = self._reach[s] / self._reach[s].max()
        self._reach[self._seat][self._hero] = max(self._reach[self._seat][self._hero], HERO_FLOOR)
        ranges = [np.where(r >= PRUNE, r, 0.0) for r in self._reach]
        ranges[self._seat][self._hero] = self._reach[self._seat][self._hero]
        stack = STACK - self._pot // 2
        spot = Spot(board, self._pot, stack, prepare_range(ranges[0], board), prepare_range(ranges[1], board), self.sizes,
                    tuple(self._raw[:self._forced]))
        self._spot, self._source, self._model = spot, "checkdown", None
        if self._street == 1 and self.library is not None and self._tree_line and not self._forced:
            self._model = self.library.find(self._board, tuple(h.token for h in self._seen if h.street == 0), self._hole, self._seat)
            if self._model is not None:
                self._source = "library"
                return
        if self._street >= 2:
            try:
                self._model, self._source = self.client.solve(spot, target_pct=self.target_pct, time_limit_s=self.time_limit_s), "solver"
                return
            except SolverError as e:
                self._errors.append(str(e))
        try:
            self._model = CheckdownSolve(spot)
        except SolverError as e:
            self._errors.append(str(e))

    # ---------------------------------------------------------------- deciding
    def _preflop(self, snap: Snapshot) -> BotDecision:
        s = self._pre.play(snap.seat, class_of(snap.hole_own))
        if s is None:
            return self._by_equity(snap)
        toks, freqs = s[0], tuple(s[1])
        return BotDecision(self._playable(toks[draw_action(freqs, snap.rng_u)], snap), "preflop", tuple(toks), freqs)

    def _postflop(self, snap: Snapshot) -> BotDecision:
        for _ in range(2):                  # the second try is a fresh solve, if the worker died since the first
            self._ensure_model()
            if self._model is None:
                break
            try:
                node = self._model.node(self._path)
                if node.player != snap.seat:
                    raise SolverError("E_PROTOCOL", f"solver has seat {node.player} to act, engine has seat {snap.seat}")
                v = node.hand(snap.hole_own)
            except SolverError as e:
                self._fail(e)
                continue
            m = self._model
            return BotDecision(self._playable(v.actions[draw_action(v.freqs, snap.rng_u)], snap), self._source, v.actions,
                               v.freqs, v.evs, v.equity, m.status, m.exploitability_pct, m.solve_ms, tuple(self._errors))
        return self._by_equity(snap)

    def _by_equity(self, snap: Snapshot) -> BotDecision:
        if snap.bounds.can_check:
            return BotDecision("check", "equity", errors=tuple(self._errors))
        opp = self.ranges()[1 - snap.seat]
        eq = equity_vs_range(COMBOS[self._hero], [card_id(c) for c in snap.board], opp)
        call = snap.bounds.call_add
        good = eq >= call / (snap.pot + call)
        return BotDecision("call" if good else "fold", "equity", equity=eq, errors=tuple(self._errors))

    @staticmethod
    def _playable(token: str, snap: Snapshot) -> str:
        """The solver's action as the engine accepts it; sizes differ from the tree only after an odd-sized bet."""
        b, kind = snap.bounds, token.partition(":")[0]
        passive = "check" if b.can_check else "call"
        if kind == "fold":
            return "fold" if b.can_fold else passive
        if ":" not in token or b.agg_min_to is None:
            return passive
        to = int(token.partition(":")[2])
        if to < b.agg_min_to:
            return passive                  # action_translation.md 8.3: a raise that is too small becomes a call
        return f"allin:{b.agg_max_to}" if to >= b.agg_max_to else f"{'raise' if max(snap.bets) else 'bet'}:{to}"
