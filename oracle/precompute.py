"""Overnight flop precompute: solve canonical flops on the GPU and dump sampled node views.

For each (pot type, flop) it builds the spot through the GTOpen server, solves to the target,
and writes one JSON Lines dump plus a manifest row. Resumable: flops already in the manifest are
skipped. Runs one solve at a time (one GPU).

Usage:
  python oracle/precompute.py --pot-type srp200 --flops 10              # pilot
  python oracle/precompute.py --pot-type srp200 --flops all --target 0.5 --max-nodes 800
Outputs: data/precompute/<pot_type>/<menu>/<board>.jsonl.gz and manifest.jsonl next to them.

Ranges: until the preflop CFR+ module exists, the pot types below use the spike's approximate
HU ranges. Dumps made with them are pipeline tests, not training data; the manifest records
the range strings so they can be told apart later.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gtopen_client import BB_CALL, BTN_OPEN, GTOPEN, GTOpenServer, dump_tree, gtopen_bin  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT_ROOT = ROOT / "data" / "precompute"

BB_3BET = "77+, ATs+, AJo+, KTs+, KQo, QTs+, JTs, A5s-A2s, T9s"
BTN_CALL3B = "QQ-22, AQs-A2s, AQo-ATo, KTs+, KQo, Q9s+, J9s+, T8s+, 97s+, 86s+, 75s+, 64s+, 54s"

def _lab_ranges(key: str, prune_below: float) -> tuple[str, str] | None:
    """Ranges exported by GTOpen's Preflop Lab (oracle/gtopen_preflop.py), optionally pruned."""
    f = ROOT / "oracle" / "preflop" / "hu200bb.json"
    if not f.exists():
        return None
    e = json.loads(f.read_text(encoding="utf-8"))[key]

    def prune(rng: str) -> str:
        keep = []
        for tok in rng.split(","):
            tok = tok.strip()
            if not tok:
                continue
            if ":" in tok and float(tok.split(":")[1]) < prune_below:
                continue
            keep.append(tok)
        return ",".join(keep)

    return prune(e["range_oop"]), prune(e["range_ip"])


LAB_PRUNE = 0.05  # drop combos the preflop solution keeps below this weight (VRAM; see STATUS.md)

POT_TYPES = {
    # 200bb, blinds 50/100: open 250, call -> pot 500; 3-bet to 900, call -> pot 1,800
    "srp200": dict(oop=BB_CALL, ip=BTN_OPEN, pot=500, stack=19750),
    "3bp200": dict(oop=BB_3BET, ip=BTN_CALL3B, pot=1800, stack=19100),
    "srp100": dict(oop=BB_CALL, ip=BTN_OPEN, pot=500, stack=9750),
}
# Preflop-Lab-derived pot types (preferred once oracle/preflop/hu200bb.json exists)
_lab = _lab_ranges("export_open_call", LAB_PRUNE)
if _lab:
    POT_TYPES["srp200_lab"] = dict(oop=_lab[0], ip=_lab[1], pot=500, stack=19750)
_lab = _lab_ranges("export_3bet_call", LAB_PRUNE)
if _lab:
    POT_TYPES["3bp200_lab"] = dict(oop=_lab[0], ip=_lab[1], pot=1750, stack=19125)


def canonical_flops(n: str) -> list[str]:
    """Ask GTOpen's CLI for the canonical flop list (all 1,755 or a weighted subset of n)."""
    cli = gtopen_bin("solve-cli")
    out = subprocess.check_output([str(cli), "flops", n], text=True, cwd=GTOPEN)
    boards = []
    for line in out.splitlines():
        tok = line.split()
        if tok:
            boards.append(tok[0])
    return boards


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pot-type", default="srp200", choices=sorted(POT_TYPES))
    ap.add_argument("--menu", default="v1g")
    ap.add_argument("--flops", default="10", help="'all' or a number (deterministic weighted subset)")
    ap.add_argument("--target", type=float, default=0.5)
    ap.add_argument("--max-iter", type=int, default=3000)
    ap.add_argument("--max-nodes", type=int, default=800)
    ap.add_argument("--turn-cards", type=int, default=4)
    ap.add_argument("--river-cards", type=int, default=3)
    ap.add_argument("--port", type=int, default=3738)
    ap.add_argument("--gpu-mem-mb", type=int, default=None)
    ap.add_argument("--out-root", default=str(OUT_ROOT), help="output root (e.g. a mounted Google Drive folder)")
    args = ap.parse_args()

    pt = POT_TYPES[args.pot_type]
    out_dir = Path(args.out_root) / args.pot_type / args.menu
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = out_dir / "manifest.jsonl"
    done = set()
    if manifest.exists():
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done.add(json.loads(line)["board"])

    boards = canonical_flops(args.flops)
    todo = [b for b in boards if b not in done]
    print(f"{len(boards)} flops, {len(done)} already done, {len(todo)} to go", flush=True)

    srv = GTOpenServer(port=args.port, gpu=True, log_path=out_dir / "gto-server.log", gpu_mem_mb=args.gpu_mem_mb)
    srv.start()
    t_all = time.time()
    try:
        for i, board in enumerate(todo, 1):
            t0 = time.time()
            info = srv.build_spot(board, pt["oop"], pt["ip"], pt["pot"], pt["stack"], args.menu)
            st = srv.solve(args.max_iter, args.target)
            solve_s = time.time() - t0
            dump_path = out_dir / f"{board}.jsonl.gz"
            d = dump_tree(srv, dump_path, args.max_nodes, args.turn_cards, args.river_cards)
            row = {"board": board, "pot_type": args.pot_type, "menu": args.menu, "range_oop": pt["oop"], "range_ip": pt["ip"],
                   "pot": pt["pot"], "stack": pt["stack"], "gpu": st.get("gpu"), "gpu_note": st.get("gpu_note", ""),
                   "iterations": st["iteration"], "exploitability_pct_pot": st["exploit_pct"], "solve_s": round(st["elapsed_secs"], 2),
                   "wall_s": round(time.time() - t0, 2), "nodes": info["nodes"], "vram_est_mb": info.get("vram_mb"),
                   "dump_file": dump_path.name, **d, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "state": st["state"], "error": st.get("error", "")}
            with manifest.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            el = time.time() - t_all
            print(f"[{i}/{len(todo)}] {board} gpu={st.get('gpu')} iters {st['iteration']} expl {st['exploit_pct']:.3f}% solve {st['elapsed_secs']:.1f}s dump {d['dump_nodes']} nodes/{d['dump_hand_rows']} rows in {d['dump_s']}s  total {el/60:.1f} min, eta {el/i*(len(todo)-i)/60:.0f} min", flush=True)
    finally:
        srv.stop()


if __name__ == "__main__":
    main()
