# Heads-up poker trainer review at b48a9ef

**Decision. Continue with a small hand review trainer. Delay model training, public matches and larger solver runs.**

The strongest asset is the working link between the game engine and saved solver decisions. The next proof is useful feedback on unseen hands. The current code cannot establish a human win rate or a fivefold learning gain.

## 1. What works

I reviewed the tracked project on main, local solver outputs and both local dependency revisions. I ran the Python tests and focused engine and restart checks. I did not run a new GPU solve, Colab session, human trial or live Slumbot match. The timings below come from local run records.

- System Python 3.12.10 passed 27 tests in 44.38 seconds with `python -m pytest tests -q --durations=3`. The project environment lacked pytest.
- The game engine uses PokerKit for chip rules. The tests include 1,000 random hands and chip conservation. This checks the engine only.
- The menu test compares available actions at 7,200 saved nodes. It uses six files per pot type. A fresh checkout can skip this test because Git excludes the data.
- The preflop file contains nine decision points and 169 starting hand classes. The largest probability sum error was below 0.00000015. Weighted action frequencies agreed with the export within 0.00000005.
- Local revisions matched the README pins for GTOpen (`b69ea07`) and postflop-solver (`9d1509f`).
- The tracked code includes solver clients, a preflop lookup, the game engine, a notebook and scripted opponents. The specifications describe the future playing agent, explanations, training loop and evaluation system. I found no complete implementation of those features.

## 2. Release blockers

### A. Keep replay information private

**High before any external player or agent connects.** See engine/hand.py lines 49–64 and 210–218, engine/deal.py lines 81–88 and tests/test_hand.py.

The player snapshot includes the deal key. This key identifies the seed and deal index used to generate the cards. A recipient could determine hidden cards from that information. The snapshot also includes a deterministic random draw. The current test only looks for card text.

Keep replay data inside the game controller. Give each player an unrelated hand identifier and only the information that player may see. Keep action randomness separate from card generation. Exclude both from training inputs. Test two deals with identical visible cards and actions but different hidden cards. Their player observations must match after removing unrelated identifiers.

### B. Reject invalid amounts before changing chips

**High, reproduced.** See engine/hand.py lines 221–275 and oracle/preflop_tree.py lines 34–85.

Use a new hand for each example with `Hand(make_deal(42, 0), 20000, V1G)`. The blinds are 50 and 100 chips.

| Input | Observed behavior | Required behavior |
|---|---|---|
| `allin:1` | Commits 20,000 chips. Preflop lookup also accepts this as a jam. | Reject the amount. |
| `call:55` | Calls 50 chips and records a street total of zero. | Reject the suffix. A valid call records 100 total and 50 added. |
| `raise:250`, `call`, `raise:375` | History says raise. The solver path says bet. | Reject a raise when no bet exists. |
| `raise:250`, `call`, `bet:375`, `bet:938` | History says bet. The solver path says raise. | Reject a second bet when facing a bet. |
| `fold`, then `snapshot(1)` | IndexError after PokerKit clears the folded cards. | Return a defined end state without exposing folded cards. |

Use one parser for the game and solver lookup. Check the action type and total against the current state. Test that rejection leaves chips, history, actor and solver path unchanged. Test both seats after folds, showdowns and all-ins.

### C. Prevent incomplete runs from becoming permanent results

**High, reproduced with a simulated server.** See oracle/gtopen_client.py lines 100–120 and 150–164 and oracle/precompute.py lines 102–130.

The client returns several states including stopped, ready and idle. The writer then marks the board complete. A simulated stopped CPU run reported an error, 24% exploitability and zero saved nodes. The script recorded it. After I removed the test output, the next run still skipped that board. All 206 existing files passed the separate file checks below.

1. Require a completed run, no error, finite quality result within target and valid decision rows. Enforce GPU use when requested.
2. Record the solver revision, range inputs, pot, stack, full menu, target, iteration cap and sampling settings. Match all settings on restart.
3. Write to a temporary file. Validate it before replacing the final file. Record the file digest and counts last.
4. Check files again on restart. Recover from a partial final record. Retry missing, damaged and rejected outputs.
5. Give each worker its own server. The client can reuse a server on the same port. A second job could replace the active game. Verify the board and configuration before each export.

Test interruption during export, changed ranges, a tighter target, an empty file and two simultaneous workers. A repeated valid run should do no extra solves.

### D. Build clean training examples before fitting a model

**High for training.** See oracle/gtopen_client.py lines 170–219. A row represents one possible private hand at a decision point. The export checks its initial weight. It retains hands that become impossible after more cards appear.

On flop `9c5d3h` and turn `2d`, the single-raised file includes private cards `3d2d`. The same card appears twice. This row has zero reach, missing equity, EV 311.6527 and strategy [0.5, 0.5]. Reach measures how much probability remains for a hand along the action path. EV means expected value.

I inspected all 1,200 decision points in the two files for this flop. These counts apply only to that sample.

| Measure | Single-raised pot | Three-bet pot |
|---|---:|---:|
| Acting hand rows | 480,854 | 226,308 |
| Rows with zero reach | 67,962 | 33,794 |
| Rows conflicting with board cards, included above | 34,744 | 14,157 |
| Decision points with one action | 75 | 69 |
| Positive probability rows with multiple choices | 374,125 | 177,345 |

For positive probability rows, action probabilities summed to one within 0.00001. Their weighted action EV matched the reported hand EV within 0.004 chips. The two players' weighted EV totals matched the pot within 0.001 chips. These checks support internal consistency. They cannot prove optimal play.

Keep the raw files. Create a separate data builder with these checks.

1. Reject duplicate cards, impossible hands, zero joint probability, missing values and mismatched action arrays. Exclude forced actions from decision training.
2. Keep full action probabilities. Preserve solver settings and the reason for each exclusion.
3. Split by flop class across both pot types before sampling. A flop class groups boards that differ only by suit names. Keep all related hands and later cards together. Test for zero overlap.
4. Track sampling by street and action. Each inspected file held 8 flop, 108 turn and 484 river decisions. The exporter samples later cards at fixed intervals and stops at a node limit. Raw row counts cannot estimate how often players see these decisions.
5. Keep a separate set of unseen hands for final tests. Never feed that set into the repeated learning loop.

## 3. What the solver archive proves

I read all 206 compressed files to the end and checked line counts against both run records. Both sets had the same 103 flop classes. Together they cover 103 of 1,755 classes, or 5.87% by class count. Classes have different probabilities. Each file holds 600 sampled decisions. The total is 123,600 decisions with 72,188,656 acting hand rows according to the records. Many rows share the same decision.

| Recorded measure | srp200_lab/v1g | 3bp200_lab/v1g |
|---|---:|---:|
| Completed GPU runs | 103 | 103 |
| Highest reported exploitability, % of pot | 0.499192856 | 0.496162442 |
| Median solve time, seconds | 10.44 | 3.20 |
| 95th percentile solve time, seconds | 14.97 | 4.78 |
| Maximum solve time, seconds | 21.24 | 5.26 |
| Median export time, seconds | 26.18 | 13.59 |
| Median total time, seconds | 37.65 | 17.52 |

Exploitability estimates how much an opponent can gain against the strategy within the modeled game. It gives no error bound for one action. It cannot predict a win rate against people. Export took longer than solving in both median comparisons. Measure export and file writing separately before buying more GPU capacity.

## 4. Solver integration and deployment risks

| Priority and location | Finding | Required check |
|---|---|---|
| High · engine/hand.py 171–202 and oracle/preflop_tree.py 34–85 | The engine offers fold, call, raise and all-in. The solver omits the opening call and uses a different all-in label. Positional matching could assign a raise probability to a call. | Match by action and chip total. Mark unsupported actions explicitly. Stop after an all-in call with zero remaining stack. |
| High · engine/menus.py 53–64, 149–151 and oracle/precompute.py 55–69 | The menu limits raises and first bets. The exporter drops range weights below 0.05 and uses fixed pot and stack values. Different preflop sizes could invalidate those values. | Derive amounts from the same preflop export. Compare selected hands against untrimmed ranges and wider action menus. |
| Medium · engine/hand.py and engine/menus.py | After raise 250, call, bet 375, raise 938 and call, the engine pot is 2,376. The solver pot is 2,375 because its raise was 937.5. | Record both values. Measure the effect of rounding before showing precise loss estimates. |
| Medium · oracle/pfs-cli/src/main.rs 192–233 | The Rust wrapper sets solved to true after the solver returns. The iteration limit may end the run above target. It returns hand EV without separate action EVs. | Separate completion from meeting the target. Use verified action EVs for grading. Test an intentionally short solve. |
| Medium · scripts/make_colab_notebook.py 53–63, 108–132 | The notebook can choose another menu based on GPU memory. The engine implements V1G. Shell pipelines can hide failures. | Require an explicit compatible menu. Stop on build errors. Verify the GPU and one exported decision before starting a batch. Filter summaries by run. |
| Medium · oracle/gtopen_client.py 111, 243–244 and oracle/spike/report.py 90 | A fresh checkout can lack the default log folder. The report can use a memory estimate as peak usage. | Create the folder before opening the log. Separate estimates from measurements. |
| Medium · README.md, NOTICE, docs/STATUS.md, docs/PRODUCT.md and notebook generator | Setup pins an earlier solver revision than the license update described in the documentation. Historical plans also describe different menus and solver backends. | Record the exact source and license files for release. Retest any updated pin. Publish one current setup path and mark historical guidance clearly. |

## 5. Product recommendation and next tests

1. **Fix the release blockers.** Add small saved examples to the test suite. Run them on a clean checkout without the private data folder. Test every preflop branch, file recovery and both solver responses.
2. **Build a review exercise with 20–50 checked decisions.** Use existing files. Show the board, stack, pot and available actions. Ask the player to choose. Then show the solver mix and the cost of that choice.
3. **Make each explanation verifiable.** For one supported decision, subtract the chosen action EV from the best action EV. Divide chip values by 100 to show big blinds. Check the same hand, action order, units and decision point first. Retest close choices with a tighter solve. Avoid marking a mixed action wrong based on tiny differences. Explain uncertainty and decline to grade unsupported actions. Show feedback after the hand.
4. **Measure learning.** The proposal in docs/PRODUCT.md repeats the same ten hands in both tools. Players can remember the answers. Give each player different matched hands in each tool. Reverse tool order for half the players. Time correct explanations using a fixed scoring guide. Record accuracy, skipped hands and performance on new hands two weeks later. A fivefold time gain means one fifth of the comparison time with equal or better accuracy. Treat ten players as an early usability test.
5. **Measure playing strength separately.** Complete 1,000 error-free scripted hands first. Then replay the same deals with seats reversed against fixed opponents. Report profit in big blinds per 100 hands and a 95% confidence interval grouped by deal pair. Choose the sample size from measured variation. Report supported decisions and fallback use. Limit claims to the opponents tested.
6. **Train only after the baseline works.** Compare direct solver lookup, a small model trained on action probabilities and an LLM explanation layer. Score action quality and explanation accuracy separately. Re-solve mistakes on training hands. Keep earlier examples and compare each candidate against the previous version on separate validation hands. Reserve the final test set for release decisions.

The first useful milestone is a player who can explain a new decision correctly after practice. The existing archive is large enough to test that idea.
