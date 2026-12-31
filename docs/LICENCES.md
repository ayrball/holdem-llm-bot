# Licence check

Checked on 31 December 2026 against each project's public page. This is a list of facts, not legal advice. Ask a lawyer before you sell the app.

## In the Windows app today

| Item | Made from | Licence | State |
|---|---|---|---|
| Card engine | PokerKit 0.7.7 | MIT | Clear. The build includes its licence data. |
| `engine/menus.py` | Port of GTOpen's `tree.rs` | Apache-2.0 | Credited in `NOTICE`. See question 1. |
| Preflop tables | Output from GTOpen's Preflop Lab | Apache-2.0 covers the program | See question 1. |
| `portable.json.gz` and `drills.json` | Trained on, or copied from, GTOpen solver output | Apache-2.0 covers the program | See question 1. |
| `fold_predictions.json` | Solver traces by jevonmao, and ACPC hands published by Juho Kim | CC BY 4.0 | Credit needed. `docs/SOURCES.md` is in the build. |
| `responses-v1.json` | Hand log v0.3 by Nils Harker | CC BY 4.0 | Credit needed. `docs/OPPONENTS.md` is in the build. |
| `drill_predictions.json` | Qwen3-0.6B with local training | Apache-2.0 | Credited in `NOTICE` since 31 December 2026. Older builds lack this credit. |

## Used on this computer only

| Item | Licence | Rule |
|---|---|---|
| `postflop-solver` (through `oracle/pfs-cli`) | AGPL-3.0 | Never put it in the app or on a public server without legal advice. |
| WizGTO | Apache-2.0 | Test opponent only. |
| CFR-NLHE | MIT for its own code | Test opponent only. Check its engine dependency before any other use. |
| PokerBench | Apache-2.0 tag | Audit only. |
| `NoLimitHUPoker` | None stated | Audit only. Do not train a shipped model on it. |

## Open questions

1. **GTOpen's older version.** The project uses commit `b69ea07c`, from before the licence file. The author added Apache-2.0 in commit `46eb2094` on 19 November 2026. `tree.rs` differs by 13 lines between them. The safe fix is step 5 of the [agreed plan](AGREED_PLAN.md): move to `46eb2094` or later, then make the tables, drills and model again.
2. **The `trace` data.** Its publisher made it with `postflop-solver`, which is AGPL-3.0, and published the data under CC BY 4.0. The fold estimates in the app come partly from it. Ask a lawyer if that AGPL licence can affect solver output.

No AGPL code is known to be in the current app. Question 2 is about data made by an AGPL program.
