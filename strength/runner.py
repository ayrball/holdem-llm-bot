"""Runs many blocks with several processes and saves them. It never shows a result.

A registry is the import path of a module with make_bot(name) and make_rival(name).
Without one, strength.bots.make and strength.opponents.make are used.
An arm or opponent can have its own label: "label=name".
"""
from __future__ import annotations

import argparse
from collections import Counter, deque
from contextlib import contextmanager
import hashlib
import importlib
import json
import multiprocessing
from multiprocessing.connection import wait
import os
from pathlib import Path
import random
import re
import sys
import time
import traceback

from strength import records

ROOT = records.ROOT
OUT = ROOT/"data/strength"
MAX_WORKERS = 6
MAX_VOIDS = 3       # one more cancelled block than this stops the run
BLOCK_FILE = re.compile(r"b(\d{4,})\.json")


# ------------------------------------------------------------------ files
def text_hash(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    """Write a temporary file and then replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(value, indent=1), encoding="utf-8")
    for attempt in range(50):
        try:
            return os.replace(temp, path)
        except PermissionError:       # Windows: another process has the file open
            if attempt == 49:
                raise
            time.sleep(.1)


def block_path(folder, opponent, arm, block) -> Path:
    return Path(folder)/opponent/arm/f"b{block:04d}.json"


@contextmanager
def locked(path):
    for _ in range(200):
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except (FileExistsError, PermissionError):
            time.sleep(.05)
    else:
        raise RuntimeError(f"The lock {path} is taken. Delete it if no run is active")
    try:
        yield
    finally:
        os.close(handle)
        os.unlink(path)


def claim_key(out: Path, run_key: str, name: str, plan_digest: str, repeat_of: str | None):
    """A run key belongs to one run. Only a declared repeat of that run may use it again."""
    path = out/"run_keys.json"
    with locked(out/"run_keys.lock"):
        ledger = read_json(path) if path.exists() else {}
        entry = ledger.get(run_key)
        if entry is None:
            if repeat_of:
                raise ValueError(f"Nothing to repeat: the run key {run_key!r} was never used")
            ledger[run_key] = dict(name=name, plan=plan_digest, repeats={})
        elif name == entry["name"]:
            if plan_digest != entry["plan"] or repeat_of:
                raise ValueError(f"The run key {run_key!r} was used by {name!r} with another plan")
        elif repeat_of != entry["name"]:
            raise ValueError(f"The run key {run_key!r} is already used by the run {entry['name']!r}")
        else:
            if entry["repeats"].setdefault(name, plan_digest) != plan_digest:
                raise ValueError(f"The run key {run_key!r} was used by {name!r} with another plan")
        write_json(path, ledger)


def same_work(plan: dict) -> dict:
    """The arguments that decide the hands. A repeat must have the same ones."""
    return {k: plan[k] for k in ("run_key", "split", "arms", "opponents", "blocks", "count", "registry")}


def labels(items) -> dict:
    out = {}
    for item in items:
        label, _, name = item.rpartition("=")
        label = label or re.sub(r"[^A-Za-z0-9._-]", "_", name)
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", label) or label.lower() in map(str.lower, out):
            raise ValueError(f"Bad or repeated label {label!r}. Write label=name")
        out[label] = name
    if not out:
        raise ValueError("Name at least one arm and one opponent")
    return out


# ------------------------------------------------------------------ worker
def _players(registry, bot_name, rival_name):
    if registry:
        module = importlib.import_module(registry)
        return module.make_bot(bot_name), module.make_rival(rival_name)
    return (importlib.import_module("strength.bots").make(bot_name),
            importlib.import_module("strength.opponents").make(rival_name))


def _one_thread():
    torch = sys.modules.get("torch")
    if torch:
        torch.set_num_threads(1)


def _worker(conn, job):
    records.start()                       # before the game, bot and opponent imports
    block, bot, rival = None, None, None
    try:
        with open(os.devnull, "w") as null:
            os.dup2(null.fileno(), 1)     # a player must not print a result
            sys.stdout = null
            from strength import core
            folder = Path(job["folder"])
            bot, rival = _players(job["registry"], job["bot"], job["rival"])
            # Hash what loading opened before any hand, so a later change is seen.
            records.manifest(dict(bot=bot, rival=rival), exclude=job["exclude"])
            for block in job["blocks"]:
                if (folder/"PAUSE").exists():
                    break
                attempts = job["voids"].get(block, 0)+1
                while True:
                    _one_thread()
                    try:
                        rows = core.play_block(bot, rival, job["run_key"], block, job["split"], job["count"])
                        break
                    except core.Void as error:
                        conn.send(("void", block, str(error)))
                        if conn.recv() != "retry":
                            return
                        attempts += 1
                made = records.manifest(dict(bot=bot, rival=rival), exclude=job["exclude"])
                target = folder/"manifests"/f"{made['digest']}.json"
                if not target.exists():
                    write_json(target, made)
                write_json(block_path(folder, job["opponent"], job["arm"], block),
                           dict(opponent=job["opponent"], arm=job["arm"], block=block, attempts=attempts,
                                manifest=made["digest"], hash=text_hash(rows), rows=rows))
                conn.send(("done", block, made["digest"]))
            altered = records.recheck()
            conn.send(("changed", altered) if altered else ("end",))
    except BaseException:
        conn.send(("error", block, traceback.format_exc()))
    finally:
        for player in (bot, rival):
            if player is not None:
                player.close()


# ------------------------------------------------------------------ coordinator
def load_manifest(folder, name) -> dict:
    path = Path(folder)/"manifests"/f"{name}.json"
    if not path.is_file():
        raise ValueError(f"Changed manifest: {name[:12]} is missing")
    made = read_json(path)
    if records.digest(made) != name or made.get("digest") != name:
        raise ValueError(f"Changed manifest: {name[:12]} does not match its content")
    return made


def _kept(folder, pairs, blocks) -> dict:
    """Complete blocks of an earlier start. Stop when they or their files have changed."""
    kept, files, seen = {}, {}, set()
    for opponent, arm in pairs:
        for block in range(blocks):
            path = block_path(folder, opponent, arm, block)
            if not path.exists():
                continue
            data = read_json(path)
            if data["hash"] != text_hash(data["rows"]):
                raise ValueError(f"Cannot resume: changed rows in {path}")
            kept[opponent, arm, block] = data["manifest"]
            if data["manifest"] not in seen:
                seen.add(data["manifest"])
                made = load_manifest(folder, data["manifest"])
                if made["versions"] != records.versions():
                    raise ValueError("Cannot resume: the manifest has other library versions")
                for name, value in made["files"].items():
                    if files.setdefault(name, value) != value:
                        raise ValueError(f"Cannot resume: the manifests disagree on {name}")
    altered = records.changed(files, quick=True)
    if altered:
        raise ValueError(f"Cannot resume: the manifest does not match. Changed files: {', '.join(altered[:5])}")
    return kept


def _finish(folder, pairs, blocks, plan_digest):
    """Give all blocks of one arm and opponent one manifest, and mark the run complete."""
    everything, final = {}, {}
    for opponent, arm in pairs:
        paths = [block_path(folder, opponent, arm, b) for b in range(blocks)]
        data = [read_json(p) for p in paths]
        parts = [load_manifest(folder, d) for d in sorted({d["manifest"] for d in data})]
        union = dict(files={}, versions=parts[0]["versions"], extras=parts[0]["extras"], git=parts[0]["git"])
        for part in parts:
            if part["versions"] != union["versions"] or part["extras"] != union["extras"]:
                raise RuntimeError(f"Versions or revisions changed inside {opponent}/{arm}")
            for name, value in part["files"].items():
                if everything.setdefault(name, value) != value:
                    raise RuntimeError(f"File changed during the run: {name}")
                union["files"][name] = value
        union["files"] = dict(sorted(union["files"].items()))
        union["digest"] = digest = records.digest(union)
        write_json(folder/"manifests"/f"{digest}.json", union)
        for path, block in zip(paths, data):
            if block["manifest"] != digest:
                block["manifest"] = digest
                write_json(path, block)
        final[f"{opponent}/{arm}"] = digest
    write_json(folder/"complete.json", dict(plan=plan_digest, manifests=final))


def run(name, run_key, split, arms, opponents, blocks, workers=MAX_WORKERS, count=100, *,
        out=None, registry=None, repeat_of=None, order="forward") -> dict:
    """Play what is missing. Returns {"finished", "total", "complete", "folder"}.

    order: "forward", "reverse" or a number that shuffles the blocks.
    """
    if not 1 <= workers <= MAX_WORKERS:
        raise ValueError(f"Use 1 to {MAX_WORKERS} workers")
    if split not in ("validation", "test") or blocks < 1 or count < 1:
        raise ValueError("Choose validation or test, and at least 1 block of at least 1 deal")
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", name):
        raise ValueError(f"Bad run name {name!r}")
    arms, opponents = labels(arms), labels(opponents)
    out = Path(out or OUT).resolve()
    folder = out/name
    plan = dict(name=name, run_key=run_key, split=split, arms=arms, opponents=opponents, blocks=blocks,
                count=count, registry=registry, repeat_of=repeat_of)
    check_plan(plan, out)
    plan_digest = text_hash(plan)
    saved = read_json(folder/"plan.json") if (folder/"plan.json").exists() else None
    if saved and saved["digest"] != plan_digest:
        raise ValueError(f"The run {name!r} has another plan. Use a new name and run key")
    if repeat_of:
        first = out/repeat_of/"plan.json"
        if not first.exists() or same_work(read_json(first)["plan"]) != same_work(plan):
            raise ValueError(f"A repeat of {repeat_of!r} needs that run and the same arguments")
    folder.mkdir(parents=True, exist_ok=True)
    claim_key(out, run_key, name, plan_digest, repeat_of)
    if not saved:
        write_json(folder/"plan.json", dict(plan=plan, digest=plan_digest, workers=workers, order=order,
                                            git=records.git(), time=time.strftime("%Y-%m-%dT%H:%M:%S%z")))
    if (folder/"FAILED").exists():
        raise RuntimeError(f"This run failed: {(folder/'FAILED').read_text()}")
    voids = read_json(folder/"voids.json") if (folder/"voids.json").exists() else []
    if len(voids) > MAX_VOIDS:
        raise RuntimeError(f"This run has {len(voids)} cancelled blocks. The limit is {MAX_VOIDS}")

    pairs = [(o, a) for o in opponents for a in arms]     # opponent first
    kept = _kept(folder, pairs, blocks)
    total = len(pairs)*blocks
    finished = len(kept)
    if not (folder/"complete.json").exists():
        sequence = list(range(blocks))
        if order == "reverse":
            sequence.reverse()
        elif order != "forward":
            random.Random(int(order)).shuffle(sequence)
        # A bot and rival load once per chunk. More than one worker: 2 or more chunks, for balance.
        chunks = 1 if workers == 1 else max(2, -(-workers//len(pairs)))
        queue = deque()
        for opponent, arm in pairs:
            todo = [b for b in sequence if (opponent, arm, b) not in kept]
            size = max(1, -(-len(todo)//chunks))
            for i in range(0, len(todo), size):
                queue.append(dict(
                    folder=str(folder), registry=registry, run_key=run_key, split=split, count=count,
                    opponent=opponent, arm=arm, bot=arms[arm], rival=opponents[opponent],
                    blocks=todo[i:i+size], exclude=[str(folder), str(out/"run_keys.json"), str(out/"run_keys.lock")],
                    voids=dict(Counter(v["block"] for v in voids if (v["opponent"], v["arm"]) == (opponent, arm)))))
        finished = _coordinate(folder, queue, voids, workers, finished)
        if finished == total:
            _finish(folder, pairs, blocks, plan_digest)
    return dict(finished=finished, total=total, complete=(folder/"complete.json").exists(), folder=str(folder))


def check_plan(plan: dict, out: Path) -> None:
    """Refuse a plan that the report could not judge, before it costs a day of play."""
    from strength import report
    candidates = {label: name for label, name in plan["arms"].items() if name.split("-")[0] in report.CANDIDATES}
    styles = [name for name in plan["opponents"].values() if name.lower() in report.NEEDED["exam"]]
    if (styles or candidates) and out != OUT.resolve():
        raise ValueError(f"A run that counts must be in {OUT}, where the list of run keys is")
    if styles:
        from strength import exam
        exam.gate(plan)
        return
    if not candidates:
        return
    if plan["registry"] not in (None, "strength.weakness"):
        raise ValueError("A candidate cannot play through a rehearsal registry")
    if plan["repeat_of"]:
        return
    if plan["registry"]:
        from strength import weakness
        why = weakness.faults(plan)
        if why:
            raise ValueError(f"This candidate run could not be judged: {'; '.join(why)}")
    else:
        base = next((label for label, name in plan["arms"].items() if name == report.APP), None)
        for label in candidates:
            why = report._not_judged(plan, report.kind(plan), base, label, out/plan["name"]) if base else ["there is no app bot"]
            if why:
                raise ValueError(f"This candidate run could not be judged: {'; '.join(why)}")
    for path in out.glob("*/plan.json"):
        other = read_json(path)["plan"]
        again = set(candidates.values()) & set(other["arms"].values())
        same = other["registry"] == plan["registry"] and report.kind(other) == report.kind(plan)
        if other["name"] != plan["name"] and same and not other["repeat_of"] and again:
            raise ValueError(f"{', '.join(again)} already had this test in {other['name']!r}. "
                             "The same candidate gets no second try")


def _coordinate(folder, queue, voids, workers, finished) -> int:
    context = multiprocessing.get_context("spawn")
    active, seen, everything = {}, set(), {}

    def same_files(name):
        """A file that changes between two workers stops the run now, not at the end."""
        if name not in seen:
            seen.add(name)
            for path, value in load_manifest(folder, name)["files"].items():
                if everything.setdefault(path, value) != value:
                    fail(f"File changed during the run: {path}", mark=True)

    def fail(text, mark=False):
        if mark:
            (folder/"FAILED").write_text(text, encoding="utf-8")
        raise RuntimeError(text)

    try:
        while queue or active:
            while queue and len(active) < workers and not (folder/"PAUSE").exists():
                job = queue.popleft()
                mine, theirs = context.Pipe()
                process = context.Process(target=_worker, args=(theirs, job))
                process.start()
                theirs.close()
                active[mine] = process, job
            if not active:
                break
            ready = wait([*active, *(p.sentinel for p, _ in active.values())])
            for conn in [c for c, (p, _) in active.items() if c in ready or p.sentinel in ready]:
                process, job = active[conn]
                where = f"opponent {job['opponent']}, arm {job['arm']}"
                try:
                    message = conn.recv()
                except (EOFError, OSError):
                    fail(f"A worker died: {where}, blocks {job['blocks']}")
                if message[0] == "done":
                    same_files(message[2])
                    finished += 1
                    print(finished, flush=True)
                elif message[0] == "void":
                    voids.append(dict(opponent=job["opponent"], arm=job["arm"], block=message[1], reason=message[2]))
                    write_json(folder/"voids.json", voids)
                    if len(voids) > MAX_VOIDS:
                        fail(f"{len(voids)} cancelled blocks, the limit is {MAX_VOIDS}. "
                             f"Last: {where}, block {message[1]}: {message[2]}")
                    conn.send("retry")
                elif message[0] == "error":
                    fail(f"Run stopped: {where}, block {message[1]}\n{message[2]}")
                elif message[0] == "changed":
                    fail(f"File changed during the run ({where}): {', '.join(message[1][:5])}", mark=True)
                else:
                    process.join(30)
                    conn.close()
                    del active[conn]
    finally:
        for process, _ in active.values():
            process.join(.2)
            if process.is_alive():
                process.terminate()
                process.join(10)
    return finished


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m strength.runner", description=__doc__.split("\n")[0])
    p.add_argument("--name", required=True, help="folder under data/strength")
    p.add_argument("--run-key", required=True, help="seeds the deals and players; one use only")
    p.add_argument("--split", required=True, choices=("validation", "test"))
    p.add_argument("--arms", required=True, nargs="+", metavar="[label=]name")
    p.add_argument("--opponents", required=True, nargs="+", metavar="[label=]name")
    p.add_argument("--blocks", required=True, type=int)
    p.add_argument("--workers", type=int, default=MAX_WORKERS, help="1 to 6, default 6")
    p.add_argument("--count", type=int, default=100, help="deals in a block")
    p.add_argument("--repeat-of", help="name of the run that this one repeats")
    p.add_argument("--order", default="forward", help="forward, reverse or a shuffle number")
    p.add_argument("--registry", help="module with make_bot and make_rival, for rehearsals")
    p.add_argument("--out", help="output folder, default data/strength")
    a = vars(p.parse_args(argv))
    run(a.pop("name"), a.pop("run_key"), a.pop("split"), a.pop("arms"), a.pop("opponents"), a.pop("blocks"), **a)


if __name__ == "__main__":
    main()
