"""Optimal win probability under the ordinary two-menu continuation model."""

from functools import lru_cache
from typing import NamedTuple

from .future import match_win


class Reserve(NamedTuple):
    checks: int
    calms: int
    pairs: int
    breaker: bool
    flip: bool

    def project(self, player, cap, target, low, enabled):
        if not enabled:
            return (
                match_win(cap - player, target, self.checks, player == 0),
                win(player, cap, target, self.checks, 0, 0, next_only=True),
            )
        args = (player, cap, target, self.checks, self.calms, self.pairs, low, self.breaker)
        full = win(*args)
        soon = win(*args, next_only=True)
        if self.flip and self.pairs and 5 < target <= 9 and player >= 2 and cap - player > 10:
            soon = 0.5
        return max(full, soon), soon


@lru_cache(maxsize=131072)
def win(player, cap, target, checks, calms, pairs, low=0.5, breaker=False, *, next_only=False):
    """Start of a future turn before drawing a possible check."""
    room = cap - player
    if room <= 0:
        return 0.0
    if next_only and target > 5:
        return 0.0
    if target <= 0 or (not next_only and room > 5 * target):
        return 1.0
    if 5 * (room - 1 + 5 * calms + breaker) < target:
        return 0.0
    if not next_only and target > 100:
        return match_win(room, target, checks, player == 0)
    # For ordinary menus, only a remaining calm can lower intoxication.
    # Keep 2 after all possible calms and preserve the exact margin.
    ceiling = 2 + 8 * calms
    if player > ceiling:
        player, cap = ceiling, room + ceiling
    a = _deal(player, cap, target, checks, calms, pairs, low, breaker, next_only)
    if checks >= 2:
        return a
    return (a + _deal(player, cap, target, checks + 1, calms, pairs, low, breaker, next_only)) / 2


@lru_cache(maxsize=131072)
def _deal(player, cap, target, checks, calms, pairs, low, breaker, next_only):
    def menu(single, repeated):
        def choose(left, information):
            best = 0.0
            # Both ordinary menus contain a 1. Delay spending permanent
            # capacity if a safe drink is guaranteed with current information.
            room = cap - player
            can_locate = (
                information == "known" or (information == "repeat" and repeated == 1)
                or (information == "blind" and player > 0 and left >= 2)
                or (information == "repeat" and left >= 1)
            )
            safe = (breaker and player >= 2) or room > 5 or (room > 1 and can_locate)
            for calm in range(1 + int(calms > 0 and player > 3 and not safe)):
                p = max(0, player - 8 * calm)
                limit = cap - 3 * calm

                def after(mine, other, pair=0, shatter=False, p=p, limit=limit, calm=calm):
                    if next_only:
                        return float(p + mine < limit and other >= target)
                    return win(
                        p + mine,
                        limit,
                        target - other,
                        left,
                        calms - calm,
                        pairs - pair,
                        low,
                        breaker and not shatter,
                    )

                take_single = after(single, repeated)
                take_repeat = low * after(repeated, 1) + (1 - low) * after(repeated, 5)
                options = [(take_single, take_repeat)]
                if pairs and p >= 2:
                    options.append(
                        (after(2 * repeated, single, 1), after(single + repeated, repeated, 1))
                    )
                if breaker and p >= 2:
                    remove_single = after(0, repeated, shatter=True)
                    remove_repeat = low * after(0, 1, shatter=True) + (1 - low) * after(
                        0, 5, shatter=True
                    )
                    options.append((remove_single, remove_repeat))
                for unique, common in options:
                    if information == "blind":
                        choice = (unique + 2 * common) / 3
                    elif information == "repeat":
                        choice = max(common, (unique + common) / 2)
                    else:
                        choice = max(unique, common)
                    best = max(best, choice)
            return best

        blind = choose(checks, "blind")
        if not checks or not player:
            return blind
        found = choose(checks - 1, "known")
        missed = choose(checks - 1, "repeat")
        if checks >= 2:
            missed = max(missed, choose(checks - 2, "known"))
        return max(blind, (found + 2 * missed) / 3)

    return (menu(1, 5) + menu(5, 1)) / 2
