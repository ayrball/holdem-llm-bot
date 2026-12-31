"""Generate independent training hands from the incumbent. Resumable per 100 deals."""
from contextlib import closing
import hashlib
import json
from pathlib import Path
import time
from unittest.mock import patch

import torch
from eval.cycle_match import ROOT,opponent,publish,fingerprint,lt,riverlab,CudaEquity,ab
from learning import cycle_policy as policy
from learning.price_deals import training_deals

BATCHES=25
NAMES=("cfr","wiz")


def folder(i):
    return ROOT/f"round{i:02d}"


def get(path):
    return json.loads(path.read_text())


def check_pause():
    if (ROOT/"PAUSE").exists():
        print("Paused",flush=True)
        raise SystemExit


def gather(i,name,bot,rival,parent):
    dest=folder(i)/name
    dest.mkdir(exist_ok=True,parents=True)
    h=hashlib.sha256(fingerprint(name).encode())
    for file in (__file__,policy.__file__,training_deals.__code__.co_filename):
        h.update(Path(file).read_bytes())
    if parent:
        h.update((folder(parent)/"model.pt").read_bytes())
    sig=h.hexdigest()
    for j in range(BATCHES):
        check_pause()
        path=dest/f"train{j:03d}.json"
        seed=2710000000+i*1000+NAMES.index(name)*100+j
        if not path.exists():
            rows=policy.collect(seed,bot,rival)
            publish(path,dict(seed=seed,signature=sig,parent=parent,rows=rows))
            print(time.ctime(),i,name,j+1,sum(len(r["samples"]) for r in rows),"decisions",flush=True)
        data=get(path)
        if (data["signature"]!=sig or data["parent"]!=parent or len(data["rows"])!=100
                or seed!=data["seed"]):
            raise RuntimeError(path)


def initial():
    torch.set_num_threads(1)
    gpu=CudaEquity()
    bot=ab.Assessment()
    folder(1).mkdir(exist_ok=True,parents=True)
    with (lt.pc.writer_lock(folder(1)),
          patch.object(riverlab,"random_hand_equity",gpu.equity),
          patch.object(riverlab,"cannot_lose",gpu.cannot_lose)):
        for name in NAMES:
            print(time.ctime(),"loading",name,flush=True)
            with closing(opponent(name)) as rival:
                gather(1,name,bot,rival,0)


if __name__=="__main__":
    initial()
