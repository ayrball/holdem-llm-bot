# Strength tests: the design for step 3

Written by Claude and challenged by Codex, 31 December 2026. **Status: built, tested and accepted by both on 31 December 2026.** One probe test (P3) failed, and the pass rules changed because of it. The evidence is in section 7. No candidate has played under this design.

**The question:** does a new bot really play better than the bot in the app, or did it only learn to beat its training partners?

**Four tests answer it:**

1. **Development match.** The new bot and the app bot play the same deals against five known opponents.
2. **Exploit players.** Six simple players attack known weaknesses of poker bots. The new bot may not do much worse than the app bot.
3. **Final exam.** The winner plays the same deals as the app bot against six styles that no bot used for training or selection.
4. **Weakness probe.** A program that can see the bot's strategy, but not its cards, looks for ways to beat it. It is an alarm only.

**Words used here**

| Word | Meaning |
|---|---|
| BB/100 | Big blinds won per 100 hands |
| Arm | One bot under test |
| Block | 100 deals. Each deal is played twice, once from each seat. One block has 200 hands for each arm |
| History | The 100 hands of one arm, in one seat order, against one opponent in one block |
| Gain | The new bot's result minus the app bot's result on the same deals |

## 1. What the saved results show

These figures come from hands that were already saved. No new match was played.

| Measurement | Result | Decision |
|---|---|---|
| Spread of the gain over the real app bot, per block | 127 (CFR-NLHE), 205 (limp-and-shove script), 153 to 217 (WizGTO versions) | Plan with 220 |
| Precision with 500 blocks at that spread | ±19 BB/100 for each opponent | A true gain of 33 passes one opponent 92% of the time, but all five only about 65% of the time |
| Gains already seen for `price01` | +43 against CFR-NLHE (spread 127), +168 to +284 against the others | At least 7 standard errors with 500 blocks, so the size is enough for this step |
| All-in luck removed from the results | Spread 41.3 became 44.7, and 40.5 became 40.1 | Do not use it. It adds work and does not help |
| False passes of a bot with no gain, 500 blocks | 2.2% to 3.1%. The target is 2.5% | Use the simple t interval over blocks |
| WizGTO decisions cut short by its clock | 0 of 449,775 | Keep WizGTO. Reject any block with a cut decision |
| GPU and processor hand comparisons | 160 checked, 0 different | The GPU may do them |
| CFR-NLHE start | 27 seconds and 1.4 GB | It needs the exception in section 4 |

The spread figures use 50 or 100 blocks, so they are estimates. Neighbouring blocks had a correlation of 0.12 and −0.06 in two older runs. Blocks use separate deals, so it should be 0. The report must also calculate each interval with groups of 10 blocks. It must warn when that interval is over 25% wider.

## 2. The bots under test

- **App bot:** `riverlab.decide` from a fixed commit, with the fixed `portable.json.gz`. An older test used the wrong "shipped" bot. So the app bot must call `riverlab.decide` directly, and never through `eval.hunl_paired.Candidate` or `eval.price_test.Assessment`.
- **Proof that it is the real app bot:** replay 5,000 saved decisions through the app's own path (`Table` and `Match`) and through the test path, with the same random draws. Compare what the bot sees, the model hash, the source label, all probabilities and the move. The allowed number of differences is 0. The backup rule stays in, because the real app bot uses it for about half of its moves.
- **Candidates:** `price01` first, then `deep01`. Each has a manifest with the hash of every weight and source file.
- **What a bot sees:** only the `Snapshot` of its own seat. It never gets the deal, the opponent's cards, the name of the opponent or the test.
- **Damaged model:** the test refuses to start when `strategy.BACKUP_ON_DAMAGE` is on.
- **Illegal move or crash:** the whole run stops. A failed hand is never skipped.

**Choice between candidates**

- Neither passes the development rules: choose neither.
- One passes: choose that one.
- Both pass: choose `price01`, because it is simpler. Choose `deep01` only if the lower 95% limit of its gain over `price01`, averaged over the five opponents, is above 0.

## 3. The opponents

### Development: five known opponents

| # | Opponent | Why |
|---|---|---|
| D1 | CFR-NLHE v0.5.5 | The strongest opponent on this computer |
| D2 | WizGTO, original | It adapts to the player |
| D3 | WizGTO with 75% pot bets and extra bluffs | It shows if a bot only knows the original 60% bet size |
| D4 | The limp-and-shove script from the review | It attacks the known leak of the app bot |
| D5 | The `pressure` script in `eval/matches.py` | It bets with every hand |

All five have met Riverlab bots before. They can never count as unseen. The same is true for Slumbot, the PyPokerEngine players and the other `eval/matches.py` scripts. Slumbot does not offer the same deal twice, so it is not in these tests.

### Final exam: six unseen styles

| # | Style | What it does | What varies between players |
|---|---|---|---|
| E1 | Rock | Plays few hands. Bets only strong hands. Folds to pressure | Hands played, folding point |
| E2 | Caller | Plays many hands. Calls too much. Almost never bluffs | Calling point, hands played |
| E3 | Bluffer | Raises and bets often, with large overbets | Bluff rate, bet size from 1.25 to 2 pots |
| E4 | Trapper | Checks strong hands, then raises | Trap rate, raise size |
| E5 | Odd sizes | Limps, raises the minimum, leads into the raiser, bets 20% to 180% of the pot | Each size and limp rate |
| E6 | Counter-puncher | Starts with sound pot odds. After 20 hands it attacks the habits it has seen | Speed and strength of the change |

- Each block draws a new player of that style. So 500 blocks test 500 players, not one lucky choice. Both arms meet the same players.
- Each style sees only its own cards and public moves. It judges its hand with its own small code, not with a Riverlab model.

**Habit check before freezing.** Each style plays only CFR-NLHE. It must not meet the app bot or a candidate, so nobody can tune it for or against them. The targets are fixed now:

| Style | Hands played, both seats | Folds to a bet after the flop | Bets when it can | Raises after its own check | Other target |
|---|---|---|---|---|---|
| E1 Rock | 15% to 35% | 55% to 80% | 10% to 30% | Under 5% | Weak hands in under 5% of its bets |
| E2 Caller | 70% to 95% | 10% to 30% | 5% to 25% | Under 5% | Raises under 5% of bets it meets |
| E3 Bluffer | 70% to 95% | 25% to 50% | 55% to 85% | 5% to 20% | Over half of its bets are above 1 pot |
| E4 Trapper | 45% to 75% | 35% to 55% | 15% to 40% | 25% to 50% | Checks at least 60% of its strong hands first |
| E5 Odd sizes | 60% to 90% | 30% to 55% | 40% to 65% | 5% to 20% | Limps 40% to 80% of button hands. At least 80% of its bets are outside the app menu |
| E6 Counter-puncher | 50% to 80% | Changes | Changes | 5% to 20% | After 50 hands, its bluff rate against a scripted folder is at least twice its rate against a scripted caller |

- **Different from each other:** all 11 opponents answer the same 2,000 saved positions. Their moves fall into five groups: fold, check or call, small bet, normal bet, overbet. The difference between two opponents is a number D. At each position, add the five differences in chance (without the sign) and divide by 2. D is the average over the 2,000 positions. D must be at least 0.15 (15 percentage points) between each exam style and every other opponent. Random draws make D a little larger, so first subtract the D between two samples of the same style. The report also shows the differences in overall rates. They are not a rule, because two players can bet equally often in very different positions. Codex and Claude fixed this text on 31 December 2026, before any bot met a style. If a style misses a target, change the style and run the check again. No score against a Riverlab bot is involved.
- After the check, the hash of the style code goes into this file. A later change makes a new exam version.

**Exam version `a47a6ba24e5b9f6b`, frozen on 31 December 2026.** The file hashes are in `strength/players/styles.sha256`. All six styles pass every habit target in 4,000 hands each. The smallest D of each style, before and after the noise is subtracted:

| Style | Closest opponent | D | Noise | D minus noise |
|---|---|---|---|---|
| Rock | WizGTO | 0.247 | 0.014 | 0.233 |
| Caller | WizGTO | 0.344 | 0.008 | 0.336 |
| Bluffer | Odd sizes | 0.329 | 0.048 | 0.281 |
| Trapper | Counter-puncher | 0.295 | 0.032 | 0.263 |
| Odd sizes | Counter-puncher | 0.322 | 0.044 | 0.278 |
| Counter-puncher | WizGTO | 0.225 | 0.016 | 0.209 |

**No strong, balanced opponent is in the exam.** The only one on this computer is CFR-NLHE, and the bots trained with it. Slumbot is strong and independent, but it is an outside service and cannot repeat a deal. It can be a separate report in step 4 if the owner agrees. It is not part of the pass rule.

**The code enforces this.** `python -m strength.exam` makes the entry and the seed. The runner refuses an exam style without an open entry, and it refuses a second test of the same candidate.

**What "unseen" means.** Claude and Codex can both read the style code, so the styles are not secret. Unseen means that no training and no choice of a bot used them. Four controls protect this:

1. A test fails if code in `learning/` imports the styles or reads the exam results. The reviewer also reads the candidate code and its training list for rules aimed at the styles.
2. **Nobody can choose the exam deals.** First, all files are frozen and their hashes go to GitHub with a future round number of the public random service [drand](https://drand.love). After that round appears, its value and the hashes together make the exam seed. The seed sets the deals and the players. Anyone can check it later.
3. `docs/STRENGTH_EXAMS.md` lists every exam. The entry is pushed before the exam starts. A failed or stopped exam stays in the list.
4. **One opening uses up all six styles.** After that they become development opponents. The next exam needs new style families.

## 4. Fair and repeatable matches

- **Deals:** both arms get the same cards, both seats, the same opponent player and the same random draws for the same public moves. All opponents in a test use the same deals in the same block.
- **Flops:** development uses validation flops (175 types) without the 8 that `price01` used in training. The exam uses the test flops (165 types). None of 7,455 sampled deals from saved matches used a test flop. Deals come from a normal shuffle, and deals with other flops are skipped. So each allowed flop type keeps its natural frequency.
- **Seeds:** every seed comes from a hash that starts with `strength-v1`, so older runs cannot share one. A list of run keys refuses a key that another strength run used.
- **New process for each history:** WizGTO and every script or style start as a new process for each arm, seat order and block. The bots under test get a new, empty memory for each history.
- **Exception for CFR-NLHE:** it needs 27 seconds to load. New processes would add about 7.5 hours for each arm. It is a fixed table, so one process may serve many histories after this proof. First, read its code for stored state and list all of it. Then compare the full probabilities, not only the moves, with a fresh process on 5,000 positions. Include repeated positions, unusual bet sizes, mixed histories, both arms in turn, and one run of 50,000 decisions. The allowed number of differences is 0. Repeat the proof for each new version. **This changes the agreed wording of step 3.**
- **Exception for the exploit players:** they are the app bot with one forced rule, so they run in the process of the bot under test. The app bot has no memory. A search of the candidate code found nothing that changes the shared modules. Section 7 lists the check that proves it before step 4.
- **WizGTO clock:** a decision with the `:short` mark cancels the block. The block runs again from the start with the same seed. A run may have three cancelled blocks. The fourth stops the run.
- **Size:** 500 blocks for each opponent and arm. That is 50,000 deals and 100,000 hands. The number is fixed. No early stop and no extra blocks.
- **No early look:** the runner prints only the number of finished blocks. The report tool refuses to open an incomplete run.
- **Records:** each run saves the hash of every project file, weight file and opponent file that it opened, found automatically. A hand-written list missed `portable.json.gz` before. It also saves the library versions, seeds and every move.
- **Second check:** `eval.hunl_progress.settle` calculates each payoff again without PokerKit.
- **Load:** at most 6 game processes. Each may start one small process for its opponent. Each CFR-NLHE process needs 1.4 GB, and about 15 GB is free.

## 5. The pass rules for a candidate

All limits below are the ends of a 95% interval over blocks. All sizes and allowances are fixed before the first candidate hand.

**Development match, all three of these:**

1. Against each of the five opponents, the lower limit of the gain is above 0.
2. Against each of six **exploit players**, the lower limit of the gain is above −25 BB/100. This is a separate run of 500 blocks for each player and arm. The allowance is the same as in the final exam.
3. The probe gives **no alarm**. For each matched block, calculate the candidate's loss minus 1.10 times the app bot's loss. The alarm sounds when the one-sided 95% lower limit is above 0, and then the candidate fails. No alarm proves nothing.

The six exploit players are the app bot with one forced rule. They bet on their street when nobody has bet. The flop and turn players do this with every hand. The river players do it only with three of a kind or better, and only when their hand is a better kind than the board alone.

| Player | Attacks | Forced bet |
|---|---|---|
| `flop-half`, `flop-pot` | Folds too much on the flop | Half pot, pot, with every hand |
| `turn-half`, `turn-pot` | Folds too much on the turn | Half pot, pot, with every hand |
| `river-pot`, `river-2pot` | Calls too much on the river | 1 pot, 2 pots, with three of a kind or better |

**Why rules 2 and 3 changed on 31 December 2026, before any candidate played:** the first version had a pass rule on the probe alone. Test P3 failed (section 6). It showed that a bot can lose less to the probe when it folds more, because it leaves before its larger mistakes. So a good probe result is not evidence of safety. Claude and Codex both chose this replacement. Codex proposed an allowance of 10 BB/100. The document uses 25, because 500 blocks measure to ±8 to ±17 BB/100 in the rehearsal below. The plan uses ±19, for candidates that differ more from the app bot. With 10, an equal bot would usually fail.

A rehearsal of 100 blocks measured the spread (app bot and rehearsal bot):

| Player | App bot's result (95% limits) | Spread of the gain | Precision with 500 blocks | An equal bot passes with 25 | With 10 |
|---|---|---|---|---|---|
| `flop-half` | +56 (+21 to +91) | 162 | ±14 | 93% | 28% |
| `flop-pot` | +115 (+76 to +155) | 179 | ±16 | 88% | 24% |
| `turn-half` | +41 (+6 to +76) | 167 | ±15 | 92% | 27% |
| `turn-pot` | +106 (+69 to +143) | 189 | ±17 | 84% | 22% |
| `river-pot` | −22 (−41 to −2) | 90 | ±8 | >99% | 70% |
| `river-2pot` | −63 (−86 to −40) | 105 | ±9 | >99% | 56% |

These chances are for one player. It is harder to pass all six: about 60% for an equal bot if the results are independent. A bot that is 20 BB/100 better passes almost always.

The app bot loses to both river players. This suggests that it calls too much on the river, but it does not prove the cause.

**Final exam, both of these:**

1. Take the average gain over the six styles inside each block, with equal weight. Its lower limit is above 0.
2. For each style, the lower limit of the gain is above −25 BB/100. A bot with a true gain of 10 passes this for one style about 94% of the time. A bot that really loses 25 passes 2.5% of the time.

The average says how the bot does against this mix of six styles. It is not a promise for other players.

**Words for the result**

| Result | Report as |
|---|---|
| Lower limit above 0 | Better |
| Upper limit below 0 | Worse |
| Upper limit below 10 BB/100, and 0 inside | No useful gain |
| All other results | Unclear. This is not a pass, and it does not prove that there is no gain |

**An unclear result is not a pass, and the test does not run again for the same candidate.** More attempts would let a weak bot pass by luck. The candidate needs a real change first.

Every report lists the worst opponent first. It also shows the bot's own result, not only its gain. A bot can gain 40 and still lose.

## 6. The weakness probe

**Method:** local best response, from [Lisý and Bowling, 2016](https://arxiv.org/abs/1612.07547). At each move the probe does this:

1. It asks the bot what it would do with every possible hand. From the bot's earlier moves, it works out how likely each hand is.
2. It calculates the value of a fold, a call and three bets: half pot, pot and all-in. It assumes that both players check to the end after that.
3. It plays the best one.

**Rules**

- The probe never sees the bot's real cards. A test swaps the bot's hidden cards and requires the same probe move whenever the public moves are the same.
- Before the flop, the probe only checks or calls. So it does not search for weaknesses in raises before the flop. Step 5 checks preflop.
- The probe really plays the hands. Its true average win is a **lower limit** of what a perfect opponent could win. A measured average can be too high by luck, so report the lower end of its 95% interval. A small number does not prove that the bot is safe.
- After each bot move, also before the flop, it updates how likely each hand is. It removes hands that use its own cards or the board. After its own possible bet, it uses only the hands that would not fold.
- A question about all hands must not change the bot's memory or show a future random draw. A test asks the questions twice and compares the bot's state.
- Its answers for all hands must equal the bot's normal answers on 10,000 decisions. The allowed difference is 0.000001.
- `deep01` changes with its memory. Test it with three fixed memories: empty, 50 hands against CFR-NLHE and 50 hands against WizGTO. Report the worst. This does not cover other memories.

**Cost:** one question about all hands takes 0.3 to 2.0 seconds now, measured on saved positions. A decision needs about four questions. Stored hand comparisons and grouped network calls must bring the average decision under 1.5 seconds. If not, stop and change the design before the long run.

### Probe validation and limits

| Test | Pass rule |
|---|---|
| P1. Small river game with a known answer | See below. Correct within 0.001 of the pot |
| P2. 200 flop, 200 turn and 200 river positions, with ties, raises and all-ins | Separate code calculates the hand chances and the value of each choice. Both agree within 0.000001 of the pot |
| P3. Folds too much: CFR-NLHE that always folds to a flop bet of at most the pot | See below |
| P4. Calls too much: CFR-NLHE that never folds on the river | See below |
| P5. The same two leaks at 25% strength | Report only. It shows if the probe finds these two leaks at a lower strength |

**P1:** the pot is 1. The bot has the best hand half of the time and a hopeless hand half of the time. The probe always holds a hand between them. The bot can bet 1.

- *Correct play:* the bot always bets its best hands and half of its hopeless hands. A call and a fold have the same value for the probe. The probe wins 0.25 on average.
- *Planted leak:* the bot bets all its hopeless hands. The probe must always call, and it must win 0.50.

**P3 and P4 must show the right cause, not only a win.** Both of these are necessary:

1. **Right moves:** take 500 saved positions where the leak matters: flop positions for P3, river positions for P4. Separate code calculates the best choices against the planted bot and against the normal bot. The probe must make a best choice every time, against both. Any choice within 0.000001 of the pot of the highest value counts as a best choice, because several can be equal. In at least 100 of the 500 positions, the two bots must have no best choice in common. Select these positions before the probe is tested.
2. **Right result:** play from 2,000 saved positions of the same kind. The probe wins more from the planted bot than from the normal one, with a lower limit above 0. First measure the spread on 200 other positions. If 2,000 is too few for a clear answer, set the larger number before the test.

**Sizes, fixed on 31 December 2026 before the main runs.** The pilots used 200 other positions each.

| Test | Pilot gain (95% limits), BB/100 | Needed for a 90% chance | Fixed size |
|---|---|---|---|
| P3 | −60 (−701 to +581) | 11,214 positions | 20,000 positions |
| P4 | +1,845 (+28 to +3,663) | 440 positions | 2,000 positions |

The P3 pilot is too small to show a gain. Its spread is 4,539 chips for each position, because all-in hands win or lose about 20,000 chips. The probe's own calculated gain in the same positions is 139 on average, and never below 0. The needed size uses that gain and the measured spread. If the main run does not pass, P3 fails.

**Results of the main runs**

| Test | Normal bot loses | Planted bot loses | Gain (95% limits), BB/100 | Result |
|---|---|---|---|---|
| P3 | 2,115 | 2,023 | −92 (−146 to −37) | **Failed** |
| P4 | 2,463 | 4,554 | +2,091 (+1,696 to +2,486) | Passed |

**P3 failed, and no other test counts in its place.** The cause was checked on 3,000 new positions:

1. *The checks found no error in the calculation.* When both players check to the end after the first choice, the real result differs from the calculated value by 25 (±320) chips for the normal bot and 24 (±312) for the planted bot. These limits are wide, but the second calculator (P2) also agrees.
2. *The planted leak hides larger mistakes.* After the same first bet, the normal bot loses 340 (±220) chips more than the planted bot. It stays in the hand and makes larger mistakes against turn and river bets above 2 pots. The planted bot has left the hand. The probe looks only one move ahead, so it does not plan for that later profit.

A simple script that bets half pot on every flop does find this leak: +342 (+316 to +367). That is why simple exploit players are now in the pass rules.

**What the project may say:** the probe cannot compare how safe two bots are. It is an alarm only. Steps 3 and 4 make no general claim about how easy a bot is to beat.

A simple script that knows the leak plays the same positions. Its result is in the report, but it is not a pass rule.

**Why the P3 leak stops at the pot (changed on 31 December 2026, before the main run; Codex agreed):** CFR-NLHE has no trained answer to a very large all-in on the flop. It folds or calls at random, 50% each, with every hand. The first P3 bot folded to every flop bet. This removed that larger weakness, so the probe won less from it: -1,363 BB/100 on 60 rehearsal positions (-2,627 to -99). Now the planted bot folds only to a bet or raise of at most pot size. A pot-sized raise has its normal poker meaning: the player first calls, and then raises by the size of the pot. So the bot folds when the amount to call is not more than all other chips in the pot. For larger bets it plays as normal. On the same 60 positions the calculated gain was never below 0, and it was above 0 on 31. So P3 proves nothing about folds to bets above the pot. If this version fails, P3 fails. No other leak may replace it.

The leaks are in CFR-NLHE and not in the app bot. The app bot has large leaks of its own, and they could hide the planted one.

## 7. Step 3 is done when

1. All six styles pass their habit check, and their hash is in this file.
2. **App bot against itself:** two arms with the same bot give 0 different hands in 20 blocks against each of the five development opponents, the six exploit players and two simple rehearsal scripts.
3. **Repeat:** the same blocks in another order, with 1 and 6 processes, and with other work on the computer, give identical moves.
4. **Planted fault in the test itself:** the report tool rejects a missing block, a changed file, a repeated seed and a wrong payoff.
5. The probe passes P1, P2 and P4, and the P3 failure and its cause are in this file. The probe alarm has a fixed number of blocks. That number comes from the spread of the paired difference between the app bot and a rehearsal bot. It must give a 90% chance of an alarm when a bot loses 1.5 times as much as the app bot. The report shows the total computer time, with all three `deep01` memories. Claude and Codex review that cost before step 4.
6. The app-bot proof and the CFR-NLHE proof pass.
7. Claude and Codex both accept the evidence. `price01` and `deep01` play for the first time in step 4.

**The app bot and the candidates never meet the exam styles in step 3.** The habit check runs the styles through the same runner with CFR-NLHE as the player. So the runner is tested, and no exam score exists before the exam.

### Evidence, 31 December 2026

| # | Check | Result |
|---|---|---|
| 1 | Exam styles | Pass. Version `a47a6ba24e5b9f6b`. The code refuses an exam without an open entry |
| 2 | App bot against its copy, 13 opponents, 20 blocks each (104,000 hands) | Pass. 0 different hands |
| 3 | The same blocks shuffled with 6 processes under load, and reversed with 1 process | Pass. 0 different hands in both |
| 4 | Faults planted in the report tool: missing block, changed file, repeated deal, wrong payoff | Pass. All rejected |
| 5 | Answers for all hands equal the normal answers: app bot 11,000 decisions, CFR-NLHE 14,385 | Pass. 0 different |
| 5 | Average time of a probe decision against the app bot (limit 1.5 seconds) | Pass. 0.40 seconds |
| 5 | P1 | Pass. 0.25 and 0.50 |
| 5 | P2, 600 positions | Pass. 0 missed best choices, largest gap 0.0000000000002 of the pot |
| 5 | P3, right moves on 500 positions (102 with different best choices) | Pass. 1,000 of 1,000 |
| 5 | P3, right result on 20,000 positions | **Fail.** −92 (−146 to −37). See section 6 |
| 5 | P4, right moves on 500 positions (190 with different best choices) | Pass. 1,000 of 1,000 |
| 5 | P4, right result on 2,000 positions | Pass. +2,091 (+1,696 to +2,486) |
| 5 | P5, leaks at 25% strength (report only) | River calls: +407 (+221 to +593). Flop folds: −48 (−172 to +76), not found |
| 6 | App-bot proof: 5,000 saved decisions, 5 fields | Pass. 0 differences |
| 6 | CFR-NLHE proof: 5,000 positions, 60,500 comparisons | Pass. 0 differences |

**Probe alarm: 200 blocks for each bot.** The pilot used 30 blocks. The app bot loses 352 BB/100 to the probe (263 to 442). The rehearsal bot loses 895 (736 to 1,055), and it sets off the alarm. A 90% chance to find a bot that loses 1.5 times as much needs 59 blocks at the measured spread, or 172 with careful limits.

**Computer time for step 4, estimated from these runs with 5 or 6 processes at the app bot's speed:**

| Match | Time for each bot |
|---|---|
| Five development opponents, 500 blocks each | 20 minutes |
| Six exploit players, 500 blocks each | 20 minutes |
| Probe, 200 blocks | 1.6 hours |

The probe needs about 8 hours for the app bot, `price01` and three `deep01` memories. The first two rows need about 2 hours for three bots. A slower candidate needs more time. `deep01` was timed in step 4.

**Decision, 31 December 2026:** Claude and Codex both accept step 3. P3 stays failed. Before the first candidate hand:

1. Freeze the rules, sizes, allowances and opponent versions.
2. Compare each candidate's answers for all hands with its normal answers on 10,000 decisions. The allowed difference is 0.000001.
3. Time each candidate, and correct the estimate above.
4. Compare the exploit players with a candidate loaded and in a fresh process, on 5,000 decisions. The allowed number of differences is 0.

### Step 4: checks and frozen plan, before the first candidate hand

The owner started step 4 on 31 December 2026, for both candidates. The exam stays locked.

| Check | price01 | deep01 |
|---|---|---|
| Same moves and labels as in the saved matches of 28 and 29 December | 5,394 decisions, 0 different | 5,735 decisions, 0 different |
| Answers for all hands equal the normal answers, 10,000 decisions for each bot and memory (limit 0.000001) | 0 different | 0 different with each of the three memories. Largest gap 0.0000006 |
| Exploit players in a fresh process and with the candidate loaded, 5,000 decisions | 0 different | 0 different |
| Average time of a probe decision, 5 processes together (app bot 0.33 seconds) | 0.42 seconds | 0.42 to 0.44 seconds |

**The two memories with 50 hands** are in `strength/memories.json`. They are the first 50 hands of one history in the saved `deep01` matches against CFR-NLHE and WizGTO (block 0, first leg). So no new hand was needed. Only the public moves are kept.

**Corrected time:** about 2 hours for the first two runs together, and 9 to 10 hours for the probe run.

**Reviews before the start:** Codex rejected the first version twice, because of checks around the bots and the choice. No candidate had played. All points are fixed, and Codex accepted the final version.

**The three runs.** They run one at a time, because WizGTO has a clock. Nobody opens a result before all three are complete. Each run has one use. The names, run keys and sizes are fixed here:

| Run and run key | Bots | Opponents | Blocks |
|---|---|---|---|
| `step4-match` | app, price01, deep01 | The five development opponents | 500 |
| `step4-exploit` | app, price01, deep01 | The six exploit players | 500 |
| `step4-probe` | app, price01, deep01, deep01-cfr50, deep01-wiz50 | The probe | 200 |

- In the first two runs, `deep01` starts each history of 100 hands with an empty memory and learns from the public moves. In the probe run, its memory never changes.
- For `deep01`, the probe rule uses the memory with the worst result. An alarm with one memory is an alarm.
- The pass rules are in section 5 and the choice rule is in section 2. Nothing changes after the first hand. All three runs finish, also when a bot already failed one rule.
- `python -m strength.candidates play match` (or `exploit`, `probe`) starts a run with exactly this plan. `python -m strength.candidates choose` checks the three plans again and gives both verdicts and the choice.

### Step 4: result

All three runs finished on 1 January 2027, with every block. **Neither candidate passes. The choice is none, and the final exam stays closed.**

| Rule | price01 | deep01 |
|---|---|---|
| Better than the app bot against each of the five development opponents | **Fail** (4 of 5) | Pass (5 of 5) |
| Lower limit above −25 BB/100 for each of the six exploit players | Pass (6 of 6) | **Fail** (5 of 6) |
| No probe alarm | Pass | Pass, with all three memories |

Results are BB/100 with 95% limits. "Gain" is the candidate's result minus the app bot's result on the same deals.

| Opponent | App bot | price01 | Gain | deep01 | Gain |
|---|---|---|---|---|---|
| CFR-NLHE | −68.7 | −17.9 | +50.8 (+39.2 to +62.4) | −14.4 | +54.3 (+43.2 to +65.5) |
| WizGTO | −209.1 | +40.6 | +249.7 (+235.8 to +263.6) | +64.5 | +273.6 (+258.7 to +288.4) |
| WizGTO, 75% pot | −158.8 | +11.0 | +169.8 (+157.1 to +182.4) | +26.0 | +184.8 (+171.6 to +198.0) |
| Limp and shove | −241.5 | +59.7 | +301.2 (+283.1 to +319.4) | +73.9 | +315.4 (+297.3 to +333.6) |
| `pressure` | +575.6 | +539.6 | **−35.9 (−49.1 to −22.8)** | +758.0 | +182.5 (+156.0 to +208.9) |
| `flop-half` | +30.7 | +118.4 | +87.7 (+70.7 to +104.7) | +33.5 | +2.8 (−16.7 to +22.4) |
| `flop-pot` | +103.6 | +135.8 | +32.2 (+13.8 to +50.6) | +49.9 | **−53.7 (−74.0 to −33.5)** |
| `turn-half` | +40.0 | +101.0 | +61.0 (+46.8 to +75.2) | +91.6 | +51.6 (+35.3 to +67.9) |
| `turn-pot` | +112.4 | +120.0 | +7.6 (−7.9 to +23.2) | +129.4 | +17.0 (−0.0 to +34.1) |
| `river-pot` | −32.8 | +18.0 | +50.8 (+43.2 to +58.5) | −0.1 | +32.7 (+22.6 to +42.7) |
| `river-2pot` | −75.5 | +16.5 | +92.0 (+82.1 to +101.9) | +6.9 | +82.4 (+70.2 to +94.6) |

The app bot loses 399 to the probe. `price01` loses 243. `deep01` loses 187, 200 and 301 with its three memories.

**What this says**

- Both candidates gain on average, and both still win against the opponent that made them fail. They win less there than the app bot does.
- `deep01` probably folds too much against a pot-size bet on every flop. The test shows the loss, not its cause.
- Both candidates still lose to CFR-NLHE, the strongest opponent here. No bot in this test is strong enough to be a teacher.
- The rules stay as they are. The same two bots do not play these tests again. A candidate needs a real change first.

**Checks:** separate arithmetic from the saved hands gives the same numbers. Codex read the code, calculated both failures and the probe alarms again, and agrees with the verdict. Codex did not do a full audit of every hand.

**Time:** the probe run needed 12.5 hours, not 9 to 10. The bots play one move at a time on the processor, and the graphics card was almost idle. Other programs also used the processor. Before another long bot test, write a version that plays many hands together.

## 8. Build order

| Part | Work | Computer time (estimate) |
|---|---|---|
| A | Runner, records, statistics, report tool | Minutes |
| B | Five development opponents, CFR-NLHE proof | Minutes |
| C | Six styles and habit check, then freeze | Under 1 hour |
| D | Probe, P1 and P2, speed check | Minutes |
| E | Probe P3 to P5 | 1 to 3 hours |
| F | Repeat tests, then the Codex checkpoint | Under 1 hour |

Section 7 has the time estimate for step 4: about 10 hours for all bots, most of it for the probe. New code goes in one folder, `strength/`. It replaces the separate match scripts for new tests. Old scripts and results stay as they are.

## 9. What these tests cannot show

- They do not measure skill against real people. Step 8 does that.
- The styles are programs that Claude and Codex wrote. They cover known habits, not every player.
- A pass means "better than the app bot". It does not mean "close to perfect play" or "as good as GTO Wizard".
