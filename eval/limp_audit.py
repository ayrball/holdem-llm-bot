"""Pair raw validation labels with the current limp fallback, without playing a game."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import replace
import gzip
import json
from math import isclose
from pathlib import Path
from random import Random

import riverlab
from engine.actions import parse_action
from engine.cards import CANONICAL_DECK
from engine.deal import Deal
from engine.hand import Hand, Snapshot
from engine.menus import V1G
from learning.limp_solve import LINES, menu_for
from oracle.clean_data import STREETS, flop_class, hand_error, node_error, split_for


def _menu_error(snapshot, actions):
    if len(snapshot.legal) != len(actions):
        return "menu_length"
    for token, action in zip(snapshot.legal, actions, strict=True):
        kind, amount = parse_action(token)
        # GTOpen records a shove as a bet or raise to the remaining stack.
        if kind == "allin":
            kind = "raise" if snapshot.bounds.call_add else "bet"
        if kind != action["kind"]:
            return "menu_order"
        if kind in ("bet", "raise") and abs(amount - action["amount"]) > 1:
            return "amount_mismatch"


def _reconstruct(line, node, path, menus):
    """Decode only through already verified ancestors, including forced checks."""
    board = node["board"]
    filler = [c for c in CANONICAL_DECK if c not in board]
    deal = Deal("limp-audit", tuple(filler[:4] + board + filler[4:]))
    game = Hand(deal, 20000, V1G)
    for token in LINES[line]:
        game.apply(token)

    street = 1
    for i, step in enumerate(path):
        if isinstance(step, str):
            # Hand.apply deals the next board card as soon as betting ends.
            street += 1
            if game.street != street or game.board[-1] != step:
                return None, "invalid_path"
            continue
        legal = menus.get(path[:i])
        if legal is None:
            return None, "unmatched_ancestor"
        if game.over or game.street != street or step >= len(legal):
            return None, "invalid_path"
        game.apply(legal[step])

    if (game.over or game.actor != node["player"] or game.street != street
            or game.board != tuple(board)):
        return None, "state_mismatch"
    snapshot = game.snapshot(game.actor)
    reason = _menu_error(snapshot, node["actions"])
    if reason:
        return None, reason
    # The tree keeps fractional totals even when PokerKit rounds multiple streets.
    tree = game.tree
    if (tree is None or not isclose(tree.pot, node["pot"], abs_tol=1e-6)
            or any(not isclose(a, b, abs_tol=1e-6)
                   for a, b in zip(tree.put, node["put"], strict=True))):
        return None, "state_mismatch"
    return snapshot, None


def _read(path, flop, counts, excluded):
    """Retain raw positions before cleaning. Keep forced nodes for path decoding."""
    nodes = {}
    with gzip.open(path, "rb") as stream:
        for i, raw in enumerate(stream):
            node = json.loads(raw)
            if node.get("split", "validation") != "validation":
                raise ValueError("Expected validation nodes")
            hands = node.pop("hands")
            node.pop("opp_hands", None)
            if not isinstance(hands, list):
                raise ValueError("Expected hands array")
            counts["nodes"] += 1
            counts["rows"] += len(hands)
            reason = node_error(node, flop)
            if reason == "flop_mismatch":
                raise ValueError("Board differs from the validation file name")
            if reason:
                excluded[reason] += len(hands)
                continue
            steps = tuple(s["index"] if s["type"] == "action" else s["card"]
                          for s in node["path"])
            if steps in nodes:
                raise ValueError("Duplicate solver path")
            board = set(node["board"])
            clean = []
            for j, hand in enumerate(hands):
                reason = hand_error(hand, board, len(node["actions"]))
                if reason:
                    excluded[reason] += 1
                else:
                    clean.append((j, hand["combo"]))
            counts["clean_rows"] += len(clean)
            nodes[steps] = i, node, clean
    return nodes


def _sample(groups, limit, rng):
    """Sample without replacement. Redistribute unused slots within each street first."""
    for key, group in groups.items():
        # No group can contribute more than the entire file budget.
        groups[key] = rng.sample(group, min(limit, len(group)))
    seats = [rng.randrange(2) for _ in STREETS]
    while limit:
        for street in range(len(STREETS)):
            seat = seats[street]
            if not groups[street, seat]:
                seat = 1 - seat
            if groups[street, seat]:
                seats[street] = 1 - seat
                yield groups[street, seat].pop()
                limit -= 1
                if not limit:
                    return
        if not any(groups.values()):
            return


def _fallback(snapshot: Snapshot, combo: str) -> list[float]:
    visible = replace(snapshot, hole_own=(combo[:2], combo[2:]))
    mix, source, _ = riverlab.decide(visible)
    if source != "Equity fallback":
        raise ValueError(f"Expected Equity fallback, got {source}")
    if (not set(mix).issubset(visible.legal) or any(not 0 <= p <= 1 for p in mix.values())
            or not isclose(sum(mix.values()), 1, abs_tol=1e-9)):
        raise ValueError("Invalid fallback probabilities")
    return [mix.get(token, 0.0) for token in visible.legal]


def audit_file(
    path: str | Path, *, limit: int = 96, seed: int = 84201,
) -> tuple[list[tuple[int, int, list[float]]], dict]:
    """Read raw/<line>/<menu>/<flop>.jsonl.gz and return (rows, summary).

    Each row holds the zero-based raw line and hand indices and probabilities
    in solver order. Exclusions count raw hands. Matched rows include all
    eligible hands before sampling. The specialist can use the same indices.
    """
    if type(limit) is not int or limit < 1:
        raise ValueError("Expected a positive sample limit")
    path = Path(path)
    line = path.parent.parent.name
    if (path.parent.parent.parent.name != "raw" or line not in LINES
            or path.parent.name != menu_for(line) or not path.name.endswith(".jsonl.gz")):
        raise ValueError("Expected a raw limp file with the current solver menu")
    board = path.name.removesuffix(".jsonl.gz")
    key = flop_class(board)
    if split_for(key) != "validation":
        raise ValueError("Expected a validation flop class")
    flop = {board[i:i+2] for i in (0, 2, 4)}
    counts = dict(nodes=0, rows=0, clean_rows=0, matched_nodes=0, matched_rows=0)
    excluded = Counter()
    nodes = _read(path, flop, counts, excluded)
    menus = {}
    groups = defaultdict(list)
    for steps in sorted(nodes, key=len):
        i, node, hands = nodes.pop(steps)
        snapshot, reason = _reconstruct(line, node, steps, menus)
        if reason:
            excluded[reason] += len(hands)
            continue
        menus[steps] = snapshot.legal
        counts["matched_nodes"] += 1
        counts["matched_rows"] += len(hands)
        group = groups[node["street"], node["player"]]
        group.extend((i, j, snapshot, combo) for j, combo in hands)

    rows = []
    streets, seats = Counter(), Counter()
    for i, j, snapshot, combo in _sample(groups, limit, Random(f"{seed}:{line}:{board}")):
        rows.append((i, j, _fallback(snapshot, combo)))
        streets[STREETS[snapshot.street - 1]] += 1
        seats[snapshot.seat] += 1
    summary = dict(split="validation", line=line, menu=path.parent.name, board=board,
                   flop_class=key, seed=seed, limit=limit, **counts, sampled=len(rows),
                   streets=dict(streets), seats=dict(seats), excluded=dict(excluded))
    return rows, summary
