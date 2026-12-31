# Current status

The current plan is [AGREED_PLAN.md](AGREED_PLAN.md), from 31 December 2026.

Riverlab now includes a playing bot, a browser interface, solver exercises, preflop charts and hand review.
The Windows executable runs without a GPU. Read [the validation log](ITERATIONS.md) for the current experiments.
The earlier review and its testing totals below describe the starting point before model training.

The active setup uses Python 3.12, PokerKit 0.7.7, GTOpen V1G and 200 big blind Lab ranges.
Use the [setup guide](../README.md) and [solver protocols](../oracle/README.md).
The plan and specifications describe future work. The review describes the state at commit b48a9ef.

- Private replay data stays in the controller. Send only the seat snapshot to a player.
- Public actions require exact chip totals for bets, raises and all-ins. Check and call take no amount.
- Two Lab tables cover 200-chip and 250-chip opening raises. Neither table covers limps.
- The bot estimates half-pot flop responses separately. The V1G solver grades still require exact menu matches.
- The GPU batch tool uses a separate output folder for verified exports. Keep the original archive for comparison.
- The offline builder creates separate data for development, validation and final tests. It does not train models.
- No human win rate or coaching benefit has been established.

## Verification after the b48a9ef review

The local archive contains 206 files from two pot types. Both use the same 103 flop classes.
All 123,600 decision paths matched the V1G engine. The offline builder kept 108,763 decision points.
It excluded 14,832 forced decisions and five other decisions with no usable hands.

| Hand records | Count |
|---|---:|
| Raw | 72,188,656 |
| Board conflicts | 4,937,890 |
| Remaining hands with zero reach | 6,412,531 |
| No possible opponent hand | 1,508 |
| Remaining forced actions | 5,265,402 |
| Kept | 55,571,325 |

The local output is in `data/clean`. Git excludes it. The original files remain in `data/precompute`.
The builder assigns 88 flop classes to development, 11 to validation and 4 to final tests.
No class appears in multiple groups. Four final test classes cannot establish broad playing strength.

The Windows test run passed 206 Python tests and 2 Rust tests.
Without the archive, 194 Python tests passed and the optional archive test skipped.
The Rust tests used a separate GNU toolchain because this laptop lacks the Microsoft linker.
Two server startup checks confirmed the requested game settings. No solve or model training ran.
The Colab checks ran locally. The hosted notebook still needs a live GPU test.

The new raw export uses gzip level 1. A small compression test used about 20% more storage.
Measure full export time and storage on the next approved batch before estimating savings.

## Historical notes

The following text records earlier experiments. Use the current setup above for new installations.

Updated 2026-10-16 (autonomous Stage 0a spike session).

## Where things are

| Item | State |
|---|---|
| Plan | `PLAN.md` is v2 (re-sequenced after the 2026-10-11 review; v1 kept at `docs/PLAN-v1.md`). Review with 26 amendments: `docs/PLAN-REVIEW.md`. |
| Specs | `docs/specs/` being drafted by a background workflow (8 specs: oracle_api, action_translation, spot_schema_v1, prompt_template_v1, hand_history_schema, eval_variance, solverbot_mvp, faithfulness_checks). See `docs/specs/README.md` once it exists. |
| Solver | `third_party/postflop-solver` cloned at commit 9d1509f (2023-10-01). Wrapper `oracle/pfs-cli` builds natively on Windows with Rust 1.99 + MSVC Build Tools (no WSL needed). Protocol in `oracle/README.md`. |
| Spike measurements | `oracle/spike/run_spike.py` (harness), `oracle/spike/results.jsonl` (raw), `docs/spike/RESULTS.md` (rendered by `oracle/spike/report.py`). |
| Engine | PokerKit 0.7.7 smoke test `engine/smoke_pokerkit.py` passes (heads-up conventions below). |
| Benchmarks | `eval/slumbot_client.py` plays hands against Slumbot (protocol verified live). GTO Wizard key not yet requested. |
| GPU | `.venv` has `torch 2.14.1+cu130`; warmed bf16 8192³ matmul about 102 TFLOPS; `torch.cuda.is_available()` is True, device reported as RTX 5070 Ti sm_120 (in the wheel's arch list), bf16 matmul runs. Native Windows is enough for PyTorch; Unsloth/vLLM still need WSL2 or Linux. Throughput to be re-timed when the CPU is idle. |
| Training | Nothing yet. |

## Facts established by the spike (replace the plan's TBD-spike placeholders)

- **Toolchain**: Rust 1.99 and MSVC Build Tools are already installed; cargo builds postflop-solver natively. Two patches were needed: disable the crate's `bincode` feature (its rc pin no longer compiles) and allow Rust 1.99's new `dangerous_implicit_autorefs` lint. WSL2 is not installed; slumbot2019 (C++, gcc) would need it, which is one more reason the plan drops that dependency.
- **Tree memory (16-bit), menu v1, pots from `run_spike.py`**: 200bb single-raised pot flop 6 to 22 GB depending on the flop (monotone 6, paired 13 to 14, rainbow 21 to 22; median 17 GB over 20 flops). 200bb 3-bet pot flop 2.2 GB. 100bb single-raised flop 13 GB. Turn trees 0.00 to 0.03 GB, river trees under 0.01 GB. The original wide menu (four sizes every street) needs 93 to 185 GB per flop and is infeasible on this machine. The "raise = all-in only" fallback menu needs 2.3 GB per flop.
- **Turn and river solves (16-bit, 0.5% pot target, 16 threads)**: every turn solve finished in 0.1 to 0.7 s wall, every river solve in about 0.1 s, across 200bb SRP, 100bb SRP and 200bb 3-bet pots. Live turn/river re-solving is therefore comfortably real-time, including re-solving after inserting a human's off-tree bet size.
- **Flop solves (16-bit, 0.5% pot, 16 threads)**: 200bb single-raised pot, menu v1: monotone Jc9c5c 264 s (6.2 GB), two-tone Ts9s8c 416 s (12.8 GB), rainbow Ks7h2d / Qd9c4s and paired As5h5d not converged after the 480 s cap (21 GB and 13 GB). Raise = all-in-only menu: Ks7h2d 233 s, Jc9c5c 46 s. Conclusion: live flop solving at 200bb is not real-time; flop strategies must be precomputed (or the first pass runs at 100bb). Follow-up at a 1% target: the rainbow 200bb flop still took 584 s (exploitability 0.91%), so relaxing the target does not rescue CPU flop solving. The remaining follow-up runs were stopped on 2026-10-16 evening when the owner redirected solver work to the GPU; see "GPU solver" below.
- **PokerKit heads-up conventions (0.7.7)**: with `create_state(..., (50, 100), 100, (20000, 20000), 2)`, seat 0 posts the big blind and seat 1 posts the small blind; seat 1 (button/SB) acts first preflop, seat 0 (BB) acts first postflop; min raise after a 300 bet is to 600, after a raise to 1,000 the min re-raise is to 1,700. Random play: about 300 hands/s in pure Python with chip conservation holding over 3,000 hands.
- **Slumbot API**: `POST /api/new_hand` and `POST /api/act` with `{token, incr}`; action strings use `/` between streets and `k c f b<total-this-street>`; `client_pos` 0 means the client is the big blind; the response at hand end carries `winnings` and `bot_hole_cards`. Stacks 20,000, blinds 50/100, so 200bb. No AIVAT or deal control is offered, as the plan assumed.

## GPU solver (added 2026-10-16 evening, after the owner redirected solver work to the GPU)

- **Candidate**: GTOpen (`third_party/GTOpen`, Rust, optional CUDA engine via the pip NVRTC runtime, no CUDA toolkit). Built natively on Windows with `cargo build --release -p solver --features gpu --bin solve-cli`. **No LICENSE file in the repo**: fine for local evaluation, not yet safe as a dependency; ask the author before relying on it (see `oracle/README.md`).
- **Sanity**: GTOpen's own 1.35M-node benchmark flop solved to 0.28% of pot in 10.3 s on the RTX 5070 Ti (47 ms/iteration; the author's RTX 3090 figure is 52 ms).
- **VRAM is the constraint**: the GPU engine uses f32 arenas and needs about 2x the arena size in VRAM. On 16 GB that caps trees at roughly 1.5M nodes with single-raised-pot ranges (522/773 hands). The full v1 menu (two flop sizes for both players, 2.5x re-raise chains, all-in always offered) is 9.1M nodes / 44 GB and does not fit; offering all-in at every node roughly doubles the tree.
- **Menus that fit, 200bb single-raised pot, five boards, target 0.5% pot** (`docs/spike/RESULTS.md` section 3):
  - `var_H`: one raise per street (plus all-in), OOP flop 75%, IP flop 33/75%, turn 66%, river 50/100%: 11 to 26 s per flop (median about 21 s), peak GPU memory 15.8 GB.
  - `var_I`: two raises per street, OOP and IP flop 75%, turn 66%, river 100%: 9 to 29 s, peak 12.8 GB.
  - 3-bet pot with the full v1 menu: 9 to 27 s, peak 9.8 GB.
- **Same-tree CPU vs GPU**: `var_H` on Ks7h2d took 259.8 s on GTOpen's CPU engine (16 threads, i16 storage) and 22.8 s on the GPU, identical iteration count and exploitability: 11.4x.
- **Server path (the integration we use)**: `oracle/gtopen_client.py` starts `gto-server.exe` (built with `--features gpu`), builds the spot over HTTP, solves, polls status and dumps node views. The server estimates VRAM more conservatively than the CLI (17.4 GB for the two-size-river menu vs 15.7 GB actually allocated) and silently falls back to CPU (407 s) unless `SOLVER_GPU_MEM_MB` is raised; with the override that menu ran 11–86 s. The chosen **menu v1g** (river 100% only: 890k nodes, 10 GB estimate) needs no override and ran 10.6–11.4 s per flop. Dump throughput: about 90 ms per node view; 300 nodes = 190k hand rows in 27 s.
- **Consequences**: (1) live flop solving becomes viable at 200bb within the plan's 30 s budget if the menu is trimmed to `var_H`/`var_I` size; (2) a full 1,755-flop precompute is about 10 hours per pot type on this GPU instead of weeks on the CPU; (3) `pfs-cli` (CPU, postflop-solver) remains the engine for turn/river (sub-second) and for anything GTOpen cannot express. Decision for the owner: adopt GTOpen for flops (licence question first) and accept the trimmed flop menu, or precompute with the fuller menu on CPU overnight at about 5 to 10 minutes per flop.

## Preflop ranges (added 2026-10-16 late evening)

- **Source**: GTOpen's Preflop Lab via `oracle/gtopen_preflop.py` (POST /api/preflop/spot, /solve, /node, /export). Heads-up, 200bb, SB posts 0.5 and acts first, open 2.5x, 3-bet 3.5x the open (8.75 bb), 4-bet 2.2x (19.25 bb), all-in available, realization model `balanced`, no rake. The solve converged to a best-response gap of about 0.002 bb per player in 150 iterations, about 1 s on the GPU.
- **Frequencies**: SB opens 73.6% / folds 26.4% (no limp in the tree). BB vs open: fold 28.2%, call 51.6%, 3-bet 20.3%. SB vs 3-bet: fold 45.0%, call 48.1%, 4-bet 6.1%, jam 0.8%. These sit in the plausible band for 200bb heads-up with this sizing; they come from a continuation model (GTOpen's own caveat), not a full postflop solve, so the plan's own preflop CFR+ is now a validation task rather than the source.
- **Exports** (`oracle/preflop/hu200bb.json`): open-call line -> OOP = BB, IP = SB, pot 5.0 bb, 197.5 bb behind; 3-bet-call line -> pot 17.5 bb, 191.25 bb behind. Range strings are weighted combos in GTOpen syntax and feed the postflop solver directly.
- **VRAM with real ranges, menu v1g, Ks7h2d**: open-call 921/996 hands -> 14.1 GB estimate (fits under the 15.3 GB cap); pruned below weight 0.05 -> 723/903 hands, 12.2 GB. 3-bet pot 273/583 hands -> 5.6 GB. `oracle/precompute.py` exposes these as pot types `srp200_lab` and `3bp200_lab` with the 0.05 prune. Pilot with these ranges (3 flops each, GPU): single-raised solve 6–16 s + 600-node dump 24–28 s (about 480k hand rows per flop); 3-bet pot solve 2–4 s + dump 12–15 s. The dump, not the solve, is now the per-flop bottleneck; a 100-flop run per pot type was started 2026-10-16 late evening (`data/precompute/{srp200_lab,3bp200_lab}/v1g/`).

## PAUSED 2026-10-16 21:30 (owner's request) - how to resume

State when paused:
- Precompute DONE 2026-10-17: `srp200_lab` and `3bp200_lab` (menu v1g) each have 103 flops (100-flop weighted sample plus the 3-flop pilot), 2.9 GB and 1.4 GB of gzip dumps, 600 sampled nodes per flop. (Earlier note: 17 of 100 flops were done at the pause, manifest at `data/precompute/srp200_lab/v1g/manifest.jsonl`; `3bp200_lab` not started. Resume (skips finished flops):
  `python oracle/precompute.py --pot-type srp200_lab --menu v1g --flops 100 --max-nodes 600 --turn-cards 3 --river-cards 2 --port 3743`
  then the same with `--pot-type 3bp200_lab`.
- Specs workflow: 52 of 54 agents finished (all drafts, reviews and per-spec fixes are on disk in `docs/specs/`); the cross-spec consistency check and the `docs/specs/README.md` index did not run. Resume from the Claude session with `Workflow({scriptPath: "~/.claude/projects/E--projects-holdem-llm-bot-third-party-postflop-solver/ec89398e-895d-485b-bff2-251a96a5792e/workflows/scripts/poker-specs-drafting-wf_d9945295-3df.js", resumeFromRunId: "wf_d9945295-3df"})`; the 52 finished agents replay from cache. Until then, treat `docs/specs/*.md` as near-final drafts that have not been reconciled with each other, and note that `oracle_api.md` predates the GPU decision (it specifies postflop-solver for flops; GTOpen now owns flops, postflop-solver owns turn/river).
- No solver or server processes are running. Ports 3737-3743 are free.

Owner's note at pause: the LLM training side (Stage 1 SFT and later) is to run on Google Colab GPUs under the Google AI Pro plan rather than locally; the local RTX 5070 Ti stays the solver GPU. That resolves open decision 12 (WSL2) for training: Colab is Linux, so Unsloth/vLLM run there without WSL2.

Next session, in order: (1) resume the specs workflow and read `docs/specs/README.md`; (2) add a GTOpen flop-engine addendum to `oracle_api.md`; (3) implementation workflow for the SolverBot components (engine glue, action translation, oracle client wrapper, templated explanations, hand-history SQLite, minimal HTMX UI) with one writer per package; (4) finish the 100-flop precomputes; (5) owner posts the GTOpen licence request.

## Specs finished 2026-10-17

All eight specs in `docs/specs/` are drafted, reviewed twice, fixed and cross-checked; the index with every open question and the TBD-spike table is `docs/specs/README.md` (about 13,000 lines across the specs). The cross-check found 41 contradictions and 11 gaps and resolved most of them, chiefly one output format (the faithfulness layout: five-line think block, three-key JSON action, claims_v2), one EV convention and one draw rule. Still open for the owner or a later pass:
- **GPU decision not yet reflected**: the specs still name postflop-solver as the flop oracle and use menu m1; GTOpen on the GPU with menu v1g is the actual flop engine (oracle_api.md open question 15 records it). The built code follows v1g (`engine/menus.py`, verified against the GTOpen dumps).
- Ratify the integer-draw amendment to shared decision 5 (k = floor(100u)).
- Three specs are still missing: features (equity, range state), agent tiers (outage ladder), and the GTO Wizard client.
- Whether held-out (test/val) flop classes may be precomputed for play-only use.

Code built against the specs so far: `engine/` (cards, deterministic deals and draws, PokerKit hand wrapper, GTOpen tree replica) and `oracle/preflop_tree.py`; 27 tests pass.

## Colab path (added 2026-10-17)

- `python scripts/pack_for_colab.py` writes `dist/holdem_colab.zip` (engine, oracle scripts, preflop tree; GTOpen excluded because it has no licence). Upload it to `MyDrive/holdem-llm-bot/`.
- Open `notebooks/colab_precompute.ipynb` in Colab with a GPU runtime and run all cells. It mounts Drive, unzips the bundle, clones GTOpen at b69ea07, builds `gto-server` and `solve-cli` with CUDA (binaries cached in Drive), runs the tests and a one-flop smoke test, then runs `oracle/precompute.py --out-root <Drive>`; re-running after a disconnect skips finished flops. Regenerate the notebook with `python scripts/make_colab_notebook.py`.
- The menu is picked by VRAM. Server VRAM estimates, 200bb single-raised pot with the Preflop-Lab ranges (3-bet pots need far less): v1g 11.9 GB (local card), v1g_r50100 20.8 GB (L4), v2mid 35.0 GB (A100 40GB; adds a second OOP flop size and OOP turn/river leads), v2nodonk 56.4 GB (A100 80GB; two raises per street), v2big 80.5 GB (96 GB card only, or 3-bet pots at 20.6 GB). None of the v2 menus has been solved yet; the engine replica (`engine/menus.py`) only covers v1g, so dumps from other menus need their menu added there before the tree test can check them.
- Scripts are now portable: binary names drop `.exe` off Windows, `GTOPEN_DIR` overrides the checkout path, the pip NVRTC directory is optional (`LD_LIBRARY_PATH` on Linux), and `precompute.py --out-root` writes anywhere. Verified locally after the change (one 3-bet-pot flop on the GPU).
- Not done: a training notebook (needs the Stage 1 dataset builder first).

## Next steps (in order)

1. **Decided 2026-10-16 (owner): go with the GPU.** Flop engine = GTOpen CUDA, menu v1g = `var_H`, 200bb first pass. Owner still needs to post the licence request (`docs/gtopen-licence-request.md`).
2. Fold the measured numbers into `PLAN.md` section 3 (CPU row), 4.1 (menu) and 5 (Stage 0a exit criteria).
3. Flop label generation now runs through `oracle/precompute.py` (GTOpen server on the GPU, menu v1g, sampled node dumps to `data/precompute/<pot_type>/<menu>/`, resumable manifest). A 10-flop pilot with the spike's placeholder ranges ran 2026-10-16 evening: all on GPU, solve 5–12 s (p50 7.4 s), dump of 600 sampled nodes 9–12 s, about 19 s wall per flop, exploitability 0.43–0.50% of pot, 3.8M hand rows. Extrapolation: all 1,755 flops in about 9 hours per pot type. Uncompressed dumps were 107 MB per flop, so dumps are now gzip JSON Lines. Real runs need the preflop ranges from step 4. `pfs-cli` (postflop-solver, CPU) stays for turn/river live solves and still needs: strategy locks, 1,326-vector ranges, persistent mode.
4. Validate the Preflop-Lab ranges (own 169-class CFR+ as a cross-check, or against published HU charts) and write the range-handoff acceptance test against the exported strings.
5. SolverBot MVP (Stage 0b) per `docs/specs/solverbot_mvp.md`.
6. Request a GTO Wizard Benchmark API key (lead time unknown).

## Decisions still open for the owner

See `PLAN.md` section 10. The ones the spike makes urgent: stack depth for the first full pass (200bb flop trees fit in RAM but are slow; 100bb is 40% smaller), and whether WSL2 may be installed (needed for Unsloth/vLLM later; native Windows is enough for the solver and the engine).
