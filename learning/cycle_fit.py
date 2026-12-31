"""Fit action values and a showdown classifier on independent simulated continuations."""
from collections import Counter,defaultdict
import copy
import torch
from torch.nn import functional as F
from engine.deal import make_deal
from eval.hunl_progress import settle
from learning.cycle_policy import Correction,bucket,flop_class
from learning.cycle_data import folder,get,NAMES,BATCHES


def dataset(i):
    rows=[]
    audit=defaultdict(Counter)
    seen=set()
    for r in range(1,i+1):
        for name in NAMES:
            for j in range(BATCHES):
                block=get(folder(r)/name/f"train{j:03d}.json")
                if len(block["rows"])!=100:
                    raise ValueError("Incomplete training data")
                for hand in block["rows"]:
                    k=hand["deal"]
                    seed,n=map(int,k.split(":"))
                    d=make_deal(seed,n)
                    split=bucket(flop_class("".join(d.flop)))
                    if (seed!=block["seed"] or split!=hand["split"] or k in seen
                            or settle(k,hand["seat"],hand["actions"])!=hand["chips"]):
                        raise ValueError(k)
                    seen.add(k)
                    for s in hand["samples"]:
                        base,call,agg=s["returns"]
                        scale=s["scale"]
                        def target(v):
                            return max(-2.,min(2.,(v-base)/scale)) if v is not None else 0.
                        group=name+"/"+s["group"]
                        y=[target(call),target(agg),hand["win"]]
                        rows.append((s["features"],y,[call is not None,agg is not None],group,split))
                        if split=="train":
                            # Estimate priority by group. Never weight a target by its own outcome.
                            lost=hand["chips"]<0
                            gap=max(v for v in s["returns"] if v is not None)-hand["chips"]
                            audit[group].update(n=1,loss_spots=int(lost),
                                better_alternative=int(lost and gap>0),
                                missed=min(1.,max(0.,gap/scale)) if lost else 0.)
    priority={g:1+min(1.,4*a["missed"]/a["n"])+.6*g.endswith("vs_raise")
              for g,a in audit.items()}
    def tensor(split):
        selected=[(x,y,m,priority[g] if split=="train" else 1.) for x,y,m,g,t in rows if t==split]
        return tuple(torch.tensor(v,dtype=torch.float32,device="cuda") for v in zip(*selected))
    return tensor("train"),tensor("dev"),dict(audit),priority


def objectives(pred,y,mask,w):
    err=(pred[:,:2]-y[:,:2]).square()
    action=(err*mask).sum(1)/mask.sum(1)
    bce=F.binary_cross_entropy_with_logits(pred[:,2],y[:,2],reduction="none")
    return ((action+.20*bce)*w).sum()/w.sum()


def load(i):
    net=Correction()
    net.load_state_dict(torch.load(folder(i)/"model.pt",map_location="cpu",weights_only=True))
    return net.eval()


def fit(i):
    train,dev,audit,priority=dataset(i)
    torch.manual_seed(49210+i)
    net=(load(i-1) if i>1 else Correction()).cuda().train()
    optim=torch.optim.AdamW(net.parameters(),lr=.003 if i==1 else .0015)
    best=float("inf")
    saved=None
    for epoch in range(36):
        for idx in torch.randperm(len(train[0]),device="cuda").split(256):
            x,y,mask,w=(t[idx] for t in train)
            loss=objectives(net(x),y,mask,w)
            optim.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(),1.)
            optim.step()
        with torch.no_grad():
            pred=net(dev[0])
            val=float(objectives(pred,*dev[1:]))
            if val<best:
                best=val
                saved=copy.deepcopy(net.state_dict())
                best_epoch=epoch+1
                brier=float((pred[:,2].sigmoid()-dev[1][:,2]).square().mean())
    if saved is None:
        raise ValueError("No finite fit")
    net.load_state_dict(saved)
    tmp=folder(i)/"model.tmp"
    torch.save(net.cpu().state_dict(),tmp)
    tmp.replace(folder(i)/"model.pt")
    return dict(examples=len(train[0]),dev=len(dev[0]),dev_loss=best,brier=brier,epoch=best_epoch,
                device=torch.cuda.get_device_name(),audit=audit,priority=priority)
