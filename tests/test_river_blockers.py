"""Independently count holdings after removing neither, either or both private cards."""
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
import shutil
import subprocess

from pokerkit import StandardHighHand
import pytest

from learning.river_review import compare


@pytest.mark.skipif(not shutil.which("node"), reason="Browser rules need Node")
def test_blocker_counts_and_combinations():
    rows = []
    for sample in (
        "Ah 3d Kh 8h 2h Jd 6s",  # Nine of 45 flushes need the ace of hearts.
        "As Ad Ac Ah 7d 6s 2c",  # One possible quad hand, both cards required.
        "Ks Qs 9s Ts Js 3h 2d",
        "5h 4d As 2h 3d 7c 9s",
        "4c 8c As Ks Qs Js Ts",
        "Kh 6h 7d 7c 7h 7s Ad",
        "As 8h 8d 6d 8s 6s Kd",
    ):
        cards = sample.split()
        rows.append([cards, compare(cards[:2], cards[2:])])
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    logic = "".join(source[source.index(a):source.index(b)] for a,b in (
        ("function showdownScores(", "function sameDeal("),
        ("function blockerRows(", "function setupBlockers("),
        ("async function verifyRiverGroups(", "async function openRiverPanel(")
    ))
    script = """
    (async()=>{
      const results=[];
      for (const [cards,response] of JSON.parse(require('fs').readFileSync(0,'utf8'))) {
        const groups=await verifyRiverGroups(response,cards);
        const rows=blockerRows(cards,groups);
        results.push([0,1,2,3].map(mask=>blockerView(rows,mask)));
      }
      console.log(JSON.stringify(results));
    })();
    """
    output = subprocess.run(["node","-e",logic+script], input=json.dumps(rows), text=True,
                            check=True, capture_output=True, timeout=15)
    actual = json.loads(output.stdout)
    deck = {r+s for r in "AKQJT98765432" for s in "shdc"}
    for (cards,_), views in zip(rows,actual,strict=True):
        board = cards[2:]
        by_hand = {pair:StandardHighHand.from_game("".join(pair),"".join(board)).entry.label.value
                   for pair in combinations(sorted(deck-set(board)),2)}
        base = Counter(by_hand.values())
        for mask, table in enumerate(views):
            held = {cards[i] for i in (0,1) if mask & (1<<i)}
            blocked = {pair:name for pair,name in by_hand.items() if held.intersection(pair)}
            assert len(blocked)==[0,46,46,91][mask]
            assert sum(row["out"] for row in table)==len(blocked)
            assert {row["rank"]:row["base"] for row in table}==dict(base)
            removed = Counter(blocked.values())
            for row in table:
                assert row["out"]==removed[row["rank"]]
                assert row["left"]==base[row["rank"]]-row["out"]
                seen = [tuple(sorted(b["pair"])) for b in row["blocked"]]
                assert sorted(seen)==sorted(k for k,v in blocked.items() if v==row["rank"])
    flush = next(r for r in actual[0][3] if r["rank"]=="Flush")
    assert (flush["base"],flush["out"],flush["left"])==(45,9,36)
    quads = next(r for r in actual[1][3] if r["rank"]=="Four of a kind")
    assert (quads["base"],quads["out"],quads["left"])==(1,1,0)

