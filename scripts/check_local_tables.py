"""Exercise the local API on fresh hands. Run from the root with python -m scripts.check_local_tables."""
import argparse
from collections import Counter
from itertools import combinations
from fractions import Fraction
from functools import lru_cache
import json
import re
from urllib.request import Request, urlopen

from eval.hunl_progress import rank
from scripts.local_test_server import test_server as private_server


def play(url, body):
    req = Request(url+"api/play", data=json.dumps(body).encode(), headers={"Content-Type":"application/json"})
    with urlopen(req,timeout=30) as response:
        return json.load(response)


def limits(street,actor,paid,bets,minimum):
    """Return passive moves and the legal interval for a street total."""
    call=bets[1-actor]-bets[actor]
    passive=("fold","call") if call else ("check",)
    if paid[1-actor]==20000:
        return passive,None,None,None
    high=20000-paid[actor]+bets[actor]
    low=min(high,bets[1-actor]+minimum)
    return passive,low,high,"raise" if street==0 or call else "bet"


def check_move(token, bounds):
    passive,low,high,kind=bounds
    if token in passive:
        return None
    action,sep,amount=token.partition(":")
    assert sep and amount.isascii() and amount.isdecimal() and low is not None, token
    total=int(amount)
    assert str(total)==amount and low<=total<=high, token
    assert action==("allin" if total==high else kind), token
    return total


def check_menu(view,bounds):
    passive,low,high,_=bounds
    menu=view["legal"]
    assert (view["min_to"],view["max_to"])==(low,high)
    assert list(menu[:len(passive)])==list(passive)
    sizes=[check_move(token,bounds) for token in menu[len(passive):]]
    assert None not in sizes and sizes==sorted(set(sizes))


def audit(view):
    """Recompute the ledger and showdown using only fields available to the player."""
    assert "action_key" not in view and "deal_key" not in view
    own = view["seat"]
    assert type(own) is int and own in (0,1)
    cards=[*view["hole"],*view["board"],*view["villain"]]
    assert len(view["hole"])==2 and len(set(cards))==len(cards)
    assert all(len(c)==2 and c[0] in "23456789TJQKA" and c[1] in "cdhs" for c in cards)
    paid = [100,50]
    bets = paid.copy()
    street,actor,minimum = 0,1,100
    first,done = True,False
    decisions=[]
    for action in view["history"]:
        assert not done and action["seat"]==actor and action["street"]==street
        bounds=limits(street,actor,paid,bets,minimum)
        add,token = action["add"],action["token"]
        check_move(token,bounds)
        call = bets[1-actor]-bets[actor]
        assert type(add) is int and 0<=add<=20000-paid[actor] and call>=0
        decisions.append((bounds,sum(paid)+add,add-call))
        if token=="fold":
            assert call and not add
            done=True
            continue
        if token in ("check","call"):
            assert add==call and (token=="call")==bool(call)
        else:
            shove = paid[actor]+add==20000
            kind = "allin" if shove else "raise" if street==0 or call else "bet"
            assert token==f"{kind}:{bets[actor]+add}"
            assert add>call and (shove or add-call>=minimum)
            minimum=add-call
        paid[actor]+=add
        bets[actor]+=add
        if token in ("check","call") and not first:
            assert paid[0]==paid[1]
            done=street==3 or paid[actor]==20000
            street,actor,minimum,first,bets=street+1,0,100,True,[0,0]
        else:
            first,actor=False,1-actor
    assert done==view["over"]
    if not view["over"]:
        assert view["street"]==street and own==actor and view["bets"]==bets
        assert len(view["board"])==(0,3,4,5)[street]
        assert view["pot"] == sum(paid)
        assert view["call_add"] == paid[1-own]-paid[own]
        assert view["stacks"] == [20000-x for x in paid]
        assert not view["villain"] and not view["review"] and not view["showdown"]
        check_menu(view,limits(street,actor,paid,bets,minimum))
        return
    assert not view["legal"] and view["call_add"]==0 and list(view["bets"])==[0,0]
    assert view["min_to"] is None and view["max_to"] is None
    assert view["pot"] == 2*min(paid)
    assert view["returned"] == max(paid)-min(paid)
    assert view["returned_to"] == (paid.index(max(paid)) if view["returned"] else None)
    last = view["history"][-1]
    if last["token"] == "fold":
        assert view["street"]==street and len(view["board"])==(0,3,4,5)[street]
        assert not view["villain"] and not view["showdown"]
        result = -1 if own == last["seat"] else 1
    else:
        assert paid[0] == paid[1] and len(view["board"]) == 5 and len(view["villain"]) == 2
        assert view["street"]==3
        hero, other = [max(map(rank,combinations(h+view["board"],5))) for h in (view["hole"],view["villain"])]
        result = (hero>other)-(hero<other)
    assert view["profit"] == result*min(paid)
    assert view["stacks"][own] == 20000+view["profit"] and sum(view["stacks"]) == 40000
    for move, note, (bounds,pot,reply) in zip(view["history"],view["review"],decisions,strict=True):
        for token in note["mix"]:
            check_move(token,bounds)
        size=note.get("sizing")
        _,low,high,_=bounds
        if move["seat"]==own and ":" in move["token"] and low!=high:
            assert size and (size["low"],size["high"])==(low,high)
            assert size["total"]==int(move["token"].split(":")[1])
            assert (size["pot"],size["call"])==(pot,reply)
            assert bool(note.get("custom"))==(size["total"] not in size["menu"])
            assert size["menu"]==sorted(set(size["menu"]))
            assert all(low<=x<=high for x in size["menu"])
        else:
            assert size is None
        if custom:=note.get("custom"):
            assert reply>0 and (custom["pot"],custom["call"])==(pot,reply)
            assert custom["total"]==int(move["token"].split(":")[1])
            assert custom["equity"]==reply/(pot+reply)
            if size:
                targets=[x for x in size["menu"] if (x==high)==(size["total"]==high)]
                assert custom["nearest"]==min(targets,key=lambda x:abs(x-size["total"]),default=None)
        assert (move["seat"],move["street"],move["token"]) == (note["seat"],note["street"],note["action"])
        if last["token"] == "fold" and note["seat"] != own:
            assert note["source"] == "Hidden hand" and not note["mix"]
        else:
            assert all(0 <= p <= 1 for p in note["mix"].values())
            assert abs(sum(note["mix"].values())-1) < 1e-5


HAND_NAMES = ("High card", "One pair", "Two pair", "Three of a kind", "Straight", "Flush",
              "Full house", "Four of a kind", "Straight flush")
HAND_LABEL = re.compile(r"(?:^|\. )(" + "|".join(HAND_NAMES) + r")\.")
PRICE = re.compile(r"Calling costs (\d+) into (\d+)\. Break-even equity without future bets is (\d+\.\d+)%\.")
RATE = re.compile(r"uses this action ([<>]?\d+(?:\.\d+)?)% of the time\.")


def made(cards):
    return HAND_NAMES[max(map(rank, combinations(cards, 5)))[0]]


@lru_cache(maxsize=64)
def river_counts(visible):
    # Use the original information set. The other player's cards were still unknown.
    assert len(visible) == len(set(visible)) == 7
    deck = [r+s for r in "23456789TJQKA" for s in "cdhs" if r+s not in visible]
    own = max(map(rank, combinations(visible, 5)))
    wins = ties = losses = 0
    for pair in combinations(deck, 2):
        other = max(map(rank, combinations(visible[2:]+pair, 5)))
        wins += own > other
        ties += own == other
        losses += own < other
    assert wins+ties+losses == 990
    return wins, ties, losses


def audit_river_claims(visible, call, note):
    text = note["reason"]
    fallback = note["source"] == "Equity fallback"
    protected = "No possible opponent hand can win outright." in text
    if not fallback and not protected and not call:
        return
    wins, ties, losses = river_counts(tuple(visible))
    if fallback:
        estimate = (2*wins+ties)/1980
        sentence = f"Showdown equity is {estimate:.1%} across all 990 possible opponent hands, weighted equally."
        assert text.count("Showdown equity is ") == 1 and sentence in text, "Wrong river equity"
    if protected:
        assert call and not losses, "Unjustified river protection"
        assert note["mix"].get("call",0)>0, "Missing protected call"
    if call and not losses:
        assert not note["mix"].get("fold",0), "Strategy folds a hand that cannot lose"


def audit_explanations(view):
    """Verify public sentences against the cards and chips visible at that move."""
    assert view["over"]
    paid = [100, 50]
    folded = view["history"][-1]["token"] == "fold"
    board = list(view["board"])
    if not folded:
        a, b = [made(list(view[k])+board).lower() for k in ("hole","villain")]
        assert view["showdown"] == f"You held {a}. Your opponent held {b}.", "Wrong showdown labels"
    for move, note in zip(view["history"], view["review"], strict=True):
        actor = move["seat"]
        bot = actor != view["seat"]
        pot, call = sum(paid), paid[1-actor]-paid[actor]
        paid[actor] += move["add"]
        text = note["reason"]
        if bot and folded:
            assert text == "No showdown. The opponent's cards and private strategy stay hidden.", "Private bot note"
            continue
        street = move["street"]
        visible = list(view["villain" if bot else "hole"]) + board[:(0,3,4,5)[street]]
        assert HAND_LABEL.findall(text) == ([made(visible)] if street else []), "Wrong hand at decision"
        if street == 3:
            audit_river_claims(visible, call, note)
        else:
            assert "No possible opponent hand" not in text and "Showdown equity is " not in text, "Premature river claim"
        prices = PRICE.findall(text)
        assert len(prices) == int(call>0) == text.count("Calling costs "), "Missing or extra call price"
        if call:
            chips, before, percent = prices[0]
            assert (int(chips),int(before)) == (call,pot), "Wrong call or pot"
            # Accept either roundoff direction at exact half steps.
            digits = len(percent.split(".")[1])
            exact = Fraction(100*call, pot+call)
            expected_digits = 4 if exact < Fraction("0.1") or Fraction("19.995") <= exact < 20 else 2
            assert digits == expected_digits, "Wrong price precision"
            rounded = Fraction(percent)
            assert rounded > 0 and abs(rounded-exact) <= Fraction(1,2*10**digits), "Wrong break-even price"
        mix = note["mix"]
        p = mix.get(move["token"])
        if bot:
            assert p is not None and p>0, "Bot played a move absent from its strategy"
        rates = RATE.findall(text)
        expected = p is not None and len(mix)>1 and not note.get("custom")
        assert len(rates) == int(expected) == text.count("uses this action "), "Missing or extra frequency"
        if expected:
            if 0 < p < .001:
                assert rates == ["<0.1"], "Rare move shown as impossible"
            elif .999 < p < 1:
                assert rates == [">99.9"], "Likely move shown as certain"
            elif .0495 <= p < .05:
                assert rates == ["<5"], "Move crosses review threshold"
            else:
                assert rates == [f"{int(1000*p+.5)/10:g}"], "Wrong move frequency"


def check_transition(previous,action,current):
    """A legal reply can be internally consistent and still belong to a different deal."""
    assert not previous["over"]
    for key in ("id","seat","hole"):
        assert current[key]==previous[key], f"Changed {key}"
    assert current["seq"]==previous["seq"]+1
    assert current["board"][:len(previous["board"])]==previous["board"], "Changed public cards"
    n=len(previous["history"])
    assert current["history"][:n]==previous["history"], "Changed earlier moves"
    tail=current["history"][n:]
    assert tail and tail[0]["token"]==action, "Different action"
    assert tail[0]["seat"]==previous["seat"] and tail[0]["street"]==previous["street"]
    assert all(m["seat"]!=previous["seat"] for m in tail[1:]), "Extra player move"


def exercise(url, first=None, seat=1):
    view = play(url,{"seat":seat})
    assert view["seat"]==seat
    audit(view)
    first_move = True
    menus = {}
    while not view["over"]:
        action = first if first_move and first is not None else "call" if view["call_add"] else "check"
        body = dict(id=view["id"],seq=view["seq"],action=action)
        if ":" in action and view["min_to"]!=view["max_to"]:
            menus[len(view["history"])]=[int(t.split(":")[1]) for t in view["legal"] if ":" in t]
        previous,view = view,play(url,body)
        audit(view)
        check_transition(previous,action,view)
        assert play(url,{"resume":view["id"]}) == view, "Resume changed a hand"
        assert play(url,body) == view, "Retry changed a completed action"
        first_move = False
    audit_explanations(view)
    for i,menu in menus.items():
        assert view["review"][i]["sizing"]["menu"]==menu, "Review changed available sizes"
    return view


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--exe", help="Dated build in dist")
    mode.add_argument("--source-only", action="store_true", help="Exercise an isolated fallback copy")
    args=parser.parse_args()
    with private_server(args.exe,source_only=args.source_only) as (url, name):
        sources = Counter()
        hands = 0
        for opening in ("fold","raise:317","allin:20000","raise:200"):
            v = exercise(url,opening)
            hands += 1
            if opening=="raise:317":
                assert v["review"][0]["custom"]["call"] == 217
                assert v["review"][0]["sizing"]["total"] == 317
        # Use both seats. A preflop fold can prevent a postflop decision.
        required="Equity fallback" if args.source_only else "Strategy model"
        for i in range(24):
            v = exercise(url,seat=0) if i%2 else exercise(url,"raise:250")
            hands += 1
            sources.update(n["source"] for n in v["review"] if n["seat"]!=v["seat"] and n["street"]>0)
            if sources[required] and hands>=12:
                break
        assert sources[required], f"No {required} postflop decision at showdown"
        if args.source_only:
            assert not sources["Strategy model"]
        print(name, hands, "verified hands in both seats,",sources[required],required,"postflop decisions")


if __name__ == "__main__":
    main()

