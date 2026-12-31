"""Offline explanations of completed hold'em decisions. Never select a poker action."""

from decimal import Decimal
from functools import lru_cache
import math
import re

from engine.cards import CANONICAL_DECK

# Accept engine tokens and solver labels. Never insert arbitrary text into a review.
_ACTION = re.compile(
    r"(fold|check|call|limp|all[ -]?in)|"
    r"(bet|raise|all[ -]?in)[: ]([0-9]+(?:\.[0-9]+)?)(?: \([0-9]+(?:\.[0-9]+)?%\))?",
    re.ASCII | re.IGNORECASE,
)


def _sequence(row, name):
    values = row.get(name)
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"Expected a list for {name}")
    return tuple(values)


def _action_key(action):
    match = type(action) is str and len(action) <= 64 and _ACTION.fullmatch(action)
    if not match:
        raise ValueError("Invalid action label")
    kind = (match[1] or match[2]).lower().replace("-", "").replace(" ", "")
    amount = Decimal(match[3]) if match[3] else None
    if amount is not None and amount <= 0:
        raise ValueError("Invalid action amount")
    return kind, amount


def _validate(row):
    if not isinstance(row, dict) or row.get("completed") is not True:
        raise ValueError("Expected a completed decision")
    hole, board = _sequence(row, "hole"), _sequence(row, "board")
    cards = hole + board
    if (len(hole) != 2 or len(board) not in (0, 3, 4, 5)
            or any(type(c) is not str or c not in CANONICAL_DECK for c in cards)
            or len(set(cards)) != len(cards)):
        raise ValueError("Invalid visible cards")

    actions = _sequence(row, "actions")
    mix, evs = _sequence(row, "mix"), _sequence(row, "evs")
    if not actions or len(actions) != len(mix) or len(actions) != len(evs):
        raise ValueError("Expected one probability and EV per legal action")
    keys = {_action_key(a) for a in actions}
    if len(keys) != len(actions):
        raise ValueError("Duplicate legal action")
    kinds = {kind for kind, _ in keys}
    if (board and "limp" in kinds) or (not board and "bet" in kinds):
        raise ValueError("Invalid action for the current street")
    if (any(type(p) not in (int, float) or not 0 <= p <= 1 for p in mix)
            or abs(math.fsum(mix) - 1) > 1e-5):
        raise ValueError("Invalid solver probabilities")
    if any(type(v) not in (int, float) or not -math.inf < v < math.inf for v in evs):
        raise ValueError("Invalid solver EVs")

    sample = row.get("sampled_action")
    if type(sample) is str and sample in actions:
        sample = actions.index(sample)
    if type(sample) is not int or not 0 <= sample < len(actions):
        raise ValueError("Expected a sampled legal action")
    return hole, board, actions, mix, evs, sample


def _percent(p):
    # Preserve tiny nonzero frequencies and avoid rounding up to 100%.
    return format((Decimal(str(p)) * 100).normalize(), "f") + "%"


def _choices(hole, board, actions, mix, evs, sample):
    cards = f"You held {' '.join(hole)}"
    cards += f" on {' '.join(board)}." if board else " before the flop."
    action = actions[sample]
    probability = _percent(mix[sample])
    ev = evs[sample]
    best = max(evs)
    if ev == best:
        rank = "tied for the highest" if evs.count(best) > 1 else "the highest"
        comparison = f"This action had {rank} estimated EV."
    else:
        other = actions[evs.index(best)]
        comparison = f"{other} had a higher estimated EV of {best} chips."

    menu = " ".join(
        f"{label} had a probability of {_percent(p)} and an estimated EV of {value} chips."
        for label, p, value in zip(actions, mix, evs, strict=True)
    )
    return (
        f"{cards} The sampled action was {action}. The solver assigned it a probability of "
        f"{probability} and an expected value (EV) of {ev} chips. {comparison}",
        f"{cards} The sampled action was {action}. {comparison} "
        f"The solver gave these estimates for the legal actions. {menu}",
    )


@lru_cache(maxsize=1)
def _load_qwen():
    from learning.fetch_base import BASE

    if not (BASE / "model.safetensors").is_file():
        raise FileNotFoundError("Local Qwen3-0.6B weights unavailable")
    import torch
    from transformers import AutoTokenizer, Qwen3ForCausalLM

    tokenizer = AutoTokenizer.from_pretrained(BASE, local_files_only=True, trust_remote_code=False)
    model = Qwen3ForCausalLM.from_pretrained(
        BASE, local_files_only=True, use_safetensors=True, dtype=torch.float32, device_map="cpu"
    ).eval()
    return tokenizer, model


def _select(choices):
    tokenizer, model = _load_qwen()
    import torch

    prompt = ("Choose the clearer English explanation for a poker student. Reply with A or B.\n"
              f"A. {choices[0]}\nB. {choices[1]}")
    tokens = tokenizer.apply_chat_template(
        [{"role": "user", "content": prompt}], add_generation_prompt=True, enable_thinking=False,
    )
    ids = torch.tensor([tokens], device="cpu")
    labels = [tokenizer.encode(letter, add_special_tokens=False) for letter in ("A", "B")]
    if any(len(label) != 1 for label in labels) or labels[0] == labels[1]:
        raise ValueError("Expected two distinct single-token labels")
    with torch.inference_mode():
        logits = model(input_ids=ids, use_cache=False, logits_to_keep=1).logits
        scores = logits[0, -1, [labels[0][0], labels[1][0]]]
        if not torch.isfinite(scores).all():
            raise ValueError("Invalid selector scores")
        return scores.argmax().item()


def explain_decision(decision, *, use_llm=True):
    """Return a JSON-ready review. Invalid facts raise ValueError before inference.

    Supply completed=True, hole (your two cards), board (only cards visible
    at the decision), actions (legal labels), mix (solver probabilities), evs
    (solver chip EVs) and sampled_action (label or zero-based index). Supply
    all three lists in the same order. The caller verifies the legal menu
    against the hand. The sample need not come from the solver itself.

    Qwen can only choose between two verified texts. Set use_llm=False for
    the same deterministic fallback used when local inference fails.
    """
    hole, board, actions, mix, evs, sample = _validate(decision)
    choices = _choices(hole, board, actions, mix, evs, sample)
    index = None
    if use_llm:
        try:
            index = _select(choices)
        except Exception:
            # Optional dependencies, missing weights or inference errors.
            # Never return model text or exception details.
            pass
    selected = type(index) is int and index in (0, 1)
    return {
        "sampled_action": actions[sample],
        "explanation": choices[index if selected else 0],
        "selector": "Qwen3-0.6B" if selected else "fallback",
    }
