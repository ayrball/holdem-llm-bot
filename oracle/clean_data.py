"""Build offline decision shards from GTOpen archives. See docs/CLEAN_DATA.md."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import itertools
import json
import math
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITS = "cdhs"
CARDS = {r + s for r in "23456789TJQKA" for s in SUITS}
STREETS = ("flop", "turn", "river")
SPLITS = ("train", "validation", "test")


def flop_class(board: str) -> str:
    """Canonicalize even paired flops, independent of input card order."""
    cards = [board[i:i+2] for i in range(0, len(board), 2)]
    if len(cards) != 3 or len(set(cards)) != 3 or not CARDS.issuperset(cards):
        raise ValueError(f"Invalid flop {board!r}")
    return min("".join(sorted(c.translate(table) for c in cards))
               for suits in itertools.permutations(SUITS)
               for table in [str.maketrans(SUITS, "".join(suits))])


def split_for(key: str) -> str:
    bucket = int(hashlib.sha256(key.encode("ascii")).hexdigest(), 16) % 100
    return "train" if bucket < 80 else "validation" if bucket < 90 else "test"


def finite(x):
    return type(x) in (float, int) and math.isfinite(x)


def node_error(node, flop):
    board = node.get("board")
    street = node.get("street")
    if (not isinstance(board, list) or type(street) is not int or street not in range(3)
            or len(board) != street + 3
            or any(not isinstance(c, str) or c not in CARDS for c in board)):
        return "invalid_board"
    if len(set(board)) != len(board):
        return "duplicate_board_card"
    if set(board[:3]) != flop:
        return "flop_mismatch"
    put = node.get("put")
    path = node.get("path")
    if (type(node.get("player")) is not int or node["player"] not in (0, 1)
            or not finite(node.get("pot")) or node["pot"] <= 0
            or not isinstance(put, list) or len(put) != 2
            or not all(finite(x) and x >= 0 for x in put)
            or not isinstance(path, list)):
        return "invalid_context"
    dealt = []
    for step in path:
        if not isinstance(step, dict):
            return "invalid_path"
        if step.get("type") == "card":
            dealt.append(step.get("card"))
        elif (step.get("type") != "action" or type(step.get("index")) is not int
              or step["index"] < 0):
            return "invalid_path"
    if dealt != board[3:]:
        return "invalid_path"
    actions = node.get("actions")
    if not isinstance(actions, list) or not actions:
        return "invalid_actions"
    seen = set()
    for a in actions:
        if (not isinstance(a, dict) or not isinstance(a.get("kind"), str) or not a["kind"]
                or not finite(a.get("amount")) or a["amount"] < 0):
            return "invalid_actions"
        seen.add((a["kind"], a["amount"]))
    if len(seen) != len(actions):
        return "duplicate_action"


def hand_error(h, board, size):
    if not isinstance(h, dict):
        return "invalid_hand"
    combo = h.get("combo")
    if not isinstance(combo, str) or len(combo) != 4:
        return "invalid_combo"
    a, b = combo[:2], combo[2:]
    if a not in CARDS or b not in CARDS:
        return "invalid_combo"
    if a == b:
        return "duplicate_private_card"
    if a in board or b in board:
        return "board_conflict"
    for field in ("weight", "reach", "valid"):
        x = h.get(field)
        if not finite(x) or x < 0:
            return "invalid_" + field
        if x == 0:
            return "zero_" + field
    if not finite(h.get("eq")) or not 0 <= h["eq"] <= 1:
        return "invalid_equity"
    if not finite(h.get("ev")):
        return "invalid_ev"
    p, evs = h.get("strategy"), h.get("evs")
    if (not isinstance(p, list) or not isinstance(evs, list)
            or len(p) != size or len(evs) != size):
        return "action_length"
    mix = 0.0
    for prob, value in zip(p, evs):
        if not finite(prob) or not 0 <= prob <= 1:
            return "invalid_probability"
        if not finite(value):
            return "invalid_action_ev"
        mix += prob * value
    if abs(sum(p) - 1) > 1e-5:
        return "probability_sum"
    if not math.isfinite(mix) or abs(mix - h["ev"]) > 0.01:
        return "ev_mismatch"
    if size == 1:
        return "forced_action"


def counters():
    return {"counts": Counter(), "excluded": Counter(), "streets": Counter(),
            "action_nodes": Counter(), "action_mass": Counter()}


def clean_node(node, flop, stats):
    hands = node["hands"]
    if not isinstance(hands, list):
        raise ValueError("Expected hands array")
    counts = stats["counts"]
    counts["nodes"] += 1
    counts["rows"] += len(hands)
    reason = node_error(node, flop)
    if reason:
        counts["invalid_nodes"] += 1
        stats["excluded"][reason] += len(hands)
        return None
    street = STREETS[node["street"]]
    streets = stats["streets"]
    streets[street + ".nodes"] += 1
    streets[street + ".rows"] += len(hands)
    board = set(node["board"])
    kinds = [street + "." + a["kind"] for a in node["actions"]]
    stats["action_nodes"].update(set(kinds))
    if len(kinds) == 1:
        counts["forced_nodes"] += 1
    kept = []
    mass = [0.0] * len(kinds)
    for h in hands:
        reason = hand_error(h, board, len(kinds))
        if reason:
            stats["excluded"][reason] += 1
            continue
        kept.append(h)
        for i, prob in enumerate(h["strategy"]):
            mass[i] += prob
    if not kept:
        return None
    for kind, value in zip(kinds, mass):
        stats["action_mass"][kind] += value
    counts["kept_nodes"] += 1
    counts["kept_rows"] += len(kept)
    streets[street + ".kept_rows"] += len(kept)
    return {k: node[k] for k in ("path", "street", "board", "pot", "put", "player", "actions")} | {"hands": kept}


def latest_rows(manifest):
    """Match precompute's newline commit rule without modifying the archive."""
    latest = {}
    with manifest.open("rb") as stream:
        for line in stream:
            if line.endswith(b"\n") and line.strip():
                row = json.loads(line)
                latest[row["board"]] = row
    if not latest:
        raise ValueError(f"No committed records in {manifest}")
    return latest


def jobs(root, pots, menu):
    seen = set()
    for pot in pots:
        folder = root / pot / menu
        for board, run in latest_rows(folder / "manifest.jsonl").items():
            key = flop_class(board)
            name = board + ".jsonl.gz"
            src = folder / name
            quality = run.get("exploitability_pct_pot")
            config = run.get("config", {})
            target = config.get("target", run.get("target", 0.5))
            if (src in seen or not src.is_file() or run.get("dump_file") != name
                    or run.get("pot_type") != pot or run.get("menu") != menu
                    or run.get("state") != "done" or run.get("error")
                    or run.get("gpu") is not True or not finite(target)
                    or not finite(quality) or not 0 <= quality <= target
                    or any(type(run.get(k)) is not int or run[k] <= 0
                           for k in ("dump_nodes", "dump_hand_rows"))):
                raise ValueError(f"Invalid manifest entry for {src}")
            if "dump_sha256" in run:
                with src.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != run["dump_sha256"]:
                        raise ValueError(f"File digest mismatch for {src}")
            seen.add(src)
            yield src, Path(split_for(key), pot, menu, name), key, run


def build_file(job):
    src, dest, key, run, out = job
    target = out / dest
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".part")
    stats = counters()
    flop = {src.name[i:i+2] for i in (0, 2, 4)}
    digest = hashlib.sha256() if "content_sha256" in run else None
    with gzip.open(src, "rb") as raw, gzip.open(
            tmp, "wt", compresslevel=1, encoding="utf-8", newline="\n") as clean:
        for line_no, line in enumerate(raw, 1):
            if digest is not None:
                digest.update(line)
            node = clean_node(json.loads(line.decode("utf-8")), flop, stats)
            if node:
                node["source_line"] = line_no
                clean.write(json.dumps(node, separators=(",", ":"), allow_nan=False) + "\n")
    counts = stats["counts"]
    if digest is not None and digest.hexdigest() != run["content_sha256"]:
        raise ValueError(f"Content digest mismatch for {src}")
    if counts["nodes"] != run["dump_nodes"] or counts["rows"] != run["dump_hand_rows"]:
        raise ValueError(f"Manifest count mismatch for {src}")
    tmp.replace(target)
    return dict(file=dest.as_posix(), split=dest.parts[0], flop_class=key, run=run, stats=stats)


def build(root, out, pots, menu, workers):
    if any(not s or s in (".", "..") or Path(s).name != s or ":" in s for s in [*pots, menu]):
        raise ValueError("Expected simple pot and menu names")
    tasks = [(*job, out) for job in jobs(root, pots, menu)]
    if not tasks:
        raise ValueError("No manifest entries")
    out.mkdir(parents=True, exist_ok=False)
    totals = counters()
    splits = {s: counters() for s in SPLITS}
    classes = defaultdict(set)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, record in enumerate(pool.map(build_file, tasks), 1):
            split = record["split"]
            classes[split].add(record["flop_class"])
            for name, values in record["stats"].items():
                totals[name].update(values)
                splits[split][name].update(values)
            with (out / split / "manifest.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, allow_nan=False) + "\n")
            print(f"[{i}/{len(tasks)}] {record['file']} {record['stats']['counts']['kept_rows']} kept", flush=True)
    if not totals["counts"]["kept_rows"]:
        raise ValueError("No usable rows")
    summary = dict(total=totals, splits=splits, classes={s: sorted(classes[s]) for s in SPLITS})
    tmp = out / "stats.tmp"
    tmp.write_text(json.dumps(summary, indent=2, sort_keys=True, allow_nan=False), encoding="utf-8")
    tmp.replace(out / "stats.json")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", type=Path, default=ROOT / "data/precompute")
    parser.add_argument("--out-root", type=Path, default=ROOT / "data/clean", help="New directory")
    parser.add_argument("--pots", nargs="+", default=["srp200_lab", "3bp200_lab"])
    parser.add_argument("--menu", default="v1g")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    result = build(args.input_root, args.out_root, args.pots, args.menu, args.workers)
    print(result["total"]["counts"])


if __name__ == "__main__":
    main()
