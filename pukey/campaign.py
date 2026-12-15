"""Public campaign objectives. No mission is inferred from hidden items or save flags."""

KISS = "呕吐之吻"


def calm_effect(player, fog, unlocked=1):
    """Refresh at each hypothetical play. Fog raises all grade thresholds."""
    effective = player - 20 * fog
    grade = min(unlocked, 1 + sum(effective >= n for n in (14, 26, 38)))
    return ((8, 3), (8, 2), (8, 1), (10, 1))[grade - 1]


def rule_cost(cap, after, carry_weight, carry_floor, continuing, replay):
    """Extra margin for a replay and low-cap tail, not a second full carry charge."""
    if cap == after:
        return 0
    floor_loss = max(0, carry_floor - after) - max(0, carry_floor - cap)
    # Future value already uses the lower cap on continuing paths.
    # A draw replays the entire battle with this cap. A win restores it.
    return (carry_weight * (cap - after) / cap + floor_loss) * (replay + 0.25 * continuing)
NAMES = {
    "keys": "赢下本关并检查钥匙",
    "overkill": "安全超醉 · 梵超过上限至少 10 度",
    "seek": "寻找呕吐之吻 · 优先抽取低度酒附加牌",
    "charge": "留住呕吐之吻 · 安全接近用牌门槛",
    "finish": "尽快安全取胜",
    "marathon": "挑战模式 · 保留跨场资源",
}


def objective(goal, s):
    if goal == "standard":
        return ""
    level, n = s["level"], s["round"]
    if (
        goal not in ("advance", "kiss")
        or type(level) is not int
        or level not in range(1, 6)
        or type(n) is not int
        or n < 1
    ):
        raise ValueError("无法识别本关决策目标")
    if goal == "kiss" and level != 3:
        raise ValueError("碎片路线仅用于主线 3")
    if level == 5:
        return "marathon" if n < 99 else "finish"
    if level == 4:
        return "finish"
    if level in (1, 2):
        return "keys"
    if s.get("kiss_used") or s.get("forced") == KISS:
        return "finish"
    if any(c and c["id"] == 9 for c in s["hand"]):
        return "charge"
    if goal == "kiss":
        return "seek"
    return "overkill" if n > 3 else "keys"


def bonus(state, board, effect, v, next_reward):
    """Only change utility. Leave the underlying probabilities and cap deltas intact."""
    mode = board.mission
    if not mode or v.loss + v.draw > 0 or board.cap < state.player_max:
        return 0
    margin = v.room_worst
    if mode in ("finish", "keys"):
        return 4 * v.win + 2 * v.forced_win
    if mode == "marathon":
        return 4 * v.forced_win + v.ongoing * min(2, max(0, margin - 5) / 8)
    if mode == "overkill" and v.opponent_floor >= state.opponent_max + 10:
        return 62
    if mode == "charge" and effect == KISS:
        return 70
    if margin < 7 and mode != "charge":
        return 0
    if mode == "overkill":
        # Hold an allocation combo when the ordinary finish would miss the room.
        held = board.hand + board.reserve
        setup = (
            7 * min(2, held.count("恶魔的祝福"))
            + 4 * ("双杯双饮" in held)
            + 1.7 * ("查验" in held)
        )
        if state.player < 22 and margin >= 18 and "恶魔的祝福" not in held:
            setup += min(7, max(0, v.player_after - state.player) * 1.1)
        if effect == "双杯双饮" and state.player < 24 and len(held) < 6:
            setup += 3
        return setup * v.ongoing - 29 * v.win
    if mode == "seek":
        return next_reward
    if (mode == "charge" and board.kiss_threshold is not None
            and state.player < board.kiss_threshold < board.cap and margin >= 2):
        return next_reward - 32 * v.win
    return 0


def next_bonus(state, board, cups, slot, effect, player):
    """Reward in one continuing layout, before weighting the rival's reply."""
    if board.mission == "seek":
        # A 1-degree cup is merely a chance to find the special drink. No peek.
        if effect == "碎杯破局" or state.player_max - state.player < 12:
            return 0
        if effect == "双杯双饮":
            return 4 * sum(x == 1 for j, x in enumerate(cups) if j != slot)
        return 4 * int(cups[slot] == 1)
    if board.mission == "charge" and board.kiss_threshold is not None:
        need = board.kiss_threshold
        # Do not approach a threshold which cannot be reached before busting.
        if not state.player < need < board.cap or player > board.cap - 2:
            return 0
        # Pace toward the threshold as the rival nears the finish. An early
        # Kiss risks a hand clear and leaves little room for the rest of the game.
        remaining = state.opponent_max - state.opponent
        target = need - max(0, remaining - 11) * 0.43
        gain = min(target, player) - min(target, state.player)
        excess = max(0, player - max(target + 2, state.player))
        reaches = need <= player <= board.cap - 2
        access = 46 if reaches and remaining <= 16 and not board.stimulant else 0
        pace = min(36, gain * (5 if remaining <= 21 else 3)) - 2 * excess
        return pace + access
    return 0


def long_offer(result, state, keep, swap, paid):
    """Use a fresh public menu only when it can improve a long match."""
    cost = state["reroll_cost"]
    menu = state["drinks"]
    room = state["player_max"] - state["player"]
    target = state["opponent_max"] - state["opponent"]
    rules = set(state["rules"])
    if (state.get("mission") == "marathon" and rules == {1} and room <= 2
            and set(menu) <= {2, 10} and keep["loss"] >= 1 - 1e-9
            and all(c["name"] in ("查验", "错乱之钟", "双杯双饮") for c in state["hand"])
            and target > (20 if any(c["name"] == "错乱之钟" for c in state["hand"]) else 10)):
        reason = "双倍酒最低 2 度，连钟命中也不能同归。保留硬币和挑战重试机会。"
        result["decision"] = {"action": "pause", "title": "暂停 · 双倍酒无安全路线", "reason": reason}
        return
    water_finish = rules == {3} and 0 < target <= 5 and min(menu) > 0 and keep["win"] >= .5
    unsafe_nine = (rules == {4} and room <= 9 and 1 in menu and keep["room_worst"] >= 3
                   and sum(c["name"] == "查验" and c["enabled"] and c["required"] <= state["player"]
                           for c in state["hand"]) < 2)
    if (state.get("mission") == "marathon" and cost == 0 and (water_finish or unsafe_nine)
            and not keep["loss"] and not keep["draw"] and not keep["persistent_drop"]):
        # 5-12 T9. The ordinary 1/5 replacement set omits water altogether.
        for key in ("reference_score", "stress_score", "scenarios"):
            swap.pop(key, None)
        reason = ("刷新可能出现两杯 9 度。优先保留当前不扣上限的安全酒单。" if unsafe_nine else
                  "换酒可能出现三杯水。当前无出局风险且至少有一半机会结束对局，保留酒单。")
        swap["reason"] = reason
        result["assumptions"] = ["特殊酒单换酒分布未知，不套用普通酒单的均分。"]
        result["options"] = [keep, swap]
        result["decision"] = {"action": "accept", "title": keep["title"], "reason": reason}
        return
    if (not rules and cost == 0 and menu == [1, 5, 5] and room > 10
            and 5 < target <= 13 and keep["loss"] + keep["draw"] == 0):
        result["options"] = [keep, swap]
        result["decision"] = {"action": "accept", "title": keep["title"],
                              "reason": "己方仍能承受两杯 5 度，先争取在首次换规则前结束短局。"}
        return
    if (rules == {6, 17} and room == 1 and min(menu) > 0
            and keep["draw"] >= 0.5 - 1e-9 and keep["ongoing"] == 0 and keep["win"] == 0
            and any(c["name"] == KISS and c["enabled"] and c["required"] <= state["player"]
                    for c in state["hand"])
            and not any(c["name"] in ("冷静", "碎杯破局", "天堂地狱") or
                        c["name"].startswith("恶魔之肝") for c in state["hand"])):
        result["options"] = [keep, swap]
        result["decision"] = {"action": "accept", "title": keep["title"],
                              "reason": "当前只能争取平局重赛，换掉两杯高度酒可能失去重赛机会。"}
        return
    if keep["win"] >= 1 - 1e-9 or result["decision"]["action"] == "mulligan":
        return
    reason = None
    if (state.get("mission") == "marathon" and rules == {4}
            and keep["loss"] >= 1 - 1e-9 and min(menu) >= room > 1
            and type(cost) is int and 0 < cost <= min(100, state["coins"], state["budget"] or 0)):
        reason = f"当前必败，地狱生命之水曾出现 1 度杯，用 {cost} 枚再换一次"
    elif (cost == 0 and len(set(menu)) == 1 and menu[0] in (1, 3) and 13 not in rules
            and 17 not in rules and target > 15 and room > 5 * menu[0] + 3):
        reason = "三杯均为低度酒，换取可把高度杯留给梵的组合"
    elif (keep["loss"] >= 0.3 and not paid and type(cost) is int
          and 0 <= cost <= min(120, state["coins"], state["budget"] or 0)
          and room > 1 and max(menu) >= room and min(menu) > 0):
        reason = f"保留有 {keep['loss']:.0%} 单独出局风险，用 {cost} 枚尝试换酒"
    if reason:
        swap.pop("executable", None)
        swap["reason"] = reason
        result["options"] = [swap, keep]
        result["decision"] = {"action": "mulligan", "title": swap["title"], "reason": reason}


def preserve_offer(result, state):
    """Keep a verified allocation when the projected floor reaches overkill."""
    if state["mission"] != "overkill" or result["decision"]["action"] != "mulligan":
        return
    keep = next(o for o in result["options"] if o["action"] == "accept")
    if (
        keep["loss"] + keep["draw"] == 0
        and keep["cap_after"] >= state["player_max"]
        and keep["opponent_floor"] >= state["opponent_max"] + 10
    ):
        result["options"].reverse()
        result["decision"] = {
            "action": "accept",
            "title": keep["title"],
            "reason": "现有酒单可保上限并确保超醉，保留组合。",
        }
