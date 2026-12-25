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

Solves canonical flops with GTOpen's CUDA solver and writes sampled node dumps (every hand's strategy, EV and
equity at up to 600 nodes per flop) to Google Drive. The run is **resumable**: if Colab disconnects, run the
cells again from the top and finished flops are skipped.

**Before you start**
1. Runtime > Change runtime type > GPU (L4, A100 or RTX PRO 6000).
2. On your PC run `python scripts/pack_for_colab.py` and upload `dist/holdem_colab.zip` to
   `MyDrive/holdem-llm-bot/` in Google Drive.

**Budget and limits (Google AI Pro, reported figures)**
- About 200 compute units a month. Burn per hour: L4 about 1.7, A100 40GB about 5.4, A100 80GB about 7.5,
  RTX PRO 6000 about 8.7. A precompute of 100 flops takes roughly 30 to 60 minutes.
- No background execution on AI Pro: keep this browser tab open. Idle runtimes still burn units, so use
  Runtime > Disconnect and delete runtime when finished.

**Licence**: GTOpen (github.com/MatthewPDingle/GTOpen) has no licence file. This notebook clones it from
GitHub for local use; do not copy or share the built binaries.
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
POT_TYPE  = 'srp200_lab'     # srp200_lab | 3bp200_lab
MENU      = 'auto'           # auto picks by VRAM: v1g (16 GB), v1g_r50100 (24 GB), v2mid (40 GB), v2nodonk (80 GB)
FLOPS     = '100'            # a number (deterministic weighted sample) or 'all' (1,755 flops)
MAX_NODES = 600              # sampled decision nodes dumped per flop
GTOPEN_COMMIT = 'b69ea07'

vram_gb = int(subprocess.check_output(['nvidia-smi', '--query-gpu=memory.total', '--format=csv,noheader,nounits'],
                                      text=True).split()[0]) / 1024
if MENU == 'auto':
    MENU = 'v2nodonk' if vram_gb >= 75 else 'v2mid' if vram_gb >= 38 else 'v1g_r50100' if vram_gb >= 22 else 'v1g'
OUT_ROOT = f'{DRIVE_DIR}/precompute'
print(f'GPU memory {vram_gb:.0f} GB -> menu {MENU}; output {OUT_ROOT}/{POT_TYPE}/{MENU}')
"""),
    md("## 3. Project files from Drive"),
    code("""
!rm -rf /content/holdem && mkdir -p /content/holdem
!cd /content/holdem && unzip -q "$DRIVE_DIR/holdem_colab.zip" && ls
!pip -q install pokerkit==0.7.7 requests numpy psutil pytest
"""),
    md("""
## 4. Build GTOpen with CUDA

Takes about 5 minutes the first time. The built binaries are cached in Drive and reused on later runs if the
commit matches. The pip NVRTC runtime is installed as a fallback in case the image's CUDA libraries are missing.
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
  git clone -q https://github.com/MatthewPDingle/GTOpen.git /content/GTOpen
fi
cd /content/GTOpen && git checkout -q "$GTOPEN_COMMIT"
pip -q install --target .cuda-nvrtc nvidia-cuda-nvrtc-cu12
mkdir -p target/release
if [ -x "$CACHE/gto-server" ] && [ -x "$CACHE/solve-cli" ]; then
  cp "$CACHE/gto-server" "$CACHE/solve-cli" target/release/ && echo "using cached binaries"
else
  command -v cargo >/dev/null || (curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal)
  source "$HOME/.cargo/env"
  cargo build -q --release -p server --features gpu
  cargo build -q --release -p solver --features gpu --bin solve-cli
  mkdir -p "$CACHE" && cp target/release/gto-server target/release/solve-cli "$CACHE/"
  echo "built and cached"
fi
ls -la target/release/gto-server target/release/solve-cli
"""),
    md("## 5. Smoke test: engine tests, then one flop on the GPU"),
    code("""
!cd /content/holdem && python -m pytest tests -q -k "not gtopen" 2>&1 | tail -3
!cd /content/holdem && python oracle/precompute.py --pot-type $POT_TYPE --menu $MENU --flops 1 --max-nodes 50 \\
    --out-root /content/smoke --port 3750 2>&1 | grep -v '^tree:'
"""),
    md("""
## 6. Precompute (re-run this cell after a disconnect; finished flops are skipped)

The first line of output shows how many flops are already done. Check that every row says `gpu=True`; `gpu=False`
means the tree did not fit and the solve fell back to the CPU, which is about 40 times slower. Stop the cell
and choose a smaller menu in step 2 if that happens.
"""),
    code("""
!cd /content/holdem && python oracle/precompute.py --pot-type $POT_TYPE --menu $MENU --flops $FLOPS \\
    --max-nodes $MAX_NODES --turn-cards 3 --river-cards 2 --port 3751 --out-root "$OUT_ROOT" 2>&1 | grep -v '^tree:'
"""),
    md("## 7. Summary"),
    code("""
import json, statistics, pathlib
d = pathlib.Path(OUT_ROOT) / POT_TYPE / MENU
rows = [json.loads(l) for l in (d / 'manifest.jsonl').read_text().splitlines() if l.strip()]
print(f'{len(rows)} flops in {d}')
print('all on GPU:', all(r['gpu'] for r in rows))
print('solve s p50 %.1f max %.1f | exploitability p50 %.3f%% max %.3f%%' % (
    statistics.median(r['solve_s'] for r in rows), max(r['solve_s'] for r in rows),
    statistics.median(r['exploitability_pct_pot'] for r in rows), max(r['exploitability_pct_pot'] for r in rows)))
print('hand rows:', sum(r['dump_hand_rows'] for r in rows))
"""),
    md("""
## 8. When finished

Runtime > Disconnect and delete runtime, so idle time does not burn compute units. The dumps stay in Drive;
download the `precompute/<pot type>/<menu>/` folder into `E:\\projects\\holdem-llm-bot\\data\\precompute\\` to use
them locally.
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
