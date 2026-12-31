"""Offline paired replay of one GTOpen postflop training tree at a time."""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
from random import Random

import numpy as np

from oracle.clean_data import CARDS, finite, flop_class, node_error, split_for

_BIT = {card: 1 << i for i, card in enumerate(sorted(CARDS))}


def _index(nodes, policies):
    if not nodes or len(nodes) != len(policies):
        raise ValueError("Expected one policy matrix per node and a nonempty tree")
    flop = nodes[0]["board"][:3]
    if split_for(flop_class("".join(flop))) != "train":
        raise ValueError("Replay requires a training flop class")

    tree, cumulative = {}, []
    for i, (node, policy) in enumerate(zip(nodes, policies)):
        if node.get("split", "train") != "train":
            raise ValueError("Replay requires training nodes")
        reason = node_error(node, set(flop))
        if reason:
            raise ValueError(f"Node {i}: {reason}")
        path = tuple(s["index"] if s["type"] == "action" else s["card"] for s in node["path"])
        if path in tree:
            raise ValueError(f"Duplicate solver path at node {i}")
        last_card = max((j for j, step in enumerate(path) if isinstance(step, str)), default=-1)
        if node["player"] != (len(path) - last_card - 1) % 2:
            raise ValueError(f"Wrong player at node {i}")
        tree[path] = i

        p = np.asarray(policy, dtype=np.float64)
        if (p.shape != (len(node["hands"]), len(node["actions"]))
                or not np.isfinite(p).all() or (p < 0).any()
                or not np.allclose(p.sum(axis=1), 1, rtol=0, atol=1e-5)):
            raise ValueError(f"Invalid candidate policy at node {i}")
        cdf = p.cumsum(axis=1)
        cdf /= cdf[:, -1:]
        cumulative.append(cdf)

    if () not in tree:
        raise ValueError("Missing flop root")
    # GTOpen stores chance as an action followed by a sampled public card.
    # Clean v1g files omit the forced OOP check after OOP called an IP bet
    # or raise. Only bridge that exact gap, never a missing choice.
    chance = defaultdict(list)
    for path in tree:
        if path and isinstance(path[-1], str):
            chance[path[:-1]].append((_BIT[path[-1]], path))
        elif len(path) >= 3 and path[-1] == 0 and isinstance(path[-2], str) and path[:-1] not in tree:
            parent = tree.get(path[:-3])
            action = path[-3]
            if parent is not None and isinstance(action, int):
                node = nodes[parent]
                if (node["player"] == 0 and action < len(node["actions"])
                        and node["actions"][action]["kind"] == "call"):
                    chance[path[:-2]].append((_BIT[path[-2]], path))
    return tree, chance, cumulative


def _range(hands, board, size=None):
    """Map unordered private cards to original row and solver reach."""
    result = {}
    for j, hand in enumerate(hands):
        reach = hand["reach"]
        valid = hand.get("valid", 1)
        if not finite(reach) or not finite(valid) or reach <= 0 or valid <= 0:
            continue
        combo = hand["combo"]
        a, b = combo[:2], combo[2:]
        if a not in _BIT or b not in _BIT or a == b or a in board or b in board:
            continue
        mask = _BIT[a] | _BIT[b]
        if size is not None:
            label = hand.get("strategy")
            if (not label or len(label) != size or not all(finite(x) and 0 <= x <= 1 for x in label)
                    or abs(sum(label) - 1) > 1e-5):
                continue
        if mask in result:
            raise ValueError(f"Duplicate hand {combo}")
        result[mask] = (j, float(reach))
    return result


def _deals(oop, ip, trajectories, rng):
    # Weight legal pairs by the product of their initial reaches. The explicit
    # blocker mask already accounts for compatible opponent mass ("valid").
    left, right = np.array(list(oop), dtype=np.int64), np.array(list(ip), dtype=np.int64)
    mass = np.outer([r for _, r in oop.values()], [r for _, r in ip.values()])
    mass[(left[:, None] & right) != 0] = 0
    cdf = mass.ravel()
    cdf.cumsum(out=cdf)
    if not cdf.size or cdf[-1] <= 0 or not np.isfinite(cdf[-1]):
        raise ValueError("No compatible pair of training hands")
    cdf /= cdf[-1]
    draws = cdf.searchsorted(rng.random(trajectories), side="right")
    for draw in draws:
        i, j = divmod(int(draw), len(right))
        yield int(left[i]), int(right[j])


def sample_visits(nodes, policies, *, split: str, trajectories: int = 1000,
                  seed: int = 0) -> Counter[tuple[int, int]]:
    """Count (node index, hand index) visits for a single training board.

    Pass decoded GTOpen records and corresponding [hands, actions] probability
    matrices in original solver order. Keep the root and both seats' ranges.
    Use the returned counts to weight the original solver strategies. Recompute
    policies after training each round and call again for the next round.

    Each deal keeps both hands fixed. Chance is uniform over unblocked cards
    in the saved subtree. Missing paths or missing hand labels end that deal.
    Forced checks advance play without adding a training example. For cleaned
    trees, this follows v1g's forced check after player 0 calls player 1.
    """
    if split != "train":
        raise ValueError("Replay is train-only")
    if type(trajectories) is not int or trajectories < 0:
        raise ValueError("Expected a nonnegative integer trajectory count")
    if not isinstance(seed, (int, np.integer)) or seed < 0:
        raise ValueError("Expected a nonnegative integer seed")
    tree, chance, cumulative = _index(nodes, policies)
    rng = np.random.default_rng(seed)
    ranges = {}

    def rows(i):
        if i not in ranges:
            n = nodes[i]
            ranges[i] = _range(n["hands"], n["board"], len(n["actions"]))
        return ranges[i]

    root = nodes[tree[()]]
    if "opp_hands" in root:
        ip = _range(root["opp_hands"], root["board"])
    else:
        # Clean files keep only acting hands. IP has yet to act at every
        # first response, so its own reach is unchanged across root actions.
        ip = {}
        for action in range(len(root["actions"])):
            if (action,) in tree:
                ip.update(rows(tree[(action,)]))

    visits = Counter()
    for pair in _deals(rows(tree[()]), ip, trajectories, rng):
        # A missing continuation in one deal must not shift later deals'
        # random choices when comparing trees or candidate updates.
        deal = Random(rng.bit_generator.random_raw())
        path = ()
        while path in tree:
            i = tree[path]
            node = nodes[i]
            player = node["player"]
            if len(node["actions"]) == 1:
                # A forced check needs no prediction or supervised row. The
                # candidate may have taken a line the solver never plays.
                action = 0
            else:
                row = rows(i).get(pair[player])
                if row is None:
                    break
                j, _ = row
                visits[i, j] += 1
                action = bisect_right(cumulative[i][j], deal.random())
            kind = node["actions"][action]["kind"]
            if kind == "fold":
                break
            path += (action,)
            if kind == "call" or (kind == "check" and player == 1):
                options = [child for card, child in chance.get(path, ())
                           if not card & (pair[0] | pair[1])]
                if not options:
                    break
                path = deal.choice(options)
    return visits
