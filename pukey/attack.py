"""Opt-in continuation model fitted on paired synthetic games.

The context is local to a single decision. Without use_attack() the normal
decision engine, including its rule and economy policy, is unchanged.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from math import exp, sqrt

CONTROL = 0.90
VERSION = "attack-menu-v1"
SETUP_VERSION = "attack-setup-v2"
_ACTIVE = ContextVar("pukey_attack", default=False)
CARDS = ("查验", "冷静", "碎杯破局", "双杯双饮", "错乱之钟", "恶魔的祝福", "天堂地狱", "呕吐之吻")
# tools.continuations.blended(defensive=.5, scale=1.15), seed 120000.
WEIGHTS = (
    0.198435,
    -0.05398,
    -0.132545,
    -0.163905,
    -0.33020499999999997,
    -0.069665,
    0.37625125,
    0.3836285,
    0.57694925,
    0.033022249999999996,
    0.02429375,
    -0.013719499999999999,
    0.43428025,
    0.3801325,
    0.22633724999999996,
    0.173765,
    0.012874249999999995,
    -0.10186699999999999,
    0.29507849999999997,
    0.23136849999999995,
)


def enabled(match_weight=1.0):
    # Keep ordinary discard lookahead (which uses zero match weight) unchanged.
    return _ACTIVE.get() and match_weight > 0


def setup_value(state, held, floor, worst):
    """Price a last setup card only while we have room to plan ahead."""
    reserve = state.player_max - state.player
    target = state.opponent_max - state.opponent
    # A single boosted 9 or a successful clock can finish from here.
    # Do not compete with the immediate finish by buying future resources.
    if target <= 18:
        return 0
    weight = max(0, min(1, (reserve - .33 * target) / 12, (reserve - 10) / 8))
    combo = any(c in held for c in ("双杯双饮", "错乱之钟", "恶魔的祝福"))
    value = ("查验" in held) * (1 + .4 * combo) + 1.4 * ("碎杯破局" in held)
    # Spending cards to force a high drink with at most two points of
    # exposure is itself a payoff. Don't charge for keeping the same setup
    # in reserve when it can already be cashed in.
    if floor >= state.opponent + 5 and worst <= state.player + 2:
        value = 2.8
    return 1.75 * weight * value


@contextmanager
def use_attack(active=True):
    """Select this evaluator only for calls inside this context, including redraws."""
    if type(active) is not bool:
        raise ValueError("Expected a boolean mode selector")
    token = _ACTIVE.set(active)
    try:
        yield
    finally:
        _ACTIVE.reset(token)


@lru_cache(maxsize=65536)
def estimate(player, cap, target, held):
    """Read only the public post-action state. No layout, future event or rival type."""
    n, calm, stop, pair, clock, boost, flip, kiss = (held.count(c) for c in CARDS)
    x = (
        cap - player - 1,
        target,
        1,
        player == 0,
        player < 2,
        max(0, 14 - cap),
        n > 0,
        calm > 0,
        stop > 0,
        pair > 0,
        clock > 0,
        boost > 0,
        flip > 0,
        kiss > 0,
        n > 1,
        n > 2,
        calm > 1,
        stop > 1,
        boost > 0 and player >= 10,
        clock > 0 and player >= 10,
    )
    z = sum(a * b for a, b in zip(WEIGHTS, x, strict=True)) / sqrt((16 + target) / 40)
    return 1 / (1 + exp(-z))
