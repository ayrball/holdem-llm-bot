"""Intervals, pass rules and words for a result (STRENGTH_TESTS.md, sections 2 and 5).

A block value is the mean chips per hand of one block. A big blind is 100 chips,
so chips per hand equals BB/100. A table of block values is {block number: value}.
"""
from __future__ import annotations

from functools import lru_cache
import math

import numpy as np

LEVEL = .95
GROUP = 10            # blocks in a group for the second interval
WIDER = 1.25          # warn when the group interval is wider than this
ALLOWANCE = -25.0     # exam: lowest gain limit for one style
PROBE_MARGIN = 1.10
USELESS = 10.0
DEVELOPMENT_OPPONENTS, EXAM_STYLES = 5, 6


def _beta_part(a: float, b: float, x: float) -> float:
    """Continued fraction of the incomplete beta function (modified Lentz)."""
    tiny = 1e-300
    fix = lambda v: v if abs(v) > tiny else tiny
    c, d = 1.0, 1/fix(1-(a+b)*x/(a+1))
    h = d
    for m in range(1, 500):
        for top in (m*(b-m)*x/((a+2*m-1)*(a+2*m)), -(a+m)*(a+b+m)*x/((a+2*m)*(a+2*m+1))):
            d = 1/fix(1+top*d)
            c = fix(1+top/c)
            h *= d*c
        if abs(d*c-1) < 1e-15:
            return h
    raise ArithmeticError("The beta function did not settle")


def beta_regular(a: float, b: float, x: float) -> float:
    """The regularised incomplete beta function I_x(a, b)."""
    if x <= 0 or x >= 1:
        return 0.0 if x <= 0 else 1.0
    front = math.exp(math.lgamma(a+b)-math.lgamma(a)-math.lgamma(b)+a*math.log(x)+b*math.log1p(-x))
    if x < (a+1)/(a+b+2):
        return front*_beta_part(a, b, x)/a
    return 1-front*_beta_part(b, a, 1-x)/b


@lru_cache(maxsize=None)
def t_critical(df: int, level: float = LEVEL) -> float:
    """The t value that holds `level` of the distribution between -t and t."""
    if df < 1 or not 0 < level < 1:
        raise ValueError("Need df of at least 1 and a level between 0 and 1")
    low, high = 0.0, 1.0
    outside = lambda t: beta_regular(df/2, .5, df/(df+t*t))
    while outside(high) > 1-level:
        high *= 2
    for _ in range(100):
        mid = (low+high)/2
        low, high = (mid, high) if outside(mid) > 1-level else (low, mid)
    return (low+high)/2


def interval(values, level: float = LEVEL) -> dict:
    x = np.asarray(list(values), float)
    if len(x) < 2 or not np.isfinite(x).all():
        raise ValueError("An interval needs at least 2 finite block values")
    mean, sd = float(x.mean()), float(x.std(ddof=1))
    half = t_critical(len(x)-1, level)*sd/math.sqrt(len(x))
    return dict(n=len(x), mean=mean, sd=sd, low=mean-half, high=mean+half)


def words(low: float, high: float) -> str:
    if low > 0:
        return "Better"
    if high < 0:
        return "Worse"
    return "No useful gain" if high < USELESS else "Unclear"


def neighbour_correlation(values) -> float | None:
    x = np.asarray(list(values), float)
    if len(x) < 3 or not x[:-1].std() or not x[1:].std():
        return None
    return float(np.corrcoef(x[:-1], x[1:])[0, 1])


def measure(table: dict) -> dict:
    """The interval over blocks, the group check, the neighbour correlation and the words."""
    values = [table[k] for k in sorted(table)]
    out = interval(values)
    out.update(words=words(out["low"], out["high"]), neighbour_correlation=neighbour_correlation(values))
    groups = len(values)//GROUP
    left = len(values) - groups*GROUP
    check = dict(groups=groups, blocks_left_out=left, interval=None, warning=None)
    if groups >= 2:
        means = np.asarray(values[:groups*GROUP]).reshape(groups, GROUP).mean(axis=1)
        other = check["interval"] = interval(means)
        width, plain = other["high"]-other["low"], out["high"]-out["low"]
        if width > WIDER*plain:
            check["warning"] = (f"The interval from groups of {GROUP} blocks is {width:.1f} wide, "
                                f"over {WIDER:g} times the normal {plain:.1f}")
    else:
        check["warning"] = f"Too few blocks for the check with groups of {GROUP}"
    out["group_check"] = check
    return out


def _same_blocks(tables) -> list:
    keys = set(tables[0])
    if not keys or any(set(t) != keys for t in tables):
        raise ValueError("The block numbers do not match")
    return sorted(keys)


def paired(base: dict, new: dict) -> dict:
    """Gain in each matched block: the new bot minus the base bot."""
    return {k: new[k]-base[k] for k in _same_blocks([base, new])}


def across(tables: dict) -> dict:
    """Equal weight for each opponent inside each matched block."""
    parts = list(tables.values())
    return {k: sum(t[k] for t in parts)/len(parts) for k in _same_blocks(parts)}


def _verdict(rules: list) -> bool | None:
    """False when a rule fails. True only when every rule passes. Otherwise not complete."""
    results = [r["passed"] for r in rules]
    if False in results:
        return False
    return None if None in results else True


def _summary(gains: dict, rules: list) -> dict:
    each = {name: measure(table) for name, table in gains.items()}
    return dict(opponents=dict(sorted(each.items(), key=lambda kv: kv[1]["mean"])),
                average=measure(across(gains)), rules=rules, passed=_verdict(rules))


def probe_rule(app_loss: dict, candidate_loss: dict) -> dict:
    """Candidate loss minus 1.10 times app loss, in each matched block."""
    keys = _same_blocks([app_loss, candidate_loss])
    app = interval([app_loss[k] for k in keys])
    extra = interval([candidate_loss[k]-PROBE_MARGIN*app_loss[k] for k in keys])
    usable = app["low"] > 0
    return dict(usable=usable, app_loss=app, extra_loss=extra, passed=extra["high"] < 0 if usable else None)


def development(gains: dict, probe: dict | None = None) -> dict:
    """gains: {opponent: {block: gain}}. probe: the result of probe_rule."""
    complete = len(gains) == DEVELOPMENT_OPPONENTS
    lows = [interval(t.values())["low"] for t in gains.values()]
    first = False if any(x <= 0 for x in lows) else True if complete else None
    rules = [dict(rule="The lower limit of the gain is above 0 against each of the five opponents", passed=first),
             dict(rule="The probe does not find the candidate easier to beat than the app bot (10% allowance)",
                  passed=probe["passed"] if probe else None)]
    return _summary(gains, rules)


def exam(gains: dict) -> dict:
    """gains: {style: {block: gain}}."""
    complete = len(gains) == EXAM_STYLES
    mean_low = interval(across(gains).values())["low"]
    each = all(interval(t.values())["low"] > ALLOWANCE for t in gains.values())
    rules = [dict(rule="The lower limit of the average gain over the six styles is above 0",
                  passed=(mean_low > 0) if complete else None),
             dict(rule="For each style the lower limit of the gain is above -25 BB/100",
                  passed=False if not each else True if complete else None)]
    return _summary(gains, rules)


def choose(price_passed, deep_passed, deep_over_price: dict | None = None) -> str | None:
    """Section 2. deep_over_price: {opponent: {block: deep01 result minus price01 result}}."""
    if price_passed is not True:
        return "deep01" if deep_passed is True else None
    if deep_passed is not True:
        return "price01"
    if not deep_over_price or len(deep_over_price) != DEVELOPMENT_OPPONENTS:
        raise ValueError("Both pass. The gain of deep01 over price01 against five opponents is needed")
    return "deep01" if interval(across(deep_over_price).values())["low"] > 0 else "price01"
