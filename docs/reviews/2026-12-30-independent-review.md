# Independent review of the hold'em project

**Reviewed:** `E:\projects\holdem-llm-bot`, frozen copy of 30 December 2026, 03:14. Line numbers are from that copy.
**Rules followed:** review only. I changed nothing in the project. CFR-NLHE was loaded from the project folder as read-only data, and a file check found no changes there. `AGENTS.md` and `HANDOFF.md` do not exist, so they were skipped.

**Evidence labels**
- **Verified**: measured, reproduced, or read directly in the source.
- **Likely**: strong evidence, but one link was not tested.
- **Hypothesis**: a judgement or an estimate.

**Terms**
- **BB/100**: big blinds won per 100 hands. Folding every hand loses 75 BB/100.
- **[a, b]**: the 95% range for a result. If it includes 0, the sign is not proven.
- **Shipped bot**: the bot inside Riverlab today.
- **Research bots**: `price01`, `cycle01`, `patterns01`, `deep01` to `deep03`. The app uses none of them.
- **Fallback**: the simple rule the shipped bot uses when a hand leaves its tables (`riverlab.py:76-101`).

---

## 1. Executive summary

**The project has a correct card engine, honest arithmetic and a usable web page. It does not have a strong poker player, trustworthy advice, or a product that can compete with GTO Wizard.** Stop the current training loop. Fix the wrong advice, then build a live solver that grades real decisions.

1. **The shipped bot is very weak (Verified).** It lost 221.5 BB/100 to WizGTO [−258.8, −186.4]. That is about three times worse than folding every hand. A fixed script I wrote, which never bluffs, also beat it. The bot scored −218.9 [−280.5, −157.9].
2. **The best research bot's winnings against WizGTO depend on one habit (Verified).** WizGTO always bets 60% of the pot, and the model has a hand-written flag for that size. At 60%, `deep01` scored +62.4 [+46.5, +78.2] BB/100. At four other sizes, it averaged +4.2 [−12.2, +19.8].
3. **The research bots are still much better than the shipped bot (Verified).** They beat my fixed script and lose far less at every WizGTO bet size. The app does not use them.
4. **The advice is not safe to teach from (Verified).** The preflop chart always opens J-2 offsuit but folds 7-6 offsuit 99% of the time. The fallback tells players to call a two-thirds pot turn bet with ace high.
5. **There is no live solver bot (Verified).** `PLAN.md:218-228` put it first in October. `docs/PRODUCT.md` moved solver strength behind graded lessons on 25 December. I recommend it again, because played hands cannot get an EV grade without solver values. A stored library could also supply them for the hands it covers.
6. **Almost none of the work is protected (Verified).** Git holds 2 commits, both from 25 December. 252 entries are untracked, including the whole app.

---

## 2. Project score: 27 out of 100

This score is a judgement. It measures distance to your stated goal, not effort.

| Part | Weight | Score | Points |
|---|---:|---:|---:|
| Playing strength that users get | 25% | 8 | 2.0 |
| Correct and useful teaching | 25% | 16 | 4.0 |
| Engineering base | 20% | 55 | 11.0 |
| Research method and validation | 15% | 40 | 6.0 |
| Product and market progress | 15% | 25 | 3.8 |
| **Total** | | | **26.8** |

A fair reader could score it from 20 to 38. No fair weighting makes it a competitor to GTO Wizard today.

## 3. Subsystem scores

| Subsystem | Score | Main reason |
|---|---:|---|
| Card and betting engine | 82 | 20,000 random hands with no rule or chip fault |
| Reporting honesty | 80 | Every number recomputed was correct; some wording is misleading |
| Local server and API | 66 | Good local security; one global lock; hands only in memory |
| Data pipeline | 62 | Strong hashes and splits; big-pot lines are missing |
| Test suite | 60 | 938 tests, many good; 12 fail; key behaviour untested |
| Solver integration | 55 | Works offline; not used during play |
| Solver distillation (copying the solver into a small network) | 50 | 4 to 14 times the solver's own error on reached spots |
| User interface | 48 | Clean play screen; overloaded Progress screen |
| Front-end code | 45 | Strong checks; one 5,789-line file |
| Validation method | 40 | Correct arithmetic; same two opponents for training and testing |
| Maintainability | 30 | Almost no version history; research mixed with product |
| GPU use | 25 | Good for solving; almost idle in matches |
| Preflop strategy | 22 | Visible errors; no limps; estimated postflop values |
| Recursive or "RL" training | 22 | One capped step against two fixed bots |
| Training content | 20 | 192 drills on 15 flops |
| Opponent modelling | 20 | Mostly identifies which of 2 bots is playing |
| Explanations | 15 | Numbers without reasons; some reasons are wrong |
| Language model part | 15 | About 3 times the error of the small network |
| Shipped playing strength | 8 | See section 6 |
| Hand analysis | 8 | 0 of 30 played decisions received an EV grade |
| Market readiness | 6 | No testers, accounts or licence clearance |

---

## 4. Findings by severity

### Critical

| ID | Finding | Status |
|---|---|---|
| C1 | **The fallback rule compares your hand with a random hand.** A player who shoves has strong hands, not random ones. On Q♠7♣2♦, facing 19,750 chips into a 500 pot, it calls with Q♥3♣ 98% of the time, 9♥9♣ 78% and 7♥6♣ 57%. The numbers change by some points with the suits, because it uses only 192 samples. | Verified three times |
| C2 | **The shipped bot leaves its model on common actions.** Limps, most raise sizes and a bet that is one chip off (1,312 instead of 1,313) all go to the fallback. It was used on 57.3% of decisions against Slumbot and 66% against CFR-NLHE. | Verified |
| C3 | **The preflop chart is not fit to teach from.** Similar hands get opposite answers (section 5). These hands are probably worth almost 0 EV, so the direct chip cost may be small. The flop solves and drills use ranges from this chart, so their answers inherit its errors. | Verified for the chart; Likely for the effect on drills |
| C4 | **Hand review does not grade mistakes.** In 9 played hands, 0 of 30 decisions got a solver grade. Gate 2 in `docs/PRODUCT.md` requires each mistake and its cost. `docs/STATUS.md:14` already says this. | Verified |
| C5 | **The app is not in version control.** `riverlab.py`, `serve.py`, `web/` and `learning/` are untracked. `data/` and `dist/` are ignored, so no model has a copy in Git. | Verified |

### High

| ID | Finding | Status |
|---|---|---|
| H0 | **There is no live solver bot.** October's `PLAN.md` made it the first milestone. The later product plan put it after the user tests. Without it, off-menu hands cannot be solved or graded. | Verified |
| H1 | **Training and testing use the same two opponents.** Fresh deals do not make a fresh test. No unseen opponent is in the pass rules. | Verified |
| H2 | **The 60% bet size is written into the features by hand.** Section 6.2 shows that most of the winnings against WizGTO disappear without it. | Verified |
| H3 | **The "EV gap" headline hides the real distance from the solver.** The project reports 1.77% against 1.47% for the solver. Weighted by how often each hand and spot occurs, the shipped model is 4 to 14 times the solver's gap (section 7). | Verified twice |
| H4 | **Solver files drop big-pot lines.** All 206 solver files stopped at the 600-node limit. 18.2% of the turn lines checked have no river. The missing lines have a median pot of 11.4 times the start, against 4.75 for the kept lines. | Limit verified twice; the rest by one specialist |
| H5 | **Nothing measures exploitability.** Exploitability is how much a perfect opponent could win. EV gap and match results do not show it. | Verified |
| H6 | **Licences block the next version, not the current app.** I found no AGPL code in the app's file list (`scripts/package.py:10-18`). A live solver would change that: `postflop-solver` is AGPL-3.0. The pinned GTOpen version is older than its licence file; `NOTICE` says so. The CFR-NLHE engine dependency and the `NoLimitHUPoker` dataset have no licence. The project already records these facts. | Verified; get legal advice |
| H7 | **The planned final benchmark is closed.** GTO Wizard's benchmark no longer takes registrations. `PLAN.md:48,224` depends on it. | Verified on its public client page |
| H8 | **App code changed while its test suites were paused.** See log lines 2288, 2311, 2319 and 2346. | Verified |
| H9 | **The best research bots have no route into the app.** `docs/MODELS.md:45-52` has a promotion rule, but only for the small solver-copy network. It does not cover `price01` or `deep01`, and the app has no code to load them. | Verified |

### Medium

| ID | Finding | Status |
|---|---|---|
| M1 | 12 of 938 tests fail on the frozen copy. 9 exceed the Windows command length limit, 1 is out of date, and 2 need archives that the copy does not hold. | Reproduced |
| M2 | A damaged model file makes bot turns return error 500. There is no recovery. | Reproduced |
| M4 | A bot error after your move leaves a half-applied hand. | Error reproduced; the rest read |
| M5 | One lock covers all bot thinking (92 to 263 ms for a fallback decision). It blocks more than one user. | Reproduced |
| M6 | The preflop solve script accepts `stopped` and `idle` as success. | Read |
| M7 | Against an open raise of 875 or more, the bot can only fold, call or shove. | Reproduced |
| M8 | The menu has no turn lead bet after calling the flop, and one raise per street. | Verified |
| M9 | Clipping training values lowers call values on average (0.177 to 0.128 of the pot). It does not change the average for raises. The effect is on the flop. | Verified twice |
| M10 | The `cycle01` pass rule is weak. In each round, a model with no gain passes 6.2% of the time. A true gain of 5 BB/100 passes only 20% of the time. | Verified by calculation |

### Low

| ID | Finding | Status |
|---|---|---|
| L1 | In limped pots, a 33% bet rises to the 100-chip minimum and then does not match the tree. | Reproduced |
| L2 | The server has no request timeout and no frame protection header. | Reproduced |
| L3 | Active hands are lost when the server restarts. Progress is only in the browser and holds 100 hands. | Read |
| L4 | `serve.py` rewrites sentences with a text pattern instead of sending numbers. | Read |
| L5 | `docs/PRODUCT.md:20` still says the bot cannot play a hand. | Verified |
| L6 | Two servers can use the same port on Windows if you start them from source with `--no-browser` or without `--open`. The packaged app checks first. | Reproduced |

---

## 5. Exact locations for confirmed defects

| ID | File and lines |
|---|---|
| C1 | `riverlab.py:54-75` (random-hand equity), `riverlab.py:76-101` (rule) |
| C2 | `learning/strategy.py:208` (only 2 covered preflop lines), `learning/strategy.py:222`, `riverlab.py:26-32` |
| C3 | `oracle/preflop/hu200bb.json`, `oracle/preflop/hu200bb_tree.json`, `oracle/gtopen_preflop.py:111`; use in flop solves: `docs/STATUS.md:90-130` |
| C4 | `riverlab.py:197-199` (shows a frequency, no EV), `web/app.js:4332` ("Only the new drill gets a solver grade") |
| H0 | `PLAN.md:103,218-228,365`, `docs/PRODUCT.md:18-28`; the code only mentions it in comments, such as `engine/menus.py:4` |
| H2 | `learning/price_model.py:21-22,40-45`, `learning/patterns.py:15,73`, `learning/cycle_policy.py:50`; the opponent's constant is `strategy.ts:71` in the WizGTO copy |
| H3 | `learning/strategy.py:36-50` (samples without weighting by how often a hand occurs) |
| H4 | `oracle/gtopen_client.py:314` |
| H6 | `NOTICE`, `scripts/package.py:10-18` |
| H7 | `PLAN.md:48,224` |
| H8 | `docs/AWAY_LOG.md:1859,2114,2195,2288,2311,2319,2346` |
| H9 | `docs/MODELS.md:45-52` |
| M1 | `tests/test_closing_calls.py:17-26`, `tests/test_followup_decisions.py:175-178`, `tests/test_drills.py:74`, `tests/test_river_lesson.py:44` |
| M2 | `learning/strategy.py:278-283,313-316`, `learning/portable.py:33-36` |
| M4 | `riverlab.py:213-233`, `web/app.js:1509` |
| M5 | `riverlab.py:276-302` |
| M6 | `oracle/gtopen_preflop.py:59` |
| M7 | `engine/hand.py:165-171`, `engine/menus.py:61` |
| M8 | `engine/menus.py:56-65` |
| M9 | `learning/large_train.py:81-82` |
| M10 | `learning/cycle_loop.py:16-17,46-47` |
| L1 | `engine/hand.py:214-216,287-290,312` |
| L2 | `serve.py:180-187,251` |
| L4 | `serve.py:60-83`, `web/app.js:3195-3203` |
| L5 | `docs/PRODUCT.md:20` |
| L6 | `serve.py:238-251` |

**Preflop chart, read directly from the file (Verified)**

| Hand | Small blind opens |
|---|---:|
| J-2 offsuit, Q-3 offsuit | 100% |
| 9-6 and 9-5 offsuit | 100% |
| 10-6 offsuit | 2.1% |
| 8-6 offsuit | 0.7% |
| 7-6 offsuit | 0.6% |

- A balanced solution can mix hands that are worth almost 0 EV. The solver's own gap was small (about 0.002 BB). So this is not proof of a large chip loss.
- It is still poor teaching. A player would see opposite answers for almost equal hands. The file holds no EV values, so the app cannot explain them.
- Against an open, the big blind re-raises 2-2, 5-5, A-5 suited and 7-6 suited 97% to 100% of the time.
- The saved solve ran 150 rounds in 1.1 seconds and used an estimated value for postflop play.

---

## 6. Actual playing strength

### 6.1 Every match recomputed

I wrote my own dealer, hand ranker and chip ledger. They use no project code. I recomputed more than 1.5 million saved result rows. **I found 0 payoff errors and 0 duplicate rows.** Codex's arithmetic is correct.

| Bot | Hands per opponent | CFR-NLHE, BB/100 | WizGTO, BB/100 |
|---|---:|---:|---:|
| **Shipped** | 10,000 | **−41.3 [−73.9, −8.5]** | **−221.5 [−258.8, −186.4]** |
| `price01` | 100,000 | −12.0 [−19.7, −4.5] | +42.8 [+37.1, +48.4] |
| `deep01`, first run | 100,000 | −14.1 | +63.9 |
| `deep01`, second run | 100,000 | −11.6 | +74.4 |
| `deep02` | 100,000 | −11.4 | +73.6 |

- File hashes confirm that the tested "original" bot is the one in the app.
- Codex's saved result page shows the same two losses (−41.26 and −221.53). It did not hide them. But `docs/HUNL_MATCHES.md` gives only version differences, and `STATUS.md` and `PRODUCT.md` do not mention the losses. They belong at the top of `STATUS.md`.
- `price01` scored −12.0 against CFR-NLHE. `deep01` scored −14.1 and −11.6. **The scores show no clear gain after `price01`.** Paired tests on the same deals suggest a small one, for example +5.15 for `patterns01`. Its true size is not established.

### 6.2 Test 1: change one habit of WizGTO

I ran half of these hands. The independent reviewer ran the other half on different deals. Each result without bluffs uses 20,000 hands. In the two bluff rows, the shipped bot has 20,000 hands and the research bots have 10,000.

| WizGTO setting | Shipped | `price01` | `deep01` |
|---|---:|---:|---:|
| 60% bets (original) | −212.5 [−247.2, −178.0] | +23.9 [+11.2, +36.3] | **+62.4 [+46.5, +78.2]** |
| 40% bets | −176.2 [−209.4, −144.7] | −6.5 [−19.1, +6.3] | −15.4 [−31.8, +0.6] |
| 50% bets | −168.7 [−202.2, −136.9] | −6.0 [−20.6, +8.2] | −0.6 [−21.4, +20.3] |
| 75% bets | −192.1 [−226.6, −158.7] | −6.4 [−23.4, +10.4] | +15.2 [−5.9, +36.0] |
| 100% bets | −163.9 [−197.1, −131.8] | −10.3 [−29.0, +8.1] | +17.5 [−6.0, +40.9] |
| 60% bets, plus bluffs | −200.8 [−236.9, −165.4] | −5.0 [−22.1, +11.6] | +29.9 [+9.8, +50.1] |
| 75% bets, plus bluffs | −182.9 [−219.0, −148.1] | −4.2 [−31.0, +22.1] | +15.5 [−18.6, +49.1] |

- At the four other sizes, `deep01` changed by −58.2 [−73.0, −43.0] BB/100 on average. `price01` changed by −31.2 [−42.6, −20.0]. The shipped bot changed by +37.2 [+14.4, +59.1].
- The setting changes WizGTO's bet size and its raise size together.
- The shipped bot did better at the other sizes. So the changed opponents are not simply stronger.

**The reviewer then tested the cause.** The research models have a hand-written "is this bet 60%?" flag. Each row uses 10,000 hands.

| Test | Bot | Score before | Score after | Change |
|---|---|---:|---:|---:|
| WizGTO bets 60%, flag switched off | `price01` | +29.0 | −11.9 | −40.9 [−58.5, −23.6] |
| WizGTO bets 60%, flag switched off | `deep01` | +56.2 | +2.2 | −53.9 [−75.4, −33.1] |
| WizGTO bets 75%, flag moved to 75% | `price01` | +0.3 | +22.9 | +22.6 [+3.2, +41.5] |
| WizGTO bets 75%, flag moved to 75% | `deep01` | +16.4 | +52.7 | +36.3 [+10.3, +62.1] |

**The flag has a large effect on the winnings against WizGTO.** Without it, `deep01` scored about zero: +2.2 [−21.1, +25.2]. This does not prove that the flag creates all the winnings, because the model was trained with the flag on. The model keeps a large advantage over the shipped bot at every size, so it also learned something general.

### 6.3 Test 2: a fixed script that never bluffs

I fixed the rules before the first run and did not tune them. The script limps every button hand, waits for a strong hand, then shoves.

| Bot | Result over 10,000 hands | All-in hands with a call |
|---|---:|---:|
| Shipped | **−218.9 [−280.5, −157.9]** | 275 of 1,062 |
| `price01` | +64.8 [+37.8, +90.2] | 46 of 1,013 |
| `deep01` | +77.8 [+54.0, +100.6] | 46 of 962 |

**This is good news for part of Codex's work.** The research bots learned to respect big bets. That lesson works against an opponent they never met. The script aims at a leak I already knew, so it is not a general strength test.

### 6.4 Test 3: shipped and research bots on the same deals against CFR-NLHE

20,000 hands for each bot. I found no earlier test of these bots on the same deals.

| Bot | BB/100 against CFR-NLHE | Gain over the shipped bot |
|---|---:|---:|
| Shipped | −65.8 [−92.0, −40.3] | |
| `price01` | −22.6 [−39.7, −5.8] | +43.2 [+18.6, +68.5] |
| `deep01` | −16.6 [−36.1, +2.6] | +49.2 [+23.0, +75.4] |

- Both research bots clearly beat the shipped bot's score.
- The shipped bot used the fallback for 37,104 of 56,606 decisions in this match (66%).
- `deep01` gained only 6.0 over `price01` [−7.9, +20.2]. That gain is not proven.
- Both research bots trained against this opponent, so this is not a test on an unseen player.

### 6.5 Slumbot

- 384 hands: about −295 BB/100 [−570, −60].
- The sample is very small and covers 3 slightly different code versions. It shows a loss, not its size.
- The Codex notes give this in big blinds, not as a rate. The rate is much easier to judge.

### 6.6 Why it loses to CFR-NLHE

**Verified, `deep01`, 100,000 hands**
- The total is −11.6 BB/100. Pots of 10 to 100 BB contribute −23.3. Pots under 10 BB contribute +16.7.
- Pots over 200 BB contribute only −3.6, and that figure is mostly noise. **The main loss is in medium pots, not full-stack pots.** `deep01` trained on pots of 10 BB or more, and this loss is still there.
- The big blind contributes −11.2 of the total. The button contributes about −0.4. A big blind normally loses, so this does not prove a big-blind fault.
- Pot size is known only after the hand, so these groups show where the money went, not the cause.

**Possible causes (Hypotheses, not separated by a test)**
1. The bot has no estimate of the opponent's hands. CFR-NLHE has a stored strategy for the whole game.
2. The fallback and its later corrections cover many hands.
3. The preflop chart may be weak. No test measured its cost.
4. Big-pot rivers are missing from the training files.
5. The menu has no turn leads and only one raise per street.

### 6.7 Street by street

| Area | What the code does | Problem |
|---|---|---|
| Preflop | Uses a table for 200 and 250 opens, exact re-raise sizes and shoves | No limps; most other sizes go to the fallback |
| Flop | Uses the network on 2 lines | Most bets outside the menu send the rest of the hand to the fallback; an exact half-pot flop bet has its own estimate |
| Turn | One bet size of 66% | No lead bet after calling the flop; one raise |
| River | One bet size of 100% | Largest solver gap (1.169% of the pot) |
| Bluffs | Below 62% equity, the fallback bets 9% of the time, or 1% for bets over twice the pot. The chance to fold lowers this more (`riverlab.py:83-95`) | It does not choose good bluffs, and it rarely bluffs |
| Check-raises | One raise size, one raise per street | See the numbers below |
| Large pots | `deep01` corrects pots of 10 BB or more | Gain against CFR-NLHE is not proven (+3.56 [−0.10, +7.31]) |

**Postflop check-raises, `deep01`, 100,000 hands against CFR-NLHE (Verified)**

| Event | How often | Effect on the total, BB/100 |
|---|---:|---:|
| CFR-NLHE check-raises the bot | 3,041 of 21,950 chances (14%) | −8.4 [−11.8, −4.8] |
| The bot check-raises CFR-NLHE | 5,154 of 19,218 chances (27%) | −1.2 [−4.4, +2.0] |

- A hand in which the opponent check-raises normally loses money. So −8.4 is not all error.
- WizGTO never check-raised in 20,335 chances. **It cannot teach the bot how to face check-raises.** That leaves CFR-NLHE as the only teacher.

### 6.8 Strength verdict

- **Shipped bot:** weak. A simple limp-and-shove script beats it. A person with the same plan might also beat it (Hypothesis; no person has tested this).
- **Best research bot:** far better than the shipped bot. It still loses to CFR-NLHE.
- CFR-NLHE itself lost 19.67 BB/100 to Slumbot [−38.57, −0.76] in [its own published test](https://github.com/dberweger2017/CFR-NLHE-6max/blob/main/docs/releases/v0.5.5/MODEL_CARD.md). GTO Wizard reports beating Slumbot by [19.4 BB/100](https://arxiv.org/html/2603.23660).
- So the best research bot is a long way from GTO Wizard. You cannot add these numbers to get an exact distance.

---

## 7. Machine learning review

### Does it learn sound poker or shortcuts?

Both, in separate parts:
- **Solver copying is a sound start.** It aims at balanced play. It is small, it misses inputs, and it covers 103 of 1,755 flop types.
- **The recursive loop is not self-play.** It replays other actions on the same deal against two fixed bots (`learning/cycle_policy.py:113-148`). It can learn to beat those bots. It has no path to balanced play.
- **"Deep" is only a name.** `deep01` has 6,467 parameters.

### Distance from the solver, weighted by how often hands occur inside the sampled solver trees

| Gap as % of pot | Flop | Turn | River |
|---|---:|---:|---:|
| Solver | 0.073 | 0.070 | 0.084 |
| Shipped model | 0.317 | 0.631 | 1.169 |

- This does not measure how often real games reach these trees.
- With equal weight for each spot, the shipped model is only 2.1 to 2.6 times the solver's gap. The weighting matters, so always name it.
- The solver barely trains hands that almost never occur. Those rows are 36.6% of the sample and carry 79% of the solver's own gap.
- A test network with exact cards and better sampling scored 0.518 on the turn and 0.803 on the river. It was worse on the flop (0.541). It has not played a match.

### Why `deep02` failed

- It made 18 very small training steps on 739 decisions (`learning/large_refresh.py:126-147`).
- The pilot changed 9 betting histories and 7 payouts. The confirmation changed 383 histories and 329 payouts in 200,000 paired hands.
- The pass rule needed only a "lower" error, with no minimum gain.
- **The confirmation did its job: it showed no useful gain.** But the pilot had already made that clear, so the large run was not needed.

### Why `deep03` failed

- It trained 6 numbers, and their effect was capped (`learning/legal_raise_fit.py:95-126`).
- The old and new inputs correlate at 0.996 to 0.999. Only 41 of 6,284 chances differ, check-raises included.
- Neither development set showed a real difference.
- **Codex was right to reject it.** The idea was too small to test.

### Opponent modelling

- A simple classifier can name the opponent from the profile. It is right 95% of the time by hand 4.
- With an empty profile, the bot lost only 2.0 and 7.7 BB/100 more. Both ranges include 0.
- With 2 opponents, "adapting" and "recognising the bot" look the same.

### Is recursive training the right path?

**No, not in this form.** It can find leaks, as `price01` did. It cannot make a strong general player. Section 10 has the replacement.

---

## 8. Validation review

| Check | Result |
|---|---|
| BB/100, 95% ranges, both seats, shared deals | Correct |
| Hidden cards in the inputs | None found |
| Solver training and test flops | Correctly separated |
| Unseen opponents | **None in the pass rules** |
| Same validation flops used for many choices | Yes, so results are a little optimistic |
| Corrections for many tests | None; the reports hold 1,168 range fields |
| WizGTO kept separate for each arm | Not in the main `deep01` run; fixed later |

**Results that look impressive but mean little**
1. **"2.76 million CUDA hands"**: the opponents were toy bots.
2. **"400,000 hands" for `deep02`**: the two bots played only 383 of 200,000 paired hands differently.
3. **"+63.9 BB/100 against WizGTO"**: it depends on a flag for one bet size.
4. **"24 times faster on the GPU"**: this compares with a slow Python library. A normal processor method matches the GPU at the batch sizes used.
5. **"948 tests passed"**: no test checks if the fallback plays sensibly against a big bet.

**Real progress**
- `price01` is a large, useful correction to calling.
- `patterns01` improved on its parent on both opponents: +5.15 [+1.2, +9.0] and +13.98 [+10.1, +18.0].
- `deep01` is not proven against CFR-NLHE: +3.56 [−0.10, +7.31].

**Hands you need (95% half-width)**

| Precision | One bot's result | Difference between two similar bots, same deals |
|---|---:|---:|
| ±5 BB/100 | about 125,000 to 640,000 | about 55,000 |
| ±3 BB/100 | about 0.35 to 1.8 million | about 154,000 |
| ±1 BB/100 | not practical | about 1.4 million |

---

## 9. GPU review

- **Matches barely use the card (Verified).** The GPU step takes about 8% of the bot's time per hand, transfers included. The calculation itself is 0.15%. Most of the rest is Python on the processor.
- **The smallest correction networks do not need it.** The larger solver-copy network trains about 7 times faster on the GPU.
- `deep02` takes 0.025 seconds on 1 processor thread and 0.037 seconds on the GPU.
- **The solver uses it well.** One single-raised flop takes 38.5 seconds. Saving the result takes 68% of that.
- **Solver memory use is 4 to 12.5 GB.** Your 16 GB card is large enough for this menu.

| Job on your computer | Time (estimate) |
|---|---|
| 1 million hands against CFR-NLHE | 1.4 hours with 1 process, about 15 minutes with 12 |
| All 1,755 flops, single-raised pot | 18 hours now, 4 to 8 after a faster export |
| All 1,755 flops, 12 preflop lines | about 130 hours, about 370 GB |
| 1 million river positions, processor solver | 2 to 18 hours |
| 1 million turn positions, processor solver | 3 to 4 days |

These files hold 600 sampled positions for each flop. They are training data, not a full library for users.

---

## 10. Recommended architecture and training strategy

**Principle: the solver decides, small networks make it faster, and a template explains it.**

```
Preflop table (re-solved, with limps)
        |
Flop: solved library for the main sizes, nearest size for others
        |
Range tracker: the likely hands of both players after each action
        |
Turn and river: live solve with those ranges
        |
Grader: EV lost by each choice  ->  Explainer: one checked reason
        |
Optional exploit layer, off by default, with a limit on its risk
```

1. **Preflop:** solve again with limps and more sizes. Check it against a second source. Judge it by EV lost. Use strange hand orders as a warning.
2. **Range tracker:** multiply each hand's weight by the chance that it takes the observed action. Do this for both players.
3. **Live solve:** begin on the river, then add the turn. Use the real pot, stacks and bet size.
4. **Network:** use it for speed on the flop. Add exact cards and range inputs. Sample hands by how often they occur, and keep some rare ones.
5. **Opponent adaptation:** begin with a restricted Nash response. It mixes balanced play with an exploit. Show its worst-case loss.
6. **Language model:** use it only to word facts that code has already checked. Do not let it choose actions.

**What not to start:** full Deep CFR, ReBeL or another large self-play system. ReBeL used [90 machines with 8 GPUs each](https://arxiv.org/pdf/2007.13544) to make its data. The one-GPU methods I found do not clearly beat Slumbot.

**Main risks**
- The strongest argument against this plan: live solves depend on the preflop chart and the range tracker. So repair preflop first, and test the tracker by itself.
- Turn and river are only 33% of `deep01`'s decisions against CFR-NLHE. Preflop and flop also need grades, from the new chart and the solved library.
- The 0.1 to 0.7 second solve times come from the AGPL solver. GTOpen's turn and river times are not measured.
- Live solves need good ranges. Wrong ranges give precise but wrong answers. Test this first.
- Live search can still be exploited, because each part is solved alone.
- Many customers have no NVIDIA card. The product needs server solves or a stored library.
- The fast processor solver is AGPL. Use it for internal tests only. Plan the product on a licensed GTOpen version.

---

## 11. The ten highest-impact improvements

Ranked by expected benefit, not by build order. Section 15 gives the order. Time is calendar time for one developer with Codex. All times are estimates.

| # | Improvement | Benefit | Time |
|---:|---|---|---|
| 1 | Range tracker and live river, then turn solves | Fixes strength, off-size bets and grading at once | 2 to 4 weeks |
| 2 | Grade every played decision by EV lost | Creates the core product | 1 to 2 weeks after 1 |
| 3 | Hide fallback percentages in review; show "Not graded" | Stops wrong teaching now | 1 to 3 hours |
| 4 | Re-solve and check preflop, with limps | Repairs the base for all later solves | 3 to 7 days |
| 5 | Use `price01` or `deep01` as the app's opponent | Removes the worst leak; needs new loading code | 2 to 4 days |
| 6 | Commit everything and back up the models | Protects all the work | 1 to 2 hours |
| 7 | New test rules: unseen opponents, a best-response probe, Slumbot | Makes progress real | 4 to 7 days |
| 8 | One checked reason for each mistake, then a twin drill | The best chance to be different | 2 to 3 weeks |
| 9 | 10 heads-up players test it | Shows if anybody wants it | 2 weeks |
| 10 | Clear the licences | Makes a sale possible | 1 to 3 weeks |

---

## 12. Product and competitors

| Feature | Riverlab | GTO Wizard |
|---|---|---|
| Solutions | 192 drills on 15 flops | [1,755 flops for many formats](https://gtowizard.com/) |
| Hand upload | None | [Many sites](https://help.gtowizard.com/where-to-get-your-hand-histories/) |
| Analysis of played hands | Frequencies only, no EV grade | [Reports and session analysis](https://gtowizard.com/) |
| Custom solves | None in the app | [Higher plans](https://blog.gtowizard.com/single-size-solutions-are-live-new-pricing-50x-more-solutions/) |
| Written reason for a mistake | Numbers only | Not confirmed; I read only its public pages |
| Price | None | $39 to $229 a month, billed yearly |

- **Other products:** [Lucid](https://lucidpoker.com/) costs $49 or $169 a month. [Poker Sense](https://pokersense.app/) costs $9.99 or $14.99 and already claims "why" answers.
- **There is no proven advantage today.** The best bet is "your 3 most expensive heads-up mistakes, why they cost you, and a new hand to prove you learned".
- **Recent work missed the main need.** By our count, 205 of 372 log entries are features and polish (55% of entries, 47% of time). The solver drill count stayed at 192.
- **Fair play:** accept finished hands only. Do not read the screen. [PokerStars](https://www.pokerstars.com/poker/room/prohibited/) bans solver use while its software is open.

---

## 13. External resources

| Resource | Use | Licence and warning |
|---|---|---|
| [GTOpen](https://github.com/MatthewPDingle/GTOpen) | Main solver; has node locking and a command interface | Apache-2.0 from [`46eb2094`](https://github.com/MatthewPDingle/GTOpen/commit/46eb2094). Your pin is older. |
| [postflop-solver](https://github.com/b-inary/postflop-solver) | Internal check only | [AGPL-3.0](https://github.com/b-inary/postflop-solver/blob/main/LICENSE); development suspended |
| [PokerKit](https://github.com/uoftcprg/pokerkit) | Independent rules check | MIT |
| [CFR-NLHE-6max](https://github.com/dberweger2017/CFR-NLHE-6max) | Strong local opponent, internal only | MIT, but its engine has [no licence](https://github.com/dberweger2017/CFR-NLHE-6max/blob/main/docs/releases/v0.4.0/LICENSE_AUDIT.md) |
| [Slumbot example client](https://slumbot.com/sample_api.py) | Outside opponent | No terms found; ask before commercial claims |
| [Local best response paper](https://arxiv.org/abs/1612.07547) | A lower limit for exploitability | Method |
| [AIVAT paper](https://arxiv.org/abs/1612.06915) | Fewer hands for the same precision | Method |
| [Restricted Nash response paper](https://proceedings.neurips.cc/paper/2007/hash/6e7b33fdea3adc80ebd648fffb665bb8-Abstract.html) | Safe opponent adaptation | Method |

**Do not use in the product:** `NoLimitHUPoker` (no licence) and [PokerBench](https://arxiv.org/html/2501.08328v2) (its preflop answers come from GTO Wizard). The sources were checked on 30 December 2026. Some papers were read only in part.

---

## 14. Codex's work

**Good**
- The numbers are correct, and failed models were rejected.
- The engine, input checks and hidden-card protection are strong.
- Most reports state when a range includes 0.

**Poor**
- In this log, about 1% of the time went to training and 47% to features and polish. This is our own sorting of entries by time stamps. Earlier training is not in the log.
- The same `deep01` hands were divided again in 35 log entries. No policy changed.
- One chain of entries studies 82 check-raise hands, then 27 of them.
- 49 app files were built. The model in them has not changed since 28 December.
- A 400,000-hand test followed a pilot in which only 9 betting histories changed.
- Status files were last updated on 28 December.

**Fair points for Codex**
- `docs/ITERATIONS.md:8` tells it not to commit or push. It followed that rule.
- `docs/ITERATIONS.md:6` says you asked for new validation methods during a two-day absence. So the analysis followed a request. The missing part was a stop rule.
- The log does not say who ordered the second test pause. I cannot assign that fault.

---

## 15. Roadmap

### Next 48 hours
1. Pause Codex. Commit all source on a branch. Copy `data/models` and `data/candidates` to another disk.
2. Hide fallback percentages in review.
3. Fix the 10 real test failures.
4. Test `price01` and `deep01` as the app opponent. Use section 18, task 3.
5. Time 20 river and 20 turn solves on a licensed GTOpen version.

**Pass rule:** clean Git state, green tests, no fallback percentages shown as advice.

### Next 30 days
1. Move to a licensed GTOpen version and rerun its checks.
2. Build the new test set and the best-response probe.
3. Re-solve preflop with limps. Compare it with a second solver.
4. Build the range tracker and live river solves. Then add the turn.
5. Grade river decisions by EV lost. Add turn decisions when turn solves pass.

**Pass rule:** the solver bot beats the shipped bot, does not lose to `deep01`, and does better against CFR-NLHE. The 95% ranges must support each claim.

### Next 90 days
1. Solve the main flop lines and retrain the flop network.
2. Release checked explanations and twin drills.
3. Add hand upload for one poker site.
4. Run the 10-player test. Ask for payment.
5. Add safe adaptation only if the balanced bot passes.

**Stop rule:** if fewer than 5 of 10 return, or fewer than 3 pay, change the product before you build more. These are your own gates.

---

## 16. Hardware, time and cost

| Item | Estimate |
|---|---|
| New hardware | $0 now. The RTX 5070 Ti is enough for 90 days. |
| Useful upgrades | A 2 TB SSD for solver files, about $100 to $200. 64 GB of memory if you run many tests at once. |
| Power | 130 solver hours at 0.45 kW is about 59 kWh, or $9 to $18 |
| Development | 8 to 12 weeks to a testable product, one developer with Codex |
| Legal check | About $1,000 to $5,000; get a quote |
| 10-player test | $250 to $1,000 in rewards |
| Hosting later | $50 to $300 a month without GPU solves; more with them |

Money figures are rough estimates, not quotes.

---

## 17. What Codex must stop

1. Training more `deep` or `cycle` versions against the same two bots.
2. Dividing old `deep01` hands into more groups.
3. Building dashboards, workbooks, filters and replay variants.
4. Running a large confirmation when the pilot changes under 1% of hands.
5. Using the GPU only to say that a job used the GPU.
6. Building a new app file after small changes.
7. Changing app code while its tests are paused.
8. Writing a log entry for every edit.
9. Calling a result "independent" when the opponents are the training opponents.
10. Showing the random-hand rule as advice.

---

## 18. Instructions for Codex

Paste one task at a time.

**Standing rules**
```
Goal: a strong, balanced heads-up bot that grades a player's decisions.
Name the product gate or strength measure before you begin a task.
State the opponents, hand count and pass rule before you train.
Never call a test independent if its opponents were used in training.
Always report BB/100, the 95% range, hands, baseline name and opponent.
Do not run a confirmation if the pilot changes under 1% of paired hands.
Commit each tested change on a local branch. Do not push without my approval.
Do not edit app code while its tests cannot run.
Write one log entry per decision. Keep docs/STATUS.md current.
Stop and ask after 3 hours without progress on the named gate.
```

**Task 1: protect the work**
```
Create the branch review-baseline. Check for secrets and files over 50 MB.
Commit all source, tests and docs in logical commits. Do not commit data/ or dist/.
Write data/MANIFEST.json with the path, size and SHA-256 of each model.
Update docs/STATUS.md and docs/PRODUCT.md to match the code.
Done when git status is clean and the full test result is in STATUS.md.
```

**Task 2: stop wrong advice**
```
In hand review, do not show percentages when the source is "Equity fallback".
Show "Not graded: this line is outside the solved tree."
Remove these decisions from every accuracy statistic.
Fix tests/test_closing_calls.py by sending the script through stdin.
Update tests/test_followup_decisions.py:175-178 for the two new fields.
Do not change fallback() or any bot decision in this task.
Done when all CPU and browser tests pass.
```

**Task 3: replace the app's opponent**
```
Use the app policy from the Task 1 commit as "shipped". Do not change fallback() before this comparison.
Compare shipped, price01 and deep01 on the same 50,000 deals, both seats.
"Shipped" means riverlab.decide. Do not use price_test.Assessment with "original": it plays the trained arm.
Opponents: CFR-NLHE, WizGTO at 40, 60 and 100% bets, and a never-bluff shove script.
Rule: ship the bot with the best worst-case result, if it beats shipped against all five
with the lower 95% limit above 0. If price01 and deep01 cannot be separated, use price01, the simpler one.
Retrain the chain without the 60%-size inputs and test that version too. Turning the flag off is not enough.
The app package has no torch or numpy. Export the winner's whole model chain in the portable format.
Parity test: 10,000 decisions must match the research version within 0.001 probability.
Acceptance test on Qs7c2d. History: raise:250, call, allin:19750. The pot is 20,250 after the shove.
The new bot must fold Q3, 99 and 76 at least 95% of the time.
Label it "practice opponent". Do not use it to grade the player.
```

**Task 4: licensed solver**
```
Update GTOpen to commit 46eb2094 or later, in a new folder. Keep the old copy.
Read its LICENSE and update NOTICE.
Rerun all V1G engine checks. Re-solve 5 saved flops and compare the EV values.
Time 20 river and 20 turn solves. Report the median and the slowest time.
Done when the EV differences are under 0.5% of the pot and the times are in STATUS.md.
```

**Task 5: preflop**
```
Solve 200 BB heads-up preflop with limps, 200, 250 and 300 opens, and 2 re-raise sizes.
Accept only state "done" with the target gap met. Write to a new folder.
Export the EV of every action, not only its frequency.
Compare 30 key hands with a second solver. Fail if an action loses over 0.05 BB in the second solver.
Use odd hand orders and differences over 15 points only as flags. Near-equal actions can mix in any way.
Do not replace the current chart until I approve the comparison.
```

**Task 6: live river solver**
```
Build a range tracker for both players. Update it after each action.
Build solve_river(state, range0, range1) for any pot, stack and bet size.
Test 500 positions against a second solver with identical trees.
Pass: the strategy's exploitability in the second solver is under 0.5% of the pot, no illegal action,
and at least 485 of 500 solves finish in 1 second on the solver the product will use.
Test the range tracker by itself in bot-against-bot hands, where the true ranges are known.
Solve with tracked ranges, then score the result with the true ranges.
Tracker pass: the average EV lost is under 1% of the pot. Report the worst 10 positions.
Do not begin the turn until I approve these results.
```

**Task 7: honest strength tests**
```
Run 10 match processes if memory allows. Save results in separate folders.
Keep CFR-NLHE and WizGTO as development opponents only.
Add a frozen final set that training never uses: Slumbot and 6 scripted styles.
Add a local best-response probe with fold, call, half-pot, pot and all-in.
Call its result a lower bound, not exploitability.
Report the worst opponent first.
```

---

## 19. Limits of this review

- My tests used 10,000 to 20,000 hands for each result. Small differences are uncertain; use the 95% ranges.
- WizGTO thinks for up to 250 ms, so computer load can change its moves a little.
- I changed WizGTO in my own copy. Those versions are test opponents, not real players.
- My WizGTO tests reset the opponent's model but not its internal cache. Codex showed earlier that this can change a few decisions. A new run needs one fresh process for each history.
- My fixed script shows a leak. It does not measure full exploitability.
- Findings marked "by one specialist" were not measured a second time.
- I did not read Codex's private chats, all 5,789 lines of `app.js`, or the contents of each app file.
- Licence notes are not legal advice.
- Test scripts and saved results are in `E:\projects\holdem-review-20261230\evidence` on the owner's computer. They are not in this repository.

## 20. Independent challenge

Two reviewers who did not write the draft tried to prove it wrong. I checked their main points against the source, then corrected the report.

A stronger review model then read the full work. It found that I had misread one check-raise figure, and that two Codex tasks conflicted. I measured check-raises again from the raw hands and fixed both.

Codex reviewed the finished report on 31 December. It found that section 6.2 showed score changes without the actual scores, and that some words were too strong. I recalculated the numbers from the raw results and corrected them.

**Errors the first two reviewers found**
1. **My "shipped" bot was the wrong version in three tests.** It used unshipped limp models. I reran the real app bot on the same deals. All tables now show the correct bot.
2. The draft said Codex's match page did not state the shipped bot's losses. It does.
3. The draft judged the project only against the October plan. Your 25 December product plan changed the order.
4. The draft said licences block a release. The current app does not contain the AGPL solver.
5. The draft said nobody had a promotion rule. One exists for the small network.
6. I removed one finding about PyTorch tests. I reran it, and those tests skip correctly.

**What they tried to disprove and could not**
- The shipped bot's losses of 41.3 and 221.5 BB/100.
- The effect of the 60% flag. Their extra test made this finding stronger.
- The random-hand fallback, the coverage gaps and the missing EV grades.
- The 4 to 14 times solver gap, measured again on all 22 validation files.
- The Git state, the 600-node limit and the closed benchmark.
