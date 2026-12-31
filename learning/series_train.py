"""Three CPU or GPU refinement rounds. Save candidates outside the playing bot."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import torch

from learning.challenge import audit, ordered
from learning.strategy import network, unpack

FILES = ("strategy.pt", "challenger.pt", "refined.pt", "train.npz", "validation.npz")


def digest(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def load_model(path, device):
    model=network(54)
    state=torch.load(path,weights_only=True,map_location="cpu")
    model.load_state_dict(state["state"])
    return model.to(device).eval()


def benchmark(base, first, last):
    # Match the portable logit ensemble, including both pocket-pair orders.
    def forward(x):
        x=ordered(x)
        other=x.clone()
        pairs=x[:,17].bool()
        other[pairs,-10:]=torch.cat((x[pairs,-5:],x[pairs,-10:-5]),1)
        return (base(x)+base(other)+first(x)+last(x))*.25
    return forward


def load_arrays(folder, device="cpu"):
    with np.load(folder/"train.npz",allow_pickle=False) as tr, np.load(folder/"validation.npz",allow_pickle=False) as va:
        if set(tr["groups"]) & set(va["groups"]):
            raise ValueError("Training and validation boards overlap")
        arrays=[]
        for data in (tr,va):
            rows=data["rows"]
            if rows.shape!=(len(data["groups"]),63) or not len(rows) or not np.isfinite(rows).all():
                raise ValueError("Bad input shape or numbers")
            mask,probs=rows[:,54:57],rows[:,57:60]
            if (not np.isin(mask,[0,1]).all() or (probs<0).any() or (probs>mask).any()
                    or not np.allclose(probs.sum(1),1,atol=1e-5)):
                raise ValueError("Invalid probability label")
            arrays.append(torch.from_numpy(rows).to(device))
        return *arrays,va["groups"]


@torch.no_grad()
def difficult(model,train):
    errors=[]
    for block in train.split(8192):
        x,mask,target,gap=unpack(block)
        p=model(x).masked_fill(~mask,-torch.inf).softmax(1)
        errors.append((p-target).abs().sum(1)*.5 + ((p-target)*gap).sum(1).clamp_min(0))
    return torch.cat(errors).topk(max(1,len(train)//10)).indices


def train(folder,output):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.set_num_threads(1)
    torch.manual_seed(71437)
    if device == "cuda":
        torch.cuda.set_per_process_memory_fraction(min(.5,3_000_000_000/torch.cuda.get_device_properties(0).total_memory))
    before={name:digest(folder/name) for name in FILES}
    if before!=json.loads((folder/"hashes.json").read_text()):
        raise ValueError("Input mismatch")
    output.mkdir(parents=True,exist_ok=False)
    tr,va,groups=load_arrays(folder,device)
    tr[:,:54]=ordered(tr[:,:54])
    base,first,incumbent=[load_model(folder/name,device) for name in FILES[:3]]
    new=load_model(folder/"refined.pt",device)
    baseline=benchmark(base,first,incumbent)
    report=dict(gpu=torch.cuda.get_device_name(0) if device=="cuda" else "CPU",train_rows=len(tr),validation_rows=len(va),
                inputs=before,rounds=[],published=False)
    print(report["gpu"],len(tr),"training examples",len(va),"validation examples",flush=True)
    for step,rate in enumerate((.00055,.00028,.00012),1):
        hard=difficult(new,tr)
        ids=torch.cat((torch.arange(len(tr),device=device),hard))
        optimizer=torch.optim.AdamW(new.parameters(),lr=rate)
        new.train()
        for epoch in range(8):
            for indices in ids[torch.randperm(len(ids),device=device)].split(4096):
                x,mask,target,gap=unpack(tr[indices])
                lp=new(x).masked_fill(~mask,-1e9).log_softmax(1)
                loss=((lp.exp()*gap*1.2-target*lp).sum(1)).mean()
                optimizer.zero_grad(set_to_none=True)
                loss.backward()
                optimizer.step()
        new.eval()
        metric=audit(baseline,benchmark(base,first,new),va,groups)
        metric.update(round=step,extra_rows=len(hard))
        report["rounds"].append(metric)
        torch.save(dict(width=54,state=new.state_dict(),invariant=True,round=step),output/f"round-{step}.pt")
        (output/"report.json").write_text(json.dumps(report,indent=2,allow_nan=False))
        print("Round",step,"current",metric["before"],"candidate",metric["after"],"passes",metric["passes"],flush=True)
    if any(digest(folder/name)!=v for name,v in before.items()):
        raise RuntimeError("Input changed during training")
    print("Finished. No serving weights changed.",flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("inputs",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    train(args.inputs,args.output)
