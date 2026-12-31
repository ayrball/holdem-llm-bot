"""A postflop policy restricted to pots of at least ten big blinds after calling."""
import math
import torch
from torch import nn
from learning import patterns as pat,cycle_policy as cp
from eval.deep_match import ROOT

MIN_POT=1000
BIG_POT=2000
WIDTH=cp.WIDTH+len(pat.PRIORS)+10


def extra(line,seat,scale):
    # Reconstruct only public wagers, including actual amounts outside our betting menu.
    bets=[100,50]
    paid=bets.copy()
    actor=1
    street=0
    first=True
    raisers=[]
    pressure=0.
    opened=0
    checkraise=False
    checked=False
    for t in line.split("/"):
        call=bets[1-actor]-bets[actor]
        if ":" in t:
            amount=int(t.split(":")[1])
            add=amount-bets[actor]
            if not street:
                opened+=1
            elif actor!=seat:
                pressure=min(2.,(add-call)/(sum(paid)+call))
                raisers.append(street)
                checkraise|=checked
        else:
            add=call
            if actor!=seat and t=="check":
                checked=True
        paid[actor]+=add
        bets[actor]+=add
        if ":" not in t and not first:
            first=True
            bets=[0,0]
            street+=1
            actor=0
            checked=False
        else:
            first=False
            actor=1-actor
    if actor!=seat or sum(paid)+bets[1-seat]-bets[seat]!=scale:
        raise ValueError("Decision prefix does not match call price")
    return [min(opened,3)/3,opened>=2,pressure,checkraise,len(set(raisers))/3,
            len(raisers)>len(set(raisers)),street-1 in raisers,street in raisers,
            math.log(scale/1000)/3,scale>=BIG_POT]


def encode(x,profile,line,seat,scale):
    return x+profile+list(map(float,extra(line,seat,scale)))


class Net(nn.Module):
    def __init__(self):
        super().__init__()
        self.layers=nn.Sequential(nn.Linear(WIDTH,64),nn.SiLU(),nn.Linear(64,48),
                                  nn.SiLU(),nn.Linear(48,3))

    def forward(self,x):
        return self.layers(x)


class Specialist:
    def __init__(self,base,net):
        self.base=base
        self.net=net.cpu().eval()

    @property
    def profile(self):
        return self.base.profile

    def reset(self):
        self.base.reset()

    def start(self,key):
        self.base.start(key)

    def observe(self,line,seat):
        self.base.observe(line,seat)

    @torch.inference_mode()
    def decide(self,s,arm):
        p,src=self.base.decide(s,arm)
        scale=s.pot+s.bounds.call_add
        if not s.street or scale<MIN_POT or self.profile.n<4:
            return p,src
        opts=cp.choices(s)
        if not any(opts[1:]):
            return p,src
        x=encode(pat.inputs(s,opts),self.profile.vector(),"/".join(h.token for h in s.history),
                 s.seat,scale)
        call,aggr,logit=self.net(torch.tensor(x,dtype=torch.float32)).tolist()
        if not all(map(math.isfinite,(call,aggr,logit))):
            raise ValueError("Invalid large-pot prediction")
        # On the river, or when the call closes the action, use showdown equity directly.
        if opts[1] and (s.street==3 or not opts[2] and s.stacks[s.seat]==s.bounds.call_add):
            equity=1/(1+math.exp(-max(-35,min(35,logit))))
            call=equity-s.bounds.call_add/scale
        group=cp.category(s) or "early_free"
        q,weight=cp.adjusted(s,p,opts,[call,aggr,logit],group)
        if not weight:
            return p,src
        amount=.85 if scale>=BIG_POT else .55
        mix={k:(1-amount)*p.get(k,0.)+amount*q.get(k,0.) for k in dict.fromkeys([*p,*q])}
        if min(mix.values())<0 or abs(sum(mix.values())-1)>1e-5 or not set(mix)<=set(s.legal):
            raise ValueError("Invalid large-pot strategy")
        return mix,"large_"+group


def restore(base,i):
    net=Net()
    net.load_state_dict(torch.load(ROOT/f"model{i}.pt",map_location="cpu",weights_only=True))
    return Specialist(base,net)
