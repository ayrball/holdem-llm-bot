"""Finds and hashes every project file that a process opened or imported.

Standard library only, so a worker can install the hook before any heavy import.
It also records project files named on the command line of a child process.
Limits: compiled loaders can open files without the "open" event, and what a child
process opens itself is not seen. So a player names such files with files() and
versions with revision().
"""
from __future__ import annotations

import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import shlex
import subprocess
import sys
from functools import lru_cache

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".venv", "__pycache__", ".git"}
_seen: set[str] = set()
_cache: dict = {}
BIG = 64 << 20          # bytes; the CFR-NLHE files are 23 GB together
STORE = ROOT/"data/strength/big_hashes"
_first: dict = {}       # key -> the first hash this process saw
_on = False


def _hook(event, args):
    # An audit hook must never raise, and it must stay fast. It only collects paths.
    try:
        if event == "subprocess.Popen":
            # A script that node or another program runs is not opened by Python.
            _, command, cwd, _ = args
            if isinstance(command, str):
                command = [part.strip('"') for part in shlex.split(command, posix=False)]
            for part in command:
                path = os.path.join(os.fsdecode(cwd or "."), os.fsdecode(part))
                if os.path.isfile(path):
                    _seen.add(os.path.abspath(path))
            return
        if event == "sqlite3.connect":
            path, mode, flags = args[0], "r", 0
            if isinstance(path, str) and path.startswith("file:"):
                path = path[5:].split("?")[0].lstrip("/")
        elif event == "open":
            path, mode, flags = args
        else:
            return
        if not isinstance(path, (str, bytes, os.PathLike)):
            return
        if isinstance(mode, str):
            if "r" not in mode:
                return
        elif isinstance(flags, int) and flags & os.O_WRONLY:
            return
        _seen.add(os.path.abspath(os.fsdecode(path)))
    except Exception:
        pass


def start() -> None:
    """Begin to watch. A second call does nothing."""
    global _on
    if not _on:
        _on = True
        sys.addaudithook(_hook)


def file_hash(path, cache: bool = True) -> str:
    st = os.stat(path)
    key = (str(path), st.st_size, st.st_mtime_ns)
    if cache and key in _cache:
        return _cache[key]
    # Processes share the hash of a big file while its size and time stay the same.
    # The report reads every byte again.
    note = STORE/hashlib.sha256(repr(key).encode()).hexdigest() if st.st_size >= BIG else None
    if cache and note and note.is_file():
        _cache[key] = note.read_text()
        return _cache[key]
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    _cache[key] = h.hexdigest()
    if note:
        STORE.mkdir(parents=True, exist_ok=True)
        temp = note.with_suffix(f".{os.getpid()}.tmp")
        temp.write_text(_cache[key])
        try:
            os.replace(temp, note)
        except PermissionError:       # Windows: another process reads the same note
            temp.unlink()
    return _cache[key]


def _name(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else path.as_posix()


def _automatic(root: Path, exclude) -> set[Path]:
    found = set(_seen)
    for module in list(sys.modules.values()):
        file = getattr(module, "__file__", None)
        if isinstance(file, str):
            found.add(file)
    out = set()
    for item in found:
        path = Path(item).resolve()
        if (path.is_relative_to(root) and not SKIP.intersection(path.relative_to(root).parts)
                and not any(path.is_relative_to(x) for x in exclude) and path.is_file()):
            out.add(path)
    return out


@lru_cache(maxsize=None)
def _run(root: str, *cmd) -> str | None:
    try:
        done = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


@lru_cache(maxsize=1)
def versions() -> dict:
    def package(name):
        try:
            return metadata.version(name)
        except metadata.PackageNotFoundError:
            return None
    return dict(python=platform.python_version(), numpy=package("numpy"), torch=package("torch"),
                pokerkit=package("pokerkit"), node=_run(str(ROOT), "node", "--version"))


def git(root=ROOT) -> dict:
    status = _run(str(root), "git", "status", "--porcelain")
    return dict(commit=_run(str(root), "git", "rev-parse", "HEAD"), dirty=None if status is None else bool(status))


def digest(manifest: dict) -> str:
    """Over file hashes, versions and extras. Git is information only: other work must not stop a run."""
    body = {k: manifest[k] for k in ("files", "versions", "extras")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def manifest(players: dict | None = None, root=ROOT, exclude=()) -> dict:
    """players: {"bot": player, "rival": player}. exclude: folders or files of the run's own output."""
    root = Path(root).resolve()
    paths = _automatic(root, [Path(x).resolve() for x in exclude])
    extras, core = {}, sys.modules.get("strength.core")
    for role, player in sorted((players or {}).items()):
        if core and isinstance(player, core.Hosted):
            paths.update(p.resolve() for p in core.PLAYERS.rglob("*.py"))
        for extra in getattr(player, "files", lambda: [])():
            path = (root/extra).resolve()
            if not path.is_file():
                raise FileNotFoundError(f"A player named a file that does not exist: {extra}")
            paths.add(path)
        if hasattr(player, "revision"):
            extras[role] = json.loads(json.dumps(player.revision()))
    files = {}
    for path in paths:
        name = _name(path, root)
        files[name] = file_hash(path)
        if _first.setdefault((root, name), files[name]) != files[name]:
            raise RuntimeError(f"File changed during the run: {name}")
    out = dict(files=dict(sorted(files.items())), versions=versions(), extras=extras, git=git(root))
    out["digest"] = digest(out)
    return out


def changed(files: dict, root=ROOT, quick: bool = False) -> list[str]:
    """Names whose content now differs from the hash, or which are gone. Reads every file again.

    quick: a big file counts as the same while its size and time stay the same.
    """
    out = []
    for name, expected in sorted(files.items()):
        path = Path(root)/name
        if not path.is_file() or file_hash(path, cache=quick and path.stat().st_size >= BIG) != expected:
            out.append(name)
    return out


def recheck(root=ROOT) -> list[str]:
    """Hash every file of this process's manifests again."""
    root = Path(root).resolve()
    return changed({name: value for (r, name), value in _first.items() if r == root}, root, quick=True)
