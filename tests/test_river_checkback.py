from collections import Counter

import pytest
from tests.research import require_match_runtime

require_match_runtime(module=True)

from engine.deal import make_deal
from engine.hand import Hand,V1G
from eval import river_checkback as rb


def test_partitions():
    groups=[]
    for split in rb.SEEDS:
        deals=rb.pack(split,0)
        assert len({d.deal_key for d in deals})==100
        group={rb.cm.flop_class("".join(d.flop)) for d in deals}
        assert all(rb.cm.split_for(g)==split for g in group)
        groups.append(group)
    assert not groups[0]&groups[1]


def test_closing_move():
    deal=make_deal(3070000023,0)
    game=Hand(deal,20000,V1G)
    for token in ("call","check","check","check","check","check","check"):
        game.apply(token)
    bet=next(t for t in game.snapshot(1).legal if t.startswith("bet:"))
    game.apply(bet)
    game.apply("fold")
    row=dict(seat=1,deal=deal.deal_key,actions=game.canon_prefix(),chips=game.payoffs()[1])
    result=rb.compare(row,deal)
    assert result["pot"]==200 and result["response"]=="fold"
    assert result["change"] in (0,100,200)
    assert rb.compare(dict(row,seat=0),deal) is None
    assert rb.compare(dict(row,actions=row["actions"].rsplit("/",2)[0]+"/check"),deal) is None
    assert rb.compare(dict(row,actions="allin:20000/call"),deal) is None


def test_signed_changes_and_empty_blocks():
    blocks=[Counter() for _ in range(rb.BLOCKS)]
    blocks[0].update(gain=-500,small_gain=-500,small=1,bets=1,**{"raise":1})
    blocks[1].update(gain=100,big_gain=100,big=1,bets=1,fold=1)
    report=rb.summarize(blocks)
    assert report["gains"]["gain"]["chips"]==-400
    assert report["gains"]["gain"]["bb100"]==pytest.approx(-400/1200)
    with pytest.raises(ValueError):
        rb.summarize(blocks[:-1])

