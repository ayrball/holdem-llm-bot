"""Produce the river bet exercise from training hands only, preserving the test set."""
import json
from pathlib import Path
import random
from pokerkit import HandHistory, StandardHighHand

from engine.hand import Hand,V1G
from engine.deal import make_deal
from eval.hunl_progress import settle
from oracle.clean_data import flop_class,split_for
from scripts.pot_library import GAME

ROOT=Path(__file__).resolve().parents[1]
TRAIN=ROOT/"data/candidates/river_checkback01/train"
ASSET=ROOT/"web/checkbacks.json"


def exercise(row):
    if row["seat"]!=1:
        return None
    seed,index=map(int,row["deal"].split(":"))
    d=make_deal(seed,index)
    if seed not in range(3071000000,3071000012) or split_for(flop_class("".join(d.flop)))!="train":
        raise ValueError("Expected a training deal")
    game=Hand(d,20000,V1G)
    spot=None
    for token in row["actions"].split("/"):
        if game.street==3 and game.actor==1 and game.history[-1].token=="check" and token.startswith("bet:"):
            spot=game.snapshot(1)
        game.apply(token)
    if not game.over or game.payoffs()[1]!=row["chips"]:
        raise ValueError("Unexpected hand outcome")
    if not spot:
        return None
    line=[[a.street,a.seat,a.token] for a in spot.history]
    finish=[a.token for a in game.history[len(line):]]
    alt=Hand(d,20000,V1G)
    for step in spot.history:
        alt.apply(step.token)
    alt.apply("check")
    baseline=settle(d.deal_key,1,alt.canon_prefix())
    if not alt.over or alt.payoffs()[1]!=baseline:
        raise ValueError("Unverified check")
    phh=HandHistory.from_game_state(GAME,game.state).dumps()
    if list(HandHistory.loads(phh))[-1].stacks!=game.state.stacks:
        raise ValueError("Original replay mismatch")
    def made(seat):
        return StandardHighHand.from_game("".join(d.hole[seat]),"".join(spot.board)).entry.label.value
    return dict(key=d.deal_key,opponent="cfr",seat=1,hole=d.hole[1],rival=d.hole[0],board=spot.board,
                ours=made(1),theirs=made(0),line=line,stacks=spot.stacks,pot=spot.pot,call=0,
                bet=int(finish[0].split(":")[1]),finish=finish,phh=phh,
                outcomes=dict(bet=game.payoffs()[1],check=baseline))


def build():
    items=[]
    for i in range(12):
        batch=json.loads((TRAIN/f"block{i:02d}.json").read_text(encoding="utf8"))
        if batch["partition"]!="train" or len(batch["rows"])!=200:
            raise ValueError("Expected a complete training block")
        for row in batch["rows"]:
            if item:=exercise(row):
                items.append(item)
    if len(items)!=125 or len({h["key"] for h in items})!=len(items):
        raise ValueError("Expected all unique training bets")
    random.Random(3071000012).shuffle(items)
    return dict(version=1,items=items)


if __name__=="__main__":
    data=build()
    raw=json.dumps(data,separators=(",",":"))
    if ASSET.exists() and ASSET.read_text(encoding="utf8")!=raw:
        raise ValueError("Existing exercise file differs")
    if not ASSET.exists():
        ASSET.write_text(raw,encoding="utf8")
    print("Checked",len(data["items"]),"training decisions")

