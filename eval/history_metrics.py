"""Compute historical metrics without loading training data or a neural runtime."""
from pathlib import Path

import numpy as np

from eval.loss_audit import decisions

CANDIDATES = Path(__file__).resolve().parents[1]/"data/candidates"
# Two legs of 100 hands in the frozen deep01 protocol.
PAIR_SIZE = 200


def interval(values):
    """Match the frozen cycle_report sampler, including its generator and batch order."""
    if len(values) < 10:
        return None
    rng = np.random.default_rng(931717)
    averages = [rng.choice(values, (500, len(values))).mean(axis=1) for _ in range(20)]
    return np.quantile(np.concatenate(averages), [.025, .975]).tolist()


def first_diff(a,b,history_changed=False):
    if a["actions"]==b["actions"]:
        if a["chips"]!=b["chips"]:
            raise ValueError("Different payoffs for identical actions")
        return "same"
    u,v=a["actions"].split("/"),b["actions"].split("/")
    j=next(i for i,(x,y) in enumerate(zip(u,v)) if x!=y)
    d=decisions(a["actions"])[j]
    if d["actor"]!=a["seat"]:
        return "opponent"
    risk=2*(d["prior"]+d["call"])
    if d["street"] and risk<1000 and history_changed and b["prior_hands"]>=4:
        return "prior history"
    if not d["street"] or risk<1000 or b["prior_hands"]<4:
        raise ValueError("Own action changed outside the large-pot gate")
    return ("20+" if risk>=2000 else "10-20")+"/"+("","flop","turn","river")[d["street"]]
