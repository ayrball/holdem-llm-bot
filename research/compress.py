"""Measure gzip on full clean shards and verify decoded columns, one node at a time."""
import gzip
import json
import zlib
from collections import Counter
from pathlib import Path
from time import perf_counter

FIELDS = ("combo", "weight", "reach", "valid", "eq", "ev", "strategy", "evs")


def encode(node, threshold=None):
    hands = node["hands"]
    columns = {k: [h[k] for h in hands] for k in FIELDS}
    if threshold is not None:
        columns["strategy"] = [
            p.index(max(p)) if max(p) >= threshold else p for p in columns["strategy"]
        ]
    return json.dumps({**node, "hands": columns}, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def decode(line):
    node = json.loads(line)
    columns = node["hands"]
    hands = [dict(zip(FIELDS, values)) for values in zip(*(columns[k] for k in FIELDS), strict=True)]
    for h in hands:
        i = h["strategy"]
        if isinstance(i, int):
            if not 0 <= i < len(node["actions"]):
                raise ValueError("invalid action index")
            h["strategy"] = [float(j == i) for j in range(len(node["actions"]))]
    return {**node, "hands": hands}


def benchmark(path):
    compressors = {k: zlib.compressobj(level, wbits=31) for k, level in
                   [("original1", 1), ("original6", 6), ("columns1", 1),
                    ("columns6", 6), ("pure995_6", 6)]}
    sizes = Counter(disk=path.stat().st_size)
    seconds = Counter()
    counts = Counter()
    worst_tv = worst_ev = total_tv = 0.0
    with gzip.open(path) as src:
        for line in src:
            node = json.loads(line)
            exact = encode(node)
            compact = encode(node, .995)
            if decode(exact) != node:
                raise ValueError("column round trip failed")
            restored = decode(compact)
            if {**restored, "hands": []} != {**node, "hands": []}:
                raise ValueError("context changed")
            counts["nodes"] += 1
            for h, other in zip(node["hands"], restored["hands"], strict=True):
                p, q = h["strategy"], other.pop("strategy")
                if {**other, "strategy": p} != h:
                    raise ValueError("non-strategy field changed")
                counts["hands"] += 1
                if p != q:
                    counts["changed"] += 1
                    tv = sum(abs(x-y) for x, y in zip(p, q, strict=True)) / 2
                    total_tv += tv
                    worst_tv = max(tv, worst_tv)
                    ev = sum((x-y)*v for x, y, v in zip(p, q, h["evs"], strict=True))
                    worst_ev = max(abs(ev), worst_ev)
                    counts["ev_fail"] += abs(sum(x*v for x, v in zip(q, h["evs"])) - h["ev"]) > .01
            sizes["plain"] += len(line)
            for key, block in zip(compressors, (line, line, exact, exact, compact), strict=True):
                start = perf_counter()
                sizes[key] += len(compressors[key].compress(block))
                seconds[key] += perf_counter() - start
    for key, stream in compressors.items():
        start = perf_counter()
        sizes[key] += len(stream.flush())
        seconds[key] += perf_counter() - start
    return dict(file=str(path), counts=counts, bytes=sizes, gzip_seconds=seconds,
                mean_tv=total_tv / counts["hands"], max_tv=worst_tv, max_ev_shift=worst_ev)


if __name__ == "__main__":
    for pot in ("3bp200_lab", "srp200_lab"):
        path = Path("data/clean/validation", pot, "v1g/9c8d7h.jsonl.gz")
        print(json.dumps(benchmark(path)), flush=True)
