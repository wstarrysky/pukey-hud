from .model import State


def pause(reason):
    return {
        "action": "pause",
        "title": "暂停 · 保留最后一根蜡烛",
        "reason": "按当前模型，所有已计算路线都会让我方单独出局。" + reason,
    }


def _attack_offer(state, keep, refresh, cases, hold_setup=False):
    """Test the offer against two menu distributions using this exact hand."""
    def conservative(name):
        mixed = (cases[0][name] + cases[1][name]) / 2
        spread = (6 * mixed + cases[2][name] + cases[3][name]) / 8
        return min(mixed, spread)

    gain = conservative("score") - keep["score"]
    win = conservative("win")
    forced = conservative("forced_win")
    pressure = conservative("safe_pressure")
    refresh["attack_test"] = {"score_gain": gain, "win": win, "forced_win": forced,
                              "safe_pressure": pressure}
    if any(c["loss"] + c["draw"] > 1e-9 for c in cases):
        return False, "现有手牌可以安全处理这份酒单，换酒可能带来出局风险。"
    if keep["win"] > win + 1e-9 or keep["forced_win"] > forced + 1e-9:
        return False, f"保留本轮 {keep['win']:.0%} 的取胜机会，换酒未能稳定提高终结能力。"
    if (hold_setup and keep["player_worst"] <= state.player + 2
            and keep["opponent_floor"] >= state.opponent + 5
            and win <= keep["win"] + 1e-9 and forced <= keep["forced_win"] + 1e-9
            and conservative("opponent_floor") < keep["opponent_floor"] - 1e-9):
        return False, f"当前我方最多增加 2 度，梵至少升至 {keep['opponent_floor']:g} 度。换酒削弱保底且未提高终结机会。"
    if keep["safe_pressure"] >= 1 - 1e-9 and gain <= .25:
        return False, f"现有连招让我方最高 {keep['player_worst']} 度、梵最低 {keep['opponent_floor']} 度，保留酒单。"
    # Only one of the two mixed menus can beat their own mean. A tie must
    # not allow both directions of a reroll loop.
    if gain <= .25:
        return False, "按现有手牌试算，两种换酒分布均未显示足够稳定的得分提升。"
    return True, f"两种换酒分布下，手牌配合得分至少提高 {gain:.2f}，保守估计本轮取胜 {win:.0%}。"


def _finish_or_preserve(plan, cap, room):
    """A winning leaf does not need room for another drink."""
    if plan["loss"] or plan["draw"] or plan["cap_floor"] < cap:
        return False
    if plan["room_worst"] >= room or plan["forced_win"] >= 1 - 1e-9:
        return True
    branches = plan.get("branches", ())
    return (abs(sum(b["probability"] for b in branches) - 1) < 1e-9
            and all(_finish_or_preserve(b, cap, room) for b in branches))


def _compare(state, rules, lives, keep, refresh, forecast, aggressive=False, hold_setup=False,
             finish_ones=False):
    if keep["win"] >= 1 - 1e-10:
        return False, "当前方案能直接取胜。"
    if keep["loss"] >= 1 - 1e-10:
        return True, "当前方案会单独出局，先用免费机会再评估。"
    low, high = 1, 5
    if 11 in rules:
        low, high = -3, 9
    elif 2 in rules:
        low, high = 3, 15
    if 8 in rules or not set(state.drinks) <= {low, high}:
        return keep["loss"] > 0, "没有可靠的同类酒单，只在有单独出局风险时免费换酒。"

    current = sorted(state.drinks)
    late = (finish_ones and current == [1]*3 and state.player_max - state.player >= 6
            and lives in (0, 1) and keep["cap_floor"] == state.player_max)
    cases = []
    for menu in ([low, low, high], [low, high, high], [high] * 3, [low] * 3):
        plan = keep if menu == current else forecast(menu)
        if late:
            late = (plan["win"] + 1e-9 >= keep["win"]
                    and plan["forced_win"] + 1e-9 >= keep["forced_win"]
                    and _finish_or_preserve(plan, state.player_max, max(2, keep["room_worst"])))
        cases.append(
            {
                "drinks": menu,
                "next": plan["title"],
                **{
                    k: plan[k]
                    for k in (
                        "score",
                        "win",
                        "forced_win",
                        "safe_pressure",
                        "opponent_floor",
                        "loss",
                        "draw",
                        "player_worst",
                        "room_worst",
                        "player_after",
                        "opponent_after",
                    )
                },
            }
        )
    refresh["scenarios"] = cases
    reference = (cases[0]["score"] + cases[1]["score"]) / 2
    stress = (6 * reference + cases[2]["score"] + cases[3]["score"]) / 8
    refresh["stress_score"] = stress
    refresh["reference_score"] = reference
    risk = keep["loss"] + keep["draw"]
    if late and not risk and all(c["win"] > keep["win"] + 1e-9 for c in cases[:2]):
        return True, "两种混合酒单都提高当轮取胜机会。四种结果均安全且不降上限，所有续局分支余量不减。"
    if not risk and lives in (0, 1):
        for case in cases:
            if case["loss"] + case["draw"] or (
                case["room_worst"] <= 1 and case["room_worst"] < keep["room_worst"]
            ):
                return (
                    False,
                    (f"保留后最少还剩 {keep['room_worst']} 度余量。"
                     f"换到 {'/'.join(map(str, case['drinks']))} 时最少剩 {case['room_worst']} 度。"),
                )
    if risk and all(c["loss"] + c["draw"] == 0 for c in cases[:2]):
        return True, "两份混合酒单试算都能避免我方出局。"
    if aggressive and not risk:
        return _attack_offer(state, keep, refresh, cases, hold_setup)
    if not risk and abs(reference - keep["score"]) < 0.25:
        if max(c["player_worst"] for c in cases) > keep["player_worst"]:
            return False, "混合酒单分差不足 0.25，刷新可能增加我方最高醉意，保留已有方案。"
        return stress > keep["score"] + 1e-8, (
            f"混合酒单分差不足 0.25，比较含同度酒的均分 {stress:.2f} 与保留得分 {keep['score']:.2f}。"
        )
    reason = f"保留得分 {keep['score']:.2f}，两份混合酒单试算均分 {reference:.2f}。"
    return reference > keep["score"] + 1e-8, reason


def _free_finish(state, rules, keep, refresh, forecast):
    """Only trade a certain replay or expensive win for a dominating menu set."""
    if rules and set(rules) != {1}:
        return False
    low, high = (2, 10) if rules else (1, 5)
    if state.opponent_max - state.opponent > low or not set(state.drinks) <= {low, high}:
        return False
    win = keep["win"] >= 1 - 1e-9
    if not (win and keep["persistent_drop"] > 0 or keep["draw"] >= 1 - 1e-9):
        return False
    better = False
    cases = []
    for n in range(4):
        menu = [low] * (3 - n) + [high] * n
        p = keep if menu == sorted(state.drinks) else forecast(menu)
        if (p["loss"] > 0 or p["ongoing"] > 0 or p["cap_floor"] < keep["cap_floor"]
                or p["persistent_drop"] > keep["persistent_drop"] + 1e-9
                or win and p["win"] < 1 - 1e-9):
            return False
        better |= p["persistent_drop"] < keep["persistent_drop"] - 1e-9 if win else p["win"] > 0
        cases.append(dict(p, drinks=menu, next=p["title"]))
    if better:
        refresh["scenarios"] = cases
    return better


def evaluate(state: State, rules, lives, cost, forecast, *, aggressive=False, hold_setup=False,
             conserve=False, finish_ones=False):
    plan = forecast(sorted(state.drinks))
    label = f"换酒 · {cost} 枚" if cost is not None else "换酒 · 费用未知"
    refresh = {
        "action": "mulligan",
        "title": label,
        "sequence": [label],
        "branches": [],
        "score": None,
        "win": None,
        "loss": None,
        "draw": None,
        "ongoing": None,
    }
    assumptions = ["按均匀洗牌和当前手牌推演。换酒分布未知，未给更换行动填入胜率。"]
    swap = False
    if cost == 0:
        if conserve and _free_finish(state, rules, plan, refresh, forecast):
            swap = True
            reason = "梵喝最低杯也会出局。四种酒单均无单败且不增加上限损失，免费换酒有机会省冷静或将必平转为胜局。"
            assumptions.append("仅按无规则的 1/5 或单独双倍的 2/10 酒单穷举，同度酒也计入。")
        else:
            swap, reason = _compare(state, rules, lives, plan, refresh, forecast, aggressive,
                                    hold_setup, finish_ones)
        refresh["reason"] = reason
        if "reference_score" in refresh:
            assumptions.append(
                "按同一手牌分别推演四种酒单。当前安全时，混合酒单各半和计入同度酒的两种假设都需提高超过 0.25 分；保留可争胜的组合。"
                if aggressive else "两种混合酒单等权比较，分差不足 0.25 且当前安全时，先看最差醉意，再用高低杯独立等概率抽取的均分比较。"
            )
    else:
        reason = "换酒费用未知。" if cost is None else f"换酒要花 {cost} 枚，自动驾驶只免费换酒。"
        refresh.update(executable=False, reason=reason)

    keep = {k: v for k, v in plan.items() if k not in ("slot", "slots", "opponent_slot", "card")}
    keep.update(action="accept", title="接受酒单", sequence=["接受酒单", *plan["sequence"]])
    chosen = refresh if swap else keep
    decision = {
        "action": chosen["action"],
        "title": chosen["title"],
        "reason": reason
        + (
            "新酒单未知。"
            if swap
            else f"预计我方 {keep['player_after']:.1f} 度，梵 {keep['opponent_after']:.1f} 度。"
        ),
    }
    if cost != 0 and lives in (0, 1) and keep["loss"] >= 1 - 1e-10:
        decision = pause(reason)
    return {
        "decision": decision,
        "options": [refresh, keep] if swap else [keep, refresh],
        "speculative": [],
        "assumptions": assumptions,
    }
