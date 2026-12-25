"""Render docs/spike/RESULTS.md from oracle/spike/results.jsonl."""
from __future__ import annotations

import json
import statistics
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
RESULTS = HERE / "results.jsonl"
OUT = ROOT / "docs" / "spike" / "RESULTS.md"


def gb(x: float) -> str:
    return f"{x / 2**30:.2f}"


def solver_commit() -> str:
    try:
        return subprocess.check_output(["git", "log", "-1", "--format=%h %ad", "--date=short"], cwd=ROOT / "third_party" / "postflop-solver", text=True).strip()
    except Exception:
        return "unknown"


def main() -> None:
    rows = [json.loads(l) for l in RESULTS.read_text(encoding="utf-8").splitlines() if l.strip()]
    meta = next((r for r in rows if r.get("phase") == "meta"), {})
    build = [r for r in rows if r.get("phase") == "build" and r.get("ok")]
    flops = [r for r in rows if r.get("phase") == "build_flops" and r.get("ok")]
    solve = [r for r in rows if r.get("phase") == "solve"]
    solved = [r for r in solve if r.get("solved")]

    L: list[str] = []
    L.append("# Stage 0a spike results: postflop-solver on this machine\n")
    L.append(f"Generated {time.strftime('%Y-%m-%d %H:%M')} by `oracle/spike/report.py` from `oracle/spike/results.jsonl`.\n")
    L.append(f"Machine: {meta.get('cpu', '?')}, {meta.get('logical_cpus', '?')} logical CPUs, {meta.get('ram_gb', '?')} GB RAM. Solver: b-inary/postflop-solver commit {solver_commit()}, built with `target-cpu=native`, default-features off + rayon. Wrapper: `oracle/pfs-cli`.\n")
    L.append("Ranges are approximate HU ranges used only for sizing (see `run_spike.py`); they are not the project's preflop solution. Turn and river solves reuse the full starting ranges, which over-states hand counts slightly, so their numbers are conservative.\n")

    L.append("## 1. Tree size and memory (no solve)\n")
    L.append("`mem32` = 32-bit float storage, `mem16` = 16-bit compressed storage (the mode used for solving). Pots: 200bb SRP = 500 chips at the flop; 200bb 3-bet pot = 1,800; turn/river pots assume flop 75% bet-call and turn 66% bet-call.\n")
    L.append("| stack | menu | street | board | OOP hands | IP hands | mem32 GB | mem16 GB | build ms | root actions |")
    L.append("|---|---|---|---|---:|---:|---:|---:|---:|---|")
    for r in build:
        L.append(f"| {r['stack']} | {r['menu']} | {r['street']} | {r['board']} | {r['num_oop_hands']} | {r['num_ip_hands']} | {gb(r['memory_bytes'])} | {gb(r['memory_bytes_compressed'])} | {r['build_ms']} | {' '.join(r['root_actions'])} |")
    L.append("")
    if flops:
        mems = [r["memory_bytes_compressed"] for r in flops]
        L.append("### Flop-tree memory across 20 flops (200bb SRP, menu v1, mem16 GB)\n")
        L.append("| board | mem16 GB | mem32 GB |")
        L.append("|---|---:|---:|")
        for r in flops:
            L.append(f"| {r['board']} | {gb(r['memory_bytes_compressed'])} | {gb(r['memory_bytes'])} |")
        L.append(f"\nmin {gb(min(mems))} GB, median {gb(statistics.median(mems))} GB, max {gb(max(mems))} GB. Monotone flops are the smallest (fewer suit-distinct runouts), rainbow flops the largest.\n")

    L.append("## 2. Solve time (16-bit compression)\n")
    if solved:
        tgt = meta.get("args", {}).get("target_pct", "?")
        L.append(f"Target exploitability {tgt}% of the starting pot, max 2,000 iterations, all logical cores. `solve s` is the CFR loop only; `wall s` includes process start, tree build and allocation. `peak RSS` is the process peak resident memory measured by the harness.\n")
        L.append("| stack | menu | street | n boards | solve s p50 | solve s max | wall s p50 | peak RSS GB p50 | peak RSS GB max | exploitability % p50 |")
        L.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|")
        keys = sorted({(r["stack"], r["menu"], r["street"]) for r in solved}, key=lambda k: ({"flop": 0, "turn": 1, "river": 2}[k[2]], k[0], k[1]))
        for k in keys:
            g = [r for r in solved if (r["stack"], r["menu"], r["street"]) == k]
            secs = [r["solve_ms"] / 1000 for r in g]
            wall = [r["wall_s"] for r in g]
            rss = [r["peak_rss_mb"] / 1024 for r in g]
            ex = [r["exploitability_pct_pot"] for r in g]
            L.append(f"| {k[0]} | {k[1]} | {k[2]} | {len(g)} | {statistics.median(secs):.1f} | {max(secs):.1f} | {statistics.median(wall):.1f} | {statistics.median(rss):.2f} | {max(rss):.2f} | {statistics.median(ex):.2f} |")
        L.append("")
        L.append("### Every solve run\n")
        L.append("| stack | menu | street | board | solve s | wall s | exploitability % | mem16 GB | peak RSS GB | avg equity (first actor) |")
        L.append("|---|---|---|---|---:|---:|---:|---:|---:|---:|")
        for r in solved:
            L.append(f"| {r['stack']} | {r['menu']} | {r['street']} | {r['board']} | {r['solve_ms']/1000:.1f} | {r['wall_s']:.1f} | {r['exploitability_pct_pot']:.2f} | {gb(r['memory_bytes_compressed'])} | {r['peak_rss_mb']/1024:.2f} | {r['node']['avg_equity']:.3f} |")
        L.append("")
    follow = [r for r in rows if r.get("phase") == "solve_followup"]
    if follow:
        L.append("### Follow-up flop runs (flop policy questions)\n")
        L.append("Q1: does a 1% target make 200bb flops tractable? Q2: 100bb flops. Q3: 200bb 3-bet-pot flops. Q4: 8 vs 16 threads. The run was stopped after Q1's first board on 2026-10-16 evening when the owner redirected the solver work to the GPU.\n")
        L.append("| question | stack | board | target % | threads | outcome | solve s | wall s | exploitability % | mem16 GB | peak RSS GB |")
        L.append("|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|")
        for r in follow:
            outcome = "solved" if r.get("solved") else ("timeout" if r.get("timed_out") else "error")
            L.append(f"| {r['label']} | {r['stack']} | {r['board']} | {r['target_pct']} | {r.get('threads', r.get('threads_req'))} | {outcome} | {r.get('solve_ms', 0)/1000:.1f} | {r.get('wall_s', 0):.1f} | {r.get('exploitability_pct_pot', float('nan')):.2f} | {gb(r.get('memory_bytes_compressed', 0))} | {r.get('peak_rss_mb', 0)/1024:.2f} |")
        L.append("")
    gpu = [r for r in rows if r.get("phase") in ("gpu_solve", "gpu_server") and "board" in r]
    for r in gpu:
        r.setdefault("ev_oop", float("nan")); r.setdefault("ev_ip", float("nan")); r.setdefault("peak_gpu_mb_total", r.get("vram_est_mb", 0)); r.setdefault("gpu_mb_baseline", 0)
        if r.get("phase") == "gpu_server": r["config"] = "server:" + str(r["config"]) + ("" if r.get("engine","").endswith("gpu") else " (CPU fallback)")
    if gpu:
        L.append("## 3. GPU solves (GTOpen CUDA engine, RTX 5070 Ti 16 GB)\n")
        L.append("GTOpen (`third_party/GTOpen`, commit b69ea07) with `SOLVER_GPU=1`, f32 arenas, DCFR, target 0.5% pot, max 3,000 iterations, same ranges and boards as the CPU runs. Menus differ from v1 where noted because the v1 tree (two flop sizes for both players, 2.5x re-raise chains, all-in always offered) is 9.1M nodes / 44 GB in f32 and does not fit the card; see the config files in `oracle/spike/gpu/`. `solve s` is per board including tree build and upload. GPU memory is the whole-card figure sampled by nvidia-smi (baseline shown).\n")
        L.append("| config | board | iterations | exploitability % | solve s | EV OOP / IP (pot share) | peak GPU MB (baseline) |")
        L.append("|---|---|---:|---:|---:|---|---:|")
        for r in gpu:
            L.append(f"| {r['config']} | {r['board']} | {r['iterations']} | {r['exploitability_pct_pot']:.3f} | {r['solve_s']:.1f} | {r['ev_oop']:.1f} / {r['ev_ip']:.1f} | {r['peak_gpu_mb_total']} ({r['gpu_mb_baseline']}) |")
        L.append("")
        cfgs = sorted({r["config"] for r in gpu})
        L.append("| config | n boards | solve s p50 | solve s max | exploitability % p50 |")
        L.append("|---|---:|---:|---:|---:|")
        for c in cfgs:
            g = [r for r in gpu if r["config"] == c]
            secs = [r["solve_s"] for r in g]
            L.append(f"| {c} | {len(g)} | {statistics.median(secs):.1f} | {max(secs):.1f} | {statistics.median([r['exploitability_pct_pot'] for r in g]):.2f} |")
        L.append("")
    not_ok = [r for r in solve if not r.get("solved")]
    if not_ok:
        L.append("### Runs that did not complete\n")
        L.append("| stack | menu | street | board | outcome | mem16 GB | wall s |")
        L.append("|---|---|---|---|---|---:|---:|")
        for r in not_ok:
            why = "skipped: memory cap" if r.get("skipped") else ("timeout" if r.get("timed_out") else f"error: {str(r.get('error', ''))[:60]}")
            L.append(f"| {r['stack']} | {r['menu']} | {r['street']} | {r['board']} | {why} | {gb(r.get('memory_bytes_compressed', 0))} | {r.get('wall_s', 0):.0f} |")
        L.append("")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote", OUT, "rows:", len(rows), "solved:", len(solved))


if __name__ == "__main__":
    main()
