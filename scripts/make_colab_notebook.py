"""Generate notebooks/colab_precompute.ipynb (run: python scripts/make_colab_notebook.py)."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "notebooks" / "colab_precompute.ipynb"


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(keepends=True)}


def code(text: str) -> dict:
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip("\n").splitlines(keepends=True)}


CELLS = [
    md("""
# Heads-up flop precompute on a Colab GPU

1. Select a GPU runtime.
2. Run `python scripts/pack_for_colab.py` on your PC.
3. Upload `dist/holdem_colab.zip` to `MyDrive/holdem-llm-bot/`.
4. Run the cells in order. After a disconnect, start from the top.

The notebook saves sampled solver decisions to Drive. Use a separate output folder for changed settings.
Use only one writer per folder. Check your Colab compute balance before starting.
"""),
    md("## 1. Check the GPU and mount Drive"),
    code("""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
from google.colab import drive

def checked(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)

gpu = checked("nvidia-smi", "--query-gpu=name,memory.total,driver_version",
              "--format=csv,noheader", capture_output=True, text=True).stdout.strip()
if not gpu or "no devices" in gpu.lower():
    raise RuntimeError("Select a GPU runtime")
print(gpu)
drive.mount("/content/drive")
"""),
    md("## 2. Select the pot and the engine menu"),
    code("""
DRIVE_DIR = Path("/content/drive/MyDrive/holdem-llm-bot")
POT_TYPE = "srp200_lab"  # or 3bp200_lab
MENU = "v1g"
FLOPS = "100"  # or "all"
MAX_NODES = 600
OUT_ROOT = DRIVE_DIR / "precompute-v2"
if MENU != "v1g":
    raise ValueError("The engine requires v1g")
"""),
    md("## 3. Extract the project and install dependencies"),
    code("""
WORK = Path(tempfile.mkdtemp(dir="/content"))
PROJECT = WORK / "holdem"
with zipfile.ZipFile(DRIVE_DIR / "holdem_colab.zip") as archive:
    archive.extractall(PROJECT)
checked(sys.executable, "-m", "pip", "install", "-q", "pokerkit==0.7.7", "requests", "numpy", "psutil", "pytest")
"""),
    md("""
## 4. Build GTOpen with CUDA

This cell builds the pinned revision in the runtime. The upstream Apache 2.0 license followed this revision.
See `NOTICE` and `licenses/GTOpen-Apache-2.0.txt` in the project.
"""),
    code("""
GTOPEN_COMMIT = "b69ea07c79884fc598757dc45c712e73976db810"
solver = WORK / "GTOpen"
os.environ["GTOPEN_DIR"] = str(solver)
os.environ["PATH"] = str(Path.home() / ".cargo/bin") + os.pathsep + os.environ["PATH"]
if not solver.exists():
    checked("git", "clone", "-q", "https://github.com/MatthewPDingle/GTOpen.git", solver)
checked("git", "checkout", "--detach", GTOPEN_COMMIT, cwd=solver)
checked(sys.executable, "-m", "pip", "install", "-q", "--target", ".cuda-nvrtc",
        "nvidia-cuda-nvrtc-cu12", cwd=solver)
checked("bash", "-c", '''
set -euo pipefail
if ! command -v cargo >/dev/null; then
    curl -fsSL https://sh.rustup.rs -o rustup-init.sh
    sh rustup-init.sh -y -q --profile minimal
fi
cargo build --release -p server --features gpu
cargo build --release -p solver --features gpu --bin solve-cli
''', cwd=solver)
"""),
    md("""
## 5. Run engine tests, check one GPU decision, then start the batch

Each attempt uses a fresh smoke folder. The check compares root actions with V1G.
It checks one hand for valid probabilities and consistent expected values.
The summary counts only new or replaced results from this batch. It excludes skipped boards.
"""),
    code("""
checked(sys.executable, "-m", "pytest", "-q", "tests/test_engine_basics.py", "tests/test_hand.py", cwd=PROJECT)
checked(sys.executable, "-m", "scripts.colab_run", POT_TYPE, MENU, FLOPS, str(MAX_NODES), OUT_ROOT, cwd=PROJECT)
"""),
    md("""
## 6. Finish

Select **Runtime > Disconnect and delete runtime**.
Drive keeps the dumps under `precompute-v2/<pot type>/<menu>/`.
"""),
]


def main() -> None:
    cells = [dict(cell, id=f"colab-{i:02}") for i, cell in enumerate(CELLS)]
    nb = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "L4"},
                                      "kernelspec": {"display_name": "Python 3", "name": "python3"},
                                      "language_info": {"name": "python"}},
          "nbformat": 4, "nbformat_minor": 5}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(nb, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("wrote", OUT, len(cells), "cells")


if __name__ == "__main__":
    main()
