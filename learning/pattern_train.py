"""Train action values and showdown equity using completed public histories only."""
import copy
from collections import Counter,defaultdict
from contextlib import closing
import hashlib
from pathlib import Path
import time
from unittest.mock import patch

import torch
from eval.pattern_match import ROOT, NAMES,prior,read
from eval import cycle_match as cm
from eval.hunl_progress import winner,settle
from learning.cycle_fit import objectives
from learning import cycle_policy as cp,patterns as pat
from engine.deal import make_deal

ROUNDS=3
BLOCKS=10
START=2810000000


def status(message):
    print(time.ctime(),message,flush=True)
    cm.publish(ROOT/"training.json",dict(message=message))


def pause():
    if (ROOT/"PAUSE").exists():
        raise SystemExit("Paused")


def generate(d,seat,bot,rival,num,split):
    spots=[]

    def run(prefix=None,alt=None):
        game=cp.Hand(d,20000,cp.V1G,action_key="patterns01/"+d.deal_key)
        if prefix is not None:
            for h in prefix:
                game.apply(h.token)
            game.apply(alt)
        while not game.over:
            s=game.snapshot(game.actor)
            if s.seat==seat:
                p,_=bot.decide(s,"calibrated")
                t=cm.riverlab.pick(p,game.rng_u())
                if t not in s.legal:
                    raise ValueError(t)
                if prefix is None and s.street:
                    spots.append((s,t))
            else:
                t,_=rival.act(s,split,num,game.rng_u())
            game.apply(t)
        chips=game.payoffs()[seat]
        if sum(game.payoffs()) or settle(d.deal_key,seat,game.canon_prefix())!=chips:
            raise ValueError("Error settling rollout")
        return game,chips

    g,v=run()
    samples=[]
    for s,t in spots:
        opts=cp.choices(s)
        if not any(opts[1:]):
            continue
        returns=[None if a is None else v if a==t else run(s.history,a)[1] for a in opts]
        samples.append(dict(features=pat.inputs(s,opts),group=cp.category(s) or "early_free",
                            scale=s.pot+s.bounds.call_add,taken=t,options=opts,returns=returns,
                            prefix="/".join(h.token for h in s.history)))
    line=g.canon_prefix()
    record=dict(deal=d.deal_key,seat=seat,actions=line,split=split,chips=v,
                win=(1+winner(d.deal_key)*(1-2*seat))/2 if samples else None,
                profile=bot.profile.vector(),samples=samples)
    rival.finish(g.history,split,1-seat,num)
    bot.observe(line,1-seat)
    return record


def gather(i,name,bot,rival):
    dest=ROOT/f"r{i}"/name
    dest.mkdir(exist_ok=True,parents=True)
    for j in range(BLOCKS):
        pause()
        path=dest/f"train{j:02d}.json"
        seed=START+i*1000+100*NAMES.index(name)+j
        if path.exists():
            continue
        split="dev" if j%5==4 else "train"
        ds=(d for d in cp.training_deals(seed,3000) if cp.bucket(cm.flop_class("".join(d.flop)))==split)
        bot.reset()
        bot.start(split)
        rival.reset()
        rows=[generate(next(ds),b%2,bot,rival,b+1,split) for b in range(100)]
        cm.publish(path,dict(seed=seed,rows=rows))
        print(time.ctime(),i,name,j+1,"/10",flush=True)


def batches(i):
    for r in range(1,5):
        for name in NAMES:
            for j in range(25):
                yield name,False,read(cm.ROOT/f"round{r:02d}"/name/f"train{j:03d}.json")
    for r in range(1,i+1):
        for name in NAMES:
            for j in range(BLOCKS):
                yield name,True,read(ROOT/f"r{r}"/name/f"train{j:02d}.json")


def dataset(i):
    examples=defaultdict(list)
    audit=defaultdict(Counter)
    seen=set()
    losses=0
    for name,fresh,b in batches(i):
        profiles=defaultdict(pat.Profile)
        if len(b["rows"])!=100:
            raise ValueError("Truncated training batch")
        for h in b["rows"]:
            key=h["deal"]
            seed,n=map(int,key.split(":"))
            d=make_deal(seed,n)
            split=cp.bucket(cm.flop_class("".join(d.flop)))
            if (seed!=b["seed"] or split!=h["split"] or key in seen or
                settle(key,h["seat"],h["actions"])!=h["chips"]):
                raise ValueError(key)
            seen.add(key)
            p=profiles[split]
            vec=p.vector()
            if fresh and vec!=h["profile"]:
                raise ValueError("Lookahead")
            lost=h["chips"]<0
            losses+=int(lost and split=="train")
            for sample in h["samples"]:
                base,call,agg=sample["returns"]
                group=sample["group"]
                unit=sample["scale"]
                def relative(v):
                    return min(2.,max(-2.,(v-base)/unit)) if v is not None else 0.
                y=[relative(call),relative(agg),h["win"]]
                mask=[call is not None,agg is not None]
                examples[split].append((sample["features"]+vec,y,mask,group))
                if split=="train":
                    gap=max(v for v in sample["returns"] if v is not None)-h["chips"]
                    audit[group].update(n=1,losses=int(lost),better_replay=int(lost and gap>0),
                                         missed=min(1.,max(0.,gap/unit)) if lost else 0.)
            p.update(h["actions"],1-h["seat"])
    weights={g:1+min(.8,2*c["missed"]/c["n"])+.5*(g=="vs_raise") for g,c in audit.items()}
    def tensor(split):
        rows=[(x,y,m,weights[g] if split=="train" else 1.) for x,y,m,g in examples[split]]
        return [torch.tensor(t,dtype=torch.float32,device="cuda") for t in zip(*rows)]
    return tensor("train"),tensor("dev"),dict(audit),len(seen),losses


def fit(i,base):
    train,dev,audit,total,losses=dataset(i)
    torch.manual_seed(126180+i)
    net=(pat.restore(base,i-1).model if i else pat.Estimator()).cuda().train()
    opt=torch.optim.AdamW(net.parameters(),lr=.003 if not i else .0012)
    best=float("inf")
    saved=None
    for epoch in range(24 if not i else 12):
        for ids in torch.randperm(len(train[0]),device="cuda").split(512):
            x,y,m,w=(v[ids] for v in train)
            opt.zero_grad(set_to_none=True)
            loss=objectives(net(x),y,m,w)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(),1.)
            opt.step()
        with torch.no_grad():
            err=float(objectives(net(dev[0]),*dev[1:]))
            if err<best:
                best=err
                saved=copy.deepcopy(net.state_dict())
                best_epoch=epoch+1
    if saved is None:
        raise ValueError("No finite epoch")
    net.load_state_dict(saved)
    path=ROOT/f"r{i}"
    path.mkdir(exist_ok=True)
    tmp=path/"model.tmp"
    torch.save(net.cpu().state_dict(),tmp)
    tmp.replace(path/"model.pt")
    cm.publish(path/"fit.json",dict(round=i,epoch=best_epoch,train=len(train[0]),dev=len(dev[0]),
               hands=total,train_lost_hands=losses,groups=audit,dev_error=best,device=torch.cuda.get_device_name()))


def select(base):
    # Compare all models on exactly the same development hands. Include new free-bet
    # opportunities without letting their addition change the denominator by round.
    _,dev,_,_,_=dataset(ROUNDS)
    masked=dev[0].clone()
    masked[:,cp.WIDTH:]=0
    scores=[]
    with torch.no_grad():
        for i in range(ROUNDS+1):
            model=pat.restore(base,i).model.cuda()
            pred=model(dev[0])
            scores.append(dict(round=i,error=float(objectives(pred,*dev[1:])),
                no_history=float(objectives(model(masked),*dev[1:])),
                brier=float((pred[:,2].sigmoid()-dev[1][:,2]).square().mean())))
    chosen=min(scores,key=lambda d:d["error"])
    return dict(round=chosen["round"],development=scores,dev=len(dev[0]))


def main():
    torch.set_num_threads(1)
    manifest=ROOT/"fit_manifest.json"
    hashes={str(p):hashlib.sha256(Path(p).read_bytes()).hexdigest()
            for p in (__file__,pat.__file__,cp.__file__)}
    hashes.update({name:cm.fingerprint(name) for name in NAMES})
    if manifest.exists() and read(manifest)!=hashes:
        raise ValueError("Training source or inputs changed")
    cm.publish(manifest,hashes)
    base=prior()
    pause()
    if not (ROOT/"r0/fit.json").exists():
        status("Fitting initial network from 20,000 prior training hands")
        fit(0,base)
    gpu=cm.CudaEquity()
    status("Loading local opponents for three recursive rounds")
    with (closing(cm.opponent("cfr")) as cfr, closing(cm.opponent("wiz")) as wiz,
          patch.object(cm.riverlab,"random_hand_equity",gpu.equity),
          patch.object(cm.riverlab,"cannot_lose",gpu.cannot_lose)):
        for i in range(1,ROUNDS+1):
            if (ROOT/f"r{i}/fit.json").exists():
                continue
            bot=pat.restore(base,i-1)
            for name,rival in zip(NAMES,(cfr,wiz)):
                status(f"Round {i} generates fresh hands and replay branches against {name}")
                gather(i,name,bot,rival)
            pause()
            status(f"Fitting round {i} on the GPU")
            fit(i,base)
    if not (ROOT/"selected.json").exists():
        choice=select(base)
        cm.publish(ROOT/"selected.json",choice)
        status(f"Selected adaptive round {choice['round']} for paired evaluation")


if __name__=="__main__":
    with cm.lt.pc.writer_lock(ROOT):
        main()
