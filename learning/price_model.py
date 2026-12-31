"""Postflop equity calibration from new local simulation hands, never benchmark rows."""
from collections import Counter
import hashlib
import json
import math
import time
from pathlib import Path

import torch
from torch import nn
from torch.nn import functional as F

import riverlab
from engine.hand import Hand,V1G
from eval.cuda_equity import CudaEquity
from eval.hunl_progress import winner,settle
from learning.price_deals import JOBS,ROOT,training_deals
from oracle.clean_data import flop_class,split_for

VERSION = 1
FEATURES = ("random_log_odds","flop","turn","river","call_price","pressure","size60",
            "size60_history","prior_bets","facing_raise","large","position","interaction")
MODEL = ROOT/"price.pt"


def bucket(group):
    if split_for(group)!="train":
        raise ValueError("Unexpected partition")
    return "dev" if int(hashlib.sha256(("price01/"+group).encode()).hexdigest()[:8],16)%5==0 else "train"


def encode(s,equity):
    if not s.street or not s.bounds.call_add or not 0<=equity<=1:
        raise ValueError("Expected a priced postflop response")
    size=s.bounds.call_add/(s.pot-s.bounds.call_add)
    prior=[]
    for a in s.history[:-1]:
        if a.seat!=s.seat and a.street and ":" in a.token:
            prior.append(a.add/(a.pot_after-a.add))
    is60=abs(size-.6)<.002
    logit=math.log((equity+.003)/(1.003-equity))
    return [logit, s.street==1,s.street==2,s.street==3,
            s.bounds.call_add/(s.pot+s.bounds.call_add)*3,min(2,size),is60,
            any(abs(q-.6)<.002 for q in prior),min(3,len(prior))/2,
            s.bets[s.seat]>0,math.log(s.pot/500)/3,s.seat,is60*min(3,len(prior))/2]


class Calibrator(nn.Module):
    """Monotone in raw equity. The network estimates a correction to the log odds."""
    def __init__(self):
        super().__init__()
        self.adjust=nn.Sequential(nn.Linear(len(FEATURES)-1,16),nn.Tanh(),nn.Linear(16,2))
        nn.init.zeros_(self.adjust[-1].weight)
        nn.init.zeros_(self.adjust[-1].bias)

    def forward(self,x):
        shift,scale=self.adjust(x[...,1:]).unbind(-1)
        return shift+(1+.85*scale.tanh())*x[...,0]


def extract(job,block,gpu):
    seed,n=JOBS[job]
    path=ROOT/f"{job}-{block:03d}.jsonl"
    records=[json.loads(r) for r in path.read_text().splitlines()]
    if len(records)!=100:
        raise ValueError("Incomplete training block")
    out=[]
    for row in records:
        key,seat=row["deal"],row["seat"]
        if int(key.split(":")[0])!=seed:
            raise ValueError("Unexpected seed")
        from engine.deal import make_deal
        deal=make_deal(*map(int,key.split(":")))
        group=flop_class("".join(deal.flop))
        split=bucket(group)
        g=Hand(deal,20000,V1G)
        sources=iter(row["sources"])
        for token in row["actions"].split("/"):
            if g.actor==seat:
                s=g.snapshot(seat)
                source=next(sources)
                if s.street and s.bounds.call_add:
                    # Labels use the complete synthetic runout even after a fold.
                    # Only the current seat's visible state goes into the encoder.
                    equity=gpu.equity(*riverlab.equity_cards(s.hole_own,s.board))
                    x=encode(s,equity)
                    y=(1+winner(key)*(1-2*seat))/2
                    out.append(dict(group=group,split=split,opponent=job[:3],x=x,y=y,
                                    fallback=source=="Equity fallback",street=s.street,
                                    chips=row["chips"],sample=key))
            g.apply(token)
        if (not g.over or g.payoffs()[seat]!=row["chips"] or next(sources,None) is not None
                or settle(key,seat,row["actions"])!=row["chips"]):
            raise ValueError("Replay mismatch")
    return out,[r["deal"] for r in records]


def gather(gpu):
    pending={(j,i) for j,(_,count) in JOBS.items() for i in range(count//100)}
    rows=[]
    keys=set()
    until=time.monotonic()+1800
    while pending:
        if (ROOT/"PAUSE").exists() or time.monotonic()>until:
            raise RuntimeError("Incomplete collection")
        before=len(pending)
        for job,i in sorted(pending):
            if not (ROOT/f"{job}-{i:03d}.jsonl").exists():
                continue
            batch,ids=extract(job,i,gpu)
            if len(set(ids))!=100 or keys.intersection(ids):
                raise ValueError("Repeated hand")
            rows.extend(batch)
            keys.update(ids)
            pending.remove((job,i))
        if len(pending)==before:
            time.sleep(2)
        else:
            print(len(keys),"hands replayed",len(rows),"responses",len(pending),"blocks left",flush=True)
    expected={d.deal_key for seed,n in JOBS.values() for d in training_deals(seed,n)}
    if keys!=expected:
        raise ValueError("Unexpected deals")
    return rows


def train(rows):
    for r in rows:
        if r["split"]!=bucket(r["group"]):
            raise ValueError("Split mismatch")
    train=[r for r in rows if r["split"]=="train"]
    dev=[r for r in rows if r["split"]=="dev"]
    if not train or not dev or {r["group"] for r in train}&{r["group"] for r in dev}:
        raise ValueError("Training and development must have separate flop groups")
    def pack(data):
        return (torch.tensor([r["x"] for r in data],device="cuda",dtype=torch.float32),
                torch.tensor([r["y"] for r in data],device="cuda",dtype=torch.float32))
    x,y=pack(train)
    vx,vy=pack(dev)
    torch.manual_seed(9071)
    model=Calibrator().cuda()
    opt=torch.optim.AdamW(model.parameters(),lr=.02,weight_decay=.04)
    counts=Counter(r["opponent"] for r in train)
    weights=torch.tensor([len(train)/(2*counts[r["opponent"]]) for r in train],device="cuda")
    for epoch in range(100):
        z=model(x)
        loss=F.binary_cross_entropy_with_logits(z,y,weight=weights)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()
    model.eval()
    scores={}
    with torch.no_grad():
        p=model(vx).sigmoid()
        original=(vx[:,0].sigmoid()*1.006-.003).clamp(0,1)
        if not torch.isfinite(p).all():
            raise ValueError("Invalid output")
        for name in ("wiz","cfr"):
            for subset in ("all","fallback","river_fallback"):
                mask=torch.tensor([r["opponent"]==name and (subset=="all" or
                      (r["fallback"] and (subset=="fallback" or r["street"]==3))) for r in dev],device="cuda")
                if not mask.any():
                    raise ValueError("Empty development subset")
                def score(a):
                    return dict(brier=float(((a[mask]-vy[mask])**2).mean()),prediction=float(a[mask].mean()))
                scores[name+"_"+subset]=dict(rows=int(mask.sum()),actual=float(vy[mask].mean()),
                                             original=score(original),candidate=score(p))
    return model,dict(train_rows=len(train),dev_rows=len(dev),
           train_groups=len({r["group"] for r in train}),dev_groups=len({r["group"] for r in dev}),
           scores=scores,epochs=epoch+1,training_loss=float(loss.detach()),device=torch.cuda.get_device_name(),
           training_deals=sum(n for _,n in JOBS.values()),promoted=False,features=FEATURES)


def main():
    torch.set_num_threads(1)
    if MODEL.exists():
        raise FileExistsError(MODEL)
    gpu=CudaEquity()
    rows=gather(gpu)
    model,report=train(rows)
    for k,v in report["scores"].items():
        print(k,v)
    (ROOT/"fit.json").write_text(json.dumps(report,indent=2,allow_nan=False))
    tmp=MODEL.with_suffix(".tmp")
    torch.save(dict(state=model.cpu().state_dict(),features=FEATURES,version=VERSION),tmp)
    tmp.replace(MODEL)
    print("Saved offline candidate",MODEL,flush=True)


if __name__=="__main__":
    main()
