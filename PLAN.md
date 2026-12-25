# Heads-Up No-Limit Hold'em LLM Bot — Project Plan (v2)

Status: planning only (no code yet). v2 written 2026-10-16. It revises v1 (written 2026-10-10, kept
verbatim at `docs/PLAN-v1.md`) by applying the 26 amendments of the 2026-10-11 review in
`docs/PLAN-REVIEW.md`. Stage numbers are kept from v1 so the review's references still resolve;
sections 5 and 11 list the stages in the new execution order (0a, 0b, 1, 3, 2, 4).
Project root: `E:\projects\holdem-llm-bot`

## 1. Goal

Build a heads-up no-limit Texas Hold'em (HUNL) bot whose decision-maker is a fine-tuned
open-weights LLM that:

1. Learns from poker solvers (game-theory-optimal strategies) rather than only from human hands.
2. Improves recursively: play → find its own mistakes against the solver → re-train → re-evaluate → repeat.
3. Explains its reasoning in plain language for each action.
4. Plays against humans through a local web UI and wins against recreational and intermediate players,
   with a measurable path toward strong players.

Scope note: "the bot" in item 4 means the shipping agent, which is the LLM with a solver check
(Tiers B/C in section 4.5). Tier A (the LLM alone, no solver at play time) is the research track: it
is built, measured and reported separately, and its results are never used as evidence for the
shipping agent's strength.

## 2. What the research says (and what it means for us)

| Finding | Source | Consequence for this project |
|---|---|---|
| Frontier LLMs played zero-shot lose 16–30 bb/100 to a GTO bot. Failure modes: misreading own cards, no range thinking, unbalanced frequencies. | GTO Wizard Benchmark, arXiv 2603.23660 | A raw LLM cannot win. The LLM must be fed structured state + computed features and trained on solver output. |
| GTO Wizard AI beats Slumbot by 19.4 ± 4.1 bb/100 over 150k hands. | GTO Wizard Benchmark, arXiv 2603.23660 | Beating Slumbot is a weak claim, so Slumbot is a sanity check and not an exit gate. A bot at +5 vs Slumbot is expected to be around −14 vs GTO Wizard AI (transitivity is imperfect); a −5 stretch vs GTO Wizard implies roughly +14 vs Slumbot. PokerSkill's "beats Slumbot" is such an indirect comparison. |
| PokerBench is an 11,000-scenario benchmark. Fine-tuning raises its accuracy, but the authors report that gameplay against GPT-4 exposed the limits of simple SFT, so accuracy does not equal playing strength. (Check the paper for the training-set size before quoting one.) | PokerBench, arXiv 2501.08328 | SFT is a first stage, not the whole plan, and benchmark accuracy is not a strength metric. Gates use on-policy EV loss and duplicate matches (section 7), not accuracy. |
| SpinGPT is a three-player Spin & Go model. Its +13.4 ± 12.9 bb/100 vs Slumbot (95% CI, 30k hands) was scored by the SFT-only model with a hand-coded rule replacing all-ins (deep-stack patch). The later offline preference-aligned model (78% tolerant solver-match, ~270k solver hands) was never played against Slumbot. | SpinGPT, arXiv 2509.22387 | Directional evidence that solver-labelled SFT can transfer. It is not a validated heads-up result, not evidence for RL, and not a source for any target number. |
| Giving the LLM a solver/equity/range tool in the loop fixes factual errors and yields faithful explanations; trained with SFT (55k traces filtered for solver consistency) then PPO with a reward = action match + format + tool use. Step-level reward from CFR regrets beats outcome-only reward. Results are on Leduc and Limit Hold'em with a 7B model. Its SFT filter checks action match against CFR+ output and LLM-judge scores for factual alignment and action-reasoning consistency; it does not describe a numeric regex filter, and it does not address mixed strategies. | ToolPoker / RIRL, arXiv 2602.00528 (ICLR 2026) | Reward design: dense EV-loss-vs-solver reward per decision, not only hand outcome. Explanations are conditioned on solver facts. Our faithfulness filter is programmatic claim verification plus a judge pass (section 5, Stage 1), which goes beyond ToolPoker's filter; mixed strategies are handled by the RNG draw in section 4.4. |
| Self-play RL on zero-sum games (incl. Kuhn poker) with role-conditioned advantage estimation stabilizes multi-turn LLM training. | SPIRAL, arXiv 2506.24119 (ICLR 2026) | Reference only. Multi-turn self-play RL is dropped from the default plan (Stage 2) and revisited only if a concrete reward needs trajectory credit. |
| A solver-free "skill library" prompt layer cut frontier-LLM losses by ~50% (to about −5.7 bb/100 vs GTO Wizard) and beat Slumbot. CC BY-NC license. | PokerSkill, arXiv 2605.30094, github.com/lbn187/PokerSkill | Good design reference for the context engine (retrieve only relevant strategy fragments). Can't copy code into anything commercial. |
| Non-LLM self-play (VRPO) reached +33 mbb/hand vs Slumbot after 63 h on 4×RTX 5090. | arXiv 2605.19235 | A classical strategy is the cheap strong baseline. Here that role is played by the live-solve SolverBot (Tier C); the LLM's job is to approximate and explain it, then exceed it by exploiting humans. |

Open-source solver, data and tooling landscape:

| Tool | What | License / status | Role here |
|---|---|---|---|
| postflop-solver (b-inary, Rust) | Fast Discounted-CFR postflop library; backend of wasm/desktop-postflop; exposes node locking (`lock_current_strategy`) | AGPL-3.0, development suspended 2023 but functional | **The postflop oracle** for flop, turn and river: full cards, no abstraction, run as a pinned-commit subprocess with a stdin/stdout JSON CLI (no PyO3) |
| TexasSolver (bupticybee, C++) | Postflop solver with console mode and JSON strategy dump; GPU fork exists | AGPL-3.0; code integration needs commercial license, calling the release binary is allowed | Optional cross-check only. The binary is never committed, bundled or placed in a container image |
| slumbot2019 (Eric Jackson, C++) | CFR+, MCCFR, card and betting abstractions, subgame resolving, best response | MIT | Time-boxed cross-check for our own preflop CFR+ (section 4.2); not a dependency and no flop blueprint |
| OpenSpiel `universal_poker` | HUNL/limit game definitions, CFR, exploitability | Apache-2.0 | Small-game sanity tests (Kuhn, Leduc, short-stack HUNL) and exploitability on abstractions |
| PokerKit (U of Toronto) | Pure-Python engine, hand evaluation, 99% test coverage; the PokerKit paper reports ~847 games/s on a laptop core | MIT | Game engine for the environment and UI; version pinned; heads-up behaviour differential-tested against Slumbot's action strings |
| Slumbot (slumbot.com) | Public HUNL bot, 200bb, 50/100 blinds, HTTP API (`new_hand`, `act`) | Free | **Sanity-check opponent** (20–30k hands in the background); not an exit gate |
| GTO Wizard Benchmark API | Superhuman HUNL agent, 200bb, AIVAT scoring, public leaderboard | Key by application at benchmark.gtowizard.com; play-only; hands are eval-only and never enter training (confirm at benchmark.gtowizard.com/terms); reportedly capped at 100k hands per user per month | **Final strength benchmark** |
| jevonmao/postflop-solver-reasoning-traces-1m (Hugging Face dataset) | 468k rows of postflop solver reasoning traces, 200bb, 50/100 blinds | CC-BY-4.0; quality unaudited | Candidate supplementary SFT data after a format and claim-verification audit in Stage 1; not a label source until checked against our own oracle |
| Unsloth + TRL | bf16 LoRA SFT and GRPO on consumer GPUs. Unsloth's Qwen3.5 page: QLoRA 4-bit "not recommended" for Qwen3.5; bf16 LoRA about 10 / 22 / 56 GB for 4B / 9B / 27B; Transformers v5 required | Apache-2.0 | Training stack (versions pinned in Stage 0a) |
| verl / SkyRL | Multi-turn async rollouts for agentic RL | Apache-2.0 | Not in the default plan; only if a concrete reward needs trajectory credit, and TRL's environment_factory is tried first |

## 3. Hardware on hand and what it allows

| Resource | Spec | Implication |
|---|---|---|
| GPU | RTX 5070 Ti, 16 GB VRAM | Local SFT, GRPO and play use Qwen3.5-4B in bf16 LoRA (~10 GB per Unsloth). Qwen3.5-9B bf16 LoRA needs ~22 GB and does not fit 16 GB; 4-bit QLoRA on Qwen3.5 fits but Unsloth recommends against it, so 9B SFT runs on Colab A100 in bf16 and plays locally as a merged 4-bit model. 27B bf16 LoRA needs ~56 GB (Colab A100-80GB experiment only). Pin Transformers v5 and the Unsloth/TRL/vLLM versions; run a Blackwell smoke test in Stage 0a. **Solver use (measured 2026-10-16)**: GTOpen's CUDA engine solves a 200bb single-raised-pot flop in 9–29 s to 0.5% of pot with a trimmed menu (one or two raises per street, one or two sizes per street), 11x faster than the same tree on 16 CPU threads; VRAM caps trees at about 1.5M nodes (f32 arenas need roughly 2x their size), so the full v1 menu does not fit. See docs/spike/RESULTS.md section 3. |
| CPU | Ryzen 7 7800X3D, 16 threads | Measured 2026-10-16 (`docs/spike/RESULTS.md`, menu v1, 16-bit storage, 16 threads): turn solves 0.1–0.7 s and river solves about 0.1 s wall at both 200bb and 100bb, so live turn/river re-solving is real-time. Flop solves to 0.5% of pot: 200bb single-raised pot monotone 264 s, two-tone 416 s, rainbow trees (21 GB) not converged after 480 s; with raises limited to all-in, 46–233 s. Live flop solving at 200bb is therefore not real-time; the flop policy (precompute, 1% target, or 100bb first) is chosen from the follow-up table in the same file. A full-tree solve still labels every hand at every node, so label generation is an overnight batch job. |
| RAM | 47 GB | Measured: v1 flop trees at 200bb single-raised pots need 6–22 GB in 16-bit mode (median 17 GB over 20 flops; monotone smallest, rainbow largest; peak RSS matches the estimate within 0.1 GB). 32-bit mode needs 12–44 GB and is not used. The original four-size menu needs 93–185 GB per flop and is dropped. 3-bet-pot flop trees 2.2 GB; 100bb single-raised 13 GB; turn/river trees under 0.05 GB. |
| Disk | 764 GB free on E: | Fine. WSL2 is not installed; the solver (Rust/MSVC), PokerKit and CUDA PyTorch all run natively on Windows (verified 2026-10-16), so WSL2 is needed only when Unsloth or vLLM enter the picture (Stage 1). |
| Cloud (optional) | RunPod / Lambda H100 80 GB at roughly $2–3/h | Only if Stage 3 cycles or a 9B GRPO run need it (decision 5 in section 10). GRPO on 27B is out of scope. |
| Google AI Pro → Colab (added 2026-10-11) | Reported ~200 Colab compute units/month (secondary sources; verify in Colab usage panel). Burn ≈ L4 1.7, A100-40GB 5.4, A100-80GB 7.5, RTX PRO 6000 96GB 8.7 CU/h → roughly 25 h of A100-80GB or ~115 h of L4 per month. Units expire after 90 days. Background execution is Ultra-only, so Pro sessions need frequent checkpoints. | First choice for GPU-heavy runs: the 9B bf16 LoRA pilot and SFT, any 27B probe, and GRPO bursts. Solver data generation stays on the local CPU. Stage 0a runs a one-hour Colab smoke test that records tokens/s for 4B and 9B LoRA before any dataset size or epoch count is committed. Every Colab job checkpoints to Drive every 15–20 minutes and is resumable from a manifest. The 200 CU figure is reported by several secondary sources but not confirmed by Google; check the usage panel. |

### 3.1 Model ladder (checked 2026-10-11, revised 2026-10-16)

Qwen3 (14B/32B dense) is superseded. Current open Qwen dense sizes are 0.8B, 2B, 4B, 9B, 27B; there is nothing dense between 27B and the huge MoE models. VRAM figures are Unsloth's bf16 LoRA numbers for Qwen3.5; QLoRA 4-bit is not the default for any size because Unsloth recommends against it for Qwen3.5.

| Model | Train where | Local train VRAM (bf16 LoRA) | Play locally on 16 GB? | Use |
|---|---|---|---|---|
| **Qwen3.5-4B** | Local 5070 Ti | ~10 GB (Unsloth) | Yes, fast | **Default model**: local SFT, GRPO and play |
| Qwen3.5-9B | Colab A100, bf16 LoRA ~22 GB (does not fit 16 GB); 4-bit QLoRA would fit but is discouraged by Unsloth for Qwen3.5 | n/a | Yes, as a merged 4-bit model, ~1–3 s per decision (measure) | Second model; adopt only if the Stage 1 pilot (20k examples) shows the 4B is capacity-bound |
| Qwen3.8-27B (dense, newest, Aug 2026) | Colab A100-80GB, bf16 LoRA ~56 GB | n/a | CPU offload only (slow) | Optional offline probe on 20–50k examples; not on the critical path and not a label source (labels come from solvers) |

Budget check: measure, do not assume. At ~0.5–0.7k tokens per example, 100k 27B examples is roughly 14–25 A100-80GB hours (estimate, unmeasured), most of a month of units. GRPO on 27B needs rented H100 time and is out of scope.

## 4. System architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│  ORACLE LAYER (ground truth, CPU)                                        │
│  own preflop CFR+ (169 hand classes, numpy)  ──┐                         │
│  postflop-solver, full cards, no abstraction: ──┼─► Oracle API (pinned   │
│  flop / turn / river solves                   ──┘   subprocess JSON CLI):│
│  optional overnight flop precompute cache           strategy(spot) ->    │
│  archetype node-locks (Stage 4, deferred)           {action: freq, EV},  │
│                                                     ranges, equity,      │
│                                                     achieved exploitab.  │
└──────────────┬───────────────────────────────────────────────────────────┘
               │ node-level labels, rewards, verified facts
┌──────────────▼───────────────────────────────────────────────────────────┐
│  TRAINING LAYER (GPU)                                                    │
│  Stage 1 SFT (node labels, RNG draw, table-dropout)                      │
│  ─► Stage 3 DAgger loop (play, relabel, retrain, gate)                   │
│  ─► Stage 2 GRPO (optional, after plateau) ─► Stage 4 exploit (deferred) │
│  model registry: v0 … vN, each gated by eval; SolverBot is the yardstick │
└──────────────┬───────────────────────────────────────────────────────────┘
               │ LoRA adapters / merged weights
┌──────────────▼───────────────────────────────────────────────────────────┐
│  AGENT LAYER (inference)                                                 │
│  state encoder (PokerKit) ─► feature tools (equity, range tracker,       │
│  board texture, pot odds, SPR) ─► prompt builder ([SPEC] … [RNG],        │
│  [SOLVER]) ─► one of:                                                    │
│    Tier C SolverBot: solver action + explanation (built first)           │
│    Tier B: LLM action, solver check at X = max(0.3 bb, 2x tolerance)     │
│    Tier A: LLM alone (research track)                                    │
└──────────────┬───────────────────────────────────────────────────────────┘
               │
┌──────────────▼───────────────────────────────────────────────────────────┐
│  PLAY + EVAL LAYER                                                       │
│  Web UI (human vs bot, public_summary live, after-hand reasoning,        │
│  solver audit)   duplicate arena + eval/variance.py   scripted bots      │
│  Slumbot client (sanity)   GTO Wizard AIVAT   hand-history DB (SQLite)   │
└──────────────────────────────────────────────────────────────────────────┘
```

### 4.1 Game format

- HUNL, 200 bb stacks (20,000 chips at 50/100). Matches Slumbot and GTO Wizard so every benchmark number is comparable. Stacks reset each hand. Stack depth is a parameter: if the Stage 0a spike shows 200bb does not fit RAM/time, the first full pass runs at 100bb and 200bb is run as the benchmark configuration.
- Bet-size menu v1 (a stored parameter in every dataset row and shown in `[LEGAL]`): preflop open 2.5x / 3-bet / 4-bet / all-in; flop {33%, 75%}; turn {66%}; river {50%, 100%}; one raise size (2.5x) plus all-in. The menu may be randomised across solves so the model reads sizes from `[LEGAL]` instead of memorising them. The 50% and 75% sizes are in the menu because humans actually bet them, which Stage 4 exploit solves need.
- Off-tree human bets: on the turn and river, insert the actual size into the live tree and re-solve from the real pot and stacks with ranges carried over from the previous street's solution. On the flop, if a live flop solve is too slow, use pseudo-harmonic mapping for the lookup only, update ranges from the real pot, and log the mapping error. Limps, min-raises, sub-33% bets and overbets beyond the menu are listed explicitly in `docs/specs/action_translation.md` with a fallback for each.
- PokerKit rules are differential-tested against Slumbot's action strings (blind/button mapping, min-raise, all-in) and the PokerKit version is pinned.

### 4.2 Oracle layer (solvers)

1. **Preflop**: our own small numpy CFR+ over the coarse preflop tree with 169 lossless hand classes, using equity-realisation leaf values calibrated against ~50 sampled flop solves. **Update 2026-10-16**: GTOpen's Preflop Lab already provides this (169-class heads-up preflop solve with a continuation model, exported as weighted postflop ranges per flop node; `oracle/gtopen_preflop.py`, results in `oracle/preflop/hu200bb.json`). It is the v1 preflop source; the own CFR+ becomes a cross-check. Validate against published HU charts and, time-boxed to two days, against slumbot2019 preflop output (slumbot2019 stays an MIT cross-check, not a dependency). Output: range charts and mixed frequencies for every preflop node, cached as JSON.
2. **Postflop (flop, turn, river)**: postflop-solver with full cards and no abstraction, run as a pinned-commit subprocess with a stdin/stdout JSON CLI (no PyO3; the process boundary also keeps the AGPL code separate). **Flop engine candidate (2026-10-16)**: GTOpen's CUDA solver (`third_party/GTOpen`, Rust, same subprocess pattern, CLI + HTTP API) for flop solves, since the CPU engine needs 4–10 minutes per 200bb flop while the GPU needs 9–29 s with a trimmed menu; postflop-solver stays the turn/river engine (sub-second). GTOpen has no licence file yet, so it is an evaluation dependency until the author grants one. Flop-root ranges come from step 1 as 1,326-vectors of per-combo reach probability (suit isomorphism applied for the cache key and undone on the way out); later streets carry reach ranges forward from the previous street's solution. Results are cached by suit-isomorphic hash. There is no k-means flop blueprint and no abstracted CFR+ flop pass.
3. **Training labels**: solve a sampled set of ~3–5k (flop, preflop-line) combinations at ≤ 1% pot exploitability and extract labels from every node and every hand of each solved tree (on the order of 1,000+ labelled decisions per solve). Record the achieved exploitability on each label and down-weight noisy labels.
4. **Fallback**: if a live flop solve exceeds 30 s at 1% pot or peak RAM exceeds 30 GB, run an overnight precompute of the 1,755 strategically distinct flops for the two most common pot types and solve live from the turn. **Measured**: on the CPU every 200bb v1 flop solve exceeded 30 s (264 s to not converged in 480 s; 584 s at a 1% target), so the CPU path is precompute-only (about 5–10 minutes per flop, days for 1,755 flops). On the GPU the trimmed menus meet the 30 s budget live, and a 1,755-flop precompute is about 10 hours per pot type.
5. **Acceptance test for the range handoff**: on 20 reference lines, the range mass handed from the preflop solution to the flop root, and from street to street, is within 1% of the reference. This test is part of the Stage 0a spec freeze.
6. **Archetype node-locks (Stage 4, deferred)**: lock the opponent's strategy to a complete pre-defined archetype strategy with postflop-solver's `lock_current_strategy` and re-solve the hero side. This produces exploitative counter-strategies the solver itself would never play; see Stage 4 for the blend and safety rules.
7. **Oracle API** (`oracle/`): `solve(spot) -> SolverResult{actions: {name: (freq, ev)}, hero_range, villain_range, equity, achieved_exploitability, tree_menu_id, stack_depth, solver_commit, label_weight}` with a disk cache keyed by canonical spot hash (suit-isomorphic). `achieved_exploitability` is pot-relative; `label_weight` is derived from it and is used to weight training labels, not just recorded.

### 4.3 Spot representation (what the LLM reads)

A single text block, deterministic field order, so prompt caching and tokenization are stable. The first line is a version stamp; the version string is stored in every dataset row and every logged hand.

The example below is built to the builder's rules by hand (there is no code yet). Once the prompt builder exists, a unit test regenerates it from a PokerKit state; the chip arithmetic is exact now, while the `[FEATURES]`, `[RANGES]` and `[SOLVER]` numbers are illustrative until the tools produce them. Setup: equal 20,000 starting stacks, 50/100 blinds, hero on the button posts the small blind.

- Preflop: hero raises to 250 (2.5x), villain calls. Pot 500; stacks 19,750 each.
- Flop Ks 9h 4c: villain checks, hero bets 375 (75% of 500), villain calls. Pot 1,250; stacks 19,375 each.
- Turn Ts: villain checks. Effective stack 19,375; SPR 15.5; chips conserved: 19,375 + 19,375 + 1,250 = 40,000.

```
[SPEC] prompt_v1 menu=m1 depth=200
[GAME] HUNL 200bb, blinds 50/100. You are BTN/SB. Stacks: hero 19,375  villain 19,375 (effective 19,375). Pot 1,250.
[CARDS] Hero: Ah Qd. Board: Ks 9h 4c | Ts | (river pending)
[HISTORY] PF: hero raise to 250, villain call. FLOP: villain check, hero bet 375 (75%), villain call.
          TURN: villain check.
[FEATURES] hand class: ace-high, no pair, gutshot to the J (4 outs) ; equity vs villain est. range: 38% ;
           pot odds to call: n/a (facing a check) ; SPR 15.5 ; board: K-high, two-tone turn (spades),
           QJ made a straight, J8 and 87 are open-ended ; hero holds no spade
[RANGES] villain est. range (top): Kx 29%, 9x 13%, pocket pairs 55-QQ 17%, Tx 9%, draws 19%, air 13%
[OPPONENT] 212 hands: VPIP 71, PFR 18, fold-to-cbet 38%, fold-to-turn-barrel 61% (n=23), WTSD 24%
[LEGAL] check | bet 825 (66%) | all-in 19,375
[RNG] u=0.61
[SOLVER] check: freq 0.45, EV 5.0 bb | bet 825: freq 0.55, EV 5.1 bb | all-in: freq 0.00, EV 1.2 bb
```

- `[FEATURES]`, `[RANGES]` and `[OPPONENT]` are computed by deterministic tools, never by the LLM. This directly addresses the misread-cards and no-range-thinking failures found in the benchmark paper. The same code in `features/` produces these blocks in training and at inference.
- `[RNG] u` is a uniform draw in [0, 1) made by the engine for every decision. The action is the inverse-CDF of u over the stated action mix (section 4.4), so mixed strategies are reproduced without sampling at decode time.
- `[SOLVER]` (action: frequency, EV for the hero's actual hand) appears only in table-mode rows. In 25% of training rows it is hidden (table-dropout) and the model must estimate the mix itself; at play time Tier C and Tier B see it, Tier A never does.
- Builder invariants, enforced by unit tests: chip conservation on every street (stacks + pot = 40,000 at 200bb); all-in capped at the effective stack; every `[LEGAL]` amount legal under PokerKit; bet-size percentages computed from the pot before the bet; exactly one `[SPEC]` line whose version string matches the dataset row; the same code producing `[RANGES]`/`[FEATURES]` in training and at inference (latency budget: equity ≤ 200 ms, range update ≤ 100 ms).
- Why the tests exist: the v1 example was internally inconsistent (stacks and pot did not follow from the history, the all-in exceeded the effective stack, a two-spade board was called "one-tone", and the think block cited an "Ad blocker" while hero held Ah). Every one of those is now a failing test.

### 4.4 LLM output format

One format for every training example, using Qwen's native think block (no second, hand-written think tag). With the prompt above:

```
<think>
facts: hero Ah Qd; board Ks 9h 4c Ts; pot 1,250; effective stack 19,375; villain called preflop
and a 75% flop bet, then checked the turn; fold-to-turn-barrel 61% over 23 opportunities.
read: ace-high with a gutshot to the J, no pair, no spade so no flush-draw blocker ([FEATURES]);
villain's turn-checking range is mostly Kx, 9x and draws ([RANGES]); QJ already has a straight.
estimate: mix = check 45%, bet 825 55%   (table mode: taken from [SOLVER]; blind mode: model estimate)
draw: u=0.61; cumulative in [LEGAL] order: check [0.00, 0.45), bet 825 [0.45, 1.00) -> bet 825
</think>
{"action": "bet", "amount": 825,
 "public_summary": "Second barrel on the turn after two checks; a K-high two-tone board favours the preflop raiser."}
```

Rules:

1. The action is the inverse-CDF of u over the mix stated in the think block, with cumulative mass taken in `[LEGAL]` order, so the action always follows from the stated reasoning.
2. Label action = inverse-CDF(u, solver mix). 25% of rows hide the `[SOLVER]` table and u-mapping inputs (table-dropout) so the model must estimate the mix; numbers it writes in blind rows are labelled "estimate" and scored against the solver after the fact.
3. Think text may cite only prompt-visible facts (plus `[SOLVER]` when present); it never cites solver EVs or exploit deltas in blind rows. The v1 "+0.4 bb over check" style of claim is removed from Stage 1 examples.
4. `public_summary` is generated from public information only and is the only text shown live. The full think block is never shown live (section 6 has the disclosure policy).
5. Chat template: use the tokenizer's `apply_chat_template` with `enable_thinking` set explicitly; training, rollouts and serving use the identical template; a unit test round-trips every example and asserts exactly one think block.
6. Decode the think block at temperature ≤ 0.3 so the stated mix is stable; randomness comes from u (validated with the mixed-node KL and reliability metric in section 7). Never use greedy for the action when u is absent.
7. An unparseable or illegal output falls back to the draw-selected solver action and is logged as a training row.

### 4.5 Agent tiers (so there is always something that works)

| Tier | Decision source | Purpose |
|---|---|---|
| **C** (built first) | Live oracle solve; the draw-selected solver action is played and the LLM or templates explain it | No LLM training needed; the product for weeks ~4–10, the teacher, the yardstick every LLM version is matched against, and the fallback |
| **B** (shipping LLM agent) | LLM acts; the solver check replaces an action whose EV loss vs best exceeds X = max(0.3 bb, 2x the solver's achieved tolerance) with the draw-selected solver action. In-support actions are EV-tied, so there is no frequency-based veto and no veto on EV differences below solver noise. When the action is replaced, the think block is discarded and regenerated for the final action (or shown as "override: <reason>"), and the override rate is logged | Default for human play |
| **A** | LLM alone, no oracle at play time (blind rows) | Research track: can the LLM internalise solver play? Reported separately and never counted as evidence for B/C |

Each tier is a config flag, not a separate codebase. Promotion gate for B: the LLM-vs-SolverBot duplicate match must be at least even (non-inferiority, section 7).

## 5. Training plan

Stages are listed in execution order. Stage numbers are kept from v1 for cross-reference with the review, which is why Stage 3 precedes Stage 2 here.

### Stage 0a — De-risk spike and spec freeze (weeks 1–2)

Hard pass/fail items:

1. Wrap postflop-solver as a pinned-commit stdin/stdout JSON CLI; reproduce a known river, turn and flop solve; measure p50/p95 time and peak RAM per street at 100bb and 200bb for the v1 menu, with 16-bit compression on and off, on ≥ 20 representative boards, recording achieved exploitability. **Done 2026-10-16** (`oracle/pfs-cli`, `oracle/spike/run_spike.py`, `docs/spike/RESULTS.md`): README example reproduced; 20-flop memory table; timed solves on 5 boards per street and pot type. The 32-bit arm was measured build-only because rainbow 200bb flops exceed RAM in that mode.
2. Differential test of PokerKit heads-up behaviour (blind/button mapping, min-raise, all-in) against Slumbot's action strings; pin the PokerKit version. **Partly done**: conventions verified (`engine/smoke_pokerkit.py`: seat 0 = big blind, seat 1 = button/small blind acts first preflop, min-raise arithmetic correct, chip conservation over 3,000 random hands), PokerKit pinned at 0.7.7, Slumbot protocol verified live (`eval/slumbot_client.py`). The string-level differential still has to land as a repo test.
3. Decide between live flop solving (≤ 30 s, peak RAM ≤ 30 GB) and an overnight flop precompute; decide the stack depth for the first full pass. **Measured**: on the CPU no 200bb v1 flop solve met 30 s (264 s to not converged in 480 s; 584 s at a 1% target). On the GPU (GTOpen CUDA engine) a trimmed menu solves 200bb flops in 9–29 s, within budget, so 200bb stays the first-pass depth if the owner accepts the trimmed flop menu (one raise per street plus all-in; OOP flop 75%, IP flop 33/75%, turn 66%, river 50/100%) or the GPU precompute; otherwise CPU precompute with the fuller menu. Recorded in `docs/STATUS.md` as owner decision 11.
4. Colab one-hour tokens/s smoke test for 4B and 9B LoRA; Blackwell smoke test with pinned CUDA/torch/unsloth/vllm versions; **Blackwell smoke test done natively on Windows** (torch 2.14.1+cu130 sees the RTX 5070 Ti as sm_120, bf16 matmul about 102 TFLOPS warmed); Colab test and the Unsloth/vLLM check remain open; choose one serving stack for both eval and play; re-check whether vLLM now supports Qwen3.5 (a fast-inference PR was reportedly merged 2026-09-14 while the docs still said otherwise).
5. Spec freeze in `docs/specs/`: action translation (both directions and how bot-side state advances), spot schema and prompt template with version strings, hand-history schema (raw action, translated action, deal seed, model version, prompt version, seat; replay test through PokerKit), `features/` latency budget (equity ≤ 200 ms, range update ≤ 100 ms) with a stage owner, `models/registry.json` format, and the range-handoff acceptance test.

Exit criterion: the measured solve-time/RAM table is committed, the specs are frozen with contract tests, and the live-flop and stack-depth decisions are recorded.

### Stage 0b — SolverBot MVP, minimal UI and eval harness (weeks 2–8)

- PokerKit engine with the v1 bet menu, hand-history logger (SQLite + JSONL, schema from 0a), suit-isomorphic canonicalization.
- Own preflop CFR+ (section 4.2 item 1); range tracker; live-solve SolverBot (Tier C) with templated explanations.
- Slumbot client with a 10k-hand plumbing run that also measures the raw per-hand SD at 200bb.
- Minimal UI on the SolverBot (section 6) so a human plays from the first weeks.
- Apply for the GTO Wizard Benchmark key on day 1 (lead time unknown).
- Baselines logged: random, check/call, always-fold, the preflop-CFR+-plus-random-postflop bot, a frontier LLM zero-shot (Claude Opus 5.5 via API, a few hundred hands only), and scripted exploitable bots (calling station, maniac, nit, over-folder).
- Eval harness: duplicate arena; `eval/variance.py` with all-in EV correction and an AIVAT-style estimator, reporting raw and corrected SD for every run; the three held-out sets of Stage 1 are carved out here.

Exit criterion: a human can play full hands against the SolverBot end to end with logged hands and an after-hand explanation; the measured solve-time/RAM table is committed and the Stage 1 dataset size is derived from it.

### Stage 1 — Solver distillation via SFT (weeks ~6–12, overlapping the end of 0b)

- Data: start at ~40k solved node-groups' worth of labelled spots and scale toward 300k only if the learning curve is still rising. Sources: solver self-play plus scripted human-like bots and off-tree human-style sizes so bad-play and off-tree states appear in training. Store node-level labels (hero/villain ranges, per-combo action frequencies and EVs) with the achieved exploitability per label. Randomise the bet menu across solves.
- Reasoning text is programmatic by default (templates filled from tool and solver facts, faithful by construction). The teacher LLM writes only ~6–8k diverse rationales, after a 200-spot pilot measuring cost and verifier pass rate; it emits a JSON claims list plus prose, is told the label action, and may cite only prompt-visible facts in blind rows. Every claim (cards, ranks, suits, blockers, made-hand class, outs, range percentages, numbers, stated action == label action) is verified programmatically and unverifiable traces are rejected; an LLM-judge pass covers residual prose and a 300-trace human audit runs before scaling. The Hugging Face trace dataset in section 2 is audited the same way before any of it is used.
- All examples use the section 4.4 format with 25% table-dropout.
- Model: Qwen3.5-4B bf16 LoRA locally (Unsloth, Transformers v5), 4k context. Pilot on 20k examples: 4B bf16 LoRA vs 9B QLoRA vs 9B bf16 LoRA (Colab), chosen by held-out on-policy EV loss and blind-mode EV loss. The 9B is adopted only if this pilot shows the 4B is capacity-bound (section 3.1).
- Eval harness is built before SFT, on three held-out sets split by canonical board and line family (never by street alone): blueprint-distribution spots, on-policy spots, off-tree spots. Metrics: EV loss per street in bb and in bb/100 under on-policy play; an oracle-vs-oracle noise floor on 500 spots re-solved at higher accuracy; mixed-node KL and a reliability diagram at the play temperature.
- Exit criterion: the table-mode agent is at least even with the SolverBot in a duplicate match; blind-mode EV loss and mixed-node KL are reported per version as curves, with an initial threshold set from the pilot. For scale: a v1-style threshold of 0.05 bb per decision would be roughly 10–25 bb/100 of summed loss at 3–5 bot decisions per hand, the band of the best zero-shot LLMs, and the GTO Wizard stretch needs roughly 0.015–0.02 bb per decision. Neither number is a gate.

### Stage 3 — DAgger-style recursive self-improvement loop (starts ~week 8–12 on the Stage 1 model, then ongoing)

This is the "learns recursively" part, run as an automated pipeline. The oracle is the ceiling: every label comes from it, so this is expert iteration, and the gap to the ceiling is measured by re-solving a 500-spot sample at 2x accuracy.

1. **Play**: the current model (table and blind modes) vs itself, previous versions, scripted human-like bots, the SolverBot and optionally Slumbot. Held-out canonical spot hashes are blocklisted from mining and retraining.
2. **Label**: the solver labels every visited state; wrong, off-support or unfaithful outputs are replaced by solver-correct targets and datasets are aggregated. For mined hard spots (worst 2–5% by EV loss plus node-cluster mixing error) re-solve at 2x accuracy and keep a spot only if the loss persists and exceeds a pot-relative threshold, so abstraction error and off-tree artifacts are not chased. Mixing error is estimated per node cluster (≥ 50 spots sharing street, board class, history and hand class) by resampling the model k=16 times offline.
3. **Retrain**: LoRA refresh with 25–30% replay stratified by street and pot type; a fixed ≥ 5k-spot regression suite must not regress beyond a preset tolerance.
4. **Gate**: primary = paired held-out EV loss on the frozen, board-grouped set (bootstrap CI, preset margin); AND mixed-node KL not worse; AND duplicate match vs the incumbent with the variance-reduced estimator, tested for non-inferiority (95% lower bound of candidate-minus-incumbent > −1 bb/100) with a sequential test in blocks of 20k hands up to 200k; plus a cumulative score vs a frozen anchor set (SolverBot, v1, scripted bots) to catch drift. Strict superiority is required only for milestone versions.
5. **Stop** when the paired held-out EV-loss improvement is below its bootstrap noise for three cycles. Each cycle logs a leaderboard row in `models/registry.json`.

### Stage 2 — Optional GRPO against the solver (only after the Stage 3 loop plateaus)

- Run on hard or off-distribution spots only. Reward per sample = −max(0, EV_best − EV_of_stated_mix − tolerance), where EV_of_stated_mix is computed analytically from the model's stated mix and the solver's per-action EVs (no action-sampling variance) and tolerance is about the solver accuracy (~0.5% pot) so indifferent actions tie; plus a per-sample mixing term −KL(stated mix ‖ solver mix); plus r_format (parseable JSON, legal action); plus r_faithful = fraction of verified claims (claim-count floor, capped weight).
- There is no group-level r_mix: GRPO's mean-centring removes any reward added equally to every sample, and per-sample proxies such as log solver frequency are maximised by the argmax.
- Use `scale_rewards=False` (or a Dr. GRPO-style loss without std normalisation, so small solver errors are not inflated into large advantages) and a KL/entropy anchor to the SFT reference (beta > 0).
- Multi-turn RL, SPIRAL role-conditioning and verl/SkyRL are dropped unless a concrete reward needs trajectory credit; if so, try TRL's `environment_factory` first.
- Exit: no regression on the Stage 3 promotion gate, and mixed-node KL at play temperature within the threshold set in Stage 1. There is no exit criterion based on a Slumbot win rate.

### Stage 4 — Safe exploitation of humans (deferred until Stages 0b through 3 are done)

- Safe exploitation, not full nodelock. The opponent model is a Bayesian posterior over a small set of archetypes (calling station, over-folder, maniac, tight-passive), each a complete pre-defined strategy, with shrinkage toward the population after few hands. Node-lock per archetype with postflop-solver's `lock_current_strategy`, weighted by the posterior.
- Play = (1 − λ)·equilibrium + λ·exploit with λ ≤ 0.3 per node and λ = 0 below N = 100 observed opportunities for that node; revert to equilibrium when the opponent's statistics change sharply (an adaptive human).
- Before any exploit config is enabled, report its worst-case loss against the archetype set (must be ≤ X bb/100, X set when measured).
- Evaluate on scripted exploitable bots in duplicate (≥ 100k hands), using humans only for qualitative confirmation. The 50% and 75% sizes are in the v1 menu, so exploit solves use sizes humans actually bet.

## 6. Human play interface

- Local web app: FastAPI backend, lightweight React or HTMX front end. Table view, action buttons with a bet slider, hand history sidebar, running win-rate chart, a 13x13 range grid, and a reasoning panel. It is first wired to the SolverBot in Stage 0b and later to the LLM agent through the tier flag.
- Reasoning disclosure policy:
  1. Two fields: the full think block (never shown live) and `public_summary` (public information only; a regex/leak filter at data time rejects hole-card tokens and hand-class words). Live modes show only `public_summary`.
  2. `after-hand` (default) reveals the think block only for hands that reached showdown or where the bot's cards were shown; folded-hand reasoning and `[OPPONENT]` content appear only in `coach` mode (study, not a fair match).
  3. Duplicate mode: hold all reasoning and cards until the pair is complete. Human duplicate results are labelled indicative because the human remembers their own half; the cleaner comparison is bot-vs-bot replay of the human's deals.
  4. The UI adds per-number verification chips (green when a number matches the tool JSON, using the same parser as the data-time filter), a post-hand solver audit (solver mix and EV loss per bot decision), and the override marker from Tier B.
- Session scoring: bb/100 with raw and variance-reduced confidence intervals from `eval/variance.py`; optional separate-session duplicate mode (≥ 7 days apart) or bot-vs-bot replay for low-variance comparison.
- Inference: one serving stack (chosen in Stage 0a; vLLM under WSL2 or llama.cpp natively), the same quantised weights for eval and play. Latency targets come from measured tokens/s for 4B and 9B, with and without a 300-token think block (expect ~3–5 s per LLM decision), plus the Stage 0a solve-time table for the solver check. The v1 "< 1.5 s including tool computation" target is withdrawn.

## 7. Evaluation plan

| Metric | How | Target |
|---|---|---|
| EV loss vs oracle | bb/100 under on-policy play and bb/decision, by street; three held-out sets (blueprint, on-policy, off-tree); the worst set gates; oracle-vs-oracle noise floor reported alongside | Set from the Stage 1 pilot; a veto, not a headline target |
| Mixing fidelity | KL model vs solver on mixed nodes at the play temperature, plus a reliability diagram | Threshold from the pilot, used in the Stage 2/3 gates |
| Exploitability | LBR-style probe on sampled turn/river subgames (subsampled; full LBR on an LLM is costly) plus a battery of scripted exploiter bots in duplicate; Kuhn/Leduc in OpenSpiel remain pipeline sanity | Report worst-case bb/100; no hard gate until measured |
| Duplicate vs SolverBot | variance-reduced estimator, sequential test in 20k-hand blocks up to 200k | Candidate at least even (non-inferiority: 95% lower bound > −1 bb/100) |
| vs GTO Wizard AI | AIVAT; 5k hands for triage, ≥ 20k for any claim (the site reportedly caps 100k hands per user per month; confirm); Tier A and Tier B/C reported separately | No fixed target until the SolverBot's baseline is measured. Coupling: X vs Slumbot is about X − 19 (± 4) vs GTO Wizard |
| vs Slumbot | sanity check, 20–30k hands in the background; on-tree-sizes-only and unrestricted reported separately | Positive trend; not an exit gate |
| vs humans | players classified by an objective pre-test (500 hands vs the frozen SolverBot); AIVAT/all-in-EV-adjusted bb/100; posterior P(win rate > 0) per class; separate-session duplicate ≥ 7 days apart or bot-vs-bot replay | Clear win vs recreational expected; intermediate is the real test. Report CIs honestly |
| Explanation faithfulness | programmatic claim verification, judge pass for prose, 300-trace human audit | 100% action == label; 0 contradictions on verified claims (card, number, action) |

Power table (raw, per-hand SD ~11.4 bb inferred from SpinGPT's CI; measure it in Stage 0b, it may be higher at 200bb):

| Hands | 95% half-width, raw (bb/100) |
|---|---|
| 2k | ± 50 |
| 10k | ± 22 |
| 30k | ± 13 |
| 50k | ± 10 |
| 100k | ± 7 |
| 200k | ± 5 |

Detecting a true edge of 5 bb/100 with 80% power needs ~400k raw hands, or ~45k with a ~3x SD reduction from duplicate play and an AIVAT-style estimator. GTO Wizard AIVAT runs show SD ~3–4 bb/100 at 5k hands (95% half-width ~± 6–8), about ± 3–4 at 20k. These numbers are why Slumbot is a sanity check, why the human target is a posterior rather than a point estimate, and why the primary gate is paired held-out EV loss.

## 8. Repository layout (planned)

```
holdem-llm-bot/
  PLAN.md                     this file (v2)
  docs/                       research notes, decisions log, eval reports, PLAN-v1.md, PLAN-REVIEW.md
  docs/specs/                 action_translation.md, spot_schema_v1.md, prompt_template_v1.md,
                              hand_history_schema.md (frozen in Stage 0a, with contract tests)
  engine/                     PokerKit wrapper, bet menu, canonicalization, action translation
  oracle/                     subprocess client for the pinned postflop-solver JSON CLI, own preflop CFR+,
                              cache, archetype locks (Stage 4)
  features/                   equity, range tracker, board texture, opponent stats (single owner; the same
                              code runs in training and serving)
  data/                       spot generation, programmatic reasoning templates, teacher pipeline, claim
                              verifier, datasets (gitignored)
  train/                      SFT, DAgger loop, optional GRPO, promotion gate
  models/registry.json        version, base model, adapter hash, prompt version, eval numbers, status
  agent/                      prompt builder, LLM policy, tiers C/B/A, output parser, solver check
  eval/                       Slumbot client, GTO Wizard client, duplicate arena, variance.py (all-in EV
                              correction, AIVAT-style estimator), scripted bots, regression suite, reports
  ui/                         FastAPI + front end
  third_party/                postflop-solver at a pinned commit, built as a separate AGPL process;
                              slumbot2019 (MIT) for the time-boxed preflop cross-check only
  runs/                       seeds-and-versions ledger written per run (git hash, solver commit, library
                              versions, dataset hash, seeds)
  scripts/                    one-command pipelines
```

Language: Python 3.12 for everything except the solvers (Rust/C++ as built dependencies, each in its own process). Training runs under WSL2 Ubuntu because Unsloth, vLLM and the solver builds are smoother there than on native Windows. Keep the repo, venvs and datasets on the WSL ext4 filesystem (or a WSL distro imported onto E:), not under `/mnt/e`. The TexasSolver binary is never committed, bundled or placed in a container image.

## 9. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Pure LLM (Tier A) never beats the SolverBot or Slumbot | The SolverBot (Tier C) is built first and is the shipping fallback; Tier B ships the LLM with a solver check; Tier A is reported separately. |
| Oracle integration (solver CLI, range handoff, flop RAM/time) turns out harder than planned | Stage 0a spike with measured tables and hard pass/fail items; range-handoff acceptance test; fallback to the overnight flop precompute and live solving from the turn; stack depth as a parameter. |
| Solver compute too slow for the dataset | Dataset size is derived from measured solves/day; one solve yields 1,000+ node-level labels; cache aggressively with suit isomorphism; smaller trees for data generation, 2x accuracy only for mined re-solves; rent CPU if needed. |
| 16 GB VRAM too small for the chosen model | Train 4B locally in bf16 LoRA; run 9B bf16 on Colab; do not rely on 4-bit QLoRA for Qwen3.5 without the pilot; cap think length at ~300 tokens. |
| Evaluation noise hides or fakes progress | Power table in section 7; variance-reduced estimators (duplicate, all-in EV, AIVAT-style); paired held-out EV loss as the primary gate; Slumbot as a sanity check only; sequential non-inferiority tests. |
| Teacher-explanation cost | Programmatic reasoning by default; teacher only for ~6–8k rationales after a 200-spot pilot; measured cost and a user-approved cap before any spend. |
| Model collapses to argmax, becomes exploitable | RNG draw plus stated mix (inverse-CDF action), per-sample KL term, analytic EV reward with a dead-zone at solver tolerance, no std-normalised EV reward, KL gate at play temperature. |
| Explanations sound good but are false | Programmatic claim verification at data time, judge pass, 300-trace human audit before scaling, r_faithful at RL time, override rule and override-rate metric for Tier B. |
| Teacher terms | If you publish a dataset or weights trained on Claude-written text, check Anthropic's Commercial Terms (competing-model clause) and its 2026-03 support article first, or use an open-weight teacher or templates. |
| AGPL solvers | postflop-solver runs as a pinned-commit subprocess; if you publish or host a build, publish under AGPL-compatible terms; the TexasSolver binary is never bundled or hosted and its code is never merged in. |
| Online poker ToS and benchmark terms | The bot is for local, consenting human play and research benchmarks only. Never connect it to real-money sites. PokerSkill's CC BY-NC licence forbids commercial reuse; GTO Wizard benchmark hands are eval-only and must never enter training, mining or distillation sets (reviewers read the benchmark terms as forbidding this; confirm at benchmark.gtowizard.com/terms). |

## 10. Decisions needed from you

1. **Shipping agent**: do you accept that the bot you play against is the solver-checked LLM (Tier B/C), with the pure-LLM Tier A as a separately reported research track? This relaxes a strict reading of "the LLM itself plays strongly"; the alternative is a research-grade bot that likely loses to GTO Wizard-class play and may not beat intermediate humans.
2. **Model**: Qwen3.5-4B (bf16 LoRA, local) as the default with an optional 9B Colab pilot, or commit to 9B/27B up front? The review recommends 4B first.
3. **Stack depth**: is a first full pass at 100bb acceptable if 200bb fails the Stage 0a RAM/time spike, or 200bb only? Slumbot and GTO Wizard are 200bb, so benchmarks need 200bb eventually.
4. **Teacher budget and provider**: spend cap, Claude Opus 5.5 vs a cheaper model or templates for bulk text, and whether you will publish the dataset or weights (Anthropic's competing-model clause and the AGPL solver implications only bite if you publish or host).
5. **Cloud**: Colab only, or an H100 rental with a cap for later cycles?
6. **Scope of humans**: you and friends locally, or a shareable/hosted build (AGPL, teacher-terms and TexasSolver-binary implications)?
7. **Human testers**: how many players and hours are realistic? Power for human results is very low at hobby scale.
8. **Reasoning disclosure defaults**: should after-hand reveal cover folded-hand decisions and `[OPPONENT]` reads, and is coach mode a study-only feature?
9. **Stage 4**: is opponent exploitation in scope for this phase, or deferred until the SolverBot and the DAgger loop work?
10. **Slumbot**: a reported sanity result rather than an exit gate, with GTO Wizard AIVAT, duplicate play vs the SolverBot and an exploitability probe as the real gates? And the timeline appetite: roughly 8–10 weeks to a playable explaining SolverBot plus a longer, buffered research track, versus the original 16-week LLM-first schedule.
11. **Flop engine and menu (added 2026-10-16) — DECIDED 2026-10-16 by the owner: go with the GPU.** Flop engine = GTOpen CUDA solver; flop menu v1g = one raise per street plus all-in; OOP flop 75%, IP flop 33/75%, turn 66%, river 100% (890k nodes, ~10 GB VRAM, 10–11 s per flop through the GTOpen server; the two-size-river variant needs a VRAM-budget override and ran 11–86 s, so it is the fallback only); turn/river stay on postflop-solver (CPU). Licence request to the GTOpen author is drafted in `docs/gtopen-licence-request.md` for the owner to post. Original text of the decision: adopt GTOpen's GPU solver for flops (after asking its author for a licence; the repo has none) with the trimmed flop menu that fits 16 GB VRAM, or keep the fuller v1 menu and precompute flops on the CPU overnight (5–10 minutes per flop). The GPU path is the only one that allows live flop solving at 200bb.
12. **WSL2**: may it be installed? Not needed for the solvers, PokerKit or PyTorch (all verified natively), but Unsloth and vLLM want Linux.

## 11. Phase order for implementation (when planning is approved)

1. Stage 0a de-risk spike and spec freeze (weeks 1–2).
2. Stage 0b SolverBot MVP with a minimal UI and the eval harness (weeks 2–8); this is the first thing a human plays.
3. Stage 1 data and SFT on the 4B (weeks ~6–12), eval harness already built, with the 9B pilot.
4. Stage 3 DAgger loop starting ~week 8–12 on the Stage 1 model.
5. Stage 2 GRPO only if the loop plateaus.
6. Stage 4 exploit layer, UI polish, GTO Wizard 20k-hand runs.

Cut order if behind: Stage 4, GRPO multi-turn, 27B, final GTO Wizard run. The 24–28 week full-track estimate is illustrative and is re-set from the Stage 0a measurements.

## 12. Sources

- PokerBench — https://arxiv.org/abs/2501.08328
- GTO Wizard Benchmark — https://arxiv.org/abs/2603.23660 ; client https://github.com/gtowizard-ai/researcher-api-client ; terms https://benchmark.gtowizard.com/terms
- ToolPoker / RIRL (ICLR 2026) — https://arxiv.org/abs/2602.00528
- SpinGPT — https://arxiv.org/abs/2509.22387
- PokerSkill — https://arxiv.org/abs/2605.30094 ; https://github.com/lbn187/PokerSkill
- SPIRAL (ICLR 2026) — https://arxiv.org/abs/2506.24119
- VRPO self-play HUNL — https://arxiv.org/abs/2605.19235
- ISO-GRPO (6-max NLHE) — https://arxiv.org/abs/2602.08041
- PokerGPT — https://arxiv.org/abs/2401.06781
- ReBeL — https://ai.meta.com/blog/rebel-a-general-game-playing-ai-bot-that-excels-at-poker-and-more/
- Deep CFR / SD-CFR code — https://github.com/EricSteinberger/Deep-CFR ; https://github.com/EricSteinberger/PokerRL
- postflop-solver (Rust) — https://github.com/b-inary/postflop-solver ; wasm-postflop benchmark https://github.com/b-inary/wasm-postflop
- TexasSolver — https://github.com/bupticybee/TexasSolver
- slumbot2019 CFR code — https://github.com/ericgjackson/slumbot2019 ; bot at https://www.slumbot.com/ ; sample API https://slumbot.com/sample_api.py
- OpenSpiel — https://github.com/google-deepmind/open_spiel
- PokerKit — https://pokerkit.readthedocs.io ; paper https://arxiv.org/abs/2308.07327
- RLCard — https://arxiv.org/abs/1910.04376
- Unsloth RL guide — https://unsloth.ai/docs/get-started/reinforcement-learning-rl-guide/fp8-reinforcement-learning
- SkyRL-Agent — https://arxiv.org/abs/2511.16108 ; Agentic RL survey — https://arxiv.org/abs/2509.02547

Added in v2:

- Unsloth Qwen3.5 fine-tuning guide (QLoRA not recommended; bf16 LoRA VRAM figures) — https://unsloth.ai/docs/models/qwen3.5/fine-tune
- Qwen3.5-9B model card — https://huggingface.co/Qwen/Qwen3.5-9B
- Postflop solver reasoning traces dataset (468k rows, CC-BY-4.0, 200bb 50/100; quality unaudited) — https://huggingface.co/datasets/jevonmao/postflop-solver-reasoning-traces-1m
- AIVAT — https://arxiv.org/abs/1612.06915 ; AV-AIVAT — https://arxiv.org/abs/2608.06362
- Local Best Response — https://arxiv.org/abs/1612.07547
- Dr. GRPO — https://arxiv.org/abs/2503.20783
- TRL GRPO trainer — https://huggingface.co/docs/trl/main/en/grpo_trainer ; TRL environments — https://huggingface.co/docs/trl/en/openenv
- Nested subgame solving — https://arxiv.org/abs/1705.02955 ; Modicum — https://arxiv.org/abs/1805.08195
- Anthropic Commercial Terms — https://www.anthropic.com/legal/commercial-terms ; support article https://support.claude.com/en/articles/12326764

## 13. Changes from v1

- **Sequencing**: the live-solve SolverBot (Tier C) is built first (Stage 0a spike weeks 1–2, Stage 0b MVP with minimal UI and eval harness weeks 2–8) and is the first thing a human plays. Stage 1 SFT follows (weeks ~6–12), the Stage 3 DAgger loop starts ~week 8–12, Stage 2 GRPO is optional and only after a plateau, Stage 4 exploitation is deferred. A cut order and an illustrative 24–28 week full-track estimate replace the v1 16-week schedule.
- **Oracle**: the abstracted k-means flop blueprint and the PyO3 binding are gone. The oracle is our own preflop CFR+ over 169 classes plus postflop-solver with full cards for flop, turn and river, run as a pinned-commit subprocess JSON CLI, with a sampled 3–5k flop set labelled at every node, a 1,326-vector range-handoff spec and test, and an overnight flop precompute as fallback. slumbot2019 is a time-boxed cross-check only.
- **Game format**: v1 bet menu shrunk to flop {33, 75}, turn {66}, river {50, 100}, one raise size; stack depth is a parameter (100bb first if 200bb fails the spike); real human sizes are inserted into the live turn/river tree; action translation gets a spec.
- **Models and hardware**: Qwen3.5-4B bf16 LoRA is the local default; 9B trains on Colab in bf16 only after a 20k-example pilot; 27B is an optional probe; the MoE row is dropped; QLoRA is not the default for Qwen3.5. CPU solve times and spots/day are now "measure in Stage 0a" rather than assumed; the 1 s/decision claim is replaced by a measured 3–5 s expectation.
- **Prompt and output**: `[SPEC]`, `[RNG]` and `[SOLVER]` blocks added; one format using Qwen's native think block; the action is the inverse-CDF of the RNG draw over the stated mix; 25% table-dropout; `public_summary` for live display; explicit chat template and decode policy. The section 4.3 example was regenerated with consistent chips (equal 20,000 stacks, 2.5x open to 250, 75% flop bet, pot 1,250, effective stack 19,375).
- **Tiers**: redefined as C (built first), B (shipping, solver check at X = max(0.3 bb, 2x solver tolerance), override rule and rate) and A (research track, reported separately); promotion gate for B is non-inferiority vs the SolverBot.
- **Training signals**: node-level labels with achieved exploitability as label weight; programmatic reasoning by default with the teacher limited to ~6–8k verified rationales after a 200-spot pilot; r_mix deleted; analytic EV reward with a dead-zone, per-sample KL, no std normalisation, KL anchor; multi-turn RL, SPIRAL role-conditioning and verl/SkyRL dropped from the default plan.
- **Evaluation**: Slumbot demoted to a sanity check; GTO Wizard AIVAT, duplicate non-inferiority vs the SolverBot, paired held-out EV loss on three board-grouped sets and an exploitability probe are the gates; a power table replaces the v1 Slumbot and EV-loss gates; human results are posteriors per objectively classified class.
- **Research table**: SpinGPT, PokerBench and ToolPoker rows corrected; GTO Wizard-beats-Slumbot row added; Hugging Face trace dataset added to the tooling table.
- **UI**: disclosure policy (showdown-only reveal, coach mode, duplicate hold), verification chips, post-hand solver audit, range grid; latency target withdrawn pending measurement.
- **Repository and process**: `docs/specs/`, `eval/variance.py`, `models/registry.json`, a per-run seeds-and-versions ledger, WSL ext4 storage, TexasSolver never bundled.
- **Risks and decisions**: rows rewritten for the new architecture; new rows for oracle integration, evaluation noise and teacher terms; section 10 replaced with the review's ten decisions.
- **Sources**: Unsloth Qwen3.5 page, Hugging Face dataset and the review's method references added.
