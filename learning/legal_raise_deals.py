"""Collect fresh deep01 training histories for an opponent profile comparison."""
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch

import torch
from learning import large_refresh as previous

ROOT = previous.ROOT.parent / "deep03"
SEED = 3190000000
BLOCKS = {"train": 30, "dev": 10}


def pause():
    previous.check_pause()
    if (ROOT / "PAUSE").exists():
        raise SystemExit("Paused legal raise experiment")


def config():
    return dict(previous.manifest(), seed=SEED, blocks=BLOCKS,
                generator=sha256(Path(__file__).read_bytes()).hexdigest())


def collect():
    pause()
    torch.set_num_threads(1)
    gpu = previous.cm.CudaEquity()
    plan = config()
    manifest = ROOT / "inputs.json"
    if manifest.exists():
        if previous.deep.read(manifest) != plan:
            raise ValueError("Do not mix inputs on resume")
    else:
        previous.cm.publish(manifest, plan)
    if (ROOT / "collected.json").exists():
        return
    print("Collecting fresh hands on", plan["gpu"], flush=True)
    parent = previous.lp.restore(previous.deep.baseline(), 3)
    counts = {k: 0 for k in BLOCKS}
    comparisons = 0
    with patch.multiple(previous, ROOT=ROOT, SEED=SEED, BLOCKS=BLOCKS):
        for split, name, batch in previous.gather(parent, gpu):
            counts[split] += len(batch["rows"])
            comparisons += batch["samples"]
    if counts != {k: 200*v for k,v in BLOCKS.items()} or not comparisons or config() != plan:
        raise ValueError("Incomplete collection")
    pause()
    previous.cm.publish(ROOT / "collected.json", dict(hands=counts, comparisons=comparisons))
    print(counts, comparisons, flush=True)


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    with previous.cm.lt.pc.writer_lock(ROOT):
        collect()
