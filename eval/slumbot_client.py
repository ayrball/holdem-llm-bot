"""Minimal Slumbot API client (heads-up no-limit, 200bb, blinds 50/100).

Protocol (observed 2026-10-16 and from Eric Jackson's sample client):
  POST https://slumbot.com/api/new_hand   json {"token": <optional>}
  POST https://slumbot.com/api/act        json {"token": ..., "incr": "<action>"}
Response fields: old_action, action, client_pos, hole_cards, board, token, and at hand end
winnings (chips from the client's point of view) plus bot_hole_cards when shown.
Action string: streets separated by "/", tokens k (check), c (call), f (fold), b<N> where N is the
total amount bet by the actor on the current street (a raise is written as the new total).
client_pos 0 = client is the big blind (bot acted first preflop), 1 = client is the small blind.

Usage:
  python eval/slumbot_client.py --hands 5 --agent checkcall --verbose
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field

import requests

HOST = "https://slumbot.com"
STACK = 20_000
SB, BB = 50, 100


@dataclass
class StreetState:
    """Parsed view of the action string for the current street."""
    street: int                      # 0 preflop, 1 flop, 2 turn, 3 river
    to_call: int                     # chips the client must add to call
    client_street_bet: int           # client's total bet this street
    bot_street_bet: int              # bot's total bet this street
    pot_before_street: int           # chips committed on earlier streets by both players
    client_stack: int
    bot_stack: int
    tokens: list[str] = field(default_factory=list)


def parse_action(action: str, client_pos: int) -> StreetState:
    """Replay the Slumbot action string and return the state facing the client.

    Preflop the small blind acts first; postflop the big blind acts first. Blinds count as
    street-0 bets of 50 (SB) and 100 (BB).
    """
    streets = action.split("/")
    street = len(streets) - 1
    # seat 0 = small blind, seat 1 = big blind (within this function)
    client_seat = 1 if client_pos == 0 else 0
    sb_seat, bb_seat = 0, 1
    total = [0, 0]          # chips committed over the whole hand, per seat
    street_bets = [0, 0]    # bets on the current (last) street, per seat
    tokens: list[str] = []
    for si, s in enumerate(streets):
        if si == 0:
            bets = [SB, BB]
            actor = sb_seat
        else:
            bets = [0, 0]
            actor = bb_seat
        i = 0
        while i < len(s):
            ch = s[i]
            if ch in "kcf":
                if ch == "c":
                    bets[actor] = bets[1 - actor]
                tokens.append(ch)
                i += 1
            elif ch == "b":
                j = i + 1
                while j < len(s) and s[j].isdigit():
                    j += 1
                bets[actor] = int(s[i + 1:j])
                tokens.append(s[i:j])
                i = j
            else:
                raise ValueError(f"bad action char {ch!r} in {action!r}")
            actor = 1 - actor
        total[0] += bets[0]
        total[1] += bets[1]
        if si == street:
            street_bets = bets
    me, bot = client_seat, 1 - client_seat
    return StreetState(
        street=street,
        to_call=max(0, street_bets[bot] - street_bets[me]),
        client_street_bet=street_bets[me],
        bot_street_bet=street_bets[bot],
        pot_before_street=(total[0] + total[1]) - (street_bets[0] + street_bets[1]),
        client_stack=STACK - total[me],
        bot_stack=STACK - total[bot],
        tokens=tokens,
    )


class SlumbotSession:
    def __init__(self, timeout: float = 30.0):
        self.token: str | None = None
        self.timeout = timeout
        self.s = requests.Session()

    def _post(self, path: str, data: dict) -> dict:
        for attempt in range(3):
            try:
                r = self.s.post(f"{HOST}/api/{path}", json=data, timeout=self.timeout)
                if r.status_code == 200:
                    return r.json()
                last = f"HTTP {r.status_code}: {r.text[:200]}"
            except requests.RequestException as e:  # transient network error
                last = str(e)
            time.sleep(1.5 * (attempt + 1))
        raise RuntimeError(f"slumbot {path} failed: {last}")

    def new_hand(self) -> dict:
        data = {"token": self.token} if self.token else {}
        r = self._post("new_hand", data)
        self.token = r.get("token", self.token)
        return r

    def act(self, incr: str) -> dict:
        r = self._post("act", {"token": self.token, "incr": incr})
        self.token = r.get("token", self.token)
        return r


def agent_checkcall(resp: dict) -> str:
    st = parse_action(resp.get("action", ""), resp["client_pos"])
    return "c" if st.to_call > 0 else "k"


def agent_fold(resp: dict) -> str:
    st = parse_action(resp.get("action", ""), resp["client_pos"])
    return "f" if st.to_call > 0 else "k"


AGENTS = {"checkcall": agent_checkcall, "fold": agent_fold}


def play_hands(n: int, agent_name: str, verbose: bool) -> list[dict]:
    agent = AGENTS[agent_name]
    sess = SlumbotSession()
    results = []
    for h in range(n):
        resp = sess.new_hand()
        steps = 0
        while "winnings" not in resp:
            incr = agent(resp)
            if verbose:
                print(f"  hand {h} pos {resp['client_pos']} cards {resp.get('hole_cards')} board {resp.get('board')} action {resp.get('action')!r} -> {incr}")
            resp = sess.act(incr)
            steps += 1
            if "error_msg" in resp:
                raise RuntimeError(f"server error: {resp}")
            if steps > 60:
                raise RuntimeError("runaway hand")
        results.append(resp)
        print(f"hand {h}: winnings {resp['winnings']:>7}  final action {resp.get('action')!r}  bot cards {resp.get('bot_hole_cards')}")
    return results


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hands", type=int, default=3)
    ap.add_argument("--agent", choices=sorted(AGENTS), default="checkcall")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--dump", help="write raw responses to this JSONL file")
    args = ap.parse_args()
    res = play_hands(args.hands, args.agent, args.verbose)
    total = sum(r["winnings"] for r in res)
    print(f"{len(res)} hands, total {total} chips = {total / BB / len(res) * 100:.1f} bb/100 (meaningless at this sample size)")
    if args.dump:
        with open(args.dump, "w", encoding="utf-8") as f:
            for r in res:
                f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
