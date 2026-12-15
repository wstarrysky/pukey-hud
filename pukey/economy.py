from collections import Counter

TAX_PER_CARD = 100
NEXT_RULE = 350


def tax_cost(coins: int, used: int = 0, *, budget: int | None = 0) -> float:
    """Utility cost of the next taxed card, after earmarking at most one future refresh."""
    spendable = coins - used * TAX_PER_CARD - min(NEXT_RULE, budget or 0)
    return 1.5 * 200 / max(200, spendable)


def _priority(s, offered, reserve, available):
    room = s["player_max"] - s["player"]
    target = s["opponent_max"] - s["opponent"]
    active = [
        card
        for card in s["hand"]
        if card and card["selectable"] and not card["sealed"] and card["required"] <= s["player"]
    ]
    cards = Counter(
        c["id"] for c in active if 9 not in offered or c["required"] + 20 <= s["player"]
    )
    # The proposal still shows the old hand. Neither a redraw (7) nor a
    # one-type seal (12) guarantees access to those cards after acceptance.
    types = {c["id"] for c in s["hand"] if c and c["selectable"] and c["id"] < 100}
    uncertain = 7 in offered or (
        12 in offered and (len(types) != 1 or not all(s["hand"]))
    )
    if uncertain:
        cards.clear()
    locate = cards[1] >= 2
    skip = bool(cards[6] or cards[9])
    # A usable calm lowers intoxication by up to 8 but also lowers the cap by 3.
    protected_room = room + (max(0, min(8, s["player"]) - 3) if cards[3] else 0)
    if s.get("level") in (4, 5) and s.get("goal") == "advance":
        if (s["level"] == 5 and offered - {None} == {1} and room <= 2
                and target > (20 if cards[5] else 10)
                and not types - {1, 2, 5} and not any(c and c["id"] >= 100 for c in s["hand"])):
            return NEXT_RULE, "双倍酒最低 2 度已足以出局，手牌不能免饮或同归，先换规则"
        if 17 in offered:
            return NEXT_RULE, "梵的祝福可能使本场上限减 10，平局重赛也会继承"
        if 6 in offered:
            return NEXT_RULE, "阿斯塔龙舌兰会让梵醉意减半并引入高风险酒杯"
        if (s["level"] == 5 and target > 50 and available - s["reroll_cost"] < 2 * NEXT_RULE
                and ((offered - {None} == {9} and room >= 12)
                     or (offered == {9, 15} and room >= 11 and cards[1]))):
            return None, "普通最高杯及宿醉仍可承受，后程较长，保留两次高危报价资金"
        if 13 in offered and 11 in offered and (locate or cards[1] and cards[2] or skip):
            return None, "末日决战的负杯可在反转时让梵增加醉意，保留定位或避险机会"
        if offered - {None} == {15} and (
            cards[3] + cards[6] + cards[9] >= 2 or room > 7
        ):
            return None, "仅有宿醉，当前余量或多张救急牌允许保留换规则资金"
        if (available - s["reroll_cost"] < NEXT_RULE and room > 10
                and (2 not in offered or (locate and 12 not in offered) or room > 20)):
            return None, "剩余容量仍充足，保留 350 枚用于梵的祝福或阿斯塔龙舌兰"
        if offered - {None} == {13} and available - s["reroll_cost"] < 2 * NEXT_RULE:
            return None, "单独反转不直接扣上限，预留后续高风险规则的资金"
        if 13 in offered and (target > 15 or 2 in offered) and 11 not in offered:
            return NEXT_RULE, "恶魔谕令可能拖长高上限对局，优先保留进攻机会"
        if offered - {None, 1, 2, 3, 4, 7, 8, 9, 11, 12, 13, 14, 15, 19}:
            return NEXT_RULE, "后期新规则尚未校准，优先规避上限损失或梵恢复"
        if 15 in offered and (room <= 12 or s["player_max"] <= 30):
            return NEXT_RULE, "宿醉可能增加饮酒负担，避免压缩临界余量"
    if (s.get("goal") in ("advance", "kiss") and s.get("level") == 3
            and not s.get("kiss_used") and 9 in types):
        if 7 in offered:
            return NEXT_RULE, "混沌诡计可能重抽晋级需要的呕吐之吻"
        if (12 in offered or 9 in offered) and room <= 5:
            return NEXT_RULE, "临近上限，封印或脑雾可能使呕吐之吻无法使用"
    if 9 in offered and room <= 5 and active and not cards:
        return NEXT_RULE, "脑雾封锁所有可用手牌，盲饮普通 5 度杯就会出局"
    if 8 in offered and not skip:
        # Only 5/9 offers have been observed. Inspection cannot lower the floor.
        if protected_room <= 5:
            return NEXT_RULE, f"殊死一搏已见最低 5 度，防护后仅余 {protected_room} 度，查验和双杯都不能避开"
        if protected_room <= 9 and not locate and target > 5:
            return NEXT_RULE, f"殊死一搏可能出现 9 度杯，余量 {protected_room} 度且无法可靠定位低杯"
    if 13 in offered:
        if 11 in offered and locate and room <= 9:
            return None, "恶魔谕令会让梵回血，但有两张查验，末日决战有机会找到水保命"
        if 2 in offered:
            return NEXT_RULE, "三倍叠加恶魔谕令，15 度可能让梵大幅恢复"
        if offered - {None} == {13} and room > 5 and target > 5:
            return 200, "恶魔谕令可能使梵恢复，双方仍有余量，优先留一次保命换规则"
        return NEXT_RULE, "恶魔谕令使梵喝正度数酒后恢复"
    if 2 in offered and not skip and (room <= 3 or (room <= 15 and not locate)):
        return NEXT_RULE, "三倍酒可能让我方出局，现有手牌难以稳住低度杯"
    if 2 in offered and 12 in offered and uncertain and room <= 24:
        return NEXT_RULE, (
            f"封印后未必能查验。若盲饮 15 度，最少只剩 {room - 15} 度余量，"
            "下轮可能无法承受 9 度杯"
        )
    if 2 in offered and not (skip or locate) and target > 15 and protected_room <= 15 + 5:
        return NEXT_RULE, (
            f"三倍酒若误饮 15 度，防护后只余 {protected_room - 15} 度，"
            "下轮可能连 5 度也承受不了，且当前无法可靠定位低杯"
        )
    if 14 in offered and target <= 5:
        if 2 in offered and locate and room > 3:
            return None, "三倍酒有机会让梵喝 15 度，越过终杯宣告的恢复区间"
        return NEXT_RULE, f"梵只差 {target} 度，终杯宣告会阻止普通酒直接取胜"
    if 9 in offered and active and not cards:
        return NEXT_RULE if room <= 5 else 200, "脑雾使当前可出的牌全部达不到门槛"
    if 11 in offered and locate and cards[2]:
        return None, "末日决战可用查验定位，再用双杯把高度酒留给梵"
    if 19 in offered:
        plays = min(2, cards[1]) + cards[8] + int(bool(skip or cards[2] or cards[5]))
        plays += int(bool(cards[3]) and s["player"] > 3)
        tax = min(3, plays) * TAX_PER_CARD
        if not tax:
            return None, "当前没有预计需要缴税的连招"
        after_tax = max(0, s["coins"] - tax)
        after_refresh = min(reserve, available - s["reroll_cost"])
        if after_refresh > after_tax:
            return (
                NEXT_RULE,
                f"估计连招税费可达 {tax} 枚，若换掉税可多留 {after_refresh - after_tax} 枚换规则资金",
            )
        return None, f"按现有连招估算税费可达 {tax} 枚，目前不值得专门换掉诡计税"
    if offered.intersection({7, 10, 17}):
        if 7 in offered:
            return 200, "混沌诡计可能等张重抽手牌，不能预支现有查验和防护"
        return 200, "按不利规则估计，具体损失未知"
    if 12 in offered and uncertain:
        return None, "封印可能只放行一种主动牌，暂不假设能定位或连招"
    if 2 in offered and locate:
        return None, "两张查验可帮助定位 3 度，争取让梵喝 15 度"
    return None, "当前没有明确的换规则收益"


def plan_rule(s, budget, paid):
    if s.get("mode") != "fair" or "cheat" in s:
        raise ValueError("换规则仅支持常规模式")
    if s["phases"] != ["SuggestChangeRules"]:
        return None
    cost = s["reroll_cost"]
    if not s["suggestion"] or type(cost) is not int or cost < 0:
        return None
    if budget is None:
        budget = 0
    if type(budget) is not int or budget < 0:
        raise ValueError("换规则预算需要非负整数")
    coins = s["coins"]
    offered = {s["suggestion"], s.get("partner")}
    urgent = s["player_max"] - s["player"] <= 5 or s["opponent_max"] - s["opponent"] <= 5
    available = min(budget, coins)
    uncertain = bool(offered.intersection({7, 10, 17}))
    reserve = min(NEXT_RULE, available) if not urgent or uncertain else 0
    limit, why = _priority(s, offered, reserve, available)
    swap = False
    if limit is None:
        explanation = "保留当前规则"
    elif cost and paid:
        explanation = "本回合已付费换过规则"
    elif cost > available:
        explanation = f"报价 {cost} 枚，最多可用 {available} 枚"
    elif cost > limit:
        explanation = f"报价 {cost} 枚，超过本次估值 {limit} 枚"
    elif cost and limit < NEXT_RULE and available - cost < reserve:
        explanation = f"报价 {cost} 枚，优先为后续换规则预留 {reserve} 枚"
    else:
        swap = True
        explanation = f"尝试花 {cost} 枚更换，余下预算 {budget - cost} 枚，新规则未知"
    return {
        "action": "mulligan" if swap else "accept",
        "title": "更换当前梵诡" if swap else "接受当前梵诡",
        "reason": f"{why}。{explanation}。持有 {coins} 枚，预算 {budget} 枚。",
    }
