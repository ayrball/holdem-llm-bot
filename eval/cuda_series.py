"""Independent local GPU series. Check every previously completed CPU hand.

Use the unchanged CPU database as a read-only reference. Never import its
scores. Keep new checkpoints separate and stop before committing any drift.
"""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import time

from eval import series as s
from eval.cuda_equity import CudaEquity
from eval.cuda_matches import accelerated, reference
from eval.series_report import render

ROOT = s.OUTPUT.with_name("million_cuda01")


class LocalMap:
    """One process shares a single GPU context and draws one deal at a time."""
    map = staticmethod(map)


def check_rows(batch, expected, limit):
    for idx,row in batch:
        if idx < limit and row != expected[idx,row["opponent"]]:
            raise ValueError(f"GPU replay mismatch at hand {idx} vs {row['opponent']}")


def cpu_limits():
    folder = s.OUTPUT / "local"
    if not (folder/"PAUSE").is_file():
        raise RuntimeError("Pause the CPU series first")
    with closing(sqlite3.connect((folder/"results.sqlite").as_uri()+"?mode=ro",uri=True)) as db:
        if json.loads(db.execute("SELECT data FROM setup WHERE id=1").fetchone()[0]) != s.fingerprint("local"):
            raise RuntimeError("CPU series fingerprint changed")
        counts = s.standings(db, s.PROFILES)
    s.resume_point(counts,s.PROFILES)
    return {str(run):counts[run,op]["n"] for run,op in counts if op==s.PROFILES[0]}


def config(limits):
    import torch
    cfg=s.fingerprint("local")
    for name in ("cuda_matches.py","cuda_series.py","cuda_equity.py"):
        cfg["files"]["eval/"+name]=s.sha256(Path(__file__).with_name(name))
    cfg.update(backend="CUDA equity",torch=str(torch.__version__),cuda=torch.version.cuda,
               gpu=torch.cuda.get_device_name(0),reference_counts=limits)
    return cfg


def run(db, cfg, gpu):
    folder = ROOT/"local"
    results = s.standings(db,s.PROFILES)
    first,offset = s.resume_point(results,s.PROFILES)
    initial = sum(item["n"] for item in results.values())
    start = time.monotonic()
    last = start
    limits = cfg["reference_counts"]
    checked_target = sum(limits.values()) * len(s.PROFILES)

    def save(status):
        s.report(folder,results,s.PROFILES,status,0 if status in ("Running","Paused","Complete") else 1,initial,start)
        state = json.loads((folder/"status.json").read_text())
        checked = min(state["hands"],checked_target)
        label = (f'CUDA | {cfg["gpu"]} | {checked:,} of {checked_target:,} CPU hands verified')
        html = render({"local":state},status=="Running")
        s.publish(ROOT/"Results.html",html.replace("RIVERLAB &nbsp; / &nbsp; HEADS-UP HOLD'EM",label))
        s.publish(ROOT/"replay.json",json.dumps(dict(checked=checked,target=checked_target,
                  pid=os.getpid(),gpu=cfg["gpu"],session_comparisons=gpu.samples),indent=2))

    try:
        save("Running")
        for number in range(first,s.RUNS+1):
            if (folder/"PAUSE").exists():
                save("Paused")
                return
            if config(limits)!=cfg:
                raise RuntimeError("Code or model changed")
            limit = limits.get(str(number),0)
            expected = reference(number,limit//2) if limit else {}
            for batch in s.local(number,offset,LocalMap()):
                check_rows(batch,expected,limit)
                s.store_rows(db,number,batch)
                s.update(results,number,batch)
                if time.monotonic()-last>=10:
                    save("Running")
                    last = time.monotonic()
                if (folder/"PAUSE").exists():
                    save("Paused")
                    return
            if any(results[number,k]["n"]!=s.HANDS for k in s.PROFILES):
                raise ValueError("Incomplete run")
            save("Running")
            offset=0
        if results!=s.standings(db,s.PROFILES):
            raise ValueError("Database mismatch")
        save("Complete")
    except BaseException as exc:
        save("Stopped: "+type(exc).__name__)
        raise


def main():
    folder = ROOT/"local"
    folder.mkdir(parents=True,exist_ok=True)
    with s.writer_lock(folder):
        gpu = CudaEquity()
        gpu.compare([list(range(9))])
        gpu.samples=0
        with s.writer_lock(s.OUTPUT/"local"):
            limits = cpu_limits()
            cfg = config(limits)
            with accelerated(gpu), closing(s.database(folder,cfg)) as db:
                run(db,cfg,gpu)


if __name__=="__main__":
    main()
