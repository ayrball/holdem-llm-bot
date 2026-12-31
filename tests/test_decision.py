"""Small extracts from both 9c5d3h GPU runs. These are regression data, not evaluation hands."""
import json
from pathlib import Path

import pytest

from engine.menus import V1G
from oracle.clean_data import clean_node, counters
from oracle.decision import compare, replay

ROWS = [json.loads(line) for line in (Path(__file__).parent / "fixtures/v1g.jsonl").read_text().splitlines()]
RUN = dict(pot=500, stack=19750, board="9c5d3h", menu="v1g", pot_type="srp200_lab",
           state="done", gpu=True, exploitability_pct_pot=0.5)
FLOP = {"9c", "5d", "3h"}


@pytest.mark.parametrize("record", ROWS)
def test_saved_solver_decision(record):
    state = replay(record, record["root_pot"], record["stack"], FLOP)
    clean = clean_node(dict(record, hands=[record["hand"]]), FLOP, counters())
    assert bool(clean) == (len(state.legal(V1G)) > 1)


def test_value_comparison():
    hand = ROWS[0]["hand"]
    node = dict(ROWS[0], hands=[hand])
    result = compare(node, hand, RUN, "bet:375")
    assert result["highest_ev"] == "check"
    assert result["estimated_gap_bb"] == pytest.approx((225.78027 - 112.216835) / 100)
    assert result["strategy"]["check"] == pytest.approx(.9978203)
    for bad in [dict(node, actions=node["actions"][::-1]), dict(node, hands=[]), dict(node, pot=501)]:
        with pytest.raises(ValueError):
            compare(bad, hand, RUN, "check")
    with pytest.raises(ValueError):
        compare(node, hand, RUN, "bet:376")
    with pytest.raises(ValueError):
        compare(node, hand, dict(RUN, state="stopped"), "check")


def test_no_grading_rounded_bets():
    row = next(r for r in ROWS if r["root_pot"] == 1750 and not r["path"])
    with pytest.raises(ValueError, match="fractional"):
        compare(dict(row, hands=[row["hand"]]), row["hand"],
                dict(RUN, pot=1750, stack=19125, pot_type="3bp200_lab"), "check")


def test_export_and_engine_share_the_same_menu():
    from oracle.gtopen_client import MENUS
    assert MENUS["v1g"] == V1G.gtopen_spot_sizes()
