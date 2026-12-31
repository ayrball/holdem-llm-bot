"""Repeat only the pilot's WizGTO benchmark with independent strategy processes."""
from contextlib import closing
import hashlib
from pathlib import Path
from unittest.mock import patch

import torch

from eval import flop_pair as fp, wiz_isolation as wi

OUT = fp.ROOT.parent / "flop_isolated01"


def verify(rows, seed, rival):
    stats = fp.audit(rows, seed)
    if stats["short"] or stats["first"]["opponent"]:
        raise ValueError("Uncontrolled WizGTO comparison")
    checked = 0
    for arm in fp.ARMS:
        for stream in wi.replay(rows[arm], rival):
            for deal, actor, seat, token, choice, mode in stream:
                if actor == seat:
                    if token != choice:
                        raise ValueError(f"Opponent replay changed on {deal}")
                    checked += 1
    if checked == 0:
        raise ValueError("No opponent decisions verified")
    return stats, checked


def check_pause():
    fp.check_pause()
    if (OUT / "PAUSE").exists():
        raise SystemExit("Paused isolated repeat")


def signature():
    digest = hashlib.sha256(fp.signature("wiz").encode())
    digest.update(Path(__file__).read_bytes())
    digest.update(Path(wi.__file__).read_bytes())
    return digest.hexdigest()


def run():
    check_pause()
    torch.set_num_threads(1)
    OUT.mkdir(exist_ok=True)
    with fp.cm.lt.pc.writer_lock(OUT), closing(wi.IsolatedWiz()) as rival:
        sig = signature()
        gpu = fp.cm.CudaEquity()
        control = fp.lp.restore(fp.deep.baseline(), 3)
        models = {"control": control, "skip": fp.SkipFlop(fp.deep.baseline(), control.net)}
        blocks = []
        checked = 0
        with (patch.object(fp.cm.riverlab, "random_hand_equity", gpu.equity),
              patch.object(fp.cm.riverlab, "cannot_lose", gpu.cannot_lose)):
            for i in range(fp.BLOCKS):
                check_pause()
                path = OUT / f"pair{i:02d}.json"
                seed = fp.SEED+i
                header = dict(seed=seed, signature=sig, opponent="wiz", isolated=True)
                if path.exists():
                    saved = fp.deep.read(path)
                    if any(saved[k] != v for k, v in header.items()):
                        raise ValueError("Isolated repeat inputs changed")
                    rows = saved["rows"]
                else:
                    rows = {}
                    for arm in (fp.ARMS if i%2 == 0 else fp.ARMS[::-1]):
                        check_pause()
                        rows[arm] = fp.deep.pm.block(seed, models[arm], rival, arm)
                stats, count = verify(rows, seed, rival)
                check_pause()
                if not path.exists():
                    fp.cm.publish(path, dict(header, rows=rows))
                blocks.append(stats)
                checked += count
                print(i+1, "of", fp.BLOCKS, "verified", count, flush=True)
        if sig != signature():
            raise ValueError("Inputs changed during repeat")
        report = dict(fp.summarize(blocks), verified_actions=checked,
                      source="flop_pair01", independent_deals_added=0)
        fp.cm.publish(OUT/"report.json", report)
        print(report)


if __name__ == "__main__":
    run()

