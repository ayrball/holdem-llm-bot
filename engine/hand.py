"""One heads-up hand on top of PokerKit, dealt from a deterministic Deal.

Seat 0 = big blind = OOP postflop, seat 1 = small blind = button = IP (solverbot_mvp.md section 2).
Legality and amounts come only from PokerKit (section 4.1); the menu (engine.menus) only proposes sizes.
Tokens (section 2): fold, check, call, bet:<to>, raise:<to>, allin:<to>; <to> = street total in chips.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from pokerkit import Automation, Mode, NoLimitTexasHoldem

from .deal import Deal, draw_u
from .menus import Menu, TreeAction, TreeState, engine_amount

SB, BB = 50, 100
AUTOMATIONS = (
    Automation.ANTE_POSTING, Automation.BET_COLLECTION, Automation.BLIND_OR_STRADDLE_POSTING,
    Automation.HAND_KILLING, Automation.CHIPS_PUSHING, Automation.CHIPS_PULLING,
    Automation.RUNOUT_COUNT_SELECTION, Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
)
STREET_NAMES = ("preflop", "flop", "turn", "river")


class IllegalAction(ValueError):
    pass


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
    tree_token: str | None  # menu-tree token if the action was on the tree, else None


@dataclass(frozen=True)
class Snapshot:
    """What one seat may see. Never contains the opponent's hole cards."""
    hand_id: str
    deal_key: str
    seat: int
    hole_own: tuple[str, str]
    board: tuple[str, ...]
    street: int
    pot: int
    stacks: tuple[int, int]
    bets: tuple[int, int]
    stack_chips: int
    history: tuple[HistoryItem, ...]
    legal: tuple[str, ...]
    bounds: Bounds
    rng_u: float


@dataclass
class Hand:
    deal: Deal
    stack_chips: int
    menu: Menu
    hand_id: str = "h"
    history: list[HistoryItem] = field(default_factory=list)

    def __post_init__(self) -> None:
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
        if self.off_tree:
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
        elif tree_acts is not None:
            tos = [engine_amount(t.to) for t in tree_acts if t.kind in ("bet", "raise")]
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
        return draw_u(self.deal.deal_key, self.canon_prefix())

    def snapshot(self, seat: int) -> Snapshot:
        st = self.state
        hole = self.deal.hole[seat]      # PokerKit empties a hand once it is folded or beaten
        return Snapshot(
            hand_id=self.hand_id, deal_key=self.deal.deal_key, seat=seat, hole_own=(hole[0], hole[1]),
            board=self.board, street=self.street, pot=st.total_pot_amount, stacks=tuple(st.stacks), bets=tuple(st.bets),
            stack_chips=self.stack_chips, history=tuple(self.history),
            legal=tuple(self.legal()) if self.actor == seat else (), bounds=self.bounds(), rng_u=self.rng_u(),
        )

    # ------------------------------------------------------------------ actions
    def apply(self, token: str) -> HistoryItem:
        """Apply a real token (any PokerKit-legal amount; not restricted to the menu)."""
        if self.over or self.actor is None:
            raise IllegalAction("hand is over")
        st = self.state
        seat, street = self.actor, self.street
        before = st.bets[seat]
        kind, _, amt = token.partition(":")
        tree_acts = self._menu_tree_actions()
        to = 0
        try:
            if kind == "fold":
                if not st.can_fold():
                    raise IllegalAction("fold is not legal here (free check)")
                add = 0
                st.fold()
                real = "fold"
            elif kind in ("check", "call"):
                if not st.can_check_or_call():
                    raise IllegalAction(f"{kind} is not legal")
                add = st.checking_or_calling_amount
                if (kind == "check") != (add == 0):
                    raise IllegalAction(f"{kind} is not legal here")
                st.check_or_call()
                real = kind
            elif kind in ("bet", "raise", "allin"):
                if not st.can_complete_bet_or_raise_to():
                    raise IllegalAction(f"{kind} is not legal here")
                lo, hi = st.min_completion_betting_or_raising_to_amount, st.max_completion_betting_or_raising_to_amount
                to = hi if kind == "allin" else int(amt)
                if not lo <= to <= hi:
                    raise IllegalAction(f"{kind} to {to} outside [{lo}, {hi}]")
                add = to - before
                st.complete_bet_or_raise_to(to)
                real = "allin" if to == hi else ("raise" if street == 0 or kind == "raise" else "bet")
                real = f"{real}:{to}"
            else:
                raise IllegalAction(f"unknown token {token!r}")
        except IllegalAction:
            raise
        except ValueError as e:
            raise IllegalAction(str(e)) from e

        tree_token = None
        if tree_acts is not None and self.tree is not None:
            match = _match_tree(tree_acts, kind, to if kind in ("bet", "raise", "allin") else None)
            if match is None:
                self.off_tree, self.tree = True, None
            else:
                tree_token = match.token
                self.tree = self.tree.apply(match)
        item = HistoryItem(street=street, seat=seat, token=real, to=to, add=add, tree_token=tree_token)
        self.history.append(item)
        self._deal_pending_boards()
        return item


def _match_tree(acts: list[TreeAction], kind: str, to: int | None) -> TreeAction | None:
    if kind in ("fold", "check", "call"):
        for a in acts:
            if a.kind == kind:
                return a
        return None
    aggs = [a for a in acts if a.kind in ("bet", "raise")]
    if kind == "allin":
        return max(aggs, key=lambda a: a.to) if aggs and to is not None and any(engine_amount(a.to) >= to for a in aggs) else None
    for a in aggs:
        if engine_amount(a.to) == to:
            return a
    return None
