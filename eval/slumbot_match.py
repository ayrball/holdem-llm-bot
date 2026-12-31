"""Anonymous practice hands against Slumbot. Never log session identifiers."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random
import time

from engine.cards import CANONICAL_DECK
from engine.deal import Deal
from engine.hand import Hand
from engine.menus import V1G
from eval.slumbot_client import HOST, SlumbotSession, parse_action
from learning.portable import WEIGHTS
from oracle.precompute import sha256
from riverlab import decide, pick


def snapshot(response):
    seat = response["client_pos"]
    public = response["board"]
    own = response["hole_cards"]
    action = response["action"]
    visible = own + public
    if (seat not in (0, 1) or len(own) != 2 or len(public) not in (0,3,4,5)
            or len(set(visible)) != len(visible) or not set(visible) <= set(CANONICAL_DECK)):
        raise ValueError("Invalid public input")
    # The engine requires a complete deck. Placeholders never reach decide().
    unseen = [c for c in CANONICAL_DECK if c not in visible]
    holes = own + unseen[:2] if seat == 0 else unseen[:2] + own
    hand = Hand(Deal("practice", tuple(holes + public + unseen[2:])), 20000, V1G)
    parsed = parse_action(action, seat)
    if parsed.street != (len(public)-2 if public else 0):
        raise ValueError("Street mismatch")
    for raw in parsed.tokens:
        if raw.startswith("b"):
            total = int(raw[1:])
            kind = "raise" if hand.street == 0 or hand.bounds().call_add else "bet"
            if total == hand.bounds().agg_max_to:
                kind = "allin"
            token = f"{kind}:{total}"
        else:
            token = {"k":"check", "c":"call", "f":"fold"}[raw]
        hand.apply(token)
    s = hand.snapshot(seat)
    if (hand.over or hand.actor != seat or list(s.board) != public or list(s.hole_own) != own
            or s.bounds.call_add != parsed.to_call or s.stacks[seat] != parsed.client_stack
            or s.stacks[1-seat] != parsed.bot_stack):
        raise ValueError("Inconsistent public action replay")
    return s


def move(token):
    return "b"+token.split(":")[1] if ":" in token else {"check":"k","call":"c","fold":"f"}[token]


class ServiceError(RuntimeError):
    def __init__(self, response):
        self.status = response.status_code
        self.retry_after = response.headers.get("Retry-After")
        super().__init__(f"Slumbot HTTP {self.status}")


class SingleRequest(SlumbotSession):
    def _post(self, path, data):
        # Repeating an uncertain write could deal twice or play two actions.
        r = self.s.post(f"{HOST}/api/{path}", json=data, timeout=self.timeout, allow_redirects=False)
        if r.status_code != 200:
            raise ServiceError(r)
        result = r.json()
        if "error_msg" in result:
            raise RuntimeError("Slumbot rejected a request")
        return result


def play_one(session, rng):
    resp = session.new_hand()
    seat = resp["client_pos"]
    sources = Counter()
    while "winnings" not in resp:
        if resp["client_pos"] != seat or sources.total() >= 64:
            raise ValueError("Unexpected session state")
        s = snapshot(resp)
        mix, source, _ = decide(s)
        token = pick(mix, rng.random())
        if token not in s.legal:
            raise ValueError("Illegal token")
        sources[source] += 1
        resp = session.act(move(token))
    chips = resp["winnings"]
    if type(chips) is not int or abs(chips) > 20000:
        raise ValueError("Unexpected result")
    return dict(seat=seat, chips=chips, sources=sources, action=resp["action"])


def play(hands, destination, seed):
    if hands < 1:
        raise ValueError("Positive hand count required")
    digest = sha256(WEIGHTS)
    rng = random.Random(seed)
    session = SingleRequest(timeout=15)
    total = 0
    with session.s, destination.open("x") as out:
        for i in range(hands):
            row = play_one(session, rng)
            total += row["chips"]
            out.write(json.dumps(dict(index=i, seed=seed, weights=digest, **row))+"\n")
            out.flush()
            print(i+1, "hands, net chips", total, flush=True)
            time.sleep(.3)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--hands", type=int, default=10)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--seed", type=int, default=18071)
    args = p.parse_args()
    play(args.hands, args.out, args.seed)
