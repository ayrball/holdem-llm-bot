"""Turn and river solving through the persistent `pfs-cli --serve` worker (CPU, postflop-solver).

    with PfsClient() as solver:
        d = decide(solver, hand.snapshot(hand.actor), oop_range, ip_range)
        hand.apply(d.token)

Ranges are 1,326-weight vectors (engine.cards.combo_index order) or solver range strings, and describe each
seat at the START of the current street. NodeView.range(seat) gives the range after a line, to carry forward.
Seat 0 = big blind = OOP, seat 1 = button = IP. EVs are gross chips: folding is worth 0, chips already in the
pot are not subtracted (solverbot_mvp.md section 7).

This is the interim worker that spec section 12 allows, not the full `hu-oracle` protocol of oracle_api.md.
Flops are refused: they need the GPU engine or precomputed data.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from engine.cards import NUM_COMBOS, card_id, combo_index, parse_cards
from engine.hand import Snapshot

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_EXE = ROOT / "oracle" / "pfs-cli" / "target" / "release" / ("pfs-cli.exe" if os.name == "nt" else "pfs-cli")

HERO_FLOOR = 1e-3          # solverbot_mvp.md 6.4: the acting hand always stays in its own range
MIN_OPPONENT_REACH = 0.01  # below this share of its range, the opponent's line is one the solver all but never takes

Range = "np.ndarray | str"


class SolverError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class Sizes:
    """postflop-solver size strings. Defaults are plan menu v1 for the turn and river."""
    turn_bet: str = "66%"
    turn_raise: str = "2.5x"
    river_bet: str = "50%, 100%"
    river_raise: str = "2.5x"


@dataclass(frozen=True)
class Spot:
    board: str
    pot: int                 # chips in the pot at the start of the street
    stack: int               # effective stack behind at the start of the street
    oop_range: Range
    ip_range: Range
    sizes: Sizes = Sizes()
    forced_line: tuple[str, ...] = ()


@dataclass(frozen=True)
class HandView:
    actions: tuple[str, ...]
    freqs: tuple[float, ...]
    evs: tuple[float, ...] | None   # None when the hand or the opponent cannot reach this node
    equity: float | None


class NodeView:
    def __init__(self, d: dict):
        self.kind: str = d["kind"]                    # action | chance | terminal
        self.board: str = d["board"]
        self.pot: int = d["pot"]
        self.player: int | None = d.get("player")
        self.actions: tuple[str, ...] = tuple(d.get("actions", ()))
        self._d = d
        self._seats = d["seats"]

    def _vector(self, seat: int, name: str) -> np.ndarray:
        v = np.zeros(NUM_COMBOS)
        v[self._seats[seat]["combos"]] = self._seats[seat][name]
        return v

    def range(self, seat: int) -> np.ndarray:
        """1,326 reach weights of `seat` after this line (0 for combos the board blocks)."""
        return self._vector(seat, "reach")

    def strategy(self, action: int) -> np.ndarray:
        """How often the acting player takes `action` with each of the 1,326 combos (0 for combos not solved)."""
        v = np.zeros(NUM_COMBOS)
        v[self._seats[self.player]["combos"]] = self._d["strategy"][action]
        return v

    def average(self, seat: int, name: str) -> float:
        """Range average of 'ev' or 'equity'."""
        w, x = self._vector(seat, "matchups"), self._vector(seat, name)
        return float((w * x).sum() / w.sum()) if w.sum() > 0 else float("nan")

    def hand(self, hole: tuple[str, str]) -> HandView:
        if self.kind != "action":
            raise ValueError(f"nobody acts at a {self.kind} node")
        seat = self._seats[self.player]
        idx = combo_index(card_id(hole[0]), card_id(hole[1]))
        try:
            i = seat["combos"].index(idx)
        except ValueError:
            raise SolverError("E_HERO_NOT_IN_RANGE", f"{''.join(hole)} is not in the range that was solved") from None
        reachable = seat.get("live", seat["matchups"])[i] > 0      # some sources can value a hand that never plays this way
        return HandView(self.actions, tuple(row[i] for row in self._d["strategy"]),
                        tuple(row[i] for row in self._d["action_ev"]) if reachable else None,
                        seat["equity"][i] if reachable else None)


@dataclass(frozen=True)
class Solve:
    client: "PfsClient" = field(repr=False)
    handle: int
    generation: int
    status: str               # converged | time_limit | max_iterations
    exploitability_pct: float  # of the pot at the start of the street
    solve_ms: int

    def node(self, history: tuple[str, ...] | list[str] = ()) -> NodeView:
        self._check()
        return NodeView(self.client.call("node", handle=self.handle, history=list(history)))

    def release(self) -> None:
        if self.generation == self.client.generation:
            self.client.call("release", handle=self.handle)

    def _check(self) -> None:
        if self.generation != self.client.generation:
            raise SolverError("E_NO_HANDLE", "the solver was restarted; solve again")

    def __enter__(self) -> "Solve":
        return self

    def __exit__(self, *exc) -> None:
        self.release()


class PfsClient:
    """Owns one worker process. Starts on first use and restarts after a crash or a hang. Thread-safe, serial."""

    def __init__(self, exe: Path | str = DEFAULT_EXE, threads: int = 0):
        self.exe = Path(exe)
        self.threads = threads
        self.generation = 0           # bumped at every start; older solves are gone
        self._proc: subprocess.Popen | None = None
        self._replies: queue.Queue = queue.Queue()
        self._next_id = 0
        self._lock = threading.RLock()

    def __enter__(self) -> "PfsClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _start(self) -> None:
        if not self.exe.exists():
            raise SolverError("E_NOT_BUILT", f"{self.exe} is missing; build oracle/pfs-cli (see README.md)")
        env = dict(os.environ)
        if self.threads:
            env["RAYON_NUM_THREADS"] = str(self.threads)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self._proc = subprocess.Popen([str(self.exe), "--serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=env,
                                      creationflags=flags)
        self._replies = queue.Queue()
        self.generation += 1
        threading.Thread(target=self._read, args=(self._proc.stdout, self._replies), daemon=True).start()

    @staticmethod
    def _read(stream, replies: queue.Queue) -> None:
        try:
            for line in stream:
                replies.put(line)
        except ValueError:            # closed while reading
            pass
        replies.put(None)

    def close(self) -> None:
        with self._lock:
            p, self._proc = self._proc, None
            if p is None:
                return
            p.kill()
            p.wait()
            try:
                p.stdin.close()
            except OSError:
                pass

    def call(self, op: str, timeout_s: float = 30.0, **fields) -> dict:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self.close()
                if op in ("node", "release"):
                    raise SolverError("E_NO_HANDLE", "the solver stopped; solve again")
                self._start()
            self._next_id += 1
            try:
                self._proc.stdin.write(json.dumps({"id": self._next_id, "op": op, **fields}) + "\n")
                self._proc.stdin.flush()
                line = self._replies.get(timeout=timeout_s)
            except queue.Empty:
                self.close()
                raise SolverError("E_TIMEOUT", f"no reply to {op} within {timeout_s:.0f} s") from None
            except OSError:
                line = None
            if line is None:
                self.close()
                raise SolverError("E_WORKER_DEAD", f"the solver process died during {op}")
            reply = json.loads(line)
            if reply["id"] != self._next_id:
                self.close()
                raise SolverError("E_PROTOCOL", "reply out of order")
            if not reply["ok"]:
                raise SolverError(reply["code"], reply["error"])
            return reply

    def solve(self, spot: Spot, *, target_pct: float = 0.5, time_limit_s: float = 15.0) -> Solve:
        if len(parse_cards(spot.board)) < 4:
            raise SolverError("E_FLOP", "this solver handles turn and river only")
        s = spot.sizes
        r = self.call(
            "solve", timeout_s=time_limit_s + 30.0,
            board=spot.board, starting_pot=int(spot.pot), effective_stack=int(spot.stack),
            oop_range=_wire(spot.oop_range), ip_range=_wire(spot.ip_range),
            turn={"bet": s.turn_bet, "raise": s.turn_raise}, river={"bet": s.river_bet, "raise": s.river_raise},
            forced_line=list(spot.forced_line), target_exploitability_pct=target_pct,
            time_limit_ms=int(time_limit_s * 1000),
        )
        return Solve(self, r["handle"], self.generation, r["status"], r["exploitability_pct_pot"], r["solve_ms"])


def _wire(r: Range) -> list[float] | str:
    return r if isinstance(r, str) else [float(x) for x in r]


def prepare_range(r: Range, board: str, hero: tuple[str, str] | None = None) -> Range:
    """Zero blocked combos, scale the largest weight to 1, keep `hero` in (solverbot_mvp.md 6.4). Strings pass through."""
    if isinstance(r, str):
        return r
    v = np.array(r, dtype=float)
    if v.shape != (NUM_COMBOS,) or not np.isfinite(v).all() or (v < 0).any():
        raise ValueError(f"a range needs {NUM_COMBOS} finite, non-negative weights")
    for c in map(card_id, parse_cards(board)):
        v[[combo_index(c, other) for other in range(52) if other != c]] = 0.0
    if v.max() > 0:
        v /= v.max()
    if hero is not None:
        i = combo_index(card_id(hero[0]), card_id(hero[1]))
        v[i] = max(v[i], HERO_FLOOR)
    return v


def draw_action(freqs: tuple[float, ...], u: float) -> int:
    """First action whose cumulative frequency exceeds u; rounding leftovers go to the last one ever played."""
    total, acc = sum(freqs), 0.0
    for i, f in enumerate(freqs):
        acc += f / total
        if acc > u:
            return i
    return max(i for i, f in enumerate(freqs) if f > 0)


def street_spot(snap: Snapshot, oop_range: Range, ip_range: Range, sizes: Sizes = Sizes()) -> tuple[Spot, tuple[str, ...]]:
    """The spot at the start of the current street, and the actions played on it since."""
    if snap.street < 2:
        raise SolverError("E_FLOP", "this solver handles turn and river only")
    line = [h for h in snap.history if h.street == snap.street]
    added = [sum(h.add for h in line if h.seat == seat) for seat in (0, 1)]
    stack = min(snap.stacks[seat] + added[seat] for seat in (0, 1))
    return Spot("".join(snap.board), snap.pot - sum(added), stack, oop_range, ip_range, sizes), tuple(h.token for h in line)


@dataclass(frozen=True)
class Decision:
    token: str
    view: HandView
    status: str
    exploitability_pct: float
    solve_ms: int
    # True when the line had to be forced (an off-menu size, or an action the solver all but never takes).
    # The street's earlier actions then did not narrow the ranges, so the strategy is an approximation.
    forced: bool


def decide(client: PfsClient, snap: Snapshot, oop_range: Range, ip_range: Range, *, sizes: Sizes = Sizes(),
           target_pct: float = 0.5, time_limit_s: float = 15.0) -> Decision:
    """Solve the current turn or river street and draw the acting seat's action with the hand's own random number."""
    if not snap.legal:
        raise ValueError(f"seat {snap.seat} is not to act")
    spot, line = street_spot(snap, oop_range, ip_range, sizes)
    ranges = [prepare_range(r, spot.board, snap.hole_own if seat == snap.seat else None)
              for seat, r in enumerate((oop_range, ip_range))]
    spot = replace(spot, oop_range=ranges[0], ip_range=ranges[1])

    def ask(s: Spot) -> tuple[Solve, NodeView | None]:
        with client.solve(s, target_pct=target_pct, time_limit_s=time_limit_s) as solve:
            try:
                return solve, solve.node(line)
            except SolverError as e:
                if e.code != "E_NOT_IN_TREE" or s.forced_line:
                    raise
                return solve, None

    solve, node = ask(spot)
    ms, forced = solve.solve_ms, False
    if node is None or _opponent_vanished(node, spot, 1 - snap.seat):
        solve, node = ask(replace(spot, forced_line=line))
        ms, forced = ms + solve.solve_ms, True
    if node.player != snap.seat:
        raise SolverError("E_PROTOCOL", f"solver has seat {node.player} to act, engine has seat {snap.seat}")
    view = node.hand(snap.hole_own)
    token = view.actions[draw_action(view.freqs, snap.rng_u)]
    return Decision(token, view, solve.status, solve.exploitability_pct, ms, forced)


def _opponent_vanished(node: NodeView, spot: Spot, opp: int) -> bool:
    start = (spot.oop_range, spot.ip_range)[opp]
    if isinstance(start, str):
        return float(node.range(opp).sum()) < 1.0     # under one combo left
    return float(node.range(opp).sum()) < MIN_OPPONENT_REACH * float(start.sum())
