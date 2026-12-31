# Practice review checks

## Practice 27 river check-raises

**[Open the offline quiz](../data/candidates/river_range_practice01/index.html)** in a browser with JavaScript enabled.

1. Review your cards, the board, the bets and the call price.
2. Choose **Fold** or **Call** before you see the feedback.
3. Compare the **Uniform** and **CFR-NLHE weighted** estimates of your pot share.
4. Select **Next hand** to continue. If you missed any hands, choose **Retry misses** after the round.

The uniform estimate gives every possible opponent hand equal weight.
The weighted estimate favors hands that better explain the opponent's bets.
The quiz scores your choice against the weighted estimate. It leaves raises unscored.
The deep01 percentages show how often the model chooses each move. The recorded move shows one random choice.
These estimates apply to this opponent and cannot predict your win rate. Reloading clears quiz progress.
The quiz asks you to decide before giving feedback, following [IES practice guide, recommendation 5b](https://ies.ed.gov/ncee/WWC/Docs/PracticeGuide/20072004.pdf#page=32).

After the round, you can [review the two recorded raises](PATTERNS.md#what-were-the-two-recorded-raises-worth). This optional review leaves your quiz score unchanged.

Run this CUDA command from the project root to build or verify the quiz.

~~~powershell
.venv\Scripts\python.exe -u -m eval.river_range_practice
~~~

## Scheduled reviews in the app

The app schedules missed decisions after ten minutes. After a successful review, the interval increases to one day.
The next successful review schedules the same hand three days later. A third successful review clears it.
A correct answer during early practice counts toward accuracy and leaves the scheduled review in place.
Another mistake resets the interval to ten minutes.

Run `python scripts/check_reviews_ui.py` with the system Python installation.
This test uses [Playwright's clock](https://playwright.dev/python/docs/clock) to advance the browser time.
The test supplies a synthetic drill and a clean browser profile. It leaves the local player's saved progress untouched.


## Old drill keys

When the local engine reports an unknown drill key, the app keeps that entry in browser storage.
The current session skips it so the next due review remains accessible.
Retry checks the missing key again. Reloading clears the temporary exclusion.
A network failure leaves every review available for retry.


## Review large losses

Open **Progress**. Under **Recent hands**, choose **Losses** and **Lowest net first**.
Select [Checked](#find-saved-result-differences) to keep only results that agree with the replay.
Choose the minimum matched pot under **All pots**. One big blind (BB) equals 100 chips.

| Minimum loss | Minimum matched pot | Chips lost at the threshold |
| --- | --- | ---: |
| 10 BB | **20+ BB** | 1,000 |
| 25 BB | **50+ BB** | 2,500 |
| 50 BB | **100+ BB** | 5,000 |

Both players contributed the same amount to the matched pot. Your loss equals half that pot.
To find a wager you declined, use [Pot if called](#find-large-pots-you-declined).
Open a hand to check the decisions and the cards each player showed.

The filters cover the latest 100 saved hands in this browser. The net chip count covers only matching hands.
The all-session totals stay the same.
The pot excludes uncalled bets. Riverlab charges no fee.
For a win or loss, the matched pot equals twice the absolute net result.
For a split, the current source uses the saved pot size when available.
Only a checked replay can [supply a missing amount](#find-an-older-split-pot-without-a-saved-amount). Reloading resets the filters.


### Filter by the final action

Open **All endings** under **Recent hands**. Choose **Showdown**, **My fold** or **Opponent fold**.
**Same hand type** includes split pots. **Kicker decided** finds matching groups where an extra card settled the hand.
Use **Losses** and **50+ BB** with these filters to review large pots.
The response counts, chip total, replays and call exercises follow the selected ending.

The app checks the complete action history and chip result before including a hand in an ending filter.
It also checks the winning cards for showdowns. Select **All endings** to include incomplete older records.


## Practice call prices

Choose **Practice call prices** under Recent hands. The button appears when a matching hand contains a decision facing a wager.
The exercise skips the opening small blind decision. You see only your cards and the board at the decision.
Enter the percentage of the final pot you need to break even without future bets.
The exercise accepts answers within half a percentage point. It then shows your original move.

The browser starts each hand with 100 and 50 chips in the pot.
It adds each public wager once. Both players start with equal stacks.
The difference between their contributions gives the cost to call.
Divide that cost by the pot after a call. For example, 600 into 2,400 requires 20%.
The exercise tests this calculation. It leaves solver scores, chips and saved hands unchanged.

Run `.venv/Scripts/python -m pytest tests/test_review_prices.py -q` with Node installed.
The test compares the browser calculation with PokerKit before each decision in 160 simulated hands.


### Find call amount and price

In **Progress**, filter the saved hands. Then select **Find call amount and price**.
Enter the chips to add and the percentage needed to break even.
Both players' current bets already count toward the displayed pot.

For example, you put in 250 and the opponent raised to 900.
The pot holds 1,150 chips. The call costs 900 minus 250, or 650 chips.
After the call the pot would hold 1,800 chips. Your break-even share is 650 / 1,800, or 36.11%.

The exercise requires the exact number of chips. The percentage can differ by up to half a percentage point.
**Retry missed** repeats a decision if either answer was wrong. Each decision counts once, even after two errors.
The exercise does not change your saved results.

## Read small frequencies

The display uses `<0.1%` and `>99.9%` for tiny differences from zero and one.
A very small probability can reflect solver precision. You need more evidence to interpret it as a deliberate mixed strategy.
The display uses `<5%` when rounding would hide a frequency below the review threshold.
The expected value gap shows `>0.05` when rounding would hide a gap above that threshold.
Riverlab uses the original values to grade decisions.

## Understand a solver drill grade

The expected value gap measures how much your move gives up against the highest solver estimate.
Frequency means how often the solver chooses your move in this situation.
The [grading rule](../serve.py) uses both values. The [practice screen](../web/app.js) shows one of four labels.

| Label | Example gap in big blinds | Example frequency | Counts as accepted |
| --- | ---: | ---: | --- |
| Best value | 0 | 2% | Yes |
| Solver mix | 0.06 | 5% | Yes |
| Within tolerance | 0.05 | 4% | Yes |
| Review again | 0.06 | 4% | No |

**Review again** requires both a gap above 0.05 big blinds and a frequency below 5%.
The code allows a rounding margin of `1e-10` big blinds on the gap.
These cutoffs help select practice questions. An accepted answer can still have a lower expected value than another move.

**Spaced review** opens the earliest available question that is due.
[Review mistakes](#retry-the-largest-mistakes) sorts saved misses by gap and lets you retry before the due time.
Riverlab checks the due time when it records your answer.


## Check the local app

Run `python scripts/check_local_review.py` with system Python and Playwright.
The check starts a separate local server on a temporary port.
It plays a fold, reloads the saved hand and checks the returned chips.
It then opens nine preflop charts and grades a drill with the local solver data.
The check uses fresh browser profiles at widths of 1,280 and 320 pixels.
It closes the test server after the check.


## Replay saved hands

Open Progress and select **Replay hands**. The replay uses your current filters and order.
Only finished hands with a complete timeline appear. The app skips older records without the necessary chip amounts.
Use **Next move** or the right arrow to advance. Use **Back** or the left arrow to go back.
The highlighted seat acts next. The replay shows the pot, each stack and each player's bet on this street.
After an all-in call, deal the remaining board one street at a time.
The final screen reveals the result and any cards shown at showdown. A fold keeps the opponent's cards hidden.
Open **Full review** for the recorded decisions. Replay never changes your scores or sends new moves.


## River call explanation

The [pot odds guide](https://blog.gtowizard.com/what-are-pot-odds-in-poker/) explains the share of the final pot needed for a call.
Riverlab applies this to closing river calls with two players and no fee.
Calling ends the betting. The cost equals the difference in chips remaining between the two seats.
The break-even share equals this cost divided by the pot after calling.

Subtract the solver's fold value from its call value to get the estimated gain from calling.
Add the call cost to this gain. Divide by the final pot to estimate the solver's expected share.
This calculation includes half the pot for a tie. It uses the solver's opponent range.
An independent check compares the result with the archived equity field for each saved river call.
A raise has different outcomes. Compare its expected value separately.
Do not apply this calculation on earlier streets with more betting possible.


After you answer a river drill facing a bet, open **How the numbers work** in Solver result.
The current library has 32 such drills. The solver favors a call in 12, a fold in 12 and a raise in 8.
The comparison uses the original unrounded values. The display rounds each percentage to two decimal places.
Run `.venv/Scripts/python -m pytest tests/test_river_lesson.py -q` to repeat the archive check.


## Select a decision type

Use **All decisions** in Practice to choose **Facing a wager** or **Can check**.
Combine that choice with a street, seat, pot type and hand type. Use **Clear filters** to start a new round.
After a Big pots exercise, select **Practice river calls**.
This opens a separate solver exercise with a different hand. The solver grades only that exercise.
The simulated hand and its result stay in Big pots.


### Practice large pots

Open **Practice**. Choose **20+ BB** under **Any pot size**.
The current 192-question bank has 48 such decisions, including 16 on each street after the flop.
Choose **50+ BB** to focus on 16 river decisions.
The number beside a minimum counts matching questions with the other filters in place.

The table shows the pot before your decision. The size filter adds the amount needed to call.
When checking is free, the current pot already matches the filter amount.
A big blind (BB) is 100 chips. The filter uses public amounts and leaves the solver grade unchanged.

Open **Progress** and expand **Compare pot sizes**. Select **Practice 20+ BB** for a large-pot round.
The panel separates pots under 20 BB from those at or above 20 BB.
It shows accepted answers and the average gap from the solver's highest expected value.
It counts retries. Older attempts without a recorded pot size remain in the overall total.
The practice report stores these counts in `practicePots` from the first tracked attempt onward.


## When progress cannot load

If the browser save contains damaged entries, Riverlab shows the usable hands and reviews.
A warning explains that new results stay in memory. The app leaves the original save intact.
Reloading the page discards those temporary results. The app makes no automatic repairs to browser storage.


## Retry the largest mistakes

Open **Progress** and choose a hand under **Review mistakes**.
The list ranks scheduled decisions by the expected value gap on your last missed attempt.
Each gap compares the solver's highest estimated value with your choice. The unit is big blinds (BB).
The first five appear immediately. Expand the list to see the others.
After you answer, Riverlab shows the previous missed choice and both gaps.
An early correct answer keeps the original review time. The third successful scheduled review removes the entry.
Older reviews without saved choices remain available when due.


## Compare attempts

Open **Progress**, then expand **Compare attempts**.
The panel shows accepted answers and the average expected value gap in big blinds for each group.

- **First recorded** counts the first answer to a drill since tracking began, except for previously scheduled reviews.
- **Due reviews** counts answers to scheduled questions after their review time.
- **Other repeats** includes early retries and other answers to drills you already attempted.

Existing totals remain unchanged. The panel cannot recover individual attempts from older totals.
The groups contain different questions. This comparison alone cannot establish a change in playing strength.


## Practice unanswered drills

Choose **Practice unanswered** on Progress. The browser checks the current library against locally recorded answers and scheduled reviews.
**Next unanswered** chooses another question without repeating a recorded answer.
Opening a question does not count as an answer. Only a valid grade counts.
Progress remembers completed questions after a reload. Changing a practice filter returns to regular rounds.
Library completion measures coverage. It does not mean all answers were correct.


## Multiple browser tabs

Riverlab uses a [Web Lock](https://developer.mozilla.org/en-US/docs/Web/API/Web_Locks_API) to coordinate progress writes from tabs at the same address.
Each writer reads the latest save before it applies one new result.
The [storage event](https://developer.mozilla.org/en-US/docs/Web/API/Window/storage_event) alerts other tabs to changes.
Profiles, browsers and computers still have separate saves.
Browsers without Web Locks can refresh before writing, but simultaneous writes may still conflict there.


If another tab saves a result while Progress is open, select **Refresh results**.
The app keeps the visible list in place until you refresh it.
Run `python scripts/check_progress_tabs.py` to test two simultaneous review answers in an isolated browser.


## Export a practice report

Open **Progress** and select **Export practice report**.
The browser downloads a JSON report with the scores, review schedule and recorded mistakes in this tab.
The file excludes played hands. It includes exercise identifiers and the practice cards for recorded mistakes.
Review dates use UTC. The report can include temporary results when browser storage fails.
This export supports analysis only. Riverlab does not import the report.


## Review a large wager you faced

Open **Progress** and find **Recent hands**. Select a street or a minimum call price.
Both filters apply to the same decision. For example, choose **Turn** and **Call 20+ BB**.
The app finds every saved hand where you faced at least 20 BB on the turn.
A hand counts once, including a fold. Posting the opening blinds does not count.
Older hands need a complete public action history to qualify.

**Replay hands** starts at the first matching decision in each hand.
Use **Restart** to see the events that led to it. **Practice call prices** includes every matching decision.
These filters do not change stored results. The separate pot filter always excludes unmatched bets.


## Retry missed call prices

Select **Practice call prices** under Recent hands. Enter the percentage you need to break even.
The question assumes no further bets. The target equals the call divided by the pot after calling.
The last answer shows the round score and the counts above and below the target range.
Estimates within half a percentage point count as correct, including both boundaries.

Select **Retry missed** to repeat only missed decisions. Each retry starts a separate round.
Closing the dialog ends the quiz. It does not change your solver drill schedule or saved hand history.


### Find a raise or an all-in

Select **Facing raise** under **Recent hands**. Choose **River** to find responses to river raises.
**Facing bet** finds opening bets after the flop. Preflop increases over the blind count as raises.
**Facing all-in** finds both opening all-ins and all-in raises, including short raises.
The minimum price uses only the extra chips needed to call.

Select **Replay hands** to start at the first match.
Select **Next match** to skip to another matching decision within that hand.
The quiz includes every matching decision. The list counts each hand once.


## Review your response

Select **I folded**, **I called** or **I raised** under **Recent hands**.
For example, select **Facing raise**, **Turn** and **I folded** to replay your folds against turn raises.
The price question and replay start at the same decision. You can also select **Next match** during replay.

The response counts use the other filters. They show all responses before you select one.
One hand can have multiple responses. The hand list and net chip total count that hand once.
An all-in above the call price counts as a raise. Calling with your final chips counts as a call.
The counts describe your decisions. They cannot show whether a particular move was profitable.

## Compare river bluff sizes

Open a finished hand. Find your river bet or raise.
Open **Compare bet sizes**. Change the total to compare two [pure bluff prices](LARGE_POTS.md#river-bluff-calculator).
This example assumes you cannot win or tie at showdown. You fold if the opponent raises.
The app uses only the public pot and chips added at your decision. It does not estimate the opponent's fold rate.

For example, you bet 300 and face a raise to 900. The pot now contains 1,800.
Raising to 1,800 adds 1,500 because you already bet 300.
You need 1,500 / (1,800 + 1,500) = 45.45% folds to break even.
Older saves need a complete action history and matching decision notes to show this comparison.

## Which hands could beat yours?

Open **Which hands could beat yours?** after a river exercise or in a completed hand review.
The panel shows your best five cards, counts of wins, ties and losses, and the types of stronger hands.
The app runs the calculation only when you open the panel. Closing the review leaves your scores unchanged.

The [PokerKit hand evaluation guide](https://pokerkit.readthedocs.io/en/stable/evaluation.html) describes standard high hand rankings.
Riverlab compares your best five cards with every two-card holding left after removing your cards and the river board.
There are 45 unseen cards. They form 45 x 44 / 2 = 990 possible hands.
Each combination counts once. A tie counts as half the pot.

This exercise ignores betting patterns and treats every possible hand equally.
It cannot tell you how often a specific opponent will hold a stronger hand after betting.
The calculation uses only your two cards and the five board cards.
It never requests the opponent's cards or changes the playing model.

### When the same type of hand wins

The [standard hand ranking rules](https://www.pokerstars.com/poker/games/rules/hand-rankings/) compare matching ranks before the remaining cards.
A kicker is a remaining card that decides between hands with the same main combination.
For example, two players can share a pair of tens and an ace. The second kicker can still decide the winner.
The panel groups stronger hands by the first difference in the best five cards.
It treats an ace as low in an ace-to-five straight. Suits cannot break a tie.

### Try a smaller range

Open **Try a smaller range** in the river comparison. A range is a set of possible opponent hands.
Clear the selection. Select one or more final hand types. The numbers beside them count two-card combinations.
Each combination starts with the same weight. Choose a percentage beside a type to adjust its influence.
At 25%, each combination counts a quarter as much as one at 100%.
Percentages are relative weights. They need not add up to 100%.
**Equal weights** resets percentages without changing the selected types. **Clear** removes every type.
The panel recalculates your average pot share locally. The number of selected combinations stays separate from their weights.

When you faced a closing river call, the panel also compares a call with a fold.
It multiplies your share by the pot after calling and subtracts the extra call amount.
For saved hands, this requires a final river call or fold by you. An earlier all-in does not qualify.
The panel excludes raises from this calculation. Changing the selection cannot affect grades or the opponent model.

For example, select only hands that make one pair on the first call exercise.
There are 470 such combinations. You win against 205 and split against 69.
Your average share is (205 + 69 / 2) / 470 = 50.96%. The full set of 990 hands gives 24.19%.
Now select all types. Set **One pair** to 25% and leave the other types at 100%.
Your average share falls to 9.39% across the same 990 hands. The call needs 3.02% to break even.
This calculation uses your assumptions. It cannot identify the opponent's actual range.

### Compare the best five

Open **Compare the best five** after a showdown in **Play** or **Progress**.
The app checks all 21 five-card choices for each player.
If both players have the same hand type, an underline marks the ranks that decide the result.
For example, both players can have a pair of aces with a king. The next card can decide the winner.
When the board itself gives both players their best hand, the pot splits.

**Big pots** shows this comparison after your last decision.
The heading specifies the alternative that reaches showdown. Calling a raise and checking behind can have different costs.
A stronger hand can still lose the pot by folding. The comparison does not grade the decision.

The [PokerKit hand evaluation guide](https://pokerkit.readthedocs.io/en/stable/evaluation.html) covers the independent reference used in tests.
The comparison runs in your browser. It never retrieves a hidden hand from a live game.


### Read the board

In **Practice**, select **Try 12 showdowns** for a new round without any saved hands.
The examples cover all nine hand types. Two questions end in split pots. Your solver drill stays open.

In **Progress**, choose **Read the board** when the selection includes a verified showdown.
The app assigns your cards to Hand A or Hand B at random. It hides the recorded result.
Choose **Hand A**, **Split pot** or **Hand B**. Compare the best five cards after each answer.
Use **Show original cards** to check the original board. Choose **Retry missed** to repeat only incorrect answers.

The quiz skips folds, incomplete hands and records with inconsistent payouts.
Closing the quiz clears the round. It does not change your saved hands, solver grades or playing record.


### Sources for range weights

The [postflop-solver range code](https://github.com/b-inary/postflop-solver/blob/main/src/range.rs) associates weights with two-card hands and removes blocked cards.
The [eval7 hand range guide](https://github.com/julianandrews/pyeval7#hand-ranges) distinguishes range parsing from weighted equity calculations.
Its equity functions do not support weighted ranges. Riverlab uses its own calculation on visible cards.
Neither project supplies training hands or model parameters for this exercise.


### Try an opponent hand

Open **Which hands could beat yours?** after a river review. Select **Try an opponent hand**.
Choose a first card and a second card. The list excludes your two cards and the five board cards.
The second list also excludes your first choice. Choose **Reset cards** to start over.

For example, open the first call exercise under **Big pots**. Answer the question.
Choose the jack of hearts and the three of diamonds as an example.
Both hands have a pair of tens, an ace and a queen. The jack beats your nine.
The example shows why the third kicker matters.

The browser uses only the seven visible cards and your two choices.
The example ignores range weights. It never loads a hidden hand or changes your score.


### Sources for mixed strategy practice

[Principles of GTO](https://blog.gtowizard.com/principles-of-gto/) explains why a player can use several actions with one hand.
[The Three Laws of Indifference](https://blog.gtowizard.com/the-three-laws-of-indifference/) explains the difference between equal action values and a strategy an opponent can exploit.
These are conceptual references. Riverlab uses the existing local solver estimates and its own browser calculations.


### Try a different mix

After you answer a solver drill, open **Try a different mix**.
A mixed strategy uses different actions in the same situation. Move one slider. The others share the remaining percentage.
Select **Your answer**, **Solver mix** or **Even split** to start another comparison.
Choose **Qwen mix** when a local model estimate exists for each action.
This option applies the rounded model frequencies to the solver's values. It cannot measure Qwen's win rate.

The app multiplies each action's estimated value by its frequency and adds those results.
The gap compares this total with the best individual action. Both use chips.
Open **Which actions explain the gap?** to check the cost of each action in your mix.
For example, a call earns 40 fewer chips than a check. Calling 25% of the time costs 10 chips on average.
The app adds each cost before rounding. A zero cost can also mean that your mix never uses that action.
The solver reference uses its original frequencies. The sliders round to 0.1 percentage points and always total 100%.

The frequency comparison adds the increases needed to match the solver mix.
For example, changing a 50% call and 50% fold to a 100% call changes half the decisions.
Two mixes can have similar values against a fixed opponent. An opponent who changes strategy can produce different results.
The controls never change your submitted answer, review schedule or the playing model.


### Practice a similar decision

Open a completed hand in **Progress** or **Play**. Find one of your actions after the flop.
Choose **Practice a similar decision**. The same button appears after you answer a **Big pots** exercise.
The button only appears when the library has a question on that street with the same decision type.
For example, a decision facing a bet always leads to another decision facing a wager.

The lookup uses the street, seat, hand type, pot and call cost at that moment.
It excludes your actual move, later cards, the opponent's cards and the result.
It first tries to stay on the same side of 20 BB after a call.
Then it prefers the same hand type, seat, call price and pot size, in that order.
When several questions match equally well, your browser prefers one without a recorded answer.
Choose **Try another close match** after the grade to try another unanswered example when available.
The comparison shows where the new question differs. Only the new question gets a solver grade.
**Next drill** keeps the street and decision type. **Clear filters** restores the full library.

### Compare the two river calls

All 32 river call questions in this local solver library face a pot-sized bet.
The required share is one third. The original wager can be much smaller or larger.
After answering a related river call, select **Compare the two river calls**.
Move **Example share** to see how a change in price can change the better decision.

For example, the first **Big pots** hand costs 1 BB to call. The final pot would contain 33.06 BB.
At a 25% share, calling earns 7.265 BB more than folding. The app shows 7.27 BB.
A 17.5 BB call into 35 BB needs 33.33% to break even.
At the same 25% share, folding earns 4.375 BB more. The app shows 4.38 BB.

The comparison excludes raises. It holds the example share constant to isolate the price.
The two hands can have different chances of winning. Moving the slider leaves your score unchanged.


### Final calls versus folding

Open **Progress** and look under **Recent hands**. Choose **Final calls versus folding**.
You need at least one verified showdown where your call ended the betting.
This can happen on the river or when you call an earlier all-in.

The first row shows the total hand results. The second shows the results if you folded instead.
For example, suppose you already paid 300 chips. You call another 200 and lose.
You lost 500 chips on the hand. Folding would have lost 300. The call cost an extra 200.
A split pot would have recovered the 300 chips you already paid.

The groups use the call cost divided by the pot after calling.
They split at exactly 20% and one third. The app compares whole chips before rounding.
Select a group. Choose a call to see the chip amounts in the hand review.

The filters apply to the closing decision. A flop call with later betting cannot count as a closing river call.
The app excludes missing cards, incomplete histories and inconsistent results.
A loss filter will show only losing calls. These selected results cannot measure your strategy's average value.


### Sources for all-in comparisons

[PokerKit's analysis guide](https://pokerkit.readthedocs.io/en/stable/analysis.html) describes how to specify the known player cards and shared cards for equity estimates.
[Equity realization](https://blog.gtowizard.com/equity-realization/) explains what the expected pot share means when no more betting remains.
These references supply definitions. Riverlab uses its own browser hand rankings and counts every possible finish from the selected street.
The independent check uses PokerKit to score each complete board. No external hand records enter the review.


### Which cards could change the result?

In **Progress**, open **All endings**. Choose **All-in before river**.
Select a hand. The review opens **All-in &middot; Which cards could change the result?** automatically.
This filter includes either player making the final call. The hand list shows when betting stopped.
If the betting ended before the flop, the first comparison uses the actual flop.
If it ended on the turn, the comparison uses the actual turn.

Both players' cards stay fixed. On the flop, 45 cards remain unknown.
The app counts all 990 possible pairs of later cards. Each pair counts once.
On the turn, it counts all 44 possible rivers. Wins count in full. Ties count as half.
Select **See all 44 rivers** to check which cards win, split or lose the pot.
Choose one river to compare the best five cards for each player.
The app labels your choice as an example unless both the turn and river match the original hand.

For an all-in before the turn, select a different **Turn card**.
Choose **Restore turn** to see the original result.
The comparison runs inside the browser and leaves your saved hand unchanged.
It cannot tell you what to do against an unknown opponent hand.


### Actual and average all-in results

The [all-in review](#which-cards-could-change-the-result) compares the actual hand result with the average across all possible finishes.
The app starts from the flop for preflop all-ins. It keeps the original turn for turn all-ins.
It multiplies the number of wins minus losses by 200 BB. Then it divides by the number of possible finishes.
A split returns both players' chips. Its net result is zero.
Select **Restore turn** to see these figures after testing another card.

The comparison follows the [historical card check](LARGE_POTS.md#plan-for-the-all-in-card-check).
It cannot assign a value to a decision against unknown hands. It leaves results and grades unchanged.


### Was the all-in call worth its price against this hand?

Open a saved hand where you called an all-in on the flop or turn.
Expand **All-in**. Find **Your flop call versus folding** or **Your turn call versus folding**.

Riverlab checks 990 possible finishes from the flop or 44 from the turn.
It multiplies your share by the final pot and subtracts the extra call cost.
For example, nine wins and two splits give you 10 shares out of 44.
In a 40,000-chip pot, the average payout is 9,090.91 chips.
If calling costs 19,900 chips, folding averages 10,809.09 chips more against those exact cards.
You could still win the actual hand.

The comparison needs both revealed hands and the board when you called.
Riverlab skips preflop calls because its count starts on the flop.
It also hides this comparison while you try another turn.


### Count winning rivers

In **Practice**, select **Count winning rivers**. These eight examples use two known hands and four shared cards.
Enter the number of river cards that give Hand A a win. Enter the split count separately.
Both numbers must be whole. They cannot add up to more than 44.

Select **Check answer** for the exact counts and an explanation.
Open **See all 44 rivers** to try any card and inspect both five-card hands.
Choose **Retry missed** at the end to practice only incorrect answers.
The exercise leaves your solver question, scores and review dates unchanged.


### Practice with your own all-ins

In **Progress**, choose **All-in before river**. Select **Count winning rivers**.
Hand A holds your cards. Try to count the winning and tying cards from the turn.
You can filter for losses first. The quiz leaves out the final card and the recorded result.
It combines repeated positions with identical hands and the same four board cards.
The answer lists the hand types that won and how many river cards made each one.


### River bet versus checking

In **Progress**, open a hand where your opponent checked the river and you bet.
Select **River bet versus checking**. Checking there would have ended the hand.
The comparison includes any later raises and calls. Both results include your earlier contributions.

At showdown, the app compares the two results with the same cards.
For example, you bet 300 chips into 600 chips. Your opponent calls. You win.
Your hand result was +600 chips. Checking would have earned +300. The bet added 300 chips on that deal.

After a fold, the other player's cards stay hidden.
The app lists only possible checking results based on the visible cards.
It cannot estimate the chance of each result from that hand alone.
See [River value and raises](LARGE_POTS.md#river-value-and-raises) to try different rates in practice.


### Compare river bets across saved hands

In **Progress**, expand **River bets versus checking** under **Recent hands**.
The app separates calls, showdowns after raises and folded hands.
Each row shows your cards, the opening bet and the pot before betting.
The hand number uses the original saved order. Hand 1 is the newest.

The totals include verified showdowns only. Folded hands show the actual hand result separately.
Winning bets that made your opponent fold can make the showdown sample misleading.
Do not use these totals to choose a betting frequency.

Filter by minimum pot or result. Select a bet to open the comparison.
Wager and response filters apply to a raise you faced after your bet.


### Test a river bet in your own hand

Open a finished river hand where your opponent checked first.
Select **What if checking can win?** in the review.
The example uses your actual opening bet. If you checked, it uses half the pot or your remaining chips, whichever is less.
An all-in disables raises. Otherwise, the example assumes you fold to any raise.

The controls use the [same calculation as Big pots](LARGE_POTS.md#river-value-and-raises).
They use example rates. They ignore your opponent's actual reply and private cards.
Changing the rates leaves your hand, practice settings and recorded results unchanged.


### Find an example by result

Open **Which hands could beat yours?** in a completed river review.
Select **Try an opponent hand**. Open **Result and hand type**.
Choose a result from your perspective and a hand type for your opponent.
For example, **You lose** with **One pair** finds pairs that beat your hand.

Use **Next** or **Back** to inspect other examples in that group.
Change either example card to return to manual selection.
**Reset cards** clears both cards. Neither action changes your range weights.
The browser verifies all 990 possible hands against the local report before showing the counts.
These examples use only your two cards and the board. They do not identify the opponent's actual cards.


### Source for individual river hands

The [PokerCruncher hand range tutorial](https://www.pokercruncher.com/ipPokerCruncherTutorial.html) describes how to select specific combinations and weight them.
Riverlab can use the same general principle in a separate comparison of possible two-card hands.
Use only the two visible player cards and five board cards. Count each opponent holding once, regardless of card order.
Multiply each outcome by its relative weight. A tie counts as half a win.
For a final call, multiply the weighted share by the final pot and subtract the call cost.
This uses the [existing pot odds calculation](LARGE_POTS.md#river-call-calculator).
No external hands, software or training data enter the app.


### Compare selected hands

Open **Try an opponent hand** after a river review.
Choose a possible hand. Select **Add to list**. Repeat with a second hand.
Look under **Compare selected hands**. The list counts each pair of cards once.
Switching card order does not add another copy.

Change **Weight** to test a different estimate. For example, one win and one loss give a 50% share at equal weights.
Reduce the winning case to 25%. Your estimated share drops to 20%.
A final call also shows the average chip difference between calling and folding.
**Reset cards** leaves the list intact. **Clear list** removes all entries.
The list stays in this review. It does not change the category weights, scores or model.


### Source for a call sensitivity check

[The Art of Bluff Catching](https://blog.gtowizard.com/the-art-of-bluff-catching-2/) describes the balance between gains against weaker hands and losses against stronger hands.
A hand you beat need not be a bluff. The comparison can use the showdown result without guessing intent.
Keep the price and existing assumptions fixed. Add distinct possible holdings one at a time at 100% weight.
An extra win adds the current pot to the sum of calling returns. An extra loss subtracts the call cost.
A tie adds half the final pot minus the price of calling.
The first point where the sum reaches or crosses zero tells you how many additions could change the comparison.


### What could change the call?

When a river review includes a call price, expand **What could change the call?**
The estimate uses the smallest number of new hands at 100% weight that could reach or cross break-even.
If the list favors calling, it looks for hands that beat yours.
If the list favors folding, it looks for hands you beat.
The result explains when too few possible hands remain.

Select **Show one example** to inspect a qualifying hand. The list stays unchanged until you select **Add to list**.
This tests your assumptions. It cannot tell how often the opponent would play that hand.


### Compare your range with the solver

Answer a river solver question. Open **Which hands could beat yours?**
Use **Try a smaller range** or **Compare selected hands**.
You can compare your estimated share with the solver's estimate if a call or check ends the hand.
For example, a 40% share is 10 percentage points above a 30% solver estimate.

The solver uses the possible opponent hands in the original solution.
Your selection and weights affect only your own comparison. They do not change your grade.
When checking leaves another player to act, the app cannot infer a showdown share from that check.
Saved hands and **Big pots** simulations have no solver reference for this comparison.


### Replay a specific decision

Open **Review hand** after a game. You can also open a saved hand under **Progress**.
Select **Replay from move** under a decision. The replay starts just before that action.
Only the cards available at that point appear on the table. The other hand remains hidden until showdown.

Use **Back** or **Next move**. Use **Restart** to see the blinds.
Select **Return to review** to restore the same decision, open comparisons and example amounts.
Closing the entire dialog ends the review and discards temporary examples.


### Source for card removal

[Understanding Blockers in Poker](https://blog.gtowizard.com/understanding-blockers-in-poker/) explains how your cards remove possible opponent hands.
Earlier bets affect which hands reach the river. The exercise below only counts card combinations.
Riverlab uses its own hand evaluator and local examples.


### Which hands do your cards block?

Open **Which hands could beat yours?** in a river review.
Choose **Which hands do your cards block?** Both cards start selected.
Clear one card to see the effect of the other card alone.

- **Board** shows 1,081 possible opponent hands from the 47 cards outside the board.
- **Out** counts hands that contain at least one selected card.
- **Left** counts the rest. Each row uses the best five-card hand.

One selected card removes 46 combinations. Two selected cards remove 91 because one combination contains both cards.
Only the view with both cards selected describes the actual 990 possible hands.
For example, on Kh 8h 2h Jd 6s, holding Ah 3d removes nine of 45 possible flushes.
The switches do not affect range weights, examples or your grade.


Choose **Inspect a removed hand** under the table.
The list groups all removed hands by their best five cards on this board.
Select an example to see the unavailable cards and the best five.
The app keeps the example if you change the selection and that example still appears under **Out**.
Use **Try an opponent hand** instead to test legal hands.


### Source for preflop frequencies

[Zinkevich and colleagues, Regret Minimization in Games with Incomplete Information, page 3](https://poker.cs.ualberta.ca/publications/NIPS07-cfr.pdf#page=3)
separates each player's part of the probability of reaching a decision.
Riverlab can calculate the selected player's part from the earlier actions in its local Preflop Lab charts.


### Read earlier preflop moves

Open **Ranges**. Choose a sequence of raises. Select a starting hand.
**Earlier moves** shows each player's moves before this decision.
The percentages apply to earlier moves by the selected seat with the selected hand.
When that player raised twice, Riverlab multiplies the original frequencies before rounding.

For example, choose the raise to 42.35 BB after three earlier raises. Select 72o.
The small blind's chart shows about 50% calls here.
But with 72o, the small blind takes both earlier raises less than 0.001% of the time.
Riverlab marks a path as rare below 1%. This display rule never changes a strategy.

This calculation excludes the chance of receiving the hand and all opponent choices.
It cannot predict how often the players reach this decision in a match.


### Source for keyboard controls

The [W3C grid pattern](https://www.w3.org/WAI/ARIA/apg/patterns/grid/) describes one Tab stop and arrow keys for two-dimensional controls.
The preflop chart follows its data grid convention. Focus stops at each edge.


### Move around the starting hands

Press Tab from the preflop action list. Use the arrow keys to select a hand.
Home and End move to the first and last hands in a row.
Ctrl+Home selects AA. Ctrl+End selects 22. Shift+Tab returns to the action list.
Only the selected hand uses a Tab stop. The hand details update without reloading the grid.


### Compare your preflop action

Open a completed hand in **Progress**. Find your preflop move.
Expand **versus the whole range** to see your starting hand next to all hands for that seat.
Both columns use the same Preflop Lab decision. The frequencies describe the chart, not a probability of winning.

The table marks **Your move** only for an exact match.
For example, the opening chart contains a raise to 250 chips. A raise to 317 chips falls outside the chart.
If any earlier move leaves the chart, the app omits this comparison for the later decision.
The table uses your own cards only, including after a fold.


### Practice a preflop line

Open **Ranges**. Select a preflop sequence. Choose **Practice this line**.
Each question asks which move the local Preflop Lab chart uses most often for that starting hand.
The exercise tests your memory. A less frequent move can still be part of the chart's strategy.
The chart does not give an expected chip value for these decisions.

Each round includes eight different starting hands from the selected chart.
The app draws from each available answer type before it draws another hand from the same type.
That changes the mix of questions. The results cannot estimate how often you should fold, call or raise in a match.

The app skips hands when this player's earlier moves occur together less than 1% of the time.
It also skips hands when the two highest frequencies differ by less than one percentage point.
These filters keep rare paths and near ties out of the exercise.

After each choice, check all action frequencies. Select **Retry missed** at the end to review only your misses.
The quiz keeps the score in memory until you close it. It never changes the solver review queue.


### Practice the same starting hand

Choose a starting hand on the grid. Select **Practice AKs on 9 lines**, for example.
The quiz keeps that starting hand and changes the earlier raises and your seat.
It includes each eligible sequence once. The same filters apply as in **Practice this line**.
The current library offers 920 eligible decisions across 169 starting hands.

After a question about calling an all-in, the app shows the break-even pot share.
For example, if you already paid 19.25 BB, calling a shove to 200 BB costs 180.75 BB.
Your share must average 180.75 / 400 = 45.1875% to break even.
The call frequency for your hand answers a separate question about how often the chart calls.
See [pot odds](LARGE_POTS.md#river-call-calculator) for the calculation.


### Practice saved preflop moves

Open **Progress** and filter **Recent hands**. Choose **Practice saved preflop moves**.
The number counts matching decisions. A single hand can have several decisions.
The exercise uses your original cards, seat and the moves before your turn.
It uses the same eligibility checks as **Practice this line**. It skips unsupported earlier bet sizes.

Choose the most frequent chart move. Your original move appears only after you answer.
An unusual move, such as opening to 317 chips, keeps its exact amount.
The exercise never substitutes a different move for one outside the chart.
It hides the result, future cards and opponent cards, even if the original hand went to showdown.

Wager filters limit practice to the specific decisions that match. Posting the blinds never counts as facing a raise.
Closing the quiz leaves your hand history, scores and review schedule unchanged.


### Compare chip totals

In a postflop solver drill, open **Compare chip totals** under the action buttons.
You can open it before or after answering. The table uses only the visible betting history.
It shows how much you add now, what remains in your stack and the resulting pot.
For a bet or raise, the table assumes the opponent calls. A fold returns the unmatched chips to the opponent.

For example, you bet 165 chips into 500. The opponent raises to 412.50.
The pot now contains 1,077.50. Calling costs 247.50 more. That makes the pot 1,325.
Folding returns 247.50 to the opponent. The matched pot is 830.
The table never changes the grade or submits a move.


### Call or fold on the turn

Open **Practice**. Select **Call or fold on the turn** under **Read the board**.
You play Hand A. You see both hands for this exercise. Hand B has moved all-in.
Choose **Call**, **Fold** or **Equal**. Compare the average result across all 44 possible rivers.

For example, 11 winning rivers and no splits give Hand A 25% of the final pot.
If calling costs 10,000 chips and the final pot contains 40,000, both moves pay the same on average.
A different price can change your answer with the same cards.
Select **Check the calculation** after any answer. Select **See all 44 rivers** to inspect each possible outcome.
After all ten examples, you can retry your misses. The quiz leaves your current solver drill and scores unchanged.


### Practice saved all-in calls

Open **Progress**. Under **Recent hands**, select **All-in before river**.
Select **Practice saved all-in calls**. This button appears when you called an all-in on the flop or turn.
Wager filters must match that call. Matching cards and prices count once.

You can see both hands. The exercise hides the later board and the original result.
Choose **Call**, **Fold** or **Equal** using the exact price and both hands.
On the flop, Riverlab checks all 990 possible pairs of remaining board cards.
Choose any of 45 turns after answering. Then inspect any of 44 rivers.
The turn selector starts empty. Riverlab never marks the original turn or river in the quiz.


### Compare both seats on the river

In **Progress**, open a hand where a river call led to a showdown.
Open **Compare both seats**. Select an earlier call or fold to stop the betting at that point.
If the big blind checked first, you can also see the result of checking behind.
The table shows total river payments, returned chips, pot payouts and both final stacks.
Each raise uses its recorded size. Earlier contributions stay in the matched pot after a fold.

The app skips this comparison for folded hands, missing cards and inconsistent results.
In **Big pots**, all simulated cards are available after an answer.
See [Compare both seats](LARGE_POTS.md#compare-both-seats) for an example.


### Filter by the share needed to call

Open **Progress** and find **Recent hands**. Open **Any share**.
Choose **Under 20%**, **20% to < 1/3** or **1/3 or more**.
Divide the call amount by the pot after calling. This is the break-even share if betting stops.
For example, a 600-chip call into 2,400 chips needs exactly 20%. It falls in the middle group.
See [the human sample comparison](OPPONENTS.md#compare-a-wager-with-the-price-of-a-call) for examples using the same starting pot.
All filters for a wager apply to the same decision, including the amount, street and your response.
**Replay hands** and **Practice call prices** use those decisions. **Clear filters** restores the full list.

### Find large pots you declined

Leave **All pots** selected. Under **Pot if called**, choose **50+ BB on call**.
Select **I folded**. The list includes folds that left a smaller final pot.

Suppose each player paid 10 BB before the river. Your opponent bets 20 BB and you fold.
You lose 10 BB. The opponent gets the uncalled 20 BB back.

| Filter | Amount in this hand | Example selection | Does this hand qualify? |
| --- | ---: | --- | --- |
| All pots | 20 BB matched | **50+ BB** | No |
| Any call price | 20 BB to call | **Call 20+ BB** | Yes |
| Pot if called | 20 + 20 + 20 = 60 BB | **50+ BB on call** | Yes |

Riverlab applies all selected filters together. Clear **50+ BB** to include this fold.
The [Pot if called calculation](../web/app.js) adds the call amount to the pot at the decision.
It leaves out later bets. The net chip count always uses the actual result.

### How much did the last cards change?

Open **Progress**. Expand **Final calls versus folding**. Choose **How much did the last cards change?**
You need at least one verified flop or turn all-in call. Only your own matching calls count.

The [all-in comparison](#sources-for-all-in-comparisons) keeps both hands and the board at each decision.
Each actual amount compares your call with folding. Each average compares the same actions across all remaining boards.
The app adds one average per call. A flop call has 990 possible finishes. A turn call has 44.
Each call counts equally. The app subtracts the total of averages from the actual total before rounding.
For example, two winning calls can gain 402 BB versus folding while averaging a combined loss of 107.90 BB.

Choose one call to inspect its cards. Closing the panel stops unfinished calculations.
Changing a filter starts a new selection. The comparison does not affect recorded results or grades.
Filtering by outcome selects the wins or losses you saw. It cannot estimate how often you should call.

### How did each card change the result?

Open an all-in hand. Expand **How did each card change the result?**
The amounts measure net chips from the start of the hand in big blinds.
The turn changes the average result across the remaining boards. The river changes that average to the actual result.
For example, the turn can reduce the average by 108.28 BB. The river can then add 309.09 BB.
The total change is 200.81 BB. The app rounds the amounts only for display.

For a turn all-in, only the river remains. For a preflop all-in, the comparison starts at the actual flop.
An example turn never uses the original river. Choose **Restore turn** to see the original changes.

### Compare all 45 turns

Open a hand where both players went all-in before the turn.
Choose **Compare all 45 turns**. The groups run from highest to lowest change in average net result.
Each group shows your pot share across 44 rivers and the change from the flop average.
The app groups equal results before rounding. A guaranteed winning hand has one unchanged group.
Choose a turn card to inspect the possible rivers. Choose **Restore turn** to return to the hand.

### Call or fold on the flop

Open **Practice**. Choose **Call or fold on the flop** under **Read the board**.
Ten questions show both hands and the three flop cards. You do not need saved hands.
Choose **Call**, **Fold** or **Equal**. The app checks all 990 possible turn and river pairs.
A win pays the pot. A split pays half. Compare the average payout with the call amount.
**Equal** means the two actions pay exactly the same amount before rounding.

After answering, choose **Compare all 45 turns**. Choose a turn to inspect the 44 possible rivers.
The quiz repeats one board at a different price. Your cards stay the same, but the best choice changes.
**Retry missed** repeats only missed examples. Your solver score and unfinished drill stay intact.

These examples use [the all-in calculation](#sources-for-all-in-comparisons) with local cards and equal 200 BB stacks.
Each price leaves enough chips for a legal opening raise and call before the flop.
The independent browser check uses PokerKit to compare all 990 finishes for each distinct board and pair of hands.

### When does the price change the answer?

After an all-in price exercise, open **When does the price change the answer?**
This option also appears in reviews of your saved flop and turn all-in calls.
Move **Example call in chips**. The cards and final pot stay fixed.
The buttons show the highest profitable call, the exact break-even price and the lowest losing call when available.
Use the arrow keys to test one more chip or one less chip.
Select **Original price** to go back. Changing the price never changes your answer.

In the first flop exercise, the average payout is 13,696.97 chips after rounding.
Calling at 13,696 earns 0.97 chips more on average. At 13,697, folding earns 0.03 chips more.
The calculator compares exact counts and whole chips. It does not rebuild the earlier betting for each price.

### First large wager faced

Open **Progress**. Find **First large wager faced** under **Recent hands**.
Each complete hand counts once. The app starts on the flop.
It looks for the first wager where calling would make the pot at least 20 BB.
Choose a higher minimum under **Pot if called** to move that point.
The other filters must match this first decision. A later matching decision cannot replace it.

The app compares each final result with folding immediately. Folding costs only the chips already in the pot.
For example, suppose you paid 9 BB before calling 6 BB. You later folded after paying another 10 BB.
The recorded loss was 25 BB. Folding earlier would have lost 9 BB. The difference was -16 BB.
That difference includes later decisions. It cannot tell you whether the first call was a mistake.

Choose **Replay these decisions** to stop before each response. Open a street to replay one hand.
See the [same calculation on recorded bot matches](LARGE_POTS.md#what-if-riverlab-folded-at-the-first-large-postflop-price).

Choose **Practice these prices** inside **First large wager faced** to try one price per hand.
Only cards already visible at that decision appear. Submit your estimate to reveal the original move.
**Retry missed** keeps the same first wager. The main **Practice call prices** quiz still includes all matching wagers.

### Where losses grew

In **First large wager faced**, expand **Where losses grew**.
This list only includes hands that cost more than folding at that point.
The first call price and the extra amount of a raise appear separately.
**Paid later** includes every additional payment, even another raise on the same street.

In the example above, the first call cost 6 BB and the later bet cost 10 BB.
Together they account for the extra 16 BB. The earlier 9 BB stays outside this total.
Open a hand to see each payment. Select one to replay the decision before you paid it.
These amounts describe losses. They cannot show the average value of the move.

### Facing another wager

Open **First large wager faced**. Expand **Facing another wager**.
The hand filters select the first decision. The next wager can occur on the same street or a later street.
Only hands with a second decision facing a wager count here. A third wager cannot replace the second one.

For example, you call 600 on the flop. You bet 1,000 on the turn. Your opponent raises to 3,000.
You have paid another 1,600 since facing the first wager. The next call costs 2,000.
The comparison uses the chips you would keep by folding to the turn raise.
If you actually folded then, the difference is zero.

Choose **Find the next call amount and price** to practice only those second decisions.
Select a hand to replay the second decision with later cards hidden.

### Try a different move in a replay

Start a replay from a saved hand. At your turn, open **Try a different move**.
Choose an example move. Select **Custom amount** to type a total for the current street.
The app shows your extra payment and the chips left before any payout.
For a raise, compare the opponent's cost to call, the pot after calling and your stack if they fold.

Choose **Show recorded move** to check what you actually did.
The replay keeps later cards hidden. **Next move** continues the original hand.
The exercise checks chip accounting only. It does not predict a response or change the score.

### Browse a long hand list

Open **Progress**. **Recent hands** shows ten matching records per page.
Use **Previous** and **Next** or choose a group of ten at either end of the list.
Choose **All** to view every match. The browser keeps up to 100 saved hands.
Filters and sorting return you to the first page. Opening a hand keeps your place.
Totals, replays and exercises always use the full filtered list.

Use **Hands**, **Practice** or **Reviews** to go directly to that section.
**Mistakes** and **Report** appear when you have those results.
Select **Back to top** to return to the shortcuts.

### Review hands by seat and preflop raises

Open **Progress**. Select your seat under **Both seats**.
Use **Preflop raises** to count increases above the big blind before the flop.
An all-in that increases the price counts as a raise. An all-in call adds no raise.
**No raise** includes hands where the small blind folded immediately.
The raise filter skips records without a complete betting history.

For example, select **Small blind** and **Two (3-bet)**.
Set **Pot if called** to **20+ BB on call**.
Open **First large wager faced** to practice only the first qualifying postflop price per hand.
Choose **Clear filters** to see both seats again.

## Practice on small screens

On short landscape screens, select **Filters** above the table to change the question pool.
Select **Filters** again to hide the settings and the pot note.
The number in parentheses shows how many filters you applied.
Rotate to portrait to display the settings again. Riverlab keeps the selected values.

Run `python scripts/check_drill_layout.py` to test 20 Play positions and 192 Practice questions at 40 window sizes.
The check uses the default filters. It also tests a 20 BB filter across a screen rotation.
The script checks card locations, size controls and move buttons without answering questions.
Add `--play-only` to check only the live table layouts.

## Which next cards improve my hand?

After a flop or turn answer, expand **Which turn cards improve my hand?** or **Which river cards improve my hand?**
The browser compares your [best five](#compare-the-best-five) with each possible next card.
It uses only your cards and the board.

- **Higher hand type** includes changes such as one pair to two pair.
- **Stronger within this type** includes a higher pair or a better kicker.
- **Same value** means the value of your best five stays the same.

Choose a hand type and select a card. The panel shows the new best five and the rank that changed.
Use the arrow keys to change cards. Home and End select the first and last card in that group.

After the flop, 47 cards remain unseen. After the turn, 46 remain unseen.
These counts include cards the opponent might hold. A card that improves your hand can also improve theirs.
The counts cannot tell you the chance of winning. The solver grade stays the same.

You can open the same panel during a saved hand replay. Stop on the flop or turn.
The list includes all unseen cards, even if the recorded hand ended before the river.
It cannot identify the next card in the recording or the opponent's cards.
Use **Next move** or **Deal card** to continue the original hand.

### Compare the same opponent hands

Use the same [five-card ranking rules](#compare-the-best-five) before and after a possible card.
Exclude your cards, the visible board and the selected card from both opponent lists.
After choosing a turn card, 46 cards remain for the opponent. They form 1,035 different pairs.
After choosing a river card, 45 remain. They form 990 pairs.

Compare each identical pair at both points. Count whether you are ahead, tied or behind.
On the flop or turn this describes current hand strength only. The remaining board can still change the result.
Opponent actions can make some hands more likely than others. The count gives each possible pair equal weight.

Select a card. Then open **Compare opponent hands**.
Read the **Before** and **After** columns from your seat.
Select **Ahead to behind** to see examples where the card puts the opponent ahead.
The menu only lists changes that occur on that board.
The two arrows show other examples in the selected group.
Each example uses one possible opponent hand. The app never identifies a hidden hand from the replay.

Choose **Before** to compare both sets of five cards without the selected card.
Choose **With** and the card name to compare them again with it.
When both players have the same hand type, an underline marks the deciding rank.
A lead before the river can change on a later card.

### Compare your pot share

Open **Compare your pot share** below the two sets of five cards.
The bars show the average part of the pot you get against the example hand if nobody bets again.
A win earns the whole pot. A tie earns half. A loss earns nothing.

The browser uses the [all-in comparison](#sources-for-all-in-comparisons) for both players' visible example cards.
**Before** includes every possible finish, even those with the card you selected.
**With** fixes your selected card as the next card.

- From the flop, 45 unseen cards give 990 pairs of final cards. A fixed turn leaves 44 possible rivers.
- From the turn, 44 possible rivers remain. A fixed river gives one result.

The arrows change the example hand and both bars. The best-five buttons only change the ranks on display.
This example cannot tell you how often an opponent has these cards. It does not change your score.

### Choose opponent cards

Open **Choose opponent cards** under the example. Select the first card. Then select the second.
Each menu leaves out your cards, the visible board and the selected next card.
It disables the card in the other menu. The order stays as you entered it.
The app finds your example and selects its matching group. The best five and open pot shares update together.
The arrows and group menu still let you browse other pairs.

### Check each possible river against the example

Open **See all 44 rivers** below the pot shares.
On a flop question, the app keeps your selected turn.
On a turn question, it keeps the visible turn and shows all alternatives for the river.
Both lists exclude the four example hole cards and the four board cards.

Choose a river in the win, split or loss group. Compare the final board and both sets of five cards.
This example leaves the original **With** comparison and any saved replay unchanged.
Changing either opponent card clears the example and builds a new list.

### Compare all 45 turns against one example

After a flop answer or during a flop replay, open **Compare your pot share**.
Select **Compare all 45 turns**. The best turns for your share come first.
Each group compares its average share across 44 possible rivers with your original flop share.

Choose a turn in this list to keep both players' cards.
The hand type, comparison group, best five and shares change together.
The selected turn replaces the earlier example. The new list of rivers excludes this turn.
The main card list above still lets you start a different example.

### Separate same-street raises from later wagers

Open **Progress**, **First large wager faced**, then **Facing another wager**.
Use **When did you face it?** to choose **Same street** or **Later street**.
The first option includes a raise back at you before the next board card.
The second option includes a wager after one or more new board cards.

The totals, call-price questions and hand list follow this selection.
**Any street** restores both groups. The first decision and its totals stay unchanged.
Only the second decision counts here, even if you faced a third wager.
See [the same comparison for recorded matches](LARGE_POTS.md#was-folding-at-the-next-wager-better).

### Replay both decisions in one hand

In **Facing another wager**, choose **Replay both decisions** for all hands in the timing group.
Each replay starts at the first large wager. Choose **Second wager** to visit the next price.
The second stop shows how many chips you added since the first stop.
Choose **First wager** to return. **Next move** still advances one recorded action.

Choose an individual hand instead to start at its second wager.
After a later action, use **Second wager** to return to the second stop.
The price quiz still asks about the second wager only.

### Compare the two fold results

Finish a replay from **Facing another wager**.
The result screen shows both decisions in chips. Each call price assumes no more bets.
**Actual vs fold** compares the final result with the chips you would have lost by folding at that decision.

For example, you paid 250 before the first decision, then raised by adding 1,500.
At the second decision you called all-in. The board split the pot. Your result was zero.
Folding first would have lost 250. Folding second would have lost 1,750.
You saved 1,750 against folding second and 250 against folding first.
The 1,500 you had already added explains the difference. Do not add the two comparisons together.

### Validate first and second wagers

Run `.venv/Scripts/python -m pytest tests/test_followup_decisions.py -q`.
The test uses seed 202612292114 and 64 new validation deals in both seats.
It branches the [local hand engine](../engine/hand.py) at every postflop price and folds.
It compares the browser's results with those 140 separate fold results.
It also adds the actual payments between both stops from the recorded moves.

The test covers all five pot thresholds, one-chip differences, response filters and street filters.
At 20 BB, 85 views reached a first price. Of those, 29 reached a second and four reached a third.
At 400 BB, 43 views reached the first price. None could reach another.
These are checks of replay logic. They do not measure playing strength.

### Compare gains and losses after continuing

Open **First large wager faced**. Choose **Gains and losses after continuing**.
The table groups hands by your first response. Each amount compares your result with folding immediately.
A split pot can be a gain because you recover chips already in the pot.
Losses are negative. The two net amounts add up to the difference for all selected hands.
A fold contributes zero. An empty group shows a dash.

Choose **Replay calls** or **Replay raises** to review each group from the first decision.
The two groups can have different hands and prices. Their totals cannot predict how switching moves would work.
See [the comparison on archived matches](LARGE_POTS.md#where-did-the-additional-losses-occur).

### Source for saved wager sizes

Use the [existing price groups](OPPONENTS.md#observed-human-play) from [learning.opponents.context](../learning/opponents.py).
Apply them to public bets in saved hands after the flop. Count decisions before rounding any percentages.
Subtract the unmatched amount from the current pot. Compare the call amount with that smaller pot.
A raise therefore counts only the amount still due. The original bet has already been matched.
Use only the local action records for counts. The published human responses and fitted estimates stay separate.

### Compare replies by wager size

Under **Progress**, expand **How often did each player fold, call or raise?**
Choose whose replies to count. The first view shows the opponent facing your bets and raises.
The other view shows you facing theirs. Riverlab checks all saved hands independently of the **Recent hands** filters.
It skips records with incomplete betting histories or inconsistent endings.

Each row groups [prices relative to the pot](#source-for-saved-wager-sizes).
For example, you bet 500 into 1,000. Your opponent raises to 1,500.
The first reply was a raise against a half-pot bet. Your next decision costs 1,000 against 2,000.
Both decisions belong in the first group. The two views show them separately.

One hand can include several replies. The percentage uses the number of replies in that row.
The table cannot tell you how an opponent would respond on different hands. It does not change the bot.

### Focus on a particular wager

Inside the replies table, select **Street**, **Wager faced** and **Pot if called**.
These settings apply to each decision. Switching players keeps the settings.
For example, choose **Flop**, **Raise** and **50+ BB**.
A fold that left a pot of 35 BB still qualifies if calling would have made 95 BB.

**Opening bet** and **Raise** describe the action. Either can commit all remaining chips.
**All-in** includes both actions. **Below all-in** excludes both types of all-in.
The 400 BB setting selects only all-ins because each player starts with 200 BB.

### Replay replies of one size

Select a size in the replies table. Select **All sizes** to include every matching wager.
Select a nonzero count in **Fold**, **Call** or **Raise** to review just that reply.
For example, select the **Call** count in **Over 100%** to review calls against bets larger than the pot.
Select the **Raise** count in **All sizes** to review every raise that matches your filters.
Empty cells and amounts marked **N/A** do not start a replay.

The replay starts before the response. It shows the amount to call divided by the pot before the unmatched chips.
This size differs from the share needed to call, which divides by the pot after calling.
The replay shows both numbers. The break-even share assumes no later bets.
The browser groups matching decisions from the same hand together.

Use **Next match** or **Previous match** to visit them.
**Next move** shows the recorded response. **Skip hand** advances to the next hand.
An opponent reply never exposes the opponent's cards before a valid showdown.

### Source for the single-hand check

The [scikit-learn guide to leaving out one group](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.LeaveOneGroupOut.html)
explains how to keep related rows together when setting one group aside.
Here each group contains every selected decision from the same saved hand.
Remove one whole group in memory. Recalculate the three reply percentages. Repeat for each hand in the selection.
Report the smallest and largest remaining percentages. With fewer than two hands, omit the calculation.
These limits describe the current sample only. They are not confidence intervals or estimates of future outcomes.
No fitting or additional software is necessary.

### Check how much one hand changed the rates

Choose a player and filters that include two or more hands. Expand **How much did one hand change the rates?**
Each button shows the percentage and counts after leaving out one matching hand.
Select a percentage to replay an omitted hand. Several hands can give the same percentage.

For example, suppose three hands have seven replies and three calls.
One hand has three replies and two calls. Leaving it out gives one call in four replies, or 25%.
The complete sample still shows three calls in seven replies, or 42.9%.
The check combines all sizes shown in the table. No hand leaves your saved history.

### Count chances to raise

An opponent who put all their chips in cannot face another raise.
When every wager in a row was all-in, the **Raise** percentage shows **N/A**.
With both types of wager, the table counts every reply.
The note below it also gives the raise rate for decisions where raising was possible.

For example, you raised once and called one all-in. You raised in one of two replies.
You had only one chance to raise, so you took 100% of those chances.
Choose **Replay chances to raise** to see the eligible decisions.
The check that leaves one hand out still uses the table's complete selection.

### Compare check-raises by pot size

1. Open **Progress**. Expand **How often did each player fold, call or raise?**
2. Choose the player under **Whose replies?**
3. Select **Check-raise chance** under **Wager faced**.
4. Select **Under 20 BB** under **Pot if called**. Read the **Raise** column.
5. Switch to **20+ BB**. Select a raise count to replay those moves.

A player checks, faces a bet and still has the option to raise.
Each such decision counts once, including calls and folds. A raise here counts as a check-raise.
The filter excludes a bet that puts the bettor all-in. The responding player can still raise all-in against a smaller bet.
Another raise after that first response does not give the player a second check-raise chance.

Suppose the pot holds 200 chips. You check and the opponent bets 900.
Calling would bring the pot to 2,000 chips. The decision belongs in **20+ BB**, even if you fold.
With an 899-chip bet, the pot after calling would be 1,998 chips. Use **Under 20 BB** for that hand.

### Review your response to a check-raise

Open **Progress** and find **Recent hands**. Select **Facing check-raise** under **Wager faced**.
The opponent checked, you bet and the opponent raised. Replay starts at your reply.
Choose **I called**, **I folded** or **I raised** to isolate one response.
Select **Practice call prices** to calculate the price before seeing your move.

Choose **Check-raise chance** instead to review decisions where you checked first.
Select **I raised** to find your own check-raises. Your raise can put you all-in.
The opponent can then call or fold. Their decision qualifies as **Facing check-raise**.

The two decisions can have different pot sizes. Suppose the pot holds 600 chips.
You check, the opponent bets 300 and you raise to 900.
Your initial call would have made the pot 1,200 chips.
The opponent now owes 600. Calling would make the pot 2,400 chips.
At a 20 BB minimum, only the reply to your raise qualifies.
Use the reply table to switch between players on the same saved hands.

### What happened after your call?

1. Open **Progress**. Choose a saved hand with a flop or turn call.
2. Expand **What happened after your call?** in Hand review.
3. Select the replay button to return to that decision.

The panel requires a checked result and more betting decisions after your call.
It compares your final net result with folding at that point. It separates later matched payments from returned chips.
If the hand reached showdown, it also shows the result if both players had checked every remaining street.
That comparison uses the recorded cards. If either player folded, the opponent's cards stay hidden.

Suppose you already paid 100 chips. You call 400 on the flop. The pot now contains 1,000 chips.
Later you call another 925 and lose at showdown.

| Alternative | Hand result in chips |
|---|---:|
| Fold on the flop | −100 |
| Call and check every remaining street | −500 |
| Play the recorded hand | −1,425 |

The original line cost 1,325 chips more than folding. Later bets accounted for 925 chips of that difference.
Each comparison starts at a separate call. Adding them would count later chips more than once.

### Source for matching repeated drills

The [browser digest reference](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/digest)
describes the standard SHA-256 function. Use it locally to identify the same question and solver answer.
Include the key, visible cards, stacks, pot, actions, public history, seat, street and pot type.
Include solver values and frequencies. Exclude the player's choice, the practice order and optional model estimates.
Store only the identifier and score information for this comparison. Keep the normal score and review schedule independent.

### Compare the same drills

Open **Progress**. Expand **Compare the same drills** under **Practice**.
The app compares your first and latest graded answers on the same repeated questions.
It counts each question once. Questions with one answer stay outside both averages.

The expected value gap measures how far a choice falls below the highest solver value, in big blinds.
A smaller gap is better. The acceptance rule can accept different choices with different gaps.
**Lower gap**, **Same** and **Higher gap** compare each question separately.

Tracking starts with the first graded answer in a version with this feature.
A changed question or solver answer starts a new comparison for that key.
The browser needs its digest function to match answers. Older total scores and review dates remain intact.
Better results on familiar questions cannot establish a win rate against new opponents.

### Compare scheduled reviews

In **Compare the same drills**, select **Latest due review**.
This compares the first tracked answer with the most recent repeat that was due.
An early retry changes **Latest answer** only. A scheduled review can still count after the schedule ends.
Only questions with both scores enter either average.

Choose a street or select **20+ BB** to isolate larger pots.
The size includes your call when facing a bet. These filters leave practice and the schedule unchanged.

### Retry the largest increase

In **Compare the same drills**, choose **Retry largest increase**.
The button picks the largest increase in expected value gap among available questions that match the current filters.
A larger gap can still pass the practice rule. An old question can appear in totals after leaving the library.
Opening a drill does not record an answer. After you answer, the usual grading and review rules apply.

### Read matched scores in the practice report

Choose **Export practice report** in **Progress**.
The optional `pairedPractice` section uses all tracked practice results. Screen filters do not narrow the report.
`tracked` counts questions with a first answer. `all`, `byStreet` and `byPot` report matched questions only.
Each group has comparisons for the latest repeat and the latest due review.

In each comparison, `first` and `latest` include the same questions.
`n` counts questions. `correct` counts accepted answers. `gap` sums their expected value gaps in big blinds.
Divide the sum by the count for the average when the count exceeds zero.
The matched summary excludes saved hand data, exercise identifiers and question signatures.

### When an old mistake no longer matches

After a valid answer, Riverlab checks whether the previous mistake still matches the current question and solution.
For older records without a signature, it checks the cards, action, solver gap and review rule.
If the check fails, the app hides the old comparison and omits that mistake from the ranked list and report.
The review date still follows the usual rules. A new mistake replaces the old one.

### See how the bot chose a move

Open **Hand review** after both players show their cards.
Find an opponent move. **Played** marks the move in the saved strategy.
Open **How the bot chose** to see its cards and its best five at that moment.
The percentages show how often the bot selects each move. They do not give the chance of winning.

For a mix with several moves, enter an example draw from 0 up to, but excluding, 1.
Read the percentages from top to bottom. Add them until the total exceeds the draw as a percentage.
For example, a strategy checks 75% of the time and bets 25%.
A draw of 0.74 selects Check. A draw of 0.75 selects Bet.
If the saved total falls slightly short of 100%, the bot assigns any remainder to the most frequent move.

**New draw** tries another example. The game does not record the original draw.
Examples leave your hand and practice scores unchanged.
Riverlab skips this explanation after a fold or when it cannot verify the move and its strategy.

A call of one chip into 39,999 needs 0.0025% of the final pot to break even.
Hand reviews show four decimal places for small prices and prices that would round up to 20%.


### Find a less likely bot move

Open **Progress**. Under **Recent hands**, change **Any bot move**.

1. **Mixed strategy** finds decisions where the bot gave at least two moves a positive chance.
2. **Less likely move** finds a played move with a lower chance than the most frequent option.
3. **Under 5% chance** uses the original probability before rounding. Exactly 5% does not qualify.

Choose **Losses** and **100+ BB** to focus on large pots you lost.
The list shows the first matching bot move in each hand. Open a hand to see its strategy.
Only verified showdowns with a matching move and a usable strategy qualify. A rare move can still be correct.

With a wager filter, the bot move must be the bet or raise that you faced.
For example, a rare preflop call cannot qualify a later all-in on the flop.
Without a wager filter, the response counts cover all wagers in the selected hands.


### Check an older saved strategy

Riverlab compares the saved moves with the chip history before showing a move frequency.
It hides a strategy with illegal moves, invalid probabilities or a bot choice with zero chance.
You can still replay a valid chip history. Riverlab leaves the original record unchanged.
A human can choose a move outside the reference strategy.

Some older reviews rounded very rare moves to 0% and very common moves to 100%.
With a verified strategy, Riverlab now uses the saved probability to display the frequency in the explanation.


### Practice river bluff prices

In **Practice**, choose **Practice river bluff prices**. Six examples cover opening bets, raises and an all-in.
Use the [river bluff calculator assumptions](LARGE_POTS.md#river-bluff-calculator).
The bettor never wins or ties when called. The bettor gives up when the other player raises.
A fold wins the pot before the move. Any other reply costs the new chips at risk.

1. Subtract the bettor's earlier river chips from the new total.
2. Divide the new chips by the pot before the move plus the new chips.
3. Enter the chip amount and the fold percentage.

For example, a player bets 300 into 600 and faces a raise to 900.
The pot now contains 1,800. A raise to 1,800 adds 1,500 because the player already paid 300.
The required fold rate is 1,500 / 3,300, or 45.45%.

For saved hands, open **Progress** and [compare replies by wager size](#compare-replies-by-wager-size).
Select **River**. **Opponent facing my wagers** uses your bets and raises.
**Me facing opponent wagers** uses the opponent's bets and raises.
Select **Practice river bluff prices** under the table. The quiz uses the selected wagers across all sizes.
Both hands and the actual replies stay hidden. The quiz does not identify bluffs or predict folds.

Enter the exact chip amount. The percentage can differ by half a percentage point.
Use **Retry missed** to repeat just the questions you missed. Your solver score stays unchanged.


### Compare the number of wins or folds

Answer a call price or bluff price question first.
Open **How many wins cover the calls?** or **How many folds cover the risk?**
Choose 10, 100 or 1,000 repetitions. The examples assume the same price each time.
They exclude ties and later bets. They use whole chips before rounding the percentage.

For example, a pure bluff risks 300 to win 600. The required fold rate is one third.
With 33 folds in 100 attempts, the total loss is 300 chips.
With 34 folds, the total gain is 600 chips.
Move the slider to test a different count. Your grade stays unchanged.


### Remove one hand type from a river range

Open **Which hands could beat yours?** when you faced a river wager.
Open **Try a smaller range**. Select at least two hand types.
Choose **What if you remove one hand type?**

Riverlab compares calling with folding after removing each type separately.
The remaining types keep their relative weights. The number beside each type counts its card combinations.
Rows that change the better action or create a tie appear first.
These are average chip differences for your assumptions. They do not include the value of raising.

Select a row to exclude that type. Check the same box again to restore its previous weight.
The exercise does not change saved hands or solver grades.

A small weight can still matter. With four aces, one possible straight flush can beat you.
At 1% weight against 989 full-weight combinations, that one hand still represents 0.0010% of the weighted range.


### Compare river prices in one saved hand

Open a verified hand in **Progress**. Select **Study this call price** below a river decision.
You can also open **Which hands could beat yours?** to start at the last wager you faced.
If you faced several wagers, use **Compare river prices** to switch between them.

Riverlab uses the pot and the chips owed at that move. A river call ends betting.
The comparison covers calling and folding, even if you raised during the hand.
It does not calculate the value of your raise.

For example, calling 200 into 800 requires a 20% share. Later, calling 1,800 into 3,600 requires one third.
Against a range where you have a 25% share, the first call earns 50 more chips than folding.
At the second price, folding saves 450 chips on average.

The comparison keeps your selected hand types, individual hands and weights.
You can change them to reflect what the later raise tells you.
Switching prices does not reveal hidden cards or change the hand.


### See all prices for one selection

With two or more river prices, look for **Calling compared with folding**.
Each row shows a move number, the amount to call and the required share.
The signed number gives the average chip change from calling instead of folding.
Positive values favor calling. Negative values favor folding. **Equal** means both choices have the same value.

The highlighted row follows the selected price. Both the hand type controls and the individual list show their own comparisons.
Changing a weight updates every row for that selection. Do not add the numbers.
Calling at the first opportunity would end betting before the second opportunity.


### Find hands with several river wagers

Under **Recent hands**, open **Any street**. Choose **River (2+ prices)**.
This selection requires two or more river decisions where you faced a wager.
Other filters choose which of those decisions to review.
For example, **I folded** can find the last fold after you raised earlier on the same river.

Open the hand to start at the first matching call price.
If you also filter by the bot's move, the review opens at that explanation first.
Use **Compare river prices** inside the hand to switch prices.


### After you raised

Open **Progress**. Expand **First large wager faced** and then **After you raised**.
The panel counts each matching hand once. It uses your first qualifying decision, even if you faced later bets.
A re-raise means that the opponent raised again immediately. A bet on a later street counts separately in **Facing another wager**.

Choose a reply to replay your decision. Select **Opponent reply** to see their price before their move.
Select **Next move** to see what they did. **Your decision** takes you back.
After a fold, the replay keeps their cards hidden.

Each amount compares your final result with folding at the first wager. An immediate fold wins the pot you faced.
A call can lead to more betting. These amounts cannot tell you how a different opponent would play.
The [engine check](../tests/test_followup_decisions.py) uses separate validation hands and rejects inconsistent payouts.
The [archived comparison](LARGE_POTS.md#independent-replay-of-changed-hands) uses separate simulated opponents.


### Follow the chips after a raise

Finish a replay from **After you raised**. Compare your share of the final pot with your payments from this decision.
The replay subtracts any part of your raise that came back. Later payments count only chips that both players matched.
Money you paid before this decision belongs to both alternatives.

For example, you have already paid 250 chips. You face a call of 750 with 1,250 in the pot.
You put in your remaining 19,750 chips. Your opponent folds and 19,000 chips come back.
You receive the 2,000 matched chips. The difference from folding equals 2,000 minus 750, or 1,250 chips.
Your profit for the entire hand is 1,000 chips.


### What if you had called?

Open a saved hand that ended in a river fold. Expand **Which hands could beat yours?**
Choose a price you faced. Open **What if you had called?** after the card check finishes.
The table uses only the board and your two cards. It shows each possible result across 990 opponent hands.
Your range settings below the table do not remove possibilities from this check.

**Net** gives the whole hand result in chips after a call. **Vs fold** compares it with folding at that move.
If you raised, **Vs play** compares the call with your actual hand result, including all later actions.
A positive difference favors calling. The table does not estimate how often each result occurs.

For example, you paid 300 earlier and now face 200 into 800. You raised, then folded to a re-raise.
Your final result was -900. Calling the first bet would have ended the hand.
Even a losing call would cost 500 for the hand. That costs 200 more than folding immediately.
It also saves 400 compared with the recorded raise and fold.


### Check a saved pot

At the end of a replay, Riverlab rebuilds the pot from both players' moves.
If someone folded, the winner receives the unmatched amount separately.
The replay checks the saved profit against the fold or the showdown cards.
It also checks the recorded pot and return when the saved hand includes them.

A warning identifies differences. **Saved result** shows the original amount.
The warning gives the matched pot and the result from the replay when the cards allow a check.
If showdown cards are missing, Riverlab can verify payments but cannot identify the winner.
The check does not change browser storage or the results of earlier sessions.


### Find saved result differences

Under **Recent hands**, open **All records**. Choose **Checked**, **Mismatch** or **Incomplete**.
Riverlab checks the profit against the legal moves and the cards available at showdown.
A fold needs no opponent cards. Older hands can lack the return amount or the final pot.
The check uses the moves to recover those amounts.

**Mismatch** means that a recorded profit, pot or return contradicts the replay.
**Incomplete** means that required details are missing or that the replay cannot follow the moves.
The check puts a known difference first if showdown cards are also missing.

The saved total includes each selected record. Choose **Checked** to exclude both other groups.
Other filters still apply. Choose **Clear filters** to restore the full list.


### Results by pot size

Under **Recent hands**, expand **Results by pot size**.
The table includes only checked results from the current selection, across all pages.
It splits final pots below 20 BB from pots of 20 BB or more. Both players must match those chips.
For example, a player bets 750 into 500. You raise all-in. They fold.
The final pot is 2,000 chips, or 20 BB. Your uncalled chips come back separately.

The win percentage divides wins by all checked hands in the selection. Splits count as hands.
Each net amount equals the chips won plus the signed loss amount, divided by 100.
Select a win, loss or split count to replay that group. The other filters and sort order still apply.
These results describe the saved selection. They cannot establish how well a player will perform.

### Find an older split pot without a saved amount

If you see **Clear filters**, select it. Select **Split pots** and **Checked**.

**Current source.** Choose **20+ BB** to find large splits. Select **Largest pot first** to sort them.
When the amount is missing, [withReviewPot](../web/app.js) checks the betting history and showdown against the saved result.
Only a checked replay supplies the pot for filtering, sorting and hand details.
The app uses a display copy. It preserves the saved hand and any existing pot amount.

**[December 29 build at 23:47](LOCAL_RELEASE.md#december-29-local-build).** Leave **All pots** selected.
Open **Results by pot size**. Select the split count under **20+ BB**.
This build can recover the amount in the table. The minimum pot filter skips splits without a saved amount.
**Largest pot first** treats a missing amount as zero.


### Leave out one result

Open **Results by pot size**. Select **What if you leave out one hand?**
Riverlab shows the total without the largest win and the total without the largest loss when available.
The comparison uses both pot sizes and the same selection as the table.

If several hands share the same largest result, Riverlab subtracts it once.
Select that result to replay each matching hand. The original hands stay in browser storage.
With one checked hand or only splits, Riverlab omits this check.


### Show only the hand list

The source copy includes this view. The [December 29 build at 23:47](LOCAL_RELEASE.md#december-29-local-build) predates it.

In **Progress**, choose **List only** next to **Recent hands**.
The list keeps the page, selected filters, sorting and chip total.
Choose a filter above the list to remove it. The list then starts on the first page of the new selection.
Select **Show tools** to restore the controls, including any result panels you had open.
Changing the view alone leaves your saved records unchanged.

