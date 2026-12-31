"""Build a standalone Windows copy with a small CPU runtime, no private hand records."""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# List individual files so a stray local export in web/ cannot enter a build.
DATA = ["web/index.html","web/style.css","web/app.js","web/pots.js","web/pots.json","web/checkbacks.json","NOTICE","licenses","oracle/preflop/hu200bb_tree.json",
        "oracle/preflop/hu200bb_minraise_tree.json",
        "data/models/portable.json.gz","data/models/drills.json",
        "data/models/drill_predictions.json","data/models/fold_predictions.json",
        "data/opponents/responses-v1.json","docs/OPPONENTS.md","docs/SOURCES.md"]


def build(version=None):
    if version is not None and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,48}", version):
        raise ValueError("Invalid package version")
    target_name = f"Riverlab-{version}" if version else "Riverlab"
    output = ROOT / "dist" / f"{target_name}.exe"
    if version and output.exists():
        raise FileExistsError(output)
    args = [sys.executable,"-m","PyInstaller","--onefile","--noconfirm","--name",target_name,
            "--specpath",str(ROOT/"dist"),"--workpath",str(ROOT/"dist/build"),
            "--distpath",str(ROOT/"dist"),"--paths",str(ROOT),"--log-level","WARN",
            "--copy-metadata","pokerkit"]
    for name in ["torch","numpy","transformers","peft","pytest","tkinter","IPython"]:
        args.extend(["--exclude-module",name])
    for item in DATA:
        path = ROOT/item
        if not path.exists():
            raise FileNotFoundError(path)
        target = item if path.is_dir() else str(Path(item).parent)
        args.extend(["--add-data",f"{path}:{target}"])
    subprocess.run([sys.executable, "-m", "scripts.audit_exercises"], cwd=ROOT, check=True)
    subprocess.run([sys.executable, "-m", "scripts.audit_practice"], cwd=ROOT, check=True)
    subprocess.run(args+[str(ROOT/"serve.py")],cwd=ROOT,check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", help="Build a separate copy without replacing an existing release")
    build(parser.parse_args().version)
