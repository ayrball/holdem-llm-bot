"""Offline correction for raises, calls and river bets. Only Snapshot data at play time."""
from collections import Counter
import math

import torch
from torch import nn
from engine.hand import Hand,V1G
from eval.hunl_progress import settle,winner
from learning.price_model import bucket,encode
from learning.price_deals import training_deals
from oracle.clean_data import flop_class
import riverlab

WIDTH=21


def category(s):
    if not s.street:
        return None
    if s.bounds.call_add:
        if s.bets[s.seat]:
            return "vs_raise"
        return "river_facing" if s.street==3 else "early_facing"
    if s.street==3:
        return "river_free"
    return None


def choices(s):
    # Default comparison is folding when priced and checking otherwise.
    call=s.bounds.call_add
    base="fold" if call else "check"
    result=[base,"call" if call else None,None]
    for a in s.legal:
        if ":" in a and int(a.split(":")[1])-s.bets[s.seat]<=1.6*(s.pot+call):
            result[2]=a
            break
    return result


def features(s,options):
    raw=riverlab.random_hand_equity(*riverlab.equity_cards(s.hole_own,s.board))
    call=s.bounds.call_add
    if call:
        x=encode(s,raw)
    else:
        prior=[a.add/(a.pot_after-a.add) for a in s.history if a.street and
               a.seat!=s.seat and ":" in a.token]
        x=[math.log((raw+.003)/(1.003-raw)),0,0,1,0,0,0,
           any(abs(q-.6)<.002 for q in prior),min(3,len(prior))/2,0,
           math.log(s.pot/500)/3,s.seat,0]
    bet=options[2]
    risk=(int(bet.split(":")[1])-s.bets[s.seat])/(s.pot+call) if bet else 0
    return list(map(float,x+[raw,raw**2,bool(call),risk,bool(bet),
                  math.log1p(s.stacks[s.seat]/s.pot)/4,
                  len({c[0] for c in s.board})<len(s.board),
                  max(Counter(c[1] for c in s.board).values())>=3]))


class Correction(nn.Module):
    def __init__(self):
        super().__init__()
        self.net=nn.Sequential(nn.Linear(WIDTH,64),nn.SiLU(),nn.Linear(64,48),
                               nn.SiLU(),nn.Linear(48,3))

    def forward(self,x):
        return self.net(x)


def adjusted(s,prior,options,pred,group):
    call,aggr,win=pred
    if not all(map(math.isfinite,pred)):
        raise ValueError("Non-finite prediction")
    if s.street==3 and options[1]:
        # A closing call needs only showdown equity and the pot price.
        call=.5*call+.5*(1/(1+math.exp(-max(-40,min(40,win))))-
                         s.bounds.call_add/(s.pot+s.bounds.call_add))
    q={k:v for k,v in zip(options,[0.,call,aggr]) if k}
    if "fold" in q and s.street==3 and riverlab.cannot_lose(*riverlab.equity_cards(s.hole_own,s.board)):
        q.pop("fold")
        prior={k:v for k,v in prior.items() if k!="fold"}
        total=sum(prior.values())
        prior={k:v/total for k,v in prior.items()} if total else {"call":1.}
    best=max(q,key=q.get)
    gap=q[best]-sum(q.get(k,q[best])*p for k,p in prior.items())
    strength=min(.65 if s.street==3 else .42, max(0.,(gap-.012)*4))
    mix={k:p*(1-strength) for k,p in prior.items()}
    mix[best]=mix.get(best,0.)+strength
    if not set(mix)<=set(s.legal) or abs(sum(mix.values())-1)>1e-5:
        raise ValueError("Invalid policy")
    return mix,strength


class Challenger:
    def __init__(self,base,net):
        self.base=base
        self.net=net.cpu().eval()

    @torch.inference_mode()
    def decide(self,s,arm):
        prior,source=self.base.decide(s,arm)
        group=category(s)
        if not group:
            return prior,source
        options=choices(s)
        if not any(options[1:]):
            return prior,source
        pred=self.net(torch.tensor(features(s,options),dtype=torch.float32)).tolist()
        mix,strength=adjusted(s,prior,options,pred,group)
        return mix,"cycle_"+group if strength else source


def rollout(d,seat,bot,rival,key,number):
    def play(prefix=None,alt=None):
        g=Hand(d,20000,V1G,action_key="cycle01/"+d.deal_key)
        if prefix is not None:
            for h in prefix:
                g.apply(h.token)
            g.apply(alt)
        while not g.over:
            s=g.snapshot(g.actor)
            if s.seat==seat:
                p,_=bot.decide(s,"calibrated")
                token=riverlab.pick(p,g.rng_u())
                if token not in s.legal:
                    raise ValueError(token)
                if prefix is None and category(s):
                    spots.append((s,token))
            else:
                token,_=rival.act(s,key,number,g.rng_u())
            g.apply(token)
        chips=g.payoffs()[seat]
        if settle(d.deal_key,seat,g.canon_prefix())!=chips or sum(g.payoffs()):
            raise ValueError("Invalid settlement")
        return g,chips

    spots=[]
    actual,chips=play()
    samples=[]
    # Follow the same deal through each available alternative before observing the real result.
    for s,taken in spots:
        options=choices(s)
        if not any(options[1:]):
            continue
        returns=[None if a is None else chips if a==taken else play(s.history,a)[1] for a in options]
        samples.append(dict(group=category(s),prefix="/".join(h.token for h in s.history),
                            features=features(s,options),scale=s.pot+s.bounds.call_add,
                            taken=taken,options=options,returns=returns))
    rival.finish(actual.history,key,1-seat,number)
    return dict(deal=d.deal_key,seat=seat,split=key,actions=actual.canon_prefix(),chips=chips,
                win=(1+winner(d.deal_key)*(1-2*seat))/2 if samples else None,samples=samples)


def collect(seed,bot,rival,count=100):
    rival.reset()
    counts=Counter()
    rows=[]
    for i,d in enumerate(training_deals(seed,count)):
        key=bucket(flop_class("".join(d.flop)))
        counts[key]+=1
        rows.append(rollout(d,i%2,bot,rival,key,counts[key]))
    return rows
