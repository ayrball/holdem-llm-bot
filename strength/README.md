# Strength test code

The rules are in [docs/STRENGTH_TESTS.md](../docs/STRENGTH_TESTS.md). When code and rules differ, the rules win.

| File | Work |
|---|---|
| `core.py` | Deals, seeds, processes for scripts, hands and blocks |
| `runner.py` | Runs many blocks with several processes and saves them |
| `records.py` | Finds and hashes every file that a run opened |
| `stats.py`, `report.py` | Intervals, pass rules and the final report |
| `bots.py` | The app bot, a rehearsal bot, and the way to the candidates |
| `candidates.py` | `price01` and `deep01`: loading, answers for many hands, proofs and the final choice |
| `fresh.py` | Answers of the exploit players in a process without candidate code |
| `memories.json` | The two fixed memories of `deep01` for the probe |
| `opponents.py` | The five development opponents and the rehearsal scripts |
| `proofs.py` | App-bot proof and CFR-NLHE proof |
| `wiz.cjs` | Starts WizGTO with 75% bets and extra bluffs |
| `players/` | Scripts and exam styles. Each runs in its own process, with the standard library only |
| `habits.py` | Habit check and difference check of the exam styles |
| `probe.py`, `leaks.py` | The weakness probe and bots with a planted leak |
| `weakness.py` | Matches against the probe, for the alarm |
| `exploit.py` | Six players that attack one known weakness each |
| `exam.py` | The lock on the final exam: entry, public random number, seed |
| `values.py` | A second, separate calculation of the probe's values |

## Exact rules of the probe

Seats, chips and tokens are the same as in `engine/hand.py`. `pot` is `Snapshot.pot`, which includes all bets of the street.

**Hand weights.** Start with weight 1 for every two-card hand of the bot that does not use a probe card or a board card. For each earlier move of the bot, multiply by the probability that the bot makes that exact move with that hand, at the state it had then. Remove a hand when a new board card uses one of its cards. If all weights are 0, stop with an error.

**Chance to win.** `wp(h)` is the share of wins of the probe's hand against `h` over all possible next board cards, with a tie as one half. The next cards never use a card of the probe, of `h` or of the board. River: exact. Turn: all 44 cards. Flop: all 990 pairs.

**Values, in chips, compared with a fold now.** `w` are the weights divided by their sum, `c` is the price of a call.

- Fold: 0. Only when `can_fold`.
- Check or call: `sum(w * wp) * (pot + c) - c`.
- Bet or raise to a total `T`: the probe adds `a = T - own street bet`. A call by the bot adds `r = T - bot street bet`. `f(h)` is the bot's fold probability with `h` after this bet. The value is `sum(w * (f*pot + (1-f)*(wp*(pot + a + r) - a)))`. A raise by the bot counts as a call here.

**Bets.** For `x` in half and one: `T = own street bet + c + round(x * (pot + c))`, moved into the legal range. The third bet is the legal maximum. Equal totals count once. `round` is Python's.

**Choice.** The highest value. Values within 0.000001 of the pot are equal. For equal values use this order: check or call, half pot, pot, all-in, fold.

**Before the flop** the probe checks or calls every time.
