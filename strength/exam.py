"""The lock on the final exam (STRENGTH_TESTS.md, section 3).

    python -m strength.exam register <name> <candidate> --files <weights and sources of the candidate>
    (commit and push the entry before its drand round appears)
    python -m strength.exam open <name>
    python -m strength.runner --name <name> --run-key <the printed key> ...

The runner refuses an exam style without an open entry. One set of styles serves one exam.
"""
from __future__ import annotations

import argparse
from datetime import datetime
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
ENTRIES = ROOT/"docs/exams"
LIST = ROOT/"docs/STRENGTH_EXAMS.md"
KEYS = ROOT/"data/strength/exam_keys"
BRANCH = "origin/review-baseline"
# The drand "default" chain: one value every 30 seconds.
CHAIN = "8990e7a9aaed2ffed73dbd7092123d6f289930540d7651336225dc172e51b2ce"
GENESIS, PERIOD = 1595431050, 30
HOSTS = ("https://api.drand.sh", "https://drand.cloudflare.com")
BLOCKS, DEALS = 500, 100
PUSHES = "https://api.github.com/repos/ayrball/holdem-llm-bot/events?per_page=100"


class Locked(RuntimeError):
    """The exam may not run."""


def _need(ok, message):
    if not ok:
        raise Locked(message)


def file_hash(path) -> str:
    """Line ends do not count, so the hash is the same after a Git checkout."""
    data = Path(path).read_bytes()
    text = Path(path).suffix in (".py", ".cjs", ".md", ".sha256", ".ts", ".js")
    return hashlib.sha256(data.replace(b"\r\n", b"\n") if text else data).hexdigest()


def round_time(number: int) -> int:
    return GENESIS + (number-1)*PERIOD


def style_hash() -> str:
    from strength import habits
    _need(habits.verify(), "The exam styles are not frozen, or they changed after the freeze")
    return habits.version()


def frozen_files(extra=()) -> dict:
    # Every project module that a match and its report import, and the data that choose the deals.
    from strength import bots, core, habits, opponents, report, runner  # noqa: F401
    loaded = [Path(m.__file__).resolve() for m in list(sys.modules.values()) if getattr(m, "__file__", None)]
    loaded = [p for p in loaded if p.is_relative_to(ROOT) and p.suffix == ".py" and p.is_file()
              and not {".venv", "tests", "data"} & set(p.relative_to(ROOT).parts)]
    paths = [*loaded, ROOT/"data/candidates/limp01/boards.json", *(ROOT/"strength").rglob("*.py"), *(ROOT/"strength").rglob("*.cjs"),
             core.PLAYERS/"styles.sha256", ROOT/"docs/STRENGTH_TESTS.md",
             *(ROOT/p for p in bots.files()), *(Path(ROOT/p) for p in extra)]
    return {p.resolve().relative_to(ROOT).as_posix(): file_hash(p) for p in sorted(set(paths))}


def text(entry: dict) -> str:
    return json.dumps(entry, indent=1, sort_keys=True)+"\n"


def entries() -> dict:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(ENTRIES.glob("*.json"))}


def register(name: str, candidate: str, files, minutes: int = 60, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    _need(candidate and files, "Name the candidate and its weight and source files")
    styles = style_hash()
    for other, old in entries().items():
        _need(other != name, f"The exam {name!r} exists")
        _need(old["styles"] != styles, f"These styles were used up by the exam {other!r}. Write new styles")
    number = int((now+minutes*60-GENESIS)//PERIOD)+2
    entry = dict(name=name, candidate=candidate, styles=styles, chain=CHAIN, round=number,
                 round_time=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(round_time(number))),
                 files=frozen_files(files))
    ENTRIES.mkdir(parents=True, exist_ok=True)
    (ENTRIES/f"{name}.json").write_text(text(entry), encoding="utf-8", newline="\n")
    with open(LIST, "a", encoding="utf-8", newline="\n") as f:
        f.write(f"| {name} | {candidate} | {styles} | {number} | {entry['round_time']} | registered |\n")
    return entry


@lru_cache(maxsize=None)
def fetch(number: int) -> str:
    """The random value of a round. Two hosts must agree, and it must match its signature."""
    found = []
    for host in HOSTS:
        ask = urllib.request.Request(f"{host}/{CHAIN}/public/{number}", headers={"User-Agent": "strength-exam"})
        with urllib.request.urlopen(ask, timeout=30) as reply:
            got = json.load(reply)
        _need(got["round"] == number, "The service returned another round")
        _need(hashlib.sha256(bytes.fromhex(got["signature"])).hexdigest() == got["randomness"], "Bad random value")
        found.append(got["randomness"])
    _need(len(set(found)) == 1, "The two hosts returned different values")
    return found[0]


def pushed(name: str) -> tuple[str, int]:
    """The entry on GitHub, and the time when GitHub received it, from GitHub's own list of pushes."""
    def git(*args):
        done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        _need(done.returncode == 0, f"The entry is not on GitHub: {done.stderr.strip()[:200]}")
        return done.stdout
    path = f"docs/exams/{name}.json"
    git("fetch", "origin")
    commits = git("log", "--format=%H", BRANCH, "--", path).split()
    _need(len(commits) == 1, "The entry must be added once and never changed")
    with urllib.request.urlopen(urllib.request.Request(PUSHES, headers={"User-Agent": "strength-exam"}),
                                timeout=30) as reply:
        events = json.load(reply)
    times = []
    for event in events:
        if event["type"] == "PushEvent" and event["payload"]["ref"] == BRANCH.replace("origin/", "refs/heads/"):
            inside = subprocess.run(["git", "merge-base", "--is-ancestor", commits[0], event["payload"]["head"]],
                                    cwd=ROOT, capture_output=True)
            if inside.returncode == 0:
                times.append(datetime.fromisoformat(event["created_at"]).timestamp())
    _need(times, "GitHub does not list the push of this entry yet. Wait 5 minutes")
    return git("show", f"{BRANCH}:{path}"), int(min(times))


def key(entry: dict, value: str) -> str:
    return "exam-"+hashlib.sha256((text(entry)+value).encode()).hexdigest()


def open_exam(name: str) -> str:
    _need(name in entries(), f"No entry for the exam {name!r}")
    entry = entries()[name]
    online, when = pushed(name)
    _need(online.replace("\r\n", "\n") == text(entry), "The entry on GitHub is different")
    _need(when < round_time(entry["round"]), "GitHub received the entry after its random value appeared")
    _need(time.time() > round_time(entry["round"])+PERIOD, f"Wait until {entry['round_time']}")
    unchanged(entry)
    value = fetch(entry["round"])
    KEYS.mkdir(parents=True, exist_ok=True)
    (KEYS/f"{name}.json").write_text(json.dumps(dict(value=value, key=key(entry, value))))
    return key(entry, value)


def unchanged(entry: dict) -> None:
    _need(entry["styles"] == style_hash(), "The styles changed after the entry")
    changed = [p for p, h in entry["files"].items() if not (ROOT/p).is_file() or file_hash(ROOT/p) != h]
    _need(not changed, f"Changed after the entry: {', '.join(changed[:5])}")


def gate(plan: dict) -> None:
    """Called by the runner and the report tool. A plan with an exam style must be the opened exam."""
    from strength.report import NEEDED
    name = plan["name"]
    entry, saved = entries().get(name), KEYS/f"{name}.json"
    _need(entry and saved.is_file(), f"Exam styles are locked: no open exam with the name {name!r}")
    # Ask the public service again: the saved file alone proves nothing.
    _need(plan["run_key"] == key(entry, fetch(entry["round"])), "Wrong run key for this exam")
    _need(plan["registry"] is None and plan["repeat_of"] is None, "An exam uses the real players and runs once")
    _need(plan["split"] == "test" and plan["blocks"] == BLOCKS and plan["count"] == DEALS,
          f"An exam has {BLOCKS} blocks of {DEALS} deals on test flops")
    _need(sorted(plan["opponents"].values()) == sorted(NEEDED["exam"]), "An exam uses all six styles")
    _need(sorted(plan["arms"].values()) == sorted(("app", entry["candidate"])),
          "The arms must be the app bot and the registered candidate")
    unchanged(entry)


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m strength.exam", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    a = sub.add_parser("register")
    a.add_argument("name")
    a.add_argument("candidate")
    a.add_argument("--files", nargs="+", required=True)
    a.add_argument("--minutes", type=int, default=60, help="time to push the entry before the random value")
    b = sub.add_parser("open")
    b.add_argument("name")
    args = p.parse_args(argv)
    if args.command == "register":
        entry = register(args.name, args.candidate, args.files, args.minutes)
        print(f"Commit and push docs/ before {entry['round_time']}. Then run: open {args.name}")
    else:
        print(open_exam(args.name))


if __name__ == "__main__":
    main()
