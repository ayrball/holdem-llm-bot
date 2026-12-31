# Local Windows checks

Riverlab runs from source or from a single Windows executable.
The [PyInstaller runtime guide](https://pyinstaller.org/en/stable/runtime-information.html#using-sys-executable-and-sys-argv-0) describes how to identify the running executable.
The app shows only its filename under Progress. Renaming the file changes the displayed name.
Source runs display "Source copy". This helps distinguish a running server from a newly opened copy.
The normal launch address stays the same so the browser can reuse saved progress.

The browser tests request a separate temporary port and a private browser profile.
The Chromium checks use software rendering through `scripts/riverlab_browser.py`.
Each check verifies that Chromium has disabled hardware acceleration before opening the test page.
These settings apply only to the test browser.
For CPU-only checks, run `$env:CUDA_VISIBLE_DEVICES='-1'` in the test PowerShell session first.
The [Python server guide](https://docs.python.org/3/library/socketserver.html#socketserver.BaseServer.shutdown) requires a separate thread for server shutdown.
Only a test run listens for the end of its input stream. Closing that stream lets the executable exit cleanly.
The HTTP interface has no shutdown operation.


## December 29 local build

Open `dist/Riverlab-20261229-2347.exe` on the project computer.

**Version note.** The source copy gained [List only](PRACTICE_REVIEWS.md#show-only-the-hand-list) after the 23:47 build.
That executable still shows the filters and tools above **Recent hands**.
Check the filename under **Progress** if you cannot find the button.
The [work log](AWAY_LOG.md) records the packaged checks at 23:50 and the source change at 23:53.

In **Progress**, [find saved result differences](PRACTICE_REVIEWS.md#find-saved-result-differences).
[Review results by pot size](PRACTICE_REVIEWS.md#results-by-pot-size) or [leave out one result](PRACTICE_REVIEWS.md#leave-out-one-result).
After a hand, [compare moves with the human sample](OPPONENTS.md#read-the-comparison-after-a-hand).
In **Progress**, [see how the opponent replied to a raise](PRACTICE_REVIEWS.md#after-you-raised).
[Follow the chips](PRACTICE_REVIEWS.md#follow-the-chips-after-a-raise) to separate uncalled chips from later payments.
For a river fold, [compare each possible call result with the recorded play](PRACTICE_REVIEWS.md#what-if-you-had-called).
Riverlab [checks saved pots](PRACTICE_REVIEWS.md#check-a-saved-pot) and shows any difference without changing the hand.
In **Progress**, [find hands with several river wagers](PRACTICE_REVIEWS.md#find-hands-with-several-river-wagers).
[Compare prices in one hand](PRACTICE_REVIEWS.md#compare-river-prices-in-one-saved-hand) with the same weights.
[See all prices together](PRACTICE_REVIEWS.md#see-all-prices-for-one-selection) or [remove one hand type](PRACTICE_REVIEWS.md#remove-one-hand-type-from-a-river-range).
In **Practice**, try [six river bluff prices](PRACTICE_REVIEWS.md#practice-river-bluff-prices).
After each price question, [compare the number of wins or folds](PRACTICE_REVIEWS.md#compare-the-number-of-wins-or-folds).
In **Progress**, select a reply count to replay specific folds, calls or raises.
Riverlab [checks older strategies](PRACTICE_REVIEWS.md#check-an-older-saved-strategy) before displaying move frequencies.
Under **Recent hands**, [find less likely bot moves](PRACTICE_REVIEWS.md#find-a-less-likely-bot-move).
Open [How the bot chose](PRACTICE_REVIEWS.md#see-how-the-bot-chose-a-move) to try example draws.
Riverlab keeps the opponent's strategy hidden after folds.
Call prices as small as one chip into 39,999 now show 0.0025%.
In **Progress**, [compare the same drills](PRACTICE_REVIEWS.md#compare-the-same-drills) or [review only scheduled repeats](PRACTICE_REVIEWS.md#compare-scheduled-reviews).
[Retry the largest increase](PRACTICE_REVIEWS.md#retry-the-largest-increase) or [export matched scores](PRACTICE_REVIEWS.md#read-matched-scores-in-the-practice-report).
Under **All sessions**, [compare replies by wager size](PRACTICE_REVIEWS.md#compare-replies-by-wager-size).
[Replay the decisions](PRACTICE_REVIEWS.md#replay-replies-of-one-size) or [count legal chances to raise](PRACTICE_REVIEWS.md#count-chances-to-raise).
[Check how much one hand changed the rates](PRACTICE_REVIEWS.md#check-how-much-one-hand-changed-the-rates).
In **Progress**, [browse saved hands](PRACTICE_REVIEWS.md#browse-a-long-hand-list) or [filter by seat and raises](PRACTICE_REVIEWS.md#review-hands-by-seat-and-preflop-raises).
In **Practice**, [hide filters on short screens](PRACTICE_REVIEWS.md#practice-on-small-screens) to see the cards and moves together.
The executable includes the existing portable policy, 192 solver drills and 189 simulated river hands.
After a river answer, [compare both seats](LARGE_POTS.md#compare-both-seats) to see how each move changes both stacks.
Open **Progress** to [find large pots you declined](PRACTICE_REVIEWS.md#find-large-pots-you-declined).
Choose [First large wager faced](PRACTICE_REVIEWS.md#first-large-wager-faced) to review one decision per hand.
Open [Where losses grew](PRACTICE_REVIEWS.md#where-losses-grew) and select a payment to replay the decision before it.
Try [Find call amount and price](PRACTICE_REVIEWS.md#find-call-amount-and-price) to calculate both answers from your saved bets.
[Compare gains and losses](PRACTICE_REVIEWS.md#compare-gains-and-losses-after-continuing) for first calls and raises.
In [Facing another wager](PRACTICE_REVIEWS.md#facing-another-wager), [separate same-street raises from later wagers](PRACTICE_REVIEWS.md#separate-same-street-raises-from-later-wagers).
[Replay both decisions](PRACTICE_REVIEWS.md#replay-both-decisions-in-one-hand) to [compare both fold results](PRACTICE_REVIEWS.md#compare-the-two-fold-results).
During a replay, [try a different move](PRACTICE_REVIEWS.md#try-a-different-move-in-a-replay) to check chip amounts.
Use [Any share](PRACTICE_REVIEWS.md#filter-by-the-share-needed-to-call) to group decisions by the price you faced.
After a flop or turn answer, [test every possible next card](PRACTICE_REVIEWS.md#which-next-cards-improve-my-hand).
In a saved replay, [compare possible opponent hands](PRACTICE_REVIEWS.md#compare-the-same-opponent-hands) before and after that card.
[Choose opponent cards](PRACTICE_REVIEWS.md#choose-opponent-cards) and [check your pot share](PRACTICE_REVIEWS.md#compare-your-pot-share).
Keep both hands to [compare all 45 turns](PRACTICE_REVIEWS.md#compare-all-45-turns-against-one-example).
[Try a river](PRACTICE_REVIEWS.md#check-each-possible-river-against-the-example) and compare both sets of five cards.
Open **Practice** for ten calls [on the flop](PRACTICE_REVIEWS.md#call-or-fold-on-the-flop) and ten [on the turn](PRACTICE_REVIEWS.md#call-or-fold-on-the-turn).
After answering, [change the call price](PRACTICE_REVIEWS.md#when-does-the-price-change-the-answer).
On a flop question, [compare all 45 turns](PRACTICE_REVIEWS.md#compare-all-45-turns).
Under **Final calls versus folding**, [compare actual calls with their averages](PRACTICE_REVIEWS.md#how-much-did-the-last-cards-change).
Open one hand to [check the effect of each card](PRACTICE_REVIEWS.md#how-did-each-card-change-the-result).
Open **Progress** to [retry saved all-in calls](PRACTICE_REVIEWS.md#practice-saved-all-in-calls) on the flop or turn.
In **Big pots**, [record a river estimate](LARGE_POTS.md#record-a-river-estimate) before calling or folding.
You can [review the estimates](LARGE_POTS.md#review-your-river-estimates) and practice the same prices with hidden opponent cards.
The preflop quiz adds 920 eligible chart decisions. It scores recall of the most frequent move.
Open **Ranges** to [practice a sequence](PRACTICE_REVIEWS.md#practice-a-preflop-line) or [one starting hand](PRACTICE_REVIEWS.md#practice-the-same-starting-hand).
Open **Progress** to [practice your own preflop moves](PRACTICE_REVIEWS.md#practice-saved-preflop-moves).
Postflop solver drills now let you [compare chip totals](PRACTICE_REVIEWS.md#compare-chip-totals) before answering.

Use [Earlier moves](PRACTICE_REVIEWS.md#read-earlier-preflop-moves) to see how often a starting hand takes earlier raises.
Open a saved hand to [compare your preflop move](PRACTICE_REVIEWS.md#compare-your-preflop-action) with the matching chart.
Explore [card removal](PRACTICE_REVIEWS.md#which-hands-do-your-cards-block) in a river review.
In solver practice, [inspect the cost of each action](PRACTICE_REVIEWS.md#try-a-different-mix) after answering.
Use [Pot %](#check-chip-totals-before-betting) to preview a wager before you submit it.
Choose [Replay from move](PRACTICE_REVIEWS.md#replay-a-specific-decision) to see the cards and pot before any recorded move.
Use **Big pots** to switch between 64 call decisions and 125 [betting decisions](LARGE_POTS.md#bet-or-check).
Eight of the bets also include a response to a raise.
Choose [Face a bet](LARGE_POTS.md#face-a-bet-as-the-big-blind) to play the opposite seat on those 125 deals.
The app excludes new estimates after you see both seats, even when you skipped the first seat.
Select **Bet or check**. Expand [What if checking can win?](LARGE_POTS.md#river-value-and-raises) to compare possible returns.
After a raise, **Three river lines** compares the result of checking, betting and folding, and betting and calling.
The 125 additional hands come from the training partition. No new weights entered this release.
This copy adds [river replay](LARGE_POTS.md#replay-to-river), [wager filters](PRACTICE_REVIEWS.md#review-a-large-wager-you-faced)
and [call price retries](PRACTICE_REVIEWS.md#retry-missed-call-prices). Earlier copies remain available.
Choose [One per deal](LARGE_POTS.md#avoid-repeated-deals) for 60 different deals in the call exercises.
Open **Progress** to [filter your responses](PRACTICE_REVIEWS.md#review-your-response) or [compare river bluff sizes](PRACTICE_REVIEWS.md#compare-river-bluff-sizes).
Practice shows the chips needed to call and labels each player's actions.
After a river decision, open [Which hands could beat yours?](PRACTICE_REVIEWS.md#which-hands-could-beat-yours).
Select [Try a smaller range](PRACTICE_REVIEWS.md#try-a-smaller-range) to test different opponent hands.
Select **What if I bluff?** to test the [fold rate for a river bluff](LARGE_POTS.md#river-bluff-calculator).
The app checks the displayed question before grading. It excludes unknown save fields from practice reports.
Reload the same tab to [recover an unfinished hand](#recover-a-hand-after-a-reload) while the server runs.
After a showdown, custom wager reviews identify the method the bot used for its reply.
Open **Practice** and select [Try 12 showdowns](PRACTICE_REVIEWS.md#read-the-board) to learn hand rankings.
Filter by [how a hand ended](PRACTICE_REVIEWS.md#filter-by-the-final-action) in **Progress** to repeat saved showdowns.
Select [Compare the best five](PRACTICE_REVIEWS.md#compare-the-best-five) for a card comparison after a showdown or a Big pots answer.
The browser checks the winning cards before recording a live showdown or opening a simulation library.
If two tabs submit different moves, select **Retry** to load the move that reached the server first.
After a river review, [adjust the range weights](PRACTICE_REVIEWS.md#try-a-smaller-range) to test different assumptions.
Use [Try an opponent hand](PRACTICE_REVIEWS.md#try-an-opponent-hand) to check one possible holding against your cards.
Open **Progress** and select **Compare pot sizes** to [practice 20+ BB](PRACTICE_REVIEWS.md#practice-large-pots).
After an answer, [try a different mix](PRACTICE_REVIEWS.md#try-a-different-mix) to compare action frequencies with Qwen and the solver.
Choose [Practice a similar decision](PRACTICE_REVIEWS.md#practice-a-similar-decision) after reviewing a hand or answering a Big pots question.
After a related river call, [compare both call prices](PRACTICE_REVIEWS.md#compare-the-two-river-calls) with one example share.
The solver grades only the new drill. The playing model stays the same.
Open **Progress** to [compare final calls with folding](PRACTICE_REVIEWS.md#final-calls-versus-folding).
Expand [River bets versus checking](PRACTICE_REVIEWS.md#compare-river-bets-across-saved-hands) to review your saved bets.
Open a hand to [test different responses](PRACTICE_REVIEWS.md#test-a-river-bet-in-your-own-hand).
Under **Try an opponent hand**, [browse examples by result](PRACTICE_REVIEWS.md#find-an-example-by-result).
Select **Add to list** to [compare individual hands](PRACTICE_REVIEWS.md#compare-selected-hands) with different weights.
After a graded river decision, [compare your range with the solver](PRACTICE_REVIEWS.md#compare-your-range-with-the-solver).
Choose **All-in before river** to [explore the remaining cards](PRACTICE_REVIEWS.md#which-cards-could-change-the-result).
Choose [Count winning rivers](PRACTICE_REVIEWS.md#count-winning-rivers) in Practice for eight turn examples.
Under **All-in before river**, [practice with your own all-ins](PRACTICE_REVIEWS.md#practice-with-your-own-all-ins).
The private training archives, validation logs and experimental models stay outside this copy.

To test this executable against the matching source files, use system Python with Playwright.

~~~powershell
python scripts/check_local_review.py --exe dist/Riverlab-20261229-2347.exe
python scripts/check_drill_layout.py --exe dist/Riverlab-20261229-2347.exe
python scripts/check_pots_ui.py --exe dist/Riverlab-20261229-2347.exe
python -m scripts.check_saved_results --exe dist/Riverlab-20261229-2347.exe
~~~

The saved result test checks 12 new hands, then changes two copies inside a private browser.
It verifies the counts, returns, replay and seat filters at 320 and 1,280 pixels.
These tests compare the packaged web files with the current source. A later source edit can cause a mismatch.
Use a new filename for later builds. The tests do not change your usual playing session.


## Verify the playing bot

Run `.venv/Scripts/python -m scripts.check_local_tables --exe dist/Riverlab-20261229-2347.exe`.
Omit the executable argument to check the source app.
The test uses fresh practice deals in a separate server.
It covers a fold, a custom raise, an all-in, a minimum raise and 250-chip openings.
It independently scores each showdown and checks returned chips, private cards and repeated requests.
The test requires a recorded postflop action from the trained opponent. It exercises both seats.
Use `python -m scripts.check_local_tables --source-only` to check the fallback policy without fitted models.
The audit recomputes the acting player, street, contributions, legal raise amounts and pot before each decision.
It checks the minimum raise and the maximum wager against the chip history.
It checks every suggested move and each action in the review probabilities.
For each completed hand, the audit also reads the displayed reasons.
It scores the cards available at each decision and checks the hand type against the text.
It rebuilds call amounts from chip contributions and checks the break-even share with exact fractions.
The audit rejects a bot action with zero probability and checks the displayed move frequency.
After a fold, only the standard privacy message may appear in each opponent note.
On the river, the audit checks fallback equity against all 990 possible opponent hands.
It includes both cards revealed later at showdown among the unseen cards.
It counts ties as half a win. It rejects any strategy that can fold an unbeatable hand facing a bet.
The check applies to the strategy, even when the human chooses a different move.
For a custom wager, it checks the added chips, response price, break-even share and nearest available size.
The audit compares each new reply with the previous hand state and the submitted move.
It resumes each hand after each move. Cards, earlier bets and the review menu must match the original replies.
The hand counts are too small to estimate a win rate.


## Check the app without fitted models

Run `python scripts/check_local_review.py --source-only` from the project root.
The selected Python installation needs the development packages, Playwright and Chromium.
The check starts a temporary server with only the app files and practice examples.
It verifies the equity fallback, three example drills, six web files, preflop charts and hand review.
It uses private browser sessions at 320 and 1280 pixels. Closing the temporary server leaves your game running.
This check does not copy the data directory, personal browser history or trained weights.


## Check exported river hands

Run `python -m scripts.audit_exercises` from the project root.
The audit reconstructs each exercise using the deal identifier and public moves.
The [Poker Hand History specification](https://phh.readthedocs.io/en/stable/required.html) defines the game settings and ordered actions.
Comparing only the final stacks cannot catch every wrong card or wager in an exported hand.
The audit checks the full export, exercise fields and results before packaging.

The 64 historical call decisions cover 60 validation deals. Use them only for human review.
The 125 betting decisions use separate training deals. Neither file serves as model training input.
The check requires no raw match archives. It does not change the exercise files.

## Verify solver practice

Run `python -m scripts.audit_practice` to check the practice bank before a Windows build.
The audit replays each visible betting history. It checks the pot, both stacks, action order and fractional chip sizes.
Each question must identify a training flop and match the model's action list.
The audit also checks solver values and both sets of fold probabilities.
For a final river call or check, it checks which payouts the visible cards allow.
A board that forces a split permits only half the final pot minus the call cost.
The 192 questions include 48 such closing decisions. The tighter limit applied to one question.
It needs the local release data. It does not fit a model or create new predictions.
The checks confirm consistency. They cannot establish the accuracy of a strategy.

## Verify all river counts

Run `python -m scripts.audit_river_review` for the full offline check.
This check compares PokerKit with the benchmark's independent five-card evaluator.
It examines all 990 opposing hands on each river. It checks each category, tie counts and best five cards.
It verifies each stronger hand type and the exact number of combinations for each tie-break explanation.
It rejects impossible or repeated opponent cards in the recorded result.
It also checks the winner of the simulated showdown after a call or check.
The local bank has 64 call decisions, 125 betting decisions and 64 solver river questions.
The 250,470 comparisons include repeated cards across questions. They do not represent new simulated matches.

The check reads only exercise data. It leaves the model and match archives unchanged.
Create a `PAUSE` file in the project root to stop the check after the current question.

## Find missing practice results

Open **Progress**. Check the message beside the heading before you reload.

- **New results in memory only**. Keep this tab open. Reloading can lose the new results.
  [Export a practice report](PRACTICE_REVIEWS.md#export-a-practice-report) while the results remain visible.
  The report includes practice scores and scheduled reviews. It excludes played hands. Riverlab cannot import it.
- **Another tab saved progress. Refresh results**. Select this button to read the latest saved results.
- **Saved in this browser**. Check the browser profile and the full address you used before.
  The [default address](../serve.py) is `http://127.0.0.1:8741/`. Using `localhost` or another port selects different browser storage.

The [progress code](../web/app.js) keeps scores, reviews and recent hands in the browser.
Copying the executable to a second computer leaves your progress on the first computer.
If Riverlab cannot read every entry, it keeps the original data and stops saving changes from that page.
Avoid clearing site data while looking for missing results.

## Recover a hand after a reload

The app uses [browser session storage](https://developer.mozilla.org/en-US/docs/Web/API/Window/sessionStorage) for one active hand identifier per tab.
The local server keeps up to 64 hands in memory. A lookup returns the current public view for the original player.
It does not play a move, repeat a wager or create another hand.
Keep the server running. Restarting the server removes these hands.
Open independent tabs from the address bar. A duplicated tab can inherit an existing identifier.

### Repeat a deal request safely

The browser can use [randomUUID](https://developer.mozilla.org/en-US/docs/Web/API/Crypto/randomUUID) to identify each request for a new deal.
The server remembers the last 128 request identifiers and the corresponding hand identifiers in memory.
If the first reply goes missing, a retry can recover the same hand.
A retry cannot change the requested seat. The server still supports the old request format.
Restarting the server clears the request identifiers. An older request may then start a new deal.

## Check chip totals before betting

The [raise size calculation](https://blog.gtowizard.com/how-to-calculate-raises-in-poker/) uses the pot after matching the outstanding bet.
A raise total includes any chips you already paid on that street.
Subtract your previous contribution to get the chips you add now.
Subtract the opponent's previous contribution from that total to get their call price.
Add both payments to the current pot for the pot after a call.
These are chip counts. They do not predict an opponent's response.


Choose **Pot %** to set a total without submitting it.
The menu offers 25%, one third, 50%, two thirds, 75%, 100%, 150% and 200% when legal.
The app rounds to the nearest whole chip. It rounds half chips up.
It excludes sizes below the minimum raise or above the available stack.

For example, suppose the pot starts at 600. Your opponent bets 200.
Matching that bet would put 1,000 in the pot. A 50% raise adds another 500.
The action button shows **Raise to 700**. The opponent needs another 500 to call.
The resulting pot would be 2,000 chips. Select the action button to submit your choice.


## Verify practice prices before scoring

The browser replays the postflop betting history before it presents a solver question.
The starting pot is 500 chips after a single raise or 1,750 after a three-bet.
The replay uses hundredths of a chip for fractional solver wagers.
It checks the acting seat, street, stacks, pot, minimum raises, bet percentages and duplicate sizes.

Before scoring, the browser checks that each action value fits the available chips.
A fold has zero value from this point. A final river call or check must fit the possible showdown results.
The browser allows 0.001 chip for rounding in solver exports.
Inconsistent answers leave the score unchanged. Retry requests the same decision.

