"""Continuation estimate for ordinary future turns, independent of the live shuffle."""

from functools import lru_cache


@lru_cache(maxsize=16384)
def value(room: int, target: int, horizon: int) -> float:
    if room <= 0:
        return -50 if target <= 0 else -100
    if target <= 0:
        return 100
    if not horizon:
        return 45 * (2 * room - target) / (2 * room + target)

    def after(mine, other):
        return value(room - mine, target - other, horizon - 1)

    result = 0.0
    for repeated, single in ((1, 5), (5, 1)):
        choose_single = after(single, repeated)
        choose_repeat = (after(repeated, single) + after(repeated, repeated)) / 2
        blind = (choose_single + 2 * choose_repeat) / 3
        see_single = max(choose_single, choose_repeat)
        see_repeat = max(choose_repeat, (choose_single + choose_repeat) / 2)
        inspected = (see_single + 2 * see_repeat) / 3
        result += (blind + inspected) / 4
    return result


@lru_cache(maxsize=65536)
def match_win(room: int, target: int, checks: int = 0, sober: bool = False) -> float:
    """Probability of winning an ordinary continuation, counting a draw as no win.

    Future menus are 1/1/5 or 1/5/5 equally often. Draw one check with
    probability 1/2, bank up to two and inspect until a one is identifiable.
    This continuation model is for reporting only, never for action scoring.
    """
    if room <= 0:
        return 0.0
    if target <= 0:
        return 1.0
    if 5 * (room - 1) < target:
        return 0.0
    if room > 5 * target:
        return 1.0
    # Limit recursion for out-of-game, manually entered very large caps.
    if min(room, target) > 180:
        return match_win((room + 1) // 2, (target + 1) // 2, checks, sober)

    def one(left):
        # Pick a one from 1/1/5. The other two are 1 and 5.
        return (match_win(room - 1, target - 1, left) + match_win(room - 1, target - 5, left)) / 2

    def five(left):
        # Pick a five from 1/5/5. The other two are 1 and 5.
        return (match_win(room - 5, target - 1, left) + match_win(room - 5, target - 5, left)) / 2

    total = 0.0
    for available in (checks, min(2, checks + 1)):
        if not available or sober:
            low = (2 * one(available) + match_win(room - 5, target - 1, available)) / 3
            high = (match_win(room - 1, target - 5, available) + 2 * five(available)) / 3
        else:
            left = available - 1
            low = one(left)
            found = match_win(room - 1, target - 5, left)
            # If the first check reveals a 5, a second check resolves the pair.
            missed = match_win(room - 1, target - 5, 0) if left else (found + five(0)) / 2
            high = (found + 2 * missed) / 3
        total += (low + high) / 4
    return total
