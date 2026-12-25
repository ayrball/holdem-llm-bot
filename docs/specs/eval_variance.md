# Spec: Evaluation and Statistics (`eval/variance.py`, gates, probes, reporting)

Status: draft v4, revised 2026-10-17 after the third spec review (two independent reviews); **cross-spec resolution v1.3 (2026-10-17)** then aligned it with its seven siblings: the integer draw `k = (m * 100) >> 53` and 63-bit masked seeds (4.1), one `deal_key` shape (2.1, 2.2), the outage ladder and `heuristic` rung (2.4), the hh-column export mapping (2.2), `split_of` / the SS held-out sets (7.3) and the closed items of section 13. Owner: `eval/`. Frozen in Stage 0a (contract tests); numbers marked
(TBD-spike) are replaced by Stage 0a/0b measurements. This spec is self-contained: it restates the game, the hand/decision
record fields it consumes, every estimator, every gate and the report format. Where it touches a sibling spec it names the
section (`oracle_api.md`, `solverbot_mvp.md`, `prompt_template_v1.md`, `hand_history_schema.md`) and lists the cross-spec items in section 13.

Sources actually read for this spec (2026-10-16):

| Source | What was used |
|---|---|
| Burch, Schmid, Moravcik, Bowling, "AIVAT", arXiv 1612.06915 (full PDF text, extracted with pdftotext) | Estimator structure, zero-mean correction terms, need for a known strategy for at least one player; HUNL results (100bb, one million games, one agent's strategy): MIVAT alone about 18% SD reduction, MIVAT with imaginary observations 39%, full AIVAT a bit more than 68% (about 3x); Leduc 48 to 75% with a mismatched opponent |
| Lisy and Bowling, "Equilibrium Approximation Quality of Current No-Limit Poker Bots", arXiv 1612.07547 | LBR algorithm (Figure 1), check/call continuation, range tracking by Bayes rule, cost factor (n x \|H\| + 1), duplicate plus imaginary observations shrink CIs only about 20%, LBR is a lower bound |
| `https://slumbot.com/sample_api.py` | Endpoints `/slumbot/api/login`, `/new_hand`, `/act`; fields `token`, `action`, `incr`, `client_pos`, `hole_cards`, `board`, `old_action`, `winnings`; server deals the cards, no seed or card parameter; 50/100 blinds, 20,000 stacks reset each hand |
| `github.com/gtowizard-ai/researcher-api-client` README (fetched 2026-10-16) and arXiv 2603.23660 abstract | API exposes only "playing hands and observing the result of the hand (chips won/lost)"; the README says the benchmark's AIVAT cuts the standard deviation by "almost 10x in practice", while the abstract (re-fetched 2026-10-17) says AIVAT gives equivalent statistical significance with ten times fewer hands, about a 3.2x lower SD, which matches the plan's VR3 (the two disagree; the plan's measured 3-4 bb/100 at 5k hands is used, section 5.1 and question 1); GTO Wizard AI beats Slumbot by 19.4 +/- 4.1 bb/100 (CI type and hand count not in the abstract) |
| `third_party/postflop-solver` at commit 9d1509fe5077d019825f833eed04b16d342dfda1: `src/utility.rs` (`compute_exploitability`, `compute_current_ev`, `compute_mes_ev`, `compute_best_cfv_recursive`), `src/game/interpreter.rs` (`lock_current_strategy`, `expected_values`, `expected_values_detail`, `cache_normalized_weights`), `src/game/base.rs` (`is_ready`), `src/game/evaluation.rs` (terminal payoffs), `src/solver.rs` (`solve_recursive`) and `for_each_child` in `src/utility.rs` (rayon over child actions, each child writes its own row, rows summed after the join) | Semantics used in sections 2.1, 3.3, 3.4 and 8 |
| `docs/specs/oracle_api.md` (sections 2.4, 3, 4.5, 4.7, 4.8, 5.3, 5.4, 8, decisions D10, D11, D12 and D14) | EV convention and result types, `locks`, `SpotKey`, the definition of "in support" (freq > 0 after optional purification), the probe (`OracleClient.probe`: a solve with locks plus `values`), `range_mode = hero`, `SolverResult.gate_ok` (D12), the `gate` tier (5.4), live flop solving off at 200bb (D14) |
| `docs/specs/solverbot_mvp.md` (0.2 measured flop times, 2.1 with golden vectors, 4.3, 4.4 DDL incl. `handle_reuse` and `sessions.kind`, 7, 11.1 to 11.7) | The `u` rule and its golden values, `deal_key`, cards-stay-with-seat duplicate pairs, DB column names, inverse-CDF tie rule, arena throughput formula and per-hand times (11.1, 11.7), `eval/equity.py`, hash-bucket split |
| `docs/specs/prompt_template_v1.md` (4.11, 5.5, 8), `spot_schema_v1.md` (`mix_pct`), `hand_history_schema.md` (3.2, `duplicate_pairs`) | `[RNG]` is an integer printed as `k/100`, `pick()`, the failure ladder, the largest-remainder integer mix, and the two rules that conflict with this spec's draw and duplicate conventions (section 13, items 13d and 13e) |
| `PLAN.md` section 7 (as read 2026-10-16; the file is being rewritten) and `docs/PLAN-REVIEW.md` | Working SDs, gates, held-out set definitions, tier definitions, the non-inferiority margin of 1 bb/100 |

## 1. Scope, units, conventions

1. Game: HUNL, blinds 50/100, stacks reset each hand, no rake. Stack depth `D` is a parameter; 200bb (20,000 chips) is the benchmark config, 100bb the fallback dev config. Every report states `D`. Numbers measured at one depth are never pooled with another.
2. Unit of money: big blinds (bb); 1 bb = 100 chips. Hand result `r` = hero's net chips won in the hand / 100 (range [-D, +D]). Win rate is reported in bb/100 = 100 x mean(r). "Hero" is the agent being evaluated; results are from hero's side.
3. Seats: `BTN` (small blind, acts first preflop, last postflop; seat 1 in `solverbot_mvp.md`) and `BB` (seat 0). Position effects are large, so every win-rate estimator is position-stratified (rule 4).
4. Position-stratified mean: `Ybar = 0.5 * (Ybar_BTN + Ybar_BB)` where each term is the mean over hands hero sat in that seat; variance is `0.25 * (s_BTN^2/n_BTN + s_BB^2/n_BB)`. In local arenas the seats are controlled (`n_BTN = n_BB`); when the server controls seats (Slumbot) the stratified form removes seat-imbalance bias.
5. Agents under test (from the plan): Tier C SolverBot (live solve), Tier B (LLM plus solver check, the shipping agent), Tier A (LLM alone). Tier A and Tier B/C are always reported in separate rows and never pooled. Each record also carries a `prompt_mode` (`blind`: `[SOLVER]` hidden, the Tier A policy; `table`: `[SOLVER]` shown, the Tier B policy). Section 6.0 states which tier and mode each gate scores.
6. Bet menu version `menu_id` and prompt version `prompt_v` are part of every record. Results from different menu or prompt versions are not pooled unless the report says so.
7. Marker `(TBD-spike)` means "guess; Stage 0a/0b replaces it". Working SDs inherited from the plan: raw per-hand SD `sigma_raw` = 11.4 bb (inferred from the SpinGPT CI; re-measured at 200bb in the Stage 0b 10k-hand Slumbot run, TBD-spike); GTO Wizard AIVAT standard error "about 3-4 bb/100 at 5k hands (95% half-width about +/-6-8)" (`PLAN.md` section 7). The plan states it as a standard error: 1.96 x 3 = 5.9 and 1.96 x 4 = 7.8 reproduce the quoted half-widths. The README and the arXiv abstract disagree on the size of the AIVAT reduction (section 5.1, question 1).
8. Symbols. `k_draw` is the integer prompt draw (0..99); `n_requery` (default 8) is the call count of the play-time re-query estimator and `n_think` (default 4) the call count of the stated-mix average of G2 and of the smooth marginal in `single_m` mode; `n_marg` is the call count of the executed marginal of a held-out spot or probe node (`n_think` in `single_m` mode, `n_requery` in `requery` mode), one LLM call per draw (section 4.3); all are design values, TBD-spike; `K` is the number of looks of G3 and the lowercase `k` in section 6 is the look index only.

### 1.1 Definitions box (used by every later section)

| Term | Definition |
|---|---|
| Duplicate convention | Cards stay with the seat. In a pair, leg 1 has agent X in seat 1 and Y in seat 0; leg 2 swaps the agents and keeps the same deal (`solverbot_mvp.md` 4.3). Each agent plays each (seat, cards) combination once. (`hand_history_schema.md` 3.2 and 5.4 store the same convention: the cards stay with the seat and the two players swap seats; item 13e is closed.) |
| Pair value (head-to-head) | `Z_j = (r_C,leg1 + r_C,leg2) / 2` in bb, where `r_C,leg` is candidate `C`'s (adjusted, E1 plus E3 hero-side) result in that leg. Unit = pair `j`. |
| `Delta` | Head-to-head win rate of `C` against incumbent `I`, bb/100: `Delta = 100 * E[Z_j]`. (Zero-sum: `I`'s win rate against `C` is `-Delta`.) The margin `m` is in the same units. |
| `sigma_delta_hand` | `sqrt(2) * sd(Z_j)`, in bb per hand. A pair is two hands, so `n_hands = 2 * n_pairs` and `SE = 100 * sd(Z_j) / sqrt(n_pairs) = 100 * sigma_delta_hand / sqrt(n_hands)`. Relation to section 3.3: `sigma_delta_hand^2 = s^2 (1 + rho)` where `s` is the per-hand SD and `rho` the within-pair correlation. Worked check: `sd(Z_j) = 1.06` gives `sigma_delta_hand = 1.50`. |
| Anchor-difference (diagnostic only) | `d_j = Z_j(C vs A) - Z_j(I vs A)` against a fixed anchor `A`. Its scale is stated as `sigma_diff_hand = sqrt(2) * sd(d_j)` by the same rule. Never a gate statistic (section 3.6). |
| `n` in section 5 | Always hands. Every `sigma` in section 5 is per-hand-equivalent (a pair-level SD is multiplied by `sqrt(2)`). |
| Pre-registered | A ledger row (section 11) holding the sha256 of the analysis plan, created before the first evaluated hand's `started_at` (the `started_at` field of `eval_hand`, section 2.1). |

## 2. Data contract (what `eval/` consumes)

`eval/variance.py` operates on two record types. They are exported from the hand database of `solverbot_mvp.md` section 4.4 (tables `sessions`, `hands`, `actions`, `decisions`, `solves`) by `eval.export` (section 2.2); this spec's field list is the contract for that exporter. Missing required fields make a run ineligible for the estimator that needs them (the report lists which estimators were applied).

### 2.1 Hand record (`eval_hand`, one per hand, JSONL)

The example below is a fixture (`tests/fixtures/eval_hand_example.json`, generated by `eval.export` from a scripted engine replay and checked by the record validator, test T26). Hero (BTN, AhQd) opens, bets the flop (only a backdoor draw on K-9-4), bets the turn after the Ts gives a gutshot (any jack makes the broadway straight), and checks the river; villain (BB, KdJc) holds top pair and wins a 2,900-chip pot. The record lists one of hero's four decisions in full (the turn, answered by a fresh turn solve); the other three have the same fields. A second fixture, `eval_hand_example_held.json`, is the same hand with the turn answered from the held flop handle (`handle_reuse = true`, see the field rules and worked check item 7).

```json
{
  "run_id": "2026-10-20_candv7_vs_solverbot", "source": "local",
  "hand_id": "h-018342", "deal_id": "d-009171", "pair_id": "d-009171", "pair_leg": 1,
  "deal_key": "123456789:9171", "draw_key": "123456789:9171", "started_at": "2026-10-20T14:03:11Z",
  "stack_depth_bb": 200, "menu_id": "m1", "prompt_v": "prompt_v1",
  "hero": {"agent": "llm_v7", "tier": "B", "prompt_mode": "table", "seat": "BTN", "hole": "AhQd"},
  "villain": {"agent": "solverbot_v1", "hole": "KdJc", "hole_visible": true, "hole_visible_all_hands": true},
  "villain_offtree": false,
  "board": "Ks9h4cTs2d",
  "actions_raw": "b250c/kb375c/kb825c/kk",
  "terminal": "showdown", "result_bb": -14.5, "allin": null,
  "hero_decisions": [
    {"idx": 2, "seq": 6, "street": "turn",
     "canon_prefix": "raise:250/call/check/bet:375/call/check", "agent_salt": "",
     "u": 0.9144800649969584, "k_draw": 91,
     "legal": ["check", "bet:825", "allin:19375"],
     "pi_mix_pct": [55, 45, 0], "pi_solver_pct": [40, 60, 0],
     "in_support": [true, true, false], "accept": [true, true, false],
     "pi_marginal": {"check": 0.55, "bet:825": 0.45, "allin:19375": 0.0},
     "pi_marginal_source": "single_m",
     "requery_k": null, "requery_mix_pct": null, "requery_exec": null,
     "q_net_bb": {"check": -3.55, "bet:825": -3.5, "allin:19375": -6.1},
     "q_best_bb": -3.5, "q_source": "live", "q_gate_ok": true,
     "action": "bet:825", "overridden": false,
     "action_consistent": true, "failed_decision": false, "fallback_rung": "none",
     "handle_reuse": false, "solve_root_pot_chips": 1250, "solver_tolerance_bb": 0.05, "exploitability_pot": 0.004}
  ],
  "villain_decisions": []
}
```

Worked check of the example (all numbers recomputed on 2026-10-17):

1. Cards are all distinct; hero committed 250 + 375 + 825 = 1,450 chips and villain matched each bet, so the pot is 2,900 = 2 x 1,450 and hero's net is -1,450 chips = -14.5 bb.
2. Turn decision: stacks are 20,000 - 625 = 19,375 and the pot is 1,250 (2 x (250 + 375)); the 66% bet is 0.66 x 1,250 = 825; the all-in is 19,375.
3. Draw: `u` is the `u1` hash of `draw_key = deal_key = 123456789:9171` and the canonical prefix (section 4.1), `k_draw = (m x 100) >> 53 = 91` with `m` the 53-bit integer behind `u` (the integer rule of section 4.1; `floor(100 x 0.91448)` agrees here). The model's stated mix is the integer percents `[55, 45, 0]`, so `pick([55, 45, 0], 91)`: cumulative 55 is not greater than 91, cumulative 100 is, so index 1, `bet:825`.
4. Solver check: `X = max(0.3 bb, 2 x 0.05) = 0.3 bb`. Losses against `q_best = -3.5`: check 0.05, bet 0, all-in 2.6. `in_support = [true, true, false]` (the solver mix `[40, 60, 0]` has positive mass on the first two actions), and `accept[i] = in_support[i] and loss_i <= X`, so `accept = [true, true, false]`. The all-in has model mass 0, so its flag does not matter. With every positive-mass action accepted, `pi_marginal = pi_mix_pct / 100 = {0.55, 0.45, 0}` (`pi_marginal_source = "single_m"`, valid only if the u-independence check of section 4.3 passed for this agent).
5. Action correction: `c_t = sum_a pi(a) q(a) - q(a_t) = (0.55 x -3.55 + 0.45 x -3.5) - (-3.5) = -3.5275 + 3.5 = -0.0275 bb` (0.55 x 3.55 = 1.9525; 0.45 x 3.5 = 1.575).
6. Tolerance relation: `solver_tolerance_bb = exploitability_pot x solve_root_pot_chips / 100 = 0.004 x 1,250 / 100 = 0.05` (the validator checks this identity, below).
7. Held-handle variant (`eval_hand_example_held.json`): the same turn decision answered from the flop handle references the originating flop solve, so `handle_reuse = true`, `solve_root_pot_chips = 500` (the flop root: 2 x 250), and with `exploitability_pot = 0.005` the tolerance is `0.005 x 500 / 100 = 0.025 bb` (and `X = max(0.3, 0.05) = 0.3 bb`). The draw, mix and corrections are unchanged.

Field rules:

| Field | Rule |
|---|---|
| `source` | One of `local`, `slumbot`, `gtow`, `human`, `replay`. Drives the leak guard (T19) and the arena column of section 3.9. |
| `deal_key`, `deal_id`, `draw_key` | `deal_key` is the deal identity of `hand_history_schema.md` 3.4, normative (cross-spec resolution v1.3): a local deal is `f"{deal_seed}:{deal_index}"` (decimal integers; `deal_seed` is the HH column `deals.deal_seed`, which earlier drafts of this spec and `solverbot_mvp.md` called `session_seed`), an external deal is `f"{external_service}:{external_ref}"` (Slumbot: `external_ref = f"{slumbot_session_id}:{hand_no}"`, for example `slumbot:S-000007:12`; GTO Wizard: `gto_wizard:{ref}`). Both legs of a duplicate pair share it, and local arenas derive the deck from it (`sha256-fy-v1`). **`draw_key = deal_key` always** (no surrogate key shape): it is the string the draw hashes (section 4.1). Hands whose `source` is `slumbot` or `gtow` are replayable but have no common random numbers and no duplicate pairing, and are excluded from E2, E4 and G3 **by source**, not by key shape. |
| `started_at` | UTC start time of the hand (`hands.started_at`); `ledger.verify` compares it with the ledger row's `created_at` (section 11). |
| `canon_prefix`, `agent_salt`, `u`, `k_draw` | The draw of section 4.1: `u = unit(...)` of the string `u1`, `draw_key`, `canon_prefix` and, only if non-empty, `agent_salt`, joined by vertical bars (exact form in 4.1), `k_draw = (m * 100) >> 53` with `m = H64(...) >> 11` the 53-bit integer behind `u` (integer arithmetic only: `floor(100 * u)` in binary64 can disagree at boundaries and is not used). A pure function of the deal and the public history, so any decision is replayable from the DB. The same `(draw_key, canon_prefix)` gives the same `u` to both agents and both seats (the common-random-numbers property, section 3.3). Under the usual random-hash model `u` is independent of everything hero knows at the decision (hole cards included, because the deck is derived from a different hash input); the estimators rely on this. |
| `legal` | Ordered `[LEGAL]` token list (`oracle_api.md` 2.3 tokens). Order defines both inverse CDFs. |
| `pi_mix_pct`, `pi_mix` | The mix the agent states: integer percents in `legal` order summing to 100 (`prompt_template_v1.md` 5.2 and 5.5: the JSON `mix`). `pi_mix = pi_mix_pct / 100`. The up-to-0.5-point rounding is part of the definition of the policy: the executed action is exactly `pick(pi_mix_pct, k_draw)`, so the integer form is exact for what is played and introduces no bias. Tier A and Tier B: the model's stated mix (before the solver check). Tier C: the SolverBot has no stated mix; `pi_mix_pct` is null and `pi_mix = freq_used` (floats, after `purify_min_freq`). |
| `pi_solver_pct`, `in_support`, `accept` | Tier B only. `pi_solver_pct`: `quantise_mix(freq_used, 100)`, the exact-decimal largest-remainder rounding of `spot_schema_v1.md` 6.1 (`mix_pct`; the integer mix printed in `[SOLVER]`, `SolverResult.mix_pct`). `in_support[i]`: `freq_used[i] > 0` after optional purification (`oracle_api.md` D11), stored as a boolean because an action with `freq_used = 0.003` has `pi_solver_pct = 0` yet is in support. `accept[i]`: the shipping check of `prompt_template_v1.md` section 8 for `legal[i]`, written by the serving stack: `accept[i] = in_support[i] and (q_best_bb - q_net_bb[i] <= X)` with `X = max(0.3 bb, 2 x solver_tolerance_bb)`, no frequency veto. All three arrays are stored so `pi_marginal` can be recomputed offline (validator rules 2 and 3). The override action `a_s(k) = pick(pi_solver_pct, k_draw)` is not re-checked: it is solver-supported by construction (mass > 0 in the rounded mix implies `in_support`), and the validator warns if its loss exceeds `X` (it can after purification or on a non-converged solve). |
| `pi_marginal`, `pi_marginal_source` | `pi_marginal`: the distribution of hero's executed action given the information state, over the draw and over decoding noise, after any solver-check override (section 4.2). `pi_marginal_source` says how it was obtained: `exact` (Tier C and scripted bots: `freq_used`), `single_m` (the single stated mix of the realised call, `policy_marginal`, valid only if the u-independence check passed), `requery` (the re-query estimator of section 4.3), `failed` (point mass on the executed fallback action, section 2.4). Required for the action control variate. |
| `requery_k`, `requery_mix_pct`, `requery_exec` | Present (non-null) only when `pi_marginal_source = requery`: the integer draws `k_j` shown to the agent in the `n_requery` side calls, the integer-percent mixes it stated in each, and the executed action token of each call (JSON action, after the Tier B solver check using the decision's own `accept` and `pi_solver_pct`). The side calls run online in the serving stack as a side-effect-free batch (no state change, never logged as a hand decision). The validator recomputes `pi_marginal` from them (rule 2). |
| `q_net_bb` | `q_net_bb[a] := SolveResult.actions[a].ev_net_bb` for hero's actual hand (`oracle_api.md` 2.4): expected net result of the whole hand in bb, measured from hand start. In the DB the field is `strategy_json[token].ev_net` in chips and the exporter divides by 100 (section 2.2). Preflop `q` comes from the preflop CFR+ provider and carries its own tolerance. See the unit test below. |
| `q_best_bb` | `max_a q_net_bb[a]`. |
| `q_source`, `q_gate_ok` | `q_source` in {`live` (the agent's own solve at this decision), `cache` (a cached or precomputed node, `oracle_api.md` ladder step 1; valid for E3 because the node strategy is a function of public state and hero's hand only), `shadow` (`fill_shadow_q`, section 3.5), `none` (no `q`: the decision gets no action correction, section 2.4 rule 6)}. `q_gate_ok = SolverResult.gate_ok` (`oracle_api.md` D12: not degraded and exploitability within the tier target, no accept-factor slack). A `q` with `q_gate_ok = false` is still a valid E3 term (it is `I_t`-measurable) and is flagged and counted; it can never enter a held-out or regression set (section 2.4 rule 4). |
| `overridden`, `action_consistent` | `overridden`: the Tier B solver check replaced the model's action. `action_consistent`: the harness recomputed `pick(pi_mix_pct, k_draw)` and compared it with the model's JSON action. The executed action is the JSON action (or the override); the inconsistency rate is a pre-registered metric (target at most 0.5%, TBD-spike). |
| `failed_decision`, `fallback_rung` | `failed_decision`: the output was unparseable, illegal or out of support, timed out, or the oracle returned `partial_timeout`/`OracleUnavailable`. `fallback_rung` records which rung of the ladder of section 2.4 was executed: `none`, `retry` (Tier A, second attempt parsed), `solver_pick` (`pick(pi_solver_pct, k_draw)`), `heuristic` (Tiers B and C after `OracleUnavailable`: check if free, else call if equity exceeds pot odds, else fold; it replaces `check_or_fold` for B and C), `check_or_fold` (Tier A after the retry). |
| `handle_reuse`, `solve_root_pot_chips`, `solver_tolerance_bb`, `exploitability_pot` | All four describe the solve that produced `q`, which for a decision answered from a held handle is the ORIGINATING solve (`solverbot_mvp.md` 4.4: `decisions.solve_id` references it). `handle_reuse`: `decisions.handle_reuse`. `solve_root_pot_chips = solves.starting_pot` of that solve (the flop root, 500, for a turn decision answered from the flop handle; the street root otherwise), `solver_tolerance_bb = decisions.solver_tolerance_chips / 100` and `exploitability_pot = solves.achieved_exploitability_pot` (oracle_api names). `X` uses this `solver_tolerance_bb`, so a held-handle decision carries the flop-root tolerance. `exploitability_pot` is nullable: the preflop CFR+ provider has none (`oracle_api.md` 2.4). Identity enforced by the validator when `exploitability_pot` is non-null: `solver_tolerance_bb = exploitability_pot x solve_root_pot_chips / 100` within 1e-6 (a flop root with pot 500 and exploitability 0.005 pot gives 0.025 bb; a turn root with pot 1,250 and 0.004 gives 0.05 bb). For a cache hit the stored tolerance of the cached solve is used. |
| `hero.tier`, `hero.prompt_mode` | `prompt_mode` is **derived** from the log: `table` iff `bot_decisions.solver_visible = 1`, else `blind` (`hand_history_schema.md`'s `mode` keeps its tier-bound meaning, so Tier B with the solver hidden is `mode = 'table'` there and `prompt_mode = 'blind'` here). `tier` in {A, B, C}; `prompt_mode` in {`blind`, `table`}: Tier A is always `blind`, Tier C has no prompt (null), Tier B is `table` unless the run is the "Tier B, solver hidden" configuration, which is defined as the blind prompt plus the same solver check: `pi_marginal` comes from `policy_marginal(m_pct, s_pct, accept, ...)` with `m_pct` stated from the blind prompt and `s_pct`, `accept` from the oracle (the check and the override read the oracle even though the prompt does not show it). Section 6 states which combination each gate scores. |
| `villain.hole_visible`, `villain.hole_visible_all_hands` | `hole_visible`: villain's hole cards are known after the hand (always for local arenas; humans only at showdown; Slumbot: the final response carries `bot_hole_cards` per `solverbot_mvp.md`'s live probe of 2026-10-16, which is to be confirmed on real hands, TBD-spike). `hole_visible_all_hands`: villain's cards are logged for every hand including folds (local arenas only). E3c requires the second flag (section 3.4). |
| `villain_offtree` | Derived: true if any villain action has `actions.menu_class` in (`offmenu_inserted`, `offmenu_mapped`). Drives the "on-tree-sizes-only" Slumbot subset. |
| `villain_decisions` | Reserved, same fields as `hero_decisions`. v1 estimators use hero-side terms only and never read it. It is logged when the villain is also our agent so a both-sided estimator can be added later (section 13). |
| `allin` | Present (non-null) only when both players are all-in (or a call of an all-in) with at least one board card to come. Shape: `{"street", "pot_total_chips", "hero_invested_chips", "board_at_allin", "both_holes_known"}`. A record validator requires: if `allin` is non-null then `actions_raw` contains an all-in and `result_bb` is a showdown outcome. |

Record validator (T26) additionally checks, per hero decision: (1) `u` recomputes from `(draw_key, canon_prefix, agent_salt)` to 1e-12, `canon_prefix` equals the join of the REAL tokens of all earlier actions of the hand, `k_draw = (m * 100) >> 53` from the integer `m` (not `floor(100 u)`), and `draw_key = deal_key` for every source (the `hand_history_schema.md` 3.4 shapes, `deal_key` as in the field rules above); (2) `pi_marginal` equals, by `pi_marginal_source`: `exact` the stored `freq_used`; `single_m` `policy_marginal(pi_mix_pct, pi_solver_pct, accept, legal, "k100")`; `requery` the one-hot mean of `requery_exec` (section 4.3 step 4) within 1e-12; `failed` the point mass of the executed fallback; (3) `accept[i] == in_support[i] and (q_best_bb - q_net_bb[i] <= max(0.3, 2 x solver_tolerance_bb))` from the stored values, `in_support[i]` is consistent with `pi_solver_pct` (`pi_solver_pct[i] > 0` implies `in_support[i]`), so the check can be audited without the serving stack; a warning (not an error) if an `overridden` decision's override action has loss above `X`; (4) the tolerance identity above.

Oracle conversion unit test (T28): on a fixture solve, the average of `ev_net` over each player's hands at the root, weighted by `game.normalized_weights(player)` after `cache_normalized_weights()` (interpreter.rs; not by the raw range weights, which differ from the normalised ones whenever blockers exist because the library normalises by the compatible opponent mass), equals `compute_current_ev` for that player (both are net of `starting_pot/2`, `utility.rs`); the two players' averages sum to 0 within 1e-3 x pot, and `ev_net(fold) = -ev_baseline`. Source facts behind it: `expected_values_detail` (interpreter.rs) requires the state to be `Solved` and `cache_normalized_weights()` to have been called; it adds back `starting_pot x 0.5 + node.amount + bias` (a per-node constant) and returns 0 for fold actions; the underlying child values are already net results from hand start because terminal payoffs are `+/-half_pot` with equal `starting_pot/2` contributions (`evaluation.rs`). Hence `ev_net = ev_gross - ev_baseline` with a per-node baseline, and action differences are unchanged by it.

### 2.2 Export mapping (`eval.export(db_path, run_id) -> Iterator[eval_hand]`)

The only schema is `hand_history_schema.md` (`hh`), and this table is written in its column names (cross-spec resolution v1.3). The earlier mapping from the `solverbot_mvp.md` 4.4 DDL is withdrawn: that DDL is only a projection (`hand_history_schema.md` 8.7) and `eval.merge` and the per-worker shards are gone (one database, one writer; `hh export-archive` plus ingest is the only merge). Hand-level ids are the natural keys (`hand_uid`, `session_uid`, `run_uid`); the surrogate integer ids are never exported.

| `eval_hand` field | Source in `hand_history_schema.md` |
|---|---|
| `run_id` | `runs.run_uid` of `sessions.run_id` |
| `source` | `sessions.kind`: `selfplay` and `eval_duplicate` -> `local`; `eval_slumbot` -> `slumbot`; `eval_gtow` -> `gtow`; `human_play` -> `human`; a `replay` pair leg -> `replay` |
| `hand_id`, `board`, `started_at` | `hands.hand_uid`, `hands.board`, `hands.started_at_ms` (as UTC ISO text) |
| `pair_id`, `pair_leg` | `duplicate_pairs.pair_no` of the pair that holds the hand, leg 1 = `hand1_id`, leg 2 = `hand2_id` |
| `deal_key`, `deal_id`, `draw_key` | `deal_key = f"{deals.deal_seed}:{deals.deal_index}"` for a local deal and `f"{deals.external_service}:{deals.external_ref}"` for an external one; `draw_key = deal_key = bot_decisions.rng_deal_key`; `deal_id` is the pair's `deal_id` rendered as text for duplicate sessions, else the `deal_key` |
| `stack_depth_bb`, `menu_id` | `game_configs.stack_chips / 100`, `hands.menu_id` |
| `hero`, `villain` agents and seats | `players.player_uid` of the sides, `hands.button_side` (seat 1 = the button side, seat 0 = the other side); hole cards from `v_hand_holes` (`deals.hole_bb` = seat 0, `hole_btn` = seat 1); the villain's hole cards are visible per `hands.shown_*` and the source |
| `actions_raw` | The deterministic normaliser `to_slumbot_string(actions)`: for each `actions` row in `seq` order (the two blind posts skipped), `fold` -> `f`, `check` -> `k`, `call` -> `c`, and `bet`, `raise` (all-in included) -> `b<amount_to>` with the actor's street total, the REAL amount the engine applied, a `/` between streets. It is derived from `actions.kind` and `actions.amount_to`, never from `raw_amount_to` or `translated_token` |
| `villain_offtree` | a villain `actions` row with `translation_kind` in (`inserted_live`, `nearest_node`, `fallback`) |
| `terminal`, `result_bb` | `hands.terminal` (with `all_in_runout = 1` -> `allin_showdown`); `result_bb = (net_a or net_b by hero's side) / 100` |
| `allin` | `hands.all_in_runout` plus pot and investment from `actions`; `hands.allin_ev_net_a` is cross-checked against E1 |
| `hero_decisions[*]` | `bot_decisions` joined to `actions`: `actions.seq`, `street`; `rng_agent_salt` -> `agent_salt`; `rng_m` -> `u` (= `rng_u`); `rng_k` -> `k_draw`; `final_token` -> `action`; `reasoning.stated_mix_json` -> `pi_mix_pct`; `reasoning.override_applied` -> `overridden`; `bot_decisions.failed_decision`, `fallback_rung`, `handle_reuse`, `q_source`, `pi_marginal_source`, `requery_k_json` / `requery_mix_json` / `requery_exec_json`; from the `live_check` row of `solver_audit` and its `solver_audit_actions`: `mix_pct` -> `pi_solver_pct`, `in_support`, `accept`, `ev_bb` (already net, in bb) -> `q_net_bb`, `tolerance_bb` -> `solver_tolerance_bb`, `solve_root_pot_chips` (the ORIGINATING solve), `achieved_exploitability` -> `exploitability_pot` (NULL for `solve_source = 'preflop_cfr'`), `gate_ok` -> `q_gate_ok`; `canon_prefix` is rebuilt from the REAL tokens of the earlier `actions` rows (`kind`, `amount_to`, `is_all_in`) and checked against `u` |
| `pi_marginal`, `legal` | `legal`: the `[LEGAL]` ids of the decision (`solver_audit_actions.token` in `legal_order`); `pi_marginal` is computed by section 4.2 / 4.3 from the stored fields, never stored in hh |


The exporter has a field-by-field test (T26): export of a fixture DB equals the committed JSONL and passes the record validator (no duplicate cards across hole cards and board, chip conservation `payoff0 + payoff1 = 0` and pot = 2 x invested at showdown, `allin` implies an all-in in `actions_raw`, `selected_token` in `legal`, rules 1 to 4 above).

Canonical token rules (shared by `canon_prefix` and the golden vectors). The history string is the `/`-join of the REAL tokens (`solverbot_mvp.md` section 2: the amount the engine applied) of every action already played, in order, with no blind posts and no board cards: `fold`, `check`, `call`, `bet:<to>`, `raise:<to>`, `allin:<to>`. An aggressive action whose `to` equals the actor's full stack for the street is tokenised `allin:<to>` (street total, real amount) whether it was a bet or a raise; a call that puts the caller all-in stays `call`. An off-menu size keeps its real amount (`bet:410`), and a snapped action keeps the engine's amount, not the tree node's. Street separators are omitted on purpose: the token sequence determines the street boundaries through the rules of the game, so two different histories never share a string. T35 includes an off-menu and an all-in case.

### 2.3 Spot record (`eval_spot`, one per held-out decision, for section 7)

```json
{"spot_id": "h3-000412", "spot_ref": "spots/h3/000412.json", "spot_hash": "9f2c0b7a41d3e5c8a6b1d4f02e7c9a35", "oracle_spot_hash": "0c4e9a3d7b5f21868ad3e04c97f1b2a6",
 "set": "blueprint|on_policy|off_tree|preflop|cand_on_policy", "street": "river",
 "cluster_id": "Kc9d4h", "board": "Ks9h4cTs2d", "line_family": "srp_btn_open_cbet75",
 "hero_seat": "BTN", "stack_depth_bb": 200, "menu_id": "m1",
 "oracle": {"actions": {"check": {"freq": 0.45, "ev_net_bb": -3.7}},
            "exploitability_pot": 0.005, "solver_tolerance_bb": 0.145, "solve_root_pot_chips": 2900,
            "gate_ok": true, "solver_commit": "9d1509f", "hand": "AhQd"}}
```

`spot_ref` is the path or hash of the `spot_schema_v1.md` row that carries everything needed to rebuild the prompt (ranges, action history, stacks, pot, menu, canonical frame); the scoring harness queries the agent from it and the spot is reproducible from it alone. `spot_hash` is the decision identity `ids.spot_hash` of `spot_schema_v1.md` 5.4 (not the oracle cache key); the optional `oracle_spot_hash` (the oracle `SolveSummary.spot_hash`, `oracle_api.md` 8) is carried next to it when known. `cluster_id` is the flop class string `ids.flop_class` of `spot_schema_v1.md` 4.2 (one of 1,755 classes; the same value as `hand_history_schema.md` `board_cluster_id` and `solverbot_mvp.md` `canon_board_cluster`) for every postflop spot on every street, so a turn or river spot has the same cluster as its flop. Preflop spots have `set = "preflop"` and `cluster_id = null`: preflop is not split by cluster (section 7.3). Visit rates are stored per set in the set manifest (section 7.2), not per spot. The example is a river decision on the line of the 2.1 fixture, whose river root pot is 2,900, so the tolerance relation is `0.005 x 2,900 / 100 = 0.145 bb` (a river root is a fresh river solve, `handle_reuse` does not apply to spot records). Every spot of a gated or regression set has `oracle.gate_ok = true` (section 2.4 rule 4).

### 2.4 Failures and exclusions (intention to treat)

1. Every dealt pair counts. A failed decision (`failed_decision = true`) executes the single outage and fallback ladder of the cross-spec resolution (v1.3) and the hand stays in E0 to E4, flagged. Ladder: **Tier C**: rungs 0-3 of `solverbot_mvp.md` 6.6 (rung 3 is the heuristic: check if free, else call if equity exceeds pot odds, else fold). **Tier B**: the best oracle result the `oracle_api.md` 10 ladder yields (degraded results are playable); rung `solver_pick`, `pick(pi_solver_pct, k_draw)`, for an LLM timeout or for an illegal or unparseable output (an `ILLEGAL` override); on `OracleUnavailable` rung `heuristic`, the same rung-3 heuristic (pass-through of the LLM action is forbidden, `oracle_api.md` section 10). **Tier A**: one retry with a new seed (`retry` if it parses), then `check_or_fold` (check if legal, else fold). The executed rung is recorded in `fallback_rung` in {`none`, `retry`, `solver_pick`, `heuristic`, `check_or_fold`}. A decision on rung `heuristic` after an outage is flagged `oracle_unavailable`, excluded from Tier B claims and gates, and `oracle_unavailable_rate` is reported with every evaluation; a gate fails above 1% (TBD-spike).
2. A hand is dropped only if the harness itself crashed; the pair is then replayed from the same `deal_key`. Dropping hands because the oracle was slow or the agent failed selects on difficulty and favours the candidate, so it is forbidden.
3. E3 treatment of failed decisions (section 3.4 validity condition 5): `pi_marginal` is the point mass on the executed action, so `c_t = 0` there. A failed decision is not a draw from the stated policy, so this is not exactly unbiased; the bias is bounded and reported: `B_fail = sum_g d_g x f_g x mean_states(range(q))` per hand, with `f_g` the measured failure rate per decision on street `g` and `range(q) = max_a q - min_a q` (section 4.3 step 2 defines `d_g`). Failed decisions stay flagged in the data.
4. Held-out sets and `gate_ok`. A spot enters any held-out or regression set (`blueprint`, `on_policy`, `off_tree`, `preflop`, `cand_on_policy`, the G4 suite, the 7.4 floor sample) only if its solve has `SolverResult.gate_ok = true` (`oracle_api.md` D12: degraded results are never eval-gate samples, and gates additionally require exploitability within the tier target with no accept-factor slack). Spots where the oracle failed or was not `gate_ok` are excluded before any agent is scored (the set is frozen with only successfully solved, `gate_ok` spots), never afterwards. For an invalid agent output on a spot, section 7 scores `q_best - q(fallback action)` and counts it in `invalid_rate` (invalid or illegal output, out-of-support action, timeout, oracle unavailable).
5. The `q` used by the arena gates (G3, G5) enters only through E3 corrections (section 3.4). A `q` that is not `gate_ok` is a valid E3 term (it is `I_t`-measurable, so the estimate stays unbiased), so it is allowed, flagged `q_gate_ok = false`, and its share of decisions is reported with the run; it never enters a spot set.
6. Omitting `c_t` (and so using `q_source = none`) at a decision is allowed if and only if the omission depends only on information available at that decision: an oracle failure at that decision, or a per-hand random flag drawn from the draw-keyed stream `unit(f"qflag|{draw_key}")` (a pre-set budget fraction). It must never depend on later play, the hand's outcome or its length. `fill_shadow_q` therefore selects hands for shadow solves by a pre-registered random order, ascending `H64(f"shadow|{hand_id}")`, never by outcome, street reached or pot size. `q_source` is recorded per decision and the per-run counts of each source are reported as the run `mode` (section 3.5).
7. Gate rule: a candidate with `invalid_rate > 0.5%` (TBD-spike), in either prompt mode, fails G4. Failure counts by type appear in every report (T24 injects failures and checks the counts).

## 3. Estimators (E0 to E6)

All estimators return an `Estimate` (section 10): `estimate, se, ci95, ci_type, n_units, unit, applied, mode`. The CI is a fixed-sample t-interval on unit-level values (`ci_type = "fixed_t"`) unless stated; sequential gates use the unit-level statistics directly and report a repeated confidence interval (section 3.7, section 6).

### 3.1 E0: raw bb/100

`Y_i = r_i` per hand. Position-stratified mean and SE (section 1 rule 4). Unit = hand for independent hands; **unit = pair (the cluster, with the cluster-robust SE of the pair values) whenever the run has `pair_id`**, because the two legs of a duplicate pair are negatively correlated and a hand-level SE would be wrong (too wide). For session-based runs (humans) hands are serially correlated through tilt and adaptation, so E0 reports both the i.i.d. SE and a batch-means SE (batches of 500 hands, TBD-spike) and claims use the wider one. `Estimate.unit` records the unit, and the validator rejects `unit = hand` on data with `pair_id`. Always reported. Power is in section 5.

### 3.2 E1: all-in EV adjustment

Applied to hands with a non-null `allin` and `both_holes_known = true`:

`r_adj = (eq * P - I_h) / 100`

where `P` is the total chips in the pot at showdown, `I_h` hero's committed chips, and `eq = (wins + 0.5 * ties) / n_runouts` from enumeration of all remaining board runouts given both hole cards and the board at the all-in (flop all-in: 990 runouts; turn: 44; river: 1; preflop: 1,712,304).

`equity_fn(h_hole, v_hole, board, exact=True) -> float`. Owner file: `eval/equity.py` (the pinned module of `solverbot_mvp.md` 11.5); `scripts/build_hvh_equity.py` only fills that module's preflop cache (`data/equity_preflop_cache.sqlite`) and is not a second implementation. Two modes:

| `exact` | Method | Use |
|---|---|---|
| `True` | Full enumeration of all remaining runouts with a vectorised evaluator, cached by the suit-isomorphic matchup key | T3 fixtures; the cache build; every postflop all-in (at most 990 runouts) |
| `False` | Monte Carlo, at least 200,000 runouts for a preflop matchup, seeded from the matchup key (reproducible), unbiased, SE about 1e-3 | Fallback for a preflop matchup that is not yet in the exact cache |

E1 uses the exact value when it is cached and the Monte Carlo value otherwise; the run's cost row counts both. The preflop hand-versus-hand table (about 47k distinct suit-isomorphic matchups, TBD-spike; time budget at most 8 hours on 16 threads, TBD-spike) is built once in Stage 0b; until it exists, preflop all-ins use the Monte Carlo mode. The Monte Carlo mode is never used in T3's 1e-9 comparisons.

Rule: the adjustment replaces `r` only when no further betting is possible, so `E[r | state at all-in] = r_adj`. Split pots count ties as 0.5; the odd chip of a split pot (at most 0.5 chip = 0.005 bb) is ignored by E1, so E1 is unbiased up to that convention. Hands where the all-in is followed by a fold are not adjusted. Selection on "reached an all-in showdown" cannot bias this, because cards are revealed in all those hands and the conditioning event is the all-in state itself.

### 3.3 E2: duplicate pairing (local arenas only)

A pair = the same `deal_key` played twice with the agents swapping seats, cards staying with the seat (section 1.1). Pair value `Z_j` is defined in section 1.1; estimate `100 * mean(Z_j)`, SE `100 * sd(Z_j) / sqrt(n_pairs)`. For a single agent measured against a fixed opponent, `Z_j` is that agent's mean of the two legs. The unit is the pair (the cluster), in E0 as well (section 3.1).

Variance relation: with per-hand SD `s` and correlation `rho` between the two legs' hero results, `Var(Z) = s^2 (1 + rho) / 2`, versus `s^2 / 2` for the mean of two independent hands: a reduction factor of `(1 + rho)`. In hand-scale units `sigma_dup = s * sqrt(1 + rho)`. Card luck makes `rho` negative; `rho = 0` gives no gain. Lisy and Bowling report that duplicate plus imaginary observations narrowed CIs by only about 20% in their LBR experiments, so the plan's "about 3x SD reduction" is a combined duplicate plus AIVAT-style figure, and `rho` is (TBD-spike). Human duplicate legs are contaminated by memory and are labelled indicative (section 9).

Common random numbers (CRN). The draw `u` is a pure function of `(draw_key, canon_prefix, agent_salt)` (section 4.1), so both legs of a pair, and both agents at the same public history, draw the same `u`; the think-decode seed is keyed the same way. Two policies with identical weights, prompts, seeds and identical solver results therefore produce `Z_j = 0` exactly. The last condition needs care. Read of the pinned source (commit 9d1509f, `src/solver.rs` `solve_recursive` and `src/utility.rs` `for_each_child`): rayon parallelism is over the child actions of a node, each child writes its own disjoint row of `cfv_actions`, and the rows are summed after the join in fixed action order, so a solve with fixed settings and a fixed iteration count does not depend on the thread count or on scheduling. Two solves of one `SpotKey` can still differ, for the reasons in the oracle worker's own policy: a wall-clock stop (`time_limit_ms` ends the loop at a different iteration count), a different target or iteration cap, or a different tier. T31b is the empirical arbiter. The gate therefore runs with an arena-level solve cache keyed by `SpotKey` (`oracle_api.md` section 8), which removes the divergence between two solves of one `SpotKey` inside a gate: the cache has a single-flight lock per `SpotKey` (one reader solves, concurrent readers wait for its result, so which reader "wins" never depends on scheduling) and is persisted to disk with the run, so a resumed run reuses the stored results instead of re-solving. The report records `oracle_deterministic` (outcome of T31b: the same `SpotKey` solved twice in separate oracle processes with the same settings agrees within 1e-6 in frequencies and EVs) and, when it is false, the measured same-weights divergence floor `d0`, which is part of the pilot's `d`. With a real oracle a resumed run equals an uninterrupted one only up to this cache (T22: exact equality with `FakeOracle`; with the real oracle the same boundary decisions on 3 of 3 seeds).

With a candidate that differs from the incumbent, `Var(Z) ~ d * s_div^2`, where `d` is the divergence probability per pair and `s_div^2` the variance of `Z_j` given divergence (both TBD-spike; `d` is measured, never assumed small, on the pilot block of each gate, section 6.3). A zero-inflated `Z_j` (point mass at 0 plus rare large values) is not normal; this is why the gate carries the divergence guard of section 6.1. Divergence is defined on the raw result difference: a pair diverges iff `abs(Z_j^raw) >= 1e-9` bb, where `Z_j^raw` is computed from the unadjusted hand results (adjusted values are floating-point sums of corrections and are never compared with exact zero).

### 3.4 E3: control variates in the AIVAT spirit (solver-EV control variate)

Reference: AIVAT (Burch et al., arXiv 1612.06915). The estimate is a base value plus correction terms, each with expected value zero (Lemma 1, Theorem 1), so any value function can be used and the estimate stays unbiased; better value functions cut more variance. It needs the explicit strategy of at least one player (the paper's HUNL experiments use one agent's strategy). We do the same: hero's strategy is known, the opponent's is not, so only hero's own choices and chance events are corrected. This spec implements a simplified AIVAT (martingale control variates without the imaginary-observation averaging of the base value), named AIVAT-lite in reports unless the full estimator is implemented.

Let hero's decision points in a hand be `t = 1..T`, information state `I_t` (hero hole cards plus public history), executed-action distribution `pi_t(.|I_t)` (`pi_marginal`), oracle values `q_t(a)` (`q_net_bb`), actual action `a_t`.

Sign convention, one rule for every term: a correction is *expected-before minus value-after*, so it subtracts luck. A term of the opposite sign (value-after minus expected-before) would add the luck a second time and roughly double that variance component instead of cancelling it; T5 checks this on toy A, where flipping the sign of `c_0` raises the variance from 2.77 to 10.01 bb^2.

| Term | Definition | Zero mean because |
|---|---|---|
| Action correction | `c_t = sum_a pi_t(a) q_t(a) - q_t(a_t)` | `a_t ~ pi_t` given `I_t`, and `q_t(.)` is a function of `I_t` and the action only |
| Hole-card correction | `c_0 = mean_hole V0(., seat) - V0(hole, seat)`. `V0[D][seat][class]` is the preflop CFR+ hand-class net value in bb (file `preflop/v0_{D}bb.parquet`, one row per 169 classes and seat, with a version hash, frozen with the preflop solution). The mean is `sum_class (combos_in_class / 1326) * V0[class]` (class weights 6/12/4 combos over 1,326) | Hero's hole cards are uniform over the 1,326 combos and independent of seat; the subtracted mean is the exact average over all combos |
| Board-card correction (optional, E3c; off unless free, section 3.5) | `c_s = mean_{c in U} V_s(c) - V_s(card)` at each chance node, `U` = the 52 cards minus (hero hole, villain hole, board so far). `V_s(c)` = oracle EV of hero's hand at the next street root given card `c`, using hero-side information only (public history, hero's hand, the candidate card) | Given everything up to the chance node including villain's hole cards, the next card is uniform on `U`. Averaging over hero-unseen cards (which include villain's two cards) is not zero-mean once villain's actions depend on his hole cards, because the history selects which cards villain holds |

E3c applicability. E3c is applied only in runs that log villain's hole cards for every hand, folds included (`villain.hole_visible_all_hands = true`: local arenas). It is never applied to humans or Slumbot, whose cards are revealed only at showdown. Showdown is a future event correlated with the card drawn at the chance node (cards that help hero make villain fold more often), so applying `c_s` only on showdown-visible hands makes `E[c_s 1{showdown}] != 0` and the estimate biased; in toy C (section 12.1) the selective version adds 35/96 = 0.365 bb to a true mean of 0.5 bb. `estimate_cv(use=(..., "board"))` raises on a hand without `hole_visible_all_hands`; reports list "E3c n/a" for those arenas. E3c and the all-in adjustment: E3c terms are applied only at chance nodes strictly before the all-in state; for an all-in hand E1 already integrates the remaining board, so a `c_s` at a chance node at or after the all-in would double-count (T5c).

Estimate: `Y_i = r_adj_i + sum_t c_t + c_0 (+ sum_s c_s)` (E3a, E3b and E3c respectively), with E1 applied first (`adjusted_results`, section 10). Coefficient fixed at 1 (AIVAT's choice). An estimated coefficient `beta` is allowed only if fitted on a disjoint calibration split (cross-fitting) and recorded; a `beta` fitted on the evaluated data is forbidden (it biases the estimate at order 1/n).

Validity conditions, each with a test in section 12:

1. Opponent actions are never corrected, so the opponent may be anything: Slumbot, GTO Wizard AI, humans, scripted bots.
2. `pi_marginal` must be the true distribution of the executed action. Tier C: `freq_used`. Tier A in `single_m` mode: the stated mix `pi_mix_pct / 100`. Tier B in `single_m` mode: `policy_marginal(...)` (section 4.2). Tier A or B in `requery` mode: `pi_1hot` (section 4.3). In `single_m` mode the stated mix must not depend on the draw `k_draw` for a fixed decode seed (the model sees `[RNG] u` in its prompt); the u-independence check of section 4.3 estimates the resulting bias but can rarely certify it, so `requery` mode (the randomly stratified one-hot estimator over executed actions) is the default for gate claims. In `single_m` mode the JSON action must also agree with `pick(pi_mix_pct, k_draw)` (`action_consistent`, section 4.1); `requery` uses the executed actions and does not need that.
3. `q_t` is a function of `I_t` and the action only. Anything computed from the later part of the hand (including villain's later cards) is forbidden; `assert_q_measurable` enforces this on the loader.
4. Hero's cards in `c_0` must not be used to choose `V0`'s normalising constant from the sample.
5. Failed decisions (section 2.4 rule 3) use the point-mass convention with `c_t = 0`; the bias bound `B_fail` is reported next to the u-independence check of section 4.3.
6. A per-decision omission of `c_t` is allowed only under the rule of section 2.4 rule 6.

Expected gain (not a promise): the paper reports about 3x SD reduction for full AIVAT in HUNL with an imprecise abstraction-based value function, but only about 18% for MIVAT alone and 39% for MIVAT with imaginary observations; AIVAT-lite has no imaginary observations, so the plan's VR3 (RAW / 3) is a target that AIVAT-lite may not reach. Measure it per arena (TBD-spike).

### 3.5 E3 cost model and the `no_action_cv` mode

E3 needs `q` for every hero decision of every evaluated hand (or a decision-level omission that satisfies section 2.4 rule 6).

| Case | Source of `q` | Marginal cost |
|---|---|---|
| Hero is Tier B or C (the gate case) | The agent's own decision result already carries the hero-hand EVs (`SolverResult`): `q_source = live` for a solve at the decision, `cache` when the node came from the flop cache or precompute (`oracle_api.md` ladder step 1; at 200bb live flop solving is off, D14, so flop decisions are `cache`), and the originating solve for a held handle (`handle_reuse`, tolerance of the originating root, section 2.1). A cached `q` is valid for E3 because it is a function of public state and hero's hand only | No extra solves. A cache miss at 200bb falls to the oracle ladder (nearest cached spot, `approx`, not `gate_ok`): still an `I_t`-measurable `q`, allowed and flagged (section 2.4 rule 5) |
| Hero is Tier A, or any run against Slumbot/GTO Wizard where hero has no live solve | "Shadow solve": a `q`-only oracle request at the `gate` preset, cached by `SpotKey` (`oracle_api.md` section 8) so both legs, both agents and repeated spots reuse it. Run by `fill_shadow_q(hands, oracle, budget_hours)` (section 10), the only function in `eval/` that calls the oracle; `estimate_cv` itself is pure. Hands are chosen in the pre-registered random order of section 2.4 rule 6 | `shadow_hours = n_hands x s x t_solve / 3600`, with `s` shadow solves per hand (0.5 to 0.7: hands reaching the flop plus off-menu re-solves; TBD-spike) and `t_solve` the mean solve time of the preset. Guess (unmeasured): a `fast` flop solve of 5 to 10 s, so 20,000 hands cost 13.9 to 38.9 solver-hours (20,000 x 0.5 x 5 s = 50,000 s; 20,000 x 0.7 x 10 s = 140,000 s). Measured references (`solverbot_mvp.md` 0.2, `m1r`-like menu at 0.5% pot, treating every shadow solve as a flop solve, an upper bound): 46.6 s monotone and 233.7 s rainbow give 20,000 x 0.5 x 46.6 s = 129 h up to 20,000 x 0.7 x 233.7 s = 909 h. Under `flop_policy = cache`, `t_solve` is replaced by `(1 - hit rate) x t_miss` |
| E3c board-card terms (optional) | `V_s(c)`, the oracle EV of hero's hand at the next street root for every candidate card `c` (up to 45 turn or 44 river cards per chance node). The only free source is the per-card values at the chance node of a street solve the arena already holds; otherwise each card would need its own solve, one to two orders of magnitude more than the `q` of hero's actual decisions | E3c is **off unless free**: it is enabled for a run only if `V_s(c)` for all `c` comes from solves already held at no extra cost. `oracle_api.md` is not assumed to expose a per-card chance-node query, so the default is off (TBD-spike, cross-spec item 13g) |

Throughput references (all TBD-spike, from `solverbot_mvp.md` 11.1 and 11.7): at 200bb with the `m1r`-like menu and one shared flop handle, `E[solver seconds per hand] = p_flop x n_handles x t_flop + E[turn/river]` with `p_flop = 0.5` gives 24.3 s (`t_flop = 46.6 s`) and 117.85 s (`t_flop = 233.7 s`) per hand, i.e. 148 and 30.5 hands/hour at `W = 1`, `n_handles = 1`. These are the only measured inputs; `m1` itself is unmeasured (its proxy `v1` took 264.6 s on a monotone flop). Section 6.7 uses the same formula for the gate budget.

`no_action_cv` mode (renamed from "degraded", which `oracle_api.md` D12 uses for a property of a `SolverResult`): when `q` is unavailable for a whole run (budget exhausted or oracle failure), use E1 plus the hole-card correction `c_0` only (no action CV). The report names the mode `no_action_cv`, and sample-size planning uses `sigma_NOACV` = 8.0 (TBD-spike; guess RAW / 1.43) from section 5.1. The estimator remains unbiased; only the SD differs. Per-decision omissions inside an otherwise full run are governed by section 2.4 rule 6 and appear in the per-run counts of `q_source` (`live`, `cache`, `shadow`, `none`) that form the run's `mode`.

### 3.6 E4: paired common-random-number evaluation (candidate versus incumbent)

Data flow. Corrections are applied per hand first, then hands are combined into pairs: `adjusted_results(hands, ...)` returns `Y_i` per `hand_id` (E1, then E3 with hero = the agent whose side is corrected; section 10), `pair_values(pairs, adj)` combines the two legs of each pair into `Z_j`, keyed by the pair's `deal_index`, and `paired_diff` builds the statistic. A pair with a missing leg is absent from the dict (never a `NaN` and never a shifted position), which is what the sequential gate's look rule needs (section 6.4 item 2). Pair dicts are `{pair_id, deal_index, legs: [eval_hand, eval_hand]}`.

Two objects, never mixed:

| Form | Definition | Use |
|---|---|---|
| Head-to-head (gate) | `d_j := Z_j` of section 1.1: `C` plays `I` in both seats on the same deal, `d_j = (Y_C,leg1 + Y_C,leg2) / 2` in bb with E1 and E3 (hero = `C`) applied per leg first; `E[d] = Delta / 100`. `I` is named in section 6 (SolverBot at Tier B admission, the previous promoted version afterwards). Input: pair dicts with one `eval_hand` per leg, `hero` = `C`, and `adj_cand`; output: `dict[int, float]` of `d_j` by `deal_index` | The G3 statistic (section 6). `paired_diff(pairs_cand, adj_cand=adj, mode="h2h")` |
| Anchor-difference (diagnostic) | `d_j = Z_j(C vs A) - Z_j(I vs A)` on identical deals against a fixed anchor `A`; `u` shared by the `(draw_key, canon_prefix)` rule. Input: two pair-dict lists and their `adj` dicts; the statistic is defined on the `deal_index` values present in both | Diagnostic only, and the G5(a) statistic. It measures `V(C vs A) - V(I vs A)`, which is not `C vs I` (transitivity fails in poker). May substitute for the gate only if the head-to-head `sigma_delta_hand` is infeasibly large, and then the report says "proxy". `paired_diff(pairs_c, pairs_i, adj_c, adj_i, mode="anchor")` |

Estimator ids used by the claim object and the pre-registered list (section 11): `E0` (raw, pair-clustered when pairs exist), `E0+E1`, `E2` (duplicate pair estimate), `E3` (E1 plus the corrections named by `use`), `E4h2h`, `E4anchor`, `E6`. The corrections are named `E3a` (action), `E3b` (hole card) and `E3c` (board card); in code `use=("allin", "action", "hole", "board")` selects E1, E3a, E3b and E3c respectively.

### 3.7 E5: uncertainty quantification

| Case | Method |
|---|---|
| Win-rate CIs (E0 to E4, fixed sample) | t-interval on unit values; unit = hand (E0), pair (E2). 95% two-sided unless a gate says otherwise. `ci_type = "fixed_t"` |
| Held-out EV loss (section 7) | Cluster bootstrap resampling `cluster_id` as the unit, B = 2,000 (TBD-spike); percentile intervals; paired bootstrap for version comparisons. `ci_type = "bootstrap"` |
| Sequential gate (section 6) | Group-sequential boundaries on the Z statistic of cumulative pair-level `d_j`. The interval reported at a stopping look is the repeated confidence interval `Dhat_k +/- b_k x SE_k` at the stopping look (or the final look): the `b_k` are the one-sided 0.025 boundaries of section 6.1, so the symmetric interval has coverage at least 95% simultaneously over all looks. `ci_type = "repeated"`. A plain t-interval on the cumulative `d_j` after optional stopping is narrower than the decision it accompanies and is never reported for gate or milestone claims |
| Human sessions (section 9) | Normal-normal posterior (closed form or grid), credible intervals. `ci_type = "credible"` |
| Multiple legs | Intersection-union rule. A version is promoted only if every leg passes at its own level. The promotion error for a candidate that violates at least one leg's null is at most the alpha of any violated leg; unconditionally it is bounded by `max_i alpha_i = 0.05` (G1, G2, G4, G5 use 0.05; G3 uses 0.025). G3's 0.025 controls only the case where the duplicate null is the one that is true. The gate is never described as having an overall alpha of 0.025. The cost of the rule is power, which is reported. |

### 3.8 E6: bot-vs-human replay control variate (human sessions)

For each human hand `i` (deal `x_i`, human seat `g_i`), the bot plays both seats of the same deal against itself (no memory problem: the human never sees it). The estimate of the bot's win rate against this human is built from `Y_i = r_h,i - r_self,i + vhat_{g_i}`, where `r_h,i` is the bot's result in the live hand (after E1 and E3 bot-side corrections), `r_self,i` the bot-vs-itself result at the same deal and seat, and `vhat_seat` the bot-vs-itself seat mean estimated on an independent self-play sample of `N_v` random deals (`N_v >= 20,000` pairs, TBD-spike). `E[r_self(deal, seat)] = v_seat` over random deals, so `E[Y] = E[r_h] + (vhat_seat - v_seat)`: unbiased up to the error of `vhat`. `vhat` must come from deals independent of the session: using the session's own deals makes the point estimate equal to the raw mean and the SE understated. `vhat` is passed as `VHat(seat_means, source_deal_ids, n)` (section 10) so the function can reject any overlap between `source_deal_ids` and the session's deals. The report adds `Var(vhat)` to the SE, and prints the measured correlation of `r_h` with `r_self` as the realised variance reduction. API: `estimate_replay()` (section 10); test T34.

### 3.9 What is feasible per opponent

| Arena | Cards dealt by | E0 | E1 all-in | E2 duplicate | E3 action CV | E3 hole-card CV | E3c board-card CV | Notes |
|---|---|---|---|---|---|---|---|---|
| Local: SolverBot, previous versions, scripted bots | us (`deal_key`) | yes | yes | yes | yes (hero side only in v1) | yes | yes (villain cards logged on every hand) | Primary arena. Only arena with true duplicate. |
| Slumbot API | server (`sample_api.py` shows no seed or card parameter) | yes | only if the final response reveals the bot's hole cards (the sample client does not read such a field; `solverbot_mvp.md`'s live probe of 2026-10-16 saw `bot_hole_cards`, to be confirmed on real final responses, TBD-spike) | no | yes (hero's `q` from shadow solves, section 3.5) | yes | no (cards seen only at showdown) | Seat given by `client_pos`, not controlled: use the stratified mean (section 1). Slumbot's own action probabilities are unknown, so its actions are not corrected. No baseline or server-side variance reduction is assumed. Report on-tree-sizes-only (`villain_offtree = false` subset) and unrestricted separately. |
| GTO Wizard Benchmark API | server | not computable locally | no | no | no | no | no | The API returns only chips won or lost per hand (client README); AIVAT is applied by the benchmark and its published bb/100 and interval are quoted as-is. Hands are eval-only and never enter training, mining or distillation sets. Our logs for these hands may feed only the audit tables, never the `train/` loaders (loader guards check `source != "gtow"`). |
| Humans | us (local) | yes | yes (cards visible at showdown) | indicative only (memory) | yes (bot side) | yes | no (cards seen only at showdown) | Sections 3.8 and 9. |

## 4. Draws, policy marginals and the u-independence guard

### 4.1 The draw, seeds and execution grids (normative)

The action CV needs `pi_t`, the true distribution of the executed action given `I_t`. This section is the one definition of the draw that the arena, the SolverBot, the LLM prompt builder and the exporter all use. The formula text is owned by `solverbot_mvp.md` 2.1 (which already carries golden values); it is restated here so that tests can cite it, and the conflicting rules of `hand_history_schema.md` 3.2 and 3.4 (`rng_u` from `hand_uid`; its recommendation of this spec's earlier `(deal_seed, seq)` keying, `crn-seq-v1`, which is withdrawn) and `prompt_template_v1.md` 4.11 (play-time `k` from a blake2b of `hand_seed`) are replaced by it.

Freeze status. The `u1` rule below is the single draw rule (decision recorded 2026-10-17, owner `eval/`). `tests/golden/determinism.json`, holding the vectors of this section, is committed by the eval owner in Stage 0a and loaded by every spec's test suite, and each sibling spec must cite it. Formerly blocked until the siblings were amended (section 13, items 13d and 13e, closed in v1.3): T35, T36, T17 and T22 here, `hand_history_schema.md` PT-11 (`rng_algo` default must become the `u1` algorithm and `rng_k`, `rng_u` must follow this rule), `prompt_template_v1.md` 4.11 (`k = (m * 100) >> 53` from this rule, not a blake2b), `action_translation.md` 8.4 (`u_map`), and `solverbot_mvp.md` 2.1 (add `agent_salt` and `draw_key`; the formula is already identical).

```
H64(s)   = int.from_bytes(sha256(s.encode("utf-8")).digest()[:8], "big")
unit(s)  = (H64(s) >> 11) / 2**53                    # float in [0, 1)
draw_key = deal_key                                  # always: local f"{deal_seed}:{deal_index}", external f"{external_service}:{external_ref}" (hand_history_schema.md 3.4)
key      = f"{draw_key}|{canon_prefix}"              # canon_prefix = "/".join(REAL tokens of every action already played in this hand,
                                                     #   no blind posts, no board cards, section 2.2); empty string for the first decision
suffix   = f"|{agent_salt}" if agent_salt else ""    # empty in production; scripted bots append their name here (solverbot_mvp 11.2)
m        = H64(f"u1|{key}{suffix}") >> 11            # 53-bit integer (= the integer inside unit())
u        = m / 2**53                                 # float in [0, 1), exact in binary64
k_draw   = (m * 100) >> 53                           # integer 0..99, integer arithmetic only (floor(100 * u) can disagree at boundaries); the prompt prints f"0.{k_draw:02d}"
```

Golden vectors (`deal_key = "42:0"`; the first four unsalted values are the ones in `solverbot_mvp.md` 2.1 and were reproduced independently; the salted values use `agent_salt = "nullA"`; the last two prefix rows add an off-menu size and an all-in, recomputed 2026-10-17). Test T35.

| `canon_prefix` | `u` (unsalted) | `k_draw` | `u` with `agent_salt = "nullA"` |
|---|---|---:|---|
| `""` | 0.7683582699655918 | 76 | 0.07286906162513396 |
| `"raise:250"` | 0.5525652107581241 | 55 | 0.9623331019096053 |
| `"raise:250/raise:900"` | 0.044440680793982335 | 4 | 0.6938427487817661 |
| `"raise:250/call/check/bet:165"` | 0.7094764077268516 | 70 | 0.30416774509274125 |
| `"raise:250/call/check/bet:410/call"` (off-menu real size) | 0.24835388105150458 | 24 | 0.6160375590263294 |
| `"raise:250/call/check/bet:375/call/check/allin:19375/call"` (all-in, called) | 0.4566434341439154 | 45 | 0.38696161339545276 |

External key vector (T35; replaces the withdrawn `srv:` surrogate): `draw_key = deal_key = "slumbot:S-000007:12"`, `canon_prefix = ""`, unsalted: `u = 0.8330853370518215`, `k_draw = 83`.

Consequences, stated on purpose: (a) both legs of a duplicate pair, and both agents at the same public history, draw the same `u` (common random numbers); (b) re-running a hand from the DB reproduces every draw; (c) `u` depends on the action history, so when two agents diverge their later draws decorrelate, which is harmless for the estimators; (d) Stage 1 logs correlate draws across the two legs of a pair, so Stage 1 must treat a pair as one unit.

Execution grids. The LLM sees only the integer `k_draw`, so the action it can execute is `pick(mix_pct, k_draw)` over the 100-point grid, not an inverse CDF over continuous `u`. Tier C uses the continuous `u`:

| Tier | What the agent sees | Executed action given the draw |
|---|---|---|
| A (blind) | `k_draw`; states `m_pct = pi_mix_pct` | `pick(m_pct, k_draw)` |
| B (table, solver check) | `k_draw`; the `[SOLVER]` block (`s_pct = pi_solver_pct`); states `m_pct` | `pick(m_pct, k_draw)` if `accept` of that action, else the override `pick(s_pct, k_draw)` (not re-checked, section 2.1) |
| B, solver hidden | `k_draw`; blind prompt; states `m_pct` | as Tier B: the check and the override read the oracle's `s_pct` and `accept` although the prompt does not show them |
| C (SolverBot) | nothing; continuous `u` | inverse CDF of `freq_used` at `u` (legal order, strict `>`, last positive action absorbs rounding, `solverbot_mvp.md` 7 step 4) |

`pick` is `prompt_template_v1.md` 5.5 (intervals `[cum_{i-1}, cum_i)`, strict `>`; zero-mass actions are never picked; over `k = 0..99` index `i` is selected exactly `m_pct[i]` times).

Dependency (owned by the prompt/agent spec): the action JSON carries `mix` as integer percents in `[LEGAL]` order summing to 100 (`prompt_template_v1.md` 5.2). The harness computes `a_check = LEGAL[pick(mix, k_draw)]` and logs `action_consistent = (a_check == action)`. The executed action is the model's JSON action (the prompt spec's repair rule, if enabled for Tier A, is applied before logging and the raw and repaired rates are both reported). Pre-registered metric: the inconsistency rate (target at most 0.5%, TBD-spike). If the rate exceeds the target, E3 for that agent uses the re-query estimator (section 4.3 step 4), whose definition uses the executed actions and therefore does not rely on the stated mix agreeing with the action. A policy without a stated mix can only use the re-query estimator.

Other seeds (every derived seed that is stored or used as a deal seed is `H64(...) & MASK63` with `MASK63 = 2**63 - 1`, because `hand_history_schema.md` stores signed 64-bit integers and `CHECK`s `deal_seed >= 0`; all from `sha256` of a keyed string, so any decision can be replayed; `key` and `suffix` as above; `skey = f"{key}{suffix}"` in play and the `spot_id` for held-out spots):

| Stream | Definition |
|---|---|
| think-decode seed | `H64(f"think\|{key}{suffix}")` (the serving stack's sampling seed) |
| re-query / marginal jitter `v_j` | `unit(f"req\|{skey}\|{j}")` |
| re-query / marginal decode seed | `H64(f"reqdec\|{skey}\|{j}")` |
| replicate decode seed (noise floors, u-check) | `H64(f"reqdec2\|{skey}\|{j}")` |
| shadow-solve order, `q`-omission flag | `H64(f"shadow\|{hand_id}")`; `unit(f"qflag\|{draw_key}")` (section 2.4 rule 6) |
| G3 deals (section 6.4) | `deal_seed = H64(f"g3\|{gate_seed}") & MASK63`, `deal_index = i` (pilot: `f"g3pilot\|{gate_seed}"`, masked likewise); `MASK63 = 2**63 - 1` |
| G5 anchor deals (section 6.4) | `g5_seed(anchor_id) = H64(f"g5\|{anchor_id}\|{anchor_version_hash}") & MASK63`; golden `g5\|solverbot_v1\|ab12` gives `17795829585159670078 & MASK63 = 8572457548304894270` (recompute and pin in `tests/golden/determinism.json`) |

`agent_salt` is empty for every production gate and differs per agent only in the null-hypothesis tests (T21a/c): SolverBot, the LLM prompt builder and the scripted bots all take the salt through the same `suffix` position.

Determinism requirement for LLM agents in a gated run: decoding uses the keyed seed above (or temperature 0 for the think block) and a batch-invariant mode, or a mix cache keyed by `(weights_hash, prompt_hash, decode_seed)`. The serving stack must pass a determinism test (T31): the same prompt, 100 repetitions under varying batch composition, identical tokens. If it cannot, CRN holds only at the policy level and `sigma_delta_hand` must be re-measured with the real stack (pilot rule, section 6.3). The oracle side has its own requirement (section 3.3, T31b). Reported: the measured divergence probability `d` between the candidate and the incumbent, the same-`u` repeat total variation (noise baseline), the serving determinism result and `oracle_deterministic`.

### 4.2 `policy_marginal(m_pct, s_pct, accept, legal_order, grid)` (pure function, exact)

Inputs: stated mix `m_pct` (integer percents, Tier A/B), solver mix `s_pct` (integer percents, Tier B) or `s = freq_used` (floats, Tier C), the recorded `accept` array, the legal order, and `grid` in {`"k100"`, `"continuous"`}. Support is defined once, in `oracle_api.md` D11: an action is in support iff `freq_used > 0` after optional purification (`purify_min_freq`, default 0, TBD-spike), recorded as `in_support` (section 2.1); `accept(a)` is true iff `a` is in support and its EV loss against the best action is at most `X = max(0.3 bb, 2 x solver tolerance)`. The exporter does not recompute `accept` from the serving stack; it reads it and checks it against the stored `q` and `in_support` (validator rule 3).

| Tier / grid | Output |
|---|---|
| A, `k100` | `pi(a) = m_pct[a] / 100`, exactly (`pick` selects index `i` for exactly `m_pct[i]` of the 100 values of `k_draw`) |
| B, `k100` | `exec(k) = a_m(k)` if `accept[a_m(k)]` else `a_s(k)`, with `a_m(k) = pick(m_pct, k)` and `a_s(k) = pick(s_pct, k)`; `pi(a) = (1/100) x #{k in 0..99 : exec(k) = a}`. Exact enumeration of the 100 grid values; sums to 1 within 1e-12 |
| C, `continuous` | `pi = freq_used` (the inverse CDF of a uniform `u` reproduces the frequencies exactly); `m` ignored |
| Failed decision (any tier) | point mass on the executed fallback action (section 2.4) |

The Tier B marginal is exact for the pair `(m_pct, k_draw)` of one decision; it equals the true marginal over decoding noise only if the check of section 4.3 resolved and passed (the stated mix does not depend on `k_draw`). T7 checks the enumeration against an independent brute-force implementation, `pick` against the prompt spec's function, and Tier C against SolverBot's selector.

### 4.3 Marginal estimators, the u-independence check and the fallback

Notation: the stated mix is a function `M(I_t, k_draw, xi)` of the information state, the integer draw shown in the prompt, and the decode randomness `xi`. If, for each fixed `xi`, `M` does not depend on `k_draw`, then conditional on `xi` the action is distributed as `pick(M(xi), k_draw)` with `k_draw` independent of `M`, and the correction `sum_a M(a) q(a) - q(a_t)` has conditional mean zero. Decode noise itself is therefore harmless; `k_draw`-dependence is what breaks the single-mix estimator. Symbols: `n_requery = 8` and `n_think = 4` are design values (TBD-spike); `k_draw` is always the integer prompt draw.

**Draw schedule and the three estimators.** For a context key `skey` (section 4.1) and a call count `n`, the schedule is, for `j = 0..n-1`: `v_j = unit(f"req|{skey}|{j}")`, `u_j = (j + v_j) / n`, `k_j = (100 * (j * 2**53 + m_j)) // (n * 2**53)` (`m_j` is the 53-bit integer behind `v_j`, the integer form of `floor(100 u_j)`), decode seed `H64(f"reqdec|{skey}|{j}")`. Call `j` is the agent's own prompt with `[RNG]` set to `k_j` (everything else identical), decoded with that seed. It yields the stated mix `m_j` (integer percents) and the JSON action `a_j`; the executed action `e_j` is `a_j` after the Tier B check (the check reads the decision's own `accept` and `pi_solver_pct`, which do not depend on `k`: an unaccepted `a_j` is replaced by `pick(s_pct, k_j)`). Three estimators come from the same calls:

| Estimator | Definition | Valid when |
|---|---|---|
| one-hot (`pi_1hot`) | `pi_1hot(a) = (1/n) sum_j 1[e_j = a]` | Always: no assumption on `k`-dependence or on `action_consistent`, because it uses the actions actually executed |
| smooth (`pi_smooth`) | `pi_smooth = (1/n) sum_j policy_marginal(m_j, s_pct, accept, legal, "k100")`: each call's stated mix is enumerated over all 100 values of `k`, so there is no pick noise | Only if the check below resolved and passed and `action_consistent` holds (it assumes the executed action follows `pick(m_j, k)`) |
| stated-mix average (`m_bar`) | `m_bar = (1/n) sum_j m_j / 100` | It describes the model's stated mix, not the executed marginal; used by G2 |

Unbiasedness of `pi_1hot` in two lines: `u_j` is uniform on its stratum `[j/n, (j+1)/n)`, so `k_j` ranges over the grid and the average over `j` of `P(e_j = a)` equals `(1/100) sum_k P(exec(k) = a) = pi(a)`, decode noise and any `k`-dependence included (`floor(100 u)` of a uniform `u` is uniform on 0..99); and `pi_1hot` is computed from calls independent of the realised `(k_draw, xi)`, so `E[sum_a pi_1hot(a) q(a) - q(a_t) | I_t] = 0`. A fixed grid `k_j = floor(100 (j + 0.5) / n)` is a deterministic quadrature, not a random draw, so `E[pi]` differs from `pi` by the quadrature error; the fixed grid is not used.

**Where each estimator is used (the `spot_marginal` contract).** `spot_marginal(agent, spot_or_context, prompt_mode, n, estimator) -> dict` runs the schedule for `n` calls (one LLM call per `j`) and returns the requested estimator; Tier B applies the check from the spot's oracle record. `n_marg` is the call count of the executed marginal: `n_think` in `single_m` mode, `n_requery` in `requery` mode.

| Use | `exact` (Tier C, scripted) | `single_m` (check passed) | `requery` (default when the check does not pass) |
|---|---|---|---|
| Play-time `pi_t` for E3 | `freq_used`, no calls | `policy_marginal` of the realised call, no side calls | `pi_1hot` with `n = n_requery` online side calls per decision with more than one legal action |
| Held-out EV loss G1, G4 (`marginals[spot_id]`) | n/a | `pi_smooth`, `n = n_think` calls per spot | `pi_1hot`, `n = n_requery` calls per spot |
| G2 mixing fidelity | n/a | `m_bar`, `n = n_think` | `m_bar`, `n = n_think` (the stated mix is what G2 measures, in both modes) |
| Probe locks P-R, P-T, P-L (per `(node, combo)`) | n/a | `pi_smooth`, `n = n_think` | `pi_1hot`, `n = n_requery` |

LLM calls per spot (and per `(node, combo)`) are therefore `n_think` (4) or `n_requery` (8), not their product. The side calls of play-time re-query run online in the serving stack, side-effect free, and are budgeted in 6.7. `pi_1hot` with `n = 8` takes values in multiples of 1/8; that is exact in expectation but coarse for a best response to a lock, so a probe in `requery` mode reports that its locks are quantised and uses `n_requery` as the minimum.

**The check.** Before any AIVAT-style run on an LLM agent, estimate the bias that the single-mix correction would introduce.

1. States: 300 states sampled from the `on_policy` set stratified by street (100 flop, 100 turn, 100 river; TBD-spike), each with its `SolverResult` pinned by `SpotKey`. For each state run the schedule with `n = 8` and compute for each call the correction the single-mix estimator would use, `c_j = sum_a pi_call_j(a) q(a) - q(e_j)` with `pi_call_j = policy_marginal(m_j, ...)`. Per state `ebar_s = mean_j c_j` (an unbiased estimate of `E[c_t | I_t]`, which is zero under `k`-independence; it is the bias that single-mix E3 adds per decision, since `Y` contains `sum_t c_t`). Per hand `ebar_hand = sum_g d_g x mean_{s on street g}(ebar_s)` (`d_g` of section 7.2) with a cluster SE over flop classes, `SE_hand`.
2. Pass criterion: `|ebar_hand| + 2 SE_hand <= tau_bias := 0.1 x m_ref / 100` bb per hand, with `m_ref = 1 bb/100`, the plan's non-inferiority margin (a fixed, named reference: not an MDE and not a per-estimator figure), so `tau_bias = 0.001` bb/hand. The check also reports `resolved := (2 SE_hand <= tau_bias)` and the number of calls it would need, `n_needed = (2 x D x sd_c / tau_bias)^2` with `D = sum_g d_g` and `sd_c` the measured SD of `c_j`. Worked example (TBD-spike inputs): `D = 3.5`, `sd_c = 0.3` bb gives `(2 x 3.5 x 0.3 / 0.001)^2 = 2,100^2 = 4.41 million` calls, against 2,400 in the 300-state run. The honest reading is that sampling can detect a large bias but cannot certify one at a tenth of the margin, so **`requery` is the default mode for gate and milestone claims**, and `single_m` is allowed for sanity, triage and diagnostic runs with `ebar_hand` and its SE printed as a caveat. A gate may use `single_m` only if the check resolved and passed.
3. Diagnostics, reported and not gated: `TV_max = max_{j,j'} TV(m_j, m_j')` over the 8 calls of a state, the noise baseline `TV_noise` (the same statistic over 8 calls at one fixed `k` with the replicate decode seeds `reqdec2`, so decode noise alone), and `TV_excess = max(0, TV_max - TV_noise)`; median and 95th percentile over states of each. A median `TV_excess` near zero supports `k`-independence; a large one explains a failed check. Using the raw `TV_max` without the baseline would fail agents whose think tokens simply diverge between seeds.
4. Bias bound terms reported with the run: `B_fail = sum_g d_g f_g mean_states(range(q))` (section 2.4 rule 3, all modes) and, for `single_m` runs, `B_incons = sum_g d_g x r_inc x mean_states(range(q))` with `r_inc` the measured inconsistency rate (the single-mix marginal is not exact when the action disagrees with `pick(m, k)`). `requery` mode needs no `B_incons`: its estimator uses the executed actions. The thresholds are not pass/fail by themselves; they make the size of the caveat visible.
5. `single_m` mode: `pi_marginal = policy_marginal(m_pct, s_pct, accept, legal_order, "k100")` using the single mix generated for the realised draw (`pi_marginal_source = single_m`).
6. `requery` mode: at each decision run the schedule with `n = n_requery`, `skey = f"{key}{suffix}"`, store `requery_k`, `requery_mix_pct` and `requery_exec` (the executed actions `e_j`) in the record, and set `pi_hat = pi_1hot` (`pi_marginal_source = requery`). The stated-mix form is not used here, so an agent whose JSON action disagrees with `pick(mix, k)` (5% of draws in T8's fake agent) is still estimated without bias. Cost: `n_requery` extra LLM calls per hero decision, in the cost row and in the LLM-call budget of 6.7; the report states which mode was used and why.
7. SolverBot (Tier C) and scripted bots have exact `pi` by construction.

A design alternative that would make `k`-independence exact, and the check and the extra calls unnecessary, is a two-stage decode: decode the `estimate: mix` part of the think block from a prompt without `[RNG]`, then have the harness insert the draw and decode the rest. It changes the prompt contract (shared decision 5) and is recorded as an open question (section 13), not assumed.

## 5. Power and sample-size table

### 5.1 Formulas

Let `sigma` be the per-hand-equivalent SD in bb for the chosen estimator (section 1.1), `n` the number of hands.

| Quantity | Formula |
|---|---|
| Standard error (bb/100) | `SE = 100 * sigma / sqrt(n)` |
| 95% half-width | `1.95996 * SE` |
| Minimum detectable edge, two-sided alpha = 0.05, 80% power | `MDE = (z_{0.975} + z_{0.80}) * SE = 2.8016 * SE` (z_{0.975} = 1.95996, z_{0.80} = 0.84162) |
| Hands needed for edge `delta` (bb/100) | `n = ((z_{1-alpha/2} + z_{1-beta}) * 100 * sigma / delta)^2` |
| SD implied by a published SE at `n` hands | `sigma = SE_bb100 * sqrt(n) / 100` |

Working sigma values (all are guesses until measured: every value is (TBD-spike)):

| Label | sigma (bb/hand) | Derivation |
|---|---|---|
| RAW | 11.4 (TBD-spike) | Plan: inferred from SpinGPT's +13.4 +/- 12.9 over 30k hands (95% CI). Re-measure at 200bb in Stage 0b. |
| NOACV | 8.0 (TBD-spike) | `no_action_cv` mode (E1 plus hole-card CV only, section 3.5): guess about RAW / 1.43 (11.4 / 8.0 = 1.425). |
| VR3 | 3.8 (TBD-spike) | RAW / 3, the plan's "about 3x" for duplicate plus an AIVAT-style estimator. The 3x is a full-AIVAT figure (68% SD cut); AIVAT-lite without imaginary observations may fall short (paper: 18% to 39%). |
| GTOW | 2.5 (TBD-spike; range 2.1 to 2.8) | `PLAN.md` section 7 states SD about 3-4 bb/100 at 5k hands as a standard error (half-width +/-6-8). `sigma = SE * sqrt(5000)/100` = 2.12 (SE 3), 2.83 (SE 4); centre 2.5. Use 2.8 for pessimistic planning. The benchmark README ("almost 10x" SD reduction) and the arXiv abstract (equal significance with ten times fewer hands, about a 3.2x SD reduction) disagree; the abstract's reading matches the plan's VR3, so the range above is kept and the column is not claimed to be pessimistic. |

### 5.2 Table (computed with the formulas above; T11 reproduces every cell to two decimals)

Cells: SE (bb/100) / 95% half-width / MDE at 80% power.

| Hands | RAW, 11.4 | NOACV, 8.0 | VR3, 3.8 | GTOW, 2.5 |
|---:|---|---|---|---|
| 5,000 | 16.12 / 31.60 / 45.17 | 11.31 / 22.17 / 31.70 | 5.37 / 10.53 / 15.06 | 3.54 / 6.93 / 9.91 |
| 20,000 | 8.06 / 15.80 / 22.58 | 5.66 / 11.09 / 15.85 | 2.69 / 5.27 / 7.53 | 1.77 / 3.46 / 4.95 |
| 50,000 | 5.10 / 9.99 / 14.28 | 3.58 / 7.01 / 10.02 | 1.70 / 3.33 / 4.76 | 1.12 / 2.19 / 3.13 |
| 100,000 | 3.60 / 7.07 / 10.10 | 2.53 / 4.96 / 7.09 | 1.20 / 2.36 / 3.37 | 0.79 / 1.55 / 2.21 |
| 400,000 | 1.80 / 3.53 / 5.05 | 1.26 / 2.48 / 3.54 | 0.60 / 1.18 / 1.68 | 0.40 / 0.77 / 1.11 |

GTOW range (sigma 2.1 to 2.8): at 5,000 hands SE 2.97 to 3.96 and MDE 8.3 to 11.1; at 20,000 hands SE 1.48 to 1.98 and MDE 4.2 to 5.5.

Hands needed for 80% power at two-sided alpha = 0.05:

| True edge (bb/100) | RAW | NOACV | VR3 | GTOW (2.5) |
|---:|---:|---:|---:|---:|
| 1 | 10.2M | 5.02M | 1.13M | 491k |
| 2 | 2.55M | 1.26M | 283k | 123k |
| 3 | 1.13M | 558k | 126k | 54.5k |
| 5 | 408k | 201k | 45.3k | 19.6k |
| 10 | 102k | 50.2k | 11.3k | 4.9k |

Consequences used elsewhere in this spec: (a) a +5 bb/100 claim against Slumbot needs about 400k raw hands (MDE 5.05 at 400k), versus the 20 to 30k used for the sanity check, which is why Slumbot is a sanity check; (b) the GTO Wizard triage run (5k hands) can only expose gaps larger than about 9.9 bb/100 at 80% power (8.3 to 11.1 over the sigma range), and a claim run (20k+) can resolve about 5.0 bb/100 (4.2 to 5.5); (c) a 1 bb/100 non-inferiority margin between two similar agents is only testable with a common-random-number `sigma_delta_hand` near or below 1.57 (section 6.3).

## 6. Promotion gate (Stage 3 and Tier B admission)

A candidate is promoted to incumbent only if every leg G1 to G5 passes or, for G3 only, ends `informational` under the rules of 6.1 and 6.3 (and then pays the ledger charge of 6.8). Evaluation sets and seeds are frozen before the candidate is trained; the run ledger records them. Error control is the intersection-union rule of section 3.7 (no overall alpha of 0.025 is claimed).

### 6.0 Which agent each leg scores, and where the gates run

| Item | Rule |
|---|---|
| Default gate configuration | The arena legs (G3, G5, the SolverBot line) run at the first configuration for which `budget_plan` (6.7) returns a status other than `infeasible`, tried in this order: 200bb with menu `m1`, 100bb with `m1`, 100bb with `m1r` (the default build of `solverbot_mvp.md`). `choose_gate_config(configs)` does the search from measured `H`, `W` and the flop policy. The chosen depth, menu and flop policy are written to the ledger; numbers from different depths or menus are never pooled. A gate passed at a depth below 200bb is a development gate for that configuration: benchmark claims (GTO Wizard, Slumbot) are 200bb claims and need their own runs. At 200bb live flop solving is off (`oracle_api.md` D14), so flop decisions in a gating arena come from the cache or precompute (`q_source = cache`, section 3.5). Until some configuration is not infeasible, no promotion can proceed and the report says so |
| G1, G2 (EV loss, mixing fidelity) | Gate on `prompt_mode = blind` (the Tier A policy, `[SOLVER]` hidden). In table mode the model can copy the solver block and Tier B adds a solver check, so EV loss there is near zero and says little about learning. The `table` line is reported next to it, not gated |
| G3 (duplicate head-to-head) | Gates on the shipping agent: Tier B (table mode plus solver check) |
| G3-T (informational arm) | "Table mode, solver check off": the same agent with the override disabled, played against the same incumbent. The plan's Stage 1 exit criterion reads "the table-mode agent is at least even with the SolverBot"; the gating arm is the checked Tier B (the shipping agent, shared decision 6), and with the check on, every unaccepted action falls back to the SolverBot's pick, so a pass can hide a weaker unchecked policy. G3-T reports its repeated interval and the override rate next to the gating arm; if G3 passes while G3-T's interval excludes `-m` the report flags `owner_review_required`. At Tier B admission G3-T is recommended with 10,000 hands (an `extra_hands` item, default 0 elsewhere, 6.7) |
| Incumbent `I` of G3 | At Tier B admission (the first promotion of an LLM version into the shipping role, which is the Stage 1 exit "at least even with the SolverBot in a duplicate match") `I` = SolverBot, so G3 is the non-inferiority test `C` versus SolverBot at margin `m`. After admission `I` = the previously promoted version |
| SolverBot line | Every report carries the head-to-head duplicate interval of the candidate versus the SolverBot (informational after admission). Its hands are an `extra_hands` item of the budget (6.7) |
| G3-A (research track) | Tier A blind head-to-head versus the incumbent's Tier A. Informational, run only if the budget of 6.7 allows, reported on its own row |
| G4 | EV loss on blind rows; `invalid_rate` on both modes |
| G5 | Tier B shipping agent against the anchors |
| Ledger | Every ledger row and every `GSDecision` records `tier` and `prompt_mode` of the arm it covers |

| Leg | Statistic | Test | Level |
|---|---|---|---|
| G1 held-out EV loss | per-set paired difference of `EVL_bb100` (candidate minus incumbent; negative is better), flop plus turn plus river, section 7, on the three gated sets `blueprint`, `on_policy` and `off_tree`. `d_g` are fixed constants from the set manifest, the same for both arms, so the statistic is `100 x sum_g d_g x (mean_g L_C - mean_g L_I)`, resampled by cluster (section 7.2). **The `on_policy` set holds the incumbent's frozen, incumbent-visited states** (7.3), so G1 on it measures regression on states the incumbent reaches; it does not charge the candidate for states only the candidate reaches (the non-gating `cand_on_policy` set does, and is reported next to it) | Paired cluster-bootstrap one-sided upper bound on the difference must be at most `eps_ev` on each of the three sets. `eps_ev := max(0.5 bb/100, 2 x SE_meas)`, where `SE_meas` is the measurement-noise SE of section 7.4 (two different re-solves of the same spots). (TBD-spike). Also reported: the paired difference versus the last milestone `M*` with its interval (EV-loss creep), and the cumulative budget of 6.8 | one-sided 0.05 per set |
| G2 mixing fidelity | Mixed node := at least two actions with solver combo frequency at least 0.10 (TBD-spike). Metric: mean `KL(P_solver, P_model)` over mixed-node spots, with `P_model` the stated-mix average `m_bar` of section 4.3 over `n_think = 4` calls at the play temperature, each probability floored at 0.005 (half the 1% grid step, because a stated 0 means "below the grid resolution") and renormalised. Reported next to it, the estimator's noise floor `KL_rep`: the same KL between `m_bar` from the calls of `reqdec` and from the independent replicate calls of `reqdec2` of the same agent on the same spots | Paired cluster-bootstrap upper bound of the difference (candidate minus incumbent) at most `eps_kl` (TBD-spike, set from the Stage 1 pilot and always quoted together with `KL_rep`) | one-sided 0.05 |
| G3 duplicate head-to-head | `d_j` (E4, head-to-head form) | Group-sequential non-inferiority test (6.1 to 6.4) with the harm rule; statuses `pass`, `inconclusive`, `fail_harm`, `informational`, `identical` | one-sided 0.025 |
| G4 regression suite | At least 5,000 frozen postflop spots from the regression hash bucket (section 7.3): 30% mined failures from past cycles (selected only from spots of that bucket) and 70% random blueprint spots of that bucket (both shares are a design choice, owner sign-off, TBD-spike); composition written to the ledger. Both parts are blocklisted from training like a held-out set (the bucket is never in the training pool) | Same paired-bootstrap upper-bound test as G1 with the same `eps_ev` (blind rows); and `invalid_rate <= 0.5%` (TBD-spike) in blind and in table mode | one-sided 0.05 |
| G5 anchor drift and budgets | (a) For each frozen anchor (SolverBot version, v1, scripted bots; versions listed in the config), `n_A = 10,000` CRN pairs (TBD-spike) on that anchor's own frozen deal set (`g5_seed`, 6.4); per-pair statistic `(C vs A) - (I vs A)` (anchor-difference form, a drift control, not C versus I). (b) The cumulative margin and EV-loss budgets of section 6.8 | (a) One-sided 0.05 upper bound on the drop (incumbent minus candidate) at most `eps_drift` (TBD-spike). (b) Budgets not exceeded unless a superiority milestone passes | one-sided 0.05 |

G5(a) is the only control on drift that is measured against fixed opponents; G1 creep and G3 margin creep are bounded by the budgets of 6.8 and, indirectly, by G5(a).

Milestone versions additionally need strict superiority in G3 (section 6.5). Statistical cost is counted in section 6.7 (G3, G5, the SolverBot line and the optional G3-T and head-to-head arms share one compute budget).

### 6.1 G3 design (explicit parameters)

| Parameter | Value |
|---|---|
| Hypotheses | `H0: Delta <= -m` versus `H1: Delta > -m`, `Delta` = `C`'s head-to-head win rate against `I` in bb/100 (section 1.1; `I` per 6.0) |
| Margin `m` | 1.0 bb/100 (the plan's value). Any `m > 1.0` is a change to the plan's gate and requires the owner's sign-off recorded in the ledger before the test (section 6.3). The report headline quotes the `m` used. |
| Overall alpha | 0.025 one-sided for this leg only (section 3.7) |
| Looks | `K = 10`, one per block of `B_hands` hands (`B_pairs = B_hands / 2` pairs); full-size `B_hands = 20,000` (maximum 200,000 hands); `B_hands` and `K` are fixed from the compute budget before the pilot (section 6.7). A full gate needs `B_hands >= 10,000` (5,000 distinct deals per block); below that the leg is informational (6.7) |
| Alpha spending | Lan-DeMets O'Brien-Fleming-type: `alpha*(t) = 2 - 2 Phi(2.24140 / sqrt(t))`, where 2.24140 is `z_{1-alpha/2}` for alpha = 0.025 (the usual 1.96 would give 0.05 at `t = 1`, which is wrong here); planned `t = k/K`, so `alpha*(1) = 0.025` |
| Statistic at look k | `Z_k = (Dhat_k + m) / SE_k`. `Dhat_k = 100 * mean(Z_j)` over exactly the pairs with `deal_index` in `[0, k * B_pairs)` (a dict keyed by `deal_index`; all of them must be present); `SE_k = max(100 * sd(Z_j) / sqrt(n_pairs_k), SE_floor_k)` with `SE_floor_k = 100 * sigma_floor_hand / sqrt(n_hands_k)`, `sigma_floor_hand = 0.5` (TBD-spike). Stratification by seat is automatic in a pair. Observed SE is used even though the plan fixes `t = k/K`; small deviations are accepted (T12 covers unequal block variance of +/-20%). |
| Divergence guard | An efficacy decision is allowed at a look only if at least `N_div = 200` (TBD-spike) pairs have `abs(Z_j^raw) >= 1e-9` bb (computed from the unadjusted results, section 3.3) in the data so far. Otherwise that look is treated as inconclusive. If the guard never opens, the gate ends `informational` with reason `no_divergence`: the two agents play identically in this arena, so there is no head-to-head evidence either way (the harm rule below still applies and the ledger is charged `m_info`, 6.8). Zero-inflated `Z_j` (section 3.3) breaks the normal approximation behind the boundaries, which is why the guard exists. |
| Identity precheck | If candidate and incumbent weights, prompt, menu, temperature and solver settings hash equal, the gate returns `identical` ("identical, not promoted") without running. |
| Efficacy boundary (promote) | `Z_k > b_k` (and the divergence guard open) |
| Inferiority boundary | `Dhat_k / SE_k < -b_k`: futility against equal (`Delta = 0`). It is a flag only: it never stops the run in `gs_run` or in the simulation of 6.2 (`GSDecision.futility_flag`, `futility_first_look`), never changes the decision and consumes no alpha. If it triggers, the owner may abort the run by hand and the report says so. |
| Harm rule | At every look, and at the harm-check block of an informational gate, `(Dhat_k + m) / SE_k < -b_k` (for the single harm-check block: `< -1.960`) means significant evidence that `Delta < -m`: status `fail_harm`, promotion blocked even when the gate is otherwise informational. One-sided 0.025 like the efficacy side |
| No decision at K | `inconclusive`: keep the incumbent; the report says "inconclusive", never "failed to improve by chance alone" |
| Interim data use | Only the pre-registered statistic; no peeking at secondary breakdowns for the decision |

G3 statuses and what they allow:

| Status | Meaning | Promotion |
|---|---|---|
| `pass` | `Z_k > b_k` at some look with the guard open, no harm | Allowed (other legs permitting); ledger charge `m` |
| `inconclusive` | Full run, guard open, no boundary crossed | Blocked |
| `fail_harm` | Harm rule fired | Blocked |
| `informational` | Not run at full size: underpowered at every allowed margin (6.3 step 4), budget (6.7), or `no_divergence` | Allowed (other legs permitting); ledger charge `m_info` (6.8) |
| `identical` | Identity precheck | Nothing to promote |

Boundaries `b_k` on the Z scale, computed by recursive numerical integration with the spending function above (trapezoid rule, 5,001 points per look on `[-9 sqrt(t_{k-1}), b_{k-1} sqrt(t_{k-1})]`, linear interpolation between looks; the first look is `b_1 = z` with upper tail `alpha*(0.1) = 1.36e-12`, effectively unreachable). A coarser implementation (rectangle rule, 2,401 points on `[-9, 9]`) agrees within 0.007, which is why T12 allows 0.02:

| k | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| `b_k` | 6.991 (not usable) | 4.877 | 3.930 | 3.367 | 2.989 | 2.715 | 2.504 | 2.336 | 2.198 | 2.081 |

The implementation must recompute these (it may not hard-code them); T12 checks agreement within 0.02 and that the simulated type I error at `Delta = -m` is at most 0.025 + Monte Carlo error.

### 6.2 Operating characteristics (Gaussian simulation)

Stop logic (exact; this is what `gs_run` does and what the simulation reproduces). Looks `k = 1..K` in order. At look `k` compute `Z_k = (Dhat_k + m) / SE_k`. If `Z_k > b_k` (and the divergence guard is open, which the Gaussian simulation ignores) the run stops with `pass`. Else if `Z_k < -b_k` (the harm rule of 6.1) it stops with `fail_harm`. The two conditions are on the same statistic and cannot both hold. If neither holds the run continues, and after look `K` it is `inconclusive`. The futility boundary of 6.1 (`Dhat_k / SE_k < -b_k`) is a flag only: it is recorded in the look table but never stops the run, so the simulated probabilities below contain no futility stopping (this reading of "non-binding" is the one that keeps `P(promote)` equal to the first-crossing probability of the efficacy boundary).

Setup: `K = 10` blocks of `B_hands = 20,000` hands, block means drawn as `x = rng.normal(Delta, 100 * sigma_delta_hand / sqrt(B_hands), (reps, K))` with `rng = numpy.random.default_rng(7)`, `reps = 40,000`; `Dhat_k` = cumulative mean of the first `k` blocks, `SE_k = 100 * sigma_delta_hand / sqrt(k * B_hands)` (SE treated as known; `gs_operating_chars(..., observed_se=True)` uses the observed SE instead and agrees within 0.002 at 10,000 pairs per block), boundaries `b_k` from `gs_boundaries` (not the printed three-decimal table: they agree within 0.002), `E[hands]` = hands at the stopping look excluding the pilot, `K x B_hands` when no stop. `sigma_delta_hand` is the per-hand-equivalent SD of section 1.1 (`SE at 200k` = `100 * sigma_delta_hand / sqrt(200,000)`). The table was re-simulated on 2026-10-17 with this exact code; T13 reproduces it within 0.01 on every probability (about 4 Monte Carlo SE at p = 0.5) and `E[hands]` within 2%.

Columns: `P(promote)` is the first-crossing probability of the efficacy boundary before any harm stop; `P(harm stop)` is the probability the run ends `fail_harm`; `P(inconclusive)` is the remainder; `P(futility flag)` is the probability that the non-binding futility boundary is crossed at or before the stopping look (informational; the retired column name "P(reject)" meant this and is not a decision). Everything depends on `Delta` and `m` only through `Delta + m`, which is why the `m = 0` rows repeat the shifted `m = 1.0` rows exactly.

| sigma_delta_hand | SE at 200k | True Delta | m | P(promote) | P(harm stop) | P(inconclusive) | E[hands] | P(futility flag) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 3.8 (VR3, no CRN gain) | 0.85 | -1.0 | 1.0 | 0.025 | 0.024 | 0.951 | 198k | 0.205 |
| 3.8 | 0.85 | 0.0 | 1.0 | 0.208 | 0.001 | 0.791 | 192k | 0.024 |
| 3.8 | 0.85 | +1.0 | 1.0 | 0.638 | 0.000 | 0.362 | 168k | 0.001 |
| 2.8 | 0.63 | 0.0 | 1.0 | 0.342 | 0.000 | 0.658 | 186k | 0.024 |
| 2.8 | 0.63 | +1.0 | 1.0 | 0.883 | 0.000 | 0.117 | 143k | 0.000 |
| 2.0 | 0.45 | 0.0 | 1.0 | 0.593 | 0.000 | 0.407 | 171k | 0.024 |
| 1.5 | 0.34 | -0.5 | 1.0 | 0.306 | 0.000 | 0.693 | 187k | 0.303 |
| 1.5 | 0.34 | 0.0 | 1.0 | 0.835 | 0.000 | 0.165 | 149k | 0.024 |
| 1.5 | 0.34 | +1.0 | 1.0 | 1.000 | 0.000 | 0.000 | 84k | 0.000 |
| 0.8 | 0.18 | 0.0 | 1.0 | 1.000 | 0.000 | 0.000 | 89k | 0.010 |
| 0.8 | 0.18 | -1.0 | 1.0 | 0.025 | 0.024 | 0.951 | 198k | 0.993 |
| 3.8 | 0.85 | +1.0 | 0 | 0.208 | 0.001 | 0.791 | 192k | 0.001 |
| 2.8 | 0.63 | +1.0 | 0 | 0.342 | 0.000 | 0.658 | 186k | 0.000 |
| 2.0 | 0.45 | +1.0 | 0 | 0.593 | 0.000 | 0.407 | 171k | 0.000 |
| 1.5 | 0.34 | +1.0 | 0 | 0.835 | 0.000 | 0.165 | 149k | 0.000 |
| 1.5 | 0.34 | 0.0 | 0 | 0.025 | 0.024 | 0.951 | 198k | 0.024 |
| 0.8 | 0.18 | +1.0 | 0 | 1.000 | 0.000 | 0.000 | 89k | 0.000 |

The `m = 0` rows are the milestone superiority test (section 6.5). The rows at `Delta = -m` (first and eleventh rows, and the `(1.5, 0.0, 0)` row) show the error rates at the null boundary: `P(promote) = 0.025` and `P(harm stop) = 0.024`, the two mirror-image tails.

### 6.3 Feasibility rule (margin selection)

At `m = 1.0`, an agent exactly as good as the incumbent promotes only 21% (sigma 3.8) or 34% (2.8) of the time within 200k hands. Efficacy power for an equal candidate, `P_equal(m) = P(promote | Delta = 0)`, from the section 6.2 simulation:

| sigma_delta_hand | `P_equal(1.0)` | `P_equal(1.5)` | `P_equal(2.0)` | Outcome |
|---:|---:|---:|---:|---|
| 3.8 | 0.208 | 0.405 | 0.638 | underpowered |
| 2.8 | 0.342 | 0.654 | 0.883 | proposes `m = 2.0` |
| 2.0 | 0.593 | 0.911 | 0.993 | proposes `m = 1.5` |
| 1.5 | 0.835 | 0.993 | 1.000 | `m = 1.0` |

Thresholds (`P_equal = 0.8`, bisection on the same simulation): `m = 1.0` is feasible for `sigma_delta_hand` up to about 1.57, `m = 1.5` up to 2.36, `m = 2.0` up to 3.14. Procedure, fixed before looking at results:

1. The first block of each new gate is a pilot on its own deal seeds (`g3pilot`, section 6.4), discarded from the efficacy test. Compute `sd(Z_j)` over the pilot pairs and `sigma_delta_hand = sqrt(2) * sd(Z_j)` (not `sd(Z_j)` itself: a pair is two hands). The pilot is always played, also when the gate will be informational, because it measures `d` and `sigma_delta_hand` for the ledger.
2. `plan_margin(pilot_d, K, B_hands, seed=7)` (pure; it reads no ledger) computes `P_equal(m)` for the actual `K` and `B_hands` by two simulations and uses the smaller:
   - Gaussian: `gs_operating_chars(sigma_delta_hand, 0, m, K, B_hands, reps=40,000, seed=7, observed_se=True)`. Per block the block mean is `N(Delta, 100^2 sd(Z)^2 / B_pairs)` and the within-block sum of squares is `sd(Z)^2 chi2(B_pairs - 1)`; the observed pooled SD of all pairs so far is rebuilt exactly from them and `SE_k = max(100 * sd_obs / sqrt(n_pairs_k), SE_floor_k)`.
   - Bootstrap: centre the pilot's `Z_j` to mean 0; for each of `reps_boot = 20,000` sequences resample `B_pairs` pairs with replacement for each of the `K` blocks (`default_rng(7)`), compute the observed `SE_k` with the floor, run `gs_run` and record the promote fraction at `Delta = 0`. If the pilot has fewer pairs than `B_pairs` (an informational pilot) the result is flagged `pilot_small`.
   - Report the skewness and kurtosis of `Z_j`. If `|P_equal - 0.8| < 0.02`, re-run both with 10 times the repetitions.
   - It returns `{sigma_delta_hand, p_equal: {m: {gauss, boot, used}}, skew, kurt, pilot_pairs, pilot_small, proposed_m}`. `proposed_m` is applied by the arena only after the ledger sign-off check of step 3; the function itself never reads sign-offs.
3. If `P_equal(1.0) >= 0.8`, run with `m = 1.0`. Otherwise the smallest `m` in {1.5, 2.0} with `P_equal(m) >= 0.8` is proposed, not applied: it may be used only if the owner's sign-off is already recorded in the ledger (`ledger.signoff`, section 10); without sign-off the gate runs at `m = 1.0` and is treated as underpowered (step 4). A larger margin allows an inferior candidate to pass, so every use is also charged to the cumulative budget of section 6.8.
4. If `P_equal < 0.8` at every allowed margin, G3 is `informational` (reason `underpowered`). It plays only the pilot block plus one harm-check block of `B_info` hands (6.7), never the full 200,000 hands. The promotion decision rests on G1, G2, G4, G5 and on the harm rule (a fixed-sample test on the harm-check block alone, 6.1); the duplicate result is reported with its interval, and the ledger is charged `m_info` (6.8).
5. The chosen `m`, `sigma_delta_hand`, `P_equal` (both branches), the status and the sign-off reference are written to the ledger as events before any non-pilot hand starts; the arena refuses to start otherwise (T14). They are ledger events and not part of the hashed analysis plan, because they depend on the pilot (section 10, storage formats).

### 6.4 Blocks, seeds, completion order, resume

1. `gate_seed = sha256(f"{ledger_id}|{candidate_hash}|g3").hexdigest()`. The deal of test pair `i` is `(deal_seed, deal_index = i)` with `deal_seed = H64(f"g3|{gate_seed}") & MASK63` (section 4.1; earlier drafts called it `session_seed`), so the deck is the `sha256-fy-v1` deck of `solverbot_mvp.md` 2.1 and the writer's `CHECK deal_seed >= 0` holds; pilot pairs use `H64(f"g3pilot|{gate_seed}") & MASK63`. Both golden values below are already under 2^63, so the mask leaves them unchanged. Golden vector (T35): `ledger_id = "L-0001"`, `candidate_hash = "c0ffee"` gives `gate_seed = 9c9aa13bb6645fa565da0dd65d8db791ae3bcce9c1023c11d5225b4eb50b1ffb`, test `session_seed = 5155371879814913883`, pilot `session_seed = 4468319240525624446`. No seed may occur in any training or mining seed list (checked by a ledger lookup before the gate starts). Deals are not reused across candidates. G5 anchor deals: one frozen deal set per anchor, `deal_seed = g5_seed(anchor_id, anchor_version_hash)` (masked to 63 bits, section 4.1), the same set for the candidate and the incumbent (CRN); cached incumbent results are keyed by `(incumbent_hash, anchor_id, anchor_version_hash, depth, menu)` and are invalid when any component changes. Tier B anchor arms need live solves, so their cost per hand is that of G3 (6.7).
2. Look `k` uses exactly the pairs `i` in `[0, k * B_pairs)`. A look is evaluated only when all of them are complete; incomplete trailing pairs are ignored. With parallel workers, fast hands (early folds, cache hits) finish first, so "the first N completed" is not a random sample; indexing by pair id removes that bias. Resume after a crash recomputes missing pairs from their seeds (T22 shuffles the completion order of a recorded run and asserts identical decisions).
3. At least 5,000 distinct deals per block, that is `B_hands >= 10,000` (TBD-spike), so board-texture heterogeneity averages out; the unit is the deal. The budget rule of 6.7 enforces it: a smaller `B_hands` makes the leg informational.
4. The held-out seeds used for G3 never appear in training or mining.

### 6.5 Milestone superiority

For milestone versions replace `H0` by `Delta <= 0` (`m = 0` in the Z statistic) with the same spending function, looks, guards and pilot. The power target is `Delta* = 1.0 bb/100` (TBD-spike): promotion probability at `(Delta = Delta*, m = 0)` must be at least 0.8, i.e. `P(promote | Delta*, m = 0) >= 0.8`, which holds exactly, because promotion depends on `Delta` and `m` only through `Delta + m` (section 6.2), for `sigma_delta_hand` up to about 1.57 (table: 0.835 at 1.5, 0.593 at 2.0). Otherwise the milestone test is reported "underpowered" and no milestone can be claimed (the consequence for the budgets is in 6.8). Promotion requires `Z_k > b_k`.

### 6.6 Stop rule for the loop

A cycle is any trained candidate, promoted or not. Improvement of a cycle := `EVL_incumbent - EVL_candidate` (positive means the candidate is better; this is the negative of the G1 difference). Stop the DAgger loop when both hold for three consecutive cycles: (a) the paired improvement on the frozen `blueprint` set has a bootstrap interval that includes zero, and (b) the same paired improvement on the set with the largest incumbent `EVL_bb100` in that cycle (the `on_policy` set is regenerated every cycle, so its identity can change) includes zero.

### 6.7 Compute budget

G3 is the dominant cost; it must fit the machine.

| Symbol | Meaning |
|---|---|
| `H` | Hands per hour per worker at the `gate` solver preset (TBD-spike), from the throughput formula of `solverbot_mvp.md` 11.1: `H = 3600 / E`, `E = p_flop x n_handles x t_flop + E[turn/river solves]` seconds per hand, with `p_flop` the share of hands reaching the flop (0.5, TBD-spike), `t_flop` the committed configuration's mean time to target, and `n_handles` the number of distinct flop handles a hand needs (1 while both agents send the same `SpotKey`, i.e. the same preflop line, else 2; sharing the key halves `n_handles`). Under `flop_policy = cache`, `t_flop` is replaced by `(1 - hit rate) x t_miss`. LLM latency of Tier B decisions (3 to 5 s each, TBD-spike) adds to `E`. Reference points are in the table below the symbols; there is no measurement of `m1` at 200bb |
| `W` | Number of arena workers (`solverbot_mvp.md` 11.1: `W = 1` at 200bb with `m1`, because one live flop handle fills the RAM; `m1r` handles of 0.7 to 2.5 GiB and 100bb allow more) |
| `H_llm` | Total LLM throughput in hands per hour shared by all workers: `3600 x q_s / (D_hero x (1 + n_requery x r))`, with `q_s` batched calls per second (30, TBD-spike), `D_hero` hero decisions per hand with more than one legal action (3.5, TBD-spike) and `r = 1` in `requery` mode, `0` in `single_m` mode (section 4.3). Optional input of `budget_plan`; `None` means not binding |
| `T_gate` | Wall-clock hours allowed per gate, a ledger parameter (default 48) |
| `N_budget` | `floor(min(H x W, H_llm) x T_gate)` (`H_llm` omitted when `None`) |
| `n_anchor`, `n_A`, `a` | Number of G5 anchors (default 3), pairs per anchor (default 10,000, TBD-spike), and `a = 1` if the incumbent's anchor results are cached (key in 6.4), else 2 |
| `G5_hands` | `n_anchor * 2 * n_A * a` hands: each anchor arm plays `n_A` pairs, two legs each, for the candidate and, if not cached, for the incumbent |
| `extra_hands` | Hands of the SolverBot line (default 10,000 = 5,000 pairs when `I` is not the SolverBot, else 0), plus any G3-A arena, G3-T arm and `M*` head-to-head (each default 0, informational) |
| `N_gate` | `N_budget - G5_hands - extra_hands` |

Throughput reference points (`solverbot_mvp.md` 0.2, 11.1 and 11.7; `W = 1`, `p_flop = 0.5`, the `+ 1` s a placeholder for turn and river solves; all TBD-spike; LLM latency not included):

| Case | `E` per hand | `H` |
|---|---:|---:|
| `m1r`-like, `t_flop = 46.6 s` (monotone best case), `n_handles = 1` | 0.5 x 46.6 + 1 = 24.3 s | 148 |
| `m1r`-like, `t_flop = 233.7 s` (rainbow), `n_handles = 1` | 0.5 x 233.7 + 1 = 117.85 s | 30.5 |
| the same two with `n_handles = 2` | 47.6 s and 234.7 s | 75.6 and 15.3 |
| flop cache, hit rate 0.5 (illustrative), `t_miss = 46.6 s`, `n_handles = 1` | 0.5 x 0.5 x 46.6 + 1 = 12.65 s | 284.6 |
| flop cache, hit rate 0.5 (illustrative), `t_miss = 233.7 s`, `n_handles = 1` | 0.25 x 233.7 + 1 = 59.43 s | 60.6 |

Rule: `B_hands = min(20,000, 1,000 * floor(N_gate / (1,000 * (K + 1))))` (the pilot is one block). The full gate runs only if `B_hands >= 10,000` (section 6.4 item 3). Otherwise G3 is **informational** (6.3 step 4) and plays the pilot and one harm-check block of `B_info = min(10,000, 1,000 * floor(N_gate / 2,000))` hands each (`B_info = 0`: harm check not run, reported "not run"). If `N_budget < G5_hands + 2,000` the gate is **infeasible** at these settings: `budget_plan` returns the required `H * W` and the owner picks a fallback; until then no promotion can proceed, because the G5 anchors and a harm check do not fit in the budget. Fallbacks: fewer anchor pairs with `n_A >= 2,000`, a longer `T_gate`, a cheaper depth or menu through `choose_gate_config` (6.0: 100bb, or the `m1r` menu whose smaller handles allow `W > 1`), the flop cache, or `single_m` mode if its check resolves. The full-size gate (pilot plus 200,000 hands = 220,000 hands) needs `H * W >= 4,584` hands/hour at 48 h (220,000 / 48 = 4,583.3); with the default G5 (cached) the total is 280,000 hands and `H * W >= 5,834`. Against the reference points above that is 39 to 191 times the throughput of one worker (5,834 / 148 = 39.4; 5,834 / 30.5 = 191); whether a configuration reaches it is measured, not assumed.

Worked examples (`T_gate = 48`, `K = 10`, `n_anchor = 3`, `n_A = 10,000`, cached anchors, `extra_hands = 0`, `H_llm = None` unless stated; arithmetic: `G5_hands = 3 x 2 x 10,000 x 1 = 60,000`). The `(H, W)` pairs from the third row on are illustrative inputs, not measurements:

| `H`, `W` | `N_budget` | `N_gate` | `B_hands` | Outcome |
|---|---:|---:|---:|---|
| 30, 1 (the 233.7 s reference, 30.5 rounded down) | 1,440 | negative | 0 | infeasible (even G5 does not fit) |
| 148, 1 (the 46.6 s reference) | 7,104 | negative | 0 | infeasible; with `n_A = 2,000` (`G5_hands` = 12,000) `N_budget` is still below `G5_hands + 2,000` = 14,000, so still infeasible |
| 300, 1 | 14,400 | negative | 0 | infeasible; with `n_A = 2,000` (`G5_hands` = 12,000): `N_gate` = 2,400, `B_hands` = 0, informational, `B_info` = 1,000 |
| 450, 4 | 86,400 | 26,400 | 2,000 | informational (below 10,000); `B_info` = 10,000 |
| 600, 8 | 230,400 | 170,400 | 15,000 | full gate with 15k blocks; `P_equal` must be re-simulated for that `B` (power is lower than the 20k-block table) |
| 800, 8 | 307,200 | 247,200 | 20,000 | full gate with 20k blocks |
| 800, 8, `H_llm` = 3,429 (`requery` mode, 30 calls/s, 3.5 decisions, 9 calls each: 3,428.6 hands/hour) | 164,592 | 104,592 | 9,000 | informational (below 10,000); `B_info` = 10,000: LLM throughput, not the solver, binds |

Levers, in order: a cheaper `gate` preset (lowest accuracy whose EV-loss floor from section 7.4 is acceptable, TBD-spike); the shared `SpotKey` cache so both legs and both agents reuse solves (section 3.3); the flop cache; shadow solves (q-only requests, section 3.5) for Tier A; fewer re-query calls (`n_requery` = 4 keeps the estimator unbiased and raises its variance) or `single_m` where its check resolves. Every report carries a cost row: hands per arm (G3, SolverBot line, G3-A, G3-T, G5), solver-hours, LLM calls (including re-query side calls, G1, G2 and G4 scoring and the probes), shadow solves, cache hit rate. `B_hands`, `K`, `T_gate`, `H`, `W`, `H_llm`, `n_A`, `extra_hands` and the chosen configuration are written to the ledger before the pilot.

### 6.8 Cumulative budgets (anti-creep) and the halt rule

Repeated non-inferiority promotions can drift: each may lose up to its margin against its predecessor. The ledger tracks two budgets since the last milestone `M*`. Initially `M*_0` is the first Tier B version admitted against the SolverBot (6.0); both budgets start at 0 for it. Admission is itself a non-inferiority test against the SolverBot with margin `m_adm`; it is reported, is not charged to `m_cum`, and the report states the worst-case drift versus the SolverBot as `m_adm + margin_consumed`.

1. Margin budget. `margin_consumed` is charged per promotion: the margin `m` used if G3 ended `pass`, or `m_info` if it ended `informational`, where `m_info := max(0, 1.645 x SE_k - Dhat_k)`, the one-sided 95% upper bound on the head-to-head loss at the last evaluated look, computed from all data of the gate (pilot plus harm-check block) and `m_info := 2.0` bb/100 if no head-to-head data exist (TBD-spike, owner sign-off). The harm test itself is a separate fixed-sample test on the harm-check block alone (`z < -1.960`, 6.1). Promotion is blocked when `margin_consumed + charge > m_cum` (`m_cum = 3.0` bb/100, TBD-spike, owner sign-off) unless that promotion passes a superiority milestone (section 6.5). Consequence, stated plainly: with `B_info = 10,000` the pilot plus harm-check data are 20,000 hands, `SE = 100 sigma / sqrt(20,000) = 0.707 sigma` and `m_info` is about `1.163 sigma` for an equal candidate. For `sigma_delta_hand` above about 2.58 a single informational promotion already exceeds `m_cum` (worked example, T32: `sigma = 2.8` gives `SE = 280 / 141.42 = 1.980` and `m_info = 1.645 x 1.980 = 3.257 > 3.0`, blocked; with `Dhat = +0.5` it is 2.757 and passes), and for `sigma` above 1.29 a second one does not fit. Informational promotions are therefore a budget-limited exception, and the loop is expected to halt for owner review when the head-to-head `sigma_delta_hand` is large; capping `m_info` (for example at 2.0) or raising `m_cum` are owner decisions (section 13), not defaults.
2. EV-loss budget (G1 creep). `ev_consumed` is charged per promotion with `max(0, ub95)` where `ub95` is the one-sided 95% upper bound of the paired G1 difference on the worst of the three sets (at most `eps_ev` when G1 passes; an improving candidate charges about 0). Promotion is blocked when `ev_consumed + charge > ev_cum` (`ev_cum = 1.5` bb/100, TBD-spike, owner sign-off) unless a milestone passes.
3. A passing milestone resets both budgets to 0 and sets `M*`. Every promotion also reports the paired G1 difference versus `M*` (free: it reuses the frozen sets). A head-to-head interval versus `M*` is informational and is run only if the `extra_hands` item for it is non-zero (default 0, reported "not run").
4. Halt rule: when a budget blocks a promotion and no milestone is achievable (the milestone test is underpowered, `sigma_delta_hand > 1.57`, section 6.5), the DAgger loop halts and writes `owner_review_required` with the ledger balances (`balance` of section 10) to the report and the ledger. It resumes only after the owner records a reset or new budgets with sign-off (`ledger.reset`). The loop never keeps training candidates that cannot be promoted.

G5(b) is this section. T32 tests it.

## 7. Held-out EV-loss reporting

### 7.1 Definitions

For a hero decision at state `s` with oracle action values `q(a)` (bb, net baseline of section 2.1) and hero's stated mix `m` (or the executed marginal `pi`):

| Name | Definition |
|---|---|
| Realised loss | `q_best - q(a_taken)`, bb. Noisy (includes sampling of the action). |
| Expected loss (primary) | `L(s) = q_best - sum_a pi(a) q(a)`, bb/decision. Analytic over the mix, so no action-sampling variance. |
| Dead-zone loss | `max(0, L(s) - tau)`, `tau` = the oracle's achieved tolerance in bb for that solve (`solver_tolerance_bb`); reported alongside, not instead. |
| Sum-of-regrets per hand | `E_hand[ sum_t L(s_t) ]` over hero decisions. By the performance-difference identity this equals the on-policy EV loss versus an oracle-playing continuation when the opponent plays the oracle strategy, `q` are optimal continuation values and the states are drawn from the evaluated policy's own play; here it is an accounting estimate. Validated on a solvable toy (T9); on real HUNL it is calibrated on the candidate-generated `cand_on_policy` set (7.3), whose states come from the evaluated policy, not on the frozen incumbent set (open question 8). |

`ev_loss(spots, marginals, prompt_mode, stated=None)` takes `marginals` keyed by `spot_id`; each entry is the executed-action distribution produced by `spot_marginal` (section 4.3: `pi_smooth` with `n_think` calls in `single_m` mode, `pi_1hot` with `n_requery` calls in `requery` mode) in the prompt mode being scored (`"blind"` for Tier A rows and for the gated G1/G2/G4 line, `"table"` for rows with the `[SOLVER]` block), because the two modes are different policies and are reported on separate lines (section 6.0). `stated[spot_id]` is the stated-mix average `m_bar` that G2 uses. The `spot_marginal` draws for a held-out spot are keyed by its `spot_id` (section 4.1), so the procedure is reproducible.

### 7.2 bb/100 conversion

Streets. The gated `EVL_bb100` sums the postflop streets `g in {flop, turn, river}`. Preflop is reported on its own line (`EVL_pre_bb100`, set `preflop`, non-gating, section 7.3) and an "all streets" total is shown for context only.

For set `S` and street `g`: `L_g = mean L(s)` over the set's spots on street `g` (bb/decision), `d_g` = expected hero decisions on street `g` per hand under the set's play distribution. `d_g` is stored in the set manifest as `decisions_per_hand[street]` together with the generating run id and a bootstrap SE; it is estimated from the generating play logs (blueprint self-play lines, the incumbent's run, the candidate's run for `cand_on_policy`, scripted-bot lines), counting all dealt hands, including those that end earlier. For the `off_tree` set `d_g` is the expected number of hero decisions that face an off-menu size on street `g` per hand under the generating lines (not all hero decisions on that street, which would overstate bb/100); `off_tree` bb/100 is therefore a different quantity from the other sets and is footnoted as not comparable with them. Then:

`EVL_bb100(S) = 100 * sum_g d_g * L_g`, `EVL_bb100(S, g) = 100 * d_g * L_g`.

Uncertainty, two uses. (1) Gated comparisons (G1, G2, G4 are paired differences of the same spots under two agents): `d_g` are fixed constants from the set manifest and are the same for both arms, so the statistic is `100 * sum_g d_g * (mean_g L_C - mean_g L_I)`, resampled with the cluster bootstrap of section 3.7 (`cluster_bootstrap(values, clusters, stat, ...)` where `values` is a dict `{street: array of per-spot values}` (for a paired difference, the per-spot `L_C - L_I`), `clusters` the matching `cluster_id` arrays, and `stat` a callable on a dict of resampled per-street arrays, for example `lambda v: 100 * sum(d[g] * v[g].mean() for g in v)`). `Var(d_g)` does not enter. (2) Single-agent reporting rows: the delta method treating `d_g` and `L_g` as independent, `Var(100 d_g L_g) = 100^2 (d_g^2 Var(L_g) + L_g^2 Var(d_g) + Var(d_g) Var(L_g))`, summed over streets assuming independence across streets (the conservative alternative resamples clusters for `L_g` and the generating hands for `d_g`). Spots are drawn i.i.d. from the set's visit distribution, so the plain mean is unbiased for `L_g`; when stratified sampling is used the weights are the stratum visit rates, and flop classes are weighted by their multiplicity (7.3).

### 7.3 The held-out sets and the split rule

| Set | Generated by | Purpose | Minimum size (TBD-spike) |
|---|---|---|---|
| `blueprint` | `spot_schema_v1.md` `test_blueprint` (cross-spec resolution v1.3): exact solves on `test` flop classes drawn by that spec's test sampler (E8, Horvitz-Thompson weights; SolverBot self-play lines supply the preflop line families) | In-distribution accuracy | 2,000 spots per street |
| `on_policy` (gated; incumbent-visited) | `spot_schema_v1.md` `test_onpolicy` built from the incumbent (`set.model_version` = incumbent): the incumbent's own play versus SolverBot and scripted bots on the fixed on-policy class universe `F_op`, a subset of the `test` flop classes (`eval.sample_deal(held_out_only=True)` plants flops among those classes), generated at the start of the cycle and frozen before the candidate is trained; the candidate is scored on the same frozen spots through `L_i` = its expected loss under its own marginal at each state. These are the incumbent's states, not the candidate's: the shared decision's "on-policy" set for the incumbent and, for the candidate, an off-policy regression measure | What the incumbent actually reaches (regression of the candidate on those states) | 2,000 per street |
| `off_tree` | Human-style off-menu sizes and scripted-bot lines, evaluated with the live re-solve (real size inserted into the tree), on held-out flop classes | Translation and robustness | 1,000 per street |
| `cand_on_policy` (non-gating) | `spot_schema_v1.md` `test_onpolicy` built from the candidate (a second refresh of the same builder, on `test` classes): the candidate's own play versus SolverBot and scripted bots, scored by the candidate, with its own `d_g` from the candidate's logs. Reported next to the gated `on_policy` line. It is the on-policy EV loss of the candidate itself, charges the candidate for states only it reaches, and is the set used to calibrate the sum-of-regrets conversion (7.1) | The candidate's own state distribution | 1,000 per street |
| `preflop` (non-gating) | Preflop decisions drawn from the training distribution (blueprint and on-policy lines), not split by cluster | Reported only | 2,000 spots |

Every spot of every set must have `gate_ok = true` (section 2.4 rule 4). **Estimators per set (cross-spec resolution v1.3).** `blueprint`: bb/100 by `spot_schema_v1.md` 11.3a (`bb100 = 100 / W_split_eff * sum w_i L_i`, `w_i = reach_deal_i / inclusion_prob_i`); gated `on_policy` and `cand_on_policy`: `spot_schema_v1.md` 11.3a `test_onpolicy` (`bb100 = 100 * sum L_i / n_hands`, no reweighting); `off_tree` and `preflop`: the `d_g` formula of 7.2 (`d_g = f_kind`, the off-tree frequency model, supplied by this spec from logged human or scripted play; closing `spot_schema_v1.md` D-3 and X9). The `d_g` formula of 7.2 therefore applies only to those two sets.

Split rule (postflop only; `spot_schema_v1.md` 11.2 is authoritative, cross-spec resolution v1.3). `split_of(flop_class) -> train | val | test` reads `splits/split_v1.json` (stratified 12% test / 8% val / 80% train per texture stratum: 205 test, 132 val and 1,418 train classes; the file's SHA-256 is recorded in the ledger). `cluster_id` is `ids.flop_class`, the canonical flop string (for example `Kc9d4h`), and a turn or river spot has its flop's class. The gated sets (`blueprint`, `on_policy`, `off_tree`) and `cand_on_policy` use `test` classes only (a spot goes to a set by its generator, not by its class). The frozen G4 regression suite (HH `set_name = 'regression5k'`, never trained on) is drawn from `val` classes (`val` rows are eval-only in `spot_schema_v1.md`); the trained `replay` split of that spec (formerly `regression`) is a different object. `train` classes form the training and mining pool. The cluster bootstrap resamples `cluster_id`; each gated set reports `n_clusters` and must have at least 100 (the 205 test classes bound it). Held-out classes and hashes are in `splits/blocklist_v1.jsonl`, mirrored in `heldout_spots`, and every later mining or data-generation job consults it (T25). The set sizes and the manifest `d_g` are registered in `eval/params.yaml` (section 10) with provenance `design`; the earlier `h(cluster_id) % 100` rule with its 15% held-out bucket and 15..24 regression bucket is withdrawn.

Preflop is not split by cluster or by line family. A preflop decision has 169 hand classes and a handful of lines, so holding out a line family would remove entire preflop nodes (for example the 3-bet or 4-bet node) from training and mining. The `preflop` set is drawn from the training distribution and reported without a gate. If a preflop holdout is wanted later, it splits by `(line_family, hand class)`, never by line family alone (section 13).

Sampler. `eval.sample_deal(held_out_only=True, rng)` draws a flop class among the held-out classes with probability proportional to its multiplicity, the number of concrete flops in the class (24, 12 or 4; 286, 1,170 and 299 classes respectively, summing to 22,100 flops over 1,755 classes; T25 asserts the sums), then a concrete flop uniformly within the class, then hole cards and turn/river uniformly from the remaining deck. The same multiplicity weights apply when `L_g` is averaged over classes.

(`solverbot_mvp.md` 11.6's `canon_board_cluster` equals `ids.flop_class` and its blocklist is a loader of the same file; its `PRE|<line_family>` pseudo-cluster is dropped except for count reports, section 13 item 13b.)

### 7.4 Oracle-vs-oracle noise floor and `SE_meas`

Method: take 500 postflop spots, allocated as at least 150 per gated set (450; at least 50 per street within each set) and the remaining 50 from the regression bucket (design choice, TBD-spike; streets are pooled within a set for `SE_meas`, which is reported per set, never over a pool of the sets). Solve each a second time as re-solve B: half the target exploitability and a different iteration cap. Postflop-solver is deterministic at identical settings and iteration count (section 3.3), so a re-solve identical to the production solve would make `SE_meas` silently 0 and `eps_ev` collapse to its 0.5 floor; it is rejected by the assertion `sum |L_A - L_B| > 0` over the spots. Different thread counts are not used as the source of difference. Floor: score re-solve B's mixed strategy against the production oracle's `q` (A), using exactly the section 7.1 formulas, as if it were an agent. The result is `floor_g` per street (bb/decision) and `floor_bb100`. Reported next to every model number; a model number within one SE of the floor is "at the oracle noise floor". The floor is not subtracted in gates (paired differences cancel it) and in no headline figure.

`SE_meas` per set: score one fixed policy (the incumbent's blind marginals) against A's `q` and against B's `q`, giving `EVL_A` and `EVL_B` per spot and per set. B is solved at a stricter target than A, so the two are not exchangeable measurements and dividing by `sqrt(2)` would understate the noise of the production solve A by up to 29%. `SE_meas := cluster-bootstrap SD of (EVL_A - EVL_B)`, undivided (conservative: it contains B's smaller noise too); the ledger records `se_meas_rule = "undivided_sd"`. The systematic shift `mean(EVL_A - EVL_B)` is reported separately, next to the floor. `SE_meas` is the measurement-noise SE of `EVL_bb100` that enters `eps_ev` of G1.

### 7.5 Reporting table (per street and set)

Columns: street, set, n spots, n clusters, mean bb/decision with 95% CI, bb/100 with 95% CI, floor, dead-zone loss, `invalid_rate`, mixed-node KL at the play temperature with `KL_rep` and the reliability diagram, Tier (A, B, C) and prompt mode. Tier A (blind rows) and table-mode rows are separate lines. Sanity scale (context, not gates): the gated `EVL_bb100` sums the postflop streets, so it is compared with postflop decisions per hand, `D_post = d_flop + d_turn + d_river` (1.5 to 3, TBD-spike): 0.05 bb/decision is 0.05 x 1.5 x 100 = 7.5 to 0.05 x 3 x 100 = 15 bb/100 postflop. On the all-streets total line only, the plan's 3 to 5 decisions per hand (TBD-spike) give 15 to 25 bb/100 (0.05 x 3 x 100 = 15; 0.05 x 5 x 100 = 25; the plan's "roughly 10-25" is loose at the low end), the band of the best zero-shot LLMs; the GTO Wizard stretch needs about 0.015 to 0.02 bb/decision (4.5 to 10 bb/100 over 3 to 5 decisions).

## 8. Exploitability probe

Goal: a lower bound on how much a best-responding opponent can win against the locked policy, on sampled subgames. References: Local Best Response (Lisy and Bowling, arXiv 1612.07547) and the exact maximally-exploitative-strategy (MES) computation in postflop-solver.

### 8.1 Locked policy

The probe policy for a Tier is the policy used in play: LLM at the play temperature (think temperature at most 0.3, a plan value), the production prompt template. A single sampled think per `(node, combo)` would measure one random realisation of the policy; a best response to it exploits query noise a real opponent cannot exploit (the agent resamples every hand), biasing `E_R` upward and making it non-reproducible. The locked per-combo policy is therefore the executed-action marginal of `spot_marginal` (section 4.3): in `single_m` mode the smooth estimator `pi_smooth` over `n_think = 4` calls with stratified-jitter draws (a smooth, unbiased estimate of the marginal: averaging 4 one-hot indicators instead would give locks in `{0, 0.25, 0.5, 0.75, 1}` that a best response can exploit as a quantisation artefact); in `requery` mode the one-hot estimator `pi_1hot` over the full `n_requery = 8` calls, with the quantisation reported. Calls per `(node, combo)` are `n_marg` (4 or 8, not their product). Tier A and Tier B are probed separately; Tier B's check uses the same subgame solve for all combos in the subgame, so its extra cost is small. Weights, prompt, menu, temperature, mode and `n_marg` are written to the report. `E_R` is reported with a bootstrap over the query noise: repeat the probe on 5 subgames with the two decode-seed streams (`reqdec` and `reqdec2`) and require `|E_R difference|` within a tolerance (TBD-spike).

Prompt construction (the circularity). The LLM is queried per `(node, combo)`, and the `[RANGES]` block at a deeper node depends on the policy at upstream nodes. Prompts are therefore built with the production range tracker updated by the locked policy's own mixes, processing hero nodes breadth-first from the subgame root so that every upstream mix exists before a downstream prompt is built. The opponent's range at a node is the solver's equilibrium range at the real line (the same tracker as in play).

### 8.2 Probe P-R: exact best response on river subgames

Facts from the source (commit 9d1509f):

| API | Behaviour used |
|---|---|
| `PostFlopGame::lock_current_strategy(&[f32])` (`interpreter.rs`) | Strategy vector of length `#(actions) * #(private hands)` for the current node, index `i * #(private hands) + j`; a hand with no positive entry stays unlocked (the solver would adjust it; before any solving it is uniform); positive entries are normalised per hand; must be called after memory allocation and before solving; panics once the game is Solved and on terminal or chance nodes. |
| `compute_mes_ev(&game) -> [f32; 2]` (`utility.rs`) | Requires `is_ready()` (state `MemoryAllocated` and River storage, `base.rs`) or Solved. Its recursion `compute_best_cfv_recursive` applies `game.locking_strategy(node)` at the non-best-responding player's nodes (`apply_locking_strategy`) and `max_fma_slices_uninit` at locked own nodes. Therefore after allocating memory and locking every hero node, it already reflects the locks with **no solver iterations**. Values have (starting pot)/2 subtracted. |
| `compute_current_ev(&game) -> [f32; 2]` | Expected value of the current strategy of each player, same bias convention. |
| `compute_exploitability(&game)` | `(mes[0] + mes[1]) / 2` when unraked. |
| `expected_values_detail(player)` (`interpreter.rs`) | Requires Solved and `cache_normalized_weights()`; used only for oracle `q` (section 2.1). |

River probe interface. `oracle_api.md` 4.8 and 5.3 define the real call: `OracleClient.probe(spot, tree, seat, policy_fn, method="mes", tier="ref") -> ProbeResult`, a solve with `locks_path`, `control.max_iterations = 0` and `output.values`; there is no `river_probe` wire op. The JSON below is the logical contract of that call in this spec's node-and-token vocabulary, and the table maps it onto the client:

```json
{"cmd": "river_probe",
 "spot": {"board": "Ks9h4cTs2d", "starting_pot": 2900, "effective_stack": 18550,
          "range_oop": [/* 1326 f32 */], "range_ip": [/* 1326 f32 */], "menu_id": "m1"},
 "hero_seat": "ip",
 "locks": [{"history": ["check"], "hands": {"AhQd": {"check": 0.55, "bet:1450": 0.45}}, "default": null}],
 "compute": ["mes_ev", "current_ev"]}
```

| Logical field | `OracleClient.probe` argument or `ProbeResult` field |
|---|---|
| `spot` (board, pot, stack, ranges, `menu_id`) | `spot: SpotSpec`, `tree: TreeSpec` |
| `hero_seat` | `seat` (the policy under test) |
| `locks[*]` with `hands` and `default` | No inline locks. The client calls `policy_fn(node, hands_idx)` once per node of seat `S`, over all hands with positive weight at that node, and writes one lock record per node to `locks_path`. `default: null` means no default: every hand with positive reach must be listed, otherwise the call fails (`E_LOCK`, `zero_row` or `unknown_hand`) |
| `compute: ["mes_ev", "current_ev"]` | `method="mes"`; the result carries both |
| response `mes_ev`, `current_ev` (chips) | `ProbeResult.mes_ev_chips`, `ProbeResult.current_ev_chips`; the reference solve gives `eq_ev_chips`; `gain_bb` is step 4's `E_R(seat)` |
| `n_locked_hands`, `n_unlocked_positive_weight_hands` | Counted client-side by the `policy_fn` wrapper (our `ProbeResult`, section 10, adds them); a non-zero second count is an `E_LOCK` |

Example arithmetic: by the river both players have put in 250 + 375 + 825 = 1,450 chips, so the pot is 2,900 and the effective stack is 20,000 - 1,450 = 18,550 (chip total 18,550 x 2 + 2,900 = 40,000). The river menu from a 2,900 pot is the 50% bet (1,450) and the 100% bet (2,900) plus the 2.5x raise and the all-in; the lock tokens must be legal tokens of that tree (`bet:1450`, not the turn size 825). Locks reuse the `oracle_api.md` `locks` grammar (token histories, hand strings such as `AsKs`); the worker maps hand strings to `private_cards` order. Precondition, asserted: every combo with positive weight at a hero node must receive a positive lock vector (an all-zero entry leaves the combo uniform before solving). "Weight" is the post-lock reach, the initial range weight times the product of the locked action probabilities along the path to that node, which the harness computes and asserts; a combo whose own earlier locks give it zero reach at the node needs no entry.

Procedure per sampled river subgame (ranges for both players from the range tracker after the real line, real pot and stacks, the v1 river menu {50%, 100%} plus raise 2.5x plus all-in):

1. Sampling source: river subgames are drawn from SolverBot self-play lines and candidate-versus-SolverBot lines, 50/50 (design choice, TBD-spike), with the sampling weights of 8.5. Build the tree in the oracle subprocess with the production postflop-solver commit.
2. Enumerate hero-controlled nodes reachable in the tree (up to a few dozen). For each, query the locked policy for every private hand in hero's range at that node (up to 1,081 combos after board blockers; no query for zero-reach combos), building prompts as in 8.1, and build the lock vector. Cache queries by `(node, combo)`.
3. Worker: `allocate_memory` -> `apply_history` / `lock_current_strategy` for every hero node -> `compute_mes_ev`. Do not call `solve()`; `mes_ev[opponent]` is the exact best-response value against the locked policy. T10 is a regression test of this reading of the source (and a check on an always-call toy).
4. Reference value: separately solve the same subgame to the production target exploitability and read `eq_ev[opponent]` from `compute_current_ev` on that solution (same bias convention). Gain of the hero policy, for hero in a given seat: `E_R(seat) = (mes_ev[opponent] - eq_ev[opponent]) / 100` bb. Repeat with seats swapped (hero as the other player) and average: `E_R := (E_R(oop) + E_R(ip)) / 2`.
5. Floors. The oracle's own residual exploitability from the reference solve (`compute_exploitability`, in bb: `solver_tolerance_bb`) is the floor. Bounds, with proof: locking the equilibrium `sigma*` that the reference solve produced, `eq_ev[0] + eq_ev[1] = 0` (unraked, zero-sum, net values); the best response of player `i` to `sigma*_{-i}` is worth at least `sigma*_i`'s own value, so each gain `g_i = mes_ev[i] - eq_ev[i] >= 0`; and `mes_ev[0] + mes_ev[1] = g_0 + g_1 + (eq_ev[0] + eq_ev[1]) = g_0 + g_1 = 2 x exploitability`. Hence the seat-averaged `E_R` equals the residual exactly (at or below it is "at the floor") and each single-seat `E_R` is at most `2 x` the residual (T10 asserts both).

Cost: queries per subgame `Q_sub` = about 12 to 30 thousand `(node, combo)` pairs (TBD-spike), each needing `n_marg` LLM calls: with `n_marg = n_think = 4` that is 48k to 120k calls, with `n_marg = n_requery = 8` it is 96k to 240k. At an assumed batched throughput of `q_s = 30` calls/s (TBD-spike; a natively run llama.cpp stack without batching may be far slower) that is 27 to 67 minutes per subgame (53 to 133 in `requery` mode). Subgames per night are a function of measured throughput: `n_sub = floor(T_probe * 3600 * q_s / (n_marg * Q_sub))`; at `T_probe = 8 h`, `q_s = 30`, `Q_sub` = 12k to 30k this is 7 to 18 subgames in `single_m` mode (864,000 / 48,000 = 18; 864,000 / 120,000 = 7.2) and 3 to 9 in `requery` mode, split between Tier A and Tier B. The CI regression probe uses 3 subgames. The report states the wall-clock total.

### 8.3 Probe P-T: street-isolated turn exposure

Lock hero's strategy at turn nodes only (queries per combo as above), after `allocate_memory` and before solving; the river is left unlocked and solved normally for both players. `E_T` is computed as in P-R from `compute_mes_ev` on the solved game. It isolates turn-street leaks while keeping the river at oracle quality and is labelled "turn exposure with oracle river". It is not an exploitability of the full policy and is never added to `E_R`. Cost: P-T needs a full turn-rooted solve with a chance node per subgame, which is much slower than the river subgame; the report carries a P-T cost line per version (`n_sub_T`, solver-hours = `n_sub_T x t_turn_solve`, LLM calls; `t_turn_solve` TBD-spike from the oracle spike), and `n_sub_T` is set by that budget.

### 8.4 Probe P-L: LBR-style playout (greedy lower bound)

Per Lisy and Bowling (Figure 1): the LBR agent tracks hero's range by Bayes' rule from the queried per-combo mixes, evaluates fold, call and a set of bet fractions by assuming check/call to showdown unless the opponent folds, and plays the action with the highest estimated utility (fold if all are not positive). Our adaptation:

| Item | Setting |
|---|---|
| Start | Turn root of sampled subgames (LBR is weakest when asked to act early: the paper shows forcing check/call on early streets recovers most of the exploitability) |
| Bet fractions | The v1 menu fractions plus off-menu {25%, 125%, 200%} of pot (design choice, owner sign-off) and all-in, to probe translation |
| Opponent queries | Cached per `(node, combo)`; cost is nodes x combos rather than the paper's (n x 1326 + 1) per decision |
| Off-menu budget | At most 6 off-menu nodes per subgame (design choice, TBD-spike) and at most `R_max` real-size re-solves per version (`R_max` = 200, TBD-spike); each off-menu node costs an LLM query and, for Tier B, a re-solve at the real size. The report states LLM calls and solve-hours |
| Variance reduction | Duplicate seats and imaginary observations over hero's hole cards, as in the paper (about 20% CI reduction reported there) |
| Hands | The count is an output of the budget, not an input: at least 5,000 LBR hands per version (TBD-spike), otherwise the result is labelled "underpowered"; LBR is a lower bound, so results are reported as "at least X bb/100 over n hands" |
| Query cost line | Printed per version: `LBR_calls` = (number of nodes) x (number of combos) x `n_marg` and `lbr_hours = LBR_calls / q_s / 3600`; the result is marked "underpowered" by formula when the budgeted `T_probe` is below `lbr_hours` for the 5,000-hand minimum |

### 8.5 Aggregation and reporting

1. Subgames are sampled stratified by pot type (SRP, 3-bet pot), board texture class and hero seat, from the sources of 8.2 step 1. Stratum weights `p_s` are the share of river arrivals falling in the stratum (measured on the generating lines).
2. Hand-weighted exploitability (Horvitz-Thompson form): `Expl_river_bb100 = 100 * R * sum_s p_s * mean_{g in s}(E_g)`, where `E_g` is the seat-averaged `E_R` of sampled subgame `g` and `R` is the measured number of river-subgame arrivals per dealt hand (units: subgames per hand). Summing only the sampled subgames would scale with the sample size and is not used. The CI is a bootstrap over subgames (cluster = flop `cluster_id`).
3. P-R, P-T and P-L are reported on separate lines and never combined: P-R is per river arrival, P-T is a turn exposure with an oracle river, P-L is a per-hand playout lower bound. "Worst case found" is shown per kind (the largest lower bound within each kind) with the exploit lines (the opponent's BR actions with the largest EV gain) for inspection.
4. Scripted exploiters (calling station, maniac, nit, over-folder; plus a river over-bluffer/under-bluffer pair) play duplicate against the agent; report bb/100 against each with E3 estimators.
5. Gate status: no hard gate until measured. After the first three versions, set `Expl_max` = 1.5 x the SolverBot-with-noise-ladder baseline (TBD-spike). Until then the leg is a regression check: `Expl_river_bb100` must not exceed the incumbent's by more than the bootstrap half-width.
6. OpenSpiel Kuhn/Leduc exploitability remains a pipeline sanity check of this section's code path, not a result.

## 9. Human-session scoring

### 9.1 Skill-class pre-test

1. Each tester plays a 500-hand pre-test versus the frozen SolverBot (Tier C), 200bb, no reasoning shown live.
2. Classifier metric `M2` = human oracle EV loss in bb/100: for every human decision, the SolverBot's own solve provides the human's hand-specific `q(a)`; `L = q_best - q(a_human)`, summed per hand, section 7 conventions. An off-menu human size is scored with the real size inserted into the tree (live re-solve), never by nearest-node mapping. This uses decisions (about 1,750 per 500 hands at 3.5 decisions per hand, TBD-spike; the plan says 3 to 5) and is far less noisy than the 500-hand win rate (SE about 17 bb/100 even at sigma 3.8 and 51 bb/100 at sigma 11.4, which cannot classify). Decision-level SD is (TBD-spike).
   Named dependency for the hand-specific `q`: a post-hand batch job `eval.human_q`, one per session, that calls `Oracle.solve(spot, range_mode="hero", hero=HeroSpec(<the human's combo>))` and then `session.node(history, hero_hand)` with the bot's range tracker (`oracle_api.md` 4.3 rule 2 and D10; the oracle raises `E_HERO_NOT_IN_RANGE` instead of returning a silent 0, and those decisions are counted as `out_of_range`), cached by `SpotKey`. Cost line, reported per session: distinct solves = decisions grouped by `SpotKey`, about 0.5 to 0.7 solves per hand (TBD-spike); 500 hands x 0.5 x 5 s = 0.35 solver-hours up to 500 x 0.7 x 10 s = 0.97 solver-hours at the guessed `fast` flop cost, but 3.2 to 4.5 solver-hours at the measured `m1r`-like best case of 46.6 s (500 x 0.5 x 46.6 s = 11,650 s; 500 x 0.7 x 46.6 s = 16,310 s) and 16.2 to 22.7 solver-hours at the rainbow 233.7 s (58,425 s to 81,795 s), treating every solve as a flop solve (`solverbot_mvp.md` 0.2 and 11.7; `m1` at 200bb is unmeasured and live flop solving is off at 200bb, `oracle_api.md` D14, so flop `q` comes from the cache where it hits), so the 200bb pre-test needs the cache, the faster preset or the 100bb config (TBD-spike). The same job serves the 3,000-hand evaluation sessions of 9.2 for the E3 bot-side `q` where the bot had no live solve.
3. Ladder calibration (Stage 0b): `NoisySolverBot(eps)` plays the solver action with probability 1 - eps and a uniformly random legal action otherwise, with eps in {0.02, 0.05, 0.10, 0.20, 0.40} (design choice, TBD-spike); their `M2` values define the mapping. Class boundaries are read off the ladder, fixed in Stage 0b and written to the ledger: recreational = `M2 >= M2(eps = 0.20)`, strong = `M2 < M2(eps = 0.05)`, intermediate in between. Placeholders until the ladder exists (TBD-spike): recreational `M2 >= 40`, intermediate `15 <= M2 < 40`, strong `M2 < 15` bb/100.
4. Class assignment uses the 95% CI of `M2`: assign a class only if the whole CI lies inside it; otherwise the tester is "unclassified" and reported separately, never pooled into a class (`classify_tester`, tests T33).
5. A tester's class is fixed from the pre-test, before the evaluation sessions.

### 9.2 Per-session adjusted results

Per tester `p`: `ybar_p` = the bot's win rate in bb/100, position-stratified, with E1, E3 (bot side only: hole-card and action terms, since the human's strategy is unknown) and, when available, E6 (section 3.8). The standard error is `se_p = max(empirical SE of the adjusted per-hand values, 100 * sigma_h / sqrt(n_p))`, i.e. never smaller than the working-sigma SE.

Working `sigma_h` for the adjusted human estimator (TBD-spike, measure per tester class in Stage 0b): 7.6 (RAW/1.5, pessimistic because the human's actions are uncorrected) and 3.8 (VR3). The 3.8 column is an optimistic bound that holds only if the E6 bot-vs-itself replay achieves it (measure in Stage 0b): human sessions have no usable duplicate (the human remembers) and apply hero-side corrections only, so 3.8 has no other basis there. Planning uses the 11.4 (raw) and 7.6 columns, with the measured `sigma_h` replacing them once Stage 0b has it; the 3.8 column is shown as an upper bound on informativeness. The raw estimate is always shown alongside.

Protocol minimums (TBD-spike): `n_p >= 3,000` hands per tester (30 to 50 hours per tester at 60 to 100 hands per hour, TBD-spike, so 90 to 150 hours for three testers); sequential Bayesian stopping per class at `P(mu_c > 0) >= 0.95` under both priors, or `n_p >= 10,000`, whichever comes first. The stopping rule is pre-registered, together with its looks: synchronous per class, a look occurring when every tester in the class has crossed the next 1,000-hand multiple (TBD-spike), with testers served round-robin so none is more than one look ahead and a tester who reaches 10,000 hands waiting for the class. A posterior threshold checked repeatedly has no fixed frequentist error rate, so before the protocol is registered a small simulation reports the number of looks and the operating characteristics `P(declare win | mu_c = 0)`, `P(declare win | mu_c = 15)` and the expected hands (T40); `P(declare win | mu_c = 0)` must be at most 0.10 (TBD-spike) or the threshold is raised.

### 9.3 Posterior for P(win rate > 0)

Per class `c` (hierarchical normal-normal). All priors below are defaults (TBD-spike):

| Level | Model | Default prior |
|---|---|---|
| Observation | `ybar_p ~ N(theta_p, se_p^2)` | |
| Player | `theta_p ~ N(mu_c, tau_c^2)` | `tau_c ~ HalfNormal(30)` bb/100 |
| Class mean | `mu_c ~ N(0, 50^2)` bb/100 | Weakly informative, centred at zero so no prior win is assumed; sensitivity run with `N(0, 15^2)` |

Computation: grid over `tau_c` (200 points, 0 to 150), closed-form Gaussian for `mu_c` and each `theta_p` given `tau_c`, weights = marginal likelihood x prior; outputs `P(mu_c > 0)`, posterior mean and 95% credible interval of `mu_c`, and `P(theta_p > 0)` per player. Two reductions to a single-player closed form are exact and tested: (i) with `tau_c` fixed at 0 and one player, `theta = mu_c ~ N(0, 50^2)` and `v = (1/s0^2 + 1/se^2)^-1`, `m = v (mu0/s0^2 + ybar/se^2)`, `P(theta > 0) = Phi(m / sqrt(v))` with `mu0 = 0`, `s0 = 50`; (ii) with `tau_c ~ HalfNormal(30)` and one player, the prior variance of `theta` is `50^2 + tau^2` (a scale mixture), so the answer equals the closed form averaged over `tau` with `s0^2 = 50^2 + tau^2` by numerical integration, not the `s0 = 50` form.

Worked examples (single player, prior N(0, 50^2), `tau = 0`, computed from the closed form): `P(theta > 0)` for an observed bot win rate of +30 bb/100 and +15 bb/100.

| Hands n | se at sigma_h 11.4 / 7.6 / 3.8 | P(>0), ybar = +30, sigma_h = 11.4 / 7.6 / 3.8 | P(>0), ybar = +15, sigma_h = 11.4 / 7.6 / 3.8 |
|---:|---|---|---|
| 2,000 | 25.5 / 17.0 / 8.5 | 0.853 / 0.953 / 1.000 | 0.700 / 0.798 / 0.959 |
| 5,000 | 16.1 / 10.7 / 5.4 | 0.962 / 0.997 / 1.000 | 0.812 / 0.914 / 0.997 |
| 10,000 | 11.4 / 7.6 / 3.8 | 0.995 / 1.000 / 1.000 | 0.900 / 0.974 / 1.000 |
| 20,000 | 8.1 / 5.4 / 2.7 | 1.000 / 1.000 / 1.000 | 0.967 / 0.997 / 1.000 |

The `sigma_h = 3.8` columns are upper bounds on informativeness (they assume the E6 replay achieves VR3, section 9.2): a printed 1.000 posterior at 2,000 hands under that assumption must not be read as expected evidence. Planning uses the 11.4 and 7.6 columns.

### 9.4 Rules for human claims

1. Report per class: tester count, hands per tester, `P(mu_c > 0)`, the credible interval, and the raw interval. No pooled "humans" line.
2. A "wins against class c" statement requires `P(mu_c > 0) >= 0.95` under both priors and at least 3 testers in the class (design choice, owner sign-off); otherwise write "single-tester evidence".
3. The intermediate class is the decisive test; recreational wins are expected and are reported but not used to claim strength.
4. Human duplicate: same-session replay is contaminated (the human remembers their own half), so it is labelled indicative. Preferred alternatives: the bot-vs-bot replay estimator E6 (section 3.8), or a separate-session duplicate at least 7 days apart.
5. Reasoning disclosure during sessions follows the policy: only `public_summary` live; the think block only after showdown hands; duplicate mode holds everything until the pair completes. The scorer rejects sessions logged with a different disclosure mode from the one in the protocol.

## 10. `eval/variance.py` API (contract)

```python
@dataclass(frozen=True)
class Estimate:        # single definition, used everywhere
    estimate: float; se: float; ci95: tuple[float, float]
    ci_type: Literal["fixed_t", "repeated", "bootstrap", "credible"]   # section 3.7
    n_units: int; unit: Literal["hand", "pair", "spot", "player"]      # unit = "pair" whenever the run has pair_id (section 3.1)
    applied: tuple[str, ...]            # subset of E1, E3a (action), E3b (hole), E3c (board), E6
    mode: dict                          # tier, prompt_mode, u_check_mode ("exact"|"single_m"|"requery"),
                                        # q_mode ("full"|"no_action_cv"), q_source_counts {live, cache, shadow, none}, q_gate_ok_share

@dataclass(frozen=True)
class GSConfig:        # section 6.1; everything gs_run needs, nothing hidden
    K: int; B_pairs: int; m: float
    tier: Literal["A", "B", "C"]; prompt_mode: Literal["blind", "table"]
    alpha1: float = 0.025; N_div: int = 200; sigma_floor_hand: float = 0.5
    mode: Literal["h2h", "anchor"] = "h2h"
    informational_reason: str | None = None     # "underpowered" | "budget" | None; the pilot is not part of d_by_index
    test_mode: bool = False                     # bypasses the B_hands >= 10,000 rule (tests only, never in a ledger run, T21c)

@dataclass(frozen=True)
class GSDecision:      # section 6.1; per decision, not per look
    decision: Literal["pass", "inconclusive", "fail_harm", "informational", "identical"]
    look_k: int; hands: int; dhat: float; se: float; z: float; bound: float; m: float
    repeated_ci95: tuple[float, float]           # dhat +/- bound * se at look_k
    n_div: int; m_info: float | None; tier: str; prompt_mode: str; reason: str
    futility_flag: bool; futility_first_look: int | None   # non-binding flag (6.1, 6.2); never changes `decision`
    looks: tuple[dict, ...]                      # per evaluated look: k, hands, dhat, se, z, b_k, harm, futility

@dataclass(frozen=True)
class UCheckResult:    # section 4.3
    passed: bool; resolved: bool                 # passed: |ebar_hand| + 2 SE <= tau_bias; resolved: 2 SE <= tau_bias
    ebar_hand: float; se_hand: float; tau_bias: float; n_needed: float
    tv_median: float; tv_p95: float; noise_tv: float; tv_excess_median: float; tv_excess_p95: float
    fail_bound_bb_per_hand: float; incons_bound_bb_per_hand: float
    n_states: int; mode: Literal["single_m", "requery"]   # the mode the check licenses

@dataclass(frozen=True)
class VHat:            # section 3.8: bot-vs-itself seat means with provenance
    seat_means: dict[str, float]; source_deal_ids: frozenset[str]; n: int

@dataclass(frozen=True)
class OCResult:        # section 6.2
    p_promote: float; p_harm: float; p_inconclusive: float; e_hands: float; p_futility_flag: float
    reps: int; seed: int; observed_se: bool

@dataclass(frozen=True)
class Posterior:       # section 9.3
    p_mu_pos: float; mu_mean: float; mu_ci95: tuple[float, float]
    p_theta_pos: dict[str, float]; prior_cfg: dict

@dataclass(frozen=True)
class Table:           # power_table result
    sigmas: dict[str, float]; hands: list[int]; cells: dict   # (label, hands) -> (se, half_width, mde); needed: dict (label, edge) -> hands

@dataclass(frozen=True)
class EVLossTable:     # section 7.5, one row per (set, street, prompt_mode, tier)
    rows: list[dict]   # keys: set, street, prompt_mode, tier, n_spots, n_clusters, mean_bb_dec, ci_dec,
                       #       bb100, ci_bb100, dead_zone_bb_dec, invalid_rate, mixed_kl, kl_rep, floor_bb100
    total_bb100_postflop: dict[str, float]       # per set, flop+turn+river

@dataclass(frozen=True)
class FloorTable:      # section 7.4
    floor_bb_per_decision: dict[str, float]; floor_bb100: float
    se_meas: dict[str, float]; shift_bb100: dict[str, float]; n_spots: int; se_meas_rule: str   # "undivided_sd"

@dataclass(frozen=True)
class ProbeResult:     # P-R and P-T, section 8.2 and 8.3 (wraps oracle_api.ProbeResult)
    kind: Literal["P-R", "P-T"]; e_seat: dict[str, float]; e_avg_bb: float
    floor_bb: float; at_floor: bool; n_locked_hands: int; n_unlocked_positive_weight_hands: int
    llm_calls: int; solver_hours: float; marginal_mode: Literal["single_m", "requery"]; n_marg: int

@dataclass(frozen=True)
class LBRResult:       # P-L, section 8.4
    bb100_lower_bound: float; ci95: tuple[float, float]; n_hands: int
    llm_calls: int; lbr_hours: float; underpowered: bool; offmenu_resolves: int

@dataclass(frozen=True)
class ExploiterTable:  # section 8.5 item 4
    rows: dict[str, Estimate]                    # scripted bot name -> win rate of the exploiter vs the agent

# --- data flow (section 3.6): hands -> adjusted_results -> pair_values -> paired_diff -> gs_run ---
def equity_fn(h_hole: str, v_hole: str, board: str, exact: bool = True) -> float      # section 3.2, owner eval/equity.py
def estimate_raw(hands, stratify_seat=True) -> Estimate                               # E0; unit = pair (cluster-robust SE) if pair_id is non-null;
                                                                                      # session runs (humans) also report a batch-means SE (500-hand batches)
def all_in_adjust(hand, equity_fn) -> float                                           # E1, r_adj in bb
def adjusted_results(hands, v0_table, equity_fn, use=("allin", "hole", "action"),
                     u_check_mode="requery", beta=1.0) -> dict[str, float]            # Y_i in bb per hand_id; pure; use: allin=E1, action=E3a, hole=E3b, board=E3c
def pair_values(pairs, adj: dict[str, float]) -> dict[int, float]                     # Z_j by deal_index; a pair missing a leg is absent
def estimate_duplicate(pairs, adj=None) -> Estimate                                   # E2; unit = pair; adj=None uses raw results
def estimate_cv(hands, v0_table, equity_fn, u_check_mode="requery",
                use=("allin", "hole", "action"), beta=1.0) -> Estimate                # thin wrapper over adjusted_results with the hand-level SE; not for pair data
def policy_marginal(m_pct, s_pct, accept, legal_order, grid) -> dict[str, float]      # section 4.2 (grid "k100" | "continuous")
def spot_marginal(agent, spot, prompt_mode, n, estimator="smooth") -> dict            # section 4.3: n LLM calls (one per draw j); estimator "smooth"|"onehot"|"stated"
def u_independence_check(agent, states, solver_results, n_draws=8) -> UCheckResult    # section 4.3; solver_results pinned by SpotKey, no oracle calls
def fill_shadow_q(hands, oracle, budget_hours) -> list                                # the ONLY function that calls the oracle: adds q to hands lacking it, pre-registered random order, section 3.5
def estimate_replay(hands_live, hands_self, vhat: VHat) -> Estimate                   # E6; rejects overlap of vhat.source_deal_ids with the session's deals
def paired_diff(pairs_cand, pairs_inc=None, adj_cand=None, adj_inc=None,
                mode="h2h") -> dict[int, float]                                       # E4 by deal_index; "h2h" (hero = candidate) or "anchor" (difference on common deal indices)
def gs_boundaries(K, alpha1, spending="obf_ld") -> list[float]                        # section 6.1
def gs_run(d_by_index: dict[int, float], cfg: GSConfig) -> GSDecision                 # pure and idempotent: look k uses exactly deal indices [0, k*B_pairs) and is
                                                                                      # evaluated only if all are present; looks in order; stops at the first pass or harm (pilot excluded)
def gs_operating_chars(sigma_delta_hand, delta, m, K, B_hands, reps, seed,
                       observed_se=False) -> OCResult                                 # section 6.2
def plan_margin(pilot_d: dict[int, float], K, B_hands, seed=7) -> dict                # section 6.3: sigma_delta_hand, P_equal (gauss, boot, used), proposed_m; reads no ledger
def budget_plan(H, W, T_gate, K, n_anchor=3, n_A=10_000, g5_cached=True,
                extra_hands=0, H_llm=None) -> dict                                    # section 6.7: N_budget, g5_hands, N_gate, B_hands, B_info, status in {full, informational, infeasible}, required_HW
def choose_gate_config(configs: list[dict]) -> dict                                   # section 6.0: first of (200bb m1, 100bb m1, 100bb m1r) with budget_plan status != infeasible
def gate_seed(ledger_id, candidate_hash) -> str                                       # section 6.4
def g5_seed(anchor_id, anchor_version_hash) -> int                                    # section 4.1 / 6.4
def candidate_hash(spec: dict) -> str                                                 # sha256 of canonical JSON of {adapter_sha256, base_model_id, decode_params, depth, menu_id, oracle_preset, prompt_v, solver_commit}
def power_table(sigmas, hands, alpha=0.05, power=0.80) -> Table                       # section 5
def ev_loss(spots, marginals: dict[str, dict[str, float]], prompt_mode: Literal["blind", "table"],
            stated: dict[str, dict[str, float]] | None = None, by="street") -> EVLossTable    # section 7
def noise_floor(spots, marginals, q_prod, q_resolve_b) -> FloorTable                  # section 7.4; asserts sum |L_A - L_B| > 0
def cluster_bootstrap(values: dict[str, "ndarray"], clusters: dict[str, "ndarray"],
                      stat: Callable[[dict[str, "ndarray"]], float], B, seed,
                      paired_with=None)                                               # E5; values {street: per-spot array (a paired difference: L_C - L_I)}; stat sees resampled per-street arrays
def held_out(cluster_id, split_salt, pct=15) -> bool                                  # section 7.3 (h < pct)
def classify_tester(m2_ci: tuple[float, float], boundaries: dict[str, float]) -> Literal["recreational", "intermediate", "strong", "unclassified"]   # 9.1
def human_posterior(ybar: dict[str, float], se: dict[str, float], classes: dict[str, str],
                    prior_cfg: dict) -> Posterior                                     # section 9.3; keyed by tester_id; one class per call
def probe_river(subgame, policy, oracle, n_marg=4) -> ProbeResult                     # P-R, section 8.2
def probe_turn(subgame, policy, oracle, n_marg=4) -> ProbeResult                      # P-T
def lbr_playout(subgame, policy, oracle, fractions, budget) -> LBRResult              # P-L
def scripted_exploiter_eval(agent, bots, pairs) -> ExploiterTable                     # section 8.5
def make_claim(run_summary: dict) -> dict                                             # section 11: builds the claim object from the gate / estimate outputs
class ledger:   register(plan_sha256, params) -> ledger_id
                verify(ledger_id, first_hand_started_at)
                charge(ledger_id, kind, amount)                  # kind in {"margin", "ev"}
                signoff(ledger_id, item, value, signer, ref)     # owner sign-offs: m > 1.0, m_cum, ev_cum, m_info default, ...
                reset(ledger_id, new_budgets, signer)            # owner reset after a halt; writes a reset event
                balance(ledger_id) -> {"margin_consumed": float, "ev_consumed": float, "M_star": str | None}
                plan_value(ledger_id, item, value)               # pilot-selected m, sigma_delta_hand, P_equal, config; before the first non-pilot hand
def report(run_dirs, out_path, template="eval/templates/report.md.j2")
```

Storage formats. The ledger is a SQLite file `eval/ledger.sqlite`:

```sql
CREATE TABLE ledger (
  ledger_id TEXT PRIMARY KEY, plan_sha256 TEXT NOT NULL, created_at TEXT NOT NULL,   -- UTC ISO-8601
  params_json TEXT NOT NULL, tier TEXT, prompt_mode TEXT, status TEXT,
  margin_consumed REAL NOT NULL DEFAULT 0, ev_consumed REAL NOT NULL DEFAULT 0, m_star TEXT);
CREATE TABLE ledger_events (                       -- append-only
  event_id INTEGER PRIMARY KEY AUTOINCREMENT, ledger_id TEXT NOT NULL REFERENCES ledger,
  ts TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('charge','signoff','reset','plan_value','milestone','halt')),
  item TEXT NOT NULL, value_json TEXT NOT NULL, signer TEXT);
```

The analysis plan is canonical JSON (UTF-8, sorted keys, separators `(',', ':')`) at `eval/plans/<ledger_id>.json`; `plan_sha256` is the sha256 of exactly those bytes. The plan covers the estimators and their ids, the gates and their tests, `K`, the `B_hands` rule, the parameter defaults of `eval/params.yaml` and the frozen set manifests. It does not contain values chosen from the pilot (`m`, `sigma_delta_hand`, `P_equal`, the gate configuration): those are `plan_value` events written before the first non-pilot hand (section 6.3 step 5), so the hash can be checked before the pilot exists. `candidate_hash` is the sha256 hex of the canonical JSON of `{adapter_sha256, base_model_id, decode_params, depth, menu_id, oracle_preset, prompt_v, solver_commit}`; golden (T35): `{"adapter_sha256": "ab" x 32, "base_model_id": "Qwen3.5-4B", "decode_params": {"temperature": 0.3, "top_p": 1.0}, "depth": 200, "menu_id": "m1", "oracle_preset": "gate", "prompt_v": "prompt_v1", "solver_commit": "9d1509f"}` gives `7064a08ebaf54a9b69040a127d26ae84f0490d6649c9c4a7cb6fe9cbbaa7e267` (Python `json.dumps(obj, sort_keys=True, separators=(',', ':'))`).

`eval/params.yaml` is the single machine-readable source of every parameter that can enter a claim: `name`, `default`, `provenance` in {`measured`, `preregistered`, `design`, `tbd`}, `consumers` (a list of estimator ids and claim levels). `params_provenance` in the report and the `CLAIM_PARAMS` registry of section 11 are both generated from it (T20 checks they agree), and the design choices of sections 6.0, 7.3, 7.4, 8.2 and 8.4 are entries with provenance `design`.

Every function is deterministic given its `seed`; `gs_run`, `adjusted_results` and `estimate_cv` are pure (the same inputs give the same `GSDecision`, values and `Estimate`, and none reads the clock, the ledger or the oracle).

## 11. Reporting template

One report per evaluated version per arena, generated by `report()` into `eval/reports/<run_id>.md` and `.json` (same content) from the Jinja template `eval/templates/report.md.j2`. Required sections in order:

```
# Eval report: <agent> <version> (Tier <A|B|C>, <blind|table>) vs <opponent>, <date>
Config: depth <D>bb, menu <menu_id>, prompt <prompt_v>, model/adapter hash, solver commit, git hash,
        seeds, run ledger id, oracle tolerance, play temperature, n_requery, n_think, u_check_mode, gate configuration (depth, menu, flop policy), disclosure mode,
        oracle_deterministic, serving_deterministic
Claim level: <sanity | triage | claim | gate | milestone>   Pre-registered: <ledger id; verified>

1. Headline (one sentence generated from the claim object)
2. Win rate (bb/100)           table: estimator | n units | estimate | se | 95% CI | ci_type | applied corrections
                               rows: RAW, +all-in EV, +duplicate (if applicable), +AIVAT-lite (hole, action), best
                               measured SD vs working SD, and variance-reduction factor vs RAW; q source counts (live|cache|shadow|none) and mode (full|no_action_cv)
3. Seat split                  BTN / BB estimates and n
4. EV loss                     section 7.5 table (postflop gated sets, preflop line separate) + oracle-vs-oracle floor + KL/reliability + invalid_rate
5. Exploitability              P-R, P-T, P-L on separate lines (section 8.5), scripted exploiters, Tier A and B separate
6. Gate results                G1..G5 with statistics, bounds, the sequential look table (k, hands, Dhat, SE,
                               Z, b_k, decision), the G3 status, the arm scored (tier, prompt_mode), the margin m used and why (6.3),
                               margin_consumed and ev_consumed (6.8), the SolverBot line (head-to-head interval versus the SolverBot), the G3-T arm if run, power statement
7. Humans (if any)             per class: testers, hands, raw CI, adjusted CI, P(mu>0) under both priors
8. Faithfulness / override     override rate (Tier B), inconsistency rate, failed-decision rate and B_fail, verified-claim rate, 300-trace audit status
9. Caveats                     data caveats, estimator conditions checked (u-independence result and bias bound,
                               determinism tests, tolerance), what was not measured
10. Cost and reproduce         hands per arm, solver-hours, LLM calls, shadow solves, cache hit rate; one command line
```

JSON keys (stable): `run`, `config`, `claim`, `claim_level`, `params_provenance`, `win_rate[]`, `seat_split`, `ev_loss[]`, `floor[]`, `exploitability`, `gates{G1..G5}`, `sequential_looks[]`, `humans`, `override_rate`, `cost`, `caveats[]`, `ledger_id`.

Structured claim (the headline is generated from it, not parsed from text). For `gate` and `milestone` claims `ci95` is the sequentially adjusted repeated confidence interval and `ci_method` names it:

```json
{"verb": "beats | at_least_even | no_sig_diff | sanity", "opponent": "solverbot_v1",
 "estimator_id": "E4h2h", "estimate": 0.4, "ci95": [-0.67, 1.47],
 "ci_type": "repeated", "ci_method": "dhat +/- b_k * se_k", "look_k": 5, "b_k": 2.989,
 "n_hands": 100000, "claim_level": "gate", "margin": 1.0}
```

Worked check of the example: at look 5 (100,000 hands) with `SE_5 = 0.357` bb/100, the repeated interval is `0.4 +/- 2.989 x 0.357 = 0.4 +/- 1.067 = [-0.667, 1.467]`, rounded to [-0.67, 1.47]. The naive fixed-sample interval `0.4 +/- 1.96 x 0.357 = [-0.30, 1.10]` is narrower and is not valid after sequential monitoring and early stopping. The promotion statistic is `Z_5 = (0.4 + 1.0) / 0.357 = 3.92 > b_5 = 2.989`, and the lower end -0.67 is above `-margin = -1.0`, so "at least even" holds.

`params_provenance` maps every parameter that entered the analysis to `measured | preregistered | design | tbd`; it is generated from `eval/params.yaml` (section 10).

`make_claim(run_summary) -> dict` builds the claim object from the outputs of `gs_run`, the estimators and the run metadata (never from free text). The rows are matched in order, the first match wins:

| Run | `verb` | Other fields |
|---|---|---|
| `source = slumbot` | `sanity` | `claim_level = sanity`; `estimator_id` E0 or E3; on-tree-only and unrestricted reported separately |
| GTO Wizard | `beats` if the quoted interval excludes 0 on the favourable side, else `no_sig_diff` | `quoted = true`; the interval and n are the benchmark's own; a 5k-hand run is `triage` and never `beats` |
| G3 `pass` with `m > 0` | `at_least_even` | `estimator_id = E4h2h`, `ci_type = repeated`, `margin = m`, `claim_level = gate` |
| G3 `pass` with `m = 0` (milestone) | `beats` | `claim_level = milestone`, `ci95[0] > 0` |
| fixed-n claim run with `ci95[0] > 0` | `beats` | `claim_level = claim`, `ci_type = fixed_t` |
| fixed-n or gate run whose `ci95` includes 0 | `no_sig_diff` | the CI is quoted |
| G3 `inconclusive`, `informational` or `fail_harm` | `no_sig_diff` | the status is quoted; `fail_harm` also quotes the harm interval |

The `estimator_id` vocabulary is the one of section 3.6 (`E0`, `E0+E1`, `E2`, `E3`, `E4h2h`, `E4anchor`, `E6`); the pre-registered list of a ledger row is the `estimator_ids` array of its analysis plan, a subset of that vocabulary, and the linter checks `estimator_id` against it.

Claim levels:

| Level | Typical n | Use |
|---|---|---|
| `sanity` | Slumbot 20 to 30k hands | E0, E1, stratified E3; sanity wording only |
| `triage` | GTO Wizard 5k hands | Shows only gaps above the section 5 MDE; no "beats" wording |
| `claim` | At least 20k fresh hands, pre-registered | CI-based verbs with fixed-n intervals; GTO Wizard quoted from the benchmark's AIVAT output. Claim runs use fresh hands: triage hands are never reused (reusing them would be optional stopping without an alpha adjustment) |
| `gate` | Section 6 | Promotion decisions; sequentially adjusted intervals |
| `milestone` | Section 6.5 | Gate plus superiority; sequentially adjusted intervals |

Linter (checks the claim object against the JSON, not free text):

| Statement | Requires |
|---|---|
| `beats` | `ci95[0] > 0`; `claim_level` in {claim, gate, milestone}; `estimator_id` in the pre-registered list of the ledger row; `ci_type = "repeated"` when `claim_level` is gate or milestone |
| `at_least_even` | G3-style non-inferiority passed with the stated `margin`, or `ci95[0] > -margin` with `ci_type = "repeated"` for gate and milestone claims (fixed-n claim levels may use `fixed_t`), margin quoted |
| `no_sig_diff` | `ci95` includes 0; CI quoted; never "equal" |
| `sanity` | Only for Slumbot; hands 20 to 30k; on-tree-only and unrestricted reported separately |
| any claim with `estimator_id = E4h2h` | `ci_type` must be `repeated`; a plain `fixed_t` interval is rejected |
| GTO Wizard | Only quoted from the benchmark's AIVAT output with n hands and interval; Tier A and B/C separate; 5k hands is "triage" |
| Humans | Class-specific posterior wording (section 9.4) |
| Parameters with `provenance = tbd` | A registry `CLAIM_PARAMS`, generated from `eval/params.yaml` (section 10), maps each `estimator_id` and `claim_level` to the parameters it consumes (for example `E4h2h`: `sigma_floor_hand`, `N_div`, `B_hands`, `m`, `eps_*`; E0: none), and the linter fails only if one of those has provenance `tbd`. T20 asserts the registry and `params_provenance` cover the same keys |

Pre-registration is verified, not asserted: `ledger.verify` fails `report()` unless the ledger row exists with `created_at` earlier than the first evaluated hand's `started_at` (the `started_at` field of `eval_hand`) and the analysis plan hash matches (T30).

## 12. Acceptance tests (automatable)

Tiers: `unit` = pure Python, under 60 s, CI; `stub` = arena with `FakeOracle` (a deterministic mixed-strategy table) and fake agents, minutes, CI; `integration` = needs the oracle binary or the real serving stack, nightly or weekly; `manual`. The toy games used by T5, T5c and T9 are specified in section 12.1 and generated by `tests/toys.py`.

| ID | Tier | Test | Pass criterion |
|---|---|---|---|
| T1 | unit | E0 on synthetic hands drawn from N(mu = 3.0, sigma = 11.4) bb/hand, 2,000 replications of n = 20,000 | Mean of estimates within 4 SE of 300 bb/100; 95% CI coverage in [0.93, 0.97] (the window is about 4 SE of a coverage estimate at 2,000 replications, SE = 0.0049; intended); position-stratified SE matches the analytic value within 3% |
| T2 | unit | Position imbalance: synthetic hands with a seat effect (+20 bb/100 BTN, -20 BB, true overall 0), seat shares 70/30 | Unstratified mean is biased; stratified mean within 4 SE of 0 |
| T3 | unit | E1 all-in adjustment on synthetic all-in hands with known exact equity (enumerated) | `E[r_adj] = E[r]` within 4 SE; `Var(r) - Var(r_adj) = E[Var(r \| state at all-in)]` (law of total variance), computed from the enumerated runout distribution of the fixture, within 5%; fixtures in `tests/fixtures/equities.json` (AhAs vs KcKd preflop; AhKh vs QsQd preflop; a flop all-in AhKh vs QdQc on Ts9h2c; a turn all-in; generated by an independent brute-force enumeration script) match `equity_fn(..., exact=True)` to 1e-9; `exact=False` on a preflop matchup is unbiased within 4 SE of the exact value (never compared at 1e-4); `exact=False` on a postflop all-in returns the exact value |
| T4 | unit | E2 duplicate on a luck-plus-skill synthetic model `r = L + skill + eps` (`L` deal luck flips sign with seat) | Unbiased for `skill`; `Var(Z) = s^2 (1 + rho) / 2` where `s` and `rho` are the generator's known parameters (the mean of the two legs' variances if they differ), not sample estimates of the same data, within 5%; `sigma_delta_hand = sqrt(2) sd(Z)` reproduces SE from both forms `100 sd(Z)/sqrt(n_pairs)` and `100 sigma_delta_hand/sqrt(n_hands)` to 1e-9; `estimate_raw` on pair data returns `unit = "pair"` with the E2 SE, while a hand-level SE (wider when `rho < 0`) is rejected for data with `pair_id` |
| T5 | unit | E3 unbiasedness and variance on toys A and K (section 12.1), with `q` exact, noisy (a fixed table of offsets, `I_t`-measurable) and adversarial (garbage but `I_t`-measurable) | Mean equals the true value within 4 SE in all three (exact enumeration: equal exactly). Toy A with exact `q` and exact `V0`: `Y` is constant (variance 0, below 1% of the raw 2.77). Toy A with `c_0` only: variance 0.35, below the raw 2.77. Sign regression: toy A with the sign of `c_0` flipped has variance 10.01, above the raw 2.77, and the test fails if the implementation's sign makes `Var(Y) > Var(r)`. Toy K with exact `q` and `V0`: `Var(Y) = 31/30 = 1.033` against the raw `419/225 = 1.862` (`c_0` only 1.035, `c_t` only 1.861); a 1e6-hand simulation is within 3% |
| T5c | unit | Board-card correction on toy C (section 12.1) | E3c applied on every hand with `U` excluding villain's cards (so `V_s` is never undefined): mean 0.5 within 4 SE (exactly 0.5 by enumeration), `sd(Y) = 0.963`; E3c with the hero-unseen mean (`U` = all cards but hero's) and undefined `V_s` terms dropped from the mean: bias 5/24 = 0.208 bb, detected at more than 4 SE with 1e5 hands (zero-filling the undefined terms instead gives 2/9 = 0.222); E3c applied only on showdown-visible hands: bias 35/96 = 0.365 bb, detected at more than 4 SE with 1e5 hands; `estimate_cv(use=(..., "board"))` raises on hands without `hole_visible_all_hands`; for a hand with non-null `allin` no `c_s` term is generated for any chance node at or after the all-in (E1 covers the later cards), asserted on a synthetic all-in hand |
| T6 | unit | E3 misuse detectors | A q that peeks at later opponent cards gives `abs(mean(Y_peek) - truth) > 4 SE`; `assert_q_measurable` raises on a q that takes later-card input; fitting `beta` on the evaluated data is blocked by an assertion |
| T7 | unit | `policy_marginal` (section 4.2) | Tier B, grid `k100`: matches an independent brute-force enumeration of all 100 values of `k_draw` exactly (equality, not tolerance) on 200 random `(m_pct, s_pct, accept)` triples; sums to 1 within 1e-12; Tier A returns `m_pct / 100` exactly; Tier C returns `freq_used` and ignores `m`, and agrees with SolverBot's continuous selector on 1e5 random `(mix, u)` pairs (legal order, strict `>`); `pick` equals the prompt spec's function on all `(mix, k)` of 1,000 random mixes; over `k = 0..99` each index is picked exactly `m_pct[i]` times |
| T8 | unit | u-independence check, estimators and re-query | The check passes (`resolved` and within `tau_bias`) on a synthetic agent whose mix ignores `k_draw`; fails on one whose mix shifts 0.2 with `k_draw`; with too few states it reports `resolved = false` and licenses `requery`; on the failing agent the fixed-grid estimator (draws `floor(100 (j + 0.5) / 8)`) shows a measurable bias (more than 4 SE over 1e5 decisions) while the randomly stratified one-hot re-query estimator (`u_j = (j + v_j) / n_requery`, executed actions) is unbiased within 4 SE; a fake agent whose JSON action disagrees with `pick(mix, k_draw)` on 5% of draws is flagged by `action_consistent`, E3 switches to re-query, the one-hot estimator is unbiased within 4 SE while the stated-mix `single_m` estimator is biased by more than 4 SE; `pi_smooth` matches `pi_1hot` in expectation (within 4 SE) with lower variance on a `k`-independent agent; `TV_noise` comes from fixed-`k`, different-seed calls and `TV_excess` is about 0 for an agent with decode noise only; `B_incons` and `B_fail` equal their formulas |
| T9 | unit | EV-loss pipeline on a solvable toy (section 12.1, toy T): river, pot 10 bb (5 bb each), pot-size bet of 10 bb; OOP range nuts 1/3 and air 2/3, IP a single class that beats air and loses to the nuts; tree: OOP {check, bet 10}; after a check the hand goes to showdown (IP may not bet); after a bet IP {fold, call}. Equilibrium: OOP bets nuts always and air 1/4 of the time, IP calls 1/2 (bet EV of air = -5 = check EV, so mixed nodes have zero loss). Agent deviation: OOP bets the nuts 90% instead of 100% (nuts: bet EV 10, check EV 5, loss 0.1 x 5 = 0.5 bb per nuts spot) | Per-decision `EVL` over OOP root decisions = 1/3 x 0.5 = 0.16667 bb within 1e-3; `EVL_bb100` (d = 1) = 16.67; sum-of-regrets per hand equals the directly simulated on-policy loss (agent vs equilibrium IP, minus equilibrium value) within 4 SE |
| T10 | integration | Exploitability probe (oracle binary; `oracle_api.md` T21 is the same test and its river toy is the one used here) | On a river toy with an always-call hero policy, `E_R` equals the analytic best-response gain within 0.01 bb; on the oracle's own equilibrium locked at both seats, the seat-averaged `E_R` equals the reported residual exploitability (in bb) within 1e-3 and a single-seat `E_R` is at most `2 x` the residual + 1e-3 (the proof of 8.2 step 5); `mes_ev` computed after locking with no `solve()` equals the one computed after a locked solve within 1e-3 x pot (regression test of the source reading in 8.2); `n_unlocked_positive_weight_hands != 0` (post-lock reach) yields `E_LOCK`; probing the always-call policy twice gives `E_R` equal within 1e-3 |
| T11 | unit | Power table | `power_table()` reproduces every cell in section 5.2 (SE, half-width, MDE) to two decimals (RAW at 400k: MDE 5.05) and the hands-needed table to within 0.5%; recomputes `sigma = SE * sqrt(n) / 100` for 3, 4, 5 bb/100 at 5k hands (2.12, 2.83, 3.54) |
| T12 | unit | Group-sequential boundaries | `alpha_star(1.0) = 0.025` exactly (guard against using 1.96); `gs_boundaries(10, 0.025)` matches section 6.1 within 0.02 for looks 2 to 10 (3-decimal values) and gives `b_1` within 0.02 of 6.991; simulated P(promote) at `Delta = -m` is at most 0.025 + 0.004 over 400k replications and so is the harm-stop probability; the same with unequal block variances: per-pair SD multipliers alternating 1.2 (even blocks) and 0.8 (odd blocks), observed SE per block with the floor active, type I error at most 0.025 + 0.006 (tolerance TBD-spike) |
| T13 | unit | Operating characteristics | `gs_operating_chars` (known SE, seed 7, 40,000 reps, boundaries from `gs_boundaries`, the stop logic of 6.2) reproduces every row of section 6.2 (including the `m = 0` rows, which equal the shifted `m = 1.0` rows exactly) within 0.01 on P(promote), P(harm stop) and P(futility flag), and `E[hands]` within 2%; `observed_se = True` agrees with the known-SE values within 0.01 |
| T14 | unit | Feasibility rule | Pilot dicts built with `sd(Z_j) = sigma_delta_hand / sqrt(2)`: `sigma_delta_hand` 3.8 gives "underpowered"; 2.8 proposes `m = 2.0` (`P_equal` 0.88); 2.0 proposes `m = 1.5`; 1.5 gives `m = 1.0` (Gaussian 40,000 reps, bootstrap 20,000 sequences, seed 7, `P_equal` within +/-0.01 of section 6.3; the smaller of the two is used and both are returned; band rule: within 0.02 of 0.8 re-runs with 10 times the repetitions); `plan_margin` returns `proposed_m` and never reads the ledger; without a recorded sign-off the arena does not apply a proposed `m > 1.0`; chosen `m`, `sigma_delta_hand`, `P_equal` are written as `plan_value` events before data collection and the arena refuses to start otherwise; a pilot with `sd(Z_j) = 1.06` gives `sigma_delta_hand = 1.50`; an underpowered gate plays the pilot and one harm-check block only; a pilot with fewer pairs than `B_pairs` is flagged `pilot_small` |
| T15 | unit | Cluster bootstrap | On synthetic clustered data with known ICC, 95% interval coverage in [0.93, 0.97] over 1,000 replications; paired differences cancel a shared cluster effect exactly |
| T16 | unit | Human posterior | With `tau` fixed at 0 and one player, the hierarchical code equals the closed form with `s0 = 50` within 1e-6; with `tau ~ HalfNormal(30)` and one player it equals the closed form averaged over `tau` with prior variance `50^2 + tau^2` (numerical integration) within 1e-6; the section 9.3 table cells reproduce to three decimals |
| T17 | stub | Common random numbers | Two policies with identical weights, seeds and prompts through the arena (FakeOracle, shared `SpotKey` solve cache) give a bit-identical mix and `Z_j = 0` for all pairs; a policy differing only in a mix edit of 0.02 at one node produces non-zero `Z_j` in a fraction of pairs at most `(reach_1 + reach_2) x 0.02 + 0.01`, where `reach_i` is the probability that leg `i` of a pair reaches that node (a pair has two legs and the node can be reached in both) |
| T18 | unit | Slumbot client parse and stratification (offline) | Action strings from `sample_api.py` (`b200c/kk/kk/kb200`, `b20000c///`) parse to the same results as PokerKit replay; the seat-stratified mean computed from the fixture `tests/fixtures/slumbot_hands.jsonl` (the 500 hands recorded in week 2 by `solverbot_mvp.md` 11.3) matches a hand-calculated value. The fixture is gitignored if the Slumbot terms forbid redistribution; the test is skipped with an explicit `SKIPPED: fixture absent` marker when it is missing |
| T19 | unit | Training-leak guard | The `train/` data loaders raise when given any hand with `source = "gtow"` |
| T20 | unit | Report, claims and linter | `report()` on a fixture run produces all ten sections and JSON keys of section 11; `make_claim` on fixture run summaries returns the verb of the section 11 decision table in each row of that table; the linter rejects `beats` with a CI that includes 0, rejects a gate claim for `E4h2h` whose `ci_type` is `fixed_t` (and accepts the repeated interval of the section 11 example, `[-0.67, 1.47]`), rejects any claim that consumes a `tbd` parameter according to the `CLAIM_PARAMS` registry (and accepts one whose `tbd` parameters are not consumed), rejects `beats` at claim level `triage`; `CLAIM_PARAMS` and `params_provenance` are both generated from `eval/params.yaml` and cover the same keys |
| T21a | unit | Whole-gate null, direct sampling | 200 repetitions of the whole K = 10 gate with `m = 1.0` and `B_hands = 20,000`, with `Z_j` streams drawn directly from a salted-null generator (independent zero-mean zero-inflated pair values, no arena): estimates of all estimators within 4 SE of 0; the observed promote frequency is within 3 binomial SE of the `gs_operating_chars` prediction for the generator's `sigma_delta_hand` at `Delta = 0`; no `fail_harm` frequency above 0.025 + 3 binomial SE |
| T21b | stub | Zero-variance path | Candidate vs an identical copy with CRN on: `gs_run` returns `identical` (precheck); with the precheck disabled, fewer than `N_div` divergent pairs returns `informational` with reason `no_divergence`, never `pass` |
| T21c | stub | Arena null | Candidate vs a salted copy of itself (different `agent_salt`, so `u` and decode seeds are independent: a true null), duplicate, FakeOracle, `GSConfig.test_mode = True` (bypasses the `B_hands >= 10,000` rule; a ledger-registered run with `B_hands < 10,000` and `test_mode = False` is informational), `B_hands = 500`, `K = 10`, 20 repetitions of the whole gate: no crashes, every estimator within 4 SE of 0 pooled over the repetitions. (The promote-frequency check lives in T21a.) |
| T21r | integration (weekly) | Real null | SolverBot vs a salted copy, duplicate, 1,000 pairs: all estimators within 4 SE of 0; G3 does not promote |
| T22 | stub | Completion-order invariance | Shuffling the completion order of a recorded run (parallel workers) yields identical looks and decisions, including a run with a hole in the middle of the deal indices (`gs_run` evaluates look `k` only when every index below `k x B_pairs` is present); a run resumed after a simulated crash equals an uninterrupted run exactly with `FakeOracle` (solve cache persisted with the run, single-flight per `SpotKey`) and gives the same boundary decisions on 3 of 3 seeds with the real oracle (statistically equivalent, not bit-identical) |
| T23 | unit | Divergence guard and SE floor | A zero-inflated `Z_j` stream with fewer than 200 non-zero pairs never yields an efficacy decision; `SE_k >= SE_floor_k` always |
| T24 | stub | Intention to treat | Injected failures (invalid JSON, illegal action, timeout, oracle `partial_timeout`): hands stay in E0 to E4 flagged, the ladder rung of section 2.4 is executed and recorded in `fallback_rung` (Tier B/C `solver_pick`; Tier A `retry` then `check_or_fold`), `invalid_rate` and failure counts are reported, a candidate with `invalid_rate > 0.5%` fails G4; harness-crash hands are replayed from the same `deal_key` |
| T25 | unit | Cluster split and sampler | `held_out()` and `h(cluster_id)` are deterministic and the three buckets (`< 15`, `15..24`, `>= 25`) partition the classes; no held-out or regression-bucket `cluster_id` appears in any training or mining manifest; every turn/river spot's `cluster_id` equals its flop's; no preflop spot is routed through the cluster split (preflop spots have `cluster_id = null` and feed only the `preflop` set); bootstrap resamples clusters; class multiplicities are 24/12/4 for 286/1,170/299 classes and sum to 22,100; `eval.sample_deal(held_out_only=True)` draws only held-out classes with frequencies proportional to multiplicity (chi-square test at 0.001 on 1e5 draws); each gated set has at least 100 clusters |
| T26 | unit | Export and record validator | `eval.export` on a fixture DB equals the committed JSONL (field mapping of section 2.2: `deal_key` and `draw_key` from `deal_seed:deal_index` (external: `external_service:external_ref`), `actions_raw` from `to_slumbot_string`, `solver_tolerance_bb` from `solver_tolerance_chips / 100`, `exploitability_pot` from `solves.achieved_exploitability_pot` nullable, `q_net_bb` from `ev_net / 100`, `in_support` from `freq_used > 0`, `result_bb` from the hero seat's payoff); two fixtures, the fresh-turn-solve hand of 2.1 and the held-handle hand (`handle_reuse = true`, root pot 500, tolerance 0.025); the validator catches duplicate cards, broken chip conservation, `allin` without an all-in in `actions_raw`, `selected_token` not in `legal`, a `u` that does not recompute from `(draw_key, canon_prefix, agent_salt)`, a `draw_key` that differs from the `deal_key`, a `pi_marginal` that does not match its `pi_marginal_source` (including a `requery` record whose `requery_exec` mean differs), an `accept` flag inconsistent with `in_support` and `q_net_bb` (an action with `pi_solver_pct = 0` but `in_support = true` is accepted as valid), and a broken tolerance identity (`0.004 x 1,250 / 100 = 0.05` passes; `0.05` with `exploitability_pot = 0.005` and root pot 1,250 fails); an override whose action loses more than `X` raises a warning, not an error |
| T27 | unit | G1, G2, G4, G5 statistics | On synthetic spot sets with known differences, the paired-bootstrap upper-bound test passes/fails at the stated `eps`; G1 uses fixed `d_g` constants and the `stat` callable of 7.2 on `{street: per-spot difference array}`; `SE_meas` is computed as defined in 7.4 from two different re-solves (the undivided cluster-bootstrap SD of the difference) and two identical re-solves are rejected by the assertion; mixed-node selection uses solver freq >= 0.10; KL is `KL(P_solver, P_model)` = sum P_solver log(P_solver / P_model) with `P_model` floored at 0.005 and renormalised, and `KL_rep` is reported; G5(a) uses `(C vs A) - (I vs A)` per pair; G1 and G2 score `blind` marginals and report `table` separately; the gated `EVL_bb100` sums flop, turn and river only; `cand_on_policy` is reported and never gates; a spot without `gate_ok` cannot enter a set |
| T28 | integration | Oracle conversion (needs oracle binary) | Root `ev_net` averaged with `normalized_weights` equals `compute_current_ev` per player, sums to 0 within 1e-3 x pot, and `ev_net(fold) = -ev_baseline` (section 2.1); with a blocker-heavy range the raw-weight average is shown to differ |
| T29 | unit | Compute budget | `budget_plan` reproduces the worked examples of section 6.7: `(H, W) = (30, 1)` (N_budget 1,440) and `(148, 1)` (7,104) infeasible, also at `n_A = 2,000`; `(300, 1)` at `n_A = 10,000` infeasible; `(300, 1)` at `n_A = 2,000` informational with `N_gate` 2,400, `B_hands` 0, `B_info` 1,000; `(450, 4)`: `N_budget` 86,400, `N_gate` 26,400, `B_hands` 2,000, informational, `B_info` 10,000; `(600, 8)`: 230,400, 170,400, `B_hands` 15,000, full; `(800, 8)`: 307,200, 247,200, `B_hands` 20,000, full; `(800, 8)` with `H_llm = 3,429`: 164,592, 104,592, 9,000, informational, `B_info` 10,000; returns `required_HW` 4,584 (gate alone) and 5,834 (with default G5); the throughput reference table of 6.7 (24.3 s and 117.85 s per hand, 148 and 30.5 hands/hour, cache cases 284.6 and 60.6) is reproduced from the formula; a gate with `B_hands < 10,000` is never reported as a full gate |
| T30 | unit | Pre-registration and ledger | `ledger.verify` fails when the row is missing, was created after the first hand's `started_at`, or the plan hash differs (the hash is of the canonical JSON bytes of section 10, which excludes `plan_value` events); `report()` then fails; `signoff`, `reset` and `plan_value` append `ledger_events` rows and never rewrite one; `balance` returns `{margin_consumed, ev_consumed, M_star}`; the `candidate_hash` golden of section 10 reproduces |
| T31 | integration | Serving determinism | Same prompt, 100 repetitions under varying batch composition, identical tokens (or the mix cache returns identical mixes); on failure CRN is declared policy-level only and the pilot rule re-measures `sigma_delta_hand` |
| T31b | integration | Oracle determinism and solve cache | The same `SpotKey` solved twice in two separate oracle processes agrees within 1e-6 in frequencies and EVs, or the report sets `oracle_deterministic = false`; in a gated arena run the second reader of a `SpotKey` (other leg, other agent) reads the stored `SolveResult` (cache hit counted, no second solve); two identical-weight agents through the real oracle give `Z_j = 0` for all pairs of a 50-pair run |
| T32 | unit | Cumulative budgets and halt rule | `M*_0` is the admitted version and the admission margin is not charged; three consecutive `m = 1.0` promotions with `m_cum = 3.0` are allowed and the fourth is blocked; an informational gate charges `m_info = max(0, 1.645 SE - Dhat)` computed from pilot plus harm-check data (and 2.0 when no data exist): with `sigma_delta_hand = 2.8` and `B_info = 10,000` (SE 1.980) the first informational promotion is blocked (3.257 > 3.0), with `Dhat = +0.5` it passes (2.757); the harm z of an informational gate uses the harm-check block alone; the EV-loss budget charges `max(0, ub95)` and blocks at `ev_cum`; a passing superiority milestone resets both; when a budget blocks and the milestone is underpowered the loop halts with `owner_review_required` and does not train another candidate until a signed `ledger.reset` is recorded |
| T33 | stub | Tester classification | `NoisySolverBot(eps)` ladder with eps in {0.02, 0.05, 0.10, 0.20, 0.40}: `M2` is monotone increasing in eps on a fixed seed set; a tester whose CI straddles a class boundary is "unclassified"; off-menu sizes are scored with the real size inserted |
| T34 | unit | E6 replay estimator | On a synthetic luck-plus-skill model, `estimate_replay` is unbiased for the skill within 4 SE, its SE is lower than raw when `r_h` and `r_self` correlate, and a `VHat` whose `source_deal_ids` overlap the session's deals is rejected |
| T35 | unit | Seeds and draws | `u`, `k_draw`, think-decode, re-query jitter and re-query decode seeds are pure functions of `(draw_key, canon_prefix, agent_salt, j)`; the four unsalted golden vectors and the four salted vectors of section 4.1 reproduce to 1e-15 and equal the values in `solverbot_mvp.md` 2.1 (AT-05) and the prompt builder's `k`; the off-menu and all-in rows, the external-key vector (`slumbot:S-000007:12`), the `spot_marginal` vector of T41, the `g5_seed` vector and the `candidate_hash` golden reproduce; the G3 vector of 6.4 reproduces (`gate_seed`, test and pilot `session_seed`); the same vectors are loaded by `tests/golden/determinism.json` in all specs' suites; a run with `agent_salt = "nullA"` gives different draws for the two agents of a null test, and with empty salt identical draws |
| T36 | stub | Duplicate pairs through the real DB path | A fixture DB written by the arena with two identical stub agents (same weights, empty salt, shared solve cache) over 200 pairs: `eval.export` and `paired_diff` give `Z_j = 0` for every pair; the `hand_history_schema.md` view `v_duplicate_pair_results` equals `Z_j` (cards stay with the seat, players swap seats); a fixture in which the player keeps the same hole cards in both legs (the convention currently described in `hand_history_schema.md` 3.2) is rejected by the pair validator because identical agents then give `Z_j != 0` |
| T37 | stub | G3 arms | At Tier B admission `gs_run` is configured with `I` = SolverBot and the ledger row says so; after admission `I` is the previous version and `report()` fails if the SolverBot line (head-to-head interval versus the SolverBot) is missing; the G3-T arm (table mode, solver check off) reports its interval and override rate next to the gating arm and sets `owner_review_required` when G3 passes but G3-T's interval excludes `-m`; the `M*` head-to-head is "not run" unless its `extra_hands` is non-zero; every `GSDecision` and ledger row carries `tier` and `prompt_mode`; G1 and G2 gate on `blind` while `table` rows are present and not gated |
| T38 | unit | G3 statuses and harm rule | Synthetic `d` streams: `Delta = -3` returns `fail_harm` and blocks promotion; at `Delta = -m` the harm rule fires with probability at most 0.025 + Monte Carlo error (mirror of the efficacy side); the futility flag is recorded (`futility_first_look`) and never changes `decision` or stops the run; in informational mode the fixed-sample harm check uses `-1.960`; `inconclusive` blocks promotion and `informational` does not; the repeated interval returned in `GSDecision` equals `dhat +/- bound x se` |
| T39 | stub | Failed decisions and E3 | With injected failures at rate `f = 3%` whose probability depends on `k_draw`: `pi_marginal` is the point mass of the executed fallback, `c_t = 0`, the realised bias of E3 is within `B_fail` plus 4 SE, and `B_fail` equals the formula of section 2.4 rule 3 |
| T40 | unit | Bayesian stopping rule | A simulation of the stopping rule of 9.2 (synchronous looks every 1,000 hands per tester within a class, round-robin allocation) under `mu_c = 0` and `mu_c = 15` bb/100 reports `P(declare win)` and expected hands; it matches `tests/ref_stopping.py`, a separately written brute-force numpy simulator of about 30 lines that shares no code with the production function, within 4 Monte Carlo SE; `P(declare win)` at `mu_c = 0` must be at most 0.10 (TBD-spike), otherwise the threshold of 9.2 must be raised before the protocol is registered |
| T41 | stub | `spot_marginal` and the held-out marginals | With a fake agent: exactly `n` LLM calls per spot (one per draw `j`); the schedule reproduces the golden `spot_id = "h3-000412"`, `n = 4`: `k_j = 3, 39, 71, 99` and decode seeds 8174073027661673038, 3968394572595915437, 4143493123288440126, 875282023271705538; `pi_1hot` is unbiased within 4 SE on a `k`-dependent fake agent; `pi_smooth` equals the exact marginal for a `k`-independent fake agent; G2 uses `m_bar` over `n_think` calls in both modes; a stated 0% is floored at 0.005; LLM calls per `(node, combo)` equal `n_marg` (4 or 8), never the product |
| T42 | unit | Data flow and indexing | `adjusted_results` returns a dict keyed by `hand_id`; `pair_values` omits a pair with a missing leg; `gs_run` on a dict missing one deal index evaluates no look past it and evaluates it once the index is supplied; `paired_diff(mode="anchor")` uses only deal indices present in both inputs; `estimate_duplicate(pairs, adj)` equals the manual computation; `estimate_cv` equals `adjusted_results` with a hand-level SE and refuses pair data |
| T43 | unit | `gate_ok` and `q` omission | Set freezing rejects a spot with `gate_ok = false`; E3 accepts a degraded `q`, flags it and reports `q_gate_ok_share`; on toy A a random 20% omission of `c_t` with a rule depending only on the decision (a draw-keyed flag) leaves E3 unbiased within 4 SE, while an omission rule that depends on later play (hand length) is detected as biased and rejected; `fill_shadow_q` selects hands only by the order `H64("shadow\|" + hand_id)` |
| T44 | unit | Gate configuration and anchor seeds | `choose_gate_config` returns the first of (200bb `m1`, 100bb `m1`, 100bb `m1r`) whose `budget_plan` status is not `infeasible` and records depth and menu; the G5 cache key `(incumbent_hash, anchor_id, anchor_version_hash, depth, menu)` is invalidated by a change in any component; `g5_seed` reproduces its golden value; candidate and incumbent play the identical frozen deal set against an anchor (CRN) |

### 12.1 Toy fixtures (`tests/toys.py`)

All values below were computed by exact enumeration (rational arithmetic) when this spec was written; the generator reproduces them and the tests compare against them.

**Toy A (`toy_cardtable`)**: hero card `x` uniform on {0, 1, 2}; hero chooses `check` or `bet` with `pi(bet | x) = [1/5, 1/2, 4/5]`; villain is deterministic and absent from the state; the payoff is a table `r(x, a)` in bb: check `[-1, 0, 1]`, bet `[-2, 1, 3]`. Exact values: `q(x, a) = r(x, a)`, `V0 = [-6/5, 1/2, 13/5]`, mean `Vbar = 19/30` (the true value, 0.633). Variances (bb^2): raw `r` 2489/900 = 2.766; `Y` with `c_0` only 7/20 = 0.35; `Y` with the action term only 1087/450 = 2.416; `Y` with both terms: 0; `Y` with the sign of `c_0` flipped (`r - c_0`): 9011/900 = 10.012.

**Toy K (`toy_kuhn`)**: Kuhn poker, deck J < Q < K, ante 1 each; hero is player 1. Payoffs to player 1 in chips: fold +/-1; check-check showdown +/-1; bet-and-call showdown +/-2. Hero policy H1 (off-equilibrium, so action corrections are non-zero): bet probability at the root `[J, Q, K] = [1/2, 1/5, 7/10]`; after check then villain bet, call probability `[0, 1/2, 1]`. Villain plays the alpha = 1/3 equilibrium: facing a bet, call `[0, 1/3, 1]`; after hero checks, bet `[1/3, 0, 1]`. Closed form: hero's value `-1/15`, `V0 = [-1, -11/30, 7/6]`; at the equilibrium itself the value is -1/18 and the action corrections vanish (mixed nodes are indifferent), which is why H1 is used. Variances (chips^2): raw `r` 419/225 = 1.862; `c_0` only 1397/1350 = 1.035; action terms only 1256/675 = 1.861; both 31/30 = 1.033.

**Toy C (`toy_board`)**, for E3c: cards {0, 1, 2, 3}, a 1-chip ante from each player (so the payoffs below are the ante plus the bets: a round-1 fold wins the villain's ante, 1; a round-2 fold wins the ante plus the matched round-1 bet, 2; a showdown wins the ante plus both matched bets, 3). Deal hero `h` and villain `v` uniformly, distinct. Round 1 (before the board): hero bets 1 (no choice); villain calls iff `v >= 2`, otherwise folds and hero wins 1 (cards hidden). If called, the board `b` is uniform on the two remaining cards. Round 2: hero bets 1 again; villain calls iff `(v + b) mod 4 >= 2`, otherwise folds and hero wins 2 (cards hidden). If called: showdown, hero strength `(h + b) mod 4` against villain strength `(v + b) mod 4` (distinct because `h != v`), higher wins +/-3. Oracle value `V_s(h, c; hist)` = expected payoff over `v` uniform on `{2, 3} minus {h, c}` (hero-side information: villain called round 1); it is undefined when that set is empty, that is when `{h, c} = {2, 3}`, and **undefined terms are dropped from the mean** (they never occur when `U` excludes villain's cards). Exact values (rational enumeration, re-run 2026-10-17): true mean 1/2; `sd(r)` = 1.871; E3c with `U` excluding `{h, v}` is zero-mean and gives `sd(Y)` = 0.963; E3c with the hero-unseen mean (`U` = all cards but `h`, undefined terms dropped) has `E[c_s] = 5/24 = 0.208` (zero-filling the undefined terms instead gives 2/9 = 0.222); E3c with `U` excluding villain's cards applied only where villain's cards are revealed (showdown) has `E[c_s 1{showdown}] = 35/96 = 0.365`. (Here `E[Y]` is 0.5 + the bias.)

**Toy T (`toy_river`)**, for T9: the tree and numbers in the T9 row (equilibrium bet of air 1/4: IP indifference `-15 n + 15 (1 - n) = -5` gives `n = 2/3 = 1 / (1 + 2p)`, so `p = 1/4`; nuts bet EV `5 + 10 c = 10` at `c = 1/2`).

## 13. Open questions

1. The GTO Wizard AIVAT figure is a standard error (`PLAN.md` section 7 gives half-width +/-6-8 for SD 3-4 at 5k hands). Two public statements disagree: the researcher-api-client README says the benchmark's AIVAT cuts the standard deviation by "almost 10x", while the arXiv 2603.23660 abstract (fetched 2026-10-17) says AIVAT gives equivalent statistical significance with ten times fewer hands, a variance reduction of 10 and an SD reduction of about 3.2 (`sqrt(10)`), which matches the plan's VR3 (RAW / 3). This spec follows the abstract's reading and keeps the working GTOW sigma at 2.5 (range 2.1 to 2.8) in section 5; 2.8 is the pessimistic planning value. Still open: whether the abstract's +/-4.1 on the Slumbot result is a 95% interval or a standard error, and its hand count (full paper and `researcher.gtowizard.com/docs` not read).
2. Does the final Slumbot response carry a variance-reduced baseline value? `sample_api.py` reads only `winnings`; `solverbot_mvp.md`'s live probe of 2026-10-16 observed `bot_hole_cards` in the final response (so E1 on Slumbot is possible) and no baseline field. Confirm on real raw responses in Stage 0b.
3. Does the Slumbot server balance `client_pos`? Unknown; the stratified mean handles any imbalance.
4. Achievable `sigma_delta_hand` for head-to-head CRN pairs of similar LoRA refreshes, and the divergence probability `d` (including the oracle-noise floor `d0`): the feasibility of the 1 bb/100 margin depends on it (section 6.3). Measure in Stage 0b/1.
5. Decisions for the owner: (a) the plan fixes non-inferiority at a 95% lower bound above -1 bb/100. Section 6.3 shows that margin is infeasible unless `sigma_delta_hand` is about 1.57 or lower. May a larger margin (1.5 or 2.0) be used with a recorded sign-off? (b) are the cumulative budgets `m_cum = 3.0` and `ev_cum = 1.5` bb/100 and the default informational charge `m_info = 2.0` (section 6.8) acceptable, knowing that with `B_info = 10,000` an informational promotion exceeds `m_cum` for `sigma_delta_hand` above about 2.58 and that the loop then halts for owner review? Alternatives: cap `m_info` (for example at 2.0) or raise `m_cum`. (c) is the admission margin `m_adm` against the SolverBot (reported, not charged to `m_cum`) acceptable? Default until answered: `m = 1.0`, otherwise G3 is informational.
6. (Resolved from source, to confirm on a toy by T10) `compute_mes_ev` after `lock_current_strategy` on every hero node reflects the locks without any solver iteration (`utility.rs`, `base.rs`). `oracle_api.md` 4.8 defines the probe as `OracleClient.probe` (a solve with locks and `values`); the `river_probe` JSON of 8.2 is its logical contract and the table there maps it.
7. Throughput decides the number of probe subgames, the E3/G5 costs and whether any gate configuration is feasible: batched LLM throughput `q_s` (30 calls/s is a guess) and the re-query overhead of 6.7, whether the serving stack passes T31 (determinism) and the oracle passes T31b, and the measured `H` of the committed configuration (formula and reference points in 6.7: 148 and 30.5 hands/hour at one worker for the `m1r`-like menu at 200bb, `m1` itself unmeasured, live 200bb flop solving off by `oracle_api.md` D14). Measure in Stage 0a with the chosen stack; `choose_gate_config` (6.0) then picks the configuration.
8. Is the sum-of-regrets conversion (section 7.1) close enough to the simulated on-policy EV loss in real HUNL (not just the toy)? Calibrate on the candidate-generated `cand_on_policy` set against SolverBot-versus-NoisySolverBot duplicate results over the noise ladder.
9. Margins `eps_ev`, `eps_kl`, `eps_drift`, `Expl_max`, `N_div`, `sigma_floor_hand`, `N_v`, `n_A`, `B_min = 10,000`, `n_requery`, `n_think`, `tau_bias` (derived from `m_ref`), class thresholds, the 15% held-out fraction, the 15..24 regression bucket, the 500-spot floor allocation, the 30%/70% G4 composition, the 50/50 probe sources, the 6 off-menu LBR nodes and set sizes are guesses or design choices until the Stage 1 pilot and the Stage 0b ladder exist; all are in `eval/params.yaml` with their provenance.
10. Whether to implement full AIVAT (imaginary observations over hero's private cards, board-card terms, villain-side corrections via `villain_decisions`) after AIVAT-lite numbers are measured; the paper's MIVAT-only HUNL figure (about 18%) suggests AIVAT-lite may miss the 3x target.
11. Whether the 0.025 one-sided alpha for G3 is the intended reading of "95% lower bound" in the plan (one-sided 0.05 would shift boundaries and lift power at the cost of a looser error rate).
12. Design choices needing owner sign-off: the 3-tester minimum per class, the off-menu LBR fractions {25%, 125%, 200%}, `T_gate` = 48 h, the 30%/70% composition of the regression suite, gating G1/G2 on blind mode and G3 on the shipping Tier B (section 6.0), the default gate configuration order of 6.0 and the rule that a gate below 200bb is a development gate, the binding of `requery` mode for gate claims (4.3), and whether a preflop holdout is wanted at all (if so it splits by `(line_family, hand class)`).
13. Cross-spec items for the consistency pass (re-checked against the sibling specs on 2026-10-17):
    - (a) Resolved: `solverbot_mvp.md` 4.4 `sessions.kind` includes `gtow`.
    - (b) **Closed in v1.3.** The held-out unit is the flop-class `cluster_id` = `ids.flop_class` of `spot_schema_v1.md`; `hand_history_schema.md` `board_cluster_id` is NULL for preflop (no `PF:<line_family>`), and `solverbot_mvp.md`'s `PRE|<line_family>` pseudo-cluster is limited to count reports.
    - (c) **Closed in v1.3.** `hand_history_schema.md` now carries the columns this record uses: `in_support` and `accept` (on `solver_audit_actions`), `fallback_rung`, `failed_decision`, `q_source`, `handle_reuse`, `pi_marginal_source` and the three re-query fields (on `bot_decisions`), `q_gate_ok` = `solver_audit.gate_ok`, `draw_key` = `rng_deal_key`; the action JSON no longer carries `mix` (the stated mix is parsed from the `mix` line of the think block, `faithfulness_checks.md` 2.2), so `pi_mix_pct` comes from `reasoning.stated_mix_json`.
    - (d) **Closed in v1.3.** The draw rule of 4.1 (`u1` hash of `draw_key|canon_prefix[|agent_salt]`, integer `k = (m * 100) >> 53`) is adopted by `hand_history_schema.md` 3.4 (`rng_algo = u1-v1`), `prompt_template_v1.md` 4.11, `action_translation.md` 8.4 (`u_map` is its own stream keyed by `deal_key`) and `solverbot_mvp.md` 2.1; SolverBot, the LLM prompt builder and the scripted bots all accept `agent_salt` in the same position. `tests/golden/determinism.json` is committed by the eval owner in Stage 0a (with the masked `g5` golden).
    - (e) **Closed in v1.3.** `hand_history_schema.md` stores duplicate pairs with the cards staying with the seat and the two players swapping seats (`card_swap`, DR1), and `v_duplicate_pair_results` is `Z_j` (T36).
    - (f) Reduced to a check: `oracle_api.md` already lists the `gate` tier (5.4) and the probe (4.8); confirm that the tier `gate` target is the exploitability of the production solves in 7.4 (re-solve B at half of it) and of the arena `q` that must be `gate_ok`.
    - (g) `solver_audit_actions.ev_bb` is documented as the net convention of `oracle_api.md` 2.4 in bb, and `solver_audit.gate_ok` is stored (the exporter no longer recomputes it). **E3c stays off in v1** (3.5 default); a per-card chance-node hero-EV query is added to `oracle_api.md` only after the spike shows that E3a and E3b leave the SD target unmet.
    - (h) `solverbot_mvp.md` 11.5 `variance.py` minimum version must follow the signatures and definitions of sections 1.1 and 10 here, and `eval/equity.py` must expose the `exact` flag.
    - (i) `solverbot_mvp.md` 11.3 records the Slumbot fixture as `tests/fixtures/slumbot_hands.jsonl` (500 hands), which is the fixture T18 uses (the 200-hand figure of earlier drafts is withdrawn).
    - (j) `solverbot_mvp.md` 11.1 and 11.7 own the throughput formula this spec reuses in 6.7; if they change the `p_flop` or the per-hand constant, 6.7's reference table and T29 must follow.

14. Whether a two-stage decode (the harness inserts the draw after the model has stated its mix) is acceptable: it would make `k`-independence exact, remove the need for the check and for the re-query side calls, and cut the LLM cost of gating by up to 8x. It changes shared decision 5's prompt contract, so it is not assumed (section 4.3).
