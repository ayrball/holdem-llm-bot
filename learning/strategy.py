"""Offline imitation of v1g solver strategies for heads-up 200 BB pots."""
from __future__ import annotations

import gzip
import json
import math
import pickle
import random
import sys
import zlib
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from engine.hand import Snapshot

ROOT = Path(__file__).resolve().parents[1] / "data"
MODEL = ROOT / "models" / "strategy.pt"
SEED = 723
SPLITS = ("train", "validation", "test")


def manifests(root):
    seen = set()
    result = {}
    for split in SPLITS:
        with (root / split / "manifest.jsonl").open() as f:
            rows = [json.loads(line) for line in f]
        groups = {r["flop_class"] for r in rows}
        if not groups or groups & seen or any(r["split"] != split for r in rows):
            raise ValueError("Missing or overlapping flop groups")
        seen.update(groups)
        result[split] = rows
    return result


def sample_file(path, rng):
    # Read the compact clean header first. Decode hands only for selected nodes.
    bins = defaultdict(list)
    with gzip.open(path) as f:
        for line in f:
            head, sep, _ = line.partition(b',"hands":')
            node = json.loads(head + b"}" if sep else line)
            kinds = tuple(a["kind"] for a in node["actions"])
            bins[node["street"], node["player"], kinds].append(line)
    for (street, _, _), lines in bins.items():
        for line in rng.sample(lines, min(len(lines), (8, 6, 10)[street])):
            node = json.loads(line)
            hands = node["hands"]
            node["hands"] = rng.sample(hands, min(len(hands), (128, 32, 24)[street]))
            yield node


def sample(split, rows, root=ROOT / "clean"):
    rng = random.Random(SEED + SPLITS.index(split))
    for i, row in enumerate(rows, 1):
        pot = {"srp200_lab": 500, "3bp200_lab": 1750}[row["run"]["pot_type"]]
        for node in sample_file(root / row["file"], rng):
            yield pot, node
        if i % 20 == 0:
            print(split, i, flush=True)


RANKS = "23456789TJQKA"
CARDS = {r+s: (i, s) for i, r in enumerate(RANKS, 2) for s in "cdhs"}
RUNS = [frozenset(range(i, i+5)) for i in range(2, 11)] + [frozenset((14, 2, 3, 4, 5))]


def strength(board, hole):
    (hi, s), (lo, t) = sorted((CARDS[c] for c in hole), reverse=True)
    ranks = [CARDS[c][0] for c in board]
    suits = [c[1] for c in board]
    public = set(ranks)
    all_ranks = public | {hi, lo}
    counts = sorted((ranks.count(r) + (hi == r) + (lo == r) for r in all_ranks), reverse=True)
    flush = max(suits.count(u) + (s == u) + (t == u) for u in set(suits))
    runs = [run - all_ranks for run in RUNS]
    straight = not all(runs)
    outs = set().union(*(x for x in runs if len(x) == 1))
    pair = max((r for r in (hi, lo) if r in public or hi == lo), default=0)
    higher = sum(r > pair for r in public)
    features = [
        hi/14, lo/14, (hi-lo)/12, s == t, hi == lo, hi == 14,
        max(public)/14, min(public)/14, len(board)-len(public),
        max(suits.count(u) for u in suits)/5, max(len(run & public) for run in RUNS)/5,
        counts[0] >= 2, counts[1] >= 2, counts[0] >= 3, counts[0] == 4,
        counts[0] >= 3 and counts[1] >= 2, pair/14, higher/5,
        pair > max(public), pair == max(public), bool(pair) and higher == 1,
        bool(pair) and higher >= 2, hi != lo and hi in public and lo in public,
        straight, flush >= 5, flush == 4, len(outs)/4, flush/5,
        min(map(len, runs))/5, hi > max(public), lo > max(public),
    ]
    for r, u in ((hi, s), (lo, t)):
        features.extend([ranks.count(r), suits.count(u)/4, r in public,
                         r/14 if suits.count(u)+(s == t) >= 3 else 0,
                         sum(x > r for x in public)/5])
    return features


def context(board, seat, base, pot, call, sizes, previous):
    return [len(board) == n for n in (3, 4, 5)] + [
        seat, base == 1750, math.log(pot/base), call/pot, call > 0,
        len(sizes) == 3, sizes[-1]/pot, sizes[1]/pot, *previous,
    ]


def history_features(path):
    previous = [0, 0]
    actions = []
    street = 0
    for item in path:
        if item["type"] == "card":
            # OOP acts first. The last action closes the street.
            if actions != [0, 0]:
                previous[street] = 1 if len(actions) % 2 == 0 else -1
            street += 1
            actions = []
        else:
            actions.append(item["index"])
    return previous


def examples(source):
    import numpy as np
    chunks = []
    for base, n in source:
        board, seat, pot = n["board"], n["player"], n["pot"]
        call = n["put"][1-seat] - n["put"][seat]
        sizes = [a["amount"] for a in n["actions"]]
        mask = [1, 1, int(len(sizes) == 3)]
        pad = [0] * (3-len(sizes))
        ctx = context(board, seat, base, pot, call, sizes, history_features(n["path"]))
        rows = []
        for h in n["hands"]:
            combo = h["combo"]
            x = ctx + strength(board, (combo[:2], combo[2:]))
            gap = [(max(h["evs"])-v)/pot for v in h["evs"]]
            rows.append(x + mask + h["strategy"] + pad + gap + pad)
        chunks.append(np.asarray(rows, dtype=np.float32))
    return np.concatenate(chunks)


def network(width):
    from torch import nn
    return nn.Sequential(nn.Linear(width, 128), nn.SiLU(), nn.Linear(128, 128),
                         nn.SiLU(), nn.Linear(128, 64), nn.SiLU(), nn.Linear(64, 3))


def unpack(batch):
    return batch[:, :-9], batch[:, -9:-6].bool(), batch[:, -6:-3], batch[:, -3:]


def evaluate(model, batch):
    import torch
    with torch.inference_mode():
        x, mask, target, gap = unpack(batch)
        probs = model(x).masked_fill(~mask, -torch.inf).softmax(1)
        uniform = mask.float()/mask.sum(1, keepdim=True)
        passive = torch.where(x[:, 7].bool(), gap[:, 1], gap[:, 0])
        def loss(p):
            return (p * gap).sum(1).mean().item()
        return dict(rows=len(x), model=loss(probs), uniform=loss(uniform),
                    check_call=passive.mean().item(), solver=loss(target))


def train():
    import torch
    torch.set_num_threads(1)
    torch.manual_seed(SEED)
    torch.cuda.set_per_process_memory_fraction(3_000_000_000 / torch.cuda.get_device_properties(0).total_memory)
    rows = manifests(ROOT / "clean")
    MODEL.parent.mkdir(exist_ok=True)

    def dataset(split):
        data = examples(sample(split, rows[split]))
        print(split, data.shape, flush=True)
        return torch.from_numpy(data).cuda()

    train_set = dataset("train")
    val = dataset("validation")
    width = train_set.size(1)-9
    model = network(width).cuda()
    opt = torch.optim.AdamW(model.parameters(), lr=.003)
    best = math.inf
    for epoch in range(1, 41):
        for ids in torch.randperm(len(train_set), device="cuda").split(4096):
            x, mask, target, gap = unpack(train_set[ids])
            logp = model(x).masked_fill(~mask, -1e9).log_softmax(1)
            loss = ((logp.exp()*gap - target*logp).sum(1)).mean()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
        metrics = evaluate(model, val)
        print(epoch, metrics, flush=True)
        if metrics["model"] < best:
            best = metrics["model"]
            tmp = MODEL.with_suffix(".partial")
            torch.save(dict(width=width, state=model.state_dict(), epoch=epoch,
                            validation=metrics), tmp)
            tmp.replace(MODEL)
    checkpoint = torch.load(MODEL, weights_only=True)
    model.load_state_dict(checkpoint.pop("state"))
    checkpoint["test"] = evaluate(model, dataset("test"))
    checkpoint["peak_reserved_bytes"] = torch.cuda.max_memory_reserved()
    print(checkpoint)
    MODEL.with_suffix(".json").write_text(json.dumps(checkpoint, indent=2))


POSTFLOP_POTS = {("raise:250", "call"): 500, ("raise:250", "raise:875", "call"): 1750}


def snapshot_features(snapshot: Snapshot):
    from engine.actions import parse_action
    s = snapshot
    if (s.over or s.street not in (1, 2, 3) or s.stack_chips != 20000
            or len(s.board) != s.street+2 or len(s.hole_own) != 2
            or len(s.legal) not in (2, 3) or s.pot <= 0):
        return None
    cards = (*s.hole_own, *s.board)
    if len(set(cards)) != len(cards) or any(c not in CARDS for c in cards):
        return None
    pre = tuple(h.token for h in s.history if h.street == 0)
    base = POSTFLOP_POTS.get(pre)
    if not base:
        return None
    previous = [0, 0]
    for h in s.history:
        if h.street:
            if h.tree_token is None:
                return None
            if h.street < s.street and h.token.startswith(("raise:", "bet:")):
                previous[h.street-1] = 1 if h.seat == 0 else -1
    try:
        actions = [parse_action(a) for a in s.legal]
    except ValueError:
        return None
    kinds = tuple(k for k, _ in actions)
    call = s.bounds.call_add
    sizes = [amount for _, amount in actions]
    if call:
        if kinds not in (("fold", "call"), ("fold", "call", "raise"), ("fold", "call", "allin")):
            return None
        sizes[1] = s.bets[1-s.seat]
    elif kinds not in (("check", "bet"), ("check", "bet", "bet"), ("check", "allin")):
        return None
    return context(s.board, s.seat, base, s.pot, call, sizes, previous) + strength(s.board, s.hole_own)


def canonical_pair(x):
    """Remove suit-name ordering for pocket pairs. Matches challenge.ordered."""
    if x[17] and (x[-9],x[-6]) < (x[-4],x[-1]):
        return x[:-10] + x[-5:] + x[-10:-5]
    return x


_cached = None


def _load():
    global _cached
    try:
        stamp = (MODEL, MODEL.stat().st_mtime_ns)
        if _cached is None or _cached[0] != stamp:
            import torch
            ckpt = torch.load(MODEL, map_location="cpu", weights_only=True)
            if ckpt["width"] != 54:
                return None
            with torch.device("meta"):
                model = network(ckpt["width"])
            model.load_state_dict(ckpt["state"], assign=True)
            model.invariant = ckpt.get("invariant",False)
            _cached = stamp, model.eval()
        return _cached[1]
    except (ImportError, OSError, RuntimeError, ValueError, TypeError, KeyError,
            pickle.UnpicklingError, EOFError, IndexError):
        return None


def ready() -> bool:
    """Return whether the local CPU policy is available."""
    if MODEL.with_name("portable.json.gz").is_file():
        try:
            return predict_mix(("fold", "call", "raise"), [0.] * 54) is not None
        except DamagedModel:
            return False
    return _load() is not None


def policy(snapshot: Snapshot) -> dict[str, float] | None:
    """Return probabilities in legal menu order, or defer to the caller."""
    features = snapshot_features(snapshot)
    if features is None:
        return None
    return predict_mix(snapshot.legal, features)


def half_pot_response(s: Snapshot):
    """Predict only the first response to a half-pot IP flop bet after check."""
    if s.over or s.street != 1 or s.seat != 0 or s.stack_chips != 20000:
        return None
    from engine.menus import HALF_POT_LINES, half_pot_raise
    raise_to = half_pot_raise(s.history)
    if raise_to is None:
        return None
    base = HALF_POT_LINES[tuple(h.token for h in s.history[:-2])]
    bet = base // 2
    if (s.history[-1].tree_token is not None or s.pot != base + bet
            or s.bounds.call_add != bet or s.bets != (0, bet)
            or s.legal != ("fold", "call", f"raise:{raise_to}", f"allin:{20000-bet}")):
        return None
    # Use actual chip prices. The fourth option (shove) has no solver label.
    features = context(s.board, s.seat, base, s.pot, bet, [0, bet, raise_to], [0, 0])
    return predict_mix(s.legal[:3], features + strength(s.board, s.hole_own))


class DamagedModel(RuntimeError):
    """The trained model exists but cannot give usable probabilities."""


# Matches and training must stop on a damaged model, or its results would measure
# the backup rule. Only the app sets this, so that a player can finish the hand.
BACKUP_ON_DAMAGE = False


@lru_cache(maxsize=1)
def _warn_damaged_once(message):
    print(f"Riverlab cannot read its trained model ({message}). The bot will use its backup rule.",
          file=sys.stderr, flush=True)


def predict_mix(legal, features):
    if MODEL.with_name("portable.json.gz").is_file():
        from learning.portable import probabilities
        try:
            probs = probabilities(features, len(legal))
            if len(probs) != len(legal) or not all(map(math.isfinite, probs)):
                raise ValueError("The model gave unusable probabilities")
        except (OSError, EOFError, zlib.error, ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
            if not BACKUP_ON_DAMAGE:
                raise DamagedModel(f"Cannot use {MODEL.with_name('portable.json.gz')}") from exc
            _warn_damaged_once(f"{type(exc).__name__}: {exc}")
            return None
        return dict(zip(legal, probs, strict=True))
    model = _load()
    if model is None:
        return None
    import torch
    with torch.inference_mode():
        if model.invariant:
            features = canonical_pair(features)
        logits = model(torch.tensor(features, dtype=torch.float32, device="cpu"))
        probs = logits[:len(legal)].softmax(0).tolist()
    if all(map(math.isfinite, probs)):
        return dict(zip(legal, probs))
    return None


if __name__ == "__main__":
    train()
