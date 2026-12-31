"""GPU fine-tuning pilot on fresh large-pot hands. Never writes to the playing policy."""
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import hashlib
import math

import torch
from eval import deep_match as deep
from eval.wiz_isolation import IsolatedWiz
from learning import large_pot as lp, pattern_train as pt

cm = deep.cm
ROOT = deep.ROOT.parent / "deep02"
SEED = 3180000000
NAMES = ("cfr", "wiz")
BLOCKS = {"train": 8, "dev": 4}


def check_pause():
    for folder in (ROOT, ROOT.parent, ROOT.parent.parent, Path.cwd()):
        if (folder / "PAUSE").exists():
            raise SystemExit("Paused before next batch")


def manifest():
    files = (__file__, lp.__file__, pt.__file__, pt.pat.__file__, pt.cp.__file__,
             Path(__file__).parents[1] / "eval/wiz_isolation.py")
    return dict(seed=SEED, blocks=BLOCKS, gpu=torch.cuda.get_device_name(),
                parents={name: deep.signature(name, "large") for name in NAMES},
                sources={Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest()
                         for p in files})


def gather(parent, gpu):
    with (patch.object(cm.riverlab, "random_hand_equity", gpu.equity),
          patch.object(cm.riverlab, "cannot_lose", gpu.cannot_lose)):
        for idx, name in enumerate(NAMES):
            with closing(cm.opponent(name) if name == "cfr" else IsolatedWiz()) as rival:
                for k, (split, count) in enumerate(BLOCKS.items()):
                    for i in range(count):
                        check_pause()
                        seed = SEED + 1000 * k + 100 * idx + i
                        path = ROOT / f"{split}-{name}-{i:02d}.json"
                        if not path.exists():
                            parent.reset()
                            parent.start(split)
                            rival.reset()
                            deals = (d for d in pt.cp.training_deals(seed, 3000)
                                     if pt.cp.bucket(cm.flop_class("".join(d.flop))) == split)
                            before = gpu.samples
                            rows = [pt.generate(next(deals), j % 2, parent, rival, j+1, split)
                                    for j in range(100)]
                            cm.publish(path, dict(seed=seed, rows=rows, samples=gpu.samples-before))
                        batch = deep.read(path)
                        if batch["seed"] != seed or len(batch["rows"]) != 100:
                            raise ValueError(f"Invalid batch: {path}")
                        print(name, split, i+1, "/", count, "GPU comparisons", batch["samples"], flush=True)
                        yield split, name, batch


def dataset(parent, gpu):
    parts = {(split, name): [] for split in BLOCKS for name in NAMES}
    seen = set()
    comparisons = 0
    for split, name, batch in gather(parent, gpu):
        comparisons += batch["samples"]
        profile = pt.pat.Profile()
        for h in batch["rows"]:
            key = h["deal"]
            seed, index = map(int, key.split(":"))
            d = pt.make_deal(seed, index)
            if (seed != batch["seed"] or key in seen or h["split"] != split
                    or pt.cp.bucket(cm.flop_class("".join(d.flop))) != split
                    or h["profile"] != profile.vector()
                    or pt.settle(key, h["seat"], h["actions"]) != h["chips"]):
                raise ValueError(f"Invalid training history {key}")
            seen.add(key)
            for s in h["samples"]:
                pot = s["scale"]
                if pot < lp.MIN_POT:
                    continue
                x = lp.encode(s["features"], h["profile"], s["prefix"], h["seat"], pot)
                base, call, raise_value = s["returns"]
                targets = [max(-2., min(2., (v-base)/pot)) if v is not None else 0.
                           for v in (call, raise_value)]
                mask = [call is not None, raise_value is not None]
                weight = min(3., math.sqrt(pot / lp.MIN_POT))
                if split == "train" and name == "cfr" and pot >= lp.BIG_POT:
                    weight *= 1.5
                parts[split, name].append((x, targets + [h["win"]], mask, weight))
            profile.update(h["actions"], 1-h["seat"])
    if not comparisons or not all(parts.values()):
        raise ValueError("Missing CUDA work or empty split")
    return {key: [torch.tensor(t, device="cuda", dtype=torch.float32) for t in zip(*rows)]
            for key, rows in parts.items()}, comparisons


def run():
    check_pause()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    torch.set_num_threads(1)
    config = manifest()
    path = ROOT / "inputs.json"
    if path.exists() and deep.read(path) != config:
        raise RuntimeError("Changed inputs. Preserve this experiment and use a fresh directory.")
    if (ROOT / "result.json").exists():
        print(deep.read(ROOT / "result.json"))
        return
    cm.publish(path, config)
    print("CUDA:", config["gpu"], "loading deep01", flush=True)
    parent = lp.restore(deep.baseline(), deep.read(deep.ROOT / "choice.json")["round"])
    parts, comparisons = dataset(parent, cm.CudaEquity())
    check_pause()
    net = parent.net.cuda()
    train = [torch.cat(tensors) for tensors in zip(*(parts["train", n] for n in NAMES))]
    print("Fine-tuning on CUDA:", len(train[0]), "decisions", flush=True)

    @torch.no_grad()
    def score():
        net.eval()
        return {name: float(pt.objectives(net(x), y, mask, w))
                for name in NAMES for x, y, mask, w in [parts["dev", name]]}

    before = score()
    torch.manual_seed(SEED)
    opt = torch.optim.AdamW(net.parameters(), lr=0.00008)
    net.train()
    for _ in range(3):
        check_pause()
        for ids in torch.randperm(len(train[0]), device="cuda").split(128):
            x, y, mask, w = (t[ids] for t in train)
            opt.zero_grad(set_to_none=True)
            pt.objectives(net(x), y, mask, w).backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1., error_if_nonfinite=True)
            opt.step()
    after = score()
    if not all(map(math.isfinite, [*before.values(), *after.values()])) or manifest() != config:
        raise RuntimeError("Invalid scores or inputs changed during training")
    temp = ROOT / "candidate.tmp"
    torch.save(net.cpu().state_dict(), temp)
    temp.replace(ROOT / "candidate.pt")
    result = dict(gpu=config["gpu"], gpu_comparisons=comparisons,
                  hands={s: len(NAMES)*100*n for s, n in BLOCKS.items()},
                  decisions={f"{s}_{n}": len(t[0]) for (s, n), t in parts.items()},
                  before=before, after=after, passed=all(after[n] < before[n] for n in NAMES))
    cm.publish(ROOT / "result.json", result)
    print(result, flush=True)


if __name__ == "__main__":
    ROOT.mkdir(exist_ok=True, parents=True)
    with cm.lt.pc.writer_lock(ROOT):
        run()
