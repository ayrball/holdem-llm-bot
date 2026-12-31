# Riverlab

Play heads-up no-limit Texas Hold'em against a local practice bot. Review hands and study solver decisions.
This app uses practice chips only. It runs on the loopback address and keeps progress in the current browser.

## Open Riverlab on this Windows computer

1. Open the newest `Riverlab-YYYYMMDD-HHMM.exe` in `dist`. Older installations use `dist/Riverlab.exe`.
   Close the previous instance after your hand before you switch versions.
2. Keep the console open while playing. Close it to stop that instance.
3. Use the same browser and address to keep your progress.
4. Open **Progress** to check the active filename or source copy.

Reloading **Play** in the same tab [recovers an unfinished hand](docs/LOCAL_RELEASE.md#recover-a-hand-after-a-reload) while the local server retains it.
After a lost reply, the app reads the current state without repeating your move.
Session storage must be available. A server restart clears active hands.

From the source tree, use `Riverlab.cmd` after setup. Open http://127.0.0.1:8741/ if needed.
The executable, archives, fitted models and practice bank stay outside Git.
A source-only installation has three example drills and an equity fallback.

## What to try

- **Play**. Pick your next seat. Select a bet size or enter a legal total. Review decisions after each hand.
- **River review**. [Compare all 990 opposing hands](docs/PRACTICE_REVIEWS.md#which-hands-could-beat-yours) after a river exercise. [Change the range](docs/PRACTICE_REVIEWS.md#try-a-smaller-range) to see how the value of a call changes.
- **Practice**. Filter by street, position, pot type and made hand. Compare your choice with solver probabilities and EV in chips.
- **Ranges**. Select a preflop line and one of 169 starting hands. Each color shows an action's frequency.
- **Big pots**. [Bet or check](docs/LARGE_POTS.md#bet-or-check) on 125 hands. [Test a river bluff](docs/LARGE_POTS.md#river-bluff-calculator) at different fold rates. Compare a river call with a fold on 64 more. [Replay the betting](docs/LARGE_POTS.md#replay-to-river) or use the [pot odds calculator](docs/LARGE_POTS.md#river-call-calculator) before revealing the opponent.
- **Progress**. [Replay hands](docs/PRACTICE_REVIEWS.md#replay-saved-hands), [review big wagers](docs/PRACTICE_REVIEWS.md#review-a-large-wager-you-faced) and retry missed questions. Export a report to check your scores.

In **Progress**, [compare final calls with folding](docs/PRACTICE_REVIEWS.md#final-calls-versus-folding).
For earlier calls, [see how later bets changed the result](docs/PRACTICE_REVIEWS.md#what-happened-after-your-call).
Filter by **All-in before river** to [try other turns and rivers](docs/PRACTICE_REVIEWS.md#which-cards-could-change-the-result).
Open a completed hand to [practice a similar decision](docs/PRACTICE_REVIEWS.md#practice-a-similar-decision) with the solver.

Choose [Try 12 showdowns](docs/PRACTICE_REVIEWS.md#read-the-board) in Practice to learn hand rankings.
Use [minimum pot sizes](docs/PRACTICE_REVIEWS.md#practice-large-pots) to focus on larger decisions.
After an answer, [try a different mix](docs/PRACTICE_REVIEWS.md#try-a-different-mix) to compare your strategy with the solver.
After a showdown, [compare both players' best five cards](docs/PRACTICE_REVIEWS.md#compare-the-best-five).
Open Progress to [filter hands by their ending](docs/PRACTICE_REVIEWS.md#filter-by-the-final-action) and quiz yourself on saved showdowns.

A practice round shows each matching drill once. A filter change or reload starts a fresh round.
After the last drill, select **New round** to shuffle again. A single match shows **Repeat drill**.
Scheduled reviews open separately. The browser keeps your practice results across rounds.

The bot uses a separate preflop table when the button opens to 200 chips. Both tables exclude limps.
The main model covers two postflop lines and limited bet sizes.
After a check, the bot can also respond to a half-pot flop bet in three situations.
These follow a 200-chip open and call, a 250-chip open and call, or a 250-chip open and 875-chip reraise and call.
The bot can fold, call or raise to 2.5 times the bet. It rounds to the nearest chip.
This estimate uses the actual price. It gives no solver grade for the custom bet.
After a custom size, the bot can use a regular bet or raise when a shove would cost over twice the pot.
On the river, the bot checks every possible opponent hand before folding. It never folds a guaranteed win or tie.
When no table or model covers a decision, the bot uses a backup rule. It compares its hand with a random hand.
Hand review marks your own decisions of this kind as not graded. It never shows the backup rule's percentages.
The fold predictors and Qwen estimates show learned behavior. They never set your grade.
The 0.05 big blind and 5% review cutoffs are practice settings. They cannot certify an action as correct.
The bet box uses your total for this betting round. The preview shows the extra chips and remaining stack.
For example, raising to 249 from the 50-chip small blind adds 199 chips.
Custom wagers can change the bot's strategy sharply, even by one chip.
After the hand, review the opponent's call price and the nearest menu size when available.
The app gives no solver grade for custom sizes.
In hand review, open **Compare bet sizes** under your wager. Enter another legal chip total.
The table shows the opponent's call, pot and break-even equity for both sizes.
Changing the total here leaves the recorded hand and results unchanged.
After a fold, the app shows the contested pot and lists returned chips separately.
The review hides the opponent's private cards and probabilities after a fold.
No human win rate has been established.

See [validation](docs/ITERATIONS.md), [current status](docs/STATUS.md), [model notes](docs/MODELS.md)
and [external sources](docs/SOURCES.md).

## Test on Windows with Python 3.12

Run these commands in PowerShell from the repository root. Tests use saved decisions and simulated servers.
They need no GPU, model, solver installation or account.

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest tests -q
```

The default test search stays in `tests/`. Optional research tests need PyTorch and the local pilot board list.
The app, hand replay, pot sensitivity and history statistics tests run without that training environment.

The 39 small examples in `tests/fixtures/v1g.jsonl` cover both pot types on the 9c5d3h flop.
They check action order, chip amounts, board paths and saved hand values on a clean checkout.
Git excludes the full archive in `data/`. The optional archive tests skip when those files are absent.

## Check saved data without training

See [offline cleanup](docs/CLEAN_DATA.md). The builder reads the original files in `data/precompute`.
It writes separate files in `data/clean`. Select a new destination for each later build.
Use `--input-root data/precompute-v2` for the new GPU exports.
The builder never runs a solver or trains a model.

## Optional solver builds on Windows

Install Git, Rust and Visual Studio C++ Build Tools with the Windows SDK.
GPU solves also require an NVIDIA GPU and sufficient video memory for the selected tree.
The following commands build the clients without starting a solve.

```powershell
git clone --no-checkout https://github.com/MatthewPDingle/GTOpen.git third_party/GTOpen
cd third_party/GTOpen
git -c core.longpaths=true checkout b69ea07c79884fc598757dc45c712e73976db810
../../.venv/Scripts/python -m pip install --target .cuda-nvrtc nvidia-cuda-nvrtc-cu12
cargo build --release -p server --features gpu
cargo build --release -p solver --features gpu --bin solve-cli
cd ../..
git clone https://github.com/b-inary/postflop-solver.git third_party/postflop-solver
git -C third_party/postflop-solver checkout 9d1509f
cd oracle/pfs-cli
cargo build --release
cd ../..
```

See [solver protocols](oracle/README.md) and [dependency records](NOTICE).
The Colab notebook requires a separate manual run. Package its inputs with
`python scripts/pack_for_colab.py`. Running the notebook starts GPU work.
