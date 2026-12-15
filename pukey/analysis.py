"""Public observations and the exact alternatives sent to pilot and panel."""

from . import attack, campaign
from .combo import (
    BASE,
    BLESS,
    CARRY_FLOOR,
    CARRY_WEIGHT,
    CONTROL,
    MATCH_WEIGHT,
    PAIR,
    policy_fields,
    solve,
)
from .offer import pause
from .pilot import CARDS, ENGINE_ID, baseline_plan, discard_options, playable, second_cup

PHASES = {
    "PlayDrinkToBoard": "offer",
    "SelectGlassPlayer": "pick",
    "SelectTrickCard": "play",
    "SuggestChangeRules": "rules",
    "DrawCard": "discard",
}
NAMES = {v: k for k, v in CARDS.items()}


def _describe(s, phase):
    hand = []
    for card in s["hand"]:
        name = CARDS.get(card["id"], "未知牌") if card else "背面牌"
        base = card["required"] if card else None
        required = base + (20 if 9 in s["rules"] else 0) if card else None
        enabled = bool(
            card
            and card["selectable"]
            and not card["sealed"]
            and name in NAMES
            and not name.startswith("恶魔之肝")
            and not name.startswith("烂醉")
        )
        if not card:
            reason = "未公开"
        elif card["sealed"]:
            reason = "本回合被禁用"
        elif name.startswith("恶魔之肝"):
            reason = "被动减伤"
        elif name.startswith("烂醉"):
            reason = "被动增伤"
        elif name == "兴奋剂" and s.get("stimulant_used"):
            reason = "本回合已使用"
        elif not enabled:
            reason = "被动或未建模"
        elif 19 in s["rules"] and s.get("coins", 0) < 100:
            reason = "诡计税需要 100 枚硬币"
        elif s["player"] < required:
            reason = f"还差 {required - s['player']} 度"
        elif phase != "play":
            reason = "当前阶段不能出牌"
        else:
            reason = "可用"
        hand.append(
            {
                "name": name,
                "base_required": base,
                "required": required,
                "enabled": enabled,
                "usable": reason == "可用",
                "reason": reason,
            }
        )
    return hand


def _unknown(action, title, **more):
    return {
        "title": title,
        "action": action,
        "win": None,
        "loss": None,
        "draw": None,
        "ongoing": None,
        "score": None,
        "branches": [],
        "sequence": [title],
        **more,
    }


def partial_table_action(s):
    """One public check or a bounded drink, never a guessed menu."""
    if ((s.get("level") != 5 and not (s.get("observer") and s.get("level") in range(1, 5)))
            or s.get("mode") != "fair" or "cheat" in s or s.get("coin")
            or s.get("targeting") or s["phases"] not in (["SelectTrickCard"], ["SelectGlassPlayer"])
            or len(s["cups"]) != 3 or s.get("forced") or s["player_bust"] or s["opponent_bust"]):
        return None
    known = []
    dark = []
    for i, cup in enumerate(s["cups"]):
        if not cup["known"]:
            dark.append(i)
            continue
        value, scale = cup["alcohol"], cup.get("multiplier", 1)
        if (type(value) is not int or type(scale) not in (float, int)
                or not 1 <= scale <= 999 or int(scale) != scale):
            return None
        known.append((round(value * scale), i))
    rules = set(s["rules"])
    if (dark and (not known or min(known)[0] > 1) and s["phases"] == ["SelectTrickCard"]
            and 19 not in rules and any(c and c["id"] == 1 and playable(s, c) for c in s["hand"])):
        return dict(action="use", card="查验", slot=dark[0], title=f"使用查验 · {'左中右'[dark[0]]}杯",
                    reason="本轮酒单缺失，先免费查验，再根据公开结果重算。")
    # Ignore beneficial passive reductions. Reserve the entire possible rule 17
    # deduction and account for each hangover. A hidden card could be a passive.
    if not all(s["hand"]):
        return None
    untracked = s.get("takeover_untracked_pick")
    penalty = (2 if untracked else 1) * sum(c["id"] == 201 for c in s["hand"]) + (10 if 17 in rules else 0)
    ceiling = {(): 5, (1,): 10, (2,): 15, (3,): 5, (4,): 9}.get(tuple(sorted(rules)))
    if known:
        value, slot = min(known)
        why = f"已明杯为 {value} 度"
    else:
        # Only uniform public rule families have a usable bound. Never infer a
        # distribution, a position, or a safe ceiling for a mixed/special order.
        value = ceiling
        if value is None:
            return None
        slot = 0
        why = f"按当前规则最高 {value} 度检查余量"
    if untracked:
        if dark and ceiling is None:
            return None
        # The other cup could have been picked manually. Never rely on a
        # reduction, a successful skill, or a negative first drink to survive.
        value = max(value, 0) + max([0, *(v for v, i in known if i != slot),
                                    *([ceiling] if dark else [])])
        why += "，同时预留另一杯的余量"
    if max(0, s["player"] + value) + penalty >= s["player_max"]:
        return None
    return dict(action="pick", slot=slot, title=f"选{'左中右'[slot]}杯",
                reason=f"本轮酒单缺失，{why}，计入额外损耗后仍有余量。")


def _solver_input(state):
    hand = state["hand"]
    eligible = [
        c
        for c in hand
        if c["usable"]
        or (state["phase"] == "offer" and c["enabled"] and c["required"] <= state["player"])
    ]
    raw = {
        k: state[k]
        for k in (
            "phase",
            "player",
            "player_max",
            "opponent",
            "opponent_max",
            "lives",
            "coins",
            "horizon",
            "budget",
            "drinks",
            "rules",
            "bell_upgrade",
            "reroll_cost",
        )
    }
    raw.update(
        **policy_fields(state),
        calm_rank=state.get("calm_rank", 1),
        blessing_rank=state.get("blessing_rank", 1),
        bell_rank=state.get("bell_rank", 0),
        stimulant_used=state.get("stimulant_used", False),
        cards=[c["name"] for c in eligible],
        thresholds={c["name"]: c["required"] for c in eligible},
        reserve=[
            "封印被动" if c["name"].startswith(("恶魔之肝", "烂醉")) and c["reason"] == "本回合被禁用" else c["name"]
            for c in hand
            if c not in eligible
        ],
    )
    if state.get("mission"):
        raw["mission"] = state["mission"]
        raw["kiss_threshold"] = next(
            (c["required"] for c in hand if c["name"] == campaign.KISS and c["enabled"]), None
        )
    return raw


def report(s, deck=(), budget=None, *, depth=None, paid=False):
    if "attack" in s:
        with attack.use_attack(s["attack"]):
            return _report(s, deck, budget, depth=depth, paid=paid)
    return _report(s, deck, budget, depth=depth, paid=paid)


def _report(s, deck, budget, *, depth, paid):
    if s.get("mode") != "fair" or "cheat" in s:
        raise ValueError("决策和图谱只接受常规模式")
    policy_fields(s)
    phases = s["phases"]
    phase = PHASES.get(phases[0], "wait") if len(phases) == 1 else "wait"
    if s.get("targeting"):
        phase = "target"
    if phase == "discard" and not s.get("discard"):
        phase = "wait"
    if (
        s["player_bust"]
        or s["opponent_bust"]
        or any(p.startswith(("Bust", "GameOver", "Ending")) for p in phases)
    ):
        phase = "settlement"
    known = [c["alcohol"] if c.get("known") is True else None for c in s["cups"]]
    if len(known) != 3 or phase == "offer":
        known = [None] * 3
    drinks = sorted(s["deck"] if phase == "offer" else s["deck"] or deck)
    # Detect unlogged coin replacements against the ORIGINAL public menu.
    # Removing a revealed 9 to add 18 must not turn that same cup into
    # a second, unknown replacement (real17a, turn 4).
    transformed = list(s.get("transformed", []))
    if (not transformed and phase in ("play", "pick") and len(drinks) == 3
            and len(s["cups"]) == 3):
        if min(drinks) >= 5 and -3 in known:
            transformed = [known.index(-3)]
        elif not s["deck"]:
            transformed = [i for i, base in enumerate(known) if base in (-3, 9) and base not in drinks]
    for i, c in enumerate(s["cups"]):
        if len(s["cups"]) != 3 or known[i] is None or c.get("multiplier") in (None, 1, 1.0):
            continue
        base = known[i]
        known[i] = round(base * c["multiplier"])
        if i not in transformed and base in drinks:
            drinks.remove(base)
            drinks.append(known[i])
    drinks.sort()
    hand = _describe(s, phase)
    # A public challenge round identifies the goal, not the player's upgrades.
    challenge = s.get("level") == 5 and type(s.get("round")) is int and 1 <= s["round"] <= 99
    goal = s.get("goal", "advance" if challenge else "standard")
    auto_finish = depth is None
    if depth is None:
        # Include the allocation after looking up a cup and blessing it twice.
        # The previous three-card horizon stopped one action before the payoff.
        eligible = [c["name"] for c in hand if c["enabled"] and c["required"] <= s["player"]]
        setup = ("查验" in eligible and eligible.count(BLESS) >= 2 and PAIR in eligible)
        # Challenge 44: two checks may be needed to expose the high cup
        # before blessing it and taking both remaining cups.
        if (goal == "advance" and challenge and len(drinks) == 3
                and eligible.count("查验") >= 2 and BLESS in eligible and PAIR in eligible
                and (19 not in s["rules"] or s["coins"] >= 400)
                and s["opponent_max"] - s["opponent"] <= max(drinks) * (1 + s.get("blessing_rank", 1))):
            setup = True
        depth = 4 if phase in ("play", "offer") and setup else 3
    state = {
        k: s.get(k)
        for k in (
            "turn",
            "level",
            "round",
            "player",
            "player_max",
            "opponent",
            "opponent_max",
            "coins",
            "lives",
            "gauge",
            "rules",
            "reroll_cost",
            "suggestion",
            "partner",
            "focus",
        )
    }
    state.update(
        goal=goal,
        calm_rank=s.get("calm_rank", 1),
        blessing_rank=s.get("blessing_rank", 1),
        bell_rank=s.get("bell_rank", 0),
        bell_upgrade=s.get("bell_upgrade", True),
        control=s.get("control", CONTROL),
        carry_weight=s.get("carry_weight", CARRY_WEIGHT),
        carry_floor=s.get("carry_floor", CARRY_FLOOR),
        depth=depth,
        horizon=s.get("horizon", 0),
        match_weight=s.get("match_weight", MATCH_WEIGHT),
        low_probability=s.get("low_probability", 0.5),
        phase=phase,
        hand=hand,
        drinks=drinks,
        known=known,
        budget=budget,
        transformed=transformed,
        forced=s.get("forced"),
    )
    if "rescue_calm" in s:
        state["rescue_calm"] = s["rescue_calm"]
    aggressive = attack.enabled(state["match_weight"])
    if aggressive:
        state.update(attack=True, control=attack.CONTROL)
        if s.get("hold_setup"):
            state["hold_setup"] = True
            if s.get("chain_reserve"):
                state["chain_reserve"] = True
                if s.get("protect_combo"):
                    state["protect_combo"] = True
    if s.get("stimulant_used"):
        state["stimulant_used"] = True
    mission = campaign.objective(goal, s)
    if mission:
        state["mission"] = mission
        if mission == "marathon":
            state["carry_weight"] = max(state["carry_weight"], min(45, 18 + (99 - s["round"]) / 3))
    cards = [c["name"] for c in hand if c["usable"]]
    factors = [
        {"label": "我方余量", "value": f"{s['player_max'] - s['player']} 度"},
        {"label": "对方余量", "value": f"{s['opponent_max'] - s['opponent']} 度"},
        {"label": "可用手牌", "value": f"{len(cards)} / {len(hand)}"},
    ]
    result = {"decision": None, "options": [], "assumptions": []}
    if state.get("stimulant_used"):
        factors.append({"label": "兴奋剂", "value": "饮酒后抽肝牌，本轮不减伤"})
    if phase in ("play", "pick", "target") and len(s["cups"]) == 3:
        for i, c in enumerate(s["cups"]):
            if known[i] is not None and c.get("multiplier") not in (None, 1):
                factors.append({"label": f"{'左中右'[i]}杯 · 已生效倍率",
                                "value": f"{c['alcohol']} × {c['multiplier']:g} = {known[i]} 度"})
    if any(c["reason"] == "被动减伤" for c in hand):
        reduction = max(2 if c["name"] == "恶魔之肝" else 1 for c in hand if c["reason"] == "被动减伤")
        factors.append({"label": "恶魔之肝", "value": f"正增量减 {reduction} 度"})
    if phase in ("play", "pick") and len(drinks) == 3 and len(s["cups"]) == 3:
        raw = _solver_input(state)
        raw.update(known=known, transformed=transformed, forced=state["forced"])
        result = solve(raw, depth, auto_finish=auto_finish)
        depth = state["depth"] = result["options"][0].get("finish_depth", depth)
        draw = result["options"][0].get("refill")
        if draw:
            factors.extend([
                {"label": "预计下轮手牌 · 单饮", "value": f"{draw['single'][2]:.2f} 张"},
                {"label": "双饮 · 独立补牌", "value": f"{draw['independent'][2]:.2f} 张"},
                {"label": "双饮 · 相近样本", "value": f"{draw['paired'][2]:.2f} 张"},
            ])
        if "重置一饮" in raw["cards"] and phase == "play" and mission != "charge":
            from .redraw import consider

            state["reset_used"] = bool(s.get("reset_used"))
            consider(state, raw, result, depth)
        state["table"] = result.pop("table")
        if state["lives"] in (0, 1) and all(o["loss"] >= 1 - 1e-10 for o in result["options"]):
            result["decision"] = pause("自动操作会在确认前暂停。")
        if not any(x is not None for x in known) and "恶魔的祝福" in cards:
            result["assumptions"].append("祝福暂时没有明杯目标。须先查验，才能在后续分支里使用。")
        extra = result.pop("speculative", [])
        if extra:
            result["assumptions"].extend(
                f"{x['title']} 仅试算。{x.get('reason', '')}" for x in extra
            )
            result["options"].extend(extra)
        factors.extend(
            [
                {"label": "公开杯位", "value": f"{3 - known.count(None)} / 3"},
                {
                    "label": "连招搜索上限",
                    "value": f"{depth if phase == 'play' else 0} 张",
                },
                {"label": "额外前瞻", "value": str(state["horizon"]) + " 回合"},
                {"label": "候选数量", "value": str(len(result["options"]))},
            ]
        )
    elif phase in ("play", "pick") and not drinks and s.get("partial_table"):
        d = partial_table_action(s)
        state["partial_table"] = True
        result["decision"] = d
        if d:
            result["options"] = [{**_unknown(d["action"], d["title"]), **d}]
        result["assumptions"] = ["中途接管缺少原酒单，仅核对已公开的杯位和本轮风险，不估算胜率。"]
    elif phase == "discard":
        state.update(discard=s["discard"], marked=s["marked"])
        choices = discard_options(s)
        if mission == "charge":
            choices.sort(key=lambda o: bool(o.get("index") is not None
                         and (s["hand"][o["index"]] or {}).get("id") == 9))
        result["decision"] = choices[0] if choices else None
        result["options"] = [{**_unknown(o["action"], o["title"]), **o} for o in choices]
        result["assumptions"] = [
            "按整手估值，基础分相差 2 分内有 2 至 6 种留法时，保留当前公开限制，以 1/1/5、1/5/5 等权试算下一轮。",
            "与最佳试算分差的四分之一计入留牌修正，最多扣 2 分。真实酒单和抽牌未知。",
        ]
        factors.append({"label": "还需弃牌", "value": str(s["discard"] - len(s["marked"]))})
    elif phase == "rules":
        d = baseline_plan(s, drinks, budget=budget, paid=paid)
        result["decision"] = d
        cost = s["reroll_cost"]
        result["options"] = [
            _unknown("accept", "接受当前选项"),
            _unknown("mulligan", f"更换 · {cost if cost is not None else '?'} 枚"),
        ]
        factors.append({"label": "更换费用", "value": str(cost) if cost is not None else "未知"})
        factors.append(
            {
                "label": "候选规则编号",
                "value": " + ".join(str(s[k]) for k in ("suggestion", "partner") if s.get(k)),
            }
        )
        if d:
            result["options"].sort(key=lambda x: x["action"] != d["action"])
        result["assumptions"] = [
            "尽量预留 350 枚应对高危组合，效果不明确的规则不动用预留。新规则分布未知。"
        ]
    elif phase == "offer" and len(drinks) == 3:
        result = solve(_solver_input(state), depth, auto_finish=auto_finish)
        if mission:
            campaign.preserve_offer(result, state)
        cost = state["reroll_cost"]
        factors.append({"label": "更换费用", "value": str(cost) if cost is not None else "未知"})
        keep = next(o for o in result["options"] if o["action"] == "accept")
        swap = next(o for o in result["options"] if o["action"] == "mulligan")
        if "finish_depth" in keep:
            state["depth"] = keep["finish_depth"]
            factors.append({"label": "连招搜索上限", "value": f"{state['depth']} 张"})
        if goal == "advance" and s.get("level") in (4, 5):
            campaign.long_offer(result, state, keep, swap, paid)
        factors.append({"label": "保留酒单胜率", "value": f"{keep['win']:.1%}"})
        if "reference_score" in swap:
            factors.append({"label": "混合酒单试算均分", "value": f"{swap['reference_score']:.2f}"})
        if aggressive:
            factors.extend([
                {"label": "保留酒单 · 起手", "value": keep["sequence"][1]},
                {"label": "我方最高 / 梵最低", "value": f"{keep['player_worst']}° / {keep['opponent_floor']}°"},
                {"label": "安全施压", "value": f"{keep['safe_pressure']:.1%}"},
            ])
            if "attack_test" in swap:
                gain = swap["attack_test"]["score_gain"]
                factors.append({"label": "换酒分差 · 两组取低", "value": f"{gain:+.2f}"})
    else:
        result["assumptions"] = [
            {
                "target": "等待选择目标或抛币结果。",
                "settlement": "对局已结束，停止输入。",
                "wait": "状态尚未稳定，等待下一次更新。",
            }.get(phase, "缺少本回合公开酒单，暂不猜测杯位。")
        ]
    if phase in ("offer", "play", "pick"):
        factors.extend(
            [
                {"label": "续局估值", "value": "强进攻"} if aggressive else
                {"label": "整场模型权重", "value": f"{state['match_weight']:.0%}"},
                {"label": "梵选择较低杯", "value": f"{state['low_probability']:.1%}"},
            ]
        )
    version = attack.VERSION if aggressive else ENGINE_ID
    if state.get("hold_setup"):
        version = "attack-chain-v3" if state.get("chain_reserve") else attack.SETUP_VERSION
    if state.get("protect_combo"):
        version = "attack-redraw-v4"
    if result["options"] and result["options"][0].get("cap_floor") is not None:
        chosen = result["options"][0]
        if chosen["cap_drop_probability"] > 0 or 17 in state["rules"]:
            factors.extend([
                {"label": "本轮扣上限概率", "value": f"{chosen['cap_drop_probability']:.1%}"},
                {"label": "跨场预计损失", "value": f"{chosen['persistent_drop']:.2f}°"},
                {"label": "续局或重赛携带的规则损失", "value": f"{chosen['rule_exposure']:.2f}°"},
                {"label": "最差剩余容量", "value": f"{chosen['room_worst']:.0f}°"},
            ])
    if mission:
        factors.insert(0, {"label": "关卡目标", "value": campaign.NAMES[mission]})
        result["assumptions"].append("晋级偏好只调整策略分。胜负概率仍按当场规则计算，未推断持有的剧情道具。")
        version += "/" + mission
    return {**result, "source": "live", "engine_id": version, "state": state, "factors": factors}


def explain(raw, depth=None):
    if not isinstance(raw, dict) or raw.get("mode", "fair") != "fair" or "cheat" in raw:
        raise ValueError("试算只接受常规模式局面")
    if depth is None:
        depth = raw.get("depth")
    if "phases" in raw:
        return report(raw, raw.get("drinks", []), raw.get("budget"), depth=depth)
    phase = raw.get("phase", "play")
    if phase not in ("offer", "pick", "play", "discard"):
        raise ValueError("请使用酒单、出牌、弃牌或选杯阶段的局面")
    cards = raw.get("hand")
    rules = raw.get("rules", [])
    if cards is None:
        names = raw.get("cards", [])
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            raise ValueError("cards 应为牌名列表")
        if raw.get("inspect") and "查验" not in names:
            names = [*names, "查验"]
        cards = [
            {
                "name": n,
                "base_required": max(0, raw["thresholds"][n] - (20 if 9 in rules else 0))
                if n in raw.get("thresholds", {})
                else BASE.get(n, 0),
            }
            for n in names
        ]
    if not isinstance(cards, list) or any(
        not isinstance(c, dict) or not isinstance(c.get("name"), str) for c in cards
    ):
        raise ValueError("hand 需要带有 name 的手牌数组")
    hand = [
        {
            "id": NAMES.get(c["name"], 0),
            "required": c.get("base_required", BASE.get(c["name"], 0)) or 0,
            "selectable": c.get("enabled", True),
            "sealed": c.get("reason") == "本回合被禁用",
        }
        for c in cards
    ]
    known = raw.get("known", [None] * 3)
    if phase == "discard":
        raw = {**raw, "drinks": []}
        if (
            type(raw.get("discard")) is not int
            or not 1 <= raw["discard"] <= len(hand)
            or not isinstance(raw.get("marked", []), list)
        ):
            raise ValueError("弃牌需要指定 discard 数量和可选的已标记下标 marked")
    if len(known) != 3 or (phase != "discard" and len(raw["drinks"]) != 3) or len(hand) > 12:
        raise ValueError("局面需要三杯酒，最多 12 张牌")
    s = {k: raw[k] for k in ("player", "player_max", "opponent", "opponent_max", "drinks")}
    s.update(
        {
            k: raw.get(k)
            for k in (
                "level",
                "round",
                "turn",
                "lives",
                "gauge",
                "reroll_cost",
                "forced",
            )
        }
    )
    s.update(
        bell_upgrade=raw.get("bell_upgrade", False),
        calm_rank=raw.get("calm_rank", 1),
        blessing_rank=raw.get("blessing_rank", 1),
        bell_rank=raw.get("bell_rank", 0),
        **({"goal": raw["goal"]} if "goal" in raw else {}),
        kiss_used=raw.get("kiss_used", False),
        stimulant_used=raw.get("stimulant_used", False),
        **policy_fields(raw),
        horizon=raw.get("horizon", 0),
        mode="fair",
        discard=raw.get("discard"),
        marked=raw.get("marked", []),
        player_bust=False,
        opponent_bust=False,
        deck=raw["drinks"],
        coins=raw.get("coins", 0),
        phases=[next(k for k, v in PHASES.items() if v == phase)],
        rules=rules,
        hand=hand,
        cups=[{"known": x is not None, "alcohol": x} for x in known],
        transformed=raw.get("transformed", []),
    )
    return {**report(s, [], budget=raw.get("budget"), depth=depth), "source": "manual"}


def replay(path, publish=False, *, collect=False):
    import json
    from uuid import uuid4

    from .feed import emit

    text = path.read_text(encoding="utf-8-sig")
    rows = (
        [json.loads(line) for line in text.splitlines() if line.strip()]
        if path.suffix == ".jsonl"
        else json.loads(text)
    )
    if not isinstance(rows, list) or not rows:
        raise ValueError("需要非空局面数组或事件日志")
    changes = []
    ids = []
    timeline = []
    batch = uuid4().hex if publish else None
    compared = 0
    pending = None
    pair = None
    original_menu = {}
    for i, r in enumerate(rows):
        if "before" in r:
            raw = r["before"]
            previous = r.get("decision")
            frame = report(
                {
                    **raw,
                    **policy_fields(r.get("policy", {})),
                    "goal": r.get("goal", "standard"),
                    "calm_rank": r.get("calm_rank", 1),
                    "blessing_rank": r.get("blessing_rank", 1),
                    "bell_rank": r.get("bell_rank", 0),
                    "kiss_used": r.get("kiss_used", False),
                    "reset_used": r.get("reset_used", False),
                    "stimulant_used": r.get("stimulant_used", False),
                    "partial_table": r.get("partial_table", False),
                    "takeover_untracked_pick": r.get("takeover_untracked_pick", False),
                    "transformed": r.get("transformed", raw.get("transformed", [])),
                    "forced": r.get("forced", raw.get("forced")),
                },
                r.get("drinks", []),
                r.get("budget"),
                paid=r.get("paid", False),
            )
        else:
            raw = {
                **r,
                "phase": "play" if r.get("action") == "use" else r.get("phase", "pick"),
            }
            if r.get("cards") and type(r["cards"][0]) is int:
                raw["cards"] = [CARDS.get(cid, "未知牌") for cid in r["cards"]]
            frame = explain(raw)
            previous = r
        d = frame["decision"]
        state = frame["state"]
        turn_key = tuple(state.get(k) for k in ("level", "round", "turn"))
        if (
            pair
            and pair[0] == turn_key
            and (previous or {}).get("pair_step") == 2
            and state["phase"] == "pick"
            and "phases" in raw
            and (d or {}).get("action") != "pause"
        ):
            d = frame["decision"] = second_cup(raw, pair[1], frame)
        pair = None
        if (
            d
            and d["action"] == "pick"
            and "slots" in d
            and not d.get("pair_step")
            and r.get("key") == "ok"
        ):
            pair = turn_key, d
        if state["phase"] == "offer" or (
            turn_key not in original_menu and len(state["drinks"]) == 3
        ):
            original_menu[turn_key] = state["drinks"]
        if state["phase"] in ("play", "pick"):
            state["original_drinks"] = original_menu.get(turn_key, state["drinks"])
        # Only annotate the already computed replay. A later observation must
        # never go into the earlier solver call or be mistaken for a sure bet.
        if collect and pending and state["phase"] in ("play", "pick"):
            old_turn, old_frame, card, slot = pending
            if old_turn == turn_key and state["known"][slot] is not None:
                for option in old_frame["options"]:
                    if option.get("card") == card and option.get("slot") == slot:
                        for b in option.get("branches", []):
                            if b.get("revealed_value") == state["known"][slot]:
                                b["recorded"] = True
            pending = None
        if (
            collect
            and previous
            and previous.get("action") == "use"
            and previous.get("card") in ("查验", "天堂地狱")
            and previous.get("slot") in (0, 1, 2)
        ):
            pending = turn_key, frame, previous["card"], previous["slot"]
        if (
            previous
            and previous.get("action")
            and d
            and previous["action"] not in ("flip", "target")
        ):
            compared += 1
            if any(
                d.get(k) != previous.get(k) for k in ("action", "slot", "card", "index", "slots")
            ):
                changes.append(
                    {
                        "index": i,
                        "turn": raw.get("turn"),
                        "old": {
                            k: previous.get(k) for k in ("action", "slot", "card", "index", "slots")
                        },
                        "new": d,
                    }
                )
        if previous and previous.get("action"):
            original = previous.get("title") or (
                "选" + "左中右"[previous["slot"]] + "杯"
                if previous["action"] == "pick"
                else previous.get("card", previous["action"])
            )
            frame["factors"].insert(0, {"label": "原始决策", "value": original})
            frame["previous"] = original
        frame.update(source="replay", batch=batch, key=r.get("key"))
        if r.get("strategy_id"):
            frame["strategy_id"] = r["strategy_id"]
        if r.get("utc"):
            frame.update(utc=r["utc"], elapsed=r.get("elapsed"), run=r.get("run"), seq=r.get("seq"))
        if r.get("engine_id"):
            frame["recorded_engine_id"] = r["engine_id"]
        if r.get("observed"):
            frame["factors"].insert(
                0, {"label": "记录方式", "value": "只读采样，未记录玩家实际按键"}
            )
        if r.get("stop"):
            frame.update(stop=r["stop"], outcome=r.get("outcome"))
            if r.get("pause_reason"):
                frame["pause_reason"] = r["pause_reason"]
        if publish:
            ids.append(emit(frame)["id"])
        if collect:
            timeline.append({**frame, "id": i + 1})
    result = {
        "frames": len(rows),
        "compared": compared,
        "changed": changes,
        "published": publish,
    }
    if publish:
        result["ids"] = ids
    if collect:
        result["timeline"] = timeline
    return result
