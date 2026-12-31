# Product target: heads-up trainer that competes with GTO Wizard

Written 2026-12-25. Status: proposal. Targets are goals, not measurements.

## Position
Beat GTO Wizard at one job: teach a heads-up player why a decision was wrong.
Do not compete on library size, 6-max, tournaments or multiway pots in version 1.

## What "5x better" means (test each one)
| Measure | How to test | Target |
|---|---|---|
| Time to understand a mistake | Same 10 hands, same players, both tools, timed | 5x less time |
| Mistakes with a written reason | Count over 100 mistakes | 100%, every number checked against the solver |
| Improvement | EV loss per 100 hands, before and after 2 weeks | Larger drop than a control group |

The GTO Wizard baseline is not measured yet. Measure it before making any public claim.

## Not a target
Solver strength or speed. GTO Wizard AI beat Slumbot by 19.4 +/- 4.1 bb/100 (arXiv 2603.23660).
We have no strength result yet: the bot has only played scripted opponents.

## Gates (stop if a gate fails)
1. Bot plays 1,000 hands against scripted bots with no error. **Passed 2026-12-25** (`docs/STATUS.md`).
2. Web page: play a hand, then see each mistake, its EV cost and a template explanation. **Built 2026-12-25, partly**: full grading needs a solved flop, and single-raised and 3-bet flops are still being solved; preflop mistakes are priced by the preflop solver's model, except all-ins it almost never makes.
3. 10 heads-up players test it. At least 5 use it again in week 2 without a reminder.
4. At least 3 of the 10 pay or pre-pay.
5. Only then: own solver or GTOpen licence, value network, full library, accounts, payments.

## Blockers
- GTOpen licence: resolved. The author added Apache 2.0 (seen 2026-12-25). The pin is now e995c9c750, which contains LICENSE.
- Menu v1g has one raise per street and no OOP lead into the previous street's bettor.
- Dumps hold 600 sampled nodes of about 890,000 per flop. This is not a browsable library.

## Rules
- Do not copy GTO Wizard's name, design, text or solutions.
- Read its terms before using its product or benchmark API for competitor work (not checked yet).
