"""How good is the flop stand-in (oracle/checkdown.py)? Compare it with flops solved for real.

    python -m eval.standin --library data/precompute --pot-type srp200_lab --flops 40

At every flop decision of a solved flop, both players' whole ranges are played the stand-in's way for that one
decision and scored with the real solution's EVs. This is the cost of a single decision with perfect play afterwards; it
does not include what a counter-strategy could win. Replies to a big-blind bet are left out: the stand-in never makes one. The second table asks whether the stand-in's own EVs can be trusted to call
an action a mistake. The stand-in was fitted to these flops; eval/fit_later_streets.py tests it on flops it has not seen.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from agent.preflop import harmonic
from engine.cards import card_str, combo_index, parse_cards
from oracle.checkdown import CheckdownSolve, find_action
from oracle.flop_library import LINES, FlopLibrary, LibrarySolve, _load
from oracle.pfs_client import Spot

POT_TYPES = {"srp200_lab": (500, 19750), "3bp200_lab": (1750, 19125), "4bp200_lab": (3850, 18075),
             "limp200_lab": (200, 19900), "limpraise200_lab": (700, 19650)}       # pot, stack behind
STEPS = (30, 50, 100, 200)       # chips


def _to(tok):
    return int(tok.partition(":")[2]) if ":" in tok else None


def on_real_menu(node, strategy: np.ndarray, actions, real) -> np.ndarray:
    """The stand-in's strategy (actions x hands) in terms of the real solution's actions."""
    out = np.zeros((len(real), strategy.shape[1]))
    pot = node.pot
    tos = {i: _to(t) for i, t in enumerate(real) if ":" in t}
    passive = next(i for i, t in enumerate(real) if t in ("check", "call"))
    for tok, row in zip(actions, strategy):
        i = find_action(real, tok)
        if i is not None:
            out[i] += row
        elif not tos:
            out[passive] += row                     # no raise left in the real menu
        else:
            j = min(tos, key=lambda k: abs(tos[k] - _to(tok)))
            f = harmonic(0.0, tos[j] / pot, _to(tok) / pot) if _to(tok) < tos[j] else 0.0
            out[passive] += f * row
            out[j] += (1 - f) * row
    return out


def one_flop(job) -> list[dict]:
    kind, path, board, exploit, later = job
    real = LibrarySolve(_load(path), {s: s for s in "shdc"}, board, exploit)
    root = real.node()
    fake = CheckdownSolve(Spot(board, *POT_TYPES[kind], root.range(0), root.range(1)), later=later)
    rows, stack = [], [()]
    whole = None
    while stack:
        hist = stack.pop()
        a, b = real.node(hist), fake.node(hist)
        p = a.player
        sa, sb = a._d["seats"][p], b._d["seats"][p]
        where = {c: i for i, c in enumerate(sb["combos"])}
        keep = [i for i, c in enumerate(sa["combos"]) if c in where]
        take = [where[sa["combos"][i]] for i in keep]
        w = np.array(sa["matchups"])[keep]
        whole = whole or w.sum()
        ev, mix = np.array(a._d["action_ev"])[:, keep], np.array(a._d["strategy"])[:, keep]
        theirs = np.array(b._d["strategy"])[:, take]
        mapped = on_real_menu(a, theirs, b.actions, a.actions)
        passive = next(i for i, t in enumerate(a.actions) if t in ("check", "call"))
        best = ev.max(0)
        cost = lambda s: float((w * (best - (s * ev).sum(0))).sum() / w.sum())
        flags = []
        common = [(i, find_action(b.actions, t)) for i, t in enumerate(a.actions)]
        fake_ev = np.array(b._d["action_ev"])[:, take]
        fake_best = fake_ev.max(0)
        for i, j in common:
            if j is not None:
                flags.append((w, best - ev[i], fake_best - fake_ev[j]))
        grid = [[(float(sum(x[(f > t) & (r > 30)].sum() for x, r, f in flags)), float(sum(x[f > t].sum() for x, r, f in flags)),
                  float(sum(x[r > t].sum() for x, r, f in flags)), float(sum(x[(r > t) & (f > 30)].sum() for x, r, f in flags)))] for t in STEPS]
        rows.append({"board": board, "seat": p, "facing": "fold" in a.actions, "share": w.sum() / whole, "solver": cost(mix), "standin": cost(mapped),
                     "passive": cost(np.eye(len(a.actions))[passive][:, None]), "random": cost(np.full_like(mix, 1 / len(a.actions))),
                     "aggr_real": float((w * mix[[i for i, t in enumerate(a.actions) if ":" in t]].sum(0)).sum() / w.sum()) if any(":" in t for t in a.actions) else 0.0,
                     "aggr_fake": float((w * mapped[[i for i, t in enumerate(a.actions) if ":" in t]].sum(0)).sum() / w.sum()) if any(":" in t for t in a.actions) else 0.0,
                     "grid": np.array(grid)[:, 0] / w.sum()})
        stack += [(*hist, t) for t in a.actions if t != "fold" and (hist or ":" not in t) and _follows(real, fake, (*hist, t))]
    return rows


def _follows(real, fake, hist) -> bool:
    try:
        return real.node(hist).kind == fake.node(hist).kind == "action"
    except Exception:
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--library", default="data/precompute")
    ap.add_argument("--pot-type", default="3bp200_lab", choices=POT_TYPES)
    ap.add_argument("--flops", type=int, default=40)
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    lib = FlopLibrary(a.library)
    jobs = [(a.pot_type, path, "".join(card_str(c) for c in _cards(key[1])), e, True) for key, (path, e) in lib.files.items() if key[0] == a.pot_type]
    jobs = [jobs[i] for i in np.unique(np.linspace(0, len(jobs) - 1, min(a.flops, len(jobs))).astype(int))]
    with ProcessPoolExecutor(a.workers) as pool:
        flops = list(pool.map(one_flop, jobs))
    print(f"{len(flops)} solved flops, {a.pot_type}. Cost per decision in bb (1 bb = 100 chips), +/- 95% over flops\n")
    table(flops)
    grid = sum(r["share"] * r["grid"] for f in flops for r in f)
    print("\nCan its EVs point out mistakes? (a real mistake costs over 0.3 bb)")
    for t, (hit, flagged, real, found) in zip(STEPS, grid):
        print(f"  it says over {t/100:.1f} bb: really a mistake {hit/flagged:.0%} | real ones over {t/100:.1f} bb that it also flags {found/real:.0%}")


def table(flops: list[list[dict]]) -> None:
    print(f"{'decision':<26}{'solver':>8}{'stand-in':>16}{'check/call':>12}{'random':>8}   bets or raises: solver, stand-in")
    kinds = {"big blind acts first": lambda r: r["seat"] == 0 and not r["facing"], "button after a check": lambda r: r["seat"] == 1 and not r["facing"],
             "facing a bet or raise": lambda r: r["facing"], "all": lambda r: True}
    for name, pick in kinds.items():
        per = np.array([[np.average([r[k] for r in f if pick(r)], weights=[r["share"] for r in f if pick(r)])
                         for k in ("solver", "standin", "passive", "random", "aggr_real", "aggr_fake")] for f in flops])
        m, half = per.mean(0), 1.96 * per[:, 1].std(ddof=1) / len(per) ** 0.5
        print(f"{name:<26}{m[0]/100:>8.2f}{m[1]/100:>9.2f} +/-{half/100:>4.2f}{m[2]/100:>11.2f}{m[3]/100:>8.2f}   {m[4]:.0%}, {m[5]:.0%}")


def _cards(key):
    from engine.cards import card_id
    return sorted((c if isinstance(c, int) else card_id(c) for c in key), reverse=True)


if __name__ == "__main__":
    main()
