# Riverlab large-pot experiment

[Practice facing a check-raise](PATTERNS.md#practice-these-82-decisions) with 82 simulated hands against CFR-NLHE.

## Review paired hands offline

Open the [local workbook](../data/candidates/deep02_workbook01/index.html) in a browser.
It contains 247 CFR-NLHE and 136 WizGTO examples from the deep02 confirmation.
Each example uses the same deal and seat for both versions. Their actions differ.

1. Select the opponent and betting round.
2. Select **Riverlab first** to practice a Riverlab decision.
3. Choose a move before opening **Compare both hands**.
4. Compare the first payment, later payments and net result.
5. Reveal the simulated opponent cards to see the share at showdown.

The other filter, **Opponent first**, identifies hands where the rival made the first different move.
Earlier hands can change the opponent's behavior. The result includes all later decisions.
The page hides both payouts until you open the comparison. Its order does not depend on payouts.

The share at showdown assumes fixed private cards and all possible remaining boards. Ties count half.
This measure ignores folds, future bets and the uncertainty about the opponent's cards during play.
It cannot identify the best move. The workbook excludes unchanged hands. Never estimate match win rates from it.
Keep this archive out of training and model selection.

To generate the page from the local payment and runout reports, run
`.venv\Scripts\python.exe -m eval.paired_workbook` on CUDA.
The generator checks 766 betting lines and 7,026,927 final boards. It preserves existing workbooks.

Open Riverlab.cmd and select **Big pots**. Choose one of three river exercises.

| Exercise | Your decision | Recorded examples |
| --- | --- | --- |
| [Call or fold](#avoid-repeated-deals) | Respond to a wager in a pot of at least 20 big blinds. | 64 betting lines against CFR-NLHE and WizGTO |
| [Bet or check](#bet-or-check) | Act after CFR-NLHE checks. | 125 button bets from training |
| [Face a bet](#face-a-bet-as-the-big-blind) | Call or fold from the big blind after checking. | The same 125 bets from the other seat |

The [exercise menu](../web/pots.js) uses [64 call decisions](../web/pots.json) and [125 button bets](../web/checkbacks.json).
That gives 189 recorded examples. Switching seats adds no new deals.
In **Bet or check**, select **20+ BB** to see the 18 larger pots.
In **Face a bet**, the filter uses the pot before the bet. The table includes the bet.

**Call or fold** compares two moves. It does not score a raise. One result cannot establish the best move.
Players start with 200 big blinds. The displayed call price divides the call by the final pot after calling.
The hand comparison shows net results from the start of the hand. Earlier chips stay in the pot after a fold.
Each exported file includes both simulated players' cards. No live player data enters the library.

## Avoid repeated deals

The 64 call decisions use 60 distinct deals. Three deals appear in multiple betting lines.
Some lines reverse the seats or change opponents. Each hand history filename includes the seat.

Select **One per deal** in **Call or fold**. The app applies your other filters first.
It keeps the first matching line for each deal. Changing filters starts a new list.
Select **All lines** to see both seats and opponents again.
These historical hands support human review only. Keep them separate from model training.

## River call calculator

Select **Show pot odds** to test different estimates before choosing a move.
Equity means the expected share of the final pot. Count a tie as half a win.
The slider starts at an example of 25% for each hand. It never reads the opponent's cards.
Multiply equity by the final pot after calling. Subtract the call price to compare calling with folding.
This comparison excludes earlier contributions. The revealed hand totals include them.
The calculator assumes a closing river call, two players and no rake.

The formula follows [MIT OpenCourseWare, Basic Strategy, slide 13](https://ocw.mit.edu/courses/15-s50-poker-theory-and-analytics-january-iap-2015/b224c39d36b136343a739f53ee3c24f2_MIT15_S50IAP15_L3_Basic.pdf#page=13)
and the [pot odds derivation from GTO Wizard](https://blog.gtowizard.com/what-are-pot-odds-in-poker/).
The implementation uses the recorded public pot and call price.

## River bluff calculator

Select **Bet or check**. Select **What if I bluff?**. Move the slider to change the opponent's fold rate.
This example assumes a check never wins or ties. The player gives up after a raise.
Every fold wins the current pot. Every call or raise costs the full bet.
The calculator uses the visible pot and bet size. It does not predict the opponent's response.

For example, a 10 BB bluff into 30 BB needs 10 / (30 + 10) = 25% folds to break even.
At 40% folds, the average gain is 0.40 x 30 minus 0.60 x 10 = 6 BB.
A hand that can win by checking needs a different comparison.
When you face a raise, **Show pot odds** starts a separate call calculation.

The [single-street bluff analysis](https://blog.gtowizard.com/the-math-of-multistreet-bluffs/) explains the two possible returns.
The calculator covers only the current river decision.

## Online resources

- The [Poker Hand History specification](https://phh.readthedocs.io/en/stable/) defines the portable PHH format.
- [PokerKit hand histories](https://pokerkit.readthedocs.io/en/stable/notation.html) support serialization and replay.
  The generator uses HandHistory.from_game_state, dumps and loads in the installed PokerKit 0.7.7.
  It checks the final stacks after replay and rejects a mismatch.
- The [PHH dataset repository](https://github.com/uoftcprg/phh-dataset) lists historical computer poker competition hands.
  The large competition archive resides on [Zenodo](https://doi.org/10.5281/zenodo.10796885).
  A future external check should separate duplicates, game variants, stack depths, years and players.
  No external hand archive entered the fit.
- [UnderTheGun](https://github.com/quwin/UnderTheGun) describes an open GPU postflop solver with a restricted betting menu.
  Its preset sizes and raise limit constrain direct comparisons. Do not label arbitrary bets with the nearest preset.
  The current experiment did not import or run this solver.

## Model

The previous bot used the patterns01 round 4 network.
The specialist adjusts the previous distribution after at least four hands against that opponent.
It activates after the flop when the pot after calling would reach 10 big blinds.
The adjustment increases at 20 big blinds. Each history contains 100 hands and starts empty.
Both seats have separate histories. A response can affect later decisions through the opponent profile.

The new network adds 10 public inputs. They capture wager sizes, reraises, check-raises and repeated aggression.
Training assigns extra weight to larger pots and groups with missed returns in losing hands.
The trainer retains winning hands, ties and folds. It simulates alternative moves before updating the opponent history.
A closing call compares predicted showdown equity with the call price.
The trainer uses the assignment of simulated opponents for sampling and weighting only.
The model receives no opponent identity, future cards or hidden opponent cards.

The initial fit reused 29,200 earlier simulated training and development hands.
Each of three recursive rounds used the previous candidate on 1,200 fresh CFR-NLHE hands and 400 fresh WizGTO hands.
All rounds used training flop classes. The trainer split those classes between fitting and development.
Round 3 used 10,990 fitting decisions. It had the lowest error on 3,219 shared development decisions.
The differences between development scores were small. The match results provide the independent comparison.

### How much can the specialist change a move?

The [specialist](../learning/large_pot.py) adds the call amount to the current pot before choosing a weight.
When checking is free, it uses the current pot. It keeps the adaptive strategy below 10 BB.

The [adjustment function](../learning/cycle_policy.py) estimates how much the highest scoring move gains over the current mix.
It subtracts 0.012 from that estimate, multiplies by four and limits the result to the street's range.
The lower limit is zero. The upper limit is 0.42 on the flop and turn, or 0.65 on the river.
The specialist then multiplies this adjustment by the pot weight.

| Pot after calling | Pot weight | Maximum adjustment on flop or turn | Maximum adjustment on river |
| --- | ---: | ---: | ---: |
| 10 BB to under 20 BB | 55% | 23.10% | 35.75% |
| 20 BB or more | 85% | 35.70% | 55.25% |

These percentages measure how far the strategy moves from its starting mix toward always choosing the preferred move.
They apply when the river rule for a guaranteed win or tie leaves the starting mix unchanged.
For example, suppose the starting strategy calls 40% of the time on the river.
At 20 BB, the strongest adjustment toward calling gives `40% + 55.25% × (100% − 40%) = 73.15%`.
An estimated gain of 0.012 or less leaves the starting mix unchanged.

## December 30 GPU training pilot

The [deep02 run](../learning/large_refresh.py) started from the deep01 round 3 specialist.
Each local opponent supplied 800 fresh training hands and 400 separate development hands.
The two sets used separate flop classes within the training partition.
Each 100-hand block started with empty histories. WizGTO used a separate process per block.
The GPU evaluated card outcomes and trained the network. The CPU handled betting and opponent decisions.

Training used 739 decisions over three passes. CFR-NLHE spots at 20 BB or more received 1.5 times their usual pot weight.
The [development scores](../data/candidates/deep02/result.json) combine action prediction errors and showdown prediction loss.
Lower values indicate closer predictions. The two models used the same development decisions.

| Opponent | Development decisions | deep01 | deep02 |
| --- | ---: | ---: | ---: |
| CFR-NLHE | 300 | 0.977670 | 0.975755 |
| WizGTO | 141 | 0.636739 | 0.635357 |

Both scores decreased slightly. These results do not measure chips won.
The playable app still uses its original policy.

### Fresh paired pilot for deep02

The [GPU comparison](../eval/large_refresh_pair.py) used 1,200 fresh validation deals from seeds 3181000000 through 3181000011.
Both models played both seats against both opponents. This gave 9,600 hand results.
Each model started with a separate history for each seat order in every 100-deal block.
The runner checked each payout and reproduced all 10,734 WizGTO decisions with fresh processes.

| Opponent | deep01 BB/100 | deep02 BB/100 | Change | 95% interval for change | Different betting histories |
| --- | ---: | ---: | ---: | --- | ---: |
| CFR-NLHE | -13.017 | -12.112 | +0.905 | -2.224 to +3.855 | 6 of 2,400 |
| WizGTO | +60.602 | +62.060 | +1.458 | 0.000 to +4.375 | 3 of 2,400 |

The [pilot report](../data/candidates/deep02_pair01/report.json) uses 10,000 resamples of 12 paired blocks per opponent.
Only five CFR-NLHE blocks and one WizGTO block had different net results.
Both intervals include zero. The small number of differences makes the intervals unreliable for predicting future gains.
Keep both candidates frozen. The archived comparison below uses deep01 and its earlier baseline.

### How much did one deal matter?

The [GPU review](../eval/large_refresh_review.py) matched all nine changes to the [recorded chip differences](../data/candidates/deep02_review01/review.json).
It removed both seats of each deal together. It also removed each complete block in turn.
The ranges below describe the remaining records. They do not predict how the players would adapt to a missing hand.

| Opponent | Net gain in chips | Change without one deal, BB/100 | Change without one block, BB/100 |
| --- | ---: | ---: | ---: |
| CFR-NLHE | +2,172 | +0.009 to +1.960 | +0.010 to +2.137 |
| WizGTO | +3,500 | 0 to +1.460 | 0 to +1.591 |

Against WizGTO, deal `3181000008:970` accounted for the entire gain. The other two changed hands had identical payouts.
Against CFR-NLHE, one flop raise on `3181000002:152` contributed 2,150 of the 2,172 net chips.
The largest decline came on `3181000006:360`. A turn call replaced a fold and the hand cost 2,529 more chips.
That difference includes later play. It cannot establish whether the 100-chip call was correct.

### Independent 400,000-hand comparison

The [confirmation run](../eval/large_refresh_confirm.py) used 50,000 fresh validation deals from seeds 3182000000 through 3182000499.
Each model played both seats against each opponent. The [report](../data/candidates/deep02_confirm01/report.json) excludes the pilot.
All 453,315 WizGTO actions matched their isolated replays. Each interval uses 10,000 resamples of 500 paired blocks.

| Opponent | deep01 BB/100 | deep02 BB/100 | Change | 95% interval for change | Changed hands per 100,000 |
| --- | ---: | ---: | ---: | --- | ---: |
| CFR-NLHE | -11.598 | -11.370 | +0.227 | -1.004 to +1.571 | 247 |
| WizGTO | +74.424 | +73.610 | -0.814 | -2.075 to +0.275 | 136 |

The [sensitivity review](../data/candidates/deep02_confirm01/review.json) removed one 100-deal block at a time.
The change against CFR-NLHE ranged from -0.100 to +0.440 BB/100. Against WizGTO it ranged from -0.939 to -0.502.
The WizGTO gain from the pilot did not repeat. Both full comparison intervals include zero.
The lower prediction errors on development hands did not establish a playing improvement. Keep deep01 as the research baseline.

### Loss review for the independent comparison

The [CUDA audit](../eval/large_refresh_losses.py) reconciled the paired payouts and all 383 changed betting histories.
The [loss report](../data/candidates/deep02_losses01/report.json) counts a 50 BB loss when Riverlab loses at least 5,000 chips.
The last two columns include the same full stack losses.

| Opponent | Model | Wins | Losses | Ties | Losses of 50 BB or more | Full 200 BB losses |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| CFR-NLHE | deep01 | 51,064 | 48,020 | 916 | 725 | 185 |
| CFR-NLHE | deep02 | 51,106 | 47,980 | 914 | 730 | 184 |
| WizGTO | deep01 | 62,801 | 36,834 | 365 | 293 | 76 |
| WizGTO | deep02 | 62,793 | 36,839 | 368 | 300 | 75 |

Against WizGTO, deep02 earned 121,681 extra chips across 62 hands but gave up 203,090 chips across 50 hands.
The larger declines outweighed the more frequent gains.
Against CFR-NLHE, 100 better results gained 261,467 chips and 117 worse results cost 238,747 chips.

The review also considers the first postflop wager where calling would make a pot of at least 20 BB.
Against CFR-NLHE, deep02 called 5,276 times at that decision. These hands lost 1,430,015 chips from the start.
Folding at those decisions would have cost another 3,828,859 chips on the recorded lines.
That comparison holds earlier actions fixed. It includes later bets and cards.
Review individual decisions before treating a lost hand as a training mistake.

### When did the extra chips go in?

The [payment audit](../eval/large_refresh_payments.py) replayed both versions of all 383 hands with different actions.
The [paired records](../data/candidates/deep02_payments01/report.json) group hands by the street of the first difference.
The net columns include improvements and declines. They show deep02 minus deep01 in chips.

| First difference | CFR-NLHE hands | Net chips | WizGTO hands | Net chips |
| --- | ---: | ---: | ---: | ---: |
| Preflop | 0 | 0 | 4 | -2,778 |
| Flop | 104 | -4,216 | 70 | -45,846 |
| Turn | 86 | +25,173 | 36 | -4,463 |
| River | 57 | +1,763 | 26 | -28,322 |

Against CFR-NLHE, 48 hands first changed on the flop, lost chips and finished worse for deep02.
Deep02 paid 37,141 chips at those first changes, 8,850 more on the flop and 78,937 on later streets.
On deal `3182000011:554`, deep01 folded. Deep02 raised to 4,375 chips and called another 2,625.
It then committed 12,125 on the turn. The full line cost 19,125 chips more than folding.

WizGTO changed its own move first on 54 hands after earlier hands had already changed.
That includes the largest decline, deal `3182000047:721`. The same Riverlab bet faced a raise in one game and a call in the other.
The resulting 28,753-chip difference includes a missed win of 20,000 chips and an actual loss of 8,753.
These outcomes depend on later actions, previous hands and cards. They cannot isolate a single move's expected value.

### Did the final cards affect the comparison?

The [CUDA review](../eval/large_refresh_runouts.py) found six changed hands where betting ended with an all-in call before the river.
It held the two players' cards and earlier bets fixed. It averaged 990 possible finishes after the flop or 44 after the turn.
Identical lines cancel in the comparison. The [results](../data/candidates/deep02_runouts01/report.json) retain all 500 blocks per opponent.

| Opponent | Affected hands | Recorded change, BB/100 | Change after averaging, BB/100 | 95% interval after averaging |
| --- | ---: | ---: | ---: | --- |
| CFR-NLHE | 5 | +0.227 | -0.279 | -1.286 to +0.690 |
| WizGTO | 1 | -0.814 | -0.787 | -2.018 to +0.280 |

On CFR-NLHE deal `3182000032:1059`, deep02 gained 32,705 chips over deep01. Averaging the possible finishes reduced that gain to 2,442 chips.
The direction of the CFR-NLHE estimate changed. Both intervals still include zero.
This check uses private cards only for completed hands. It leaves earlier card luck and opponent reactions unchanged.

## Validation

The held-out seed range starts at 2930000000. All models used the same 50,000 deals, once from each seat.
Every hand has a second chip calculation. The audit checks both seats and excludes training flop groups.
Bootstrap intervals resample complete 200-hand blocks. Positive change favors the specialist.
The result applies to these opponents and sessions. The comparison does not establish strength against humans.
The first difference groups measure results after the first changed action, including later decisions and luck.
They cannot isolate the value of a single action.
The prior history group covers differences below the pot threshold after earlier hands diverged.

- [Paired results](../data/candidates/deep01/results.html)
- [Model selection](../data/candidates/deep01/choice.json)
- [Fit summary](../data/candidates/deep01/fit3.json)
- [Exact totals](../data/candidates/deep01/results.json)

The source app serves web/pots.json locally. scripts/pot_library.py can rebuild it from the completed large model blocks.
The trainer and match runner never read that library. The playable opponent remains unchanged.
The model checkpoint needs the patterns01, cycle01 and price01 weights plus the original local models.

~~~powershell
.venv/Scripts/python -m pytest -q tests/test_large_pot.py tests/test_patterns.py
python scripts/check_pots_ui.py
~~~

The UI check uses the system Python installation with Playwright and a temporary loopback server.
It checks the two choices, filtering, hint, navigation, export and page width.
The experiment supports a PAUSE marker in data/candidates/deep01. Workers check the marker between blocks.


## Matched results

The [archived comparison](../data/candidates/deep01/results.json) covers 100,000 hands per model against each opponent.
It compares the adaptive model with the round 3 specialist. The playable app uses a separate policy.
BB/100 measures net big blinds per 100 hands. Change equals the specialist's result minus the adaptive model's result.

| Opponent | Adaptive BB/100 | Specialist BB/100 | Change | 95% interval for change |
| --- | ---: | ---: | ---: | --- |
| CFR-NLHE | -17.64 | -14.08 | +3.56 | -0.11 to +7.31 |
| WizGTO | +58.86 | +63.89 | +5.03 | +1.01 to +9.08 |

| Opponent | Specialist wins | Losses | Ties | Hands won |
| --- | ---: | ---: | ---: | ---: |
| CFR-NLHE | 50,873 | 48,198 | 929 | 50.873% |
| WizGTO | 62,685 | 36,969 | 346 | 62.685% |

The win percentage counts ties in the total hands, with no credit for a tie.
Against CFR-NLHE, the specialist won more hands than it lost but lost 1,407,628 chips overall.
The interval for the change includes zero. The comparison leaves the direction uncertain.

Against WizGTO, the [opponent history check](#historical-opponent-consistency-check) flagged 9 of 500 blocks.
Excluding those blocks changed the estimated gain from +5.03 to +4.99 BB/100.
This exclusion checks sensitivity. It cannot replace an independent match with separate opponent histories.

### How precise was the comparison?

Each opponent contributed 500 blocks. Each block kept 100 deals together across both seats and both models.
The [matched results](#matched-results) give a 95% interval for the change against each opponent.
Half the distance between its endpoints gives a rough measure of precision.

| Opponent | Observed half-width in BB/100 | Estimated half-width with twice as many independent blocks |
| --- | ---: | ---: |
| CFR-NLHE | 3.71 | 2.62 |
| WizGTO | 4.04 | 2.85 |

The last column illustrates sample planning. It uses the [square root rule](specs/eval_variance.md#51-formulas) with the original endpoints.
For example, the CFR-NLHE estimate is `(7.31 − (−0.11)) / 2 / √2 ≈ 2.62`.
The estimate assumes similar variation across independent blocks. A different opponent process or model can change that variation.
Replaying the same deals cannot supply independent blocks.

For a future comparison, choose a target precision and a fixed block count before reviewing scores.
Estimate variation from a separate pilot with the intended opponent settings.
Report the actual interval even if the result remains uncertain.

### Where the CFR-NLHE results changed

Against CFR-NLHE, 642 hands first differed at a pot of 20 BB or more after calling.
They contributed +2.92 BB/100 across all hands. The interval for that contribution was -0.03 to +5.93.
The 450 hands that first differed on the flop at 10 to under 20 BB contributed -0.81 BB/100.
The [fresh pilot](#pilot-results) and [controlled repeat](#controlled-repeat) found no clear benefit from skipping that adjustment.

The [loss export](../data/candidates/deep01/losses.csv) contains 85,167 simulated losses.
The [large-pot breakdown](../data/candidates/deep01/loss_summary.json) checks the paired chip ledger.


## Flop sensitivity check

This check studies the existing matched results without changing them.
It measures how much each first-difference group contributed to the total change per 100 hands.
The denominator includes every hand, even in blocks without a changed move.
The test resamples complete 200-hand blocks with replacement, using the existing 10,000-sample interval function.
This preserves both seats and the two models' results for each history.
The approach follows [NIST's bootstrap overview](https://www.itl.nist.gov/div898/handbook/eda/section3/bootplot.htm).
The check also omits each block in turn and reports the range of resulting averages.
These diagnostics describe a selected group of hands. They do not measure the effect of disabling an action.
A new policy comparison must use fresh paired deals.


Run `.venv/Scripts/python -m eval.pot_sensitivity` to repeat the read-only check.
The [diagnostic results](../data/candidates/flop_audit01/sensitivity.json) cover all 500 blocks for each opponent.

| Opponent | Flop changes at 10 to under 20 BB | Contribution in BB/100 | 95% interval | Range after omitting one block |
| --- | ---: | ---: | ---: | ---: |
| CFR-NLHE | 450 | -0.81 | -2.09 to +0.42 | -1.01 to -0.62 |
| WizGTO | 265 | -0.17 | -1.49 to +1.18 | -0.40 to +0.01 |

No single block accounts for the negative CFR-NLHE estimate. Both intervals include zero.
Keep the current policy until an independent comparison tests the change directly.


## Fresh flop comparison

Plan recorded before running flop_pair01. This is a validation pilot. It cannot select weights or promote a bot.
The control plays deep01 round 3. The comparison skips the specialist only on flops with 10 to under 20 BB after calling.
All other decisions still use the same code and weights. Each policy maintains its own history.
This comparison measures the total effect, including any later changes in play.

Reserve seeds 3059000000 through 3059000011 for validation only. Each seed supplies 100 new validation deals.
Play both seats against the same two offline opponents with both policies. Reset every 100 deals.
That gives 2,400 hands for each policy against each opponent, or 9,600 hand results.
Check the deal order, seat order, independent chip calculation and first change in each history.
Report skipped minus control in BB/100. Resample paired blocks as in the sensitivity check.
Only twelve blocks contribute. An interval with few changed histories can give a misleading impression of precision.
Treat this as a check of the procedure. Keep the playable policy unchanged.

The pilot reuses the existing local adapters for [CFR-NLHE](../eval/hunl_rivals.py) and [WizGTO](../eval/wiz_cycle.cjs).
It reads the existing local models and writes separate results to `data/candidates/flop_pair01`.


The local source references are [CFR-NLHE at ef0e3a4](https://github.com/dberweger2017/CFR-NLHE-6max/tree/ef0e3a41aee720a220520c10bb248740ae7a7154)
and [WizGTO at fafc298](https://github.com/omkarxpatel/wizgto/tree/fafc298f8e0ee411a85f2c0da2debd00e2cfdb49).
The adapters check both local revisions. They use the heads-up policies and hide the other player's cards.


### Pilot results

The [pilot report](../data/candidates/flop_pair01/report.json) covers all 9,600 hand results.
Each of the 1,200 new deals appears in eight results across seats, opponents and policies.

| Opponent | Hands per policy | Changed histories | Difference in BB/100 | 95% block interval |
| --- | ---: | ---: | ---: | ---: |
| CFR-NLHE | 2,400 | 13 | +0.10 | -3.60 to +3.43 |
| WizGTO | 2,400 | 23 | -1.75 | -10.05 to +4.60 |

Both intervals span zero. Keep the original weights.
In two of twelve WizGTO blocks, the opponent changed an action before Riverlab changed any action in that stream.
Excluding those two blocks gives -2.36 BB/100. This is a diagnostic only.
The adapter recorded no short iterations. This check alone cannot prove identical behavior.
Recheck opponents using the same public states before any larger comparison.


### Opponent replay protocol

The [pinned WizGTO strategy](https://github.com/omkarxpatel/wizgto/blob/fafc298f8e0ee411a85f2c0da2debd00e2cfdb49/bots/hu/src/strategy.ts#L120-L170)
stores ranges across decisions. The cache key rounds the opponent's range width to two decimal places.
The calculation uses the original width. Two different widths can therefore use the same entry.
The prior adapter resets the opponent model but leaves the strategy caches in the Node process.
A fresh process per independent history preserves the upstream code and separates all caches.
These observations motivate a replay test. They alone cannot identify the cause of any single changed move.

The diagnostic replays the original public actions in the recorded order and asks WizGTO for moves.
Each request contains only public information and the acting player's cards.
Replay uses the saved move to continue the hand even after a discrepancy.
The test compares responses for the same input histories. It never updates a policy or rewrites the pilot.


Run `.venv/Scripts/python -m eval.wiz_isolation` for the [replay check](../data/candidates/wiz_replay01/report.json).
Block 7 reproduced a check changing to a 300-chip bet on the same deal, 3059000007:304.
The original shared process changed one of 915 decisions across the two identical-history checks.
A separate process per history changed zero of 915. It also matched all 661 shared decisions across the two policies.
A standalone replay of block 11 did not reproduce the original disagreement there.
The tests establish a reproducibility problem with the shared process. They cannot attribute every earlier difference to one cause.
Use `eval.wiz_isolation.IsolatedWiz` in new paired runs. Keep the original adapter for historical audits.


### Controlled repeat

Use only the WizGTO side of the pilot for this diagnostic.
Repeat the same twelve validation blocks to isolate the effect of process separation.
The repeat adds no independent deals. Never pool it with the original.
Keep separate files in `data/candidates/flop_isolated01`.
Reject a block if either history shows a different opponent action first or incomplete sampling.
Verify every saved opponent action again from a cold start. Keep all logs outside the original pilot folder.


The [isolated report](../data/candidates/flop_isolated01/report.json) covers the same 4,800 WizGTO hand results.
All 10,999 WizGTO actions matched a fresh replay. All twelve blocks passed the comparison checks.
The new process arrangement changed 24 hand histories for each policy compared with the shared process.
The policies differed on 21 of the 2,400 paired hands.
Skipping the flop adjustment changed the estimate by -3.27 BB/100. The 95% interval spans -10.00 to +1.92.
This replaces the shared-process WizGTO pilot estimate for this diagnostic. Neither opponent supports a policy change yet.
The historical deep01 results still use the original process arrangement.

Run `.venv/Scripts/python -m eval.flop_isolated` to check the saved pairs and replay opponent actions.
The runner reuses complete blocks and generates missing blocks only.


## Filter by wager

Open **Big pots**. Choose **Call or fold**. Select a bet, a raise or an all-in under **All wagers**.
The filters use the last public wager before your river decision.
This exercise has 48 bets, 14 raises and 2 all-ins. Both all-ins came from WizGTO.
When no hand matches, use Clear filters. It restores all 64 hands and hides the opponent's cards.


## Historical opponent consistency check

The original deep01 report counted unexpected opponent changes only in the first four hands per history.
The [replay check](#opponent-replay-protocol) showed a later change with identical inputs.
The new check follows both 100-hand histories separately until the first different action in each.
An opponent change after Riverlab has already changed that history can reflect a valid response.
An opponent change before that point flags the entire paired block for sensitivity analysis.
An earlier change in the other history may affect a shared process. The check records this distinction.

Recalculate the difference both with and without flagged blocks.
Keep the two policies, both seats and every hand in each retained block together.
Use the same paired resampling method as the [flop sensitivity check](#flop-sensitivity-check).
Excluding a block based on observed play introduces selection bias. Treat that estimate as a diagnostic.
Passing the check cannot rule out differences after the first changed action.


Run `.venv/Scripts/python -m eval.history_drift` to repeat this read-only check of the frozen inputs.
The [history report](../data/candidates/history_drift01/report.json) contains all nine matching records.

| Opponent | Blocks flagged out of 500 | Original change, BB/100 | After exclusion, BB/100 | 95% interval after exclusion |
| --- | ---: | ---: | ---: | ---: |
| CFR-NLHE | 0 | +3.56 | +3.56 | -0.11 to +7.31 |
| WizGTO | 9 | +5.03 | +4.99 | +0.99 to +9.13 |

These numbers compare deep01 round 3 against the adaptive policy. They cover 400,000 original hand results.
WizGTO made the first changed move in 586 hands. Only nine occurred before an earlier change in the same history.
Four of those nine happened before either history changed. The first discrepancies occurred between hands 24 and 95.
The original four-hand check missed all nine. No short sampling calls occurred.
The estimated difference changes little after exclusion. This does not establish which moves would occur with independent caches.
Use the isolated adapter for a future independent comparison. The executable still uses the existing portable policy.


### Offline comparison

Open the [interactive comparison](../data/candidates/history_drift01/comparison.html) in a browser.
Expand **Did the advantage grow later in each match?** to compare early and late results.
Select **Exclude flagged blocks** to update both charts and the [history comparison](#opponent-history-check).
Tables below **Original results for all blocks** keep all hands.
Expand **Inspect opponent consistency** to see the nine deal IDs.
Run `.venv/Scripts/python -m eval.history_dashboard` to rebuild the page after the audit.
Run `python scripts/check_history_dashboard.py` to check the page in Chromium.


### Chip returns

Select **Where did the chips go?** in the offline comparison.
Each table splits all 100,000 hands per opponent and policy. Each number uses all 100,000 hands as the denominator.
The same hands occur in three separate tables. Add rows from only one table at a time.

Against CFR-NLHE, the large-pot policy gained 22.85 BB/100 when either player folded.
It lost 36.93 BB/100 at showdown. The overall result was -14.08 BB/100.
Counting separately by transfer size, the largest loss was -16.42 BB/100 across 9,495 transfers from 10 to under 50 BB.
This is a breakdown by final chip transfer. A player can fold after a small investment against a very large bet.
The size at the decision can differ from the final transfer. These groups cannot determine which calls were correct.


### Final river moves

Open **Would switching the final river move have helped?** in the offline comparison.
For each final river call by Riverlab, the replay substitutes a fold. For each final fold, it substitutes a call.
Both calculations use the same cards. A fold loses the chips committed before that decision.
The audit uses hidden cards only for settlement. It excludes raises and earlier decisions.
The interval resamples 500 whole blocks, including blocks with zero relevant decisions.

| Large-pot policy | Recorded move | Count | Recorded move minus alternative, BB/100 | 95% interval |
| --- | --- | ---: | ---: | ---: |
| CFR-NLHE | Call | 7,374 | +40.10 | +34.78 to +45.42 |
| CFR-NLHE | Fold | 4,839 | +18.22 | +13.37 to +22.95 |
| WizGTO | Call | 1,151 | +20.59 | +16.64 to +24.75 |
| WizGTO | Fold | 2,104 | +12.51 | +9.65 to +15.25 |

All rates use 100,000 hands per policy and opponent. The replay holds later histories fixed.
It measures the effect of switching only the recorded subset of moves.
Riverlab lost chips overall at showdown against CFR-NLHE. Replacing all its final river calls with folds would have lost more.
This result cannot establish that each call was good. It also cannot compare policies with different histories.
The shared WizGTO cache limitation still applies. Never use these validation deals for training.


### Replay to river

Open **Big pots**. Select **Replay to river** in the action history.
Use the arrow keys or the **Back** and **Next move** buttons. Select a street to see its first decision.
Each row shows chips left and chips committed since the start of the hand, in big blinds.
The highlighted player acts next. The replay shows only the board cards available at that point.
It keeps the opponent's cards hidden even after you have answered.

Select **Jump to decision** to see the final price. Select **Make choice** to return to the question.
The replay keeps your filters and equity estimate. It never chooses an action.
The app checks each simulated history against the final price, both stacks and the pot before displaying it.
Run `.venv/Scripts/python -m pytest -q tests/test_pot_timeline.py` to check all 64 histories against PokerKit.


### Matched chips by street

Expand **When did both players put chips in?** in the offline comparison.
Each matched chip belongs to one street. The final winner determines the sign on all streets.
The table below shows the large-pot policy against CFR-NLHE. Each rate uses all 100,000 hands.

| Street | Hands with matched chips | Net BB/100 | Showdown part of net BB/100 |
| --- | ---: | ---: | ---: |
| Preflop | 100,000 | +7.85 | -7.08 |
| Flop | 35,077 | +2.70 | -3.94 |
| Turn | 18,336 | -2.49 | -6.42 |
| River | 13,825 | -22.13 | -19.49 |

The count includes blinds and split pots. Unmatched bets contribute nothing.
A later fold can lose chips paid earlier. This table cannot isolate the effect of a decision.
In particular, the river loss does not imply that folding every river call would help.
The [final move replay](#final-river-moves) tests that specific alternative.


### River transfers by final move

Expand **Who called or folded on the river?** to separate calls from folds.
These figures use the large-pot policy against CFR-NLHE. The denominator remains 100,000 hands.

| Closing move | All hands ending this way | Hands with matched river chips | River contribution in BB/100 |
| --- | ---: | ---: | ---: |
| Riverlab called | 7,374 | 7,374 | -11.77 |
| CFR-NLHE called | 5,020 | 5,020 | -7.73 |
| Riverlab folded | 4,839 | 854 | -8.34 |
| CFR-NLHE folded | 6,698 | 577 | +5.70 |

Rounding affects the sum. The exact net river transfer was -2,213,007 chips.
Folding to the first river bet costs no additional chips. A fold to a raise loses a previous river investment.
The 854 folds with matched chips identify a situation for future study. They do not imply calling would be profitable.
The tables describe past decisions. A policy change needs fresh, separate training and validation deals.


### River bets after a check

This diagnostic uses the local [CFR-NLHE HU200 v0.5.5 model card](https://github.com/dberweger2017/CFR-NLHE-6max/blob/ef0e3a41aee720a220520c10bb248740ae7a7154/docs/releases/v0.5.5/MODEL_CARD.md).
The [release loader](https://github.com/dberweger2017/CFR-NLHE-6max/blob/ef0e3a41aee720a220520c10bb248740ae7a7154/src/policies/hu200_release.py) validates the local bundle and maps the policy arrays read-only.
Both players start at 200 BB with 50/100 blinds. No rake applies.

Before collecting results, we fixed the following comparison.
Use the frozen large-pot policy and one local CFR-NLHE opponent. Each partition has 12 blocks of 100 deals.
Play both seats with separate histories per block. Train seeds start at 3071000000. Validation seeds start at 3072000000.
Keep training and validation flop classes separate. Do not fit or select models during this diagnostic.

When CFR-NLHE checks first on the river and Riverlab bets on the button, replace that bet with a check.
This closes the hand immediately. Compare the original hand result with that showdown using the same cards.
Report the observed bet minus checking over all button hands. Include blocks without eligible bets.
Also split the result by the pot before betting, below 20 BB and at least 20 BB.
Count raises, calls and folds as context only. Never select a betting strategy based on a future response.
These single-hand substitutions hold later histories fixed. They cannot establish the win rate of a new policy.


Run `.venv/Scripts/python -m eval.river_checkback` to verify the [local results](../data/candidates/river_checkback01/report.json).
The first run used GPU equity and the original large-pot model. Existing blocks support a CPU-only replay.

| Partition | Deals | Hands in both seats | Button bets | CFR-NLHE calls / folds / raises | Bet minus check, BB/100 button hands | 95% interval |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| Training | 1,200 | 2,400 | 125 | 42 / 75 / 8 | +10.03 | -2.86 to +23.29 |
| Validation | 1,200 | 2,400 | 135 | 41 / 79 / 15 | +10.67 | -6.00 to +27.70 |

These differences include the following actions after a bet. A check ends the hand.
Only 24 validation bets came from pots of at least 20 BB. They contributed +7.45 BB/100 across the 1,200 button hands.
The interval for that contribution was -2.25 to +19.84. The sample cannot establish a gain.
Neither total justifies changing the playing policy. No model used these hands for fitting.


### Bet or check

Select **Big pots** and then **Bet or check**. This exercise includes all 125 button bets from the training partition.
It excludes validation hands. Select **20+ BB** to study the 18 larger pots.
Select **Replay to river** to see the earlier decisions. The replay ends after CFR-NLHE checks.

Choose **Check** to see the result at showdown or **Bet** to follow the recorded simulation.
If CFR-NLHE raises after your bet, choose **Call** or **Fold**. The exercise excludes another raise.
Select **Face a raise** to practice the eight responses directly.
The cards remain hidden until your last decision. The answer compares both responses and the earlier check.
If you check immediately, the bet comparison uses Riverlab's recorded response.
Both returns include chips committed earlier. The PHH export always contains the original bet and both simulated hands.
All examples come from hands where the bot bet. This shows what happened on those deals only.
The comparison provides no solver grade. Switching between modes preserves your current question and answer within this page.

Run `.venv/Scripts/python -m scripts.checkback_library` to verify the exercise file against its training source.
The packaged app needs only the exercise file.


## Opponent history check

Does the specialist gain more later in a match? Compare the archived models on the same deals.
Each 100-deal block has two separate histories with reversed seats.
The specialist waits through hands 1 to 4 in each history.
Compare hands 5 to 52 with hands 53 to 100. Each period contains 96 hands per block.

For each period, subtract the previous model's chips from the specialist's chips.
Divide by the hands in that period. With a 100-chip big blind, this gives BB/100.
Calculate the later change minus the earlier change inside each block.
Use the existing 10,000 resamples of whole blocks for a 95% interval.
This follows the [paired resampling principle](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.bootstrap.html).
An interval spanning zero leaves the direction uncertain.

Report all blocks first. Repeat after excluding blocks with opponent drift or truncated samples.
That second estimate checks sensitivity. It can have selection bias.
The analysis uses existing validation hands only. It cannot prove that extra opponent history caused any difference.


Run `.venv/Scripts/python -m eval.history_windows` to reproduce the [paired results](../data/candidates/history_windows01/report.json).
Each opponent contributed 500 blocks. The first four hands gave identical chip totals for both models.

| Opponent | Hands 5 to 52, change in BB/100 | Hands 53 to 100, change in BB/100 | Later minus earlier | 95% interval for difference |
| --- | ---: | ---: | ---: | ---: |
| CFR-NLHE | +3.09 | +4.33 | +1.25 | -5.77 to +8.50 |
| WizGTO | +2.09 | +8.39 | +6.29 | -1.90 to +14.41 |
| WizGTO without nine flagged blocks | +1.95 | +8.44 | +6.48 | -1.82 to +14.65 |

The apparent later gains remain uncertain for both opponents. No CFR-NLHE block required exclusion.
These are changes relative to the previous model. Riverlab still lost chips against CFR-NLHE in both periods.
Do not change the history length based on these results alone.

## What decided large showdowns

Run `.venv/Scripts/python -m eval.history_showdowns` to check the frozen comparison locally.
The audit reads both policies on the same validation deals. It writes only totals to `data/candidates/history_showdowns01/report.json`.
Each policy played 100,000 hands per opponent. No new deals, tuning or training enter this report.

The table uses the large-pot policy. The cutoff is 20 BB in the final matched pot, including split pots.
Each contribution uses **all 100,000 hands** as its denominator, in big blinds per 100 hands.
The last column shows the change in contribution from the adaptive policy against CFR-NLHE.

| Ending | CFR-NLHE hands | CFR-NLHE BB/100 | WizGTO BB/100 | CFR-NLHE change |
|---|---:|---:|---:|---:|
| Fold at any size | 77,986 | +22.85 | +23.23 | +5.79 |
| Showdown below 20 BB | 14,530 | -10.98 | +8.10 | +1.17 |
| Different hand types, 20+ BB | 4,807 | -20.77 | +23.67 | -3.32 |
| Matching type, other rank difference, 20+ BB | 1,966 | -5.56 | +7.56 | -0.21 |
| Kicker decided, 20+ BB | 414 | +0.38 | +1.34 | +0.13 |
| Split at showdown, 20+ BB | 297 | 0.00 | 0.00 | 0.00 |

A kicker decides a winner when the pair, two pairs, three or four matching ranks are equal.
Differences within a straight, flush or full house belong to the other rank group.
The [showdown quiz](PRACTICE_REVIEWS.md#read-the-board) teaches these cases with separate examples.

Against CFR-NLHE, large showdowns contributed -25.95 BB/100, down from -22.55.
The overall result improved from -17.64 to -14.08 BB/100. Folds account for most of the gain.
For different hand types, the paired change was -3.32 BB/100. Its 95% interval was -6.34 to -0.21.
The calculation resamples whole 100-deal blocks with both seats and both policies together.
These intervals cover individual comparisons. We inspected multiple groups, so treat this as exploratory evidence.

The strategy can change which hands reach showdown. These totals cannot identify bad calls or prescribe folds.
WizGTO has nine flagged blocks. Removing those blocks leaves +23.89 BB/100 for different hand types.
Keep these validation deals out of training. Test future changes on fresh deals.


## Compare both endings on the same deal

Run `.venv/Scripts/python -m eval.history_showdowns` first.
Run `.venv/Scripts/python -m eval.history_transitions` to compare both versions of each hand.
The [local totals](../data/candidates/history_transitions01/report.json) keep no cards or individual decisions.
Open [the comparison](../data/candidates/history_drift01/comparison.html) and expand **Did large showdowns cost more on the same deals?**
Select **Exclude flagged blocks** to check the smaller sample. Both contributions use the selected sample size.

The prior breakdown counts a hand only when it reaches a large showdown.
The table below also counts the other policy's result on that deal, in the same seat.
A large showdown has at least 20 BB in the final matched pot. Either player can make the final fold.
Both columns use all 100,000 hands against CFR-NLHE. A positive change favors the large-pot policy.

| Adaptive ending | Large-pot policy ending | Hands | Large showdown change, BB/100 | Both results included, BB/100 |
|---|---|---:|---:|---:|
| Fold | Large showdown | 217 | -3.49 | -2.29 |
| Small showdown | Large showdown | 119 | -0.91 | -0.38 |
| Large showdown | Fold | 334 | +0.96 | +2.44 |
| Large showdown | Small showdown | 17 | -0.02 | -0.02 |
| Large showdown | Large showdown | 7,148 | +0.06 | +0.06 |
| **At least one large showdown** | | **7,835** | **-3.40** | **-0.19** |

Totals use exact chips before rounding. The 95% interval for the paired change is -3.51 to +3.20 BB/100.
The policies often reached different endings. These data cannot establish a loss from the specialist on those paired hands.
The narrowest comparison covers 7,148 hands where both versions reached a large showdown.
Only 200 of those betting histories changed. The paired contribution was +0.06 BB/100, with an interval of -1.59 to +1.67.

Against WizGTO, 2,350 hands reached at least one large showdown.
The paired contribution was +4.35 BB/100, or +4.41 after excluding nine flagged blocks.
Selection depends on both completed hands. These comparisons describe earlier results and cannot select a live move.


## Plan for the all-in card check

The [PokerTracker all-in equity guide](https://docs.pokertracker.com/pt4/tutorials/hand-analysis-and-tools/all-in-equity-graphs/) explains how assigned pot shares depend on known hands.
Riverlab uses its own card evaluator for this historical check. No new training or opponent play enters the comparison.

The recorded deals use a restricted set of validation flops. Keep each actual flop, including during preflop all-ins.
For a called all-in before or on the flop, count every remaining turn and river pair.
For a turn all-in, count every remaining river. River bets, folds and all other hands keep their actual results.
This checks the effect of cards after the flop once betting stopped. It does not remove the effect of the flop.

Use the same completed blocks and paired bootstrap as the earlier comparisons.
Report both policies, their paired difference and the difference after excluding flagged blocks.
Keep later decisions fixed. Changing a previous result might change future behavior in a new match.
Do not use these historical checks to select weights or train either player.


### How much did the remaining cards change the comparison?

Run `.venv/Scripts/python -m eval.history_runouts` for the read-only GPU check.
It verifies every archived pair and writes [totals only](../data/candidates/history_runouts01/report.json).
Open the [offline comparison](../data/candidates/history_drift01/comparison.html).
Expand **How much did later cards affect all-ins?** Select **Exclude flagged blocks** to check the smaller sample.

The check made 71,434 card comparisons. Repeated pairs of exposed hands and boards share counts.
An independent CPU check scored the best five of seven cards for each player. All totals matched.

After both reports exist, run `.venv/Scripts/python -m scripts.check_runouts --gpu`.
Omit `--gpu` for CPU verification alone. This command reads both reports without writing any results.
It checks every possible final board for each of 226 sets of exposed cards.
CUDA and CPU results matched on all 71,434 boards, including ties. Both archived reports matched exactly.
This verifies the card calculations. It adds no new hands or evidence of playing strength.

Each policy played 100,000 hands per opponent. The table uses big blinds per 100 hands.
The change compares the large-pot policy with the adaptive policy on the same deals.
The intervals resample complete paired blocks. They cover each comparison separately.

| Opponent | Recorded change | Change after averaging later cards | Adjusted 95% interval | Large-pot policy after adjustment |
|---|---:|---:|---:|---:|
| CFR-NLHE | +3.56 | +4.24 | +0.62 to +7.98 | -14.34 |
| WizGTO | +5.03 | +5.80 | +1.82 to +9.93 | +64.04 |
| WizGTO, excluding nine flagged blocks | +4.99 | +5.78 | +1.75 to +10.03 | +64.04 |

Against CFR-NLHE, 158 adaptive hands and 160 large-pot hands ended with a called all-in before the river.
The adjustment lowered both policies' absolute results. It lowered the adaptive result more.
The recorded paired interval still includes zero. The adjusted comparison is exploratory because we checked several measures on these deals.
The large-pot policy still lost to CFR-NLHE under both measures. These numbers do not establish a gain against humans.


### How often did averaging later cards change the paired difference?

Run `.venv/Scripts/python -m eval.runout_influence` after the GPU check.
The [paired totals](../data/candidates/runout_influence01/report.json) compare each policy's correction on the same deal and seat.
Many corrections cancel. A hand can enter the all-in totals for both policies without changing their difference.
The intervals below apply only to the effect of averaging later cards. They exclude the original policy difference.

| Opponent | Both policies reached a called all-in | Only one policy reached a called all-in | Pairs with a nonzero correction | Correction in BB/100 | 95% interval |
|---|---:|---:|---:|---:|---:|
| CFR-NLHE | 145 | 28 | 25 | +0.67 | -0.44 to +1.94 |
| WizGTO | 51 | 27 | 21 | +0.77 | -0.30 to +2.10 |

All counts refer to all-ins before the river, regardless of which player called.
The 25 CFR-NLHE corrections came from 25 of 500 blocks. Fourteen increased the paired difference.
Leaving out one block at a time moved the correction between +0.31 and +0.88 BB/100.
The resampled intervals include zero for both opponents. A new sample could give a different direction.


## River value and raises

[Mastering Thin Value Bets](https://blog.gtowizard.com/mastering-thin-value-bets-in-checked-down-pots/) discusses hands that can win at showdown after checking.
[River Refinements](https://blog.gtowizard.com/river-refinements-when-your-opponent-wont-check-raise/) explains how a possible raise changes this choice.
Riverlab uses these ideas for an independent teaching exercise. No external solver outputs or training examples enter the calculation.

Assume the player acts last on the river and folds to any raise.
Group possible opponent hands by how they would respond to a bet.
Use the same groups when estimating what checking would return. Treat a split as half the pot.

| Opponent response | Your return after betting | Your return after checking |
|---|---|---|
| Fold | Current pot | Your share against folding hands times the current pot |
| Call | Your share of the pot after the call, minus your bet | Your share against calling hands times the current pot |
| Raise | Loss of your bet | Your share against raising hands times the current pot |

Weight each return by its response frequency. Add the three weighted returns for each choice.
The difference shows the value of betting compared with checking under those assumptions.
Both choices exclude the money already committed. A fold from a worse hand may add nothing compared with checking.

Open **Big pots**. Select **Bet or check**. Expand **What if checking can win?**
The first exercise compares a 3.96 BB bet with checking a 6 BB pot.
**Small edge** assumes 35% folds and 65% calls. You beat every folding hand and get 55% against calls.
Betting earns 0.257 BB more on average, rounded to three decimal places.

Select **With raises**. Now 15% of hands raise, 50% call and 35% fold.
Checking gets 20% of the pot against raising hands. You fold to a raise after betting.
Checking earns 0.576 BB more. Adjust the sliders to try other assumptions.
These rates describe examples. They do not predict a specific opponent or reveal private cards.

The **With raises** example breaks even at about 69.55% against calls.
Change the share against calls to 69%, then 70%. Checking leads at 69%. Betting leads at 70%.
This assumes all other rates stay the same. Each extra percentage point adds twice the bet times 0.01 per call.
The panel also shows when no share against calls can change the better choice.


Select **Face a raise** to practice the second decision in eight hands.
After the answer, **Three river lines** compares checking, betting and folding, and betting and calling.
Each result includes the money already committed. The panel marks your choice and Riverlab's original move.
Checking was available before betting. The response to a raise only offers calling or folding.


### Sources for checking river estimates

[Forecasting: Principles and Practice, chapter 5](https://otexts.com/fpp3/toolbox.html) defines root mean squared error.
It gives larger errors more weight. Riverlab uses percentage points of the final pot.
The [scikit-learn calibration guide](https://scikit-learn.org/stable/modules/calibration.html) compares predictions with outcomes in groups.
Here a split pot counts as a half share. A share estimate can have a large error on a single deal.
The grouping describes this selection of simulated deals. It cannot establish the accuracy of a playing model.


### Record a river estimate

In **Big pots**, choose **Call or fold**. Open **Show pot odds**.
Set your estimated share of the final pot. Select **Record my estimate when I call or fold**.
Choose **Call** or **Fold**. Riverlab checks your choice against the price using the slider value at that moment.
You can explore other percentages after the reveal. The first estimate stays fixed.

Only the first reveal of each deal in this tab can record an estimate.
That includes a different seat or a different opponent on the same cards.
Revealing without selecting the checkbox also closes that opportunity.
Skipping a hand keeps the opportunity open. The app clears these records when you reload the page.


### Review your river estimates

Choose **Review river estimates** after a call or fold. The number counts recorded deals across all filters.
Each deal contributes once. The table groups estimates by percentage and compares two averages.
**Yours** uses the recorded estimates. **Actual** uses the showdowns if you had called.
A win counts as 100%, a split as 50%, and a loss as 0%. The simulated cards make this possible even on folds.

For example, suppose you estimated 30% twice. One hand split and the other lost.
The actual share averaged 25%. More deals can change the average substantially.
The additional error calculation gives larger misses more weight. It cannot separate luck from judgment.
This report describes your selected practice examples only. It does not change your solver results.


### Continue with an unrevealed deal

After calling or folding, choose **Next unrevealed deal**. The number counts distinct remaining deals under the current filters.
The app skips deals you already revealed in this tab. It also skips their other seats and opponents.
The search continues from the current hand and wraps around. It includes earlier skipped hands.
When no new deal remains, **Next hand** still lets you review the list.


### Practice these call prices

Open your estimate summary. Choose **Practice these call prices**.
The quiz asks for the break-even share on each recorded decision, including hands you folded.
It shows your original cards, seat, board and wager. It keeps the other hand and original result hidden.
Enter the break-even share as a percentage. The quiz accepts answers within half a percentage point.

The quiz starts with decisions that went against your own estimates.
It sorts those by the estimated chips at stake in that difference.
For example, calling 400 into 600 requires 40%. An estimated 30% share favors folding by 100 chips.
That conclusion depends on your estimate. It cannot establish that folding was correct against the opponent.
The quiz excludes decisions without a recorded estimate. Retrying prices leaves the estimate summary unchanged.


### Plan for the river price audit

Use the frozen deep01 validation report only for a historical diagnostic.
Keep both policies and both opponents. Check every archived block, using the same [isolation flags](#historical-opponent-consistency-check).
Leave all playing weights and original files unchanged. Export totals only.

Start with the [final river moves](#final-river-moves) and the [pot odds calculation](#river-call-calculator).
Group Riverlab's closing calls and folds by two public facts.
First, separate pots below 20 BB from pots of at least 20 BB before the decision.
Second, separate the first wager on the river from a raise after Riverlab put chips into this street.
A shove can fall into either group. Keep the two recorded decisions separate.

For each group, add the chips needed to call. Divide by the sum of the final pots if Riverlab called.
This gives the required share weighted by final pot size. Count a win as the entire pot and a tie as half.
Divide the total showdown receipts by the same denominator. Use both simulated hands only for settlement.
The difference in chips matches the call versus fold comparison. Reverse the sign for a recorded fold.

Report each group's contribution per 100 hands, including blocks with no decisions in that group.
Use the same 10,000 resamples of complete blocks as the earlier checks. Treat the intervals as exploratory.
These cases depend on the policies' earlier moves. They cannot grade an individual hand or select replacement weights.


### Were expensive river folds worth it?

Run `.venv/Scripts/python -m eval.history_prices` to check the [archived totals](../data/candidates/history_prices01/report.json).
The command verifies all 400,000 archived hands. It runs no new matches.

In 701 large pots, the specialist folded after CFR-NLHE raised on the river.
The specialist lost chips it had already invested. Calling every one of those raises would have cost another 8.12 BB/100.
The comparison holds earlier actions and later histories fixed. It uses 100,000 hands in the denominator.

The following rows include pots of 20 BB or more **before** Riverlab's decision.
Both percentages use the final pot if Riverlab called, with larger pots carrying more weight.
A positive gain favors the recorded action over switching to the other action on every listed deal.

| Opponent | Wager faced | Move | Count | Required share | Showdown share | Gain in BB/100 | 95% interval |
|---|---|---|---:|---:|---:|---:|---:|
| CFR-NLHE | Bet | Call | 2,144 | 26.72% | 40.88% | +19.50 | +15.54 to +23.43 |
| CFR-NLHE | Bet | Fold | 1,808 | 33.03% | 27.06% | +7.49 | +4.09 to +10.89 |
| CFR-NLHE | Raise | Call | 370 | 28.87% | 41.52% | +6.75 | +3.38 to +10.26 |
| CFR-NLHE | Raise | Fold | 701 | 32.83% | 21.78% | +8.12 | +4.58 to +11.38 |
| WizGTO | Bet | Call | 506 | 25.58% | 55.54% | +14.63 | +11.39 to +18.08 |
| WizGTO | Bet | Fold | 612 | 27.04% | 20.94% | +3.28 | +0.87 to +5.55 |
| WizGTO | Raise | Call | 108 | 25.32% | 54.25% | +4.45 | +2.34 to +6.82 |
| WizGTO | Raise | Fold | 251 | 27.08% | 7.07% | +5.50 | +3.97 to +6.95 |

The 153 additional folds to raises in smaller pots account for the rest of the [854 river folds with prior bets](#river-transfers-by-final-move).
Excluding the nine flagged WizGTO blocks leaves 248 large folds to raises. Their gain was +5.73 BB/100 over 98,200 hands.
Both recorded calls and recorded folds beat switching the entire group on these large pots.
These comparisons do not prove the original bet was good. They cannot say which individual actions should change.
Keep the frozen hands out of training. Use fresh deals for any new strategy test.


### Explore river prices in the offline comparison

Open [the local dashboard](../data/candidates/history_drift01/comparison.html).
Expand **Did the last river move beat the alternative?** Select the policy and the pot size.
Select **Exclude flagged blocks** at the top to see the smaller sample.
The first percentage shows the break-even share for a call. The second shows the share on the simulated cards.
The table includes actual and hypothetical showdowns, including calls after raises.

To rebuild the dashboard, run `.venv/Scripts/python -m eval.history_dashboard` after the river price audit.
Run `python scripts/check_history_dashboard.py` to test the switches and both opponents.


### Independent check of final river prices

Run `python -m scripts.check_history_prices` from the project root with PokerKit installed.
The check reads the local archives and the two reports in `history_drift01` and `history_prices01`.
It uses the same deterministic deals. It reconstructs the last two wagers independently and uses PokerKit for showdown results.
It compares eight groups per policy and opponent, including the subset without flagged blocks.

On 2026-12-29, all 31,433 Riverlab calls and folds on the river matched across 400,000 recorded hands.
This includes 12,616 adaptive and 12,213 specialist decisions against CFR-NLHE.
It includes 3,349 adaptive and 3,255 specialist decisions against WizGTO.
The check confirms chip totals for those deals. It cannot predict the result of changing earlier bets.


### Estimates after a raise

In Big pots, open the betting exercise. Select **Face a raise** for eight examples.
You can also bet in a regular example and face the recorded raise.
Select **Show pot odds**. Set your estimate and select the recording option before deciding.
The quiz uses the extra chips needed to call. The pot includes your earlier bet and the full raise.
The estimate summary combines both exercises. Checking first reveals both hands and prevents recording that deal later.


### Plan for the historical button comparison

Use the same comparison as [River bets after a check](#river-bets-after-a-check) on the frozen deep01 histories.
Follow the existing [block sampling method](#flop-sensitivity-check).
Keep all 500 blocks per opponent. Also show the result after removing blocks flagged by the opponent history check.
Run no new matches and keep all weights and deals fixed.

For each policy, count every river where the opponent checks first and Riverlab can end the hand by checking.
Use the button seat only. Keep Riverlab checks at zero change.
For a bet, compare the recorded net result with checking to showdown against the same two cards.
Keep every later raise and response in the recorded net result.
Split at 20 BB in the pot before betting. Show replies for context, never as information available before the bet.
Cross-check each payout with PokerKit. Compare both policies using the same complete blocks.
Report BB per 100 button hands, including all button deals with no river opportunity.
The bet comparison holds later opponent histories fixed. Its change across policies includes different opportunities.
It cannot predict the win rate of a new strategy.


### Did betting after a check earn more?

Run `.venv/Scripts/python -m eval.history_button` to reproduce the [button comparison](../data/candidates/history_button01/report.json).
Each row covers **50,000 button hands**. The gain compares recorded bets with closing checks on the same cards.
The count includes only bets. The gain uses every button hand in the denominator.
The large-pot column includes pots of at least 20 BB before betting.

| Opponent | Policy | Bets | Gain in BB/100 | 95% interval | Large-pot contribution | Large-pot interval |
|---|---|---:|---:|---:|---:|---:|
| CFR-NLHE | Adaptive | 4,790 | +13.24 | +8.93 to +17.55 | +3.12 | -0.13 to +6.26 |
| CFR-NLHE | Specialist | 4,917 | +12.24 | +7.90 to +16.46 | +2.71 | -0.67 to +5.91 |
| WizGTO | Adaptive | 2,950 | +15.19 | +13.76 to +16.68 | +3.42 | +2.42 to +4.52 |
| WizGTO | Specialist | 3,008 | +15.56 | +14.05 to +17.16 | +4.11 | +2.97 to +5.35 |

Against CFR-NLHE, the specialist's 559 large-pot bets gained 135,399 chips relative to checking.
The 349 folds added 232,068 chips. The 181 calls added 20,831. The 29 raises cost 117,500.
The specialist did not know which response would follow. These groups cannot identify bets to avoid before acting.
The paired difference across all pot sizes was -1.00 BB/100, with an interval of -3.35 to +1.27.

WizGTO folded to 2,946 of 3,008 specialist bets, called 62 and never raised.
Treat that response pattern as specific to this opponent and setup.
Removing nine flagged blocks leaves 49,100 button hands. The specialist's gain becomes +15.59 BB/100.
The large-pot paired difference then has an interval of -0.01 to +1.49 BB/100.
These overlapping comparisons are exploratory. They do not establish a policy improvement.


### Plan for checking the opponent replies

Inspect the [pinned WizGTO rules for betting and calling](https://github.com/omkarxpatel/wizgto/blob/fafc298f8e0ee411a85f2c0da2debd00e2cfdb49/bots/hu/src/strategy.ts#L271-L318).
An initial check filters the hands that can face a button bet. The opponent estimates a different range after a bet.
A large observed fold rate alone cannot tell us whether those folds lost chips.

For each opponent, examine the recorded first reply after a river check and a button bet.
Compute the payoff from a simple call using both hands. Group by the actual reply.
Measure the opponent's advantage over a call for folds and raises. For actual calls compare with folding.
Keep the pot bands, paired blocks and button denominator from [the button comparison](#plan-for-the-historical-button-comparison).
Report actual and required pot shares weighted by the pot after calling. Count split pots at half the payout.
The opponent could not see both hands. This check cannot establish what a better response strategy would earn.

Replay the specialist histories for blocks 0, 250 and 499 with the original pinned WizGTO code.
Use a separate local process for each sequence. Replay all public moves, even after a mismatch.
Check the saved actions against the pinned bot and the accelerated evaluator on the same inputs.
Report all differences. This checks the adapters on a fixed sample, not all histories.


### Check original and accelerated WizGTO replies

Run `.venv/Scripts/python -m eval.wiz_button_replay` to reproduce the [fixed sample comparison](../data/candidates/wiz_button_replay01/report.json).
The [original sampler](https://github.com/omkarxpatel/wizgto/blob/fafc298f8e0ee411a85f2c0da2debd00e2cfdb49/bots/hu/src/strategy.ts#L28-L56)
has a time limit. An initial replay stopped after a short estimate. The check now counts short estimates separately.
The completed run had zero short estimates in either version.

On 600 replayed hands, both evaluators returned the same moves and strategy labels on 1,314 decisions.
Both differed from two archived moves, one in block 250 and one in block 499.
Neither difference occurred on a reply to a button bet after a river check.
All 18 such replies were folds in both replays and the archive. This sample contains no calls or raises at that decision.
It cannot validate those responses or explain every fold. Continue using a separate process per history.


### Did opponents fold too often?

Run `.venv/Scripts/python -m eval.history_defense` after the button comparison to verify the [reply totals](../data/candidates/history_defense01/report.json).
The table uses specialist bets and the opponent's point of view.
A positive gain means folding returned more than calling all of the listed bets.
The denominator stays at 50,000 Riverlab button hands per opponent.
The share columns weight each decision by the pot after a call.

| Opponent | Pot before bet | Folds | Required share | Share if called | Fold gain in BB/100 | 95% interval |
|---|---|---:|---:|---:|---:|---:|
| CFR-NLHE | Below 20 BB | 2,520 | 30.94% | 35.24% | -5.02 | -7.47 to -2.60 |
| CFR-NLHE | 20 BB or more | 349 | 31.06% | 17.50% | +9.99 | +6.24 to +13.81 |
| WizGTO | Below 20 BB | 2,763 | 32.43% | 35.01% | -2.39 | -4.52 to -0.34 |
| WizGTO | 20 BB or more | 183 | 32.65% | 26.44% | +2.50 | -0.65 to +5.59 |

Across both sizes, WizGTO gained +0.11 BB/100 by folding instead of calling these 2,946 bets.
The interval runs from -3.82 to +3.94. Removing the flagged blocks gives +0.19 with an interval of -3.67 to +3.95.
The high fold rate alone does not establish an error. Pot size changes the comparison.

CFR-NLHE raised 29 large bets. Calling instead would have won 25 of those hands and split none.
Its recorded raises gained +1.26 BB/100 relative to calling. The interval runs from -0.37 to +3.04.
Those raises occurred after Riverlab bet. They cannot tell Riverlab when to bet on the current hand.
The results describe selected groups of historical hands. Keep them separate from training and future tests.


### Explore button bets and replies

Open the [offline dashboard](../data/candidates/history_drift01/comparison.html).
Expand **Did betting after a river check earn more?**
Choose the policy and the pot size before the bet. Use **Exclude flagged blocks** for the second sample.
The highlighted figure compares Riverlab's bet with checking. The table below switches to the opponent.
For example, a positive number on **Fold vs call** means the opponent saved chips by folding.
Each comparison uses every button hand in the selected sample. The groups use different alternatives. Do not add the rows.


### Face a bet as the big blind

Open **Big pots** and choose **Face a bet**.
Play the other seat on all 125 training examples from **Bet or check**.
You checked first. Riverlab bet. You can call or fold.
The filter uses the pot before Riverlab bet. The table shows the pot after the bet.
Replay stops at the bet and keeps Riverlab's cards hidden.

After answering, compare both outcomes with the recorded CFR-NLHE reply.
On eight deals the original player raised. The answer shows the result after that raise and Riverlab's response.
The exercise never assumes that an unplayed raise would have worked.
The export keeps the original moves and both simulated hands.

Choose **Show pot odds** to record an estimate. Skipping a deal still exposes the cards in your seat.
After you see both seats, the app excludes that deal from new estimates across all three exercises.
Reloading clears the estimates and seen cards. None of these choices change the solver score.


### Compare both seats

Choose **Bet or check** or **Face a bet**. Answer the question, then open **Compare both seats**.
Choose **River actions** to compare checking, betting and a fold, or betting and a call.
If the original player raised, you can also compare folding and calling against that raise.
The first selection matches your choice. **Original play** identifies what happened in the simulation.

The table uses chips. It separates earlier payments, river payments, uncalled chips and pot payouts.
For example, a 3,062-chip raise over a 1,531-chip bet returns 1,531 chips to the raiser after a fold.
Only the remaining chips enter the pot. Both final stacks always total 40,000.

**Vs. original** subtracts the original final stack from each alternative final stack.
Choose **Original play** to return to the recorded line. Choose **Your choice** to restore a different answer.
The difference applies only to this deal. It cannot tell you the average return against unseen cards.
You can also compare both seats after answering a river call exercise.
Recent hands includes this comparison for complete river showdowns that end in a call.
Folded personal hands never show hidden cards or a comparison.

### Plan for the first large postflop wager

Use the [frozen paired protocol](#validation) and the existing [action ledger](../eval/loss_audit.py).
Locate the first postflop decision where Riverlab faces a positive call and the pot would reach at least 20 BB after calling.
Use the public chips at that point. Do not use the final matched pot, later moves, hole cards or hand result to select the decision.
Count each hand once. Keep separate groups for flop, turn, river and hands with no qualifying decision.

Record the net result, the loss from folding immediately and the difference between them.
For a hand with no qualifying decision, retain the actual result as the baseline. The difference is zero.
Report each group's contribution per 100 hands using the complete sample denominator.
Resample complete paired 200-hand blocks. Repeat after removing the previously flagged blocks.
Cross-check the immediate fold using the independent [settlement calculation](../eval/hunl_progress.py).
The group totals must reconcile with both policy results and their paired difference.
A policy can change which decisions it faces. The comparison includes all subsequent moves within the hand.
It holds later hands fixed. It cannot predict the effect of changing a policy across a session.
This read-only analysis cannot select weights or justify a strategy change on its own.

### What if Riverlab folded at the first large postflop price?

Run `.venv/Scripts/python -m eval.history_first_price` to reproduce the [archived results](../data/candidates/history_first_price01/report.json).
The table uses the specialist's recorded hands. All rates are contributions in BB per 100 hands across the entire 100,000-hand match.
The difference compares the played hand with folding at the [first qualifying decision](#plan-for-the-first-large-postflop-wager).

| Opponent | First price | Hands | Actual | Fold then | Difference | 95% interval for difference |
|---|---|---:|---:|---:|---:|---:|
| CFR-NLHE | Flop | 3,224 | -14.46 | -31.53 | +17.07 | +11.74 to +22.43 |
| CFR-NLHE | Turn | 4,361 | -22.66 | -37.00 | +14.35 | +8.96 to +19.71 |
| CFR-NLHE | River | 5,889 | -29.36 | -53.85 | +24.49 | +20.60 to +28.48 |
| CFR-NLHE | Any | 13,474 | -66.47 | -122.38 | +55.91 | +47.45 to +64.24 |
| WizGTO | Any | 6,201 | -14.87 | -64.25 | +49.39 | +42.76 to +55.98 |

Against CFR-NLHE, the specialist folded 7,161 times, called 5,145 times and raised 1,168 times at this first price.
Uniformly folding there would have lost an extra 55.91 BB/100 on these deals.
The 86,526 hands without this decision contributed +52.39 BB/100. The match result was -14.08 BB/100.
The negative result on large decisions includes chips Riverlab already put in. It does not identify bad calls.

The specialist's advantage over folding exceeded the adaptive policy's advantage by 1.94 BB/100 against CFR-NLHE.
The paired interval ran from -1.59 to +5.54. The direction remains uncertain.
Against WizGTO that difference was +4.63 BB/100, with an interval from +0.72 to +8.58.
Excluding the nine flagged blocks gave +4.70 BB/100, with an interval from +0.85 to +8.75.
These figures include changes in which hands reached the decision and later actions.
They do not measure the effect of an isolated call or raise.

### Explore the first wager comparison

Open the [offline comparison](../data/candidates/history_drift01/comparison.html#first-price).
Choose **What if Riverlab folded at the first large wager?** Switch policies to compare streets.
Each street shows the recorded contribution above the fold alternative.
The last column compares the two amounts and gives the 95% interval for that difference.
The lower box always compares both policies on paired deals. Use the main sample setting to omit flagged blocks.
The [saved hand view](PRACTICE_REVIEWS.md#first-large-wager-faced) uses the same starting threshold.

### Plan to check the cost of continuing

Use the [first large wager](#plan-for-the-first-large-postflop-wager) and the same frozen paired blocks.
Separate first calls from first raises. A fold has no additional cost.
Compare every complete hand with the immediate fold, including wins and split pots.
A split returns earlier chips and therefore can improve on folding.

For a loss beyond folding, separate the first call price, any extra raise and all payments after that action.
The loser cannot receive an uncalled bet back in these heads-up hands.
Check the payments against the [independent chip ledger](../eval/hunl_progress.py) and the recorded payoff.
Reconcile both reply groups with the earlier [first price report](../data/candidates/history_first_price01/report.json).
Keep gains visible alongside losses. Losing hands alone cannot measure the quality of a decision.

### Where did the additional losses occur?

Against CFR-NLHE, later payments accounted for **48.1%** of the extra chips lost after continuing.
Only 884 of 3,127 losing continuations included a later payment.
Against WizGTO, 331 of 909 losing continuations had a later payment. Those payments accounted for **58.4%** of extra losses.
A later payment can occur on the same street.

The table shows the specialist's contributions in BB per 100 hands across each complete 100,000-hand match.
The three cost columns show positive amounts lost. Subtract them from gains to get the change against folding.
Each figure rounds separately.

| Opponent | First reply | Hands | Gains over folding | First price lost | Extra raise lost | Later chips lost | Net change |
|---|---|---:|---:|---:|---:|---:|---:|
| CFR-NLHE | Call | 5,145 | 94.51 | 31.45 | 0.00 | 30.20 | +32.85 |
| CFR-NLHE | Raise | 1,168 | 44.10 | 4.09 | 7.36 | 9.59 | +23.06 |
| WizGTO | Call | 1,484 | 38.68 | 9.18 | 0.00 | 13.34 | +16.16 |
| WizGTO | Raise | 545 | 41.37 | 1.33 | 2.25 | 4.55 | +33.23 |

Against CFR-NLHE, the paired difference from raise lines was +2.32 BB/100, with a 95% interval from -0.25 to +4.96.
The call difference was -0.38 BB/100, with an interval from -3.11 to +2.34. Both include zero.
Against WizGTO, excluding the nine flagged blocks left +6.95 BB/100 on raises and -2.26 on calls.
The 95% intervals were +3.39 to +10.55 and -5.31 to +0.83 respectively.
The policies can raise on different hands. These figures cannot tell us to raise more often.

Run `.venv/Scripts/python -m eval.history_payments` to reproduce the [payment report](../data/candidates/history_payments01/report.json).
Use [Where losses grew](PRACTICE_REVIEWS.md#where-losses-grew) to trace your own payments.

In the [offline comparison](../data/candidates/history_drift01/comparison.html#first-price), open **What if Riverlab folded at the first large wager?**
Under either opponent, expand **Where losses grew**. The bar splits the additional losses into three costs.
Read the amounts in BB per 100 hands. The percentages show each share of the additional losses.
Change the policy or the sample above to inspect another group.

### Plan for the next wager

Use the same [first large price](#plan-for-the-first-large-postflop-wager) and the [payment ledger](#plan-to-check-the-cost-of-continuing).
Start with all hands where Riverlab faced that price. Keep the first decision even if the bot folded there.
Count at most one more decision per hand. Stop at the next positive price the same player faced.
Separate another raise on the same street from bets and raises on later streets.

Use the [chip settlement calculation](../eval/hunl_progress.py) to replay an immediate fold at each point.
For hands that reached both decisions, the second fold costs the first fold plus all intervening payments.
The change over folding first equals the change over folding second minus those payments.
For hands without another wager, keep the actual change over the first fold.
Use the same paired blocks and sample exclusions. These are historical comparisons. Keep all weights fixed.

### Was folding at the next wager better?

On the 2,002 CFR-NLHE hands that reached another wager, the specialist folded 627 times, called 1,102 times and raised 273 times.
Folding every second wager would have cost another **29.57 BB/100** across all 100,000 recorded hands.
The 95% interval for this difference was +23.16 to +35.89.
This includes all later play and cards. It does not imply that each call or raise was profitable.

| Opponent | Second wager | Hands | Actual | Fold second | Difference |
|---|---|---:|---:|---:|---:|
| CFR-NLHE | Same street | 275 | -2.51 | -10.30 | +7.79 |
| CFR-NLHE | Later street | 1,727 | -17.17 | -38.96 | +21.79 |
| WizGTO | Same street | 147 | +3.91 | -6.38 | +10.29 |
| WizGTO | Later street | 871 | +5.68 | -19.88 | +25.56 |

Amounts use BB per 100 match hands. Rates round separately.
The specialist gained 0.62 BB/100 more than the adaptive policy over folding second against CFR-NLHE.
The paired 95% interval ran from -2.62 to +3.95. The direction remains uncertain.
Against WizGTO the difference was +3.89, with an interval of +0.67 to +7.10.
Removing nine flagged blocks left +3.96, with an interval of +0.78 to +7.25.
The policies reached different second decisions. The comparison cannot isolate the benefit of a single move.

A second decision depends on play after the first one. Selecting these hands uses information unavailable at the first decision.
Never use this selection as an input for the first move.

Run `.venv/Scripts/python -m eval.history_second_price` for the [archived results](../data/candidates/history_second_price01/report.json).
Use [Facing another wager](PRACTICE_REVIEWS.md#facing-another-wager) for personal hand replays.

Open **Facing another wager** under either opponent in the [offline first-wager comparison](../data/candidates/history_drift01/comparison.html#first-price).
Change the policy or sample to compare the same street with later streets.
A hand can appear in both first and second results. Keep these comparisons separate.

### Did the two policies face the same final decision?

Use the frozen [ending transitions](../eval/history_transitions.py) and [verified paired blocks](../eval/history_showdowns.py).
Keep all weights and deals fixed. Compare hands where one policy reached showdown and the other history ended in a fold.
Separate pots below 20 BB from pots of at least 20 BB using matched chips at showdown, including splits.
Count a direct switch only when the deal, seat and every earlier action in this hand match.
Riverlab must call in one history and fold in the other. Both actions must end betting.
Separate river decisions from earlier all-ins, which still depend on later cards.
Report other cases separately when Riverlab continued with betting still open, the opponent folded at the difference,
or play had already changed before the fold.

Check both returns and counts against each ending transition. Include all 200-hand blocks in the rate, including blocks with no switches.
Repeat without flagged blocks. Use the [paired block sampler](../eval/history_metrics.py) for 95% intervals.
Earlier hands can still differ. Use these results only to explain recorded differences, never to fit or select a policy.


Run `.venv/Scripts/python -m eval.history_terminal_pairs` to check the [paired closing results](../data/candidates/history_terminal_pairs01/report.json).
Each rate measures the specialist's change from Adaptive per 100 hands of the entire match.

| Opponent | Showdown pot at least 20 BB versus fold | Direct river switches | River change in BB/100 | 95% interval |
|---|---:|---:|---:|---:|
| CFR-NLHE | 551 | 28 | -0.055 | -0.314 to +0.218 |
| WizGTO | 358 | 18 | -0.100 | -0.360 to +0.139 |

Against CFR-NLHE, the specialist made 17 extra river calls and skipped 11 calls at these prices.
Only four other switches closed betting before the river. In 168 cases, Riverlab continued with betting still open.
In 351 cases, play had already changed before the fold.
Against WizGTO, the specialist made one extra river call and skipped 17.
Removing nine flagged blocks kept all 18 decisions. The contribution changed to -0.102 BB/100.

Across all pot sizes and streets, only 57 direct switches against CFR-NLHE contributed +0.178 BB/100.
The 20 against WizGTO contributed -0.108 BB/100. Both intervals include zero.
These results give little evidence for changing the final call threshold.
The remaining cases select hands by how they ended. Include hands where both histories ended in folds before studying earlier decisions.


### What changed at the first different decision?

Keep every paired hand, including two folds and two showdowns. Group only by facts available when the policies first differ.
Use the first difference in the current hand. Assign the entire paired chip change to that decision, including all later outcomes.
Separate the opponent's changes. Split Riverlab changes by response, including changes in sizing, with both directions shown.
Use two bands based on the pot after a call, or the current pot when checking is free.
Split at 20 BB, independent of the final pot. This definition differs from the showdown comparison above.

Check the original [street and price groups](../eval/deep_report.py), the full and retained [block totals](../eval/history_drift.py),
and the direct closing switches. Include all hands in each sample's denominator.
Check the sum in chips before rounding rates. Use 10,000 complete block resamples per interval.
The comparisons describe recorded hands. Multiple comparisons, prior history, later actions and luck limit interpretation.


Run `.venv/Scripts/python -m eval.history_action_changes` to verify the [first action comparison](../data/candidates/history_action_changes01/report.json).
The table covers decisions where the pot after calling or checking reached 20 BB.
Positive changes favor the specialist. Every rate uses all 100,000 hands against that opponent.

| Opponent | Adaptive to specialist | Hands | BB/100 | 95% interval |
|---|---|---:|---:|---:|
| CFR-NLHE | Check to bet | 206 | +1.39 | -0.15 to +2.98 |
| CFR-NLHE | Fold to raise | 84 | +0.18 | -0.67 to +1.02 |
| CFR-NLHE | All Riverlab changes | 642 | +2.92 | -0.03 to +5.93 |
| WizGTO | Check to bet | 113 | +0.38 | -0.55 to +1.30 |
| WizGTO | Fold to raise | 64 | +3.67 | +1.69 to +5.83 |
| WizGTO | All Riverlab changes | 420 | +3.46 | +0.09 to +6.96 |

The 64 extra raises against WizGTO explain more than the total for this band because other changes lost chips.
Excluding flagged blocks leaves 63 such raises, with +3.77 BB/100 over 98,200 hands.
The earlier shared cache and the number of comparisons limit this finding.
Treat it as a question for a new test with isolated opponent histories. Do not increase raises across opponents.
The same change against CFR-NLHE has an interval that includes zero.


Open [Which move changed first?](../data/candidates/history_drift01/comparison.html#changes).
Select the pot size. Switch between all blocks and the sample without flagged blocks.
Read each row from Adaptive to the large-pot policy. The total counts only hands where Riverlab changed first.
The note below each table covers every pot size. A dash means that no hands matched that group.
Run `.venv/Scripts/python -m eval.history_dashboard` to rebuild the offline comparison.


### Independent replay of changed hands

Use the project's [PokerKit hand controller](../engine/hand.py) to replay both lines for every changed hand in the paired archive.
At the first difference, check the acting seat, prices, board, stacks, available actions and private cards for that seat.
Use PokerKit's actual pot and amount to call to rebuild the response counts and changes, independent of the action parser.
Require legal moves, complete hands and matching payouts. Keep all cards and per-hand actions out of the output.

For the exploratory 20 BB fold-to-raise comparison, divide the result by the opponent's immediate response.
If the opponent folds, the exact gain over folding equals the pot before the raise.
Include all later play for calls and raises. Report the range after omitting one complete block at a time.
This checks sensitivity to a single block. It uses the same archive and provides no independent estimate of future performance.


Run `.venv/Scripts/python -m eval.history_action_replay` for the [replay report](../data/candidates/history_action_replay01/report.json).
The engine reproduced all 7,436 lines across 3,718 changed hands, including opponent changes.
Counts and chip changes matched for all nine types of policy change in both samples and both pot sizes.

| Opponent | Immediate folds | Calls | Raises | Total change | Range after dropping one block |
|---|---:|---:|---:|---:|---:|
| CFR-NLHE | 37 (+1.05) | 37 (-0.57) | 10 (-0.30) | +0.18 | -0.05 to +0.32 |
| WizGTO | 1 (+0.06) | 49 (+4.12) | 14 (-0.52) | +3.67 | +3.22 to +3.86 |

Each entry gives the response count and its contribution in BB/100 across all match hands. Rounding affects totals.
WizGTO folded only once. The gains came mainly from the 49 calls and subsequent play.
CFR-NLHE folded 37 times, but play after calls and raises consumed most of the gain.
Dropping one block can reverse the sign against CFR-NLHE. This range measures sensitivity and differs from a confidence interval.
The response comes after the decision. Never supply it as a feature when predicting whether to raise.


Under **Which move changed first?**, select **20 BB or more**.
The bars below each table show the opponent's replies to raises where Adaptive folded.
Each bar measures the share of replies. The last column shows the contribution across all paired hands.
The block sensitivity range below the bars covers the combined result for these raises.

