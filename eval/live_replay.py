"""Replay sampled validation decisions in the player engine and compare model inputs.

One actual deal per solver node, then substitute every sampled acting hand in
its public snapshot. Compare the live and training feature builders separately.
"""
import argparse
from collections import Counter
from dataclasses import replace
from hashlib import sha256
import json
import math
from pathlib import Path
from random import Random

import numpy as np

from engine.cards import CANONICAL_DECK, parse_cards
from engine.deal import Deal
from engine.hand import Hand
from engine.menus import V1G, engine_amount
from eval.calibration import checked_path, predict
from learning import strategy as st
from learning.portable import WEIGHTS
from oracle.decision import replay
from riverlab import decide

OPENINGS = {pot: actions for actions, pot in st.POSTFLOP_POTS.items()}
# Only pot and wager inputs may move when the engine rounds to whole chips.
CHIP_COLUMNS = {5: "log_pot", 6: "call_ratio", 9: "last_size", 10: "second_size"}


def game_for(node, run, *, opening=None):
    board = node["board"]
    hole = parse_cards(node["hands"][0]["combo"])
    remaining = [c for c in CANONICAL_DECK if c not in board and c not in hole]
    seats = [hole, remaining[:2]]
    if node["player"] == 1:
        seats.reverse()
    deck = tuple(seats[0] + seats[1] + board + remaining[2:])
    if len(deck) != 52 or set(deck) != set(CANONICAL_DECK):
        raise ValueError("Invalid deal")
    game = Hand(Deal("validation", deck), 20000, V1G)
    for token in (OPENINGS[run["pot"]] if opening is None else opening):
        game.apply(token)
    for step in node["path"]:
        if step["type"] == "card":
            if game.board[-1] != step["card"]:
                raise ValueError("Incorrect public runout")
        else:
            game.apply(game.legal()[step["index"]])
    return game


def expected_menu(state, s):
    result = []
    for action in state.legal(V1G):
        if action.kind not in ("bet", "raise"):
            result.append(action.kind)
        elif math.isclose(action.to, state.street_bet[s.seat] + state.stack(s.seat), abs_tol=1e-7):
            result.append(f"allin:{s.bounds.agg_max_to}")
        else:
            result.append(f"{action.kind}:{engine_amount(action.to)}")
    return tuple(result)


def audit_node(node, run):
    tree = replay(node, run["pot"], run["stack"], set(parse_cards(run["board"])))
    game = game_for(node, run)
    s = game.snapshot(game.actor)
    if (s.seat != node["player"] or list(s.board) != node["board"] or s.street != node["street"]+1
            or "".join(s.hole_own) != node["hands"][0]["combo"]):
        raise ValueError("Player, board, street or hand mismatch")
    if expected_menu(tree, s) != s.legal:
        raise ValueError(f"Menu mismatch at {game.canon_prefix()}")
    if not game.off_tree and game.tree != tree:
        raise ValueError("Live and archived paths differ")
    offset = abs(s.pot - node["pot"])
    # Each player's last amount on a street can round by up to half a chip.
    if offset > s.street + 1e-6:
        raise ValueError("Pot exceeds rounding bound")
    mix, source, _ = decide(s)
    if set(mix) - set(s.legal) or abs(sum(mix.values())-1) > 1e-6:
        raise ValueError("Invalid action distribution")
    hand = node["hands"][0]
    gap = [(max(hand["evs"])-v) / node["pot"] for v in hand["evs"]]
    probs = [mix.get(token, 0) for token in s.legal]
    row = dict(street=s.street, source=source, off_tree=game.off_tree, pot_offset=offset,
               line=node["source_line"], combo=hand["combo"], actions=s.legal, path=game.canon_prefix(),
               rows=len(node["hands"]), sample_probs=probs,
               sample_gap=sum(p*g for p,g in zip(probs, gap, strict=True)),
               sample_tv=sum(abs(p-y) for p,y in zip(probs,hand["strategy"],strict=True))/2)
    if source != "Strategy model":
        return row, None
    data = st.examples([(run["pot"], node)])
    live = []
    for h in node["hands"]:
        cards = tuple(parse_cards(h["combo"]))
        x = st.snapshot_features(replace(s, hole_own=cards))
        if x is None:
            raise ValueError("Unsupported sampled hand")
        live.append(x)
    features = np.array(live, dtype=np.float32)
    delta = np.max(np.abs(data[:, :54] - features), axis=0)
    if not np.isfinite(delta).all() or set(np.flatnonzero(delta)) - set(CHIP_COLUMNS):
        raise ValueError("Non-chip feature mismatch")
    # The two street totals each have at most half a chip of error.
    pot = node["pot"]
    if delta[5] > abs(math.log(s.pot / pot)) + 1e-6:
        raise ValueError("Log pot mismatch")
    for idx in (6, 9, 10):
        # A shove can include accumulated rounding from previous streets.
        limit = s.street * .5 if idx != 6 else s.street
        if abs(features[0, idx]*s.pot - data[0, idx]*pot) > limit + .01:
            raise ValueError("Action amount mismatch")
    row["rounding"] = {name:float(delta[i]) for i,name in CHIP_COLUMNS.items()}
    return row, (data, features)


def measure(parts):
    data = np.concatenate([d for d, _ in parts])
    live = np.concatenate([x for _, x in parts])
    mask = data[:, -9:-6].astype(bool)
    archive, _ = predict(data[:, :54], mask)
    player, parity = predict(live, mask)
    movement = np.abs(archive-player).sum(1)/2
    return dict(rows=len(data), mean_tv=float(movement.mean()), max_tv=float(movement.max()),
                changed_top=int((archive.argmax(1) != player.argmax(1)).sum()),
                parity=parity)


def run(out):
    root = st.ROOT / "clean"
    manifest = (root / "validation/manifest.jsonl").read_bytes()
    records = list(map(json.loads, manifest.splitlines()))
    paths = [checked_path(root, r) for r in records]
    if not paths or len(set(paths)) != len(paths):
        raise ValueError("Missing or repeated validation data")
    rng = Random(st.SEED + 1)
    weights = sha256(WEIGHTS.read_bytes()).hexdigest()
    rows, parts = [], []
    out.mkdir(parents=True, exist_ok=False)
    with (out / "nodes.jsonl").open("x") as f:
        for path, record in zip(paths, records, strict=True):
            for node in st.sample_file(path, rng):
                row, part = audit_node(node, record["run"])
                row.update(file=record["file"], group=record["flop_class"])
                f.write(json.dumps(row, allow_nan=False)+"\n")
                rows.append(row)
                if part is not None:
                    parts.append(part)
    report = dict(weights=weights, manifest=sha256(manifest).hexdigest(), seed=st.SEED+1,
                  split="validation", files=len(paths), nodes=len(rows), rows=sum(r["rows"] for r in rows),
                  off_tree=sum(r["off_tree"] for r in rows), sources=Counter(r["source"] for r in rows),
                  max_pot_offset=max(r["pot_offset"] for r in rows), model=measure(parts))
    report["passed"] = not report["off_tree"] and report["model"]["rows"] == report["rows"]
    if weights != sha256(WEIGHTS.read_bytes()).hexdigest():
        raise RuntimeError("Weights changed")
    (out / "summary.json").write_text(json.dumps(report, allow_nan=False, indent=2))
    print(report)
    return report["passed"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    if not run(parser.parse_args().out):
        raise SystemExit("Solver paths left the model menu")
