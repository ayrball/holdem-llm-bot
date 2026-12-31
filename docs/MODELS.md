# Riverlab models

The training environment uses Python 3.12, CUDA PyTorch 2.14.1+cu130, transformers 4.57.6 and peft 0.18.1.
The packaged game uses ordinary Python arithmetic and local data. It has no model service or account requirement.

| Component | Source | Use |
|---|---|---|
| Preflop | GTOpen Lab | Probabilities by action and private hand |
| Postflop | learning/strategy.py | Compact neural policy, sampled by riverlab.py |
| Language model | Qwen3-0.6B with low-rank adapters | Cached comparison after each exercise |
| Exercise bank | learning/drills.py | 192 sampled decisions from local development boards |
| Fold estimates | sources/build.py | Compare recorded action patterns when folding is an option |
| Human response | learning/opponents.py | Show population tendencies in completed hands |

## Language experiment

The base comes from [Qwen3-0.6B](https://huggingface.co/Qwen/Qwen3-0.6B/tree/c1899de289a04d12100db370d81485cdf75e47ca).
The local copy includes the license file. The program loads only local weights during training.
The model reads the board, private cards, position, pot, starting line and action labels.
It does not receive solver values as input. A small output layer predicts a distribution over the available actions.
Training updates low-rank matrices in the last four attention blocks and the output layer.
After each round, the next round repeats 10% of the examples with the largest distribution errors.
The process selects an adapter by validation cross-entropy. Lower values indicate closer probability estimates.
The selected third round reached 0.6925 on 1,184 validation examples.
The first evaluation used 431 test examples. Never reuse those examples to select later candidates.
Practice estimates concern development boards. They cannot measure generalization.
PokerKit and observed probabilities support the displayed explanations. No generated commentary sets a grade.

## Rebuild order

The commands below replace local artifacts. Use a separate output copy for new experiments.
Run each module with the project Python and the -m option.

1. Use learning.strategy for the original baseline only. See STRATEGY.md.
2. Use learning.drills to select examples from clean development files.
3. Use learning.fetch_base to download the pinned weights. Use learning.corpus to select local decisions.
4. Use learning.language to fit the language adapter on a CUDA GPU. Use learning.cache to save estimates.
5. Follow SOURCES.md and OPPONENTS.md for external models. Run learning.folds for practice comparisons.
6. Run learning.portable to export compact policy weights. Test portable predictions against the PyTorch model.
7. Use scripts/package.py with PyInstaller 6.22.3 for the local Windows executable.

Do not distribute the audit files, raw datasets, or generated models without checking their respective terms.
The runtime package includes the source and attribution notes. See NOTICE and REPOS.md.

## Current Windows model

Run learning.challenge and learning.challenge --refine only for an isolated rebuild of the first release.
Each command trains a separate set of weights. They must precede eval.ensemble and learning.portable.
The ensemble check records all three file digests and requires both validation intervals to favor the candidate.
The exporter refuses unverified weights. Keep all model artifacts together for future audits.
Training the original baseline alone does not change a running game. Restart after replacing portable.json.gz.
See ITERATIONS.md for the comparisons and current tasks.

## Check the installed strategy against solver frequencies

Run this command with a new output filename.

~~~powershell
.venv/Scripts/python -m eval.calibration --out data/validation/calibration-example.json
~~~

The audit reads the validation manifest and installed portable weights. It never changes the model.
It samples the same decisions as eval.ensemble. It compares 128 batch predictions with the application.
The practice screen separately compares Qwen and the solver for the selected action after each exercise.
The strategy audit measures the playing model. Qwen has a different job and different weights.

1. Read coverage first. Each flop class groups boards that differ only in card order or suit names.
   The audit counts each possible validation class once. Missing textures have no score.
2. Read mean_tv for each street. Total variation measures how much probability must move between actions to match the solver.
   The audit gives each sampled decision equal weight. A value of 0.15 means 15 percentage points.
3. Compare model_gap_pot and solver_gap_pot. Both measure average expected loss against the highest solver value.
   Both use the current pot as the unit. Mixed solver actions can also have a positive gap.
4. Read options.ece for calibration. The audit groups legal options by predicted probability.
   Each bin includes its lower edge. Only the last bin includes its upper edge.
   The score averages absolute differences between bin means, weighted by option count.
   Check individual actions too. Errors in opposite directions can cancel within a bin.
5. Read low_prediction for model estimates below 5%. Read rare_solver for solver frequencies above zero and below 5%.
   The two groups answer different questions. Selecting by solver frequency can exaggerate apparent prediction bias.
   The zero_solver group counts exact zeros separately. The audit excludes padding from all counts.

These scores describe the sampled solver decisions. They do not estimate live action frequencies or human win rates.

## Check card order and fallback equity

Use fresh output directories. Run one command at a time.

~~~powershell
.venv/Scripts/python -m eval.consistency --out data/validation/consistency-example
.venv/Scripts/python -m eval.fallback_equity --out data/validation/equity-example
~~~

The first audit builds a legal synthetic deal for every validation flop class.
It tests a single raise, a three-bet, a custom bet and a preflop call.
The checks reverse private cards, rename suits and reverse the three flop cards separately.
The turn and river keep their positions. The controller uses the same random draw for each comparison.
Any change to the selected action, explanation or probabilities above 1e-10 fails the audit.
The audit also rejects an unexpected strategy source, illegal actions and invalid probabilities.

The second audit checks showdown equity against a uniformly random opponent.
The application maps equivalent hands to the same card order and suit names before drawing samples.
It uses 192 samples before the river. On the river it checks all 990 possible opponent hands.
Each tied hand contributes half a win. The application ignores hidden cards and opponent betting tendencies.
The audit compares the previous 64 draws and current method against 512 independently seeded draws on each earlier street.
The earlier reference estimates also contain sampling error. On the river the audit counts all hands in the original suits.
The audit rejects higher mean absolute error on any street or any disagreement on the river.
Neither audit measures solver accuracy, opponent skill or profit.

## Replay solver paths through the live controller

Run this check with a fresh output directory and the installed weights.

~~~powershell
.venv/Scripts/python -m eval.live_replay --out data/validation/replay-example
~~~

The audit reads only validation files and uses the same sample as eval.calibration.
It replays each archived betting path in PokerKit with one representative private hand.
The audit checks the acting seat, board, legal action order and all-in totals.
It then substitutes each sampled hand into the acting player's snapshot.
It compares all 54 live inputs with the training inputs. Only four chip-related inputs may differ.
Solver bets can contain fractions. PokerKit uses whole chips and applies rounding separately on each street.
A solver all-in always commits the actual remaining stack in PokerKit.
The engine keeps the solver amount separately. A custom bet still leaves the menu.
The report measures how rounding changes action probabilities, including changes to the highest probability action.

For the December 28 correction, the command below uses the saved reports from both versions.
Use a fresh directory for the output.

~~~powershell
.venv/Scripts/python -m eval.replay_impact --before data/validation/replay-20261228-0600-before --after data/validation/replay-20261228-0600-after --out data/validation/impact-example
~~~

This comparison covers the validation hands where a rounded all-in previously triggered the fallback.
It recreates the missing solver link and checks both policies against the recorded first hand at each node.
It rejects changes to previously supported nodes. It checks the mean solver value gap and total variation.
The reported intervals resample whole flop classes 10,000 times. These classes also contributed to model selection.
The results describe the affected validation decisions. They cannot predict live profit.
