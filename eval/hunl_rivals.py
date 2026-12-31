"""Adapters for pinned offline policies. Public state plus the acting hand only."""
import json
import subprocess
import sys
import types
from dataclasses import replace
from pathlib import Path

from engine.hand import STREET_NAMES

ROOT = Path(__file__).resolve().parents[1] / "data/validation/hunl01"
CFR = "ef0e3a41aee720a220520c10bb248740ae7a7154"
WIZ = "fafc298f8e0ee411a85f2c0da2debd00e2cfdb49"


def check(name, sha):
    repo = ROOT / name
    def git(*args):
        return subprocess.check_output(["git","-C",str(repo),*args],text=True).strip()
    if git("rev-parse","HEAD") != sha or git("status","--porcelain"):
        raise RuntimeError(f"Unexpected {name} revision or edits")


def token(s, act, amount=None):
    if act == "raise":
        b = s.bounds
        if type(amount) is not int or b.agg_min_to is None or not b.agg_min_to <= amount <= b.agg_max_to:
            raise ValueError(f"Bad wager {amount} at {s.bounds}")
        kind = "raise" if not s.street or s.bets[1-s.seat] else "bet"
        return f"{'allin' if amount == b.agg_max_to else kind}:{amount}"
    if act not in ("check","call","fold") or act not in s.legal:
        raise ValueError(f"Bad action {act} at {s.legal}")
    return act


def public(history):
    return [dict(seat=a.seat,phase=STREET_NAMES[a.street],amount=a.to,
                 action="raise" if ":" in a.token else a.token) for a in history]


class Wiz:
    def __init__(self):
        check("wiz",WIZ)
        self.proc = subprocess.Popen(["node",str(Path(__file__).with_name("wiz_local.cjs"))],
                                     text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        self.reset()

    def send(self, **kw):
        self.proc.stdin.write(json.dumps(kw)+"\n")
        self.proc.stdin.flush()
        reply = self.proc.stdout.readline()
        if not reply:
            raise RuntimeError("WizGTO exited")
        return json.loads(reply)

    def reset(self):
        if self.send(op="reset") != 1:
            raise RuntimeError("Reset failed")

    def act(self, s, key, number, u):
        b = s.bounds
        legal = [x for x in s.legal if ":" not in x]
        if b.agg_min_to is not None:
            legal.append("raise")
        state = dict(handNumber=number,yourSeat=s.seat,dealerSeat=1,
                     phase=STREET_NAMES[s.street],pot=s.pot,board=s.board,holeCards=s.hole_own,
                     yourStack=s.stacks[s.seat],toCall=b.call_add,minRaise=b.agg_min_to,
                     maxRaise=b.agg_max_to,validActions=legal,actionHistory=public(s.history))
        move,label,iters = self.send(op="act",key=key,state=state)
        return token(s,move["action"],move.get("amount")),label+(":short" if 0<iters<600 else "")

    def finish(self, history, key, seat, number):
        count = self.send(op="observe",key=key,seat=seat,result=dict(action_history=public(history)))
        if count != number:
            raise ValueError("Crossed opponent histories")

    def close(self):
        self.proc.stdin.close()
        self.proc.wait(timeout=10)


def setup_cfr():
    # Windows lacks the Unix training-only RAM profiler. Never invoke the trainer.
    if sys.platform == "win32":
        sys.modules.setdefault("resource",types.ModuleType("resource"))
    sys.path.insert(0,str(ROOT/"cfr"))
    sys.path.append(str(ROOT/"runtime"))


def cfr_view(s):
    from src.game.hand import Table, Hand
    from src.game.observation import BoardDealt, replay
    from src.game.types import Action, ActionKind
    # Replay the real wagers with filler cards, then reconstruct the observing
    # seat from public events. Neither future cards nor opponent cards enter here.
    table = Table(("BB","SB"),(20000,20000),button=1)
    hand = Hand.start(table,hand_id="match",seed=73)
    for h in s.history:
        if hand.actor != h.seat:
            raise ValueError("CFR actor disagreement")
        a = Action(ActionKind.RAISE,h.to) if ":" in h.token else Action(ActionKind(h.token))
        hand = hand.apply(a)
    events = []
    n = 0
    for event in hand.events:
        if isinstance(event,BoardDealt):
            k = len(event.cards)
            event = replace(event,cards=s.board[n:n+k])
            n += k
        events.append(event)
    v = replay(tuple(events),s.seat,s.hole_own)
    legal,b = v.legal_actions,s.bounds
    if (v.actor != s.seat or v.board != s.board or v.pot != s.pot or v.hole_cards != s.hole_own
            or tuple(p.stack for p in v.players)!=s.stacks or tuple(p.street_bet for p in v.players)!=s.bets
            or legal.call_amount!=b.call_add or legal.min_raise_to!=b.agg_min_to
            or legal.max_raise_to!=b.agg_max_to):
        raise ValueError(f"CFR engine disagreement {s.history} {legal} {b}")
    return v


class Cfr:
    def __init__(self):
        check("cfr",CFR)
        setup_cfr()
        from src.policies.hu200_release import load_policy
        version,self.model = load_policy(ROOT/"bundle")
        if version != "v0.5.5":
            raise ValueError(version)

    def act(self,s,key,number,u):
        menu,p,_,info = self.model.distribution_with_telemetry(cfr_view(s))
        if abs(sum(p)-1)>1e-6 or not all(0<=x<=1 for x in p):
            raise ValueError("Bad CFR distribution")
        for item,prob in zip(menu,p,strict=True):
            u -= prob
            if u < 0:
                break
        a = item.action
        return token(s,a.kind.value,a.raise_to),info["mode"]

    def reset(self):
        pass

    def finish(self,*args):
        pass

    def close(self):
        pass

