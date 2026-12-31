"""A/B challenge on fresh paired deals against the frozen release and local WizGTO."""
import hashlib
import sys
import json
from contextlib import closing
from unittest.mock import patch
import numpy as np
import torch
from engine.hand import V1G
from eval.hunl_paired import Candidate, Cfr, Wiz, deals, lt, play, CudaEquity, riverlab, flop_class
from eval.hunl_progress import settle
from learning.price_model import ROOT,MODEL,Calibrator,VERSION,FEATURES,encode

SEED=761820413
BLOCK=100
N={"cfr":50,"wiz":10}
ARMS=("prior","calibrated")


def response(s,equity):
    """Use price and calibrated checkdown equity for a priced fallback only."""
    price=s.bounds.call_add/(s.pot+s.bounds.call_add)
    margin=(.06,.04,0)[s.street-1]
    fold=max(.01,min(.99,.50-6*(equity-price-margin)))
    if s.street==3 and riverlab.cannot_lose(*riverlab.equity_cards(s.hole_own,s.board)):
        fold=0.
    aggressive=next((a for a in s.legal if ":" in a),None)
    rate=0.
    if aggressive:
        risk=(int(aggressive.split(":")[1])-s.bets[s.seat])/s.pot
        threshold=.90 if risk>2 else .72
        rate=min(.86,max(0.,(equity-threshold)*4))
    result={"call":(1-fold)*(1-rate),"fold":fold}
    if aggressive:
        result[aggressive]=(1-fold)*rate
    return result


class Assessment(Candidate):
    def __init__(self):
        super().__init__()
        saved=torch.load(MODEL,weights_only=True,map_location="cpu")
        if saved["version"]!=VERSION or saved["features"]!=FEATURES:
            raise ValueError("Schema mismatch")
        self.cal=Calibrator()
        self.cal.load_state_dict(saved["state"])
        self.cal.eval()

    @torch.inference_mode()
    def decide(self,s,arm):
        p,k=super().decide(s,"trained")
        if arm!="calibrated" or not s.street or not s.bounds.call_add or k!="Equity fallback":
            return p,k
        raw=riverlab.random_hand_equity(*riverlab.equity_cards(s.hole_own,s.board))
        eq=float(self.cal(torch.tensor(encode(s,raw),dtype=torch.float32)).sigmoid())
        if not 0<=eq<=1:
            raise ValueError("Bad network estimate")
        return response(s,eq),"price_model"


def test_shard(opp,index,step):
    torch.set_num_threads(1)
    gpu=CudaEquity()
    bot=Assessment()
    out=ROOT/("paired_"+opp)
    out.mkdir(exist_ok=True)
    fingerprint=hashlib.sha256(MODEL.read_bytes()+open(__file__,"rb").read()).hexdigest()
    blocked={flop_class(b) for boards in json.loads((lt.ROOT/"boards.json").read_text()).values() for b in boards}
    print("loading",opp,index,flush=True)
    with (closing(Wiz() if opp=="wiz" else Cfr()) as rival,
          patch.object(riverlab,"random_hand_equity",gpu.equity),
          patch.object(riverlab,"cannot_lose",gpu.cannot_lose)):
        print("ready",flush=True)
        for b in range(index,N[opp],step):
            path=out/f"block{b:03d}.json"
            if path.exists():
                if json.loads(path.read_text())["fingerprint"]!=fingerprint:
                    raise ValueError("Mixed benchmark")
                continue
            if (ROOT/"PAUSE").exists():
                return
            rival.reset()
            batch=[]
            for i,d in enumerate(deals(SEED+b,BLOCK,blocked)):
                for leg in range(2):
                    seat=(leg+i)%2
                    for arm in ARMS:
                        chips,actions,sources=play(d,seat,arm,bot,rival,arm+str(leg),i+1)
                        if settle(d.deal_key,seat,actions)!=chips:
                            raise ValueError("Bad payoff")
                        batch.append(dict(deal=d.deal_key,seat=seat,arm=arm,chips=chips,
                                          actions=actions,sources=json.loads(sources)))
            temp=path.with_suffix(".tmp")
            temp.write_text(json.dumps(dict(rows=batch,fingerprint=fingerprint)))
            temp.replace(path)
            print(b,"verified",len(batch),flush=True)


if __name__=="__main__":
    test_shard(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))

