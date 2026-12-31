"""Compare the compact study replay with each public state from PokerKit."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from engine.hand import Hand, V1G
from engine.deal import make_deal


WEB = Path(__file__).resolve().parents[1]/"web"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Browser logic requires Node")


def study_frames(hands):
    app = (WEB/"app.js").read_text(encoding="utf8")
    pots = (WEB/"pots.js").read_text(encoding="utf8")
    functions = app[app.index("function reviewTimeline("):app.index("function priceQuestions(")]
    functions += pots[pots.index("function studyFrames("):pots.index("function validHand(")]
    script = functions + """
    const hands = JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(hands.map(studyFrames)));
    """
    result = subprocess.run(["node", "-e", script], input=json.dumps(hands), text=True,
                            capture_output=True, check=True, timeout=15)
    return json.loads(result.stdout)


@pytest.mark.parametrize("bank,count", [("pots.json",64), ("checkbacks.json",125)])
def test_every_public_frame(bank,count):
    hands = json.loads((WEB/bank).read_text())["items"]
    assert len(hands) == count
    public = [{k:h[k] for k in ("line","hole","board","seat")} for h in hands]
    for h, frames in zip(hands, study_frames(public), strict=True):
        game = Hand(make_deal(*map(int,h["key"].split(":"))),20000,V1G)
        assert len(frames) == len(h["line"])+1
        for i, frame in enumerate(frames):
            snap = game.snapshot(game.actor)
            assert frame == dict(street=snap.street, actor=game.actor, board=list(snap.board),
                                 stacks=list(snap.stacks), bets=list(snap.bets), pot=snap.pot,
                                 call=snap.bounds.call_add)
            if i < len(h["line"]):
                game.apply(h["line"][i][2])
        assert frames[-1]["pot"] == h["pot"]
        assert frames[-1]["call"] == h["call"]
        assert frames[-1]["actor"] == h["seat"]


def test_short_raise_only_allowed_all_in():
    hand = json.loads((WEB/"pots.json").read_text())["items"][0]
    prefix = [[0,1,"call"],[0,0,"check"],[1,0,"check"],[1,1,"check"],[2,0,"check"],[2,1,"check"]]
    def line(move):
        return dict(hand,seat=0,line=prefix+[[3,0,"bet:12000"],[3,1,move]])
    frames = study_frames([line("raise:19899"),line("allin:19900"),line("raise:19900")])
    assert frames[0] == frames[2] == []
    assert frames[1][-1]["call"] == 7900


@pytest.mark.parametrize("bank,betting", [("pots.json",False),("checkbacks.json",True)])
def test_browser_regenerates_original_exports(bank,betting):
    items=json.loads((WEB/bank).read_text(encoding="utf8"))["items"]
    expected=[item.pop("phh") for item in items]
    source=(WEB/"pots.js").read_text(encoding="utf8")
    script=source[source.index("function originalExport("):source.index("function validLibrary(")]
    script+="""
    const [items,free]=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(items.map(h=>originalExport(h,free))));
    """
    output=subprocess.run(["node","-e",script],input=json.dumps([items,betting]),
                          text=True,capture_output=True,check=True,timeout=15)
    assert json.loads(output.stdout)==expected

