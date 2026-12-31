"""Score both deployed models on identical fresh validation samples without opening final tests."""
from collections import defaultdict
import json
import random
from pathlib import Path
import numpy as np
import torch
from learning import strategy
from learning.language import Policy, batches
from learning.corpus import prompt, MODELS
from oracle.clean_data import flop_class, split_for


def sample():
    root = MODELS.parent/"clean"
    rng = random.Random(17931)
    for r in map(json.loads,(root/"validation/manifest.jsonl").read_text().splitlines()):
        key = flop_class(r["run"]["board"])
        if key != r["flop_class"] or split_for(key)!="validation" or Path(r["file"]).parts[0]!="validation":
            raise ValueError("untrusted validation file")
        bins=defaultdict(list)
        for n in strategy.sample_file(root/r["file"],rng):
            bins[n["street"]].append(n)
        for nodes in bins.values():
            for n in rng.sample(nodes, min(9,len(nodes))):
                hands = rng.sample(n["hands"], min(4,len(n["hands"])))
                for h in hands:
                    yield key,r["run"]["pot"],dict(n,hands=[h])


def summary(rows):
    return {k:float(np.mean([r[k] for r in rows])) for k in
            ("uniform","check_call","teacher","original","symmetry","qwen","original_tv","symmetry_tv","qwen_tv")}


def paired(rows,a,b):
    # Each class, including both pot types and all runouts, is one independent sampling unit.
    classes = sorted({r["class"] for r in rows})
    changes = np.array([np.mean([r[a]-r[b] for r in rows if r["class"]==g]) for g in classes])
    rng = np.random.default_rng(192)
    lo,hi = np.quantile(rng.choice(changes,(10000,len(classes))).mean(1),[.025,.975])
    return dict(delta=changes.mean(),low=lo,high=hi,better_classes=int((changes<0).sum()),classes=len(classes))


@torch.inference_mode()
def run():
    torch.set_num_threads(2)
    items = list(sample())
    x = strategy.examples((p,n) for _,p,n in items)
    features,mask,target,gap = strategy.unpack(torch.from_numpy(x))
    def dist(f):
        return strategy._load()(f).masked_fill(~mask,-torch.inf).softmax(1)
    orig = dist(features)
    swapped = features.clone()
    swapped[:,-10:] = torch.cat((features[:,-5:],features[:,-10:-5]),1)
    equivalent = torch.where(features[:,17:18].bool(),dist(swapped),orig)
    sym = (orig+equivalent)*.5
    lm = Policy()
    qs = []
    for _,p,n in items:
        h = n["hands"][0]
        q = prompt(h["combo"],n["board"],n["player"],n["pot"],[a["label"] for a in n["actions"]],p==1750)
        qs.append((q,h["strategy"],h["evs"]))
    qwen = torch.cat([lm.forward(batch)[0].softmax(-1).cpu() for batch in batches(lm.encode(qs))])
    dists = dict(teacher=target,original=orig,symmetry=sym,qwen=qwen,uniform=mask.float()/mask.sum(1,keepdim=True))
    rows = []
    for i,(key,p,n) in enumerate(items):
        row = {"class":key,"street":n["street"],"pot":p,"pair":bool(features[i,17]),
               "check_call":float(gap[i,int(features[i,7])])}
        for name,d in dists.items():
            row[name] = float(d[i] @ gap[i])
            row[name+"_tv"] = float((d[i]-target[i]).abs().sum()*.5)
        rows.append(row)
    out = dict(n=len(rows),groups=len(set(r["class"] for r in rows)),mean=summary(rows),
               streets={s:summary([r for r in rows if r["street"]==i]) for i,s in enumerate(("flop","turn","river"))},
               pots={p:summary([r for r in rows if r["pot"]==p]) for p in (500,1750)},
               pairs=summary([r for r in rows if r["pair"]]),
               suit_max_change=(orig-equivalent).abs().max().item(),
               paired={name:paired(rows,name,"original") for name in ("symmetry","qwen","check_call","uniform")})
    out["paired"]["tv_symmetry"]=paired(rows,"symmetry_tv","original_tv")
    (MODELS/"paired.json").write_text(json.dumps(out,indent=2))
    print(out["n"],out["mean"],out["paired"],out["suit_max_change"])


if __name__ == "__main__":
    run()
