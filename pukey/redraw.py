"""Decide on a public, playable hand reset. Never observe future game draws."""

import json
from collections import Counter
from functools import lru_cache
from random import Random

from . import attack
from .combo import BASE, PAIR, solve
from .economy import tax_cost

RESET = "重置一饮"


def _protected(state, top):
    """Protect a playable line, not just a count of potentially useful cards."""
    if top["loss"] + top["draw"] > 1e-9 or top["carry_cost"] > 1e-9:
        return None
    own = top["player_worst"] - state["player"]
    rival = top["opponent_floor"] - state["opponent"]
    if own <= 2 and rival >= 5:
        return f"原手牌能保证梵至少增加 {rival:g} 度，我方最多增加 2 度。"
    if own <= -5 and rival >= 0:
        return f"现有组合保证我方至少降低 {-own:g} 度，梵不会降度。"
    return None


def weak_count(names, available):
    """Count unusable cards and surplus copies, leaving paired checks intact."""
    copies = Counter(available)
    useful = sum(
        min(n, 2 if k == "查验" else 1)
        for k, n in copies.items()
        if k != RESET
    )
    return len(names) - 1 - useful


@lru_cache(maxsize=12)
def _hands(size):
    from .sim import _POOL

    # Stress the historical pool against one with fewer inspections.
    rng = Random(620)
    return tuple(
        tuple(rng.choices(pool, k=size))
        for pool in (_POOL + (PAIR, PAIR), tuple(k for k in BASE if k != RESET))
        for _ in range(8)
    )


@lru_cache(maxsize=64)
def _forecast(serialized, count, depth, attack_mode=False):
    # The mode is also part of the cache key. Never reuse scores from the other engine.
    # Cursor navigation does not change the public position.
    raw = json.loads(serialized)
    samples = []
    for draw in _hands(count):
        trial = dict(raw, cards=[], thresholds={}, reserve=[])
        for name in draw:
            threshold = BASE[name] + 20 * (9 in raw["rules"])
            if threshold <= raw["player"]:
                trial["cards"].append(name)
                trial["thresholds"][name] = threshold
            else:
                trial["reserve"].append(name)
        samples.append(solve(trial, min(3, depth))["options"][0])
    return samples


def consider(state, raw, result, depth):
    if (
        state["phase"] != "play"
        or RESET not in raw["cards"]
        or not depth
        or state.get("forced")
        or state.get("reset_used")
    ):
        return
    cards = state["hand"]
    names = [c["name"] for c in cards]
    if any(name not in BASE for name in names):
        return
    top = result["options"][0]
    weak = weak_count(names, raw["cards"])
    count = len(names) - 1
    if count < 3 or weak < 2 or weak * 2 < count or top["forced_win"] >= 1 - 1e-9:
        return
    if 12 in state["rules"]:
        result["assumptions"].append("封印期间，重抽后能使用哪些牌尚未核实，暂不按全部解封估价。")
        return
    # Do not trade a safe play for an unsupported chance of finding a rescue.
    # Every draw can still ignore its new hand and take the same direct cup.
    direct = [o for o in result["options"] if o["action"] == "pick"]
    if not any(o["loss"] + o["draw"] == 0 for o in direct):
        return
    if "碎杯破局" in raw["cards"] or "呕吐之吻" in raw["cards"]:
        return
    taxed = 19 in state["rules"]
    if taxed and state["coins"] < 200:
        return
    protected = _protected(state, top) if state.get("protect_combo") else None
    draw_state = dict(raw, coins=state["coins"] - 100 * taxed)
    samples = _forecast(json.dumps(draw_state, sort_keys=True), count, depth, attack.enabled())
    n = len(samples)
    option = {
        k: sum(o[k] for o in samples) / n
        for k in top
        if k not in ("slot", "opponent_slot")
        and type(top[k]) in (int, float)
        and all(type(o.get(k)) in (int, float) for o in samples)
    }
    fee = tax_cost(state["coins"], budget=state["budget"]) if taxed else 0
    costs = [
        sum(o["score"] for o in group) / len(group) - fee
        for group in (samples[: n // 2], samples[n // 2 :])
    ]
    option.update(
        action="use",
        title="使用重置一饮",
        card=RESET,
        sequence=["使用重置一饮", "读取实际新手牌，再决定出牌或选杯"],
        player_worst=max(o["player_worst"] for o in samples),
        opponent_floor=min(o["opponent_floor"] for o in samples),
        room_worst=min(o["room_worst"] for o in samples),
        cap_floor=min(o["cap_floor"] for o in samples),
        score=min(costs),
        branches=[],
        redraw_scores=costs,
    )
    why = (
        f"余下 {count} 张中，{weak} 张暂不可用或重复。"
        f"两种假设牌池各试抽 {n // 2} 手，保守得分 {min(costs):.2f}，"
        f"原路线 {top['score']:.2f}。"
    )
    option["reason"] = why
    if protected:
        option["reason"] = protected + "保留现有组合。" + why
    result["speculative"] = [o for o in result["speculative"] if o.get("card") != RESET]
    result["assumptions"].append(
        why + "重抽分布未知，概率为样本均值，按两组较低均分决策。"
    )
    # Keep proven immediate finishes and avoid spending a resource on close ties.
    if (
        not protected
        and min(costs) > top["score"] + 0.5
        and option["win"] >= top["win"]
        and option["loss"] + option["draw"] == 0
        and option["rule_exposure"] <= top["rule_exposure"] + 1e-9
        and (not state.get("rescue_calm") or option["carry_cost"] == 0)
    ):
        result["options"].insert(0, option)
        result["decision"] = {
            "action": "use",
            "title": option["title"],
            "card": RESET,
            "reason": why,
        }
    else:
        if protected:
            result["decision"]["reason"] = protected + "保留现有组合，暂不重置。"
            result["assumptions"].append(protected + "重置收益来自抽样，不能保证抽回组合。")
        result["options"].append(option)
