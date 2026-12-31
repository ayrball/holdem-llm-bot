"""Isolated 200 BB CUDA solver pilot. Never write into the active solver or series."""
import argparse
from copy import deepcopy
import json
import random
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from engine.cards import CANONICAL_DECK
from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from oracle import precompute as pc
from oracle.clean_data import flop_class, split_for
from oracle.preflop_tree import PreflopTree

ROOT = pc.ROOT / "data/candidates/limp01"
LINES = {"limp_check": ["call", "check"], "limp_raise": ["call", "raise:250", "call"]}


def menu_for(line):
    if line=="limp_raise":
        return "v1g"
    # A 33% bet into 200 chips is below the 100-chip minimum.
    name="limp_min100"
    sizing=deepcopy(pc.MENUS["v1g"])
    sizing["ip"][0]["bet"]="50 75"
    pc.MENUS[name]=sizing
    return name


def ranges():
    info = json.loads((ROOT/"preflop/hu200bb.json").read_text())
    st = info["status"]
    if not (st["gpu"] and st["state"]=="done" and not st["error"] and max(st["gaps"])<=.002
            and info["config"]["limp"] and info["config"]["stack"]==200):
        raise ValueError("Preflop pilot did not converge on GPU")
    path = ROOT/"preflop/hu200bb_tree.json"
    tree = PreflopTree(path)
    result = {"tree_sha256":pc.sha256(path)}
    for key,line in LINES.items():
        game = Hand(make_deal(17,0),20000,V1G)
        for i,token in enumerate(line):
            seq = tree.path_for(line[:i])
            node = tree.node(seq)
            if node.tokens()!=game.legal() or node.actor_pos!=("BB" if game.actor==0 else "SB"):
                raise ValueError("Engine action order differs from preflop tree")
            for hole in combinations(CANONICAL_DECK,2):
                p = tree.strategy(seq,hole)
                if not p or any(not 0<=v<=1 for v in p) or abs(sum(p)-1)>1e-6:
                    raise ValueError("Missing preflop combination")
            game.apply(token)
        ex = tree.flop_export(tree.path_for(line))
        s = game.snapshot(game.actor)
        if (not ex or s.street!=1 or s.seat!=0 or s.pot!=ex["pot_bb"]*100
                or (40000-s.pot)/2 != ex["eff_stack_bb"]*100 or ex["oop_pos"]!="BB"):
            raise ValueError("Invalid pot handoff")
        result[key] = ex
    return result


def choose():
    used=set()
    for folder in ("precompute","validation"):
        for f in (pc.ROOT/"data"/folder).rglob("*.jsonl.gz"):
            if len(f.name)==15:
                try:
                    used.add(flop_class(f.name[:6]))
                except ValueError:
                    pass
    for split in ("train","validation"):
        for row in (pc.ROOT/"data/clean"/split/"manifest.jsonl").read_text().splitlines():
            used.add(json.loads(row)["flop_class"])
    options = pc.canonical_flops("all")
    random.Random(84201).shuffle(options)
    selected = dict(train=[],validation=[])
    # Interleave paired, connected, monotone, two-suit and rainbow boards.
    for split,n in (("train",16),("validation",8)):
        for i in range(n):
            for b in options:
                g = flop_class(b)
                if g in used or split_for(g)!=split:
                    continue
                r = sorted("23456789TJQKA".index(c) for c in b[::2])
                suits = len(set(b[1::2]))
                if (len(set(r))==2, len(set(r))==3 and max(r)-min(r)<=4,
                    suits==1, suits==2, suits==3, suits==2, suits==3, suits==3)[i%8]:
                    selected[split].append(b)
                    used.add(g)
                    break
            else:
                raise ValueError("Insufficient boards")
    return selected


def run(limit, lines, reference=False):
    exports = ROOT/"ranges.json"
    plan = ROOT/"boards.json"
    if not plan.exists():
        plan.write_text(json.dumps(choose(),indent=2))
    selected = json.loads(plan.read_text())
    boards = [b for j,v in enumerate(selected["validation"])
              for b in [*selected["train"][2*j:2*j+2],v]]
    if (len({flop_class(b) for b in boards})!=24 or any(split_for(flop_class(b))!=s
            for s in ("train","validation") for b in selected[s])):
        raise ValueError("Invalid pilot split")
    raw = json.dumps(ranges(),sort_keys=True)
    if exports.exists() and exports.read_text()!=raw:
        raise ValueError("Preflop changed")
    if not exports.exists():
        exports.write_text(raw)
    boards = [selected["validation"][0]] if reference else boards[:limit]
    with patch.object(pc,"LAB_FILE",exports),patch.dict(pc.LAB_KEYS,{k:k for k in LINES}):
        for line in lines:
            menu=menu_for(line)
            out = ROOT/("tight" if reference else "raw")/line/menu
            out.mkdir(exist_ok=True,parents=True)
            args = SimpleNamespace(pot_type=line,range_cutoff=.05,menu=menu,target=.25 if reference else .5,
                                   max_iter=3000,max_nodes=320,turn_cards=1,river_cards=1,port=3748,gpu_mem_mb=11500)
            with pc.writer_lock(out):
                pc.run(args,out,boards=boards)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit",type=int,default=24,choices=range(1,25))
    ap.add_argument("--line",choices=list(LINES))
    ap.add_argument("--reference",action="store_true")
    args=ap.parse_args()
    with pc.writer_lock(ROOT):
        if args.reference or args.line or args.limit<=3:
            run(args.limit,[args.line] if args.line else LINES,args.reference)
        else:
            for size in (3, 6, 12, 24):
                if (ROOT/"PAUSE").exists():
                    print("Paused")
                    break
                run(min(args.limit,size),LINES)
                if size>=args.limit:
                    break
