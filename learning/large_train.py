"""Risk-weighted refits on original training histories and fresh on-policy simulations."""
from contextlib import closing
from collections import Counter,defaultdict
from unittest.mock import patch
import copy
import hashlib
from pathlib import Path
import time

import torch
from learning import large_pot as lp,pattern_train as pt
from eval.deep_match import ROOT,read,cm,baseline,signature

BATCH={"cfr":12,"wiz":4}
ROUNDS=3


def check_pause():
    if (ROOT/"PAUSE").exists():
        raise SystemExit("Paused")


def generate(r,name,model,rival):
    dest=ROOT/f"round{r}"/name
    dest.mkdir(exist_ok=True,parents=True)
    for j in range(BATCH[name]):
        check_pause()
        path=dest/f"batch{j:02d}.json"
        seed=2920000000+1000*r+100*int(name=="wiz")+j
        if path.exists():
            continue
        split="dev" if j%4==3 else "train"
        ds=(d for d in pt.cp.training_deals(seed,3000)
            if pt.cp.bucket(cm.flop_class("".join(d.flop)))==split)
        model.reset()
        model.start(split)
        rival.reset()
        rows=[pt.generate(next(ds),i%2,model,rival,i+1,split) for i in range(100)]
        cm.publish(path,dict(seed=seed,rows=rows))
        print(time.ctime(),r,name,j+1,"/",BATCH[name],flush=True)


def history(r):
    for name,fresh,batch in pt.batches(3):
        yield name,fresh,batch
    for i in (1,2):
        for name in BATCH:
            for j in range(8):
                yield name,True,read(pt.ROOT/"successors"/f"s{i}"/f"{name}{j}.json")
    for i in range(1,r+1):
        for name in BATCH:
            for j in range(BATCH[name]):
                yield name,True,read(ROOT/f"round{i}"/name/f"batch{j:02d}.json")


def dataset(r):
    examples=defaultdict(list)
    groups=defaultdict(Counter)
    seen=set()
    for name,fresh,b in history(r):
        profiles=defaultdict(lp.pat.Profile)
        if len(b["rows"])!=100:
            raise ValueError("Truncated batch")
        for h in b["rows"]:
            key=h["deal"]
            seed,n=map(int,key.split(":"))
            d=pt.make_deal(seed,n)
            tag=pt.cp.bucket(cm.flop_class("".join(d.flop)))
            profile=profiles[tag]
            if (tag!=h["split"] or seed!=b["seed"] or key in seen or
                pt.settle(key,h["seat"],h["actions"])!=h["chips"] or
                fresh and profile.vector()!=h["profile"]):
                raise ValueError("Invalid input "+key)
            seen.add(key)
            for s in h["samples"]:
                pot=s["scale"]
                if pot<lp.MIN_POT:
                    continue
                x=lp.encode(s["features"],profile.vector(),s["prefix"],h["seat"],pot)
                base,call,agg=s["returns"]
                def value(z):
                    return max(-2.,min(2.,(z-base)/pot)) if z is not None else 0.
                y=[value(call),value(agg),h["win"]]
                mask=[call is not None,agg is not None]
                group=name+"/"+s["group"]
                if tag=="train":
                    loss=h["chips"]<0
                    gap=max(v for v in s["returns"] if v is not None)-h["chips"]
                    groups[group].update(n=1,lost=int(loss),missed=int(loss and gap>0))
                examples[tag].append((x,y,mask,group,pot))
            profile.update(h["actions"],1-h["seat"])
    def prepare(tag):
        rows=[]
        for x,y,mask,g,pot in examples[tag]:
            weight=min(3.,(pot/1000)**.5)
            if tag=="train":
                weight*=1+groups[g]["missed"]/groups[g]["n"]
                if g.startswith("cfr/"):
                    weight*=1.4
            rows.append((x,y,mask,weight))
        return [torch.tensor(t,device="cuda",dtype=torch.float32) for t in zip(*rows)]
    return prepare("train"),prepare("dev"),dict(groups),len(seen)


def fit(r,base):
    train,dev,groups,total=dataset(r)
    net=lp.Net()
    torch.manual_seed(14201+r)
    if r:
        net=lp.restore(base,r-1).net
    else:
        net=lp.Net()
        src=base.model.shared[0]
        with torch.no_grad():
            net.layers[0].weight[:,:src.in_features]=src.weight
            net.layers[0].bias.copy_(src.bias)
            net.layers[2].load_state_dict(base.model.shared[2].state_dict())
            net.layers[4].load_state_dict(base.model.shared[4].state_dict())
    net=net.cuda().train()
    opt=torch.optim.AdamW(net.parameters(),lr=.00075 if not r else .00035)
    best=float("inf")
    for epoch in range(14 if not r else 8):
        for idx in torch.randperm(len(train[0]),device="cuda").split(256):
            x,y,m,w=(t[idx] for t in train)
            opt.zero_grad(set_to_none=True)
            loss=pt.objectives(net(x),y,m,w)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(),1.)
            opt.step()
        with torch.no_grad():
            val=float(pt.objectives(net(dev[0]),*dev[1:]))
            if val<best:
                saved=copy.deepcopy(net.state_dict())
                best=val
                step=epoch+1
    net.load_state_dict(saved)
    p=ROOT/f"model{r}.pt"
    torch.save(net.cpu().state_dict(),p.with_suffix(".tmp"))
    p.with_suffix(".tmp").replace(p)
    cm.publish(ROOT/f"fit{r}.json",dict(round=r,hands=total,train=len(train[0]),dev=len(dev[0]),
               groups=groups,epoch=step,loss=best,device=torch.cuda.get_device_name()))
    print(time.ctime(),"fit",r,len(train[0]),best,flush=True)
    return dev


def run():
    torch.set_num_threads(1)
    config={k:signature(k,"adaptive") for k in BATCH}
    for p in (__file__,lp.__file__,pt.__file__):
        config[Path(p).name]=hashlib.sha256(Path(p).read_bytes()).hexdigest()
    manifest=ROOT/"training_inputs.json"
    if manifest.exists() and config!=read(manifest):
        raise RuntimeError("Inputs changed")
    cm.publish(manifest,config)
    if (ROOT/"choice.json").exists():
        return
    check_pause()
    bot=baseline()
    print(time.ctime(),"Loading training deals",flush=True)
    if not (ROOT/"fit0.json").exists():
        fit(0,bot)
    gpu=cm.CudaEquity()
    with (closing(cm.opponent("cfr")) as cfr,closing(cm.opponent("wiz")) as wiz,
          patch.object(cm.riverlab,"random_hand_equity",gpu.equity),
          patch.object(cm.riverlab,"cannot_lose",gpu.cannot_lose)):
        for r in range(1,ROUNDS+1):
            if (ROOT/f"fit{r}.json").exists():
                continue
            model=lp.restore(bot,r-1)
            for name,rival in zip(BATCH,(cfr,wiz)):
                generate(r,name,model,rival)
            check_pause()
            fit(r,bot)
    _,dev,_,_=dataset(ROUNDS)
    scores=[]
    with torch.no_grad():
        for i in range(ROUNDS+1):
            preds=lp.restore(bot,i).net.cuda()(dev[0])
            scores.append(float(pt.objectives(preds,*dev[1:])))
    result=dict(round=scores.index(min(scores)),scores=scores,dev=len(dev[0]))
    cm.publish(ROOT/"choice.json",result)
    print(time.ctime(),result,flush=True)


if __name__=="__main__":
    with cm.lt.pc.writer_lock(ROOT):
        run()
