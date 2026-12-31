"""Compare the frozen candidate against itself with its opponent vector set to zero."""
import sys
from contextlib import closing
from unittest.mock import patch
import torch
from eval.pattern_match import ROOT,SEED,block,read,signature,cm,prior,NAMES
from eval.pattern_report import verify,combine,compare
from learning import patterns as pat

COUNT=50


def run(name):
    if name not in NAMES:
        raise ValueError(name)
    torch.set_num_threads(1)
    gpu=cm.CudaEquity()
    bot=pat.restore(prior(),read(ROOT/"selected.json")["round"])
    dest=ROOT/"neutral"/name
    dest.mkdir(exist_ok=True,parents=True)
    sig=signature(name,"adaptive")
    paired,neutral={},{}
    with (cm.lt.pc.writer_lock(dest),closing(cm.opponent(name)) as rival,
          patch.object(cm.riverlab,"random_hand_equity",gpu.equity),
          patch.object(cm.riverlab,"cannot_lose",gpu.cannot_lose),
          patch.object(pat.Profile,"vector",lambda self:[0.]*len(pat.PRIORS))):
        for i in range(COUNT):
            if (ROOT/"PAUSE").exists():
                return
            filename=f"block{i:03d}.json"
            new=dest/filename
            if not new.exists():
                rows=block(SEED+i,bot,rival,"neutral")
                cm.publish(new,dict(index=i,opponent=name,arm="neutral",signature=sig,rows=rows))
            neutral[i],keys=verify(read(new),name,"neutral",i,sig)
            candidate=read(ROOT/"holdout/adaptive"/name/filename)
            paired[i],other=verify(candidate,name,"adaptive",i,sig)
            if keys!=other:
                raise ValueError("Unmatched hands")
            print(i+1,"/",COUNT,flush=True)
        if sig!=signature(name,"adaptive"):
            raise ValueError("Model changed")
        delta=compare(neutral,paired)
        cm.publish(dest/"control.json",dict(history=combine(paired),neutral=combine(neutral),paired=delta))
        print(name,delta,flush=True)


if __name__=="__main__":
    run(sys.argv[1])
