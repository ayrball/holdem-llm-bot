# Build clean poker decisions offline

Run this command from the repository root with Python 3.11 or later.

~~~powershell
python -m oracle.clean_data --input-root data/precompute --out-root data/clean --workers 4
~~~

The builder uses the Python standard library. It reads saved files only. It starts no solver or training process.

1. Use a stable input archive. Stop writes to that archive before the build.
2. Choose a new output directory for each run.
3. Check for `data/clean/stats.json` before using the output.

The command shows the default paths and worker count. The default selection is `--pots srp200_lab 3bp200_lab --menu v1g`.
Each worker reads one compressed board file at a time. It processes one decision per line.
The builder uses gzip level 1 for output. It reports file progress in manifest order.

For a small local archive, use this example.

~~~powershell
python -m oracle.clean_data --input-root data/sample --out-root data/sample-clean --pots srp200_lab --workers 1
~~~

## Input checks

Each `<input-root>/<pot>/<menu>/manifest.jsonl` lists one JSON record per line.
Each record names a sibling `<board>.jsonl.gz` file.
The last newline-terminated record for each board wins within its pot and menu.
The builder ignores an incomplete final line. It never changes the source manifest.
It stops if the latest record fails checks. It never uses an older record as a substitute.

The run must have state `done`, no reported error, and JSON boolean `gpu: true`.
Exploitability must be finite and between zero and the target, inclusive.
The builder reads `config.target`, then a top-level `target`, then 0.5 for legacy records.
All targets use percent of the pot.

The builder checks the board filename, pot type, menu and positive counts.
It checks `dump_sha256` against compressed bytes and `content_sha256` against decompressed bytes when present.
These digests identify the exact file contents. Legacy records without digests allow count checks only.
The input node and acting hand counts must match `dump_nodes` and `dump_hand_rows`.
Unreadable files, invalid JSON in complete records, count errors and digest errors stop the build.
The builder publishes each file after its checks. It writes `stats.json` last.
A failed build can leave partial files. Discard incomplete output from downstream use.

## Split and output

The builder assigns each flop class before reading hand rows. It tries all 24 suit renamings.
It sorts the three card strings and takes the smallest joined string across those renamings.
It converts the SHA-256 hash of this ASCII string to an integer and takes the remainder modulo 100.

| Remainder | Directory | Use |
| --- | --- | --- |
| 0–79 | train | Repeated learning |
| 80–89 | validation | Compare candidates |
| 90–99 | test | Final evaluation only |

The proportions are approximate. Small archives can have empty splits.
Both pot types, every private hand and every later card for one class stay together.
Adding boards leaves existing assignments unchanged. Keep the test directory out of training and model selection.

Each populated split contains `manifest.jsonl`. Each record includes the output path relative to the output root,
split, flop class, complete source record under `run`, and file statistics under `stats`.
Source settings and digests describe the raw file. Older exports can lack solver revisions and sampling settings.

Each `<split>/<pot>/<menu>/<board>.jsonl.gz` contains one JSON object per retained decision.
Each object has `source_line` (starting at 1), `path`, `street`, `board`, `pot`, `put`, `player`, `actions` and `hands`.
Each acting hand is one example. The builder omits opponent rows and decisions with no retained hands.
The original action order links each probability in `strategy` to the same index in `actions` and `evs`.
EV means expected value in chips. The builder preserves the full probability vector without rounding or rescaling.

## Coverage of the 103-class archive

The [local archive summary](../data/clean/stats.json) counts flop classes, decisions and private hands separately.
Each decision shares one public betting history across many private hands.

| Split | Flop classes | Retained decisions | Retained private hand rows |
| --- | ---: | ---: | ---: |
| train | 88 | 92,923 | 47,450,287 |
| validation | 11 | 11,616 | 5,953,551 |
| test | 4 | 4,224 | 2,167,487 |
| Total | 103 | 108,763 | 55,571,325 |

The 2,167,487 test rows cover just four flop classes.
Sampling more private hands from those boards cannot show performance on new flop classes.
The [language model evaluation](MODELS.md#language-experiment) already used 431 test examples.
Keep the original results for comparison. Reserve new classes for an independent release evaluation.

### Plan for an independent comparison

1. Freeze both model versions and the scoring rules before selecting new boards.
2. Use the [builder's class and split rules](../oracle/clean_data.py) for every candidate board.
3. Exclude classes from earlier training, development, practice and evaluation records across both pot types.
4. Record the new test classes, solver settings and board selection method before scoring.
5. Compare both models on identical decisions, private hands and legal actions.
6. Report [strategy errors](MODELS.md#check-the-installed-strategy-against-solver-frequencies) by flop class, street and pot type.
7. Show both the average across classes and the average across decisions.

The first average gives each flop class equal weight. The second gives more weight to classes with more sampled decisions.
For uncertainty estimates, keep both pot types and all related decisions together when resampling a flop class.
If a result guides another model change, record those classes as previously evaluated.

## Exclusions and statistics

The builder counts the first failure per acting hand. A decision error excludes every hand at that decision.

1. Check board length, street, card names, unique cards and agreement with the source flop.
2. Check player, pot, contributions, path structure and later cards. Require distinct action kind and amount pairs.
3. Reject malformed private cards, repeated cards and conflicts with any board card.
4. Require finite positive `weight`, `reach` and `valid`. Reach measures remaining path probability.
   The solver reports compatible opponent weight in `valid`. A zero in either factor removes the joint probability.
5. Require equity in [0, 1] and finite hand EV.
6. Require one probability and one finite action EV per action.
   Probabilities must lie in [0, 1] and sum to 1 within 0.00001.
   The probability-weighted action EV must match hand EV within 0.01 chips.
7. Exclude one-action decisions as `forced_action` after the other checks.

The builder checks data consistency. It does not replay betting rules or prove optimal play.

Read `total`, `splits` and `classes` in `stats.json`. Missing counter keys mean zero.

- `counts` includes input and retained nodes and rows, invalid nodes and forced nodes.
- `excluded` groups rejected rows by reason. Their sum plus `kept_rows` equals `rows`.
- `streets` counts nodes, rows and retained rows by street for decisions with valid context and actions.
- `action_nodes` counts decisions offering each action kind per street, including forced decisions.
  Two sizes of the same bet count once per decision.
- `action_mass` sums retained probabilities by street and action kind across all sizes.

The builder does no further sampling. The exporter samples later cards at fixed intervals and limits node counts.
These totals describe the archive. They cannot estimate live play frequencies.

## Tests

~~~powershell
python -m pytest tests/test_clean_data.py -q
~~~

The tests use small temporary archives. They check exclusions, worker retries, digests, quality limits, output counts and split isolation.
