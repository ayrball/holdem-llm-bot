"""Exercise the live controller with 500 duplicate pairs. This is a reliability test."""
from collections import Counter
import json
from pathlib import Path
from statistics import mean, stdev

from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from learning.strategy import ready
from riverlab import Match


def run(pairs=500):
    values = []
    counts = Counter()
    for i in range(pairs):
        score = 0
        deal = make_deal(187, i)
        for seat in (0, 1):
            game = Match(seat, Hand(deal,20000,V1G,action_key=f"script-{i}-{seat}"))
            game.step()
            while not game.hand.over:
                legal = game.hand.legal()
                token = "check" if "check" in legal else "call"
                # Alternate passive and fixed-sizing opponents across deal pairs.
                if i%2 and not game.hand._facing() and len(legal)>1:
                    token = legal[1]
                elif i%2 and not game.hand.history:
                    token = "raise:250"
                game.step(token)
                assert game.seq < 32
            v = game.view()
            assert sum(v["stacks"]) == 40000 and sum(game.hand.payoffs())==0
            assert len(v["review"]) == len(v["history"])
            counts.update(r["source"] for r in game.notes if r["seat"]!=seat)
            score -= v["profit"]
        values.append(score/2)
    return dict(hands=2*pairs, pairs=pairs, trained=ready(), decisions=counts,
                bot_bb_per_100=mean(values), approximate_95_half_width=1.96*stdev(values)/pairs**.5)


if __name__=="__main__":
    report = run()
    print(report)
    Path("data/models/controller.json").write_text(json.dumps(report,indent=2))
