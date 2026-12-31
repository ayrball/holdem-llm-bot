# Riverlab GPU training recommendation

Use the RTX 5070 Ti to solve missing betting situations first. Train a separate small model for those situations.
Keep the existing strategy for decisions it already covers. This plan has not been trained or benchmarked.

## What the saved matches show

The CUDA job paused after 2,764,368 hands. That includes 322,080 hands already checked against the CPU run.
Count each deal and seat only once per opponent. The matches use 175 validation flop classes.
They measure behavior against three scripted players. They cannot establish the frequency of these situations against humans.

| Source of a Riverlab action | Decisions |
|---|---:|
| Preflop tables | 1,382,254 |
| Learned strategy | 1,419,691 |
| Equity fallback | 3,494,301 |
| Forced action | 2 |
| Total | 6,296,248 |

The equity fallback estimates a hand's chance against random cards.
It handled 55.50% of decisions. Of those, 2,735,486 followed an opening call.
Those calls came from FishPlayer and HonestPlayer. RandomPlayer contributed zero such cases.
A total of 699,476 hands started with a call. In 622,141 of those hands, the big blind checked.
The counts include all later decisions on those lines. Adding preflop responses alone cannot cover them all.

Reproduce the counts using a read-only connection to the [CUDA database](../data/validation/million_cuda01/local/results.sqlite).
Only aggregate counts should inform this work. Keep hands, cards, actions and payoffs out of training.

~~~sql
SELECT h.rival, j.key, SUM(j.value) AS decisions,
       SUM(CASE WHEN h.actions LIKE 'call/%' THEN j.value ELSE 0 END) AS after_limp
FROM hands AS h, json_each(h.sources) AS j
GROUP BY h.rival, j.key;
~~~

The [Colab report](../data/candidates/colab-t4-b630a99b58b5/report.json) shows that all three rounds failed validation.
The strongest new round increased the estimated value gap from 1.772% to 1.808% of the pot.
Action frequency error increased from 15.488% to 15.548%. Both measures increased on every street.
The same 636,416 training examples represent only 88 flop classes.
The 79,552 validation examples represent 11 classes. Similar boards make individual examples correlated.
These results do not identify a single cause. They make another identical run a low priority.

## First experiment when training resumes

1. Generate a separate 200-big-blind preflop tree with limps enabled.
   The [preflop exporter](../oracle/gtopen_preflop.py) currently sets limp to false.
   Verify that the engine and solver agree on who acts and on each legal amount.
   Check the big blind's check and raise frequencies for all 1,326 starting combinations.
2. Export both players' weighted hand ranges after limp/check and limp/raise/call.
   Start limp/check with 200 chips in the pot and 19,900 chips remaining per player.
   Read the actual raise amount from the game before deriving the second pot.
   Keep the ranges separate even if another betting sequence creates the same pot.
3. Run a small [GTOpen](https://github.com/MatthewPDingle/GTOpen) CUDA pilot.
   Start with 16 new training flop classes and 8 separate development classes.
   Use the existing split rule and exclude previously used classes. Never sample the final test set.
   Include paired boards, connected ranks, and one-, two- and three-suit flops.
   Record peak memory, solve time, convergence, exact bet sizes and range identifiers.
   Check selected decisions against tighter solves. Stop on illegal actions or inconsistent values.
4. Train a separate model for the new lines. The [current encoder](../learning/strategy.py) only recognizes two ordinary opening lines.
   Give the specialist the betting sequence, exact pot, effective stack, legal sizes and visible cards.
   Use the full solver probability distribution. Begin with cross-entropy on legal actions.
   Compare it with the same model using an extra penalty for estimated value loss.
   Keep training samples and update counts equal. Start without repeating the hardest 10%.
5. Benchmark the existing 4,096-example batch in full precision against BF16 mixed precision.
   Test 8,192 examples as a separate timing experiment. Use the same data order and three seeds.
   Keep probabilities, losses and evaluation in full precision. Record time to the same validation target.
   The existing training and validation arrays total about 172 MiB. Both already fit in GPU memory.
   Measure GPU time after warm-up. Include solver time separately. Do not run the match series concurrently.
   See [PyTorch mixed precision](https://docs.pytorch.org/docs/2.14/amp.html).
6. Compare the specialist with the current fallback on the same unseen development decisions.
   Compare only matched action menus. Report unmatched actions and verify legal outputs separately.
   Keep validation classes outside gradient updates and hard-example selection.
   Expand beyond the eight pilot classes before any promotion decision.
   Use paired 95% intervals by flop class for value gap and action frequency error.
   Require improvements in both measures and no changes to existing supported lines.
   Recheck coverage on new duplicate deals against opponents with varied opening frequencies.

## Later work

Next investigate arbitrary raises and 750-chip re-raises, then custom turn and river decisions.
Keep the language model for explanations until it beats the action model on comparable inputs.
For later self-play, study [Deep CFR](https://proceedings.mlr.press/v97/brown19b.html) and [ReBeL](https://arxiv.org/abs/2007.13544).
Neither paper validates this exact training recipe or predicts human win rates.

