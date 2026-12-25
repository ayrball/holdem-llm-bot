# Stage 0a/0b specs: index, shared decisions, placeholders and open questions

Status: 2026-10-17, after the cross-spec resolution v1.3 of the eight specs in this directory. `PLAN.md` and `docs/PLAN*.md` were not touched by that resolution; where a spec deviates from the plan it says so and lists the deviation for the plan owner (section 7 below).

Read order for a new reader: this file, then `oracle_api.md` and `hand_history_schema.md` (the two contracts everything else stores or calls), then `solverbot_mvp.md` (the build that uses them), then `action_translation.md`, `spot_schema_v1.md`, `prompt_template_v1.md`, `faithfulness_checks.md` and `eval_variance.md`.

Every number marked `TBD-spike` in a spec is a guess that the Stage 0a spike (or a named Stage 0b measurement) replaces; section 5 lists them. Where two specs ever disagree, the owner named in section 3 wins and the other spec carries a pointer; a statement of this README never overrides a spec.

## 1. The eight specs

### `oracle_api.md` (Oracle API spec, v1.3; owner `oracle/`)

The oracle is the ground truth for every label, reward, gate and Tier B/C action. The spec defines the `hu-oracle` Rust CLI around the pinned `b-inary/postflop-solver` commit (a separate process, JSON lines over stdin/stdout, no PyO3), its operations (`solve`, `build`, `query` and batched `query`, `carry`, `walk` with `max_nodes: null`, `cancel`, `drop`), the token grammar, the EV convention (`ev_net_bb` in the API, audit tables and eval, `ev_gross_bb` the only EV printed or stored in a row), hero and range modes (`exact`, `hero`, `floored`) and the errors that replace silent zero-reach answers, the suit-canonical cache with its lookup variants, the accuracy tiers (`live`, `fast`, `hi`, `label`, `gate`, `ref`) and the failure ladder that ends in `OracleUnavailable`. It also defines the Python `OracleClient` (`decide`, `solve`, `node`, `cache_node`, `probe`, RAM admission, the `live_prune_below` parameter), the result types (`SolverResult` with the continuous `draw_action` for Tier C and the integer `mix_pct` / `pick` for the LLM tiers), the menu registry `oracle/menus.json` (`m1`, `m1s`, `m1r`, `m1t`, hashing, the one preflop collapse rule), the project's own preflop CFR+ over 169 hand classes (with the `table.json` writer, `pf_run_id` and `data/class_rank.json`), the measurement protocol of section 9.3 that the spike must run, and tests T1-T33.

### `spot_schema_v1.md` (training-data row schema; owner `data/` writer and `train/` reader)

Defines one row of the Stage 1 dataset: the identity hashes (`spot_hash`, `node_hash`, `board_hash`, `board_set_hash`, `flop_class`), the suit-canonical frame, the state, the legal list, the labels (per-action frequency and `ev_bb`, the integer `mix_pct` produced by `quantise_mix`, `row_tolerance_bb`, `label_weight`), the reasoning block (`claims_v2` list) and the draw `k`. It also defines the sampler (rules E1-E8 and the two-pass deterministic build), the planner that spends solver time over flop classes and pot lines, the one split of the project (`splits/split_v1.json`: stratified 12% test / 8% val / 80% train over the 1,755 flop classes, the blocklist and the train board-set index), the held-out and regression sets (`test_blueprint`, `test_onpolicy`, `test_offtree`, the trained `replay` split), the preflop row family and the `table.json` schema, licence stamps for imported data, the validators R1-R17 and the tests.

### `hand_history_schema.md` (`hh-1.2.0`; owner `engine/`, the `hh` library)

The only SQLite schema of the project (rule 2 there): sessions, players, deals, hands, actions with their translation trace, bot decisions, reasoning and claim checks, solver audits and mix rows, duplicate pairs, opponent statistics, the model registry, the dataset lineage and the run ledger, with `STRICT` tables, triggers, generated columns and views. It fixes the deal algorithm `sha256-fy-v1` with 63-bit seeds and the seat layout DR1, the decision draw `u1-v1` (`deal_key`, `canon_prefix`, the 53-bit integer `rng_m`, `rng_k`), the single engine factory `ef1` with `settle_showdown()`, the writer API (`hh.writer.Writer`: `begin_hand`, `append_action`, `deal_street`, `finish_hand`, `resume_hand`, `add_audit`, `void_pair` and the rest), the lock and process model (one database, one writer, no per-worker shards), the spool and archive lifecycle, retention and sharing policy, the disclosure views, the exports (`packet_v1` archive, PHH, PokerStars-style text), the projection of `solverbot_mvp.md` 4.4 onto itself (8.7) and the tests PT-01 onward.

### `eval_variance.md` (evaluation and statistics, v4; owner `eval/`)

Defines the public API of `eval/variance.py` and every estimator and gate that the shared decision 7 needs: the position-stratified raw estimator, all-in EV adjustment, the duplicate estimator and AIVAT-style control variates, sample-size planning, the on-policy EV-loss gates G1-G5 (three held-out sets, mixed-node KL, the duplicate gate against SolverBot, drift anchors, the human gate), sequential testing with alpha spending and the cumulative regression budgets, the exploitability probe (local best response and the exact maximally-exploitative computation), the human-evidence protocol with credible intervals, the oracle-versus-oracle noise floor, the reporting tables and the handling of the GTO Wizard and Slumbot sanity runs. It reads `hh` through the column mapping of its 2.2 and defers the split to `spot_schema_v1.md`.

### `action_translation.md` (owner `engine/`: translation, range tracker hooks, `engine/oracle_bridge.py`)

Maps a human action onto the solver tree and a bot action back out: the classification `native` / `exact` / `snapped` / `inserted` / `mapped` / `unmodelled`, insertion of the real size into a live tree by P-mode (L-mode as the reference), the pseudo-harmonic mapping and the response rule after a mapped action, the range factors and the range tracker (`hero_floor`, `range_floor`, the one zero-mass rule), limp and min-raise edge cases and the limped-pot contract, the engine wrapper on the factory `ef1`, the Slumbot and GTO Wizard adapters and their `xlate_policy`, the translation record and its recording rules, the parameter table of section 13 (every key goes to `models/spec_params.json`) and tests AT-01 onward.

### `prompt_template_v1.md` (`prompt_v1`, v3; owner `agent/prompt.py`)

Fixes the whole text of a training row that the model sees and writes: the system message, the prompt blocks (`[SPEC]`, `[GAME]`, `[LEGAL]`, `[SOLVER]`, `[RNG]`, `[FEATURES]`, `[RANGES]` and the hidden-solver variant), the five-line think body with `{cN|..}` wrappers and the `claims:` line, the three-key JSON object, the programmatic builders that generate the stored `think_full` for every tier (`tierc_v1`, `tierc_v1_pick`), the single public-summary family (5.4), the token caps and decoding parameters, the parser and the live failure handling (8.1), the integer inverse CDF and the variant chooser, four worked goldens (G-A to G-D, machine-checked) and the acceptance tests.

### `faithfulness_checks.md` (explanation faithfulness, v4; owner package `claims`)

Defines the claim grammar and the verifier: the claim types and the `claims_v2` wire form `[id, t, v, a, src]`, the wrapper and coverage rules, tolerances (`claims/tolerances.yaml`), the programmatic and the judge scoring, the leak filter rules L0-L9 for `public_summary`, the Tier B override rule and its recording, the human audit protocol, the reward terms for Stage 2, the template interface (`render_think`, the template id registry, the one generator of stored `think_full`), the storage mapping onto `hh`, and the cross-check list R1-R21 that the other specs adopted in the v1.3 resolution.

### `solverbot_mvp.md` (Stage 0b SolverBot MVP, weeks 2-8, v5; owner Stage 0b)

The live-solve SolverBot (Tier C) and its harness: engine wrapper on `ef1`, bet menus `m1` and `m1r`, the preflop provider and the limp provider, the use of the oracle client (solve once at the flop, walk the held handle, re-solve only when the human leaves the tree, zero-reach guard, the one outage ladder, handle loss), the flop policy decision rule and the cache fallback, draw-based selection with an audit row per decision, a minimal HTMX table with disclosure gating and duplicate mode, the eval harness (duplicate arena, scripted bots, Slumbot sanity client, EV loss, `variance.py` wiring, held-out carve-out), the week-by-week plan, machine-hours budget and the acceptance tests AT-01 onward. Section 4.4 is now only the projection onto `hh`, and section 8 (the `tpl_v1` explainer) is an optional UI expansion.

## 2. Shared decisions (every spec must honour them)

1. HUNL 50/100, depth a parameter (200bb benchmark = 20,000 chips; 100bb fallback), stacks reset, no rake.
2. Bet menu v1: preflop open 2.5x / 3-bet / 4-bet / all-in; flop {33%, 75%}; turn {66%}; river {50%, 100%}; one raise size 2.5x plus all-in; versioned in every row and in `[LEGAL]`; real sizes are inserted into the live tree and re-solved, nearest-node mapping only as a cached-lookup fallback.
3. Oracle: `b-inary/postflop-solver` at a pinned commit as a separate JSON stdin/stdout subprocess (no PyO3); flop, turn and river solved directly; preflop from the project's own CFR+ over 169 classes; node-level labels for all hands plus the achieved exploitability.
4. Build order: Stage 0a spike, 0b SolverBot MVP, Stage 1 SFT, Stage 3 DAgger (about week 8), Stage 2 GRPO optional, Stage 4 deferred.
5. Qwen3.5-4B bf16 LoRA; table-dropout (about 75% `[SOLVER]` visible, 25% hidden); the RNG draw in `[RNG]`; a think block plus strict JSON; mostly programmatic reasoning plus about 6-8k teacher rationales. The continuous `u` of the plan is replaced by an **integer draw `k` in 0..99** as a recorded amendment (the R15 text below).
6. Shipping agent = solver-checked LLM (Tier B/C): override when the played action is out of support or its loss exceeds `max(0.3 bb, 2 x tolerance)`; Tier A is reported separately.
7. Evaluation gates: on-policy EV loss by street on three held-out sets; duplicate play against SolverBot; GTO Wizard AIVAT (5k triage, 20k+ for claims); the exploitability probe; Slumbot is a sanity check only; humans with an AIVAT-style adjustment and credible intervals.
8. Reasoning disclosure: `public_summary` live; the full think block revealed after the hand only for showdown hands; duplicate mode holds everything until the pair completes.

**Amendment to decision 5, awaiting the plan owner's ratification before the Stage 0a freeze.** Canonical text (`faithfulness_checks.md` R15, quoted verbatim in `spot_schema_v1.md` 7.7, `prompt_template_v1.md` P10 and `hand_history_schema.md` 3.4): "Mixing is exact over the rounded integer mix. The prompt carries an integer draw k in 0..99, printed as u=0.kk. The stated mix is integer percents over every legal action, summing to 100, from exact-decimal largest-remainder rounding of the solver frequencies. The label, and the Tier B replacement action, is the first action i with k < cum_pct[i]; over k in 0..99 each action is selected exactly mix_pct[i] times, so the label differs from the solver frequency by less than 1 percentage point per action. Fallback if this amendment is refused: mix_res = 1000 (u=0.kkk, k in 0..999), error below 0.1 point." Tier C keeps the continuous `u` and the strict `cum > u` rule (`oracle_api.md` 5.1 `draw_action`); the integer grid is the LLM tiers' rule. The draw itself is one function of the deal and the public history: `m = int.from_bytes(sha256("u1|deal_key|canon_prefix[|agent_salt]").digest()[:8], "big") >> 11`, `u = m / 2**53`, `k = (m * 100) >> 53` (`hand_history_schema.md` 3.4; the golden vectors are shared by `solverbot_mvp.md` 2.1 and `eval_variance.md` 4.1).

## 3. Cross-spec resolutions of v1.3 and who owns what

One owner per topic; every other spec points to it. The right-hand column lists the specs that carry the adopted text.

| Topic (resolution) | Owner | Adopted in |
|---|---|---|
| Think layout (five lines with `{cN\|..}` wrappers, a `claims:` line), the three-key JSON `{action, amount, public_summary}`, `claims_v2` arrays `[id, t, v, a, src]`, `[SPEC] claims=v2`, token caps (completion cap = measured value + 8, provisional 640 so 648) | `faithfulness_checks.md` R1-R4, R19 | `prompt_template_v1.md`, `spot_schema_v1.md`, `hand_history_schema.md`, `solverbot_mvp.md` 8.7 |
| EV convention: `ev_net_bb` (API, audit tables, Tier B check, eval) and `ev_gross_bb` (fold = 0; the only EV printed or stored in a row), two decimals everywhere | `oracle_api.md` D8 | `prompt_template_v1.md` 4.10, `spot_schema_v1.md` 6.2, `faithfulness_checks.md` R6, `solverbot_mvp.md` 7 and 8 |
| One draw rule `u1-v1`, the integer `k`, the R15 amendment text, 63-bit masked seeds, one `deal_key` shape (`deal_seed:deal_index`, `slumbot:session:hand_no`, `gto_wizard:ref`; `srv:` and `ext:` withdrawn) | `hand_history_schema.md` 3.4, 3.5 | `eval_variance.md` 4.1, `solverbot_mvp.md` 2.1, `prompt_template_v1.md` 4.11, `spot_schema_v1.md` 7.7, `action_translation.md` 8.4 (`u_map` is its own stream `hh-xlate-v1`) |
| One engine factory `ef1` (Mode.TOURNAMENT, manual `burn_card("??")`, no `CARD_BURNING`, no `HOLE_CARDS_SHOWING_OR_MUCKING`, `settle_showdown()`) | `hand_history_schema.md` 3.6 | `action_translation.md` 2 and 4.6, `solverbot_mvp.md` 4.1, `spot_schema_v1.md` 4.7 |
| Preflop: the one percent collapse rule (`to * 100 >= collapse_allin_pct_stack * S`, default 40, or `to >= S`), interim sizes 250 / 900 / 2,100, GTOpen-derived 875 / 1,925 only under their own menu id (`m1g`), `pf_run_id` and `data/class_rank.json` as Stage 0a artifacts, `preflop_resolve` out of v1 | `oracle_api.md` 4.10, 6.6 | `action_translation.md` 6.4, `solverbot_mvp.md` 4.2, 5 and 6.1, `spot_schema_v1.md` |
| Tree editing and oracle ops: line grammar and order (every `add_lines` in increasing length, then every `remove_lines`; any action token last), `spot.min_bet`, `cache_node` (a pure read), client-level `control.frame_override`, `walk.max_nodes: null`, the `query` field `action_ev_net`, `live_prune_below` (default 0.0, one parameter for live play and the flop-root precompute), R5 and R6 rejected | `oracle_api.md` 4.3, 4.5, 4.6, 5.2, 5.3, 4.11 | `action_translation.md`, `solverbot_mvp.md` 6.2-6.5 |
| Selection and support: `draw_action(u)` is the Tier C selector only; `mix_pct` and `pick(mix_pct, k)` come from `quantise_mix`; support is `freq_used > 0`; the Tier B veto has two legs with `K_TOL` | `oracle_api.md` 5.1, D11; `spot_schema_v1.md` 6.1 | `faithfulness_checks.md`, `prompt_template_v1.md`, `solverbot_mvp.md` 7 |
| One outage ladder: Tier C plays rungs 0-3; Tier B plays the rung-3 heuristic on `OracleUnavailable` instead of the LLM action; Tier A retries once then check-or-fold; `oracle_unavailable_rate` is reported and a gate fails above 1% | the agent/tiers spec (missing, section 4); text in `oracle_api.md` 10 | `hand_history_schema.md` 5.3, `faithfulness_checks.md` 11, `prompt_template_v1.md` 8.1, `solverbot_mvp.md` 6.6 |
| Zero-mass and unreachable-node rule: the human's range is assumed unchanged (factor 1.0 on valid combos, `range_collapsed`, `approx_range`, degraded result), for P-mode, L-mode and preflop alike; the `eps_floor = 0.02` narrowing is only a spike A/B arm | `oracle_api.md` 4.7 item 6 | `action_translation.md` 7.2, `solverbot_mvp.md` 6.1 and 6.3 |
| `call_price_guard = off` by default; `mapping_mode` `rand` in play and `det` in fixtures; `hero_floor` as the name of the bot's own-combo floor | `action_translation.md` 8.3, D17, R8 | `solverbot_mvp.md` 5.1 and 6.3 |
| Persistence: the single `hh` schema, no per-worker shards, no `eval.merge`, no `delete_pair`, hands frozen once complete, incomplete pairs aborted and voided, crash recovery by `Writer.resume_hand`, `hand_uid` with `hand_no` from 1, the projection table 8.7 | `hand_history_schema.md` 8.1, 8.4, 8.7 | `solverbot_mvp.md` 3.1, 3.2, 4.4, 11.1, `eval_variance.md` 2.2 |
| Public summary: one family for every tier, built by `agent/prompt.py` (no digits except a board-high rank, size words, two variants), the leak filter L0-L9 as backstop; the stored `think_full` of every tier comes from the same programmatic builders; `solverbot_mvp.md` section 8 is only an optional UI expansion | `prompt_template_v1.md` 5.1-5.4; `faithfulness_checks.md` D14, 12.5 | `solverbot_mvp.md` 8, `hand_history_schema.md` |
| Disclosure: `duplicate_hold` withholds both `public_summary` and the think block of both hands while the pair is open; the three disclosure modes apply afterwards; human abandonment closes the hand with check-or-fold | `hand_history_schema.md` 8.5, 9 | `solverbot_mvp.md` 9 |
| Split, cluster and held-out sets: `ids.flop_class` is the cluster id, `splits/split_v1.json` (12% / 8% / 80%) is the split, held-out sets are `blueprint`, `on_policy`, `off_tree` (generated by their builder, test classes only), preflop is outside the split, a held-out spot needs `gate_ok` | `spot_schema_v1.md` 11.2; `eval_variance.md` 7.3 | `hand_history_schema.md` `heldout_spots`, `solverbot_mvp.md` 11.6 |
| Slumbot adapter: the `"????"` open mode is the adapter of record; the engine showdown is never used; payoff and validation use the server's `winnings` checked by the post-hand rebuild of the full deal; `action_translation.md` 9.5 items 1-2 are the fallback protocol | `solverbot_mvp.md` 4.1, 11.3 | `action_translation.md` 9.5 |
| Agent protocol: `act(snapshot, rng_m: int)`; LLM agents derive `k = (rng_m * 100) >> 53`; Tier C derives `u = rng_m / 2**53` | `solverbot_mvp.md` 3.3 | `prompt_template_v1.md` 8.2, `hand_history_schema.md` |
| Equity method: one `EquityService` method per `prompt_v` (exact enumeration by default, a fixed-seed `mc_N` for training rows and live prompts together if the spike shows exact flop enumeration over 200 ms at p95); the oracle's sampled 169-class table is solver-internal | `faithfulness_checks.md` R18; `prompt_template_v1.md` 4.7 | `solverbot_mvp.md` 11.5 |
| Acceptance at build target: held-out and regression-suite spots are accepted only if `exploitability_pot <= build target` (`gate_ok`), never at the accept-factor slack | `oracle_api.md` D12 | `spot_schema_v1.md` 9.0b, `solverbot_mvp.md` 11.6 |
| Registry versus `spec_params`: two files, neither derived from the other (section 6 below) | `hand_history_schema.md` 11.4 | `action_translation.md` 13, `prompt_template_v1.md`, `faithfulness_checks.md` |
| `oracle_table.md` has three writers and one record schema (the oracle matrix, the flop-policy matrix of `solverbot_mvp.md` 6.5, S-FLOP-INS of `action_translation.md` 6.1); a run stopped at a cap is `censored: true` and is +infinity in p95 | `oracle_api.md` 9.3 item 10 | `solverbot_mvp.md` 6.5, `action_translation.md` |
| E3c (a per-card chance-node hero-EV query) stays off in v1 | `eval_variance.md` 3.5 | `oracle_api.md` |

## 4. Specs and artifacts that do not exist yet (gaps)

- **`features.md`** (the `features/` package: `EquityService`, `RangeState`, the `[RANGES]` scale rule, range buckets, the hand evaluator contract). `prompt_template_v1.md` 4.7, `faithfulness_checks.md` 12.2 (R17) and `solverbot_mvp.md` 3.1 each state what they need from it; until it exists nothing may claim that a number comes from "the features module" without naming the section that defines it.
- **The agent / tiers spec** (Tier A, B and C orchestration: the single outage ladder, live parse-failure handling, the override and fallback vocabulary, `spec_params` loading, Tier B regeneration). The text of the ladder lives in `oracle_api.md` 10 and `hand_history_schema.md` 5.3 until that spec is written.
- **The GTO Wizard client spec** (`gto_wizard:ref` deal keys, the AIVAT run, `role = 'gtow'`). `eval_variance.md` 9 and `action_translation.md` 9.6 name its requirements; `solverbot_mvp.md` only applies for the key in week 2.
- Code and data artifacts promised by the specs and due in Stage 0a: `data/class_rank.json`, `table.json` with its `pf_run_id`, `splits/split_v1.json` and `splits/blocklist_v1.jsonl`, `tests/golden/determinism.json`, `tools/measure_tokens.py`, `docs/spike/oracle_table.md` (three writers), the 20-flop matrix and the dataset-size file `docs/spike/dataset_size.json`.

## 5. Every `TBD-spike` placeholder

Counts of the marker per file (a `grep -o TBD-spike` over the file; each count includes mentions inside prose and tables): `oracle_api.md` 112, `action_translation.md` 98, `eval_variance.md` 80, `solverbot_mvp.md` 65, `faithfulness_checks.md` 61, `spot_schema_v1.md` 41, `prompt_template_v1.md` 37, `hand_history_schema.md` 28. The tables group the markers of one section or one parameter family; "what fills it" is the measurement or job that replaces the guess.

### 5.1 `oracle_api.md`

| Item (section) | What fills it |
|---|---|
| Worker limits: maximum line 64 MiB (4.1), Job Object `job_factor` 1.25, `max_arena_bytes`, `n_workers`, worker layout 1 x 16 versus 2 x 8 threads (3, 5.2, question 9) | Thread and RAM sweep of 9.3: peak RSS against `max_memory_bytes`, longest walk or response line |
| Hang timeout `time_limit_ms + max(120 s, 5 x max_iteration_ms_seen x check_every)`, `finalize_reserve_ms`, `slack_ms` 50 ms, `walk_timeout_ms` 600,000 (3, 4.3, 5.2) | Measured `max_iteration_ms`, build + allocation + finalize p95 of flop trees, pipe and serialisation time, walk wall times (T11, T15) |
| Hero `floor` 0.001 and the cost of `hero` versus `floored` versus `orbit_floor` (4.3 rule 2, 5.2, question 11) | Hero-floor cost matrix and EV stability of floored hands |
| `max_raises_per_street` default (2 for `m1`, 1 for `m1s`) and its mechanism, patch versus pruning with p95 `prune_ms` at most 3,000 at 200bb (4.3 rule 4, 4.10, question 1) | Cap table of 9.3 at 200bb `m1` (no measurement of `m1` exists yet) and T20 |
| `WalkSpec` numeric defaults: `turn_cards` 8, `river_cards_per_turn` 4, street quotas (4.6, 5.2) | Walk timing and per-street counts (T15) |
| `probe_max_nodes` 300 (4.8) | Probe cost on turn-rooted subgames (T21) |
| `LABEL_KNEE_POT` 0.005 and `LABEL_DROP_POT` 0.05 (5.1) | Label noise against achieved exploitability in the spike matrix |
| `K_TOL` 2.0 and the veto floor 0.3 bb (5.1, 9.3 step 7, question 8) | Oracle-versus-oracle EV difference at the `live` tier (T22) |
| `purify_min_freq`: 0 or 0.005-0.02 (5.1, question 12) | Strategy-dust histogram of the pinned solver |
| `prune_below` 0.002 for quantised cache and dataset solves, `live_prune_below` (default 0.0), `quant_bits` 16 for flops and 8 for turn and river, `cache_eps_l1` 0.002, `cache_max_gb` 200, rename retries (5.2, 7, 8.2, 8.4) | T6c, T7f, T9: hit rate against EV error, size per node, disk use; the {0, 0.002, 0.01, 0.03} sweep of the week-2 table |
| Tier table: time, iteration and memory limits of `live`, `fast`, `hi`, `label`, `gate`; gate p95 at most 2 s; the bound ratio; iterations to the live target; `prune_ms` (5.4, 9.1, 9.2) | The 9.3 matrix (turn and river job, overnight flop job) |
| Preflop raise sizes, exhaustive-cell scope, CFR stop at exploitability 0.01 bb, iteration default, `solver_tolerance_bb` composition, nearest-action mapping until the translation rule is frozen (6.1, 6.2, 6.5) | Preflop CFR+ convergence curves and equity-table noise (T16, T33) |
| Realisation-model calibration: at least 50 single-raised and 30 3-bet-pot flops, ridge lambda, bounds [0.5, 1.5], error below 10%, 24 h budget, dropped fraction below 10% (6.4, 11.2) | Calibration job on sampled flop solves |
| Range-handoff thresholds: relative reach mass 0.5%, ratio 0.05, per-combo error 1e-4 (7) | T9 and T17 held-out error |
| Suit-frame frequency, size budget with a zstd ratio of 0.6-0.8, persistence of node dumps (8.3, 8.4, 8.5) | Measured bytes per node (T15) and the S-bincode build |
| Veto check p95 EV difference at most 0.25 x 0.3 bb, node reach threshold 1% of the walk root, flop precompute hit rate N / 1,755 (9.3) | Spike protocol steps 6-11 |
| `accept_factor` 2 x target, numeric tolerances 1e-3 x pot, `extend_factor` 2, `oracle_unavailable_rate` gate 1% (10) | T11, the ladder tests and Stage 0b evaluation reports |
| Test thresholds: k = 4, 1e-3 x pot tolerances, memory bounds (below 200 MB, within 500 MB of `misc_bytes`), trace ratio, `eq_noise_bb` (11.2) | The tests themselves on the first real run |

### 5.2 `spot_schema_v1.md`

| Item (section) | What fills it |
|---|---|
| Distribution thresholds of D5: mean total-variation distance above 0.5 point, mass rounded to zero above 0.5% (1.1, question 5) | First dataset's integer mixes (A12) |
| Off-tree size sampler `U[0.5, 1.6] x` the nearest menu size (4.3.3, 11.3) | Off-tree size histogram from human and scripted logs (`eval_variance.md` 7.2, `d_g`) |
| Preflop sizes 250 / 900 / 2,100, the simple facing-bet legal-list rule, the 3-bet and 4-bet sizes of 9 bb and 21 bb (4.5, question 10) | Preflop CFR+ build |
| Delivery date of the oracle module and of `walk` (5.7, 9.1) | Schedule: end of week 2 |
| `k_tol` 1.0, `eps_mass` 1e-4, the 0.02 on-path threshold (6.1, question 17) | Absolute reach of the first hand below 0.02 per line type; T6 and T15 data |
| `label_weight` terms: drop above 0.05, `m_reach` 0.5, source weights 0.8 and 0.25, off-tree 0.5 for snapped (6.4) | Learning curve of held-out loss against row weight; calibration on the noise-floor set |
| Floor 0.001 of floored solves (6.5) | Hero-floor matrix of `oracle_api.md` question 11 |
| Emitted-node filter `node_mass >= 1e-4` and the preflop row count 1,000-1,352 (6.6, 9.6) | Preflop `table.json` build |
| Planning inputs `T_f`, `T_t`, the line mix 70 / 25 / 5, rows per solve, `B_solve` = 60, the held-out wall caps and acceptance thresholds (9.0, 9.0b, question 6) | Stage 0a cost per accepted solve; learning-curve check of loss against rows per solve |
| Storage budget of the flop-root stores (9.2, question 15) | Measured bytes per walked node |
| Runout counts 6 turn cards and 2 rivers per turn (9.4) | Diversity check against the walk cost |
| Sampler parameters: `K_node` 6, class cap 160, the E8 inclusion probability, 40,000 rows at about 4.8 wall days (9.5) | First two-pass build and the cap-binding report |
| Parse feasibility of imported `scenario` text, audit of 200 rows (10.4, question 7) | Spike audit of the jevonmao import |
| Share of turn and river candidates lost to the board-set blocklist: 43% turn and 12% river at the estimate (11.1, question 16) | First dataset's blocklist report |
| Split fractions 12% / 8% and the sizes of the replay and held-out suites, the off-tree synthetic generator (11.2, 11.3) | Stratum counts of `split_v1.json`; builder reports |
| Validation tolerances: 3 x `row_tolerance_bb` + 0.05 bb, 2% by stratum; frequency difference at most 0.03 for `combo_reach >= 0.02`; stabiliser deviation 1e-4 (14, 15) | The validators on the first real rows |

### 5.3 `hand_history_schema.md`

| Item (section) | What fills it |
|---|---|
| Hand counts of the frozen-SolverBot match and the `target_exploitability` pot fraction in the seed rows; `max_raises_per_street` and preflop sizes of the seed `m1` row (4, 4.2, 5.1) | Stage 0a spike and the `eval_variance.md` gate plan |
| `pp_window_hands` cap, `opp_window_hands`, per-match thresholds (5.2, 6) | Stage 4 opponent-statistics pilot |
| `oracle_unavailable_rate` gate 1%, the void-rate gate, `pair_open_timeout_days` 30 (5.3, 5.4) | Stage 0b evaluation reports |
| `allin_ev` table sha when `build-table` has run (7.1) | The table build |
| `lock_timeout_s` 30, writer throughput (PT-13), `abort_after_s` 1800, human action timeout 120 s, spool batch 1,000 packets and 200 hands per transaction (8.1, 8.4, 8.5, 8.6) | PT-13 and the first arena run |
| Retention windows (180 days of think text, 30 and 90 days of payloads), estimated sizes, `store_reach` (10, question 3) | Bytes per decision measured in Stage 0b |
| Third-party tracker acceptance of the ps-text profile (11.3) | A test with one tracker |
| PT-13 performance and the second PT threshold of 14.2 | The tests themselves |

### 5.4 `eval_variance.md`

| Item (section) | What fills it |
|---|---|
| Working sigma values RAW 11.4 bb, NOACV 8.0, VR3 3.8, GTOW 2.5 (1, 5.1) | The Stage 0b 10k-hand Slumbot run and arena measurements at 200bb |
| Inconsistency rate target 0.5%, `invalid_rate` gate 0.5%, `n_requery` 8, `n_think` 4, the 300-state calibration set (2.1, 2.4, 4.1, 4.3) | Stage 1 pilot (T31) |
| Whether final Slumbot responses carry `bot_hole_cards` and a baseline (2.1, 3.9, question 2) | Raw response capture in Stage 0b |
| Batch size 500 for the batch-means SE (3.1) | Autocorrelation of arena hands |
| Preflop hand-versus-hand table: about 47k matchups, at most 8 h (3.2) | Timing run of the table build |
| `rho`, divergence probability `d`, `s_div^2`, the VR3 target, shadow-solve cost 0.5-0.7 per hand, E3c off, `sigma_NOACV` (3.3-3.5) | Measured CRN pair data in Stage 0b and 1 |
| Bootstrap B = 2,000, `N_v` at least 20,000 pairs (3.7, 3.8) | Pilot |
| Gate margins `eps_ev`, `eps_kl`, `eps_drift`, the mixed-node threshold 0.10, the G4 composition 30% / 70%, `n_A` 10,000, `N_div` 200, `sigma_floor_hand` 0.5, at least 10,000 hands per block, `Delta*` 1.0 bb/100, `m_cum` 3.0, `ev_cum` 1.5, `m_info` 2.0 (6.0-6.5, 6.8) | The Stage 0b noise ladder (SolverBot against NoisySolverBot) and the Stage 1 pilot |
| Throughput inputs: `H`, `p_flop` 0.5, LLM latency 3-5 s, `q_s` 30 calls/s, `D_hero` 3.5, `n_anchor` 3, the gate-preset fallback (6.7) | Week-2 oracle table and the serving-stack benchmark |
| Held-out set sizes, the noise-floor sample of 500 spots, `D_post` 1.5-3, 3-5 decisions per hand (7.3-7.5) | Stage 1 builder and Stage 0b logs |
| Probe parameters: decode-seed tolerance, subgame sources 50 / 50, `Q_sub`, `q_s`, `t_turn_solve`, off-menu budget of 6 nodes, `R_max` 200, at least 5,000 LBR hands, `Expl_max` (8.1-8.5) | Probe pilot on turn-rooted subgames |
| Human-evidence parameters: decisions per 500 hands, solves per hand, the epsilon ladder, `sigma_h`, at least 3,000 hands per tester, looks every 1,000 hands, prior defaults, win-probability bounds (9.1-9.3) | Pilot with the noise ladder |
| Test tolerances (type I error, MC SE, probability bounds) (12) | The tests themselves |

### 5.5 `action_translation.md`

All keys of the parameter table of section 13 are placeholders (every key goes to `models/spec_params.json`).

| Item (section) | What fills it |
|---|---|
| `hero_floor` 1e-3, `range_floor` 1e-6, `snap_chips` formula (0.5% of the pot, at least 2 chips), `snapped_label_weight` 0.5, snap tolerance (1, 3.2, 7.2, 10.3, question 7) | Spike AT-09 and AT-10 and the translation audit |
| `max_raises_per_street` 2, `force_allin_threshold` 0.15, `merging_threshold` 0.1, `max_iter` 1000, `compress` (1.1, 5.2, 5.4, 13) | The oracle table (`oracle_api.md` 9.3) |
| Equivalence of P-mode and L-mode (D3, 1.1, 6.3) | AT-12 on a live oracle |
| `preflop_limp_in_tree` false, `limp_proxy`, limp-provider numbers (bottom 40% fold class mass, top 25% iso-raise), the raise factor floor 0.02 (3.2, 6.4a, 8.5) | Preflop CFR+ and the limp-provider fixtures (AT-20 of `solverbot_mvp.md`) |
| Interim preflop node amounts 250 / 900 / 2,100 and the retired multipliers (5.1, 6.4, 13) | Preflop CFR+ build |
| Insert budgets and targets: `pf_budget_s` 5, turn and river 15 s, flop 30 s, `insert_target_pot_pct` 1.0 and flop 2.0, `street_solve_target_pot_pct` 2.0, `street_budget_s`, `spec_wait_cap_s`, the share of off-tree decisions (6.1, 6.2, 6.6, 13) | S-FLOP-INS p95 and per-street solve times in `oracle_table.md` |
| `flop_xlate_mode`, `flop_engine`, `flop_cache` (6.1, 6.1a, 13) | S-FLOP-INS decision |
| `call_price_guard` off and the raw-equity simplification (8.3, 13, question 11) | AT-25 comparison against realised equity |
| `audit_tier` 0.3% of the pot, the size sampler of 14.0, `at13_audit_rows` 50 and `at13_audit_cap_s` 600 (10.2, 10.4, 10.5, 13) | The audit procedure and AT-16 ground truth |
| Test tolerances `at09_tol`, `at10_tol`, `at12_diff`, `at12_noise_mult`, `at12_solve_pot_pct`, `at16_gate_mult`, `at17_*`, `at18_*`, `at25_mag_mult` (13, 14.1) | The tests themselves, calibrated on the first live run |
| Mapped-regret threshold and `c_max` (14.1) | AT-16 curve |

### 5.6 `prompt_template_v1.md`

| Item (section) | What fills it |
|---|---|
| Token size estimates of every changed block, the part caps and `max_new_tokens` (completion cap + 8, provisional 640) (1, 3.3, 6) | `tools/measure_tokens.py` with the real tokenizer |
| Which serving stacks split reasoning, strip stop tokens or report `finish_reason` (3.2) | Stage 0a stack check (A6a, A6b) |
| Decoding parameters: temperature 0.3, top_p 0.95, top_k 20, penalties, decision timeout, throughput 80-150 tokens/s (3.3, 6) | Serving benchmark and an SFT sampling sweep |
| System message of about 170 tokens (4.1) | Tokenizer measurement |
| Equity budgets (at most 200 ms, range update at most 100 ms), the preflop equity table build of about 1.4e12 evaluations, an unsourced 60 s per 479-combo row (4.6, 4.7, question 12) | Evaluator throughput and the table build time |
| Menu thresholds quoted in 4.9 (`force_allin_threshold`, `merging_threshold`) (4.9) | The oracle table |
| 1% resolution grid versus per-mille (4.11, question 5) | Mixed-node KL and the mass rounded to zero (A12) |
| Claim budget K_max 10 (5.1) | Claim-line token measurement (faithfulness D10) |
| Re-run of the leak construction against L0-L9 (5.4, A8) | Acceptance A8 on the production builder |
| Stratum loss of at most 1% after the reject filter, share of completions over 3-6 s (6) | Dataset build report and latency measurement |
| Golden raw labels and EVs of section 9 (placeholders until the oracle replaces them) (9.1, 9.4, 9.6, 9.7) | First oracle labels |
| Acceptance thresholds: finish reason at least 99%, prefix-cache hit share at least 90%, 100% of injected leaks and at most 2% of clean summaries flagged, 99.9% within caps (12) | Acceptance tests A6-A9 |

### 5.7 `faithfulness_checks.md`

All values live in `claims/tolerances.yaml` (12.4), never in code.

| Item (section) | What fills it |
|---|---|
| Think-length caps: prose at most 300 tokens, claims line at most 260 tokens, the character-per-token proxy ratios, the stress value above the four-action maximum (0, 2.2, 5.4) | `tools/measure_tokens.py` and A-32 |
| `K_max` 10 (2.3) | Reliability of 8-10 claims at 4B (question 1, A-50) |
| Live cheap-check budget at most 5 ms and the latency budget (1) | Profiling of the live path |
| Fine range classes seeded in `features/range_buckets` (2.5) | The `features.md` spec |
| Reject length 8,000 characters, the extension of the claim-type set (5.1) | Corpus of rejected completions |
| Truth blob size (about 16 KB, 9 KB zstd), equity `N` of about 10,000, evaluator throughput and lookup tables (5.3, R18) | The equity spike and a blob size measurement |
| Judge thresholds: `judge.recall_min` 90%, `audit.kappa_min` 0.6, the sample-size honesty threshold n < 30, pass rates (6, J5) | Judge pilot against the human audit |
| `summary_fp_fallback` (false rejects above 30%), the classifier budget of 3 percentage points and a log-loss improvement of 0.01, the pot-bucket edges 8, 20, 50, 120 bb (7.1, 7.3) | Leak-filter harness on the first summaries |
| Reward terms: `w_f` 0.1 bb, cached truth blob in at most 20 ms, the 75% and 0.15 and `judge.drop_points` thresholds (8.1, 8.2) | Stage 2 pilot |
| Audit pass criteria: Clopper-Pearson upper end at most 4%, honeypot recall 90% (human) and 95% (verifier), kappa, teacher pass rate 70% (9) | The 40-trace audit stratum and the pilot |
| Segment latency at most 500 ms per hand (10) | UI profiling |
| Override alert multiple 2, runtime targets and truncation rate at most 0.5% (11, 13) | Stage 1 evaluation logs |
| Storage estimate, the figures of D4a, regression slack (12.1, 14.3) | Measured reference run |
| Acceptance thresholds of section 13: hard codes at most 1 per 1,000 claims, `uncovered_rate` at most 0.05 per trace, `mix_consistency_min` 99%, judge drop of at most 5 points | First SFT traces |

### 5.8 `solverbot_mvp.md`

| Item (section) | What fills it |
|---|---|
| `m1` time and memory (unmeasured; the spike measured only `v1` and `v1_raise_allin`) (0.2) | Week-2 table (`oracle_table.md` section 2) |
| Lockfile touch every 5 s, `session_idle_ttl_s` 600, `leg_gap_days` 7, the human action timeout 120 s (3.2, 9.3, 9.5) | UI trial with the 50-hand milestone |
| `max_raises_per_street` 2, preflop sizes, the 25% go/no-go of `offmenu_mapped_aggr_share` over 500 hands (4.2, 14.5) | Cap table; first 500 human hands |
| `snap_chips` rule (5) | AT-09 and AT-10 |
| `call_price_guard` and the fixed-frequency provider thresholds, `pf_track_floor` 0.02, the limp-provider numbers, the preflop sanity ranges (5.1, 6.1) | Preflop CFR+ build and the fixture ranges (AT-09, AT-20) |
| `eps_reach` 1e-6, `eps_mass` 1e-4, `hero_floor` 1e-3 (6.3, 11.4) | AT-10b and the week-2 table |
| `live_prune_below` (default 0.0), the bot-combo floor, `est_bytes` scaling, `ram_budget_mb` 36,000, `cache_pot_tol_chips` 0, cache hit rates and precompute cost (6.4) | Week-2 table (combos per seat, pruned mass, peak memory against estimate) |
| Presets `live`, `live2`, `fast`, `hi`, `smoke`, `smoke_top_pct`, options 1-6 of the flop policy, `accept_pot`, hard caps (6.5, 10) | The flop-policy matrix: options 2, 3 and 4 at 3%, 2% and 1% over at least 20 flops, 120 s cap |
| Rung-3 share at most 1% (6.6, 13 AT-03) and `oracle_unavailable_rate` gate 1% | AT-03a and AT-03b runs |
| `purify_min_freq` (7, question 4) | Strategy-dust histogram |
| Role thresholds in `explain/roles.toml` and the template cut-offs (8.3, 8.4) | Human audit of about 100 rendered explanations in week 6 |
| `p_flop` 0.5, the `+ 1 s` turn and river constant, scripted-bot probabilities and cut-offs, Slumbot rate limits and `baseline_winnings`, equity throughput and sample counts, `range_vs_range` samples (10, 11.1-11.3, 11.5, 11.7) | Week-2 and week-4 measurements and the dry run of the arena |
| GEN-00 plus HEUR-00 share at most 30%, `fallback_summary` at most 10%, the leak-classifier budget (13 AT-06, AT-07) | Week-6 coverage report on the pilot inputs |

## 6. Registry versus `spec_params`

There are two files and neither is derived from the other (`hand_history_schema.md` 11.4).

- `models/registry.json` is **generated from the database** (never edited by hand): `model_versions` and `v_latest_evals`, and per model version `boardsets_union_sha256` and the supported `(menu_id, depth_bb)` pairs. A session whose configuration is not listed for the Tier B model runs Tier C. The default human-facing configuration (100bb `m1r`) therefore applies to Tier C only until a 100bb dataset exists; until then the Tier B benchmark and human configuration is 200bb `m1`.
- `models/spec_params.json` is **written by hand or by the spike scripts**: the `spec_params` object of `action_translation.md` 13 (including `live_prune_below` and the solve-limit table), the prompt, template and token-cap pins (template and system-message sha256, tokenizer commit, caps from `tools/measure_tokens.py`, the preflop equity artifact sha) and the freeze-script hashes of the sibling specs. Every spec that earlier wrote "`models/registry.json`" for a pin or a measured cap now names `models/spec_params.json`.

## 7. Consolidated open questions

### 7.1 Decisions that belong to the plan owner

1. **Ratify the amendment to shared decision 5** (the integer draw `k`, section 2) before the Stage 0a freeze; the fallback if it is refused is `mix_res = 1000` (`hand_history_schema.md` 15.16b, `spot_schema_v1.md` 17.5, `prompt_template_v1.md` 13.2.5, `solverbot_mvp.md` 14.12a).
2. **Native NTFS for the live database, spool and archive** (`E:\projects\holdem-llm-bot\data`), against `PLAN.md` section 8 and review amendment 17; dataset files and snapshots are copied to WSL ext4 for training (`hand_history_schema.md` 8.2, 15.16a).
3. **The default human-facing build** (100bb with `m1r`, which has no 2.5x raise) against shared decisions 1 and 2, flop off-tree mapping under the `cache` policy, and preflop off-menu mapping for the whole MVP; due by the end of week 2 (`solverbot_mvp.md` 14.5, 14.3).
4. **Disclosure beyond decision 8**: the `summary_only` mode (stricter) and the `coach` mode (reveals reasoning after folds), the blocked duplicate leg gap of 7 days, and the exclusion of interleaved human duplicate from headline tables (`solverbot_mvp.md` 14.11).
5. **Non-inferiority margin and regression budgets**: whether a margin larger than 1 bb/100 (1.5 or 2.0) may be used, whether `m_cum` 3.0, `ev_cum` 1.5 and `m_info` 2.0 are acceptable, the reading of "95% lower bound" as one-sided 0.025, and the design choices listed in `eval_variance.md` 13.5, 13.11 and 13.12.
6. **Two-stage decode** (the harness inserts the draw after the model states its mix): changes the prompt contract of decision 5 and would cut gate cost by up to 8x (`eval_variance.md` 13.14); not assumed.
7. **GPU solver redirect and GTOpen**: shared decision 3 fixes the postflop-solver subprocess and menu `m1`; flop-root ranges or precomputes built from GTOpen exports (875 / 1,925 sizes, trimmed menus `var_H`, `var_I`, `v1g`) stay conditional on this decision and on the licence request (`oracle_api.md` 12.15, `spot_schema_v1.md` 17.19, `action_translation.md` 15.1 and 15.4, `solverbot_mvp.md` 14.15).
8. **Licence**: whether publishing labels produced by the AGPL-3.0 solver carries AGPL obligations (own rows are stamped `review` until answered), and licence handling of `hu-oracle` and the max-raises patch (`spot_schema_v1.md` 17.1, `oracle_api.md` 12.10).
9. **Judge model and budget** and the teacher provider (PLAN decision 4): with a zero budget the weaker no-judge gate of `faithfulness_checks.md` section 6 applies (`faithfulness_checks.md` 15.7).
10. **Play-only flop precompute of test and val classes**: with `heldout.assert_allowed` refusing them, the `cache` policy covers only the 1,418 train classes; whether a play-only cache that no dataset builder may read is allowed (`solverbot_mvp.md` 14.18).
11. **Claims at `solver=0` play time**: whether Tier B play may stop before the claims (about 1-1.5 s saved) (`prompt_template_v1.md` 13.2.2).

### 7.2 Decisions that two specs must still confirm

12. **Slumbot placeholder protocol**: `solverbot_mvp.md` names the `"????"` open mode as the adapter of record and `action_translation.md` 9.5 items 1-2 (concrete placeholders, state rebuild at each street) as the fallback; confirm that choice (`solverbot_mvp.md` 14.16).
13. **Writer grouping of the human audit**: `solverbot_mvp.md` 3.2 writes the human `post_hand` audit with `add_audit` while the hand is still `in_progress`; the `hh` owner must confirm that this call is allowed before `finish_hand` (`solverbot_mvp.md` 14.17).
14. **Menu choice**: `m1r` against `m1s` (T20 compares them, one is dropped) and which depth-specific entries are registered (`solverbot_mvp.md` 14.14, `hand_history_schema.md` 15.9, `oracle_api.md` 12.14 and T20).
15. **Preflop tokens and a limp node**: whether a limp node enters the preflop tree (the limp provider owns limps in v1) and the preflop token names (`action_translation.md` 15.2, `hand_history_schema.md` 15.2, `oracle_api.md` 12.5).
16. **Claims enumerations**: the writer's enums must be generated from the claim owner's JSON Schema rather than copied (`hand_history_schema.md` 15.13), and `prompt_template_v1.md` must expose the `PromptFacts` fields and import `quantise_mix` (`faithfulness_checks.md` 15.3).
17. **Metric names** of the seeded `eval_metrics` rows and the facts for more actions (`hand_history_schema.md` 15.14, 15.8); the AIVAT inputs table if the chosen estimator needs luck terms (15.4).
18. **External-opponent fields** each service really returns and whether each carries a usable hand id (`hand_history_schema.md` 15.5, `eval_variance.md` 13.2).
19. **Archive purge** design and encryption at rest, pseudonymisation of shared exports, tracker compatibility of the ps-text profile (`hand_history_schema.md` 15.11, 15.7, 15.6).
20. **Held-out and sampler follow-ups**: the `eval_variance.md` fields `reach_deal` and `hand_ref` that `spot_schema_v1.md` 11.3a assumes (X9), the retry of `m1s` in the oracle spec (X12), the off-tree frequency model `f_kind` (needs a human log), and a possible preflop holdout by `(line_family, hand class)` (`spot_schema_v1.md` 17.9, 17.11; `eval_variance.md` 13.12).

### 7.3 Questions that a measurement closes (see section 5)

21. Which flop policy passes the 30 s gate, and at which depth and target; the committed fallback is `cache` on 100bb `m1r` (`solverbot_mvp.md` 14.2, 14.3; `oracle_api.md` 9.3).
22. The `max_raises_per_street` default and mechanism, and the first measurement of `m1` itself (`oracle_api.md` 12.1).
23. The value of `live_prune_below`, the hero `floor`, `K_TOL`, `purify_min_freq`, quantisation bits and `cache_eps_l1` (`oracle_api.md` 12.4, 12.8, 12.11, 12.12).
24. Worker layout and RAM: one worker with 16 threads against two with 8, the estimate-versus-peak ratio and the bytes per hand at production range widths (`oracle_api.md` 12.9, `solverbot_mvp.md` 14.13).
25. Whether exact flop equity enumeration fits 200 ms at p95, or the fixed-seed `mc_N` is adopted for training rows and live prompts together; the preflop equity table build cost (`faithfulness_checks.md` 15.5, `prompt_template_v1.md` 13.2.12).
26. Token measurement with the real tokenizer (claims line length, 8-10 claims reliability at 4B, reliability of the `{cN|..}` wrappers), the serving stack on Windows without WSL, and whether 1% resolution is fine enough (`faithfulness_checks.md` 15.1, 15.2, 15.9; `prompt_template_v1.md` 13.2.3, 13.2.5).
27. Variance parameters: `sigma_delta_hand` of head-to-head CRN pairs, the divergence probability, batched LLM throughput, whether the sum-of-regrets conversion tracks simulated on-policy loss (`eval_variance.md` 13.4, 13.7, 13.8).
28. Dataset-side measurements: solve cost per accepted spot, rows per solve, coverage of every texture stratum by the planned solves, flop-root store size, board-set blocklist losses, the on-path reach threshold per line type (`spot_schema_v1.md` 17.6, 17.8, 17.15-17.18).
29. Translation measurements: S-FLOP-INS (flop insertion at 200bb and 100bb), range mixture below the smallest bet, snap tolerance, the cost of keeping the menu session during an insertion, the equivalence of P-mode and L-mode (`action_translation.md` 15.4-15.6, 15.13, 15.14; AT-12).
30. Slumbot facts: rate limits and terms, `baseline_winnings`, always-present `bot_hole_cards`, and server-side rejections of pre-validated actions (`solverbot_mvp.md` 14.9, `action_translation.md` 15.10).

### 7.4 Modelling questions that stay open inside one spec

- `oracle_api.md`: persistence of solved games (S-bincode), the `R_p(h)` realisation factor's expressiveness, whether `compute_mes_ev` after locking needs iterations, the flop precompute scope at 200bb, multi-threaded reproducibility (12.2, 12.6, 12.7, 12.13, 12.14).
- `spot_schema_v1.md`: canonical-only rendering against random isomorphic frames per epoch, the `ev_se_bb` per-row alternative to `row_tolerance_bb`, the held-out wall-cap size (17.4, 17.14, 17.18).
- `faithfulness_checks.md`: reward bonus for calibrated `est` claims, hugging-face trace conversion, where the truth blob lives for hidden-pair duplicate decisions (15.6, 15.10, 15.11).
- `solverbot_mvp.md`: public-range solving without removing the bot's cards, the scope of AIVAT-lite, role thresholds, the 25% go/no-go of the mapped-action share (14.7, 14.8, 14.10, 14.5).
- `prompt_template_v1.md`: bucket vocabulary for `[RANGES]`, summary variants, Stage 4 statistics, menu growth beyond four entries (13.2.6-13.2.10).

## 8. How this file was produced

The index paragraphs, the decisions and the resolution table restate the text of the eight specs after the v1.3 pass; the placeholder tables were built by scanning each file for the marker and grouping the hits by section, so a new `TBD-spike` added to a spec belongs in section 5 of this file. Section numbers quoted here are the section numbers of the specs at 2026-10-17.
