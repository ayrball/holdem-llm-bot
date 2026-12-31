# Poker repository review and local measurements

Use lossless columns for a separate storage experiment. Keep full action probabilities.
Keep the current archive and its manifests unchanged. The existing reader expects a list of hands.

## 200bb strategy comparison

I used the [PokerLLAMA trace sample](https://huggingface.co/datasets/jevonmao/postflop-solver-reasoning-traces-1m/tree/a8a25f71fb9835ddea875c07f0e18884a263c368/raw)
from the external dataset worker. The local file was the first 83,886,080 bytes of traces.jsonl.
Its SHA-256 was `24914fd765efdfc36599d3095b594ed07898ec7e432710389f24e594b3001190`.
The script reads metadata and game descriptions. It ignores generated explanations.

Each player started with 20,000 chips. The big blind was 100 chips.
The small blind raised and the big blind called. Both contributed 250 chips.
The big blind checked the flop. The small blind could check or bet 165 or 375 chips.
The local 3-bet pot starts at 1,750 chips. The external 2,000-chip examples describe a different decision.
I limited this comparison to the shared single-raised decision.

| Filter or result | Count |
| --- | ---: |
| Complete lines, excluding one partial line | 31,167 |
| Successful traces with the specified decision and action menu | 507 |
| No matching flop among 99 local train and validation files | 483 |
| Matching flop but missing private hand | 2 |
| Matched decisions across 21 flop classes | 22 |
| Train / validation matches | 18 / 4 |
| External check / bet 165 / bet 375 | 2 / 13 / 7 |
| External action had the highest local probability, including ties | 12 / 22 (54.55%) |

The script checks the written cards against metadata. It tries all 24 suit changes on public and private cards together.
It averages distinct equivalent private hands when multiple mappings work. This affected 12 matches.
It counts each flop and equivalent private hand once. It excludes the test split.

The external action averaged 55.22% probability in the traces and 51.57% locally.
The mean absolute difference was **16.85 percentage points**. Each match counts once.
The traces give one action frequency per example. They cannot establish the full strategy or its most likely action.
The sample covers one decision and a file prefix. The solvers can use different starting ranges and later bets.
These numbers measure agreement only. They cannot show which solver plays better.

## Compression on existing clean files

I used both complete validation files for `9c8d7h` under `data/clean/validation/<pot>/v1g/`.
The two files contain 1,056 decisions and 547,525 hands across all three streets.
For each decision, the script stores each hand field as a separate list in hand order.
It preserves action order and all context. The decoder restored every original JSON value in the lossless test.

| Bytes | 3bp200_lab | srp200_lab | Total | Saved vs disk |
| --- | ---: | ---: | ---: | ---: |
| Uncompressed JSON lines | 29,229,793 | 62,963,012 | 92,192,805 | — |
| Existing gzip level 1 | 9,677,768 | 20,523,163 | 30,200,931 | — |
| Original lines, gzip level 6 | 8,354,271 | 17,604,297 | 25,958,568 | 14.05% |
| Lossless columns, gzip level 1 | 7,920,272 | 17,124,482 | 25,044,754 | 17.07% |
| Lossless columns, gzip level 6 | 7,127,346 | 15,681,628 | 22,808,974 | 24.48% |
| Columns with 99.5% rule, gzip level 6 | 6,762,069 | 15,076,523 | 21,838,592 | 27.69% |

One run took 1.10 seconds for original level 1 compression and 3.39 seconds for lossless columns at level 6.
These times cover gzip calls only. They exclude disk access, JSON conversion and verification.
The script uses one gzip stream per file. Headers differ slightly from the original files.
These results cover one flop. Measure other boards before changing the archive format.

The 99.5% rule replaces a probability list with one action index when its probability reaches 0.995.
The decoder then assigns that action probability 1. This changed 90,192 hands.
For 80,245 hands, the new probability-weighted expected value differed from stored hand value by over 0.01 chips.
That fails the [clean data check](CLEAN_DATA.md). The largest change in weighted value was 138.71 chips.
The extra saving over lossless columns was 970,382 bytes. Avoid this rule for clean labels.
For immediate format compatibility, gzip level 6 on original lines preserves the existing reader.
Any new column format needs its own version and decoder before use.

## Nine recommended entries

The recommendation lists eight repositories. It lists the PokerLLAMA solver separately.

| Online source | Finding and local use |
| --- | --- |
| [PokerLLAMA](https://github.com/jevonmao/cs153-project-final#overview) | The authors report problems reproducing mixed actions. Compare probabilities alongside the most likely action, as above. |
| [PokerLLAMA solver](https://github.com/jevonmao/cs153-project-final/blob/main/solver/README.md#dataset-pipeline-progress-log) | Its combo-v2 format uses parallel arrays and an action index above a threshold. I tested those ideas separately. I kept all hands and numeric precision, and used gzip. |
| [GTOpen](https://github.com/MatthewPDingle/GTOpen) | Its solver reports values for each private hand. Keep the action values for the expected value check. The current README lists Apache 2.0. The local checkout at `b69ea07c` lacks a root LICENSE file. Record the exact revision with each export. |
| [Poker Hand Histories](https://github.com/uoftcprg/phh-dataset) | The competition archives contain duplicate deals. Group both seat orders by deal before splitting evaluation data. Preserve seat order for paired score comparisons. |
| [PokerBench](https://github.com/pokerllm/pokerbench#csv-files) | Its structured fields separate earlier bets and board cards by street. Rebuild each legal menu before comparing a text answer with the archive. |
| [AntSolver](https://github.com/SlappyPenguin/antsolver#structure) | It groups hands and restricts bet sizes. Report missing bet sizes separately. Never silently replace a raise with the closest local size. |
| [Postflop Solver Batch](https://github.com/omkarxpatel/postflop-solver-batch) | It keys stored results by ranges, stack-to-pot ratio and equivalent flop. Add menu and solver revision locally. Reuse the same suit change for both hands. |
| [DeeperStack](https://github.com/godmoves/DeeperStack) | Earlier street estimates depend on later street models. Record that dependency and compare river values first when investigating disagreement. |
| [LLM Poker Dataset](https://github.com/aipoker-bot/llm-poker-dataset#rows) | Its logs distinguish corrected and failed answers. Separate those from legal first responses. Exclude final board cards from earlier decisions. |

## Repeat locally

Run from the project root with Python 3.12.10. These commands read local data only.
The tests use synthetic examples. The comparisons require the files described above.

~~~powershell
.venv/Scripts/python -B -m unittest research.test_research
.venv/Scripts/python -B -m research.compare
.venv/Scripts/python -B -m research.compress
~~~
