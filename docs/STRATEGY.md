# Local postflop strategy

Use the repository root at E:/projects/holdem-llm-bot.

1. Import `ready` and `policy` from `learning.strategy`.
2. Call `ready()` once before play to load the local CPU model.
3. Pass the acting player's engine snapshot to `policy(snapshot)`.
4. Use the caller's fallback when the result is `None`.

The policy returns a dictionary of legal tokens and probabilities in engine order.
It supports the v1g menu with 20,000 starting chips and a 100-chip big blind.
Supported preflop sequences are raise to 250 then call, or raise to 250, raise to 875 then call.
Preflop, forced actions, other starting pots, missing weights and off-tree histories return `None`.
The engine can mark a rounded all-in outside its betting tree.
The policy uses engine chip totals during play. Training uses the solver's fractional totals.

## Local run

Run these commands in PowerShell with the existing NumPy, PokerKit, pytest and CUDA PyTorch installation.

~~~powershell
.venv/Scripts/python -m learning.strategy
.venv/Scripts/python -m pytest tests/test_strategy.py tests/test_hand.py -q
~~~

Training replaces `data/models/strategy.pt` when the validation gap improves.
It writes final results to `data/models/strategy.json`.
The repository ignores both local files.
The run used one process on an RTX 5070 Ti with PyTorch 2.14.1+cu130.
PyTorch reserved at most 381,681,664 bytes under a 3,000,000,000-byte allocator limit.
This measurement excludes driver and CUDA context memory.

## Data and training

The sampler reads the three manifests under `data/clean`. See [the split rules](CLEAN_DATA.md).
It rejects overlapping flop classes. Both pot types stay in the same split for each flop class.
Each file contributes separate groups by street, acting seat and ordered action kinds.
The sampler draws without replacement up to these limits.

| Street | Nodes per group | Hands per node |
| --- | ---: | ---: |
| Flop | 8 | 128 |
| Turn | 6 | 32 |
| River | 10 | 24 |

The base seed is 723. Validation and test use seeds 724 and 725.
The network uses 54 inputs and three hidden layers with 128, 128 and 64 units.
Inputs include pair position, trips, straights, straight draws, flushes, suit counts, board texture and betting history.
The model never receives solver equity, action values or opponent cards as inputs.

Three output positions follow menu order. A separate mask excludes padding and keeps legal actions with zero target probability.
Training adds cross-entropy against the full solver distribution to the predicted expected value (EV) gap.
AdamW uses a learning rate of 0.003 and batches of 4,096 rows.
Training completed 40 passes. Pass 39 had the lowest validation gap.
Only that checkpoint entered test evaluation.

## EV gap

For each hand, subtract the policy's probability-weighted action EV from the highest legal action EV.
Divide by the current pot. Average equally across sampled hands. Lower values are better.

| Split | Flop classes | Rows | Model | Uniform | Check or call | Solver mix |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | 88 | 636,416 | - | - | - | - |
| Validation | 11 | 79,552 | 1.835% | 9.966% | 8.573% | 1.475% |
| Test | 4 | 28,928 | 1.879% | 9.865% | 8.463% | 1.444% |

Uniform play gives every legal action equal probability. The passive baseline checks when possible and otherwise calls.
Solver mixtures can include actions below the highest estimated EV.
Only four flop classes contribute to test results. These sample averages cannot predict live winnings or exploitability.

## Speed check

A local CPU run played 1,000 hands after model loading with deal and sampling seed 123.
The run alternated between the two supported starting pots and sampled model probabilities.
The policy took 0.95 seconds across 5,179 calls. The entire loop took 3.33 seconds.
The caller handled 296 forced decisions and two off-tree decisions.
The run checked legal token order and probability sums for all 4,881 model decisions.


## Additional decisions in Riverlab

The main policy still rejects unsupported histories.
The controller checks a separate half-pot response before calling that policy.
The big blind must check first. The button must bet exactly half the flop pot.
The selected network uses actual chip inputs and the same three action slots as a standard raise response.
It excludes shoves. The bot never copies a solver grade from another size.
The original training data excluded 400-chip pots. The 400-chip case tests how well the model handles that new price.

| Preflop chips | Flop pot | Button bet | Big blind raise to |
| --- | ---: | ---: | ---: |
| 200, call | 400 | 200 | 500 |
| 250, call | 500 | 250 | 625 |
| 250, 875, call | 1,750 | 875 | 2,188 |

The engine keeps the custom wager flag. Later streets use the fallback when the model lacks coverage.
When the remaining stack exceeds twice the pot, the custom menu offers a regular action.
It uses 66% of the pot for a bet. It targets 2.5 times the previous street total for a raise.
The raise limits the added chips to 1.5 times the pot, subject to the minimum legal raise.
The player can still choose all-in. The fallback selects the smaller action when it plays aggressively.
This sizing rule uses no solver values.

If the river strategy can fold, the bot checks unseen card pairs until it finds a winning opponent hand.
If no pair can win, the bot transfers all fold probability to call. It preserves all raise probabilities.
