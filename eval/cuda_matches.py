"""Replay completed local validation deals with CUDA, without writing to the series.

Usage: python -m eval.cuda_matches --deals 128 --run 1
The original policy, action selection, chip accounting and RNG stay on CPU.
Only showdown scoring for equity estimates runs on GPU. Run in a separate
process because the context temporarily changes module bindings.
"""
import argparse
from contextlib import contextmanager, closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from time import perf_counter
from unittest.mock import patch

from eval.external_matches import players, play
from eval.matches import validation_deals
from eval.series import OUTPUT, SEED, HANDS, RUNS, fingerprint, local_rows
from oracle.precompute import sha256
import riverlab


@contextmanager
def accelerated(gpu):
    players()
    from examples.players import honest_player
    with (patch.object(riverlab, "random_hand_equity", gpu.equity),
          patch.object(riverlab, "cannot_lose", gpu.cannot_lose),
          patch.object(honest_player, "estimate_hole_card_win_rate", gpu.honest)):
        yield


def reference(run, count):
    if not (1 <= run <= RUNS and 1 <= count <= HANDS//2):
        raise ValueError("Invalid run or deal count")
    db = OUTPUT / "local" / "results.sqlite"
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True, timeout=10)) as conn:
        if json.loads(conn.execute("SELECT data FROM setup WHERE id=1").fetchone()[0]) != fingerprint("local"):
            raise ValueError("CPU series and current code differ")
        rows = conn.execute("""SELECT idx,rival,seat,chips,deal,flop,actions,sources,adjusted
            FROM hands WHERE run=? AND idx<?""",(run,2*count)).fetchall()
    if len(rows)!=6*count:
        raise ValueError("Choose deals already recorded by the CPU series")
    return {(i,op):dict(opponent=op,seat=seat,chips=c,deal=d,group=g,actions=a,
                        sources=json.loads(s),adjusted=json.loads(adj))
            for i,op,seat,c,d,g,a,s,adj in rows}


def replay(run, count, cpu=False):
    from eval.cuda_equity import CudaEquity
    import torch
    expected = reference(run,count)
    players()
    deals = list(validation_deals(SEED+run,count))
    gpu = CudaEquity()
    gpu.compare([list(range(9))])  # exclude one-time kernel compilation
    gpu.samples = 0

    def timed():
        start = perf_counter()
        seen = set()
        for n, deal in enumerate(deals):
            for idx,row in local_rows(2*n,deal,play(deal)):
                key = idx,row["opponent"]
                if key in seen or row != expected[key]:
                    raise ValueError(f"CPU series mismatch at run {run} hand {key}")
                seen.add(key)
        if len(seen)!=len(expected):
            raise ValueError("Incomplete replay")
        return perf_counter()-start

    with accelerated(gpu):
        seconds = timed()
    if not gpu.samples:
        raise ValueError("No GPU comparisons in sample")
    result = dict(utc=datetime.now(timezone.utc).isoformat(),gpu=torch.cuda.get_device_name(0),
                  torch=str(torch.__version__),cuda=torch.version.cuda,run=run,seed=SEED+run,
                  matched_hands=len(expected),comparisons=gpu.samples,
                  gpu_seconds=seconds,gpu_hands_per_second=len(expected)/seconds,
                  kernel_sha256=sha256(Path(__file__).with_name("cuda_equity.py")))
    if cpu:
        host = timed()
        result.update(cpu_seconds=host,cpu_hands_per_second=len(expected)/host,
                      single_worker_speedup=host/seconds)
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deals", type=int, default=128)
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--cpu", action="store_true", help="Also time a single CPU worker")
    parser.add_argument("--out", type=Path, help="Write a new JSON report")
    args = parser.parse_args()
    report = json.dumps(replay(args.run,args.deals,args.cpu),indent=2,allow_nan=False)
    print(report)
    if args.out:
        with args.out.open("x",encoding="utf8") as stream:
            stream.write(report+"\n")
