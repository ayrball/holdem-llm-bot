"""Stage 0a de-risk spike: measure postflop-solver tree size, memory and solve time on this machine.

Usage:
  python run_spike.py --phase build            # tree/memory sweep only (seconds)
  python run_spike.py --phase solve --budget-min 45 --boards 5
  python run_spike.py --phase all

Writes oracle/spike/results.jsonl (one line per run) and prints summary tables.
Ranges below are HU approximations used only for sizing; they are NOT the project's preflop solution.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CLI = ROOT / "oracle" / "pfs-cli" / "target" / "release" / ("pfs-cli.exe" if os.name == "nt" else "pfs-cli")
RESULTS = HERE / "results.jsonl"

# ---------------------------------------------------------------- ranges (approximate HU, 200bb)
BTN_OPEN = "22+, A2s+, A2o+, K2s+, K2o+, Q2s+, Q4o+, J2s+, J7o+, T2s+, T7o+, 92s+, 97o+, 84s+, 86o+, 74s+, 76o, 63s+, 53s+, 43s"
BB_CALL = "TT-22, ATs-A2s, AJo-A2o, KQs-K2s, KQo-K5o, Q4s+, Q8o+, J6s+, J8o+, T6s+, T8o+, 96s+, 98o, 85s+, 75s+, 64s+, 54s"
BB_3BET = "77+, ATs+, AJo+, KTs+, KQo, QTs+, JTs, A5s-A2s, T9s"
BTN_CALL3B = "QQ-22, AQs-A2s, AQo-ATo, KTs+, KQo, Q9s+, J9s+, T8s+, 97s+, 86s+, 75s+, 64s+, 54s"

# ---------------------------------------------------------------- pots (BB is OOP postflop heads-up)
# 200bb: open 250, call -> pot 500, eff 19,750. 3-bet to 900, call -> pot 1,800, eff 19,100.
# Turn pots assume flop 75% bet-call; river pots assume turn 66% bet-call (menu v1).
STACKS = {
    "200bb_SRP": dict(oop=BB_CALL, ip=BTN_OPEN, flop=(500, 19750), turn=(1250, 19375), river=(2900, 18550)),
    "200bb_3BP": dict(oop=BB_3BET, ip=BTN_CALL3B, flop=(1800, 19100), turn=(4500, 17750), river=(10440, 14780)),
    "100bb_SRP": dict(oop=BB_CALL, ip=BTN_OPEN, flop=(500, 9750), turn=(1250, 9375), river=(2900, 8550)),
}

MENUS = {
    # review's v1 menu: one raise size (2.5x) plus all-in via add_allin_threshold
    "v1": dict(flop=("33%, 75%", "2.5x"), turn=("66%", "2.5x"), river=("50%, 100%", "2.5x")),
    # shallow fallback: the only raise is all-in
    "v1_raise_allin": dict(flop=("33%, 75%", "a"), turn=("66%", "a"), river=("50%, 100%", "a")),
    # original plan's wider menu, for comparison
    "v0_wide": dict(flop=("33%, 66%, 100%, 150%", "2.5x"), turn=("33%, 66%, 100%, 150%", "2.5x"), river=("33%, 66%, 100%, 150%", "2.5x")),
}

# first five are deliberately diverse (rainbow dry, monotone, paired, two-tone connected, rainbow mid)
FLOPS = [
    "Ks7h2d", "Jc9c5c", "As5h5d", "Ts9s8c", "Qd9c4s", "Ah8s3c", "Jh7d2c", "Tc8h4d", "9s6h2c", "7d5c2h",
    "KdKc6h", "8h8s3d", "Th9h6h", "Qs8s2s", "KhQhJd", "6d5s4h", "AcKd9s", "Jd3c3h", "2s2d7c", "Ac9d4h",
]
FILLERS = ["2c", "3d", "4h", "5s", "6c", "7d", "8h", "9s", "Tc", "Jd"]


def cards_of(board: str) -> set[str]:
    return {board[i:i + 2] for i in range(0, len(board), 2)}


def extend(board: str, n: int) -> str:
    """Append n filler cards not already on the board."""
    used = cards_of(board)
    out = board
    for c in FILLERS:
        if n == 0:
            break
        if c not in used:
            out += c
            used.add(c)
            n -= 1
    return out


def make_request(stack_key: str, menu_key: str, street: str, board: str, *, solve: bool,
                 compression: bool, target_pct: float, max_iter: int, threads: int) -> dict:
    s = STACKS[stack_key]
    m = MENUS[menu_key]
    pot, eff = s[street]
    full_board = {"flop": board, "turn": extend(board, 1), "river": extend(board, 2)}[street]
    return {
        "oop_range": s["oop"], "ip_range": s["ip"], "board": full_board,
        "starting_pot": pot, "effective_stack": eff,
        "flop": {"bet": m["flop"][0], "raise": m["flop"][1]},
        "turn": {"bet": m["turn"][0], "raise": m["turn"][1]},
        "river": {"bet": m["river"][0], "raise": m["river"][1]},
        "add_allin_threshold": 1.5, "force_allin_threshold": 0.15, "merging_threshold": 0.1,
        "target_exploitability_pct": target_pct, "max_iterations": max_iter,
        "compression": compression, "solve": solve, "threads": threads, "include_hands": False,
    }


def run_cli(req: dict, timeout_s: float) -> dict:
    t0 = time.perf_counter()
    proc = psutil.Popen([str(CLI)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    peak = 0
    try:
        proc.stdin.write(json.dumps(req))
        proc.stdin.close()
    except Exception:
        pass
    out_chunks: list[str] = []
    timed_out = False
    while True:
        try:
            peak = max(peak, proc.memory_info().rss)
        except psutil.Error:
            pass
        if proc.poll() is not None:
            break
        if time.perf_counter() - t0 > timeout_s:
            timed_out = True
            proc.kill()
            break
        time.sleep(0.05)
    try:
        out, err = proc.communicate(timeout=10)
    except Exception:
        out, err = "", ""
    wall = time.perf_counter() - t0
    res: dict = {"wall_s": round(wall, 3), "peak_rss_mb": round(peak / 2**20, 1), "timed_out": timed_out, "returncode": proc.returncode}
    if out.strip():
        try:
            res.update(json.loads(out.strip().splitlines()[-1]))
        except json.JSONDecodeError:
            res["ok"] = False
            res["error"] = "unparseable stdout: " + out[:300]
    else:
        res.setdefault("ok", False)
        res.setdefault("error", (err or "no output")[:300])
    return res


def record(row: dict) -> None:
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def gb(x: float) -> str:
    return f"{x / 2**30:.2f}"


def phase_build(threads: int) -> list[dict]:
    rows = []
    print("\n== BUILD SWEEP (tree + memory estimate, no solve) ==")
    print(f"{'stack':<10} {'menu':<15} {'street':<6} {'board':<11} {'oop':>4} {'ip':>4} {'mem32 GB':>9} {'mem16 GB':>9} {'build ms':>8} root actions")
    for stack_key in STACKS:
        for menu_key in MENUS:
            for street in ("flop", "turn", "river"):
                req = make_request(stack_key, menu_key, street, FLOPS[0], solve=False, compression=False, target_pct=0.5, max_iter=1, threads=threads)
                r = run_cli(req, 120)
                row = {"phase": "build", "stack": stack_key, "menu": menu_key, "street": street, "board": req["board"], **r}
                rows.append(row)
                record(row)
                if r.get("ok"):
                    print(f"{stack_key:<10} {menu_key:<15} {street:<6} {req['board']:<11} {r['num_oop_hands']:>4} {r['num_ip_hands']:>4} {gb(r['memory_bytes']):>9} {gb(r['memory_bytes_compressed']):>9} {r['build_ms']:>8} {' '.join(r['root_actions'])}")
                else:
                    print(f"{stack_key:<10} {menu_key:<15} {street:<6} {req['board']:<11} ERROR {r.get('error')}")
    # variance across flops for the v1 200bb SRP flop tree
    print("\n== v1 200bb_SRP flop tree memory across 20 flops ==")
    mems = []
    for b in FLOPS:
        req = make_request("200bb_SRP", "v1", "flop", b, solve=False, compression=False, target_pct=0.5, max_iter=1, threads=threads)
        r = run_cli(req, 120)
        row = {"phase": "build_flops", "stack": "200bb_SRP", "menu": "v1", "street": "flop", "board": b, **r}
        rows.append(row)
        record(row)
        if r.get("ok"):
            mems.append(r["memory_bytes_compressed"])
            print(f"{b:<8} mem16 {gb(r['memory_bytes_compressed'])} GB  mem32 {gb(r['memory_bytes'])} GB  hands {r['num_oop_hands']}/{r['num_ip_hands']}")
    if mems:
        print(f"mem16 GB: min {gb(min(mems))} median {gb(statistics.median(mems))} max {gb(max(mems))}")
    return rows


def phase_solve(budget_min: float, n_boards: int, threads: int, mem_cap_gb: float, per_run_timeout: float, target_pct: float) -> list[dict]:
    rows = []
    deadline = time.perf_counter() + budget_min * 60
    print(f"\n== SOLVE RUNS (target {target_pct}% pot, 16-bit compression, budget {budget_min} min, per-run cap {per_run_timeout}s) ==")
    # order: cheapest first so the budget yields a full table before the expensive flop runs
    plan = []
    for street in ("river", "turn", "flop"):
        for stack_key in ("200bb_SRP", "100bb_SRP", "200bb_3BP"):
            for menu_key in ("v1", "v1_raise_allin"):
                for b in FLOPS[:n_boards]:
                    plan.append((stack_key, menu_key, street, b))
    for stack_key, menu_key, street, b in plan:
        if time.perf_counter() > deadline:
            print("budget exhausted; stopping solve phase")
            break
        req = make_request(stack_key, menu_key, street, b, solve=False, compression=True, target_pct=target_pct, max_iter=2000, threads=threads)
        pre = run_cli(req, 60)
        if not pre.get("ok"):
            record({"phase": "solve", "stack": stack_key, "menu": menu_key, "street": street, "board": req["board"], **pre})
            continue
        if pre["memory_bytes_compressed"] > mem_cap_gb * 2**30:
            row = {"phase": "solve", "stack": stack_key, "menu": menu_key, "street": street, "board": req["board"], "skipped": "memory", **pre}
            rows.append(row)
            record(row)
            print(f"{stack_key:<10} {menu_key:<15} {street:<6} {req['board']:<11} SKIP mem16 {gb(pre['memory_bytes_compressed'])} GB > cap")
            continue
        req["solve"] = True
        r = run_cli(req, per_run_timeout)
        row = {"phase": "solve", "stack": stack_key, "menu": menu_key, "street": street, "board": req["board"], **r}
        rows.append(row)
        record(row)
        if r.get("ok") and r.get("solved"):
            print(f"{stack_key:<10} {menu_key:<15} {street:<6} {req['board']:<11} solve {r['solve_ms']/1000:>7.1f}s  wall {r['wall_s']:>7.1f}s  expl {r['exploitability_pct_pot']:.2f}%  mem16 {gb(r['memory_bytes_compressed'])} GB  peakRSS {r['peak_rss_mb']/1024:.2f} GB  avgEq {r['node']['avg_equity']:.3f}")
        else:
            print(f"{stack_key:<10} {menu_key:<15} {street:<6} {req['board']:<11} {'TIMEOUT' if r.get('timed_out') else 'ERROR'} wall {r['wall_s']:.1f}s peakRSS {r['peak_rss_mb']/1024:.2f} GB {r.get('error','')}")
    return rows


def summarize_solves() -> None:
    if not RESULTS.exists():
        return
    runs = [json.loads(l) for l in RESULTS.read_text(encoding="utf-8").splitlines() if l.strip()]
    solved = [r for r in runs if r.get("phase") == "solve" and r.get("solved")]
    if not solved:
        return
    print("\n== SOLVE SUMMARY (seconds, p50 / max over boards) ==")
    keys = sorted({(r["stack"], r["menu"], r["street"]) for r in solved}, key=lambda k: (k[2], k[0], k[1]))
    print(f"{'stack':<10} {'menu':<15} {'street':<6} {'n':>2} {'p50 s':>7} {'max s':>7} {'p50 RSS GB':>10} {'expl% p50':>9}")
    for k in keys:
        g = [r for r in solved if (r["stack"], r["menu"], r["street"]) == k]
        secs = [r["solve_ms"] / 1000 for r in g]
        rss = [r["peak_rss_mb"] / 1024 for r in g]
        ex = [r["exploitability_pct_pot"] for r in g]
        print(f"{k[0]:<10} {k[1]:<15} {k[2]:<6} {len(g):>2} {statistics.median(secs):>7.1f} {max(secs):>7.1f} {statistics.median(rss):>10.2f} {statistics.median(ex):>9.2f}")
    timeouts = [r for r in runs if r.get("phase") == "solve" and r.get("timed_out")]
    skipped = [r for r in runs if r.get("phase") == "solve" and r.get("skipped")]
    print(f"timeouts: {len(timeouts)}  skipped for memory: {len(skipped)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["build", "solve", "all", "summary"], default="all")
    ap.add_argument("--budget-min", type=float, default=45)
    ap.add_argument("--boards", type=int, default=5)
    ap.add_argument("--threads", type=int, default=0)
    ap.add_argument("--mem-cap-gb", type=float, default=24)
    ap.add_argument("--per-run-timeout", type=float, default=600)
    ap.add_argument("--target-pct", type=float, default=0.5)
    ap.add_argument("--fresh", action="store_true", help="delete previous results.jsonl")
    args = ap.parse_args()
    if not CLI.exists():
        sys.exit(f"CLI not built: {CLI}")
    if args.fresh and RESULTS.exists():
        RESULTS.unlink()
    record({"phase": "meta", "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "cpu": platform.processor(), "logical_cpus": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2**30, 1), "args": vars(args)})
    if args.phase in ("build", "all"):
        phase_build(args.threads)
    if args.phase in ("solve", "all"):
        phase_solve(args.budget_min, args.boards, args.threads, args.mem_cap_gb, args.per_run_timeout, args.target_pct)
    summarize_solves()


if __name__ == "__main__":
    main()
