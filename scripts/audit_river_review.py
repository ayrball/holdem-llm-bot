"""Compare the Riverlab river review with a separate five-card evaluator."""
from collections import Counter
from itertools import combinations
import json
from pathlib import Path

from engine.cards import CANONICAL_DECK
from eval.hunl_progress import rank
from learning import drills
from learning.river_review import compare

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("High card", "One pair", "Two pair", "Three of a kind", "Straight",
         "Flush", "Full house", "Four of a kind", "Straight flush")


def reason(score,index):
    """Use the independent evaluator's ordered ranks, including a five-high straight."""
    digits=("Top card","Second card","Third card","Fourth card","Fifth card")
    fields=(digits,("Pair","First kicker","Second kicker","Third kicker"),
            ("Top pair","Second pair","Kicker"),("Three of a kind","First kicker","Second kicker"),
            ("Straight ending",),digits,("Three of a kind","Pair"),("Four of a kind","Kicker"),
            ("Straight flush ending",))
    rank=score[index]
    card={11:"jack",12:"queen",13:"king",14:"ace"}.get(rank,str(rank))
    return f"{fields[score[0]][index-1]} above {card}"


def check(spot):
    board = tuple(spot["board"])
    hole = tuple(spot["hole"])
    visible = set(hole+board)
    result = compare(list(hole),list(board))
    def score(pair):
        return max(map(rank,combinations(tuple(pair)+board,5)))
    hero = score(hole)
    if (result["rank"]!=NAMES[hero[0]] or len(result["best"])!=5 or len(set(result["best"]))!=5 or
            not set(result["best"])<=visible or rank(result["best"])!=hero):
        raise ValueError("Best five cards differ")
    groups = {name:[0,0,0] for name in NAMES}
    reasons = Counter()
    for pair in combinations(set(CANONICAL_DECK)-visible,2):
        other = score(pair)
        label = NAMES[other[0]]
        groups[label][0 if hero>other else 1 if hero==other else 2]+=1
        if other>hero and other[0]==hero[0]:
            # Independent evaluator uses the first element for the category.
            j = next(i for i,(a,b) in enumerate(zip(hero,other)) if a!=b)
            reasons[reason(hero,j)]+=1
    counts = [dict(rank=k,wins=w,ties=t,losses=l) for k,(w,t,l) in groups.items() if w+t+l]
    if result["groups"]!=counts:
        raise ValueError("Opponent classes differ")
    for field in ("wins","ties","losses"):
        if result[field]!=sum(g[field] for g in counts):
            raise ValueError("Overall river counts differ")
    stronger=result["stronger"]
    expected={g["rank"]:g["losses"] for g in counts if g["losses"]}
    if len(stronger)!=len(expected) or {g["rank"]:g["count"] for g in stronger}!=expected:
        raise ValueError("Stronger hand counts differ")
    for item in stronger:
        if item["rank"]!=result["rank"]:
            if "reasons" in item:
                raise ValueError("Unexpected tie-break reason")
            continue
        details=item.get("reasons",[])
        if len(details)!=len(reasons) or {r["label"]:r["count"] for r in details}!=reasons:
            raise ValueError("Tie-break labels or counts differ")
    if "rival" in spot:
        if (len(spot["rival"])!=2 or len(set(spot["rival"])-visible)!=2 or
                not set(spot["rival"]).issubset(CANONICAL_DECK)):
            raise ValueError("Invalid recorded opponent cards")
        opposing = score(spot["rival"])
        value = spot["outcomes"]["call" if spot["call"] else "check"]
        if (result["rank"]!=spot["ours"] or NAMES[opposing[0]]!=spot["theirs"] or
                (value>0)-(value<0)!=(hero>opposing)-(hero<opposing)):
            raise ValueError("Recorded showdown differs")
    return result["rank"]


def audit():
    inputs = {}
    for name in ("pots", "checkbacks"):
        inputs[name] = json.loads((ROOT/"web"/(name+".json")).read_text(encoding="utf8"))["items"]
    inputs["practice"] = [drills.drill(k) for k,r in drills._bank().items() if r["street"]==3]
    checked = 0
    for group,items in inputs.items():
        for i,spot in enumerate(items):
            if any((folder/"PAUSE").exists() for folder in (ROOT,ROOT/"data",ROOT/"data/candidates")):
                raise SystemExit("Paused")
            try:
                check(spot)
            except ValueError as error:
                raise ValueError(f"{group} question {i+1}: {error}") from error
            checked+=1
            if checked%50==0:
                print(checked,"questions verified",flush=True)
        print(group,len(items),"passed",flush=True)
    print(checked,"questions,",990*checked,"opponent comparisons passed")


if __name__=="__main__":
    audit()
