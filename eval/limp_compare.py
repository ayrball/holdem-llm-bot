"""Compare fixed CUDA candidates with the current fallback on paired validation decisions."""
import argparse
from collections import defaultdict
import gzip
import json
from unittest.mock import patch

import numpy as np
import torch
import riverlab
from eval.cuda_equity import CudaEquity
from eval.limp_audit import audit_file
from learning.limp_train import ROOT, LINES, features, metrics, predict, source, st, selection, warm_start, BASE, pc
from oracle.clean_data import hand_error


def paired(path,line):
    sample, summary = audit_file(path)
    if not sample:
        raise ValueError(f"No matched decisions for {path}")
    wanted = defaultdict(list)
    for i,j,p in sample:
        wanted[i].append((j,p))
    chunks, probs = [], []
    with gzip.open(path) as stream:
        for i,raw in enumerate(stream):
            if i in wanted:
                n = json.loads(raw)
                n["hands"] = [n["hands"][j] for j,_ in wanted[i]]
                chunks.append(features(line,n))
                probs.extend([p+[0.]*(3-len(p)) for _,p in wanted[i]])
    if len(probs) != len(sample):
        raise ValueError("Incomplete sample")
    data = torch.from_numpy(np.concatenate(chunks)).cuda()
    return data, torch.tensor(probs,device="cuda"), summary


def root_check(board,line):
    def read(tight):
        path,_ = source(board,line,tight=tight)
        with gzip.open(path) as stream:
            n = json.loads(next(stream))
        if n["path"] or n["player"] != 0:
            raise ValueError("Expected flop root")
        valid = {h["combo"]:h for h in n["hands"]
                 if not hand_error(h,set(n["board"]),len(n["actions"]))}
        return n["actions"], valid
    a, normal = read(False)
    b, tight = read(True)
    if a != b or normal.keys()!=tight.keys() or not normal:
        raise ValueError("Different root menus or hands")
    def array(hands,key):
        return np.array([hands[c][key] for c in sorted(hands)])
    diff = array(normal,"strategy")-array(tight,"strategy")
    gap = (diff * -array(tight,"evs")).sum(1)
    return dict(board=board,line=line,matched=len(normal),mean_mix_error_pct=50*abs(diff).sum(1).mean(),
                mean_extra_loss_chips=gap.mean(),p95_abs_change_chips=np.percentile(abs(gap),95))


def interval(rows):
    # Group the two betting sequences and all hands from a flop before resampling.
    grouped = defaultdict(list)
    for board,delta in rows:
        grouped[board].append(delta)
    values = np.array([np.mean(x) for x in grouped.values()])
    means = np.random.default_rng(84201).choice(values,(10000,len(values))).mean(1)
    return dict(boards=len(values),mean=values.mean(),ci95=np.quantile(means,[.025,.975]).tolist())


def compare(name):
    if not name.isalnum():
        raise ValueError("Invalid run")
    folder = ROOT / name
    info = json.loads((folder/"report.json").read_text())
    if not info.get("complete"):
        raise ValueError("Training unfinished")
    torch.set_num_threads(1)
    torch.cuda.set_per_process_memory_fraction(.1)
    models = {}
    for file in sorted(folder.glob("s*.pt")):
        weights = torch.load(file,map_location="cpu",weights_only=True)
        model = st.network(weights["width"])
        model.load_state_dict(weights["state"])
        models[file.stem] = model.cuda().eval()
    if len(models)!=21:
        raise ValueError("Missing checkpoints")
    rows = [row for row in info["files"] if row["split"]=="validation"]
    if [(r["board"],r["line"]) for r in rows] != [
            (b,l) for s,b,l in selection(len(rows)//2) if s=="validation"]:
        raise ValueError("Unexpected validation boards")
    if pc.sha256(BASE) != info["base_sha256"]:
        raise ValueError("Warm start changed")
    models["warm_start"] = warm_start(weights["width"]).eval()
    results = []
    gpu = CudaEquity()
    with (patch.object(riverlab,"random_hand_equity",gpu.equity),
          patch.object(riverlab,"cannot_lose",gpu.cannot_lose)):
        for row in rows:
            line,board = row["line"],row["board"]
            path,meta = source(board,line)
            if row["dump_sha256"] != meta["dump_sha256"]:
                raise ValueError("Changed validation data")
            batch,p,summary = paired(path,line)
            scores = {k:metrics(predict(m,batch),batch) for k,m in models.items()}
            results.append(dict(board=board,line=line,coverage=summary,models=scores,
                                fallback=metrics(p,batch)))
            print(board,line,summary["sampled"],summary["matched_nodes"],"matched nodes",flush=True)
    intervals = {k:{key:interval([(r["board"],r["models"][k][key]-r["fallback"][key])
                                  for r in results]) for key in results[0]["fallback"]} for k in models}
    ref = [root_check(rows[0]["board"],l) for l in LINES]
    report = dict(results=results,delta_vs_fallback=intervals,tighter_flop_roots=ref,
                  gpu_equity_samples=gpu.samples, promoted=False,
                  note="Development data only. Lower is better. No multiple comparison correction.")
    tmp = folder/"comparison.tmp"
    tmp.write_text(json.dumps(report,allow_nan=False,indent=2))
    tmp.replace(folder/"comparison.json")
    print("Paired development audit complete",flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--name",required=True)
    compare(parser.parse_args().name)

