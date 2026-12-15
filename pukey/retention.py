"""Rank complete retained hands before the next deal. Scores are heuristic utility."""

from copy import deepcopy
from functools import lru_cache
from itertools import combinations

from .combo import BASE, solve

_WINDOW = 2.0
_MAX_HANDS = 6


def _values(s):
    # Use remaining margins rather than the turn number. The last drink menu
    # belongs to the previous turn and must not be treated as the next deal.
    room = s["player_max"] - s["player"]
    target = s["opponent_max"] - s["opponent"] + 10 * (14 in s["rules"])
    danger = room <= 5
    finish = target <= 9
    attack = 0.25 if 13 in s["rules"] else 1 + 0.7 * finish
    values = {
        "查验": 8 + 2 * danger,
        "双杯双饮": (1 if danger else 2.5) + 2 * (11 in s["rules"]),
        "冷静": (1 if finish else 3) + (7 if danger else 1 if room <= 9 else 0),
        "恶魔的祝福": 1.5 * attack,
        "错乱之钟": 4 * attack,
        "碎杯破局": (5 if finish else 8) + 6 * danger,
        "兴奋剂": 0.8 if finish else 1.5 if danger else 3.5,
        "天堂地狱": 4,
        "呕吐之吻": 5 + 4 * danger + 4 * finish,
        "重置一饮": 0.8 if finish else 1.5,
    }
    pairs = {
        ("查验", "双杯双饮"): 2.5,
        ("查验", "恶魔的祝福"): 3 * attack,
        ("查验", "错乱之钟"): attack,
        ("天堂地狱", "双杯双饮"): 1,
        ("天堂地狱", "恶魔的祝福"): attack,
    }
    return values, pairs, danger, finish


def _availability(s, card, name, urgent):
    # A sealed card or a temporary fog may clear before the next deal.
    need = card.get("required", BASE[name])
    if need >= s["player_max"] or (name == "冷静" and s["player_max"] <= 3):
        return 0
    gap = max(0, need - s["player"])
    value = 1 / (1 + (gap**2 if urgent else gap / 6))
    if card.get("sealed") or (9 in s["rules"] and need + 20 > s["player"]):
        value *= 0.4 if urgent else 0.75
    if not card.get("selectable", True):
        value *= 0.5
    return value


def _score(kept, cards, values, pairs, low_funds, *, chain=False, liver=False):
    # Higher quality copies take the early slots. Two checks can identify
    # a whole three-cup layout. Additional copies mostly insure later turns.
    copies = {}
    for i in kept:
        if i in cards:
            name, quality = cards[i]
            copies.setdefault(name, []).append(quality)
    base = 0
    for name, qualities in copies.items():
        qualities.sort(reverse=True)
        for n, quality in enumerate(qualities):
            # Protect both useful checks and reusable survival tools before
            # stockpiling copies of finishers which end the card phase.
            repeat = {"查验": 0.9, "冷静": 0.15, "碎杯破局": 0.65, "呕吐之吻": 0}.get(name, 0.3)
            weight = 1 if n == 0 else repeat * 0.25 ** (n - 1)
            base += values[name] * quality * weight

    combined = 0
    for (a, b), bonus in pairs.items():
        if a in copies and b in copies:
            combined += bonus * min(copies[a][0], copies[b][0])
    # Under the 100-coin tax, discount reliance on long sequences.
    parts = {
        "单牌与重复收益": round(base, 3),
        "组合收益": round(combined, 3),
        "诡计税折扣": -round(combined * 0.75, 3) if low_funds else 0,
    }
    if chain:
        # A second blessing can enhance the same revealed cup. Value the
        # second copy only with a way to locate a cup, never a third stack.
        copies_of_boost = copies.get("恶魔的祝福", [])
        reveal = max(copies.get("查验", [0])[0], copies.get("天堂地狱", [0])[0])
        if len(copies_of_boost) >= 2 and reveal and not low_funds:
            control = max(copies.get("双杯双饮", [0])[0], copies.get("错乱之钟", [0])[0])
            parts["二次祝福与定位"] = round((1.5 + control) * min(copies_of_boost[1], reveal), 3)
        if liver and len(copies.get("兴奋剂", [])) > 1:
            parts["已有肝时重复兴奋剂折扣"] = -round(.2 * values["兴奋剂"] * copies["兴奋剂"][1], 3)
    return parts


@lru_cache(maxsize=256)
def _next_turn(player, cap, opponent, opponent_max, lives, coins, rules, low_probability, hand):
    raw = {
        "player": player,
        "player_max": cap,
        "opponent": opponent,
        "opponent_max": opponent_max,
        "lives": lives,
        "coins": coins,
        "rules": list(rules),
        "cards": [name for name, need in hand if need is not None],
        "thresholds": {name: need for name, need in hand if need is not None},
        "reserve": [name for name, need in hand if need is None],
    }
    if low_probability != 0.5:
        raw["low_probability"] = low_probability
    scenarios = []
    for drinks in ([1, 1, 5], [1, 5, 5]):
        top = solve({**raw, "drinks": drinks}, depth=3)["options"][0]
        fields = ("title", "score", "win", "loss", "draw", "player_after", "opponent_after")
        scenarios.append({"drinks": drinks, **{k: top[k] for k in fields}})
    return {"score": sum(o["score"] for o in scenarios) / 2, "scenarios": scenarios}


def _project(s, plans, names, low_probability):
    visible = []
    for card in s["hand"]:
        if not card or card.get("sealed"):
            visible.append(("不可用", None))
            continue
        name = names.get(card["id"], "未知牌")
        need = None
        if name in BASE and card.get("selectable", True):
            required = card.get("required", BASE[name]) + 20 * (9 in s["rules"])
            if required <= s["player"]:
                need = required
        visible.append((name, need))
    cutoff = max(plan[0] for plan in plans) - _WINDOW
    groups = {
        kept: tuple(sorted((visible[i] for i in kept), key=lambda p: (p[0], p[1] is None, p[1])))
        for score, _, kept, _ in plans
        if score >= cutoff
    }
    hands = set(groups.values())
    if not 2 <= len(hands) <= _MAX_HANDS:
        return {}
    projections = {
        hand: _next_turn(
            s["player"],
            s["player_max"],
            s["opponent"],
            s["opponent_max"],
            s.get("lives"),
            s["coins"],
            tuple(sorted(s["rules"])),
            low_probability,
            hand,
        )
        for hand in hands
    }
    return {kept: projections[hand] for kept, hand in groups.items()}


def rank_discards(s: dict, *, lookahead=False, low_probability=0.5) -> list[dict]:
    """For each visible unmarked index, choose its best legal completion.

    The returned discard_indices include marks already made. Indices refer to
    the original hand. Confirmation is a separate caller action. With
    lookahead, compare up to six distinct near-ties on ordinary mixed menus.
    """
    from .pilot import CARDS

    if s.get("mode", "fair") != "fair" or "cheat" in s:
        raise ValueError("留牌只接受常规模式局面")
    hand, marked, count = s["hand"], s.get("marked", []), s["discard"]
    if (
        not isinstance(marked, list)
        or not 0 < len(hand) <= 12
        or type(count) is not int
        or not len(marked) < count <= len(hand)
    ):
        return []
    if any(type(i) is not int or not 0 <= i < len(hand) or not hand[i] for i in marked):
        return []
    if len(set(marked)) != len(marked):
        return []
    values, pairs, danger, finish = _values(s)
    rescue = (s.get("level") == 5 and s.get("goal") == "advance"
              and 5 < s["player_max"] - s["player"] <= 9
              and s["opponent_max"] - s["opponent"] > 20
              and len(hand) - count >= 4
              and all(c and c["id"] in (1, 2, 3, 5) for c in hand))
    cards = {}
    for i, card in enumerate(hand):
        if card and i not in marked and (name := CARDS.get(card["id"])) in values:
            cards[i] = name, _availability(s, card, name, danger or finish)
    low_funds = 19 in s["rules"] and s["coins"] < 200
    chain = s.get("chain_reserve") and not danger and not finish and 13 not in s["rules"]
    liver = any(c and c["id"] in (101, 102) and not c.get("sealed") for c in hand)
    plans = []
    for extra in combinations(cards, count - len(marked)):
        dropped = sorted([*marked, *extra])
        kept = tuple(i for i in range(len(hand)) if i not in dropped)
        parts = _score(kept, cards, values, pairs, low_funds, chain=chain, liver=liver)
        if rescue and any(hand[i]["id"] == 3 for i in kept):
            parts["长局预留一张救急牌"] = 2
        if any(hand[i] and hand[i]["id"] == 10 for i in kept):
            from .redraw import RESET, weak_count

            names = [cards[i][0] for i in kept if i in cards]
            usable = [
                cards[i][0] for i in kept
                if i in cards and hand[i].get("selectable", True) and not hand[i].get("sealed")
                and hand[i].get("required", BASE[cards[i][0]]) + 20 * (9 in s["rules"]) <= s["player"]
            ]
            weak = weak_count(names, usable)
            if (RESET in usable and len(names) >= 4 and weak >= 2
                    and 2 * weak >= len(names) - 1 and not finish):
                parts["重置低效手牌"] = min(4, weak) * (0.5 if low_funds else 1)
        plans.append((round(sum(parts.values()), 3), dropped, kept, parts))
    projections = _project(s, plans, CARDS, low_probability) if lookahead and plans else {}
    peak = max((o["score"] for o in projections.values()), default=0)
    best = {}
    for score, dropped, kept, parts in plans:
        if kept in projections:
            gap = (projections[kept]["score"] - peak) / 4
            parts["下轮组合修正"] = round(max(-_WINDOW, gap), 3)
            score = round(sum(parts.values()), 3)
        for i in dropped:
            if i in marked:
                continue
            if i not in best or score > best[i][0]:
                best[i] = score, dropped, kept, parts

    ranked = []
    for i, (score, dropped, kept, parts) in sorted(best.items()):
        forecast = projections.get(kept)
        name = cards[i][0]
        names = [cards[j][0] for j in kept if j in cards]
        retained = "、".join(
            n + (f"×{names.count(n)}" if names.count(n) > 1 else "") for n in dict.fromkeys(names)
        )
        if forecast:
            why = f"下轮两种普通混合酒单试算均分 {forecast['score']:.2f}"
        elif name == "查验" and names.count("查验") >= 2:
            why = "常规酒单查两杯可推断第三杯，额外查验的留牌收益较低"
        elif name in names:
            why = f"已有同名{name}"
        elif danger:
            why = "我方余量不超过 5 度，优先防止出局"
        elif finish:
            why = "接近决胜，优先近期可用的牌"
        else:
            why = "按使用门槛、重复收益和组合效果评估整手"
        ranked.append(
            {
                "action": "discard",
                "index": i,
                "title": f"弃掉第 {i + 1} 张 · {name}",
                "reason": why + (f"。保留{retained}" if retained else ""),
                "discard_indices": dropped,
                "keep_indices": list(kept),
                "breakdown": parts,
                **({"next_turn": deepcopy(forecast)} if forecast else {}),
                "score": score,
            }
        )
    return sorted(ranked, key=lambda move: -move["score"])
