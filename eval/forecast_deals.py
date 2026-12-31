"""Fresh validation sessions for a public-action forecast audit. No fitting."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import torch
from eval import flop_pair as pilot, wiz_isolation as wiz
from learning.large_refresh import cm, deep, lp, check_pause, manifest

ROOT = deep.ROOT.parent / "forecast01"
SEED = 3201000000
BLOCKS = 24


def pause():
    check_pause()
    if (ROOT / "PAUSE").exists():
        raise SystemExit("Paused forecast validation")


def config():
    return dict(manifest(), seed=SEED, blocks=BLOCKS,
                runner=sha256(Path(__file__).read_bytes()).hexdigest())


def verify(batch, name, i):
    seed = SEED+i
    rows = batch["rows"]
    if batch["seed"] != seed or batch["opponent"] != name or batch["comparisons"] <= 0:
        raise ValueError("Bad session header")
    keys = pilot.expected_deals(seed)
    pilot.check(rows, seed, ["large"])
    for j, r in enumerate(rows):
        index, leg = divmod(j, 2)
        if (r["deal"], r["seat"], r["prior_hands"]) != (keys[index], (index+leg)%2, index):
            raise ValueError("Wrong seat, hand or history")
        if any(k.endswith(":short") and n for k,n in r["sources"].items()):
            raise ValueError("Incomplete rival sample")


def run():
    pause()
    torch.set_num_threads(1)
    gpu = cm.CudaEquity()
    cfg = config()
    if deep.read(deep.ROOT / "choice.json")["round"] != 3:
        raise ValueError("Expected frozen deep01 round 3")
    path = ROOT / "config.json"
    if path.exists():
        if deep.read(path) != cfg:
            raise ValueError("Preserve original inputs")
    else:
        cm.publish(path, cfg)
    done = ROOT / "complete.json"
    if done.exists():
        return
    bot = lp.restore(deep.baseline(), 3)
    stats = {}
    with (patch.object(cm.riverlab, "random_hand_equity", gpu.equity),
          patch.object(cm.riverlab, "cannot_lose", gpu.cannot_lose)):
        for name in deep.NAMES:
            comparisons = decisions = 0
            with closing(cm.opponent(name) if name == "cfr" else wiz.IsolatedWiz()) as rival:
                for i in range(BLOCKS):
                    pause()
                    file = ROOT / f"{name}-{i:02d}.json"
                    if file.exists():
                        batch = deep.read(file)
                    else:
                        before = gpu.samples
                        rows = deep.pm.block(SEED+i, bot, rival, "large")
                        batch = dict(rows=rows, seed=SEED+i, opponent=name, comparisons=gpu.samples-before)
                    verify(batch, name, i)
                    comparisons += batch["comparisons"]
                    if name == "wiz":
                        for stream in wiz.replay(batch["rows"], rival):
                            for _, actor, seat, token, choice, _ in stream:
                                if actor == seat:
                                    if choice != token:
                                        raise ValueError("WizGTO replay mismatch")
                                    decisions += 1
                    if not file.exists():
                        cm.publish(file, batch)
                    print(name, i+1, "/", BLOCKS, flush=True)
            stats[name] = dict(hands=2*BLOCKS*cm.BLOCK, comparisons=comparisons, replayed=decisions)
    pause()
    if config() != cfg or not stats["wiz"]["replayed"]:
        raise ValueError("Input drift or incomplete replay")
    cm.publish(done, stats)
    print(stats)


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    with cm.lt.pc.writer_lock(ROOT):
        run()
