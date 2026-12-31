"""Portable policy. Each member has three SiLU layers and a linear score output."""
import gzip
import json
import math
import hashlib
from functools import lru_cache
from pathlib import Path

WEIGHTS = Path(__file__).resolve().parents[1]/"data/models/portable.json.gz"
FILES = ["strategy.pt","challenger.pt","refined.pt"]
SHAPE = (54, 128, 128, 64, 3)  # The layers of learning.strategy.network


def digests():
    return {name:hashlib.sha256(WEIGHTS.with_name(name).read_bytes()).hexdigest() for name in FILES}


def export():
    import torch
    report = json.loads(WEIGHTS.with_name("ensemble.json").read_text())
    if not report["passes"] or report["weights"]!=digests():
        raise ValueError("Run eval.ensemble and pass both checks before replacing the portable policy")
    members = []
    for name in FILES:
        state = torch.load(WEIGHTS.with_name(name),map_location="cpu",weights_only=True)["state"]
        members.append([(state[f"{i}.weight"].tolist(),state[f"{i}.bias"].tolist()) for i in (0,2,4,6)])
    temp = WEIGHTS.with_suffix(".tmp")
    with gzip.open(temp,"wt") as file:
        json.dump(dict(weights=report["weights"], members=members),file,allow_nan=False)
    temp.replace(WEIGHTS)
    layers.cache_clear()


@lru_cache(maxsize=1)
def layers():
    with gzip.open(WEIGHTS,"rt") as file:
        members = json.load(file)["members"]
    # A file can be readable and still have the wrong networks in it.
    if len(members)!=len(FILES):
        raise ValueError("Unexpected number of networks")
    for member in members:
        for (weights,biases),wide,out in zip(member,SHAPE[:-1],SHAPE[1:],strict=True):
            if len(weights)!=out or len(biases)!=out or any(len(row)!=wide for row in weights):
                raise ValueError("Unexpected network shape")
    return members


def scores(x, layers):
    for i,(weights,biases) in enumerate(layers):
        x = [math.sumprod(row,x) + bias for row,bias in zip(weights,biases,strict=True)]
        if i<3:
            x = [v/(1+math.exp(-v)) for v in x]
    return x


def probabilities(x, n):
    from learning.strategy import canonical_pair
    x = canonical_pair(x)
    base,first,second = layers()
    a = scores(x,base)
    b = scores(x[:-10]+x[-5:]+x[-10:-5],base) if x[17] else a
    logits = [sum(group)/4 for group in zip(a,b,scores(x,first),scores(x,second),strict=True)]
    peak = max(logits[:n])
    weights = [math.exp(v-peak) for v in logits[:n]]
    return [w/sum(weights) for w in weights]


if __name__=="__main__":
    export()
