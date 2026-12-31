"""The backup rule compares a hand with random cards. A review must never show its numbers as advice."""
from pathlib import Path
import re
import shutil

import pytest

from engine.deal import make_deal
from engine.hand import Hand, V1G
from riverlab import Match, cannot_lose
from tests.browser_math import run_js

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Browser logic needs Node")
APP = Path(__file__).resolve().parents[1]/"web/app.js"


RATED = {"Preflop Lab", "Preflop Lab 2 BB", "Strategy model", "Half-pot estimate", "Menu", "Hidden hand"}


def displayed(views):
    app = APP.read_text(encoding="utf8")
    cut = lambda a, b: app[app.index(a):app.index(b)]
    logic = cut("const esc =", "const page =")
    logic += cut("function targetsWager(", "function hiddenReviewReason(")
    logic += cut("function endedByFold(", "function startReplay(")
    logic += cut("function priceDigits(", "function customPrice(")
    logic += cut("function notesAligned(", "function setupBotChoice(")
    logic += cut("const ratedSources=", "function showReview(")
    return run_js(logic + """
      console.log(JSON.stringify(testInput.map(h=>{
        const frames=reviewTimeline(h), aligned=notesAligned(h,frames);
        return h.review.map((item,i)=>({...displayNote(item,aligned?frames[i]:null,item.seat===h.seat,true),
          choice:Boolean(aligned && botMix(item,frames[i],h)),call:aligned?frames[i].call:null}));
      })));""", views)


def finished_hands():
    """Limped pots and odd raises leave the solved menu, so the backup rule plays them."""
    lines = [["call"], ["raise:317"], ["raise:250", "call", "bet:333"]]
    for n in range(48):
        game = Match(n % 2, Hand(make_deal(202612310300, n), 20000, V1G, action_key=str(n)))
        plan = iter(lines[n % 3])
        game.step()
        while not game.hand.over:
            passive = next(t for t in game.hand.legal() if t in ("check", "call"))
            try:
                game.step(next(plan, passive))
            except ValueError:  # The bot changed the line. Reach a showdown anyway.
                game.step(passive)
        yield game.view()


def test_backup_rule_numbers_never_reach_a_review():
    views = list(finished_hands())
    seen = {"you": 0, "bot": 0, "solver": 0}
    for view, notes in zip(views, displayed(views), strict=True):
        for raw, note in zip(view["review"], notes, strict=True):
            if raw["source"] != "Equity fallback":
                assert raw["source"] in RATED  # A new source needs a decision about its numbers.
                assert note["source"] == raw["source"]
                seen["solver"] += bool(raw["mix"]) and note["mix"] == raw["mix"]
                continue
            hero = raw["seat"] == view["seat"]
            seen["you" if hero else "bot"] += 1
            assert note["mix"] is None and not note["choice"]
            assert note["source"] == ("Not graded" if hero else "Backup rule")
            assert ("Not graded." in note["text"]) == hero
            assert not re.search(r"random|showdown equity|of the time|fallback", note["text"])
            # The price of a call is arithmetic. It is the only percentage left.
            assert note["text"].count("%") == bool(note["call"])
    assert min(seen.values()) > 10


def test_old_saves_and_damaged_text():
    view = next(v for v in finished_hands() if any(
        r["source"] == "Equity fallback" and r["seat"] == v["seat"] for r in v["review"]))
    i = next(i for i, r in enumerate(view["review"])
             if r["source"] == "Equity fallback" and r["seat"] == view["seat"])

    def note(**fields):
        rows = list(view["review"])
        rows[i] = dict(rows[i], **fields)
        return displayed([dict(view, review=rows)])[0][i]

    assert "<img" not in note(reason="<img src=x onerror=alert(1)> 62% of the time.")["text"]
    assert "62" not in note(reason="One pair. You should call 62% of the time.")["text"]
    assert note(reason=None)["text"].startswith("Not graded.")
    text = note(reason="Flush. Custom size. No grade. This is 2 chips above the nearest menu size of 75. Bet 97.3%.")["text"]
    assert text.startswith("Flush. Not graded.") and "2 chips above the nearest menu size of 75." in text
    assert "97.3" not in text


def test_missing_or_unknown_labels_hide_every_rate():
    view = next(v for v in finished_hands() if any(r["source"] == "Equity fallback" for r in v["review"]))
    for label in (None, "", "Equity fallbak", "equity fallback", "constructor", 7, ["Strategy model"]):
        rows = [dict(r, source=label) if r["source"] == "Equity fallback" else r for r in view["review"]]
        missing = [{k: v for k, v in r.items() if k != "source" or v is not None} for r in rows]
        for raw, note in zip(rows, displayed([dict(view, review=missing)])[0], strict=True):
            if raw["source"] == label:
                assert note["mix"] is None and not note["choice"]
                assert note["source"] in ("Not graded", "Unknown")
                assert not re.search(r"random|showdown equity|of the time|fallback", note["text"])


def test_a_hand_that_cannot_lose_keeps_that_fact():
    assert cannot_lose(("As", "Ks"), ("Qs", "Js", "Ts", "2d", "3c"))
    view = next(finished_hands())
    row = dict(view["review"][0], source="Equity fallback", seat=view["seat"],
               reason="Straight flush. x. No possible opponent hand can win outright. The bot replaces folds with calls.")
    text = displayed([dict(view, review=[row])])[0][0]["text"]
    assert text.startswith("Straight flush.") and "No possible opponent hand can win outright." in text
