"""Play heads-up against the SolverBot in a browser on this computer.

    python -m ui.server            # then open http://127.0.0.1:8765

One local player, one table. The page polls GET /api/state and posts to /api/act and /api/next. The bot's cards are
sent only after a showdown. Finished hands are appended to data/hands/<session>.jsonl. After each hand a second solver grades
the human's decisions (agent/review.py); GET /api/review/<hand> returns the grades, also saved as <session>-review.jsonl.
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import secrets
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agent.review import Reviewer
from agent.solverbot import SolverBot
from engine.deal import make_deal
from engine.evaluator import _tables
from engine.hand import STREET_NAMES, Hand, IllegalAction
from engine.menus import V1G
from oracle.pfs_client import PfsClient

ROOT = Path(__file__).resolve().parent
STACK = 20_000


class Rejected(Exception):
    def __init__(self, status: int, reason: str):
        super().__init__(reason)
        self.status = status


class Table:
    """The game. The web threads read state and apply the human's actions; one thread runs the bot."""

    def __init__(self, bot, save_dir: Path | None = None, seed: int | None = None, reviewer=None):
        self.bot, self.save_dir, self.reviewer = bot, save_dir, reviewer
        self.to_review: queue.Queue = queue.Queue()
        self.reviews: dict[int, list[dict]] = {}
        self.seed = secrets.randbits(63) if seed is None else seed     # never sent to the page
        self.session = time.strftime("%Y%m%d-%H%M%S")
        self.lock = threading.Lock()
        self.wake: queue.Queue = queue.Queue()
        self.hand_no, self.net, self.results = -1, 0, []
        self.thinking_since: float | None = None
        self.error = ""
        self._deal()
        threading.Thread(target=self._bot_loop, daemon=True).start()
        if reviewer is not None:
            threading.Thread(target=self._review_loop, daemon=True).start()

    # ---------------------------------------------------------------- game
    def _deal(self) -> None:
        self.hand_no += 1
        self.human = 1 - self.hand_no % 2                              # the human starts on the button
        self.hand = Hand(make_deal(self.seed, self.hand_no), STACK, V1G, hand_id=f"{self.session}-{self.hand_no}")
        self.sources: list[str] = []
        self.error = ""
        self._hand_to_bot()

    def _hand_to_bot(self) -> None:
        if not self.hand.over and self.hand.actor != self.human:
            self.thinking_since = time.monotonic()
        self.wake.put(self.hand)

    def _bot_loop(self) -> None:
        while True:
            hand = self.wake.get()
            try:
                while True:
                    with self.lock:
                        if hand is not self.hand or hand.over:
                            break
                        mine = hand.actor != self.human
                        snap = hand.snapshot(1 - self.human)
                    if not mine:
                        self.bot.observe(snap)                         # solve ahead while the human thinks
                        break
                    d = self.bot.act(snap)
                    with self.lock:
                        if hand is not self.hand:
                            break
                        self.sources.append(d.source)
                        hand.apply(d.token)
                        self.thinking_since = None if hand.over or hand.actor == self.human else time.monotonic()
                        self._finish()
            except Exception:
                traceback.print_exc()
                with self.lock:
                    if hand is self.hand and hand.actor != self.human:
                        self.error, self.thinking_since = "The bot hit an error, so this hand is void.", None

    def _review_loop(self) -> None:
        while True:
            hand, seat, row = self.to_review.get()
            try:
                grades = [g.as_dict() for g in self.reviewer.review(hand, seat)]
            except Exception:
                traceback.print_exc()
                with self.lock:
                    row["review"] = "failed"
                continue
            wrong = [g for g in grades if g["verdict"] == "mistake"]
            with self.lock:
                self.reviews[row["hand"]] = grades
                row.update(review="done", mistakes=len(wrong), cost=sum(g["cost"] or 0 for g in wrong),
                           graded=sum(g["trust"] == "solved" for g in grades))
            if self.save_dir:
                with (self.save_dir / f"{self.session}-review.jsonl").open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"hand": row["hand"] - 1, "grades": grades}) + "\n")

    def review(self, hand: int) -> dict:
        with self.lock:
            row = next((r for r in self.results if r["hand"] == hand), None)
            if row is None:
                raise Rejected(404, "No such hand.")
            return {**row, "grades": self.reviews.get(hand, [])}

    def _finish(self) -> None:
        if not self.hand.over:
            return
        won = int(self.hand.payoffs()[self.human])
        self.net += won
        self.results.append({"hand": self.hand_no + 1, "won": won, "review": "working" if self.reviewer else "off"})
        if self.save_dir:
            self.save_dir.mkdir(parents=True, exist_ok=True)
            row = {"hand": self.hand_no, "human_seat": self.human, "won": won, "deck": list(self.hand.deal.deck[:9]),
                   "deal_key": self.hand.deal.deal_key, "actions": [h.token for h in self.hand.history], "bot_sources": self.sources}
            with (self.save_dir / f"{self.session}.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        if self.reviewer:
            self.to_review.put((self.hand, self.human, self.results[-1]))

    def act(self, seq, kind, to=None) -> None:
        with self.lock:
            h = self.hand
            if h.over or self.error or h.actor != self.human or seq != len(h.history):
                raise Rejected(409, "It is not your turn.")
            if kind not in ("fold", "check", "call", "raise", "allin"):
                raise Rejected(422, "Unknown action.")
            token = kind
            if kind == "raise":
                if type(to) is not int:
                    raise Rejected(422, "Enter a whole number of chips.")
                token = f"{'raise' if h.street == 0 or max(h.state.bets) else 'bet'}:{to}"
            try:
                h.apply(token)
            except IllegalAction as e:
                raise Rejected(422, str(e)) from e
            self._finish()
            self._hand_to_bot()

    def next(self, seq) -> None:
        with self.lock:
            if seq != len(self.hand.history) or not (self.hand.over or self.error):
                raise Rejected(409, "This hand is not over.")
            self._deal()

    # ---------------------------------------------------------------- what the page may see
    def state(self) -> dict:
        with self.lock:
            h, me = self.hand, self.human
            snap = h.snapshot(me)
            over, folded = h.over, bool(h.history) and h.history[-1].token == "fold"
            out = {"session": self.session, "hand": self.hand_no + 1, "seq": len(h.history), "button": me == 1, "hole": snap.hole_own, "board": snap.board,
                   "street": STREET_NAMES[snap.street], "pot": sum(x.add for x in h.history) + 150, "over": over, "error": self.error,
                   "stacks": [snap.stacks[me], snap.stacks[1 - me]], "bets": [snap.bets[me], snap.bets[1 - me]],
                   "log": [{"street": STREET_NAMES[x.street], "you": x.seat == me, "token": x.token} for x in h.history],
                   "net": self.net, "results": [dict(r) for r in self.results[-50:]], "hands": len(self.results),
                   "thinking": None if self.thinking_since is None else round(time.monotonic() - self.thinking_since, 1)}
            if over:
                out.update(won=self.results[-1]["won"], folded=folded, bot_hole=None if folded else h.snapshot(1 - me).hole_own)
            elif h.actor == me and not self.error:
                b = snap.bounds
                out["turn"] = {"fold": b.can_fold and not b.can_check, "call": b.call_add, "min": b.agg_min_to, "max": b.agg_max_to,
                               "sizes": self._sizes(snap)}
            return out

    @staticmethod
    def _sizes(snap) -> list[dict]:
        b = snap.bounds
        if b.agg_min_to is None:
            return []
        faced, pot = max(snap.bets), snap.pot + b.call_add
        if snap.street == 0:
            picks = [(f"{m}x", round(faced * m)) for m in ((2, 2.5, 3) if faced == 100 else (3, 3.5, 4) if faced < 500 else (2, 2.2, 2.5))]    # the middle one is the solution's
        elif faced:
            picks = [(f"{m}x", round(faced * m)) for m in (2.5, 3.5)] + [("Pot", faced + pot)]
        else:
            picks = [("33%", round(pot / 3)), ("50%", pot // 2), ("75%", pot * 3 // 4), ("Pot", pot)]
        seen, out = set(), []
        for label, to in picks:
            if b.agg_min_to <= to < b.agg_max_to and to not in seen:
                seen.add(to)
                out.append({"label": label, "to": to})
        return out


def make_server(table: Table, port: int = 8765) -> ThreadingHTTPServer:
    page = (ROOT / "table.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: bytes, kind: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: dict) -> None:
            self._send(status, json.dumps(data).encode())

        def _local(self) -> bool:
            """Refuse other web sites that point a name at this computer."""
            if self.headers.get("Host", "").rsplit(":", 1)[0] in ("127.0.0.1", "localhost"):
                return True
            self._json(403, {"error": "Open this page at 127.0.0.1."})
            return False

        def do_GET(self) -> None:
            if not self._local():
                return
            if self.path == "/":
                self._send(200, page, "text/html")
            elif self.path == "/api/state":
                self._json(200, table.state())
            elif self.path.startswith("/api/review/") and self.path[12:].isdecimal():
                try:
                    self._json(200, table.review(int(self.path[12:])))
                except Rejected as e:
                    self._json(e.status, {"error": str(e)})
            else:
                self._json(404, {"error": "Not found."})

        def do_POST(self) -> None:
            if not self._local():
                return
            try:
                if self.headers.get("Content-Type", "").split(";")[0] != "application/json":     # blocks cross-site forms
                    raise Rejected(415, "Send JSON.")
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n)) if 0 < n < 10_000 else None
                if not isinstance(body, dict):
                    raise Rejected(400, "Send a JSON object.")
                if self.path == "/api/act":
                    table.act(body.get("seq"), body.get("kind"), body.get("to"))
                elif self.path == "/api/next":
                    table.next(body.get("seq"))
                else:
                    raise Rejected(404, "Not found.")
                self._json(200, table.state())
            except Rejected as e:
                self._json(e.status, {"error": str(e)})
            except ValueError:
                self._json(400, {"error": "Send valid JSON."})

        def log_message(self, *a) -> None:
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8765)))
    ap.add_argument("--library", help="folder of solved flops from the Colab notebook (precompute/)")
    a = ap.parse_args()
    library = None
    if a.library:
        from oracle.flop_library import FlopLibrary
        library = FlopLibrary(a.library)
        print(f"{len(library)} solved flops loaded")
    _tables()
    # the reviewer has its own solver on half the cores, so the next hand need not wait for it
    with PfsClient() as client, PfsClient(threads=max(1, (os.cpu_count() or 2) // 2)) as second:
        table = Table(SolverBot(client, library=library), ROOT.parent / "data" / "hands", reviewer=Reviewer(second, library=library))
        server = make_server(table, a.port)
        print(f"Table ready at http://127.0.0.1:{a.port}  (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
