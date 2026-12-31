"""Fixed-policy comparison on fresh deals. Independent from training and earlier matches."""
from contextlib import closing
from unittest.mock import patch
import hashlib
from pathlib import Path
import sys
import time
import torch
from eval import pattern_match as pm
from learning import patterns
from eval.pattern_match import cm,read

ROOT=pm.ROOT.parent/"deep01"
SEED=2930000000
NAMES=("cfr","wiz")
ARMS=("adaptive","large")


def baseline():
    return patterns.restore(pm.prior(),4)


def signature(name,arm):
    h=hashlib.sha256(pm.signature(name,"adaptive").encode())
    h.update(Path(__file__).read_bytes())
    if arm=="large":
        from learning import large_pot as lp
        for p in (Path(lp.__file__),ROOT/"choice.json",ROOT/f"model{read(ROOT/'choice.json')['round']}.pt"):
            h.update(p.read_bytes())
    return h.hexdigest()


def run(arm,name,start,stride):
    if arm not in ARMS or name not in NAMES or not 0<=start<stride:
        raise ValueError("Bad shard")
    torch.set_num_threads(1)
    dest=ROOT/arm/name
    lock=dest/f"worker{start}"
    lock.mkdir(exist_ok=True,parents=True)
    sig=signature(name,arm)
    bot=baseline()
    if arm=="large":
        from learning import large_pot as lp
        bot=lp.restore(bot,read(ROOT/"choice.json")["round"])
    gpu=cm.CudaEquity()
    print(time.ctime(),name,sig,flush=True)
    with (cm.lt.pc.writer_lock(lock),closing(cm.opponent(name)) as rival,
          patch.object(cm.riverlab,"random_hand_equity",gpu.equity),
          patch.object(cm.riverlab,"cannot_lose",gpu.cannot_lose)):
        for i in range(start,cm.BLOCKS,stride):
            if (ROOT/"PAUSE").exists():
                return
            file=dest/f"block{i:03d}.json"
            if file.exists():
                if read(file)["signature"]!=sig:
                    raise RuntimeError("Changed model on resume")
                continue
            if i%25==start and signature(name,arm)!=sig:
                raise RuntimeError("Changed source or weights")
            rows=pm.block(SEED+i,bot,rival,arm)
            cm.publish(file,dict(index=i,arm=arm,opponent=name,signature=sig,rows=rows))
            print(time.ctime(),i,flush=True)
    print("complete",flush=True)


if __name__=="__main__":
    run(sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]))
