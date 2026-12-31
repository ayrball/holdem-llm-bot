"""Verify resumed paired comparisons, validation partitions and training targets offline."""
from collections import Counter
from pathlib import Path
import json

from eval.cycle_match import ROOT,BENCH_SEED,BLOCKS,BLOCKED,publish
from eval.cycle_report import check,interval,summarize,score
from eval.hunl_progress import winner,settle
from learning.cycle_data import get,NAMES,BATCHES,folder
from learning.cycle_loop import gains,SCREEN,REPEAT
from learning.price_model import bucket
from engine.deal import make_deal
from oracle.clean_data import flop_class,split_for


def group_for(key):
    d=make_deal(*map(int,key.split(":")))
    return flop_class("".join(d.flop))


def verify_train(i,leader,seen):
    counts=Counter()
    for name in NAMES:
        for j in range(BATCHES):
            b=get(folder(i)/name/f"train{j:03d}.json")
            if b["parent"]!=leader or len(b["rows"])!=100:
                raise ValueError("Wrong parent or batch size")
            if b["seed"] in seen:
                raise ValueError("Reused seed")
            seen.add(b["seed"])
            keys=set()
            for hand in b["rows"]:
                key=hand["deal"]
                if (key in keys or not key.startswith(str(b["seed"])+":")
                        or bucket(group_for(key))!=hand["split"]):
                    raise ValueError(key)
                keys.add(key)
                seat=hand["seat"]
                chips=settle(key,seat,hand["actions"])
                if chips!=hand["chips"]:
                    raise ValueError("Training ledger")
                counts["hands"]+=1
                counts["lost_hands"]+=int(chips<0)
                counts["losses_with_decisions"]+=int(chips<0 and bool(hand["samples"]))
                for sample in hand["samples"]:
                    counts[hand["split"]]+=1
                    if hand["win"]!=(1+winner(key)*(1-2*seat))/2:
                        raise ValueError("Wrong showdown label")
                    if not hand["actions"].startswith(sample["prefix"]+"/"+sample["taken"]):
                        raise ValueError("Off-path decision")
                    for act,value in zip(sample["options"],sample["returns"],strict=True):
                        if (act is None)!=(value is None):
                            raise ValueError("Bad missing value")
                        if act is None:
                            continue
                        if (act==sample["taken"] and chips!=value) or abs(value)>20000:
                            raise ValueError("Mismatch on played action")
                        if act!=sample["taken"]:
                            counts["alternatives"]+=1
                        if act=="fold" or (sample["features"][3] and act=="call"):
                            line=sample["prefix"]+"/"+act
                            if settle(key,seat,line)!=value:
                                raise ValueError("Bad branch")
                            counts["verified_terminal_options"]+=1
    return counts


def verify_pair(root,prefix,seed,n,result,seen):
    for idx in range(n):
        if seed+idx in seen:
            raise ValueError("Evaluation seed overlaps")
        seen.add(seed+idx)
    for name in NAMES:
        stats={"old":[],"new":[]}
        changes=[]
        for idx in range(n):
            rs=get(root/(prefix+name)/f"block{idx:03d}.json")
            check(rs,seed+idx,stats)
            for key in {r["deal"] for r in rs}:
                group=group_for(key)
                if group in BLOCKED or split_for(group)!="validation":
                    raise ValueError("Flop overlap")
            for arm in stats:
                stats[arm].append(score([r for r in rs if r["arm"]==arm]))
            changes.append((stats["new"][-1][0]["net"]-stats["old"][-1][0]["net"])/200)
        expected={"delta":sum(changes)/n,"interval95":interval(changes),
                  **{k:summarize(v) for k,v in stats.items()}}
        if expected!=result[name]:
            raise ValueError("Reported comparison differs from the logs")


def verify():
    state=get(ROOT/"training.json")
    seen=set(range(BENCH_SEED,BENCH_SEED+BLOCKS))
    leader=0
    counts=Counter()
    n=0
    for i,d in enumerate(state["history"],1):
        if d!=get(folder(i)/"decision.json") or d["parent"]!=leader:
            raise ValueError("Wrong round")
        counts.update(verify_train(i,leader,seen))
        if counts["train"]!=d["examples"] or counts["dev"]!=d["dev"]:
            raise ValueError("Wrong sample count")
        seed=2720000000+i*1000
        verify_pair(folder(i),"test_",seed,SCREEN,d,seen)
        n+=SCREEN*800
        if gains(d):
            verify_pair(folder(i),"repeat_",seed+100,REPEAT,d["repeat"],seen)
            n+=REPEAT*800
            if gains(d["repeat"]):
                leader=i
        if (leader==i)!=(d["status"]=="Research leader"):
            raise ValueError("Incorrect selection")
    if state["done"]:
        if state["leader"]!=leader:
            raise ValueError("Incorrect final leader")
        if leader:
            verify_pair(ROOT,f"confirm_{leader}_",2730000000,50,state["confirmation"],seen)
            n+=40000
    result=dict(rounds=len(state["history"]),done=state["done"],leader=leader,
                comparison_hands=n,training=counts)
    publish(ROOT/"verified.json",result)
    print(json.dumps(result))


if __name__=="__main__":
    verify()
