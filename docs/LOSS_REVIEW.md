# Riverlab loss review and new model

The new version reduced losses on large pots. The active bot still uses its previous settings.
This experiment covers two local opponents at 200 big blinds (BB). Each BB is 100 chips.

## Where the bot lost chips

The first audit checked payouts for 60,000 hands across three versions.
This table uses the previous trained version only. It played 10,000 hands against each opponent.

| Previous trained version | CFR-NLHE v0.5.5 | WizGTO |
|---|---:|---:|
| Hands lost | 5,210 | 3,712 |
| Lost entire stack | 64 | 107 |
| Won entire opposing stack | 33 | 40 |
| Final river calls | 625 | 463 |
| Value of those calls relative to folding, BB | +1,135.24 | -5,273.96 |
| Hands using the fallback at least once | 6,372 | 2,323 |
| Net BB in those hands | -6,586.42 | -29,797.89 |

The fallback estimates the chance of winning against random cards.
WizGTO bets selectively. After repeated bets, its cards tend to be much stronger than random cards.
The bot also exposed too much of its stack by raising marginal hands.
Large losses occurred frequently in hands that used the fallback. This association alone cannot identify the action at fault.

For a final call, folding gives up the chips already invested. Only the remaining call is at risk.
The audit adds the prior investment to the final net payoff to measure the difference.
It includes calls that won or tied. A losing call can still be correct given the available information.

## Two examples from the original benchmark

The following comparisons hold the previous actions fixed. They compare a call with a fold on the river.
The required share of the final pot counts a tie as half a win. The simulation charges no fee.

| Opponent | Riverlab cards | Board | Call in chips | Required | Random estimate | New estimate | Result of calling vs folding |
|---|---|---|---:|---:|---:|---:|---:|
| WizGTO | Ad 8c | 7d 2h 2s Kc Ts | 10,683 | 26.71% | 45.91% | 6.13% | -106.83 BB |
| CFR-NLHE | Kh Jd | Kd 7d 4s Ac 6c | 14,780 | 36.95% | 77.07% | 21.24% | -147.80 BB |

For WizGTO deal `831290717:19592`, the opponent bet on the flop, turn and river.
For CFR deal `831290717:38998`, Riverlab bet 3,480 on the river. CFR raised all-in.
The new estimate favors folding in both examples. These examples illustrate the calculation.
They do not establish whether the new model makes money.

## How the estimates changed river calls

The [replay](../eval/price_river.py) used the first river wager Riverlab faced in each hand from the trained pilot.
It kept decisions with multiple legal moves where the previous policy used the equity fallback.
Both estimates used the same rule. Call if the estimated pot share covers the price. Otherwise fold.
These hypothetical calls can differ from the recorded moves. The rule excludes raises.

| Opponent | Eligible decisions | Random estimate calls | New estimate calls | Net decrease | Losing calls avoided | Winning calls missed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| CFR-NLHE | 1,313 | 1,028 | 766 | 262 | 197 | 65 |
| WizGTO | 890 | 748 | 173 | 575 | 555 | 16 |

Against WizGTO, the new estimate made 575 fewer calls. The last two columns account for 571 changes.
The [saved counts](../data/candidates/price01/river.json) omit tied calls that became folds and folds that became calls.
The difference of four is the net effect of those two groups. Their separate counts remain unknown.

For future reviews, count changes in both directions. Split each direction into wins, losses and ties.
Subtract the number of folds that became calls from the number of calls that became folds.
Keep this replay separate from the fresh matches below, where later actions can change.

## Training

The original results guided the choice of situations to study. The training program reads fresh simulated games.
It draws 6,000 hands against the released CFR strategy and 3,600 against WizGTO.
All 9,600 deals belong to the training partition. No benchmark cards, final test boards or real player data enter training.

The GPU model learns to estimate the chance of winning if both players check to showdown.
The training label uses the completed simulated board and both hands, even after folds.
The model inputs contain only the current player's estimate against random cards and visible betting information.
The model never receives the opponent name, opponent cards, future board, chips won or deal identifier.
It uses bet size, prior aggression, position, call price and street. One input detects bets near 60% of the pot.
That size is common for WizGTO, so the model may perform differently against a frequent bluffer using that size.

The network trained for 100 passes on the RTX 5070 Ti.
It used 4,256 decisions on 968 flop groups. I reserved 1,027 decisions on 244 separate groups for development.
The average squared prediction error fell from 0.248 to 0.104 against WizGTO and 0.204 to 0.188 against CFR.
These scores measure prediction quality. Match results measure chip profit.

## Fresh paired matches

Each version played the same new deals from both seats. The comparison used the previous trained bot as the baseline.
I changed only postflop fallback decisions facing a wager.
The candidate uses the new estimate and revised rules for folding, calling and raising.
The observed match difference includes both changes. Each test verified the final chip balance independently.

| Opponent | Hands each | Previous BB/100 | New BB/100 | Difference | 95% interval for difference | Full stack losses |
|---|---:|---:|---:|---:|---:|---:|
| CFR-NLHE | 10,000 | -55.20 | -14.31 | +40.88 | -7.61 to +83.68 | 64 to 15 |
| WizGTO | 2,000 | -303.65 | +33.77 | +337.42 | +260.96 to +412.98 | 33 to 2 |

BB/100 means big blinds earned per 100 hands. Numbers use unrounded results before display.
The fresh deal sample differs from the original audit. The report resamples paired blocks of 100 deals 20,000 times.
The WizGTO pilot has only ten blocks. Its improvement looks large, but the new profit interval includes zero.
The CFR improvement interval also includes zero. Neither match establishes reliable profitability.
WizGTO adapts within each block. Its time budget can affect repeated runs.

## Files

- [Original loss breakdown](../data/validation/hunl01/pilot/losses.json)
- [River examples and costs](../data/candidates/price01/river.json)
- [Training metrics](../data/candidates/price01/fit.json)
- [New model](../data/candidates/price01/price.pt)
- [Paired results](../data/candidates/price01/results.json)

Run `.venv/Scripts/python -m eval.price_report` to verify the fresh results.
Run `.venv/Scripts/python -m eval.loss_audit` to rebuild the historical breakdown.
Run `.venv/Scripts/python -m eval.price_river` to repeat the historical river comparisons.
Keep the candidate offline until it passes larger matches and tests against opponents with different bluff frequencies.

