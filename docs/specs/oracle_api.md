# Oracle API spec (v1)

Status: draft for the Stage 0a spec freeze. Written 2026-10-16. v1.1 applied two independent reviews; **v1.2 (2026-10-16) applies two further reviews and folds in the measured Stage 0a spike results (`docs/spike/RESULTS.md`, `docs/STATUS.md`, section 1.1)**; the cross-spec resolution of 2026-10-17 (v1.3, section 13) aligned this spec with its seven siblings; a verification pass on 2026-10-17 re-checked every finding of those two reviews against the text, recomputed the arithmetic and the golden hashes, and made the small corrections listed at the top of section 13. All blocker and major findings are applied; section 13 lists what changed, what was rejected and the open mismatches in sibling specs.
Owner: `oracle/` (Rust CLI crate `oracle/hu-oracle/`, Python package `oracle/`). Consumers: `data/`, `agent/` (SolverBot, Tier B check), `eval/`, `features/` (range tracker), `ui/` (post-hand audit).

This spec is self-contained. Every guess is marked (TBD-spike); the Stage 0a spike replaces them. Authority: `docs/PLAN-REVIEW.md` (26 amendments) over `PLAN.md`; measured numbers in section 1.1 over any estimate in this document.

## 0. Scope and decisions

The oracle is the ground truth for every label, reward, gate and Tier B/C action. It answers one question: for a spot (board, pot, stacks, two ranges, bet menu), what are the equilibrium strategy, EV and equity of every hand at every node, and how accurate is that answer. It also answers the on-policy question: what would each action of an arbitrary hero hand (including a hand the equilibrium never plays) be worth.

| # | Decision |
|---|---|
| D1 | Postflop (flop, turn, river) = `b-inary/postflop-solver`, pinned commit `9d1509fe5077d019825f833eed04b16d342dfda1` (2023-10-01, "docs: update README"), cloned at `third_party/postflop-solver` (never edited). The only local change is the optional `max_raises` patch of section 4.3 rule 4 and appendix A, applied to a build copy and identified by `patch_id`. Full cards, no abstraction. |
| D2 | The solver runs in a **separate persistent subprocess** `hu-oracle` speaking line-delimited JSON on stdin/stdout. No PyO3. The crate links the library, so it is AGPL-3.0-or-later; the Python side never links it. |
| D3 | Preflop = our own numpy CFR+ over 169 lossless classes with equity-realisation leaves (section 6). It hands **1,326-combo reach vectors** to the solver and, since v1.1, also answers `node()` queries with per-action EVs so `[SOLVER]` and the Tier B check work preflop. |
| D4 | The 1,326 order is the solver's `Range::raw_data` order = `itertools.combinations(range(52), 2)` over card ids (section 2). All range, strategy and EV vectors crossing the boundary use it. |
| D5 | Bet menu is a versioned `TreeSpec` (`menu_id`, section 4.10). Re-raises are capped by `max_raises_per_street` (our extension, section 4.3 rule 4). Off-menu human sizes are inserted into the live tree with `add_lines` and the street is re-solved from the real pot (section 4.7): in P-mode (narrowed ranges, primary, `action_translation` D3) through plain `solve`, or in L-mode (`ensure_session`: the bot's own earlier decisions locked). A real action with zero equilibrium reach is **not** mapped to a nearest node on the live path: the human's range is pinned to the real token and the street re-solved (section 4.7 item 6). Nearest-node mapping is only a fallback for cached lookups (ladder step 5). |
| D6 | One solve yields **node-level labels** for all hands via `walk` (section 4.6); accuracy is reported as achieved exploitability in chips and as a pot fraction. `label_weight(e)` is owned by this spec (section 5.1) and called by `spot_schema_v1`. |
| D7 | Action order everywhere (including `[LEGAL]`) is the solver's native order: fold, check, call, bet/raise ascending by amount, all-in last (`Action` derives `Ord`; `push_actions` sorts). |
| D8 | **EV convention (normative; two named quantities, each with one scope; cross-spec resolution v1.3).** `ev_net_bb` = expected net chips of the whole hand from hand start (so fold = `-ev_baseline`), in bb. It is the quantity of this API, of the audit tables of `hand_history_schema` (`best_ev_bb`, `checked_ev_bb`, `solver_audit_actions.ev_bb`), of the Tier B check inputs and of `eval_variance` `q_net_bb`. `ev_gross_bb = ev_net_bb + ev_baseline_bb` is the solver's raw from-node value (fold = 0) and is **the only EV that is printed or stored in a dataset row**: `[SOLVER]`, `read:` clauses, `solver_ev` claims, `spot_schema_v1` `labels.actions[].ev_bb`, the preflop `ev_bb` and every UI string, `solverbot_mvp` templates included. All printed EVs have two decimals. The `fold = 0` invariant holds for `ev_gross` only. Differences between actions are identical in both, so a printed EV pair always yields the same loss as the net pair. `ActionStat` carries both fields. Section 2.4. |
| D9 | Stack depth is a request parameter; 200bb (20,000 chips) benchmark, 100bb fallback. `starting_pot`/`effective_stack` are `i32` chips. No rake (`rake_rate = rake_cap = 0`). `stack_depth_bb` always means the **hand-start** depth (section 5.1). |
| D10 | **Any hero hand can be evaluated.** `SpotSpec.range_mode` in `{exact, hero, floored}` (section 4.3 rule 2) plus path locks (section 4.7) guarantee that a hero hand with zero equilibrium reach never silently gets EV 0; the oracle raises `E_HERO_NOT_IN_RANGE` instead. Live play uses `hero`; on-policy dataset rows use `floored` or `hero`. |
| D11 | Support is defined once: an action is **in support** iff its client-side `freq > 0` after optional purification (`purify_min_freq`, default 0). `[SOLVER]`, `draw_action`, `in_support` and the dataset labels read the same `freq` vector (section 5.1). The Tier B veto has **two legs**: (1) the played token is out of support (`freq == 0`, or not a legal token of the node) and (2) its EV loss versus the best action exceeds `max(0.3 bb, 2 x solver_tolerance_bb)`. There is no veto on a low-but-positive frequency. `purify_min_freq > 0` moves the label distribution away from the raw solver mix (the inverse-CDF draw is exact only over the purified `freq`), so its value is stored on every row. |
| D12 | `degraded` results are never labels, rewards or eval-gate samples, but they are playable (section 10). One definition: `degraded = (ladder_step >= 3) or approx or approx_range or (exploitability_pot > accept_factor x tier target)`. Eval gates additionally require `exploitability_pot <= tier target` (no accept-factor slack): `SolverResult.gate_ok`. `degraded` is a **`decide()`-only** flag: it does not apply to direct `solve()` calls, whose acceptance is the caller's (held-out and regression-suite units of `spot_schema_v1` 9.0b are accepted only if `exploitability_pot <= build target`, i.e. `gate_ok`; training and val labels use `label_weight(e)`). |
| D13 | **Suit frame.** The client canonicalises every unlocked request (board, both 1,326 vectors, hero hand, `root_history`, `deals`) into the canonical suit frame before sending; the worker never sees caller suits for those requests, and every public client method translates tokens, hand strings and vectors back (section 8.3). Locked requests are sent in the caller's frame (sigma = identity) and are never cached. |
| D14 | **Flop policy at 200bb (measured, section 1.1).** No measured 200bb flop solve met the 30 s live gate (fastest 263.9 s), and about half of the flops do not fit 30 GiB in 32-bit storage. Defaults: `compression: true` for every flop solve; live flop solving is **off** at 200bb (`OracleConfig.flop_live_enabled = False`); flop decisions come from the cache or the precompute, and live solving starts at the turn (the plan's fallback rule, `PLAN.md` 4.2 item 4, is triggered). The `live` flop limit of section 5.4 applies only to configurations that pass the gate (100bb, `m1r`, 3-bet pots; TBD-spike). |

## 1. Sources read

All files below were read in full or in the cited ranges from the pinned clone (local; no network needed). The v1.1 revision re-read the ranges marked (r). The v1.2 revision re-read `count_num_action_nodes` (`action_tree.rs` L1043-1052), the `TreeConfig` derive of `Default` (L82), the raise loop of `push_actions` (L628-L655), `base.rs` L333 and L530, and the visibility of `card_pair_to_index` (`card.rs` L88), and took the measured numbers of section 1.1 from `docs/spike/RESULTS.md`.

| File | Used for |
|---|---|
| `third_party/postflop-solver/README.md`, `CHANGES.md`, `Cargo.toml` | Algorithm (Discounted CFR, gamma 3.0, strategy reset at powers of 4), isomorphism (turn/river chance cards only), 32-bit floats with optional 16-bit compression, crate features (`bincode`, `rayon` default; `zstd`, `custom-alloc` optional), dev suspended Oct 2023, breaking changes without version bumps (so: pin the commit) |
| `src/lib.rs`, `src/interface.rs` | Public re-exports (`pub use action_tree::*; bet_size::*; bunching::*; card::*; game::*; interface::*; mutex_like::*; range::*; solver::*; utility::*`, plus `file::*` behind the `bincode` feature); `Game`/`GameNode` traits (public through `interface::*`, not used by the worker); `interface.rs` is **not** a CLI, it is the generic game trait |
| `src/card.rs` | `CardConfig {range:[Range;2], flop:[Card;3], turn, river}`, `Card = u8`, `NOT_DEALT`, `card_pair_to_index` and `index_to_card_pair` (1,326 order; **both are `pub(crate)`, `card.rs` L88 and L99, so the worker reimplements the formula of 2.2**, verified by T5 and a `Range::get_hands_weights` round trip), suit-isomorphism detection |
| `src/range.rs` | `Range` (1,326 `f32` weights in [0,1], `FromStr` with `"AA:0.5"` weights, `from_raw_data`, `get_hands_weights`), `card_from_str`, `flop_from_str` (sorts flop ascending), `holes_to_strings` (higher card id first), `is_suit_isomorphic` (r: it compares `f32` weights for **exact equality**) |
| `src/bet_size.rs` | `BetSize`, `BetSizeOptions::try_from((bet_str, raise_str))`, `DonkSizeOptions::try_from(&str)`; suffixes `%`, `x`, `c` (additive, optional `{n}r` raise cap), `e`, `a` |
| `src/action_tree.rs` (r: lines 140-260, 296-400, 480-720, 764-840, 1004-1040) | `Action` enum, `BoardState`, `TreeConfig` fields, `ActionTree::new/add_line/remove_line/add_action/remove_action/invalid_terminals/available_actions/play/undo/total_bet_amount`, `push_actions` (amounts, all-in thresholds, merging, clamping), `BuildTreeInfo.num_bets`, `check_config`. `ActionTreeNode.amount` is `pub(crate)` |
| `src/game/mod.rs`, `src/game/base.rs` (r: 143-170, 259-275, 523-640) | `PostFlopGame` state machine (`ConfigError, Uninitialized, TreeBuilt, MemoryAllocated, Solved`), `with_config` (= `update_config` -> `init_card_fields` -> `init_root`, which already allocates the node arena), `private_cards`, `memory_usage()` (= 4 or 2 bytes x `num_elements` + `misc_memory_usage`), `allocate_memory(enable_compression)`, `count_num_nodes`. `PostFlopNode` is `pub` with private fields |
| `src/game/interpreter.rs` (r: 770-800, 870-925) | `back_to_root`, `apply_history`, `play`, `possible_cards`, `available_actions`, `current_player`, `is_terminal_node`, `is_chance_node`, `cache_normalized_weights`, `weights`, `normalized_weights`, `equity`, `expected_values`, `expected_values_detail` (EV forced to 0 when `is_fold \|\| w_normalized == 0.0`), `strategy`, `total_bet_amount` (pub getter), `lock_current_strategy` (hands with all entries <= 0 stay unlocked; `apply_swap` maps isomorphic chance cards), `unlock_current_strategy`, `current_locking_strategy` |
| `src/game/evaluation.rs`, `src/game/tests.rs` | Terminal payoffs (net result relative to hand-start stacks) and the `all_check_all_range` test that pins the EV convention (starting pot 60, EV average 30) |
| `src/solver.rs` (r), `src/utility.rs` (r: 245-360) | `solve` (checks exploitability when `(t+1) % 10 == 0 \|\| t+1 == max`), `solve_step`, `finalize`, `compute_exploitability`, `compute_current_ev`, `compute_mes_ev` (both subtract `starting_pot/2`; average of `mes_ev` = exploitability when unraked); locked nodes are honoured by the best-response computation |
| `src/game/serialization.rs`, `src/file.rs` | `set_target_storage_mode`, `save_data_to_file`, `load_data_from_file(path, max_memory_usage)`; `zstd` feature needed for compressed files; `file.rs` is gated on feature `bincode` |
| `examples/basic.rs`, `examples/node_locking.rs` | Reference calls and the numbers in the acceptance tests (section 11) |
| `oracle/README.md`, `oracle/pfs-cli/src/main.rs`, `oracle/pfs-cli/Cargo.toml`, `oracle/pfs-cli/.cargo/config.toml`, `oracle/spike/run_spike.py` (the parallel spike) | Naming alignment. The spike CLI is one-shot per process; it needs `-A dangerous_implicit_autorefs` and `target-cpu=native` rustflags to build on the current toolchain; **the crate's `bincode = "2.0.0-rc.3"` requirement no longer compiles against current bincode 2.x, so the spike builds with `default-features = false`** (consequences in section 8.5); `rayon::ThreadPoolBuilder::num_threads(n).build_global()` is used for threads (verified in `rayon-core-1.13.0/src/lib.rs`). The spike driver extends boards with filler cards, uses approximate ranges and the threshold-route menu (`raise "2.5x"`, `add_allin_threshold 1.5`, **no raise cap**: `m1t` of 4.10, not `m1`): fine for memory and time sizing (section 1.1), not for the section 9 table |
| `docs/spike/RESULTS.md`, `docs/STATUS.md` (v1.2) | The measured memory, solve time and RSS of the spike (section 1.1); the facts that set D14, the compression default, the live limits and the 9.3 budget |
| Sibling specs (r): `spot_schema_v1.md` s4.5/6.2/6.4/6.5/9, `eval_variance.md` s6-s8, `solverbot_mvp.md` s2/4.2/6, `action_translation.md` s5/8/15, `prompt_template_v1.md` s4 | Cross-spec contracts resolved in sections 4.8, 4.10, 4.11, 5.1, 5.3 and 10; open mismatches are listed in section 13 |

Solver facts that shape this design:

| # | Fact (file) | Consequence |
|---|---|---|
| F1 | Strategy, EV detail and equity vectors are indexed by `private_cards(player)`: hands with positive weight and no conflict with the board **given at config time**, sorted by `(low_id, high_id)` (`base.rs`). Hands that conflict with a later-dealt card stay in the arrays with zero weight. | The solve response sends `hands`/`combo_index` once; node records are aligned to them. Consumers mask by `combos > 0`. |
| F2 | `strategy()` is action-major: element `i * n_hands + j` (`interpreter.rs`). Value for board-blocked hands is "undefined". | Same layout on the wire; mask invalid hands. |
| F3 | `expected_values_detail(player)` is action-major for the acting player; `expected_values(player)` is the strategy-weighted per-hand EV. Both need `cache_normalized_weights()` after each move. **EV is forced to 0 for fold actions and for every hand whose normalised weight at the node is 0** (`interpreter.rs` L790-796). | Section 2.4 EV convention. A hero hand with zero reach at the node would show EV 0 for every action and a loss of 0: this is the D10 hazard, handled by `range_mode`, path locks and `E_HERO_NOT_IN_RANGE`. |
| F4 | `solve()` blocks and checks exploitability every 10 iterations; `solve_step(&game, t)` + `compute_exploitability(&game)` + `finalize(&mut game)` is the manual equivalent (`solver.rs`, `basic.rs` comment). | The CLI uses the manual loop to get wall-clock limits, cancellation and an exploitability trace. |
| F5 | Exploitability is returned in chips (same units as `starting_pot`); the examples set `target = starting_pot * 0.005` (`basic.rs`). | Targets are pot fractions on the wire; the CLI multiplies. |
| F6 | `PostFlopGame::with_config` already allocates the whole `node_arena` plus `hand_strength`, `valid_indices` and isomorphism tables (`init_root`, `init_card_fields`), and `memory_usage()` reports them inside `misc_memory_usage`; the four storage vectors (`storage1/2/ip/chance`) are allocated later by `allocate_memory` with `vec![0; n]`, so an OOM there aborts the process rather than unwinding. | Two-stage guard: a node-count pre-check **before** `with_config`, then `memory_usage()` before `allocate_memory` (section 4.3 rule 7). Windows commit limits via a Job Object (section 3). |
| F7 | The library panics on API misuse (`"Game is already solved"`, `"Memory is not allocated"`, invalid action index, terminal/chance node for `strategy`) and returns `Err(String)` only from builders (`ActionTree::new`, `PostFlopGame::with_config`, `Range` parsing). | The CLI wraps every request in `catch_unwind`; a panic = `E_PANIC` and the worker is recycled. |
| F8 | `lock_current_strategy(&[f32])` takes `n_actions * n_hands`; hands with all entries <= 0 stay unlocked; positive entries are normalised; it must be called after `allocate_memory` and before solving; panics at terminal/chance nodes (`interpreter.rs`, `node_locking.rs`). | `locks` field (section 4.3 rule 8). |
| F9 | The best-response computation honours locks (`compute_best_cfv_recursive` uses `max_fma_slices_uninit` at locked nodes), so exploitability of a locked solve is exploitability in the restricted game and still converges to about 0. `compute_mes_ev` and `compute_current_ev` are public (`utility.rs`). | Locked solves can use the same stopping rule; `probe` (section 4.8) reads the locked-side values. |
| F10 | Raise `PrevBetRelative(2.5)` gives `Raise(prev_amount * 2.5)` where `prev_amount` is the previous bet/raise **to-amount on this street**; there is no cap on re-raises except `Additive(adder, cap)` (`action_tree.rs`). `BuildTreeInfo.num_bets` counts bets and raises on the street (opening bet = 1) and resets at `Call`. | A "2.5x" menu re-raises repeatedly until all-in; the cap is a small patch in `push_actions` using `num_bets` (preferred, appendix A) or pruning with `remove_line` (fallback, F16). |
| F11 | `Bet/Raise/AllIn(amount)` are street-local **to-amounts** in chips (`Bet(120)`, then `Raise(300)` = 2.5 x 120; `AllIn(900)` with stack 900, `basic.rs`). `prev_amount` resets to 0 after a call. | Token grammar `bet:N`, `raise:N`, `allin:N` with the same meaning. |
| F12 | `ActionTree::add_line(&[Action])` inserts a bet/raise/all-in at an existing node; the prefix must exist, the last action must not (`action_tree.rs`). The inserted subtree is built with `build_tree_recursive`, i.e. with the tree's own `push_actions` rules. | `tree.add_lines` for real human sizes (section 4.7). |
| F13 | Only turn and river **chance cards** are isomorphism-reduced (`README.md`, `lib.rs`), and only when both ranges are **bit-equal** under the suit swap (`is_suit_isomorphic`). The flop is not reduced. `available_actions()` at a chance node lists representatives only; use `possible_cards()` and `play(card_id)`, which handles the suit swap (`interpreter.rs`). | The cache does its own flop-level suit canonicalisation (section 8). Symmetrised and dequantised carried ranges (section 8.2 steps 2 and 4) are what restore turn/river chance isomorphism; test T6c counts isomorphic river cards. Deals are tokens `deal:Ts`. |
| F14 | `weights(player)` is the raw reach per private hand after the history applied; `normalized_weights(player)` is the number of combos actually held (blockers applied) (`interpreter.rs`). | `weights` at a street boundary is the range handoff (section 7). |
| F15 | `equity(player)` costs O(#boards x #hands) at the flop root (`interpreter.rs` doc). | Equity is opt-in in `walk`, default only at street roots. |
| F16 | `add_line` silently rewrites `Bet(x)`/`Raise(x)` with `x == max_amount` into `AllIn(x)` (`action_tree.rs` L236-237, L825-831) and rejects bets after an all-in; `remove_action`/`remove_line` need the **exact** action (`Raise(amount)`, no wildcard) and each call runs `retain` over `added_lines` and `removed_lines`, so pruning k lines costs O(k^2). | The response returns normalised tokens (`tree.normalized_lines`); pruning is the fallback implementation of the cap only. |
| F17 | `ev_baseline[p] = starting_pot/2 + total_bet_amount()[p]`: `PostFlopGame::total_bet_amount()` is a public getter, and `node.amount + bias` (private `amount`) equals the acting player's own total because `node.amount` is the equalised contribution (`min` of the two totals) and `bias = max(own - opp, 0)` (`interpreter.rs` L779-796). | Section 2.4: the CLI never needs `node.amount`. |

### 1.1 Measured facts from the Stage 0a spike (`docs/spike/RESULTS.md`, `docs/STATUS.md`, 2026-10-16)

Machine: Ryzen 7 7800X3D, 16 threads, 47.2 GB RAM, native Windows; solver built with `target-cpu=native`, 16-bit storage ("mem16") for every timed solve, target 0.5% of pot unless stated. Sizes are GiB (2^30 bytes, as `oracle/spike/report.py` prints them), so the 30 GiB cap is `max_memory_bytes = 32,212,254,720`. **Menu caveat:** the spike's `v1` is the uncapped threshold-route menu, `m1t` of 4.10 (no raise cap, raise 2.5x, `add_allin_threshold 1.5`, no `a` tokens), and its `v1_raise_allin` is `m1r`. **`m1` with `max_raises_per_street 2` and explicit `a` tokens was not measured**; its tree lies between `m1t` and `m1r` and is the first run of the next spike batch (9.3 item 9). The spike's ranges are approximate (sizing only) and its turn/river solves reuse the full flop ranges, so those numbers are conservative.

| Quantity | Measured |
|---|---|
| 200bb SRP flop tree, `m1t`, mem16 (20 flops) | min 6.15, median 17.24, max 22.25 GiB; by texture: monotone 6.15-6.22, paired 12.98-14.16, two-tone 12.61-12.80, rainbow 20.32-22.25 |
| same trees, mem32 | 12.14 to 43.95 GiB. **10 of the 20 flops exceed the 30 GiB cap** (`Ks7h2d` 42.52, `Ah8s3c` 41.95, `Qd9c4s` 42.39, `Jh7d2c` 43.27, `Tc8h4d` 42.43, `9s6h2c` 43.34, `7d5c2h` 43.95, `6d5s4h` 43.82, `AcKd9s` 40.10, `Ac9d4h` 41.75); the other 10 are at most 27.97 |
| 200bb SRP flop solve time, `m1t`, compressed, 16 threads | monotone `Jc9c5c` 263.9 s; two-tone `Ts9s8c` 416.4 s; rainbow `Ks7h2d`, `Qd9c4s` and paired `As5h5d` **not converged at the 481 s cap**. At a 1% target the rainbow `Ks7h2d` took 583.7 s (exploitability 0.91%), so relaxing the target does not rescue CPU flop solving |
| 200bb SRP flop, `m1r` (`v1_raise_allin`) | mem16 2.34 GiB (`Ks7h2d`); solve 233.4 s (`Ks7h2d`), 46.4 s (`Jc9c5c`) |
| other flop trees, `m1t` | 200bb 3-bet pot mem16 2.22 GiB; 100bb SRP mem16 12.87 GiB (`Ks7h2d`); solve times not measured. The four-size menu (`v0_wide`) needs 93-185 GiB per flop and is infeasible |
| turn solves (5 boards per cell) | 0.0 to 0.7 s wall at every depth and pot type; 200bb SRP `m1t` 0.5 s p50, 0.6 s max |
| river solves | about 0.1 s wall |
| peak RSS against the mem16 estimate | 21.55 against 21.53 GiB (rainbow, 1% run), 12.81 against 12.80 (`Ts9s8c`), 6.22 against 6.20 (`Jc9c5c`): ratio 1.00 once storage is touched |

Consequences, which the defaults of this spec follow:

1. **Compression is on by default for every flop solve** (D14): 32-bit storage exceeds the cap for half of the 200bb flops, so a request with `compression:false` returns `E_MEMORY_BUDGET` for them. The compression-off arm of the 9.3 matrix is therefore a build-only memory measurement for those boards and a solved run only for boards that fit.
2. **Live flop solving is off at 200bb** (D14): no measured flop solve met the 30 s gate (fastest 263.9 s) and 3 of 5 `m1t` boards did not converge in 481 s; flop decisions come from the cache or the precompute, and live solving starts at the turn. A full 1,755-flop precompute is 129 h per pot type at the fastest measured flop (9.3 item 11).
3. **Turn and river `live` limits are 5 s**, about 7x the slowest measured turn solve (0.7 s), not the 15 s of the first draft.
4. **The `memory_usage()` estimate predicts the peak working set** (ratio 1.00 measured), so the 30 GiB working-set gate can be checked from the estimate before allocation (4.3 rule 7g).

## 2. Conventions

### 2.1 Cards and players

1. Card id `= 4 * rank + suit`; rank `2=0 ... A=12`; suit `c=0, d=1, h=2, s=3` (`card.rs`). Card string `"Ks"`. Board string = concatenated cards `"Ks9h4cTs"`, 3, 4 or 5 cards. The solver sorts the flop ascending by id; the dealt order of turn and river is kept.
2. Hand strings from the solver put the **higher card id first** (`holes_to_strings`: `"5c4c"`, `"2d2c"`). Wire hand strings use exactly that form. Parsers accept either order.
3. Player index: `0 = OOP`, `1 = IP`. Heads-up postflop: BB is OOP (0); the button/SB is IP (1). Wire keys are `"oop"` and `"ip"`.
4. Chips are integers; 1 bb = 100 chips (blinds 50/100). `bb` conversions are only done in the Python result types.

### 2.2 The 1,326 vector

`combo_index(lo, hi) = lo * (101 - lo) // 2 + hi - 1` for `0 <= lo < hi < 52` (`card_pair_to_index`). It equals the position in `list(itertools.combinations(range(52), 2))`. Index 0 is `2c2d` (printed `2d2c`), index 1,325 is `AhAs` (printed `AsAh`). Example: `AcTc` has `lo = 32` (Tc), `hi = 48` (Ac), index `32 * 69 // 2 + 48 - 1 = 1104 + 47 = 1151`. Range weights are `f32` in [0, 1] (`Range::from_raw_data` rejects anything else).

### 2.3 Action tokens (history grammar)

`fold | check | call | bet:N | raise:N | allin:N | deal:<card>`. `N` = chips, street-local to-amount (F11). A `history` is the list of tokens from the request's root. Mapping to the library: each non-deal token is matched against `available_actions()` and replaced by its index for `play(index)`; `deal:X` becomes `play(card_id)` and must be set in `possible_cards()`. Unmatched token: `E_HISTORY` with the list of legal tokens at that node.

### 2.4 EV convention (derived from `interpreter.rs` `expected_values_detail`, `evaluation.rs`, `tests.rs`)

The solver returns `ev_gross = net_result + invested_at_node`, where:

- `net_result` = expected chips won (negative: lost) over the whole hand, measured against hand-start stacks, because terminal payoffs are `+opponent_investment` or `-own_investment` and both players put `starting_pot / 2` in before the root;
- `invested_at_node` = `ev_baseline[p] = starting_pot / 2 + total_bet_amount()[p]` (F17). It is **per node and per player**, not per action: when facing a bet the baseline excludes the unpaid call. Derivation note: `starting_pot/2 + node.amount + bias` with `bias = max(own_total - opp_total, 0)`; `node.amount` is the equalised contribution, so the sum is the player's own total.

Hence `ev_gross(fold) = 0`, a check-down split has `ev_gross = ev_baseline`, and at the root the two players' range-averaged `ev_gross` sum to `starting_pot` (test T4). The normative per-action value is

`ev_net(action) = ev_gross(action) - ev_baseline[actor]` (chips; `/100` for bb),

so `ev_net(fold) = -ev_baseline[actor]`. Unit test (T4b): facing a bet of 120 into pot 200 at stack 900, `ev_baseline[actor] = 100 + 0`, fold has `ev_net = -100`, call has `ev_gross` that already contains the 120 call. A range-average `ev_net` at the root is zero-sum for the unraked game. `net` is relative to hand start, including the preflop money in `starting_pot / 2`.

### 2.5 Units

| Quantity | Unit |
|---|---|
| `exploitability` (library) | chips, average of both players' best-response gain, in the same scale as `starting_pot` |
| `exploitability_pot` | `exploitability / starting_pot` of the **solved root** |
| `solver_tolerance_bb` | `exploitability_chips / 100` |
| range scale | invariant: EV and exploitability do not change if one player's range is multiplied by a constant (EV is normalised by `num_combinations`). The client max-normalises ranges to 1.0 before flooring and quantising (T9) |
| time | `wall_ms` = request receipt to response written; `solve_ms` = time inside `solve_step` only (excludes build, alloc, exploitability passes, finalize) |

## 3. Components

| Component | Language | Responsibility |
|---|---|---|
| `hu-oracle` (`oracle/hu-oracle/`) | Rust, AGPL-3.0-or-later | Persistent worker around the pinned library; one `PostFlopGame` session at a time. Predecessor: the spike's `oracle/pfs-cli` (kept for the spike record). |
| `hu-equity` (`oracle/hu-oracle/src/bin/hu_equity.rs`) | Rust | Preflop class-vs-class equity table generator (section 6.1 item 4), sampled or `--exhaustive --cell h,k`; own 7-card evaluator, no library dependency. |
| `oracle.client.OracleClient` (alias `Oracle`) | Python | Spawns/recycles workers inside a Windows Job Object, speaks the protocol, canonicalises requests (D13), validates, applies the cache, admits solves against the RAM budget (section 5.3), measures peak working set and pagefile (`psutil.Process.memory_info()` fields `peak_wset`, `peak_pagefile` on Windows). |
| `oracle.preflop` | Python/numpy | Section 6. Built on a generic `cfr_plus(tree, leaves)` core (tested on Kuhn, T16d). |
| `oracle.canon`, `oracle.cache` | Python | Section 8. |
| `oracle.fake.FakeOracle` | Python | Fixture-driven pure-Python implementation of the same protocol (section 11.1). |
| `oracle/protocol.schema.json`, `oracle/tests/gen_fixtures.py` | JSON Schema 2020-12, Python | The schema mirrors the request/response/event shapes, the walk file lines and the error `detail` payloads of sections 4 and 10 field for field; `gen_fixtures.py` writes one complete, placeholder-free request/response fixture per op, per walk line type and per error code into `oracle/tests/fixtures/protocol/` (real values from `FakeOracle` and from recorded small solves); T1 validates them against the schema. The JSON in this spec abbreviates arrays as `"data":"<b64>"` or `[...]`; the committed fixtures never do. |

Build: `cargo build --release` in `oracle/hu-oracle` with `.cargo/config.toml` copied from the spike (`-C target-cpu=native`, `-A dangerous_implicit_autorefs`), dependency `postflop-solver = { path = "vendor/postflop-solver", default-features = false, features = ["rayon"] }` where `vendor/postflop-solver` is a copy of the pinned clone with `oracle/patches/0001-max-raises.patch` (appendix A) applied by `oracle/build.py` (`hello.patch_id` = blake2b-64 of the patch file, `"none"` when unpatched), plus `serde`, `serde_json`, `base64`, `rayon`, `rand`, `rand_chacha` (walk sampling, section 4.6; ChaCha8, so seeds reproduce across builds) and `blake2` (the walk seed `seed XOR blake2b-64(history)`). There is no IEEE binary16 encoding in v1 (all float arrays on the wire are `f32`), so no `half` crate. Do not enable `custom-alloc` (nightly only).

**Persistence build break.** The `bincode` and `zstd` features are **off** in v1: the crate's `bincode = 2.0.0-rc.3` requirement does not compile against current bincode 2.x (spike README). Section 8.5 persistence is therefore disabled until a pinned build works (committed `Cargo.lock` with `bincode` at `=2.0.0-rc.3` via `cargo update -p bincode --precise 2.0.0-rc.3`, or a `[patch]`; spike task S-bincode, TBD-spike). Nothing else in v1 depends on it.

**Worker command line.** `hu-oracle.exe --threads N --max-memory-bytes B --max-arena-bytes B [--enable-debug-ops]`. Threads are fixed per process (`rayon::ThreadPoolBuilder::new().num_threads(N).build_global()`, which can run once per process); a request cannot change them, so a "deterministic" run (T6b, `action_translation` end-to-end replay) uses a dedicated worker started with `--threads 1`. `--max-memory-bytes` and `--max-arena-bytes` are the worker-wide ceilings echoed by `hello`; a request's `control.max_memory_bytes` / `max_arena_bytes` may only lower them: the effective limit is `min(hello, request)`. `--enable-debug-ops` turns on `debug_panic` and `debug_alloc` (T10c, T12). Worker pool default: 1 worker x 16 threads; 2 x 8 for small turn/river data generation (TBD-spike).

**Process management (client, Windows).**

1. `subprocess.Popen` with `stdin` and `stdout` as **binary** pipes (no text mode, so no newline translation) and `stderr` redirected to a per-worker log file `runs/oracle/worker-{pid}.log` (or drained by a dedicated thread). A full stderr pipe must never block the worker.
2. Lines are read with a bounded reader; a line over 64 MiB (TBD-spike) raises `E_PROTOCOL` and recycles the worker.
3. Each worker is put into a **Job Object** (ctypes: `CreateJobObjectW`, `SetInformationJobObject` with `JOBOBJECT_EXTENDED_LIMIT_INFORMATION`, `JOB_OBJECT_LIMIT_PROCESS_MEMORY` with `ProcessMemoryLimit = job_factor x max_memory_bytes` (`job_factor` 1.25, TBD-spike) and `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, then `AssignProcessToJobObject`). Windows faults the pages of `vec![0; n]` in lazily, and a commit charge up to RAM plus pagefile is allowed, so an over-large request can thrash for a long time before it fails; the Job Object process memory limit makes the allocation fail deterministically at `job_factor x max_memory_bytes` and the worker dies (`E_WORKER_DEAD`).
4. Hang timeout for `solve` = `time_limit_ms + max(120 s, 5 x max_iteration_ms_seen x check_every)` (TBD-spike), plus `walk_timeout_ms` (default 600 000, TBD-spike) when the request carries `output.walk`; a standalone `walk` has `walk_timeout_ms`; `build`, `query`, `carry`, `drop` have 60 s. Build, alloc and finalize of a flop tree can exceed 30 s, which is why the grace is not a flat 30 s.
5. At most one request is in flight per worker, except `cancel`. Concurrency across workers, session pinning and RAM admission are the client's job (section 5.3, `OracleConfig`).

## 4. `hu-oracle` protocol v1

### 4.1 Transport

1. One JSON object per line (UTF-8, `\n`), requests on stdin, responses and events on stdout, logs on stderr. Flush after every line. Max line 64 MiB (TBD-spike); anything larger goes to a file (`walk`, `locks_path`).
2. Every request has `id` (client string) and `op`. Every response is `{"type":"response","id":<same>,"ok":true|false,"op":<op>, ...}`. Events are `{"type":"event","event":<name>,"id":<request id>, ...}`. Requests are processed in order; only `cancel` is read while a `solve` or `walk` is running (reader thread). An unknown request field is `E_BAD_REQUEST` (this includes `x_fake`, which only `FakeOracle` accepts, section 11.1).
3. Errors: `{"type":"response","id":..,"ok":false,"op":..,"error":{"code":"E_...","message":"...","detail":{}}}`. Codes and the `detail` keys of each code are in section 10. An error raised after the held session was dropped (4.3 rule 7, step b onward) carries `"session_dropped":true` next to `ok`; before that the held session is untouched.
4. **Array encodings.** `output.array_encoding` is `"json"` (nested number lists; default for single-node ops) or `"b64"` (default for `walk`). A binary array is `{"enc":E,"shape":[...],"data":"<base64>"}` with `E` one of:

   | `enc` | Layout | Used for |
   |---|---|---|
   | `b64f32` | little-endian IEEE f32 | ranges, `carry`, `query` with `b64`, and in walk dumps `reach`, `combos`, `ev` and (when requested) every other field |
   | `b64u16` | little-endian u16, decode `v / 65535` | strategy frequencies and equity in walk dumps (default) |
   | `b64i16` | little-endian i16 **chips**, saturating | `action_ev_net` in walk dumps (default; needs hand stack depth <= 327 bb, else `E_BAD_REQUEST`; request `encoding.action_ev_net:"f32"` for deeper stacks) |

   Decode: `np.frombuffer(base64.b64decode(s), dtype="<f4").reshape(shape)`. Multi-row arrays (`strategy`, `action_ev`) are action-major (F2). There is no binary16 encoding: `reach` and `combos` of floored hero combos can be below 6e-8 after a few own actions and would underflow to exactly 0 in f16, flipping the validity mask (4.5 rule 1).
5. **Non-finite values.** Before serialising any numeric array or scalar the worker checks `is_finite`; a NaN or infinity yields `E_NUMERIC` (never `null`, never a silently dropped field).
6. Ops: `hello`, `build`, `solve`, `query`, `carry`, `walk`, `cancel`, `drop`, `shutdown`; with `--enable-debug-ops` also `debug_panic` and `debug_alloc` (used only by T12 and T10c). One request and one response example per op is given where the op is defined (4.2 to 4.7); the committed fixtures are generated from the same shapes (section 3).
7. **Progress event** (only when `control.progress_every_ms > 0`, emitted at the next check point after the interval): `{"type":"event","event":"progress","id":"r-000123","iteration":120,"solve_ms":2290,"wall_ms":2570,"exploitability_chips":31.4}`.
8. **Cancel.** Request `{"id":"c-1","op":"cancel","target":"r-000123"}`; response `{"type":"response","id":"c-1","ok":true,"op":"cancel","cancelled":true}`. `cancelled:false` (still `ok:true`) means the target was not running (finished, queued or unknown). The target itself answers with its normal response and `status:"cancelled"` when the flag was seen before its final exploitability pass met the target.

### 4.2 `hello`, `drop`, `shutdown`

`{"id":"h-1","op":"hello"}` -> `{"type":"response","id":"h-1","ok":true,"op":"hello","protocol":1,"solver_commit":"9d1509fe5077d019825f833eed04b16d342dfda1","patch_id":"3f9c0a1b7d2e4c58","crate_version":"0.1.0","threads":16,"pid":8124,"features":["rayon"],"max_memory_bytes":32212254720,"max_arena_bytes":4294967296,"debug_ops":false,"session":null}` (values illustrative except the commit). The client refuses a worker whose `protocol` major, `solver_commit` or `patch_id` differs from the pinned values.

`{"id":"d-1","op":"drop","session":"s-17"}` -> `{"type":"response","id":"d-1","ok":true,"op":"drop","dropped":true}` (`dropped:false` when the session was already gone; `E_NO_SESSION` is not raised for `drop`). `{"id":"x-1","op":"shutdown"}` -> `{"type":"response","id":"x-1","ok":true,"op":"shutdown"}`, then the process exits 0.

**Debug ops** (accepted only with `--enable-debug-ops`, otherwise `E_BAD_REQUEST` with `reason:"unknown_op"`; they exist for T10c and T12 and are never sent by production code):

| Request | Response |
|---|---|
| `{"id":"z-1","op":"debug_panic","message":"boom"}` | `{"type":"response","id":"z-1","ok":false,"op":"debug_panic","error":{"code":"E_PANIC","message":"boom","detail":{"message":"boom"}}}`, then the worker exits (section 10, `E_PANIC`) |
| `{"id":"z-2","op":"debug_alloc","bytes":40000000000}` | allocates and touches `bytes` bytes with `vec![1u8; n]` and holds them until the reply: `{"type":"response","id":"z-2","ok":true,"op":"debug_alloc","allocated":40000000000}` when the allocation succeeds, and no reply (the Job Object kills the worker, `E_WORKER_DEAD` with `reason:"job_limit"` on the client) when it exceeds the limit |

### 4.3 `solve` request

```json
{
  "id": "r-000123", "op": "solve",
  "spot": {
    "board": "Ks9h4cTs",
    "starting_pot": 1250,
    "effective_stack": 19375,
    "hand_stack_depth_bb": 200,
    "min_bet": 100,
    "ranges": {
      "oop": {"w1326": {"enc": "b64f32", "shape": [1326], "data": "<b64>"}},
      "ip":  {"str": "QQ-22,AQs-A2s,ATo+,K5s+:0.5"}
    },
    "range_mode": "hero",
    "floor": 0.001,
    "hero": {"seat": "ip", "hand": "AhQd", "orbit_floor": false},
    "client_meta": null
  },
  "tree": {
    "menu_id": "m1",
    "flop":  {"oop": {"bet": "33%,75%,a", "raise": "2.5x,a"}, "ip": {"bet": "33%,75%,a", "raise": "2.5x,a"}},
    "turn":  {"oop": {"bet": "66%,a",     "raise": "2.5x,a"}, "ip": {"bet": "66%,a",     "raise": "2.5x,a"}},
    "river": {"oop": {"bet": "50%,100%,a","raise": "2.5x,a"}, "ip": {"bet": "50%,100%,a","raise": "2.5x,a"}},
    "turn_donk": null, "river_donk": null,
    "add_allin_threshold": 0.0, "force_allin_threshold": 0.15, "merging_threshold": 0.1,
    "max_raises_per_street": 2,
    "add_lines": [],
    "remove_lines": []
  },
  "control": {
    "target_exploitability_pot": 0.01,
    "max_iterations": 1000,
    "time_limit_ms": 5000,
    "compression": false,
    "check_every": 10,
    "progress_every_ms": 0,
    "max_memory_bytes": 32212254720,
    "max_arena_bytes": 4294967296,
    "finalize_reserve_ms": 0
  },
  "locks": [],
  "locks_path": null,
  "output": {"keep_session": true, "array_encoding": "json", "values": true, "walk": null}
}
```

The request above is a **worker-level** request, as a direct caller or the spike CLI would send it (a `str` range, `range_mode:"hero"` applied by the worker). (`control.frame_override` of rule 13 is a client-level field of `SolveControl`: the client applies it and never forwards it, so it is not in this wire example.) `OracleClient` sends `w1326` for both seats and `range_mode:"exact"` with `client_meta`, after preparing the vectors itself (rule 2, section 8.2).

Field rules:

1. `spot.board`: 6, 8 or 10 chars. `initial_state` is derived (`Flop`/`Turn`/`River`) and must match `CardConfig` or the library errors. The example is a turn-start spot (pot 1,250, stack 19,375; `(19375 + 1250/2) / 100 = 200` bb). `hand_stack_depth_bb` is the hand-start depth; if omitted the client derives `(effective_stack + starting_pot/2) / BB` and, if given, asserts agreement within 0.01 bb (valid because contributions are equal at every street root). The example's `compression:false` is legal because a turn tree is tens of MB (section 1.1); a flop request at 200bb sets `compression:true` (D14).
2. **Ranges and `range_mode` (D10).** `ranges.*` is exactly one of `w1326` (1,326 floats in [0,1]) or `str` (the library's range syntax: groups, `+`, dash ranges, `:weight`; `Range::from_sanitized_str` / `FromStr`). The Python client sends `w1326` only, and **prepares the vector itself** (section 8.2: zero board-blocked combos, max-normalise, symmetrise and quantise when `quant_bits` is set, apply the mode) and then sends `range_mode:"exact"` with the finished vector, so the key of section 8.1 is the vector actually solved. The client records the mode it applied in `spot.client_meta` (opaque to the worker, echoed in `spot_effective.client_meta`). The worker implements all three modes for direct callers (`str` ranges, the spike CLI, hand-written requests): it max-normalises each range, then applies the mode **before** any pruning:

   | `range_mode` | Effect | Use |
   |---|---|---|
   | `exact` | none | blueprint labels, dataset rows whose hero hand is in range, and every client-prepared request |
   | `hero` | only the hero's combo gets weight `max(w, floor)` (needs `hero`); with `hero.orbit_floor:true` also every suit-image of the hero combo under the suit permutations that fix the board | live play and evaluation of one known hand. **Cost (TBD-spike):** one extra combo, but the floored combo breaks the bit-equal suit symmetry that turn and river chance isomorphism needs (F13), so a `hero` solve may lose isomorphism and cost up to about 2-3x on monotone, paired and two-tone boards (the boards where isomorphism matters most: monotone flop trees are 6 GiB against 21 GiB for rainbow, section 1.1). `orbit_floor:true` keeps the symmetry at the price of up to `|Aut(board)| - 1` extra floored combos; both variants are measured (9.3) |
   | `floored` | every non-blocked combo of **both** seats gets `max(w, floor)` | on-policy dataset rows where the hero hand is unknown a priori (`spot_schema_v1` 6.5) |

   `floor` defaults to 0.001 (TBD-spike). Floored combos (`hero`: one combo, or its orbit; `floored`: all) are **exempt from `prune_below`**. Flooring all 1,326 combos can multiply `num_hands` (about 250 to about 1,300), and therefore time and memory, several times: `floored` is a dataset-only mode and its cost is measured in the matrix (section 9.3, `range_mode` axis). A `hero` hand that collides with the board is `E_BAD_REQUEST`. Floors below the quantisation step are raised (section 8.2): `effective_floor = max(floor, 1/(2^b - 1))` and is reported in the summary.
3. `tree.<street>.<player>.bet|raise`: strings handed unchanged to `BetSizeOptions::try_from((bet, raise))`. A street before `initial_state` is ignored. `tree.turn_donk` / `river_donk` are `null` (donk branch unused: OOP leads with its normal bet sizes) or a size string in `DonkSizeOptions::try_from(&str)` syntax, e.g. `"50%"`. `TreeConfig` = `{initial_state, starting_pot, effective_stack, rake_rate:0.0, rake_cap:0.0, flop_bet_sizes:[oop,ip], turn_bet_sizes, river_bet_sizes, turn_donk_sizes, river_donk_sizes, add_allin_threshold, force_allin_threshold, merging_threshold, max_raises}` (`max_raises: Option<i32>` is the patch field of rule 4; `-1` on the wire = `None`). The three thresholds are multiples of 0.001 on the wire (the canonical hashed form stores them as integer permille `*_pm`, section 4.10); anything else is `E_BAD_REQUEST`. `menu_id` is a label only: the worker ignores it; the client validates `tree == menus[menu_id].tree` (section 4.10) unless `menu_id == "custom"`.
4. **`max_raises_per_street` (our extension, F10, F16).** Definition: the maximum number of **non-all-in `Raise` actions per street after the opening bet** (a donk bet is the opening bet). All-in stays available wherever the library offers it. `-1` = unlimited (library behaviour). Allowed sequences on a street (O opening bet, R raise, A all-in):

   | cap | Raise-capable sequences | After the last allowed raise |
   |---|---|---|
   | 0 | O, then fold / call / A | n/a |
   | 1 | O, R | fold / call / A |
   | 2 | O, R, R | fold / call / A |

   Default 2 (TBD-spike; measure 1, 2, 3). Part of the tree hash. **The spike's numbers (section 1.1) were measured with no cap (`m1t`); `m1` with cap 2 is unmeasured** and sits between `m1t` and `m1r`; it is the first run of the next spike batch. Implementation (the semantics above are normative, the mechanism is a spike decision):
   - **Default: patch.** `oracle/patches/0001-max-raises.patch` (appendix A) adds `TreeConfig.max_raises: Option<i32>` and skips the `PotRelative`, `PrevBetRelative` and `Geometric` raise branches in `push_actions` when `max_raises` is `Some(c)` and `info.num_bets > c` (`num_bets` already counts the opening bet, so `num_bets <= cap` allows the cap-th raise; cf. the library's own `Additive` cap test). A `None` default keeps `#[derive(Default)]` correct: `TreeConfig` is built with `..Default::default()` by the library's own tests and examples, and a plain `i32` field would default to 0, silently meaning "no raises". Because `add_line` builds inserted subtrees with the same `push_actions`, inserted subtrees obey the cap automatically below the inserted action; **the explicit inserted action itself is always kept**, even when it is the (cap+1)-th raise, i.e. the (cap+2)-th aggressive action counting the opening bet (this is the requirement I4 of `action_translation`; no `tree.cap_after_add_lines` flag is needed).
   - **Fallback: pruning** with `remove_action(Raise(exact_amount))` at every node with `num_bets > cap`. Order (normative if used; the same order as rule 7(d)): build -> every `add_lines` entry in increasing line length -> every `remove_lines` entry in increasing line length -> prune the **whole** tree including inserted subtrees, with a protect-set of every `add_lines` action and its prefixes -> `invalid_terminals()` -> min-bet normalisation (rule 14). The reason for pruning after `add_lines`: an inserted subtree is built without the cap (F12), and pruning before it could delete a prefix the human's real line needs. (`action_translation` D18: `add_line` precedes `remove_line` because the removal target may lie below a line that was only just inserted, and the library's `remove_line` needs its target to exist.) F16 makes pruning O(k^2) in the number of removed lines; the spike records `prune_ms` at 200bb `m1` and adopts pruning only if p95 `prune_ms <= 3000` (TBD-spike).
5. **`tree.add_lines` / `remove_lines`** (grammar and order per `action_translation` D18, adopted in cross-spec resolution v1.3): lists of token lines (no `deal:` tokens: chance actions are omitted, so these lines carry no suits). An `add_lines` entry is `[...prefix..., "bet:N"|"raise:N"|"allin:N"]`. A `remove_lines` entry is `[...prefix..., last]` with `last` in `fold | check | call | bet:N | raise:N | allin:N` (any action token, because the library's `remove_line` removes whatever action sits at the end of the line). Order: every `add_lines` entry in increasing line length, **then** every `remove_lines` entry in increasing line length (rule 7(d) gives the full sequence). An `add_lines` target that already exists is skipped and listed in `tree_notes.skipped_lines`. A `remove_lines` target that is **absent** returns `E_TREE_INVALID` with `detail.reason = "remove_line"` and the offending `line`; it is never skipped, because the library's `remove_line` needs the target to exist and a silent skip would hide a caller bug. A `bet:N`/`raise:N` with `N == max_amount` is rewritten to `allin:N` by the library (F16) and the response returns every applied line in `tree_notes.normalized_lines` so callers use the normalised token. After editing, `invalid_terminals()` must be empty or `E_TREE_INVALID`. Re-adding a removed line is allowed only for the exact removed line.
6. `control.target_exploitability_pot` x `starting_pot` = target chips (F5). `max_iterations` default 1000 (the examples' value; TBD-spike). `time_limit_ms` is **end-to-end wall time from request receipt** (build, alloc, locks, iterations, exploitability passes and finalize) and is enforced by the worker; `finalize_reserve_ms` (default 0, TBD-spike) is subtracted from the budget so that finalize finishes inside it. `max_memory_bytes` and `max_arena_bytes` are enforced by the worker as `min(hello, request)` (rule 7). `compression` = `allocate_memory(enable_compression)`; the client fills it from the tier (flop: `true`, section 5.4). `check_every` (default 10, the library's own cadence; TBD-spike) only controls how often exploitability is computed. Tier defaults: section 5.4.
7. **Execution order in the worker:** (a) parse and validate **without touching the held session**: JSON and field syntax, weights in [0,1], token syntax, range emptiness, lock syntax and lengths, hero collision (`E_BAD_REQUEST`, `E_RANGE_EMPTY`, `E_LOCK` with `bad_length`; the held session survives and the response has no `session_dropped`) -> (b) drop the previous session (peak RAM must not hold two games; every error from here on carries `session_dropped:true`) -> (c) apply range mode (rule 2) -> (d) build `ActionTree`, then in this order: every `add_lines` entry (increasing length), every `remove_lines` entry (increasing length; an absent target is `E_TREE_INVALID`, rule 5), the cap mechanism of rule 4 (fallback pruning only; the patch applies the cap inside `push_actions`), `invalid_terminals()`, and finally the **min-bet normalisation** of rule 14 -> (e) **node-count pre-check**: count nodes per street by traversal of the `ActionTree` (`available_actions`, `play`, `undo`; a node's street = the number of completed betting rounds on its path), with the library's own counting semantics (`count_num_action_nodes`, `action_tree.rs` L1043-1052: every node is counted, **including chance and terminal nodes**, and the result is `[n_flop, n_turn, n_river]` for a flop root, `[0, n_turn, n_river]` for a turn root and `[0, 0, n_river]` for a river root). The arena is bounded by `size_of::<PostFlopNode>() x B` with `B = n[0] + c1 x n[1] + c2 x n[2]` and `(c1, c2) = (49, 49 x 48 = 2,352)` for a flop root, `(1, 48)` for a turn root, `(0, 1)` for a river root (no isomorphism credit; exact counts need `with_config`; for a turn root `B = n_turn + 48 n_river`, for a river root `B = n_river`). Above `max_arena_bytes` return `E_TREE_TOO_LARGE` before any allocation (the spike calibrates the bound-to-actual ratio; TBD-spike) -> (f) `PostFlopGame::with_config` (this **does** allocate the node arena and tables, F6; its own `"Too many nodes"` is an `Err` from `init_root`, `base.rs` L530, reported as `E_TREE_TOO_LARGE`) -> (g) **memory pre-flight**: `memory_usage()` returns `(uncompressed, compressed)` including `misc_memory_usage` already allocated; pick per `compression`; above the effective `max_memory_bytes` return `E_MEMORY_BUDGET` with the estimate and `misc_bytes` in `detail`, dropping the game before replying (only the four storage vectors were still unallocated at this point). The library's `"Memory usage exceeds maximum size"` (a panic in `allocate_memory`, `base.rs` L333, triggered only above `isize::MAX` bytes) is unreachable behind this pre-flight; if it ever occurs it surfaces as `E_PANIC` -> (h) `allocate_memory` -> (i) `back_to_root` -> for each lock: `apply_history`, `lock_current_strategy` -> `back_to_root` -> (j) the solve loop:

   ```
   t = 0
   loop:
       if t % check_every == 0 or t == max_iterations:     # exploitability pass (trace point)
           expl = compute_exploitability(&game)
           if expl <= target: break
       if t >= max_iterations: stop = max_iterations; break
       if cancelled:           stop = cancelled;       break    # polled EVERY iteration
       if wall_ms() + finalize_reserve_ms >= time_limit_ms: stop = time_limit; break   # polled EVERY iteration
       solve_step(&game, t); t += 1
   expl = compute_exploitability(&game)      # final, before finalize
   if output.values: values = (compute_current_ev, compute_mes_ev)
   finalize(&mut game)
   if output.walk: run the walk (4.6)        # after finalize, before replying
   status = converged if expl <= target else stop
   ```
   `status` is derived from the **final** exploitability: a run that exits at `max_iterations`, `time_limit` or `cancelled` but meets the target is `converged`. `iterations` may be 0 (build and alloc consumed the budget); the result is still valid and carries its true exploitability. A `time_limit` or `max_iterations` result is `ok:true`; the caller decides (section 10). The worker records `max_step_ms` (longest `solve_step`), `max_expl_pass_ms`, `values_ms`, `finalize_ms` and `extract_ms` in the response. **Overshoot bound (T11):** `wall_ms <= max(time_limit_ms, build_ms + alloc_ms + lock_ms) + max_step_ms + 2 x max_expl_pass_ms + values_ms + finalize_ms + extract_ms + slack_ms` (`slack_ms` = serialisation and pipe time, 50 ms, TBD-spike): one step because the limit is polled before every step, two exploitability passes because one can run just before the stop and one runs after the loop, and the values passes, finalize and walk run after the stop. When build and alloc already exceed the limit no iteration runs and the first term is `build_ms + alloc_ms + lock_ms`.
8. **`locks[i]`** = `{"history": [tokens], "hands": {"AsKs": {"check":0.3,"bet:825":0.7}}, "rows": null, "default": null, "unlock": false}`. `hands` is per-hand token->frequency; `rows` is a whole-range form `{token: {"enc":"b64f32","shape":[num_hands],"data":"<b64>"}}` aligned to the **solve's** `hands[player]` (valid only when the new solve has the same root ranges as the source, e.g. re-root locks, section 4.7); `hands` entries override `rows` entries; `default` is `{token: freq}` applied to every hand not otherwise listed. Both forms are expanded to the `n_actions * n_hands` vector for `lock_current_strategy` (frequencies normalised per hand by the library; hands left unspecified stay unlocked, F8). **Locked requests are sent in the caller's suit frame (D13): histories, hand strings and `rows` are in the request's own suits and are never permuted**; the library applies `apply_swap` for isomorphic chance cards, so a lock after a deal also covers its isomorphic cards (verified by T3b on a turn). `locks_path` (optional) names a worker-readable JSONL file with one lock object per line (same shape, `rows` as `b64f32`); its entries are appended after `locks`. It exists because a lock set for a whole policy (the probe, 4.8) is too large for one 64 MiB request line. Errors are `E_LOCK` with `detail.reason`: `bad_node` (chance, terminal, or after solve), `unknown_hand` (hand not in the solve's `hands`: pruned or board-blocked), `zero_row` (a listed hand with all frequencies <= 0 and `unlock:false`, which the library would otherwise silently leave unlocked), `bad_token` (not an action at that node), `bad_length`. `unlock:true` marks an intentional all-zero row. Used by re-root locks (4.7), villain locks (4.7 item 6), Stage 4 archetypes, the exploitability probe (4.8) and "what if villain does X" checks.
9. `output.keep_session`: keep the solved game as the worker's single session (`session` id in the response); a later `solve` or `build` replaces it (rule 7b).
10. `output.values` (default true): also return the two EV pairs of 4.8 (`current_ev_chips`, `mes_ev_chips`; two extra tree passes).
11. `output.walk`: `null` or a `WalkSpec` object **identical to the `walk` op's fields except `session` and `id`** (section 4.6); the worker runs it after finalize and before replying, and returns its result in the response's `walk` field. The client's hang timeout then includes `walk_timeout_ms` (section 3 item 4).
12. **`build` op.** `{"id":"b-1","op":"build","spot":{...},"tree":{...},"control":{"compression":true,"max_memory_bytes":..,"max_arena_bytes":..}}` runs steps (a) to (g) of rule 7 (including the drop of the held session at (b), because peak RAM must not hold two games) and replies; it allocates no storage and holds no session. Response example (illustrative numbers from `RESULTS.md`, 200bb SRP `Ks7h2d`, menu `m1t`; the client calls it for the root actions before a flop solve is ready and, when more than one worker or one live session exists, for RAM admission):

   ```json
   {"type":"response","id":"b-1","ok":true,"op":"build",
    "initial_state":"Flop","root_player":"oop","root_actions":["check","bet:165","bet:375"],
    "num_hands":{"oop":522,"ip":773},
    "tree_notes":{"normalized_lines":[],"skipped_lines":[],"n_nodes_by_street":[1204,38112,41200],"arena_bound_bytes":15123456789,"prune_ms":0},
    "memory":{"est_bytes_f32":45655502356,"est_bytes_i16":23117661471,"compression":true,"misc_bytes":2147483648},
    "build_ms":211}
   ```
   (`n_nodes_by_street` and `arena_bound_bytes` illustrative; 42.52 GiB = 45,655,502,356 B and 21.53 GiB = 23,117,661,471 B. The worker does not hash trees: `OracleClient.build` adds `tree_hash` and `tree_key` (section 4.10) to the result it returns, which is what `solverbot_mvp` request R1 asks for.) In the pinned library `available_actions()` works once the tree is built but `play()` panics before `allocate_memory`, so only the root actions are knowable before the solve.
13. **`control.frame_override` (client-level; requested by `spot_schema_v1` 5.7/X6 for T6, T15 and the `noise_floor` set).** `SolveControl.frame_override` is a 4-tuple `(s_c, s_d, s_h, s_s)`, a suit permutation of `(c,d,h,s)` given as the image of each suit index; `(0,0,0,0)` means none (so the 4 serialised bytes are zero for "none"); any other value must be a bijection onto {0,1,2,3} (the identity `(0,1,2,3)` is a legal override that changes nothing but still bypasses the cache). It is applied by the client **after** its own canonicalisation (8.3 item 4): the board, both prepared vectors, the hero hand, `walk.root_history` and `walk.deals` are re-suited by the override on top of `sigma*` before sending, so the worker solves a legal but non-canonical frame and never sees the field. Effects: (a) it **bypasses cache reads and writes** (the solve is a fresh solve that is returned to the caller, never stored as the canonical entry; a `use_cache=True` request with a non-zero override raises `OracleConfigError` rather than silently ignoring it); (b) it is part of the cache serialisation of 8.3 item 2 as a 4-byte field after `quant_bits` (all zero when absent; this keeps every existing key valid because the byte string is only ever compared within one protocol major) and of `request.canon.json`; (c) it is recorded in `SolveSummary.frame_override` and in `spot_schema_v1` `meta.frame_override`; (d) every public method maps the response back to the caller's suits through the composed permutation, so results are directly comparable with a non-overridden solve (T6b, T15 byte-identical walks of one session, the `noise_floor` pairs). Tests: T31.
14. **`spot.min_bet` and the min-bet normalisation (engine-minimum bet).** `spot.min_bet` is the engine minimum opening bet in chips, default **100** (the game big blind; `hand_history_schema` `game_configs.big_blind`); the client fills it from the game configuration and it is part of the HUO1 cache serialisation (8.3 item 2) as a `u32le` after `starting_pot`/`effective_stack`. This is a game constant, not a menu field, so `bet_menu_hash` is unchanged. After step (d)'s `invalid_terminals()` the worker visits every **first-bet node** (a node of a street where no bet or raise has yet been made) and: removes each non-all-in `Bet(x)` with `x < min_bet` from the node; if at least one was removed, `min_bet < max_amount` (the effective stack) and `Bet(min_bet)` is absent, adds `Bet(min_bet)` (built with the tree's own `push_actions` rules below it). An `AllIn` is never touched or moved, and the added bet is not re-run through `force_allin_threshold`. The count of nodes changed is reported as `tree_notes.min_bet_applied`. Example: limped pot, flop pot 200, `33%` gives 66, below 100: the 33% bet becomes `bet:100`, and a node whose 33% size already merged into another size simply loses it. `action_translation` 5.1-5.3 and its vectors MV-2, MV-9 and MV-10 depend on this rule; they are added to the oracle tests as T30.

### 4.4 `solve` response

```json
{
  "type": "response", "id": "r-000123", "op": "solve", "ok": true,
  "status": "converged",
  "session": "s-17",
  "solve": {
    "iterations": 190, "exploitability_chips": 11.9, "exploitability_pot": 0.0095,
    "target_chips": 12.5, "locked": false,
    "trace": [[0, 0, 21, 305.0, 1], [10, 24, 46, 61.0, 1], [190, 456, 496, 11.9, 1]],
    "build_ms": 12, "alloc_ms": 8, "lock_ms": 0, "solve_ms": 456, "values_ms": 2, "finalize_ms": 3, "extract_ms": 0,
    "max_step_ms": 4, "max_expl_pass_ms": 1, "wall_ms": 503,
    "values": {"current_ev_chips": [-1.8, 1.8], "mes_ev_chips": [10.1, 13.7]},
    "memory": {"est_bytes_f32": 52428800, "est_bytes_i16": 29360128, "compression": false, "misc_bytes": 4194304},
    "threads": 16
  },
  "spot_effective": {"board": "Ks9h4cTs", "range_mode": "hero", "effective_floor": 0.001, "floored_combos": {"oop": 0, "ip": 1}, "client_meta": null},
  "tree_notes": {"normalized_lines": [], "skipped_lines": [], "n_nodes_by_street": [0, 38, 36], "prune_ms": 0},
  "game": {
    "initial_state": "Turn", "root_player": "oop", "root_actions": ["check", "bet:825", "allin:19375"],
    "num_hands": {"oop": 214, "ip": 268},
    "hands": {"oop": ["2d2c", "2h2c", "[...]"], "ip": ["[...]"]},
    "combo_index": {"oop": [0, 1, "[...]"], "ip": ["[...]"]}
  },
  "walk": null
}
```

Notes (the committed fixture has the full `hands` and `combo_index` arrays; `[...]` and every number except the arithmetic below are illustrative): `trace` rows are `[iteration, solve_ms, wall_ms, exploitability_chips, expl_pass_ms]` at every check; `solve_ms` excludes exploitability passes and `wall_ms` includes them, so solve-only and wall time-to-target can both be derived from one run (section 9). Arithmetic of the example, at about 2.4 ms per iteration and 1 ms per exploitability pass: the row at iteration 10 has `solve_ms = 24` and two passes done (iterations 0 and 10), so `wall_ms = 12 + 8 + 0 + 24 + 2 = 46`; the row at iteration 190 has `solve_ms = 456` and 20 passes done (iterations 0, 10, ..., 190), so `wall_ms = 20 + 456 + 20 = 496`, and that final value 11.9 chips is below the 12.5-chip target (`0.01 x 1,250`; 11.9 / 1,250 = 0.0095), so the loop stops there; the check at iteration 180 (elided from the trace) must still be above 12.5. After the loop: final exploitability pass 1 ms, `values` passes 2 ms, `finalize_ms` 3, response serialisation 1 ms, so `wall_ms = 496 + 1 + 2 + 3 + 1 = 503`. `values`: the average of `mes_ev_chips` equals the exploitability, `(10.1 + 13.7) / 2 = 11.9` (unraked, 4.8). `hands` are sorted by `(low_id, high_id)` and printed higher-id first (F1, 2.1); `AcTc` would have `combo_index` 1151 (2.2). `spot_effective.board` is the board the worker solved (the canonical-frame board for an unlocked client request, D13). `locked` = true when any lock was applied (F9). Peak working set and pagefile are measured by the client, not reported by the worker. `n_nodes_by_street` is `[n_flop, n_turn, n_river]` of rule 7e **in the library's counting semantics relative to the root street** (every node counts, including chance and terminal nodes, not only action nodes): a turn-rooted tree reports `[0, n_turn, n_river]`, as here. The overshoot bound of rule 7 can be checked from the response alone with `max_step_ms`, `max_expl_pass_ms`, `values_ms`, `finalize_ms`, `extract_ms`.

Error example (all numbers illustrative; the memory-budget guard at 200bb, `Ks7h2d`, `compression:false`, 42.52 GiB):

```json
{"type":"response","id":"r-000124","op":"solve","ok":false,"session_dropped":true,
 "error":{"code":"E_MEMORY_BUDGET","message":"memory estimate exceeds max_memory_bytes",
          "detail":{"estimate_bytes":45655502356,"misc_bytes":2147483648,"max_memory_bytes":32212254720,"compression":false}}}
```

### 4.5 `query`

Request: `{"id":"q-1","op":"query","session":"s-17","history":["check"],"hero":{"seat":"ip","hand":"AhQd"},"fields":["actions","strategy","action_ev","combos","reach"],"output":{"array_encoding":"json"}}`. Default `fields` = `["actions","strategy","action_ev","combos","reach"]`; `action_ev_net`, `ev`, `equity` and `hero` are opt-in. `action_ev_net` is `action_ev - ev_baseline[actor]` computed in the worker (`[n_actions][n_hands]`, chips, action-major), the wire form of `NodeStrategy.action_ev_net` that `action_translation` 4.5 asks for in its `node_query` call; `action_ev` itself stays the gross value. `hero` in `fields` is the same as supplying the `hero` key, which is then required (`E_BAD_REQUEST` otherwise). The worker calls `apply_history` (token mapping per 2.3), then `cache_normalized_weights`, and replies `{"type":"response","id":"q-1","ok":true,"op":"query","node":{...}}` with one **node record**.

**Batched form (request R2 of `solverbot_mvp`).** Instead of `history`, send `histories: [[...],[...], ...]` (1 to 64 lines). The response is `{"type":"response","id":"q-2","ok":true,"op":"query","nodes":[<node record or error object>, ...]}`, one entry per history in the same order, where a failing history is `{"ok":false,"error":{"code":"E_HISTORY","message":"...","detail":{...}}}` and does not fail the others. The call is one round trip for the up to four child nodes of a villain-response profile or one BFS level of the probe (4.8). The request is `E_BAD_REQUEST` if both `history` and `histories` are present.

Node record:

```json
{
  "history": ["check"], "street": "turn", "board": "Ks9h4cTs",
  "kind": "decision", "player": "ip",
  "pot": 1250, "stacks": {"oop": 19375, "ip": 19375},
  "ev_baseline": {"oop": 625, "ip": 625},
  "actions": [
    {"token": "check", "kind": "check"},
    {"token": "bet:825", "kind": "bet", "amount": 825},
    {"token": "allin:19375", "kind": "allin", "amount": 19375}
  ],
  "reach":   {"oop": ["[...]"], "ip": ["[...]"]},
  "combos":  {"oop": ["[...]"], "ip": ["[...]"]},
  "strategy": ["[...]"],
  "action_ev": ["[...]"],
  "ev":      {"oop": ["[...]"], "ip": ["[...]"]},
  "equity":  {"oop": ["[...]"], "ip": ["[...]"]},
  "hero": {"seat": "ip", "hand": "AhQd", "index": 211, "combo_index": 1279, "combos": 1.0,
           "freq": [0.45, 0.55, 0.0],
           "ev_gross": [665.0, 665.6, 540.0], "ev_net": [40.0, 40.6, -85.0], "equity": 0.38}
}
```

(The arrays are `[n_hands]` lists, `strategy` and `action_ev` are `[n_actions][n_hands]`; the committed fixture carries them in full.) Formulas: `pot = starting_pot + total_bet_amount[0] + total_bet_amount[1]`; `stacks[p] = effective_stack - total_bet_amount[p]`; `ev_baseline[p] = starting_pot/2 + total_bet_amount[p]` (F17; 625 = 1,250/2 here). `hero.index` is the position in `game.hands[seat]`; `hero.combo_index` is the 1,326 position (`AhQd`: `lo = 41` (Qd), `hi = 50` (Ah), `41 * 60 // 2 + 49 = 1279`). `hero.ev_net[i] = ev_gross[i] - ev_baseline[actor]` (665.0 - 625 = 40.0, 665.6 - 625 = 40.6, 540.0 - 625 = -85.0); units are chips (the Python layer divides by `BB`). In the example the check and bet are EV-tied within noise, the all-in has frequency 0.

Library calls behind each field: `actions` <- `available_actions` / `possible_cards`; `reach` <- `weights(p)`; `combos` <- `normalized_weights(p)`; `strategy` <- `strategy()` (acting player, action-major, shape `[n_actions, num_hands[actor]]`); `action_ev` <- `expected_values_detail(actor)` (gross, action-major); `action_ev_net` <- `action_ev` minus the scalar `ev_baseline[actor]` (worker arithmetic, F17); `ev` <- `expected_values(p)` for both players; `equity` <- `equity(p)`; `kind` <- `is_terminal_node` / `is_chance_node` / else `decision`. At a chance node the record carries `deal_options` (the `possible_cards()` bitmask as card strings) instead of `strategy`. All per-hand arrays are aligned to `game.hands` and have length `num_hands[player]`. `hero` is a convenience projection (index found by hand string); it carries `freq`/`ev_*` only when the hero is the actor. All suits in a node record are the **request frame's** suits (the canonical frame for unlocked requests, D13); `SolveHandle.node` translates them to the caller's suits.

**Validity and hero rules (contract).**

1. Hand `i` of player `p` is **valid** at a node iff `combos[p][i] > 0`. `combos` and `reach` are `f32` on every encoding, so validity never depends on a binary16 underflow. Strategy and action EV for invalid hands are undefined and must be ignored.
2. The library forces EV to 0 for any hand with zero normalised weight (F3). The worker therefore never returns a `hero` projection computed from a zero-weight hand: if the hero hand is absent from `game.hands[seat]` or has `combos == 0` at the node it raises `E_HERO_NOT_IN_RANGE` with `detail.reason` in `{"not_in_hands", "zero_reach_at_node", "board_blocked"}`. Callers handle it with `range_mode:"hero"` (the hand is in `hands`) and the hero-path locks of 4.7 (the hand keeps positive reach after its own earlier actions on the street).
3. If the *opponent's* total `combos` at the queried node is 0 (the real line reaches a node the opponent's equilibrium never visits), the worker raises `E_NODE_UNREACHABLE`. On the live path the caller does **not** map to a nearest node: `ensure_session` / `decide` pin the human's range to the real token with a villain lock and re-solve (4.7 item 6, D5). Nearest-node mapping is only used for cached lookups (ladder step 5).
4. Zero-reach hands in a bulk node record (`reach == 0`, `combos == 0`) carry EV 0 by construction and are never labelled.

### 4.6 `carry`, `walk`, `cancel`

**`carry`.** Request `{"id":"c-3","op":"carry","session":"s-17","history":["check","bet:375","call","deal:Ts"]}`; the history ends at a chance node, a decision node or just after a deal (a street boundary). Response:

```json
{"type":"response","id":"c-3","ok":true,"op":"carry",
 "board_after":"Ks9h4cTs","pot_after":1250,"stacks_after":{"oop":19375,"ip":19375},
 "mass":{"oop":312.4,"ip":408.7},
 "reach":{"oop":{"enc":"b64f32","shape":[1326],"data":"<b64>"},"ip":{"enc":"b64f32","shape":[1326],"data":"<b64>"}}}
```

`reach` is `weights(p)` (F14) scattered into **1,326 vectors** via `combo_index` (zeros elsewhere), elementwise equal to the `query` `reach` at the same history (no scaling); `board_after` is `null` unless a `deal:` token is last; `mass[p]` = sum of `reach[p]`. This is the street-to-street handoff: it feeds the next `solve` request as `ranges.*.w1326` with `starting_pot = pot_after` and `effective_stack = min(stacks_after)`. `drop`, `shutdown`, `hello` and `cancel` examples are in 4.1 and 4.2.

**`walk`** traverses **decision nodes** and writes one JSON line per node (and optionally per street-ending line) to `out_path` (`.jsonl`, binary arrays per 4.1 item 4); it can also run inside `solve` (`output.walk`, 4.3 rule 11). Request and response:

```json
{"id":"w-1","op":"walk","session":"s-17",
 "root_history":[],"streets":["flop","turn","river"],"max_nodes":1000,
 "street_quota":{"flop":0.4,"turn":0.35,"river":0.25},
 "sample":{"turn_cards":8,"river_cards_per_turn":4,"seed":0},
 "deals":null,"min_reach_mass":0.001,
 "fields":["actions","strategy","action_ev_net","combos","reach"],
 "equity_at":"street_roots","carry_records":false,
 "encoding":{"strategy":"u16","action_ev_net":"i16","combos":"f32","reach":"f32","equity":"u16"},
 "out_path":"runs/oracle/tmp/w-1.jsonl"}
```

```json
{"type":"response","id":"w-1","ok":true,"op":"walk","n_nodes":1000,"n_carry":0,"bytes":32041872,
 "path":"runs/oracle/tmp/w-1.jsonl","truncated":true,"truncated_reason":"max_nodes",
 "per_street":{"flop":412,"turn":351,"river":237},"walk_ms":9120}
```

`n_nodes` counts decision-node lines; `n_carry` counts street-ending `carry` lines (never charged to `max_nodes`); `truncated` is `truncated_reason != null`; `truncated_reason` is `null` (tree exhausted), `"max_nodes"`, `"quota"`, `"min_reach_mass"` (the last binding limit) or `"timeout"` (`walk_timeout_ms`, only with `max_nodes: null`). All numeric defaults of `WalkSpec` are TBD-spike. Default `fields` (the label set of `spot_schema_v1` 9.1) are `["actions","strategy","action_ev_net","combos","reach"]`; `fields` also accepts `ev`; `equity_at` is `"none"`, `"street_roots"` (default: F15, equity costs O(#boards x #hands) at a flop root) or `"all"` (every walked node, which `spot_schema_v1` 9.1 asks for; costs more). `hero` is not a walk field. `encoding` overrides the per-field defaults: `strategy` and `equity` in `{"u16","f32"}`, `action_ev_net` in `{"i16","f32"}`, `reach` and `combos` always `f32`. One flop solve with `max_nodes = 1000` is the "1,000+ labelled decisions per solve" of the plan.

File lines (`type` discriminates; arrays are aligned to `game.hands`; example arrays are `[...]`):

```json
{"type":"header","protocol":1,"session":"s-17","walk_spec":{"max_nodes":1000,"seed":0},
 "hands":{"oop":["2d2c","[...]"],"ip":["[...]"]},"combo_index":{"oop":[0,"[...]"],"ip":["[...]"]},
 "encoding":{"strategy":"u16","action_ev_net":"i16","combos":"f32","reach":"f32","equity":"u16"}}
{"type":"node","walk_index":17,"history":["check","bet:825"],"street":"turn","board":"Ks9h4cTs","player":"oop",
 "pot":2075,"stacks":{"oop":19375,"ip":18550},"ev_baseline":{"oop":625,"ip":1450},
 "actions":[{"token":"fold","kind":"fold"},{"token":"call","kind":"call"},{"token":"raise:2063","kind":"raise","amount":2063},{"token":"allin:19375","kind":"allin","amount":19375}],
 "p_node":0.0412,"deal_weight":null,"path_deal_weight":1.0,
 "strategy":{"enc":"b64u16","shape":[4,214],"data":"<b64>"},
 "action_ev_net":{"enc":"b64i16","shape":[4,214],"data":"<b64>"},
 "combos":{"oop":{"enc":"b64f32","shape":[214],"data":"<b64>"},"ip":{"enc":"b64f32","shape":[268],"data":"<b64>"}},
 "reach":{"oop":{"enc":"b64f32","shape":[214],"data":"<b64>"},"ip":{"enc":"b64f32","shape":[268],"data":"<b64>"}},
 "equity":null}
{"type":"carry","history":["check","bet:375","call"],"board_after":null,"pot_after":1250,
 "stacks_after":{"oop":19375,"ip":19375},"mass":{"oop":312.4,"ip":408.7},
 "reach":{"oop":{"enc":"b64f32","shape":[1326],"data":"<b64>"},"ip":{"enc":"b64f32","shape":[1326],"data":"<b64>"}}}
```

(The `node` line is the OOP node after `check`, `bet:825` on the turn-start spot of 4.3: `pot = 1,250 + 0 + 825 = 2,075`, `stacks.ip = 19,375 - 825 = 18,550`, `ev_baseline.ip = 1,250/2 + 825 = 1,450` and `ev_baseline.oop = 625` (the unpaid call is excluded, 2.4); `raise:2063` is `825 x 2.5 = 2062.5` rounded half away from zero. `deal_weight` is the weight of the sampled chance card that entered the node's street and is `null` on the walk root's own street; `path_deal_weight` is the product along the path, so it is 1.0 on the root street. With a `deals` allowlist both are `null`.) Carry lines are emitted when `carry_records:true` (request R3 of `solverbot_mvp`) for every line that ends a street (a call, or the check that closes check-check) and before the `deal:` token, so `board_after` is `null`; they let the flop cache accelerator serve the street handoff without a live session.

**`max_nodes: null` (unbounded walk; requested by `spot_schema_v1` 9.1/9.2/T7 for `test_blueprint`).** `null` means: street quotas are disabled (rule 2 does not apply), no `max_nodes` truncation happens, and the walk covers every decision node of the selected runouts (all runouts of a `deals` allowlist, or the `sample` cards when `deals` is null) that passes `min_reach_mass`; `truncated_reason` is then `null` unless `min_reach_mass` pruned something (`"min_reach_mass"`) or `walk_timeout_ms` fired (`"timeout"`, a new value). The data layer owns the sampling through `deals`; a `null` walk of a flop root is expected to be large (no cap of 1,000), so it is intended for `deals`-restricted dataset builds (T15 includes one).

**`WalkSpec`** fields, as in the JSON above: `root_history`, `streets`, `max_nodes` (integer or `null`), `street_quota`, `sample` (`turn_cards`, `river_cards_per_turn`, `seed`), `deals`, `min_reach_mass`, `fields`, `equity_at`, `carry_records`, `encoding`, `out_path`. `deals` (optional runout allowlist, requested by `spot_schema_v1` 9.4): a list of runouts, each a list of card strings of the length still to be dealt at the walk root (flop root: `["7d","2c"]` = turn then river; turn root: `["2c"]`); at a chance node the walk takes exactly the allowlisted cards that are legal there (the turn cards are the distinct first elements, the river cards after turn `t` are the second elements of the runouts starting with `t`) and does **no** sampling of its own, so the data layer owns the sampling weights (`deal_weight` and `path_deal_weight` are `null`). With `deals:null` the oracle samples (below). Suits in `root_history` and `deals` are the request frame's (D13).

Walk algorithm (deterministic given `seed`):

1. **Priority.** One metric orders everything: `prio(node) = p_node x path_deal_weight` (with a `deals` allowlist `path_deal_weight` is taken as 1, so `prio = p_node`). The walk is best-first (a max-heap; ties broken by the lexicographically smaller `history`), which replaces depth-first order that drops later branches (check lines, deep nodes) systematically.
2. **Quotas and flow.** `quota[s] = floor(street_quota[s] x max_nodes)`. A street is *exhausted* when its frontier is empty or all its remaining nodes fall under rule 3; the unused part of an exhausted street's quota is split among the non-exhausted streets in proportion to their remaining quotas (integer rounding goes to the earlier street), recomputed whenever a street becomes exhausted. `max_nodes` is the hard total.
3. **`min_reach_mass`.** A node and its subtree are skipped when `p_node < min_reach_mass`. The deal weights are deliberately **not** part of this test (a river node has `path_deal_weight` of about `1/47 x 1/46 = 4.6e-4`, which would put every river node below 0.001).
4. **Chance sampling** (only when `deals` is `null`). At a chance node take `k` deals from `possible_cards()`. Strata (first match wins): `paired` (rank equals a board rank), `flush_complete` (the board gets 3+ cards of the suit; also 4+ on the river), `straight_complete` (three or more board ranks fit in a 5-rank window after the card), `overcard` (rank above every board card), `blank` (everything else). Allocation is proportional to stratum size with at least one card per non-empty stratum and total <= `k`; cards are drawn uniformly without replacement inside a stratum with `rand_chacha::ChaCha8Rng` seeded from `seed` XOR `blake2b-64(history)` so a node's sample does not depend on traversal order.
5. **Sampling weights, recorded in every record** (so the blueprint distribution can be re-weighted downstream): `p_node = prod_{p in {oop, ip}} sum_i reach_p[i] / sum_i root_reach_p[i]` (hand-marginal, blocker-ignoring approximation of the node's probability under the strategy profile); `deal_weight` for a sampled card in stratum `s` = `(1/|C|) x (|s| / k_s)` with `C = possible_cards()` (so the weights of one chance node sum to about 1); `path_deal_weight` = product of the `deal_weight`s along the path.
6. Each record also carries `history`, `street`, `board`, `player`, `pot`, `stacks`, `ev_baseline`, `actions`, `walk_index`.

The first line of the client-side dump (section 8.4) is a header holding `hands`, `combo_index`, `sigma*` and the summary, so a dump can be decoded without re-solving.

**`cancel`**: 4.1 item 8.

### 4.7 Off-menu insertion, re-root locks and villain locks

Inserting a real off-menu size (shared decision 2) has two supported implementations, which are required to agree (T27, `action_translation` AT-12):

- **P-mode (primary; the SolverBot calls this; `action_translation` D3/R3).** The caller tracks range factors itself (`reach_now = reach_root x recorded factors`), prunes the played path with `tree.remove_lines`, inserts the raw size with `tree.add_lines`, passes the narrowed ranges as `ranges.*.w1326`, and calls plain `solve` (the logical call `solve_street` of `action_translation` section 5 is exactly this, section 4.11). The oracle needs no special logic: the pruned tree is a fraction of the street tree, so it is also the cheapest insertion.
- **L-mode (reference implementation, and the path for callers without a range-factor tracker such as the Tier B check on a human off-tree action).** `OracleClient.ensure_session` (alias used by `decide`) solves the street root with `add_lines`, then locks the bot's own earlier decisions and the hero path:

1. `street_root` = the start of the current street: `starting_pot`, `effective_stack` and ranges from the previous street's `carry` (or the preflop flop root).
2. Let `h` be the real token line on this street. If every token of `h` exists in the held session (a `query` succeeds), reuse it.
3. Otherwise `add_lines` = every prefix of `h` ending in a bet/raise/all-in whose token is missing (probed with `query`, which returns the legal tokens in `E_HISTORY.detail.legal`), sorted by length; the response's `tree_notes.normalized_lines` gives the normalised tokens.
4. **Re-root locks (consistency of the bot's own earlier decisions).** Re-solving from the street root recomputes the bot's earlier decisions, which could now disagree with the action actually played. For every node on `h` where the **bot** acted, the client adds a lock in `rows` form holding the previous session's strategy at that node for all hands. The client builds each `rows` array by matching hand strings between the previous session's `hands` and the new solve's `hands` (both translated to the caller's frame; locked requests are sent in the caller's frame, D13); a hand present only in the new solve (a floored hero combo) gets zeros, i.e. stays unlocked, and is covered by item 5. The bot's range at the real node then equals what it really played. Metric logged: `reroot_l1` = L1 distance between the new unlocked strategy and the locked one at those nodes (diagnostic; large values mean the equilibrium changed materially).
5. **Hero-path locks (hero outside the equilibrium path).** For every node on `h` where the **hero** (bot or LLM) acted, and for which there is no previous-session row (cache hit, Tier A/B action, DAgger, scripted bot) or the previous row gives the played token frequency 0, add a `hands` lock for the hero hand only: one-hot on the played token. Other hands stay unlocked. This keeps the hero's reach at the later node positive (otherwise F3 forces EV 0) and costs one locked combo.
6. **Villain lock when the real action is outside the equilibrium (`E_NODE_UNREACHABLE`).** Solve at the requested tier and `query` the node after the real action. If it raises `E_NODE_UNREACHABLE` (the human's range gives the real token frequency 0 at its node: a tiny bet, a large overbet), do **not** map to a nearest menu node. Add a **villain lock** at the node `h[:i]` where the human acted: `{"history": h[:i], "default": {"<real_token>": 1.0}}` (`default` pins the real token to frequency 1 for every human combo in the solve; every combo that could reach the node takes the real action, i.e. the human's range is assumed unchanged by the action; the library normalises positive entries per hand, F8), keep the locks of items 4-5, re-solve (`decide` hands this re-solve the remaining budget) and read the node after the real action, which now has positive reach. Record `range_assumption = "unchanged"` and `approx_range = true` on the summary and the result (a `degraded` result, D12: it is played, never labelled). The `E_NODE_UNREACHABLE` raised by the worker is never surfaced to the Tier B/C caller. **One rule for both paths (cross-spec resolution v1.3).** P-mode (`action_translation` 7.2 item 5, `solverbot_mvp` 6.3 step 4) uses the same assumption: for an in-tree action with zero total mass, or an `E_NODE_UNREACHABLE` after a narrowed insertion, the human factor is 1.0 on valid combos (range unchanged), the result flags `range_collapsed` and `approx_range`, and it is `degraded` (played, never labelled). The `eps_floor = 0.02` narrowing (`sigma(a|h) + eps_floor`) survives only as a spike A/B arm to be measured, not as a default (section 12 question 3b is closed accordingly).
7. On the flop at 200bb a live insertion re-solve is off (D14): under a cache hit the off-tree flop action is handled by the caller per `action_translation` 6.2 (a fresh P-mode solve when `flop_xlate_mode[engine] = insert`, S-FLOP-INS; otherwise mapped), reading the stored nodes through `OracleClient.cache_node` (5.3); the cache lookup with pseudo-harmonic nearest-node mapping and a logged mapping error (ladder step 5, `approx`) is the `map_only` path. A node-rooted unsafe re-solve is not offered in v1 (open question 3).

Locked re-solves report `locked:true`; their exploitability is measured in the restricted game (F9). They are never cached (8.1).

### 4.8 Value summary and exploitability probe

`solve.values` (when `output.values`): `current_ev_chips = compute_current_ev` and `mes_ev_chips = compute_mes_ev`, each `[oop, ip]`, both with `starting_pot/2` already subtracted (`utility.rs`), taken after the last iteration and before `finalize`. Unraked, `exploitability = (mes[0] + mes[1]) / 2`.

**Probe (`eval_variance.md` section 8, shared decision 7).** There is no separate wire op (the `river_probe` command that `eval_variance` asks for is `OracleClient.probe`, a solve with locks plus `values`; the request shape of `eval_variance` 8.1 maps to a `solve` with `control.max_iterations = 0`, `locks_path` and `output.values:true`, section 4.11). The probe is restricted to **river spots and turn-rooted subgames** with a node cap `probe_max_nodes = 300` (TBD-spike): a flop probe would have thousands of seat-`S` nodes and an LLM call per hand per node is unbounded. `probe` on a flop root raises `OracleSpotError`; a subgame over the cap raises `ProbeTooLarge` (an `OracleResourceError`).

1. Reference: a normal solve of the subgame at the `ref` tier with `values`; `eq_ev = current_ev_chips`. The reference is a separate solve from the probe solve; `probe` runs it first (or reuses a cached `ref` entry of the same spot).
2. Policy lock: for seat S (the policy under test) the client enumerates S's decision nodes by BFS with batched `query` (`histories`, 64 per call, `fields = ["actions","combos"]`) and calls `policy_fn(node: NodeStrategy, hands_idx: np.ndarray) -> np.ndarray` **once per node**, where `hands_idx` indexes `game.hands[S]` and covers **all hands with `combos[S] > 0`** at that node, and the return value has shape `[n_actions, len(hands_idx)]` in the node's native action order with every column summing to 1 (a column of zeros is `E_LOCK` `zero_row`). The client writes one lock record per node into a lock file and sends `locks_path` instead of an inline `locks` list: at a river node (at most 1,081 combos) one record is `4 x 1,081 x 4 B = 17 KB` raw (23 KB base64), so a 300-node policy is about 7 MB, but it never travels through the 64 MiB request line.
3. Probe solve, `method`: `"mes"`: `control.max_iterations = 0`. `compute_mes_ev` applies the lock at the locked seat's nodes in the best-response pass (`utility.rs` L666-676 for the locked seat's own best response, L694-696 for the opponent pass), so `mes_ev_chips[other(S)]` is the exact best-response value against the locked policy with no iterations; (TBD-spike: T21 confirms on an analytic case). `"converge"`: `max_iterations > 0`; the unlocked seat's strategy converges to a best response (F9) and `query` on its nodes yields the per-node best-response actions (the `river_probe` output of `eval_variance.md`).
4. Gain of the policy: `E = (mes_ev_chips[other(S)] - eq_ev[other(S)]) / 100` bb, as in `eval_variance.md` 8.2 step 4. `OracleClient.probe(...)` returns `{mes_ev_chips, current_ev_chips, eq_ev_chips, gain_bb, br_actions | None}`.

### 4.9 Mapping of protocol concepts to library calls

| Protocol | Library call (file) |
|---|---|
| `spot.ranges` | `Range::from_raw_data`, `str::parse::<Range>()` (`range.rs`) |
| `spot.board` | `flop_from_str`, `card_from_str`, `NOT_DEALT` (`range.rs`, `card.rs`) |
| `tree` | `BetSizeOptions::try_from`, `DonkSizeOptions::try_from`, `TreeConfig`, `ActionTree::new`, `add_line`, `remove_line`, `remove_action`, `invalid_terminals`, `available_actions`, `play`, `undo` (`bet_size.rs`, `action_tree.rs`) |
| session creation | `PostFlopGame::with_config(CardConfig, ActionTree)` (`base.rs`) |
| pre-flight | `PostFlopGame::memory_usage()` (`base.rs`) |
| `build` op | steps (a) to (g) of 4.3 rule 7: `ActionTree` traversal for the node counts, `with_config`, `memory_usage()`, `private_cards` for `num_hands`, `available_actions` at the root; no `allocate_memory` |
| allocation | `allocate_memory(compression)` (`base.rs`) |
| solve loop | `solve_step`, `compute_exploitability`, `finalize` (`solver.rs`, `utility.rs`) |
| values / probe | `compute_current_ev`, `compute_mes_ev` (`utility.rs`) |
| locks | `apply_history`, `lock_current_strategy`, `back_to_root` (`interpreter.rs`) |
| navigation | `apply_history`, `play`, `possible_cards`, `available_actions`, `current_player`, `is_terminal_node`, `is_chance_node` |
| node data | `cache_normalized_weights`, `weights`, `normalized_weights`, `equity`, `expected_values`, `expected_values_detail`, `strategy`, `total_bet_amount`, `private_cards`, `holes_to_strings` |

### 4.10 Menu presets and hashing

**`oracle/menus.json`** is the single source of truth for menus (`spot_schema_v1` 4.5 is the reader of record). Its shape is `{"schema":1,"menus":{"<id>":<entry>,...},"notes":{"<id>":"<description>"}}` (JSON Schema in `oracle/protocol.schema.json`, `$defs/menus`; the descriptions live outside the entries so that they do not enter the hash). An **entry** is exactly the object that `bet_menu_hash` covers:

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

The `tree` object is the `tree` object of a `solve` request (4.3) except that the three thresholds are stored as **integer permille** (`*_pm`, the client divides by 1000 when it builds the wire request and multiplies by 1000, rejecting non-multiples of 0.001, when it hashes) so that the hashed JSON contains no floats.

**Hashing (one function, shared with `spot_schema_v1` 4.5).** `CJ(x) = json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True)` on a float-free object; `H(x) = blake2b(CJ(x).encode(), digest_size=16).hexdigest()`.

| Quantity | Definition | Value for `m1` (computed, reproduced by T29) |
|---|---|---|
| `bet_menu_hash` | `H(entry)[:12]` (a preflop size change changes it) | `6318193ecfbd` (`H(entry) = 6318193ecfbd55c837bf544fe75aa766`) |
| `tree_hash` (provenance, recorded as `oracle_tree_hash` by `spot_schema_v1`) | `H(entry.tree)`, the tree of a request in entry form (with `menu_id` and sorted `add_lines`/`remove_lines`) | `a1d29410a96233972a76453499ad3a3b` |
| `tree_key` (the tree field of the cache key, 8.1) | `H(entry.tree without "menu_id")`, so a relabelled identical tree shares cache entries | `a248a6097f4ff3702cb90c2949653407` |

For a request, `add_lines` and `remove_lines` are sorted lexicographically as token lists before hashing; `max_raises_per_street` and the thresholds are included. The client validates `request.tree` against `menus[menu_id].tree` (ignoring `add_lines`/`remove_lines`) unless `menu_id == "custom"`.

| `menu_id` | Definition (differences from the `m1` entry above) |
|---|---|
| `m1` | The entry above: flop {33%, 75%}, turn {66%}, river {50%, 100%}, raise 2.5x, all-in (`a`) in every `bet` and `raise` list so `add_allin_threshold` is 0.0 (no duplicate implicit all-ins); `merging_threshold 0.1` (`merge_bet_actions` walks sizes from largest to smallest and keeps a size only if `ratio < (kept_ratio - 0.1) / 1.1`, with `ratio = (amount - prev_amount) / pot`: 33% is kept next to 75% because 0.33 < (0.75 - 0.1) / 1.1 = 0.591, and 50% next to 100% because 0.5 < (1.0 - 0.1) / 1.1 = 0.818, so neither pair merges); `force_allin_threshold 0.15` (library-recommended 0.1-0.2); `max_raises_per_street 2` (TBD-spike). **Unmeasured** (section 1.1). |
| `m1s` | Memory fallback, independent of the cap axis: flop {75%, a}, turn {66%, a}, river {100%, a}, raise {2.5x, a}, `max_raises_per_street 1` (TBD-spike). Every `m1s` bet size is also an `m1` size, so `map_tokens(m1s -> m1)` is the identity whenever the token exists at the same node. |
| `m1r` | Reduced menu (request R4 of `solverbot_mvp`; the spike's `v1_raise_allin`): the `m1` bet lists and `raise: "a"` on every street (the only re-raise is all-in); `max_raises_per_street 2`, which is inert here (all-in is always allowed) and kept equal to `m1` so the two entries differ only in `raise`. Measured 2.34 GiB per 200bb SRP flop tree and 46-233 s per flop (section 1.1). A solve with `m1r` records `menu_id = "m1r"` and is never labelled `m1`. |
| `m1t` | The spike's threshold-route `v1` menu, **uncapped**: the `m1` sizes without the `a` tokens (`bet` "33%,75%" / "66%" / "50%,100%", `raise` "2.5x"), `add_allin_threshold_pm 1500`, `force_allin_threshold_pm 150`, `merging_threshold_pm 100`, **`max_raises_per_street -1`**. The 2.5x raise recurs until all-in, exactly as in `run_spike.py` `MENUS["v1"]`; the numbers of `RESULTS.md` correspond to this entry and only to it (the all-in node of `m1` is a jam of about 39x pot on a 200bb flop). |
| `custom` | Any explicit tree; hashed as is. |

Preflop block (all entries share it; TBD-spike values): open to 250, 3-bet to 900 (the spike's sizing value), 4-bet to 2,100, then all-in. The block is hashed and normative for every `m1` row, and the own CFR+ of section 6 is the preflop source for `m1` datasets (shared decision 3). Flop-root ranges or precomputes built from the 250/875/1925 exports of GTOpen's Preflop Lab (`docs/STATUS.md`) are registered under their **own** `menu_id` and `bet_menu_hash` (for example `m1g`) and never feed `m1` rows or `m1` cache keys. **Collapse rule (the only preflop collapse rule of the project; `action_translation` 6.4 item 3 and AT-26 restate it):** any raise whose to-amount is at least `collapse_allin_pct_stack` percent (default 40) of the hand-start stack, that is `to * 100 >= collapse_allin_pct_stack * S` or `to >= S`, is removed at its node and replaced by the all-in action (added if the node did not list one). The postflop `force_allin_threshold` is a different, postflop-only rule. With the placeholder sizes it never fires at 100bb (stack 10,000: 40% is 4,000, against 900 and 2,100) or 200bb; it matters when sizes change (a 4-bet to 4,500 at 100bb is 45% and becomes the all-in; test in T16). Limps are not in the tree (`limp: false`; `PreflopSolution.translate` raises `OffMenuLimp`, section 6.5, and the limp provider of `solverbot_mvp` 6.1 / `action_translation` EC-01 owns them). The dataset row stores `menu_id` and `bet_menu_hash`; `[LEGAL]` shows the sizes.

### 4.11 Requests from sibling specs and name mapping

Decision per request (every row is also in the section 13 mismatch table):

| Request | From | Decision |
|---|---|---|
| R1 `build` (root actions, tree hash, memory estimate without solving) | `solverbot_mvp` 6.2 | Accepted: op `build`, 4.3 rule 12; `tree_hash` is added by the client |
| R2 batched `query` (`histories`) | `solverbot_mvp` 6.2 | Accepted: 4.5 |
| R3 street-ending `carry` records in `walk` | `solverbot_mvp` 6.2 | Accepted: `walk.carry_records`, 4.6 |
| R4 register `m1r` | `solverbot_mvp` 6.2 | Accepted: 4.10 |
| R5 `solve{session_from_build}` (solve on the session a `build` created) | `solverbot_mvp` 6.2 | Rejected for v1: `build` holds no session (4.3 rule 12), and a build followed by a solve pays the build twice; use `build` only on an idle worker to learn root actions, and the SolverBot design of record (6.2 fallbacks) already works without R5 |
| R6 tiers `live2` and `smoke` | `solverbot_mvp` 6.2 | Rejected for v1: the SolverBot passes an explicit `SolveControl` for `live2` and `smoke` (5.3, 5.4); no new tier names |
| `walk` `deals` allowlist, `equity` at every walked node, `f32` arrays, `truncated` flag | `spot_schema_v1` 9.1/9.4 | Accepted: `deals`, `equity_at:"all"`, `encoding`, `truncated` in 4.6 |
| `menus.json` entry form and hash function | `spot_schema_v1` 4.5 | Adopted verbatim: 4.10 (golden values reproduced by T29) |
| `river_probe`, and a `gate` solver preset | `eval_variance` 7.4/8 | `river_probe` = `OracleClient.probe` (4.8); `gate` = tier `gate` (5.4) |
| `tree.cap_after_add_lines` | `action_translation` I4 | Rejected as unnecessary: the patch keeps the explicit inserted action and applies the cap only below it (4.3 rule 4) |
| `deterministic` request flag | `action_translation` section 15 | Rejected as a flag (threads are per process): use a worker started with `--threads 1` (section 3) |
| `preflop_resolve` | `action_translation` 8.5 | Not in v1 (open question 5) |
| P-mode insertion | `action_translation` D3 | Supported by plain `solve` (4.7) |

Name mapping (the logical calls of `action_translation` section 5/8 and `solverbot_mvp` section 2/6 to this API):

| Logical call | This spec |
|---|---|
| `oracle.solve_street(..., reach_root, add_lines, remove_lines, target_pot_pct, time_limit_ms)` | `OracleClient.solve(spot=SpotSpec(ranges=reach_root, ...), tree=TreeSpec(add_lines, remove_lines, ...), control=SolveControl(target_exploitability_pot = target_pot_pct / 100, time_limit_ms = ...), keep_session=True)` |
| `oracle.node_actions(solve_id, node_path)` | `SolveHandle.node(node_path, fields=("actions",)).actions` |
| `oracle.node_query(solve_id, node_path, seat)` | `SolveHandle.node(node_path)` (arrays are already dense `float32[1326]` per seat after `GameIndex` scatter, `valid = combos > 0`) |
| `oracle.cache_node(spot_key, history)` (`action_translation` 4.5/6.2; repeatable read of a stored walk node, no live game) | `OracleClient.cache_node(spot, tree, history, hero_hand=None, fields=...) -> NodeStrategy \| None` (5.3) |
| `oracle.free(solve_id)` | `OracleClient.release(handle)` (wire op `drop`) |
| `Oracle.solve(spec) -> SolveSession`, `session.node(history) -> NodeView`, `session.carry`, `session.release`, `Oracle.ensure_session(street)` | `OracleClient.solve -> SolveHandle`, `handle.node -> NodeStrategy`, `handle.carry`, `handle.release`, `OracleClient.ensure_session` (5.3) |
| `Preflop.lookup(history_key) -> PreflopNode`, `Preflop.flop_root_ranges(line)` | `PreflopSolution.lookup(line) -> PreflopNode`, `PreflopSolution.flop_root(line)` (6.5) |
| `build` (R1) | `OracleClient.build(spot, tree, control) -> BuildInfo` |

## 5. Python API

### 5.1 Result types

```python
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal, Optional, Sequence
import numpy as np

Street = Literal["preflop", "flop", "turn", "river"]
Seat = Literal["oop", "ip"]
BB = 100  # chips per big blind

LABEL_KNEE_POT = 0.005   # TBD-spike; same constants as spot_schema_v1 6.4
LABEL_DROP_POT = 0.05    # TBD-spike
K_TOL = 2.0              # TBD-spike: the multiple k of 9.3 step 7 (p95 |dEV| <= k x solver_tolerance_bb); set from docs/spike/oracle_table.md

def label_weight(e_pot: Optional[float]) -> Optional[float]:
    """Accuracy weight w_expl of one solve. Single owner: this spec (functional form and both constants TBD-spike); spot_schema_v1 6.4 calls it
    and multiplies m_reach and m_source. None = the row must not be emitted."""
    if e_pot is None:
        return None
    if e_pot <= LABEL_KNEE_POT:
        return 1.0
    if e_pot <= LABEL_DROP_POT:
        return LABEL_KNEE_POT / e_pot            # 0.5 at 1% pot, 0.1 at 5% pot
    return None

@dataclass(frozen=True)
class QuantReport:
    bits: int
    l1_error: float                 # sum |w_sent - w_true| / sum w_true after max-normalisation
    pruned_mass: float              # share of range mass zeroed by prune_below (floored combos exempt)

@dataclass(frozen=True)
class SolveSummary:
    spot_hash: str                  # canonical hash (section 8)
    solver_commit: str              # pinned commit
    patch_id: str                   # "none" when unpatched
    protocol: int
    tier: str                       # "live" | "fast" | "gate" | "label" | "hi" | "ref" | "custom" (section 5.4)
    menu_id: str
    tree_hash: str                  # H(entry.tree), 4.10 (provenance; spot_schema_v1 oracle_tree_hash)
    tree_key: str                   # label-free hash used in the cache key (4.10, 8.1)
    stack_depth_bb: float           # HAND-START depth: (effective_stack + starting_pot/2) / BB, e.g. 200.0
    remaining_stack_bb: float       # effective_stack / BB at the solved root, e.g. 193.75 on the example turn
    starting_pot: int
    range_mode: Literal["exact", "hero", "floored"]
    effective_floor: Optional[float]
    quant: Optional[QuantReport]    # None = ranges were sent unquantised
    status: Literal["converged", "max_iterations", "time_limit", "cancelled", "cache", "preflop_cfr"]
    iterations: int
    exploitability_chips: float     # library units (preflop: exploitability_bb * BB)
    exploitability_pot: Optional[float]   # / starting_pot of the solved root; None only for preflop_cfr
    target_pot: float
    locked: bool
    compression: bool
    wall_ms: int                    # request receipt to response (includes build, alloc, finalize)
    solve_ms: int                   # solve_step time only
    peak_working_set_bytes: Optional[int]
    peak_pagefile_bytes: Optional[int]
    est_memory_bytes: int           # est_bytes_i16 if compression else est_bytes_f32 (4.4 memory block)
    trace: tuple[tuple[int, int, int, float, int], ...]   # (iteration, solve_ms, wall_ms, expl_chips, expl_pass_ms)
    ladder_step: int = 2            # 0 held handle, 1 cache hit, 2 live, 3 compression retry, 4 reduced menu, 5 nearest cached spot (section 10); dataset solves outside decide use 2
    accept_factor: float = 2.0      # DegradePolicy.accept_factor used for this result
    approx_range: bool = False      # villain lock under range_assumption "unchanged" (section 4.7 item 6)
    range_assumption: Optional[str] = None   # None | "unchanged"
    degraded: bool = False          # D12: never a label, reward or gate sample when True; the result is still playable
    frame_override: tuple[int, int, int, int] = (0, 0, 0, 0)   # 4.3 rule 13: (0,0,0,0) = none; else the suit permutation applied after canonicalisation (spot_schema_v1 meta.frame_override)
    pf_run_id: Optional[str] = None # preflop only: 'pfcfr_' + 12 hex of the table digest (6.5); None for postflop solves
    leaf_mae_bb: float = 0.0        # preflop only: held-out leaf-model error (section 6.4)
    eq_noise_bb: float = 0.0        # preflop only: standard-error bound of the sampled all-in equity table at the called all-in pot (section 6.1 item 4)

    @property
    def solver_tolerance_bb(self) -> float:
        return self.exploitability_chips / BB + self.leaf_mae_bb + self.eq_noise_bb

    @property
    def meets_target(self) -> bool:          # the tier target itself, no accept-factor slack (preflop: chips over the blinds pot)
        e = self.exploitability_pot if self.exploitability_pot is not None else self.exploitability_chips / self.starting_pot
        return e <= self.target_pot

    @property
    def label_weight(self) -> Optional[float]:
        if self.status == "preflop_cfr":          # TBD-spike gate; spot_schema m_source (0.8) is applied by the caller
            return 1.0 if self.exploitability_chips / BB <= 0.05 else None
        return label_weight(self.exploitability_pot)

@dataclass(frozen=True)
class ActionInfo:
    token: str                      # "check", "bet:825", "allin:19375", ...
    kind: Literal["fold", "check", "call", "bet", "raise", "allin"]
    amount: Optional[int]           # street-local to-amount in chips (None for fold/check/call)

@dataclass(frozen=True)
class ActionStat:                   # hero-hand projection of one action: all numbers required
    token: str
    kind: Literal["fold", "check", "call", "bet", "raise", "allin"]
    amount: Optional[int]
    freq: float                     # used everywhere: purified, renormalised in float64, sums to 1
    freq_raw: float                 # solver value renormalised only (audit)
    ev_gross_bb: float              # solver convention, fold = 0; the ONLY EV printed or stored in rows, [SOLVER] and UI strings (D8)
    ev_net_bb: float                # (ev_gross - ev_baseline[actor]) / BB; fold = -baseline; Tier B check, audit tables and eval q_net_bb (D8)
@dataclass(frozen=True)
class NodeStrategy:
    history: tuple[str, ...]
    street: Street
    board: str
    kind: Literal["decision", "chance", "terminal"]
    player: Optional[Seat]
    pot: int
    stacks: dict[Seat, int]
    actions: tuple[ActionInfo, ...]          # native order (D7)
    reach: dict[Seat, np.ndarray]            # float32[1326]
    combos: dict[Seat, np.ndarray]           # float32[1326], 0 = invalid hand
    strategy: Optional[np.ndarray]           # float32[n_actions, 1326], actor only
    action_ev_gross: Optional[np.ndarray]    # float32[n_actions, 1326], actor only (chips)
    ev_gross: dict[Seat, np.ndarray]         # float32[1326]
    equity: Optional[dict[Seat, np.ndarray]] # float32[1326]
    ev_baseline: dict[Seat, float]           # chips

    @property
    def action_ev_net(self) -> np.ndarray:   # chips; the dataset/[SOLVER] value
        if self.kind != "decision" or self.action_ev_gross is None:
            raise NotADecisionNode(self.history)
        return self.action_ev_gross - self.ev_baseline[self.player]

@dataclass(frozen=True)
class SolverResult:
    """Hero-hand projection used by SolverBot, Tier B check, label builder, UI audit.
    Built by SolverResult.from_node, which raises HeroNotInRange when the hero hand has no valid weight
    at the node: freq / EV are therefore never None and never a silent 0 (D10)."""
    summary: SolveSummary
    node: NodeStrategy
    hero_seat: Seat
    hero_hand: str                           # "AhQd"
    actions: tuple[ActionStat, ...]          # freq + EV for the hero hand, native order
    hero_range: np.ndarray                   # node.reach[hero_seat]
    villain_range: np.ndarray                # node.reach[other]
    hero_combos: np.ndarray                  # node.combos[hero_seat]
    equity_hand: Optional[float]
    equity_range: Optional[float]
    tree_menu_id: str
    stack_depth: float                       # = summary.stack_depth_bb (hand-start depth)
    solver_commit: str
    achieved_exploitability: Optional[float] # = summary.exploitability_pot (pot-relative; None only preflop)
    label_weight: Optional[float]            # = summary.label_weight; None = do not emit
    purify_min_freq: float = 0.0             # freq below this is zeroed before renormalising; default none
    from_cache: bool = False
    approx: bool = False                     # nearest-node mapping, nearest cached spot or reduced menu used
    approx_range: bool = False               # villain lock, human range assumed unchanged (4.7 item 6)

    @classmethod
    def from_node(cls, summary: "SolveSummary", node: "NodeStrategy", hero_hand: str, *,
                  purify_min_freq: float = 0.0, from_cache: bool = False, approx: bool = False,
                  approx_range: bool = False) -> "SolverResult":
        """The constructor the client uses. Raises HeroNotInRange when hero_hand is absent from the solve's
        hands or has combos == 0 at the node (D10), NotADecisionNode when the node has no strategy."""
        ...

    @property
    def degraded(self) -> bool:              # D12, the single definition (summary.degraded covers ladder step >= 3 and the accept-factor test)
        return self.summary.degraded or self.approx or self.approx_range

    @property
    def gate_ok(self) -> bool:               # usable as an eval-gate sample: not degraded and exploitability within the tier target (no slack)
        return (not self.degraded) and self.summary.meets_target

    def best(self) -> ActionStat:
        return max(self.actions, key=lambda a: a.ev_net_bb)

    @property
    def mix_pct(self) -> tuple[int, ...]:
        """Integer percents on the shared 100-grid, native action order, sum 100: the single producer is
        data/derive.py::quantise_mix(freq, mix_res=100) (spot_schema_v1 6.1, exact-decimal largest remainder).
        LLM-tier labels, the Tier B replacement action pick(mix_pct, k) and the eval s_pct all read this tuple."""
        ...

    def pick(self, mix_pct: Sequence[int], k: int) -> str:
        """Integer-grid selector (faithfulness_checks R15 amendment to shared decision 5): the first action whose
        cumulative integer mass exceeds k, k in 0..99 (the integer draw, spot_schema_v1 7.7). Zero-percent
        actions are never returned. Used for LLM-tier labels and for the Tier B replacement action."""
        if not 0 <= k <= 99:
            raise ValueError("k must be an int in 0..99")
        cum = 0
        for a, m in zip(self.actions, mix_pct):
            cum += m
            if k < cum:
                return a.token
        raise AssertionError("mix_pct does not sum to 100")

    def draw_action(self, u: float) -> str:
        """Tier C (SolverBot) selector ONLY: continuous inverse CDF of u in [0,1) over `freq`, cumulative in native
        order, float64, strict `u < cum`, and the LAST action with freq > 0 absorbs rounding. It is NOT the dataset
        label rule: LLM-tier labels and the Tier B override use pick(mix_pct, k) on the integer grid (spot_schema_v1 7)."""
        if not 0.0 <= u < 1.0:
            raise ValueError("u must be in [0, 1)")
        cum, last_positive = 0.0, None
        for a in self.actions:
            if a.freq > 0.0:
                last_positive = a.token
                cum += a.freq
                if u < cum:
                    return a.token
        return last_positive                 # rounding guard: LAST action with freq > 0, never a zero-frequency one

    def in_support(self, token: str) -> bool:
        return any(a.token == token and a.freq > 0.0 for a in self.actions)   # D11: one definition

    def ev_loss_bb(self, token: str) -> float:
        by = {a.token: a.ev_net_bb for a in self.actions}
        if token not in by:
            raise UnknownActionToken(token, tuple(by))
        return self.best().ev_net_bb - by[token]

    @property
    def veto_threshold_bb(self) -> float:    # shared decision 6; the ONE tolerance of Tier B and every eval X: the solve-level
        # solver_tolerance_bb of the originating solve (never spot_schema_v1's informational row_tolerance_bb)
        return max(0.3, max(2.0, K_TOL) * self.summary.solver_tolerance_bb)   # K_TOL = measured k of 9.3 step 7 (default 2.0)

    def should_override(self, token: str) -> bool:
        if not any(a.token == token for a in self.actions):
            return True                      # not a legal token of this node
        return (not self.in_support(token)) or self.ev_loss_bb(token) > self.veto_threshold_bb
```

Rules:

1. `freq` is derived once, in float64: `freq_raw` = solver row of the hero hand renormalised to sum 1 over legal actions; `freq` = `freq_raw` with entries below `purify_min_freq` set to 0 and renormalised (default `purify_min_freq = 0.0`, i.e. `freq == freq_raw`, matching `solverbot_mvp` 7 item 3; the spike may set 0.005-0.02, TBD-spike; the SolverBot reads this parameter, it does not purify on its own). `[SOLVER]`, `draw_action`, `in_support`, the dataset label and the Tier B check all read `freq`. **The veto has two legs (D11):** `should_override` is true when the token is out of support (`freq == 0`, or not a legal token of the node) or when its EV loss exceeds `veto_threshold_bb`; there is no veto on a low-but-positive frequency, so an action returned by `draw_action` (always `freq > 0`) can only be vetoed on EV (PLAN 4.5). `purify_min_freq > 0` makes the label distribution differ from the raw solver mix (the inverse-CDF draw is exact only over the purified `freq`), so every row and every `SolverResult` stores the value used.
2. The plan's `{name: (freq, ev)}` view is `{a.token: (a.freq, a.ev_gross_bb) for a in result.actions}` when it is printed or stored in a row (D8: `ev_gross_bb`, fold = 0, two decimals) and `{a.token: (a.freq, a.ev_net_bb) ...}` when it feeds the Tier B check, the audit tables or the eval estimators. `spot_schema_v1` 6.2 stores a from-node EV with fold = 0, which is `ev_gross_bb`, and `prompt_template_v1` s4 prints that same value in `[SOLVER]`: this is the contract (their R10 fold = 0 check stays). `eval_variance` `q_net_bb` and the `hand_history_schema` audit tables use `ev_net_bb`; `ev_net_bb - ev_gross_bb = -ev_baseline_bb` is a node constant, so losses agree.
3. `stack_depth` is the **hand-start** depth, passed in `SpotSpec.hand_stack_depth_bb` (or derived from `(effective_stack + starting_pot/2) / BB`); it is not the remaining stack of the solved root (that is `summary.remaining_stack_bb`).
4. `degraded` follows D12: `(ladder_step >= 3) or approx or approx_range or (exploitability_pot > accept_factor x target_pot)`. `decide` sets `SolveSummary.degraded` for the first and last terms; `SolverResult.degraded` adds `approx` and `approx_range`. Dataset writers, reward computation and eval gates must reject `degraded` results (a degraded result is still playable); eval gates additionally require `gate_ok` (`exploitability_pot <= target_pot`, no accept-factor slack).

### 5.2 Request types (`to_json()` / `from_json()` map each dataclass to the JSON of section 4 and round-trip, T1; the mapping is explicit where the shapes differ)

```python
@dataclass(frozen=True)
class HeroSpec:
    seat: Seat
    hand: str                                # "AhQd", in the CALLER's suits (the client canonicalises, D13)
    orbit_floor: bool = False                # floor every suit-image of the hero combo under the suit permutations fixing the board (4.3 rule 2)

@dataclass(frozen=True)
class SpotSpec:
    board: str                               # 6, 8 or 10 chars, caller's suits
    starting_pot: int
    effective_stack: int
    ranges: dict[Seat, "np.ndarray | str"]   # float32[1326] or library range string; the client sends w1326 only
    hand_stack_depth_bb: Optional[float] = None
    range_mode: Literal["exact", "hero", "floored"] = "exact"
    floor: float = 0.001                     # TBD-spike
    hero: Optional[HeroSpec] = None          # required for range_mode == "hero"
    quant_bits: Optional[int] = None         # None = exact vectors (default; live decide and flop-root precompute, 8.2 rule 6); 16 or 8 = quantised cache/dataset solves
    prune_below: float = 0.0                 # 0.002 for quantised cache/dataset solves (TBD-spike); for live play and the flop-root precompute it EQUALS OracleConfig.live_prune_below (default 0.0, 8.2 rule 6); floored combos exempt, and so is the bot's own combo
    min_bet: int = 100                       # engine minimum opening bet in chips = game big blind (4.3 rule 14); part of the cache key

@dataclass(frozen=True)
class SizeSpec:
    bet: str                                 # "33%,75%,a"
    raise_: str                              # "2.5x,a"   (JSON key "raise")

@dataclass(frozen=True)
class TreeSpec:
    menu_id: str
    flop: dict[Seat, SizeSpec]
    turn: dict[Seat, SizeSpec]
    river: dict[Seat, SizeSpec]
    turn_donk: Optional[str] = None
    river_donk: Optional[str] = None
    add_allin_threshold: float = 0.0         # multiples of 0.001 only (canonical form: *_pm integers, 4.10)
    force_allin_threshold: float = 0.15
    merging_threshold: float = 0.1
    max_raises_per_street: int = 2           # -1 = unlimited (None in the patched TreeConfig)
    add_lines: tuple[tuple[str, ...], ...] = ()
    remove_lines: tuple[tuple[str, ...], ...] = ()

@dataclass(frozen=True)
class SolveControl:
    target_exploitability_pot: float
    max_iterations: int
    time_limit_ms: int                       # end-to-end wall time (4.3 rule 6)
    compression: Optional[bool] = None       # None -> TIER_CONTROL (5.4): True for every flop solve (D14), False for turn/river
    check_every: int = 10
    progress_every_ms: int = 0
    max_memory_bytes: int = 32_212_254_720   # 30 GiB; the worker enforces min(hello, request)
    max_arena_bytes: int = 4_294_967_296     # TBD-spike
    finalize_reserve_ms: int = 0             # TBD-spike
    frame_override: tuple[int, int, int, int] = (0, 0, 0, 0)   # 4.3 rule 13; client-level, bypasses the cache, never sent to the worker

@dataclass(frozen=True)
class Lock:
    history: tuple[str, ...]
    hands: Optional[dict[str, dict[str, float]]] = None
    rows: Optional[dict[str, np.ndarray]] = None    # token -> float32[num_hands]
    default: Optional[dict[str, float]] = None
    unlock: bool = False

@dataclass(frozen=True)
class SampleSpec:                            # JSON: walk.sample
    turn_cards: int = 8                      # TBD-spike
    river_cards_per_turn: int = 4            # TBD-spike
    seed: int = 0

@dataclass(frozen=True)
class WalkSpec:                              # same field names and nesting as the JSON of 4.6
    root_history: tuple[str, ...] = ()
    streets: tuple[Street, ...] = ("flop", "turn", "river")
    max_nodes: Optional[int] = 1000          # None = unbounded (4.6): quotas disabled, no max_nodes truncation, the walk covers every node of the selected runouts
    street_quota: dict[str, float] = field(default_factory=lambda: {"flop": 0.4, "turn": 0.35, "river": 0.25})
    sample: SampleSpec = SampleSpec()
    deals: Optional[tuple[tuple[str, ...], ...]] = None   # runout allowlist; None = the oracle samples (4.6)
    min_reach_mass: float = 0.001            # test on p_node only
    fields: tuple[str, ...] = ("actions", "strategy", "action_ev_net", "combos", "reach")
    equity_at: Literal["none", "street_roots", "all"] = "street_roots"
    carry_records: bool = False              # emit street-ending carry lines (R3)
    encoding: Optional[dict[str, str]] = None   # None -> defaults of 4.6 (u16 / i16 / f32 / f32 / u16)
    out_path: Optional[str] = None           # client fills a temp path

@dataclass(frozen=True)
class GameIndex:                             # solve response "game" block, in the CALLER's frame
    initial_state: str
    root_player: Seat
    root_actions: tuple[str, ...]
    hands: dict[Seat, tuple[str, ...]]
    combo_index: dict[Seat, np.ndarray]      # int16[num_hands]

@dataclass
class SolveHandle:                           # alias: SolveSession
    session_id: Optional[str]                # None for a cache hit without a live game
    worker_id: Optional[int]                 # the worker that holds the session; the handle is pinned to it
    spot_hash: str
    summary: SolveSummary
    game: GameIndex
    sigma: tuple[int, int, int, int]         # suit permutation of the frame the worker solved in (identity for locked requests, 8.3)
    est_bytes: int                           # memory estimate counted against OracleConfig.ram_budget_bytes
    valid: bool                              # False once the worker's session was replaced or dropped
    request_canon: dict                      # the exact canonical request (reproducibility)
    def node(self, history, hero_hand=None, fields=...) -> "NodeStrategy | SolverResult": ...   # tokens, hand strings and vectors are in the caller's suits
    def carry(self, history) -> "CarriedRanges": ...
    def release(self) -> None: ...

@dataclass(frozen=True)
class CarriedRanges:
    reach: dict[Seat, np.ndarray]            # float32[1326], elementwise equal to query.reach (no scaling), caller's suits
    board_after: str
    pot_after: int
    stacks_after: dict[Seat, int]
    mass: dict[Seat, float]

@dataclass(frozen=True)
class BuildInfo:                             # result of OracleClient.build (R1)
    root_actions: tuple[str, ...]
    root_player: Seat
    num_hands: dict[Seat, int]
    n_nodes_by_street: tuple[int, int, int]
    memory_bytes_f32: int
    memory_bytes_i16: int
    misc_bytes: int
    tree_hash: str                           # 4.10, computed by the client
    tree_key: str

@dataclass(frozen=True)
class DegradePolicy:                         # section 10 ladder; all TBD-spike
    accept_factor: float = 2.0               # accept a time_limit/max_iterations result if expl <= accept_factor * target
    extend_factor: float = 2.0               # step 3: time_limit multiplier (compression on)
    allow_reduced_menu: bool = True          # step 4
    allow_nearest_cache: bool = True         # step 5 (flop only)
    reduced_menu_id: str = "m1s"
    reduced_tier: str = "fast"               # tier whose limits step 4 uses (solverbot_mvp: reduced menu at preset fast)
    total_budget_ms: Optional[int] = None    # None -> TOTAL_BUDGET_MS[(tier, street)]: 90 000 flop / 15 000 turn / 15 000 river for live (TBD-spike)
    min_step_ms: int = 500                   # a step with less remaining budget is skipped
    max_board_distance: int = 1              # step 5: Hamming distance of the board-class tuple (section 10)
    cache_eps_l1: float = 0.002              # lookup-only quantisation tolerance (8.2 rule 6; TBD-spike)

@dataclass(frozen=True)
class OracleConfig:                          # constructor argument of OracleClient
    exe: Path = Path("oracle/hu-oracle/target/release/hu-oracle.exe")
    n_workers: int = 1                       # TBD-spike (1 x 16 threads versus 2 x 8)
    threads_per_worker: int = 16
    cache_dir: Optional[Path] = Path(r"E:\projects\holdem-llm-bot\data\oracle_cache")   # None disables the cache
    cache_max_gb: int = 200                  # TBD-spike
    ram_budget_bytes: int = 36_000 * 2**20   # sum of live-session estimates plus the new one must fit (solverbot_mvp ram_budget_mb 36,000)
    admission_wait_ms: int = 30_000          # wait this long for RAM, then raise E_MEMORY_BUDGET (TBD-spike)
    job_factor: float = 1.25                 # Job Object process limit = job_factor x max_memory_bytes (TBD-spike)
    walk_tmp_dir: Path = Path("runs/oracle/tmp")
    walk_timeout_ms: int = 600_000           # TBD-spike
    log_dir: Path = Path("runs/oracle")
    flop_live_enabled: bool = False          # D14: live flop solves are off at 200bb until the spike gate passes
    evict_policy: Literal["lru", "refuse"] = "lru"   # what a solve does when every worker still holds a live handle (5.3)
    live_prune_below: float = 0.0            # one named parameter for live requests AND the flop-root precompute (so their vectors, hence keys, agree); default 0.0 until the week-2 table sweeps {0, 0.002, 0.01, 0.03}; mirrored in models/spec_params.json; the bot's own combo is exempt

@dataclass(frozen=True)
class ProbeResult:
    mes_ev_chips: tuple[float, float]
    current_ev_chips: tuple[float, float]
    eq_ev_chips: tuple[float, float]
    gain_bb: float                           # 4.8 item 4
    br_actions: Optional[dict[tuple[str, ...], np.ndarray]]   # "converge" method only
```

### 5.3 Client API, errors and cross-spec names

```python
class OracleClient:                          # aliases: Oracle
    def __init__(self, config: OracleConfig = OracleConfig()): ...    # spawns config.n_workers workers lazily, runs hello on each
    def close(self) -> None: ...                                      # shutdown op per worker, Job Object closed
    def solve(self, spot: SpotSpec, tree: TreeSpec, control: SolveControl | None = None, *,
              tier: str = "live", locks: Sequence[Lock] = (), walk: WalkSpec | None = None,
              keep_session: bool = True, use_cache: bool = True) -> SolveHandle: ...
        # control=None -> TIER_CONTROL[(tier, street_of(spot.board))] (section 5.4)
    def build(self, spot: SpotSpec, tree: TreeSpec, control: SolveControl | None = None) -> BuildInfo: ...   # R1, 4.3 rule 12
    def node(self, h: SolveHandle, history: Sequence[str], hero_hand: str | None = None,
             fields: Sequence[str] = ...) -> NodeStrategy | SolverResult: ...
    def nodes(self, h: SolveHandle, histories: Sequence[Sequence[str]], fields: Sequence[str] = ...) -> list[NodeStrategy | OracleError]: ...   # R2, 4.5
    def cache_node(self, spot: SpotSpec, tree: TreeSpec, history: Sequence[str], hero_hand: str | None = None,
                   fields: Sequence[str] = ...) -> NodeStrategy | SolverResult | None: ...
        # PURE READ of a stored walk node (8.2 rule 6 lookup variants, 8.4 rule 5): never solves, never promotes the hit to a
        # session, repeatable; returns None if the spot or the node is not stored. Used by action_translation's bridge,
        # solverbot_mvp's flop cache and the walk carry records.
    def carry(self, h: SolveHandle, history: Sequence[str]) -> CarriedRanges: ...
    def release(self, h: SolveHandle) -> None: ...
    def cancel(self, h_or_request_id) -> bool: ...                    # allowed from any thread
    def ensure_session(self, spot: SpotSpec, tree: TreeSpec, history: Sequence[str], *,
                       hero: HeroSpec | None = None, prev: SolveHandle | None = None,
                       tier: str = "live") -> SolveHandle: ...      # 4.7 L-mode: reuse, or insert + re-root/hero/villain locks + re-solve
    def decide(self, spot: SpotSpec, tree: TreeSpec, history: Sequence[str], hero_hand: str, *,
               tier: str = "live", policy: DegradePolicy = DegradePolicy(), purify_min_freq: float = 0.0,
               prev: SolveHandle | None = None) -> SolverResult: ...
        # semantics below. Defaults: range_mode="hero", quant_bits=None unless the caller overrides.
    def probe(self, spot, tree, seat: Seat, policy_fn, *, method: str = "mes", tier: str = "ref") -> ProbeResult: ...
        # policy_fn(node: NodeStrategy, hands_idx: np.ndarray) -> np.ndarray[n_actions, len(hands_idx)] (4.8)
    def label_weight(self, e_pot: float | None) -> float | None: ...   # = module label_weight
```

**Pool, threading and RAM admission (`OracleConfig`).**

1. **Pinning.** A `SolveHandle` is pinned to the worker that holds its session; `node`, `nodes`, `carry`, `release` go to that worker. A worker holds one session, so a new `solve` goes to a worker with no live handle; if every worker holds one, `evict_policy="lru"` drops the session of the least recently used handle (its `valid` becomes `False` and a later `node()` on it raises `OracleWorkerError(E_NO_SESSION)`, the caller re-solves or uses the hit-with-no-session rule below) and `"refuse"` raises `E_MEMORY_BUDGET`. With `n_workers = 1` every `solve` replaces the previous handle.
2. **Concurrency.** Calls are blocking; any number of caller threads may use one `OracleClient`. There is one lock per worker (one request in flight per worker, 3 item 5); `cancel` is the only call that bypasses it and may come from any thread (it goes on the wire as the `cancel` op).
3. **Admission.** Before a `solve` or `build`-backed `solve` the client needs an estimate: the `memory.est_bytes_*` of an earlier solve of the same tree class from the cache index, else a `build` call (cheap, 211 ms at a flop, section 1.1) when `n_workers > 1` or any handle is live, else none (the worker's own pre-flight guards, rule 7g of 4.3). The solve is admitted when `sum(est_bytes of live handles on other workers) + est_bytes(new) <= ram_budget_bytes`; otherwise it waits up to `admission_wait_ms` and then raises `OracleResourceError(E_MEMORY_BUDGET)`. `ram_budget_bytes` defaults to `36,000 MiB` (the 47 GB machine minus OS, browser and the GPU server; TBD-spike); `solverbot_mvp` 6.4 adds its own `reserve_human` on top. Two 20 GiB flop solves therefore never run side by side.
4. **Test (T28):** two threads and two fake workers: no cross-talk of responses; a second flop-class solve blocks until the first handle is released, then proceeds; with `evict_policy="refuse"` it raises; `cancel` from a third thread ends the first solve.

**`decide` semantics.** `spot` is the street-root spot (root pot, stacks and ranges of the street the decision is on) and `history` is the real token line within that street (plus the street's deal token when relevant), in the caller's suits.

1. Normalise `history` to the token grammar of 2.3. Choose `range_mode="hero"` with the hero hand unless the caller overrides.
2. **Ladder** (section 10; every step is logged with its reason; each step receives `min(step limit, remaining budget)` of `DegradePolicy.total_budget_ms`, and a step with less than `min_step_ms` left is skipped):
   - **Step 0, held handle.** If `prev` is valid and `prev.node(history)` succeeds (every token exists), use it. Not degraded.
   - **Step 1, cache.** Look the spot up with the lookup keys of 8.2 rule 6 (exact key first, then the stored quantisation variants, accepted only when `QuantReport.l1_error <= cache_eps_l1`); the hit must contain the requested node (8.4 rule 5). `from_cache=True`, `quant=<report>`. Not degraded.
   - **Step 2, live solve** at the requested tier. If a token of `history` is not in the solved tree (`E_HISTORY` naming a bet, raise or all-in token) `decide` itself calls `ensure_session` (4.7), deriving `add_lines` and the locks, so the caller does not have to; callers that already classified the line pass `tree.add_lines` and `prev`. A flop at 200bb with `flop_live_enabled == False` skips this step (D14).
   - **Steps 3 to 6** per the failure table of section 10.
3. Build `SolverResult.from_node(summary, node, hero_hand, ...)`, set `summary.ladder_step`, and apply D12 to `degraded`.

**Hit-with-no-session rule (applies to `decide()` callers only; `cache_node` is a repeatable pure read and is exempt).** A cache hit serves exactly one `decide` from the stored node (`from_cache=True`, `session_id=None`). The next decision of the same hand that needs a live game or a street handoff (`carry`) first re-solves the street (the flop, if it is a flop spot) at the live tier from the same root, with re-root locks built from the cached node strategies (4.7), and continues from that live session. At 200bb a flop re-solve is off (D14), so on the flop the street handoff comes from the dump's `carry` records (`walk.carry_records`, R3) and the first live solve is the turn. This re-solve is a spike-table row ("flop re-solve after cache hit", section 9.2).

**Exceptions** (all derive from `OracleError`):

| Code(s) | Exception |
|---|---|
| `E_BAD_REQUEST`, `E_PROTOCOL`, `E_PROTOCOL_VERSION` | `OracleProtocolError` |
| `E_CONFIG`, `E_TREE_INVALID`, `E_LOCK` | `OracleConfigError` |
| `E_RANGE_EMPTY`, `E_NO_VALID_DEAL`, `E_HISTORY`, `E_NODE_UNREACHABLE` | `OracleSpotError` |
| `E_HERO_NOT_IN_RANGE` | `HeroNotInRange` (subclass of `OracleSpotError`) |
| `E_TREE_TOO_LARGE`, `E_MEMORY_BUDGET` | `OracleResourceError` |
| `E_WORKER_DEAD`, `E_PANIC`, `E_NO_SESSION` | `OracleWorkerError` |
| `E_NUMERIC` | `OracleNumericError` |
| ladder exhausted | `OracleUnavailable` (carries the per-step reasons) |
| unknown token in `ev_loss_bb` | `UnknownActionToken` (subclass of `OracleSpotError`, `KeyError`) |
| `NodeStrategy.action_ev_net` on a chance or terminal node | `NotADecisionNode` (subclass of `OracleSpotError`, `ValueError`) |
| probe over `probe_max_nodes` | `ProbeTooLarge` (subclass of `OracleResourceError`) |
| limp at the preflop root passed to `translate` | `OffMenuLimp` (subclass of `OracleSpotError`; the limp provider owns it) |

**Names used by sibling specs.** The full name mapping (`solve_street`, `node_query`, `node_actions`, `free`, `Preflop.lookup`, `flop_root_ranges`, `Oracle.solve`, `session.node`) is the table in 4.11. SolverBot rungs map onto section 10 as: its `partial_timeout` rung = step 2 with `status = time_limit` accepted at `accept_pot`; its reduced-menu rung = step 4; its heuristic rung = step 6 (`OracleUnavailable`) plus the agent's own policy. SolverBot's 5%-of-pot partial-timeout acceptance is its own `accept_factor` (5% of pot is `accept_factor = 5` at the 1% target) and is passed through `DegradePolicy`. `solverbot_mvp` presets `live`/`fast`/`audit` are **control overrides** the SolverBot passes explicitly (`SolveControl`); the oracle's tier defaults (5.4) apply when no control is given, and the differences (live turn/river 5 s here against 15 s there; `audit` = tier `hi` with `time_limit_ms` 120,000) are listed in section 13.

**Controls outside `decide()` (cross-spec resolution v1.3).** Callers other than `decide()` (the SolverBot's insertion solves, the label builder, the eval harness, the arena) always pass an explicit `SolveControl`. The tier defaults of 5.4 (live turn/river 5 s) apply only when `control=None`. Concretely: `action_translation` `insert_budget_s` = flop 30, turn 15, river 15, preflop 5, equal to the SolverBot live override (30/15/15 s); gating arena legs (`eval_variance` G3 and G5) use tier `gate`; the SolverBot's preset `fast` (target 0.03, 10/5/5 s) stays the default for non-gating throughput and Slumbot runs. `q_gate_ok` is always relative to the tier that produced `q`, and every eval report names the tier. `compression` is `true` for every flop solve; turn and river follow the tier table (false) unless the check of 9.3 step 6 fails.

### 5.4 Tier table (`TIER_CONTROL[(tier, street)]`)

Values come from the Stage 0a measurements where they exist (section 1.1: provisional, replaced when the spike matrix of 9.3 runs) and are TBD-spike otherwise. `accept_pot = accept_factor x target` (default factor 2). The tier name is stored in `SolveSummary.tier` and in cache metadata. `max_memory_bytes` = 32,212,254,720 (30 GiB, the plan's gate) in every row. **Compression:** every flop row sets `compression: true` (D14: about half of the 200bb flops exceed 30 GiB in 32-bit storage, so the default of the first draft, off, returned `E_MEMORY_BUDGET` for them), except `ref`, which is the uncompressed ground truth and never auto-retries (a flop whose 32-bit estimate does not fit is recorded as `E_MEMORY_BUDGET`, 9.3); turn and river rows set `false` (tens of MB).

| Tier | Use | target (pot) | `max_iterations` | `time_limit_ms` flop / turn / river | `total_budget_ms` flop / turn / river | Source |
|---|---|---|---|---|---|---|
| `live` | Tier B/C play | 0.010 | 1000 | 30 000 (only when `flop_live_enabled`) / 5 000 / 5 000 | 90 000 / 15 000 / 15 000 | plan: <= 1% pot, 30 s flop gate. Turn and river 5 s: the slowest measured turn solve is 0.7 s wall (200bb SRP, 0.5% pot), so 5 s is about 7x headroom; `solverbot_mvp` 6.5 uses 15 s and passes it as an override |
| `fast` | arena, Slumbot throughput | 0.030 | 600 | 10 000 / 5 000 / 5 000 | 30 000 / 10 000 / 10 000 | `solverbot_mvp` 6.5 (10 s flop, 5 s turn/river) |
| `gate` | Stage 3 duplicate matches (`eval_variance` section 6/7.4: the cheapest tier whose EV-loss floor is acceptable) | 0.020 | 400 | 10 000 / 2 000 / 2 000 | 30 000 / 6 000 / 6 000 | TBD-spike; flop only where the flop gate passes |
| `label` | dataset labels and flop-root precompute | 0.010 | 1000 | 900 000 / 60 000 / 30 000 | n/a | plan item 3: <= 1% pot. Flop 900 s: the 1% target took 583.7 s on the rainbow `Ks7h2d` at 200bb (compressed, 16 threads), and 3 of 5 `m1t` flops were not converged at 0.5% after 481 s; this sets spots/day |
| `hi` | Stage 3 mined re-solves, SolverBot `audit` | 0.005 | 2000 | 1 800 000 / 120 000 / 60 000 | n/a | "2x accuracy"; the SolverBot's `audit` preset is `hi` with `time_limit_ms = 120 000` passed as an override |
| `ref` | oracle-vs-oracle noise floor, calibration | 0.001 | 5000 | 3 600 000 / 300 000 / 120 000 | n/a | must exceed the `label` iteration need by a margin; flop `ref` runs only for configurations that fit uncompressed (monotone, paired, two-tone, 3-bet pots, 100bb; 9.3) |

`flop_live_enabled` (`OracleConfig`) gates `decide` only (a direct `solve` or `build` call is never refused) and is `False` by default: at 200bb with `m1`/`m1t` the `live` flop row is not attempted (D14), flop decisions are served by step 1 (cache or precompute) and the live flop row applies once the spike shows a configuration with p95 flop wall <= 30 s and peak working set <= 30 GiB (100bb, `m1r` or 3-bet pots are the candidates; `m1r` at 200bb measured 46-233 s, which does not pass).

## 6. Preflop CFR+ module (`oracle/preflop/`)

### 6.1 Game and classes

1. HU, blinds 50/100, stack depth `S` chips from the request, SB = button acts first preflop and is IP postflop (seat `ip`); BB is `oop`. Stacks reset each hand; no rake.
2. Tree from the preflop menu (4.10): SB: fold | open 250 | all-in; BB vs open: fold | call | 3-bet 900 | all-in; SB vs 3-bet: fold | call | 4-bet 2,100 | all-in; BB vs 4-bet: fold | call | all-in; SB vs 5-bet jam: fold | call. Raise sizes are parameters (TBD-spike), and the collapse rule of 4.10 applies (a raise of at least `collapse_allin_pct_stack` percent of the hand-start stack, or any raise with `to >= S`, is the all-in). `PreflopSolution.actions(line)` (6.5) applies exactly this rule to every node's action list (`action_translation` request (k)); it is the only preflop collapse rule, so an `S = 3,000` stack gives for example SB root fold/raise 250/allin, BB vs open fold/call/raise 900/allin, SB vs 3-bet fold/call/allin.
3. **Classes.** 169 lossless classes in the 13x13 grid with rank index `A=0 ... 2=12` (`desc`): pair of rank `r`: `id = 14 * r`; suited with high rank `hi` and low rank `lo` (`hi < lo` in desc index, so `hi` is the stronger rank): `id = 13 * hi + lo` (upper triangle); offsuit: `id = 13 * lo + hi` (lower triangle). Anchors (in T16a): `AA = 0`, `KK = 14`, `AKs = 1`, `AKo = 13`, `KQs = 15`, `KQo = 27`, `32s = 155`, `32o = 167`, `22 = 168`. Arrays `class_of_combo[1326]` and `combos_of_class[169]` are built with `itertools.combinations(range(52), 2)`; counts are 6 (pair), 4 (suited), 12 (offsuit): 13 x 6 + 78 x 4 + 78 x 12 = 1,326.
4. **Static tables.**
   - `N[169,169]` = number of ordered pairs (combo of `c`, combo of `k`) that share no card; `Z = sum N = 1326 x 1225 = 1,624,350` (each combo has `C(50,2) = 1225` disjoint combos). Check: `N[AA,AA] = 6`, `N[AA,KK] = 36`.
   - `E[169,169]` = all-in equity of class `h` vs class `k`, averaged over non-colliding combo pairs and all boards, generated by `hu-equity` (own 7-card evaluator, deterministic `rand_chacha::ChaCha8Rng` seeded from `(seed, cell)`). Only cells with `h <= k` are computed (14,365 cells); each sample is one disjoint combo pair plus one runout scored for both players at once, ties count 0.5; then `E[k,h] = 1 - E[h,k]` and `E[c,c] = 0.5` are **set exactly**, so the complement identity holds to float precision by construction. **The table is sampled, not exact, and its noise is not small at jam depth:** the standard error of a cell is at most `0.5 / sqrt(samples)`. At the first draft's 65,536 samples that is 0.195 pp, which at a 200bb called all-in pot (`P = 40,000` chips = 400 bb) is 0.00195 x 400 = 0.78 bb of leaf value per matchup, above the 0.3 bb veto floor and far above the 0.01 bb exploitability target. The table therefore uses 2^22 = 4,194,304 samples per cell (SE <= 0.5 / 2,048 = 0.000244 = 0.0244 pp, i.e. 0.098 bb at 200bb; 14,365 x 4,194,304 = 6.0e10 samples in all, about 2 minutes at 3e7 samples/s/thread x 16 threads; TBD-spike), and `hu-equity --exhaustive --cell h,k` replaces sampling for a cell by exact enumeration (up to 247M evaluations per cell: 144 combo pairs x C(48,5) = 1,712,304 boards) where the spike shows the whole table fits an hour (TBD-spike; suit isomorphism reduces the work). The remaining noise is carried into every preflop result as `eq_noise_bb = 2 x depth_chips x (0.5 / sqrt(samples)) / BB` (the standard-error bound of one matchup at the called all-in pot; per-class averages are smaller, T16b2 measures it), which is added to `solver_tolerance_bb` (5.1) next to the exploitability and the calibration error `leaf_mae_bb`. Cached as `data/oracle/preflop_equity_169.npy` with the sample count, seed and `exhaustive_cells`.

### 6.2 Algorithm

CFR+ (regret floored at 0, linear averaging, alternating updates), vectorised over the 169 classes. Per decision node `(seat, line)` keep `regret[169, n_actions]` and `avg_strategy_sum[169, n_actions]`.

Notation: traverser `p`, own class `h`, opponent class `k`, chance weight `c(h,k) = N[h,k] / Z`, opponent reach `rho_opp(k)` = product of the opponent's own action probabilities along the line (**unnormalised**).

- Leaf value to `p` (net bb from hand start): `u_p(h,k)` from 6.3 / 100.
- Counterfactual value at a node: `cfv(h, node) = sum_k c(h,k) * rho_opp(k, node) * v(h,k | node)`. At a traverser node `cfv(h,node) = sum_a sigma(a|h) cfv(h, child_a)`; at an opponent node the children receive `rho_opp(k) * sigma_opp(a|k)`.
- Regret: `R(h,a) += cfv(h, child_a) - cfv(h, node)`, then `R = max(R, 0)`. The opponent reach is **not** divided out (dividing by `sum_k N[h,k] rho_opp(k)` would discard how likely the node is and mis-scale regrets deeper in the tree).
- Averaging: `avg_sum[h,a] += t * rho_own(h, node) * sigma(a|h)` with `rho_own` the traverser's own reach.
- Per-class conditional EV used for output: `EV_net(h, a | node) = cfv(h, child_a) / W(h, node)` with `W(h,node) = sum_k c(h,k) rho_opp(k,node)` evaluated with the **average** strategies. `W = 0` means the line is unreachable (`E_NODE_UNREACHABLE`).
- **Exploitability (best response, class level):** for each seat `p`, one tree pass with the other seat fixed to its average strategy and `p` choosing `max_a cfv(h, child_a)` at each own node; `BR_p = sum_h cfv_br(h, root)` (the chance weights are inside `cfv`, so this is the expected net bb over deals). The game is zero-sum in net chips from hand start, so `exploitability_bb = (BR_oop + BR_ip) / 2`.
- Stop at `exploitability_bb <= 0.01` (TBD-spike) or the `iterations` cap. CFR+ itself uses no sampling; only the equity table does, so a solution is deterministic given the table and `seed` (the table seed).

### 6.3 Leaves

| Leaf | Value to seat `p` holding class `h` against `k` (net chips from hand start) |
|---|---|
| Fold | `-invested_p` / `+invested_q` |
| All-in call, no flop dealt after (called all-in) | `P * E[h,k] - I` (all-in equity from the sampled table, noise `eq_noise_bb`, 6.1 item 4; `P` pot, `I = P/2`) |
| Flop reached, not all-in (call closes the action) | `s_p(h,k) = P * ( R_p(h) * E[h,k] - R_q(k) * E[k,h] ) / 2` |

The antisymmetric form is zero-sum by construction and reduces to `P * E[h,k] - P/2` when `R = 1` (because `E[h,k] + E[k,h] = 1` exactly, 6.1 item 4). `R_p(h)` is the equity-realisation factor of class `h` for seat `p`, one table per pot type (`srp`, `3bp`, `4bp`) and per depth; versioned as `leaf_vN` and stored in the solution.

### 6.4 Calibration on sampled flop solves

```
R_0 = 1 for all classes -> solve preflop -> sol_0
repeat for m = 0..M-1  (M = 2 or until stable; TBD-spike):
    sample >= 50 flops for srp and >= 30 for 3bp (TBD-spike): uniformly over the 1,755 isomorphic
        flop classes, without replacement; every solved flop carries the iso weight w_f = orbit size
        (the number of the 22,100 flops in its class, so the weighted estimator targets all 22,100 flops)
    for each (flop, pot type): fr = sol_m.flop_root(line); h = oracle.solve(fr, tier "label", range_mode "exact");
        a failed or censored solve (E_MEMORY_BUDGET, time_limit above accept_pot) is retried once with
        menu m1s; if it fails again it is dropped and its weight is redistributed to the other sampled
        flops of its stratum (rainbow-unpaired, two-tone-unpaired, monotone, paired)
        node = oracle.node(h, history=[])
        net[p][i] = node.ev_gross[p][i] - node.ev_baseline[p]          # chips, per combo (= ev_net)
    target[p][c] = sum_f w_f sum_{i in class c} combos[p][i] * net[p][i] / sum_f w_f sum_{i in c} combos[p][i]
    fit R_{m+1}: minimise  sum_p sum_c W_p[c] * ( target[p][c] - sum_k q_p(k|c) * s_p(c,k;R) )^2
                           + lambda * ||R - 1||^2        (ridge, lambda TBD-spike), bounds [0.5, 1.5] (TBD-spike)
        alternating least squares on (R_oop, R_ip); q_p(k|c) is the flop-root opponent distribution
    sol_{m+1} = preflop.solve(leaf = R_{m+1})
stop when aggregate open/3-bet/fold-to-3-bet frequencies move < 1 pp between iterations
```

Rules:

1. **Dropped solves are reported and gated.** The dropped fraction (by count and by weight) per pot type is stored with the solution and must be below 10% (TBD-spike). The failed flops are the large rainbow ones (section 1.1), so a censored sample would bias `R`; the retry with `m1s` and the within-stratum redistribution are what keep the estimator unbiased across textures, and the per-stratum drop counts are reported.
2. **Wall-time budget.** At the measured 200bb `m1t` flop times (263.9-583.7 s), 50 SRP flops cost 50 x 264 s = 3.7 h to 50 x 584 s = 8.1 h per iteration, so `M = 2` costs about 7-16 h of SRP solves alone, plus the 30 3-bet-pot flops (2.2 GiB trees, solve time unmeasured, TBD-spike). The calibration job has a budget of 24 h wall (TBD-spike); if the SRP flop times do not fit, the first calibration is run at 100bb (12.9 GiB trees, unmeasured) or with `m1r` (46-233 s), and the depth and menu used are recorded in `leaf_version`. `R` is keyed by `(pot type, depth_bb)`, so a table is only used at the depth it was calibrated for.
3. **4-bet pots (`4bp`) are not calibrated in v1**: `R = 1`, the solution is flagged `uncalibrated` for every line through a 4-bet pot, `leaf_mae_bb` is `None` there and the label gate rejects the rows until a calibration exists.
4. The solution records `leaf_version`, the flop list, the dropped list, the held-out fit error and the solver commit. Held-out check: refit on 80% of flops, predict the remaining 20%; mean absolute error of per-class net EV (`leaf_mae_bb`, feeds `solver_tolerance_bb` of preflop results) is reported in bb (gate TBD-spike).

### 6.5 Interface

```python
@dataclass(frozen=True)
class PreflopMenu:                           # the `preflop` block of an oracle/menus.json entry (4.10); field names match it
    depth_bb: int = 200
    open_to: int = 250
    three_bet_to: int = 900      # TBD-spike
    four_bet_to: int = 2100      # TBD-spike
    collapse_allin_pct_stack: int = 40       # raises >= this percent of the hand-start stack become the all-in (4.10)

@dataclass(frozen=True)
class LeafModel:
    version: str                             # "leaf_v0" = all ones; later "leaf_v1:<depth>:<menu>:<hash>"
    R: dict[tuple[str, int], np.ndarray]     # (pot_type, depth_bb) -> float32[2, 169]; row 0 = OOP (BB), row 1 = IP (SB); bounds [0.5, 1.5]
    flops: tuple[str, ...]                   # calibration flops
    dropped: tuple[str, ...]                 # dropped solves (6.4 rule 1)
    heldout_mae_bb: Optional[float]          # None for leaf_v0 and for 4bp
    solver_commit: str

@dataclass(frozen=True)
class EquityTables:
    E: np.ndarray                            # float64[169,169], E[h,k] + E[k,h] = 1 exactly
    N: np.ndarray                            # int32[169,169] disjoint ordered combo pairs
    seed: int
    samples: int                             # per cell (6.1 item 4); cells replaced by exhaustive enumeration are listed
    exhaustive_cells: tuple[tuple[int, int], ...]
    sha256: str

class PreflopSolver:
    def __init__(self, menu: PreflopMenu, leaf: LeafModel, equity: EquityTables): ...
    def solve(self, iterations: int = 20_000, target_expl_bb: float = 0.01, seed: int = 0) -> "PreflopSolution": ...
        # iterations default and target: TBD-spike

@dataclass(frozen=True)
class PreflopNode:                           # the SolverBot's view (solverbot_mvp 6.1)
    key: str
    actions: tuple[ActionInfo, ...]
    freq: np.ndarray                         # float32[169, n_actions]
    ev: Optional[np.ndarray]                 # float32[169, n_actions], ev_net in bb

class PreflopSolution:
    menu: PreflopMenu; leaf_version: str; iterations: int; exploitability_bb: float; leaf_mae_bb: Optional[float]; eq_noise_bb: float
    pf_run_id: str                                                               # 6.6 item 1: "pfcfr_" + 12 hex, derived from the written table
    def actions(self, line: tuple[str, ...]) -> tuple[str, ...]: ...            # "fold","call","raise:250","raise:900","raise:2100","allin:N"
    def strategy(self, line) -> np.ndarray: ...                                  # float[169, n_actions]
    def lookup(self, line) -> PreflopNode: ...                                   # = actions + strategy + per-class ev_net (solverbot_mvp Preflop.lookup)
    def reach169(self, line) -> tuple[np.ndarray, np.ndarray]: ...               # (oop/BB, ip/SB) each float[169]
    def flop_root(self, line) -> "FlopRoot | None": ...                          # None if hand ended or all-in; alias flop_root_ranges (solverbot_mvp)
    def node(self, line, hero_hand: str) -> "SolverResult": ...                  # per-action freq + EV for the hero's class
    def translate(self, raw_line) -> "TranslatedLine": ...                       # off-menu preflop raises and shoves; limps raise OffMenuLimp
    def equity_vs_range(self, hero_hand: str, range169: np.ndarray) -> float: ...# all-in equity of a combo's class vs a 169 range, via E and N
    def to_json(self) -> dict: ...                                               # cached as JSON per menu/depth/leaf version

@dataclass(frozen=True)
class FlopRoot:
    line: tuple[str, ...]
    pot_type: Literal["srp", "3bp", "4bp"]
    starting_pot: int                    # SRP: 500; 3bp: 1800 (900 each) with the placeholder sizes
    effective_stack: int                 # SRP at 200bb: 19,750; 3bp at 200bb: 19,100; SRP at 100bb: 9,750; 3bp at 100bb: 9,100
    reach_oop: np.ndarray                # float32[1326], unnormalised reach
    reach_ip: np.ndarray                 # float32[1326]
    mass_oop: float; mass_ip: float      # sum of reach, for bookkeeping

@dataclass(frozen=True)
class TranslatedLine:
    line: tuple[str, ...]                # nearest menu line
    approx: bool
    mapping: tuple[tuple[str, str], ...] # (raw action, mapped menu action)
    mapping_error_bb: float              # |raw to-amount - mapped to-amount| / BB per mapped action, summed
```

`PreflopSolution.node(line, hero_hand)` returns a `SolverResult` so `[SOLVER]` and the Tier B check work preflop: the class row of the hero's hand gives `freq`; `ev_net_bb` per action is `EV_net(h, a | node) / 100` from 6.2 (fold = `-invested`); `NodeStrategy` rows are the class rows expanded to the combos of each class (`reach`, `combos` likewise). The **constants of its `SolveSummary`**: `spot_hash = blake2b-128 hex of CJ({"preflop": menu.__dict__, "leaf_version": ..., "equity_sha256": ..., "seed": ...})`; `solver_commit = "cfr:<git hash>"`, `patch_id = "none"`, `protocol = 1`, `tier = "label"`, `menu_id`, `tree_hash` and `tree_key` = the id and `H(entry)` of the menu entry (4.10; `tree_key = tree_hash` here), `stack_depth_bb = depth_bb`, `remaining_stack_bb = depth_bb` (no street root yet), `starting_pot = 150` (the blinds), `range_mode = "exact"`, `effective_floor = None`, `quant = None`, `status = "preflop_cfr"`, `iterations` as solved, `exploitability_chips = exploitability_bb x BB`, `exploitability_pot = None`, `target_pot = target_expl_bb x BB / 150` (informational), `locked = False`, `compression = False`, `wall_ms = 0`, `solve_ms` = CFR time, `peak_* = None`, `est_memory_bytes = 0`, `trace = ()`, `ladder_step = 2`, `degraded = False`, `leaf_mae_bb` and `eq_noise_bb` as stored; so `solver_tolerance_bb = exploitability_bb + leaf_mae_bb + eq_noise_bb` (TBD-spike: the leaf-model error is expected to dominate, so the Tier B veto floor is `max(0.3, 2 x (exploitability_bb + leaf_mae_bb + eq_noise_bb))`), and `label_weight` per 5.1.

`flop_root` returns `None` for a hand that ended preflop or went all-in preflop (zero effective stack): the library requires `effective_stack > 0` (`check_config`), so all-in preflop spots are resolved by showdown equity, never by a postflop solve. Preflop all-ins that are **on the menu** (SB all-in, BB all-in vs a 4-bet) are answered by `node()` (the call/fold decision is in the CFR tree) and `equity_vs_range`. **Raw-line grammar of `translate`:** the tokens of 2.3 with street-total to-amounts, `fold | call | raise:N | allin:N` (preflop `call` by the SB at the root is a limp). A raise whose to-amount is not on the menu (min-raise, odd size) and a shove of any other size are mapped to the nearest menu action by log to-amount ratio (TBD-spike; replaced by the action translation spec's pseudo-harmonic rule once frozen), with the collapse rule of 4.10 applied first (a raise at or above `collapse_allin_pct_stack` is the all-in); `approx = True`, mapping error recorded; the SolverBot then uses `node()` on the translated line. **A limp is not translated:** `translate` raises `OffMenuLimp(line)`, because the limp subtree is not in the 169-class tree (`limp: false`) and its owner is the limp provider of `solverbot_mvp` 6.1 (`action_translation` EC-01 for the fallback column); the oracle never invents a limp strategy. `features/` keeps owning postflop all-in showdown equity.

### 6.6 Stage 0a artifacts of the preflop module (cross-spec resolution v1.3)

Two artifacts that sibling specs consume and that the module must write; both are Stage 0a deliverables with the preflop module itself.

1. **`table.json` writer (`oracle/preflop/export.py::write_table(sol, out_dir) -> pf_run_id`).** Writes `data/preflop/<pf_run_id>/table.json.zst` in exactly the schema of `spot_schema_v1` 9.8 (keys `table_v`, `pf_run_id`, `depth_chips`, `menu_id`, `bet_menu_hash`, `cfr_commit`, `leaf_model`, `iterations`, `exploitability`, `class_order`, `class_combos`, `nodes[]`; arrays as `b64f32`; `class_order` is the 6.1 item 3 grid). Rules: (a) **`pf_run_id` = `"pfcfr_"` + the first 12 hex of the SHA-256 of the table serialised with `CJ` (8.1) with its own `pf_run_id` value set to the empty string**; the stored file carries the derived id, and a verifier blanks it and rehashes (`spot_schema_v1` T26). A re-run with more iterations, another leaf model, another menu or another equity table therefore has a new id. (b) `PreflopSolution.pf_run_id` exposes it and `SolveSummary.pf_run_id` copies it; the `spot_hash` constant of 6.5 is unchanged and independent. (c) `ev_bb` in `table.json` is **gross** (`ev_gross_bb`, fold = 0, D8): the writer converts the net class EVs of 6.2 by adding the node's `ev_baseline` (the invested chips of the acting seat) before serialising; `PreflopNode.ev` in memory stays net. (d) The writer appends the new id to `data/preflop/preflop_runs.json` (a JSON list); the dataset manifest key `preflop_runs` of `spot_schema_v1` 9.8 is read from that list. (e) The file is deterministic given the equity table and `seed` (T16g), so the id is reproducible.
2. **`data/class_rank.json` (`scripts/make_class_tables.py`, deterministic).** Reads the `N[169,169]` and `E[169,169]` tables of 6.1 item 4 and writes `{"class_order":[169 names], "rank_value":[169 floats], "order":[169 class ids, strongest first]}` with `rank_value[h] = sum_k N[h,k] * E[h,k] / sum_k N[h,k]` (all-in equity against a random hand); ties are broken by the smaller class id. `solverbot_mvp` 6.1 (the "top X% of classes" rules, the fixed-frequency provider, the `smoke` preset and the PF-xx templates) reads it; the file records the `equity_sha256` it was built from.

Both artifacts are covered by T33.

## 7. Range handoff to the solver

1. **Preflop -> flop root.** `reach169(line)` gives each seat's probability of reaching the flop with class `c`: the product of its own action probabilities along `line`. Expand to 1,326 by assigning the class value to every combo of the class (`reach_1326[i] = reach169[class_of_combo[i]]`). No per-combo count factor is needed: preflop strategy is class-symmetric and the solver applies card removal itself (`init_hands` drops board-blocked combos; `normalized_weights` handle blockers). Weights are already in [0,1]. **Diagnostic (reported in T17, not a gate):** for each flop, `r_c` = share of class `c`'s combos not blocked by the board, `r_bar` = reach-mass-weighted mean of `r_c`; classes with relative reach mass above 0.5% and `|r_c / r_bar - 1| > 0.05` (TBD-spike) are listed, because the class-level preflop CFR cannot know the board and these classes are over- or under-represented at the flop root by more than the flop solver's own card removal corrects.
2. **Prepare** (section 8.2: zero blocked combos, normalise, and, only when `quant_bits` is set, symmetrise and quantise; the flop-root precompute is unquantised and pruned with `live_prune_below` exactly like live play, default 0, 8.2 rule 6) before sending; `mass` is kept separately. Live play does **not** quantise its solves (`quant_bits = None`), and its cache lookups try the stored quantisation variants (8.2 rule 6).
3. **Street -> street.** After solving a street tree, `carry(session, history_to_next_street_root)` returns `weights(p)` (F14) scattered into 1,326 vectors. The next `solve` takes them as `ranges.*.w1326` with `starting_pot` and `effective_stack` read from the carried `pot_after`/`stacks_after`. In live play the history is the **real** action line; an off-tree real size is first inserted with `add_lines` and the bot's earlier decisions are locked (4.7), so that the villain's reach after the real action comes from a strategy that contains that action and the bot's own reach equals what it played.
4. **Pruning.** Combos whose normalised weight is below `prune_below` (0.002, TBD-spike; 0 for exactness; for live play and the flop-root precompute it is the single parameter `live_prune_below` of `OracleConfig`, default 0.0 until the week-2 table sweeps {0, 0.002, 0.01, 0.03}, applied identically to both so that their vectors and keys agree; the bot's own combo is exempt) are zeroed to shrink `num_hands` and memory; floored combos (`range_mode` `hero`/`floored`) are exempt; the pruned mass is logged in `SolveSummary.quant.pruned_mass` and counted in the acceptance test.
5. **Acceptance test (A-handoff, part of the Stage 0a freeze).** Twenty reference lines:
   - L1-L5, preflop -> flop root: SRP200, 3bp200, 4bp200, SRP100, 3bp100;
   - L6-L10, flop -> turn root on the five solved flop roots of L1-L5 (a sampled flop and the line check-check plus a turn card);
   - L11-L16, six more flop -> turn lines taken from solved `label`-set spots (including a bet/call line and one off-menu inserted size);
   - L17-L20, four turn -> river lines.

   For each seat, the relative error of `mass` between the handed vector and an independent reference is <= 1%. Reference formula: `ref_reach[i] = q_deq_range[i] x prod_t strategy_{a_t}[i]` over **only the seat's own decision nodes** `t` on the line (`q_deq_range` = the dequantised range actually sent; the product uses `query` records), scattered to 1,326 by an independent `combo_index` implementation; mass = sum over the 1,326 vector with board-blocked combos set to 0; for preflop lines the reference is plain numpy on the exported strategy JSON (no shared code with `PreflopSolution.reach169`). Also: per-combo max relative error <= 1e-4 (TBD-spike) on combos with mass above `prune_below`, and elementwise equality of `carry` vs `query.reach` (no scaling). L1-L5 may use committed `PreflopSolution` JSON fixtures until section 6 is built and calibrated; the remaining lines need the solver only.

## 8. Canonical spot hashing and cache

### 8.1 Spot identity

`SpotKey = (street, canonical_board, starting_pot, effective_stack, tree_key, locks_hash, range_oop_vec, range_ip_vec)` plus the `quant_bits` byte of the serialisation (8.3), where the range vectors are the **vectors actually sent** (after board-blocked zeroing, max-normalisation, symmetrisation, range mode, pruning and quantisation, section 8.2, and after the suit permutation of 8.3) and `tree_key` is the label-free tree hash of 4.10. `protocol_major`, `solver_commit` and `patch_id` are **partition keys** (directory level, 8.4), not part of the serialisation. Not in the key (stored as metadata): requested/achieved exploitability, tier, compression flag, threads. `range_mode`, `floor` and the hero hand are stored in `meta.json` only: the floored vector already contains the floor, so two requests that send identical vectors share one entry whatever mode produced them (a `hero` solve whose hero hand was already above the floor is a valid hit for an `exact` request, and the other way round, 8.2 rule 6).

**Locked requests are not cacheable.** `locks_hash` is blake2b-128 of the canonical JSON of the raw locks (histories, hand strings and `rows` in the caller's frame, because locked requests are not canonicalised, D13); no locks = 16 zero bytes. A locked solve gets a `spot_hash` that includes its `locks_hash`, so it is identifiable in logs and reproducible, but it is **never written to and never looked up in the cache** and never enters `index.sqlite`. A fixed 16-byte `locks_hash` cannot be made suit-permutation invariant (lock histories contain `deal:` tokens and hand strings, and `rows` are aligned to `hands`, whose order changes under a permutation), and probe and re-root solves, the locked ones, are live by nature. Consequently a locked solve cannot be served to an unlocked request or the other way round (T7g).

**Canonical JSON** (for `tree_hash`, `tree_key`, `locks_hash`, `request.canon.json`): `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)` on a float-free object (thresholds as integer permille, 4.10); `add_lines` and `remove_lines` sorted lexicographically as token lists; lock lists sorted by history; `max_raises_per_street` and the thresholds are included; `menu_id` is excluded from `tree_key` (a label) and included in `tree_hash` (provenance). Both are blake2b-128 (`H` of 4.10).

### 8.2 Range preparation (client side, before the key is computed)

0. **Zero blocked combos.** Set to 0 every combo that shares a card with the board (a blocked combo must not set the scale or enter the key: if it were the maximum it would change the max-normalisation, and two identical games would hash differently).
1. Max-normalise each range (`w / max(w)`; EV is scale invariant, section 2.5). Empty range -> `E_RANGE_EMPTY` client-side.
2. **Symmetrise, only when `quant_bits` is set.** Let `G` be the group of suit permutations that map the board (flop plus any dealt turn and river) to itself as a set. For every orbit of the 1,326 combos under `G`, compute the mean of `w` over the orbit **once**, in float64, and assign that single value to every member of the orbit. The members are then bit-equal by construction. Without this step, float noise in solver-derived carried ranges (about 1e-7) straddles a quantisation boundary (step 1/65,535 = 1.5e-5 at 16 bits) with probability about 1e-7 / 1.5e-5 = 0.7% per mirrored pair, so over hundreds of mirrored pairs some pair almost always splits and `is_suit_isomorphic` fails, i.e. quantisation alone does not restore chance isomorphism. The distortion is included in `QuantReport.l1_error` (zero for exactly symmetric ranges, about 1e-7 relative for carried ranges). Unquantised requests are not symmetrised (they are the tracker's true game).
3. Apply `range_mode` (4.3 rule 2): `hero` floors one combo (or its `G`-orbit with `orbit_floor`), `floored` floors all non-blocked combos, at `max(w, floor)`. Flooring one hero combo after step 2 breaks the symmetry on purpose (that asymmetry is the cost measured in 9.3); `orbit_floor` keeps it.
4. **Prune, then quantise.** Pruning applies whenever `prune_below > 0`, also when `quant_bits` is `None` (the exact float32 vector with weights below `prune_below` set to 0, floored combos exempt, 7.4); quantisation applies **only when `quant_bits` is set** (turn/river cache and dataset solves, flop dataset solves other than the flop-root precompute): `q = round(w * (2^b - 1))` with `b = 16` for the flop and `b = 8` for turn/river (TBD-spike). Weights with `q < prune_below * (2^b - 1)` become 0 (7.4) **except floored combos**, which get `q = max(q, 1)`; the reported `effective_floor = max(floor, 1/(2^b - 1))`. At 8 bits the least significant bit is 1/255 = 0.0039 > the default floor 0.001, so floored or hero solves use `b = 16` (1/65535 = 1.5e-5) unless the floor is set to >= 0.004.
5. The vector sent to the solver is the **dequantised** `q / (2^b - 1)` (or the exact float32 vector when `quant_bits` is `None`). Every solve therefore corresponds exactly to its key. `SolveSummary.quant` records `bits`, the L1 distortion against the unquantised vector (including step 2) and the pruned mass.
6. **Lookup variants (live `decide` and any cache read).** Quantised cache and dataset solves and unquantised live requests would otherwise never share a key (the key contains the exact vectors and the `quant_bits` byte). A lookup therefore computes the key of the prepared vector under each variant `b` in order, `(None, 16)` for a flop and `(None, 8, 16)` for turn/river, where `None` is the exact vector, and probes the cache for each: for `b` not `None` the vector is symmetrised and quantised exactly as in steps 2 and 4 and the hit is accepted only if the resulting `QuantReport.l1_error <= cache_eps_l1` (`DegradePolicy`, 0.002, TBD-spike), so the served strategy is that of a game within `l1_error` of the true one; the result records `from_cache=True` and `quant=<report>`. **Flop roots need no quantisation to hit:** preflop-derived flop-root vectors assign one value per hand class to every combo of the class, so they are exactly suit-symmetric and bit-identical between the flop-root precompute and the live request; the precompute therefore runs with `quant_bits = None` **and `prune_below = live_prune_below`** (the same value live play uses, 7.4 and `OracleConfig`; default 0.0 until the week-2 sweep {0, 0.002, 0.01, 0.03} records its choice in `docs/spike/oracle_table.md`; a precompute pruned differently from live requests would be a different key that live requests can never hit; the memory saved by pruning against the hit rate is TBD-spike, open question 4) and live `decide` hits it with variant `None` (T7: a live `decide` at a precomputed flop root hits the cache). Turn and river entries come from carried ranges and are quantised, so live requests reach them through the variants `8` and `16`. For `hero` requests the lookup first uses the exact-mode vector (the hero combo unfloored): when the hero combo's weight is already at least `floor` the hero-mode vector is identical to it (same key), otherwise the vectors differ (the hero combo is out of range, which is the case `hero` mode exists for), there is no hit, and the request goes to the live solve.
7. Why quantise at all: the solver only detects suit isomorphism when range weights are **bit-equal** (F13, `is_suit_isomorphic`). Equal `q` give exactly equal dequantised weights once step 2 made the orbit values equal, which restores turn/river chance isomorphism (smaller trees) and raises cache hit rates (the size of both effects is TBD-spike; T6c counts isomorphic river cards).

### 8.3 Suit canonicalisation and the suit frame

1. Precompute `PERM[sigma][1326]` for the 24 suit permutations `sigma` of `(c,d,h,s)`.
2. For each `sigma`: map board cards (`card' = 4 * rank + sigma[suit]`), sort the flop ascending by id, keep the turn and river order; permute both prepared vectors with `PERM[sigma]`; serialise
   `b"HUO1" | street(1) | n_board(1) | board ids | starting_pot i32le | effective_stack i32le | min_bet u32le | tree_key(16) | locks_hash(16) | quant_bits(1; 0 = none) | frame_override(4; all zero = none) | oop vector | ip vector`, each vector being `u16le x1326` (b = 16), `u8 x1326` (b = 8) or `f32le x1326` (unquantised).
3. Pick the lexicographically smallest serialisation (first such `sigma` for ties). `spot_hash = blake2b(serialisation, digest_size=16).hexdigest()`; store `sigma*`. (This is the oracle cache frame. `spot_schema_v1` has its own row frame and `solve_hash`; row writers permute between frames with its 5.5.)
4. **The suit frame of a request (D13).** For every **unlocked** request the client sends the worker the *canonical-frame* spot: board permuted by `sigma*` (flop sorted), both vectors gathered with `PERM[sigma*]`, the hero hand string permuted, `walk.root_history` tokens and `walk.deals` cards permuted (`deal:X` tokens re-suited), and every later `query`/`carry` history likewise. The worker never sees caller suits for those requests. `SolveHandle.sigma = sigma*` and **every public client method translates in and out**: `node`, `nodes`, `carry`, `ensure_session`, `decide`, `probe`, walk dumps, `GameIndex.hands` and `combo_index`, `CarriedRanges.board_after` take and return the caller's suits (hand strings and tokens permuted by `sigma*`/`sigma*^-1`; 1,326 vectors scattered with `combo_index`, gathered with `PERM[sigma*^-1]`, gathered to the caller-frame `hands` order; any combo of the request missing from the stored `hands` is an error, none is expected because the key includes the vectors). **Locked requests** (non-empty `locks` or `locks_path`) are sent in the caller's frame, `sigma = identity`, and are not cached (8.1). Cache-writing solves are always unlocked and therefore issued in the canonical frame, so stored nodes are canonical-frame by construction. If two permutations give identical bytes they are automorphisms of the spot; either mapping is valid.
5. With suit-symmetric ranges (any preflop-derived flop root) the key depends only on the board's suit isomorphism class: exactly **1,755** distinct flops over the 22,100 (test T6). T6a (hash invariance under the 24 permutations) is stated for unlocked spots only.

Turn and river spots carry solver-derived ranges, so exact hits are expected to be rare outside replays and regression suites (TBD-spike measures the hit rate); the cache's main value is flop roots, node-level label dumps and reproducibility.

### 8.4 On-disk layout and rules

```
{ORACLE_CACHE}/                         default E:\projects\holdem-llm-bot\data\oracle_cache  (gitignored)
  v1/                                    protocol major
    {solver_commit[:12]}-{patch_id}/
      index.sqlite                       (WAL) spots(spot_hash PK, street, board_canon, starting_pot, effective_stack,
                                              menu_id, tree_key, tree_hash, quant_bits, tier, status,
                                              best_expl_pot, iterations, wall_ms, peak_ws_bytes, size_bytes,
                                              max_memory_bytes, time_limit_ms, compression, pinned INTEGER DEFAULT 0,
                                              created_at, last_access)
      spots/{hh}/{spot_hash}/            hh = first 2 hex chars
        meta.json                        SpotKey fields, range_mode, floor, hero, sigma*, SolveSummary, walks[], client version, hostname, git hash
        request.canon.json               the exact canonical request (reproducibility)
        nodes.{walk_hash}.bin            concatenated per-node zstd frames (level 3), canonical suits, 4.6 binary arrays
        nodes.{walk_hash}.idx.jsonl      line 0 = header {hands, combo_index, sigma_star, summary, walk_spec}; then one
                                         {"h": history_hash, "off": byte offset, "len": frame length, "street", "kind"} per node and per carry line (`kind` is `decision` or `carry`)
```

`status in {ok, failed_memory, failed_timeout, failed_config, failed_numeric}`. `history_hash` = blake2b-64 of the canonical JSON of the history in canonical suits; `walk_hash` = blake2b-64 of the canonical `WalkSpec` without `out_path`. Per-node frames make a single node readable without decompressing the file (compression is done by the Python client with the `zstandard` package after the worker wrote a plain `.jsonl`; the worker never links `zstd`, 8.5).

Rules:

1. **One writer.** Only the client process writes the cache; workers never touch it (the worker writes the plain walk to `runs/oracle/tmp/`, the client converts and moves it). Evaluators in other processes open the cache read-only.
2. **Atomic publish on Windows.** Write to `spots/{hh}/.tmp-{pid}-{uuid}/`; `os.rename` it to `spots/{hh}/{spot_hash}` only if the final path does not exist. If it exists with worse accuracy: rename the old directory to `.old-{uuid}`, rename the new one in, then delete the old one; on `PermissionError` (an open handle) retry up to 5 times over 1 s (TBD-spike), then keep the old entry and drop the new one. On startup remove `.tmp-*` and `.old-*` directories older than 1 h. SQLite uses WAL with `timeout=30`.
3. **Worker status -> cache status.** `converged` -> `ok`; `time_limit` / `max_iterations` with `exploitability_pot <= accept_pot` -> `ok` (`best_expl_pot` stored); otherwise `failed_timeout`; `E_MEMORY_BUDGET`, `E_TREE_TOO_LARGE`, or `E_WORKER_DEAD` during `solve` -> `failed_memory`; `E_CONFIG` -> `failed_config`; second `E_NUMERIC` -> `failed_numeric`; `cancelled` is not cached, and locked solves are never cached (8.1).
4. **Negative cache.** A failed entry blocks an identical retry. It is retried when the new request has a larger `max_memory_bytes`, a larger `time_limit_ms`, `compression` switched false -> true, or a different commit or patch (a different partition). Changed trees or ranges have different keys anyway.
5. **Lookup.** A hit (exact `spot_hash`, or one of the lookup variants of 8.2 rule 6 for `decide`) with `best_expl_pot <= requested` returns without solving; a hit with worse accuracy is re-solved and replaces the entry only if better. For `decide`, a hit additionally needs the requested node: its `history_hash` must be in a `nodes.*.idx.jsonl` of that spot; otherwise fall through to a live solve (which may add a new walk to the entry).
6. **Eviction.** LRU by `last_access` above `cache_max_gb` (default 200, TBD-spike); entries with `pinned = 1` (referenced by a frozen held-out set) are never evicted.

**Size budget (arithmetic, TBD-spike for the inputs).** One flop spot, default walk fields, about `H = 1000` hands per seat and `n_a = 4` actions per node: strategy `u16` = 4 x 1000 x 2 = 8,000 B; `action_ev_net` `i16` = 8,000 B; `combos` `f32` for both seats = 2 x 1000 x 4 = 8,000 B; `reach` likewise 8,000 B; total 32,000 B raw per node (about 43 KB as base64 in the protocol). The client decodes the base64 and stores the binary arrays; zstd keeps about 0.6-0.8 of them (inputs TBD-spike), i.e. 0.6 x 32,000 = 19.2 KB to 0.8 x 32,000 = 25.6 KB per node. At `max_nodes = 1000` that is 19-26 MB per spot, so the 3-5k sampled spots of the plan cost 3,000 x 19.2 MB = 58 GB to 5,000 x 25.6 MB = 128 GB, inside the 200 GB cap. `max_nodes = 2000` would give 115-256 GB and can exceed it. Equity (`u16`, 2 seats x 1000 x 2 B = 4,000 B) is stored at street roots only; `carry` lines (R3) add two `f32` 1,326-vectors (10.6 KB) per street-ending line. The first draft stored `reach` and `combos` as binary16 (8 KB less per node); that is gone because binary16 underflows (4.1 item 4). A layout with `f32` `strategy`, `action_ev`, `reach`, `combos` and `ev` per node (14,000 values = 56 KB raw) and 2,000 nodes would be about 112 MB per spot and does not fit either; that is why the default dump uses the quantised label set and `max_nodes = 1000`.

### 8.5 Optional game persistence (disabled in v1)

`save_data_to_file(&game, memo, path, Some(level))` (needs the `zstd` feature) after `set_target_storage_mode(BoardState::Flop|Turn)` stores only the nodes up to that street; `load_data_from_file(path, Some(max_memory_bytes))` refuses oversized files. `file.rs` is compiled only with the `bincode` feature, and the crate's `bincode = 2.0.0-rc.3` requirement does not build against current bincode (spike README), so **`game.bin.zst` does not exist in v1** and `E_NO_SESSION` is recovered only by re-solving (section 5.3 hit-with-no-session rule). It becomes available when spike task S-bincode shows a pinned build (committed `Cargo.lock` at `bincode =2.0.0-rc.3`, or a `[patch]`). A game loaded with storage mode `Flop` cannot `play` a turn card (`interpreter.rs`: "Storage mode is not compatible"). If enabled later: persist turn and river games only; for flops persist node dumps (TBD-spike by disk size).

## 9. Accuracy and time targets, and the measurement protocol

### 9.1 Accuracy tiers

The tier values (target, iteration cap, time limits) are the table in section 5.4. Provenance of the targets: `live` and `label` = plan "<= 1% pot"; `hi` = "2x accuracy" for Stage 3 mined re-solves; `ref` = oracle-vs-oracle noise floor and calibration reference; `fast` = `solverbot_mvp` presets; `gate` = `eval_variance`'s cheapest acceptable preset. The turn/river limits and the flop `label` limit are provisional values derived from the Stage 0a measurements (section 1.1); the rest are TBD-spike.

### 9.2 Time and memory targets (provisional from the spike where marked, TBD-spike otherwise)

| Item | Flop | Turn | River | Basis |
|---|---|---|---|---|
| p50 / p95 **wall** time (`wall_ms`, end-to-end incl. build and alloc), `live` tier, 200bb | **not attempted at 200bb** (D14): measured 263.9 s and 416.4 s (solved boards) and 3 of 5 not converged at 481 s; the gate p95 <= 30 s stays the entry condition for `flop_live_enabled` (100bb, `m1r`, 3-bet pots) | measured 0.3-0.7 s wall (200bb SRP, `m1t`, 0.5% pot, approximate ranges); provisional gate p95 <= 2 s (TBD-spike: real ranges, `m1` cap 2, hero-mode cost) | measured about 0.1 s wall; provisional gate p95 <= 1 s | `RESULTS.md` (section 1.1). `solve_ms` is reported next to `wall_ms`, never instead of it |
| p50 / p95 wall time, `label` tier | measured only for 2 boards at 0.5% pot (264-416 s) and 1 board at 1% (584 s); 54 solved flops in 9.3 job F give the table | 0.1-0.7 s measured at 0.5% | about 0.1 s measured | sets spots/day and dataset size |
| Peak working set and peak pagefile (compression on / off) | gate: working set <= 30 GiB. mem16 estimate 6.15-22.25 GiB (median 17.24); peak RSS measured equal to the estimate within 0.02 GiB once storage is touched (ratio 1.00), so the gate is checkable from `memory_usage()` | tens of MB | tens of MB | `RESULTS.md`; plan fallback rule |
| `memory_usage()` estimate vs peak working set ratio; node-count bound vs actual node count | ratio 1.00 measured on 3 solved flops; the bound ratio is TBD-spike | | | calibrates the guards of 4.3 rule 7 |
| Iterations to `live` target | TBD-spike | | | sets `max_iterations` |
| `prune_ms` of the cap by pruning at 200bb `m1` | TBD-spike | | | decides patch vs pruning (4.3 rule 4) |
| Flop re-solve after a cache hit (`live`) | off at 200bb (D14); TBD-spike for the enabled configurations | | | section 5.3 hit-with-no-session rule |
| `m1` (cap 2) memory and flop solve time | **unmeasured**; between `m1t` (21.5 GiB, 264-584 s) and `m1r` (2.3 GiB, 46-233 s) | | | first run of the next spike batch (9.3 item 9) |
| Per-node EV error vs `ref` solve at `label` tier | p95 `abs(dEV)` <= 2 x `solver_tolerance_bb` (k = 2) | | | validates the veto rule X = max(0.3 bb, 2x tolerance); measured in 9.3 step 7; test T22 |

### 9.3 Measurement protocol (what the spike must do)

1. **Boards.** 24 flops: the 20 in `FLOPS` of `oracle/spike/run_spike.py` plus these four: `9h6h2c` (mid two-tone), `JhTh9c` (two-tone connected broadway), `AhJh4c` (ace-high two-tone), `8c7d5h` (mid connected rainbow). Together they cover the strata K72r (`Ks7h2d`), paired 883 (`8h8s3d`), monotone J95ss (`Jc9c5c`), two-tone connected (`Ts9s8c`, `JhTh9c`), ace-high dry A83r (`Ah8s3c`), low connected 654 (`6d5s4h`), broadway KQJ (`KhQhJd`) and mid two-tone 962tt (`9h6h2c`), each at least once. Turn and river measurements use **dealt cards and real ranges**, not filler cards: for each solved flop take `carry` after a realistic line (flop check-check, and bet 75% / call) and deal turn cards sampled from `possible_cards()` stratified (blank, flush-completing, straight-completing, pairing, overcard); then the same for rivers. At least 20 spots per street in the primary cell. The **secondary subset** is six flops: `Ks7h2d`, `Jc9c5c`, `8h8s3d`, `Ts9s8c`, `Ah8s3c`, `6d5s4h`, and their turn/river descendants; flop secondary cells use the three of them whose 32-bit tree fits 30 GiB (`Jc9c5c`, `8h8s3d`, `Ts9s8c`; `Ks7h2d`, `Ah8s3c` and `6d5s4h` need 42.52, 41.95 and 43.82 GiB uncompressed).
2. **Design.** The full factorial is pot {SRP, 3bp} 2 x depth {200, 100} 2 x menu/cap variant {`m1` cap 1, `m1` cap 2, `m1` cap 3, `m1s`, `m1t`, `m1r`} 6 x `range_mode` {exact, hero, floored} 3 x compression {off, on} 2 x street 3 = 432 cells, times 20 boards = 8,640 solves; it cannot fit a 2-week spike (flop solves alone at the measured 340 s median would take 8,640 / 3 x 340 s = 272 h). The design is fractional and split in two jobs by cost:
   - **Job T (turn and river, expected well under 1 h, per-run cap 120 s so at most 240 x 120 s = 8 h):** primary cell P0 = SRP, 200bb, `m1` cap 2, `range_mode exact`, tier `label` targets, compression {off, on}: n >= 20 per (street, compression) = 2 streets x 2 x 20 = 80 solves. Secondary cells, one factor changed at a time from P0 with compression off, n >= 6 each: 10 factors (pot type `3bp`; depth `100bb`; menu `m1s`; menu `m1t`; menu `m1r`; cap 1; cap 3; `range_mode hero`; `range_mode floored`; `hero` with `orbit_floor`) x 2 streets x 6 = 120 solves. Plus 12 `ref` runs (6 boards per street), the thread sweep {4, 8, 16} on 3 boards per street (3 x 3 x 2 = 18 runs) and the reproducibility pairs (5 spots x 2 runs = 10). Total 80 + 120 + 12 + 18 + 10 = 240 solves.
   - **Job F (flop, overnight, serial: a flop tree takes up to 22 GiB, so one at a time; per-run cap 900 s, `ref` 3,600 s):** P0 flop with compression on: n >= 20 (first 20 boards, one solve each). Compression-off arm: a build-only memory measurement (`build`, 211 ms) of all 24 boards, and a solved run on each board whose 32-bit estimate fits 30 GiB (10 of the 20 known boards fit; the 4 new boards decide the rest); the others are recorded as **`E_MEMORY_BUDGET` with their `memory_usage()` estimate, a legal outcome of this arm**, exactly as the spike recorded them. Secondary flop cells (the 10 factors, restricted to n = 3 flops each, reported as median and max only because p95 of n = 3 is not defined; a cell whose tree exceeds the budget, for example `floored` at 200bb, records `E_MEMORY_BUDGET` and its estimate): 30 solves. `ref` flop runs (uncompressed, 4 boards: `Jc9c5c`, `Ts9s8c`, `8h8s3d`, `KhQhJd`, the boards whose 32-bit tree fits). **Wall estimate:** 20 + 10 + 30 = 60 flop solves at the measured 340 s median = 20,400 s = 5.7 h; if every one hits the 900 s cap, 60 x 900 s = 54,000 s = 15 h; plus 4 `ref` runs at up to 3,600 s = 4 h. So Job F is an overnight job (median-based 5.7 h plus `ref`; the cap-based upper bound 19 h is the schedule, two nights); there is no thread sweep on flops (a 4-thread flop would take about 4x longer).
   - **A run that reaches the cap before the target is censored:** the record keeps `censored:true`, `time_to_target:null` and the exploitability at the cap; p95 treats censored runs as +infinity (so a cell with more than 5% censored runs reports `p95 = ">cap"`). Several 200bb flops are expected to be censored at the 0.5% target (3 of 5 were at 481 s), so the flop cells report the 1% (`label`) target first.
   - Ranges for the spike come from `ranges/spike_*.txt` until the preflop module exists, then from `FlopRoot`.
3. **Per run record** (JSONL): git hashes, commit, `patch_id`, config hash, board, street, pot type, depth, menu, raise cap and cap mechanism, `range_mode`, `orbit_floor`, compression, tier, threads, `num_hands`, `est_bytes_f32/i16`, `build_ms`, `alloc_ms`, `lock_ms`, `solve_ms`, `values_ms`, `finalize_ms`, `extract_ms` (walk), `max_step_ms`, `max_expl_pass_ms`, `prune_ms`, `wall_ms`, iterations, trace (with `expl_pass_ms`), final exploitability (chips and pot), `censored`, peak working set and peak pagefile (client-side, 50 ms polling plus final `peak_wset`/`peak_pagefile`), status or error code (`E_MEMORY_BUDGET` carries the estimate), exit code. Time-to-target is reported both as wall time and as solve-only time.
4. **Statistics.** p50 and p95 by nearest-rank (`ceil(0.95 n)`-th order statistic; with n = 24 that is the 23rd) and the max, per cell, for cells with n >= 20; smaller cells report median and max. Report n, the number of censored runs and the number of `E_MEMORY_BUDGET` outcomes.
5. **Environment control.** Plugged in, balanced-or-high power plan, nothing else heavy running, first solve per process discarded as warm-up, thread sweep {4, 8, 16} on 3 boards per street (turn and river only) to choose between 1 x 16 and 2 x 8 workers.
6. **Compression check and reference runs.** `ref` uncompressed ground truth on 6 boards for each of turn and river and on the 4 flop boards of Job F (16 runs in all); compare compressed and uncompressed `label` solves on those boards: max and mean absolute per-combo EV difference (bb), mean L1 strategy difference at street roots, exploitability. Compression is adopted for a street only if p95 EV difference <= 0.25 x veto floor (0.3 bb) (TBD-spike); the flop default is compressed regardless of this check because the uncompressed tree does not fit for half of the boards (D14), so the check there is the accuracy cost of a forced choice, not a decision.
7. **EV-tolerance check (decides `k`).** For 12 spots compare per-node action EVs of a `label` solve with a `ref` solve over a `walk` sample, restricted to hero-hand actions whose node reach mass is at least 1% of the walk root (TBD-spike); report the distribution of `|dEV|` against `solver_tolerance_bb`; derive the multiple `k` with p95 `|dEV| <= k * tolerance`. The spec assumes `k <= 2`. **Fallback rule:** if `k > 2` at the `live` tier, the Tier B veto floor becomes `max(0.3 bb, k_measured x solver_tolerance_bb)`, recorded in `oracle_table.md` and copied into `SolverResult.veto_threshold_bb`. Turn and river spots first (fast); flop spots only on boards that fit.
8. **Reproducibility.** Solve 5 turn/river spots twice, same inputs and threads; report max `|dEV|` and strategy L1 (multi-threaded floating point may not be bit-exact; tolerance TBD-spike).
9. **Extra spike tasks.** S-bincode (can section 8.5 be built); cap mechanism (patch vs pruning, `prune_ms`); **the first flop run of `m1` with cap 2 (the unmeasured menu) and of `m1` with caps 1 and 3**, so the `m1t`/`m1r` bracket of section 1.1 is replaced by data; node-count bound calibration; estimate-versus-peak-working-set ratio; Job Object memory-limit test on Windows (`debug_alloc` beyond the limit dies within 10 s); isomorphic-river-card count with and without symmetrisation and quantisation, and the cost of `hero` with and without `orbit_floor`; flop re-solve latency after a cache hit; `mes_ev` after locking without iterations (T21); the preflop all-in equity table at 2^22 samples versus exhaustive cells (6.1 item 4).
10. **`docs/spike/oracle_table.md` has three writers and one file (cross-spec resolution v1.3).** Section 1 (this spec, written by the oracle owner: Job T and Job F, the tables and the decision outputs below) owns the run-record JSONL schema of item 3; section 2 (the flop-policy matrix of `solverbot_mvp` 6.5: options 2, 3 and 4 at 3% / 2% / 1% over 20 flops, per-run cap 120 s, produced by the SolverBot owner) and section 3 (`action_translation` S-FLOP-INS: flop insertion at 200bb and 100bb on 10 boards, produced by the action-translation owner) append their rows **using the same record schema**. A run stopped at the SolverBot's 120 s cap is recorded `censored:true` and is +infinity in p95 (item 2 rule). All three are due before week 3. **Decision outputs** (section 1): `flop_live_enabled` per depth/menu, live-flop vs overnight precompute (already decided for 200bb `m1t`), 200bb vs 100bb for the first full pass, the `max_raises_per_street` default and mechanism, `m1` vs `m1s` vs `m1r`, worker layout, `max_iterations`, `check_every`, quantisation bits, `prune_below` (= `live_prune_below`, sweep {0, 0.002, 0.01, 0.03}), `floor`, `orbit_floor`, `k`, spots/day for the dataset size.
11. **Rules from the plan.** If flop p95 wall > 30 s at the `live` tier or peak working set > 30 GiB at 200bb, apply in order: compression on (**the default since D14**); `m1s`; lower raise cap; `m1r`; 100bb; overnight precompute of the 1,755 flops for the two most common pot types with live solving from the turn (**triggered at 200bb**). A full 1,755-flop pass is 1,755 x 264 s = 129 h at the fastest measured flop and 1,755 x 340 s = 166 h at the median, per pot type, i.e. 5.4 to 6.9 days of continuous machine time each, so only a subset of flops can be precomputed and the hit rate for uniformly random flops is `N / 1755` (reported, TBD-spike; flops can be ranked by orbit weight to raise it).

## 10. Failure modes and what the caller does

Every error response is `{"type":"response","id":..,"ok":false,"op":..,"error":{"code","message","detail"}}` (4.1 item 3); `detail` has exactly the keys listed per code (the schema `oracle/protocol.schema.json` and the fixtures follow this table).

| Code | Trigger / detection | `detail` keys | Worker behaviour | Caller policy |
|---|---|---|---|---|
| `E_BAD_REQUEST` | invalid JSON, unknown op/field (including `x_fake`), weights outside [0,1], bad token syntax, thresholds that are not multiples of 0.001, hero hand colliding with the board, `b64i16` dump requested above 327 bb, both `history` and `histories` | `field`, `reason` | `ok:false`, session untouched (step a of 4.3 rule 7) | Bug: raise `OracleProtocolError`; never retried |
| `E_PROTOCOL` | client-side: line over 64 MiB, broken framing, non-UTF-8 | `reason`, `bytes` | n/a | Recycle the worker; raise |
| `E_CONFIG` | `Err(String)` from builders: flop/turn/river duplicates or out of range, `initial_state` mismatch, `Effective stack must be positive`, `Starting pot must be positive`, `Invalid bet size` | `library_message` | `ok:false`, `session_dropped:true` | Bug or impossible spot: raise; if `effective_stack == 0` the caller should not have called (use showdown equity) |
| `E_RANGE_EMPTY` / `E_NO_VALID_DEAL` | `OOP/IP range is empty`; `Valid card assignment does not exist` (ranges all blocked by the board or each other) | `seat` (empty range) or `library_message` | `ok:false` | Spot has probability zero: skip, log, never label; the range tracker must not produce it in live play |
| `E_HERO_NOT_IN_RANGE` | the hero hand is absent from `game.hands[seat]`, board-blocked, or has `combos == 0` at the queried node | `reason` (`not_in_hands`, `zero_reach_at_node`, `board_blocked`), `seat`, `hand`, `history` | `ok:false`; **never** a projection with EV 0 (F3) | Re-solve with `range_mode:"hero"` and hero-path locks (4.7). If it persists the hand is impossible on this line: skip. Never label or reward such a hand with EV 0 |
| `E_NODE_UNREACHABLE` | the opponent's total `combos` at the queried node is 0 (the real line is outside the equilibrium path) | `history`, `actor_combos_before` (opponent's combo mass at the node before the last action) | `ok:false` | **Live path (`ensure_session`, `decide`): villain lock and re-solve, `approx_range`, never nearest-node mapping (4.7 item 6, D5).** A caller that queries a held session directly (P-mode, probe) applies its own rule (`solverbot_mvp` 6.3 step 4 `zero_freq`) |
| `E_TREE_INVALID` | `Invalid terminal is found in action tree`; `invalid_terminals()` non-empty after `add_lines`/`remove_lines`/pruning; `add_line` precondition failure; a `remove_lines` target that is absent from the tree (4.3 rule 5: never skipped) | `reason` (`invalid_terminals`, `add_line`, `remove_line`; an absent removal target is `remove_line`), `line` | `ok:false`, `session_dropped:true` | Fix the menu edit. For a human off-tree size the caller maps the action itself (`solverbot_mvp` 6.3 step 3: all-in when `to >= stack - 1`, else mapped) and logs; `decide` raises `OracleConfigError` |
| `E_TREE_TOO_LARGE` | node-count bound x `size_of::<PostFlopNode>()` > effective `max_arena_bytes` (4.3 rule 7e), or the library's `Too many nodes` (`Err` from `init_root`, `base.rs` L530; listed here and only here) | `bound_nodes` (`[n_flop, n_turn, n_river]` of rule 7e), `bound_bytes`, `max_arena_bytes`, `library_message` (when from the library) | `ok:false`, **before `with_config`** for the bound check: nothing allocated; `session_dropped:true` | Ladder steps 4 to 6 (compression does not change the node count) |
| `E_MEMORY_BUDGET` | `memory_usage()` (compressed or uncompressed per request) > effective `max_memory_bytes`, checked after `with_config`; client-side admission timeout (5.3) | `estimate_bytes`, `misc_bytes`, `max_memory_bytes`, `compression` | `ok:false`; the node arena and tables (`misc_bytes`) were already allocated by `with_config` and are freed before the reply; only the four storage vectors were skipped; `session_dropped:true`. The library's `"Memory usage exceeds maximum size"` is a panic in `allocate_memory` (`base.rs` L333), not an `Err`, and is unreachable behind this pre-flight (it needs more than `isize::MAX` bytes); if it ever occurs it is `E_PANIC` | Ladder step 3 (retry with `compression:true`) then step 4 onward. Data generation records `failed_memory` in the negative cache and moves on |
| `E_WORKER_DEAD` | pipe closed, exit code != 0, Job Object commit-limit abort (`vec![0; n]` failure, F6, section 3), or no response within the hang timeout (section 3 item 4) | `exit_code`, `reason` (`pipe_closed`, `exit`, `job_limit`, `hang_timeout`), `stderr_tail` | process gone | Recycle the worker; if it died during `solve`, treat as `E_MEMORY_BUDGET` for that config (negative cache); never auto-retry the identical request |
| `status = time_limit` (ok:true) | wall clock reached `time_limit_ms` (polled every iteration) | n/a | finalised; result valid with its achieved exploitability | Accept if `exploitability_pot <= accept_pot` (default 2x target, TBD-spike); else continue down the ladder |
| `status = max_iterations` (ok:true) | target not reached | n/a | same | same rule |
| `status = cancelled` | `cancel` received | n/a | finalised | Caller decides; not cached as `ok` unless it meets the tier |
| `E_NO_SESSION` | `query/carry/walk` with unknown or evicted `session` | `session` | `ok:false` (`drop` never raises it) | Re-run `solve`. A cache hit gives the stored nodes but no live session (8.5: no `game.bin.zst` in v1), so the hit-with-no-session rule of 5.3 applies |
| `E_HISTORY` | token not available at that node, `deal:` card not in `possible_cards()`, history passes a terminal node | `history`, `index` (of the failing token), `token`, `legal` (tokens at that node) | `ok:false` | Action-translation bug or off-tree action: `ensure_session` inserts the size (`add_lines` re-solve); log |
| `E_LOCK` | one of the reasons below (4.3 rule 8) | `reason` (`bad_node`, `unknown_hand`, `zero_row`, `bad_token`, `bad_length`), `index` (of the lock), `history`, `hand`/`token` when relevant | `ok:false` (before the drop for `bad_length`, after it for the others) | Bug in the caller; `unknown_hand` on re-root locks means the new solve pruned a combo: re-solve with `prune_below = 0` |
| `E_PANIC` | `catch_unwind` caught a library panic (F7). The misuse panics the library has (`Game is already solved`, `Memory is not allocated`, invalid action index) are unreachable through the protocol (T12); any `E_PANIC` is a worker bug or an environment failure | `message` | `ok:false` with the panic message, then the worker exits after the reply | Recycle the worker; one retry on a fresh worker with identical input, otherwise treat as `E_CONFIG` |
| `E_NUMERIC` | worker: any non-finite value before serialising (4.1 item 5). Client: exploitability < 0 beyond float noise, strategy rows of valid hands not summing to 1 +/- 1e-3, `ev_gross` range averages not summing to `starting_pot` +/- 1e-3 x pot at the root (the `1e-3` tolerances are TBD-spike) | `where` (`worker`, `client_check`), `field`, `value` | `ok:false` / n/a | Discard result, re-solve once on a fresh worker; second failure = `failed_numeric`, escalate to a human |
| `E_PROTOCOL_VERSION` | `hello` mismatch (protocol, commit or `patch_id`) | `expected`, `got` | n/a | Rebuild the worker or the client |

**Degradation ladder** inside `OracleClient.decide` (5.3; stops at the first success; each step is logged with the reason and the resulting `SolverResult.approx / approx_range / degraded / status` and sets `SolveSummary.ladder_step`):

| Step | What | Accepted when | Flags |
|---|---|---|---|
| 0 | Held handle `prev` that contains the node | node found | not degraded |
| 1 | Cache hit (exact key or a lookup variant of 8.2 rule 6) meeting the tier **and containing the requested node** (8.4 rule 5) | hit with `best_expl_pot <= requested`, `l1_error <= cache_eps_l1` | not degraded; `from_cache` |
| 2 | Live solve at the requested tier within its `time_limit_ms` (off for a 200bb flop, D14) | `converged`, or `time_limit` / `max_iterations` with `exploitability_pot <= accept_pot` | not degraded (but see D12 and `gate_ok`) |
| 3 | Re-solve with `compression:true` and `time_limit_ms x extend_factor` (default 2, TBD-spike); skipped when the first solve was already compressed | `exploitability_pot <= accept_pot` | **degraded** (the step number alone makes it so, D12) |
| 4 | Re-solve with the reduced menu (`m1s`) at tier `reduced_tier` | as step 2 | **degraded and `approx`** because the tree no longer matches the displayed `[LEGAL]`; the caller maps the result back with `map_tokens(from_menu, to_menu, node_actions, token) -> (token, mapping_error_chips)`: the identity when the token exists at the same node of the target menu (all `m1s` sizes are `m1` sizes), otherwise the nearest legal amount by the action translation spec's pseudo-harmonic rule (nearest amount in log space until that spec is frozen, TBD-spike) |
| 5 | Nearest cached spot, flop only: same pot type, menu id and depth, board-class distance <= `max_board_distance`, hand strings re-suited by the suit bijection that best matches the two boards, pseudo-harmonic action mapping | exists | **degraded and `approx`** |
| 6 | `OracleUnavailable` | n/a | n/a |

*Board class* of a flop = the tuple `(paired, suitedness, high_bucket, connected)` with `paired` in {true, false}; `suitedness` in {rainbow, two-tone, monotone}; `high_bucket` the highest card in {A, K, QJ, T9, 8-}; `connected` = (highest rank - lowest rank <= 4). The distance is the Hamming distance of the tuples; ties are broken by the smaller sum of absolute rank differences of the two boards sorted descending, then by `spot_hash`. Candidates come from the cache index (`board_canon`, `menu_id`, pot type in `meta.json`).

**What happens after each failed step:**

| Outcome | Next |
|---|---|
| step 0 node missing | step 1 |
| step 1 miss, node absent from the stored dumps, or `l1_error` too large | step 2 |
| step 2 `time_limit` / `max_iterations` above `accept_pot` | step 3 (step 4 if the solve was already compressed) |
| step 2 `E_MEMORY_BUDGET` | step 3 (step 4 if already compressed) |
| step 2 `E_TREE_TOO_LARGE` | step 4 |
| step 2 `E_WORKER_DEAD` or `E_PANIC` | recycle, then step 4 (the config is negative-cached; the identical request is never retried) |
| step 2 `E_NUMERIC` | one retry of step 2 on a fresh worker, then step 4 |
| step 2 `E_NODE_UNREACHABLE`, `E_HERO_NOT_IN_RANGE`, `E_HISTORY` | handled **inside** step 2 (villain lock, hero mode with path locks, insertion); a persisting `E_HERO_NOT_IN_RANGE` raises `HeroNotInRange`, a persisting `E_TREE_INVALID` raises `OracleConfigError` (not ladder events) |
| step 3 failure | step 4 |
| step 4 failure | step 5 on the flop, step 6 on turn and river |
| step 5 no candidate | step 6 |
| flop at 200bb with `flop_live_enabled == False` | steps 2 to 4 are skipped: a cache miss goes to step 5, then step 6 |
| remaining budget below `min_step_ms` at any point | straight to step 5 (flop) or step 6 |

**What the oracle guarantees and what it does not.** Results of steps 3 to 6, `approx` and `approx_range` results, and results with `exploitability_pot > accept_factor x target` carry `degraded = True` and are never labels, rewards or eval-gate samples (D12); eval gates additionally require `exploitability_pot <= target` (`gate_ok`). The dataset writer, reward code and eval harness reject degraded results by this flag (T19). Degraded results are **playable**: Tier B/C may play the action. At step 6 the oracle only raises `OracleUnavailable` and counts it toward `oracle_unavailable_rate`, reported with every eval. What the agent plays then is fixed by the **single outage ladder** of cross-spec resolution v1.3 (this spec is not its owner; the owner is the agent/tiers spec, see the README gap list): **Tier C** follows the SolverBot rungs 0-3 of `solverbot_mvp` 6.6, rung 3 being the equity-versus-pot-odds heuristic (check if free, else call if equity exceeds pot odds, else fold). **Tier B** uses the best oracle result available under the ladder above (degraded results are playable); on `OracleUnavailable` it plays the same rung-3 heuristic, **not the LLM action**: pass-through to the LLM is forbidden because shared decision 6 does not authorise it. The decision logs `solver_audit.live_check` status `timeout` or `error`, `reasoning.fallback_policy = 'heuristic'`, `fallback_reason = 'oracle_unavailable'` and a derived `oracle_unavailable` flag; such decisions are excluded from Tier B claims and gates, `oracle_unavailable_rate` is reported with every eval and a gate fails above 1% (TBD-spike). **Tier A** has no oracle: retry once with a new seed, then check-or-fold.

## 11. Acceptance tests (automatable)

Run by `pytest oracle/tests` (needs `hu-oracle.exe` built). Two pytest markers split the suite by cost: **`fast`** (CI; must finish in under 5 minutes in total; uses `FakeOracle`, river and turn roots, preflight guards and the preflop module) and **`slow`** (nightly or spike-gated; needs flop solves, which take 4 to 17 minutes each at 200bb, section 1.1). Where a check exists in both forms the table says which street each form uses. `(fake)` tests run the same assertions against `FakeOracle`.

### 11.1 FakeOracle

A fixture-driven server of the same protocol in `oracle/fake.py`; fixtures in `oracle/tests/fixtures/*.json`. Supported ops: `hello`, `build`, `solve`, `query` (including `histories`), `carry`, `drop`, `shutdown` (no `walk`, `probe`, `cancel`). Fixtures: `river_nodelock.json` (the T3 river spot, AA/QQ vs KK, with exact answers and a 3-node tree: root, after `allin:10`, after `check`), `river_mixed.json` (a hand-built node with a 3-action mix and EVs, for T13/T18), `turn_chance.json` (a chance node with 2 deal options, for `carry` and `E_HISTORY`), `degenerate.json` (a hand with `combos == 0`, for `E_HERO_NOT_IN_RANGE`). Each fixture lists its expected arrays.

**Controls and fixture selection.** Every request may carry one extra object `x_fake`, which the real worker rejects with `E_BAD_REQUEST` and `FakeOracle` consumes:

```json
"x_fake": {"fixture": "river_nodelock", "fail": "E_MEMORY_BUDGET", "fail_next": {"op": "query", "code": "E_HISTORY"},
           "latency_ms": 250, "status_override": "time_limit", "exploitability_pot_override": 0.04}
```

`fixture` selects the fixture file for a `solve` or `build`; when absent, the request's `spot_hash` is looked up in `oracle/tests/fixtures/manifest.json` (`{"<spot_hash>": "<fixture name>"}`), and no match is `E_BAD_REQUEST` with `reason:"no_fixture"`. `fail` makes this request fail with that code (with the `detail` keys of section 10); `fail_next` arms the next call of the named op; `latency_ms` delays the reply; `status_override` and `exploitability_pot_override` set the summary (T18/T19). All controls apply to the one request that carries them, so other specs' contract tests need no side channel.

### 11.2 Tests

| ID | Suite | Check |
|---|---|---|
| T1 | fast (fake) | `hello` returns protocol 1, the pinned commit `9d1509f...` and a `patch_id`; a mismatched stub is rejected. Malformed JSON, unknown op, unknown field and `x_fake` sent to the real worker give `E_BAD_REQUEST` without killing the worker. `oracle/tests/gen_fixtures.py` regenerates, byte for byte, one request and one response fixture per op, the walk `header`, `node` and `carry` lines and one error response per code of section 10 into `oracle/tests/fixtures/protocol/`; none contains a `[...]` or `<b64>` placeholder; every fixture validates against `oracle/protocol.schema.json`, including the `detail` keys per code. Every request dataclass of 5.2 round-trips `to_json`/`from_json` to an equal object. A fake worker returning a NaN gives `E_NUMERIC`. |
| T2 | fast | Reproduces `examples/basic.rs` from the wire format (a turn spot). Request: board `Td9d6hQc`, `starting_pot 200`, `effective_stack 900`, OOP range `66+,A8s+,A5s-A4s,AJo+,K9s+,KQo,QTs+,JTs,96s+,85s+,75s+,65s,54s`, IP range `QQ-22,AQs-A2s,ATo+,K5s+,KJo+,Q8s+,J8s+,T7s+,96s+,86s+,75s+,64s+,53s+`; `tree`: flop, turn and river both seats `{bet:"60%,e,a", raise:"2.5x"}`, `turn_donk:null`, `river_donk:"50%"`, `add_allin_threshold:1.5`, `force_allin_threshold:0.15`, `merging_threshold:0.1`, `max_raises_per_street:-1`, `menu_id:"custom"`. Result: root actions `["check","bet:120","bet:216","allin:900"]`; after `bet:120`: `["fold","call","raise:300"]`; IP `num_hands == 250`; `strategy` length `3 * 250`; the strategy of `KsJs` after `bet:120` has fold = 0 and sums to 1 within 1e-6; first OOP hands (printed) `5c4c, Ac4c, 5d4d, Ad4d, 5h4h, Ah4h, 5s4s, As4s, 6c5c, 7c5c`. |
| T3 | fast | Reproduces `examples/node_locking.rs`. Tree: board `2s3h4d6c7c`, `starting_pot 20`, `effective_stack 10`, river both seats `{bet:"a", raise:""}`, all thresholds 0, `max_raises_per_street:-1`, `menu_id:"custom"`; OOP `AsAh,QsQh`, IP `KsKh`. IP locked 25% fold / 75% call after `allin:10`: OOP QQ check >= 0.999 (+/- 1e-3) and AA all-in >= 0.999; with 50/50: both bet. Partial lock (`starting_pot 10`, `effective_stack 10`, OOP `AsAh,QsQh,JsJh`, root lock JJ 0.8 check / 0.2 all-in): JJ frequencies equal the lock within 1e-3, QQ 0.7 / 0.3, AA all-in 1.0. `locked:true` in the summary and exploitability <= 1e-3. **T3b (turn):** flop `2s3h4s`, turn `6h`, river undealt, same ranges, pot 20, stack 10 (clubs and diamonds appear in neither the ranges, the flop nor the turn, so they are isomorphic river suits): lock IP 25/75 at `["deal:7c","allin:10"]`; after solving, OOP's river strategy at `["deal:7c"]` and at the isomorphic `["deal:7d"]` both give QQ check and AA all-in within 1e-3. |
| T4 | fast | EV convention: the `all_check_all_range` setup (`Range::ones` both, flop `Td9d6h`, pot 60, stack 970, no bets): range-averaged `ev_gross` of each player = 30 +/- 1e-4 and equity = 0.5 +/- 1e-5; on any solved spot the two range-averaged root `ev_gross` values sum to `starting_pot` within 1e-3 x pot; `ev_net` of `fold` equals `-ev_baseline` (and `ev_gross(fold) = 0`). **T4b:** in the T2 spot at `["bet:120"]` the actor (IP) has `ev_baseline = 100` (`starting_pot/2 + 0`), the bettor 220, `ev_net(fold) = -100`, and `ev_baseline` equals `starting_pot/2 + total_bet_amount()` at 20 random nodes of a solved spot. |
| T5 | fast | `combo_index(lo,hi)` equals the position in `itertools.combinations(range(52),2)` for all 1,326 pairs; `0 -> "2d2c"`, `1325 -> "AsAh"`, `AcTc -> 1151`, `AhQd -> 1279`; `hands` strings of a solve round-trip to the same indices and are sorted by `(low_id, high_id)`. The worker reimplements the formula because `card_pair_to_index` and `index_to_card_pair` are `pub(crate)` (section 1); this test and a `Range::get_hands_weights` round trip (a range with 1,326 distinct weights read back through the library) are what verify it. |
| T6 | fast | Canonicalisation. (a) For 200 random **unlocked** spots and all 24 suit permutations the `spot_hash` is identical. (b) Mapping a stored response back through `sigma*^-1` matches a direct solve of the permuted spot on river spots solved at the `ref` tier on both sides: `max abs(dEV) <= k x solver_tolerance_bb` with `k = 4` (TBD-spike); plus a `threads = 1` variant (a dedicated worker) with `abs(dEV) <= 1e-3 x pot` (TBD-spike). (c) Isomorphic river cards and symmetrisation: take a symmetric-range turn spot and inject 1e-7 noise into both vectors; after step 2 of 8.2 (symmetrisation) and 16-bit quantisation `len(deal_options) - len(actions)` at the river chance node equals the count of the noise-free spot (> 0); with quantisation but **without** step 2 the count is smaller in at least one of 20 noisy vectors (the step matters; TBD-spike); unquantised with one weight perturbed by 1e-7 the difference is 0 (F13). (d) Enumerating all 22,100 flops with a class-level (suit-symmetric) range produces exactly 1,755 distinct hashes whose orbit sizes sum to 22,100. |
| T7 | fast (+ slow for a flop-root entry) | Cache: write -> read round trip yields identical arrays (including after `sigma*` mapping); a hit with worse accuracy triggers a re-solve; a corrupted `meta.json` and a `.tmp-*` directory older than 1 h (mtime set by the test) are ignored and cleaned at startup; negative-cache entries block identical retries but not requests with larger `max_memory_bytes`, larger `time_limit_ms` or `compression` false -> true; a `decide` for a node absent from every `nodes.*.idx.jsonl` falls through to a live solve; replacing an entry while a second process holds a file open keeps the old entry (rename retry) and never leaves a half-written entry; `pinned` entries survive eviction. **(f) Live hits (8.2 rule 6):** precompute a spot with `quant_bits = None` (a flop-root-style exactly symmetric range; a turn-rooted analogue in the fast suite) and run a live `decide` at that root with `range_mode:"hero"` and the hero combo in range: it is a cache hit (`from_cache`); precompute a turn spot with `quant_bits = 8` and run a live `decide` on the same ranges: a hit through variant 8 with `l1_error <= cache_eps_l1` recorded in `quant`, and a miss when `cache_eps_l1` is set below the measured `l1_error`. **(g) Locked solves:** a locked solve is never written to `index.sqlite`, is never served to an unlocked request with the same vectors, and an unlocked entry is never served to a locked request. |
| T8 | fast / slow | Range handoff: the A-handoff test of section 7.5 passes (mass within 1%, per-combo 1e-4, `carry` equals `query.reach`). Fast: L1-L5 (fixtures) and L17-L20 (turn -> river), plus the surrogates L6'-L10' (the five flop -> turn line shapes re-run as turn -> river on turn-rooted spots at the `fast` tier). Slow: L6-L16 (they need solved flop roots). |
| T9 | fast | Scale invariance: solving a river spot with one range multiplied by 0.37 changes per-hand EV by <= 1e-3 x pot and exploitability pot-fraction by <= 1e-4 (both TBD-spike). Quantised vs exact: for 10 river spots the quantisation report (`l1_error`, `pruned_mass`) bounds the measured EV difference: `max |ev_net(quantised) - ev_net(exact)| <= 2 x l1_error x max|ev_net|`, with `max|ev_net|` the largest absolute net EV (chips) over valid hands at the node (the factor 2 is TBD-spike); live `decide` sends `quant_bits = None`. |
| T10 | fast | Memory guards. (a) A request whose node-count bound exceeds `max_arena_bytes` returns `E_TREE_TOO_LARGE` with peak working set < 200 MB (TBD-spike). (b) A request whose `memory_usage()` exceeds `max_memory_bytes` (a 200bb flop with `max_memory_bytes` set to 1 GiB; the pre-flight needs only build, 211 ms) returns `E_MEMORY_BUDGET` with peak working set <= `detail.misc_bytes` + 500 MB (TBD-spike), `session_dropped:true`, and the previous session is already dropped; a `compression:true` retry of a borderline tree is accepted when it fits. (c) `debug_alloc` beyond the Job Object commit limit ends in `E_WORKER_DEAD` within 10 s and the next request is served by a recycled worker. (d) A request that fails validation (step a of 4.3 rule 7: bad token, weights outside [0,1], `bad_length` lock) leaves the held session queryable. |
| T11 | fast / slow | Time limit and cancel. (a) River spot (build < 500 ms), `time_limit_ms = 500`: `status` is `time_limit` or `converged`, `exploitability_chips` finite, `query` works, and `wall_ms <= max(500, build_ms + alloc_ms + lock_ms) + max_step_ms + 2 x max_expl_pass_ms + values_ms + finalize_ms + extract_ms + slack_ms` (all read from the response, 4.3 rule 7). (b) *Slow:* flop tree whose build+alloc exceed 500 ms: returns with `iterations` 0 or small, valid, same bound with the first term `build_ms + alloc_ms + lock_ms`. (c) `cancel` during a solve yields `cancelled` within one step + one exploitability pass + finalize; `cancel` of a finished id returns `cancelled:false`. (d) A run that exits by `max_iterations` with final exploitability <= target reports `converged`. |
| T12 | fast | Panic containment and error hygiene: `query` after `drop`, `walk` with an unknown session, `carry` before any solve, and `query` with an invalid history return structured errors (`E_NO_SESSION`, `E_NO_SESSION`, `E_NO_SESSION`, `E_HISTORY`) without killing the worker; `debug_panic` returns `E_PANIC` and the next request is served by a recycled worker. (A second `solve` is not an error: it replaces the session, 4.3 rule 7b; the library's `Game is already solved` panic is unreachable through the protocol.) |
| T13 | fast (fake) | Node validity: for every walked node, `strategy` rows of valid hands sum to 1 +/- 1e-3, there are no NaN/inf anywhere, hands with `combos == 0` never produce a `hero` projection (`E_HERO_NOT_IN_RANGE`). `draw_action`: property test over 1,000 random mixes (including zero-frequency actions at the end) and a `u` grid including `0` and `1 - 2^-53`: the returned token's cumulative interval contains `u`, a token with `freq == 0` is never returned, `u = 0` returns the first positive-frequency action, `u = 1 - 2^-53` the last positive-frequency one. `draw_action` is the **Tier C selector only**, so the dataset builder does not consume its vectors. Two vector files: `tests/fixtures/draw_vectors_continuous.json` (the `u` grid above over float mixes, consumed by the SolverBot's Tier C test) and `tests/fixtures/draw_vectors_grid.json` (integer-grid vectors: random `mix_pct` summing to 100 with zero entries, `k` in 0..99, expected `pick(mix_pct, k)`; consumed by the dataset builder's label test and the Tier B replacement test; includes `k = 0`, `k = 99`, `mix_pct` with a trailing 0 and a leading 0). `SolverResult.mix_pct` equals `data/derive.py::quantise_mix(freq, 100)` on 1,000 random `freq` vectors. |
| T14 | fast | Exploitability trace: monotone-ish decrease (the trace's minimum over the last 5 checks <= first check / 4, TBD-spike, on a spot that converged); `status:"converged"` iff the final value <= target; `solve_ms <= wall_ms` and `expl_pass_ms` present in every row. |
| T15 | fast (turn root) / slow (flop root) | Walk: a solve with `max_nodes = 1000` (and one with 2,000) writes a JSONL of at most that many decision nodes in <= `WALK_TIME_S` seconds (a placeholder constant in `oracle/tests/config.toml`; the check is `xfail` until the spike sets it); each record parses; `history` tokens replay through `query` to identical arrays for 20 random nodes; per-street counts are within 5 percentage points (absolute) of the street's share of `max_nodes` unless the street is exhausted; **walking the same session twice with the same `seed` produces byte-identical files** (separate solves of the same spot are not bit-reproducible with several threads, open question 6, so they are not compared); every record has `p_node`, `deal_weight`, `path_deal_weight`; `deal_weight`s at each chance node sum to 1 +/- 0.1; with a `deals` allowlist the walk contains exactly the allowlisted runouts and the weights are `null`; the stored size is <= the 8.4 budget per node (TBD-spike); `truncated` and `truncated_reason` are set when truncated. **`max_nodes: null`:** a walk of a turn root restricted by a `deals` allowlist covers every decision node of the allowlisted runouts that passes `min_reach_mass`, has `truncated_reason == null` (or `"min_reach_mass"` only when that limit pruned a node), applies no street quota, and its node count equals an independent traversal count. |
| T16 | fast | Preflop module: (a) class tables have counts 6/4/12 and sum 1,326; anchors `AA=0, KK=14, AKs=1, AKo=13, KQs=15, KQo=27, 32s=155, 32o=167, 22=168`; `sum N = 1,624,350`, `N[AA,AA]=6`, `N[AA,KK]=36`; (b) `E[h,k] + E[k,h] = 1` to 1e-12 (by construction) and 10 cells match `hu-equity --exhaustive --cell h,k` (exact enumeration over all boards and disjoint combo pairs, up to 247M evaluations per cell, a Rust tool; budget 10 cells in under 5 minutes, TBD-spike) within 3 standard errors; the test prints the SE-to-bb figure `eq_noise_bb = 2 x depth_chips x 0.5 / sqrt(samples) / 100` (0.098 bb at 200bb and 2^22 samples); (b2) regenerating the table with a second seed changes the solved class EVs by at most `eq_noise_bb` (the bound of 6.1 item 4 is conservative, TBD-spike); (c) with `R = 1` the flop-reached leaf equals `P * E[h,k] - P/2`; (d) the generic `cfr_plus(tree, leaves)` core that the preflop module uses reaches exploitability < 1e-3 on a Kuhn-poker tree; (e) average-strategy exploitability on the real tree <= target, computed by an **independent** numpy best-response implementation sharing no code with the solver; (f) 169->1326 expansion preserves mass: `sum(reach_1326) == sum(reach169 * combos_per_class)`; (g) deterministic given the equity table and seed; (h) `PreflopSolution.node` returns a `SolverResult` with `ev_net(fold) = -invested`, `sum_a freq x ev_net` equal to the class EV at the node within 1e-6, and the range-averaged root EVs of both seats summing to 0 within 1e-3 bb; (i) `translate` maps a min-raise and an odd-size shove to defined menu lines with `approx = True`, raises `OffMenuLimp` for a limp, and applies the collapse rule: at `depth_bb = 100` a 4-bet to 4,500 (45% of the 10,000-chip stack, above 40%) becomes `allin`, while 900 and 2,100 stay raises. |
| T17 | slow | Calibration: held-out-flop prediction error of per-class net EV (section 6.4) <= TBD-spike bb; successive leaf versions change aggregate open/3-bet/fold-to-3-bet frequencies by < 1 pp at the stopping iteration; the dropped fraction is reported and < 10% (TBD-spike); the blocker diagnostic of 7.1 runs on the calibration flops and its flagged-class list is written to the report. |
| T18 | fast (fake) | Result types, built with `SolverResult.from_node(summary, node, hero_hand, ...)`. `should_override` is False for an in-support action within threshold, True for a zero-frequency action (leg 1 of D11), True for an action losing more than `max(0.3, 2 x tolerance)` bb (leg 2), True for a token not in the legal list; there is no override for a low-but-positive frequency; `ev_loss_bb` raises `UnknownActionToken`; `in_support` and `draw_action` agree for every token (an action returned by `draw_action` is never overridden for frequency). `label_weight` vectors: `0.003 -> 1.0`, `0.005 -> 1.0`, `0.01 -> 0.5`, `0.02 -> 0.25`, `0.05 -> 0.1`, `0.06 -> None`; non-increasing on a fine grid and strictly decreasing on (0.005, 0.05]; preflop rule of 5.1. `purify_min_freq = 0.02` zeroes and renormalises and is stored on the result. `SolverResult.from_node` on a hand with `combos == 0` raises `HeroNotInRange`; `NodeStrategy.action_ev_net` on a chance or terminal node raises `NotADecisionNode`. `solver_tolerance_bb` of a preflop summary equals `exploitability_bb + leaf_mae_bb + eq_noise_bb`. |
| T19 | fast (fake) | Degradation ladder: with a stub that fails each step in turn (`x_fake.fail`), `decide` returns the documented step per the tables of section 10, sets `ladder_step`, `approx`, `approx_range` and `degraded` as specified (steps 3-6 degraded; step 2 degraded only when `exploitability_pot > accept_factor x target`), logs one reason per step, and the dataset writer, reward function and eval gate each reject a `degraded` result; a step-2 result at 1.5x target is not degraded but has `gate_ok == False`, one at the target has `gate_ok == True`; `map_tokens(m1s -> m1)` is the identity for tokens existing at the same node and reports a mapping error otherwise; the total budget is respected (a stub with latency 10 s per step at `total_budget_ms = 15 000` makes at most two steps run); a flop at 200bb with `flop_live_enabled == False` skips steps 2-4; step 5 picks the candidate with the smallest board-class distance; step 6 raises `OracleUnavailable` and increments `oracle_unavailable_rate`. |
| T20 | spike | Spike deliverable check: `docs/spike/oracle_table.md` exists and has p50, p95, max, n, the censored count and the `E_MEMORY_BUDGET` count for every cell of section 9.3 step 2 with n >= 20 (every Job T primary cell: turn and river x compression off/on; the flop primary cell with compression on), n >= 6 for every Job T secondary cell, and for the flop cell with compression off **n >= 20 recorded outcomes, each a solved run or an `E_MEMORY_BUDGET` with its `memory_usage()` estimate** (solved runs are expected for about half of the boards); the Job F secondary cells (n = 3) report median and max; plus `k`, the cap mechanism decision and the section 9.3 item 10 decision outputs. |
| T21 | fast | Probe: on the T3 river spot lock IP's only hand (`KsKh`) to "check after check, call after all-in": `mes_ev_chips[oop] == 5.0 +/- 0.01` in chips (AA all-in is +20, QQ check is -10, range average `(20 - 10) / 2 = 5`, with `starting_pot/2 = 10` already subtracted by `compute_mes_ev`) with method `"mes"` (`max_iterations = 0`) and with method `"converge"`; in the converged run OOP AA all-in = 1 and QQ check = 1 within 1e-3 (the per-node best-response actions). On the oracle's own unlocked equilibrium the probe gain is <= the reported residual exploitability + 1e-3 bb. A probe on a flop root raises `OracleSpotError`; a river subgame over `probe_max_nodes` raises `ProbeTooLarge`; the lock set of a 300-node policy goes through `locks_path`. Confirms `eval_variance` T10 / question 5 (TBD-spike if `mes` after locking needs iterations). |
| T22 | fast | EV tolerance: the spike's `k` (9.3 step 7) is recorded in `oracle_table.md`; the veto floor in `SolverResult.veto_threshold_bb` is `max(0.3, max(2, k) x tolerance)`; if `k > 2` the report says so explicitly. |
| T23 | fast / slow | Hero rules, re-root locks and villain locks. (a) `exact`-mode query of a hero hand with zero weight raises `E_HERO_NOT_IN_RANGE` and never returns EV 0. (b) `hero` mode with the same hand returns finite `ev_net`, with `max - min` across actions > 0 and frequencies summing to 1. (c) An LLM-deviation line: hero hand whose equilibrium frequency of its earlier same-street action is exactly 0, hero-path lock => positive reach and finite EVs at the later node. (d) Re-root lock: after an off-menu `add_lines` re-solve with the bot's earlier node locked to the previous session's strategy, the bot's reach at the human's node equals the original session's reach within 1e-4 per combo; without the locks the test reports `reroot_l1 > 0` (so the lock is shown to matter); run on river and turn roots in the fast suite, on a flop root in the slow suite. (e) At 8 bits a floored combo keeps `q >= 1` (`effective_floor = 1/255`). (f) **Villain lock:** the human plays an off-menu size to which the equilibrium gives frequency 0 (a river overbet of a size the villain never uses): `decide` returns a result with finite EVs at the node after the real action, `approx_range == True`, `range_assumption == "unchanged"`, `degraded == True`, positive total opponent `combos` there, and no nearest-node mapping was used (the tokens of the returned node contain the real size). |
| T24 | fast | Process management: a worker that writes 10 MB to stderr during a solve does not block; a response line over 64 MiB gives `E_PROTOCOL`; stdout is read in binary (a response containing `\r\n` inside a JSON string round-trips); killing the client closes the Job Object and leaves no worker process. |
| T25 | fast | **Suit frame (D13).** Solve a turn spot (cache off, `use_cache=False`) and each of its 24 suit-permuted copies (board, ranges, hero hand permuted): for every copy `node(history, hero_hand)` and `carry(history)` agree with the first after translating back to the first copy's suits, within `k x solver_tolerance_bb` (`k = 4`, TBD-spike), including the nodes after an isomorphic `deal:` token (`deal:7c` against `deal:7d`) and the hero projection; every unlocked request was sent in the canonical frame (`spot_effective.board` of the response equals `sigma*(board)` with the flop sorted). For a **locked** spot the worker receives the caller's suits (sigma = identity): its 24 permuted copies are solved each in their own frame and agree after manual permutation within the same tolerance. `GameIndex.hands`, `CarriedRanges.board_after` and walk dump headers are in the caller's suits. |
| T26 | fast | Sibling-spec ops. `build` returns root actions equal to the actions of the `solve` that follows, the same `memory` estimates, and leaves no session (`query` afterwards is `E_NO_SESSION`); a `build` over `max_memory_bytes` is `E_MEMORY_BUDGET`. `query` with `histories` returns entries equal to the single-history queries, and a failing history is an error object that does not fail the others. `walk` with `carry_records:true` emits `carry` lines whose `reach` equals the `carry` op at the same history, `board_after` is `null` and they are not counted in `max_nodes`. A walk with `equity_at:"all"` has `equity` in every node line; `encoding` `f32` overrides decode correctly; a deeper-than-327-bb dump needs `action_ev_net:"f32"`. |
| T27 | fast | **P-mode versus L-mode (`action_translation` AT-12).** For 10 river and turn spots with a human off-menu size: the strategy and EV at the node after the real action obtained by P-mode (narrowed ranges from recorded factors, pruned path, plain `solve`) and by L-mode (`ensure_session` with `add_lines` and re-root locks) agree within `k x solver_tolerance_bb` per combo (`k = 4`, TBD-spike) wherever the opponent's reach is positive; a flop-root variant is slow. **Line grammar (4.3 rule 5, `action_translation` D18):** `remove_lines` entries ending in `fold`, `check` and `call` are accepted; an absent `remove_lines` target returns `E_TREE_INVALID` with `detail.reason = "remove_line"` and the line (never skipped); an `add_lines` target that already exists is skipped and listed in `tree_notes.skipped_lines`; a request with a `remove_lines` entry whose target lies below an `add_lines` line (only valid because every `add_lines` entry is applied first) succeeds; the cap pruning fallback keeps every `add_lines` action and prefix. |
| T28 | fast (fake) | Client pool and admission: two threads on two fake workers get no cross-talk of responses; with `ram_budget_bytes` smaller than two estimates a second flop-class solve blocks until the first handle is released and then proceeds (`admission_wait_ms` respected, else `E_MEMORY_BUDGET`); with `evict_policy="lru"` a third solve drops the least recently used handle (`valid == False`, later `node()` raises `E_NO_SESSION`), with `"refuse"` it raises; `cancel` from a third thread ends a running solve; `close()` leaves no worker process. |
| T29 | fast | Menus and hashes: `menus.json` validates against the schema, contains `m1`, `m1s`, `m1r`, `m1t`; the `m1` entry gives `H(entry) = 6318193ecfbd55c837bf544fe75aa766` (`bet_menu_hash` `6318193ecfbd`), `tree_hash = a1d29410a96233972a76453499ad3a3b` and `tree_key = a248a6097f4ff3702cb90c2949653407`, the same values `spot_schema_v1` T18 computes from the same file; a one-chip change of any size changes all three; `m1t` has `max_raises_per_street == -1` and no `a` tokens; `m1r` differs from `m1` only in `raise`; thresholds that are not multiples of 0.001 are rejected. |
| T30 | fast | **Min-bet normalisation (4.3 rule 14; `action_translation` MV-2, MV-9, MV-10).** Limped-pot flop (`starting_pot 200`, `min_bet 100`, menu `m1`): the first-bet node loses `bet:66` and gains `bet:100` (`tree_notes.min_bet_applied >= 1`); a first-bet node with a size already at or above 100 is untouched; an all-in below `min_bet` (stack 80) is never removed or moved; with `min_bet >= max_amount` no `Bet(min_bet)` is added; the added bet is not re-run through `force_allin_threshold`; `min_bet` is part of the HUO1 serialisation (changing it changes `spot_hash`, not `bet_menu_hash`). |
| T31 | fast | **`frame_override` (4.3 rule 13).** Solve a turn spot with and without a non-zero override: `node`, `carry` and the walk of the overridden solve agree with the plain solve after the composed mapping within `k x solver_tolerance_bb` (`k = 4`, TBD-spike); the override bypasses the cache (nothing is written, no hit is served, `use_cache=True` with a non-zero override raises `OracleConfigError`); the 4-byte field changes `spot_hash`; `SolveSummary.frame_override` echoes it; the worker request contains no `frame_override` key. |
| T32 | fast (fake) | **`cache_node` (5.3).** On a stored spot `cache_node` returns the node strategy, is repeatable (ten calls, identical arrays, no session created, the worker's session unchanged), returns `None` for an absent node and for an absent spot, never starts a solve (a stub that fails on `solve` is never called), and a later `decide()` on the same spot still obeys the hit-with-no-session rule. |
| T33 | fast | **Preflop artifacts (6.6).** `write_table` output validates against `spot_schema_v1` 9.8 and T26 there; blanking `pf_run_id` and rehashing with `CJ` reproduces the stored id; two runs with the same equity table and seed give the same id; `table.json` `ev_bb` equals `ev_net_bb + invested_bb` (fold = 0); `preflop_runs.json` lists the id; `scripts/make_class_tables.py` is byte-deterministic, `AA` is `order[0]`, `rank_value` matches `sum_k N E / sum_k N` to 1e-12 and the anchors of 6.1 item 3 hold. `PreflopSolution.actions` at `S = 3,000`, `1,000` and `150` returns the lists of 6.1 item 2 (the collapse rule of 4.10). |

## 12. Open questions

1. `max_raises_per_street` default (1, 2 or 3) and mechanism (patch vs pruning, `prune_ms`); whether capped trees keep all terminals valid at every node (F10, F12, F16). `m1` with cap 2 has no measurement at all (section 1.1).
2. When does section 8.5 persistence become available (spike S-bincode), and is it worth the disk for flops, or do we only keep node dumps plus the hit-with-no-session re-solve?
3. Off-tree human sizes. Decided in this version: P-mode through plain `solve` is primary, L-mode (`ensure_session`) is the reference, and a zero-reach real action gets a villain lock under the "range unchanged" assumption (4.7). Still open: (a) latency of the pruned P-mode flop insertion at 200bb (unmeasured; the SolverBot's flop policy owns the decision); (b) **closed in v1.3:** "range unchanged" (human factor 1.0 on valid combos, `range_collapsed`, `approx_range`, degraded) is the one rule for both P-mode and L-mode; the `eps_floor = 0.02` narrowing remains only as a spike A/B arm that would need an exploitability measurement to become a default; (c) a node-rooted unsafe re-solve (faster, not safe, not offered).
4. Quantisation bits, `prune_below`, `cache_eps_l1` and the size of the isomorphism gain for turn/river keys: hit rate versus EV error (T6c, T7f, T9).
5. Preflop sizes for 3-bet and 4-bet (900 and 2,100 are placeholders; they are hashed into every `m1` entry, and exports built from 875/1925 sizes must use their own menu id, 4.10), whether SB limp is added to the preflop tree (affects 169-class reach; v1 raises `OffMenuLimp` and the limp provider owns it), and a `preflop_resolve` for off-menu preflop actions (not in v1, `action_translation` 8.5).
6. Is multi-threaded solving reproducible enough for exact regression tests, or do tests use tolerance bands (T6b has both variants; T15 compares walks of one session only)?
7. Is a per-class realisation factor `R_p(h)` expressive enough, or must it depend on features (suitedness, connectivity, board texture buckets)? Decided by the held-out error in T17.
8. Does `k = 2` hold (`|dEV| <= 2 x solver_tolerance_bb` at p95) at the `live` tier? If not, the veto floor changes per 9.3 step 7 (T22) and the agent spec must follow.
9. Worker layout: 1 x 16 threads versus 2 x 8 for data generation; RAM split with the GPU server (47 GB total, `ram_budget_bytes` 36,000 MiB); the 1.25 Job Object factor.
10. Licence handling if the repo or a build is published: `hu-oracle` and the `max-raises` patch are AGPL-3.0-or-later; confirm the Python client stays a separate process and licence text ships with binaries.
11. `floor` value and `hero` vs `hero + orbit_floor` vs `floored` cost: measured in the matrix; does `floor = 0.001` give stable hero EVs, or must it be larger (an EV of a floored hand is a counterfactual value and does not depend on the hand's own weight, but the opponent's response to the tiny extra weight is negligible only if `floor` is small)? And how much of the monotone/paired/two-tone isomorphism does a plain `hero` floor lose (4.3 rule 2)?
12. `purify_min_freq`: keep 0 (no frequency veto, PLAN 4.5) or set 0.005-0.02 after the spike measures strategy dust? Owned jointly with `solverbot_mvp` 7. A non-zero value moves labels off the raw solver mix (D11).
13. Does `compute_mes_ev` after locking really need no iterations (T21)? Source reading says the best-response pass applies locks; confirm.
14. Flop precompute scope at 200bb: which flops (by orbit weight), which pot types, how many of the 1,755 per pot type fit the machine time (129-166 h each for a full pass, 9.3 item 11), and whether `m1r` precompute (46-233 s) is an acceptable stand-in for the SolverBot's flop (it changes the displayed `[LEGAL]` tree, so it is `approx`).
15. (Preflop source: the own CFR+ of section 6 is the `m1` source; GTOpen Preflop Lab exports use their own menu id, 4.10.) `docs/STATUS.md` records that the owner redirected solver work to the GPU on 2026-10-16 evening (GTOpen, `third_party/GTOpen`, `oracle/gtopen_client.py`, `oracle/precompute.py`; no LICENSE file in that repo, so it is not yet a safe dependency, `docs/gtopen-licence-request.md`), and `docs/spike/RESULTS.md` section 3 holds its numbers (trimmed menus `var_H`/`var_I`: 9-29 s per 200bb flop on the RTX 5070 Ti, 16 GB VRAM cap, a different tree from `m1`/`m1t`). This spec is the **CPU `postflop-solver` oracle only**, as fixed by the shared decisions; section 1.1 deliberately uses only the CPU numbers (sections 1-2 of `RESULTS.md`). A GPU flop backend would have to implement the same protocol (4), would register its own menu ids in `menus.json` (`var_H` is not `m1`), and would change D14 and the `live`/`label` flop rows of 5.4 (flop `live` becomes feasible if the p95 <= 30 s gate passes with the licence question settled). STATUS also records that the preflop ranges now come from GTOpen's Preflop Lab, with this spec's 169-class CFR+ (section 6) as a validation task; the interface of 6.5 is unchanged either way. None of this is assumed here; the owner decides, and the addendum is a separate change.
16. **Closed in v1.3.** EV convention: two named quantities, `ev_net_bb` (API, audit tables, Tier B check, eval) and `ev_gross_bb` (the only EV printed or stored in rows, two decimals); D8 and 5.1 rule 2 state the split and the sibling rows of the section 13 mismatch table are updated. Remaining owner task: `prompt_template_v1` and `spot_schema_v1` use two-decimal printing (their own edits).

## 13. Revision log

### v1.3 cross-spec resolution (2026-10-17)

Applied from the cross-spec review of the eight Stage 0a specs (`docs/specs/README.md` lists the full set of resolutions):

- **EV convention (D8, 5.1 rule 2, section 12 question 16, mismatch rows):** `ev_net_bb` for this API, audit tables, the Tier B check and eval; `ev_gross_bb` is the only EV printed or stored in a row, with two decimals.
- **Selection (5.1, T13):** `draw_action(u)` is the Tier C selector only; `SolverResult.mix_pct` and `pick(mix_pct, k)` carry the integer grid of LLM-tier labels and the Tier B replacement; `quantise_mix` is the single producer (`spot_schema_v1` 6.1); T13 has a continuous and an integer-grid vector file. `veto_threshold_bb` uses `K_TOL`.
- **Tree editing (4.3 rules 4, 5, 7(d), section 10, T27):** `remove_lines` accepts any action token last; order is every `add_lines` entry, then every `remove_lines` entry, then (fallback) cap pruning, `invalid_terminals()`, min-bet normalisation; an absent removal target is `E_TREE_INVALID` (`remove_line`); the cap wording is the (cap+1)-th raise = (cap+2)-th aggressive action counting the opening bet.
- **New contract items:** `spot.min_bet` and the min-bet normalisation (4.3 rule 14, T30); client-level `control.frame_override` (4.3 rule 13, T31); `OracleClient.cache_node` (5.3, T32); `walk.max_nodes = null` (4.6); `query` field `action_ev_net` (4.5); `live_prune_below` (5.2, 7.4, 8.2); HUO1 serialisation gains `min_bet` and `frame_override`.
- **Preflop (4.10, 6.1, 6.6, T33):** the 40% percent rule is the only preflop collapse rule; the `table.json` writer, `pf_run_id`, `preflop_runs.json` and `data/class_rank.json` are Stage 0a deliverables; GTOpen-derived 875/1925 ranges use their own menu id and never feed `m1`.
- **Process:** R5 and R6 rejected for v1 (4.11); outage ladder owner named (section 10); controls outside `decide()` are explicit (5.3); `oracle_table.md` has three sections with one record schema (9.3 item 10); one zero-mass rule for P-mode and L-mode (4.7 item 6).

### v1.2 verification pass (2026-10-17)

Every issue of the two v1.2 reviews (2 blockers, 19 major in total, and the minors) was checked against the text and found applied. Verified by recomputation: the combo-index anchors (0, 1325, `AcTc` 1151, `AhQd` 1279) against `itertools.combinations`; the golden hashes of T29 (`H(entry)`, `tree_hash`, `tree_key`) from the `m1` entry of 4.10; the byte figures of 4.3 rule 12 (42.52 GiB = 45,655,502,356 B, 21.53 GiB = 23,117,661,471 B, 30 GiB = 32,212,254,720 B; the spike prints GiB, `report.py` divides by `2**30`); the 4.4 trace and wall arithmetic; the 6.1 equity-noise figures (65,536 samples = 0.78 bb, 2^22 = 0.098 bb at 200bb); the 8.4 size budget; the 9.3 solve counts (240 in Job T, 60 flop solves in Job F, 432 x 20 = 8,640) and times (272 h, 5.7 h, 15 h, 129 h, 166 h). Corrections made:

- **Debug ops** now have request and response shapes (4.2), so T1's one-fixture-per-op rule covers them.
- **4.6 walk `node` example**: pot, stacks and baselines contradicted its own history (`check`, `bet:825`); now `pot 2075`, `stacks.ip 18550`, `ev_baseline.ip 1450`, with the arithmetic stated.
- **Prune and quantise** (7.2, 8.2 steps 4 and 6, `SpotSpec.prune_below`): 7.2 said cache solves are quantised, which contradicted the unquantised flop-root precompute of 8.2 rule 6; pruning is now stated to apply with `quant_bits=None` too, and the flop-root precompute runs with the same `prune_below` as live play (`live_prune_below`, default 0, v1.3), because a pruned vector is a different key that a live request with a different value cannot hit.
- **Open question 15** was stale (`RESULTS.md` now has GPU numbers in section 3); it now states what the GPU results are, that this spec is the CPU oracle only, and what a GPU backend would change.
- 9.3 item 1 quotes the three uncompressed flop sizes at the table's precision (42.52, 41.95, 43.82 GiB).

### v1.1 -> v1.2 (2026-10-16)

Applied from the third and fourth reviews and from the measured spike results:

- **Spike facts folded in** (section 1.1, D14, 5.4, 9.2, 9.3): measured memory, time and RSS table; compression on by default for flop solves; live flop solving off at 200bb; turn/river `live` limits 5 s; `label` flop limit 900 s; `m1t` is the uncapped spike menu and `m1`/cap 2 is marked unmeasured; the 9.3 matrix is split into a turn/river job and an overnight flop job with `E_MEMORY_BUDGET` as a legal outcome, the budget recomputed from the measured times, the factorial arithmetic stated (432 cells x 20 = 8,640) and the thread sweep and reproducibility solves counted.
- **Veto and support** (D11, 5.1 rule 1): two legs, no low-frequency veto, `purify_min_freq` stored per row. **Degraded** (D12, 5.1 rule 4, 10): one definition, `gate_ok`.
- **Suit frame** (D13, 4.3 rule 8, 8.1-8.3): unlocked requests are canonicalised by the client and the worker never sees caller suits; every public method translates; locked requests are sent in the caller's frame and never cached (`locks_hash` stays out of the shared cache); T6a restricted to unlocked spots; T25 added.
- **Cache keys** (8.2 rule 6, T7f): lookup variants and `cache_eps_l1` so live `decide` can hit quantised entries; flop-root precompute runs unquantised and bit-identical; symmetrisation before quantisation (8.2 step 2); board-blocked combos zeroed before normalisation (8.2 step 0); `tree_key` and the menu-entry hash of `spot_schema_v1` adopted (4.10, T29).
- **Protocol** (4.1-4.6): ops `build`, batched `query`, `walk.carry_records`, `deals`, `equity_at:"all"`, `encoding`, `truncated`; a JSON example for every op, walk line and error code; error `detail` keys (10); `x_fake` controls (11.1); `f32` `reach`/`combos` (no binary16); worker CLI flags and `min(hello, request)` limits; `locks_path`; `max_step_ms`, `max_expl_pass_ms`, `values_ms` in the response and a corrected overshoot bound; execution order now validates before dropping the session; `n_action_nodes` renamed `n_nodes_by_street` with library counting semantics and a per-root-street arena bound; `max_raises: Option<i32>` and the patch text (appendix A); `E_CONFIG`/`E_TREE_TOO_LARGE` rows and the unreachable `allocate_memory` panic corrected; Job Object mechanism reworded; `blake2` dependency; `pub(crate)` index functions.
- **Insertion** (D5, 4.7): P-mode and L-mode both specified and required to agree (T27); `E_NODE_UNREACHABLE` now gets a villain lock (`approx_range`) instead of a nearest-node mapping; nearest-node mapping only for cached lookups.
- **Client** (5.3): `OracleConfig`, pinning, concurrency, RAM admission (T28); `decide` semantics, ladder table with failure transitions, total budget, board-class distance, `prev` handle use; `SolverResult.from_node`; hero cost claim replaced by a TBD-spike mark plus the optional `orbit_floor`.
- **Walk** (4.6): one priority `p_node x path_deal_weight`, quota flow, `min_reach_mass` on `p_node`, flat/nested field names unified, oracle-side or caller-side sampling decided (`deals`).
- **Probe** (4.8): `policy_fn` signature, river and turn-rooted subgames only with a node cap, `locks_path`, `eq_ev` from a separate `ref` solve.
- **Preflop** (6): the sampled all-in table is no longer called exact: 2^22 samples, `eq_noise_bb` in the tolerance, exhaustive cells optional; calibration sampling, failure and budget rules; `LeafModel`, `EquityTables`, summary constants; `translate` grammar; `OffMenuLimp`; collapse rule defined and tested; `PreflopMenu` field names aligned with the menu entry; `three_bet`/`raise:N` tokens aligned with `spot_schema_v1`.
- **Size budget** (8.4) recomputed for `f32` `reach`/`combos`; test suite split into `fast` and `slow`; T9, T11, T12, T15, T16, T18, T20, T21, T23 made executable; T25-T29 added.
- **Marks**: the preflop iteration default, the `1e-3` numeric checks and the rename retries are now (TBD-spike); the iteration index of 6.4 is `m` (`k` stays the opponent class).

Deliberately not applied as proposed (v1.2):

- A `half` crate for binary16: superseded by the review's own `f32` fix for `reach` and `combos` (binary16 underflow flips `combos > 0`), so there is no f16 on the wire and no `half` dependency; `blake2` was added.
- The blocker's "always canonicalise, including locks": locks use hand strings and `rows` aligned to `hands`, which a fixed 16-byte `locks_hash` cannot make permutation invariant; the review's own option (b) was taken (locked requests: identity frame, never cached).
- A separate `p_mode_insert` wrapper method: P-mode is plain `solve` with narrowed ranges plus `remove_lines`/`add_lines` (4.7, 4.11); an extra method would duplicate it.
- The `tree.cap_after_add_lines` and `deterministic` request flags of `action_translation`: unnecessary (4.3 rule 4) and impossible per request (threads are per process); see 4.11.
- Compression default only for 200bb and the fitting cases: compression is on for every flop solve instead (simpler; `ref` is the uncompressed arm).
- The drafting summary's `label_weight` formula `clip((0.01/e_pot)^2, 0.05, 1)` and "Tier B passes the LLM action through when the oracle is unavailable": the spec text (knee 0.005, `0.005/e`, outage flagged `oracle_unavailable`) is authoritative and matches `spot_schema_v1` 6.4; no consumer may take the summary's version.

### v1 -> v1.1 (2026-10-16), kept for the record

Hero outside the equilibrium range (D10, `range_mode`, `E_HERO_NOT_IN_RANGE`, hero-path and re-root locks); one support definition and a non-optional `freq` (D11, 5.1); memory guard rewritten around `with_config` (F6, 4.3 rule 7); time limit, cancel and status semantics (rule 7j, T11); cap definition, table and mechanism (rule 4, F16); probe via `values` plus locks (4.8, T21); persistence disabled until the bincode pin builds (3, 8.5); one `label_weight` owner (5.1); normative `ev_net` (D8); request/response/type schemas, exceptions, tier table; `ev_baseline` public-API formula (F17); preflop CFR weights, best response, `node()`, `translate` (6); cache index, walk hash, Windows-safe publishing, size budget (8.4); Windows Job Object, stderr and framing (3); walk ordering, strata, RNG and sampling weights (4.6); hand-start `stack_depth_bb` (5.1). Not applied then: putting `range_mode`, `floor` and the hero hand into the `HUO1` serialisation (the key is the final vector); `Z = 1326 x 1325` as the chance normaliser (it is `1326 x 1225 = 1,624,350`, 6.1 item 4); pruning before `add_lines`; a frequency trim at `SUPPORT_EPS = 0.005` (replaced by `purify_min_freq`); "actor-only combos" in the default walk fields (`spot_schema_v1` 9.1 stores both seats).

### Mismatches in sibling specs that this spec does not edit (each owner must align)

| Spec | Mismatch | Resolution assumed here |
|---|---|---|
| `prompt_template_v1` s4.x (`[SOLVER]` `ev`) | defines `ev` as the from-node `ev_bb` of `spot_schema_v1` 6.2 with "fold is exactly 0" | Resolved v1.3 (D8): `[SOLVER]` prints `ev_gross_bb` (fold = 0), two decimals; `ev_net_bb` is never printed. No change needed beyond the two-decimal format |
| `spot_schema_v1` 6.2, R10 | `ev_bb` is from-node with fold = 0 (= `ev_gross_bb`) and R10 asserts `ev(fold) == 0` | Resolved v1.3: kept as is; `ev_bb` is `ev_gross_bb` by definition (D8) and R10 stays |
| `spot_schema_v1` 6.4 | its `w_expl` formula | Identical to `label_weight` here (knee 0.005, drop 0.05); it should call it |
| `spot_schema_v1` 6.5 | floored solve `max(w, 0.001)` | Defined here as `range_mode:"floored"`; quantisation must use 16 bits or accept `effective_floor` |
| `spot_schema_v1` 5 | row-frame canonicalisation and `solve_hash` | Separate from the oracle cache frame (8.3 item 3); row writers permute between frames |
| `spot_schema_v1` 4.5, 9.1, 9.4 | menu entry form, `walk` `deals`, `equity` at all nodes, `b64f32` arrays, `truncated`; cites "oracle_api section 4.8" for menus and `tree_hash` | Adopted (4.6, 4.10); the section is **4.10** here (4.8 is the probe) |
| `solverbot_mvp` 4.2, 6.2 | cites "oracle_api section 4.8" for `menus.json` (it is 4.10); requests R1 `build`, R2 batched `query`, R3 street-ending `carry` in `walk`, R4 `m1r` | All four accepted (4.3 rule 12, 4.5, 4.6, 4.10); `action_translation` 5.2 now also uses `merging_threshold 0.1`, so no conflict remains (`menus.json` is the source) |
| `solverbot_mvp` 6.5 | presets `live` 30 s flop / 15 s turn-river, `fast` 10/5 s, `audit` 120 s differ from the oracle tiers | Tier defaults in 5.4: `live` turn/river 5 s (measured turn 0.7 s max), `fast` equal, `audit` = `hi` with `time_limit_ms` 120,000. The SolverBot passes its presets as explicit `SolveControl` overrides, which win over the tier defaults |
| `solverbot_mvp` 6.3 step 4 | `zero_freq` re-solve narrowed the human's range by `sigma(a|h) + eps_floor` | Resolved v1.3: one rule for both paths, range unchanged + `range_collapsed` + `approx_range` + degraded (4.7 item 6, question 3b); `eps_floor` only as a spike A/B arm |
| `solverbot_mvp` s2/s6 and its worker protocol (`{"cmd":"release","handle":...}`) | names, ladder rungs, and a different wire protocol | Names and rung mapping in 4.11/5.3; the wire protocol is section 4 (`op`, `session`, `drop`) |
| `eval_variance` s6-s8 | needs an oracle `river_probe` command and a `gate` solver preset; its T10 | `river_probe` = `OracleClient.probe` (4.8), its T10 is T21 here; `gate` = tier `gate` (5.4) |
| `action_translation` 5, 8, 15 | logical calls `solve_street`, `node_query`, `node_actions`, `free`; pseudo-harmonic rule, limp/min-raise fallbacks; requests `tree.cap_after_add_lines`, `deterministic`, `preflop_resolve` | Name mapping in 4.11; the flags are rejected (4.11) and `preflop_resolve` is not in v1; the pseudo-harmonic rule is referenced by `map_tokens`, `PreflopSolution.translate` and 4.7; limps are the limp provider's (EC-01, `OffMenuLimp`) |

## Appendix A. `oracle/patches/0001-max-raises.patch` (about 15 lines; the `max_raises` field of 4.3 rule 4)

```diff
--- a/src/action_tree.rs
+++ b/src/action_tree.rs
@@ pub struct TreeConfig {
     pub merging_threshold: f64,
+
+    /// Maximum number of non-all-in raises per street after the opening bet (`None` = unlimited).
+    /// `Option` so that `#[derive(Default)]` stays "unlimited" for `..Default::default()` callers.
+    pub max_raises: Option<i32>,
 }
@@ fn push_actions(&self, node: &mut ActionTreeNode, info: &BuildTreeInfo) {   // facing-a-bet branch
             if !info.allin_flag {
+                // `num_bets` counts the opening bet, so `num_bets <= c` allows the c-th raise
+                let raise_ok = self.config.max_raises.map_or(true, |c| info.num_bets <= c);
                 // raise
                 for &bet_size in &bet_options[player as usize].raise {
                     match bet_size {
-                        BetSize::PotRelative(ratio) => {
+                        BetSize::PotRelative(ratio) if raise_ok => {
                         ...
-                        BetSize::PrevBetRelative(ratio) => {
+                        BetSize::PrevBetRelative(ratio) if raise_ok => {
                         ...
-                        BetSize::Geometric(num_streets, max_ratio) => {
+                        BetSize::Geometric(num_streets, max_ratio) if raise_ok => {
                         ...
                         BetSize::AllIn => actions.push(Action::AllIn(max_amount)),
+                        BetSize::PotRelative(_) | BetSize::PrevBetRelative(_) | BetSize::Geometric(..) => {}
                     }
                 }
```

`check_config` additionally rejects `Some(c)` with `c < 0`; the worker maps the wire value `-1` to `None`. `Additive` raises keep their own cap, the explicit all-in branch below the loop is untouched, and `add_line` goes through the same `push_actions`, so inserted subtrees obey the cap while the inserted action itself is always kept. A unit test asserts that an unpatched default tree equals the patched tree with `max_raises: None` node for node (`bincode` is off in v1, so the field does not touch a serialisation layout; if section 8.5 is enabled later the `Encode`/`Decode` derives pick the field up and the file format changes with `patch_id`). The `...` lines stand for the unchanged arm bodies of `action_tree.rs` L633-L650 at the pinned commit.
