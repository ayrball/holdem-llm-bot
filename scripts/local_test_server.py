"""Start a temporary, private Riverlab test server and check the running assets."""
from contextlib import contextmanager
from pathlib import Path
import json
import re
import subprocess
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]


WEB_FILES = ("index.html", "app.js", "pots.js", "pots.json", "checkbacks.json", "style.css")
SOURCE_FILES = (
    "serve.py", "riverlab.py", "engine/__init__.py", "engine/actions.py", "engine/cards.py",
    "engine/hand.py", "engine/deal.py", "engine/menus.py", "engine/util.py",
    "learning/display.py", "learning/drills.py", "learning/strategy.py", "learning/ranges.py",
    "learning/river_review.py",
    "learning/opponents.py", "oracle/preflop_tree.py", "oracle/preflop/hu200bb_tree.json",
    "oracle/preflop/hu200bb_minraise_tree.json", *("web/"+name for name in WEB_FILES),
)


def stage_source(folder):
    """Copy only the app and shipped practice data, without optional models or user saves."""
    for file in SOURCE_FILES:
        dest = Path(folder)/file
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/file,dest)


@contextmanager
def test_server(executable=None, *, source_only=False):
    if executable and source_only:
        raise ValueError("Choose a packaged copy or an isolated source copy")
    if executable:
        path = Path(executable).resolve(strict=True)
        if path.parent != (ROOT / "dist").resolve() or not re.fullmatch(r"Riverlab-[0-9]{8}-[0-9]{4}\.exe", path.name):
            raise ValueError("Expected a dated Riverlab executable under dist")
        cmd, name = [str(path)], path.name
    else:
        cmd, name = [str(ROOT/".venv/Scripts/python.exe"), "-u", str(ROOT/"serve.py")], "Source copy"
    with TemporaryDirectory(prefix="test-riverlab-",dir=ROOT/"data" if (ROOT/"data").is_dir() else ROOT) as folder:
        if source_only:
            stage_source(folder)
            cmd = [sys.executable, "-E", "-B", "-u", str(Path(folder)/"serve.py")]
        server = subprocess.Popen([*cmd, "--port", "0", "--no-browser", "--test-session"],
                                  cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            line = server.stdout.readline().strip()
            if not re.fullmatch(r"Riverlab http://127\.0\.0\.1:[0-9]+/", line):
                raise RuntimeError(f"Riverlab failed to start: {line!r}")
            url = line.split()[-1]
            with urlopen(url+"api/status", timeout=12) as response:
                status = json.load(response)
            assert status["appCopy"] == name
            assert status["drills"] == len(set(status["practiceKeys"])) > 0
            if source_only:
                assert not status["trained"] and status["drills"]==3, "Unexpected optional data"
            if executable:
                assert status["trained"], "Expected the local trained policy in the package"
                local_keys = json.loads((ROOT/"data/models/drills.json").read_text(encoding="utf8"))
                assert sorted(local_keys) == status["practiceKeys"]
            for filename in WEB_FILES:
                with urlopen(url+("" if filename=="index.html" else filename), timeout=10) as response:
                    assert response.read() == (ROOT/"web"/filename).read_bytes(), filename
            yield url, name
        finally:
            server.stdin.close()
            try:
                code = server.wait(timeout=15)
            finally:
                server.stdout.close()
            if code:
                raise RuntimeError(f"Riverlab test server exited with code {code}")

