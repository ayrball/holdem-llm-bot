"""Habit check, difference check and freeze of the six exam styles (rules: docs/STRENGTH_TESTS.md section 3).

    python -m strength.habits check        each style plays CFR-NLHE
    python -m strength.habits difference   11 opponents answer the same saved positions
    python -m strength.habits freeze       write the hash of the style code

The styles never meet the app bot or a candidate. No chips are saved or shown.

Exact definitions of the habits. "After the flop" means flop, turn and river.
    played      Hands in which the style called or raised before the flop, out of the hands in
                which it had a decision before the flop. A walk has no decision. A check is not
                voluntary chips.
    folds       Folds out of the decisions after the flop that face a bet or raise.
    bets        Bets out of the decisions after the flop that face no bet and allow one.
    check_raise Raises out of the decisions after the flop where the style already checked on
                this street, now faces a bet, and may raise.
    weak hand   It beats under 50% of the other two-card hands on this board, and before the
                river it has no flush draw and no open-ended straight draw.
    strong hand It beats 85% or more of the other two-card hands on this board.
    size        (total - own street bet - call) / (pot + call), where pot includes all bets.
    Rock        weak hands / all bets and raises after the flop.
    Caller      raises / all decisions after the flop that face a bet or raise.
    Bluffer     bets and raises after the flop with a size above 1 / all of them.
    Trapper     checks / streets after the flop on which its hand is strong and its first
                decision faces no bet.
    Odd sizes   limps: calls / button hands, at the first decision. outside: bets and raises
                after the flop whose total is not in the app menu / all of them.
    Counter     bluff rate: bets and raises with a weak hand / decisions after the flop with a weak
                hand that allow a bet or raise. Hands 51 to 100 of each history only.
"""
from __future__ import annotations

import argparse
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import random
import sys

from engine.deal import make_deal
from engine.hand import Hand, V1G
from oracle.clean_data import flop_class, split_for
from strength import core

sys.path.append(str(core.PLAYERS))
try:
    import cards  # noqa: E402  (the same module that the style processes load)
    import styles  # noqa: E402
finally:
    sys.path.remove(str(core.PLAYERS))     # its scripts.py would hide the project's scripts folder

EXAM = ("Rock", "Caller", "Bluffer", "Trapper", "OddSizes", "Counter")
DEVELOPMENT = ("cfr", "wiz", "wiz75", "shove", "pressure")
RUN, BLOCKS, POSITIONS = "habits-001", 20, 2000
MIN_COUNT = 30          # a rate from fewer cases cannot pass
APART = .15
OUT = core.OUT/"habits"
HASH_FILE = core.PLAYERS/"styles.sha256"
SAVED = core.ROOT/"data/candidates/deep01/adaptive"
GROUPS = ("fold", "check or call", "small bet", "normal bet", "overbet")

# name: {habit: (lowest, highest)}. These are the document's targets. Never change one here.
TARGETS = {
    "Rock": dict(played=(.15, .35), folds=(.55, .80), bets=(.10, .30), check_raise=(0, .05), weak_bets=(0, .05)),
    "Caller": dict(played=(.70, .95), folds=(.10, .30), bets=(.05, .25), check_raise=(0, .05), raises=(0, .05)),
    "Bluffer": dict(played=(.70, .95), folds=(.25, .50), bets=(.55, .85), check_raise=(.05, .20), overbets=(.50, 1)),
    "Trapper": dict(played=(.45, .75), folds=(.35, .55), bets=(.15, .40), check_raise=(.25, .50), slow=(.60, 1)),
    "OddSizes": dict(played=(.60, .90), folds=(.30, .55), bets=(.40, .65), check_raise=(.05, .20),
                     limps=(.40, .80), outside=(.80, 1)),
    "Counter": dict(played=(.50, .80), check_raise=(.05, .20), bluff_ratio=(2, float("inf"))),
}
STRICT = {("Rock", "check_raise"), ("Rock", "weak_bets"), ("Caller", "check_raise"), ("Caller", "raises"),
          ("Bluffer", "overbets")}        # "under" and "over" in the document exclude the limit


def hashes() -> dict:
    return {n: hashlib.sha256((core.PLAYERS/n).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for n in ("styles.py", "cards.py")}


def version() -> str:
    return hashlib.sha256(json.dumps(hashes(), sort_keys=True).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ measurement
@lru_cache(maxsize=20000)
def hand_kind(hole: tuple, board: tuple) -> tuple[bool, bool]:
    """(weak, strong), worked out here and not by the style."""
    mine, table = [cards.IDS[c] for c in hole], [cards.IDS[c] for c in board]
    own = cards.rank(mine+table)
    rest = [c for c in range(52) if c not in mine+table]
    score = total = 0
    for i, a in enumerate(rest):
        for b in rest[i+1:]:
            other = cards.rank([a, b]+table)
            score += 1 if other < own else .5 if other == own else 0
            total += 1
    share, draw = score/total, False
    if len(table) < 5:
        flush = any(sum(c & 3 == s for c in mine+table) == 4 and any(c & 3 == s for c in mine) for s in range(4))
        have = {c >> 2 for c in mine+table}
        shared = {c >> 2 for c in table}

        def straight(ranks):
            return any(all(r in ranks for r in range(t-4, t+1) if r >= 0) and (t >= 4 or 12 in ranks)
                       for t in range(3, 13))

        outs = [r for r in range(13) if r not in have and straight(have | {r}) and not straight(shared | {r})]
        draw = flush or (not straight(have) and len(outs) >= 2)
    return share < .5 and not draw, share >= .85


def decisions(deal_key: str, line: str, seat: int):
    """Replay one saved hand and yield every decision of `seat` with what it saw then."""
    deal = make_deal(*map(int, deal_key.split(":")))
    game = Hand(deal, core.STACK, V1G, action_key="replay")
    checked = set()
    for token in line.split("/"):
        s = game.snapshot(game.actor)
        kind = token.split(":")[0]
        if s.seat == seat:
            yield s, token
            if kind == "check":
                checked.add(s.street)
        game.apply(token)


def size(s, token: str) -> float:
    return (int(token.split(":")[1]) - s.bets[s.seat] - s.bounds.call_add)/(s.pot + s.bounds.call_add)


def measure(rows: list[dict], late: bool = False) -> dict:
    """Counts [hits, cases] for every habit from hands of one style. `seat` is the style's seat."""
    count = {}

    def add(name, hit, case=True):
        pair = count.setdefault(name, [0, 0])
        if case:
            pair[0] += bool(hit)
            pair[1] += 1

    for name in ("played", "played_all", "folds", "bets", "check_raise", "weak_bets", "raises", "overbets",
                 "slow", "limps", "outside", "bluff"):
        count[name] = [0, 0]
    for row in rows:
        if late and row["hand"] < 50:
            continue
        preflop, voluntary, checked, started = 0, False, set(), set()
        for s, token in decisions(row["deal"], row["actions"], row["seat"]):
            kind = token.split(":")[0]
            aggressive = kind in ("bet", "raise", "allin")
            facing = s.bounds.call_add > 0
            first = s.street not in started
            started.add(s.street)
            if s.street == 0:
                if not preflop and row["seat"] == 1:
                    add("limps", kind == "call")
                preflop += 1
                voluntary |= aggressive or kind == "call"
                continue
            weak, strong = hand_kind(tuple(s.hole_own), tuple(s.board))
            can = s.bounds.agg_min_to is not None
            if facing:
                add("folds", kind == "fold")
                add("raises", aggressive)
                add("check_raise", aggressive, can and s.street in checked)
            else:
                add("bets", aggressive, can)
                add("slow", kind == "check", strong and first)
            add("bluff", aggressive, weak and can)
            if aggressive:
                menu = {int(t.split(":")[1]) for t in s.legal if ":" in t}
                add("weak_bets", weak)
                add("overbets", size(s, token) > 1)
                add("outside", int(token.split(":")[1]) not in menu)
            if kind == "check":
                checked.add(s.street)
        add("played", voluntary, preflop > 0)
        add("played_all", voluntary)
    return count


def judge_habits(name: str, count: dict) -> dict:
    """Value, count and result for every target of one style."""
    out = {}
    for habit, (low, high) in TARGETS[name].items():
        if habit == "bluff_ratio":
            (a, n), (b, m) = count["folder"], count["caller"]
            enough = min(n, m) >= MIN_COUNT
            value = None if not n or not m else (a/n)/(b/m) if b else float("inf")
            ok = enough and a > 0 and value >= low
            detail = f"folder {a}/{n}, caller {b}/{m}"
        else:
            hits, cases = count[habit]
            value = hits/cases if cases else None
            strict = (name, habit) in STRICT
            ok = cases >= MIN_COUNT and (low <= value <= high)
            if ok and strict:
                ok = value < high if low == 0 else value > low
            detail = f"{hits}/{cases}"
        out[habit] = dict(value=value, low=low, high=high, count=detail, ok=bool(ok))
    return out


# ------------------------------------------------------------------ matches
class Caller(core.Player):
    """A scripted partner for the Counter-puncher: it calls every bet and never bets."""
    name = "caller"

    def act(self, s, u):
        return ("check" if s.bounds.can_check else "call"), "script"


def cfr_player():
    from strength.opponents import make
    return make("cfr")


def block_rows(partner, style: str, run: str, block: int, folder: Path) -> list[dict]:
    """One saved or new block of a style against a partner. Keeps moves only, never chips."""
    path = folder/f"{style}-{partner.name}-{block:03d}.json"
    if path.exists():
        return json.loads(path.read_text())
    rival = core.Hosted("styles", style)
    try:
        played = core.play_block(partner, rival, run, block, "validation")
    finally:
        rival.close()
    per_leg = len(played)//len(core.LEGS)
    rows = [dict(hand=i % per_leg, deal=r["deal"], seat=1-r["seat"], actions=r["actions"])
            for i, r in enumerate(played)]
    folder.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(rows))
    temp.replace(path)
    return rows


def check(run=RUN, blocks=BLOCKS, names=EXAM, out=OUT) -> dict:
    folder = out/f"{run}-{version()}"
    before, result, partner = hashes(), {}, None
    for name in names:
        rows = []
        for block in range(blocks):
            if not (folder/f"{name}-cfr-{block:03d}.json").exists():
                partner = partner or cfr_player()
                rows += block_rows(partner, name, run, block, folder)
                print(f"{name}: block {block+1}/{blocks}", flush=True)
            else:
                rows += json.loads((folder/f"{name}-cfr-{block:03d}.json").read_text())
        count = measure(rows)
        if name == "Counter":
            partners = dict(folder=core.Hosted("rehearsal", "Folder"), caller=Caller())
            partners["folder"].name = "folder"
            for key, other in partners.items():
                if key == "folder":
                    other.start(0)
                seen = []
                for block in range(blocks):
                    seen += block_rows(other, name, run, block, folder)
                other.close()
                count[key] = measure(seen, late=True)["bluff"]
        result[name] = judge_habits(name, count)
        print(f"{name}  (all hands played, walks included: {count['played_all'][0]}/{count['played_all'][1]})")
        for habit, r in result[name].items():
            value = "none" if r["value"] is None else f"{r['value']:.3f}"
            print(f"  {habit:12} {value:>8}  target {r['low']} to {r['high']}  from {r['count']:>24}"
                  f"  {'pass' if r['ok'] else 'FAIL'}")
    if partner:
        partner.close()
    passed = tuple(names) == EXAM and all(r["ok"] for habits in result.values() for r in habits.values())
    if hashes() != before:
        raise RuntimeError("The style code changed during the check")
    if run == RUN and blocks == BLOCKS and tuple(names) == EXAM:
        out.mkdir(parents=True, exist_ok=True)
        (out/"check.json").write_text(json.dumps(dict(hashes=before, run=run, blocks=blocks,
                                                      passed=passed, result=result), indent=1))
    print("habit check:", "PASS" if passed else "not passed")
    return result


# ------------------------------------------------------------------ difference
def positions(total=POSITIONS, source=SAVED, blocks=40):
    """About equal numbers for the four streets, half of them facing a bet. Public moves and cards only."""
    cells = {}
    files = [p for name in ("cfr", "wiz") for p in sorted((source/name).glob("block*.json"))[:blocks]]
    for path in files:
        for row in json.loads(path.read_text())["rows"]:
            line = row["actions"].split("/")
            game = Hand(make_deal(*map(int, row["deal"].split(":"))), core.STACK, V1G, action_key="replay")
            for i, token in enumerate(line):
                facing = game.bounds().call_add > 0
                cells.setdefault((game.street, facing), {})[row["deal"], "/".join(line[:i])] = None
                game.apply(token)
    pick = random.Random(core.number("difference", "positions"))
    chosen, spare = [], []
    for street in range(4):
        for facing in (False, True):
            pool = list(cells.get((street, facing), {}))
            pick.shuffle(pool)
            chosen += pool[:total//8]
            spare += pool[total//8:]
    pick.shuffle(spare)
    chosen += spare[:total-len(chosen)]
    out = []
    for deal_key, prefix in chosen:
        deal = make_deal(*map(int, deal_key.split(":")))
        if split_for(flop_class("".join(deal.flop))) == "test":
            raise RuntimeError("A saved position uses a test flop")
        game = Hand(deal, core.STACK, V1G, action_key="replay")
        for token in filter(None, prefix.split("/")):
            game.apply(token)
        out.append(game.snapshot(game.actor))
    return out


def group(s, token: str) -> int:
    if token == "fold":
        return 0
    if token in ("check", "call"):
        return 1
    part = size(s, token)
    return 2 if part <= .5 else 3 if part <= 1 else 4


def move_token(s, kind, total) -> str:
    if kind == "raise":
        return core.wager(s, total)
    if kind == "fold" and s.bounds.can_fold:
        return "fold"
    if kind == "passive":
        return "check" if s.bounds.can_check else "call"
    raise ValueError(f"Illegal move {kind}")


def draws(label, position, count):
    return [core.number("difference", label, position, i)/2**64 for i in range(count)]


def style_rates(name, spots, players=16, repeats=8, label="u"):
    people = []
    for i in range(players):
        person = getattr(styles, name)()
        person.start(core.number("difference", label, name, i), {})
        people.append(person)
    out = []
    for n, s in enumerate(spots):
        seen, rates = core.state(s), [0.0]*5
        us = draws(label, n, players*repeats)
        for i, u in enumerate(us):
            kind, total, _ = people[i % players].act(seen, u)
            rates[group(s, move_token(s, kind, total))] += 1/len(us)
        out.append(rates)
    return out


def cfr_rates(spots):
    """The full distribution of CFR-NLHE, not samples."""
    from strength.opponents import make
    player, out = make("cfr"), []
    for s in spots:
        rates = [0.0]*5
        for token, share in player.rows(s)[0]:
            if share > 0:
                rates[group(s, token)] += share
        out.append(rates)
    return out


def script_rates(name, spots):
    """A script or WizGTO, sampled. Its process starts once: a saved position has no earlier hands."""
    from strength.opponents import make
    player, out, repeats = make(name), [], 5 if name.startswith("wiz") else 20
    try:
        player.start(core.number("difference", name))
        for n, s in enumerate(spots):
            rates = [0.0]*5
            for i, u in enumerate(draws(name, n, repeats)):
                if name.startswith("wiz"):
                    player.hands = n*repeats + i     # WizGTO draws from the hand number
                rates[group(s, player.act(s, u)[0])] += 1/repeats
            out.append(rates)
    finally:
        player.close()
    return out


def apart(a, b) -> tuple[float, float]:
    """(mean over positions of the total variation distance, mean gap of the five overall rates)."""
    tv = sum(sum(abs(x-y) for x, y in zip(p, q))/2 for p, q in zip(a, b, strict=True))/len(a)
    gap = sum(abs(sum(p[i] for p in a) - sum(q[i] for q in b)) for i in range(5))/5/len(a)
    return tv, gap


def difference(out=OUT, total=POSITIONS) -> dict:
    before = hashes()
    spots = positions(total)
    print(f"{len(spots)} positions", flush=True)
    rates, missing = {}, []
    for name in EXAM:
        rates[name] = style_rates(name, spots)
        print("answered:", name, flush=True)
    floor = {name: apart(rates[name], style_rates(name, spots, label="again"))[0] for name in EXAM}
    for name in DEVELOPMENT:
        try:
            rates[name] = cfr_rates(spots) if name == "cfr" else script_rates(name, spots)
            print("answered:", name, flush=True)
        except Exception as problem:     # a missing opponent makes the result incomplete
            missing.append(name)
            print("NOT answered:", name, f"({type(problem).__name__}: {problem})", flush=True)
    result = {}
    for name in EXAM:
        result[name] = {other: dict(zip(("distance", "gap"), apart(rates[name], rates[other])))
                        for other in rates if other != name}
        low = min(result[name], key=lambda other: result[name][other]["distance"])
        print(f"{name}: smallest distance {result[name][low]['distance']:.3f} (from {low}), "
              f"sampling floor {floor[name]:.3f}")
        for other, r in result[name].items():
            print(f"    {other:9} distance {r['distance']:.3f}  gap of overall rates {r['gap']:.3f}")
    complete = not missing and len(spots) == POSITIONS
    # Sampling noise makes a distance larger. Take the noise of the style away before the rule.
    passed = complete and all(r["distance"]-floor[name] >= APART for name, row in result.items() for r in row.values())
    if hashes() != before:
        raise RuntimeError("The style code changed during the check")
    out.mkdir(parents=True, exist_ok=True)
    (out/"difference.json").write_text(json.dumps(dict(
        hashes=before, positions=len(spots), missing=missing, complete=complete, passed=passed,
        floor=floor, result=result), indent=1))
    print("difference check:", "PASS" if passed else "not passed", f"(missing: {missing})" if missing else "")
    return result


# ------------------------------------------------------------------ freeze
def freeze(out=OUT, target=HASH_FILE) -> None:
    now = hashes()
    need = dict(check=dict(run=RUN, blocks=BLOCKS), difference=dict(positions=POSITIONS, complete=True))
    for name, extra in need.items():
        path = out/f"{name}.json"
        if not path.exists():
            raise SystemExit(f"No saved {name} result. Run it first.")
        saved = json.loads(path.read_text())
        if saved.get("hashes") != now:
            raise SystemExit(f"The saved {name} result is for other style code. Run it again.")
        if saved.get("passed") is not True or any(saved.get(k) != v for k, v in extra.items()):
            raise SystemExit(f"The saved {name} result did not pass.")
    target.write_text("".join(f"{h}  {n}\n" for n, h in sorted(now.items())), newline="\n")
    print("frozen:", target)


def verify(target=HASH_FILE) -> bool:
    """True only when the style code is the frozen code."""
    if not target.exists():
        return False
    lines = [line.split() for line in target.read_text().splitlines() if line]
    return {parts[1]: parts[0] for parts in lines if len(parts) == 2} == hashes()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m strength.habits")
    parser.add_argument("command", choices=("check", "difference", "freeze"))
    parser.add_argument("--run", default=RUN, help="another run key for trial runs; only the default is saved")
    parser.add_argument("--blocks", type=int, default=BLOCKS)
    parser.add_argument("--styles", default=",".join(EXAM))
    args = parser.parse_args(argv)
    if args.command == "check":
        check(args.run, args.blocks, tuple(args.styles.split(",")))
    elif args.command == "difference":
        difference()
    else:
        freeze()


if __name__ == "__main__":
    main()
