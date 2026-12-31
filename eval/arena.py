"""Play the SolverBot against scripted opponents and report errors and results.

    python -m eval.arena --hands 1000 --workers 3 --out runs/gate1

Every deal is played twice with the seats swapped, so card luck largely cancels. Each hand is one line of hands.jsonl;
rerunning with the same --out skips hands already there. Product gate 1 is 1,000 hands with no error.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import statistics
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

from agent.solverbot import SolverBot
from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from eval.bots import NAMES, make_bot
from oracle.pfs_client import PfsClient

STACK = 20_000
ALL = (*NAMES, "check_call+limp")


def play_hand(bots, seed: int, index: int) -> tuple[Hand, list]:
    """bots[0] is the big blind. Returns the finished hand and every decision as (seat, street, decision, seconds)."""
    h = Hand(make_deal(seed, index), STACK, V1G, hand_id=f"{seed}:{index}")
    log = []
    while not h.over:
        seat = h.actor
        t0 = time.perf_counter()
        d = bots[seat].act(h.snapshot(seat))
        log.append((seat, h.street, d, time.perf_counter() - t0))
        h.apply(d.token)
    if sum(h.payoffs()) != 0:
        raise AssertionError(f"chips do not balance: {h.payoffs()}")
    return h, log


def _record(solver: SolverBot, spec: str, seed: int, index: int, seat: int) -> dict:
    row = {"opponent": spec, "seed": seed, "index": index, "seat": seat}
    opp = make_bot(spec)
    try:
        h, log = play_hand((solver, opp) if seat == 0 else (opp, solver), seed, index)
    except Exception:
        return {**row, "error": traceback.format_exc()}
    mine = [x for x in log if x[0] == seat]
    return {**row, "won": int(h.payoffs()[seat]), "line": h.canon_prefix(), "board": "".join(h.board),
            "sources": Counter(d.source for _, _, d, _ in mine), "seconds": [round(s, 2) for *_, s in mine],
            "solver_errors": [e for _, _, d, _ in mine for e in d.errors],
            "loose": sum(1 for _, _, d, _ in mine if d.status == "time_limit")}


def _worker(jobs, results, threads: int, target: float, limit: float) -> None:
    with PfsClient(threads=threads) as client:
        solver = SolverBot(client, target_pct=target, time_limit_s=limit)
        while (job := jobs.get()) is not None:
            results.put(_record(solver, *job))


def report(rows: list[dict]) -> str:
    out = [f"{'opponent':<18}{'hands':>6}{'errors':>8}{'bb/100':>9}{'+/-':>7}"]
    for spec in sorted({r["opponent"] for r in rows}):
        mine = [r for r in rows if r["opponent"] == spec]
        won: dict[int, list[int]] = {}
        for r in mine:
            if "error" not in r:
                won.setdefault(r["index"], []).append(r["won"])
        pairs = [sum(w) / 2 for w in won.values() if len(w) == 2]
        rate = statistics.mean(pairs) if pairs else float("nan")
        half = 1.96 * statistics.stdev(pairs) / len(pairs) ** 0.5 if len(pairs) > 1 else float("nan")
        out.append(f"{spec:<18}{len(mine):>6}{sum('error' in r for r in mine):>8}{rate:>9.0f}{half:>7.0f}")
    good = [r for r in rows if "error" not in r]
    sources = sum((Counter(r["sources"]) for r in good), Counter())
    secs = sorted(s for r in good for s in r["seconds"])
    out += ["", f"hands {len(rows)}, errors {len(rows) - len(good)}, solver failures survived {sum(len(r['solver_errors']) for r in good)}, "
                f"solves stopped by the time limit {sum(r['loose'] for r in good)}",
            f"decisions by source: {dict(sources)}"]
    if secs:
        out.append(f"seconds per decision: median {secs[len(secs) // 2]}, 95% {secs[int(len(secs) * .95)]}, max {secs[-1]}")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hands", type=int, default=1000)
    ap.add_argument("--bots", default=",".join(ALL), help="comma-separated; add +limp to make a bot limp")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--target", type=float, default=1.0, help="solver accuracy, %% of the pot")
    ap.add_argument("--limit", type=float, default=5.0, help="seconds per solve")
    ap.add_argument("--out", default="runs/arena")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = out / "hands.jsonl"
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    done = {(r["opponent"], r["seed"], r["index"], r["seat"]) for r in rows}
    specs = a.bots.split(",")
    for s in specs:
        make_bot(s)
    todo = [(specs[k % len(specs)], a.seed, k // len(specs), seat) for k in range((a.hands + 1) // 2) for seat in (0, 1)]
    todo = [j for j in todo[:a.hands] if j not in done]
    jobs, results = mp.Queue(), mp.Queue()
    for j in todo + [None] * a.workers:
        jobs.put(j)
    threads = max(1, (os.cpu_count() or 4) // a.workers)
    procs = [mp.Process(target=_worker, args=(jobs, results, threads, a.target, a.limit), daemon=True) for _ in range(a.workers)]
    for p in procs:
        p.start()
    t0 = time.time()
    with log.open("a", encoding="utf-8") as f:
        for n in range(1, len(todo) + 1):
            row = results.get(timeout=300)
            rows.append(row)
            f.write(json.dumps(row) + "\n")
            f.flush()
            if "error" in row:
                print("ERROR", row["opponent"], row["seed"], row["index"], row["seat"], row["error"].splitlines()[-1], flush=True)
            if n % 50 == 0:
                print(f"{n}/{len(todo)} hands, {(time.time() - t0) / n:.2f} s each", flush=True)
    for p in procs:
        p.join(timeout=20)
    text = report(rows)
    (out / "report.txt").write_text(text + "\n", encoding="utf-8")
    print(text)
    return 1 if any("error" in r for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
