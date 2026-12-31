# Riverlab improvement log

## 2026-12-29, initial session

- Added Big pots to the local source app and verified Poker Hand History exports with PokerKit.
- Tested the review flow at widths of 320, 390, 720 and 1280 pixels.
- Passed 193 tests for the engine, GPU evaluator, match adapters, strategy, training and app.
- Trained the large-pot model in three recursive rounds with 4,800 fresh deals, including development hands.
- Kept the matched weights and playable game separate.
- See [experiment details and online resources](LARGE_POTS.md).
- Continue with new training seeds. Treat deep01 results and review hands as evaluation data only.
- Keep existing artifacts and local edits. A previous dashboard attempt used an overly strict comparison.
  The corrected audit checks whether earlier public histories diverged before a later small-pot difference.


The deep01 experiment finished all 400,000 comparison hands. The adaptive weights remain the comparison baseline.
Round 3 gained 3.56 BB/100 against CFR-NLHE and 5.03 against WizGTO. The CFR-NLHE interval includes zero.
Investigate the 10 to under 20 BB flop adjustment on fresh deals. Never fit on comparison hands.


## 2026-12-29, 01:34 local

- Added an interactive river call calculator under Big pots > Show pot odds.
- Players can adjust estimated equity without revealing either the result or the opponent's cards.
- The calculator compares the two moves from the current decision and keeps earlier investments separate.
- Verified keyboard controls, resets, hidden cards and exports at four screen widths. Tested exact and near break-even cases.
- Passed 19 large-pot and Riverlab tests plus the JavaScript syntax check.
- Documented the [formula and sources](LARGE_POTS.md#river-call-calculator). Browser checks now use temporary screenshots.
- No training or changes to evaluation data, weights or the default player.


## 2026-12-29, 01:40 local

- Reproduced and fixed a practice bug. Three immediate retries could clear a missed drill before its first review.
- Early correct answers now count toward accuracy and preserve the due date. Feedback shows the next review.
- Verified all three intervals, early retries, resets and a reload with a private [browser clock](PRACTICE_REVIEWS.md).
- Passed 11 drill tests and the JavaScript syntax check. No training or live player changes.


## 2026-12-29, 01:40 local

- Reproduced and fixed a focus loss in Big pots when another drill became due.
- Replaced repeated full-page refreshes with an update to the spaced review panel at each due time.
- Verified the second due reminder, keyboard focus, hidden buttons and countdown behavior with the browser clock.
- The Big pots checks passed at four widths. Exact and near break-even checks also passed.


## 2026-12-29, 01:42 local

- Fixed an unavailable practice drill blocking all later reviews in the same browser.
- Kept missing entries in storage. Retry and reload can recover them.
- Reproduced the blocked queue. Verified the next drill opens, missing entries stay saved and temporary errors keep the retry available.
- Passed the review browser suite and JavaScript syntax check.


## 2026-12-29, 01:44 local

- Rechecked 400,000 frozen match hands without changing the records or training the bot.
- The CFR-NLHE flop group contributed -0.81 BB/100. Its 95% interval spans -2.09 to +0.42.
- Removing any single block kept the estimate negative. This evidence alone cannot justify a policy change.
- Added [the reproducible diagnostic](LARGE_POTS.md#flop-sensitivity-check). Six tests passed.
- Available physical memory fell below 600 MB. Defer heavy simulations while memory remains low.


## 2026-12-29, 01:47 local

- Added result, minimum matched pot and sort controls to Progress. The net count follows the filtered hands.
- Older folded hands now exclude uncalled chips in the list. Sorting keeps the correct review and hidden cards.
- Passed the review browser suite, including 320 and 390 pixel widths, storage checks, empty results and filter reset.
- Passed the JavaScript syntax and whitespace checks.


## 2026-12-29, 01:49 local

- Added a call price exercise to Progress for the selected recent hands. It hides later cards and the result.
- Checked both seats and all four streets against PokerKit in 160 fresh simulated hands. The comparison passed.
- The browser suite passed for custom raises, answer limits, phone layout, hidden information and unchanged saved results.
- No training or policy changes. See [practice instructions](PRACTICE_REVIEWS.md#practice-call-prices).


## 2026-12-29, 01:50 local

- Fixed a blank Ranges screen after an incomplete response. Added Retry ranges.
- The app checks every action, all 169 starting hands and their probability totals before drawing a chart.
- Tested empty charts, an invalid total and successful retry in the browser. All nine local charts passed.
- Passed the JavaScript syntax check, the review browser suite and three Python tests.


## 2026-12-29, 01:51 local

- Fixed rounding that showed rare moves as 0% or 100% in 932 of 1,521 preflop rows and 62 of 192 drills.
- Preserved the 5% and 0.05 BB review boundaries in displayed results. The grading rules and strategy stayed unchanged.
- Passed 27 Python tests, the browser review suite and JavaScript syntax check. Excluded two model tests from this run.


## 2026-12-29, 01:52 local

- Reproduced an incomplete fold prediction file blocking solver grades.
- Made both optional prediction files independent. The app now omits invalid comparisons and keeps the solver result.
- Passed 43 tests covering damaged files, invalid probabilities, model estimates and every saved drill.


## 2026-12-29, 01:53 local

- Added a browser check against the real local Riverlab server. It runs separately from the player's table.
- Passed at 1,280 and 320 pixels. Checked a preflop fold, saved review, 50 returned chips, nine charts and solver grading.
- The test closed its private browser profiles and local server. See [local checks](PRACTICE_REVIEWS.md#check-the-local-app).


## 2026-12-29, 01:54 local

- The evaluation fingerprint includes all of riverlab.py. Even a display edit changed that fingerprint.
- Restored the controller byte for byte. The local server now formats a copy of each public review note.
- Verified all four deep01 fingerprints against their original first blocks. Kept both opponents, both policies and all frozen files intact.
- Passed 78 Python tests and both local browser sizes. The review test also checks hidden notes and repeat requests.
- Future comparisons should use a separate experiment folder. Keep the files listed in eval/cycle_match.py unchanged for deep01.


## 2026-12-29, 01:58 local

- Completed [the flop pilot](LARGE_POTS.md#fresh-flop-comparison). Tested a single change to the specialist on 1,200 new validation deals.
- Verified all 9,600 results, both seats and separate histories. Passed 11 tests. No training or deployment.
- Skipping the adjustment changed CFR-NLHE by +0.10 BB/100 and WizGTO by -1.75. Both intervals include zero.
- WizGTO changed its move first in two blocks. Investigate this before running more comparisons.


## 2026-12-29, 02:00 local

- Reproduced a WizGTO check changing to a 300-chip bet on identical inputs after reset.
- Added [independent opponent histories](LARGE_POTS.md#opponent-replay-protocol) for new comparisons. Kept the original adapter and source intact.
- Verified all 915 repeated decisions and 661 paired decisions with separate processes. Passed 14 tests.
- Block 11 did not reproduce its earlier discrepancy on its own. Treat earlier WizGTO deltas as estimates.


## 2026-12-29, 02:03 local

- Repeated the WizGTO pilot with independent processes on the same 1,200 deals. No new training or weights.
- [Verified all 10,999 opponent actions](LARGE_POTS.md#controlled-repeat) on fresh replay. All twelve blocks passed. Passed 15 tests.
- The correction changed 48 histories across both policies. Skipping the flop adjustment scored -3.27 BB/100 relative to control.
- The interval spans -10.00 to +1.92. Keep the current policy. Do not pool the repeats.


## 2026-12-29, 02:03 local

- Added a wager filter to Big pots. Players can practice facing bets, raises and all-ins separately.
- Corrected the decision prompt on both all-in hands. Added a reset for filters with no results.
- Passed JavaScript syntax checks and tests at 320, 390, 720 and 1,280 pixels. Exports and hidden cards still work.


## 2026-12-29, 02:04 local

- Added checks before Big pots displays a practice hand. The app checks card uniqueness, chip totals, outcomes and the last wager.
- Verified recovery from seven damaged library responses. Retry restored the complete library and kept private cards hidden.
- Passed both browser suites and 51 Python tests. No changes to the 64 saved examples or exported histories.
- For later work, use the independent WizGTO adapter for all new comparisons. Preserve eval/flop_pair.py for pilot signatures.


## 2026-12-29, 02:06 local

- Fixed call price practice accepting incomplete or inconsistent action histories.
- Rebuilt the pot, call price, stacks, bets, board and acting seat before every decision.
- Compared both seats against PokerKit across 160 simulated hands. Rejected ten damaged or unfinished histories.
- Passed 15 Python tests, the review browser suite and JavaScript syntax checks.


## 2026-12-29, 02:08 local

- Added [hand replay](PRACTICE_REVIEWS.md#replay-saved-hands) under Progress. It uses the selected hands, with keyboard and touch controls.
- Verified hidden cards, all-in board reveals, folded hands, uncalled chips, result navigation and unchanged browser storage.
- Inspected screenshots at widths of 320 and 1,280 pixels. Fixed low card contrast and a button that revealed the last decision.
- Passed the private browser review suite, local server checks and JavaScript syntax checks.


## 2026-12-29, 02:10 local

- Added [river call explanations](PRACTICE_REVIEWS.md#river-call-explanation) after solver grading. Raises remain a separate comparison.
- Checked 192 drills. All 32 closing call explanations matched the original solver equity within 0.000001.
- The largest gain calculation difference was under 0.0002 chip. Passed two Python tests and the practice browser suite.
- No changes to labels, training records or model weights.


## 2026-12-29, 02:12 local

- Added [decision filters](PRACTICE_REVIEWS.md#select-a-decision-type) and a direct route from Big pots to separate solver practice.
- Verified all 32 river decisions facing a wager appear once per round. Verified clearing filters and switching to free checks.
- Passed 25 Python tests, both syntax checks and browser tests at four widths.


## 2026-12-29, 02:12 local

- Reproduced a failed filter request showing the previous hand and grade under the new filter.
- Removed the stale cards, feedback and pot label. Retry uses the same request and keeps the practice score unchanged.
- Passed the failed request test, the practice browser suite, both local server layouts and JavaScript syntax checks.


## 2026-12-29, 02:14 local

- Fixed damaged progress entries preventing access to valid saved hands and due reviews.
- Kept the original browser save intact during partial recovery. Displayed a warning about temporary results.
- Verified a damaged queue, unreadable JSON, missing statistics and 18 fresh local hands with normal and custom wagers.
- Passed 16 Python tests, the practice browser suite, both local server layouts and JavaScript syntax checks.


## 2026-12-29, 02:16 local

- Reproduced a damaged solver response changing saved practice scores.
- Added server and browser checks for action counts, probabilities, expected values, the best move and review decisions.
- Verified nine invalid replies leave the score unchanged. Retry recorded the valid answer exactly once.
- Passed 37 Python tests, the practice browser suite and JavaScript syntax checks.


## 2026-12-29, 02:17 local

- Added [ranked mistake review](PRACTICE_REVIEWS.md#retry-the-largest-mistakes). Each retry shows the previous choice and both expected value gaps after grading.
- Verified sorting, the five-entry preview, expanding the list, older saves and the original review schedule.
- Passed the practice browser suite, both live server layouts and JavaScript syntax checks. The player and solver weights stayed unchanged.


## 2026-12-29, 02:18 local

- Added [attempt comparisons](PRACTICE_REVIEWS.md#compare-attempts) to separate first answers, scheduled reviews and other repeats.
- Verified five early retries and three successful scheduled reviews did not change the first recorded score.
- Passed 16 Python tests, practice browser tests, both local server layouts and JavaScript syntax checks.


## 2026-12-29, 02:20 local

- Added [unanswered practice](PRACTICE_REVIEWS.md#practice-unanswered-drills). It skips answered questions and existing scheduled reviews across reloads.
- Verified retry requests the same drill and only valid grades count toward completion.
- Passed the private practice suite and local app checks at both widths. The app keeps the answer history in browser storage.


## 2026-12-29, 02:22 local

- Reproduced a second tab dropping the first tab's practice result. Added [coordinated browser saves](PRACTICE_REVIEWS.md#multiple-browser-tabs).
- Verified both answers count when two tabs submit a due review and the schedule advances once.
- Passed the two-tab and private review suites, live browser tests and 16 Python tests.
- Browsers without Web Locks refresh before writing but cannot guarantee simultaneous writes.


## 2026-12-29, 02:23 local

- Added a live server test that holds both completed hand results until both tabs are ready to save.
- Verified both hands, distinct IDs and the combined chip count. Both folded opponents retained hidden cards.
- Passed all 136 selected Python checks and the four-width Big pots suite. No training or policy changes.


## 2026-12-29, 02:24 local

- Fixed the Progress header claiming results were saved during a storage failure.
- Added [practice report export](PRACTICE_REVIEWS.md#export-a-practice-report) for scores, review dates and missed choices. It excludes played hands.
- Verified temporary results appear in the report without changing the damaged browser save.
- Passed the single-tab, two-tab and local server browser tests. The export supports analysis only.


## 2026-12-29, 02:26 local

- Added the running copy name to Progress and a console warning when an older copy already serves the local address.
- Added [source and executable checks](LOCAL_RELEASE.md) for all five web assets, the practice library and clean test server exit.
- Passed both source app browser suites at four widths. Verified the test server rejects normal ports and browser launching.


## 2026-12-29, 02:27 local

- Built [Riverlab-20261229-0226.exe](../dist/Riverlab-20261229-0226.exe) locally. Preserved the previous copies and model weights.
- Limited packaged web files to five explicit assets. Confirmed all five and all 192 practice keys match the source.
- Passed six packaging tests and [two packaged browser suites](LOCAL_RELEASE.md) across four widths.
- Verified the portable policy loaded. No uploads or publication.


## 2026-12-29, 02:28 local

- Added a [live table audit](LOCAL_RELEASE.md#verify-the-playing-bot) using an independent poker hand evaluator.
- Verified eight fresh hands per copy. Both the executable and source produced nine learned opponent decisions each.
- Checked the chip ledger, retries, fold privacy, custom sizes and returned chips. Seven package tests passed.


## 2026-12-29, 02:30 local

- Added [full-history validation](LARGE_POTS.md#historical-opponent-consistency-check) to detect opponent changes after the first four hands.
- Rechecked 400,000 frozen results. Flagged 9 of 500 WizGTO blocks and zero CFR-NLHE blocks.
- The WizGTO difference moved from +5.03 to +4.99 BB/100 after exclusion. This is a sensitivity check only.
- Passed seven tests. Independently verified the first changed hand for all nine flagged histories. No changes to models or original data.


## 2026-12-29, 02:33 local

- Added an [offline comparison](LARGE_POTS.md#offline-comparison) for all 400,000 historical results.
- Added paired charts with optional exclusions, win rates, chip returns, uncertainty and flagged deals.
- Verified both filters, rates, axis alignment and nine details at 320, 390, 768 and 1100 pixels.
- Inspected desktop and phone previews. Fixed a rounding error for the adaptive policy's 50,555 wins.


## 2026-12-29, 02:35 local

- Added [chip returns](LARGE_POTS.md#chip-returns) by seat, transfer size and ending to the comparison.
- Rechecked the 400,000 outcomes. All three breakdowns match the original chip totals and wins for both policies and opponents.
- CFR-NLHE folds contributed +22.85 BB/100 and showdowns contributed -36.93 for the large-pot policy.
- Passed 19 history tests and four browser sizes. No training, model changes or new matches.


## 2026-12-29, 02:37 local

- Added [final river move comparisons](LARGE_POTS.md#final-river-moves) to the offline report with intervals from whole blocks.
- Against CFR-NLHE, the 7,374 final calls beat folding those same hands by 40.10 BB/100 across all 100,000 hands.
- Passed 26 history tests and four browser widths. PokerKit independently confirmed both outcomes on all 64 practice hands.
- No new training or policy selection. The next review can check how often chips entered the pot before the river.


## 2026-12-29, 02:39 local

- Fixed Big pots accepting legal-looking actions that contradicted the final pot, price or player order.
- Reconstructed each public decision from street totals. Saved live hands still require the original chip amounts.
- Compared all 64 histories with PokerKit. Passed 18 tests, four browser widths and ten damaged input cases.
- The review also rejects short raises unless the player moves all-in. No changes to the active table or model.


## 2026-12-29, 02:41 local

- Added [Replay to river](LARGE_POTS.md#replay-to-river) in Big pots. The player can step through moves or jump to a street.
- Verified the correct cards, price, amounts, focus, arrow keys and preserved answers at four widths.
- Inspected the 320 and 840 pixel layouts. The replay always hides the opponent's cards and stops before the decision.
- The feature runs from source. The 02:26 executable predates this addition.


## 2026-12-29, 02:44 local

- Added [street and call price filters](PRACTICE_REVIEWS.md#review-a-large-wager-you-faced) for saved hands. A large wager still counts after a fold.
- Replay starts at the first matching decision. The price quiz includes only matching decisions.
- Passed the private and live review suites plus 18 tests. Verified that wagers on different streets cannot produce a false match.
- Corrected clipped filter labels. Inspected layouts at 320 and 1024 pixels.


## 2026-12-29, 02:45 local

- Reproduced a full review exposing stale opponent cards when an older save contained a fold and private fields together.
- Redacted the displayed cards, showdown text, opponent strategy and private notes. The server already omits them after folds.
- Passed direct review, replay, real showdown and simultaneous save tests. The original browser record remains unchanged.


## 2026-12-29, 02:46 local

- Added [call price retries](PRACTICE_REVIEWS.md#retry-missed-call-prices) and a score after the last question.
- Verified that only missed decisions repeat, the retry starts with empty answers and the score resets each round.
- Passed the private review and two-tab suites. An answer exactly half a percentage point away counted as correct.


## 2026-12-29, 02:47 local

- Extended the Big pots browser test to play all 64 review hands and verify all 632 public replay frames.
- Checked the player to act, visible board, hidden cards, prices, answers and return to the first hand at 320 pixels.
- Passed the full bank, four screen sizes, ten damaged inputs and three break-even cases.


## 2026-12-29, 02:48 local

- Built [Riverlab-20261229-0247.exe](../dist/Riverlab-20261229-0247.exe) with the river replay, wager filters, fold privacy fix and call price retries.
- Preserved the previous executables. Passed 85 Python tests, both packaged browser suites and eight fresh hands with six learned decisions.
- Verified the five packaged assets against the source. No new model, training or publication.


## 2026-12-29, 02:50 local

- Added [matched chips by street](LARGE_POTS.md#matched-chips-by-street) to the offline comparison. The amounts exclude uncalled bets.
- River chip transfers contributed -22.13 BB/100 against CFR-NLHE for the large-pot policy. This does not measure action quality.
- All 400,000 historical results reconciled. Passed 12 tests, four browser sizes and an independent PokerKit check of 128 endings.


## 2026-12-29, 02:52 local

- Split [river transfers by final move](LARGE_POTS.md#river-transfers-by-final-move). Included folds with zero matched river chips.
- Against CFR-NLHE, Riverlab had already committed river chips in 854 of its 4,839 final folds.
- Passed 39 history tests and four browser sizes. Totals match the original 400,000 outcomes. No training on validation hands.
- Future work can test a raise-specific review filter and examine responses using separate training deals.


## 2026-12-29, 02:54 local

- Added [wager filters](PRACTICE_REVIEWS.md#find-a-raise-or-an-all-in) and a Next match button inside hand replay.
- Verified all-in bets, all-in raises, repeated raises, folds and combinations of street, price and type.
- Passed 80 filter combinations against PokerKit, 17 Python tests and the private review suite. Inspected the 320 pixel layout.


## 2026-12-29, 02:58 local

- Compared [river bets after a check](LARGE_POTS.md#river-bets-after-a-check) with checking on identical cards against CFR-NLHE.
- Completed 4,800 fresh hands on 2,400 deals. Separated training and validation seeds and flop classes. Used the local GPU.
- In 1,200 validation button hands, 135 bets gained 10.67 BB/100 versus checking. The interval includes zero.
- Passed three tests and a separate replay of all blocks. No model training or policy change.


## 2026-12-29, 02:59 local

- Built an offline exercise library from all 125 training-partition button bets. It excludes validation deals.
- Replayed 250 branches with PokerKit, checked 125 hand history exports and reconciled the +12,031 chip difference.
- Passed both library tests. The builder rejects validation seeds and refuses to replace a different exercise file.


## 2026-12-29, 03:02 local

- Added [Bet or check](LARGE_POTS.md#bet-or-check) to Big pots with 125 hands, a pot size filter, replay and PHH export.
- Checked both branches on every hand at 320 pixels. Inspected phone and desktop views. Verified switching modes preserves answers.
- Fixed a test failure by deriving the final replay move from public history alone. Passed 16 tests and the local app suite.


## 2026-12-29, 03:04 local

- Added a second decision after all eight recorded river raises. The Face a raise filter starts directly at that choice.
- Kept the rival cards hidden until the last choice. Verified all 16 replies with PokerKit and a second settlement calculation.
- Passed three library tests and the full Big pots browser suite. Inspected the 390 pixel layout.


## 2026-12-29, 03:05 local

- Added explanations for river transfers after the user answers. They identify folds of stronger hands, ties and matched amounts.
- Verified the explanation against each recorded response and result for all 250 initial choices in Chromium.
- Explanations use observed outcomes only. They make no claim about future hands or opponent intent.


## 2026-12-29, 03:06 local

- Added separate failure recovery tests for the Bet or check library. Nine malformed inputs left the other exercise usable.
- Verified the call equity slider retained its value across the failure. All browser scenarios passed.


## 2026-12-29, 03:07 local

- Built [Riverlab-20261229-0306.exe](../dist/Riverlab-20261229-0306.exe) with 189 simulated river hands, 192 solver drills and the previous portable policy.
- Passed 110 tests and both browser storage suites. Verified all six packaged assets, the full river library and four screen sizes.
- Verified eight fresh hands with nine learned opponent decisions. Kept all older copies and weights. No uploads.


## 2026-12-29, 03:11 local

- Limited default pytest discovery to tests/. The earlier root scan ran over a minute before cancellation.
- Verified collection of 589 project tests in 2.29 seconds with the project environment. Excluded three files referencing the excluded opponent.
- Reproduced six import errors in the lightweight environment without PyTorch. Addressing those separately.


## 2026-12-29, 03:13 local

- Fixed six test import errors on Python without PyTorch. Separated historical calculations from the frozen model runner.
- Verified 529 tests collect in the lightweight environment. The focused run passed 17 tests and skipped eight optional research checks.
- Passed all 55 focused tests in the project environment. The recalculated 400,000-hand audit exactly matched the earlier report.


## 2026-12-29, 03:14 local

- Added [source-only browser checks](LOCAL_RELEASE.md#check-the-app-without-fitted-models) in an isolated copy with no local fitted models.
- Verified all six assets, three example drills, ranges, replay access and simultaneous hand saves at two widths.
- Passed eight package tests and rechecked the 03:06 executable. Neither check changed the user's playing session.


## 2026-12-29, 03:17 local

- Extended the [live table audit](LOCAL_RELEASE.md#verify-the-playing-bot) to both seats and a model-free server. It now rejects inconsistent actions even at the same pot total.
- Verified 12 fresh hands per copy. The packaged app made 12 learned postflop decisions. The isolated app made 21 fallback decisions.
- Passed nine package tests. The broader lightweight run passed 520 tests with 20 skips and the same three exclusions.


## 2026-12-29, 03:18 local

- Reproduced a practice export including extra nested fields in a synthetic save from another app version.
- Restricted the JSON report to practice scores, known attempt groups and review fields. Unknown notes remain in the original save.
- Verified that a private test marker stayed out of downloads and the save stayed intact. Both review suites passed.


## 2026-12-29, 03:21 local

- Reproduced a broken practice screen after a malformed question. The app now rejects invalid cards, actions, history, stacks, round data and early solver answers.
- Verified eight invalid questions in Chromium. Retry recovered without changing progress. All 192 local questions and three fallback examples passed.
- Passed 17 browser logic tests and the review suite. Both live app checks passed with and without the local model.


## 2026-12-29, 03:22 local

- Protected current practice scores when the question bank changes under an open tab. The server checks the displayed hand and action order before grading.
- Tested five bank changes, four malformed requests and the request size for every local question. Passed 72 tests with two skips.
- Reversed the displayed options in a test request. Both local copies rejected it and kept zero attempts until a valid retry. The review and two-tab suites passed.


## 2026-12-29, 03:24 local

- Added [What if I bluff?](LARGE_POTS.md#river-bluff-calculator) to all 125 river betting exercises. It shows the fold rate needed to break even when a check never wins.
- Checked four example fold rates for each bet and check path. Opponent cards stayed hidden. All eight raises reset the slider for a separate call decision.
- The browser suite passed at four widths. It also verified all 64 call hands and 632 replay frames.


## 2026-12-29, 03:25 local

- Built and verified [Riverlab-20261229-0324.exe](LOCAL_RELEASE.md#december-29-local-build) alongside the previous copies. It includes the bluff calculator and practice safeguards.
- Both packaged browser suites passed. Verified 12 fresh hands from both seats with 12 model decisions after the flop. No policy change or win rate claim.


## 2026-12-29, 03:28 local

- Added [response filters](PRACTICE_REVIEWS.md#review-your-response) to recent hands. Review folds, calls or raises against the same wager and street. The quiz uses the selected responses.
- Compared 320 combinations of filters with PokerKit from both seats. Passed 18 tests and the private browser review suite.
- Counts separate responses from hands. Multiple decisions in one hand leave its net chip total unchanged.


## 2026-12-29, 03:30 local

- Added [river bluff prices](PRACTICE_REVIEWS.md#compare-river-bluff-sizes) to completed hand reviews. A raise counts only the chips added at that decision.
- Checked seven recorded sizes in both seats against the actual chip movements. Passed 30 tests and the browser suite at 320 pixels.
- Confirmed the comparison hides a mismatched pot. Invalid alternatives clear the previous fold rate without changing the saved hand.


## 2026-12-29, 03:32 local

- Found 64 call decisions from 60 deals. Three deals repeated, including one where both WizGTO seats produced the same export filename.
- Added [One per deal](LARGE_POTS.md#avoid-repeated-deals) after the opponent and wager filters. Export filenames now include BB or SB. The original exercise files remain intact.
- Verified 60 distinct deals overall, 31 against WizGTO and 32 against CFR-NLHE. Both seat exports matched the original histories. The browser suite passed at four widths.


## 2026-12-29, 03:33 local

- Added a [pre-build exercise audit](LOCAL_RELEASE.md#check-exported-river-hands). It replays both results and checks the entire exported hand before building the local app.
- Verified all 189 exports, with 50 historical and 112 training flop classes. No class overlapped. The checks use no private saves or raw archives.
- Passed 20 tests. The audit rejected a changed export with identical final stacks. A simulated audit failure stopped the build.


## 2026-12-29, 03:35 local

- Added a [paired history check](LARGE_POTS.md#opponent-history-check) across 400,000 archived outcomes. All chip totals matched. No new training or policy change.
- Later improvements exceeded earlier gains by 1.25 BB/100 against CFR-NLHE and 6.29 against WizGTO. Both 95% intervals included zero. Longer histories have no confirmed advantage.
- Passed ten lightweight tests with one optional skip. Verified 500 blocks per opponent with the full research environment.


## 2026-12-29, 03:36 local

- Added early and late session results to the [offline comparison](../data/candidates/history_drift01/comparison.html). The exclusion control updates the paired charts and session table together.
- Verified both settings at four widths. Passed 12 tests, including inconsistent counts, intervals and paired changes. No archived benchmark inputs changed.


## 2026-12-29, 03:38 local

- Added a [practice audit](LOCAL_RELEASE.md#verify-solver-practice) before Windows builds. It verifies training partitions, player order and exact pot sizes, including fractional chips.
- Confirmed all 192 questions match their model options and all 96 facing wagers have both fold estimates. The app still supports source-only play.
- Passed 50 tests, including changed action order, impossible prices, wrong player and mismatched stacks with the same total.


## 2026-12-29, 03:39 local

- Practice now shows the extra chips needed to call. It labels raises as totals and identifies You and Opponent in each street's history.
- Corrected the turn indicator after grading. Rejected inconsistent pots and call options before scoring.
- Verified a raise to 412.50 after a 165 bet costs 247.50 to call. Passed 18 tests, both review suites and the model-free app check.


## 2026-12-29, 03:41 local

- Built and verified [Riverlab-20261229-0340.exe](LOCAL_RELEASE.md#december-29-local-build) without replacing older copies. Both release audits and both packaged browser suites passed.
- Verified 12 new hands from both seats with 18 model decisions after the flop. No model weights changed.
- The broader lightweight suite passed 546 tests with 20 skips. It excluded the same three files as the previous run.


## 2026-12-29, 03:43 local

- Added [river hand comparisons](PRACTICE_REVIEWS.md#which-hands-could-beat-yours) to the local server. It counts wins, ties and stronger hands among all 990 possible holdings from seven visible cards.
- Passed 24 tests. An independent evaluator matched all ranks and counts on four boards. Checked a guaranteed tie and a guaranteed win.
- Requests reject duplicate cards, incomplete boards, opponent cards, hand histories and private table identifiers.


## 2026-12-29, 03:46 local

- Added [Which hands could beat yours?](PRACTICE_REVIEWS.md#which-hands-could-beat-yours) to completed river reviews, graded drills and answered river exercises. It shows the best five cards and stronger hand types.
- Verified both local app modes at 320 and 1,280 pixels. Checked the narrow panel visually. The browser rejected three damaged replies and recovered on retry.
- Verified a folded opponent's cards stayed hidden. The local request contained only the player's two cards and the board. Scores remained unchanged.


## 2026-12-29, 03:48 local

- Added [tie-break explanations](PRACTICE_REVIEWS.md#when-the-same-type-of-hand-wins). The best five cards now show pairs and sets first. An ace can appear last in a five-high straight.
- For the first river call example, 196 opposing pairs win. A higher second kicker accounts for 98 and a higher third kicker for 98.
- Passed 24 server tests across all nine hand types. The live source-only check passed. I inspected the result at 320 and 1,280 pixels.


## 2026-12-29, 03:49 local

- Counted river wins, ties and losses separately for each type of opposing hand. These groups allow different assumptions in the review without changing any saved cards.
- Passed 24 tests. An independent evaluator agreed on all 3,960 combinations across four test boards. The groups sum to 990 for each river.


## 2026-12-29, 03:52 local

- Added [Try a smaller range](PRACTICE_REVIEWS.md#try-a-smaller-range) to completed river decisions. Select opposing hand types to recalculate the pot share and closing call value. A change never updates grades.
- Found a mobile style hiding the labels for call quizzes, equity sliders and the new range controls. Fixed the style and confirmed the labels visually at 320 pixels.
- Passed both local app modes, the review suite, four river layouts and independent price tests. Covered ties, empty selections, fractional chips and hands without a call price.


## 2026-12-29, 03:54 local

- Completed the [full river audit](LOCAL_RELEASE.md#verify-all-river-counts). An independent five-card evaluator matched all 250,470 comparisons across 253 questions, including 64 solver rivers.
- Verified all original call and check showdown outcomes. The fault test caught a wrong opponent rank and a changed payout. No new matches or training.


## 2026-12-29, 03:57 local

- Built and verified [Riverlab-20261229-0355.exe](LOCAL_RELEASE.md#december-29-local-build) with the new river comparison and range controls. Preserved earlier copies and the playable model.
- Passed both packaged browser suites and both release audits. Verified 12 fresh hands in both seats with 21 postflop model decisions.
- The lightweight run passed 572 tests with 20 skips and the previous three file exclusions. This release changes review and practice only.


## 2026-12-29, 03:58 local

- Added a [read-only hand lookup](LOCAL_RELEASE.md#recover-a-hand-after-a-reload) for the local server. It returns the original player's current public view without applying another action.
- Verified recovery after missing a flop response and a completed fold. Unknown identifiers cannot start a new deal. Two seat views stayed separate.
- Passed 22 tests with two optional skips. The playing controller and weights did not change.


## 2026-12-29, 03:59 local

- Play now [recovers the current hand](LOCAL_RELEASE.md#recover-a-hand-after-a-reload) after a reload. It remembers only the hand identifier in the tab until the result is recorded.
- Simulated a lost fold reply. Both local app modes recovered exactly one 50-chip loss and rejected an expired identifier without dealing again.
- The two-tab and review suites passed. Reloading after visiting Progress recovered the same cards, seat and action sequence.


## 2026-12-29, 04:02 local

- The browser now checks fresh and recovered hands before display or scoring. It replays the public action order and verifies chip totals, legal moves, bet limits, returned chips and hidden cards.
- Passed 34 focused tests. Both seats accepted one-chip all-ins, short raises and custom sizes. The validator rejected 29 inconsistent views.
- In a live browser test, I altered three server replies. No private cards or incorrect score appeared. The valid retry recorded one loss.


## 2026-12-29, 04:04 local

- Added a complete browser play test for seven hands from both seats. It uses the actual controls for a custom raise, minimum raise, 19,999-chip raise, all-in and standard opening.
- The test found old review cards and controls still in the closed dialog. The app now removes them when it closes.
- Both model and fallback sessions passed at 320 pixels. Each saved hand and net total matched the server. The full local and review suites also passed.


## 2026-12-29, 04:05 local

- Added [repeatable deal requests](LOCAL_RELEASE.md#repeat-a-deal-request-safely). The local server now recognizes the same request before a browser receives its first reply.
- Eight concurrent requests produced one hand. Tested expiry, invalid seats, a 128-request limit and compatibility with ordinary play. Passed 32 tests with two optional skips.


## 2026-12-29, 04:06 local

- The browser now keeps a temporary deal request identifier until the server returns a hand. Reload and Retry reuse that identifier after a lost reply.
- Simulated two lost replies in each app mode. Reload recovered the first hand. Retry recovered the next seat selection. Only the completed fold affected progress.
- Both complete browser suites for local play passed with and without fitted models.


## 2026-12-29, 04:07 local

- Fixed a lost reply that left stale betting controls active. The browser now pauses those controls until Retry confirms the hand. A rejected move still permits another legal action.
- Practice and Play retain separate errors. Verified that opening a practice drill and returning to Play keeps the pending hand.
- Passed both live app modes and the practice browser suite. A duplicate deal button stayed disabled after a missing first reply.


## 2026-12-29, 04:10 local

- Fixed custom bet reviews. The explanation now uses the recorded response. A 200-chip opening raise uses the preflop table. A half-pot flop bet can use the fitted estimate.
- Prices use checked chip amounts. Reviews hide the response method after a fold.
- Passed 3 play view tests and the practice review browser suite. Tested 200, 250 and 317 chips against the decision code.


## 2026-12-29, 04:13 local

- Built and verified dist/Riverlab-20261229-0411.exe. Updated docs/LOCAL_RELEASE.md. Earlier builds and model weights remain unchanged.
- Passed 594 tests. The environment skipped 20 tests. Excluded three files that reference the excluded opponent.
- Verified 192 drills, 189 river examples, both packaged browser suites and 12 live hands across both seats. Recorded 12 fitted postflop decisions.


## 2026-12-29, 04:14 local

- Fixed a duplicate tab conflict in source. If the first tab folds, the second tab now explains why its call did not count. Retry reads the original hand once.
- Blocked changes to the displayed cards, seat and betting history before saving scores. A conflicting reply cannot silently replace an existing hand.
- Passed 45 focused tests and both live browser modes. Two tabs saved one fold for a net loss of 50 chips. This change follows the 0411 build.


## 2026-12-29, 04:18 local

- Added a browser check for the winner. A reversed payout previously passed when the remaining chips balanced. Live scores now require the correct winning cards.
- Big pots checks both hand names and the winner before offering a question. Both banks recovered from altered payouts and false hand names.
- PokerKit agreed on 189 exercises and 1,000 fresh validation deals. Passed 8 focused tests, including 9 tie cases and all-in payout damage, plus both live play and Big pots browser checks.


## 2026-12-29, 04:21 local

- Added Compare the best five to completed showdowns and 189 Big pots questions. It explains split pots and underlines the first rank that decides a close result.
- Checked 320 and 1280 pixel views. Adjusted the underlines and simplified pair comparisons. Live folds and unanswered exercises show no comparison.
- Passed 9 focused tests and the review, local play and Big pots browser suites. Verified results for calls, checks and all eight responses to raises.


## 2026-12-29, 04:22 local

- Added ending filters to Progress. Review showdowns, kicker decisions, matching hand types and folds by either player. Chip totals, replay and price practice follow the selection.
- Passed 5 focused tests, the review suite at mobile width and two-tab progress checks. Confirmed that altered payoffs and missing cards stay out of the showdown filter.
- The first browser test expected lowercase text. Updated that assertion for the displayed uppercase question count and reran both suites.


## 2026-12-29, 04:25 local

- Added Read the board to Progress. The quiz uses verified showdowns in the current selection and randomizes which hand appears first. It explains each answer and offers retries for mistakes.
- Inspected the mobile view. Moved the original cards into a separate control after each answer so the close button and result remain visible.
- Passed 29 focused tests and the practice review browser suite. A four-question round with one error produced exactly one retry. The saved record stayed unchanged.


## 2026-12-29, 04:27 local

- Added 12 original showdown examples to Practice. The quiz works without saved hands, leaves the current solver question open and shuffles questions and sides.
- PokerKit identified a third split pot instead of the intended three-of-a-kind question. Corrected that example and verified all nine hand types and two splits.
- Both local app modes passed at 320 and 1280 pixels. Also passed the saved review and two-tab browser tests. No quiz results entered practice scores.


## 2026-12-29, 04:29 local

- Built and verified dist/Riverlab-20261229-0428.exe. This copy includes the showdown quiz, hand ending filters, independent winner checks and duplicate tab protection. Earlier builds and weights remain unchanged.
- Passed 600 tests with 20 skips. Excluded the same three files that reference the excluded opponent. Both packaged browser suites passed.
- Verified 192 solver drills, 189 exercises and 12 live hands with 18 fitted postflop decisions. Updated the README and local release guide.


## 2026-12-29, 04:32 local

- Added a read-only [large showdown audit](LARGE_POTS.md#what-decided-large-showdowns). Verified all 400,000 archived results and matched every published table cell to its source. Passed 47 history tests with 9 environment skips.
- Against CFR-NLHE, showdowns with at least 20 BB contributed -25.95 BB/100, down from -22.55. Different hand types accounted for -20.77. Kicker decisions contributed +0.38.
- Overall losses narrowed from -17.64 to -14.08 BB/100. The hands reaching showdown changed, so this finding alone cannot justify folding more. No model changes or new matches.


## 2026-12-29, 04:36 local

- Compared both policies on [the same deals and seats](LARGE_POTS.md#compare-both-endings-on-the-same-deal). Against CFR-NLHE, the apparent -3.40 BB/100 change in large showdowns becomes -0.19 when both outcomes count. The 95% interval includes zero.
- Both policies reached large showdowns in 7,148 hands. Only 200 histories changed. These results do not justify a general increase in folding.
- Passed 19 focused tests. Reproduced the earlier audit exactly. Matched both policies' hand and chip totals on all 400,000 archived results. No new matches or training.


## 2026-12-29, 04:38 local

- Added both ending comparisons to the offline dashboard. The exclusion switch now updates the paired change, counts and interval for each opponent.
- Confirmed the original dashboard matched its generator before refreshing it. Checked desktop and phone previews. Fixed a tiny negative return that rounded to -0.00.
- Passed 14 tests and both dashboard settings at 320, 390, 768 and 1100 pixels. The generator rejects mismatched hand and chip totals.


## 2026-12-29, 04:41 local

- Added [relative range weights](PRACTICE_REVIEWS.md#try-a-smaller-range) to river reviews. Documented the public references before implementation. No outside data or dependencies entered the app.
- Checked the 320 pixel view. On the first call exercise, reducing one pair to 25% moved the average share from 24.19% to 9.39%. The call price stayed at 3.02%.
- Passed 20 price tests, including 120 checks against exact fractions. The synthetic and local browser suites passed. Weight changes did not affect stored scores.


## 2026-12-29, 04:42 local

- Fixed a river review error. Counts could add up to 990 while naming a weaker hand as the winner. The browser now checks the best five against the visible cards and rejects impossible category results.
- Passed 30 showdown and river tests plus the browser recovery suite. Covered all nine hand types and allowed interchangeable aces in a straight. No opponent cards enter this check.


## 2026-12-29, 04:44 local

- Added [Try an opponent hand](PRACTICE_REVIEWS.md#try-an-opponent-hand) after river reviews. Choose any available pair of cards and see the deciding ranks. The picker never uses the real opponent's cards.
- Checked both selectors against all 45 available cards. Verified example winners with PokerKit and confirmed that a folded record sent no additional requests.
- Passed 25 focused tests plus the practice and local browser suites. Inspected the 320 pixel layout. Checked disabled options with the browser's native selector after the automation helper reported a false negative.


## 2026-12-29, 04:47 local

- Built and checked dist/Riverlab-20261229-0446.exe with range weights and hypothetical opponent hands. Updated the release guide. Earlier copies and all playing weights remain unchanged.
- Passed 623 tests. The system Python environment skipped 20. Omitted three files referencing the excluded opponent.
- Verified 192 drills, 189 simulation exercises, both packaged browser suites and the source fallback. Checked 12 hands across both seats with 15 fitted postflop actions.


## 2026-12-29, 04:48 local

- Added an exhaustive cross-check for the opponent card picker. All 2,970 combinations across three boards agreed with PokerKit's category counts for wins, ties and losses.
- Ran 66 tests with the local PyTorch installation. All passed, including the profile, large-pot, deployment and hand-review checks. No training or new evaluation matches.


## 2026-12-29, 04:51 local

- Added [minimum pot sizes](PRACTICE_REVIEWS.md#practice-large-pots) to solver practice. Choose 10+, 20+ or 50+ BB after calling. The 20+ BB group contains 48 questions across all three postflop streets.
- Passed 25 focused tests and both live browser modes at 320 and 1280 pixels. Checked exact size boundaries, fractional chips, both seats and a complete round with no repeats. No scores or answers changed.


## 2026-12-29, 04:53 local

- Fixed a practice mismatch. A structurally valid drill from another filter could appear with the wrong selected minimum. The browser now checks all six filters, round position and the next cursor.
- Passed 37 tests across the bank and all three streets. The live browser test injected a smaller question into a 20+ BB round. The app withheld the cards and recovered on Retry.


## 2026-12-29, 04:54 local

- Linked every returned solver grade to the exact question and action. The browser rejects another question, an incorrect action, an inconsistent hand type or a missing explanation before recording a score.
- Tested every answer in the bank. Passed 52 tests with 2 PyTorch skips, the private two-tab test, the synthetic review suite and the app without fitted models. Invalid replies did not change progress.


## 2026-12-29, 04:56 local

- Added Compare pot sizes to Progress, including a direct link to 20+ BB solver drills. Tracked accepted attempts and average value gaps on each side of the threshold. Preserved earlier totals.
- Verified the export includes only tracked scores. Added damage and privacy tests. Both live app modes, the two-tab suite and the review suite passed at desktop and mobile sizes.


## 2026-12-29, 04:59 local

- Added [Try a different mix](PRACTICE_REVIEWS.md#try-a-different-mix) after solver answers. Sliders always total 100%. The panel compares the trial value, solver mix value and gap to the best action while holding the opponent fixed.
- Verified every question with independent arithmetic, including equal-value actions, rounding and slider endpoints. Inspected a 320 pixel preview.
- Passed the practice, two-tab and live browser suites. Corrected two test assumptions about line breaks and the delay before the controls appeared. The original grade and review schedule stayed unchanged.


## 2026-12-29, 05:01 local

- Added Qwen mix to the strategy sliders. Verified local estimates cover 192 questions. All action values still come from the solver. Invalid optional estimates disappear without blocking a valid grade.
- Passed 41 focused tests, the simulated review suite and both live browser modes. Inspected the 320 pixel layout and verified the selected preset, rounded frequencies and fallback without models.


## 2026-12-29, 05:04 local

- Built and verified dist/Riverlab-20261229-0503.exe. This copy includes filtered large-pot practice, progress by size and the mixed strategy exercise. Updated the README and local release guide.
- Passed 638 tests. System Python skipped 20. Excluded three files that reference the excluded opponent. Both packaged browser suites passed.
- Verified 192 solver questions, 189 river exercises, 96 pairs of fold estimates and 12 live hands with 15 fitted postflop decisions. No training, model changes or publication.


## 2026-12-29, 05:10 local

- Added a local lookup for related solver questions. It uses five decision facts and ignores answers, future cards and results. The original hand gets no solver grade.
- Passed 45 focused tests. Rechecked 18 lookup tests. All 189 river exercises matched the decision type. 171 matched the pot group and 172 matched the hand type. The interface must show any differences.


## 2026-12-29, 05:12 local

- Added Practice a similar decision after Big pots answers and beside the player's postflop actions in hand review. The new drill shows both positions, hand types and prices. Only the new exercise gets a grade.
- Passed the full and minimal live browser suites and all Big pots checks. Inspected the 320 pixel screen. Verified only five facts leave the review. Fixed a test that expected an answer to survive a page reload.


## 2026-12-29, 05:15 local

- Found that all 32 river call drills face pot-sized bets. Added a direct comparison with original prices. A slider compares both calls at the same example share. Fixed display rounding for half chips.
- The first example needs 3.02% versus 33.33% in the drill. Inspected the comparison at 320 pixels. Passed live tests with and without models plus all Big pots checks. Updated the practice guide.


## 2026-12-29, 05:16 local

- Tightened the release audit. It rejects undersized wagers, duplicate amounts, actions after an all-in call and impossible solver values. It permits legal short shoves and future betting.
- Passed 19 audit tests. Checked all 192 local solver questions and their model estimates, including 96 pairs of fold estimates. No released question failed.


## 2026-12-29, 05:18 local

- Reduced repeated questions by preferring unanswered drills when several match equally well. Added Try another close match. The browser keeps previous answers private.
- Replaying the lookup across 189 exercises in order now reaches 34 different questions, up from 17. Passed 30 focused tests and both live browser modes. Confirmed the app grades each selected question and retires the link after the last match.


## 2026-12-29, 05:21 local

- Fixed an automated showdown check that included unrelated browser event handlers. Moved the handlers outside the card comparison functions. The original test remains unchanged.
- Passed all six showdown checks, the browser practice and two-tab suites, then 663 tests. System Python skipped 20 tests. Excluded the same three files for the excluded opponent.


## 2026-12-29, 05:22 local

- Built and verified dist/Riverlab-20261229-0521.exe with the review links, unanswered matches and price comparisons. Updated the local release guide. Kept all earlier copies.
- Passed both packaged browser suites. Verified 12 new hands in both seats with 21 trained postflop decisions. The build verified all 189 river exercises, 192 solver questions and 96 pairs of fold estimates. No model changes or publication.


## 2026-12-29, 05:25 local

- Added a final call comparison to completed hand reviews. It shows the price, hand result and chips gained or lost versus folding. It excludes folds and earlier calls with betting left.
- Passed eight focused tests and the review browser suite at 320 pixels. Compared 120 fresh deals with separate call and fold endings across all four streets. No stored training or validation hands entered the comparison.


## 2026-12-29, 05:26 local

- Added Final calls versus folding in Progress. It groups verified calls by price and links to each hand. Results follow the selected decision, including when the same player called twice.
- Passed three math and replay tests plus the review and two-tab suites. Verified exact 20% and one-third boundaries. Inspected the narrow 320 pixel view. Documented the effect of selection filters.


## 2026-12-29, 05:28 local

- Added an exact count of all possible boards from a known flop or turn after a verified all-in showdown. The count ignores later cards. Each possible turn gets its own totals. Documented two public references before using their definitions.
- Passed six tests. Compared all 4,136 possible finishes in eight examples against PokerKit, including every per-card total. Rejected hidden hands, malformed records, folds and river-only all-ins.


## 2026-12-29, 05:31 local

- Added an interactive all-in review for completed showdowns. It counts 990 possible finishes from the flop and lists all 44 rivers from the turn. A different example turn never changes saved results.
- The initial test fixture declared a win against a higher straight. Corrected that fixture to use a winning full house. Both live browser suites passed at 320 and 1280 pixels. Inspected the 320 pixel panel.


## 2026-12-29, 05:32 local

- Made all 44 possible river cards selectable after an early all-in. Each card shows both best five-card hands. The review distinguishes examples from the actual result.
- Passed the live browser suite at 320 and 1280 pixels. Verified a win, a split and a loss, keyboard focus and clearing the selection after changing the turn. The narrow screenshot revealed that long reviews can scroll the close button out of view.


## 2026-12-29, 05:34 local

- Kept the review title and close button visible during scrolling. Added space for keyboard focus and a 44 pixel close control. Inspected the corrected phone layout.
- Verified the button stayed clickable at the bottom of the long review. Passed the minimal live browser suite, two-tab checks, practice checks and Big pots at all four widths.


## 2026-12-29, 05:35 local

- Added All-in before river to the ending filters in Progress. It includes calls by either player, shows the all-in street and opens the card comparison automatically.
- Passed six focused tests plus the review and full live browser suites. The filter discarded an intentionally incorrect payout. The selected hand and original results remained unchanged.


## 2026-12-29, 05:38 local

- Verified the broader suite with the project Python environment. All 740 included tests passed, including the GPU checks. The lightweight Python run passed 669 and skipped 20 because it lacks PyTorch.
- Both runs excluded the same three files mentioning the excluded opponent. No training runs or weight updates.


## 2026-12-29, 05:39 local

- Built and verified dist/Riverlab-20261229-0538.exe. This local copy adds final call results, early all-in reviews and interactive river comparisons. Updated the README and local release guide.
- Passed both packaged browser suites, 12 live hands with 15 fitted postflop decisions, and the checks for 189 river exercises and 192 solver questions. Earlier builds and the playing policy remain unchanged.


## 2026-12-29, 05:44 local

- Added a read-only all-in check on all 400,000 historical results. Kept validation flops fixed. Documented the method and reference before use. No additional matches or model changes.
- Passed four focused tests. The GPU evaluated 71,434 possible boards. Independent CPU rankings reproduced every total. The adjusted paired change was +4.24 BB/100 against CFR-NLHE and +5.80 against WizGTO. The large-pot policy still lost 14.34 BB/100 to CFR-NLHE after adjustment.


## 2026-12-29, 05:45 local

- Added the all-in check to the offline comparison. The table shows actual scores, adjusted scores, paired intervals and both sample choices. Verified the existing page came from the local generator before updating it.
- Passed 19 focused tests and the offline browser suite at four widths. Inspected the 320 pixel panel. The report rejects inconsistent chip totals, counts and intervals.


## 2026-12-29, 05:47 local

- Added the actual and average all-in results to completed hand reviews. An example turn hides the recorded chip comparison until the original turn returns. Preflop results clearly use the actual flop.
- Four focused tests and the live browser suite passed. Inspected the narrow layout. Checked exact wins, losses, ties, price rounding and restoration.


## 2026-12-29, 05:50 local

- Added Count winning rivers to Practice. Eight original turn examples teach overlapping draws, board pairs and splits. Users can compare either hand after every possible river and repeat missed examples.
- Both live browser modes passed at two screen widths. Independently scored all 352 possible rivers with PokerKit. Tested invalid answers, retry selection and score isolation. Inspected the question and feedback at 320 pixels.


## 2026-12-29, 05:51 local

- Added personal turn practice under All-in before river in Progress. It combines duplicate positions and excludes the original river card and result. Feedback groups winning rivers by hand type.
- Passed live checks on both screen sizes. Three completed hands with the same turn produced one question. Verified nine full houses, two split pots, the loss filter and unchanged browser saves.


## 2026-12-29, 05:53 local

- Checked how often later cards changed the paired difference. Only 25 of 100,000 pairs contributed against CFR-NLHE and 21 against WizGTO. Both intervals for the correction alone include zero.
- Passed all six related tests. Rechecked every block against the existing report. No individual hand details entered the new totals.


## 2026-12-29, 05:53 local

- Added the number of affected pairs and the interval for the card adjustment alone to the offline comparison. The values follow the block selection. This separates the small correction from the full strategy difference.
- Passed seven focused tests and browser checks at four widths. Invalid sample counts and mismatched intervals now block the affected report.


## 2026-12-29, 05:56 local

- Verified dist/Riverlab-20261229-0555.exe with the new turn quiz and all-in chip comparison. Updated the local release guide. Kept existing builds, user hands and the playable policy unchanged.
- Passed 748 included tests with PyTorch. Excluded the same three files mentioning the excluded opponent. Both packaged browser suites passed. Verified 12 hands with 21 trained postflop decisions. No training or publication.


## 2026-12-29, 05:58 local

- Added a calculation for betting versus checking when checking can still win. It separates hands that fold, call or raise. The example always folds to a raise. Recorded two public sources before implementation.
- Passed two tests. An independent payout calculation matched 1,500 cases across all 125 river betting exercises. Verified ties, exact break-even, full stacks and invalid percentages.


## 2026-12-29, 06:02 local

- Added an optional river bet comparison to 125 practice hands. Three examples and five controls show the cost of raises and the value of checking. Recorded the first example in docs/LARGE_POTS.md.
- Passed four browser widths, keyboard controls, privacy, hand changes and saved progress checks. Local play, review, ranges, practice and simultaneous saves passed.


## 2026-12-29, 06:03 local

- Added the break-even share against calls to each river bet comparison. The lesson explains when calls cannot change the result. Confirmed the first exercise switches from checking at 69% to betting at 70%.
- Four calculation tests passed, including 125 independent threshold checks and rounding near zero and 100%. All four browser widths passed. Inspected the 320 pixel view.


## 2026-12-29, 06:04 local

- Protected river practice against duplicate exports, invalid deal numbers and mismatched cards across repeated deals. Preserved all 64 call exercises, including four additional lines on shared deals, and all 125 bet exercises.
- Eight replay and packaging tests passed. Browser checks passed at four widths. Both libraries recovered after retries without losing the user's exercise in the other library.


## 2026-12-29, 06:06 local

- River practice now checks every Poker Hand History export against the cards, actions, showdown and original result before use. It rejects swapped hands, changed amounts and unexpected notes.
- Ten tests passed. Browser code reconstructed all 189 exports from exercise data alone. Both libraries recovered from damaged exports. All four browser widths passed.


## 2026-12-29, 06:07 local

- Added a repeatable read-only check for both all-in reports. The CPU verifies each possible board. Optional CUDA verification catches individual errors even if they cancel in aggregate.
- Passed four tests, including offsetting errors and changed exposed cards. Checked 1,000 archived blocks. CUDA matched the CPU across 226 exposed card sets and 71,434 possible boards. Both reports matched. No new matches or training.


## 2026-12-29, 06:09 local

- Added a three-way comparison after the eight river raise exercises. Each result marks the user's choice and the original action. The answer distinguishes checking before betting from folding after a raise.
- Verified all eight cases for checking, betting, calling and folding, including two ties. Browser tests passed at four widths. Inspected the 320 pixel result.


## 2026-12-29, 06:12 local

- Verified dist/Riverlab-20261229-0611.exe with the new river value lesson, three possible results after a raise and stronger export checks. Updated docs/LOCAL_RELEASE.md. Preserved earlier builds, the playing model and user hands.
- Passed 758 tests with PyTorch. Excluded the three files that reference the excluded opponent. Both packaged browser suites passed. Verified 12 hands across both seats with 21 trained postflop decisions.


## 2026-12-29, 06:14 local

- Added a calculation for saved river bets when checking would have ended the hand. It compares the entire betting sequence with checking. Folded hands return no invented showdown value.
- Passed five tests. Compared 181 fresh paired betting and checking scenarios with PokerKit. Covered a one-chip all-in, raises, ties, invalid results and hidden cards. No training data or model changes.


## 2026-12-29, 06:16 local

- Added River bet versus checking to saved hand reviews. Showdowns compare exact net results. After folds, only visible cards determine which checking results are possible. The app never needs the hidden hand.
- Six focused tests passed, including 8,910 independent PokerKit holdings. Browser tests passed for wins, losses, ties, raises, hidden cards, invalid records, storage and local play.


## 2026-12-29, 06:18 local

- Added River bets versus checking under Recent hands. It groups called bets, raised showdowns and folded hands. It excludes folds from exact totals and links each entry to the original hand.
- Seven focused tests and both browser review and multi-tab suites passed. Checked sorting, filters, direct links, empty showdowns and saved progress. Inspected the 320 pixel layout.


## 2026-12-29, 06:21 local

- Added the optional river bet comparison to finished hands after an opponent check. It uses the user's bet or a half-pot example after a check. The bet cannot exceed the stack. All-ins disable raises.
- Passed 13 calculation tests and browser checks. Confirmed one-chip all-ins, keyboard controls, private cards, independent practice settings and no changes to saved progress. Fixed the result header position in the scrolling review.


## 2026-12-29, 06:24 local

- The browser now checks the local river report against all 990 possible opponent holdings before display. It verifies individual hand-type counts and reasons for losing to the same hand type. Closing the review cancels the extra work.
- Matched PokerKit across 187,110 combinations in all 189 river exercises. Browser logic took 26 ms per hand in Node. Six focused tests and the review suite passed, including rejection of a false win on a shared royal flush.


## 2026-12-29, 06:26 local

- Added a way to browse all possible opponent hands by result and hand type. Each example compares both best five-card hands. Manual picks and range weights stay independent.
- The local browser test verified examples from every displayed group with PokerKit. Passed the review suite, including a board with 990 ties. Inspected the 320 pixel view and fixed the selector width.


## 2026-12-29, 06:29 local

- Verified dist/Riverlab-20261229-0628.exe with saved river betting reviews, optional bet examples and a searchable set of 990 opponent hands. Updated docs/LOCAL_RELEASE.md. Preserved the playing model, older builds and user data.
- Passed 764 tests with PyTorch. Excluded the three files referencing the excluded opponent. Both packaged browser suites passed. Verified 12 hands across both seats with nine trained postflop decisions.


## 2026-12-29, 06:32 local

- Added calculations for a private list of selected opponent hands. The list treats reversed card order as the same hand and accepts independent weights. Documented the public range reference before development.
- Passed 21 tests. Compared all 990 holdings against PokerKit in one river position. Verified weights, call value, ties, duplicates, removal and separation between lists.


## 2026-12-29, 06:33 local

- Added Compare selected hands to river review. The player can build a separate list, change each weight, remove hands and compare calling with folding. The list does not change saved progress or the main range.
- Four browser widths passed. Tested reversed cards, changing a 50% share to 20%, clearing, repeated additions and a board where every hand ties. Inspected the 320 pixel view.


## 2026-12-29, 06:35 local

- Added a calculation for how many additional full-weight holdings would change a river call comparison. It excludes holdings already selected and handles ties and half-chip prices. Documented a public source before implementation.
- Two focused tests passed. The threshold matched repeated exact additions in 400 scenarios. Verified exhausted ranges, equal returns and example holdings.


## 2026-12-29, 06:36 local

- Added What could change the call? to the selected-hand list. It shows the minimum additional full-weight holdings that could reverse the comparison. The example button previews an eligible hand without adding it.
- Passed 22 tests, the review suite and four browser widths. Verified that changing one weight moved the threshold from 32 to eight hands. The question stays hidden without a call price.


## 2026-12-29, 06:38 local

- Added a release check for impossible solver results on the river. It tests the payout limits from visible cards, including boards where every hand ties. It leaves earlier streets and bets with future responses alone.
- Passed 25 tests and audited the 192 local questions. All 48 closing river decisions passed. One had tighter limits than the chip totals alone would imply.


## 2026-12-29, 06:40 local

- Added solver share comparisons to weighted hand types and individual holdings after graded river calls and closing checks. The app excludes first checks, live hands and ungraded questions.
- Passed 27 tests and local browser checks. Compared all 48 eligible questions with the training archive to within 0.000001 share. Confirmed that editing a list preserves grades and storage.


## 2026-12-29, 06:42 local

- Fixed the independent river audit. It previously checked sorted counts and could miss a wrong kicker explanation. It now checks each explanation, category total and both opponent cards.
- Passed 27 focused tests and the full offline audit of 253 river questions and 250,470 possible hands. The new tests rejected changed explanations with identical counts and swapped category totals.


## 2026-12-29, 06:46 local

- Verified dist/Riverlab-20261229-0645.exe with individual hand weights, call comparisons and solver references. Updated docs/LOCAL_RELEASE.md. Older copies, the playing model and saved user hands remain unchanged.
- Passed 775 tests with PyTorch. Excluded the three files that reference the excluded opponent. Both packaged browser suites passed. Verified 12 hands in both seats with 12 trained postflop decisions.


## 2026-12-29, 06:48 local

- Reproduced and fixed a navigation error. Changing between Play and Practice while a request was pending could skip the drill or leave an unfinished hand behind. The app now loads the final page after the first request settles.
- Verified both directions, an interrupted reload, two rapid page changes and a failed drill. The original hand resumed without dealing again. The complete local browser suite passed.


## 2026-12-29, 06:50 local

- Made live raise labels show the total explicitly. The chip preview now gives the opponent's call price and the resulting pot before submission. It removes both figures for invalid input.
- Passed 21 tests, including fresh chip movements on 120 simulated deals. Verified live controls in seven browser hands across both seats. Inspected the 320 pixel layout.


## 2026-12-29, 06:51 local

- Added Pot % to the live table. It offers up to eight legal sizes. Raises use the pot after calling. Selecting a shortcut only updates the preview.
- Passed 22 pricing tests. Replayed every available shortcut across 12 opening, betting, raising and all-in situations. Verified all six legal opening shortcuts on the 320 pixel table.


## 2026-12-29, 06:52 local

- Fixed an unsafe size reset. After an invalid edit, switching pages could restore a 20,000-chip all-in and enable submission. The app now keeps the invalid entry and blocks that wager until corrected.
- Reproduced the issue before the fix. Passed checks for 20,001 chips, an empty entry, 99.5 and 199. A legal preset restores submission. New deals start clean. Two-tab progress checks passed.


## 2026-12-29, 06:53 local

- Fixed a validation gap in hand review. The browser previously accepted impossible model moves when the percentages added to 100%. It now checks each move against the public betting state and requires an explanation and source.
- Seven tests passed, including 96 independent simulated hands and 19 invalid explanations. A damaged live response now leaves the score unchanged. Retry recovered the original hand exactly once.


## 2026-12-29, 06:55 local

- Added Replay from move under each verified hand decision. The replay starts before that move. Returning restores the same decision and comparison inputs. Folded hands stay hidden.
- Passed the browser review suite. Tested each move from seven fresh local hands across both seats. Verified the board, hidden cards, call price, keyboard focus and return from the result.


## 2026-12-29, 06:57 local

- Added the pot before and after each verified move in hand review. Raises separate the call from the extra chips. Folds show the uncalled return and the matched pot.
- Passed 23 pricing tests and the browser review suite. The new check reconciled every move and final pot in 96 fresh hands. It also verified the 1,500-chip addition on a raise to 1,800.


## 2026-12-29, 07:03 local

- Verified dist/Riverlab-20261229-0659.exe with pot-based sizing, navigation fixes and replay from a specific decision. Updated docs/LOCAL_RELEASE.md. Kept the playable model, older builds and saved hands unchanged.
- Passed 780 tests with PyTorch. Excluded three files that reference the excluded opponent. The isolated source, packaged browser and Big pots checks passed. Verified 12 hands across both seats and 21 trained postflop decisions.


## 2026-12-29, 07:05 local

- Fixed live hand checks that accepted wrong showdown labels, outstanding bets and raise limits after payout. The browser now checks both hand types against the cards before scoring. Earlier saved reviews remain readable.
- Reproduced both failures before the change. All 30 play and pricing tests then passed. The local browser suite passed with the installed strategy model. This change is in source after the 06:59 build.


## 2026-12-29, 07:06 local

- Added a breakdown of each action's cost in Try a different mix. Compare the selected answer, Qwen, solver, even split or custom sliders against the best action. This measures a single decision against a fixed opponent.
- All 29 practice tests passed. Verified all 192 drills and checked each contribution against independent chip arithmetic. The local browser suite passed with keyboard changes, rounded costs and the original grade. Updated docs/PRACTICE_REVIEWS.md. Source only after the 06:59 build.


## 2026-12-29, 07:10 local

- Added Which hands do your cards block? to river reviews. Select either card or both to see how many hands disappear in each category. Documented the source and the 1,081 to 990 count in docs/PRACTICE_REVIEWS.md.
- Nine river tests passed. PokerKit verified all four selections on seven boards, including the last possible four of a kind. Checked the 320-pixel layout and passed the local browser suite for practice and Big pots.


## 2026-12-29, 07:11 local

- Added Inspect a removed hand to the blocker table. It shows the selected unavailable hand, the cards you hold and its best five on the board. Changed selections clear examples outside the new list.
- Passed the live browser suite. Checked every option for duplicate pairs and board conflicts. PokerKit checked the displayed five cards on examples with one and both blockers. Inspected the 320-pixel view.


## 2026-12-29, 07:13 local

- Fixed incomplete preflop charts. The browser now rejects missing or duplicate paths, illegal raises, wrong seats and damaged hand frequencies. It finds the first decision even when the server reorders the nine charts.
- Reproduced the failure with a missing chart. All 24 validation and price tests passed with 18 damaged chart sets. The practice browser suite recovered from incomplete and damaged responses and accepted the reordered charts.


## 2026-12-29, 07:15 local

- Added Earlier moves to the preflop charts. It calculates the selected player's earlier raise frequencies and flags rare paths. For example, the apparent 50% call with 72o follows two raises that occur together under 0.001% of the time for this hand.
- Verified all 1,521 chart and hand combinations against the local tree. Both tests and the isolated browser suite passed. Inspected the 320-pixel view. Recorded the research source and example in docs/PRACTICE_REVIEWS.md.


## 2026-12-29, 07:17 local

- Changed preflop keyboard navigation from 169 Tab stops to one. The arrow keys select a hand. Home and End move along a row. Ctrl+Home and Ctrl+End select AA and 22. Moving between hands now updates only the selection and its details.
- The live browser suite passed. Checked all four edges, focus, the selected hand description, all nine charts and the 320-pixel view. Documented the W3C guidance and controls.


## 2026-12-29, 07:18 local

- Added an exact preflop chart comparison to completed hand reviews. It shows how often the chart plays your starting hand versus all hands for that seat. A custom raise stays separate. The table never uses opponent cards.
- Three chart tests passed. Checked 11,934 starting hand and chart combinations, both card orders, invalid cards and unsupported paths. Seven new hands passed browser checks for both seats and replay.


## 2026-12-29, 07:22 local

- Verified dist/Riverlab-20261229-0720.exe. It includes blocker examples, earlier preflop moves, keyboard controls, chart comparisons, action costs and stronger live hand checks. Updated docs/LOCAL_RELEASE.md. Retained existing models, hands and previous executables.
- All 784 included tests passed. Excluded three files that reference the excluded opponent. The practice, two-tab, packaged browser and Big pots checks passed. The executable completed 12 hands in both seats with 24 trained postflop decisions.


## 2026-12-29, 07:24 local

- Added Practice this line under Ranges. Each round tests eight distinct starting hands. It skips rare paths and near ties, shows all frequencies after each choice and offers a retry for missed hands. These exercises test recall, not expected chip value.
- Four chart tests passed. Verified the public pot and call against the engine on all nine lines. Browser tests covered every line, two deliberate mistakes and a perfect retry. Checked 320-pixel layouts and unchanged saved progress.


## 2026-12-29, 07:26 local

- Added practice for one starting hand across all eligible preflop sequences. Each line appears once. After an all-in question, the feedback separates the break-even share from the call frequency.
- Five chart tests passed across 920 eligible decisions. The browser verified all nine AKs questions, the three-line 72o filter, all four all-in prices, keyboard focus and unchanged progress. Inspected the 320-pixel answer.


## 2026-12-29, 07:27 local

- Linked preflop practice to filtered saved hands. The quiz shows the player's actual cards. It reveals the original move after the answer and keeps unsupported sizes separate. It excludes future information and opponent cards.
- Passed the private browser check with five saved decisions across both seats, a custom opening, an unsupported line and an all-in. Verified filter changes and unchanged progress. All 28 chart and pricing tests and both practice and progress browser suites passed.


## 2026-12-29, 07:29 local

- Reproduced a grading failure. A damaged answer could assign chips to folding or return more than the pot after calling. Added checks against both stacks, the actual call price and possible river results before updating progress.
- Passed the full practice browser suite and two payout tests. All 192 charted postflop drills and three fallback questions passed. Ten impossible payouts failed as expected, including tie-only boards and guaranteed wins.


## 2026-12-29, 07:31 local

- The practice browser now reconstructs each solver pot from the original bet history before displaying the question. It checks fractional amounts, betting order, stacks, legal raise sizes and duplicate amounts. Updated the browser fixture to include a complete betting history.
- All 195 stored and fallback cases plus two special cases passed. Rejected 769 damaged cases. Passed 26 pricing and payout tests, the practice browser suite and two-tab progress tests.


## 2026-12-29, 07:32 local

- The practice table now shows each player's chips on the current street. It uses the verified history and hides opponent cards. The browser rejects injected opponent cards, bet totals, results and model estimates before a question.
- Passed 27 pricing and payout tests plus the browser review suite. Checked all 195 current-street totals, both sides of a fractional raise and the 1,312.5-chip bet on a 320-pixel screen.


## 2026-12-29, 07:33 local

- Added Compare chip totals before and after a solver answer. It shows added chips, remaining stack, returned bets, the opponent's call and the resulting pot. It uses only public actions.
- All five payout tests and the practice browser suite passed. Verified chip conservation across all 195 questions and a 247.5-chip call. Inspected the 320-pixel view for an over 3,000-chip raise.


## 2026-12-29, 07:38 local

- Verified dist/Riverlab-20261229-0736.exe with 920 eligible preflop quiz decisions, saved preflop practice and postflop chip comparisons. Updated docs/LOCAL_RELEASE.md. Previous builds, saved hands, the active model and frozen evaluation data stayed unchanged.
- All 791 included tests passed. Excluded three files that reference the excluded opponent. Isolated source and packaged browser checks passed, including Big pots recovery. The build completed 12 local hands across both seats with 15 trained postflop decisions.


## 2026-12-29, 07:41 local

- Added optional estimates to Big pots before a river call or fold. Feedback distinguishes a price-consistent choice from the result on this deal. The tab excludes repeats after the first reveal, including the opposite seat. Recorded public references in docs/LARGE_POTS.md.
- Seven tests passed with 640 price and choice cases, ties and break-even checks. The Big pots browser suite passed at four widths. Checked both modes, locked estimates, the default opt-out and unchanged progress.


## 2026-12-29, 07:42 local

- Added a summary of recorded estimates across call exercises. It compares expected and observed shares in four groups, checks whether choices followed the price and explains the error calculation. It excludes repeated deals and unrecorded hands.
- Three arithmetic tests and the targeted browser test passed. Verified all group boundaries, ties, repeats, reload, and the 320-pixel layout with all four groups visible.


## 2026-12-29, 07:43 local

- Added Next unrevealed deal after large-pot calls and folds. It respects the current filters and skips every previously revealed seat and opponent from the same deal. Skipped hands remain eligible.
- Completed a 60-deal browser round without duplicate cards. Checked wraparound to a skipped first hand, the last deal, both opponent filters, hidden cards and keyboard focus. The full Big pots browser suite passed.


## 2026-12-29, 07:45 local

- Added Practice these call prices to the estimate summary. The quiz prioritizes choices that went against the player's own estimates. It keeps the exact seat and price, then explains the difference in chips after each answer.
- Passed 28 tests. Checked both choices on all 64 lines and verified that quiz data exclude opponent cards and results. The browser verified question order, retrying a single miss, keyboard focus and unchanged estimates.


## 2026-12-29, 07:48 local

- Added a read-only audit of the final river price in 400,000 archived hands. The specialist folded to 701 large river raises against CFR-NLHE. Calling all 701 instead would have lost another 8.12 BB/100 across 100,000 hands. This comparison cannot grade the earlier bets.
- Ten tests passed. Verified every paired block, all closing decision totals and all 854 CFR-NLHE river folds with earlier river bets. Kept the nine flagged WizGTO blocks separate in the sensitivity check. No strategy changed.


## 2026-12-29, 07:50 local

- Added river price comparisons to the offline dashboard. Select the playing policy, pot size and whether to exclude flagged histories. It checks the audit totals against the original results before rendering.
- All four price tests and dashboard checks passed at 1,100, 768, 390 and 320 pixels. Verified both policies, both pot sizes and the 98,200-hand WizGTO subset. The previous dashboard matched its source before regeneration.


## 2026-12-29, 07:53 local

- Checked all 31,433 final river decisions across 400,000 archived hands with a separate betting parser and PokerKit. Both full samples and both samples without flagged blocks matched. The check reads existing deals and changes no weights.
- All 11 tests passed. Covered the 20 BB boundary, limps, checked streets, reraises, split pots and incorrect chip totals.


## 2026-12-29, 07:55 local

- Extended river estimates and price practice to all eight raise responses in the betting exercise. Checking first now counts as seeing the deal. The summary combines both exercises and skips repeat estimates.
- Passed 185 focused tests and the full Big pots browser suite at four screen widths. Verified both paths to a raise, a split pot, and a 3,944-chip call into 7,888 chips. Source update only.


## 2026-12-29, 07:58 local

- Added call versus fold averages to saved all-in reviews when you called on the flop or turn. The comparison uses the two revealed hands and every possible finish from that street. It hides the price during example turn changes.
- Five tests passed, including 67 call price cases. The browser verified a winning hand where folding averaged 10,809.09 chips more. Checked 320 and 1,100 pixels.


## 2026-12-29, 08:01 local

- Added Call or fold on the turn under Practice. Ten examples use exact cards, including a break-even call and the same cards at two prices. Each answer shows the calculation and lets you inspect all 44 rivers.
- PokerKit independently checked 440 outcomes per round plus the retry. Full local play, review, practice, ranges and simultaneous saves passed at 320 and 1,280 pixels. Solver grades and saved hands stayed unchanged.


## 2026-12-29, 08:03 local

- Added Practice saved all-in calls to Progress. It uses only verified flop and turn calls matching the filters. The exercise hides later cards and the saved result. After a flop answer, choose any turn and inspect all 44 rivers.
- Passed 14 tests. Browser checks covered closing during enumeration, changing the turn, street filters and saved data at 320 and 1,100 pixels. The ten fixed examples still passed.


## 2026-12-29, 08:04 local

- Fixed the all-in quiz buttons. The visual order now follows keyboard focus. Each button measures at least 44 pixels in both directions. Incorrect answers use a separate color and label.
- Checked screenshots and tested keyboard order at 320 and 1,100 pixels. All ten examples and one retry passed at each width.


## 2026-12-29, 08:07 local

- Built and verified dist/Riverlab-20261229-0805.exe as a separate local copy. It adds river estimates and retries, ten all-in examples, and saved call practice on the flop and turn. Previous copies and the default model remain unchanged.
- Passed 808 tests with the three excluded files omitted. Verified 189 river exports, 192 solver drills, both packaged browser suites and 12 hands in both seats. The model made 21 postflop decisions.


## 2026-12-29, 08:09 local

- Strengthened the local table audit. It now checks every offered move, minimum and maximum wagers, suggested moves in reviews, and custom wager prices. It checks the nearest menu size without treating it as the actual wager.
- Five tests passed across both seats, including a one-chip all-in, a short raise, a custom reraise and 17 damaged replies. Verified 12 fresh hands with the fallback and 12 with the 08:05 executable. Both runs included 18 postflop decisions.


## 2026-12-29, 08:10 local

- Extended the local table audit across consecutive moves. It rejects changed cards, replaced bets, extra player moves and altered review menus. It also resumes every hand after each move and compares the reply.
- All six tests passed. Verified another 12 hands per copy. The executable made 21 postflop model decisions. The isolated copy made 18 fallback decisions.


## 2026-12-29, 08:13 local

- The table audit now checks card codes and rejects repeated cards or extra community cards after folds. Three older test examples lacked newly required wager fields. Added the missing fields using the actual engine limits and kept all rejection checks.
- All 22 focused tests and 814 tests in the allowed suite passed. Three files for the excluded opponent stayed out. The 08:05 executable passed a fresh 12-hand check with 18 postflop model decisions.


## 2026-12-29, 08:16 local

- Compared betting versus checking on the button in the frozen 400,000-hand archive. Against CFR-NLHE, the specialist's recorded bets gained 12.24 BB per 100 button hands over checking. The large-pot interval includes zero. WizGTO folded 2,946 times in 3,008 responses. This unusual pattern needs a separate check.
- Verified both policies with PokerKit. Passed 15 tests and reproduced the previous price totals after sharing the paired history checks. No models changed.


## 2026-12-29, 08:20 local

- Replayed 600 WizGTO hands with separate processes for the pinned and accelerated strategies. After an initial short sample, the audit now counts short estimates explicitly. The complete run had none. All 1,314 decisions matched between evaluators.
- Both replays differed from two archived moves. The 18 replies after a river check and button bet matched exactly. All were folds. Two tests passed for short estimates, mismatched actions and public histories.


## 2026-12-29, 08:22 local

- Checked opponent river responses against the exact cost of calling. WizGTO folded to 2,946 bets but gained only 0.11 BB/100 compared with calling them all. The interval includes zero. CFR-NLHE folds gained 9.99 BB/100 in large pots and lost 5.02 in smaller pots. These comparisons use all 50,000 button hands per opponent.
- Passed 20 tests. Verified all chip transfers against the button report, including split pots and reraises. The archive and weights stayed unchanged.


## 2026-12-29, 08:24 local

- Added button bets and opponent replies to the offline dashboard. The display separates Riverlab's bet value from the opponent's reply value. It shows both policies, three pot filters and the sample without flagged blocks.
- All 27 focused tests passed. Dashboard checks passed at 320, 390, 768 and 1,100 pixels. Checked the narrow layout visually. Verified the previous dashboard matched its source before regenerating it.


## 2026-12-29, 08:25 local

- Reproduced a hidden-card problem on 2930000003:232. After skipping one seat, the quiz let the player record an estimate from the other seat with both hands known. Estimates and unrevealed navigation now account for skipped seats.
- Verified the failure before the fix. Browser checks passed across 60 distinct deals, both opposite-seat repeats and the same-seat repeat. The fix is in source after the 08:05 build.


## 2026-12-29, 08:28 local

- Added Face a bet in Big pots. Play the big blind on 125 existing training deals. Replays stop at Riverlab's bet. Answers compare both closing choices with the recorded CFR-NLHE move, including eight raises. The original export stays intact.
- Checked both answers on all 125 deals. Verified prices, hidden cards, split pots, filters, replay, export and cross-seat estimates. The full Big pots browser suite and 208 focused tests passed. Source update after the 08:05 executable.


## 2026-12-29, 08:31 local

- Built dist/Riverlab-20261229-0829.exe with Face a bet and the fix for skipped seats. Kept all previous versions and the default model.
- Verified the isolated source copy, both packaged browser suites, 189 exports and 192 solver drills. Twelve fresh hands in both seats passed the table audit, including 12 model decisions after the flop.


## 2026-12-29, 08:34 local

- Added Compare both seats after answering Bet or check and Face a bet. Select a river line to see earlier payments, river payments, uncalled chips, payouts and final stacks. Kept the choice and recorded play separate.
- Passed 11 tests. Replayed 391 possible endings with PokerKit on all 125 deals. Checked both seats at 320 and 1,280 pixels. Fixed clipped menu text and verified the narrow view.


## 2026-12-29, 08:37 local

- Extended Compare both seats to all 64 river call exercises and saved river showdowns. Each recorded raise adds a call and fold alternative. The app offers a closing check only after the big blind checks. Folded and inconsistent saved hands stay excluded.
- Passed 17 focused tests, all Big pots browser checks, saved reviews with two raises, practice and two-tab checks. Verified both opening seats and a 950-chip uncalled return.


## 2026-12-29, 08:39 local

- Validated 63 additional river endings against PokerKit on three separate deals. Both seats opened the betting. Cases include a split, four raises and a short all-in.
- All 3 transfer tests passed. All 454 endings matched the engine. No change to the default strategy.


## 2026-12-29, 08:40 local

- Added the change in each final stack against original play. Keyboard and touch controls restore the original line or the practice answer without changing the score.
- Verified all five endings and both shortcuts at 320 and 1,280 pixels. Saved-hand checks passed at 320 and 1,100 pixels. Confirmed that the browser kept saved hands intact.


## 2026-12-29, 08:42 local

- Added a break-even share filter to Recent hands. It uses the same exact 20% and one-third boundaries as Final calls. Clear filters now works even when hands still match.
- All 10 tests passed, including 1,280 filter combinations against PokerKit. Practice and two-tab browser checks passed. Inspected the 320-pixel view.


## 2026-12-29, 08:43 local

- Added Pot if called to find large decisions that ended in a fold or raise. Each result distinguishes the final matched pot from the pot after a possible call. Improved phone text.
- Passed 10 tests, including 7,680 filter combinations, plus both practice browser suites. Verified the example with a 50 BB final pot and 90 BB after a possible call.


## 2026-12-29, 08:47 local

- Ran the full local regression check for the new hand reviews. All 840 selected tests passed. Excluded the three test modules for the opponent the user declined.
- Source browser checks passed for table play, Progress, practice, saved hands, 125 defending scenarios and all 632 replay frames across 64 river calls. No model changes.


## 2026-12-29, 08:48 local

- Reproduced two false showdown matches from inconsistent saved pots, including a split. Ending filters and board practice now check the pot against all moves. Fold filters also reject duplicate visible cards. Original records remain intact.
- Passed 18 focused tests, practice and two-tab browser checks. Four inconsistent examples stayed out of the verified groups.


## 2026-12-29, 08:50 local

- Built dist/Riverlab-20261229-0848.exe with both-seat river comparisons, both new hand filters and saved-pot checks. Kept previous copies and weights.
- Verified 189 exports and 192 drills. Both packaged browser suites passed. Checked 12 fresh hands in both seats, including 18 model decisions after the flop.


## 2026-12-29, 08:52 local

- Added an exact comparison of recorded flop and turn calls against folding across every remaining board. Each call has equal weight. It excludes preflop, river, hidden cards, mismatched decisions and inconsistent results.
- Six tests passed. Checked 36 saved-hand variants from six new validation deals against PokerKit. The four eligible calls matched independent chip totals and exact fractions.


## 2026-12-29, 08:53 local

- Added How much did the last cards change? to Final calls versus folding. It counts boards on demand, shows actual and average differences against folding and opens each hand. Closing the panel or changing filters cancels unfinished work.
- Passed 16 focused tests and browser checks at 320 and 1,100 pixels. Two test calls gained 402 BB on the actual cards but averaged -107.90 BB. Verified saved data stayed intact.


## 2026-12-29, 08:55 local

- Added a turn and river breakdown to each all-in review. Example turns stop at their own average. Restore turn brings back the actual river and result.
- Seven tests passed. The chip changes balanced exactly across 135 possible turns and 5,940 ordered finishes scored with PokerKit. Checked saved reviews at 320 and 1,100 pixels.


## 2026-12-29, 08:57 local

- Added Compare all 45 turns after an early all-in. Cards with the same effect share a group. Each group shows the change from the flop average and the share across 44 rivers.
- Eight tests passed. PokerKit confirmed 90 turn assignments, including a guaranteed win. Verified keyboard selection, alternative turns, the original card and the narrow layout in both browser sizes.


## 2026-12-29, 08:57 local

- Extended Compare all 45 turns to saved call practice after grading. No card starts selected. The exercise does not identify the actual turn or river.
- Browser checks at 320 and 1,100 pixels passed. Verified card selection, resetting the choice, changing questions and leaving saved records intact.


## 2026-12-29, 09:00 local

- Added Call or fold on the flop with ten local questions. It covers split pots, a draw at two prices and an exact break-even decision. Players can review all turns and rivers or retry missed questions.
- PokerKit checked 8,910 complete boards for nine distinct deals. Verified all ten grades and a retry at 320 and 1,100 pixels. The browser preserved the current solver drill and saved scores.


## 2026-12-29, 09:02 local

- Added an adjustable call price to flop and turn exercises and saved all-in reviews. It identifies the nearest whole-chip prices where the better choice changes. The original grade stays fixed.
- All 9 tests passed, including every one of the 2,070 possible share counts. Checked all 20 exercises and both retries at two browser widths. Confirmed that one chip changes the answer at 13,697.


## 2026-12-29, 09:05 local

- Ran the full source checks after the new all-in practice work. All 844 selected tests passed. Excluded three test files for the opponent the user declined.
- Local play, hand review, preflop ranges, solver practice, progress recovery and simultaneous browser saves passed. The source diff passed the whitespace check.


## 2026-12-29, 09:08 local

- Built dist/Riverlab-20261229-0905.exe with 10 new flop questions, whole-chip price comparisons and all-in results by card. Kept the default strategy and earlier versions.
- Verified 189 exports and 192 solver drills. Both packaged browser suites passed. Twelve fresh hands across both seats passed, with 12 model decisions after the flop.


## 2026-12-29, 09:12 local

- Audited the first postflop decision with a pot of at least 20 BB after calling. Against CFR-NLHE the specialist faced 13,474 such decisions. Folding every time would have cost another 55.91 BB/100. The +1.94 difference against the earlier policy remains uncertain.
- Passed 12 tests on separate validation deals. Verified the settlement of 400,000 archived hands and reproduced the paired rates and intervals. No training or policy changes.


## 2026-12-29, 09:14 local

- Added First large wager faced under Recent hands. It compares actual results with an immediate fold and replays the first qualifying action. Raising the pot minimum changes the replay point. Other filters never substitute a later decision.
- Passed 13 tests and both practice browser checks. PokerKit, browser and archive calculations agreed on fresh validation deals. Verified 320-pixel layout and hidden cards.


## 2026-12-29, 09:17 local

- Added the first wager comparison to the offline match report. Switch between the two policies or exclude flagged blocks. Each street shows actual, fold and difference, with a paired summary below.
- Passed 18 tests and offline browser checks at four widths. Rejected eight inconsistent report variants. Verified that the original report matched its generator before updating it.


## 2026-12-29, 09:18 local

- Added a public-chip calculation for trying alternate moves during saved replays. It checks the legal range, including short all-ins, and accounts for returned chips, raise costs and pots after a call.
- Passed 24 tests. Verified over 500 options across 36 fresh validation deals. Played over 100 alternative moves in PokerKit, including the opponent's call when possible.


## 2026-12-29, 09:20 local

- Added Try a different move to saved replays. Preview a check, fold, call, custom amount or all-in on your turn. Show recorded move reveals your action without revealing the next card or the other hand.
- Passed practice and two-tab browser checks. Verified keyboard sizing, rejected four bad inputs and reproduced each user payment during a real local play sequence. Inspected the phone layout.


## 2026-12-29, 09:21 local

- Added Practice these prices to First large wager faced. It asks about one decision per hand, including folds, while keeping later cards and the recorded response hidden until grading.
- Both practice and two-tab browser suites passed. Changing the minimum from 20 to 50 BB moved the same hand's question from flop to turn. Verified the original response stayed hidden during a retry.


## 2026-12-29, 09:23 local

- All 859 selected tests passed after integrating the first-wager audit, comparison and replay controls. Excluded the same three test files for the opponent the user declined. The edited source files passed the whitespace check.


## 2026-12-29, 09:26 local

- Built dist/Riverlab-20261229-0923.exe with first large wager reviews, focused price practice and alternate replay moves. Preserved all previous builds, weights and the default opponent.
- Verified 189 exports, 192 drills and both packaged browser suites. Checked the new replay controls at 320 and 1,100 pixels. Twelve fresh hands in both seats passed with 12 model decisions after the flop.


## 2026-12-29, 09:29 local

- Reduced the height of a 100-hand list at 320 pixels wide from 8,276 to 1,502 pixels. Previous, Next and a selector show ten hands at once or the entire list. Filters, totals, quizzes and replays still use every matching hand.
- Practice and two-tab checks passed. Verified 100-hand and 13-hand lists at 320 and 1,120 pixels, including partial pages, keyboard focus, sorting and opening a loss.


## 2026-12-29, 09:35 local

- Fixed Practice clipping on small phones. Before the fix, all 192 questions needed scrolling to read the moves at 320 by 568. Short landscape screens now have a Filters button. It keeps the selected values during rotation.
- All 3,840 default layouts passed. Checked 44-pixel move targets, visible hands, overlap, keyboard selection and the 20 BB filter on rotation. The test left the progress record unchanged.


## 2026-12-29, 09:37 local

- Added Progress shortcuts for Hands, Practice and Reviews. Mistakes and Report appear only when available. Back to top returns keyboard focus to Progress. Readers can skip the full hand list.
- Both practice and two-tab checks passed. Tested shortcuts for a 100-hand list at 320 and 1,120 pixels and all five targets with queued mistakes. The current page, URL and saved scores stayed unchanged.


## 2026-12-29, 09:38 local

- Added filters for the player's seat and number of raises before the flop. Saved price exercises, first large wagers, replays and totals follow both choices. Records with incomplete betting histories stay out of the raise groups.
- All 25 targeted tests and both browser suites passed. Verified 12 groups against PokerKit, including blind folds, all-in calls, raises and limps. Checked 100-hand pagination and a 3-bet loss from the small blind.


## 2026-12-29, 09:40 local

- All 860 selected tests passed after the practice layout and saved hand changes. Kept the three existing test exclusions for the declined opponent. The tracked source changes passed the whitespace check.


## 2026-12-29, 09:43 local

- Built dist/Riverlab-20261229-0941.exe with 10-hand pages, seat and raise filters, Progress shortcuts and small-screen practice. Preserved earlier builds and the default playing model.
- Checked 189 exports, 192 drills, both packaged browser suites and all 3,840 drill layouts. Verified 12 new hands in both seats with 12 model decisions after the flop. Updated docs/LOCAL_RELEASE.md.


## 2026-12-29, 09:48 local

- Fixed clipped live moves and missing stacks on phones and short laptop windows. The old layout failed at 13 of 20 screen sizes. Added 20 PokerKit positions, including raises, calls for the full stack and completed hands.
- Passed 800 Play layouts and 7,680 Practice layouts at 40 sizes. Live play, review, ranges, practice and concurrent hand saves passed in a private browser. These changes are in source.


## 2026-12-29, 09:50 local

- Added Where losses grew to the first large wager review. It splits extra losses into the call price, any raise above that price and all later payments. Select a payment to replay the position before the move.
- All 15 first-price tests and both browser suites passed. Compared seven fresh validation deals against PokerKit, including same-street raises and all-ins. Checked the 6 BB call and 10 BB later bet at 320 pixels.


## 2026-12-29, 09:52 local

- Verified the payment breakdown across all 400,000 recorded hands. Later payments accounted for 48.1% of additional losses against CFR-NLHE and 58.4% against WizGTO. Gains outweighed those losses on both samples. The CFR-NLHE policy difference remains uncertain.
- All eight new tests passed. Both policies and both sample selections matched the previous first-wager results and paired intervals. Wrote history_payments01/report.json and documented the findings. No model or archive changes.


## 2026-12-29, 09:54 local

- Added a cost chart to the offline first-wager comparison. It shows the call price, extra raise and later payments alongside gains over folding. It follows the policy and flagged-block settings.
- All 28 targeted tests passed. Checked both opponents at 320, 390, 768 and 1,100 pixels. Verified that chart shares total 100% and malformed costs stop rendering.


## 2026-12-29, 09:56 local

- Passed all 870 selected tests after adding loss replays, the archive payment check and the cost chart. Kept the three existing exclusions. Checked whitespace directly in 13 source, test and documentation files, including untracked files.


## 2026-12-29, 09:59 local

- Built dist/Riverlab-20261229-0956.exe with payment replays and the live layout fixes. Verified both packaged browser suites, all 8,480 layouts, 189 exports and 192 questions. Twelve fresh hands across both seats produced 18 model decisions after the flop. The prior builds, frozen hands, weights and default model remain intact.


## 2026-12-29, 10:02 local

- Added Find call amount and price to Progress. It uses both players' street totals to teach the cost of calling a raise. It grades chips and percentages separately and retries a decision once per round if either answer was wrong.
- All 25 price and wager tests passed, including 160 PokerKit hands. Practice and two-tab browser checks passed. Verified mixed errors, invalid input, retries and no score changes. Checked a 320-pixel screen.


## 2026-12-29, 10:04 local

- Added Facing another wager to saved hands. Review the next wager after the first large decision, including a raise on the same street. Replay that spot or practice the chip amount and price. The comparison counts each hand once.
- All 16 first-price tests and both browser suites passed. Compared seven new validation hands to independently replayed folds. Checked the first-decision filters, 20 BB threshold, repeated raises and damaged histories.


## 2026-12-29, 10:06 local

- Checked second wagers across 400,000 archived hands. The specialist faced 2,002 second wagers against CFR-NLHE. Folding all of them would have cost 29.57 BB/100 more across the match. The 0.62 BB/100 difference versus the earlier policy remains uncertain.
- All 17 first and second wager tests passed. Results matched independent PokerKit folds and reconciled with the first-wager report. Wrote history_second_price01/report.json without changing the frozen inputs.


## 2026-12-29, 10:08 local

- Added Facing another wager to the offline comparison. Each policy now shows same-street and later-street contributions, counts and the combined interval. The panel warns that first and second wagers share hands.
- All 31 targeted tests passed. Checked filter changes and panel widths at 320, 390, 768 and 1,100 pixels. Verified that malformed rates, counts and intervals stop rendering.


## 2026-12-29, 10:10 local

- Fixed saved-hand replay accepting repeated cards, invalid card names and incomplete showdown boards. A damaged record remains visible with an explanation. Folded opponent cards never affect the check. A malformed review field now triggers protected recovery instead of a browser error.
- All 46 targeted tests and both practice browser suites passed. Checked duplicate cards across both seats, rejected incomplete boards, and confirmed that recovery preserves the original browser save.


## 2026-12-29, 10:12 local

- Passed all 873 selected tests after adding the second wager audit and the call amount quiz. Kept the three existing exclusions. Checked source whitespace and Python syntax.


## 2026-12-29, 10:15 local

- Built dist/Riverlab-20261229-1012.exe with second-wager reviews, the two-part call quiz and saved card checks. Kept previous builds, the default opponent and the existing weights.
- Both packaged browser suites, 8,480 layouts, 189 exports and 192 questions passed. Rechecked the two new quiz paths at 320 and 1,120 pixels. Verified 12 live test hands with 18 model decisions after the flop.


## 2026-12-29, 10:20 local

- Added a next-card study after flop and turn answers. It groups all unseen cards by the hand they make and shows which rank changes. The panel uses only the player's cards and visible board. No change to grades.
- PokerKit verified 5,952 next cards for 128 solver questions, plus 48 extra examples. All seven evaluator tests and the browser checks passed. Checked keyboard controls, unchanged scores and the 320-pixel layout.


## 2026-12-29, 10:21 local

- Added next-card comparisons to saved hand replays on the flop and turn. Arrow keys in the card list change the example without advancing the hand.
- Both practice browser suites passed. Two replays with the same visible cards and different hidden hands and runouts produced identical flop panels. Checked 47 and 46 choices and unchanged scores.


## 2026-12-29, 10:25 local

- Added Compare opponent hands to next-card practice and saved replays. It compares the same 1,035 possible opponent pairs before and after a turn, or 990 for a river. The examples show how a stronger hand can fall behind.
- All eight evaluator tests passed. PokerKit verified all 6,075 pair comparisons on six boards. Checked both studies with a live local server and the practice and two-tab suites. The paused test clock now advances the browser calculation.


## 2026-12-29, 10:27 local

- Added Before and With controls for each possible opponent pair. They show both sets of five cards and explain the first rank that separates them. The language describes the current leader before the river.
- Nine evaluator and card removal tests passed. Verified all displayed lead and tie changes in two replays and the new panel on live questions. Both practice browser suites passed.


## 2026-12-29, 10:30 local

- Passed all 875 selected tests and the isolated source browser checks without the optional model or drill bank. Verified syntax and whitespace. Kept the three existing exclusions.


## 2026-12-29, 10:34 local

- The desktop update interrupted packaging before it wrote the 10:30 executable. Confirmed the process had ended. Built dist/Riverlab-20261229-1031.exe with next-card practice, replay and opponent comparisons. Left prior outputs intact.
- Verified 189 exports, 192 questions, both packaged browser suites and 8,480 layouts. Twelve fresh hands in both seats passed with 18 model decisions after the flop. No model or training changes.


## 2026-12-29, 20:53 local

- Added optional pot shares against one example opponent in graded practice and saved replay. Counted every finish before and after the selected card. Left scores, hidden cards and the model alone.
- Passed 17 ranking and all-in tests. At 320 pixels PokerKit matched all outcomes and percentages on the flop and turn. Replay and two-tab tests passed, including rapid hand changes and identical public cards with different hidden deals.


## 2026-12-29, 20:54 local

- Added direct selection of both example opponent cards. The app finds the correct comparison group, preserves the chosen order and disables duplicate cards.
- The narrow practice test checked every menu option and matched the chosen group and shares to PokerKit. Inspected the 320-pixel display. Replay and two-tab checks passed.


## 2026-12-29, 20:56 local

- Added all 44 possible rivers against the chosen example opponent. Each river opens the final board and both best hands without revealing the saved outcome.
- Verified all 88 river results across a fresh flop and turn against PokerKit. Checked card replacement, both saved replay paths, score preservation and two-tab progress. Inspected the 320-pixel result.


## 2026-12-29, 20:58 local

- Grouped all 45 turns by final pot share for the selected opponent. Changing turns here keeps the two hands, selects the corresponding hand type and updates the list of rivers.
- Checked all 45 percentages and their order against PokerKit. Verified the new turn selection in practice and on two replay deals with different hidden cards. Reviewed the narrow screen. Replay and progress tests passed.


## 2026-12-29, 21:01 local

- All 875 selected tests passed with the same three exclusions. The isolated source copy passed local play, review, ranges, practice and simultaneous saves without the optional model or drill bank.


## 2026-12-29, 21:05 local

- Built dist/Riverlab-20261229-2101.exe with the hand comparison tools. Verified 189 exports and 192 solver questions. Updated docs/LOCAL_RELEASE.md. Preserved previous builds and weights.
- Packaged play and review passed. The first Big Pots browser launch hit ERR_NO_BUFFER_SPACE. A separate retry passed all library checks. All 8,480 layouts passed. Checked 12 fresh hands across both seats, including 15 postflop model decisions.


## 2026-12-29, 21:11 local

- Added a timing filter to Facing another wager. Select the same street or a later street to change totals, replay choices and practice questions together.
- Passed 18 first-wager tests against independent fold results. Narrow browser checks verified both groups, disabled empty choices, third-wager exclusion and unchanged progress. Review and two-tab suites passed.


## 2026-12-29, 21:12 local

- Linked the first and second large-wager decisions in replay. Browse the selected hands together or start a single hand at the next wager. Paid chips appear only at the second stop.
- Verified both directions, restart, skip, a third wager, hidden cards, narrow controls and second-only price questions. Review and two-tab suites passed.


## 2026-12-29, 21:14 local

- Added both prices and both fold results to the end of a paired replay. Earlier frames omit the table. The result explains why the two differences cannot be added.
- Verified all displayed amounts on a fold, a winning raise, a later loss and a split all-in. Checked hidden cards through the last river and inspected the narrow screen. Review and two-tab tests passed.


## 2026-12-29, 21:16 local

- Added a repeatable validation test on 64 new validation deals, both seats and 140 independently played folds. Checked all five chip thresholds, off-menu raises and filtered replays. The 20 BB group included 29 second decisions and four third decisions.
- All 20 focused tests passed. These deals stay separate from training, saved progress and archived matches.


## 2026-12-29, 21:17 local

- Added gains, losses and net results by first response. The comparison includes split pots. Separate buttons replay calls or raises from the first large wager.
- Verified both groups against the fold branches for every tested filter. Passed 20 focused tests, review and two-tab checks. Inspected the narrow display.


## 2026-12-29, 21:19 local

- All 876 selected tests passed in 87.49 seconds with the same three exclusions. JavaScript syntax and whitespace checks passed.


## 2026-12-29, 21:20 local

- Added paired wager and gain checks to the real server browser suite. Verified that a private browser keeps its original practice progress after the tests.
- The local trained source passed the new check. The isolated copy passed the full browser suite without optional data.


## 2026-12-29, 21:23 local

- Built dist/Riverlab-20261229-2121.exe with both wager replays and the gains table. Updated docs/LOCAL_RELEASE.md. Left earlier copies, training weights and frozen hands unchanged.
- Verified 189 exports, 192 solver questions, 8,480 layouts, both browser suites and 12 new hands across both seats. The model made 18 postflop decisions.


## 2026-12-29, 21:29 local

- Added a saved-hand comparison of both players' reply counts and rates by postflop wager size. Used the existing public price definition. No outside hands entered the table.
- Passed 21 focused tests. Checked both seats on 64 fresh validation deals against the engine and learning.opponents.context. Skipped 128 damaged copies. Verified the isolated and local server views at 320 pixels.


## 2026-12-29, 21:30 local

- Added street, bet type and pot thresholds to saved reply counts. A fold cannot hide a large price. The filters use the pot after a hypothetical call.
- Checked all 240 combinations of player, street, wager and pot against fresh validation records. Passed 21 focused tests and narrow browser checks. Verified opening bets, raises, all-ins and empty groups.


## 2026-12-29, 21:32 local

- Linked each size and the complete replies table to a replay queue. Each stop shows the public price, wager size and pot after calling. Stops go both ways within a hand.
- Passed all 21 focused tests, including exact replay stops for four size choices in both seats. Browser checks covered hidden actions, multiple stops, keyboard focus and saved progress. Both UI suites passed.


## 2026-12-29, 21:34 local

- Added a single-hand check for saved reply rates. It sets aside all matching decisions in each hand together. Select any displayed limit to replay an omitted hand. Documented the grouping reference first.
- Verified lowest and highest rates for 240 filter combinations by independently removing each hand. All 21 focused tests and both targeted browser checks passed. Inspected the 320-pixel table.


## 2026-12-29, 21:36 local

- Separated raise opportunities from all-in replies. Rows with no legal raise show N/A. Mixed samples show the rate when raising was possible and link only those replay stops.
- Verified one raise in two replies but one legal opportunity, a forced fold-or-call case, and both players across 64 validation deals. All 21 focused tests and both browser suites passed.


## 2026-12-29, 21:37 local

- All 877 selected tests passed with the same three exclusions. JavaScript syntax and whitespace checks passed.


## 2026-12-29, 21:41 local

- Built dist/Riverlab-20261229-2138.exe with the postflop response table, raise opportunities and single-hand checks. Updated docs/LOCAL_RELEASE.md. Preserved all model weights, prior copies and frozen hands.
- Verified 189 exports, 192 solver questions, both packaged browser suites and 8,480 layouts. Twelve fresh hands across both seats passed with 24 postflop model decisions.


## 2026-12-29, 21:47 local

- Added first versus latest scores for exactly the same solved questions. Each repeated drill has equal weight. A solver or question change resets its comparison. Documented the browser method before use.
- All 37 focused tests passed. Replayed the practice bank with unequal repeat counts and changed solutions. Browser tests covered scheduled and early repeats, reloads, damaged saves and simultaneous tabs.


## 2026-12-29, 21:49 local

- Added filters for due reviews, street and pot size to matched practice scores. An early retry cannot replace the last due result.
- Verified a correct due answer followed by an early mistake and empty filters. Fixed clipped text found at 320 pixels. Inspected the corrected view and checked controls at five widths.


## 2026-12-29, 21:50 local

- Added a retry button for the largest gap increase in the selected comparison. It skips retired keys and keeps previous answers hidden until grading.
- Verified that filters and library changes select the correct drill. Opening it left scores unchanged. The retry updated the next comparison. Review and two-tab suites passed.


## 2026-12-29, 21:52 local

- Added matched score totals to practice reports by street and pot size. Exported only aggregate counts and gaps for this section.
- The real desktop server and isolated three-drill copy passed grading, export, retry and reload checks. The browser suites verified grouped totals, private-field exclusion and recovery from damaged records.


## 2026-12-29, 21:54 local

- Found that an old 32.193 BB mistake could appear alongside a revised solution with a 1 BB gap. Incompatible comparisons now stay out of feedback, rankings and report details. The schedule stays intact.
- Tested a changed solver mix with unchanged values, a conflicting older gap, reload, report contents and a subsequent valid mistake. Both browser suites and 37 focused tests passed.


## 2026-12-29, 21:56 local

- Passed all 879 selected tests with the same three exclusions. JavaScript syntax and whitespace checks passed.


## 2026-12-29, 21:59 local

- Built dist/Riverlab-20261229-2156.exe with matched practice progress, filtered retry and report updates. Updated docs/LOCAL_RELEASE.md. Preserved all previous builds, weights and frozen hands.
- Verified 189 exports, 192 exercises, both packaged browser suites, 8,480 layouts and 12 new hands across both seats with 21 postflop model decisions.


## 2026-12-29, 22:07 local

- Fixed call prices in hand reviews, quizzes and size comparisons. A one-chip call into 39,999 now shows 0.0025%. Saved notes use matching chip counts. Prices just below 20% stay below the filter boundary. No strategy changes.
- Reproduced the zero-price error. Checked 21 fresh validation deals across all three postflop streets, legacy notes and size comparisons. Passed 77 focused tests, both browser checks and JavaScript syntax checks.


## 2026-12-29, 22:10 local

- Added How the bot chose to verified showdowns. It marks the played move, shows the bot's cards and best five on that street, and lets players try other draws. It hides after folds. The original draw stays unknown. Updated docs/PRACTICE_REVIEWS.md.
- Passed 16 focused tests including 105 mixes against the game sampler, a seven-hand browser sequence, and saved-hand checks for invalid data, private cards, replay, example draws and a one-chip call. Inspected the 320-pixel view. JavaScript and whitespace checks passed.


## 2026-12-29, 22:14 local

- CPU only until the user explicitly allows GPU work. Stopped the running test suite because it included GPU checks. Verified that no Riverlab or Python job was using the GPU. Updated the active schedule. Set CUDA_VISIBLE_DEVICES=-1 for local work. Skip GPU suites and use software rendering for browser checks.
- Before the CPU restriction, 881 selected checks passed and one isolated browser test failed to include the new price helper. Added the missing dependency. Both river list tests passed. The full rerun was interrupted. Next run the CPU-only checks before packaging.


## 2026-12-29, 22:17 local

- Added software rendering to all six browser checks. Each test browser now verifies eight graphics and video settings at startup. The scripts do not change the normal browser. Updated docs/LOCAL_RELEASE.md.
- Chromium confirmed software rendering and disabled WebGL. Passed the historical dashboard at four widths, practice reviews, two-tab progress and whitespace checks. CUDA stayed hidden.


## 2026-12-29, 22:19 local

- Passed all 877 selected CPU tests after adding the missing price helper. Skipped the two CUDA suites, one GPU comparison and the three previously excluded suites. The test process limited CPU libraries to two threads.


## 2026-12-29, 22:22 local

- Added filters for mixed strategies, less likely bot moves and moves under 5%. A hand opens at the matching decision. Wager filters require the same bet or raise. Documented results and limits in docs/PRACTICE_REVIEWS.md.
- Passed 24 focused tests. Compared 15 filter combinations against both seats of 24 fresh validation deals. Both browser checks passed with software rendering. Verified folded and inconsistent records stay out, plus the 5% boundary, replay and keyboard focus. JavaScript and whitespace checks passed.


## 2026-12-29, 22:24 local

- Passed all 878 selected CPU tests with the new bot move filters. One GPU comparison stayed deselected. The same five suites stayed excluded.


## 2026-12-29, 22:27 local

- Built dist/Riverlab-20261229-2224.exe with precise call prices, bot strategy examples and filters for uncommon bot moves. Updated docs/LOCAL_RELEASE.md. Kept the default, prior builds, archived hands and weights unchanged.
- Verified 189 exports, 192 exercises and both packaged browser suites with software rendering. Passed 8,480 layouts plus 12 fresh hands in both seats with 15 postflop strategy model decisions. All work used CPU only.


## 2026-12-29, 22:29 local

- Extended the local API audit to check each explanation against its street cards, exact chip price and recorded move probability. The audit rejects hidden strategy text after folds, impossible bot choices and incorrect final hand labels.
- Passed 25 focused CPU tests with fresh validation deals and deliberately incorrect notes. Verified 12 more packaged hands with 18 model decisions and 12 isolated fallback hands with 24 fallback decisions across both seats. Whitespace checks passed.


## 2026-12-29, 22:31 local

- Added an independent river check for the fallback percentages and the rule against folding an unbeatable hand. It scores all 990 possible opposing hands from the actor's perspective. Ties count half.
- Passed 25 focused tests, including forced wins, shared boards, false claims and both seats of three fresh validation deals. The new audit passed on 12 isolated fallback hands and 12 packaged hands. No GPU work.


## 2026-12-29, 22:34 local

- All 888 selected CPU tests passed after the explanation and river audits. The GPU comparison and five excluded suites stayed off. The test process ran at below-normal priority.


## 2026-12-29, 22:37 local

- Fixed saved reviews that still showed illegal moves, negative frequencies or a zero chance for the bot's played move. Verified older notes use their saved probability. Humans can still choose custom moves. A live folded hand must contain the standard privacy message.
- Passed 20 focused CPU tests plus the practice and two-tab browser checks with software rendering. Confirmed the original save remains unchanged and the chip timeline still works when a strategy fails validation.


## 2026-12-29, 22:38 local

- Added direct replay from each nonzero fold, call or raise count in the response table. Replays show both wager size and the break-even share. The street, size, player and pot filters stay active.
- Verified 40 seat, size and action combinations on 64 validation hands. All 27 focused CPU tests passed. The private browser checked all-ins, hidden cards, keyboard focus and matching replies. Inspected the 320-pixel view. JavaScript and whitespace checks passed.


## 2026-12-29, 22:42 local

- Added six river bluff price examples to Practice and a quiz based on filtered river wagers in Progress. Both hide private cards and replies. Raises count only new chips, including short all-ins. Players can retry missed questions without changing their solver score.
- Compared example and saved wagers with engine records from eight fresh validation deals. Passed 24 focused CPU tests, both synthetic browser checks and the private server practice check. Verified both seats, one-chip all-ins, retry, rounding and earlier river chips. JavaScript and whitespace checks passed.


## 2026-12-29, 22:44 local

- Added a chip calculator after each call and bluff price question. It shows the minimum whole number of wins or folds for 10, 100 or 1,000 attempts. A slider tests other outcomes without affecting the answer or grade.
- Verified 60,018 calculations against exact fractions. All 27 focused CPU tests and both software-rendered browser checks passed, including keyboard controls, narrow screens and retry. JavaScript and whitespace checks passed.


## 2026-12-29, 22:46 local

- Passed all 891 selected CPU tests. Kept the same five suites excluded and one GPU comparison deselected.


## 2026-12-29, 22:49 local

- Built dist/Riverlab-20261229-2246.exe. Added river bluff quizzes, reply replays by action, chip totals for repeated prices and saved strategy checks. Updated docs/LOCAL_RELEASE.md. Preserved the default app, previous builds, saved hands and weights.
- Passed checks for 189 exports, 192 solver exercises, 8,480 layouts, both packaged browser suites and 12 fresh hands in both seats with 24 postflop strategy model decisions. CPU only.


## 2026-12-29, 22:51 local

- Reproduced a river review that gave four aces a 100.00% share despite one possible straight flush at 1% weight. It now shows 99.9990% share and 0.0010% losses. Tiny positive solver estimates also stay distinct from zero.
- Passed 33 focused CPU tests, including weighted wins, losses, ties and true endpoints. Verified the 990-hand example in a software-rendered browser at 320 pixels. Equal weights restored the original result. The save stayed unchanged. JavaScript syntax and whitespace checks passed.


## 2026-12-29, 22:54 local

- Added a river comparison that removes each selected hand type in turn. It shows the average advantage of calling or folding and puts changed outcomes first. Selecting a row removes that type. Its checkbox restores its saved weight.
- Verified exact fractions for both seats of six fresh validation deals, uneven weights, split pots, half chips and changed decisions. Passed 28 focused CPU tests and three software-rendered browser checks, including keyboard and storage checks. JavaScript syntax and whitespace checks passed.


## 2026-12-29, 22:56 local

- Added Study this call price at each verified river decision, including moves where the player raised. Switching prices recalculates the hand types, individual hands and removal comparisons without resetting weights or requesting cards again.
- Passed 36 focused CPU tests, including both seats of six fresh validation deals with short raises and damaged records. A 320-pixel browser test kept the same 25% share and verified a 50-chip call advantage became a 450-chip fold advantage. The replay kept private cards hidden. JavaScript and whitespace checks passed.


## 2026-12-29, 22:58 local

- Added all river call prices side by side to each weighted selection. The highlighted row follows the active move. Editing a hand weight updates every price in that range. Results compare each decision separately.
- Checked 555 chip differences against independent fractions. Passed 34 focused CPU tests and the local source browser scenario. Inspected the 320-pixel view with software rendering. JavaScript syntax and whitespace checks passed.


## 2026-12-29, 22:59 local

- Added River (2+ prices) under Recent hands. A response filter can open a later fold or the earlier raise without dropping the rest of the river. Bot move filters still open the matching bot explanation.
- Passed 28 focused CPU tests plus the private browser check. Verified both decisions, the separate response filters, price selection, damaged records, reset and saved state. JavaScript syntax and whitespace checks passed.


## 2026-12-29, 23:02 local

- Passed all 895 selected CPU tests and the practice and two-tab browser checks. Kept CUDA hidden, five suites excluded and the GPU hand comparison deselected.


## 2026-12-29, 23:05 local

- Built dist/Riverlab-20261229-2302.exe with river price comparisons, hand type removal, the new saved hand filter and precise rare hand shares. Updated docs/LOCAL_RELEASE.md. Preserved earlier builds, the default app, archived hands and weights.
- Verified 189 exports, 192 exercises, 8,480 layouts, both packaged browser suites and 12 fresh hands across both seats with 15 postflop model decisions. All checks used the CPU.


## 2026-12-29, 23:11 local

- Added eval/history_terminal_pairs.py and documented the matched call and fold comparison in docs/LARGE_POTS.md. Only 28 of 551 large showdown versus fold changes against CFR-NLHE and 18 of 358 against WizGTO came from direct river switches. Both intervals include zero.
- Passed 29 CPU tests. Replayed 400,000 archived results, matched all four transition groups in both samples and saved only totals. Left all hands, weights and defaults unchanged.


## 2026-12-29, 23:13 local

- Added eval/history_action_changes.py to count the first different move in every hand. Among decisions at 20 BB or more, 64 changes from fold to raise contributed +3.67 BB/100 against WizGTO. The 84 against CFR-NLHE contributed +0.18 with an uncertain direction. These historical results cannot justify a policy change.
- Passed 21 CPU tests. Matched all first differences, paired totals, intervals and closing comparisons on 400,000 archived results. Stored aggregate results only.


## 2026-12-29, 23:16 local

- Added the first different move to the offline comparison. Both opponents share pot size controls and the flagged block filter. Verified counts, rates, intervals and row alignment, including empty groups.
- Passed 44 focused CPU tests. Rechecked all nine view tests and the software browser at 1,100, 768, 390 and 320 pixels after aligning the tables. Rebuilt data/candidates/history_drift01/comparison.html.


## 2026-12-29, 23:18 local

- Replayed all 7,436 lines from 3,718 changed paired hands through PokerKit. The engine reproduced each payoff and each response group. Of 64 extra large-pot raises against WizGTO, only one drew a fold. Most gains followed 49 calls. Dropping one block can reverse the CFR-NLHE result.
- Passed seven CPU tests. Verified pot prices and payments, including re-raises and uncalled chips. Saved aggregate results in data/candidates/history_action_replay01/report.json.


## 2026-12-29, 23:19 local

- Added the opponent response counts, chip contributions and single-block sensitivity to the comparison under Which move changed first. The new charts follow the sample filter and appear only at 20 BB or more.
- Passed 15 view tests and verified both opponents at four software browser widths. Inspected the 320 pixel layout.


## 2026-12-29, 23:21 local

- Completed the CPU regression run for the new comparisons. All 938 selected tests passed in 103.32 seconds. Skipped five excluded suites and deselected one GPU comparison. No new training or simulations against live bots.


## 2026-12-29, 23:25 local

- Added After you raised under First large wager faced in Progress. It groups immediate replies and compares the final results with folding. Select a group to replay both decisions without exposing hidden cards.
- Checked both seats on 48 new validation deals at five thresholds, including damaged copies. All three follow-up tests passed. Fixed a browser test race by waiting for the reply table. Both software browser suites passed.


## 2026-12-29, 23:26 local

- Added the chip calculation at the end of each After you raised replay. It separates the returned part of a raise from matched later payments. The replay hides the result until betting and any remaining board cards finish.
- Passed the three follow-up tests and both software browser suites. Checked a returned all-in, a later uncalled bet, a split, folds and repeated raises.


## 2026-12-29, 23:29 local

- Added What if you had called? for saved hands that ended in a river fold. It uses verified visible cards to compare calling with folding and with a recorded raise. No hidden cards enter the comparison.
- Passed 34 CPU tests, including independent calls and folds on 36 new validation deals. Passed the 320 pixel browser check for two prices, a forced split, unchanged weights, invalid records and one public card request per hand.


## 2026-12-29, 23:32 local

- Fixed stale uncalled chip amounts and recipients in saved reviews. Replays now use the final betting decision for the matched pot and flag inconsistent totals without changing browser storage. Tested old records, conflicting values and missing showdown cards on 32 fresh validation deals.
- Fixed Windows command length failures by loading only the required fold helper in three test files. All 67 targeted CPU checks passed across the runs. Both software browser suites passed.


## 2026-12-29, 23:33 local

- Passed all 941 selected CPU tests for the saved hand changes. Five excluded suites stayed off and one GPU comparison stayed deselected.


## 2026-12-29, 23:36 local

- Built dist/Riverlab-20261229-2334.exe with the new raise replays, river call comparisons and saved pot checks. Updated docs/LOCAL_RELEASE.md. Kept earlier builds, the playable default, validation hands and weights unchanged.
- Verified 189 exports, 192 drills, 8,480 layouts, all packaged browser checks and 12 new hands in both seats with 21 postflop model decisions. All work used the CPU.


## 2026-12-29, 23:37 local

- Moved 14 browser math checks for saved wagers and all-ins to a shared Node runner. It sends the program through standard input to prevent Windows command length errors as the app grows.
- Passed all 33 affected CPU tests, including a 50,000-character script, large and quoted input, Unicode and error reporting.


## 2026-12-29, 23:39 local

- Added a saved result check under Recent hands. Choose Checked, Mismatch or Incomplete. The replay explains chip differences. Profit and other filters still use the saved data.
- Passed 10 focused CPU tests and both software browser suites. Verified all groups, totals, filter reset and focus at 320 pixels.


## 2026-12-29, 23:41 local

- Added Results by pot size in Progress. It separates win counts from chip results and splits the final matched pot at 20 BB. Selecting a count replays the checked hands in that group.
- Passed all five follow-up tests and both software browser suites. Tested 96 seat views on 48 new validation deals with underpayments, exact thresholds, uncalled all-ins and damaged copies.


## 2026-12-29, 23:42 local

- Added a single-hand check to Results by pot size. It subtracts one largest gain or loss at a time and flags sign reversals. Tied results each have a replay.
- Passed all six follow-up tests, including 110 synthetic selections. Verified tied replays and the net reversal at 320 pixels without changing saved data.


## 2026-12-29, 23:44 local

- Found that whole percentages for 10 of 53 human comparison groups did not add to 100%. Fixed the display and renamed the panel Human play sample. It now explains broader groups and the all-in limitation. Kept the original estimates and model file.
- Passed seven comparison tests covering all 53 groups and their two-action versions. Verified the live result and saved review at 1,280 and 320 pixels with hardware acceleration off.


## 2026-12-29, 23:45 local

- Made the human sample checks work on a source copy without comparison data. The browser verifies the displayed sum without assuming one fixed model version.
- Passed eight CPU tests. Reviewed both the model and fallback versions at 1,280 and 320 pixels.


## 2026-12-29, 23:46 local

- Added scripts/check_saved_results.py. It plays local hands, independently verifies their chips and cards, and compares the browser totals for both seats. It also tests wrong returns, missing moves and private replay cards.
- Both the source app and the fallback passed at 320 and 1,280 pixels. Each run used 12 fresh hands and two altered copies in isolated profiles.


## 2026-12-29, 23:47 local

- Passed 948 selected CPU tests in 73.33 seconds. Excluded five suites and deselected the GPU comparison. No training or weight changes.


## 2026-12-29, 23:50 local

- Built dist/Riverlab-20261229-2347.exe. Updated the release guide with checked hand filters, pot results, single-hand effects and human comparison labels. Preserved existing copies, weights and the playable default.
- Verified 189 exports, 192 drills and 8,480 layouts. All packaged browser checks passed. The saved results check used 12 fresh hands and two altered copies. The separate play test used 12 hands and checked 18 postflop model decisions.


## 2026-12-29, 23:53 local

- Added List only in Progress. It keeps the selected page and open tools. Players can remove individual filters while reading the list. The first record now fits within 200 pixels of the heading in the compact view with no filters.
- Tested 100 records at 320 x 568, 640 x 360 and 1,100 x 810. Checked keyboard focus, filter removal, empty results and return from a review. Both software browser suites passed.

## 2026-12-29, 23:56 local

- Corrected the Big pots guide. It now separates 64 call decisions from 125 button bets. Two exercises share the button bets.
- Reviewed the menu in web/pots.js and the existing exercise notes. CPU and GPU testing remain paused.

## 2026-12-29, 23:57 local

- Added version notes to the release and practice guides. The 23:47 executable predates List only in web/app.js.
- Reviewed both notes against the 23:50 and 23:53 entries. CPU and GPU testing remain paused.

## 2026-12-29, 23:58 local

- Separated hands won from chip returns in the large-pot guide. Used the archived deep01 counts for both opponents.
- Linked the nine flagged WizGTO blocks and the completed flop comparison. CPU and GPU testing remain paused.

## 2026-12-30, 00:00 local

- Updated HUNL_MATCHES.md from both completed pilot summaries. Distinguished the opening strategy comparison from the original policy comparison.
- Documented the shared WizGTO process and the CUDA requirement before the runner checks PAUSE. CPU and GPU testing remain paused.

## 2026-12-30, 00:02 local

- Corrected the river replay summary in LOSS_REVIEW.md. The WizGTO replay showed 575 fewer calls. The two recorded change categories explain 571.
- Reviewed eval/price_river.py and price01/river.json. Documented how to count ties and changes in both directions. CPU and GPU testing remain paused.

## 2026-12-30, 00:04 local

- Clarified how the research model uses opponent actions and completed hands in PATTERNS.md. Added an opening raise example.
- Reviewed the control and match code. The control retained the hand count and excluded block 134. CPU and GPU testing remain paused.

## 2026-12-30, 00:06 local

- Reviewed the four cycle01 decision records and selection rule. Only round 1 reached a repeat against both opponents.
- Documented the 97,600 comparison hands by stage in CYCLE.md. CPU and GPU testing remain paused.

## 2026-12-30, 00:08 local

- Reviewed the hand filters in web/app.js. Added loss thresholds and a river fold example to PRACTICE_REVIEWS.md.
- The example distinguishes the matched pot, call amount and pot after calling. CPU and GPU testing remain paused.

## 2026-12-30, 00:10 local

- Documented archive coverage in CLEAN_DATA.md. The 2,167,487 retained test rows cover four flop classes.
- Added a plan for comparing frozen models on new classes. CPU and GPU testing remain paused.

## 2026-12-30, 00:12 local

- Compared the wager groups in learning/opponents.py with the call price filters in web/app.js.
- Added four river examples to OPPONENTS.md and linked them from the practice guide. CPU and GPU testing remain paused.

## 2026-12-30, 00:14 local

- Source review found a difference for checked splits without a saved pot. The minimum filter skips them. The table recovers the amount.
- Documented how to find them in PRACTICE_REVIEWS.md. Future fix in web/app.js should use the recovered amount for filtering and sorting.
- No code changed. CPU and GPU testing remain paused.

## 2026-12-30, 00:16 local

- Reviewed the grading and scheduling rules in serve.py and web/app.js. Added examples for all four solver drill labels.
- Clarified how due time and expected value gap affect the two review lists. CPU and GPU testing remain paused.

## 2026-12-30, 00:20 local

- Reviewed browser storage warnings and the default server address. Added recovery guidance to LOCAL_RELEASE.md for missing practice results.
- Explained what the report can preserve before a reload. CPU and GPU testing remain paused.

## 2026-12-30, 00:26 local

- Reviewed the two adjustment steps in learning/large_pot.py and learning/cycle_policy.py.
- Documented the limits by street and pot size with a river call example. CPU and GPU testing remain paused.

## 2026-12-30, 00:46 local

- Reviewed how the research profile counts raises. It includes responses to all-ins even when raising is impossible.
- Documented the distinction and a future comparison in PATTERNS.md. CPU and GPU testing remain paused.

## 2026-12-30, 01:04 local

- Added a precision example to LARGE_POTS.md using the archived intervals and the evaluation specification.
- Distinguished the projected interval widths from observed results. No new hands ran. CPU and GPU testing remain paused.

## 2026-12-30, 01:08 local

- Active session. GPU work resumed with user permission. Keep CPU-only testing paused.
- Preparing a separate CUDA fine-tuning run in data/candidates/deep02. Do not start a second job while this session is active.

## 2026-12-30, 01:10 local

- GPU session complete. learning.large_refresh finished on the RTX 5070 Ti. CPU-only tests remain paused.
- Used 1,600 fresh training hands and 800 separate development hands. CUDA evaluated 1,840,140 card comparisons.
- Saved data/candidates/deep02/candidate.pt and result.json. Both prediction losses fell slightly. No evidence of increased winnings yet.
- Next GPU task is a fresh paired validation pilot against deep01 round 3. Use new validation seeds, isolated WizGTO histories and CFR-NLHE.
- Keep deep02 frozen during the comparison. Preserve the default and all prior results. No other job remains active from this session.

## 2026-12-30, 01:12 local

- Active GPU pilot. Compare frozen deep01 round 3 and deep02 on validation seeds 3181000000 through 3181000011.
- Use 12 paired blocks of 100 deals per opponent. Play both seats with each model. Keep all blocks and report any opponent discrepancies.
- This is an exploratory 9,600-hand comparison. No model promotion. Resume only if the session ends without a report in data/candidates/deep02_pair01.

## 2026-12-30, 01:15 local

- Completed eval.large_refresh_pair on the RTX 5070 Ti. All 24 blocks passed. Verified 9,600 hand results and replayed 10,734 WizGTO decisions.
- The deep02 change was +0.905 BB/100 against CFR-NLHE and +1.458 BB/100 against WizGTO. Both intervals include zero.
- The models played differently in only nine paired hands. Keep the default and both models unchanged. CPU-only testing remains paused.
- Next useful GPU work is a review of the nine changed hands and their sensitivity to individual deals. Keep all pilot records outside training.

## 2026-12-30, 01:16 local

- Completed eval.large_refresh_review on CUDA. All nine betting changes reconcile with the archived payouts.
- One deal explains the entire WizGTO gain. One deal accounts for 2,150 of the 2,172 chips gained against CFR-NLHE.
- No remaining job in this session. CPU-only testing remains paused. Keep both candidates frozen for any larger independent comparison.

## 2026-12-30, 01:17 local

- Planned an independent CUDA comparison of frozen deep01 round 3 and deep02. Use seeds 3182000000 through 3182000499 and 500 blocks per opponent.
- Each model plays 100,000 hands against each opponent. Keep the 9,600 pilot results separate. Finish the full sample before interpreting results.
- Compare net BB/100 by opponent with paired block intervals. Retain both seats, isolate WizGTO histories and replay its actions.
- Run only eval.large_refresh_confirm. It saves progress in data/candidates/deep02_confirm01. The GPU review follows in the same job.
- Started the hidden worker at 01:17:22, PID 18112. The first block completed. Check run.log and run.err before any recovery.
- Wait for the process to exit and both report.json and review.json before recording results. CPU-only testing remains paused.

## 2026-12-30, 02:20 local

- GPU confirmation completed all 400,000 hands and the sensitivity review. All 453,315 WizGTO decisions matched the replay.
- Deep02 scored -11.370 BB/100 against CFR-NLHE and +73.610 against WizGTO. Paired changes were +0.227 and -0.814 respectively.
- Both intervals include zero. Keep deep01 as the research baseline. Count deep02 as one unsuccessful candidate. The playable version remains unchanged.
- Next, audit losses on the GPU. Keep the confirmation hands separate from training.

## 2026-12-30, 02:21 local

- Completed eval.large_refresh_losses with CUDA. Reconciled 400,000 hand results and 383 changed betting histories.
- Deep02 lost at least 50 BB in 730 hands against CFR-NLHE and 300 against WizGTO. Deep01 had 725 and 293 respectively.
- The 50 worse payouts against WizGTO cost more than the 62 improved payouts gained. See docs/LARGE_POTS.md and data/candidates/deep02_losses01/report.json.
- Next, separate the largest declines by street and subsequent payments. Keep frozen records out of training. CPU-only tests remain paused.

## 2026-12-30, 02:23 local

- Completed eval.large_refresh_payments on CUDA. Replayed 766 betting lines and checked every payout against the confirmation.
- In 48 worse losses against CFR-NLHE with a first change on the flop, deep02 paid 78,937 more chips after the flop.
- WizGTO changed first in the largest decline after prior histories diverged. See data/candidates/deep02_payments01/report.json.
- Next, measure all-in card luck on the changed hands using GPU enumeration. Keep private opponent cards out of policy features.

## 2026-12-30, 02:24 local

- Completed eval.large_refresh_runouts. CUDA compared 2,156 possible finishes across six changed hands with early all-in calls.
- The CFR-NLHE difference moved from +0.227 to -0.279 BB/100. WizGTO moved from -0.814 to -0.787. Both intervals include zero.
- Keep deep01. Next useful improvement is a fresh training candidate with separate counts for legal raise opportunities. Do not train on confirmation hands.

## 2026-12-30, 02:25 local

- Active session preparing deep03. Generate 6,000 fresh training hands and 2,000 development hands with frozen deep01.
- Compare legal raise and check-raise rates with an equal-size control using the old counts. No use of validation hands.
- Require lower development loss against each opponent than both deep01 and the control before a fresh match.
- Deep02 was the first unsuccessful candidate. If deep03 fails, switch to app improvements. Keep CPU-only testing paused.


## 2026-12-30, 02:29 local

- Completed deep03 on the RTX 5070 Ti. Collected 6,000 training hands and 2,000 development hands with 6,005,664 GPU comparisons.
- Compared two six-weight corrections on 2,834 training decisions and 988 development decisions. Lower loss is better.
- Against CFR-NLHE, deep01 scored 0.841302, the old-count control scored 0.843568, and deep03 scored 0.843697.
- Against WizGTO, deep01 scored 0.887892, the control scored 0.886407, and deep03 scored 0.886472.
- Legal counting excluded 27 of 4,215 raise opportunities. Deep03 failed both control comparisons. See data/candidates/deep03/result.json.
- Two unsuccessful candidates. Stop repeated training. Keep deep01 and the playable app unchanged. Switch to hand review and practice.

## 2026-12-30, 02:31 local

- Added the offline practice workbook at data/candidates/deep02_workbook01/index.html. Documented its use in docs/LARGE_POTS.md.
- Filter 383 changed hands by opponent, betting round and first player to act differently. Compare payments and reveal cards separately.
- Replayed 766 betting lines. CUDA evaluated 7,026,927 possible boards. All 383 recorded deals agreed with the independent evaluator.
- Four WizGTO changes began before the flop. The workbook covers all 1,712,304 finishes per preflop example.
- No browser or CPU-only tests. No training on this archive. Keep training paused after deep02 and deep03 failed.

## 2026-12-30, 02:34 local

- Fixed the Recent hands filters and hand details for older saves without a final pot. Only checked replays supply missing amounts.
- The source uses a display copy. It preserves saved records, existing pot amounts, bot settings and model weights.
- Added eval.review_pot_cuda. CUDA ranked 264 boards, including 71 ties. The comparison covered 3,288 generated records across both seats.
- Before the fix, 426 valid splits lacked a displayed pot. The 20+ BB filter missed 284. The showdown filter missed 1,584 hands.
- After the fix, all eight columns matched. Covered 1,998, 2,000 and 40,000 chips, missing cards, stale returns and damaged records.
- No browser checks or executable rebuild. Keep CPU-only tests and repeated training paused.

## 2026-12-30, 02:35 local

- Started a validation-only forecast audit with frozen deep01. No new fit or policy selection.
- Use 24 groups of 100 fresh validation deals, both seats, against each local opponent. Isolate WizGTO histories and replay all decisions.
- Compare the existing profile rates with their fixed starting rates after four completed hands. Score legal raise opportunities separately.
- Use squared probability errors. Resample entire groups to preserve paired seats and session histories. Keep all results under data/candidates/forecast01.

## 2026-12-30, 02:38 local

- Completed forecast01 on the RTX 5070 Ti. CUDA compared 4,471,068 outcomes across 9,600 validation hands. All 11,034 WizGTO decisions matched replay.
- WizGTO check-raised 0 times in 1,164 legal opportunities. It raised 46 times in 478 large pots. The overall profile underestimated large-pot raises.
- CFR-NLHE folded in 330 of 747 large pots. The history forecast matched the overall rate closely but scored worse per decision than the fixed 43% estimate.
- Documented the results, limits and sources from River and scikit-learn in docs/PATTERNS.md. No training, selection or policy changes.

## 2026-12-30, 02:41 local

- Added Check-raise chance and Under 20 BB to the Progress reply filters. Players can replay eligible replies and separate raises from calls or folds.
- Ran eval.check_raise_review on CUDA. All nine filter and replay selections matched across 9,261 replies from 9,600 validation hands and 16 extra boundary replies.
- Checked 1,421 showdown payouts. Covered all-ins, later reraises and exactly 20 BB. No browser checks or executable rebuild.
- After warm-up, CFR-NLHE check-raised 21 of 217 times in large pots. WizGTO check-raised 0 of 117 times. Its 46 large-pot raises came from 361 other chances.
- Updated docs/PRACTICE_REVIEWS.md and docs/PATTERNS.md. No changes to bot weights or training.

## 2026-12-30, 02:43 local

- Added Facing check-raise in Progress. Recent hands now separates your opportunity to raise from your reply to an opponent's check-raise.
- Extended eval.check_raise_review. All 20 filter selections matched the CUDA reference across 9,277 replies, including 16 boundary cases.
- Of 141 CFR-NLHE check-raises after warm-up, 61 moved a smaller pot across 20 BB. At 20+ BB deep01 folded 56 times, called 22 and raised four times.
- Documented both prices and the replay steps. Next useful check is how continuing compared with folding after those raises. No training, browser checks or build.

## 2026-12-30, 02:46 local

- Completed eval.check_raise_cost with 94,758 CUDA comparisons. Reproduced all 82 recorded hands before replacing one reply per hand.
- Against CFR-NLHE, recorded play gained 599.50 BB over folding every time. Calling every time would have cost 710.08 BB more than recorded play.
- Of 56 folds, calling instead improved 12 results and worsened 44. These totals describe the same validation deals, not an independent strength estimate.
- Saved data/candidates/forecast_check_raise01/report.json. No policy change or training. CPU-only tests remain paused.

## 2026-12-30, 02:48 local

- Completed eval.check_raise_breakdown with 42,179 CUDA showdown comparisons across the 82 call replays.
- Of the 696.33 BB cost across 56 replaced folds, 278.30 BB came from the price against the actual hands assuming no later bets.
- The recorded cards cost another 6.19 BB. Later play cost 411.84 BB across 21 changed results. Investigate those decisions before changing a fold rule.
- All component totals matched the original replays. See docs/PATTERNS.md and data/candidates/forecast_check_raise_breakdown01/report.json. Training remains paused.

## 2026-12-30, 02:50 local

- Added data/candidates/forecast_check_raise_lessons01/index.html with 82 offline practice hands. Players can reveal the price, replay and simulated opponent separately.
- CUDA checked all 82 final boards and verified each payment breakdown. Of the 411.84 BB loss from later play after replacing folds, matched wagers cost 363.29 BB. Changes in pot share from later folds cost 48.55 BB.
- Inspected the generated markup. Browser tests and repeated training remain paused. No default model, executable or archived hands changed.

## 2026-12-30, 02:53 local

- Added What happened after your call? to source Hand review. It separates the flop or turn call from later payments and refunds.
- At showdown, compare the recorded result with checking every remaining street. After a fold, omit the hidden comparison. Each entry links to its own replay.
- Passed eval.later_calls_cuda on 978 betting lines. Verified 659 calls, 291 before folds, 271 with refunds and 19 splits. Rejected 1,533 damaged copies.
- Documented the calculation in docs/PRACTICE_REVIEWS.md. No browser checks or executable rebuild. CPU-only tests and repeated training remain paused.

## 2026-12-30, 02:54 local

- Starting a CUDA validation of the single replay estimate. Keep the original private cards, public history and exposed board through each check-raise.
- Force a call and sample 128 independent continuations per non-river decision with frozen deep01 and local CFR-NLHE. Keep river results exact.
- Compare later play with no further bets on the same sampled boards. Report raw and adjusted totals separately, including simulation error. No model selection.

## 2026-12-30, 02:57 local

- Completed eval.check_raise_futures. The RTX 5070 Ti ran 3,849,386 comparisons during 7,040 fresh continuations on 55 decisions. The other 27 calls ended betting.
- Across the 56 original folds, calling cost an estimated 615.02 BB compared with folding. The single replay cost 696.33 BB. Later play accounted for 336.72 BB of the adjusted estimate.
- Resampling covers later cards and actions only. No new opponents or starting hands. The standard error across all 82 decisions fell from 26.26 to 23.19 BB after adjustment.
- Documented the method, source and results in docs/PATTERNS.md. Preserved the original histories and models. No training or selection.

## 2026-12-30, 02:59 local

- Preparing a diagnostic for the 27 river decisions in the CFR-NLHE check-raise review. Compare flat weights with the rival's action probabilities.
- For each legal holding, multiply the probabilities of the public rival actions through the check-raise. See [University of Alberta, Figure 5](https://poker.cs.ualberta.ca/publications/AIJ02.pdf#page=20).
- The comparison assumes the pinned opponent strategy and a uniform starting range. Ignore the actual opponent cards, later actions and payouts. No training, policy changes or selection.

## 2026-12-30, 03:15 local

- Completed eval.check_raise_ranges for 27 river decisions with 990 legal opponent hands each. Policy weights changed 10 calls to folds.
- The weighted choice differed from deep01 on 4 of 25 comparable decisions. The comparison excluded 2 raises.
- GPU ranks matched the app for all 26,730 holdings. All 54 expected value checks passed.
- A synthetic case confirmed that the calculation handles probabilities that depend on card order.
- The diagnostic resumed from checkpoints. It rejected a shortened report and an altered checkpoint in memory.
- Documented all 4 examples and verification steps in docs/PATTERNS.md. The raw report is at data/candidates/forecast_check_raise_ranges01/report.json.
- No CPU-only tests, browser checks, training or model changes.

## 2026-12-30, 05:19 local

- Ran eval.check_raise_mix on the RTX 5070 Ti. It made 26,730 equity comparisons and reproduced all 27 recorded moves.
- Four of 25 recorded calls or folds disagreed with the weighted choice. Only one had probability below 50%.
- The specialist reduced partial expected cost by 0.1686 BB across all 27 decisions. Cost rose by 0.0547 BB across the 25 recorded calls or folds.
- Independent CUDA calculations confirmed all 54 costs, both policy totals and the total change.
- CUDA checks also confirmed the action probability sums and sampled disagreements.
- Code review covered the historical parser signature fix. Validation rejected an altered parser in memory.
- Documented the results in docs/PATTERNS.md. The report is at data/candidates/forecast_check_raise_mix01/report.json.
- CPU-only tests remain paused. The diagnostic runs offline, so we skipped browser checks. No training or model changes.

## 2026-12-30, 07:25 local

- Linked the [offline quiz](../data/candidates/river_range_practice01/index.html) in docs/PRACTICE_REVIEWS.md. Added instructions, limits and the CUDA command.
- Corrected the split-pot instructions. The current source recovers missing amounts from checked replays. The December 29 build needs the table workaround.
- On the RTX 5070 Ti, eval.river_range_practice checked 26,730 holdings, uniform shares and the arithmetic for saved weighted estimates.
- The weighted estimates favored 7 calls and 20 folds. All 27 public histories, cards, action probabilities and sampled moves matched the reports.
- The quiz contained no deal IDs. The generator rejected 3 reports altered in memory.
- Node ran the generated JavaScript with simulated page elements. Independent CUDA checks verified 11 numeric or status fields per answer.
- The 81 answers covered 2 full rounds and 2 retries. Checks also covered restart and feedback visibility flags.
- CPU-only tests remain paused. We skipped browser layout and keyboard checks. No new policy queries, model changes, training or executable rebuild.

## 2026-12-30, 09:20 local

- Ran eval.river_reraise on the RTX 5070 Ti. Documented both raises in PATTERNS.md and linked the analysis from PRACTICE_REVIEWS.md.
- CFR-NLHE used substitute entries for all 1,980 reply queries on hand 5. All 1,980 queries on hand 8 matched exactly.
- On hand 8, the bluff needed 50% folds. The model folded 45.56% of the time.
- Independent CUDA checks passed for 1,980 holdings, 84 final engine settlements, all 8 reply branches and all estimates.
- Synthetic CUDA checks confirmed that card order stayed consistent across actions. They also covered different responses by size and zero-probability replies.
- CPU-only tests remain paused. The audit ran offline, so we skipped browser checks. No training, policy changes or changes to the saved quiz.

## 2026-12-30, 11:24 local

- Ran eval.price_forecast on the RTX 5070 Ti with 9,600 fresh validation hands and 4,535,526 comparisons. All 11,029 WizGTO decisions matched isolated replays.
- Price bands reduced fold errors against pooled history for both opponents. All four price-minus-fixed intervals included zero.
- Independent CUDA calculations used a separate public chip tracker. They verified all 48 batches, 12 groups and 36 exploratory intervals.
- The checks included 67 CFR-NLHE fold opportunities at exactly 25%. All counted in the higher band.
- Documented the rule and results in docs/PATTERNS.md. The report is at data/candidates/price_forecast01/report.json.
- CPU-only tests remain paused. The offline audit needed no browser checks. No tuning, training or policy changes.
