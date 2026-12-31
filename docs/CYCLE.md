# Local heads-up learning experiment 01

Open [the review](../data/candidates/cycle01/review.html) on the training PC.
The [short dashboard](../data/candidates/cycle01/results.html) also shows the progress of the starting matches.

## What ran

The fixed starting policy was price01. It combines the previous heads-up models and the price calibrator.
It is a research model. The game still uses its existing weights.

Each local opponent played 100,000 hands at 200 big blinds per player.
The engine used 50 and 100 chip blinds. One big blind equals 100 chips.
Both opponents saw the same 50,000 deals. The engine swapped seats for the second hand of each deal.
The game engine controlled betting. CUDA calculated equity, the expected share of a showdown pot.
The comparisons used the offline releases pinned in eval/hunl_rivals.py.
The CFR-NLHE release was v0.5.5. The local WizGTO adapter used the same strategy with a faster hand evaluator.
The adapter restarts opponent history every 100 deals and separates each model and seat order.
These results apply to this match format. They do not estimate performance against humans.

| Opponent | Hands won | Ties | Hands lost | Net BB/100 | 95% interval |
| --- | ---: | ---: | ---: | ---: | --- |
| CFR-NLHE | 46,135 | 1,233 | 52,632 | -12.00 | -19.57 to -4.54 |
| WizGTO | 60,124 | 728 | 39,148 | +42.78 | +37.01 to +48.47 |

The audit checks the seat pairs, deal identities, flop groups and chip ledger.
It exports [losing hands](../data/candidates/cycle01/losses.csv) with the actual action sequences.
A hand can lose chips even when its last call saved expected value.
For example, folding instead of every closing river call would have cost another 49,296.21 big blinds against CFR-NLHE.
That comparison uses the actual price at each decision. It excludes changes in later opponent behavior.

Use [audit.json](../data/candidates/cycle01/audit.json) for the raise breakdown.
It distinguishes an opening all-in bet from a raise over an existing bet.
The broader vs_raise field in benchmark.json includes both.

## How the bot learns

1. Each round generates 2,500 new training deals per opponent with the current research leader.
2. The trainer checks which actions would have earned more chips on the same simulated hand.
3. It compares folding, calling or checking, and the smallest available moderate bet or raise.
4. The simulator continues each branch to a final result. Only the actual hand updates opponent history.
5. The trainer measures missed returns in lost hands. It increases the weight for each affected group.
6. It gives extra weight to decisions against raises. It includes wins, ties, folds and losses.
7. The next network starts from the previous network. It trains on all training rounds so far.
8. A separate set of flop groups selects the training epoch. The model with the lowest development loss wins.
9. The new network adjusts the price01 move probabilities. The starting model and game files stay intact.

The small network uses 21 inputs from the acting player's visible state.
It predicts two action returns and the probability of winning a showdown, counting ties as half.
Action returns use the pot plus the call amount as the unit. The trainer limits them to two units in either direction.
The learner uses simulated final cards only for targets. A single replay cannot prove a move was wrong.
The learned adjustments can affect priced decisions after the flop and free river decisions.
They cannot change the opening strategy. The opponent's name never enters the network.

The trainer uses the training flop partition. The benchmark and paired tests use validation flops.
Their seeds differ. No benchmark or test hand enters the training set.
The benchmark informed the choice of problem areas. Keep the separate test partition for future release tests.

## Selection and stopping

Each initial comparison uses 2,400 hands per model per opponent.
Both changes must exceed zero to trigger a second comparison on 4,800 new hands per model per opponent.
Both changes must also exceed zero there to select a new research leader.
A failed candidate still supplies network weights for the next fit. The current leader continues generating hands.
The loop stops after three consecutive failed rounds or six total rounds.
If a new leader exists, the loop compares it with price01 on 10,000 additional hands per opponent per model.

The intervals use 10,000 bootstrap samples. Each sample draws complete 200-hand groups with replacement.
For model comparisons, each group contains matching deals and seats for both models.
The intervals describe individual comparisons. Repeated selection can favor a lucky result.
The loop never deploys a model. Require independent confirmation before changing game weights.

### Why the loop kept round 1

Each row compares a candidate with the research leader at that time.
The figures show the candidate's change in big blinds per 100 hands. Positive values favor the candidate.

| Round and decision record | Compared with | CFR-NLHE | WizGTO | Decision |
| --- | --- | ---: | ---: | --- |
| [1](../data/candidates/cycle01/round01/decision.json) | price01 | +15.60 | +8.53 | Repeat on fresh deals |
| 1 repeat | price01 | +2.73 | +16.44 | Select round 1 |
| [2](../data/candidates/cycle01/round02/decision.json) | Round 1 | -31.36 | -1.49 | Keep round 1 |
| [3](../data/candidates/cycle01/round03/decision.json) | Round 1 | -14.69 | +9.62 | Keep round 1 |
| [4](../data/candidates/cycle01/round04/decision.json) | Round 1 | -17.75 | +20.07 | Keep round 1 and stop |

Rounds 3 and 4 gained against WizGTO but lost ground against CFR-NLHE.
The [selection rule](../learning/cycle_loop.py) required a positive estimate against each opponent before a repeat.
It did not require a positive lower limit for the 95% interval.
Only round 1 reached the repeat. The [final comparison](#final-results) used a separate sample.

## Historical recovery

The [verification record](../data/candidates/cycle01/verified.json) marks this experiment complete. No recovery is pending.
The [trainer](../learning/cycle_loop.py) requires CUDA before it checks the pause marker.

Run commands from the project root with the existing virtual environment and local opponent assets.
Run one trainer at a time. The trainer checks a local lock and file fingerprints.
Use the same code and assets when resuming. Keep the experiment directory intact.

To pause, create the marker. Workers stop at block boundaries.

~~~powershell
New-Item -ItemType File -Path data/candidates/cycle01/PAUSE
~~~

To resume, remove only that marker. Run each remaining command in a separate terminal as needed.

~~~powershell
Remove-Item -LiteralPath data/candidates/cycle01/PAUSE
.venv/Scripts/python -u -m learning.cycle_loop
.venv/Scripts/python -u -m eval.cycle_report
.venv/Scripts/python -u -m eval.cycle_review --watch
~~~

The initial benchmark is complete. These commands recheck the results without starting new match workers.

~~~powershell
.venv/Scripts/python -m eval.cycle_audit
.venv/Scripts/python -m eval.cycle_verify
.venv/Scripts/python -m eval.cycle_deltas
node eval/wiz_cycle.cjs --verify
.venv/Scripts/python -m pytest -q tests/test_cycle.py tests/test_price_model.py tests/test_hunl_paired.py
~~~

The verification script checks the completed rounds and writes verified.json.
It checks the chip ledger, comparison results, training labels and selection decisions.
It also checks all folding and closing river call alternatives against the ledger.

After final confirmation, cycle_deltas writes action_changes.json.
Each key lists the street, the old move and the new move at the first difference.
The simulator groups every bet size and raise size under wager.
The changes include later choices and card luck. They describe this sample only.

The benchmark seed starts at 2701290000. Training starts at 2710001000.
Initial paired tests start at 2720001000. Final confirmation starts at 2730000000.
The output directory is data/candidates/cycle01. Each round saves model.pt, fit.json and decision.json.
Training logs contain simulated hands. Keep these files local.

## Final results

The runner stopped after round 4. Rounds 2 through 4 failed the initial comparison.
The trainer simulated 20,000 hands. It tried 22,368 alternative moves and checked 10,951 terminal options against the ledger.
The round 4 fit used 10,710 decisions. It reserved 2,657 development decisions.
Round 1 remained the research leader. Its fit used 2,719 decisions and reserved 662 development decisions.
The four initial comparisons used 38,400 hands. The single repeat used 19,200. Final confirmation used 40,000.
These 97,600 hands include both models and both opponents.
Adding 200,000 starting match hands and 20,000 training hands gives 317,600 complete hands, excluding replay branches.

| Final 10,000 hands per model and opponent | price01 BB/100 | Round 1 BB/100 | Change | 95% interval for change |
| --- | ---: | ---: | ---: | --- |
| CFR-NLHE | -30.93 | -20.97 | +9.96 | -4.59 to +24.95 |
| WizGTO | +29.27 | +37.20 | +7.93 | -5.86 to +22.33 |

Both estimates favor Round 1. Both intervals include zero. The playable model has not changed.
The final comparison used new deals. Compare scores within the same table.

One approach deserves another test. Against CFR-NLHE, Round 1 sometimes folded on the flop where price01 called.
The 124 such hands contributed +4.20 BB/100 across the final sample.
Against WizGTO, the same change on 48 hands contributed -8.54 BB/100.
The [follow-up experiment](PATTERNS.md#control-results) used observed betting frequencies against the same two opponents.
Its control left the contribution of those frequencies uncertain.
These small groups include luck and later decisions. They cannot establish an optimal play.

See [verification totals](../data/candidates/cycle01/verified.json) and [first differing moves](../data/candidates/cycle01/action_changes.json).

