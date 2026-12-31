"""Deals, histories and hands shared by every strength test.

Words: an arm is one bot under test. A block is 100 deals, and each deal is played
from both seats. A history is the 100 hands of one arm in one leg of one block.
"""
from __future__ import annotations

from collections import Counter
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from engine.deal import make_deal
from engine.hand import Hand, HistoryItem, Snapshot, STREET_NAMES, V1G
from eval.hunl_progress import settle
from oracle.clean_data import flop_class, split_for

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"data/strength"
PLAYERS = Path(__file__).with_name("players")
STACK = 20000
DEALS = 100          # deals in a block
LEGS = (0, 1)        # the bot's seat is (deal number + leg) % 2
SPLITS = ("validation", "test")


class Void(RuntimeError):
    """This block cannot count. Run it again from the start with the same seed."""


# ------------------------------------------------------------------ deals
def number(*parts) -> int:
    """A 64-bit number from text. Every seed and draw in these tests comes from here."""
    text = "|".join(map(str, ("strength-v1", *parts)))
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big")


@lru_cache(maxsize=1)
def trained_boards() -> frozenset:
    """Validation flops that the price01 parts were trained on."""
    path = ROOT/"data/candidates/limp01/boards.json"
    return frozenset(flop_class(b) for boards in json.loads(path.read_text()).values() for b in boards)


def deals(run_key: str, block: int, split: str, count: int = DEALS):
    """Shuffle normally and skip flops of other groups, so allowed flops keep their natural frequency."""
    if split not in SPLITS:
        raise ValueError("Choose validation or test flops")
    seed, index, out = number(run_key, block, "deals"), 0, []
    while len(out) < count:
        deal = make_deal(seed, index)
        index += 1
        group = flop_class("".join(deal.flop))
        if split_for(group) == split and group not in trained_boards():
            out.append(deal)
    return out


# ------------------------------------------------------------------ players
class Player:
    """A bot or an opponent. It gets the Snapshot of its own seat and public histories only."""
    name = "player"

    def start(self, seed: int) -> None:
        """Forget everything. A new history begins."""

    def act(self, s: Snapshot, u: float) -> tuple[str, str]:
        """Return a legal token and a short label of the rule that chose it."""
        raise NotImplementedError

    def finish(self, history: tuple[HistoryItem, ...], seat: int, number: int) -> None:
        """See the public moves of a finished hand. Never cards or the result."""

    def close(self) -> None:
        pass


def wager(s: Snapshot, total: int) -> str:
    """The token for a bet or raise to this total."""
    b = s.bounds
    if type(total) is not int or b.agg_min_to is None or not b.agg_min_to <= total <= b.agg_max_to:
        raise ValueError(f"Illegal total {total} at {b}")
    if total == b.agg_max_to:
        return f"allin:{total}"
    return f"{'raise' if not s.street or s.bets[1-s.seat] else 'bet'}:{total}"


def public(history) -> list:
    return [dict(street=h.street, seat=h.seat, kind=h.token.split(":")[0], to=h.to, add=h.add,
                 pot_after=h.pot_after) for h in history]


def state(s: Snapshot) -> dict:
    """What a script or style may see."""
    b = s.bounds
    return dict(seat=s.seat, hole=list(s.hole_own), board=list(s.board), street=s.street, pot=s.pot,
                stacks=list(s.stacks), bets=list(s.bets), can_fold=b.can_fold, can_check=b.can_check,
                call=b.call_add, min_to=b.agg_min_to, max_to=b.agg_max_to, menu=list(s.legal),
                history=public(s.history))


class Hosted(Player):
    """A script or style from strength/players. start() opens a new process every time."""

    def __init__(self, module: str, cls: str, params: dict | None = None):
        self.name, self.module, self.cls, self.given = cls, module, cls, params or {}
        self.proc, self.params = None, None

    def send(self, **msg):
        self.proc.stdin.write(json.dumps(msg)+"\n")
        self.proc.stdin.flush()
        reply = self.proc.stdout.readline()
        if not reply:
            raise RuntimeError(f"{self.cls} stopped")
        return json.loads(reply)

    def start(self, seed):
        self.close()
        # -S and -E keep installed packages and local settings out of the process.
        self.proc = subprocess.Popen([sys.executable, "-S", "-E", "-B", str(PLAYERS/"host.py"), self.module, self.cls],
                                     text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=PLAYERS)
        self.params = self.send(op="start", seed=seed, params=self.given)["params"]

    def act(self, s, u):
        reply = self.send(op="act", state=state(s), u=u)
        kind, total = reply["move"]
        if kind == "raise":
            return wager(s, total), reply["note"]
        token = "fold" if kind == "fold" else "check" if s.bounds.can_check else "call"
        if kind not in ("fold", "passive") or (token == "fold" and not s.bounds.can_fold):
            raise ValueError(f"Illegal move {kind} from {self.cls}")
        return token, reply["note"]

    def finish(self, history, seat, number):
        if self.send(op="finish", seat=seat, number=number, history=public(history))["hands"] != number:
            raise RuntimeError("Mixed histories")

    def close(self):
        if self.proc:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
            self.proc.stdout.close()
            self.proc = None


# ------------------------------------------------------------------ hands
def play_hand(deal, seat: int, bot: Player, rival: Player, action_key: str) -> dict:
    """Play one hand. The bot sits in `seat`. Both sides see only their own Snapshot."""
    game = Hand(deal, STACK, V1G, action_key=action_key)
    sources = Counter()
    while not game.over:
        s = game.snapshot(game.actor)
        mine = s.seat == seat
        token, label = (bot if mine else rival).act(s, game.rng_u())
        sources[("bot/" if mine else "rival/")+label] += 1
        game.apply(token)
    line, chips = game.canon_prefix(), game.payoffs()[seat]
    if sum(game.payoffs()) or sum(game.state.stacks) != 2*STACK or settle(deal.deal_key, seat, line) != chips:
        raise RuntimeError(f"Wrong payoff for {deal.deal_key}")
    return dict(deal=deal.deal_key, seat=seat, chips=chips, actions=line,
                sources=dict(sorted(sources.items())), history=tuple(game.history))


def play_block(bot: Player, rival: Player, run_key: str, block: int, split: str, count: int = DEALS) -> list[dict]:
    """Both legs of one block. Each leg is a new history for both sides.

    The seeds do not name the arm. So every arm meets the same deals, the same opponent
    player and the same draws after the same public moves.
    """
    rows = []
    pack = deals(run_key, block, split, count)
    for leg in LEGS:
        bot.start(number(run_key, block, leg, "bot"))
        rival.start(number(run_key, block, "player"))   # the same player in both legs
        for i, deal in enumerate(pack):
            seat = (i+leg) % 2
            row = play_hand(deal, seat, bot, rival, f"{run_key}|{deal.deal_key}|{seat}")
            history = row.pop("history")
            bot.finish(history, seat, i+1)
            rival.finish(history, 1-seat, i+1)
            rows.append(dict(leg=leg, **row))
    return rows
