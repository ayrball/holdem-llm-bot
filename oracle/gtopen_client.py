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
import json
import os
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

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
    # v1g_nolead: v1g without the big blind betting first on the flop, for single-raised pots. v1g leads 0.0-0.6% there
    # and playing v1g_nolead in its place costs nothing measurable (docs/STATUS.md). 9 GB whole; GTOpen solves it in parts on less.
    "v1g_nolead": {
        "oop": [{"bet": "", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "100", "raise": "2.5x", "donk": ""}],
        "ip": [{"bet": "33 75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "100", "raise": "2.5x", "donk": ""}],
        "max_raises": 1, "add_allin": False, "allin_threshold": 85.0,
    },
    # v1g_limp: for a pot of only 2 bb, where the 33% bet of v1g would be smaller than the 1 bb minimum
    "v1g_limp": {
        "oop": [{"bet": "75", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "100", "raise": "2.5x", "donk": ""}],
        "ip": [{"bet": "50 100", "raise": "2.5x", "donk": ""}, {"bet": "66", "raise": "2.5x", "donk": ""}, {"bet": "100", "raise": "2.5x", "donk": ""}],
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
        if self._alive():
            return
        env = dict(os.environ)
        if NVRTC_BIN.exists():
            var = "PATH" if os.name == "nt" else "LD_LIBRARY_PATH"
            env[var] = str(NVRTC_BIN) + os.pathsep + env.get(var, "")
        env["SOLVER_GPU"] = "1" if self.gpu else "0"
        env["PORT"] = str(self.port)
        if self.gpu_mem_mb:
            env["SOLVER_GPU_MEM_MB"] = str(self.gpu_mem_mb)
        log = open(self.log_path, "a", encoding="utf-8") if self.log_path else subprocess.DEVNULL
        self.proc = subprocess.Popen([str(SERVER_EXE)], cwd=GTOPEN, env=env, stdout=log, stderr=subprocess.STDOUT)
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self._alive():
                return
            if self.proc.poll() is not None:
                raise RuntimeError(f"gto-server exited with {self.proc.returncode}; see {self.log_path}")
            time.sleep(0.25)
        raise RuntimeError("gto-server did not come up")

    def _alive(self) -> bool:
        try:
            return requests.get(self.base + "/api/status", timeout=2).status_code == 200
        except requests.RequestException:
            return False

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(timeout=10)

    # --- API ---------------------------------------------------------------
    def _post(self, path: str, body: dict, timeout: float = 600) -> dict:
        r = requests.post(self.base + path, json=body, timeout=timeout)
        if r.status_code != 200:
            raise RuntimeError(f"{path} -> {r.status_code}: {r.text[:500]}")
        return r.json()

    def status(self) -> dict:
        return requests.get(self.base + "/api/status", timeout=30).json()

    def build_spot(self, board: str, range_oop: str, range_ip: str, pot: float, stack: float, menu: str = "v1g") -> dict:
        m = MENUS[menu]
        body = {"board": board, "range_oop": range_oop, "range_ip": range_ip, "starting_pot": pot, "effective_stack": stack,
                "rake_pct": 0.0, "rake_cap": 0.0, "allin_threshold": m["allin_threshold"], "add_allin": m["add_allin"],
                "max_raises": m["max_raises"], "oop": m["oop"], "ip": m["ip"]}
        return self._post("/api/spot", body)

    def solve(self, max_iterations: int = 3000, target_pct: float = 0.5, check_every: int = 10, algorithm: str | None = None,
              poll: float = 0.5, timeout: float = 1800) -> dict:
        body = {"max_iterations": max_iterations, "target_exploit_pct": target_pct, "check_every": check_every}
        if algorithm:
            body["algorithm"] = algorithm
        self._post("/api/solve", body)
        t0 = time.time()
        while True:
            st = self.status()
            if st["state"] in ("done", "stopped", "ready", "idle"):
                return st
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


def dump_tree(srv: GTOpenServer, out_path: Path, max_nodes: int = 2000, turn_cards: int = 4, river_cards: int = 3,
              first_street_only: bool = False) -> dict:
    """BFS over action nodes; chance nodes expand to a sampled card subset, or to nothing with first_street_only.
    Returns counts."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    nodes = hands = 0
    salt = 0
    t0 = time.time()
    queue: deque[list[dict]] = deque([[]])
    import gzip
    opener = (lambda: gzip.open(out_path, "wt", encoding="utf-8")) if out_path.suffix == ".gz" else (lambda: out_path.open("w", encoding="utf-8"))
    with opener() as f:
        while queue and nodes < max_nodes:
            path = queue.popleft()
            v = srv.node(path)
            kind = v["node_type"]
            if kind == "action":
                p = v["player"] or 0
                rec = {"path": path, "street": v["street"], "board": v["board"], "pot": v["pot"], "put": v["put"], "player": p,
                       "actions": v["actions"], "hands": hand_rows(v, p, True), "opp_hands": hand_rows(v, 1 - p, False)}
                f.write(json.dumps(rec) + "\n")
                nodes += 1
                hands += len(rec["hands"])
                for i in range(len(v["actions"])):
                    queue.append(path + [{"type": "action", "index": i}])
            elif kind == "chance" and not first_street_only:
                cards = v.get("available_cards") or []
                k = turn_cards if v["street"] <= 1 else river_cards
                salt += 1
                for c in pick_cards(cards, k, salt):
                    queue.append(path + [{"type": "card", "card": c}])
    return {"dump_nodes": nodes, "dump_hand_rows": hands, "dump_s": round(time.time() - t0, 2), "queued_left": len(queue)}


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
            summary.update(dump_tree(srv, Path(args.dump), args.max_nodes, args.turn_cards, args.river_cards))
        print(json.dumps(summary))
    finally:
        if not args.keep_server:
            srv.stop()


if __name__ == "__main__":
    main()
