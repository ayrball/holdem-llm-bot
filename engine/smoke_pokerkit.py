"""Stage 0a smoke test for PokerKit as the HUNL engine.

Checks: heads-up blind/button convention, preflop and postflop acting order, min-raise rule,
all-in handling, chip conservation over many random hands, and raw hands/second.
"""
from __future__ import annotations

import random
import time

from pokerkit import Automation, NoLimitTexasHoldem

AUTOS = (
    Automation.ANTE_POSTING,
    Automation.BET_COLLECTION,
    Automation.BLIND_OR_STRADDLE_POSTING,
    Automation.CARD_BURNING,
    Automation.HOLE_DEALING,
    Automation.BOARD_DEALING,
    Automation.HOLE_CARDS_SHOWING_OR_MUCKING,
    Automation.HAND_KILLING,
    Automation.CHIPS_PUSHING,
    Automation.CHIPS_PULLING,
)

SB, BB, STACK = 50, 100, 20_000


def new_state(stacks=(STACK, STACK)):
    return NoLimitTexasHoldem.create_state(AUTOS, False, 0, (SB, BB), BB, stacks, 2)


def describe_conventions() -> None:
    s = new_state()
    print("== conventions ==")
    print("blinds posted (per seat):", list(s.blinds_or_straddles))
    print("stacks after blinds:", list(s.stacks), "bets:", list(s.bets))
    print("preflop first actor seat:", s.actor_index)
    print("min completion/raise to:", s.min_completion_betting_or_raising_to_amount,
          "max:", s.max_completion_betting_or_raising_to_amount)
    # BTN/SB calls, BB checks -> flop
    s.check_or_call()
    s.check_or_call()
    print("street index after limp-check:", s.street_index, "board:", [str(c) for c in s.board_cards])
    print("postflop first actor seat:", s.actor_index)
    # test min-raise sequence on the flop: seat acts bet 300, other raises
    s.complete_bet_or_raise_to(300)
    print("after bet 300: min raise to", s.min_completion_betting_or_raising_to_amount,
          "max", s.max_completion_betting_or_raising_to_amount)
    s.complete_bet_or_raise_to(1_000)
    print("after raise to 1000: min re-raise to", s.min_completion_betting_or_raising_to_amount)


def play_random_hand(rng: random.Random) -> tuple[int, int]:
    s = new_state()
    actions = 0
    while s.status:
        if s.can_check_or_call():
            r = rng.random()
            if s.can_fold() and r < 0.1:
                s.fold()
            elif s.can_complete_bet_or_raise_to() and r < 0.45:
                lo = s.min_completion_betting_or_raising_to_amount
                hi = s.max_completion_betting_or_raising_to_amount
                amt = hi if rng.random() < 0.1 else rng.randint(lo, max(lo, min(hi, lo * 3)))
                s.complete_bet_or_raise_to(amt)
            else:
                s.check_or_call()
            actions += 1
        else:
            break
    total = sum(s.stacks)
    return total, actions


def main() -> None:
    describe_conventions()
    rng = random.Random(1234)
    n = 3000
    t0 = time.perf_counter()
    bad = 0
    acts = 0
    for _ in range(n):
        total, a = play_random_hand(rng)
        acts += a
        if total != 2 * STACK:
            bad += 1
    dt = time.perf_counter() - t0
    print(f"\n== random hands == {n} hands in {dt:.2f}s = {n / dt:.0f} hands/s, {acts / n:.1f} actions/hand, chip-conservation failures: {bad}")


if __name__ == "__main__":
    main()
