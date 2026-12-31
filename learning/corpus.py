"""Small board-disjoint policy corpus. Draw only from verified local decisions."""
from concurrent.futures import ProcessPoolExecutor
import gzip
import json
from pathlib import Path
import random

from pokerkit import StandardHighHand

ROOT = Path(__file__).resolve().parents[1] / "data"
MODELS = ROOT / "models"


def prompt(hole, board, seat, pot, actions, threebet):
    cards = "".join(hole)
    board = "".join(board)
    made = StandardHighHand.from_game(cards, board).entry.label.value
    return (f"HU {'3BP' if threebet else 'SRP'} {['BB','SB'][seat]} {cards} on {board} ({made}). "
            f"Pot {pot:g}. " + " ".join(f"{i} {action}" for i, action in enumerate(actions)) + ". Pick:")


def examples(record):
    rng = random.Random(record["file"])
    bins = [[], [], []]
    with gzip.open(ROOT / "clean" / record["file"]) as stream:
        for line in stream:
            head = json.loads(line.partition(b',"hands":')[0] + b"}")
            bins[head["street"]].append(line)
    rows = []
    for lines in bins:
        for line in rng.sample(lines, min(len(lines), 6)):
            node = json.loads(line)
            choices = [a["label"] for a in node["actions"]]
            assert 2 <= len(choices) <= 3
            # Downweight unlikely hands without eliminating unusual decisions.
            hands = node["hands"]
            weights = [(h["reach"] * h["valid"]) ** .5 for h in hands]
            for h in rng.choices(hands, weights=weights, k=3):
                x = prompt(h["combo"], node["board"], node["player"], node["pot"],
                           choices, record["run"]["pot_type"] == "3bp200_lab")
                rows.append([x, h["strategy"], h["evs"]])
    return rows


def prepare():
    MODELS.mkdir(exist_ok=True, parents=True)
    groups = set()
    with ProcessPoolExecutor(max_workers=4) as pool:
        for split in ("train", "validation", "test"):
            records = list(map(json.loads, (ROOT/"clean"/split/"manifest.jsonl").read_text().splitlines()))
            keys = {r["flop_class"] for r in records}
            if keys & groups:
                raise ValueError("overlapping flop classes")
            groups.update(keys)
            seen = set()
            with (MODELS/f"lm-{split}.jsonl").open("w", encoding="utf8") as out:
                for rows in pool.map(examples, records):
                    for row in rows:
                        if row[0] not in seen:
                            out.write(json.dumps(row)+"\n")
                            seen.add(row[0])
            print(split, len(seen), flush=True)


if __name__ == "__main__":
    prepare()
