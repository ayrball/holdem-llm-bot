"""River call versus fold from hero cards, board and the public line through the raise."""
from contextlib import ExitStack, closing
from dataclasses import replace
from hashlib import sha256
from itertools import combinations
import json
import math
from pathlib import Path

import torch

from engine.deal import Deal, make_deal
from engine.hand import BB, Hand, V1G
from eval import check_raise_cost as source, hunl_rivals as rivals
from eval.cuda_equity import CudaEquity, IDS

f = source.f
ROOT = source.OUT.parent / "forecast_check_raise_ranges01"
REPORT = source.OUT / "report.json"
# Frozen check_raise_cost report digest recorded by check_raise_breakdown.
SOURCE = "56b8668c5a4f78bf28cfa3a4d5127d8576a8da8cabe0d545042b9111b5f189fe"
MODEL = "ce3ecc2cb8ebffa1fb3e0a7f11c79d0900b74008b55d85093e1915ff4dde6485"
MODES = ("exact", "translated", "uniform")
HANDS, HOLDINGS = 27, 990
TIE_BB = 1e-10


def pause():
    source.pause()
    if (ROOT / "PAUSE").exists():
        raise SystemExit("Paused river range evaluation")


def policy():
    # The release loader can assemble missing assets. Require both before opening it.
    model = rivals.ROOT / "bundle-model/HU200-v055-three-seed-blend.average.gz"
    cache = rivals.ROOT / "bundle-cache" / (
        MODEL + "-hu200-native-reopening-ordered-history-equity-k50-v1-compact-average-cache-v1")
    if not model.is_file() or not (cache / "manifest.json").is_file():
        raise ValueError("Expected the installed CFR-NLHE model and read-only cache")
    return rivals.Cfr()


def replay(deal, seat, prefix, price, pot):
    deck = make_deal(*map(int, deal.split(":"))).deck
    hero, board = deck[2*seat:2*seat+2], deck[4:9]
    unseen = tuple(c for c in IDS if c not in hero + board)
    if len(unseen) != 45:
        raise ValueError("Expected seven known cards")
    holes = hero + unseen[:2] if seat == 0 else unseen[:2] + hero
    game = Hand(Deal("synthetic", holes + board + unseen[2:]), 20000, V1G)
    queries = []
    for move in prefix:
        if game.actor != seat:
            snap = game.snapshot(game.actor)
            queries.append((snap, rivals.cfr_view(snap), move))
        game.apply(move)
    snap = game.snapshot(seat)
    check, bet, raise_ = snap.history[-3:]
    if (game.actor != seat or snap.street != 3 or snap.board != board
            or check.street != 3 or check.token != "check" or not bet.token.startswith("bet:")
            or not raise_.token.startswith(("raise:", "allin:"))
            or not {"call", "fold"}.issubset(snap.legal) or price <= 0
            or price != snap.bounds.call_add or pot != snap.pot + price):
        raise ValueError(f"Wrong river check-raise or price for {deal}")
    return hero, board, list(combinations(unseen, 2)), queries


def likelihood(model, snap, view, move, combo):
    menu, probs, _, info = model.distribution_with_telemetry(replace(view, hole_cards=combo))
    if not all(0 <= p <= 1 for p in probs) or abs(math.fsum(probs) - 1) > 1e-6:
        raise ValueError("Invalid CFR probabilities")
    matches = []
    for choice, p in zip(menu, probs, strict=True):
        a = choice.action
        if rivals.token(snap, a.kind.value, a.raise_to) == move:
            matches.append(p)
    mass = math.fsum(matches)
    if not 0 <= mass <= 1 + 1e-6:
        raise ValueError("Invalid observed action probability")
    return min(mass, 1.), MODES.index(info["mode"])


def posterior(model, queries, combos):
    results = []
    for i, pair in enumerate(combos):
        if i % 16 == 0:
            pause()
        for combo in (pair, pair[::-1]):
            results.append([likelihood(model, *query, combo) for query in queries])
    data = torch.tensor(results, device="cuda", dtype=torch.float64)
    p, mode = data.reshape(HOLDINGS, 2, len(queries), 2).unbind(-1)
    # Card order stays fixed across streets. The common prior factor 1/2 cancels.
    joint = p.log().sum(2)
    log_mass = torch.logsumexp(joint, dim=1)
    if not torch.isfinite(log_mass).any():
        raise ValueError("No CFR holding supports the observed line")
    weights = log_mass.softmax(0)
    if not torch.isfinite(weights).all() or (weights.sum() - 1).abs() > 1e-12:
        raise ValueError("Invalid normalized range")
    coverage = dict(supported=int(torch.isfinite(log_mass).sum()),
                    effective_holdings=float(weights.square().sum().reciprocal()),
                    order_sensitive=int((p[:, 0] != p[:, 1]).any(1).sum()),
                    queries=mode.numel(),
                    modes={name: int((mode == i).sum()) for i, name in enumerate(MODES)})
    return weights, coverage


def showdown(gpu, hero, board, combos):
    # Use CudaEquity's standard six-bit packing and keep both rank vectors on CUDA.
    cards = torch.tensor([[IDS[c] for c in (*hero, *pair, *board)] for pair in combos],
                         device="cuda", dtype=torch.int64)
    shifts = torch.arange(12, 42, 6, device="cuda")
    common = (cards[:, 4:] << shifts).sum(1)
    packed = cards[:, :4:2].T + (cards[:, 1:4:2].T << 6) + common
    ours, theirs = gpu.rank(packed.contiguous()).unbind(0)
    return ((ours - theirs).sign().double() + 1) / 2


def measure(gpu, model, deal, seat, prefix, price, pot):
    hero, board, combos, queries = replay(deal, seat, prefix, price, pot)
    if len(combos) != HOLDINGS:
        raise ValueError("Incomplete range")
    weights, coverage = posterior(model, queries, combos)
    shares = showdown(gpu, hero, board, combos)
    equity = torch.stack((shares.mean(), weights @ shares))
    # Folding is worth zero at this decision. Previous payments are sunk.
    ev = (equity * pot - price) / BB
    best = torch.where(ev.abs() <= TIE_BB, 0, ev.sign()).long()
    result = dict(deal=deal, seat=seat, step=len(prefix), hero=hero, board=board,
                  price=price, pot_if_called=pot, break_even=float(equity.new_tensor(price) / pot),
                  comparisons=shares.numel(), coverage=coverage, fold_ev_bb=0.)
    for i, key in enumerate(("uniform", "weighted")):
        result[key] = dict(equity=float(equity[i]), call_minus_fold_bb=float(ev[i]),
                           best=("fold", "tie", "call")[int(best[i]) + 1])
    return result


def summarize(rows):
    actions = ("fold", "call", "raise")
    actual = torch.tensor([actions.index(r["action"]) for r in rows], device="cuda")
    keys = ("uniform", "weighted")
    ev = torch.tensor([[r[k]["call_minus_fold_bb"] for k in keys] for r in rows],
                      device="cuda", dtype=torch.float64)
    choice = torch.where(ev.abs() <= TIE_BB, 0, ev.sign())
    # A recorded raise has no comparable EV in this two-action diagnostic.
    comparable = (actual[:, None] != 2) & (choice != 0)
    disagree = comparable & ((actual[:, None] == 1) != (choice > 0))
    flags = torch.where(comparable, disagree.long(), -1).tolist()
    for row, pair in zip(rows, flags, strict=True):
        for key, flag in zip(keys, pair, strict=True):
            row[key]["action_disagreement"] = None if flag < 0 else bool(flag)
    coverage = torch.tensor([[r["comparisons"], r["coverage"]["supported"],
                              r["coverage"]["order_sensitive"], r["coverage"]["queries"],
                              *(r["coverage"]["modes"][k] for k in MODES)] for r in rows],
                            device="cuda")
    if ((coverage[:, 0] != HOLDINGS).any() or (coverage[:, 1] <= 0).any()
            or (coverage[:, 1:3] > HOLDINGS).any() or (coverage < 0).any()
            or (coverage[:, 3] == 0).any() or (coverage[:, 3] % (2 * HOLDINGS) != 0).any()
            or (coverage[:, 3] != coverage[:, 4:].sum(1)).any()):
        raise ValueError("Incomplete holding or policy coverage")
    comparisons, supported, sensitive, queries, *modes = coverage.sum(0).tolist()
    stats = {}
    for i, group in enumerate((*actions, "all")):
        mask = actual == i if group != "all" else actual >= 0
        u, w = choice[mask].T
        group_stats = dict(hands=int(mask.sum()), range_disagreements=int((u*w < 0).sum()),
                           weighted_minus_uniform_bb=float((ev[mask, 1] - ev[mask, 0]).sum()))
        for j, key in enumerate(keys):
            pick = choice[mask, j]
            group_stats[key] = dict(call_minus_fold_bb=float(ev[mask, j].sum()),
                                    calls=int((pick > 0).sum()), folds=int((pick < 0).sum()),
                                    ties=int((pick == 0).sum()), action_disagreements=int(disagree[mask, j].sum()),
                                    comparable=int(comparable[mask, j].sum()))
        stats[group] = group_stats
    return dict(comparisons=comparisons, supported=supported, order_sensitive=sensitive,
                queries=queries, modes=dict(zip(MODES, modes)), groups=stats)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def inputs(raw):
    if sha256(raw).hexdigest() != SOURCE:
        raise ValueError("Changed frozen check-raise report")
    base = Path(__file__).resolve().parents[1]
    files = ("eval/check_raise_ranges.py", "eval/hunl_rivals.py", "eval/cuda_equity.py",
             "engine/hand.py", "engine/deal.py", "engine/cards.py", "engine/menus.py")
    return dict(source=SOURCE, cfr=rivals.CFR, model=MODEL, gpu=torch.cuda.get_device_name(),
                code={name: sha256((base / name).read_bytes()).hexdigest() for name in files})


def publish(path, data):
    pause()
    if path.exists():
        raise FileExistsError(path)
    f.cm.publish(path, data)


def run():
    pause()
    torch.set_num_threads(1)
    gpu = CudaEquity()
    out = ROOT / "report.json"
    raw = REPORT.read_bytes()
    config = inputs(raw)
    entries = [r for r in json.loads(raw)["rows"] if r["street"] == "river"]
    if len(entries) != HANDS or len({(r["deal"], r["seat"]) for r in entries}) != HANDS:
        raise ValueError("Expected 27 distinct river decisions")
    complete = out.exists()
    rows = []
    with ExitStack() as stack:
        rival = None
        for i, r in enumerate(entries):
            pause()
            path = ROOT / f"spot-{i:02d}.json"
            if path.exists():
                saved = f.deep.read(path)
                row = saved["row"]
                if saved["signature"] != digest([config, i, row]):
                    raise ValueError(f"Incompatible checkpoint {path}")
            else:
                if complete:
                    raise ValueError(f"Missing checkpoint for completed report: {path}")
                if rival is None:
                    rival = stack.enter_context(closing(policy()))
                step = r["step"]
                prefix = r["observed"].split("/", step)[:step]
                row = measure(gpu, rival.model, r["deal"], r["seat"], prefix,
                              r["price"], r["pot_if_called"])
                publish(path, dict(row=row, signature=digest([config, i, row])))
            if any(row[k] != r[k] for k in ("deal", "seat", "step", "price", "pot_if_called")):
                raise ValueError(f"Wrong river checkpoint {path}")
            rows.append(dict(row, action=r["action"]))
            print(i + 1, "/", HANDS, row["deal"], row["coverage"]["supported"], "supported", flush=True)
    pause()
    summary = summarize(rows)
    if inputs(REPORT.read_bytes()) != config:
        raise ValueError("Inputs changed during evaluation")
    report = dict(inputs=config, hands=HANDS, summary=summary, rows=rows)
    if complete:
        if digest(f.deep.read(out)) != digest(report):
            raise ValueError(f"Stale or inconsistent river report: {out}")
        print("Verified completed report", out)
        return
    publish(out, report)
    print(out, summary)


if __name__ == "__main__":
    pause()
    ROOT.mkdir(parents=True, exist_ok=True)
    with f.cm.lt.pc.writer_lock(ROOT):
        run()
