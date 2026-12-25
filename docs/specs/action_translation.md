# Action translation (heads-up NLHE): human actions onto the solver tree, and bot actions back out

Status: draft for the Stage 0a spec freeze. Written 2026-10-16, revised the same day after three rounds of independent review (all blockers and majors applied; round 2 fixed cross-spec contradictions with `oracle_api.md`, the preflop and flop paths, the failure paths and the test contract; round 3 fixed the engine wrapper's `done()` in explicit-burn mode, the draw keying for duplicate play, the add/remove line order, the policy defaults for the gate opponents, the flop-engine decision recorded in `docs/STATUS.md`, the limped-pot continuation, the street boundary of the Slumbot adapter, and several test protocols). Authority: `docs/PLAN-REVIEW.md` (amendments 5, 6, 10, 11) wins over `PLAN.md` where they differ.
Owner module: `engine/` (translation, range tracker hooks, `engine/oracle_bridge.py`); consumers: `oracle/`, `features/`, `agent/`, `eval/`, `ui/`.
Every number marked (TBD-spike) is a guess that the Stage 0a spike replaces; the spike writes the measured value into `models/spec_params.json` (the `spec_params` object; the generated `models/registry.json` is a separate export, `hand_history_schema.md` 11.4) (section 13 lists every key).
Section numbers 5.1 to 5.3, 6.2, 6.3, 7.2, 7.3, 8, 8.3 to 8.5 and 10.4 are cited by sibling specs and are kept stable; new material has new numbers (4.8, 6.1a, 6.4 to 6.7, 10.5, 14.0, 14.2).

## 0. Sources read for this spec

| Source | What was taken from it |
|---|---|
| `third_party/postflop-solver` at commit `9d1509fe5077d019825f833eed04b16d342dfda1`: `src/action_tree.rs`, `src/bet_size.rs`, `src/game/interpreter.rs`, `src/game/base.rs`, `src/range.rs`, `src/card.rs`, `src/solver.rs`, `examples/node_locking.rs` | Action semantics (`Bet(n)` and `Raise(n)` are street totals), `add_line` / `remove_line` / `remove_action` / `apply_history`, `lock_current_strategy` (per-hand normalisation, all-entries-<=-0 hand stays unlocked), `expected_values_detail` units (fold = 0 in the solver's raw convention), `push_actions` (lines 526-720: `pot = starting_pot + 2 * (node.amount + to_call)`, clamp, `is_above_threshold` at lines 667-670, duplicate removal, `merge_bet_actions` call at line 700), `merge_bet_actions` (line 1067), rounding of menu sizes, card and combo indexing, `private_cards` built only from hands with positive weight (`base.rs` lines 465-485) |
| PokerKit 0.7.7 (installed `pokerkit/state.py`, `games.py`) plus executed experiments (section 3 and this revision) | Heads-up blind and seat conventions, min-bet and min-raise values, short all-in behaviour, absence of a raise cap, tournament-mode strictness, `hole_dealee_index` (the first `deal_hole` goes to seat 0), manual `burn_card("??")`, the end-of-street state in explicit-burn mode (`actor_index is None`, `status` True, `can_burn_card()` True, `can_deal_board()` False; `status` is False only once the hand is over, executed in the round-3 revision, section 4.6), and: dealing a card that is already in play (a board card equal to a hole card, or the same burn card twice) is **not** an error in 0.7.7, it only emits a `UserWarning` and can silently corrupt showdown evaluation (section 9.5) |
| Slumbot `sample_api.py` (fetched from slumbot.com/sample_api.py on 2026-10-16) | Action-string grammar `k c f bN`, `ParseAction` legality rules, position numbering, all-in slash rule |
| Ganzfried and Sandholm, "Action Translation in Extensive-Form Games with Large Action Spaces: Axioms, Paradoxes, and the Pseudo-Harmonic Mapping", IJCAI 2013 (PDF fetched from cs.cmu.edu/~sandholm) | Pseudo-harmonic formula, desiderata, worked graph values, the A = 0 convention (section 6, the A = 0, B = 1 check-to-pot-sized-bet example; section 4 on scale invariance; section 3.1, the clairvoyance game with pot 1), Table 1 and Table 7 values. The paper never states the pot-as-unit reading: it is this spec's interpretation (section 8.1). Section 3.4 of the paper is the Hold'em rules (20,000 stacks, 50/100 blinds), not a pot-as-unit statement (section references as checked in the round-3 review) |
| Sibling specs in `docs/specs/`: `oracle_api.md` (ops `solve`, `query`, `carry`, `walk`, `cancel`, `drop`; `max_raises_per_street` (section 4.3 rule 4); `range_mode`, `quant_bits`, `prune_below` (rule 2, section 8.2); `ev_net` convention D8; `menus.json`; `time_limit_ms`; status values; `E_NODE_UNREACHABLE`; section 4.7 re-root locks; the hit-with-no-session rule of section 5.3; the `remove_line` grammar and line order of 4.3 rules 4, 5 and 7; preflop menu 4.10 and `PreflopSolution` 6.5, whose `actions(line)` returns `fold`, `call`, `raise:N`, `allin:N`), `prompt_template_v1.md` section 4.9 (`[LEGAL]` text), `spot_schema_v1.md` (action ids, `offtree` object), `hand_history_schema.md` (`hands.hand_uid = <session_uid>-h<hand_no>` / `hand_id`, `deals.deal_seed` / `deal_index`, `actions` columns including `mapped_amount_to` and `map_err_pot_frac`, `seq` base, the draw requirements of section 3.4, finding F2 on card burning), `solverbot_mvp.md` sections 5, 6.1, 6.5 and 6.6 (history keys `open:N`, `3b:N`, `4b:N`; the limp provider; flop policy; failure ladder) | Names, vocabularies and ownership boundaries that this spec must agree with (sections 4.2, 4.5, 6.4, 6.5, 9.3, 10) |
| `docs/STATUS.md` (Stage 0a spike notes, 2026-10-16) | Measured scale: turn solves 0.1 to 0.7 s and river solves about 0.1 s at 0.5% pot on 16 threads; 200bb single-raised flop trees need 6 to 22 GB and solve in 264 s (monotone) to more than 480 s (rainbow, not converged; 584 s at a 1% target), so a live 200bb flop solve on the CPU is not real-time (section 6.1). The same file records the later **owner decision of 2026-10-16 to move flop solving to the GTOpen CUDA engine** (menus `var_H` / `var_I` solve 200bb flops in 9 to 29 s on this machine, a flop precompute is about 10 h per pot type, GTOpen has no LICENSE file) and the exported preflop ranges (open 250, 3-bet 875, 4-bet 1,925): section 6.1a and section 6.4. Also the two build patches (bincode feature, autoref lint) |
| Prototype runs on this machine (section 12) | Differential harness results, solver-API behaviour claims marked "verified" below |

Build note found while prototyping: at the pinned commit, `cargo` 1.99.0 fails to compile `postflop-solver` in two ways. (1) A deny-by-default lint (`dangerous_implicit_autorefs`, `action_tree.rs` lines 393, 396, 408) needs `RUSTFLAGS="-A dangerous_implicit_autorefs"` or a patch of the three sites. (2) The `bincode` feature (its `rc` pin) no longer compiles and was disabled (`docs/STATUS.md`). The production oracle build is therefore `default-features = false, features = ["rayon"]`: `rayon` is required (it provides the parallel solver) and `bincode` stays off (the oracle spec also turns `zstd` off), which is why persistence of solved games is disabled until the pin builds (`oracle_api.md` section 8.5). A build without `rayon` is single-threaded: its timings must not be used for any budget in this spec or for AT-18. The build needs crates from the registry, so it is not an offline build. The oracle spec owns the exact flags and the `max_raises` patch (`oracle_api.md` decision D1/section 4.3 rule 4).

## 1. Principles (numbered rules every component obeys)

1. **R1 Engine is the only chip authority.** The PokerKit state holds the real pot, stacks and bets. A solver tree is a model that is rebuilt from the engine's real numbers at the start of every street. Translation never changes engine chips.
2. **R2 Insert, do not round.** An off-tree human size is inserted into the live tree and the street is re-solved from the real pot (section 6). Mapping (section 8) is the fallback for: a solve that does not finish inside its budget (EC-19), a failed or unreachable node (EC-20), and **one standing and one conditional policy deviation from shared decision 2**, stated here so that nobody reads them as defaults of the review: (a) the run policy `map_only` for Slumbot only (a sanity check, not a gate; the GTO Wizard gate and the arena insert), and (b) the flop, but only if the Stage 0a measurement of a pruned flop insertion fails (`flop_xlate_mode = map_only` is then set by the spike, never assumed). Section 6.1 gives the evidence, the owner and the flip rule for both.
3. **R3 Ranges follow the real action, not the mapped one.** Every range update uses the real size, expressed as a mixture of the neighbouring tree actions (section 7). A size that is translated for lookup purposes is still tracked as itself, and the tracked range is always `reach_root` times the recorded factors (plus the one R8 reach floor on hero's actual combo), never the solver's `weights()` along a sampled branch (section 4.4).
4. **R4 Both amounts are always recorded:** the raw amount as played and the tree node it was solved as, plus how they were related (section 10).
5. **R5 The bot only plays amounts of the tree it solved.** Bot actions come from the action list of the tree the decision was solved on (the menu tree, or the pruned inserted tree), are validated by the engine, and are shown with their true chip value (section 9). The bot never computes an ad-hoc size.
6. **R6 Labels.** Hero decision rows are training labels when the preceding state is `native`, `exact`, `snapped` (weight 0.5) or `inserted` (including a preflop limp once `preflop_resolve` exists), and never when the street's history contains a `mapped` human action (a limp handled by the mapped fallback is a `mapped` action). Later streets of the same hand carry flag `range_inherits_mapped` and stay eligible (their range is the R3 mixture). A dataset row carries `menu_id`, `tree_hash`, the raw path and the stored reach blobs so that its `[LEGAL]` list and its solve can be rebuilt (section 10.4). Label eligibility is a function of the stored translation rows and flags, defined once in section 10.3 rule 3 (`v_label_weight`); no `label_weight` column exists in `action_translation` or `actions`.
7. **R7 Translation is deterministic given the deal and the oracle outputs.** The mapped-fallback draw `u_map` is a pure function of the deal identity (`deal_seed`, `deal_index`) and the hand-global `seq`, never of `hand_uid`, so both legs of a duplicate pair draw identically at the same position (section 8.4; `hand_history_schema.md` section 3.4, requirements 1 to 4). Bit-reproducibility is claimed for the translation fields only (`u_map`, `chosen`, `f`, `x_ref`, `xlate_kind`, flags) when the oracle is replaced by a stub that returns fixed strategies. Live oracle runs (rayon DCFR with an exploitability stop) are not bit-reproducible and are not asserted to be.
8. **R8 Hero's actual combo never leaves its own range.** After any hero action, (i) the factor of hero's **actual** hole-card combo is floored at `hero_floor = 1e-3` (TBD-spike; the oracle's `floor` default), and (ii) the tracked reach of that combo is floored at `hero_floor * max(reach_now(hero))`, the same rule as the oracle's `range_mode = hero` (which floors the combo's max-normalised weight once per solve; several floored factors in a row would otherwise leave the tracked reach far below what the solved game uses). A guard conversion, a `raise_downgraded`, a Tier A out-of-support action or a Tier B override can play an action whose solver probability for the actual combo is 0; without the floor that combo would have reach 0 and no strategy or EV on later streets (`oracle_api.md` F3, `E_HERO_NOT_IN_RANGE`). Flag `hero_combo_floored` is set when either floor binds (section 7.2).

### 1.1 Decisions made in this spec (other specs must honour them)

| ID | Decision |
|---|---|
| D1 | Off-tree human aggression is handled by insertion plus re-solve from the real pot; pseudo-harmonic mapping is a fallback only (with the two stated policy deviations of R2) |
| D2 | All-in is a tree node on every street at every aggressive decision (first bets and raises), so a pseudo-harmonic upper bracket always exists |
| D3 | Insertion uses a pruned tree with the played path forced and ranges narrowed in the input (P-mode). The reference implementation (L-mode) locks every prefix node per combo to the recorded factor on the path action and the residual on a sibling (section 6.3). L-mode is **intended** to be equivalent to P-mode; the prototype validated only the pruning mechanics on un-narrowed ranges, so the equivalence is (TBD-spike) until AT-12 passes with narrowed factors |
| D4 | The range factor of an inserted or mapped size is the pseudo-harmonic mixture of the neighbouring node strategies (the equilibrium model of the seat), never a sampled branch |
| D5 | Hero's range is always updated with the solver's strategy for the action finally played (Tier B/C override included), with the actual combo floored by R8 |
| D6 | Translation records keep `raw_*` (engine truth) and `node_*` (tree) side by side; `mapped` rows are never training labels |
| D7 | Engine state is built through the one factory `ef1` of `hand_history_schema.md` 3.6 (cross-spec resolution v1.3): `create_state((ANTE_POSTING, BET_COLLECTION, BLIND_OR_STRADDLE_POSTING, HAND_KILLING, CHIPS_PUSHING, CHIPS_PULLING), True, 0, (50, 100), 100, (S, S), 2, mode=Mode.TOURNAMENT)` with `Mode.TOURNAMENT` passed explicitly, blinds `(50, 100)`, 2 players, `min_bet=100`: seat 0 = BB/OOP, seat 1 = SB/button/IP. There is **no `HOLE_CARDS_SHOWING_OR_MUCKING` and no `CARD_BURNING` automation**: card burning is manual (`burn_card("??")` before every board deal, `hand_history_schema.md` F2), `RUNOUT_COUNT_SELECTION` is optional (inert heads-up), and showdown is run by the wrapper's `settle_showdown()` (section 4.6), because under `ef1` the engine shows the hands itself |
| D8 | Tree raise cap is `max_raises_per_street` with exactly the definition of `oracle_api.md` section 4.3 rule 4: the maximum number of **non-all-in `Raise` actions per street after the opening bet**; the cap-th raise is allowed and the node after it offers fold / call / all-in only. Default 2 (TBD-spike), so on a street the tree contains the opening bet, one raise and a second raise, and then only fold / call / all-in. The engine has no cap, so the (cap+2)-th non-all-in aggressive action of a street is off-tree (EC-11) |
| D9 | After a `mapped` action the bot never plays a computed off-tree amount. It responds from a node of the solved tree (section 8.3); the response node is never a node where the street has already ended |
| D10 | `reach_now` is `reach_root` times the product of recorded factors for every translation kind, plus the one R8 reach floor on hero's actual combo (section 4.4); solver `weights()` are a diagnostic only |
| D11 | `ensure_street_solve` is the single place where a street's first solve happens; there is no separate "N-solve" (section 6.2) |
| D12 | Run policy `xlate_policy` in {`insert`, `map_only`, `insert_if_budget`} is chosen per run type and recorded in the hand header (section 6.1). Only Slumbot runs default to `map_only`; the GTO Wizard gate, scripted-bot arenas, human play and data generation insert |
| D13 | The translation bridge calls the oracle's `solve` directly for insertion (P-mode: `remove_lines` plus narrowed `w1326` plus `range_mode = hero`). It does **not** use `OracleClient.ensure_session` of `oracle_api.md` section 4.7 (re-root locks); that path is the L-mode reference and the route for callers that have no tracked ranges. The two are different algorithms and give different ranges (section 6.3, cross-spec request in section 15) |
| D14 | A street's session handle has a `kind` in {`none`, `menu`, `cache`, `inserted`, `menu_preflop`, `failed`}. `cache` is a stored-node read with no live game; it is never promoted to a live session by this spec (section 6.2) |
| D15 | Every failure of a solve or a node read ends in one of three defined outcomes: map (EC-19), `failed` (EC-20, whose bet, raise and all-in rows are the new `xlate_kind = unmodelled`), or range floor (R8). No path leaves a range factor undefined (section 6.5) |
| D16 | The flop engine is a parameter, `flop_engine` in {`postflop_solver`, `gtopen`} (section 6.1a). Sections 6.2 and 6.3 (line insertion and removal, narrowed `w1326`, locks, one session per worker) are validated only for `postflop_solver`; for `gtopen` they are a spike item and `flop_xlate_mode` stays `map_only` until it passes. A menu solved by another engine or with another size set has its own `menu_id` and `tree_hash` |
| D17 | `mapping_mode = rand` in play and `det` in regression fixtures is decided here (section 8.2 M4); `solverbot_mvp.md` section 5 follows it |
| D18 | `insert` applies lines in this order, and the oracle must match it: `add_lines` first (increasing length), then `remove_lines` (increasing length), with the cap-pruning fallback after both; `remove_lines` accepts `fold`, `check` and `call` as last tokens; a removal whose target is absent is a hard `E_TREE_INVALID` (section 6.2 step 4) |
| D19 | The engine accepts at most one in-flight `on_action`; a second submission returns `BUSY` without touching any state (section 6.7). The street boundary is split into `close_street` and `open_street` so that an adapter that learns the next board later (Slumbot) cannot double-handle it (section 11) |

## 2. Conventions (one table, four systems)

Heads-up, blinds 50/100, stacks `S` chips each (20,000 at 200bb; `S` is a parameter), reset every hand, no ante, no rake.

| Concept | Our canonical | PokerKit 0.7.7 | Slumbot (`sample_api.py`) | postflop-solver |
|---|---|---|---|---|
| Seat index | `seat` in {0, 1} | `actor_index` / `player_index` 0 or 1 | `client_pos` / `pos` 0 or 1 | `PLAYER_OOP = 0`, `PLAYER_IP = 1` (postflop only) |
| `seat 0` is | BB, first to act postflop (OOP) | BB: posts 100, `bets == [100, 50]` after posting | BB ("0 indicates you are the big blind") | OOP |
| `seat 1` is | SB = button, first to act preflop, IP postflop | SB: posts 50, `actor_index == 1` for the first action | SB | IP |
| Creating the state | `NoLimitTexasHoldem.create_state(AUTO, True, 0, (50, 100), 100, (S, S), 2, mode=Mode.TOURNAMENT)` with `AUTO = (ANTE_POSTING, BET_COLLECTION, BLIND_OR_STRADDLE_POSTING, HAND_KILLING, CHIPS_PUSHING, CHIPS_PULLING)` (the `ef1` factory of `hand_history_schema.md` 3.6; **no `HOLE_CARDS_SHOWING_OR_MUCKING` automation**, showdown is run by `settle_showdown()`, section 4.6). **No `CARD_BURNING` automation**: the engine calls `burn_card("??")` before every board deal and passes every dealt card explicitly (`hand_history_schema.md` F2: the automatic burn consumes a card of PokerKit's own deck and later explicit deals of that card only warn). `hole_dealee_index` gives the seat of the next `deal_hole` (seat 0 first) | In heads-up PokerKit posts `blinds[not player_index]`, so passing `(50, 100)` makes player 0 the BB and player 1 the SB (`get_effective_blind_or_straddle`) | n/a | n/a |
| Chips in an action | `to` = total chips the actor has committed on the current street after the action (preflop includes the blind) | `complete_bet_or_raise_to(to)`, `bets[i]` | `bN`, N = chips put in "on that street (only)"; preflop starts at 100 | `Bet(to)`, `Raise(to)`, `AllIn(to)`; `to` = actor's street total (verified in `BuildTreeInfo::create_next`: `stack -= amount - prev_amount + to_call`) |
| Fold / check / call | `fold`, `check`, `call` | `fold()`, `check_or_call()` | `f`, `k`, `c` | `Fold`, `Check`, `Call` |
| Bet vs raise (terminology) | Postflop `bet` if the opponent has committed nothing more than the actor on this street, else `raise`. **Preflop the blinds count as bets, so the first aggressive action by either seat is a `raise`** (including the BB's raise after an SB limp). `allin` if `to == S - committed_before_street` | one method `complete_bet_or_raise_to` | one token `b` | `Bet` (first), `Raise` (facing a bet), `AllIn` |
| Street separator | n/a | `street_index` 0..3 | `/` after each finished street | `Action::Chance(card)` is omitted from lines |
| Hand over | `engine.done()` | `settle_showdown(); not state.status` (`status` stays True while a board card is still to be burned or dealt, also after an all-in call, and, under `ef1`, after the river closes until the show loop has run; it is False once the show loop, `HAND_KILLING` and `CHIPS_PULLING` have completed). `actor_index is None` alone means only "street over" | `pos == -1` | terminal node |

Mapping notes:
- Seats are positions, not identities. Each hand stores `button_agent` (who is seat 1); a session alternates it. Slumbot reports `client_pos` per hand.
- Pass `mode=Mode.TOURNAMENT` explicitly even though it is the default in 0.7.7, so that a library change cannot silently turn the fold-with-a-free-check `ValueError` into a warning (cash mode only warns). Tournament mode also forces a single runout, which is what we want.
- Card ids (solver): `4 * rank + suit`, rank `2 = 0 ... A = 12`, suit `c d h s = 0 1 2 3`. Combo index (`Range::raw_data`, 1,326 entries): for `card1 < card2`, `card1 * (101 - card1) / 2 + card2 - 1` (`2d2c = 0`, `AsAh = 1325`). All wire formats in this spec use card strings, and every per-hand array in this spec is **dense in this 1,326 order** (section 4.5 explains how the oracle's shorter arrays are scattered into it).
- Slumbot canonical string: `k c f bN`, streets joined by `/`, with one `/` emitted per remaining street after an all-in call (`b20000c///` for a preflop all-in call, `b200c/b19800c//` for a flop all-in call). Decoder accepts the slash-free form too.
- The differential harness of section 12.3 uses PokerKit's automatic burning and its own deck because cards never affect betting legality; it is not the production engine configuration.

## 3. Heads-up rules adopted, edge cases, and what was verified

### 3.1 Rules (all verified with PokerKit 0.7.7 and the Slumbot parser, section 12)

| Fact | Value at 50/100 | Evidence |
|---|---|---|
| First preflop actor | seat 1 (SB), call amount 50 | PokerKit: `actor_index == 1`, `checking_or_calling_amount == 50` |
| SB min-raise | to 200 | PokerKit `min_completion_betting_or_raising_to_amount == 200`; Slumbot: `last_bet_size` starts at 50, floor `BIG_BLIND` |
| After an SB limp | seat 0 has the option, actor 0 on street 0, bets `[100, 100]`, min raise-to 200 | PokerKit experiment |
| Postflop actor | seat 0 first | `Opening.POSITION` with the heads-up reversal in `_begin_betting`; fuzz agreement on `pos` |
| Min bet | 100 (one BB) | PokerKit `min_bet=100`; `can_complete_bet_or_raise_to(99)` is False on the flop |
| Min raise (to) | `faced_to + last_increment` (flop: bet 165 -> 330; raise to 413 -> 661) | PokerKit values observed; Slumbot `min_bet_size = last_bet_size` |
| Raise cap | none (at least 7 consecutive raises accepted preflop). The setting is per street: `state.streets[i].max_completion_betting_or_raising_count` is `None` for all four streets (the state object has no attribute of that name; it has `completion_betting_or_raising_count`) | PokerKit experiment |
| Facing an all-in that covers you | only fold or call (`min_completion... is None`) | PokerKit experiment; Slumbot's sample parser rejects larger raises but accepts a zero-increment `bN` (`N` equal to the street total, quirk Q1, section 12.2) |
| Stack smaller than min bet | all-in only (60 chips behind: bet 60 legal, bet 30 illegal) | PokerKit experiment |
| Fold when check is free | illegal (`ValueError`) | PokerKit `Mode.TOURNAMENT`; Slumbot "Illegal fold" |
| Stacks are equal at the start of every hand | so a "call for less" never occurs, and a short all-in only ever faces fold/call | by construction |


### 3.2 Edge-case catalogue (explicit handling for each)

Flags named here are defined in the vocabulary table of section 10.3. `bracket` means the pseudo-harmonic bracket of section 8.2. `pot_solver` and `prev_amount` are defined in section 5.2. "Aggressive count" means voluntary bets, raises and all-ins of the street.

| ID | Case (predicate) | Primary handling | Fallback | Notes |
|---|---|---|---|---|
| EC-01 | **Limp** (seat 1 `call` at the preflop root) | `on_action` tests for it before `native()` (section 11). Insert through `preflop_resolve` with the limp as the inserted action (section 8.5) | Factor `P_limp(h) = sigma_fold(h)` of seat 1 at the preflop root (TBD-spike proxy); the continuation (seat 0's option, a raise over the limp, the flop ranges) is the limped-pot contract of section 6.4a, whose BB behaviour is the limp provider of `solverbot_mvp.md` section 6.1; kind `mapped`, flag `limp` | The limp has no bracket (no node, no `f`): `map_f` is NULL, `map_chosen` is NULL and `is_limp = 1` in the DDL; `map_u` is still recorded for every mapped row (the draw is unused for a limp). `preflop_limp_in_tree = false` (TBD-spike) |
| EC-02 | **Preflop min-raise** (seat 1 raises to 200) | `preflop_resolve` with the size inserted | Probability-1 mapping to the smallest aggressive node (250 in the interim menu): `map_f = 0.0`, `map_lo_to` NULL, `map_hi_to = 250` (rule M2); `map_chosen = 'hi'` | `snapped` is not allowed (50 chips off 250). Flag `min_raise` |
| EC-03 | Preflop raise size not on the menu (3-bet or 4-bet at another size) | `preflop_resolve` with the inserted size | Pseudo-harmonic between the nodes of `PreflopSolution.actions(line)` | Section 6.4 |
| EC-04 | Postflop **sub-menu bet** (below the smallest tree bet, down to the 100-chip minimum) | Insert | Pseudo-harmonic with `A = 0` (check); response from node `B` (rule M7, section 8.3) | A bet of 100 into 2,000 is 5% of pot; mapping it to the 33% node and folding to it would be the exploit the paper warns about. Flag `sub_menu` |
| EC-05 | **Between-menu bet** (for example 50% on a flop with 33% and 75%) | Insert | Pseudo-harmonic between the two bracket nodes | WE-1. Flag `between_menu` |
| EC-06 | **Overbet** (above the largest non-all-in tree size, below all-in) | Insert | Pseudo-harmonic with `B` = the all-in node | WE-3, WE-5. All-in is a tree node on every street (decision D2). Flag `overbet` |
| EC-07 | **Near-all-in**: a real bet or raise that is not all-in and satisfies the solver's force-all-in rule, `max_amount <= to + round_half_away(force_allin_threshold * new_pot)` with `new_pot = pot_solver + 2 * (to - prev_amount)` (`action_tree.rs:667-670`, definitions in section 5.2) | Insert as the real bet: `add_line(Bet(to))` with `to < max_amount` is kept as a `Bet` (only `amount == max_amount` becomes `AllIn`, `add_line_recursive` lines 825-831). Never snapped to the all-in node (precedence rule P2, section 6.2) | Ordinary bracket (top node, all-in node) | Menu bets this close to the stack are merged into all-in by the solver; real bets are not (AT-07 checks this). Flag `near_allin` |
| EC-08 | **All-in** (`to == S - committed`) | Exact on the all-in node | none needed | Solver converts `Bet/Raise(max_amount)` into `AllIn` inside `add_line` |
| EC-09 | **Short all-in raise** (all-in smaller than a min-raise) | Exact all-in node; the reply set is {fold, call} | none | Heads-up with equal stacks this never reopens betting. Flag `short_allin` |
| EC-10 | **Stack below min bet** (bet of less than 100 because only that many chips remain) | All-in node | none | Flag `short_stack` |
| EC-11 | **Aggressive action beyond the raise cap**: the `(max_raises_per_street + 2)`-th non-all-in aggressive action of the street (the opening bet is the first, so with the default cap 2 it is the fourth aggressive action, the third raise, i.e. the `(cap + 1)`-th raise; the node it is played at offers fold / call / all-in only. `oracle_api.md` 4.3 rule 4 words this as the "(cap+1)-th aggressive action", which counts raises, not the opening bet: cross-spec request in section 15) | Insert (`add_line` accepts a raise where the action is absent). The played lines are never pruned by the cap: under the oracle's default patch mechanism the explicit inserted action is always kept, and under the pruning fallback `oracle_api.md` protects every `add_lines` action and its prefixes (section 6.2 step 4, I4) | Pseudo-harmonic with `A = call` and `B` = the all-in node | The engine has no cap (section 3.1). Flag `cap_exceeded` |
| EC-12 | **Raise-to between min-raise and the 2.5x node** | Insert | Pseudo-harmonic with `A = call` (a call always exists at a raise node) | WE-4 |
| EC-13 | **Typed size within snap tolerance of a node** (`abs(to - node_to) <= snap_chips`, against non-all-in nodes only, and `node_to` is engine-legal in the current state) | `snapped`: solve as the node, ranges from the node, engine uses the real chips | none | `snap_chips = max(2, (5 * pot_before + 500) // 1000)`, the integer form of `max(2, round_half_away(0.005 * pot_before))` with `pot_before` the pot before the action (TBD-spike). Earlier aggressive actions of the street enter later pruned trees with their raw amount (rule I3, section 6.2). Flag `snap_applied` |
| EC-14 | **Limped-pot flop** (pot 200, only reachable after EC-01) | Menu amounts are normalised to the engine minimum: 33% of 200 is 66, replaced by the 100 minimum bet; duplicates are removed (section 5.3, test vector MV-2) | none | |
| EC-15 | Illegal action from a UI or API client | Rejected by the engine before translation (`ValueError`), never recorded as an action | none | Slumbot-quirk Q1 (section 12.2) is pre-validated away |
| EC-16 | Donk lead (OOP bets into the previous aggressor) | Uses the ordinary bet menu; menu `m1` sets `turn_donk_sizes = river_donk_sizes = None` | none | Verified in `push_actions`: donk branch is taken only when donk options are `Some` |
| EC-17 | Second off-tree action on the same street | Another insertion; prefix actions use raw amounts; the cumulative time budget applies | Fallback mapping once `street_budget_s` is spent; after any `mapped` action insertion is disabled for the rest of the street (rule M6) | |
| EC-18 | Stack depth other than 200bb (100bb dev config, or anything) | All formulas take `S`; nothing is hard-coded | none | The Slumbot differential runs at any `S` by patching `sb.STACK_SIZE` |
| EC-19 | Insertion cannot be used: solve ends with `status = time_limit` (or `cancelled`) and `exploitability_pot > accept_pot`; or the oracle returns `E_NODE_UNREACHABLE` (the narrowed range of the acting seat is empty at the queried node, P-mode only; an L-mode run does not map, it pins the real token with a villain lock under the range-unchanged assumption, `oracle_api.md` 4.7 item 6), `E_TREE_INVALID`, `E_TREE_TOO_LARGE` or `E_MEMORY_BUDGET` | Discard the partial game, rematerialise the menu session if the street still needs it (section 6.5), map (section 8) | none | Flag `timeout_fallback`. A `time_limit` result with `exploitability_pot <= accept_pot` is accepted as an insertion |
| EC-20 | **Session failure**: the street's menu solve fails (worker death, `E_MEMORY_BUDGET`, `E_TREE_TOO_LARGE`, `cancelled` above `accept_pot`), or a `cache` node that the translation needs is not stored | `ctx.kind = failed` for the rest of the street (section 6.5): factors are all-ones with `range_mode = none`, flag `range_unknown`; hero decides through the `solverbot_mvp.md` section 6.6 failure ladder (rung 3 heuristic if nothing recovers) | none | Bet, raise and all-in rows after the failure are `unmodelled` and the other rows stay `native`, all with the shape of section 4.8 (`failed_translation`); hero decision rows of the street have label weight 0 (section 10.3 rule 3); the next street's rows carry `range_inherits_unknown` |
| EC-21 | **Zero solver mass for hero's actual combo** after a guard conversion, a `raise_downgraded`, or a Tier A / Tier B action outside the solver's support | Factor of the actual combo is floored at `hero_floor` (R8), flag `hero_combo_floored` | none | The oracle's own `range_mode = hero` flooring covers the next solve; R8 (factor floor plus the reach floor of rule R8 (ii)) keeps the tracked range consistent with it even after several floored actions in a row |
| EC-22 | **Human acts while the speculative menu solve is still running** | Wait up to the street's remaining budget, then `cancel` and use the best-so-far game if `exploitability_pot <= accept_pot` (section 6.6) | Otherwise EC-20 | Flag `spec_cancelled` when a cancel was sent |
| EC-23 | **Off-tree action after an earlier `snapped` action** (raw and model chips differ by at most `snap_chips`) | Classified against the session's own node list and model state, not the raw-chip calculator (rule P0 of section 6.2) | none | Without this rule a raise of 2.5x the snapped node would be misclassified against 2.5x the raw bet |

## 4. Objects and wire formats

### 4.1 `RawAction` (what the engine saw)

Built by `engine.make_raw(kind, to, role)` **before** `engine.apply(raw)` (section 4.6), so every derived field describes the state the actor faced. All later code reads `raw.view_before` (a frozen `StateView`, not serialised) and never touches the live engine, which has already advanced by the time translation runs.

```json
{"hand_uid": "s-20261016a-h413", "seq": 9, "street": "turn", "seat": 0, "role": "human",
 "kind": "raise", "to": 1700, "added": 1700, "faced_to": 825, "pot_before": 2075,
 "stack_before": 19375, "slumbot_token": "b1700"}
```
`kind` in {`fold`, `check`, `call`, `bet`, `raise`, `allin`}. (`hand_history_schema.md` stores an all-in as `kind` bet or raise with `is_all_in = 1`; this spec's `allin` kind is the same fact under a different spelling and is converted at the storage boundary.) `to` is null for fold, check, call (a call carries `added`).

Field definitions:
- `hand_uid` is `hands.hand_uid` of `hand_history_schema.md` (TEXT, unique, formula `<session_uid>-h<hand_no>`, section 3.5, so hand 413 of session `s-20261016a` is `s-20261016a-h413`); the DDL of section 10.2 uses the integer primary key `hands.hand_id`; one join (`hands.hand_uid = :uid`) converts.
- `seq` is the `actions.seq` of `hand_history_schema.md`: hand-global, 0-based, seq 0 = SB post, seq 1 = BB post, then every decision in play order. In the example (200bb): seq 2 SB opens to 250, 3 BB calls, 4 BB checks the flop, 5 SB bets 375, 6 BB calls, 7 BB checks the turn, 8 SB bets 825, 9 BB raises to 1,700.
- `pot_before` counts every chip in the middle before the action, including this street's bets: turn start 1,250 plus the 825 bet = 2,075.
- `faced_to` is the opponent's street total at the decision (0 on a first postflop bet; 100 at the preflop root for seat 1).
- Derived for this example: `pot_solver = pot_before + (faced_to - actor_committed) = 2075 + (825 - 0) = 2900` (the pot after the actor calls, section 5.2), so `x_ref = (1700 - 825) / 2900 = 0.3017` (WE-4).

### 4.2 Token vocabulary and cross-spec mapping

Tokens are the action ids of `spot_schema_v1.md` section 4.3.2 and the `query.history` tokens of `oracle_api.md`:

| Token | Meaning |
|---|---|
| `fold`, `check`, `call` | no amount |
| `bet:<to>`, `raise:<to>`, `allin:<to>` | `<to>` = the actor's street total in chips (integers) |

A `node_path` is the ordered list of the street's tokens up to and including the action, stored as space-separated text (`check bet:825 raise:1700`). It is street-local; earlier streets are in earlier rows. A token is at most 24 characters; `node_path` itself is unbounded TEXT (a street with inserted actions can reach 6 to 8 tokens) with a soft check of 200 characters in the recorder (a longer value is stored and logged as a warning). The tokens `b33`, `b66`, `x`, `r2.5x` used as placeholders in `hand_history_schema.md` are superseded by this vocabulary.

**Preflop names (boundary adapter).** Two preflop spellings exist: `PreflopSolution.actions(line)` of `oracle_api.md` section 6.5 returns `fold`, `call`, `raise:N`, `allin:N`, and the history keys of `solverbot_mvp.md` section 6.1 use `open:N`, `3b:N`, `4b:N`, `allin`, `limp`. The boundary adapter accepts both spellings and always derives the position name from the raise count; translation rows store the engine vocabulary (`raise:N`, `allin:N`).

| Aggressive action number in the preflop line (the blind is not one) | key name (`solverbot_mvp.md` 6.1) | engine token (this spec, `oracle_api.md` 6.5) |
|---|---|---|
| 1st (SB) | `open:N` | `raise:N` |
| 2nd (BB) | `3b:N` | `raise:N` |
| 3rd (SB) | `4b:N` | `raise:N` |
| any action with `to == S` | `allin` | `allin:<S>` |
| SB call at the root | `limp` | `call` (EC-01, section 6.4a) |

AT-24 tests the conversion in both directions.

Two node paths exist for one action when the session tree differs from the raw action:
- `node_path` = tokens valid in the session the action was translated against, **after** this action's appended tokens (node amounts for `exact`, `snapped`, `mapped`; raw amounts for `inserted`). Section 4.7 fixes which tokens each kind appends.
- `raw_path` = the same sequence with raw amounts, up to and including this action.

`tree_hash` for a preflop row (an on-menu raise, a mapped limp, a `preflop_resolve` insertion) is the blake2b-128 of the canonical **preflop menu** JSON owned by the preflop spec (`oracle_api.md` section 4.10 / 6); the oracle's postflop tree hash does not exist there. So `tree_hash` is non-null for every row that is not `native`, on every street.

`xlate_kind` (this spec) to `actions.translation_kind` (`hand_history_schema.md`), a total function (AT-24):

| `xlate_kind` | `translation_kind` | Condition |
|---|---|---|
| `native` | `not_applicable` | fold, check, call by anyone, and all bot actions that are not bet/raise/all-in |
| `exact` | `exact` | on-menu bet, raise or all-in |
| `snapped` | `exact` | with `actions.translated_token` = the node token and flag `snap_applied` |
| `inserted` | `inserted_live` | postflop insertion or `preflop_resolve` |
| `mapped` | `fallback` | flags contain any of `limp`, `min_raise`, `sub_menu`, `above_top` |
| `mapped` | `nearest_node` | every other mapped action |
| `unmodelled` | `fallback` | a bet, raise or all-in in a street whose session `failed` (EC-20, section 4.8); there is no tree, so no bracket and no mapping |

**`mapped_amount_to` and `map_err_pot_frac`** (columns of `actions` in `hand_history_schema.md`, which ties them to `translation_kind` in (`nearest_node`, `fallback`)): for a `mapped` row, `mapped_amount_to = node_to` of the translated token (NULL when the translated token is `check` or `call`, and for a limp), and `map_err_pot_frac = abs(raw_to - node_to) / pot_before` with the raw `pot_before` of section 4.1 (NULL exactly when `mapped_amount_to` is NULL). Both are NULL for every other kind, including `snapped` (its snap distance is `abs(raw_to - node_to)`, recoverable from the row, and flag `snap_applied` marks it) and `unmodelled` (no mapping took place). AT-13 checks these columns.

`spot_schema_v1.md` section 4.3.3 `offtree.insert_policy`: `live_tree` = `inserted`, `snapped` = `snapped`, `nearest_node` = `mapped`. Its `offtree.kind` values correspond to flags: `limp` = `limp`, `min_raise` = `min_raise`, `small_bet` = `sub_menu`, `nonmenu_bet` = `between_menu`, `overbet` = `overbet`, `donk` = a bet by seat 0 into the previous aggressor (any size class), `other` = anything else.

### 4.3 `TreeAction` (what the solver saw)

```json
{"kind": "raise", "to": 2063, "node_path": ["check", "bet:825"], "menu_id": "m1", "tree_hash": "b3f1c2d94a7e0586f1a2c3d4e5f60718", "was_on_menu": true}
```
For `inserted` the `to` equals the raw `to` and `was_on_menu` is false. For `mapped` it is the `node_kind` / `node_to` of the mapped-row table of section 4.7 (the translated bracket token, which for `lo` with `A = 0` is `check` or `call`, not the response node).

### 4.4 `StreetContext` (bot-side state for the current street)

| Field | Meaning |
|---|---|
| `street`, `board`, `pot_start`, `stack_start` | Engine values at the street start (`stack_start` = chips behind each seat at the street start; equal for both seats) |
| `reach_root[seat]` | float32[1326] reach at street start (section 7.2), peak-normalised; the discarded scale lives in `log2_scale[seat]` (hand level) |
| `path` | List of `RawAction` already played this street (raw amounts) |
| `node_path` | List of tokens valid in the session tree of `solve_id` (node amounts after `exact`, `snapped`, `mapped`; raw amounts in a pruned session). Only `on_action` mutates it (section 11). Only this list is passed to `oracle.node_query` / `node_actions` / `apply_history`; raw amounts go only to the pruned-tree builder |
| `kind`, `solve_id`, `tree_hash` (`bridge.node_query(ctx, ...)` dispatches on `kind`: a session query, a `cache_node` read, or the `PreflopOracle`) | `kind in {none, menu, cache, inserted, menu_preflop, failed}` (D14). `none` exists only between the street start and `ensure_street_solve`. `menu`: a live oracle game of the unmodified menu tree. `cache`: stored nodes with no live game (flop only, section 6.2). `inserted`: the pruned game of the last insertion. `menu_preflop`: a `PreflopSolution` handle, no oracle game (section 6.4). `failed`: section 6.5 |
| `diverged` | True when the street's session is a `menu` or `cache` tree and an earlier action of the street was `snapped` or `mapped`, so raw chips and model chips differ (EC-23). Reset to False by an insertion (the pruned session is built from raw amounts) |
| `model` | `ModelState` (street-local replay of `node_path` in the model tree: `committed[2]`, `faced_to`, `aggr_count_street`, `actor`; `pot_solver` is derived; definition and `advance` in section 4.8). Equal to the raw `StateView` quantities whenever `diverged` is False; dropped at the street end |
| `busy` (hand-level, kept by `new_street`) | True while an `on_action` is in flight (section 6.7); only the engine's submit entry reads it |
| `street_mapped` | True once a `mapped` action occurred on this street (rule M6) |
| `street_spent_s` | Section 6.6: sum of the `solve_ms` of this street's insertion solves plus the time the engine thread blocked waiting for the speculative solve |
| `factors[i]` | `(seat_i, float32[1326])` range factor recorded for `path[i]` (section 7.3); appended only by `on_action` |
| `fallback_pack` | Reads taken before a replacing solve (section 6.2 step 1) so a discarded insertion can still be answered |
| `reach_now(seat)` | `reach_root[seat]` times the product of `factors[i]` over actions `i` with `seat_i == seat`, **always**, for every kind; for the hero seat one step follows: the entry of hero's actual combo is floored at `hero_floor * max(reach_now(hero))` (R8 (ii); the flag `hero_combo_floored` is set when this binds). No other entry is ever changed by a floor. The solver's `weights()` after `apply_history(node_path)` is read only as a diagnostic cross-check: for `exact` and `snapped` paths and for the pruned game it must agree (AT-09); after a `mapped` action it follows the chosen branch and is deliberately ignored |

### 4.5 Oracle operations used by this spec

The translation code talks to the oracle through `engine/oracle_bridge.py`, a thin wrapper over `OracleClient` of `oracle_api.md` section 5. This table fixes what each logical call sends and returns. `oracle_api.md` owns the wire protocol; where this spec needs something it lacks, it is listed in section 15 (cross-spec requests).

| Logical call | oracle_api.md op | Request fields used | Response |
|---|---|---|---|
| `start_street_solve(street, board, pot_start, stack_start, reach_root[2], hero_hand, menu_id, add_lines, remove_lines, target_pot_pct, max_iter, time_limit_ms, compress, offline) -> SolveFuture` and `wait(future, timeout_ms) -> SolveHandle`; `solve_street(...)` = start then wait | `solve` with `output.keep_session = true` (the client issues the request and reads the response later; `cancel` is the only op read while a solve runs, `oracle_api.md` 4.1 item 8) | `spot.board`, `spot.starting_pot = pot_start`, `spot.effective_stack = stack_start`, `spot.ranges.*.w1326 = reach_root` (exact float32 vectors, max-normalised by the worker), **`spot.range_mode = "hero"` and `spot.hero` = the bot's actual hole cards** (argument `hero_hand`) for every live translation or decision solve (`oracle_api.md` D10: only hero's combo is floored, so a hero combo with zero tracked reach still gets a strategy); the flag `offline = true` selects the offline settings: `range_mode = "floored"` where the hero hand is unknown a priori (every hero combo is labelled), and `"hero"` where it is known. Live solves send `quant_bits = None` and `prune_below = live_prune_below` (`oracle_api.md` 5.2 and 7.4, default 0.0, identical for live requests and the flop-root precompute so that their vectors and cache keys agree); offline solves use the oracle's cache/dataset settings (`quant_bits` 16 or 8, `prune_below` 0.002, TBD-spike) and the row records them (`quant_bits`, `prune_below`). `tree.menu_id`, `tree.add_lines` (raw-amount tokens, applied first, in increasing length), `tree.remove_lines` (last token `fold`, `check`, `call`, `bet:N`, `raise:N` or `allin:N`, applied after every add, in increasing length; decision D18 and the cross-spec request of section 15), `control.target_exploitability_pot = target_pot_pct / 100`, `control.max_iterations = max_iter`, `control.time_limit_ms`, `control.compression` | `SolveHandle{solve_id, status, iterations, exploitability_chips, exploitability_pot, solve_ms, combo_index[2]}`. `status` in `converged`, `max_iterations`, `time_limit`, `cancelled`, `cache` (no live game). `exploitability_pot` is a **fraction** of `spot.starting_pot` (the pot at the root of the solved street); the records store `exploitability_pot_pct = 100 * exploitability_pot` |
| `node_actions(solve_id, node_path)` | `query`, `fields = ["actions"]` | `history = node_path` | list of `(token, kind, amount)` in solver order |
| `node_query(handle, node_path, seat)` | `query`, `fields = ["actions","strategy","action_ev_net","combos","reach","equity"]` | `history = node_path` | `NodeDense`: `strategy[n_actions][1326]`, `action_ev_net[n_actions][1326]` (**ev_net**, chips, `oracle_api.md` D8: fold is `-ev_baseline`, not 0; divide by 100 for bb; differences between actions are convention-free), `equity[1326]`, `reach[2][1326]` (diagnostic), `valid[1326]` (= `combos > 0`). When `handle.kind = cache` the same record comes from `cache_node` below |
| `cache_node(spot_key, history) -> NodeDense or None` | `OracleClient.cache_node(spot, tree, history, hero_hand, fields)` of `oracle_api.md` 5.3 (cross-spec resolution v1.3): a pure, repeatable read of a stored `walk` node (the 8.2 rule 6 lookup variants); it never solves and never promotes the hit to a session | `spot_key` of the cached solve, `history = node_path` | `NodeDense` for the stored node, or `None` when the spot or the node was not stored (EC-20) |
| `dump_actions(solve_id)` (AT-05 only) | `walk` with `streets = [street]`, `fields = ["actions"]` | | every decision node's action list |
| `carry(solve_id, history)` | `carry` | | diagnostic `reach` (1,326 dense) for AT-09 |
| `cancel(future)` | `cancel` | `target` = the solve request id | `cancelled: true/false` |
| `free(handle)` | `drop` | | |
| `preflop_*` | `PreflopSolution` of `oracle_api.md` 6.5 through the `PreflopOracle` protocol of section 6.4 | | no oracle game |
| `preflop_resolve(...)` | not in `oracle_api.md` yet | stub, section 8.5 | |

Rules:
1. **Dense arrays.** The oracle returns per-hand arrays aligned to `game.hands[player]` (hands with positive weight and no board conflict, `oracle_api.md` F1), plus `combo_index`. The bridge scatters every such array into float32[1326] in combo order and writes 0.0 for combos absent from the solve; it also returns `valid[1326]` (combo present and normalised weight > 0). Strategy and EV of a combo with `valid == 0` do not exist and are never read; its factor is 0.0 and its reach is 0, except hero's actual combo (R8).
2. **Path grammar.** `history` tokens are those of section 4.2 plus the oracle's `deal:Xx` tokens. The raw-amount tokens in `tree.add_lines` must satisfy the library's validity rule ("Invalid bet amount" is a bug to raise, section 6.2).
3. **Time limit and acceptance.** The oracle enforces `time_limit_ms` (`oracle_api.md` 4.3 rule 7) and returns the best-so-far game with `status = time_limit` and its achieved exploitability. The translator accepts it if `exploitability_pot <= accept_pot` (default `2 x` target, the `oracle_api.md` rule; `exploitability_pot` is relative to the street root pot) and otherwise treats the solve as failed (EC-19). The record also stores `exploitability_chips` and `exploitability_node_pct = 100 * exploitability_chips / pot_at_node_after_raw`, so an audit can restate the accuracy against the real pot of the inserted node.
4. **Handle lifecycle and single session.** A worker keeps one session (`oracle_api.md` 4.3 rule 9): a later `solve` replaces it, and the worker drops the previous game **before** it builds the new one (rule 7(b); rule 7(a) is parse-and-validate, which leaves the held session alive: a validation error such as `E_BAD_REQUEST`, `E_RANGE_EMPTY` or a malformed lock does **not** need `rematerialise`, while every error from step (b) on carries `session_dropped: true` and does), so a replacing solve never holds two games. The bridge reads every array it needs (`sigma_A`, `sigma_B`, `equity`, the fallback pack of section 6.2) **before** issuing a replacing solve. Because the replacing solve destroys the menu session, a discarded insertion calls `rematerialise(ctx)` (section 6.5) before any later query on the street needs the menu tree. Handles are freed (`drop`) at street end, after the next street's `reach_root` is computed, and at hand end.
5. **Types used by the bridge and the stub.** `SolveFuture{request_id: str, street: str, started_at: float}` (the monotonic clock of the bridge; the fake clock in tests); `FutureTimeout(Exception)` is raised by `wait` when `timeout_ms` elapses with the solve unfinished (the future stays valid and can be waited on again or cancelled); `SolveHandle.status` takes exactly the values `converged`, `max_iterations`, `time_limit`, `cancelled`, `cache`; `SolveHandle.kind` is the session kind of D14. A future that is still pending when the hand ends is cancelled by `finish_hand` (section 11).
6. **Caching.** The translation layer caches nothing. Live play may still hit the oracle's own spot cache (`oracle_api.md` section 8); suit-canonical cache keys, if any, are the oracle's business and apply to offline data generation.

### 4.6 Engine wrapper API (`engine/engine.py`)

Two modes: `explicit` (production: every dealt card is passed explicitly, burns are `burn_card("??")`, the deck is the hand's `deck_order`, `hand_history_schema.md` DR1) and `native` (PokerKit deals from its own deck; used by the differential harness only).

| Wrapper | Meaning | PokerKit basis |
|---|---|---|
| `snapshot() -> StateView` | frozen dataclass `StateView{street, board, pot_start, pot_total, committed[2], stacks[2], stack_start, actor, faced_to, actor_committed, to_call, min_raise_to, max_to, aggr_count_street, raw_path_tokens, S}`. `aggr_count_street` counts voluntary bets, raises and all-ins of the street (blinds excluded; preflop it starts at 0 so the SB's open is the first); `raw_path_tokens` are the street's raw tokens | `bets`, `stacks`, `total_pot_amount`, `actor_index`, `checking_or_calling_amount`, `min/max_completion_betting_or_raising_to_amount` |
| `make_raw(kind, to=None, role=..., slumbot_token=None) -> RawAction` | fills every derived field of section 4.1 from a snapshot taken now; does not mutate the engine | |
| `apply(raw)` | validate and perform; `ValueError` means reject before anything else | `fold()`, `check_or_call()`, `complete_bet_or_raise_to(to)` |
| `street_over()` | the betting round is finished (the hand may or may not be over) | `state.actor_index is None` |
| `settle_showdown()` | `while state.can_show_or_muck_hole_cards(): state.show_or_muck_hole_cards(True)`: shows both hands as soon as PokerKit offers the showdown (after the river in a hand without an all-in, and before any runout board in an all-in, `hand_history_schema.md` F8); idempotent, a no-op when nothing is offered. The open-mode Slumbot engine never reaches showdown and does not call it (its opponent cards are placeholders) | `can_show_or_muck_hole_cards()`, `show_or_muck_hole_cards(True)` |
| `done()` | hand over: nothing is left to deal or settle; `settle_showdown()` first, then `not state.status` | `settle_showdown(); not state.status`. **Not** `actor_index is None and not can_deal_board()`: in explicit mode the burn is not automated, so after every street-ending call or check PokerKit has `actor_index is None`, `can_deal_board()` False (a burn is pending) and `can_burn_card()` True, and that formula would end the hand after the first street. `status` is True in that state, after an all-in call, and, under `ef1`, after the river closes until the show loop has run (which is why `done()` calls `settle_showdown()` first); it is False after a fold or after the show loop, `HAND_KILLING` and `CHIPS_PULLING` of a river showdown |
| `betting_closed_all_in()` | `street_over() and not done() and min(state.stacks) == 0`: no further decision exists on any street | `min(state.stacks) == 0` |
| `deal_next_board(cards=None) -> tuple[int, ...]` | deal the next street: burn `"??"`, then `deal_board(cards)`; `cards` supplies the server's cards (Slumbot), else the next cards of `deck_order` | `burn_card("??")`, `deal_board(cards)` |
| `run_out()` | after a **local** all-in call (`betting_closed_all_in()`): `settle_showdown()` first (an all-in showdown precedes the runout board, `hand_history_schema.md` F8), then `while not done(): deal_next_board(...)` (cards from `deck_order`) and let PokerKit settle. External adapters (Slumbot, GTO Wizard) never call it: the server's action string and `winnings` settle the hand (section 9.5 item 5) | |
| `legal_aggressive_range()` | `(lo, hi)` of `min/max_completion_betting_or_raising_to_amount`, `None` when no raise is legal | the same attributes |

Range helpers (`engine/ranges.py`), all pure functions on float32[1326] arrays:
`zero_dead(reach: np.ndarray, board_cards: tuple[int, ...]) -> np.ndarray` zeroes every combo that shares a card with the board;
`renormalise(reach_end: tuple[np.ndarray, np.ndarray]) -> tuple[tuple[np.ndarray, np.ndarray], tuple[float, float]]` divides each vector by its maximum and returns the vectors plus `delta_log2_scale` (`log2(max)` per seat, added to `log2_scale`; a zero vector returns itself and `-inf`, which the caller must have excluded: `open_street` replaces a collapsed seat by the uniform non-blocked vector and sets `range_collapsed` **before** calling `renormalise`, section 11);
`new_street(ctx, board_new: tuple[int, ...], reach_root: tuple[np.ndarray, np.ndarray]) -> StreetContext` returns a context with `kind = none`, empty `path`, `node_path`, `factors`, `model` rebuilt from the engine view, `diverged = False`, `street_mapped = False`, `street_spent_s = 0`, `fallback_pack = None`.

### 4.7 Translation objects

```python
@dataclass(frozen=True)
class Node:                      # one action of the tree at a decision
    token: str                   # section 4.2 vocabulary
    kind: str                    # fold|check|call|bet|raise|allin
    to: int | None               # street total; None for fold, check, call
    x: float | None              # M1 ratio of an aggressive node, computed with x_node(); None for fold/check/call
    is_allin: bool

@dataclass(frozen=True)
class Bracket:                   # result of bracket(menu, x), section 8.2
    lo: Node | None              # A. None means a probability-1 mapping to hi (f = 0.0)
    hi: Node | None              # B. None means above_top: probability-1 mapping to lo (f = 1.0)
    f: float                     # P(map to lo), in [0, 1]
    # lo is a check or call node when A = 0 (x = 0.0 by definition)

@dataclass(frozen=True)
class SessionSwitch:             # an insertion replaced the street's session
    kind: str                    # "inserted"
    solve_id: str
    tree_hash: str
    node_path_prefix: tuple[str, ...]   # raw-amount tokens of the street path BEFORE raw (all forced, one action each)

@dataclass(frozen=True)
class Translation:               # returned by translate_*; never applied by the translator
    kind: Literal["native", "exact", "snapped", "inserted", "mapped", "unmodelled"]
    translated_token: str
    node_kind: str               # describes translated_token, not the response node
    node_to: int | None
    node_tokens: tuple[str, ...] # appended to ctx.node_path by on_action (table below)
    factor: np.ndarray | None    # float32[1326]; None = fold (no range after it)
    x_ref: float | None
    bracket: Bracket | None
    u_map: float | None          # recorded for every mapped row (limp and probability-1 maps included)
    chosen: Literal["lo", "hi"] | None
    response_node: str | None    # token of the node hero answers from (mapped only)
    session: SessionSwitch | None
    fallback_pack: "FallbackPack | None"
    range_mode: Literal["strategy", "mixture", "none"]
    flags: tuple[str, ...]
```

**Mutation rule.** `translate_in`, `translate_limp`, `native`, `bot_translation` and `failed_translation` compute the factor and any session switch (they may issue the replacing solve, which is an oracle side effect) but never mutate `ctx.path`, `ctx.node_path`, `ctx.factors`, `ctx.kind` or `ctx.solve_id`. `on_action` (section 11) is the only mutator: it applies `t.session` if present (sets `kind`, `solve_id`, `tree_hash` and `node_path = list(t.session.node_path_prefix)`, `diverged = False`), then appends `raw` to `path`, extends `node_path` by `t.node_tokens`, and appends `(raw.seat, t.factor)` to `factors`. Every factor is read from the session **before** it is replaced.

**Tokens appended per kind** (`node_tokens`; the `node_path` column stores the path after appending):

| Kind and case | `translated_token` | `node_kind`, `node_to` | `node_tokens` | `response_node` |
|---|---|---|---|---|
| `native` fold, check, call | the raw token | raw kind, NULL | `[raw token]` | NULL |
| `exact` | the raw token | raw kind, raw `to` | `[raw token]` | NULL |
| `snapped` | the node token | node kind, node `to` | `[node token]` | NULL |
| `inserted` | the raw token (`bet:<raw to>`) | raw kind, raw `to` | `[raw token]`, appended to the new session's prefix | NULL |
| `mapped`, `chosen = hi` (including a probability-1 map, `f = 0.0`) | `B.token` | `B.kind`, `B.to` | `[B.token]` | `B.token` |
| `mapped`, `chosen = lo`, `A` an aggressive node | `A.token` | `A.kind`, `A.to` | `[A.token]` | `A.token` |
| `mapped`, `chosen = lo`, `A = 0` (check or call), flag `degenerate_lo` | `check` or `call` (the chosen bracket, recording the intent) | `check` or `call`, NULL | `[B.token]` (the street continues at the response node, because a check or call would end it) | `B.token` |
| `mapped`, `above_top` (`hi` is None, chosen `lo`, `f = 1.0`) | the largest node token | its kind and `to` | `[that token]` | that token |
| `mapped` limp (EC-01) | `call` | `call`, NULL | `["call"]` (the preflop tree has no limp node; the street continues at the limped-pot node of section 6.4a, seat 0 to act, whose list is `check`, `raise:<iso>`, `allin`) | NULL |
| `mapped` raise over a limp (`limp_pot`, section 6.4a) | `B.token` (or `A.token` / `check`, as in the rows above, over the limped-pot node list) | as above | as above | as above |
| `unmodelled` (bet, raise or all-in in a `failed` street, section 4.8) | the raw token | raw kind, raw `to` | `[raw token]` | NULL |

### 4.8 Helper functions named by the algorithm (normative bodies)

Every function that sections 6.2, 8 and 11 call is defined here, so that two implementers write the same code. `x_node` and `bracket` use the model state when `ctx.diverged` (rule P0).

**`ModelState`** (street-local, frozen): `committed[2]` chips each seat has put in on the street in the **model** tree, `faced_to` (the street total of the last aggressive model action, 0 if none), `aggr_count_street` (aggressive model actions of the street, preflop blinds excluded: the same name and meaning as in `StateView`), `actor` (seat to act), `street_over` (bool), plus the engine's `pot_start`, `stack_start`, `S` copied unchanged (model and raw chips share them). Derived: `actor_committed = committed[actor]`, `to_call(seat) = faced_to - committed[seat]`, `pot_solver(seat) = pot_start + 2 * (committed[seat] + to_call(seat))` (section 5.2; `pot_start` is the engine's pot at the street start, which model and raw chips share).
- `ModelState.from_view(view)` copies the raw quantities (used at every street start and after an insertion, because a pruned session is built from raw amounts).
- `ModelState.advance(t)` replays `t.node_tokens` one token at a time in the model: `fold` sets `street_over`; `check`: if `actor` is the first to act the actor flips, else `street_over`; `call`: `committed[actor] = faced_to`, `street_over`; `bet:N`, `raise:N`, `allin:N`: `committed[actor] = N`, `faced_to = N`, `aggr_count_street += 1`, the actor flips. So after a `snapped` or `mapped` action the model holds the **node** amount while the engine holds the raw amount, and a later call after a snapped bet puts the **model's** `faced_to` in the model (the engine holds the raw amount; the next street's `pot_start` comes from the engine). A street end drops the model (`ctx.model = None` until `new_street` rebuilds it).

| Function | Body |
|---|---|
| `x_node(node, m)` | `None` for fold; `0.0` for check and call; for `bet`, `raise`, `allin`: `(node.to - m.faced_to) / m.pot_solver(m.actor)` (M1). `x_ref(raw, m)` is the same with `raw.to` |
| `bracket(nodes, x)` | `aggr` = the aggressive nodes with their `x_node`, ascending. `B` = the aggressive node with the smallest `x_node > x`; none means `above_top`. `A` = the aggressive node with the largest `x_node <= x`; if none exists, the non-aggressive action of the node (check at a bet node, call at a raise node, `x = 0.0`) when present, else `lo = None`. Equal `x` implies equal `to` (the formula is strictly increasing in `to` for a fixed model state), so rule P1 has already removed ties. Result: `lo = A`, `hi = B`, `f = ps_harmonic_f(A.x or 0.0, B.x, x)` when both exist; `Bracket(None, B, 0.0)` when `lo` is None (M2); `Bracket(A, None, 1.0)` when `B` is None (M3). `chosen` is decided in `map_fallback` |
| `exact(raw, nodes)` | `node` = the node with `node.to == raw.to`, or the all-in node when `raw.kind == allin`. `factor = sigma(node.token)` from the `NodeDense` read at `ctx.node_path` (`bridge.node_query`), `range_mode = strategy`, `node_tokens = [node.token]`, no flags beyond those of section 10.3 that the edge case sets (`short_allin`, `short_stack`) |
| `snapped(raw, node)` | the same as `exact` with the node's token; flag `snap_applied`; `node_tokens = [node.token]` (the node amount, rule I3 keeps the raw amount only for pruned trees) |
| `is_near_allin(raw, m, menu)` | `raw.kind in (bet, raise)` and `m.stack_start <= raw.to + round_half_away(menu.force_allin_threshold * (m.pot_solver(m.actor) + 2 * (raw.to - m.faced_to)))` (EC-07) |
| `nodes_from_session(ctx)` | the oracle's `node_actions(ctx.solve_id, ctx.node_path)` (the stored node's action list for `kind = cache`) as `Node`s with `x = x_node(n, ctx.model)` |
| `engine_legal(view, to)` | `view.min_raise_to <= to <= view.max_to` |
| `native(ctx, raw)` | fold: `factor = None`, `range_mode = none`. check or call by anyone: `factor = sigma(token)` from `bridge.node_query(ctx, ctx.node_path, seat)` (a human check or call at a node reached off-tree reads the pruned game, section 7.3), `range_mode = strategy`; `node_tokens = [raw token]`. Never called for an action of a `failed` street: the dispatcher of section 11 sends every action of such a street, folds included, to `failed_translation` |
| `bot_translation(ctx, raw)` | `kind = native` for fold, check, call and `exact` for bet, raise, all-in; the token is the tree action finally played (draw-selected solver action, `raise_downgraded` call, price-guard conversion, or the LLM action that survived the Tier B check). `factor = sigma_hero(final action)` read from the **same** `NodeDense` that `on_hero_turn` read at `ctx.node_path` (never a second query), with the R8 factor floor on hero's actual combo; `range_mode = strategy`; `node_tokens = [token]`. The output validator guarantees that the token is an action of that node (R5) |
| `map_fallback(ctx, raw, br, flags)` | reads `sigma_A`, `sigma_B` from the session (or `ctx.fallback_pack` after a discarded insertion), draws `u_map` (section 8.4) and `chosen` (`rand`: `lo` iff `u_map < f`; `det`: `lo` iff `x < x*` of the bracket, section 8.1), computes `P_raw = f * sigma_A + (1 - f) * sigma_B`, fills the translated token, `node_tokens` and `response_node` from the mapped-row table of section 4.7, sets `street_mapped` via the returned kind, `range_mode = mixture` |
| `translate_limp(ctx, raw)` | section 6.4a |
| `failed_translation(ctx, raw)` | called for **every** action of a street whose session `failed` (EC-20), whatever the role. A bet, raise or all-in returns `Translation(kind = unmodelled, translated_token = raw token, node_kind = raw kind, node_to = raw.to, node_tokens = [raw token], factor = ones on non-blocked combos, x_ref = x_ref(raw, view) (M1, computed from the engine view), bracket = None, u_map = None, chosen = None, response_node = None, session = None, range_mode = none, flags = (range_unknown,))`. Recording: `xlate_kind = unmodelled`, `translation_kind = fallback`, `tree_hash` = the oracle `tree_hash` of the street's menu tree (the canonical tree JSON of `menu_id`, computable without a solve), `node_path = raw_path`, `node_to = raw_to`, `map_f` NULL, `is_limp = 0`, `session_kind = failed`, `mapped_amount_to` NULL. A human or bot fold, check or call in a failed street stays `native` (the `actions` CHECK forces `translation_kind = not_applicable` for them) with the same all-ones factor (None for a fold), `range_mode = none` and flag `range_unknown`. A bot bet, raise or all-in chosen by the failure ladder (`solverbot_mvp.md` section 6.6) is `unmodelled` as well. These row shapes satisfy every CHECK of section 10.2 as written (AT-28 inserts them) |

## 5. Bet menu `m1` and tree node amounts

### 5.1 Definition (stored as `menu_id` in every dataset row and shown in `[LEGAL]`)

| Street | First bet | Raise | All-in |
|---|---|---|---|
| Preflop (own CFR+) | node list = `PreflopSolution.actions(line)` (section 6.4). Interim values, owned by the preflop spec and all (TBD-spike): open to 250, 3-bet to 900, 4-bet to 2,100, all-in; the same at 200bb and 100bb (the 100bb all-in collapse rule of `oracle_api.md` 4.10 drops none of them) | included in the line above | node at every aggressive decision |
| Flop | 33%, 75% of pot | 2.5x the bet faced | node (decision D2) |
| Turn | 66% | 2.5x | node |
| River | 50%, 100% | 2.5x | node |

The multipliers `[2.5, 3.0, 2.25]` and the amounts 750 and 1,688 that an earlier draft of this spec derived from them, and the 900 / 2,100 placeholders in `oracle_api.md` and `spot_schema_v1.md`, are all superseded by the preflop spec. None of them is decided; nothing in this spec computes a preflop size from a multiplier. `docs/STATUS.md` records that the preflop exports that feed the flop precompute use open 250, 3-bet 875 (3.5x the open) and 4-bet 1,925 (2.2x the 3-bet), not 900 and 2,100. Under shared decision 3 the own CFR+ with the `m1` preflop block is the preflop source for `m1` rows; flop-root ranges built from the 875 / 1,925 exports are registered under their own `menu_id` (for example `m1g`, with a different `bet_menu_hash`) and never feed `m1` rows or `m1` cache keys. The 900 / 2,100 values stay TBD-spike placeholders that are hashed into `m1`, and every test (AT-26) reads the node amounts from `PreflopSolution.actions`, never from literals.

Solver strings (verified syntax in `bet_size.rs`): flop `("33%, 75%, a", "2.5x, a")`, turn `("66%, a", "2.5x, a")`, river `("50%, 100%, a", "2.5x, a")`, both players; `turn_donk_sizes = river_donk_sizes = None`. `"2.5x"` is `PrevBetRelative(2.5)`: raise-to = `round_half_away(prev_amount * 2.5)` where `prev_amount` is the street total of the bet being raised. The reduced menu `m1r` of `solverbot_mvp.md` section 4.2 has the same bet lists and `"a"` as the only raise; `menu_amounts` reads whichever preset `menu_id` names.

**`menu_id` is an immutable registry entry.** `menu_id` resolves to a preset in `oracle/menus.json` (`oracle_api.md` 4.10) that contains **every tree-affecting field**: the bet strings above, `add_allin_threshold`, `force_allin_threshold`, `merging_threshold`, `max_raises_per_street`, `rake = 0`, and the preflop menu (the engine minimum is the game constant `min_bet` of `oracle_api.md` 4.3 rule 14, section 5.3, not a menu field). Any change, including a spike result that changes a threshold, creates a new id (`m1`, then `m1.2`). A preset that any dataset row references is never edited; the registry loader fails on a hash mismatch. `tree_hash` is the oracle's blake2b-128 of the canonical `tree` JSON including `add_lines` and `remove_lines` (so for an inserted tree it covers the raw path); for preflop rows it is the hash of the canonical preflop menu JSON (section 4.2). `tree_hash` is NOT NULL on every row whose `xlate_kind` is not `native`.

### 5.2 Amount arithmetic (must match the solver bit for bit)

Definitions, postflop and street-local, with the names of `push_actions` (`action_tree.rs` lines 526-720):

| Name | Definition |
|---|---|
| `prev_amount` | `faced_to`: the opponent's street total, i.e. the bet being faced (0 when there is none) |
| `to_call` | `faced_to - actor_committed` (0 on a first bet) |
| `pot_solver` | `pot_start + 2 * (actor_committed + to_call) = pot_before + to_call`: **the pot after the actor calls**, the solver's `pot` at line 534. It equals the pot at the decision only when `to_call = 0` (first bets). Example: turn start 1,250, bet 825 faced: `pot_solver = 1250 + 2 * (0 + 825) = 2,900`, not the 2,075 on the table |
| `max_amount` | `stack_start` (opponent stack behind plus `prev_amount`; stacks are equal at a street start) |
| `min_amount` | `clamp(prev_amount + to_call, 1, max_amount)` (1 for a first bet; the 100-chip engine minimum is section 5.3) |
| `num_bets` | `aggr_count_street` of the node (the opening bet counts) |

```python
import math

def round_half_away(x: float) -> int:          # == Rust f64::round for x >= 0; Python round() is forbidden
    a = abs(x); n = math.floor(a)
    return int(math.copysign(n + (1 if a - n >= 0.5 else 0), x))   # a - n is exact in binary64, so 0.49999999999999994 -> 0
```
`round_half_away` lives in `engine/util.py`. **The existing `engine/util.py` implements it as `floor(x + 0.5)`, which returns 1 for `0.49999999999999994` (the sum rounds to 1.0 in binary64) and differs from Rust's `f64::round`; it must be replaced by the implementation above (floor, then compare `a - n >= 0.5`; executed: 0.49999999999999994 gives 0, 412.5 gives 413, 2.5 gives 3).** Tree amounts, `snap_chips` and the display percentage all import it, with one exception: where both operands are integers the integer form is used (`snap_chips = (5 * pot_before + 500) // 1000`; `P = (200 * to + pot_before) // (2 * pot_before)`; both equal the round-half-up of the exact rational, which is what `round_half_away` returns for positive values).

**`MenuSpec` and the size-string grammar.** A menu preset of `oracle/menus.json` is read into

```python
@dataclass(frozen=True)
class MenuSpec:
    bet:   dict[str, tuple[BetSize, ...]]     # street -> parsed first-bet sizes, both players
    raise_: dict[str, tuple[BetSize, ...]]    # street -> parsed raise sizes
    add_allin_threshold: float                # 0.0 in m1
    force_allin_threshold: float              # 0.15 in m1 (TBD-spike)
    merging_threshold: float                  # 0.1
    max_raises: int                           # the cap of section 5.4; -1 = no cap
    min_bet: int                              # 100: the engine minimum of section 5.3
```
The strings are parsed exactly as `bet_size_from_str` and `TryFrom<(&str, &str)> for BetSizeOptions` of `src/bet_size.rs` do (read at the pinned commit): split on `,`, trim each element, lower-case it, drop one trailing empty element, then `N%` is `PotRelative(N / 100)`, `Nx` is `PrevBetRelative(N)` (raises only, `N > 1`), `a` is `AllIn`; any other element is an error. The suffixes `c` (additive) and `e` (geometric) exist in the library and are **not implemented** by `menu_amounts`: a preset that uses them raises `NotImplementedError` at load time until a vector and an AT-05 row are added for them. The library sorts the parsed sizes; `menu_amounts` sorts amounts anyway.

`clamp(x, lo, hi) = max(lo, min(x, hi))`. `ORDER = {"bet": 0, "raise": 1, "allin": 2}` (the derived `Ord` of `enum Action` in the library: `Bet < Raise < AllIn`, then by amount, because `Fold`, `Check` and `Call` do not occur among aggressive candidates). `FOLD`, `CHECK`, `CALL` are the `Node`s of those kinds. `nodes(kept, m)` turns `(kind, amount)` pairs into `Node`s with token `f"{kind}:{amount}"` and `x = x_node(node, m)` (section 4.8).

`engine_min_normalise(kept, min_bet, max_amount)` (the CLI step of section 5.3), defined exactly: let `removed` = the non-all-in `bet` entries with `amount < min_bet`; delete them; then, if `removed` is non-empty, `min_bet < max_amount` and `("bet", min_bet)` is not already present, add `("bet", min_bet)`; re-sort by `ORDER`. **It never touches an `allin` entry**, so a stack below the minimum bet (EC-10) keeps its all-in node, and the all-in node never moves to the 100-chip bet. The added `Bet(min_bet)` does not go through the force-all-in rule again: the library's `add_line` converts only `amount == max_amount` to `AllIn` (MV-10).

`menu_amounts(view, menu, model=None) -> list[Node]` mirrors the solver's build order exactly (`push_actions`, then `merge_bet_actions`, then the CLI's engine-minimum step). Source lines are those of the pinned commit.

```python
def menu_amounts(view: StateView, menu: MenuSpec, model: ModelState | None = None) -> list[Node]:
    v = model or view                              # after a snapped/mapped action the model quantities replace the raw ones (rule P0)
    prev, c_a = v.faced_to, v.actor_committed
    to_call = prev - c_a
    pot = v.pot_start + 2 * (c_a + to_call)                          # pot_solver (line 534)
    max_amount = v.stack_start
    min_amount = clamp(prev + to_call, 1, max_amount)                # line 537
    facing = to_call > 0                                             # a bet or raise is being faced (preflop: not used, section 6.4)
    if facing and prev == max_amount: return [FOLD, CALL]            # allin_flag: facing an all-in, no raise (line 645)
    cands = []                                                       # (kind, amount)
    for s in (menu.raise_[street] if facing else menu.bet[street]):  # parsed strings, grammar above
        if s is AllIn:               cands.append(("allin", max_amount))
        elif s is PotRelative(r):    cands.append(("raise", prev + round_half_away(pot * r)) if facing else ("bet", round_half_away(pot * r)))
        elif s is PrevBetRelative(r) and facing:  cands.append(("raise", round_half_away(prev * r)))      # line 635
    # cap, oracle patch of oracle_api.md 4.3 rule 4: at a raise node with num_bets > cap every non-AllIn Raise is dropped
    if facing and menu.max_raises >= 0 and v.aggr_count_street > menu.max_raises:
        cands = [c for c in cands if c[0] == "allin"]
    thr = round_half_away(pot * menu.add_allin_threshold)            # 0.0 in m1: never fires (lines 586, 658)
    if max_amount <= (prev + thr if facing else thr): cands.append(("allin", max_amount))
    out = []
    for kind, amt in cands:                                          # clamp + force all-in (lines 665-690)
        if kind == "allin": out.append(("allin", max_amount)); continue
        amt = clamp(amt, min_amount, max_amount)
        new_pot = pot + 2 * (amt - prev)
        if max_amount <= amt + round_half_away(menu.force_allin_threshold * new_pot): out.append(("allin", max_amount))
        else: out.append((kind, amt))
    out = sorted(set(out), key=lambda c: (ORDER[c[0]], c[1]))        # dedup + Ord of enum Action: bet < raise < allin, then amount (line 697)
    kept, cur_amount = [], None                                      # merge_bet_actions (line 1067), largest first
    for kind, amt in reversed(out):
        ratio = (amt - prev) / pot
        if cur_amount is None: keep = True
        else:
            thr_ratio = ((cur_amount - prev) / pot - menu.merging_threshold) / (1 + menu.merging_threshold)
            keep = ratio < thr_ratio * (1 - 1e-12)
        if keep: kept.append((kind, amt)); cur_amount = amt
    kept.reverse()
    if not facing:                                                   # section 5.3, first bets only, after the solver built the tree
        kept = engine_min_normalise(kept, menu.min_bet, max_amount)
    return [FOLD, CALL] + nodes(kept, v) if facing else [CHECK] + nodes(kept, v)
```
Ordering facts that matter: (a) clamping and the force-all-in rule run **before** deduplication and merging, so two candidates that both turn into the all-in collapse into one node; (b) merging runs on the amounts after clamping and **before** the CLI's engine-minimum step, so a merge can never involve a normalised 100-chip bet; (c) the `merge_bet_actions` ratio uses `offset = prev_amount` and `pot = pot_solver`, and the largest action (usually the all-in) is processed first and always kept; (d) with `m1` thresholds the force-all-in rule (0.15 of the new pot) dominates and merging never fires for the 33/75, 66 and 50/100 strings; it is exercised by the synthetic test menu of MV-4.

Amount arithmetic notes:
- First bet to: `round_half_away(pot_solver * ratio)` (equal to the pot at the decision, `to_call = 0`).
- Raise to: `round_half_away(prev_amount * 2.5)`; for pot-relative raise strings (not in `m1`) `prev_amount + round_half_away(pot_solver * ratio)`.
- Clamp then force all-in: `to` is clamped into `[min_amount, max_amount]`, then a bet or raise becomes `AllIn(max_amount)` when `max_amount <= to + round_half_away(force_allin_threshold * new_pot)` with `new_pot = pot_solver + 2 * (to - prev_amount)` (`is_above_threshold`, `action_tree.rs:667-670`). The first-bet case `new_pot = pot + 2 * to` and the raise case use the same `pot_solver`.
- `merging_threshold = 0.1` (the `oracle_api.md` value); `force_allin_threshold = 0.15` (TBD-spike); `add_allin_threshold = 0.0` because all-in is explicit in the strings.

### 5.3 Engine-minimum normalisation (the solver's own minimum bet is 1 chip)

`min_amount` at a first bet is 1 in the solver. The oracle worker therefore post-processes every first-bet node (`oracle_api.md` 4.3 rule 14, cross-spec resolution v1.3: `spot.min_bet`, default 100 = the game big blind, applied after `invalid_terminals()` and reported as `tree_notes.min_bet_applied`; `min_bet` is part of the oracle cache serialisation, not of the menu hash; the vectors MV-2, MV-9 and MV-10 are oracle tests T30): any non-all-in bet below the engine minimum (100) is removed with `remove_line` and replaced with `add_line([..., Bet(100)])` unless 100 is already present (then it is only removed) or `100 >= max_amount` (nothing is added); an all-in node is never removed or moved, so a short stack (EC-10) keeps its all-in (`engine_min_normalise`, section 5.2; MV-9, MV-10). Raises are already clamped to the true min-raise by the solver (`min_amount = prev_amount + to_call`). A pot of 200 (EC-14, MV-2) is the usual trigger.

### 5.4 Raise cap in the tree

An **aggressive action** is a voluntary bet, raise or all-in; blinds do not count (the same count as `actions.aggr_level_before` in `hand_history_schema.md`; the preflop terminology of section 2 is unaffected). `max_raises_per_street` (default 2, TBD-spike) has exactly the meaning of `oracle_api.md` section 4.3 rule 4: the maximum number of **non-all-in `Raise` actions per street after the opening bet** (a donk bet is the opening bet); all-in stays available wherever the library offers it.

| cap | Raise-capable sequences (O opening bet, R raise, A all-in) | After the last allowed raise |
|---|---|---|
| 0 | O, then fold / call / A | n/a |
| 1 | O, R | fold / call / A |
| 2 (default) | O, R, R | fold / call / A |

So the node at which a non-all-in `Raise` is removed is the one with `num_bets > cap` (`num_bets` counts the opening bet). With cap 2 the third non-all-in raise of a street (the 4th aggressive action) is off-tree (EC-11).

Mechanism (the oracle spec decides; the semantics above are normative): by default a patch to `push_actions` skips the raise branches when `num_bets > cap`, so subtrees built by `add_line` obey the cap automatically **and the explicit inserted action itself is always kept**; the fallback is pruning with `remove_action` after `add_lines` **and `remove_lines`** (decision D18: add, then remove, then prune), with a protect-set of every `add_lines` action and its prefixes. If the pruning fallback is used, the walk takes a snapshot of the node list first and calls `remove_line` over the snapshot (so `available_actions` changing mid-walk cannot skip nodes), and afterwards `invalid_terminals()` must be empty (AT-22). The translator sends the cap unchanged and needs nothing else (section 6.2 step 4). For preflop the cap is owned by the preflop spec (open, 3-bet, 4-bet, all-in).

### 5.5 Reference chips (200bb, line: seat 1 opens 250, seat 0 calls; flop bet 375 called; turn bet 825 called)

| State | Node amounts (to) |
|---|---|
| Flop (pot 500, 19,750 behind), first bet | 165 (33%), 375 (75%), 19,750 (all-in) |
| Flop, raise vs 165 / vs 375 | 413 (412.5 rounds up) / 938 (937.5 rounds up); min raise 330 / 750 |
| Turn (pot 1,250, 19,375 behind), first bet | 825 (66%), 19,375 |
| Turn, raise vs 825 | 2,063 (2,062.5 rounds up); min raise 1,650 |
| River (pot 2,900, 18,550 behind; 20,000 - 250 - 375 - 825), first bet | 1,450 (50%), 2,900 (100%), 18,550 (all-in); this is the river of `prompt_template_v1.md` section 4.9 |
| River, raise vs 1,450 / vs 2,900 | 3,625 / 7,250 |

### 5.6 Hand-checkable test vectors for `menu_amounts` (AT-05 runs them first, then the random states)

Each vector was derived by hand from the algorithm above with `m1` thresholds (`force_allin_threshold 0.15`, `merging_threshold 0.1`, cap 2) unless stated, and re-run through a scratch Python implementation of `menu_amounts` in the round-3 revision (all ten vectors, the section 5.5 chips and the cap cases reproduce).

| ID | State | Result (to) | Why |
|---|---|---|---|
| MV-1 | Flop, pot 500, 19,750 behind, first bet | 165, 375, all-in 19,750 | 33% of 500 = 165, 75% = 375; force threshold for 375: `new_pot = 500 + 750 = 1250`, `round(187.5) = 188`, `19750 > 563`; merge thresholds not reached |
| MV-2 | Flop in a limped pot, pot 200, 19,900 behind, first bet | solver tree 66, 150, all-in 19,900; after section 5.3: **100**, 150, all-in 19,900 | 33% of 200 = 66 < 100 becomes the engine minimum; 75% = 150; EC-14 |
| MV-3 | Turn, pot 1,250, 1,000 behind, first bet | all-in 1,000 only (plus check) | 66% = 825; `new_pot = 1250 + 1650 = 2900`, `round(435) = 435`, `1000 <= 825 + 435 = 1260`, so the bet becomes the all-in and deduplicates with the explicit `a` |
| MV-4 | Synthetic menu `("40%, 45%, a", "2.5x, a")`, pot 1,000, 19,500 behind, first bet | 450, all-in 19,500 | Candidates 400, 450, all-in. Largest first: all-in kept; 450: ratio 0.45 is below the threshold, kept; 400: ratio 0.40 against `(0.45 - 0.1) / 1.1 = 0.3182`: not below, so merged away. The only vector in which merging fires |
| MV-5 | Flop, pot 500, seat 0 bet 165, seat 1 to act (19,750 behind total) | fold, call, raise 413, all-in 19,750 | `round(165 * 2.5 = 412.5) = 413`; `min_amount = 165 + 165 = 330` |
| MV-6 | Flop, cap 2: seat 0 bets 165, seat 1 raises to 413, seat 0 to act; then seat 0 raises, seat 1 to act | seat 0 node (`num_bets = 2`): fold, call, **raise 1,033**, all-in. Seat 1 node after it (`num_bets = 3 > 2`): fold, call, all-in 19,750 only | `round(413 * 2.5 = 1032.5) = 1033`; `min_amount = 413 + 248 = 661`; with cap 1 the seat 0 node already has `num_bets = 2 > 1`: fold, call, all-in |
| MV-7 | Turn, pot 1,250, 2,800 behind, seat 1 bets 825, seat 0 to act | fold, call, **all-in 2,800** (no 2,063 raise) | `pot_solver = 2900`; raise 2,063; `new_pot = 2900 + 2 * (2063 - 825) = 5376`, `round(806.4) = 806`, `2800 <= 2063 + 806 = 2869`, so the raise is forced into the all-in |
| MV-8 | Turn, pot 1,250, 19,375 behind, seat 1 bets 825, seat 0 raises to 1,700 (cap 2), seat 1 to act | fold, call, **raise 4,250**, all-in 19,375 | WE-4 continued: `prev_amount = 1700`, `to_call = 875`, `pot_solver = 1250 + 2 * 1700 = 4650`, `min_amount = 2575`, `round(1700 * 2.5) = 4250`; `new_pot = 4650 + 2 * 2550 = 9750`, `round(1462.5) = 1463`, `19375 > 5713`; the node has `num_bets = 2 <= 2` |
| MV-9 | Limped-pot flop, pot 200, **60 behind**, first bet (EC-10) | all-in 60 only (plus check) | candidates 66, 150, all-in 60 are clamped to 60; `new_pot = 200 + 2 * 60 = 320`, `round(48) = 48`, `60 <= 60 + 48`, so every candidate is the all-in and they deduplicate; `engine_min_normalise` removes no bet and never touches an all-in, so the 60-chip all-in (below the 100 minimum) stays |
| MV-10 | Limped-pot flop, pot 200, **150 behind**, first bet | **100**, all-in 150 (plus check) | 33% = 66 stays a bet (`new_pot = 200 + 132 = 332`, `round(49.8) = 50`, `150 > 66 + 50 = 116`); 75% = 150 equals `max_amount` and becomes the all-in; merge: all-in first, then 66 has ratio 0.33 below `(0.75 - 0.1) / 1.1 = 0.5909`, kept; normalise: 66 is removed and `Bet(100)` is added because `100 < 150` and it is absent; the added bet is **not** re-run through the force-all-in rule (`150 <= 100 + round(0.15 * 400) = 160` would have made it an all-in) |

## 6. Primary path: insert the real size and re-solve from the real pot

### 6.1 When it runs

Run policy `xlate_policy` (D12), chosen per run type and recorded in the hand header (`hands.xlate_policy` exists in `hand_history_schema.md`; the header also records `flop_xlate_mode` and `flop_engine`, cross-spec request in section 15). **Every gate result states the policy it used**; a result produced under `map_only` is never presented as the strength of the shipped bot.

| Run type | `xlate_policy` | Meaning |
|---|---|---|
| Human live play | `insert` | always attempt insertion; each solve is bounded by its own `time_limit_ms`; on failure EC-19 |
| Offline data generation | `insert` | same, with the offline budgets |
| GTO Wizard Benchmark runs (the AIVAT gate of shared decision 7: 5k hands for triage, 20k+ for any claim), scripted-bot arenas and duplicate matches | `insert` on turn and river (the flop follows `flop_xlate_mode`, below) | the gate opponent's off-tree sizes are answered by the same mode that ships to humans, not by the weaker pseudo-harmonic fallback, which would bias the primary strength gate. If the measured latency of a gate run is unacceptable, the explicit fallback is `insert_if_budget` (never a silent switch to `map_only`) |
| Slumbot (sanity check, not a gate) | `map_only` unless explicitly overridden | never insert. Rationale: throughput and reproducibility. At the measured 0.1 to 0.7 s per turn insertion and about 0.1 s per river insertion, plus IPC and node reads (`docs/STATUS.md`), and an off-tree share of a few percent of decisions (TBD-spike: the rate is unmeasured), a 10k-hand run would add minutes to at most a few tens of minutes of solver time (TBD-spike). The default is not a feasibility claim: switch Slumbot to `insert_if_budget` for turn and river once the Stage 0b plumbing run has recorded the real cost |
| Mixed | `insert_if_budget` | insert only while `policy_allows_insert(ctx, street)` (section 6.6) |

**Deviations from shared decision 2 and PLAN-REVIEW amendment 5.** The review makes insertion the normal handling of off-tree human sizes. This spec follows it everywhere **except** the following, which are the only places where it does not:

| Deviation | Evidence | Owner | Flip rule |
|---|---|---|---|
| (a) `xlate_policy = map_only` for **Slumbot only** | throughput and reproducibility (above); Slumbot is a sanity check, not a gate | `eval/` owner with the spec owner | after the Stage 0b plumbing run records the per-hand insertion cost, set `insert_if_budget` for turn and river when the total added wall time per 10k hands is acceptable (TBD-spike) |
| (b) **Conditional:** `flop_xlate_mode = map_only` | The default value of `flop_xlate_mode` is `insert`. It is set to `map_only` for an engine only by a **measured failure** of Stage 0a spike item S-FLOP-INS below, or while `flop_engine = gtopen` has no validated insertion path (section 6.1a). The concern behind it: a full 200bb `m1` flop tree measured 264 s (monotone) to more than 480 s (rainbow, not converged; 584 s at a 1% target) with 6 to 22 GB on the CPU (`docs/STATUS.md`). That is a **full-tree** time; a pruned flop insertion (path forced at the flop root, full turn and river subtrees below it) is a fraction of the street tree (section 6.3) and has never been measured, so comparing the 30 s budget with the full-tree time was not like with like | the SolverBot owner (the flop policy of `solverbot_mvp.md` section 6.5, which records the older `map_only` default in its open question 5 and is asked to follow this one) | **S-FLOP-INS**: at 200bb and at 100bb, on 10 boards each (single-raised pots, and 3-bet pots), force one off-tree action at the flop root (a 50% bet) and one at a raise node, build the pruned tree of section 6.2 step 4 with the full turn and river subtrees below it, and record wall time, peak RAM and achieved exploitability (target 2.0% pot) for each engine under test. `flop_xlate_mode = insert` for an engine iff the p95 wall time is at most the flop insert budget (30 s, itself a guess, TBD-spike) and the peak RAM is within the oracle's `max_memory_bytes`; otherwise `map_only` for that engine. Appended as section 3 of `docs/spike/oracle_table.md`, in the run-record JSONL schema of `oracle_api.md` 9.3 item 3 (a run stopped at a time cap is recorded `censored:true`), before week 3 (`solverbot_mvp.md` 6.5 appends section 2, the oracle owner writes section 1) |

**Prerequisite for flop insertion.** Insertion reads `sigma_A`, `sigma_B` and the fallback pack from the street's menu session or from a valid cache hit (section 6.2 step 2) **before** the replacing solve. If the flop policy provides neither (EC-20), the flop is `failed` before insertion is considered, whatever `flop_xlate_mode` says.

**Consequence of (b) when it applies:** flop `mapped` rows are never labels and are excluded from the held-out off-tree set, so that set has no flop rows unless an offline flop insertion batch (unbounded time, a few hundred spots overnight) is affordable; section 10.4 says how reports must state this. When S-FLOP-INS passes, flop rows enter the set like turn and river rows.

`policy_allows_insert` and `time_ok` are defined in section 6.6.

Per street, after the policy allows insertion:

| Street | Off-tree human aggression | Mode |
|---|---|---|
| Preflop | `preflop_resolve` with the size inserted (own CFR+, section 8.5; stub until the preflop spec exists) | insertion, budget `pf_budget_s = 5` (TBD-spike) |
| Turn, river | `solve_street` with the inserted line | insertion, target `insert_target_pot_pct = 1.0` (TBD-spike), budget turn 15 s, river 15 s (TBD-spike, equal to the SolverBot live override of `oracle_api.md` 5.3; explicit `SolveControl`, never the oracle tier defaults; the spike measured 0.1 to 0.7 s and about 0.1 s respectively, `docs/STATUS.md`) |
| Flop | `flop_xlate_mode` = `insert` (default) or `map_only` (set by S-FLOP-INS or by 6.1a) | when `insert`: target 2.0% pot, budget 30 s (TBD-spike, a guess to be replaced by the S-FLOP-INS p95) |

Fold, check and call are always on-tree: the engine action maps to the same node kind (except the preflop limp, EC-01).

Latency contract: the menu solve of `ensure_street_solve` (below) is started speculatively at the street start whenever the next actor is the human (`start_street_solve`, section 6.6), so thinking time hides it. An insertion adds a second solve after the human acts: on the turn and river the measured solve times are well under a second (plus IPC and node reads, AT-18), on the flop (when `insert`) the wait is bounded by the flop insert budget. The UI must show a "thinking" state with an elapsed timer while any translation solve runs and must never block the engine (`ui/` requirement).

### 6.1a Flop engine (`flop_engine`)

`flop_engine` in {`postflop_solver`, `gtopen`}, default `postflop_solver` for this spec (shared decision 3 names it; the translation contract was written, read from source and prototyped against it). `docs/STATUS.md` records a later owner decision (2026-10-16) to solve flops with GTOpen's CUDA engine, with these measured facts on this machine: menu `var_H` (one raise per street plus all-in; OOP flop 75%, IP flop 33/75%, turn 66%, river 50/100%) 11 to 26 s per 200bb flop (median about 21 s, 15.8 GB peak GPU memory), `var_I` (two raises per street, flop 75%, turn 66%, river 100%) 9 to 29 s, menu `v1g` (river 100% only) 10.6 to 11.4 s per flop through the server; a flop precompute is about 10 h per pot type. Consequences for this spec:

1. **These menus are not `m1`.** `var_H`, `var_I` and `v1g` each need their own `menu_id` and `tree_hash` (section 5.1: a preset that differs in any tree-affecting field is a new id); `menu_amounts` reads the preset the id names. The bit-for-bit claim of section 5.2 is about the `push_actions` of the pinned `postflop-solver`; for a GTOpen tree AT-05 must be re-run against GTOpen's own dumped action lists before the calculator is trusted for it (spike item).
2. **Deviation (b) is re-evaluated against these measurements**, not against the CPU figures alone: a GTOpen menu solve of about 10 to 30 s fits the 30 s flop budget, so a live flop menu session (and therefore live sigma reads) becomes available. Whether a pruned flop *insertion* also fits is the S-FLOP-INS measurement of section 6.1, run per engine.
3. **The insertion mechanics of sections 6.2 and 6.3 are validated for `postflop_solver` only**: `add_line` / `remove_line` on the action tree, the narrowed `w1326` input with `range_mode = hero`, `lock_current_strategy` for L-mode, one session per worker, `node_query` by history. For `gtopen` each is a spike item (does its server accept line insertion and removal, or an equivalent way to force a path; per-combo initial weights; a node read by history rather than a 90 ms node dump). Until the spike records that insertion works, `flop_xlate_mode = map_only` when `flop_engine = gtopen` (and the flop `mapped` consequences of 6.1 apply); turn and river stay on `postflop_solver` either way (sub-second, `docs/STATUS.md`).
4. **Provenance.** Every row stores the engine's commit in `solver_commit` and `tree_hash` is the engine's own hash of its canonical tree (the key includes the engine name), so rows from the two engines never mix silently. `flop_engine` is part of the hand header and of `spec_params`.
5. **Licence caveat (`docs/STATUS.md`, `docs/gtopen-licence-request.md`).** The GTOpen repository has no LICENSE file: it is an evaluation dependency only, safe for local runs and not yet for anything that is published or redistributed. The contract of this spec must not depend on GTOpen-specific behaviour: the bridge calls only the logical operations of section 4.5, and a GTOpen adapter implements them or reports that it cannot (which sets `map_only` by rule 3).
6. `oracle_api.md` predates the GPU decision (`docs/STATUS.md` next step 2); the flop-engine addendum it needs is a cross-spec request (section 15).

### 6.2 Algorithm

**`ensure_street_solve(ctx)`** (the only first solve of a street; there is no separate N-solve). Called at the top of `on_action` for every action that is not a fold and does not leave the hand without further decisions (an all-in call needs no solve). If `ctx.kind != none` it returns at once. Otherwise:

1. **Preflop:** `ctx.kind = menu_preflop`, handle = the `PreflopSolution` (section 6.4). No oracle game, no solve.
2. **Flop with the cache accelerator** (`flop_cache = true`, `solverbot_mvp.md` 6.5): look the spot up in the oracle cache. **Hit predicate** (all three must hold, otherwise the lookup is a **miss** and step 3 runs): (a) the oracle's own cache key matches, i.e. the tracked `reach_root` (peak-normalised float32) equals the cached range vectors after the oracle's own key preparation (`oracle_api.md` section 8 keys a solve on the exact vectors that were sent plus `locks_hash` and `quant_bits`; a `range_mode = hero` request floors the hero combo, so a near hit is not a hit); (b) hero's actual combo has `valid == 1` in the stored root node (a solve cached with `range_mode = exact` has no strategy for a hero combo outside the range, `E_HERO_NOT_IN_RANGE`); (c) the cached solve's `menu_id`, `tree_hash`, engine and `solver_commit` equal the context's. On a hit `ctx.kind = cache`, status `cache`, **no live game**. Node reads (`sigma_A`, `sigma_B`, hero's strategy and equity at the node) come from `cache_node` (section 4.5), repeatable within the hand. A stored node that is missing is EC-20. A cache hit is **never promoted to a live session by this spec**: the hit-with-no-session re-solve of `oracle_api.md` section 5.3 exists for `carry` and for the re-root locks of 4.7, and this spec uses neither (reach is tracked by R3 and D10, every later street gets its own `solve`, and an insertion is a fresh P-mode solve that needs only `sigma` reads from stored nodes). **This step is normative for off-tree flop actions under a cache hit (cross-spec resolution v1.3):** insertion is a fresh P-mode solve when `flop_xlate_mode[engine] = insert` (S-FLOP-INS), otherwise the action is mapped; `solverbot_mvp.md` 5 and 6.4 follow it, and the reads use `OracleClient.cache_node`. Every lookup logs `cache_lookup = {hit, reason}` with `reason` in {`hit`, `absent`, `range_mismatch`, `hero_not_valid`, `tree_mismatch`} so that the spike can compute the hit rate and decide whether `flop_cache` is worth keeping (AT-32).
3. **Otherwise (a flop miss, turn, river):** wait for the speculative `start_street_solve` future of the street (or start one) on the unmodified menu tree from `reach_root` at the tier target `street_solve_target_pot_pct` (TBD-spike), with `range_mode = hero` and the bot's hole cards (section 4.5). The flop follows the SolverBot flop policy (`solverbot_mvp.md` 6.5: preset, `m1` or `m1r`, 200bb or 100bb) and its failure ladder (6.6); the measured 200bb `m1` flop times are in section 6.1. Accepted per section 4.5 rule 3: `ctx.kind = menu`, `ctx.solve_id`, `ctx.node_path = []`; otherwise EC-20.

Hero's own decision solve at its turn is exactly this call, so no work is duplicated. A human check or on-menu bet on a fresh street therefore always has a solve (or stored nodes) to take `sigma` from, unless EC-20 applies.

**`translate_in(ctx, raw)`** classifies and dispatches. It reads `raw.view_before` only (the engine has already advanced, section 4.1). Classification precedence (rules P0 to P5, in this order):

- **P0 (which node list).** The authoritative node list is the model tree's. While `ctx.diverged` is False (no earlier `snapped` or `mapped` action on the street, or the session is `inserted`) it equals the pure-Python calculator `menu_amounts(view, menu)` (section 5.2, validated against the oracle by AT-05). While `ctx.diverged` is True it is `oracle.node_actions(ctx.solve_id, ctx.node_path)` (or the stored node for `cache`) and `ctx.model` (the street replayed in the model: `committed`, `faced_to`, `aggr_count_street`, `pot_solver`, section 4.8). `x_ref` and every node's `x` use the model's `faced_to` and `pot_solver` (`x_node(node, mstate)`), so raw chips and model chips never share a denominator; the raw `to` is compared with model node amounts.
- **P1 exact:** `raw.kind == allin`, or `raw.to` equals the `to` of a node.
- **P2 snap:** the nearest **non-all-in** aggressive node (all-in nodes are excluded, so a bet 1 chip below the stack is never snapped to the all-in), ties broken towards the lower `to`, within `snap_chips(raw.pot_before)`, and only if `node.to` is legal in the engine (`view.min_raise_to <= node.to <= view.max_to`); otherwise not snapped.
- **P3 near-all-in:** a bet or raise that is not all-in but satisfies the force-all-in rule (EC-07) goes to insertion, flag `near_allin`, bracket (top node, all-in node).
- **P4 bracket:** otherwise `bracket(nodes, x)` (section 8.2).
- **P5 dispatch:** insertion when `policy_allows_insert(ctx, raw.street)` and not `ctx.street_mapped`; on failure `timeout_fallback`; then the mapped fallback.

```
translate_in(ctx, raw):                  # raw: engine-validated bet/raise/allin by a non-bot seat
    ensure_street_solve(ctx)                                           # no-op when a solve exists
    if ctx.kind == failed:                    return failed_translation(ctx, raw)          # EC-20, section 6.5
    view = raw.view_before
    if ctx.kind == menu_preflop:   nodes, mst = preflop_nodes(ctx, view), view              # section 6.4
    elif ctx.diverged:             nodes, mst = nodes_from_session(ctx), ctx.model          # P0
    else:                          nodes, mst = menu_amounts(view, menu(ctx.menu_id)), view
    x = x_ref(raw, mst)                                                # section 8.2 (M1)
    if raw.kind == allin or raw.to in {n.to for n in nodes if n.to is not None}:
        return exact(raw, nodes)                                       # P1
    cand = sorted((n for n in nodes if n.kind in (bet, raise)), key=lambda n: (abs(n.to - raw.to), n.to))[:1]
    if cand and abs(cand[0].to - raw.to) <= snap_chips(raw.pot_before) and engine_legal(view, cand[0].to):
        return snapped(raw, cand[0])                                   # P2
    flags = ["near_allin"] if is_near_allin(raw, mst, menu) else []    # P3
    br = bracket(nodes, x)                                             # P4, section 8.2 (M2, M3)
    if policy_allows_insert(ctx, raw.street) and not ctx.street_mapped:
        t = insert(ctx, raw, br, flags)
        if t is not None:                                              return t
        flags += ["timeout_fallback"]                                  # EC-19
    return map_fallback(ctx, raw, br, flags)                           # P5, section 8
```

`insert(ctx, raw, br, flags)` (invariants I1 to I4 are in step 4). It returns a `Translation` and **never mutates `ctx`** (section 4.7):

1. **Neighbour strategy and fallback pack.** Read from the existing session (or stored nodes) **before** any replacing solve: `q = bridge.node_query(ctx, ctx.node_path, seat=raw.seat)`. `sigma_A(h)`, `sigma_B(h)` are the strategy rows of the bracket actions (section 8.2 picks the bracket; if `A` is the lower non-aggressive action, `sigma_A` is the probability of `check` at a bet node or `call` at a raise node). Also read `equity`, and the **fallback pack**: hero's `NodeDense` at the response nodes of both bracket actions (`ctx.node_path + [B.token]`, and `+ [A.token]` when `A` is an aggressive node). A discarded insertion then still has everything section 8.3 needs, even though the replacing solve destroys the session. A `None` from `cache_node` is EC-20.
2. **Raw-action factor.** `f = br.f`; `P_raw(h) = f * sigma_A(h) + (1 - f) * sigma_B(h)` (for a probability-1 bracket `f` is 0.0 or 1.0 and one term vanishes). Hero's combo floor does not apply to the human's factor. The factor is returned in the `Translation`; `on_action` appends it.
3. **Narrow the ranges to the node after the action.** `reach_node[s] = reach_now(s)` computed with the new factor included: earlier recorded factors for both seats, then `P_raw` for the acting seat (hero's `reach_now` already carries both R8 floors of the actual combo).
4. **Build the pruned tree** (`tree.add_lines`, `tree.remove_lines`) for the street from the street root. **Order contract (decision D18, normative for the oracle):** the oracle applies every `add_lines` entry first, in increasing line length, then every `remove_lines` entry, in increasing line length; only the pruning-fallback mechanism of the raise cap runs after both. The order is forced by the tree: when a street has two off-tree aggressive actions (EC-17), the second path node lives inside the subtree built by the first `add_line`, so its siblings exist only after `add_lines` has been applied, and the library's `remove_line` fails with "Action does not exist" on a line that is absent (`action_tree.rs`, `remove_line_recursive`, read at the pinned commit). A removal never deletes a path line: a sibling differs from the path action at the last token, and `remove_line` drops only added lines that start with the removed line. The grammar of a `remove_lines` entry is `[...prefix, token]` where `token` is **any** action token (`fold`, `check`, `call`, `bet:N`, `raise:N`, `allin:N`; the library's `remove_line` accepts any `Action`), because the siblings of a path action are mostly `fold`, `check` and `call`. An entry whose target is absent is a hard `E_TREE_INVALID`, never skipped (a skipped sibling would leave a second action at a prefix node and break I2). The two oracle requests (grammar and order) are in section 15; `oracle_api.md` 4.3 rules 4, 5 and 7(d) adopt this grammar and order (cross-spec resolution v1.3: any action token last in a `remove_lines` entry, every `add_lines` entry first, then every `remove_lines` entry, then the cap pruning of the fallback mechanism, an absent removal target is `E_TREE_INVALID` with `detail.reason = "remove_line"`; an `add_lines` target that already exists is still skipped and listed in `tree_notes.skipped_lines`).
   - I1. For each aggressive action `a` in `path` and for `raw`: one line `prefix_tokens + [a_token]` in `add_lines`, using the **raw amount**. "Action already exists" is accepted (the node exists; the oracle lists it in `skipped_lines`). "Invalid bet amount" means the engine accepted something the solver considers illegal: a bug, raise it. Non-aggressive path actions (check, call) are simply part of the prefix.
   - I2. At every prefix node (and at the node where `raw` itself is played), `remove_lines` removes every sibling of the path action, one entry `prefix_tokens + [sibling_token]` each. Sibling lists come from `menu_amounts` evaluated along the raw path (raw amounts, so a node inside a subtree built by an earlier `add_line` comes out right; the cap of section 5.4 applies) plus the actions that `add_lines` placed there, never from guessing. After the edit exactly one action remains at every prefix node and `invalid_terminals()` must be empty, or the oracle returns `E_TREE_INVALID`. The node after `raw` is left whole (hero's reply options).
   - I3. Earlier aggressive actions of the street (including `snapped` ones) enter the pruned tree with their **raw** amount, not the snapped node amount.
   - I4. The raise cap is applied by the oracle and never prunes the played path. Under the oracle's default patch mechanism the cap is part of tree construction, so inserted subtrees obey it automatically and **the explicit inserted action is always kept**; under the pruning fallback the oracle prunes after `add_lines` and `remove_lines` with a protect-set of every `add_lines` action and its prefixes (`oracle_api.md` 4.3 rule 4). Either way a `raw` that is itself the `(cap + 2)`-th non-all-in aggressive action (EC-11) survives, and the node after it offers fold / call / all-in only. The translator sends `max_raises_per_street` unchanged and removes nothing for the cap itself (AT-22, AT-22b).
5. **Solve (P-mode).** `oracle.start_street_solve(..., reach_root = reach_node, hero_hand = hero's cards, add_lines, remove_lines, target_pot_pct = insert_target_pot_pct, time_limit_ms = insert_budget_s * 1000)` then `wait` (section 6.6); live solves are exact (`quant_bits = None`, `prune_below = live_prune_below`, default 0). Accept per section 4.5 rule 3; otherwise return `None` (the caller maps; `rematerialise` runs when the street needs the menu tree again, section 6.5).
6. **Session switch.** The `Translation` carries `SessionSwitch(kind = inserted, solve_id, tree_hash, node_path_prefix = raw tokens of the street path before raw)` and `node_tokens = [raw token]`; `on_action` frees the old handle and sets `ctx.node_path = prefix + [raw token]`, `diverged = False`. The prefix nodes have one action each, so `play()` does not multiply weights (`if node.num_actions() > 1`) and the narrowed ranges pass through unchanged (verified, section 12.1). Hero's `strategy()`, `action_ev_net` and `equity` at the node after `raw` come from `node_query` on the new handle when hero is to act.
7. Result `Translation{kind: "inserted", ...}` with `bracket`, `x_ref`, `f`, `fallback_pack` (kept for the audit; unused on success), flags. Later on-menu actions walk the new subtree; a second off-tree action repeats this procedure with the pruned session as `ctx.solve_id`.

### 6.3 Why pruning, and the lock-based equivalent (L-mode)

- Pruned mode (P-mode, default, D3 and D13): prefix nodes keep one action, the tree is a fraction of the street tree, and ranges are passed as initial weights. The bridge calls the oracle's `solve` with `tree.add_lines`, `tree.remove_lines` (any action token as last token, applied after the adds, D18) and `spot.ranges.*.w1326 = reach_node`; no new oracle op is needed, but the two oracle requests of section 15 (remove grammar, line order) are.
- Relation to `oracle_api.md` section 4.7 (`ensure_session`, decision D5 there): that path re-solves the street from its root with `add_lines` and **re-root locks on the bot's own earlier decisions**, and leaves the **human's** actions unlocked. The human's range at an inserted off-menu node is then whatever the equilibrium gives a size outside its strategy (near zero, arbitrary tie-breaks), which is the rejected alternative below (`oracle_api.md` 4.7 item 6 handles a zero-reach real action on its live path with a villain lock, range unchanged, `approx_range`, degraded; it never maps to a nearest node there, and nearest-node mapping is only a cached-lookup fallback). P-mode encodes the bot's earlier decisions in the narrowed ranges (hero's recorded factors play the role of the re-root locks) and narrows the human's range by `P_raw`; so P-mode is intended to equal 4.7 plus a modelled human range (not yet shown: AT-12). The two give different ranges, labels and `tree_hash` for the same off-tree spot, which is why `ensure_session` must not be used for translation. Cross-spec request (section 15): `oracle_api.md` states that the translation bridge uses `solve` with `add_lines`, `remove_lines` and narrowed ranges, keeps 4.7 as the L-mode reference and the path for callers without tracked ranges, and points `E_NODE_UNREACHABLE` at EC-19. In P-mode `E_NODE_UNREACHABLE` can only occur when a narrowed range is empty (`range_collapsed`); only then does EC-19 map (the range-unchanged rule of 7.2 item 5 and `oracle_api.md` 4.7 item 6 is the one rule for both paths).
- L-mode: keep the whole street tree with the inserted line and use the oracle's `locks` field (`lock_current_strategy` underneath; `oracle_api.md` 4.3 rule 8). **At every prefix node, lock each combo to `factor(h)` on the path action and `1 - factor(h)` on one non-path action of the same node (any legal sibling); combos with `factor = 0` get 0 on the path action and 1 on the sibling.** Here `factor(h)` is the recorded factor of the acting seat at that node, including `P_raw` at the inserted node. This is intended to make `weights()` after `apply_history` equal the P-mode `reach_node` (the equivalence is (TBD-spike) until AT-12 passes), because `lock_current_strategy` takes one `actions x private_hands` vector per node, normalises it per hand, and leaves a hand unlocked when all its entries are <= 0. A lock to probability 1 does not narrow anything (every combo would keep full weight): P-mode and an "all ones" lock solve different games. L-mode costs a full-tree solve, so it is used (a) as the reference implementation in AT-12, and (b) if a tree cannot be pruned because `invalid_terminals()` is non-empty.
- Prototype evidence, stated precisely: on a river tree (pot 1,250, 5,000 behind, menu `50%,100%,a / 2.5x,a`, inserted `Raise(1400)` after `Bet(625)`) with ranges un-narrowed (`factor = 1` everywhere: full ranges in P-mode, probability-1 locks in L-mode) the two modes differed by at most 0.0000 per private hand. That validates the pruning mechanics only. The solve accuracy of that run was not logged, and two independently converged DCFR solves of one game are not guaranteed to agree to 4 decimals at 1% exploitability. Whether narrowed factors agree is untested; AT-12 measures it with recorded accuracy. Locking only the inserted node and not the root differs, because seat 0's root reach is then re-optimised: lock every prefix node.
- Rejected alternative: leave the inserted size unlocked and let the solver pick the range that bets it. In equilibrium a size that is not part of the strategy gets near-zero frequency and arbitrary tie-breaks, so the range of a human who actually bet it would be meaningless.

### 6.4 Preflop interim contract (`PreflopOracle`)

Stage 0b needs preflop on day 1, because flop ranges depend on the preflop factors. This section is the interim contract until the preflop spec exists; it depends only on `PreflopSolution` of `oracle_api.md` section 6.5.

```python
class PreflopOracle(Protocol):                      # thin view of PreflopSolution; the only preflop dependency of this spec
    def actions(self, line: tuple[str, ...]) -> tuple[str, ...]: ...    # oracle_api.md 6.5 spelling: "fold","call","raise:250","raise:900","raise:2100","allin:N"
    def strategy(self, line: tuple[str, ...]) -> np.ndarray: ...        # float32[169, n_actions] of the ACTOR at `line`, columns = actions(line)
    def class_of_combo(self) -> np.ndarray: ...                         # int16[1326] -> class id 0..168 (oracle_api.md 6.1 item 3)
    def menu_hash(self) -> str: ...                                     # blake2b-128 of the canonical preflop menu JSON
```
`line` is the preflop token list. The bridge builds it from raw tokens with the boundary conversion of section 4.2 (`raise:N`, `allin:N`, `call`); the adapter also accepts the key spelling of `solverbot_mvp.md` section 6.1 (`open:N`, `3b:N`, `4b:N`, `allin`), deriving the name positionally from the raise count (the first aggressive action is `open`, the second `3b`, the third `4b`, an action with `to == S` is `allin`). A provider that returns `open:250` where `PreflopSolution` returns `raise:250` is therefore interchangeable (AT-24).

Rules:
1. `ensure_street_solve` on the preflop returns the `PreflopSolution` handle: `ctx.kind = menu_preflop`, `ctx.node_path` is the preflop line, and **no `oracle.solve` call and no time budget** exist.
2. **Menu nodes come from `PreflopSolution.actions(line)`**, never from a multiplier: `preflop_nodes(ctx, view)` maps each token to a `Node` (`to` from the token, `to = S` for `allin`) and computes `x` with M1 on the preflop pot (the blind is the first bet). `menu_amounts` is not called for the preflop.
3. Interim node amounts (all TBD-spike, owned by the preflop spec; identical at 200bb and 100bb except the all-in amount `S`). `docs/STATUS.md` records that the exported lab ranges use 250 / 875 / 1,925, not 900 / 2,100. Under shared decision 3 the `m1` preflop block (250 / 900 / 2,100, all-in, collapse 40% of the stack, hashed into `bet_menu_hash`) is normative for every `m1` row and the own CFR+ is its source; flop-root ranges built from the 875 / 1,925 exports are registered under their own `menu_id` (for example `m1g`) and never feed `m1`. AT-26 reads the amounts from `PreflopSolution.actions`:

| Line | Actor | Tree actions |
|---|---|---|
| root | seat 1 (SB) | fold, raise 250, all-in `S` (a limp `call` is not a tree action, EC-01) |
| raise 250 | seat 0 (BB) | fold, call, raise 900, all-in |
| raise 250, raise 900 | seat 1 | fold, call, raise 2,100, all-in |
| ... raise 2,100 | seat 0 | fold, call, all-in |
| any all-in | the other seat | fold, call |
| `call` at the root (the limp) | seat 0 (BB) | check, raise `iso` (250), all-in: the limped-pot node of section 6.4a |

   **Small stacks and the all-in collapse (the one preflop collapse rule of `oracle_api.md` 4.10, restated because the stub and the tests need it; cross-spec resolution v1.3).** A raise node with target `to` at a stack of `S` chips becomes the all-in node iff `to >= S` or `to * 100 >= collapse_allin_pct_stack * S` (default `collapse_allin_pct_stack = 40`, the percent rule of `oracle_api.md` 4.10 and `PreflopSolution.actions`); duplicates are removed. The postflop `force_allin_threshold` rule applies postflop only: the earlier preflop form `S <= to + round_half_away(force_allin_threshold * new_pot)` and its thresholds (`S <= 325`, 1,170, 2,730) are withdrawn. Resulting lists (expected values of AT-26; the all-in node `S` is always present where a raise node exists):

| `S` | SB root | BB vs open 250 | SB vs 3-bet 900 | BB vs 4-bet 2,100 |
|---|---|---|---|---|
| 20,000 and 10,000 | fold, raise 250, all-in S | fold, call, raise 900, all-in S | fold, call, raise 2,100, all-in S | fold, call, all-in S |
| 3,000 (40% = 1,200) | fold, raise 250, all-in S | fold, call, raise 900, all-in S | fold, call, all-in S (the 4-bet to 2,100 is above 1,200 and collapses) | n/a (the SB's all-in gives the BB fold / call) |
| 1,000 (40% = 400) | fold, raise 250, all-in S | fold, call, all-in 1,000 (the 3-bet to 900 is above 400 and collapses) | n/a | n/a |
| 150 (1.5 big blinds) | fold, all-in 150 (the open to 250 is at least the stack; a limp is EC-01) | n/a | n/a | n/a |


4. Factors: `factor1326[h] = strategy[class_of_combo[h], column(token)]`; for a mixture `P_raw = f * column(A) + (1 - f) * column(B)` with the same expansion (the copy rule of section 7.2 item 1: the class probability is copied to every combo of the class). The preflop prior is `reach_root[seat] = 1.0` on all 1,326 combos (reach mass 1).
5. The preflop-to-flop handoff uses our `reach_now` (section 7.2), not `PreflopSolution.reach169`; on-tree they agree to float precision (AT-23, AT-26).
6. `tree_hash` of every non-native preflop row is `menu_hash()`. There is no raise cap parameter: the line enumeration decides, and a 5-bet that is not the all-in node is off-tree (EC-03).
7. `preflop_resolve` stays the stub of section 8.5 (insertion); until it exists every preflop off-tree action takes the fallback column of EC-01 to EC-03.

### 6.4a Limped pot (the continuation after an SB limp)

EC-01 sends a limp through `translate_limp`. This section fixes what happens next, so that the flop ranges of a limped pot are defined. The BB behaviour itself is the **limp provider** of `solverbot_mvp.md` section 6.1 (owner of the numbers, all TBD-spike); this spec owns the node list, the factors' shape and the record.

1. **State.** After the limp (`mapped`, flag `limp`; or `inserted` once `preflop_resolve` exists) the context stays `kind = menu_preflop` with `ctx.node_path = ["call"]` (the engine token of the limp; `node_tokens = ["call"]`, section 4.7) and the BB, seat 0, to act. `preflop_nodes(ctx, view)` for that line returns the **limped-pot node**: `check`, `raise:<iso>`, `allin:S` with `iso = 250` (the limp provider's iso-raise size, a menu size; the engine minimum is 200: PokerKit gives min raise-to 200 after an SB limp, section 3.1; an earlier review draft suggested 400, which is not a legal min-raise at 50/100 blinds) and `x` by M1 on `pot_solver = pot_before + to_call = 200 + 0`: `x(raise 250) = (250 - 100) / 200 = 0.75`, `x(all-in S = 20,000) = 99.5`. `tree_hash = menu_hash()`.
2. **BB factors.** `p_check(h)` and `p_raise(h)` come from the limp provider (`solverbot_mvp.md` 6.1 item 2: the top `limp_iso_pct` classes raise, the rest check; the all-in column is 0). For a human BB the factor is a model of that seat, `range_mode = mixture`: `check` factor `max(p_check(h), pf_track_floor)`, raise factor `max(p_raise(h), pf_track_floor)` with `pf_track_floor = 0.02` (`solverbot_mvp.md` 6.1, TBD-spike); for a bot BB the factor is the provider's 0/1 decision with the R8 floor on the actual combo, `range_mode = strategy`. A human BB check is `native` (check by anyone).
3. **A raise over the limp by the human BB.** Any size is classified with the ordinary machinery over the limped-pot node list (P1 to P4; `snapped` is allowed when within `snap_chips`), but, unless it equals a node (`exact`, factor `p_raise`) or is within `snap_chips` of one (`snapped`), is **`mapped`** in v1 (no `preflop_resolve` for limped pots; flag `limp_pot`, `street_mapped` after it): `bracket` over {check (A = 0), raise 250, all-in S}. Examples (`x` by M1, `pot_solver = 200`): a raise to 200 has `x = 0.5`, bracket (check, raise 250), `f = ((0.75 - 0.5) * 1) / (0.75 * 1.5) = 0.2222`; a raise to 300 has `x = 1.0` and the WE-7 bracket (raise 250, all-in), `f = 0.8728`. The factor is the usual mixture `P_raw = f * column(A) + (1 - f) * column(B)`; for a bracket whose upper node is the all-in column (all zeros) a zero total mass falls under rule 7.2 item 5 (`range_collapsed`, factor 1.0 on valid combos). The bot's reply is the limp provider's: it continues with its top `limp_continue_pct` classes and never re-raises (`solverbot_mvp.md` 6.1 item 5), so its node list is {fold, call} and its rows are `native`, `session_kind = menu_preflop`.
4. **Flop ranges.** The reach vectors are the products of the recorded factors as always (R3, D10): SB `P_limp(h)` (a model proxy, `sigma_fold` at the root), then the BB's check factor. Illustration with the fixed-chart provider of `solverbot_mvp.md` 6.1 (SB limps the classes it would fold, about the bottom 40% by class count; BB iso-raises the top 25% and checks the rest, class-count masses, TBD-spike): flop root pot 200, `reach_sb` mass about 0.40 and `reach_bb` mass about 0.75, each a fraction of the uniform prior (section 7.1); after an iso-raise to 250 and an SB call the flop root has pot 500, `reach_bb` mass about 0.25. These are class-count approximations; AT-33 recomputes the vectors independently and compares at 1e-4.
5. **Tree for the flop.** Limped-pot flops use `solve_kind = limp_range` (`solverbot_mvp.md` 6.1 item 6) with the engine-minimum normalisation of section 5.3 (MV-2, EC-14).

### 6.5 Failure semantics (D15)

| Failure | Detected at | Outcome |
|---|---|---|
| The street's menu solve fails: `E_WORKER_DEAD`, `E_MEMORY_BUDGET`, `E_TREE_TOO_LARGE`, second `E_NUMERIC`, `status = cancelled` or `time_limit` above `accept_pot` | `ensure_street_solve` | `ctx.kind = failed` (EC-20): the factor of every action of the street is the all-ones vector on non-blocked combos, `range_mode = none`, flag `range_unknown`; hero's decisions use the failure ladder of `solverbot_mvp.md` section 6.6 (rung 3 heuristic if no rung recovers); bet, raise and all-in rows are `unmodelled` and the other rows `native`, with the shapes of section 4.8; hero decision rows of the street have label weight 0 (section 10.3 rule 3); later streets carry `range_inherits_unknown` |
| `status = cache` and the needed stored node is missing (`cache_node` returns `None`) | any `node_query` | same as above |
| `E_NO_SESSION` (stale `solve_id`, worker restarted) | any query | `rematerialise(ctx)` once; if it fails, `failed` |
| Insertion fails (EC-19) | `insert` step 5 | map with the fallback pack; `rematerialise(ctx)` before any later query on the street needs the menu tree |

`rematerialise(ctx)`: re-issue the street's menu solve from `ctx.reach_root` (`kind = menu`) and keep `ctx.node_path` (menu paths exist in the menu tree by construction; a diverged street's model tokens are menu tokens). Measured solve time: under a second on the turn and river (`docs/STATUS.md`; the cost of a whole rematerialise, with IPC, tree rebuild and node reads, is not measured: TBD-spike); on the flop it is a full flop solve, so a `cache`-kind flop never rematerialises (it reads stored nodes) and a live flop that needs it pays the flop policy's cost under the flop ladder. A failed rematerialise is `failed`.

A crash of the oracle worker mid-street (AT-28) therefore never leaves a factor undefined: either the session is rebuilt or the street is `failed`.

### 6.6 Asynchronous solves and time accounting

- **Asynchronous API.** `start_street_solve(...) -> SolveFuture` issues the `solve` request and returns at once; `wait(future, timeout_ms) -> SolveHandle` blocks; `cancel(future)` sends `cancel` (`oracle_api.md` 4.1 item 8; the worker answers with its normal response and `status = cancelled`). The oracle allows one request in flight per worker except `cancel`, so a worker serves one future at a time; the bridge never issues a second `solve` to a worker whose future is unfinished.
- **Speculative start.** `open_street` (section 11) calls `start_street_solve` for the menu tree whenever the next actor is the human; `ensure_street_solve` waits on that future; `finish_hand` cancels it if it is still pending (section 6.7).
- **Human acts early.** When a human action arrives and the speculative future is unfinished, the bridge waits up to `spec_wait_cap_s[street]` (default = the street's insert budget, TBD-spike). If it is still running it sends `cancel` and uses the best-so-far game when `exploitability_pot <= accept_pot` (flag `spec_cancelled`), otherwise EC-20. The wait counts towards `street_spent_s`.
- **Memory.** The replacing solve drops the old game before it allocates the new one (`oracle_api.md` 4.3 rule 7(b); a validation error under 7(a) leaves the held session alive, so no `rematerialise` is needed then); the bridge has already read the arrays it needs (insert step 1). A cancel does not keep the unfinished game.
- **Time accounting.** `street_spent_s` = the sum of `solve_ms / 1000` of this street's insertion solves **plus** the time the engine thread was blocked in `wait` on the speculative solve. Time hidden by the human's thinking is not counted.

```python
def time_ok(ctx, street):
    return ctx.street_spent_s + insert_budget_s[street] <= street_budget_s[street]

def policy_allows_insert(ctx, street):
    if ctx.xlate_policy == "map_only":                       return False
    if street == "flop" and flop_xlate_mode[flop_engine] != "insert": return False   # deviation (b), section 6.1 and 6.1a
    if street == "preflop" and not preflop_resolve_available(): return False
    if ctx.xlate_policy == "insert_if_budget":               return time_ok(ctx, street)
    return True                                              # "insert"
```

### 6.7 Re-entrancy and cancellation (D19)

While a translation solve runs (up to 15 s on the turn) the engine thread is blocked in `wait`. The rules for everything that can arrive in that window:

1. **One in-flight action.** The engine accepts at most one in-flight `on_action`. The public entry (`engine.submit_action(raw)`, used by the UI, the Slumbot adapter and the other adapters) sets `busy` before any work and clears it in a `finally`; a submission that arrives while `busy` is True returns `BUSY` immediately **without touching any state** (no `apply`, no record, no `ctx` change). The hero's own decision (`on_hero_turn`) runs on the same thread and calls the internal `on_action` directly.
2. **Other UI requests.** A take-back, a reset, a new hand or a page reload received while `busy` is also answered `BUSY`; the UI keeps the pending action visible and shows the thinking timer (section 6.1). A take-back after the translation completed is the UI's business and is out of scope here (v1 has none).
3. **Slumbot client timeouts.** The Slumbot adapter has no human in the loop: it does not submit while an action is in flight, and a server-side timeout during a long translation is the adapter's `external_error` (the hand is aborted and counted, `hand_history_schema.md`; the default policy `map_only` makes this rare, section 6.1).
4. **Cancellation.** The speculative-start future is cancelled when the hand ends (`finish_hand`, section 11) and when a fold ends the street early; a future that belongs to a street that is already over is cancelled by `close_street`. A cancelled solve never keeps its game (section 6.6 Memory). The bridge never leaves a `SolveFuture` unowned: `ctx.future` is the only reference and `finish_hand` and `new_street` clear it.
5. AT-35 tests rules 1 and 4.

## 7. Range tracking

### 7.1 What a range is

`reach[seat]`: float32[1326], entry = probability that the seat reaches this node holding that combo, from the prior and every action so far, **unnormalised** (so that total mass can be audited), entries in `[0, 1]` (the solver's `check_weight` rejects other values). Combos blocked by the board have weight 0. The prior is 1.0 on every combo at the start of the hand. Absolute mass is a **fraction of the uniform prior**: `reach_mass[seat] = sum(reach[seat]) / 1326 * 2^log2_scale[seat]` (`log2_scale` accumulates the street-boundary renormalisation), so it is 1.0 at the hand start and only decreases (every factor is at most 1 and dead-card zeroing only removes mass). `reach_mass_*` in the records is this value measured from the hand start; index 0 and 1 are the **seats**.

### 7.2 Street boundaries

1. Preflop to flop: the preflop solution is over 169 hand classes. **The class's reach probability is copied to every combo of the class** (not divided among them; combo multiplicity is one entry per combo; `oracle_api.md` section 7.1 does the same), then combos that share a card with the flop are zeroed. Identity (AT-23): before zeroing, `sum over combos of reach = sum over classes of reach169[c] * n_c` with `n_c` = 6 (pair), 4 (suited), 12 (offsuit). This is the range-handoff step whose 1% mass test lives in the oracle spec. In this spec's tracking the 169 -> 1,326 copy already happens per action (section 6.4 item 4: every factor is expanded through `class_of_combo`), so at the street boundary only the dead-card zeroing remains; AT-23 tests the copy-and-zero step as an isolated function, the same code the oracle spec's handoff uses.
2. Flop to turn or turn to river: `reach_end[seat] = reach_now(seat)` after the street-ending action (the call or the check back), then zero every combo containing the new card (`zero_dead`). `reach_root` of the next street is `reach_end / max(reach_end)` (`renormalise`: renormalise to peak 1.0 so float32 does not underflow); the discarded scale is accumulated in `log2_scale[seat]`. **Collapse at the boundary.** If after `zero_dead` a seat's maximum is 0 (every combo of a tiny range holds the new card), `open_street` replaces that seat's reach by **1.0 on every combo not blocked by the new board** (the same replacement as item 5; the pre-zeroing vector would contain only blocked combos in exactly this case and would give `E_RANGE_EMPTY`), sets `delta_log2_scale = 0` for it and adds flag `range_collapsed` to the record of the street-closing action (an `UPDATE` of the row written by `record`, in the same transaction). Hero's seat cannot collapse: its actual combo is never on the board and R8 keeps its reach positive. AT-34 deals a card that zeroes every combo of a tiny range.
3. If the solved game spans streets (flop root with the whole tree resident), the solver does the same internally: `play(card_id)` on a chance node reassigns weights and zeros hands that hold the dealt card (`assign_zero_weights`). The two routes must agree (AT-09).
4. Hero's own range after a hero action uses the **oracle's** strategy for the action actually played, `sigma_hero(a; h)`, never the LLM's choice. Tier B overrides, price-guard conversions (section 8.3), `raise_downgraded` and Tier A out-of-support actions therefore update the range with the solver action that was finally played. **R8:** (i) the factor of hero's actual combo is `max(sigma_hero(a; actual), hero_floor)` with `hero_floor = 1e-3` (TBD-spike); (ii) after `reach_now(hero)` is computed, the entry of the actual combo is floored at `hero_floor * max(reach_now(hero))`, the oracle's own rule for `range_mode = hero` (the oracle floors the combo's max-normalised weight once per solve, so several floored factors in a row, which each pass rule (i), could still leave the tracked reach far below what the solved game uses). The flag `hero_combo_floored` is set when `sigma_hero(a; actual) < hero_floor` **or** when floor (ii) binds. Other hero combos keep their exact `sigma` and their exact product reach. Draw-selected solver actions (Tier B/C) have positive probability for the actual combo by construction, so the floor never binds for them.
5. **Skipped update.** If the played action has zero solver mass for every combo (after R8 this cannot make hero's own range empty, but it can empty a human mixture), or a range's mass after an update falls below `range_floor = 1e-6` (TBD-spike; when the solve is quantised, `range_floor` is raised to at least the quantisation step `1 / (2^b - 1)`) of its pre-action mass, the update is **skipped**: the recorded factor is **1.0 on every valid (non-blocked) combo** (not zeros, not the previous reach), `range_mode = none`, flag `range_collapsed`.

### 7.3 Per-action range factors

For every action `i` in the hand the engine stores `factor[seat_i]` (float32[1326]; 0.0 for combos with `valid == 0`, except hero's actual combo, R8). The range after the action is `reach_before * factor`. All factors are read from the session **before** the action is appended to `node_path` and before any replacing solve.

| Action | Factor for seat `p`, combo `h` | `range_mode` |
|---|---|---|
| On-tree (`exact`, `snapped`) | `sigma_p(action; h)` at that node, from the solved game (`strategy()` at the node before `play`) | `strategy` |
| `inserted` or `mapped` aggressive | `P_raw(h) = f * sigma_A(h) + (1 - f) * sigma_B(h)` (for a probability-1 mapping `f = 0` or `f = 1`; for the limp, `P_limp(h)`, EC-01) | `mixture` |
| Fold | not needed (hand over) | `none` |
| Check or call by the human at a node reached off-tree | `sigma_p(check or call; h)` from the pruned game | `strategy` |
| Bot action | `sigma_hero(final action; h)` (D5) with the actual-combo floor (R8) | `strategy` |
| Skipped update (7.2 item 5) | 1.0 on valid combos | `none` |
| Failed session (EC-20) | 1.0 on non-blocked combos | `none` |
| Preflop | `strategy[class_of_combo[h], column]` (section 6.4 item 4), or the mixture of two columns | `strategy` / `mixture` |

Identity checked by AT-10: for a size equal to a node amount, `P_raw = sigma_node`; for an interior size, `sum_h reach(h) * P_raw(h) = f * mass_A + (1 - f) * mass_B` (also after a `mapped` action: `sum reach_now = reach_before * (f * mass_A + (1 - f) * mass_B)`, which is what distinguishes R3 from a sampled branch). Mass monotonicity (`reach_mass` never increases) is asserted within a street and across street boundaries (zeroing only removes mass), with a relative tolerance of 1e-5 for the float32 renormalisation. The only exceptions are rows flagged `hero_combo_floored` (the floors may add at most `hero_floor * max(reach)` of mass at hero's actual combo) and `range_collapsed` (a collapsed range is replaced by the uniform non-blocked vector); AT-10 skips exactly those rows.

Note the semantics: the factor is the probability that **the equilibrium model** of this seat takes the (mixed) action, not a model of the actual human. Stage 4 exploitation (archetype locks via `lock_current_strategy`) is the only place a different model enters.

## 8. Fallback: pseudo-harmonic mapping

### 8.1 Formula (Ganzfried and Sandholm 2013)

For an observed size `x` between two tree sizes `A < x < B`, in pot units, the probability of treating it as `A` is

```
f_{A,B}(x) = ((B - x) * (1 + A)) / ((B - A) * (1 + x))        # P(map to A);  P(map to B) = 1 - f
median x* = (A + B + 2AB) / (A + B + 2)                       # deterministic variant maps x < x* to A
```
It is derived from the clairvoyance game in which the caller continues with probability `1/(1+x)`; it satisfies boundary (`f(A) = 1`, `f(B) = 0`), monotonicity, and is Lipschitz in `x`, `A` and `B`. **On scale invariance:** the paper defines it formally as `f_{kA,kB}(kx) = f_{A,B}(x)` and states that all its mappings satisfy it, but its own pseudo-harmonic formula does not (for `A = 0.33`, `B = 0.75`, `x = 0.5`, `f = 0.5278`; the same triple scaled by `k = 2`, i.e. (0.66, 1.5, 1.0), gives 0.4940). The paper never states what the unit is; its A = 0, B = 1 example (check to a pot-sized bet, section 6) and its pot-1 clairvoyance game (section 3.1) read as the pot, so this spec **interprets** the paper as taking the pot as the unit, and follows that reading: `x`, `A` and `B` are always chip amounts **divided by the pot**, so multiplying all chips and the pot by `k` changes nothing (AT-06). The paper's checks: `A = 0, B = 1, x = 0.25` gives `0.6`; `A = 0.1, B = 1, x = 0.25` gives `0.733`; median for `A = 0, B = 1` is `1/3`.

```python
def ps_harmonic_f(A, B, x):                  # callers pass A = 0.0 when the lower action is a check or call
    assert 0 <= A < B and A <= x <= B
    return ((B - x) * (1 + A)) / ((B - A) * (1 + x))
```

### 8.2 Units and bracket rules (this spec's decisions)

- **M1 (units).** `x_ref = (to - faced_to) / pot_solver` for first bets (`faced_to = 0`, so `to / pot`) and for raises, with `pot_solver` the pot after the actor calls (section 5.2). For first bets this is the paper's setting. **For raises it is this spec's own convention** (the increment over the faced bet as a fraction of the pot after calling); the paper defines the mapping for bets into a pot and does not derive it for raises, and no pot denominator exists for the solver's `PrevBetRelative` raise. It is validated by AT-16 and AT-17 (TBD-spike). Tree nodes are converted with the same formula (`x_node(node, mstate)`), with `mstate` the raw view or, while `ctx.diverged`, the model state (rule P0). (Preflop: the SB open to 250 has `faced_to = 100`, `actor_committed = 50`, `pot_before = 150`, `pot_solver = 150 + 50 = 200`, `x = (250 - 100) / 200 = 0.75`.)
- **M2 (lower bracket).** The lower end is `A = 0`, the non-aggressive action (check at a bet node, call at a raise node), **only if the node has that action**. If the node has no non-aggressive continuation (preflop seat 1 root without a limp node) and `x` is below the smallest aggressive node, `x` maps to that node with probability 1: `Bracket(lo = None, hi = that node, f = 0.0)`, `map_lo_to` NULL, `map_hi_to` = that node.
- **M3 (upper bracket).** `B` is the smallest tree size above `x`; the all-in node always exists (D2), so a bracket always exists. If it did not, the action is `above_top`: `Bracket(lo = largest node, hi = None, f = 1.0)`, map to the largest node with probability 1 and set flag `above_top`.
- **M4 (sampling; decision D17).** `mapping_mode = rand` in play (the randomised mapping with a reproducible draw, section 8.4) and `det` (the deterministic median variant of section 8.1) in regression fixtures and stored test cases. `solverbot_mvp.md` section 5 uses this mode and drops its deterministic wording for live play (cross-spec request in section 15); open question 6 keeps the evidence.
- **M5 (ranges).** The range factor always uses the expectation `f` (section 7.3), never the sampled branch.
- **M6 (one mapping per street).** After a `mapped` action, `ctx.street_mapped = True`, `ctx.kind` stays `menu` (or `cache`), `ctx.diverged = True`, and insertion is disabled for the rest of the street; later off-tree actions on the street are mapped as well, classified (rule P0) against the model nodes `oracle.node_actions(ctx.solve_id, ctx.node_path)` and `ctx.model`, with `node_path` extended by the tokens of the mapped-row table of section 4.7. A raw action that matches a model node exactly is `exact` in model terms.
- **M7 (response node).** Section 8.3.

### 8.3 Responding after a mapped action

The hero never answers a real bet from a node where the street has already ended in the tree. The response node `n_r` is:

| Chosen branch | Response node `n_r` | Flag |
|---|---|---|
| `hi` (upper bracket `B`) | node `B` | none |
| `lo`, and `A` is an aggressive tree node | node `A` | none |
| `lo`, and `A = 0` (check or call), in any position | node `B` | `degenerate_lo` |
| no upper bracket (`above_top`) | the largest node | `above_top` |

Reason for the third row: `A = 0` leaves no hero decision after it when the human is IP and bets after hero's check (IP's check ends the street in the tree), or when the human raises and is mapped to a call (the street ends). Even where hero would have a node (human OOP bets, mapped to a check), that node is a check/bet decision, not a response to a bet. In all `A = 0` cases the response comes from node `B` (with the price guard below). The range factor is still the `P_raw` mixture (M5); `chosen = "lo"` is recorded together with a separate `response_node` in the translation record (section 4.7 table). Hero's response exists and is legal for every (human position x bet or raise x chosen lo or hi) combination (AT-19). Hero's strategy at `n_r` comes from the live session when it exists, otherwise (a discarded insertion, a `cache` flop) from the fallback pack or stored nodes of section 6.2 step 1.

Hero then draws and finalises its action from the strategy at `n_r` exactly as in the normal pipeline. The tree action becomes a real engine action:

| Tree action at `n_r` | Real action |
|---|---|
| fold | fold (the guard may convert it, below) |
| call | call at the real price (the guard may convert it, below) |
| bet / raise to `w'` (the node's own amount) | `raise to w'` iff `engine.legal_aggressive_range()` contains `w'`; otherwise `call` with flag `raise_downgraded` |
| all-in | all-in (real stack) |

No re-expression to a computed chip amount exists in v1 (the bot only plays amounts of its tree, R5; a computed re-expression is a later experiment). The hero's `[LEGAL]` in a fallback state is the node's action list filtered by the engine, with `call` showing the real price, and the displayed percentage is the true ratio of the real pot. A `raise_downgraded` call updates hero's range with `sigma(call)` and floors the actual combo (R8, EC-21).

**Price guard (fold/call only).** Let `r` be the node whose bet hero faces at `n_r` (`B` in the `hi` and degenerate cases, `A` for `lo` with an aggressive `A`) and `delta = raw.to - r.to` (signed chips: positive when the real size exceeds the node). `node_query` returns **`ev_net`** (`oracle_api.md` D8: fold is `-ev_baseline`, every other action is net chips of the hand; the solver's raw convention with fold = 0 is audit-only). The guard therefore compares the call and fold actions **of the same node**, which is independent of the convention (the difference is the same in both):

```
D(h) = ev_net_call(h) - ev_net_fold(h) + delta * (2 * eq(h) - 1)     # chips; ev_net_fold is read from the fold row of the same NodeDense
# eq(h) = equity(hero)[h] at n_r (against the model range at n_r); the extra delta each side adds is won with probability eq
if tree action is call and delta > 0 and D(h) < 0:  play fold   (flag price_guard_fold)
if tree action is fold and delta < 0 and D(h) > 0:  play call   (flag price_guard_call)
```
A nut hand (eq near 1) never folds to a larger bet; a bluff-catcher with eq below 0.5 folds when `delta` is large enough (AT-20). The guard does not touch raises. Using raw equity against the model range instead of realised equity against the actual range is a simplification (TBD-spike: compare with realised equity). **`call_price_guard = off` by default (TBD-spike)**: it is switched on only after AT-25 (sign and magnitude against an inserted re-solve) passes. The guard is mapped-fallback machinery, so its default affects only unlabelled rows.

### 8.4 Reproducible draw

`u_map = (int.from_bytes(sha256(f"hh-xlate-v1|{deal_key}|{seq}").digest()[:8], "big") >> 11) / 2**53`, where `deal_key = f"{deal_seed}:{deal_index}"` is the deal identity of `hand_history_schema.md` (`deals.deal_seed` and `deals.deal_index`; the same string as the `deal_key` of `eval_variance.md` 2.1 and `solverbot_mvp.md` 2.1) and `seq` is the hand-global action sequence number of section 4.1. For an external deal (Slumbot, GTO Wizard: `deal_seed` NULL, no duplicate pairs possible) `deal_key = f"{external_service}:{external_ref}"` as in `hand_history_schema.md` 3.4 (Slumbot: `external_ref = f"{slumbot_session_id}:{hand_no}"`; GTO Wizard: `gto_wizard:{ref}`); the earlier `"ext:" + external_ref` rule is withdrawn, and the string is called `deal_key` in all specs (`hand_history_schema.md`'s `deal_seed` is the `session_seed` of `eval_variance.md` and `solverbot_mvp.md`). The draw is a pure function of the deal identity and the position in the hand, **never of `hand_uid`, `session_uid` or `master_seed`**, so both legs of a duplicate pair draw the same `u_map` at the same position (common random numbers; requirements 1 to 4 of `hand_history_schema.md` section 3.4, whose `schema_meta.rng_algo_default` names the winner for the *action* draw). `u_map` uses its own domain prefix (`hh-xlate-v1`), so it is independent of the action draw and is never reused for it; the earlier text that called it "the same construction" as the `[RNG]` draw is withdrawn, because the formula it quoted (`master_seed|hand_uid|seq`) is the one `hand_history_schema.md` withdrew. Branch `A` is chosen iff `u_map < f`. `u_map` is computed and stored for **every** `mapped` row, including the limp (no bracket, draw unused) and probability-1 maps (`f = 0.0` always chooses `hi`; `f = 1.0` always chooses `lo`). A different `deal_seed` or `deal_index` changes `u_map`; a different `hand_uid` does not (AT-15).

### 8.5 Preflop (stub interface, blocked on the preflop spec)

The preflop module (`oracle_api.md` section 6) is a 169-class CFR+ with no range narrowing or locking. Until a preflop spec defines the limp subtree and `preflop_resolve`, all preflop off-tree actions use the fallback column of EC-01 to EC-03 (section 6.4 gives the interim menu and the `PreflopOracle` view). The stub interface lets the postflop work proceed:

```python
def preflop_resolve(prefix: Sequence[str],                       # tokens before the inserted action
                    reach169: tuple[np.ndarray, np.ndarray],     # float[169] per seat after the prefix factors AND P_raw / P_limp
                    inserted: RawAction, *, budget_s: float) -> "PreflopSubgame | None": ...

@dataclass(frozen=True)
class PreflopSubgame:
    responder_seat: int
    actions: tuple[str, ...]                 # tokens at the node after `inserted`
    strategy: np.ndarray                     # float32[169, n_actions], the responder
    ev_net_chips: np.ndarray                 # float32[169, n_actions], net from hand start
    exploitability_bb: float
    status: str
```
Semantics: solve only the subtree below the node after `inserted`, with the narrowed `reach169` as the root reach (the same range-narrowed subgame idea as P-mode). It never re-solves, and never changes, the strategy of earlier nodes; so it cannot move the SB root strategy that produced the range. `P_raw` for the inserted size (or `P_limp`) comes from the already-solved `PreflopSolution` (`strategy(line)` at the node), expanded 169 -> 1326 by copying (section 7.2). Return `None` on budget exhaustion.

- Units: for seat 0 facing an open to 250, a 3-bet to 750 has `faced_to = 250`, `pot_before = 350`, `actor_committed = 100`, `pot_solver = 350 + 150 = 500`, `x = (750 - 250) / 500 = 1.0`.
- Limp: classified before `native()`. With `preflop_resolve` available the limp is `inserted`, flag `limp`, `map_f` NULL, `is_limp = 1`, and, like every inserted row, follows R6 (it is a label). Without it the limp is `mapped` with flag `limp`: factor `P_limp(h) = sigma_fold(h)` of seat 1 at the preflop root (a crude proxy: hands that would otherwise fold; alternative `sigma_fold + 0.5 * sigma_open`, TBD-spike) and seat 0's reply from the limp provider (`solverbot_mvp.md` section 6.1, node list of section 6.4a); `map_u` is recorded, `map_chosen` is NULL. **A limp handled by the mapped fallback is never a label; once `preflop_resolve` exists the limp is inserted and follows R6.** What happens after the limp (the BB's option, a raise over the limp, the flop ranges) is the limped-pot contract of section 6.4a.

### 8.6 Worked examples (all verified numerically; 200bb)

| ID | Spot | Real action | `x_ref` | Bracket (A, B) | `f` | Result |
|---|---|---|---|---|---|---|
| WE-1 | Flop, pot 500, seat 0 first, nodes 165 / 375 / 19,750 | seat 0 bets 250 | 0.500 | 0.33, 0.75 | 0.5278 | 52.8% node 165, 47.2% node 375; median x* = 0.5114 (255.7 chips) |
| WE-2 | same | seat 0 bets 100 (minimum bet) | 0.200 | 0 (check), 0.33 | 0.3283 | 32.8% check, 67.2% node 165; x* = 0.1416. Response from node 165 (`degenerate_lo`) when the draw is `lo` |
| WE-3 | same | seat 0 bets 1,000 | 2.000 | 0.75, 39.5 (all-in) | 0.5645 | 56.5% node 375, 43.5% all-in. A shove-heavy outcome for a 2x overbet is exactly why insertion is primary |
| WE-4 | Turn, pot 1,250: seat 1 bets 825, `pot_before = 2,075`, `pot_solver = 2,900`, nodes call / raise 2,063 / all-in 19,375 | seat 0 raises to 1,700 | `(1700-825)/2900 = 0.3017` | 0 (call), 0.4269 | 0.2253 | 22.5% call, 77.5% raise 2,063; min-raise 1,650 gives `x = 0.2845`, `f = 0.2597`. A `lo` draw responds from node 2,063 (`degenerate_lo`: the call ends the street) |
| WE-5 | River, pot 2,900, 18,550 behind (nodes 1,450 / 2,900 / 18,550) | seat 0 bets 4,350 | 1.500 | 1.0, 6.3966 (all-in) | 0.7259 | 72.6% node 2,900, 27.4% all-in |
| WE-6 | River, nodes 1,450 / 2,900 | seat 0 bets 2,030 | 0.700 | 0.5, 1.0 | 0.5294 | 52.9% node 1,450, 47.1% node 2,900 |
| WE-7 | Preflop, interim menu (section 6.4), seat 1 at the root: nodes raise 250 (`x = 0.75`) and all-in 20,000 (`x = (20000 - 100) / 200 = 99.5`) | seat 1 raises to 300 | `(300 - 100) / 200 = 1.000` | 0.75, 99.5 (all-in) | 0.8728 | 87.3% node 250, 12.7% all-in: a small deviation can already put a visible share on the shove, one more reason `preflop_resolve` is the target |

For WE-4 under insertion the factor is `P_raw(h) = 0.2253 * sigma_call(h) + 0.7747 * sigma_raise2063(h)`, and the pruned tree has seat 1 at its bet node and seat 0's single action `Raise(1700)`. Hero's menu below the raise follows the cap of section 5.4: the human's raise is the first non-all-in raise (`num_bets = 2 <= cap = 2`), so with the default cap 2 hero's node offers **fold / call / `Raise(4250)` / all-in 19,375** (1,700 x 2.5 = 4,250; MV-8), the same shape as the uncapped prototype river tree of section 12.1. Only after one further raise would the node be fold / call / all-in; a cap of 1 would give fold / call / all-in here.

## 9. Translating out: the bot's own sizes

1. The bot's candidate actions are exactly the action list of the tree the decision was solved on (`oracle.node_actions`), in `[LEGAL]` order: fold, check, call, bets ascending, all-in last. No other size can be played; the LLM's output is validated against this list, and anything else triggers the fallback "draw-selected solver action" (rule 7 of the output format). In a fallback state the list is the response node's, filtered by the engine (section 8.3).
2. Each candidate is validated by the engine before it is offered: `state.can_complete_bet_or_raise_to(to)` for aggressive actions. A failure is a bug and fails the contract test (AT-14).
3. Display. The `[LEGAL]` text is **owned by `prompt_template_v1.md` section 4.9**: `fold`, `check`, `call <add>`, `bet <to> (<P>%)`, `raise <to> (<X.XX>x)`, `allin <to>`. This spec fixes only the numeric semantics:

| Quantity | Definition |
|---|---|
| `to` | the actor's street total after the action (integer chips) |
| `call` amount | `add` = chips added |
| `P` (bets) | `round_half_away(100 * to / pot_before)`, with `pot_before` the pot before the bet; in integers `(200 * to + pot_before) // (2 * pot_before)` |
| `X` (raises) | `to / faced_to`, two decimals (preflop the blind counts as the first bet) |
| true ratio | if normalisation (section 5.3) changed a nominal size, `P` is the true ratio of the clamped amount (a clamped 33% of a 200 pot displays 50%) |

The UI shows its own labels (UI-only, not part of the prompt): `Bet 825 (66% pot, 8.25 bb)`, `Raise to 2063 (2.5x)`, `All-in 19375`, `Call 825`, with big blinds to at most two decimals. Amounts are always integer chips, never rounded for display (only the percentage and multiple are). AT-14 compares numbers (`to`, `add`, `P`, `X`), not strings.
4. Engine action = `complete_bet_or_raise_to(to)` for bet, raise and all-in; `check_or_call()`; `fold()`. For Slumbot, `incr` = `slumbot_token` (`k`, `c`, `f`, `b{to}`).
5. The menu `m1` is fixed per run. Menu randomisation (for training diversity) happens in data generation only and is recorded in `menu_id`; the bot never jitters sizes at play time.
6. Bot actions are never classified by `translate_in`: they are `native` (fold, check, call) or `exact` (bet, raise, all-in) by construction, taken straight from the tree action list (section 11).

### 9.5 Slumbot adapter

Slumbot supplies the cards and the opponent's actions, so the local deal seed does not drive the hand. The engine runs in `explicit` mode (section 4.6).
1. **Cards and engine construction (fallback protocol; cross-spec resolution v1.3).** `solverbot_mvp.md` 4.1 and 11.3 name the `"????"` open mode (the opponent's hole cards are PokerKit's unknown placeholder, which cannot collide with a board card, so no rebuild is needed) as the adapter of record; items 1 and 2 are the fallback protocol if a PokerKit upgrade stops accepting `"????"`, and items 3 to 5 apply to both. Slumbot reveals only the bot's hole cards, and the board street by street, but PokerKit needs both hole hands dealt before any action. The opponent therefore holds **placeholder hole cards**, and a placeholder can collide with a later server board card. In PokerKit 0.7.7 such a collision is **not** a `ValueError`: dealing a card that is already in play only emits a `UserWarning` ("not recommended to be dealt", verified by executing it) and the state is silently inconsistent. The adapter therefore never keeps a placeholder across a board reveal:
   - It keeps the decoded action history and the board known so far. At the start of the hand, and again **each time a new street's cards arrive** (at most three rebuilds per hand), it rebuilds the PokerKit state from scratch: create the state (section 2), `deal_hole` in `hole_dealee_index` order (hero's cards to the hero's seat, the placeholder pair to the other seat), replay the decoded actions, and at every street boundary `burn_card("??")` then `deal_board(<server cards>)`.
   - The placeholder pair is the two lowest card ids that are neither hero's hole cards nor in the known board, re-chosen at each rebuild, so it cannot collide with any card known at that moment. Between rebuilds `apply` runs on the live state.
   - Showdown evaluation by the engine is never used for Slumbot (the opponent's cards are unknown); the server's `winnings` is authoritative and chip conservation is checked against it. Test runs set `warnings.simplefilter("error")` so any duplicate-card deal raises (AT-27).
2. After each response, decode the `action` string (section 2 grammar), diff it against the local history, and replay the new opponent tokens in order through `on_action` with `role = "slumbot"`. A street-closing token ends in `close_street` (section 11), which needs no cards. **The adapter never calls `engine.deal_next_board()` itself**: the next board arrives only in the next response. When a response carries new board cards, the adapter first rebuilds the PokerKit state as in step 1 (the rebuild already deals the street into the new state, including its burn) and then calls `open_street(board_cards, engine_already_dealt=True)` once, which does `zero_dead`, `renormalise`, `new_street` and the speculative solve start. Local and offline runs have the cards at once and `on_action` calls `open_street(None)` itself. A rebuild replays the decoded actions onto a fresh PokerKit state only and **never touches `ctx`, the factors or `log2_scale`**. The response replaces nothing silently: a mismatch between the decoded history and the local one is a bug and aborts the hand.
3. Every outgoing action is pre-validated by the engine (Q1, section 12.2). If the server rejects a pre-validated action, abort the hand, log it and count it (the Stage 0b plumbing run expects zero, open question 10).
4. Slumbot runs use `xlate_policy = map_only` by default (section 6.1, deviation (a)); the hand header records it, so a Slumbot result is never read as the strength of the insert-mode bot.
5. **All-in call and settlement (cross-spec resolution v1.3).** On an all-in call (and when the server reports the hand over) the adapter does **not** call `run_out()` and never uses the engine showdown (the opponent's cards are placeholders): it calls `finish_hand` and records the Slumbot action string. The payoff and every validation use the server's `winnings`, checked by the post-hand closed-mode rebuild of the full deal that `solverbot_mvp.md` 11.3 performs once the server has revealed the opponent's cards (AT-08, AT-27). The hand header records `xlate_policy = map_only` for Slumbot and `insert` for GTO Wizard.

### 9.6 Other adapters (GTO Wizard, scripted bots)

The GTO Wizard Benchmark client and the scripted bots of `solverbot_mvp.md` section 11.2 call the same `on_action` contract with `role = 'gtow'` or `'scripted'`. Their wire formats and size sets are owned by the eval specs (`eval_variance.md`, `solverbot_mvp.md` section 11); each adapter converts its action format into `RawAction` through `engine.make_raw` and decodes sizes into integer street totals. `xlate_policy` defaults to **`insert`** on turn and river for both (the flop follows `flop_xlate_mode`, section 6.1): the GTO Wizard AIVAT run is an evaluation gate (shared decision 7) and must be played by the same mode that ships to humans; only Slumbot, a sanity check, defaults to `map_only`. The hand header of every gate run records `xlate_policy = insert`, `flop_xlate_mode` and `flop_engine`; `insert_if_budget` is the explicit fallback if latency is unacceptable, never a silent `map_only`. The DDL `role` values `gtow` and `scripted` exist for them.

## 10. Recording

### 10.1 Translation record (JSON, one per action)

The numbers below are illustrative and internally consistent (turn, pot 1,250, raw raise to 1,700; the acting seat 0's reach mass falls, seat 1's does not).

```json
{"hand_uid": "s-20261016a-h413", "seq": 9, "street": "turn", "seat": 0, "role": "human",
 "raw": {"kind": "raise", "to": 1700, "added": 1700, "faced_to": 825, "pot_before": 2075, "stack_before": 19375, "slumbot_token": "b1700"},
 "xlate": {"kind": "inserted", "menu_id": "m1", "tree_hash": "b3f1c2d94a7e0586f1a2c3d4e5f60718", "xlate_policy": "insert",
           "session_kind": "inserted",
           "node": {"kind": "raise", "to": 1700, "was_on_menu": false},
           "raw_path": "check bet:825 raise:1700", "node_path": "check bet:825 raise:1700", "translated_token": "raise:1700",
           "x_ref": 0.3017, "map_lo": {"kind": "call", "x": 0.0}, "map_hi": {"kind": "raise", "to": 2063, "x": 0.4269},
           "f": 0.2253, "u_map": null, "chosen": null, "response_node": null,
           "solve_id": "s-81f2", "solve_ms": 540, "exploitability_pot_pct": 0.9, "exploitability_chips": 11.25, "exploitability_node_pct": 0.30,
           "quant_bits": null, "prune_below": 0.0,
           "range_mode": "mixture", "reach_mass_before": [0.412, 0.388], "reach_mass_after": [0.093, 0.388],
           "reach_ref": ["9c1e5a0b7d3f42688a1b0c2d4e6f8091", "5d7a1c3e9b2f4468a0c1e3d5f7a90b2c"], "factor_ref": "0a2c4e6f81b3d5f7092a4c6e8f1b3d5a",
           "flags": []},
 "versions": {"pokerkit": "0.7.7", "solver_commit": "9d1509f", "engine": "e-0.1"}}
```
`exploitability_pot_pct = 100 * exploitability_pot` (the oracle's fraction of the street-root pot, here 1,250: 0.9% is 11.25 chips); `exploitability_node_pct = 100 * exploitability_chips / pot_at_node_after_raw` (3,775 here). `reach_mass_*` are fractions of the uniform prior (section 7.1), index = seat. `reach_ref` are the content hashes of `reach_now(0)` and `reach_now(1)` **after** this action, `factor_ref` the hash of this action's factor vector (section 10.4).

Fields for the other kinds: `exact` and `snapped` carry `node` equal to the matched menu node (and `x_ref`); `mapped` additionally sets `u_map` (always, section 8.4), `chosen` (`"lo"` or `"hi"`, absent for the limp), `response_node` (the token of the node hero answers from, different from the chosen bracket when `degenerate_lo`; the token columns follow the mapped-row table of section 4.7) and `solve_id` null (or the menu session id, null for a `cache` session); `native` (fold, check, call by anyone) carries `node` only; **bot bets, raises and all-ins are `exact`** (section 9 rule 6, section 4.2) and carry the matched `node` and `x_ref` like any exact row; `unmodelled` (section 4.8) carries `node` equal to the raw action, `x_ref`, flag `range_unknown` and no bracket.

### 10.2 DDL

`action_translation` extends `actions` of `hand_history_schema.md` one-to-one for every non-blind row. `hand_id` is `hands.hand_id`; the text key `hand_uid` of `RawAction` is `hands.hand_uid`.

```sql
CREATE TABLE action_translation (
  hand_id        INTEGER NOT NULL,
  seq            INTEGER NOT NULL,                                 -- = actions.seq (0-based, blinds are seq 0 and 1)
  street         TEXT    NOT NULL CHECK (street IN ('preflop','flop','turn','river')),
  seat           INTEGER NOT NULL CHECK (seat IN (0,1)),          -- 0 = BB/OOP postflop, 1 = SB/button
  role           TEXT    NOT NULL CHECK (role IN ('human','bot','slumbot','gtow','scripted')),
  raw_kind       TEXT    NOT NULL CHECK (raw_kind IN ('fold','check','call','bet','raise','allin')),
  raw_to         INTEGER,                                          -- street total after the action, NULL for fold/check/call
  raw_added      INTEGER NOT NULL,
  faced_to       INTEGER NOT NULL,
  pot_before     INTEGER NOT NULL,
  stack_before   INTEGER NOT NULL,
  slumbot_token  TEXT    NOT NULL,                                 -- 'k','c','f','b1700'
  xlate_kind     TEXT    NOT NULL CHECK (xlate_kind IN ('native','exact','snapped','inserted','mapped','unmodelled')),
  translation_kind TEXT  NOT NULL CHECK (translation_kind IN ('exact','inserted_live','nearest_node','fallback','not_applicable')),  -- derived, section 4.2
  xlate_policy   TEXT    NOT NULL CHECK (xlate_policy IN ('insert','map_only','insert_if_budget')),
  session_kind   TEXT    NOT NULL CHECK (session_kind IN ('menu','cache','inserted','menu_preflop','failed')),   -- ctx.kind the action was translated against
  menu_id        TEXT    NOT NULL,
  tree_hash      TEXT,                                             -- oracle blake2b-128 (postflop) or the preflop menu hash (section 4.2); non-null unless native
  raw_path       TEXT    NOT NULL,                                 -- street-local raw tokens up to and including this action
  node_path      TEXT    NOT NULL,                                 -- tokens in the session tree after this action's appended tokens (sections 4.2, 4.7)
  translated_token TEXT  NOT NULL,                                 -- the bracket token for mapped rows (check/call for degenerate_lo)
  node_kind      TEXT    NOT NULL,                                 -- fold|check|call|bet|raise|allin, describes translated_token
  node_to        INTEGER,                                          -- tree amount of translated_token; = raw_to for exact/inserted; NULL for check/call/fold
  x_ref          REAL,
  map_lo_kind    TEXT CHECK (map_lo_kind IN ('check','call','bet','raise','allin')),
  map_lo_to      INTEGER, map_lo_x REAL,                           -- NULL for a lower action with no amount and for probability-1 mappings
  map_hi_to      INTEGER, map_hi_x REAL,
  map_f          REAL,                                             -- P(map to lo); 0.0 for the probability-1 mapping to the upper node; 1.0 for above_top
  is_limp        INTEGER NOT NULL DEFAULT 0 CHECK (is_limp IN (0,1)),
  map_u          REAL, map_chosen TEXT CHECK (map_chosen IN ('lo','hi')),   -- map_u is stored for EVERY mapped row (limp included); map_chosen is NULL for the limp
  response_node  TEXT,                                             -- token of the node hero answers from (mapped only)
  solve_id       TEXT, solve_ms INTEGER, exploitability_pot_pct REAL, exploitability_chips REAL, exploitability_node_pct REAL,
  quant_bits     INTEGER, prune_below REAL,                        -- NULL/0 for live solves; the offline settings otherwise (section 4.5)
  range_mode     TEXT    NOT NULL CHECK (range_mode IN ('strategy','mixture','none')),
  reach_mass_before_0 REAL, reach_mass_before_1 REAL, reach_mass_after_0 REAL, reach_mass_after_1 REAL,   -- fractions of the uniform prior, index = seat (section 7.1)
  reach_ref_0    TEXT, reach_ref_1 TEXT, factor_ref TEXT,          -- blake2b-128 hex of float32[1326] blobs in the content-addressed store (section 10.4)
  flags          TEXT    NOT NULL DEFAULT '[]',                    -- JSON list from the vocabulary in 10.3
  pokerkit_ver   TEXT NOT NULL, solver_commit TEXT NOT NULL,
  PRIMARY KEY (hand_id, seq),
  FOREIGN KEY (hand_id, seq) REFERENCES actions(hand_id, seq) ON DELETE CASCADE,
  CHECK ((xlate_kind IN ('mapped','inserted')) = (map_f IS NOT NULL OR is_limp = 1)),   -- bracket recorded for both; the limp has none
  CHECK ((xlate_kind = 'mapped') = (map_u IS NOT NULL)),                                -- the draw is stored for every mapped row, and only for mapped
  CHECK ((xlate_kind = 'mapped' AND is_limp = 0) = (map_chosen IS NOT NULL)),           -- a bracketed mapped row has a chosen branch; the limp does not
  CHECK (is_limp = 0 OR xlate_kind IN ('mapped','inserted')),
  CHECK (xlate_kind = 'native' OR tree_hash IS NOT NULL),
  CHECK (xlate_kind <> 'unmodelled' OR (session_kind = 'failed' AND map_f IS NULL AND map_u IS NULL AND is_limp = 0 AND range_mode = 'none'))   -- section 4.8: a failed street's bet, raise or all-in. The rows of section 4.8 satisfy the five checks above as written, so none of them is relaxed
);
-- node_path is unbounded TEXT; a value longer than 200 characters is stored and logged as a warning, not rejected (section 4.2)
CREATE TABLE translation_audit (        -- filled offline after the hand, for inserted and mapped rows only (procedure below)
  hand_id INTEGER NOT NULL, seq INTEGER NOT NULL,
  ev_loss_mapped_bb REAL, ev_loss_inserted_bb REAL, resolve_exploitability_pot_pct REAL,
  audit_tier TEXT NOT NULL,
  PRIMARY KEY (hand_id, seq),
  FOREIGN KEY (hand_id, seq) REFERENCES action_translation(hand_id, seq) ON DELETE CASCADE);
```
**Audit procedure** (the same computation as AT-16; one row per `inserted` or `mapped` row, none for `exact` and `snapped`): re-solve the inserted tree at the inserted state from the stored `reach_ref` blobs at the audit tier (`audit_tier`, default 0.3% pot, TBD-spike), then per hero combo `h`:
- `EV_best(h)` = the best `action_ev_net` at the node hero faced, `/ 100` chips per bb;
- `ev_loss_mapped_bb` = reach-weighted (hero `reach_now`, valid combos) mean of `EV_best(h) - EV(h, response played)` for a **mapped** row, where the mapped response's node raise `w'` (when engine-legal) is added by `add_line` so that it has an EV; **NULL for an inserted row** unless the audit run also computes the would-be mapped response (`audit_would_map = true`);
- `ev_loss_inserted_bb` = the solver gap of the inserted solve: the reach-weighted regret of the inserted strategy evaluated in its own tree, in bb (bounded by about twice the exploitability); filled for both kinds;
- `resolve_exploitability_pot_pct` = `100 * exploitability_pot` of the audit re-solve.

The audit job (entry point, inputs, outputs and time cap in section 10.5) writes one row per `inserted` or `mapped` row; `exact`, `snapped`, `native` and `unmodelled` rows get no audit row.

### 10.3 Rules and flag vocabulary

1. `raw_*` columns are what the engine replay needs: replaying only raw rows through PokerKit reproduces stacks and result exactly (AT-13). Translation columns are never needed for replay.
2. The prompt's `[HISTORY]` shows raw amounts and never mentions translation. After an insertion the hero's `[LEGAL]` lists the amounts of the inserted tree at the real pot.
3. **Label eligibility and weight** are a function of the stored rows and flags; there is no stored `label_weight`. The function is the SQL view below, which the dataset spec materialises into its own `dataset_sources` weight column (cross-spec request, section 15) and which AT-28 and AT-13 query. For a hero (`role = 'bot'`) decision row `b` the weight is **0** if, on the same hand and street, any earlier translation row `p` (`p.seq < b.seq`) is `mapped` (this covers a mapped limp, every `timeout_fallback` that ended mapped, and the `street_mapped` follow-ons) or carries flag `range_unknown`, or if `b` itself carries `range_unknown`; **0.5** (`snapped_label_weight`, TBD-spike) if none of that holds and an earlier row of the street is `snapped`; **1.0** otherwise. Later streets carry `range_inherits_mapped` or `range_inherits_unknown` and stay eligible (R6); an `unmodelled` row is always accompanied by `range_unknown` and so gives weight 0. Table-mode `[SOLVER]` lines for a `mapped` state are preceded by a `src=mapped f=<f>` marker line in logged hands.

```sql
CREATE VIEW v_label_weight AS
SELECT b.hand_id, b.seq,
  CASE
    WHEN b.flags LIKE '%"range_unknown"%'
      OR EXISTS (SELECT 1 FROM action_translation p
                 WHERE p.hand_id = b.hand_id AND p.street = b.street AND p.seq < b.seq
                   AND (p.xlate_kind = 'mapped' OR p.flags LIKE '%"range_unknown"%'))   THEN 0.0
    WHEN EXISTS (SELECT 1 FROM action_translation p
                 WHERE p.hand_id = b.hand_id AND p.street = b.street AND p.seq < b.seq
                   AND p.xlate_kind = 'snapped')                                          THEN :snapped_label_weight   -- 0.5
    ELSE 1.0
  END AS label_weight
FROM action_translation b
WHERE b.role = 'bot';
```

Flag vocabulary (the only values allowed in `flags`):

| Flag | Meaning |
|---|---|
| `limp`, `min_raise`, `sub_menu`, `between_menu`, `overbet`, `above_top`, `near_allin`, `short_allin`, `short_stack`, `cap_exceeded` | the edge-case class (section 3.2) |
| `snap_applied` | `snapped` |
| `degenerate_lo` | chosen `lo` with `A = 0`; response from node `B` (8.3) |
| `timeout_fallback` | insertion attempted and discarded (EC-19) |
| `street_mapped` | classified under rule M6 |
| `raise_downgraded` | a node raise was illegal in the engine and became a call |
| `price_guard_fold`, `price_guard_call` | the guard changed hero's action |
| `range_collapsed` | the update was skipped (7.2 item 5), or a range collapsed at a street boundary and was replaced by the uniform non-blocked vector (7.2 item 2) |
| `range_inherits_mapped` | an earlier street of the hand had a `mapped` action |
| `range_unknown` | the street's session failed (EC-20); factors are all-ones; set on every row of the street, including the `unmodelled` ones |
| `range_inherits_unknown` | an earlier street of the hand had `range_unknown` |
| `hero_combo_floored` | R8: hero's actual combo factor was raised to `hero_floor`, or its tracked reach to `hero_floor * max(reach)` |
| `spec_cancelled` | the speculative solve was cancelled and its best-so-far game used (EC-22) |
| `limp_pot` | a raise by the BB over an SB limp (section 6.4a); always `mapped` |

### 10.4 Training use (R6)

| `xlate_kind` of the preceding state | SFT / DAgger label? | Held-out "off-tree" set? |
|---|---|---|
| native, exact | yes | no |
| snapped | yes, weight 0.5 (`snapped_label_weight`, TBD-spike) | no |
| inserted | yes (real pot, real size, solved ranges) | yes |
| mapped | no (and no label for any later hero decision on the same street) | evaluation only, via `translation_audit` |
| unmodelled (failed street) | no (weight 0 for every hero decision of the street, `range_unknown`) | no |

**Persisted state.** A label for an inserted or mapped state depends on the narrowed ranges built from `P_raw` (from live, non-bit-reproducible solves) and on hero's reach in `[RANGES]`; scalar reach masses alone cannot reproduce it. Every hero decision row and every `inserted` or `mapped` translation row therefore stores `reach_now[0]` and `reach_now[1]` (after the action) as float32[1326] little-endian blobs in a content-addressed store (key = blake2b-128 hex of the bytes, value = zstd of the bytes; the store and its retention belong to `hand_history_schema.md`, cross-spec request) and keeps the hashes in `reach_ref_0`, `reach_ref_1`; the action's own factor is stored the same way (`factor_ref`). A dataset row carries `menu_id`, `tree_hash`, `raw_path` and these hashes, so that its `[LEGAL]` list can be rebuilt (it depends on the raw path, which `menu_id` alone does not capture) **and** its solve can be re-run from the stored ranges (AT-30). Training/serving skew checks and DAgger re-solves read the same blobs.

**Held-out off-tree set and the flop.** Flop `mapped` rows are excluded (they exist only where deviation (b) of section 6.1 applies, or after a flop `timeout_fallback`). Any report that uses the off-tree set must state which streets it covers and how many rows each street has; with `flop_xlate_mode = map_only` for the engine in use and no offline flop batch it covers preflop (when `preflop_resolve` exists), turn and river only; with `flop_xlate_mode = insert` (S-FLOP-INS passed) it also covers the flop.

The off-tree set is generated with the same code: sample an on-menu prefix, sample a human-like size, run `ensure_street_solve` plus insertion (offline settings of section 4.5: `range_mode = floored` where the hero hand is unknown, quantisation and pruning recorded), and label every hero combo. Size sampler (TBD-spike): 50% log-uniform in pot fractions on `[0.10, 3.0]`, 40% from round numbers `{0.25, 0.33, 0.5, 0.66, 0.75, 1.0, 1.5}` of the pot with +/- 3% noise, 10% shoves and near-shoves; raises from `{2x, 3x, 4x}` the faced bet. The same sampler with seed `20261016` builds the spot lists of AT-16 and AT-17.

### 10.5 Translation audit job (`eval/translation_audit.py`)

The audit of section 10.2 is a batch job, not a hook in the hand loop.

| Item | Definition |
|---|---|
| Entry point | `python -m eval.translation_audit --db <path> --tier 0.3 --limit N [--seed S] [--would-map]` (`--tier` = `audit_tier` in % of the street-root pot; `--limit` = maximum rows; `--seed` orders the sample; `--would-map` also fills `ev_loss_mapped_bb` for inserted rows) |
| Inputs | `action_translation` rows with `xlate_kind in ('inserted','mapped')` that have no `translation_audit` row yet; the `reach_ref_0`, `reach_ref_1` blobs from the content-addressed store (section 10.4); hero's hole cards from the deal of the hand (`hands.deal_id`, `deals.hole_a` or `hole_b` per `hands.button_side` and the bot's seat); `tree_hash`, `raw_path`, `menu_id` of the row. A row whose blobs are missing is skipped and counted, never guessed |
| Outputs | one `translation_audit` row per processed row (the columns of section 10.2). **Idempotent**: the primary key is `(hand_id, seq)`, so there is one audit row per translation row: re-running skips rows that already have one and never rewrites it; a re-audit at another tier needs the explicit `--replace` flag, which overwrites the row and records the new `audit_tier` |
| Time cap | `--limit` rows and a per-row cap of `2 x insert_budget_s` of the street; at the turn and river rates of `docs/STATUS.md` a row takes seconds, a whole 1,000-hand database takes hours. AT-13 therefore audits **50 sampled rows**, not all rows, within a stated cap (`at13_audit_rows = 50`, `at13_audit_cap_s = 600`, TBD-spike) |
| Source of test rows | AT-30 reads its 20 inserted rows and 20 hero decision rows from the database that AT-13 produced |

## 11. Bot-side state machine

```
State: engine (PokerKit, explicit mode), ctx (StreetContext), reach_root[2], log2_scale[2], deal_key, busy
submit_action(raw):                                # public entry for the UI, the Slumbot adapter and the other adapters (section 6.7)
    if busy: return BUSY                           # no state is touched
    busy = True
    try:     on_action(raw)
    finally: busy = False

on_action(raw):                                    # raw = engine.make_raw(...) built BEFORE apply (4.1); any seat, any role
    engine.apply(raw)                              # R1: ValueError means reject before anything else; all later code reads raw.view_before
    if raw.kind == fold:                           # the hand is over, and the fold is still a recorded row (AT-13 counts it)
        t = failed_translation(ctx, raw) if ctx.kind == failed else native(ctx, raw)   # factor None, range_mode none
        commit(raw, t); finish_hand(); return
    if not engine.betting_closed_all_in(): ensure_street_solve(ctx)        # section 6.2; no-op when ctx.kind != none
    if   ctx.kind == failed:                    t = failed_translation(ctx, raw)     # EC-20, section 4.8: any role, any kind
    elif raw.role == "bot":                     t = bot_translation(ctx, raw)        # native or exact, never classified (section 9 rule 6)
    elif is_preflop_limp(ctx, raw):             t = translate_limp(ctx, raw)         # EC-01, before native(); section 6.4a
    elif raw.kind in {check, call}:             t = native(ctx, raw)
    else:                                       t = translate_in(ctx, raw)           # section 6.2
    commit(raw, t)
    if engine.street_over():
        closed = close_street(ctx)                                         # needs no cards
        if cards_are_external(engine) and engine.betting_closed_all_in():
                                                finish_hand(); return      # Slumbot / GTO Wizard all-in call: no run_out(), no engine showdown (section 9.5 item 5)
        engine.settle_showdown()                                           # ef1: run the show loop before testing done(); a no-op when nothing is offered
        if engine.done():                       finish_hand(); return      # the river closed
        if engine.betting_closed_all_in():      engine.run_out(); finish_hand(); return   # local all-in call: run_out() settles the showdown, then deals the runout
        if cards_are_local(engine):             open_street(closed)                       # deck_order supplies them
        # else (Slumbot): ctx.pending_board stays True; the adapter calls open_street(closed, cards, engine_already_dealt=True)
                                                                           # when the next response carries the new board (section 9.5)

commit(raw, t):                                    # the ONLY mutator of ctx (translators never mutate it, section 4.7)
    if t.session: ctx.apply_session(t.session)     # free(old), kind/solve_id/tree_hash, node_path = prefix, diverged = False, model = ModelState.from_view(raw.view_before)
    ctx.path.append(raw); ctx.node_path += list(t.node_tokens); ctx.factors.append((raw.seat, t.factor))
    ctx.street_mapped |= (t.kind == "mapped"); ctx.diverged |= t.kind in {"snapped", "mapped"}
    ctx.model = ctx.model.advance(t)               # replay the model token(s): committed, faced_to, aggr_count_street (section 4.8)
    record(raw, t)                                 # section 10 (stores reach_ref / factor_ref blobs; reach_now includes the R8 reach floor)

close_street(ctx) -> ClosedStreet:                 # the part of the boundary that needs no board cards
    reach_end = [reach_now(ctx, s) for s in (0, 1)]                        # section 4.4
    cancel(ctx.future) if pending; ctx.pending_board = True                # an unfinished speculative solve of a finished street is useless (6.7)
    return ClosedStreet(reach_end, last_seq = raw.seq)

open_street(closed, cards=None, engine_already_dealt=False):               # requires ctx.pending_board
    board_new = cards if engine_already_dealt else engine.deal_next_board(cards)   # burn "??", then deal; cards=None: the next cards of deck_order
    z = [zero_dead(r, board_new) for r in closed.reach_end]                # section 4.6
    for s in (0, 1):                                                       # collapse (section 7.2 item 2): never hand a zero vector to renormalise
        if max(z[s]) == 0: z[s] = ones on the combos not blocked by board_new; amend_record(closed.last_seq, add_flag="range_collapsed")
    (reach_root, d_log2) = renormalise(tuple(z))
    log2_scale = [a + b for a, b in zip(log2_scale, d_log2)]
    bridge.free(ctx); ctx = new_street(ctx, board_new, reach_root); ctx.pending_board = False
    if next_actor_is_human(engine): ctx.future = bridge.start_street_solve(ctx)    # speculative menu solve (section 6.6)

finish_hand():                                     # defined in one place
    (1) cancel ctx.future if pending and free the session handle (bridge.free(ctx));
    (2) nothing else is stored: the reach masses of the last row are already on it;
    (3) hand control to the hand-history writer, which writes the result (from the engine, or the server's `winnings` for Slumbot), the terminal kind and the board.

on_hero_turn():
    ensure_street_solve(ctx)                       # the same solve the human's actions use
    if ctx.kind == failed: return failure_ladder_decision(ctx)             # solverbot_mvp.md 6.6; section 6.5
    sigma, ev = bridge.node_query(ctx, ctx.node_path, seat=hero)           # NodeDense: strategy, action_ev_net (cache kind: cache_node)
    action = tier_select(sigma, ev, u)             # Tier C / B / A, see PLAN 4.5
    on_action(engine.make_raw(**action, role="bot"))   # the final action; D5 uses sigma for its factor, R8 floors the actual combo
```
Properties: (a) the tree path never needs the next street's tree; (b) a street is solved once for the menu and once more per insertion; (c) `reach_now` is `reach_root` times factors for every kind (plus the R8 reach floor for hero's actual combo), so later moves need no extra bookkeeping and a mapped action is tracked as the R3 mixture; (d) the speculative street solve overlaps the human's thinking time; (e) the translators are side-effect-free on `ctx`, so a discarded insertion leaves `path`, `node_path` and `factors` exactly as they were and an action is recorded exactly once; (f) the street boundary is split into `close_street` (no cards) and `open_street` (cards), so an adapter that learns the next board later cannot double-handle it, a state rebuild never touches `ctx`, and a fold is recorded before the hand ends; (g) `engine.done()` is `settle_showdown(); not state.status`, so in explicit-burn mode a street end is never mistaken for a hand end (AT-02), and under `ef1` a closed river is not mistaken for an unfinished hand.

## 12. Differential tests and prototype evidence

### 12.1 Prototype results already obtained (2026-10-16, this machine)

Evidence status. The four solver-API rows (menu insertion, pruned tree, P-mode versus L-mode, reach carry) were obtained with a Rust scratch crate that depends on the pinned clone. **That crate is not committed to the repository**, so those rows are reported results that nobody else can re-run today; treat them as unverified until the spike commits the crate (proposed path `oracle/spike/scratch_insert/`) or AT-07, AT-08, AT-09 and AT-12 reproduce them against the oracle. The other rows come from source reading, from PokerKit runs and from the Python harness of section 12.3, which can be re-run.

| Check | Setup | Result |
|---|---|---|
| Menu insertion API | Rust scratch crate depending on the pinned clone, river tree, `add_line([Bet(625), Raise(1400)])` | accepted; same line again: `Err("Action already exists: Raise(1400)")`; raise to `max_amount` converts to `AllIn`; `Raise(900)` (below min 1,250): `Err("Invalid bet amount: 900 (min: 1250, max: 5000)")`; `1563 = round_half_away(625 * 2.5)` |
| Pruned tree solve | remove every sibling on the path, `invalid_terminals()` empty | solves; after the inserted raise the node offers `[Fold, Call, Raise(3500), AllIn(5000)]` (3,500 = 1,400 x 2.5; this scratch tree had no raise cap) |
| P-mode versus L-mode | un-narrowed ranges, probability-1 locks on both prefix nodes | max per-combo difference 0.0000 in this one case; accuracy not logged; says nothing about narrowed factors (section 6.3, AT-12) |
| Reach carry | turn tree, path check / bet 825 / call / river card | `weights()` equals initial weights times the product of the node strategies, max abs difference 0; `apply_history` reproduces it |
| Near-all-in real bet | read from source, `add_line_recursive` lines 825-831 | only `amount == max_amount` is converted to `AllIn`; AT-07 asserts it on a built tree |
| Menu calculator vectors | MV-1 to MV-10 (section 5.6) derived by hand, then run through a Python implementation of the algorithm of section 5.2 (re-run in the round-3 revision, including the cap cases) | all ten and the 5.5 reference chips reproduce |
| `remove_line` semantics | read from source, `action_tree.rs` `remove_line` / `remove_line_recursive` at the pinned commit | accepts **any** `Action` as the last token (`Fold`, `Check`, `Call` included); `Err("Action does not exist")` when a prefix action or the target is absent; drops added lines that start with the removed line; this is what fixes the add-then-remove order and the oracle grammar request of D18 and section 6.2 step 4 |
| PokerKit end-of-street state | executed with `-W error`, PokerKit 0.7.7, explicit-burn mode (round-3 revision): after the preflop call `actor_index None`, `status` True, `can_burn_card()` True, `can_deal_board()` False; after `burn_card("??")` `can_deal_board()` True; after an all-in call `status` True and stacks `[0, 0]`; after the closing check of the river `status` False and stacks settled; after a fold `status` False | confirmed; drives `done() = not state.status` (section 4.6, AT-02) |
| PokerKit conventions | experiments in section 3.1 | all confirmed |
| PokerKit card handling | executed with `-W error` under Python 3.12 and PokerKit 0.7.7: `hole_dealee_index` is 0 then 1; manual `burn_card("??")` and explicit `deal_board`; a board card equal to a hole card, or a repeated burn card, raises only a `UserWarning` (no `ValueError`); a rebuild-per-street replay (section 9.5) deals without any warning | confirmed; drives section 9.5 |
| Slumbot differential | harness below, 6,000 hands at 200bb (seed 1) and 6,000 at 100bb (seed 2, `STACK_SIZE` patched) | state checks 23,477 / 23,189 (actor and street agree), bet probes 316,047 / 311,653, token probes 70,431 / 69,567; **0 disagreements** apart from Q1 (2,630 and 2,677 probe instances). A review re-ran 400 hands at 200bb: 0 disagreements apart from Q1 |

### 12.2 Known quirk Q1 of the Slumbot sample parser

When the player to act is facing an all-in that covers them, `ParseAction` accepts `bN` with `N` equal to the current street total (a zero-size raise): `min_bet_size` and `max_bet_size` both become 0 and `0 < 0` is false. PokerKit correctly refuses (`min_completion_betting_or_raising_to_amount is None`). Our Slumbot client therefore pre-validates every outgoing action with PokerKit and never relies on the parser for rejection. A second oddity: in the sample source the `'Illegal fold'` branch returns a set literal instead of a dict (`{'error', 'Illegal fold'}`), so callers that check `'error' in result` still work, but the code must not be copied.

### 12.3 Reference harness (`tests/diff_slumbot.py`; fetch `sample_api.py` at test time, do not vendor it)

Cross-spec resolution v1.3: the harness below was executed with the automation tuple it shows (it lets PokerKit burn cards and muck at showdown, neither of which this differential check reads). The committed `tests/diff_slumbot.py` builds its state through the one factory `ef1` of `hand_history_schema.md` 3.6 (manual `burn_card("??")`, no `CARD_BURNING`, no `HOLE_CARDS_SHOWING_OR_MUCKING`, `settle_showdown()` where a hand is run to the end) and re-runs the 12,000 hands before the counts of 12.1 are quoted again.

```python
"""Differential harness: PokerKit 0.7.7 heads-up NLHE vs Slumbot sample_api.ParseAction."""
import argparse, importlib.util, random, sys, warnings, collections
warnings.simplefilter("ignore")
from pokerkit import Automation, Mode, NoLimitTexasHoldem

AUTO = (Automation.ANTE_POSTING, Automation.BET_COLLECTION, Automation.BLIND_OR_STRADDLE_POSTING,
        Automation.CARD_BURNING, Automation.HOLE_CARDS_SHOWING_OR_MUCKING, Automation.HAND_KILLING,
        Automation.CHIPS_PUSHING, Automation.CHIPS_PULLING)

def load_slumbot(path):
    spec = importlib.util.spec_from_file_location("slumbot_sample", path)
    sb = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("requests", type(sys)("requests"))    # network code is never called
    spec.loader.exec_module(sb)
    return sb

def new_state(stack=20000):
    s = NoLimitTexasHoldem.create_state(AUTO, True, 0, (50, 100), 100, (stack, stack), 2, mode=Mode.TOURNAMENT)
    s.deal_hole("AcKd"); s.deal_hole("2c3d")
    return s

def run(sb, n_hands, seed, stack=20000):
    sb.STACK_SIZE = stack          # ParseAction reads this module global
    rng, bad, n = random.Random(seed), [], collections.Counter()
    for _ in range(n_hands):
        s, act = new_state(stack), ""
        while True:
            while s.can_deal_board():
                s.deal_board(); act += "/"
            if s.actor_index is None:
                break
            p = sb.ParseAction(act)
            n["state_checks"] += 1
            if p.get("pos") != s.actor_index or p.get("st") != s.street_index:
                bad.append(("state", act, p, s.actor_index, s.street_index))
            lo, hi = s.min_completion_betting_or_raising_to_amount, s.max_completion_betting_or_raising_to_amount
            facing = s.checking_or_calling_amount or 0
            probes = {1, 50, 99, 100, 101, stack - 1, stack, stack + 1} | {rng.randint(1, stack + 50) for _ in range(3)}
            for x in (lo, hi):
                if x is not None: probes |= {x - 1, x, x + 1}
            for amt in sorted(a for a in probes if a > 0):
                ok_sb = "error" not in sb.ParseAction(act + "b%d" % amt)
                try: s.verify_completion_betting_or_raising_to(amt); ok_pk = True
                except ValueError: ok_pk = False
                n["bet_probes"] += 1
                if ok_sb == ok_pk: continue
                if ok_sb and lo is None and amt == p["street_last_bet_to"]:
                    n["Q1_zero_increment_accepted_by_sample_parser"] += 1
                else:
                    bad.append(("bet", act, amt, ok_sb, ok_pk, lo, hi))
            for tok, ok_pk in (("k", facing == 0), ("c", facing > 0), ("f", facing > 0 and s.can_fold())):
                n["token_probes"] += 1
                if ("error" not in sb.ParseAction(act + tok)) != ok_pk: bad.append(("token", act, tok))
            choices = ["f", "c", "c"] if facing > 0 else ["k", "k"]
            if lo is not None: choices += ["min", "rand", "rand", "allin", "pot"]
            ch = rng.choice(choices)
            if ch == "f": s.fold(); act += "f"
            elif ch in "ck": s.check_or_call(); act += ch
            else:
                me = s.actor_index
                amt = {"min": lo, "allin": hi, "rand": rng.randint(lo, hi),
                       "pot": min(hi, max(lo, 2 * max(s.bets) - s.bets[me] + s.total_pot_amount))}[ch]
                s.complete_bet_or_raise_to(amt); act += "b%d" % amt
            if "error" in sb.ParseAction(act): bad.append(("reject", act))
        if sb.ParseAction(act).get("pos") != -1: bad.append(("not_over", act))
        n["hands"] += 1
    return n, bad

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("sample_api"); ap.add_argument("hands", type=int)
    ap.add_argument("seed", type=int); ap.add_argument("stack", type=int)
    a = ap.parse_args()
    counters, bad = run(load_slumbot(a.sample_api), a.hands, a.seed, a.stack)
    print(dict(counters))
    first = {}
    for b in bad: first.setdefault(b[0], b)
    for kind, example in first.items(): print("FIRST", kind, example)
    sys.exit(1 if bad else 0)
```
Run with `python -I tests/diff_slumbot.py <path-to-sample_api.py> 6000 1 20000`. The `__main__` block prints the counters and the first example of each disagreement kind, and exits non-zero if any disagreement (anything in `bad`) exists.

## 13. Configuration summary (every key goes to `models/spec_params.json`)

| Parameter | Default | Notes |
|---|---|---|
| `menu_id` | `m1` | immutable preset in `oracle/menus.json`, section 5.1 |
| `preflop_menu` | open 250, 3-bet 900, 4-bet 2,100, all-in `S` | interim placeholders owned by the preflop spec (section 6.4; `docs/STATUS.md` exports use 250 / 875 / 1,925 and the tests read the amounts from `PreflopSolution.actions`); replaces the retired `pf_mult` multipliers (3.0 and 2.25, giving 750 and 1,688), which are superseded and not decided; (TBD-spike) |
| `snap_chips` | `max(2, (5 * pot_before + 500) // 1000)` | integer form of `max(2, round_half_away(0.005 * pot_before))`; (TBD-spike) |
| `street_solve_target_pot_pct` | 2.0 | `ensure_street_solve`; (TBD-spike) |
| `insert_target_pot_pct` | turn/river 1.0, flop 2.0 | (TBD-spike) |
| `insert_budget_s` | flop 30, turn 15, river 15, `pf_budget_s` 5 (cross-spec resolution v1.3: river raised from 10 to 15 s to equal the SolverBot live override; callers pass an explicit `SolveControl`, the oracle tier defaults apply only when `control=None`) | all guesses; the flop figure is replaced by the S-FLOP-INS p95 (section 6.1; it is below every measured full-tree 200bb `m1` flop solve on the CPU, 264 s or more, which is a different quantity); (TBD-spike) |
| `street_budget_s` | 2 x the street's insert budget | triggers EC-17 fallback; (TBD-spike) |
| `spec_wait_cap_s` | the street's insert budget | how long a human action waits for the unfinished speculative solve before `cancel` (section 6.6); (TBD-spike) |
| `accept_pot_factor` | 2 (x target) | time-limited solve accepted below `accept_pot` (`oracle_api.md`); `exploitability_pot` is relative to the street-root pot; (TBD-spike) |
| `max_iter` | 1000 (the `oracle_api.md` default) | (TBD-spike) |
| `compress` | false for turn/river, true for flop | (TBD-spike) |
| `live_prune_below` | 0.0 (until the week-2 table sweeps {0, 0.002, 0.01, 0.03}) | one parameter for live solves and the flop-root precompute (`oracle_api.md` 5.2), mirrored in `models/spec_params.json`; the bot's own combo is exempt; (TBD-spike) |
| `max_raises_per_street` | 2 | D8, the definition of `oracle_api.md` 4.3 rule 4 (non-all-in raises after the opening bet); (TBD-spike) |
| `force_allin_threshold` | 0.15 | (TBD-spike) |
| `merging_threshold` | 0.1 | (TBD-spike) |
| `add_allin_threshold` | 0.0 | explicit all-in strings |
| `xlate_policy` | by run type, section 6.1: `insert` for humans, data generation, GTO Wizard and arenas; `map_only` for Slumbot only | recorded in the hand header; every gate result states it |
| `flop_xlate_mode` | `insert` (per engine: `{postflop_solver: insert, gtopen: map_only}` until S-FLOP-INS and the GTOpen spike item write the measured value) | `insert` or `map_only`; conditional deviation (b) of section 6.1; (TBD-spike); `solverbot_mvp.md` calls it `flop_offtree_mode` |
| `flop_engine` | `postflop_solver` | `postflop_solver` or `gtopen`; section 6.1a; part of the hand header and of `tree_hash` provenance; (TBD-spike) |
| `flop_cache` | per `solverbot_mvp.md` 6.5 | accelerator: cache lookup before a live flop solve (section 6.2); (TBD-spike) |
| `mapping_mode` | `rand` in play, `det` in regression fixtures | M4, decision D17; `solverbot_mvp.md` follows |
| `call_price_guard` | **off** | section 8.3; switched on only after AT-25 passes; (TBD-spike) |
| `range_floor` | 1e-6 | section 7.2 item 5; raised to the quantisation step when quantised; (TBD-spike) |
| `hero_floor` | 1e-3 | R8 (factor floor and reach floor), section 7.2 item 4; equals the oracle's `floor` default; (TBD-spike) |
| `preflop_limp_in_tree` | false | (TBD-spike) |
| `limp_proxy` | `sigma_fold` | EC-01; (TBD-spike) |
| `snapped_label_weight` | 0.5 | (TBD-spike) |
| `audit_tier` | 0.3% pot | audit procedure of section 10.2 and AT-16 ground truth; (TBD-spike) |
| `at09_tol` | 1e-4 | AT-09 per-combo relative error, unquantised solves; (TBD-spike) |
| `at10_tol` | 1e-5 | AT-10 identities, relative; (TBD-spike) |
| `at12_diff` | 0.01 | AT-12 reach-weighted mean absolute strategy difference; (TBD-spike) |
| `at12_noise_mult` | 2 | AT-12 criterion (2): the cross-mode difference may be up to this multiple of the same-mode run-to-run difference; (TBD-spike) |
| `at12_solve_pot_pct` | 0.1 | AT-12 solve accuracy for both modes; (TBD-spike) |
| `at16_gate_mult` | 2 | AT-16 sanity gate: the inserted strategy's regret must be within this multiple of the larger exploitability of the two solves; (TBD-spike) |
| `at17_value_frac` | 0.20 | AT-17 scripted villain's value combos, top fraction by equity; (TBD-spike) |
| `at17_bluff_frac` | 0.10 | AT-17 scripted villain's bluff combos, bottom fraction by equity; (TBD-spike) |
| `at17_median_mult` | 3 | AT-17 spike rule: max second difference of `u_k` against this multiple of its median; (TBD-spike) |
| `at17_floor_u` | 0.005 | AT-17 floor on the second difference of `u_k = e_k / s_k` (dimensionless: hero EV as a fraction of the villain's bet); (TBD-spike) |
| `at17_pass_frac` | 0.9 | AT-17 fraction of spots that must pass; (TBD-spike) |
| `at25_mag_mult` | 2 | AT-25 magnitude tolerance (multiple of the larger exploitability); (TBD-spike) |
| `at13_audit_rows` | 50 | AT-13: rows the audit job processes; (TBD-spike) |
| `at13_audit_cap_s` | 600 | AT-13: wall-time cap of that audit run; (TBD-spike) |
| `at18_timeout_frac` | 0.02 | AT-18; (TBD-spike) |
| `at18_overhead_s` | 1.0 | AT-18 end-to-end overhead beyond the insert budget; (TBD-spike) |
| `at18_interim_p95_s` | turn 3, river 1 | AT-18 interim gate from `docs/STATUS.md` timings; (TBD-spike) |

## 14. Acceptance tests

Tests that need the oracle or the clock run with a **stub oracle** (canned `sigma`, `equity`, `ev_net` and a fake clock) unless the row says "live oracle". Seeds: every random generator below is seeded `20261016 + <AT number>` unless the row says otherwise.

### 14.0 Test harness contract

Locations: `tests/stub_oracle.py`, `tests/gen_states.py`, `tests/diff_slumbot.py`, `tests/pins.json`, `tests/fixtures/translation_cases.jsonl`, `tests/fixtures/*.npz` (per-combo canned arrays when a scalar is not enough).

1. **`StubOracle`** (implements the logical calls of section 4.5, one session per instance):

```python
class StubOracle:
    def __init__(self, canned: dict, clock: "FakeClock", menu: "MenuSpec"): ...
    # canned: {(street, tuple(node_path)): CannedNode}; CannedNode = {
    #   "strategy": {token: float | "uniform" | "npz:<key>"},   # scalars broadcast to every valid combo; default "uniform" over the node's actions
    #   "equity": float | "npz:<key>",                          # default 0.5
    #   "ev_net": {token: float_bb | "npz:<key>"},              # default 0.0 for every action (fold included)
    #   "solve": {"status": "converged", "solve_s": 0.2, "exploitability_pot": 0.004}}   # per street root, default converged / 0.2 / 0.004
    def start_street_solve(self, **req) -> SolveFuture   # completes at clock.now + solve_s; applies add_lines, then remove_lines (D18); an absent removal target raises E_TREE_INVALID
    def wait(self, fut, timeout_ms: int) -> SolveHandle  # advances the fake clock; a later completion raises FutureTimeout
    def cancel(self, fut) -> bool
    def node_actions(self, h, path) -> list[Node]        # menu_amounts() on the model state plus the lines added by add_lines
    def node_query(self, h, path, seat) -> NodeDense     # canned arrays; valid = non-blocked combos of the request's w1326
    def cache_node(self, spot_key, history) -> NodeDense | None
    def cache_lookup(self, spot) -> tuple[bool, str]     # (hit, reason) per the predicate of section 6.2 step 2, from a canned cache
    def free(self, h) -> None
    def kill(self, at: str = "next") -> None             # the call named by `at` (before_menu, before_query, before_insert; default: the next one) raises E_WORKER_DEAD (AT-28)
    # invariant checked by the stub itself: at most one live session; a new solve while a session lives drops it first (AT-31)
```
2. **`translation_cases.jsonl`**: one JSON object per line, schema and one worked row (EC-05, WE-1):

```json
{"id": "EC-05-flop-50pct-S20000", "S": 20000, "menu_id": "m1", "xlate_policy": "insert", "mapping_mode": "det",
 "state": {"street": "flop", "board": "Ks7h2d", "pot_start": 500, "committed": [0, 0], "actor": 0,
           "aggr_count_street": 0, "street_path": [], "model_path": []},
 "history": [],
 "raw": {"kind": "bet", "to": 250},
 "stub": {"clock_s": 0.0,
          "nodes": {"flop|": {"strategy": {"check": 0.5, "bet:165": 0.3, "bet:375": 0.2, "allin:19750": 0.0}, "equity": 0.5}},
          "insert": {"status": "converged", "solve_s": 0.4, "exploitability_pot": 0.004},
          "kill": null},
 "expect_reject": false,
 "expected": {"xlate_kind": "inserted", "bracket": ["bet:165", "bet:375"], "f": 0.5278, "x_ref": 0.5,
              "node": {"kind": "bet", "to": 250}, "flags": ["between_menu"]}}
```
Fields:
- `state` holds the street-level fields from which `StateView` and `ModelState` are built (`street_path` raw tokens, `model_path` model tokens when they differ). `expected` lists only the fields under test.
- `history` is a list of **prior raw actions of the same street**, each `{"raw": {...}, "expect": {"xlate_kind": ...}}`; the harness translates them in order with `on_action` (so `ctx` carries their effects, for example `street_mapped`, `diverged`, a `snapped` action, a session switch) before it translates `raw`. EC-17 and EC-23 need it.
- `stub.insert` configures the insertion solve: `status` in {`converged`, `time_limit`, `cancelled`, `error`}, `solve_s`, `exploitability_pot`, and for `error` an oracle code (`E_NODE_UNREACHABLE`, `E_TREE_INVALID`, `E_TREE_TOO_LARGE`, `E_MEMORY_BUDGET`). A `time_limit` above `accept_pot` is EC-19, on the fake clock.
- `stub.kill` is `null` or one of `before_menu`, `before_query`, `before_insert` (the stub raises `E_WORKER_DEAD` at that call), for the failure rows that do not need a live worker.
- `expect_reject: true` means the row expects the **engine** to reject `raw` (`ValueError`) and no translation row to exist.
- **Key grammar of `stub.nodes`:** `<street>|<space-joined model tokens>`, where `<street>` is `preflop`, `flop`, `turn` or `river`, and the tokens are those of section 4.2 (`check`, `bet:165`, `raise:413`, `allin:19750`, ...) taken from the **model** path (node amounts) for a `menu` or `cache` session; the root key is `<street>|` (empty path). Preflop lines use the engine spelling (`preflop|raise:250 raise:900`) and the limped-pot node is `preflop|call` (section 6.4a). A pruned (inserted) session has its own keys, prefixed `ins:` (`river|ins:check bet:625 raise:1400`), because the same path text can exist in both sessions with different amounts. Tokens contain no space and no `|`, so no escapes exist; `deal:` tokens never appear (chance actions are omitted). A key absent from `stub.nodes` falls back to the stub default (uniform strategy, equity 0.5), except that a `cache` session treats an absent key as a missing stored node (EC-20).
- The coverage table of 14.2 lists, per edge case, the test that covers it; EC-15, EC-18, EC-19, EC-20 and EC-22 are not all AT-04 rows (14.2).
3. **State generator** (`tests/gen_states.py`): `gen_states(seed, n, street, S_mix)` runs a seeded random walk over legal engine actions from the preflop root. Stack mix `S_mix` default: 20,000 (60%), 10,000 (25%), 3,000 (10%), 150 (5%, below two big blinds). Action mix at each decision: fold (only when facing a bet) 5%, check or call 55%, min-raise 10%, a size from `menu_amounts` 15%, a uniform random legal size 10%, all-in 5%; with probability 10% the SB limps at the root (so pots of 200 occur). It stops at a decision point of the requested street chosen uniformly among the hand's decisions and keeps the state only if the actor has a legal aggressive action. Every state is produced by `engine.apply`, so it is reachable and legal; it includes states after off-menu and snapped actions. It yields `(StateView, raw_history)` and tags each state `on_menu` (every aggressive action of the street is a menu node), `inserted_path` (an earlier aggressive action of the street is off-menu and not snapped) or `snapped_path` (an earlier aggressive action was snapped), which AT-05 needs. Insertion lines are not generated here; AT-22 adds them to trees built from these states.
4. **Spot lists** for AT-16, AT-17 and AT-30 come from the section 10.4 sampler with seed `20261016`.

### 14.1 Tests

| ID | Test | Pass criterion |
|---|---|---|
| AT-01 | **Slumbot differential**: run section 12.3 for 20,000 hands at `S = 20000` and 10,000 at `S = 10000` and at `S = 3000` | Zero `bad` entries; counters of Q1 are the only disagreements. `tests/pins.json` is **committed** with `{"sample_api_sha256": "17ab1f6c1a25db1822cef7f34ed67b6516ac65ea24897adcc92d8f2db8f71505", "bytes": 13462}`, the SHA-256 of the 13,462-byte copy of `sample_api.py` obtained on 2026-10-16 (it contains `ParseAction` and the set-literal `'Illegal fold'` quirk of section 12.2; this revision hashed that copy, it did not re-fetch slumbot.com byte for byte). The test never computes or writes the pin. A fetched file whose hash differs fails the nightly; the **update procedure** is: a human reviews the diff against the pinned copy, re-runs the 6,000-hand differential at 200bb and 100bb, and bumps the pin in a pull request. The fetched file is cached as a CI artifact (`tests/.cache/`), so CI is hermetic after the first successful fetch; a missing cached copy with no network **fails** (never skips). Nightly |
| AT-02 | **PokerKit conventions and street-end state**: construct the state exactly as in section 2 (pass `mode=Mode.TOURNAMENT`, no `CARD_BURNING`, `burn_card("??")` before each board deal) | `bets == [100, 50]`; first actor 1 with call amount 50 and min raise-to 200; after SB raises to 250 and BB calls: `street_over()` is **True and `done()` is False** (`status` True, `can_burn_card()` True, `can_deal_board()` False); after the burn `can_deal_board()` is True; then burn and deal the flop: actor is 0, min bet 100, `can_complete_bet_or_raise_to(99)` False; the same assertion pair (`street_over()` True, `done()` False) after the closing check of the flop and of the turn, and `done()` True after the closing check of the river and after a fold; after an all-in call `betting_closed_all_in()` is True and `done()` is False, and `run_out()` ends with `done()` True; **regression for the round-3 blocker: a full four-street check-down hand and an all-in hand driven through the section 11 loop in explicit mode play every street (the hand is not finished after the preflop)**; separately, after an SB limp actor 0 has the option with min raise-to 200 and `bets == [100, 100]`; fold with a free check raises `ValueError` (EC-15 is covered here: an illegal action is rejected by the engine and never recorded); `all(s.max_completion_betting_or_raising_count is None for s in state.streets)`; `hole_dealee_index` is 0 then 1; pinned `pokerkit==0.7.7` |
| AT-03 | **Codec round trip**: engine hand -> Slumbot string -> `ParseAction` -> engine replay, 50,000 random hands | Strings accepted; replay chips and result identical; all-in runouts end with the correct number of slashes; slash-free all-in call strings decode to the same actions |
| AT-04 | **Classification truth table**: `tests/fixtures/translation_cases.jsonl` (schema in 14.0 item 2; the coverage table of 14.2 says which edge cases this test covers and which are covered elsewhere), at `S = 20000` and `10000`, plus rows for: the `(cap+2)`-th non-all-in aggressive action (the played line must survive; the node after it is fold / call / all-in); a second off-tree action after a mapped action (a raise over a mapped bet that hero answered with a raise, and an off-tree raise after a `degenerate_lo` response; fixture `history`); a raise after a `snapped` action (EC-23: classified against the model node list, not the raw-chip calculator); a bet one chip below the stack (precedence P2/P3: `inserted`, flag `near_allin`, never `snapped` to the all-in node); a tie row (synthetic menu `("40%, 41%, a", "2.5x, a")` with `merging_threshold = 0`, pot 1,000, raw 405: nodes 400 and 410 are equidistant, `snap_chips = 5`, result `snapped` to **400**, the lower `to`); a snap candidate whose `node.to` is illegal in the engine (not snapped); an insertion that ends `time_limit` above `accept_pot` (EC-19, `stub.insert.status`) | Stub oracle and fake clock; `translate_in` returns the expected `kind`, `node`, bracket, `f`, flags; no exception. The kind does not depend on wall-clock because the clock is injected |
| AT-05 | **Menu calculator vs oracle** (live oracle): first the vectors MV-1 to MV-10 of section 5.6 and the 5.5 reference chips, then the **per-state protocol** below on 1,000 generated states per street (14.0 item 3), including pots of 200 and tiny stacks. Protocol for each generated state: (1) build the oracle tree with `add_lines` for **every aggressive raw action of the street** (raw amounts, so a state after an off-menu or snapped action is a node of the tree) and `remove_lines` none; (2) `query` the raw path; (3) compare `menu_amounts(view, menu, model=None)` (raw quantities) with the returned action list; (4) for a state after a snapped action also build the plain menu tree, `query` the **model** path and compare `menu_amounts(view, menu, model)` with that list. The generator tags each state `on_menu`, `inserted_path` or `snapped_path`; the report gives the count per tag per street, and every tag must have at least 100 states | Identical `to` lists, including the half-up rounding cases (412.5 -> 413, 937.5 -> 938, 2,062.5 -> 2,063), the 100-chip normalisation, the force-all-in rule, the cap (`num_bets > cap` removes non-all-in raises) and the merge rule (MV-4 on a `custom` menu). Tie cases: `snap_chips(500) = 3` (the integer form gives `(2500 + 500) // 1000 = 3`), and a 505 bet into a pot of 1000 displays 51% (`(101000 + 1000) // 2000`). `round_half_away(0.49999999999999994) == 0` (this fails with the old `floor(x + 0.5)` implementation of `engine/util.py`, section 5.2) |
| AT-06 | **Pseudo-harmonic properties**: `f(A) = 1`, `f(B) = 0`, monotone non-increasing in `x`, median formula, the paper's values (0.6 and 0.733), WE-1 to WE-7 to 4 decimals. **Chip-level invariance**: take the nodes of a base tree and the raw bet as **chip amounts** and multiply the pot, stacks and every amount by `k` in {2, 4, 7, 10} (nodes are scaled, not re-derived from percentages, so rounding cannot differ); `x_ref`, `A`, `B` and `f` are unchanged bit for bit. Also assert the documented non-invariance: `f(0.33, 0.75, 0.5) != f(0.66, 1.5, 1.0)` | All hold; continuity: on a 1,000-point grid, adjacent differences of `f` are at most `L * dx` with `L = (1 + B) / ((B - A) * (1 + A))`, the maximum of `abs(f')` (attained at `x = A`) |
| AT-07 | **Insertion consistency** (live oracle): on 20 river spots, insert a size equal to an existing node via `add_line`; also `add_line(Bet(max_amount - 1))` on a river tree | Equal-size insertion returns "Action already exists" and the classifier takes the `exact` path; `Bet(max_amount - 1)` stays `Bet(max_amount - 1)` in the built tree and is not converted to `AllIn`. Classification assertions (these are about the classifier, not the solver): a size 1 chip from a non-all-in node is classified `snapped` (and `translate_in` solves nothing new); a real size 1 chip below the stack is classified `inserted` with flag `near_allin` |
| AT-08 | **Insertion vs on-tree** (live oracle): insert a size that coincides with a node but bypass the exact path (force `inserted`) | Reach-weighted mean absolute strategy difference over hero's combos, per action, at most 0.02 (TBD-spike), and exploitability at or below target |
| AT-09 | **Reach carry vs solver** (live oracle, **unquantised**: `quant_bits = None`, `prune_below = 0`): on a turn tree solved with the river resident, compare `weights()` after `apply_history([..., card])` with the street-by-street procedure (solve the street, extract `reach_end`, zero the card, renormalise) for 50 lines on `exact`/`snapped` paths and for pruned inserted games | Validates renormalisation, dead-card zeroing and `log2_scale` bookkeeping (both quantities come from the same solve, so this is a logic test, not an independent estimate). Per-combo relative error <= `at09_tol` = 1e-4 (TBD-spike) after undoing the renormalisation scale; blocked combos exactly 0; compares the dense 1,326 arrays from the bridge. A quantised variant (`quant_bits` 16, `prune_below` 0.002) is run as a report-only row |
| AT-10 | **Range factor identities** (section 7.3, unquantised solves): snapped size `P_raw = sigma_node`; interior size mass identity `sum reach * P_raw = f * mass_A + (1-f) * mass_B`; **after a `mapped` action, `sum reach_now = reach_before * (f * mass_A + (1-f) * mass_B)`**; all reach entries in `[0, 1]`; `reach_mass` never increases, within a street and across street boundaries, **except on rows flagged `hero_combo_floored` or `range_collapsed`, which the test skips**; a skipped update records factor 1.0 on valid combos and flag `range_collapsed` | Within `at10_tol` = 1e-5 relative (TBD-spike) |
| AT-11 | **Monotone continuity (REPORT-ONLY)**: sweep 12 sizes across a bracket on 30 river and turn spots; record hero's aggregate call (or fold) frequency | No pass/fail. Reported curve; `c_max` is set from the spike (TBD-spike) before any gate is derived from it |
| AT-12 | **P-mode vs L-mode equivalence** (live oracle, unquantised; the equivalence claimed in D3 stays (TBD-spike) until this passes): the same river spots solved in P-mode and with the L-mode construction of section 6.3 (per-combo locks `factor(h)` / `1 - factor(h)` on every prefix node), with non-trivial narrowing factors (not all ones), both solved to `at12_solve_pot_pct` = 0.1% of pot (TBD-spike) with the accuracy recorded; each mode is run twice | (1) the **reach-weighted mean absolute strategy difference** over hero's combos, per action, between the modes is at most `at12_diff` = 0.01 (TBD-spike); combos whose reach is below 1e-3 of the maximum are excluded (their strategies are arbitrary); (2) the cross-mode difference is at most `max(at12_diff, at12_noise_mult x same-mode difference)` with `at12_noise_mult = 2` (TBD-spike): the repeat runs only **widen** the tolerance and are recorded, so a deterministic solver (same-mode difference exactly 0) reduces the test to criterion (1) instead of making it unpassable; (3) the EV of hero's range differs by at most the larger solver tolerance and both exploitabilities are at or below target |
| AT-13 | **Recording**: 1,000 hands with every kind of translation; replay raw rows only through PokerKit | Final stacks equal; **the count of `action_translation` rows equals the count of non-blind `actions` rows, folds included**; DDL constraints hold (bracket recorded for `mapped`/`inserted` unless `is_limp`; `map_u` non-null iff `mapped`, including a mapped limp; `map_chosen` non-null iff `mapped` and not a limp; `tree_hash` non-null unless `native`, including preflop rows and `unmodelled` rows); `mapped_amount_to` and `map_err_pot_frac` follow section 4.2 (set for a `mapped` row whose translated token is an aggressive node, NULL for `check`/`call`/limp, NULL for every other kind including `snapped`); the audit job of section 10.5 runs on **50 sampled** `inserted`/`mapped` rows (`at13_audit_rows`, cap `at13_audit_cap_s`) and every column obeys its NULL rule (`ev_loss_mapped_bb` NULL for inserted rows unless `--would-map`); re-running the job writes no second row |
| AT-14 | **Bot sizes legal and displayed**: 10,000 generated bot decision states (14.0 item 3), including fallback states | Every offered amount passes `can_complete_bet_or_raise_to`; every amount played is an action of the tree the decision was solved on; the numbers `to`, `add`, `P`, `X` in the `[LEGAL]` text (owned by `prompt_template_v1.md` 4.9), the UI text and the engine agree (numbers are compared, not strings); `P` equals `(200 * to + pot_before) // (2 * pot_before)` |
| AT-15 | **Determinism** (stub oracle): same `deal_seed`, `deal_index` and hand twice | Identical `u_map`, `chosen`, `f`, `x_ref`, `xlate_kind`, flags; **both legs of a duplicate pair (same deal, different `hand_uid`) give the same `u_map` at the same `seq`**; a different `deal_seed` or `deal_index` changes `u_map`; a different `hand_uid` or `session_uid` alone does not; an external deal uses `deal_key = "ext:" + external_ref`. No assertion on live-oracle strategies |
| AT-16 | **Fallback regret** (live oracle): 200 turn and river off-tree spots from the 14.0 item 4 sampler. Ground truth = the inserted re-solve at `audit_tier` (0.3% pot, TBD-spike), with the mapped response's node raise `w'` (when engine-legal) added by `add_line` so that it has an EV. Per hero combo: `EV_loss = EV_best(inserted tree) - EV(mapped response)` from `action_ev_net` (ev_net; the difference is convention-free), reach-weighted over hero's `reach_now`. **Units:** `regret_bb = regret_chips / 100`; the oracle reports `exploitability_chips` (and `exploitability_pot`, a fraction of the street-root pot), and the gate threshold is `at16_gate_mult * max(expl_chips_inserted, expl_chips_audit) / 100` in bb | Mean regret and 95% interval recorded per bracket type (report); the sanity check "the inserted strategy evaluated in its own tree has `regret_bb <= 2 * max(expl_chips_inserted, expl_chips_audit) / 100`" (`at16_gate_mult = 2`, TBD-spike) is a hard gate; a threshold on mean mapped regret is set from the spike (TBD-spike) |
| AT-17 | **Size-sweep exploiter (analytic)**, protocol: 30 river spots from the 14.0 item 4 sampler, restricted to `pot_start >= 1000` chips and `4.1 * pot < stack` (so that all 25 sizes below are distinct and legal after rounding, and none is an all-in or a near-all-in: the force-all-in rule needs `stack <= 3.0 * pot + 0.15 * 7 * pot = 4.05 * pot` for the largest size); hero is IP, the villain OOP bets into hero. For each spot, 25 sizes `s_k = round(pot * exp(ln 0.1 + (k - 1) * (ln 3.0 - ln 0.1) / 24))`, `k = 1..25` (geometric, ratio 1.1523 per step). The scripted villain's range is the spot's OOP `reach_node`: **value** = its top `at17_value_frac` = 20% of combos by showdown equity against hero's `reach_node` (reach-weighted), **bluffs** = its bottom `at17_bluff_frac` = 10% (both TBD-spike); all other combos check (never reach the node); value and bluff combos bet `s_k` with their full reach; the villain **calls every hero raise**. Hero responds with the translator's strategy at the response node (insertion; separately the fallback mapping), as the **full action distribution per hero combo**, averaged exactly (no sampling). Per-pair results (`hero combo`, `villain combo` disjoint): fold 0; call: `+s_k` / `-s_k` / 0 on win / loss / tie; raise to `w'`: the villain calls, so `+w'` / `-w'` / 0. Dead money in the pot is excluded **on purpose**, so that for a fixed hero response the EV is homogeneous of degree 1 in the bet size. `e_k` = the reach-weighted mean of these results over disjoint pairs, in chips. **Pass statistic: `u_k = e_k / s_k`** (hero EV as a fraction of the villain's bet, dimensionless) and `d2_k = u_{k+1} - 2 * u_k + u_{k-1}` for `k = 2..24`; a spot passes iff `max_k abs(d2_k) <= max(at17_median_mult * median_k abs(d2_k), at17_floor_u)` with `at17_median_mult = 3` and `at17_floor_u = 0.005` (TBD-spike; the floor keeps the rule defined when the median is near 0). Reason for `u_k`: the sizes are geometric and `e_k` is about linear in `s_k` wherever hero responds consistently, so the second difference of `e_k` itself grows like `s_k` (its maximum is about 4.7 times its median for a perfectly smooth hero) and would fail an ideal translator; a real translation discontinuity is a spike in `u_k` | Insertion: at least `at17_pass_frac` = 0.9 of the 30 spots pass (TBD-spike). **Unit-test fixture: an analytic smooth hero (pure call at every size) must pass with margin (`u_k` is constant, `d2 = 0`)**, and a hero that switches from call to fold at one size (a jump of at least 0.1 in `u_k`) must fail. The same statistic for the fallback mapping is reported, not gated. A 20k-hand duplicate run per size is an optional nightly, not a gate |
| AT-18 | **Latency** (live oracle, `rayon` build, 16 threads): the off-tree test set, measured end to end from `translate_in` entry to the `Translation` returned (IPC, scatter, `node_query` included) | Gate on (1) the fraction of insertion solves with `status = time_limit` and `exploitability_pot > accept_pot` is at most `at18_timeout_frac` = 0.02, and (2) p95 end-to-end wall time is at most `insert_budget_s + at18_overhead_s` (1.0 s, TBD-spike). Interim gate runnable in week 1 from the `docs/STATUS.md` figures: turn p95 <= 3 s and river p95 <= 1 s (`at18_interim_p95_s`). (`solve_ms` alone is not a gate: the oracle caps it at the budget by construction) |
| AT-19 | **Fallback response exists and is legal**: for every (human position OOP/IP) x (bet/raise) x (chosen `lo`/`hi`) x (A = 0 / A aggressive) combination on 50 spots | Hero's response node exists, `degenerate_lo` is set exactly for `lo` with `A = 0`, the real action is engine-legal, the factor equals the `P_raw` mixture whatever was chosen, and the mapped-row columns follow the table of section 4.7 (`translated_token`, `node_kind`, `node_to`, appended tokens, `response_node` all non-null where specified) |
| AT-20 | **Price guard** (stub, canned `ev_net` in chips, `eq`, `delta`): the formula `D(h) = ev_net_call - ev_net_fold + delta * (2 * eq - 1)` | A nut hand (`eq` near 1) never folds to a larger bet; a bluff-catcher folds once `delta` is large enough; a fold converts to a call only for `delta < 0` and `D > 0`; raises are untouched; **the result is identical when every `ev_net` value is shifted by a per-hand constant added to all actions of the node** (convention independence: `ev_net` and the raw fold = 0 convention agree on `D`); `ev_net_fold` is read from the fold row, never assumed 0 |
| AT-21 | **Preflop stubs**: limp and min-raise classification and recording | A limp is detected before `native()`, recorded with `is_limp = 1`, `map_f` NULL, `map_chosen` NULL, `map_u` non-null (mapped) and passes the DDL; a min-raise to 200 maps to 250 with `map_f = 0.0`, `map_lo_to` NULL and `map_chosen = 'hi'`; `preflop_resolve` returning `None` falls back cleanly |
| AT-22 | **Cap application**: 100 trees from the generator (14.0 item 3) with inserted lines, under **both** oracle mechanisms (the `max_raises` patch and the pruning fallback), including cases with **two off-tree aggressive actions on one street** (EC-17) | `invalid_terminals()` empty; no non-all-in `Raise` at a node with `num_bets > max_raises_per_street`; **the inserted action and every played-path line survive in both mechanisms**; the `(cap+2)`-th aggressive action inserted below the cap leaves a node with fold / call / all-in only; `tree_hash` identical across the two mechanisms for the same trees; with `add_lines` applied before `remove_lines` (D18) the builds never fail with "Action does not exist" |
| AT-22b | **Multi-insertion street** (live oracle; the order and grammar of D18): a street with an off-tree human bet, hero's reply, then an off-tree human raise (two `add_lines` entries, the second inside the subtree built by the first), with `remove_lines` whose last tokens include `fold`, `check` and `call` | The tree builds; `invalid_terminals()` is empty; **exactly one action remains at every prefix node**; hero's node lists after the last insertion equal `menu_amounts` evaluated along the raw path (cap included); a `remove_lines` entry whose target is absent returns `E_TREE_INVALID` (no silent skip); the same request with the oracle's old order (remove first) fails, which documents why D18 exists |
| AT-23 | **Range handoff identity**: 169 -> 1,326 copy and dead-card zeroing on 100 random flops | Before zeroing `sum over combos = sum over classes reach169 * n_c` (6/4/12); after zeroing, flop-blocked combos are exactly 0 |
| AT-24 | **Vocabulary**: tokens <-> `spot_schema_v1.md` ids <-> oracle `history` tokens round-trip on 1,000 random streets; `xlate_kind` -> `translation_kind` is total and matches section 4.2 (including `unmodelled` -> `fallback`); **the preflop conversion of section 4.2 in both directions on every line of the interim menu at `S = 20000` and `10000`**: the key spelling (`open:N`, `3b:N`, `4b:N`, `allin`, `limp`) and the engine spelling (`raise:N`, `allin:N`, `call`) convert to each other positionally, the adapter accepts both spellings and `PreflopSolution.actions(line)` names (`raise:N`, `allin:N`) are consumed unchanged | All identities hold; every `actions` row of AT-13 has non-null `translated_token` and `node_path` (contract with `hand_history_schema.md` AT-16 and PT-12) |
| AT-25 | **Price-guard validation** (live oracle, prerequisite for `call_price_guard = on`): 40 river spots with a mapped response; compare the guard's action with the best response from the inserted re-solve at the real price (EV_call at the real price from the AT-16 computation), `eq` computed against the model range at `n_r` | Sign agreement of `D(h)` with `EV_call_real - EV_fold_real` for hands with `abs(D)` above the solver tolerance, and the magnitude within `at25_mag_mult` = 2 times the larger exploitability, both in chips (`D` is in chips; exploitability from `exploitability_chips`) (TBD-spike); until it passes the guard stays off |
| AT-26 | **Preflop interim nodes** (stub `PreflopOracle` whose `actions(line)` returns the node lists of the section 6.4 tables for `S` in {20000, 10000, 3000, 1000, 150}; the node amounts are **fixture parameters** `P_open`, `P_3b`, `P_4b` (interim 250, 900, 2,100) and every expected value below is computed from them, never typed as a literal) | Classification uses exactly `PreflopSolution.actions(line)`: raises to `P_open` (SB root), `P_3b` (BB vs the open), `P_4b` and the all-in are `exact`; a raise to 200 at the SB root is `min_raise` (mapped fallback); a raise to 300 at the SB root is the WE-7 bracket (`P_open`, all-in); a BB 3-bet size between `P_3b` and the all-in is bracketed between them; `x_ref` of the SB open to `P_open = 250` is 0.75; **the node lists equal the table of section 6.4 for every `S`** (at `S = 3000` the 4-bet collapses into the all-in, at `S = 1000` the 3-bet collapses into the all-in, at `S = 150` the SB root is {fold, all-in 150} and a limp is EC-01; the percent rule `to * 100 >= 40 * S` or `to >= S`); `tree_hash` equals `menu_hash()`; `factor1326` equals the class row copied to every combo; no `oracle.solve` call is made |
| AT-27 | **Slumbot adapter card handling and street boundary**: 1,000 synthetic server transcripts (random engine hands rendered as server responses that reveal only the bot's hole cards and the board per street, plus any logged live transcripts) replayed through the adapter with `warnings.simplefilter("error")` | No `ValueError` and no `UserWarning`; at most three rebuilds per hand; the placeholder pair is never in the known board; the decoded action history equals the local history; final chips equal the transcript's `winnings`; **the adapter never calls `deal_next_board` itself, `open_street` is called exactly once per street with `engine_already_dealt = True` and only after the response that carries the cards, and `ctx`, the recorded factors and `log2_scale` are bit-identical before and after every rebuild**; a hand that ends on a street-closing opponent token (a fold, or a call on the river) calls `close_street` and `finish_hand` and never waits for a board |
| AT-28 | **Failure paths** (stub with `kill()`, plus one live run killing the worker): kill the oracle (a) during the speculative menu solve, (b) between the menu solve and a node query, (c) during an insertion solve | Never an undefined factor: (a) and (c) end in `rematerialise` or `failed`; (b) `E_NO_SESSION` triggers one `rematerialise`; on `failed` the street's factors are all-ones, `range_mode = none`, flags `range_unknown` (and `range_inherits_unknown` on the next street), hero decides through the failure ladder, the hand completes, and `v_label_weight` is 0.0 for every hero decision row of the street. **The rows written in a failed street insert into the DDL of section 10.2 as written**: bet, raise and all-in rows are `unmodelled` (`translation_kind = fallback`, `tree_hash` = the menu tree hash, `node_path = raw_path`, factor all-ones, `range_mode = none`, flag `range_unknown`), human and bot fold, check and call rows are `native` with the same flag; the same holds for a bot bet chosen by the ladder |
| AT-29 | **R8 hero floor** (live oracle): force a price-guard conversion and a `raise_downgraded` on hands whose solver probability for the played action is 0; plus a **two-street case with two consecutive zero-probability hero actions** (for example a downgraded raise on the flop and another on the turn) | The actual combo's factor is `hero_floor` and flag `hero_combo_floored` is set; after several floored actions the tracked reach of the actual combo is at least `hero_floor * max(reach_now(hero))` at every street start (floor (ii)), equal to the oracle's `range_mode = hero` floor; on the next street the combo has `valid == 1` and its strategy row is readable; the solve was sent with `range_mode = hero` and the actual hole cards |
| AT-30 | **Reproducible labels from stored state**: 20 inserted rows and 20 hero decision rows taken from the database that AT-13 produced (section 10.5); read `reach_ref_*` blobs, re-solve from them (unquantised) | Blob hashes round-trip (blake2b-128 of the stored bytes); the re-solved strategy at the node matches the stored label within `at12_diff` (reach-weighted mean absolute difference per action, TBD-spike) |
| AT-31 | **Asynchronous solve semantics** (stub clock): the human acts while the speculative solve is unfinished | The bridge waits at most `spec_wait_cap_s`, then sends `cancel`; a `cancelled` game with `exploitability_pot <= accept_pot` is used (flag `spec_cancelled`), otherwise EC-20; `street_spent_s` counts blocking waits and insertion `solve_ms` and not hidden thinking time; the stub never holds two sessions (old dropped before the new solve starts); no second `solve` is issued to a busy worker |
| AT-32 | **Flop cache hit predicate** (stub oracle with a canned cache): a hit with matching `reach_root` vectors, `valid == 1` for hero's combo and equal `menu_id`/`tree_hash`/engine/`solver_commit`; misses for (a) a `reach_root` that differs from the cached vectors, (b) a hero actual combo with `valid == 0` in the stored node (a solve cached with `range_mode = exact`: the translator falls to step 3 and never raises `E_HERO_NOT_IN_RANGE`), (c) a different `tree_hash` | The kind is `cache` only on a hit; each miss runs step 3; every lookup logs `cache_lookup{hit, reason}` with the reasons of section 6.2 step 2; the hit rate over a replayed session is computable from the log alone |
| AT-33 | **Limped pot** (stub `PreflopOracle` and limp provider): SB limp (mapped, flag `limp`), then (a) BB check, (b) human BB raise to 200 and to 300, (c) human BB raise to 250 (equal to the node), (d) bot BB iso-raise, each followed by the flop | The BB node list is `check`, `raise:250`, `allin:S`; the min-raise 200 is legal in the engine and classified by the bracket machinery (`x = 0.5`, `f = 0.2222` for 200; `x = 1.0`, `f = 0.8728` for 300), `mapped` with flag `limp_pot` and `street_mapped` (no `preflop_resolve` for limped pots); a raise to 250 equals the node and is `exact` (no mapping, factor = `p_raise`); every row passes the DDL; the flop `reach_root` vectors equal an independent numpy recomputation of the products of the recorded factors within 1e-4 (the class-count masses of section 6.4a are only an illustration) |
| AT-34 | **Range collapse at a street boundary**: a tiny human range (every combo holds one rank) and a dealt card of that rank | The seat's reach is replaced by 1.0 on non-blocked combos, the street-closing action's row gains `range_collapsed`, `delta_log2_scale` is 0 for it, no zero vector reaches `renormalise` or the oracle (no `E_RANGE_EMPTY`), and the next street solves |
| AT-35 | **Re-entrancy and cancellation** (stub clock): submit a second action, a reset and a take-back while an insertion solve is in flight; end a hand with a pending speculative future | Each returns `BUSY` and touches no state (`ctx`, `path`, `factors` and the recorded rows are unchanged); `busy` is cleared in the `finally` even after an exception; `finish_hand` and `close_street` cancel a pending future (the stub records the `cancel`), and no `SolveFuture` is left unowned |
| AT-36 | **S-FLOP-INS gate** (spike script, live oracle): the pruned flop insertion measurement of section 6.1 at 200bb and 100bb on 10 boards each, per engine under test | `docs/spike/oracle_table.md` records p95 wall time, peak RAM and achieved exploitability per engine; the registry's `flop_xlate_mode[engine]` equals the rule's output (`insert` iff p95 <= flop insert budget and RAM within `max_memory_bytes`); for `gtopen` additionally the insertion-mechanics checklist of section 6.1a rule 3 is answered |

### 14.2 Edge-case coverage (every EC id has a test)

| EC | Covered by | Fixture fields or note |
|---|---|---|
| EC-01 limp | AT-04 row, AT-21, AT-33 | `state.street = preflop`, `raw.kind = call` at the root; AT-33 for the continuation |
| EC-02 min-raise | AT-04 row, AT-21, AT-26 | `raw.to = 200` at the SB root |
| EC-03 preflop off-menu raise | AT-04 row, AT-26 | stub `PreflopOracle` lists |
| EC-04 sub-menu bet | AT-04 row | |
| EC-05 between-menu bet | AT-04 row (the worked row of 14.0), AT-06 (WE-1) | |
| EC-06 overbet | AT-04 row, AT-06 (WE-3, WE-5) | |
| EC-07 near-all-in | AT-04 row (a bet one chip below the stack), AT-07 | classifier and solver tree |
| EC-08 all-in | AT-04 row | |
| EC-09 short all-in raise | AT-04 row | flag `short_allin` |
| EC-10 stack below the minimum bet | AT-04 row, AT-05 (MV-3, MV-9, MV-10) | |
| EC-11 beyond the raise cap | AT-04 row, AT-22, AT-22b | fixture `history` builds the street up to the cap |
| EC-12 raise between min-raise and the 2.5x node | AT-04 row, AT-06 (WE-4) | |
| EC-13 snap | AT-04 rows (tie row, illegal-node row), AT-05 (`snap_chips`), AT-07 | |
| EC-14 limped-pot flop | AT-05 (MV-2, MV-10), AT-33 | |
| EC-15 illegal action | **AT-02** (engine rejection) and an optional AT-04 row with `expect_reject: true` | never a translation row |
| EC-16 donk lead | AT-04 row (OOP bet into the previous aggressor uses the ordinary menu) | |
| EC-17 second off-tree action | AT-04 rows (`history`), AT-22, AT-22b | |
| EC-18 other stack depths | **AT-01, AT-05, AT-14, AT-26** (the `S` mix), AT-04 at `S = 20000` and `10000` | a depth is a parameter, not a fixture row |
| EC-19 insertion unusable | AT-04 rows (`stub.insert.status = time_limit` above `accept_pot`, and `error` codes), AT-18 (timeout rate), **AT-31** | the fake clock makes it deterministic |
| EC-20 session failure | **AT-28** (worker kill), AT-04 row (a `cache` node absent from `stub.nodes`), AT-32 | |
| EC-21 zero mass for hero's actual combo | AT-29 | |
| EC-22 human acts during the speculative solve | **AT-31** | |
| EC-23 off-tree action after a snapped action | AT-04 row (`history` with a snapped action, `model_path`), AT-05 (`snapped_path` states) | |

## 15. Open questions and cross-spec requests

Open questions:

1. **All-in as a first-bet node (D2).** The plan says "one raise size plus all-in on every street". This spec reads that as an all-in node at every aggressive decision, first bets included, so the pseudo-harmonic upper bracket always exists. If the oracle spike finds the tree too large, the alternative is `add_allin_threshold` only; then overbets on 200bb flops have no upper bracket (M3 `above_top`) and the fallback becomes unusable for them. (The GTOpen menus of `docs/STATUS.md` offer all-in at every node only at about twice the tree size, section 6.1a.)
2. **Limp and min-raise in the preflop tree.** Should `m1` include an SB limp node (and BB's replies) so that a limp is on-tree? That changes the preflop spec and the preflop CFR size, but limps by humans are common. Currently `preflop_limp_in_tree = false`; limps go through `preflop_resolve` (stub) or the fallback, and the continuation is the limped-pot contract of section 6.4a (limp provider of `solverbot_mvp.md` 6.1; its iso-raise size 250 versus the engine minimum 200 is that spec's choice).
3. **Preflop sizes.** The interim 250 / 900 / 2,100 / all-in menu (section 6.4) and the all-in collapse rule belong to the preflop spec; `docs/STATUS.md` exports use 250 / 875 / 1,925. The multiplier form of an earlier draft is retired. The collapse rule of section 6.4 is the percent rule of `oracle_api.md` 4.10 (`to * 100 >= collapse_allin_pct_stack * S`, default 40) and moves with the sizes; the earlier `force_allin_threshold`-based thresholds are withdrawn (cross-spec resolution v1.3).
4. **Flop insertion.** Decided by S-FLOP-INS (section 6.1) per engine, written to `docs/spike/oracle_table.md`; if it fails for the engine in use, flop off-tree actions stay `mapped` and the held-out off-tree set has no flop rows unless an offline batch is affordable (section 10.4). Open with it: does GTOpen's server support line insertion and removal, narrowed initial weights and a node read by history (section 6.1a rule 3), and does `var_H` need its own `menu_id` family with a re-run of AT-05?
5. **Range mixture below the smallest bet.** With `A = 0` the pseudo-harmonic factor puts part of the check range into the range that bet a tiny size (WE-2: 33%). An alternative is to take `P_raw` purely from the smallest bet node. Run both on the AT-17 sweep and keep the better.
6. **Randomised vs deterministic mapping in the fallback.** Decided (D17): `rand` in play, `det` in fixtures. The evidence is weak: in the paper's Tartanian5 competition results, within the pseudo-harmonic pair the deterministic variant earned more (Det-psHar 597 vs Rand-psHar 568 mbb/hand); the best entry overall was Det-Arith (609). The paper also states that the competition opponents did not exploit action translation, so this is weak evidence for a bot that plays humans, who do. Revisit from AT-16 and AT-17.
7. **Snap tolerance and training weight** for `snapped` rows (0.5%) are guesses.
8. **Pinned solver build.** Confirm the autoref patch (or the `-A dangerous_implicit_autorefs` flag) and `default-features = false, features = ["rayon"]` on the CI toolchain, and the dependency on `oracle_api.md` section 8.5 (solved-game persistence stays off until the `bincode` pin builds).
9. **Hero's range model in Tier B overrides and price-guard conversions.** This spec updates ranges with the solver action actually played (the actual combo floored by R8). If the replaced action had higher frequency in the LLM's own stated mix, the public image of the bot differs slightly from its stated mix; accepted for now.
10. **Slumbot's server rules vs its sample parser.** Only the sample parser was tested. A 10k-hand live run (the Stage 0b plumbing run) should count server-side rejections of our pre-validated actions; expected zero.
11. **Raw equity in the price guard.** `equity(hero)` ignores future streets and is taken against the model range; realised equity may differ. Compare on AT-25 and AT-16.
12. **Mapping after a mapped action (M6).** Disabling insertion for the rest of the street is a simplification; revisit if the spike shows time-outs are rare.
13. **Keeping the menu session during an insertion.** The one-session-per-worker rule makes a discarded insertion cost a `rematerialise` (under a second of solve time on turn and river; the whole rematerialise is unmeasured). A second worker slot for turn and river (tiny trees, negligible memory) would avoid it; the flop cannot afford two games. Decide with the worker layout of the oracle spike.
14. **`hero_floor` and `spec_wait_cap_s` values.** Both are guesses; the first should match the oracle's `floor` default so that tracked and solved ranges agree.
15. **Closed in v1.3: deal identity naming.** One name, `deal_key`: a local deal is `f"{deal_seed}:{deal_index}"`, an external one `f"{external_service}:{external_ref}"` (`hand_history_schema.md` 3.4); `deal_seed` is what `eval_variance.md` and `solverbot_mvp.md` called `session_seed`. (Earlier text: **Deal identity naming.** `hand_history_schema.md` calls the dealing stream `deal_seed` (per session) with `deal_index`; `eval_variance.md` and `solverbot_mvp.md` call the same string `session_seed:deal_index` (`deal_key`). Section 8.4 keys `u_map` by that string; the three specs should use one name.)
16. **Dead money in AT-17.** The sweep excludes the pot from the pair payoffs on purpose (EV homogeneous in the bet size, section 14.1). Whether to add a variant with the pot included, which needs a different smoothness statistic, is open.

Cross-spec requests (changes this spec needs in other specs; none are made here). **Status after the v1.3 cross-spec resolution:** every request to `oracle_api.md` below is adopted there except the optional ones: `cache_node` (5.3), the `query` field `action_ev_net` (4.5), the line grammar and order (4.3 rules 5 and 7(d), item (h)), the engine minimum as `spot.min_bet` (4.3 rule 14), the percent collapse rule (4.10) and the villain-lock rule (4.7 item 6); request (e) `deterministic` is withdrawn in favour of a worker started with `--threads 1` (`oracle_api.md` 4.11, 3); `preflop_resolve` stays out of v1.

| Spec | Request |
|---|---|
| `oracle_api.md` | (a) **P-mode as the translation insertion path.** State in section 4.7 / decision D5 that the action-translation bridge inserts with `solve` plus `tree.add_lines` plus `tree.remove_lines` plus narrowed `ranges.*.w1326` plus `range_mode = hero` (P-mode), that `ensure_session` with re-root locks is the L-mode reference and the path for callers without tracked ranges, and that an `E_NODE_UNREACHABLE` from either path is handled by EC-19 of this spec. (b) A **`cache_node(spot_key, history) -> NodeDense or None`** read of a stored `walk` node with no live game, repeatable within a hand (section 4.5, flop `cache` kind). (c) Confirm the `query` field names `action_ev_net`, `combos`, `reach`, `equity` used in section 4.5 and that `floor` defaults to 0.001 (the `hero_floor` match). (d) No new flag is needed for the raise cap: `max_raises_per_street` has the meaning of 4.3 rule 4 in both mechanisms and keeps the explicit inserted action (the earlier `tree.cap_after_add_lines` request is withdrawn). (e) **Withdrawn (v1.3):** the optional `deterministic` request flag; end-to-end replay uses a dedicated oracle worker started with `--threads 1` (`oracle_api.md` 3 and 4.11). (f) `preflop_resolve` per section 8.5. (g) Optional: a second worker slot for turn and river insertions (open question 13). **(h) Line grammar and order (blocker-level, decision D18):** 4.3 rule 5 must let a `remove_lines` entry end in `fold`, `check`, `call`, `bet:N`, `raise:N` or `allin:N` (the library's `remove_line` accepts any `Action`), and must fix the order **`add_lines` (increasing length), then `remove_lines` (increasing length), then the cap pruning of the fallback mechanism** (rule 4 currently says build, `remove_lines`, `add_lines`, prune; rule 5 says only "increasing line length" without saying whether the two lists interleave), also in the pruning-fallback sequence and in rule 7(d); a removal whose target is absent is a hard `E_TREE_INVALID`, not a skip. **(i) Cap wording:** 4.3 rule 4 says "(cap+1)-th aggressive action"; say "(cap+1)-th raise (the (cap+2)-th aggressive action, counting the opening bet)" so that the pruning fallback protects and drops the right node. **(j) Flop-engine addendum** for the GTOpen decision of `docs/STATUS.md` (section 6.1a): which operations the GTOpen adapter implements, the `menu_id` family for `var_H` / `var_I` / `v1g`, and that sections 4.3 to 4.7 are validated for `postflop-solver` only. **(k)** `PreflopSolution.actions(line)` applies the small-stack all-in collapse of section 6.4 and returns the names `raise:N`, `allin:N` (the key spelling `open:N`, `3b:N`, `4b:N` stays in `solverbot_mvp.md`) |
| `hand_history_schema.md` | Replace the placeholder token vocabulary with section 4.2; the hand header (`hands`) carries `xlate_policy` (exists), and also `flop_xlate_mode` and `flop_engine`; define `node_path` as the space-separated street-local token list after the action's appended tokens (unbounded TEXT, soft limit 200); link `translation_kind` derivation (4.2, including `unmodelled` -> `fallback`); add the columns `session_kind`, `quant_bits`, `prune_below`, `exploitability_chips`, `exploitability_node_pct`, `reach_ref_0`, `reach_ref_1`, `factor_ref` of section 10.2; provide the content-addressed blob store for float32[1326] reach and factor vectors (section 10.4) with retention at least as long as the decision payloads it serves; confirm `hand_uid` / `hand_id` (section 4.1, example `s-20261016a-h413`); follow section 8.4 for `u_map` (keyed by the deal identity, never by `hand_uid`) and name the deal-key string once (open question 15); the dataset tables (`dataset_sources`) materialise the weight of `v_label_weight` (section 10.3 rule 3) |
| `solverbot_mvp.md` | Use `flop_xlate_mode` (or alias `flop_offtree_mode`) with the **default `insert`** and the S-FLOP-INS rule of section 6.1 (its open question 5 records the older `map_only` default), `xlate_policy` (Slumbot only `map_only`; arenas and the GTO Wizard gate `insert`), and the section 8.3 response rule; **use `mapping_mode` of section 13 (`rand` in play, `det` in fixtures) and drop its deterministic wording for live play (decision D17)**. **Reword the parenthetical in section 4.2** ("the same cap as `action_translation.md` `max_aggr_per_street = 3`"): this spec has no `max_aggr_per_street` key; `max_raises_per_street = 2` is the oracle definition (opening bet plus two non-all-in raises, 3 aggressive actions) in both specs. Adopt `call_price_guard = off` by default, `hero_floor` (R8, factor floor and reach floor) as the name of its `range_floor` for the bot's own combo, the failure ladder hooks of section 6.5 here (`failure_ladder_decision`), the preflop interim contract of section 6.4, and the limped-pot contract of section 6.4a (node list `check`, `raise:iso`, `allin`; its limp provider supplies `p_check`, `p_raise`) |
| `spot_schema_v1.md` / `prompt_template_v1.md` | No change to `[LEGAL]` (deferred to prompt section 4.9). `spot_schema_v1.md` and `oracle_api.md` list 900 / 2,100 as preflop placeholders: they equal the interim values of section 6.4 and nothing is decided (`docs/STATUS.md` exports use 875 / 1,925); neither spec should treat the retired 3.0 / 2.25 multipliers as decided |
| `eval_variance.md` / eval specs | Own the GTO Wizard and scripted-bot adapters (section 9.6; they run `insert`, and the gate report states `xlate_policy`, `flop_xlate_mode`, `flop_engine`) and the report rule that off-tree results state their street coverage (section 10.4); key common random numbers by the deal identity of section 8.4 |
