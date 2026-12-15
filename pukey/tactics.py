"""One action per call. Refresh the visible state and playable hand after each action."""

from dataclasses import replace
from statistics import fmean
from typing import NamedTuple

from .model import State
from .strategy import analyze


class _Score(NamedTuple):
    avoid_loss: float
    win: float
    avoid_draw: float
    margin: float


def _hidden(state: State) -> list[int]:
    remaining = list(state.drinks)
    for value in state.known:
        if value is not None:
            remaining.remove(value)
    return remaining


def _forecast(
    state: State, checks: int, full_hand: bool = False
) -> tuple[_Score, int | None]:
    pick = analyze(state)
    hidden = _hidden(state)
    value = state.known[pick["slot"]]
    possible = hidden if value is None else [value]
    mine = fmean(max(-state.player, v) for v in possible)
    total = sum(max(-state.opponent, v) for v in state.drinks)
    theirs = (total - fmean(max(-state.opponent, v) for v in possible)) / 2
    room = state.player_max - state.player
    target = state.opponent_max - state.opponent
    margin = theirs * room - mine * target
    now = _Score(1 - pick["loss"], pick["win"], 1 - pick["draw"], margin)
    if (
        not checks
        or len(set(hidden)) < 2
        or pick["win"] == 1
        or min(state.drinks) >= room
    ):
        return now, None

    slot = state.known.index(None)
    branches = []
    for value in hidden:
        known = list(state.known)
        known[slot] = value
        score, _ = _forecast(replace(state, known=tuple(known)), checks - 1)
        branches.append(score)
    later = _Score(*(fmean(column) for column in zip(*branches)))
    if checks == 1 and not full_hand:
        saved_check_value = 1 * target
        later = later._replace(margin=later.margin - saved_check_value)
    return (later, slot) if later > now else (now, None)


def _calm_gain(state: State, cards: list[str]) -> int:
    return max(min(state.player, 8 * n) - 3 * n for n in range(cards.count("冷静") + 1))


def _offer(
    state: State, cards: list[str], cost: int | None, coins: int, checks: int
) -> dict:
    low, middle, high = sorted(state.drinks)
    room = state.player_max - state.player
    target = state.opponent_max - state.opponent
    can_skip = "碎杯破局" in cards
    safe_finish = high < room and high >= target
    forecast, reveal = _forecast(
        replace(state, known=(None,) * 3), checks, len(cards) >= 6
    )
    danger = (
        not can_skip
        and (forecast.avoid_loss < 1 or forecast.avoid_draw < 1)
        and high >= room + _calm_gain(state, cards)
    )
    can_find_low = reveal is not None and low <= 1
    bad_mix = (middle >= 5 and low > 0 and not can_find_low) or (high <= 1 and low >= 0)
    reason = "接受这组酒，洗牌后优先选低度杯"
    if safe_finish:
        reason = "我方任一杯都能承受，对手有机会到上限"
    elif can_skip and middle >= 5:
        reason = "可用碎杯破局跳过饮酒，留下高度杯"
    elif can_find_low and not danger and middle >= 5:
        reason = "可查验寻找低度杯，争取把两杯高度酒留给对手"
    elif danger or (bad_mix and target > room):
        if cost == 0:
            return {
                "action": "mulligan",
                "title": "免费更改",
                "reason": "争取换到两杯低度搭配一杯高度",
            }
        if danger and middle >= room and cost is not None and cost <= coins:
            return {
                "action": "mulligan",
                "title": "更改酒单",
                "reason": f"至少两杯会让我方出局，可花 {cost} 点更换",
            }
        reason = "保留点数，洗牌后再按手牌和杯位决策"
    return {"action": "accept", "title": "就是它了", "reason": reason}


def _use(card: str, reason: str, slot: int | None = None) -> dict:
    action = {"action": "use", "card": card, "title": f"使用{card}", "reason": reason}
    if slot is not None:
        action["slot"] = slot
        action["title"] += f" · {'左中右'[slot]}杯"
    return action


def _play(state: State, cards: list[str], pick: dict, checks: int) -> dict | None:
    hidden = _hidden(state)
    cups = [hidden if value is None else [value] for value in state.known]
    chosen = pick["slot"]
    room = state.player_max - state.player
    target = state.opponent_max - state.opponent
    danger = max(cups[chosen]) >= room
    all_strong = min(state.drinks) >= 5
    all_bust = min(state.drinks) >= room

    skip_strong = all_strong and "碎杯破局" in cards
    if all_strong and "天堂地狱" in cards and not skip_strong:
        return _use("天堂地狱", "没有低度酒，争取把一杯变成水", chosen)
    if not (all_bust or skip_strong) and checks:
        _, reveal = _forecast(state, checks, len(cards) >= 6)
        if reveal is not None:
            return _use("查验", "揭示后更新杯位和剩余查验数，再决定是否继续", reveal)
    possible = cups[chosen]
    likely_strong = sum(value >= 5 for value in possible) * 2 >= len(possible)
    if "碎杯破局" in cards and (likely_strong or danger):
        weakest = min(range(3), key=lambda i: fmean(cups[i]))
        return _use("碎杯破局", "跳过自己喝酒，优先砸掉预计度数最低的一杯", weakest)
    gain = _calm_gain(state, cards)
    if danger and gain > 0 and min(state.drinks) < room + gain:
        return _use("冷静", "扣除上限损失后仍可增加余量，用完一张后重新评估")
    if "呕吐之吻" in cards and (all_strong or danger) and (len(cards) == 1 or all_bust):
        return _use("呕吐之吻", "转移本回合的醉酒度增量，会失去其余手牌")
    if not danger:
        others = [i for i in range(3) if i != chosen]
        total = sum(state.drinks) - max(cups[chosen])
        if (
            "错乱之钟" in cards
            and total >= min(target, 6 if target > room else 10)
            and all(min(cups[i]) > 0 for i in others)
        ):
            return _use("错乱之钟", "若对手喝剩下两杯，合计度数足以施压")
        if "恶魔的祝福" in cards:

            def benefit(i: int):
                finish = fmean(v < target <= 2 * v for v in cups[i])
                extra = fmean(min(v, max(0, target - v)) for v in cups[i])
                return finish, extra

            best = max(others, key=benefit)
            finish, extra = benefit(best)
            if min(cups[best]) > 0 and (finish or extra >= (3 if target > room else 5)):
                return _use("恶魔的祝福", "加倍另一杯的度数，自己避开那杯", best)
        if (
            "冷静" in cards
            and state.player + min(0, min(possible)) >= 8
            and (target > room or len(cards) >= 6)
        ):
            return _use("冷静", "现在能减满 8 度，扣除上限损失后净增 5 度余量")
    return None


def decide(raw: dict) -> dict:
    """Accept State fields plus phase, playable cards, reroll_cost and coins."""
    if not isinstance(raw, dict):
        raise TypeError("需要局面 JSON 对象")
    data = raw.copy()
    phase = data.pop("phase", "play")
    cards = data.pop("cards", [])
    cost = data.pop("reroll_cost", None)
    coins = data.pop("coins", 0)
    if phase not in ("offer", "play", "pick"):
        raise ValueError("phase 需要 offer、play 或 pick")
    if not isinstance(cards, list) or any(
        not isinstance(c, str) or not c.strip() for c in cards
    ):
        raise ValueError("cards 需要非空牌名组成的数组")
    if (
        type(coins) is not int
        or coins < 0
        or (cost is not None and (type(cost) is not int or cost < 0))
    ):
        raise ValueError("coins 和 reroll_cost 需要非负整数")
    state = State.parse(data)
    checks = min(2, max(cards.count("查验"), int(state.inspect)))
    state = replace(state, inspect=False)
    if phase == "offer":
        return _offer(state, cards, cost, coins, checks)
    pick = analyze(state)
    if phase == "play" and pick["win"] < 1:
        action = _play(state, cards, pick, checks)
        if action:
            return action
    return {key: pick[key] for key in ("action", "slot", "title", "reason")}
