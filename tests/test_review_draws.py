"""Check the review example against the game sampler, including exact boundaries."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from riverlab import pick


@pytest.mark.skipif(not shutil.which("node"), reason="Requires Node")
def test_review_draw_examples_match_sampler():
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = source[source.index("function examplePick("):source.index("function botChoice(")] + """
    const rows=JSON.parse(require('fs').readFileSync(0,'utf8'));
    console.log(JSON.stringify(rows.map(([entries,draws])=>draws.map(u=>examplePick(entries,u)))));
    """
    rng = random.Random(202612292209)
    mixes = [
        {"fold":0,"call":.5,"allin:19900":.5},
        {"check":.75,"bet:200":.2499999},
        {"bet:200":.499999,"check":.499999},
        {"fold":1e-10,"call":1-1e-10},
        {"check":1,"bet:500":0},
    ]
    for _ in range(100):
        weights = [rng.randrange(0,1000) for _ in range(4)]
        moves = ["call","fold","raise:900","allin:15000"]
        rng.shuffle(moves)
        mixes.append({move:w/sum(weights) for move,w in zip(moves,weights,strict=True)})
    rows = []
    expected = []
    for mix in mixes:
        draws = [0, .5, .9999999999999999, *[rng.random() for _ in range(50)]]
        total = 0
        for prob in mix.values():
            total += prob
            if total < 1:
                draws.append(total)
        rows.append([list(mix.items()),draws])
        expected.append([pick(mix,draw) for draw in draws])
    result = subprocess.run(["node","-e",script],input=json.dumps(rows),capture_output=True,
                            text=True,check=True,timeout=10)
    assert json.loads(result.stdout)==expected

@pytest.mark.skipif(not shutil.which("node"), reason="Requires Node")
def test_bot_move_filter_follows_actual_wager_and_seat():
    from engine.deal import make_deal
    from engine.hand import Hand
    from engine.menus import V1G
    from oracle.clean_data import flop_class, split_for
    from riverlab import Match

    rng = random.Random(202612292221)
    hands, expected = [], []
    plays = (
        ("raise:300", "call", "check", "bet:400", "raise:2400", "call",
         "bet:500", "call", "check", "allin:16800", "call"),
        ("raise:19999", "call", "allin:1", "call"),
        ("call", "check", "bet:600", "call", "check", "bet:1000", "fold"),
        ("raise:250", "call", "bet:500", "call", "check", "check", "bet:3000", "call"),
    )
    for n in range(1000):
        deal = make_deal(202612292221, n)
        if split_for(flop_class("".join(deal.flop))) != "validation":
            continue
        game = Hand(deal, 20000, V1G)
        moves = plays[(len(hands)//2)%len(plays)]
        notes, decisions = [], [[], []]
        for i, move in enumerate(moves):
            s = game.snapshot(game.actor)
            other = next(a for a in s.legal if a != move)
            prob = rng.choice([.0001, .04999, .05, .25, .5, .75, 1.])
            # Rates from the backup rule are not a strategy. The filter must skip them.
            source = rng.choice(["Strategy model", "Preflop Lab", "Equity fallback"])
            notes.append(dict(street=s.street, seat=s.seat, action=move, source=source,
                              reason="Fixture", mix={move:prob, other:1-prob}))
            game.apply(move)
            if prob < 1 and moves[-1] != "fold" and source != "Equity fallback":
                response = None
                if not game.over and game.snapshot(game.actor).bounds.call_add:
                    response = i+1
                decisions[1-s.seat].append((i, prob, s.street, response))
        for seat in range(2):
            hands.append(Match(seat, game, notes).view())
            expected.append(decisions[seat])
        if len(hands)==48:
            break
    assert len(hands)==48
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = source[source.index("const defaultReviewFilters"):source.index("function startPrices(")]
    script += source[source.index("function endedByFold("):source.index("function replayBounds(")]
    script += source[source.index("function notesAligned("):source.index("function botChoice(")]
    script += """
    const hands=JSON.parse(require('fs').readFileSync(0,'utf8'));
    const tests=[];
    for (const botMove of ['mixed','lower','rare']) for (const street of ['any','0','1','2','3']){
      const rows=reviewRows(hands,{...defaultReviewFilters,botMove,street});
      tests.push(rows.map(r=>[r.index,r.botMove.index,r.matches]));
    }
    console.log(JSON.stringify(tests));
    """
    output = subprocess.run(["node","-e",script],input=json.dumps(hands),capture_output=True,
                            text=True,check=True,timeout=10)
    runs = iter(json.loads(output.stdout))
    for threshold in (1, .5, .05):
        for target in (None, 0, 1, 2, 3):
            rows = []
            for j, options in enumerate(expected):
                matches = [(i, reply) for i, p, street, reply in options if p < threshold and
                           (target is None or (street == target and reply is not None))]
                if matches:
                    rows.append([j, matches[0][0], None if target is None else [r for _,r in matches]])
            assert next(runs) == rows
