"""Targeted follow-up flop solves to choose the flop policy (run after run_spike.py).

Questions:
  Q1  Does a 1% pot target make 200bb SRP flops tractable (vs 0.5%)?
  Q2  How long are 100bb SRP flops at 0.5% and 1%?
  Q3  How long are 200bb 3-bet-pot flops (2.2 GB trees) at 0.5%?
  Q4  Thread scaling: 8 vs 16 threads on a 6 GB tree (memory-bound?).
Rows are appended to results.jsonl with phase "solve_followup".
"""
from __future__ import annotations

import time

from run_spike import gb, make_request, record, run_cli

PLAN = [
    # (label, stack, menu, board, target_pct, threads, timeout_s)
    ("Q1 200bb SRP rainbow @1%",     "200bb_SRP", "v1", "Ks7h2d", 1.0, 0, 720),
    ("Q1 200bb SRP monotone @1%",    "200bb_SRP", "v1", "Jc9c5c", 1.0, 0, 720),
    ("Q1 200bb SRP paired @1%",      "200bb_SRP", "v1", "As5h5d", 1.0, 0, 720),
    ("Q2 100bb SRP rainbow @0.5%",   "100bb_SRP", "v1", "Ks7h2d", 0.5, 0, 720),
    ("Q2 100bb SRP rainbow @1%",     "100bb_SRP", "v1", "Ks7h2d", 1.0, 0, 720),
    ("Q2 100bb SRP monotone @1%",    "100bb_SRP", "v1", "Jc9c5c", 1.0, 0, 720),
    ("Q3 200bb 3BP rainbow @0.5%",   "200bb_3BP", "v1", "Ks7h2d", 0.5, 0, 720),
    ("Q3 200bb 3BP monotone @0.5%",  "200bb_3BP", "v1", "Jc9c5c", 0.5, 0, 720),
    ("Q4 200bb SRP monotone @1% 8thr","200bb_SRP", "v1", "Jc9c5c", 1.0, 8, 720),
]


def main() -> None:
    t_start = time.perf_counter()
    for label, stack, menu, board, tgt, threads, timeout in PLAN:
        req = make_request(stack, menu, "flop", board, solve=True, compression=True, target_pct=tgt, max_iter=3000, threads=threads)
        r = run_cli(req, timeout)
        row = {"phase": "solve_followup", "label": label, "stack": stack, "menu": menu, "street": "flop", "board": board, "target_pct": tgt, "threads_req": threads, **r}
        record(row)
        if r.get("solved"):
            print(f"{label:<32} solve {r['solve_ms']/1000:7.1f}s  wall {r['wall_s']:7.1f}s  expl {r['exploitability_pct_pot']:.2f}%  mem16 {gb(r['memory_bytes_compressed'])} GB  peakRSS {r['peak_rss_mb']/1024:.2f} GB  threads {r.get('threads')}", flush=True)
        else:
            print(f"{label:<32} {'TIMEOUT' if r.get('timed_out') else 'ERROR'} wall {r['wall_s']:.0f}s  peakRSS {r['peak_rss_mb']/1024:.2f} GB  {r.get('error','')}", flush=True)
    print(f"follow-up done in {(time.perf_counter()-t_start)/60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
