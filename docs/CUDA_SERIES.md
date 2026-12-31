# Riverlab simulation with CUDA

Use the [GPU report](../data/validation/million_cuda01/Results.html) and [per-run CSV](../data/validation/million_cuda01/local/runs.csv).
The job runs locally. Keep the computer awake. The original CPU job stays paused.

From the project root, choose one command at a time.

~~~powershell
.\scripts\cuda_series.ps1 status
.\scripts\cuda_series.ps1 pause
.\scripts\cuda_series.ps1 resume
~~~

Wait for the runner to stop before resuming. Use the CUDA controls for this job.
If it stops after an error, check the GPU logs under data/validation/million_cuda01 first.
The runner checks the model, solver tables, source files, GPU and software versions on restart.
Keep them unchanged. It commits up to eight full deals per transaction.

## What changes

The CPU controls actions, cards, model predictions and chip transfers. CUDA scores batches of seven-card hands.
The new code also reduces Python work for card sampling. The measured speed gain includes both changes.
The CUDA code uses the private PyTorch Jiterator API in the installed CUDA build.
The reference software was PyTorch 2.14.1+cu130, CUDA 13.0 and Python 3.12.

Riverlab splits ties and recognizes ace-low straights.
The separate opponent comparison reproduces HonestPlayer's own rules, including its tie breaks.
The standard-mode tests compare rankings with PokerKit. Opponent tests use the pinned PyPokerEngine.
The original CPU database supplies earlier outcomes only for comparison.
The new series starts from the first deal using its own database.
It checks both seat orders, actions, payouts, decision sources and opponent adjustments before saving each overlapping batch.
A difference stops the job. Never add CPU and GPU counts together.
No step contacts Slumbot, trains a model or replaces model weights.

## Benchmarks on the RTX 5070 Ti

- [144 hands](../data/validation/cuda-compare-01.json) ran at 126.61 hands/s on CUDA and 5.30 hands/s on one CPU worker.
- [3,072 hands](../data/validation/cuda-compare-02.json) ran at 123.91 hands/s on CUDA. The runner checked 3,271,726 sampled or enumerated outcomes on GPU.
- Both runs matched the CPU records. These short tests exclude kernel compilation and database writes.
- The original eight-worker CPU series averaged 39.34 hands/s over 322,080 hands including normal reporting.
- Read the live report for the current full-series rate. Timing depends on other activity.

Run these checks when the GPU is free.

~~~powershell
.venv/Scripts/python -m pytest tests/test_cuda_matches.py tests/test_cuda_series.py tests/test_series.py -q
.venv/Scripts/python -m eval.cuda_matches --run 1 --deals 24 --cpu
.venv/Scripts/python -m eval.cuda_matches --run 4 --deals 512
~~~
