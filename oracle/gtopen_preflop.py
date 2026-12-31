"""Heads-up preflop ranges from GTOpen's Preflop Lab (continuation-model preflop solve).

Builds a 2-seat game (seat 0 = SB/button acts first, seat 1 = BB), solves it, then exports the
postflop inputs (ranges, pot, effective stack) at the heads-up flop nodes we care about:
  - open-call:  SB raises, BB calls            -> single-raised pot
  - 3bet-call:  SB raises, BB 3-bets, SB calls -> 3-bet pot
Writes oracle/preflop/hu<stack>bb.json with the exports and the root/response frequencies.

Caveat (from GTOpen's docs): preflop leaves use an approximate continuation model, not a full
postflop solve. Treat the ranges as a calibrated starting point, to be validated against the
plan's own preflop CFR+ later.

Usage: python oracle/gtopen_preflop.py --stack 200 --open 2.5 --threebet 3.5 --fourbet 2.2
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gtopen_client import GTOpenServer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "oracle" / "preflop"


class PreflopLab:
    def __init__(self, srv: GTOpenServer):
        self.srv = srv
        self.base = srv.base

    def _post(self, path: str, body: dict, params: dict | None = None, timeout: float = 600) -> dict:
        r = requests.post(self.base + path, json=body, params=params, timeout=timeout)
        if r.status_code != 200:
            raise RuntimeError(f"{path} -> {r.status_code}: {r.text[:600]}")
        return r.json()

    def build(self, cfg: dict) -> dict:
        return self._post("/api/preflop/spot", cfg)

    def status(self) -> dict:
        return requests.get(self.base + "/api/preflop/status", timeout=30).json()

    def solve(self, iterations: int, target_gap: float, check_every: int = 50, timeout: float = 3600) -> dict:
        self._post("/api/preflop/solve", {"iterations": iterations, "check_every": check_every, "target_gap": target_gap})
        t0 = time.time()
        last = ""
        while True:
            st = self.status()
            line = f"{st.get('state')}/{st.get('phase')} iter {st.get('iteration')} gaps {st.get('gaps') or st.get('gap')} gpu {st.get('gpu')}"
            if line != last:
                print(line, file=sys.stderr, flush=True)
                last = line
            if st.get("state") in ("done", "stopped", "idle"):
                return st
            if time.time() - t0 > timeout:
                self._post("/api/preflop/stop", {})
                raise TimeoutError("preflop solve timed out")
            time.sleep(1.0)

    def node(self, path: list[int]) -> dict:
        return self._post("/api/preflop/node", {"path": path})

    def export(self, path: list[int]) -> dict:
        return self._post("/api/preflop/export", {"path": path})


def find_action(view: dict, *needles: str) -> int:
    """Match on the action kind first (fold/call/raise/jam), then on the label text."""
    kinds = [str(a.get("kind", "")).lower() for a in view["actions"]]
    labels = [str(a.get("label", a)).lower() for a in view["actions"]]
    for i, k in enumerate(kinds):
        if all(n == k for n in needles):
            return i
    for i, lab in enumerate(labels):
        if all(n in lab for n in needles):
            return i
    raise KeyError(f"no action matching {needles} in kinds {kinds} / labels {labels}")


def freqs(view: dict) -> list[dict]:
    return [{k: a[k] for k in a if k in ("label", "freq", "frequency", "prob", "kind", "to", "amount")} for a in view["actions"]]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stack", type=float, default=200)
    ap.add_argument("--open", type=float, default=2.5)
    ap.add_argument("--threebet", type=float, default=3.5, help="3-bet as a multiple of the open")
    ap.add_argument("--fourbet", type=float, default=2.2, help="4-bet as a multiple of the 3-bet")
    ap.add_argument("--max-raises", type=int, default=4)
    ap.add_argument("--realization", default="balanced")
    ap.add_argument("--iterations", type=int, default=2000)
    ap.add_argument("--target-gap", type=float, default=0.01)
    ap.add_argument("--port", type=int, default=3739)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    ap.add_argument("--limp", action="store_true", help="Include small blind calls in a separate preflop tree")
    args = ap.parse_args()
    if args.limp and (args.out_dir.resolve() == OUT_DIR.resolve() or
                      any(args.out_dir.glob("hu*bb*.json"))):
        ap.error("Use a fresh --out-dir outside the active preflop tables for --limp")
    out_dir = args.out_dir

    cfg = {
        "positions": ["SB", "BB"], "stack": args.stack, "posts": [0.5, 1.0], "ante": 0.0, "limp": args.limp,
        "open_raises": [args.open], "raise_mults": [args.threebet], "fourbet_mults": [args.fourbet],
        "max_raises": args.max_raises, "add_allin": True, "allin_threshold": 0.85,
        "rake_pct": 0.0, "rake_cap": 0.0, "no_flop_no_drop": True, "realization": args.realization,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    srv = GTOpenServer(port=args.port, gpu=not args.cpu, log_path=out_dir / "gto-server-preflop.log")
    srv.start()
    lab = PreflopLab(srv)
    try:
        t0 = time.time()
        info = lab.build(cfg)
        print("built:", json.dumps(info), file=sys.stderr)
        st = lab.solve(args.iterations, args.target_gap)
        solve_s = time.time() - t0
        root = lab.node([])
        print("root actions:", json.dumps(freqs(root)), file=sys.stderr)
        i_open = find_action(root, "raise")
        bb_vs_open = lab.node([i_open])
        print("BB vs open:", json.dumps(freqs(bb_vs_open)), file=sys.stderr)
        i_call = find_action(bb_vs_open, "call")
        i_3bet = find_action(bb_vs_open, "raise")
        sb_vs_3bet = lab.node([i_open, i_3bet])
        print("SB vs 3-bet:", json.dumps(freqs(sb_vs_3bet)), file=sys.stderr)
        i_call3 = find_action(sb_vs_3bet, "call")
        out = {
            "config": cfg, "build": info, "status": {k: st.get(k) for k in ("state", "iteration", "published_iteration", "gaps", "gap", "gpu", "gpu_note", "stop_reason", "error")},
            "solve_s": round(solve_s, 1),
            "root_actions": freqs(root), "bb_vs_open": freqs(bb_vs_open), "sb_vs_3bet": freqs(sb_vs_3bet),
            "export_open_call": lab.export([i_open, i_call]),
            "export_3bet_call": lab.export([i_open, i_3bet, i_call3]),
        }
        # Full preflop tree: every action node's per-class strategy, plus flop-root exports for every
        # heads-up line that reaches a flop (pot_share with two live players).
        tree_nodes, exports = [], {}
        queue = [[]]
        while queue:
            pth = queue.pop(0)
            v = lab.node(pth)
            if v.get("kind") == "action":
                tree_nodes.append({"path": pth, "actor": v.get("actor"), "actor_pos": v.get("actor_pos"), "pot": v.get("pot"),
                                   "invested": v.get("invested"), "actions": [{k: a.get(k) for k in ("label", "kind", "to", "freq")} for a in v["actions"]],
                                   "strategy": v.get("strategy"), "reach": v.get("reach")})
                for i in range(len(v["actions"])):
                    queue.append(pth + [i])
            elif v.get("exportable"):
                try:
                    exports[",".join(map(str, pth))] = {"path": pth, "pot": v.get("pot"), "invested": v.get("invested"), **lab.export(pth)}
                except RuntimeError as e:
                    exports[",".join(map(str, pth))] = {"path": pth, "error": str(e)[:300]}
        tree_file = out_dir / f"hu{int(args.stack)}bb_tree.json"
        tree_file.write_text(json.dumps({"config": cfg, "class_index": "pair r*13+r, suited hi*13+lo, offsuit lo*13+hi; ranks 2=0..A=12",
                                         "nodes": tree_nodes, "flop_exports": exports}), encoding="utf-8")
        print(f"preflop tree: {len(tree_nodes)} action nodes, {len(exports)} flop exports -> {tree_file}", file=sys.stderr)
        path = out_dir / f"hu{int(args.stack)}bb.json"
        path.write_text(json.dumps(out, indent=1), encoding="utf-8")
        print(json.dumps({"ok": True, "file": str(path), "solve_s": out["solve_s"], "status": out["status"],
                          "open_call": {k: out["export_open_call"].get(k) for k in ("pot_bb", "eff_stack_bb", "oop_pos", "ip_pos")},
                          "threebet_call": {k: out["export_3bet_call"].get(k) for k in ("pot_bb", "eff_stack_bb", "oop_pos", "ip_pos")}}))
    finally:
        srv.stop()


if __name__ == "__main__":
    main()
