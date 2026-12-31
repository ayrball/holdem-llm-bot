"""Learn from one opponent's public action history. No names, cards or payoff in profiles."""
from collections import Counter
import math

import torch
from torch import nn
from eval.loss_audit import decisions
from learning import cycle_policy as cp

# prior rate and number of pseudo-observations per opportunity
PRIORS={
    "voluntary":(.64,10),"pre_raise":(.36,10),"open":(.54,6),"limp":(.19,6),
    "threebet":(.17,6),"fold_open":(.34,6),"bet_flop":(.45,7),"bet_turn":(.45,7),
    "bet_river":(.40,7),"fold_bet":(.43,8),"raise_bet":(.12,8),
    "check_raise":(.12,6),"small":(.25,6),"sixty":(.25,6),"large":(.17,6),
    "barrel":(.48,6),"fold_raise":(.45,6),"in_position":(.5,6)
}


class Profile:
    def __init__(self):
        self.n=0
        self.hits=Counter()
        self.ops=Counter()

    def add(self,name,hit):
        self.hits[name]+=int(hit)
        self.ops[name]+=1

    def update(self,line,villain):
        if villain not in (0,1):
            raise ValueError("Invalid seat")
        vpip=pfr=False
        checks=set()
        aggression=set()
        trace=decisions(line)
        for i,(d,t) in enumerate(zip(trace,line.split("/"),strict=True)):
            if d["actor"]!=villain:
                continue
            street=d["street"]
            bet=":" in t
            fold=t=="fold"
            if street==0:
                vpip|=bet or t=="call"
                pfr|=bet
                if i==0:
                    self.add("open",bet)
                    self.add("limp",t=="call")
                if i==1 and trace[0]["kind"]=="raise":
                    self.add("threebet",bet)
                    self.add("fold_open",fold)
                continue
            if not d["call"]:
                self.add("bet_"+("","flop","turn","river")[street],bet)
                if villain:
                    self.add("in_position",bet)
                if street-1 in aggression:
                    self.add("barrel",bet)
            else:
                self.add("fold_bet",fold)
                self.add("raise_bet",bet)
                if street in checks:
                    self.add("check_raise",bet)
                if street in aggression:
                    self.add("fold_raise",fold)
            if t=="check":
                checks.add(street)
            if bet:
                aggression.add(street)
                if not d["call"]:
                    size=int(t.split(":")[1])/(2*d["prior"])
                    self.add("small",size<=.4)
                    self.add("sixty",abs(size-.6)<.002)
                    self.add("large",size>=.9)
        self.add("voluntary",vpip)
        self.add("pre_raise",pfr)
        self.n+=1

    def vector(self):
        return [3*(self.hits[k]-p*self.ops[k])/(self.ops[k]+mass)
                for k,(p,mass) in PRIORS.items()]


class Profiles:
    def reset(self):
        self.streams={}
        self.profile=None

    def start(self,key):
        if key not in self.streams:
            self.streams[key]=Profile()
        self.profile=self.streams[key]

    def observe(self,actions,seat):
        self.profile.update(actions,seat)


def inputs(s,options):
    x=cp.features(s,options)
    x[1:4]=[float(s.street==j) for j in (1,2,3)]
    return x


class Estimator(nn.Module):
    def __init__(self):
        super().__init__()
        self.shared=nn.Sequential(nn.Linear(cp.WIDTH+len(PRIORS),64),nn.SiLU(),
                                  nn.Linear(64,48),nn.SiLU(),nn.Linear(48,3))

    def forward(self,x):
        return self.shared(x)


class Adaptive(Profiles):
    def __init__(self,base,net):
        self.base=base
        self.model=net.cpu().eval()
        self.reset()

    @torch.inference_mode()
    def decide(self,s,arm):
        p,src=self.base.decide(s,arm)
        if not s.street or self.profile.n<4:
            return p,src
        opts=cp.choices(s)
        if not any(opts[1:]):
            return p,src
        x=inputs(s,opts)
        q=self.model(torch.tensor(x+self.profile.vector(),dtype=torch.float32)).tolist()
        group=cp.category(s) or "early_free"
        adj,_=cp.adjusted(s,p,opts,q,group)
        # Use evidence from completed hands only. Avoid abrupt changes in short matches.
        reliability=self.profile.n/(12+self.profile.n)
        mix={k:p.get(k,0.)+reliability*(adj.get(k,0.)-p.get(k,0.)) for k in dict.fromkeys([*p,*adj])}
        if not set(mix)<=set(s.legal) or abs(sum(mix.values())-1)>1e-5 or min(mix.values())<0:
            raise ValueError("Invalid adapted distribution")
        change=sum(abs(v-p.get(k,0.)) for k,v in mix.items())
        return mix,"adapt_"+group if change>.0001 else src


def restore(base,i):
    from eval.pattern_match import ROOT
    net=Estimator()
    net.load_state_dict(torch.load(ROOT/f"r{i}/model.pt",weights_only=True,map_location="cpu"))
    return Adaptive(base,net)

