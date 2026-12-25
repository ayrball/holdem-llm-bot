# Review of PLAN.md: Heads-Up No-Limit Hold'em LLM Bot

Date: 2026-10-11. Reviewed document: `E:\projects\holdem-llm-bot\PLAN.md` (written 2026-10-10).

## Verdict

The plan has the right core idea: an LLM fed deterministic features, solvers as teacher and label source, a dense solver-EV reward, and honest benchmarks. Its main weakness is sequencing and sizing, not concept. The only reliably strong mode (a live-solve bot) is built last, and the oracle layer it all depends on is under-specified: an abstracted flop blueprint, an unspecified bucket-to-combo range bridge, an unscoped solver binding, and timing and RAM figures nobody has measured. Several gates cannot be read as written: the Slumbot +5 bb/100 target sits inside the noise floor, the SpinGPT anchor is a misread, and 0.05 bb/decision is worth roughly 10-25 bb/100 of leak. The Stage 2 mixing reward cancels out under GRPO normalisation, and the explanation pipeline can teach the pure-LLM model to cite solver facts it cannot see.

Recommendation: keep the plan and the user's five requirements, but re-sequence. Build a no-LLM live-solve SolverBot (the plan's Tier C) first; it becomes teacher, yardstick, fallback and first human opponent. Then train the LLM on node-level solver labels with table-dropout and an RNG draw in the prompt, default to Qwen3.5-4B, and make GRPO optional. The judge's subjective estimate is about 0.8 probability of beating intermediate humans within about four to six months if these grafts are adopted, versus about 0.5 for the plan as written.

What I verified myself today: I read the full plan; I fetched the Unsloth Qwen3.5 fine-tuning page (QLoRA 4-bit "not recommended" for Qwen3.5; bf16 LoRA about 10 / 22 / 56 GB for 4B / 9B / 27B; Transformers v5 required; the page still says vLLM lacks Qwen3.5 support, which reviewers report is stale); and I fetched the PokerBench abstract (11,000 scenarios; gameplay vs GPT-4 revealed limits of simple SFT; training-set size not stated there). Other facts below come from reviewers and verifiers who checked primary sources, and are marked where unverified.

## Strengths

- Right premise: deterministic [FEATURES]/[RANGES]/[OPPONENT] blocks target the benchmark's documented LLM failure modes (misread cards, no range thinking).
- Solver output is the signal, and the reward is dense per-decision EV loss rather than noisy hand outcomes.
- The tier idea (A/B/C as config flags) already contains the fallback this review wants built first.
- Benchmarks are comparable and well chosen (Slumbot and GTO Wizard at 200bb; duplicate and AIVAT named; CIs requested); Stage 0 plays 10k Slumbot hands to measure variance.
- Existing risk control: a 1k-sample teacher cost measurement and user-approved spend cap before any spend, Stage 3 re-solves mined spots at higher accuracy, a 4B fallback, "Build and bind" scheduled for the solver.
- Mixed-strategy collapse is identified, and sampling the training action from solver frequencies is unbiased in expectation.
- Licence awareness (AGPL, CC BY-NC, no real-money sites) and a reasoning-display design that already worries about leaking the hand.

## Ranked issues

Severity reflects verifier corrections; several "critical" claims were downgraded.

### 1. Oracle layer is under-specified and is the true critical path
Severity: high. Sections: 4.1, 4.2, 5 Stage 0, 3 (CPU row).
- Why: every label, reward, gate and Tier B/C action comes from the oracle, and Stage 0 gives it 3 weeks. The slumbot2019 README has no 200bb heads-up recipe, no bucket count or memory figures, and several TODO sections. The plan never says how a k-means-bucketed flop blueprint becomes the 1,326-combo ranges postflop-solver needs, which also blocks the range tracker and [RANGES] block. A 4-size postflop menu with raises at 200bb is far larger than the benchmark trees, so "20-60 s flop" and "50k-200k spots/day" are unsourced and RAM is unknown. Off-tree human bets are mapped to the nearest node with no rule on which pot the solve uses.
- Corrections applied: the binding is scheduled work, not assumed; postflop-solver does expose node locking; slumbot2019 has MaxStreet modes (the gap is flop-only showdown leaves); the wasm-postflop 21-45 s figure is a WASM flop benchmark and native timings (12.6-27.9 s at 16 threads, slower CPU) are consistent with the plan's flop estimate; a usable abstracted blueprint can be far cheaper than the 2018 Slumbot's 250k core-hours. The defect is unscoped, unmeasured work and a missing range-handoff spec, not proven infeasibility.
- Fix: Stage 0a spike (subprocess CLI around a pinned postflop-solver commit, measured time and RAM on at least 20 boards, PokerKit-vs-Slumbot differential test); drop the abstracted flop blueprint from the critical path (own preflop CFR+ over 169 classes, flops solved directly on a sampled 3-5k set, every node and hand labelled, overnight 1,755-flop precompute as fallback); write the 1,326-vector range handoff as a spec with an acceptance test; shrink the v1 bet menu; make stack depth a parameter; insert the real human bet into the live turn/river tree.

### 2. No MVP: the strongest mode is built last, every stage is gated by research results
Severity: high. Sections: 4.5, 5, 11.
- Why: Tiers B/C are named as the safety net but unscheduled; Tier B's solver veto needs a live oracle anyway; first human play is tied to the v1 LLM; Stage 2 exits on a Slumbot win rate. If SFT or GRPO underperforms there is no playable, explaining bot at week 16. Once the Stage 0 oracle exists, a Tier-C bot needs no LLM training.
- Fix: MVP track (SolverBot, templated explanations, minimal UI, about weeks 8-10) plus a research track with go/no-go checkpoints and a published cut order; Slumbot becomes a reported result.

### 3. Targets and cited evidence are misread, and key gates cannot be resolved statistically
Severity: high. Sections: 2, 5 Stage 1-2, 7.
- SpinGPT is a 3-player Spin & Go model; +13.4 +/- 12.9 bb/100 over 30k hands came from the SFT-only model with a hand-coded all-in patch; the final model never played Slumbot.
- With a per-hand SD of about 11.4 bb (implied by that CI), the raw 95% half-width is about +/-10 bb/100 at 50k hands (Stage 2) and +/-7 at 100k (Section 7); a true +5 needs about 400k raw hands for 80% power. Stage 2 and Section 7 disagree on the hand count.
- GTO Wizard AI beats Slumbot by 19.4 +/- 4.1 bb/100, so +5 vs Slumbot implies about -14 vs GTO Wizard, not the -5 stretch (which implies about +14 vs Slumbot). Transitivity is imperfect.
- 0.05 bb/decision at 3-5 bot decisions per hand is about 10-25 bb/100 of summed loss (unmeasured), the band of the best zero-shot LLMs; the -5 stretch needs about 0.015-0.02. EV loss is also measured only on blueprint-distribution spots against an abstraction-limited oracle.
- Corrections: the two rows are a floor and a stretch, not strictly contradictory; blueprint bots do not clear -16 trivially (Slumbot is itself about -19.4); AIVAT/duplicate against the Slumbot API is unconfirmed.
- Fix: correct the evidence rows; add a power table and measure the corrected SD in Stage 0b; Slumbot as a 20-30k-hand sanity check; GTO Wizard AIVAT (5k triage, at least 20k for any claim), duplicate play vs the SolverBot and an exploitability probe as real gates; report EV loss in bb/100 over three held-out sets; report Tier A separately.

### 4. Local-training premise conflicts with Unsloth's Qwen3.5 guidance; think-block format collides with the chat template; latency unrealistic
Severity: high. Sections: 3, 3.1, 4.4, 5 Stage 1, 6, 9.
- Why: QLoRA is discouraged for all Qwen3.5 models, 9B bf16 LoRA needs about 22 GB (does not fit 16 GB), and the plan's Colab row and its 3.1 ladder contradict each other on where 9B trains. Qwen3.5 thinks by default and its template already opens a think block, so a hand-written `<think>`+JSON format risks doubled or missing tags unless prompt construction is pinned; the plan never mentions the template or enable_thinking. About 300 think tokens plus JSON is about 3-5 s at an assumed 80-150 tok/s (unmeasured), not 1 s.
- Corrections: severity high, not critical (4-bit 9B fits; 4B fallback exists); vLLM support is reportedly now merged for bf16/FP8 dense models (re-check; load_in_4bit and MoE not covered); the 27B "24 GB floor" vs 56 GB is a 4-bit vs bf16 comparison; 9B GRPO with FP8 is unverified, not contradicted.
- Fix: 4B bf16 LoRA as the local default; 9B bf16 on Colab only if a 20k-example pilot shows the 4B is capacity-bound; pin versions; one serving stack; native think block with enable_thinking set explicitly and a round-trip unit test; measured latency table.

### 5. Mixed-strategy mechanics: r_mix cancels, EV reward amplifies noise, decoding and veto threshold unspecified
Severity: high. Sections: 4.4, 4.5 Tier B, 5 Stage 1-2, 9.
- Why: a group-level r_mix added equally to every sample is removed by GRPO mean-centring; any per-sample proxy such as log solver frequency is maximised by the argmax. In-support actions at mixed nodes are EV-tied, so r_ev is about 0 for them, and default std normalisation inflates small solver errors into large advantages that push toward the nominal best action. Play-time temperature is never stated (greedy collapses the mix) and the Tier B veto X is blank.
- Corrections: sampled-label SFT is unbiased in expectation; an EV veto does not delete in-support actions unless X is below solver noise; a mixed-node KL metric already exists but is not in the Stage 2/3 gates; "action before reasoning" trades against faithfulness and is not a clean fix.
- Fix: RNG draw u in the prompt with the action as the inverse-CDF of the stated mix; delete r_mix; analytic EV reward with a dead-zone at solver tolerance, a per-sample KL term, scale_rewards=False, a KL/entropy anchor; KL gate at play temperature; X = max(0.3 bb, 2x solver tolerance), no frequency veto.

### 6. Explanation faithfulness is under-defined
Severity: high. Sections: 4.3, 4.4, 4.5, 5 Stage 1-2, 7, 9.
- Why: the teacher cites solver frequencies and EVs the Tier-A model cannot see; the teacher is never said to see the sampled label action; the Stage 1 filter checks only action, equity and pot odds, which any in-support action satisfies at a mixed node; the example's "+0.4 bb over check" is a per-branch exploit value Stage 1 cannot produce. Nothing verifies card, rank, suit, board or blocker claims, and the plan's own examples show the failure ("Ad blocker" with Hero holding Ah; Ks 9h 4c Ts called "one-tone"; stacks and pot inconsistent with the history). "Does not contradict" is vacuously satisfied by empty prose. Tier B/C overrides can leave a think block that justifies a different action. About 67-88% of SFT targets would be action-only while Section 4.4 requires a think block on every output.
- Corrections: severity high, since Tiers B/C protect strength and the damage is to the shown-reasoning goal; the offline metric can in principle catch fabricated numbers; ToolPoker's filter is action match plus LLM-judge scores, not a numeric regex.
- Fix: one format for all examples; mostly programmatic reasoning (faithful by construction); teacher only for 6-8k diverse rationales after a 200-spot pilot; JSON claims list verified programmatically; judge pass and 300-trace human audit; r_faithful as fraction of verified claims with a floor and capped weight; override rule; regenerate the 4.3 example from the engine with invariants.

### 7. Stage 3 loop: underpowered gate, artifact-chasing mining, unprotected held-out set, unstated ceiling
Severity: medium. Section: 5 Stage 3.
- Why: "beats the previous one in a 20k-hand duplicate match" has no significance level or margin, and 20k hands gives about 2-4 bb/100 standard error even with duplicate play and AIVAT, which cannot resolve a 1-3 bb/100 difference (an unmeasured assumption). The stop rule has no noise estimate. Mining the worst 2-5% over-selects large pots, all-ins and off-tree spots where abstraction error dominates; the held-out set is split only "by street" and not blocklisted from mining. The loop is DAgger-style imitation whose ceiling is oracle quality.
- Corrections: the gate is a conjunction with a precise EV-loss leg, so weak rather than random; per-spot mixing error can be measured by offline resampling.
- Fix: primary gate = paired held-out EV loss on a frozen, board-grouped set with CI and margin; match demoted to a non-inferiority regression check with a sequential test; persistence filter, node-cluster mixing estimate, 25-30% replay, 5k regression suite, blocklist, anchor-set drift check, and an explicit oracle-ceiling statement.

### 8. Human evaluation cannot support "defeats humans" at 2k hands, and human duplicate is contaminated
Severity: medium. Sections: 6, 7, 5 Stage 4.
- Why: raw 95% half-width is about +/-50 bb/100 at 2k hands; AIVAT (about 3x SD reduction) is applied in the plan only to the GTO Wizard row; skill classes are undefined; a human replaying the same deals remembers their own half. Stage 4 has no exploitation test.
- Corrections: a strong bot may win 50+ bb/100 against recreational players, so this bites mainly for intermediates; the suggested 8 players x 3k hands (about 400-800 player-hours) is impractical for a hobbyist.
- Fix: objective pre-test classification, AIVAT/all-in-EV adjustment, posterior P(win > 0) per class, bot-vs-bot replay or separate-session duplicate, and scripted exploitable bots for quantitative exploit claims.

### 9. Reasoning-display policy leaks
Severity: medium. Sections: 4.4, 6.
- Why: the example live summary names the gutshot; after-hand reveal of all actions exposes the bot's folding range and opponent read; reasoning shown after deal D can be reused in duplicate mode.
- Corrections: the summary leak bites in live-summary and coach modes only; a near-equilibrium strategy is not exploitable merely by being known, so the policy-leak risk is mainly Stage 4 deviations.
- Fix: a separate public_summary from public information, showdown-only reveal, duplicate-pair hold.

### 10. Stage 4 exploitation is undefined and the bet menu omits common human sizes
Severity: medium. Sections: 4.1, 4.2 item 4, 5 Stage 4.
- Why: node-locking needs a full per-combo strategy but is driven by a handful of aggregate stats; the sample-size example rests on perhaps 20-40 opportunities (+/-15-20 point CI); the deviation cap and revert rule are not algorithms; the menu lacks 50%, 75%, min-raise and small donk sizes.
- Corrections: the plan already mentions shrinkage; the 212-hand block is illustrative; restricted Nash response is not built into postflop-solver; the menu must be settled in Stage 0 while the exploit design can wait.
- Fix: archetype posterior with per-archetype locks and a capped blend (lambda at most 0.3, zero below N = 100), worst-case-loss report, scripted-bot evaluation.

### 11. Schedule has no buffer or cut list; cross-cutting contracts are unscheduled
Severity: medium. Sections: 4.1, 4.3, 5, 8, 11.
- Why: Stage 0 bundles two toolchains, WSL2 builds, a Slumbot client, a key application and five baselines into 3 weeks; Stages 2-3 get 10 weeks with no buffer; dataset size is not tied to measured solves/day; action translation, spot-template versioning, deal seeds in the hand history, a features/ owner (train/serve skew) and the registry format are unspecified.
- Corrections: the Slumbot client and baselines are already in Stage 0; labels are cached by canonical spot hash, so a template change means re-rendering and retraining, not re-solving; PokerKit throughput is not a bottleneck.
- Fix: Stage 0a spec freeze and contract tests, a buffered re-baseline (about 24-28 weeks for the full track, illustrative), a cut order, and dataset sizing from measured solves/day.

## Rival architectures compared

Probabilities are the judge's subjective estimates over a horizon of roughly four to six months; "beats Slumbot" means a positive point estimate.

| Design | P(beats intermediate humans) | P(positive vs Slumbot) | Requirement fit (/10) | Cost and time (/10) | Notes |
|---|---|---|---|---|---|
| PLAN as written | 0.50 | 0.20 | 7 | 3 | Best match to the wording, but strongest mode built last; oversized (300-500k spots, 60-100k Opus explanations, 27B, H100); gates mis-sized. |
| Rival 1: SolverCore + Narrator (live-solve bot, table-dropout LLM, DAgger loop) | 0.80 | 0.40 | 8 | 8.5 | Plan's Tier C promoted to core; about 6 weeks claimed (realistically 8-10); LLM adds little strength in table mode; custom preflop CFR is crude; flop-solve feasibility unverified. |
| Rival 2: Solver-Core, LLM-Shell (search-first agent, cached full-card flops, exploit layer) | 0.72 | 0.48 | 6.5 | 4 | Best odds against a studious human; weakest on "LLM learns recursively"; heavy engineering (belief tracker is a single point of failure); 14-18 weeks. |
| Rival 3: ASP, Amortized Solver Policy (LLM-only, verifiable scratchpad, DAgger, LBR gate) | 0.40 | 0.22 | 7.5 | 3.5 | Most literal reading of the request and the best audit of the plan's flaws; strength capped without search; no fallback; 16-20 weeks. |

Judge's recommendation: keep the plan with specific grafts, re-sequenced so Rival 1's architecture is the shipping path and the plan's LLM-as-decision-maker, solver-teacher, recursion loop and reasoning display remain the framing and research track. Grafts adopted in the amendments: SolverBot first; one postflop-solver used live instead of a slumbot2019 flop blueprint; a smaller bet menu with a week-1 go/no-go; table-dropout and an RNG draw with inverse-CDF labels; programmatic reasoning with verified claims; a solver check on the shipping agent; node-level labels; Qwen3.5-4B default; optional GRPO with an analytic reward; early DAgger loop; scripted human-like bots; rescaled metrics with Slumbot demoted; strategy locks for off-tree handling and exploitation; per-number verification chips and a post-hand solver audit.

## Amendments (exact text to add or replace)

Full text is provided in the `amendments` field of this review. Index:

1. Section 1: scope note defining the shipping agent as the solver-checked LLM; Tier A is a separately reported research track.
2. Section 2: replace the SpinGPT row; replace the PokerBench row; append to the ToolPoker row; add a GTO Wizard-vs-Slumbot row.
3. Section 3: replace the GPU row, CPU row and Colab row text.
4. Section 3.1: replace the model-ladder table (4B default, 9B on Colab bf16, 27B optional probe) and the budget check.
5. Section 4.1: v1 bet menu (flop 33/75, turn 66, river 50/100), stack depth as a parameter, real-size insertion into the live tree, listed off-menu actions, PokerKit differential test.
6. Section 4.2 items 1-3: own preflop CFR+, direct postflop-solver solves via a pinned subprocess CLI, sampled-flop labelling, flop precompute fallback, range-handoff acceptance test. Item 5: SolverResult adds achieved exploitability and a label weight.
7. Section 4.3: regenerate the example (current one is inconsistent), add [SPEC], [RNG] and [SOLVER], and builder invariants.
8. Section 4.4: one format using the native think block; RNG draw and inverse-CDF action; table-dropout; prompt-visible facts only in blind rows; public_summary; explicit chat template and enable_thinking; decode policy.
9. Section 4.5: redefine tiers (C first, B with a solver check at X = max(0.3 bb, 2x tolerance), A research); override rule.
10. Section 5 Stage 0: split into 0a (spike and spec freeze) and 0b (SolverBot MVP).
11. Section 5 Stage 1: node-level labels, 40k start, programmatic reasoning plus 6-8k teacher traces with a verified claims list, 4B default with a pilot, grouped held-out sets, measured exit criterion.
12. Section 5 Stage 2: optional GRPO with an analytic reward, dead-zone, per-sample KL, no std normalisation, anchor; delete r_mix; drop multi-turn RL.
13. Section 5 Stage 3: DAgger loop with a persistence filter, node-cluster mixing error, larger replay, regression suite, blocklist, board-grouped paired gate, non-inferiority sequential duplicate test, anchors, stop rule.
14. Section 5 Stage 4: archetype posterior, per-archetype lock, capped blend, worst-case report, scripted-bot evaluation; deferred.
15. Section 6: disclosure policy, verification chips, solver audit, one serving stack, measured latency.
16. Section 7: replacement evaluation table and power table.
17. Section 8: docs/specs, eval/variance.py, registry, ledger, subprocess oracle client, no bundled TexasSolver, WSL ext4 for data.
18. Section 9: replacement and new risk rows (including GTO Wizard hands eval-only and teacher-terms note).
19. Section 10: new decision list.
20. Section 11: new phase order and cut order.

## Decisions only you can make

1. Accept that the bot you play against is the solver-checked LLM (Tier B/C), with the pure-LLM Tier A as a separately reported research track.
2. Model default: Qwen3.5-4B first with an optional 9B pilot, or 9B/27B up front.
3. Stack depth: 100bb first if 200bb fails the Stage 0a spike, or 200bb only.
4. Teacher budget and provider, and whether you will publish data or weights.
5. Cloud spend: Colab only, or an H100 rental cap.
6. Scope of humans (local vs shareable build) and how many testers and hours are realistic.
7. Reasoning disclosure defaults (folded-hand reveal, coach mode).
8. Whether Stage 4 exploitation is in scope for this phase.
9. Whether Slumbot becomes a reported sanity result rather than an exit gate.
10. Timeline appetite: about 8-10 weeks to a playable explaining SolverBot plus a buffered research track, versus the original LLM-first 16 weeks.

## Dismissed or corrected findings

- 27B SFT arithmetic "infeasible" (40-60 h, 300-450 CU) and "27B teacher takes years": wrong arithmetic at the finding's own inputs (about 11-17 h); the plan never uses the 27B for labels. Kept: measure throughput first and reword "teacher".
- "postflop-solver has no public node-lock": it does (lock_current_strategy and related methods).
- "Plan assumes the Python binding exists": Stage 0 schedules it; custom-alloc is irrelevant.
- "wasm-postflop 21-45 s contradicts the plan": it is a WASM flop benchmark; native timings are consistent with the plan's flop estimate.
- "slumbot2019 has no preflop+flop-only mode" and "250k core-hours makes CPU-days unrealistic": both wrong; the case for dropping the flop blueprint is the range bridge and per-combo EVs.
- "AGPL plan is self-contradictory": wording nit; fixed by a subprocess CLI.
- Slumbot/GTO Wizard access terms and Python 3.13 as a major issue: minor; kept as notes (separate venv, hand cap, eval-only, unsourced real-money ToS sentence dropped).
- "PokerKit speed unproven": the PokerKit paper reports about 847 games/s on a laptop core; kept: differential-test heads-up quirks and pin the version.
- Teacher cost "missing": the plan already measures on 1k samples and caps spend; kept: a ballpark and the shift to programmatic text.
- Dev-environment, serving and Colab resilience: mostly Stage 0 hygiene; kept as amendments.
- Teacher-data provenance, eval leakage and run lineage, human-session rake/depth/input injection: low-impact for a local project; small residuals kept.
- "Oracle treated as ground truth": exploitability_estimate and Stage 3 re-solves already exist; kept: use it to weight labels.
- Sampled SFT labels bias mixing; Tier B veto deletes mixing; gate is a coin flip: wrong or overstated.
- Blueprint bots clear -16 trivially; negative EV loss from off-menu actions; Opus SDs 8.6-10.1; X-25 coupling; AV-AIVAT shows variance reduction cannot help; Unsloth 75% rule conflict: corrected or false.
- vLLM does not support Qwen3.5: the docs page still says so today, but reviewers found a merged fast-inference PR (2026-09-14); re-check in Stage 0a.

## Sources (cited by reviewers; items marked * I fetched myself)

- SpinGPT: https://arxiv.org/abs/2509.22387
- GTO Wizard Benchmark: https://arxiv.org/abs/2603.23660 ; client https://github.com/gtowizard-ai/researcher-api-client ; terms https://benchmark.gtowizard.com/terms
- ToolPoker / RIRL: https://arxiv.org/abs/2602.00528
- PokerBench*: https://arxiv.org/abs/2501.08328
- PokerSkill: https://arxiv.org/abs/2605.30094
- AIVAT: https://arxiv.org/abs/1612.06915 ; AV-AIVAT https://arxiv.org/abs/2608.06362
- Modicum (Brown, Sandholm): https://arxiv.org/abs/1805.08195 ; nested subgame solving https://arxiv.org/abs/1705.02955
- Local Best Response: https://arxiv.org/abs/1612.07547
- DeepStack: https://arxiv.org/abs/1701.01724 ; Supremus https://arxiv.org/abs/2007.10442
- Dr. GRPO: https://arxiv.org/abs/2503.20783
- PokerKit: https://arxiv.org/abs/2308.07327
- postflop-solver: https://github.com/b-inary/postflop-solver ; wasm-postflop benchmark https://github.com/b-inary/wasm-postflop
- slumbot2019: https://github.com/ericgjackson/slumbot2019 ; Slumbot https://www.slumbot.com/ (sample API https://slumbot.com/sample_api.py)
- TexasSolver: https://github.com/bupticybee/TexasSolver
- Unsloth Qwen3.5 fine-tuning*: https://unsloth.ai/docs/models/qwen3.5/fine-tune
- Qwen3.5-9B model card: https://huggingface.co/Qwen/Qwen3.5-9B
- TRL GRPO trainer: https://huggingface.co/docs/trl/main/en/grpo_trainer ; TRL OpenEnv https://huggingface.co/docs/trl/en/openenv
- Anthropic Commercial Terms: https://www.anthropic.com/legal/commercial-terms ; support article https://support.claude.com/en/articles/12326764
- Reasoning-trace dataset suggested by a rival: https://huggingface.co/datasets/jevonmao/postflop-solver-reasoning-traces-1m (quality unaudited)
