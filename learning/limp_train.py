"""Offline CUDA pilot. Only write to a new directory inside the candidate area."""
import argparse
import gzip
import json
import random
import time
from dataclasses import replace
from functools import lru_cache

import numpy as np
import torch
from engine.menus import V1G
from learning import strategy as st
from learning.limp_solve import ROOT, LINES, menu_for, pc
from learning.limp_replay import sample_visits
from oracle.clean_data import clean_node, counters, flop_class, split_for, latest_rows
from oracle.decision import replay

BASE = st.MODEL.with_name("refined.pt")
POTS = {"limp_check": 200, "limp_raise": 500}


def selection(count):
    plan = json.loads((ROOT / "boards.json").read_text())
    seen = set()
    result = []
    for split, n in (("train", 2*count), ("validation", count)):
        if len(plan[split]) < n or n < 1:
            raise ValueError("Missing boards")
        for board in plan[split][:n]:
            group = flop_class(board)
            if group in seen or split_for(group) != split:
                raise ValueError("Wrong partition or duplicate flop")
            seen.add(group)
            for line in LINES:
                result.append((split, board, line))
    return result


def source(board, line, tight=False):
    menu = menu_for(line)
    folder = ROOT / ("tight" if tight else "raw") / line / menu
    meta = latest_rows(folder / "manifest.jsonl")[board]
    path = folder / (board + ".jsonl.gz")
    cfg = meta["config"]
    pot = POTS[line]
    if (meta["state"] != "done" or meta["error"] or meta["gpu"] is not True
            or cfg["target"] != (.25 if tight else .5)
            or not 0 <= meta["exploitability_pct_pot"] <= cfg["target"]
            or meta["pot"] != pot or meta["stack"] != 20000-pot/2
            or cfg["pot_type"] != line or meta["pot_type"] != line
            or cfg["menu"] != menu or cfg["sizing"] != pc.MENUS[menu]
            or cfg["preflop_sha256"] != pc.sha256(ROOT / "ranges.json")
            or pc.fingerprint(cfg) != meta["config_fingerprint"]
            or meta["dump_sha256"] != pc.sha256(path)):
        raise ValueError(f"Unverified {line} {board}")
    return path, meta


def solver_menu(line):
    if line == "limp_raise":
        return V1G
    return replace(V1G, menu_id=menu_for(line),
                   ip=(replace(V1G.ip[0], bet=("50", "75")), *V1G.ip[1:]))


def read_tree(board, line):
    path, meta = source(board, line)
    rng = random.Random(line+board)
    stats = counters()
    flop = {board[i:i+2] for i in (0,2,4)}
    menu = solver_menu(line)
    keep, nodes = {}, []
    with gzip.open(path) as stream:
        for raw in stream:
            n = json.loads(raw)
            replay(n, meta["pot"], meta["stack"], flop, menu=menu)
            if any(a["kind"] == "bet" and a["amount"] < 100 for a in n["actions"]):
                raise ValueError("Below minimum bet")
            seat = n["player"]
            if seat not in keep:
                combos = [h["combo"] for h in n["hands"] if h["reach"] > 0 and h["valid"] > 0]
                keep[seat] = set(rng.sample(combos, min(128, len(combos))))
            # Keep the same private hands down each branch for replay.
            n["hands"] = [h for h in n["hands"] if h["combo"] in keep[seat]]
            item = clean_node(n, flop, stats)
            if item:
                nodes.append(item)
    if (stats["counts"]["nodes"] != meta["dump_nodes"] or not nodes
            or stats["counts"]["invalid_nodes"] or stats["excluded"]["ev_mismatch"]):
        raise ValueError(stats)
    return nodes, meta


@lru_cache(maxsize=65536)
def strength(board, combo):
    return st.strength(board, (combo[:2], combo[2:]))


def features(line, n):
    base, seat, pot = POTS[line], n["player"], n["pot"]
    board = tuple(n["board"])
    pay = n["put"][1-seat] - n["put"][seat]
    sizes = [a["amount"] for a in n["actions"]]
    if len(sizes) not in (2,3):
        raise ValueError("Expected two or three actions")
    ctx = st.context(board, seat, base, pot, pay, sizes, st.history_features(n["path"]))
    path = [-1 if s["type"] == "card" else s["index"]+1 for s in n["path"]]
    if len(path) > 16:
        raise ValueError("History too long")
    pad = [0] * (3-len(sizes))
    extra = [line == "limp_check", pot/40000, (20000-max(n["put"]))/20000,
             *(s/20000 for s in sizes), *pad, *path, *([0]*(16-len(path)))]
    mask = [1, 1, len(sizes)==3]
    result = []
    for h in n["hands"]:
        gap = [(max(h["evs"])-v)/pot for v in h["evs"]]
        x = st.canonical_pair(ctx + strength(board, h["combo"]))
        result.append(x + extra + mask + h["strategy"] + pad + gap + pad)
    return np.asarray(result, dtype=np.float32)


def load_data(count):
    batches = {"train":[], "validation":[]}
    trees, logs = [], []
    for split, board, line in selection(count):
        nodes, meta = read_tree(board, line)
        rows = np.concatenate([features(line, n) for n in nodes])
        if not np.isfinite(rows).all():
            raise ValueError("Nonfinite features")
        batches[split].append(rows)
        if split == "train":
            trees.append(nodes)
        logs.append(dict(split=split, board=board, line=line, rows=len(rows),
                         **{k:meta[k] for k in ("dump_sha256","config_fingerprint","solve_s",
                             "exploitability_pct_pot","iterations","vram_est_mb","dump_nodes")}))
        print(split, board, line, len(rows), flush=True)
    return [torch.from_numpy(np.concatenate(batches[s])).cuda() for s in batches], trees, logs


def warm_start(width):
    state = torch.load(BASE, map_location="cpu", weights_only=True)["state"]
    weights = state["0.weight"]
    state["0.weight"] = torch.nn.functional.pad(weights, (0, width-weights.size(1)))
    model = st.network(width)
    model.load_state_dict(state)
    return model.cuda()


@torch.no_grad()
def predict(model, data):
    x, mask, _, _ = st.unpack(data)
    p = model(x).masked_fill(~mask, -torch.inf).softmax(1)
    if not torch.isfinite(p).all() or (p[~mask] != 0).any():
        raise ValueError("Invalid action probabilities")
    return p


def metrics(probs, data):
    _, _, target, gap = st.unpack(data)
    return {"gap_pct_pot": 100*(probs*gap).sum(1).mean().item(),
            "mix_error_pct": 50*(probs-target).abs().sum(1).mean().item()}


def train_epoch(model, opt, data, perm, batch, bf16, penalty):
    for idx in perm.split(batch):
        x, mask, target, gap = st.unpack(data[idx])
        with torch.autocast("cuda", dtype=torch.bfloat16, enabled=bf16):
            logits = model(x)
        logp = logits.float().masked_fill(~mask, -1e9).log_softmax(1)
        loss = (penalty * logp.exp()*gap - target*logp).sum(1).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        opt.step()


def fit(train, val, seed, batch, bf16, penalty, epochs, target):
    model = warm_start(train.shape[1]-9)
    opt = torch.optim.AdamW(model.parameters(), lr=.001)
    g = torch.Generator(device="cuda").manual_seed(seed)
    history, elapsed, hit = [], 0., None
    for epoch in range(epochs):
        order = torch.randperm(len(train), device="cuda", generator=g)
        torch.cuda.synchronize()
        start = time.perf_counter()
        train_epoch(model, opt, train, order, batch, bf16, penalty)
        torch.cuda.synchronize()
        duration = time.perf_counter()-start
        elapsed += duration
        scores = metrics(predict(model,val), val)
        history.append(dict(epoch=epoch+1, seconds=duration, **scores))
        if hit is None and all(scores[k] <= target[k] for k in target):
            hit = elapsed
    warm = sum(h["seconds"] for h in history[1:])
    report = dict(seed=seed, batch=batch, bf16=bf16, penalty=penalty, history=history,
                  train_s=elapsed, seconds_to_target=hit, rows_s=(epochs-1)*len(train)/warm,
                  updates=epochs*((len(train)+batch-1)//batch))
    print(seed,batch,"bf16" if bf16 else "fp32",penalty,scores,round(report["rows_s"]),"rows/s",flush=True)
    return model, report


def hard_replay(model, train, trees, seed):
    probs = predict(model,train)
    _, _, target, gap = st.unpack(train)
    error = ((probs-target).abs().sum(1)*.5 + (probs*gap).sum(1)).cpu().numpy()
    p = probs.cpu().numpy()
    visits = np.zeros(len(train),dtype=np.int64)
    pos = 0
    for j, nodes in enumerate(trees):
        policies, offsets = [], []
        for n in nodes:
            end = pos+len(n["hands"])
            offsets.append(pos)
            policies.append(p[pos:end,:len(n["actions"])])
            pos = end
        counts = sample_visits(nodes, policies, split="train", trajectories=2048, seed=seed+j)
        for (i,k), count in counts.items():
            visits[offsets[i]+k] += count
    if pos != len(train) or not visits.sum():
        raise ValueError("Replay alignment")
    seen = np.flatnonzero(visits)
    hard = seen[np.argsort(error[seen])[-max(1,len(seen)//10):]]
    g = np.random.default_rng(seed)
    ids = g.choice(hard, size=len(train)//10, p=visits[hard]/visits[hard].sum())
    return torch.from_numpy(ids).cuda(), dict(visits=int(visits.sum()), unique=len(seen),
                                              hard=len(hard), repeated=len(ids))


def save(out, name, model, **meta):
    tmp = out / (name+".tmp")
    torch.save(dict(state=model.state_dict(),width=model[0].in_features, **meta), tmp)
    tmp.replace(out / (name+".pt"))


def run(count, name, epochs):
    if not torch.cuda.is_available() or "5070 Ti" not in torch.cuda.get_device_name(0):
        raise RuntimeError("Expected the local RTX 5070 Ti")
    torch.set_num_threads(1)
    torch.cuda.set_per_process_memory_fraction(2_500_000_000 / torch.cuda.get_device_properties(0).total_memory)
    if not name.isalnum() or epochs < 2:
        raise ValueError("Invalid run")
    out = ROOT / name
    out.mkdir(exist_ok=False)
    print(torch.cuda.get_device_name(0),torch.__version__,flush=True)
    (train,val), trees, logs = load_data(count)
    initial = metrics(predict(warm_start(train.shape[1]-9),val),val)
    threshold = {k:v*.99 for k,v in initial.items()}
    report = dict(device=torch.cuda.get_device_name(), torch=str(torch.__version__),
                  base_sha256=pc.sha256(BASE), train=len(train), validation=len(val), files=logs,
                  initial=initial, target=threshold, trials=[], replay=[], promoted=False)
    print("warm start",initial,"train",len(train),"validation",len(val),flush=True)

    def write():
        report["peak_reserved_bytes"] = torch.cuda.max_memory_reserved()
        tmp = out / "report.tmp"
        tmp.write_text(json.dumps(report, indent=2, allow_nan=False))
        tmp.replace(out / "report.json")

    for seed in (723,724,725):
        for batch,bf16,penalty in [(4096,False,0),(4096,False,1),(4096,True,0),
                                   (8192,False,0),(8192,True,0)]:
            model, trial = fit(train,val,seed,batch,bf16,penalty,epochs,threshold)
            key = f"s{seed}_b{batch}_bf{int(bf16)}_ev{penalty}"
            save(out,key,model,seed=seed,epochs=epochs)
            report["trials"].append(dict(key=key,**trial))
            write()
            if bf16 or batch != 4096 or not penalty:
                continue
            # Two rounds with fresh policy visits. The solver remains the teacher.
            opt = torch.optim.AdamW(model.parameters(),lr=.00025)
            for step in (1,2):
                ids, counts = hard_replay(model,train,trees,seed+step*1000)
                order = torch.cat([torch.arange(len(train),device="cuda"),ids])
                g = torch.Generator(device="cuda").manual_seed(seed+step)
                for _ in range(2):
                    perm = order[torch.randperm(len(order),generator=g,device="cuda")]
                    train_epoch(model,opt,train,perm,4096,False,1)
                scores = metrics(predict(model,val),val)
                save(out,key+f"_r{step}",model,seed=seed,replay_round=step)
                report["replay"].append(dict(seed=seed,round=step,**counts,**scores))
                print("replay",seed,step,counts,scores,flush=True)
                write()
    report["complete"] = True
    write()
    print("Finished",out,flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--name",required=True)
    ap.add_argument("--count",type=int,choices=range(1,9),default=8)
    ap.add_argument("--epochs",type=int,default=12)
    args = ap.parse_args()
    run(args.count,args.name,args.epochs)

