"""Preflop Lab charts for each supported heads-up line."""
from functools import lru_cache
from riverlab import PREFLOP


@lru_cache(maxsize=1)
def charts():
    ranks = "AKQJT98765432"
    charts = []

    def visit(path, history):
        node = PREFLOP.node(path)
        if node is None:
            return
        actions = node.tokens()
        matrix = {}
        for i, first in enumerate(ranks):
            for j, second in enumerate(ranks):
                combo = (first+"s",second+("s" if i<j else "h"))
                label = first+second if i==j else (first+second+"s" if i<j else second+first+"o")
                matrix[label] = PREFLOP.strategy(path,combo)
        charts.append(dict(position=node.actor_pos,history=history,actions=actions,
                           aggregate=[a["freq"] for a in node.actions],matrix=matrix))
        for index, action in enumerate(actions):
            visit(path+(index,),history+[action])

    visit((),[])
    return charts
