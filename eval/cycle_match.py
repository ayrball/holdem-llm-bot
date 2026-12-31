"""Local, resumable 100k benchmark of the fixed price01 candidate."""
import hashlib
import json
import sys
import time
from pathlib import Path
from contextlib import closing
from unittest.mock import patch

import torch
from eval import price_test as ab
from eval.hunl_paired import CHECKPOINTS, Cfr, Wiz, deals, lt, play, CudaEquity, riverlab, flop_class
from eval.hunl_rivals import CFR,WIZ,ROOT as RIVALS
from eval.hunl_progress import settle
from oracle.clean_data import split_for

ROOT=ab.ROOT.parent/"cycle01"
BENCH_SEED=2701290000
BLOCK=100
BLOCKS=500
BLOCKED={flop_class(b) for boards in json.loads((lt.ROOT/"boards.json").read_text()).values() for b in boards}


def publish(p,data):
    tmp=p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,allow_nan=False,separators=(",",":")))
    tmp.replace(p)


def fingerprint(opp):
    base=Path(__file__).resolve().parents[1]
    paths=[Path(__file__),ab.MODEL,*CHECKPOINTS,lt.ROOT/"preflop/hu200bb_tree.json",
           lt.ROOT/"boards.json",lt.st.MODEL.with_name("portable.json.gz")]
    paths += [base/file for file in ("riverlab.py","eval/price_test.py","learning/price_model.py",
             "learning/strategy.py","learning/limp_train.py","learning/portable.py",
             "oracle/preflop/hu200bb_tree.json","oracle/preflop/hu200bb_minraise_tree.json",
             "engine/hand.py","engine/menus.py","engine/deal.py","eval/hunl_paired.py",
             "eval/hunl_rivals.py","eval/hunl_progress.py","eval/cuda_equity.py")]
    if opp=="wiz":
        paths.append(base/"eval/wiz_cycle.cjs")
    digest=hashlib.sha256((CFR if opp=="cfr" else WIZ).encode())
    for p in paths:
        digest.update(hashlib.sha256(p.read_bytes()).digest())
    return digest.hexdigest()


def play_block(b,seed,models,rival):
    rows=[]
    rival.reset()
    for i,deal in enumerate(deals(seed+b,BLOCK,BLOCKED)):
        if split_for(flop_class("".join(deal.flop)))!="validation":
            raise ValueError("Non-validation deal")
        for leg in range(2):
            seat=(i+leg)%2
            for arm,bot in models.items():
                chips,actions,src=play(deal,seat,"calibrated",bot,rival,f"{arm}_{leg}",i+1)
                if settle(deal.deal_key,seat,actions)!=chips:
                    raise ValueError("Chip ledger mismatch")
                rows.append(dict(arm=arm,deal=deal.deal_key,seat=seat,chips=chips,
                                 actions=actions,sources=json.loads(src)))
    if len(rows)!=2*BLOCK*len(models):
        raise ValueError("Incomplete block")
    return rows


def opponent(opp):
    if opp=="cfr":
        return Cfr()
    from eval.wiz_cycle import LocalWiz
    return LocalWiz()


def run(opp,worker,workers):
    if opp not in ("wiz","cfr") or not 0<=worker<workers:
        raise ValueError("Invalid shard")
    torch.set_num_threads(1)
    folder=ROOT/"benchmark"/opp
    folder.mkdir(exist_ok=True,parents=True)
    locked=folder/str(worker)
    locked.mkdir(exist_ok=True)
    signature=fingerprint(opp)
    gpu=CudaEquity()
    bot=ab.Assessment()
    print(time.ctime(),opp,worker,"loading",signature,flush=True)
    with (lt.pc.writer_lock(locked),closing(opponent(opp)) as rival,
          patch.object(riverlab,"random_hand_equity",gpu.equity),
          patch.object(riverlab,"cannot_lose",gpu.cannot_lose)):
        print(time.ctime(),"ready",flush=True)
        for b in range(worker,BLOCKS,workers):
            path=folder/f"block{b:03d}.json"
            if (ROOT/"PAUSE").exists():
                return
            if path.exists():
                block=json.loads(path.read_text())
                if block["signature"]!=signature or len(block["rows"])!=2*BLOCK or block["workers"]!=workers:
                    raise ValueError("Mismatch on resume")
                continue
            if b%10==worker and fingerprint(opp)!=signature:
                raise RuntimeError("Changed source or weights")
            start=time.perf_counter()
            rows=play_block(b,BENCH_SEED,{"price01":bot},rival)
            seconds=time.perf_counter()-start
            publish(path,dict(opponent=opp,signature=signature,workers=workers,index=b,
                              seconds=seconds,rows=rows))
            print(time.ctime(),b,len(rows),round(seconds,2),"s",sum(r["chips"] for r in rows)/len(rows),"BB/100",flush=True)
    print("complete",opp,worker,flush=True)


if __name__=="__main__":
    run(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))

