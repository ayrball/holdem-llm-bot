# External postflop samples

Run these commands from E:/projects/holdem-llm-bot with the project environment.

~~~powershell
.venv/Scripts/python -m sources.fetch
.venv/Scripts/python -m sources.build
.venv/Scripts/python -m pytest -q tests/test_sources.py
~~~

Only fetch needs network access. It requests 98,195,058 bytes on an empty cache.
The initial investigation also read archive indexes and source metadata.
The downloader checks each range and SHA-256 file hash against sources/lock.json.
The offline builder checks the files again. It replaces results in data/external.
It uses Python 3.12, PokerKit, requests and NumPy. It starts no workers.

## Sources and permitted use

| Source | Sample | Decisions before deduplication | Local use |
|---|---|---:|---|
| [RZ412/PokerBench](https://huggingface.co/datasets/RZ412/PokerBench) | Complete postflop test CSV | 10,000 | Apache-2.0 dataset tag. Reserve all 22 flop groups for audit. |
| [jevonmao/postflop-solver-reasoning-traces-1m](https://huggingface.co/datasets/jevonmao/postflop-solver-reasoning-traces-1m) | First 80 MiB of raw JSON lines | 31,167 | CC BY 4.0. Use actions only for fold prediction. |
| [jevonmao/NoLimitHUPoker](https://huggingface.co/datasets/jevonmao/NoLimitHUPoker) | First 30,000 records of 2017 shard 00000 | 24,336 | No license in repository metadata. Audit only. |
| [aipoker-bot/llm-poker-dataset](https://github.com/aipoker-bot/llm-poker-dataset/releases/tag/v0.3) | Human release, heads-up Hold'em only | 16,645 | CC BY 4.0. Mixed human and model actions. Audit only. |
| [Juho Kim et al., A Dataset of Poker Hand Histories](https://doi.org/10.5281/zenodo.17136841) | 24 complete 2014 ACPC heads-up no-limit match files | 238,366 | CC BY 4.0. Use observed competition actions for fold prediction. |

Keep the source credits, links and [CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/) with derived material.
The importer extracts visible state, normalizes actions, checks claims and removes duplicate records.
Keep the mixed audit file local. The sources have different rights.

## Files in data/external

- Each source has a .raw file and a .json file with its URL, offset, length, hash and license.
- bench.raw contains CSV. ai.raw and hu.raw contain gzip data. trace.raw ends with one incomplete line.
- acpc.raw starts at ZIP offset 965826033. The reader checks each complete member's length and checksum.
- manifest.json contains source credits, input hashes, rejection counts, explanation checks and reserved flops.
- rows.jsonl holds 312,412 unique records. Each line contains one JSON object.
- model.json contains ordered features and two sets of weights. metrics.json contains validation results.

Each record includes source, ref, id, group, split, reason, street, hole, board, position, history, pot, legal, action and facts.
The ref field gives the original line number, starting at 1. ACPC uses member, hand key and zero-based action index.
Trace records also contain ex_idx and matchup. Cards use two characters each. The board stops at the decision.
Pot values use source chips. Both training sources use 100 chips per big blind.
Empty history, empty legal lists and null pots indicate missing data. ACPC legal lists show only passive options and folds.
Audit records retain source action names. For example, ai uses cc for check or call.

Use only split=train for fitting. The builder uses oracle.clean_data.flop_class and split_for.
All suit permutations and flop orders share a group. Validation uses separate groups. Project test groups stay outside both splits.
The decision ID combines visible cards, position, available history, pot and menu. It excludes the chosen action.
The builder removes 8,102 repeats and keeps conflicting action groups in audit.
Different history formats can hide equivalent decisions. Incomplete audit histories can merge distinct decisions.

## Explanation checks

PokerKit computes the best current hand. Rules check explicit hand names and introductory card lists.
Numeric rules compare quoted equity and expected value with the scenario. They cannot confirm the solver output.
The facts field contains checks, made and status when text exists. An empty object means no text.
Partial means all recognized claims passed. Unchecked means the rules recognized no claims.
Conflict means at least one check failed. Rules can misread natural language.
The trace audit found 21,617 partial matches, 8,687 unchecked explanations and 863 possible conflicts before filtering.
The ai audit found 9 partial matches, 3,774 unchecked explanations and 1 possible conflict.
Neither model uses explanations, solver values, results or opponent cards. No explanation qualifies as fully verified.

## CPU validation

Each logistic regression estimates fold probability when a player faces a bet or raise.
Use sources.build.features on a compatible record. Multiply each feature by its weight and sum the products.
Apply 1 / (1 + exp(-sum)) to obtain the probability. The classification threshold is 0.5.
The baseline always predicts the training fold rate. The Brier score measures mean squared probability error. Lower scores are better.

| Sample | Train | Validation | Baseline accuracy | Model accuracy | Baseline Brier | Model Brier |
|---|---:|---:|---:|---:|---:|---:|
| trace | 13,068 | 1,675 | 66.09% | 77.07% | 0.2241 | 0.1552 |
| acpc | 49,017 | 6,013 | 55.86% | 76.47% | 0.2468 | 0.1640 |

The samples cover consecutive records. Sampling and action selection can affect fold rates.
The models measure agreement with recorded actions. Accuracy cannot establish playing strength or optimal play.
The integration test checks saved predictions, unique IDs, rights gates and split separation when local artifacts exist.
