"""Check the installed policy against solver frequencies on validation flops only.

Every sampled decision gets equal weight in the value and total variation metrics.
Calibration counts every legal option once, including separate bet sizes.
"""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from random import Random

import numpy as np

from engine.cards import CANONICAL_DECK
from learning import portable, strategy
from oracle.clean_data import flop_class, split_for

STREETS = ("flop", "turn", "river")
EDGES = np.array([0, .01, .05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95, .99, 1.])
TEXTURES = ("trips", "paired", "monotone", "two_suits", "rainbow")


def texture(group):
    ranks = len(set(group[::2]))
    if ranks < 3:
        return "trips" if ranks == 1 else "paired"
    return ("monotone", "two_suits", "rainbow")[len(set(group[1::2])) - 1]


def coverage(groups):
    """Count distinct validation flop classes, independent of deal likelihood."""
    possible = {flop_class("".join(cards)) for cards in combinations(CANONICAL_DECK, 3)}
    eligible = {group for group in possible if split_for(group) == "validation"}
    if not set(groups) <= eligible:
        raise ValueError("Only validation flops allowed")
    available = Counter(map(texture, eligible))
    seen = Counter(map(texture, set(groups)))
    return {kind: dict(available=available[kind], sampled=seen[kind]) for kind in TEXTURES}


def checked_path(root, record):
    run = record["run"]
    group = flop_class(run["board"])
    path = (root / record["file"]).resolve()
    if (record["split"] != "validation" or split_for(group) != "validation"
            or record["flop_class"] != group or not path.is_relative_to((root / "validation").resolve())
            or path.name != run["board"] + ".jsonl.gz" or run["menu"] != "v1g"
            or {"srp200_lab": 500, "3bp200_lab": 1750}.get(run["pot_type"]) != run["pot"]):
        raise ValueError("Invalid validation record")
    return path


def validation(root):
    manifest = (root / "validation" / "manifest.jsonl").read_bytes()
    records = list(map(json.loads, manifest.splitlines()))
    paths = [checked_path(root, r) for r in records]
    if not paths or len(set(paths)) != len(paths):
        raise ValueError("Empty or duplicate validation records")
    rng = Random(strategy.SEED + 1)
    parts, groups, names = [], [], []
    for r, path in zip(records, paths, strict=True):
        nodes = list(strategy.sample_file(path, rng))
        for n in nodes:
            if "".join(n["board"][:3]) != r["run"]["board"]:
                raise ValueError("Incorrect board in validation file")
            kinds = [a["kind"] for a in n["actions"]]
            if kinds == ["check", "bet", "bet"]:
                kinds = ["check", "bet_small", "bet_large"]
            elif kinds == ["check", "bet"]:
                kinds[1] = "bet_only"
            names.extend([kinds + [""] * (3 - len(kinds))] * len(n["hands"]))
        data = strategy.examples((r["run"]["pot"], n) for n in nodes)
        groups.extend([r["flop_class"]] * len(data))
        parts.append(data)
    return np.concatenate(parts), np.array(groups), np.array(names), sha256(manifest).hexdigest()


def predict(features, mask):
    """Run the portable weights in batches. Cross-check against the app below."""
    import torch
    from learning.challenge import ordered

    device = "cuda" if torch.cuda.is_available() else "cpu"
    torch.set_num_threads(2)
    with torch.inference_mode():
        nets = []
        for layers in portable.layers():
            net = strategy.network(54)
            for i, (weight, bias) in zip((0, 2, 4, 6), layers, strict=True):
                net[i].weight.copy_(torch.tensor(weight))
                net[i].bias.copy_(torch.tensor(bias))
            nets.append(net.eval().to(device))
        base, first, second = nets
        outputs = []
        for start in range(0, len(features), 4096):
            x = ordered(torch.from_numpy(features[start:start+4096]).to(device))
            legal = torch.from_numpy(mask[start:start+4096]).to(device)
            swapped = x.clone()
            pairs = x[:, 17].bool()
            swapped[pairs, -10:] = torch.cat([x[pairs, -5:], x[pairs, -10:-5]], 1)
            logits = (base(x) + base(swapped) + first(x) + second(x)) / 4
            outputs.append(logits.masked_fill(~legal, -torch.inf).softmax(1).cpu().numpy())
    p = np.concatenate(outputs)
    indices = np.linspace(0, len(features)-1, min(len(features), 128), dtype=int)
    error = 0.
    for i in indices:
        size = int(mask[i].sum())
        live = portable.probabilities(features[i].tolist(), size)
        error = max(error, float(np.max(np.abs(p[i, :size] - live))))
    if error > 1e-5:
        raise ValueError("Batch predictions differ from the installed policy")
    return p, dict(device=device, comparisons=len(indices), max_abs_error=error)


def frequencies(p, y):
    """Bin by prediction. Use soft solver labels, never the most likely action."""
    if not len(p):
        return None
    ids = np.searchsorted(EDGES[1:-1], p, side="right")
    bins = []
    error = 0.
    for i, (lo, hi) in enumerate(zip(EDGES[:-1], EDGES[1:], strict=True)):
        take = ids == i
        n = int(take.sum())
        if n:
            model, solver = float(p[take].mean()), float(y[take].mean())
            bins.append(dict(low=float(lo), high=float(hi), count=n, model=model, solver=solver))
            error += n * abs(model - solver)
    def subset(take):
        if not take.any():
            return dict(count=0, model=None, solver=None)
        return dict(count=int(take.sum()), model=float(p[take].mean()), solver=float(y[take].mean()))
    return dict(count=len(p), ece=error / len(p), bins=bins,
                rare_solver=subset((y > 0) & (y < .05)), zero_solver=subset(y == 0),
                low_prediction=subset(p < .05))


def measure(p, y, gap, names, groups):
    mask = names != ""
    if not len(groups):
        return None
    p, y = p.astype(float), y.astype(float)
    for mix in (p, y):
        if (not np.isfinite(mix).all() or (mix < 0).any() or (mix > 1).any()
                or mix[~mask].any() or not np.allclose(mix.sum(1), 1., atol=1e-5, rtol=0)):
            raise ValueError("Invalid action distribution")
    if not np.isfinite(gap).all() or (gap < 0).any():
        raise ValueError("Invalid action cost")
    actions = {}
    for kind in sorted(set(names[mask])):
        take = names == kind
        actions[str(kind)] = frequencies(p[take], y[take])
    return dict(rows=len(p), flop_groups=len(set(groups)),
                mean_tv=float(np.abs(p-y).sum(1).mean()/2),
                model_gap_pot=float((p*gap).sum(1).mean()),
                solver_gap_pot=float((y*gap).sum(1).mean()),
                options=frequencies(p[mask], y[mask]), actions=actions)


def run(out):
    if out.exists():
        raise FileExistsError(out)
    weights = sha256(portable.WEIGHTS.read_bytes()).hexdigest()
    batch, groups, names, manifest = validation(strategy.ROOT / "clean")
    x = batch[:, :-9]
    mask = batch[:, -9:-6].astype(bool)
    if not np.array_equal(mask, names != ""):
        raise ValueError("Action names differ from model mask")
    p, parity = predict(x, mask)
    if weights != sha256(portable.WEIGHTS.read_bytes()).hexdigest():
        raise RuntimeError("Weights changed during validation")
    textures = np.array([texture(g) for g in groups])

    def metrics(take):
        return measure(p[take], batch[take, -6:-3], batch[take, -3:], names[take], groups[take])

    report = dict(weights=weights, manifest=manifest, seed=strategy.SEED+1, parity=parity,
                  split="validation", coverage=coverage(groups), overall=metrics(slice(None)),
                  streets={k: metrics(x[:, i].astype(bool)) for i, k in enumerate(STREETS)},
                  textures={k: metrics(textures == k) for k in TEXTURES},
                  flops={str(k): metrics(groups == k) for k in sorted(set(groups))})
    content = json.dumps(report, indent=2, allow_nan=False)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf8") as f:
        f.write(content)
    print(report["coverage"], parity)
    for name, row in {"overall": report["overall"], **report["streets"], **report["textures"]}.items():
        if row:
            print(name, row["rows"], row["mean_tv"], row["model_gap_pot"], row["options"]["ece"],
                  row["options"]["rare_solver"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args().out)
