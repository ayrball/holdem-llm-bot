"""Compare the sampled river reply with both frozen distributions at the same decision."""
from hashlib import sha256
import json
import math
from pathlib import Path
from unittest.mock import patch

import torch

from engine.deal import Deal
from engine.hand import Hand, V1G
from eval import check_raise_ranges as ranges
from eval.cuda_equity import CudaEquity, IDS

f = ranges.f
ROOT = ranges.ROOT.parent / "forecast_check_raise_mix01"
RANGES = ranges.ROOT / "report.json"
POLICIES = ("baseline", "deep01")
ACTIONS = ("fold", "call", "raise")
# Historical signature in flop_pair01/cfr/pair00.json and pair11.json.
CFR_PAIR = "f77f8fd6ed91aa96c76125c4f7bddfd69c0cd755930662ce73e7308fcc252a07"


def pause():
    ranges.pause()
    if (ROOT / "PAUSE").exists():
        raise SystemExit("Paused river policy comparison")


def verified_ranges():
    # Use the completed-report path only. Never fill a missing range checkpoint.
    raw = RANGES.read_bytes()
    with (patch.object(ranges, "policy", side_effect=ValueError("Missing range results")),
          patch.object(ranges, "publish", side_effect=ValueError("Range report required"))):
        ranges.run()
    if raw != RANGES.read_bytes():
        raise ValueError("Range report changed during verification")
    return raw


def verified_parser(parent):
    # Match flop_pair.signature("cfr") using the already verified forecast parent.
    # Hash the same parser bytes for the historical comparison and the new report.
    header = f.deep.read(f.pilot.ROOT / "cfr/pair00.json")
    if (header["opponent"] != "cfr" or header["seed"] != f.pilot.SEED
            or header["signature"] != CFR_PAIR):
        raise ValueError("Changed historical CFR pilot header")
    pilot = Path(f.pilot.__file__)
    parser = pilot.with_name("loss_audit.py").read_bytes()
    digest = sha256(parent.encode())
    digest.update(pilot.read_bytes())
    digest.update(pilot.with_name("cycle_report.py").read_bytes())
    digest.update(parser)
    digest.update(pilot.with_name("wiz_cycle.py").read_bytes())
    if digest.hexdigest() != CFR_PAIR:
        raise ValueError("Profile parser or other signed CFR pilot input changed")
    return sha256(parser).hexdigest()


def inputs(raw):
    frozen = ranges.REPORT.read_bytes()
    if ranges.inputs(frozen) != json.loads(raw)["inputs"] or raw != RANGES.read_bytes():
        raise ValueError("Changed river inputs")
    cost = json.loads(frozen)
    config = f.config()
    if (config != f.deep.read(f.ROOT / "config.json") or not (f.ROOT / "complete.json").is_file()
            or f.deep.read(f.deep.ROOT / "choice.json")["round"] != 3
            or f.deep.read(f.deep.pm.ROOT / "selected.json")["round"] != 4):
        raise ValueError("Changed forecast or frozen policy")
    parser_hash = verified_parser(config["parents"]["cfr"])

    # Authenticate the same bytes used for profile replay. No showdown settlement needed.
    sessions = []
    digest = sha256()
    for name in f.deep.NAMES:
        for block in range(f.BLOCKS):
            pause()
            data = (f.ROOT / f"{name}-{block:02d}.json").read_bytes()
            digest.update(sha256(data).digest())
            if name == "cfr":
                sessions.append(data)
    if digest.hexdigest() != cost["source"] or len(sessions) != f.BLOCKS:
        raise ValueError("Changed forecast histories")
    paths = (Path(__file__), Path(f.deep.__file__))
    signature = dict(forecast=config, dataset=cost["source"], source=ranges.SOURCE,
                     ranges=sha256(raw).hexdigest(), cfr_pair=CFR_PAIR,
                     code={p.name: sha256(p.read_bytes()).hexdigest() for p in paths})
    signature["code"]["loss_audit.py"] = parser_hash
    spots = [r for r in cost["rows"] if r["street"] == "river"]
    return signature, sessions, spots


def category(move):
    if move.startswith(("raise:", "allin:")):
        return "raise"
    if move not in ("fold", "call"):
        raise ValueError(f"Unexpected river reply {move}")
    return move


def probabilities(mix, legal):
    if (not set(mix).issubset(legal) or not all(0 <= p <= 1 for p in mix.values())
            or abs(math.fsum(mix.values()) - 1) > 1e-5):
        raise ValueError("Invalid river distribution")
    return [math.fsum(p for move, p in mix.items() if category(move) == action)
            for action in ACTIONS]


def replay(bot, key, seat, hero, board, prefix, price, pot):
    # The synthetic deck contains only the known cards and a canonical unseen suffix.
    unseen = tuple(c for c in IDS if c not in hero + board)
    if len(unseen) != 45:
        raise ValueError("Invalid hero cards or board")
    holes = hero + unseen[:2] if seat == 0 else unseen[:2] + hero
    game = Hand(Deal("synthetic", holes + board + unseen[2:]), 20000, V1G,
                action_key=f"hunl01/{key}/{seat}")
    for token in prefix:
        game.apply(token)
    s = game.snapshot(seat)
    if (game.actor != seat or s.street != 3 or s.hole_own != hero or s.board != board
            or s.bounds.call_add != price or s.pot + price != pot or pot < f.lp.BIG_POT
            or not {"fold", "call"}.issubset(s.legal) or bot.profile.n < 4):
        raise ValueError(f"Wrong river state for {key}")

    # Capture the exact adaptive policy passed into the specialist, once.
    decide = bot.base.decide
    before = []

    def capture(snapshot, arm):
        mix, source = decide(snapshot, arm)
        before.append(probabilities(mix, snapshot.legal))
        return mix, source

    with patch.object(bot.base, "decide", capture):
        mix, source = bot.decide(s, "calibrated")
    baseline, = before
    # Sample the original ordered token mix before combining raise sizes for scoring.
    move = f.cm.riverlab.pick(mix, game.rng_u())
    return move, baseline, probabilities(mix, s.legal), source


def collect(sessions, spots, labels):
    pending = {}
    for spot, label in zip(spots, labels, strict=True):
        if any(spot[k] != label[k] for k in ("deal", "seat", "step", "price", "pot_if_called")):
            raise ValueError("Mismatched decision or range label")
        pending[spot["deal"], spot["seat"]] = (spot, label)
    if len(pending) != ranges.HANDS:
        raise ValueError("Incomplete river set")

    bot = f.lp.restore(f.deep.baseline(), 3)
    rows = []
    for block, data in enumerate(sessions):
        pause()
        batch = json.loads(data)
        if (batch["opponent"] != "cfr" or batch["seed"] != f.SEED + block
                or len(batch["rows"]) != 2 * f.cm.BLOCK):
            raise ValueError("Wrong forecast block")
        bot.reset()
        for j, hand in enumerate(batch["rows"]):
            index, leg = divmod(j, 2)
            key, seat = hand["deal"], hand["seat"]
            bot.start(f"leg{leg}")
            if (seat != (index + leg) % 2 or hand["prior_hands"] != index
                    or bot.profile.n != index or hand["arm"] != "large"
                    or key != batch["rows"][2*index]["deal"]):
                raise ValueError("Crossed or incomplete leg histories")
            match = pending.pop((key, seat), None)
            if match:
                pause()
                spot, label = match
                step = spot["step"]
                if block != spot["block"] or hand["actions"] != spot["observed"]:
                    raise ValueError(f"Changed public history for {key}")
                tokens = hand["actions"].split("/")
                move, base, full, source = replay(
                    bot, key, seat, tuple(label["hero"]), tuple(label["board"]),
                    tokens[:step], spot["price"], spot["pot_if_called"])
                if (move != tokens[step] or category(move) != spot["action"]
                        or category(move) != label["action"]):
                    raise ValueError(f"Original deep01 reply did not replay for {key}")
                rows.append(dict(deal=key, seat=seat, block=block, leg=leg, prior_hands=index,
                                 step=step, source=source, observed=category(move), token=move,
                                 baseline=base, deep01=full, weighted=label["weighted"]))
            # Only the completed public hand updates its own leg, after any decision.
            bot.observe(hand["actions"], 1-seat)
    if pending or len(rows) != ranges.HANDS:
        raise ValueError("Missing river decisions")
    return rows


def score(rows):
    p = torch.tensor([[r[k] for k in POLICIES] for r in rows], device="cuda", dtype=torch.float64)
    ev = torch.tensor([r["weighted"]["call_minus_fold_bb"] for r in rows],
                      device="cuda", dtype=torch.float64)
    observed = torch.tensor([ACTIONS.index(r["observed"]) for r in rows], device="cuda")
    if not torch.isfinite(ev).all() or (ev.abs() <= ranges.TIE_BB).any():
        raise ValueError("Expected a strict call or fold preference on each river")
    best = (ev > 0).long()
    raised = observed == 2
    disagree = ~raised & (observed != best)
    sampled = torch.where(disagree, ev.abs(), 0.)

    def probability(action):
        return p.gather(2, action[:, None, None].expand(-1, len(POLICIES), 1)).squeeze(2)

    right, wrong = probability(best), probability(1-best)
    taken = probability(observed)
    # Keep the original probability mass. A raise has no price in this comparison.
    cost = wrong * ev.abs()[:, None]
    delta = cost[:, 1] - cost[:, 0]
    minority = taken[:, 1] < .5
    less_likely = taken[:, 1] < right[:, 1]
    if not torch.isfinite(cost).all() or (taken[:, 1] <= 0).any():
        raise ValueError("Invalid expected cost or impossible observed move")
    for i, row in enumerate(rows):
        label = row.pop("weighted")
        mismatch = None if raised[i] else bool(disagree[i])
        if label["best"] != ACTIONS[int(best[i])] or label["action_disagreement"] != mismatch:
            raise ValueError("Weighted choice disagrees with the verified report")
        row["weighted"] = dict(best=label["best"], call_minus_fold_bb=float(ev[i]))
        row["sample"] = dict(disagreement=mismatch, cost_bb=None if raised[i] else float(sampled[i]),
                             minority=bool(minority[i]),
                             less_likely_than_best=None if raised[i] else bool(less_likely[i]))
        for j, name in enumerate(POLICIES):
            row[name] = dict(probabilities=dict(zip(ACTIONS, row[name], strict=True)),
                             p_observed=float(taken[i, j]), p_best=float(right[i, j]),
                             p_worse=float(wrong[i, j]), expected_cost_bb=float(cost[i, j]))
        row["specialist_cost_change_bb"] = float(delta[i])

    def largest(values):
        order = values.argsort(descending=True, stable=True)[:5].tolist()
        return [dict(deal=rows[i]["deal"], seat=rows[i]["seat"], cost_bb=float(values[i]))
                for i in order if values[i] > 0]

    stats = dict(replayed=len(rows), comparable=int((~raised).sum()), unpriced_raises=int(raised.sum()),
                 sampled_cost_bb=float(sampled.sum()), largest_sampled_costs=largest(sampled),
                 disagreements=int(disagree.sum()),
                 minority_disagreements=int((disagree & minority).sum()),
                 less_likely_disagreements=int((disagree & less_likely).sum()),
                 disagreement_deals=[rows[i]["deal"] for i in disagree.nonzero().flatten().tolist()],
                 specialist_cost_change_bb=float(delta.sum()),
                 specialist_change_on_disagreements_bb=float(delta[disagree].sum()),
                 largest_increases=largest(delta), largest_savings=largest(-delta))
    for j, name in enumerate(POLICIES):
        stats[name] = dict(expected_cost_bb=float(cost[:, j].sum()),
                           cost_on_comparable_bb=float(cost[~raised, j].sum()),
                           cost_on_disagreements_bb=float(cost[disagree, j].sum()),
                           mean_p_best=float(right[:, j].mean()), mean_p_worse=float(wrong[:, j].mean()),
                           mean_p_raise=float(p[:, j, 2].mean()), largest_costs=largest(cost[:, j]))
    return stats


def run():
    pause()
    torch.set_num_threads(1)
    gpu = CudaEquity()
    raw = verified_ranges()
    config, sessions, spots = inputs(raw)
    with (patch.object(f.cm.riverlab, "random_hand_equity", gpu.equity),
          patch.object(f.cm.riverlab, "cannot_lose", gpu.cannot_lose)):
        rows = collect(sessions, spots, json.loads(raw)["rows"])
    if not gpu.samples:
        raise ValueError("No CUDA equity comparisons")
    pause()
    summary = score(rows)
    if inputs(raw)[0] != config:
        raise ValueError("Inputs changed during river replay")
    report = dict(inputs=config, comparisons=gpu.samples, summary=summary, rows=rows,
                  notes=["Baseline uses the same history before the large-pot specialist.",
                         "Minority means the observed action category had deep01 probability below 0.5.",
                         "Cost covers only the worse call or fold. Raises keep their full probability.",
                         "Policy totals cover all 27 decisions. Comparable totals exclude recorded raises.",
                         "Positive specialist cost change means deep01 costs more than baseline."])
    out = ROOT / "report.json"
    pause()
    if out.exists():
        if ranges.digest(f.deep.read(out)) != ranges.digest(report):
            raise ValueError(f"Preserving incompatible report {out}")
        print("Verified completed report", out)
    else:
        f.cm.publish(out, report)
    print(out, summary)


if __name__ == "__main__":
    pause()
    ROOT.mkdir(parents=True, exist_ok=True)
    with f.cm.lt.pc.writer_lock(ROOT):
        run()
