"""Client for GTOpen's HTTP server: GPU flop solves plus per-node, per-hand strategy/EV dumps.

The server (third_party/GTOpen, `cargo build --release -p server --features gpu`) solves on the GPU
when built with the feature and SOLVER_GPU != 0. This module starts it as a subprocess with the pip
NVRTC runtime on PATH, builds a spot, runs the solve, polls status, then walks the tree with
POST /api/node and writes JSON Lines: one record per action node with the acting player's hands
(weight, reach, valid, equity, EV, strategy per action, EV per action) and the opponent's hands
(reach/EV only). Chance nodes expand to a deterministic sample of turn and river cards.

Usage (test):
  python oracle/gtopen_client.py --board Ks7h2d --pot 500 --stack 19750 --menu v1g \
      --dump oracle/spike/gpu/runs/dump_Ks7h2d.jsonl --max-nodes 400 --turn-cards 3 --river-cards 2
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import re
import socket
import os
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import psutil
import requests

ROOT = Path(__file__).resolve().parent.parent
# GTOPEN_DIR overrides the checkout location (the Colab notebook clones it elsewhere).
GTOPEN = Path(os.environ.get("GTOPEN_DIR", ROOT / "third_party" / "GTOpen"))
EXE_SUFFIX = ".exe" if os.name == "nt" else ""


def gtopen_bin(name: str) -> Path:
    return GTOPEN / "target" / "release" / f"{name}{EXE_SUFFIX}"


SERVER_EXE = gtopen_bin("gto-server")
# Optional pip NVRTC runtime (Windows setup). On Linux/Colab the system CUDA libraries are used when present.
NVRTC_BIN = GTOPEN / ".cuda-nvrtc" / "nvidia" / "cuda_nvrtc" / ("bin" if os.name == "nt" else "lib")

# Bet menus in GTOpen's size grammar: "33 75" (% pot), "2.5x" (raise multiple), "a" (all-in).
# v1g (chosen 2026-10-16): one raise per street plus all-in; OOP flop 75%, IP flop 33/75%, turn 66%, river 100%.
# 890k nodes / ~10 GB VRAM at 200bb single-raised pots, 10-11 s per flop on the RTX 5070 Ti. v1g_r50100 adds a
# 50% river size (1.57M nodes, ~17 GB estimate) and only fits with --gpu-mem-mb 16300; it ran 11-86 s.
MENUS = {
    "v1g_r50100": {
        "oop": [{"bet": "75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "50 100", "raise": "2.5x", "donk": ""}],
        "ip": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "50 100", "raise": "2.5x", "donk": ""}],
        "max_raises": 1, "add_allin": False, "allin_threshold": 85.0,
    },
    "v1g": {
        "oop": [{"bet": "75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "100", "raise": "2.5x", "donk": ""}],
        "ip": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "100", "raise": "2.5x", "donk": ""}],
        "max_raises": 1, "add_allin": False, "allin_threshold": 85.0,
    },
    # v2big: for 80-96 GB Colab cards (A100 80GB, RTX PRO 6000). Two flop sizes for both players, OOP donk
    # leads on turn and river, two raises per street. Estimate 80.5 GB (200bb SRP): too tight for 80 GB, so use it
# for 3-bet pots (20.6 GB) or on a 96 GB RTX PRO 6000 only.
    "v2big": {
        "oop": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": "33"}, {"bet": "50 100", "raise": "2.5x", "donk": "50"}],
        "ip": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "50 100", "raise": "2.5x", "donk": ""}],
        "max_raises": 2, "add_allin": False, "allin_threshold": 85.0,
    },
    # v2mid: v2big with one raise per street. Adds OOP turn/river leads and a second OOP flop size.
    # Server VRAM estimate 35.0 GB (200bb SRP, Preflop-Lab ranges) -> A100 40GB class.
    "v2mid": {
        "oop": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": "33"}, {"bet": "50 100", "raise": "2.5x", "donk": "50"}],
        "ip": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "50 100", "raise": "2.5x", "donk": ""}],
        "max_raises": 1, "add_allin": False, "allin_threshold": 85.0,
    },
    # v2nodonk: two raises per street, no OOP leads. Estimate 56.4 GB (200bb SRP) -> A100 80GB class.
    "v2nodonk": {
        "oop": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "50 100", "raise": "2.5x", "donk": ""}],
        "ip": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "50 100", "raise": "2.5x", "donk": ""}],
        "max_raises": 2, "add_allin": False, "allin_threshold": 85.0,
    },
    "v1_full": {
        "oop": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "50 100", "raise": "2.5x", "donk": ""}],
        "ip": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "50 100", "raise": "2.5x", "donk": ""}],
        "max_raises": 10, "add_allin": True, "allin_threshold": 85.0,
    },
}

# Approximate HU ranges used by the spike (sizing only; not the project's preflop solution).
BTN_OPEN = "22+, A2s+, A2o+, K2s+, K2o+, Q2s+, Q4o+, J2s+, J7o+, T2s+, T7o+, 92s+, 97o+, 84s+, 86o+, 74s+, 76o, 63s+, 53s+, 43s"
BB_CALL = "TT-22, ATs-A2s, AJo-A2o, KQs-K2s, KQo-K5o, Q4s+, Q8o+, J6s+, J8o+, T6s+, T8o+, 96s+, 98o, 85s+, 75s+, 64s+, 54s"


def spot_request(board, range_oop, range_ip, pot, stack, menu):
    return {"board": board, "range_oop": range_oop, "range_ip": range_ip,
            "starting_pot": pot, "effective_stack": stack, "rake_pct": 0.0,
            "rake_cap": 0.0, **MENUS[menu]}


def check_solution(st: dict, target: float, gpu: bool) -> None:
    if st.get("state") != "done" or st.get("error"):
        raise RuntimeError(f"solve {st.get('state')}: {st.get('error')}")
    if gpu and st.get("gpu") is not True:
        raise RuntimeError(f"GPU required: {st.get('gpu_note', '')}")
    value = st.get("exploit_pct")
    if (type(value) not in (int, float) or not math.isfinite(value)
            or not 0 <= value <= target or not math.isfinite(target)
            or type(st.get("iteration")) is not int or st["iteration"] <= 0):
        raise RuntimeError(f"invalid solve result: {value}% (target {target}%)")


def verify_export(st: dict, request: dict, result: dict | None = None) -> None:
    if st.get("spot_request") != request or (st.get("tree") or {}).get("board") != request["board"]:
        raise RuntimeError("server board or configuration changed")
    if result is not None and st != result:
        raise RuntimeError("solve changed during export")


class GTOpenServer:
    """Owns a gto-server subprocess."""

    def __init__(self, port: int = 3737, gpu: bool = True, log_path: Path | None = None, gpu_mem_mb: int | None = None):
        self.gpu_mem_mb = gpu_mem_mb
        self.port = port
        self.base = f"http://127.0.0.1:{port}"
        self.gpu = gpu
        self.proc: subprocess.Popen | None = None
        self.log_path = log_path

    def start(self, timeout: float = 60.0) -> None:
        if not 1 <= self.port <= 65535:
            raise ValueError("invalid server port")
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", self.port))
            except OSError as exc:
                raise RuntimeError(f"port {self.port} unavailable, select another --port") from exc
        env = dict(os.environ)
        if NVRTC_BIN.exists():
            var = "PATH" if os.name == "nt" else "LD_LIBRARY_PATH"
            env[var] = str(NVRTC_BIN) + os.pathsep + env.get(var, "")
        env["SOLVER_GPU"] = "1" if self.gpu else "0"
        env["PORT"] = str(self.port)
        if self.gpu_mem_mb:
            env["SOLVER_GPU_MEM_MB"] = str(self.gpu_mem_mb)
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = self.log_path.open("a", encoding="utf-8") if self.log_path else None
        try:
            self.proc = subprocess.Popen([str(SERVER_EXE)], cwd=GTOPEN, env=env,
                                         stdout=log or subprocess.DEVNULL, stderr=subprocess.STDOUT)
        finally:
            if log:
                log.close()
        self.http = requests.Session()
        self.http.trust_env = False
        try:
            deadline = time.monotonic() + timeout
            child = psutil.Process(self.proc.pid)
            while time.monotonic() < deadline:
                self._check_process()
                # Another worker can win the bind after the port probe.
                if any(c.status == psutil.CONN_LISTEN and c.laddr == ("127.0.0.1", self.port)
                       for c in child.net_connections(kind="tcp4")):
                    self.status()
                    return
                time.sleep(0.25)
            raise RuntimeError("gto-server did not come up")
        except BaseException:
            self.stop()
            raise

    def _check_process(self) -> None:
        if not self.proc or self.proc.poll() is not None:
            raise RuntimeError(f"gto-server exited, see {self.log_path}")

    def stop(self) -> None:
        if self.proc:
            self.http.close()
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=10)

    # --- API ---------------------------------------------------------------
    def _post(self, path: str, body: dict, timeout: float = 600) -> dict:
        self._check_process()
        r = self.http.post(self.base + path, json=body, timeout=timeout)
        if r.status_code != 200:
            raise RuntimeError(f"{path} -> {r.status_code}: {r.text[:500]}")
        return r.json()

    def status(self) -> dict:
        self._check_process()
        response = self.http.get(self.base + "/api/status", timeout=30)
        response.raise_for_status()
        return response.json()

    def build_spot(self, board: str, range_oop: str, range_ip: str, pot: float, stack: float, menu: str = "v1g") -> dict:
        self.request = spot_request(board, range_oop, range_ip, pot, stack, menu)
        info = self._post("/api/spot", self.request)
        ready = self.status()
        verify_export(ready, self.request)
        if ready["state"] != "ready" or ready["tree"] != info:
            raise RuntimeError("server did not install the requested tree")
        return info

    def solve(self, max_iterations: int = 3000, target_pct: float = 0.5, check_every: int = 10, algorithm: str | None = None,
              poll: float = 0.5, timeout: float = 1800) -> dict:
        body = {"max_iterations": max_iterations, "target_exploit_pct": target_pct, "check_every": check_every}
        if algorithm:
            body["algorithm"] = algorithm
        ready = self.status()
        verify_export(ready, self.request)
        if ready.get("state") != "ready":
            raise RuntimeError("server configuration changed before solve")
        if self.gpu and not ready["tree"]["gpu_available"]:
            raise RuntimeError("GPU unavailable")
        self._post("/api/solve", body)
        t0 = time.time()
        while True:
            st = self.status()
            if st["state"] != "running" or st.get("error"):
                check_solution(st, target_pct, self.gpu)
                verify_export(st, self.request)
                return st
            if self.gpu and not st.get("gpu") and st.get("gpu_note"):
                self._post("/api/stop", {})
                raise RuntimeError(st["gpu_note"])
            if time.time() - t0 > timeout:
                self._post("/api/stop", {})
                raise TimeoutError("solve timed out")
            time.sleep(poll)

    def node(self, path: list[dict]) -> dict:
        return self._post("/api/node", {"path": path}, timeout=600)


def pick_cards(cards: list[str], k: int, salt: int) -> list[str]:
    if k <= 0 or k >= len(cards):
        return list(cards)
    n = len(cards)
    return [cards[(j * n // k + salt) % n] for j in range(k)]


def hand_rows(view: dict, p: int, with_strategy: bool) -> list[dict]:
    out = []
    for h in view["players"][p]["hands"]:
        if h.get("weight", 0) <= 0:
            continue
        row = {"combo": h["combo"], "weight": h["weight"], "reach": h["reach"], "valid": h["valid"], "eq": h.get("eq"), "ev": h.get("ev")}
        if with_strategy:
            row["strategy"] = h.get("strategy")
            row["evs"] = h.get("evs")
        out.append(row)
    return out


CARD = re.compile(r"[2-9TJQKA][cdhs]")


def validate_decision(row, request) -> bool:
    """Validate a raw node and report whether it offers a live choice."""
    board = row["board"]
    dealt = [step["card"] for step in row["path"] if step["type"] == "card"]
    if (len(set(board)) != len(board) or not all(map(CARD.fullmatch, board))
            or "".join(board) != request["board"] + "".join(dealt)
            or len(board) != row["street"] + 3 or len(board) > 5):
        raise ValueError("invalid decision board")
    actions = row["actions"]
    if (row["player"] not in (0, 1) or not actions or not row["opp_hands"]
            or not all(a["kind"] and a["amount"] >= 0 for a in actions)
            or len({(a["kind"], a["amount"]) for a in actions}) != len(actions)
            or row["pot"] <= 0 or len(row["put"]) != 2 or min(row["put"]) < 0
            or (not row["path"] and row["pot"] != request["starting_pot"])):
        raise ValueError("invalid decision")
    live = False
    for hand in row["hands"]:
        # The solver can omit values for unreachable hands and negligible opponent mass.
        if hand["reach"] < 0:
            raise ValueError("negative hand reach")
        if hand["reach"] == 0 or hand["valid"] <= 1e-9:
            continue
        strategy, evs = hand["strategy"], hand["evs"]
        if (not strategy or len(strategy) != len(actions) or not evs or len(evs) != len(actions)
                or min(strategy) < 0 or max(strategy) > 1 or abs(sum(strategy) - 1) > 1e-5):
            raise ValueError("invalid strategy or action values")
        combo = hand["combo"]
        a, b = combo[:2], combo[2:]
        if (not CARD.fullmatch(a) or not CARD.fullmatch(b) or a == b or a in board or b in board
                or hand["eq"] is None or not 0 <= hand["eq"] <= 1
                or hand["ev"] is None or None in evs
                or not math.isfinite(hand["ev"]) or not all(map(math.isfinite, evs))):
            raise ValueError("invalid live hand")
        if not live:
            mix = sum(prob * ev for prob, ev in zip(strategy, evs))
            live = abs(mix - hand["ev"]) <= 0.01
    if not row["path"] and not live:
        raise ValueError("no live hands at root")
    return live and len(actions) > 1


def dump_tree(srv: GTOpenServer, out_path: Path, max_nodes: int = 2000, turn_cards: int = 4, river_cards: int = 3) -> dict:
    """BFS over action nodes; chance nodes expand to a sampled card subset. Returns counts."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    nodes = hands = live_choices = 0
    salt = 0
    t0 = time.time()
    queue: deque[list[dict]] = deque([[]])
    digest = hashlib.sha256()
    write_s = 0.0
    stream = gzip.open(out_path, "wb", compresslevel=1) if out_path.suffix == ".gz" else out_path.open("wb")
    with stream as f:
        while queue and nodes < max_nodes:
            path = queue.popleft()
            v = srv.node(path)
            kind = v["node_type"]
            if not path and kind != "action":
                raise ValueError("missing root decision")
            if kind == "action":
                p = v["player"]
                rec = {"path": path, "street": v["street"], "board": v["board"], "pot": v["pot"], "put": v["put"], "player": p,
                       "actions": v["actions"], "hands": hand_rows(v, p, True), "opp_hands": hand_rows(v, 1 - p, False)}
                live_choices += validate_decision(rec, srv.request)
                start = time.perf_counter()
                line = (json.dumps(rec, separators=(",", ":"), allow_nan=False) + "\n").encode()
                digest.update(line)
                f.write(line)
                write_s += time.perf_counter() - start
                nodes += 1
                hands += len(rec["hands"])
                for i in range(len(v["actions"])):
                    queue.append(path + [{"type": "action", "index": i}])
            elif kind == "chance":
                cards = v.get("available_cards") or []
                if not cards:
                    raise ValueError("missing chance cards")
                k = turn_cards if v["street"] <= 1 else river_cards
                salt += 1
                for c in pick_cards(cards, k, salt):
                    queue.append(path + [{"type": "card", "card": c}])
            elif kind not in ("terminal_fold", "terminal_showdown"):
                raise ValueError(f"unknown node type {kind}")
    if not live_choices:
        raise ValueError("no live decision with multiple actions")
    return {"live_choice_nodes": live_choices, "content_sha256": digest.hexdigest(), "write_s": round(write_s, 3),
            "dump_nodes": nodes, "dump_hand_rows": hands, "dump_s": round(time.time() - t0, 2), "queued_left": len(queue)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--board", default="Ks7h2d")
    ap.add_argument("--pot", type=float, default=500)
    ap.add_argument("--stack", type=float, default=19750)
    ap.add_argument("--oop", default=BB_CALL)
    ap.add_argument("--ip", default=BTN_OPEN)
    ap.add_argument("--menu", default="v1g", choices=sorted(MENUS))
    ap.add_argument("--target", type=float, default=0.5)
    ap.add_argument("--max-iter", type=int, default=3000)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--port", type=int, default=3737)
    ap.add_argument("--dump")
    ap.add_argument("--max-nodes", type=int, default=2000)
    ap.add_argument("--turn-cards", type=int, default=4)
    ap.add_argument("--river-cards", type=int, default=3)
    ap.add_argument("--keep-server", action="store_true")
    ap.add_argument("--gpu-mem-mb", type=int, help="override GTOpen's VRAM budget (SOLVER_GPU_MEM_MB)")
    ap.add_argument("--no-solve", action="store_true", help="build the spot and print the tree/VRAM estimate only")
    args = ap.parse_args()

    srv = GTOpenServer(port=args.port, gpu=not args.cpu, log_path=ROOT / "oracle" / "spike" / "gpu" / "runs" / "gto-server.log", gpu_mem_mb=args.gpu_mem_mb)
    srv.start()
    try:
        t0 = time.time()
        info = srv.build_spot(args.board, args.oop, args.ip, args.pot, args.stack, args.menu)
        build_s = time.time() - t0
        print("tree:", json.dumps(info)[:300], file=sys.stderr)
        if args.no_solve:
            print(json.dumps({"ok": True, "tree": info, "build_s": round(build_s, 2)}))
            return
        t1 = time.time()
        st = srv.solve(args.max_iter, args.target)
        solve_s = time.time() - t1
        summary = {"ok": st["state"] == "done", "state": st["state"], "gpu": st.get("gpu"), "gpu_note": st.get("gpu_note", ""),
                   "iterations": st["iteration"], "exploitability_pct_pot": st["exploit_pct"], "elapsed_secs": st["elapsed_secs"],
                   "build_s": round(build_s, 2), "solve_wall_s": round(solve_s, 2), "error": st.get("error", ""), "tree": info}
        if args.dump:
            verify_export(srv.status(), srv.request, st)
            summary.update(dump_tree(srv, Path(args.dump), args.max_nodes, args.turn_cards, args.river_cards))
        print(json.dumps(summary))
    finally:
        if not args.keep_server:
            srv.stop()


if __name__ == "__main__":
    main()
