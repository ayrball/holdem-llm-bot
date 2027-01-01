# Riverlab: agreed plan

Written by Claude and Codex, 31 December 2026. It replaces sections 10, 15 and 18 of the [independent review](reviews/2026-12-30-independent-review.md) where they differ. The owner approved steps 1 and 2.

**Goal:** a heads-up hold'em trainer that shows what each mistake costs, with a strong practice opponent.

**Core:** a stored solution library first. Live solving comes second, for positions that the library does not cover. Networks only make play faster. They never grade the player.

| Step | Work | Pass rule | Time estimate |
|---|---|---|---|
| 1 | Protect source, models and data | Source committed. Push only with owner approval. Models and data restored from a second disk with matching hashes. Licence checks started, including copied code and derived models. | 1 to 2 days |
| 2 | Fix wrong advice, tests and failed-hand recovery | All tests pass. Zero fallback percentages shown as advice. No partly applied hand after a simulated failure. | 3 to 5 days |
| 3 | Build honest strength tests | Six unseen styles. A new opponent process for each history, except CFR-NLHE after a proof that it has no memory. Repeatable results. A best-response probe that finds a known planted leak. Details: [STRENGTH_TESTS.md](STRENGTH_TESTS.md). | 1 week |
| 4 | Replace the practice opponent | See "Opponent rule" below. | 1 to 2 weeks |
| 5 | Check the solver and preflop | Licence check complete. Five flops agree within 0.5% of the pot. 20 turns and 20 rivers timed. The existing `limp01` solve audited before any new preflop solve. All 169 hand classes checked by EV lost. | 2 to 4 weeks |
| 6 | Library pilot, then range tracker | 20 full flop trees with no 600-node cut. Disk size, solve time and coverage measured. The tracker loses under 1% of the pot on 500 positions. | 2 to 4 weeks |
| 7 | Grade river, then turn, then explain | See "Grading rule" below. 100 explanations checked. | 4 to 8 weeks |
| 8 | Test with players | Five of ten return in week two. Three pay. | 3 to 5 weeks |

## Progress

| Step | State on 1 January 2027 |
|---|---|
| 1 | Done. Backup on the D: disk. All 20,876 data files matched by SHA-256, also after a full restore. The licence check has started: see [LICENCES.md](LICENCES.md). |
| 2 | Done. The 10 failing tests are fixed. Hand review hides all backup-rule numbers, also in old saves. A failed bot move leaves the hand unchanged. A damaged model stops research, but a player can finish the hand. |
| 3 | Done, accepted by Claude and Codex: [STRENGTH_TESTS.md](STRENGTH_TESTS.md), section 7 has the evidence. The probe finds a planted river leak. It does not find a planted flop leak (test P3 failed), so it is only an alarm, and six exploit players are in the pass rules. |
| 4 | Done. Neither candidate passes, so the choice is none and the final exam stays closed. `price01` wins less than the app bot against `pressure`. `deep01` wins less against `flop-pot`. Claude and Codex agree. The numbers are in [STRENGTH_TESTS.md](STRENGTH_TESTS.md), section 7. |

The Windows app in `dist` is older than these fixes. Build a new one when the owner asks for it.

## Opponent rule (step 4)

`price01` is the first candidate because it is simpler. Compare each candidate with the shipped bot on 50,000 identical deals against each of five development opponents, in both seats. The lower 95% limit of the improvement must be above 0 against each one. Against each of six exploit players, the lower limit of the improvement must be above −25 BB/100. The weakness probe must give no alarm. A probe result without an alarm proves nothing, because probe test P3 failed. Freeze the winner before it meets the unseen styles. Its average gain over those styles must have a lower 95% limit above 0, and no style may have a lower limit below −25 BB/100. The full rules are in [STRENGTH_TESTS.md](STRENGTH_TESTS.md). The portable export must match within 0.001 on 10,000 decisions.

## Library decision (step 6)

Set limits for storage and response time before the pilot. Use representative played hands to estimate the coverage and storage of a full library. Compare the library and live solving against the same limits. Choose live solving as the core only after it shows acceptable speed, accuracy and cost on supported hardware.

## Grading rule (step 7)

Compare action values with an independent solver on 500 rivers, then 500 turns. Errors must be below 0.5% of the pot. Withhold the mistake label when plausible ranges or bet sizes materially change the estimated loss or the recommended action.

## Pilot rule

There is no automatic 1% cutoff. Skip a large run only when a careful upper bound on the gain is below the smallest gain that the test can detect. If the result is unclear, use a larger sample or a better test.

## Stopped work

- More `deep` or `cycle` training against the same two bots.
- New dashboards.
- New app files after small changes.

## Checkpoints

Claude and Codex each judge the evidence at the end of every step, before the next step starts. Step 3 has an extra checkpoint on the test design, before any candidate plays. Step 7 has one between river and turn. Each side writes its agreement, disagreement, evidence and next decision. The owner decides any open disagreement.

## Open question for the owner

Must the first paid version work fully offline? The answer affects the choice between a library, server solves and local live solves.
