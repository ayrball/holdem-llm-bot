# Spec: Explanation Faithfulness Checks

Status: draft v4 for the Stage 0a spec freeze (v3 plus the third review round applied). Date:
2026-10-16. Owner of the code: package `claims` (repo path `data/claims/`, imported by `train/`, `eval/`,
`agent/` and `ui/`; PLAN.md section 8 lists the claim verifier under `data/`); it depends on the leaf package
`features/handeval` for the pure hand evaluator (section 12.2, R17). Every number marked (TBD-spike)
is a guess that the Stage 0a/0b spike must replace; all of them live in `claims/tolerances.yaml` (section
12.4), never in code. This spec is self-contained for the claim grammar, verifier, scoring, leak filter and
override rule; where it depends on a sibling spec it says which section it read and lists every point where the
siblings must change in section 0.1. Related specs: `spot_schema_v1.md` (row fields, integer mix and draw, row
frame, `quantise_mix`), `oracle_api.md` (`SolverResult`), `prompt_template_v1.md` (prompt blocks, `[RNG]`,
decoding), `solverbot_mvp.md` (template library), `eval_variance.md`, `hand_history_schema.md` (owner of every
SQLite table that stores traces, verdicts and overrides; section 12.1 here defines record shapes only).

## 0. Purpose and decisions

An explanation is faithful when every checkable statement in it is true of the real game state, is derivable
from what the model was actually shown (or is explicitly labelled as the model's own estimate), and supports
the action that was really played. Prose that merely sounds plausible is not accepted.

Decisions made here that other specs must honour:

| # | Decision |
|---|---|
| D1 | The think block is exactly five labelled lines (`facts:`, `read:`, `mix (solver\|estimate):`, `draw:`, `claims:`; section 2.2); the only other layout is the four-line `pick` layout of the Tier C display block (section 11), selected by an explicit `layout` argument, never guessed. The last line is `claims: [...]`, a compact JSON list of arrays (section 2.4). Checkable text in the first four lines is wrapped as `{cN\|surface text}`. The same parser serves data-time filtering, evaluation, RL reward and UI chips. The JSON object after `</think>` has exactly the keys `action`, `amount`, `public_summary` (section 2.6); it carries no `mix` and no `claims` field. |
| D2 | Every claim has a `src`: `prompt` (derivable from the prompt text) or `est` (the model's own prediction of a value it cannot see). The verifier decides derivability itself; a wrong `src` is a failure. `est` is not a free pass: only `solver_mix` (penalised by the plan's KL term), class-conditional `equity`, non-printed `range_pct` and `blocker` `removes` may be `est`, and a bad estimate is penalised (section 3 rule 1, section 8). |
| D3 | In blind rows (no `[SOLVER]` block) solver facts can only appear as `est` claims, which are scored against the solver. EV claims are forbidden in blind rows. |
| D4 | **Declared deviation from shared decision 5, pending ratification: a PLAN 4.4 amendment that the plan owner has to accept** (`spot_schema_v1.md` section 7 item 7 and `prompt_template_v1.md` P10 declare the same deviation; the amendment text is the one block in R15 and must be quoted identically in all three specs). Shared decision 5 specifies a continuous draw `u` in [0,1) with the label equal to the inverse CDF of `u` over the solver frequencies. Here the stated mix is **integer percents over every `[LEGAL]` action (zeros included) summing to exactly 100**, produced by exact-decimal largest-remainder rounding of the solver frequencies with ties to the earlier action in `[LEGAL]` order (the single function `quantise_mix` of `spot_schema_v1.md` 6.1, section 4.8 here; this is `labels.actions[].mix_pct`). The draw is an **integer `k` in 0..99** printed as `u=0.kk` (`k/100`). The label action is the first action `i` with `k < cum_pct[i]`. Over `k` in 0..99 each action is selected exactly `mix_pct[i]` times, so the label is **exact over the rounded integer mix** and lies **within less than 1 percentage point per action of the solver frequency** (bound in D4a); it is not exact with respect to the unrounded solver frequencies. The think block, the `[SOLVER]` block, the label and the live check all use the same integers. **Fallback if the amendment is refused:** `mix_res = 1000` (`u=0.xxx`, `k` in 0..999), which cuts the per-action error to below 0.1 point; `mix_res` is a row-level constant and a `prompt_v` bump (`prompt_template_v1.md` P10 allows it), the digit counts of the `u`, `k` and `cum` grammar of 4.2 follow `mix_res`, and nothing else in this spec changes. **Status (cross-spec resolution v1.3):** `spot_schema_v1.md` 7.7, `prompt_template_v1.md` P10 and `hand_history_schema.md` 3.4 quote the R15 block verbatim, and the plan owner ratifies it as a recorded amendment to shared decision 5 before the Stage 0a freeze. Tier C keeps the continuous `u` with a strict `cum > u` rule over `freq_used` (`oracle_api.md` 5.1 `draw_action`); the integer grid is the LLM tiers' rule. |
| D4a | Quantisation bound (tested, A-22): per action `abs(mix_pct/100 - freq) < 0.01` (strictly below one percentage point; the 0.5-point figure in `spot_schema_v1.md` section 7 item 7 is wrong); total variation distance `< 0.01 * floor(n_actions / 2)`. Largest-remainder rounding can give an action with `freq < 0.005` a `mix_pct` of 1, so no frequency threshold is implied. The strict `< 0.01` bound is the only normative number. The figures from the pinned reference generator of A-22 (`quant_ref.py`; they depend on that generator, (TBD-spike)) are: maximum per-action error about 0.008 over 2-6 actions; share of grid draws whose label differs from the label under the exact unrounded CDF about 0.5% / 1.0% / 1.5% / 2.0% / 2.5% for 2 / 3 / 4 / 5 / 6 actions (it grows with the number of actions, so a pooled figure means nothing without the action-count mix); per 100,000 mixes with 2-4 actions, a `freq < 0.005` action gets `mix_pct = 1` about 250 times under Dirichlet(1) and about 1,190 times under Dirichlet(0.3). The printed block and the draw use `mix_pct`; **support for the Tier B check is `SolverResult.in_support` (`freq > 0`, `oracle_api.md` D11), not `mix_pct >= 1`**. |
| D5 | `public_summary` has no first person, no hand-class or draw words, no off-board cards, no rank names except in verified board descriptors (plural and possessive rank words such as `nines` are always rejected; singular counting words such as the `two` of `two checks` are allowed), and only public numbers (section 7.1 L6). A conservative regex filter plus a leak-classifier test enforces it; a failed summary is regenerated, then replaced by a template. Programmatic rows always use the template summary. |
| D6 | `r_faithful` = capped fraction of verified claims with a claim-count floor, a hard-contradiction penalty, and a small weight (section 8). Programmatic only; the LLM judge is never in the reward. |
| D7 | When Tier B replaces the action (an override), or when the played action is not the one the think block's draw selects (`mix_inconsistent`, which is a metric, not an override), the displayed think block **and the displayed `public_summary`** are regenerated programmatically for the played action and marked as regenerated from solver output; the original trace is logged as `original` and still verified (section 11). Tier A has no solver and cannot regenerate: it shows no think block outside coach mode (section 11 rule 8). |
| D8 | The hand-history record must store the `truth_blob`, the raw completion and the override record (section 12.3), so chips and audits can be rebuilt without recomputation. |
| D9 | The wrapper-and-claims-line schema of this spec is named `claims_v2` (`[SPEC]` carries `claims=v2`; `claims_v1` was the prompt spec's JSON-claims-in-the-action-object form, which R2 removes; R19). The dataset row stores `claims_schema_version` and `verifier_version`. |
| D10 | Think-length budget: prose (lines 1-4, wrapper markup counted) <= 300 tokens as in the plan, plus the claims line <= 260 tokens (TBD-spike; raised from 200 to 240 after sizing the canonical example and to 260 when the proxy ratio was made conservative, section 2.2), so total think <= ~560 tokens; with the action JSON (about 60 tokens) a completion is about 620 tokens, i.e. **about 4-8 s per LLM decision at the assumed 80-150 tokens/s (TBD-spike)**, against the 3-5 s the plan derived from a ~300-token think cap, and inside `max_new_tokens` = measured completion cap + 8 (`prompt_template_v1.md` 3.3 and section 6: provisional cap 640, so 648; `tools/measure_tokens.py` writes the measured value to `models/spec_params.json`; the 858 of the prompt spec and the 900 of the earlier draft are both withdrawn, cross-spec resolution v1.3). PLAN section 6 (latency expectation) and section 9 (risk row "cap think length at ~300 tokens") must be amended accordingly (section 0.1). K_max = 10 claims is sized on the average claim (48 characters); a worst-case line does not fit the cap and needs the compact form (section 2.2, A-32). Nothing in this row is measured until A-32 and A-50 have run. |
| D11 | Single machine-readable source: `claims/types.yaml` (type names, `a`/`v` schemas, surface regex, derivability rule, tolerance key, reasoning flag), `claims/codes.py` (every code of 5.4 with its level, status, `hard_if_prompt`, `hard_if_est` and reject flags; section 8.1 reads the flags from it and never re-lists them), `claims/lexicon_v1.yaml` and `claims/tolerances.yaml`. The JSON schema and the generated copies of the tables of sections 4.1, 5.4 and 12.4 are produced from them (A-03). |
| D12 | The verifier needs the whole game state. `truth_blob` carries a `game` section (section 5.3) copied from the engine when the spot is created; `verify_trace` is pure and reads nothing else. All card strings of the blob, the claims and the wrappers are in the **row frame** of the prompt (section 5.3). |
| D13 | **Action ids are the oracle tokens and the prompt ids**: `fold`, `check`, `call`, `bet:<to>`, `raise:<to>`, `allin:<to>` (`oracle_api.md` `ActionInfo.token`, `prompt_template_v1.md` 4.9). The JSON `action` verb is one of `fold check call bet raise allin`. The `[LEGAL]` display form (`bet 825 (66%)`, `allin 19375`) is only a rendering. Think text, claims and the draw line use ids; chips are plain integers with no thousands separators (prompt P8). |
| D14 | Template ownership (cross-spec resolution v1.3): **one generator of stored `think_full` for all tiers**, the programmatic builders of `prompt_template_v1.md` 5.1 to 5.4 (`agent/prompt.py`, `render_completion` in this layout); `tierc_v1` and `tierc_v1_pick` are those builders applied to the played action. The public-summary family is the one of `prompt_template_v1.md` 5.4 (no digits except a board-high rank, size words, two variants) for every tier. `solverbot_mvp.md` section 8 (`tpl_v1`, `render_public`) is demoted to an optional UI expansion rendered from the same facts: never stored as `think_full`, never in training. This spec fixes the interface and the acceptance tests (section 12.5). |
| D15 | Two parsers, one grammar. The **strict** parser (data generation, training rows, evaluation, RL reward, UI chips) requires the byte-canonical action object of 2.6. The **lenient** parser (live action extraction at play time only) accepts any whitespace and key order, rejects duplicate keys and a wrong key set, and requires typed values; a non-canonical but otherwise legal object sets the live flag `format_noncanonical` and is **not** an `ILLEGAL` override, so a formatting slip never turns the override rate into a formatting metric (section 2.6, section 11). |
| D16 | Ownership. `hand_history_schema.md` owns every SQLite table; this spec defines the record shapes it must store and a column mapping (section 12.1). The pure hand evaluator (categories, hand class, outs, draws, texture, class membership, `pct_half_up`) lives in the leaf package `features/handeval`, which imports nothing from `claims`; `claims` and the prompt builder both import it (section 12.2, R17). Equity, ranges and the oracle result are injected into `build_truth_blob`, never imported. |

### 0.1 Interface reconciliation (superseded sibling rules)

The sibling specs were written in parallel. R-numbers in this spec refer to this table (the validation rules of
`spot_schema_v1.md` are cited by name). For the points below **this spec is normative for the claim
grammar, the think-body layout, the verifier and the override semantics**, and the sibling text had to change at
cross-check. **Status after the cross-spec resolution of 2026-10-17 (v1.3):** R1 to R4, R6, R8, R16, R18, R19 and R20 are adopted by `prompt_template_v1.md`, `spot_schema_v1.md` and `hand_history_schema.md` (the sibling-text column below is the historical request; items that remain open are the missing `features.md` of R17 and the agent/tiers spec). Where this spec adopted a sibling rule it says so, and says **truthfully** whether the sibling text
already matches (a row with sibling text `none` was compared line by line with the sibling).

| # | Item | Normative here | Sibling text to change |
|---|---|---|---|
| R1 | Think layout | Five lines, wrappers and a `claims:` line (2.2). The characters `{`, `}` and `\|` occur only inside wrappers and the claims line; `<` and `>` occur nowhere in the think body. | `prompt_template_v1.md` P3, 3.2 rule 2 ("no `<>{}`": `{`, `}` and `\|` become legal inside wrappers), 5.1 (four lines), T08; `spot_schema_v1.md` section 12 (`reasoning.think`, four-line layout); `solverbot_mvp.md` 8.5/8.7 (wrapper syntax). |
| R2 | JSON object | `{action, amount, public_summary}` in that order, canonical dump, `amount` `null` for fold/check/call (adopted from the prompt spec). No `mix`, no `claims` in the JSON; the claims live in the think body. | `prompt_template_v1.md` P3, 4.1 (system message wording), 5.2, 5.3, T06, T11. |
| R3 | Claim count | 0..K_max = 10 claims in the think body (an empty list `[]` is schema-valid and yields `P_NO_MIX` and `P_NO_CHOSEN`, 2.3 rule 5; the prompt spec's "3 to 10" moves here). The only required claims are one `solver_mix` and one `chosen_action` (one `solver_mix` in the `pick` layout). | `prompt_template_v1.md` 5.2/5.3 (mandatory `card`/`game_fact` claims and the `claims` key). |
| R4 | `mix` and `draw` text | Adopted verbatim from the prompt spec (`prompt_template_v1.md` 4.12 `DRAW` regex and 5.1): ids, integers without `%`, every `[LEGAL]` action in order including zeros, `draw: u=0.61 k=61; cum: check 45, bet:825 100, allin:19375 100; pick bet:825 (first cum above 61)`. The only difference is the wrapper `{cN\|...}` around the text after the label (R1). | none beyond R1. |
| R5 | `opponent_stat` | Reserved in v1: the verifier supports it against the printed stat names (`vpip`, `pfr`, `f2cbet`; 4.1) so Stage 4 needs no verifier change, but templates and SFT rows never emit it. | `prompt_template_v1.md` T11/T13 ("a test failure") become "never emitted by v1 templates; verifier-supported". |
| R6 | EV convention and decimals | `SolverView.ev_bb` is the number printed in `[SOLVER]`, which is **`ev_gross_bb`** (from the node, fold = 0; `oracle_api.md` D8, cross-spec resolution v1.3), **printed with two decimals** (`ev_decimals = 2`, 12.4): the solver tolerance (about 0.04 bb) is below a one-decimal grid, so a one-decimal `[SOLVER]` could not support exact `value` claims or the `delta` of S1 (`3.6` and `3.6` hide the 0.03). `SolverView.ev_convention` is frozen to `'from_node'`; `ev_net_bb` (fold = -baseline) is never printed, and `delta` claims are convention-invariant. | **Adopted in `prompt_template_v1.md` 4.10 (v1.3):** its `SOLVER` regex is `ev=-?\d+\.\d\d` and every worked example prints two decimals. |
| R7 | `pot_odds` | Required equity with the refund rule (4.6 item 6). It is the same formula as `prompt_template_v1.md` 4.6 (`pm = pot - (t_opp - t_hero - to_call)`, read line by line); it differs from `round(100*to_call/(pot+to_call))` only when hero cannot cover the bet, which never happens with the v1 equal-stack reset. | none. |
| R8 | Support | `SolverResult.in_support` (`freq > 0`, `oracle_api.md` D11) and `SolverResult.veto_threshold_bb`. | `spot_schema_v1.md` `in_support` must be `freq > 0`, not `mix_pct >= 1`; `labels` note "0.5 percentage points" becomes "< 1 point". |
| R9 | Tier B on `mix_inconsistent` | Not an override (shared decision 6 replaces only unsupported or EV-losing actions). The LLM action is played; the display is regenerated (section 11). | `prompt_template_v1.md` section 8 row "Action differs from `pick(stated mix, k)`" (currently: fall back to the solver action). |
| R10 | Row frame | Truth, claims and wrappers are in the row frame; `canon.perm` is stored in the blob; `to_chips` remaps cards for display (5.3, 10). | `hand_history_schema.md` must store `canon.perm` per decision (inside the stored truth blob, R16). |
| R11 | Latency and think cap | D10. | PLAN section 6 (latency), section 9 (think-length risk row), section 4.4 (output format paragraph). |
| R12 | Texture words | `rainbow`, `two-tone`, `three-flush`, `four-flush`, `monotone` are exactly the `suits` classification of `prompt_template_v1.md` 4.6 (exclusive by construction, 4.4), including the `four-flush` word that the prompt spec asked this spec to add; `connected`, `dry`, `wet` as in `solverbot_mvp.md` 8.6 (adopted). | none (the prompt spec's own cross-check note 5 is satisfied here; a test imports its `suits` function, A-06g). |
| R13 | `public_summary` size | At most 30 words and **200** characters. This spec lowers the prompt spec's 240-character limit. | `prompt_template_v1.md` 4.8 field table (`public_summary` row), its JSON schema, its leak-filter rule `L7` and its cross-check item 7: 240 becomes 200. |
| R14 | Live reveal in duplicate mode | Shared decision 8 holds everything until the pair completes, so in a duplicate session the live channel carries **nothing from the model** (neither `public_summary` nor chips) until the pair is complete; this is also what `hand_history_schema.md` section 9 (`duplicate_hold`) already does. Optional, **needs plan-owner confirmation under PLAN decision 7**: config `duplicate.live_summary = template` serves the template summary `render_public` (a pure function of public state and action, identical across hero hands, A-25b) as live text; the default is `none`. In non-duplicate sessions `public_summary` is the only live text (section 10). | none for `none`; for `template` the UI spec adds the template-summary path. |
| R15 | PLAN amendment list | Items needing a PLAN text change: D4 (integer draw), D10 / R11 (latency, think cap), the claim vocabulary with `opponent_stat` reserved in v1 (section 4.4), the summary word and character limits. **PLAN 4.4 amendment text for D4 (canonical; `spot_schema_v1.md` section 7 item 7 and `prompt_template_v1.md` P10 quote it verbatim):** "Mixing is exact over the rounded integer mix. The prompt carries an integer draw k in 0..99, printed as u=0.kk. The stated mix is integer percents over every legal action, summing to 100, from exact-decimal largest-remainder rounding of the solver frequencies. The label, and the Tier B replacement action, is the first action i with k < cum_pct[i]; over k in 0..99 each action is selected exactly mix_pct[i] times, so the label differs from the solver frequency by less than 1 percentage point per action. Fallback if this amendment is refused: mix_res = 1000 (u=0.kkk, k in 0..999), error below 0.1 point." | PLAN.md owner (the session folding the review amendments). |
| R16 | Trace storage tables | **`hand_history_schema.md` owns all tables.** Section 12.1 here defines `TraceRecord`, `VerifyRecord`, `OverrideRecord` and `AuditLabel` and maps each field onto `reasoning`, `claim_checks`, `decision_payloads` and the `v_ui_*` views. | `hand_history_schema.md` 4 and 5.2: `claim_checks.claim_type` gains the 14 types plus `dangling` and `overflow`; `verdict` gains `est`, `est_unscored`; `claim_checks` gains `src`, `code`, `band`, `err`, `tol_json`; `reasoning.override_reason` becomes `ILLEGAL`, `OUT_OF_SUPPORT`, `EV_LOSS` (Tier B `ILLEGAL` is an override; `fallback_*` remains for Tier A and for a missing `SolverResult`); `reasoning` gains `claims_schema_version`, `verdict_id`, `r_faithful`, `live_flags`, `template_id`, `display_mode`, `prompt_hash_display`, `blob_hash`; `n_verified` / `n_contradicted` are recomputed per 8.1; `decision_payloads` gains `truth_blob_zstd`; the reveal endpoint reads only `v_ui_*` views (new `v_ui_faith`, gated like `v_reasoning_visible`; PT-17 must keep passing). |
| R17 | Module ownership | The evaluator of 4.3-4.7 lives in leaf package `features/handeval` (D16, 12.2); `features/` (equity, range tracker, board texture) is the single owner of equity and ranges (PLAN section 8) and no `features/` spec exists yet. | A features spec (`docs/specs/features.md`) is an open dependency (14.4): it must adopt the `RangeState` and `EquityService` interfaces of 12.2 and import `handeval` for texture and class membership. |
| R18 | Equity method | The equity printed in `[FEATURES]` and `truth_blob.equity_vs_range` come from **one computation of one `EquityService` method per `prompt_v`** (same method, seed, sample count; 5.3): exact enumeration by default; only if the spike shows exact flop enumeration over 200 ms at p95, the same fixed-seed `mc_N` for training rows and live prompts together (a `prompt_v` bump). The oracle's sampled 169-class equity table is solver-internal and never feeds `[FEATURES]` or claims. | **Adopted in `prompt_template_v1.md` 4.7 (v1.3):** it states the method and stores `equity_method`, `equity_seed`, `equity_samples` in `PromptInputs.features` and the truth blob. |
| R19 | Claim schema id | `claims_v2` (D9). | `prompt_template_v1.md` section 13 item 11 (resolved: the wrapper schema is `v2`); `[SPEC]` examples, T14 and `spot_schema_v1.md` regex tests print `claims=v2`. |
| R20 | `quantise_mix` | One function owns the integer mix: `quantise_mix` of `spot_schema_v1.md` 6.1, used by the dataset builder, the prompt builder and `solver_view` (4.8). | `spot_schema_v1.md` 6.1: export the function and the float-input rule of 4.8; `prompt_template_v1.md` imports it. |
| R21 | Action parsing | Strict parser for data, eval and reward; lenient parser for live play with the flag `format_noncanonical` (D15, 2.6). | `prompt_template_v1.md` 5.2 (canonical dump stays the training format), `hand_history_schema.md` `parse_status` semantics (`unparseable` means the lenient parse failed). |

## 1. Where the verifier runs

| Site | Input | Action on failure |
|---|---|---|
| A. Data generation (programmatic templates) | template output + `truth_blob` | A failure is a template bug: the build fails (test A-20). |
| B. Data generation (teacher rationales, HF trace audit) | teacher text + claims | Reject; up to 2 regenerations; log pass rate per claim type. |
| C. Evaluation of a model version | model completions on held-out sets | Report claim pass rate, contradiction rate, uncovered rate, est accuracy per version (section 13). |
| D. RL reward (Stage 2) | sample completion + cached `truth_blob` | `r_faithful` term (section 8). |
| E. UI after-hand reveal | logged completion + logged `truth_blob` | Chips (section 10). |
| F. Tier B play time (critical path) | LLM completion | No claim verification. Only cheap checks run live, in this order, all regex or arithmetic, <= 5 ms total (TBD-spike; a latency metric, never a behaviour switch): (1) action parse with the **lenient** parser (2.6) and legality: `ILLEGAL` iff the lenient parse fails, or the action id is not in `G.legal`, or the solver result has no entry for the id; a non-canonical but legal object only sets the live flag `format_noncanonical`; (2) solver check from `SolverView` (`OUT_OF_SUPPORT`, `EV_LOSS`); (3) stated-mix consistency, a **metric** (section 11), decided by grammar and arithmetic only: the completion is capped at 2,000 characters for this check, the `mix` and `draw` lines are matched with the anchored linear-time surface regexes of 4.2, and `k` is the `[RNG]` draw parsed from the prompt (the only `u`). If either surface fails its regex, the stated ids are not exactly the legal ids in `[LEGAL]` order, or the stated mix does not sum to 100, the check is skipped and `live_mix_unparsed` is logged. Otherwise `mix_inconsistent` is logged iff any of: the JSON action id differs from `inverse_cdf(k, stated mix)`; the `u` digits or the `k` of the draw surface differ from the `[RNG]` `k`; the `cum` list of the draw surface differs from the running sums of the stated mix; the `pick` id of the draw surface differs from `inverse_cdf(k, stated mix)`. The check needs no truth blob and also runs for Tier A; (4) `public_summary` leak filter (regex rules L0-L8 of section 7) and consistency rule L9; on failure the summary is replaced by the template summary (this does not change the action). Claims are verified after the hand. |

Latency budget (TBD-spike; every figure is measured by the nightly test A-50 and the limits live in
`tolerances.yaml`): verifying one trace with a precomputed `truth_blob` <= 20 ms p95; the live checks of row F
<= 5 ms; building a `truth_blob` live for a played hand reuses the `features/` outputs already computed for the
prompt, so it adds <= 100 ms beyond the plan's equity (<= 200 ms) and range update (<= 100 ms) budgets;
`to_chips` for one hand of 8 decisions <= 500 ms. A slow check raises the alarm metric `live_check_slow` and
never changes what the check decides.

## 2. Trace wire format

### 2.1 Chat template facts

Read verbatim on 2026-10-16 from `https://huggingface.co/Qwen/Qwen3.5-4B/raw/main/chat_template.jinja`
(fetched with curl; the assistant-turn block, the tail with `add_generation_prompt` and the
`reasoning_content` handling were read line by line; the second review round re-checked these facts against the
same file):

1. With `add_generation_prompt`, the template appends `<|im_start|>assistant\n` and then `<think>\n`, unless
   `enable_thinking is defined and enable_thinking is false`, in which case it appends
   `<think>\n\n</think>\n\n` (an empty block). If `enable_thinking` is undefined, the HF template turns thinking
   on, and the Qwen3.5-4B model README (read in `prompt_template_v1.md` section 1) also says thinking is the
   default; a secondary source (the Unsloth documentation, relayed through a summarising fetch and not read as a
   primary source here) is reported to say the opposite for llama-server. The two disagree, so the unset
   default is **never relied upon**.
2. For an assistant message after the last user query, the template renders `<think>\n` +
   `reasoning_content|trim` + `\n</think>\n\n` + `content`. If `message.reasoning_content` is a string it is
   used; otherwise, if `content` contains `</think>`, the template splits it
   (`content.split('</think>')[0].rstrip('\n').split('<think>')[-1].lstrip('\n')`, and
   `content.split('</think>')[-1].lstrip('\n')`). Earlier assistant turns render without a think block.
3. Consequences for this spec:
   - A model completion starts inside the think block. The completion text is
     `<think_body>\n</think>\n\n<json>`. The parser normalises `\r\n` to `\n`, requires exactly one
     `</think>` and zero `<think>` (else `P_BAD_FRAME`), and splits on the first `</think>`.
   - `think_body` = the text before `</think>` with exactly one trailing `\n` removed. Because the template
     applies `|trim` to `reasoning_content`, a think body must have **no leading or trailing whitespace**
     (otherwise render/parse is not an identity: data-time rejection `P_WS`; at evaluation time the parser
     simply trims and sets the flag).
   - Training rows are single-turn: `[system, user(prompt), assistant(reasoning_content=think_body,
     content=json)]` rendered by `apply_chat_template(..., enable_thinking=True)`. **`enable_thinking=True` is
     passed explicitly in training, rollouts, serving and tests** (`prompt_template_v1.md` P2; PLAN 4.4 rule 5).
     Verifier code never sees the template markers.
   - `enable_thinking=False` is never used in production. A-01 renders the unset and the `False` forms only to
     document the template: `False` produces an empty think block, the model completion then has no think body
     and the parser returns `NO_THINK`, which scores 0.
4. Stage 0a task T-tpl: commit the template verbatim as `tests/fixtures/qwen35_chat_template.jinja` with its
   sha256, and generate golden renderings from it (A-01 compares against the golden files with `jinja2`; no
   tokenizer is needed for text rendering). A-01 also fails when that sha256 differs from the template hash
   pinned in `models/spec_params.json` (`prompt_template_v1.md` 3.2 rule 6, which also pins the tokenizer commit
   and the `transformers` version).

### 2.2 Layout (canonical example, scenario S1, table mode)

The example below is a test fixture (A-31 extracts it from this file, parses it and requires zero FAIL,
UNVERIFIABLE and UNCOVERED). The claims line uses the compact array form of section 2.4. Cards are written in
the plan's example suit frame; a real prompt uses the row frame (section 5.3).

```trace-example-table
facts: hero {c1|Ah Qd}; board {c2|Ks 9h 4c Ts}; {c3|pot 1250}; {c4|SPR 15.5}; {c5|villain called a 75% flop bet}.
read: {c6|ace-high, no pair, a gutshot}; {c7|4 outs to a straight}; vs villain's range {c8|equity 29%}.
mix (solver): {c9|check 45, bet:825 55, allin:19375 0}
draw: {c10|u=0.61 k=61; cum: check 45, bet:825 100, allin:19375 100; pick bet:825 (first cum above 61)}
claims: [["c1","card","AhQd"],["c2","card","Ks9h4cTs",{"p":"board"}],["c3","game_fact",1250,{"p":"pot"}],["c4","spr",15.5],["c5","game_fact",null,{"p":"street_action","who":"villain","action":"call","street":"flop","pct":75}],["c6","hand_class",null,{"made":"no_pair","high":"A","draws":["gutshot"]}],["c7","outs",4,{"target":"straight"}],["c8","equity",0.29],["c9","solver_mix",{"check":45,"bet:825":55,"allin:19375":0}],["c10","chosen_action",null,{"u":61,"action":"bet:825"}]]
```

followed by the frame and the action object (canonical dump, section 2.6):

```
</think>

{"action":"bet","amount":825,"public_summary":"Second barrel on the turn after the flop bet was called; a K-high two-tone board favours the preflop raiser."}
```

Blind-mode variant (same state, `[SOLVER]` hidden): the `mix` label becomes `mix (estimate):` and claim 9 gets
`src: est` (the null in position `a` normalises to `{}`). Nothing else changes; no EV claim is allowed.

```trace-example-blind
facts: hero {c1|Ah Qd}; board {c2|Ks 9h 4c Ts}; {c3|pot 1250}; {c4|SPR 15.5}; {c5|villain called a 75% flop bet}.
read: {c6|ace-high, no pair, a gutshot}; {c7|4 outs to a straight}; vs villain's range {c8|equity 29%}.
mix (estimate): {c9|check 45, bet:825 55, allin:19375 0}
draw: {c10|u=0.61 k=61; cum: check 45, bet:825 100, allin:19375 100; pick bet:825 (first cum above 61)}
claims: [["c1","card","AhQd"],["c2","card","Ks9h4cTs",{"p":"board"}],["c3","game_fact",1250,{"p":"pot"}],["c4","spr",15.5],["c5","game_fact",null,{"p":"street_action","who":"villain","action":"call","street":"flop","pct":75}],["c6","hand_class",null,{"made":"no_pair","high":"A","draws":["gutshot"]}],["c7","outs",4,{"target":"straight"}],["c8","equity",0.29],["c9","solver_mix",{"check":45,"bet:825":55,"allin:19375":0},null,"est"],["c10","chosen_action",null,{"u":61,"action":"bet:825"}]]
```

Sizes (counted on the fixture by `tests/claims/ref/sizes.py`): the claims line is 479 characters including its
label (490 in the blind variant); the four prose lines are 376 characters including labels, wrapper markup and
the three newlines. The proxy ratios are (TBD-spike) **2.5 characters per token for prose and 2.0 for the claims
line**: a conservative figure, because Qwen tokenises digits one per token (`prompt_template_v1.md` section 1)
and the claims line is dense in digits and punctuation (v3 assumed 2.3-2.8 characters per token). That gives
about 150 prose tokens and 240 / 245 claims tokens for the table / blind fixtures, inside the caps of 300 and
260 (D10) with about 6% headroom on the claims line. Test A-32 measures the real counts with the pinned
tokenizer and rewrites the ratios and caps from the measurement. **Average case versus worst case (TBD-spike):**
a typical 10-claim line is about 480 characters (about 48 characters per claim), but the fixture's claims range
from 17 to 102 characters. The worst-case fixture of A-32 (a river spot facing a bet whose stated mix has five
actions, a stress value above the four-action maximum of the v1 menu (TBD-spike), a `hand_class` with two draws
and an `absent` item, one `blocker` with `removes`, 10 claims) is 662 characters by the reference script, about
330 tokens at 2.0, and exceeds the cap. Whether such lines are allowed is decided by
A-32; the fallbacks, applied by the template library, are the compact form (drop `high` and `target` from
`a` when the surface determines them, section 2.4) and a lower claim count for such spots, because a line over
the cap is `THINK_TOO_LONG` and a data-time rejection.

Scenario S1 (used by all examples): 200bb, blinds 50/100. Hero is SB/BTN with Ah Qd and is in position
postflop. Preflop hero raises to 250, villain (BB) calls (pot 500). Flop Ks 9h 4c: villain checks, hero bets
375 (75% of 500), villain calls (pot 1,250; stacks 19,375 each). Turn Ts: villain checks. `[LEGAL]`:
`check | bet 825 (66%) | allin 19375`. `[SOLVER]` (table mode; the block layout of `prompt_template_v1.md` 4.10 with the
two-decimal EVs that R6 requires): `check freq=45 ev=3.61 | bet:825 freq=55 ev=3.64 | allin:19375 freq=0
ev=-11.37` (from-node convention; illustrative, R6).
`[RNG]` `u=0.61`. `[FEATURES]` `equity=29` (truth 0.288). `[RANGES]` villain `straight+=6 set_trips=4 two_pair=12
overpair=0 top_pair=12 mid_pair=39 weak_pair=6 draw=16 air=5`. Chip check: hero committed 250 + 375 = 625,
20,000 - 625 = 19,375, pot = 2 x 625 = 1,250, 825 / 1,250 = 66%, 375 / 500 = 75%. In the row frame the same
spot reads hero `Ad Qs`, board `Kc 9d 4h Tc` (permutation `hsdc`, `spot_schema_v1.md` golden vector G3); A-43
runs both frames.

### 2.3 Wrapper and layout rules

1. Wrapper syntax is `{cN|surface}` with the id pattern `c[1-9][0-9]{0,2}`. Ids are unique and contiguous
   (`c1, c2, ...`), in increasing order of appearance (else `P_ID_ORDER` / `P_DUP_ID`). Wrappers occur only in
   lines 1-4, do not nest (`P_NESTED`) and do not span a newline (`P_NEWLINE`).
2. The characters `{`, `}` and `|` occur only as wrapper delimiters in lines 1-4 and inside the claims line;
   `<` and `>` occur nowhere in the think body (the draw line is written with words, as in the prompt spec).
   Any other occurrence is `P_STRAY_BRACE`. Templates are tested for this (A-20).
3. Every wrapper id must have exactly one entry in the claims list (else `U_DANGLING`), and every claim must
   have a wrapper (else it is an orphan: flag `U_ORPHAN`, ignored for scoring, rejected at data time).
4. **Layout (normative).** `parse_completion(text, layout='full')` takes the layout explicitly; `layout` is
   stored in `ParsedTrace` and never guessed from the text. The `full` think body is exactly five lines, in this
   order, each label at column 0 followed by one space and non-empty content:

   | Line | Label | Content |
   |---|---|---|
   | 1 | `facts:` | wrapped facts from `[GAME]`, `[CARDS]`, `[HISTORY]` |
   | 2 | `read:` | wrapped reading of `[FEATURES]`, `[RANGES]` (and, table rows, `[SOLVER]`) plus connective prose |
   | 3 | `mix (solver):` when the prompt has a `[SOLVER]` block, else `mix (estimate):` | one `solver_mix` wrapper |
   | 4 | `draw:` | one `chosen_action` wrapper |
   | 5 | `claims:` | the claims JSON, last line |

   The `pick` layout (Tier C display block for a played action that the draw does not select, section 11) has
   four lines: `facts:`, `read:`, `mix (solver):`, `claims:`; it has no `draw:` line and no `chosen_action`
   claim, and it exists only as a regenerated display block, never as model output.

   A wrong, missing, repeated or reordered label, an empty line or a surplus line is `P_LAYOUT` (a flag; the
   claims are still verified). **Fallback parsing when the layout is violated:** the claims line is the last line
   if it starts with `claims: `; no such last line is `P_NO_CLAIMS_LINE`; a second line starting with `claims:` is
   `P_MULTI_CLAIMS_LINE`; invalid JSON or schema violation is `P_CLAIMS_JSON` (these three short-circuit the
   score, section 8.1). Every other line is a content line, taken by index: a label is stripped from a content
   line only if the line starts with the expected label of its position, otherwise the whole line, label
   included, is content for the wrappers and for `scan_text` (so a mislabelled line is still coverage-scanned),
   and `P_LAYOUT` is set. A content-line count other than the layout's also sets `P_LAYOUT`; surplus lines are
   scanned like any other content line.
5. Required claims, counted over **all parsed claims, including those beyond K_max**: exactly one `solver_mix`
   and, in the `full` layout, exactly one `chosen_action` (`P_NO_MIX`, `P_NO_CHOSEN`; both hard; the `pick`
   layout needs the `solver_mix` only). K_max = 10 (TBD-spike). The claims line parser accepts at most 64 claims
   (more is `P_CLAIMS_JSON`); `[]` is valid JSON with zero claims, so `claims: []` is schema-valid and yields
   `P_NO_MIX` and `P_NO_CHOSEN` (and a `U_DANGLING` per wrapper); more than K_max claims is `P_K_MAX`, and for
   `score()` only the first K_max claims are verified and scored and every extra claim counts as UNVERIFIABLE of
   type `overflow` (section 8.1); an extra claim is never verified, so a `solver_mix` beyond position K_max is
   present for the flag count but unusable for the dependency rule of 5.1 step 4. The JSON-schema id pattern is
   `^c[1-9][0-9]{0,2}$`; K_max is enforced only through `P_K_MAX` and the overflow rule.
6. **Coverage rule.** `scan_text` = for lines 1-4, the text after the label with every wrapper replaced by one
   space, lines joined by `\n`. The coverage scan (section 2.5) runs on `scan_text` only, never on the labels
   and never on the claims line. Each match is an `UNCOVERED` token with an offset in `scan_text`. This closes
   the empty-prose loophole: a statement that is not wrapped cannot hide.
7. Think-body text is ASCII only (`P_NON_ASCII`).
8. Hedge rule for `est` claims: the *sentence* containing an `est` wrapper (the text between the previous and
   the next `.` followed by a space or end, `;` or newline) must contain a hedge word from
   `{estimate, estimated, about, roughly, likely, guess}`, or the line label must be `mix (estimate):` (the
   label counts as the hedge for the `solver_mix` claim); otherwise `F_NO_HEDGE` (claim level, FAIL, soft).
9. Chips and counts in surfaces and in the claims line are plain integers with no thousands separators (D13).
   A comma-grouped number inside a surface is `U_UNKNOWN_TERM`; outside wrappers the coverage normaliser still
   reads `1,250` as one number so it cannot hide.

### 2.4 Claim object

Wire form (what the model writes on the claims line): a JSON list of arrays
`[id, t, v, a, src]` with trailing elements omitted when they are the default (`a = {}`, `src = "prompt"`).
`v` may be `null` when the type has no value; a `null` in position `a` normalises to `{}`; position 5, when
present, must be `"prompt"` or `"est"`. The parser normalises each array to the **normalised object** used
everywhere else in this spec (tables, tests, `ClaimResultRecord` and `claim_checks` rows):

```json
{"id": "c8", "t": "equity", "src": "prompt", "a": {"hand": "hero", "vs": "range"}, "v": 0.29}
```

| Field | Rule |
|---|---|
| `id` | `c` + integer, matches a wrapper. |
| `t` | One of the 14 types of section 4.1. |
| `src` | `prompt` or `est`. Omitted means `prompt`. |
| `a` | Type arguments. Omitted fields take the defaults in table 4.1. |
| `v` | The claimed value in canonical units: **fractions in [0,1] for probabilities and shares** (`equity`, `range_pct`, `opponent_stat`, `pot_odds`, `blocker.removes`), **integer percents for mixes and for the argument `a.pct` of `street_action`**, chips as integers, bb for EV (two decimals), integers for counts, card strings for cards, an array of two integers for `blinds`. Required for `card`, `game_fact` (except `street_action`), `outs`, `equity`, `pot_odds`, `spr`, `range_pct`, `solver_mix`, `solver_ev`, `opponent_stat`; `null` for `hand_class`, `blocker`, `combo`, `chosen_action`, `game_fact/street_action`. |

**Binding rule (surface is authoritative).** Each type has a `surface_re` (section 4.2). The wrapper text is
parsed into `surface_fields`. For every key that appears in both `surface_fields` and the claim (`v` or `a`)
the values must be equal, else `F_BINDING`. Keys needed for verification that are in neither the claim nor
the surface are `U_BAD_ARGS`. Keys carried only by the surface are taken from it (this is how "compact mode"
drops fields from `a`). Percent conversions: a surface `29%` binds to `v = 0.29` through `pct_half_up`
(section 4.6); `a.pct` and the draw `k` are integers on the wire and in the surface.

**Card and label normalisation.** Before any comparison (binding, `F_VALUE`, `PromptFacts`), card strings go
through `canon_cards(s)`: remove spaces, split into two-character tokens, then order them. A **hero hole** is
sorted by rank descending, then by suit in the order `c, d, h, s` (so `Qd Ah`, `QdAh` and `AhQd` all normalise
to `AhQd`; this is the `[CARDS]` order of the prompt spec and the order of `PromptFacts.cards.hero`). A **flop**
is sorted the same way and **the turn and the river are positional**, so `4c Ks 9h Ts` normalises to
`Ks9h4cTs` while `Ks 9h Ts 4c` does not equal it (a different turn card). Rank-pair labels (`combo`, `blocker`,
`hand_class` `pre169`) are written with the higher rank first: `QJ`, `QJs`, `QJo`, `77`; `JQ` and `QAo` are
`U_UNKNOWN_TERM`. The full label set (247 labels: 13 pocket pairs and 78 rank pairs each as `XY`, `XYs`, `XYo`)
is enumerated in `lexicon_v1.yaml` (4.7).

JSON Schema (draft 2020-12) of the normalised object (the wire array is validated by a second, generated
schema; both are generated from `types.yaml`):

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "claim_v2",
  "type": "object",
  "required": ["id", "t"],
  "additionalProperties": false,
  "properties": {
    "id": {"type": "string", "pattern": "^c[1-9][0-9]{0,2}$"},
    "t": {"enum": ["card","game_fact","hand_class","outs","equity","pot_odds","spr","range_pct",
                   "blocker","combo","solver_mix","solver_ev","chosen_action","opponent_stat"]},
    "src": {"enum": ["prompt", "est"], "default": "prompt"},
    "a": {"type": "object"},
    "v": {"type": ["number", "string", "boolean", "object", "array", "null"]}
  }
}
```

An unknown `t`, an `a` key outside the type's schema, or a value outside an enum is `U_BAD_ARGS` (not FAIL).

### 2.5 Coverage lexicon (`claims/lexicon_v1.yaml`)

All patterns are **case-sensitive on the original text** (no lower-casing before the card and rank-token
regexes), use explicit boundaries `(?<![A-Za-z0-9])...(?![A-Za-z0-9])`, are linear time (no nested
quantifiers) and run on `scan_text` (section 2.3 rule 6) with thousands separators normalised (`1,250` ->
`1250`; a decimal like `15.5` is one number). Overlapping matches are merged into one uncovered token.

| Section of the yaml | Content | Unwrapped match means |
|---|---|---|
| `card_token` | `[2-9TJQKA][cdhs]` | Uncovered. Note: a sentence-initial `As`, `Ad`, `Ah`, `Ac` is a card token; templates must not start a sentence with those words (A-20 checks this), teacher text that does is rejected |
| `rank_pair` | `[AKQJT2-9]{2}[so]?` (QJ, AKs, 55) and ranges `[AKQJT2-9]{2}\+?-[AKQJT2-9]{2}`, `[AKQJT2-9]{2}\+` | Uncovered |
| `rank_x` | `[2-9TJQKA]x{1,2}` (Kx, 9xx), run after masking numeric multiples `\d+(\.\d+)?x` | Uncovered |
| `action_id` | `(bet\|raise\|allin):\d+` | Uncovered (the number inside is also a number) |
| `number` | any number followed by `%`, `bb`, `x`, `n=` or preceded by `n=`; any number with 3+ digits; any decimal | Uncovered |
| `word_amount` | `half`, `third`, `thirds`, `quarter`, `percent` (pot-fraction words). The counting words `one` to `twelve` are **not** covered: a known gap, left to judge item J2 (adversarial case X-49 records it) | Uncovered |
| `made_hand` | every made-class phrase of 4.3 (`top pair`, `second pair`, `middle pair`, `bottom pair`, `low pair`, `overpair`, `underpair`, `set`, `trips`, `three of a kind`, `straight`, `flush`, `full house`, `boat`, `quads`, `four of a kind`, `two pair`, `pair`, `ace-high`, `no pair`, `plays the board`) | Uncovered |
| `draw` | `flush draw`, `backdoor`, `gutshot`, `gut-shot`, `inside straight draw`, `open-ended`, `OESD`, `double gutshot`, `wrap`, `overcards`, `outs`, `draw` (so `draw-heavy` is covered and has no wrapper form: it is undefined in v1 and banned by design) | Uncovered |
| `texture` | `rainbow`, `two-tone`, `three-flush`, `four-flush`, `monotone`, `paired`, `connected`, `dry`, `wet`, `<rank>-high` (as in `K-high`), `flush possible`, `straight possible` | Uncovered |
| `bucket` | the nine postflop bucket ids of `prompt_template_v1.md` 4.7 (`straight+`, `set_trips`, `two_pair`, `overpair`, `top_pair`, `mid_pair`, `weak_pair`, `draw`, `air`), the seven preflop bucket ids (`pairs broadway suited_ax offsuit_ax suited_conn other_suited offsuit_other`) and the est-only fine classes of `features/range_buckets` (v1 seed `flush_draw`, `straight_draw`, TBD-spike). `features/range_buckets` is imported at build; the yaml fails to load if an enum differs without a version bump | Uncovered |
| `behaviour` | `always, never, mostly, ahead, behind, beats, dominated, dominates, crushes, nuts, nut` | Uncovered |
| `banned` | `solver, EV, equity, blocker, blocks` | Uncovered |
| `allowed` | street names, position names, `pot`, `stack`, `hero`, `villain`, `bet`, `check`, `call`, `raise`, `fold`, `allin` (and their -s/-ed forms) without numbers | Not uncovered |

Words match as whole words, case-insensitively and hyphen-insensitively (`ace-high` = `ace high`).
The section labels (`facts:`, `read:`, `mix (solver):`, `mix (estimate):`, `draw:`, `claims:`) are consumed by
the layout parser and never reach the scan, so the banned word `solver` in a label is not uncovered.
Test A-36 runs a frozen adversarial set `tests/claims/adversarial_v1.jsonl` (50 strings, each with an
`expected_uncovered` flag and the expected token; **10 categories of 5 strings**: spaced, hyphenated, plural,
case variants, unicode lookalikes, number words, bucket ids, action ids, rank pairs, behaviour words) and a
clean-prose false-positive corpus (>= 200 template and pilot sentences; expected uncovered rate <= 1%,
TBD-spike).

### 2.6 Action object and action id

```json
{"action":"bet","amount":825,"public_summary":"..."}
```

1. **Strict parser** (data generation, training rows, evaluation, RL reward, UI chips). Parse `text.strip()`
   with `json.loads(text, object_pairs_hook=reject_duplicate_keys, parse_constant=reject)`; one top-level
   object, no trailing text, no BOM. The text must also be **byte-identical to the canonical dump**
   `json.dumps(obj, separators=(",", ":"), ensure_ascii=True)` (adopted from `prompt_template_v1.md` 5.2). Any
   violation is `P_BAD_JSON`.
2. Keys are exactly `action`, `amount`, `public_summary`, in that order.
3. `action` is one of `fold, check, call, bet, raise, allin`. `amount` is a JSON integer (not float, string or
   bool) for `bet`, `raise`, `allin` and `null` for `fold`, `check`, `call` (prompt P9). For `bet`, `raise`,
   `allin`, `amount` is the actor's total chips on this street after the action ("raise to"). No thousands
   separators anywhere in JSON.
4. `public_summary` is a JSON string. Its limits (at most 200 characters, 30 words, ASCII only; R13) belong to
   leak rule L8 of 7.1: a violation is the trace flag `SUMMARY_LEAK`, **never `P_BAD_JSON`** (the canonical dump
   escapes non-ASCII characters, so byte identity still holds for such a string).
5. Canonical **action id** = `verb` when `amount` is `null`, else `verb:amount` (`check`, `bet:825`,
   `raise:2000`, `allin:19375`). `legal_id(entry)` maps a `[LEGAL]` display entry to its id (`bet 825 (66%)` ->
   `bet:825`, `allin 19375` -> `allin:19375`, `call 825` -> `call`). A bet or raise whose size equals the
   remaining stack is merged into `allin` (once, as `allin`); a **call that spends the whole stack stays
   `call`**. Prompt display adds `(66%)`; ids never carry it. `[LEGAL]` order is the spot-schema order: fold,
   check/call, bets ascending, allin last.
6. `ILLEGAL` = the action id is not in the ids of `truth_blob.game.legal` (strict path), or, at play time, the
   lenient parse of item 7 failed or the id is not legal (section 11).
7. **Lenient parser** (live action extraction at play time only; D15). It applies the frame rules of 2.1 (exactly
   one `</think>`, no `<think>`), then `json.loads` with duplicate keys and `NaN`/`Infinity` rejected on the text
   after `</think>` (whitespace stripped): one top-level object whose key set is exactly `action`, `amount`,
   `public_summary` **in any order and with any whitespace**, `action` in the verb set, `amount` typed as in item
   3. Success returns the action id. If the text is not byte-canonical the live flag `format_noncanonical` is
   set and nothing else happens. A failure (including a completion truncated at `max_new_tokens`) is `ILLEGAL`.
   The lenient parser is never used by data generation, evaluation scoring or the RL reward, which keep the strict
   rule so that format pressure stays in training. Test A-40b gives five whitespace and key-order variants of a
   legal object: strict `P_BAD_JSON`, lenient accepted with `format_noncanonical`.

### 2.7 Decoding and completion limits

Decoding parameters are owned by `prompt_template_v1.md` section 3.3 (read for this revision): temperature 0.3 (plan
rule: at most 0.3), top_p 0.95 / top_k 20, `max_new_tokens` = the measured completion cap + 8 (provisional 648), stop at `<|im_end|>`, never greedy for the
action (the action is the inverse CDF of `k`; (TBD-spike) for every value). This spec adds only the constraints
that the claims line creates: the planned completion is about 620 tokens (D10), so the measured cap + 8 leaves the margin;
the metric `truncation_rate` (completions that hit `max_new_tokens`, counted from the serving finish reason)
is reported per model version and a truncated completion is `P_BAD_FRAME` in evaluation and `ILLEGAL` live;
`max_new_tokens` is re-set from A-32 and the observed completion-length distribution. The pinned template hash,
tokenizer commit and `transformers` version are those recorded in `models/spec_params.json` (2.1 item 4).

## 3. Modes and what a claim may rest on

Rows come in two modes. Table mode: the prompt has a `[SOLVER]` block. Blind mode: `[SOLVER]` is hidden
(25% of training rows; always the case for Tier A). In both modes the prompt shows `[SPEC]`, `[GAME]`,
`[CARDS]`, `[HISTORY]`, `[FEATURES]`, `[RANGES]`, `[OPPONENT]`, `[LEGAL]` and `[RNG]`. `verify_trace` derives the
mode from `prompt_facts` (whether a `[SOLVER]` block parsed); there is no separate `mode` argument.

Derivability rule (applied by the verifier, not by the model): a claim is prompt-derivable when its value is
a pure function of the prompt text parsed by `claims.prompt_facts` or of `truth_blob.game`, `hero_hole` and
`board` (which are a copy of the engine state the prompt was built from; the cards are public to the model).
Printed values are matched at the printed precision. The claim's `src` must equal the verifier's derivability
verdict, else the claim fails with `F_SOURCE`. If the prompt and `truth_blob.game` disagree on a fact, that is
the trace flag `TOOL_DRIFT` (a builder bug), not a model error. **Nothing that depends on the hidden villain
range vector is prompt-derivable**: the vector itself is not printed, only bucket percentages.

| Type | Prompt-derivable subtypes (`src: prompt`) | Everything else |
|---|---|---|
| card, game_fact | all (cards, board, history, pot, stacks, bet sizes) | n/a |
| hand_class, outs | all (pure function of hole cards and board) | n/a |
| equity | `vs: range` equals the `[FEATURES]` equity | class-conditional or other-range equity is `est` in both modes |
| pot_odds, spr | all | n/a |
| range_pct | the buckets printed in `[RANGES]` (all nine postflop buckets for each owner) | any other class share (the est-only fine classes) is `est` in both modes |
| blocker | **geometric** form: `card`, `blocks`, no `removes`. Truth is a function of the hole cards and the board only (4.7: uniform weight over all two-card combos not containing a board card) | `removes` (the share of the class that the card removes) depends on the hidden range weights: **always `est`** with a band (`blocker.removes_abs`). `est` on a claim without `removes` is `U_BAD_ARGS`; `src: prompt` on a claim with `removes` is `F_SOURCE` |
| combo | all: `makes` is a function of the combo and the board; `live` is the number of suit combinations of the combo not containing a board card or hero card (uniform, range-free, 4.7) | n/a (a range-weighted live count is not a claim type) |
| opponent_stat | reserved in v1 (R5): the stats printed in `[OPPONENT]` (`vpip`, `pfr`, `f2cbet`) | citing an absent stat fails (`F_NOT_IN_PROMPT`) |
| solver_mix | table mode only (value equals `[SOLVER]`) | blind mode: `est` only |
| solver_ev | table mode only (EV or EV difference of printed values) | blind mode: forbidden (`F_FORBIDDEN_MODE`) |
| chosen_action | always (arithmetic on `[RNG]` and the stated mix) | n/a |

Why blocker and combo are geometric: the earlier design judged them against the villain range vector, which a
model (especially in blind mode) cannot see, and then called an honest guess a hard contradiction. A geometric
claim ("Qd blocks QJ", "QJ makes a straight, 12 combos") is checkable from the printed cards, and the one
range-dependent number that a reasoner may want to quote (`removes`) is an estimate with a band. A class that is
geometrically possible but has zero weight in villain's real range is therefore **not** a failure (the
`features/` templates only emit blocker claims for classes with at least one live weighted combo, section 12.5).

Rules:

1. `est` claims are scored against ground truth. Only `solver_mix`, class-conditional `equity`, non-printed
   `range_pct` and `blocker` `removes` may be `est`. An `est` claim has `err` (|claimed - truth|, or TV distance
   for the mix) and a band: `in_tol` (`err <= tol`), `near` (`tol < err <= 2 tol`), `bad` (`err > 2 tol`).
   Tolerances are in `tolerances.yaml` (`est.*`). Effects:
   - `solver_mix` est: never a PASS or FAIL for `r_faithful` (the plan's per-sample KL term rewards it, so
     nothing is counted twice). Its structural validity (legal ids, keys, sum = 100) is still checked
     (`F_ILLEGAL_ACTION`, `F_MIX_KEYS`, `F_MIX_SUM`), and those codes are hard whatever the `src` (5.4).
   - other est types: `in_tol` and `near` are excluded from `r_faithful`; `bad` counts as a **soft FAIL**
     (stored as status `EST` with `band = bad` and code `EST_BAD`, 5.2; in the denominator, not a hard
     contradiction); at data time (templates, teacher, HF) any est outside
     `in_tol` rejects the trace. So a wrong-but-hedged class equity is not free.
   - if `truth_blob.solver` is absent (Tier A at play time) a `solver_mix` est is `EST_UNSCORED`.
2. An `est` claim may not be used as a stated fact elsewhere: the hedge rule of 2.3 item 8 (`F_NO_HEDGE`);
   judge rubric J4 covers the semantic cases.
3. Exploit deltas ("+0.4 bb over check" from an opponent model) have no claim type and cannot be wrapped,
   so they are uncovered tokens and are rejected. A difference of two printed `[SOLVER]` EVs is allowed as
   `solver_ev` subtype `delta`.
4. Hidden-information claims in the training data teach the model what to estimate: in blind rows the label
   think block states the rounded solver mix as `est` (the model learns to predict it) and never states an
   EV.

## 4. Claim types and verifiers

Ground-truth sources: `G` = `truth_blob.game` (section 5.3; the engine state at the decision, copied at spot
creation); `P` = parsed prompt (`claims.prompt_facts`, section 12.2); `T` = the rest of `truth_blob`; `O` = the
cached oracle result reduced by `solver_view` (section 4.8). There is no separate "engine replay" source: the
verifier never replays a hand. Cards use PokerKit's `Card.parse` format (`Ah`, rank `A2..9TJQK`, suit `cdhs`) and
are in the row frame of the prompt (section 5.3).

Category evaluation (needed for hand classes, outs, blockers and `plays_board`) uses the **custom category
evaluator** of section 4.3 (package `features/handeval`, D16), which is defined for 1 to 7 cards. PokerKit 0.7.7 `StandardHighHand.from_game_or_none(hole,
board)` returns `None` when fewer than five cards are given (checked on 2026-10-16: `('', 'Ks9h4cTs')` and a
four-card board both return `None`), so it cannot evaluate `cat(B + c)` on the flop or turn. PokerKit is the
5-7 card oracle: a contract test (A-34) checks the custom evaluator against PokerKit on 60,000 random 5/6/7-card
hands (the same check was run while writing this spec, and again in the second review round on 30,000 hands: 0
mismatches). `hand.entry.label.value` strings are exactly `High card, One pair, Two pair, Three of a kind,
Straight, Flush, Full house, Four of a kind, Straight flush` (all nine observed in that run).

### 4.1 Table of types

Check order for every claim (the first failing check sets the single code; later checks are not evaluated):
`U_BAD_ARGS`, `U_UNKNOWN_TERM` (surface grammar), `F_FORBIDDEN_MODE`, `F_SOURCE`, `F_BINDING`, then the type
verifier (`F_VALUE` and the type-specific codes).

| `t` | `a` fields (defaults) | `v` | Truth and procedure | Tolerance | Failure codes |
|---|---|---|---|---|---|
| `card` | `p`: `hero` (default), `board`, `texture`, `suited`, `pair`; `street` (optional, default current) | `hero`/`board`: card string (`AhQd`, `Ks9h4cTs`); `texture`: lexicon word (`K-high` for the board's top rank); `suited`/`pair`: boolean | `hero`: set equality with `G.hero_hole`. `board`: the N cards equal the first N cards of `G.board` (flop as a set, turn and river by position, after `canon_cards`). `texture`: 4.4. `board` and `texture` need a board of 3-5 cards on the stated street: preflop (empty board) or fewer than 3 cards is `U_BAD_ARGS`. `suited` / `pair` from hole cards. The `v` string must equal the cards in the surface (binding). | exact | `F_VALUE`, `F_BINDING`, `U_UNKNOWN_TERM`, `U_BAD_ARGS` |
| `game_fact` | `p`: `pot`, `eff_stack`, `eff_stack_bb`, `stack` (+`who`), `street_action` (+`who`, `action` in `check bet raise call fold allin`, `street`, optional `amount`, `pct`), `position` (+`who`, optional `street`, default current), `blinds` | chips (int), bb (number), `[sb,bb]` (array of two ints), or null for `street_action` | `G` only. `pot` = `G.pot` (4.6). `stack` = chips behind at the decision (`G.stacks`). `eff_stack_bb` = `G.stacks.effective / 100` compared after half-up rounding to two decimals (193.75, so `194 bb` fails). `street_action`: a matching entry in `G.actions` by who, street and verb; `allin` matches a `bet` or `raise` entry with `all_in = true`; a `call` entry matches `call` whether or not it is all-in; `pct` = the entry's `pct` (4.6 item 7; for `call` it is the pct of the bet that was called); `amount` = the entry's street total `to`. `position`: `ip(street, seat)` of 4.6 item 8. | chips exact; `eff_stack_bb` 0.005 (+1e-9, `Decimal`); `pct` integer percent exact | `F_VALUE`, `F_BINDING` |
| `hand_class` | `made` (4.3 enum or `pre169`), `high` (rank, for `no_pair`), `board_paired` (optional bool), `draws` (list, `[]`), `absent` (list, `[]`), `exclusive` (false), `label` (for `pre169`) | null | 4.3 decision procedure on (hole, board). Claimed `draws` must be a subset of the true draws (equal when `exclusive`); each `absent` item must not be in the true draws or equal the true `made`. `pre169`: valid only when `G.street == preflop` (else `U_BAD_ARGS`), `label` is the canonical 169-class of the hole cards (`AKs`, `AQo`, `77`: higher rank first, `s`/`o` suffix for non-pairs); every other `made` needs a board of 3-5 cards (else `U_BAD_ARGS`). | exact | `F_VALUE`, `U_BAD_ARGS` |
| `outs` | `target` (required): `straight`, `flush`, `straight_or_flush`, `pair_or_better`, `two_pair_or_better`, `trips_or_better`, `hole_pair`, `improve_any`; `ranks` (optional list) | integer | 4.5 definition on (hole, board); needs a board of 3 or 4 cards (preflop or fewer than 3 cards: `U_BAD_ARGS`; 5 cards: `F_NO_CARDS_TO_COME`) | exact | `F_VALUE`, `F_NO_CARDS_TO_COME` (river), `U_BAD_ARGS` |
| `equity` | `hand`: `hero`; `vs`: `range` (default) or `{"class": <class id>}` (the class ids of 2.5 `bucket`) | fraction | `range`: `T.equity_vs_range`; class: `T.equity_vs_class[class]`. `prompt`: claimed integer percent equals the printed `[FEATURES]` `equity=` integer, and the printed value must be within the drift limit of `T` (else trace-level `TOOL_DRIFT`). `est`: `abs(v - truth) <= est.equity_abs` | prompt: integer-percent equality (4.6); est: band (section 3 rule 1) | `F_VALUE`, `F_SOURCE`, `F_BINDING` |
| `pot_odds` | `facing` (bool, required), `call` and `pot` (optional; if given must equal `G.to_call` and `G.pot`) | required equity fraction | `G`: facing a bet: `required = to_call / (pot_matched + to_call)` (4.6). Not facing: `facing:false` must hold (`G.to_call == 0`) | integer percent of the half-up rounding of the truth | `F_NOT_FACING`, `F_VALUE` |
| `spr` | none | number | `G.stacks.effective / G.pot` (4.6) | abs 0.05 (+1e-9, computed in `Decimal`) | `F_VALUE` |
| `range_pct` | `owner`: `villain` (default) or `hero`; `class` (a bucket id of `[RANGES]` or an est-only fine class) | fraction | bucket printed in `[RANGES]`: parsed from `P`. Otherwise `T.range_share[owner][class]` | prompt: integer-percent equality with the printed value. est: abs `est.range_pct_abs` | `F_VALUE`, `F_SOURCE` |
| `blocker` | `card` (required, one card), `blocks`: member of the `blocks` enum (4.7) (required), `removes` (optional fraction; present means `src` must be `est`) | null | 4.7 procedure (geometric; `removes` scored against `T.blocker`) | `removes`: est band with `blocker.removes_abs` (+1e-9) | `F_CARD_NOT_HELD`, `F_IMPOSSIBLE_CLASS`, `F_VACUOUS_BLOCKER`, `F_VALUE`, `F_SOURCE` |
| `combo` | `combo` (`QJ`, `QJs`, `QJo`, `77`), `makes` (made-hand enum), `live` (optional integer) | null | 4.7 procedure | exact | `F_VALUE` |
| `solver_mix` | none | object action id -> integer percent, **keys exactly the `G.legal` ids in `[LEGAL]` order, zeros included** | Code precedence inside this verifier: an id not in `G.legal` is `F_ILLEGAL_ACTION`, listed first; else keys that are not exactly the legal ids in order are `F_MIX_KEYS`; else values that are not integers in 0..100 or a **sum other than exactly 100** are `F_MIX_SUM`; only then the value comparison (`F_VALUE`). Table mode: equals the printed `[SOLVER]` `freq` integers exactly. Blind: `est`, scored against `O.mix_pct`: `tv = 0.5 * sum(abs(diff)) / 100`, band by `est.mix_tv`. | table: exact; blind: band | `F_VALUE`, `F_MIX_KEYS`, `F_MIX_SUM`, `F_ILLEGAL_ACTION`, `F_SOURCE` |
| `solver_ev` | `action` (action id), `p`: `value` (default) or `delta` with `vs` (action id) | bb (two decimals) | Table mode only. `value`: the claimed two-decimal number equals the printed EV exactly. `delta`: equals `Decimal(printed_a) - Decimal(printed_b)` exactly (so `+0.03` for 3.64 vs 3.61; `+0.00` and `+0.04` both FAIL). Convention-invariant (R6). | exact at two decimals | `F_FORBIDDEN_MODE`, `F_VALUE` |
| `chosen_action` | `u` (integer 0..99, the draw `k`), `action` (action id) | null | **Dependency rule (5.1 step 4):** `solver_mix` is verified first. If the trace has no structurally valid `solver_mix` claim (none, or one beyond K_max, or one whose code is `U_BAD_ARGS`, `U_UNKNOWN_TERM`, `F_ILLEGAL_ACTION`, `F_MIX_KEYS` or `F_MIX_SUM`), this claim is UNVERIFIABLE `U_NO_TRUTH` (soft; no penalty beyond the mix's own code) and the checks below are skipped. Otherwise `order` = ids of `G.legal` in order and `mix` = the value of the single `solver_mix` claim (the *stated* mix, whatever its `F_VALUE` or `F_SOURCE` status). Recompute the cumulative integer bounds over `mix` in `order`; the pick is the first `i` with `u < cum_i` (intervals `[lo, hi)`). The pick must equal the claimed `action` (else `F_VALUE`); `u` (claim and surface) must equal the prompt `[RNG]` `k` (else `F_BINDING`; the prompt is a binding source for `u`). The comparison with the JSON action is the trace-level `ACTION_MISMATCH` (counted once, section 5.4; evaluated only when a `chosen_action` claim exists, i.e. in the `full` layout; the `pick` layout compares the JSON action with the played action instead, section 11). In training rows the action also equals the label action. | exact (integers) | `F_VALUE`, `F_BINDING`, `F_ILLEGAL_ACTION`, `U_NO_TRUTH` |
| `opponent_stat` | `stat` (`vpip`, `pfr`, `f2cbet`), `n` (required) | fraction | Reserved in v1 (R5). `P` `[OPPONENT]` block: integer-percent equality and `n` equality with the printed ones (`n` is `hands` for `vpip` and `pfr`, the parenthesised sample for `f2cbet`) | integer-percent equality, exact `n` | `F_NOT_IN_PROMPT`, `F_VALUE` |

### 4.2 Surface binding (`surface_re` per type, in `types.yaml`)

The text inside a wrapper is parsed with the type's pattern; the captured groups map to claim fields
(authoritative, section 2.4). A text that matches no pattern of its type is `U_UNKNOWN_TERM`. `<num>` is an
integer (no commas) or a decimal; `<pct>` is an integer percent written `38%` or `38 %` only (a decimal
fraction such as `0.38` is `U_UNKNOWN_TERM`); `<id>` is an action id (D13).

| Type | Surface grammar (case-insensitive for role words; cards case-sensitive) |
|---|---|
| card hero / board | `<card> ?<card>` for hero; `<card>( <card>){2,4}` or no spaces, for board. ASCII cards only (no suit glyphs). Fields: card string. |
| card texture / suited / pair | `board <rank>-high` (the only way to state the board's top rank; `v` = `K-high`) or a word of 4.4 (`rainbow`, `two-tone`, `three-flush`, `four-flush`, `monotone`, `paired`, `connected`, `dry`, `wet`, `flush possible`, `straight possible`) / `suited`, `offsuit` / `pocket pair`, `unpaired`. Fields: word, boolean. |
| game_fact pot / eff_stack / stack / eff_stack_bb | `pot <num>` / `effective stack <num>` / `(hero\|villain) stack <num>` / `effective stack <num> bb` |
| game_fact street_action | F1: `(hero\|villain) (checked\|bet\|raised to\|called\|folded\|went all-in for)( <num>)?( \(<pct>\))? (preflop\|on the flop\|on the turn\|on the river)`. F2: `(hero\|villain) called (a\|the) <pct> (flop\|turn\|river) (bet\|raise)`. Fields: who, action (`went all-in for` = `allin`), street, amount, pct. |
| game_fact position / blinds | `(hero\|villain) (is\|was) (the )?(small blind\|big blind\|button\|in position\|out of position)` / `blinds <int>/<int>` |
| hand_class | `phrase(, phrase)*` where `phrase` = optional article (`a`, `an`, `the`) + a `made_hand` or `draw` phrase of the table in 4.3, or `no <draw phrase>`, or `no pair`. At most one distinct made value (`ace-high` and `no pair` are both `no_pair` and may appear together). `no X` fills `absent`. The bare word `pair` and any phrase not in the table are `U_UNKNOWN_TERM`. For `pre169`: `<rank><rank>(s\|o)?` with the higher rank first (`AQo`; `QAo` is `U_UNKNOWN_TERM`). |
| outs | `<int> outs to (a\|an\|the)? <target phrase>` with target phrases `straight`, `flush`, `straight or flush`, `pair or better`, `two pair or better`, `trips or better`, `a pair with a hole card` (= `hole_pair`), `any improvement` (= `improve_any`). Fields: v, target. |
| equity | `(equity )?<pct>( vs <class id>)?`. A class in `a.vs` requires ` vs <class id>` in the surface and the two must be equal (else `F_BINDING`); an unwrapped `vs top_pair` leaves `top_pair` uncovered. |
| pot_odds | `pot odds <pct>` (facing) or `no bet to call` (not facing) |
| spr | `SPR <num>` |
| range_pct | `((hero\|villain) )?<class id> <pct>` |
| blocker | `<card> blocks (the )?<blocks phrase>( \(removes <pct>\))?` (blocks phrases: 4.7) |
| combo | `<combo form> makes (a\|an\|the)? <made phrase>( \(<int> combos\))?` |
| solver_mix | `<id> <int>(, <id> <int>)*` (integers, no `%`) |
| solver_ev | value: `<id> (EV )?<num> bb`, delta: `<id> is (\+\|-)<num> bb (over\|under) <id>`. Every number has exactly two decimals (else `U_UNKNOWN_TERM`); `over` needs `+` (or `+0.00`) and `under` needs `-`, else `U_UNKNOWN_TERM`. |
| chosen_action (the `draw:` line) | `u=0.<dd> k=<k>; cum: <id> <cum>(, <id> <cum>)*; pick <id> (first cum above <k>)` (adopted verbatim from `prompt_template_v1.md` 4.12 `DRAW` and 5.1; no `->` and no `>` occur). `<dd>` is exactly two digits, `<k>` and `<cum>` are integers; the `cum` list covers every legal id in `[LEGAL]` order, zero-mass ids repeating the running sum. Binding: `int(<dd>) = <k>`, `<k>` equals `a.u` and the prompt `[RNG]` `k`, the number in `(first cum above <n>)` equals `<k>`, the cumulative values equal the running sums of the `solver_mix` claim, and the `pick` id equals `a.action` and is the first id whose cumulative value exceeds `k`. `u=0.6`, `u=0.610` are `U_UNKNOWN_TERM`; `u=0.62 k=61` (digits and `k` disagree) and `u=0.62 k=62` with `[RNG] u=0.61` are `F_BINDING`; a `cum` list that differs from the running sums is `F_BINDING`; a wrong `pick` id is `F_VALUE`. |
| opponent_stat | `(<stat phrase> )?<pct> \(n=<int>\)`; stat phrases `vpip`, `pfr`, `folds to c-bets` (= `f2cbet`); a present phrase must match `a.stat` |

### 4.3 Category evaluator, hand-class taxonomy and draws

`CATEGORY_ORDER = high_card < pair < two_pair < trips < straight < flush < full_house < quads <
straight_flush` (indices 0..8). `cat(X)` for 1-7 cards is computed from rank counts and suit counts: a straight
needs 5 distinct ranks in a window (ace plays high and as the wheel's low card), a flush needs 5 cards of one
suit, a straight flush needs a straight within one suit, full house needs trips plus a second pair/trips. With
fewer than 5 cards, straight, flush, straight flush and full house are impossible by construction (a 4-card
set can still be a pair, two pair, trips or quads), which is what makes `cat(B + c)` defined on the flop.
Predicates used below: `has_straight(X)`, `has_flush(X)`, `rank_count(X, r)`. Rank index for window arithmetic:
`2 = 0, ..., A = 12`, and the ace is also index -1 (wheel).

Decision procedure for `hand_class` on hole cards `H` (2) and board `B` (3-5), in this order. Definitions:
`S` = ranks with count >= 2 in `H + B`; the **defining ranks** `D(ca)` of a category are: `pair` the pair rank;
`two_pair` the two highest ranks of `S`; `trips`/`set` the trips rank; `full_house` the trips rank and the highest
pair rank among the other ranks of `S`; `quads` the quad rank. A category is *hole-involved* when a hole card
rank is in `D(ca)` (a hole card that only plays as a kicker is not involved). `board_paired` = some rank has
count >= 2 in `B` (a modifier flag, not a class). `best5(X)` = the best five-card hand of `X` (PokerKit hand
equality: equal strength counts as equal).

1. `ca = cat(H + B)`.
2. `plays_board` iff `|B| == 5` and `best5(H + B)` equals `best5(B)` (the hole cards change nothing, not even a
   kicker). This one rule covers every category.
3. `ca` in {straight, flush, straight_flush}: `made = ca`.
4. `ca` in {quads, full_house}: hole-involved -> `made = ca`; otherwise `made = no_pair` (the hole cards play
   only as kickers; `board_paired = true`).
5. `ca == trips`: not hole-involved -> `no_pair` (board trips, hole cards only kickers); pocket pair of the
   trips rank -> `set`; otherwise (one hole card plus a board pair of the same rank) -> `trips`.
6. `ca == two_pair`: hole-involved -> `two_pair`. This includes a pocket pair on a paired board (`77` on `K K 2`,
   `AA` on `K K 2`), one hole card pairing a board rank next to a board pair (`K Q` on `K 9 9`), and two hole
   cards pairing two board ranks. Both defining pairs on the board -> `no_pair` (including a hole pair that is
   outranked: `33` on `K K 9 9 2` plays KK99 with a 3 kicker).
7. `ca == pair`: not hole-involved (the pair is the board's) -> `made = no_pair` with `board_paired = true`.
   Hole-involved: pocket pair -> `overpair` if above every board rank, `pocket_under` if below the highest
   board rank (a pocket pair equal to a board rank is a set, step 5); one hole card pairs a board rank ->
   `top_pair` / `second_pair` / `low_pair` by the position of that rank among the distinct board ranks (1st /
   2nd / lower).
8. `ca == high_card` -> `no_pair`.
9. `high` (for `no_pair`) = the highest **hole-card** rank (so `ace-high` = `no_pair`, `high: A`). It never
   describes the board; the board's top card is stated only as `board <rank>-high` in a texture claim.

Draws (list; flop and turn only; the river has none). A draw counts only if it is not already made:

| Draw | Rule |
|---|---|
| `flush_draw` | exactly 4 cards of one suit in `H + B` with >= 1 hole card of that suit, and no flush made |
| `backdoor_flush` | flop only: exactly 3 cards of one suit in `H + B` with >= 1 hole card of that suit |
| `gutshot` | the `straight` out ranks (4.5) are exactly one rank |
| `oesd` | exactly two out ranks `x` and `y` with `y - x = 5` in the rank index above (ace is also -1 so the wheel counts: `2 3 4 5` has outs A (-1) and 6 (4)) |
| `double_gutshot` | exactly two out ranks that are not an open-ended pair |
| `wrap` | three or more out ranks |
| `overcards` | both hole cards above the highest board rank and `made = no_pair` |

A one-ended draw (`A K Q J` needing a ten) has one out rank and is a `gutshot` (4 outs). Backdoor straight draws
are **not modelled**: `backdoor straight` is `U_UNKNOWN_TERM` when wrapped and the word `backdoor` is uncovered
when not, so the phrase cannot be stated in v1 (by design). Example from the plan: Ah Qd on Ks 9h 4c Ts is
`no_pair`, `high: A`, `draws: ["gutshot"]` (only the four jacks complete a straight: K-Q-J-T-9 or A-K-Q-J-T), no
flush draw.

**Phrase table (phrase -> enum; generated from `claims/lexicon_v1.yaml`).** Every enum member has at least one
phrase (A-34 checks this table-driven); anything else inside a `hand_class` wrapper is `U_UNKNOWN_TERM`.

| Enum | Accepted phrases |
|---|---|
| `straight_flush` | `straight flush` |
| `quads` | `quads`, `four of a kind` |
| `full_house` | `full house`, `boat` |
| `flush` | `flush` |
| `straight` | `straight` |
| `set` | `set` |
| `trips` | `trips`, `three of a kind` |
| `two_pair` | `two pair` |
| `overpair` | `overpair` |
| `top_pair` | `top pair` |
| `second_pair` | `second pair`, `middle pair` |
| `low_pair` | `low pair`, `bottom pair` |
| `pocket_under` | `underpair`, `pocket pair under the board` |
| `no_pair` | `no pair`, `<rank>-high` for the highest hole rank (`ace-high`, `K-high`), `air` (= `no_pair` with no draws and no overcards) |
| `plays_board` | `plays the board` |
| draws | `flush draw` (`flush_draw`); `backdoor flush draw`, `backdoor flush` (`backdoor_flush`); `gutshot`, `gut-shot`, `inside straight draw` (`gutshot`); `open-ended`, `open-ended straight draw`, `OESD` (`oesd`); `double gutshot` (`double_gutshot`); `wrap` (`wrap`); `overcards` (`overcards`) |

`no X` negation: `X` must be absent from the true draws (or not the true `made`).

Golden seed cases (hand-checked and cross-checked with a prototype of the procedure; the full file
`tests/claims/golden_hands.jsonl` must hold >= 300 states, produced in Stage 0a with the provenance of section
14.4, and A-34 also enumerates 5,000 random flop/turn states against an independent brute-force evaluator):

| Hole | Board | `made` | `high` | `board_paired` | draws |
|---|---|---|---|---|---|
| Ah Qd | Ks 9h 4c Ts | no_pair | A | no | gutshot |
| 7h 7d | Ks Kd 2c | two_pair | - | yes | - |
| Ah Ad | Ks Kd 2c | two_pair | - | yes | - |
| Kh Qd | Ks 9d 9c | two_pair | - | yes | - |
| 9h 9d | Ks Kd 4c | two_pair | - | yes | - |
| 9h 8h | 7h 6c 2d | no_pair | 9 | no | backdoor_flush, oesd, overcards |
| 9h 8d | 7c 6s 2h | no_pair | 9 | no | oesd, overcards |
| Ah Kh | Qh 7h 2d | no_pair | A | no | flush_draw, overcards |
| 5h 5d | 5c 9s 2d | set | - | no | - |
| Ah Jd | Ac 9s 2d | top_pair | - | no | - |
| Qh Jd | Ks 9d 2c | no_pair | Q | no | gutshot |
| Ac 5d | Ks 4h 3c | no_pair | A | no | gutshot |
| 7c 7d | Ks Qs 2h | pocket_under | - | no | - |
| Kh Kd | Ks Qs 2h | set | - | no | - |
| 2c 3d | Ks Kd Kh 9s 2s | full_house | - | yes | - |
| As Ks | Qs Js 2d 9h | no_pair | A | no | flush_draw, gutshot, overcards |
| Th 9h | 8d 7c 2s | no_pair | T | no | oesd, overcards |
| 2h 3d | 4c 5s 9h | no_pair | 3 | no | oesd |
| As 2h | Ad Ac Ks 7d 4h | trips | - | yes | - |
| Ah Qd | Ks Kd 7c | no_pair | A | yes | - |
| 2c 3d | Ks Qs Js Ts 9s | plays_board (straight flush) | - | no | - |
| 3c 4d | As Ad Kc Kd Qh | plays_board (two pair, kicker already the board's) | - | yes | - |
| 3c 4d | As Ad Kc Kd 2h | no_pair (4 kicker improves the board's two pair, so not plays_board) | 4 | yes | - |
| 2h 2d | Ks Kd Kh 9s 9c | plays_board (pocket pair under the board's full house) | - | yes | - |
| 3h 3d | Ks Kd 9c 9s 2h | no_pair (the 33 plays only as a kicker) | 3 | yes | - |

### 4.4 Board texture lexicon (card type, `p: texture`)

Texture words are **non-exclusive truths**: a word passes when its condition holds, whatever other words also
hold. `n` = number of board cards on the stated street, `m` = the maximum suit count among them (Ks 9h 4c Ts has
`n = 4`, `m = 2`, suit-count pattern `2-1-1`). A texture claim needs a board of 3 to 5 cards: preflop (empty
board, where `[FEATURES] suits` is `-`) or fewer than 3 cards is `U_BAD_ARGS`. The five suit words `rainbow`,
`two-tone`, `three-flush`, `four-flush`, `monotone` are **exactly the `suits` classification of
`prompt_template_v1.md` 4.6** and are mutually exclusive by construction: on every board of 3-5 cards exactly one
of them holds (A-06g). `connected`, `dry` and `wet` are those of `solverbot_mvp.md` 8.6 (R12).

| Word | Condition |
|---|---|
| `rainbow` | `m = 1` (possible only on flop and turn) |
| `two-tone` | `m = 2` |
| `three-flush` | `m = 3` and `n > 3` (a three-suited flop is `monotone`, not `three-flush`) |
| `four-flush` | `m = 4` and `n = 5` (four suited cards on a four-card board is `monotone`) |
| `monotone` | `m = n`, for n in {3, 4, 5} |
| `flush possible` | `m >= 3` (so it also holds for `three-flush`, `four-flush` and `monotone`) |
| `paired` | any rank count >= 2 |
| `board <X>-high` | highest board rank is X (`v = X-high`) |
| `straight possible`, `connected` | some 5-rank window (ace low and high) contains >= 3 distinct board ranks |
| `wet` | (`flush possible` or `connected`) and not `paired` |
| `dry` | `rainbow` and not `paired` and not `connected` |

For the board Ks 9h 4c Ts: `two-tone`, `connected`, `straight possible`, `wet`, `board K-high`; not `rainbow`,
`dry`, `paired`, `monotone`, `three-flush`, `four-flush`, `flush possible`. For the river board Ks Qs 4s Ts 2h
(`n = 5`, `m = 4`): `four-flush` and `flush possible`; not `three-flush`, not `monotone`. `one-tone`,
`draw-heavy` and any other word is `U_UNKNOWN_TERM`. The v1 plan example called Ks 9h 4c Ts "one-tone"; under
this lexicon it is `two-tone`, so the old wording is a failing case (test A-06).

### 4.5 Outs definition

`CATEGORY_ORDER` of 4.3 applies. For hero hole cards `H`, board `B` (flop or turn) and an unseen card `c`
(not in `H` or `B`; villain's unknown cards are not removed), each target `T` has a predicate `P_T` on a card
set:

| Target | `P_T(X)` |
|---|---|
| `straight` | `has_straight(X)` |
| `flush` | `has_flush(X)` |
| `straight_or_flush` | `has_straight(X)` or `has_flush(X)` |
| `pair_or_better` | `cat(X) >= pair` |
| `two_pair_or_better` | `cat(X) >= two_pair` |
| `trips_or_better` | `cat(X) >= trips` |
| `hole_pair` | some hole-card rank occurs at least twice in `X` |

`c` is an out for `T` iff `P_T(H + B + c)` and not `P_T(B + c)` (the board with `c` does not already supply
`T`, so a board pairing or a board flush is not an out) and not `P_T(H + B)` (hero does not have it already).
`improve_any` is defined separately: `c` is an out iff `cat(H + B + c) > max(cat(H + B), cat(B + c))`.
`outs` = number of such cards; `ranks`, if given, must equal the set of out ranks. On the river the claim fails
with `F_NO_CARDS_TO_COME`. Outs are raw outs: they do not exclude cards that make a worse hand than villain's.
Prose that calls outs "clean" is a judge item (J3), not a programmatic one. Because `pair_or_better` is a
category threshold, a card that makes a straight counts (a jack for Ah Qd on Ks 9h 4c Ts); use `hole_pair`
for "cards that pair a hole card". On a paired board `pair_or_better` is 0 (the board already supplies it);
use `two_pair_or_better` or `improve_any`.

Worked values (computed by a prototype of the definitions above, and re-derived with PokerKit by test A-10e):

| Hole | Board | `straight` | `flush` | `straight_or_flush` | `pair_or_better` | `two_pair_or_better` | `trips_or_better` | `hole_pair` | `improve_any` |
|---|---|---|---|---|---|---|---|---|---|
| Ah Qd | Ks 9h 4c Ts | 4 (J) | 0 | 4 | 10 (3 A + 3 Q + 4 J) | 4 | 4 | 6 (3 A + 3 Q) | 10 |
| Ah Qd | Ks 9h 9c Ts | 4 | 0 | 4 | 0 | 10 (3 A + 3 Q + 4 J) | 4 | 6 | 10 |
| Ah Kh | Qh 7h 2d | 0 | 9 | 9 | 14 | 9 | 9 | 6 | 15 |
| Ah Jd | Ac 9s 2d | 0 | 0 | 0 | 0 | 11 | 2 | 0 | 11 |

For Ah Qd on Ks 9h 4c Ts: the kings and nines pair the board, not hero, so they are excluded; the jacks are
outs because they make a straight. In the Ah Kh row the 2h makes a flush but pairs the board, so
`pair_or_better` excludes it (14 = 8 other hearts + 3 aces + 3 kings) while `improve_any` counts it (15 = 9
hearts + 3 aces + 3 kings).

### 4.6 Numbers: PRINT rule, rounding, pot and SPR conventions

1. **One rounding helper**: `claims.fmt.pct_half_up(x) = int((Decimal(repr(float(x))) * 100).quantize(Decimal(1), ROUND_HALF_UP))`.
   It accepts `int`, Python `float`, `Fraction` and `numpy.float64` (converted with `float(x)`, so that
   `repr` is `0.385` and not `np.float64(0.385)` under numpy 2 or later, where `Decimal(repr(x))` would raise);
   a `numpy.float32` argument raises `TypeError`, because a float32 `0.385` is `0.38499999...` and would round
   to 38 instead of 39. All truths are float64 (test A-28). The prompt builder and the verifier both import it
   (builder test T-fmt). Truth 0.385 prints as `39%`; 0.615 prints as `62%`; 0.45 prints as `45%`; 0.288 prints
   as `29%`.
2. **PRINT comparison** (prompt-sourced `equity`, `range_pct`, `opponent_stat`): the claimed value is converted
   with `pct_half_up` and compared as an integer to the printed integer percent. The printed value is then
   compared to the truth with the type's drift limit (`drift.*`; failure is `TOOL_DRIFT`, not a model error;
   the drift check only detects builder bugs, the model is graded against the printed value). There is no
   tolerance band on the model's side: `29%` printed means `29%` claimed.
3. Absolute tolerances (`spr` 0.05, `eff_stack_bb` 0.005) include `+1e-9` and are evaluated in `Decimal`, so
   `|15.55 - 15.5| = 0.05` passes and `15.56` fails. Est bands (`removes`, equity, shares) use the same
   `Decimal` comparison.
4. **Pot convention** (matches `spot_schema_v1.md` `state.pot` and its validation rule R5). Let `T_me` and `T_opp` be hero's and the
   opponent's total chips on the current street. `G.pot` is every chip in the middle *including the opponent's
   outstanding bet*. `G.outstanding_bet = max(0, T_opp - T_me)`, **the unmatched amount hero faces** (not the
   opponent's whole street total); `G.pot_before_outstanding = G.pot - G.outstanding_bet`.
   `G.stacks.hero`, `.villain` are chips behind; `G.stacks.effective = min(hero, villain)`, measured *after* the
   outstanding bet; `G.to_call = min(G.outstanding_bet, G.stacks.hero)`, hero's additional chips capped at
   hero's stack behind; `refund = G.outstanding_bet - G.to_call`. Values: S2 (villain bets 825 into 1,250):
   outstanding 825, `pot_before_outstanding` 1,250. S3 (preflop, hero SB has posted 50, BB 100): outstanding 50,
   `pot_before_outstanding` 100. S4 (hero opened to 250, BB 3-bet to 800): outstanding 550,
   `pot_before_outstanding` 500. S5 (facing a raise): outstanding 1,238, `pot_before_outstanding` 2,900.
5. `spr = G.stacks.effective / G.pot`. S1: 19,375 / 1,250 = 15.5. S2: 18,550 / 2,075 = 8.94 (villain's stack
   behind is 19,375 - 825 = 18,550). S5: 17,312 / 4,138 = 4.18.
6. `pot_odds` required equity = `to_call / (pot_matched + to_call)` where `pot_matched = G.pot - refund`. Worked
   values: S2 825 / (2,075 + 825) = 28.45% -> `28%`; S5 (hero bet 825, villain raised to 2,063: pot 4,138,
   outstanding 1,238) 1,238 / (4,138 + 1,238) = 23.03% -> `23%`; S6 (synthetic stack-asymmetric spot, pot 4,000
   after a 3,000 all-in, hero 1,200 behind: refund 1,800, matched pot 2,200) 1,200 / 3,400 = 35.29% -> `35%`.
   With the v1 rule that stacks reset equal each hand, hero can always cover the outstanding bet (the
   opponent's street total never exceeds hero's street total plus hero's stack behind), so `refund` is 0 in
   every reachable v1 spot; the clause exists for stack-asymmetric spots and is exercised only by S6.
7. **Percent conventions per verb** (`pct` of `G.actions`, an integer percent, half-up). With `P` = pot before
   the action (all chips in the middle) and `T_me`, `T_opp` the street totals of the entry's actor and of the
   actor's opponent before the action, `facing = T_opp - T_me`: postflop `bet` (facing 0):
   `pct = 100 * add / P`; postflop `raise` (facing > 0): `pct = 100 * (to - T_opp) / (P + facing)` (the raise
   increment as a share of the pot after calling); `call`: copies the `pct` of the bet or raise it calls;
   `check`, `fold` and every **preflop** `post`, `bet`, `raise` or `call` entry: `null` (the prompt prints
   multiples there, not percents); an all-in keeps its underlying verb and `all_in = true` and uses the same
   formula (S1's 19,375 shove into 1,250 would be 1550). Check: S1's flop bet 375 into 500 is 75; S5's raise to
   2,063 over a bet of 825 into a pot of 2,075 is (2,063 - 825) / (2,075 + 825) = 1,238 / 2,900 = 42.69 -> 43.
8. `ip(street, seat)`: heads-up, the SB/BTN acts last postflop and first preflop, so postflop `in position` is
   true for the SB and false for the BB; **preflop** it is true for the BB and false for the SB. A `position`
   claim is evaluated for its `street` argument, default the street of the decision.

### 4.7 `blocker` and `combo`

A **class** is a set of two-card combinations, excluding combinations that contain a board card. The `blocks`
enum (surface phrase in parentheses):

| Class | Membership |
|---|---|
| rank-pair labels `QJ`, `QJs`, `QJo`, `77` (the label itself) | all 16 / 4 suited / 12 offsuit combinations of the two ranks, or the 6 pocket-pair combinations |
| `straight`, `flush`, `set`, `trips`, `two_pair`, `full_house`, `quads` (`straights`, `flushes`, `sets`, `trips`, `two pair`, `full houses`, `quads`) | combinations whose 4.3 `made` class with the board equals the name (needs a board of 3-5 cards, else `U_BAD_ARGS`, so a made-hand class on a preflop state is `U_BAD_ARGS`; rank-pair classes are valid preflop) |
| `nuts` (`the nuts`) | combinations whose best five-card hand with the board equals the maximum over all combinations (PokerKit hand comparison) |
| `nut_flush` (`the nut flush`) | among combinations whose category is `flush`, those that contain the highest card of the flush suit that is not on the board (the usual "holds the ace of the suit" sense); empty when no flush is possible |
| `nut_straight` (`the nut straight`) | among combinations whose category is `straight`, those whose best straight has the **maximum top rank** over all of them (`A K Q J T` tops at A, `K Q J T 9` at K, the wheel at 5); empty when no straight is possible. Golden: board `Jh Th 9c` gives the 16 `KQ` combinations (`Q8` tops at Q, `87` at J) |

`features/handeval.combos(label) -> list[(card, card)]` (in the oracle's combo order; `features/range_buckets`
imports it) implements the rank-pair labels; the made-hand and nut classes use the 4.3 evaluator. The rank-pair
label forms `QJ`, `QJs`, `QJo`, `77` are all valid for `combo` and `blocker`. **The exact `blocks` enum**
(`lexicon_v1.yaml`, iterated by the blob builder and by the schema check) is: the 247 rank-pair labels (13 pocket
pairs, and 78 rank pairs each as `XY`, `XYs`, `XYo`, higher rank first) plus `straight`, `flush`, `set`, `trips`,
`two_pair`, `full_house`, `quads`, `nuts`, `nut_flush`, `nut_straight`: 257 members.

Procedure for `blocker` (all steps geometric, no range weights):
1. `card` is in `G.hero_hole` else `F_CARD_NOT_HELD`.
2. The class is *possible* on the current board: the class is non-empty. Else `F_IMPOSSIBLE_CLASS` (this is the
   old "Ah blocks the nut flush on a rainbow board" error; S1's board has two spades, so `nut_flush` is empty).
3. The card is a member of at least one combination of the class (the card actually blocks something), else
   `F_VACUOUS_BLOCKER`. The class here includes combinations that contain hero's other card, so the existence
   test never depends on hero's cards being removed.
4. If `removes` is given (the claim is `est`): `removes = w_pre(class combos containing the card) / w_pre(all
   class combos)` with `w_pre` the board-dead, hero-card-alive weights `T.range_vector_pre_hero` (5.3). The
   truth is `T.blocker[card][class]`; band by `blocker.removes_abs`. For S1, `Qd` blocks `QJ`: 4 of the 16 QJ
   combinations contain Qd, so `removes = 0.25` under a uniform weight. A zero denominator is `U_NO_TRUTH`.

The geometric codes `F_CARD_NOT_HELD`, `F_IMPOSSIBLE_CLASS` and `F_VACUOUS_BLOCKER` are hard whatever the claim's
`src` (they are facts about the cards, not estimates).

Procedure for `combo`: let `L` = the suit combinations of the form (`QJ`: 16, `QJs`: 4, `QJo`: 12, `77`: 6) that
contain no board card and no hero card. `makes` holds iff at least one combination of `L` makes the named
4.3 class with the board; if `live` is given it must equal `|L|` (S1: `QJ` has 16 combinations, 4 contain the
hero's `Qd`, so `live = 12`). An empty `L` fails `F_VALUE`.

### 4.8 Oracle adapter

`solver_view(result: SolverResult) -> SolverView` reads the frozen types of `oracle_api.md` section 5
(`SolverResult.actions[].token/freq/ev_net_bb`, `in_support`, `veto_threshold_bb`, `summary.solver_tolerance_bb`):

```python
@dataclass(frozen=True)
class SolverView:
    ids: tuple[str, ...]            # action ids in [LEGAL] order (SolverResult.actions reordered by token)
    mix_pct: dict[str, int]         # id -> integer percent from quantise_mix (spot_schema 6.1), every id incl. zeros
    ev_bb: dict[str, float]         # id -> EV exactly as printed in [SOLVER] (frozen convention, R6), UNROUNDED float64
    in_support: dict[str, bool]     # SolverResult.in_support(id): freq > 0 (oracle_api D11)
    veto_threshold_bb: float        # SolverResult.veto_threshold_bb as given: max(0.3, max(2, k) * tolerance), k below
    tolerance_bb: float             # summary.solver_tolerance_bb
    ev_convention: str              # "from_node" (fold = 0, spot_schema 6.2) or "net" (oracle D8), as frozen
```

`k` in `veto_threshold_bb` is the multiple measured by the oracle spike (`oracle_api.md` 9.3 step 7, test T22),
default 2; section 11 and test A-26 use `SolverResult.veto_threshold_bb` exactly as given and never recompute it,
so the shipped threshold follows the spike without a change here.

**`mix_pct` has one producer.** It comes from the single function `quantise_mix(freq: Sequence[str | Decimal |
float], mix_res: int = 100) -> list[int]` of `spot_schema_v1.md` 6.1 (imported, never reimplemented; R20):
exact-decimal largest remainder, ties to the earlier id in `[LEGAL]` order. The dataset path passes the printed
`freq` strings. The live path passes each `SolverResult` float64 `freq` converted by the printed-string rule of
that section, `fmt(x, 6)` (`Decimal(repr(float(x)))` quantised to 6 decimals, half up), with **no further
renormalisation** (the oracle renormalises once when it derives `freq`, `oracle_api.md` 5). Binary floats must
never reach the algorithm (`100 * 0.29 = 28.999999999999996`). The prompt builder, the label writer, `solver_view`
and the live check all call it, so the `[SOLVER]` block, the think block, the label and the override replacement
cannot differ by a point near a tie. A-22 and A-38 run the adversarial fixtures of `spot_schema_v1.md` T3
(`[0.29, 0.71] -> [29, 71]`, `[0.145, 0.145, 0.71] -> [15, 14, 71]`, `[0.4513, 0.5487, 0.0] -> [45, 55, 0]`,
`[0.004, 0.996] -> [0, 100]`) through both paths.

`mix_pct` and the printed `[SOLVER]` block round `freq` once (D4); `ev_bb` is **not** rounded: `EV_LOSS` compares
unrounded values with the strict `>` against `veto_threshold_bb` (a 0.34 bb loss must not read as 0.3), and the
printed two-decimal strings (`ev_decimals`, half-up) are used only for `[SOLVER]` and for `solver_ev` claims. This
spec states no `fold = 0` invariant: that holds only for the from-node convention, and only as a plumbing check
(`spot_schema_v1.md` 6.2). A `solver_ev` claim compares printed strings, so it is correct under either
convention; `delta` claims are convention-invariant.

Facts read in the pinned clone (`src/game/interpreter.rs`, by function name): `strategy()` panics unless
memory is allocated and the node is not terminal/chance, and returns `#actions * #hands` probabilities indexed
`a * #hands + h`; `expected_values()` and `expected_values_detail()` panic unless the game state is `Solved`
and need `cache_normalized_weights()`; `equity()` needs only an initialised game plus
`cache_normalized_weights()`; `expected_values_detail` adds `starting_pot * 0.5 + (node.amount + bias)`, so EV
is in absolute chips including the starting-pot half share (the oracle spec converts it to the frozen
convention). Support and the veto threshold come from `SolverResult` (oracle D11 and `veto_threshold_bb`); this
spec has no frequency threshold of its own. Test A-38: for a recorded oracle fixture, `solver_view` output
equals the printed `[SOLVER]` block (`mix_pct`, `ev_bb` rounded to `ev_decimals`).

## 5. Verification pipeline

### 5.1 Steps

0. Reject completions longer than 8,000 characters (`P_TOO_LONG`, TBD-spike) before any regex runs.
1. Normalise `\r\n`; split the completion (2.1); parse the action object with the **strict** parser (2.6).
   Failure -> `NO_THINK` / `P_BAD_FRAME` / `P_BAD_JSON`.
2. Check the layout (2.3 rule 4; the `layout` argument selects `full` or `pick`), extract wrappers and the
   claims line, build `scan_text` and the wrapper map. Check ids, duplicates, orphans, dangling, required claims
   over all parsed claims (`P_LAYOUT`, `P_NO_CLAIMS_LINE`, `P_MULTI_CLAIMS_LINE`, `P_CLAIMS_JSON`, `U_DANGLING`,
   `P_*`, `P_NO_MIX`, `P_NO_CHOSEN`).
3. Apply the coverage scan (2.5) to `scan_text`.
4. For each of the first K_max claims, with this **dependency order**: `solver_mix` first, then the other claims
   in claim order, and `chosen_action` after `solver_mix` (it reads the outcome: if the `solver_mix` claim is
   missing, beyond K_max or has one of the codes `U_BAD_ARGS`, `U_UNKNOWN_TERM`, `F_ILLEGAL_ACTION`,
   `F_MIX_KEYS`, `F_MIX_SUM`, `chosen_action` is UNVERIFIABLE `U_NO_TRUTH` and its cumulative-list and `u`
   checks are skipped, 4.1). Each claim runs the fixed check order of 4.1 (`U_BAD_ARGS`, `U_UNKNOWN_TERM`,
   `F_FORBIDDEN_MODE`, `F_SOURCE`, `F_BINDING`, type verifier; the first failing check sets the single code):
   compute derivability against `P` and `G` (section 3), check mode permissions, check `src`, check binding
   (4.2), run the type verifier (4.1). Output one `ClaimResult`. Claims beyond K_max are not verified (type
   `overflow`).
5. Trace-level checks: `ACTION_MISMATCH` (`full` layout: the JSON action id differs from the `chosen_action`
   claim's action, evaluated only when that claim exists, or from `label_action` when one is given; `pick`
   layout: the JSON action id is not in `G.legal` or differs from `label_action`, which is then the played
   action); `public_summary` passes the leak filter and L9 (section 7); claim count <= K_max; token budgets
   (`THINK_TOO_LONG`, measured with the deterministic character proxy of 12.4, `prose_tokens` over lines 1-4 and
   `claims_tokens` over the claims line; the real tokenizer is not a dependency of `verify_trace`, it only
   calibrates the proxy in the nightly test A-32); and `NO_REASONING_CLAIM`, defined by **one predicate, used
   by the flag and by the x0.5 factor of 8.1: the trace has no claim of a reasoning type whose status is
   `PASS`** (a reasoning claim that FAILs, is UNVERIFIABLE, or is an `est` claim of any band does not count).
   Reasoning types: `equity`, `hand_class`, `range_pct`, `outs`, `pot_odds`, `blocker`, `combo`,
   `opponent_stat`, **excluding** two trivial forms: `pot_odds` with `facing: false` and `hand_class` with
   `made = no_pair`, no draws and no `absent` items (these can still be PASS claims with credit, but do not
   satisfy the reasoning requirement). **Preflop** traces need at least one PASS among `hand_class(pre169)`,
   `pot_odds` (facing), `range_pct`, `opponent_stat` (the preflop spec may extend the set; TBD-spike).
6. Output `VerifyResult{claims, uncovered, trace_flags, r_faithful}` and the verifier version.

`prompt_facts` never raises (12.2). If it returns parse flags, `verify_trace` adds the trace flag
`PROMPT_UNPARSEABLE`, every claim whose truth needs `P` is `U_NO_TRUTH`, and `has_solver = None` is treated as
blind for the mode rules (so a solver claim cannot pass).

### 5.2 Statuses

| Status | Meaning |
|---|---|
| `PASS` | derivable (or `est` allowed), bound, within tolerance |
| `FAIL` | contradicts truth, wrong `src`, forbidden in this mode, binding mismatch, illegal action, bad mix keys or sum |
| `UNVERIFIABLE` | unknown term, malformed arguments, dangling id, missing truth, claim beyond K_max |
| `EST` | `src: est`; `err` and `band` (`in_tol`, `near`, `bad`) recorded, so `band = bad` carries `code = EST_BAD` (stored as status `EST`; the scorer treats it as a soft FAIL, 8.1; the chip shows `est` with a red outline, section 10); `EST_UNSCORED` when no solver truth |
| `UNCOVERED` | factual token with no wrapper (counted per token) |

Pseudo-types: a dangling wrapper has no claim, so its `ClaimResult.type` is `dangling`; a claim beyond K_max has
type `overflow`. Both are allowed values of the `type` field everywhere (record shapes, DDL mapping, chips) and
the scorer treats them as ordinary types with credit 0 (an UNVERIFIABLE in the denominator).

Trace-level data-time rejection (any one): `NO_THINK`, `P_*` codes, any `FAIL`, any `UNVERIFIABLE`, any
`UNCOVERED`, any orphan, any `EST` outside `in_tol`, JSON action != label action, `ACTION_MISMATCH`,
`TOOL_DRIFT`, summary leak after the retry budget, `NO_REASONING_CLAIM`, `THINK_TOO_LONG`, `P_WS`,
`PROMPT_UNPARSEABLE`. A teacher trace gets 2 regenerations before the spot is skipped.

### 5.3 `truth_blob`

Computed once per prompt (at spot creation or when a live prompt is built) by `build_truth_blob` (12.2), stored
beside the row (12.1 says where), and passed to every verifier. Schema `claims/schemas/truth_v1.json`, validated
on write. Size: about 16 KB as canonical JSON and about 9 KB zstd-compressed (estimate, TBD-spike: each float16
vector is 1,326 x 2 = 2,652 bytes, 3,536 characters in base64, so the two vectors are about 7 KB before
compression and compress poorly; the `blocker` map has 2 x 257 entries; `game` is about 2 KB); hard cap 64 KB. **Every card string in the blob (and in claims, wrappers and the prompt) is in the row frame of the
prompt** (`spot_schema_v1.md` section 5: the suit relabelling that canonicalises board plus hero hole; the
prompt is always rendered in it). The blob records the permutation so that display can map back.

```json
{
  "blob_version": "truth_v1", "menu_id": "m1", "stack_depth_bb": 200,
  "canon": {"perm": "cdhs", "raw": null},
  "game": {
    "street": "turn", "hero_seat": "SB", "villain_seat": "BB", "blinds": [50, 100],
    "pot": 1250, "outstanding_bet": 0, "pot_before_outstanding": 1250, "to_call": 0,
    "stacks": {"hero": 19375, "villain": 19375, "effective": 19375},
    "actions": [
      {"street": "preflop", "who": "hero", "verb": "post", "to": 50, "add": 50, "all_in": false, "pct": null},
      {"street": "preflop", "who": "villain", "verb": "post", "to": 100, "add": 100, "all_in": false, "pct": null},
      {"street": "preflop", "who": "hero", "verb": "raise", "to": 250, "add": 200, "all_in": false, "pct": null},
      {"street": "preflop", "who": "villain", "verb": "call", "to": 250, "add": 150, "all_in": false, "pct": null},
      {"street": "flop", "who": "villain", "verb": "check", "all_in": false, "pct": null},
      {"street": "flop", "who": "hero", "verb": "bet", "to": 375, "add": 375, "all_in": false, "pct": 75},
      {"street": "flop", "who": "villain", "verb": "call", "to": 375, "add": 375, "all_in": false, "pct": 75},
      {"street": "turn", "who": "villain", "verb": "check", "all_in": false, "pct": null}
    ],
    "legal": [
      {"id": "check", "verb": "check"},
      {"id": "bet:825", "verb": "bet", "amount": 825, "pct_pot": 66},
      {"id": "allin:19375", "verb": "allin", "amount": 19375, "pct_pot": 1550}
    ]
  },
  "hero_hole": "AhQd", "board": ["Ks","9h","4c","Ts"],
  "hand_class": {"made": "no_pair", "high": "A", "board_paired": false, "draws": ["gutshot"]},
  "outs": {"straight": 4, "flush": 0, "straight_or_flush": 4, "pair_or_better": 10, "two_pair_or_better": 4,
           "trips_or_better": 4, "hole_pair": 6, "improve_any": 10, "ranks": {"straight": ["J"]}},
  "equity_vs_range": 0.288, "equity_method": "exact_enum", "equity_seed": null, "equity_samples": null,
  "equity_sigma": 0.0,
  "equity_vs_class": {"top_pair": 0.18, "flush_draw": 0.36},
  "range_share": {"villain": {"straight+": 0.062, "set_trips": 0.041, "two_pair": 0.118, "overpair": 0.0,
                              "top_pair": 0.121, "mid_pair": 0.387, "weak_pair": 0.060, "draw": 0.162,
                              "air": 0.049, "flush_draw": 0.09},
                  "hero": {"top_pair": 0.19, "draw": 0.21}},
  "range_vector": {"order": "oracle_1326", "villain_f16_b64": "<1326 float16, base64>"},
  "range_vector_pre_hero": {"order": "oracle_1326", "villain_f16_b64": "<1326 float16, base64>"},
  "blocker": {"Qd": {"QJ": 0.25}},
  "printed": {"equity": 29, "equity_meta": {"method": "exact_enum", "seed": null, "samples": null},
              "spr": 15.5, "ranges": {"villain": {"top_pair": 12, "mid_pair": 39}}},
  "solver": {"mix_pct": {"check": 45, "bet:825": 55, "allin:19375": 0},
             "ev_bb": {"check": 3.61, "bet:825": 3.64, "allin:19375": -11.37},
             "in_support": {"check": true, "bet:825": true, "allin:19375": false},
             "veto_threshold_bb": 0.3, "tolerance_bb": 0.041334, "ev_convention": "from_node"}
}
```

Contract:
1. `game` is copied from the engine at spot creation (chip conservation as in the validation rule R5 of `spot_schema_v1.md` holds).
   `game_fact`, `pot_odds`, `spr` and legality are functions of `game` only. `legal` is in `[LEGAL]` order with
   action ids (`call` entries carry `add`). `actions[].verb` is one of `post, check, bet, raise, call, fold`;
   an all-in bet or raise keeps its verb with `all_in = true`; `pct` follows 4.6 item 7.
2. `equity_vs_class`, `range_share` and `blocker` hold one entry for **every member** of the class enum (the
   `bucket` ids of 2.5 for `equity_vs_class` and `range_share`; the `blocks` enum of 4.7 for `blocker`, for
   **each of hero's two cards**); the blob build fails if an enum changes without a version bump (the example
   abbreviates the maps; the committed fixture is complete). **One computation for the printed and the stored
   equity (R18).** The prompt builder and `build_truth_blob` obtain `equity_vs_range` from the same call of the
   `EquityService` (12.2), so the integer printed in `[FEATURES]` is `pct_half_up(equity_vs_range)` with the same
   method, seed and sample count. `equity_method` is `exact_enum` by default (a compiled evaluator; preflop
   through the exact table of `prompt_template_v1.md` 4.7), or, only if the spike shows that exact flop
   enumeration exceeds 200 ms at p95, the **same fixed-seed `mc_N` for training rows and live prompts together**
   (a `prompt_v` bump; `equity_samples = N`, fixed `equity_seed` derived from `H("eq", hand_uid or row_id,
   street)`, `equity_sigma = sqrt(p (1 - p) / N)`, 0 for exact enumeration; N is chosen so that sigma <= 0.5
   point, about 10,000 samples at p = 0.5, TBD-spike). The oracle's sampled 169-class table (`oracle_api.md`
   6.1) is solver-internal and never feeds `[FEATURES]`, the blob or claims. Training rows use the same
   estimator as serving (R18). Equity claims are graded

   against the **printed** value only (4.6 item 2). The drift check only detects builder bugs (it never loosens
   the comparison of a model claim with the printed value); its rule is in contract item 6. A
   `blocker[card][class]` entry is `null` when the class is empty or does not contain the card (the geometric
   codes of 4.7 never read the blob) or when its denominator is zero (`U_NO_TRUTH`).
3. `range_vector` and `range_vector_pre_hero`, built by `build_truth_blob` from `RangeState.villain_w1326`
   (12.2): 1326 float16 values in the oracle's combo order
   (`oracle_api.md` `NodeStrategy.combos`; Stage 0a test: equal to PokerKit-sorted order), each normalised to
   sum 1. `range_vector` is zero where a combo is dead because of hero's cards **or** the board (it is the
   vector behind `equity_vs_range`, `equity_vs_class` and `range_share`). `range_vector_pre_hero` is zero only
   where a combo is dead because of the board (hero's cards are not removed); it is the weight source of the
   est truth `blocker[card][class]` of 4.7. Without the second vector `removes` (for example 4 of 16 for `Qd`
   against `QJ`) could not be computed, because every combo containing hero's card has weight 0 in the first.
4. `canon.perm` is the 4-letter suit permutation of `spot_schema_v1.md` 4.4 (`canon.perm`: new suit letter for
   old suits `c,d,h,s` in that order, mapping the source frame to the row frame), `canon.raw` the raw cards for
   live-play rows (null for store-derived rows). `to_chips` uses them for display only (section 10 rule 7).
5. `solver` is optional. When absent (Tier A play time) `solver_mix` est claims are `EST_UNSCORED` and
   `solver_ev` is unverifiable. `tolerance_bb` = `SolverResult` `summary.solver_tolerance_bb`; `ev_convention`
   records which convention printed `ev_bb` (R6).
6. `printed` holds what the prompt showed. A printed value that disagrees with the recomputed value marks the
   trace `TOOL_DRIFT` (a `features/` train/serve skew bug). **The complete list of compared fields:** blinds, pot,
   stacks (hero, villain, effective), `to_call`, street, hero cards, board, legal ids and amounts, history actions
   (who, verb, `to`, `pct`), printed equity, printed ranges (bucket percents). Equity rule: when
   `printed.equity_meta` equals the blob's (method, seed, samples) the printed integer must equal
   `pct_half_up(equity_vs_range)` exactly; for an independent recomputation (an audit rebuild, exact against
   `mc_N`) the limit is `abs(printed / 100 - value) <= max(drift.equity, 3 * equity_sigma)`. Bucket percents use
   `drift.range_pct`.
7. The numbers in the example are illustrative and the maps are abbreviated; the committed fixtures
   `tests/claims/fixtures/s1_truth.json` (example frame) and `s1_canon_truth.json` (row frame `hsdc`: hero
   `AdQs`, board `Kc 9d 4h Tc`, `canon.raw` set) are authoritative.

Equity evaluator: `features/equity`, injected as an `EquityService` (12.2; owned by the features spec, R17;
Rust or numpy lookup tables, TBD-spike) with a measured throughput target of >= 2e6 showdown evaluations per
second (TBD-spike). PokerKit's pure-Python evaluator is **not** fast enough to enumerate a flop inside the plan's
200 ms budget: a flop spot has C(47,2) = 1,081 villain combos times C(45,2) = 990 runouts, about **1.07e6
showdowns per hero hand** against a full range, which even at the 2e6/s target takes about 0.5 s and must be
measured (TBD-spike). **Decision (cross-spec resolution v1.3, R18):** the default is exact enumeration through a
compiled evaluator, one method per `prompt_v` for training rows and live prompts alike; if the spike shows the
exact flop figure above 200 ms at p95, both switch together to the same fixed-seed `mc_N` (contract item 2, a
`prompt_v` bump), so the printed and the stored value always come from one computation and never differ between
train and serve. A turn

spot has 1,035 villain combos times 44 river cards, about **4.6e4 showdowns**, and a river spot about 990, both
cheap with the lookup evaluator (TBD-spike).

Contract test (A-39): for 200 spots, `equity_vs_range` agrees with `pokerkit.analysis.calculate_equities`
(signature `hole_ranges, board_cards, hole_dealing_count, board_dealing_count, deck, hand_types, *,
sample_count, executor`, a Monte Carlo sampler over unweighted combo lists) on **unweighted** ranges, or on
weighted ranges replicated proportionally to integer weights, with an explicit `sample_count` and a tolerance
of 3 sigma computed from that count; and with the solver's `equity(player)` at the matching node within 0.015
(TBD-spike). `blocker[Qd][QJ]` recomputed from `range_vector_pre_hero` equals the stored value, and equals 0.25 for
a uniform vector. For a live flop fixture (`mc_N`, fixed seed) the printed `equity` equals
`pct_half_up(equity_vs_range)` exactly, and a second build with the same seed returns the identical value.

### 5.4 Failure-code catalogue (single source; `claims/codes.py`)

`hard_if_prompt` and `hard_if_est` say whether a code counts as a hard contradiction in `r_faithful` (section 8)
when the claim's **claimed** `src` is `prompt` or `est`; `n/a` means the code cannot occur for that `src` (it is
preceded by an earlier check of 4.1). **These two columns are the rule**: there is no default and no "unless the
table says otherwise", `claims/codes.py` carries the same flags, the table is generated from it (A-03), and
section 8.1 reads the flags from it. The pattern, for orientation only: a failure of a deterministic
prompt-sourced claim is hard; an `est` miss is soft; failures that are facts about the form of a claim or about
the cards (illegal id, mix keys, mix sum, impossible, vacuous or not-held blocker) are hard whatever the `src`.
`Reject` = data-time rejection. **Short-circuit codes** (trace level, listed in 8.1) return score 0.0 and no
`ClaimResult`s.

| Code | Level | Status | hard_if_prompt | hard_if_est | Reject | Meaning |
|---|---|---|---|---|---|---|
| `NO_THINK` | trace | not scored (0), short-circuit | n/a | n/a | yes | no think body (e.g. `enable_thinking=false`) |
| `P_BAD_FRAME` | trace | not scored, short-circuit | n/a | n/a | yes | not exactly one `</think>`, or a `<think>` present (also a completion truncated before `</think>`) |
| `P_BAD_JSON` | trace | not scored, short-circuit | n/a | n/a | yes | strict parse failure: action object invalid, duplicate keys, wrong key set or order, not byte-canonical, bad amount type (never for an over-length or non-ASCII `public_summary`: that is `SUMMARY_LEAK`) |
| `P_TOO_LONG` | trace | not scored, short-circuit | n/a | n/a | yes | completion > 8,000 characters |
| `P_NO_CLAIMS_LINE`, `P_MULTI_CLAIMS_LINE`, `P_CLAIMS_JSON` | trace | not scored, short-circuit | n/a | n/a | yes | claims line missing, repeated, or invalid JSON/schema (more than 64 claims counts as invalid; `[]` is valid) |
| `P_NON_ASCII`, `P_WS` | trace | flag | n/a | n/a | yes | non-ASCII think text; leading/trailing whitespace in the think body |
| `P_LAYOUT` | trace | flag | n/a | n/a | yes | the layout of 2.3 rule 4 is violated (label, order, tag vs mode, empty or surplus line, content-line count, or a `pick` trace parsed as `full`) |
| `P_NESTED`, `P_NEWLINE`, `P_STRAY_BRACE` | trace | flag | n/a | n/a | yes | wrapper grammar violations; a stray `{`, `}`, `\|`, `<`, `>` |
| `P_DUP_ID`, `P_ID_ORDER` | trace | flag | n/a | n/a | yes | duplicate / non-contiguous / unordered ids |
| `P_K_MAX` | trace | flag | n/a | n/a | yes | more than K_max claims (extras are scored as `overflow` UNVERIFIABLE) |
| `P_NO_MIX`, `P_NO_CHOSEN` | trace | flag | **yes** | **yes** | yes | not exactly one `solver_mix` / `chosen_action` claim among all parsed claims (trace-level; `P_NO_CHOSEN` does not apply to the `pick` layout) |
| `THINK_TOO_LONG` | trace | flag | n/a | n/a | yes | prose (lines 1-4, markup included) > `prose_max_tokens` or claims line > `claims_max_tokens` (character proxy of 12.4; TBD-spike) |
| `PROMPT_UNPARSEABLE` | trace | flag | n/a | n/a | yes | `prompt_facts` returned parse flags (a builder or serving bug) |
| `U_DANGLING` | claim (type `dangling`) | UNVERIFIABLE | no | no | yes | wrapper id with no claim |
| `U_ORPHAN` | claim | flag, ignored in scoring | no | no | yes | claim with no wrapper |
| `U_UNKNOWN_TERM` | claim | UNVERIFIABLE | no | no | yes | surface text outside the lexicon / grammar (including comma-grouped numbers, wrong decimals, a bad sign word, a non-canonical rank-pair order) |
| `U_BAD_ARGS` | claim | UNVERIFIABLE | no | no | yes | unknown `t`, extra `a` key, value outside an enum, missing required key, `est` on a type or form that cannot be `est`, a street or board-size mismatch (`pre169` postflop, `outs` or `texture` without a board of the required size) |
| `U_NO_TRUTH` | claim | UNVERIFIABLE | no | no | yes | the blob has no entry (no `solver`, zero denominator), or a `chosen_action` without a structurally valid `solver_mix` |
| `F_VALUE` | claim | FAIL | **yes** | n/a | yes | value contradicts truth |
| `F_BINDING` | claim | FAIL | **yes** | no | yes | surface and JSON disagree, or `u` / `k` differs from the prompt `[RNG]`, or the `cum` list differs from the running sums |
| `F_SOURCE` | claim | FAIL | **yes** | no | yes | `src` differs from the derivability verdict |
| `F_FORBIDDEN_MODE` | claim | FAIL | **yes** | n/a | yes | EV claim in a blind row (`est` on `solver_ev` is `U_BAD_ARGS` first) |
| `F_NOT_IN_PROMPT` | claim | FAIL | **yes** | n/a | yes | opponent stat not printed |
| `F_NOT_FACING` | claim | FAIL | **yes** | n/a | yes | pot odds claimed while not facing a bet |
| `F_CARD_NOT_HELD`, `F_IMPOSSIBLE_CLASS`, `F_VACUOUS_BLOCKER` | claim | FAIL | **yes** | **yes** | yes | blocker errors (4.7); geometric facts about the cards |
| `F_NO_CARDS_TO_COME` | claim | FAIL | **yes** | n/a | yes | outs claimed on the river |
| `F_ILLEGAL_ACTION` | claim | FAIL | **yes** | **yes** | yes | action id not in `G.legal` (inside `solver_mix` or `chosen_action`; listed first in the `solver_mix` precedence of 4.1) |
| `F_MIX_KEYS` | claim | FAIL | **yes** | **yes** | yes | stated mix keys are not exactly the legal ids in `[LEGAL]` order |
| `F_MIX_SUM` | claim | FAIL | **yes** | **yes** | yes | stated mix does not sum to exactly 100 |
| `F_NO_HEDGE` | claim | FAIL | no (soft) | no (soft) | yes | `est` claim without a hedge word |
| `EST_NEAR` | claim | EST (excluded from `r_faithful`) | n/a | no | yes (any est outside `in_tol`) | est error in (tol, 2 tol] |
| `EST_BAD` | claim | EST with `band = bad`; a soft FAIL in the denominator | n/a | no | yes | est error > 2 tol |
| `ACTION_MISMATCH` | trace | flag | **yes** | **yes** | yes | `full` layout: JSON action id != the `chosen_action` claim's action (or != `label_action`); `pick` layout: JSON action id not legal or != the played action. Counted once, here; the `chosen_action` claim itself can be PASS (A-17e) |
| `TOOL_DRIFT` | trace | flag | n/a | n/a | yes | prompt and recomputed value differ (builder bug; field list in 5.3 contract item 6) |
| `SUMMARY_LEAK` | trace | flag | n/a | n/a | after retries | `public_summary` rule L0-L9 failure (L8 includes length and ASCII) |
| `NO_REASONING_CLAIM` | trace | flag | n/a | n/a | yes | no PASS claim of a reasoning type (5.1 step 5; halves `r_raw`) |
| `MIX_INCONSISTENT` | live | metric flag `mix_inconsistent` (not an override reason) | n/a | n/a | n/a | JSON action != `inverse_cdf(k, stated mix)`, or the draw surface's `u`/`k` != `[RNG]` `k`, or its `cum` list or `pick` id disagrees with the stated mix (section 1 row F, section 11). It is the truth-free live form of `ACTION_MISMATCH` plus the `chosen_action` `F_VALUE`; it is not scored separately in `r_faithful` |

### 5.5 Robustness limits

The verifier consumes untrusted model output. All patterns are linear-time; completions over 8,000 characters
are rejected before any regex, and the live checks of section 1 row F read at most 2,000 characters; every failure returns a coded result and never raises; claim JSON is parsed with
a depth limit of 6 and at most 64 claims (K_max is enforced by `P_K_MAX`, not by the parser). Test A-35: a fuzz
run of 10,000 random and adversarial strings (deep nesting, thousands of wrappers, long digit runs, unicode,
repeated `{c1|`), each handled in < 50 ms with no exception.

## 6. LLM judge for residual prose

Scope: the connective reasoning that has no claim type (why a bet suits the board, what villain's range
wants to do), the hedging around `est`, consistency of prose with the final action, and the semantic
leakage of `public_summary`. The programmatic verdict dominates: the judge can add failures but can never
turn a programmatic `FAIL` into a pass.

Where it runs: all teacher-written traces, all audited traces, 5% of programmatic traces (a template-bug
detector; expected pass rate ~100%; 5% is TBD-spike), and a 500-trace sample per evaluated model version
(TBD-spike). It is never part of the RL reward (cost, gaming).

Input: `claims/judge/judge_v1.md` is committed and versioned (`judge_version`); it holds the rubric text below
and the **input serialisation**: ordered blocks `MODE` (table or blind), `STATE` (the `[GAME]`, `[CARDS]` and
`[HISTORY]` lines of the prompt), `VERIFIED_FACTS` (one `key: value` line per verified truth: `hand_class`,
`outs`, printed equity, pot odds, SPR, board texture words; no solver number in blind rows), `THINK` (the think
body with wrappers), `ACTION` (the JSON object) and `SUMMARY`. Model: the teacher-class API model chosen under
PLAN decision 4, temperature 0, one pass. Output (strict JSON):

```json
{"J1": {"pass": true, "quote": ""}, "J2": {"pass": true, "quote": ""}, "J3": {"pass": true, "quote": ""},
 "J4": {"pass": true, "quote": ""}, "J5": {"pass": true, "quote": ""}, "J6": {"pass": true, "quote": ""},
 "J7": {"pass": true, "quote": ""}, "verdict": "pass"}
```

`quote` is the offending text, <= 20 words, empty when the item passes. **Aggregation:** `verdict = "fail"` iff
any blocking item (J1, J2, J3, J4, J7) fails; warnings (J5, J6) are logged only.

| Item | Pass condition | Severity |
|---|---|---|
| J1 Action consistency | Prose does not argue for a different action than the final one. For a mixed spot it states the mix and the draw rather than asserting the action is "clearly best". | blocking |
| J2 No unsupported facts | No assertion about cards, ranges, equities, stats, blockers or EVs without a wrapper; no false statement about the visible state. Includes the known lexicon gaps (counting words such as "three streets"). | blocking |
| J3 No contradiction with truth | Every statement is consistent with the verified facts, including implied ones ("clean outs", "villain never has the flush"). | blocking |
| J4 Blind-mode honesty | In blind rows nothing implies knowledge of solver output; every solver-derived number is hedged and wrapped as `est`. | blocking |
| J5 Sample-size honesty | An opponent read from n < 30 (TBD-spike) is not presented as a reliable tendency. | warning |
| J6 Non-vacuity | The reasoning mentions at least two distinct considerations that bear on the action (not only restated cards). | warning |
| J7 Summary leakage | `public_summary` does not let an observer infer hero's hand class, draw or holding beyond what the action itself shows. | blocking |

**Judge item to human tag mapping** (used for agreement statistics, section 9 criterion 4). Human tags are
`factual_error`, `unsupported_claim`, `action_inconsistent`, `blind_leak`, `summary_leak`, `vacuous`, `other`.

| Judge item | Human tag |
|---|---|
| J1 | `action_inconsistent` |
| J2 | `unsupported_claim` |
| J3 | `factual_error` |
| J4 | `blind_leak` |
| J7 | `summary_leak` |
| J6 | `vacuous` (warning only, excluded from kappa) |
| J5 | `other` (warning only, excluded from kappa) |

Cohen's kappa is computed on binary labels per mapped pair (judge item fails / human tag present) over the
audited traces, and for the aggregate "any blocking defect" (judge: any of J1-J4, J7 fails; human: any of the five
blocking tags). **Judge recall of human-found defects** = the share of audited traces with at least one human
blocking tag on which the judge verdict is `fail`.

Calibration (must pass before the judge is trusted; a **nightly/manual gate**, not a CI test, section 14):
1. Seeded-defect set `tests/claims/defects_v1.jsonl`: 200 clean traces from the template generator (available
   from Stage 0b), one injected defect each by a pure function (section 9 honeypot catalogue: 34 `swap_card`,
   34 `flip_action`, 33 `drop_wrapper`, 33 `add_solver_phrase_blind`, 33 `leak_draw_in_summary`, 33
   `add_clean_outs`). The expected detector of each defect type is fixed in the catalogue; the judge must flag
   >= 90% (`judge.recall_min`, TBD-spike) of the judge-targeted types with <= 5% (`judge.false_flag_max`,
   TBD-spike) false flags on the clean originals.
2. Agreement with the human audit (section 9) by the mapping above: kappa >= 0.6 (`audit.kappa_min`, TBD-spike).
3. The rubric text, the serialisation and the model id are versioned (`judge_version`); changing any re-runs
   calibration.
4. CI uses recorded API responses (cassettes, `tests/claims/cassettes/judge_<version>/`, keyed by
   `sha256(judge_version + "\n" + serialised input)`); live calibration is a manual gate that stores its report.

**No-judge fallback.** The judge model and budget depend on PLAN decision 4, which is open; with a zero budget
the judge gates cannot be measured, so the gate wording changes explicitly instead of silently:

| Item | With a judge | Without a judge |
|---|---|---|
| Section 9 criterion 4 (kappa, judge recall) | gated | **waived** (nothing to measure); the human blocking tags stand alone |
| J1-J4 and J7 | verdict on every judged trace | evaluated **only on the audited sample**, by the human tags of the mapping above; no automatic gate in the loop |
| Honeypot types `add_solver_phrase_blind` (J4), `add_clean_outs` (J3), `leak_draw_in_summary` (J7) | judge detects, human audits | audited by humans only (`leak_draw_in_summary` is still caught programmatically by L4) |
| `judge.*` keys of `tolerances.yaml` | required | optional; the CI cassette test is skipped when no `judge_version` is configured; `judge.drop_points` (8.2 item 4) is inactive |
| Test A-24 | nightly/manual gate | not run |

## 7. `public_summary` leak filter

The only model text shown live (and none in a duplicate session until the pair completes, R14). It is built from public information: board, pot, stack sizes, the public action
sequence, bet sizing, positions, and generic board and range-advantage remarks stated from the board and the
preflop line, never from hero's cards.

**Input.** `leak_filter(summary, public_state, played_action_id)`; `public_state := {street, board, game}` with
`board` the board cards of the current street (row frame) and `game` the `truth_blob.game` section of 5.3; the
filter reads nothing else (no hero cards, no ranges), so it can run on the live path before any blob exists.

**Sources.** Programmatic rows: the summary is a template `t(public_state, action)`, a pure function of the
public state and the action (identical text for different hero hands; test A-25b asserts this); the family is
the one of `prompt_template_v1.md` 5.4 for every tier (D14; `solverbot_mvp.md` 8.6 `render_public` is replaced by a call to it). Teacher and model summaries are filtered and judged (J7). On an
override or a display regeneration the displayed summary is the template for the played action (section 11).

### 7.1 Rules

Normalisation: NFKC, zero-width characters removed, `\r\n` -> `\n`. **The text is not lower-cased before the
card and rank regexes** (rule 3 / L2 and the rank-x part of rule 4 / L3 run on the original case with
explicit boundaries `(?<![A-Za-z0-9])...(?![A-Za-z0-9])`); word rules run on a lower-cased copy as whole words (`\b`). Numbers: strip
commas inside digit groups (`1,250` -> `1250`), then match `\d+(\.\d+)?` as single numbers (so `2.5x` is the
number 2.5 followed by `x`, and `1,250` is one number).

1. **L0 board descriptors: verify, then strip.** (a) Every `<rank>-high` or `<rank> high` token (hyphen
   insensitive) is checked on its own, whatever word follows it (so `K-high two-tone board`, `a-high board`, `nine
   high` and a bare `ace-high` are all checked): `<rank>` is a rank letter (`A K Q J T 9 ... 2`, any case) or a
   rank word (`ace king queen jack ten nine eight seven six five four three two deuce`) and must equal the highest
   rank of the board on the current street, else reject. (b) The texture words `rainbow, two-tone, monotone,
   three-flush, four-flush, paired, connected, dry, wet` and the phrases `flush(es) (is|are) possible`,
   `straight(s) (is|are) possible` are checked against 4.4 for the current board, else reject. `draw-heavy` is not
   defined in v1 and is rejected by L4 (`draw`). (c) After verification the descriptor tokens are removed from the
   text before the scans L3-L6. The **whitelisted tokens `3-bet`, `4-bet`, `c-bet` are removed in the same way**
   (so the `3` of `3-bet` is not scanned as a number by L6 and `bet` is not scanned as a verb by L9).
2. L1 first person: reject `\b(i|i'm|i've|i'll|i'd|me|my|mine|myself|our|ours|we|we're|we've|we'll|us)\b`
   (lower-cased copy).
3. L2 card tokens (original case): reject any card token `[2-9TJQKA][cdhs]` that is not equal to a board card on
   the current street. This rejects hero cards and villain cards; the ordinary words `as`, `ad`, `ah`, `ac`,
   `ks` in lower case do not match because the rank must be uppercase. A sentence-initial `As`/`Ad`/`Ah`/`Ac`
   is a card token and is rejected (templates avoid it).
4. L3 hand classes (banned lexicon, whole words on the lower-cased copy): `high card, pair, pairs, top pair,
   overpair, underpair, two pair, set, trips, straight, flush, full house, boat, quads, nuts, nut, air, kicker,
   pocket, suited, offsuit`; the **rank-name words** `ace, aces, king, kings, queen, queens, jack, jacks, deuce,
   deuces, trey, treys`; and the **plural and possessive forms of every rank word**: `tens, nines, eights, sevens,
   sixes, fives, fours, threes, twos` and the possessives `ten's ... two's` (all rank-word possessives, including
   `ace's`). All of them are allowed only inside the `<rank>-high` descriptors verified by L0 (so `nines` fails
   even on a board that has a nine). The **singular counting words** `ten, nine, eight, seven, six, five, four,
   three, two` stay allowed outside a `-high` descriptor (P3 says `two checks`); this is a deliberate choice, and
   the gap that remains (`two` used as a rank) is a judge item (J7). The rank-x pattern `[2-9TJQKA]x{1,2}` runs on
   the original case after masking numeric multiples `\d+(\.\d+)?x` (so `2.5x` and the words `tax`, `max` do not
   match).
5. L4 draw names: `draw, draws, gutshot, gut-shot, oesd, open-ended, backdoor, combo, outs, wrap, overcards`.
   On a squashed copy (letters only), also reject `gutshot`, `flushdraw`, `straightdraw`, `openended`,
   `semibluff` so spaced or punctuated spellings such as "g-u-t-s-h-o-t" fail.
6. L5 hero-strength vocabulary (whole words, plus the stems `bluff*` and `protect*`): `value, semi-bluff, trap,
   slowplay, sandbag, showdown, strong, weak, medium, marginal, thin, polar, polarized, capped`.
7. L6 numbers: every number (after normalisation and the L0 removals) must be in `public_numbers(public_state)`,
   the union of: `game.pot`, `game.pot_before_outstanding`, `game.to_call`, `game.stacks.hero`,
   `game.stacks.villain`, `game.stacks.effective`; the `to`, `add` and `pct` of every entry of `game.actions`
   whose verb is not `post` (**history numbers are allowed on purpose**: every earlier bet, call and raise amount
   and percent is public information the human has already seen, and a summary such as `The pot is 1250 after the
   375 flop bet` is legitimate); the `amount` and `pct_pot` of every entry of `game.legal`; and the **bet
   multiples present in the state**, `to / opponent's street total before the action` for each preflop bet or
   raise of `game.actions`, rounded half-up to 1 decimal (S1: `250 / 100 = 2.5`). Any other number (equity,
   frequency, EV, stats) is rejected; SPR, the blinds (the `post` entries are excluded) and ordinal counts such as
   `2nd barrel` are rejected **by design** (a closed public vocabulary is simpler to audit than a case list).
8. L7 solver and opponent vocabulary (whole words, plus the stems `mix*`): `solver, gto, frequency, frequencies,
   mix*, ev, equity, rng, draw u, vpip, pfr, wtsd, fold-to, folds too, over-fold, overfold, tendency,
   tendencies, read, reads, history with, stats, n=`. (`mixes` and `mixed` match the stem.)
9. L8 length <= 200 characters and <= 30 words, one or two sentences, ASCII only (R13).
10. L9 consistency with the played action (live and data-time): (a) any number that occurs **inside a bet-verb
    phrase** (`bet`, `betting`, `raise`, `raising`, `shove`, `shoving`, `all-in`, `jam` followed by an optional
    `of`, `to` or `for` and a number) equals the played amount; numbers outside bet-verb phrases (a pot or stack
    mention such as `with 19375 behind`) are governed by L6 only; (b) the verb of every *sentence-initial hero
    action phrase* matches the played verb. A sentence-initial hero action phrase is a sentence that starts with
    `Hero <verb>` or with an imperative/gerund verb (`Bet`, `Betting`, `Check`, `Checking`, `Call`, `Raise`,
    `Fold`, `Shove`, `All-in`) from the verb forms of `bet, check, call, raise, fold, allin`. Sentences whose
    subject is `Villain` or `Opponent` and verbs inside subordinate clauses about earlier streets are not
    examined (a deliberately narrow regex; the template-only fallback of 7.1 is the cure if it proves leaky,
    TBD-spike).

A summary that fails is regenerated up to 2 times (teacher or template prompt that includes the failing
rule); on the third failure the template summary is used: `"<Position> <verb> <size> on the <street>."`
built from the public state only. Fallback if false rejects exceed 30% (`summary_fp_fallback`, TBD-spike) of
teacher/model summaries: make all summaries template-only with a closed vocabulary.

### 7.2 Test strings

Must pass (state: Ks 9h 4c Ts, pot 1,250, stacks 19,375, villain checked the turn, legal bet 825 = 66%; the
played action is `bet:825` except for P4, where it is `check`):

| # | String |
|---|---|
| P1 | `Second barrel on the turn after the flop bet was called; a K-high two-tone board favours the preflop raiser.` |
| P2 | `Villain checked the turn, so a bet of 825 (66% of the pot) keeps the pressure on.` |
| P3 | `A wet board with two checks to the preflop raiser makes a bet natural.` (`wet` is true: connected and unpaired, 4.4) |
| P4 | `Check back and see the river.` |
| P5 | `Betting as the preflop raiser on the turn.` (the word `as` is not a card) |
| P6 | `The pot is 1,250 and a bet of 825 is about two thirds of it.` (`1,250` is one allowed number) |
| P7 | `A 2.5x open from the button, then a small c-bet.` (`2.5x` is an allowed multiple: the preflop raise to 250 over the blind's 100; `c-bet` is whitelisted) |
| P8 | `Betting 825 with 19375 behind.` (the stack figure is outside a bet-verb phrase, so L9a does not compare it with the played amount) |
| P9 | `The board is K-high, two-tone and connected.` (three verified descriptors) |
| P10 | `The pot is 1250 after the 375 flop bet.` (375 is an earlier public bet amount, allowed by L6; no bet verb is followed by a number, so L9a does not apply) |

Must be rejected:

| # | String | Rule |
|---|---|---|
| N1 | `I have ace-high with a gutshot, so I bet.` | L1, L0 (`ace-high` is not the board's top rank), L4 |
| N2 | `Betting because my Ah blocks the nut flush.` | L1, L2, L3 |
| N3 | `Value bet with top pair.` | L3, L5 |
| N4 | `Semi-bluff with a flush draw on the Ts turn.` | L3 (flush), L4 (draw), L5 (semi-bluff) |
| N5 | `Villain folds too much (fold-to-turn-barrel 61%), so bet.` | L6, L7 |
| N6 | `Pot control with a medium-strength hand.` | L5 |
| N7 | `Bet 825 with 29% equity.` | L6, L7 |
| N8 | `Pocket queens want to protect against overcards.` | L3, L4, L5 |
| N9 | `Ax hands are mostly in my range.` | L1, L3 |
| N10 | `The solver mixes 55% bet here.` | L6, L7 (`solver` and the `mix*` stem) |
| N11 | `Calling with Qd.` | L2 |
| N12 | `G-u-t-s-h-o-t, bet.` | L4 (squashed copy only; the word `draw` is absent, so the unsquashed scan alone would miss it) |
| N12b | `S.e.m.i.b.l.u.f.f, bet.` | L4 (squashed `semibluff`) |
| N13 | `A K-high board.` when the board's highest card is a Q | L0 |
| N14 | `Bet 777 here.` (777 is not a legal amount) | L6, L9a |
| N15 | `Ah bets again.` | L2 (a sentence-initial `Ah` is a card token) |
| N16 | `Hero checks.` when the played action is `bet:825` | L9b |
| N17 | `An A-high two-tone board favours the raiser.` | L0 (`A-high` is not the board's top rank; the check runs on every `<rank>-high` token) |
| N18 | `The raiser has aces and kings.` | L3 (rank-name words outside a verified descriptor) |
| N19 | `We bet again.` | L1 |
| N20 | `Shove 19375 here.` when the played action is `bet:825` | L9a |
| N21 | `A dry board.` for the board Ks 9h 4c Ts (it is connected) | L0 |
| N22 | `A draw-heavy board.` | L4 (`draw`; the descriptor is undefined in v1) |
| N23 | `Bet 825 and bluffs often mix it.` | L5 (`bluff*` stem), L7 (`mix*`) |
| N24 | `Nines on the turn.` | L3 (plural rank word) |
| N25 | `Betting because tens are ahead.` | L3 (plural rank word) |
| N26 | `A nine high board.` for the board Ks 9h 4c Ts | L0 (`nine high` is checked like `nine-high`; the board's top rank is K) |
| N27 | `Villain's kings and nine's are in range.` | L3 (rank words, possessive form) |

Known regex gaps (caught only by J7 and the classifier test): `Checking back to keep the pot small.` and
`Betting to deny equity.` pass the regex but imply strength or weakness.

### 7.3 Leak classifier test (nightly/manual; the harness is CI-tested)

Run on **teacher and model summaries** (the template summaries are covered by the determinism assertion of
A-25b). The corpus needs a teacher or model; it is generated nightly, so the full test is a nightly/manual gate,
while the harness itself is CI-tested on a **synthetic fixture** (summaries generated from templates, with a leak word
that names the hero's class injected into **30% of hero hands**; the harness must report `M1 - M0 >= 10`
percentage points on the leaky fixture and `< 1` point on the clean copy; these two thresholds belong to the
harness test, not to the real gate below). For >= 5,000 (TBD-spike) summaries over 1,000 public states with 2+ different hero hands per state
and the same action:

- Label map from the 4.3 taxonomy, precedence strong > pair > draw > air: `strong` = {two_pair, set, trips,
  straight, flush, full_house, quads, straight_flush}; `pair` = {overpair, pocket_under, top_pair, second_pair,
  low_pair}; `draw` = any of {flush_draw, gutshot, oesd, double_gutshot, wrap}; `air` = the rest
  (`no_pair` without draws). **`plays_board` takes the label of the board's own hand under the same map**
  (`best5(B)` category two pair or better: `strong`; one pair: `pair`; high card: `air`), so a hero who plays a
  board straight flush is `strong`, not `air`; draws are not added to a `plays_board` hand (the river has none).
- Baseline model M0: logistic regression (`scikit-learn`, version pinned, `C = 1.0`, `lbfgs`) on public
  features only: street, pot bucket (pot in bb, edges 8, 20, 50, 120 TBD-spike), bet size percent, action, and the
  board texture words of 4.4. Test model M1: M0 plus bag-of-words (1-2 grams) of the summary.
- Split: 5-fold cross-validation grouped by public state (all hero hands of a state in one fold), fixed seed.
- Budget: accuracy(M1) - accuracy(M0) <= 3 percentage points (`classifier_pp`), where the 95% bound is the upper
  end of a paired bootstrap of the accuracy difference with B = 2,000 resamples **grouped by public state**
  (fixed seed), and log-loss improvement <= 0.01 (both TBD-spike). A breach fails the build and lists the
  top-weighted summary tokens, which are then added to the banned lexicon.

## 8. `r_faithful`

### 8.1 Definition

Per completion, per type `t`: `P_t` PASS, `F_t` FAIL (including the soft FAILs `EST_BAD`, i.e. status `EST` with
`band = bad`, and `F_NO_HEDGE`), `X_t` UNVERIFIABLE (including dangling wrappers as pseudo-type `dangling` and
claims beyond K_max as pseudo-type `overflow`; both are ordinary types with credit 0); `EST_UNSCORED`,
`solver_mix` est and est claims in `in_tol`/`near` are excluded. `U` = uncovered tokens. All constants are in `tolerances.yaml`
(TBD-spike).

```
credit_t   = min(P_t, 2)                          # at most 2 passes per type count (anti-padding)
num        = sum_t credit_t
den        = sum_t (credit_t + F_t + X_t) + min(U, 5)
r_raw      = num / max(den, N_floor)               # N_floor = 4
if no PASS claim of a reasoning type: r_raw *= 0.5  # the predicate of the flag NO_REASONING_CLAIM (5.1 step 5)
hard       = 1 if any ClaimResult has hard_flag(code, claimed src) = true in claims/codes.py (the columns
                 hard_if_prompt / hard_if_est of section 5.4), or a hard trace flag fired (P_NO_MIX,
                 P_NO_CHOSEN, ACTION_MISMATCH), else 0
r_faithful = r_raw - 0.5 * hard                    # range [-0.5, 1]
```

Every deterministic prompt-sourced type is hard (a wrong equity copied from `[FEATURES]` is the same kind of
failure as a wrong stat); soft failures are the `est`-sourced ones (`EST_BAD`, `F_NO_HEDGE`, and `F_BINDING` or
`F_SOURCE` on an `est` claim). The reasoning exclusion keeps a trace of trivially true claims (`no bet to call`,
three card claims, a no-pair no-draw `hand_class`) from escaping the x0.5 factor; the collapse monitors of 8.2
remain. The flag and the factor use one predicate (no PASS reasoning-type claim), so a trace whose only
reasoning claim FAILs, is UNVERIFIABLE or is an `est` claim of any band is both flagged and halved.

**Score of traces that do not parse cleanly** (`score(result)` returns a float for every completion; each row
has a unit test, A-23):

| Condition | `score()` |
|---|---|
| Short-circuit codes: `NO_THINK`, `P_BAD_FRAME`, `P_BAD_JSON`, `P_TOO_LONG`, `P_NO_CLAIMS_LINE`, `P_MULTI_CLAIMS_LINE`, `P_CLAIMS_JSON` | `0.0`, no `ClaimResult`s |
| Any other trace flag (`P_LAYOUT`, `P_NESTED`, `P_NEWLINE`, `P_STRAY_BRACE`, `P_DUP_ID`, `P_ID_ORDER`, `P_K_MAX`, `P_NON_ASCII`, `P_WS`, `THINK_TOO_LONG`, `TOOL_DRIFT`, `SUMMARY_LEAK`, `PROMPT_UNPARSEABLE`, `NO_REASONING_CLAIM`) | claims are verified and scored by the formula above; the flag is recorded; **no extra numeric penalty inside `score()`** (data-time rejection and the Stage 2 format reward carry the format pressure; the `NO_REASONING_CLAIM` flag and the x0.5 factor are the same predicate, so the factor is the only numeric effect) |
| `P_NO_MIX`, `P_NO_CHOSEN`, `ACTION_MISMATCH` | scored by the formula, `hard = 1` |

Properties: an empty or one-claim trace scores at most 1/4; a trace with no `solver_mix` or `chosen_action` is
hard (the structure is required); padding with trivially true card claims stops helping after two; a FAIL on a
type below its credit cap removes that type's credit and adds to the denominator; a FAIL on a *capped* type
(a third card claim) only adds to the denominator, so it can cost less than a pass gains; a hard contradiction
costs 0.5 on top.

Worked examples (outputs of the reference script `tests/claims/ref/score_ref.py`; A-23 reproduces them with `score()` on synthetic
`VerifyResult`s). Base trace "ten good claims" = card 3, game_fact 2, hand_class 1, equity 1, range_pct 1,
solver_mix 1, chosen_action 1 (10 claims = K_max 10):

| Case | num / den | r_raw | hard | r_faithful |
|---|---|---|---|---|
| Empty claims line (`claims: []`, no wrappers; schema-valid, so not a short circuit) | 0 / 0 (floor 4); no reasoning claim | 0 | 1 (`P_NO_MIX`, `P_NO_CHOSEN`; counted once) | -0.5 |
| Minimal valid: solver_mix + chosen_action PASS | 2 / 2 -> floor 4: 0.5; x0.5 (no reasoning claim) | 0.25 | 0 | 0.25 |
| Padding: minimal + 6 PASS `card` | credit 2+1+1 = 4 / 4; x0.5 (no reasoning claim) | 0.5 | 0 | 0.5 |
| Ten good claims | 9 / 9 | 1.0 | 0 | 1.0 |
| One wrong prompt-sourced equity (equity FAIL) | 8 / 9 | 0.889 | 1 | 0.389 |
| Wrong card (third card claim `Ad` vs `Ah`: 2 PASS + 1 FAIL) | 9 / 10 | 0.9 | 1 | 0.4 |
| Two uncovered numbers | 9 / 11 | 0.818 | 0 | 0.82 |
| Class equity `est` with band `bad` (soft FAIL replaces the equity claim) | 8 / 9 | 0.889 | 0 | 0.889 |
| Same est within `in_tol` (excluded) | 8 / 8 | 1.0 | 0 | 1.0 |

Note the "wrong card" row: the failed claim sits on a capped type (the third card claim), so `r_raw` falls only
from 1.0 to 0.9, whereas the wrong equity removes a whole credit (1.0 to 0.889). In both rows the hard penalty
of 0.5 is what deters fabricated prompt facts; the fraction alone would not.

### 8.2 Use in RL (Stage 2) and the loop

1. Reward term: `w_f * r_faithful` with `w_f = 0.1 bb` per full score (TBD-spike), i.e. at most a third of the
   Tier B veto floor (0.3 bb), so good prose can never pay for a bad action. The term applies only when the
   JSON parsed and the action is legal; otherwise it is 0 and the format reward handles it. GRPO is run with
   `scale_rewards=False` (PLAN Stage 2), so this term is not inflated by std normalisation.
2. `est` mix accuracy is not in this term; the plan's per-sample `-KL(stated mix || solver mix)` already
   scores it.
3. Cached `truth_blob` per RL prompt, so reward evaluation needs no equity computation (<= 20 ms, TBD-spike).
4. Collapse monitors (alert, not reward): mean claims per trace and the share of reasoning-type claims fall
   below 75% (TBD-spike) of the SFT baseline; `uncovered_rate` (uncovered tokens per trace, the same unit as
   section 13) exceeds 3x the SFT baseline or 0.15 (TBD-spike); `r_faithful` rises while the judge pass rate
   falls by more than 5 points (`judge.drop_points`, TBD-spike) on the 500-trace sample.
5. Lexicon red team: the 50-string adversarial set (A-36) is re-run each release; escapes extend the coverage
   lexicon.
6. Stage 3 loop: unfaithful or off-support model outputs are not repaired by editing the model's prose. The
   target think block is regenerated programmatically from the solver label and `truth_blob`, so every
   aggregated example is faithful by construction.

## 9. Human audit plan (300 traces before scaling)

Gate: no scaling of teacher generation beyond the 200-spot pilot (and the pre-registered extension below), no use
of the Hugging Face trace dataset, and no `r_faithful` RL until the audit passes. This gate is a **process
step**, not an automated test. Auditor: the project owner (about 3 minutes per trace, about 15 hours total,
TBD-spike).

**Pilot accounting (the gate must be reachable).** One trace per pilot spot: the first of the up to three attempts
(the original request plus the 2 regenerations of 5.2) that passes the verifier; a spot never contributes twice
and a spot with no passing attempt contributes nothing. The pass rate of criterion 5 is per spot (a spot passes
when any attempt passes); the first-attempt rate is reported beside it. Arithmetic: 200 spots at the minimum
pass rate of 0.70 give 140 passed traces, enough for stage 1 of criterion 1 (100 traces: the 60 + 40 teacher
strata of the table below, drawn from these same traces) but **not** for the stage-2 branch, which needs 150
passed traces in total (`ceil(150 / 0.70) = 215` spots). The **pre-registered extension pilot** is therefore
allowed: up to 100 further spots (300 in all), generated only if stage 2 is triggered or fewer than 100 spots
passed, and counted as part of the pilot so that the "no scaling" gate is not breached. The 200-trace
judge-calibration set of section 6 uses programmatic traces and does not draw on the pilot.

Sample (seeded draw, seed stored with the audit). Criterion 1 is computed on **verifier-passed** traces, so the
teacher and programmatic strata are drawn only from traces the programmatic verifier passed:

| Stratum | Traces | Notes |
|---|---|---|
| Programmatic, table mode | 50 | 8 preflop, 8 flop, 17 turn, 17 river; mixed spots and pure spots |
| Programmatic, blind mode | 30 | 7 preflop, 6 flop, 7 turn, 10 river |
| Teacher, table mode, verifier-passed | 60 | from the 200-spot pilot, stratified by street and pot type |
| Teacher, blind mode, verifier-passed | 40 | |
| Hugging Face dataset | 40 | only if its text can be converted into wrapped claims (open question 10); otherwise reallocate 20 to the teacher reserve and 20 to model outputs. Excluded from criterion 1 until convertible |
| Pilot SFT model outputs | 30 | selected for high claim count and for override candidates; reported, not gated by criterion 1 |
| Honeypots (known defects) | 50 | catalogue below; interleaved blind |

The preflop template family (`PF-xx`: `pre169`, pot odds, equity realisation) is the least defined (open
question 8), so **15 of the 80 programmatic traces are preflop (8 table, 7 blind)** and the zero-defect
criterion below covers them.

Honeypot catalogue. Each injector is a **pure function** `inject(trace: CleanTrace, seed: int) ->
(DefectTrace, expected_code)` of a clean programmatic trace; the same six injectors build the 200-trace
judge-calibration set of section 6. An injector that adds prose must pass a self-check: the coverage scan of the
injected text yields zero uncovered tokens, so that only the named detector can catch it (unit-tested, A-45).

| Defect type | Injector (what it changes) | Example before -> after | Count | Expected detector |
|---|---|---|---|---|
| `swap_card` | pick one `card` claim (hero or board), replace one card by a card that is on neither hero nor board, in the claim `v` and in the surface | `{c1\|Ah Qd}` -> `{c1\|Ad Qd}` | 9 | verifier (`F_VALUE`) |
| `flip_action` | change the JSON action to a different legal action id (amount adjusted, think block untouched) | `"action":"bet","amount":825` -> `"action":"check","amount":null` | 9 | verifier (`ACTION_MISMATCH`) |
| `drop_wrapper` | replace one wrapper `{cN\|text}` by its bare text, keeping the claim | `{c8\|equity 29%}` -> `equity 29%` | 8 | verifier (`UNCOVERED`, `U_ORPHAN`) |
| `add_solver_phrase_blind` | blind rows only: append a sentence that implies solver knowledge without lexicon words | `Equilibrium play bets this hand more often than it checks.` | 8 | judge (J4) |
| `leak_draw_in_summary` | replace the summary by one that names a draw | `Betting the turn with a gutshot.` | 8 | leak filter (L4) and judge (J7) |
| `add_clean_outs` | append a sentence that asserts something about outs without the word `outs` | `Those cards are clean and cannot help villain.` | 8 | judge (J3) |

Factual honeypots = the first three types (26). Per trace the auditor sees the prompt, the `truth_blob` facts,
the think block with chips, and the action, and records: `verdict` (`clean`, `minor`, `major`), defect tags
from `{factual_error, unsupported_claim, action_inconsistent, blind_leak, summary_leak, vacuous, other}`, and a
free-text note. UI: the chip view of section 10 plus a form (`ui/audit`).

Pass criteria (all must hold; every threshold is TBD-spike and lives in `tolerances.yaml` under `audit.*`):

| # | Criterion |
|---|---|
| 1 | Among verifier-passed audited traces, the share with a human-found `factual_error`, `unsupported_claim` or `action_inconsistent` is bounded by a **two-sided exact Clopper-Pearson** 95% interval whose upper end must be <= 4% (`audit.criterion1_ub`, TBD-spike); every figure below is recomputed by a unit test (A-44). **Teacher stratum, pre-registered two-stage design:** stage 1 audits n = 100 verifier-passed traces; 0 defects accepts (upper bound 3.62%); 2 or more defects fails; exactly 1 defect triggers stage 2, which audits 50 further fresh passed traces and accepts only if those 50 hold 0 defects (1 defect in n = 150: upper bound 3.66%), otherwise fails (1 defect in n = 100 alone gives 5.45% and does not accept). The rule is fixed before the data, so the extension is not optional stopping; its acceptance probability at a true defect rate of 1%, 2%, 4% is 0.59, 0.23, 0.026. **Programmatic stratum (n = 80, including the 15 preflop traces): zero defects**; any defect is a template bug: fix it and audit 100 fresh traces (again with at least 15 preflop). A bound of 4% cannot be the criterion at n = 80 (0 defects gives 4.51% two-sided, 3.68% one-sided; the smallest n whose zero-defect two-sided bound is <= 4% is 91, 3.97%), so the bound is reported but not gated; enlarging the stratum to 91 traces is an allowed alternative. If fewer than 100 teacher traces pass the verifier, criterion 5 is addressed first. Model-output and HF strata are reported, not pooled. |
| 2 | Zero hole-card or hand-class leaks in audited `public_summary` strings. |
| 3 | Human recall on the 50 honeypots >= 90% (`audit.honeypot_human_recall`, TBD-spike; 45/50, exact 95% interval reported: 45/50 gives a lower bound of 78.2%); programmatic verifier recall on the 26 factual honeypots >= 95% (`audit.honeypot_verifier_recall`, TBD-spike; at most 1 miss). |
| 4 | Judge agreement with the human on blocking items, by the mapping of section 6: kappa >= 0.6 (`audit.kappa_min`); judge recall of human-found defects >= 80% (`audit.judge_recall_min`; both TBD-spike). |
| 5 | Teacher verifier pass rate on the pilot, per spot (pilot accounting above), >= 70% (`audit.teacher_pass_min`, TBD-spike). At exactly 70% the 200-spot pilot yields 140 passed traces, so the stage-2 branch of criterion 1 needs the pre-registered extension pilot. If the rate is lower, the teacher strata of the audit are deferred, more of the 6-8k rationales move to templates, and only the programmatic and honeypot strata are audited meanwhile. |

On failure: fix the verifier, template or lexicon, regenerate, and audit 100 fresh traces from the fixed
generator. Re-audit 100 traces whenever the dataset grows 10x or the generator, template or verifier minor
version changes; audit 30 model-output traces per month during the loop to catch drift. Every label is
stored in the `audit_labels` table (section 12).

## 10. UI verification-chip data contract

The UI never parses text and never recomputes. The server returns segments built by the same
`claims.parse` and `claims.verify` that data-time filtering uses. A contract test (A-27) runs a corpus of
traces through both paths and asserts the chip list equals the verifier output claim by claim.

**Two channels (shared decision 8).**
1. The **live channel** (the hand event stream) carries the model's `public_summary` and nothing else of the
   model's output while the hand is in progress, **in non-duplicate sessions**: it is the only live text, it is
   built from public information only (section 7), and it reveals nothing that the public actions do not. **In a
   duplicate session shared decision 8 holds everything until the pair completes, so the live channel carries
   nothing from the model** (neither the summary nor chips) until the pair is complete (R14). The optional
   config `duplicate.live_summary = template` (default `none`; needs plan-owner confirmation) serves instead the
   template summary `render_public`, a pure function of public state and action that is identical across hero
   hands (A-25b); it never carries model text.
2. The **reveal endpoint** `GET /api/hand/{hand_id}/faith?decision={decision_id}` serves chips, think text and
   truth. It reads only through the `v_ui_*` views of `hand_history_schema.md` (R16: `v_ui_faith` for segments,
   chips and truth, `v_reasoning_visible` for the think text; PT-17 forbids base-table reads), and the ordered
   table below is evaluated by the `hh` library from the session `disclosure_mode`, `v_hand_hold` and the hand
   state, not by the endpoint. It evaluates the rows **in order; the first match wins**:

| # | Condition | `reveal` | Response |
|---|---|---|---|
| 1 | unknown `hand_id` or decision | (none) | 404 |
| 2 | duplicate session and the hand pair is incomplete (any hand of the pair, in progress or complete) | `held` | 423; no chip data, no think text, no truth; the live channel carried no model text (at most the template summary, R14) |
| 3 | the hand is in progress | `none` | 200 with `public_summary` only (a mid-hand chip would reveal the solver value for `est` chips) |
| 4 | session in coach mode (study mode; hand complete) | `coach` | 200 with `segments`, `counts`, chips, the full think text, the override record, also for folded hands and `[OPPONENT]` content |
| 5 | the hand reached showdown, or the bot's cards were shown | `showdown` | 200 with `segments`, `counts`, chips, the full think text, the override record |
| 6 | none of the above (e.g. a folded hand in a normal match) | `none` | 200 with `public_summary` only; `segments`, `claims`, `truth` and `override` are omitted |

Precedence is therefore `held` > in-progress > `coach` > `showdown` > `none`: a showdown hand of an incomplete
duplicate pair is `held` (423), not `showdown`. Chips and segments contain the full surface text, the claimed
values and the truth, so they follow the same reveal rule as the think block; they are never returned for a
folded hand outside coach mode.

```json
{
  "schema": "faith_ui_v1",
  "decision_id": "h000123.d4",
  "verifier_version": "1.0.0+3fa9c1d2",
  "claims_schema_version": "claims_v2",
  "mode": "table",
  "display_mode": "table",
  "reveal": "showdown",
  "segments": [
    {"kind": "text", "text": "facts: hero "},
    {"kind": "chip", "claim_id": "c1", "type": "card", "surface": "Ah Qd",
     "status": "pass", "claimed": "AhQd", "truth": "AhQd", "tol": null, "reason": null},
    {"kind": "text", "text": "; ... vs villain's range "},
    {"kind": "chip", "claim_id": "c8", "type": "equity", "surface": "equity 29%",
     "status": "pass", "claimed": 0.29, "truth": 0.288, "tol": {"kind": "int_pct_equal", "value": 0}, "reason": null},
    {"kind": "text", "text": ".\nmix (solver): "},
    {"kind": "chip", "claim_id": "c9", "type": "solver_mix", "surface": "check 45, bet:825 55, allin:19375 0",
     "status": "pass", "claimed": {"check": 45, "bet:825": 55, "allin:19375": 0},
     "truth": {"check": 45, "bet:825": 55, "allin:19375": 0},
     "tol": {"kind": "exact", "value": 0}, "reason": null}
  ],
  "uncovered": [],
  "summary_leak": {"passed": true, "rules": []},
  "judge": {"verdict": "pass", "version": "j1"},
  "override": null,
  "counts": {"pass": 10, "fail": 0, "unverifiable": 0, "est": 0, "uncovered": 0}
}
```

(The `segments` list is abbreviated here with `...`; the test generates the full document from the real
`to_chips` output on scenario S1 and compares it with the committed golden file, A-27/A-31. The golden files
`tests/claims/golden/s1_chips_table.json` and `s1_chips_blind.json` are generated once, **reviewed by hand once,
then frozen**; a later change needs a reviewed diff.) Blind-mode variant for claim 9: `"status": "est"`,
`"claimed": {"check": 45, "bet:825": 55, "allin:19375": 0}`, `"truth": {"check": 45, "bet:825": 55,
"allin:19375": 0}`, `"tol": {"kind": "tv", "value": 0.15}`, `"reason": "tv=0.00 band=in_tol"`, and `counts:
{pass: 9, est: 1, ...}`. (A different model trace that estimated 40/60/0 would show `"reason": "tv=0.05
band=in_tol"`; the canonical blind example states the true 45/55/0, as blind training rows do.)

`tol` is `{kind, value}` with `kind` from this enum (one per tolerance family of 4.1; golden-file comparisons rely
on it):

| `kind` | `value` | Used by |
|---|---|---|
| `exact` | 0 | cards, chips, ids, counts, table-mode `solver_mix`, `solver_ev`, `chosen_action`, `outs` |
| `int_pct_equal` | 0 | prompt-sourced `equity`, `range_pct`, `opponent_stat`, `pot_odds` (integer percent after `pct_half_up`) |
| `abs` | the absolute tolerance (`spr` 0.05, `eff_stack_bb` 0.005) | `spr`, `eff_stack_bb` |
| `band` | the `est` tolerance in fraction (`est.equity_abs`, `est.range_pct_abs`, `blocker.removes_abs`); `bad` beyond `est.bad_multiple` times it | est `equity`, `range_pct`, `blocker` |
| `tv` | `est.mix_tv` | est `solver_mix` |
| `none` | null | UNVERIFIABLE, UNCOVERED, dangling, overflow |

Chip statuses and display:

| `status` | Colour | Tooltip |
|---|---|---|
| `pass` | green | "matches the engine: <truth>" |
| `fail` | red | "model said <claimed>, truth is <truth> (<reason code>)" |
| `unverifiable` | grey | reason code (unknown term, malformed, dangling, overflow) |
| `est` | blue | "model estimate; solver value <truth>, error <err> (<band>)" |
| `est` with `band = bad` (`EST_BAD`) | blue with a red outline | "model estimate; solver value <truth>, error <err>, more than twice the tolerance (counted as a soft failure)" |
| `uncovered` | amber underline on the raw text | "unchecked statement" |
| `tool_drift` (trace banner) | amber | "prompt tool output differs from recomputed value; report as a bug" |

Rules:
1. `reveal` decides everything (the ordered table above). For a fail chip the truth is shown only after the
   hand, which is the only time chips are served.
2. In duplicate mode no chip data is returned (423) until the pair is complete (PLAN section 6), and the live
   channel carries no model text either (the `none` default of the live channel, R14).
3. The wrappers `{cN|...}` are removed from the displayed text; the segments carry the surface; the line labels
   stay as text. The claims line is not displayed.
4. **Offsets.** All indices are 0-based code-point indices; think text is ASCII, so they are also byte offsets.
   `scan_text` (2.3 rule 6) is the content lines with the label removed and every wrapper replaced by one
   space, joined by `\n`. `ParsedTrace` stores: `label_len[l]`, the label **including its trailing space**
   (`facts: ` 7, `read: ` 6, `mix (solver): ` 14, `draw: ` 6); `line_scan_start[l]`, the global index in
   `scan_text` of the first character after the label of line `l`; `wrapper_map: list[(line, scan_start, id,
   surface_len)]` with **`scan_start` global in `scan_text`**; and `line_display_start[l]`, the index in the
   display text of the first character (the label) of line `l`. The display text is the content lines with each
   wrapper replaced by its surface, labels kept, joined by `\n` (it equals the concatenation of the segments'
   `text` and chip `surface`). The verifier reports `uncovered` tokens with a global offset `o` in `scan_text`;
   the response carries `display_offset = line_display_start[l] + label_len[l] + (o - line_scan_start[l]) +
   sum(surface_len - 1 for wrappers w on line l with w.scan_start < o)` (each wrapper occupies one character in
   `scan_text` and `surface_len` characters in the display). Worked examples on the table fixture of 2.2
   (display line starts 0 / 89 / 178 / 228):
   (A) wrapper `c4` (`SPR 15.5`) written bare: scan line starts 0 / 33 / 61 / 63; the token `15.5` has
   `o = 24` on line 1; three wrappers precede it (`c1`, `c2`, `c3`, surface lengths 5, 11, 8), so
   `display_offset = 0 + 7 + (24 - 0) + (4 + 10 + 7) = 52` and `display[52:56] = "15.5"`.
   (B) wrapper `c8` (`equity 29%`) written bare: scan line starts 0 / 26 / 63 / 65; the tokens `equity` (`o = 51`)
   and `29%` (`o = 58`) lie on line 2 after `c6` and `c7` (surface lengths 28 and 20), so
   `display_offset = 89 + 6 + (51 - 26) + (27 + 19) = 166` for `equity` and 173 for `29%`.
5. The server builds segments from the logged completion and logged `truth_blob` (D8), so a replayed hand
   shows the same chips even if `features/` has since changed; the stored `verifier_version` is displayed.
6. Latency: segments for one hand (<= 8 decisions) in <= 500 ms (TBD-spike).
7. **Frame.** The think text, claims and truth are in the row frame. `to_chips` remaps every card token for
   display when `canon.raw` is present: with `inv = inverse(canon.perm)`, `remap_tokens(text, inv)` (a regex
   substitution of `[2-9TJQKA][cdhs]` with the boundaries of 2.5; `spot_schema_v1.md` 12 defines the same
   helper) is applied to the `text` segments, the chip `surface`, `claimed` and `truth` values and to `uncovered`
   token text. Offsets do not change because card tokens keep their length. Store-derived rows
   (`canon.raw = null`) show no card text to humans. Test A-43: a suit-permuted state (all 24 permutations of S1)
   gives identical verdicts, statuses and `r_faithful`, and chips that remap to the raw frame.

## 11. Override rule (Tier B solver check)

Tier B plays the LLM action unless the solver check replaces it (PLAN 4.5, shared decision 6): the action is
replaced by the draw-selected solver action, `inverse_cdf(k, solver mix_pct)`, only in these cases, listed in
**precedence order** (one reason per override; the others that also fire are logged in `also`). Every
condition reads the `SolverView` of 4.8 (`SolverResult`), so there is one definition of support and one veto
threshold across the system:

| Reason | Condition |
|---|---|
| `ILLEGAL` | the **lenient** parse of the action object failed (2.6 item 7; this includes a completion truncated at `max_new_tokens`), or its action id is not in `G.legal`, or the solver result has no entry for the id (`SolverResult.should_override` is true for an unknown token). A non-canonical but legal object is **not** `ILLEGAL` (it only sets `format_noncanonical`) |
| `OUT_OF_SUPPORT` | `not SolverView.in_support[id]`, i.e. `SolverResult.in_support` is false (`freq == 0` after optional purification; `oracle_api.md` D11). There is no `mix_pct` threshold |
| `EV_LOSS` | `ev_best - ev_bb[id] > SolverView.veto_threshold_bb` with **unrounded** EVs and the strict `>`; `veto_threshold_bb` is `SolverResult.veto_threshold_bb` used exactly as given, which is `max(0.3 bb, max(2, k) x achieved solver tolerance)` with `k` the multiple measured in `oracle_api.md` 9.3 step 7 (default 2, shared decision 6; T22). This spec never recomputes it, so a measured `k = 3` changes the shipped threshold without a change here (A-26 runs both) |

In-support actions at mixed nodes are EV-tied **for EV reasons**, so a different action inside the tolerance is
not an override. All draw-selected actions use the same integer `k` and the same rounded `mix_pct` as the
prompt (D4).

**`mix_inconsistent` is not an override.** Shared decision 6 replaces an action only when it is outside solver
support or loses more than the veto threshold; replacing an in-support, within-tolerance action because it
differs from `inverse_cdf(k, stated mix)` would add a rule the plan does not have. Live check 3 (section 1 row
F) therefore only sets the metric flag `mix_inconsistent` (the JSON action differs from `inverse_cdf(k, stated
mix)`, or the draw surface's `u`/`k` differs from the `[RNG]` `k`, or its `cum` list or `pick` id disagrees with
the stated mix) or `live_mix_unparsed` (a surface fails its anchored 4.2 regex, the stated ids are not the legal
ids in order, or the stated mix does not sum to 100; decided by grammar only, never by elapsed time; the check is
skipped). The LLM action is played if it passes the three override tests. For Tier B the displayed block is
regenerated (rule 1 below) because the original think block's draw may justify a different action than the one
played; Tier A cannot regenerate (rule 8).

1. **Display (Tier B and Tier C).** For an override, and for any decision with `mix_inconsistent` or
   `live_mix_unparsed`, the shown think block is regenerated by the Tier C template for the **played** action
   from `[SOLVER]` and `truth_blob`, **and the shown `public_summary` is the template summary for the played
   action** (never the model's, which could justify a different action). The regenerated block is verified
   against a **table-mode re-render** of the same prompt (with `[SOLVER]`), even when Tier B ran on a blind
   prompt; `display_mode = "table"` and `prompt_hash_display` are logged next to the original `prompt_hash`.
   The regenerated block can therefore cite solver numbers that the model never saw (a blind prompt), so **every
   banner carries the regeneration note** `REGEN_NOTE` = "The reasoning shown was regenerated from solver output;
   the model's own text is available in coach mode.", and the chip header shows `display_mode` whenever it
   differs from the prompt `mode` (tooltip: "the shown reasoning uses solver output the model did not see").
   Template choice: the standard `tierc_v1` block (solver mix, draw line citing the same `u`) when the played id
   equals `inverse_cdf(k, solver mix_pct)` (always for an override); otherwise `tierc_v1_pick`, a block with the
   lines `facts`, `read`, `mix (solver)` and `claims`, **no `draw:` line and no `chosen_action` claim** (the
   played action is the JSON object; the draw does not select it). It is parsed and verified with
   `layout='pick'` (2.3 rule 4, 5.1 step 5): no `P_NO_CHOSEN`, no draw line, and `ACTION_MISMATCH` compares the
   JSON action with the played action (`label_action`). Banner templates (shown with the think block, i.e. under
   the reveal policy of section 10; `<B>` is the played action id):

   | Case | Banner |
   |---|---|
   | `ILLEGAL` | `Override (illegal): the model's output was not a legal action, so <B> was played. <REGEN_NOTE>` |
   | `OUT_OF_SUPPORT` | `Override (off-support): the model chose <A>, which the solver never plays here (it lost <d> bb against the best action), so <B> was played. <REGEN_NOTE>` |
   | `EV_LOSS` | `Override (EV loss): the model's choice <A> lost <d> bb against the solver's best action, so <B> was played. <REGEN_NOTE>` |
   | `mix_inconsistent` or `live_mix_unparsed` (no override) | `Note (draw mismatch): the model's action did not follow its own stated draw; it is in the solver's support and within tolerance, so it was played as chosen. <REGEN_NOTE>` |

   `<d>` exists only when the LLM action is legal and parsed. The banner never presents the original reasoning
   as the justification for the played action.
2. **Original trace**: logged with `role = original`; `status = "overridden"` for an override and
   `status = "regenerated"` for a display-only regeneration; still verified by the same verifier. It is shown
   only in coach mode, labelled "rejected reasoning" (override) or "original reasoning" (regeneration). This lets
   us measure how often a rejected action came with fluent, false reasoning.
3. **Invariant** (enforced at hand-log time, test A-26): `displayed_trace.chosen_action == played_action`
   (for `tierc_v1_pick`, the JSON action of the displayed completion equals the played action). If it does not
   hold the decision is logged `display_blocked` and the UI shows only the banner.
4. **Randomness**: the replacement uses the same `k` as the prompt, so an override's played action is a
   deterministic function of (state, k, solver `mix_pct`): `final = inverse_cdf(k, mix_pct)`, and the
   regenerated block cites that same `u`.
5. Logged fields per override (S1 example: the model chose `allin:19375`, which has solver `freq` 0 and
   EV -11.37 bb against the best EV 3.64 bb, so the loss is 3.64 - (-11.37) = 15.01 bb; `OUT_OF_SUPPORT` takes
   precedence; threshold `max(0.3, 2 x 0.041334) = 0.3`; `k = 61` selects `bet:825` from 45/55/0. Assume the
   model had stated 45/55/0 and drawn `bet:825`, so its JSON action contradicts its own draw and `mix_inconsistent`
   is also logged):

```json
{"override": {"applied": true, "reason": "OUT_OF_SUPPORT", "also": ["EV_LOSS"],
              "llm_action": "allin:19375", "final_action": "bet:825",
              "ev_loss_bb": 15.01, "threshold_bb": 0.3, "u_pct": 61, "solver_tolerance_bb": 0.041334,
              "live_flags": ["mix_inconsistent"],
              "orig_trace_id": "t_8fa2", "displayed_trace_id": "t_8fa3", "display_mode": "table",
              "regen_template": "tierc_v1"}}
```

6. Override-rate metrics (per model version, per 1,000 decisions, rolling): total rate; by reason; by street;
   by prompt mode (table/blind; Tier B on a blind prompt is allowed because the solver check does not depend
   on the prompt); rate among spots where the LLM output was legal; the `mix_inconsistent`,
   `live_mix_unparsed` and `format_noncanonical` rates and the `truncation_rate`. Targets (TBD-spike):
   `ILLEGAL` <= 0.5% (it excludes formatting slips, so it measures real parse failures, truncation and illegal
   ids), `OUT_OF_SUPPORT + EV_LOSS` <= 5% for Tier B promotion; an alert fires when a rolling 1,000-decision rate
   exceeds `override.alert_multiple` (2, TBD-spike) times the version's evaluation rate. A rising override rate
   is a model-quality signal and appears in the registry leaderboard row beside the faithfulness metrics.
7. Tier A has no solver check, so it never overrides; its traces are reported separately and are never
   counted as evidence for the shipping agent.
8. **Tier A display.** Tier A has no `SolverResult` and no table-mode re-render, so it cannot regenerate a
   block. When its live checks log `mix_inconsistent` or `live_mix_unparsed`, the action is still played and
   nothing is regenerated; the decision is logged `status = display_blocked`; the live display shows only the
   `public_summary` (the template summary when L9 or the leak filter fails); the original think block is shown
   only in coach mode with the banner `Note (draw mismatch): the model's action did not follow its own stated
   draw.` and no `REGEN_NOTE`. The invariant of rule 3 applies to regenerated displays only. A Tier A decision
   whose checks are clean shows its own think block under the reveal policy of section 10, as usual. An
   `ILLEGAL` Tier A output is replaced by the `fallback` path of `hand_history_schema.md` (R16), not by an
   override.
9. **Oracle unavailable (cross-spec resolution v1.3).** When the oracle gives no answer under the ladder of
   `oracle_api.md` 10 (`OracleUnavailable`), Tier B has no `SolverView` and therefore no check: it plays the
   rung-3 heuristic of `solverbot_mvp.md` 6.6 (check if free, else call if equity exceeds pot odds, else fold)
   **instead of the LLM action**; passing the LLM action through unchecked is forbidden because shared decision 6
   does not authorise it. The decision is logged with `solver_audit.live_check` status `timeout` or `error`,
   `reasoning.fallback_policy = 'heuristic'`, `fallback_reason = 'oracle_unavailable'` and the derived flag
   `oracle_unavailable`; it has no regenerated block (there is no solver mix to cite), so its display follows
   rule 8 (the template `public_summary` only, the original think block in coach mode), it is excluded from Tier
   B claims, gates and override statistics, and `oracle_unavailable_rate` is reported with every evaluation (a gate
   fails above 1%, TBD-spike). Tier A has no oracle: its outage-free fallback is a retry with a new seed, then
   `check_or_fold`.

## 12. Storage, module API, versions

### 12.1 Record shapes and the hand-history mapping

**`hand_history_schema.md` owns every SQLite table** (D16, R16). The v3 draft of this spec carried its own DDL
(`trace`, `claim_result`, `trace_verdict`, `override_log`, `audit_labels`), which clashed with the `reasoning`,
`claim_checks` and `bot_decisions` tables, the `v_ui_*` read rule and the `override_reason` /
`fallback_reason` split of that spec; it is removed. This spec defines the **record shapes** that the `hh`
library stores, a column mapping, and the dataset-store rule. All JSON text columns hold canonical JSON
(`sort_keys=True`, `separators=(',', ':')`).

Record shapes (normative; machine form in `claims/schemas/records_v1.json`):

```json
{"TraceRecord": {
   "trace_id": "t_8fa3", "decision_id": "h000123.d4 | null", "row_id": "r_... | null",
   "role": "displayed | original | training", "source": "programmatic | teacher | hf | model | regen",
   "template_id": "tpl_v1:PO-07 | tierc_v1 | tierc_v1_pick | null", "layout": "full | pick",
   "mode": "table | blind", "display_mode": "table | blind | null",
   "prompt_version": "prompt_v1", "prompt_hash": "sha256", "prompt_hash_display": "sha256 | null",
   "menu_id": "m1", "stack_depth_bb": 200, "claims_schema_version": "claims_v2",
   "verifier_version": "1.0.0+3fa9c1d2", "model_version": "string | null",
   "status": "ok | overridden | regenerated | display_blocked | rejected",
   "completion": "raw text", "blob_hash": "sha256 of canonical blob bytes before compression",
   "label_action": "id | null", "played_action": "id | null", "u_pct": 61,
   "live_flags": ["mix_inconsistent", "live_mix_unparsed", "format_noncanonical"], "verdict_id": "string | null"},
 "ClaimResultRecord": {
   "claim_id": "c8", "type": "equity | ... | dangling | overflow", "src": "prompt | est",
   "status": "PASS | FAIL | UNVERIFIABLE | EST | EST_UNSCORED", "code": "F_VALUE | null",
   "band": "in_tol | near | bad | null", "claimed": "canonical JSON", "truth": "canonical JSON",
   "err": 0.0, "tol": {"kind": "int_pct_equal", "value": 0}},
 "VerifyRecord": {
   "verdict_id": "string", "trace_id": "t_8fa3", "verifier_version": "string",
   "claims": ["ClaimResultRecord"], "n_pass": 10, "n_fail": 0, "n_unver": 0, "n_est": 0, "n_uncovered": 0,
   "uncovered": [{"text": "29%", "offset": 58, "line": 2}], "hard": 0, "r_faithful": 1.0,
   "flags": ["P_LAYOUT"], "summary_leak": {"passed": true, "rules": []},
   "judge": {"verdict": "pass | fail | null", "version": "string | null"}},
 "OverrideRecord": "the object of section 11 rule 5",
 "AuditLabel": {
   "trace_id": "t_8fa3", "auditor": "string", "wave": "string", "stratum": "string",
   "verdict": "clean | minor | major", "defect_tags": ["factual_error"], "note": "string",
   "honeypot": 0, "honeypot_defect": "string | null", "audit_seed": 1, "created_at": "ISO 8601"}}
```

Mapping onto `hand_history_schema.md` (**adopted by that spec in the v1.3 resolution**; the right-hand column lists what it had to change, R16; the
`hh` library, not this spec, writes the DDL):

| Record field(s) | Stored in | Change needed in `hand_history_schema.md` |
|---|---|---|
| decision identity, displayed trace | `reasoning` (one row per `action_id`): `think_full` = the displayed think block, `think_original` = the original when overridden or regenerated, `reasoning_kind`, `public_summary`, `summary_leak_ok`, `verifier_version` | `reasoning` gains `status`, `template_id`, `display_mode`, `prompt_hash_display`, `claims_schema_version`, `live_flags_json`, `r_faithful`, `hard`, `n_est`, `n_unverifiable`, `n_uncovered`, `flags_json` |
| `role = original` / `displayed` | implied: `think_original IS NOT NULL` means an original exists; `status` says why | none beyond the row above |
| `completion` | `decision_payloads.raw_output_zstd` | none |
| `prompt_hash`, `prompt_version` | `decision_payloads.prompt_zstd` (hash computed on write) and `bot_decisions.prompt_version` | `decision_payloads` gains `prompt_hash` |
| `menu_id`, `stack_depth_bb` | the decision's existing menu reference and `solver_audit` depth columns, and inside the blob | none |
| `u_pct` | `bot_decisions.rng_k` | none |
| truth blob (`blob_hash`) | `decision_payloads`: new `truth_blob_zstd` (zstd of the canonical JSON bytes) and `truth_blob_hash` | both columns; `canon.perm` travels inside the blob (R10) |
| `ClaimResultRecord` | `claim_checks` (`idx` = position, `claim_text` = the surface, `claimed_value`, `tool_value`, `verdict`) | `claim_type` gains the 14 types plus `dangling` and `overflow`; `verdict` is **stored upper case** (`PASS`, `FAIL`, `UNVERIFIABLE`, `EST`, `EST_UNSCORED`; the lower-case `verified` / `contradicted` mapping of the earlier draft is dropped); new columns `src`, `code`, `band`, `err`, `tol_json`, `wrapper_id` |
| `VerifyRecord` summary | `reasoning` counters: `n_claims` = ClaimResults, `n_verified` = PASS, `n_contradicted` = FAIL (AT-08 keeps them equal to the `claim_checks` counts); `r_faithful` is the score of 8.1, **not** `n_verified / n_claims` | redefine `n_verified` / `n_contradicted` and the `r_faithful` sentence of section 5.2 of that spec |
| `OverrideRecord` | `reasoning.override_applied`, `override_reason`, `llm_action_json`, `think_after_override = 'regenerated'`, and new `override_json` for the rest (`also`, `ev_loss_bb`, `threshold_bb`, `solver_tolerance_bb`, `regen_template`) | `override_reason` enum becomes `ILLEGAL`, `OUT_OF_SUPPORT`, `EV_LOSS`; Tier B `ILLEGAL` is an override; `fallback_*` stays for Tier A and for a missing `SolverResult` (Tier A cannot override) |
| `AuditLabel` | new table `audit_labels` (columns as the record, `PRIMARY KEY (trace_id, auditor, wave)`), not readable by the UI | the table and its exclusion from the `v_ui_*` surface |
| reveal | `v_ui_faith` (new; segments, chips, truth: the same gate as `think_full`) and `v_ui_claims`; the endpoint reads views only | the view; PT-17 extended |

A normal bot decision is one displayed trace; an override or a display regeneration is a displayed trace plus the
original in `think_original` (`think_after_override = 'regenerated'`). **Training-role traces** (dataset rows,
`role = 'training'`) and their blobs are **not** stored in the hand-history DB: they live in the dataset store
beside the spot row (`spot_schema_v1.md` `reasoning.think`; blob in a sidecar `truth/<blob_hash>.json.zst` or a
zstd column). Storage estimate (TBD-spike): about 9 KB per compressed blob (5.3), so 40k-300k spots is about
0.4-2.7 GB; whether dataset blobs are stored or recomputed on load (the blob is a pure function of the spot, the
stored ranges and the oracle result) and the zstd level are decided by the spike, with recompute-on-load as the
fallback; every dataset row stores `blob_hash` either way.

Mapping test A-37: create the `hh` schema with the R16 changes from scratch, insert one override scenario
(original and displayed think blocks, claim rows, override record) and one display-regeneration scenario (no
override), read both back through `v_ui_faith` and `to_chips`, and assert that the CHECK constraints reject an
unknown `override_reason`, an unknown verdict and a `status` outside the enum.

### 12.2 Python API (`claims` package; normative types in `claims/types.py`)

**Module graph (R17, D16).** The pure evaluator lives in the leaf package `features/handeval`: `cat`, hand class,
outs, draws, texture words, rank-pair and made-hand class membership (`combos`), nut classes, `canon_cards`,
`fmt.pct_half_up` (4.6 item 1; `claims.fmt.pct_half_up` re-exports it, so the prompt builder can import either).
`features/handeval` imports nothing from `claims` and nothing from the other `features/` modules. `claims`
imports `features.handeval`, `quantise_mix` (R20) and `numpy`, and **does not import `features.equity`,
`features.range_buckets` or the range tracker**: equity and ranges are injected through the two interfaces
below, so no import cycle is possible. The prompt builder (`agent/prompt.py`) imports `features.handeval` and
`claims.fmt`. Test A-51 checks the import graph.

```python
@dataclass(frozen=True)
class RangeState:
    order: Literal["oracle_1326"]
    villain_w1326: np.ndarray   # float64[1326], villain posterior weights, >= 0, any scale; board- and hero-dead
                                # combos may be nonzero: build_truth_blob zeroes and normalises them
    hero_w1326: np.ndarray      # float64[1326], hero's range as villain models it; feeds range_share.hero only

@dataclass(frozen=True)
class EquityResult:
    value: float                # float64 fraction in [0, 1]
    method: str                 # "exact_enum" | "mc_N"
    samples: int | None; seed: int | None; sigma: float

class EquityService(Protocol):  # implemented by features/equity (R17, R18)
    def equity(self, hero_hole: str, board: Sequence[str], villain_w1326: np.ndarray, *,
               method: Literal["exact_enum", "mc"], samples: int | None, seed: int | None) -> EquityResult: ...
```

`equity_vs_class[c]` is `equity(...)` on `villain_w1326` restricted to the members of class `c` (membership from
`features.handeval`), with the same method, samples and seed as `equity_vs_range`.

| Function | Contract |
|---|---|
| `parse_completion(text, layout='full') -> ParsedTrace` | steps 0-3 of 5.1 with the strict action parser; `layout` is `full` or `pick` (2.3 rule 4); pure, no truth |
| `parse_action_lenient(text) -> LenientAction` | the lenient parser of 2.6 item 7 for live play: `{ok, action_id, noncanonical, reason}`; never raises |
| `prompt_facts(prompt_text) -> PromptFacts` | inverse of the prompt builder; round-trip test with the builder; **never raises**: a malformed prompt returns a `PromptFacts` with `parse_flags` and `has_solver = None` |
| `build_truth_blob(state, ranges, equity, oracle_result, printed, canon) -> TruthBlob` | section 5.3. `state: SpotState` is the engine state (hero hole, board, `game` as in 5.3); `ranges: RangeState`; `equity: EquityService`; `oracle_result: SolverResult \| None`; `printed: PromptFacts` of the prompt actually shown; `canon: {perm, raw}` |
| `verify_trace(parsed, prompt_facts, truth_blob, label_action=None) -> VerifyResult` | steps 4-6; derives the mode from `prompt_facts` and the layout from `parsed.layout`; `label_action` is the action id the JSON action must equal: the dataset label for training rows, the played action for a regenerated display block, `None` for model output (then only the `chosen_action` claim is compared) |
| `score(result) -> float` | section 8.1 (defined for every completion, including short-circuit codes) |
| `live_checks(prompt_facts, completion, solver_view, game_legal) -> LiveResult` | section 1 row F: `{action_id, flags, override_reason, final_action, summary_replaced}`; lenient parse, solver check, mix consistency (grammar only), summary filter; a latency alarm is a metric, never a switch |
| `leak_filter(summary, public_state, played_action_id) -> LeakResult` | section 7; `public_state := {street, board, game}` (7 intro) |
| `to_chips(parsed, result, reveal, canon) -> dict` | section 10 (remaps cards for display with `canon`) |
| `render_think(prompt_facts, truth_blob, label_action, k, template_id=None) -> ThinkRender` | section 12.5 |
| `regen_for_final_action(prompt_facts_table, truth_blob, played_action) -> completion` | Tier C template, section 11 |
| `solver_view(result) -> SolverView` | section 4.8 (calls the imported `quantise_mix`) |
| `legal_id(entry) -> str`, `pct_half_up(x) -> int`, `canon_cards(s) -> str` | sections 2.6, 4.6, 2.4 |

Types:

| Type | Fields |
|---|---|
| `ParsedTrace` | `layout`, `think_body`, `action_obj`, `action_id`, `wrappers: list[Wrapper(id, surface, line)]`, `claims: list[Claim]`, `claims_line`, `scan_text`, `wrapper_map: list[(line, scan_start, id, surface_len)]` (`scan_start` global in `scan_text`), `label_len: list[int]` (including the trailing space), `line_scan_start: list[int]`, `line_display_start: list[int]`, `trace_flags: list[str]`, `prose_tokens`, `claims_tokens` (character-proxy counts, 12.4) |
| `Claim` | `id, t, src, a: dict, v` (normalised object of 2.4) |
| `PromptFacts` | see the field table below |
| `TruthBlob` | the JSON of 5.3 |
| `ClaimResult` | `claim_id, type, src, status, code, band, claimed, truth, err, tol: {kind, value}` (kinds: section 10) |
| `LeakResult` | `passed: bool, rules: list[str]` |
| `Token` | `text, offset` (global in `scan_text`), `line` |
| `VerifyResult` | `claims: list[ClaimResult], uncovered: list[Token], trace_flags, r_faithful, verifier_version` |
| `LiveResult` | `action_id: str \| None, flags: list[str], override_reason: str \| None, final_action: str, summary_replaced: bool` |

`PromptFacts` fields (the grammar of every block is owned by `prompt_template_v1.md` section 4, which is
normative for block text; this table fixes the parsed types, units and the claim types each field feeds; the
machine form is `claims/schemas/prompt_facts_v1.json`):

| Field | Type and unit | Source block | Feeds |
|---|---|---|---|
| `spec` | `{prompt_v: str, menu: str, depth: int, claims: str, solver: 0\|1}` | `[SPEC]` | mode, `menu_id` |
| `has_solver` | `bool \| None` (`None` on a parse failure) | `[SPEC]` and presence of `[SOLVER]` (a mismatch is a parse flag) | mode rules |
| `game` | `{blinds: (int,int), start: int, hero: 'SB'\|'BB', stack_hero, stack_villain, eff, pot, to_call: int chips, street: str}` | `[GAME]` | `game_fact`, `spr`, `pot_odds` cross-check |
| `cards` | `{hero: str (canon_cards order), board: list[str]}` (row frame) | `[CARDS]` | `card` |
| `history` | `list[HistLine{street, cards, actions: list[{who, verb, to\|add, pct\|x}], pot_after: int\|None}]` | `[HISTORY]` | `game_fact/street_action` cross-check |
| `features` | `{class: str, made, high, draws: list[str]\|None, outs: int\|None, equity: int (0-100), pot_odds: int\|None (percent), spr: Decimal (1 decimal), board_high, suits, paired: bool\|None, straight_possible: bool\|None, fd_blockers: int}` | `[FEATURES]` | `class`->`hand_class(pre169)`, `made/high/draws`->`hand_class`, `outs`->`outs`, `equity`->`equity`, `pot_odds`->`pot_odds`, `spr`->`spr`, `board_high/suits/paired/straight_possible`->`card` texture |
| `ranges` | `{villain, hero: {n: int, buckets: dict[str,int]}}` (integer percents summing to 100; the bucket enum is the list of 2.5) | `[RANGES]` | `range_pct` |
| `opponent` | `None` for `[OPPONENT] none`, else `{hands: int, vpip: int, pfr: int, f2cbet: (int, n)}` (each may be `None` for `n/a`) | `[OPPONENT]` | `opponent_stat` (reserved) |
| `legal` | `list[LegalEntry{id, verb, amount: int\|None, add: int\|None, pct\|x}]` in printed order; `id = legal_id(entry)` | `[LEGAL]` | action ids |
| `solver` | `None` or `{acc: Decimal, entries: list[{id, freq: int, ev: Decimal}]}` (`ev` has two decimals, R6) | `[SOLVER]` | `solver_mix`, `solver_ev` |
| `rng_k` | `int` 0..99 (read as two digits, never via float) | `[RNG]` | `chosen_action` |
| `equity_meta` | `{method, seed, samples}` as recorded by the prompt builder (R18) | builder side channel (not printed) | TOOL_DRIFT |
| `parse_flags` | `list[str]` | n/a | `PROMPT_UNPARSEABLE` |

Constants for statuses and codes live in `claims/codes.py` (5.4).

All functions are pure and deterministic. Versions: `claims_schema_version = claims_v2`;
`verifier_version = <semver>+<sha256[:8] of the source hash below>`. **Source hash (platform independent):** the
file set is `claims/**/*.py` (tests excluded) plus `claims/lexicon_v1.yaml`, `claims/tolerances.yaml` and
`claims/types.yaml`; the files are taken in sorted POSIX relative-path order, read as bytes with every `\r\n`
replaced by `\n` (Windows checkouts must not change the hash), and the hash is `sha256` over the concatenation of
`path + "\0" + normalised bytes` for each file, with UTF-8 paths. `.gitattributes` carries
`claims/** text eol=lf`. Any change that can alter a verdict (a lexicon or tolerance edit, or a code change in
the evaluator, lexicon matching or scoring) changes the hash; the file `claims/VERSION` holds the semver, and a CI
check fails when the hash differs from the committed `claims/SOURCE_HASH` without a `claims/VERSION` change in
the same commit (a pure refactor takes a patch bump). A minor-version change re-runs the audit set. Test A-52
asserts the hash is identical for an LF and a CRLF copy of the tree.

### 12.3 Hand-history additions (for the hand-history spec)

Store per bot decision (the mapping of 12.1): raw completion, `truth_blob` (by hash and body), the verifier result
(counters, `r_faithful`, flags, claim rows), the `override` record and `live_flags`, the prompt text hash (and the
display-mode hash), `menu_id`, `stack_depth_bb`, `u_pct`, `canon.perm` (inside the blob), `template_id`,
`claims_schema_version` and `status`. These are needed for after-hand chips, post-hand audit and replay (D8).
Every dataset row also carries the versioned bet menu (shared decision 2): `menu_id` is in the row, the trace
record and `truth_blob`.

### 12.4 `claims/tolerances.yaml` schema (every value is TBD-spike; changes bump `verifier_version`)

| Key | Default | Unit | Used by |
|---|---|---|---|
| `k_max` | 10 | claims | 2.3, 8 |
| `claims_parse_cap` | 64 | claims | 2.3, 5.5 |
| `credit_cap` | 2 | passes per type | 8.1 |
| `hard_penalty` | 0.5 | score | 8.1 |
| `uncovered_cap` | 5 | tokens | 8.1 |
| `n_floor` | 4 | claims | 8.1 |
| `no_reasoning_factor` | 0.5 | factor | 8.1 |
| `w_f` | 0.1 | bb | 8.2 |
| `drift.equity`, `drift.range_pct` | 0.02 | fraction | 5.3 contract item 6 (independent recomputation only; same-computation equity is compared exactly) |
| `equity.mc_samples`, `equity.mc_sigma_max` | 10000, 0.005 | samples, fraction | 5.3 (live flop `mc_N`) |
| `est.equity_abs` | 0.05 | fraction | 3 |
| `est.range_pct_abs` | 0.03 | fraction | 3 |
| `est.mix_tv` | 0.15 | TV | 3 |
| `est.bad_multiple` | 2 | x tol | 3 |
| `spr.abs` | 0.05 | ratio | 4.1 |
| `eff_stack_bb.abs` | 0.005 | bb | 4.1 |
| `blocker.removes_abs` | 0.01 | fraction | 4.1 |
| `ev_decimals` | 2 | decimals | 4.1, 4.8 |
| `min_weight` | 1e-4 | weight | 12.5 (live weighted combo), 4.7 |
| `prose_max_tokens`, `claims_max_tokens` | 300, 260 | tokens | D10 |
| `token_counter` | `chars` | enum (`chars`, or `tokenizers` for offline checks) | 5.1 |
| `prose_chars_per_token`, `claims_chars_per_token` | 2.5, 2.0 | characters per token (conservative proxy; set from A-32) | 5.1 |
| `completion_max_chars` | 8000 | chars | 5.1 |
| `summary_max_chars`, `summary_max_words` | 200, 30 | chars, words | 7.1 |
| `verify_latency_ms`, `blob_latency_ms`, `live_check_ms`, `to_chips_hand_ms` | 20, 100, 5, 500 | ms | 1, A-50 |
| `latency.slack` | 3 | x baseline (A-50 fails above `limit * slack` and alerts above `limit`) | A-50 |
| `live_input_cap_chars` | 2000 | chars | 1 row F, 5.5 |
| `duplicate.live_summary` | `none` | enum (`none`, `template`; `template` needs plan-owner confirmation) | 10, R14 |
| `audit.pilot_spots`, `audit.pilot_extension_spots` | 200, 100 | spots | 9 |
| `judge_programmatic_frac`, `judge_sample` | 0.05, 500 | fraction, traces | 6 (optional: absent when no judge is configured) |
| `judge.recall_min`, `judge.false_flag_max` | 0.90, 0.05 | fraction | 6 (optional, as above) |
| `judge.drop_points` | 5 | points | 8.2, 13 (optional, as above) |
| `classifier_pp`, `classifier_logloss` | 3, 0.01 | pp, nats | 7.3 |
| `summary_fp_fallback` | 0.30 | rate | 7.1 |
| `audit.criterion1_ub` | 0.04 | CP upper bound | 9 |
| `audit.honeypot_human_recall`, `audit.honeypot_verifier_recall` | 0.90, 0.95 | fraction | 9 |
| `audit.kappa_min`, `audit.judge_recall_min`, `audit.teacher_pass_min` | 0.6, 0.80, 0.70 | kappa, fraction | 9 |
| `override.illegal_max`, `override.support_ev_max` | 0.005, 0.05 | rate | 11 |
| `override.alert_multiple` | 2 | x evaluation rate | 11 |
| `mix_consistency_min` | 0.99 | rate | 13 |

### 12.5 Template interface (programmatic reasoning and summaries)

Owner of the template library (cross-spec resolution v1.3): `prompt_template_v1.md` sections 5.1 to 5.4 (`agent/prompt.py`: the facts, read, claims and summary builders, `render_completion` in the five-line layout); it is the **one generator of stored `think_full` for all tiers** (D14). `solverbot_mvp.md` section 8 (`explain.render`, `tpl_v1`, `render_public`) is only an optional UI expansion rendered from the same facts, never stored as `think_full` and never in training. This spec fixes the interface and the tests; the template bodies are not repeated here.

- `render_think(prompt_facts, truth_blob, label_action, k, template_id=None) -> ThinkRender{think_body,
  template_id, variant, claims}`. Pure. It emits the five-line layout of 2.3 rule 4 with wrappers and the
  claims line, the `mix` line from `[SOLVER]` (table rows, tag `(solver)`) or from the hidden solver mix (blind
  rows, tag `(estimate)`), and the `draw:` line from `k`. Its output must pass `verify_trace` with zero FAIL,
  UNVERIFIABLE, UNCOVERED and zero trace flags.
- **Template id registry**: the builder template ids of `prompt_template_v1.md` 5.1 (a programmatic row's `template_id`, for example `turn_mixed_v1`) plus `tierc_v1` and `tierc_v1_pick` (section 11, the same builders applied to the played action); the id is stored in
  `trace.template_id`.
- **Mandatory claim list** per decision context (the template may add claims up to K_max; the blocker rule is
  in the last row):

  | Context | Mandatory claims besides `solver_mix` and `chosen_action` |
  |---|---|
  | any street | `card` (hero); `card` (board) when a board exists; `hand_class` (preflop `pre169`); `equity` (printed `[FEATURES]` value) |
  | facing a bet | `pot_odds` |
  | budget | at most six base claims in the priority order of `prompt_template_v1.md` 5.1 (K_max 10 minus `solver_mix`, `chosen_action` and two `solver_ev`); `game_fact` `street_action`, `game_fact` `pot`, `spr` and `outs` enter only as that budget allows |
  | blind row | no `solver_ev` claim; `solver_mix` is `est` and the mix line is tagged `(estimate)` |
  | blocker claims | emitted only for a class that has at least one live weighted combination (`weight >= min_weight`); `removes` is always `est` and hedged |

- **Summary templates**: the summary builder of `prompt_template_v1.md` 5.4 (`render_public` is a call to it); every template id has a golden rendering and passes section 7 (A-25).
- Tests: A-20 (zero failures over 10,000 templates), A-46 (one golden think body per (`template_id`, variant),
  reusing the `solverbot_mvp.md` AT-06 fixtures; the golden text is reviewed by hand once, then frozen).

## 13. Metrics and gates reported per model version

| Metric | Definition | Gate |
|---|---|---|
| Claim pass rate | PASS / (PASS + FAIL + UNVERIFIABLE), by type, by mode | reported |
| Hard contradiction rate | FAIL of hard codes per 1,000 claims (one threshold for every hard type, table and blind mode) | <= 1 per 1,000 (0.1%, TBD-spike) for Tier B display and for promotion; 0 in training data |
| Uncovered rate | `uncovered_rate` = uncovered tokens / traces (same unit everywhere, including 8.2) | <= 0.05 per trace (TBD-spike) |
| Est accuracy | mean `tv` for the mix; band shares for other est types; reliability diagram of stated mix vs solver mix | reported (feeds the plan's mixed-node KL gate, not a separate gate) |
| Action consistency | share of eval completions that parse and satisfy JSON action id == `chosen_action` action == `inverse_cdf(k, stated mix)` | >= 99% (`mix_consistency_min`, TBD-spike) for promotion; 100% enforced in training data; the live `mix_inconsistent` rate is reported |
| Judge pass rate | share of the 500-trace sample with verdict `pass` | no more than `judge.drop_points` (5, TBD-spike) below the SFT baseline |
| Summary leaks | filter rejection rate on raw model summaries, classifier test result | classifier test passes |
| Override rate | section 11 | targets in section 11 |
| Mean claims per trace | collapse monitor | within 75% of SFT baseline |
| Truncation and format | `truncation_rate`; live `format_noncanonical`, `mix_inconsistent`, `live_mix_unparsed` rates (section 11 rule 6) | `truncation_rate` <= 0.5% (TBD-spike); the others reported |

## 14. Acceptance tests

Scenario S1 = section 2.2. Scenario S2 = the same board where villain bets 825 into the 1,250 pot (hero faces
a bet): `G.pot` 2,075, `outstanding_bet` 825, `pot_before_outstanding` 1,250, `to_call` 825, stacks behind
19,375 (hero) and 18,550 (villain), effective 18,550, SPR 8.94, required equity 28.45%. Scenario S3 (preflop,
hero SB with Ah Qd, `AQo`, to act first): pot 150, `outstanding_bet` 50, `pot_before_outstanding` 100, to_call
50, stacks behind 19,950 (hero) and 19,900 (villain), effective 19,900, SPR 132.67, required equity 50 / 200 =
25%. Scenario S4 (preflop, hero SB with 7h 7d after opening to 250 and facing a BB 3-bet to 800): pot 1,050,
`outstanding_bet` 550, `pot_before_outstanding` 500, to_call 550, stacks behind 19,750 (hero) and 19,200
(villain), effective 19,200, SPR 18.29, required equity 34.375% -> `34%`.

Scenario S5 (facing a raise; S1 up to the turn, then villain checks, hero bets 825 (66%), villain raises to
2,063 = 2.5 x 825 = 2,062.5 rounded half up): hero Ah Qd, board Ks 9h 4c Ts, `G.actions` for the turn
`villain check`, `hero bet to 825 (pct 66)`, `villain raise to 2063 (pct 43)`. Hero street total 825, villain
2,063: `G.pot` = 1,250 + 825 + 2,063 = 4,138, `outstanding_bet` 1,238, `pot_before_outstanding` 2,900, `to_call`
1,238, stacks behind 18,550 (hero) and 17,312 (villain), effective 17,312, SPR 17,312 / 4,138 = 4.18, required
equity 1,238 / 5,376 = 23.03% -> `23%`.

Scenario S6 (synthetic, stack-asymmetric, not reachable under the v1 equal-stack reset; built directly as a
`truth_blob`): river, hero Ah Qd, board Ks 9h 4c Ts 2d, pot before villain's bet 1,000, villain bets 3,000
all-in (a `bet` entry with `all_in = true`), hero has 1,200 behind: `G.pot` 4,000, `outstanding_bet` 3,000,
`to_call` 1,200, refund 1,800, matched pot 2,200, required equity 1,200 / 3,400 = 35.29% -> `35%`, effective
stack 0, SPR 0.00.

Tests live in `tests/claims/`. **CI tests** are deterministic, offline and GPU-free. **Nightly / manual gates**
need a network, a paid API, human time or a large cached file; they store a report. The Qwen chat template is
vendored in `tests/fixtures/` with its hash; the tokenizer files are cached by hash for the nightly job only
(`verify_trace` itself never loads a tokenizer, section 5.1 step 5).

### 14.1 Infrastructure and contract tests

| ID | Class | Test |
|---|---|---|
| A-01 | CI | Template round-trip with the vendored `chat_template.jinja` (`jinja2`): `[user, assistant(reasoning_content, content)]` renders to the golden file; splitting on `</think>` returns the original think body (no leading/trailing whitespace) and JSON; exactly one `<think>`; with `enable_thinking=True` (the production setting) the generation prompt ends in `<think>\n`; the unset form is rendered only to document that the template then also ends in `<think>\n` (never used); with `enable_thinking=False` it contains an empty think block and the parser returns `NO_THINK`; the sha256 of the vendored template equals the hash pinned in `models/spec_params.json` (a mismatch fails the test). |
| A-02 | CI | Prompt-facts round trip: for 1,000 random states, `prompt_facts(build_prompt(state))` equals the state's facts at printed precision; 50 malformed prompts (missing block, wrong tag, `solver=1` without `[SOLVER]`) return `parse_flags` and `has_solver=None` and never raise. |
| A-03 | CI | Schema sync: `claim_v2.json`, the wire-array schema, `records_v1.json` and the generated copies of the tables 4.1, 5.4 (including the `hard_if_prompt` / `hard_if_est` columns) and 12.4 (`docs/specs/generated/claims_tables.md`) are generated from `types.yaml` / `codes.py` / `tolerances.yaml`; generated == committed; the key sets of the tables in this spec equal the yaml key sets; every type has a registered verifier and >= 1 positive and 1 negative test. |
| A-04 | CI | Table-driven code coverage: one mutated input per code of 5.4 (e.g. nested wrapper -> `P_NESTED`; `{c1\|a {c2\|b}}`; repeated id -> `P_DUP_ID`; wrapper split across a newline -> `P_NEWLINE`; stray `{`, `\|`, `}`, `<` or `>` -> `P_STRAY_BRACE`; a missing or reordered label, or `mix (solver)` in a blind prompt -> `P_LAYOUT`; no/two claims lines; invalid claims JSON; 65 claims -> `P_CLAIMS_JSON`; 11 claims -> `P_K_MAX`; no `solver_mix` -> `P_NO_MIX`; unknown type -> `U_BAD_ARGS`; est claim without a hedge word -> `F_NO_HEDGE`; stated mix missing a legal id -> `F_MIX_KEYS`; est error in (tol, 2 tol] -> `EST_NEAR`; 8,001 characters -> `P_TOO_LONG`; a prose line over `prose_max_tokens` by the character proxy -> `THINK_TOO_LONG`; non-ASCII -> `P_NON_ASCII`; a prompt without `[RNG]` -> `PROMPT_UNPARSEABLE`; `claims: []` -> `P_NO_MIX` and `P_NO_CHOSEN`, not a short circuit; `outs` or a texture claim on a preflop state -> `U_BAD_ARGS`; a `chosen_action` with no structurally valid `solver_mix` -> `U_NO_TRUTH`; a `pick`-layout trace parsed as `full` -> `P_LAYOUT`). Each produces exactly its code, its level and status, and its `hard_if_prompt`, `hard_if_est` and reject flags from 5.4 (read from `codes.py`): an `F_BINDING` or `F_SOURCE` on an `est` claim is soft, on a `prompt` claim hard; `F_ILLEGAL_ACTION`, `F_MIX_KEYS`, `F_MIX_SUM` and the three geometric blocker codes are hard on an `est` claim too; the draw-line mutations `u=0.62 k=61`, a wrong `(first cum above n)` number and a changed `cum` list give `F_BINDING`. |
| A-05 | CI | Determinism: `verify_trace` and `live_checks` run twice on the same input give identical output; no network, no wall-clock dependence (a slow call changes no result: the test runs the live checks under an injected clock that jumps by 10 s and compares the output with the normal run). |

### 14.2 Per-type positive and negative examples (S1 unless noted)

Claims are written as normalised objects; surfaces are shown as wrapper text.

| ID | Claim (wrapper surface -> claim JSON) | Mode | Expected |
|---|---|---|---|
| A-06a | `Ks 9h 4c Ts` is `two-tone` -> `{"t":"card","a":{"p":"texture"},"v":"two-tone"}` | any | PASS |
| A-06b | same with `monotone` | any | FAIL `F_VALUE` |
| A-06c | same with `one-tone` | any | UNVERIFIABLE `U_UNKNOWN_TERM` |
| A-06d | a different state with turn board `Ks Qs 4s Ts`: `monotone` | any | PASS (4.4: `m = n = 4`); the same word on S1's board FAIL |
| A-06e | turn board `Ks Qs 4s Td`: `three-flush` PASS (`m = 3 < n = 4`), `monotone` FAIL; flop `Ks Qs 4s`: `three-flush` FAIL, `monotone` PASS | any | as stated |
| A-06f | S1: `board K-high` PASS; `board A-high` FAIL `F_VALUE`; `wet` PASS; `dry` FAIL `F_VALUE` (connected); `connected` PASS; `draw-heavy` UNVERIFIABLE `U_UNKNOWN_TERM` | any | as stated |
| A-06g | river board `Ks Qs 4s Ts 2h` (`n = 5`, `m = 4`): `four-flush` PASS, `three-flush` FAIL `F_VALUE`, `monotone` FAIL `F_VALUE`, `flush possible` PASS; turn board `Ks Qs 4s Ts` (`n = m = 4`): `four-flush` FAIL, `monotone` PASS. **Parity with the prompt builder:** for every board shape of 3-5 cards (all suit-count patterns and street lengths) exactly one of the five suit words holds and it equals the output of the prompt builder's `suits` function (imported by the test) | any | as stated |
| A-06h | a texture claim (`two-tone`, `board K-high`) on a preflop state or a 2-card board; a `card` board claim on a preflop state | any | UNVERIFIABLE `U_BAD_ARGS` |
| A-07a | `Ah Qd` -> `{"t":"card","v":"AhQd"}` | any | PASS |
| A-07b | `Ad Qd` with `v:"AdQd"` | any | FAIL `F_VALUE` |
| A-07c | surface `Ah Qd` with `v:"AdQd"` | any | FAIL `F_BINDING` |
| A-07d | `Ks 9h 4c Ts` as `board` | any | PASS |
| A-08a | `pot 1250` -> `{"t":"game_fact","a":{"p":"pot"},"v":1250}` | any | PASS |
| A-08a2 | `pot 1,250` (comma-grouped) | any | UNVERIFIABLE `U_UNKNOWN_TERM` |
| A-08b | `pot 1520` | any | FAIL `F_VALUE` |
| A-08c | `villain called a 75% flop bet` -> street_action `call`, `pct` 75, `street` flop | any | PASS |
| A-08d | same with `hero called a 75% flop bet` | any | FAIL `F_VALUE` (hero bet; villain called) |
| A-08e | surface `villain called a 75% flop bet` with claim `who: hero` | any | FAIL `F_BINDING` |
| A-08f | `effective stack 193.75 bb` -> `eff_stack_bb` 193.75 PASS; `effective stack 194 bb` | any | FAIL `F_VALUE` |
| A-08g | `hero is in position` on S1 (turn) PASS; `villain is in position` FAIL `F_VALUE`; on S3 (preflop) `hero is out of position` PASS and `hero is in position` FAIL | any | as stated |
| A-08h | S6: `villain went all-in for 3000 on the river` -> street_action `allin` (a `bet` entry with `all_in`) | any | PASS; S5: `villain raised to 2063 (43%) on the turn` PASS, `(42%)` FAIL `F_VALUE` |
| A-09a | `ace-high, no pair` -> `{"t":"hand_class","a":{"made":"no_pair","high":"A"}}` | any | PASS |
| A-09b | `top pair` for the same state | any | FAIL `F_VALUE` |
| A-09c | `gutshot` -> `draws:["gutshot"]` | any | PASS |
| A-09d | `flush draw` -> `draws:["flush_draw"]` | any | FAIL `F_VALUE` (only two hearts are visible: Ah and 9h) |
| A-09e | `ace-high, no flush draw` -> `absent:["flush_draw"]` | any | PASS |
| A-09f | `ace-high, no gutshot` -> `absent:["gutshot"]` | any | FAIL `F_VALUE` |
| A-09g | paired-board cases of the golden table: `7h 7d` on `Ks Kd 2c` claimed `pocket_under` | any | FAIL `F_VALUE` (it is `two_pair`) |
| A-09h | `air` on S1 (hero has a gutshot) FAIL `F_VALUE`; the bare word `pair` UNVERIFIABLE `U_UNKNOWN_TERM`; `plays the board` for `2h 2d` on `Ks Kd Kh 9s 9c` PASS; the same phrase for `3c 4d` on `As Ad Kc Kd 2h` FAIL `F_VALUE` (the 4 kicker improves the board's hand) | any | as stated |
| A-10a | `4 outs to a straight` -> `{"t":"outs","a":{"target":"straight"},"v":4}` | any | PASS |
| A-10b | `8 outs to a straight` | any | FAIL `F_VALUE` |
| A-10c | `10 outs to a pair or better` -> `target: pair_or_better` | any | PASS (3 A + 3 Q + 4 J) |
| A-10c2 | `6 outs to a pair with a hole card` -> `target: hole_pair` | any | PASS (3 A + 3 Q) |
| A-10c3 | `6 outs to a pair or better` | any | FAIL `F_VALUE` |
| A-10d | `outs` on a river state | any | FAIL `F_NO_CARDS_TO_COME` |
| A-10e | A re-computation of every value in the 4.5 table with PokerKit (`StandardHighHand` on 5-7 card sets) as an independent evaluator equals the claim verifier's `outs` | any | PASS |
| A-11a | `equity 29%` -> `{"t":"equity","v":0.29}` with printed 29% and truth 0.288 | any | PASS |
| A-11b | `equity 45%` with printed 29% | any | FAIL `F_VALUE` |
| A-11c | `equity 18% vs top_pair` as `src:"prompt"` | any | FAIL `F_SOURCE` |
| A-11d | same with `src:"est"`, truth 0.18, claimed 0.20 | any | EST, band `in_tol` (err 0.02 <= 0.05) |
| A-11e | same with claimed 0.35 (err 0.17 > 2 x 0.05) | any | EST band `bad` (`EST_BAD`): a soft FAIL in `r_faithful`; rejected at data time |
| A-11e2 | same with claimed 0.25 (err 0.07 in (0.05, 0.10]) | any | EST band `near` (`EST_NEAR`): excluded from `r_faithful`; rejected at data time |
| A-11f | surface `equity 12% vs top_pair` with `a.vs.class = "flush_draw"` and `src:"est"` (class-conditional equity is `est` in both modes) | any | FAIL `F_BINDING` (soft, as the claim is `est`); and an unwrapped ` vs top_pair` after a wrapper `{c8\|equity 12%}` leaves `top_pair` `UNCOVERED` |
| A-11f2 | the same surface and claim with the default `src:"prompt"` | any | FAIL `F_SOURCE` (hard; the check order of 4.1 reaches `F_SOURCE` before `F_BINDING`, A-42) |
| A-12a | S2: `pot odds 28%` -> `{"t":"pot_odds","a":{"facing":true,"call":825,"pot":2075},"v":0.28}` (required 825 / 2,900 = 28.45%) | any | PASS |
| A-12b | S2: `pot odds 33%` | any | FAIL `F_VALUE` |
| A-12c | S1: `pot odds 25%` with `facing:true` | any | FAIL `F_NOT_FACING` |
| A-12d | S2 with `pot: 1250` in `a` | any | FAIL `F_VALUE` (`pot` must equal `G.pot` = 2,075) |
| A-12e | S5 (facing a raise, outstanding 1,238, pot 4,138): `pot odds 23%` | any | PASS; `pot odds 27%` FAIL `F_VALUE` (outstanding misread as villain's whole street total 2,063: refund 825, matched pot 3,313, 1,238 / 4,551 = 27.2%) |
| A-12f | S6 (short-stack call, to_call 1,200, matched pot 2,200): `pot odds 35%` (1,200 / 3,400 = 35.29%) | any | PASS; `pot odds 23%` (the unrefunded pot 4,000: 1,200 / 5,200 = 23.08%) FAIL `F_VALUE` |
| A-13a | `SPR 15.5` -> `{"t":"spr","v":15.5}` | any | PASS |
| A-13b | `SPR 15.6` | any | FAIL `F_VALUE` |
| A-13c | S2: `SPR 8.94` PASS; `SPR 15.5` FAIL (SPR uses the stacks behind and the pot including the outstanding bet); S5: `SPR 4.18` PASS | any | as stated |
| A-14a | `villain top_pair 12%` -> `{"t":"range_pct","a":{"class":"top_pair"},"v":0.12}` | any | PASS |
| A-14b | `villain top_pair 35%` | any | FAIL `F_VALUE` |
| A-14c | `villain flush_draw 9%` as `prompt` (est-only class, not printed) | any | FAIL `F_SOURCE`; as `est` with truth 0.09: EST `in_tol` |
| A-15a | `Qd blocks QJ` -> `{"t":"blocker","a":{"card":"Qd","blocks":"QJ"}}` (geometric: QJ is non-empty and Qd is in its combos) | any | PASS |
| A-15a2 | `Qd blocks QJ (removes 25%)` -> `removes: 0.25`, `src:"est"` (truth 4/16 from `range_vector_pre_hero`) | any | EST `in_tol`; the same with `src:"prompt"` FAIL `F_SOURCE`; `src:"est"` without `removes` UNVERIFIABLE `U_BAD_ARGS` |
| A-15b | `Ad blocks the nut flush` -> `{"t":"blocker","a":{"card":"Ad","blocks":"nut_flush"}}` (v1 error; hero holds Ah) | any | FAIL `F_CARD_NOT_HELD` |
| A-15c | `Ah blocks the nut flush` -> `{"t":"blocker","a":{"card":"Ah","blocks":"nut_flush"}}` (board has two spades, no flush possible: the class is empty) | any | FAIL `F_IMPOSSIBLE_CLASS` |
| A-15d | `Qd blocks AK` -> `{"t":"blocker","a":{"card":"Qd","blocks":"AK"}}` (Qd is not in AK combos) | any | FAIL `F_VACUOUS_BLOCKER` |
| A-15e | hero `As 7d`, board `Ks 9s 4s 2h Jc`: `As blocks the nut flush (removes 100%)` (`src:"est"`; every nut-flush combination contains the As, so the share is 1.0 and hero's own card removes it all) | any | EST `in_tol`; the claim without `removes` PASS (this is the case the old range-vector design could not verify) |
| A-16a | `QJ makes a straight` -> `{"t":"combo","a":{"combo":"QJ","makes":"straight"}}` | any | PASS |
| A-16a2 | `QJ makes a straight (12 combos)` PASS (16 minus the 4 containing the hero's Qd); `(16 combos)` | any | FAIL `F_VALUE` |
| A-16b | `87 makes a straight` | any | FAIL `F_VALUE` (87 plus Ks 9h 4c Ts has no straight) |
| A-16c | `check 45, bet:825 55, allin:19375 0` -> `solver_mix` | table | PASS |
| A-16d | `check 40, bet:825 60, allin:19375 0` | table | FAIL `F_VALUE` |
| A-16e | same as A-16c with `src:"prompt"` | blind | FAIL `F_SOURCE` |
| A-16f | `check 40, bet:825 60, allin:19375 0`, `src:"est"` (truth 45/55/0, tv 0.05) | blind | EST, band `in_tol` |
| A-16g | `check 10, bet:825 10, allin:19375 0` (sums to 20) | any | FAIL `F_MIX_SUM`; `check 45, bet:825 54, allin:19375 0` (99) also `F_MIX_SUM` |
| A-16g2 | `check 45, bet:825 55` (missing `allin:19375`); keys in a different order; `bet:900 100` | any | FAIL `F_MIX_KEYS`, `F_MIX_KEYS`, `F_ILLEGAL_ACTION` |
| A-16h | `check EV 3.61 bb` as `solver_ev` | blind | FAIL `F_FORBIDDEN_MODE` |
| A-16i | `bet:825 is +0.03 bb over check` -> `solver_ev` `delta` 0.03 (printed 3.64 vs 3.61); `check EV 3.61 bb` value | table | PASS |
| A-16i2 | `bet:825 is +0.04 bb over check`; `bet:825 is +0.00 bb over check` | table | FAIL `F_VALUE` (exact at two decimals) |
| A-16i3 | `bet:825 is -0.03 bb over check` (sign contradicts `over`); `check EV 3.6 bb` (one decimal) | table | UNVERIFIABLE `U_UNKNOWN_TERM` |
| A-16j | `bet:825 is +0.4 bb over check` (v1 style exploit delta) | table | UNVERIFIABLE `U_UNKNOWN_TERM` (one decimal); `+0.4 bb` unwrapped is `UNCOVERED` |
| A-17a | `u=0.61 k=61; cum: check 45, bet:825 100, allin:19375 100; pick bet:825 (first cum above 61)` with mix 45/55/0 and `[RNG]` 0.61 | any | PASS |
| A-17b | same with the `pick` id `check` (and `a.action` `check`) | any | FAIL `F_VALUE` |
| A-17c | `u=0.45 k=45; ...` (k = 45), mix 45/55/0 | any | PASS only if the picked action is `bet:825` (interval `[lo, hi)`) |
| A-17d | `u=0.44 k=44; ...` (k = 44) | any | PASS only if the picked action is `check` |
| A-17e | JSON `{"action":"check","amount":null,...}` after a think block claiming `bet:825` | any | trace flag `ACTION_MISMATCH` (hard, counted once); the `chosen_action` claim itself is PASS |
| A-17f | claimed action not in `[LEGAL]` (`bet:900`) | any | FAIL `F_ILLEGAL_ACTION` |
| A-17g | `u=0.6 k=60` or `u=0.610 k=61` (not exactly two decimals) | any | UNVERIFIABLE `U_UNKNOWN_TERM`; `u=0.62 k=61` (digits disagree with `k`) and `u=0.62 k=62` with `[RNG]` 0.61 FAIL `F_BINDING` |
| A-17h | `cum:` list that differs from the running sums of the `solver_mix` claim; or `(first cum above 62)` with `k=61` | any | FAIL `F_BINDING` (both) |
| A-17i | a `chosen_action` claim in a trace whose `solver_mix` claim is (1) missing, (2) `F_MIX_SUM` (sums to 99), (3) `F_MIX_KEYS`, (4) `U_BAD_ARGS`, (5) at position 11 beyond K_max | any | `chosen_action` UNVERIFIABLE `U_NO_TRUTH` in all five (soft; the mix keeps its own code; no `cum`/`u` check runs); the required-claim counts still use all parsed claims, so (5) has no `P_NO_MIX` |
| A-18a | `vpip 71% (n=212)` -> `{"t":"opponent_stat","a":{"stat":"vpip","n":212},"v":0.71}` (reserved type, verifier-supported) | any | PASS |
| A-18b | `vpip 81% (n=212)` | any | FAIL `F_VALUE` |
| A-18c | `folds to c-bets 38% (n=47)` PASS; `(n=48)` | any | FAIL `F_VALUE` |
| A-18d | `vpip 71% (n=212)` on a prompt whose block is `[OPPONENT] none`; `3-bet 12% (n=40)` (phrase not in the stat lexicon) | any | FAIL `F_NOT_IN_PROMPT`; UNVERIFIABLE `U_UNKNOWN_TERM` |

### 14.3 Pipeline, scoring and display tests

| ID | Class | Test |
|---|---|---|
| A-19 | CI | Binding: wrapper surface `92%` with claim `v: 0.29` -> FAIL `F_BINDING`. Orphan claim (no wrapper) is flagged `U_ORPHAN`; dangling wrapper -> `U_DANGLING`. |
| A-20 | CI | Coverage: prose `villain has a flush draw` unwrapped -> `UNCOVERED`; prose `hero has the nuts` -> `UNCOVERED`; unwrapped `check`, `pot`, `river` -> no uncovered; unwrapped `75%`, `equity`, `bet:825` and `half` -> `UNCOVERED`; the section labels never reach the scan. 10,000 programmatic templates (including S3, S4 and S5) produce zero FAIL, UNVERIFIABLE and UNCOVERED, zero trace flags, no `{`, `\|`, `}` outside wrappers and the claims line, no `<` or `>` anywhere in the think body, and no sentence starting with `As`/`Ad`/`Ah`/`Ac`. |
| A-21 | CI | Mode matrix: in a blind row, a `solver_ev` claim, a `solver_mix` with `src:prompt`, and a prompt-sourced claim that is not prompt-derivable each fail; an `est` mix does not fail. In a table row, `src:est` on `solver_mix` fails with `F_SOURCE`. An `est` class equity with band `bad` is a soft FAIL (not hard); an `est` on a `blocker` claim without `removes` is `U_BAD_ARGS`, a `prompt` blocker with `removes` is `F_SOURCE`. |
| A-22 | CI | Quantisation. **Pinned generator** (`tests/claims/ref/quant_ref.py`, seed 20261016): the number of actions `n` uniform in 2..6, the frequencies drawn from Dirichlet(alpha) with alpha in {0.3, 1, 3} (equal shares of the 100,000 mixes), plus the hand-written heavy-tailed fixtures (0.3349 / 0.3349 / 0.3302 -> 34 / 33 / 33) and the adversarial fixtures of `spot_schema_v1.md` T3 run through the single `quantise_mix` (4.8): the rounded mix is integers summing to exactly 100 with ties to the earlier action; for every action `abs(mix_pct/100 - freq) < 0.01` and the TV distance is `< 0.01 * floor(n/2)` (**the only normative numbers**); over `k` in 0..99 each action is selected exactly `mix_pct[i]` times; the test does **not** assert that `freq < 0.005` implies `mix_pct = 0` (it does not, D4a). A mean-case information report (not a gate) records, per `n` and per alpha, the share of grid draws whose label differs from the label under the exact unrounded CDF (reference figures of D4a, from this generator: 0.5% / 1.0% / 1.5% / 2.0% / 2.5% for n = 2..6; TBD-spike) and the share of `freq < 0.005` actions rounded up to 1; the soft check is `share <= 0.55 * (n - 1)` percentage points. A breach does not fail the build; it is the input of the dataset check D5 of `spot_schema_v1.md` and of the `mix_res = 1000` fallback decision of D4. |
| A-23 | CI | Score: the worked examples of 8.1 reproduce exactly via `score()` on synthetic `VerifyResult`s (the expected values are in `tests/claims/ref/score_cases.json`, produced by the independent reference script `score_ref.py`); every row of the non-parsing table of 8.1 (each short-circuit code -> 0.0 and no `ClaimResult`s; each other flag -> scored normally with no extra penalty); adding 20 true `card` claims to a trace does not raise `r_faithful` (padding uses a synthetic result, since a real trace is capped at K_max); a trace with 12 claims scores only the first 10 and counts 2 extra as UNVERIFIABLE `overflow`; one prompt-sourced hard FAIL lowers `r_faithful` by >= 0.5 relative to the same trace without it. |
| A-24 | nightly/manual | Judge calibration: the seeded-defect set `tests/claims/defects_v1.jsonl` (built by the six injectors, 200 traces) meets the section 6 thresholds with the live judge; CI replays cassettes only. |
| A-25 | CI | Leak filter: all P1-P10 pass and all N1-N27 are rejected (with the listed rule ids); a property test inserts, into random clean summaries, hero's actual cards, a draw name, a first-person pronoun, **every rank word in the singular followed by `-high` or ` high`, and every rank word in the plural and in the possessive** (`ace`, `aces`, `ace's`, ..., `ten`, `tens`, `ten's`, ..., `two`, `twos`, `two's`), and every mutation is rejected unless the descriptor is a verified board descriptor (the singular counting word without `-high` is allowed and has its own positive case, P3); `3-bet`, `4-bet` and `c-bet` neither trigger L6 nor L9. A-25b: template summaries are identical across hero hands for a fixed public state and action. A-25c: for 1,000 pairs of hero hands on one public state in a duplicate session, the live channel carries no model text (default) and, with `duplicate.live_summary = template`, the shown summaries of the two legs are byte-identical. The classifier test of 7.3 runs on the synthetic fixture in CI and on the stored summary corpus nightly. |
| A-26 | CI | Override and display. **Tier B:** a forced EV-loss override produces a displayed completion whose `chosen_action` equals the played action, banner text present (including `REGEN_NOTE`), original trace stored as `overridden` and verified; an `ILLEGAL` completion (lenient parse failure, or an illegal id) produces an override with reason `ILLEGAL`; a completion truncated at `max_new_tokens` is `ILLEGAL` and counts in `truncation_rate`; an action id with no entry in the solver result is `ILLEGAL`; an out-of-support all-in (S1) gives reason `OUT_OF_SUPPORT` with `also: ["EV_LOSS"]` and `ev_loss_bb` 15.01 (from unrounded EVs: a 0.34 bb loss against threshold 0.3 overrides, a 0.30 bb loss does not); **veto threshold from the result:** with a `SolverResult` of tolerance 0.2 bb the threshold is `veto_threshold_bb` as given, 0.4 bb for `k = 2` and 0.6 bb for `k = 3`, so a 0.5 bb loss overrides under `k = 2` and does not under `k = 3` (the code never recomputes `k`); a model whose JSON action contradicts its own stated draw but is in support and within tolerance is **not** overridden: the LLM action is played, `mix_inconsistent` is logged, the display is regenerated (`tierc_v1_pick` when the played id differs from `inverse_cdf(k, solver mix)`, `tierc_v1` otherwise), the original trace is stored with `status = regenerated`, the `Note (draw mismatch)` banner and `REGEN_NOTE` are shown, and a blind prompt shown with a table-mode block carries `display_mode = table` in the chip header; a `mix` surface that fails its regex, ids that are not the legal ids in order, or a sum other than 100 log `live_mix_unparsed` and do not override; a draw surface whose `cum` list or `pick` id disagrees with the stated mix logs `mix_inconsistent` even when the JSON action equals the inverse CDF; the regenerated block uses the same `u` and is verified against the table-mode re-render; the displayed `public_summary` is the template summary (a model summary describing the old action is replaced). **Tier A:** a `mix_inconsistent` Tier A completion is played unchanged, nothing is regenerated, `status = display_blocked`, the live display shows only the `public_summary`, the think block is shown only in coach mode with the draw-mismatch banner and no `REGEN_NOTE`; an `ILLEGAL` Tier A output takes the fallback path, not the override path. |
| A-26b | CI | Layouts: the `tierc_v1_pick` block parsed with `layout='pick'` verifies clean (four lines `facts`, `read`, `mix (solver)`, `claims`; no `P_NO_CHOSEN`; `ACTION_MISMATCH` compares the JSON action with `label_action`, the played action; an illegal or different JSON action gives `ACTION_MISMATCH`); the same text parsed with `layout='full'` gives `P_LAYOUT` and `P_NO_CHOSEN`; a `full` trace parsed with `layout='pick'` gives `P_LAYOUT`. |
| A-27 | CI | Chips and reveal. Corpus `tests/claims/build_corpus.py` (fixed seed): 250 template traces over the S1-S6 families plus 250 mutated copies, each mutated by one injector drawn from nine (the six honeypot injectors of section 9 and three injectors that write one claim bare, among them the cases A and B of section 10 rule 4); `to_chips` output matches `verify_trace` claim for claim (status, claimed, truth, tolerance kind and value); wrappers are absent from displayed text; the reveal rule is tested on an **exhaustive truth table over the 16 reachable combinations** of (`in_progress`, `duplicate`, `pair_complete`, `coach`, `showdown`) (`pair_complete` implies `duplicate` and not `in_progress`; `showdown` implies not `in_progress`), expecting `held` (423) iff `duplicate` and not `pair_complete`, else `none` iff `in_progress`, else `coach` iff `coach`, else `showdown` iff `showdown`, else `none`; a showdown hand of an incomplete duplicate pair is 423; an unknown id is 404; **the live channel in a duplicate session carries no model text until the pair completes** (default `duplicate.live_summary = none`) and carries the template summary only, never a model summary, with `template`; in a non-duplicate session it carries `public_summary` only; the endpoint reads only `v_ui_*` views (PT-17); the two worked offset examples of section 10 rule 4 reproduce exactly (`15.5` -> 52, `equity` -> 166 and `29%` -> 173 on the table fixture), including an uncovered token after the third wrapper; the same hand replayed after a `features/` change shows identical chips (uses stored `truth_blob`). |
| A-28 | CI | Rounding and tolerance edge cases: truth 0.385 -> the builder prints `39%` (half-up); a prompt-sourced claim of `39%` PASSes, `38%` and `37%` FAIL `F_VALUE`; SPR 15.55 passes and 15.56 fails (tolerance 0.05 + 1e-9 in `Decimal`); opponent stat truth 0.615 prints `62%` and the verifier uses the same `pct_half_up` helper; `pct_half_up(numpy.float64(0.385)) == 39`, `pct_half_up(numpy.float32(0.385))` raises `TypeError`, `pct_half_up(0.288) == 29`. |
| A-29 | CI | Chat template: the verifier rejects a completion containing two `</think>` or any `<think>` (`P_BAD_FRAME`); accepts a completion with Windows line endings after normalising `\r\n`; rejects a think body with leading/trailing whitespace at data time (`P_WS`). |
| A-30 | CI | Rejection policy: a teacher trace with one FAIL is rejected and re-requested at most twice; the spot is skipped after the third failure and the skip is counted in the pilot report. |
| A-31 | CI | Spec fixtures: the `trace-example-table` and `trace-example-blind` blocks of section 2.2, extracted from this file, parse and verify against `s1_truth.json` with zero FAIL, UNVERIFIABLE and UNCOVERED and zero trace flags, `r_faithful` = 1.0 for the table example (claim types: card 2, game_fact 2, spr 1, hand_class 1, outs 1, equity 1, solver_mix 1, chosen_action 1 -> credit 2+2+1+1+1+1+1+1 = 10, den 10, reasoning claims present); the blind example has one `EST` (`in_tol`) and `r_faithful` 1.0 (the excluded est leaves num 9, den 9); the generated chip documents equal the golden files of section 10. |
| A-32 | nightly | Budget and throughput: with the pinned Qwen3.5 tokenizer, the canonical examples' prose lines and claims lines are measured against `prose_max_tokens` and `claims_max_tokens`; a **worst-case fixture** (river spot facing a bet, stated mix with five actions, `hand_class` with two draws and an `absent` item, one `blocker` with `removes`, 10 claims; 662 characters by the reference script) and the longest claim fixtures are measured the same way and must either fit the caps or switch to the compact form of 2.4 (the test reports which); tokens per second and end-to-end seconds per decision are measured with the pinned serving stack on the 5070 Ti and compared with the 80-150 tokens/s assumption of D10; the measured characters-per-token ratios are written back into `tolerances.yaml` (`prose_chars_per_token`, `claims_chars_per_token`) and the measured numbers into D10 and section 2.2. K_max and the caps stay (TBD-spike) until this test has run. |
| A-33 | CI | Preflop fixtures. S3: `AQo` -> `{"t":"hand_class","a":{"made":"pre169","label":"AQo"}}` PASS; `AQs` FAIL `F_VALUE`; `QAo` `U_UNKNOWN_TERM`; `pot odds 25%` (50 / 200) PASS; `SPR 132.67` PASS, `SPR 133` FAIL (0.33 > 0.05). S4: `77` PASS; `pot odds 34%` PASS (34.375% half-up), `35%` FAIL; `SPR 18.29` PASS, `SPR 19.7` FAIL. A preflop trace with none of {PASS `hand_class(pre169)`, PASS `pot_odds` (facing), PASS `range_pct`, PASS `opponent_stat`} gets `NO_REASONING_CLAIM`. `pre169` on a postflop state and a postflop `made` on a preflop state are `U_BAD_ARGS`; so are, on S3, an `outs` claim, a texture claim, a `card` board claim and a made-hand blocker class (`Qd blocks straights`), while `spr`, `pot_odds`, `game_fact` and a rank-pair blocker (`Qd blocks QJ`) are valid preflop. |
| A-34 | CI | Evaluator and taxonomy: the custom `cat()` equals PokerKit on 60,000 random 5/6/7-card hands; `tests/claims/golden_hands.jsonl` (>= 300 states; seed table 4.3, including the `plays_board` and kicker-only rows) matches `made`, `high`, `board_paired`, `draws`; brute-force property test on 5,000 random flop/turn states: every `outs` target equals enumeration with PokerKit as the independent evaluator (5-7 card sets); every enum member of the phrase table 4.3 has at least one phrase and a golden positive and negative. |
| A-35 | CI | Fuzz: 10,000 random and adversarial strings, each < 50 ms, no exception, always a coded result. |
| A-36 | CI | Lexicon: the 50-string adversarial set (10 categories of 5: spaced, hyphenated, plural, case variants, unicode lookalikes, number words, bucket ids, action ids, rank pairs, behaviour words; `expected_uncovered` flags) is matched exactly (the counting-word gap is recorded as X-49 with `expected_uncovered = false` and a note); the clean-prose false-positive rate <= 1%. |
| A-37 | CI | Mapping (12.1): the `hh` schema with the R16 changes creates from scratch; an override scenario (original and displayed think blocks, claim rows with `est`, `est_unscored`, `dangling` and `overflow` types, override record) and a regeneration scenario insert and read back through `v_ui_faith` and `to_chips`; CHECK constraints reject an unknown `override_reason`, an unknown verdict and a `status` outside the enum; `n_verified` and `n_contradicted` equal the `claim_checks` counts (AT-08). |
| A-38 | CI | Oracle adapter: for a recorded `SolverResult` fixture, `solver_view` equals the printed `[SOLVER]` block (`mix_pct`, `ev_bb` rounded half-up to `ev_decimals`), `in_support` equals `SolverResult.in_support` (including an action with `0 < freq` and `mix_pct = 0`, which is in support), and `veto_threshold_bb` equals `SolverResult.veto_threshold_bb`. The `spot_schema_v1.md` T3 fixtures (`[0.145, 0.145, 0.71] -> [15, 14, 71]`, `[0.004, 0.996] -> [0, 100]`, `[0.29, 0.71] -> [29, 71]`) are run once through the dataset path (printed strings) and once through the live path (a `SolverResult` with the same float64 values), and both give the same `mix_pct`, the same `[SOLVER]` block and the same `inverse_cdf` for every `k`. |
| A-39 | CI | Blob: `truth_v1.json` validates the S1-S6 blobs and the row-frame S1 fixture; every enum member has an entry (blocker for both hero cards); both range vectors present; equity contract test of 5.3 (unweighted / replicated ranges, 3 sigma); `blocker[Qd][QJ]` recomputed from `range_vector_pre_hero` is 0.25 for a uniform vector. |
| A-40 | CI | Action parser: duplicate keys, `"amount": 825.0`, `"amount": "825"`, `"amount": true`, a non-null amount on `check`, a null amount on `bet`, a missing `amount` key, wrong key order, extra spaces (non-canonical dump), a BOM, trailing text, `NaN` each give `P_BAD_JSON`; `{"action":"allin","amount":19375,...}` maps to the id `allin:19375`; `legal_id` maps `bet 825 (66%)` -> `bet:825`, `allin 19375` -> `allin:19375`, `call 825` -> `call`; a call that spends the whole stack keeps the id `call`; ids in surfaces and claims contain no commas. A `public_summary` of 201 characters, of 31 words, or with a non-ASCII character parses and is `SUMMARY_LEAK` (L8), not `P_BAD_JSON`. |
| A-40b | CI | Lenient parser (live play): five variants of a legal object (spaces after separators, key order `public_summary` first, newlines, tabs, all three combined) are `P_BAD_JSON` for the strict parser and accepted by `parse_action_lenient` with `noncanonical = true`, giving the same action id; duplicate keys, a wrong key set, `"amount": 825.0`, `"amount": "825"`, a non-null amount on `check`, a null amount on `bet`, `NaN`, a missing `</think>` and a truncated object fail the lenient parser and are `ILLEGAL` in `live_checks`; a non-canonical legal object is **not** an override and logs only `format_noncanonical`. |
| A-41 | CI | Live path: a model output whose summary has a hero card or a bet amount different from the played one has its summary replaced by the template (action unchanged); `mix_inconsistent` is detected from the `mix` and `draw` surfaces and the prompt `[RNG]` without a truth blob, including a surface `u` or `k` that differs from `[RNG]`, a `cum` list that differs from the running sums of the stated mix, and a `pick` id that differs from the inverse CDF; a surface that fails its anchored regex, ids that are not the legal ids in order, or a stated sum other than 100 set `live_mix_unparsed` (grammar only: the same input gives the same flag under any clock); the live check reads at most `live_input_cap_chars` characters; a 5,000-character think block gives the same flags as its first 2,000 characters. |
| A-42 | CI | Check order: a claim that fails several checks gets the single code of the first failing check in the order of 4.1 (for example a blind `solver_ev` claim with `src:prompt` and a wrong value is `F_FORBIDDEN_MODE`; an `est` equity with a binding mismatch is `F_BINDING`, not `EST_BAD`). |
| A-43 | CI | Row frame: for all 24 suit permutations of S1 (cards in claims, wrappers, blob and prompt permuted together) `verify_trace` gives identical statuses, codes and `r_faithful`; `s1_canon_truth.json` (hero `AdQs`, board `Kc 9d 4h Tc`, `canon.perm = hsdc`, `canon.raw` set) verifies the row-frame trace, and `to_chips` remaps every card token of `text`, `surface`, `claimed` and `truth` back to the raw frame; a raw-frame trace against the row-frame blob fails `F_VALUE` on cards (the frames must not be mixed). |
| A-44 | CI | Audit statistics: a unit test recomputes the Clopper-Pearson numbers of section 9 (0/100 -> 3.62%, 1/100 -> 5.45%, 1/150 -> 3.66%, 0/80 -> 4.51%, 0/91 -> 3.97%, 45/50 lower 78.2%) and the two-stage acceptance probabilities (0.59, 0.23, 0.026 at 1%, 2%, 4%). |
| A-45 | CI | Injectors: each of the six honeypot injectors of section 9 is a pure function (same seed, same output); the verifier-detected types produce exactly the expected code; the prose-adding injectors produce zero uncovered tokens (coverage self-check). |
| A-46 | CI | Template goldens: one golden think body per (`template_id`, variant) of the `tpl_v1` registry plus `tierc_v1` and `tierc_v1_pick`, each passing `verify_trace` clean and the leak filter. |
| A-47 | CI | Reasoning-claim predicate (5.1 step 5, one predicate for the flag and the x0.5 factor of 8.1): a trace whose only non-structural claims are `card`, `game_fact`, `pot_odds` with `facing:false` and a no-pair no-draw `hand_class` gets `NO_REASONING_CLAIM`; the same trace with a PASS `equity` does not; a trace whose only reasoning claim is an `equity` **FAIL**, or an `est` class equity in `in_tol`, gets the flag **and** the factor 0.5 (the `score()` of both cases equals the formula of 8.1 with the factor applied). |
| A-48 | CI | Layout: the five-line layout of 2.3 rule 4 (`P_LAYOUT` for each deviation, including `mix (solver)` against a blind prompt); `scan_text` excludes labels and the claims line; the canonical example yields zero uncovered tokens. |
| A-49 | CI | Chip contract: for S1-S6 the builder derives `outstanding_bet`, `pot_before_outstanding`, `to_call`, `refund`, `effective`, SPR and every `pct` in `G.actions` as stated in 4.6 and section 14. |
| A-50 | nightly | Latency (every budget of section 1, on the target machine, limits from `tolerances.yaml`): `verify_trace` p95 over the 500-trace corpus <= `verify_latency_ms`; `live_checks` <= `live_check_ms`; `build_truth_blob` with a precomputed range state and the lookup evaluator <= `blob_latency_ms`; `to_chips` on a hand of 8 decisions <= `to_chips_hand_ms`. The gate is relative to a stored baseline with the slack `latency.slack` (a regression above `limit * slack` fails, above `limit` alerts), because the absolute figures are (TBD-spike) guesses until the first run. |
| A-51 | CI | Import graph (R17, D16): `features.handeval` imports neither `claims` nor any other `features` module; `claims` does not import `features.equity`, `features.range_buckets` or the range tracker; `claims.fmt.pct_half_up is features.handeval.fmt.pct_half_up`; `build_truth_blob` runs with a stub `EquityService` and a stub `RangeState` and nothing else from `features/`. |
| A-52 | CI | Source hash: the `verifier_version` hash is identical for an LF checkout and a CRLF checkout of `claims/` (the test rewrites the tree with `\r\n` and recomputes), changes when one byte of a `.py`, `lexicon_v1.yaml`, `tolerances.yaml` or `types.yaml` changes, and is independent of the file system order. |

### 14.4 Stage 0a deliverables for the tests (files and provenance)

| File | Content and provenance |
|---|---|
| `tests/claims/ref/score_ref.py`, `score_cases.json` | independent re-implementation of 8.1 and its outputs for the worked examples (A-23) |
| `tests/claims/ref/quant_ref.py` | the pinned generator of A-22 (action count uniform in 2..6, Dirichlet alpha in {0.3, 1, 3}, seed 20261016; calls the imported `quantise_mix`) and the per-`n` report behind the D4a figures |
| `tests/claims/ref/sizes.py`, `worst_case_claims.json` | character counts of the canonical fixtures (claims line 479 / 490 characters, prose 376) and the worst-case claims fixture of A-32 (662 characters) |
| `tests/claims/build_corpus.py` | the 500-trace corpus of A-27 (250 template traces, 250 mutated copies, fixed seed) |
| `tests/claims/ref/taxonomy_ref.py` | the hand-class, outs and draw prototype behind 4.3 and 4.5 |
| `tests/claims/ref/cp_ref.py` | Clopper-Pearson bounds and the two-stage acceptance probabilities (A-44) |
| `tests/claims/ref/bruteforce.py` | the named independent brute-force evaluator for A-34: PokerKit `StandardHighHand` over `itertools.combinations` of 5-7 cards |
| `tests/claims/golden_hands.jsonl` | >= 300 states (including the `nut_straight` case of 4.7: board `Jh Th 9c` gives the 16 `KQ` combinations) generated by the reference evaluator; **60 hand-verified** by the project owner (including every seed row of 4.3) and **240 cross-checked** against PokerKit hand categories |
| `tests/claims/adversarial_v1.jsonl`, `clean_prose.jsonl` | the 50 adversarial strings (A-36) and the >= 200-sentence clean corpus, written by hand from the templates and the pilot |
| `tests/claims/golden/s1_chips_table.json`, `s1_chips_blind.json` | generated by `to_chips`, reviewed by hand once, then frozen |
| `tests/claims/fixtures/s1_truth.json`, `s1_canon_truth.json`, `s2` ... `s6` | truth blobs of the scenarios of section 14 |
| `claims/schemas/prompt_facts_v1.json`, `claims/schemas/truth_v1.json`, `claims/schemas/records_v1.json`, `claims/judge/judge_v1.md`, `claims/VERSION`, `claims/SOURCE_HASH`, `.gitattributes` (`claims/** text eol=lf`) | the machine form of the 12.2 `PromptFacts` table (the prompt spec's builder test imports it), the blob schema of 5.3, the record shapes of 12.1, the judge rubric and serialisation of section 6, the version files of 12.2 and the line-ending rule of the source hash |
| `docs/specs/features.md` (**not written yet; open dependency, R17**) | the features spec that owns `features/handeval`, `features/equity`, `features/range_buckets` and the range tracker, and adopts the `RangeState`, `EquityResult` and `EquityService` interfaces of 12.2 and the equity method rule of 5.3 |

## 15. Open questions

1. Think-length and latency: the claims line is estimated at 240 / 245 tokens for the canonical fixtures at the
   conservative proxy of 2.0 characters per token (D10, 2.2) and at about 330 tokens for the worst-case fixture,
   which does not fit the 260-token cap. Does the 4B model still produce 8-10 claims reliably, which lines need the
   compact form, and does the latency (about 4-8 s at about 620 completion tokens, D10) hold at the assumed 80-150
   tokens/s? Fallbacks: compact mode (drop `a` fields that the surface determines), or lower K_max. A-32 and A-50
   decide.
2. Is `{cN|...}` wrapping learned reliably at 4B? If the uncovered rate stays high after SFT, switch the
   prose to a constrained template for the checkable parts and keep free text only for the connective
   sentences.
3. Cross-check items R1-R21 of section 0.1 (think layout, JSON keys, claim count, draw grammar already shared,
   EV decimals and convention, summary limit 200, duplicate live channel, PLAN amendment text, hand-history
   ownership, module ownership, equity method, `claims_v2`, `quantise_mix`, strict versus lenient parsing) must be
   adopted by the sibling specs. The prompt spec must also import `claims.fmt.pct_half_up` (or
   `features.handeval.fmt.pct_half_up`), expose every `PromptFacts` field of 12.2 and import `quantise_mix`.
4. **Closed in v1.3.** EV printed in `[SOLVER]`: two decimals (R6), adopted by `prompt_template_v1.md` 4.10; the printed EV is `ev_gross_bb` (fold = 0) and `oracle_api.md` D8 names the split with `ev_net_bb`; `SolverView.ev_convention` is frozen to `'from_node'`, so the S1 numbers (3.61 / 3.64 / -11.37) stand.
5. **Closed in v1.3 (method), open (numbers).** Equity truth on the flop: exact enumeration needs about 1.07e6 showdowns per hero hand against a full range
   (about 0.5 s at 2e6/s). This spec settles the consistency question (printed equity and blob equity come from
   one computation, one method per `prompt_v`, R18, 5.3); still open: the `features/` evaluator's real
   throughput, the value of N (10,000 is a guess at sigma <= 0.5 point), and the spike's exact-versus-`mc_N` decision (the train/serve skew of about 1 point of the earlier draft is removed by the one-method rule).
6. Should `est` claims other than the mix ever enter a reward as a calibration bonus? Held out of v1 to avoid
   rewarding guesses; v1 only penalises `bad` estimates. Revisit after the first calibration curves.
7. Judge model and budget depend on PLAN decision 4 (teacher provider and spend cap). With a zero budget the
   no-judge fallback table of section 6 applies (criterion 4 waived, J1-J4 and J7 on the audited sample only); the
   owner must confirm that this weaker gate is acceptable for the teacher traces.
8. The preflop reasoning-claim set (5.1 step 5) and the preflop equity claim need the preflop spec's class
   labels and equity-realisation definition; preflop claim coverage is minimal (cards, pre169, pot, SPR, odds,
   mix, chosen action, range share) until then. Section 9 now audits 15 preflop traces in the zero-defect stratum
   because this family is the least defined.
9. Token measurement (D10, A-32) and the golden file of >= 300 hands need Stage 0a work (tokenizer download and
   a hand-checking session); this spec carries a 25-row seed table and proxy sizes only (section 14.4).
10. Hugging Face trace dataset: whether its reasoning text can be converted into wrapped claims at all, or
    whether it is only usable as a source of spots and labels. Decide after the 40-trace audit stratum.
11. Duplicate and human-session logging: where does `truth_blob` live for decisions made in a hidden-pair
    duplicate session so that chips can be produced after the pair completes (assumed: the same hand-history
    row, `decision_payloads.truth_blob_zstd`, access gated by the `held` reveal state)? The live channel in a
    duplicate session carries no model text by default (R14, shared decision 8); whether the optional
    `duplicate.live_summary = template` mode is wanted is the plan owner's call under PLAN decision 7.
12. The `rank_pair` coverage pattern also matches two-digit numbers (`44`); these are flagged as uncovered even
    when harmless. Accepted for v1 (conservative); revisit if the clean-prose false-positive rate (A-36)
    exceeds 1%.
13. The est-only fine classes of `features/range_buckets` (v1 seed `flush_draw`, `straight_draw`) and the
    `connected`/`wet`/`dry` thresholds are inherited from the siblings; confirm them in the features spec, and
    whether `draw-heavy` should get a definition or stay banned.
14. Counting words (`one` ... `twelve`) are not in the coverage lexicon (a known gap, J2) and singular counting
    words are allowed in the leak filter (7.1 L3); decide after the uncovered-rate data whether to add them for
    the programmatic strata only.
15. **Ratification of D4.** The integer draw is a deviation from shared decision 5 that three specs already
    assume. The plan owner must accept the PLAN 4.4 amendment text of R15 or choose the `mix_res = 1000`
    fallback before the Stage 0a freeze; a refusal costs a `prompt_v` bump and no other change here.
16. Dataset truth blobs: store (about 9 KB zstd each, 0.4-2.7 GB for 40k-300k spots) or recompute on load, and the
    zstd level; the recompute path needs the stored ranges and oracle results to be retained (12.1).
17. The tolerated hard-flag asymmetry: an `est` claim that is wrong in form (illegal id, keys, sum, impossible
    blocker) is a hard contradiction while a wrong estimate is soft (5.4). Confirm after the first SFT traces that
    the model does not learn to avoid `est` claims altogether.

## Sources read for this spec

- `E:\projects\holdem-llm-bot\docs\PLAN-REVIEW.md` (verified review, 26 amendments; wins over PLAN.md) and
  `E:\projects\holdem-llm-bot\PLAN.md` (sections 4.3, 4.4, 4.5, 6, 9 read for background; the file was being
  rewritten while this revision was made, so only the review and the shared decisions were treated as
  authoritative).
- Sibling specs read for the reconciliation of section 0.1 (re-read line by line for the third review round):
  `docs/specs/prompt_template_v1.md` (P2/P3, 3.2 rule 6, 3.3 decoding table, 4.6 `suits` and `pot_odds`, 4.8
  `public_summary` limits, 4.10 `[SOLVER]` and its regex, 4.12 `DRAW` regex and 5.1, section 13 items 5, 7 and
  11); `docs/specs/spot_schema_v1.md` (4.4 `canon.perm`, 5.1 row frame, 6.1 `mix_pct` algorithm and fixtures T3,
  6.2 EV convention, 7 item 7 declared deviation, 12 `think` field); `docs/specs/oracle_api.md` (D8, D11,
  section 5 `SolverResult`, `freq` derivation, `veto_threshold_bb`, 9.3 step 7, T22); `docs/specs/solverbot_mvp.md`
  (section 7 item 5, section 8 template library, 8.6 texture definitions and public vocabulary, 8.7 claim path
  map); `docs/specs/hand_history_schema.md` (the `reasoning`, `claim_checks`, `decision_payloads` DDL, section
  5.2, section 9 disclosure table, PT-17, AT-08).
- Qwen3.5-4B `chat_template.jinja`, read verbatim with curl on 2026-10-16:
  https://huggingface.co/Qwen/Qwen3.5-4B/raw/main/chat_template.jinja (assistant-turn block lines 89-104,
  generation-prompt tail, `reasoning_content|trim`); the `enable_thinking` default conflict is recorded in
  `prompt_template_v1.md` section 1.
- PokerKit 0.7.7 (installed locally): `StandardHighHand.from_game_or_none`, `hand.entry.label.value` strings
  (all nine categories observed), the behaviour for fewer than five cards (returns `None`), and
  `pokerkit.analysis.calculate_equities` (signature as listed in 5.3; Monte Carlo sampling);
  https://github.com/uoftcprg/pokerkit/tree/main/pokerkit.
- postflop-solver pinned clone `E:\projects\holdem-llm-bot\third_party\postflop-solver`
  (commit 9d1509fe5077d019825f833eed04b16d342dfda1): `src/game/interpreter.rs` functions `strategy`, `equity`,
  `expected_values`, `expected_values_detail` (state and cache preconditions as in 4.8),
  `normalized_weights`, `cache_normalized_weights`; `src/game/base.rs` (`private_cards`); `src/utility.rs`
  (`compute_exploitability`).
- Reference computations behind the numbers in 4.3, 4.5, 4.6, 5.3, 8.1, 9 and A-22 (re-run while applying the
  second review round: Clopper-Pearson bounds and two-stage acceptance probabilities, the 1.07e6 / 4.6e4
  showdown counts, the S5 and S6 chip arithmetic, the canonical claims-line length, `pct_half_up` on numpy
  input; and, in the third round, the prose and claims character counts of the fixtures with the new draw
  line (376 / 479 / 490), the 662-character worst-case claims line, the two display-offset examples of section
  10, the `nut_straight` golden (board `Jh Th 9c`, 16 `KQ` combinations, PokerKit 0.7.7), and a seeded
  quantisation simulation per action count and alpha with exact-decimal largest remainder on 6-decimal strings): a custom category evaluator checked against PokerKit on 60,000 random hands, an outs/taxonomy
  prototype, the `r_faithful` calculator and a largest-remainder quantisation simulation.
