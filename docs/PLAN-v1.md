# Heads-Up No-Limit Hold'em LLM Bot — Project Plan

Status: planning only (no code yet). Written 2026-10-10.
Project root: `E:\projects\holdem-llm-bot`

## 1. Goal

Build a heads-up no-limit Texas Hold'em (HUNL) bot whose decision-maker is a fine-tuned
open-weights LLM that:

1. Learns from poker solvers (game-theory-optimal strategies) rather than only from human hands.
2. Improves recursively: play → find its own mistakes against the solver → re-train → re-evaluate → repeat.
3. Explains its reasoning in plain language for each action.
4. Plays against humans through a local web UI and wins against recreational and intermediate players,
   with a measurable path toward strong players.

## 2. What the research says (and what it means for us)

| Finding | Source | Consequence for this project |
|---|---|---|
| Frontier LLMs played zero-shot lose 16–30 bb/100 to a GTO bot. Failure modes: misreading own cards, no range thinking, unbalanced frequencies. | GTO Wizard Benchmark, arXiv 2603.23660 | A raw LLM cannot win. The LLM must be fed structured state + computed features and trained on solver output. |
| Supervised fine-tuning on 11k GTO-labelled spots improves small models a lot but plateaus. | PokerBench, arXiv 2501.08328 | SFT is stage one, not the whole plan. Need RL with solver rewards afterward. |
| SFT on expert hands then RL against a CFR solver (270k solver hands) reached 78% solver-match and **+13.4 bb/100 vs Slumbot** over 30k hands. | SpinGPT, arXiv 2509.22387 | This is the proof that solver-driven RL works and the template for our Stage 2. |
| Giving the LLM a solver/equity/range tool in the loop fixes factual errors and yields faithful explanations; trained with SFT (55k traces filtered for solver consistency) then PPO with a reward = action match + format + tool use. Step-level reward from CFR regrets beats outcome-only reward. | ToolPoker / RIRL, arXiv 2602.00528 (ICLR 2026) | Reward design: dense EV-loss-vs-solver reward per decision, not only hand outcome. Explanations are generated conditioned on solver output and filtered for consistency. |
| Self-play RL on zero-sum games (incl. Kuhn poker) with role-conditioned advantage estimation stabilizes multi-turn LLM training. | SPIRAL, arXiv 2506.24119 (ICLR 2026) | Use for Stage 3 self-play; use role-conditioned advantages when training both seats. |
| A solver-free "skill library" prompt layer cut frontier-LLM losses by ~50% (to about −5.7 bb/100 vs GTO Wizard) and beat Slumbot. CC BY-NC license. | PokerSkill, arXiv 2605.30094, github.com/lbn187/PokerSkill | Good design reference for the context engine (retrieve only relevant strategy fragments). Can't copy code into anything commercial. |
| Non-LLM self-play (VRPO) reached +33 mbb/hand vs Slumbot after 63 h on 4×RTX 5090. | arXiv 2605.19235 | A classical blueprint is the cheap strong baseline; the LLM's job is to approximate and explain it, then exceed it by exploiting humans. |

Open-source solver and tooling landscape:

| Tool | What | License / status | Role here |
|---|---|---|---|
| postflop-solver (b-inary, Rust) | Fast Discounted-CFR postflop library; backend of wasm/desktop-postflop | AGPL-3.0, development suspended 2023 but functional | **Primary postflop oracle** (scriptable, library API, Python bindings via PyO3) |
| TexasSolver (bupticybee, C++) | Postflop solver with console mode and JSON strategy dump; GPU fork exists | AGPL-3.0; code integration needs commercial license, calling the release binary is allowed | Fallback / cross-check oracle |
| slumbot2019 (Eric Jackson, C++) | CFR+, MCCFR, card and betting abstractions, subgame resolving, best response | MIT | **Preflop + flop blueprint solver** and exploitability tooling |
| OpenSpiel `universal_poker` | HUNL/limit game definitions, CFR, exploitability | Apache-2.0 | Small-game sanity tests (Kuhn, Leduc, short-stack HUNL) and exploitability on abstractions |
| PokerKit (U of Toronto) | Pure-Python engine, hand evaluation, 99% test coverage | MIT | Game engine for the environment and UI |
| Slumbot (slumbot.com) | Public HUNL bot, 200bb, 50/100 blinds, HTTP API (`new_hand`, `act`) | Free | **Standing opponent benchmark** |
| GTO Wizard Benchmark API | Superhuman HUNL agent, 200bb, AIVAT scoring, public leaderboard | Key by application at benchmark.gtowizard.com; play-only | **Final strength benchmark** |
| Unsloth + TRL | QLoRA SFT and GRPO on consumer GPUs (Qwen3-8B GRPO fits ~16 GB; FP8 RL on RTX 50-series) | Apache-2.0 | Training stack |
| verl / SkyRL | Multi-turn async rollouts for agentic RL | Apache-2.0 | Stage 3 multi-turn RL if TRL is insufficient (cloud) |

## 3. Hardware on hand and what it allows

| Resource | Spec | Implication |
|---|---|---|
| GPU | RTX 5070 Ti, 16 GB VRAM | QLoRA SFT of Qwen3.5-9B: fine. GRPO on Qwen3.5-4B: comfortable. GRPO on 9B: possible with FP8/4-bit and short contexts. Inference for play: 9B at 4-bit via vLLM or llama.cpp, about 1 s per decision. A 27B does not fit for training and only plays with CPU offload (slow). |
| CPU | Ryzen 7 7800X3D, 16 threads | Postflop solves at ~1–3 s per turn/river subgame with a small bet tree; flop solves 20–60 s. Enough for data generation at ~50k–200k solved spots/day. |
| RAM | 47 GB | Fine for solver trees and dataset generation. |
| Disk | 764 GB free on E: | Fine. |
| Cloud (optional) | RunPod / Lambda H100 80 GB at roughly $2–3/h | For Stage 3 multi-turn RL on 9B+ or any 27B experiments. Budget later. |
| Google AI Pro → Colab (added 2026-10-11) | Reported ~200 Colab compute units/month (secondary sources; verify in Colab usage panel). Burn ≈ L4 1.7, A100-40GB 5.4, A100-80GB 7.5, RTX PRO 6000 96GB 8.7 CU/h → roughly 25 h of A100-80GB or ~115 h of L4 per month. Units expire after 90 days. Background execution is Ultra-only, so Pro sessions need frequent checkpoints. | First choice for GPU-heavy runs: Stage 1 SFT of 9B/27B and Stage 2 GRPO bursts. Solver data generation stays on the local CPU. |

### 3.1 Model ladder (checked 2026-10-11)

Qwen3 (14B/32B dense) is superseded. Current open Qwen dense sizes are 0.8B, 2B, 4B, 9B, 27B; there is nothing dense between 27B and the huge MoE models.

| Model | Train where | QLoRA VRAM (approx.) | Play locally on 16 GB? | Use |
|---|---|---|---|---|
| Qwen3.5-4B | Local 5070 Ti | ~6 GB | Yes, fast | Pipeline debugging, fast GRPO iteration |
| **Qwen3.5-9B** | Local 5070 Ti | ~10–12 GB | Yes, ~1 s/decision | **Main model** |
| Qwen3.6-35B-A3B (MoE) | Colab A100-80GB | ~24 GB+ (all experts loaded) | Yes with expert offload to RAM; only 3B active so it stays quick | Option if 27B dense plays too slowly |
| **Qwen3.8-27B** (dense, newest) | Colab A100-80GB or RTX PRO 6000 | ~24 GB floor, ~48 GB comfortable | Only with CPU offload, roughly 30–60 s per decision with reasoning | **Next step up**; teacher for distilling back into 9B |

Budget check: ~200 Colab CU/month ≈ 25 h of A100-80GB. That covers one 27B SFT pass on ~50–100k examples per month, but not serious 27B GRPO; GRPO on 27B would need rented H100 time.

## 4. System architecture

```
┌──────────────────────────────────────────────────────────────────────────┐
│  ORACLE LAYER (ground truth, CPU)                                        │
│  preflop blueprint (CFR+, slumbot2019)  ──┐                              │
│  flop blueprint (abstracted CFR+)      ──┼─► Oracle API:                 │
│  turn/river real-time solve             ──┘   strategy(spot) -> {action: │
│  (postflop-solver, DCFR)                       freq, EV}, ranges, equity │
│  nodelocked exploit solves (vs modelled human)                           │
└──────────────┬───────────────────────────────────────────────────────────┘
               │ labels, rewards, explanations' facts
┌──────────────▼───────────────────────────────────────────────────────────┐
│  TRAINING LAYER (GPU)                                                    │
│  Stage 1 SFT distillation ─► Stage 2 GRPO w/ solver EV reward            │
│  ─► Stage 3 self-play + mistake-mining loop ─► Stage 4 exploit tuning    │
│  model registry: v0 … vN, each gated by eval                             │
└──────────────┬───────────────────────────────────────────────────────────┘
               │ LoRA adapters / merged weights
┌──────────────▼───────────────────────────────────────────────────────────┐
│  AGENT LAYER (inference)                                                 │
│  state encoder (PokerKit) ─► feature tools (equity, range tracker,       │
│  board texture, pot odds, SPR) ─► LLM policy ─► action + reasoning       │
│  optional guardrail: project action onto solver-legal sizing; Tier C     │
│  can also consult the oracle live                                        │
└──────────────┬───────────────────────────────────────────────────────────┘
               │
┌──────────────▼───────────────────────────────────────────────────────────┐
│  PLAY + EVAL LAYER                                                       │
│  Web UI (human vs bot, reasoning panel)   Slumbot client   GTO Wizard    │
│  self-play arena   duplicate/AIVAT scoring   hand history DB (SQLite)    │
└──────────────────────────────────────────────────────────────────────────┘
```

### 4.1 Game format

- HUNL, 200 bb stacks (20,000 chips at 50/100). Matches Slumbot and GTO Wizard so every benchmark number is comparable. Stacks reset each hand.
- Bot bet-size menu (training and play): preflop raise 2.5x / 3x / all-in; postflop 33% / 66% / 100% / 150% pot + all-in; raises 2.5x / all-in. The solver trees use the same menu so the LLM's vocabulary matches its labels. Human bets of any size are mapped to the nearest tree node (standard "action translation", pseudo-harmonic mapping).

### 4.2 Oracle layer (solvers)

1. **Preflop blueprint**: solve HU 200bb preflop with slumbot2019 CFR+ over the bet menu above. Output: range charts and mixed frequencies for every preflop node. Cached as JSON.
2. **Flop blueprint**: abstracted CFR+ (card buckets via k-means on equity distributions, slumbot2019) over all 1,755 strategically distinct flops × preflop lines. Run once, several CPU-days; cache.
3. **Turn/river real-time solve**: postflop-solver (Rust) called through a thin Python binding. Input: ranges from blueprint (or from the opponent model), board, pot, stacks, bet menu. Output: per-hand action frequencies and EVs at every node. Target < 3 s per solve with an accuracy target of ~0.5% of pot.
4. **Nodelocked exploit solves**: lock the opponent's strategy at a node to a modelled human tendency (e.g. over-folds to turn barrels, under-3-bets) and re-solve the hero side. This produces maximally exploitative counter-strategies that the solver itself would never play. These become extra training targets in Stage 4.
5. **Oracle API** (`oracle.py`): `solve(spot) -> SolverResult{actions: {name: (freq, ev)}, hero_range, villain_range, equity, exploitability_estimate}` with disk cache keyed by canonical spot hash (suit-isomorphic).

### 4.3 Spot representation (what the LLM reads)

A single text block, deterministic field order, so prompt caching and tokenization are stable:

```
[GAME] HUNL 200bb, blinds 50/100. You are BTN/SB. Stacks: hero 17,350  villain 15,900. Pot 5,300.
[CARDS] Hero: Ah Qd. Board: Ks 9h 4c | Ts | (river pending)
[HISTORY] PF: hero raise 250, villain call. FLOP: villain check, hero bet 330 (66%), villain call.
          TURN: villain check.
[FEATURES] hand class: ace-high + gutshot (J) ; equity vs villain range: 41% ;
           pot odds to call n/a ; SPR 3.0 ; board: K-high, one-tone turn, straight draws live
[RANGES] villain est. range (top): Kx (31%), 9x (14%), pairs 55-QQ (18%), draws (22%), air (15%)
[OPPONENT] 212 hands: VPIP 71, fold-to-cbet 38%, fold-to-turn-barrel 61%, WTSD 24%
[LEGAL] check | bet 1,750 (33%) | bet 3,500 (66%) | bet 5,300 (100%) | bet 7,950 (150%) | all-in 17,350
```

The `[FEATURES]`, `[RANGES]`, and `[OPPONENT]` blocks are computed by deterministic tools, never by the LLM. This directly addresses the misread-cards and no-range-thinking failures found in the benchmark paper.

### 4.4 LLM output format

```
<think>
Villain checked twice on a K-high board after calling preflop and flop; range is capped and
roughly 60% folds to a second barrel per their stats. I hold no showdown value but a gutshot
and the Ad blocker. Solver-style play here mixes bet-66% (~55%) and check (~45%); against a
61% fold-to-barrel opponent the bet gains ~+0.4 bb over check.
</think>
{"action": "bet", "amount": 3500, "confidence": 0.7,
 "summary": "Second barrel as a semi-bluff with the gutshot; villain's capped range folds too often."}
```

- The `<think>` block is the detailed reasoning (trained to be faithful to solver facts).
- The JSON is parsed strictly; an unparseable or illegal action falls back to the solver's top action and is logged as a training example.
- `summary` is the one-liner shown in the UI; the full think block is shown after the hand (showing it live would leak the hand to the human opponent).

### 4.5 Agent tiers (so there is always something that works)

| Tier | Decision source | Purpose |
|---|---|---|
| A | LLM alone, with feature tools | The research goal: can the LLM internalize solver play? |
| B | LLM + action projection (illegal/absurd sizes mapped to tree; solver veto if chosen action loses > X bb vs best) | The default for human play while Tier A matures |
| C | Live oracle solve + LLM explains and may deviate only toward nodelocked exploit lines | Strongest playing mode; LLM acts as exploit adjuster and explainer |

Each tier is a config flag, not a separate codebase.

## 5. Training plan

### Stage 0 — Infrastructure and baselines (weeks 1–3)

- Repo skeleton, PokerKit-based HUNL environment with the fixed bet menu, hand-history logger (SQLite + JSONL), suit-isomorphic spot canonicalization.
- Build and bind postflop-solver (Rust → Python via PyO3/maturin); build slumbot2019; verify both against each other on a few flops.
- Slumbot API client; play 10k hands with a trivial agent to confirm plumbing and variance numbers.
- Apply for a GTO Wizard Benchmark key (lead time unknown).
- Baselines logged: random, check/call, always-fold, a frontier LLM zero-shot (Claude Opus 5.5 via API, a few hundred hands only), and the preflop-blueprint-plus-random-postflop bot.
- Exit criterion: oracle returns a strategy for any HUNL spot in < 3 s (turn/river) or from cache (preflop/flop).

### Stage 1 — Solver distillation via SFT (weeks 3–6)

- Generate 300k–500k spots: sample from blueprint self-play so the distribution matches real lines, plus oversample river and turn decisions and 3-bet/4-bet pots.
- Label each spot with the full solver action distribution and EVs (not just the argmax). Store frequencies so the model can learn mixing.
- Explanation generation: a teacher LLM (Claude Opus 5.5 via the Anthropic API, adaptive thinking) writes the `<think>` block **conditioned on the solver facts** (frequencies, EVs, ranges, equity). Automated filter: reject traces whose stated action, equity, or pot odds contradict the tool output (ToolPoker's consistency filter). Budget roughly 60k–100k explained spots; the remaining spots get action-only labels. Estimate cost before running (count tokens on a 1k sample).
- Mixed-strategy targets: when the solver mixes, sample the training action from the solver frequencies so the fine-tuned model reproduces the mix instead of collapsing to the argmax (PokerBench and the benchmark paper both flag collapse as the exploitable failure).
- Model: Qwen3.5-9B (instruct) with QLoRA, Unsloth, 4k context. Fallback: Qwen3.5-4B. Step-up: Qwen3.8-27B dense (newest open Qwen, Aug 2026) trained on Colab A100-80GB / RTX PRO 6000, then optionally distilled back into 9B for fast local play. See the model ladder in section 3.1.
- Eval: solver-match accuracy and mean EV loss (bb/decision) on a held-out 20k-spot set split by street; a PokerBench-style accuracy number for external comparability.
- Exit criterion: mean EV loss ≤ 0.10 bb/decision on held-out spots; ≥ 70% top-action match.

### Stage 2 — RL against the solver (weeks 6–10)

- Single-decision GRPO (TRL + Unsloth) on fresh spots. Reward per sample:
  - `r_ev = -(EV_best − EV_chosen)` in bb, clipped (dense, from solver; the RIRL idea)
  - `r_mix` = small bonus when the empirical action distribution over the group matches solver frequencies (keeps mixing)
  - `r_format` = parseable JSON, legal action
  - `r_faithful` = explanation does not contradict tool facts (regex and numeric checks; later a small judge model)
- Then short multi-turn episodes (a whole street or hand) with turn-level credit from the solver's EV at each decision.
- Exit criterion: mean EV loss ≤ 0.05 bb/decision; positive win rate vs Slumbot over ≥ 50k hands (target ≥ +5 bb/100; SpinGPT reached +13 with a similar recipe).

### Stage 3 — Recursive self-improvement loop (weeks 10–16, then ongoing)

This is the "learns recursively" part, run as an automated pipeline:

1. **Play**: current model vs itself (both seats), vs the previous two versions, vs Slumbot, and vs the blueprint. Tens of thousands of hands per cycle.
2. **Mine mistakes**: for every decision, compute EV loss vs the oracle. Collect the worst 2–5% and any spot where the model's mixing frequency is off by > 20 points.
3. **Re-solve and relabel**: solve those spots fully (deeper trees, higher accuracy) and regenerate explanations.
4. **Retrain**: short SFT refresh on the new hard set, then GRPO; also replay a fixed 10% of old data to prevent forgetting.
5. **Gate**: promote the new version only if it beats the previous one in a 20k-hand duplicate match and holds or improves the held-out EV-loss metric. Otherwise discard and change the curriculum.
6. Repeat. Each cycle logs a leaderboard row; the loop stops when gains fall under noise for three cycles.

Self-play for both seats uses role-conditioned advantage estimation (SPIRAL) if we train on self-play outcomes at all; the primary signal stays the solver EV reward because outcome rewards are far noisier in poker.

### Stage 4 — Exploiting humans (weeks 16+)

- Opponent modeling from the hand-history DB: per-opponent stats (VPIP, PFR, fold-to-cbet, fold-to-barrel, WTSD, bet-size tells) with Bayesian shrinkage toward the population after few hands.
- Nodelocked oracle solves against the modelled tendencies produce exploitative targets; train the model to shift toward them when the `[OPPONENT]` block justifies it, and to stay GTO when the sample is small. This is where the bot can beat humans by more than a GTO bot would.
- Safety against being exploited back: cap deviation magnitude; revert to GTO if the opponent's stats change sharply (an adaptive human).

## 6. Human play interface

- Local web app: FastAPI backend, lightweight React or HTMX front end. Table view, action buttons with a bet slider, hand history sidebar, running win-rate chart, and a reasoning panel.
- Reasoning display modes: `after-hand` (default: the bot's full think block for each of its actions is revealed when the hand ends), `live-summary` (one-liner during the hand, which deliberately does not reveal hole-card reasoning), `coach` (everything live; useful for study, not for a fair match).
- Session scoring: bb/100 with confidence interval; optional duplicate mode where the human replays the same deals from the other seat against the bot for low-variance comparison.
- Inference: vLLM (Linux/WSL2) or llama.cpp (native Windows) serving the merged 4-bit model; target < 1.5 s per decision including tool computation.

## 7. Evaluation plan

| Metric | How | Target by end of Stage 3 |
|---|---|---|
| EV loss vs oracle | per decision, held-out spots by street | ≤ 0.05 bb/decision |
| Mixing fidelity | KL between model and solver frequencies on mixed nodes | low and trending down |
| vs Slumbot | ≥ 100k hands, bb/100 with CI | ≥ +5 bb/100 (SpinGPT: +13.4) |
| vs GTO Wizard AI | 5k+ hands, AIVAT bb/100 | better than best zero-shot LLM (−16); stretch: ≥ −5 |
| vs humans | duplicate sessions, ≥ 2k hands per opponent class | positive vs recreational and intermediate; report CI honestly |
| Explanation faithfulness | automated consistency checks + spot-check by a human reviewer | ≥ 95% of explanations consistent with tool facts |
| Exploitability (small games) | OpenSpiel Kuhn/Leduc/short-stack HUNL abstraction | sanity only; confirms the pipeline before scaling |

## 8. Repository layout (planned)

```
holdem-llm-bot/
  PLAN.md                     this file
  docs/                       research notes, decisions log, eval reports
  engine/                     PokerKit wrapper, bet menu, canonicalization, action translation
  oracle/                     preflop/flop blueprint, postflop-solver bindings, nodelock, cache
  features/                   equity, range tracker, board texture, opponent stats
  data/                       spot generation, teacher explanation pipeline, filters, datasets (gitignored)
  train/                      SFT, GRPO, self-improvement loop, model registry
  agent/                      prompt builder, LLM policy, tiers A/B/C, output parser
  eval/                       Slumbot client, GTO Wizard client, duplicate arena, AIVAT, reports
  ui/                         FastAPI + front end
  third_party/                postflop-solver, slumbot2019 (as submodules; AGPL/MIT kept separate)
  scripts/                    one-command pipelines
```

Language: Python 3.12 for everything except the solvers (Rust/C++ as built dependencies). Training runs under WSL2 Ubuntu because Unsloth, vLLM, and PyO3 builds are smoother there than on native Windows.

## 9. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Pure LLM (Tier A) never beats Slumbot | Tiers B/C guarantee a strong playable bot; Tier A remains the research track with honest reporting. |
| Solver compute too slow for 500k labelled spots | Cache aggressively, use suit isomorphism, smaller trees for data generation, bigger trees only for mistake re-solves; rent CPU if needed. |
| 16 GB VRAM too small for 9B GRPO with long reasoning | Train 4B first; cap think length at ~300 tokens; use FP8/4-bit; rent an H100 for the heavy cycles. |
| Teacher-explanation cost | Explain only 60k–100k spots; action-only labels for the rest; measure cost on a sample first. |
| Model collapses to argmax, becomes exploitable | Sample training actions from solver frequencies; mixing reward; KL metric in the gate. |
| Explanations sound good but are false | Consistency filter at data time, faithfulness reward at RL time, periodic human audit. |
| AGPL solvers | Keep them as separate processes/submodules; the project itself is for personal use and will be open-sourced under AGPL-compatible terms if published. TexasSolver code must not be merged in. |
| Online poker ToS | The bot is for local, consenting human play and research benchmarks only. Never connect it to real-money sites. PokerSkill's license and GTO Wizard's terms both forbid it as well. |

## 10. Decisions needed from you

1. **Model family**: Qwen3.5-9B (recommended start) vs 4B (faster iteration) vs Qwen3.8-27B on Colab/rented GPUs.
2. **Teacher budget**: approve a spend cap for generating explanations with Claude Opus 5.5 via the API (I will measure cost on a 1k-spot sample before committing).
3. **Cloud GPU**: OK to rent an H100 for Stage 3 cycles, with a budget cap?
4. **UI preference**: minimal HTMX page vs a nicer React table.
5. **Scope of humans**: just you and friends locally, or also a shareable build.

## 11. Phase order for implementation (when planning is approved)

1. Stage 0 infrastructure (engine, oracle bindings, Slumbot client, logging).
2. Stage 1 data + SFT, with the eval harness built at the same time.
3. Minimal UI early (end of Stage 1) so human testing starts with the v1 model.
4. Stage 2 GRPO.
5. Stage 3 loop automation.
6. Stage 4 exploit layer and UI polish.

## 12. Sources

- PokerBench — https://arxiv.org/abs/2501.08328
- GTO Wizard Benchmark — https://arxiv.org/abs/2603.23660 ; client https://github.com/gtowizard-ai/researcher-api-client
- ToolPoker / RIRL (ICLR 2026) — https://arxiv.org/abs/2602.00528
- SpinGPT — https://arxiv.org/abs/2509.22387
- PokerSkill — https://arxiv.org/abs/2605.30094 ; https://github.com/lbn187/PokerSkill
- SPIRAL (ICLR 2026) — https://arxiv.org/abs/2506.24119
- VRPO self-play HUNL — https://arxiv.org/abs/2605.19235
- ISO-GRPO (6-max NLHE) — https://arxiv.org/abs/2602.08041
- PokerGPT — https://arxiv.org/abs/2401.06781
- ReBeL — https://ai.meta.com/blog/rebel-a-general-game-playing-ai-bot-that-excels-at-poker-and-more/
- Deep CFR / SD-CFR code — https://github.com/EricSteinberger/Deep-CFR ; https://github.com/EricSteinberger/PokerRL
- postflop-solver (Rust) — https://github.com/b-inary/postflop-solver
- TexasSolver — https://github.com/bupticybee/TexasSolver
- slumbot2019 CFR code — https://github.com/ericgjackson/slumbot2019 ; bot at https://www.slumbot.com/
- OpenSpiel — https://github.com/google-deepmind/open_spiel
- PokerKit — https://pokerkit.readthedocs.io ; paper https://arxiv.org/abs/2308.07327
- RLCard — https://arxiv.org/abs/1910.04376
- Unsloth RL guide — https://unsloth.ai/docs/get-started/reinforcement-learning-rl-guide/fp8-reinforcement-learning
- SkyRL-Agent — https://arxiv.org/abs/2511.16108 ; Agentic RL survey — https://arxiv.org/abs/2509.02547
