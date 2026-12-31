"""Further candidate fits on fresh training replays. Never change the matched model."""
import copy
from contextlib import closing
from unittest.mock import patch
import torch
from learning import pattern_train as pt
from learning.pattern_refine import projection
from eval.pattern_match import ROOT,cm,read,NAMES

OUT=ROOT/"successors"


def fresh(i,parent,bot,rivals):
    examples={"dev":[],"train":[]}
    for pos,(name,rival) in enumerate(zip(NAMES,rivals)):
        for j in range(8):
            pt.pause()
            split="train" if j<5 else "dev"
            seed=2820000000+1000*i+100*pos+j
            path=OUT/f"s{i}"/f"{name}{j}.json"
            if not path.exists():
                ds=(d for d in pt.cp.training_deals(seed,3000)
                    if pt.cp.bucket(cm.flop_class("".join(d.flop)))==split)
                bot.reset()
                bot.start(split)
                rival.reset()
                rows=[pt.generate(next(ds),b%2,bot,rival,b+1,split) for b in range(100)]
                cm.publish(path,dict(parent=parent,seed=seed,rows=rows))
            block=read(path)
            if block["parent"]!=parent or block["seed"]!=seed or len(block["rows"])!=100:
                raise ValueError("Lineage changed")
            p=pt.pat.Profile()
            for h in block["rows"]:
                d=pt.make_deal(*map(int,h["deal"].split(":")))
                if (pt.cp.bucket(cm.flop_class("".join(d.flop)))!=split or h["profile"]!=p.vector()
                        or h["split"]!=split or not h["deal"].startswith(str(seed)+":")
                        or pt.settle(h["deal"],h["seat"],h["actions"])!=h["chips"]):
                    raise ValueError("Bad training hand")
                for s in h["samples"]:
                    base,call,agg=s["returns"]
                    def value(z):
                        return 0. if z is None else max(-2.,min(2.,(z-base)/s["scale"]))
                    examples[split].append((s["features"]+p.vector(),[value(call),value(agg),h["win"]],
                        [call is not None,agg is not None],s["group"],h["chips"]<0,
                        max(t for t in s["returns"] if t is not None)>h["chips"]))
                p.update(h["actions"],1-h["seat"])
            print(i,name,j+1,flush=True)
    groups={}
    for _,_,_,k,lost,gain in examples["train"]:
        groups.setdefault(k,[0,0])
        groups[k][0]+=1
        groups[k][1]+=int(lost and gain)
    def data(key):
        rows=[(x,y,mask,1+groups[k][1]/groups[k][0] if key=="train" else 1.)
              for x,y,mask,k,_,_ in examples[key]]
        return [torch.tensor(v,device="cuda",dtype=torch.float32) for v in zip(*rows)]
    return data("train"),data("dev"),groups


@torch.no_grad()
def measure(net,dev):
    x=dev[0]
    masked=x.clone()
    masked[:,pt.cp.WIDTH:]=0
    y=net(x)
    return dict(error=float(pt.objectives(y,*dev[1:])),
        neutral=float(pt.objectives(net(masked),*dev[1:])),
        brier=float((y[:,2].sigmoid()-dev[1][:,2]).square().mean()))


def accept(old,new):
    return (new["error"]<old["error"] and new["error"]<new["neutral"]
            and new["brier"]<=old["brier"])


def run():
    torch.set_num_threads(1)
    base=pt.prior()
    fixed=read(ROOT/"selected.json")["round"]
    if fixed!=4:
        raise ValueError("Expected the frozen projected model")
    train,_,_,_,_=pt.dataset(3)
    proj=projection(train[0])
    gpu=cm.CudaEquity()
    parent=stale=0
    history=[]
    with (closing(cm.opponent("cfr")) as cfr,closing(cm.opponent("wiz")) as wiz,
          patch.object(cm.riverlab,"random_hand_equity",gpu.equity),
          patch.object(cm.riverlab,"cannot_lose",gpu.cannot_lose)):
        for i in range(1,4):
            pt.pause()
            dest=OUT/f"s{i}"
            dest.mkdir(exist_ok=True)
            bot=pt.pat.restore(base,fixed)
            if parent:
                bot.model.load_state_dict(torch.load(OUT/f"s{parent}"/"model.pt",weights_only=True,map_location="cpu"))
            extra,dev,groups=fresh(i,parent,bot,(cfr,wiz))
            train=[torch.cat((a,b),0) for a,b in zip(train,extra)]
            result=dest/"result.json"
            if not result.exists():
                torch.manual_seed(28177+i)
                model=bot.model.cuda().train()
                before=measure(model,dev)
                opt=torch.optim.AdamW(model.parameters(),lr=.00035)
                w=model.shared[0].weight
                for _ in range(5):
                    for idx in torch.randperm(len(train[0]),device="cuda").split(512):
                        x,y,m,b=(t[idx] for t in train)
                        x[:,pt.cp.WIDTH:]*=torch.rand((len(x),1),device="cuda")>.2
                        opt.zero_grad(set_to_none=True)
                        loss=pt.objectives(model(x),y,m,b)
                        loss.backward()
                        torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
                        opt.step()
                        with torch.no_grad():
                            w[:,pt.cp.WIDTH:]=w[:,pt.cp.WIDTH:]@proj
                after=measure(model.eval(),dev)
                torch.save(model.cpu().state_dict(),dest/"model.pt")
                cm.publish(result,dict(round=i,parent=parent,train=len(train[0]),fresh_dev=len(dev[0]),
                    groups=groups,before=before,after=after,accepted=accept(before,after)))
            entry=read(result)
            history.append(entry)
            if entry["accepted"]:
                parent=i
                stale=0
            else:
                stale+=1
            done=stale>=2 or i==3
            cm.publish(OUT/"summary.json",dict(history=history,leader=parent,done=done))
            print("Round",i,"candidate",parent,flush=True)
            if done:
                break


if __name__=="__main__":
    OUT.mkdir(exist_ok=True)
    with cm.lt.pc.writer_lock(OUT):
        run()
