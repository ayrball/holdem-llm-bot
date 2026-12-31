"""Independent 100k-hand comparison per model and opponent. No pilot blocks enter the totals."""
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import torch

from eval import large_refresh_pair as pair, large_refresh_review as review

OUT = pair.OUT.parent / "deep02_confirm01"
SEED = 3182000000
BLOCKS = 500


def run():
    pair.refresh.check_pause()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    if (OUT / "PAUSE").exists():
        raise SystemExit("Confirmation paused")
    parent = pair.deep.read(pair.OUT / "report.json")
    if parent["signature"] != pair.signature():
        raise RuntimeError("The two models must match the frozen pilot")
    if SEED < pair.SEED + pair.BLOCKS or any(parent[k]["blocks"] != pair.BLOCKS for k in pair.deep.NAMES):
        raise ValueError("Seed overlap or incomplete pilot")
    plan = dict(seed=SEED, blocks=BLOCKS, hands_per_arm=2*BLOCKS*pair.cm.BLOCK,
                models=list(pair.ARMS), opponents=list(pair.deep.NAMES), signature=parent["signature"],
                runner=sha256(Path(__file__).read_bytes()).hexdigest(),
                review=sha256(Path(review.__file__).read_bytes()).hexdigest())
    path = OUT / "plan.json"
    if path.exists():
        if pair.deep.read(path) != plan:
            raise RuntimeError("Frozen confirmation plan changed")
    else:
        pair.cm.publish(path, plan)
    # Reuse the exact pilot checks without editing any signed pilot source or results.
    with patch.multiple(pair, OUT=OUT, SEED=SEED, BLOCKS=BLOCKS), patch.object(review, "OUT", OUT):
        pair.run()
        result = pair.deep.read(OUT / "report.json")
        if result["seed"] != SEED or result["signature"] != plan["signature"]:
            raise ValueError("Confirmation metadata mismatch")
        for name in pair.deep.NAMES:
            if (result[name]["blocks"] != BLOCKS or
                    any(result[name]["models"][a]["hands"] != plan["hands_per_arm"] for a in pair.ARMS)):
                raise ValueError("Incomplete confirmation")
        pair.check_pause()
        if not (OUT / "review.json").exists():
            # Each review row uses only this experiment's saved decisions.
            summary = dict(source=result["signature"], seed=SEED, gpu=result["gpu"])
            for name in pair.deep.NAMES:
                summary[name] = review.review(name, result)
            pair.check_pause()
            pair.cm.publish(OUT / "review.json", summary)
        saved = pair.deep.read(OUT / "review.json")
        if saved["source"] != plan["signature"] or saved["seed"] != SEED:
            raise ValueError("Incompatible review")
        for name in pair.deep.NAMES:
            models = result[name]["models"]
            if (len(saved[name]["changes"]) != result[name]["changed"] or
                    saved[name]["net_change"] != models["deep02"]["net"] - models["deep01"]["net"]):
                raise ValueError("Confirmation payout mismatch")
        print("Confirmation and sensitivity review complete", flush=True)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with pair.cm.lt.pc.writer_lock(OUT):
        run()
