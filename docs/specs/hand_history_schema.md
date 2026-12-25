# Hand-History Schema (SQLite) - `docs/specs/hand_history_schema.md`

Spec version: `hh-1.2.0` (draft for the Stage 0a freeze; revises `hh-1.1.0` after two further independent reviews). Written 2026-10-16, revised 2026-10-17. Owner: `engine/` (the `hh` library) with `eval/` and `ui/` as readers.
Stage: frozen in Stage 0a, implemented in Stage 0b, then extended only by additive migrations (section 13). The `hh-1.1.0` freeze blocker, the decision-draw algorithm, is closed here (section 3.4, rule `u1-v1`); what remains before the freeze are the amendments the sibling specs owe this one (section 15, item 15) and the two deviations that need the plan owner's acceptance (section 15, item 16). **Cross-spec resolution v1.3 (2026-10-17, section 15 item 19)** adds the DDL, rules and tests it lists; every addition is additive, so no migration is needed before the first use, and the table and view counts quoted in section 0 predate it (it adds the table `audit_labels` and the views `v_ui_faith` and `v_hand_resumable`).

This spec defines everything the system records about play: sessions, players, deals, hands, actions, bot reasoning, solver audits, duplicate pairs, opponent statistics, the model registry, the dataset lineage and the run ledger. It is self-contained: nothing here requires reading the project plan. Where a neighbouring spec owns a vocabulary (action tokens, prompt template, spot hashes, menu definitions, claim and verdict names, leak filter), this spec stores the value as an opaque string, names the owner, and checks only the shape.

## 0. What was verified while writing this spec

Everything below was executed on this machine (Windows 11, Python 3.12.10, SQLite 3.49.1, PokerKit 0.7.7) by scratch harness code that is not part of the repository (a corpus generator that plays hands through PokerKit and writes them through the DDL in writer order, a loader that extracts the SQL blocks from this file, and a test script); section 14.3 lists what the real test suite must ship. The `hh-1.1.0` harness was not kept, so none of its results are carried over: this section describes `hh-1.2.0` only.

- The DDL (section 4: 38 tables, all `STRICT`, with generated columns, `WITHOUT ROWID`, expression and partial indexes, CTE subqueries inside triggers; 20 triggers), the seed rows (section 4.2, including the `m1` menu row with its recomputed hashes) and the 27 views (section 6) load, and every view is selectable. The 35 AT blocks (AT-01..AT-34 and AT-03b) split on the stated regex and execute.
- A synthetic corpus of **133 hands** (761 action rows, 337 bot decisions, 115 deals) was played through PokerKit with the normative factory of section 3.6 and written in writer order (hand header, blind rows, actions, street-by-street board updates, translation trace, bot decision, reasoning, claims, audits, finish, facts): 40 self-play hands of Tiers A, B and C (84 overrides, 25 fallbacks, 3 Tier A repairs, and oracle answers that were `cache_nearest` 20 times, `timeout` 5 times and `error` 6 times), 37 human-session hands (one aborted by a crash, two sessions abandoned by timeout), 8 scripted corner hands (a limp-raise, two walks, a chop on a royal board, a preflop all-in, three flop all-ins), 34 duplicate-session hands (14 complete, 1 open and 1 void `card_swap` pair, 3 `replay` pairs), 14 external hands (7 Slumbot hands whose deal is filled as cards are revealed, 7 GTO Wizard hands whose cards stay `??`, one of them an all-in runout without all-in EV), 18 all-in runouts in all, and 52 limps stored as `fallback` (20), `inserted_live` (9) and `not_applicable` (23), plus one inserted raise and one `nearest_node` bet. `PRAGMA integrity_check` and `foreign_key_check` are clean and **every AT block returns zero rows**.
- Each new or changed AT block was checked for being non-vacuous: **22 sabotage cases** (a silent token change, a claim counter mismatch, a mix that does not sum to 1, mix rows on a timeout audit, a stale facts row, a limp with the wrong `to_call`, a false override reason, a missing `live_check`, a runout hand without all-in EV, an exact trace stored as `nearest_node`, a limp without its flag, an unregistered menu and depth, a broken button alternation, a player that changed sides, a deal replayed in one run, a cluster on a preflop decision, a Tier C check whose draw is not the played token, a Tier A fallback with the Tier B policy, a timeout session closed as normal, a held-out cluster inside a dataset, a board that is not the deal prefix, a timeout fold at a free check) were each detected by the intended AT.
- **86 harness checks passed**, of which: 50 CHECK and trigger behaviours (the limp rule and its three rejections, the timeout rule, the board-prefix and growth triggers with `v_ui_hands.board` growing 3, 4, 5 cards, the all-in EV trigger and its external exemption, delete protection and the `allow_purge` bypass, the external-deal fill trigger, `rng_k = (rng_m * 100) >> 53`, the eval key with estimator, opponent and interval kind, the metric foreign key, the audit status CHECKs, the fallback and override tier triggers, `canon_perm`, `solver_visible`, `timed_out`, `repaired`, think-text and claim-shape CHECKs), the 100 stored local deals regenerating bit-exactly with the conformance vector, **117 complete local hands replayed through PokerKit with equal actors, stacks and payoffs** (PT-01), the seat mapping of seed 42, index 0 equal to `solverbot_mvp.md` 4.3, `INSERT OR IGNORE` on a seed/index collision, a seed of `2^63 - 1` and an index above `2^53` round-tripping, and `VACUUM INTO` plus the AT blocks on the snapshot.
- **PT-11a**: `rng_m` and `rng_k` of all 337 decisions were recomputed from `rng_deal_key` and the prefix rebuilt from `actions` with no mismatch, the integer rule and `floor(100 * u)` agree on all 337, and the four golden vectors of section 3.4 and `slumbot:ab12cd34:7` reproduce. **PT-11c**: over 37 duplicate-pair positions, the 20 with an identical public prefix share `rng_m` and the 17 with diverged prefixes were not compared. Swapping `player_x_id` and `player_y_id` negates `x_net_chips` for all 14 complete `card_swap` pairs.
- **PT-07b**: two identical deterministic policies over 2,000 `card_swap` pairs give a pair score of exactly 0 on every pair while 3,934 of 4,000 single hands are non-zero; a card-dependent stochastic policy (strength from the 7-card category plus noise of width 0.3) over 20,000 pairs gives `Var(pair) / (2 Var(single)) = 0.364`. (An earlier try with card-blind random actions gave 0.947: card luck is a small part of that variance, so the stochastic test needs a card-dependent policy.)
- **PT-09**: the prune job of section 10 run on the aged corpus nulls the think text of 61 of 337 reasoning rows (all the unprotected self-play rows, none of the protected, human or eval rows), leaves the payloads of the promoted lineage, prunes an unprotected and an old unreferenced blob while keeping a protected one and a young unreferenced one, and every AT block still returns zero rows. **PT-17**: with `set_authorizer` (top-level reads only of the five UI views, nested reads inside any `v_*` view) all five views are readable and every base table tried (`deals`, `hands`, `reasoning`, `bot_decisions`, `solver_audit`, `claim_checks`, `players`, `decision_payloads`, `action_translations`, `blobs`, `hh_maintenance`), `v_hand_holes` and `v_trainable_hands` are denied. **PT-27**: `v_ev_loss_bb100` equals an independent computation for all 26 rows across 4 play runs.
- The section 12 hand was built through the DDL (3 bot decisions with real `u1-v1` draws, translation traces, live checks and mix rows): the arithmetic quoted there is read back from the database, and every AT block returns zero rows for it except AT-14, which needs a ledger. Its PHH export (both audiences) loads and replays in PokerKit with warnings treated as errors; its text export loads in PokerKit's PokerStars importer (one `time_zone_abbreviation` warning) with `players = ['villain','hero']`, `seats = [1, 2]` and the right final stacks.
- The menu entry of `oracle_api.md` 4.10 hashes to `H(entry) = 6318193ecfbd55c837bf544fe75aa766`, `tree_hash = a1d29410a96233972a76453499ad3a3b` and `tree_key = a248a6097f4ff3702cb90c2949653407`, exactly the values of that spec; the canonical-JSON test vector, the agent-config hash and the numeric hand reference `969151137648352` were recomputed.

Status of every test of section 14 as of this revision (the scratch harness above; "run, passed" means the stated pass condition held; **tests marked not run have never passed**):

| Test | Status |
|---|---|
| AT-01..AT-34 (including AT-03b) | run, passed (zero rows on the corpus; on the one-hand worked example every block except AT-14, which needs a ledger), each new or changed block detected its sabotage case (22 of 22) |
| PT-01 | run, passed (117 of 117 local-deal hands) |
| PT-02, PT-02b | run, passed (100 deals regenerated, vector reproduced, seat mapping equals the sibling's) |
| PT-03, PT-03b | partly run: the section 12 hand exported in both audiences loads and replays with warnings as errors, the masked export loads; the corpus-wide exporter and the leak scan are not built |
| PT-04, PT-04b, PT-04c | partly run: the section 12 hand and a showdown hand load in PokerKit's importer with the seat convention of 11.2; no corpus-wide run, name collision rule not built |
| PT-05, PT-05b | not run (archive writer and ingest not built; the canonical dump is specified in 11.1) |
| PT-06 | not run (writer not built); the abandonment shapes are in the corpus and AT-21 and AT-34 pass on them |
| PT-07, PT-07b | run, passed on the corpus pairs (14 complete, 1 open and 1 void `card_swap` pair, 3 `replay` pairs; negation holds) and with the PT-07b figures above; the 100-pair populations of PT-07 are not generated |
| PT-08 | not run: the corner hands exist in the corpus, the independent implementation of section 7 was not rebuilt in this revision |
| PT-09 | run, passed (figures above) |
| PT-10 | partly run: AT-12 and AT-17 pass on a corpus with external players and non-consenting humans; revocation, the loosening update, the dataset builder and the exporter refusal are not run |
| PT-11 | a and c run, passed; b not run (needs the algorithm owner's code) |
| PT-12 | not run (needs the translator; AT-16 and AT-28 pass for the stub-style rows) |
| PT-13 | not run for `hh-1.2.0` (the corpus build took 15 s including one 15.5 s preflop enumeration; the `hh-1.1.0` measurements of the as-of query stand and are repeated by PT-13) |
| PT-14 | not run (no migration exists yet) |
| PT-15 | partly run: `VACUUM INTO`, `integrity_check`, `foreign_key_check` and the AT blocks on the snapshot passed; the scheduled task is a deployment checklist item |
| PT-16 | partly run: `bet_menu_hash`, `tree_hash`, `tree_key` and the stored text recomputed with the oracle's `CJ`/`H`; the spot-hash recomputation needs `spot_schema_v1.md` code |
| PT-17 | run, passed |
| PT-18, PT-19 | not run (writer, packet schema not built) |
| PT-20 | partly run: `INSERT OR IGNORE` keeps the stored deck on a collision; the writer's comparison and raise are not built |
| PT-21 | partly run: `bet_menu_hash`, `sha256`, `agent_config_sha256` and the deck hash formulas recomputed; packet and dataset hashes not run |
| PT-22 | run, passed |
| PT-23 | partly run: the trigger behaviour (fill accepted, known card change rejected, repeated `(service, ref)` rejected) passed; the writer path is not built |
| PT-24 | partly run: seed `2^63 - 1` and an index above `2^53` round-trip through INTEGER with the layout fields; the packet writer and schema are not built |
| PT-25 | not run (needs the prompt spec's parser) |
| PT-26 | partly run: the poll-loop lock (waiter acquires after release in 0.47 s, raises after its timeout, acquires 0.02 s after the holder is killed) passed; `import zstandard` fails on this machine |
| PT-27 | run, passed (26 rows, 4 play runs) |
| PT-28 | not run (writer not built) |

Facts taken from sources that the design depends on:

| # | Fact | Source |
|---|---|---|
| F1 | PokerKit heads-up with `blinds=(50,100)`: player index 0 is the big blind (bets `[100, 50]`), player index 1 is the button and small blind and acts first preflop; index 0 acts first on every later street. The first `deal_hole` call goes to index 0. | executed against pokerkit 0.7.7 |
| F2 | With `Automation.CARD_BURNING` PokerKit burns a card itself from its own deck (observed: a `UserWarning` "not recommended to be dealt" when a scripted board card was dealt afterwards), so scripted decks are unsafe. The engine must not use that automation; it calls `burn_card("??")` (unknown card) before each board deal. | executed against pokerkit 0.7.7 |
| F3 | `complete_bet_or_raise_to(x)` takes the actor's total commitment on the current street ("raise to"); PHH writes it as `pN cbr x`. | executed; PHH required-fields page |
| F4 | PHH no-limit hold'em: `variant = 'NT'`, required fields `antes`, `blinds_or_straddles`, `min_bet`, `starting_stacks`, `actions`; optional `players`, `seats`, `seat_count`, `hand`, `finishing_stacks`, `winnings`, `time`, `time_zone`, `year`, `month`, `day`, `venue`, `event`, `table`, `currency`, `time_limit`, `time_banks`; actions are `d dh pN cards`, `d db cards`, `pN cc`, `pN cbr amount`, `pN f`, `pN sm [cards]`; `# comment` may follow any action. The PHH optional-fields page lists `hand` as "String or integer" while its description says it "should be an integer". PokerKit accepts custom top-level tables through `user_defined_fields`, and emits a `UserWarning` for any table whose name does not start with an underscore (reproduced: `holdem_llm_bot` warns, `_holdem_llm_bot` is clean). | PHH docs (fetched 2026-10-16); `pokerkit/notation.py`; executed |
| F5 | PHH `p1` is PokerKit player index 0 (the big blind heads-up); `blinds_or_straddles` is written `[50, 100]` regardless. `HandHistory.from_game_state(game, state)` builds the history but leaves `finishing_stacks` and `winnings` unset (the exporter sets them); `dumps()`/`loads()` serialise, iterating a loaded history yields states. `loads` accepts unknown hole cards written `????` (a masked export loads and replays; re-run 2026-10-17). | executed |
| F6 | PokerKit has `HandHistory.from_pokerstars` (import only; it returns an iterator of histories, and warns about `time_zone_abbreviation`) with regexes for `PokerStars Hand #N:`, `Table '...' N-max`, `Seat N: name (X in chips)`, `Dealt to name [cards]`, `name: bets|raises X`, `name: calls|checks|folds`, `name: shows [cards] (description)`, `*** FLOP/TURN/RIVER ***`. It has no PokerStars exporter. Its `raises` regex captures the first number after the verb, so the text export writes the PokerStars-standard `raises <increment> to <total>`. | `pokerkit/notation.py` (GitHub main); executed |
| F7 | postflop-solver `Action` enum: `None, Fold, Check, Call, Bet(i32), Raise(i32), AllIn(i32), Chance(Card)`. `compute_exploitability(game)` returns `(mes_ev[0] + mes_ev[1]) * 0.5` for an unraked game, i.e. the mean of the two players' best-response gains, in chips (`utility.rs` lines 279-291). `solve(game, max_num_iterations, target_exploitability, print_progress)` stops when `exploitability <= target_exploitability`, comparing the two values directly, so the target is an absolute number of chips (`solver.rs` lines 55-80). Pinned clone HEAD: `9d1509fe5077d019825f833eed04b16d342dfda1` (2023-10-01). | `third_party/postflop-solver/src/*.rs` |
| F8 | `State.show_or_muck_hole_cards(status_or_hole_cards=None, player_index=None)`: with `True` the showdown player's hand is shown, with `False` mucked, and with no argument it is shown "if and only if there is a chance of winning the pot or it is an all-in situation", otherwise mucked. In an all-in the showdown order (both hands shown) comes before `select_runout_count` and the board deals; in a non-all-in hand it comes after the river. Driving `show_or_muck_hole_cards(True)` once per showdown player (instead of the `HOLE_CARDS_SHOWING_OR_MUCKING` automation) shows both hands and still pushes the chips. | installed `pokerkit/state.py` docstring; executed |
| F9 | With the factory call of section 3.6: `can_fold()` is False at a free-check spot (the big blind's option, a flop check spot), so a fold there is illegal; `while state.can_show_or_muck_hole_cards(): state.show_or_muck_hole_cards(True)` shows both hands (showdown operations with two and two cards) and leaves stacks and payoffs unchanged; adding `HOLE_CARDS_SHOWING_OR_MUCKING` to the same river check-down mucks the loser (`HoleCardsShowingOrMucking.hole_cards == []`); after `HAND_KILLING` the loser's `state.hole_cards` is `[]`; adding `RUNOUT_COUNT_SELECTION` leaves the operation list of a heads-up all-in identical (`can_select_runout_count()` is False), and in the all-in both hands were shown (player 1 first) before the board was dealt. | executed against pokerkit 0.7.7 |
| F10 | `HandHistory.from_pokerstars` matches only text that starts with the literal `PokerStars Hand #` (a text starting `LocalSite Hand #` yields zero hands and no error) and takes `players` and `seats` from the `Seat N:` lines: with Seat 1 = big blind and Seat 2 = button it yields `['villain','hero']` and `[1, 2]`, equal to the PHH fields of 11.2 (the old layout with the button in seat 1 yielded `[2, 1]`). Showdown descriptions are free text: `One pair`, `High card` (from `StandardHighHand.from_game(hole, board).entry.label.value`) load and replay. | executed against pokerkit 0.7.7 |
| F11 | A poll loop of `msvcrt.locking(fd, LK_NBLCK, 1)` every 20 ms acquires a lock another process held as soon as it was released (0.47 s in the test), raises after its own timeout, and finds the lock free 0.02 s after the holder process was killed. | executed (two processes, Python 3.12.10) |
| F12 | `zstandard` is not installed on this machine (`import zstandard` raises `ModuleNotFoundError`); the archive and the blobs need it. | executed |

## 1. Design rules

1. Serialised writers through one library. Every mutation goes through the `hh` library (section 8): short transactions serialised by an OS-level lock file. Readers use read-only connections, and the UI reads only through `v_ui_*` views.
2. **One schema.** This is the only hand-history schema. `solverbot_mvp.md` 4.4 and `eval_variance.md` 2.2 read and write it through the projection of section 8.7; no sibling keeps a second copy of hands, actions or decisions.
3. The log is raw and replayable; everything else is derived. A hand is fully reconstructible from `deals` + `hands` + `actions` through PokerKit and the engine factory of section 3.6 (test PT-01). Statistics, results and EV-loss tables are views or rebuildable tables over those rows (rule 10).
4. Chips are integers. Money is never a float. EVs from the oracle are REAL in big blinds and live only in the audit tables.
5. Every decision row carries the versions that produced it: bet menu, prompt version, model version, oracle commit, decision-draw algorithm, and (through its hand and session) the run. The columns are `NOT NULL` or `CHECK`ed where the tier makes them mandatory; a row without them is invalid.
6. Deals are immutable and addressable, so duplicate play can re-deal exactly (section 3.2). The one exception is an external deal, which may fill cards the service reveals later.
7. Raw and translated actions are both stored. `raw_amount_to` is what was played; `translated_token`/`node_path` say which tree node the engine and oracle treated it as; `action_translations` stores how.
8. Reasoning is stored in full but displayed only through `v_reasoning_visible` and the other `v_ui_*` views (section 9). No UI or exporter reads `reasoning.think_full` directly.
9. Every hand has a `data_use` flag (`train_ok`, `eval_only`, `no_export`) that is fail-closed: it is stored as the most restrictive of the writer's value, the session default and the per-player rule, by trigger. Dataset builders read only `v_trainable_hands` (AT-12, AT-17).
10. Opponent statistics are a pure function of `hands` + `actions` (facts version `f1`). They are materialised for speed and must equal a from-scratch rebuild (AT-11).
11. Constraints live in the database where SQLite can express them (STRICT types, CHECK, FK, triggers); everything else is an acceptance test, not a convention.

## 2. Table map

| Group | Tables | Purpose |
|---|---|---|
| Ledger | `schema_meta`, `runs`, `run_inputs` | seeds, commits, library versions per pipeline invocation |
| Game definition | `bet_menus`, `game_configs`, `game_config_menus` | versioned menu, blinds/stack parameters, which menu may be played at which depth |
| Registry and data | `model_versions`, `model_train_datasets`, `model_status_history`, `eval_metrics`, `model_evals`, `datasets`, `dataset_sources`, `dataset_spots`, `heldout_spots` | models, training lineage, the metric registry, evaluations, dataset snapshots, held-out blocklist |
| People | `players`, `player_classifications`, `sessions`, `session_players` | humans, bots (model + tier + config), scripted and external opponents |
| Hands | `deals`, `hands`, `actions` | immutable deals (local or partial external), hand headers, every betting action |
| Translation trace | `action_translations`, `translation_audit`, `blobs`, `range_snapshots` | how each off-tree action was handled, and the content-addressed reach and factor vectors that make an inserted state reproducible |
| Bot decisions | `bot_decisions`, `decision_payloads`, `reasoning`, `claim_checks`, `audit_labels`, `solver_audit`, `solver_audit_actions` | per-decision tier, timing, draw, reasoning, verification, human audit labels, solver comparison |
| Duplicate | `duplicate_matches`, `duplicate_pairs` | pairing of hands that share a deal |
| Statistics | `player_hand_facts` (materialised), `v_player_stats`, `v_session_player_stats` | VPIP, PFR, 3-bet, c-bet, fold-to-c-bet, fold-to-barrel, WTSD with opportunity counts |
| Derived and maintenance state | `deal_counters`, `archive_pending`, `hh_maintenance` | deal allocation, archive replay markers, the purge switch |
| Views | `v_street_aggressor`, `v_player_hand_facts_src`, `v_hand_results`, `v_session_results`, `v_trainable_hands`, `v_duplicate_pair_results`, `v_pair_status`, `v_hand_hold`, `v_reasoning_visible`, `v_hand_holes`, `v_ui_hands`, `v_ui_actions`, `v_ui_audit`, `v_ui_claims`, `v_ui_faith`, `v_hand_resumable`, `v_decision_ev_loss`, `v_hand_ev_loss`, `v_ev_loss_bb100`, `v_override_rate`, `v_mining_queue`, `v_latest_evals`, `v_latency_summary` | derived, read-only |

## 3. Conventions

### 3.1 Units, identifiers, encodings

| Item | Rule |
|---|---|
| Chips | `INTEGER`. Blinds 50/100, so 1 bb = 100 chips. Stack depth is a `game_configs` row (200bb = 20,000 chips benchmark; 100bb = 10,000 fallback). Stacks are equal and reset each hand (`CHECK start_stack_a = start_stack_b`, AT-20 ties them to the config). |
| EV and loss | `REAL` in bb (`*_bb`). Every `*_ev_bb` is the net EV of the whole hand measured from hand start, in bb (`oracle_api.md` 2.4 `ev_net_bb`: fold = minus the chips already invested), so only differences between actions at one node are meaningful (`ev_loss_bb`). **Two named quantities (`oracle_api.md` D8, cross-spec resolution v1.3):** the audit columns of this schema are `ev_net_bb`; the EV that is printed in `[SOLVER]` and stored in dataset rows is `ev_gross_bb = ev_net_bb + ev_baseline_bb` (fold = 0), and it appears here only inside payload JSON. Exploitability: chips from the solver plus a pot fraction (generated). |
| Time | Two kinds. `*_at_ms` / `t_request_ms` / `t_action_ms` are wall-clock epoch milliseconds UTC for display and ordering of events. Durations (`latency_ms`, `t_features_ms`, `t_solve_ms`, `t_llm_ms`, `t_total_ms`) are measured by the producing process with a monotonic clock around the call (never a difference of wall-clock reads, which can jump) and are `CHECK >= 0`. A separate LLM server is timed from the client side of the request. |
| JSON | `TEXT`, guarded by `json_valid()` (NULL allowed where the column is nullable). Stored in canonical form where a hash covers it (section 3.5). **Seeds and deal indices are decimal strings in every JSON document** (packets, PHH custom tables, JSON Schema `"type":"string","pattern":"^[0-9]{1,19}$"`), never JSON numbers: a consumer that parses numbers as doubles (JavaScript, `jq`, some notebooks) silently corrupts integers above 2^53 and with them deck regeneration and duplicate pairing. The writer converts at the boundary and the columns stay `INTEGER`; PT-24 round-trips seed 2^63-1. |
| Booleans | `INTEGER` 0/1. NULL means unknown or not applicable, never "false". |
| Cards | two characters: rank `[2-9TJQKA]`, suit `[cdhs]` (`Ah`, `Td`); `??` is an unknown card (external deals, burns). Holes are 4 characters (`AhQd`), boards concatenated (`Ks9h4cTs`). |
| IDs | surrogate `INTEGER PRIMARY KEY` plus a stable text key where ingest must be idempotent (`hand_uid`, `run_uid`, `session_uid`, `match_uid`, `player_uid`). Formulas in section 3.5. |
| Tokens | `translated_token`, `final_token`, `best_action` etc. are action tokens of `docs/specs/action_translation.md` section 4.2, which supersedes the placeholder vocabulary of `hh-1.0.0`: `fold`, `check`, `call`, `bet:<to>`, `raise:<to>`, `allin:<to>` (`<to>` = the actor's street total in chips), at most 24 characters. `node_path` is the street-local, space-separated token list up to and including the action (`check bet:825 raise:1700`). Preflop solution names are converted at the boundary (`open:N`, `3b:N`, `4b:N` become `raise:N`). Two spellings exist and must not be mixed: the *tree* token (the node the oracle solved, `translated_token`) and the *real* token (the amount the engine applied, rebuilt from `kind`, `amount_to`, `is_all_in`, used by the draw of section 3.4). They differ only after a `nearest_node` or `fallback` mapping. |
| Spot identity | `spot_hash` is the decision identity of `spot_schema_v1.md` 5.4 (32 lowercase hex characters, includes the hero hand, suit-canonical); `oracle_spot_hash` is the oracle cache key of `oracle_api.md` section 8 (a different object); `board_cluster_id` is the suit-isomorphic flop class, the string `ids.flop_class` of `spot_schema_v1.md` 4.2 (for example `Kc9d4h`, one of 1,755 classes), which is also `eval_variance.md`'s `cluster_id` and `solverbot_mvp.md`'s `canon_board_cluster`, for every postflop spot (a turn or river spot has its flop's class), and **NULL for preflop decisions, audits and dataset spots** (preflop is outside the cluster split; there is no `PF:<line_family>` or `PRE` pseudo-cluster; AT-32). This spec stores them and checks shapes (AT-26); it does not define them. |
| Connection setup | `hh.db.connect()` runs `PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000; PRAGMA synchronous = NORMAL;` on **every** connection (all three are per-connection settings; SQLite defaults foreign keys to off, and a `PRAGMA` inside the DDL file would only configure the connection that applied it). `journal_mode = WAL` is persistent and set by `db init`. |

### 3.2 Sides, seats, the deal

- A **side** (`A` or `B`) is one of the two player slots of a hand: `hands.player_a_id` and `player_b_id` (`CHECK player_a_id <> player_b_id`). The **seat** is the PokerKit index: the button side (`hands.button_side`) is the button and small blind and sits at index 1, the other side is the big blind at index 0 (F1). `actions.actor_seat` stores the index; trigger `trg_actions_actor_ok` rejects a row whose player or seat contradicts the hand header. What duplicate play keeps fixed is the **seat's cards**: in a `card_swap` pair the button side stays the same side and the two players swap sides, so each seat's two cards are played once by each player (section 5.4). Which side holds which cards is `v_hand_holes`.
- **Deal rule DR1 (seat based, fixed for `deal_algo = 'sha256-fy-v1'`).** `deck_order` is 52 cards x 2 characters in dealing order. Cards 1-2 are the hole cards of the **big blind** (PokerKit index 0, `deals.hole_bb`), cards 3-4 those of the **button/small blind** (index 1, `deals.hole_btn`), 5-7 the flop, 8 the turn, 9 the river. Burn cards are not recorded (PokerKit burns are unknown `??`). This is the layout of `solverbot_mvp.md` 4.3 (`deck[0:2]` seat 0, `deck[2:4]` seat 1) and of the first-`deal_hole`-goes-to-index-0 behaviour of F1, so the engine passes cards 1-2 first. The `hh-1.1.0` layout (cards 1-2 to side A whatever the button) disagreed with `solverbot_mvp.md` for the same golden deck and is withdrawn. PT-02b asserts both specs give seed 42, index 0: seat 0 `3sJc`, seat 1 `7sAs`.
- **External deals** (`deal_algo = 'external'`, Slumbot and GTO Wizard hands): the service reveals only our hole cards, the board it dealt and, at showdown, the opponent's cards. `deck_order` keeps the 104-character layout of DR1 with `??` for every card never revealed (the opponent's hole cards after a fold, the undealt board, positions 10-52). The bot's cards sit at positions 1-2 or 3-4 according to its seat (Slumbot `client_pos`: 0 = big blind). `deal_seed` is NULL, `deal_index` is 0, and the natural key is **`(deal_algo, external_service, external_ref)`** (`external_service` is `slumbot` or `gto_wizard`, so ids of different services cannot collide; for Slumbot `external_ref = <slumbot session id>:<hand_no>`, for GTO Wizard the service's own hand reference `<ref>`; so `deal_key` is `slumbot:<session>:<hand_no>` and `gto_wizard:<ref>` respectively, section 3.4). `deck_sha256 = SHA-256(external_service || '|' || external_ref)` is therefore stable when more cards become known, and `trg_deals_immutable` lets the writer update such a deal when the new `deck_order` only fills positions that were `??` (nothing else, and nothing known may change). Constraints: `deal_seed IS NULL`, `external_service IS NOT NULL` and `external_ref IS NOT NULL` iff external, local decks contain no `?`, external decks are `??` from card 10 on, and AT-03b checks that the known cards are distinct. In external sessions our agent is side A and the service side B. Duplicate pairs on external deals are impossible (trigger) because the cards of the other side are not ours to re-deal.
- `deals` is immutable (`trg_deals_immutable`; the external-fill exception above) and never deleted except by `hh purge` (`trg_deals_frozen_del`). A deal may be played in many hands (duplicate, replay, re-evaluation). Uniqueness: `UNIQUE (deal_algo, deal_seed, deal_index)`, `UNIQUE (deal_algo, external_service, external_ref)` and `UNIQUE (deal_algo, deck_sha256)`.

Deck generation `sha256-fy-v1` (so a seed regenerates the deck without depending on a NumPy version):

```
canonical order: for rank in "23456789TJQKA": for suit in "cdhs": rank+suit      (2c 2d 2h 2s 3c ... As)
stream(seed, index): for k = 0,1,2,...: block_k = SHA256(b"hh-deal-v1" || u64_be(seed) || u64_be(index) || u32_be(k))
                     read each block as eight big-endian unsigned 32-bit words, in order, across blocks
Fisher-Yates:        for i = 51 down to 1: n = i+1; lim = (2^32 // n) * n
                       repeat x = next_u32() until x < lim;  j = x % n;  swap(deck[i], deck[j])
deck_order = concatenation of the shuffled deck
```

Conformance vector (every implementation must match it, test PT-02; re-run on 2026-10-17): `deal_seed = 42, deal_index = 0` gives first nine cards `3sJc7sAs3d8c5h7h9h`, i.e. big blind (seat 0) `3sJc`, button (seat 1) `7sAs`, flop `3d8c5h`, turn `7h`, river `9h`; `SHA-256(deck_order) = 67a1aac4881784af936ddaac9ca1fdd99a185c9c0bc96a7724e9acf271ffe4b9`.
The stored `deck_order` is the truth; the seed is provenance. Seeds are drawn in `[0, 2^63)` (`CHECK >= 0`; the algorithm reads `u64_be(seed)` but SQLite stores a signed 64-bit integer, so a seed of `2^63` or more cannot be stored; a caller that derives a seed with a 64-bit hash must mask it with `& (2**63 - 1)`). Allocation rules are in section 3.5.

### 3.3 Action semantics

| Column | Meaning |
|---|---|
| `seq` | 0-based order inside the hand. Seq 0 is the small-blind post, seq 1 the big-blind post (`kind = post_sb/post_bb`, street `preflop`), then every decision in play order. Board deals are not rows; they follow from the deal and the street change. Contiguity is AT-21. |
| `kind` | `post_sb`, `post_bb`, `fold`, `check`, `call`, `bet`, `raise`. Classification rules (AT-21 recomputes them): `check` iff `to_call_before = 0` and the actor puts no chips in; `fold` iff `to_call_before > 0` and no chips go in (heads-up PokerKit makes a fold at a free check illegal, F9); `call` puts exactly `to_call_before` in (heads-up with equal stacks a call can never be for less; a call that spends the stack has `is_all_in = 1`); preflop every aggressive action is `raise` (the big blind is the live bet); postflop the first aggressive action on a street (`aggr_level_before = 0`) is `bet`, later ones `raise`. A shove is `bet` or `raise` with `is_all_in = 1`. |
| `amount_to` | the actor's total commitment on this street after the action ("to", F3). NULL for `fold`/`check`. |
| `raw_amount_to` | the same quantity as received from the player before the engine legalised it (UI slider text, LLM JSON, Slumbot string). Equals `amount_to` when nothing was changed; differs on clamping (below min-raise raised to min-raise, above stack to all-in). |
| `chips_added` | chips moved into the pot by this action (`amount_to` minus the actor's earlier commitment on the street). Sum per side over a hand equals `hands.contrib_*`. |
| `pot_before`, `stack_before`, `to_call_before` | pot including blinds and earlier streets and all earlier bets this street; the actor's remaining stack; chips needed to call. Recomputable from earlier rows (AT-02, AT-21). **Post rows have `to_call_before = 0` and `aggr_level_before = 0` by definition** (a blind is not a decision); PT-01 re-derives these fields from PokerKit for non-post rows only. |
| `aggr_level_before` | number of voluntary bets/raises already made on the street (blind posts excluded). Preflop: 0 = unopened (open or limp), 1 = facing an open raise (the next raise is the 3-bet), 2 = facing a 3-bet. Postflop: 1 = facing the first bet. This is the single hook all stat definitions use. |
| `translation_kind` | Set by the translator, no default; the legal combinations are the table below. `not_applicable`: blind posts, `fold`, `check` and every ordinary `call`. `exact`: the amount equals a menu node (includes `snapped`). `inserted_live`: the real size was inserted into the live tree and re-solved from the real pot (any street where a live solve is used; the translation spec decides which). `nearest_node`: cached-lookup fallback, mapped to the nearest tree node. `fallback`: a listed off-menu action (limp, min-raise, sub-33% bet, above-top) handled per `action_translation.md`. `action_translations.xlate_kind` maps onto it by the total function of `action_translation.md` 4.2 (AT-28). |
| `translated_token`, `node_path` | token for this action and the street-local path up to and including it, produced by the translator for `menu_id` (vocabulary: section 3.1). NULL on post rows only (CHECK) and mandatory elsewhere (AT-16). The producer must call the translator before emitting the hand; until `action_translation.md` ships a translator, `tests/hh` carries a stub that returns the identity token (`kind`, `bet:<to>`, `raise:<to>`, `allin:<to>`) and AT-16/AT-28/PT-12 are marked "requires translator >= v1". |
| `mapped_amount_to`, `map_err_pot_frac` | the tree amount a `nearest_node` or `fallback` mapping used, and `abs(raw_amount_to - mapped_amount_to) / pot_before`. Both NULL when no amount exists (a limp, a raw bet mapped to the check or call response node); both set otherwise (CHECK), and AT-16 recomputes the fraction. A solver audit of a mapped action refers to the mapped node (`checked_action = translated_token`, section 5.3) and an audit consumer filters on `map_err_pot_frac` through the join. |
| `flags_json` | the edge-case and handling flags of `action_translation.md` 10.3 as a JSON array (`limp`, `min_raise`, `sub_menu`, `above_top`, `clamped`, ...). The only place flags are stored (`action_translations` keeps no copy). `limp`, `min_raise`, `sub_menu`, `above_top` decide `fallback` versus `nearest_node` (AT-28). |
| `menu_id` | the bet-menu version in force for the hand; equals `hands.menu_id` (AT-04). |
| `t_request_ms`, `t_action_ms`, `latency_ms` | wall-clock stamps when the actor was asked and when the action was accepted (display only; AT-15 failures are investigated, never used to reject ingest), and the monotonic-clock think time. For bots `bot_decisions.t_*_ms` break it down. |
| `input_channel` | `ui`, `engine` (in-process bot), `api` (Slumbot / GTO Wizard clients), `scripted`, `timeout` (an automatic action closing an abandoned human hand, section 8.5): **check when checking is free, else fold**. An abandoned hand can contain several `timeout` rows, one per remaining decision of the abandoning human. |

Legal `(kind, translation_kind)` combinations (the CHECKs of `actions` encode them; AT-16 adds the one condition SQLite cannot see, `to_call_before = big_blind - small_blind` for a limp):

| `kind` | `translation_kind` | `translated_token` | `mapped_amount_to` |
|---|---|---|---|
| `post_sb`, `post_bb` | `not_applicable` | NULL | NULL |
| `fold`, `check` | `not_applicable` | `fold`, `check` | NULL |
| `call` (ordinary) | `not_applicable` | `call` | NULL |
| `call` that is a **limp**: preflop, `aggr_level_before = 0`, `actor_seat = 1` (the button completing the blind) | `not_applicable`, `fallback` (a mapped limp, flag `limp`) or `inserted_live` (once `preflop_resolve` exists) | `call` | NULL |
| `bet`, `raise` on the menu (including all-in) | `exact` | `bet:<to>`, `raise:<to>` or `allin:<to>` | NULL |
| `bet`, `raise` off the menu, real size inserted | `inserted_live` | the token of the real size | NULL |
| `bet`, `raise` off the menu, mapped | `nearest_node` or `fallback` | the mapped node's token, or `check`/`call` when the raw bet maps to a response node without an amount | the node's `to`; NULL when the token is `check` or `call` |

A bet or raise is never `not_applicable`, and a `fold`, `check` or ordinary `call` is never mapped.

Stack-depth and chip-conservation facts are checkable from the log alone: `hands.start_stack_*` is the stack at the deal (stacks reset each hand), `contrib_*` the sum of `chips_added`, `payout_*` what each side's stack received back (winnings plus any uncalled-bet refund), and `payout_a + payout_b + rake = contrib_a + contrib_b` with `rake = 0` enforced by `CHECK` on `status = 'complete'`.

**Showdown policy SD1.** At showdown both hands are shown (no muck in v1), so `shown_a = shown_b = 1` for every engine-generated showdown hand and the "that actor's cards were shown" guard of the disclosure view only protects imported external hands. The engine factory (section 3.6) omits the `HOLE_CARDS_SHOWING_OR_MUCKING` automation, whose default mucks a hand with no chance of winning (F8, F9), and calls `State.show_or_muck_hole_cards(True)` for every showdown player. AT-22 enforces it and PT-22 re-checks it against PokerKit; hands that end in a fold show nothing.

### 3.4 Decision randomness (rule `u1-v1`, decided here)

The draw behind `[RNG]` in the prompt and behind Tier C's selection is one function of the deal and the public history. This spec adopts, unchanged, the rule of `solverbot_mvp.md` 2.1 item 2, which `eval_variance.md` 4.1 restates as normative, records it as `rng_algo = 'u1-v1'` (seed row `rng_algo_default`) and stores every ingredient, so any draw is recomputable from its row and the `actions` of its hand.

```
deal_key     local deal:     f"{deal_seed}:{deal_index}"                (decimal integers)
             external deal:  f"{external_service}:{external_ref}"       (Slumbot: external_ref = f"{slumbot_session}:{hand_no}", giving "slumbot:ab12cd34:7" as in solverbot_mvp.md 2.1)
canon_prefix "/".join(real token of every earlier action of the hand, in seq order, blind posts excluded)      ("" at the first decision)
             real token = fold | check | call | bet:<amount_to> | raise:<amount_to> | allin:<amount_to>      (allin when is_all_in = 1)
key          f"u1|{deal_key}|{canon_prefix}"  +  (f"|{agent_salt}" if agent_salt else "")
m            int.from_bytes(sha256(key.encode()).digest()[:8], "big") >> 11        # 53-bit integer: column rng_m
u            m / 2**53                                                             # generated column rng_u, exact in binary64
k            (m * 100) >> 53                                                       # integer arithmetic only: column rng_k, CHECKed against rng_m
```

**Naming and key shape (cross-spec resolution v1.3).** The string is called `deal_key` everywhere (`bot_decisions.rng_deal_key` stores it). `deals.deal_seed` and `sessions.deal_seed` are the quantity that earlier drafts of `eval_variance.md` and `solverbot_mvp.md` call `session_seed`. Every `u1` draw key is the `deal_key` of the hand's deal, local or external, so there is no surrogate key shape (`srv:...` and `ext:...` are withdrawn): `draw_key = deal_key`. Hands whose `source` is `slumbot` or `gtow` are excluded from duplicate pairing, E2, E4 and G3 by their source, never by the shape of the key.

Golden vectors (recomputed on 2026-10-17; they equal `solverbot_mvp.md` 2.1 and `eval_variance.md` 4.1), `deal_key = "42:0"`, PT-11a:

| `canon_prefix` | `m` | `u` | `k` |
|---|---|---|---:|
| `""` | 6920756036608156 | 0.7683582699655918 | 76 |
| `"raise:250"` | 4977064954536375 | 0.5525652107581241 | 55 |
| `"raise:250/raise:900"` | 400286066927740 | 0.044440680793982335 | 4 |
| `"raise:250/call/check/bet:165"` | 6390395370933614 | 0.7094764077268516 | 70 |

and `deal_key = "slumbot:ab12cd34:7"` with the empty prefix gives `u = 0.69924597859837`. `floor(100 * u)` in binary64 is not used: it can disagree with the exact integer rule on boundary values (`0.29 * 100` evaluates to `28.999999999999996` in IEEE doubles) and `prompt_template_v1.md` 4.11 bans float paths; the two rules agree on all 337 draws of the harness corpus and on the four golden values.

| Column | Meaning |
|---|---|
| `bot_decisions.rng_algo` | `TEXT NOT NULL`, lower-case `[a-z0-9._-]`: `u1-v1` (a future rule gets a new name; old rows stay recomputable). |
| `rng_deal_key` | `TEXT NOT NULL`: the `deal_key` used (so the row is self-describing for local and external deals). |
| `rng_agent_salt` | `TEXT`, NULL = empty salt (every production run). Scripted bots append their name (`solverbot_mvp.md` 11.2); `eval_variance.md` uses a salt in its null-hypothesis tests. |
| `rng_m` | `INTEGER NOT NULL`, `0 <= rng_m < 2^53`. |
| `rng_u` | generated `rng_m / 9007199254740992.0`; Tier C selects with the continuous `u`. |
| `rng_k` | `INTEGER NOT NULL`, `CHECK (rng_k = (rng_m * 100) >> 53)`: the integer shown in `[RNG]` and used by `pick()` (`prompt_template_v1.md` 4.11 and 5: first action whose cumulative integer percent exceeds `k`). |

Properties of the rule (tests PT-11a-c): (1) a function of the deal identity, the public action prefix and an optional salt, never of `hand_uid`, `session_uid`, the run, a wall clock or the actor's private information; (2) **common random numbers**: two decisions with the same `deal_key` and the same prefix draw the same `m`, so the two legs of a duplicate pair share `k` at every position where their public histories are identical, and identical deterministic policies produce identical actions (PT-07b); once the histories diverge the draws are independent, which is harmless for the estimators (`eval_variance.md` 4.1 consequence (c)); (3) recomputable from the stored columns and `actions` alone (PT-11a); (4) independent of the prompt contents.

**Resolution (an amendment to shared decision 5, to be ratified by the plan owner before the Stage 0a freeze).** The shared decision says the action label is the inverse CDF of a draw `u` in [0, 1) over the solver frequencies. Under `u1-v1` that is exact for Tier C, which keeps the continuous `u` with a strict `cum > u` rule over `freq_used`; an LLM row sees only the integer `k` of `[RNG]` and states an integer-percent mix. The amendment text is the canonical block of `faithfulness_checks.md` R15, quoted verbatim (identically in `spot_schema_v1.md` 7.7 and `prompt_template_v1.md` P10): "Mixing is exact over the rounded integer mix. The prompt carries an integer draw k in 0..99, printed as u=0.kk. The stated mix is integer percents over every legal action, summing to 100, from exact-decimal largest-remainder rounding of the solver frequencies. The label, and the Tier B replacement action, is the first action i with k < cum_pct[i]; over k in 0..99 each action is selected exactly mix_pct[i] times, so the label differs from the solver frequency by less than 1 percentage point per action. Fallback if this amendment is refused: mix_res = 1000 (u=0.kkk, k in 0..999), error below 0.1 point." `solver_audit.draw_action` is therefore `pick(mix_pct, rng_k)` over the stored integer mix for Tier B and the continuous `rng_u` over `freq` for Tier C.

Cross-spec status (v1.3). `solverbot_mvp.md` 2.1 and `eval_variance.md` 4.1 define this rule, `prompt_template_v1.md` 4.11 now adopts it, and `eval_variance.md` masks every derived seed to 63 bits (`H64(...) & (2**63 - 1)`) so it satisfies the `CHECK >= 0` of this schema. **`u_map`** of `action_translation.md` 8.4 is a separate stream and is normative as that spec writes it: `u_map = (int.from_bytes(sha256(f"hh-xlate-v1|{deal_key}|{seq}").digest()[:8], "big") >> 11) / 2**53`, with `deal_key` as defined above. It is identical for both legs of a duplicate pair (the same deal and the same `seq` give the same value), it is not the action draw, and it is stored in `action_translations.map_u` (REAL in [0, 1)). The `hh-1.0.0` formula (`master_seed|hand_uid|seq`, independent per leg) and the `(deal_seed, seq)` PCG64 keying recommended by `hh-1.1.0` are withdrawn.

### 3.5 Canonical JSON, hashes and identifier formulas

- **Canonical JSON**: `json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)` encoded as UTF-8; floats use Python's `repr` (the `json` default). `agent_config_json` and the archive packets are stored in canonical form so that a hash can be recomputed from the column. Test vector: the object `{"b":1,"a":[1.5,true,null,"é"]}` canonicalises to `{"a":[1.5,true,null,"é"],"b":1}` with SHA-256 `e8529e2018b77f7483070c6dfe299c4e190ff2fcf6982060110ad89b30626bf6` (re-run 2026-10-17). **Menus use the oracle's own form instead**: `bet_menus.definition_json = CJ(entry)` with `ensure_ascii=True` and no floats (`oracle_api.md` 4.10); for the ASCII-only menu entries the two forms coincide.
- `bet_menus.bet_menu_hash` = `H(entry)[:12]` with `H(x) = blake2b(CJ(x).encode(), digest_size=16).hexdigest()` (the oracle's function; the identity every sibling quotes), `bet_menus.sha256` = SHA-256 of the stored `definition_json` text (a storage checksum only); `players.agent_config_sha256` = SHA-256 of `agent_config_json`; `hands.packet_sha256` = SHA-256 of the canonical packet **without** the `packet_sha256` key.
- `hand_uid = <session_uid>-h<hand_no>` (AT-20). `solverbot_mvp.md` 2.1 item 3 currently generates `hand_id` strings with a random suffix and numbers hands from 0; it must map to this formula and to `hand_no >= 1` (section 8.7).
- `player_uid`: humans `human:<name>`, scripted `script:<archetype>`, external `ext:<service>`, and for bots **`bot:<model_version_id>:<tier>:<agent_config_sha256[:8]>`** (CHECK). Two Tier B players that differ only in `x_floor_bb` are therefore distinct rows. `agent_config_sha256` is `NOT NULL` for bots.
- **Seeds and deal indices.** All seeds lie in `[0, 2^63)`. `runs.master_seed` is recorded at run start. `sessions.deal_seed` is the seed of the session's dealing stream and is chosen by `open_session`: an explicit value when the caller wants a fixed deal set (the paired comparisons of `eval_variance.md` G3 pass their own seed, masked to 63 bits, and the session sets `shared_deals = 1`); otherwise a fresh stream per session, `int.from_bytes(sha256(f"hh-session-seed|{master_seed}|{session_uid}").digest()[:8], "big") & (2**63 - 1)` for arena sessions (so the sessions of one run draw independent deals and the whole run is reproducible from its master seed) and OS entropy for human sessions (never sent to a browser); NULL for external sessions. **`deal_index = (partition << 40) | (redraw_n << 32) | n`**, all below 2^63: `n` is a per-`(deal_seed, partition)` counter kept in `deal_counters`, `partition` is 0 for a single writer and the worker number for parallel self-play, and `redraw_n` is the redraw counter of `solverbot_mvp.md` 4.3 (`index = deal_index + 2^32 * redraw_n`; generated columns `deals.deal_partition`, `deal_redraw`, `deal_n` expose the three fields). `Writer.next_deal(session_uid, partition = 0) -> (seed, index)` allocates `n` and `Writer.deal_at(seed, index)` addresses a fixed deal; a duplicate pair takes one deal and both legs use it. The writer inserts the deal with `INSERT OR IGNORE` and then compares `deck_order` with what it generated: **a seed/index collision with a different deck is an error, not a skip** (PT-20). Two sessions of one run never replay a deal unless flagged `shared_deals` or paired as duplicate legs (AT-31). `deal_counters` is derived state (`hh rebuild` recomputes it from `deals`).
- **`text_hand_no`**, the stable numeric reference for text exports (renamed from `hand_ref` in v1.3; `hand_ref` now only means the `(hand_uid, seq)` link of `spot_schema_v1.md` 4.4): `int(sha256(hand_uid).hexdigest(), 16) % 10**15` (it survives a rebuild from the archive, unlike the surrogate `hand_id`).

### 3.6 Engine factory (normative; shared by `engine/`, `spot_schema_v1.md`, `action_translation.md`, the exporters and PT-01)

```python
AUTO = (Automation.ANTE_POSTING, Automation.BET_COLLECTION, Automation.BLIND_OR_STRADDLE_POSTING,
        Automation.HAND_KILLING, Automation.CHIPS_PUSHING, Automation.CHIPS_PULLING)
state = NoLimitTexasHoldem.create_state(AUTO, True, 0, (50, 100), 100, (S, S), 2, mode=Mode.TOURNAMENT)   # S = game_configs.stack_chips
```

1. `Mode.TOURNAMENT` is passed explicitly: it is the mode in which `can_fold()` is False at a free check (F9). Blinds `(50, 100)`, `min_bet = 100`, two players with equal stacks.
2. Every card is passed explicitly and in order: `deal_hole(cards 1-2)` (index 0, the big blind), `deal_hole(cards 3-4)` (index 1), and before each board deal `burn_card("??")` then `deal_board(...)`. No `CARD_BURNING`, `HOLE_DEALING` or `BOARD_DEALING` automation (F2).
3. **No `HOLE_CARDS_SHOWING_OR_MUCKING` automation.** The create-state row of `action_translation.md` section 2, `solverbot_mvp.md` 4.1 and the adapter of `spot_schema_v1.md` 4.7 list it (the last two also use `CARD_BURNING` or `Mode.CASH_GAME`); with it the losing hand of a river check-down is mucked (`HoleCardsShowingOrMucking.hole_cards == []`, F9), so `shown_x = 0` and SD1 and AT-22 fail. Resolved in v1.3: `action_translation.md` section 2, `solverbot_mvp.md` 4.1 and the adapter of `spot_schema_v1.md` 4.7 now build their states through this factory (`ef1` is the only factory; it uses `BLIND_OR_STRADDLE_POSTING`, explicit `burn_card("??")` and `Mode.TOURNAMENT`). The open-mode Slumbot engine never reaches showdown and is exempt from the show loop, but it must not use `CARD_BURNING` either. Because `state.status` stays True after the river closes until the show loop has run, the action-translation wrapper exposes `settle_showdown()` (the `while` loop above), and its `done()` and `run_out()` call it first (`action_translation.md` 4.6 and 11). The engine shows the hands itself: `while state.can_show_or_muck_hole_cards(): state.show_or_muck_hole_cards(True)`, called whenever PokerKit offers the showdown: after the river in a hand without an all-in, and before any runout board is dealt in an all-in (F8).
4. `RUNOUT_COUNT_SELECTION` may be added (`solverbot_mvp.md` 4.1 does): heads-up it is inert (identical operation lists, F9).
5. `HAND_KILLING` empties the loser's `state.hole_cards` once the hand is over, so a replay asserts hole cards right after dealing and takes `shown_*` from the showdown operations, not from the final state.
6. The factory is versioned (`schema_meta.engine_factory = 'ef1'`); a change to the automation tuple or the call order is a new version and a migration of PT-01.

## 4. DDL

Save as `db/schema_v1.sql`. There is no `sqlite3` command-line tool on the dev machine and shell input redirection differs between cmd and PowerShell, so the file is applied by `python -m hh.db init` (which asserts `sqlite3.sqlite_version_info >= (3, 37)`, runs `executescript`, then the seed rows of section 4.2 and, with `--menus oracle/menus.json`, registers every menu entry). Indexes and triggers are part of the DDL. The per-connection pragmas of section 3.1 are set by `hh.db.connect()`, not by the file.

```sql
-- hand_history_schema v1.2.0  (SQLite >= 3.37 for STRICT; tested on 3.49.1)
-- foreign_keys, busy_timeout and synchronous are PER-CONNECTION settings: every connection opened by hh.db.connect() sets them (section 3.1).
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;                -- persistent
PRAGMA synchronous = NORMAL;
PRAGMA user_version = 1;

-- ---------------------------------------------------------------- meta / ledger
CREATE TABLE schema_meta (
  key   TEXT PRIMARY KEY,
  value TEXT NOT NULL
) STRICT;

CREATE TABLE runs (                       -- run ledger: one row per pipeline invocation
  run_id          INTEGER PRIMARY KEY,
  run_uid         TEXT    NOT NULL UNIQUE,            -- e.g. '20261016T140322Z-selfplay-3fa9'
  kind            TEXT    NOT NULL CHECK (kind IN
    ('spike','selfplay','human_play','eval_duplicate','eval_slumbot','eval_gtow','dagger_cycle',
     'sft_train','grpo_train','solve_batch','dataset_build','export','other')),
  parent_run_id   INTEGER REFERENCES runs(run_id),
  started_at_ms   INTEGER NOT NULL,
  ended_at_ms     INTEGER,
  status          TEXT    NOT NULL DEFAULT 'running' CHECK (status IN ('running','ok','failed','aborted')),
  master_seed     INTEGER CHECK (master_seed IS NULL OR master_seed >= 0),   -- drawn in [0, 2^63)
  seeds_json      TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(seeds_json)),   -- named sub-seeds
  git_commit      TEXT    NOT NULL,
  git_dirty       INTEGER NOT NULL CHECK (git_dirty IN (0,1)),
  solver_commit   TEXT,                                -- postflop-solver commit actually used
  oracle_cli_ver  TEXT,
  pokerkit_ver    TEXT,
  python_ver      TEXT,
  lib_versions_json TEXT  NOT NULL DEFAULT '{}' CHECK (json_valid(lib_versions_json)),
  hardware_json   TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(hardware_json)),
  config_json     TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(config_json)),
  command_line    TEXT,
  host            TEXT,
  notes           TEXT
) STRICT;

CREATE TABLE run_inputs (                 -- what a run consumed (datasets, model versions, files)
  run_id     INTEGER NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
  input_kind TEXT    NOT NULL CHECK (input_kind IN ('dataset','model_version','bet_menu','spec','file')),
  input_ref  TEXT    NOT NULL,
  sha256     TEXT,
  PRIMARY KEY (run_id, input_kind, input_ref)
) STRICT, WITHOUT ROWID;

-- ---------------------------------------------------------------- game definition
CREATE TABLE bet_menus (                  -- versioned bet menu; referenced by every hand/action/dataset row
  menu_id         TEXT PRIMARY KEY,                    -- 'm1'
  definition_json TEXT NOT NULL CHECK (json_valid(definition_json)),   -- CJ(entry): the exact oracle/menus.json entry (oracle_api.md 4.10), ASCII canonical JSON, no description member
  bet_menu_hash   TEXT NOT NULL UNIQUE CHECK (length(bet_menu_hash) = 12 AND bet_menu_hash NOT GLOB '*[^0-9a-f]*'),   -- H(entry)[:12] (oracle_api.md 4.10), the hash every other spec quotes
  sha256          TEXT NOT NULL UNIQUE,                -- SHA-256 of the stored definition_json text: a storage checksum only (section 3.5)
  created_at_ms   INTEGER NOT NULL,
  description     TEXT,                                -- the entry's note from menus.json "notes" (outside the hashed entry)
  CHECK (json_extract(definition_json, '$.id') = menu_id)
) STRICT;

CREATE TABLE game_configs (
  game_config_id INTEGER PRIMARY KEY,
  name           TEXT    NOT NULL UNIQUE,              -- 'hunl_200bb_50_100'
  small_blind    INTEGER NOT NULL CHECK (small_blind > 0),
  big_blind      INTEGER NOT NULL CHECK (big_blind >= small_blind),
  ante           INTEGER NOT NULL DEFAULT 0 CHECK (ante = 0),
  stack_chips    INTEGER NOT NULL CHECK (stack_chips >= 2 * big_blind),
  rake_bps       INTEGER NOT NULL DEFAULT 0 CHECK (rake_bps = 0),   -- v1: no rake
  stacks_reset   INTEGER NOT NULL DEFAULT 1 CHECK (stacks_reset = 1),
  pokerkit_game  TEXT    NOT NULL DEFAULT 'NoLimitTexasHoldem'
) STRICT;

CREATE TABLE game_config_menus (          -- which menus may be played at which depth (preflop sizes are absolute chips, so a menu is tied to the depths it was designed for)
  game_config_id INTEGER NOT NULL REFERENCES game_configs(game_config_id),
  menu_id        TEXT    NOT NULL REFERENCES bet_menus(menu_id),
  PRIMARY KEY (game_config_id, menu_id)
) STRICT, WITHOUT ROWID;

-- ---------------------------------------------------------------- datasets / model registry
CREATE TABLE datasets (
  dataset_id      INTEGER PRIMARY KEY,
  name            TEXT    NOT NULL UNIQUE,
  kind            TEXT    NOT NULL CHECK (kind IN ('sft','dagger','heldout_eval','regression','anchor','other')),
  path            TEXT    NOT NULL,
  sha256          TEXT    NOT NULL,
  n_rows          INTEGER NOT NULL CHECK (n_rows >= 0),
  prompt_version  TEXT,
  menu_ids_json   TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(menu_ids_json)),
  created_run_id  INTEGER REFERENCES runs(run_id),
  created_at_ms   INTEGER NOT NULL,
  composition_json TEXT   NOT NULL DEFAULT '{}' CHECK (json_valid(composition_json))   -- incl. teacher-trace provenance (section 10 rule 5)
) STRICT;

CREATE TABLE model_versions (             -- model registry; models/registry.json is an export of this table
  model_version_id TEXT PRIMARY KEY,                   -- 'solverbot-0.3.1', 'q35-4b-sft-v1', 'q35-4b-dagger-c07'
  kind             TEXT NOT NULL CHECK (kind IN ('solverbot','llm','scripted','external')),
  parent_version_id TEXT REFERENCES model_versions(model_version_id),
  base_model       TEXT,                               -- 'Qwen/Qwen3.5-4B' (llm only)
  adapter_path     TEXT,
  adapter_sha256   TEXT,
  merged_path      TEXT,
  quantization     TEXT,                               -- 'bf16','q4_k_m',...
  prompt_version   TEXT,
  chat_template_sha256 TEXT,
  enable_thinking  INTEGER CHECK (enable_thinking IN (0,1)),
  decode_json      TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(decode_json)),   -- temperature, top_p, max_new_tokens
  serving_stack    TEXT,
  train_run_id     INTEGER REFERENCES runs(run_id),
  solver_commit    TEXT,
  boardsets_union_sha256 TEXT,                         -- sha256 of boardsets_union_<model_version>.bin (spot_schema_v1.md 11.4 rule 6); exported to models/registry.json
  supported_menus_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(supported_menus_json) AND json_type(supported_menus_json) = 'array'),   -- [["m1",200],...]: the (menu_id, depth_bb) pairs its training datasets cover; an unsupported session configuration runs Tier C
  status           TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate','promoted','retired','rejected')),
  created_at_ms    INTEGER NOT NULL,
  notes            TEXT,
  CHECK (kind <> 'llm' OR (base_model IS NOT NULL AND prompt_version IS NOT NULL))
) STRICT;

CREATE TABLE model_train_datasets (       -- full training lineage: SFT + several DAgger cycles + replay set
  model_version_id TEXT    NOT NULL REFERENCES model_versions(model_version_id),
  dataset_id       INTEGER NOT NULL REFERENCES datasets(dataset_id),
  role             TEXT    NOT NULL CHECK (role IN ('sft','dagger','replay','regression','other')),
  weight           REAL    NOT NULL DEFAULT 1.0 CHECK (weight > 0),
  PRIMARY KEY (model_version_id, dataset_id, role)
) STRICT, WITHOUT ROWID;

CREATE TABLE model_status_history (
  model_version_id TEXT NOT NULL REFERENCES model_versions(model_version_id),
  changed_at_ms    INTEGER NOT NULL,
  old_status       TEXT,
  new_status       TEXT NOT NULL,
  reason           TEXT,
  gate_run_id      INTEGER REFERENCES runs(run_id),
  PRIMARY KEY (model_version_id, changed_at_ms)
) STRICT, WITHOUT ROWID;

CREATE TABLE eval_metrics (               -- registry of valid (eval_kind, metric) pairs with units; seeded in 4.2, extended by register_metric
  eval_kind        TEXT NOT NULL,
  metric           TEXT NOT NULL,
  unit             TEXT NOT NULL,                      -- 'bb/100','bb/decision','nats','fraction','bb','count'
  higher_is_better INTEGER CHECK (higher_is_better IN (0,1)),   -- NULL = no direction
  PRIMARY KEY (eval_kind, metric)
) STRICT, WITHOUT ROWID;

CREATE TABLE model_evals (                -- one row per metric; tidy/long format; idempotent per ux_evals_key
  eval_id          INTEGER PRIMARY KEY,
  model_version_id TEXT    NOT NULL REFERENCES model_versions(model_version_id),
  run_id           INTEGER REFERENCES runs(run_id),    -- for eval_set 'on_policy': the arena run that played the scored decisions (section 6)
  eval_kind        TEXT    NOT NULL,       -- 'ev_loss','mixed_node_kl','dup_vs_solverbot','gtow_aivat','slumbot','exploit_probe','human','tier_ab_consistency'
  eval_set         TEXT,                   -- 'blueprint','on_policy','off_tree','preflop','regression5k','anchor',...
  tier             TEXT    CHECK (tier IN ('A','B','C')),
  street           TEXT    CHECK (street IN ('preflop','flop','turn','river','all')),
  metric           TEXT    NOT NULL,       -- must be registered in eval_metrics (foreign key)
  opponent         TEXT    NOT NULL DEFAULT 'n/a',   -- 'solverbot-0.3.1','slumbot','gto_wizard','human:intermediate','scripted:nit', ... ('n/a' for opponent-free metrics such as ev_loss)
  value            REAL    NOT NULL,
  ci_lo            REAL,
  ci_hi            REAL,
  ci_level         REAL    DEFAULT 0.95,
  ci_kind          TEXT    CHECK (ci_kind IN ('confidence','credible','bootstrap')),
  n                INTEGER,                -- hands or decisions
  estimator        TEXT,                   -- 'raw','allin_ev','aivat','paired_bootstrap'
  created_at_ms    INTEGER NOT NULL,
  details_json     TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(details_json)),   -- held-out-set metrics carry n_spots, n_clusters and the dataset sha256 (section 6)
  FOREIGN KEY (eval_kind, metric) REFERENCES eval_metrics(eval_kind, metric),
  CHECK ((ci_lo IS NULL) = (ci_hi IS NULL)),
  CHECK (ci_lo IS NULL OR ci_kind IS NOT NULL)
) STRICT;
CREATE UNIQUE INDEX ux_evals_key ON model_evals
  (model_version_id, eval_kind, COALESCE(eval_set,''), COALESCE(tier,''), COALESCE(street,''), metric, opponent,
   COALESCE(estimator,''), COALESCE(ci_kind,''), COALESCE(run_id,0));

CREATE TABLE heldout_spots (              -- frozen held-out blocklist consulted by mining and dataset builds
  heldout_id       INTEGER PRIMARY KEY,
  kind             TEXT NOT NULL CHECK (kind IN ('flop_class','spot_hash','node_hash','board_hash','board_set_hash')),   -- the entry kinds of spot_schema_v1.md 11.4
  value            TEXT NOT NULL,          -- flop_class: the canonical flop string (ids.flop_class); the four hash kinds: 32 lowercase hex characters
  set_name         TEXT NOT NULL,          -- flop_class entries: 'test' or 'val'; hash entries: the split name of the held-out row ('test_blueprint','test_onpolicy','test_offtree','val','noise_floor') or 'regression5k'
  frozen_at_ms     INTEGER NOT NULL,
  dataset_id       INTEGER REFERENCES datasets(dataset_id),
  board_cluster_id TEXT GENERATED ALWAYS AS (CASE WHEN kind = 'flop_class' THEN value END) VIRTUAL,   -- join forms used by mining and AT-12: a non-NULL cluster with a NULL spot_hash blocks the whole class
  spot_hash        TEXT GENERATED ALWAYS AS (CASE WHEN kind = 'spot_hash' THEN value END) VIRTUAL,
  CHECK (length(value) > 0),
  CHECK (kind = 'flop_class' OR (length(value) = 32 AND value NOT GLOB '*[^0-9a-f]*'))
) STRICT;
CREATE UNIQUE INDEX ux_heldout ON heldout_spots(kind, value, set_name);
CREATE INDEX ix_heldout_value   ON heldout_spots(kind, value);

-- ---------------------------------------------------------------- players / sessions
CREATE TABLE players (
  player_id        INTEGER PRIMARY KEY,
  player_uid       TEXT NOT NULL UNIQUE,   -- 'human:tee','bot:<model_version_id>:<tier>:<agent_config_sha256[:8]>','ext:slumbot','script:nit'
  kind             TEXT NOT NULL CHECK (kind IN ('human','bot','scripted','external')),
  display_name     TEXT NOT NULL,
  model_version_id TEXT REFERENCES model_versions(model_version_id),
  agent_tier       TEXT CHECK (agent_tier IN ('A','B','C')),
  agent_config_json   TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(agent_config_json)),  -- Tier B: x_floor_bb, x_tolerance_mult, purify_min_freq; temperature; flags
  agent_config_sha256 TEXT,                -- SHA-256 of the canonical JSON of agent_config_json (section 3.5)
  archetype        TEXT,                   -- scripted bots: 'calling_station','maniac','nit','over_folder'
  external_service TEXT CHECK (external_service IN ('slumbot','gto_wizard')),
  human_class      TEXT CHECK (human_class IN ('recreational','intermediate','strong')),
  export_consent   INTEGER NOT NULL DEFAULT 0 CHECK (export_consent IN (0,1)),   -- humans: 1 = hands may enter datasets/exports
  created_at_ms    INTEGER NOT NULL,
  CHECK (kind <> 'bot'      OR (model_version_id IS NOT NULL AND agent_tier IS NOT NULL AND agent_config_sha256 IS NOT NULL)),
  CHECK (kind <> 'bot'      OR player_uid = 'bot:' || model_version_id || ':' || agent_tier || ':' || substr(agent_config_sha256, 1, 8)),
  CHECK (agent_tier IS NOT 'B' OR (json_extract(agent_config_json, '$.x_floor_bb') IS NOT NULL
                                   AND json_extract(agent_config_json, '$.x_tolerance_mult') IS NOT NULL
                                   AND json_extract(agent_config_json, '$.purify_min_freq') IS NOT NULL)),
  CHECK (kind <> 'human'    OR (model_version_id IS NULL AND agent_tier IS NULL AND external_service IS NULL)),
  CHECK (kind <> 'scripted' OR archetype IS NOT NULL),
  CHECK (kind <> 'external' OR external_service IS NOT NULL),
  CHECK (kind = 'human' OR human_class IS NULL)
) STRICT;

CREATE TABLE player_classifications (     -- objective pre-test results behind players.human_class
  player_id   INTEGER NOT NULL REFERENCES players(player_id),
  class       TEXT    NOT NULL CHECK (class IN ('recreational','intermediate','strong')),
  method      TEXT    NOT NULL,                        -- '500h_vs_frozen_solverbot' (TBD-spike: hand count)
  n_hands     INTEGER NOT NULL,
  metric_json TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(metric_json)),
  classified_at_ms INTEGER NOT NULL,
  PRIMARY KEY (player_id, classified_at_ms)
) STRICT, WITHOUT ROWID;

CREATE TABLE sessions (
  session_id     INTEGER PRIMARY KEY,
  session_uid    TEXT    NOT NULL UNIQUE,
  kind           TEXT    NOT NULL CHECK (kind IN
    ('human_play','selfplay','eval_duplicate','eval_slumbot','eval_gtow','dagger_play','baseline','pretest')),
  run_id         INTEGER NOT NULL REFERENCES runs(run_id),
  game_config_id INTEGER NOT NULL REFERENCES game_configs(game_config_id),
  deal_seed      INTEGER CHECK (deal_seed IS NULL OR deal_seed >= 0),   -- seed of this session's dealing stream, in [0, 2^63); NULL for external sessions; explicit for fixed deal sets (section 3.5)
  shared_deals   INTEGER NOT NULL DEFAULT 0 CHECK (shared_deals IN (0,1)),   -- 1 = this session deliberately replays deals of another session (continuation leg, fixed G3 deal set); AT-31
  continue_from_session_id INTEGER REFERENCES sessions(session_id),   -- blocked duplicate leg 2 (solverbot_mvp.md 2.1 item 4): copies deal_seed, game config and menu
  first_button_side TEXT NOT NULL DEFAULT 'A' CHECK (first_button_side IN ('A','B')),   -- non-duplicate sessions: button_side of hand_no 1; it alternates by hand_no parity (section 5.4)
  leg_order      TEXT    CHECK (leg_order IN ('interleaved','blocked')),   -- duplicate sessions only
  disclosure_mode TEXT   NOT NULL DEFAULT 'after_hand'
                  CHECK (disclosure_mode IN ('live_summary','after_hand','coach','duplicate_hold','none')),
  data_use_default TEXT  NOT NULL DEFAULT 'no_export' CHECK (data_use_default IN ('train_ok','eval_only','no_export')),   -- fail closed
  ui_version     TEXT,
  config_json    TEXT    NOT NULL DEFAULT '{}' CHECK (json_valid(config_json)),   -- flop_policy, xlate_policy, flop_offtree_mode, heldout set, preset (producer-owned, opaque here)
  started_at_ms  INTEGER NOT NULL,
  ended_at_ms    INTEGER,
  end_reason     TEXT    CHECK (end_reason IN ('normal','abandoned','failed')),   -- 'abandoned': the human timed out (section 8.5); 'failed': recovery closed a crashed run (section 8.4)
  notes          TEXT,
  CHECK (continue_from_session_id IS NULL OR shared_deals = 1),
  CHECK (end_reason IS NULL OR ended_at_ms IS NOT NULL)
) STRICT;

CREATE TABLE session_players (
  session_id INTEGER NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
  player_id  INTEGER NOT NULL REFERENCES players(player_id),
  role       TEXT    NOT NULL DEFAULT 'participant',
  PRIMARY KEY (session_id, player_id)
) STRICT, WITHOUT ROWID;

-- ---------------------------------------------------------------- deals (immutable)
-- deck_order = 52 cards x 2 chars, dealing order. Rule DR1 (seat based): cards 1-2 -> the big blind (PokerKit index 0),
-- cards 3-4 -> the button/small blind (PokerKit index 1), 5-7 flop, 8 turn, 9 river; no burn cards are recorded.
-- A deal does not know sides A/B: the side that holds each hand follows from hands.button_side (view v_hand_holes).
-- External deals (Slumbot, GTO Wizard) keep only the cards the service revealed; every other card is '??'.
CREATE TABLE deals (
  deal_id        INTEGER PRIMARY KEY,
  deal_algo      TEXT    NOT NULL,                     -- 'sha256-fy-v1' | 'external'
  deal_seed      INTEGER CHECK (deal_seed IS NULL OR deal_seed >= 0),       -- NULL iff external; drawn in [0, 2^63)
  deal_index     INTEGER NOT NULL CHECK (deal_index >= 0),                  -- local: (partition << 40) | (redraw_n << 32) | n (section 3.5); external: always 0
  external_service TEXT  CHECK (external_service IN ('slumbot','gto_wizard')),   -- NOT NULL iff external
  external_ref   TEXT,                                 -- the service's own hand id, unique per service; NOT NULL iff external
  deck_order     TEXT    NOT NULL CHECK (length(deck_order) = 104 AND deck_order NOT GLOB '*[^2-9TJQKAcdhs?]*'),
  deck_sha256    TEXT    NOT NULL,                     -- local: SHA-256(deck_order); external: SHA-256(external_service || '|' || external_ref), stable when more cards are revealed
  hole_bb        TEXT GENERATED ALWAYS AS (substr(deck_order,  1, 4)) VIRTUAL,   -- PokerKit index 0
  hole_btn       TEXT GENERATED ALWAYS AS (substr(deck_order,  5, 4)) VIRTUAL,   -- PokerKit index 1 (button and small blind)
  flop           TEXT GENERATED ALWAYS AS (substr(deck_order,  9, 6)) VIRTUAL,
  turn           TEXT GENERATED ALWAYS AS (substr(deck_order, 15, 2)) VIRTUAL,
  river          TEXT GENERATED ALWAYS AS (substr(deck_order, 17, 2)) VIRTUAL,
  deal_partition INTEGER GENERATED ALWAYS AS ((deal_index >> 40) & 65535) VIRTUAL,
  deal_redraw    INTEGER GENERATED ALWAYS AS ((deal_index >> 32) & 255) VIRTUAL,
  deal_n         INTEGER GENERATED ALWAYS AS (deal_index & 4294967295) VIRTUAL,
  created_run_id INTEGER REFERENCES runs(run_id),
  created_at_ms  INTEGER NOT NULL,
  UNIQUE (deal_algo, deal_seed, deal_index),
  UNIQUE (deal_algo, external_service, external_ref),
  UNIQUE (deal_algo, deck_sha256),
  CHECK ((deal_algo = 'external') = (deal_seed IS NULL)),
  CHECK ((deal_algo = 'external') = (external_ref IS NOT NULL)),
  CHECK ((deal_algo = 'external') = (external_service IS NOT NULL)),
  CHECK (deal_algo <> 'external' OR deal_index = 0),
  CHECK (deal_algo = 'external' OR instr(deck_order, '?') = 0),                         -- local decks are complete
  CHECK (deal_algo <> 'external' OR substr(deck_order, 19) NOT GLOB '*[^?]*')           -- external: only cards 1-9 can be known
) STRICT;

-- ---------------------------------------------------------------- hands
CREATE TABLE hands (
  hand_id        INTEGER PRIMARY KEY,
  hand_uid       TEXT    NOT NULL UNIQUE,              -- '<session_uid>-h<hand_no>' (section 3.5); idempotent ingest key
  session_id     INTEGER NOT NULL REFERENCES sessions(session_id),
  hand_no        INTEGER NOT NULL CHECK (hand_no >= 1),
  deal_id        INTEGER NOT NULL REFERENCES deals(deal_id),
  game_config_id INTEGER NOT NULL REFERENCES game_configs(game_config_id),
  menu_id        TEXT    NOT NULL REFERENCES bet_menus(menu_id),
  xlate_policy   TEXT    NOT NULL CHECK (xlate_policy IN ('insert','map_only','insert_if_budget')),   -- action_translation.md 6.1; recorded for EVERY hand, external ones included (Slumbot = map_only, GTO Wizard = insert)
  flop_xlate_mode TEXT   CHECK (flop_xlate_mode IN ('insert','map_only')),   -- action_translation.md 6.1: flop_xlate_mode[flop_engine]; NULL only when no flop engine is involved
  flop_engine    TEXT    CHECK (flop_engine IN ('postflop_solver','gtopen')),   -- action_translation.md 6.1a
  prompt_version TEXT,
  player_a_id    INTEGER NOT NULL REFERENCES players(player_id),   -- side A; its hole cards are v_hand_holes.hole_a
  player_b_id    INTEGER NOT NULL REFERENCES players(player_id),   -- side B; its hole cards are v_hand_holes.hole_b
  button_side    TEXT    NOT NULL CHECK (button_side IN ('A','B')),-- button = small blind (heads-up) = PokerKit index 1 = holder of deals.hole_btn
  started_at_ms  INTEGER NOT NULL,
  ended_at_ms    INTEGER,
  status         TEXT    NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress','complete','aborted')),
  abort_reason   TEXT    CHECK (abort_reason IN ('crash','timeout','external_error','bot_failure','manual')),
  producer_id    TEXT,                                 -- process that owns the in-progress hand (lease)
  heartbeat_ms   INTEGER,                              -- last append by that producer; NULL once complete or aborted
  terminal       TEXT    CHECK (terminal IN ('fold','showdown')),
  all_in_runout  INTEGER NOT NULL DEFAULT 0 CHECK (all_in_runout IN (0,1)),   -- a board card was dealt after both sides were all-in
  board_dealt    INTEGER NOT NULL DEFAULT 0 CHECK (board_dealt IN (0,3,4,5)),   -- kept current by deal_street (section 8.1); trigger: grows only, board = prefix of the deal's board
  board          TEXT    NOT NULL DEFAULT '' CHECK (length(board) = 2 * board_dealt),
  start_stack_a  INTEGER NOT NULL CHECK (start_stack_a > 0),
  start_stack_b  INTEGER NOT NULL CHECK (start_stack_b > 0),
  contrib_a      INTEGER CHECK (contrib_a >= 0),       -- total chips A put in the pot (incl. any uncalled part)
  contrib_b      INTEGER CHECK (contrib_b >= 0),
  payout_a       INTEGER CHECK (payout_a >= 0),        -- total chips A collected (winnings plus uncalled refund)
  payout_b       INTEGER CHECK (payout_b >= 0),
  rake           INTEGER NOT NULL DEFAULT 0 CHECK (rake = 0),
  net_a          INTEGER GENERATED ALWAYS AS (payout_a - contrib_a) VIRTUAL,
  net_b          INTEGER GENERATED ALWAYS AS (payout_b - contrib_b) VIRTUAL,
  shown_a        INTEGER NOT NULL DEFAULT 0 CHECK (shown_a IN (0,1)),   -- hole cards revealed at showdown
  shown_b        INTEGER NOT NULL DEFAULT 0 CHECK (shown_b IN (0,1)),
  allin_ev_net_a REAL,                                 -- equity-adjusted net for A (chips), section 7.1; NULL unless all_in_runout = 1; NOT NULL at completion for local deals (trigger)
  allin_ev_method TEXT    CHECK (allin_ev_method IN ('enum_exact_v1')),
  data_use       TEXT    NOT NULL CHECK (data_use IN ('train_ok','eval_only','no_export')),   -- no default: the writer states it; trg_hands_data_use_ins tightens it
  packet_sha256  TEXT,
  UNIQUE (session_id, hand_no),
  CHECK (player_a_id <> player_b_id),
  CHECK (start_stack_a = start_stack_b),               -- v1: equal stacks, reset each hand (AT-20 ties them to game_configs)
  CHECK (status <> 'complete' OR
         (terminal IS NOT NULL AND ended_at_ms IS NOT NULL AND contrib_a IS NOT NULL AND contrib_b IS NOT NULL
          AND payout_a IS NOT NULL AND payout_b IS NOT NULL
          AND payout_a + payout_b + rake = contrib_a + contrib_b)),     -- chip conservation
  CHECK (status <> 'complete' OR (contrib_a <= start_stack_a AND contrib_b <= start_stack_b)),
  CHECK (status = 'aborted' OR abort_reason IS NULL),
  CHECK (status <> 'aborted' OR (abort_reason IS NOT NULL AND ended_at_ms IS NOT NULL)),
  CHECK (allin_ev_net_a IS NULL OR (all_in_runout = 1 AND allin_ev_method IS NOT NULL))
) STRICT;

CREATE TABLE actions (                    -- every betting action, human and bot, incl. blind posts
  action_id       INTEGER PRIMARY KEY,
  hand_id         INTEGER NOT NULL REFERENCES hands(hand_id) ON DELETE CASCADE,
  seq             INTEGER NOT NULL CHECK (seq >= 0),
  street          TEXT    NOT NULL CHECK (street IN ('preflop','flop','turn','river')),
  actor_side      TEXT    NOT NULL CHECK (actor_side IN ('A','B')),
  actor_seat      INTEGER NOT NULL CHECK (actor_seat IN (0,1)),   -- PokerKit index: 1 = button/SB, 0 = BB
  actor_player_id INTEGER NOT NULL REFERENCES players(player_id),
  kind            TEXT    NOT NULL CHECK (kind IN ('post_sb','post_bb','fold','check','call','bet','raise')),
  is_all_in       INTEGER NOT NULL DEFAULT 0 CHECK (is_all_in IN (0,1)),
  raw_amount_to   INTEGER,                              -- size as actually played/received (street total, 'to')
  amount_to       INTEGER,                              -- legalised street total after the action
  chips_added     INTEGER NOT NULL CHECK (chips_added >= 0),
  pot_before      INTEGER NOT NULL CHECK (pot_before >= 0),   -- includes blinds and earlier streets
  stack_before    INTEGER NOT NULL CHECK (stack_before >= 0),
  to_call_before  INTEGER NOT NULL CHECK (to_call_before >= 0),     -- 0 on post rows by definition
  aggr_level_before INTEGER NOT NULL CHECK (aggr_level_before >= 0),-- voluntary bets/raises already on this street; 0 on post rows
  menu_id         TEXT    NOT NULL REFERENCES bet_menus(menu_id),
  translation_kind TEXT   NOT NULL CHECK (translation_kind IN
                    ('exact','inserted_live','nearest_node','fallback','not_applicable')),   -- no default: the translator states it
  translated_token TEXT,                                -- action_translation.md 4.2: 'fold','check','call','bet:375','raise:250','allin:19375'
  node_path       TEXT,                                 -- street-local space-separated token list up to and including this action
  mapped_amount_to INTEGER,                             -- tree amount a nearest_node/fallback mapping used; NULL if none (limp, mapped to check/call)
  map_err_pot_frac REAL,                                -- |raw_amount_to - mapped_amount_to| / pot_before; NULL iff mapped_amount_to is NULL
  flags_json      TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(flags_json) AND json_type(flags_json) = 'array'),   -- flag vocabulary of action_translation.md 10.3 (limp, min_raise, sub_menu, clamped, ...)
  input_channel   TEXT    NOT NULL DEFAULT 'engine' CHECK (input_channel IN ('ui','engine','api','scripted','timeout')),
  t_request_ms    INTEGER,                              -- wall-clock epoch stamp: actor asked to act (display only)
  t_action_ms     INTEGER,                              -- wall-clock epoch stamp: action received (display only)
  latency_ms      INTEGER CHECK (latency_ms IS NULL OR latency_ms >= 0),   -- measured by the producer with a monotonic clock
  UNIQUE (hand_id, seq),
  CHECK (kind NOT IN ('fold','check') OR (chips_added = 0 AND amount_to IS NULL)),
  CHECK (kind IN ('fold','check') OR (chips_added > 0 AND amount_to IS NOT NULL)),
  CHECK (chips_added <= stack_before),
  CHECK (kind NOT IN ('post_sb','post_bb') OR (to_call_before = 0 AND aggr_level_before = 0
                                              AND translated_token IS NULL AND node_path IS NULL)),
  CHECK (kind NOT IN ('post_sb','post_bb','fold','check') OR translation_kind = 'not_applicable'),   -- never translated
  CHECK (kind NOT IN ('bet','raise') OR translation_kind <> 'not_applicable'),                        -- a bet or raise always has a translation
  CHECK (kind <> 'call' OR translation_kind = 'not_applicable'                                        -- a call is native, except the off-menu limp:
         OR (translation_kind IN ('fallback','inserted_live') AND street = 'preflop'                  --   the button completing the blind at level 0
             AND aggr_level_before = 0 AND actor_seat = 1)),                                          --   (to_call = bb - sb is AT-16)
  CHECK ((mapped_amount_to IS NULL) = (map_err_pot_frac IS NULL)),
  CHECK (mapped_amount_to IS NULL OR translation_kind IN ('nearest_node','fallback')),
  CHECK (input_channel <> 'timeout' OR kind IN ('fold','check'))   -- the abandonment action is check when checking is free, else fold (section 8.5)
) STRICT;

-- ---------------------------------------------------------------- bot decisions / reasoning / audit
CREATE TABLE bot_decisions (              -- 1:1 with actions made by a bot (not scripted/external agents)
  action_id        INTEGER PRIMARY KEY REFERENCES actions(action_id) ON DELETE CASCADE,
  model_version_id TEXT    NOT NULL REFERENCES model_versions(model_version_id),
  tier             TEXT    NOT NULL CHECK (tier IN ('A','B','C')),
  mode             TEXT    NOT NULL CHECK (mode IN ('table','blind','solverbot')),   -- prompt mode of the agent: table = Tier B, blind = Tier A, solverbot = Tier C (no prompt); the tier-bound label (eval_variance.md's prompt_mode is derived instead: 'table' iff solver_visible = 1, else 'blind', so Tier B with the solver hidden is mode 'table' here and prompt_mode 'blind' there)
  solver_visible   INTEGER CHECK (solver_visible IN (0,1)),   -- was [SOLVER] in the rendered prompt (prompt_template_v1.md 7.5: Tier B may run with it hidden); NULL for solverbot
  prompt_version   TEXT,
  spec_stamp       TEXT,                                -- the [SPEC] line as sent
  menu_id          TEXT    NOT NULL REFERENCES bet_menus(menu_id),
  oracle_commit    TEXT,                                -- solver commit ('cfr:<git hash>' for preflop); NOT NULL for tiers B and C
  spot_hash        TEXT    NOT NULL,                    -- decision identity, spot_schema_v1.md 5.4 (owner); 32 lowercase hex
  board_cluster_id TEXT,                                -- suit-isomorphic flop class (eval_variance.md 2.3); NULL for preflop decisions (AT-32)
  canon_perm       TEXT,                                -- the 4-letter suit permutation of the row frame (faithfulness_checks.md R10 canon.perm); NOT NULL unless mode = 'solverbot'
  prompt_sha256    TEXT,
  rng_algo         TEXT    NOT NULL CHECK (rng_algo GLOB '[a-z0-9]*' AND rng_algo NOT GLOB '*[^a-z0-9._-]*'),  -- 'u1-v1' (section 3.4)
  rng_deal_key     TEXT    NOT NULL CHECK (length(rng_deal_key) > 0),   -- deal_key of the draw: '<deal_seed>:<deal_index>' (local) or '<external_service>:<external_ref>'
  rng_agent_salt   TEXT,                                -- NULL = empty salt (production); scripted bots append their name (solverbot_mvp.md 11.2)
  rng_m            INTEGER NOT NULL CHECK (rng_m >= 0 AND rng_m < 9007199254740992),   -- the 53-bit integer of the draw
  rng_u            REAL    GENERATED ALWAYS AS (rng_m / 9007199254740992.0) VIRTUAL,  -- u in [0,1), exact in binary64
  rng_k            INTEGER NOT NULL CHECK (rng_k = (rng_m * 100) >> 53),               -- the integer shown in [RNG] / used by pick(); integer arithmetic only
  llm_token        TEXT,                                -- action token the LLM chose (before any check)
  final_token      TEXT    NOT NULL,                    -- action token actually played
  parse_status     TEXT    NOT NULL DEFAULT 'ok' CHECK (parse_status IN ('ok','unparseable','illegal','timeout','not_applicable')),
  parse_code       TEXT    CHECK (parse_code IS NULL OR (length(parse_code) BETWEEN 3 AND 24 AND parse_code NOT GLOB '*[^A-Z_]*')),   -- first failing code of prompt_template_v1.md 8.3 (closed enum owned there)
  repaired         INTEGER NOT NULL DEFAULT 0 CHECK (repaired IN (0,1)),   -- Tier A only: ACTION_MISMATCH repaired to pick(stated mix, k) (prompt_template_v1.md 8.1)
  timed_out        INTEGER NOT NULL DEFAULT 0 CHECK (timed_out IN (0,1)),  -- no completion within decision_timeout_s
  temperature      REAL,
  n_think_tokens   INTEGER,
  n_output_tokens  INTEGER,
  t_features_ms    INTEGER CHECK (t_features_ms IS NULL OR t_features_ms >= 0),   -- durations, monotonic clock in the calling process
  t_solve_ms       INTEGER CHECK (t_solve_ms IS NULL OR t_solve_ms >= 0),
  t_llm_ms         INTEGER CHECK (t_llm_ms IS NULL OR t_llm_ms >= 0),
  t_total_ms       INTEGER CHECK (t_total_ms IS NULL OR t_total_ms >= 0),
  opp_stats_asof_hand_no INTEGER,                       -- [OPPONENT] block used hands of this session with hand_no < this (and >= from)
  opp_stats_n_hands INTEGER,                            -- number of hands behind the block (the n the prompt prints)
  fallback_rung    TEXT    NOT NULL DEFAULT 'none' CHECK (fallback_rung IN ('none','retry','solver_pick','heuristic','check_or_fold')),   -- eval_variance.md 2.4: the rung executed after a failed decision ('heuristic' replaces check_or_fold for Tiers B and C)
  failed_decision  INTEGER NOT NULL DEFAULT 0 CHECK (failed_decision IN (0,1)),   -- eval_variance.md 2.1: unparseable, illegal or out-of-support output, timeout, or oracle unavailable
  q_source         TEXT    CHECK (q_source IN ('live','cache','shadow','none')),  -- eval_variance.md 2.1 (q_gate_ok = solver_audit.gate_ok of the live_check; draw_key = rng_deal_key)
  handle_reuse     INTEGER CHECK (handle_reuse IN (0,1)), -- the solve behind q was a held handle of an earlier street (its tolerance and root pot are those of the originating solve)
  pi_marginal_source TEXT  CHECK (pi_marginal_source IN ('exact','single_m','requery','failed')),   -- eval_variance.md 2.1
  requery_k_json   TEXT    CHECK (requery_k_json IS NULL OR (json_valid(requery_k_json) AND json_type(requery_k_json) = 'array')),      -- the integer draws of the n_requery side calls (non-NULL iff pi_marginal_source = 'requery')
  requery_mix_json TEXT    CHECK (requery_mix_json IS NULL OR (json_valid(requery_mix_json) AND json_type(requery_mix_json) = 'array')),
  requery_exec_json TEXT   CHECK (requery_exec_json IS NULL OR (json_valid(requery_exec_json) AND json_type(requery_exec_json) = 'array')),
  heuristic_spot   INTEGER NOT NULL DEFAULT 0 CHECK (heuristic_spot IN (0,1)),    -- 1 = a decision without a solve (rung-3 heuristic, limp provider): spot_hash has the tracker form of spot_schema_v1.md 5.4 and never keys a label
  CHECK (failed_decision = 1 OR fallback_rung = 'none'),
  CHECK ((COALESCE(pi_marginal_source, '') = 'requery') = (requery_k_json IS NOT NULL AND requery_mix_json IS NOT NULL AND requery_exec_json IS NOT NULL)),
  CHECK ((mode = 'blind') = (tier = 'A')),              -- Tier A never sees [SOLVER]
  CHECK ((mode = 'solverbot') = (tier = 'C')),
  CHECK (mode <> 'table' OR tier = 'B'),
  CHECK ((mode = 'solverbot') = (solver_visible IS NULL)),
  CHECK (mode <> 'blind' OR solver_visible = 0),
  CHECK ((mode = 'solverbot') = (parse_status = 'not_applicable')),
  CHECK ((timed_out = 1) = (parse_status = 'timeout')),
  CHECK (parse_status NOT IN ('unparseable','illegal') OR parse_code IS NOT NULL),
  CHECK (repaired = 0 OR tier = 'A'),
  CHECK (canon_perm IS NULL OR (canon_perm GLOB '[cdhs][cdhs][cdhs][cdhs]' AND instr(canon_perm,'c') > 0
         AND instr(canon_perm,'d') > 0 AND instr(canon_perm,'h') > 0 AND instr(canon_perm,'s') > 0)),
  CHECK (mode = 'solverbot' OR canon_perm IS NOT NULL),
  CHECK (mode = 'solverbot' OR prompt_version IS NOT NULL),
  CHECK (tier = 'A' OR oracle_commit IS NOT NULL),
  CHECK (spot_hash NOT GLOB '*[^0-9a-f]*' AND length(spot_hash) = 32)
) STRICT;

CREATE TABLE decision_payloads (          -- bulky, prunable by retention policy
  action_id        INTEGER PRIMARY KEY REFERENCES bot_decisions(action_id) ON DELETE CASCADE,
  prompt_zstd      BLOB,                                -- zstd(prompt text)
  raw_output_zstd  BLOB,                                -- zstd(raw model output)
  features_json    TEXT CHECK (features_json IS NULL OR json_valid(features_json)),
  opp_stats_json   TEXT CHECK (opp_stats_json IS NULL OR json_valid(opp_stats_json)),
  solver_result_zstd BLOB,                              -- zstd(SolverResult json), per-combo data lives in the oracle cache
  prompt_hash      TEXT,                                -- sha256 of the prompt text, computed on write (faithfulness_checks.md 12.1)
  truth_blob_zstd  BLOB,                                -- zstd of the canonical JSON truth blob (faithfulness_checks.md 5.3; canon.perm travels inside it)
  truth_blob_hash  TEXT CHECK (truth_blob_hash IS NULL OR (length(truth_blob_hash) = 64 AND truth_blob_hash NOT GLOB '*[^0-9a-f]*')),   -- sha256 of the canonical blob bytes before compression
  pruned_at_ms     INTEGER
) STRICT;

CREATE TABLE reasoning (
  action_id        INTEGER PRIMARY KEY REFERENCES bot_decisions(action_id) ON DELETE CASCADE,
  reasoning_kind   TEXT    NOT NULL CHECK (reasoning_kind IN ('llm_think','template','none')),
  think_full       TEXT,                                -- INNER text of the think block as finally associated with the action, no <think> tags (section 5.2)
  think_original   TEXT,                                -- inner text of the LLM think discarded after an override/fallback (kept for training audit)
  public_summary   TEXT,                                -- public information only; the only text shown live
  summary_source   TEXT    CHECK (summary_source IN ('model','template')),   -- who wrote public_summary ('template' after a SUMMARY_LEAK fallback, prompt_template_v1.md 8.1)
  summary_leak_ok  INTEGER CHECK (summary_leak_ok IN (0,1)),     -- faithfulness_checks.md 7 leak_filter(...).passed
  leak_filter_version TEXT,
  stated_mix_json  TEXT    CHECK (stated_mix_json IS NULL OR
                                  CASE WHEN json_valid(stated_mix_json) THEN json_type(stated_mix_json) = 'array' ELSE 0 END),
                                                        -- [[token, percent_int], ...] in [LEGAL] order, sums to 100 (AT-25)
  stated_action_consistent INTEGER CHECK (stated_action_consistent IN (0,1)),  -- final action == LEGAL[pick(stated mix, rng_k)]
  claims_json      TEXT    CHECK (claims_json IS NULL OR json_valid(claims_json)),
  n_claims         INTEGER NOT NULL DEFAULT 0,
  n_verified       INTEGER NOT NULL DEFAULT 0,
  n_contradicted   INTEGER NOT NULL DEFAULT 0,
  verifier_version TEXT,
  judge_score      REAL,
  override_applied INTEGER NOT NULL DEFAULT 0 CHECK (override_applied IN (0,1)),   -- the Tier B solver check replaced the LLM action
  override_reason  TEXT    CHECK (override_reason IN ('ILLEGAL','OUT_OF_SUPPORT','EV_LOSS')),   -- precedence in this order (faithfulness_checks.md 11); reasons that also held are in override_json.also
  fallback_applied INTEGER NOT NULL DEFAULT 0 CHECK (fallback_applied IN (0,1)),   -- unparseable/illegal output replaced (any LLM tier)
  fallback_reason  TEXT    CHECK (fallback_reason IN ('illegal','unparseable','timeout','oracle_unavailable')),   -- 'illegal' is a Tier A reason only (a Tier B illegal output is an ILLEGAL override); Tier B: timeout, oracle_unavailable; Tier C: oracle_unavailable (triggers below)
  fallback_policy  TEXT    CHECK (fallback_policy IN ('draw_solver_mix','heuristic','check_or_fold')),   -- draw_solver_mix: pick(solver mix_pct, k) when Tier B has a solver mix; heuristic: rung 3 of solverbot_mvp.md 6.6 on OracleUnavailable (Tiers B and C); check_or_fold: Tier A (prompt_template_v1.md 8.1); AT-33
  llm_action_json  TEXT    CHECK (llm_action_json IS NULL OR json_valid(llm_action_json)),
  think_after_override TEXT CHECK (think_after_override IN ('regenerated','marker')),
  release_policy   TEXT    NOT NULL DEFAULT 'after_showdown'
                   CHECK (release_policy IN ('after_showdown','coach_only','never')),   -- policy for think_full only
  released_at_ms   INTEGER,                             -- when the UI actually revealed think_full (audit)
  text_pruned_at_ms INTEGER,                            -- retention: think_full/think_original nulled at this time
  status           TEXT    NOT NULL DEFAULT 'ok' CHECK (status IN ('ok','overridden','regenerated','display_blocked','rejected')),   -- faithfulness_checks.md 12.1 TraceRecord.status
  template_id      TEXT,                                -- programmatic template id ('tpl_v1:PO-07', 'tierc_v1', 'tierc_v1_pick'); NULL for an LLM trace
  display_mode     TEXT    CHECK (display_mode IN ('table','blind')),
  prompt_hash_display TEXT,                             -- sha256 of the prompt of the displayed (regenerated) trace; NULL when no regeneration
  claims_schema_version TEXT,                           -- 'claims_v2'
  live_flags_json  TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(live_flags_json) AND json_type(live_flags_json) = 'array'),   -- mix_inconsistent, live_mix_unparsed, format_noncanonical
  r_faithful       REAL,                                -- the verifier's score (faithfulness_checks.md 8.1), NOT n_verified / n_claims
  hard             INTEGER,                             -- count of hard failures
  n_est            INTEGER NOT NULL DEFAULT 0,          -- EST plus EST_UNSCORED claims
  n_unverifiable   INTEGER NOT NULL DEFAULT 0,
  n_uncovered      INTEGER NOT NULL DEFAULT 0,          -- uncovered tokens of the prose (not claim rows)
  flags_json       TEXT    NOT NULL DEFAULT '[]' CHECK (json_valid(flags_json) AND json_type(flags_json) = 'array'),   -- trace flags (P_LAYOUT, ...)
  override_json    TEXT    CHECK (override_json IS NULL OR json_valid(override_json)),   -- the rest of the OverrideRecord: also, ev_loss_bb, threshold_bb, solver_tolerance_bb, regen_template
  oracle_unavailable INTEGER GENERATED ALWAYS AS (COALESCE(fallback_reason = 'oracle_unavailable', 0)) VIRTUAL,   -- derived flag: excluded from Tier B claims and gates (reported with every eval)
  CHECK (override_applied = 0 OR (override_reason IS NOT NULL AND think_after_override IS NOT NULL AND (llm_action_json IS NOT NULL OR override_reason = 'ILLEGAL'))),
  CHECK (override_applied = 1 OR override_reason IS NULL),
  CHECK (fallback_applied = 0 OR (fallback_reason IS NOT NULL AND think_after_override IS NOT NULL)),
  CHECK (fallback_applied = 1 OR fallback_reason IS NULL),
  CHECK ((fallback_applied = 1) = (fallback_policy IS NOT NULL)),
  CHECK (reasoning_kind = 'none' OR think_full IS NOT NULL OR text_pruned_at_ms IS NOT NULL),
  CHECK (override_applied + fallback_applied <= 1),
  CHECK (think_after_override IS NULL OR override_applied = 1 OR fallback_applied = 1),
  CHECK (public_summary IS NULL OR summary_leak_ok IS NOT NULL),
  CHECK (n_verified + n_contradicted + n_unverifiable + n_est <= n_claims)
) STRICT;

CREATE TABLE claim_checks (               -- vocabularies are owned by faithfulness_checks.md 5.1 (types) and 5.2 (statuses); hh.writer validates them, the database checks only the shape
  claim_id        INTEGER PRIMARY KEY,
  action_id       INTEGER NOT NULL REFERENCES reasoning(action_id) ON DELETE CASCADE,
  idx             INTEGER NOT NULL,
  claim_type      TEXT    NOT NULL CHECK (length(claim_type) BETWEEN 1 AND 32 AND claim_type NOT GLOB '*[^a-z_]*'),   -- card, game_fact, hand_class, outs, equity, pot_odds, spr, range_pct, blocker, combo, solver_mix, solver_ev, chosen_action, opponent_stat, dangling, overflow
  claim_text      TEXT    NOT NULL,
  claimed_value   TEXT,
  tool_value      TEXT,
  verdict         TEXT    NOT NULL CHECK (length(verdict) BETWEEN 3 AND 16 AND verdict NOT GLOB '*[^A-Z_]*'),         -- PASS, FAIL, UNVERIFIABLE, EST, EST_UNSCORED (faithfulness_checks.md 5.2, stored upper case; uncovered tokens are counted in reasoning.n_uncovered, not stored as rows)
  code            TEXT    CHECK (code IS NULL OR (length(code) BETWEEN 1 AND 32 AND code NOT GLOB '*[^A-Za-z0-9_]*')),   -- failure / flag code of the verifier (U_NO_TRUTH, ...)
  verifier_version TEXT   NOT NULL,
  src             TEXT    CHECK (src IN ('prompt','est')),
  band            TEXT    CHECK (band IN ('in_tol','near','bad')),
  err             REAL,
  tol_json        TEXT    CHECK (tol_json IS NULL OR json_valid(tol_json)),   -- {"kind": "int_pct_equal", "value": 0}
  wrapper_id      TEXT    CHECK (wrapper_id IS NULL OR (wrapper_id GLOB 'c[1-9]*' AND wrapper_id NOT GLOB 'c*[^0-9]*')),   -- 'c8'
  UNIQUE (action_id, idx)
) STRICT;

CREATE TABLE audit_labels (               -- human audit labels of faithfulness_checks.md 9 (the AuditLabel record); NOT readable by the UI: no v_ui_* view exposes it
  trace_id        TEXT    NOT NULL,                     -- opaque: '<hand_uid>:<seq>' for a logged decision, the dataset row_id for a teacher or programmatic training trace
  auditor         TEXT    NOT NULL,
  wave            TEXT    NOT NULL,
  stratum         TEXT    NOT NULL,
  verdict         TEXT    NOT NULL CHECK (verdict IN ('clean','minor','major')),
  defect_tags_json TEXT   NOT NULL DEFAULT '[]' CHECK (json_valid(defect_tags_json) AND json_type(defect_tags_json) = 'array'),
  note            TEXT,
  honeypot        INTEGER NOT NULL DEFAULT 0 CHECK (honeypot IN (0,1)),
  honeypot_defect TEXT,
  audit_seed      INTEGER CHECK (audit_seed IS NULL OR audit_seed >= 0),
  created_at_ms   INTEGER NOT NULL,
  PRIMARY KEY (trace_id, auditor, wave),
  CHECK (honeypot = 1 OR honeypot_defect IS NULL)
) STRICT, WITHOUT ROWID;

CREATE TABLE solver_audit (               -- per-decision solver comparison; live check, post-hand audit, offline relabel
  audit_id         INTEGER PRIMARY KEY,
  action_id        INTEGER NOT NULL REFERENCES actions(action_id) ON DELETE CASCADE,
  audit_kind       TEXT    NOT NULL CHECK (audit_kind IN ('live_check','post_hand','offline_relabel')),
  run_id           INTEGER REFERENCES runs(run_id),     -- the run that produced the audit; NOT NULL for offline_relabel
  audit_seq        INTEGER NOT NULL DEFAULT 0,          -- 0,1,2... for repeated relabels of one action in one run
  spot_hash        TEXT    NOT NULL,                    -- decision identity (spot_schema_v1.md 5.4); equals bot_decisions.spot_hash when both exist
  oracle_spot_hash TEXT,                                -- oracle cache key (oracle_api.md 8), the join key into the cache
  board_cluster_id TEXT,                                -- NULL for preflop audits (AT-32)
  status           TEXT    NOT NULL DEFAULT 'ok' CHECK (status IN ('ok','timeout','error','cache_nearest')),   -- ok: answered the exact spot; cache_nearest: answered from the nearest cached spot (approximate, never a label); timeout/error: no answer
  solve_source     TEXT    NOT NULL CHECK (solve_source IN ('live','cache','precompute','preflop_cfr')),
  oracle_commit    TEXT    NOT NULL,
  tree_menu_id     TEXT    NOT NULL REFERENCES bet_menus(menu_id),
  tree_hash        TEXT    CHECK (tree_hash IS NULL OR (length(tree_hash) = 32 AND tree_hash NOT GLOB '*[^0-9a-f]*')),   -- oracle_api.md 4.10 tree_hash of the tree actually solved (an inserted live tree differs from the menu's)
  stack_depth_chips INTEGER NOT NULL,
  big_blind_chips  INTEGER NOT NULL CHECK (big_blind_chips > 0),
  solve_time_ms    INTEGER,
  iterations       INTEGER,
  root_pot_chips   INTEGER CHECK (root_pot_chips > 0),  -- pot at the root of the solved tree
  target_exploitability_chips REAL,                     -- the exact absolute-chips argument passed to postflop-solver solve() (section 5.3)
  target_exploitability_pot_frac REAL GENERATED ALWAYS AS (target_exploitability_chips / root_pot_chips) VIRTUAL,   -- TBD-spike: 0.01
  achieved_exploitability_chips REAL,                   -- solve()/compute_exploitability() value: mean of both players' best-response gains, chips
  achieved_exploitability REAL GENERATED ALWAYS AS (achieved_exploitability_chips / root_pot_chips) VIRTUAL,   -- pot fraction
  tolerance_bb     REAL,                                -- oracle_api.md solver_tolerance_bb: achieved_exploitability_chips / big_blind_chips (+ leaf error preflop)
  label_weight     REAL,                                -- oracle_api.md label_weight(achieved pot fraction); NULL = not emitted as a label
  purify_min_freq  REAL CHECK (purify_min_freq IS NULL OR purify_min_freq >= 0),   -- frequencies below this were zeroed; 0.0 = no purification (default, section 5.3)
  x_threshold_bb   REAL,                                -- live_check, Tier B: max(x_floor_bb, x_tolerance_mult * tolerance_bb)
  veto_threshold_bb REAL,                               -- the oracle's SolverResult.veto_threshold_bb = max(0.3, max(2, k) x solver_tolerance_bb); equals x_threshold_bb under the default agent config
  ladder_step      INTEGER CHECK (ladder_step IS NULL OR ladder_step BETWEEN 0 AND 6),   -- oracle_api.md 10 ladder step that answered (6 = OracleUnavailable)
  degraded         INTEGER CHECK (degraded IN (0,1)),   -- oracle_api.md D12; NULL for timeout / error
  gate_ok          INTEGER CHECK (gate_ok IN (0,1)),    -- SolverResult.gate_ok: not degraded and exploitability within the tier target (no slack); = eval_variance.md q_gate_ok
  approx           INTEGER CHECK (approx IN (0,1)),     -- nearest-node mapping, nearest cached spot or reduced menu was used
  approx_range     INTEGER CHECK (approx_range IN (0,1)),   -- villain lock / range-unchanged assumption (oracle_api.md 4.7 item 6)
  from_cache       INTEGER CHECK (from_cache IN (0,1)),
  solve_root_pot_chips INTEGER GENERATED ALWAYS AS (root_pot_chips) VIRTUAL,   -- the ORIGINATING solve's root pot (a held handle keeps its flop root), the denominator of eval_variance.md's tolerance identity
  best_action      TEXT,                                -- token of max-EV action
  best_ev_bb       REAL,                                -- net EV of the whole hand from hand start, bb (oracle_api.md 2.4 ev_net_bb)
  checked_action   TEXT,                                -- the action evaluated: live_check = the agent's proposal (for a fallback: the fallback action); post_hand/offline_relabel = the action played; NULL iff timeout/error
  checked_ev_bb    REAL,                                -- same net-EV convention as best_ev_bb
  checked_freq     REAL,                                -- freq_used (purified, renormalised) of checked_action
  draw_action      TEXT,                                -- selection by the draw named in bot_decisions.rng_algo: pick(mix_pct, rng_k) on the integer grid for Tier B (labels, replacement action), the continuous rng_u over freq_used (strict cum > u) for Tier C
  in_support       INTEGER GENERATED ALWAYS AS (CASE WHEN checked_freq IS NULL THEN NULL WHEN checked_freq > 0 THEN 1 ELSE 0 END) VIRTUAL,
  ev_loss_bb       REAL GENERATED ALWAYS AS (best_ev_bb - checked_ev_bb) VIRTUAL,
  ev_loss_pos_bb   REAL GENERATED ALWAYS AS (max(0.0, best_ev_bb - checked_ev_bb)) VIRTUAL,
  kl_stated_vs_solver REAL,
  created_at_ms    INTEGER NOT NULL,
  CHECK (audit_kind <> 'offline_relabel' OR run_id IS NOT NULL),
  CHECK (x_threshold_bb IS NULL OR (audit_kind = 'live_check' AND status = 'ok')),
  CHECK (status IN ('timeout','error') OR (best_action IS NOT NULL AND best_ev_bb IS NOT NULL AND checked_action IS NOT NULL)),
  CHECK (status NOT IN ('timeout','error') OR (best_action IS NULL AND best_ev_bb IS NULL AND checked_action IS NULL
         AND checked_ev_bb IS NULL AND checked_freq IS NULL AND draw_action IS NULL AND label_weight IS NULL)),
  CHECK (status = 'ok' OR label_weight IS NULL),
  CHECK (status IN ('ok','cache_nearest') OR gate_ok IS NULL),
  CHECK (gate_ok IS NULL OR gate_ok = 0 OR degraded = 0),   -- gate_ok implies not degraded
  CHECK (spot_hash NOT GLOB '*[^0-9a-f]*' AND length(spot_hash) = 32)
) STRICT;
CREATE UNIQUE INDEX ux_audit_key    ON solver_audit(action_id, audit_kind, COALESCE(run_id, 0), audit_seq);
CREATE UNIQUE INDEX ux_audit_single ON solver_audit(action_id, audit_kind) WHERE audit_kind IN ('live_check','post_hand');

CREATE TABLE solver_audit_actions (       -- solver mix for hero's actual hand at the node, in [LEGAL] order
  audit_id    INTEGER NOT NULL REFERENCES solver_audit(audit_id) ON DELETE CASCADE,
  legal_order INTEGER NOT NULL,
  token       TEXT    NOT NULL,
  freq        REAL    NOT NULL CHECK (freq >= 0 AND freq <= 1),    -- freq_used
  ev_bb       REAL    NOT NULL,                                    -- net EV from hand start, bb (ev_net_bb, oracle_api.md D8)
  mix_pct     INTEGER CHECK (mix_pct IS NULL OR (mix_pct BETWEEN 0 AND 100)),   -- quantise_mix(freq, 100): the integer mix pick() runs over (Tier B answered audits; sums to 100)
  in_support  INTEGER GENERATED ALWAYS AS (freq > 0) VIRTUAL,      -- oracle_api.md D11: freq_used > 0, no frequency veto
  accept      INTEGER CHECK (accept IS NULL OR accept IN (0,1)),   -- Tier B live_check: in_support AND best_ev_bb - ev_bb <= veto threshold; NULL elsewhere (eval_variance.md 2.1)
  PRIMARY KEY (audit_id, legal_order)
) STRICT, WITHOUT ROWID;

-- ---------------------------------------------------------------- duplicate pairing
CREATE TABLE duplicate_matches (
  match_id     INTEGER PRIMARY KEY,
  match_uid    TEXT    NOT NULL UNIQUE,
  session_id   INTEGER REFERENCES sessions(session_id),
  run_id       INTEGER REFERENCES runs(run_id),
  player_x_id  INTEGER NOT NULL REFERENCES players(player_id),   -- the player whose result is reported
  player_y_id  INTEGER NOT NULL REFERENCES players(player_id),
  estimator    TEXT    NOT NULL DEFAULT 'allin_ev' CHECK (estimator IN ('raw','allin_ev','aivat')),
  planned_pairs INTEGER,
  status       TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open','complete','void')),
  created_at_ms INTEGER NOT NULL,
  CHECK (player_x_id <> player_y_id)
) STRICT;

CREATE TABLE duplicate_pairs (
  pair_id      INTEGER PRIMARY KEY,
  match_id     INTEGER NOT NULL REFERENCES duplicate_matches(match_id) ON DELETE CASCADE,
  pair_no      INTEGER NOT NULL,
  pair_kind    TEXT    NOT NULL CHECK (pair_kind IN ('card_swap','replay')),
  deal_id      INTEGER NOT NULL REFERENCES deals(deal_id),
  hand1_id     INTEGER NOT NULL REFERENCES hands(hand_id),
  hand2_id     INTEGER REFERENCES hands(hand_id),       -- NULL until the second hand starts
  status       TEXT    NOT NULL DEFAULT 'open' CHECK (status IN ('open','complete','void')),
  void_reason  TEXT    CHECK (void_reason IN ('aborted_hand','bot_failure','open_timeout','manual')),
  created_at_ms INTEGER NOT NULL,
  completed_at_ms INTEGER,
  UNIQUE (match_id, pair_no),
  UNIQUE (hand1_id),
  UNIQUE (hand2_id),
  CHECK (hand2_id IS NULL OR hand1_id <> hand2_id),
  CHECK (status <> 'complete' OR (hand2_id IS NOT NULL AND completed_at_ms IS NOT NULL)),
  CHECK ((status = 'void') = (void_reason IS NOT NULL))
) STRICT;

CREATE TABLE dataset_sources (            -- lineage: which logged decisions fed which dataset
  dataset_id INTEGER NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
  action_id  INTEGER NOT NULL REFERENCES actions(action_id),
  PRIMARY KEY (dataset_id, action_id)
) STRICT, WITHOUT ROWID;

CREATE TABLE dataset_spots (              -- every spot in a dataset, including synthetic ones with no logged action
  dataset_id       INTEGER NOT NULL REFERENCES datasets(dataset_id) ON DELETE CASCADE,
  spot_hash        TEXT    NOT NULL,
  board_cluster_id TEXT,                                    -- NULL for preflop spots
  source_action_id INTEGER REFERENCES actions(action_id),   -- NULL for synthetic (solver-generated) spots
  PRIMARY KEY (dataset_id, spot_hash)
) STRICT, WITHOUT ROWID;
CREATE INDEX ix_dataset_spots_cluster ON dataset_spots(board_cluster_id);

-- ---------------------------------------------------------------- materialised opponent-stat facts
CREATE TABLE player_hand_facts (          -- one row per (hand, side); rebuilt only from hands + actions
  hand_id   INTEGER NOT NULL REFERENCES hands(hand_id) ON DELETE CASCADE,
  side      TEXT    NOT NULL CHECK (side IN ('A','B')),
  player_id INTEGER NOT NULL REFERENCES players(player_id),
  is_button INTEGER NOT NULL,
  vpip INTEGER NOT NULL, pfr INTEGER NOT NULL,
  threebet_opp INTEGER NOT NULL, threebet INTEGER NOT NULL,
  f3b_opp INTEGER NOT NULL, f3b INTEGER NOT NULL,
  cbet_opp INTEGER NOT NULL, cbet INTEGER NOT NULL,
  ftcb_opp INTEGER NOT NULL, ftcb INTEGER NOT NULL,
  ftb_turn_opp INTEGER NOT NULL, ftb_turn INTEGER NOT NULL,
  ftb_river_opp INTEGER NOT NULL, ftb_river INTEGER NOT NULL,
  wtsd_opp INTEGER NOT NULL, wtsd INTEGER NOT NULL, wsd INTEGER NOT NULL,
  net_chips INTEGER NOT NULL,
  facts_version TEXT NOT NULL,
  PRIMARY KEY (hand_id, side)
) STRICT, WITHOUT ROWID;

-- ---------------------------------------------------------------- translation trace, blobs, derived and maintenance state
CREATE TABLE blobs (                      -- content-addressed float32[1326] vectors (reach, range factors, range snapshots); action_translation.md 10.4
  blob_hash     TEXT PRIMARY KEY CHECK (length(blob_hash) = 32 AND blob_hash NOT GLOB '*[^0-9a-f]*'),   -- blake2b-128 hex of the raw little-endian float32 bytes
  n_floats      INTEGER NOT NULL CHECK (n_floats = 1326),
  zstd          BLOB,                                   -- zstd(raw bytes); NULL once pruned (retention, section 10)
  created_at_ms INTEGER NOT NULL,
  pruned_at_ms  INTEGER,
  CHECK ((zstd IS NULL) = (pruned_at_ms IS NOT NULL))
) STRICT;

CREATE TABLE action_translations (        -- the translator's trace, one row per translated non-blind action; DDL owner: action_translation.md 10.2
  action_id      INTEGER PRIMARY KEY REFERENCES actions(action_id) ON DELETE CASCADE,
  xlate_kind     TEXT    NOT NULL CHECK (xlate_kind IN ('native','exact','snapped','inserted','mapped','unmodelled')),   -- -> actions.translation_kind ('unmodelled' -> 'fallback': a bet, raise or all-in in a street whose session failed, action_translation.md 4.8) by the total function of action_translation.md 4.2 (AT-28)
  session_kind   TEXT    NOT NULL CHECK (session_kind IN ('menu','cache','inserted','menu_preflop','failed')),   -- the street context the action was translated against
  slumbot_token  TEXT,                                  -- 'k','c','f','b1700' for hands of Slumbot sessions
  tree_hash      TEXT    CHECK (tree_hash IS NULL OR (length(tree_hash) = 32 AND tree_hash NOT GLOB '*[^0-9a-f]*')),   -- oracle tree_hash (4.10); the preflop menu hash on preflop rows; NOT NULL unless native
  raw_path       TEXT    NOT NULL,                      -- street-local raw tokens up to and including this action
  node_kind      TEXT    NOT NULL CHECK (node_kind IN ('fold','check','call','bet','raise','allin')),   -- describes actions.translated_token
  node_to        INTEGER,                               -- tree amount of translated_token; NULL for fold/check/call
  x_ref          REAL,
  map_lo_kind    TEXT    CHECK (map_lo_kind IN ('check','call','bet','raise','allin')),
  map_lo_to      INTEGER, map_lo_x REAL, map_hi_to INTEGER, map_hi_x REAL,
  map_f          REAL    CHECK (map_f IS NULL OR (map_f >= 0 AND map_f <= 1)),   -- P(map to lo)
  is_limp        INTEGER NOT NULL DEFAULT 0 CHECK (is_limp IN (0,1)),
  map_u          REAL    CHECK (map_u IS NULL OR (map_u >= 0 AND map_u < 1)),   -- action_translation.md 8.4 draw, stored for every mapped row (its own stream, not the [RNG] draw)
  map_chosen     TEXT    CHECK (map_chosen IN ('lo','hi')),
  response_node  TEXT,
  solve_id       TEXT,   solve_ms INTEGER CHECK (solve_ms IS NULL OR solve_ms >= 0),
  exploitability_pot_pct REAL, exploitability_chips REAL, exploitability_node_pct REAL,
  quant_bits     INTEGER, prune_below REAL,             -- NULL/0 for live solves; the offline settings otherwise
  range_mode     TEXT    NOT NULL CHECK (range_mode IN ('strategy','mixture','none')),
  reach_mass_before_0 REAL, reach_mass_before_1 REAL, reach_mass_after_0 REAL, reach_mass_after_1 REAL,   -- fractions of the uniform prior, index = PokerKit seat
  reach_ref_0    TEXT    REFERENCES blobs(blob_hash),   -- reach_now[0] / reach_now[1] after the action, and the action's own factor (AT-30 of action_translation.md)
  reach_ref_1    TEXT    REFERENCES blobs(blob_hash),
  factor_ref     TEXT    REFERENCES blobs(blob_hash),
  pokerkit_ver   TEXT    NOT NULL,
  solver_commit  TEXT    NOT NULL,
  CHECK ((xlate_kind IN ('mapped','inserted')) = (map_f IS NOT NULL OR is_limp = 1)),
  CHECK ((xlate_kind = 'mapped') = (map_u IS NOT NULL)),
  CHECK ((xlate_kind = 'mapped' AND is_limp = 0) = (map_chosen IS NOT NULL)),
  CHECK (is_limp = 0 OR xlate_kind IN ('mapped','inserted')),
  CHECK (xlate_kind = 'native' OR tree_hash IS NOT NULL),
  CHECK (xlate_kind <> 'unmodelled' OR (session_kind = 'failed' AND map_f IS NULL AND map_u IS NULL AND is_limp = 0 AND range_mode = 'none'))   -- action_translation.md 4.8 / 10.2: a failed street's bet, raise or all-in
) STRICT;

CREATE TABLE translation_audit (          -- filled offline after the hand for inserted and mapped rows (action_translation.md 10.2)
  action_id      INTEGER PRIMARY KEY REFERENCES action_translations(action_id) ON DELETE CASCADE,
  ev_loss_mapped_bb REAL, ev_loss_inserted_bb REAL, resolve_exploitability_pot_pct REAL,
  audit_tier     TEXT NOT NULL
) STRICT;

CREATE TABLE range_snapshots (            -- unfloored 1,326-vectors of BOTH seats at street roots and after every action, so the tracker can be rebuilt exactly after a crash (solverbot_mvp.md 3.2, AT-22)
  hand_id   INTEGER NOT NULL REFERENCES hands(hand_id) ON DELETE CASCADE,
  seq       INTEGER NOT NULL CHECK (seq >= 0),   -- number of actions applied: street_root = the seq of the street's first action; post_action = the seq of the action just applied
  street    TEXT    NOT NULL CHECK (street IN ('preflop','flop','turn','river')),
  seat      INTEGER NOT NULL CHECK (seat IN (0,1)),
  snap_kind TEXT    NOT NULL CHECK (snap_kind IN ('street_root','post_action')),
  factor_source TEXT CHECK (factor_source IN ('init','preflop_provider','preflop_floor','solver_node','carry','mapped_mixture','zero_freq_floor','rung3_floor','rederived')),   -- where the factor of the action came from; NULL on street_root rows (vocabulary of solverbot_mvp.md 3.2)
  blob_hash TEXT    NOT NULL REFERENCES blobs(blob_hash),
  PRIMARY KEY (hand_id, seq, seat, snap_kind),
  CHECK (snap_kind = 'post_action' OR factor_source IS NULL)
) STRICT, WITHOUT ROWID;

CREATE TABLE deal_counters (              -- derived allocation state of Writer.next_deal (rebuilt from deals by hh rebuild)
  deal_seed  INTEGER NOT NULL,
  partition  INTEGER NOT NULL CHECK (partition BETWEEN 0 AND 65535),
  next_n     INTEGER NOT NULL CHECK (next_n BETWEEN 0 AND 4294967296),
  PRIMARY KEY (deal_seed, partition)
) STRICT, WITHOUT ROWID;

CREATE TABLE archive_pending (            -- hands committed to the database whose archive packet is not yet fsynced (section 8.6)
  hand_uid     TEXT PRIMARY KEY,
  marked_at_ms INTEGER NOT NULL
) STRICT, WITHOUT ROWID;

CREATE TABLE hh_maintenance (             -- single row; only 'hh purge' sets allow_purge = 1, inside its own transaction (section 8.1)
  id          INTEGER PRIMARY KEY CHECK (id = 1),
  allow_purge INTEGER NOT NULL DEFAULT 0 CHECK (allow_purge IN (0,1))
) STRICT;

-- ---------------------------------------------------------------- indexes
CREATE INDEX ix_runs_kind_started        ON runs(kind, started_at_ms);
CREATE INDEX ix_runs_git                 ON runs(git_commit);
CREATE INDEX ix_models_status            ON model_versions(status, kind);
CREATE INDEX ix_evals_model              ON model_evals(model_version_id, eval_kind, eval_set);
CREATE INDEX ix_players_kind             ON players(kind, model_version_id);
CREATE INDEX ix_sessions_kind            ON sessions(kind, started_at_ms);
CREATE INDEX ix_sessions_run             ON sessions(run_id);
CREATE INDEX ix_hands_session            ON hands(session_id, hand_no);
CREATE INDEX ix_hands_deal               ON hands(deal_id);
CREATE INDEX ix_hands_players            ON hands(player_a_id, player_b_id);
CREATE INDEX ix_hands_use                ON hands(data_use, status);
CREATE INDEX ix_hands_open               ON hands(status, heartbeat_ms) WHERE status = 'in_progress';
CREATE INDEX ix_actions_actor            ON actions(actor_player_id, street, kind);
CREATE INDEX ix_actions_hand_street      ON actions(hand_id, street, seq);
CREATE INDEX ix_actions_menu             ON actions(menu_id, translation_kind);
CREATE INDEX ix_bd_model                 ON bot_decisions(model_version_id, tier, mode);
CREATE INDEX ix_bd_spot                  ON bot_decisions(spot_hash);
CREATE INDEX ix_bd_cluster               ON bot_decisions(board_cluster_id);
CREATE INDEX ix_reasoning_override       ON reasoning(override_applied) WHERE override_applied = 1;
CREATE INDEX ix_claims_verdict           ON claim_checks(verdict, claim_type);
CREATE INDEX ix_audit_spot               ON solver_audit(spot_hash);
CREATE INDEX ix_audit_cluster            ON solver_audit(board_cluster_id);
CREATE INDEX ix_audit_oracle             ON solver_audit(oracle_spot_hash);
CREATE INDEX ix_audit_loss               ON solver_audit(audit_kind, ev_loss_pos_bb);
CREATE INDEX ix_audit_failed             ON solver_audit(status) WHERE status <> 'ok';
CREATE INDEX ix_at_tree                  ON action_translations(tree_hash);
CREATE INDEX ix_pairs_deal               ON duplicate_pairs(deal_id);
CREATE INDEX ix_pairs_open               ON duplicate_pairs(status) WHERE status = 'open';
CREATE INDEX ix_facts_player             ON player_hand_facts(player_id, hand_id);

-- ---------------------------------------------------------------- integrity triggers
-- deals are immutable; the one exception: an external deal may fill unknown ('??') cards when the service reveals them later
CREATE TRIGGER trg_deals_immutable BEFORE UPDATE ON deals
WHEN NOT (OLD.deal_algo = 'external' AND NEW.deal_algo = 'external'
          AND NEW.deal_id = OLD.deal_id AND NEW.deal_seed IS OLD.deal_seed AND NEW.deal_index = OLD.deal_index
          AND NEW.external_service IS OLD.external_service AND NEW.external_ref IS OLD.external_ref
          AND NEW.deck_sha256 = OLD.deck_sha256 AND NEW.created_at_ms = OLD.created_at_ms AND NEW.created_run_id IS OLD.created_run_id
          AND NOT EXISTS (WITH RECURSIVE n(i) AS (SELECT 0 UNION ALL SELECT i + 1 FROM n WHERE i < 51)
                          SELECT 1 FROM n WHERE substr(OLD.deck_order, 2 * i + 1, 2) <> '??'
                                            AND substr(NEW.deck_order, 2 * i + 1, 2) <> substr(OLD.deck_order, 2 * i + 1, 2)))
BEGIN SELECT RAISE(ABORT, 'deals are immutable (an external deal may only fill unknown cards)'); END;

-- complete hands and their deals are never deleted, except by 'hh purge' (hh_maintenance.allow_purge = 1)
CREATE TRIGGER trg_hands_frozen_del BEFORE DELETE ON hands
WHEN OLD.status = 'complete' AND (SELECT allow_purge FROM hh_maintenance WHERE id = 1) = 0
BEGIN SELECT RAISE(ABORT, 'a complete hand cannot be deleted (hh purge only)'); END;

CREATE TRIGGER trg_actions_frozen_del BEFORE DELETE ON actions
WHEN (SELECT status FROM hands WHERE hand_id = OLD.hand_id) = 'complete'
 AND (SELECT allow_purge FROM hh_maintenance WHERE id = 1) = 0
BEGIN SELECT RAISE(ABORT, 'actions of a complete hand cannot be deleted (hh purge only)'); END;

CREATE TRIGGER trg_deals_frozen_del BEFORE DELETE ON deals
WHEN (SELECT allow_purge FROM hh_maintenance WHERE id = 1) = 0
BEGIN SELECT RAISE(ABORT, 'deals cannot be deleted (hh purge only)'); END;

-- the board is the prefix of the deal's board and only grows (deal_street keeps it current during a live hand)
CREATE TRIGGER trg_hands_board_ins BEFORE INSERT ON hands
WHEN NEW.board <> substr((SELECT flop || turn || river FROM deals WHERE deal_id = NEW.deal_id), 1, 2 * NEW.board_dealt)
BEGIN SELECT RAISE(ABORT, 'board must be the prefix of the deal board'); END;

CREATE TRIGGER trg_hands_board_upd BEFORE UPDATE OF board_dealt, board ON hands
WHEN NEW.board <> substr((SELECT flop || turn || river FROM deals WHERE deal_id = NEW.deal_id), 1, 2 * NEW.board_dealt)
  OR NEW.board_dealt < OLD.board_dealt
BEGIN SELECT RAISE(ABORT, 'board must be the prefix of the deal board and can only grow'); END;

-- a completed local hand with an all-in runout carries its all-in EV (section 7.1); external hands may lack the opponent's cards
CREATE TRIGGER trg_hands_allin_ev_ins BEFORE INSERT ON hands
WHEN NEW.status = 'complete' AND NEW.all_in_runout = 1 AND NEW.allin_ev_net_a IS NULL
 AND (SELECT deal_algo FROM deals WHERE deal_id = NEW.deal_id) <> 'external'
BEGIN SELECT RAISE(ABORT, 'a complete local hand with an all-in runout needs allin_ev_net_a'); END;

CREATE TRIGGER trg_hands_allin_ev_upd BEFORE UPDATE OF status, all_in_runout, allin_ev_net_a ON hands
WHEN NEW.status = 'complete' AND NEW.all_in_runout = 1 AND NEW.allin_ev_net_a IS NULL
 AND (SELECT deal_algo FROM deals WHERE deal_id = NEW.deal_id) <> 'external'
BEGIN SELECT RAISE(ABORT, 'a complete local hand with an all-in runout needs allin_ev_net_a'); END;

CREATE TRIGGER trg_actions_actor_ok BEFORE INSERT ON actions
WHEN NOT EXISTS (
  SELECT 1 FROM hands h
  WHERE h.hand_id = NEW.hand_id
    AND NEW.actor_player_id = CASE NEW.actor_side WHEN 'A' THEN h.player_a_id ELSE h.player_b_id END
    AND NEW.actor_seat = CASE WHEN NEW.actor_side = h.button_side THEN 1 ELSE 0 END)
BEGIN SELECT RAISE(ABORT, 'actor_player_id/actor_seat inconsistent with hands.button_side'); END;

CREATE TRIGGER trg_actions_frozen_upd BEFORE UPDATE ON actions
WHEN (SELECT status FROM hands WHERE hand_id = OLD.hand_id) = 'complete'
BEGIN SELECT RAISE(ABORT, 'actions of a complete hand are immutable'); END;

CREATE TRIGGER trg_actions_frozen_ins BEFORE INSERT ON actions
WHEN (SELECT status FROM hands WHERE hand_id = NEW.hand_id) = 'complete'
BEGIN SELECT RAISE(ABORT, 'cannot add actions to a complete hand'); END;

-- data use is fail-closed: the stored value is the most restrictive of the writer's value, the session default
-- and the per-player rule (external -> eval_only; human without export_consent -> no_export). Order: train_ok < eval_only < no_export.
CREATE TRIGGER trg_hands_data_use_ins AFTER INSERT ON hands
BEGIN
  UPDATE hands SET data_use = (
    SELECT CASE MAX(r) WHEN 2 THEN 'no_export' WHEN 1 THEN 'eval_only' ELSE 'train_ok' END FROM (
      SELECT CASE NEW.data_use WHEN 'no_export' THEN 2 WHEN 'eval_only' THEN 1 ELSE 0 END AS r
      UNION ALL
      SELECT CASE s.data_use_default WHEN 'no_export' THEN 2 WHEN 'eval_only' THEN 1 ELSE 0 END
        FROM sessions s WHERE s.session_id = NEW.session_id
      UNION ALL
      SELECT CASE WHEN p.kind = 'human' AND p.export_consent = 0 THEN 2 WHEN p.kind = 'external' THEN 1 ELSE 0 END
        FROM players p WHERE p.player_id IN (NEW.player_a_id, NEW.player_b_id)))
  WHERE hand_id = NEW.hand_id;
END;

CREATE TRIGGER trg_hands_data_use_upd BEFORE UPDATE OF data_use ON hands
WHEN (NEW.data_use <> 'no_export' AND EXISTS (
        SELECT 1 FROM players p WHERE p.player_id IN (NEW.player_a_id, NEW.player_b_id)
          AND p.kind = 'human' AND p.export_consent = 0))
  OR (NEW.data_use = 'train_ok' AND EXISTS (
        SELECT 1 FROM players p WHERE p.player_id IN (NEW.player_a_id, NEW.player_b_id) AND p.kind = 'external'))
BEGIN SELECT RAISE(ABORT, 'data_use cannot be looser than the per-player rule'); END;

CREATE TRIGGER trg_players_consent_revoked AFTER UPDATE OF export_consent ON players
WHEN OLD.export_consent = 1 AND NEW.export_consent = 0
BEGIN UPDATE hands SET data_use = 'no_export' WHERE player_a_id = NEW.player_id OR player_b_id = NEW.player_id; END;

-- the solver check is a Tier B event; Tier A (pure LLM) and Tier C (no LLM) can never carry an override
CREATE TRIGGER trg_reasoning_tier_ins BEFORE INSERT ON reasoning
WHEN NEW.override_applied = 1 AND (SELECT tier FROM bot_decisions WHERE action_id = NEW.action_id) <> 'B'
BEGIN SELECT RAISE(ABORT, 'override_applied is only valid for Tier B decisions'); END;

CREATE TRIGGER trg_reasoning_tier_upd BEFORE UPDATE OF override_applied ON reasoning
WHEN NEW.override_applied = 1 AND (SELECT tier FROM bot_decisions WHERE action_id = NEW.action_id) <> 'B'
BEGIN SELECT RAISE(ABORT, 'override_applied is only valid for Tier B decisions'); END;

-- fallback reasons by tier (cross-spec resolution v1.3): Tier A: illegal, unparseable, timeout; Tier B: timeout, oracle_unavailable (an illegal or unparseable Tier B output is an ILLEGAL override);
-- Tier C: oracle_unavailable only (rung-3 heuristic); 'oracle_unavailable' never occurs for Tier A (no oracle)
CREATE TRIGGER trg_reasoning_fallback_tier_ins BEFORE INSERT ON reasoning
WHEN NEW.fallback_applied = 1 AND (
     ((SELECT tier FROM bot_decisions WHERE action_id = NEW.action_id) = 'C' AND NEW.fallback_reason IS NOT 'oracle_unavailable')
  OR ((SELECT tier FROM bot_decisions WHERE action_id = NEW.action_id) = 'B' AND NEW.fallback_reason NOT IN ('timeout','oracle_unavailable'))
  OR ((SELECT tier FROM bot_decisions WHERE action_id = NEW.action_id) = 'A' AND NEW.fallback_reason = 'oracle_unavailable'))
BEGIN SELECT RAISE(ABORT, 'fallback_reason is not valid for this tier'); END;

CREATE TRIGGER trg_reasoning_fallback_tier_upd BEFORE UPDATE OF fallback_applied, fallback_reason ON reasoning
WHEN NEW.fallback_applied = 1 AND (
     ((SELECT tier FROM bot_decisions WHERE action_id = NEW.action_id) = 'C' AND NEW.fallback_reason IS NOT 'oracle_unavailable')
  OR ((SELECT tier FROM bot_decisions WHERE action_id = NEW.action_id) = 'B' AND NEW.fallback_reason NOT IN ('timeout','oracle_unavailable'))
  OR ((SELECT tier FROM bot_decisions WHERE action_id = NEW.action_id) = 'A' AND NEW.fallback_reason = 'oracle_unavailable'))
BEGIN SELECT RAISE(ABORT, 'fallback_reason is not valid for this tier'); END;

-- duplicate pairs: both hands on the pair deal, never an external deal, relation per pair_kind,
-- and the match's players are the pair's players
CREATE TRIGGER trg_pairs_valid_ins BEFORE INSERT ON duplicate_pairs
BEGIN
  SELECT RAISE(ABORT, 'duplicate pairs need a locally generated deal')
  WHERE (SELECT deal_algo FROM deals WHERE deal_id = NEW.deal_id) = 'external';
  SELECT RAISE(ABORT, 'hand1 must use the pair deal')
  WHERE (SELECT deal_id FROM hands WHERE hand_id = NEW.hand1_id) <> NEW.deal_id;
  SELECT RAISE(ABORT, 'hand2 must use the pair deal')
  WHERE NEW.hand2_id IS NOT NULL AND (SELECT deal_id FROM hands WHERE hand_id = NEW.hand2_id) <> NEW.deal_id;
  SELECT RAISE(ABORT, 'card_swap: player_x/player_y must be the two players of hand1')
  WHERE NEW.pair_kind = 'card_swap' AND NOT EXISTS (
    SELECT 1 FROM hands h1, duplicate_matches m
    WHERE h1.hand_id = NEW.hand1_id AND m.match_id = NEW.match_id
      AND ((h1.player_a_id = m.player_x_id AND h1.player_b_id = m.player_y_id)
        OR (h1.player_a_id = m.player_y_id AND h1.player_b_id = m.player_x_id)));
  SELECT RAISE(ABORT, 'card_swap: same cards and button on the same side, players swapped between the sides')
  WHERE NEW.pair_kind = 'card_swap' AND NEW.hand2_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM hands h1, hands h2
    WHERE h1.hand_id = NEW.hand1_id AND h2.hand_id = NEW.hand2_id
      AND h2.player_a_id = h1.player_b_id AND h2.player_b_id = h1.player_a_id
      AND h2.button_side = h1.button_side);
  SELECT RAISE(ABORT, 'replay: X is hand1 side A, Y is hand2 side A, same side-B player, same button')
  WHERE NEW.pair_kind = 'replay' AND NOT EXISTS (
    SELECT 1 FROM hands h1, duplicate_matches m
    WHERE h1.hand_id = NEW.hand1_id AND m.match_id = NEW.match_id AND h1.player_a_id = m.player_x_id);
  SELECT RAISE(ABORT, 'replay: same button, same side-B player, hand2 side A is player_y')
  WHERE NEW.pair_kind = 'replay' AND NEW.hand2_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM hands h1, hands h2, duplicate_matches m
    WHERE h1.hand_id = NEW.hand1_id AND h2.hand_id = NEW.hand2_id AND m.match_id = NEW.match_id
      AND h1.player_b_id = h2.player_b_id AND h2.player_a_id = m.player_y_id
      AND h1.button_side = h2.button_side);
END;

CREATE TRIGGER trg_pairs_valid_upd BEFORE UPDATE OF hand2_id, status ON duplicate_pairs
WHEN NEW.hand2_id IS NOT NULL
BEGIN
  SELECT RAISE(ABORT, 'hand2 must use the pair deal')
  WHERE (SELECT deal_id FROM hands WHERE hand_id = NEW.hand2_id) <> NEW.deal_id;
  SELECT RAISE(ABORT, 'card_swap: same cards and button on the same side, players swapped between the sides')
  WHERE NEW.pair_kind = 'card_swap' AND NOT EXISTS (
    SELECT 1 FROM hands h1, hands h2
    WHERE h1.hand_id = NEW.hand1_id AND h2.hand_id = NEW.hand2_id
      AND h2.player_a_id = h1.player_b_id AND h2.player_b_id = h1.player_a_id
      AND h2.button_side = h1.button_side);
  SELECT RAISE(ABORT, 'replay: same button, same side-B player, hand2 side A is player_y')
  WHERE NEW.pair_kind = 'replay' AND NOT EXISTS (
    SELECT 1 FROM hands h1, hands h2, duplicate_matches m
    WHERE h1.hand_id = NEW.hand1_id AND h2.hand_id = NEW.hand2_id AND m.match_id = NEW.match_id
      AND h1.player_b_id = h2.player_b_id AND h2.player_a_id = m.player_y_id
      AND h1.button_side = h2.button_side);
END;
```

### 4.1 Why each index exists

| Index | Query it serves |
|---|---|
| `ix_hands_session`, `ix_hands_deal` | hand list in a session and the `[OPPONENT]` as-of window; all hands that used a deal (duplicate/replay lookup) |
| `ix_hands_players`, `ix_hands_use` | head-to-head selections; dataset builders (`data_use`, `status`) |
| `ix_hands_open` (partial) | recovery: find in-progress hands whose lease expired |
| `ix_actions_actor` | per-player, per-street behaviour queries and stat rebuilds |
| `ix_actions_hand_street` | street slices inside a hand (stat facts, export) |
| `ix_actions_menu` | translation-error audits per menu and kind |
| `ix_bd_model`, `ix_bd_spot`, `ix_bd_cluster` | model/tier slices; held-out blocklist joins on spot and cluster |
| `ix_reasoning_override` (partial) | override-rate and override-review queues |
| `ix_claims_verdict` | faithfulness metrics by claim type |
| `ux_audit_key`, `ux_audit_single` | repeated relabels per run; one live check and one post-hand audit per action |
| `ix_audit_spot`, `ix_audit_cluster`, `ix_audit_oracle`, `ix_audit_loss` | blocklist joins, cache join by oracle key, mining the worst EV-loss decisions |
| `ux_heldout`, `ix_heldout_value` | idempotent freezes of an entry `(kind, value, set_name)`; blocklist lookups by kind and value (spot hash, node hash, board hash, board-set hash, flop class) |
| `ix_dataset_spots_cluster` | cluster-level leakage check of datasets |
| `ix_pairs_deal`, `ix_pairs_open` (partial) | pair lookup by deal; the open-pair hold |
| `ix_facts_player` | lifetime stats per player |
| `ux_evals_key`, `ix_evals_model`, `ix_models_status`, `ix_runs_*`, `ix_sessions_kind`, `ix_sessions_run`, `ix_players_kind` | evaluation idempotency (one row per key including opponent, estimator and interval kind), registry and ledger lookups, the session-to-run join of every per-run view |
| `ix_audit_failed` (partial) | the timeout / error / cache_nearest report of `v_override_rate` |
| `ix_at_tree` | all actions solved on one inserted tree |

### 4.2 Seed rows

```sql
INSERT INTO schema_meta(key, value) VALUES
  ('schema_version', 'hh-1.2.0'), ('facts_version', 'f1'), ('deal_algo_default', 'sha256-fy-v1'),
  ('rng_algo_default', 'u1-v1'), ('engine_factory', 'ef1'),
  ('card_notation', 'rank[2-9TJQKA]suit[cdhs]'), ('pokerkit_version_at_creation', '0.7.7'),
  ('created_at_ms', CAST(strftime('%s','now') AS INTEGER) * 1000);

INSERT INTO hh_maintenance(id, allow_purge) VALUES (1, 0);

-- Provisional names (the owner of each eval, eval_variance.md for most of them, may rename or extend through register_metric; open question 14)
INSERT INTO eval_metrics(eval_kind, metric, unit, higher_is_better) VALUES
  ('ev_loss','bb_per_100','bb/100',0), ('ev_loss','bb_per_decision','bb/decision',0),
  ('ev_loss','dead_zone_bb_per_decision','bb/decision',0), ('ev_loss','noise_floor_bb_per_100','bb/100',NULL),
  ('mixed_node_kl','kl','nats',0),
  ('dup_vs_solverbot','bb_per_100','bb/100',1), ('dup_vs_solverbot','lower95_diff','bb/100',1),
  ('dup_vs_solverbot','void_pair_rate','fraction',0),
  ('gtow_aivat','bb_per_100','bb/100',1), ('slumbot','bb_per_100','bb/100',1),
  ('exploit_probe','bb_per_100','bb/100',0),
  ('human','bb_per_100','bb/100',1), ('human','p_win_gt0','fraction',1),
  ('tier_ab_consistency','action_consistency','fraction',1), ('tier_ab_consistency','override_rate','fraction',NULL),
  ('tier_ab_consistency','fallback_rate','fraction',0);

-- The m1 menu: definition_json is CJ(entry) of oracle/menus.json (oracle_api.md 4.10), bet_menu_hash = H(entry)[:12], sha256 = SHA-256 of that exact text.
INSERT INTO bet_menus(menu_id, definition_json, bet_menu_hash, sha256, created_at_ms, description) VALUES
  ('m1', '{"id":"m1","preflop":{"allin":true,"collapse_allin_pct_stack":40,"four_bet_to":2100,"limp":false,"open_to":250,"three_bet_to":900},"tree":{"add_allin_threshold_pm":0,"add_lines":[],"flop":{"ip":{"bet":"33%,75%,a","raise":"2.5x,a"},"oop":{"bet":"33%,75%,a","raise":"2.5x,a"}},"force_allin_threshold_pm":150,"max_raises_per_street":2,"menu_id":"m1","merging_threshold_pm":100,"remove_lines":[],"river":{"ip":{"bet":"50%,100%,a","raise":"2.5x,a"},"oop":{"bet":"50%,100%,a","raise":"2.5x,a"}},"river_donk":null,"turn":{"ip":{"bet":"66%,a","raise":"2.5x,a"},"oop":{"bet":"66%,a","raise":"2.5x,a"}},"turn_donk":null}}',
   '6318193ecfbd', 'abea959c4357d6764570c26300700bacfa5d23786461ec0678ac8f4e48c9ab50',
   CAST(strftime('%s','now') AS INTEGER) * 1000,
   'm1: flop {33%,75%}, turn {66%}, river {50%,100%}, raise 2.5x, all-in in every list; preflop 250/900/2100/all-in');
```

The `m1` menu row. `definition_json` is the **exact `oracle/menus.json` entry** of `oracle_api.md` 4.10, `{"id", "preflop", "tree"}` (descriptions live outside the entry, in the file's `notes`, so they never enter a hash; thresholds are integer permille, so the text contains no floats), stored as `CJ(entry)` with `CJ(x) = json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True)`. The entry is pure ASCII, so the text is also valid canonical JSON in the sense of section 3.5. Two hashes are stored and they have different jobs: `bet_menu_hash = H(entry)[:12]` with `H(x) = blake2b(CJ(x).encode(), digest_size=16).hexdigest()` is the **identity** every sibling spec quotes (`6318193ecfbd` for `m1`, reproduced from `oracle_api.md` 4.10, T29 there; this spec recomputed `H(entry) = 6318193ecfbd55c837bf544fe75aa766`, `tree_hash = a1d29410a96233972a76453499ad3a3b` and `tree_key = a248a6097f4ff3702cb90c2949653407` from the entry above and they match); `sha256` is a plain SHA-256 of the stored text, used only to detect corruption of the column. The numbers are the plan's v1 menu; `max_raises_per_street` and the preflop sizes are (TBD-spike) in their owner specs. The other menus of `oracle_api.md` 4.10 (`m1s`, `m1r`, `m1t`, and any 100bb entry) are registered by `python -m hh.db init --menus oracle/menus.json`, which inserts every entry with its recomputed hashes and refuses an entry whose recomputed hash differs from the hash recorded by `oracle_api.md`'s own registry. `solverbot_mvp.md` 2 names `m1r` at 100bb as its default build, so `game_config_menus` must list `(hunl_100bb_50_100, m1r)` before a hand can use it (AT-29). Validation of the entry shape belongs to `$defs/menus` of `oracle/protocol.schema.json` (owner: `oracle_api.md`), and PT-16 recomputes `bet_menu_hash` with the oracle's own `CJ`/`H` and asserts the database row equals the registry entry.

## 5. Entity notes

### 5.1 Players, tiers, model versions

- `players` is the identity of a participant in a particular configuration. A bot player is `(model_version_id, agent_tier, agent_config)`; the same LLM version played as Tier B with threshold `x_floor_bb = 0.3` and with `0.5` are two players, distinguished by the config hash inside `player_uid` (section 3.5). `agent_config_json` holds, for Tier B, the required keys `x_floor_bb`, `x_tolerance_mult` and `purify_min_freq` (a CHECK), plus decode temperature, equity/range-tool versions and flags.
- Tier rules enforced by constraints and AT-07: Tier C needs a `solverbot` model version and `bot_decisions.mode = 'solverbot'`; Tier B needs an `llm` version and `mode = 'table'` (the `[SOLVER]` block is normally visible; `solver_visible = 0` records the "Tier B, solver hidden" evaluation configuration of `prompt_template_v1.md` 7.5); Tier A needs an `llm` version and `mode = 'blind'` (never sees `[SOLVER]`, `solver_visible = 0`).
- **Tier A purity and the two paths.** The solver check is a Tier B event. `reasoning.override_applied` is rejected by trigger for Tier A and Tier C. An override has `override_reason` in (`ILLEGAL`, `OUT_OF_SUPPORT`, `EV_LOSS`), recorded with this precedence (`faithfulness_checks.md` section 11): the first reason that holds is stored, every other reason that also held goes to `override_json.also`. For Tier B an illegal or unparseable output (the lenient parse of the action object failed, the completion was truncated, or the id is not in `[LEGAL]`) is an `ILLEGAL` override, not a fallback (`faithfulness_checks.md` D15). A **fallback** (`fallback_applied`, reasons `unparseable`, `timeout`, `oracle_unavailable`, with `illegal` kept for Tier A only) replaces an action by a policy action and is counted separately (`fallback_rate` in `v_override_rate` and `model_evals`), so a Tier A result is never silently contaminated: Tier A keeps the fallback for illegal, unparseable or timed-out output (retry once with a new seed, then `check_or_fold`); Tier B uses it for an LLM timeout (`draw_solver_mix`); Tier B and Tier C use it for `OracleUnavailable` (`heuristic`, reason `oracle_unavailable`, pass-through of the LLM action is forbidden). A Tier A **repair** (`ACTION_MISMATCH` replaced by `pick(stated mix, k)`, `prompt_template_v1.md` 8.1) is a third path, recorded in `bot_decisions.repaired`; raw and repaired rates are both reported. The action a fallback plays is stored in `reasoning.fallback_policy` and fixed per tier in 5.3. AT-19 asserts that Tier A decisions have no `live_check` audit.
- Scripted exploitable bots (calling station, maniac, nit, over-folder) are `kind = 'scripted'` with an `archetype`; external opponents (`slumbot`, `gto_wizard`) are `kind = 'external'`. Neither gets `bot_decisions` rows (AT-06); their actions arrive with `input_channel = 'scripted'` or `'api'`.
- Humans: `human_class` is set only from a `player_classifications` row (objective pre-test, `method` e.g. `500h_vs_frozen_solverbot`, hand count TBD-spike). `export_consent = 1` is required before any of that human's hands can enter a dataset or export; revoking it sets that human's hands to `no_export` by trigger.
- `model_versions` no longer has a single training dataset: `model_train_datasets(model_version_id, dataset_id, role, weight)` records SFT, every DAgger cycle and the replay set, with `run_inputs` as the per-run view.

### 5.2 Decisions, reasoning, claims

- `bot_decisions` (one row per bot action) holds the facts of how the action was produced: tier/mode and `solver_visible`, `oracle_commit` (NOT NULL for tiers B and C), `prompt_version` (NOT NULL unless `mode = 'solverbot'`), `spot_hash` (NOT NULL) and `board_cluster_id` (NULL exactly for preflop, AT-32), `canon_perm` (the suit permutation of the row frame in which claims are verified, `faithfulness_checks.md` R10; NOT NULL for LLM tiers), the draw (`rng_algo`, `rng_deal_key`, `rng_agent_salt`, `rng_m`, `rng_u`, `rng_k`, section 3.4), `llm_token` (what the LLM chose) versus `final_token` (what was played), the parse outcome (`parse_status` summarises, `parse_code` is the first failing code of the closed enum of `prompt_template_v1.md` 8.3, `repaired`, `timed_out`), temperature, token counts, the timing split, and the `[OPPONENT]` window. A silent change of action is impossible by AT-08: `llm_token <> final_token` requires an override, a fallback or a repair.
- **`[OPPONENT]` window.** The block uses completed hands of the same session ordered by `(session_id, hand_no)`, never the surrogate `hand_id` (which is ingest order and changes after a rebuild): hands with `from <= hand_no < opp_stats_asof_hand_no`, where `from = max(1, asof - opp_window_hands)` and `opp_window_hands` is a cap (default no cap, 1,000 recommended, TBD-spike). `opp_stats_n_hands` is the `n` the prompt prints, and the exact numbers are stored in `decision_payloads.opp_stats_json`.
- `decision_payloads` holds the bulky material (zstd prompt, zstd raw model output, features and opponent-stat JSON, zstd `SolverResult`). It is what retention prunes first. The prompt is also rebuildable from state plus `prompt_version`.
- `reasoning`: `think_full` is the think block that belongs to the action finally played. **Normalisation: both think columns store the inner text only, with no `<think>` tags.** Qwen's chat template opens the think block itself, so the model never writes the opening tag and a stored tag would double it; the stored text is the think body that `parse_completion` returns from a completion of the form `think_body + "\n</think>\n\n" + json + "<|im_end|>"` (`prompt_template_v1.md` 8.2), and `render_completion` produces the same body for programmatic reasoning. The template and thinking mode that produced it are pinned by `model_versions.chat_template_sha256` and `enable_thinking`; PT-25 round-trips the native think block for the pinned values. `reasoning_kind` is `llm_think`, `template` or `none`; `llm_think` and `template` rows carry `think_full` until retention prunes it (CHECK, `text_pruned_at_ms`). Teacher-written rationales (`teacher`) are **not** stored here, because a teacher trace belongs to a sampled spot that was never played: they live in the dataset files with provenance (teacher model, prompt, date, verifier pass) in `datasets.composition_json`. When Tier B overrides the LLM (`override_applied = 1`) the original think goes to `think_original`, `think_full` is either regenerated for the final action or an "override: <reason>" marker (`think_after_override`), and `llm_action_json` keeps the rejected action; a fallback records the same way with `fallback_reason` and `fallback_policy`. An override whose draw happens to equal the LLM's own token is still an override (its reason holds). **Think layout and the verifier fields (v1.3):** `think_full` is the five-line body of `faithfulness_checks.md` 2.2 (`facts`, `read`, `mix`, `draw`, `claims`, with the `{cN|...}` wrappers kept), the JSON action object after `</think>` has only `action`, `amount` and `public_summary`, and `claims_json` stores the parsed claims line (`claims_v2`). The columns `status`, `template_id`, `display_mode`, `prompt_hash_display`, `claims_schema_version`, `live_flags_json`, `r_faithful`, `hard`, `n_est`, `n_unverifiable`, `n_uncovered`, `flags_json` and `override_json` of `reasoning`, and `prompt_hash`, `truth_blob_zstd` and `truth_blob_hash` of `decision_payloads`, store the record shapes of `faithfulness_checks.md` 12.1 exactly as that section maps them.
- `public_summary` is built from public information only; `summary_source` says whether the model or the template wrote it (`template` after a `SUMMARY_LEAK` fallback). `summary_leak_ok` is the `passed` field of `leak_filter(summary, public_state, played_action_id) -> LeakResult` of `faithfulness_checks.md` section 7 (the owner), and `leak_filter_version` records its version. A `public_summary` without a leak result is rejected by CHECK, and the view shows only summaries with `summary_leak_ok = 1`.
- `stated_mix_json` is the mix written in the think block as an **ordered JSON array of `[token, percent_int]` pairs in `[LEGAL]` order** (`[["check",45],["bet:825",55],["allin:19375",0]]`), integers summing to exactly 100 (a different sum is an `unparseable` output). The pick rule is `prompt_template_v1.md` 5: intervals `[cum_{i-1}, cum_i)` over the integer percents, the action is the first whose cumulative percent exceeds `rng_k`, zero-mass actions are never picked. `stated_action_consistent` records `final action == LEGAL[pick(stated mix, rng_k)]`; AT-25 recomputes both. For Tier A and Tier B this is a **measured rate** (`action_consistency` in `model_evals`), not a pass/fail gate, because a real LLM can pick another in-support action without any override; it is a strict invariant only for Tier C and for dataset labels (PT-11b).
- `claim_checks`: one row per programmatically verified claim. **The vocabularies belong to `faithfulness_checks.md`**: `claim_type` is one of its 14 types (`card`, `game_fact`, `hand_class`, `outs`, `equity`, `pot_odds`, `spr`, `range_pct`, `blocker`, `combo`, `solver_mix`, `solver_ev`, `chosen_action`, `opponent_stat`) plus `dangling` and `overflow` (section 5.1 and 2.3 there); `verdict` is stored **upper case** and is one of `PASS`, `FAIL`, `UNVERIFIABLE`, `EST`, `EST_UNSCORED` (section 5.2 there; the lower-case `verified` / `contradicted` mapping of its 12.1 is dropped); `code` carries the verifier's failure or flag code; new columns `src` (`prompt` or `est`), `band` (`in_tol`, `near`, `bad`), `err`, `tol_json` and `wrapper_id` (`c8`) hold the rest of a `ClaimResultRecord`. Uncovered tokens are not claim rows: they are counted in `reasoning.n_uncovered` and listed in `reasoning.flags_json`. `hh.writer` validates the vocabularies against the owner's enums and the database checks only the shape. `reasoning.n_claims/n_verified/n_contradicted/n_unverifiable/n_est` are denormalised counters (`n_verified` = `PASS` rows, `n_contradicted` = `FAIL` rows, `n_unverifiable` = `UNVERIFIABLE` rows, `n_est` = `EST` plus `EST_UNSCORED` rows) and AT-08 keeps them honest. `r_faithful` is the verifier's score of `faithfulness_checks.md` 8.1 (capped fraction with the claim-count floor and the hard-contradiction penalty), **not** `n_verified / n_claims`; `hard` is its count of hard failures.

### 5.3 Solver audit

- Rows per action: at most one `live_check` (the Tier B/C check made at decision time) and one `post_hand` (the audit shown after the hand, also usable for human actions) by partial unique index, and any number of `offline_relabel` rows (DAgger re-solves at higher accuracy): `ux_audit_key` is `(action_id, audit_kind, COALESCE(run_id, 0), audit_seq)`, `offline_relabel` requires `run_id`, and each re-solve is a **new row, never an update**, so a second cycle (or a 2x then a 4x re-solve) never collides.
- `solver_audit_actions` stores the solver mix for the actor's actual hand at the node, in `[LEGAL]` order: `freq` (the purified, renormalised `freq_used` of `oracle_api.md` 5.1) and `ev_bb` per action token. The per-combo, all-hands strategy stays in the oracle cache. Rows sum to 1, contain `checked_action` with the stored frequency and EV, and `best_ev_bb` is their maximum (AT-09, for audits with an answer).
- **Status and failure paths.** `status` says what the oracle answered: `ok` (the exact spot), `cache_nearest` (the nearest cached spot: approximate, `label_weight` NULL, never a mining or label source), `timeout` or `error` (no answer: `best_*`, `checked_*`, `draw_action`, `gate_ok` and `label_weight` are NULL and there are no mix rows). A failed check never aborts a hand and never disappears: the `live_check` row is written with its status (a live flop solve at 200bb may take tens of seconds, TBD-spike, so a timeout is an expected event, not an exception). **One outage ladder (cross-spec resolution v1.3; owner: the agent/tiers spec, see the README gap list):** Tier C follows rungs 0-3 of `solverbot_mvp.md` 6.6, rung 3 being the heuristic (check if free, else call if equity exceeds pot odds, else fold); Tier B uses the best oracle result the `oracle_api.md` 10 ladder yields (degraded results are playable) and, on `OracleUnavailable`, plays the same rung-3 heuristic **instead of the LLM action** (pass-through to the LLM is forbidden); Tier A has no oracle (retry once with a new seed, then `check_or_fold`); a human session is never blocked by the oracle. Such a decision logs a `live_check` with status `timeout` or `error`, `reasoning.fallback_applied = 1`, `fallback_policy = 'heuristic'`, `fallback_reason = 'oracle_unavailable'` (and the generated flag `reasoning.oracle_unavailable`); it is excluded from Tier B claims and gates, and `v_override_rate` reports `oracle_unavailable_rate` with every evaluation (a gate fails above 1%, TBD-spike). `v_override_rate` reports the counts per status; AT-18 applies its rule clauses to `status = 'ok'` rows only, and AT-19 requires a row for every Tier B/C decision whatever its status.
- **What is evaluated.** `checked_action` / `checked_ev_bb` / `checked_freq` describe the action under test: for a `live_check`, the agent's *proposal* (the LLM token before any override; for Tier C the solver draw; for a Tier B fallback the fallback action itself); for `post_hand` and `offline_relabel`, the action actually played. On-policy EV loss of the shipping agent therefore comes from `post_hand` audits (every decision audited), the LLM's own quality from `live_check`. For a `nearest_node` or `fallback` mapped action the audit evaluates the mapped node: `checked_action = actions.translated_token` and `ev_loss_bb` refers to that node, not to the raw size; an `inserted_live` action is evaluated at the real inserted size (the solve ran on that tree; `solver_audit.tree_hash` identifies it and `action_translations` reproduces it). A consumer that wants only clean losses filters on `actions.map_err_pot_frac` through the join.
- **Fallback actions per tier.** A fallback (`fallback_applied = 1`) plays: **Tier A**, `check_or_fold` (check if legal else fold) after one retry with a new seed (`prompt_template_v1.md` 8.1; there is no solver to draw from, and AT-19 forbids a Tier A `live_check`); **Tier B** with an LLM timeout and an answered `live_check`, the draw over its mix (`draw_action`, i.e. `pick(solver mix_pct, k)`; `fallback_policy = 'draw_solver_mix'`; `checked_action` is that token); **Tier B and Tier C** on `OracleUnavailable`, the rung-3 `heuristic` (`fallback_reason = 'oracle_unavailable'`, the `live_check` has status `timeout` or `error`). Tier C has no other fallback (its ladder rungs 0-2 are `solve_kind` values of `solverbot_mvp.md`, not fallbacks). A Tier B illegal or unparseable output is an `ILLEGAL` override, not a fallback (5.1). AT-33 checks the policy.
- **Exploitability units.** `target_exploitability_chips` is the exact absolute-chips value passed as `target_exploitability` to postflop-solver's `solve` (F7; the oracle API multiplies its pot fraction by `starting_pot`), `target_exploitability_pot_frac` is generated from it. `achieved_exploitability_chips` is what `solve`/`compute_exploitability` returned (the mean of both players' best-response gains, F7) and `achieved_exploitability` is the generated pot fraction.
- **Tolerance, support and the Tier B threshold.** `tolerance_bb = achieved_exploitability_chips / big_blind_chips` for postflop sources (AT-23 recomputes it); preflop sources add the leaf-model error per `oracle_api.md` 6. For a Tier B `live_check`, `x_threshold_bb = max(x_floor_bb, x_tolerance_mult * tolerance_bb)` with the two factors read from the player's `agent_config_json` (defaults 0.3 and 2; AT-23 recomputes it). **Support**: `in_support` is a generated column, `checked_freq > 0`, where `checked_freq` is the purified frequency. **`purify_min_freq` defaults to 0.0 (no purification)** until the spike measures how much strategy dust the Discounted-CFR averages carry, which is what `oracle_api.md` D11 does (and it keeps the veto to its two legs). A non-zero value is itself a frequency veto of that size: with `purify_min_freq = 0.02` an action the solver plays 1% of the time is "outside support" and is overridden, which contradicts the review's "no frequency veto" (item 5); it needs a justification from the spike's dust measurement. The value used is stored in `agent_config_json` and on every audit. `veto_threshold_bb` stores the oracle's `SolverResult.veto_threshold_bb = max(0.3, max(2, k) x solver_tolerance_bb)` (the Tier B veto and every eval `X` use the solve-level `solver_tolerance_bb`, never the informational `row_tolerance_bb` of `spot_schema_v1.md` 6.1); with the default agent config it equals `x_threshold_bb`.
- **Override rule (Tier B).** The LLM action is replaced by the draw-selected solver action (`draw_action` = `pick(solver mix_pct, rng_k)` on the integer grid, over the `freq_used` mix quantised by `quantise_mix`) when, in this precedence, (1) the output is illegal or unparseable (`ILLEGAL`: the lenient parse failed, truncation, or the id is not in `[LEGAL]`), (2) `in_support = 0` (`OUT_OF_SUPPORT`, support is `freq_used > 0`, no frequency veto) or (3) `ev_loss_bb > x_threshold_bb` (`EV_LOSS`). The first reason that holds is `override_reason`; the others that also hold are listed in `override_json.also`. AT-18 asserts both directions (every override has a true reason, every violating answered live check was overridden or fell back), AT-19 that every Tier B/C decision has a `live_check`.
- `label_weight` is `label_weight(achieved_exploitability pot fraction)` of `oracle_api.md` 5.1 (NULL = not emitted as a label). `kl_stated_vs_solver` is the KL of the stated mix from the solver mix for mixed-node fidelity.
- **Mining queue**: `v_mining_queue` is answered `solver_audit` rows joined to `v_trainable_hands` and anti-joined to `heldout_spots` by spot hash **and** cluster; Stage 3 orders it by `ev_loss_pos_bb` and re-solves at 2x accuracy.
- **Held-out sets have no action ids.** Per-spot results of the blueprint and off-tree sets live in the dataset files (with the spot hash); only aggregates enter `model_evals` (`eval_set`, `street`, `metric`, and `details_json` with `n_spots`, `n_clusters`, the dataset `sha256`). `solver_audit` holds results of played decisions only.
- **Translation trace.** `action_translations` (one row per translated non-blind action) and `blobs` (the content-addressed float32[1326] reach and factor vectors) store what `action_translation.md` section 15 (its cross-spec requests) asks for: `tree_hash`, `raw_path`, the mapping bracket and its draw, `session_kind`, the offline `quant_bits` and `prune_below`, the exploitability fields and the blob references. Together with `solver_audit.tree_hash` they make the label of an inserted live state auditable and reproducible from the log (shared decision 2, insertion of the real size and re-solve from the real pot). Blobs are retained as long as the decision payloads they serve (section 10).

### 5.4 Duplicate pairs

- A `duplicate_matches` row groups pairs for one comparison (`match_uid`; `player_x_id` is the player whose result is reported, `player_y_id` the comparison). `duplicate_pairs` links two hands that share `deal_id`:
  - **`card_swap`** (the standard duplicate format): same deal, same `button_side`, and the players swap sides: `h2.player_a_id = h1.player_b_id`, `h2.player_b_id = h1.player_a_id`, `h2.button_side = h1.button_side`. Because DR1 attaches the cards to the **seat** and the button side is unchanged, the button seat has the same two cards in both hands and the other seat too, so X holds the cards Y held and vice versa: every (cards, position) combination is played once by each player and card luck cancels (the convention of `solverbot_mvp.md` 4.3 and `eval_variance.md` 1). Both players of the match must be the two players of hand 1.
  - **`replay`**: same deal, same button, same side-B player, different side A: hand 1 has X (the original, e.g. a human) on side A, hand 2 has Y (the replaying bot) on side A against the same side-B player. It is the human-duplicate contamination workaround.
  - The `hh-1.0.0` relation (the same player keeps the same side, hence the same hole cards, in both hands, and only the button moves) doubled card luck instead of cancelling it and is rejected by trigger (tested).
- Triggers validate the shared deal, the relation above, that the match's players fit the kind, and that the deal is locally generated (external deals cannot be paired), at insert and at update.
- **Sides and buttons.** In a session without duplicate-pair hands each player keeps one side for the whole session and `button_side` alternates by `hand_no` parity starting from `sessions.first_button_side` (hand 1 has the first button; an aborted hand keeps its number and its parity); in a `human_play` session the human is side A, so a replay pair can name the human as `player_x`. In duplicate sessions the producer picks `button_side` per pair; the constraints are that both legs of a pair share it (trigger) and, for `replay`, that the original is on side A. `solverbot_mvp.md` 4.3 puts X on the button in leg 1: in schema terms that is `button_side` = X's side in hand 1. (A pair-parity rule was considered and not adopted: both choices are balanced, and the sibling spec already fixes X's seat in leg 1.) AT-30 checks the session rules (sides, alternation, the human on side A); the pair rules are the triggers'.
- **Creation and completion.** The pair row is created when hand 1 starts (`begin_hand` with a pair reference; `hand2_id` NULL, `status = 'open'`), `hand2_id` is set when hand 2 starts, and the status becomes `complete` when hand 2 completes. A pair containing an aborted hand, or a pair that exceeds `pair_open_timeout_days` (30, TBD-spike), becomes `void` with a `void_reason`; a bot crash or timeout in an eval session voids the pair, recovery voids the pairs of hands it aborts (section 8.4), and the report must show the void rate (`v_pair_status`) and fail the gate when it exceeds a threshold (TBD-spike). Voiding releases the disclosure hold.
- **Withholding consequence, stated plainly.** While a pair is `open`, every reasoning field of both hands is withheld (`v_hand_hold`). For blocked human duplicate (leg 2 played days later) that means the bot's reasoning for leg 1 stays hidden until leg 2 is finished. The minimum gap between legs is an eval-protocol rule (`eval_variance.md`, `solverbot_mvp.md` UI section), not a schema constraint. A blocked leg 2 runs in a new session with `continue_from_session_id` and `shared_deals = 1`.
- **Result view.** `v_duplicate_pair_results.x_net_chips` is X's own total: for `card_swap`, X's net in hand 1 plus X's net in hand 2, choosing `net_a` or `net_b` by which side X occupied; for `replay`, X's net in hand 1 minus Y's net in hand 2. Swapping `player_x_id` and `player_y_id` negates `x_net_chips` for `card_swap` (tested). `x_allin_ev_chips` is the same with `allin_ev_net_a` substituted where present. Variance-reduced estimates (AIVAT-style) are computed by `eval/variance.py` from these rows.

### 5.5 Spot identity, clusters, held-out blocklist, dataset spots

- `spot_hash` (decision identity, owner `spot_schema_v1.md` 5.4: `H("spot1", [depth, menu, range source, seat, history, joint canonical board])`, which includes the hero hand) and `board_cluster_id` (= `ids.flop_class` of `spot_schema_v1.md` 4.2, which `eval_variance.md` 2.3 `cluster_id` equals; the cluster of a turn or river spot is its flop's; **NULL for preflop**) are computed by **one function** that mining, held-out freezing and the dataset builders all call, so the blocklist cannot silently miss. Tests: suit-permuted spots hash equal and different menus hash different (`spot_schema_v1.md` T4; PT-16 re-runs it against logged decisions).
- `heldout_spots` mirrors `splits/blocklist_v1.jsonl` of `spot_schema_v1.md` 11.4 entry for entry (cross-spec resolution v1.3): each row is one entry `(kind, value, set_name)` with `kind` in `flop_class`, `spot_hash`, `node_hash`, `board_hash`, `board_set_hash`. A `flop_class` entry blocks the whole class (the board-grouped split the plan requires, postflop only: a DAgger spot on the same flop but a different line is blocked) and its `set_name` is `test` or `val`; the four hash kinds block that identity only and their `set_name` is the split name of the held-out row (including the frozen `regression5k` suite of `eval_variance.md`, drawn from `val` classes). There are no hash entries for `PRE` rows and no preflop cluster. The generated columns `board_cluster_id` (the `flop_class` value) and `spot_hash` (the `spot_hash` value) keep the join forms used by mining and AT-12; node, board and board-set entries are enforced by the dataset builders through the file (`spot_schema_v1.md` 11.4 enforcement points). Mining and dataset builds block on any of them.
- `bot_decisions` and `solver_audit` carry both ids, so a spot that exists only as a `post_hand` or `offline_relabel` audit is checked. `dataset_spots(dataset_id, spot_hash, board_cluster_id, source_action_id)` lists **every** spot of a dataset including synthetic solver-generated ones (which have no action and so no `dataset_sources` row); the dataset builder writes it from the dataset manifest and PT-16 compares the two. AT-12 checks logged sources and `dataset_spots` against `v_trainable_hands` and the blocklist.

## 6. Views and the materialised facts rebuild

```sql
-- ---------------------------------------------------------------- views (read-only; safe to drop and recreate)

-- last bettor/raiser per street, per hand
CREATE VIEW v_street_aggressor AS
SELECT hand_id,
       MAX(CASE WHEN street = 'preflop' THEN actor_side END) AS pf_aggr_side,
       MAX(CASE WHEN street = 'flop'    THEN actor_side END) AS flop_aggr_side,
       MAX(CASE WHEN street = 'turn'    THEN actor_side END) AS turn_aggr_side
FROM (SELECT hand_id, street, actor_side,
             ROW_NUMBER() OVER (PARTITION BY hand_id, street ORDER BY seq DESC) AS rn
      FROM actions WHERE kind IN ('bet','raise'))
WHERE rn = 1
GROUP BY hand_id;

-- stat facts, computed from hands + actions only (facts_version 'f1').  One row per (hand, side).
CREATE VIEW v_player_hand_facts_src AS
WITH hp AS (
  SELECT h.hand_id, 'A' AS side, h.player_a_id AS player_id, (h.button_side = 'A') AS is_button,
         h.board_dealt, h.terminal, h.status, h.net_a AS net FROM hands h WHERE h.status = 'complete'
  UNION ALL
  SELECT h.hand_id, 'B', h.player_b_id, (h.button_side = 'B'),
         h.board_dealt, h.terminal, h.status, h.net_b FROM hands h WHERE h.status = 'complete'
)
SELECT hp.hand_id, hp.side, hp.player_id, hp.is_button,
  -- VPIP: voluntarily put chips in preflop (call/bet/raise; blind posts and the BB option check excluded)
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'preflop' AND a.kind IN ('call','bet','raise'))                    AS vpip,
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'preflop' AND a.kind IN ('bet','raise'))                           AS pfr,
  -- 3-bet: acted preflop facing exactly one voluntary raise (the blind is the first bet, so the open is the 2-bet)
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'preflop' AND a.aggr_level_before = 1)                             AS threebet_opp,
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'preflop' AND a.aggr_level_before = 1 AND a.kind = 'raise')        AS threebet,
  -- fold to 3-bet: acted preflop facing two voluntary raises
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'preflop' AND a.aggr_level_before = 2)                             AS f3b_opp,
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'preflop' AND a.aggr_level_before = 2 AND a.kind = 'fold')         AS f3b,
  -- c-bet: preflop last raiser, first voluntary action on the flop with no bet in front of it
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'flop' AND a.aggr_level_before = 0 AND ag.pf_aggr_side = hp.side)  AS cbet_opp,
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'flop' AND a.aggr_level_before = 0 AND a.kind = 'bet'
          AND ag.pf_aggr_side = hp.side)                                                    AS cbet,
  -- fold to c-bet: faced the first flop bet, made by the preflop last raiser
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'flop' AND a.aggr_level_before = 1
          AND ag.pf_aggr_side IS NOT NULL AND ag.pf_aggr_side <> hp.side)                   AS ftcb_opp,
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'flop' AND a.aggr_level_before = 1 AND a.kind = 'fold'
          AND ag.pf_aggr_side IS NOT NULL AND ag.pf_aggr_side <> hp.side)                   AS ftcb,
  -- fold to turn barrel: faced the first turn bet from the player who was last aggressor on the flop
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'turn' AND a.aggr_level_before = 1
          AND ag.flop_aggr_side IS NOT NULL AND ag.flop_aggr_side <> hp.side)               AS ftb_turn_opp,
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'turn' AND a.aggr_level_before = 1 AND a.kind = 'fold'
          AND ag.flop_aggr_side IS NOT NULL AND ag.flop_aggr_side <> hp.side)               AS ftb_turn,
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'river' AND a.aggr_level_before = 1
          AND ag.turn_aggr_side IS NOT NULL AND ag.turn_aggr_side <> hp.side)               AS ftb_river_opp,
  EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id AND a.actor_side = hp.side
          AND a.street = 'river' AND a.aggr_level_before = 1 AND a.kind = 'fold'
          AND ag.turn_aggr_side IS NOT NULL AND ag.turn_aggr_side <> hp.side)               AS ftb_river,
  -- WTSD: saw the flop (did not fold preflop) / went to showdown; WSD: won chips at showdown (a chop has net 0: not a win)
  (hp.board_dealt >= 3 AND NOT EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = hp.hand_id
          AND a.actor_side = hp.side AND a.street = 'preflop' AND a.kind = 'fold'))         AS wtsd_opp,
  (hp.board_dealt >= 3 AND hp.terminal = 'showdown')                                        AS wtsd,
  (hp.terminal = 'showdown' AND hp.net > 0)                                                 AS wsd,
  hp.net AS net_chips,
  'f1' AS facts_version
FROM hp LEFT JOIN v_street_aggressor ag ON ag.hand_id = hp.hand_id;

-- rebuild statement (idempotent, per hand or for all): the stats are a pure function of hands + actions. The column list is
-- hh.facts.COLUMNS, one Python list that generates this statement, the AT-11 text and the table DDL check, so a migration that adds a column
-- to one side fails loudly instead of misaligning data:
--   hh.facts.COLUMNS = hand_id, side, player_id, is_button, vpip, pfr, threebet_opp, threebet, f3b_opp, f3b, cbet_opp, cbet, ftcb_opp, ftcb,
--                      ftb_turn_opp, ftb_turn, ftb_river_opp, ftb_river, wtsd_opp, wtsd, wsd, net_chips, facts_version
-- INSERT OR REPLACE INTO player_hand_facts (<COLUMNS>) SELECT <COLUMNS> FROM v_player_hand_facts_src WHERE hand_id = :hand_id;

CREATE VIEW v_player_stats AS            -- lifetime stats per player (all sessions)
SELECT player_id,
  COUNT(*)                             AS hands,
  SUM(vpip)                            AS vpip_n,     COUNT(*)           AS vpip_opp,
  SUM(pfr)                             AS pfr_n,      COUNT(*)           AS pfr_opp,
  SUM(threebet)                        AS threebet_n, SUM(threebet_opp)  AS threebet_opp,
  SUM(f3b)                             AS f3b_n,      SUM(f3b_opp)       AS f3b_opp,
  SUM(cbet)                            AS cbet_n,     SUM(cbet_opp)      AS cbet_opp,
  SUM(ftcb)                            AS ftcb_n,     SUM(ftcb_opp)      AS ftcb_opp,
  SUM(ftb_turn)                        AS ftb_turn_n, SUM(ftb_turn_opp)  AS ftb_turn_opp,
  SUM(ftb_river)                       AS ftb_river_n,SUM(ftb_river_opp) AS ftb_river_opp,
  SUM(wtsd)                            AS wtsd_n,     SUM(wtsd_opp)      AS wtsd_opp,
  SUM(wsd)                             AS wsd_n,      SUM(wtsd)          AS wsd_opp,
  100.0 * SUM(vpip) / COUNT(*)                          AS vpip_pct,
  100.0 * SUM(pfr)  / COUNT(*)                          AS pfr_pct,
  100.0 * SUM(threebet)  / NULLIF(SUM(threebet_opp), 0) AS threebet_pct,
  100.0 * SUM(f3b)       / NULLIF(SUM(f3b_opp), 0)      AS f3b_pct,
  100.0 * SUM(cbet)      / NULLIF(SUM(cbet_opp), 0)     AS cbet_pct,
  100.0 * SUM(ftcb)      / NULLIF(SUM(ftcb_opp), 0)     AS ftcb_pct,
  100.0 * SUM(ftb_turn)  / NULLIF(SUM(ftb_turn_opp), 0) AS ftb_turn_pct,
  100.0 * SUM(ftb_river) / NULLIF(SUM(ftb_river_opp),0) AS ftb_river_pct,
  100.0 * SUM(wtsd)      / NULLIF(SUM(wtsd_opp), 0)     AS wtsd_pct,
  100.0 * SUM(wsd)       / NULLIF(SUM(wtsd), 0)         AS wsd_pct
FROM player_hand_facts GROUP BY player_id;

CREATE VIEW v_session_player_stats AS    -- same columns as v_player_stats (a superset check is PT-08), per session
SELECT h.session_id, f.player_id,
  COUNT(*)                             AS hands,
  SUM(f.vpip)                          AS vpip_n,     COUNT(*)           AS vpip_opp,
  SUM(f.pfr)                           AS pfr_n,      COUNT(*)           AS pfr_opp,
  SUM(f.threebet)                      AS threebet_n, SUM(f.threebet_opp)  AS threebet_opp,
  SUM(f.f3b)                           AS f3b_n,      SUM(f.f3b_opp)       AS f3b_opp,
  SUM(f.cbet)                          AS cbet_n,     SUM(f.cbet_opp)      AS cbet_opp,
  SUM(f.ftcb)                          AS ftcb_n,     SUM(f.ftcb_opp)      AS ftcb_opp,
  SUM(f.ftb_turn)                      AS ftb_turn_n, SUM(f.ftb_turn_opp)  AS ftb_turn_opp,
  SUM(f.ftb_river)                     AS ftb_river_n,SUM(f.ftb_river_opp) AS ftb_river_opp,
  SUM(f.wtsd)                          AS wtsd_n,     SUM(f.wtsd_opp)      AS wtsd_opp,
  SUM(f.wsd)                           AS wsd_n,      SUM(f.wtsd)          AS wsd_opp,
  100.0 * SUM(f.vpip) / COUNT(*)                          AS vpip_pct,
  100.0 * SUM(f.pfr)  / COUNT(*)                          AS pfr_pct,
  100.0 * SUM(f.threebet)  / NULLIF(SUM(f.threebet_opp), 0) AS threebet_pct,
  100.0 * SUM(f.f3b)       / NULLIF(SUM(f.f3b_opp), 0)      AS f3b_pct,
  100.0 * SUM(f.cbet)      / NULLIF(SUM(f.cbet_opp), 0)     AS cbet_pct,
  100.0 * SUM(f.ftcb)      / NULLIF(SUM(f.ftcb_opp), 0)     AS ftcb_pct,
  100.0 * SUM(f.ftb_turn)  / NULLIF(SUM(f.ftb_turn_opp), 0) AS ftb_turn_pct,
  100.0 * SUM(f.ftb_river) / NULLIF(SUM(f.ftb_river_opp),0) AS ftb_river_pct,
  100.0 * SUM(f.wtsd)      / NULLIF(SUM(f.wtsd_opp), 0)     AS wtsd_pct,
  100.0 * SUM(f.wsd)       / NULLIF(SUM(f.wtsd), 0)         AS wsd_pct
FROM player_hand_facts f JOIN hands h ON h.hand_id = f.hand_id
GROUP BY h.session_id, f.player_id;

-- Canonical as-of query for the [OPPONENT] block (parameters :player_id, :session_id, :before_hand_no, :from_hand_no).
-- Ordered by (session_id, hand_no), never by the ingest-order surrogate hand_id, so it is reproducible after a
-- rebuild from the archive.  :from_hand_no = max(1, :before_hand_no - opp_window_hands) (TBD-spike cap; default no cap).
-- The plan walks ix_hands_session over the window, then probes player_hand_facts by its primary key prefix:
--   SELECT COUNT(*) hands, SUM(f.vpip) vpip_n, SUM(f.pfr) pfr_n, SUM(f.cbet) cbet_n, SUM(f.cbet_opp) cbet_opp,
--          SUM(f.ftcb) ftcb_n, SUM(f.ftcb_opp) ftcb_opp, SUM(f.ftb_turn) ftb_turn_n, SUM(f.ftb_turn_opp) ftb_turn_opp,
--          SUM(f.wtsd) wtsd_n, SUM(f.wtsd_opp) wtsd_opp
--   FROM hands h JOIN player_hand_facts f ON f.hand_id = h.hand_id AND f.player_id = :player_id
--   WHERE h.session_id = :session_id AND h.hand_no >= :from_hand_no AND h.hand_no < :before_hand_no;

-- results -------------------------------------------------------------------
CREATE VIEW v_hand_results AS             -- one row per (hand, side), chips and bb
SELECT h.hand_id, h.session_id, 'A' AS side, h.player_a_id AS player_id, h.net_a AS net_chips,
       1.0 * h.net_a / g.big_blind AS net_bb,
       h.allin_ev_net_a / g.big_blind AS allin_ev_net_bb, h.data_use
FROM hands h JOIN game_configs g USING (game_config_id) WHERE h.status = 'complete'
UNION ALL
SELECT h.hand_id, h.session_id, 'B', h.player_b_id, h.net_b, 1.0 * h.net_b / g.big_blind,
       -h.allin_ev_net_a / g.big_blind, h.data_use
FROM hands h JOIN game_configs g USING (game_config_id) WHERE h.status = 'complete';

CREATE VIEW v_session_results AS          -- raw and all-in-EV-adjusted bb/100 (CIs come from eval/variance.py)
SELECT session_id, player_id, COUNT(*) AS hands, SUM(net_bb) AS net_bb,
       100.0 * SUM(net_bb) / COUNT(*) AS bb_per_100_raw,
       100.0 * SUM(COALESCE(allin_ev_net_bb, net_bb)) / COUNT(*) AS bb_per_100_allin_ev
FROM v_hand_results GROUP BY session_id, player_id;

CREATE VIEW v_trainable_hands AS          -- the only hands a dataset build may read
SELECT h.* FROM hands h
WHERE h.status = 'complete' AND h.data_use = 'train_ok'
  AND NOT EXISTS (SELECT 1 FROM players p WHERE p.player_id IN (h.player_a_id, h.player_b_id)
                  AND (p.kind = 'external' OR (p.kind = 'human' AND p.export_consent = 0)));

-- duplicate results ---------------------------------------------------------
-- x_net_chips is player_x's own result: card_swap = X's net in hand1 + X's net in hand2 (cards and button stay with the
-- side, so card luck cancels); replay = X's net in hand1 minus Y's net in hand2 (Y replays X's cards and seat).
CREATE VIEW v_duplicate_pair_results AS
WITH leg AS (
  SELECT p.pair_id, m.player_x_id AS x,
         h1.player_a_id AS a1, h2.player_a_id AS a2,
         h1.net_a AS n1a, h1.net_b AS n1b, h2.net_a AS n2a, h2.net_b AS n2b,
         COALESCE(h1.allin_ev_net_a, h1.net_a) AS e1a, COALESCE(h2.allin_ev_net_a, h2.net_a) AS e2a
  FROM duplicate_pairs p
  JOIN duplicate_matches m ON m.match_id = p.match_id
  JOIN hands h1 ON h1.hand_id = p.hand1_id
  JOIN hands h2 ON h2.hand_id = p.hand2_id
  WHERE p.status = 'complete' AND h1.status = 'complete' AND h2.status = 'complete')
SELECT p.pair_id, p.match_id, p.pair_no, p.pair_kind, p.deal_id, p.status,
       CASE p.pair_kind
         WHEN 'card_swap' THEN (CASE WHEN l.a1 = l.x THEN l.n1a ELSE l.n1b END) + (CASE WHEN l.a2 = l.x THEN l.n2a ELSE l.n2b END)
         WHEN 'replay'    THEN l.n1a - l.n2a
       END AS x_net_chips,
       CASE p.pair_kind
         WHEN 'card_swap' THEN (CASE WHEN l.a1 = l.x THEN l.e1a ELSE -l.e1a END) + (CASE WHEN l.a2 = l.x THEN l.e2a ELSE -l.e2a END)
         WHEN 'replay'    THEN l.e1a - l.e2a
       END AS x_allin_ev_chips
FROM duplicate_pairs p JOIN leg l ON l.pair_id = p.pair_id;

CREATE VIEW v_pair_status AS              -- void-rate report per match (a gate reports it and fails above a threshold, TBD-spike)
SELECT m.match_id, m.match_uid, COUNT(*) AS pairs,
       SUM(p.status = 'complete') AS complete, SUM(p.status = 'void') AS void, SUM(p.status = 'open') AS open,
       1.0 * SUM(p.status = 'void') / COUNT(*) AS void_rate
FROM duplicate_matches m JOIN duplicate_pairs p ON p.match_id = m.match_id GROUP BY m.match_id;

-- disclosure policy as views (the UI and every exporter read reasoning, audits and claims only through these) ---------
-- v_hand_hold: hands held back because they sit in an OPEN duplicate pair. A void or complete pair releases the hold.
CREATE VIEW v_hand_hold AS
SELECT p.hand1_id AS hand_id FROM duplicate_pairs p WHERE p.status = 'open'
UNION
SELECT p.hand2_id FROM duplicate_pairs p WHERE p.status = 'open' AND p.hand2_id IS NOT NULL;

--  public_summary: visible live when the session is not 'none', the leak filter passed (summary_leak_ok = 1) and the
--  hand is not held.  think_full: visible when not held and (a) the session is 'coach' (policy <> 'never'), or
--  (b) the session is 'after_hand' or 'duplicate_hold', policy = 'after_showdown', the hand is complete, reached
--  showdown and that actor's cards were shown (engine hands always show both at showdown, rule SD1).
--  'live_summary' sessions never reveal think_full.
CREATE VIEW v_reasoning_visible AS
SELECT r.action_id, a.hand_id, h.session_id, s.disclosure_mode,
       CASE WHEN s.disclosure_mode <> 'none' AND hh.hand_id IS NULL AND r.summary_leak_ok = 1
            THEN r.public_summary END AS public_summary,
       CASE WHEN r.release_policy <> 'never' AND hh.hand_id IS NULL AND (
                 s.disclosure_mode = 'coach'
              OR (s.disclosure_mode IN ('after_hand','duplicate_hold') AND r.release_policy = 'after_showdown'
                  AND h.status = 'complete' AND h.terminal = 'showdown'
                  AND ((a.actor_side = 'A' AND h.shown_a = 1) OR (a.actor_side = 'B' AND h.shown_b = 1))))
            THEN r.think_full END AS think_full
FROM reasoning r
JOIN actions a ON a.action_id = r.action_id
JOIN hands h ON h.hand_id = a.hand_id
JOIN sessions s ON s.session_id = h.session_id
LEFT JOIN v_hand_hold hh ON hh.hand_id = h.hand_id;

-- Hole cards by side.  Internal: the UI never reads it (PT-17), v_ui_hands exposes only what the disclosure policy allows.
CREATE VIEW v_hand_holes AS
SELECT h.hand_id, d.hole_bb, d.hole_btn,
       CASE h.button_side WHEN 'A' THEN d.hole_btn ELSE d.hole_bb  END AS hole_a,
       CASE h.button_side WHEN 'A' THEN d.hole_bb  ELSE d.hole_btn END AS hole_b
FROM hands h JOIN deals d ON d.deal_id = h.deal_id;

-- UI read surface.  The UI's connection may SELECT only from v_ui_* and v_reasoning_visible (PT-17).
-- board / board_dealt are the cards the engine has dealt so far (deal_street keeps them current during a live hand).
CREATE VIEW v_ui_hands AS
SELECT h.hand_id, h.session_id, h.hand_no, h.status, h.button_side, h.board_dealt, h.board, h.terminal,
       h.start_stack_a, h.start_stack_b, h.player_a_id, h.player_b_id,
       CASE WHEN pa.kind = 'human' THEN ho.hole_a WHEN pb.kind = 'human' THEN ho.hole_b END AS human_hole,
       CASE WHEN h.status = 'complete' AND hd.hand_id IS NULL THEN
         CASE WHEN pa.kind <> 'human' AND h.shown_a = 1 THEN ho.hole_a
              WHEN pb.kind <> 'human' AND h.shown_b = 1 THEN ho.hole_b END END AS opponent_hole_shown,
       CASE WHEN h.status = 'complete' THEN h.net_a END AS net_a,
       CASE WHEN h.status = 'complete' THEN h.net_b END AS net_b
FROM hands h
JOIN v_hand_holes ho ON ho.hand_id = h.hand_id
JOIN players pa ON pa.player_id = h.player_a_id
JOIN players pb ON pb.player_id = h.player_b_id
LEFT JOIN v_hand_hold hd ON hd.hand_id = h.hand_id;

CREATE VIEW v_ui_actions AS
SELECT a.action_id, a.hand_id, a.seq, a.street, a.actor_side, a.kind, a.is_all_in, a.amount_to, a.chips_added,
       a.pot_before, a.stack_before, a.to_call_before, a.t_request_ms, a.t_action_ms, a.latency_ms
FROM actions a;

CREATE VIEW v_ui_audit AS                 -- post-hand solver audit: own actions always, bot actions only with think_full
SELECT sa.audit_id, sa.action_id, a.hand_id, sa.audit_kind, sa.best_action, sa.checked_action, sa.ev_loss_bb,
       sa.achieved_exploitability, x.legal_order, x.token, x.freq, x.ev_bb
FROM solver_audit sa
JOIN actions a ON a.action_id = sa.action_id
JOIN hands h ON h.hand_id = a.hand_id
JOIN players p ON p.player_id = a.actor_player_id
JOIN solver_audit_actions x ON x.audit_id = sa.audit_id
LEFT JOIN v_hand_hold hh ON hh.hand_id = h.hand_id
WHERE h.status = 'complete' AND hh.hand_id IS NULL AND sa.audit_kind IN ('post_hand','live_check')
  AND (p.kind = 'human'
       OR EXISTS (SELECT 1 FROM v_reasoning_visible v WHERE v.action_id = sa.action_id AND v.think_full IS NOT NULL));

CREATE VIEW v_ui_claims AS                -- claim text names the bot's hand: same gate as think_full
SELECT c.action_id, c.idx, c.claim_type, c.claim_text, c.verdict
FROM claim_checks c
JOIN v_reasoning_visible v ON v.action_id = c.action_id AND v.think_full IS NOT NULL;

CREATE VIEW v_ui_faith AS                 -- verification chips and display flags of faithfulness_checks.md 10 and 12.1: the same gate as think_full (v_reasoning_visible); the endpoint reads views only (PT-17)
SELECT r.action_id, a.hand_id, r.status, r.template_id, r.display_mode, r.claims_schema_version, r.live_flags_json, r.r_faithful, r.hard,
       r.n_claims, r.n_verified, r.n_contradicted, r.n_unverifiable, r.n_est, r.n_uncovered, r.flags_json,
       c.idx, c.wrapper_id, c.claim_type, c.src, c.verdict, c.code, c.band, c.claim_text, c.claimed_value, c.tool_value, c.err, c.tol_json
FROM reasoning r
JOIN actions a ON a.action_id = r.action_id
JOIN v_reasoning_visible v ON v.action_id = r.action_id AND v.think_full IS NOT NULL
LEFT JOIN claim_checks c ON c.action_id = r.action_id;

CREATE VIEW v_hand_resumable AS           -- in-progress hands a producer may re-lease with Writer.resume_hand (section 8.4): the lease is still young at the writer's clock; the writer re-checks seq continuity
SELECT h.hand_id, h.hand_uid, h.producer_id, h.heartbeat_ms,
       (SELECT COUNT(*) FROM actions a WHERE a.hand_id = h.hand_id) AS n_actions,
       (SELECT MAX(a.seq) FROM actions a WHERE a.hand_id = h.hand_id) AS last_seq
FROM hands h WHERE h.status = 'in_progress';

-- evaluation helpers --------------------------------------------------------
-- Every EV-loss view is scoped to the run that PLAYED the decisions (play_run_id = sessions.run_id), and counts only audits with status 'ok';
-- the run that produced the audit is audit_run.  The three gated held-out sets (blueprint, on_policy, off_tree) are scored by hh.metrics.ev_loss /
-- eval/ev_loss.py: 'on_policy' = these views for the arena run that played the frozen spots, 'blueprint' and 'off_tree' come from dataset files (section 6).
CREATE VIEW v_decision_ev_loss AS         -- per-decision averages (bb/decision)
SELECT s.run_id AS play_run_id, bd.model_version_id, bd.tier, bd.mode, a.street, sa.audit_kind, COALESCE(sa.run_id, 0) AS audit_run,
       COUNT(*) AS n, AVG(sa.ev_loss_pos_bb) AS ev_loss_bb_per_decision,
       AVG(sa.achieved_exploitability) AS mean_exploitability
FROM solver_audit sa
JOIN actions a ON a.action_id = sa.action_id
JOIN bot_decisions bd ON bd.action_id = sa.action_id
JOIN hands h ON h.hand_id = a.hand_id
JOIN sessions s ON s.session_id = h.session_id
WHERE h.status = 'complete' AND sa.status = 'ok'
GROUP BY s.run_id, bd.model_version_id, bd.tier, bd.mode, a.street, sa.audit_kind, COALESCE(sa.run_id, 0);

CREATE VIEW v_hand_ev_loss AS             -- summed EV loss per hand, model, tier, street and audit run
SELECT a.hand_id, s.run_id AS play_run_id, bd.model_version_id, bd.tier, a.street, sa.audit_kind, COALESCE(sa.run_id, 0) AS audit_run,
       SUM(sa.ev_loss_pos_bb) AS loss_bb, COUNT(*) AS n_audited
FROM solver_audit sa
JOIN actions a ON a.action_id = sa.action_id
JOIN bot_decisions bd ON bd.action_id = sa.action_id
JOIN hands h ON h.hand_id = a.hand_id
JOIN sessions s ON s.session_id = h.session_id
WHERE h.status = 'complete' AND sa.status = 'ok'
GROUP BY a.hand_id, s.run_id, bd.model_version_id, bd.tier, a.street, sa.audit_kind, COALESCE(sa.run_id, 0);

-- bb/100 = 100 * (sum of per-hand loss) / (number of hands the model played IN THAT RUN, including hands with no loss).
-- Coverage is measured against the decisions of the same (play run, model, tier, street); the number is valid only where audit_coverage is 1.0
-- for the audit kind and audit run (post_hand audits of every decision of the run).
CREATE VIEW v_ev_loss_bb100 AS
WITH played AS (
  SELECT s.run_id AS play_run_id, bd.model_version_id, bd.tier, a.street, COUNT(DISTINCT a.hand_id) AS hands, COUNT(*) AS decisions
  FROM bot_decisions bd JOIN actions a ON a.action_id = bd.action_id JOIN hands h ON h.hand_id = a.hand_id
  JOIN sessions s ON s.session_id = h.session_id
  WHERE h.status = 'complete' GROUP BY s.run_id, bd.model_version_id, bd.tier, a.street),
 hands_all AS (
  SELECT s.run_id AS play_run_id, bd.model_version_id, bd.tier, COUNT(DISTINCT a.hand_id) AS hands
  FROM bot_decisions bd JOIN actions a ON a.action_id = bd.action_id JOIN hands h ON h.hand_id = a.hand_id
  JOIN sessions s ON s.session_id = h.session_id
  WHERE h.status = 'complete' GROUP BY s.run_id, bd.model_version_id, bd.tier),
 loss AS (
  SELECT play_run_id, model_version_id, tier, street, audit_kind, audit_run, SUM(loss_bb) AS loss_bb, SUM(n_audited) AS n_audited
  FROM v_hand_ev_loss GROUP BY play_run_id, model_version_id, tier, street, audit_kind, audit_run)
SELECT l.play_run_id, l.model_version_id, l.tier, l.street, l.audit_kind, l.audit_run, p.decisions, l.n_audited,
       1.0 * l.n_audited / p.decisions                  AS audit_coverage,
       l.loss_bb / l.n_audited                          AS bb_per_decision,
       100.0 * l.loss_bb / ha.hands                     AS bb_per_100_hands
FROM loss l
JOIN played p ON p.play_run_id = l.play_run_id AND p.model_version_id = l.model_version_id AND p.tier = l.tier AND p.street = l.street
JOIN hands_all ha ON ha.play_run_id = l.play_run_id AND ha.model_version_id = l.model_version_id AND ha.tier = l.tier;

CREATE VIEW v_override_rate AS            -- per play run, model and tier; solver-check failures are counted, never hidden
SELECT s.run_id AS play_run_id, bd.model_version_id, bd.tier, COUNT(*) AS decisions,
       COALESCE(SUM(r.override_applied), 0) AS overrides,
       1.0 * COALESCE(SUM(r.override_applied), 0) / COUNT(*) AS override_rate,
       COALESCE(SUM(r.fallback_applied), 0) AS fallbacks,
       1.0 * COALESCE(SUM(r.fallback_applied), 0) / COUNT(*) AS fallback_rate,
       COALESCE(SUM(r.oracle_unavailable), 0) AS oracle_unavailable,
       1.0 * COALESCE(SUM(r.oracle_unavailable), 0) / COUNT(*) AS oracle_unavailable_rate,
       SUM(bd.repaired) AS repaired, SUM(bd.timed_out) AS llm_timeouts,
       COALESCE(SUM(lc.status = 'timeout'), 0) AS check_timeouts, COALESCE(SUM(lc.status = 'error'), 0) AS check_errors,
       COALESCE(SUM(lc.status = 'cache_nearest'), 0) AS check_cache_nearest,
       SUM(r.action_id IS NULL) AS missing_reasoning_rows
FROM bot_decisions bd
JOIN actions a ON a.action_id = bd.action_id
JOIN hands h ON h.hand_id = a.hand_id
JOIN sessions s ON s.session_id = h.session_id
LEFT JOIN reasoning r ON r.action_id = bd.action_id
LEFT JOIN solver_audit lc ON lc.action_id = bd.action_id AND lc.audit_kind = 'live_check'
GROUP BY s.run_id, bd.model_version_id, bd.tier;

CREATE VIEW v_mining_queue AS             -- Stage 3 candidates: trainable hands only, answered audits only, never a held-out spot or cluster
SELECT sa.audit_id, sa.action_id, sa.audit_kind, sa.spot_hash, sa.board_cluster_id, a.street,
       bd.model_version_id, sa.ev_loss_pos_bb
FROM solver_audit sa
JOIN actions a ON a.action_id = sa.action_id
JOIN v_trainable_hands h ON h.hand_id = a.hand_id
LEFT JOIN bot_decisions bd ON bd.action_id = a.action_id
WHERE sa.audit_kind IN ('live_check','post_hand') AND sa.status = 'ok'
  AND NOT EXISTS (SELECT 1 FROM heldout_spots hs
                  WHERE hs.spot_hash = sa.spot_hash
                     OR (hs.spot_hash IS NULL AND hs.board_cluster_id = sa.board_cluster_id));

CREATE VIEW v_latest_evals AS             -- 'latest' = the row of the most recently started run (created_at_ms when the eval has no run) per model, kind, set, tier, street, metric, opponent and estimator
SELECT eval_id, model_version_id, run_id, eval_kind, eval_set, tier, street, metric, opponent, value, ci_lo, ci_hi, ci_level, ci_kind,
       n, estimator, created_at_ms, details_json
FROM (SELECT e.*, ROW_NUMBER() OVER (
              PARTITION BY e.model_version_id, e.eval_kind, COALESCE(e.eval_set,''), COALESCE(e.tier,''), COALESCE(e.street,''),
                           e.metric, e.opponent, COALESCE(e.estimator,'')
              ORDER BY COALESCE(r.started_at_ms, e.created_at_ms) DESC, e.eval_id DESC) AS rn
      FROM model_evals e LEFT JOIN runs r ON r.run_id = e.run_id)
WHERE rn = 1;

-- retention (section 10): which hands and payloads are protected, and each hand's windows
CREATE VIEW v_promoted_lineage AS         -- every promoted model and its ancestors through parent_version_id
WITH RECURSIVE lin(model_version_id) AS (
  SELECT model_version_id FROM model_versions WHERE status = 'promoted'
  UNION
  SELECT m.parent_version_id FROM model_versions m JOIN lin ON m.model_version_id = lin.model_version_id
  WHERE m.parent_version_id IS NOT NULL)
SELECT model_version_id FROM lin;

CREATE VIEW v_protected_hands AS          -- kept whatever their age: in a dataset, or played in the run of a promoted model's evaluation
SELECT DISTINCT a.hand_id FROM dataset_sources ds JOIN actions a ON a.action_id = ds.action_id
UNION
SELECT h.hand_id FROM hands h JOIN sessions s ON s.session_id = h.session_id
WHERE s.run_id IN (SELECT e.run_id FROM model_evals e JOIN model_versions m ON m.model_version_id = e.model_version_id
                   WHERE e.run_id IS NOT NULL AND m.status = 'promoted');

CREATE VIEW v_protected_payload_actions AS   -- payload rows kept forever: dataset sources of the promoted lineage
SELECT ds.action_id FROM dataset_sources ds JOIN model_train_datasets t ON t.dataset_id = ds.dataset_id
WHERE t.model_version_id IN (SELECT model_version_id FROM v_promoted_lineage);

CREATE VIEW v_hand_retention AS
SELECT h.hand_id, h.ended_at_ms, s.kind AS session_kind,
       h.hand_id IN (SELECT hand_id FROM v_protected_hands) AS protected,
       CASE WHEN s.kind IN ('selfplay','dagger_play') THEN 30 ELSE 90 END AS payload_days,
       CASE WHEN s.kind IN ('selfplay','dagger_play') THEN 180 END AS text_days      -- NULL = keep the text forever (human and eval sessions)
FROM hands h JOIN sessions s ON s.session_id = h.session_id
WHERE h.status IN ('complete','aborted') AND h.ended_at_ms IS NOT NULL;

CREATE VIEW v_latency_summary AS          -- averages and maxima; percentiles are computed by eval/ from these rows
SELECT bd.model_version_id, bd.tier, a.street, COUNT(*) AS decisions,
       AVG(bd.t_total_ms) AS avg_total_ms, MAX(bd.t_total_ms) AS max_total_ms,
       AVG(bd.t_llm_ms) AS avg_llm_ms, AVG(bd.t_solve_ms) AS avg_solve_ms, AVG(bd.t_features_ms) AS avg_features_ms
FROM bot_decisions bd JOIN actions a ON a.action_id = bd.action_id
GROUP BY bd.model_version_id, bd.tier, a.street;
```

Maintenance contract for `player_hand_facts`:

1. When a hand reaches `status = 'complete'`, the writer runs `INSERT OR REPLACE INTO player_hand_facts (<COLUMNS>) SELECT <COLUMNS> FROM v_player_hand_facts_src WHERE hand_id = :hand_id;` in the same transaction, with `<COLUMNS>` = `hh.facts.COLUMNS` (an explicit list, never `SELECT *`, so a later migration that adds a column to the table or the view fails loudly instead of misaligning data).
2. Aborted and in-progress hands have no facts rows and appear in no statistic.
3. Bumping the facts version (definition change) means: change the view, change `facts_version`, then `DELETE FROM player_hand_facts; INSERT INTO player_hand_facts (<COLUMNS>) SELECT <COLUMNS> FROM v_player_hand_facts_src;`. AT-11 fails until this is done.
4. `[OPPONENT]` uses the as-of query in the view file with `:before_hand_no` = the `hand_no` of the hand in progress, and stores the exact numbers used in `decision_payloads.opp_stats_json`. Measured on 1,000,000 facts rows (100 sessions of 5,000 hands, one player in all of them; query at hand 5,000) with the `hh-1.1.0` harness: median 0.42 ms with a 500-hand window, 0.79 ms with 1,000, 6.6 ms with no cap, versus 14.5 ms for the `hh-1.0.0` shape (all of the player's facts, ordered by the surrogate id); not re-measured for `hh-1.2.0`, where PT-13 repeats it. Uncapped cost grows with the session length, so the window cap is part of the contract; a running-totals table is the fallback if PT-13 fails on real sessions.

**EV-loss numbers per run and per set (the primary Stage 1-3 gate).** `v_decision_ev_loss`, `v_hand_ev_loss` and `v_ev_loss_bb100` are scoped by `play_run_id` (the run whose sessions played the decisions) and count only audits with `status = 'ok'`; the hand count in the bb/100 denominator and the audit coverage are taken within the same play run, audit kind and audit run, so a run that audits only some decisions shows `audit_coverage < 1` instead of silently mixing in training-time, DAgger, human and eval hands of other runs. The three gated held-out sets reach `model_evals` as follows: `on_policy` is these views over the arena run that played the frozen spots (`eval_set = 'on_policy'`, `run_id` = that run); `blueprint` and `off_tree` have no action ids (5.3), so `eval/ev_loss.py` scores them from the dataset files and writes aggregates whose `details_json` carries `n_spots`, `n_clusters` and the dataset `sha256`. `hh.metrics.ev_loss(play_run_id, audit_kind, tier) -> {street: (n, bb_per_decision, bb_per_100)}` recomputes the view numbers in Python from the raw tables; PT-27 compares the two on a corpus whose expected values were computed independently.

## 7. Statistic definitions (facts version `f1`)

All counts are per (hand, side). Heads-up, every completed hand is an opportunity for VPIP and PFR. "Opportunity" columns make every percentage reproducible and let the caller print `n` (for example "fold-to-turn-barrel 61% (n=23)").

| Stat | Numerator event | Opportunity |
|---|---|---|
| VPIP | any preflop `call`, `bet` or `raise` by the side (SB completing counts; BB option check and blind posts do not) | every completed hand |
| PFR | any preflop `bet`/`raise` | every completed hand |
| 3-bet | preflop `raise` taken at `aggr_level_before = 1` | any preflop action at level 1 |
| Fold to 3-bet | preflop `fold` at level 2 | any preflop action at level 2 |
| C-bet | flop `bet` at level 0 by the preflop last raiser | the preflop last raiser has a flop action at level 0 (OOP: first to act; IP: after a check) |
| Fold to c-bet | flop `fold` at level 1 | flop action at level 1 where the other side is the preflop last raiser |
| Fold to turn barrel | turn `fold` at level 1 | turn action at level 1 where the other side was the last aggressor on the flop |
| Fold to river barrel | river `fold` at level 1 | river action at level 1 where the other side was the last aggressor on the turn |
| WTSD | hand ends in `terminal = 'showdown'` | saw the flop: `board_dealt >= 3` and no preflop fold by the side (all-in runouts count) |
| W$SD | `net_chips > 0` at showdown (a chop has net 0: not a win, but it stays in the denominator) | the side went to showdown |

Heads-up simplifications baked into `f1`: the side facing a level-1 bet is by construction the non-bettor; "last aggressor" is the actor of the last `bet`/`raise` on that street; a side that raises a c-bet and is re-raised is not counted as a second c-bet. **Limp-raise**: the small blind limps (a `call`, level 0), the big blind raises, and the small blind re-raises at level 1, so that re-raise counts as a 3-bet opportunity and a 3-bet (consistent with preflop counting, where the blind is the first bet); the big blind then has a fold-to-3-bet opportunity at level 2. Fold-to-4-bet and 4-bet are not tracked in `f1`. `v_session_player_stats` has the same columns as `v_player_stats`. Reproducibility is tested against an independent implementation (PT-08, which includes the limp-raise corner case).

### 7.1 All-in EV, runout and tie definitions

- `all_in_runout = 1` iff at least one board card was dealt after both sides were all-in (no further betting possible); with equal stacks that means both sides committed the whole stack (AT-24 recomputes it).
- `allin_ev_net_a` is defined only when `all_in_runout = 1` (CHECK) and `allin_ev_method = 'enum_exact_v1'`: let `m = min(contrib_a, contrib_b)` (the matched amount; an uncalled excess is refunded and does not matter), `eq_A` the exact equity of side A obtained by enumerating every completion of the board from the cards unseen at the moment the last chips went in (known hole cards, known board so far, ties count 0.5); then `allin_ev_net_a = m * (2 * eq_A - 1)` chips.
- **Ownership and timing.** The enumeration is computed **inside `finish_hand`** by the pure module `hh.allin_ev`, which depends on nothing outside `hh` (`eval/variance.py` imports it, not the other way round). A complete hand with `all_in_runout = 1` and a local deal must carry the value: triggers `trg_hands_allin_ev_ins/upd` refuse it otherwise (an external hand may lack it when the service never revealed the opponent's cards, and then the views fall back to the raw net, which `eval/variance.py` reports as estimator coverage). A later backfill is therefore never needed and the facts, views and `packet_sha256` of a complete hand never change after completion. Cost: a flop or turn all-in has C(45,2) = 990 or 44 completions, instant; a preflop all-in has C(48,5) = 1,712,304 boards, which a pure-Python evaluator takes about 15 s for one matchup (measured: AA against KK, 15.5 s), so `hh.allin_ev` reads a precomputed table of equities of suit-canonical hand pairs (a data file whose SHA-256 is stored as `schema_meta.preflop_equity_table_sha256` when `python -m hh.allin_ev build-table` has built it, TBD-spike) and falls back to the enumeration, which is slow but identical, when the table is absent. Tests: the enumeration against PokerKit's evaluator (the harness evaluator agrees with `StandardHighHand` on 3,000 random showdowns) and against the 10,000-hand fixture of `solverbot_mvp.md` AT-13; PT-13's corpus includes all-in hands.
- Heads-up pots are matched (`2m`, even), so a two-way chop has no odd chip: on a tie `payout_a = payout_b = m` and `net = 0` for both. `wsd` counts `net > 0` only.

## 8. Write path and process model

### 8.1 Library, lock, API

- `hh` is a **library plus a CLI** (`python -m hh <command>`: `db init`, `ingest`, `recover`, `purge`, `export-archive`, `rebuild`, `prune`, `snapshot`, `verify-hashes`), not a daemon. Every process that mutates the database (engine, UI, self-play workers, eval, training, registry jobs) uses it.
- **Concurrency model (decided).** One database and one lock-serialised writer. Arena and self-play workers are separate processes that call the `Writer` like every other producer; there are **no per-worker shards in v1**. (`solverbot_mvp.md` 4.4 sketches one shard per worker merged by `eval.merge`; that is replaced, see 8.7.) The oracle-bound arena produces far fewer hands per second than the writer can ingest (PT-13 measures it, TBD-spike). A producer that wants a database of its own (a Colab job) writes one with the same DDL and ships it with `hh export-archive shard.db | hh ingest`: the merge is the archive round trip of PT-05, keyed by natural keys, never a copy of rows with their surrogate ids.
- **Lock.** The lock file is `data/hh.lock`. A mutating call acquires a 1-byte `msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)` lock by a poll loop every 20 ms up to `lock_timeout_s = 30` (TBD-spike), then raises `HHLockTimeout` naming the holder: while it holds the lock a process writes its `producer_id`, pid and acquisition time to `data/hh.lock.owner`. The blocking `LK_LOCK` mode is not used (it is reported to retry only about ten times at one-second intervals and then raise; not re-verified here). There is no fairness guarantee; starvation is bounded by short transactions. A holder that dies releases the lock at once (F11: a killed holder's lock was free again after 0.02 s), so there is no stale-lock rule; the owner file is informational. After the lock the call opens `BEGIN IMMEDIATE`, writes, commits and releases, so all transactions are short and logical operations spanning several statements (ingest of one hand: deletes, inserts, facts rebuild, archive append) are serialised with a clear owner and timeout message. SQLite's WAL write lock with `busy_timeout` is the safety net, not the plan.
- Write API (module `hh.writer`, class `Writer(db_path, lock_path, clock=time_ns, crash_hook=None)`; `clock` makes the abort and retention rules testable and `crash_hook(step_name)` is called between the steps of 8.6 so PT-18 can raise from each):

| Group | Functions |
|---|---|
| Live hand | `begin_hand(header, pair_ref=None) -> hand_id` (inserts hand, deal, both blind posts, heartbeat; creates the pair row for leg 1), `append_action(hand_id, action, decision=None)` (action row plus translation trace, bot decision, payload, reasoning, claims, audits in one transaction; refreshes `heartbeat_ms`), **`deal_street(hand_id, board_dealt)`** (sets `hands.board_dealt` and `board` to the first 3, 4 or 5 cards of the deal's flop, turn and river; refreshes the heartbeat; the engine calls it on every board deal, including each street of an all-in runout at the pace the UI reveals it; for an external deal the writer first fills the revealed cards into `deals`, which the update trigger allows, then calls it), `finish_hand(hand_id, result)` (steps 5-7 of 8.3, computes the all-in EV, completes the pair, builds and archives the packet, 8.6), `abort_hand(hand_id, reason)`, **`resume_hand(hand_uid, producer_id) -> hand_id`** (re-leases an `in_progress` hand whose heartbeat is younger than `abort_after_s` after checking `seq` continuity, section 8.4) |
| Post-hand | `add_audit(action_id, audit)` (a `post_hand` or `offline_relabel` solver audit with its mix rows, and optionally a `translation_audit` row), `add_claims(action_id, claims, verifier_version)` (claim rows and the counters, backfills), `set_judge_score(action_id, score)`, `mark_released(action_id, ts_ms)` (the UI reports a reveal through the writer: the UI connection is read-only), `prune(now_ms)` (retention, section 10). Each appends its late archive record (11.1) |
| Batch | `ingest_record(record)` / `hh ingest <file>`: idempotent ingest of typed archive records (section 11.1) |
| Registry and eval | `open_run`, `close_run`, `register_menu`, `register_model`, `set_model_status`, `register_player`, `open_session` (takes an optional explicit `deal_seed`, `shared_deals`, `continue_from`), `next_deal(session_uid, partition=0) -> (seed, index)`, `deal_at(seed, index)`, `record_eval` (idempotent on `ux_evals_key`), `register_metric`, `freeze_heldout`, `add_dataset`, `add_dataset_spots`, `add_dataset_sources`, `link_train_dataset`, `classify_player`, `revoke_consent`, `void_pair` |

Ordering guarantees: a call returns after its transaction commits; `append_action` for seq `n` is accepted only after seq `n-1` of the same hand (the library checks); a producer that streams a live hand and later sends the final packet is covered by 8.3. CLI additions: `export-archive` (database to typed records), `rebuild` (archive to a fresh database, recomputing `player_hand_facts` and `deal_counters`), `prune` (retention), `snapshot` (`VACUUM INTO` with integrity check and AT run), `verify-hashes` (PT-21).

### 8.2 Files and placement (closes `hh-1.0.0` question 1)

The live database, the spool, the archive and the lock live on a **local NTFS volume** under `E:\projects\holdem-llm-bot\data` (never a OneDrive or Google Drive synced folder, never a network drive). Everything runs natively on Windows and nothing opens the live file across a WSL boundary.

**Deviation from `PLAN.md` section 8 and review amendment 17, for the plan owner to accept (section 15 item 16).** The plan keeps "the repo, venvs and datasets" on the WSL2 ext4 filesystem rather than under `/mnt/e`. This spec keeps only the **live SQLite WAL file, the spool and the archive** on native NTFS, because the engine, the oracle client and the UI run natively on Windows and SQLite's locking and WAL shared memory do not work across the 9P boundary. The rule that reconciles the two: a Stage 1 trainer under WSL never reads the live database. Dataset files (the output of the dataset builder, which reads a `VACUUM INTO` snapshot or the archive) and snapshots are **copied** to the ext4 filesystem for training, and the training venv and checkpoints live there as the plan wants. WSL is installed only when Unsloth or vLLM enter in Stage 1. Colab and any remote training read the JSONL archive or a snapshot, never the live file.

### 8.3 Ingest algorithm per hand (one transaction)

1. Resolve references: typed records written earlier (`run`, `game_config`, `bet_menu`, `eval_metric`, `model_version`, `player`, `session`, `duplicate_match`, `blob`) are looked up by their natural keys; a missing reference is an error, not an implicit insert.
2. Deal: a local deal is `INSERT OR IGNORE` by `(deal_algo, deal_seed, deal_index)`, then `deck_order` and `deck_sha256` are compared with the packet and a mismatch raises (PT-20). An external deal is looked up by `(deal_algo, external_service, external_ref)`: if the packet's `deck_order` differs from the stored one only by filling positions that were `??`, the deal is updated (the trigger allows exactly that), any other difference raises.
3. Hand: if a `hand_uid` row exists with `status = 'complete'`, **skip the packet** (idempotent). If it exists as `in_progress` or `aborted` (a streamed live hand, or a late packet after the abort rule fired), delete its child rows (actions with their translation trace, bot decisions, payloads, reasoning, claim checks, audits, range snapshots, facts) and re-ingest from the packet, setting the status from the packet. Otherwise insert it.
4. Insert actions in `seq` order, then translation traces, bot decisions, payloads, reasoning, claim checks, solver audits and mix rows (referenced `blobs` rows must already exist: blob records are ingested first).
5. Board and result: set `board_dealt`/`board` (as `deal_street` would), compute `allin_ev_net_a` with `hh.allin_ev` when `all_in_runout = 1` and the deal is local (the packet's value, if present, must equal the recomputation), then `UPDATE hands SET status = 'complete', terminal, board_dealt, board, contrib_*, payout_*, shown_*, all_in_runout, allin_ev_*, ended_at_ms` (the CHECK enforces conservation; the triggers enforce the board prefix and the all-in EV and then freeze the actions).
6. Rebuild facts for the hand (section 6) and store `packet_sha256`.
7. Pair: the packet's `pair` object `{match_uid, pair_no, kind, leg}` creates the `duplicate_pairs` row on leg 1 or sets `hand2_id` and completes it on leg 2 (a live hand did this in `begin_hand`/`finish_hand`).

`data_use` is not an ingest choice: the writer passes its value and `trg_hands_data_use_ins` stores the most restrictive of it, the session default and the per-player rule. Consent revocation is `revoke_consent(player)`, which the trigger turns into `no_export` for that human's hands (datasets built earlier are caught by AT-12 and must be rebuilt).

### 8.4 Recovery, aborts and clocks

- In-progress hands carry a producer lease: `producer_id` and `heartbeat_ms`, refreshed by every append. `abort_after_s` (default 1800, TBD-spike) is a writer setting; on writer start and on `hh recover`, every `in_progress` hand whose heartbeat is older than `abort_after_s` (using the writer's `clock`) becomes `aborted` with `abort_reason`, `ended_at_ms` set and no facts rows. A hand whose heartbeat is **younger** than `abort_after_s` is never aborted by recovery: its producer may re-lease it with `Writer.resume_hand(hand_uid, producer_id)`, which checks `seq` continuity (the stored actions are exactly `0..n-1`, no gap), takes over `producer_id` and refreshes `heartbeat_ms` (`v_hand_resumable` lists the candidates). The human's acknowledged action is therefore never lost, and the `pending_bot_seq` recovery of `solverbot_mvp.md` 3.2 and 9.5 (recompute the bot decision for the next `seq`) works unchanged. Hands older than `abort_after_s` abort as above; recovery itself never plays a hand. PT-06 sets `abort_after_s = 0`, and PT-09 injects the clock.
- **Cascades of an abort.** Recovery also (a) voids every duplicate pair that contains a newly aborted hand (`status = 'void'`, `void_reason = 'aborted_hand'`), which releases the disclosure hold, (b) writes the missing archive packet of each aborted hand (8.6) and (c) closes crashed runs: a run still `running` whose sessions have no hand with a heartbeat younger than `abort_after_s` becomes `status = 'aborted'` with `ended_at_ms` set, and its open sessions get `ended_at_ms` = their last hand's end and `end_reason = 'failed'`.
- Aborted hands keep their `hand_no` and **stay in the archive** (status `aborted`); views and exporters filter them, so a rebuild reproduces the same numbering (AT-05) and the same canonical dump.

### 8.5 Abandonment, failures and external errors

- **Human abandonment.** A human action timeout (default 120 s, TBD-spike) closes the hand, because dropping such hands would select out the losing ones: from then on every decision of that human in the hand is played automatically as **check when checking is free (`to_call_before = 0`), else fold** (`input_channel = 'timeout'`; a fold at a free check is illegal in PokerKit, F9), and the hand completes normally, so an abandoned hand has one or more `timeout` rows. The session is then closed with `end_reason = 'abandoned'` and the engine **stops dealing**: no further hand is auto-played (AT-34). PT-06 covers both a free-check spot (the big blind's option after a limp) and a spot facing a bet.
- **Bot failures.** A bot crash or a bot timeout in an eval session aborts the hand (`abort_reason = 'bot_failure'`) and voids its duplicate pair; the void rate is reported and gated (5.4). An LLM that returns no completion in time is a fallback, not an abort (5.2 and 5.3). A failed or timed-out **oracle** call never aborts a hand: it is recorded as a `live_check` with `status = 'timeout'` or `'error'` and the per-tier policy of 5.3 applies, in human sessions too.
- **External errors.** An error from the Slumbot or GTO Wizard API aborts the hand (`external_error`) and is counted in the same report, never retried under the same `hand_uid`.

### 8.6 Spool and archive lifecycle

- **Batch producers** (self-play and arena workers that send finished hands) hand the writer batch files of the **spool**, a directory `data/spool/<run_uid>/` holding up to 1,000 packets each (TBD-spike; one file per hand would mean a million NTFS files), written to a temp name and renamed. Order per batch: (1) write the spool file (`spool_written`); (2) the writer commits the records to the database (`db_committed`); (3) it appends one zstd frame to the day file `data/archive/<run_uid>-<yyyymmdd>.jsonl.zst` (registry-level records go to `registry-<yyyymmdd>.jsonl.zst`) and fsyncs (`archive_appended`); (4) it deletes the spool file (`spool_deleted`). On restart the spool is replayed (idempotent by natural key).
- **Streamed live hands** (the engine writing `begin_hand`, `append_action`, `deal_street`, `finish_hand`) have no spool file, so the archive copy is made from the database: `hh.packet.build(hand_uid)` builds the `hand` record from the rows. `finish_hand` and `abort_hand` insert an `archive_pending(hand_uid)` marker **in the same transaction** that completes or aborts the hand (`db_committed`), append the packet to the archive and fsync it (`archive_appended`), then delete the marker (`marker_deleted`). Recovery replays every marker it finds, so a crash between the commit and the archive append loses no packet.
- **Late records.** Post-hand writes (`add_audit`, `add_claims`, `set_judge_score`, `mark_released`) append their own archive record types (`audit`, `claims`, `release`, 11.1) in the same way, so audits and claim backfills made after the packet are in the archive too.
- Readers of the archive de-duplicate by `(record, natural key)` keeping the last copy whose `packet_sha256` verifies, so a crash between any two steps loses no hand and duplicates none (PT-18).
- **The archive is never pruned.** Retention (section 10) nulls database columns only. Human think text and `no_export` hands therefore stay in the archive indefinitely; the archive directory is private, never shared, and removing a person's data from it is an explicit `hh purge` rewrite job (open question 11), the only code that sets `hh_maintenance.allow_purge = 1` (inside its own transaction; `trg_hands_frozen_del`, `trg_actions_frozen_del` and `trg_deals_frozen_del` refuse every other deletion of a complete hand, its actions or a deal).
- Concurrency: one writer transaction at a time, `BEGIN IMMEDIATE`, up to 200 hands per transaction for spool replay (TBD-spike), snapshots nightly. Readers (`ui`, `eval`, `train`) open the database read-only.
- Seeds: `runs.master_seed` is recorded at run start; deals use `(sessions.deal_seed, deal_index)` (section 3.5); decision draws are defined by `rng_algo` (section 3.4). The compression library is `zstandard` (PyPI wheel, version pinned in `requirements.lock`); it is **not installed on the dev machine today** (F12), and PT-26 is an import-and-round-trip smoke test in `tests/hh`.

### 8.7 Projection of `solverbot_mvp.md` 4.4 onto this schema

`hh` is the only schema (rule 2). The Stage 0b MVP writes through `hh.writer`; the tables of `solverbot_mvp.md` 4.4 become a **projection**, and `eval.merge` is replaced by 8.1's concurrency model. `eval_variance.md` 2.2 reads hh through the same mapping.

| `solverbot_mvp.md` 4.4 | `hh` |
|---|---|
| `sessions.session_id` (TEXT) | `sessions.session_uid`; `created_at` -> `started_at_ms` |
| `sessions.kind` `human` / `arena` / `slumbot` / `gtow` / `replay` | `human_play` / `selfplay` or `eval_duplicate` (by the run's kind) / `eval_slumbot` / `eval_gtow` / `eval_duplicate` (a replay leg) |
| `disclosure` `summary_only` / `after_hand` / `coach` | `live_summary` / `after_hand` / `coach` (`duplicate_hold` for a duplicate session) |
| `duplicate`, `leg_order`, `first_button`, `continue_from` | a `duplicate_matches` row, `sessions.leg_order`, `first_button_side` (hand parity), `continue_from_session_id` (with `shared_deals = 1`) |
| `stack_chips`, `menu_id`, `flop_policy`, `config_json`, `human_name` | `game_configs` row + `game_config_menus`, `hands.menu_id`, `sessions.config_json` (`xlate_policy` also `hands.xlate_policy`), `players.display_name` |
| `session_seed` (decimal u64) | `sessions.deal_seed`: the MVP must draw it in `[0, 2^63)` (`os.urandom(8)` masked with `& (2**63 - 1)`), because SQLite stores signed 64-bit integers; a leg 2 continuation copies it |
| `code_git_hash`, `pokerkit_version`, `solver_commit`, `explain_version` | `runs.git_commit`, `pokerkit_ver`, `solver_commit`, `config_json` (run level) |
| `hands.hand_id` (`<session>-<hand_no:06d>-<rand6>`) | `hands.hand_uid = <session_uid>-h<hand_no>` (the random suffix is dropped; the browser never sees it anyway) |
| `hands.hand_no` (from 0) | `hands.hand_no` (from 1): add 1 |
| `pair_id`, `pair_leg` | `duplicate_pairs` (`pair_no`, `hand1_id` = leg 1, `hand2_id` = leg 2) |
| `deal_index`, `deal_redraw`, `deal_algo`, `deck_order` | `deals.deal_index` (layout `(partition << 40) | (redraw_n << 32) | n`, which is exactly `index + 2^32 * redraw_n`), generated `deals.deal_redraw`, `deal_algo`, `deck_order` |
| `seat_map_json`, `hole0` / `hole1` | derived: seat 1 is `button_side`; `deals.hole_bb` / `hole_btn` (same layout, DR1) |
| `limp`, `ops_json`, `pot_final` | derived: the `limp` flag in `actions.flags_json`; the replay of `deals` + `actions` through the factory of 3.6 (PT-01); `contrib_a + contrib_b` minus any refund |
| `terminal` `fold` / `showdown` / `allin_showdown` | `terminal` `fold` / `showdown`, plus `all_in_runout` |
| `payoff0` / `payoff1` (by seat), `allin_ev0` / `allin_ev1` | `net_a` / `net_b` through `button_side` (seat 1 = button side); `allin_ev_net_a` (side B is its negation) |
| `revealed_at`, `pending_bot_seq` | `reasoning.released_at_ms` (via `mark_released`); `pending_bot_seq` is derived from the stored actions (the next `seq` of a resumable hand) after `Writer.resume_hand` (8.4); the UI keeps no private pending marker |
| `actions.seq` | `actions.seq` counts the two blind posts as seq 0 and 1; a numbering of decisions from 0 adds 2, and `decision_id = <hand_uid>:<seq>` uses hh's seq |
| `seat`, `player`, `street` (int) | `actor_seat`, `actor_player_id`, `street` text |
| `raw_action`, `token`, `tree_token` | `raw_amount_to` and `action_translations.raw_path` / `slumbot_token`; the real token is not stored, it is rebuilt from `kind`, `amount_to`, `is_all_in` (section 3.4); `tree_token` -> `translated_token` |
| `kind` `allin` | `bet` or `raise` with `is_all_in = 1` |
| `menu_class` `menu` / `snapped` / `offmenu_inserted` / `offmenu_mapped` / `heuristic` | `xlate_kind` `native`/`exact` / `snapped` / `inserted` / `mapped`, then `translation_kind` by `action_translation.md` 4.2 (AT-28); `heuristic` has no translation meaning here (open question 18) |
| `mapped_to_amount`, `mapping_error_pct` | `mapped_amount_to`; `map_err_pot_frac` has a different denominator (`pot_before`, not the mapped amount): the percentage is derived from the stored amounts |
| `flags_json` | `actions.flags_json` |
| `pot_before`, `stack_before`, `ts_ms` | `pot_before`, `stack_before`, `t_action_ms` |
| `solves` | the audit columns of `solver_audit` (per decision) and `action_translations.solve_id` / `solve_ms` / `exploitability_*` / `quant_bits` / `prune_below`; threads, wall time, peak working set and request/response paths live in the SolveSummary JSON of `decision_payloads.solver_result_zstd` |
| `decisions` (bot rows) | `bot_decisions` + `reasoning` + `solver_audit` (`source` `solver` -> `solve_source` `live`/`cache`/`precompute`, `preflop_cfr` -> `preflop_cfr`; `u`, `k` -> `rng_m`, `rng_k`; `selected_token` -> `final_token`; `strategy_json` -> `solver_audit_actions`, the raw and gross values stay in the payload JSON) |
| `decisions` (human rows) | `solver_audit` rows with `audit_kind = 'post_hand'` |
| `explanations` | `reasoning` (`reasoning` -> `think_full`, `facts_json` -> `decision_payloads.features_json`, `leak_ok` -> `summary_leak_ok`, `fallback_summary` -> `summary_source = 'template'`) + `claim_checks` |
| `range_snapshots` | `range_snapshots` + `blobs` (`kind` -> `snap_kind`, `vec` -> the content-addressed blob, `seq` -> `seq`, `factor_source` -> `factor_source`; the primary key is `(hand_id, seq, seat, snap_kind)` and a `post_action` row of both seats is stored after every action, so the tracker can be rebuilt exactly after a crash) |
| `heldout_blocklist` (`canon_board_cluster`, `set_name`) | `heldout_spots` (`kind = 'flop_class'`, `value` = `ids.flop_class`, `set_name`); the loader of the same `splits/blocklist_v1.jsonl`; the `PRE` pseudo-cluster is dropped, preflop is outside the cluster split |
| `schema_meta` | `schema_meta` |

## 9. Reasoning disclosure as data

Policy is enforced by `v_reasoning_visible` and the `v_ui_*` views (section 6), the only read path for the UI and exporters:

| Session `disclosure_mode` | `public_summary` | `think_full` |
|---|---|---|
| `live_summary` | live, if `summary_leak_ok = 1` | never |
| `after_hand` (default) | live, if `summary_leak_ok = 1` | after the hand, only for hands that reached showdown, only for the actor whose cards were shown (SD1: both, for engine hands), only if `release_policy = 'after_showdown'` |
| `duplicate_hold` | withheld while the pair is open | same as `after_hand` once the pair is complete or void |
| `coach` | live, if `summary_leak_ok = 1` | immediately (study mode; `release_policy <> 'never'`) |
| `none` | never | never |

- Any hand inside an **open** duplicate pair withholds both fields regardless of mode; a void or complete pair releases the hold (AT-13 tests both directions). Folded-hand reasoning and `[OPPONENT]` content (in `decision_payloads.opp_stats_json`) therefore surface only in `coach` mode. `released_at_ms` records when the UI actually revealed text, for audit; the UI's connection is read-only, so it reports the reveal through `Writer.mark_released`.
- **Everything that reveals the bot's hand has a read rule.** `claim_checks.claim_text` ("hero holds Ah Qd"), `claims_json`, `stated_mix_json`, `solver_audit_actions` (the bot's strategy for its actual hand), `think_original`, `decision_payloads`, `deals` and `v_hand_holes` are not readable by the UI at all. The UI reads: `v_ui_hands` (the human's own hole cards, the board **dealt so far** (kept current by `deal_street`, so it grows street by street during a live hand), the bot's cards only for a complete, un-held hand where they were shown, results only when complete, never `deck_order` or seeds), `v_ui_actions`, `v_reasoning_visible`, `v_ui_audit` (a human's own audits always, a bot's audits only when its `think_full` is visible) and `v_ui_claims` and `v_ui_faith` (verification chips and flags, same gate as `think_full`); `audit_labels` and the truth blobs are not readable by the UI at all. PT-17 opens the UI's connection with `sqlite3`'s `set_authorizer`, asserts that only these views can be read and the base tables cannot, and that `v_ui_hands.board` grows street by street; PT-03b asserts a human-audience export contains no unshown bot card and no seed, index, deck order or draw.
- The leak filter is owned by `faithfulness_checks.md` section 7 (`leak_filter(summary, public_state, played_action_id) -> LeakResult`); this spec stores the result and refuses to show a summary without a pass.

## 10. Retention, backup and sharing policy

| Data | Keep | After the window | Notes |
|---|---|---|---|
| `runs`, `run_inputs`, `model_*`, `eval_metrics`, `datasets`, `dataset_sources`, `dataset_spots`, `heldout_spots`, `bet_menus`, `game_configs`, `game_config_menus`, `players`, `sessions`, `deals`, `hands`, `actions`, `action_translations`, `translation_audit`, `range_snapshots` (rows), `duplicate_*`, `player_hand_facts` | forever | n/a | small; the permanent record that makes every claim reproducible |
| `bot_decisions`, `claim_checks`, `solver_audit`, `solver_audit_actions`, `reasoning` counters and `stated_mix_json` | forever | n/a | evaluation inputs |
| `reasoning.think_full`, `think_original` | self-play and DAgger hands: 180 days unless protected; human and eval sessions: forever (TBD-spike, set from measured size) | set to NULL, set `text_pruned_at_ms` | `public_summary` is kept |
| `decision_payloads` (prompt, raw output, features, solver result) | self-play and DAgger hands: 30 days; eval and human sessions: 90 days; forever for the dataset sources of a promoted lineage (TBD-spike) | blobs set to NULL, `pruned_at_ms` set (row kept) | prompts are rebuildable from state + `prompt_version` |
| `blobs` (reach and factor vectors, range snapshots) | as long as the payloads they serve: the same windows, and forever while a protected hand or a protected payload references them | `zstd` set to NULL, `pruned_at_ms` set (the hash row is kept so references stay valid) | float32[1326] = 5,304 bytes raw |
| JSONL archive | forever, never pruned (section 8.6) | n/a | lossless source for disaster recovery and for rebuilding the database (PT-05) |
| Snapshots | `VACUUM INTO` copy every night to a second drive; keep 7 daily + 4 weekly | oldest deleted | verify each with `PRAGMA integrity_check` and AT-01..AT-34 (PT-15); scheduled by Windows Task Scheduler (`schtasks`), or an in-process timer inside the writer CLI |
| Oracle cache | not in this database | n/a | keyed by `oracle_spot_hash`; `solver_audit.oracle_spot_hash` is the join key |

**The prune job as SQL.** `Writer.prune(now_ms)` (CLI `hh prune`) runs exactly these statements with the injected clock, nulls the listed columns, and never deletes a row, so all AT blocks keep passing (PT-09 ages the corpus by injecting `now_ms` and asserts that the protected set survives). *Protected hands* (`v_protected_hands`) are those in `dataset_sources`, or played in the run (`sessions.run_id`) of a `model_evals` row of a model whose status is `promoted`. The *promoted lineage* (`v_promoted_lineage`) is every promoted model and its ancestors through `parent_version_id`; the protected payload actions are the `dataset_sources` of datasets linked to it by `model_train_datasets` (`v_protected_payload_actions`). Windows come from `v_hand_retention`.

```sql
-- (1) think text of unprotected self-play / DAgger hands older than text_days
UPDATE reasoning SET think_full = NULL, think_original = NULL, text_pruned_at_ms = :now_ms
WHERE text_pruned_at_ms IS NULL AND (think_full IS NOT NULL OR think_original IS NOT NULL)
  AND action_id IN (SELECT a.action_id FROM actions a JOIN v_hand_retention r ON r.hand_id = a.hand_id
                    WHERE r.protected = 0 AND r.text_days IS NOT NULL AND r.ended_at_ms < :now_ms - r.text_days * 86400000);

-- (2) payloads past their window, except the dataset sources of the promoted lineage
UPDATE decision_payloads SET prompt_zstd = NULL, raw_output_zstd = NULL, features_json = NULL, opp_stats_json = NULL,
                             solver_result_zstd = NULL, pruned_at_ms = :now_ms
WHERE pruned_at_ms IS NULL AND action_id NOT IN (SELECT action_id FROM v_protected_payload_actions)
  AND action_id IN (SELECT a.action_id FROM actions a JOIN v_hand_retention r ON r.hand_id = a.hand_id
                    WHERE r.ended_at_ms < :now_ms - r.payload_days * 86400000);

-- (3) blobs no longer referenced by anything inside its window (an unreferenced blob younger than the shortest window is kept: its hand may still be arriving)
UPDATE blobs SET zstd = NULL, pruned_at_ms = :now_ms
WHERE pruned_at_ms IS NULL AND created_at_ms < :now_ms - 30 * 86400000 AND blob_hash NOT IN (
  SELECT u.ref FROM (
      SELECT t.reach_ref_0 AS ref, a.hand_id AS hand_id, t.action_id AS action_id FROM action_translations t JOIN actions a ON a.action_id = t.action_id
      UNION ALL SELECT t.reach_ref_1, a.hand_id, t.action_id FROM action_translations t JOIN actions a ON a.action_id = t.action_id
      UNION ALL SELECT t.factor_ref,  a.hand_id, t.action_id FROM action_translations t JOIN actions a ON a.action_id = t.action_id
      UNION ALL SELECT s.blob_hash, s.hand_id, NULL FROM range_snapshots s) u
  LEFT JOIN v_hand_retention r ON r.hand_id = u.hand_id
  WHERE u.ref IS NOT NULL
    AND (r.hand_id IS NULL OR r.protected = 1 OR r.ended_at_ms >= :now_ms - r.payload_days * 86400000
         OR u.action_id IN (SELECT action_id FROM v_protected_payload_actions)));
```

Estimated size (TBD-spike): the 133-hand `hh-1.2.0` corpus is 8.4 KB per hand after `VACUUM`, indexes included, with 2.5 bot decisions per hand, each with a reasoning row, claim rows, audit rows and mix rows, but stub text and no blobs (the `hh-1.1.0` corpus of 229 hands with 4.5 decisions per hand measured 9.3 KB). Real prompts, think text and solver results add roughly 4 KB (compressed) per bot decision (a guess), so about 9 + 4.5 x 4 = 27 KB per hand at 4.5 decisions per hand, **about 27 GB per million self-play hands before pruning** (4.5 decisions per hand is an assumption for self-play with two bots). Blobs are the large variable: three float32[1326] vectors per stored decision are 15.9 KB raw before compression, so the writer stores `reach_ref_*` and `factor_ref` for every `inserted` and `mapped` row and for decisions of human and DAgger sessions (what the translation audit and the label reproduction need), and for ordinary self-play decisions only when the run config sets `store_reach = 1` (TBD-spike).

Data-use and sharing rules:

1. `hands.data_use` is stored fail-closed (rule 9 of section 1). Hands from GTO Wizard Benchmark and Slumbot sessions are `eval_only` by the external-player rule (the plan treats benchmark hands as never entering training, mining or distillation; terms to be confirmed). Hands of a human without `export_consent` are `no_export`. `sessions.data_use_default` defaults to `no_export`, and `hands.data_use` has no default, so a forgotten value cannot become `train_ok`.
2. Dataset builders read `v_trainable_hands` only, which re-tests the player predicates itself (no external player, no human without consent) in addition to `data_use`; `dataset_sources` and `dataset_spots` record lineage; AT-12 fails the build if a non-trainable hand, a held-out spot or a held-out cluster appears in an `sft`/`dagger` dataset, and AT-17 tests the `data_use` predicates directly.
3. The exporter refuses `no_export` hands outright and refuses `eval_only` hands for dataset exports (they may appear in evaluation reports).
4. Exports for sharing pseudonymise `players.display_name` to `player_uid` hashes, apply the `v_ui_*`/`v_reasoning_visible` gates and use the **human audience** of section 11 (no seed, index, deck order or draw). The database file itself is never shared, only exports. Analysis-audience exports are private.
5. Reasoning of other people's models never enters this database. Teacher traces (Stage 1) live in the dataset files, with provenance in `datasets.composition_json`.

## 11. Exports

Two parameters apply to every export format. **`audience`** is `analysis` (private: the lossless archive and anything that goes to `eval/` or a notebook; it may carry seeds, deal indices and every card) or `human` (anything a person who plays against the bot can read, and anything shared). A `human` export omits `deal_seed`, `deal_index`, `run_uid`, every `rng` field, `deck_order` and every identifier derived from them from **every** format, writes `????` for the bot's hole cards until the showdown release rule allows them, applies the `v_ui_*`/`v_reasoning_visible` gates, and identifies the hand only by the numeric `text_hand_no` of section 3.5. The reason is that `sha256-fy-v1` is published: `deal_seed` plus `deal_index` regenerate the whole deck (the bot's cards and the undealt board) and, through the draw of section 3.4, every future `u`. PT-03b asserts it. **`site_label`** of the text export is `PokerStars` for every file PT-04 reads (11.3).

### 11.1 Lossless archive: typed JSONL records (`packet_v1`)

The archive is a stream of typed records, one JSON object per line, UTF-8 with `\n` terminators, each in canonical form (section 3.5) and each with an envelope `"record"`, `"v": 1` and `"rec_ts_ms"` (the writer's clock when the record was appended). Keys mirror table and column names so export and ingest are mechanical, and **every record is self-sufficient to rebuild its table rows**: the `hh-1.0.0` packet carried only uid strings and could not rebuild runs, players, models or menus. Seeds and deal indices are decimal strings (section 3.1).

| `record` | Tables written | Natural key | Phase |
|---|---|---|---|
| `run` | `runs`, `run_inputs` | `run_uid` | 1 |
| `game_config` | `game_configs`, `game_config_menus` | `name` | 1 |
| `bet_menu` | `bet_menus` | `menu_id` | 1 |
| `eval_metric` | `eval_metrics` | `(eval_kind, metric)` | 1 |
| `model_version` | `model_versions`, `model_status_history` | `model_version_id` | 2 |
| `player` | `players`, `player_classifications` | `player_uid` | 3 |
| `session` | `sessions`, `session_players` | `session_uid` | 4 |
| `duplicate_match` | `duplicate_matches` | `match_uid` | 5 |
| `blob` | `blobs` | `blob_hash` | 6 |
| `hand` | `deals`, `hands`, `actions`, `action_translations`, `range_snapshots`, `bot_decisions`, `decision_payloads`, `reasoning`, `claim_checks`, `solver_audit`, `solver_audit_actions`, `duplicate_pairs`, `player_hand_facts` (rebuilt, not read) | `hand_uid` | 7 |
| `audit` | late `solver_audit` + `solver_audit_actions` rows, optional `translation_audit` | `(hand_uid, seq, audit_kind, run_uid, audit_seq)` | 8 |
| `claims` | late `claim_checks`, the `reasoning` counters, `verifier_version`, `judge_score` | `(hand_uid, seq)` | 8 |
| `release` | `reasoning.released_at_ms` | `(hand_uid, seq)` | 8 |
| `dataset` | `datasets`, `model_train_datasets`, `dataset_sources` (by `hand_uid` + `seq`), `dataset_spots` | `name` | 9 |
| `heldout_spot` | `heldout_spots` | `(kind, value, set_name)` | 10 |
| `eval` | `model_evals` | the `ux_evals_key` columns | 11 |

**Rebuild order.** A rebuild loads every archive file and ingests the records stably sorted by `(phase, depth, rec_ts_ms, file name, line)`, where `depth` orders records of one phase by their own declared dependency: a run after its `parent_run_id`, a model version after its `parent_version_id`, a session after its `continue_from_session_id` (zero for everything else). The phases follow the foreign keys: the registry records (1-3) precede sessions (4) and matches (5), blobs (6) precede the hands that reference them (7), late records (8) follow their hand, datasets (9) follow the hands whose actions they cite and precede the held-out entries that name them (10), and evals (11) come last. Aborted hands are archived with `status = 'aborted'`; exporters and views filter them.

**Upsert rule (mutable columns).** For every record the writer inserts the rows when the natural key is absent. When it is present it compares the record with the stored row (canonical content hash, like deals): identical is a no-op; a difference confined to the **mutable columns** below makes the later record (by the sort order above) win and updates exactly those columns; any difference in another column raises `ArchiveConflict`. Mutable columns: `runs.status`, `ended_at_ms`, `notes`; `model_versions.status`, `notes` (and `model_status_history` rows are appended, idempotent by primary key); `sessions.ended_at_ms`, `end_reason`, `notes`; `players.human_class`, `export_consent` (and `player_classifications` rows are appended); `duplicate_matches.status`, `planned_pairs`; the `duplicate_pairs` status columns inside a hand record; a hand is governed by 8.3; `reasoning.released_at_ms` and the claim counters only through `release` and `claims`. Datasets, held-out entries, menus, evals and deals are immutable (a re-sent external deal may fill unknown cards, 8.3). Two records with one natural key, the same `rec_ts_ms` and different content are a conflict. PT-05b ingests the archive with its files in shuffled order, with a `player` record placed before its `model_version`, and requires the same result.

A `hand` record has these top-level members: `hand_uid`, `session_uid`, `hand_no`, `game_config`, `menu_id`, `xlate_policy`, `flop_xlate_mode`, `flop_engine`, `prompt_version`, `deal` (`algo`, `seed`, `index`, `external_service`, `external_ref`, `deck_order`, `created_at_ms`), `players` (`A` and `B` as `player_uid`), `button_side`, `started_at_ms`, `ended_at_ms`, `status`, `abort_reason`, `result` (`terminal`, `all_in_runout`, `board_dealt`, `board`, `contrib`, `payout`, `shown`, `allin_ev_net_a`, `allin_ev_method`), `data_use`, `pair` (`match_uid`, `pair_no`, `kind`, `leg`, or null), `range_snapshots`, `actions` (rows with their nested `translation`, `decision`, `reasoning`, `claims`, `audits`) and `packet_sha256`. The JSON Schema `hh/packet_v1.schema.json` (one definition per record type, `additionalProperties: false`, seeds and indices as strings) ships with the writer, and PT-19 validates every record in the archive against it.

Example (the section 12 hand, abbreviated: `...` elides rows and the long deck, keys are shown in reading order, not in canonical sort order; the card-holder names `hero` and `villain` are the display names of the Tier B bot and the human; the deck of this example is composed by hand, so its `(seed, index)` does not regenerate it and PT-02 skips it, but the draw is the real `u1-v1` value for the stated `deal_key`):

```json
{"record":"player","v":1,"rec_ts_ms":1792159200000,"player_uid":"bot:q35-4b-sft-v1:B:3ce08319","kind":"bot","display_name":"hero","model_version_id":"q35-4b-sft-v1","agent_tier":"B","agent_config_json":"{\"purify_min_freq\":0.0,\"temperature\":0.2,\"x_floor_bb\":0.3,\"x_tolerance_mult\":2.0}","agent_config_sha256":"3ce08319172840f063da46619c8999379451ecf05c3ec4362264cebb6855e9c8","created_at_ms":1792159200000}
{"record":"player","v":1,"rec_ts_ms":1792159200000,"player_uid":"human:tee","kind":"human","display_name":"villain","export_consent":0,"created_at_ms":1792159200000}
{"record":"session","v":1,"rec_ts_ms":1792159300000,"session_uid":"s7","kind":"human_play","run_uid":"20261016T140322Z-human_play-3fa9","game_config":"hunl_200bb_50_100","deal_seed":"8123456789012345678","shared_deals":0,"first_button_side":"A","disclosure_mode":"after_hand","data_use_default":"no_export","players":["human:tee","bot:q35-4b-sft-v1:B:3ce08319"],"started_at_ms":1792159300000}
{"record":"hand","v":1,"rec_ts_ms":1792159419500,"hand_uid":"s7-h42","session_uid":"s7","hand_no":42,"game_config":"hunl_200bb_50_100","menu_id":"m1","xlate_policy":"insert","flop_xlate_mode":"insert","flop_engine":"postflop_solver","prompt_version":"prompt_v1",
 "deal":{"algo":"sha256-fy-v1","seed":"8123456789012345678","index":"48","external_service":null,"external_ref":null,"deck_order":"Kc7cAhQdKs9h4cTs2d...","created_at_ms":1792159400000},
 "players":{"A":"human:tee","B":"bot:q35-4b-sft-v1:B:3ce08319"},"button_side":"B","started_at_ms":1792159402000,"ended_at_ms":1792159419000,"status":"complete","abort_reason":null,
 "result":{"terminal":"fold","all_in_runout":0,"board_dealt":4,"board":"Ks9h4cTs","contrib":[625,1450],"payout":[0,2075],"shown":[0,0],"allin_ev_net_a":null,"allin_ev_method":null},
 "data_use":"no_export","pair":null,
 "actions":[
  {"seq":0,"street":"preflop","side":"B","kind":"post_sb","amount_to":50,"chips_added":50,"pot_before":0,"stack_before":20000,"to_call_before":0,"aggr_level_before":0,"translation_kind":"not_applicable","translated_token":null,"node_path":null,"flags":[]},
  "...",
  {"seq":8,"street":"turn","side":"B","kind":"bet","is_all_in":0,"raw_amount_to":825,"amount_to":825,"chips_added":825,"pot_before":1250,"stack_before":19375,"to_call_before":0,"aggr_level_before":0,
   "translation_kind":"exact","translated_token":"bet:825","node_path":"check bet:825","flags":[],"input_channel":"engine","t_request_ms":1792159415100,"t_action_ms":1792159418200,"latency_ms":3080,
   "translation":{"xlate_kind":"exact","session_kind":"menu","tree_hash":"a1d29410a96233972a76453499ad3a3b","raw_path":"check bet:825","node_kind":"bet","node_to":825,"range_mode":"strategy","pokerkit_ver":"0.7.7","solver_commit":"9d1509fe5077d019825f833eed04b16d342dfda1"},
   "decision":{"model_version_id":"q35-4b-sft-v1","tier":"B","mode":"table","solver_visible":1,"prompt_version":"prompt_v1","oracle_commit":"9d1509fe5077d019825f833eed04b16d342dfda1","spot_hash":"9c1f3a52e07b44d18a6c5d90f2b7e311","board_cluster_id":"F0412","canon_perm":"cdhs",
     "rng":{"algo":"u1-v1","deal_key":"8123456789012345678:48","agent_salt":null,"m":5575026890513757,"k":61},
     "llm_token":"bet:825","final_token":"bet:825","parse_status":"ok","parse_code":null,"repaired":0,"timed_out":0,"t_llm_ms":2650,"t_solve_ms":310,"t_total_ms":3010,
     "reasoning":{"kind":"llm_think","think_full":"...","public_summary":"Second barrel on the turn after two checks; a K-high two-tone board favours the preflop raiser.","summary_leak_ok":1,"summary_source":"model",
                   "stated_mix":[["check",45],["bet:825",55],["allin:19375",0]],"stated_action_consistent":1,"claims":[{"type":"card","text":"hero holds Ah Qd","verdict":"PASS"}],
                   "override_applied":0,"fallback_applied":0,"release_policy":"after_showdown"},
     "audits":[{"kind":"live_check","audit_seq":0,"status":"ok","oracle_spot_hash":"...","solve_source":"live","tree_menu_id":"m1","tree_hash":"a1d29410a96233972a76453499ad3a3b","stack_depth_chips":20000,"big_blind_chips":100,"root_pot_chips":1250,
                "target_exploitability_chips":12.5,"achieved_exploitability_chips":8.7,"tolerance_bb":0.087,"purify_min_freq":0.0,"x_threshold_bb":0.3,"solve_time_ms":310,
                "best_action":"bet:825","best_ev_bb":5.1,"checked_action":"bet:825","checked_ev_bb":5.1,"checked_freq":0.55,"draw_action":"bet:825","created_at_ms":1792159418000,
                "mix":[["check",0.45,5.0],["bet:825",0.55,5.1],["allin:19375",0.0,1.2]]}]}},
  "..."
 ]}
```

Rules: files are `<run_uid>-<yyyymmdd>.jsonl.zst` (and `registry-<yyyymmdd>.jsonl.zst`), each line is one record; the packet contains everything needed to rebuild its rows, including bulky text (the archive is never pruned) and the `created_at_ms` of every row it carries. **Canonical dump (`hh.dump.canonical(db) -> dict[table, list[tuple]]`, the object PT-05 compares).** (1) Every surrogate integer id (`run_id`, `deal_id`, `hand_id`, `action_id`, `audit_id`, `claim_id`, `eval_id`, `dataset_id`, `heldout_id`, `match_id`, `pair_id`, `player_id`, `session_id`, `game_config_id`) is dropped and every foreign-key column is replaced by the referenced row's natural key (`run_uid`, `session_uid`, `hand_uid`, `(hand_uid, seq)`, `player_uid`, `model_version_id`, `menu_id`, `name`, the deal's `(algo, seed, index)` or `(algo, service, ref)`, and for an audit `(action key, audit_kind, run_uid, audit_seq)`). (2) Rows are sorted by natural key. (3) REAL values are compared as `repr` strings and BLOBs by SHA-256. (4) Excluded: `player_hand_facts` (rebuilt), the lease columns `hands.producer_id` and `heartbeat_ms`, and the derived or maintenance tables `deal_counters`, `archive_pending`, `hh_maintenance`. Nothing else is excluded: every timestamp is carried by its record, so the dump of a database rebuilt from the archive equals the dump of the original.

### 11.2 PHH (`.phhs`) - the standard machine-readable hand-history format

Built by replaying `deals` + `actions` through PokerKit and the factory of section 3.6 and calling `HandHistory.from_game_state(game, state)`, then filling the optional fields (F5). One seat convention serves both text formats: **seat number = PokerKit index + 1, so the big blind is seat 1 and the button is seat 2 in every hand**. Mapping:

| PHH field | Source |
|---|---|
| `variant`, `antes`, `blinds_or_straddles`, `min_bet`, `starting_stacks`, `actions` | produced by PokerKit from the replay (`NT`, `[0,0]`, `[50,100]`, `100`, stacks, action strings) |
| `players` | `[export name of the big-blind side, export name of the button side]` (PHH `p1` = PokerKit index 0 = big blind, F5) |
| `hand` | **`hands.hand_no`** (an integer, as the PHH description asks) |
| `finishing_stacks` | `start_stack - contrib + payout` per player, same order as `players` |
| `winnings` | chips collected from the pot after uncalled-bet refunds, same order |
| `seats`, `seat_count`, `table` | `[1, 2]` (matching the text export, F10), `2`, session uid |
| `year`, `month`, `day`, `time`, `time_zone` | from `started_at_ms`, `time_zone = 'UTC'` |
| `venue`, `event` | `holdem-llm-bot (local)`, `session_uid` |
| custom table **`_holdem_llm_bot`** (`user_defined_fields`; the underscore prefix is required, F4) | `audience` and `schema_version` always. `analysis`: also `hand_uid`, `session_uid`, `run_uid`, `deal_seed` and `deal_index` (strings), `button_side`, `menu_id`, `prompt_version`, `model_version_a`/`model_version_b` for bot sides. `human`: only `text_hand_no` and `menu_id` (no seed, index, run, draw or deck) |
| `# comment` on an action | optional: `translated_token` and, when `v_reasoning_visible` allows, `public_summary` (sanitised to one line) |

Example (the section 12 hand, `analysis` audience; every line is the output of PokerKit 0.7.7 for the replayed hand with `finishing_stacks`, `winnings`, `seats`, `seat_count`, `table`, the date, venue and event fields and the custom table set by the exporter, and the load check below passed with warnings treated as errors; the file is complete, nothing is elided):

```toml
variant = 'NT'
ante_trimming_status = false
antes = [0, 0]
blinds_or_straddles = [50, 100]
min_bet = 100
starting_stacks = [20000, 20000]
actions = ['d dh p1 Kc7c', 'd dh p2 AhQd', 'p2 cbr 250', 'p1 cc', 'd db Ks9h4c', 'p1 cc', 'p2 cbr 375', 'p1 cc', 'd db Ts', 'p1 cc', 'p2 cbr 825', 'p1 f']
event = 's7'
venue = 'holdem-llm-bot (local)'
time = 14:03:22
time_zone = 'UTC'
day = 16
month = 10
year = 2026
hand = 42
seats = [1, 2]
seat_count = 2
table = 's7'
players = ['villain', 'hero']
finishing_stacks = [19375, 20625]
winnings = [0, 1250]
_holdem_llm_bot = {audience = 'analysis', schema_version = 'hh-1.2.0', hand_uid = 's7-h42', session_uid = 's7', run_uid = '20261016T140322Z-human_play-3fa9', deal_seed = '8123456789012345678', deal_index = '48', button_side = 'B', menu_id = 'm1', prompt_version = 'prompt_v1', model_version_b = 'q35-4b-sft-v1'}
```

The `human` audience of the same hand differs in exactly two lines: `'d dh p2 ????'` (PokerKit loads and replays it, F5) and `_holdem_llm_bot = {audience = 'human', schema_version = 'hh-1.2.0', text_hand_no = '969151137648352', menu_id = 'm1'}` (executed and reloaded with the same final stacks).

Rules: hole cards are written for both players only in `analysis` exports; a `human` export writes `????` for the bot's hole cards until the showdown release rule allows them. A `pN sm` line is written for each showdown reveal PokerKit produced (with SD1 both players show). The exporter verifies its output by loading it back (`HandHistory.loads`) **with warnings treated as errors**, iterating the states and comparing final stacks to `finishing_stacks` (PT-03).

### 11.3 PokerStars-style text (`ps-text-v1`)

For tools that read the conventional hand-history text layout. It is a compatibility profile, not an affiliation, and the file is for local use. **The header word is `PokerStars` for every file PT-04 reads**: PokerKit's importer matches only text that starts with the literal `PokerStars Hand #` and silently yields zero hands for any other label (F10), so `site_label` may be changed only for files no test reads. Layout rules, validated by PokerKit's importer (F6, F10; the importer warns about `time_zone_abbreviation`, which is not an error of ours):

1. Header `PokerStars Hand #<text_hand_no>:  Hold'em No Limit (<sb>/<bb>) - <yyyy/mm/dd hh:mm:ss> UTC`, where `text_hand_no` is the stable numeric reference of section 3.5 (not the surrogate `hand_id`), then `Table '<session_uid>' 2-max Seat #2 is the button`, then `Seat 1: <big-blind side name> (<stack> in chips)` and `Seat 2: <button side name> (<stack> in chips)`. With this layout the importer's `players` and `seats` equal the PHH `players` and `seats` of 11.2 (`['villain','hero']`, `[1,2]`; executed). **Export names**: `display_name` with `:` and spaces replaced by `_`; if the two names of a hand are then equal, the exporter appends `#` and the first 4 hex characters of `agent_config_sha256` (of `sha256(player_uid)` for a non-bot) to each, and if they are still equal ` (A)` / ` (B)`; PT-04c asserts that the two export names of every hand differ, in PHH and in text.
2. `posts small blind <n>`, `posts big blind <n>`, `*** HOLE CARDS ***`, `Dealt to <name> [c1 c2]` (the big blind's player first, as PokerKit deals; both players in `analysis` exports, only the human in `human` exports).
3. Actions: `folds`, `checks`, `calls <chips_added>`, `bets <chips_added>`, `raises <increment> to <amount_to>` where increment = `amount_to` minus the highest commitment on the street before the raise; append ` and is all-in` when `is_all_in`.
4. Street headers `*** FLOP *** [a b c]`, `*** TURN *** [a b c] [d]`, `*** RIVER *** [a b c d] [e]`. Streets with no actions (all-in runouts) still get their header before `SHOW DOWN`.
5. If one side's contribution exceeds the other's, emit `Uncalled bet (<excess>) returned to <name>`; the pot is twice the matched amount.
6. Showdown: `*** SHOW DOWN ***`, then `<name>: shows [c1 c2] (<hand class>)` (with SD1 both players show; an imported hand may have `<name>: mucks hand`). The description is free text for the importer (it only needs the parentheses); the exporter writes `StandardHighHand.from_game(hole, board).entry.label.value` of PokerKit 0.7.7, i.e. one of `High card`, `One pair`, `Two pair`, `Three of a kind`, `Straight`, `Flush`, `Full house`, `Four of a kind`, `Straight flush` (a showdown hand with these labels loads and replays in the importer, executed). Tracker-style strings such as "a pair of Kings" are not produced (TBD-spike, with tracker compatibility).
7. `<name> collected <payout - refund> from pot`, then `*** SUMMARY ***`, `Total pot <n> | Rake 0`, `Board [..]`.

Example (the section 12 hand; `969151137648352` is `int(sha256('s7-h42')) % 10**15`; the importer loads it with its one warning, yields `players = ['villain','hero']`, `seats = [1, 2]` and the final stacks `[19375, 20625]`):

```
PokerStars Hand #969151137648352:  Hold'em No Limit (50/100) - 2026/10/16 14:03:22 UTC
Table 's7' 2-max Seat #2 is the button
Seat 1: villain (20000 in chips)
Seat 2: hero (20000 in chips)
hero: posts small blind 50
villain: posts big blind 100
*** HOLE CARDS ***
Dealt to villain [Kc 7c]
Dealt to hero [Ah Qd]
hero: raises 150 to 250
villain: calls 150
*** FLOP *** [Ks 9h 4c]
villain: checks
hero: bets 375
villain: calls 375
*** TURN *** [Ks 9h 4c] [Ts]
villain: checks
hero: bets 825
villain: folds
Uncalled bet (825) returned to hero
hero collected 1250 from pot
*** SUMMARY ***
Total pot 1250 | Rake 0
Board [Ks 9h 4c Ts]
```

Whether third-party trackers accept the profile as-is is untested (TBD-spike); the PHH export is the canonical interchange format, the archive the lossless one.

### 11.4 Other exports

- CSV of `v_hand_results` and `v_session_results` for plotting; JSON of `model_versions` and `v_latest_evals` as `models/registry.json` (generated from the database, never edited by hand). **Two files (cross-spec resolution v1.3):** the generated `models/registry.json` also carries, per model version, `boardsets_union_sha256` and the supported `(menu_id, depth_bb)` pairs (`model_versions.boardsets_union_sha256` and `supported_menus_json`; a session whose configuration is not listed runs Tier C); the hand- or script-written `models/spec_params.json` holds `spec_params` (`action_translation.md` 13, `live_prune_below`, the solve-limit table), the prompt, template and token-cap pins (template and system sha256, tokenizer commit, caps from `tools/measure_tokens.py`, the preflop equity artifact sha) and the freeze-script hashes of the sibling specs. Neither file is derived from the other. **"Latest"** means, per `(model, eval_kind, eval_set, tier, street, metric, opponent, estimator)`, the row of the most recently started run (`created_at_ms` when the eval has no run), ties broken by `eval_id`; each emitted metric carries its `unit` and `higher_is_better` from `eval_metrics`.
- Dataset export for training reads `v_trainable_hands` + `bot_decisions` + `solver_audit` and writes the dataset file whose hash goes into `datasets.sha256` and whose manifest goes into `dataset_spots`; the writing run is recorded in `run_inputs`. The file is then copied to the training machine's filesystem (8.2).

## 12. Worked example

The hand used throughout (equal 20,000 stacks, 50/100, session `s7`, hand 42; the human, **villain = side A**, is the big blind (seat 0) and holds `Kc7c`; the Tier B bot, **hero = side B**, is the button and small blind (seat 1) and holds `AhQd`; `button_side = 'B'`, `sessions.first_button_side = 'A'` so that the even hand 42 has the button on side B; board `Ks9h4cTs`; villain folds the turn to a 66% bet). In a `human_play` session the human is side A (AT-30). The rows below are the actual `actions` rows produced by the harness for this hand (tokens per `action_translation.md` 4.2); the harness numbers the hand 1 of a session with `first_button_side = 'B'`, which has the same parity, because AT-05 needs a whole session:

| seq | street | side | seat | kind | amount_to | chips_added | pot_before | stack_before | to_call | aggr_lvl | translation_kind | token | node_path |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | preflop | B | 1 | post_sb | 50 | 50 | 0 | 20000 | 0 | 0 | not_applicable | - | - |
| 1 | preflop | A | 0 | post_bb | 100 | 100 | 50 | 20000 | 0 | 0 | not_applicable | - | - |
| 2 | preflop | B | 1 | raise | 250 | 200 | 150 | 19950 | 50 | 0 | exact | raise:250 | raise:250 |
| 3 | preflop | A | 0 | call | 250 | 150 | 350 | 19900 | 150 | 1 | not_applicable | call | raise:250 call |
| 4 | flop | A | 0 | check | - | 0 | 500 | 19750 | 0 | 0 | not_applicable | check | check |
| 5 | flop | B | 1 | bet | 375 | 375 | 500 | 19750 | 0 | 0 | exact | bet:375 | check bet:375 |
| 6 | flop | A | 0 | call | 375 | 375 | 875 | 19750 | 375 | 1 | not_applicable | call | check bet:375 call |
| 7 | turn | A | 0 | check | - | 0 | 1250 | 19375 | 0 | 0 | not_applicable | check | check |
| 8 | turn | B | 1 | bet | 825 | 825 | 1250 | 19375 | 0 | 0 | exact | bet:825 | check bet:825 |
| 9 | turn | A | 0 | fold | - | 0 | 2075 | 19375 | 825 | 1 | not_applicable | fold | check bet:825 fold |

Hand header: side B's `chips_added` are 50, 200, 375 and 825, so `contrib_b = 1450`; `contrib_a = 100+150+375 = 625`, `payout_b = 2075` (pot 1250 plus the 825 uncalled bet returned), `payout_a = 0`, `net_a = -625`, `net_b = +625`, `payout_a + payout_b = 2075 = contrib_a + contrib_b`; finishing stacks 19,375 (villain) and 20,625 (hero). The deal gives the big blind `deals.hole_bb = Kc7c` and the button `hole_btn = AhQd`, and `v_hand_holes` maps them to side A and side B through `button_side`. `data_use = no_export` (the session default; the human has not consented). Facts rows (read back from the database): hero (side B) `vpip=1, pfr=1, cbet_opp=1, cbet=1`; villain (side A) `vpip=1, pfr=0, ftcb_opp=1, ftcb=0, ftb_turn_opp=1, ftb_turn=1, wtsd_opp=1, wtsd=0`. Replaying the rows through PokerKit and the factory of section 3.6 reproduces the same stacks, `v_ui_hands` shows the human only `Kc7c` and the board `Ks9h4c` then `Ks9h4cTs` as it was dealt, and every AT block returns zero rows for the hand loaded alone (executed), except AT-14, which needs the ledger and reports the promoted model that has no evaluation in this one-hand database.

Draws of the three hero decisions, `deal_key = "8123456789012345678:48"`, real `u1-v1` values (section 3.4): seq 2 (prefix `""`) `rng_m = 8589507412707594`, `k = 95`; seq 5 (prefix `raise:250/call/check`) `rng_m = 6929655773793941`, `k = 76`; seq 8 (prefix `raise:250/call/check/bet:375/call/check`) `rng_m = 5575026890513757`, `u = 0.6189523216752765`, `k = 61`.

Decision rows for seq 8 (shapes as stored; the draw, token and tolerance values are executed, the EVs and the mix are illustrative): `bot_decisions(model_version_id='q35-4b-sft-v1', tier='B', mode='table', solver_visible=1, rng_algo='u1-v1', rng_deal_key='8123456789012345678:48', rng_m=5575026890513757, rng_k=61, llm_token='bet:825', final_token='bet:825')`; `reasoning(reasoning_kind='llm_think', stated_mix_json='[["check",45],["bet:825",55],["allin:19375",0]]', stated_action_consistent=1, override_applied=0)` (the integer-percent cumulative sums are 45, 100, 100, and the first exceeding `k = 61` is `bet:825`); `solver_audit(audit_kind='live_check', status='ok', best_action='bet:825', best_ev_bb=5.1, checked_action='bet:825', checked_ev_bb=5.1, checked_freq=0.55, root_pot_chips=1250, achieved_exploitability_chips=8.7, big_blind_chips=100, tolerance_bb=0.087, x_threshold_bb=0.3, draw_action='bet:825')`, giving `ev_loss_bb = 0`, `in_support = 1`, a generated exploitability of 0.0070 of pot (8.7 / 1250 = 0.00696) against a target of 0.01 (12.5 / 1250) and `x_threshold_bb = max(0.3, 2 * 0.087) = 0.3`; `solver_audit_actions` rows `(0,'check',0.45,5.0)`, `(1,'bet:825',0.55,5.1)`, `(2,'allin:19375',0.00,1.2)`. The continuous draw `u = 0.6189` over the frequencies `[0.45, 0.55, 0]` also selects `bet:825` (first cumulative frequency above `u`).

## 13. Versioning and migrations

- `PRAGMA user_version` is the major version (1 here); `schema_meta.schema_version` is `hh-MAJOR.MINOR.PATCH`. `hh-1.2.0` is a pre-freeze revision; no deployed database exists, so it is not a migration.
- Minor and patch changes are additive and forward-only: new nullable columns, new tables, new views, new indexes, new `CHECK`-free value additions via a table rebuild only when a CHECK list must grow. Migrations live in `db/migrations/NNNN_<name>.sql`, are applied in order inside one transaction with `PRAGMA foreign_key_check` afterwards, and are recorded in `schema_meta` (`migration_NNNN`).
- Changing a statistic definition bumps `facts_version` and requires the rebuild of section 6. Adding a value to a CHECK list (new `kind`, new `audit_kind`, a new audit `status`) is a table rebuild: create-copy-rename, tested by PT-14. Claim types and verdicts, metric names and parse codes are owned by sibling specs and are not CHECK lists here, so their changes need no migration (`eval_metrics` rows are added with `register_metric`).
- A change to the deal algorithm adds a new `deal_algo` string; old `deals` rows stay valid because `deck_order` is stored. A change to the decision-draw algorithm adds a new `rng_algo` string. A change to the engine factory (3.6) adds a new `schema_meta.engine_factory` string.
- Spec changes after the Stage 0a freeze need a version bump here, a migration, and a passing PT-14.

## 14. Acceptance tests

### 14.1 SQL checks (a check passes when it returns zero rows)

Ship as `tests/hh/acceptance.sql` in the block format shown (a line `-- AT-nn <title>`, optional comment lines, then exactly one statement) and run by a pytest parametrised over the blocks (split on the regex `^-- (AT-\d+[a-z]?) (.*)$`), against a database built from the archive and against the fixed-seed synthetic corpus of section 14.3.

```sql
-- Each block is one automated check: a line '-- AT-nn <title>' followed by one SELECT. A check PASSES when its query returns zero rows.
-- (tests/hh/acceptance.sql block format: split on lines matching ^-- (AT-\d+[a-z]?) (.*)$, one statement per block.)

-- AT-01 chip conservation recomputed from actions (contrib equals the sum of chips_added, per side)
SELECT h.hand_id FROM hands h WHERE h.status = 'complete' AND (
  h.contrib_a <> (SELECT COALESCE(SUM(chips_added), 0) FROM actions a WHERE a.hand_id = h.hand_id AND a.actor_side = 'A') OR
  h.contrib_b <> (SELECT COALESCE(SUM(chips_added), 0) FROM actions a WHERE a.hand_id = h.hand_id AND a.actor_side = 'B'));

-- AT-02 pot_before is the running sum of chips_added; stack_before is start stack minus own running sum
SELECT a.action_id FROM actions a JOIN hands h USING (hand_id) WHERE
  a.pot_before <> (SELECT COALESCE(SUM(p.chips_added), 0) FROM actions p WHERE p.hand_id = a.hand_id AND p.seq < a.seq) OR
  a.stack_before <> CASE a.actor_side WHEN 'A' THEN h.start_stack_a ELSE h.start_stack_b END
      - (SELECT COALESCE(SUM(p.chips_added), 0) FROM actions p
         WHERE p.hand_id = a.hand_id AND p.seq < a.seq AND p.actor_side = a.actor_side);

-- AT-03 every locally generated deck is a permutation of the 52 cards
WITH RECURSIVE n(i) AS (SELECT 0 UNION ALL SELECT i + 1 FROM n WHERE i < 51)
SELECT deal_id FROM deals, n WHERE deal_algo <> 'external'
GROUP BY deal_id HAVING COUNT(DISTINCT substr(deck_order, 2 * i + 1, 2)) <> 52;

-- AT-03b external deals: every card is a full card or '??', and the known cards (positions 1-9) are distinct
WITH RECURSIVE n(i) AS (SELECT 0 UNION ALL SELECT i + 1 FROM n WHERE i < 8)
SELECT deal_id FROM deals, n WHERE deal_algo = 'external'
GROUP BY deal_id
HAVING COUNT(DISTINCT CASE WHEN substr(deck_order, 2 * i + 1, 2) <> '??' THEN substr(deck_order, 2 * i + 1, 2) END)
         <> SUM(substr(deck_order, 2 * i + 1, 2) <> '??')
    OR SUM(instr(substr(deck_order, 2 * i + 1, 2), '?') > 0 AND substr(deck_order, 2 * i + 1, 2) <> '??') > 0;

-- AT-04 recorded board is the prefix of the deal's board; every action carries the hand's menu
SELECT h.hand_id FROM hands h JOIN deals d USING (deal_id)
WHERE h.board <> substr(d.flop || d.turn || d.river, 1, 2 * h.board_dealt)
   OR EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = h.hand_id AND a.menu_id <> h.menu_id);

-- AT-05 hand_no is contiguous within a session (aborted hands count: they keep their number and stay in the archive)
SELECT session_id FROM hands GROUP BY session_id HAVING MAX(hand_no) <> COUNT(*) OR MIN(hand_no) <> 1;

-- AT-06 every bot-player action has exactly one bot_decisions row; human/scripted/external actions have none
SELECT a.action_id FROM actions a JOIN players p ON p.player_id = a.actor_player_id
LEFT JOIN bot_decisions bd ON bd.action_id = a.action_id
WHERE a.kind NOT IN ('post_sb','post_bb')
  AND ((p.kind = 'bot') <> (bd.action_id IS NOT NULL));

-- AT-07 decision model/tier agree with the player, and tier matches model kind (A/B -> llm, C -> solverbot)
SELECT bd.action_id FROM bot_decisions bd JOIN actions a USING (action_id)
JOIN players p ON p.player_id = a.actor_player_id JOIN model_versions m ON m.model_version_id = bd.model_version_id
WHERE bd.model_version_id <> p.model_version_id OR bd.tier <> p.agent_tier
   OR (bd.tier IN ('A','B') AND m.kind <> 'llm') OR (bd.tier = 'C' AND m.kind <> 'solverbot');

-- AT-08 reasoning rows exist for every decision; claim counters equal claim_checks (PASS / FAIL / UNVERIFIABLE / EST + EST_UNSCORED verdicts of faithfulness_checks.md 5.2, upper case);
--       the played token differs from the LLM token only through an override, a fallback or a Tier A repair (no silent change), and a
--       fallback matches its parse status.  An override whose draw happens to equal the LLM token is still an override (its reason holds).
SELECT bd.action_id FROM bot_decisions bd LEFT JOIN reasoning r ON r.action_id = bd.action_id WHERE r.action_id IS NULL
UNION
SELECT r.action_id FROM reasoning r JOIN bot_decisions bd ON bd.action_id = r.action_id WHERE
     r.n_claims <> (SELECT COUNT(*) FROM claim_checks c WHERE c.action_id = r.action_id)
  OR r.n_verified <> (SELECT COUNT(*) FROM claim_checks c WHERE c.action_id = r.action_id AND c.verdict = 'PASS')
  OR r.n_contradicted <> (SELECT COUNT(*) FROM claim_checks c WHERE c.action_id = r.action_id AND c.verdict = 'FAIL')
  OR (r.override_applied = 0 AND r.fallback_applied = 0 AND bd.repaired = 0 AND bd.llm_token IS NOT NULL AND bd.llm_token <> bd.final_token)
  OR (r.fallback_applied = 1 AND r.fallback_reason <> 'oracle_unavailable' AND bd.parse_status <> r.fallback_reason)   -- an oracle outage is not a parse event
  OR (r.fallback_applied = 0 AND r.override_applied = 0 AND bd.parse_status IN ('unparseable','illegal','timeout'))    -- a Tier B illegal or unparseable output is an ILLEGAL override
  OR (r.override_applied = 1 AND r.override_reason = 'ILLEGAL' AND bd.parse_status NOT IN ('unparseable','illegal'))
  OR r.n_unverifiable <> (SELECT COUNT(*) FROM claim_checks c WHERE c.action_id = r.action_id AND c.verdict = 'UNVERIFIABLE')
  OR r.n_est <> (SELECT COUNT(*) FROM claim_checks c WHERE c.action_id = r.action_id AND c.verdict IN ('EST','EST_UNSCORED'));

-- AT-09 answered solver audits (status ok or cache_nearest): mix rows sum to 1 (tolerance 1e-3); the checked action is one of them with the
--       stored frequency and EV; best_ev_bb is the maximum EV of the rows.  Audits with status timeout or error have no mix rows.
SELECT sa.audit_id FROM solver_audit sa
WHERE sa.status IN ('ok','cache_nearest') AND (
      ABS(1.0 - COALESCE((SELECT SUM(freq) FROM solver_audit_actions x WHERE x.audit_id = sa.audit_id), 0)) > 1e-3
   OR NOT EXISTS (SELECT 1 FROM solver_audit_actions x WHERE x.audit_id = sa.audit_id AND x.token = sa.checked_action
                  AND (sa.checked_freq IS NULL OR ABS(x.freq - sa.checked_freq) < 1e-6)
                  AND (sa.checked_ev_bb IS NULL OR ABS(x.ev_bb - sa.checked_ev_bb) < 1e-6))
   OR ABS(sa.best_ev_bb - (SELECT MAX(ev_bb) FROM solver_audit_actions x WHERE x.audit_id = sa.audit_id)) > 1e-6)
UNION
SELECT sa.audit_id FROM solver_audit sa
WHERE sa.status IN ('timeout','error') AND EXISTS (SELECT 1 FROM solver_audit_actions x WHERE x.audit_id = sa.audit_id)
UNION
-- integer mix of an answered Tier B live_check: mix_pct present, sums to 100, zero exactly where freq is 0 or rounded away (mix_pct > 0 implies in_support)
SELECT sa.audit_id FROM solver_audit sa JOIN bot_decisions bd ON bd.action_id = sa.action_id
WHERE sa.audit_kind = 'live_check' AND bd.tier = 'B' AND sa.status = 'ok' AND (
      (SELECT SUM(x.mix_pct) FROM solver_audit_actions x WHERE x.audit_id = sa.audit_id) IS NOT 100
   OR EXISTS (SELECT 1 FROM solver_audit_actions x WHERE x.audit_id = sa.audit_id AND x.mix_pct > 0 AND x.in_support = 0));

-- AT-10 duplicate pairs resolve: complete pairs have two complete hands on the pair's deal; no hand is in two pairs;
--       the match's player_x/player_y fit the pair kind (card_swap: the two players of hand1; replay: X is hand1 side A);
--       no pair uses an external deal
SELECT p.pair_id FROM duplicate_pairs p
LEFT JOIN hands h1 ON h1.hand_id = p.hand1_id LEFT JOIN hands h2 ON h2.hand_id = p.hand2_id
WHERE p.status = 'complete' AND (h1.status <> 'complete' OR h2.status IS NOT 'complete'
      OR h1.deal_id <> p.deal_id OR h2.deal_id <> p.deal_id)
UNION
SELECT p.pair_id FROM duplicate_pairs p JOIN duplicate_pairs q
  ON p.pair_id <> q.pair_id AND (p.hand1_id = q.hand2_id OR p.hand2_id = q.hand1_id)
UNION
SELECT p.pair_id FROM duplicate_pairs p JOIN duplicate_matches m ON m.match_id = p.match_id JOIN hands h1 ON h1.hand_id = p.hand1_id
WHERE (p.pair_kind = 'card_swap' AND NOT ((h1.player_a_id = m.player_x_id AND h1.player_b_id = m.player_y_id)
                                       OR (h1.player_a_id = m.player_y_id AND h1.player_b_id = m.player_x_id)))
   OR (p.pair_kind = 'replay' AND h1.player_a_id <> m.player_x_id)
UNION
SELECT p.pair_id FROM duplicate_pairs p JOIN deals d ON d.deal_id = p.deal_id WHERE d.deal_algo = 'external';

-- AT-11 stats reproducible: facts rebuilt from actions equal the stored facts, both directions.  The column list is hh.facts.COLUMNS
--       (explicit, never SELECT *), so a migration that adds a column on one side fails here instead of misaligning data.
SELECT 'missing_or_stale', hand_id, side FROM (
  SELECT hand_id, side, player_id, is_button, vpip, pfr, threebet_opp, threebet, f3b_opp, f3b, cbet_opp, cbet, ftcb_opp, ftcb,
         ftb_turn_opp, ftb_turn, ftb_river_opp, ftb_river, wtsd_opp, wtsd, wsd, net_chips, facts_version FROM v_player_hand_facts_src
  EXCEPT
  SELECT hand_id, side, player_id, is_button, vpip, pfr, threebet_opp, threebet, f3b_opp, f3b, cbet_opp, cbet, ftcb_opp, ftcb,
         ftb_turn_opp, ftb_turn, ftb_river_opp, ftb_river, wtsd_opp, wtsd, wsd, net_chips, facts_version FROM player_hand_facts)
UNION ALL
SELECT 'orphan_or_stale', hand_id, side FROM (
  SELECT hand_id, side, player_id, is_button, vpip, pfr, threebet_opp, threebet, f3b_opp, f3b, cbet_opp, cbet, ftcb_opp, ftcb,
         ftb_turn_opp, ftb_turn, ftb_river_opp, ftb_river, wtsd_opp, wtsd, wsd, net_chips, facts_version FROM player_hand_facts
  EXCEPT
  SELECT hand_id, side, player_id, is_button, vpip, pfr, threebet_opp, threebet, f3b_opp, f3b, cbet_opp, cbet, ftcb_opp, ftcb,
         ftb_turn_opp, ftb_turn, ftb_river_opp, ftb_river, wtsd_opp, wtsd, wsd, net_chips, facts_version FROM v_player_hand_facts_src);

-- AT-12 no non-trainable hand and no held-out spot or cluster feeds an sft/dagger dataset: logged sources (checked against
--       bot_decisions and solver_audit spot ids) and dataset_spots (synthetic spots included)
SELECT 'source', ds.dataset_id, ds.action_id FROM dataset_sources ds
JOIN datasets d ON d.dataset_id = ds.dataset_id JOIN actions a ON a.action_id = ds.action_id
WHERE d.kind IN ('sft','dagger') AND (
      NOT EXISTS (SELECT 1 FROM v_trainable_hands t WHERE t.hand_id = a.hand_id)
   OR EXISTS (SELECT 1 FROM bot_decisions bd JOIN heldout_spots hs
              ON hs.spot_hash = bd.spot_hash OR (hs.spot_hash IS NULL AND hs.board_cluster_id = bd.board_cluster_id)
              WHERE bd.action_id = a.action_id)
   OR EXISTS (SELECT 1 FROM solver_audit sa JOIN heldout_spots hs
              ON hs.spot_hash = sa.spot_hash OR (hs.spot_hash IS NULL AND hs.board_cluster_id = sa.board_cluster_id)
              WHERE sa.action_id = a.action_id))
UNION ALL
SELECT 'spot', sp.dataset_id, sp.spot_hash FROM dataset_spots sp JOIN datasets d ON d.dataset_id = sp.dataset_id
WHERE d.kind IN ('sft','dagger') AND (
      EXISTS (SELECT 1 FROM heldout_spots hs
              WHERE hs.spot_hash = sp.spot_hash OR (hs.spot_hash IS NULL AND hs.board_cluster_id = sp.board_cluster_id))
   OR (sp.source_action_id IS NOT NULL AND NOT EXISTS (
         SELECT 1 FROM actions a JOIN v_trainable_hands t ON t.hand_id = a.hand_id WHERE a.action_id = sp.source_action_id)));

-- AT-13 disclosure: nothing visible while a duplicate pair is OPEN or in a 'none' session; no summary without a passed leak
--       filter; no think text in 'live_summary' sessions or for an actor whose cards were not shown or outside a showdown
--       (coach sessions excepted); and a void or complete pair releases the hold (no hidden-forever summaries)
SELECT v.action_id FROM v_reasoning_visible v JOIN actions a ON a.action_id = v.action_id
JOIN hands h ON h.hand_id = a.hand_id JOIN reasoning r ON r.action_id = v.action_id
WHERE (v.disclosure_mode = 'none' AND (v.public_summary IS NOT NULL OR v.think_full IS NOT NULL))
   OR (EXISTS (SELECT 1 FROM duplicate_pairs p WHERE (p.hand1_id = v.hand_id OR p.hand2_id = v.hand_id) AND p.status = 'open')
       AND (v.public_summary IS NOT NULL OR v.think_full IS NOT NULL))
   OR (v.public_summary IS NOT NULL AND r.summary_leak_ok IS NOT 1)
   OR (v.think_full IS NOT NULL AND v.disclosure_mode = 'live_summary')
   OR (v.think_full IS NOT NULL AND v.disclosure_mode <> 'coach'
       AND NOT ((a.actor_side = 'A' AND h.shown_a = 1) OR (a.actor_side = 'B' AND h.shown_b = 1)))
   OR (v.think_full IS NOT NULL AND v.disclosure_mode <> 'coach' AND NOT (h.status = 'complete' AND h.terminal = 'showdown'))
   OR (v.public_summary IS NULL AND r.public_summary IS NOT NULL AND r.summary_leak_ok = 1 AND v.disclosure_mode <> 'none'
       AND NOT EXISTS (SELECT 1 FROM duplicate_pairs p WHERE (p.hand1_id = v.hand_id OR p.hand2_id = v.hand_id) AND p.status = 'open'));

-- AT-14 ledger completeness: every run has a real commit; promoted LLMs have a train run and an eval; a promoted model's
--       training run and promotion gate run were not made from a dirty working tree
SELECT 'run', run_id FROM runs WHERE git_commit IN ('', 'unknown')
UNION ALL
SELECT 'model', model_version_id FROM model_versions m WHERE m.status = 'promoted' AND m.kind = 'llm'
  AND (m.train_run_id IS NULL OR NOT EXISTS (SELECT 1 FROM model_evals e WHERE e.model_version_id = m.model_version_id))
UNION ALL
SELECT 'dirty_train', m.model_version_id FROM model_versions m JOIN runs r ON r.run_id = m.train_run_id
  WHERE m.status = 'promoted' AND r.git_dirty = 1
UNION ALL
SELECT 'dirty_gate', s.model_version_id FROM model_status_history s JOIN runs r ON r.run_id = s.gate_run_id
  WHERE s.new_status = 'promoted' AND r.git_dirty = 1;

-- AT-15 hand timestamps are sane (ended >= started); wall-clock stamps are display data, so a failure is investigated, never used to reject ingest
SELECT hand_id FROM hands WHERE ended_at_ms IS NOT NULL AND ended_at_ms < started_at_ms;

-- AT-16 translation contract (needs the translator or its stub, section 14.3): non-post rows carry a token and a street-local
--       node_path that ends with the token; tokens are at most 24 characters; exact/inserted tokens match the action's family;
--       map_err_pot_frac recomputes from raw and mapped amounts; a call that is not native is a limp (the table CHECK fixes street,
--       level and seat; this adds to_call = big blind - small blind)
SELECT action_id FROM actions WHERE kind NOT IN ('post_sb','post_bb') AND (translated_token IS NULL OR node_path IS NULL)
UNION
SELECT action_id FROM actions WHERE translated_token IS NOT NULL
  AND (length(translated_token) > 24 OR NOT (node_path = translated_token OR node_path LIKE '% ' || translated_token))
UNION
SELECT action_id FROM actions WHERE translation_kind IN ('exact','inserted_live') AND (
     (kind IN ('fold','check','call') AND translated_token <> kind)
  OR (kind IN ('bet','raise') AND is_all_in = 0 AND translated_token NOT LIKE kind || ':%')
  OR (kind IN ('bet','raise') AND is_all_in = 1 AND translated_token NOT LIKE 'allin:%'))
UNION
SELECT action_id FROM actions WHERE mapped_amount_to IS NOT NULL
  AND ABS(map_err_pot_frac - ABS(raw_amount_to - mapped_amount_to) * 1.0 / pot_before) > 1e-9
UNION
SELECT a.action_id FROM actions a JOIN hands h ON h.hand_id = a.hand_id JOIN game_configs g ON g.game_config_id = h.game_config_id
WHERE a.kind = 'call' AND a.translation_kind <> 'not_applicable' AND a.to_call_before <> g.big_blind - g.small_blind;

-- AT-17 data-use predicates: a hand is never looser than its session default or its players (human without consent -> no_export,
--       external -> not train_ok); order train_ok < eval_only < no_export
SELECT h.hand_id FROM hands h JOIN sessions s ON s.session_id = h.session_id WHERE
     (EXISTS (SELECT 1 FROM players p WHERE p.player_id IN (h.player_a_id, h.player_b_id) AND p.kind = 'human' AND p.export_consent = 0)
      AND h.data_use <> 'no_export')
  OR (EXISTS (SELECT 1 FROM players p WHERE p.player_id IN (h.player_a_id, h.player_b_id) AND p.kind = 'external')
      AND h.data_use = 'train_ok')
  OR (CASE h.data_use WHEN 'no_export' THEN 2 WHEN 'eval_only' THEN 1 ELSE 0 END
      < CASE s.data_use_default WHEN 'no_export' THEN 2 WHEN 'eval_only' THEN 1 ELSE 0 END);

-- AT-18 override audit: every Tier B override has a live_check with a threshold and draw_action = final_token whose reason is
--       true (ILLEGAL: the parse status is unparseable or illegal; OUT_OF_SUPPORT: the check's in_support = 0; EV_LOSS: loss above the threshold) and respects the
--       precedence ILLEGAL > OUT_OF_SUPPORT > EV_LOSS; every answered (status ok) Tier B live_check that violates the rule (outside support or loss above x) was overridden or fell back
SELECT r.action_id FROM reasoning r JOIN bot_decisions bd ON bd.action_id = r.action_id
WHERE r.override_applied = 1 AND NOT EXISTS (
  SELECT 1 FROM solver_audit sa WHERE sa.action_id = r.action_id AND sa.audit_kind = 'live_check' AND sa.status = 'ok'
    AND sa.x_threshold_bb IS NOT NULL AND sa.draw_action = bd.final_token
    AND ((r.override_reason = 'ILLEGAL' AND bd.parse_status IN ('unparseable','illegal'))
      OR (r.override_reason = 'OUT_OF_SUPPORT' AND bd.parse_status = 'ok' AND sa.in_support = 0)
      OR (r.override_reason = 'EV_LOSS' AND bd.parse_status = 'ok' AND sa.ev_loss_bb > sa.x_threshold_bb)))
UNION
SELECT sa.action_id FROM solver_audit sa
JOIN bot_decisions bd ON bd.action_id = sa.action_id JOIN reasoning r ON r.action_id = sa.action_id
WHERE sa.audit_kind = 'live_check' AND sa.status = 'ok' AND bd.tier = 'B' AND r.override_applied = 0 AND r.fallback_applied = 0
  AND (sa.in_support = 0 OR sa.ev_loss_bb > sa.x_threshold_bb);

-- AT-19 live-check completeness and Tier A purity: every Tier B/C decision has a live_check row (any status: a timeout is recorded, not skipped),
--       an answered Tier B live_check has a threshold, Tier A has no live_check (a Tier A decision never consults the solver at play time)
SELECT bd.action_id FROM bot_decisions bd WHERE bd.tier IN ('B','C')
  AND NOT EXISTS (SELECT 1 FROM solver_audit sa WHERE sa.action_id = bd.action_id AND sa.audit_kind = 'live_check')
UNION
SELECT bd.action_id FROM bot_decisions bd WHERE bd.tier = 'B'
  AND EXISTS (SELECT 1 FROM solver_audit sa WHERE sa.action_id = bd.action_id AND sa.audit_kind = 'live_check'
              AND sa.status = 'ok' AND sa.x_threshold_bb IS NULL)
UNION
SELECT bd.action_id FROM bot_decisions bd WHERE bd.tier = 'A'
  AND EXISTS (SELECT 1 FROM solver_audit sa WHERE sa.action_id = bd.action_id AND sa.audit_kind = 'live_check');

-- AT-20 hand header agrees with its session, config and players; hand_uid follows the formula; stacks equal the config stack
SELECT h.hand_id FROM hands h JOIN sessions s ON s.session_id = h.session_id JOIN game_configs g ON g.game_config_id = h.game_config_id
WHERE h.game_config_id <> s.game_config_id OR h.start_stack_a <> g.stack_chips
   OR h.hand_uid <> s.session_uid || '-h' || h.hand_no
   OR NOT EXISTS (SELECT 1 FROM session_players sp WHERE sp.session_id = h.session_id AND sp.player_id = h.player_a_id)
   OR NOT EXISTS (SELECT 1 FROM session_players sp WHERE sp.session_id = h.session_id AND sp.player_id = h.player_b_id);

-- AT-21 action structure recomputed in SQL: seq is contiguous from 0; seq 0/1 are the blind posts by the right sides and
--       amounts; is_all_in iff the stack is spent; to_call_before, aggr_level_before, amount_to and the kind follow from earlier rows
SELECT 'seq_gap', hand_id FROM actions GROUP BY hand_id HAVING MIN(seq) <> 0 OR MAX(seq) + 1 <> COUNT(*)
UNION ALL
SELECT 'posts', h.hand_id FROM hands h JOIN game_configs g ON g.game_config_id = h.game_config_id
WHERE NOT EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = h.hand_id AND a.seq = 0 AND a.kind = 'post_sb'
                  AND a.actor_side = h.button_side AND a.chips_added = g.small_blind AND a.street = 'preflop')
   OR NOT EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = h.hand_id AND a.seq = 1 AND a.kind = 'post_bb'
                  AND a.actor_side <> h.button_side AND a.chips_added = g.big_blind AND a.street = 'preflop')
UNION ALL
SELECT 'post_kind', a.action_id FROM actions a
WHERE (a.kind IN ('post_sb','post_bb')) <> (a.seq < 2)
UNION ALL
SELECT 'all_in_flag', a.action_id FROM actions a
WHERE a.kind NOT IN ('post_sb','post_bb') AND (a.is_all_in = 1) <> (a.chips_added = a.stack_before)
UNION ALL
SELECT 'to_call', a.action_id FROM actions a WHERE a.kind NOT IN ('post_sb','post_bb') AND a.to_call_before <>
  MAX(0, (SELECT COALESCE(SUM(p.chips_added), 0) FROM actions p WHERE p.hand_id = a.hand_id AND p.street = a.street
          AND p.seq < a.seq AND p.actor_side <> a.actor_side)
       - (SELECT COALESCE(SUM(p.chips_added), 0) FROM actions p WHERE p.hand_id = a.hand_id AND p.street = a.street
          AND p.seq < a.seq AND p.actor_side = a.actor_side))
UNION ALL
SELECT 'aggr_level', a.action_id FROM actions a WHERE a.kind NOT IN ('post_sb','post_bb') AND a.aggr_level_before <>
  (SELECT COUNT(*) FROM actions p WHERE p.hand_id = a.hand_id AND p.street = a.street AND p.seq < a.seq AND p.kind IN ('bet','raise'))
UNION ALL
SELECT 'amount_to', a.action_id FROM actions a WHERE a.amount_to IS NOT NULL AND a.amount_to <>
  a.chips_added + (SELECT COALESCE(SUM(p.chips_added), 0) FROM actions p WHERE p.hand_id = a.hand_id AND p.street = a.street
                   AND p.seq < a.seq AND p.actor_side = a.actor_side)
UNION ALL
SELECT 'kind', a.action_id FROM actions a WHERE a.kind NOT IN ('post_sb','post_bb') AND NOT (
     (a.kind = 'check' AND a.to_call_before = 0)
  OR (a.kind = 'fold'  AND a.to_call_before > 0)
  OR (a.kind = 'call'  AND a.to_call_before > 0 AND a.chips_added = a.to_call_before)
  OR (a.kind = 'bet'   AND a.street <> 'preflop' AND a.aggr_level_before = 0 AND a.to_call_before = 0 AND a.chips_added > 0)
  OR (a.kind = 'raise' AND (a.street = 'preflop' OR a.aggr_level_before > 0) AND a.chips_added > a.to_call_before));

-- AT-22 showdown policy SD1: every engine-generated showdown shows both hands; a fold hand shows nothing
SELECT h.hand_id FROM hands h WHERE h.status = 'complete' AND h.terminal = 'showdown' AND (h.shown_a = 0 OR h.shown_b = 0)
  AND NOT EXISTS (SELECT 1 FROM players p WHERE p.player_id IN (h.player_a_id, h.player_b_id) AND p.kind = 'external')
UNION
SELECT h.hand_id FROM hands h WHERE h.terminal = 'fold' AND (h.shown_a = 1 OR h.shown_b = 1);

-- AT-23 solver_audit derived fields: tolerance_bb recomputes from the exploitability (non-preflop sources), the Tier B
--       threshold recomputes from the player's agent_config, the audit spot equals the decision spot, and no purified
--       frequency lies in (0, purify_min_freq)
SELECT sa.audit_id FROM solver_audit sa
JOIN actions a ON a.action_id = sa.action_id JOIN players p ON p.player_id = a.actor_player_id
LEFT JOIN bot_decisions bd ON bd.action_id = sa.action_id
WHERE (sa.solve_source <> 'preflop_cfr' AND sa.tolerance_bb IS NOT NULL
       AND ABS(sa.tolerance_bb - sa.achieved_exploitability_chips / sa.big_blind_chips) > 1e-9)
   OR (sa.x_threshold_bb IS NOT NULL AND ABS(sa.x_threshold_bb
         - MAX(json_extract(p.agent_config_json, '$.x_floor_bb'),
               json_extract(p.agent_config_json, '$.x_tolerance_mult') * sa.tolerance_bb)) > 1e-9)
   OR (bd.action_id IS NOT NULL AND (sa.spot_hash <> bd.spot_hash OR sa.board_cluster_id <> bd.board_cluster_id))
   OR EXISTS (SELECT 1 FROM solver_audit_actions x WHERE x.audit_id = sa.audit_id AND sa.purify_min_freq IS NOT NULL
              AND x.freq > 0 AND x.freq < sa.purify_min_freq - 1e-12);

-- AT-24 all-in runout flag: set iff both sides ended all-in and a board card was dealt after the last action's street;
--       a complete local hand with an all-in runout carries allin_ev_net_a (the trigger enforces it, this catches a rebuilt database that lost it)
SELECT h.hand_id FROM hands h WHERE h.status = 'complete' AND h.all_in_runout <> (
  h.contrib_a = h.start_stack_a AND h.contrib_b = h.start_stack_b
  AND h.board_dealt > (SELECT CASE a.street WHEN 'preflop' THEN 0 WHEN 'flop' THEN 3 WHEN 'turn' THEN 4 ELSE 5 END
                       FROM actions a WHERE a.hand_id = h.hand_id ORDER BY a.seq DESC LIMIT 1))
UNION
SELECT h.hand_id FROM hands h JOIN deals d ON d.deal_id = h.deal_id
WHERE h.status = 'complete' AND h.all_in_runout = 1 AND h.allin_ev_net_a IS NULL AND d.deal_algo <> 'external';

-- AT-25 stated mix is [[token, int percent], ...] summing to 100 with non-negative integers, and stated_action_consistent
--       equals the recomputation first-token-with-cumulative > rng_k (prompt_template_v1.md 5)
WITH m AS (
  SELECT r.action_id, CAST(j.key AS INTEGER) AS i, json_extract(j.value, '$[0]') AS tok, json_extract(j.value, '$[1]') AS pct,
         json_type(j.value, '$[1]') AS ptype
  FROM reasoning r, json_each(r.stated_mix_json) j WHERE r.stated_mix_json IS NOT NULL),
c AS (SELECT action_id, i, tok, pct, ptype, SUM(pct) OVER (PARTITION BY action_id ORDER BY i) AS cum FROM m),
picked AS (SELECT c.action_id, c.tok FROM c JOIN bot_decisions bd ON bd.action_id = c.action_id
           WHERE c.cum > bd.rng_k AND c.i = (SELECT MIN(c2.i) FROM c c2 WHERE c2.action_id = c.action_id AND c2.cum > bd.rng_k))
SELECT 'mix_shape', action_id FROM c GROUP BY action_id
  HAVING SUM(pct) <> 100 OR MIN(pct) < 0 OR SUM(ptype <> 'integer') > 0
UNION ALL
SELECT 'consistency', r.action_id FROM reasoning r JOIN bot_decisions bd ON bd.action_id = r.action_id
LEFT JOIN picked pk ON pk.action_id = r.action_id
WHERE r.stated_mix_json IS NOT NULL AND r.stated_action_consistent IS NOT (pk.tok = bd.final_token);

-- AT-26 hash formats: held-out and dataset spot hashes are 32 lowercase hex characters; cluster ids are non-empty
SELECT 'heldout', heldout_id FROM heldout_spots
WHERE (spot_hash IS NOT NULL AND (length(spot_hash) <> 32 OR spot_hash GLOB '*[^0-9a-f]*')) OR board_cluster_id = ''
UNION ALL
SELECT 'dataset_spot', dataset_id FROM dataset_spots
WHERE length(spot_hash) <> 32 OR spot_hash GLOB '*[^0-9a-f]*' OR board_cluster_id = '';

-- AT-27 terminal consistency: a fold hand ends with exactly one fold as its last action; a showdown hand has a full board
--       and no fold; an all-in runout is a showdown
SELECT h.hand_id FROM hands h WHERE h.status = 'complete' AND (
     (h.terminal = 'fold' AND ((SELECT kind FROM actions a WHERE a.hand_id = h.hand_id ORDER BY a.seq DESC LIMIT 1) <> 'fold'
                               OR (SELECT COUNT(*) FROM actions a WHERE a.hand_id = h.hand_id AND a.kind = 'fold') <> 1))
  OR (h.terminal = 'showdown' AND (h.board_dealt <> 5 OR EXISTS (SELECT 1 FROM actions a WHERE a.hand_id = h.hand_id AND a.kind = 'fold')))
  OR (h.all_in_runout = 1 AND h.terminal <> 'showdown'));

-- AT-28 translation trace (the stored xlate_kind -> translation_kind is the total function of action_translation.md 4.2; the node kind is the
--       token's kind; is_limp agrees with the 'limp' flag; with a translator >= v1 every non-blind action of a hand with an xlate_policy has a trace row)
SELECT a.action_id FROM action_translations t JOIN actions a ON a.action_id = t.action_id
WHERE a.translation_kind <> CASE t.xlate_kind
        WHEN 'native' THEN 'not_applicable' WHEN 'exact' THEN 'exact' WHEN 'snapped' THEN 'exact' WHEN 'inserted' THEN 'inserted_live'
        ELSE CASE WHEN EXISTS (SELECT 1 FROM json_each(a.flags_json) f WHERE f.value IN ('limp','min_raise','sub_menu','above_top'))
                  THEN 'fallback' ELSE 'nearest_node' END END
UNION
SELECT t.action_id FROM action_translations t JOIN actions a ON a.action_id = t.action_id
WHERE a.kind IN ('post_sb','post_bb')
   OR t.node_kind <> CASE WHEN a.translated_token LIKE '%:%' THEN substr(a.translated_token, 1, instr(a.translated_token, ':') - 1) ELSE a.translated_token END
   OR t.is_limp <> EXISTS (SELECT 1 FROM json_each(a.flags_json) f WHERE f.value = 'limp')
UNION
SELECT a.action_id FROM actions a JOIN hands h ON h.hand_id = a.hand_id
WHERE h.xlate_policy IS NOT NULL AND a.kind NOT IN ('post_sb','post_bb')
  AND NOT EXISTS (SELECT 1 FROM action_translations t WHERE t.action_id = a.action_id);

-- AT-29 the hand's menu is registered for the hand's game config (preflop sizes are absolute chips, so menu and depth go together)
SELECT h.hand_id FROM hands h
WHERE NOT EXISTS (SELECT 1 FROM game_config_menus m WHERE m.game_config_id = h.game_config_id AND m.menu_id = h.menu_id);

-- AT-30 sides and buttons, over hands that are not in a duplicate pair: within a session each player keeps one side, button_side alternates by
--       hand_no parity from sessions.first_button_side (hand_no 1 has the first button; aborted hands keep their number), and in a human_play session
--       the human is side A (so a replay pair can name the human as player_x)
WITH np AS (SELECT h.* FROM hands h WHERE NOT EXISTS (SELECT 1 FROM duplicate_pairs p WHERE h.hand_id IN (p.hand1_id, p.hand2_id)))
SELECT 'side_swap', session_id FROM np GROUP BY session_id HAVING COUNT(DISTINCT player_a_id) > 1 OR COUNT(DISTINCT player_b_id) > 1
UNION ALL
SELECT 'button', np.hand_id FROM np JOIN sessions s ON s.session_id = np.session_id
WHERE np.button_side <> CASE WHEN np.hand_no % 2 = 1 THEN s.first_button_side
                             ELSE CASE s.first_button_side WHEN 'A' THEN 'B' ELSE 'A' END END
UNION ALL
SELECT 'human_side', np.hand_id FROM np JOIN sessions s ON s.session_id = np.session_id
JOIN players pa ON pa.player_id = np.player_a_id JOIN players pb ON pb.player_id = np.player_b_id
WHERE s.kind = 'human_play' AND pa.kind <> 'human' AND pb.kind = 'human';

-- AT-31 no silent repeats: within a run a deal is played once, except by the legs of a duplicate pair (their hands are excluded here and
--       checked by AT-10) and by sessions flagged shared_deals
SELECT s.run_id, h.deal_id FROM hands h JOIN sessions s ON s.session_id = h.session_id
WHERE s.shared_deals = 0 AND NOT EXISTS (SELECT 1 FROM duplicate_pairs p WHERE h.hand_id IN (p.hand1_id, p.hand2_id))
GROUP BY s.run_id, h.deal_id HAVING COUNT(*) > 1;

-- AT-32 board_cluster_id is NULL exactly for preflop decisions and preflop audits
SELECT bd.action_id FROM bot_decisions bd JOIN actions a ON a.action_id = bd.action_id
WHERE (a.street = 'preflop') <> (bd.board_cluster_id IS NULL)
UNION
SELECT sa.audit_id FROM solver_audit sa JOIN actions a ON a.action_id = sa.action_id
WHERE (a.street = 'preflop') <> (sa.board_cluster_id IS NULL);

-- AT-33 selection and fallback policy by tier: an answered Tier C live_check plays its draw; a Tier A fallback is check-or-fold; a Tier B fallback with an answered
--       live_check (an LLM timeout) is the draw over its mix (and that draw is then the played token); an oracle outage plays the rung-3 heuristic in Tiers B and C
--       and never passes the LLM action through: every Tier B/C live_check with status timeout or error has a reasoning row with
--       fallback_reason 'oracle_unavailable' and fallback_policy 'heuristic', and conversely
SELECT sa.action_id FROM solver_audit sa JOIN bot_decisions bd ON bd.action_id = sa.action_id
WHERE bd.tier = 'C' AND sa.audit_kind = 'live_check' AND sa.status = 'ok' AND sa.draw_action <> bd.final_token
UNION
SELECT r.action_id FROM reasoning r JOIN bot_decisions bd ON bd.action_id = r.action_id
WHERE r.fallback_applied = 1 AND r.fallback_policy <> CASE
        WHEN r.fallback_reason = 'oracle_unavailable' THEN 'heuristic'
        WHEN bd.tier = 'B' AND EXISTS (SELECT 1 FROM solver_audit sa WHERE sa.action_id = r.action_id AND sa.audit_kind = 'live_check' AND sa.status = 'ok')
        THEN 'draw_solver_mix' ELSE 'check_or_fold' END
UNION
SELECT bd.action_id FROM bot_decisions bd JOIN solver_audit sa ON sa.action_id = bd.action_id AND sa.audit_kind = 'live_check'
LEFT JOIN reasoning r ON r.action_id = bd.action_id
WHERE bd.tier IN ('B','C') AND sa.status IN ('timeout','error')
  AND (r.fallback_applied IS NOT 1 OR r.fallback_reason IS NOT 'oracle_unavailable' OR r.fallback_policy IS NOT 'heuristic')
UNION
SELECT r.action_id FROM reasoning r JOIN bot_decisions bd ON bd.action_id = r.action_id
WHERE r.fallback_reason = 'oracle_unavailable' AND NOT EXISTS (
  SELECT 1 FROM solver_audit sa WHERE sa.action_id = r.action_id AND sa.audit_kind = 'live_check' AND sa.status IN ('timeout','error'))
UNION
SELECT r.action_id FROM reasoning r JOIN bot_decisions bd ON bd.action_id = r.action_id
JOIN solver_audit sa ON sa.action_id = r.action_id AND sa.audit_kind = 'live_check' AND sa.status = 'ok'
WHERE r.fallback_applied = 1 AND r.fallback_policy = 'draw_solver_mix' AND sa.draw_action <> bd.final_token;

-- AT-34 abandonment: a timeout action ends its session (no later hand) and a closed session says 'abandoned'
SELECT a.action_id FROM actions a JOIN hands h ON h.hand_id = a.hand_id JOIN sessions s ON s.session_id = h.session_id
WHERE a.input_channel = 'timeout'
  AND (EXISTS (SELECT 1 FROM hands h2 WHERE h2.session_id = h.session_id AND h2.hand_no > h.hand_no)
       OR (s.ended_at_ms IS NOT NULL AND s.end_reason IS NOT 'abandoned'));
```

### 14.2 Programmatic tests

| Id | Test | Pass condition |
|---|---|---|
| PT-01 | Replay: for every complete hand with a local deal rebuild a PokerKit state through the factory of 3.6 from `deals` + `actions` (F1, F2, F8, F9) and re-derive each non-post action's actor, `stack_before`, `pot_before`, `to_call_before`, `aggr_level_before`; hole cards are asserted right after dealing (cards 1-2 to index 0, 3-4 to index 1), `shown_*` from the showdown operations (the final `state.hole_cards` of the loser is empty, F9) | all equal to the stored values; final stacks equal `start - contrib + payout`; `state.payoffs` equals `net_a/net_b` through `button_side` |
| PT-02 | Deal determinism: regenerate every `sha256-fy-v1` deal from `(seed, index)`; check the conformance vector of section 3.2. **PT-02b**: seed 42, index 0 gives big blind (seat 0) `3sJc` and button (seat 1) `7sAs`, and the same hole cards per seat as `solverbot_mvp.md` 4.3 (its golden deck) | `deck_order` and `deck_sha256` equal for all; vector matches; each deck is a permutation (AT-03); the seat mapping equals the sibling's |
| PT-03 | PHH round trip with **warnings treated as errors**, both audiences: export every hand with `_holdem_llm_bot`, `HandHistory.loads`, iterate states. **PT-03b**: for the `human` audience, a case-insensitive scan of the file text and of every key finds none of the hand's `deal_seed`, `deal_index`, `run_uid`, any `rng`/`m`/`u`/`k` value, `deck_order`, and no unshown bot hole card (the `????` mask loads and replays) | final stacks equal `finishing_stacks` and the DB; action list equals the replay; hole cards equal `deals` in `analysis` exports; no warning; the scan is empty |
| PT-04 | ps-text round trip with PokerKit's `HandHistory.from_pokerstars` (header word `PokerStars`, seats BB 1 / button 2). **PT-04b**: PHH and text agree on who is who by player name and seat. **PT-04c**: the two export names of every hand differ (collision rule of 11.3) | final stacks minus start equal the net of the player of that name for every hand; importer `players` and `seats` equal the PHH ones |
| PT-05 | Archive round trip: export every table to typed records, ingest into an empty database in the order of 11.1, compare `hh.dump.canonical` (defined in 11.1) of both. **PT-05b**: the same with the archive files in shuffled order, a `player` record placed before its `model_version`, a `model_version` before its parent, and a mutable-column update (a run closed, a model promoted, a consent revoked) in a later record | canonical dumps equal; aborted hands included so `hand_no` stays contiguous; AT-01..AT-34 pass; the shuffled ingest gives the identical result; a record that changes an immutable column raises `ArchiveConflict` |
| PT-06 | Idempotency and recovery: ingest each packet twice; stream a hand with `begin_hand`/`append_action`/`deal_street` then send its packet; kill the writer mid-hand with `abort_after_s = 0`, including a pair leg; **abandonment**: a human timeout at the big blind's free option and one facing a bet; a crashed run | second ingest changes nothing; the streamed hand becomes complete from the packet; the interrupted hand becomes `aborted`, has no facts rows and appears in no view, its pair is `void` and the hold released; a late packet re-ingests it; the free-spot timeout is a `check`, the other a `fold`, every later decision of the abandoning human in that hand is a `timeout` row, no later hand is dealt and the session is `abandoned` (AT-34); the crashed run becomes `aborted` |
| PT-07 | Duplicate resolution: play 100 `card_swap` and 100 `replay` pairs, including an open and a void pair; swap `player_x_id` and `player_y_id` in a `card_swap` match | each pair resolves to two complete hands on one deal; `x_net_chips` negates under the swap; the old same-player-same-side relation is rejected by the trigger. **PT-07b**: (i) two identical **deterministic** policies (no randomness at all, including sizes) over 2,000 `card_swap` pairs give `x_net_chips = 0` on every pair while most single hands are non-zero; (ii) a card-dependent stochastic policy (strength from the 7-card category plus uniform noise of width 0.3, sizes drawn from `random.Random(seed ^ side)`, no common random numbers) over **20,000 pairs with fixed seed 20261017** gives `Var(pair score) / (2 Var(single-hand net)) < 0.5` | (i) exact zero; (ii) below 0.5 (threshold TBD-spike) |
| PT-08 | Stats reproducibility: independent Python implementation of section 7 over the raw actions, including the hand-written corner-case corpus (limp-raise, **a limp stored as `fallback` and as `inserted_live`**, all-in preflop, chop, walk) | equal to `player_hand_facts` for all columns; `DELETE` + rebuild leaves AT-11 empty |
| PT-09 | Retention: run the prune job of section 10 with an injected `now_ms` over a corpus aged beyond every window | only the listed columns become NULL; protected hands (`v_protected_hands`) keep their think text and the promoted lineage keeps its payloads; human and eval sessions keep their think text; an unreferenced blob younger than the shortest window survives; all AT blocks, `v_player_stats`, `v_session_results` unchanged |
| PT-10 | Data-use gates: an external hand written as `train_ok`, a non-consenting human hand, a consent revocation, a loosening update | stored as `eval_only` / `no_export`; the revocation flips the human's hands; the loosening update is rejected; absent from `v_trainable_hands`; the dataset builder and exporter refuse them; AT-12 and AT-17 empty |
| PT-11 | RNG. **a**: recompute `rng_m` and `rng_k` for every bot decision from `rng_deal_key`, the real-token prefix rebuilt from `actions` and `rng_agent_salt`, and check the four golden vectors of 3.4 and `"slumbot:ab12cd34:7"`. **b**: strict equality `final action == draw over the solver mix` for Tier C, for overridden Tier B decisions and for dataset labels. **c**: for complete duplicate pairs, decisions with an **identical public prefix** at the same position share `rng_m` (decisions with diverged prefixes are independent and are not compared). For Tier A and Tier B the fraction with `stated_action_consistent = 1` is reported as `action_consistency` in `model_evals`, not asserted | a and c exact; b exact on its populations (requires the algorithm owner's code) |
| PT-12 | Contract with the translation spec: re-run the translator over raw actions, with limps stored both as `fallback` (mapped) and as `inserted_live` (once `preflop_resolve` exists) in the corner corpus | reproduces `translated_token`, `node_path`, `translation_kind`, `mapped_amount_to`, `flags_json` and the `action_translations` row (requires translator >= v1; the stub covers exact actions only) |
| PT-13 | Performance (TBD-spike): ingest a 10k-hand corpus **that includes all-in hands** in one run; the as-of query on 1M facts rows (100 sessions x 5,000 hands, one player in all) at hand 5,000. A stored baseline (hands/s, query ms) is written by the first run on the machine; the test runs under the `perf` pytest marker, outside the default suite | the run fails only below 50% of the stored baseline hands/s or above 2x its query time, and always when the as-of query exceeds 5 ms with the window cap (`hh-1.1.0` measured 170 hands/s including PokerKit play, 0.42 ms at 500 hands, 0.79 ms at 1,000, 6.6 ms uncapped) |
| PT-14 | Migration: apply every migration to a copy of the previous version; compare `sqlite_master` with a fresh build | schemas equal; `PRAGMA foreign_key_check` empty; row counts preserved |
| PT-15 | Snapshot, CI part: `VACUUM INTO` a copy, `integrity_check`, run AT-01..AT-34 on it. Deployment checklist (manual, not a test): the Windows scheduled task exists and the last snapshot is younger than 36 h | CI part clean; checklist item ticked at deployment |
| PT-16 | Spot hygiene: every stored `spot_hash` equals the owner function's recomputation from the decision's raw state for 1,000 sampled decisions; suit-permuted spots hash equal, different menus differ; the dataset file manifest equals `dataset_spots`; **for every `bet_menus` row, `bet_menu_hash` equals `H(entry)[:12]` recomputed with the oracle's own `CJ`/`H` from `oracle/menus.json`, the stored text equals `CJ(entry)`, and `sha256` matches the stored text** | all equal (spot recomputation requires `spot_schema_v1.md` code) |
| PT-17 | UI read surface: open the UI's connection with `set_authorizer` allowing a top-level `SELECT` only of `v_ui_*` and `v_reasoning_visible`, and reads whose context (the view being expanded) is any `v_*` view; **during a live hand `v_ui_hands.board` grows street by street** (3, 4, 5 cards as `deal_street` is called) | every allowed view readable; direct reads of `deals`, `reasoning`, `bot_decisions`, `solver_audit`, `hands`, `v_hand_holes`, `action_translations`, `blobs` denied; no `deck_order`/seed column exposed; no unshown bot card in `v_ui_hands` |
| PT-18 | Archive lifecycle: `Writer(crash_hook=...)` raises from each step name of 8.6 in turn (`spool_written`, `db_committed`, `archive_appended`, `spool_deleted` for batches; `db_committed`, `archive_appended`, `marker_deleted` for streamed hands), then the writer restarts | no hand lost, none duplicated after replay and read-time de-duplication; every `archive_pending` marker is replayed and cleared |
| PT-19 | Packet schema: validate every archive record against `hh/packet_v1.schema.json` (seeds and indices must be strings) | all valid; a mutated record, or a seed written as a JSON number, is rejected |
| PT-20 | Deal collision: write a deal whose `(seed, index)` exists with a different deck | the writer raises; nothing is stored |
| PT-21 | Hash recompute: for every row recompute `agent_config_sha256`, `bet_menu_hash` and `bet_menus.sha256`, `deck_sha256` (local and external formulas), `packet_sha256` and `datasets.sha256` (when the file exists), and assert the stored text of every `*_json` column named in 3.5 equals its canonical form (`hh verify-hashes`) | all equal |
| PT-22 | Engine factory: a river check-down with a losing hand through the factory, and the same through the factory plus `HOLE_CARDS_SHOWING_OR_MUCKING`; an all-in with and without `RUNOUT_COUNT_SELECTION`; a fold attempt at a free check | the factory shows both hands (`shown_a = shown_b = 1`); the automation variant mucks the loser; the runout automation changes nothing; the fold is illegal |
| PT-23 | External deals: Slumbot and GTO Wizard hands with the same `external_ref`; a later packet that reveals more cards; one that changes a known card | the two services coexist, a repeated `(service, ref)` is rejected, the fill is accepted and keeps `deck_sha256`, the changed known card raises |
| PT-24 | Seeds as strings: seed `2^63 - 1` and an index above `2^53` (partition 9,000 or more: `partition << 40` passes `2^53` at partition 8,193) through the packet writer and reader, the PHH custom table and the JSON Schema | stored as INTEGER, written as decimal strings, regenerated deck equal; a JSON-number encoding fails schema validation |
| PT-25 | Native think block round trip: for the pinned `chat_template_sha256` and `enable_thinking`, `parse_completion(prompt, raw_output)` over `decision_payloads.raw_output_zstd` | its think body equals `think_full` for rows with no override, fallback or repair, and `think_original` otherwise; no stored text contains a `<think>` tag (requires the prompt spec's parser) |
| PT-26 | Lock and compression: two processes contend for `data/hh.lock`; `import zstandard` and a round trip of a 1,326-float vector | the waiter acquires once the holder releases, raises `HHLockTimeout` naming the holder after `lock_timeout_s`, and acquires immediately after the holder is killed; the zstd round trip is exact |
| PT-27 | EV-loss metrics: `hh.metrics.ev_loss(play_run_id, audit_kind, tier)` and `v_ev_loss_bb100` against an independent Python computation from the raw rows of a synthetic corpus with several runs | equal in coverage, bb/decision and bb/100 for every (run, model, tier, street, audit kind, audit run); two runs are never mixed |
| PT-28 | Deal allocation: `next_deal` from several partitions and a redraw sequence, a fixed `deal_at` set shared by two sessions, a rebuild of `deal_counters` | no `(seed, index)` is handed out twice; the layout fields match the generated columns; the shared set is flagged `shared_deals` and passes AT-31 |
| PT-29 | `Writer.resume_hand` (cross-spec resolution v1.3): stream a human hand through three actions, drop the writer, restart it with the heartbeat younger than `abort_after_s`; a second case with the heartbeat older; a third with a missing `seq` | recovery leaves the young hand `in_progress` and `v_hand_resumable` lists it; `resume_hand` re-leases it, keeps every acknowledged action and the next `append_action` is `seq = n`; the old hand aborts as in PT-06; the gap case raises and the hand stays unresumed |
| PT-30 | Cross-spec identity (v1.3): `deal_key` of a local deal is `f"{deal_seed}:{deal_index}"` and of Slumbot and GTO Wizard hands `slumbot:<session>:<hand_no>` and `gto_wizard:<ref>`; `u_map` equals `(int.from_bytes(sha256(f"hh-xlate-v1\|{deal_key}\|{seq}").digest()[:8], "big") >> 11) / 2**53` and is identical for both legs of a `card_swap` pair; `text_hand_no` equals `int(sha256(hand_uid).hexdigest(), 16) % 10**15`; every derived seed is below `2^63`; a `heldout_spots` row of each kind round-trips through `splits/blocklist_v1.jsonl` of `spot_schema_v1.md` 11.4 | all equal; no seed is rejected by the `CHECK >= 0` |

### 14.3 Fixtures and status of this revision

- `tests/hh/gen_corpus.py` generates the synthetic corpus with a fixed seed (random and scripted policies, forced overrides, fallbacks, oracle timeouts and errors, human timeouts, duplicate pairs of both kinds, external partial deals, consenting and non-consenting humans), so the acceptance suite is reproducible; the scratch harness of this revision is its starting point. `tests/hh/translator_stub.py` is the identity translator of section 3.3.
- The per-test status of this revision is the table in section 0.

## 15. Open questions

1. **Decision-draw algorithm: closed.** Section 3.4 adopts `u1-v1` (`solverbot_mvp.md` 2.1, `eval_variance.md` 4.1). What is left is the sibling amendment of item 15.
2. **Preflop token names.** The postflop token grammar is fixed (`action_translation.md` 4.2); the preflop limp, 3-bet and 4-bet tokens wait for the preflop spec. A limp is stored as `call`, `translation_kind` per 3.3.
3. **Retention windows** (180 days of think text, 30/90 days of payloads) are guesses; replace them with numbers derived from the measured bytes per decision in Stage 0b (TBD-spike).
4. **AIVAT inputs.** `eval/variance.py` may need per-decision control-variate values (luck terms) or hand-level values that are not in this schema. If so, add a `hand_control_variates` table in a minor migration once the estimator is chosen; only `allin_ev_net_a` is stored now.
5. **External-opponent fields.** The schema stores partial external deals (section 3.2). Open: which fields each service really returns (Slumbot action strings, GTO Wizard structures), and whether each carries a hand id usable as `external_ref` (Slumbot: the session id and hand number).
6. **Tracker compatibility** of the ps-text profile (the hand-class strings are PokerKit's labels).
7. **Pseudonymisation** scheme for shared exports (stable hash of `player_uid` with a per-export salt versus per-project salt).
8. **Facts for more actions.** `f1` covers the stats the `[OPPONENT]` block currently lists plus 3-bet and river barrel; donk-bet, check-raise, 4-bet and aggression-factor stats are deliberately absent until Stage 4 needs them (a facts version bump).
9. **Menu registry: closed in shape** (the entry of `oracle_api.md` 4.10, section 4.2). Open: which depth-specific entries exist (a 100bb menu changes the preflop sizes in chips), registered through `game_config_menus`.
10. **`purify_min_freq` default: closed at 0.0** (5.3); a non-zero value needs the spike's dust measurement.
11. **Archive purge.** `hh purge` for a revoked consent rewrites archive day files; its design (and whether the archive should be encrypted at rest) is open.
12. **Void and timeout thresholds.** `pair_open_timeout_days` (30), the void-rate gate, `abort_after_s` (1800), the human action timeout (120 s), `lock_timeout_s` (30), `decision_timeout_s` and the spool batch size (1,000) are guesses (TBD-spike).
13. **Claim and verdict vocabularies: closed by delegation** (5.2: owned by `faithfulness_checks.md`, validated by `hh.writer`). The remaining check is that the writer's enums are generated from the owner's JSON Schema rather than copied.
14. **Metric names.** The seeded `eval_metrics` rows (4.2) are provisional; `eval_variance.md` (and the other eval owners) rename or extend them through `register_metric`, and the registry file reads the unit from the table.
15. **Amendments the sibling specs owed this spec: closed in v1.3 (cross-spec resolution).** `prompt_template_v1.md` 4.11 adopts `u1-v1`; `solverbot_mvp.md` 4.1 builds its state through the factory of 3.6, 4.4 is deleted in favour of the projection of 8.7 (63-bit seeds, `hand_no` from 1, `hand_uid`, `seq` including the blinds) and `eval.merge` is dropped; `action_translation.md` section 2 and `spot_schema_v1.md` 4.7 use the factory; `eval_variance.md` 2.2 reads hh through the 8.7 column names and masks its derived seeds to 63 bits; `action_translation.md` 15's request to this spec is answered by `action_translations`, `blobs` and `solver_audit.tree_hash`.
16. **Deviations that need the plan owner's acceptance.** (a) The live database, spool and archive stay on native NTFS and only dataset files and snapshots are copied to WSL ext4 (8.2), against `PLAN.md` section 8 and review amendment 17. (b) The amendment to shared decision 5 (3.4): the label of an LLM row is the inverse CDF over the integer 100-grid mix, text quoted from `faithfulness_checks.md` R15; Tier C keeps the continuous draw.
17. **Recovery versus resume: closed in v1.3.** Recovery never aborts a hand whose heartbeat is younger than `abort_after_s`; `Writer.resume_hand` re-leases it (8.4) and the `pending_bot_seq` recovery of `solverbot_mvp.md` works unchanged.
18. **`menu_class = 'heuristic'`** of `solverbot_mvp.md` 4.4 names a decision source, not a translation; it has no `xlate_kind` and belongs in the decision payload (8.7).
19. **Cross-spec resolution v1.3 (2026-10-17), summary of what changed here.** The `deal_key` shapes, the integer draw and the `u_map` stream (3.4, 3.5); the single engine factory with `settle_showdown` (3.6); the override and fallback vocabularies, the outage ladder and Tier B `ILLEGAL` overrides (5.1, 5.3); the additive DDL of section 4 (`reasoning`, `claim_checks`, `decision_payloads`, `audit_labels`, `v_ui_faith`, `action_translations.xlate_kind = 'unmodelled'`, `hands.xlate_policy NOT NULL` plus `flop_xlate_mode` and `flop_engine`, `solver_audit`, `solver_audit_actions`, `bot_decisions`, `range_snapshots`, `heldout_spots`, `model_versions`); `Writer.resume_hand` (8.4); the two-file registry (11.4). Still owed by other specs: the agent/tiers spec that owns the outage ladder, `features.md`, and the GTO Wizard client spec (see the README gap list).

## 16. Sources read

- `E:\projects\holdem-llm-bot\docs\PLAN-REVIEW.md` and `E:\projects\holdem-llm-bot\PLAN.md` (v2) - requirements; sibling specs in `docs/specs/` read this revision: `oracle_api.md` 4.10 (menu entry, `CJ`/`H`, golden hashes) and 2.4, 5.1; `solverbot_mvp.md` 2.1 (draw), 4.1 (PokerKit usage), 4.3 (deals and seats), 4.4 (persistence DDL), 11.2; `eval_variance.md` 2.2, 2.3, 4.1, 7.3; `action_translation.md` 4.2, 8.4, 10.2-10.4, 15; `faithfulness_checks.md` 5.1, 5.2, 7, R10; `prompt_template_v1.md` 4.11, 5, 7.5, 8.1-8.3; `spot_schema_v1.md` 4.7, 5.4 - cross-spec contracts.
- PokerKit installed 0.7.7: `site-packages/pokerkit/notation.py` (HandHistory fields, `from_game_state`, `dumps`, `loads`, the unexpected-field warning, the PokerStars importer), `state.py` (`show_or_muck_hole_cards` signature and docstring, `can_fold`, `can_burn_card`, `can_deal_board`, `can_select_runout_count`; all executed), `hands.py` (`StandardHighHand`, `Label`); https://pokerkit.readthedocs.io/en/stable/notation.html.
- PHH specification: https://phh.readthedocs.io/en/stable/required.html and https://phh.readthedocs.io/en/stable/optional.html (the `hand` field: "String or integer", "should be an integer"; fetched 2026-10-16).
- postflop-solver pinned clone `E:\projects\holdem-llm-bot\third_party\postflop-solver` (HEAD `9d1509fe5077d019825f833eed04b16d342dfda1`): `src/action_tree.rs` (`Action`), `src/solver.rs` lines 55-80 (`solve` compares `exploitability <= target_exploitability`), `src/utility.rs` lines 279-291 (`compute_exploitability` is `(mes_ev[0] + mes_ev[1]) * 0.5` when unraked), `src/game/interpreter.rs`.
- Python 3.12.10 `msvcrt.locking` (`LK_NBLCK`, `LK_UNLCK`, executed with two processes), SQLite 3.49.1 behaviour verified by execution (STRICT, generated columns including `>>` and `&`, expression and partial indexes, triggers with CTE subqueries, window functions, `json_each`, `VACUUM INTO`, `set_authorizer` view context).
