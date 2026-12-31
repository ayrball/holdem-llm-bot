# oracle/ — solver layer

## pfs-cli (spike build)

A thin Rust wrapper around `third_party/postflop-solver` (b-inary, AGPL-3.0, pinned commit
`9d1509f` 2023-10-01). It runs as a separate process: one JSON request on stdin, one JSON
response on stdout. Keeping it out-of-process keeps the AGPL code isolated and avoids a PyO3
build for a library whose development is suspended.

Build (Rust 1.99, MSVC Build Tools present):

```bash
cd oracle/pfs-cli && cargo build --release
```

Notes on the build:
- `default-features = false, features = ["rayon"]` because the crate's `bincode = "2.0.0-rc.3"`
  pin no longer compiles against current bincode 2.x; we do not need file serialisation.
- `.cargo/config.toml` sets `target-cpu=native` (AVX2 on this CPU) and allows the
  `dangerous_implicit_autorefs` lint that Rust 1.99 raised to deny-by-default.

### Request

```json
{
  "oop_range": "TT-22, ATs-A2s, ...",      // postflop-solver range syntax, OOP = big blind heads-up
  "ip_range":  "22+, A2s+, ...",
  "board": "Td9d6h" | "Td9d6hQc" | "Td9d6hQc2s",   // 3, 4 or 5 cards -> flop/turn/river solve
  "starting_pot": 500,
  "effective_stack": 19750,
  "flop":  {"bet": "33%, 75%", "raise": "2.5x"},   // same sizes for both players in v1
  "turn":  {"bet": "66%",      "raise": "2.5x"},
  "river": {"bet": "50%, 100%","raise": "2.5x"},
  "turn_donk": null, "river_donk": null,           // optional donk sizes, e.g. "50%"
  "add_allin_threshold": 1.5, "force_allin_threshold": 0.15, "merging_threshold": 0.1,
  "target_exploitability_pct": 0.5,               // % of starting pot
  "max_iterations": 1000,
  "compression": true,                             // 16-bit storage (halves memory)
  "solve": true,                                   // false = build only, report memory
  "history": [],                                   // action indices to apply before reporting
  "threads": 0,                                    // 0 = all logical cores
  "include_hands": true                            // per-hand vectors in the response
}
```

Bet-size string grammar is postflop-solver's: `%` of pot, `x` previous bet (raises only),
`c` chips, `e` geometric, `a` all-in.

### Response

```json
{
  "ok": true, "error": null, "board": "...", "initial_state": "Flop|Turn|River", "threads": 16,
  "num_oop_hands": 522, "num_ip_hands": 773,
  "root_actions": ["Check", "Bet(165)", "Bet(375)"],
  "memory_bytes": 45660000000, "memory_bytes_compressed": 23120000000, "compression": true,
  "build_ms": 211, "alloc_ms": 900, "solve_ms": 123456,
  "solved": true, "exploitability": 2.3, "exploitability_pct_pot": 0.46, "target_exploitability": 2.5,
  "node": {
    "player": 0, "is_terminal": false, "is_chance": false,
    "actions": ["Check", "Bet(165)", "Bet(375)"], "total_bet": [0, 0],
    "hands": ["5c4c", ...],            // private cards of the acting player, solver order
    "weights": [...],                  // normalised reach weights per hand
    "strategy": [[...], [...], [...]], // strategy[action][hand]
    "ev": [...], "equity": [...],      // per hand, in chips and [0,1]
    "avg_equity": 0.53, "avg_ev": 91.9
  }
}
```

Validated against the solver's README example (`Td9d6hQc`, pot 200, stack 900, sizes
`60%, e, a` / `2.5x`): identical root actions, hand ordering and hand counts; solve 172 ms on
16 threads.

### Persistent mode (`pfs-cli --serve`, added 2026-12-25)

Used by `pfs_client.py` for live turn and river decisions. One JSON request per line on stdin, one reply per line
on stdout. Every request may carry an `id`; replies have `id`, `ok`, and on failure `code` and `error`.

| op | Fields | Reply |
|---|---|---|
| `solve` | As the one-shot request, except: ranges may be 1,326-weight arrays (`combo_index` order); only the streets being solved need sizes; no `history`, `threads` or donk sizes; plus `forced_line`, `time_limit_ms` (15000), `max_memory_mb` (4096) | `handle`, `status` (`converged`, `time_limit`, `max_iterations`), `exploitability_pct_pot`, `iterations`, `solve_ms`, `memory_bytes` |
| `node` | `handle`, `history` (tokens, e.g. `["bet:825", "call", "deal:2c"]`) | `kind` (`action`, `chance`, `terminal`), `board`, `pot`, `player`, `actions`, `strategy[action][hand]`, `action_ev[action][hand]`, and per seat `combos`, `reach`, `matchups`, `equity`, `ev` |
| `release` | `handle` | `released` |
| `ping` | | `version`, `threads` |

- Tokens are the engine's (`bet:<to>`, `raise:<to>`, `allin:<to>`, street totals in chips). Aggressive actions match by amount.
- `forced_line` inserts each listed action if the menu lacks it and removes every alternative (P-mode of
  `docs/specs/action_translation.md` 6.3). It does not narrow ranges: the caller passes the ranges after those actions.
- EVs are gross chips: fold is 0 and chips already in the pot are not subtracted.
- This is the interim worker, not the `hu-oracle` protocol of `docs/specs/oracle_api.md`. It has no locks and no cache.

`pfs_client.decide(client, snapshot, oop_range, ip_range)` solves the current street and draws the action. When a line
is off the menu, or the solver gives it almost no range, it re-solves with `forced_line` and sets `Decision.forced`. The
ranges are then **not** narrowed by that street's earlier actions; that needs the range tracker (not built yet).

### Not yet implemented (needed for Stage 0b)

- Full-tree dump (every node, every hand) for node-level label extraction.
- Strategy locks (`lock_current_strategy`) for exploit nodelocks.

## spike/

`run_spike.py` measures tree size, memory and solve time for the Stage 0a go/no-go
(`--phase build|solve|all`). `report.py` renders `docs/spike/RESULTS.md` from `results.jsonl`.

## GTOpen (GPU engine, under evaluation since 2026-10-16)

`third_party/GTOpen` (MatthewPDingle/GTOpen, commit b69ea07 2026-09-19) is a Rust heads-up postflop
solver with an optional CUDA engine. It builds natively on Windows with the MSVC toolchain; the CUDA
path needs only the pip package `nvidia-cuda-nvrtc-cu12` (installed into `.cuda-nvrtc/` inside the
repo, as its launcher expects) plus the NVIDIA driver, no CUDA toolkit.

Build and run:

```bash
cd third_party/GTOpen && cargo build --release -p solver --features gpu --bin solve-cli
PATH="$PWD/.cuda-nvrtc/nvidia/cuda_nvrtc/bin:$PATH" SOLVER_GPU=1 ./target/release/solve-cli.exe spot.json 3000 0.5
```

Spot files live in `oracle/spike/gpu/`; the runner is `oracle/spike/gpu_spike.py`. The GPU engine uses
f32 arenas and needs roughly twice the arena size in VRAM (staging + arenas), which on the 16 GB card
means trees of about 1.5M nodes at single-raised-pot range sizes. Results are in `docs/spike/RESULTS.md`.

**Licence caveat**: the GTOpen repository has no LICENSE file as of the pinned commit. Without a
licence the code is all-rights-reserved by default; local evaluation is one thing, redistribution or
bundling is another. Before GTOpen becomes a dependency, ask the author for a licence (open an issue)
or treat it as a benchmark reference only.

### Python tooling around GTOpen (2026-10-16)

| File | Purpose |
|---|---|
| `gtopen_client.py` | Starts `gto-server.exe` (GPU), builds a spot (`POST /api/spot`), solves (`/api/solve` + `/api/status` polling), fetches node views (`/api/node`) and dumps a sampled tree as JSON Lines (`.jsonl.gz`). Menus: `v1g` (chosen), `v1g_r50100`, `v1_full`. `--gpu-mem-mb` overrides the server's conservative VRAM estimate; `--no-solve` prints tree size and VRAM estimate only. |
| `precompute.py` | Overnight flop precompute: canonical flops from `solve-cli flops <n|all>`, one GPU solve + node dump per flop, resumable manifest under `data/precompute/<pot_type>/<menu>/`. Pot types `srp200_lab` / `3bp200_lab` use the Preflop-Lab ranges (weights below 0.05 pruned); `srp200` / `3bp200` / `srp100` use the spike's placeholder ranges. Pilot: about 19 s wall per flop. |
| `gtopen_preflop.py` | Heads-up preflop solve in GTOpen's Preflop Lab and export of the flop-node ranges for the open-call and 3-bet-call lines to `preflop/hu200bb.json`. |
| `spike/gpu_spike.py` | CLI-based GPU batch benchmark (`solve-cli batch`) used for the timing tables in `docs/spike/RESULTS.md`. |

Dump record (one JSON object per action node): `path` (list of `{type: action, index}` / `{type: card, card}` steps),
`street`, `board`, `pot`, `put`, `player` (0 = OOP = big blind), `actions` (label, kind, amount), `hands` (acting
player: combo, weight, reach, valid, eq, ev, strategy per action, evs per action) and `opp_hands` (reach/EV only).
EVs are in GTOpen's pot-share convention: reach-and-valid-weighted average EV of OOP plus IP equals the pot.
