# Product target: heads-up trainer that competes with GTO Wizard

Written 2026-12-25. Status: proposal. Targets are goals, not measurements.

## Position
Beat GTO Wizard at one job: teach a heads-up player why a decision was wrong.
Do not compete on library size, 6-max, tournaments or multiway pots in version 1.

## What "5x better" means (test each one)
| Measure | How to test | Target |
|---|---|---|
| Time to understand a mistake | Matched unseen hands, alternate tool order, time correct answers | 20% of baseline time with equal or better accuracy |
| Mistakes with a written reason | Count over 100 mistakes | 100%, every number checked against the solver |
| Improvement | EV loss per 100 hands, before and after 2 weeks | Larger drop than a control group |

The GTO Wizard baseline is not measured yet. Measure it before making any public claim.

## Not a target
Solver strength or speed. GTO Wizard AI beat Slumbot by 19.4 +/- 4.1 bb/100 (arXiv 2603.23660).
We have no strength result, because the bot cannot play a hand yet.

## Gates (stop if a gate fails)
1. Bot plays 1,000 hands against scripted bots with no error.
2. Web page: play a hand, then see each mistake, its EV cost and a template explanation.
3. 10 heads-up players test it. At least 5 use it again in week 2 without a reminder.
4. At least 3 of the 10 pay or pre-pay.
5. Only then: solver upgrades, value network, full library, accounts, payments.

## Blockers
- Before release, retest the solver API and saved fixtures at a revision containing LICENSE. See NOTICE.
- Menu v1g has one raise per street and no OOP lead into the previous street's bettor.
- Dumps hold 600 sampled nodes of about 890,000 per flop. This is not a browsable library.

## Rules
- Do not copy GTO Wizard's name, design, text or solutions.
- Read its terms before using its product or benchmark API for competitor work (not checked yet).
