"""Fresh training deals against frozen local opponents. Never read the benchmark database."""
import argparse
import json
from contextlib import closing
from itertools import count
from unittest.mock import patch

import torch
import riverlab
from engine.deal import make_deal
from engine.hand import Hand,V1G
from eval.cuda_equity import CudaEquity
from eval.hunl_paired import Candidate, lt
from eval.hunl_rivals import Wiz, Cfr
from oracle.clean_data import flop_class,split_for

ROOT=lt.ROOT.parent/"price01"
JOBS={"cfr":(890446500,6000),**{f"wiz{j}":(890446501+j,1200) for j in range(3)}}


def training_deals(seed,limit):
    selected=0
    for i in count():
        d=make_deal(seed,i)
        if split_for(flop_class("".join(d.flop)))!="train":
            continue
        yield d
        selected+=1
        if selected==limit:
            break


def simulate(bot,rival,d,seat,number):
    game=Hand(d,20000,V1G,action_key="price01/"+d.deal_key)
    sources=[]
    while not game.over:
        s=game.snapshot(game.actor)
        if s.seat==seat:
            p,src=bot.decide(s,"trained")
            a=riverlab.pick(p,game.rng_u())
            if a not in s.legal:
                raise ValueError("Illegal training action")
            sources.append(src)
        else:
            a,_=rival.act(s,"training",number,game.rng_u())
        game.apply(a)
    rival.finish(game.history,"training",1-seat,number)
    return dict(deal=d.deal_key,seat=seat,chips=game.payoffs()[seat],actions=game.canon_prefix(),sources=sources)


def collect(job):
    torch.set_num_threads(1)
    seed,n=JOBS[job]
    gpu=CudaEquity()
    bot=Candidate()
    print(job,"loading",flush=True)
    with (closing(Cfr() if job=="cfr" else Wiz()) as rival,
          patch.object(riverlab,"random_hand_equity",gpu.equity),
          patch.object(riverlab,"cannot_lose",gpu.cannot_lose)):
        it=training_deals(seed,n)
        for block in range(n//100):
            batch=[next(it) for _ in range(100)]
            path=ROOT/f"{job}-{block:03d}.jsonl"
            if path.exists():
                continue
            if (ROOT/"PAUSE").exists():
                return
            rival.reset()
            rows=[simulate(bot,rival,d,i%2,i+1) for i,d in enumerate(batch)]
            temp=path.with_suffix(".tmp")
            temp.write_text("".join(json.dumps(r)+"\n" for r in rows))
            temp.replace(path)
            print(job,len(batch)*(block+1),"/",n,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("job",choices=JOBS)
    args=parser.parse_args()
    (ROOT/args.job).mkdir(exist_ok=True)
    with lt.pc.writer_lock(ROOT/args.job):
        collect(args.job)

