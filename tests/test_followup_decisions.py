"""Compare saved-hand filters and paired replays with independent PokerKit folds."""
from pathlib import Path
import random
import shutil

import pytest

from tests.browser_math import run_js

from engine.deal import make_deal
from engine.hand import Hand, V1G
from oracle.clean_data import flop_class, split_for
from riverlab import Match


SEED = 202612292114
THRESHOLDS = (20, 50, 100, 200, 400)


def validation_deals(seed=SEED):
    for index in range(5000):
        deal = make_deal(seed, index)
        if split_for(flop_class("".join(deal.flop))) == "validation":
            yield deal


def generate_hand(deal, rng, index):
    game = Hand(deal, 20000, V1G)
    # Force exact thresholds and misses by one chip per player. At 400 BB
    # the opponent is already all-in and no further wager is possible.
    if index < 10:
        total = THRESHOLDS[index // 2] * 50 - 250 - index % 2
        first = "allin" if total == 19750 else "bet"
        line = ["raise:250", "call", f"{first}:{total}", "call"]
        if total < 19750:
            line += [f"allin:{19750-total}", "call"]
    else:
        line = rng.choice([["call", "check"], ["raise:250", "call"],
                           ["raise:250", "raise:900", "call"]])
    for token in line:
        game.apply(token)
    while not game.over:
        b = game.bounds()
        if b.can_fold and rng.random() < .14:
            token = "fold"
        elif b.agg_min_to and rng.random() < .61:
            lo, hi = b.agg_min_to, b.agg_max_to
            amount = rng.choice([lo, min(hi, lo+1), rng.randint(lo, hi), min(hi, lo+1500), hi])
            action = "allin" if amount == hi else "raise" if b.call_add else "bet"
            token = f"{action}:{amount}"
        else:
            token = "call" if b.call_add else "check"
        game.apply(token)
    return game


def decisions(game, seat):
    events = []
    for step, move in enumerate(game.history):
        if not move.street or move.seat != seat:
            continue
        branch = Hand(game.deal, 20000, V1G)
        for previous in game.history[:step]:
            branch.apply(previous.token)
        snapshot = branch.snapshot(seat)
        call = snapshot.bounds.call_add
        if call:
            branch.apply("fold")
            reply = move.token if move.token in ("call", "fold") else "raise"
            events.append([step, move.street, call, snapshot.pot+call, branch.payoffs()[seat], reply])
    return events


def browser(hands, filters):
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    script += source[source.index("function endedByFold("):source.index("function replayBounds(")]
    script += source[source.index("function firstWagers("):source.index("function firstWagerSummary(")]
    script += """
      const [hands,filters]=testInput;
      const pack=r=>[r.matches[0],r.street,r.call,r.after,r.fold,r.reply.toLowerCase()];
      console.log(JSON.stringify(filters.map(f=>{
        const hits=firstWagers(reviewRows(hands,{...defaultReviewFilters,...f}),firstPriceLimit(f));
        const follow=new Map(secondWagers(hits).map(r=>[r.index,r]));
        const records=hits.map(first=>{
          const second=follow.get(first.index);
          const row=[first.index,pack(first),first.change];
          if (!second) return row;
          const both=wagerReplay(second), one=wagerReplay(second,true);
          return row.concat([pack(second),second.change,second.between,both.matches,
                             both.startStep,one.startStep]);
        });
        return [records,continuationTotals(hits)];
      })));
    """
    return run_js(script, [hands, filters], timeout=15)


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser math")
def test_saved_hand_pairs_across_chip_thresholds():
    rng = random.Random(SEED)
    hands, traces = [], []
    for i, deal in zip(range(64), validation_deals()):
        game = generate_hand(deal, rng, i)
        for seat in (0, 1):
            hands.append(Match(seat, game).view())
            traces.append(decisions(game, seat))
    assert len(hands) == 128
    filters = [{}] + [dict(afterCall=str(t)) for t in THRESHOLDS]
    filters.extend(dict(response=r) for r in ("call", "raise", "fold"))
    filters.extend(dict(street=str(s)) for s in (1, 2, 3))
    coverage = set()
    for f, (rows, totals) in zip(filters, browser(hands, filters), strict=True):
        limit = int(f.get("afterCall", 20)) * 100
        expected = []
        for i, trace in enumerate(traces):
            eligible = [d for d in trace if d[3] >= limit]
            if not eligible:
                continue
            # Never let a later decision replace a filtered-out first decision.
            first = eligible[0]
            if f.get("response", first[5]) != first[5] or int(f.get("street", first[1])) != first[1]:
                continue
            net = hands[i]["profit"]
            item = [i, first, net-first[4]]
            if first[3] == limit:
                coverage.add(limit)
            if len(eligible) > 1:
                second = eligible[1]
                paid = sum(m["add"] for m in hands[i]["history"][first[0]:second[0]]
                           if m["seat"] == hands[i]["seat"])
                assert first[4] - paid == second[4]
                item += [second, net-second[4], paid, [first[0], second[0]], first[0], second[0]]
                coverage.add("same" if second[1] == first[1] else "later")
                if len(eligible) > 2:
                    coverage.add("third")
            expected.append(item)
        assert rows == expected, f
        assert [g["reply"] for g in totals] == ["Call", "Raise"]
        for g in totals:
            changes = [e[2] for e in expected if e[1][5] == g["reply"].lower()]
            assert g["count"] == len(changes)
            assert g["gains"] == sum(c for c in changes if c > 0)
            assert g["losses"] == sum(c for c in changes if c < 0)
            assert g["net"] == sum(changes)
        assert sum(g["net"] for g in totals) == sum(e[2] for e in expected)
    assert coverage == {"same", "later", "third", 2000, 5000, 10000, 20000, 40000}

@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser math")
def test_saved_responses_against_the_public_price_groups():
    from learning.opponents import context

    seed = 202612292128
    rng = random.Random(seed)
    hands = []
    expected = {"opponent": [], "you": []}
    for i, deal in zip(range(64), validation_deals(seed)):
        if i < 3:
            # Half pot, one pot and one chip over each boundary, including raises.
            game = Hand(deal, 20000, V1G)
            for token in ("raise:250", "call", f"bet:{250+i}", "call", "bet:500",
                          f"raise:{2500+3*i}", "call", "bet:12000", "fold"):
                game.apply(token)
        else:
            game = generate_hand(deal, rng, i)
        branch = Hand(deal, 20000, V1G)
        for step, action in enumerate(game.history):
            s = branch.snapshot(branch.actor)
            due = s.bounds.call_add
            if s.street and due:
                raises = sum(m.street == s.street and ":" in m.token for m in branch.history)
                size = context(s.street, s.seat, raises, s.bets, s.pot)[0]
                reply = action.token if action.token in ("fold", "call") else "raise"
                side = "you" if s.seat == i % 2 else "opponent"
                # Read check-raises from the engine's own moves on this street.
                line = [(m.seat, m.token) for m in branch.history if m.street == s.street]
                chance = line[-2:-1] == [(s.seat, "check")] and s.stacks[1-s.seat] > 0
                facing = line[-3:-2] == [(1-s.seat, "check")] and ":" in line[-1][1]
                expected[side].append(dict(index=len(hands), step=step, street=s.street, size=size,
                                           reply=reply, kind="bet" if raises == 1 else "raise",
                                           allin=not s.stacks[1-s.seat], checkRaiseChance=chance,
                                           facingCheckRaise=facing, call=due, base=s.pot-due,
                                           after=s.pot+due))
            branch.apply(action.token)
        view = Match(i % 2, game).view()
        hands.extend([view, dict(view, pot=1), dict(view, history=[])])
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    script += source[source.index("function endedByFold("):source.index("function replayBounds(")]
    script += source[source.index("function wagerResponses("):source.index("function responseTable(")]
    script += """
      const rows=reviewRows(testInput,defaultReviewFilters);
      const sides=["opponent","you"].map(s=>wagerResponses(rows,s));
      const sizes=[], limits=[];
      for (const {events} of sides)
        for (const street of ["any","1","2","3"])
          for (const kind of ["any","bet","raise","allin","open"])
            for (const limit of [0,20,50,100,200,400]) {
              const selected=filterReplies(events,street,kind,String(limit));
              sizes.push(selected.map(e=>[e.index,e.step]));
              limits.push(replyLimits(selected));
            }
      const stops=sides.map(({events})=>["all","small","medium","large","live"].map(size=>
        ["any","fold","call","raise"].map(action=>
          replyReplays(rows,events,size,action).map(r=>[r.index,r.matches]))));
      console.log(JSON.stringify([sides,sizes,stops,limits]));
    """
    sides, sizes, stops, limits = run_js(script, hands, timeout=12)
    for side, actual in zip(expected, sides, strict=True):
        assert actual == dict(verified=64, events=expected[side])
        assert {e["size"] for e in actual["events"]} == {"small", "medium", "large"}
        assert {e["reply"] for e in actual["events"]} == {"fold", "call", "raise"}
        assert any(e["allin"] for e in actual["events"])
        assert {e["checkRaiseChance"] for e in actual["events"]} == {False, True}
        assert {e["facingCheckRaise"] for e in actual["events"]} == {False, True}
    checks = []
    for events in expected.values():
        for street in range(4):
            group = [e for e in events if not street or e["street"] == street]
            for kind in ("any", "bet", "raise", "allin", "open"):
                # In a matched heads-up hand, a price of 400 BB after calling
                # means the bettor had no chips left. Cross-check the stack flag.
                selected = [e for e in group if kind in ("any", e["kind"],
                            "allin" if e["after"] == 40000 else "open")]
                for limit in (0, *THRESHOLDS):
                    checks.append([[e["index"], e["step"]] for e in selected if e["after"] >= limit*100])
    assert len(sizes) == len(limits) == 240 and sizes == checks
    actions = {(e["index"], e["step"]): e["reply"] for events in expected.values() for e in events}
    for items, bounds in zip(checks, limits, strict=True):
        hands_seen = {i for i, _ in items}
        if len(hands_seen) < 2:
            assert bounds == []
            continue
        assert [r["action"] for r in bounds] == ["fold", "call", "raise"]
        for row in bounds:
            rates = {}
            for omit in hands_seen:
                kept = [actions[i, step] for i, step in items if i != omit]
                rates[omit] = kept.count(row["action"]), len(kept)
            for key, extreme in (("low", min), ("high", max)):
                point = row[key]
                assert rates[point["index"]] == (point["count"], point["n"])
                assert point["count"]/point["n"] == extreme(n/d for n, d in rates.values())
    for events, batches in zip(expected.values(), stops, strict=True):
        for size, subsets in zip(("all", "small", "medium", "large", "live"), batches, strict=True):
            for action, replays in zip(("any", "fold", "call", "raise"), subsets, strict=True):
                grouped = {}
                for e in events:
                    if action not in ("any", e["reply"]):
                        continue
                    if size in ("all", e["size"]) or (size == "live" and e["after"] < 40000):
                        grouped.setdefault(e["index"], []).append(e["step"])
                assert replays == [[i, steps] for i, steps in grouped.items()]

@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser math")
def test_following_a_raise():
    seed = 202612292324
    rng = random.Random(seed)
    hands = []
    outcomes = {limit: {key: [] for key in ("fold","call","raise")} for limit in THRESHOLDS}
    tails = ["allin:19750/fold", "raise:1500/call/bet:2300/fold",
             "raise:1750/allin:19750/call", "raise:1500/raise:3500/fold",
             "allin:19750/call", "raise:1600/call/check/bet:2200/fold",
             "raise:1750/call/check/bet:2500/raise:7000/call/check/allin:11000/fold"]
    for i, deal in zip(range(48), validation_deals(seed)):
        if i < len(tails):
            game = Hand(deal, 20000, V1G)
            for token in ("raise:250/call/bet:750/"+tails[i]).split("/"):
                game.apply(token)
        else:
            game = generate_hand(deal, rng, i+10)
        for seat in (0,1):
            view = Match(seat,game).view()
            index = len(hands)
            hands.extend([view, dict(view,profit=view["profit"]+1), dict(view,pot=1)])
            prices = decisions(game,seat)
            for limit, groups in outcomes.items():
                entry = next((p for p in prices if p[3]>=100*limit),None)
                if not entry or entry[5] != "raise":
                    continue
                step = entry[0]
                action = game.history[step+1]
                assert action.seat != seat
                cost = game.history[step].add - entry[2]
                answer = "fold" if not action.add else "call" if action.add == cost else "raise"
                delta = game.payoffs()[seat]-entry[4]
                if answer == "fold":
                    assert delta == entry[3]-entry[2]
                paid_now = game.history[step].add
                paid_next = sum(m.add for m in game.history[step+2:] if m.seat == seat)
                refund = view.get("returned",0) if view.get("returned_to") == seat else 0
                immediate = refund if answer == "fold" else 0
                paid = paid_now + paid_next - refund
                won = game.payoffs()[seat]
                received = 2*won if won > 0 else 0 if won < 0 else view["pot"]//2
                ledger = dict(pot=entry[3]-entry[2], added=paid_now, returned=immediate,
                              later=paid_next-refund+immediate, paid=paid, received=received, change=delta)
                groups[answer].append([index, [step,step+1], delta, ledger])
    assert all(outcomes[20].values())
    assert not any(outcomes[400].values())
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    script = source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    script += source[source.index("function endedByFold("):source.index("function replayBounds(")]
    script += source[source.index("function firstWagers("):source.index("function firstWagerSummary(")]
    script += """
      const [hands,limits]=testInput;
      const rows=reviewRows(hands,defaultReviewFilters);
      console.log(JSON.stringify(limits.map(n=>afterRaise(firstWagers(rows,n*100)).map(g=>
        [g.reply,g.change,g.rows.map(r=>[r.index,r.matches,r.change,raiseLedger(r)])]))));
    """
    for groups, result in zip(outcomes.values(),run_js(script, [hands, THRESHOLDS], timeout=15),strict=True):
        assert result == [[key,sum(r[2] for r in rows),rows] for key,rows in groups.items()]


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser math")
def test_saved_pots_and_uncalled_returns_from_public_actions():
    seed = 202612292330
    rng = random.Random(seed)
    hands, expected = [], []
    lines = ["fold", "call/check/allin:19900/fold", "allin:20000/call",
             "raise:250/call/check/bet:375/raise:938/fold",
             "raise:250/call/check/check/check/check/check/check",
             "raise:250/call/check/check/check/check/bet:19749/allin:19750/fold"]
    for i, deal in zip(range(32), validation_deals(seed)):
        if i < len(lines):
            game = Hand(deal,20000,V1G)
            for token in lines[i].split("/"):
                game.apply(token)
        else:
            game = generate_hand(deal,rng,i+10)
        for seat in (0,1):
            h = Match(seat,game).view()
            exact = {k:h[k] for k in ("seat","pot","returned","returned_to","profit")}
            old = {k:v for k,v in h.items() if k not in ("returned","returned_to","pot")}
            stale = dict(h, returned=h["returned"]+1, returned_to=seat)
            bad = dict(h, pot=h["pot"]+10, profit=h["profit"]-50)
            hands.extend([h,old,stale,bad,dict(h,over="false"),dict(h,history=[])])
            clean = dict(exact, conflict=False, stale=False)
            expected.extend([clean,clean,dict(clean,stale=True),dict(clean,conflict=True),None,None])
            if game.history[-1].token != "fold":
                hands.append(dict(h,villain=[]))
                expected.append(dict(clean,profit=None))
    source = (Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js = source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    js += source[source.index("function endedByFold("):source.index("function startReplay(")]
    js += """
      const hands=testInput;
      const checks=['checked','mismatch','incomplete'].map(record=>
        reviewRows(hands,{...defaultReviewFilters,record}).map(r=>r.index));
      console.log(JSON.stringify([hands.map(h=>savedSettlement(h,reviewTimeline(h))),checks]));
    """
    actual,groups = run_js(js, hands, timeout=10)
    assert actual == expected
    checked,mismatch,incomplete = groups
    assert checked == [i for i,r in enumerate(expected) if r and r['profit'] is not None
                       and not (r['conflict'] or r['stale'])]
    assert mismatch == [i for i,r in enumerate(expected) if r and (r['conflict'] or r['stale'])]
    assert incomplete == [i for i,r in enumerate(expected) if not r or r['profit'] is None]
    assert sorted(checked+mismatch+incomplete) == list(range(len(hands)))


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser math")
def test_checked_result_groups_use_matched_chips_and_both_seats():
    seed = 202612292340
    rng = random.Random(seed)
    hands = []
    lines = ["fold","call/check/allin:19900/fold",
             "raise:250/call/bet:749/allin:19750/fold","raise:250/call/bet:750/allin:19750/fold",
             "raise:250/call/bet:749/call/check/check/check/check",
             "raise:250/call/bet:750/call/check/check/check/check","allin:20000/call"]
    group=lambda:dict(wins=[],losses=[],splits=[],net=0,gains=0,lost=0)
    small,large=group(),group()
    for i,deal in zip(range(48),validation_deals(seed)):
        game=Hand(deal,20000,V1G)
        if i<len(lines):
            for token in lines[i].split("/"):
                game.apply(token)
        else:
            game=generate_hand(deal,rng,i+10)
        paid=[100,50]
        for move in game.history:
            paid[move.seat]+=move.add
        result=large if min(paid)>=1000 else small
        for seat in (0,1):
            net=game.payoffs()[seat]
            result["net"]+=net
            result["gains"]+=max(0,net)
            result["lost"]+=min(0,net)
            result["wins" if net>0 else "losses" if net<0 else "splits"].append(len(hands))
            h=Match(seat,game).view()
            hands.extend([h,dict(h,pot=1),dict(h,history=[]),dict(h,returned=-1)])
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("const defaultReviewFilters"):source.index("function sameDeal(")]
    js+=source[source.index("function endedByFold("):source.index("function startReplay(")]
    js+=source[source.index("function resultBands("):source.index("function potResultSummary(")]
    js+="""
    const clean=resultBands(reviewRows(testInput,defaultReviewFilters));
    for (const b of [clean.small,clean.large])
      for(const key of ['wins','losses','splits']) b[key]=b[key].map(r=>r.index);
    console.log(JSON.stringify(clean));
    """
    outcome=run_js(js,hands)
    assert outcome["checks"] == ["checked","mismatch","incomplete","mismatch"]*96
    assert outcome["small"]==small and outcome["large"]==large
    assert small["wins"] and large["wins"]


@pytest.mark.skipif(not shutil.which("node"), reason="Node required for browser math")
def test_single_hand_influence_removes_only_one_copy():
    rng=random.Random(202612292342)
    totals=[[], [0], [0,0], [100,0], [-150,-150,100], [20000,-20000], [1,-1,0],
            [-1750,-1750,1000,1000], [999,1000,-1000,-999], [1000,950,-900,1000]]
    totals += [[rng.randrange(-20000,20001) for _ in range(n)] for n in range(1,101)]
    source=(Path(__file__).resolve().parents[1]/"web/app.js").read_text(encoding="utf8")
    js=source[source.index("function potExtremes("):source.index("function potInfluence(")]
    js+="""
      console.log(JSON.stringify(testInput.map(list=>{
        const group=()=>({wins:[],losses:[],splits:[],net:0});
        const small=group(),large=group();
        list.forEach((profit,index)=>{
          const band=Math.abs(profit)>=1000?large:small;
          band[profit>0?'wins':profit<0?'losses':'splits'].push({index,h:{profit}});
          band.net+=profit;
        });
        return potExtremes({small,large}).map(e=>[e.value,e.rest,e.rows.map(r=>r.index)]);
      })));
    """
    for data,actual in zip(totals,run_js(js,totals),strict=True):
        expected=[]
        for amount in [max(data+[0]),min(data+[0])]:
            if amount:
                indices=[i for i,x in enumerate(data) if x==amount]
                rest=sum(x for i,x in enumerate(data) if i!=indices[0])
                expected.append([amount,rest,indices])
        assert actual == expected

