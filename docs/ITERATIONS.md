# Riverlab validation log

## Working rules

Use E:/projects/holdem-llm-bot and its .venv/Scripts/python. Keep changes local.
The owner requested continued improvement and new validation methods during a two-day absence.
Check the conversation before each run. Stop if the owner returns or cancels.
Keep the original data and all best checkpoints. Do not commit, push, or start paid jobs.
Do not use the final test split to tune, select, compare or improve candidates.
Read only train and validation data for experiments. Keep external audit-only rows separate.
The original final split contains four flop classes and has already been inspected.
Any future independent release evaluation needs fresh unseen groups.
No use of real-money tables or live third-party poker accounts.

## First working release

- GPU policy trained on 636,416 decisions. The 79,552 validation decisions span 11 flop classes.
- A Qwen3-0.6B adapter learned action probabilities on 9,458 local examples.
- The Windows app uses a compact policy and cached Qwen estimates. The solver grades drills.
- Five external samples yielded 312,412 unique audit records. See SOURCES.md for each source.
- The human tendency model uses a separate human-only subset. See OPPONENTS.md.
- A local simulation completed 500 paired deals with two scripted opponent types.
- Both desktop and phone-width browser checks covered play, review, practice, ranges and progress.
- Never infer profitability from a scripted simulation or claim a fivefold advantage without player trials.

## New validation methods

The paired run in data/models/paired.json uses the original policy and Qwen on 2,288 matching decisions.
It compares the expected gap from the best estimated action as a fraction of the pot.
The original policy scored 1.794%, Qwen 5.141%, passive play 7.804% and uniform random play 9.516%.
Solver mixtures themselves scored 1.531%. This is an action comparison in the sampled game.
Do not treat solver loss as an exact measure of exploitability.
The compact policy beat Qwen in all 11 groups. Use the compact policy to play.
Keep Qwen as an illustrative comparison after the player answers.
The model inputs differ. Qwen sees a shorter description without the full action path.

The paired bootstrap resamples whole flop classes with replacement 10,000 times.
Both pot sizes and all later cards for one class stay together.
The central 95% interval estimates variation across these groups. Eleven groups give limited precision.
Total variation measures the distance between two action distributions. Lower is better.
The original policy differed from the teacher by 0.163 on average.
Swapping two pocket-pair suit descriptors changed one probability by 0.188.
Averaging both versions gave a small regression. We rejected that approach.

## Next validation and product work

Pick the most useful unfinished task. Write a dated result here after each change.
Include the baseline, sample size, change, result, limitations and next step.
Avoid repeated work and unbounded GPU use. Prefer a small reproducible experiment.

1. Test shifted distributions. Reserve a challenge set by board texture, pot size and bet size within development data.
2. Add exact tests for all-in, rounding and rare actions near minimum raises. Verify both positions and duplicate deals.
3. Validate calibration across action families. Compare predicted probabilities to teacher frequencies within confidence groups.
4. Test custom-size fallback against fixed opponents. Measure menu coverage separately from returns and decision speed.
5. Add unseen validation hands for model changes. Track selection bias and use independent groups for release claims.
6. Measure policy stability across random seeds. Use equal training budgets and paired comparisons.
7. Improve hand review with verified showdown categories and relevant drills after a hand. Keep folded cards private.
8. Add practice filters for street, position and pot type. Test the review queue with a controlled clock.
9. Improve model-free startup and recovery. Test missing models and corrupt local progress without losing saved sessions.
10. Improve compression only after a full round trip. Keep all action values, range weights and source references.
11. Compare the next strategy candidate to the deployed weights. Reject regressions in EV gap, mix accuracy or legality.
12. Recheck packaged behavior with eval/browser.py. Save new releases separately before replacing a working copy.

## Verification commands

Use .venv/Scripts/python -m pytest tests research -q for the local suite.
Use python eval/browser.py 8741 with the system Python and a running server.
Use .venv/Scripts/python -m eval.controller for the 1,000 hand check.
Use .venv/Scripts/python scripts/package.py for the Windows build after refreshing portable predictions.
Do not rerun learning.strategy or learning.language as a routine check. They train and replace models.

## December 28, 2026 · 02:10 local · validation and Windows release

Three candidates used the same 79,552 validation decisions across eleven flop classes.
The original scored 1.835% average gap and 0.15712 total variation.
The first challenger improved the gap to 1.706%. Its mix error rose to 0.15758.
The second scored 1.796% and 0.15703. Its interval for mix improvement crossed zero.
Neither passed both requirements alone.

The deployed ensemble combines two suit orders of the baseline with the two challengers.
The value gap fell to 1.772% and total variation to 0.15488.
The gap improved by 0.063 percentage points of the pot.
The 95% group bootstrap interval for the improvement runs from 0.052 to 0.075 percentage points.
Flop, turn, river, pocket pair and three-bet slices improved on both metrics.
Repeated selection on shared validation boards makes these exploratory comparisons.
The test split was not used for candidate selection.

The release passed 257 Python tests. Browser tests ran against the executable at 1280 and 390 pixels.
Tests cover all 24 suit permutations on pocket-pair examples, all preflop class counts, model conversion,
post-hand privacy, repeated requests and exercise filters.
Both policies completed 1,000 scripted hands. The original earned 355.9 BB/100 and the ensemble earned 342.6 BB/100.
These passive scripts are unrealistic opponents. The spread is large. Do not claim an improvement in winnings.
The final run used the fallback for 1,000 of 3,388 bot decisions.
For future paired comparisons, save per-deal differences and stratify by opponent and opening line.

Artifacts in data/models include controller-baseline.json, controller.json, paired.json, challenger.json,
refined.json and ensemble.json. The deployed ensemble is portable.json.gz.
The model file strategy.pt is the original baseline. The current challenger scripts compare against that baseline.
For future improvements, compare directly against the ensemble. Use versioned weight paths.
Do not overwrite any of the three source checkpoints or portable weights.
The packaged app is running on port 8741. Use a separate versioned package and port for later tests.
Do not interrupt a running player session.

Practice now includes position, street and pot filters. The progress screen shows street averages.
The next useful work is a paired, per-deal benchmark for more varied opponents.
Then test calibration, rare actions and shifted board distributions.
Always add at least one new validation method or stronger test for each meaningful change.

## 2026-12-28 03:06 local | Matched games and review coverage

Added eval.matches. Use .venv/Scripts/python -m eval.matches --out data/validation/NEW_NAME with a fresh directory.
The default run uses seed 1684 and 256 synthetic deals from 126 validation flop groups.
Each policy plays both seats against four scripts. The policies share cards and draws at matching histories.
The baseline uses the first network in the portable file. The released policy uses the full ensemble.
The comparison ran 4,096 hands. Only 94 of 2,048 matched pairs had different actions.
The estimated difference was +35.04 big blinds per 100 hands.
The 95% interval was -9.66 to +85.03 after 10,000 resamples of whole flop groups.
This range includes zero. Scripted opponents and selected boards do not establish a win rate against humans.
No model changed. No training or final test data entered this comparison.

Saved pairs.jsonl and summary.json in data/validation/paired-20261228-0300.
Verified all 2,048 unique combinations of deal, seat and script, group assignments, openings, chip differences and model file hash.
Recomputed the full report from saved hands. All 256 limped openings and 537 preflop folds matched exactly.
The released policy used the equity fallback for 2,194 of 6,963 decisions (31.51%).
The custom-size script triggered it for 61.37% of decisions. The open-and-call script triggered none.
Post-hand reviews now explain unsupported openings and bets. They identify the fallback rule and its 64 random samples.

All 266 tests passed. New tests cover identical policies, an independent checkpoint comparison and grouped uncertainty.
Built dist/Riverlab-20261228-0300.exe using scripts/package.py --version 20261228-0300.
Verified the new review at showdown and browser flows at 1280 and 390 pixels on port 8742.
Stopped only the test server. Kept the existing app on port 8741.

Next, measure how closely model action probabilities match solver frequencies on validation boards.
Report counts, calibration by street and rare actions, and results by board texture.
Use the released ensemble as the reference for any new candidate. Keep the final test split closed.

## 2026-12-28 04:01 local | Probability calibration and practice comparisons

Added eval.calibration and instructions in docs/MODELS.md. The report is data/validation/calibration-20261228-0400.json.
The installed strategy ran on 79,552 validation decisions and 189,376 legal options.
The GPU matched 128 application predictions within 0.00000059. All street, texture, board and bin totals reconciled.
The average probability mass needed to match solver actions was 15.49 percentage points.
This increased from 10.37 on the flop to 16.49 on the turn and 18.33 on the river.
The average calibration error across probability bins was 1.17 percentage points. Individual errors can cancel inside bins.
Of 44,669 options the model put below 5%, the average prediction was 1.44%. Solver frequency averaged 2.00%.
For the 44,070 options the solver used above zero and below 5%, the model averaged 10.11%.
The solver averaged 0.87% for those options. This second group selects by answer and cannot measure calibration alone.

Coverage is the main limitation. Only 11 of 175 possible validation flop classes have solver samples.
Six have two suits and five have three suits. No sampled flop has repeated ranks or only one suit.
The audit reports missing groups explicitly. These results cannot establish performance on the missing groups.
No weights changed. The audit used no test or training records.

Practice now compares the chosen action's Qwen estimate with solver frequency after grading.
Invalid estimate files no longer interrupt solver grading. All 282 tests passed.
Built dist/Riverlab-20261228-0400.exe. Browser checks passed at 1280 and 390 pixels.
A second-choice check confirmed the displayed 29.4 percentage point difference against the grading response.
Stopped the temporary server on 8742. The existing app on 8741 remains available.

Next, stress-test the live controller across all 175 validation flop classes with synthetic legal hands.
Check suit swaps, private card order, board order, legal actions and numerical stability across streets.
Report failures by texture. Keep these consistency checks separate from accuracy on solver labels.

## 2026-12-28 05:03 local | Stable decisions and exact river equity

Added eval.consistency. It checks the controller on all 175 validation flop classes using synthetic hands.
The sample covers 28 paired flops, 25 single-suit flops, 97 two-suit flops, 24 rainbow flops and one three-of-a-kind flop.
Each comparison changes private card order, flop order or suit names while holding the decision draw fixed.
The original model passed 3,150 comparisons. The fallback failed because its random seed depended on card presentation.
Across 1,925 fallback comparisons, 885 probability distributions, 156 selected actions and 1,804 explanations changed.
The largest action probability difference reached 78.125 percentage points.

The fallback now normalizes visible cards before sampling and uses 192 draws before the river.
On the river it counts all 990 possible opponent hands with equal weight and splits ties equally.
The app caches up to 256 equity results. The trained policy and checkpoints stayed unchanged.
All 5,075 comparisons now agree exactly. The report separates each street, board type, script, transformation and policy source.

Added eval.fallback_equity. Independent sampling used 512 draws per earlier decision and complete river counts.
Mean absolute error fell on each street across 175 validation cases each, in percentage points.

| Street | Previous | Updated |
| --- | ---: | ---: |
| Preflop | 4.405 | 3.187 |
| Flop | 4.498 | 3.034 |
| Turn | 4.518 | 2.689 |
| River | 3.779 | 0.000 |

The earlier reference draws still have sampling error. Equity assumes a random opponent and ignores betting tendencies.
These checks measure consistency and equity accuracy. They cannot establish a win rate.
Reports under data/validation use consistency-20261228-0500-before, consistency-20261228-0500-after and equity-20261228-0500.
Verified all case identities and summaries. No test data or training jobs entered these comparisons.

All 293 tests passed. Built dist/Riverlab-20261228-0500.exe.
The package passed browser checks at 1280 and 390 pixels and a showdown check for both equity messages.
Four play requests in one limped hand took 197, 194, 384 and 302 milliseconds.
Stopped only the temporary server on port 8742. The original app remains on port 8741.

Next, replay validation solver paths through the live engine. Compare model inputs and legal actions with offline examples.
Separate expected chip rounding from mismatched action order, history, seat or card features.
Use validation files only. Preserve source files and the existing release.

## 2026-12-28 06:02 local | Restored strategy after rounded all-ins

Added eval.live_replay. It replays 2,288 sampled solver decisions from 22 validation files in PokerKit.
It checks the seat, board, action order, chip amounts and model inputs across 79,552 sampled hands.
The original engine lost the solver path at 63 river decisions after a valid all-in.
Earlier streets rounded fractional solver bets separately. The remaining stacks could differ by one chip.
The engine now identifies an all-in from the exact solver stack and uses the actual remaining chips.
A custom bet still leaves the solver menu. No weights, training data or test data changed.

All 2,288 decisions now reach the strategy model. The 2,225 previously supported decisions retained identical records.
All 54 inputs matched except permitted chip rounding. The maximum pot difference was two chips.
Rounding changed the highest probability action on three of 79,552 samples.
The average probability mass shifted by rounding was 0.00443 percentage points.

Added eval.replay_impact. Compared all 1,512 affected samples across 11 validation flop classes.
The comparison checked both policies against recorded probabilities for the first hand in each affected decision.
Mean expected value gap fell from 8.48% to 3.53% of the pot.
Mean total variation from solver frequencies fell from 37.85 to 18.99 percentage points.
Both averages improved on each of the 11 classes. These observations cover affected validation decisions only.
A 10,000-draw bootstrap by flop class gave a 95% interval of -6.28 to -3.82 pot percentage points for gap change.

Reports in data/validation use replay-20261228-0600-before, replay-20261228-0600-after and impact-20261228-0600.
All 301 tests passed. New tests cover 362 live postflop decision paths, including 37 all-in options.
Built dist/Riverlab-20261228-0600.exe. Browser checks passed at 1280 and 390 pixels on temporary port 8742.
Stopped the temporary server. Kept the original app on port 8741.

Next, test arbitrary human bets at the minimum, maximum and one chip either side of each supported bet size.
Use synthetic validation deals. Check menu membership, legal replies, chip conservation, retry safety and privacy after folds.
Keep valid custom actions distinct from solver decisions.

## 2026-12-28 07:02 local | Custom bets and uncalled chips

Fixed the final pot display after a fold. It previously included the uncalled part of the winning bet.
For example, a 19,750-chip shove into 500 followed by a fold showed a 20,250-chip pot.
The app now shows a 500-chip pot and 19,750 returned chips. Payouts were already correct.
The betting controls show the extra chips, remaining stack and whether the size belongs to the menu.
Invalid totals clear the selected preset and explain the legal range. Hand review also lists returned chips.

Added eval.bet_boundaries. Use a new output directory with the following command.

~~~powershell
.venv/Scripts/python -m eval.bet_boundaries --out data/validation/bet-boundaries-example
~~~

The audit used 331 betting paths across 175 synthetic validation flop classes. It assigned one class to each path.
Checks included both legal limits, their neighbors and one chip either side of menu sizes.
All 1,568 custom wagers and 230 menu wagers preserved the requested totals. The engine rejected 662 invalid totals without changes.
For 2,350 successful moves, both an identical retry and a different action with the stale sequence left state unchanged.
All 779 bot folds and 240 human folds kept private opponent details hidden. Another 779 hands reached showdown.
Every hand conserved 40,000 chips. A separate calculation using posted blinds and action contributions confirmed pot and return amounts.
These checks measure game behavior. They do not measure policy strength. No weights or data splits changed.

Saved paths and summaries in data/validation/bet-boundaries-20261228-0700. All 311 Python tests passed.
The source app and dist/Riverlab-20261228-0700.exe passed browser tests at 1280 and 390 pixels.
The tests covered invalid totals, a 249-chip raise, the all-in preview and the 50-chip return after a blind fold.
Stopped the temporary server on 8742. Kept the original player session on 8741.

Next, measure response changes for one-chip deviations from supported bet sizes on validation deals.
Separate legal menu changes from strategy changes. Compare fold, call and total aggressive frequencies with the same visible cards.
Use solver-supported decisions as anchors. Do not assign solver labels to unsolved custom sizes.

## 2026-12-28 08:05 local | One-chip changes and custom bet review

Added eval.one_chip to measure how the controller responds to nearby wagers.
Run .venv/Scripts/python -m eval.one_chip --out data/validation/one-chip-example with a fresh output directory.
The audit sampled 2,288 validation nodes. It used the first sampled hand at each of 1,540 nodes facing a wager.
The first attempt stopped at a short all-in. The completed audit explicitly excludes 46 cases where only one raise was legal.
Use data/validation/one-chip-20261228-0800-v2 for the complete report. The unsuffixed directory contains an incomplete run.

The audit compared 2,903 legal changes of one chip across 1,494 original decisions.
Each pair kept the same private cards, board, previous actions and acting seat.
The report groups fold, call and aggressive probabilities. Each legal change has equal weight.
Average probability mass shifted by 41.30 percentage points. In 1,182 pairs the shift exceeded 50 points.
The menu changed in 2,617 pairs. The legal right to raise changed in only 85 pairs.
Even in the 286 pairs with identical menus, the average shift reached 41.22 points.
Mean fold probability changed from 56.76% to 29.43%. Mean call probability changed from 33.08% to 57.84%.
Mean aggressive probability changed from 10.16% to 12.73%. These averages describe the sampled decisions only.
The current fallback remains sensitive to custom sizes. No solver grades or profit estimates apply to the changed sizes.
Checked every original probability against the earlier live replay. Verified every amount difference and pair identity.

Hand review now shows the distance to the nearest menu size of the same type when available.
It also shows the opponent's actual call price and break-even equity without future bets.
For a raise to 249 from the small blind, the opponent faces 149 into 349 and needs 29.9% equity.
Verified pricing against PokerKit for 1,568 custom wagers and excluded 230 menu wagers.
All 322 tests passed. Built dist/Riverlab-20261228-0800.exe.
The browser test now distinguishes the current pot from an earlier closed review.
The updated test passed at 1280 and 390 pixels. Stopped port 8742 and kept the original session on 8741.
No weights, training archives or test splits changed.

Next, test an offline alternative to the abrupt equity fallback on validation flops with two solved bet sizes.
Hide one size in turn. Compare the other size's model estimate and the fallback against the actual withheld solver responses.
Keep the actual price and legal bounds in the evaluation. Separate raise amounts from fold and call probability comparisons.
Do not deploy a change based on continuity alone. Preserve the current release and avoid using unsolved sizes as labels.

## 2026-12-28 09:03 local | Hidden flop sizes and interactive hand review

Added two offline validation tools. Run them with new output directories.

~~~powershell
.venv/Scripts/python -m eval.hidden_size --out data/validation/hidden-size-example
.venv/Scripts/python -m eval.raise_cap --source data/validation/hidden-size-example --out data/validation/raise-cap-example
~~~

The first audit hides either the 33% or 75% pot bet after a flop check.
Only the remaining size enters the frozen model. Each case uses the same board and private cards for both sizes.
The audit includes 96 paired private hands per file across 22 files from 11 validation flop classes.
The 4,224 directional decisions cover both single-raised and three-bet pots.
The comparison keeps the real chip price, bounds and legal raise for the hidden decision.
Both the equity control and proposed probabilities use that decision's own solver raise when scoring expected value.
The separate live fallback can only shove when raising in these situations. Its grouped probability error averaged 43.25 points.
The audit never assigns the smaller solver raise's value to a shove.

Direct transfer reduced the average solver value gap from 3.42% to 1.40% of the pot.
Rejected direct transfer. Its raise frequency error increased 5.47 percentage points for hidden 75% bets in single-raised pots.
The second experiment limits expected chips spent on raises to the amount at the visible size.
It moves excess raise probability to calls. It keeps fold probability unchanged.
Relative to the same-menu control, its gap fell to 1.28% and total variation fell from 39.03 to 25.55 percentage points.
All four size and pot groups improved on the five metrics against that control.
Call frequency error was 0.20 points higher than direct transfer overall.
The second idea used the first result and the same examples. It needs fresh evidence before any deployment.
The live bot, original weights, archives and test split remain unchanged.

Reports in data/validation use hidden-size-20261228-0900 and raise-cap-20261228-0900.
Verified all pair identities, prices, legal bounds, summaries, expected raise limits and action probability errors.
The reports include 10,000 bootstrap resamples by flop class. These boards also informed earlier model selection.

Hand review now includes Compare bet sizes after human wagers with legal alternatives.
It shows the opponent's call, pot and break-even equity for the actual wager and another total.
Changing the total affects no saved results. No alternate size receives a solver grade.
All 333 Python tests passed. Built dist/Riverlab-20261228-0900.exe.
Browser checks passed at 1280 and 390 pixels. They include invalid totals, custom input and all-in comparisons.
Fixed the hidden mobile input label. Stopped only the temporary server on 8742. Port 8741 remains active.

Next, freeze both candidates and evaluate the remaining common private hands in each validation file.
Exclude every file and combo pair previously sampled, in both directions. Verify disjointness before scoring.
Report accuracy by pot, bet direction, flop class and hand strength. Keep the existing live strategy during the audit.
Shared boards still limit independence. Do not use the test split or claim results for unsolved wagers.

## 2026-12-28 10:09 local | Unused validation hands and practice by hand type

Added eval.size_holdout. Use a fresh output directory for each run.

~~~powershell
.venv/Scripts/python -m eval.size_holdout --source data/validation/hidden-size-20261228-0900 --capped-source data/validation/raise-cap-20261228-0900 --out data/validation/size-example
~~~

The audit froze both rules and the installed model. It regenerated the earlier sample before scoring.
It excluded 2,112 validation file and private hand pairs in both directions.
The remaining 8,860 pairs produced 17,720 decisions. Together these samples cover all 10,972 common pairs.
The 11 flop classes overlap earlier experiments. These hands test a different sample on familiar boards.
Verified every score against the corresponding solver values. Recalculated both reports and all subgroup means from saved rows.

The direct transfer failed again. Its raise error increased by 5.45 percentage points for hidden 75% bets in single-raised pots.
The capped transfer passed the original four pot and size checks. Its average gap fell from 4.06% to 1.39% of the pot.
Total variation fell from 39.59 to 23.58 percentage points against the same-menu equity control.
A second check by made hand found regressions. The table shows total variation in percentage points.

| Made hand | Decisions | Control | Capped |
| --- | ---: | ---: | ---: |
| High card | 11,158 | 46.12 | 22.88 |
| One pair | 5,934 | 29.59 | 24.53 |
| Two pair | 400 | 19.92 | 27.13 |
| Three of a kind | 138 | 14.09 | 32.21 |
| Straight | 90 | 16.58 | 18.10 |

One-pair fold error also increased from 4.96 to 5.89 percentage points.
Rejected both candidates for deployment. No policy, weights, archives or test splits changed.
See data/validation/size-holdout-20261228-1000 for plan.json, pairs.jsonl, summary.json and review.json.
The EV comparison uses the solver's target raise. It cannot price an unsupported all-in or establish a human win rate.

Practice now filters all 192 drills by seven hand types. Filter counts honor the other selections.
Progress tracks average EV gaps by hand type for new attempts. Selecting a type opens matching practice.
Existing results remain intact. All 338 Python tests passed.
Built dist/Riverlab-20261228-1000.exe. Source and package passed browser tests at 1280 and 390 pixels.
Verified filter persistence through grading, progress after reload and targeted practice from Progress.
Stopped the temporary server on 8742. Kept the original session on 8741.

Next, diagnose the strong-hand regressions before adjusting another candidate.
Measure how much comes from the raise cap, the other-size estimate and the unmatched live raise amount.
Compare direction, private hand strength and solver EV differences. Keep diagnostic findings separate from new evidence.
Check practice coverage for rare hand types. Avoid overwriting the bank, cached estimates or existing model files.

## 2026-12-28 11:08 local | Strong-hand errors and practice rounds

Added eval.size_diagnostics. It reuses the 17,720 validation decisions from the previous audit.
Run the command with a fresh output filename.

~~~powershell
.venv/Scripts/python -m eval.size_diagnostics --source data/validation/size-holdout-20261228-1000 --out data/validation/diagnosis-example.json
~~~

The reverse direction provides each hand's model estimate at the actual target size.
The diagnostic compares that estimate, the other size, the cap and the equity control.
It checks every original score and measures the exact solver value cost of moving raises to calls.
This is an analysis of existing observations. It supplies no independent evidence for deployment.

For a hidden 75% pot bet, the cap moved 45.66 percentage points from raises to calls with three of a kind.
The solver raised 89.55% on average. Direct transfer raised 81.55% and the cap raised 35.89%.
This added 40.77 points of total variation and 2.57% of the pot in expected value loss versus direct transfer.
For two pair, the cap shifted 52.33 points to calls and added 2.43% of the pot in loss.
The other-size estimate also hurt two pair when the hidden bet was 33%. It added 3.17% of the pot in loss.
The cap did nothing in that direction. Against 75% bets it reduced high-card loss by 0.25% of the pot.

Replacing the ordinary raise with the live all-in option increased grouped action error by 4.43 points overall.
For two pair this difference reached 43.88 points. The solver lacks a value for this shove.
All 36 summaries reconciled. No probability transfer entered live play. The report is data/validation/diagnosis-20261228-1100.json.

The bank has 20 two-pair drills, seven each for straights and three of a kind, four flushes and two full houses.
Practice now shuffles every matching drill once per round. It avoids immediate repeats when more than one drill matches.
The display shows the current position. Changing filters or reloading starts a new round.
Tests verified all 192 drills, each hand-type pool, duplicate requests, round boundaries and single-drill behavior.
All 353 Python tests passed. Built dist/Riverlab-20261228-1100.exe.
Browser checks passed at 1280 and 390 pixels, including both full-house drills and starting a new round.
Stopped the temporary server on 8742. The original app remains on 8741.
The practice bank, cached estimates, weights, archives and data splits are unchanged.

Next, check the installed local solver for generating fresh validation-only responses at a third flop bet size.
Use a separate output directory and one small validation-board pilot if the local tool works.
Verify pot, ranges, exact menu, labels, convergence and provenance before considering any wider run.
Keep new labels separate from practice, training and the final test set. Do not download tools or use paid services.
If solver execution is unavailable, strengthen the replay checks and document the precise blocker.

## 2026-12-28 12:00 local | Half-pot responses, minraises and independent matches

Windows build `dist/Riverlab-20261228-1158.exe` passed browser tests at 1280 and 390 pixels.
The source passed both browser tests and 361 Python tests.
The package loaded its strategy and 192 drills. The older session on port 8741 stayed open.
No training, practice data changes or final test selection took place.

### Solver validation

The GPU pilot used AcKd3h and the 1,750-chip pot. All 248 reachable responses passed checks.
The pilot reached 0.475% reported exploitability. It does not enter the table below.
The next 18 GPU solves used six new validation boards in three pot types.
The boards were Kc7d2c, Kc9d6c, 7c5d4h, AcKdJd, Ac6c4c and 6c5d3h.
The maximum reported exploitability was 0.4983% of the starting pot after rounding up.
The 400-chip tree allowed 50% after check. The 500-chip tree allowed 50% and 75%.
The 1,750-chip tree allowed 33%, 50% and 75%. These menus reflect GPU memory limits.

The comparison covers the first response after check and half-pot bet.
Each reachable private hand counts once per board and pot. These observations share only six boards.
Action error measures half the sum of absolute differences between model and solver action probabilities.
The old fallback could only shove when raising. The comparison groups all raises together.
The value comparison instead gives the equity rule the same ordinary raise as the model.
It never assigns the ordinary raise value to a shove. Values use the pot at the decision.
The 1,750-chip tree uses 2,187.5 for a raise. The game rounds this to 2,188.

| Hands | Count | Old action error | New action error | Equity rule value gap | Model value gap |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 11,503 | 36.31% | 11.17% | 4.10% | 0.51% |
| Two pair | 246 | 56.32% | 16.53% | 6.13% | 1.84% |
| Three of a kind | 54 | 45.96% | 14.63% | 3.90% | 0.41% |
| Straight | 100 | 49.49% | 10.83% | 6.21% | 0.89% |
| Flush | 88 | 25.89% | 21.97% | 4.56% | 0.30% |

Both measures improved for each of the 18 board and pot combinations.
The solver does not cover the neighboring chip amounts. Other custom sizes still use fallback estimates.
The river check prevents folding a hand that no legal opponent cards can beat.

### Matches

Slumbot provided anonymous hands through its public API. The logs omit session identifiers and private cards.
The three-hand connection test gained 12 big blinds. It stays separate from the measured runs.
Each measured run used 64 hands per seat. Each used different random cards.

| File in data/validation | Change | Hands | Net big blinds | Fallback decisions |
| --- | --- | ---: | ---: | ---: |
| slumbot01.jsonl | Half-pot response for original openings and river check | 128 | -381.06 | 275 of 387 |
| slumbot02.jsonl | Added 200-chip opens and half-pot response for that line | 128 | -825.84 | 168 of 338 |
| slumbot03.jsonl | Added ordinary bets and raises for deep stacks outside the menu | 128 | +72.27 | 182 of 366 |

The last run had 55 decisions from the new opening table and 15 half-pot estimates.
Two full-stack losses in run two exposed missing turn sizes.
Tests replayed the public actions with synthetic cards. They verified legal alternatives, not counterfactual winnings.
These development runs guided changes. They cannot measure a stable win rate or prove that a change increased winnings.

The local comparison used the original players from [PyPokerEngine](https://github.com/ishikota/PyPokerEngine/tree/a52a048a15da276005eca4acae96fb6eeb4dc034/examples/players).
The adapter maps a free fold to check. It maps an unavailable raise to check or call.
Each player received only its own hand and the public board.
Each pair of hands exchanged seats on the same deal. The interval resamples whole flop classes.
The final run used 256 deals and 128 validation flop classes.

| Final opponent | Hands | Net big blinds | Big blinds per 100 hands | 95% interval per 100 |
| --- | ---: | ---: | ---: | ---: |
| FishPlayer | 512 | +774.57 | +151.28 | +73.71 to +228.75 |
| HonestPlayer | 512 | -7.26 | -1.42 | -39.82 to +38.10 |
| RandomPlayer | 512 | +769.16 | +150.23 | -301.23 to +601.06 |

Only the always-calling opponent showed a clear positive result.
The first and last local runs share deals. The middle run used 512 separate deals.
Do not pool the three releases as one policy. No test measured performance against humans.

### Reproduction

Use a clean PyPokerEngine checkout under `data/validation/PyPokerEngine` at the linked revision.
Use fresh output names. The commands below create new files and use the local GPU for solves.
Slumbot deals fresh hands on each run.

~~~powershell
.venv/Scripts/python -m eval.flop_probe half02
.venv/Scripts/python -m eval.half_pot half02
.venv/Scripts/python -m eval.flop_probe min02 --minraise
.venv/Scripts/python -m eval.half_pot min02 --minraise
.venv/Scripts/python -m eval.external_matches --out data/validation/pe04 --deals 256 --seed 84613
.venv/Scripts/python -m eval.slumbot_match --hands 128 --seed 221903 --out data/validation/slumbot04.jsonl
~~~

The new preflop table used a 2 BB opening and a 4.375 multiplier for the 3-bet.
GTOpen reached both gap targets at iteration 600. The preflop model approximates later streets.
The table passed all 1,326 private combinations across 169 classes.

~~~powershell
.venv/Scripts/python -m oracle.gtopen_preflop --out-dir data/validation/minraise02 --open 2 --threebet 4.375 --target-gap .002 --iterations 6000
~~~

The original results remain under data/validation in half01, min01, minraise01, pe01, pe02 and pe03.
Next, evaluate 750-chip 3-bets and turn decisions after custom flop wagers on new validation boards.
