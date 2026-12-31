"""One script or style in its own process. It reads JSON lines and writes JSON lines.

This folder is the only import path besides the standard library. So a player here
cannot load Riverlab, its models or the deal.

    start  {"op": "start", "seed": int, "params": {...}}          -> {"ok": true, "params": {...}}
    act    {"op": "act", "state": {...}, "u": float}              -> {"move": [kind, total], "note": str}
    finish {"op": "finish", "seat": int, "number": int, "history": [...]} -> {"hands": int}
"""
import importlib
import json
import sys


def main():
    module, name = sys.argv[1:]
    player = getattr(importlib.import_module(module), name)()
    for line in sys.stdin:
        msg = json.loads(line)
        op = msg["op"]
        if op == "start":
            reply = dict(ok=True, params=player.start(msg["seed"], msg.get("params") or {}))
        elif op == "act":
            kind, total, note = player.act(msg["state"], msg["u"])
            reply = dict(move=[kind, total], note=note)
        elif op == "finish":
            reply = dict(hands=player.finish(msg["seat"], msg["number"], msg["history"]))
        else:
            raise ValueError(op)
        sys.stdout.write(json.dumps(reply)+"\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
