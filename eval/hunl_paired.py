"""Local 200 BB duplicate matches. No training, deployment or remote game access."""
import argparse
from collections import Counter
from contextlib import closing
from unittest.mock import patch
from eval.cuda_equity import CudaEquity
import hashlib
import json
from pathlib import Path
import sqlite3
import time

import numpy as np
import torch

import riverlab
from engine.hand import Hand, V1G
from engine.menus import TreeState
from eval.hunl_rivals import ROOT, WIZ, CFR, Cfr, Wiz
from eval.matches import validation_deals
from learning import limp_train as lt
from oracle.clean_data import flop_class
from oracle.preflop_tree import PreflopTree

ARMS = ("original","pre_only","trained")
SEED = 831290717
BLOCK = 100
CHECKPOINTS = [lt.ROOT/"pilot24"/f"s{s}_b4096_bf0_ev1.pt" for s in (723,724,725)]


def live_features(s):
    """Replay only visible actions through the exact tree used for the labels."""
    pre = [h.token for h in s.history if h.street==0]
    line = next((l for l,tokens in lt.LINES.items() if tokens == pre),None)
    if not line or len(s.legal) not in (2,3):
        return None
    base = lt.POTS[line]
    state = TreeState.root(base,20000-base/2)
    menu = lt.solver_menu(line)
    path = []
    def advance(st,street):
        while st.street+1 < street:
            if st.terminal!="street_end":
                raise ValueError("Wrong street")
            st = st.next_street()
            path.append(dict(type="card",card=s.board[st.street+2]))
        return st
    for h in s.history[len(pre):]:
        state = advance(state,h.street)
        if state.terminal or state.to_act!=h.seat:
            return None
        actions = state.legal(menu)
        index = next((i for i,a in enumerate(actions) if a.token==h.token),None)
        if index is None:
            return None
        path.append(dict(type="action",index=index))
        state = state.apply(actions[index])
    state = advance(state,s.street)
    if state.terminal or state.to_act!=s.seat or abs(state.pot-s.pot)>1:
        return None
    actions = state.legal(menu)
    if tuple(a.token for a in actions)!=s.legal:
        return None
    # The shared training encoder appends nine labels. Strip all of them.
    hand = dict(combo="".join(s.hole_own),strategy=[0]*len(actions),evs=[0]*len(actions))
    node = dict(board=s.board,player=s.seat,pot=state.pot,put=state.put,path=path,
                actions=[dict(amount=a.to) for a in actions],hands=[hand])
    return lt.features(line,node)[0,:-9]


class Candidate:
    def __init__(self):
        self.tree = PreflopTree(lt.ROOT/"preflop/hu200bb_tree.json")
        self.models = []
        for path in CHECKPOINTS:
            weights = torch.load(path,map_location="cpu",weights_only=True)
            model = lt.st.network(weights["width"])
            model.load_state_dict(weights["state"])
            self.models.append(model.eval())

    @torch.inference_mode()
    def decide(self,s,arm):
        if arm!="original" and not s.street:
            tokens = [a.token for a in s.history]
            if not tokens or tokens[0]=="call":
                p = self.tree.strategy_for(tokens,s.hole_own,s.legal)
                if p and all(x is not None for x in p.values()) and abs(sum(p.values())-1)<1e-6:
                    return p,"new_preflop"
        if arm=="trained" and s.street:
            x = live_features(s)
            if x is not None:
                x = torch.from_numpy(x)
                mix = torch.stack([m(x)[:len(s.legal)].softmax(0) for m in self.models]).mean(0)
                return dict(zip(s.legal,mix.tolist(),strict=True)),"new_postflop"
        mix,source,_ = riverlab.decide(s)
        return mix,source


def play(deal,seat,arm,bot,rival,stream,number):
    game = Hand(deal,20000,V1G,action_key=f"hunl01/{deal.deal_key}/{seat}")
    sources = Counter()
    while not game.over:
        s = game.snapshot(game.actor)
        if game.actor==seat:
            mix,src = bot.decide(s,arm)
            action = riverlab.pick(mix,game.rng_u())
            if action not in s.legal:
                raise ValueError("Invalid Riverlab action")
        else:
            action,mode = rival.act(s,stream,number,game.rng_u())
            src = "opponent/"+mode
        sources[src] += 1
        game.apply(action)
    rival.finish(game.history,stream,1-seat,number)
    chips = game.payoffs()
    if sum(chips)!=0 or sum(game.state.stacks)!=40000:
        raise ValueError("Unbalanced deal")
    return chips[seat],game.canon_prefix(),json.dumps(sources,sort_keys=True)


def prepare(db,opponent,seed,count):
    paths = [*CHECKPOINTS,lt.ROOT/"preflop/hu200bb_tree.json",Path(__file__),
             Path(__file__).with_name("hunl_rivals.py"),Path(__file__).with_name("wiz_local.cjs"),
             Path(riverlab.__file__),lt.st.MODEL.with_name("portable.json.gz"),
             Path(lt.__file__),lt.ROOT/"boards.json"]
    meta = json.dumps(dict(version=1,opponent=opponent,seed=seed,count=count,wiz=WIZ,cfr=CFR,
                          block=BLOCK,hashes={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in paths}),
                      sort_keys=True)
    db.execute("CREATE TABLE IF NOT EXISTS settings(meta TEXT PRIMARY KEY)")
    db.execute("""CREATE TABLE IF NOT EXISTS hands(
        block INTEGER, deal TEXT, seat INTEGER, arm TEXT, chips INTEGER,
        actions TEXT, sources TEXT, PRIMARY KEY(deal,seat,arm)) WITHOUT ROWID""")
    previous = db.execute("SELECT meta FROM settings").fetchall()
    if previous and previous != [(meta,)]:
        raise RuntimeError("Settings changed. Use a fresh match directory.")
    if not previous:
        db.execute("INSERT INTO settings VALUES(?)",(meta,))
    db.commit()


def deals(seed,count,blocked):
    picked = 0
    for deal in validation_deals(seed,count*4):
        if flop_class("".join(deal.flop)) in blocked:
            continue
        yield deal
        picked += 1
        if picked==count:
            return
    raise RuntimeError("Insufficient eligible validation deals")


def report(db,out,opponent,count):
    result = dict(opponent=opponent,target_hands_per_arm=2*count,arms={},deltas={})
    data = {}
    for arm in ARMS:
        rows = db.execute("SELECT block,chips,sources FROM hands WHERE arm=? ORDER BY block,deal,seat",(arm,)).fetchall()
        chips = np.array([row[1] for row in rows])
        sources = Counter()
        blocks = Counter()
        for i,x,s in rows:
            blocks[i]+=x
            sources.update(json.loads(s))
        result["arms"][arm]=dict(hands=len(rows),wins=int((chips>0).sum()),ties=int((chips==0).sum()),
                                 losses=int((chips<0).sum()),bb100=float(chips.mean()),sources=dict(sources))
        data[arm]=np.array([blocks[b] for b in sorted(blocks)])/(BLOCK*2)
    for other in ("original","pre_only"):
        d = data["trained"]-data[other]
        ci = None
        if len(d)>=10:
            g = np.random.default_rng(725)
            ci = np.quantile(g.choice(d,(10000,len(d))).mean(1),[.025,.975]).tolist()
        result["deltas"]["trained_minus_"+other]=dict(bb100=float(d.mean()),block_ci95=ci)
    result["complete"]=all(a["hands"]==2*count for a in result["arms"].values())
    temp = out/"summary.tmp"
    temp.write_text(json.dumps(result,indent=2))
    temp.replace(out/"summary.json")
    return result


def run(opponent,name,count,seed):
    if not name.isalnum() or count<=0 or count%BLOCK:
        raise ValueError("Expected a positive multiple of 100 deals")
    torch.set_num_threads(1)
    out=ROOT/name/opponent
    out.mkdir(parents=True,exist_ok=True)
    excluded={flop_class(b) for boards in json.loads((lt.ROOT/"boards.json").read_text()).values() for b in boards}
    with lt.pc.writer_lock(out), closing(sqlite3.connect(out/"hands.sqlite")) as db:
        prepare(db,opponent,seed,count)
        bot=Candidate()
        print(time.ctime(),opponent,"loading",flush=True)
        gpu = CudaEquity()
        with (closing(Wiz() if opponent=="wiz" else Cfr()) as rival,
              patch.object(riverlab, "random_hand_equity",gpu.equity),
              patch.object(riverlab, "cannot_lose",gpu.cannot_lose)):
            print(time.ctime(),opponent,"ready",flush=True)
            iterator=deals(seed,count,excluded)
            for b in range(count//BLOCK):
                pack = [next(iterator) for _ in range(BLOCK)]
                if (out/"PAUSE").exists():
                    print("Paused",flush=True)
                    return
                old=db.execute("SELECT COUNT(*) FROM hands WHERE block=?",(b,)).fetchone()[0]
                if old==BLOCK*2*len(ARMS):
                    continue
                if old:
                    raise RuntimeError("Partial block")
                rival.reset()
                start=time.monotonic()
                with db:
                    for i,deal in enumerate(pack):
                        for leg in range(2):
                            seat=(leg+i)%2
                            for arm in ARMS:
                                row=play(deal,seat,arm,bot,rival,arm+str(leg),i+1)
                                db.execute("INSERT INTO hands VALUES(?,?,?,?,?,?,?)",(b,deal.deal_key,seat,arm,*row))
                r=report(db,out,opponent,count)
                print(time.ctime(),opponent,"block",b+1,"of",count//BLOCK,
                      "seconds",round(time.monotonic()-start,2),"BB/100",
                      {k:round(v["bb100"],2) for k,v in r["arms"].items()},
                      "specialist calls",r["arms"]["trained"]["sources"].get("new_postflop",0),flush=True)
        report(db,out,opponent,count)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opponent",choices=("wiz","cfr"))
    parser.add_argument("--name",default="pilot")
    parser.add_argument("--deals",type=int,default=5000)
    parser.add_argument("--seed",type=int,default=SEED)
    args=parser.parse_args()
    run(args.opponent,args.name,args.deals,args.seed)

