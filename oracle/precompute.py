"""Overnight flop precompute: solve canonical flops on the GPU and dump sampled node views.

For each (pot type, flop) it builds the spot through the GTOpen server, solves to the target,
and writes one JSON Lines dump plus a manifest row. Resumable: flops already in the manifest are
skipped. Runs one solve at a time (one GPU).

Usage:
  python oracle/precompute.py --pot-type srp200 --flops 10              # pilot
  python oracle/precompute.py --pot-type srp200 --flops all --target 0.5 --max-nodes 800
  python oracle/precompute.py --pot-type srp200_lab --flops all --flop-only    # small files for oracle/flop_library.py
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


def _tracked_ranges(line: tuple[str, ...]) -> tuple[str, str]:
    """The ranges the bot itself gives both players after this line (agent/preflop.py), pruned like the others."""
    sys.path.insert(0, str(ROOT))
    from agent.preflop import CLASS, Preflop
    from engine.cards import RANKS
    p, seat = Preflop(), 1
    for tok in line:
        p.apply(seat, tok)
        seat = 1 - seat
    out = []
    for r in p.reach:
        r, toks = r / r.max(), []
        for c in range(169):
            a, b, w = *divmod(c, 13), r[CLASS == c][0]
            if w >= LAB_PRUNE:
                toks.append((RANKS[a] * 2 if a == b else f"{RANKS[max(a, b)]}{RANKS[min(a, b)]}{'s' if a > b else 'o'}") + f":{w:.4f}")
        out.append(",".join(toks))
    return out[0], out[1]


TRACKED = {     # preflop line, pot, stack behind. limp200_lab needs --menu v1g_limp
    "limp200_lab": (("call", "check"), 200, 19900),
    "limpraise200_lab": (("call", "raise:350", "call"), 700, 19650),
    "4bp200_lab": (("raise:250", "raise:875", "raise:1925", "call"), 3850, 18075),
}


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


def build_when_memory_allows(srv, board: str, pt: dict, menu: str, wait_s: float = 30, tries: int = 60) -> dict:
    """GTOpen refuses a tree larger than 80% of the free RAM. That may be another program's passing need, so try again."""
    for left in reversed(range(tries)):
        try:
            return srv.build_spot(board, pt["oop"], pt["ip"], pt["pot"], pt["stack"], menu)
        except RuntimeError as e:
            if "SOLVER_MEM_MB" not in str(e) or not left:
                raise
            print(f"{board}: too little free memory, trying again in {wait_s:.0f} s", flush=True)
            time.sleep(wait_s)
    raise AssertionError


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pot-type", default="srp200", choices=sorted([*POT_TYPES, *TRACKED]))
    ap.add_argument("--menu", default="v1g")
    ap.add_argument("--flops", default="10", help="'all' or a number (deterministic weighted subset)")
    ap.add_argument("--target", type=float, default=0.5)
    ap.add_argument("--max-iter", type=int, default=3000)
    ap.add_argument("--max-nodes", type=int, default=800)
    ap.add_argument("--require-gpu", action="store_true", help="stop instead of falling back to the much slower CPU engine")
    ap.add_argument("--flop-only", action="store_true", help="dump every flop decision and no later street (what the bot plays from)")
    ap.add_argument("--turn-cards", type=int, default=4)
    ap.add_argument("--river-cards", type=int, default=3)
    ap.add_argument("--port", type=int, default=3738)
    ap.add_argument("--gpu-mem-mb", type=int, default=None)
    ap.add_argument("--out-root", default=str(OUT_ROOT), help="output root (e.g. a mounted Google Drive folder)")
    args = ap.parse_args()

    if args.pot_type in TRACKED:
        line, pot, stack = TRACKED[args.pot_type]
        oop, ip = _tracked_ranges(line)
        pt = dict(oop=oop, ip=ip, pot=pot, stack=stack)
    else:
        pt = POT_TYPES[args.pot_type]
    if args.pot_type == "limp200_lab" and args.menu != "v1g_limp":
        ap.error("limped pots need --menu v1g_limp: other menus have bets below the minimum")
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
            info = build_when_memory_allows(srv, board, pt, args.menu)
            st = srv.solve(args.max_iter, args.target)
            solve_s = time.time() - t0
            if args.require_gpu and not st.get("gpu"):
                raise SystemExit(f"{board} was solved on the CPU, not the GPU ({st.get('gpu_note') or 'no reason given'}). Choose a smaller menu.")
            dump_path = out_dir / f"{board}.jsonl.gz"
            d = dump_tree(srv, dump_path, args.max_nodes, args.turn_cards, args.river_cards, args.flop_only)
            row = {"board": board, "pot_type": args.pot_type, "menu": args.menu, "range_oop": pt["oop"], "range_ip": pt["ip"],
                   "pot": pt["pot"], "stack": pt["stack"], "gpu": st.get("gpu"), "gpu_note": st.get("gpu_note", ""),
                   "iterations": st["iteration"], "exploitability_pct_pot": st["exploit_pct"], "solve_s": round(st["elapsed_secs"], 2),
                   "wall_s": round(time.time() - t0, 2), "nodes": info["nodes"], "vram_est_mb": info.get("vram_mb"),
                   "dump_file": dump_path.name, "flop_only": args.flop_only, **d, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "state": st["state"], "error": st.get("error", "")}
            with manifest.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            el = time.time() - t_all
            print(f"[{i}/{len(todo)}] {board} gpu={st.get('gpu')} iters {st['iteration']} expl {st['exploit_pct']:.3f}% solve {st['elapsed_secs']:.1f}s dump {d['dump_nodes']} nodes/{d['dump_hand_rows']} rows in {d['dump_s']}s  total {el/60:.1f} min, eta {el/i*(len(todo)-i)/60:.0f} min", flush=True)
    finally:
        srv.stop()


if __name__ == "__main__":
    main()
