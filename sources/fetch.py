"""Fetch only pinned byte ranges. Never execute dataset code."""
import hashlib
import json
from pathlib import Path

import requests

ROOT = Path("data/external")
LOCK = json.loads(Path(__file__).with_name("lock.json").read_text())


def fetch():
    ROOT.mkdir(parents=True, exist_ok=True)
    if sum(m["bytes"] for m in LOCK.values()) > 3_000_000_000:
        raise ValueError("download limit")
    for name, meta in LOCK.items():
        path = ROOT / (name + ".raw")
        if path.exists():
            if hashlib.sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
                raise ValueError("unexpected local file: " + name)
        else:
            start, limit = meta["offset"], meta["bytes"]
            span = f"{start}-{start+limit-1}"
            headers = {"Range": "bytes=" + span, "Accept-Encoding": "identity"}
            with requests.get(meta["url"], stream=True, timeout=60, headers=headers) as r:
                r.raise_for_status()
                if r.status_code != 206 or not r.headers["Content-Range"].startswith(f"bytes {span}/"):
                    raise ValueError("wrong range")
                content = r.raw.read(limit)
            if hashlib.sha256(content).hexdigest() != meta["sha256"]:
                raise ValueError("unexpected download: " + name)
            path.write_bytes(content)
        path.with_suffix(".json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    fetch()
