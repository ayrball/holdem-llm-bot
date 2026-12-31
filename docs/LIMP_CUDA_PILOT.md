# Riverlab CUDA pilot for opening calls

This is a local experiment. The active game and match series do not load these checkpoints.

## Scope

The small blind calls the big blind. The big blind checks or raises to 250 chips.
A call after this raise makes a 500-chip pot. A check makes a 200-chip pot.
The preflop solver estimates the value of later streets. Its results are approximate.

The new 200-chip tree uses 50% and 75% flop bets after a check.
The old 33% size gave 66 chips. That is less than the 100-chip minimum.
Keep the obsolete files in `raw/limp_check/v1g` out of every experiment.
The game has fewer preset choices on that branch.
The comparison skips mismatched menus and their descendants. It allows one chip of rounding on sizes.

The selection contains 16 training flop classes and 8 development classes.
Each board has two trees. The solver samples one public card per chance branch.
Each tree retains at most 128 private hands per player across all branches.
Coverage is limited. Rows from the same flop are correlated.
No completed games or final test examples provide training targets.

## Run history

Use the project root and its local Python environment. The candidate directory is `data/candidates/limp01`.
The initial commands below already ran. They require fresh output directories.

~~~powershell
.venv/Scripts/python -m oracle.gtopen_preflop --limp --out-dir data/candidates/limp01/preflop --port 3748 --target-gap .002 --iterations 6000
.venv/Scripts/python -m learning.limp_solve --limit 6
.venv/Scripts/python -m learning.limp_train --name pilotA --count 2 --epochs 10
.venv/Scripts/python -m learning.limp_solve --reference
.venv/Scripts/python -m eval.limp_compare --name pilotA
~~~

The full job runs `learning.limp_pipeline`. It checks the small run, solves both trees, trains and compares.
It writes `pipeline.log` and `pipeline.err` when launched with redirection.
Check these logs before restarting. A running job holds a lock.
Create an empty `PAUSE` file in the candidate directory to pause between stages.
The solver also checks this file between groups of boards.
After a pause, remove that marker and run `.venv/Scripts/python -u -m learning.limp_pipeline`.
The solver checks completed files before reuse. Training needs a new run name after an interrupted training stage.

## Interpretation

The network starts from a copy of refined.pt. It adds features with zero initial weights.
The loss uses the solver's action probabilities. The EV variant also penalizes lost expected value.
Each seed uses the same shuffled order across settings.
Batch sizes 4096 and 8192 have different update counts. Compare loss variants only at batch size 4096.
The timing target requires both errors to fall 1% relative to the initial values.
The throughput figures exclude the first epoch. The clock for the target includes that epoch.
Other GPU work can affect timing.

Replay samples both players from the candidate policy. It retains the solver targets.
Two rounds repeat difficult visited examples. Missing branches stop a replay.
No language model selects poker actions. Qwen can select an explanation after a completed decision.

The small run used 153,569 training rows and 77,016 development rows.
The comparison sampled 384 matched decisions on two development flops. Lower values are better.

| Policy | Estimated value gap as % of pot | Action probability error in percentage points |
|---|---:|---:|
| Current fallback | 5.80 | 34.86 |
| Starting weights applied to new lines | 2.46 | 22.08 |
| EV penalty, 4096, full precision, mean of three seeds | 2.82 | 23.03 |
| Same models after two replay rounds | 2.87 | 23.43 |

The starting weights did best in this comparison. The active bot uses its fallback on these lines.
This result cannot establish a win rate or support deployment.
The paired intervals resample flop classes. They do not adjust for multiple comparisons.
Inspect `pilot24/report.json` and `pilot24/comparison.json` after completion.
Check both the starting weights and fallback before considering changes.
Require more independent boards and duplicate matches before any deployment.

