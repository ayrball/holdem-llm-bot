"""Exact river comparisons from seven visible cards. No live match state."""
from collections import Counter
from functools import lru_cache
from itertools import combinations

from pokerkit import StandardHighHand

from engine.cards import CANONICAL_DECK, RANKS, card_id

# For equal categories, compare groups in this order. The first difference wins.
ORDER = {
    "High card": ("Top card", "Second card", "Third card", "Fourth card", "Fifth card"),
    "One pair": ("Pair", "First kicker", "Second kicker", "Third kicker"),
    "Two pair": ("Top pair", "Second pair", "Kicker"),
    "Three of a kind": ("Three of a kind", "First kicker", "Second kicker"),
    "Straight": ("Straight ending",),
    "Flush": ("Top card", "Second card", "Third card", "Fourth card", "Fifth card"),
    "Full house": ("Three of a kind", "Pair"),
    "Four of a kind": ("Four of a kind", "Kicker"),
    "Straight flush": ("Straight flush ending",),
}


def ranking(hand):
    """Order the best five by group size, then rank, including a low ace."""
    values = Counter(c.rank.value for c in hand.cards)
    order = sorted(values, key=lambda r:(values[r],RANKS.index(r)), reverse=True)
    if hand.entry.label.value in ("Straight","Straight flush") and order==list("A5432"):
        order.append(order.pop(0))
    return order


def difference(label, ours, other):
    for name,a,b in zip(ORDER[label],ours,other):
        if a != b:
            return name+" above "+{"T":"10","J":"jack","Q":"queen","K":"king","A":"ace"}.get(a,a)
    raise ValueError("Equal ranks cannot decide a winner")


def compare(hole, board):
    if (not isinstance(hole, list) or len(hole)!=2 or not isinstance(board, list) or len(board)!=5
            or not all(isinstance(c,str) and c in CANONICAL_DECK for c in hole+board)
            or len(set(hole+board))!=7):
        raise ValueError("Expected two cards and a complete board with no duplicates")
    rank, best, totals, reasons = _enumerate(tuple(sorted(hole)), tuple(sorted(board)))
    groups = [dict(rank=k,wins=w,ties=t,losses=l) for k,w,t,l in totals]
    wins = sum(row["wins"] for row in groups)
    ties = sum(row["ties"] for row in groups)
    losses = sum(row["losses"] for row in groups)
    if wins+ties+losses!=990:
        raise ValueError("Incomplete river enumeration")
    stronger = sorted(((k,l) for k,_,_,l in totals if l), key=lambda item:-item[1])
    rows = []
    for label,count in stronger:
        group = dict(rank=label, count=count)
        if label==rank:
            group["reasons"] = [dict(label=k,count=n) for k,n in reasons]
        rows.append(group)
    return dict(rank=rank, best=list(best), wins=wins, ties=ties, losses=losses, stronger=rows, groups=groups)


@lru_cache(maxsize=128)
def _enumerate(hole, board):
    unseen = [c for c in CANONICAL_DECK if c not in hole+board]
    shared = "".join(board)
    ours = StandardHighHand.from_game("".join(hole), shared)
    counts = {k:[0,0,0] for k in ORDER}
    reasons = Counter()
    ranks = ranking(ours)
    for a,b in combinations(unseen,2):
        other = StandardHighHand.from_game(a+b, shared)
        label = other.entry.label.value
        if ours > other:
            counts[label][0] += 1
        elif ours == other:
            counts[label][1] += 1
        else:
            counts[label][2] += 1
            if label==ours.entry.label.value:
                reasons[difference(label,ranks,ranking(other))] += 1
    best = tuple(sorted(map(repr,ours.cards), key=lambda c:(ranks.index(c[0]),-card_id(c))))
    totals = tuple((label,*values) for label,values in counts.items() if sum(values))
    return ours.entry.label.value, best, totals, tuple(reasons.most_common())
