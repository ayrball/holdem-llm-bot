"""Reading solved flops: suit renaming, tree walking and spots the library does not hold."""
import gzip
import json

import pytest

from engine.cards import card_id, combo_index
from oracle.flop_library import FlopLibrary
from oracle.pfs_client import SolverError

BOARD, SRP = "Ks7h2d", ("raise:250", "call")


def row(combo, strategy=None, evs=None, reach=0.5, ev=300.0):
    r = {"combo": combo, "weight": 1.0, "reach": reach, "valid": 10.0, "eq": 0.6, "ev": ev}
    return r | {"strategy": strategy, "evs": evs} if strategy else r


def step(i):
    return {"type": "action", "index": i}


@pytest.fixture
def library(tmp_path):
    d = tmp_path / "srp200_lab" / "v1g"
    d.mkdir(parents=True)
    acts = [{"label": "", "kind": "check", "amount": 0}, {"label": "", "kind": "bet", "amount": 375}]
    faced = [{"label": "", "kind": "fold", "amount": 0}, {"label": "", "kind": "call", "amount": 375},
             {"label": "", "kind": "raise", "amount": 937.5}]
    recs = [
        {"path": [], "street": 1, "board": ["Ks", "7h", "2d"], "pot": 500, "put": [250, 250], "player": 0, "actions": acts,
         "hands": [row("AsKh", [0.25, 0.75], [300, 400]), row("7s7d", [1, 0], [900, 800], reach=0.25, ev=900.0)], "opp_hands": [row("QsJs")]},
        {"path": [step(1)], "street": 1, "board": ["Ks", "7h", "2d"], "pot": 875, "put": [625, 250], "player": 1, "actions": faced,
         "hands": [row("QsJs", [0.5, 0.5, 0], [0, 20, None])], "opp_hands": [row("AsKh")]},
        {"path": [step(0), step(0), {"type": "card", "card": "2c"}], "street": 2, "board": [], "pot": 500, "put": [0, 0],
         "player": 0, "actions": acts, "hands": [], "opp_hands": []}]
    with gzip.open(d / f"{BOARD}.jsonl.gz", "wt", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in recs)
    good = {"board": BOARD, "dump_file": f"{BOARD}.jsonl.gz", "state": "done", "exploitability_pct_pot": 0.4}
    rows = [good, good | {"board": "AsKsQs", "dump_file": "missing.gz"}, good | {"board": "9s8h2d", "state": "stopped"}]
    (d / "manifest.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n", encoding="utf-8")
    return FlopLibrary(tmp_path)


def test_reads_a_dealt_flop_in_other_suits_and_order(library):
    assert len(library) == 1                                             # the missing and unfinished ones are skipped
    # s->h, h->c, d->s, and so c->d
    solve = library.find(("2s", "Kh", "7c"), SRP, ("Kc", "Ah"), 0)
    root = solve.node()
    assert root.actions == ("check", "bet:375") and root.board == "2sKh7c"
    hv = root.hand(("Ah", "Kc"))
    assert hv.freqs == (0.25, 0.75) and hv.evs == (300, 400)
    assert root.strategy(1)[combo_index(card_id("Ah"), card_id("Kc"))] == 0.75
    assert root.range(1)[combo_index(card_id("Qh"), card_id("Jh"))] == 0.5
    assert root.average(0, "ev") == pytest.approx((0.5 * 300 + 0.25 * 900) / 0.75)      # weighted by reach
    after = solve.node(("bet:375",))
    assert after.player == 1 and after.actions == ("fold", "call", "raise:938")
    assert after.hand(("Qh", "Jh")).freqs == (0.5, 0.5, 0)
    assert after.hand(("Qh", "Jh")).evs == (0, 20, 0)                    # chips already in the pot are not added back


def test_picks_up_flops_added_while_running(library):
    manifest = library.root / "srp200_lab" / "v1g" / "manifest.jsonl"
    row = {"board": "QsQh2d", "dump_file": f"{BOARD}.jsonl.gz", "state": "done", "exploitability_pct_pot": 0.4}
    with manifest.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row)[:30])                                    # caught in the middle of a write
        f.flush()
        library.find(("As", "Kh", "3d"), SRP, ("Ac", "Kd"), 0)
        assert len(library) == 1
        f.write(json.dumps(row)[30:] + "\n")
    library.find(("As", "Kh", "3d"), SRP, ("Ac", "Kd"), 0)
    assert len(library) == 2


def test_the_single_raised_menu_only_drops_the_big_blinds_lead():
    from oracle.gtopen_client import MENUS
    full, used = MENUS["v1g"], MENUS["v1g_nolead"]
    assert used["oop"][0] == full["oop"][0] | {"bet": ""}
    assert used["oop"][1:] == full["oop"][1:] and {k: v for k, v in used.items() if k != "oop"} == {k: v for k, v in full.items() if k != "oop"}


def test_spots_it_does_not_hold(library):
    suited = ("Ks", "7s", "2d")
    assert library.find(suited, SRP, ("As", "Kh"), 0) is None            # another suit pattern
    assert library.find(("Ks", "7h", "2d"), ("raise:300", "call"), ("As", "Kh"), 0) is None
    assert library.find(("Ks", "7h", "2d"), SRP, ("3c", "4c"), 0) is None    # a hand outside the solved range
    solve = library.find(("Ks", "7h", "2d"), SRP, ("As", "Kh"), 0)
    for line in (("bet:200",), ("check", "check"), ("check", "bet:375")):
        with pytest.raises(SolverError):
            solve.node(line)
