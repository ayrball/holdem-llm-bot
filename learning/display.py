"""User-facing probabilities. Calculations always use the original values."""


def frequency(p: float) -> str:
    """Preserve rare actions and the 5% review threshold at one decimal place."""
    if 0 < p < .001:
        return "<0.1%"
    if .999 < p < 1:
        return ">99.9%"
    if .0495 <= p < .05:
        return "<5%"
    # Match Math.round in the browser for nonnegative percentages.
    return f"{int(p * 1000 + .5) / 10:g}%"

