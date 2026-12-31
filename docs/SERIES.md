# Riverlab local match series

Open [Results.html](../data/validation/million01/Results.html) to check progress.
Open [runs.csv](../data/validation/million01/local/runs.csv) for one row per run and opponent.
Only local matches count toward this series. The unrelated online pilot stopped after 83 hands.
The controls below operate only on local matches.

## Design

The target is 100 runs of 10,000 hands each against each of three PyPokerEngine players.
FishPlayer, HonestPlayer and RandomPlayer each play one million hands against Riverlab.
That produces three million scored hands from 500,000 distinct deal identifiers.
Each run uses 5,000 deals twice. Riverlab plays both seats on each deal.
Every opponent sees the same deals. The engine resets both stacks to 20,000 chips per hand.
The blinds are 50 and 100 chips. Run r uses seed 18473001 + r, starting at r = 1.
The deal generator keeps the existing validation flop filter.
The sample represents these validation boards. It cannot establish a win rate against people.
The bot does not train during play.

The engine rejects a fold when a player can check for free. The adapter uses check in that case.
It uses check or call when an upstream player tries to raise without a legal size.
The database stores these adjustments for each hand.

The local rate measures net big blinds per 100 hands. Positive values favor Riverlab.
One big blind equals 100 chips. The share of winning hands ignores pot sizes.
The final interval uses the standard error of 100 run means and the 95% Student t multiplier.
Each run keeps both seats together. Do not count the three opponents as independent samples.

## Controls

Keep the computer awake. The job uses eight worker processes.
The report refreshes while the local job runs. Reopen the CSV to see new rows.
Check the last save time after sleep or a restart.
Use PowerShell from the project folder.

~~~powershell
.\scripts\series_control.ps1 status
.\scripts\series_control.ps1 pause
.\scripts\series_control.ps1 resume
~~~

A pause takes effect after the current batch. Wait for the worker to exit before resuming.
The resume command uses the same database and skips committed deals.
It starts only the local players and the report writer. It never starts online play.
The database commits up to eight complete deals per transaction.
A unique run, hand and opponent key rejects duplicate records.
The runner checks the source and model files when starting and before each run.
It stops if the fingerprint changes. Keep these versions available until completion.

The files under data/validation/million01 stay outside Git.
The local folder contains results.sqlite, runs.csv and status.json.
The runner records process errors in the parent folder.
Keep the database and its auxiliary files together during a run.

