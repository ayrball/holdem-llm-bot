"""Bet menus and a pure-Python replica of GTOpen's postflop action-tree rules.

The replica (`TreeState.legal`, `TreeState.apply`) mirrors third_party/GTOpen crates/solver/src/tree.rs
(`legal_actions`, `apply_action`, `check_behind`, `street_end`) so the engine, the UI and the SolverBot
can name the exact tree node for any in-tree line without asking the solver. Amounts are floats, as in
GTOpen (a 2.5x raise of 375 is 937.5); `engine_amount()` maps them to integer chips for PokerKit.

Verified against every node of the GPU dumps by tests/test_menus_vs_gtopen.py.

Postflop players: 0 = OOP = big blind, 1 = IP = button (same as engine seats).
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .util import round_half_away

EPS = 1e-9


@dataclass(frozen=True)
class StreetSizes:
    bet: tuple[str, ...]      # "75" = 75% pot, "a" = all-in
    raise_: tuple[str, ...]   # "2.5x" = multiple of the opponent's bet, "50" = % pot after call, "a"
    donk: tuple[str, ...] = ()


@dataclass(frozen=True)
class Menu:
    menu_id: str
    # postflop sizing per street [flop, turn, river] for OOP and IP
    oop: tuple[StreetSizes, StreetSizes, StreetSizes]
    ip: tuple[StreetSizes, StreetSizes, StreetSizes]
    max_raises: int
    add_allin: bool
    allin_threshold: float     # fraction of the stack (0.85 = a bet committing >= 85% becomes all-in)
    # preflop raise targets in chips ("to", including the posted blind), one per raise level:
    # open, 3-bet, 4-bet, 5-bet. After len(levels) raises only fold/call remain (GTOpen max_raises = 4).
    preflop_levels: tuple[int, ...]

    def gtopen_spot_sizes(self) -> dict:
        """The menu in gtopen_client / gto-server SpotRequest form."""
        def side(streets):
            return [{"bet": " ".join(s.bet), "raise": " ".join(s.raise_), "donk": " ".join(s.donk)} for s in streets]
        return {"oop": side(self.oop), "ip": side(self.ip), "max_raises": self.max_raises,
                "add_allin": self.add_allin, "allin_threshold": self.allin_threshold * 100.0}


def _s(bet: str, raise_: str = "2.5x", donk: str = "") -> StreetSizes:
    return StreetSizes(tuple(bet.split()), tuple(raise_.split()), tuple(donk.split()))


# v1g: the owner's choice on 2026-10-16 (fits 16 GB VRAM at 200bb single-raised pots).
# Preflop sizes are the GTOpen Preflop Lab tree (oracle/preflop/hu200bb_tree.json): open 2.5 bb, 3-bet 8.75,
# 4-bet 19.25, 5-bet 42.35, all-in available until the fourth raise.
V1G = Menu(
    menu_id="v1g",
    oop=(_s("75"), _s("66"), _s("100")),
    ip=(_s("33 75"), _s("66"), _s("100")),
    max_raises=1, add_allin=False, allin_threshold=0.85,
    preflop_levels=(250, 875, 1925, 4235),
)

MENUS = {"v1g": V1G}

# Opening sequence -> pot in chips for an IP half-pot bet after check.
HALF_POT_LINES = {
    ("raise:200", "call"): 400,
    ("raise:250", "call"): 500,
    ("raise:250", "raise:875", "call"): 1750,
}


def half_pot_raise(history):
    tokens = tuple(item.token for item in history)
    pot = HALF_POT_LINES.get(tokens[:-2])
    if pot and tokens[-2:] == ("check", f"bet:{pot // 2}"):
        return engine_amount(1.25 * pot)
    return None


@dataclass(frozen=True)
class TreeAction:
    kind: str        # fold | check | call | bet | raise
    to: float        # street total after the action (0 for fold/check)

    @property
    def token(self) -> str:
        if self.kind in ("fold", "check", "call"):
            return self.kind
        return f"{self.kind}:{engine_amount(self.to)}"


def engine_amount(x: float) -> int:
    return round_half_away(x)


@dataclass(frozen=True)
class TreeState:
    """Replica of GTOpen's BuildState for a postflop tree rooted at `root_street` (0 flop, 1 turn, 2 river)."""
    starting_pot: float
    effective_stack: float
    street: int = 0
    root_street: int = 0
    to_act: int = 0
    put: tuple[float, float] = (0.0, 0.0)
    street_bet: tuple[float, float] = (0.0, 0.0)
    last_increment: float = 0.0
    num_raises: int = 0
    last_aggressor: int | None = None
    checked: bool = False
    terminal: str | None = None    # None | fold | showdown | allin_runout | street_end
    next_street_aggressor: int | None = field(default=None, compare=False)

    @staticmethod
    def root(starting_pot: float, effective_stack: float, root_street: int = 0, aggressor: int | None = None) -> "TreeState":
        half = starting_pot / 2.0
        return TreeState(starting_pot, effective_stack, street=root_street, root_street=root_street,
                         put=(half, half), last_aggressor=aggressor)

    def stack(self, p: int) -> float:
        return self.effective_stack - (self.put[p] - self.starting_pot / 2.0)

    @property
    def pot(self) -> float:
        return self.put[0] + self.put[1]

    def is_allin(self, action: TreeAction) -> bool:
        """Test the solver stack limit before converting a size to integer chips."""
        maximum = self.street_bet[self.to_act] + self.stack(self.to_act)
        return action.kind in ("bet", "raise") and abs(action.to - maximum) <= EPS

    def legal(self, menu: Menu) -> list[TreeAction]:
        me, opp = self.to_act, 1 - self.to_act
        stack_me = self.stack(me)
        facing = self.street_bet[opp] - self.street_bet[me]
        sizing = (menu.oop if me == 0 else menu.ip)[self.street]
        out: list[TreeAction] = []
        if facing > EPS:
            out.append(TreeAction("fold", 0.0))
            out.append(TreeAction("call", self.street_bet[opp]))
            if stack_me > facing + EPS and self.num_raises < menu.max_raises:
                pot_after_call = self.put[0] + self.put[1] + facing
                max_to = self.street_bet[me] + stack_me
                cands = []
                for sz in sizing.raise_:
                    if sz == "a":
                        cands.append(max_to)
                    elif sz.endswith("x"):
                        cands.append(self.street_bet[opp] * float(sz[:-1]))
                    else:
                        cands.append(self.street_bet[opp] + float(sz) / 100.0 * pot_after_call)
                if menu.add_allin:
                    cands.append(max_to)
                min_to = self.street_bet[opp] + max(self.last_increment, EPS)
                tos = []
                for to in cands:
                    if to < min_to:
                        to = min_to
                    if to >= max_to - EPS or to >= menu.allin_threshold * max_to - EPS:
                        to = max_to
                    if to > self.street_bet[opp] + EPS:
                        tos.append(to)
                for to in _dedupe(tos):
                    out.append(TreeAction("raise", to))
        else:
            out.append(TreeAction("check", 0.0))
            if stack_me > EPS:
                donking = me == 0 and self.street > self.root_street and self.last_aggressor == 1
                sizes = sizing.donk if donking else sizing.bet
                max_to = stack_me
                cands = []
                for sz in sizes:
                    if sz == "a":
                        cands.append(max_to)
                    elif sz.endswith("x"):
                        continue
                    else:
                        cands.append(float(sz) / 100.0 * self.pot)
                if menu.add_allin and (sizes or not donking):
                    cands.append(max_to)
                tos = []
                for to in cands:
                    if to <= EPS:
                        continue
                    if to >= max_to - EPS or to >= menu.allin_threshold * max_to - EPS:
                        to = max_to
                    tos.append(to)
                for to in _dedupe(tos):
                    out.append(TreeAction("bet", to))
        return out

    def apply(self, a: TreeAction) -> "TreeState":
        me, opp = self.to_act, 1 - self.to_act
        if a.kind == "fold":
            return replace(self, terminal="fold")
        if a.kind == "check":
            if self.checked:
                return self._street_end(self.put, None, False)
            return replace(self, to_act=opp, checked=True)
        if a.kind == "call":
            put = list(self.put)
            put[me] += a.to - self.street_bet[me]
            put = (put[0], put[1])
            st = replace(self, put=put)
            allin = st.stack(me) <= EPS or st.stack(opp) <= EPS
            return st._street_end(put, opp, allin)
        # bet / raise
        put = list(self.put)
        put[me] += a.to - self.street_bet[me]
        sb = list(self.street_bet)
        increment = a.to - max(self.street_bet[opp], self.street_bet[me])
        sb[me] = a.to
        return replace(self, to_act=opp, put=(put[0], put[1]), street_bet=(sb[0], sb[1]),
                       last_increment=max(increment, self.last_increment),
                       num_raises=self.num_raises + (1 if a.kind == "raise" else 0))

    def _street_end(self, put, aggressor, allin) -> "TreeState":
        if self.street == 2:
            return replace(self, put=put, terminal="showdown")
        if allin:
            return replace(self, put=put, terminal="allin_runout")
        return replace(self, put=put, terminal="street_end", next_street_aggressor=aggressor)

    def next_street(self) -> "TreeState":
        """State at the start of the next street after a `street_end` terminal (the chance card is dealt)."""
        if self.terminal != "street_end":
            raise ValueError("not at a street end")
        return TreeState(self.starting_pot, self.effective_stack, street=self.street + 1, root_street=self.root_street,
                         to_act=0, put=self.put, street_bet=(0.0, 0.0), last_increment=0.0, num_raises=0,
                         last_aggressor=self.next_street_aggressor, checked=False)


def _dedupe(v: list[float]) -> list[float]:
    out: list[float] = []
    for x in sorted(v):
        if not out or abs(x - out[-1]) >= 1e-6:
            out.append(x)
    return out
