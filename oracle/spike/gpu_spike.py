"""GPU flop-solve benchmark using GTOpen's solve-cli (CUDA via pip NVRTC).

Runs the same menu, ranges and boards as the CPU spike (run_spike.py) so the numbers compare.
Appends rows with phase "gpu_solve" to results.jsonl and prints a table.

Usage:
  python gpu_spike.py --config gpu/v1_200bb_SRP_r10.json --boards gpu/boards5.txt --target 0.5 --max-iter 3000
  python gpu_spike.py --all        # the four configs in gpu/, 5 boards each
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
GTOPEN = ROOT / "third_party" / "GTOpen"
CLI = GTOPEN / "target" / "release" / "solve-cli.exe"
NVRTC = GTOPEN / ".cuda-nvrtc" / "nvidia" / "cuda_nvrtc" / "bin"
RESULTS = HERE / "results.jsonl"
RUNDIR = HERE / "gpu" / "runs"

ROW_RE = re.compile(r"^\s*(\S+)\s+iter\s+(\d+)\s+exploit\s+([\d.]+)% pot\s+EV\s+([-\d.]+)/([-\d.]+)\s+\[([\d.]+)s\]")


def gpu_mem_sampler(stop: threading.Event, out: dict) -> None:
    peak = 0
    while not stop.is_set():
        try:
            txt = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], text=True, timeout=5)
            peak = max(peak, int(txt.strip().splitlines()[0]))
        except Exception:
            pass
        out["peak_gpu_mb"] = peak
        time.sleep(0.5)


def run_batch(config: Path, boards: Path, target: float, max_iter: int, gpu: bool, label: str) -> list[dict]:
    env = dict(os.environ)
    env["PATH"] = str(NVRTC) + os.pathsep + env.get("PATH", "")
    env["SOLVER_GPU"] = "1" if gpu else "0"
    RUNDIR.mkdir(parents=True, exist_ok=True)
    base_mem = 0
    try:
        base_mem = int(subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], text=True).strip().splitlines()[0])
    except Exception:
        pass
    stop = threading.Event()
    mem: dict = {"peak_gpu_mb": 0}
    th = threading.Thread(target=gpu_mem_sampler, args=(stop, mem), daemon=True)
    th.start()
    t0 = time.perf_counter()
    cmd = [str(CLI), "batch", str(Path(config).resolve()), str(Path(boards).resolve()), str(max_iter), str(target)]
    proc = subprocess.run(cmd, cwd=RUNDIR, env=env, capture_output=True, text=True)
    wall = time.perf_counter() - t0
    stop.set()
    th.join(timeout=2)
    print(proc.stdout)
    if proc.stderr.strip():
        print("stderr:", proc.stderr[-2000:])
    rows = []
    for line in proc.stdout.splitlines():
        m = ROW_RE.match(line)
        if m:
            board, iters, pct, ev_oop, ev_ip, secs = m.groups()
            row = {"phase": "gpu_solve", "label": label, "engine": "gtopen-gpu" if gpu else "gtopen-cpu", "config": config.name,
                   "board": board, "iterations": int(iters), "exploitability_pct_pot": float(pct), "ev_oop": float(ev_oop), "ev_ip": float(ev_ip),
                   "solve_s": float(secs), "target_pct": target, "max_iter": max_iter,
                   "peak_gpu_mb_total": mem["peak_gpu_mb"], "gpu_mb_baseline": base_mem, "returncode": proc.returncode}
            rows.append(row)
            with RESULTS.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
    if not rows:
        with RESULTS.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"phase": "gpu_solve", "label": label, "config": config.name, "error": (proc.stderr or proc.stdout)[-1000:], "returncode": proc.returncode, "wall_s": wall}) + "\n")
    print(f"batch wall {wall:.1f}s, peak GPU memory {mem['peak_gpu_mb']} MB (baseline {base_mem} MB)")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--boards", default=str(HERE / "gpu" / "boards5.txt"))
    ap.add_argument("--target", type=float, default=0.5)
    ap.add_argument("--max-iter", type=int, default=3000)
    ap.add_argument("--cpu", action="store_true", help="run GTOpen on CPU instead (comparison)")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    if not CLI.exists():
        raise SystemExit(f"missing {CLI}; build with: cargo build --release -p solver --features gpu --bin solve-cli")
    configs = sorted((HERE / "gpu").glob("v1_*.json")) if args.all else [Path(args.config)]
    for c in configs:
        print(f"=== {c.name} target {args.target}% ===")
        run_batch(c, Path(args.boards), args.target, args.max_iter, not args.cpu, c.stem)


if __name__ == "__main__":
    main()
