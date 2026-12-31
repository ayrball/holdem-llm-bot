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

Solves flops with GTOpen's CUDA solver and saves them to Google Drive. The run is **resumable**: if Colab
disconnects, run the cells again from the top and finished flops are skipped.

Two uses, chosen in step 2:
- `play` (default): every flop decision, for the bot to play from. Small files.
- `training`: up to 600 sampled decisions per flop on all streets, as labels for model training. Large files.

**Before you start**
1. Runtime > Change runtime type > GPU (L4, A100 or RTX PRO 6000).
2. On your PC run `python scripts/pack_for_colab.py` and upload `dist/holdem_colab.zip` to
   `MyDrive/holdem-llm-bot/` in Google Drive.

**Budget and limits (Google AI Pro, reported figures)**
- About 200 compute units a month. Burn per hour: L4 about 1.7, A100 40GB about 5.4, A100 80GB about 7.5,
  RTX PRO 6000 about 8.7. Step 6 prints the time left after each flop: check it early, and lower FLOPS if the
  full run would use more units than you want to spend. You can add more flops later.
- No background execution on AI Pro: keep this browser tab open. Idle runtimes still burn units, so use
  Runtime > Disconnect and delete runtime when finished.

**Licence**: GTOpen (github.com/MatthewPDingle/GTOpen) is licensed under Apache 2.0.
"""),
    md("## 1. GPU and Drive"),
    code("""
!nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
from google.colab import drive
drive.mount('/content/drive')
"""),
    md("## 2. Settings"),
    code("""
import os, subprocess
DRIVE_DIR = '/content/drive/MyDrive/holdem-llm-bot'   # holds holdem_colab.zip; outputs go below it
USE       = 'play'           # play | training
POT_TYPES = '3bp200_lab srp200_lab'   # 3-bet pots are quicker, so they go first
MENU      = 'auto'           # auto picks by VRAM: v1g (16 GB), v1g_r50100 (24 GB), v2mid (40 GB), v2nodonk (80 GB)
FLOPS     = '100'            # 100 covers 7% of dealt flops, 300 covers 21%, 'all' (1,755) covers every one
GTOPEN_COMMIT = 'e995c9c75026486e0814fb7e60c84d9785764501'

vram_gb = int(subprocess.check_output(['nvidia-smi', '--query-gpu=memory.total', '--format=csv,noheader,nounits'],
                                      text=True).split()[0]) / 1024
if MENU == 'auto':
    MENU = 'v2nodonk' if vram_gb >= 75 else 'v2mid' if vram_gb >= 38 else 'v1g_r50100' if vram_gb >= 22 else 'v1g'
DUMP = '--flop-only' if USE == 'play' else '--max-nodes 600 --turn-cards 3 --river-cards 2'
OUT_ROOT = f'{DRIVE_DIR}/' + ('flop_library' if USE == 'play' else 'precompute')
print(f'GPU memory {vram_gb:.0f} GB -> menu {MENU}; output {OUT_ROOT}')
"""),
    md("## 3. Project files from Drive"),
    code("""
!rm -rf /content/holdem && mkdir -p /content/holdem
!cd /content/holdem && unzip -q "$DRIVE_DIR/holdem_colab.zip" && ls
!pip -q install pokerkit==0.7.7 requests numpy psutil pytest
"""),
    md("""
## 4. Build GTOpen with CUDA

Takes several minutes the first time. The built binaries are cached in Drive and reused on later runs if the
commit matches; they are built for any 64-bit processor, because Colab may hand out a different machine next time.
The pip NVRTC runtime is installed as a fallback in case the image's CUDA libraries are missing.
"""),
    code("""
import os
os.environ['DRIVE_DIR'] = DRIVE_DIR
os.environ['GTOPEN_COMMIT'] = GTOPEN_COMMIT
os.environ['GTOPEN_DIR'] = '/content/GTOpen'
os.environ['PATH'] = os.path.expanduser('~/.cargo/bin') + ':' + os.environ['PATH']
"""),
    code("""
%%bash
set -e
CACHE="$DRIVE_DIR/gtopen-bin-$GTOPEN_COMMIT"
if [ ! -d /content/GTOpen ]; then
  git init -q /content/GTOpen
fi
cd /content/GTOpen
git fetch -q --depth 1 https://github.com/MatthewPDingle/GTOpen.git "$GTOPEN_COMMIT"   # one version, not the whole history
git checkout -q FETCH_HEAD
pip -q install --target .cuda-nvrtc nvidia-cuda-nvrtc-cu12
mkdir -p target/release
if [ -x "$CACHE/gto-server" ] && [ -x "$CACHE/solve-cli" ]; then
  cp "$CACHE/gto-server" "$CACHE/solve-cli" target/release/ && echo "using cached binaries"
else
  curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal   # GTOpen needs Rust 1.98 or newer
  source "$HOME/.cargo/env"
  export RUSTFLAGS="-C target-cpu=x86-64"
  cargo build -q --release -p server --features gpu
  cargo build -q --release -p solver --features gpu --bin solve-cli
  mkdir -p "$CACHE" && cp target/release/gto-server target/release/solve-cli "$CACHE/"
  echo "built and cached"
fi
ls -la target/release/gto-server target/release/solve-cli
"""),
    md("## 5. Smoke test: engine tests, then one flop on the GPU"),
    code("""
!cd /content/holdem && python -m pytest tests/test_engine_basics.py tests/test_hand.py tests/test_checkdown.py tests/test_flop_library.py -q 2>&1 | tail -3
!cd /content/holdem && python oracle/precompute.py --pot-type srp200_lab --menu $MENU --flops 1 --flop-only --require-gpu \\
    --out-root /content/smoke --port 3750 2>&1 | grep -v '^tree:'
"""),
    md("""
## 6. Precompute (re-run this cell after a disconnect; finished flops are skipped)

The first line of output shows how many flops are already done. If a solve does not fit on the GPU, the run stops and
says so instead of falling back to the much slower CPU engine: choose a smaller menu in step 2.
"""),
    code("""
!cd /content/holdem && for POT in $POT_TYPES; do echo "== $POT"; python oracle/precompute.py --pot-type $POT --menu $MENU \\
    --flops $FLOPS $DUMP --require-gpu --port 3751 --out-root "$OUT_ROOT" 2>&1 | grep -v '^tree:'; done
"""),
    md("## 7. Summary"),
    code("""
import json, statistics, pathlib
for m in sorted(pathlib.Path(OUT_ROOT).glob('*/*/manifest.jsonl')):
    rows = [json.loads(l) for l in m.read_text().splitlines() if l.strip()]
    print(f'{m.parent}: {len(rows)} flops, all finished: {all(r["state"] == "done" for r in rows)}')
    print('  solve s p50 %.1f max %.1f | exploitability p50 %.3f%% max %.3f%%' % (
        statistics.median(r['solve_s'] for r in rows), max(r['solve_s'] for r in rows),
        statistics.median(r['exploitability_pct_pot'] for r in rows), max(r['exploitability_pct_pot'] for r in rows)))
"""),
    md("""
## 8. When finished

Runtime > Disconnect and delete runtime, so idle time does not burn compute units. The files stay in Drive.

For `play`, download the `flop_library` folder into the project's `data` folder and start the table with
`python -m ui.server --library data/flop_library`. For `training`, download `precompute` into `data` the same way.
"""),
]


def main() -> None:
    nb = {"cells": CELLS, "metadata": {"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "L4"},
                                        "kernelspec": {"display_name": "Python 3", "name": "python3"},
                                        "language_info": {"name": "python"}},
          "nbformat": 4, "nbformat_minor": 5}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(nb, indent=1), encoding="utf-8")
    print("wrote", OUT, len(CELLS), "cells")


if __name__ == "__main__":
    main()
