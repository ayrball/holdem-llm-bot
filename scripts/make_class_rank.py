"""Write agent/class_rank.json: the 169 starting-hand classes, strongest first by equity against a random hand.

Sampled (40,000 boards, fixed seed), each class against every opposing combo that does not share a card with the board.
Neighbouring classes can swap places; the limp rules and scripted bots only need rough percentiles.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent.preflop import CLASS, RANK_FILE  # noqa: E402
from engine.evaluator import strengths  # noqa: E402

rng = np.random.default_rng(0)
total, seen = np.zeros(1326), np.zeros(1326)
for _ in range(40):
    boards = np.argsort(rng.random((1000, 52)), axis=1)[:, :5]
    s = strengths(boards)
    ranked = np.sort(s, axis=1)
    for row, r in zip(s, ranked):
        lo, hi = np.searchsorted(r, row, "left"), np.searchsorted(r, row, "right")
        ok = row > 0
        blocked = int((row == 0).sum())
        total += np.where(ok, ((lo + hi) / 2 - blocked) / ok.sum(), 0)
        seen += ok
eq = np.bincount(CLASS, total, 169) / np.bincount(CLASS, seen, 169)
RANK_FILE.write_text(json.dumps({"order": np.argsort(-eq).tolist(), "equity": [round(float(x), 4) for x in eq]}), encoding="utf-8")
print("wrote", RANK_FILE)
