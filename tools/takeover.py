"""Replan a user-requested handoff from public state. Never send keys here."""
from collections import Counter
from copy import deepcopy

from pukey import archive, pilot


class WaitForBoard(ValueError):
    """Keep the read-only probe alive until there is an unambiguous action."""


def stable(s):
    if s.get("mode") != "fair" or "cheat" in s:
        raise ValueError("只接管公开局面")
    if s.get("player_bust") or s.get("opponent_bust"):
        raise WaitForBoard("等待结算完成")
    if s.get("coin") and not (s["phases"] == ["SelectTrickCard"]
                              and s.get("targeting") == pilot.TARGETS["天堂地狱"]):
        raise WaitForBoard("等待抛币结束，不会重复确认")
    if not pilot._memory_ready(s):
        raise WaitForBoard("等待当前动画、酒单或规则报价完整显示")
    phase = s["phases"][0]
    if phase in ("PlayDrinkToBoard", "SuggestChangeRules"):
        if s.get("focus") not in ("NavButtonLeft", "NavButtonRight") or s.get("targeting"):
            raise WaitForBoard("等待报价按钮就绪")
    if phase in ("DrawCard", "SelectTrickCard") and not s.get("targeting"):
        if not s.get("focus") or not pilot._hand_key(s, {"action": "pick"}):
            raise WaitForBoard("等待手牌焦点稳定")
    if phase == "SelectGlassPlayer" or s.get("targeting"):
        if s.get("focus") or sum(bool(c.get("focus")) for c in s["cups"]) > 1:
            raise WaitForBoard("等待杯位焦点稳定")
    return phase


def boundary(s):
    phase = stable(s)
    if phase in ("SelectTrickCard", "SelectGlassPlayer"):
        table_context(s)
    elif s.get("targeting"):
        raise WaitForBoard("等待指定目标结束")
    return phase


def _unfocused(s):
    return dict(s, focus=None, cursor=None, cups=[dict(c, focus=False) for c in s["cups"]])


def _removed(old, hand):
    """A visible sequence of removals. Never infer a card from a hidden back."""
    if not all(old) or not all(hand):
        return None
    removed = []
    i = 0
    for card in old:
        if i < len(hand) and card == hand[i]:
            i += 1
        else:
            removed.append(card["id"])
    return removed if i == len(hand) else None


def _guard_confirmation(last, s):
    before = last.get("before") or {}
    if last.get("key") != "ok" or before.get("turn") != s["turn"]:
        return
    action = last["decision"]["action"]
    if before["phases"] == s["phases"]:
        # During the acceptance animation income can arrive before the menu closes.
        if action == "accept":
            raise WaitForBoard("已确认接受，等待游戏切换阶段")
        if action == "pick" and before["phases"] == ["SelectGlassPlayer"]:
            raise WaitForBoard("已确认选杯，等待饮用结果")
        if action in ("target", "flip") and s.get("targeting") and not (
                action == "target" and s.get("coin") and not before.get("coin")):
            raise WaitForBoard("已确认目标，等待牌效结算")
        if action == "pick" and before["phases"] == ["SelectTrickCard"]:
            raise WaitForBoard("已结束出牌，等待进入选杯")
        if action == "discard_ok" or action == "discard" and not pilot._acknowledged(last, s):
            raise WaitForBoard("等待弃牌确认结果")
        if action == "use" and before["hand"] == s["hand"] and not s.get("targeting"):
            raise WaitForBoard("已出牌，等待手牌更新")
        if action == "mulligan" and not pilot._acknowledged(last, s):
            raise WaitForBoard("已申请更换，等待价格或付款结果")
    if _unfocused(before) == _unfocused(s):
        raise WaitForBoard("上次确认的结果还不明确，等待局面变化")


def _pending(s, last):
    """Adopt an already-active effect without issuing another use/confirmation."""
    active = s.get("targeting")
    before = last.get("before") or {}
    action = last.get("decision") or {}
    card = action.get("card")
    if (active and active == pilot.TARGETS.get(card) and action.get("slot") in range(3)
            and all(before.get(k) == s.get(k) for k in ("turn", "round", "level", "rules", "player"))
            and _unfocused(before)["cups"] == _unfocused(s)["cups"]):
        if (action["action"] == "use" and last.get("key") == "ok" and not s.get("coin")
                and pilot.choose_key(before, action) == "ok"
                and _removed(before["hand"], s["hand"]) == [before["hand"][before["cursor"]]["id"]]):
            return action
        if action["action"] == "target" and active == before.get("targeting") and before["hand"] == s["hand"]:
            if last.get("key") in ("left", "right") and not s.get("coin"):
                return dict(action, action="use")
            if (last.get("key") == "ok" and card == "天堂地狱" and s.get("coin")
                    and not before.get("coin") and pilot.choose_key(before, action) == "ok"):
                return action
    if active == pilot.TARGETS["查验"] and pilot._target(s, None):
        return None  # The active check can select a remaining dark cup on its own.
    raise WaitForBoard("未核实当前牌效的目标，等待牌效或杯位变化")


def _fixed_selection(source, events, status, s, pid):
    """An interrupted pair has a fixed second slot. Do not replan it as a new drink."""
    if not events or s["phases"] != ["SelectGlassPlayer"] or s.get("targeting"):
        return None
    last = events[-1]
    forced = last.get("forced")
    if forced not in pilot.FORCED or last["before"]["turn"] != s["turn"]:
        return None
    # Check every receipt in this closed segment before allowing a continuation.
    if not (source / "timing.jsonl").is_file():
        raise WaitForBoard("缺少强制选杯的发送回执")
    archive._takeover_segment(source.resolve(), pid, (5, s["round"], s["lives"]), s)
    start = next((i for i in reversed(range(len(events))) if events[i]["key"] == "ok"), None)
    if start is None:
        return None
    confirmed = events[start]
    d = confirmed["decision"]
    second = (forced == pilot.PAIR and d.get("action") == "pick" and not d.get("pair_step")
              and confirmed.get("forced") == pilot.PAIR and len(d.get("slots", [])) == 2
              and d["slot"] == d["slots"][0])
    if not second and not (d.get("action") == "use" and d.get("card") == forced):
        return None
    first = confirmed["before"]
    deck = status["drinks"]
    if (first["turn"] != s["turn"] or len(deck) != 3 or first.get("targeting")
            or pilot.choose_key(first, d) != "ok" or len(first["cups"]) != 3):
        return None
    expected = _unfocused(first)
    if second:
        if len(s["cups"]) == 2:
            expected["cups"].pop(d["slot"])
    else:
        expected.update(phases=["SelectGlassPlayer"], hand=[
            c for i, c in enumerate(first["hand"]) if i != first["cursor"]])
        if 19 in first["rules"]:
            expected["coins"] -= 100
    if expected != _unfocused(s):
        return None
    for row in events[start:]:
        pick = row["decision"]
        if (row.get("pid") != pid or row["policy"] != status["policy"]
                or row.get("drinks") != deck or row.get("budget") != status["remaining_budget"]
                or row.get("transformed", []) != last.get("transformed", [])):
            return None
        if row is not confirmed and (row["key"] not in ("left","right") or row["forced"] != forced
                or pick.get("action") != "pick" or pick.get("slots") != d.get("slots")
                or (pick.get("pair_step") == 2) != second or _unfocused(row["before"]) != expected):
            return None
    ctx = dict(drinks=deck, forced=forced, turn=s["turn"],
               takeover_transformed=list(last.get("transformed", [])))
    if second:
        ctx["takeover_second"] = d
    return ctx


def table_context(s, last=None, status=None):
    """Reconstruct a live table from the last *committed* menu and visible effects.

    Never transfer cup positions from the offer animation or from another turn.
    With no history use only current reveals and the explicit partial-table planner.
    """
    from pukey.analysis import partial_table_action

    last = last or {}
    prev = last.get("before") or {}
    phase = s["phases"][0]
    picking = phase == "SelectGlassPlayer"
    if len(s["cups"]) != 3:
        raise WaitForBoard("等待双饮第二杯的原目标或完整杯列")
    target = s.get("targeting")
    pending = _pending(s, last) if target else None
    visible = [c["alcohol"] for c in s["cups"] if c["known"]]
    if any(type(v) is not int or abs(v) > 999 for v in visible):
        raise WaitForBoard("等待已公开杯的度数更新")
    same_turn = prev and all(prev.get(k) == s.get(k) for k in
                             ("level", "round", "turn", "rules", "lives", "opponent", "opponent_max"))
    action = last.get("decision") or {}
    accepted = (same_turn and prev["phases"] == ["PlayDrinkToBoard"]
                and last.get("key") == "ok" and action.get("action") == "accept"
                and prev["deck"] == last.get("drinks"))
    at_table = same_turn and prev["phases"] in (["SelectTrickCard"], ["SelectGlassPlayer"])
    removed = _removed(prev["hand"], s["hand"]) if accepted or at_table else None
    ctx = {}
    if pending:
        ctx["takeover_target"] = pending
    if picking and not same_turn:
        # At cold start the skill already used is not public. Only take one
        # action if even two drinks stay below the cap. Never replay this OK.
        ctx["takeover_untracked_pick"] = True
    elif picking:
        # Without the transition out of the hand, a single cup and an unfinished
        # double selection can have identical public cursors.
        if (removed is None or last.get("forced") or not set(removed) <= {1, 2, 3, 4, 5, 7, 8, 9}):
            raise WaitForBoard("等待核实单饮、双饮或强制选杯的起点")
        forced = [i for i in removed if i in (2, 5, 9)]
        if len(forced) > 1:
            raise WaitForBoard("无法唯一确定强制选杯效果")
        if 2 in forced and not (
                last["key"] == "ok" and action.get("action") == "use" and action.get("card") == pilot.PAIR
                and pilot.choose_key(prev, action) == "ok" and removed == [2]):
            raise WaitForBoard("尚未核实双饮第一杯的选择")
        if forced:
            ctx.update(forced=pilot.CARDS[forced[0]], turn=s["turn"])
    # A flip can replace a cup whose original value was never visible. Keep
    # the position mask instead of treating that value as part of the offer.
    changed = list(last.get("transformed", [])) if at_table else []
    old_menu = last.get("drinks", [])
    if (at_table and action.get("action") == "flip" and last.get("key") == "ok"
            and action.get("slot") in range(3) and not target and len(old_menu) == 3
            and s["cups"][action["slot"]]["alcohol"] in (-3, 9)):
        slot = action["slot"]
        old_menu = pilot._transform(prev, old_menu, slot, s["cups"][slot]["alcohol"], changed)
    deck = (status or {}).get("drinks") or []
    allowed = {1, 2, 3, 4, 5, 7, 9}
    if pending:
        allowed.update(i for i in (6, 8) if pending["card"] == pilot.CARDS[i])
    revealed = [c["alcohol"] for i, c in enumerate(s["cups"]) if c["known"] and i not in changed]
    if ctx.get("takeover_untracked_pick"):
        deck = []
    elif len(visible) == 3:
        deck = sorted(visible)
    elif (removed is None or not set(removed) <= allowed
          or len(deck) != 3 or deck != old_menu
          or not all(type(v) is int and abs(v) <= 999 for v in deck)
          or any(type(i) is not int or i not in range(3) or not s["cups"][i]["known"]
                 or s["cups"][i]["alcohol"] not in (-3, 9) for i in changed)
          or Counter(revealed) - Counter(deck)):
        deck = []
    elif changed:
        ctx["takeover_transformed"] = changed
    if not deck and not target and not partial_table_action(dict(s, **ctx)):
        raise WaitForBoard("尚无可核实的酒单、免费查验或安全杯位")
    # Once-only effects must not be bought or consumed again on a manual gap.
    ctx.update(drinks=list(deck),
               reset_used=bool(removed is None or (same_turn and last.get("reset_used"))),
               stimulant_used=bool(removed is None or 7 in removed or (same_turn and last.get("stimulant_used"))))
    return ctx


def replan(source, initial, status, s, pid):
    """Accept a new decision, never replay the last input or assume its effect."""
    old = archive._read(source)
    saved = old.get("after")
    n = initial["expected_round"]
    if (not initial.get("resume_safe_pick") or initial.get("expected_level") != 5
            or initial.get("expected_pid") != pid or not saved or old.get("decision") != status
            or status.get("stop") not in ("stopped", "waiting_for_input", "no_decision", "no_focus",
                                          "risk_review", "certain_loss", "limit")
            or s.get("level") != 5 or s.get("round") != n
            or any(saved.get(k) != s.get(k) for k in ("level", "round", "mode", "lives"))
            or s["turn"] < saved["turn"] or saved.get("player_bust") or saved.get("opponent_bust")
            or type(status.get("remaining_budget")) is not int
            or not 0 <= status["remaining_budget"] <= initial["budget"]
            or source.name[:-1] != f"real{n}" or not "a" <= source.name[-1] < "z"):
        raise ValueError("场次、生命、进程或预算与原记录不符，已保留原记录")
    events = list(archive._events(source))
    last = events[-1] if events else {}
    if (status.get("keys") != len(events) or last.get("decision") != status.get("last")
            or (last and (last.get("pid") != pid or last.get("policy") != status["policy"]))):
        raise ValueError("上一段操作记录不完整")
    phase = stable(s)
    advanced = s["turn"] > saved["turn"]
    same = _unfocused(saved) == _unfocused(s)
    last_action = (last.get("decision") or {}).get("action")
    fixed = _fixed_selection(source, events, status, s, pid)
    if not fixed:
        _guard_confirmation(last, s)
    if status["stop"] in ("risk_review", "certain_loss") and same:
        raise WaitForBoard("当前仍是风险暂停局面，等待你处理这一步")
    quote = phase in ("PlayDrinkToBoard", "SuggestChangeRules")
    deck = list(s["deck"]) if phase == "PlayDrinkToBoard" else []
    table = fixed or (table_context(s, last, status) if phase in ("SelectTrickCard", "SelectGlassPlayer") else {})
    if not table and s.get("targeting"):
        raise WaitForBoard("等待牌效结束")
    if phase == "DrawCard" and not pilot.discard_options(s):
        raise WaitForBoard("等待可核验的弃牌列表")

    # User actions don't refill the remaining allowance. A changed quote
    # cannot be treated as proof that another paid reroll is available.
    req = dict(initial, **status["policy"])
    req.pop("expected_round")
    for key in ("takeover_target", "takeover_untracked_pick", "takeover_transformed", "takeover_second",
                "turn", "forced"):
        req.pop(key, None)
    req.update(id=f"real{n}" + chr(ord(source.name[-1]) + 1),
               expected_checkpoint=deepcopy(s), budget=status["remaining_budget"], drinks=deck,
               reset_used=not advanced and last.get("reset_used", False),
               stimulant_used=not advanced and last.get("stimulant_used", False),
               takeover_paid=bool(quote and (s["reroll_cost"] > 0 or
                                    (not advanced and (last.get("paid") or last_action == "mulligan")))),
               takeover_previous=source.name, takeover_partial=not same)
    req.update(table)
    return req
