# Human tendencies after a hand

Use `learning.opponents.tendencies(history)` after a hand. Pass one ordered list of engine HistoryItem dictionaries.
Each dictionary needs seat, street, token and add. The engine uses blinds of 50 and 100 chips.
Seat 0 posts the big blind. Seat 1 posts the small blind.
The function compares the last action of each active seat with human decisions in similar situations.
It returns a short message if the model or history is missing. It reads no private cards.
The caller must identify the opponent because the history has no player identity.

## Source and changes

Nils Harker (2026), [aipoker.bot hand log, v0.3](https://github.com/aipoker-bot/llm-poker-dataset/tree/v0.3),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The publisher released this version on 24 December 2026.
The module checks the publisher's SHA-256 file checksum before training.

The archive contains several games. We selected 27,419 actions in 5,369 heads-up no-limit Hold'em hands.
We used bot actions only to reconstruct previous bets and the pot.
We removed 136 human folds when players could check for free. The local engine rejects these folds.
The remaining 13,400 human decisions include 1,582 folds, 8,323 checks or calls and 3,495 bets or raises.

## Observed human play

These counts cover all selected decisions before smoothing. Each row lists opportunities for that decision.

| Situation | Decisions | Fold | Check or call | Bet or raise |
|---|---:|---:|---:|---:|
| Free check | 5,653 | 0 | 3,870 | 1,783 |
| Small blind acts first | 2,773 | 379 | 1,599 | 795 |
| Up to half the pot | 2,916 | 466 | 1,826 | 624 |
| Above half through one pot | 1,825 | 656 | 892 | 277 |
| Above one pot | 233 | 81 | 136 | 16 |

The price equals the chips due divided by the pot before the unmatched chips.
Humans folded 16.0% against small bets and 35.9% against medium bets.
They folded 34.8% against larger bets, with only 233 examples.
These rates describe this sample. They cannot show which bet size earns more chips.

### Compare a wager with the price of a call

The [human sample](../learning/opponents.py) groups wagers by size relative to the matched pot.
Subtract the amount due from the current pot to find that matched pot.
The [saved hand filter](PRACTICE_REVIEWS.md#filter-by-the-share-needed-to-call) measures the share you need to break even.
Add the amount due to the current pot to find the pot after calling.

Suppose the river starts with 1,200 chips. The opponent bets first.

| Bet | Human sample group | Pot after calling | Share needed | Recent hands filter |
| ---: | --- | ---: | ---: | --- |
| 400 | Up to half the pot | 2,000 | 20% | 20% to < 1/3 |
| 600 | Up to half the pot | 2,400 | 25% | 20% to < 1/3 |
| 1,200 | Above half through one pot | 3,600 | 1/3 | 1/3 or more |
| 1,800 | Above one pot | 4,800 | 37.5% | 1/3 or more |

For a raise, use the extra chips needed to call. Exclude chips you already paid from that amount.
The [browser](../web/app.js) compares whole chip amounts before rounding. Exactly one third enters the highest filter.
The observed fold rate tells you how often people folded. It cannot tell you how often your hand wins.

## Fit and evaluation

The model estimates three action probabilities from counts. It starts with one extra count per action.
It adds price, street, seat and number of bets or raises on this street in that order.
The last feature groups two or more aggressive actions together.
Each level adds 20 observations distributed according to the previous level.
Missing groups use the previous estimate. Free checks exclude folds.
The review shows the exact group size. After an all-in it combines calls and raises as continued play.
The model lacks stack depth and cannot estimate all-in responses separately.

We sorted the 165 session identifiers and assigned them in rotation to five groups.
Each fit excluded one complete group. Each decision received one prediction from a fit that excluded its session.
The groups contained 5,541, 3,430, 1,038, 1,263 and 2,128 decisions.
The constant baseline uses training frequencies. The price baseline uses only the first level.
Accuracy measures the fraction of correct top choices. Lower log loss means better probability estimates.
Log loss uses the negative natural logarithm of the probability of the observed action.

| Fit | Accuracy | Log loss | Mean session accuracy | Mean session log loss |
|---|---:|---:|---:|---:|
| Constant | 62.11% | 0.9084 | 50.40% | 1.0545 |
| Price | 62.11% | 0.8298 | 50.40% | 0.9510 |
| Full | 62.07% | 0.8206 | 50.44% | 0.9467 |

The first two metrics give each decision equal weight. The last two give each session equal weight.
One session contributed 4,866 decisions. A person can appear in multiple sessions.
The full model improved log loss but did not improve overall accuracy.
The final local model uses all 13,400 decisions. Use it for population comparisons only.

## Reproduce on one CPU process

Run these commands from the project root in PowerShell.

```powershell
.venv/Scripts/python -m learning.opponents --download
.venv/Scripts/python -m pytest tests/test_opponents.py -q
```

Omit `--download` to use the local archive offline.
The module keeps all three files under `data/opponents/`.
It reads `human-v0.3.jsonl.gz` and writes `responses-v1.json` and `metrics.json`.
Git ignores this directory.

## Read the comparison after a hand

**Human play sample** compares the last decision for each seat with the population above.
It does not describe the strategy of a specific bot or the person using this browser.
A matching decision has the same price group, street, seat and number of raises up to the cap.
The estimate also uses broader groups. With no exact match, the text shows the size of the closest group available.

An all-in allows only a fold or a call. The model combines calls and raises into **continue**.
The source counts do not distinguish all-ins from other wagers in the same price group.

The display allocates tenths of a percentage point to each move.
It rounds down first. Then it assigns remaining tenths to the largest fractions, breaking ties in display order.
The opening blind response now reads 13.7% fold, 57.6% call and 28.7% raise.
The earlier whole percentages added to 101%. The estimates and model files stay unchanged.
Older saved hands keep their original text.

