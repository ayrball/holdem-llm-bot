"""Price two recorded river raises against the frozen local CFR reply policy."""
from contextlib import closing
from dataclasses import replace
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import torch

from engine.deal import Deal
from engine.hand import BB, Hand, V1G
from eval import check_raise_ranges as ranges, river_range_practice as practice
from eval.cuda_equity import CudaEquity, IDS
from eval.hunl_rivals import cfr_view, token
from oracle.precompute import writer_lock

ROOT = practice.CANDIDATES / "river_reraise01"
PLANS = ("fold_to_reraise", "call_reraise", "best_by_size")
N = ranges.HOLDINGS


def pause():
    practice.pause()
    if (ROOT / "PAUSE").exists():
        raise SystemExit("Paused river reraise analysis")


def inputs():
    raw = [p.read_bytes() for p in practice.FILES]
    entries = practice.verify_reports(raw)
    frozen = ranges.inputs(raw[0])
    if frozen != json.loads(raw[1])["inputs"]:
        raise ValueError("Changed range evaluator or policy")
    raises = []
    for number, spot, label, move in entries:
        if move["observed"] == "raise":
            prefix = spot["observed"].split("/", spot["step"])[:spot["step"]]
            raises.append((number, label, prefix, move["token"]))
    if len(raises) != 2:
        raise ValueError("Expected two recorded river raises")
    config = dict(ranges=frozen, reports=[sha256(data).hexdigest() for data in raw],
                  runner=sha256(Path(__file__).read_bytes()).hexdigest(),
                  verifier=sha256(Path(practice.__file__).read_bytes()).hexdigest())
    return config, raises


def replay(label, prefix, raise_token):
    hero, board = tuple(label["hero"]), tuple(label["board"])
    pool = tuple(c for c in IDS if c not in hero + board)
    if len(pool) != 45 or label["seat"] != 1 or len(prefix) != label["step"]:
        raise ValueError("Wrong public cards, seat or step")
    game = Hand(Deal("synthetic", pool[:2] + hero + board + pool[2:]), 20000, V1G)
    queries = []
    for action in prefix:
        if game.actor == 0:
            snap = game.snapshot(0)
            queries.append((snap, cfr_view(snap), action))
        game.apply(action)
    root = game.snapshot(1)
    check, bet, raise_ = root.history[-3:]
    if (game.actor != 1 or root.board != board or check.street != 3 or check.token != "check"
            or not bet.token.startswith("bet:") or not raise_.token.startswith("raise:")
            or root.bounds.call_add != label["price"] or root.pot + label["price"] != label["pot_if_called"]
            or raise_token not in root.legal or not raise_token.startswith("raise:")):
        raise ValueError("Wrong river decision")
    wager = game.apply(raise_token)
    reply = game.snapshot(0)
    if (game.actor != 0 or reply.pot != root.pot + wager.add
            or reply.bounds.call_add != wager.add - label["price"]):
        raise ValueError("Wrong reply price")
    return root, reply, queries, list(combinations(pool, 2))


def tensor(data):
    return torch.tensor(data, dtype=torch.float64, device="cuda")


def check(actual, reference, tolerance=1e-10):
    if not torch.isfinite(actual).all() or ((actual - reference).abs() > tolerance).any():
        raise ValueError("Inconsistent river probabilities or values")


def query(model, reply, queries, combos, frozen):
    view = cfr_view(reply)
    history, replies, modes = [], [], []
    menu = None
    for i, pair in enumerate(combos):
        if i % 16 == 0:
            pause()
        for combo in (pair, pair[::-1]):
            history.append([ranges.likelihood(model, *q, combo) for q in queries])
            choices, probs, _, info = model.distribution_with_telemetry(replace(view, hole_cards=combo))
            actions = tuple(token(reply, c.action.kind.value, c.action.raise_to) for c in choices)
            if menu is None:
                menu = actions
            if actions != menu or len(probs) != len(menu) or not {"call", "fold"}.issubset(menu):
                raise ValueError("Inconsistent public reply menu")
            replies.append(list(probs))
            modes.append(ranges.MODES.index(info["mode"]))

    p, prefix_modes = tensor(history).unbind(-1)
    q, mode = tensor(replies), tensor(modes)
    if len(combos) != N or not ((q >= 0) & (q <= 1)).all():
        raise ValueError("Incomplete enumeration or invalid reply probability")
    sums = q.sum(1, keepdim=True)
    check(sums, 1., 1e-6)
    # Merge menu aliases only after translating them to public wager amounts.
    moves = list(dict.fromkeys(menu))
    q = (q / sums) @ tensor([[action == move for move in moves] for action in menu])
    check(q.sum(1), 1.)

    # Each ordered pair has equal prior mass. Never average the two orders
    # independently at different decisions, including the final reply.
    log_reach = p.log().sum(1)
    live = torch.isfinite(log_reach)
    if not live.any():
        raise ValueError("No holding supports the observed betting line")
    reach = log_reach.softmax(0)
    check(reach.sum(), 1.)
    joint = reach[:, None] * q
    check(joint.sum(), 1.)

    def counts(ids):
        return {name: int((ids == i).sum()) for i, name in enumerate(ranges.MODES)}

    supported = int(live.view(N, 2).any(1).sum())
    if (supported != frozen["supported"] or prefix_modes.numel() != frozen["queries"]
            or counts(prefix_modes) != frozen["modes"]):
        raise ValueError("Changed prefix coverage")
    coverage = dict(holdings=N, ordered_holdings=2*N, supported_holdings=supported,
                    unsupported_holdings=N-supported, prefix_queries=prefix_modes.numel(),
                    reply_queries=mode.numel(), non_exact_reply_mass=float(reach[mode != 0].sum()),
                    zero_reach_orders=int((~live).sum()), prefix_modes=counts(prefix_modes),
                    reply_modes=counts(mode), reachable_reply_modes=counts(mode[live]),
                    reply_mass_by_mode={name: float(reach[mode == i].sum())
                                        for i, name in enumerate(ranges.MODES)},
                    max_reply_normalization_error=float((sums - 1).abs().max()))
    if (mode != 0).any() or (prefix_modes != 0).any():
        print("Non-exact CFR queries included", coverage, flush=True)
    return moves, joint, coverage


def evaluate(root, reply, moves, joint, shares, label):
    # Use chips until the last conversion. All payments before root are sunk.
    mass = joint.sum(0)
    share_mass = shares @ joint
    equity = share_mass.sum()
    call = (equity * label["pot_if_called"] - label["price"]) / BB
    check(mass.sum(), 1.)
    check(equity, label["weighted"]["equity"])
    check(call, label["weighted"]["call_minus_fold_bb"])
    if not ((share_mass >= 0) & (share_mass <= mass + 1e-12)).all():
        raise ValueError("Invalid joint showdown shares")

    wager = reply.history[-1].add
    # The public raise target fixes both additional payments in equal-stack heads-up play.
    sizes = [int(m.split(":")[1]) if ":" in m else None for m in moves]
    extra = tensor([size - reply.bets[1] if size is not None else 0 for size in sizes])
    folded = torch.tensor([m == "fold" for m in moves], device="cuda")
    reraised = torch.tensor([size is not None for size in sizes], device="cuda")
    rival_add = torch.where(folded, 0., reply.bounds.call_add + extra)
    if ((extra[reraised] <= 0).any() or (extra > reply.stacks[1]).any()
            or (rival_add > reply.stacks[0]).any()):
        raise ValueError("Unpayable reraise")
    final_pot = reply.pot + rival_add + extra
    check(final_pot[~folded], 2 * (20000 - reply.stacks[1] + extra[~folded]))
    supported = mass > 0
    conditional = share_mass / torch.where(supported, mass, 1.)
    call_net = torch.where(folded, root.pot, conditional * final_pot - wager - extra)
    fold_net = torch.where(reraised, -wager, call_net)
    # Pick once per public size, after integrating all holdings behind that size.
    net = torch.stack((fold_net, call_net, torch.maximum(fold_net, call_net)), dim=1) / BB
    values = mass @ net
    # Check against joint chip totals without dividing by the reply probability.
    call_mass = torch.where(folded, mass * root.pot, share_mass * final_pot - mass * (wager + extra))
    fold_mass = torch.where(reraised, -mass * wager, call_mass)
    check(values, torch.stack((fold_mass, call_mass, torch.maximum(fold_mass, call_mass))).sum(1) / BB)
    details = []
    for i, move in enumerate(moves):
        live = bool(supported[i])
        choice = None
        if live and reraised[i]:
            choice = "call" if call_net[i] > fold_net[i] else "fold"
        details.append(dict(reply=move, raise_to=sizes[i], rival_add=int(rival_add[i]),
                            hero_call_add=int(extra[i]), pot_if_called=None if folded[i] else int(final_pot[i]),
                            probability=float(mass[i]), supported=live,
                            conditional_share=float(conditional[i]) if live else None,
                            best_response=choice, net_bb=dict(zip(PLANS, net[i].tolist())) if live else None))
    ev = dict(fold=0., call=float(call), **dict(zip(PLANS, values.tolist())))
    return float(equity), ev, details


def measure(gpu, model, number, label, prefix, raise_token):
    pause()
    root, reply, queries, combos = replay(label, prefix, raise_token)
    moves, joint, coverage = query(model, reply, queries, combos, label["coverage"])
    pause()
    shares = ranges.showdown(gpu, root.hole_own, root.board, combos).repeat_interleave(2)
    equity, ev, details = evaluate(root, reply, moves, joint, shares, label)
    return dict(number=number, hero=root.hole_own, board=root.board, prefix=prefix,
                pot_before=root.pot, price=root.bounds.call_add, pot_if_called=label["pot_if_called"],
                weighted_share=equity, frozen_call_bb=label["weighted"]["call_minus_fold_bb"],
                recorded_raise=raise_token, hero_raise_add=reply.history[-1].add,
                coverage=coverage, ev_bb=ev, replies=details)


def run():
    pause()
    gpu = CudaEquity()
    torch.set_num_threads(1)
    config, raises = inputs()
    path = ROOT / "report.json"
    if path.exists():
        saved = json.loads(path.read_bytes())
        signature = saved.pop("signature")
        if saved["inputs"] != config or signature != ranges.digest(saved) or len(saved["rows"]) != 2:
            raise ValueError("Preserving incompatible reraise report")
        print("Verified existing report", path)
        return
    pause()
    with closing(ranges.policy()) as rival:
        rows = [measure(gpu, rival.model, *spot) for spot in raises]
    report = dict(inputs=config, chips_per_bb=BB, rows=rows, notes=[
        "Amounts use chips unless marked BB. Each EV starts before the recorded hero raise.",
        "Only the initial raise comes from deep01. The three continuation plans are hypothetical.",
        "The best plan uses only the public reply size. Equal values favor folding.",
        "All modes use the pinned policy, including translated and uniform replies when present.",
        "A zero-probability reply has no conditional estimate. Fold replies return the original pot."])
    report["signature"] = ranges.digest(report)
    pause()
    if inputs()[0] != config:
        raise ValueError("Inputs changed during evaluation")
    with NamedTemporaryFile(dir=ROOT, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        temp.write_text(json.dumps(report, allow_nan=False, indent=2), encoding="utf-8")
        pause()
        os.link(temp, path)
    finally:
        temp.unlink()
    print(path, [(r["number"], r["ev_bb"], r["coverage"]) for r in rows])


if __name__ == "__main__":
    pause()
    ROOT.mkdir(parents=True, exist_ok=True)
    with writer_lock(ROOT):
        run()
