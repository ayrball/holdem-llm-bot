# Local 200 BB matches

[Archived results](../data/validation/hunl01/pilot/results.html) show three versions against two opponents.
This pilot uses 5,000 shuffled deals per opponent and plays both seats per version.
Each version plays 10,000 hands against each opponent. The total is 60,000 hands.
The separate 600-hand WizGTO setup check uses a different seed and does not count.

## Versions

1. Original uses the Riverlab policy from the start of this pilot.
2. Opening strategy only uses the new preflop table at the first decision and after opening calls.
3. Trained adds the mean action probabilities from three pilot24 networks to version 2.
   These use seeds 723, 724 and 725, full precision, batch size 4096 and the expected value penalty before replay.
   The networks only act on matching postflop decisions after a limp and check or a limp, raise to 250 and call.

Both new versions keep the original strategy elsewhere.
Compare versions 2 and 3 to study the postflop change with the same opening strategy.

## Completed pilot

Both summaries record 10,000 hands for each version. The table shows changes in net big blinds per 100 hands.
Each interval covers the difference between two versions on the same deals.

| Archived summary | Trained minus original | 95% interval | Trained minus opening strategy only | 95% interval |
| --- | ---: | ---: | ---: | ---: |
| [CFR-NLHE](../data/validation/hunl01/pilot/cfr/summary.json) | +3.51 | -19.53 to +26.56 | +7.60 | +1.63 to +14.20 |
| [WizGTO](../data/validation/hunl01/pilot/wiz/summary.json) | +2.49 | -22.21 to +26.52 | +15.49 | +3.83 to +28.52 |

The trained version gained chips relative to the opening strategy alone in both samples.
Both intervals against the original include zero. The pilot leaves that comparison uncertain.
The [large-pot comparison](LARGE_POTS.md#matched-results) uses different models and deals. Keep the two reports separate.

## Opponents

- [CFR-NLHE v0.5.5](https://github.com/dberweger2017/CFR-NLHE-6max/releases/tag/v0.5.5) uses the published HU200 blend.
  The release verifier checked the six model parts and the three card tables against the source revision.
  The local Rust converter in the experiment folder created the binary cache for the official reader.
  It checked ordering, probabilities and array counts. Python checked the first 50,000 records against the source.
  The project reports an unresolved upstream engine license. Keep the dependency separate from distribution.
- [WizGTO](https://github.com/omkarxpatel/wizgto/tree/fafc298f8e0ee411a85f2c0da2debd00e2cfdb49/bots/hu)
  runs the published TypeScript decision and opponent functions locally with a 100-chip big blind.
  Each Riverlab version and seat order has a separate opponent history. Each history resets after 100 hands.
  The adapter passes public actions only. It omits showdown cards. The current strategy uses action frequencies.
  WizGTO has a wall-clock sampling limit. The summary marks decisions under 600 equity samples with a short suffix.

### WizGTO history limits

The [pilot runner](../eval/hunl_paired.py) used one WizGTO process for all six histories.
The [reset operation](../eval/wiz_local.cjs) cleared the opponent models but kept the strategy code loaded.
The histories could share stored calculations even after a reset.
A [later replay](LARGE_POTS.md#opponent-replay-protocol) found a changed action in a different experiment.
That replay does not establish how many actions, if any, changed in this pilot.

For a future independent comparison, use [one process per history](../eval/wiz_isolation.py).
Keep each version and seat order separate. Start fresh processes for each block.
Check that identical histories yield identical actions before interpreting score differences.

## Checks

The seed is 831290717. Validation deals exclude the 24 pilot flop classes.
The CPU controls the game. CUDA computes the fallback hand comparisons. Each deal gets matching action draws across versions.
The independent audit reconstructs contributions and ranks five-card hands at showdown.
The page reports 95% intervals from 10,000 resamples of complete 100-deal blocks.
Interpret intervals after completion. These are development matches against two fixed opponents.

## Historical recovery commands

Both opponents completed all 50 blocks. No recovery is pending.
The runner [requires CUDA](../eval/cuda_equity.py) before it checks for completed blocks or a PAUSE file.
Keep these commands for an authorized recovery with GPU access.

Read the logs in `data/validation/hunl01`. Each opponent has separate files ending in _run.log and _run.err.
The runner saves complete groups of 100 paired deals. Each group includes all three versions.
A PAUSE file in the opponent's pilot directory stops the next group.
Remove that file before resuming. Run only the stopped job from the project root.

~~~powershell
.venv/Scripts/python -u -m eval.hunl_paired cfr
.venv/Scripts/python -u -m eval.hunl_paired wiz
.venv/Scripts/python -u -m eval.hunl_progress
~~~

The last command checks the results and refreshes the local page. It stops after both jobs finish or four hours.
Each runner checks its own configuration before resuming. Preserve existing runs when changing the code.

