"""Exercise one-chip all-ins with fresh validation deals and old saved notes."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from engine.deal import make_deal
from engine.hand import Hand
from engine.menus import V1G
from oracle.clean_data import flop_class, split_for
from riverlab import explain
from serve import review_frequency


def examples():
    for i in range(1000):
        deal = make_deal(202612292205, i)
        if split_for(flop_class("".join(deal.flop))) == "validation":
            yield deal


def test_completed_prices_do_not_round_to_free_or_change_strategy():
    deals = examples()
    for street in (1, 2, 3):
        for cost in (1, 2, 19, 39, 40, 7999, 8000):
            game = Hand(next(deals), 20000, V1G)
            for move in [f"raise:{20000-cost}", "call"] + ["check"] * (2*street-2) + [f"allin:{cost}"]:
                game.apply(move)
            snap = game.snapshot(game.actor)
            assert (snap.street, snap.bounds.call_add, snap.pot) == (street, cost, 40000-cost)
            mix = {"call": .99999, "fold": .00001}
            note = explain(snap, "call", mix, "Strategy model", "Example.")
            reason = note["reason"]
            row = review_frequency(note)
            expected = f"{cost/400:.4f}" if cost < 40 or cost == 7999 else f"{cost/400:.2f}"
            assert f"without future bets is {expected}%." in row["reason"]
            assert ">99.9%" in row["reason"]
            assert note["reason"] == reason and row["mix"] == mix
            assert review_frequency(row) == row
            assert f"is {expected}%." in review_frequency(dict(note, mix={}))["reason"]


@pytest.mark.skipif(not shutil.which("node"), reason="Requires Node")
def test_old_saved_call_prices_and_size_comparisons():
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = "const esc=s=>s.replaceAll('<','&lt;'),number=String;"
    script += source[source.index("function priceDigits("):source.index("function compareSizes(")]
    script += """
    const note='<b> Calling costs 1 into 39999. Break-even equity without future bets is 0.0%.';
    console.log(JSON.stringify([
      reviewReason(note,{call:1,pot:39999}),
      reviewReason(note,{call:1,pot:39997}),
      reviewReason(note,null),
      callOdds(1,1,39999,'Small bet'),bluffPrice(1,0,39998),
      customPrice({action:'raise:19999',custom:{total:19999,call:2,pot:39996}}),
      priceDigits(100*7999/40000),priceDigits(100*8000/40000),priceDigits(100/3)
    ]));
    """
    output = subprocess.run(["node","-e",script],text=True,check=True,capture_output=True,timeout=10)
    old, wrong, missing, odds, bluff, custom, *thresholds = json.loads(output.stdout)
    assert "&lt;b>" in old and "0.0025%" in old
    assert "0.0%" in wrong == missing
    assert "0.0025%" in odds and "0.0025%" in bluff and "0.0050%" in custom
    assert thresholds == ["19.9975","20.00","33.33"]
