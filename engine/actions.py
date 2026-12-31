"""Canonical engine actions shared by the hand controller and strategy lookup."""
import re


class IllegalAction(ValueError):
    pass


def parse_action(token: str) -> tuple[str, int]:
    """Return action and explicit street total, or zero for an unsized action."""
    if isinstance(token, str):
        if token in ("fold", "check", "call"):
            return token, 0
        match = re.fullmatch(r"(bet|raise|allin):([1-9][0-9]*)", token)
        if match:
            try:
                return match[1], int(match[2])
            except ValueError as exc:
                raise IllegalAction("invalid chip total") from exc
    raise IllegalAction(f"invalid action {token!r}")
