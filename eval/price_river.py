"""Isolate calibration at previous Riverlab river decisions using identical fold/call rules."""
import json
import sqlite3
from pathlib import Path
from collections import Counter
import torch

import riverlab
from eval.price_test import Assessment, ROOT, encode, CudaEquity
from eval.hunl_progress import ROOT as PILOT, winner
from eval.loss_audit import decisions
from engine.deal import make_deal
from engine.hand import Hand,V1G


@torch.inference_mode()
def audit(opp,bot,gpu):
    db=PILOT/opp/"hands.sqlite"
    results=Counter()
    cases=[]
    with sqlite3.connect(db.resolve().as_uri()+"?mode=ro",uri=True) as conn:
        rows=conn.execute("SELECT deal,seat,chips,actions FROM hands WHERE arm='trained' ORDER BY deal,seat")
        for key,seat,chips,actions in rows:
            path=decisions(actions)
            spot=next((i for i,x in enumerate(path) if x["actor"]==seat and x["street"]==3 and x["call"]>0),None)
            if spot is None:
                continue
            d=make_deal(*map(int,key.split(":")))
            g=Hand(d,20000,V1G)
            tokens=actions.split("/")
            for action in tokens[:spot]:
                g.apply(action)
            s=g.snapshot(seat)
            if s.seat!=g.actor or s.street!=3 or s.bounds.call_add!=path[spot]["call"]:
                raise ValueError("Mismatched action")
            if len(s.legal)==1:
                continue
            # Use the actual route, including half-pot and solver-trained decisions.
            _,source=bot.decide(s,"prior")
            if source!="Equity fallback":
                continue
            raw=gpu.equity(*riverlab.equity_cards(s.hole_own,s.board))
            eq=float(bot.cal(torch.tensor(encode(s,raw),dtype=torch.float32)).sigmoid())
            call=s.bounds.call_add
            price=call/(s.pot+call)
            showdown=winner(key)*(1-2*seat)
            value=s.pot if showdown>0 else -call if showdown<0 else (s.pot-call)//2
            fold_vs_call=eq<price<=raw
            results.update(eligible=1,raw_calls=int(raw>=price),new_calls=int(eq>=price),
                           raw_chips=value if raw>=price else 0,new_chips=value if eq>=price else 0,
                           avoided_losing_calls=int(fold_vs_call and showdown<0),
                           missed_winning_calls=int(fold_vs_call and showdown>0))
            if fold_vs_call and tokens[spot]=="call":
                cases.append(dict(key=key,seat=seat,hole=s.hole_own,board=s.board,history=tokens[:spot],
                              pot=s.pot,call=call,price=price,raw=raw,calibrated=eq,call_value=value))
    return dict(summary=results,examples=sorted(cases,key=lambda x:x["call_value"])[:5])


if __name__=="__main__":
    from unittest.mock import patch
    torch.set_num_threads(1)
    gpu=CudaEquity()
    bot=Assessment()
    with (patch.object(riverlab,"random_hand_equity",gpu.equity),
          patch.object(riverlab,"cannot_lose",gpu.cannot_lose)):
        results={k:audit(k,bot,gpu) for k in ("cfr","wiz")}
    (ROOT/"river.json").write_text(json.dumps(results,indent=2))
    for opp,values in results.items():
        print(opp,values["summary"],values["examples"][:1])

