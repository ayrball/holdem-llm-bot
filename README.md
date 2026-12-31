# holdem-llm-bot

Heads-up no-limit hold'em bot and trainer. Read `docs/STATUS.md` and `docs/PRODUCT.md` first.

## Set up on a new Windows PC

Needs Git, Python 3.12, Rust, Visual Studio C++ Build Tools and, for flop solves, an NVIDIA GPU (tested
with 6 GB of VRAM; trees that do not fit are solved in parts).

```bash
python -m venv .venv
.venv/Scripts/python -m pip install pokerkit==0.7.7 numpy requests psutil pytest
git clone https://github.com/MatthewPDingle/GTOpen.git third_party/GTOpen
cd third_party/GTOpen
git checkout e995c9c75026486e0814fb7e60c84d9785764501
python -m pip install --target .cuda-nvrtc nvidia-cuda-nvrtc-cu12
cargo build --release -p server --features gpu
cargo build --release -p solver --features gpu --bin solve-cli
cd ../..
git clone https://github.com/b-inary/postflop-solver.git third_party/postflop-solver
git -C third_party/postflop-solver checkout 9d1509f
cd oracle/pfs-cli
cargo build --release
cd ../..
.venv/Scripts/python -m pytest tests -q
```

Turn and river solving needs only Rust, `third_party/postflop-solver` and `oracle/pfs-cli`: no GPU, no GTOpen and no
Visual Studio Build Tools if Rust uses its self-contained toolchain (`rustup default 1.99-x86_64-pc-windows-gnu`).
If the project path is long, set `CARGO_TARGET_DIR` to a short folder and copy `pfs-cli.exe` to
`oracle/pfs-cli/target/release/`, or Windows' 260-character path limit breaks the build. NumPy fails to
import for the same reason: put the virtual environment in a short folder such as `%USERPROFILE%\.venvs\holdem`.

## Play against the bot

```bash
.venv/Scripts/python -m ui.server                                # then open http://127.0.0.1:8765
.venv/Scripts/python -m ui.server --library data/precompute      # the same, with solved flops
```

Needs `pfs-cli`, not GTOpen. Without solved flops the bot plays flops from a simplified solve that ignores betting on later
streets. Solved flops come from `oracle/precompute.py` (local GPU) or `notebooks/colab_precompute.ipynb`. After each hand
the page reviews your decisions; hands with a solved flop get firm grades, others only "possible mistake". Your hands and
reviews are saved to `data/hands/`.

## Run the bot against scripted opponents

```bash
.venv/Scripts/python -m eval.arena --hands 1000 --workers 3 --out runs/gate1
```

Writes `hands.jsonl` and `report.txt`, continues where it stopped, and exits with code 1 if any hand had an error.

The tree test against GTOpen dumps is skipped when `data/` is absent. Copy `data/` separately; it is not in git.

GTOpen is licensed under Apache 2.0; the pinned commit contains its LICENSE. See `NOTICE`.
