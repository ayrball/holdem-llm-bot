# Spec: Training-data row schema `spot_schema_v1`

Status: draft for the Stage 0a spec freeze (2026-10-16), revised after two rounds of spec review (every blocker and major finding of both rounds is folded in; deviations from the review documents are listed in 1.1). Owner of the file format: `data/` (writer) and `train/` (reader).
Companion specs (all in `docs/specs/`): `oracle_api.md` (solver protocol, `walk`, `carry`, menu presets, preflop CFR+ module), `prompt_template_v1.md` (how a row is rendered into text), `action_translation.md` (off-tree handling), `faithfulness_checks.md` (claims and verifier), `hand_history_schema.md`, `solverbot_mvp.md`, `eval_variance.md`.

Numbers marked **(TBD-spike)** are guesses to be replaced by the Stage 0a measurements. Everything else is a decision. Authority: `docs/PLAN-REVIEW.md` over `PLAN.md`.

Sources actually read for this spec (so the API names below can be trusted):

| Source | What was taken from it |
|---|---|
| `third_party/postflop-solver` at commit `9d1509fe5077d019825f833eed04b16d342dfda1` (HEAD of the local clone, dated 2023-10-01; confirm it is the pinned commit in the spike) | `src/card.rs` (card encoding `card_id = 4*rank + suit`, rank 2=0..A=12, suits c,d,h,s = 0..3; `card_pair_to_index`; suit isomorphism lives inside the solver and is invisible to callers), `src/game/interpreter.rs` (`apply_history`, `cache_normalized_weights`, `available_actions`, `strategy`, `expected_values`, `expected_values_detail` (the fold row is hard-set to 0.0), `equity`, `weights`, `normalized_weights` (documented as "the actual number of combinations", i.e. `weights[h]` times the sum of unblocked opponent weights, not a probability), `total_bet_amount`, `play`, `possible_cards`), `src/game/evaluation.rs` (terminal payoffs), `src/game/base.rs` (`private_cards`, `memory_usage`), `src/solver.rs` (`solve(...) -> f32` recomputes exploitability only when `(t+1) % 10 == 0` or at the iteration cap, and returns no iteration count) and `src/utility.rs` (`compute_exploitability`), `src/action_tree.rs` (`Action` derives `Ord`; `push_actions` lines 526-663 for how amounts are built, lines 665-690 for clamping and force-all-in, `merge_bet_actions` at line 1067), `src/bet_size.rs` (`bet_size_from_str`: `a` is accepted in both the bet and the raise list, `Nx` only in the raise list, `N%` pot-relative), `examples/basic.rs`; re-read for the second review: `action_tree.rs` lines 526-700 (`push_actions`, including the raise-specific implicit all-in test `max_amount <= prev_amount + round(pot * threshold)` and the `Additive` cap test `info.num_bets <= raise_cap`) and 1067-1100 (`merge_bet_actions` with its `EPS = 1e-12` factor) |
| PokerKit **0.7.7**, read from the local install `site-packages/pokerkit/`: `utilities.py`, `games.py` (`NoLimitTexasHoldem.create_state` signature), `state.py` (`State.deal_hole`, `deal_board`, `check_or_call`, `fold`, `complete_bet_or_raise_to`, `min_completion_betting_or_raising_to_amount`, `stacks`, `bets`, `total_pot_amount`, `actor_index`, `street_index`, `Automation`, `Mode`) | `Rank` values `A,2..9,T,J,Q,K`; `Suit` values `c,d,h,s`; `repr(Card)` is `f'{rank}{suit}'`. I also ran a heads-up hand through 0.7.7 to confirm the behaviours listed in section 4.7 |
| Hugging Face dataset card `jevonmao/postflop-solver-reasoning-traces-1m` | licence (cc-by-4.0), configs `raw`/`sharegpt`, raw fields, setup (20,000-chip stacks, blinds 50/100, SRP/3BP/4BP, flop/turn/river), caveats. I did not read any full `scenario` text, so the parse rules in section 10.4 are provisional |
| `docs/spike/RESULTS.md` (Stage 0a measurements, 2026-10-16) | 200 bb single-raised flop-root solves: 264-416 s on the two boards that converged to 0.5% pot (16 threads, 16-bit compression), 6-22 GB of tree memory; rainbow Ks7h2d, Qd9c4s and paired As5h5d did not converge inside a 480 s cap; at a 1% target rainbow Ks7h2d still took 584 s; turn-root solves 0.1-0.7 s wall and river-root solves about 0.1 s. These size the planner and the store budget (sections 9.0, 9.2). The spike's `v1` menu is the oracle's `m1t` (uncapped re-raises, `add_allin_threshold` 1.5, `oracle_api.md` 4.10), not `m1`, so every figure taken from it is a planning value (TBD-spike) until the `m1` matrix of `oracle_api.md` 9.3 has run. Its section 3 (GPU solves with another engine on reduced menus) is not used: the oracle of the shared decisions is the postflop-solver subprocess |
| Sibling specs (cross-checked, not external sources) | `oracle_api.md` (m1 tree object, `tree_hash`, 4.3 rule 4 raise cap and `patch_id`, `WalkSpec` with its default `street_quota` 0.4 / 0.35 / 0.25 and the `truncated_reason` values `max_nodes`, `quota`, `min_reach_mass`, and `carry`, all in 4.6, the client's `use_cache` option, EV `ev_gross`/`ev_net` in 2.4 and D8, 6.1 preflop tree and class order, 8.3 oracle suit frame), `prompt_template_v1.md` (`[SPEC]` and `[RNG]` line grammar 4.12, the `facts`/`read` builders of 5.1, the action JSON object of 5.2, `public_summary` builders of 5.4; as revised by the v1.3 cross-spec resolution it uses the five-line think layout and the `claims_v2` claims line of `faithfulness_checks.md` and prints EVs at two decimals), `faithfulness_checks.md` (blind-row rule D3, claims), `action_translation.md` (R6, `snapped`/`mapped`/`inserted`, the edge-case classes EC-01 to EC-06 behind `offtree.kind`, P0 "model state"), `hand_history_schema.md` (`hands.hand_id`, `actions.seq`) |

---

## 1. Purpose and shape

A **row** is one decision of one player in one game state, with the solver's answer for that exact hand. Rows are what the prompt builder renders and what SFT consumes. Rows are a *sampled materialisation* of a much larger **label store** that keeps every selected node and every hand of every solve (section 9). Both layers are defined here.

| Layer | Content | Format | Authority |
|---|---|---|---|
| Label store (per solve) | all selected nodes x all hands in range, per-action frequency and EV, reach, equity | `meta.json`, `nodes.jsonl.zst`, a fixed set of memory-mappable `.npy` arrays (section 9.2) | source of truth for labels |
| Rows | one (node, hero hand) with labels copied from the store plus RNG draw, dropout flag, provenance, split | JSON Lines, UTF-8, `\n` line ends, one object per line, canonical serialisation (section 2.9) | what training reads |
| Splits and blocklist | which flop classes are held out, hash blocklist, training board-set index | `splits/split_v1.json`, `splits/blocklist_v1.jsonl`, `splits/boardsets_train_v1.bin` | gate for every writer and reader |

Dataset directory layout:

```
datasets/<name>/
  manifest.json                    section 9.8: versions, counts, seeds, sampler and planner parameters, build drop counts, split and blocklist hashes, dataset_hash, agpl_review, publishable, parent_dataset
  rows/<split>/part-NNNN.jsonl.zst
  solves/<solve_hash>/meta.json
  solves/<solve_hash>/nodes.jsonl.zst
  solves/<solve_hash>/arrays/*.npy         ragged per-solve arrays (section 9.2)
  solves/<solve_hash>/handoff/<handoff_id>.npy   float32 [2,1326] absolute-reach root ranges of turn-root child solves (section 9.0), optional
  preflop/<pf_run_id>/table.json.zst       preflop CFR+ solution used by preflop rows; pf_run_id = "pfcfr_" + 12 hex of the table's own SHA-256 (sections 4.2, 9.8)
  splits/split_v1.json
  splits/blocklist_v1.jsonl
  splits/boardsets_train_v1.bin            sorted 16-byte board_set_hash values of every train and replay turn/river row of THIS dataset; the per-model union over the training registry is built from these files (section 11.4)
  menus/<bet_menu_hash>.json               verbatim copy of the oracle/menus.json entry (section 4.5)
```

**Row lifecycle (rows and stores are immutable).** A row file inside a dataset directory is never rewritten, and neither is a solve store: a more accurate re-solve of the same `solve_hash` is written to a *new* dataset directory with `meta.solve_rev` incremented (section 5.4), never over the old store. Enrichment (adding `reasoning.think`, `claims_verified`, teacher text) also writes a new dataset directory whose `manifest.parent_dataset` names the old one and whose rows keep the same `row_id`s. `dataset_hash` therefore changes only with a new directory. `manifest.publishable` is a boolean set only by the `build_publishable` step. It writes a *new* dataset directory (`parent_dataset` = its input) and refuses to run while any row of its input has `license.redistribution == "review"`, with one exception defined in 10.2: rows of own solves and own CFR+ are stamped `review` while `manifest.agpl_review == "pending"` (the v1 default; open question 1), and `build_publishable` accepts them only when the manifest of its input says `agpl_review == "cleared"`, in which case the new directory restamps them `ok`. Teacher rows stay `review` until their own terms review. T12 plants each case.

### 1.1 Declared deviations from PLAN-REVIEW and the shared decisions

These are choices of this spec that depart from, or sharpen beyond, the authoritative text. Each is justified where it is defined; this table lists them in one place with the trigger that reopens them. The cross-check pass copies this table into its report to the plan owner, so that PLAN-REVIEW and PLAN.md can be amended or the deviation reversed.

| Id | Deviation | Text it departs from | Defined in | Trigger to revisit |
|---|---|---|---|---|
| D-1 | The label is the inverse CDF over the **rounded integer mix** (`mix_res = 100`), not over the raw solver frequencies; an action below about 0.5% can never be a label (it stays in support, 6.1). Recorded as an amendment to shared decision 5 whose text is the R15 block of `faithfulness_checks.md`, quoted verbatim in 7.7 | shared decision 5 ("inverse-CDF of u over the solver frequencies") | 6.1, 7.7 | D5 report: mean total-variation distance above 0.5 point, or probability mass rounded to zero above 0.5% (both TBD-spike): raise `mix_res` to 1,000 with a `prompt_v` bump |
| D-2 | The first dataset uses 667 flop-root solves (mode A of 9.0), and at most 5,000 even for 300,000 rows, not a sampled 3-5k set | PLAN-REVIEW amendment 6 ("flops solved directly on a sampled 3-5k set") | 9.0, E9 | the spike's measured cost per accepted solve `T_f` below about 150 s, or a GPU flop engine adopted (PLAN.md owner decision 11): raise `n_f` toward 3,000, which only changes planner inputs |
| D-3 | `test_offtree` reports bb/decision only; its bb/100 is pending | shared decision 7 (bb/100 on all three held-out sets) | 11.3a | the first human or scripted-bot log that supplies the off-tree frequency model `f_kind` (X9) |
| D-4 | The `test_blueprint` and `test_onpolicy` estimands are restricted to the boards that solve within the held-out wall cap (non-converging boards are removed from the universe with a reported drop rate), and on-policy flop decisions are restricted to a fixed on-policy class universe | shared decision 7 (three held-out sets, on-policy EV loss) | 9.0b, 11.3a | drop rate above 10% in a stratum (raise the cap), or measured solve cost low enough to cover all test classes |
| D-5 | v1 datasets contain only the `m1` menu; the oracle's `m1s` memory fallback is never used for rows, so a flop that does not converge or does not fit memory is a dropped solve (a censored sample, reported) | PLAN-REVIEW amendment 5 (one menu v1) read with `oracle_api.md` 4.10 (`m1s` retry) | 3, 9.0b | dropped fraction above the gate of 9.0b rule 2 |

## 2. Conventions

1. Chips are integers. Blinds 50/100, no rake. Stack depth is a parameter (`stack_depth.chips`); the benchmark config is 20,000 (200 bb), the fallback dev config 10,000 (100 bb). Stacks reset every hand.
2. bb = chips / 100. All EVs and losses in rows are in bb, as floats.
3. Cards are two-character strings: rank in `23456789TJQKA`, suit in `cdhs` (same characters as PokerKit's `Rank`/`Suit` values and the solver's card strings). Rank index 0..12 for `2..A`, suit index 0..3 for `c,d,h,s`, `card_id = 4*rank + suit` (solver encoding).
4. Seats: `SB` is the button, acts first preflop and is in position (the solver's `ip`, player 1) postflop; `BB` acts first on every postflop street (the solver's `oop`, player 0).
5. **Combo index**: the 1,326 two-card combos are indexed by `card_pair_to_index(low_id, high_id) = low*(101-low)/2 + high - 1` with `low_id < high_id`. This is the solver's own ordering (`src/card.rs`) and is the ordering of every 1,326-vector in this spec.
6. "Hero" in a row means the player to act at that node. A solve produces rows for both seats.
7. Amounts in action names are **street totals** ("to" semantics): `bet:825` means the actor has 825 chips committed on this street after the action. `add` is the chips newly put in by the action. These are the same numbers as the solver's `Bet/Raise/AllIn(amount)` (street-local to-amounts, `oracle_api.md` F11), so no conversion is needed.
8. All hashes are lowercase hex. `H(prefix, fields)` = first 32 hex characters of SHA-256 over the UTF-8 bytes of `prefix + "\n" + "\n".join(fields)`, where `fields` is a list of strings. Every non-string value is rendered with `str(int(x))` (a boolean as `0` or `1`, so `comp=1`, never `comp=True`), and a field whose value is empty is **kept** with its key (an empty `history_str` gives the field `hist=`), never dropped; G1 and G6 pin the empty history and G13 pins a `solve_hash` with every field spelled out. `U64(label) = int.from_bytes(blake2b(label.encode("utf-8"), digest_size=8).digest(), "big")` (big-endian; every hash-derived integer draw in this spec goes through `U64`). `UNIF(prefix, fields) = int(H(prefix, fields), 16) / 16**32`, a float in `[0, 1)` (every hash-derived uniform draw of the sampler, section 9.5, goes through `UNIF`).
9. **Canonical serialisation** `canonical_dumps(row)` (the only way a row line is written, and the input of `dataset_hash`):
   - object keys appear in the order of the `key-order` block of section 4.0, at every nesting level; the free-form `a` sub-object of `reasoning.claims[]` keeps the key order fixed by the claims spec (`faithfulness_checks.md` 2.4); keys marked `?` in that block are omitted when absent (never `null`);
   - separators `(",", ":")`, `ensure_ascii=False`, no NaN/Infinity;
   - integers as integers; floats via `fmt(x, nd)` = the shortest round-trip decimal string of `x` (a `float32` read from a store array is first widened with `float(np.float32(v))`, then `repr`), rounded half away from zero to `nd` decimals (Python: `Decimal(repr(x)).quantize(..., ROUND_HALF_UP)`), written in positional notation (never an exponent), trailing zeros trimmed but at least one decimal kept, `-0.0` written `0.0`;
   - decimals `nd`: `freq` 6; `ev_bb`, `ev_best_bb`, `ev_mix_bb`, `ev_mix_loss_bb`, `ev_loss_bb`, `ev_baseline_bb`, `exploitability.chips` and `exploitability.bb` 4; `spr` 3; every other float 6 (`equity`, `row_tolerance_bb`, `pot_frac`, `target_pot_frac`, `drop_u`; `mult_prev` has its own 2-decimal definition in 4.3.2). Claim values `claims[].v` and the arguments in `claims[].a` are written as the claims spec defines them (`claims_v2`, `faithfulness_checks.md` 2.4): decimal literals such as `0.29` and `15.5` are **preserved verbatim** (the claims JSON is parsed with `parse_float=Decimal` and written back from the `Decimal` string, so `0.29` stays `0.29`, never `0.28999999999999998`); "no float in a claim" means no binary-float parsing, not no decimal point;
   - **significant-digit fields**: `node_mass`, `combo_reach`, `combo_count`, `combo_share`, `p_solve`, `p_runout`, `p_node`, `p_key`, `p_hand`, `inclusion_prob` and `reach_deal` are written with `fmt_sig(x, 9)` = 9 significant digits (`Decimal(repr(x)).quantize(Decimal(1).scaleb(adjusted - 8), ROUND_HALF_UP)`, with `adjusted` the exponent of the leading digit), positional notation, trailing zeros trimmed, at least one decimal kept. These values span 1e-1 to 1e-12 and a fixed decimal count destroys them (8 and 14 decimals keep 1-3 significant digits of a typical `inclusion_prob`). A value of exactly `0.0` is invalid for `inclusion_prob`, every `p_*` and `reach_deal`;
   - extra top-level keys (`x_` prefix, 4.0 rule 2) come after `reasoning`, sorted ascending by key; their values use these same rules, and a float in an `x_` key is written with `fmt(x, 6)` unless the schema says otherwise;
   - files are opened in binary mode and lines end with a single `\n` (text mode on Windows would write `\r\n` and silently change `dataset_hash`; T16 checks the bytes). All row, shard, store and array I/O goes through one module, `data/io.py` (`open_rows_write`, `open_rows_read`, `write_text_file` for text files such as `manifest.json`), which is the only place under `data/` allowed to call the builtin `open` or `Path.write_*` (T16).
10. **Rounding.** Every rounding in this spec is half away from zero. For non-negative `x`: `rhu(x) = floor(x) + (1 if x - floor(x) >= 0.5 else 0)` (Rust `f64::round` and the solver's `(pot*ratio).round()` agree with it; Python's built-in `round` is banker's rounding and must not be used). Integer percentages of chips use exact integer arithmetic: `pct_pot = (200*add + pot) // (2*pot)`.
11. Rows inside a shard are sorted by `row_id` (hex string ascending). Shard of a row = `int(row_id[:8], 16) % n_shards`, with `n_shards = ceil(N_rows / 50000)` fixed in `manifest.json`; the shard file is `rows/<split>/part-<shard:04d>.jsonl.zst`. `dataset_hash` = SHA-256 of the concatenated canonical row lines (each with its `\n`), sorted by `row_id`, computed on the uncompressed bytes.
12. **Derived values are computed from printed values, in one module.** Every derived field and every threshold test (`mix_pct`, `in_support`, `best_action`, `ev_best_bb`, `ev_loss_bb`, `ev_mix_bb`, `ev_mix_loss_bb`, `top_action`, the mixed flag, `reach_class`, `w_expl`, `label_weight`, `row_tolerance_bb`, `stratum`) is computed with `decimal.Decimal` at context precision 50 (`ROUND_HALF_UP` for every quantisation, square root by `Decimal.sqrt`) **from the printed strings of its inputs**, the strings `canonical_dumps` writes, never from the raw floats or `float32` values they came from. The functions live in `data/derive.py`, which the writer, the sampler and the validator all import. R9, R10, R18 and R19 compare a derived value with the stored one as **printed bytes**, with no tolerance; the only tolerances left are physical ones on primary quantities (`abs(sum(freq) - 1) <= 1e-4`, the `ev(fold)` plumbing check). The sampler reaches the printed inputs through the same formatter (`fmt(u16/65535, 6)` of a stored frequency, `fmt_sig(.., 9)` of `combo_reach`, ...) and only then decides; `top_action` and the equity quintile use the stored `uint16` integers (distinct integers print distinctly at six decimals, so the integer order equals the printed order), and every other float operation of the sampler is sequential Python `float64` (no numpy reductions, whose summation order differs between versions and machines). Without this rule a threshold test on a raw float (`max freq` of 0.849999 against 0.85, `combo_reach` 0.0199999 against 0.02) disagrees with the validator on about one row in 10^4 to 10^5, and `0.005 / pot_frac` recomputed from the printed 6-decimal `pot_frac` differs in the fifth decimal from the weight computed from the raw ratio.

## 3. Versioning

| Field | Example | Bump when | Consequence of a bump |
|---|---|---|---|
| `spot_schema_v` | `"1.0.0"` | MAJOR: a field is removed or changes meaning; MINOR: optional field added; PATCH: clarification | MAJOR invalidates readers; MINOR keeps old rows valid |
| `hash_v` | `"h1"` | any change to canonicalisation or to a hash input (sections 5.2-5.4). `h1` is not frozen until the spec freeze, so the definitions below replace the earlier drafts without a bump | all hashes, `row_id`, splits and the blocklist are rebuilt; labels are NOT re-solved |
| `prompt_template_v` | `"prompt_v1"` | any change to the rendered text | re-render and retrain; no re-solve. The row copy records the template under which `reasoning.think` was written (null when `reasoning.kind` is `none` or `hf`); after a bump programmatic think is regenerated and teacher think is re-verified or dropped, in a new dataset directory (section 1) |
| `bet_menu_v` | `"m1"` | any change to the menu (sizes, thresholds, raise rule, raise cap) | re-solve; old labels are not reusable |
| `solver_commit` | 40-hex | solver rebuild at a new commit | labels are invalidated unless a drift test (section 15, T15) passes |
| `solver_patch_id` | `"none"` | the solver build changes its patch (oracle `hello.patch_id` = blake2b-64 of `oracle/patches/0001-max-raises.patch`, `"none"` when unpatched) | same as `solver_commit`; the patch decides which raises exist, so it is part of `solve_hash` |
| `stack_depth` | `{"chips":20000,"bb":200}` | per dataset | separate cache keys and separate datasets; never mixed in one training run without the depth being visible in the prompt `[SPEC]` line |

The `[SPEC]` line of the prompt has the grammar of `prompt_template_v1.md` section 4.2: `^\[SPEC\] (prompt_v\d+) menu=(m\d+[sr]?) depth=(\d+) claims=(v\d+) solver=([01])$`, for example `[SPEC] prompt_v1 menu=m1 depth=200 claims=v2 solver=1`. The optional `s` names the memory-fallback variant `m1s` and the optional `r` the reduced human-facing variant `m1r` (`oracle_api.md` 4.10; `solverbot_mvp.md` 2 makes `m1r` at 100bb the committed Tier C default, so the line must be printable). **v1 dataset rows are produced only for `m1`** (a solve that the oracle answers with another menu's tree, as in its `m1s` retry, `oracle_api.md` 4.10, is dropped, 9.0b rule 3; the spike menu `m1t` never becomes a row). Which `(menu_id, depth)` pairs a model version was trained on is recorded in `models/spec_params.json` (`hand_history_schema.md` 11.4); a session whose configuration is unsupported by the Tier B model runs Tier C, so until a 100bb `m1r` dataset exists the Tier B benchmark and human configuration is 200bb `m1`. The first three captures must equal the row's `prompt_template_v`, `bet_menu_v` and `stack_depth.bb`; `solver=1` iff `dropout.solver_visible` (validator rule R3, test T14). `gold_only` (`hf_jevonmao`) rows are **never rendered by `prompt_v1`**: their `prompt_template_v` is null, `bet_menu_v` is `hf_unknown`, and they would be exported through a separate hf template that this spec does not define (section 10.4). The `[RNG]` line is `^\[RNG\] u=(\d\.\d\d)$` and its capture equals `rng.u_str` (section 7).

## 4. Row fields

### 4.0 Key order, nullability and the schema source of truth

The ordered keys of every object are given once, in this block (`?` marks the only omit-when-absent keys; everything else is always present, `null` where its table allows):

```key-order
row: spot_schema_v, hash_v, prompt_template_v, bet_menu_v, bet_menu_hash, solver_commit, solver_patch_id, stack_depth, blinds, row_id, ids, state, canon, node_ref, hand_ref, labels, rng, target, dropout, provenance, reach_deal, split, sampling, reasoning
stack_depth: chips, bb
ids: spot_hash, node_hash, board_hash, board_set_hash, flop_class, solve_hash, solve_rev, range_source, range_id
state: street, hero_seat, hero_hole, hero_class, board, stacks, pot, committed, to_call, spr, history, history_str, legal, opponent, offtree
state.stacks: hero, villain, effective
state.committed: hero, villain
state.history[]: street, actor, act, to, add, inserted?
state.legal[] fold, check: id, type
state.legal[] call: id, type, add
state.legal[] bet, allin facing no bet: id, type, to, add, pct_pot
state.legal[] raise, allin facing a bet: id, type, to, add, mult_prev
state.opponent: hands, vpip, pfr, fold_to_cbet, n_fold_to_cbet
state.offtree: kind, history_index, raw_action, nearest_menu_action, insert_policy
canon: perm, raw
canon.raw: hero_hole, board
node_ref postflop: solve_hash, node_id, node_path, frame_solve_to_row
node_ref preflop: pf_run_id, node_id
hand_ref: hand_uid, seq
labels: completeness, mix_res, actions, best_action, ev_best_bb, ev_mix_bb, ev_mix_loss_bb, ev_baseline_bb, tree_id, exploitability, node_mass, row_tolerance_bb, label_weight, combo_reach, combo_count, combo_share, reach_class, equity
labels.actions[]: id, freq, mix_pct, ev_bb, ev_loss_bb, in_support
labels.exploitability: chips, pot_frac, bb, target_pot_frac, iterations, root_pot
rng: mix_res, k, u_str, cum_pct, label_action
target: action, amount
dropout: p_blind, drop_u, solver_visible
provenance: label_source, state_source, range_mode, reasoning_source, generator, teacher, parent_row_id, upstream, license, allowed_use
provenance.generator: git, run_id, cfr_commit?, dataset_seed, sampler_seed
provenance.teacher: model, prompt_id, cost_usd?, told_label_action
provenance.upstream: dataset, ex_idx, license, attribution
provenance.license: id, redistribution, note
split: name, set_version, split_v, model_version
sampling: stratum, p_solve, p_runout, p_node, p_key, p_hand, inclusion_prob, sample_epoch, sampler_seed
reasoning: kind, template_id, think, public_summary, claims, claims_schema_v, claims_verified, verifier_v
reasoning.claims[]: id, t, src, a, v
```

Rules: (1) the only optional keys are exactly those marked `?` in the block plus the type-specific keys of legal entries (4.3.2); an optional key is **omitted** when it does not apply, never written as `null` (this decides the canonical bytes, so it decides the pinned SHA of T16); `generator.cfr_commit` is present (null allowed) only for `own_preflop_cfr` rows. (2) Extra keys are allowed only at the top level and only with the prefix `x_` (position and formatting: 2.9). (3) "Req" in the tables below means required and non-null in every row; "Full" means non-null when `labels.completeness == "full"` and `null` for `gold_only` rows.

**Source of truth.** `data/schema/spot_row.schema.json` (JSON Schema 2020-12, hand-maintained) is the machine-readable authority for types, enums and nullability, and `data/schema/key_order.json` for key order. The tables of section 4 are explanatory text; the `key-order` block above is machine-checked against `key_order.json` by T1 (the check parses this fenced block out of the committed spec). R1 is the schema plus the key-order and optional-key checks.

### 4.1 Identifiers and versions

| Field | Type | Req | Meaning |
|---|---|---|---|
| `spot_schema_v` | string | yes | section 3 |
| `hash_v` | string | yes | section 3 |
| `prompt_template_v` | string or null | yes | section 3; null iff `reasoning.kind` is `none` or `hf` |
| `bet_menu_v` | string | yes | menu name, e.g. `m1`; `hf_unknown` for `hf_jevonmao` rows |
| `bet_menu_hash` | string(12) | yes | first 12 hex of `tree_hash(menu entry)` (section 4.5); `000000000000` for `hf_unknown` |
| `solver_commit` | string(40) or null | yes | null for `hf_jevonmao` rows and for preflop rows (own CFR+ has `cfr_commit` in `provenance.generator`) |
| `solver_patch_id` | string or null | yes | the oracle's `patch_id` string verbatim (`"none"` for an unpatched build); null exactly when `solver_commit` is null |
| `stack_depth` | `{chips:int, bb:int}` | yes | |
| `blinds` | `[50,100]` | yes | |
| `row_id` | string(32) | yes | `H("row1", [spot_hash, label_source, solve_hash or "-", str(solve_rev or 0), str(sample_epoch), hand_key])` with `hand_key = "-"` when `hand_ref` is null and `"<hand_uid>:<seq>"` otherwise, so that two visits of the same state in different hands are different rows (preflop rows: `solve_hash` is `"-"`, `solve_rev` is `"0"` and `sample_epoch` is `"0"`; gold-only rows: `solve_hash` `"-"`, `solve_rev` `"0"`, `sample_epoch` `"0"`). `row_id` is the unique row key; `spot_hash` is not (D2) |

### 4.2 `ids` (hashes and group keys; definitions in section 5)

| Field | Type | Meaning |
|---|---|---|
| `ids.spot_hash` | string(32) | identity of the labelled decision: depth, menu, tree, range identity, seat, history and the joint (board + hero hole) suit-canonical string. Two rows with the same `spot_hash` carry the same label up to solver noise |
| `ids.node_hash` | string(32) | the same without hero's hand (the "node cluster" key used by Stage 3) |
| `ids.board_hash` | string(32) | hash of the canonical *ordered* board known at the node (flop set, turn, river) |
| `ids.board_set_hash` | string(32) or null | hash of the canonical *unordered* set of all board cards (5.2 rule 6); null preflop. Equal for a 4-card board `K94 + T` and `KT9 + 4`; this is the leakage key of section 11 |
| `ids.flop_class` | string | canonical flop string (one of 1,755 classes) or `"PRE"` for preflop rows; the split and blocklist unit |
| `ids.solve_hash` | string(32) or null | dataset-layer key of the solve that produced the labels (section 5.4); null for preflop and gold-only rows |
| `ids.solve_rev` | int or null | revision of the solve store (0 for the first solve of that `solve_hash`; a better re-solve in a derived dataset is `+1`); null for preflop and gold-only rows |
| `ids.range_source` | string | family of the root ranges: `<pf_run_id>` (the plain ranges of one preflop solution; `pf_run_id` = `"pfcfr_"` + the first 12 hex of the SHA-256 of the decompressed `table.json` with its own `pf_run_id` value blanked, 9.8, so a re-run of the preflop CFR+ with more iterations, another leaf model or another menu has a new id; for preflop rows `ids.range_source == node_ref.pf_run_id`), `solve:<parent solve_hash[:12]>` (turn-root hand-off, 9.0), `trk:<run_id>` (tracker ranges of on-policy play, 6.5), `hf_unknown` |
| `ids.range_id` | string | the full range identity hashed into `spot_hash`: `<range_source>:<range_mode>:<rrh>` with `range_mode` `exact` or `floored` (`-` for `hf_unknown`) and `rrh` = first 12 hex of `root_range_hash` for every solve whose root ranges are not the plain preflop-solution ranges (hand-off, tracker, floored), else `-`. Examples: `pfcfr_e8459b6f2e66:exact:-`, `trk:run-0007:floored:3f9a1c2b7d10`, `hf_unknown:-:-`. A preflop re-run changes `pf_run_id` and therefore `range_id`, `spot_hash`, `node_hash` and every dependent `solve_hash`: the solves built on the old table stay valid under their own ids but are not reusable for a dataset on the new table |

Note: `oracle_api.md` calls its solve cache key `spot_hash` too. That is a different object (a hash of the solve request). This spec's `ids.spot_hash` is a decision identity; the oracle's key is stored as `oracle_spot_hash` in `meta.json` (section 9.2).

### 4.3 `state` (the full game state; everything the prompt builder needs)

| Field | Type | Meaning / constraint |
|---|---|---|
| `street` | `"preflop"\|"flop"\|"turn"\|"river"` | |
| `hero_seat` | `"SB"\|"BB"` | seat of the player to act |
| `hero_hole` | `[card,card]` | canonical frame, sorted rank desc then suit asc |
| `hero_class` | string | 169-class name, e.g. `AQo`, `77`, `T9s` |
| `board` | `[card]` (0, 3, 4 or 5) | canonical frame; flop sorted rank desc then suit asc, then turn, then river |
| `stacks` | `{hero:int, villain:int, effective:int}` | chips behind at the node; `effective = min(hero, villain)` |
| `pot` | int | chips in the middle including blinds and the current street's bets |
| `committed` | `{hero:int, villain:int}` | chips each player has put in over the whole hand |
| `to_call` | int | chips hero must add to call (0 when checking is legal) |
| `spr` | float | `effective / pot`, 3 decimals |
| `history` | list of history entries | section 4.3.1 |
| `history_str` | string | compact suit-free action string, section 5.3; hashed |
| `legal` | list of legal entries | section 4.3.2, in LEGAL order |
| `opponent` | object or null | null for solver-sourced rows (equilibrium opponent). Reserved for scripted-bot/human sessions: `{hands:int, vpip:float, pfr:float, fold_to_cbet:float, n_fold_to_cbet:int}` |
| `offtree` | object or null | non-null only for off-tree rows, section 4.3.3 |

#### 4.3.1 History entry

`{"street":"preflop|flop|turn|river","actor":"SB|BB","act":"post|fold|check|call|bet|raise|allin","to":int,"add":int,"inserted":true?}`

Blinds are the first two entries (`act:"post"`, `to`=`add`=50 for SB, 100 for BB). `to` is **always the actor's street total after the action**, `add` the chips put in by it. Hence: a postflop check has `to = 0`; the BB's preflop option check has `to = 100` (its street total is already 100) and `add = 0`; a fold keeps the actor's current street total as `to` (0 postflop, the blind or raise amount preflop) with `add = 0`; a call has `to` equal to the opponent's street total. `inserted: true` (key omitted otherwise) marks the one entry whose size is a real off-tree size inserted into the tree (section 4.3.3). Dealt cards are not history entries (they are in `board`).

#### 4.3.2 Legal entry (LEGAL order)

LEGAL order is: `fold`, `check` or `call`, then bets/raises ascending by `to`, then `allin` last. It is the action order of the solver (`Action` derives `Ord`; `push_actions` sorts) and equals the action list of the solve tree at this node (not every PokerKit-legal amount); bets whose size would equal the stack are merged into `allin` (derivation in section 4.6).

`id` is `fold`, `check`, `call`, `bet:<to>`, `raise:<to>`, `allin:<to>`, unique within the row; `type` is `fold|check|call|bet|raise|allin`. The keys of an entry depend on its kind and are exactly these, in this order (nested optional keys are omitted, not null):

| Entry | Keys | Notes |
|---|---|---|
| `fold`, `check` | `id`, `type` | no `to`, no `add` |
| `call` | `id`, `type`, `add` | `add = to_call`; no `to` |
| `bet`, and `allin` when no bet is outstanding | `id`, `type`, `to`, `add`, `pct_pot` | `add = to`; `pct_pot = (200*add + pot) // (2*pot)` with `pot = state.pot` (an all-in opening bet included) |
| `raise`, and `allin` when a bet is outstanding | `id`, `type`, `to`, `add`, `mult_prev` | `add = to - T_hero`; `mult_prev = to / (opponent's street total)`, 2 decimals, half away from zero (preflop the blind counts as the first bet: an open to 250 is 2.5); no `pct_pot` |

Example: `{"id":"bet:825","type":"bet","to":825,"add":825,"pct_pot":66}`; `{"id":"raise:413","type":"raise","to":413,"add":413,"mult_prev":2.5}` for hero facing a flop bet of 165 with nothing of its own in (2.5 x 165 = 412.5 rounds half up to 413; `mult_prev = 413/165 = 2.503`, written 2.5). For a bet or raise, `add = to - T_hero` where `T_hero` is hero's street total before the action (0 for a first bet).

#### 4.3.3 `offtree` object

`{"kind":"limp|min_raise|small_bet|nonmenu_bet|overbet|donk|other","history_index":int,"raw_action":"bet:480","nearest_menu_action":"bet:375","insert_policy":"live_tree|snapped|nearest_node"}`

- `history_index` is the index into `state.history` of the off-tree action (the opponent's earlier action; hero's own legal list never contains an inserted action). That history entry carries `inserted: true` iff `insert_policy == "live_tree"`.
- `raw_action` and `nearest_menu_action` use the **action-id grammar** of 4.3.2 (not the `history_str` tokens). `raw_action` is the action as played; `nearest_menu_action` is null when no menu node exists (a limp).
- `insert_policy` (names follow `action_translation.md`): `live_tree` = the real size was inserted into the live tree and the labels come from a re-solve from the real pot (the normal case; `labels.tree_id` differs from `bet_menu_hash`); `snapped` = the real size is within the snap tolerance of a menu size and the labels are those of the menu node (`tree_id == bet_menu_hash`); `nearest_node` = the fallback mapping of a cached lookup (`tree_id == bet_menu_hash`). `nearest_node` rows are not training labels (`label_weight = 0`, `allowed_use = ["eval"]`) and never enter `test_offtree`, per `action_translation.md` R6.
- **What `state` records (one rule for all three policies).** `state` is the **model state**, the state the labels were computed on (`action_translation.md` P0: after a `snapped` or `mapped` action the model quantities replace the raw ones). For `live_tree` the model state is the real state: the history entry of the inserted action carries the real size and `inserted: true`, and pot, stacks, `to_call`, `spr`, `committed`, `legal` and `history_str` follow from it. For `snapped` and `nearest_node` the history entry of the off-tree action carries the **menu** size named by `nearest_menu_action` (an ordinary entry, not flagged `inserted`), and pot, stacks, `to_call`, `spr`, `committed`, `legal` and `history_str` are recomputed from that mapped history; hence R5 (chip conservation), R6 (PokerKit replay of the mapped history), R7 and R7b hold **unchanged** for all three policies, and the real action survives only in `offtree.raw_action`. The model state persists: every later decision of the same hand is a row of the model state, not of the raw chips (the raw chips are in the hand history, reached through `hand_ref`). For `snapped` and `nearest_node`, `raw_action` differs from the id of the history entry at `history_index`; for `live_tree` it equals it (R20). T1 carries one fixture row per policy.
- Preflop off-tree rows (limp, odd open size) use the preflop re-solve of `action_translation.md` when it is enabled (`label_source = own_preflop_cfr`, `insert_policy = live_tree`, `tree_id` from the inserted preflop tree, `flop_class = "PRE"`); otherwise they are `nearest_node`. Their legal lists follow 4.5 rule 6.

**`kind` classifier.** The thresholds belong to `action_translation.md` (edge-case classes EC-01 to EC-06 and its flag-to-kind mapping); this table only fixes the precedence, so that every off-tree action has exactly one kind. `smallest` and `largest` are the smallest and largest non-all-in bet or raise `to` of the node's tree (the menu sizes).

| Precedence | `kind` | Condition on the real action |
|---|---|---|
| 1 | `limp` | preflop, the SB calls at the root (EC-01) |
| 2 | `min_raise` | preflop raise whose `to` is below the first menu raise (EC-02) |
| 3 | `donk` | postflop bet by the BB into the previous aggressor of the preceding street, any size class (`action_translation.md` maps `donk` to this) |
| 4 | `small_bet` | postflop bet or raise below `smallest`, down to the minimum bet (EC-04, flag `sub_menu`) |
| 5 | `overbet` | postflop bet or raise above `largest` and below all-in (EC-06) |
| 6 | `nonmenu_bet` | postflop size strictly between two adjacent menu sizes (EC-05, flag `between_menu`) |
| 7 | `other` | anything else, for example a preflop raise of a non-menu size above the first menu raise (EC-03, no flag in `action_translation.md`) or a short all-in (EC-09) |

The synthetic generator of `test_offtree` draws a size as `U[0.5, 1.6] x` the nearest menu size **(TBD-spike)**, redraws a size that equals a menu size, is illegal, or reaches all-in (those actions are on-tree), and classifies the drawn size with this table. T28 asserts that the table is total and that every synthetic off-tree row gets exactly one kind.

### 4.4 `canon`, `node_ref` and `hand_ref`

| Field | Type | Meaning |
|---|---|---|
| `canon.perm` | string(4) | the new suit letter for old suits `c,d,h,s` in that order (position = old suit, letter = new suit). `"hsdc"` means c->h, d->s, h->d, s->c. Maps the *source frame* to the row frame (section 5.1) |
| `canon.raw` | object or null | `{hero_hole, board}` in the raw frame, for live-play rows (human, selfplay, scripted) where a raw frame exists; **null for store-derived rows**, whose source frame is the solve frame |
| `node_ref` | object or null | null for `hf_jevonmao` rows. Postflop: `{solve_hash, node_id:int, node_path:[int], frame_solve_to_row:"cdhs"}`. Preflop: `{pf_run_id:string, node_id:int}` with `pf_run_id == ids.range_source` |
| `node_ref.node_path` | `[int]` | the solver's `history()` format: action indices, with chance nodes recorded as the dealt card id, in the solve frame |
| `node_ref.frame_solve_to_row` | string(4) | suit permutation taking the solve frame to the row frame (position = solve-frame suit, letter = row-frame suit); apply it to combo indices to read any 1,326-vector of the store (section 5.5). For store-derived rows it equals `canon.perm`. For live-play rows it is defined by `fsr[perm_solve[s]] = perm_row[s]` for each raw suit `s`, where `perm_solve` is `meta.solve_perm` (raw to solve frame) and `perm_row = canon.perm` (raw to row frame); golden vector G12 pins it |
| `hand_ref` | object or null | link to the logged hand: `{hand_uid:string, seq:int}` = `hands.hand_uid` (`<session_uid>-h<hand_no>`, stable across rebuilds of the hand database, `hand_history_schema.md` 3.5; it is neither the surrogate `hand_id` nor the numeric text-export reference that file also calls `hand_ref`) and the `actions.seq` of this decision. **Required (non-null)** for `state_source` in `selfplay`, `scripted`, `human`; null for `blueprint`, `hf_import` and preflop-table rows; for `offtree_synth` non-null only when the off-tree action came from a logged hand. The join `(hand_id, seq)` gives the action the evaluated agent actually played, which `eval/` needs for the loss of its own action and for the hand count of bb/100 (11.3a) |

### 4.5 Bet menu: single source of truth `oracle/menus.json`

The menu is data, not code. **`oracle/menus.json` is the single source of truth**; `datasets/<name>/menus/<bet_menu_hash>.json` is a byte-for-byte copy of its `m1` entry and R3 compares the copy's hash with the row. The entry form is:

```json
{"id":"m1",
 "preflop":{"open_to":250,"three_bet_to":900,"four_bet_to":2100,"allin":true,"limp":false,"collapse_allin_pct_stack":40},
 "tree":{"menu_id":"m1",
  "flop": {"oop":{"bet":"33%,75%,a","raise":"2.5x,a"},"ip":{"bet":"33%,75%,a","raise":"2.5x,a"}},
  "turn": {"oop":{"bet":"66%,a","raise":"2.5x,a"},"ip":{"bet":"66%,a","raise":"2.5x,a"}},
  "river":{"oop":{"bet":"50%,100%,a","raise":"2.5x,a"},"ip":{"bet":"50%,100%,a","raise":"2.5x,a"}},
  "turn_donk":null,"river_donk":null,
  "add_allin_threshold_pm":0,"force_allin_threshold_pm":150,"merging_threshold_pm":100,
  "max_raises_per_street":2,"add_lines":[],"remove_lines":[]}}
```

Rules:

1. `entry.tree` is the `tree` object of an `oracle_api.md` `solve` request (section 4.3), except that the three thresholds are stored as **integer permille** (`*_pm`) so the hashed JSON contains no floats; the oracle client converts them to the `f64` fields by dividing by 1000. `m1` therefore equals the oracle's preset: flop {33%, 75%}, turn {66%}, river {50%, 100%}, raise 2.5x, all-in on every street (`a` in both lists, so `add_allin_threshold` is 0; a bet list is used only where no bet is outstanding and a raise list only where one is, so the two `a` tokens never meet at one node, and a `Bet`/`Raise` clamped or forced to `AllIn` collapses with the explicit `a` through `actions.dedup()`), `force_allin_threshold` 0.15, `merging_threshold` 0.1, `max_raises_per_street` 2 (cap semantics: the number of non-all-in `Raise` actions after the opening bet, `oracle_api.md` 4.3 rule 4, section 4.6 step 5 here), `turn_donk`/`river_donk` null (= OOP uses its normal bet sizes, because `push_actions` takes the donk branch only when donk sizes are `Some`). Preflop sizes 250 / 900 / 2,100 are the oracle's placeholders. **(TBD-spike: 3-bet 900, 4-bet 2,100, `collapse_allin_pct_stack` 40 (a guess: a preflop raise that commits at least 40% of the starting stack is treated as the jam), `max_raises_per_street` 1/2/3, merge and force thresholds.)**
2. Hashing: `CJ(x)` = `json.dumps(x, sort_keys=True, separators=(",",":"))` on a float-free object; `tree_hash(x) = blake2b(CJ(x).encode(), digest_size=16).hexdigest()` (the function of `oracle_api.md` section 4.10). `bet_menu_hash = tree_hash(entry)[:12]` where `entry` is the whole entry above (so a preflop size change changes the hash). The oracle's own `tree_hash` of a request is `tree_hash(entry.tree)` (32 hex) and is recorded as `oracle_tree_hash` in `meta.json`.
3. For the entry above: `tree_hash(entry) = 6318193ecfbd55c837bf544fe75aa766`, so **`bet_menu_hash = 6318193ecfbd`** (an opaque literal in the golden vectors, 5.6) and `oracle_tree_hash = a1d29410a96233972a76453499ad3a3b`. A cross-spec test (T18) makes both specs compute these two values from the same file. Any change of `m1` changes both and requires regenerating section 5.6 and the example.
4. Mapping to the solver (confirmed in the pinned source): the bet-size string syntax is `"33%, 75%, a"` for bets and `"2.5x, a"` for raises (`BetSizeOptions::try_from((bets, raises))`; `bet_size_from_str` accepts `a`/`A` in both lists, `Nx` only for raises, `N%` for both). `Bet/Raise/AllIn` amounts are street-local totals; see 4.6 for how they are computed.
5. Preflop legal lists come from the preflop tree of `oracle_api.md` section 6.1: SB root = `fold`, `raise:250`, `allin:<D>`; BB vs open = `fold`, `call`, `raise:900`, `allin`; SB vs 3-bet = `fold`, `call`, `raise:2100`, `allin`; BB vs 4-bet = `fold`, `call`, `allin`; vs a jam = `fold`, `call`. Limps are not in the tree (`preflop.limp:false`); a raise whose `to` is at least `collapse_allin_pct_stack` percent of `stack_depth.chips` is replaced by `allin`.
6. **Preflop off-tree legal lists** (R7 for preflop rows after a limp or an odd-sized raise; there is no tree to port). Let `k` be the number of voluntary raises already on the preflop street (a limp counts 0, an open 1, a 3-bet 2, a 4-bet 3), `z` the faced street total and `z0` the previous aggressive street total (100, the blind, when `k <= 1`). The list is `fold` (omitted when hero can check), `call` (named `check` for the BB option after a limp), one raise candidate, then `allin`. The raise candidate is the next menu size of level `k` (`[250, 900, 2100][k]`, none for `k >= 3`) clamped up to `min_raise_to = z + max(z - z0, 100)`. A candidate whose `to` is at least `collapse_allin_pct_stack` percent of `stack_depth.chips` (the hand-start depth, not the remaining stack) is replaced by `allin`; duplicates collapse. After a limp (`k = 0`, `z = z0 = 100`) the BB's list is `check`, `raise:250`, `allin`. Example: after an inserted open to 480 (`k = 1`, `min_raise_to = 480 + 380 = 860`) the BB's list is `fold`, `call`, `raise:900`, `allin`. This rule is deliberately simple (TBD-spike); `action_translation.md` 8.5 owns the preflop re-solve and may refine the tree, in which case its tree wins and R7 follows it.
7. **One menu per dataset.** A v1 dataset directory holds exactly one `menus/<bet_menu_hash>.json` (`m1`), and the manifest carries the single `bet_menu_v` / `bet_menu_hash` that R3 checks for every row. The oracle's `m1s` retry (`oracle_api.md` 4.10) is disabled for dataset builds (cross-spec item X12); if a response nevertheless reports another tree identity, the data layer drops the solve with reason `menu_fallback` (9.0b rule 3), so no row of another menu can enter a v1 dataset. A later `m1s` dataset needs its own directory and its own `bet_menu_hash`.

### 4.6 Legal-action derivation `legal_from_tree` (a port of `push_actions`)

R7 does not accept "derivable within 1 chip". The postflop legal list of a node is the output of `legal_from_tree(menu, node)`, a stateless Python port of the `PostFlopGame` tree builder (`action_tree.rs` `push_actions`, lines 526-690, and `merge_bet_actions`, line 1067; both re-read for this revision). Inputs: `prev` = the opponent's street total (0 when no bet is outstanding); `to_call = T_opp - T_hero`; `base = state.pot + to_call` (the solver's `pot`: the pot after hero's call); `max_to = T_hero + S_hero` (all-in street total); `min_to = clamp(prev + to_call, 1, max_to)`; `num_bets` = the number of bet, raise and all-in actions already made on this street (the opening bet counts; the solver's `BuildTreeInfo.num_bets`, reset on every new street); `thr_add`, `thr_force`, `m` = the three menu thresholds divided by 1000.

1. **Candidates.**
   - No bet outstanding: `check`, then for every size of the `bet` list: `N%` gives `Bet(rhu(base * (N/100.0)))` (`N/100.0` as an IEEE double divide, then `rhu`); `a` gives `AllIn(max_to)`; plus an implicit extra `AllIn(max_to)` iff `max_to <= rhu(base * thr_add)`.
   - Bet outstanding: `fold`, `call`, and, unless the opponent is all-in, for every size of the `raise` list: `Nx` gives `Raise(rhu(prev * N))`; `a` gives `AllIn(max_to)`; plus an implicit extra `AllIn(max_to)` iff `max_to <= prev + rhu(base * thr_add)`. This is the raise form (`max_amount <= prev_amount + round(pot * threshold)` in the source); the bet form above has no `prev` term. For `m1`, `thr_add = 0` and neither form fires; for `m1t` (`thr_add` 1.5) both matter and the port must reproduce them.
   - The raise cap of step 5 acts here, at candidate generation.
2. **Clamp and force all-in.** For every `Bet`/`Raise` of amount `x`: `c = clamp(x, min_to, max_to)`; if `max_to <= c + rhu((base + 2*(c - prev)) * thr_force)` the action becomes `AllIn(max_to)`, otherwise it keeps `c`.
3. **Sort and dedup.** Sort by `Fold < Check < Call < Bet(x) < Raise(x) < AllIn(x)` and drop duplicates.
4. **Merge near sizes** (`merge_bet_actions(actions, pot = base, offset = prev, m)`). Scan from the largest amount; the largest is always kept; keep a smaller amount `x` only if `(x - prev)/base < ((cur - prev)/base - m) / (1 + m) * (1 - 1e-12)`, with `cur` the last kept amount. The `1 - 1e-12` factor is the source's `EPS`; it only matters on exact ties, which `N%` sizes can produce, so the port must include it. Fold, check and call pass through; `AllIn` is an ordinary amount here.
5. **Raise cap.** With `cap = max_raises_per_street` (`-1` = none): if `cap >= 0` and `num_bets > cap`, step 1 produces **no non-all-in `Raise`** (the explicit `a` and the implicit all-in remain). Equivalently, a non-all-in `Raise` exists only while the number of `Raise` actions already made on the street, **excluding the opening bet**, is below `cap`. Cap 2 therefore allows O, R, R (opening bet and two raises) and then only fold, call and all-in, exactly as `oracle_api.md` 4.3 rule 4 (its patch `0001-max-raises.patch` tests `num_bets > max_raises` inside `push_actions`, so the cap acts before clamp, dedup and merge, as here). The oracle's fallback mechanism (pruning with `remove_action`) is equivalent for menus with a single non-all-in raise size (`m1`); T17 differential-tests whichever mechanism is built, and the build is identified by `solver_patch_id`.
6. **Emit** the ids; entry keys per type are those of 4.3.2.

**After an inserted real size.** The legal list at a node after an inserted action of street total `z` is the same derivation with `prev = z`, `num_bets` counting the inserted action, and the force-all-in clamp applied to the next raise candidates. `add_lines` and `remove_lines` are not part of the per-node function: they only decide which nodes exist, and the inserted subtree is built by the same `push_actions` (so it obeys the cap, `oracle_api.md` 4.3 rules 4-5). A `Bet`/`Raise` equal to `max_to` is rewritten to `allin` by the library itself.

`legal_from_tree` is a **conformance oracle**, not a source of truth for live play: ids and amounts used at serving time always come from the oracle's `available_actions`. T17 differential-tests the port against the Rust tree on 100k random nodes.

### 4.7 PokerKit adapter (R6, T2)

Pinned library: `pokerkit==0.7.7`. The adapter replays a row's `history` and compares the end state. The replay adapter builds its states through the **one engine factory `ef1` of `hand_history_schema.md` 3.6** (cross-spec resolution v1.3; the earlier `Mode.CASH_GAME` / `CARD_BURNING` / `HOLE_CARDS_SHOWING_OR_MUCKING` tuple of this section is withdrawn). Behaviours below were checked by running 0.7.7:

```python
from pokerkit import Automation, NoLimitTexasHoldem, Mode
AUTO = (Automation.ANTE_POSTING, Automation.BET_COLLECTION, Automation.BLIND_OR_STRADDLE_POSTING,
        Automation.HAND_KILLING, Automation.CHIPS_PUSHING, Automation.CHIPS_PULLING)
state = NoLimitTexasHoldem.create_state(AUTO, True, 0, (50, 100), 100, (D, D), 2, mode=Mode.TOURNAMENT)
#                                 automations, ante_trimming_status, raw_antes, blinds, min_bet, stacks, players
# explicit state.burn_card("??") before every state.deal_board(...); no CARD_BURNING; RUNOUT_COUNT_SELECTION optional (inert heads-up)
```

| Fact (0.7.7) | Adapter rule |
|---|---|
| Player index 0 is the BB (posts 100), index 1 is the SB (posts 50); `stacks == [D-100, D-50]`, `bets == [100, 50]`, `total_pot_amount == 150` after creation | `idx(BB)=0`, `idx(SB)=1` |
| `deal_hole(cards)` gives the cards to the lowest-index player still waiting | deal index 0 (BB) first, then index 1 (SB); the unknown opponent holds two dummy cards disjoint from hero and board |
| SB acts first preflop (`actor_index == 1`); BB acts first on every postflop street | check `actor_index` against `history[i].actor` before each step |
| When a betting round closes `actor_index` is `None` until `deal_board(cards)` is called (burning is **not** automated under `ef1`) | call `state.burn_card("??")` and then `deal_board(cards)` for the flop (3 cards), turn and river from the row's board in the *replay frame*; a replay stops at the node, so it never reaches a showdown (a replay that did would run `while state.can_show_or_muck_hole_cards(): state.show_or_muck_hole_cards(True)` as `ef1` prescribes) |
| `fold()`; `check_or_call()` (returns a `CheckingOrCalling` operation object, not an int: the chips put in are its `.amount`, confirmed by running 0.7.7); `complete_bet_or_raise_to(to)` takes the street total | `fold` -> `fold()`; `check`/`call` -> `op = state.check_or_call()` and assert `op.amount == add`; `bet`/`raise`/`allin` -> `complete_bet_or_raise_to(to)` after asserting `can_complete_bet_or_raise_to(to)`; `min_completion_betting_or_raising_to_amount` is clamped to `stack + bet`, so a short all-in is accepted |
| After a fold the pot is pushed (`total_pot_amount == 0`) | replay ends at the node, so rows never contain a fold as last entry |

End-state assertions of R6: `stacks`, `bets`, `total_pot_amount` (plus collected bets), `street_index` and `actor_index == idx(hero_seat)` equal the row's `stacks`, `to_call` (= max(bets) - bets[hero]), `pot` and `street`. A hand-built vector set (heads-up, both depths: open/call/check-check; 3-bet/4-bet/jam/call; BB option check; fold) passes before T2 runs on random play.

## 5. Canonicalisation and hashes

### 5.1 Why and what is relabelled

Poker is invariant under any permutation of the four suits applied to *all* cards (board, hole cards, ranges, strategies). The **row frame** is the suit relabelling that makes the cards of the node as small as possible in a fixed order, so that two states that differ only by suit names have identical rows, prompts and hashes. Relabelled together, in one consistent permutation: the board, hero's hole cards, every range vector, every per-combo label. Not relabelled: ranks, action history, amounts.

Three frames occur:

- **Raw frame**: the cards as dealt (live play only).
- **Solve frame**: the suit labelling in which the data layer's `solve` request is written and in which it reads the response back (the oracle maps responses back to the request frame, `oracle_api.md` 8.3; internally the oracle solves in its own canonical-suit frame, which is why a plain suit permutation is not an independent solve, section 5.7). Blueprint solves are always requested in the **root-board-canonical** frame: relabel the root board (the three flop cards, or the 4 or 5 cards of a turn/river root) by the permutation that minimises the board-only string of 5.2 (lowest permutation index on ties), apply the same permutation to the ranges and to every later dealt card. `meta.solve_frame_board` records the resulting root board and `meta.solve_perm` the raw-to-solve permutation (null when the raw cards are not known).
- **Row frame**: the joint-canonical frame of the node's board plus hero's hole (5.2 rule 3). Every row, and every node of a multi-street hand, has its own row frame; the frame can change between the streets of one hand. A display mapping uses the *row's own* `canon.perm`.

For **store-derived rows** there is no raw frame: the source frame is the solve frame, `canon.perm = frame_solve_to_row` = the joint-canonical permutation of (solve-frame board, solve-frame hole), and `canon.raw = null`. For live-play rows, `canon.perm` maps raw to row and `frame_solve_to_row` is defined by `fsr[perm_solve[s]] = perm_row[s]` for each raw suit `s` (4.4); golden vector G12 pins the composition so that two implementers cannot produce inverse permutations.

The prompt is always rendered in the row frame, and at inference the engine canonicalises before building the prompt (so training and serving see the same card strings). Any card string shown to a human is mapped back with the inverse of `canon.perm`.

### 5.2 Algorithm (normative; the reference implementation was run to produce the vectors in 5.6)

```python
RANKS = "23456789TJQKA"; SUITS = "cdhs"
PERMS = list(itertools.permutations(range(4)))     # PERMS[i][old_suit] = new_suit; order = itertools order

def group(cards, p):                    # cards: list of (rank, suit); returns canonical text of a SET of cards
    cs = [(r, p[s]) for r, s in cards]
    cs.sort(key=lambda c: (-c[0], c[1]))            # rank desc, then suit asc
    return "".join(RANKS[r] + SUITS[s] for r, s in cs)

def single(card, p): return RANKS[card[0]] + SUITS[p[card[1]]] if card else ""

def board_str(flop, turn, river, p):    # flop = [] preflop
    return group(flop, p) + "|" + single(turn, p) + "|" + single(river, p)

def canon(flop, turn, river, hole=None):
    best = None
    for i, p in enumerate(PERMS):
        s = board_str(flop, turn, river, p)
        if hole is not None: s += "|" + group(hole, p)
        if best is None or s < best[0]: best = (s, p, i)    # plain string comparison, first minimum wins
    return best                          # (canonical string, permutation, permutation index)

def board_set_str(cards):               # cards: every board card known at the node (3, 4 or 5), as an unordered SET
    return min(group(cards, p) for p in PERMS)
```

Rules:

1. Canonical string = minimum over all 24 permutations of the serialised string, by ASCII comparison (`c < d < h < s`). The flop and hole cards are sets (sorted inside the serialisation); turn and river are ordered single cards.
2. When several permutations give the same minimal string (the board has a symmetry), the lowest permutation index is recorded. A row reads a single combo (hero's hole), which every argmin permutation maps to the same row hand, so any argmin is valid for a row. A **full 1,326-vector** permuted with a different argmin permutation is a different vector unless the ranges are symmetric under the automorphism, so a vector must always be permuted with the recorded permutation, never a re-derived one.
3. `canon.perm` of a row uses the **joint** canonical string (board + hero hole). The **board-only** string (no hole) is used for `node_hash`, `board_hash` and `solve_hash`.
4. Preflop: board string is `"||"`; the joint string is `"|||" + hole` (e.g. `|||AcQd`). A flop-only node has `board = "Kc9d4h||"`.
5. `flop_class` = `group(flop, p*)` for the flop-only minimal permutation `p*`, taken from the first three board cards only (so turn/river rows of the same flop share the class regardless of the later cards); `"PRE"` for preflop. There are exactly 1,755 classes (checked over all 22,100 flops in T5); each class holds 24, 12 or 4 raw flops (286, 1,170 and 299 classes). Hole classes: 169 (checked over 1,326 combos).
6. `ids.board_set_hash = H("bset1", ["set=" + board_set_str(all board cards)])` for rows with at least 3 board cards, null preflop. The set has no flop/turn/river separators, so it does not depend on which cards were dealt on which street: the 4-card board `K94 + T` (flop K94, turn T) and `KT9 + 4` (flop KT9, turn 4) have the same `board_set_hash` although their `flop_class` and `board_hash` differ (G3 and G11). A 5-card board has up to 10 sub-flops and 5 sub-turn boards. The number of suit-isomorphism classes of unordered boards is 1,755 (3 cards), 16,432 (4 cards) and 134,459 (5 cards), counted with this function (T5).

### 5.3 History string

`history_str` is the concatenation of action tokens, blinds omitted. Tokens: `f` fold, `x` check, `c` call, `b<to>` bet, `r<to>` raise, `a<to>` all-in, with `to` the street total in chips. **A `/` is appended exactly when a street's cards are dealt**, so a decision node on street `s` (preflop 0, flop 1, turn 2, river 3) has exactly `s` slashes, and a node where the actor is first to act on a postflop street ends with `/`. Examples: `` (SB first to act preflop), `r250` (BB facing the open), `r250c/` (BB first to act on the flop), `r250c/x` (SB facing the check), `r250c/xb375c/` (BB first to act on the turn), `r250c/xb375c/x`. A line that ends all-in and called (`a20000c`) produces no decision nodes after it, so no row and no trailing `/` exist for it. Tokens are parseable without separators (a letter followed by optional digits).

### 5.4 Hash definitions (`hash_v = "h1"`)

Let `D` = `stack_depth.chips` (the hand-start depth, **not** `state.stacks.effective`), `M` = `bet_menu_hash`, `TID` = `labels.tree_id`, `RI` = `ids.range_id` (4.2), `S` = hero seat, `T` = `history_str`, `Bb` = board-only canonical string, `Bj` = joint canonical string, `Bs` = `board_set_str`.

| Hash | Definition |
|---|---|
| `spot_hash` | `H("spot1", ["depth="+D, "menu="+M, "tree="+TID, "ri="+RI, "seat="+S, "hist="+T, "board="+Bj])` |
| `node_hash` | same fields but `"board="+Bb` and prefix `"node1"` |
| `board_hash` | `H("board1", ["board="+Bb])` |
| `board_set_hash` | `H("bset1", ["set="+Bs])` (null preflop) |
| `solve_hash` | `H("solve1", ["depth="+D, "tree="+tree_id, "rs="+range_source, "root="+root_street, "line="+root_line_str, "board="+root board string in the solve frame (Bb form), "pot="+root_pot, "eff="+root_eff_stack, "qb="+quant_bits, "range="+root_range_hash, "mode="+range_mode, "comp="+str(int(compression)), "fo="+(frame_override or "-"), "commit="+solver_commit, "patch="+solver_patch_id])` |
| `root_range_hash` | SHA-256 hex of the byte string formed by, for OOP then IP, the 1,326 quantised values `q` exactly as sent to the solver (`oracle_api.md` 8.2: little-endian uint16 for `quant_bits = 16`, uint8 for 8), in combo-index order, in the solve frame. **For `quant_bits = None`** (live solves send exact float32 vectors, `oracle_api.md` 8.2 rule 6) it is the SHA-256 of the little-endian `float32` vectors in the same order and frame, and the `qb` field of `solve_hash` is the string `f32` instead of a number |
| `tree_id` | `M` for on-menu trees; for trees with inserted lines `H("tree1", [M] + sorted(",".join(line) for line in add_lines) + ["\|"] + sorted(",".join(line) for line in remove_lines))[:12]` (a line is the oracle's token list, e.g. `check,bet:480`) |
| `row_id` | 4.1 |
| `dedup key` (extraction only) | `spot_hash` |

Why these inputs. `spot_hash` and `node_hash` carry the **tree** and the **range identity** because two solves that reach the same history and cards with different root ranges (blueprint, floored tracker ranges of on-policy play, a turn-root hand-off) or a different tree (an inserted real size) give different labels; without them the E7 dedup would silently drop legitimate rows and the Stage 3 node cluster would mix different label distributions. `root_line_str` is the `history_str` of everything before the solve root (for example `r250c/` for a flop-root solve of a single-raised pot, `r250c/xb375c/` for a turn-root solve), so that a store can reconstruct `state.history` and two roots with equal pot but different lines cannot collide. `root_pot` and `root_eff_stack` are the `starting_pot` and `effective_stack` of the solve request (chips). They, `tree_id` and `root_line_str` make two solves that differ only in pot, stack, line or inserted action have different keys (T19). `compression` is part of the key because it changes EV precision, `frame_override` and `solver_patch_id` because they change what the solver computes or how.

**`spot_hash` for live and non-solver decisions (cross-spec resolution v1.3; `hand_history_schema.md` `bot_decisions.spot_hash` is NOT NULL for every decision).** (1) A decision answered by a live solve uses the formulas above unchanged, with `RI = <range_source>:<range_mode>:<rrh>` and `rrh` the first 12 hex of the `float32` `root_range_hash` just defined, and `TID` per the `tree_id` row (an inserted real size or removed line gives the add/remove-line form, so a live decision after an off-tree action has its own identity). (2) A decision **without a solve** (the rung-3 heuristic of an outage, a limp-provider decision, the fixed-frequency preflop chart) uses `TID = M` (the menu hash), `RI = <range_source>:tracker:<rrh>` with `rrh` the first 12 hex of the SHA-256 of the **unfloored tracking vectors** of the range tracker (little-endian `float32`, OOP then IP, the same hash form as `root_range_hash`), and is stored with the flag `heuristic = 1` (`hand_history_schema.md` `bot_decisions.heuristic_spot`); such a `spot_hash` identifies a decision situation for grouping and never keys a label. The label store never contains a `heuristic` hash.

Accuracy targets are deliberately not part of `solve_hash`, and **a store is never overwritten**: a more accurate re-solve of the same key goes into a new dataset directory with `meta.solve_rev` incremented (the old store keeps its labels and its rows). `solve_rev` enters `row_id`, so rows built from the re-solve are different rows with different `row_id`s, and T10 (rows equal their store) holds for every dataset forever.

### 5.5 Permuting arrays

To move a 1,326-vector from frame A to frame B with suit permutation `q` (A to B): `out[index(q(c1), q(c2))] = in[index(c1, c2)]` for every combo `(c1, c2)`, where `q` is applied to each card's suit and, **after applying `q`, each pair is re-ordered so that `low_id < high_id` before the index is computed** (suit changes can swap the card order). Row writers permute with this rule; the round trip `q` then `q^-1` must be the identity (T4).

### 5.6 Golden vectors (pin the definition; the menu hash is an opaque literal)

All with `D=20000`, `M=6318193ecfbd`, `TID=M`, `RI=pfcfr_e8459b6f2e66:exact:-` (so `spot_hash` and `node_hash` use `tree=6318193ecfbd` and `ri=pfcfr_e8459b6f2e66:exact:-`); hole and board raw unless stated; `S` is the hero seat. `pfcfr_e8459b6f2e66` is `"pfcfr_"` plus the first 12 hex of the SHA-256 of the ASCII string `spot_schema_v1 example preflop table`, a stand-in for the digest of a real `table.json` (4.2). Regenerated for this revision: the range identity of plain-preflop solves now carries the preflop run id (it was the literal `pfcfr_v1`), so every `spot_hash`, `node_hash`, `solve_hash` and `row_id` changed; the canonical strings, permutations, `board_hash` and `board_set_hash` did not. A `hash_v` bump regenerates them again.

| Id | S | `history_str` | raw flop / turn / river | raw hole | `Bb` | `Bj` | `spot_hash` | `node_hash` | `board_hash` |
|---|---|---|---|---|---|---|---|---|---|
| G1 | SB | `` (empty) | - | Ah Qd | `\|\|` | `\|\|\|AcQd` | `71a79af8d8c83b90c99e66d2af038a19` | `ca27a9ea13e9e7bdba4bc5e35f623cb3` | `b84d99e174a06008c9c4f176359fa832` |
| G2 | SB | `r250c/x` | Ks 9h 4c / - / - | Ah Qd | `Kc9d4h\|\|` | `Kc9d4h\|\|\|AdQs` | `2f716513235252ba99f59c7d674ed2ce` | `9dd88dc81c286c17568bbe85639ddb4d` | `46bc795a2ef5288be35dae43b6cc58a8` |
| G3 | SB | `r250c/xb375c/x` | Ks 9h 4c / Ts / - | Ah Qd | `Kc9d4h\|Tc\|` | `Kc9d4h\|Tc\|\|AdQs` | `47a570a17356566cdf3c86d3f74ad956` | `43dc0a1a0f53b240d1f064e73e4cc9b4` | `a90ba74a4496cf86843561395c948b1e` |
| G4 | SB | `r250c/xb375c/xb825c/x` | 7s 7h 2s / Ks / 2d | As Js | `7c7d2c\|Kc\|2h` | `7c7d2c\|Kc\|2h\|AcJc` | `e5f8338ce88b0b713123f76ed96fab7c` | `09397d464821ef6b7de76e92e55ac903` | `654fdc05120f15e296d90ac1ddc443a6` |
| G5 | SB | as G4 | 7c 7d 2c / Kc / 2h | Ac Jc | same as G4 | same as G4 | same as G4 | same as G4 | same as G4 |
| G6 | BB | `r250` | - | Ah Qd | `\|\|` | `\|\|\|AcQd` | `e0b7e833a4076443a0eabe25b2bb5bf7` | `d680e03450e21834ac28fa80af6806e9` | `b84d99e174a06008c9c4f176359fa832` |
| G7 | BB | `r250c/` | Ks 9h 4c / - / - | Ah Qd | `Kc9d4h\|\|` | `Kc9d4h\|\|\|AdQs` | `df0467c1fa8ff306c726cc46d533f798` | `bf7d0d276bacd75099a9392b838633fc` | `46bc795a2ef5288be35dae43b6cc58a8` |
| G8 | BB | `r250c/xb375c/` | Ks 9h 4c / Ts / - | Ah Qd | `Kc9d4h\|Tc\|` | `Kc9d4h\|Tc\|\|AdQs` | `9a26b07cab3389120d517d6fc693bf9b` | `a73e09437b9397df2e8896b5517014b1` | `a90ba74a4496cf86843561395c948b1e` |
| G9 | SB | `r250c/xb375c/x` | Ks 9s 4s / Th / - | Ah Qh | `Kc9c4c\|Td\|` | `Kc9c4c\|Td\|\|AdQd` | `2765459c2f61758ebc4d2cd67cdcdac9` | `acb58c542b2f20a0c7af7eb5100ba4db` | `865a21901bd2049f735fb035b5f486f3` |
| G10 | SB | `r250c/xb375c/x` | Ks 9s 4s / Td / - | Ah Qh | `Kc9c4c\|Td\|` | `Kc9c4c\|Td\|\|AhQh` | `d8f4bac92703ef3831036bedeb385623` | `acb58c542b2f20a0c7af7eb5100ba4db` | `865a21901bd2049f735fb035b5f486f3` |
| G11 | SB | `r250c/xb375c/x` | Kh Th 9c / 4d / - | Ah Qd | `KcTc9d\|4h\|` | `KcTc9d\|4h\|\|AcQh` | `049196a8187f4c6503dbae3160d18033` | `1ab3abb01f0d97a3e0bc57ae876a9de1` | `d44f882c9413039eb09fc6320c126ae1` |

`canon.perm` values: G1 and G6 `hdcs`; G2, G3, G7, G8, G9 `hsdc`; G4 `shdc`; G5 `cdhs`; G10 `sdhc`; G11 `dhcs`. G6 against G1 (same cards, other seat, `r250`) and G7 against G2 (`r250c/` versus `r250c/x`) pin the seat and the trailing-slash rule.

G5 is G4 with suits renamed s->c, h->d, d->h. The point of the pair is a **suit renaming on a board that uses only three suits** (G4's raw board has no club; the paired two-tone flop 7s7h2s plus Ks and 2d makes spades appear three times) **with a hole card pair that shares a suit with board cards** (As Js, both spades); equality of all five hashes is the permutation-stability check. G9 and G10 are the **monotone-flop** vectors: flop Ks9s4s, hole AhQh, turn Th versus Td. Both boards canonicalise to `Kc9c4c|Td|`, but the hole is suited to the turn card in G9 (`AdQd`) and not in G10 (`AhQh`), so the `spot_hash` differ while `node_hash` and `board_hash` agree. Because the menu literal and `RI` are inputs, these vectors pin the canonicalisation and hash plumbing, not the menu.

Board sets (5.2 rule 6). G3 and G11 are the same four-card board seen through different flops (flop `Ks9h4c` then `Ts`, versus flop `KhTh9c` then `4d`): their `board_set_hash` is equal while `flop_class` and `board_hash` differ, which is the case the held-out leakage check of 11.4 must catch.

| Id | raw board (flop / turn / river) | `Bs` | `board_set_hash` | `flop_class` |
|---|---|---|---|---|
| G2 | Ks 9h 4c / - / - | `Kc9d4h` | `13e427d5945b333ecb48cc4fdc03068e` | `Kc9d4h` |
| G3 | Ks 9h 4c / Ts / - | `KcTc9d4h` | `84ade6952601d9f7dcbab451e743207e` | `Kc9d4h` |
| G4 | 7s 7h 2s / Ks / 2d | `Kc7c7d2c2h` | `22572976ace0d6d8ef33f7777014335d` | `7c7d2c` |
| G9 | Ks 9s 4s / Th / - | `KcTd9c4c` | `287610bd84e120f5b1d1c12bb36bf0d9` | `Kc9c4c` |
| G11 | Kh Th 9c / 4d / - | `KcTc9d4h` | `84ade6952601d9f7dcbab451e743207e` | `KcTc9d` |

**G12, live-play frame composition** (pins `frame_solve_to_row`): `S` = SB, `history_str` `r250c/x`, raw flop `Ad Kd 5c`, raw hole `As Qh`, solved in a flop-root solve. The board-only canonical permutation of the flop is `perm_solve = dchs` (raw to solve frame, root board `AcKc5d||`); the joint canonical permutation is `perm_row = canon.perm = dcsh` (row hole `AhQs`, `Bj = AcKc5d|||AhQs`, joint permutation index 7); the rule `fsr[perm_solve[s]] = perm_row[s]` gives `frame_solve_to_row = cdsh`. Check: raw `As` goes to `As` in the solve frame and to `Ah` in the row frame, and `cdsh` maps solve `s` to `h`; raw `Qh` goes to `Qh` and `Qs`, and `cdsh` maps `h` to `s`; the board suits agree. `spot_hash` `10631ae30b07a39619430c8e90820f8a`, `node_hash` `887dbc64c8d87646acade1548aeab5c9`, `board_hash` `47ce559cb51e85ddcd9a4977b802abaa`, `board_set_hash` `779e04a56ba7f51da0007a3ce847f64b`.

**G13, `solve_hash` with every field spelled out** (the solve of the example row, section 16). The input of `H("solve1", fields)` is exactly these lines after the prefix line, joined by `\n` (no trailing newline):

```
solve1
depth=20000
tree=6318193ecfbd
rs=pfcfr_e8459b6f2e66
root=flop
line=r250c/
board=Kc9d4h||
pot=500
eff=19750
qb=16
range=58bf810caf52eee7b248b1e1259c11fee6e489c3162a4ffa06f3d562b087d40c
mode=exact
comp=1
fo=-
commit=9d1509fe5077d019825f833eed04b16d342dfda1
patch=none
```

`range=` is the stand-in `root_range_hash`, the SHA-256 of the ASCII string `spot_schema_v1 example root range`. The result is `solve_hash = 1c30a87ef6e04dd9d1bc466ce081aad8`. The vector pins the rendering rules of 2.8: the integer `20000` and the boolean `comp` (`1`), the absent frame override (`-`), and the trailing `|` characters of the board string.

Pinned draw vectors (sections 7, 8): `dataset_seed = "ds57"`, `row_id = c5265005b534361ff0f5d2d88b8f993f` (the example row) gives `k = 31` (`draw_index` 0) and `drop_u = 0.4221` (so the row is solver-visible); the seed was picked among `ds0`, `ds1`, ... so that the example draws `k = 31`, which selects `check` at a node whose best action is `bet:825`. Pinned `run_id` of the example: `7eee7c8792fc` = `H("run1", ["0000000", "ds57", "1", "1", "0"])[:12]` (git, dataset seed, sampler seed, planner seed, sample epoch; 10.1). Pinned serialisation vector: the example row of section 16, written by `canonical_dumps` followed by `\n`, is 5,684 bytes with SHA-256 `097ff0a72ff00bf3bd43c751e5bb062e40d253dab63bf3e287032ca471be1b61` (T16; the minified line is committed as `tests/fixtures/spot_schema_v1/example_row.jsonl` so that tests do not parse the key-per-line block of section 16).

### 5.7 Independent re-solves (`frame_override`; noise floor, T6, T15)

The oracle canonicalises suits itself (`oracle_api.md` 8.3) and solves in its own canonical-suit frame, so sending the same spot "once raw and once with suits permuted" produces two requests that canonicalise to the same bytes: the second is a cache hit or a bit-identical solve, and an equivariance test or a noise floor built on it would pass vacuously. An independent replicate therefore needs an explicit request option, `control.frame_override` = a suit permutation, written here as a 4-letter string in the notation of `canon.perm` and passed to the client as the equivalent 4-tuple of suit indices (`(s_c, s_d, s_h, s_s)`, letter `c,d,h,s` = 0..3; `"cdhs"` = `(0,1,2,3)`), exactly as `oracle_api.md` 4.3 rule 13 defines it. After its own canonicalisation the client applies it on top, solves in that frame, **bypasses cache reads and writes** (a replicate is a fresh solve that is never stored as the canonical entry; the 4 bytes of the override are part of the oracle's cache serialisation, so it can never collide with a canonical entry); the response is mapped back as usual. The data layer records it as `meta.frame_override` (null for ordinary solves), includes it in `solve_hash` (`fo=`), so the replicate has its own `solve_hash`, and maps the response back with 5.5. T6 and the `noise_floor` set use it, and T6 asserts that the two `oracle_spot_hash` values and the two `solve_hash` values differ. A replicate also uses a different accuracy target (the noise floor uses 0.25% and 0.5% pot).

**Owner and date (cross-spec item X6, closed in v1.3).** `control.frame_override` is defined in `oracle_api.md` 4.3 rule 13 (test T31 there) and is a named **Stage 0a deliverable of `oracle_api.md`**: owner is the owner of the `oracle/` module, implementation due with the Stage 0a spec freeze (target end of week 2, 2026-10-30, TBD-spike). There is no interim route with the same independence: a request carrying a lock changes the solved game, and `oracle_api.md` D13 sends locked spots in the caller's frame, so a "harmless lock" does not exist. Until the option has landed, **T6, T15 and the `noise_floor` set are skipped with the reason code `SKIP_FRAME_OVERRIDE_MISSING`**: the test runner reports the skip, the manifest records `sets.noise_floor.status = "skipped:frame_override_missing"`, and no gate may read a noise floor from a skipped set.

**Interim replicate (calibration lower bound only).** For early calibration the data layer may issue the same request with `use_cache = False` (the client option `OracleClient.solve(..., use_cache=...)` of `oracle_api.md` 5.3) and a different `target_pot_frac` (0.25% against 0.5% pot), stored with `meta.replicate_kind = "interim_cache_bypass"`. It **understates** the noise: the solver is deterministic up to rayon float ordering, so the two runs differ only by their stopping points and by the nondeterminism of parallel summation. An interim replicate never satisfies T6, never fills the `noise_floor` set, and is not used to calibrate `row_tolerance_bb` (the calibration waits for `frame_override`); its only use is a lower bound on the noise floor.

## 6. Labels

### 6.1 `labels` fields

| Field | Type | Full | Meaning |
|---|---|---|---|
| `completeness` | `"full"\|"gold_only"` | req | `gold_only` only for `hf_jevonmao` imports (section 10.4) |
| `mix_res` | int | req | resolution of the integer mix, 100 (percent); a row-level constant so it can change with `prompt_template_v` |
| `actions` | list, same order and length as `state.legal` | req | per-action records below |
| `best_action` | action id | full | argmax of the printed `ev_bb` (`Decimal`, 2.12); exact ties resolve to the first in LEGAL order |
| `ev_best_bb` | float | full | EV of `best_action` |
| `ev_mix_bb` | float | full | EV of hero's hand under the solver mix: `sum(freq_i * ev_i)` evaluated on the printed `freq` and `ev_bb` strings and rounded half up to 4 decimals (2.12) |
| `ev_mix_loss_bb` | float | full | `ev_best_bb - ev_mix_bb` (>= 0) |
| `ev_baseline_bb` | float | full | `ev_baseline[hero] / 100` of `oracle_api.md` 2.4: hero's chips invested since hand start, in bb. `ev_net = ev_bb - ev_baseline_bb` (6.2). Differences between actions are the same in both units; `[SOLVER]` shows `ev_bb` (fold = 0), per `prompt_template_v1.md`. All printed EVs (`[SOLVER]`, the `read:` line, the `solver_ev` claims, UI strings) have **two decimals** (cross-spec item X11, closed in v1.3; owner `prompt_template_v1.md` 4.10); rows store four decimals |
| `tree_id` | string(12) | req | section 5.4 |
| `exploitability` | object | full | `{chips, pot_frac, bb, target_pot_frac, iterations, root_pot}` of the solve that produced the labels. **Root-level metadata**: the root best-response gap averaged over all hands, not a per-node error. Preflop: 6.6 |
| `node_mass` | float (sig. 9) | full | `Z_node / Z_root` (section 9.3); preflop rows: 6.6 |
| `row_tolerance_bb` | float | full | **informational** per-row EV uncertainty (renamed from `tolerance_bb` in v1.3): `exploitability.bb * max(1, k_tol / sqrt(max(node_mass, eps_mass)))` with `k_tol = 1.0`, `eps_mass = 1e-4` **(both TBD-spike; calibrate against tighter re-solves with the T6/T15 data, which wait for `frame_override`, 5.7)**, computed per 2.12 from the printed `exploitability.bb` and `node_mass` (`Decimal.sqrt` at precision 50). It is used for calibration and for dataset check D1 only. **It is not the Tier B or eval tolerance**: the Tier B veto and every eval `X` use the oracle's solve-level `solver_tolerance_bb` of the originating solve (exploitability in bb plus, for preflop, `leaf_mae_bb` and `eq_noise_bb`) through `SolverResult.veto_threshold_bb = max(0.3, max(2, k) * solver_tolerance_bb)` (`oracle_api.md` 5.1, D11). Preflop: `row_tolerance_bb = exploitability.bb` |
| `label_weight` | float in [0,1] | req | section 6.4 |
| `combo_reach` | float in [0,1] (sig. 9) | full | `weights(hero)[h]` at the node: hero's own reach weight for this exact combo (root range weight times the product of hero's action probabilities along the line; the root range is max-normalised, `oracle_api.md` 8.2). This is a probability-like reach, **not** the solver's `normalized_weights`. It is **relative to the seat's maximum root weight** (the max-normalisation of `oracle_api.md` 8.2): 0.02 means 2% of the weight of the seat's most-played combo, not an absolute probability. In a 4-bet pot the most-played combo has a small absolute reach, and a hand-off child renormalises again, so the same threshold means different absolute reaches on different lines; this is deliberate (the relative definition is the one the solver's weights carry) and the threshold is therefore a per-line parameter (TBD-spike, open question 17). Preflop: the class reach (6.6) |
| `combo_count` | float >= 0 (sig. 9) | full | `normalized_weights(hero)[h]` = `combo_reach[h]` times the sum of unblocked opponent reach: the solver's "number of combos actually held". Unbounded above (hundreds) |
| `combo_share` | float in [0,1] (sig. 9) | full | `combo_count[h] / Z_node` where `Z_node = sum over hero's hands of combo_count`; sums to 1 over the range; used by the sampler (E3) and by T6 |
| `reach_class` | `"on_path"\|"off_path"` | full | `on_path` iff the printed `combo_reach >= 0.02` (2.12) **(TBD-spike, one value per line type SRP / 3BP / 4BP and for hand-off children)**, postflop and preflop alike (preflop: the class reach, root weight 1); postflop combos whose root weight is at most the floor 0.001 are always `off_path`. Off-path rows come only from floored postflop solves (6.5) and from preflop best-response labels (6.6); the training samplers never emit a hand below the threshold from an exact postflop solve (E3 candidate filter); the `test_blueprint` sampler draws from all valid hands so that its Horvitz-Thompson universe is complete (E8), and its rows may therefore be `off_path` |
| `equity` | float | full | hero's equity from the solver's `equity(player)` for this combo (all-in equity against the villain's reach-weighted range at the node, ties count half) |

Per-action record (`labels.actions[i]`), same `id` as `state.legal[i]`:

| Field | Meaning |
|---|---|
| `id` | action id |
| `freq` | solver frequency for this exact combo, in [0,1], printed as `fmt(u16/65535, 6)` from the stored `uint16` (9.2); sums to 1 +/- 1e-4 over all actions. `null` for non-gold actions of `gold_only` rows |
| `mix_pct` | integer percent from the **exact-decimal largest-remainder** algorithm below; sums to exactly `mix_res`. This is the mix used for the RNG draw and the one printed in the `[SOLVER]` block. `null` for `gold_only` rows |
| `ev_bb` | EV in bb if hero takes this action now and both play the solver strategy afterwards (convention 6.2). `null` for `gold_only` rows |
| `ev_loss_bb` | `ev_best_bb - ev_bb` (`null` for `gold_only`) |
| `in_support` | `freq > 0` on the printed `freq` string (`null` for `gold_only`): the support definition of `oracle_api.md` D11, used by the Tier B check, the live check and eval. It is **not** `mix_pct >= 1`: an action with `freq` 0.004 has `mix_pct` 0 and is still in support (it can never be a label, 7.7) |

**`mix_pct` algorithm (normative; no binary floats).** `x_i = Decimal(printed freq string of action i)`; `m_i = floor(mix_res * x_i)` in exact `Decimal` arithmetic; `d = mix_res - sum(m_i)` (the writer asserts `0 <= d <= n_actions`, which R9's `sum(freq)` within 1e-4 of 1 guarantees); `r_i = mix_res * x_i - m_i`; `mix_pct_i = m_i + 1` for the `d` actions with the largest `r_i` (ties to the earlier action in LEGAL order), else `m_i`. Binary floats would disagree: `100 * 0.29 = 28.999999999999996`. Adversarial fixtures (T3): `[0.29, 0.71] -> [29, 71]`; `[0.07, 0.93] -> [7, 93]`; `[0.145, 0.145, 0.71] -> [15, 14, 71]` (tie to the earlier action); `[0.4513, 0.5487, 0.0] -> [45, 55, 0]`; `[0.004, 0.996] -> [0, 100]` (a 0.4% action rounds to 0).

**`quantise_mix` (the single exported producer; cross-spec resolution v1.3).** The algorithm above is the function `data/derive.py::quantise_mix(freq: Sequence[str | Decimal | float], mix_res: int = 100) -> list[int]`, imported by the dataset builder, `agent/` (the Tier B check and the replacement pick), `prompt_template_v1.md` (the `[SOLVER]` and `mix` builders), `faithfulness_checks.md` `solver_view` and `eval_variance.md`. Rules: (a) exact-decimal largest remainder, ties to the earlier action in LEGAL order; (b) `str` and `Decimal` inputs are used exactly; a `float` (a live `SolverResult.freq`) is first converted with `fmt(x, 6)` (the shortest round-trip decimal rounded half away from zero to six decimals, 2.9) and the converted values are **not renormalised** (the sum may be 1 +/- 1e-4, the remainder step absorbs it, and the writer asserts `0 <= d <= n_actions`); (c) the result sums to exactly `mix_res`; (d) `pick(mix_pct, k)` of `oracle_api.md` 5.1 is the matching selector. `SolverResult.mix_pct` is `quantise_mix(freq)`; T3 pins both functions on the same vectors.

### 6.2 EV convention

**Decision (stored and printed EV).** Rows, the `[SOLVER]` block, claims of type `solver_ev` and the Tier B comparison use the **gross** quantity `ev_bb` of this section (fold = 0). The net quantity `ev_net = ev_bb - labels.ev_baseline_bb` is derived on demand; everything built from differences between actions (EV loss, tolerance, the bb/100 gates) is identical in both. This is the oracle's `ev_gross_bb`, and `prompt_template_v1.md` already prints it; this is now the contract of `oracle_api.md` D8 (cross-spec item X5, **closed in v1.3**): two named quantities, `ev_gross_bb` (rows, `[SOLVER]`, claims, UI; fold = 0) and `ev_net_bb` (oracle API, audit tables, Tier B check, eval `q_net_bb`; fold = `-ev_baseline`), where eval uses differences. The data layer reads the oracle's `walk` field `action_ev_net` (encoded `f32`, so no precision is lost) and the node's `ev_baseline[actor]` (chips) and forms the gross value `ev_bb = (action_ev_net + ev_baseline) / 100`; the store keeps the walk's `float32` verbatim (9.2), so nothing is rounded twice. Cross-spec test T24 asserts that the printed `[SOLVER]` fold EV, the row's `ev_bb` of `fold` and the oracle's `ev_gross_bb` of `fold` are all 0 and that `ev_net_bb(fold) = -ev_baseline_bb`, so the two conventions can never be mixed silently.

`ev_bb` is **hero's expected change in stack from this node to the end of the hand, in bb, counting the pot as hero's if hero wins it**: `E[final stack - current stack] / 100`. Folding is therefore exactly 0, checking down to showdown with equity q at a pot of P chips is `q*P/100`, and the quantity is directly comparable between actions at the node. It is the oracle's `ev_gross` divided by 100 (`oracle_api.md` 2.4); the oracle's `ev_net` differs by the constant `ev_baseline` of the node.

Derivation from the solver (read in `interpreter.rs` / `evaluation.rs`): terminal payoffs are `+/-(starting_pot/2 + amount)` (net of the hand), and `expected_values_detail` adds `starting_pot*0.5 + (node.amount + bias)` where `node.amount + bias` is the player's chips added since the flop root. So `ev_bb[a] = expected_values_detail(hero)[a*num_hands + h] / 100` with no further offset.

**The `ev(fold) == 0` invariant cannot validate this convention**: `expected_values_detail` sets the fold row to `0.0` by construction (and any row of a zero-weight hand), so the invariant holds whatever the offset of the other rows. It is kept only as a plumbing check. The conversion is confirmed by checks that can fail (T8): (1) **river check-down**: on a river solved with a tree that has no bets (`bet: ""`, `raise: ""`), `ev_bb(check) == equity(hero) * root_pot / 100` within 1e-3 bb for every hand, where `equity` is brute-forced from the reach vectors and the hand evaluator (ties 0.5); (2) **call node**: on a river tree that offers only check and all-in (`bet: "a"`), at the caller's node `ev_bb(call) == q*(P + 2X) - X` within 1e-3 bb (`P` pot before the bet, `X` the all-in amount, `q` brute-force equity against the shover's reach); (3) at every solved root the range-weighted sum of both players' `ev_gross` equals `starting_pot` (`oracle_api.md` T4); (4) per hand `sum_a freq_a * ev_a == expected_values(hero)[h]`. If an offset appears it is applied in the oracle client, not in the rows.

### 6.3 Extraction recipe (one solve)

The oracle runs the solver; Python reads the node records. The boundary is specified in section 9.1. For each selected node record (from the oracle `walk`, `oracle_api.md` 4.5-4.6):

1. The record's arrays are aligned to `game.hands[hero]` (`private_cards(hero)`, sorted by `(low_id, high_id)`, length `n`): `strategy` and `action_ev_net` are action-major (`[a*n + h]`), `reach` = `weights(hero)`, `combos` = `normalized_weights(hero)`, `equity` = `equity(hero)`; `actions` lists the node's action tokens. For label extraction `action_ev_net` is requested as `f32` and converted with the node's `ev_baseline[actor]` (6.2); `strategy` stays `u16`, `reach`, `combos` are `f32`. (The library calls behind them: `apply_history`, `cache_normalized_weights` (required before `equity`, `expected_values*`, `normalized_weights`), `strategy`, `expected_values_detail`, `weights`, `normalized_weights`, `equity`, `available_actions`.)
2. A hand `h` is **valid** iff `combos[h] > 0` (the oracle contract, `oracle_api.md` 4.5). Invalid hands (board-blocked, or zero weight, whose EV the solver returns as 0 and whose strategy is undefined) are never labelled and never stored.
3. Map solver `Action` tokens to ids: `Fold->fold`, `Check->check`, `Call->call`, `Bet(x)->bet:x`, `Raise(x)->raise:x`, `AllIn(x)->allin:x`. `x` is already the street total (confirmed in `action_tree.rs`: `Raise(prev_amount*2.5)`, `AllIn(max_amount)` with `max_amount = opponent_stack + prev_amount`); there is no conversion.
4. `ev_bb = (action_ev_net + ev_baseline) / 100` (6.2). Exploitability comes from the oracle's `solve` response (`solve.exploitability_chips`, `solve.iterations`), not from the library `solve()`, which returns only the final `f32`: the oracle's manual loop evaluates exploitability every `check_every` = 10 iterations, so a run that stops on the target has `iterations` a multiple of 10 (or exactly `max_iterations`), as the library's own loop does (`(t+1) % 10 == 0`). `pot_frac = exploitability_chips / root_pot` where `root_pot` is the solve's `starting_pot`.

Chance nodes are not rows. Turn and river cards on a path are `play(card_id)` steps of the oracle's `walk`; `possible_cards()` gives the legal cards.

### 6.4 `label_weight` (derived from exploitability)

```
postflop rows:   e = exploitability.pot_frac                # achieved, root-pot relative
                 w_expl = 1.0            if e <= 0.005
                        = 0.005 / e      if 0.005 < e <= 0.05     # linear fall-off; e = 1% gives 0.5
                        -> row is NOT emitted   if e > 0.05       # thresholds TBD-spike
own_preflop_cfr rows:  w_expl = 1.0     # pot_frac is null (6.6); only m_source, m_reach and m_offtree apply
gold_only rows:        w_expl = 1.0, m_reach = 1.0, m_offtree = 1.0     # label_weight = 0.25
m_reach   = 1.0 on_path, 0.5 off_path                             # 0.5 TBD-spike
m_source  = 1.0 own_solve | relabel_own_solve, 0.8 own_preflop_cfr (leaf-value model error), 0.25 hf_jevonmao   # TBD-spike
m_offtree = 1.0 for no offtree or live_tree, 0.5 snapped, 0.0 nearest_node   # per action_translation.md 10.4; 0.5 TBD-spike
                 rows with hand_ref non-null: m_offtree := v_label_weight (HH view over action_translations, see below)
label_weight = w_expl * m_reach * m_source * m_offtree          # preflop: 0.8 * m_reach * m_offtree
```

The target solve accuracy is <= 1% pot (0.5% for mined re-solves). `w_expl` is the `label_weight(e)` of `oracle_api.md` 5.1 (knee 0.005, drop 0.05, the single owner of the functional form); it is written out here so that the validator is self-contained, and T24 asserts that the two agree on a grid of `e`. The planner (9.0) decides what accuracy is affordable. **Composition with `action_translation.md` 10.3 (cross-spec resolution v1.3).** `action_translation.md` defines the view `v_label_weight` (0 / 0.5 / 1.0, with its `range_unknown` and mapped-earlier-on-street rules) over the logged translations of a hand, and `hand_history_schema.md` exposes it as a view over `action_translations` (it does not add a `dataset_sources` weight column; there is no `dataset_sources` table in this spec). For every row with a non-null `hand_ref`, `m_offtree` is **that view's value** for `(hand_uid, seq)` (the unmodelled and mapped-earlier cases are 0); for `offtree_synth` rows without a logged hand, `m_offtree` comes from `insert_policy` as in the table above. `label_weight = w_expl * m_reach * m_source * m_offtree` is still computed only in `data/derive.py` (2.12), so that the validator can recompute it, the writer stamps the view's value on every row with a `hand_ref` as the extra top-level key `x_m_offtree` (allowed by 4.0 rule 2; R18 reads it instead of deriving `m_offtree` from `insert_policy`).

`label_weight` multiplies the per-row SFT loss; it is not used to subsample. R18 recomputes it per 2.12: `0.005 / e` is evaluated on the printed 6-decimal `pot_frac` (not on the raw ratio) and the result is compared as printed bytes.

### 6.5 Floored solves and ranges of on-policy rows

For rows whose hero hand may be outside the equilibrium range (on-policy states reached by model deviations), the solve root ranges are floored: every non-blocked combo gets weight `max(w, 0.001)` **(TBD-spike)** before max-normalisation (`oracle_api.md` 4.3 rule 2, `range_mode = "floored"`). The solve is marked `meta.range_mode = "floored"`; rows from it carry `provenance.range_mode = "floored"`, and `reach_class` decides `m_reach`. Blueprint and hand-off solves use `range_mode = "exact"` and, for training rows, emit no off-path rows: the sampler's candidate filter (E3) skips every hand with `combo_reach < 0.02` in an exact solve, so `off_path` appears only in floored solves and preflop best-response labels (the one exception is the `test_blueprint` sampler, E8).

**Tracker ranges.** The root ranges of an on-policy solve come from the range tracker, are **class-level** (the weight of a combo depends only on its 169-class, before board blocking, so they are suit-symmetric by construction), and carry `ids.range_source = "trk:<run_id>"`. Suit symmetry is what makes E7 and the "any argmin permutation is valid" argument of 5.2 rule 2 hold. `store.pack` verifies it (every unblocked combo of a class has the same root weight) and a violation is an error, not a warning; a producer that cannot guarantee it must permute every vector with the recorded permutation. The tracker run id and the root range enter `ids.range_id` (4.2), so on-policy rows never share a `spot_hash` with blueprint rows.

### 6.6 Preflop labels

Source `own_preflop_cfr`: frequencies and EVs are per 169-class. A preflop row is one row per (emitted node, class), whose `hero_hole` is the class's canonical representative (the joint-canonical minimum of the class: `AcAd` for pairs, `AcKc` for suited, `AcKd` for offsuit; the 169 canonical hole strings of T5). The store (`preflop/<pf_run_id>/table.json.zst`, 9.8) holds class-level arrays; labels are *not* copied to every suit combo.

**Field values of preflop rows** (one row per emitted (node, class); every field not listed follows the general tables):

| Field | Value |
|---|---|
| `provenance.label_source` / `state_source` | `own_preflop_cfr` / `blueprint` |
| `provenance.range_mode` | `exact` (CFR+ average strategy) or `floored` (best-response label), below |
| `ids.range_source`, `ids.range_id` | `pf_run_id`; `<pf_run_id>:exact:-` or `<pf_run_id>:floored:-` |
| `ids.flop_class`, `ids.board_set_hash` | `"PRE"`, null |
| `canon.perm`, `canon.raw` | `"cdhs"`, null: the class representative is already in the row frame (its joint-canonical permutation is the identity by construction) |
| `node_ref.frame_solve_to_row` | not present (preflop `node_ref` is `{pf_run_id, node_id}`) |
| `hand_ref` | null |
| `reach_deal` | **null** (its formula, 9.5, is postflop only; R22 checks the nullness) |
| `sampling.sample_epoch` | 0 (it enters `row_id`, 4.1) |
| `sampling.p_*`, `inclusion_prob` | 1.0 |

- `node_ref = {pf_run_id, node_id}` with `pf_run_id == ids.range_source`; `ids.solve_hash = null`; `solver_commit = null`; `provenance.generator.cfr_commit` holds the git hash. The build is owned by `oracle_api.md` section 6.
- `exploitability = {chips, pot_frac: null, bb, target_pot_frac: null, iterations, root_pot: 150}`: the CFR+ gap inside the abstraction and leaf-value model, `iterations` = CFR+ iterations. `w_expl = 1.0` (6.4); `row_tolerance_bb = exploitability.bb`.
- `combo_reach` = the class reach (product of the seat's own action probabilities along the line, in [0,1]; every class has root weight 1); `combo_count` = combos in the class times `combo_reach`; `combo_share` = class share of `sum(combos * reach)` over the 169 classes at the node; `node_mass` = `(sum_c n_c * reach_hero_c / 1326) * (sum_c n_c * reach_vil_c / 1326)` with `n_c` the combos of class `c`, i.e. the approximate share of dealt hand pairs that reach the node (the preflop tolerance does not use it); `equity` = hand-class equity against the villain's class range at the node.
- **Emitted nodes.** A node is emitted iff `node_mass >= 1e-4` **(TBD-spike)**; at a node the opponent never reaches (for example an all-in jam that equilibrium never plays at 200 bb) the counterfactual weights are zero and every label would be undefined. At `m1` the preflop tree has 8 decision nodes (SB root; BB vs the open; SB vs the 3-bet; BB vs the 4-bet; SB vs BB's jam over the open; BB vs SB's jam over the 3-bet; SB vs BB's jam over the 4-bet; BB vs SB's open jam), so there are at most 8 x 169 = 1,352 preflop rows; after the `node_mass` filter the expected count is 1,000-1,352 (TBD-spike).
- **Labels by reach.** For a class with own class reach `>= 0.02` at the node (`reach_class = on_path`, `provenance.range_mode = "exact"`, `m_reach = 1`) the labels are the CFR+ average strategy and the EVs of the table. For a class below it (`off_path`, `range_mode = "floored"`, `m_reach = 0.5`) the CFR+ average strategy is reach-weighted (`avg_sum += t * rho_own * sigma`) and therefore meaningless at near-zero own reach, so the labels are a **best response**: the class takes, at this node and at every own node below it, the action with the highest counterfactual EV against the opponent's *final average strategy* (ties to the first in LEGAL order); `freq` is 1.0 on the best-response action at this node and the per-action `ev_bb` are the best-response continuation values. This is the same best-response pass that measures the exploitability (`oracle_api.md` 6.2); T13 validates it against an independent numpy implementation. A human or a model that reaches such a state gets a well-defined answer instead of noise.
- Preflop rows carry `sampling.p_* = 1.0` and `inclusion_prob = 1.0` (every emitted (node, class) pair is a row, 9.6). Preflop `ev_bb` is gross: the table stores `EV_net + invested` per node (the CFR module works in net bb, `oracle_api.md` 6.2), so fold is 0 as everywhere else.

### 6.7 Thresholds in one place

The support, mixedness and reach thresholds are deliberately different quantities; this table says which consumer uses which.

| Threshold | Value | Defined in | Consumers | Rationale |
|---|---|---|---|---|
| Support (`in_support`) | `freq > 0` (printed `freq`; `oracle_api.md` D11) | 6.1 | `in_support` flag; **Tier B "outside solver support" := `freq == 0`**; the live check and eval use the same definition | one support definition for the oracle, the live check and eval; there is no veto on a low-but-positive frequency |
| Label reachability (not support) | `mix_pct >= 1` | 6.1, 7.7 | the share of actions with `freq > 0` and `mix_pct == 0` is reported only by D5 (mass rounded to zero) and used by the sampler as a label-reachability fact: such an action can never be the label | the integer mix is the only distribution the model sees and draws from |
| D1 support | `freq >= 0.02` | D1 | dataset-level check that an action with real mass is not much worse than the best | stricter than the rounding noise floor, so rare-action noise does not trip D1 |
| Mixed | `max freq <= 0.85` | E3, E4, R19 | sampler stratum, `sampling.stratum` | at least 15% of the mass is off the top action |
| On path | `combo_reach >= 0.02`, relative to the seat's maximum root weight | 6.1, 6.6 | `m_reach`, E3 candidate filter, T6 comparisons | below it the combo is a deviation, not equilibrium play |
| Range floor | root weight 0.001 | 6.5 | floored solves | keeps deviation hands in the solved game |

## 7. RNG draw and derived label action

1. Every full row has `rng = {mix_res, k, u_str, cum_pct, label_action}` with `mix_res = labels.mix_res`. `gold_only` rows have `rng = null` (no full mix) and `target` = the gold action.
2. `k` (int in `[0, mix_res)`) is derived deterministically: `k = U64(f"{dataset_seed}|{row_id}|{draw_index}") % mix_res`; `draw_index` is 0 for the stored draw. `u_str` is the string printed in the prompt `[RNG]` line: `fmt_u(k)` = `f"0.{k:02d}"` for `mix_res = 100` (`f"0.{k:03d}"` for the 1,000 fallback), after asserting that `k` is an `int` in `0..mix_res-1`; no float formatting is involved. (This `k` is the dataset-side draw of a stored row. The play-time `k` of a live decision is derived from the `u1` hash, item 7.)
3. `cum_pct[i] = sum(mix_pct[0..i])` in LEGAL order. `label_action` = the id of the first `i` with `k < cum_pct[i]`. Because the printed mix is the integer percentage mix and `u_str` is `k/100`, the mapping is exactly reproducible from the prompt, and over `k in 0..99` each action is selected exactly `mix_pct[i]` times.
4. `target = {"action": <type>, "amount": <to or null>}` is the parsed `label_action`. The SFT exporter builds the completion JSON object with `completion_json(row)` = `{"action": target.action, "amount": target.amount, "public_summary": reasoning.public_summary}`, exactly three keys in this order, dumped canonically (`faithfulness_checks.md` 2.6, `prompt_template_v1.md` 5.2). It carries **no `mix` and no `claims` key** (cross-spec resolution v1.3). The stated mix exists only in the think block's `mix (solver|estimate):` line, where it is the integer percents of `labels.actions[].mix_pct` over every LEGAL id in order (sum 100) in **every** row, visible or blind (in blind rows these are the hidden solver numbers the model learns to estimate, `prompt_template_v1.md` 5.1); the claims live in the think block's `claims:` line (`claims_v2`) and are stored parsed in `reasoning.claims`. Correctness of a model output is judged on `action` and `amount` only (the think block is separate). Rows with `reasoning.kind == "none"` are not exported.
5. **Redraw.** The loader may redraw `k` per epoch (`draw_index` > 0) and recompute `cum_pct`, `label_action` and `target`, but only for rows with `reasoning.kind in {none, programmatic}`, and it must re-render everything that embeds the draw: `reasoning.think` (the `draw:` line) and `public_summary` are regenerated from `template_id` with the new `k`, and the claims verifier is re-run on the result. Rows with `kind in {teacher, hf}` are pinned to `draw_index = 0`. The loader asserts that the `u` printed in `think` equals `rng.u_str` for every row it serves. Redraws exist only in the loader's view; the stored row is immutable (section 1).
6. Rows with `dropout.solver_visible == false` still carry the full `labels` and `rng`: the label action is computed from the hidden solver mix; only the prompt differs.
7. **Declared amendment to shared decision 5 (D-1 of 1.1), recorded as an amendment to be ratified by the plan owner before the Stage 0a freeze.** The decision says a draw `u` uniform in [0,1) over the solver frequencies; the label here is the inverse CDF over the *rounded integer mix* on a 100-point integer grid. The amendment text is the canonical block of `faithfulness_checks.md` R15, quoted verbatim (it is quoted identically in `prompt_template_v1.md` P10 and `hand_history_schema.md` 3.4): "Mixing is exact over the rounded integer mix. The prompt carries an integer draw k in 0..99, printed as u=0.kk. The stated mix is integer percents over every legal action, summing to 100, from exact-decimal largest-remainder rounding of the solver frequencies. The label, and the Tier B replacement action, is the first action i with k < cum_pct[i]; over k in 0..99 each action is selected exactly mix_pct[i] times, so the label differs from the solver frequency by less than 1 percentage point per action. Fallback if this amendment is refused: mix_res = 1000 (u=0.kkk, k in 0..999), error below 0.1 point." Consequences stated here: the rounding error of the largest-remainder mix (6.1) is **strictly less than 1 percentage point per action** (for `n` actions below `(n-1)/n` points, for example three actions at 33.4 / 33.3 / 33.3 become 34 / 33 / 33); an action with frequency below about 1% may round to `mix_pct = 0` and then can never be the label, but **it is still in support** (6.1, `freq > 0`; the Tier B check never vetoes it for frequency). Dataset check D5 reports the total-variation distance between `freq` and `mix_pct/100` and the share of probability mass rounded to zero, and the decision to keep `mix_res = 100` rests on it (`mix_res` is a row-level constant, so the 1,000 fallback is a `prompt_v` bump). **Integer draw everywhere (cross-spec resolution v1.3).** The integer rule is normative: production play-time `k` is derived from the `u1` hash of `hand_history_schema.md` 3.4 and `eval_variance.md` 4.1, `m = int.from_bytes(sha256(key).digest()[:8], "big") >> 11` and `k = (m * 100) >> 53` (integer arithmetic only; `floor(100 * u)` in binary64 can disagree at boundaries). `fmt_u(k) = f"0.{k:02d}"` after asserting an `int` in `0..99`; `serve.rng.format_u(k, mix_res)` is `fmt_u` (it raises `TypeError` unless `k` is an `int`, a float, a bool or a numpy float being rejected, and `ValueError` outside `[0, mix_res)`). `serve.rng.draw_k(rng, mix_res) -> int` (`rng.randrange(mix_res)`, `TypeError` unless `mix_res` is an `int`) remains **only a test helper for synthetic rows and is never used in production play**. Tier C (the SolverBot) keeps the continuous `u = m / 2**53` with a strict `cum > u` rule over the oracle's `freq_used` (`oracle_api.md` 5.1 `draw_action`); the integer grid is the LLM tiers' rule. T3 tests the helpers.

## 8. Table-dropout flag

| Field | Meaning |
|---|---|
| `dropout.p_blind` | dataset-level probability that `[SOLVER]` is hidden: 0.25; **1.0 for `gold_only` rows** (so the rule below hides the block without an exception) |
| `dropout.drop_u` | `(U64(f"{dataset_seed}\|{row_id}\|drop") % 10000) / 10000` (a pinned vector is in 5.6) |
| `dropout.solver_visible` | `drop_u >= p_blind` |

Per-row independent Bernoulli keeps incremental builds consistent. Acceptance (T9): in every (street x label_source x state_source) stratum of `full` rows with n rows, the blind fraction satisfies `|frac - 0.25| <= 4*sqrt(0.1875/n)` (about 8.7 points at n = 400, 1.7 points at n = 10,000), and the same bound holds for the dataset as a whole; `gold_only` rows are excluded from T9. In blind rows, `reasoning.think` states its mix as an estimate and cites only prompt-visible facts (rule R15, enforced by the claim verifier of `faithfulness_checks.md`, D3).

## 9. Label store, extraction and sampling policy

### 9.0 Solve planner and compute budget

The planner decides which solves run and records the probability `p_solve` of each; it is deterministic given `planner_seed`. It exists because the compute budget, not the schema, bounds the dataset: `docs/spike/RESULTS.md` measures a 200 bb single-raised flop-root solve at 264-416 s (two converged boards; three more did not converge inside 480 s), against 0.1-0.7 s for a turn-root solve. About 3,000 flop-root solves would take about 417 machine-hours at the planning value `T_f` = 500 s (about 283 h at the 340 s median of the two converged boards, which is a median of two values); the plan below needs far fewer. `T_f` is a planning guess **(TBD-spike)**: five boards bound neither the mean nor the median over all classes.

**Solve units.** A unit is (flop class, preflop line, stack depth). At 200 bb the lines are the single-raised pot `r250c` (root pot 500, effective stack 19,750), the 3-bet pot `r250r900c` (1,800; 19,100) and the 4-bet pot `r250r900r2100c` (4,200; 17,900), mixed 70 / 25 / 5 % **(TBD-spike; 3-bet and 4-bet trees are an order of magnitude smaller, RESULTS.md: 2.2 GB against 21 GB)**. The root ranges come from the preflop solution's reach vectors of the line (class reach copied to every combo, then board-blocked combos zeroed, `action_translation.md` AT-23).

**Unit selection.** Classes come from the split in use (train classes for a training dataset, val classes for the validation build, test classes for `test_blueprint`). For each line `L` the quota `n_L` is the largest-remainder split of `n_f` over the line mix (ties to the earlier line): 667 gives 467 / 167 / 33, 67 gives 47 / 17 / 3, 50 gives 35 / 13 / 2. It is spread over the 18 texture strata of 11.2 proportionally to the stratum's class count in that split (largest remainder), and within stratum `s` the `n_{L,s}` classes are those with the smallest `H("plan1", [str(planner_seed), line, flop_class])`. Selection is class-uniform, **not** multiplicity-weighted (diversity; the multiplicity 24/12/4 enters `reach_deal` through `N_raw`, 9.5). `p_solve = n_{L,s} / N_s` with `N_s` the class count of stratum `s` (1.0 when the quota exhausts the stratum; a shortfall is not redistributed). A selected unit that is later dropped (9.0b) is not replaced; surviving units keep their `p_solve`, the probability of having been selected.

**Budget rule.** Inputs, all in `manifest.planner.<set>` (9.8):

| Input | Meaning | Planning value (all **TBD-spike**) |
|---|---|---|
| `N_target` | postflop rows wanted from this set; for `train` it counts the `train` and `replay` rows of train classes together (preflop rows are extra, 9.6) | 40,000 (`train`), 4,000 (`val`), 3,000 (`test_blueprint`) |
| `r_role` | **measured rows per accepted solve** of each role: `flop_root_all`, `flop_root_flop_only`, `turn_root` (`rows_per_solve_measured`) | 60 / 60 / 40 until the pilot below |
| `B_solve` | per-solve row quota of E1, at most 60 | 60 |
| `T_f` | mean wall seconds **per accepted flop-root solve**: the total wall time of all attempts, including attempts discarded for exploitability above 5% pot (E6) or stopped at the wall cap (9.0b), divided by the number of accepted solves | 500 s (`train`, `val`), 900 s (`test_blueprint`, which solves to 0.5% pot) |
| `T_t` | the same for a turn-root child solve, including hand-off, walk and pack | 3 s (0.1-0.7 s for the solve alone) |
| `u`, `W_max` | share of machine time spent solving; wall-clock limit in days | 0.8; 7 |

`B_solve <= 60` is a diversity cap, not a hardware limit: all rows of one solve share one board and one pair of ranges and are strongly correlated, so beyond about 60 rows the information per extra row falls; the value is replaced by a learning-curve check of held-out loss against rows per solve at equal `N` (TBD-spike). The measured rows per solve can be below `B_solve`, because E2 caps a street at its stored node count without redistributing (a turn-root child has one turn card and far fewer than 30 turn nodes); the planner therefore divides by the measured `r_role`, never by `B_solve`. If a GPU engine (RESULTS.md section 3, 10-30 s per flop on reduced menus that are not `m1`; PLAN.md owner decision 11) is adopted later, only `T_f`, `solver_commit` and the planner table change; nothing else in this spec does. Identities: `rows = accepted solves per day * r_role * days` (138 accepted flop-root solves per day at `T_f = 500 s`, 8,294 rows per day at `r = 60`) and `wall_days = (n_f*T_f + n_t*T_t) / (86,400*u)`.

| Mode | Rule | `n_f` | `n_t` |
|---|---|---|---|
| A, single stage | every flop-root solve emits flop, turn and river rows (E1 weights 0.30 / 0.35 / 0.35, so the street shares hit 30 / 35 / 35 by construction) | `ceil(N_target / r_flop_root_all)` | 0 |
| B, hand-off | flop-root solves emit flop rows only; turn and river rows come from turn-root child solves (below) | `ceil(0.30 * N_target / r_flop_root_flop_only)` | `ceil(0.70 * N_target / r_turn_root)` |

The planner picks mode A when `wall_days(A) <= W_max`, else mode B when `wall_days(B) <= W_max`, else it **fails with the shortfall** (`N_target` must be cut or `W_max` extended, an owner decision; no silent shrinking). The flop-root fraction `n_f / (n_f + n_t)` is an output of this rule (1.0 in mode A, below 0.30 in mode B), not a constant. At the planning inputs:

| `N_target` | Mode | `n_f` | `n_t` | flop-root hours | turn-root hours | wall days (u = 0.8) | Chosen with `W_max = 7` |
|---|---|---|---|---|---|---|---|
| 40,000 | A | 667 | 0 | 92.6 | 0 | 4.82 | yes (SRP / 3BP / 4BP quotas 467 / 167 / 33) |
| 40,000 | B | 200 | 700 | 27.8 | 0.58 | 1.48 | no (not needed) |
| 300,000 | A | 5,000 | 0 | 694.4 | 0 | 36.17 | no |
| 300,000 | B | 1,500 | 5,250 | 208.3 | 4.38 | 11.08 | no: fails at `W_max = 7`; needs `W_max >= 11.1` or fewer rows |

Raise `B_solve` (up to 60) before adding solves; the 40,000-row first dataset therefore needs 667 flop-root solves, not thousands (deviation D-2 of 1.1).

**Validation and held-out builds** use the same function with their own inputs (`manifest.planner.<set>`). `val`: `N_target = n_val_target = 4,000` rows from val classes, mode A, `n_f = 67` (line quotas 47 / 17 / 3), 9.3 machine-hours, 0.48 wall days. `test_blueprint`: 3,000 rows from test classes with `B_test = 60`, `n_f = 50` (35 / 13 / 2), `T_f = 900 s`, 12.5 machine-hours, 0.65 wall days. Training, validation and `test_blueprint` together take about 6 wall days at the planning inputs. The `noise_floor` replicates re-solve the parent solves of its 500 spots (at most the 50 `test_blueprint` solves, 12.5 more machine-hours at the planning `T_f`) and wait for `frame_override` (5.7). The `test_onpolicy` and `test_offtree` solves are budgeted in 9.0b.

**Pilot and iteration.** The planner runs twice. The first run uses the planning values and fixes only the **pilot**: 20 accepted solves per role, built with the real extractor (they count toward the dataset). The second run replaces `r_role`, `T_f` and `T_t` by the pilot's measurements and fixes `n_f` and `n_t`. If the finished build holds fewer than `0.97 * N_target` rows, a **top-up round** adds `ceil(shortfall / r_role)` solves per role, taking the next units in each stratum's hash order; every round is recorded in `manifest.planner.<set>.rounds`, rounds stop when the target is met or `W_max` is reached, and a top-up never rewrites emitted rows (rows of earlier rounds keep their `p_solve`, which is informational for training rows, E8). The held-out sets have no top-up rounds (9.0b rule 2). T25 checks this iteration, not only the closed form.

**Range hand-off for turn-root child solves (mode B and later epochs).** While the parent flop-root session is alive (`keep_session`), the extractor picks the parent's share of hand-off roots. **Allocation:** the `n_t` children are spread over the `n_f` parents exactly: parents are ordered by `H("plan1", [str(planner_seed), "handoff", parent solve_hash])`, parent `j` gets `floor(n_t / n_f)` roots plus one more if `j < n_t mod n_f` (700 children over 200 parents: 3 each, and 4 for the first 100), and the count is stored as `meta.handoff_count`. Using `ceil(n_t / n_f)` per parent would overshoot (2.33 rounds up to 3 per parent, 4,500 instead of 3,500 children at 300,000 rows). Candidates are the (flop line, turn card) pairs where the flop line is any action sequence that ends the flop street without a fold (check-check, bet-call, raise-call, not all-in-called) and the turn card is a 9.4 classifier pick at that chance node; lines are drawn by the E2 systematic PPS with `b = handoff_count` and weight `chance-node node_mass^0.5` (street label `handoff`). For each selected pair the extractor calls the oracle `carry` (`oracle_api.md` 4.6) at `history = flop line + ["deal:<turn card>"]`, which returns both seats' reach as 1,326 vectors together with `pot_after` and `stacks_after`, and writes them as absolute reach (stored reach times `root_scale`), in the **parent's solve frame**, to `solves/<parent>/handoff/<handoff_id>.npy`.

**Frame of a child.** A turn-root child is solved in its **own** root-board-canonical frame (5.1: the board-only canonical permutation of flop plus turn), which differs from the parent's flop-canonical solve frame whenever the flop has a nontrivial stabiliser (two-tone, monotone and paired flops). The extractor therefore permutes the carried vectors before building the request: `q` = the board-only canonical permutation (5.2, lowest index on ties) of (parent-frame flop, parent-frame turn card); the child ranges are the carried vectors permuted by `q` with the rule of 5.5; `q` is stored as `meta.parent.parent_to_child_perm` (4-letter notation of `canon.perm`, position = parent-frame suit); and `meta.parent.turn_card` is a card of the **parent's** solve frame. `root_range_hash`, and through it `ids.range_id` and `solve_hash`, are computed on the vectors **after** this permutation, as sent. The permutation is chosen by the lowest-index rule, so two implementations agree only if they apply it identically; T27 checks that the child's ranges are invariant under the stabiliser of the child's root board.

The child request is a turn-root solve with `starting_pot = pot_after`, `effective_stack` from `stacks_after`, the permuted vectors as ranges (max-normalised, quantised at 16 bits), `range_mode = exact`, `root_line_str` = the flop line, `ids.range_source = "solve:<parent solve_hash[:12]>"`, and `meta.parent = {solve_hash, handoff_id, line_str, turn_card, parent_to_child_perm}`; its `ids.range_id` carries the first 12 hex of its own `root_range_hash` (4.2). `p_solve(child) = p_solve(parent) * p_handoff`, with `p_handoff` = the PPS inclusion probability of the line (with `b = handoff_count`) times the classifier `p_pick` of the turn card. The child's `root_scale` is absolute, so `reach_deal` of its rows still contains the preflop and flop play. A hand-off labels the subgame equilibrium under the flop-equilibrium ranges, which is exactly what the live SolverBot computes on the turn, so these labels match deployed behaviour; they are not the turn strategy stored *inside* the flop solve.

**Scheduling.** A flop-root solve needs up to 22 GB (RESULTS.md) and runs alone on the 47 GB machine; turn-root children (under 0.1 GB) run between flop solves, time-sliced rather than concurrent.

### 9.0b Held-out, validation and on-policy solve budget

The planner of 9.0 sizes training solves. The held-out sets of 11.3 need solves too, at higher accuracy, and the way their failures are handled decides whether the estimators of 11.3a are biased. Every number below is **TBD-spike** until the `m1` matrix of `oracle_api.md` 9.3 has run (RESULTS.md: rainbow Ks7h2d, Qd9c4s and paired As5h5d did not reach 0.5% pot in 480 s, and 1% took 584 s on Ks7h2d).

1. **Wall cap, accuracy and acceptance.**

| Build | Target accuracy | `T_cap` per solve | Accepted if | After the cap |
|---|---|---|---|---|
| `train`, `replay`, `val` flop-root solves | 1% pot (0.5% for mined re-solves) | 600 s | `e <= 5%` pot (E6; `label_weight` per 6.4) | dropped, not replaced; counted; a top-up round may add units (9.0) |
| `test_blueprint`, `noise_floor` flop-root solves | 0.5% pot | 3,600 s | `e <= 0.5%` pot (the build target, i.e. `gate_ok` of `oracle_api.md` D12; no slack) | dropped; rule 2 |
| `test_onpolicy` flop-root solves, `test_offtree` flop re-solves | 0.5% pot | 3,600 s | `e <= 0.5%` pot (the build target, i.e. `gate_ok`; no slack) | dropped; rules 2, 4, 5 |
| turn- and river-root solves, every build | as the build | 120 s | as the build | dropped |

A solve that stops at its cap above the target but within the acceptance threshold is kept (its `label_weight` follows 6.4 and the achieved accuracy is stored in the row); this applies to `train`, `replay` and `val` only. **Held-out and regression-suite units (`test_*`, `noise_floor`, and the frozen G4 regression suite of `eval_variance.md`) are accepted only if `e <= the build target` (0.5% pot), that is `gate_ok`** (cross-spec resolution v1.3), because `eval_variance.md` 2.4 rule 4 and `oracle_api.md` D12 admit no slack for any held-out spot; a unit between 0.5% and 1% pot is dropped and counted by rule 2. If the 10% drop gate of rule 2 fails, `T_cap` is raised, not the acceptance threshold. No retry is made inside a build (a retry would change `p_solve`).

2. **Failure semantics of held-out sets.** A held-out unit (class, line) that is not accepted is never ignored silently. (a) `manifest.sets.<set>` stores `n_solves_attempted`, `n_solves_dropped` and the drop rate `d_s` per texture stratum. (b) **Gate:** the overall drop rate and the drop rate of every stratum with at least 10 attempts are below 10%; otherwise `T_cap` is raised (never the acceptance threshold, 1 above) and the set is rebuilt. (c) **Estimand.** Dropping is not random across textures (the failures are the large rainbow flops), so the surviving units estimate the loss on *the boards that solve within the cap*, not on all test boards. The survivors are a uniform subsample of the selected units of their stratum, so `p_solve = n_{L,s} / N_s` is unchanged (it is the probability of having been selected), but the population the Horvitz-Thompson sum stands for shrinks: `W_split` of 11.3a becomes `W_split_eff = sum_s W_s * (1 - d_s)` with `W_s` the raw-flop share of the test classes of stratum `s` and `d_s` its drop rate, and the estimator divides by `W_split_eff`. Reports say that non-converging boards are excluded and print `d_s` (deviation D-4). A dropped solve emits no rows; a solve is never dropped after its rows were drawn.

3. **Tree identity and memory.** The data layer checks each solve response against the `oracle_tree_hash` of the dataset's menu. A response for another tree (the oracle's `m1s` retry, `oracle_api.md` 4.10) or an out-of-memory status drops the solve with the reason `menu_fallback` or `oom` in `manifest.build.solves_dropped`, and for held-out sets the unit enters rule 2. Dataset builds disable the retry on the oracle side (X12); the check is the backstop (deviation D-5).

4. **`test_onpolicy`.** Every flop decision of every played hand needs a labelled flop-root solve, and planted flops almost never repeat, so a solve per hand (hundreds of seconds each, thousands per model version) is not affordable. The set uses a **fixed on-policy class universe** `F_op`: `n_op_classes = 100` test classes, chosen once, stratified over the 18 strata proportionally (largest remainder) by the smallest `H("op1", ["split_v1", flop_class])`, stored in `splits/split_v1.json` as `onpolicy_classes` and covered by `split_sha256`. For every class of `F_op` and each of the three preflop lines, the flop-root solve is run **before any play**, with the *line ranges* floored (the preflop solution's reach of the line with the 0.001 floor of 6.5; `range_source = <pf_run_id>`, `range_mode = floored`; not agent-specific tracker ranges, so the solve is identical for every model version and is cached by its `solve_hash`): at most 300 solves, about 75 machine-hours at a planning 900 s, run once and reused by every version. Units dropped by rule 2 leave the universe, and the universe for play is the set of classes whose three line solves all succeeded. The harness plants the potential flop of each hand uniformly among the raw flops of those classes (still revealed only if the hand gets there), so the estimand of 11.3a is the loss per hand of the population "flop in `F_op`". A flop-street decision is labelled from the stored node of its (class, line) solve at its history (the bot plays menu actions; an off-menu human action belongs to `test_offtree`). Hands whose preflop line is none of the three solved lines (a limp, a 5-bet, an off-menu size) have unlabelled flop decisions: they are **removed from the numerator and from `n_hands`**, and their share is reported (the estimand is "hands whose preflop line is one of the three solved lines"); a share above 2% is reported as a defect of the agent's preflop play. Turn and river decisions are labelled by a root solve from the start of the street with tracker ranges (`range_source = trk:<run_id>`, 0.1-0.7 s each), not by the flop solve.

5. **`test_offtree`.** Turn and river rows cost one live-tree re-solve per row (0.1-0.7 s). A flop-street off-tree decision would cost a flop-root re-solve per decision, so flop rows come from **one re-solve per (class, inserted size)** with the real size inserted as the first aggressive action, and each such solve emits up to 30 rows: distinct hero hands at the single node after the inserted action, chosen by E3's hand choice without replacement. The street mix of the 1,500 rows is fixed in the manifest (`sets.test_offtree.street_mix`; planning 20% flop, 40% turn, 40% river), so the flop cost is 300 rows = 10 solves x 30 rows, independent of the sampler; none of the numbers depends on E2-E4.

6. **Measured inputs.** Every build records, per set and role, the attempted and accepted solve counts, the accepted-solve wall times (`T_f`, `T_t`), the rows per accepted solve and the drop reasons in `manifest.planner.<set>` and `manifest.build.solves_dropped`; the planner of 9.0 reads them for the next build ("Pilot and iteration").

### 9.1 Oracle-to-store contract

One solve at the flop root, turn root or river root is run to the target exploitability. **Stored in the label store**: every non-terminal, non-chance node on the selected runouts (9.4), both seats, every valid hand. **Emitted as rows**: a sample (9.5). Nothing prevents later epochs from emitting more rows from the same store without a re-solve. Rows are always built **from the store** (one code path); there is no second "unquantised" path.

Who does what (the pipe never carries node arrays):

1. `data/` builds a `solve` request in the solve frame (5.1) and sends it to `hu-oracle` with `output.keep_session = true`; the response carries only the summary (iterations, exploitability, status, timings, `num_hands`).
2. `data/` sends `walk` with `root_history: []`, `streets`, `fields: [actions, strategy, action_ev_net, combos, reach]`, `equity_at: "all"`, `encoding: {strategy: "u16", action_ev_net: "f32", combos: "f32", reach: "f32", equity: "u16"}`, `max_nodes`, `street_quota`, `min_reach_mass`, an explicit **runout allowlist** `deals` (a list of runouts, each the cards still to be dealt at the walk root: `[turn, river]` pairs at a flop root, `[river]` at a turn root; the runouts selected by 9.4) and `out_path = solves/<solve_hash>/walk.jsonl`; the oracle writes one node record per line (arrays aligned to `game.hands`, `ev_baseline` in chips per seat) and replies with `{n_nodes, bytes, path, truncated, truncated_reason}`. Gross EV is formed in the data layer (6.2).
   **`street_quota`** is derived from the E1 role weights (9.5), restricted to the streets present, so that the stored node mix by street matches the row allocation: `flop_root_all` `{flop: 0.30, turn: 0.35, river: 0.35}`, `flop_root_flop_only` `{flop: 1.0}`, `turn_root` `{turn: 0.5, river: 0.5}`; the oracle's default is 0.4 / 0.35 / 0.25 (`oracle_api.md` 4.6) and would shift the stored mix away from the E1 weights. The oracle redistributes the unused quota of an exhausted street (4.6 rule 2). A `truncated_reason` of `"quota"` counts as truncated, like `"max_nodes"` and `"min_reach_mass"`: T7 checks `truncated_reason == null` for every `test_blueprint` solve, which is walked with `max_nodes: null` (unbounded: quotas disabled, no `max_nodes` truncation, the walk covers every node of the selected runouts; `oracle_api.md` 4.6) and therefore without a quota.
3. `store.pack(walk.jsonl, summary) -> arrays/*.npy + nodes.jsonl.zst + meta.json` (9.2), after which `walk.jsonl` is deleted.
4. `rows.build(store, node_id, hand)` builds rows (6.3, 9.5).

**Cross-spec requirements.** This spec depends on, or fixes, the following in sibling specs. Status is as read in the sibling files at the time of this revision; each owner must align the open ones, and the oracle spec's own mismatch table lists the same items from its side.

| Id | Spec | Requirement | Used by | Status |
|---|---|---|---|---|
| X1 | `oracle_api.md` | `walk` accepts the `deals` allowlist (the extractor's runout classifier, 9.4, replaces the oracle's own `sample` stratification) | 9.1, 9.4 | accepted (4.6) |
| X2 | `oracle_api.md` | `walk` returns `equity` for every node (`equity_at: "all"`); the spike measures its cost (F15) | E3 | accepted (4.6) |
| X3 | `oracle_api.md` | `walk` `encoding` with `action_ev_net` as `f32` (the default `i16` chips is quantised at 0.01 bb and would break T10b) and `strategy` as `u16`; the node record carries `ev_baseline` in chips, so no gross field is needed | 6.3, T10b | accepted (4.6 `encoding`) |
| X4 | `oracle_api.md` | `oracle/menus.json` adopts the entry form and permille thresholds of 4.5; `tree_hash` is the function of 4.5 rule 2 (`oracle_api.md` 4.10) | T18 | accepted (4.10) |
| X5 | `oracle_api.md`, `faithfulness_checks.md`, `eval_variance.md` | EV naming of 6.2: two named quantities, `ev_gross_bb` (rows, `[SOLVER]`, claims, UI; fold = 0) and `ev_net_bb` (oracle API, audit tables, Tier B check, eval); `oracle_api.md` D8 states the split; `faithfulness_checks.md` freezes `SolverView.ev_convention = 'from_node'`; `eval_variance.md` and `hand_history_schema.md` store net and need no change | 6.2, T24 | **closed (v1.3)** |
| X6 | `oracle_api.md` | `control.frame_override` (5.7): defined in `oracle_api.md` 4.3 rule 13 (test T31 there); a named Stage 0a deliverable, owner the `oracle/` owner, implementation due end of Stage 0a (target 2026-10-30, TBD-spike). Until the code lands, T6, T15 and the noise-floor set are skipped with `SKIP_FRAME_OVERRIDE_MISSING`, and an interim cache-bypass replicate gives a lower bound only | T6, T15, noise floor | **closed (v1.3; implementation pending)** |
| X7 | `oracle_api.md` | `patch_id` in `hello` and in the `solve` summary; the cache partition includes it | `solve_hash` | accepted (`SolveSummary.patch_id`) |
| X8 | `action_translation.md` | the raise cap counts non-all-in raises after the opening bet (`oracle_api.md` 4.3 rule 4) | 4.6 step 5 | accepted (its D8 states the oracle's definition) |
| X9 | `eval_variance.md` | the held-out sets map as follows (cross-spec resolution v1.3): EV `blueprint` = SS `test_blueprint` (bb/100 by 11.3a with `W_split_eff`); the gated EV `on_policy` set = SS `test_onpolicy` built from the incumbent (`set.model_version` = incumbent) and scored for the candidate through `L_i` = expected loss under the candidate's marginal; EV `cand_on_policy` = `test_onpolicy` built from the candidate (non-gating); EV `off_tree` = `test_offtree`. `eval_variance.md` 7.2's `d_g` formula applies only to the off-tree set (`d_g = f_kind`, supplied by `eval_variance.md`) and to the preflop set. `eval_variance.md` adopts `hand_ref`, the estimators of 11.3a (including the surviving-universe `W_split_eff` and the on-policy class universe of 9.0b) and the `n_hands` and `w_split` of the set manifests (9.8); D-3 closes when `eval_variance.md` supplies `f_kind` | 11.3a, 9.0b | **closed (v1.3)**, except the `f_kind` model |
| X10 | `eval_variance.md`, `solverbot_mvp.md`, `hand_history_schema.md` | this spec is authoritative for the split: one split, `splits/split_v1.json` of 11.2 (flop class, stratified 12% test / 8% val); one cluster id, `ids.flop_class`, which `eval_variance.md` `cluster_id`, `hand_history_schema.md` `board_cluster_id` and `solverbot_mvp.md` `canon_board_cluster` all equal (no `F0412` form, no hash-of-flop cluster); `eval_variance.md` 7.3 uses `split_of(flop_class) -> train\|val\|test` from the file; its frozen G4 regression suite (`regression5k`, never trained on) is drawn from `val` classes; `hand_history_schema.md` `heldout_spots` mirrors the entry kinds of 11.4 (`kind`, `value`, `set_name` for `flop_class`, `spot_hash`, `node_hash`, `board_hash`, `board_set_hash`) and `solverbot_mvp.md` `heldout_blocklist` is a loader of the same file; `hand_history_schema.md` describes `spot_hash` by 5.4 (tree and range identity); preflop has no cluster | 11.2, 11.4 | **closed (v1.3)** |
| X11 | `prompt_template_v1.md`, `faithfulness_checks.md` | **Printed EV precision, `draw:` grammar and claim formats**, fixed by `faithfulness_checks.md` 0.1 R1-R4, R6 and R19 (cross-spec resolution v1.3): all printed EVs have two decimals (`ev=-?\d+\.\d\d`); the `draw:` line is `draw: u=0.61 k=61; cum: check 45, bet:825 100, allin:19375 100; pick bet:825 (first cum above 61)` inside a `{cN\|...}` wrapper; claims are the `claims_v2` arrays `[id,t,v,a,src]` on the `claims:` line (fractions for probabilities, integer percents for mixes, two-decimal bb for EV, card values without spaces). `prompt_template_v1.md` adopts these; this spec's section 12 and the example row follow them | 12, R15, 16 | **closed (v1.3)** |
| X12 | `oracle_api.md` | dataset builds disable the `m1s` retry (4.10), or the solve summary reports the tree identity so that the data layer can drop the solve (9.0b rule 3) | 3, 4.5 rule 7, 9.0b | open |
| X13 | `oracle_api.md` | `walk` is called with a `street_quota` derived from the E1 role weights; a `quota` truncation counts as truncated | 9.1, T7 | accepted (4.6 `street_quota`, `truncated_reason`) |
| X14 | `oracle_api.md` section 6 | the preflop module writes `table.json` with `pf_run_id` as defined in 4.2 (`pfcfr_` + 12 hex of its own SHA-256 with the id value blanked): `oracle_api.md` 6.6 item 1 and T33 define the writer, `PreflopSolution.pf_run_id` and `preflop_runs.json` | 4.2, 9.8 | **closed (v1.3)** |

### 9.2 Store formats

`meta.json` (one per solve):

| Field | Meaning |
|---|---|
| `store_v` | 1 |
| `solve_hash`, `solve_rev`, `hash_v`, `oracle_spot_hash` (the oracle cache key), `oracle_sigma` | identities |
| `solver_commit`, `solver_patch_id`, `protocol`, `git` | provenance of the code |
| `depth_chips`, `menu_id`, `bet_menu_hash`, `oracle_tree_hash`, `tree_id`, `add_lines`, `remove_lines` | tree identity |
| `range_source`, `range_mode`, `root_street`, `root_line` (list of history entries of 4.3.1 before the root), `root_line_str`, `solve_frame_board`, `solve_perm` (raw to solve, or null), `frame_override` (null or a permutation, 5.7), `parent` (null or the hand-off record `{solve_hash, handoff_id, line_str, turn_card, parent_to_child_perm}` of 9.0: `turn_card` is a card of the parent's solve frame and `parent_to_child_perm` the permutation applied to the carried vectors), `handoff_count` (null or the number of hand-off roots this parent was allotted), `replicate_kind` (null, `frame_override` or `interim_cache_bypass`, 5.7) | spot identity |
| `root_pot`, `root_eff_stack`, `quant_bits`, `root_range_hash`, `root_scale` (`{oop, ip}`: the factor that max-normalisation divided out, so absolute reach = stored reach x scale) | root |
| `compression` | bool |
| `target_pot_frac`, `achieved: {chips, pot_frac, iterations, status}` | accuracy |
| `wall_ms`, `solve_ms`, `extract_ms`, `peak_ws_bytes`, `threads` | cost |
| `z_root` | `Z` at the solve root (9.3) |
| `selected_runouts` | list of `{street, board_old, card, class, orbit_size, p_pick, fill}` (9.4), the selection probabilities |
| `truncated_reason` | the walk's value (`null` = tree exhausted over the selected runouts; else `max_nodes`, `quota`, `min_reach_mass` or `timeout`; any non-null value counts as truncated) |
| `sampler_seed`, `n_nodes`, `n_nodes_by_street`, `bytes`, `created_at` | bookkeeping |

`arrays/` (all little-endian, ragged over nodes; node `n` owns the slices given by its `nodes.jsonl` record):

| File | dtype, shape | Content |
|---|---|---|
| `root_range_oop.npy`, `root_range_ip.npy` | float32 [1326] | the dequantised root ranges as sent |
| `hero_combo.npy` | uint16 [H] | combo index of each valid hero hand, solve frame |
| `freq.npy` | uint16 [F] | `round(65535*freq)`, action-major within a node (`F = sum a_n * n_hero_n`); the row's `freq` is printed from it as `u16/65535` |
| `ev_net.npy` | float32 [F] | the walk's `action_ev_net` verbatim, in chips, action-major; the node's `ev_baseline_chips` (in `nodes.jsonl`) turns it into the gross value `ev_bb = (ev_net + ev_baseline_chips) / 100` (6.2); float32 because int16 chips lose resolution and the gross EV reaches the chips in play (about +400 bb) |
| `equity.npy` | uint16 [H] | `round(65535*equity)` |
| `reach_hero.npy`, `count_hero.npy` | float32 [H] | `combo_reach` and `combo_count` (float32: float16 loses precision at counts of a few hundred and underflows below 6e-5) |
| `vil_combo.npy`, `reach_vil.npy` | uint16, float32 [V] | villain's valid hands and reach, for `Z`, `reach_deal` and the sampler |

`nodes.jsonl` record: `{node_id, node_path, street, actor ("oop"|"ip"), history_str, board_solve_frame, pot, stacks:{oop,ip}, ev_baseline_chips, actions:[{id, solver_action}], n_hero, n_vil, h_off, v_off, f_off, z_node, node_mass, runout:{turn,river,p_runout}}`.

Row values are read from the store and formatted by `canonical_dumps`; T10 checks that rows equal the store exactly, and T10b checks the store against the raw `walk.jsonl` (freq within 2e-5, `ev_net` and reach bit-identical because the store keeps the walk's `f32` values verbatim; the row's `ev_bb` is computed from them in float64 and printed at 4 decimals, so it is within 0.5e-4 bb of the exact sum).

**Storage budget (TBD-spike).** A flop-root range has about 520-770 hands per seat (RESULTS.md: 522 and 773 on Ks7h2d), so the budget uses 650 hands per seat and 3 actions per node: frequencies 3.9 KB, EVs 7.8 KB, equity 1.3 KB, reach and count 5.2 KB, hand ids 2.6 KB, villain reach 2.6 KB = about 23.4 KB per node. `max_nodes = 1,000` is then about 23 MB per solve (the gate is <= 25 MB per solve and <= 90 GB per dataset; 2,000 nodes would be 47 MB and fail it), and 667 solves are about 16 GB. **Truncation.** The oracle's walk is best-first by node probability (`oracle_api.md` 4.6 rule 1), so when `max_nodes` binds the lowest-probability nodes are the ones dropped and `meta.truncated_reason` says so. The sampler then runs on the **stored node set**: its inclusion probabilities are conditional on that set, and the estimators of 11.3a are valid for the stored part of the tree only. Therefore `test_blueprint` solves are walked **without** `max_nodes` (exhaustive over the selected runouts; the held-out set is small enough to afford it) and `meta.truncated_reason` must be null for them, a `quota` truncation included (T7).

### 9.3 Node mass

`Z_node = sum_h normalized_weights(hero)[h]`, computed as `math.fsum(float(np.float32(v)) for v in count_hero[node slice])` in index order (never `np.sum`: its pairwise and SIMD summation order differs between numpy versions and machines, and `node_mass` decides the PPS inclusion probabilities and the hash-ordered selection, so a rebuild on another machine could select other nodes); `Z_root` likewise. This equals the same sum for the villain (both are the sum over compatible pairs of `w_hero * w_villain`), so `Z` does not depend on the seat. `node_mass(node) = Z_node / Z_root`: the share of root compatible-pair weight that still reaches the node under the solver strategies, **given the dealt runout cards** (it includes card removal but not the probability of the runout itself, which is carried by `p_runout` and `reach_deal`). The product of the two players' sums over their root sums is `Z^2` and is the wrong normaliser.

### 9.4 Runout selection (a flop solve enumerates up to ~49 x 48 runouts; most are near-duplicates)

Store and sample only a set of runouts per flop solve: `n_turn = 6` turn cards, and `n_river = 2` river cards per selected turn **(both TBD-spike)**. Turn-root and river-root solves store all their own runouts below the root. Selection is a pure function of (`solve_hash`, `sampler_seed`, the board so far):

1. **Candidates.** For a board `B` (3 cards before a turn, 4 before a river) the candidate cards are the cards not on `B`, grouped into suit-isomorphism orbits under the stabiliser of `B` (suit permutations that map the flop to itself as a set and keep the turn card); the representative is the orbit's lowest card id in the solve frame.
2. **Classifier** (total, first match wins; one function for both streets), for a card `c` against the old board `B`: (1) `pairs_board`: `c.rank` equals a rank of `B`; (2) `flush_card`: `B` has at least 2 cards of `c.suit`; (3) `straight_card`: `W(B+c) >= 4 and W(B+c) > W(B)`, with `W(R)` = the largest number of distinct ranks of `R` inside any window of 5 consecutive ranks (the ace counts as rank -1 as well as 12); (4) `overcard`: `c.rank` is above every rank of `B`; (5) `blank`.
3. **Pick.** Each non-empty class gets one pick, namely its representative with the smallest `int(H("runout1", [solve_hash, str(sampler_seed), canonical(B), card]), 16)`. If there are more picks to make than non-empty classes (`n_turn = 6` against at most 5 classes), the extra picks go one at a time to classes in order of decreasing number of representatives (ties: classifier order), each class's next-smallest-hash representative, until the quota or the candidates run out; these are flagged `fill: true`. If there are fewer picks than non-empty classes (`n_river = 2`), the classes are ordered by `H("runout1c", [solve_hash, str(sampler_seed), canonical(B), class_name])` and the first `n` are used.
4. **Selection probability** of a picked representative: `p_pick = P(class chosen) * m_class / n_reps_class`, with `P(class chosen) = min(1, n / n_nonempty_classes)`, `m_class` the picks made in that class and `n_reps_class` its representative count. It is recorded per pick in `meta.selected_runouts`. A row's `p_runout` is the product over the pick(s) on its path: a turn node uses the turn pick's `p_pick`, a river node uses the turn pick times the river pick.

### 9.5 Sampling policy (emission)

Parameters are per dataset and written to `manifest.json` (9.8) **(all TBD-spike unless stated)**. Row emission from one solve in one sampling epoch (`sample_epoch` = the index of a dataset build pass over the label store) has these steps; all selection probabilities are exact, so they can be stored. Every hash-derived draw uses `UNIF` (2.8) with the fields `[solve_hash, str(sampler_seed), str(sample_epoch), ...]` shown below, so epochs differ and a rerun is reproducible.

| Step | Rule |
|---|---|
| E1 street quota | `B_solve` rows per solve per epoch (60 in the default plan, in practice the measured rows per solve, 9.0). Allocate them to streets by largest remainder (ties to the earlier street) with the weights of the solve's **role**, renormalised over the streets present: `flop_root_all` 0.30 / 0.35 / 0.35 (a flop-root solve at `B_solve = 60` gives 18 / 21 / 21), `flop_root_flop_only` 1 / 0 / 0, `turn_root` 0 / 0.5 / 0.5 (30 / 30). There is no `river_root` role in v1: no planner mode produces a river-root solve for dataset rows (on-policy river decisions use 9.7). The role follows from the planner mode (9.0), and the same weights are the `street_quota` of the `walk` request (9.1). Preflop rows are generated separately (9.6) |
| E2 node choice | within a street with quota `b`, draw `b` nodes by **fixed-size systematic PPS sampling** on weights `x_i = node_mass_i^gamma`, `gamma = 0.5` (flattening; 1.0 for `test_blueprint`), pseudocode below. `p_node = pi_i` exactly. At most one row per node per epoch. The quota is capped at the number of stored nodes of the street (`b = min(b, n_nodes)`); a shortfall is **not** redistributed |
| E3 hand choice at a node | candidates are the valid hands with `reach_class = on_path` (an exact solve skips every hand with `combo_reach < 0.02`; a floored solve keeps all; the `test_blueprint` sampler of E8 uses all valid hands). The diversity key of a hand is `(equity quintile, top-frequency action, mixed flag)`, definitions and pseudocode below. One row is drawn per node: pick the stratum (mixed or pure), then a key uniformly within it, then a hand within the key proportional to `combo_share` |
| E4 mixed emphasis | the mixed stratum is chosen with probability 0.4 and the pure one with 0.6 when both are *available*; if only one is available it is chosen with probability 1. A stratum is **available** when it holds at least 10 hands at the node (a stratum, not the node); if neither does, every non-empty stratum counts as available. So **in expectation** 40% of the rows drawn at nodes where both strata are available are mixed-hand rows (nodes with a single available stratum, the caps and the dedup of the two-pass build move the realised share either way). `p_key = P(stratum) / n_keys_in_stratum`, `p_hand = combo_share_h / sum_{g in key} combo_share_g` |
| E5 caps across the dataset | applied in pass 2 of the two-pass build (below): per `node_hash` at most `K_node = 6` rows (across epochs); per `flop_class` at most `max(8, 0.004 * N_target)` rows (160 at `N_target = 40,000`; with 667 solves over 1,418 train classes the cap is not expected to bind, TBD-spike); per `spot_hash` at most one row per `sample_epoch` (the same `spot_hash` may recur in later epochs with a new `row_id` and a new `k`, and counts against the caps). `replay` rows (11.3) count toward the caps |
| E6 exploitability filter | reject any candidate with `e > 0.05`; otherwise `label_weight` per 6.4 |
| E7 no suit duplicates | applied in pass 2: candidates are keyed by `spot_hash` (which contains the tree and the range identity, 5.4); two raw spots that differ only by suit names collapse into one (keeping the lower `exploitability.pot_frac`, ties to the lower `row_id`). Spots that differ in range identity (blueprint, hand-off, tracker, floored) never collapse |
| E8 inclusion probability **(TBD-spike)** | every emitted row stores the factors and their product: `inclusion_prob = p_solve * p_runout * p_node * p_key * p_hand`, where `p_solve` is the planner's probability of having this solve (9.0), `p_runout` 9.4, `p_node` E2, `p_key`/`p_hand` E4. These are exact for the sampler stage only: the caps E5 and the dedup E7 are not accounted for, and a truncated store (9.2) makes them conditional on the stored nodes. Therefore only `test_blueprint` supports unbiased on-distribution estimates by Horvitz-Thompson weighting; for training rows `inclusion_prob` is informational. `test_blueprint` uses E2 with `gamma = 1` and hand choice with `p_key = 1`, `p_hand = combo_share_h / sum of combo_share over all valid hands of the node` (no key stratification, no E4, no on-path filter, no caps, no E7), so that the weights `reach_deal / inclusion_prob` are close to constant; the estimators are in 11.3a and T21 tests them |
| E9 scale | start at about 40,000 postflop rows (mode A of 9.0: 667 flop-root solves x 60 rows, about 4.8 wall days **TBD-spike**) and scale toward 300,000 only if the learning curve is still rising: raise `B_solve` first (never above 60), then switch to mode B of 9.0 (hand-off child solves), which costs about 11.1 wall days for 300,000 rows at the planning inputs |

**Two-pass build (normative).** Emission is defined per solve, but E5 and E7 are dataset-level and order dependent: which solve is processed first would decide which rows hit a cap, and parallel workers finish in a different order on every run. The build therefore has two passes.

1. **Pass 1 (parallel-safe).** Each solve independently emits its E1-E4 candidate rows for every epoch, after the blocklist filter of 11.4 and the E6 filter; a candidate is a complete row with its `row_id`. Pass 1 keeps no cross-solve state.
2. **Pass 2 (a deterministic reduction).** (a) E7: candidates with the same `spot_hash` in the same `sample_epoch` keep the one with the lower `exploitability.pot_frac` (ties: the lower `row_id`). (b) E5: the survivors are processed in ascending order of `(sample_epoch, H("cap1", [str(sampler_seed), str(sample_epoch), spot_hash]), row_id)`, and a row is kept iff its `node_hash` has fewer than `K_node` kept rows, its `flop_class` fewer than the class cap, and its `spot_hash` no kept row in this epoch. The order depends only on row content and seeds, never on which worker finished first; epochs are processed ascending, so adding epoch `n+1` never changes which rows of epochs `0..n` are kept. The replay assignment (11.3) is applied after pass 2.

The number of candidates dropped by each step is recorded in `manifest.build.rows_dropped` (`e6`, `e7`, `e5_node`, `e5_class`, `e5_spot`, `blocklist`; the solve-level reasons of 9.0b go to `manifest.build.solves_dropped`). T16 builds the same dataset with 1 and with 8 workers and compares `dataset_hash`.

**E2, normative pseudocode.**

```python
def pps_select(nodes, b, solve_hash, seed, epoch, label):
    """nodes: [(node_id, x)], x = node_mass**gamma > 0. Returns {node_id: pi_i} for the b selected nodes."""
    b = min(b, len(nodes))
    pi, free, b_left = {}, dict(nodes), b
    while free and b_left > 0:                       # inclusion probabilities with iterative capping at 1
        S = sum(free.values())
        over = [i for i, x in free.items() if b_left * x / S > 1.0]
        if not over: break
        for i in over: pi[i] = 1.0; b_left -= 1; del free[i]
    S = sum(free.values())
    for i, x in free.items(): pi[i] = b_left * x / S if S > 0 else 0.0     # sum(pi) == b
    order = sorted(pi, key=lambda i: int(H("pps1", [solve_hash, str(seed), str(epoch), str(i)]), 16))
    u0 = UNIF("pps1s", [solve_hash, str(seed), str(epoch), label])        # label = street name (or "handoff")
    cnt = lambda x: max(0, math.ceil(x - u0))         # integers m >= 0 with u0 + m < x
    sel, lo = {}, 0.0
    for n, i in enumerate(order):                     # systematic sampling in hash order: node i is picked iff an
        hi = float(b) if n == len(order) - 1 else lo + pi[i]     # integer-shifted start point u0 + m falls in [lo, hi)
        if cnt(hi) > cnt(lo): sel[i] = pi[i]
        lo = hi
    return sel                                        # cumulative sums are float64 with the last one pinned to b; len(sel) == b is asserted
```

Because every interval has length `pi_i <= 1` and the order is a pseudo-random permutation fixed before `u0` is drawn, node `i` is selected with probability exactly `pi_i` and exactly `b` nodes are selected.

**E3, normative definitions.** All draws use `UNIF("e3s" | "e3k" | "e3h", [solve_hash, str(sampler_seed), str(sample_epoch), str(node_id)])`.

```python
def equity_quintile(hands):            # hands: [(combo_idx, equity_u16, share)], equity_u16 = the stored uint16, shares sum to 1 over the candidates; combo_idx in the solve frame
    cum, q = 0.0, {}
    for combo_idx, eq, share in sorted(hands, key=lambda h: (h[1], h[0])):     # ascending equity, ties by combo index
        q[combo_idx] = min(4, int(5 * (cum + share / 2))); cum += share        # a hand straddling a quintile edge goes by its midpoint
    return q

top_action = argmax over the stored uint16 frequency integers, first in LEGAL order on ties        # NOT best_action (argmax EV)
mixed      = Decimal(max printed freq) <= Decimal("0.85")           # 2.12: decided on the printed string fmt(u16/65535, 6), the same function as R19
key        = (equity_quintile, index of top_action in LEGAL, mixed)
# stratum draw:    mixed iff UNIF("e3s", ...) < 0.4 when both strata are available, else the available one
# key draw:        keys of the stratum sorted ascending; key index = floor(UNIF("e3k", ...) * n_keys)
# hand draw:       hands of the key in ascending combo index; inverse CDF of combo_share with UNIF("e3h", ...)
```

`sampling` object: `{"stratum":string,"p_solve":float,"p_runout":float,"p_node":float,"p_key":float,"p_hand":float,"inclusion_prob":float,"sample_epoch":int,"sampler_seed":int}`; `sampler_seed` equals `provenance.generator.sampler_seed` (R19). `stratum` has the format `<street>|<facing>|<mixed|pure>`, `mixed` iff the largest printed `freq` of the row is at most 0.85 (`Decimal`, 2.12), and `facing` is computed from the history, with `A` = the bet, raise and all-in actions already made on the current street (preflop blinds are not aggressive actions, so an open is the first raise): hero faces an all-in (the last action of `A` is an all-in; this takes precedence, so a jam over an open is `allin-facing`) -> `allin-facing`; else `A` empty and nothing yet on the street (hero opens the street or the hand) -> `first-to-act`; else `A` empty (the opponent checked, or the BB option after a limp) -> `check-to-hero`; else `len(A) == 1` -> `bet-facing` (preflop: the BB facing the open); else `raise-facing` (a raise of a bet; preflop a 3-bet or 4-bet). `sampling` is null for `gold_only` rows; preflop rows carry `p_* = 1.0` and `inclusion_prob = 1.0`.

#### Reach from the deal (`reach_deal`)

`reach_deal` (top-level float or null) is the probability, per dealt hand under equilibrium play by both players, of reaching **this exact solve-frame state up to suit isomorphism**: (history, dealt cards, hero combo). Non-null iff `state_source == "blueprint"`, `state.street != "preflop"` and `label_source == "own_solve"` (R22); null for preflop rows, on-policy rows, off-tree rows and gold-only rows. `eval/` uses it to convert per-decision EV loss to bb/100 (11.3a). Formula, with `a_x = reach x root_scale` (absolute reach, which includes the preflop line because the root range is the preflop reach vector, and for hand-off children also the flop play, 9.0):

```
reach_deal = c_state * a_hero(h) * ( sum_{v in V(h)} a_vil(v) ) / |V(h)|
c_state    = N_raw / ( 1326 * C(50,3) * 47^[turn dealt] * 46^[river dealt] )      # C(50,3) = 19600
N_raw      = 24 / |Stab_B|
Stab_B     = suit permutations that map the solve-frame flop to itself as a set and fix the turn card and the river card (the hole is ignored)
V(h)       = villain combos disjoint from h and from the board at the node
```

`1/1326` is the prior of hero's exact hole cards, `1/19600` the exact flop given the hole, `1/47` and `1/46` the exact turn and river cards; `N_raw` counts the raw states the stored state stands for (this is where the flop-class multiplicity 24/12/4 enters).

**Why the stabiliser of the board only.** Every valid solve-frame combo `h` is its own candidate state of the sampler, so combos that are equivalent under `Stab_B` are separate rows, and each of them stands for `24/|Stab_B|` raw states: one raw board of the board's orbit paired with the one raw hole that corresponds to `h`. Taking the joint stabiliser of (board, hole) instead would give each of several equivalent combos the weight of the whole orbit and over-count them: on the monotone flop Ks9s4s the three equivalent combos AhQh, AdQd and AsQs would each carry 12 raw states instead of 4. The board-only form is the same quantity at every street, because `|Stab_B| = |Stab_flop| / |orbit of the turn card|`, so the turn and river multiplicity is included. **Check (T21c):** with all-ones ranges (`a_hero = a_vil = 1`), the sum of `c_state` over all 1,755 flop classes and all valid combos is exactly 1, and so is the sum over all classes, turn representatives and combos, and over all classes, turn and river representatives and combos.

Worked example (section 16): board Kc9d4hTc, hole AdQs. The clubs occur twice and the diamond and heart once, so a suit permutation that fixes the four cards is the identity, `|Stab_B| = 1`, `N_raw = 24` and `c_state = 24 / (1326 * 19600 * 47) = 24 / 1,221,511,200 = 1.96478e-8`; with `a_hero = 0.34` and mean villain reach `0.17`, `reach_deal = 1.96478e-8 * 0.34 * 0.17 = 1.13564e-9`, stored as `0.00000000113564247` (the reach numbers are illustrative). On-policy states have `reach_deal = null` and `eval/` uses the logged play frequencies and `hand_ref` (11.3a).

### 9.6 Preflop rows

Generated from the preflop CFR+ solution (6.6): for every emitted preflop node (at most 8 at `m1`), every one of the 169 classes (the canonical representative hole of 6.6), no sampling needed: at most 8 x 169 = 1,352 rows, about 1,000-1,352 after the `node_mass` filter **(TBD-spike)**. Preflop rows have `split = train` or `replay` (replay selection by `spot_hash`, 11.3: a node-level draw would be too coarse with 8 nodes), and are exempt from the board-grouped split; their field values (`state_source`, `sample_epoch`, `canon.perm`, `reach_deal`, ...) are tabulated in 6.6. Preflop quality is checked by exhaustive comparison against the CFR+ table (T13).

**What this means for evaluation.** A preflop decision cannot be held out by flop class and every emitted (node, class) pair is in training, so preflop numbers in the by-street report are *in-distribution checks* against the table, not generalisation. They are computed by exhaustive table lookup (`preflop_eval`, T13) over visited preflop states, not from `test_*` rows: `test_onpolicy` contains no preflop rows (11.3). Genuinely held-out preflop evidence comes only from off-tree preflop sizes in `test_offtree` (which may carry `flop_class = "PRE"`, 11.3), whose `(history_str, depth, menu)` key must not occur in the preflop training table (T11).

### 9.7 On-policy and off-tree emission

| State source | Solve root | Rows emitted |
|---|---|---|
| `selfplay`, `scripted`, `human` (on-policy) | **flop decisions:** the flop-root solve of the hand's (flop class, preflop line) with the floored *line* ranges, shared by every hand and every model version (`range_source = <pf_run_id>`, 9.0b rule 4); **turn and river decisions:** the start of the street with tracker ranges, `range_mode = floored`, `range_source = trk:<run_id>` (6.5) | every postflop decision of the evaluated agent on that street (node, actual hand), with `hand_ref` set. There is no E2-E4 process: `sampling.p_solve = p_runout = p_node = p_key = p_hand = 1.0`, `inclusion_prob = 1.0`, `sample_epoch = 0`, and `stratum` is computed from the state (9.5). `label_weight` is the 6.4 product like any row (`m_reach` is 0.5 for combos below the on-path threshold, 6.1). A miner (Stage 3) that asks for an E2-E4 extraction around a visited state records its own selection probability in `p_solve` and the E2-E4 factors in their fields; a flop state is relabelled only through a cached (class, line) solve of 9.0b rule 4, never by a solve per hand |
| `offtree_synth` | the live tree with the real size inserted (`insert_policy = live_tree`; `snapped` and the nearest-menu `nearest_node` fallback are flagged) | the decision(s) after the off-tree action; `hand_ref` is null unless the off-tree action came from a logged hand; `sampling` factors all 1.0; solve budget and street mix: 9.0b rule 5 |

### 9.8 `manifest.json` and `table.json`

Both are read by validators and tests (R3, D4, T9, T13, 11.4), so their layout is normative. Hashes are SHA-256 hex (64 chars) unless noted.

**`manifest.json`.**

| Key | Type | Meaning |
|---|---|---|
| `manifest_v` | int | 1 |
| `name` | string | dataset directory name |
| `spot_schema_v`, `hash_v`, `prompt_template_v`, `bet_menu_v`, `bet_menu_hash`, `stack_depth` | as in the rows | R3 compares rows with these |
| `solver_commit`, `solver_patch_id`, `oracle_protocol` | string, string, int | build identity |
| `dataset_seed`, `sampler_seed`, `planner_seed` | string, int, int | seeds of 7, 9.5, 9.0; with `git` and the epoch they define `provenance.generator.run_id` (10.1) |
| `ledger_run_uuid` | string | the uuid of the per-run ledger entry in `runs/` (the only non-deterministic identifier; it is not in any row and not in `dataset_hash`) |
| `preflop_runs` | `[string]` | the `pf_run_id`s of the preflop tables under `preflop/` |
| `sample_epochs` | `[int]` | epochs present |
| `p_blind`, `mix_res` | float, int | 0.25, 100 |
| `n_target` | int | `N_target` of E5 and 9.0: postflop `train` plus `replay` rows from train classes (preflop rows are extra) |
| `n_rows` | object: split name -> int | row counts per split name present in the directory, preflop rows included |
| `n_shards` | object: split name -> int | shards per split (2.11) |
| `split_v`, `split_sha256`, `blocklist_sha256`, `boardsets_train_sha256` | string, hash, hash, hash | the registry entry of the model being trained must equal these (11.4 point 5); `boardsets_train_sha256` hashes this dataset's own file, the per-model union is hashed in the registry (11.4 point 6) |
| `agpl_review`, `agpl_clearance` | `"pending"\|"cleared"`, object or null | state of open question 1 and, once cleared, `{by, date, reference}`; `build_publishable` requires `cleared` (10.2) |
| `sampler` | object | `B_solve`, `n_turn`, `n_river`, `node_exponent` (0.5), `p_mixed` (0.4), `mixed_max_freq` (0.85), `min_hands_stratum` (10), `on_path_min_reach` (0.02), `K_node`, `class_cap_min`, `class_cap_frac`, `reg_permille`, `street_weights` (role -> 3 weights, E1: `flop_root_all`, `flop_root_flop_only`, `turn_root`) |
| `planner` | object: set name (`train`, `val`, `test_blueprint`) -> object | per set: `mode` (`"A"`/`"B"`), `n_target`, `rows_per_solve_measured` (`{flop_root_all, flop_root_flop_only, turn_root}`), `T_f_s`, `T_t_s`, `u`, `W_max_days`, `n_f`, `n_t`, `flop_root_fraction`, `line_mix`, `wall_days`, `rounds` (top-up rounds, 9.0); plus `wall_days_total` (9.0, 9.0b) |
| `build` | object | `rows_dropped` (`e6`, `e7`, `e5_node`, `e5_class`, `e5_spot`, `blocklist`) and `solves_dropped` (`menu_fallback`, `oom`, `wall_cap`, `exploitability`), counts per reason (9.5 two-pass build, 9.0b) |
| `tolerance` | object | `k_tol`, `eps_mass` (6.1) |
| `sets` | object: split name -> `{n_rows:int, n_hands:int or null, model_version:string or null, w_split:float or null, n_solves_attempted:int, n_solves_dropped:int, drop_rate_by_stratum:object, street_mix:object or null, status:string}` | for the held-out sets present or planned; `n_hands` = hands played to produce a `test_onpolicy` set (11.3a); `w_split` = `W_split_eff` of 11.3a for `test_blueprint` (after the drop rates of 9.0b rule 2); `street_mix` for `test_offtree` (9.0b rule 5); `status` is `ok` or, for a skipped set, `skipped:frame_override_missing` (5.7) |
| `dataset_hash`, `publishable`, `parent_dataset`, `licenses`, `created_at` | hash, bool, string or null, `[string]`, ISO 8601 | section 1 |

Illustrative example (values other than the constants of this spec are placeholders):

```json
{"manifest_v":1,"name":"ds-m1-d200-v0","spot_schema_v":"1.0.0","hash_v":"h1","prompt_template_v":"prompt_v1",
 "bet_menu_v":"m1","bet_menu_hash":"6318193ecfbd","stack_depth":{"chips":20000,"bb":200},
 "solver_commit":"9d1509fe5077d019825f833eed04b16d342dfda1","solver_patch_id":"none","oracle_protocol":1,
 "dataset_seed":"ds57","sampler_seed":1,"planner_seed":1,"ledger_run_uuid":"<uuid>","preflop_runs":["pfcfr_e8459b6f2e66"],
 "sample_epochs":[0],"p_blind":0.25,"mix_res":100,"n_target":40000,
 "n_rows":{"train":36050,"val":4000,"replay":5150,"test_blueprint":3000,"test_offtree":1500},
 "n_shards":{"train":1,"val":1,"replay":1,"test_blueprint":1,"test_offtree":1},
 "split_v":"split_v1","split_sha256":"<64 hex>","blocklist_sha256":"<64 hex>","boardsets_train_sha256":"<64 hex>",
 "agpl_review":"pending",
 "sampler":{"B_solve":60,"n_turn":6,"n_river":2,"node_exponent":0.5,"p_mixed":0.4,"mixed_max_freq":0.85,"min_hands_stratum":10,
            "on_path_min_reach":0.02,"K_node":6,"class_cap_min":8,"class_cap_frac":0.004,"reg_permille":125,
            "street_weights":{"flop_root_all":[0.30,0.35,0.35],"flop_root_flop_only":[1,0,0],"turn_root":[0,0.5,0.5]}},
 "planner":{"train":{"mode":"A","n_target":40000,"rows_per_solve_measured":{"flop_root_all":60,"flop_root_flop_only":60,"turn_root":40},
                     "T_f_s":500,"T_t_s":3,"u":0.8,"W_max_days":7,"n_f":667,"n_t":0,"flop_root_fraction":1.0,
                     "line_mix":{"r250c":0.70,"r250r900c":0.25,"r250r900r2100c":0.05},"wall_days":4.82,"rounds":1},
            "val":{"mode":"A","n_target":4000,"rows_per_solve_measured":{"flop_root_all":60,"flop_root_flop_only":60,"turn_root":40},
                   "T_f_s":500,"T_t_s":3,"u":0.8,"W_max_days":7,"n_f":67,"n_t":0,"flop_root_fraction":1.0,
                   "line_mix":{"r250c":0.70,"r250r900c":0.25,"r250r900r2100c":0.05},"wall_days":0.48,"rounds":1},
            "test_blueprint":{"mode":"A","n_target":3000,"rows_per_solve_measured":{"flop_root_all":60,"flop_root_flop_only":60,"turn_root":40},
                              "T_f_s":900,"T_t_s":3,"u":0.8,"W_max_days":7,"n_f":50,"n_t":0,"flop_root_fraction":1.0,
                              "line_mix":{"r250c":0.70,"r250r900c":0.25,"r250r900r2100c":0.05},"wall_days":0.65,"rounds":1},
            "wall_days_total":5.95},
 "build":{"rows_dropped":{"e6":0,"e7":0,"e5_node":0,"e5_class":0,"e5_spot":0,"blocklist":0},
          "solves_dropped":{"menu_fallback":0,"oom":0,"wall_cap":0,"exploitability":0}},
 "tolerance":{"k_tol":1.0,"eps_mass":0.0001},
 "sets":{"test_blueprint":{"n_rows":3000,"n_hands":null,"model_version":null,"w_split":0.116199095,"n_solves_attempted":50,"n_solves_dropped":0,"drop_rate_by_stratum":{},"street_mix":null,"status":"ok"},
         "test_offtree":{"n_rows":1500,"n_hands":null,"model_version":null,"w_split":null,"n_solves_attempted":10,"n_solves_dropped":0,"drop_rate_by_stratum":{},"street_mix":{"flop":0.2,"turn":0.4,"river":0.4},"status":"ok"},
         "noise_floor":{"n_rows":0,"n_hands":null,"model_version":null,"w_split":null,"n_solves_attempted":0,"n_solves_dropped":0,"drop_rate_by_stratum":{},"street_mix":null,"status":"skipped:frame_override_missing"}},
 "dataset_hash":"<64 hex>","publishable":false,"parent_dataset":null,"licenses":["LicenseRef-project-data"],"created_at":"2026-10-16T00:00:00Z"}
```

The counts follow from the stated rules: `train` 36,050 = 35,000 postflop + 1,050 preflop rows and `replay` 5,150 = 5,000 postflop + 150 preflop rows (the replay predicate of 11.3 selects about 12.5% of 40,000 postflop rows and of about 1,200 preflop rows; both are expectations, so real counts differ slightly); `val` is the 4,000 rows of its own planner entry; `test_blueprint` is the 3,000 rows of its entry (50 solves x 60 rows); `test_offtree` is 1,500; `test_onpolicy` is absent because it is a per-model-version build in a derived directory; the `noise_floor` set is skipped until `frame_override` exists (5.7), so it has no rows.

**`preflop/<pf_run_id>/table.json.zst`** (the preflop CFR+ solution; its build is owned by `oracle_api.md` section 6). After decompression, one JSON object; arrays use the `b64f32` encoding of `oracle_api.md` 4.1 item 4 (`{"enc":"b64f32","shape":[...],"data":"<base64>"}`).

| Key | Type | Meaning |
|---|---|---|
| `table_v`, `pf_run_id`, `depth_chips`, `menu_id`, `bet_menu_hash`, `cfr_commit`, `leaf_model`, `iterations` | 1, string, int, string, string(12), string(40), string, int | identity; `pf_run_id` equals `ids.range_source` of the rows and is **derived**, not chosen: `"pfcfr_"` + the first 12 hex of the SHA-256 of the decompressed file serialised with `CJ` (4.5 rule 2) and the value of `pf_run_id` set to the empty string; the stored file then carries the resulting id (a verifier blanks it and rehashes, T26). A preflop re-run changes the table and therefore the id |
| `exploitability` | `{chips, bb}` | the CFR+ gap inside the abstraction and leaf model (6.6) |
| `class_order` | `[string]` (169) | the 13 x 13 grid, row-major: with `R = "AKQJT98765432"`, cell `(i, j)` has index `13*i + j` and is the pair `R[i]R[i]` if `i == j`, the suited class `R[i]R[j]s` if `i < j`, the offsuit class `R[j]R[i]o` if `i > j`. This is the `oracle_api.md` 6.1 order (anchors `AA = 0`, `AKs = 1`, `AKo = 13`, `KK = 14`, `KQs = 15`, `KQo = 27`, `32s = 155`, `32o = 167`, `22 = 168`, checked by T26) |
| `class_combos` | `[int]` (169) | 6, 4 or 12 |
| `nodes` | list of node objects | one per preflop decision node of the tree, in tree order |

Node object: `{"node_id":int, "history_str":string, "actor":"SB"|"BB", "actions":[id], "node_mass":float, "emitted":bool, "arrays":{"reach_hero":B[169], "reach_vil":B[169], "freq":B[n_actions,169], "ev_bb":B[n_actions,169], "equity":B[169]}, "label_proc":[int](169)}`. `reach_hero` and `reach_vil` are the class reach of the acting seat and of the opponent (9.5 definition of `combo_reach`, class level); `freq` and `ev_bb` are indexed `[action][class]`, `ev_bb` is gross (fold = 0, 6.6); `label_proc[c]` is 0 where the label is the CFR+ average strategy and 1 where it is the best response of 6.6 (one-hot `freq`). The state of a node (pot, stacks, `to_call`) is not stored: the row builder replays `history_str` through the adapter of 4.7.

## 10. Provenance and licence

### 10.1 `provenance` object

| Field | Values / type | Meaning |
|---|---|---|
| `label_source` | `own_solve` / `own_preflop_cfr` / `relabel_own_solve` / `hf_jevonmao` | where the frequencies and EVs come from; `relabel_own_solve` is a Stage 3 re-solve of a visited state |
| `state_source` | `blueprint` / `selfplay` / `scripted` / `human` / `offtree_synth` / `hf_import` | how the state was produced |
| `range_mode` | `exact` / `floored` / null | 6.5; null only for `hf_import`; preflop rows are `exact` (CFR+ average strategy) or `floored` (best-response label, 6.6) |
| `reasoning_source` | `programmatic` / `teacher` / `hf_jevonmao` / `none` | who wrote `reasoning.think` |
| `generator` | `{git, run_id, cfr_commit?, dataset_seed, sampler_seed}` | enough to regenerate the row. `run_id` is **deterministic**: `H("run1", [git, dataset_seed, str(sampler_seed), str(planner_seed), str(sample_epoch)])[:12]` (no uuid, no clock), so that it can be part of every row and of `dataset_hash` without breaking T16; the per-run ledger in `runs/` maps `run_id` to the ledger's own uuid, which is stored in `manifest.ledger_run_uuid` and nowhere else. T16 pins `git` through the environment override `SPOT_GIT_OVERRIDE` (a clean tree and a dirty tree would otherwise hash differently) |
| `teacher` | null or `{model, prompt_id, cost_usd?, told_label_action: bool}` | present iff `reasoning_source == "teacher"`; the teacher is told the label action (the plan's rule) |
| `parent_row_id` | string or null | the row this one relabels or augments (for `noise_floor` rows: the `test_blueprint` row they re-label) |
| `upstream` | null or `{dataset, ex_idx, license, attribution}` | for imports |
| `license` | `{id, redistribution, note}` | below |
| `allowed_use` | list of `"train"`, `"eval"` | hard gate on use |

### 10.2 Licence rules

| Case | `license.id` | `redistribution` | Notes |
|---|---|---|---|
| Labels from own solves and CFR+ (`own_solve`, `relabel_own_solve`, `own_preflop_cfr`) | `LicenseRef-project-data` | **`review`** while `manifest.agpl_review == "pending"` (the v1 default); `ok` only in a dataset directory written by `build_publishable` after `agpl_review == "cleared"` | Output produced by running the AGPL-3.0 postflop-solver as a separate process; the project treats the data as its own and records `solver_commit` and `solver_patch_id`. **(TBD-legal)** Whether publishing the data triggers any AGPL obligation is not settled (open question 1), so rows are not stamped `ok` until a legal read says so: stamping `ok` would present a guess as a fact and let `build_publishable` pass silently. Clearing is a manifest edit made by the owner in a new directory (`agpl_review = "cleared"`, with who, when and a reference in `manifest.agpl_clearance`), after which `build_publishable` restamps these rows `ok` in its output directory |
| `hf_jevonmao` rows | `CC-BY-4.0` | `attribution` | Must keep `upstream.attribution = "jevonmao/postflop-solver-reasoning-traces-1m"` and the licence in `manifest.json`; the dataset's reasoning is teacher text conditioned on the gold action |
| `teacher` reasoning (Anthropic model) | `LicenseRef-teacher-terms` | `review` | Redistribution of text written by a Claude model is subject to the provider terms the plan flags (competing-model clause); a dataset containing any such row must not be published until reviewed. `build_publishable` refuses while any row has `redistribution == "review"` |
| GTO Wizard benchmark hands (if ever logged as rows) | `LicenseRef-gtow-eval-only` | `no` | `allowed_use` must be `["eval"]`; any such row in a training split is a validation error (R12). Such rows have `label_source = "own_solve"` only if relabelled by the project's own solver for evaluation |

### 10.3 Row-level rules

1. `allowed_use`: every row in `train` or `replay` contains `"train"`; every row in `val`, `test_*` and `noise_floor` contains `"eval"`, and a `val` row never contains `"train"` (it is read only for early stopping, an evaluation use, and 11.4 point 4 forbids reading it as training data); `train` and `replay` rows are `["train","eval"]`; `val`, `test_*` and `noise_floor` rows are `["eval"]` (`test_*` rows may not contain `"train"` either). `nearest_node` off-tree rows have `["eval"]`.
2. `label_source == "hf_jevonmao"` implies `labels.completeness == "gold_only"`, `dropout.p_blind == 1.0` and `dropout.solver_visible == false`, `provenance.reasoning_source in {"hf_jevonmao","none"}`, `split` in `{"train","val"}`, `allowed_use == ["train"]` in `train` and `allowed_use == ["eval"]` in `val`, and never a `test_*` split (never evaluation gold).

### 10.4 Importing the jevonmao dataset (provisional)

The card documents these raw fields: `ex_idx`, `gold_action` (93 distinct values such as `call`, `check`, `fold`, `bet 1500`, `all-in 19750`), `reasoning`, `ok`, `metadata{matchup, street, board, to_act, hero_hand, action_freq, bet_size_class}`, `scenario` (text with a "GTO SOLVER CONTEXT" block). Mapping:

| Our field | From | Rule |
|---|---|---|
| `state.board`, `hero_hole`, `street`, `hero_seat` | `metadata.board` (e.g. `5c6c9d`), `hero_hand` (e.g. `7s8s`), `street`, `to_act` | canonicalise per section 5 |
| `state.pot`, `stacks`, `history`, `legal` | `scenario` text | parse; import the row **only** if the parsed state passes chip conservation and a PokerKit replay (R5, R6); otherwise drop it. `legal` is "as observed": the structural actions (`fold`/`check`/`call`), the gold bet/raise size and `allin`; it does not follow menu `m1`. If the gold action cannot be placed in `legal`, drop the row. Parse feasibility is unverified (audit 200 rows in the spike, TBD-spike) |
| `labels.actions` | `gold_action`, `action_freq` | same ids and order as `legal`; `action_freq` is assumed to be the solver frequency of the gold action (inferred from the example row, to be verified): exactly that one action has a non-null `freq`; every other `freq`, and all `mix_pct`, `ev_bb`, `ev_loss_bb`, `in_support`, are null |
| `rng`, `target`, `sampling`, `reach_deal`, `node_ref`, `hand_ref`, `solver_commit`, `solver_patch_id`, `prompt_template_v`, `ids.solve_hash`, `ids.solve_rev`, `ids.board_set_hash` | - | all null except `target` = the gold action; `labels.tree_id = 000000000000`, `ids.range_source = hf_unknown` and `ids.range_id = hf_unknown:-:-`; the row is never rendered by `prompt_v1` (section 3) |
| `bet_menu_v` | - | `"hf_unknown"`; `bet_menu_hash` = `"000000000000"`; rows never enter `test_*` sets |

Rows with `ok == false` are dropped (the card says failed generations were removed). Reasoning text goes through the same claim verifier as teacher text before use. Rows on held-out flop classes are dropped by the blocklist like any other row (by `flop_class`; imported rows carry no tree, so the hash entries of 11.4 do not apply to them).

## 11. Held-out sets, splits and the blocklist

### 11.1 Split unit

The split unit is `ids.flop_class` (1,755 classes). Every turn and river row inherits the class of its flop, so no runout of a held-out flop can leak into training **through the same flop**. That alone is not enough, because `board_hash` and `board_str` are ordered (flop, turn, river): the 4-card board `K94 + T` of a test flop has the same card set as `KT9 + 4` reached from a *different* flop class, and a 5-card board has up to 10 sub-flops. Such a turn or river node (similar ranges, same hero hands) could sit in training and in `test_blueprint` or `test_onpolicy` and inflate the held-out EV-loss gate. The second guard is the **board set** (`ids.board_set_hash`, 5.2 rule 6): turn and river rows whose card set equals the card set of a held-out row are blocked from training (11.4), and held-out sets are never built from a board set that training already has. A stricter alternative, giving a turn or river row the split of the union of its sub-flop classes (train only if every sub-flop is train), was rejected: with 80.8% train classes it would keep only about `0.808^4 = 43%` of the turn and `0.808^10 = 12%` of the river candidates (independence assumed, TBD-spike). The chosen blocklist removes only boards that actually occur in held-out rows: on the order of 10% of the 16,432 turn board classes and about 1% of the 134,459 river board classes at a few thousand held-out rows (TBD-spike). Preflop rows (`"PRE"`) have no class; the table in 11.3 says which split names they may take.

### 11.2 Assignment

Fixed universe, deterministic, content-independent:

1. Stratify the 1,755 classes by texture: suitedness (rainbow / two-tone / monotone) x pairing (unpaired / paired / trips) x high-card tier (A or K high / Q-T high / 9 or lower, by the highest flop rank). Of the 27 combinations 18 are non-empty (monotone flops cannot be paired or trips; paired flops cannot be monotone; trips are rainbow).
2. In each stratum sort the classes by `H("split1", [salt, flop_class])` (hex string, ascending) with `salt = "split_v1"`.
3. Assign the first `max(1, floor(0.12*n))` to `test`, the next `floor(0.08*n)` to `val`, the rest to `train` (fractions TBD-spike). Every stratum keeps at least one `train` class.
4. Write `splits/split_v1.json` = `{salt, fractions, assignments: {flop_class: "train|val|test"}, onpolicy_classes: [flop_class]}`, where `onpolicy_classes` is the on-policy class universe `F_op` of 9.0b rule 4 (100 of the test classes, chosen by that rule); the file's SHA-256 covers it.

With these rules the 18 strata are as follows (computed by enumerating the 22,100 flops; the three high-card tiers are listed in the order A-K, Q-T, 9-or-lower; "split" is test / val / train):

| Suitedness x pairing | Classes per tier | Split per tier |
|---|---|---|
| rainbow, unpaired | 121 / 109 / 56 | 14/9/98, 13/8/88, 6/4/46 |
| two-tone, unpaired | 363 / 327 / 168 | 43/29/291, 39/26/262, 20/13/135 |
| monotone, unpaired | 121 / 109 / 56 | 14/9/98, 13/8/88, 6/4/46 |
| rainbow, paired | 46 / 54 / 56 | 5/3/38, 6/4/44, 6/4/46 |
| two-tone, paired | 46 / 54 / 56 | 5/3/38, 6/4/44, 6/4/46 |
| rainbow, trips | 2 / 3 / 8 | 1/0/1, 1/0/2, 1/0/7 |

Totals: **205 test, 132 val, 1,418 train** (11.7%, 7.5%, 80.8%). The 205 test classes cover 2,568 of the 22,100 raw flops (`W_split = 0.116199095`, 11.3a). T11(a) recomputes this table.

### 11.3 The held-out sets and the split-name table

| Set | `split` name | States | Labels | Frozen? | Size (TBD-spike) |
|---|---|---|---|---|---|
| Blueprint-distribution | `test_blueprint` | `state_source = blueprint` on test flop classes, drawn by the **test sampler** of E8 (E2 with `gamma = 1`, hand proportional to `combo_share`, `p_key = 1`, no E4, no caps, no E7), so that the weights `reach_deal / inclusion_prob` are close to constant and the estimators of 11.3a apply | exact solves targeting 0.5% pot and accepted only if `e <= 0.5%` pot (`gate_ok`, 9.0b rule 1; v1.3: no slack for held-out units), walked exhaustively (`max_nodes: null`, 9.2); a unit that does not converge follows 9.0b rule 2 | yes, built in Stage 0b | 3,000 decisions, >= 700 per street |
| On-policy | `test_onpolicy` | states visited when a model or bot version plays (`selfplay`, `scripted`, `human`) on the fixed **on-policy class universe** `F_op`, a subset of the test flop classes (9.0b rule 4); **postflop only, no preflop rows** (9.6); every agent decision of the played hands is a row (9.7) | flop decisions from the shared (class, line) flop-root solves with floored line ranges, turn and river decisions re-solved from the start of the street with floored tracker ranges (9.0b rule 4); target 0.5% pot | the Stage 0b **core** (SolverBot and scripted bots) is frozen; one refreshed set per model version `vK`, never used for training. The set the **gated** EV-loss comparison uses is built from the **incumbent** (`split.model_version` = incumbent) and scored for the candidate through `L_i` = the candidate's expected loss under its own marginal at each state (cross-spec resolution v1.3); the set built from the candidate (non-gating, `eval_variance.md` `cand_on_policy`) is a second refresh of the same builder | 3,000 per version |
| Off-tree | `test_offtree` | `state_source = offtree_synth`: menu actions replaced by non-menu sizes drawn as `U[0.5, 1.6] x` the nearest menu size **(TBD-spike)**, each classified by the `kind` table of 4.3.3, plus limps, min-raises, sub-33% bets, overbets and donks | live-tree solve with the real size inserted (`insert_policy = live_tree` only); flop rows come from one re-solve per (class, inserted size) emitting up to 30 hero hands, with the street mix fixed in the manifest (9.0b rule 5) | yes | 1,500 decisions |
| Noise-floor | `noise_floor` | 500 spots copied from `test_blueprint` | an *independent* solve of the same spot: a different accuracy target (e.g. 0.25% and 0.5% pot) **and** a suit-permuted solve frame through `control.frame_override` (5.7), because `postflop-solver` is deterministic up to rayon float ordering and the oracle canonicalises suits itself, so "solving twice" with identical or merely renamed inputs would give the same labels. The noise floor is the EV difference between the two solves. **Skipped (`SKIP_FRAME_OVERRIDE_MISSING`) until `frame_override` exists** (5.7) | yes | 500 (from the plan) |
| Validation | `val` | like `train` (E1-E4 sampler), on val flop classes, with their own solves (the `val` entry of the planner, 9.0) | as training labels | frozen with `split_v1` | `n_val_target` = 4,000 rows (about 67 flop-root solves) |
| Replay suite (trained) | `replay` | a deterministic hash-selected subset of the generated rows of train flop classes (rule below). **Renamed from `regression` in v1.3**: this set is still *trained on* and always replayed; it is **not** the frozen, never-trained, eval-only regression suite of `eval_variance.md` (G4, set name `regression5k`), which is drawn from `val` classes (below) | as training labels | frozen | >= 5,000 |

A `noise_floor` row is a *copy* with its own `row_id`, `label_source = "own_solve"`, a different `solve_hash`, and `provenance.parent_row_id` pointing to the `test_blueprint` row; both rows are in the blocklist. It shares `spot_hash` with its parent (same decision identity) but lives in another `split.name`, which is why D2 is evaluated per split name. `split.name` is a single value, so a row is never in both sets.

**Replay assignment.** A row of a train flop class is assigned `split.name = "replay"` iff `U64("reg1|" + ids.node_hash) % 1000 < reg_permille` (manifest; default 125, so that a dataset with `N_target = 40,000` postflop rows yields about 5,000 replay rows, plus about 150 preflop ones; scale it so the suite has at least 5,000 rows, TBD-spike); preflop rows use `ids.spot_hash` in place of `node_hash` (with 8 nodes a node-level draw is too coarse). The rule is a pure function of the row, applied at build time: a replay row is never also emitted to `train` (so a `row_id` occurs in exactly one file), it counts toward the E5 caps, has `allowed_use = ["train","eval"]`, and the loader always includes the replay shards in replay. Selecting by node keeps all rows of a node on the same side.

`val` rows are sampled like `train` on val classes, with their own solves (the `val` planner entry of 9.0); they carry `allowed_use = ["eval"]` (10.3) and are used for early stopping only. `eval_variance.md`'s frozen G4 regression suite (HH `set_name = regression5k`, never trained on) is drawn from `val` classes (SS `val` rows are eval-only); the held-out gated sets use `test` classes.

**Required class assignment per split name** (rule R17):

| `split.name` | required class of `ids.flop_class` | other constraints |
|---|---|---|
| `train` | `train` | `PRE` allowed |
| `val` | `val` | no `PRE` |
| `test_blueprint` | `test` | `state_source = blueprint`, no `PRE` |
| `test_onpolicy` | `test` | `state_source in {selfplay, scripted, human}`; no `PRE` |
| `test_offtree` | `test` or `PRE` | `state_source = offtree_synth`, `insert_policy = live_tree`; `PRE` rows are genuinely held-out preflop sizes whose `(history_str, depth, menu)` key is not in the preflop training table (T11) |
| `noise_floor` | `test` | `parent_row_id` set |
| `replay` | `train` | `PRE` allowed |

### 11.3a Estimators of the held-out metrics (normative; `eval_variance.md` is the consumer and owns the variance)

The gated metric is EV loss by street in bb/100 and bb/decision on three held-out sets (shared decision 7). The set builders above only produce the right inputs if the point estimators are fixed here. Let `L_i` be the evaluated agent's expected EV loss at row `i` in bb, computed by `eval/` from the row's labels and the agent's action distribution at the state (for a played action, `ev_loss_bb` of that action).

**`test_blueprint`** (blueprint-distribution reach, Horvitz-Thompson):

```
W_split     = (sum over test classes of multiplicity(c)) / 22,100          # 2,568 / 22,100 = 0.116199095 (205 test classes)
W_split_eff = sum over texture strata s of W_s * (1 - d_s)                # 9.0b rule 2; W_s = raw-flop share of the test classes of stratum s, d_s = its drop rate;
                                                                          # equals W_split when nothing was dropped; stored as manifest.sets.test_blueprint.w_split
w_i     = reach_deal_i / inclusion_prob_i
bb100(street, seat)   = 100 * (1 / W_split_eff) * sum over rows i of that street and seat of  w_i * L_i
bb100_total(seat)     = the same sum over all streets;      bb100_overall = (bb100_total(SB) + bb100_total(BB)) / 2
bb_per_decision(street) = sum_i w_i * L_i / sum_i w_i
```

`reach_deal` is a probability per dealt hand with the agent in `hero_seat`, so `sum_i w_i * L_i` is an unbiased estimate of the expected loss per dealt hand *restricted to hands whose flop is in a test class*; dividing by `W_split_eff` (the share of raw flops that are test flops of boards that solved within the wall cap, `W_split` when nothing was dropped, 9.0b rule 2) converts it to a per-hand figure for all hands, under the assumption that the loss rate does not depend on whether a flop was assigned to test; the estimand is the loss on boards that solve within the cap (deviation D-4). The estimator is unbiased only when the inclusion probabilities are exact: the test sampler (E8), no caps, no E7 dedup, an exhaustive (untruncated) store, one sampler epoch (several epochs are averaged). The ratio form `bb_per_decision` is a self-normalised estimator of the mean loss per decision on the equilibrium-reach distribution. T21 includes a synthetic population test of exactly these formulas.

**`test_onpolicy`** (no reweighting; every agent decision of the played hands is a row, 9.7):

```
bb100(street)           = 100 * sum over rows on the street of L_i / n_hands          # L_i = ev_loss_bb of the action actually played
bb_per_decision(street) = sum_i L_i / n_rows(street)
```

`n_hands` = `manifest.sets.test_onpolicy.n_hands`: **every** hand played to produce the set, including hands that ended preflop, except the hands removed by 9.0b rule 4 (preflop line outside the three solved lines); the harness plants the potential flop of each hand uniformly among the raw flops of the `F_op` classes (it is revealed only if the hand gets there), so the figure is the loss per hand of the population "flop in `F_op`, preflop line one of the three solved lines" and needs no `reach_deal`. The action the agent played is read through `hand_ref` = (`hand_uid`, `seq`) in `hand_history_schema.md`. Preflop decisions are not in this set (9.6).

**`test_offtree`** (no hand reach exists for synthetic states): only `bb_per_decision(kind) = mean L_i`, stratified by `offtree.kind`, is defined by this spec. `eval_variance.md` may weight the kinds by `f_kind`, the expected number of such decisions per 100 hands measured from logged human or scripted play, to give a bb/100 under a declared off-tree frequency model; until a human log exists only bb/decision is reported for this set, and the report must say that its bb/100 (shared decision 7) is pending.

### 11.4 Blocklist

`splits/blocklist_v1.jsonl`, one JSON object per line:

- `{"kind":"flop_class","value":"<class>","set":"test|val"}` for every held-out class.
- `{"kind":"spot_hash"|"node_hash"|"board_hash"|"board_set_hash","value":"<hash>","set":"<split name>"}` for every row of every non-training split (`test_*`, `noise_floor`, `val`) whose `flop_class` is not `"PRE"`, one entry per distinct value (belt and braces: it also protects against hash-level leakage if a split file is regenerated incorrectly). `board_set_hash` entries are written for turn and river rows only (a flop row's board set is its flop class, already listed). `noise_floor` copies and their parents are both listed.
- **No hash entries are written for `PRE` rows.** Every preflop row has the same `board_hash` (`H("board1", ["board=||"])`), and a preflop node's `node_hash` is shared by all 169 class rows, so one held-out preflop row would blocklist the whole training set at that node (the preflop training table is exhaustive, 9.6). The only held-out preflop rows are `test_offtree` rows, and they are kept apart by a key check instead: their `(history_str, depth, menu)` must not occur in the node list of the preflop training table (T11).

Enforcement points (each is also a test, T11):

1. The extraction sampler never emits a candidate to `train`, `replay` or a training-eligible split whose `flop_class` is `test` or `val`, or whose `spot_hash`, `node_hash`, `board_hash` or (turn/river) `board_set_hash` is blocklisted. The filter is applied to the candidate node set **before** E2, so inclusion probabilities are conditional on the filtered set.
2. The Stage 3 miner and relabeller apply the same filter before a state can enter the training pool.
3. The jevonmao importer and the teacher pipeline apply it by `flop_class` (imported rows carry no tree, so the hash entries do not apply to them).
4. The training loader asserts at start-up that no row in its **training shards** (`train` and `replay`) matches a blocklist entry, and fails the run otherwise. `val` shards are not subject to the blocklist (their classes are in it by construction): R17 instead requires their `flop_class` to be a `val` class, `allowed_use = ["eval"]` (10.3) forbids reading them as training data, and the loader refuses them as training shards.
5. `manifest.json` records the SHA-256 of `split_v1.json`, `blocklist_v1.jsonl` and `boardsets_train_v1.bin`; a mismatch with the registry entry of the model being trained fails the run.
6. **Disjointness from the other side.** Each dataset directory's `splits/boardsets_train_v1.bin` holds the `board_set_hash` (16 bytes each, sorted) of every `train` and `replay` turn or river row of that dataset. A refreshed held-out set for model `vK` must avoid the boards of **every** row that trained `vK`, including earlier datasets and DAgger iterations, so the file a builder consults is the **union over the training registry**: `models/registry.json` lists, for each model version, every dataset directory that trained it, and `boardsets_union_<model_version>.bin` is the sorted union of their `boardsets_train_v1.bin` files, regenerated and hashed (`boardsets_union_sha256` in the registry entry) whenever a dataset is added to the entry. Every builder of a held-out set (the `test_blueprint` sampler, the per-model-version refresh of `test_onpolicy`, `test_offtree`) rejects a candidate turn or river state whose `board_set_hash` is in the union, so a refreshed held-out set can never take a board that any training row of that model already has. T11(g) tests this with two training datasets.

## 12. `reasoning` block (fields only; generation is specified elsewhere)

| Field | Type | Meaning |
|---|---|---|
| `kind` | `programmatic\|teacher\|hf\|none` | equals `provenance.reasoning_source` (`hf` for `hf_jevonmao`) |
| `template_id` | string or null | programmatic template id and version |
| `think` | string or null | the **five-line think body** of `faithfulness_checks.md` 2.2 and 2.3 (normative, cross-spec resolution v1.3): `facts:`, `read:`, `mix (solver\|estimate):`, `draw:`, `claims:` in this order, built by the builders of `prompt_template_v1.md` 5.1 in the layout of that spec's 5.1 (revised to this layout) and written in the row frame. Checkable text is wrapped `{cN\|...}`; the characters `{`, `}` and `\|` occur only inside wrappers and the `claims:` line, and `<` and `>` never occur; EVs are printed with two decimals. It must not mention any action other than `target.action` as chosen, and its `draw:` line has the grammar of `faithfulness_checks.md` R4 with `u` = `rng.u_str` and `k` = `rng.k`. In rows with `solver_visible == true` the `mix (solver)` line and the solver-EV clause of `read:` equal the `[SOLVER]` block as printed (`mix_pct` and `ev_bb`, fold = 0); in blind rows the line is tagged `mix (estimate)` and states an *estimated* mix that is never attributed to `[SOLVER]` (R15) |
| `public_summary` | string or null | public information only; **must contain no card tokens**, matched by the case-sensitive regex `(?<![A-Za-z0-9])[2-9TJQKA][cdhs](?![A-Za-z0-9])`, and no hand-class words. The regex needs the boundaries: without them it matches the start of ordinary words such as `The`. A sentence that begins with the bare word `As`, `Ad`, `Ah` or `Ac` is matched by the same regex (a following space satisfies the boundary) and is therefore rejected too: the conservative behaviour is intended and templates avoid those sentence starts; there is no separate rule |
| `claims` | list or null | the structured claims in the `claims_v2` normalised form of `faithfulness_checks.md` 2.4: objects with keys in the order `id, t, src, a, v` (all five always present: `src` is `prompt` or `est`, `a` is an object, `{}` when empty, and `v` is `null` where the type has no value), parsed from the `claims:` line of `think` (the wire form there is the array `[id,t,v,a,src]`). Values are written as that spec writes them (fractions for probabilities and shares, integer percents for mixes, two-decimal bb for EV, cards without spaces such as `AdQs` and `Kc9d4hTc`); decimal literals are preserved verbatim (2.9). In blind rows no claim has solver as its source (solver facts only as `est` claims, `faithfulness_checks.md` D3) |
| `claims_schema_v` | string or null | `claims_v2` (the `[SPEC]` line prints `claims=v2`) |
| `claims_verified` | `true\|false\|null` | null = not yet verified; rows with `false` are not exported to training |
| `verifier_v` | string or null | version of the claim verifier |

Rows may be written with `kind = "none"` (label-only rows); the SFT exporter requires `kind != "none"` and `claims_verified == true` for programmatic and teacher rows.

**Suit mentions and the display mapping.** `think` may refer to suits only through card tokens `[2-9TJQKA][cdhs]`; suit words ("spade draw", "one-tone") and bare suit letters are forbidden and the verifier enforces it, so the post-hand reveal can map every card of the think back to the raw frame by `remap_tokens(text, perm)`, a substitution with the regex above using the *row's own* `canon.perm` (the frame can differ between the decisions of one hand). T22 checks that remapping and then inverse remapping is the identity on 10,000 generated thinks. Tokens on a `canon.raw = null` row (store-derived) are not displayed to humans.

## 13. Split and sampling fields

```
"split":    {"name":"train|val|test_blueprint|test_onpolicy|test_offtree|noise_floor|replay",
             "set_version":"v1", "split_v":"split_v1", "model_version":null}
"sampling": see 9.5 (null for gold_only rows)
```

`split.model_version` is set for `test_onpolicy` rows (the model that produced the state).

`split.name = replay` is assigned by the rule of 11.3; `hand_ref` (4.4) is the link used by the on-policy estimator of 11.3a.

## 14. Validation rules (the validator implements each as a function returning a named error)

The validator (R1-R22) returns the **set** of failed rule ids. Rows fall in three classes: **P** full postflop (labels from `own_solve` or `relabel_own_solve`, any state source, including off-tree and floored rows), **F** full preflop (`own_preflop_cfr`), **G** `gold_only`. The table says for each rule whether it applies (`A`), is skipped (`-`) or applies in a variant (`V`, explained in the check).

| Rule | Check | P | F | G |
|---|---|---|---|---|
| R1 | Schema `data/schema/spot_row.schema.json` (types, nullability, enums, `completeness` consistency); the key order of every object per the `key-order` block of 4.0; optional (`?`) keys omitted when absent and never `null`; `canonical_dumps(row)` reproduces the line bytes | A | A | A |
| R2 | `spot_schema_v` major equals 1; `hash_v == "h1"` | A | A | A |
| R3 | `bet_menu_v`, `bet_menu_hash`, `stack_depth.bb`, `solver_commit`, `solver_patch_id` equal the manifest (and `menus/<hash>.json` hashes to `bet_menu_hash`); `prompt_template_v` equals the manifest when non-null; `stack_depth.chips == 100 * bb` and `20 <= bb <= 400`; the `[SPEC]` grammar of section 3 renders consistently | A | V: `bet_menu_v`, `bet_menu_hash` and `stack_depth.bb` equal the manifest and `bet_menu_hash` equals that of `preflop/<pf_run_id>/table.json`; `solver_commit == null` and `solver_patch_id == null` (they are **not** compared with the manifest's postflop solver identity); `provenance.generator.cfr_commit` equals `table.json.cfr_commit`; the rest as for P | V: `bet_menu_v == "hf_unknown"` with hash `000000000000`, `prompt_template_v == null`, no `[SPEC]` rendering (such rows are never rendered by `prompt_v1`) |
| R4 | `state.hero_hole` and `board` are valid distinct cards in canonical order; the hole does not overlap the board; `board` length matches `street` (0/3/4/5) | A | A | A |
| R5 | **Chip conservation**: `stacks.hero + stacks.villain + pot == 2 * stack_depth.chips`; `committed.hero + stacks.hero == stack_depth.chips` (same for villain); `pot == committed.hero + committed.villain`; `pot == sum(history[].add)`; `effective == min(stacks)`; `to_call >= 0` and `to_call <= stacks.hero` | A | A | A |
| R6 | History replays legally in PokerKit through the adapter of 4.7 (blind posting, turn order, min-raise, street transitions); the replay ends at this node with the same `pot`, `stacks`, `to_call` and `street` | A | A | A |
| R7 | **Legal conformance**: `state.legal == legal_from_tree(menu, node)` (4.6, including the raise cap of step 5 under the recorded `solver_patch_id`; for off-tree rows the node after the inserted size); entry keys per 4.3.2; ids unique, ordered per 4.3.2; `allin` is last and its `add` equals `stacks.hero`; every `add <= stacks.hero`. **R7b**: every history entry after the blinds that is not flagged `inserted` has a `to` derivable by replaying `legal_from_tree` along the history (the solver's rounding, clamping, force-all-in and merging, not "within 1 chip") | A | V: legal list from the preflop tree (4.5 rule 5), or 4.5 rule 6 for off-tree preflop rows | V: structural only (ids unique, ordered, `allin` last, gold action present) |
| R8 | `labels.actions` has the same ids in the same order as `state.legal` | A | A | A |
| R9 | **Label sums to 1**: `abs(sum(freq) - 1) <= 1e-4`; `sum(mix_pct) == mix_res`; `mix_pct` equals the exact-decimal largest-remainder algorithm of 6.1 applied to the printed `freq` strings (an exact check, not "within 1 point") | A | A | - |
| R10 | `best_action`, `ev_best_bb`, `ev_loss_bb[i]`, `ev_mix_bb` and `ev_mix_loss_bb` equal the 2.12 recomputation from the printed strings, byte for byte and with no tolerance (`ev_best_bb` is the largest printed `ev_bb`, `ev_loss_bb[i] = ev_best_bb - ev_bb[i]` and `ev_mix_bb` = the 4-decimal rounding of `sum(freq*ev)` are exact in `Decimal`; exact ties of `ev_bb` go to the first action in LEGAL order); `ev(fold) == 0` (+/- 1e-3) when fold is legal (plumbing only, 6.2; `ev_bb` is gross, so this holds for every row); `ev_mix_loss_bb >= -1e-4`. The support-consistency test is a dataset-level statistic (D1), not a row rule | A | A | - |
| R11 | `rng.cum_pct` is the running sum of `mix_pct`; `rng.label_action` is the first id with `k < cum_pct[i]`; `target` matches it; `u_str == fmt_u(k)` (`f"0.{k:02d}"` for `mix_res = 100`, an `int` `k`, no float formatting); `k` recomputes from `U64` | A | A | V: `rng == null`, `target` equals the gold action |
| R12 | `provenance.allowed_use` and `license` consistent with section 10: `train` and `replay` rows contain `"train"`; `val`, `test_*` and `noise_floor` rows contain `"eval"`, and `val` and `test_*` rows never contain `"train"`; GTO Wizard rows are eval-only; rows of own solves and own CFR+ carry `redistribution == "review"` unless the directory was written by `build_publishable` from a manifest with `agpl_review == "cleared"`; the `hf_jevonmao` rules of 10.3 | A | A | A |
| R13 | Hash recomputation: when `canon.raw` is present, `canon.perm` applied to it reproduces `state.hero_hole`/`board`; for every row `canon.perm` is the joint-canonical permutation of the source frame; `spot_hash`, `node_hash`, `board_hash`, `board_set_hash`, `flop_class` and `row_id` recompute to the stored values; `ids.range_id` recomputes from `range_source`, `provenance.range_mode` and the store's `root_range_hash`; `ids.solve_rev` equals the store's; `hero_class` matches the hole cards; `node_ref.frame_solve_to_row` is consistent with `canon.perm` (and with `meta.solve_perm` by the rule of 4.4 for live-play rows) | A | A (`node_ref` = `{pf_run_id, node_id}`, `pf_run_id == ids.range_source`) | V: `node_ref`, `ids.solve_hash`, `ids.solve_rev` and `ids.board_set_hash` hold as in 10.4 |
| R14 | `completeness == "gold_only"` only for `label_source == "hf_jevonmao"`; for those rows: `dropout.p_blind == 1.0`, `solver_visible == false`, null EVs, `mix_pct`, `exploitability`, `rng`, `sampling`; **exactly one** action has a non-null `freq`, it equals the gold action, and `target` equals the gold action; `label_weight == 0.25` | - | - | A |
| R15 | If `reasoning.think` is present: exactly one think body of the **five lines** of `faithfulness_checks.md` 2.3 rule 4 (`facts:`, `read:`, `mix (solver|estimate):`, `draw:`, `claims:`; each label at column 0, wrappers `{cN|...}` unique and contiguous, the character rules of 2.3 rule 2); the `claims:` line parses as the claims wire array and its normalisation equals `reasoning.claims` (ids, types, `src`, `a`, `v`); it names `target.action`; the `draw:` line shows `rng.u_str` and `rng.k`, the running sums of `mix_pct` and the pick of `rng.label_action`; **visible rows** (`solver_visible == true`): the `mix (solver)` numbers equal `mix_pct` and every solver-EV clause equals the `[SOLVER]` block **as printed** (two decimals, fold = 0); **blind rows**: the mix line is tagged `mix (estimate)`, contains no `[SOLVER]`-derived EV, and no claim has solver as its source (`faithfulness_checks.md` D3). Checked on the structured `claims`, not by regex | A | A | V: hf text goes through the claims verifier only |
| R16 | `dropout.solver_visible == (drop_u >= p_blind)`, with `drop_u` and `p_blind` as in section 8 | A | A | A (always false: `p_blind = 1.0`) |
| R17 | `split.name` and `ids.flop_class` satisfy the table of 11.3 (class from `split_v1.json`; `PRE` only where allowed). **`train` and `replay` rows match no blocklist entry** (11.4); **`val` rows have a `flop_class` assigned `val`** in `split_v1.json` and are never read as training data; `test_*` and `noise_floor` rows have a `test` class (or `PRE` for `test_offtree` with the key check of 11.4). `replay` membership equals the predicate of 11.3 | A | A | V: `train` or `val` only |
| R18 | `label_weight` and `row_tolerance_bb` recompute from 6.4 and 6.1 by the 2.12 function and equal the stored value **as printed bytes** (no tolerance); `pot_frac <= 0.05` for emitted postflop rows; for rows with a `hand_ref`, `m_offtree` is read from `x_m_offtree` (6.4) | A | V: `label_weight == 0.8 * m_reach * m_offtree` (`pot_frac` null, `w_expl = 1.0`, `m_reach` from `reach_class`) and `row_tolerance_bb == exploitability.bb`, both by 2.12 | V: `label_weight == 0.25` |
| R19 | **Sampling consistency**: `sampling.stratum` matches the enum of 9.5 and agrees with `state.street`, the facing situation computed from the history by the rule of 9.5 and the mixed flag recomputed by 2.12 from the printed `freq` strings (`Decimal`, threshold 0.85); every `p_*` and `inclusion_prob` is in `(0, 1]`; `inclusion_prob == p_solve*p_runout*p_node*p_key*p_hand` within a **relative** tolerance of 1e-7 (`abs(a - b) <= 1e-7 * max(a, b)`; the old absolute tolerance was larger than most values and passed anything); `sampling.sampler_seed == provenance.generator.sampler_seed`; `sample_epoch >= 0`; rows of 9.7 (on-policy and off-tree) have every `p_* = 1.0`, `inclusion_prob = 1.0` and `sample_epoch = 0` | A | V: all `p_* = 1.0`, `inclusion_prob = 1.0`, `sample_epoch = 0` | - |
| R20 | **Off-tree consistency**: `offtree` non-null iff some history entry is flagged `inserted` or the policy is `snapped`/`nearest_node`; `history_index` is in range; the id grammar of `history[history_index]` equals `raw_action` for `live_tree` and equals `nearest_menu_action` for `snapped` and `nearest_node` (the model state of 4.3.3: the entry holds the menu size and `raw_action` keeps the real one); `kind` is one of the classifier outputs of 4.3.3; `insert_policy` consistent with `tree_id` (differs from `bet_menu_hash` iff `live_tree`) and with `allowed_use`/`label_weight` (6.4) | A | A | - |
| R21 | **Hand link**: `hand_ref` is non-null iff `state_source in {selfplay, scripted, human}` (for `offtree_synth` either); when non-null, `hand_uid` is a non-empty string and `seq` a non-negative integer | A | A (always null) | A (always null) |
| R22 | **`reach_deal`**: non-null iff `state_source == "blueprint"` and `state.street != "preflop"` and `label_source == "own_solve"`; when non-null it equals the formula of 9.5 recomputed from the store (`a_hero`, `a_vil`, `root_scale` and the size of `Stab_B`; T10) and is written with `fmt_sig(.., 9)` | A | V: always null | V: always null |

**Dataset-level checks** (run over a built dataset, reported with the validator):

| Id | Check |
|---|---|
| D1 | **Support consistency** (replaces a row-level rule): the fraction of full postflop rows with an action of `freq >= 0.02` and `ev_loss_bb > 3 * row_tolerance_bb + 0.05` stays below 2%, reported by stratum and by `node_mass` decile (3x, 0.05 bb and 2% are TBD-spike). Per-row use would misfire because `row_tolerance_bb` is only a calibrated per-row estimate |
| D2 | No two rows share a `row_id` (it is the unique row key); **within each `split.name` and `sample_epoch`** no two rows with `hand_ref == null` share a `spot_hash` (a `noise_floor` copy shares it with its parent but lives in another split name; rows with a `hand_ref` are separate visits of a state and may repeat it); E5 caps hold |
| D3 | Blocklist and split coverage: 11.4 enforcement points 1, 4 and 6 hold over the whole directory |
| D4 | `manifest` counts, `n_shards`, `dataset_hash` and the SHA-256 of `split_v1.json` / `blocklist_v1.jsonl` / `boardsets_train_v1.bin` recompute |
| D5 | **Mix rounding report**: over all full rows, the mean and 99th percentile of the total-variation distance `0.5 * sum_i abs(freq_i - mix_pct_i/100)`, the largest single-action error (must be < 1 point), and the share of probability mass whose action was rounded to `mix_pct = 0`; used to decide whether `mix_res = 100` is fine enough (open question 5) |
| D6 | **Replay assignment**: every row of a train class that satisfies the predicate of 11.3 is in `replay` and none in `train`, and every `train` row fails it |
| D7 | **Build report and held-out gate**: `manifest.build` equals the recount from the candidate and solve logs; for every held-out set the drop rate `n_solves_dropped / n_solves_attempted`, overall and per texture stratum with at least 10 attempts, is below 10% (9.0b rule 2), and `manifest.sets.test_blueprint.w_split` equals `W_split_eff` recomputed from the per-stratum drop rates |

## 15. Acceptance tests (automatable; `pytest`, fixtures in `tests/fixtures/spot_schema_v1/`)

Tests marked **oracle = Y** need the built `hu-oracle` and carry the pytest marker `slow_oracle` (nightly or spike-gated); the rest run in CI with no solver. Tests that need label stores use the **synthetic store generator** `data/testing/synth_store.py`: it writes seeded, valid stores in the real format of 9.2 with controllable `node_mass` distribution, mixedness, action counts and hand counts, so no real solve is needed. **Statistical tests use fixed seeds, so every run is deterministic, and a Bonferroni-adjusted bound (`z = 5`, or `alpha / m` for `m` comparisons) instead of a per-comparison 3 sigma; where a candidate set is small (at most 8 nodes or 8 hands) the probability is computed by exact enumeration over the hash orderings instead of by Monte Carlo.**

| Id | Oracle | Test | Pass condition |
|---|---|---|---|
| T1 | N | **Schema, key order and rule validation**: (a) the `key-order` block parsed out of the committed spec equals `data/schema/key_order.json`; (b) run the validator (R1-R22) over `valid_rows.jsonl` (at least one row per cell of the applicability table: P blueprint, P floored/off-path, P off-tree `live_tree`, `snapped` and `nearest_node` (one fixture per policy, with `state` as the model state of 4.3.3 and R5-R7b holding on it), F on-path and F best-response (`solver_commit == null`, `reach_deal == null`, `sample_epoch == 0`), G, and `val` rows with `allowed_use == ["eval"]`; one fixture row per legal-entry kind of 4.3.2 (fold, check, call, bet, raise, all-in as first bet, all-in as raise) with its **expected canonical bytes**, and rows with each optional `?` key present and absent, `claims[].v` and `claims[].src` included) and over mutated copies in `invalid_rows/`, each fixture carrying `expect: [rule ids]` | (a) equal; (b) all valid rows return the empty set; each mutated row returns **exactly** its `expect` set (one mutation often trips several rules, so the set is asserted); a nested optional key written as `null` is rejected by R1 |
| T2 | N | **Chip conservation and PokerKit adapter**: first the hand-built adapter vectors of 4.7; then 10,000 states produced by random legal play from PokerKit 0.7.7 (both depths 10,000 and 20,000) plus the fixture rows, R5 holds, and R6 replays to the stored state | zero violations |
| T3 | N | **Label sums to 1, mix algorithm and draw mapping**: for 100,000 random freq vectors of length 2-6 (including zeros and ties), `mix_pct` equals the exact-decimal algorithm of 6.1, sums to 100 and is within 1 (strictly less) of `100*freq`; the adversarial fixtures of 6.1 (`[0.29,0.71]`, `[0.07,0.93]`, `[0.145,0.145,0.71]`, `[0.004,0.996]`) give the listed mixes; for each vector, iterating `k` over 0..99 selects action `i` exactly `mix_pct[i]` times; stored `rng.label_action` agrees with the recomputation. **`quantise_mix` and `pick`**: the exported `data/derive.py::quantise_mix` equals the exact-decimal algorithm on the same vectors for `str`, `Decimal` and `float` inputs (a `float` goes through `fmt(x, 6)` without renormalisation), `oracle_api.md`'s `SolverResult.mix_pct` and `pick(mix_pct, k)` agree with it (`oracle_api.md` T13 grid vectors). **Serving** (helpers; production play derives `k = (m*100) >> 53` from the `u1` hash, 7.7): `serve.rng.draw_k(rng, 100)` (test helper only) returns an `int` in `0..99`; `serve.rng.format_u(31, 100) == "0.31"` (`fmt_u`); `format_u(0.31, 100)`, `format_u(True, 100)` and `format_u(np.float64(31), 100)` raise `TypeError`; `format_u(100, 100)` raises `ValueError` | zero violations |
| T4 | N | **Hash stability under suit permutation**: 5,000 random (flop, turn, river, hole) tuples x all 24 permutations: board string, joint string, `spot_hash`, `node_hash`, `board_hash`, `board_set_hash`, `flop_class` identical; stored `canon.perm` composed with the input permutation is a valid argmin permutation; permuting a random 1,326-vector by `q` then `q^-1` is the identity (including pair re-ordering); golden vectors G1-G12 reproduce exactly (G9 and G10 monotone flops with the turn suited or not suited to the hole, G11 the board-set twin of G3, G12 the live-play `frame_solve_to_row`). Also: two states that are not suit-isomorphic (e.g. flush draw vs no flush draw with the same ranks) never share a `spot_hash` over 100,000 random pairs | zero failures |
| T5 | N | **Class counts**: canonical flop classes over all 22,100 flops == 1,755 (with 286/1,170/299 classes of multiplicity 24/12/4); canonical hole strings over 1,326 combos == 169; unordered 4-card board classes (`board_set_str`) == 16,432 (CI) and 5-card == 134,459 (nightly: 2,598,960 sets, a few minutes on 12 processes) | exact |
| T6 | Y | **Equivariance of labels**: solve a fixed river, a fixed turn and a fixed flop spot twice, once in the root-board-canonical frame and once with `control.frame_override` set to a non-identity suit permutation (5.7); map the second solve's per-hand frequencies and EVs back with 5.5; compare. The test first asserts that the two requests have **different** `oracle_spot_hash` and `solve_hash`, so it cannot pass by hitting the cache. **Skipped with `SKIP_FRAME_OVERRIDE_MISSING` until `frame_override` has landed (X6, 5.7)**; the interim cache-bypass replicate never satisfies it | per-hand `abs(ev diff) <= 3 * row_tolerance_bb + 0.02` and mean abs freq diff <= 0.03 for hands with `combo_reach >= 0.02` (**TBD-spike**) |
| T7 | N | **Extraction caps**: run the sampler on 200 synthetic solves (fixed seeds) | at most `B_solve` rows per solve and at most 1 per node per epoch; per-street allocation equals the largest-remainder rule of E1 for every role (`flop_root_all` at 60 gives 18/21/21); quotas are capped at the node count of a street with no redistribution; at most `K_node` per `node_hash`; no `flop_class` above its cap; no duplicate `spot_hash` per epoch; with caps and dedup switched off, the share of mixed-hand rows drawn at nodes where both strata are available is within `0.40 +/- 5 sigma`, `sigma = sqrt(0.4 * 0.6 / n)` with `n` the number of such nodes (E4 fixes an expectation, not a lower bound); the fake oracle records that every `walk` request carries the `street_quota` of 9.1; a training-sampler row from an exact solve never has `combo_reach < 0.02` (the `test_blueprint` sampler draws from all valid hands); `test_blueprint` solves have `truncated_reason == null` (a `quota` value counts as truncated) |
| T8 | Y | **EV conversion on real solves**: the four independent checks of 6.2 on fixture river and flop solves (river check-down vs `equity * pot`; call node vs `q*(P+2X) - X`; root `ev_gross` sum equals `starting_pot`; `sum freq*ev == expected_values`), plus `ev(fold) == 0` (plumbing only), R10, and `ev_mix_loss_bb >= -1e-4` | all within the stated tolerances |
| T9 | N | **Dropout rate** on 50,000 synthetic `full` rows: blind fraction per stratum and overall; the `gold_only` fixture rows are all blind | `abs(frac - 0.25) <= 4*sqrt(0.1875/n)` per stratum with n >= 400 (a Bonferroni z over the number of strata is applied when many strata are tested) |
| T10 | N | **Store/row agreement**: for 1,000 rows built from synthetic stores (after applying `frame_solve_to_row`), values equal the store exactly after formatting; `reach_deal` equals the formula of 9.5 recomputed from the store arrays (R22); a re-solve store with `solve_rev = 1` produces different `row_id`s and leaves the old rows valid. **T10b (Y)**: store vs raw `walk.jsonl` (`f32` `action_ev_net`, X3) of a small real solve: freq within 2e-5, `ev_net` and reach bit-identical, row `ev_bb` within 0.5e-4 bb of `(ev_net + ev_baseline) / 100` | all within tolerance |
| T11 | N | **Split and blocklist**: (a) `split_v1.json` assigns all 1,755 classes and reproduces the stratum table of 11.2 (205 / 132 / 1,418, at least one train class per stratum; `W_split = 2,568 / 22,100`) and the 100 `onpolicy_classes` follow the rule of 9.0b, all of them test classes, stratified over the 18 strata; (b) for every split name the class assignment of its rows follows the table of 11.3, and the class sets of `train`, `val` and `test` are pairwise disjoint; (c) no `train` or `replay` row matches `blocklist_v1.jsonl`, and **`val` rows are exempt**: they must have a `val` class (the rule that R17 states); (d) feeding the sampler, the importer and the miner a candidate on a test flop class returns a rejection; (e) the loader refuses a training shard with a planted violating row and accepts `val` shards; (f) **board-set leakage**: a turn board whose card set equals a held-out turn board but which is reached through a *different* flop class (G3 against G11) is rejected by the sampler; (g) **disjointness from the other side**, with **two training datasets** in one registry entry: a `test_onpolicy` candidate whose `board_set_hash` is in the union of their `boardsets_train_v1.bin` files, including a board present only in the first dataset, is rejected by its builder, and adding a third dataset to the entry regenerates the union file and its hash; (h) **preflop**: no hash entry of a `PRE` row exists in the blocklist, all 169 training rows of a preflop node load with a preflop test row present, and a `test_offtree` PRE row whose `(history_str, depth, menu)` key occurs in the preflop training table is rejected | all pass |
| T12 | N | **Licence gating**: a planted `LicenseRef-gtow-eval-only` row in `train`, a planted `hf_jevonmao` row in a `test_*` set, a planted `val` row whose `allowed_use` contains `"train"`, and a `review` row in the input of `build_publishable` are all rejected; `build_publishable` on a manifest with `agpl_review == "pending"` refuses, and on one with `agpl_review == "cleared"` writes a new directory in which own-solve and own-CFR rows are restamped `ok` while teacher rows stay `review` | all rejected / as stated |
| T13 | N | **Preflop completeness and labels**: for every emitted node of a fixture table, preflop rows cover all 169 classes exactly once with the canonical representative holes; `reach_class` and `m_reach` follow the class reach (threshold 0.02); `label_proc == 1` rows have a one-hot `freq`, `range_mode == "floored"` and `label_weight == 0.8 * 0.5 * m_offtree`; best-response labels and EVs equal an **independent numpy best response** (shares no code with the CFR module) within 1e-6; on-path row EVs equal the CFR+ table within 1e-3 bb; nodes with `node_mass < 1e-4` are absent | exact coverage |
| T14 | N | **Round trip**: raw states -> canonicalise -> row -> stub renderers `data/testing/spec_lines.py` for just the `[SPEC]` and `[RNG]` lines (so this test does not wait on the full renderer; the full-prompt test is `prompt_template_v1.md` T14) -> parse both lines with the regexes of section 3; `prompt_template_v`, `bet_menu_v`, `stack_depth.bb`, `solver=` (equals `solver_visible`) and `u_str` match the row | all match |
| T15 | Y | **Solver-commit drift**: after any solver rebuild, re-solve a fixed set of 50 spots (no `frame_override` needed: the rebuilt solver has its own cache partition); compare to stored labels as in T6, with the provisional tolerance until the T6 calibration exists | pass, or the commit is declared incompatible and `solver_commit`/`solver_patch_id` mismatches invalidate the cache |
| T16 | N | **Determinism and serialisation**: building the same dataset twice with the same seeds, with `SPOT_GIT_OVERRIDE` pinning `git`, yields the same `dataset_hash` for rows with `reasoning.kind in {none, programmatic}` (teacher text is nondeterministic and excluded); `provenance.generator.run_id` is part of every row and is the deterministic `H("run1", ...)` of 10.1; the build is identical with **1 and with 8 workers** (two-pass build, 9.5) and with numpy summation monkeypatched to reverse order (the `fsum` of 9.3); the example row of section 16 canonicalises to the bytes committed as `tests/fixtures/spot_schema_v1/example_row.jsonl`, whose length is **5,684 bytes including the final newline** and whose SHA-256 is the one pinned in 5.6; `canonical_dumps` is identical for `-0.0`, trailing zeros, and tiny values (`reach_deal`, `inclusion_prob`: nine significant digits, never an exponent). **Windows writer**: a shard written by the production writer is read back as raw bytes and contains no `b"\r"` and ends every line with `b"\n"`. **I/O routing**: a static lint bans the builtin `open` and `Path.write_*`/`write_text` under `data/` except in `data/io.py`, and a runtime test monkeypatches `builtins.open` and asserts that every open of a `.jsonl`, `.zst` or `.npy` file has `'b'` in its mode | identical; zero `\r`; lengths and hashes equal |
| T17 | Y | **`legal_from_tree` differential test**: the port of 4.6 equals the Rust tree's `available_actions` (ids, amounts, order) on 100k random nodes of random `m1` trees at both depths, plus unit cases for clamp, force-all-in, merge (with the `1e-12` tie factor), the **raise-form implicit all-in** (`m1t`, `add_allin_threshold` 1.5) and **the raise cap**: with cap 2 the sequence O, R, R is generated and the node after it offers only fold, call and all-in, with cap 1 only O, R (e.g. at pot 500, 75% bet = 375, 33% = 165). Run against the patched build and, when built, the pruning fallback, with `solver_patch_id` recorded | zero differences |
| T18 | N | **Menu hash alignment**: both `oracle/menus.json` (read by `oracle`) and this spec's code compute `tree_hash(entry) = 6318193ecfbd55c8...` and `tree_hash(entry.tree) = a1d29410a9623397...` for `m1` from the same file, and the dataset copy equals the file byte for byte; a one-chip change of any size changes both hashes | equal |
| T19 | N | **`solve_hash` uniqueness**: two solves differing only in `root_pot`, `root_eff_stack`, `root_line_str`, an inserted line (`tree_id`), `compression`, `range_mode`, `quant_bits`, `frame_override`, `solver_patch_id` or the range vector have different `solve_hash`; identical inputs have equal ones. Two rows with equal history and cards but different `range_id` or `tree_id` have different `spot_hash` and `node_hash` | all distinct / equal as stated |
| T20 | N | **Runout selection and planner**: the classifier of 9.4 is total over all (flop, turn) and (flop, turn, river) combinations of the synthetic population; selection is deterministic given (`solve_hash`, `sampler_seed`); the number of picks per street equals the quota when enough candidates exist; recorded `p_pick` values match the exact enumeration over hash orderings for small candidate sets, and a Monte-Carlo estimate over 2,000 fixed seeds within `z = 5` otherwise. **Planner**: at the inputs of 9.0 the planner returns mode A, `n_f = 667` with line quotas 467 / 167 / 33, `p_solve` equal to `n_{L,s} / N_s`, and for `N_target = 300,000` mode B with `n_f = 1,500`, `n_t = 5,250` and the failure at `W_max = 7`; the hand-off allocation of 700 children over 200 parents gives 3 each and 4 for the first 100 parents in `H("plan1", ...)` order and sums to `n_t` exactly (also when `n_t < n_f`, and for `n_t` = 3,500 over 1,500 parents) | pass |
| T21 | N | **Inclusion probabilities and estimators**: (a) on a synthetic population, the empirical row frequency of every (node, factor) cell over 20,000 fixed sampler seeds matches the stored `p_node`, `p_key` and `p_hand`, each cell tested with the binomial `sigma = sqrt(p (1 - p) / 20000)` and a Bonferroni `z` over the number of cells tested, and the PPS sampler of E2 always returns exactly `b` nodes (exact enumeration for populations of at most 8 nodes). (b) **T21b, the bb/100 estimator**: on a synthetic population with known per-state `reach_deal` and loss, `test_blueprint`-style sampling (E8) yields `bb100 = 100 / W_split * sum(w_i L_i)` whose mean over 5,000 seeds equals the population value `100 / W_split * sum(reach_deal L)` within its confidence interval, and the ratio estimator `bb_per_decision` equals the weighted population mean; with a planted truncated store the test shows the bias (so the exhaustive-store rule of 9.2 is checked). **T21c, the `reach_deal` normalisation**: with all-ones ranges at a flop root, the sum of `c_state` (9.5) over all 1,755 flop classes and all valid combos equals 1 within 1e-12; the same sum over all classes, **all** turn representatives (`p_pick = 1`) and combos equals 1, and likewise for the river; a joint-stabiliser variant of `N_raw` fails the check (the board-only form of 9.5 passes it) | pass |
| T22 | N | **Display mapping**: `remap_tokens` then its inverse is the identity on 10,000 generated thinks; the `public_summary` lint accepts "The opponent ..." and rejects a planted `Ah` token and the sentence start "As the pot ..." (a bare `As`, `Ad`, `Ah` or `Ac` followed by a space satisfies the boundary of the card regex, so the one regex covers it and no separate rule exists) | pass |
| T23 | N | **Redraw**: for a programmatic row, a redraw (`draw_index` 1) re-renders `think` and `public_summary`, the printed `u` equals the new `rng.u_str`, the verifier passes; a teacher row refuses a redraw | pass |
| T24 | N (fake) / Y | **Cross-spec consistency (X5)**: for a fixture node the printed `[SOLVER]` fold EV, the row's `ev_bb` of `fold` and the oracle's `ev_gross_bb` of `fold` are all 0, the oracle's `ev_net_bb(fold) == -ev_baseline_bb`, and `ev_bb - ev_baseline_bb == ev_net_bb` for every action; `w_expl(e)` of 6.4 equals the oracle's `label_weight(e)` on a grid of `e` from 0 to 0.06 | equal within 1e-9 |
| T25 | N | **Budget arithmetic and iteration**: the tables of 9.0 (the `N_target` table, `val` with 67 solves and 0.48 wall days, `test_blueprint` with 50 solves and 0.65 wall days) are reproduced by the planner function from its stated inputs (`wall_days`, `n_f`, `n_t`, flop-root fraction); with a synthetic pilot that reports `r_turn_root = 25` the planner returns `n_t = ceil(0.70 * N_target / 25)`; a synthetic build that ends 5% short triggers one top-up round of `ceil(shortfall / r)` solves and stops at `W_max` | exact |
| T26 | N | **Manifest and table**: a fixture `manifest.json` validates against the key list of 9.8 and every value R3 and D4 read has the stated type; a fixture `table.json` has `class_order` of 169 distinct names with the anchors `AA=0, AKs=1, AKo=13, KK=14, KQs=15, KQo=27, 32s=155, 32o=167, 22=168`, `class_combos` summing to 1,326, and arrays of the stated shapes; `pf_run_id` of the fixture table equals `"pfcfr_"` + 12 hex of the SHA-256 of the table serialised with `pf_run_id` blanked (4.2, 9.8); `manifest.json` has `agpl_review` and `build.rows_dropped` / `build.solves_dropped` | all pass |
| T27 | N (synthetic) / Y | **Hand-off frame**: for a monotone parent flop and a paired parent flop (a synthetic parent store with suit-symmetric ranges; on real solves under `slow_oracle`), the child's ranges after `meta.parent.parent_to_child_perm` are invariant under the stabiliser of the child's root board (max abs deviation below 1e-4 after quantisation, TBD-spike); `root_range_hash` is computed on the permuted vectors; two runs give the same permutation; a `turn_card` given in the child frame instead of the parent frame is rejected | pass |
| T28 | N | **Off-tree state and kind**: every synthetic off-tree row of the `test_offtree` generator gets exactly one `kind` (the table of 4.3.3 is total and its precedence resolves overlaps); `snapped` and `nearest_node` fixtures hold the menu size in `state.history`, keep `raw_action` apart, and pass R5, R6, R7, R7b and R20 on the model state; the later decisions of the same hand stay on the model state | pass |
| T29 | N | **Held-out drop semantics**: a synthetic `test_blueprint` build with planted dropped units recomputes `W_split_eff = sum W_s (1 - d_s)`; on a synthetic population in which the dropped boards have a higher loss, the Horvitz-Thompson estimate divided by `W_split_eff` is unbiased for the converged-board population (mean over 5,000 seeds within its confidence interval) and is shown biased when the drops are ignored; the gate of D7 fires at a 10% drop rate; for `test_onpolicy`, hands whose preflop line is outside the three solved lines leave both the numerator and `n_hands` | pass |

## 16. Complete example row

Spot from the plan (hero on the button holds Ah Qd, board Ks 9h 4c Ts, pot 1,250, villain checked the turn), as a **store-derived blueprint row**: it lives in the root-board-canonical solve frame, which here already equals the row frame (so `canon.perm` and `frame_solve_to_row` are the identity and `canon.raw` is null). Hero's hole is Ad Qs in that frame (G3 gives the raw-to-row permutation `hsdc` for the same spot when raw cards exist; this row's `spot_hash`, `node_hash`, `board_hash` and `board_set_hash` are G3's).

The numbers in `labels` are **illustrative** (no solver has run yet) but internally consistent: R5, R9, R10, R11, R16, R18, R19, R22 and T3 pass on this row. The EVs (3.61, 3.64, -11.37), the equity (0.288) and the mix (45/55/0) are chosen to match the worked example of `prompt_template_v1.md` section 9. `freq` is printed from the stored `uint16` values 29,576 / 35,959 / 0 (`u16/65535`), which is why it reads 0.451301 / 0.548699. `solve_hash` is the G13 vector of 5.6 (`depth=20000`, `tree=6318193ecfbd`, `rs=pfcfr_e8459b6f2e66`, `root=flop`, `line=r250c/`, `board=Kc9d4h||`, `pot=500`, `eff=19750`, `qb=16`, a stand-in `root_range_hash`, `mode=exact`, `comp=1`, `fo=-`, the pinned commit and `patch=none`). `k = 31` selects `check` although `bet:825` is the best action, which is how a mixed node looks. The flop-root solve has `root_pot` 500 and effective stack 19,750 (SRP at 200 bb). The sampling factors are illustrative: `p_solve = 32/98` (32 of the 98 train classes of the rainbow, unpaired, A/K-high stratum drawn for the single-raised line), `p_runout = 0.5`, `p_node = 0.0842`, `p_key = 0.4/6` (the mixed stratum drawn with probability 0.4 among 6 keys), `p_hand = 1/19` (one of 19 equal-share hands of the key). The licence is stamped `review` because the AGPL question is open (10.2).

**The reasoning block follows `faithfulness_checks.md` 2.2, 2.3 and 2.4 (cross-spec resolution v1.3), not this spec's own text.** `think` is the **five-line body** (`facts`, `read`, `mix (solver)`, `draw`, `claims`) of the canonical example S1 of that spec, transcribed into this row's frame (hero `Ad Qs`, board `Kc 9d 4h Tc`) and into this row's draw (`k = 31` selects `check`): checkable text is wrapped `{cN|...}`, the `claims:` line is the compact wire array form `[id,t,v,a,src]` (trailing defaults omitted), EVs would print with two decimals (the example cites none, as the canonical example does), and the `draw` line has the grammar `draw: u=0.dd k=K; cum: ...; pick ID (first cum above K)`. `reasoning.claims` is the same ten claims in the normalised `claims_v2` form (`id, t, src, a, v`, defaults of `faithfulness_checks.md` 4.1 filled in, decimal literals such as `0.29` and `15.5` preserved verbatim), and `claims_schema_v` is `claims_v2`. `public_summary` is the `check` variant of the `prompt_template_v1.md` 5.4 templates (the variant is `U64(row_id + "|summary") % 2 = 1`, the second one). The JSON action object for this row, by `completion_json` (7.4), is `{"action":"check","amount":null,"public_summary":"Choosing to check on the turn, K-high two-tone board, after a called flop bet."}`: three keys, no `mix`, no `claims`. The five think lines were checked against the layout and surface grammars of `faithfulness_checks.md` 2.3 and 4.2 by hand; the full `parse_completion` does not exist yet, so T16 and that spec's own tests (A-31 runs its canonical example) run it on this row once it does. The pinned SHA-256 and length were recomputed from this version (minified block, plus the final newline).

```json
{"spot_schema_v":"1.0.0",
 "hash_v":"h1",
 "prompt_template_v":"prompt_v1",
 "bet_menu_v":"m1",
 "bet_menu_hash":"6318193ecfbd",
 "solver_commit":"9d1509fe5077d019825f833eed04b16d342dfda1",
 "solver_patch_id":"none",
 "stack_depth":{"chips":20000,"bb":200},
 "blinds":[50,100],
 "row_id":"c5265005b534361ff0f5d2d88b8f993f",
 "ids":{"spot_hash":"47a570a17356566cdf3c86d3f74ad956","node_hash":"43dc0a1a0f53b240d1f064e73e4cc9b4","board_hash":"a90ba74a4496cf86843561395c948b1e","board_set_hash":"84ade6952601d9f7dcbab451e743207e","flop_class":"Kc9d4h","solve_hash":"1c30a87ef6e04dd9d1bc466ce081aad8","solve_rev":0,"range_source":"pfcfr_e8459b6f2e66","range_id":"pfcfr_e8459b6f2e66:exact:-"},
 "state":{"street":"turn","hero_seat":"SB","hero_hole":["Ad","Qs"],"hero_class":"AQo","board":["Kc","9d","4h","Tc"],"stacks":{"hero":19375,"villain":19375,"effective":19375},"pot":1250,"committed":{"hero":625,"villain":625},"to_call":0,"spr":15.5,"history":[{"street":"preflop","actor":"SB","act":"post","to":50,"add":50},{"street":"preflop","actor":"BB","act":"post","to":100,"add":100},{"street":"preflop","actor":"SB","act":"raise","to":250,"add":200},{"street":"preflop","actor":"BB","act":"call","to":250,"add":150},{"street":"flop","actor":"BB","act":"check","to":0,"add":0},{"street":"flop","actor":"SB","act":"bet","to":375,"add":375},{"street":"flop","actor":"BB","act":"call","to":375,"add":375},{"street":"turn","actor":"BB","act":"check","to":0,"add":0}],"history_str":"r250c/xb375c/x","legal":[{"id":"check","type":"check"},{"id":"bet:825","type":"bet","to":825,"add":825,"pct_pot":66},{"id":"allin:19375","type":"allin","to":19375,"add":19375,"pct_pot":1550}],"opponent":null,"offtree":null},
 "canon":{"perm":"cdhs","raw":null},
 "node_ref":{"solve_hash":"1c30a87ef6e04dd9d1bc466ce081aad8","node_id":412,"node_path":[0,2,1,32,0],"frame_solve_to_row":"cdhs"},
 "hand_ref":null,
 "labels":{"completeness":"full","mix_res":100,"actions":[{"id":"check","freq":0.451301,"mix_pct":45,"ev_bb":3.61,"ev_loss_bb":0.03,"in_support":true},{"id":"bet:825","freq":0.548699,"mix_pct":55,"ev_bb":3.64,"ev_loss_bb":0.0,"in_support":true},{"id":"allin:19375","freq":0.0,"mix_pct":0,"ev_bb":-11.37,"ev_loss_bb":15.01,"in_support":false}],"best_action":"bet:825","ev_best_bb":3.64,"ev_mix_bb":3.6265,"ev_mix_loss_bb":0.0135,"ev_baseline_bb":6.25,"tree_id":"6318193ecfbd","exploitability":{"chips":1.9,"pot_frac":0.0038,"bb":0.019,"target_pot_frac":0.01,"iterations":310,"root_pot":500},"node_mass":0.2113,"row_tolerance_bb":0.041334,"label_weight":1.0,"combo_reach":0.34,"combo_count":44.3,"combo_share":0.00503409091,"reach_class":"on_path","equity":0.288},
 "rng":{"mix_res":100,"k":31,"u_str":"0.31","cum_pct":[45,100,100],"label_action":"check"},
 "target":{"action":"check","amount":null},
 "dropout":{"p_blind":0.25,"drop_u":0.4221,"solver_visible":true},
 "provenance":{"label_source":"own_solve","state_source":"blueprint","range_mode":"exact","reasoning_source":"programmatic","generator":{"git":"0000000","run_id":"7eee7c8792fc","dataset_seed":"ds57","sampler_seed":1},"teacher":null,"parent_row_id":null,"upstream":null,"license":{"id":"LicenseRef-project-data","redistribution":"review","note":"AGPL-3.0 solver output; publication pending legal review (spot_schema_v1 section 10.2)"},"allowed_use":["train","eval"]},
 "reach_deal":0.00000000113564247,
 "split":{"name":"train","set_version":"v1","split_v":"split_v1","model_version":null},
 "sampling":{"stratum":"turn|check-to-hero|mixed","p_solve":0.326530612,"p_runout":0.5,"p_node":0.0842,"p_key":0.0666666667,"p_hand":0.0526315789,"inclusion_prob":0.0000482348728,"sample_epoch":0,"sampler_seed":1},
 "reasoning":{"kind":"programmatic","template_id":"turn_mixed_v1","think":"facts: hero {c1|Ad Qs}; board {c2|Kc 9d 4h Tc}; {c3|pot 1250}; {c4|SPR 15.5}; {c5|villain called a 75% flop bet}.\nread: {c6|ace-high, no pair, a gutshot}; {c7|4 outs to a straight}; vs villain's range {c8|equity 29%}.\nmix (solver): {c9|check 45, bet:825 55, allin:19375 0}\ndraw: {c10|u=0.31 k=31; cum: check 45, bet:825 100, allin:19375 100; pick check (first cum above 31)}\nclaims: [[\"c1\",\"card\",\"AdQs\"],[\"c2\",\"card\",\"Kc9d4hTc\",{\"p\":\"board\"}],[\"c3\",\"game_fact\",1250,{\"p\":\"pot\"}],[\"c4\",\"spr\",15.5],[\"c5\",\"game_fact\",null,{\"p\":\"street_action\",\"who\":\"villain\",\"action\":\"call\",\"street\":\"flop\",\"pct\":75}],[\"c6\",\"hand_class\",null,{\"made\":\"no_pair\",\"high\":\"A\",\"draws\":[\"gutshot\"]}],[\"c7\",\"outs\",4,{\"target\":\"straight\"}],[\"c8\",\"equity\",0.29],[\"c9\",\"solver_mix\",{\"check\":45,\"bet:825\":55,\"allin:19375\":0}],[\"c10\",\"chosen_action\",null,{\"u\":31,\"action\":\"check\"}]]","public_summary":"Choosing to check on the turn, K-high two-tone board, after a called flop bet.","claims":[{"id":"c1","t":"card","src":"prompt","a":{"p":"hero"},"v":"AdQs"},{"id":"c2","t":"card","src":"prompt","a":{"p":"board"},"v":"Kc9d4hTc"},{"id":"c3","t":"game_fact","src":"prompt","a":{"p":"pot"},"v":1250},{"id":"c4","t":"spr","src":"prompt","a":{},"v":15.5},{"id":"c5","t":"game_fact","src":"prompt","a":{"p":"street_action","who":"villain","action":"call","street":"flop","pct":75},"v":null},{"id":"c6","t":"hand_class","src":"prompt","a":{"made":"no_pair","high":"A","draws":["gutshot"],"absent":[],"exclusive":false},"v":null},{"id":"c7","t":"outs","src":"prompt","a":{"target":"straight"},"v":4},{"id":"c8","t":"equity","src":"prompt","a":{"hand":"hero","vs":"range"},"v":0.29},{"id":"c9","t":"solver_mix","src":"prompt","a":{},"v":{"check":45,"bet:825":55,"allin:19375":0}},{"id":"c10","t":"chosen_action","src":"prompt","a":{"u":31,"action":"check"},"v":null}],"claims_schema_v":"claims_v2","claims_verified":null,"verifier_v":null}}
```

(The key-per-line layout is for reading only; the canonical line has no whitespace and is committed as `tests/fixtures/spot_schema_v1/example_row.jsonl`.)

Arithmetic checks. Chips: 19,375 + 19,375 + 1,250 = 40,000; 625 + 625 = 1,250 = sum of `add` (50+100+200+150+375+375 = 1,250); flop bet 375 = 75% of 500; the flop-root `exploitability.pot_frac` = 1.9 / 500 = 0.0038; `bb` = 1.9 / 100 = 0.019. Legal: 825 = rhu(0.66 x 1,250) = rhu(825.0); all-in `pct_pot` = (200 x 19,375 + 1,250) // 2,500 = 1,550 (19,375 / 1,250 = 15.5). Labels: 29,576 / 65,535 = 0.4513008 and 35,959 / 65,535 = 0.5486992 print as 0.451301 and 0.548699; 100 x freq = 45.1301 and 54.8699 give floors 45 and 54 and `d = 1`; the larger fractional part (0.8699) takes the point, so `mix_pct` = 45 / 55 / 0; `ev_mix_bb` = 0.451301 x 3.61 + 0.548699 x 3.64 = 3.62646097, written 3.6265; `ev_mix_loss_bb` = 3.64 - 3.6265 = 0.0135 (from the printed strings, 2.12); `ev_loss_bb` = 0.03, 0.0, 15.01; `ev_baseline_bb` = 625 / 100 = 6.25. Tolerance: `row_tolerance_bb` = 0.019 x max(1, 1 / sqrt(0.2113)) = 0.019 x 2.17546 = 0.041334 (precision-50 `Decimal`, rounded half up to six decimals). `combo_share` = 44.3 / 8,800 = 0.00503409091 (with an illustrative `Z_node` of 8,800). RNG: `cum_pct` = [45, 100, 100] and `k = 31` < 45 selects `check`; `k` and `drop_u` (0.4221, so solver-visible) come from `dataset_seed = "ds57"` and the `row_id` (5.6); `generator.run_id` = `H("run1", ["0000000", "ds57", "1", "1", "0"])[:12]` = `7eee7c8792fc`. Sampling: 0.326530612 x 0.5 x 0.0842 x 0.0666666667 x 0.0526315789 = 0.0000482348728 (the product of the stored nine-digit factors). Reach: |Stab_B| = 1, so `N_raw` = 24 and 24 / 1,221,511,200 x 0.34 x 0.17 = 1.13564247e-9, written `0.00000000113564247`. Think and claims: the stated mix `check 45, bet:825 55, allin:19375 0` equals `mix_pct`; the draw line gives `cum` 45, 100, 100 and `k = 31 < 45` picks `check`, equal to `rng.label_action`; the claims line has ten claims with ids `c1`..`c10`, each wrapped once, exactly one `solver_mix` and one `chosen_action`; no EV is cited, so none of the printed EVs (3.61, 3.64, -11.37 at two decimals) appears in the think. The canonical line is **5,684 bytes including the final newline** (T16 asserts the length).

## 17. Open questions

1. Does publishing a dataset of labels produced by the AGPL-3.0 postflop-solver carry AGPL obligations, or are solver outputs unencumbered? (Affects `license.redistribution` for own rows; needs a legal read before any publication. **TBD-legal:** until it is answered, own rows are stamped `review`, `manifest.agpl_review` is `"pending"`, and `build_publishable` refuses, 10.2.)
2. The EV convention of 6.2 is derived from `interpreter.rs`, not yet measured: the spike runs the four independent checks of T8 (the `ev(fold) == 0` invariant could not confirm it). If an offset appears, only the oracle client changes. The choice of the *gross* quantity for rows, `[SOLVER]` and claims is decided here (6.2, X5) and was ratified in `oracle_api.md` D8 (X5 closed in v1.3: two named quantities, `ev_gross_bb` in rows and strings, `ev_net_bb` in the oracle API, audit tables and eval).
3. Confirm in the spike that a `Bet` or `Raise` forced to `AllIn` (`force_allin_threshold`) collapses with the explicit `a` through `actions.dedup()`, and that the tree sizes of `m1` are unaffected by the second `a` token. The bet list and the raise list never meet at one node, so the two explicit `a` tokens cannot duplicate each other (4.5 rule 1); duplicates arise only from clamping and forcing, or from the implicit all-in of a menu with `add_allin_threshold > 0`.
4. Rendering the prompt in the row frame means the model never sees raw suit assignments. Is canonical-only rendering enough, or should training randomly re-draw an isomorphic frame per epoch (`render_frame = "random"`, hashes unchanged)? v1 decision: canonical only.
5. Is `mix_res = 100` (percent) fine enough? The rounding error is strictly below 1 point per action and actions below about 1% can round to 0 (7.7); revisit if the total-variation distance or the mass rounded to zero reported by D5 exceeds the Stage 1 KL threshold. `prompt_template_v1.md` open question 5 asks the same.
6. The planning constants are all guesses to be replaced by the Stage 0a measurements: `T_f` and `T_t` (9.0), the measured rows per accepted solve, the line mix 70 / 25 / 5, `B_solve = 60` and its diversity rationale, `W_max`, the held-out wall caps and acceptance thresholds, `n_op_classes`, the off-tree street mix and size distribution, `collapse_allin_pct_stack`, runout counts (6 turn cards x 2 rivers), `K_node = 6`, street quotas, the 0.02 on-path threshold, the 0.001 range floor, the 0.85 mixed threshold, `k_tol`/`eps_mass` of `row_tolerance_bb`, the label-weight constants, `reg_permille` and the store budget. Derive them from the measured solve table of the `m1` matrix (nodes per solve, time, RAM, label-store size per solve).
7. The jevonmao `scenario` text and the meaning of `action_freq` were not read in full; whether state reconstruction (pot, stacks, history) is feasible for a useful fraction of its 468k rows is unknown. If infeasible, drop the import and keep only the licence rules.
8. Held-out flop fractions (about 12% test, 8% val per stratum) leave 1,418 of 1,755 flop classes for training (11.2). The 40,000-row plan runs only 667 flop-root solves (467 single-raised, 167 3-bet, 33 4-bet), about 0.47 solves per train class and at most one per (class, line), so about a third of the train classes have a single-raised solve. Check that every texture stratum is covered (the planner allocates per stratum, 9.0), otherwise reduce the test fraction or raise `B_solve` first.
9. `reach_deal` is null for on-policy states; 11.3a now defines the on-policy estimator through `hand_ref` and `n_hands` and the off-tree set as bb/decision only, but `eval_variance.md` has not adopted these fields yet (X9), and the off-tree frequency model `f_kind` needs a human log before a bb/100 exists for that set.
10. Whether the preflop tree with 3-bet/4-bet sizes of 9 bb / 21 bb (TBD-spike, the oracle's placeholders 900 / 2,100) is the right v1 menu needs the preflop CFR+ build; changing it bumps `bet_menu_v`. The `m1` preflop block is hashed and normative for every `m1` row, and the own CFR+ of `oracle_api.md` 6 is the preflop source for `m1` datasets (shared decision 3). Ranges or precomputes built from the 250/875/1925 exports of GTOpen's Preflop Lab (`docs/STATUS.md`) are registered under their own `menu_id` and `bet_menu_hash` (for example `m1g`) and never feed `m1` rows or `m1` cache keys.
11. Cross-spec items this spec depends on are the table X1-X14 of 9.1; after the v1.3 cross-spec resolution X5, X6 (definition; the code is pending), X9, X10, X11 and X14 are closed, and X12 (`m1s` retry) is the one still open in the oracle spec.
12. **Closed in v1.3.** The think block is the five-line body of `faithfulness_checks.md` (normative), the JSON object after `</think>` carries only `action`, `amount` and `public_summary`, and `reasoning.claims` stores the parsed `claims_v2` list; `prompt_template_v1.md` was changed to match (7.4, 12).
13. `walk` equity cost at the flop and turn (F15) may force the diversity key to use EV rank instead of equity quintiles; measured in the spike.
14. Should `row_tolerance_bb` (informational, 6.1) be replaced or complemented by a measured per-row `ev_se_bb` from a 2x-accuracy re-solve on a sample, used for `label_weight` and calibration? The Tier B threshold is not in question: it is the oracle's solve-level `solver_tolerance_bb`. Needed once the T6/T15 data exist.
15. Size of an untruncated flop-root store for the `test_blueprint` solves (9.2): at 5,000 to 10,000 nodes it is 117-234 MB per solve; with the 50 test solves of the planner (9.0) plus the replicates of the noise floor that is 6-12 GB (12-23 GB with the replicates). Measure it, and fall back to a truncated store with a reported truncation term if it does not fit.
16. How much turn and river volume the board-set blocklist really removes (11.1 estimates about 10% of turn and 1% of river board classes); measure it on the first dataset and, if it is larger, revisit the hand-off planner of 9.0 before changing the split.
17. `combo_reach` and the 0.02 on-path threshold are relative to the seat's maximum root weight (6.1), so the same threshold is a different absolute reach in a single-raised pot, in a 4-bet pot and in a hand-off child, which renormalises again. An absolute threshold (`combo_reach * root_scale[seat]`) would be line-independent but would drop most hands of 4-bet pots. Measure the absolute reach of the first hand below 0.02 per line type in the spike and decide; a change is a `hash_v`-neutral parameter change but moves `m_reach` and the E3 candidate sets.
18. Size of the held-out wall caps (9.0b): 100 on-policy classes x 3 lines = 300 flop-root solves at 3,600 s worst case is 300 machine-hours before any play; if the spike's cost per accepted solve is much above the planning 900 s, shrink `n_op_classes` (the estimand shrinks with it, D-4) or accept 1% pot as the target.
19. PLAN.md (in rewrite when this spec was revised) records owner decision 11: the GTOpen CUDA engine for flop solves with a trimmed menu (one raise per street plus all-in; OOP flop 75%, IP flop 33/75%, turn 66%, river 100%). Shared decision 3 of this workflow fixes the postflop-solver subprocess and menu `m1`, and the cross-spec resolution keeps it: any flop-root ranges or precompute built from GTOpen exports (875/1925 preflop sizes) or its trimmed flop menus (`var_H`, `var_I`, `v1g`) stay conditional on the owner decision and are registered under their own `menu_id`, `bet_menu_hash` and `tree_hash` (one menu per dataset, 4.5 rule 7); they never feed `m1` rows or `m1` cache keys. `T_f` of 10-30 s would be the D-2 trigger. Nothing else in this spec changes.

