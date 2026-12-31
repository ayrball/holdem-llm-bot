"""Iterative postflop learning with paired validation. Never writes playable weights."""
import time
from contextlib import closing
from unittest.mock import patch
import hashlib
from pathlib import Path

import torch
from eval.cycle_match import ROOT,ab,play_block,publish,opponent,CudaEquity,lt,riverlab,fingerprint
from eval.cycle_report import check,interval,score,summarize
from learning.cycle_data import folder,NAMES,gather,get,check_pause
from learning import cycle_fit,cycle_policy,cycle_data

LIMIT=6
PATIENCE=3
SCREEN=12
REPEAT=24


def update(message,history,done=False,**kw):
    print(time.ctime(),message,flush=True)
    publish(ROOT/"training.json",dict(message=message,history=history,done=done,**kw))


def paired(path,seed,count,models,rival):
    path.mkdir(exist_ok=True,parents=True)
    rates=[]
    scores={k:[] for k in models}
    for b in range(count):
        check_pause()
        target=path/f"block{b:03d}.json"
        if not target.exists():
            rows=play_block(b,seed,models,rival)
            publish(target,rows)
        rows=get(target)
        check(rows,seed+b,models)
        for arm in models:
            scores[arm].append(score([r for r in rows if r["arm"]==arm]))
        rates.append((scores["new"][-1][0]["net"]-scores["old"][-1][0]["net"])/200)
        if b%4==3:
            print(time.ctime(),path.name,b+1,"/",count,sum(rates)/len(rates),flush=True)
    return dict(delta=sum(rates)/len(rates),interval95=interval(rates),
                old=summarize(scores["old"]),new=summarize(scores["new"]))


def gains(d):
    return all(d[name]["delta"]>0 for name in NAMES)


def loop():
    torch.set_num_threads(1)
    gpu=CudaEquity()
    base=ab.Assessment()
    history=[]
    leader=0
    stalled=0
    meta=ROOT/"loop_manifest.json"
    config={k:fingerprint(k) for k in NAMES}
    for p in (__file__,cycle_data.__file__,cycle_fit.__file__,cycle_policy.__file__):
        config[Path(p).name]=hashlib.sha256(Path(p).read_bytes()).hexdigest()
    if meta.exists() and get(meta)!=config:
        raise RuntimeError("Loop files changed. Use a new experiment directory.")
    publish(meta,config)
    update("Loading both local opponents. Each round uses 5,000 fresh training hands.",history)
    with (closing(opponent("cfr")) as cfr, closing(opponent("wiz")) as wiz,
          patch.object(riverlab,"random_hand_equity",gpu.equity),
          patch.object(riverlab,"cannot_lose",gpu.cannot_lose)):
        rivals={"cfr":cfr,"wiz":wiz}
        def candidate(j):
            return cycle_policy.Challenger(base,cycle_fit.load(j)) if j else base

        for i in range(1,LIMIT+1):
            check_pause()
            dest=folder(i)
            dest.mkdir(exist_ok=True)
            previous=dest/"decision.json"
            if previous.exists():
                entry=get(previous)
                if entry["parent"]!=leader or entry["round"]!=i:
                    raise ValueError("Broken lineage")
            else:
                bot=candidate(leader)
                with lt.pc.writer_lock(dest):
                    for name,rival in rivals.items():
                        update(f"Round {i} collects training hands against {name.upper()}.",history)
                        gather(i,name,bot,rival,leader)
                    update(f"Round {i} trains on the RTX GPU and checks unseen flop groups.",history)
                    info=dest/"fit.json"
                    if not info.exists():
                        publish(info,cycle_fit.fit(i))
                    stats=get(info)
                    entry=dict(round=i,parent=leader,examples=stats["examples"],dev=stats["dev"])
                    models={"old":bot,"new":candidate(i)}
                    seed=2720000000+i*1000
                    for name,rival in rivals.items():
                        update(f"Round {i} tests each model against {name.upper()} on 2,400 hands.",history)
                        entry[name]=paired(dest/("test_"+name),seed,SCREEN,models,rival)
                    entry["status"]="Keep incumbent"
                    if gains(entry):
                        repeat={}
                        for name,rival in rivals.items():
                            update(f"Round {i} checks the gain on 4,800 more hands against {name.upper()}.",history)
                            repeat[name]=paired(dest/("repeat_"+name),seed+100,REPEAT,models,rival)
                        entry["repeat"]=repeat
                        if gains(repeat):
                            entry["status"]="Research leader"
                    publish(previous,entry)
            history.append(entry)
            print(time.ctime(),i,entry["status"],[entry[k]["delta"] for k in NAMES],flush=True)
            if entry["status"]=="Research leader":
                leader=i
                stalled=0
            else:
                stalled+=1
            if stalled>=PATIENCE:
                break
        final={}
        if leader:
            models={"old":base,"new":candidate(leader)}
            for name,rival in rivals.items():
                update(f"Checking round {leader} against price01 on 10,000 fresh hands vs {name.upper()}.",history)
                final[name]=paired(ROOT/f"confirm_{leader}_{name}",2730000000,50,models,rival)
        msg="Stopped after three rounds without a repeated gain." if stalled>=PATIENCE else "Completed six rounds."
        msg+=f" Research leader is round {leader}." if leader else " Kept price01."
        update(msg+" The playable model remains unchanged.",history,True,leader=leader,confirmation=final)


if __name__=="__main__":
    lock=ROOT/"trainer"
    lock.mkdir(exist_ok=True,parents=True)
    with lt.pc.writer_lock(lock):
        loop()
