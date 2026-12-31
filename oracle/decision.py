"""Check a saved V1G decision against the exact solver path before comparing actions."""
from math import isclose

from engine.cards import CANONICAL_DECK
from engine.menus import TreeState, V1G
from oracle.clean_data import hand_error, node_error


def replay(node, root_pot, stack, flop, *, menu=V1G):
    reason = node_error(node, flop)
    if reason:
        raise ValueError(reason)
    state = TreeState.root(root_pot, stack)
    for step in node["path"]:
        if step["type"] == "card":
            state = state.next_street()
        else:
            actions = state.legal(menu)
            if state.terminal or step["index"] >= len(actions):
                raise ValueError("invalid action path")
            state = state.apply(actions[step["index"]])
    if (state.terminal or state.street != node["street"] or state.to_act != node["player"]
            or not isclose(state.pot, node["pot"], abs_tol=1e-6)
            or any(not isclose(a, b, abs_tol=1e-6) for a, b in zip(state.put, node["put"], strict=True))):
        raise ValueError("solver state mismatch")
    expected = state.legal(menu)
    for actual, action in zip(node["actions"], expected, strict=True):
        if actual["kind"] != action.kind or not isclose(actual["amount"], action.to, abs_tol=1e-6):
            raise ValueError("solver action mismatch")
    return state


def compare(node, hand, run, token):
    """Compare one action from an archived 50/100 decision. Never grade a rounded action."""
    if run["menu"] != "v1g" or run["pot_type"] not in ("srp200_lab", "3bp200_lab"):
        raise ValueError("unsupported game")
    if (run["state"] != "done" or run.get("error") or run.get("gpu") is not True
            or len(run["board"]) != 6
            or not 0 <= run["exploitability_pct_pot"] <= 0.5):
        raise ValueError("unverified solve")
    flop = {run["board"][i:i+2] for i in (0, 2, 4)}
    if len(flop) != 3 or not flop.issubset(CANONICAL_DECK):
        raise ValueError("invalid flop")
    state = replay(node, run["pot"], run["stack"], flop)
    actions = state.legal(V1G)
    reason = hand_error(hand, set(node["board"]), len(actions))
    if reason or hand not in node["hands"]:
        raise ValueError(reason or "hand from another decision")
    # A rounded chip amount changes the pot and can change later actions.
    if any(not float(x).is_integer() for x in (*state.put, *(a.to for a in actions))):
        raise ValueError("fractional solver amounts")
    max_to = state.street_bet[state.to_act] + state.stack(state.to_act)
    choices = [f"allin:{int(max_to)}" if a.kind in ("raise", "bet") and a.to == max_to
               else a.token for a in actions]
    if token not in choices:
        raise ValueError("unsupported action")
    i = choices.index(token)
    best = max(range(len(actions)), key=hand["evs"].__getitem__)
    return {"choice": token, "highest_ev": choices[best],
            "estimated_gap_bb": (hand["evs"][best] - hand["evs"][i]) / 100,
            "strategy": dict(zip(choices, hand["strategy"], strict=True))}
