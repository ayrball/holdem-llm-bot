"""Turn completed, synthetic river spots into offline review drills with PHH export."""
from pathlib import Path
from collections import defaultdict
import json
import random
import sys
from pokerkit import HandHistory,NoLimitTexasHoldem,StandardHighHand
from engine.hand import Hand,V1G,AUTOMATIONS
from engine.deal import make_deal
from eval.hunl_progress import settle
from eval.loss_audit import decisions

ROOT=Path(__file__).resolve().parents[1]
GAME=NoLimitTexasHoldem(AUTOMATIONS,True,0,(50,100),100)


def question(row,opponent):
    seat=row["seat"]
    line=row["actions"].split("/")
    last=decisions(row["actions"])[-1]
    if (last["street"]!=3 or last["actor"]!=seat or last["kind"] not in ("fold","call")
        or last["call"]<=0 or 2*last["prior"]+last["call"]<2000):
        return
    key=row["deal"]
    d=make_deal(*map(int,key.split(":")))
    g=Hand(d,20000,V1G)
    for a in line[:-1]:
        g.apply(a)
    s=g.snapshot(seat)
    if s.street!=3 or s.bounds.call_add!=last["call"] or g.actor!=seat:
        raise ValueError("Invalid river decision")
    outcomes={a:settle(key,seat,"/".join(line[:-1]+[a])) for a in ("fold","call")}
    g.apply(line[-1])
    if not g.over or g.payoffs()[seat]!=row["chips"] or outcomes[line[-1]]!=row["chips"]:
        raise ValueError("Reconstruction failed")
    phh=HandHistory.from_game_state(GAME,g.state).dumps()
    if list(HandHistory.loads(phh))[-1].stacks!=g.state.stacks:
        raise ValueError("PHH replay differs")
    def made(i):
        return StandardHighHand.from_game("".join(d.hole[i]),"".join(s.board)).entry.label.value
    return dict(key=key,opponent=opponent,seat=seat,hole=d.hole[seat],board=s.board,
                rival=d.hole[1-seat],ours=made(seat),theirs=made(1-seat),
                pot=s.pot,call=s.bounds.call_add,stacks=s.stacks,
                line=[[a.street,a.seat,a.token] for a in s.history],
                move=line[-1],outcomes=outcomes,phh=phh)


def build(arm="large"):
    items=[]
    for name in ("cfr","wiz"):
        piles=defaultdict(list)
        path=ROOT/"data/candidates/deep01"/arm/name
        for j in range(500):
            block=path/f"block{j:03d}.json"
            if not block.exists():
                break
            for h in json.loads(block.read_text())["rows"]:
                if h["actions"].split("/")[-1] not in ("call","fold"):
                    continue
                last=decisions(h["actions"])[-1]
                size=last["prior"]*2+last["call"]
                if size<2000 or last["street"]!=3 or last["actor"]!=h["seat"]:
                    continue
                group=(size>=5000,last["kind"])
                if len(piles[group])>=8:
                    continue
                drill=question(h,name)
                if drill:
                    piles[group].append(drill)
            if len(piles)==4 and min(map(len,piles.values()))>=8:
                break
        if len(piles)!=4 or min(map(len,piles.values()))<5:
            raise ValueError(f"Insufficient hands for {name}: {[(k,len(v)) for k,v in piles.items()]}")
        for v in piles.values():
            items.extend(v)
    random.Random(28119).shuffle(items)
    return dict(version=1,arm=arm,items=items)


if __name__=="__main__":
    data=build(*sys.argv[1:])
    path=ROOT/"web/pots.json"
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,separators=(",",":")),encoding="utf8")
    tmp.replace(path)
    print(len(data["items"]),"verified hands")
