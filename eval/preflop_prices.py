"""Check the preflop prices against real flop solutions, and save the measured ones for the review.

    python -m eval.preflop_prices --library data/precompute --sample 100        # needs GTOPEN_DIR for the list of flops
    python -m eval.preflop_prices --line open --sample 300 --save               # writes oracle/preflop/hu200bb_measured.json

The sample is GTOpen's evenly spread subset, in which every flop counts once; all of its flops must be solved. With
--sample all it is every flop, counted by how many suit versions it has, and nothing is left to chance.

The preflop solver prices play after the flop with a formula. For two actions the real value can be measured: a call that
closes the betting is worth its average EV over the solved flops minus the chips it costs.

    --line 3bet    the button calls a 3-bet (625 chips more)
    --line open    the big blind calls an open (150 chips more)
    --line 4bet    the big blind calls a 4-bet (1,050 chips more)

A sample of flops is luckier for some hands than for others. How lucky is known, because the average equity over all flops
can be computed, so each hand's value is moved by its luck times how much its EV follows its equity from flop to flop.
"""
from __future__ import annotations

import argparse
import json
import sys
from itertools import permutations
from pathlib import Path

import numpy as np

from agent.preflop import CLASS, Preflop
from engine.cards import RANKS, card_id, combo_index, parse_cards
from engine.evaluator import COMBOS, compatible, strengths
from oracle.flop_library import FlopLibrary, _load
from oracle.preflop_tree import MEASURED_FILE

ROOT = Path(__file__).resolve().parent.parent
CALL = 1
LINES = {"3bet": ("3bp200_lab", (1, 2), 1, 625, "call a 3-bet"), "open": ("srp200_lab", (1,), 0, 150, "call an open"),
         "4bet": ("4bp200_lab", (1, 2, 2), 0, 1050, "call a 4-bet")}


def name(c: int) -> str:
    a, b = c // 13, c % 13
    return RANKS[a] * 2 if a == b else RANKS[a] + RANKS[b] + "s" if a > b else RANKS[b] + RANKS[a] + "o"


def versions(board: frozenset[str]) -> int:
    """How many of the 22,100 flops are this one with other suits."""
    return len({frozenset(r + p["shdc".index(s)] for r, s in board) for p in permutations("shdc")})


def read_flop(path, seat: int) -> tuple[np.ndarray, np.ndarray]:
    """Per hand class: (matchups, sum of EV, sum of equity); and the opponent's weights per combo."""
    root = _load(path)[()]
    mine, theirs = (root["hands"], root["opp_hands"]) if root["player"] == seat else (root["opp_hands"], root["hands"])
    combo = lambda h: combo_index(card_id(h["combo"][:2]), card_id(h["combo"][2:]))
    out, weights = np.zeros((169, 3)), np.zeros(len(COMBOS))
    for h in mine:
        if h["ev"] is not None and h["valid"] > 0:
            out[CLASS[combo(h)]] += h["valid"] * np.array([1, h["ev"], h["eq"]])
    for h in theirs:
        weights[combo(h)] = h["weight"]
    return out, weights


def true_equity(weights: np.ndarray, boards: int, seed: int = 1) -> np.ndarray:
    """Average equity of every hand class against a weighted range over random five-card boards."""
    rng, ok = np.random.default_rng(seed), compatible(COMBOS, COMBOS)
    won, met = np.zeros(len(COMBOS)), np.zeros(len(COMBOS))
    for _ in range(boards):
        s = strengths(rng.permutation(52)[None, :5])[0]
        live = np.flatnonzero(s)
        opp = live[weights[live] > 0]
        w, fits = weights[opp].astype(np.float32), ok[np.ix_(live, opp)]
        a, b = s[live][:, None], s[opp][None]
        won[live] += (((a > b) + 0.5 * (a == b)).astype(np.float32) * fits) @ w
        met[live] += fits @ w
    return np.bincount(CLASS, won, 169) / np.bincount(CLASS, met, 169)


def value(x: np.ndarray, equity: float) -> float:
    """Mean EV of one hand class over flops, x = (flops, [matchups, EV sum, equity sum]), corrected for lucky flops."""
    w, v, e = x[x[:, 0] > 0].T
    mean_v, mean_e = v.sum() / w.sum(), e.sum() / w.sum()
    dv, de = v / w - mean_v, e / w - mean_e
    follows = (w * de * dv).sum() / max((w * de * de).sum(), 1e-9)
    return mean_v + follows * (equity - mean_e)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--library", default="data/precompute")
    ap.add_argument("--line", default="3bet", choices=LINES)
    ap.add_argument("--sample", default="100", choices=("100", "300", "all"))
    ap.add_argument("--equity-boards", type=int, default=2500)
    ap.add_argument("--save", action="store_true", help="store the measured values for the review")
    a = ap.parse_args()
    kind, path, seat, cost, what = LINES[a.line]
    sys.path.insert(0, str(ROOT / "oracle"))
    from oracle.precompute import canonical_flops
    files = FlopLibrary(a.library).files
    wanted = [frozenset(parse_cards(b)) for b in canonical_flops(a.sample)]
    boards = [b for b in wanted if (kind, b) in files]
    if len(boards) < len(wanted):
        print(f"WARNING: only {len(boards)} of {len(wanted)} flops are solved, so this is not a fair sample")
        if a.save:
            raise SystemExit("nothing saved")
    flops, weights = zip(*(read_flop(files[kind, b][0], seat) for b in boards))
    x = np.array(flops)
    if a.sample == "all":
        x *= np.array([versions(b) for b in boards])[:, None, None]
        total = x.sum(0)
        equity = total[:, 2] / np.maximum(total[:, 0], 1e-9)            # these flops are all there are: no luck to correct
    else:
        equity = true_equity(np.max(weights, axis=0), a.equity_boards)
    p = Preflop()
    calls = p._table(path)[1][CALL] * np.array(p.tree._nodes[path]["reach"])
    rng, rows = np.random.default_rng(0), []
    draws = rng.integers(len(x), size=(200, len(x)))
    for c in np.flatnonzero((x[:, :, 0] > 0).sum(0) >= len(x) // 2):
        real = value(x[:, c], equity[c]) - cost
        error = 0.0 if a.sample == "all" else 1.96 * np.std([value(x[d, c], equity[c]) for d in draws])
        rows.append((int(c), 100 * p.tree.evs(path, c)[CALL], real, error, calls[c] * (CLASS == c).sum()))
    r = np.array([row[1:] for row in rows])
    diff, w = r[:, 1] - r[:, 0], r[:, 3]
    print(f"{len(boards)} flops, {len(rows)} hands that {what}. Real minus model, bb: average {np.average(diff, weights=w) / 100:+.2f}, "
          f"typical size {np.average(abs(diff), weights=w) / 100:.2f}, worst {diff[np.argmax(abs(diff))] / 100:+.2f}; "
          f"sampling error per hand about {np.median(r[:, 2]) / 100:.2f}")
    print("hand   model   real   +/-")
    for c, m, real, err, _ in sorted(rows, key=lambda row: row[2] - row[1])[:: max(1, len(rows) // 14)]:
        print(f"{name(c):4} {m / 100:7.2f} {real / 100:6.2f} {err / 100:5.2f}")
    if a.save:
        saved = json.loads(MEASURED_FILE.read_text(encoding="utf-8")) if MEASURED_FILE.exists() else {"unit": "chips, folding = 0", "calls": {}}
        saved["config"] = p.tree.config
        saved["calls"][",".join(map(str, path))] = {"flops": len(boards), "hands": {str(c): [round(real, 1), round(err, 1)] for c, _, real, err, _ in rows}}
        MEASURED_FILE.write_text(json.dumps(saved, indent=1), encoding="utf-8")
        print(f"wrote {MEASURED_FILE}")


if __name__ == "__main__":
    main()
