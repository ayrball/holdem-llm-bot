"""One heads-up hand on top of PokerKit, dealt from a deterministic Deal.

Seat 0 = big blind = OOP postflop, seat 1 = small blind = button = IP (solverbot_mvp.md section 2).
Legality and amounts come only from PokerKit (section 4.1); the menu (engine.menus) only proposes sizes.
Tokens (section 2): fold, check, call, bet:<to>, raise:<to>, allin:<to>; <to> = street total in chips.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from secrets import token_hex

from pokerkit import Automation, Mode, NoLimitTexasHoldem

from .actions import IllegalAction, parse_action
from .deal import Deal, draw_u
from .menus import V1G, Menu, TreeAction, TreeState, engine_amount, half_pot_raise

SB, BB = 50, 100
AUTOMATIONS = (
    Automation.ANTE_POSTING, Automation.BET_COLLECTION, Automation.BLIND_OR_STRADDLE_POSTING,
    Automation.HAND_KILLING, Automation.CHIPS_PUSHING, Automation.CHIPS_PULLING,
    Automation.RUNOUT_COUNT_SELECTION, Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
)
STREET_NAMES = ("preflop", "flop", "turn", "river")


@dataclass(frozen=True)
class Bounds:
    can_fold: bool
    can_check: bool
    call_add: int          # chips added by check/call (0 = check)
    agg_min_to: int | None  # None = no bet/raise possible
    agg_max_to: int | None


@dataclass(frozen=True)
class HistoryItem:
    street: int
    seat: int
    token: str          # real token (engine amounts)
    to: int             # street total after the action (0 for fold/check)
    add: int            # chips added by this action
    tree_token: str | None  # rounded menu token, None outside the postflop tree
    tree_to: float | None   # exact solver street total
    pot_after: int          # before any payout
    tree_pot_after: float | None


@dataclass(frozen=True)
class Snapshot:
    """What one seat may see. Never contains the opponent's hole cards."""
    hand_id: str
    seat: int
    hole_own: tuple[str, ...]
    board: tuple[str, ...]
    street: int
    pot: int
    stacks: tuple[int, int]
    bets: tuple[int, int]
    stack_chips: int
    history: tuple[HistoryItem, ...]
    legal: tuple[str, ...]
    bounds: Bounds
    over: bool


@dataclass
class Hand:
    deal: Deal
    stack_chips: int
    menu: Menu
    hand_id: str = "h"  # controller identifier, never sent to players
    history: list[HistoryItem] = field(default_factory=list)
    action_key: str = field(default_factory=lambda: token_hex(32), repr=False, kw_only=True)

    def __post_init__(self) -> None:
        self._player_ids = (token_hex(16), token_hex(16))
        st = NoLimitTexasHoldem.create_state(AUTOMATIONS, True, 0, (SB, BB), BB, (self.stack_chips, self.stack_chips), 2,
                                             mode=Mode.TOURNAMENT)
        h0, h1 = self.deal.hole
        st.deal_hole(h0[0] + h0[1])
        st.deal_hole(h1[0] + h1[1])
        self.state = st
        self._dealt_streets = 0
        self.tree: TreeState | None = None      # postflop tree replica; None preflop or after an off-tree action
        self.off_tree = False
        self._deal_pending_boards()

    # ------------------------------------------------------------------ dealing
    def _deal_pending_boards(self) -> None:
        st = self.state
        while st.status and st.can_burn_card():
            nxt = self._dealt_streets + 1
            st.burn_card("??")
            st.deal_board("".join(self.deal.board_for_street(nxt)))
            self._dealt_streets = nxt
            self._on_new_street(nxt)

    def _on_new_street(self, street: int) -> None:
        if self.off_tree or (street == 1 and min(self.state.stacks) == 0):
            return
        if street == 1:
            pot = self.state.total_pot_amount
            eff = min(self.state.stacks)
            self.tree = TreeState.root(pot, eff)
        elif self.tree is not None and self.tree.terminal == "street_end":
            self.tree = self.tree.next_street()
        elif self.tree is not None and self.tree.terminal == "allin_runout":
            pass

    # ------------------------------------------------------------------ queries
    @property
    def street(self) -> int:
        idx = self.state.street_index
        return self._dealt_streets if idx is None else idx

    @property
    def over(self) -> bool:
        return not self.state.status

    @property
    def actor(self) -> int | None:
        return self.state.actor_index

    @property
    def board(self) -> tuple[str, ...]:
        return tuple(repr(c).strip("[]") for c in self.state.board_cards)

    def payoffs(self) -> tuple[int, int]:
        return tuple(self.state.payoffs)  # type: ignore[return-value]

    def bounds(self) -> Bounds:
        st = self.state
        can_agg = st.can_complete_bet_or_raise_to()
        return Bounds(
            can_fold=st.can_fold(),
            can_check=st.can_check_or_call() and st.checking_or_calling_amount == 0,
            call_add=st.checking_or_calling_amount if st.can_check_or_call() else 0,
            agg_min_to=st.min_completion_betting_or_raising_to_amount if can_agg else None,
            agg_max_to=st.max_completion_betting_or_raising_to_amount if can_agg else None,
        )

    def _facing(self) -> bool:
        b = self.state.bets
        a = self.actor
        return a is not None and b[1 - a] > b[a]

    def _agg_kind(self) -> str:
        if self.street == 0:
            return "raise"
        b = self.state.bets
        a = self.actor
        return "raise" if b[1 - a] > 0 else "bet"

    def _menu_tree_actions(self) -> list[TreeAction] | None:
        if self.street == 0 or self.off_tree or self.tree is None or self.tree.terminal is not None:
            return None
        if self.tree.to_act != self.actor:
            return None
        return self.tree.legal(self.menu)

    def preflop_raise_level(self) -> int:
        return sum(1 for h in self.history if h.street == 0 and h.token.startswith(("raise", "allin")))

    def _preflop_menu_tos(self) -> list[int]:
        b, a = self.state.bets, self.actor
        level = self.preflop_raise_level()
        levels = self.menu.preflop_levels
        if level < len(levels) and levels[level] > b[1 - a]:
            return [levels[level]]
        return []

    def legal(self) -> list[str]:
        """Menu-restricted legal tokens in [LEGAL] order: fold, check|call, bets/raises ascending, allin last."""
        if self.over or self.actor is None:
            return []
        bd = self.bounds()
        out: list[str] = []
        if bd.can_fold:
            out.append("fold")
        out.append("check" if bd.can_check else "call")
        if bd.agg_min_to is None:
            return out
        kind = self._agg_kind()
        tos: list[int] = []
        tree_acts = self._menu_tree_actions()
        if self.street == 0:
            tos = self._preflop_menu_tos()
        elif tree_acts is not None and self.tree is not None:
            # Earlier streets round separately. A solver shove always commits
            # the actual remaining chips, even if its rounded total differs.
            tos = [bd.agg_max_to if self.tree.is_allin(t) else engine_amount(t.to)
                   for t in tree_acts if t.kind in ("bet", "raise")]
        elif (self.street == 1 and self.actor == 0 and self.stack_chips == 20000
              and self.menu.menu_id == "v1g" and self.off_tree
              and (target := half_pot_raise(self.history)) is not None):
            # Keep the real wager and off-tree flag. Offer a normal raise
            # instead of forcing every aggressive response to be a shove.
            tos = [target]
        elif self.off_tree and self.menu == V1G and bd.agg_max_to - self.state.bets[self.actor] > 2 * self.state.total_pot_amount:
            # A custom action removed the solver menu. Keep a normal bet or
            # raise in the playable menu without pretending it has solver EV.
            pot = self.state.total_pot_amount
            if bd.call_add:
                target = engine_amount(2.5 * self.state.bets[1-self.actor])
                limit = self.state.bets[self.actor] + (3 * pot) // 2
                target = min(target, limit)
            else:
                target = engine_amount(pot * .66)
            tos = [max(bd.agg_min_to, target)]
        else:
            tos = []
        aggs = []
        for to in sorted(set(tos)):
            to = max(min(to, bd.agg_max_to), bd.agg_min_to)
            aggs.append(to)
        allin_to = bd.agg_max_to
        for to in sorted(set(aggs)):
            out.append(f"allin:{to}" if to >= allin_to else f"{kind}:{to}")
        # Preflop and off-tree nodes always offer all-in; on-tree postflop nodes offer exactly the tree's actions.
        preflop_allin_ok = self.street == 0 and self.preflop_raise_level() < len(self.menu.preflop_levels)
        if not any(t.startswith("allin") for t in out) and (preflop_allin_ok or (self.street > 0 and (tree_acts is None or self.menu.add_allin))):
            out.append(f"allin:{allin_to}")
        return out

    def canon_prefix(self) -> str:
        return "/".join(h.token for h in self.history)

    def rng_u(self) -> float:
        return draw_u(self.action_key, self.canon_prefix())

    def snapshot(self, seat: int) -> Snapshot:
        st = self.state
        if seat not in (0, 1):
            raise ValueError("invalid seat")
        acting = self.actor == seat and not self.over
        return Snapshot(
            hand_id=self._player_ids[seat], seat=seat, hole_own=() if self.over else self.deal.hole[seat],
            board=self.board, street=self.street, pot=st.total_pot_amount, stacks=tuple(st.stacks), bets=tuple(st.bets),
            stack_chips=self.stack_chips, history=tuple(self.history),
            legal=tuple(self.legal()) if acting else (), over=self.over,
            bounds=self.bounds() if acting else Bounds(False, False, 0, None, None),
        )

    # ------------------------------------------------------------------ actions
    def apply(self, token: str) -> HistoryItem:
        """Apply a real token (any PokerKit-legal amount; not restricted to the menu)."""
        if self.over or self.actor is None:
            raise IllegalAction("hand is over")
        st = self.state
        seat, street = self.actor, self.street
        before = st.bets[seat]
        kind, to = parse_action(token)
        pot_before = st.total_pot_amount
        tree_acts = self._menu_tree_actions()
        try:
            if kind == "fold":
                if not st.can_fold():
                    raise IllegalAction("fold is not legal here (free check)")
                add = 0
                st.fold()
            elif kind in ("check", "call"):
                if not st.can_check_or_call():
                    raise IllegalAction(f"{kind} is not legal")
                add = st.checking_or_calling_amount
                if (kind == "check") != (add == 0):
                    raise IllegalAction(f"{kind} is not legal here")
                to = before + add
                st.check_or_call()
            else:  # parse_action permits only sized bets, raises and all-ins here
                if not st.can_complete_bet_or_raise_to():
                    raise IllegalAction(f"{kind} is not legal here")
                lo, hi = st.min_completion_betting_or_raising_to_amount, st.max_completion_betting_or_raising_to_amount
                expected = "allin" if to == hi else self._agg_kind()
                if kind != expected:
                    raise IllegalAction(f"expected {expected} for total {to}")
                if not lo <= to <= hi:
                    raise IllegalAction(f"{kind} to {to} outside [{lo}, {hi}]")
                add = to - before
                st.complete_bet_or_raise_to(to)
        except IllegalAction:
            raise
        except ValueError as e:
            raise IllegalAction(str(e)) from e

        match = None
        if tree_acts is not None and self.tree is not None:
            match = _match_tree(self.tree, tree_acts, kind, to)
            if match is None:
                self.off_tree, self.tree = True, None
            else:
                self.tree = self.tree.apply(match)
        item = HistoryItem(
            street=street, seat=seat, token=token, to=to, add=add,
            tree_token=match.token if match else None, tree_to=match.to if match else None,
            pot_after=pot_before + add, tree_pot_after=self.tree.pot if match and self.tree else None,
        )
        self.history.append(item)
        self._deal_pending_boards()
        return item


def _match_tree(state: TreeState, acts: list[TreeAction], kind: str, to: int) -> TreeAction | None:
    for action in acts:
        if state.is_allin(action):
            # PokerKit already verified that an all-in uses the real stack.
            if kind == "allin":
                return action
            continue
        if action.kind != kind:
            continue
        if kind in ("fold", "check", "call") or engine_amount(action.to) == to:
            return action
    return None
