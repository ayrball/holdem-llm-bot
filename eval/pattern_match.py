"""Independent, paired holdout. No fit code reads the match directories."""
import hashlib
import json
import sys
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import torch
from eval import cycle_match as cm
from eval.cycle_report import check
from learning import cycle_fit, cycle_policy

ROOT=cm.ROOT.parent/"patterns01"
SEED=2814000000
PREVIOUS=cm.ROOT/"round01/model.pt"
NAMES=("cfr","wiz")


def read(p):
    return json.loads(p.read_text())


def prior():
    return cycle_policy.Challenger(cm.ab.Assessment(),cycle_fit.load(1))


def signature(name,arm):
    h=hashlib.sha256(cm.fingerprint(name).encode())
    paths=[__file__,PREVIOUS,cycle_policy.__file__,cycle_fit.__file__]
    if arm=="adaptive":
        from learning import patterns
        best=read(ROOT/"selected.json")["round"]
        paths.extend([patterns.__file__,ROOT/"selected.json",ROOT/f"r{best}/model.pt"])
    for p in paths:
        h.update(Path(p).read_bytes())
    return h.hexdigest()


def block(seed,bot,rival,arm):
    rival.reset()
    if hasattr(bot,"reset"):
        bot.reset()
    rows=[]
    for i,d in enumerate(cm.deals(seed,cm.BLOCK,cm.BLOCKED)):
        for leg in (0,1):
            key=f"leg{leg}"
            seat=(i+leg)%2
            if hasattr(bot,"start"):
                bot.start(key)
            chips,actions,sources=cm.play(d,seat,"calibrated",bot,rival,key,i+1)
            r=dict(arm=arm,seat=seat,deal=d.deal_key,actions=actions,
                   chips=chips,sources=json.loads(sources))
            if hasattr(bot,"observe"):
                r["prior_hands"]=bot.profile.n
                if r["prior_hands"]!=i:
                    raise ValueError("Profile leak")
                bot.observe(actions,1-seat)
            rows.append(r)
    check(rows,seed,[arm])
    return rows


def run(arm,name,worker,workers):
    if arm not in ("prior","adaptive") or name not in NAMES or not 0<=worker<workers:
        raise ValueError("Bad worker")
    torch.set_num_threads(1)
    dest=ROOT/"holdout"/arm/name
    lock=dest/f"worker{worker}"
    lock.mkdir(parents=True,exist_ok=True)
    sig=signature(name,arm)
    bot=prior()
    if arm=="adaptive":
        from learning.patterns import restore
        bot=restore(bot,read(ROOT/"selected.json")["round"])
    gpu=cm.CudaEquity()
    print(time.ctime(),arm,name,worker,"loading",sig,flush=True)
    with (cm.lt.pc.writer_lock(lock),closing(cm.opponent(name)) as rival,
          patch.object(cm.riverlab,"random_hand_equity",gpu.equity),
          patch.object(cm.riverlab,"cannot_lose",gpu.cannot_lose)):
        for i in range(worker,cm.BLOCKS,workers):
            if (ROOT/"PAUSE").exists():
                return
            path=dest/f"block{i:03d}.json"
            if path.exists():
                if read(path)["signature"]!=sig:
                    raise RuntimeError("Changed input")
                continue
            if i%25==worker and sig!=signature(name,arm):
                raise RuntimeError("Changed input")
            rows=block(SEED+i,bot,rival,arm)
            cm.publish(path,dict(index=i,opponent=name,arm=arm,signature=sig,rows=rows))
            print(time.ctime(),i,flush=True)
    print("complete",arm,name,worker,flush=True)


if __name__=="__main__":
    run(sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]))
