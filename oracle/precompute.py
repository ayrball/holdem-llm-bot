"""Solve canonical flops on the GPU and publish verified compressed JSON Lines dumps.

Example: python oracle/precompute.py --pot-type srp200_lab --flops 10
Use --range-cutoff 0 for untrimmed Preflop Lab ranges.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gtopen_client import (  # noqa: E402
    BB_CALL, BTN_OPEN, GTOPEN, MENUS, SERVER_EXE, GTOpenServer, check_solution,
    dump_tree, gtopen_bin, spot_request, verify_export,
)

ROOT = Path(__file__).resolve().parent.parent
OUT_ROOT = ROOT / "data" / "precompute-v2"

BB_3BET = "77+, ATs+, AJo+, KTs+, KQo, QTs+, JTs, A5s-A2s, T9s"
BTN_CALL3B = "QQ-22, AQs-A2s, AQo-ATo, KTs+, KQo, Q9s+, J9s+, T8s+, 97s+, 86s+, 75s+, 64s+, 54s"


LAB_FILE = ROOT / "oracle" / "preflop" / "hu200bb.json"
LAB_KEYS = {"minraise200_lab": "export_open_call", "srp200_lab": "export_open_call", "3bp200_lab": "export_3bet_call"}
# Approximate spike inputs, in chips.
POT_TYPES = {
    "srp200": dict(oop=BB_CALL, ip=BTN_OPEN, pot=500, stack=19750),
    "3bp200": dict(oop=BB_3BET, ip=BTN_CALL3B, pot=1800, stack=19100),
    "srp100": dict(oop=BB_CALL, ip=BTN_OPEN, pot=500, stack=9750),
}


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pot_inputs(name: str, cutoff: float) -> dict:
    if name in POT_TYPES:
        return POT_TYPES[name].copy()
    selected = LAB_FILE.with_name("hu200bb_minraise.json") if name == "minraise200_lab" else LAB_FILE
    raw = selected.read_bytes()
    entry = json.loads(raw)[LAB_KEYS[name]]
    if entry.get("rake_pct") or entry.get("rake_cap"):
        raise ValueError("expected a rake-free preflop export")

    def prune(rng):
        keep = []
        for token in rng.split(","):
            token = token.strip()
            weight = float(token.split(":")[1]) if ":" in token else 1
            if not 0 <= weight <= 1:
                raise ValueError("invalid range weight")
            if token and weight >= cutoff:
                keep.append(token)
        if not keep:
            raise ValueError("range cutoff removed all hands")
        return ",".join(keep)

    def chips(key):
        value = entry[key] * 100
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"invalid {key}")
        return value

    return dict(oop=prune(entry["range_oop"]), ip=prune(entry["range_ip"]),
                pot=chips("pot_bb"), stack=chips("eff_stack_bb"),
                preflop_sha256=hashlib.sha256(raw).hexdigest())


def configuration(args):
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=GTOPEN, text=True).strip()
    return dict(schema=1, solver_revision=revision, server_sha256=sha256(SERVER_EXE),
                solver_compress=os.getenv("SOLVER_COMPRESS", "1"),
                gpu_mem_mb=args.gpu_mem_mb or os.getenv("SOLVER_GPU_MEM_MB"),
                require_gpu=True, pot_type=args.pot_type, range_cutoff=args.range_cutoff,
                **pot_inputs(args.pot_type, args.range_cutoff),
                menu=args.menu, sizing=MENUS[args.menu], rake_pct=0, rake_cap=0,
                target=args.target, max_iter=args.max_iter, check_every=10,
                max_nodes=args.max_nodes, turn_cards=args.turn_cards, river_cards=args.river_cards)


def fingerprint(config):
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


@contextmanager
def writer_lock(directory):
    """Serialize writers sharing board filenames. The OS releases the lock on exit."""
    with (directory / ".precompute.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError(f"cannot lock {directory} for writing") from exc
        yield


def latest_rows(manifest):
    rows = {}
    with manifest.open("a+b") as f:
        f.seek(0)
        while True:
            offset = f.tell()
            line = f.readline()
            if not line:
                break
            if not line.endswith(b"\n"):
                # A newline commits a record. Discard an interrupted append.
                f.truncate(offset)
                break
            if line.strip():
                row = json.loads(line)
                rows[row["board"]] = row
    return rows


def reusable(row, config, key, path):
    if not row or row.get("config_fingerprint") != key or row.get("config") != config:
        return False
    try:
        check_solution(dict(state=row["state"], error=row["error"], gpu=row["gpu"],
                            iteration=row["iterations"], exploit_pct=row["exploitability_pct_pot"]),
                       config["target"], True)
        return (row["dump_file"] == path.name and 0 < row["dump_nodes"] <= config["max_nodes"]
                and 0 < row["live_choice_nodes"] <= row["dump_nodes"]
                and row["dump_hand_rows"] >= row["dump_nodes"] and path.stat().st_size > 0
                and sha256(path) == row["dump_sha256"])
    except (OSError, RuntimeError, KeyError, TypeError):
        return False


def publish(srv, path, config, request, result):
    verify_export(srv.status(), request, result)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp.gz", delete=False) as f:
        temp = Path(f.name)
    try:
        stats = dump_tree(srv, temp, config["max_nodes"], config["turn_cards"], config["river_cards"])
        verify_export(srv.status(), request, result)
        start = time.monotonic()
        # Compare the entire decompressed file with the validated rows sent to gzip.
        with gzip.open(temp, "rb") as stream:
            content = hashlib.file_digest(stream, "sha256").hexdigest()
        if (not 0 < stats["dump_nodes"] <= config["max_nodes"]
                or stats["dump_hand_rows"] < stats["dump_nodes"] or content != stats["content_sha256"]):
            raise ValueError("invalid or incomplete dump")
        stats["dump_sha256"] = sha256(temp)
        stats["verify_s"] = round(time.monotonic() - start, 3)
        temp.replace(path)
        return stats
    finally:
        temp.unlink(missing_ok=True)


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
    ap.add_argument("--pot-type", default="srp200", choices=sorted(POT_TYPES.keys() | LAB_KEYS.keys()))
    ap.add_argument("--menu", default="v1g", choices=sorted(MENUS))
    ap.add_argument("--range-cutoff", type=float, default=0.05, help="minimum Lab weight (0 disables pruning)")
    ap.add_argument("--flops", default="10", help="'all' or a number (deterministic weighted subset)")
    ap.add_argument("--target", type=float, default=0.5)
    ap.add_argument("--max-iter", type=int, default=3000)
    ap.add_argument("--max-nodes", type=int, default=800)
    ap.add_argument("--turn-cards", type=int, default=4)
    ap.add_argument("--river-cards", type=int, default=3)
    ap.add_argument("--port", type=int, default=3738)
    ap.add_argument("--gpu-mem-mb", type=int, default=None)
    ap.add_argument("--out-root", default=str(OUT_ROOT), help="output root (default: data/precompute-v2 to protect legacy data/precompute runs)")
    args = ap.parse_args()

    if not 0 <= args.range_cutoff <= 1:
        ap.error("--range-cutoff must be in [0, 1]")
    if not math.isfinite(args.target) or args.target < 0 or min(args.max_nodes, args.max_iter) <= 0:
        ap.error("expected finite nonnegative target and positive node and iteration limits")
    out_dir = Path(args.out_root) / args.pot_type / args.menu
    out_dir.mkdir(parents=True, exist_ok=True)
    with writer_lock(out_dir):
        run(args, out_dir)


def run(args, out_dir, *, boards=None):
    pt = configuration(args)
    key = fingerprint(pt)
    manifest = out_dir / "manifest.jsonl"
    rows = latest_rows(manifest)
    if boards is None:
        boards = canonical_flops(args.flops)
    todo = [b for b in boards if not reusable(rows.get(b), pt, key, out_dir / f"{b}.jsonl.gz")]
    print(f"{len(boards)} flops, {len(boards)-len(todo)} already done, {len(todo)} to go, config={key}", flush=True)
    if not todo:
        return

    srv = GTOpenServer(port=args.port, gpu=True, log_path=out_dir / "gto-server.log", gpu_mem_mb=args.gpu_mem_mb)
    srv.start()
    t_all = time.time()
    try:
        for i, board in enumerate(todo, 1):
            t0 = time.time()
            info = srv.build_spot(board, pt["oop"], pt["ip"], pt["pot"], pt["stack"], args.menu)
            st = srv.solve(args.max_iter, args.target)
            check_solution(st, args.target, True)
            request = spot_request(board, pt["oop"], pt["ip"], pt["pot"], pt["stack"], args.menu)
            dump_path = out_dir / f"{board}.jsonl.gz"
            d = publish(srv, dump_path, pt, request, st)
            row = {"config": pt, "config_fingerprint": key, "board": board, "pot_type": args.pot_type, "menu": args.menu, "range_oop": pt["oop"], "range_ip": pt["ip"],
                   "pot": pt["pot"], "stack": pt["stack"], "gpu": st.get("gpu"), "gpu_note": st.get("gpu_note", ""),
                   "iterations": st["iteration"], "exploitability_pct_pot": st["exploit_pct"], "solve_s": round(st["elapsed_secs"], 2),
                   "wall_s": round(time.time() - t0, 2), "nodes": info["nodes"], "vram_est_mb": info.get("vram_mb"),
                   "dump_file": dump_path.name, **d, "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "state": st["state"], "error": st.get("error", "")}
            with manifest.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, allow_nan=False) + "\n")
            el = time.time() - t_all
            print(f"[{i}/{len(todo)}] {board} gpu={st.get('gpu')} iters {st['iteration']} expl {st['exploit_pct']:.3f}% solve {st['elapsed_secs']:.1f}s dump {d['dump_nodes']} nodes/{d['dump_hand_rows']} rows in {d['dump_s']}s  total {el/60:.1f} min, eta {el/i*(len(todo)-i)/60:.0f} min", flush=True)
    finally:
        srv.stop()


if __name__ == "__main__":
    main()
