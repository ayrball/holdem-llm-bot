"""Normalize postflop decisions without future cards or private opponent data."""
import csv
import gzip
import itertools
import json
import re
import struct
import tomllib
import zlib
from collections import Counter
from functools import lru_cache

from pokerkit import StandardHighHand

from oracle.clean_data import CARDS, flop_class, split_for
from .fetch import ROOT

RANKS = "23456789TJQKA"
NAMES = "Two Three Four Five Six Seven Eight Nine Ten Jack Queen King Ace".split()
WORDS = {f"{r} of {s}": RANKS[i] + s[0].lower()
         for i, r in enumerate(NAMES) for s in ("Club", "Diamond", "Heart", "Spade")}
CARD_WORD = re.compile(r"\b(" + "|".join(WORDS) + r")s?\b")
STREET = {6: "flop", 8: "turn", 10: "river"}
TABLES = [str.maketrans("cdhs", "".join(p)) for p in itertools.permutations("cdhs")]


def words(text):
    return "".join(WORDS[c] for c in CARD_WORD.findall(text))


def cards(s):
    return [s[i:i+2] for i in range(0, len(s), 2)]


@lru_cache(maxsize=20000)
def group(flop):
    return flop_class(flop)


def identity(row):
    """Joint relabeling preserves blockers and turn/river order."""
    h, b = row["hole"], row["board"]
    key = min("".join(sorted(cards(h.translate(t)))) +
              "".join(sorted(cards(b[:6].translate(t)))) + b[6:].translate(t)
              for t in TABLES)
    return key, row["position"], row["history"], row["pot"], tuple(row["legal"])


MADE = re.compile(r"\b(?:you (?:currently |now )?(?:have|hold|made)|i have) "
                  r"(?:an? )?(straight flush|full house|four of a kind|three of a kind|"
                  r"two pair|one pair|straight|flush|high card)\b(?![- ]draw)", re.I)


def verify(text, hole, board, scenario=""):
    """Check only explicit claims. Solver numbers are transcription checks."""
    result = {}
    if not text:
        return result
    made = StandardHighHand.from_game(hole, board).entry.label.value.lower()
    result["made"] = made
    checks = {}
    for i, claim in enumerate(MADE.findall(text)):
        checks[f"category{i}"] = claim.lower() == made
    intro = re.match(r"With (.*?) on (.*?)(?:,? you |[.;])", text)
    if intro:
        for key, part, expected in zip(("hole", "board"), intro.groups(), (hole, board)):
            found = words(part)
            if found:
                checks[key] = sorted(cards(found)) == sorted(cards(expected))
    for name, pattern in (("equity", r"equity (?:is |of |at )?(\d+(?:\.\d+)?)%"),
                          ("EV", r"\bEV (?:of |is )?(-?\d+(?:\.\d+)?) chips")):
        expected = re.search(fr"Your {name}: (-?\d+(?:\.\d+)?)", scenario)
        if expected:
            for i, claim in enumerate(re.findall(pattern, text, re.I)):
                checks[name + str(i)] = float(claim) == float(expected[1])
    result.update(checks=checks, status="unchecked" if not checks else
                  "partial" if all(checks.values()) else "conflict")
    return result


def record(source, ref, hole, board, position, action, history="", pot=None,
           legal=(), text="", scenario="", **extra):
    street = STREET.get(len(board))
    visible = cards(hole + board)
    if not street or len(hole) != 4 or len(set(visible)) != len(visible) or not CARDS.issuperset(visible):
        raise ValueError("invalid cards")
    return dict(source=source, ref=ref, hole=hole, board=board, street=street,
                position=position, action=action.lower(), history=history, pot=pot,
                legal=list(legal), facts=verify(text, hole, board, scenario),
                group=group(board[:6]), **extra)


def prompt_cards(s):
    hole = words(s.split("holding is [", 1)[1].split("]", 1)[0])
    board = words(s.split("Before the flop", 1)[1].split("Now it", 1)[0])
    return hole, board


def trace(d, n):
    s, m = d["scenario"], d["metadata"]
    h, b = prompt_cards(s)
    seat = m["to_act"]
    if (not d["ok"] or (h, b) != (m["hero_hand"], m["board"]) or
            STREET.get(len(b)) != m["street"] or f"position is {seat}," not in s):
        raise ValueError("scenario mismatch")
    menu = s.split("Legal actions: ")[1].split(".")[0].split(", ")
    pot = int(re.search(r"pot size is (\d+)", s)[1])
    hist = s.split("Before the flop, ")[1].split("Now it")[0].strip()
    hist = re.sub(r"The (flop|turn|river) comes .*?(?:, then |\.)", r"\1 ", hist)
    return record("trace", n, h, b, seat, d["gold_action"], hist, pot, menu,
                  d["reasoning"], s, matchup=m["matchup"], ex_idx=d["ex_idx"])


def members(blob):
    """Read complete local ZIP entries only. Verify length and CRC."""
    offset = 0
    while offset + 30 <= len(blob):
        sig, _, flags, method, _, _, crc, size, length, nl, el = struct.unpack_from(
            "<4s5H3I2H", blob, offset)
        if sig != b"PK\x03\x04" or flags or method != 8 or length > 8_000_000:
            raise ValueError("unexpected ZIP header")
        name = blob[offset+30:offset+30+nl].decode()
        start = offset + 30 + nl + el
        offset = start + size
        if offset > len(blob):
            break
        data = zlib.decompress(blob[start:offset], -15)
        if len(data) != length or zlib.crc32(data) != crc:
            raise ValueError("bad ZIP member")
        if "/2014_2pn/" in name and name.endswith(".phhs"):
            yield name, data.decode()


def replay(hand, ref):
    if (hand["variant"] != "NT" or hand["starting_stacks"] != [20000, 20000]
            or hand["blinds_or_straddles"] != [50, 100] or any(hand["antes"])):
        raise ValueError("unexpected stakes")
    hole, paid = {}, {"p1": 100, "p2": 50}
    board, hist, pot = "", [], 150
    for i, line in enumerate(hand["actions"]):
        p, op, *args = line.split()
        if p == "d" and op == "dh":
            hole[args[0]] = args[1]
            continue
        if p == "d" and op == "db":
            board += args[0]
            paid = dict.fromkeys(paid, 0)
            hist.append("/")
            continue
        if op == "sm":
            continue
        top = max(paid.values())
        facing = top > paid[p]
        target = int(args[0]) if op == "cbr" else top
        action = {"cc": "call" if facing else "check", "f": "fold",
                  "cbr": ("raise " if top else "bet ") + str(target)}[op]
        if board:
            yield record("acpc", f"{ref}:{i}", hole[p], board,
                         "BB" if p == "p1" else "SB", action, " ".join(hist),
                         pot, ["fold", "call"] if facing else ["check"])
        if op == "f":
            break
        pot += target - paid[p]
        paid[p] = target
        hist.append(line)


def samples(stats):
    with (ROOT / "bench.raw").open() as f:
        for n, d in enumerate(csv.DictReader(f), 2):
            b = d["board_flop"] + d["board_turn"] + d["board_river"]
            size = {"Flop": 6, "Turn": 8, "River": 10}[d["evaluation_at"]]
            yield record("bench", n, d["holding"], b[:size], d["hero_position"],
                         d["correct_decision"], d["preflop_action"] + "/" + d["postflop_action"])
    with (ROOT / "trace.raw").open("rb") as f:
        for n, line in enumerate(f, 1):
            if not line.endswith(b"\n"):
                stats["partial_trace"] += 1
                break
            try:
                yield trace(json.loads(line), n)
            except (ValueError, IndexError, AttributeError):
                stats["invalid_trace"] += 1
    for name, data in members((ROOT / "acpc.raw").read_bytes()):
        stats["members"] += 1
        for key, hand in tomllib.loads(data).items():
            yield from replay(hand, name + ":" + key)
    for source in ("ai", "hu"):
        with gzip.open(ROOT / (source + ".raw")) as f:
            for n, line in enumerate(f, 1):
                if source == "ai" and b'"hu_nlhe"' not in line:
                    continue
                d = json.loads(line)
                if source == "ai":
                    if d["format"] != "hu_nlhe" or not d["board"]:
                        continue
                    yield record(source, n, "".join(d["hole_cards"]), "".join(d["board"]),
                                 d["position"], d["action"], legal=d.get("legal_actions") or [],
                                 text=d.get("reasoning"))
                elif "The flop comes" in d["prompt"]:
                    s = d["prompt"]
                    h, b = prompt_cards(s)
                    yield record(source, n, h, b, s.split("position is ")[1].split(",")[0],
                                 d["response"], pot=float(re.search(r"pot size is ([\d.]+)", s)[1]))
                if n >= 30000 and source == "hu":
                    break
