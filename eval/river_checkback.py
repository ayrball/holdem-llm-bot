"""Fresh fixed-policy river bet diagnostic. No model fitting or model selection."""
from collections import Counter
import hashlib
from pathlib import Path
from unittest.mock import patch
import json
import time

import torch

from engine.hand import Hand,V1G
from eval import deep_match as deep
from eval.cycle_report import check, interval
from eval.loss_audit import decisions
from learning import large_pot as lp

cm=deep.cm
ROOT=deep.ROOT.parent/"river_checkback01"
SEEDS={"train":3071000000,"validation":3072000000}
BLOCKS=12


def pause():
    if any((d/"PAUSE").exists() for d in (ROOT,deep.ROOT,*list(ROOT.parents)[:3])):
        raise SystemExit("Paused")


def pack(split, i):
    if not 0 <= i < BLOCKS:
        raise ValueError("Unexpected block")
    seed=SEEDS[split]+i
    if split=="train":
        eligible=(deal for deal in lp.cp.training_deals(seed,5000)
                  if lp.cp.bucket(cm.flop_class("".join(deal.flop)))=="train")
        return [next(eligible) for _ in range(cm.BLOCK)]
    return list(cm.deals(seed,cm.BLOCK,cm.BLOCKED))


def generate(deals,bot,rival):
    rows=[]
    bot.reset()
    rival.reset()
    for i,deal in enumerate(deals):
        if i%10==0:
            pause()
        for leg in (0,1):
            seat=(i+leg)%2
            stream=f"leg{leg}"
            bot.start(stream)
            if bot.profile.n!=i:
                raise ValueError("History crossed legs")
            chips,actions,sources=cm.play(deal,seat,"calibrated",bot,rival,stream,i+1)
            rows.append(dict(arm="large",seat=seat,deal=deal.deal_key,actions=actions,
                             chips=chips,sources=json.loads(sources),prior_hands=i))
            bot.observe(actions,1-seat)
    return rows


def compare(row,deal):
    if row["seat"]!=1:
        return None
    tokens=row["actions"].split("/")
    trace=decisions(row["actions"])
    idx=next((j for j,d in enumerate(trace) if d["street"]==3),None)
    if idx is None or tokens[idx]!="check" or tokens[idx+1]=="check":
        return None
    if tokens[idx+1].split(":")[0] not in ("bet","allin"):
        raise ValueError("Illegal button wager")
    alternative=tokens[:idx+1]+["check"]
    game=Hand(deal,20000,V1G)
    for token in alternative[:-1]:
        game.apply(token)
    snap=game.snapshot(game.actor)
    if snap.seat!=1 or snap.street!=3 or snap.bounds.call_add or tokens[idx+1] not in snap.legal:
        raise ValueError("Decision state mismatch")
    game.apply("check")
    baseline=cm.settle(row["deal"],1,"/".join(alternative))
    if not game.over or game.payoffs()[1]!=baseline:
        raise ValueError("Check-back settlement mismatch")
    response=tokens[idx+2]
    if response not in ("fold","call") and not response.startswith(("raise:","allin:")):
        raise ValueError("Missing response")
    return dict(pot=snap.pot, change=row["chips"]-baseline,
                response=response if response in ("fold","call") else "raise")


def verify(rows,deals,seed):
    check(rows,seed,["large"])
    out=Counter()
    if len(rows)!=2*len(deals):
        raise ValueError("Missing leg")
    for j,r in enumerate(rows):
        i,leg=divmod(j,2)
        if (r["deal"]!=deals[i].deal_key or r["seat"]!=(i+leg)%2 or r["prior_hands"]!=i or
                any(k.endswith(":short") and v for k,v in r["sources"].items())):
            raise ValueError("Mismatched deal order, history or sampling")
        result=compare(r,deals[i])
        if result:
            band="big" if result["pot"]>=2000 else "small"
            out.update({band:1,band+"_gain":result["change"],result["response"]:1,
                        "gain":result["change"],"bets":1})
    return out


def summarize(blocks):
    if len(blocks)!=BLOCKS:
        raise ValueError("Incomplete batch")
    total=Counter()
    for block in blocks:
        total.update(block)
    gains={}
    for key in ("gain","small_gain","big_gain"):
        values=[b[key]/cm.BLOCK for b in blocks]
        gains[key]=dict(chips=sum(b[key] for b in blocks),bb100=sum(values)/BLOCKS,interval=interval(values))
    if (total["small"]+total["big"]!=total["bets"] or
            total["fold"]+total["call"]+total["raise"]!=total["bets"] or
            gains["gain"]["chips"]!=gains["small_gain"]["chips"]+gains["big_gain"]["chips"]):
        raise ValueError("Group totals disagree")
    return dict(button_hands=BLOCKS*cm.BLOCK,counts={k:total[k] for k in
                ("bets","small","big","call","fold","raise")},gains=gains)


def run():
    pause()
    torch.set_num_threads(1)
    sig=deep.signature("cfr","large")
    if sig!=deep.read(deep.ROOT/"large"/"cfr"/"block000.json")["signature"]:
        raise ValueError("Original model changed")
    digest=hashlib.sha256(sig.encode())
    for p in (__file__,deep.pm.__file__,lp.cp.training_deals.__code__.co_filename,decisions.__code__.co_filename):
        digest.update(Path(p).read_bytes())
    key=digest.hexdigest()
    batches={tag:[pack(tag,i) for i in range(BLOCKS)] for tag in SEEDS}
    seen=set()
    for tag,packs in batches.items():
        for deals in packs:
            for deal in deals:
                g=cm.flop_class("".join(deal.flop))
                if deal.deal_key in seen or cm.split_for(g)!=tag:
                    raise ValueError("Overlap or partition error")
                seen.add(deal.deal_key)
    todo=any(not (ROOT/tag/f"block{i:02d}.json").exists() for tag in SEEDS for i in range(BLOCKS))
    gpu=cm.CudaEquity() if todo else None
    best=deep.read(deep.ROOT/"choice.json")["round"]
    bot=lp.restore(deep.baseline(),best) if todo else None
    results={}
    pause()
    rival=cm.opponent("cfr") if todo else None
    try:
        for tag,packs in batches.items():
            folder=ROOT/tag
            folder.mkdir(exist_ok=True)
            scores=[]
            for i,deals in enumerate(packs):
                pause()
                path=folder/f"block{i:02d}.json"
                if path.exists():
                    record=deep.read(path)
                    if record["signature"]!=key or record["partition"]!=tag:
                        raise ValueError("Prior inputs differ")
                    rows=record["rows"]
                else:
                    with (patch.object(cm.riverlab,"random_hand_equity",gpu.equity),
                          patch.object(cm.riverlab,"cannot_lose",gpu.cannot_lose)):
                        rows=generate(deals,bot,rival)
                scores.append(verify(rows,deals,SEEDS[tag]+i))
                pause()
                if not path.exists():
                    cm.publish(path,dict(signature=key,partition=tag,rows=rows))
                print(time.ctime(),tag,i+1,scores[-1]["bets"],flush=True)
            results[tag]=summarize(scores)
    finally:
        if rival is not None:
            rival.close()
    pause()
    cm.publish(ROOT/"report.json",dict(signature=key,results=results))
    print(results)


if __name__=="__main__":
    ROOT.mkdir(exist_ok=True)
    with cm.lt.pc.writer_lock(ROOT):
        run()

