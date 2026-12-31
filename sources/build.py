"""Build the audit corpus and two independent CPU fold predictors."""
import hashlib
import json
import math
import os
from collections import Counter, defaultdict
from pathlib import Path

for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[key] = "1"
import numpy as np

from .fetch import ROOT
from .importer import RANKS, cards, identity, samples, split_for

LOCK = json.loads(Path(__file__).with_name("lock.json").read_text())
SOURCES = ("trace", "acpc")


def check_inputs():
    for name, pin in LOCK.items():
        raw = ROOT / (name + ".raw")
        if (json.loads(raw.with_suffix(".json").read_text()) != pin or
                hashlib.sha256(raw.read_bytes()).hexdigest() != pin["sha256"]):
            raise ValueError("untrusted input: " + name)


def assign(r, reserved):
    src = r["source"]
    if src not in SOURCES or LOCK[src]["license"] != "CC-BY-4.0":
        return "audit", {"bench": "benchmark", "ai": "mixed provenance"}.get(src, "unknown rights")
    if r["group"] in reserved:
        return "audit", "benchmark flop"
    split = split_for(r["group"])
    if split == "test":
        return "audit", "protected test"
    if r["facts"].get("status") == "conflict":
        return "audit", "claim conflict"
    if "fold" not in r["legal"]:
        return "audit", "no fold option"
    if src == "trace" and r["action"] not in r["legal"]:
        return "audit", "menu mismatch"
    if r["action"].split()[0] not in {"fold", "raise", "call", "all-in"}:
        return "audit", "invalid action"
    return split, "fold prediction"


NAMES = ["bias", "turn", "river", "sb", "log_pot_bb", "high", "low",
         "pocket", "paired_hole", "top_pair", "two_pair", "trips", "four_flush",
         "flush", "four_straight", "straight", "overpair", "paired_board"]


def features(r):
    h, b = r["hole"], r["board"]
    x, y = sorted(RANKS.index(c) for c in h[::2])
    top = max(map(RANKS.index, b[::2]))
    counts = Counter((h+b)[::2])
    suits = max(Counter((h+b)[1::2]).values())
    run = max(len(set(window) & counts.keys()) for window in WINDOWS)
    return [1, len(b)==8, len(b)==10, r["position"]=="SB", math.log(r["pot"]/100)/5,
            y/12, x/12, x==y, any(c in b[::2] for c in h[::2]), top in (x, y),
            sum(n>=2 for n in counts.values())>=2, max(counts.values())>=3,
            suits==4, suits>=5, run==4, run==5, x==y and x>top, len(set(b[::2]))<len(b)//2]


WINDOWS = [("A"+RANKS)[i:i+5] for i in range(10)]


def fit(train, validation):
    x, y = np.array(train, dtype=float)[:, :-1], np.array(train, dtype=float)[:, -1]
    v = np.array(validation, dtype=float)
    w = np.zeros(x.shape[1])
    for _ in range(14):
        p = 1/(1+np.exp(-(x @ w)))
        h = (x.T * (p*(1-p))) @ x
        w -= np.linalg.solve(h + np.eye(len(w)), x.T @ (p-y) + w)
    actual = v[:, -1]

    def score(p):
        return dict(accuracy=float(np.mean((p>=.5)==actual)),
                    brier=float(np.mean((actual-p)**2)))

    return w.tolist(), dict(train=len(y), validation=len(actual), train_fold=float(y.mean()),
                           validation_fold=float(actual.mean()), baseline=score(y.mean()),
                           model=score(1/(1+np.exp(-(v[:, :-1] @ w)))))


def main():
    check_inputs()
    stats, counts, audit = Counter(), defaultdict(Counter), defaultdict(Counter)
    reserved, seen, conflicting = set(), {}, set()
    stage = ROOT / "staged.jsonl"
    with stage.open("w", encoding="utf8") as out:
        for r in samples(stats):
            src = r["source"]
            if src == "bench":
                reserved.add(r["group"])
            counts[src]["read"] += 1
            if r["facts"]:
                audit[src][r["facts"]["status"]] += 1
            key = hashlib.sha256(repr(identity(r)).encode()).hexdigest()
            if key in seen:
                counts[src]["duplicate"] += 1
                if seen[key] != r["action"]:
                    conflicting.add(key)
                continue
            seen[key] = r["action"]
            r["id"] = key
            out.write(json.dumps(r) + "\n")
    data = defaultdict(list)
    with stage.open(encoding="utf8") as f, (ROOT/"rows.jsonl").open("w", encoding="utf8") as out:
        for line in f:
            r = json.loads(line)
            split, reason = assign(r, reserved)
            if r["id"] in conflicting:
                split, reason = "audit", "conflicting actions"
            counts[r["source"]][split if split != "audit" else reason] += 1
            if split != "audit":
                data[r["source"], split].append(features(r) + [r["action"] == "fold"])
            out.write(json.dumps(dict(r, split=split, reason=reason), separators=(",", ":")) + "\n")
    stage.unlink()
    weights, metrics = {}, {}
    for src in SOURCES:
        weights[src], metrics[src] = fit(data[src, "train"], data[src, "validation"])
    manifest = dict(inputs=LOCK, counts=counts, stats=stats, facts=audit, reserved=sorted(reserved),
                    attribution=["jevonmao/postflop-solver-reasoning-traces-1m",
                                 "Juho Kim et al., A Dataset of Poker Hand Histories, doi:10.5281/zenodo.17136841",
                                 "aipoker-bot/llm-poker-dataset v0.3", "RZ412/PokerBench", "jevonmao/NoLimitHUPoker"])
    for name, obj in (("manifest", manifest), ("metrics", metrics),
                      ("model", dict(features=NAMES, weights=weights, target="fold", link="logistic"))):
        (ROOT / (name + ".json")).write_text(json.dumps(obj, indent=2))
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
