# Learning opponent betting patterns

The [local report](../data/candidates/patterns01/results.html) compares two research models.
The previous model uses the first learning experiment's round 1 weights and price01.
The adaptive model adds a network for action returns and showdown equity.
Both play heads-up with 200 big blinds. The app still uses its existing strategy.

## What the bot sees

The model acts on its own cards, public cards, legal bets and public actions.
It also receives 18 statistics from completed hands against the current opponent.
Each statistic counts decisions in a specific situation. Some decisions offer fewer legal moves than others.
For example, the model tracks raises after the opponent checked earlier on that street.
It tracks opening raises, limps, reraises, folds, bet sizes, position and repeated bets across streets.
The profile contains no player name, private opponent cards, final winnings or future cards.

Each test group has two separate histories of 100 hands.
They cover opposite seats on the same 100 deals.
Each Riverlab profile starts empty. The [match runner](../eval/pattern_match.py) keeps the two copies in separate histories.
Riverlab alternates seats within each history. It adds the opponent's actions only after the hand ends.
The first four hands use the previous policy. The model then gradually increases the weight of its adjustment.
The adjustment applies only after the flop appears. Each group resets both bots' opponent histories.
This experiment measures adaptation in short sessions.

### How much does one action change the profile?

The [profile code](../learning/patterns.py) compares each rate with a starting estimate.
For example, the opening raise estimate starts at 54% with a weight of six opportunities.
Two raises in three opportunities give the network an input of `3 × (2 − 0.54 × 3) / (3 + 6) ≈ 0.127`.
This input measures a difference from the starting estimate. It is not a probability.
With no opportunity to open, the input stays at zero.

The weight of the adjusted strategy depends on completed hands, including hands without an opening opportunity.
After four hands, an eligible decision uses 25% adjusted strategy and 75% previous strategy.
After twelve hands, each strategy gets 50%. The formula uses `hands / (12 + hands)` after the initial four hands.
These weights apply to action probabilities. An adjustment can leave a move's probability unchanged.

### Which replies count toward a raise rate?

The [research profile](../learning/patterns.py) counts every postflop reply facing a wager in `raise_bet`.
That includes replies to an all-in, when raising is impossible.
The `check_raise` input uses replies after a check on the same street.
It can count another reply if the opponent faces a further raise on that street.

Suppose a player raises one bet and calls one all-in.
The raw profile count is one raise in two replies, before adjustment toward the starting estimate.
The [Progress screen](PRACTICE_REVIEWS.md#count-chances-to-raise) also shows one raise in one legal opportunity.
More all-ins can lower the first rate even when the player takes every available chance to raise.

### Did counting only legal raises improve the model?

The [deep03 comparison](../learning/legal_raise_fit.py) kept deep01 fixed.
It compared two additions with six weights each. One used the original raise and check-raise rates.
The other counted only legal raises and the first reply after checking on that street.
Each addition changed the predictions by at most 0.10 in their original units.
Both used the same 6,000 training hands and 2,000 separate development hands.
Only 27 of 4,215 replies faced bets that left no room to raise.

| Development opponent | Original deep01 | Original counts with extra weights | Legal counts with extra weights |
|---|---:|---:|---:|
| CFR-NLHE | 0.841302 | 0.843568 | 0.843697 |
| WizGTO | 0.887892 | 0.886407 | 0.886472 |

Lower loss means less error in predicting action values and showdown results.
The legal-count addition missed the required improvement over both alternatives on each opponent.
The [development results](../data/candidates/deep03/result.json) give no estimate of match winnings.
We kept the previous model and stopped fitting after the second unsuccessful candidate.

### Can earlier hands predict later bets?

The [forecast audit](../eval/profile_forecast.py) uses [separate validation games](../eval/forecast_deals.py) with frozen deep01.
Each opponent plays the same 2,400 deals in both seats. Each group contains 100 deals.
Each seat rotation keeps its own public history. Each new group starts with empty histories.
The first four hands contribute to the history only. Hand five is the first scored hand.

Before the hand, convert each centered input back to its estimated rate.
For example, the opening estimate is 0.54 plus one third of the opening input.
Apply this estimate to every matching opportunity in the hand. Add the actions only after recording the estimates.
This follows the prediction order in [River's progressive validation example](https://riverml.xyz/latest/api/evaluate/progressive-val-score/).
The estimates describe the profile statistics directly. The policy also uses cards and betting information.

Use the [binary Brier score](https://scikit-learn.org/stable/modules/generated/sklearn.metrics.brier_score_loss.html).
Square the difference between each estimated probability and the outcome, then average over opportunities.
For example, predicting 25% for a raise costs 0.0625 if the opponent calls and 0.5625 if they raise.
Lower scores indicate better forecasts. Score both raise estimates on the same legal opportunities.
For large pots, the pot after calling must reach 20 big blinds. Folds include responses to all-ins.

The audit samples 24 whole groups with replacement 5,000 times per opponent.
Each sample preserves both seat rotations, their histories and the opportunity counts.
The report gives the middle 95% of differences for each comparison. It makes no correction for multiple comparisons.
These figures measure forecast error only. They cannot establish which move earns more chips.

### Forecast results

The [local report](../data/candidates/forecast01/forecast.json) covers 4,800 hands per opponent.
All 11,034 WizGTO decisions matched their isolated replays. Neither model changed during this check.
The last column subtracts the fixed score from the history score. Negative values favor the history estimate.

| Opponent | Event | Hits / chances | Fixed score | History score | 95% interval for change |
|---|---|---:|---:|---:|---:|
| CFR-NLHE | Open raise | 1,444 / 2,304 | 0.24146 | 0.24085 | −0.00407 to +0.00251 |
| CFR-NLHE | Check-raise | 141 / 1,279 | 0.09818 | 0.10192 | +0.00256 to +0.00494 |
| CFR-NLHE | Large pot fold | 330 / 747 | 0.24675 | 0.25329 | +0.00259 to +0.01008 |
| CFR-NLHE | Large pot raise | 107 / 732 | 0.12549 | 0.12856 | −0.00026 to +0.00568 |
| WizGTO | Open raise | 1,700 / 2,304 | 0.23257 | 0.20254 | −0.03525 to −0.02530 |
| WizGTO | Check-raise | 0 / 1,164 | 0.01440 | 0.00284 | −0.01173 to −0.01138 |
| WizGTO | Large pot fold | 271 / 503 | 0.26033 | 0.25648 | −0.02171 to +0.01169 |
| WizGTO | Large pot raise | 46 / 478 | 0.08754 | 0.08964 | −0.00068 to +0.00486 |

History helped predict WizGTO opening raises. Its check-raise count covers only this sample.
WizGTO raised in 69 of 2,030 legal postflop opportunities overall, including 46 of 478 large pots.
Applying one overall raise rate to every pot missed that difference.
Using legal counts alone changed the large-pot forecast from 6.37% to 6.46%. The observed rate was 9.62%.

Against CFR-NLHE the mean large-pot fold forecast was 44.20%. The observed rate was 44.18%.
Despite this close average, the history estimates produced more error per decision than the fixed 43% rate.
Avoid treating the session average as a reliable forecast for one large wager.
These results describe these local versions against deep01. They do not describe human players.

### Did the call price improve forecasts?

Splitting earlier replies by price reduced fold forecast errors for both opponents compared with pooling all prices.
The [audit](../eval/price_forecast.py) used 9,600 fresh validation hands against frozen deep01. We set the rule before play and tuned nothing.

Call price equals the amount to call divided by the pot after calling.
A half-pot bet gives a 25% price. For example, betting 50 into 100 makes the price 50 / 200.
See [GTO Wizard, Mathematical Misconceptions in Poker](https://blog.gtowizard.com/mathematical-misconceptions-in-poker/) for background.
Exactly 25% counts in the higher band.

| Opponent | Folds / chances below 25% | Folds / chances at 25% or more |
|---|---:|---:|
| CFR-NLHE | 7 / 71 | 339 / 711 |
| WizGTO | 8 / 70 | 223 / 373 |

Each of 24 blocks kept separate public histories for each opponent and seat rotation.
The first four hands built history only. The audit added postflop replies to bets after each hand, including small pots.
The pooled forecast used both bands. The price forecast used only the current band.
Both started with 43% for folds and 12% for raises. Each starting rate carried the weight of eight opportunities.

Scoring started on hand five and required at least 2,000 chips in the pot after calling.
Fold chances included all-ins. Raise chances required a legal raise.
Lower Brier scores mean less error. Negative differences favor price bands.

| Opponent | Event | Fixed | Pooled | Price | Price − pooled | Paired 95% interval for price − pooled | Price − fixed |
|---|---|---:|---:|---:|---:|---:|---:|
| CFR-NLHE | Fold | 0.24684 | 0.25300 | 0.24881 | −0.00419 | −0.00843 to −0.00015 | +0.00196 |
| CFR-NLHE | Raise | 0.11813 | 0.11839 | 0.12000 | +0.00161 | −0.00006 to +0.00299 | +0.00188 |
| WizGTO | Fold | 0.25790 | 0.26824 | 0.24237 | −0.02588 | −0.03757 to −0.01566 | −0.01554 |
| WizGTO | Raise | 0.09290 | 0.09630 | 0.09435 | −0.00195 | −0.00423 to +0.00005 | +0.00145 |

The audit resampled whole blocks 5,000 times, keeping both seats and all forecasts together.
The intervals are exploratory. Both raise intervals above include zero. All four price-minus-fixed intervals also include zero.
These results cannot show that price caused the folds or that better forecasts increase winnings.

Run this CUDA command from the project root to verify the [saved report](../data/candidates/price_forecast01/report.json).

~~~powershell
.venv\Scripts\python.exe -u -m eval.price_forecast
~~~

### Where did the large-pot raises occur?

The [replay validation](../eval/check_raise_review.py) groups legal raise opportunities from the original `forecast01` sample by the preceding action.
Each row covers hands five through 100 in each history. A call would bring the pot to at least 20 BB.

| Opponent | After checking | Other chances to raise | All chances |
|---|---:|---:|---:|
| CFR-NLHE | 21 / 217 | 86 / 515 | 107 / 732 |
| WizGTO | 0 / 117 | 46 / 361 | 46 / 478 |

The second column counts raises immediately after checking and facing a bet.
The third includes replies to raises and opening bets faced without checking.
These groups differ in cards and action history. Zero observed raises cannot rule out a future raise.
The [check-raise filter](PRACTICE_REVIEWS.md#compare-check-raises-by-pot-size) applies this distinction to your saved hands.

The pot size changes between the two players' decisions. CFR-NLHE check-raised 141 times after warm-up.
Only 21 opportunities met the 20 BB threshold **before** its raise. Another 61 crossed it **after** the raise.
Across all 141 responses, deep01 folded 83 times, called 48 times and raised again 10 times.
Among the 82 responses at 20 BB or more, it folded 56 times, called 22 times and raised again four times.
Use [Facing check-raise](PRACTICE_REVIEWS.md#review-your-response-to-a-check-raise) to study this second decision.
The counts alone cannot tell us whether deep01 folded too often.

### What happened when we replaced the response?

The [replay audit](../eval/check_raise_cost.py) found 82 distinct hands with these 82 large-pot decisions.
It reproduced the original moves, cards and payouts with frozen deep01 and local CFR-NLHE.
It then tried a call and a fold from each decision. Both bots played out any remaining actions.
Only the recorded actions updated the history for the next hand.

| Recorded response | Hands | Recorded result minus folding, BB | Calling minus recorded result, BB |
|---|---:|---:|---:|
| Fold | 56 | 0.00 | −696.33 |
| Call | 22 | +459.86 | 0.00 |
| Raise | 4 | +139.64 | −13.75 |
| Total | 82 | +599.50 | −710.08 |

Calling instead of folding gained chips on 12 deals and lost chips on 44.
Trying to recover every missed winner by calling would have reduced the total on these deals.
The four raises give little information about raising in other situations.

The [local report](../data/candidates/forecast_check_raise01/report.json) includes each replay and the differences in total big blinds.
Resampling 24 groups 5,000 times gave a middle 95% range of +113.14 to +1,190.24 BB against always folding.
These sample totals include subsequent decisions and the specific cards. They are not expected values or win rates.
This follow-up reuses the forecast sample. Keep it separate from training and policy selection.

### Why did replacing folds with calls cost so much?

The [GPU breakdown](../eval/check_raise_breakdown.py) examined 42,179 possible boards across the same 82 decisions.
It compared calling with folding, including the four situations where Riverlab originally raised.
Each row groups hands by the original move. The amounts are total big blinds.

| Original move | Hands | Average with no more bets | Effect of recorded cards | Effect of later play | Call minus fold |
|---|---:|---:|---:|---:|---:|
| Fold | 56 | −278.30 | −6.19 | −411.84 | −696.33 |
| Call | 22 | +389.60 | +20.89 | +49.37 | +459.86 |
| Raise | 4 | +94.13 | +11.76 | +20.00 | +125.89 |
| All | 82 | +205.43 | +26.46 | −342.47 | −110.58 |

1. Keep both simulated hands fixed. Average the player's share across every possible finish. Count ties as half.
2. Multiply that share by the pot after calling. Subtract the call price. Assume neither player bets again.
3. Replace the average share with the share on the recorded board. The difference measures the effect of the cards.
4. Restore all subsequent decisions in the call replay. That difference includes later payments and folds by either player.

Across the 56 recorded folds, subsequent play changed 21 payouts. Its total effect was −411.84 BB.
The arithmetic uses the opponent's actual cards for retrospective analysis only. Riverlab did not know those cards when acting.
The [per-hand results](../data/candidates/forecast_check_raise_breakdown01/report.json) use 1,980 units per chip to avoid rounding ties.
The three components add to the call result relative to folding. They cannot identify the best alternative on later streets.

### Practice these 82 decisions

Open the [local check-raise workbook](../data/candidates/forecast_check_raise_lessons01/index.html).
It contains 42 flop, 13 turn and 27 river decisions. Start on the river to remove future bets.

1. Subtract your bet from the opponent's raise. Open the first question to check your price.
2. Choose a response. Open the second question to compare the recorded result with calling and folding.
3. Open the final question to reveal the simulated opponent's cards and the payout calculation.

The [workbook generator](../eval/check_raise_lessons.py) separates later bets from the effect of folding.
For the 56 original folds, later matched payments accounted for −363.29 BB of the −411.84 BB change.
Later folds changed Riverlab's share of the existing pots by another −48.55 BB.
This calculation excludes returned chips. For a split pot, it credits half of the original pot to each player.
Neither player saw the other's cards during the simulations. Keep the workbook out of model training.

### How much did one continuation matter?

The [continuation audit](../eval/check_raise_futures.py) holds each player's two cards and the visible board fixed.
It reconstructs the public history up to the check-raise. It then makes Riverlab call.
For each flop or turn decision, the audit draws 128 new finishes and new random action choices.
For the 27 river decisions, a call ends the hand. The comparison uses the exact payout once per decision.
Only actual hands enter the profile for subsequent decisions. The simulations do not update either model.

The raw estimate is the average call payout minus folding. The adjusted estimate uses three steps.

1. Average the payout over all possible remaining boards with no further bets. Subtract the fold result.
2. For each simulated board, subtract the no-bet payout on that board from the simulated result.
3. Add the average difference from step two to the exact amount from step one.

This uses a [control variate](https://math.nyu.edu/~goodman/teaching/MonteCarlo20/week12/Week12.pdf#page=1),
a comparison with a known average that can reduce simulation noise. The multiplier stays at one.
We report both estimates because this adjustment can also increase noise.
The simulation standard error measures uncertainty from sampling future cards and actions on these fixed hands.
It excludes uncertainty about which opponents, hands or check-raises a new match will contain.

The [local results](../data/candidates/forecast_check_raise_futures01/report.json) cover 7,040 simulated continuations.
Every column below compares calling with folding. The original move only defines the group of hands.
Amounts are total big blinds across the indicated hands. They are not rates per 100 hands.

| Original move | Hands | Single replay | New draws, raw | New draws, adjusted | Adjusted simulation standard error |
|---|---:|---:|---:|---:|---:|
| Fold | 56 | −696.33 | −613.50 | −615.02 | 17.50 |
| Call | 22 | +459.86 | +445.39 | +432.40 | 15.87 |
| Raise | 4 | +125.89 | +111.19 | +112.40 | 3.29 |
| All | 82 | −110.58 | −56.92 | −70.22 | 23.19 |

Across the 56 folds, later play cost an estimated 336.72 BB beyond the 278.30 BB cost without further bets.
The single replay gave a larger loss. The new draws still favor folding over calling across those specific hands.
They do not prove that every fold was correct. They also cannot compare a call with a raise.
The adjustment reduced the overall simulation standard error from 26.26 to 23.19 BB.

### How did the opponent's bets change the river decision?

Weighting the opponent's hands changed the preferred move from call to fold in 10 of 27 river check-raises.
The weighted estimates disagreed with deep01 on 4 of 25 calls or folds.
The comparison left 2 raises unscored because it only valued calling and folding.

The [diagnostic](../eval/check_raise_ranges.py) used deep01's cards and the board to identify 990 legal opponent hands per decision.
Each hand started with equal weight.
For each hand, the diagnostic multiplied the pinned CFR-NLHE policy probabilities of the opponent's actions through the raise.
It then scaled the weights to sum to one. See [University of Alberta, Figure 5](https://poker.cs.ualberta.ca/publications/AIJ02.pdf#page=20).
It excluded the opponent's actual cards, later actions and payouts.

The table shows the four disagreements. Values show the expected gain from calling instead of folding in big blinds (BB).
Positive values favor calling.
These estimates apply to individual decisions. They do not measure win rate.

| Deal | deep01 cards | Board | deep01 move | Equal weights, BB | Policy weights, BB | Weighted choice |
|---|---|---|---|---:|---:|---|
| 3201000000:990 | 7h Ah | Jh 2s 2c 8c Ac | Fold | +35.16 | +1.27 | Call |
| 3201000014:862 | Ah Qs | Tc Kc Qh 8d 2c | Fold | +18.20 | +6.00 | Call |
| 3201000017:47 | 6d Ac | 3d 8s Jc 9c 3c | Fold | +4.86 | +0.11 | Call |
| 3201000018:1250 | Kd Jc | 2d 5d 6d 6s Qd | Call | +42.69 | −3.83 | Fold |

The raw report is at [`data/candidates/forecast_check_raise_ranges01/report.json`](../data/candidates/forecast_check_raise_ranges01/report.json).
Run this command from the project root with CUDA to verify the report.
It checks the inputs and rebuilds the rows and summary from all 27 signed checkpoints.

~~~powershell
.venv\Scripts\python.exe -u -m eval.check_raise_ranges
~~~

### What can one recorded move hide?

On deal `3201000003:481`, deep01 folded. The weighted estimate favored folding by 8.24 BB.
Yet deep01 gave calling a **69.68% probability**. That produced the largest partial expected cost, **5.74 BB**.

The [replay](../eval/check_raise_mix.py) reproduced all 27 moves using the original random draws.
It compared deep01 with its baseline before the large-pot specialist. Both used the same cards and public histories.
Of 25 recorded calls or folds, 4 disagreed with the weighted choice. Those moves cost an estimated 11.22 BB.
Only one had probability below 50%. On `3201000000:990`, deep01 gave folding a 46.60% probability.

Let `D` equal the weighted value of calling minus folding in BB.
The replay calculates each policy's partial expected cost per decision with this formula.

`P(fold) × max(D, 0) + P(call) × max(−D, 0)`

Raises keep their probability. The calculation leaves raises unpriced and never rescales the call or fold probabilities.

| Decisions | Baseline cost, BB | deep01 cost, BB | Change with specialist, BB |
|---|---:|---:|---:|
| All 27 | 17.8273 | 17.6587 | −0.1686 |
| 25 recorded calls or folds | 17.1341 | 17.1888 | +0.0547 |

The two decisions where deep01 raised explain the reversal. Both had lower partial costs with the specialist.
These figures cannot establish a win rate or show which strategy plays better.
[GTO Wizard, The Three Laws of Indifference](https://blog.gtowizard.com/the-three-laws-of-indifference/) explains mixing between equal-value actions.
This replay gives no evidence that deep01 plays an equilibrium strategy.

Run this command from the project root with CUDA to verify the [local report](../data/candidates/forecast_check_raise_mix01/report.json).

~~~powershell
.venv\Scripts\python.exe -u -m eval.check_raise_mix
~~~

### What were the two recorded raises worth?

The mix analysis left two raises unpriced. The table measures expected value in BB from the original river decision.
Deep01 raised to 96.30 BB on practice hand 5 and 20 BB on hand 8.
The last three rows use those raises with hypothetical responses to a further raise.

| Plan | Hand 5, BB | Hand 8, BB |
|---|---:|---:|
| Fold now | 0.00 | 0.00 |
| Call now | +74.17 | −4.00 |
| Raise, then fold to any reraise | +92.63 | −1.42 |
| Raise, then call any reraise | +133.30 | −10.08 |
| Raise, then choose by reraise size | +133.30 | −1.42 |

The audit weights each reply by its probability. The last plan compares calling and folding separately for each public reraise size.
See [GTO Wizard, How to solve toy games](https://blog.gtowizard.com/how-to-solve-toy-games/) for background on weighting calls and folds.

**Hand 5.** CFR-NLHE translated all 1,980 reply queries across 990 possible hands and both card orders.
The [policy lookup](../data/validation/hunl01/cfr/src/blueprint/average.py#L194-L214) used substitute entries because it found no exact matches.

**Hand 8.** All 1,980 reply queries found exact matches. Deep01 risked 16 BB to win 16 BB with almost zero pot share.
A pure bluff needs 50% folds to break even. CFR-NLHE folds only 45.56% of the time here.
Folding beats the sampled bluff against this model.

These two estimates cannot establish the value of the full deep01 policy, optimal play or a win rate.
The quiz still scores only calls and folds.

Run this CUDA command from the project root to verify [`data/candidates/river_reraise01/report.json`](../data/candidates/river_reraise01/report.json).

~~~powershell
.venv\Scripts\python.exe -u -m eval.river_reraise
~~~

## Training

The first fit uses 20,000 earlier training deals. It reconstructs each profile in chronological order.
Each of three additional rounds generates 1,000 fresh hands per opponent with the preceding network.
The simulator replays alternate calls, folds, checks and moderate bets or raises on the same deal.
Only the actual line updates the profile. The trainer increases the weight of groups with missed returns on losses.
It trains on both wins and losses to limit bias from the final result.

The fourth refinement keeps the main direction of variation across training profiles.
It computes this direction from training examples without opponent names.
It removes history from a random 20% of examples during fitting.
The final network stores the projection in the input weights.

The training pool contains 26,000 hands. Of these, 20,852 contributed to fitting and 5,148 to development.
The final fit uses 17,556 decisions. The development set contains 4,337 decisions.
The model selection score combines squared errors in relative action returns with a showdown prediction loss.
Development compares all five versions on the same decisions. Lower scores are better.
Development scores help select a version. They do not measure chips won.

The [selection record](../data/candidates/patterns01/selected.json) records every score.
The [history audit](../data/candidates/patterns01/audit.json) checks inputs, closing calls, folds and scores.
The training code never reads the new match results.

## Comparing models

Each opponent faces each model on the same 50,000 fresh deals, played from both seats.
The match uses the validation flop partition. Training and development use separate groups from the training partition.
The paired analysis subtracts the previous model's chips from the adaptive model's chips for each block.
The 95% intervals resample entire blocks 10,000 times. This preserves dependencies within a history.
Results describe the two local opponents under this match format. They cannot establish performance against humans.

A separate control uses the first 50 blocks per opponent, or 10,000 hands each.
The [control](../eval/pattern_control.py) sets all 18 profile inputs to zero.
Zero represents the starting estimates. It does not describe an opponent who always checks or folds.
Both versions keep the same network and increase its weight with the hand count.
The comparison measures the added value of observed betting patterns under that schedule.
The control reuses a subset of the comparison deals. It does not provide independent confirmation.

## Local files

- learning/patterns.py computes public profiles and action probabilities.
- learning/pattern_train.py trains the initial network and three successive networks.
- learning/pattern_refine.py reduces profile noise before freezing the selected network.
- eval/pattern_match.py records the paired games and enforces stable input fingerprints.
- eval/pattern_report.py checks deals, chip totals, seat order and profile warmup.
- eval/pattern_audit.py checks the saved training records against public histories.
- eval/pattern_control.py repeats the short comparison with neutral profile inputs.
- data/candidates/patterns01/r4/model.pt contains the selected network. It requires the previous model.
- data/candidates/patterns01/holdout contains the complete action histories.

Run from the project root with the original local opponents and model assets.
The following commands recheck existing outputs. They do not fit or deploy weights.

~~~powershell
.venv/Scripts/python -m pytest -q tests/test_patterns.py tests/test_cycle.py
.venv/Scripts/python -m eval.pattern_audit
.venv/Scripts/python -m eval.pattern_report --once
~~~

A PAUSE file inside data/candidates/patterns01 stops the workers at block boundaries.
The adaptive match used two CFR-NLHE workers and three WizGTO workers.
For an interrupted worker, run the matching command with the original worker number and count.
For example, the first CFR-NLHE worker uses the following command.

~~~powershell
.venv/Scripts/python -m eval.pattern_match adaptive cfr 0 2
~~~


## Two further candidates

The follow-up trainer ran two more rounds against both opponents on 3,200 additional simulated training and development hands.
Each round added 1,000 fitting hands and used 600 fresh development hands.
The trainer kept the main match weights fixed. No hand from the main match entered these rounds.
A successor had to reduce prediction error, outperform its neutral version and maintain showdown accuracy.
The first successor reduced overall error but failed the other checks.
The second successor increased overall error. Two consecutive failures stopped the loop.

The [follow-up results](../data/candidates/patterns01/successors/summary.json) record both decisions.
The stored networks remain research candidates. The playable bot did not change.

## Control results

| Opponent | Neutral inputs, BB/100 | Observed inputs, BB/100 | Change in BB/100 | 95% interval |
| --- | ---: | ---: | ---: | --- |
| CFR-NLHE | -2.89 | -0.85 | +2.04 | -4.47 to +9.46 |
| WizGTO | +40.89 | +48.54 | +7.65 | -2.48 to +17.81 |

The two intervals include zero. These tests cannot attribute the whole improvement to opponent tracking.

### Main match consistency

The [audit](../eval/pattern_report.py) found one warm-up hand where WizGTO changed its move first.
The deal was 2814000134:20, in block 134. After the same limp, WizGTO checked once and raised once.
That block falls outside the control, which used blocks 0 through 49.
Both versions of our model used the same starting policy during warm-up.
The report includes the original paired result and the result after excluding the entire block.
The check covers the first four hands per history. It cannot rule out later discrepancies.


## Final paired results

| Opponent | Previous BB/100 | Adaptive BB/100 | Change | 95% interval for change | Adaptive hands won |
| --- | ---: | ---: | ---: | --- | ---: |
| CFR-NLHE | -18.45 | -13.31 | +5.15 | +1.24 to +9.12 | 50,554 |
| WizGTO | +43.98 | +57.96 | +13.98 | +10.10 to +17.89 | 62,704 |

Each model played 100,000 hands against each opponent. Changes use unrounded scores.
Excluding block 134 increased the WizGTO change from +13.98 to +14.00 BB/100.
The adaptive model won more than half its hands against CFR-NLHE but lost chips overall.
The [loss export](../data/candidates/patterns01/losses.csv) contains 85,398 hands.
The [action breakdown](../data/candidates/patterns01/differences.json) groups hands by the first different move.
These groups include subsequent choices and card luck. They do not establish the value of a move in isolation.

