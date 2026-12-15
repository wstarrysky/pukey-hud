"""One public draw comparison for sparse hands on the all-one menu."""

from collections import Counter
from functools import lru_cache
from itertools import product

from . import attack

# Frozen before battle 18. Ordinary cards gained between the final pick
# and the first public hand after drawing (before discarding). Exclude liver.
# 13 single picks at 1/1/1. Five pairs at 1/1/5 or 1/1/9 with a +2 change.
SINGLES = {(1,): 5, (1, 8): 3, (1, 5): 2, (2,): 1, (2, 8): 1, (3, 8): 1}
PAIRS = {(1, 1, 8): 2, (1, 1, 5, 8): 2, (2, 3, 5, 8): 1}
INDEPENDENT = Counter()
for (a, count_a), (b, count_b) in product(SINGLES.items(), repeat=2):
    INDEPENDENT[tuple(sorted(a + b))] += count_a * count_b


@lru_cache(maxsize=128)
def _forecast(player, cap, opponent, limit, hand, settings, depth, attack_mode):
    # A cached result must not cross an opt-in mode boundary.
    if attack_mode != attack.enabled():
        raise ValueError("Refill forecast mode changed")
    from .combo import BASE, PAIR, solve
    from .pilot import CARDS

    memo = _Projection()

    def estimate(pool, double):
        kept = list(hand)
        if double:
            kept.remove(PAIR)
        p = player + 1 + int(double)
        score = chance = drawn = 0
        for ids, weight in pool.items():
            drawn += len(ids) * weight
            cards = kept + [CARDS[i] for i in ids]
            for menu in ([1, 1, 5], [1, 5, 5]):
                view = {
                    "player": p, "player_max": cap, "opponent": opponent + 1,
                    "opponent_max": limit, "drinks": menu,
                    "cards": [c for c in cards if BASE[c] <= p],
                    "reserve": [c for c in cards if BASE[c] > p],
                    **dict(settings),
                }
                # Neither forecast menu can recursively trigger this comparison.
                top = solve(view, depth, _projection=memo)
                score += top["score"] * weight / 2
                chance += top["match_win"] * weight / 2
        n = sum(pool.values())
        return score / n, chance / n, len(kept) + drawn / n

    try:
        return estimate(SINGLES, False), estimate(INDEPENDENT, True), estimate(PAIRS, True)
    finally:
        memo.clear()


def compare(options, state, board, rules, raw, depth):
    from .combo import BASE, PAIR, policy_fields

    if (not depth or rules or board.stimulant or board.liver or PAIR not in board.hand
            or state.player * 2 > state.player_max or state.player_max - state.player <= 12
            or state.opponent_max - state.opponent <= 5 or options[0]["action"] != "pick"
            or len(board.hand) + len(board.reserve) > 2
            or any(c not in BASE for c in board.hand + board.reserve)
            or any(w != (1, 1, 1) for w in board.worlds)):
        return
    pairs = [o for o in options if o.get("card") == PAIR]
    if not pairs or any(o["ongoing"] < 1 - 1e-9 for o in [options[0], *pairs]):
        return
    settings = policy_fields(raw)
    for name in ("lives", "coins", "budget", "bell_upgrade"):
        if name in raw:
            settings[name] = raw[name]
    single, independent, paired = _forecast(
        state.player, state.player_max, state.opponent, state.opponent_max,
        tuple(sorted(board.hand + board.reserve)), tuple(sorted(settings.items())), min(3, depth),
        attack.enabled(),
    )
    # Require both models to prefer doubling. Do not count the old hand
    # retention cost twice: both projections already remove the spent pair.
    if any(r[0] <= single[0] or r[1] <= single[1] for r in (independent, paired)):
        return
    baseline = options[0]["score"]
    for o in options:
        if o["action"] == "pick":
            o["match_win"] = single[1]
    for o in pairs:
        o["refill"] = {"single": single, "independent": independent, "paired": paired}
        o["score"] = baseline + min(independent[0], paired[0]) - single[0]
        o["match_win"] = min(independent[1], paired[1])
    options[:] = pairs + [o for o in options if o.get("card") != PAIR]


class _Projection(dict):
    """Bounded scratch space for one forecast, never shared between modes."""

    def __setitem__(self, key, value):
        if len(self) >= 8192:
            self.clear()
        super().__setitem__(key, value)
