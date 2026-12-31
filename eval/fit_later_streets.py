"""Learn what hands are worth after the flop from solved flops, for the flop stand-in (oracle/later_streets.py).

    python -m eval.fit_later_streets                    # test on a held-out fifth of the flops, then fit on all and save
    python -m eval.fit_later_streets --dry-run          # the same test, saves nothing
    python -m eval.fit_later_streets --short            # the separate numbers for 4-bet pots: test, then fit and save
    python -m eval.fit_later_streets --train srp200_lab --test 3bp200_lab       # does it carry over? saves nothing

Wherever a check or call ends the flop betting, a solution's EV says what the hand is worth in that pot. The part that
equity does not explain is fitted by ridge regression, weighted by how often the hand gets there and by the pot. All pot
types count equally, however many flops of each are solved. The test also scores the values in use now; those may have been
fitted to some of the test flops, so a tie there speaks for the new ones.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from engine.cards import card_str
from oracle.flop_library import FlopLibrary, LibrarySolve, _load
from oracle.later_streets import FILE, HANDS, KNOTS, POTS, SEEN, describe_hands, describe_pot

from .standin import POT_TYPES, _cards, one_flop, table

SIZE = HANDS * HANDS * POTS


def equations(job) -> list[np.ndarray]:
    """One flop's normal equations: (X'X, X'y, total weight)."""
    kind, path, board, exploit = job
    pot, stack = POT_TYPES[kind]
    real = LibrarySolve(_load(path), {s: s for s in "shdc"}, board, exploit)
    xx, xy, weight = np.zeros((SIZE, SIZE)), np.zeros(SIZE), 0.0
    todo, whole, hands = [((), (0, 0))], None, None
    while todo:
        hist, bets = todo.pop()
        node = real.node(hist)
        p, seats = node.player, node._d["seats"]
        o = 1 - p
        hands = hands or [describe_hands(board)[s["combos"]] for s in seats]
        w, reach = np.array(seats[p]["matchups"]), np.array(seats[o]["reach"])
        whole = whole or w.sum()
        for i, tok in enumerate(node.actions):
            if tok == "call" or (tok == "check" and p == 1):
                to = max(bets)
                total, left = pot + 2 * to, stack - to
                if left <= 0 or w.sum() < 0.003 * whole:
                    continue
                y = (np.array(node._d["action_ev"][i]) + to - bets[p]) / total - np.array(seats[p]["equity"])
                theirs, at = hands[o].T @ reach / (reach.sum() * SEEN), describe_pot(left / total)
                ww = w / whole * (total / pot) * (np.array(seats[p]["live"]) > 0)
                mine2, mine_y = (hands[p] * ww[:, None]).T @ hands[p], (hands[p] * ww[:, None]).T @ y
                their2, at2 = np.outer(theirs, theirs), np.outer(at, at)
                if p == 1:
                    xx += np.einsum("ij,kl,mn->ikmjln", mine2, their2, at2).reshape(SIZE, SIZE)
                    xy += np.einsum("i,k,m->ikm", mine_y, theirs, at).ravel()
                else:                                               # the same number with the sign turned: chips only change hands
                    xx += np.einsum("ij,kl,mn->ikmjln", their2, mine2, at2).reshape(SIZE, SIZE)
                    xy -= np.einsum("i,k,m->ikm", theirs, mine_y, at).ravel()
                weight += ww.sum()
            elif tok != "fold":
                amt = int(tok.partition(":")[2]) if ":" in tok else bets[p]
                todo.append(((*hist, tok), (amt, bets[1]) if p == 0 else (bets[0], amt)))
    return [xx, xy, np.array(weight)]


def solve(kinds: dict[str, list[np.ndarray]], ridge: float) -> np.ndarray:
    xx, xy, weight = (sum(parts[i] / parts[2] for parts in kinds.values()) for i in range(3))
    return np.linalg.solve(xx + ridge * weight * np.eye(SIZE), xy).reshape(HANDS, HANDS, POTS)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--library", default="data/precompute")
    ap.add_argument("--train", choices=POT_TYPES)
    ap.add_argument("--test", choices=POT_TYPES)
    ap.add_argument("--test-flops", type=int, default=20, help="per pot type")
    ap.add_argument("--ridge", type=float, default=1e-4)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--short", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    if a.short:
        a.train = a.test = "4bp200_lab"
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")              # inherited by the workers
    jobs = sorted((k[0], path, "".join(map(card_str, _cards(k[1]))), e) for k, (path, e) in FlopLibrary(a.library).files.items())
    held = [i % 5 == 0 for i in range(len(jobs))]
    use = [j for j in jobs if a.train in (None, j[0])]
    t, half, full = time.time(), {}, {}
    add = lambda sums, kind, part: sums.update({kind: [x + y for x, y in zip(sums[kind], part)] if kind in sums else part})
    with ProcessPoolExecutor(a.workers) as pool:
        testing = {j for j, h in zip(jobs, held) if h}
        for j, part in zip(use, pool.map(equations, use, chunksize=4)):
            add(full, j[0], part)
            if j not in testing:
                add(half, j[0], part)
        print(f"read {len(use)} flops in {time.time() - t:.0f} s")
        theta = solve(half, a.ridge)
        for kind in POT_TYPES:
            test = [j for j, h in zip(jobs, held) if h and j[0] == kind]
            if a.test not in (None, kind) or len(test) < 2:
                continue
            test = [test[i] for i in np.unique(np.linspace(0, len(test) - 1, min(len(test), a.test_flops)).astype(int))]
            for name, later in (("assuming no later bets", False), ("values in use now", True), ("new values", theta)):
                print(f"\n{kind}, {len(test)} flops not used in the fit, {name}")
                table(list(pool.map(one_flop, [(*j, later) for j in test])))
    if a.dry_run or not a.short and (a.train or a.test):
        return
    saved = json.loads(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    saved.update({"ridge": a.ridge, "knots": KNOTS.tolist(), "theta_short" if a.short else "theta": np.round(solve(full, a.ridge), 5).tolist(),
                  "flops_short" if a.short else "flops": {k: sum(j[0] == k for j in use) for k in POT_TYPES if k in full}})
    FILE.write_text(json.dumps(saved), encoding="utf-8")
    print(f"\nwrote {FILE}")


if __name__ == "__main__":
    main()
