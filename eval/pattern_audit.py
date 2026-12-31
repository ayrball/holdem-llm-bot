"""Independent checks on the history inputs, branch targets and learned history effect."""
from collections import Counter
import torch
from engine.deal import make_deal
from eval.pattern_match import ROOT,cm,read,NAMES
from eval.hunl_progress import winner,settle
from learning.pattern_train import ROUNDS,batches,pat,cp


def inspect():
    torch.set_num_threads(1)
    chosen=read(ROOT/"selected.json")
    net=pat.restore(None,chosen["round"]).model
    counts=Counter()
    profiles={name:pat.Profile() for name in NAMES}
    seeds=set()
    dev=[]
    for name,fresh,b in batches(ROUNDS):
        if b["seed"] in seeds or 2814000000<=b["seed"]<2814000500:
            raise ValueError("Mixed data partitions")
        seeds.add(b["seed"])
        streams={t:pat.Profile() for t in ("train","dev")}
        for h in b["rows"]:
            key=h["deal"]
            seat=h["seat"]
            d=make_deal(*map(int,key.split(":")))
            tag=cp.bucket(cm.flop_class("".join(d.flop)))
            p=streams[tag]
            if tag!=h["split"] or (fresh and h["profile"]!=p.vector()):
                raise ValueError("History mismatch")
            if settle(key,seat,h["actions"])!=h["chips"]:
                raise ValueError("Hand ledger")
            counts[tag+"_hands"]+=1
            if fresh:
                counts["fresh"]+=1
            if h["samples"] and h["win"]!=(1+winner(key)*(1-2*seat))/2:
                raise ValueError("Showdown mismatch")
            for s in h["samples"]:
                counts[tag+"_samples"]+=1
                if tag=="dev":
                    dev.append((s["features"],p.vector(),h["win"],s["returns"],s["scale"]))
                line=s["prefix"]+"/"
                if not h["actions"].startswith(line+s["taken"]):
                    raise ValueError("Missing decision")
                for act,value in zip(s["options"],s["returns"],strict=True):
                    if (act is None)!=(value is None):
                        raise ValueError("Bad action mask")
                    if not act:
                        continue
                    if act==s["taken"] and value!=h["chips"]:
                        raise ValueError("Factual payoff")
                    if act=="fold" or (s["features"][3] and act=="call"):
                        if settle(key,seat,line+act)!=value:
                            raise ValueError("Wrong payoff")
                        counts["closing_options"]+=1
                    if fresh and act!=s["taken"]:
                        counts["fresh_alternatives"]+=1
            p.update(h["actions"],1-seat)
            if tag=="train":
                profiles[name].update(h["actions"],1-seat)
    rates={name:{k:dict(opportunities=p.ops[k],events=p.hits[k],
               frequency=p.hits[k]/p.ops[k] if p.ops[k] else None) for k in pat.PRIORS} for name,p in profiles.items()}
    x=torch.tensor([v[0] for v in dev],dtype=torch.float32)
    profile=torch.tensor([v[1] for v in dev],dtype=torch.float32)
    wins=torch.tensor([v[2] for v in dev],dtype=torch.float32)
    target=[]
    mask=[]
    for _,_,_,(base,call,agg),unit in dev:
        mask.append([call is not None,agg is not None])
        target.append([min(2,max(-2,(z-base)/unit)) if z is not None else 0. for z in (call,agg)])
    mask=torch.tensor(mask)
    target=torch.tensor(target,dtype=torch.float32)
    with torch.no_grad():
        metrics={}
        for name,hist in (("observed",profile),("neutral",torch.zeros_like(profile))):
            q=net(torch.cat((x,hist),dim=1))
            brier=float((q[:,2].sigmoid()-wins).square().mean())
            v=float((((q[:,:2]-target).square()*mask).sum(1)/mask.sum(1)).mean())
            loss=v+.2*float(torch.nn.functional.binary_cross_entropy_with_logits(q[:,2],wins))
            if abs(loss-chosen["development"][chosen["round"]]["error" if name=="observed" else "no_history"])>.00001:
                raise ValueError("Prediction score mismatch")
            metrics[name]=dict(error=loss,brier=brier,return_error=v)
        # Hold every decision fixed, swap only public histories, and compare movement.
        a,b=[net(torch.cat((x,torch.tensor(p.vector()).expand(len(dev),-1)),1)) for p in profiles.values()]
        av=float((a[:,2].sigmoid()-b[:,2].sigmoid()).abs().mean())
    return dict(counts=counts,rates=rates,development=metrics,mean_abs_equity_shift=av)


if __name__=="__main__":
    result=inspect()
    cm.publish(ROOT/"audit.json",result)
    print(result["counts"],result["development"],result["mean_abs_equity_shift"])
