# holdem-llm-bot

Heads-up no-limit hold'em bot and trainer. Read `docs/STATUS.md` and `docs/PRODUCT.md` first.

## Set up on a new Windows PC

Needs Git, Python 3.12, Rust, Visual Studio C++ Build Tools and, for flop solves, an NVIDIA GPU (about 12 GB
of VRAM for 200bb single-raised pots).

```bash
python -m venv .venv
.venv/Scripts/python -m pip install pokerkit==0.7.7 numpy requests psutil pytest
git clone https://github.com/MatthewPDingle/GTOpen.git third_party/GTOpen
cd third_party/GTOpen
git checkout b69ea07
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

The tree test against GTOpen dumps is skipped when `data/` is absent. Copy `data/` separately; it is not in git.

GTOpen is licensed under Apache 2.0 (added by its author after the pinned commit). See `NOTICE`.
