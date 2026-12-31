# Additional training and validation projects

## First experiment

Generate labels for 200-big-blind heads-up decisions with missing bet sizes.
Keep the current model and all existing data splits unchanged.
The last three Colab candidates increased both errors on validation boards.
Extra hands against scripted players can measure tendencies. They cannot establish optimal action frequencies.

| Priority | Project | Intended use | Limit |
|---|---|---|---|
| 1 | [amavrits/poker-solver](https://github.com/amavrits/poker-solver) | Use its [Python API](https://github.com/amavrits/poker-solver/blob/main/docs/python-api.md) to query a particular hand and history. Compare frequencies on new custom-bet trees. | The README and Cargo metadata say MIT. Confirm the license file before distributing code. Python uses an older solver. Check convergence independently. |
| 2 | [matteo-psnt/poker-solver](https://github.com/matteo-psnt/poker-solver) (MIT) | Study how it trains many hands on the same board and compares models on identical deals. | Its published 100 BB strategy uses different stacks. Its serving code removes low-probability actions. Keep the original training distribution for Riverlab. |
| 3 | [HoldemBench](https://github.com/ChrystianSchutz/poker-holdembench) (MIT) | Add aggressive, tight and equity-based opponents. Compare repeated decisions and suit changes. | Its 100 BB benchmark differs from our 200 BB matches. Keep probes and benchmark deals out of training. |
| 4 | [OpenPoker Lab](https://github.com/ajpaulson18-design/openpoker-lab) (MIT) | Test estimates of how often a player folds, calls or raises on each street. Check predicted responses on later hands. | Keep observed opponent behavior separate from solver probabilities. |
| 5 | [b-inary/poker-cfr](https://github.com/b-inary/poker-cfr) (BSD-2-Clause) | Generate small reference cases where players can only fold or go all-in. | Its preflop example assumes checks after the flop. It cannot label normal 200 BB play. |
| 6 | [PokerHandEvaluator](https://github.com/HenryRLee/PokerHandEvaluator) (Apache-2.0) | Independently check seven-card rankings before training on new solver outputs. | Use standard poker rules here. The pinned HonestPlayer uses its own ranking rules. |
| 7 | [ZeroSum](https://github.com/tkran2/zerosum) (MIT) | Check solver updates against exact solutions in small games. Measure the cost of adapting to a weak opponent. | Kuhn and Leduc results cannot predict no-limit Hold'em strength. |
| 8 | [DecisionHoldem](https://github.com/dongdong2222/HUNL_poker) (AGPL-3.0) | Study its separation of an initial policy and later searches. | Its documentation describes a 512 GB development workstation. Review licensing and memory before reuse. |

The review used published documentation and repository files. It did not run any new external code.
Check the exact source revision and retain the required notices before incorporating code or datasets.

## Public data checks

I inspected the first 262,144 bytes of each file from [HoldemBench revision 4ae62e1](https://huggingface.co/datasets/chrystians/poker-holdembench/tree/4ae62e1c5ab3df46ee9dddf6a0e454645fcefb7f).
The server returned two partial responses. I discarded incomplete final lines. These ordered samples cannot estimate the full dataset.

- All 519 complete decisions selected an option in their menu. None provided probabilities.
  They came from the calling station (302) and random player (217).
  The four streets had 190, 138, 109 and 82 decisions in order.
- The 1,238 complete probe records covered 40 spots. 76 had a nonempty error field.
  Group by agent and spot. Compare original, repeated and suit-renamed answers only for complete successful groups.
- Keep both seats of each deal together. Never give a decision model the final payout, opponent cards or later board cards.
- [Waltgrace](https://huggingface.co/datasets/waltgrace/poker-bot-sim-1.5M) describes 1.5 million synthetic heads-up hands.
  The example has betting records and results but lacks cards. The preview reports a schema error.
  Check the format and repeated folds before any use in opponent modeling.
- [Takara](https://huggingface.co/datasets/takara-ai/poker_hands/blob/main/README.md) credits an earlier Poker Hand Histories release.
  Check overlap against our existing source before counting new deals.

## How to test the first project

1. Select new training boards and separate validation boards with the existing flop split.
2. Rebuild the 750-chip re-raise and custom flop bets from legal histories.
3. Supply matching stack sizes, ranges, pot, bet menu and raise caps to both solvers.
4. Check combination order, suit mapping, action probabilities and expected chip values.
5. Label only training boards after independent checks. Keep disagreements for review.
6. Compare action frequency error and estimated chip loss on the same validation boards.
7. Reject regressions. Keep the final test partition closed.

The current CUDA simulation uses validation deals. Exclude all its hands from policy training.
