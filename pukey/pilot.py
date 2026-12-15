import json
import time
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .combo import PAIR, policy_fields
from .store import Store

ROOT = Path(__file__).resolve().parents[1]
STOP = ROOT / ".local" / "STOP"
ENGINE_ID = "reserve-room-v1.3"

CARDS = {
    1: "查验",
    2: "双杯双饮",
    3: "冷静",
    4: "恶魔的祝福",
    5: "错乱之钟",
    6: "碎杯破局",
    7: "兴奋剂",
    8: "天堂地狱",
    9: "呕吐之吻",
    10: "重置一饮",
    101: "恶魔之肝 Lv.1",
    102: "恶魔之肝",
    201: "烂醉 Lv.1",
}


HAND_OK = "WB_ChoiseHandItem_Right"
FORCED = ("错乱之钟", "呕吐之吻", PAIR)
TIMEOUT = 12

# Times in seconds after key-up. These are bounds on *probes* of
# unchanged rows. A real transition is still processed on the next read.
TARGET_RECHECK = 5.25
PAIR_PROBE = 0.67
PACING_VERSION = "focus-v2"
TARGETS = {
    "查验": "GA_SkillEffect_SelectGlass_CheckGlassAlcohol_C",
    "恶魔的祝福": "GA_SkillEffect_SelectGlass_MultiplyAlcohol_C",
    "碎杯破局": "GA_SkillEffect_SelectGlass_RemoveGlass_C",
    "天堂地狱": "GA_SkillEffect_SelectGlass_ChangeDrinkByCoinflip_C",
}


def playable(s, c):
    return (
        c
        and c["selectable"]
        and not c["sealed"]
        and (19 not in s["rules"] or s.get("coins", 0) >= 100)
        and c["required"] + (20 if 9 in s["rules"] else 0) <= s["player"]
    )


def plan(s, deck):
    from .analysis import report

    return report(s, deck)["decision"]


def discard_options(s):
    from .retention import rank_discards

    marked, total = s["marked"], s["discard"]
    if (
        not isinstance(marked, list)
        or type(total) is not int
        or total <= 0
        or any(
            type(i) is not int or not 0 <= i < len(s["hand"]) or not s["hand"][i] for i in marked
        )
        or len(set(marked)) != len(marked)
        or len(marked) > total
    ):
        return []
    if len(marked) == total:
        return [{"action": "discard_ok", "title": "确认弃牌"}]
    return rank_discards(s, lookahead=True, low_probability=s.get("low_probability", 0.5))


def baseline_plan(s, deck, *, budget=None, paid=False):
    if s["mode"] != "fair" or "cheat" in s:
        raise ValueError("常规引擎拒绝作弊模式输入")
    phases = s["phases"]
    if len(phases) != 1:
        return None
    if phases == ["DrawCard"] and s.get("discard"):
        choices = discard_options(s)
        return choices[0] if choices else None
    if phases == ["SuggestChangeRules"]:
        from .economy import plan_rule

        return plan_rule(s, budget, paid)
    return plan(s, deck)


ACTIONS = {
    "PlayDrinkToBoard": {"accept", "mulligan"},
    "SuggestChangeRules": {"accept", "mulligan"},
    "DrawCard": {"discard", "discard_ok"},
    "SelectTrickCard": {"use", "pick", "target", "flip"},
    "SelectGlassPlayer": {"pick"},
}


def _hand_key(s, d):
    focus, current, hand = s["focus"], s.get("cursor"), s["hand"]
    if focus == HAND_OK:
        if current is not None:
            return None
    elif (
        type(current) is not int
        or not 0 <= current < len(hand)
        or not hand[current]
        or focus != f"card:{hand[current]['id']}"
    ):
        return None

    if d["action"] in ("discard_ok", "pick"):
        return "ok" if focus == HAND_OK else "right"
    if d["action"] == "discard":
        target = d["index"]
        if not (0 <= target < len(hand) and hand[target]) or target in s["marked"]:
            return None
    else:
        matches = [
            i for i, c in enumerate(hand) if playable(s, c) and CARDS.get(c["id"]) == d["card"]
        ]
        if not matches or ("slot" in d) != (d["card"] in TARGETS):
            return None
        target = current if current in matches else matches[0]
    if focus == HAND_OK:
        return "left"
    return "ok" if current == target else "right" if current < target else "left"


def choose_key(s, d):
    focus, action = s["focus"], d["action"]
    if s["player_bust"] or s["opponent_bust"] or len(s["phases"]) != 1:
        return None
    phase = s["phases"][0]
    if action not in ACTIONS.get(phase, ()):
        return None
    if d.get("card") == PAIR or "slots" in d:
        slots = d.get("slots", [])
        if (
            len(slots) != 2
            or any(type(i) is not int or i not in range(3) for i in slots)
            or len(set(slots)) != 2
            or d.get("opponent_slot") != 3 - sum(slots)
        ):
            return None
        if action == "pick" and phase != "SelectGlassPlayer":
            return None
    if action in ("target", "flip"):
        if not s["targeting"] or s["targeting"] != TARGETS.get(d.get("card")) or focus:
            return None
        if action == "flip":
            return "ok" if s["coin"] and d["card"] == "天堂地狱" else None
    elif s["targeting"]:
        return None
    if action in ("accept", "mulligan"):
        if focus not in ("NavButtonLeft", "NavButtonRight"):
            return None
        wanted = "Right" if action == "accept" else "Left"
        return "ok" if focus == "NavButton" + wanted else wanted.lower()
    if action in ("target", "pick") or "slot" in d:
        size = len(s["cups"])
        if d.get("slot") not in range(size) or (
            size != 3 and not (size == 2 and d.get("pair_step") == 2)
        ):
            return None
        known = s["cups"][d["slot"]]["known"] is True
        if (d.get("card") == "查验" and known) or (d.get("card") == "恶魔的祝福" and not known):
            return None
    if phase != "SelectGlassPlayer" and action != "target":
        return _hand_key(s, d)
    focused = [i for i, c in enumerate(s["cups"]) if c["focus"]]
    if focus or len(focused) > 1:
        return None
    if not focused:
        return None if d.get("pair_step") == 2 else "left"
    current, target = focused[0], d["slot"]
    return "ok" if current == target else "right" if current < target else "left"


def _retry_risk(s, frame):
    """Challenge lives are scarce. Reassess after revealing a cup, before drinking."""
    d = frame["decision"]
    if (not d or d.get("action") not in ("accept", "pick", "use")
            or frame["state"]["phase"] not in ("offer", "play", "pick")
            or not frame["options"]):
        return False
    loss = frame["options"][0].get("loss") or 0
    if s["level"] != 5:
        return s["lives"] <= 1 and loss >= .5
    if d.get("action") == "use" and d.get("card") == "查验" and 19 not in s["rules"]:
        return False
    if d["action"] == "accept" and 19 not in s["rules"]:
        seq = frame["options"][0].get("sequence", [])
        if len(seq) > 1 and seq[1].startswith("使用查验"):
            return False
    return loss > 0 if s["lives"] <= 1 else loss >= 1/3 - 1e-9


def _read(game):
    # A game object can disappear during a phase transition (real21b).
    # Discard the entire partial snapshot. Retry only the read, never input.
    for attempt in range(3):
        try:
            s = game.snapshot() if not attempt else game.snapshot(refresh=True)
            break
        except (OSError, ValueError) as exc:
            partial = getattr(exc, "winerror", None) == 299 or str(exc) == "无效游戏对象"
            if not partial or attempt == 2 or STOP.exists():
                raise
            time.sleep(0.04)
    if s["mode"] != "fair":
        raise ValueError("拒绝非公平数据")
    return {
        **s,
        "cups": [
            c if c["known"] is True else {**c, "known": False, "alcohol": None, "multiplier": None}
            for c in s["cups"]
        ],
    }


def _cursor(s):
    return s["focus"], s["cursor"], [i for i, c in enumerate(s["cups"]) if c["focus"]]


def _hand_repeat(event, s, key):
    """Only shorten a direction after the previous key moved exactly one card."""
    if (not event or key not in ("left", "right") or event["key"] != key
            or event.get("retry") or event.get("probe")
            or s["phases"] != ["SelectTrickCard"] or s["targeting"]):
        return False
    old = event["before"]
    i, j = old.get("cursor"), s["cursor"]
    return (type(i) is int and type(j) is int and j - i == (1 if key == "right" else -1)
            and 0 <= i < len(s["hand"]) and 0 <= j < len(s["hand"])
            and s["hand"][i] is not None and old["focus"] == f"card:{s['hand'][i]['id']}"
            and s["hand"][j] is not None
            and s["focus"] == f"card:{s['hand'][j]['id']}"
            and dict(old, cursor=j, focus=s["focus"]) == s)


def _target_retry_delay(event):
    if event.get("pacing") and event["decision"].get("card") in ("查验", "恶魔的祝福", "碎杯破局"):
        return TARGET_RECHECK
    return 2.5


def _acknowledged(event, s):
    before, d = event["before"], event["decision"]
    if s["turn"] != before["turn"]:
        return True
    action = d["action"]
    if event["key"] != "ok":
        if event.get("coin_probe"):
            # A previous coin widget can stay alive until the *next*
            # toss. A clean focus move proves the cup row owns navigation.
            moved = (event.get("prior_flip") and _cursor(before)[2] != _cursor(s)[2]
                     and before["turn"] == s["turn"] and before["hand"] == s["hand"])
            return ((not s.get("coin") or moved) and not s.get("focus")
                    and s.get("targeting") == TARGETS["天堂地狱"] and len(_cursor(s)[2]) == 1)
        if d.get("pair_step") == 2 and s["phases"] == before["phases"]:
            previous, current = _cursor(before)[2], _cursor(s)[2]
            if s["focus"] or len(current) != 1:
                return False
            if not previous and event.get("probe"):
                return True
            if len(previous) != 1:
                return False
            if len(s["cups"]) != len(before["cups"]):
                return len(s["cups"]) == 2
            return abs(current[0] - d["slot"]) < abs(previous[0] - d["slot"])
        return _cursor(s) != _cursor(before)
    if action == "pick" and "slots" in d and d.get("pair_step") != 2:
        # Wait for a visible transition. Never send the second confirmation
        # on the same unchanged three-cup cursor.
        return (
            s["phases"] != before["phases"]
            or len(s["cups"]) == 2
            or (len(s["cups"]) == 3 and _cursor(s)[2] != _cursor(before)[2])
        )
    if action == "mulligan":
        if before["reroll_cost"] and s["coins"] > before["coins"] - before["reroll_cost"]:
            return False
        return any(
            before[k] != s[k] for k in ("deck", "suggestion", "partner", "reroll_cost", "coins")
        )
    if action == "discard":
        return d["index"] in s["marked"]
    if action == "use":
        if "slot" in d:
            # A previous flip widget can outlive its effect. A new flip is
            # impossible until THIS use has sent a target confirmation.
            if d["card"] == "天堂地狱" and s.get("coin"):
                return False
            return s["targeting"] == TARGETS[d["card"]] and not s["focus"]
        if d["card"] in FORCED:
            return s["phases"] == ["SelectGlassPlayer"]
        if d["card"] == "冷静":
            return s["player_max"] < before["player_max"] and len(s["hand"]) < len(before["hand"])
        if d["card"] == "兴奋剂":
            i = before["cursor"]
            return (type(i) is int and (s["phases"] == ["SelectGlassPlayer"]
                    or (s["phases"] == ["SelectTrickCard"] and bool(s.get("focus"))))
                    and s["hand"] == before["hand"][:i] + before["hand"][i + 1:]
                    and not s.get("targeting"))
        if d["card"] == "重置一饮":
            return (s["phases"] == ["SelectTrickCard"] and not s.get("targeting")
                    and bool(s["hand"]) and all(s["hand"]) and s["hand"] != before["hand"]
                    and s["focus"] is not None)
        return len(s["hand"]) < len(before["hand"]) or s["phases"] != before["phases"]
    if action in ("target", "flip"):
        if action == "target" and d["card"] == "天堂地狱":
            return s["coin"] and s["targeting"] == TARGETS[d["card"]]
        if s["targeting"]:
            return False
        if d["card"] == "碎杯破局":
            return s["phases"] != before["phases"]
        if len(s["cups"]) != 3:
            return False
        cup = s["cups"][d["slot"]]
        if not cup["known"] or cup["alcohol"] is None:
            return False
        if d["card"] == "恶魔的祝福":
            return cup.get("multiplier") != before["cups"][d["slot"]].get("multiplier")
        return True
    return s["phases"] != before["phases"]


def _ms(start, end):
    return round((end - start) * 1000, 3)


def _utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _record_time(folder, row):
    with (folder / "timing.jsonl").open("a", encoding="utf8") as out:
        out.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")


def _resume_rules(folder, request, before, budget, pid):
    """Resume an explicitly requested, already paid rule acceptance, never a purchase."""
    from .archive import _events
    from .archive import _read as read_log

    name = request["resume_rules"]
    if (
        not isinstance(name, str) or not name.isalnum()
        or any(k in request for k in ("resume_pair", "resume_target", "forced"))
    ):
        raise ValueError("无效梵诡恢复参数")
    previous = folder.parent / name
    log = read_log(previous)
    result = log.get("decision") or {}
    last = next(reversed(list(_events(previous))), {})
    price = before.get("reroll_cost")
    if (
        result.get("stop") != "waiting_for_input" or result.get("remaining_budget") != budget
        or log.get("after") != before or last.get("before") != before
        or before.get("mode") != "fair" or "cheat" in before or "cheat" in last
        or before.get("phases") != ["SuggestChangeRules"] or not before.get("suggestion")
        or before.get("focus") != "NavButtonRight" or type(price) is not int or price <= 0
        or last.get("key") != "ok" or last.get("decision", {}).get("action") != "accept"
        or last.get("paid") is not True or last.get("budget") != budget
        or last.get("pid", pid) != pid
    ):
        raise ValueError("无法核对已付费的梵诡确认，请检查局面、价格及剩余预算")
    return True


def _memory_ready(s):
    """A complete public decision point, independent of which widget has focus."""
    if s.get("player_bust") or s.get("opponent_bust") or len(s["phases"]) != 1:
        return False
    phase = s["phases"][0]
    if phase in ("PlayDrinkToBoard", "SuggestChangeRules"):
        cost = s.get("reroll_cost")
        return (type(cost) is int and cost >= 0 and
                (len(s["deck"]) == 3 if phase == "PlayDrinkToBoard" else bool(s.get("suggestion"))))
    if phase == "DrawCard":
        return bool(s.get("discard")) and bool(s["hand"])
    return phase in ("SelectGlassPlayer", "SelectTrickCard") and len(s["cups"]) in (2, 3)


def _plan_identity(view, deck, budget, paid):
    # Only the navigation layer consumes focus. Everything else, including
    # marked cards, revealed values, policy and current price, invalidates it.
    public = dict(view, focus=None, cursor=None,
                  cups=[dict(c, focus=False) for c in view["cups"]])
    return public, tuple(deck), budget, paid


def _inspection_probe(s, d, previous, key, retry):
    """If a check opens on its target, prove input readiness without an OK."""
    if (not previous or not d or d.get("action") != "target" or d.get("card") != "查验"
            or s.get("targeting") != TARGETS["查验"] or len(s["cups"]) != 3
            or key != "ok" or _cursor(s)[2] != [d.get("slot")]):
        return None
    if retry and previous.get("inspection_probe") and previous["before"] == s:
        return previous["key"]
    if previous["key"] != "ok" or previous["decision"].get("action") != "use":
        return None
    for offset, direction in ((1, "right"), (-1, "left")):
        i = d["slot"] + offset
        if 0 <= i < 3 and not s["cups"][i]["known"]:
            return direction
    return None


def _initial_cup_probe(s, d, previous, key, retry):
    """The camera may still block the first OK on an already focused cup."""
    if (not previous or not d or key != "ok" or d.get("action") != "pick"
            or d.get("pair_step") or s["phases"] != ["SelectGlassPlayer"]
            or len(s["cups"]) != 3 or _cursor(s)[2] != [d.get("slot")]):
        return None
    if retry and previous.get("cup_probe") and previous["before"] == s:
        return previous["key"]
    prior = previous["decision"]
    opening = (prior.get("action") == "pick" or
               (prior.get("action") == "use" and prior.get("card") == PAIR))
    if (previous["key"] == "ok" and opening
            and previous["before"]["phases"] == ["SelectTrickCard"]
            and previous["before"]["turn"] == s["turn"]):
        return "right" if d["slot"] < 2 else "left"
    return None


def _safe_offer_after_probe(s, event, frame):
    """Only accept a risk-free, unchanged free offer after moving right."""
    if (not event or not event.get("probe") or event["key"] != "right"
            or event["decision"]["action"] != "mulligan"
            or s["phases"] != ["PlayDrinkToBoard"] or s["reroll_cost"] != 0
            or s["focus"] != "NavButtonRight"
            or dict(event["before"], focus="NavButtonRight") != s):
        return None
    for option in frame["options"]:
        if (option["action"] == "accept" and option.get("loss") == 0
                and option.get("draw") == 0 and option.get(
                    "room_worst", s["player_max"] - option.get("player_worst", s["player_max"])
                ) > 1):
            return {"action": "accept", "title": "接受酒单",
                    "reason": "免费换酒复核后酒单未变，保留当前酒单没有预计出局风险。"}
    return None


def _observe(game, battle, event, timing=None):
    # A changed counter alone does not mean a dialog has closed.
    start = stable_since = time.monotonic()
    # The offer data changes before the bottle animation accepts input again.
    # Never repeat a purchase. Selection retries require an unchanged
    # effect and a unique matching target, and are bounded to one per action.
    quiet = 0
    navigating = event and event["key"] in ("left", "right")
    pair = event and "slots" in event["decision"]
    unchanged = True
    same_hand = bool(navigating and event["before"]["phases"] in (["SelectTrickCard"], ["DrawCard"])
                     and not event["before"].get("targeting") and not event.get("probe"))
    if navigating and event["decision"].get("pair_step") == 2:
        quiet = 0.035
    if event and event["key"] == "ok":
        quiet = {
            "mulligan": 1.15,
            "target": 0.12,
            "flip": 0.15,
            "pick": 0.10,
            # During the camera zoom the target phase exists before it
            # accepts either direction. Wait for the selectable cup row.
            "use": 0.2 if event["decision"].get("card") in FORCED else 1.35,
            "accept": 0.12,
        }.get(event["decision"]["action"], 0.25)
        if pair and event["decision"]["action"] in ("use", "pick"):
            quiet = 0.045
            if event.get("pacing") and event["decision"]["action"] == "use":
                # In 43/44 opens the 48 ms probe failed. The next attempt
                # at ~359 ms moved focus. Keep checking for earlier changes.
                quiet = 0.30
    last = None
    settling_since = None
    refreshed_coin = False
    timeout = TIMEOUT
    level_retry_until = None
    while True:
        if STOP.exists():
            return last, "stopped"
        s = _read(game)
        if (s["level"], s["round"]) != battle:
            # In full02/17 the overlapping draw and rule widgets briefly
            # exposed the default story level. Never act on a mixed frame.
            if (battle == (5, s["round"]) and s["level"] == 1
                    and s["phases"] == ["DrawCard", "SuggestChangeRules"]):
                if level_retry_until is None:
                    level_retry_until = time.monotonic() + 1.2
                if time.monotonic() < level_retry_until:
                    time.sleep(.04)
                    continue
            return s, "round_changed"
        elapsed = time.monotonic() - start
        if (not refreshed_coin and elapsed >= .45 and event and event.get("coin_probe")
                and not event.get("prior_flip") and s.get("coin")
                and s.get("targeting") == TARGETS["天堂地狱"]):
            # 4-3 T22: a fresh reader no longer saw the old toss indicator.
            # Rebuild membership once. Never fabricate a clear flag or press OK.
            refreshed_coin = True
            if hasattr(game, "invalidate_objects"):
                game.invalidate_objects()
                last = None
                continue
        if event and s != event["before"]:
            unchanged = False
            if same_hand and any(s.get(k) != event["before"].get(k) for k in (
                "phases", "turn", "player", "opponent", "hand", "marked", "coins", "targeting",
            )):
                same_hand = False
        if {"Cheer", "SelectedGlassBoth"}.intersection(s["phases"]):
            timeout = max(timeout, 45)
        if (event and event["key"] == "ok" and s.get("coin")
                and event["decision"].get("action") == "use"
                and event["decision"].get("card") == "天堂地狱"):
            timeout = max(timeout, 25)
        if s != last:
            stable_since = time.monotonic()
        terminal = any(p.startswith(("Bust", "GameOver", "Ending")) for p in s["phases"])
        phases = s["phases"]
        eligible = len(phases) == 1 and phases[0] in ACTIONS
        acknowledged = eligible and (not event or _acknowledged(event, s))
        if timing is not None and (terminal or acknowledged):
            timing.setdefault("ready_ms", _ms(start, time.monotonic()))
        # The next screen can be visible for seconds before its concrete menu
        # and price exist. Keep measuring the same wait rather than repeatedly
        # asking the engine to decide on partial data or the previous menu.
        actionable = _memory_ready(s)
        if actionable and acknowledged and timing is not None:
            timing.setdefault("memory_ready_ms", _ms(start, time.monotonic()))
        if phases in (["PlayDrinkToBoard"], ["SuggestChangeRules"]):
            eligible = actionable
            if eligible and timing is not None and acknowledged:
                timing.setdefault("menu_ms", _ms(start, time.monotonic()))
        if settling_since is None and (terminal or s["player_bust"] or s["opponent_bust"]):
            settling_since = time.monotonic()
        if settling_since is not None:
            if terminal and time.monotonic() - stable_since >= 0.4:
                return s, "settlement"
            if time.monotonic() - settling_since >= TIMEOUT:
                return s, "settlement_pending"
        elif (acknowledged and actionable and same_hand and not pair and
              (s.get("focus") == HAND_OK or (s.get("focus") or "").startswith("card:"))):
            # Movement is visible in memory already. The independent pre-send
            # read below must still agree on the entire public snapshot.
            return s, None
        elif s == last:
            if eligible:
                # A second coin card can inherit the previous flip widget.
                # Require a fresh navigation receipt if the previous toss is still visible.
                if (event and event.get("coin_probe") and event.get("prior_flip")
                        and not acknowledged and event.get("coin_moves", 0) < 5
                        and phases == ["SelectTrickCard"] and not s["focus"]
                        and s.get("targeting") == TARGETS["天堂地狱"] and len(s["cups"]) == 3
                        and not _cursor(s)[2] and time.monotonic() - stable_since >= .38
                        and event["before"]["turn"] == s["turn"] and event["before"]["hand"] == s["hand"]):
                    return s, "probe_stale_coin"
                if (event and event.get("verify_coin") and event["key"] == "ok"
                        and not acknowledged and s.get("coin")
                        and s.get("targeting") == TARGETS["天堂地狱"]
                        and phases == ["SelectTrickCard"] and not s["focus"]
                        and s["turn"] == event["before"]["turn"] and len(s["cups"]) == 3
                        and len(_cursor(s)[2]) == 1 and time.monotonic() - stable_since >= 2):
                    old = event["before"]
                    i = old["cursor"]
                    if (type(i) is int and choose_key(old, event["decision"]) == "ok"
                            and s["hand"] == old["hand"][:i] + old["hand"][i + 1:]):
                        return s, "probe_stale_coin"
                # Hover can take focus briefly and return it to the same card.
                # Recompute from the identical hand before retrying a direction.
                if (same_hand and s == event["before"] and not acknowledged
                        and (s["focus"] == HAND_OK or (s["focus"] or "").startswith("card:"))
                        and time.monotonic() - stable_since >= 0.18):
                    if event.get("retry", 0) >= 3:
                        return s, "waiting_for_input"
                    return s, "retry_direction"
                # During the first pickup the game can ignore a direction for
                # several frames. Retry only navigation on the identical row.
                if (
                    pair and navigating and event.get("probe")
                    and (unchanged or (
                        event.get("verify_row") and s == event["before"]
                        and time.monotonic() - stable_since >= .35
                    ))
                    and event["decision"].get("pair_step") == 2
                    and event.get("retry", 0) < 5 and elapsed >= 0.22
                    and phases == ["SelectGlassPlayer"] and not s["focus"]
                    and _cursor(s)[2] == [event["decision"]["slots"][0]]
                ):
                    return s, "retry_pair"
                if (
                    navigating and unchanged and event["decision"]["action"] in ("pick", "target")
                    and not event.get("coin_probe")
                    and not event["decision"].get("pair_step")
                    and phases in (["SelectGlassPlayer"], ["SelectTrickCard"])
                    and not s["focus"] and len(_cursor(s)[2]) == 1
                    and event.get("retry", 0) < 3 and elapsed >= 0.24
                ):
                    return s, "retry_direction"
                if (
                    navigating and unchanged and not event.get("probe")
                    and phases in (["PlayDrinkToBoard"], ["SuggestChangeRules"])
                    and s["focus"] in ("NavButtonLeft", "NavButtonRight")
                    and event.get("retry", 0) < 2 and elapsed >= 0.24
                ):
                    return s, "retry_direction"
                if (
                    pair and phases == ["SelectGlassPlayer"]
                    and event["decision"]["action"] == "pick"
                    and ((navigating and event["decision"].get("pair_step") == 2)
                         or (not navigating and not event["decision"].get("pair_step")))
                    and not s["focus"] and len(s["cups"]) in (2, 3)
                    and not _cursor(s)[2] and elapsed >= 0.075
                    # Right of the last cup is the status button, not a
                    # fourth cup. Probe both directions when the pickup
                    # animation swallowed a key (real22a/c). No blind OK.
                    and event.get("refocus_count", 0) < 6
                    and (not event.get("refocus") or (
                        unchanged and elapsed >= 0.38
                        and (event.get("verify_row") or (
                            event.get("refocus_count", 1) < 3
                            and event["decision"]["slot"] == len(s["cups"]) - 1
                        ))
                    ))
                ):
                    return s, "refocus_pair"
                # real52a: the first cup vanished at 1 ms, leaving a blank
                # row. Returning at 45 ms bypassed the 75 ms refocus gate
                # and waited 12 s for a focus change that needed a key.
                if (pair and not navigating and event["decision"]["action"] == "pick"
                        and not event["decision"].get("pair_step")
                        and phases == ["SelectGlassPlayer"] and not s["focus"]
                        and len(s["cups"]) in (2, 3) and not _cursor(s)[2]
                        and elapsed < 0.075):
                    time.sleep(0.01)
                    continue
                if acknowledged:
                    settle = quiet
                    if phases == ["PlayDrinkToBoard"] and not navigating:
                        # The price is live before the replacement bottles settle.
                        refill = event and event["decision"]["action"] == "mulligan"
                        settle = max(settle, 1.5 if refill else 0.28)
                    if phases == ["SuggestChangeRules"]:
                        # A rule button can already be focused while the redraw
                        # animation still eats confirmation. Give that animation
                        # its own gate and independently verify the new focus.
                        if navigating:
                            settle = 0.12
                        elif event and event["decision"]["action"] == "mulligan":
                            settle = 1.45
                        else:
                            settle = max(settle, 0.65)
                    if (actionable and timing is not None and not pair and not navigating
                            and phases != ["SuggestChangeRules"] and settle > 0):
                        # Solve during the animation guard. Never send an OK
                        # based solely on entering a phase.
                        timing["confirm_after"] = stable_since + settle
                        return s, None
                    if (
                        phases != ["DrawCard"] or s["discard"]
                    ) and time.monotonic() - stable_since >= settle:
                        return s, None
                elif (
                    event.get("verify_target") and unchanged and elapsed >= _target_retry_delay(event)
                    and phases == ["SelectTrickCard"] and not s["focus"] and not s.get("coin")
                    and s["targeting"] == TARGETS[event["decision"]["card"]]
                    and _cursor(s)[2] == [event["decision"]["slot"]]
                    and choose_key(s, event["decision"]) == "ok"
                ):
                    # The same active targeting effect still owns exactly
                    # the same row. Repeat only its target, never the card.
                    return s, "verify_target"
                elif (
                    event.get("verify_pick") and unchanged and elapsed >= 2
                    and phases == ["SelectGlassPlayer"] and not s["focus"]
                    and _cursor(s)[2] == [event["decision"]["slot"]]
                    and choose_key(s, event["decision"]) == "ok"
                ):
                    return s, "verify_pick"
                elif (
                    event["key"] == "ok"
                    and event["decision"]["action"] == "pick"
                    and "slots" in event["decision"]
                    and not event["decision"].get("pair_step")
                    and s == event["before"]
                    and time.monotonic() - stable_since >= (PAIR_PROBE if event.get("pacing") else 0.09)
                ):
                    return s, "probe_pair"
                elif (
                    event["key"] == "ok"
                    and event["decision"]["action"] == "mulligan"
                    and phases == ["PlayDrinkToBoard"]
                    and s["focus"] == "NavButtonLeft"
                    and s["reroll_cost"] == 0
                    and s == event["before"]
                    and time.monotonic() - stable_since >= 1.70
                ):
                    # A new offer can have the same three public values. Probe
                    # navigation first, then require a fresh price and decision.
                    return s, "probe_offer"
                elif (
                    navigating and not event["decision"].get("pair_step")
                    and (event["key"] == "left" or event.get("verify_single")
                         or event.get("verify_navigation") or (
                        event["decision"].get("card") == "查验"
                        and s.get("targeting") == TARGETS["查验"]
                    ))
                    and event.get("focus_retries", 0) < (
                        6 if event.get("verify_single") else 5 if event.get("verify_navigation") else 3)
                    and event["decision"]["action"] in ("pick", "target")
                    and not s["focus"]
                    and len(s["cups"]) == 3
                    and not _cursor(s)[2]
                    and s == event["before"]
                    and elapsed >= (1.25 if event.get("focus_retries") == 3 else 0.24)
                ):
                    return s, "recover_focus"
                elif unchanged and (
                    (navigating and elapsed >= 2.0)
                    or (phases == ["SuggestChangeRules"] and elapsed >= 4.5)
                ):
                    # All bounded navigation probes are exhausted. For a
                    # stalled rule dialog surface the existing pause early,
                    # without issuing a second confirmation or assuming success.
                    return s, "waiting_for_input"
        if settling_since is None and elapsed >= timeout:
            return s, "waiting_for_input" if event else "unknown_phase"
        last = s
        interval = 0.007 if same_hand else 0.016 if navigating and s["phases"] == event["before"]["phases"] else 0.08
        if pair and s["phases"] == ["SelectGlassPlayer"]:
            interval = 0.01
        if len(s["phases"]) == 1 and s["phases"][0] in ACTIONS:
            time.sleep(min(interval, 0.008 if actionable and acknowledged and not pair else 0.03))
        else:
            # The long drink animation dominates wall time. Only increase
            # polling near the usual transition, not throughout the animation.
            if "Cheer" in phases and event and event.get("pacing") and elapsed >= 13:
                interval = 0.05
            elif elapsed >= 1:
                interval = 0.2 if "Cheer" in phases else 0.04
            time.sleep(interval)


def _target(s, pending):
    if s["phases"] != ["SelectTrickCard"] or s["focus"] or len(s["cups"]) != 3:
        return None
    if pending:
        if s["targeting"] != TARGETS[pending["card"]]:
            return None
        card, slot = pending["card"], pending["slot"]
    elif s["targeting"] == TARGETS["查验"]:
        card = "查验"
        slot = next((i for i, c in enumerate(s["cups"]) if not c["known"]), None)
    else:
        return None
    if slot not in (0, 1, 2) or (card == "查验" and s["cups"][slot]["known"]):
        return None
    if card == "天堂地狱" and s["coin"]:
        if pending["action"] != "target":
            return None
        return {"action": "flip", "card": card, "slot": slot, "title": "确认抛币"}
    return {"action": "target", "slot": slot, "card": card, "title": f"指定{card}目标"}


def _transform(before, deck, slot, value, transformed):
    original = before["cups"][slot]["alcohol"]
    if slot in transformed:
        return deck
    if original is None:
        possible = Counter(deck)
        for i, cup in enumerate(before["cups"]):
            if i not in transformed and cup["known"]:
                possible[cup["alcohol"]] -= 1
        if len(+possible) == 1:
            original = next(iter(+possible))
    if original is None or original not in deck:
        transformed.append(slot)
        return deck
    result = list(deck)
    result.remove(original)
    return sorted([*result, value])


def _view(s, transformed, forced):
    view = dict(s)
    if transformed:
        view["transformed"] = transformed.copy()
    if forced and s["phases"] == ["SelectGlassPlayer"]:
        view["forced"] = forced
    return view


def second_cup(s, first, frame):
    """Keep the original left-to-right plan even when the first cup leaves the row."""
    if s["phases"] != ["SelectGlassPlayer"] or len(s["cups"]) not in (2, 3):
        return None
    clicked, second = first["slots"]
    slot = second - int(len(s["cups"]) == 2 and clicked < second)
    decision = {
        **first,
        "slot": slot,
        "pair_step": 2,
        "title": f"双杯第二杯 · 原{'左中右'[second]}杯",
        "reason": f"第一杯已选原{'左中右'[clicked]}杯，保留原{'左中右'[first['opponent_slot']]}杯给梵。",
    }
    frame["options"] = [o for o in frame["options"] if o.get("slots") == first["slots"]]
    if frame["options"]:
        frame["options"][0].update(decision, sequence=[decision["title"]])
    return decision


def _trace_target_use(previous, events, request, before, target):
    """Trace navigation-only recovery segments to one confirmed use, never across an OK."""
    from .archive import _events, _read as read_log

    slot = target.get("slot")
    if (not request.get("resume_safe_pick") or not request.get("verify_target_focus")
            or not request.get("expected_pid") or before.get("level") != 5
            or before.get("phases") != ["SelectTrickCard"] or before.get("coin")
            or before.get("targeting") != TARGETS.get(target.get("card"))
            or target.get("card") != "查验" or type(slot) is not int or slot not in range(3)
            or len(before["cups"]) != 3 or before["cups"][slot]["known"]):
        return None
    def board(s):
        return dict(s, cups=[dict(c, focus=False) for c in s.get("cups", [])])
    snapshot = board(before)
    latest = events[-1]
    def matches(e):
        return (e.get("pid") == request["expected_pid"] and "cheat" not in e
                and all(e.get(k) == latest.get(k) for k in (
                    "drinks", "budget", "policy", "engine_id", "strategy_id", "transformed",
                    "goal", "calm_rank", "bell_rank", "blessing_rank", "forced")))
    while True:
        for evt in reversed(events):
            if not matches(evt):
                return None
            d = evt["decision"]
            if evt["key"] == "ok":
                s = evt["before"]
                idx = s.get("cursor")
                if (d.get("action") != "use" or d.get("card") != target["card"]
                        or d.get("slot") != slot or type(idx) is not int
                        or choose_key(s, d) != "ok"):
                    return None
                hand = s["hand"].copy()
                hand.pop(idx)
                expected = dict(board(s), hand=hand, focus=None, cursor=None, targeting=before["targeting"])
                return evt if expected == snapshot else None
            if (evt["key"] not in ("left","right") or d != target or board(evt["before"]) != snapshot):
                return None
        name = previous.name
        if (not events or name[:-1] != f"real{before['round']}" or not "b" <= name[-1] <= "z"):
            return None
        previous = previous.with_name(name[:-1] + chr(ord(name[-1])-1))
        if not (previous / "event.json").is_file():
            return None
        saved = read_log(previous)
        if (saved["decision"]["stop"] != "waiting_for_input" or
                board(saved.get("after") or {}) != snapshot):
            return None
        events = list(_events(previous))


def _resume_selection(folder, request, before, deck, budget):
    """Continue only a logged target confirmed by the current public snapshot."""
    from .archive import _events
    from .archive import _read as read_log

    pair = "resume_pair" in request
    name = request["resume_pair" if pair else "resume_target"]
    if (
        not isinstance(name, str) or not name.isalnum()
        or (pair and "resume_target" in request) or request.get("forced") is not None
    ):
        raise ValueError("无效恢复参数")
    previous = folder.parent / name
    events = list(_events(previous))
    last = events[-1] if events else {}
    saved = read_log(previous)
    stop = saved.get("decision", {}).get("stop")
    if (
        stop not in ("waiting_for_input", "no_decision")
        or last.get("drinks") != deck or last.get("budget") != budget
        or last.get("policy", {}) != policy_fields(request)
        or last.get("before", {}).get("mode") != "fair"
        or "cheat" in last or "cheat" in last["before"]
    ):
        raise ValueError("恢复步骤与当前对局不匹配")
    target = last["decision"]
    if (not pair and target.get("action") == "flip" and last["key"] == "ok"
            and target.get("card") == "天堂地狱" and stop == "waiting_for_input"
            and last["before"] == before == saved.get("after")
            and before["phases"] == ["SelectTrickCard"] and before["coin"]
            and before["targeting"] == TARGETS["天堂地狱"]
            and _cursor(before)[2] == [target["slot"]] and len(events) >= 2
            and events[-2]["decision"].get("action") == "target"
            and events[-2]["decision"].get("slot") == target["slot"]
            and events[-2]["decision"].get("card") == target["card"]
            and events[-2]["key"] == "ok"):
        return events[-2]["decision"], None, None, last.get("transformed", [])
    saved_row = saved.get("after") or {}
    if (not pair and request.get("resume_safe_pick") and last.get("coin_probe")
            and target.get("card") == "天堂地狱" and before.get("coin")):
        raise ValueError("抛币标记仍在，未确认目标或重发按键")
    if (not pair and request.get("resume_safe_pick") and last.get("coin_probe")
            and before.get("targeting") and before != dict(saved_row, coin=False)):
        raise ValueError("抛币标记消失时选杯焦点或局面也已变化，未确认")
    probe_moved = (last.get("coin_probe") and len(saved_row.get("cups", [])) == len(before["cups"]) == 3
                   and dict(saved_row, coin=False, cups=[
                       dict(a, focus=b["focus"]) for a, b in zip(saved_row["cups"], before["cups"])
                   ]) == before)
    if (not pair and target.get("action") == "target" and last["key"] in ("left", "right")
            and stop == "waiting_for_input" and (before == saved_row or probe_moved)
            and not before.get("coin") and before["phases"] == ["SelectTrickCard"]
            and TARGETS.get(target.get("card")) == before.get("targeting") and before.get("targeting")):
        used = next((e for e in reversed(events) if e["key"] == "ok"), None)
        if used is None:
            used = _trace_target_use(previous, events, request, before, target)
        if request.get("resume_safe_pick") and last.get("coin_probe") and used:
            prior = used["before"]
            idx = prior.get("cursor")
            if (type(idx) is not int or not 0 <= idx < len(prior["hand"])
                    or len(prior["cups"]) != len(before["cups"])
                    or used.get("policy") != last.get("policy") or used.get("budget") != budget
                    or used.get("pid") != request.get("expected_pid")
                    or dict(prior, hand=prior["hand"][:idx] + prior["hand"][idx + 1:],
                            cursor=None, focus=None, targeting=before["targeting"],
                            cups=[dict(c, focus=b["focus"]) for c, b in zip(prior["cups"], before["cups"])])
                    != before):
                raise ValueError("抛币前的出牌与剩余手牌不符，未重试")
        if (used and used["decision"].get("action") == "use"
                and used["decision"].get("card") == target["card"]
                and used["decision"].get("slot") == target["slot"]
                and used["before"]["turn"] == before["turn"]
                and used["before"]["round"] == before["round"]
                and used.get("pid") == last.get("pid") and used["drinks"] == deck
                and choose_key(used["before"], used["decision"]) == "ok"):
            return used["decision"], None, None, last.get("transformed", [])
        raise ValueError("无法核对尚未确认的目标")
    if (not pair and last.get("coin_probe") and target.get("card") == "天堂地狱"
            and stop == "waiting_for_input" and before["phases"] == ["SelectTrickCard"]
            and not before.get("targeting") and not before.get("coin")):
        old = last["before"]
        slot = target["slot"]
        if (len(before["cups"]) == len(old["cups"]) == 3 and not old["cups"][slot]["known"]
                and before["cups"][slot]["known"] and before["cups"][slot]["alcohol"] in (-3, 9)
                and _cursor(saved["after"])[2] == [slot]
                and all(before[k] == old[k] for k in (
                    "level", "round", "turn", "player", "opponent", "hand", "coins", "rules"
                )) and all(c == dict(old["cups"][i], focus=c["focus"])
                            for i, c in enumerate(before["cups"]) if i != slot)):
            return None, None, None, [*last.get("transformed", []), slot]
        raise ValueError("无法核对抛币后的公开目标")
    stale_coin = (target.get("action") == "use" and target.get("card") == "天堂地狱"
                  and (saved.get("after") or {}).get("coin") is True)
    if stop == "no_decision" or stale_coin:
        # The effect has opened but no cup confirmation was ever sent.
        # A stale coin indicator may clear while the driver is stopped.
        prior = last["before"]
        remaining = list(prior["hand"])
        idx = prior.get("cursor")
        if (pair or last["key"] != "ok" or target.get("action") != "use"
                or not before.get("targeting") or before.get("coin")
                or TARGETS.get(target.get("card")) != before["targeting"]
                or choose_key(prior, target) != "ok" or type(idx) is not int
                or target.get("slot") not in range(3)
                or dict(saved.get("after") or {}, coin=False) != before):
            raise ValueError("未能核对已出牌的效果")
        remaining.pop(idx)
        if remaining != before["hand"] or any(prior[k] != before[k] for k in ("level","round","turn","player","opponent")):
            raise ValueError("出牌后的手牌或回合不匹配")
        return target, None, None, last.get("transformed", [])
    if not pair:
        # A missed confirmation may leave the check active with no focused cup.
        # Reacquire focus by direction only. The ordinary target verifier still
        # has to see the original slot before a confirmation can be delivered.
        prior = last["before"]
        if (request.get("resume_safe_pick") and request.get("verify_target_focus")
                and request.get("expected_pid") == last.get("pid") and last.get("pid")
                and stop == "waiting_for_input" and last.get("verify_target")
                and target.get("action") == "target" and target.get("card") == "查验"
                and last.get("key") == "ok" and not last.get("transformed")
                and before == saved_row and before["level"] == 5 and not before["coin"]
                and before["phases"] == ["SelectTrickCard"] and before["targeting"] == TARGETS["查验"]
                and len(prior["cups"]) == 3 and all(not c["known"] for c in prior["cups"])
                and before == dict(prior, cups=[dict(c, focus=False) for c in prior["cups"]])
                and choose_key(prior, target) == "ok" and choose_key(before, target) == "left"):
            return target, None, None, []
        if (request.get("resume_safe_pick") and target.get("action") == "target"
                and last.get("key") == "ok"):
            raise ValueError("已发送目标确认，无法验证原目标仍待选择，未重复确认")
        if (
            target.get("action") != "target" or last.get("key") != "ok"
            or last["before"] != before or last.get("transformed")
            or before.get("coin") or not before.get("targeting")
            or TARGETS.get(target.get("card")) != before["targeting"]
            or choose_key(before, target) != "ok"
        ):
            raise ValueError("无法确认原始选杯目标")
        return target, None, None, []

    first = next((e for e in reversed(events) if e["key"] == "ok"), {})
    plan = first.get("decision", {})
    if (
        last.get("key") in ("left", "right") and last.get("forced") == PAIR
        and target.get("action") == "pick" and not target.get("pair_step")
        and plan.get("action") == "use" and plan.get("card") == PAIR
        and first["before"]["turn"] == before["turn"]
        and before["phases"] == ["SelectGlassPlayer"] and len(before["cups"]) == 3
        and last["before"] == before and not before.get("targeting")
    ):
        # The preceding run only navigated. The last confirmation was the
        # card itself, so neither of the two drinks has been confirmed yet.
        return None, None, PAIR, last.get("transformed", [])
    if (
        last.get("key") not in ("left", "right") or target.get("pair_step") != 2
        or plan.get("action") != "pick" or plan.get("pair_step") == 2
        or len(plan.get("slots", [])) != 2 or target.get("slots") != plan["slots"]
        or before["phases"] != ["SelectGlassPlayer"] or len(before["cups"]) != 3
        or _cursor(before)[2] != [plan["slots"][1]]
        or first["before"] != dict(before, cups=[
            dict(c, focus=i == plan["slots"][0]) for i, c in enumerate(before["cups"])
        ])
        or choose_key(first["before"], plan) != "ok"
        or choose_key(before, target) != "ok"
    ):
        raise ValueError("无法确认双杯第二杯")
    return None, plan, PAIR, last.get("transformed", [])


def drive(game, folder, request, hud=None, *, before=None, battle_id=None):
    from .analysis import report
    from .cursor import wait_for_idle
    from .desktop import send_key
    from .feed import emit

    overrides = policy_fields(request)
    adaptive = request.get("adaptive_pacing", True)
    if type(adaptive) is not bool:
        raise ValueError("adaptive_pacing 应为布尔值")
    paced = adaptive and request.get("verify_target_focus") is True
    fast_hand = paced
    # Even a legacy pack must not re-enable elective permanent cap loss.
    overrides["rescue_calm"] = True
    follow = request.get("follow_strategy", False)
    if type(follow) is not bool:
        raise ValueError("follow_strategy 应为布尔值")
    policy = overrides
    strategy_id = "baseline"
    strategy_turn = None
    deck = request.get("drinks", [])
    budget = request.get("budget", 0)
    limit = request.get("limit", 60)
    review_card = request.get("review_card")
    if review_card is not None and (type(review_card) is not int or review_card not in CARDS):
        raise ValueError("review_card 需要已登记的卡牌编号")
    if before is None:
        before = _read(game)
    battle = before["level"], before["round"]
    goal = request.get("goal", "standard")
    kiss_used = bool(request.get("kiss_used", False))
    if goal != "standard":
        from .campaign import objective

        objective(goal, before)
    turn = before["turn"]
    partial_turn = (turn if not deck and "takeover_previous" in request
                    and before["phases"] in (["SelectTrickCard"], ["SelectGlassPlayer"]) else None)
    untracked_pick = partial_turn is not None and request.get("takeover_untracked_pick", False)
    if follow and before["phases"] != ["PlayDrinkToBoard"] and len(overrides) > 1:
        from .strategy_pack import active_policy

        version, params = active_policy()
        strategy_id = version if params == overrides else "custom"
    pending = forced = event = None
    if request.get("takeover_target") is not None:
        pending = request["takeover_target"]
        if ("takeover_previous" not in request or before != request.get("expected_checkpoint")
                or pending.get("card") not in TARGETS or not _target(before, pending)):
            raise ValueError("当前目标与已出牌不一致")
    first_cup = None
    if "takeover_second" in request:
        first_cup = request["takeover_second"]
        if (request.get("forced") != PAIR or "takeover_previous" not in request
                or before != request.get("expected_checkpoint") or first_cup.get("action") != "pick"
                or first_cup.get("pair_step") or len(first_cup.get("slots", [])) != 2
                or first_cup["slots"][0] != first_cup.get("slot")
                or len(set(first_cup["slots"])) != 2):
            raise ValueError("无法核实双饮第一杯与原定第二杯")
    transformed = list(request.get("takeover_transformed", []))
    if transformed and ("takeover_previous" not in request or before != request.get("expected_checkpoint")
                        or len(before["cups"]) != 3 or len(set(transformed)) != len(transformed)
                        or any(type(i) is not int or i not in range(3)
                               or not before["cups"][i]["known"]
                               or before["cups"][i]["alcohol"] not in (-3, 9) for i in transformed)):
        raise ValueError("改变酒单的杯位与当前公开状态不符")
    prior_flip = bool(transformed)
    if "resume_target" in request or "resume_pair" in request:
        pending, first_cup, forced, transformed = _resume_selection(
            folder, request, before, deck, budget
        )
        prior_flip = bool(transformed)
    if request.get("forced") is not None:
        if (
            (request["forced"] not in ("错乱之钟", "呕吐之吻")
             and not (request["forced"] == PAIR and "takeover_previous" in request
                      and before == request.get("expected_checkpoint") and len(deck) == 3))
            or before["phases"] != ["SelectGlassPlayer"]
            or request.get("turn") != turn
            or before.get("targeting")
        ):
            raise ValueError("恢复强制选杯需要匹配原始出牌和选杯回合")
        forced = request["forced"]
        if "bell_slot" in request:
            prior_flip = bool(request.get("prior_flip"))
    paid = (
        _resume_rules(folder, request, before, budget, getattr(game, "pid", None))
        if "resume_rules" in request else bool(request.get("takeover_paid"))
    )
    probes = 0
    reset_used = bool(request.get("reset_used", False))
    stimulant_used = bool(request.get("stimulant_used", False))
    probe_limit = request.get("offer_probes", 1)
    finish_offer = request.get("finish_safe_offer", False)
    if type(finish_offer) is not bool:
        raise ValueError("finish_safe_offer 应为布尔值")
    if type(probe_limit) is not int or not 0 <= probe_limit <= 2:
        raise ValueError("同酒单免费复核次数仅支持 0 至 2")
    keys = 0
    started = time.monotonic()
    stalled = None
    pause = None
    skipped = []
    last_plan = cached_frame = None
    bell_slot = request.get("bell_slot")

    def decision_view(snapshot):
        view = _view(snapshot, transformed, forced)
        if snapshot["turn"] == partial_turn and not deck:
            view["partial_table"] = True
            if untracked_pick:
                view["takeover_untracked_pick"] = True
        view.update(calm_rank=request.get("calm_rank", 1), blessing_rank=request.get("blessing_rank", 1),
                    bell_rank=request.get("bell_rank", 0), reset_used=reset_used,
                    stimulant_used=stimulant_used)
        if goal != "standard":
            view.update(goal=goal, kiss_used=kiss_used)
        view.update(policy)
        return view

    while True:
        observation = {}
        watching = time.monotonic()
        s, reason = _observe(game, battle, event, observation)
        observed = time.monotonic()
        if s is None:
            s = before
        recover = reason == "recover_focus"
        probe = reason == "probe_offer" and probes < probe_limit
        pair_probe = reason in ("probe_pair", "refocus_pair", "retry_pair")
        retry_direction = reason == "retry_direction"
        if retry_direction and event.get("fast_hand"):
            # A swallowed short keystroke disables short hand pulses for
            # the rest of this segment. Only a direction can be retried.
            fast_hand = False
        coin_probe = reason == "probe_stale_coin"
        retry_selection = reason in ("verify_pick", "verify_target")
        if (reason and not recover and not probe and not pair_probe
                and not retry_direction and not coin_probe and not retry_selection):
            if reason == "probe_offer":
                reason = "waiting_for_input"
            break
        if turn != s["turn"]:
            turn = s["turn"]
            pending = forced = None
            first_cup = None
            transformed = []
            prior_flip = False
            paid = False
            probes = 0
            reset_used = False
            stimulant_used = False
            deck = []
        if len(s["deck"]) == 3:
            deck = s["deck"]
        elif (turn == partial_turn and not untracked_pick and not deck and len(s["cups"]) == 3
              and all(c["known"] and type(c["alcohol"]) is int for c in s["cups"])):
            deck = sorted(c["alcohol"] for c in s["cups"])
        # Load only at a fresh offer, never between actions of the same play.
        # A resumed mid-turn plan can pin its previous params via the request.
        if follow and strategy_turn != turn and s["phases"] == ["PlayDrinkToBoard"]:
            from .strategy_pack import active_policy

            try:
                strategy_id, params = active_policy()
                policy = {**params, **overrides}
            except (ValueError, OSError):
                reason = "invalid_strategy"
                break
            strategy_turn = turn
        if event and event["key"] == "ok" and event["before"]["turn"] == turn and pending:
            prev = event["decision"]
            if prev["action"] == "flip":
                prior_flip = True
                slot = prev["slot"]
                deck = _transform(
                    event["before"], deck, slot, s["cups"][slot]["alcohol"], transformed
                )
                pending = None
            elif prev["action"] == "target" and prev["card"] != "天堂地狱":
                pending = None
        if goal != "standard" and forced == "呕吐之吻" and s["phases"] == ["SelectGlassPlayer"]:
            kiss_used = True
        view = decision_view(s)
        identity = None if first_cup or s.get("targeting") else _plan_identity(view, deck, budget, paid)
        reused = identity is not None and identity == last_plan
        if reused:
            frame = {**cached_frame, "state": {**cached_frame["state"], "focus": s["focus"]}}
        else:
            frame = report(view, deck, budget=budget, paid=paid)
            last_plan, cached_frame = identity, frame
        d = frame["decision"]
        review = request.get("protect_retry") is True and not pending and not first_cup and _retry_risk(s, frame)
        if (event and event["key"] == "ok" and event["decision"]["action"] == "mulligan"
                and s["phases"] == ["PlayDrinkToBoard"] and d
                and (d["action"] == "pause" or review)):
            # A paid redraw can expose the new price alongside the previous
            # bottles. Confirm the settled menu before deciding to stop.
            time.sleep(max(0, observation.get("confirm_after", 0) - time.monotonic()))
            if _read(game) != s:
                continue
        if review:
            reason = "risk_review"
            break
        if "expected_checkpoint" in request and not keys and s != request["expected_checkpoint"]:
            reason = "waiting_for_input"
            break
        if "expected_resume_state" in request and not keys and (
            s != before or s != request["expected_resume_state"]
            or not d or d.get("action") != "pick" or "slots" in d
            or d.get("slot") != request.get("expected_resume_slot")
        ):
            reason = "waiting_for_input"
            break
        if d and d["action"] == "pause":
            pause = d
            reason = "certain_loss"
            break
        if keys >= limit:
            reason = "limit"
            break
        if (review_card and s["phases"] == ["SelectTrickCard"] and not s.get("targeting")
                and not pending and s["focus"] and not transformed and not forced
                and any(c and c["id"] == review_card for c in s["hand"])):
            reason = "review_card"
            break
        if retry_selection:
            d = event["decision"]
        elif first_cup and s["phases"] == ["SelectGlassPlayer"]:
            d = second_cup(s, first_cup, frame)
        elif coin_probe:
            if not pending or pending.get("action") != "use" or pending.get("card") != "天堂地狱":
                reason = "waiting_for_input"
                break
            d = {"action": "target", "card": "天堂地狱", "slot": pending["slot"],
                 "title": "复核抛币前的选杯焦点"}
        elif s["targeting"]:
            # Only ignore a stale coin while choosing the original target,
            # never after the confirmation and never when resuming cold.
            navigating_coin = (pending and pending.get("action") == "use"
                               and pending.get("card") == "天堂地狱"
                               and event and event.get("key") in ("left", "right"))
            d = _target(dict(s, coin=False) if navigating_coin else s, pending)
        elif pending:
            d = None
        if (finish_offer and probes == probe_limit and probes > 0
                and d and d["action"] == "mulligan"):
            d = _safe_offer_after_probe(s, event, frame) or d
        key = choose_key(s, d) if d else None
        if bell_slot is not None and (
                forced != "错乱之钟" or not d or d.get("action") != "pick"
                or d.get("slot") != bell_slot or "slots" in d
                or (not keys and key not in ("left", "right"))
                or (key == "ok" and _cursor(s)[2] != [bell_slot])):
            reason = "waiting_for_input"
            break
        if coin_probe:
            if _cursor(s)[2]:
                key = "left" if _cursor(s)[2][0] == 2 else "right"
            else:
                key = "right" if event.get("coin_moves", 0) < 2 else "left"
        inspection_probe = cup_probe = None
        if request.get("verify_target_focus"):
            inspection_probe = _inspection_probe(s, d, event, key, retry_direction)
            cup_probe = _initial_cup_probe(s, d, event, key, retry_direction)
            key = inspection_probe or cup_probe or key
        if "resume_rules" in request and not keys and (
            s != before or key != "ok" or d["action"] != "accept" or not paid
        ):
            reason = "waiting_for_input"
            break
        if retry_direction and (key != event["key"] or key not in ("left", "right")):
            reason = "waiting_for_input"
            break
        if reason == "refocus_pair" and d and d.get("pair_step") == 2:
            # After the first probe, sweep through the edge UI rather than
            # oscillating between the two adjacent buttons (real24a).
            if request.get("verify_target_focus"):
                key = ("right", "left", "left", "left", "right", "right")[event.get("refocus_count", 0)]
            else:
                key = "left" if event.get("refocus") and event["key"] == "right" else "right"
        if pair_probe and (key not in ("left", "right") or d.get("pair_step") != 2):
            reason = "waiting_for_input"
            break
        if probe:
            key = "right" if key == "ok" and d["action"] == "mulligan" else None
        if recover:
            if key != "left" or d != event["decision"]:
                reason = "waiting_for_input"
                break
            key = "right" if event["key"] == "left" else "left"
            if event.get("verify_navigation"):
                key = ("right", "right", "left", "left", "left")[event.get("focus_retries", 0)]
            if event.get("verify_single") and event.get("focus_retries") == 5:
                # real48a: two right steps are needed from the rule list.
                key = "right"
        decided = time.monotonic()
        deadline = observation.get("confirm_after", decided)
        nav_guard = None
        if (request.get("verify_target_focus") and d and d.get("action") == "target"
                and event and event["key"] == "ok"
                and event["decision"]["action"] == "use"):
            if (paced and key == "left" and _cursor(s)[2] == [1] and d.get("slot") == 0
                    and not s.get("coin") and not coin_probe):
                # Only probe an adjacent public target. The old coin marker
                # and left-to-middle path have distinct animation delays.
                nav_guard = 0.75 if d["card"] == "查验" else 0.95
            elif d.get("card") == "查验" and key in ("left", "right") and _cursor(s)[2]:
                nav_guard = 0.95
            elif d.get("card") == "查验" and key == "ok":
                deadline = max(deadline, observed + 1.55)
            if nav_guard is not None:
                deadline = min(deadline, observed + nav_guard)
        # A focus update can precede the game's actual card selection. In
        # real15a a 30 ms move away from Calm still consumed it on OK.
        hand_row = s["phases"] == ["SelectTrickCard"] and not s.get("targeting")
        has_calm = hand_row and any(c and c["id"] == 3 for c in s["hand"])
        check_hand = hand_row and key == "ok"
        if (key in ("left", "right") and s["phases"] == ["SelectTrickCard"]
                and not s.get("targeting") and not pair_probe and not retry_direction):
            deadline = max(deadline, observed + 0.24) if has_calm and event and event["key"] == "ok" else decided
        if check_hand:
            deadline = max(deadline, decided + (0.25 if has_calm else 0.12))
        # real21a: after several ignored directions the first glimpse of
        # check focus lasted less than a selection animation. Only accept a
        # stable row, never retry an OK that may already have consumed a card.
        check_target = key == "ok" and d.get("action") == "target" and (
            d.get("card") == "天堂地狱" or request.get("verify_target_focus")
        )
        if check_target:
            deadline = max(deadline, decided + (0.22 if d.get("card") == "天堂地狱" else 0.12))
            if (paced and event and event["key"] == "right" and d["slot"] == 1
                    and _cursor(event["before"])[2] == [0] and not event.get("coin_probe")):
                # real25a, 41a, 47a and 48b: the first glimpse of the
                # middle cup can precede input readiness after moving right.
                deadline = max(deadline, decided + 0.25)
        verify_pick = (request.get("verify_target_focus") and key == "ok"
                       and not (untracked_pick and turn == partial_turn)
                       and not (first_cup and request.get("takeover_second") == first_cup)
                       and d.get("action") == "pick" and s["phases"] == ["SelectGlassPlayer"]
                       and ("slots" not in d or d.get("pair_step") == 2))
        if verify_pick:
            deadline = max(deadline, decided + (0.14 if "slots" in d else 0.09))
        if key == "ok" and d.get("action") == "flip" and event and event["before"].get("coin"):
            deadline = max(deadline, decided + 2.4)
        changed = False
        while key and time.monotonic() < deadline and not STOP.exists():
            time.sleep(min(0.025, max(0, deadline - time.monotonic())))
            if (check_hand or check_target or verify_pick) and _read(game) != s:
                changed = True
                break
        gate_end = time.monotonic()
        if not key or changed or _read(game) != s:
            # Start the decision timer here, not during the preceding drink animation.
            if stalled is None:
                stalled = time.monotonic()
            if time.monotonic() - stalled > TIMEOUT:
                reason = "no_focus" if d else "no_decision"
                break
            # A result can be public long before the hand accepts navigation.
            # Watch for a change instead of solving it repeatedly in a loop.
            waiting = time.monotonic()
            if not key:
                while not STOP.exists() and time.monotonic() - stalled < TIMEOUT:
                    time.sleep(0.016)
                    if _read(game) != s:
                        break
            skipped.append({
                "phase": frame["state"]["phase"],
                "cause": "stale" if key else "no_focus" if d else "no_decision",
                "elapsed_ms": _ms(started, watching), "ready_ms": observation.get("ready_ms"),
                "observe_ms": _ms(watching, observed), "decide_ms": _ms(observed, decided),
                "focus_wait_ms": _ms(waiting, time.monotonic()) if not key else 0,
            })
            continue
        if STOP.exists():
            reason = "stopped"
            break
        idle_ms = wait_for_idle(getattr(game, "pid", None), STOP, telemetry=observation)
        if idle_ms is None or STOP.exists():
            reason = "stopped"
            break
        if idle_ms:
            skipped.append({"cause": "desktop_busy", "phase": frame["state"]["phase"],
                            "yield_reason": observation.get("yield_reason"),
                            "elapsed_ms": _ms(started, watching), "idle_ms": idle_ms,
                            "ready_ms": observation.get("ready_ms"),
                            "observe_ms": _ms(watching, observed), "decide_ms": _ms(observed, decided)})
            # Do not execute a precomputed key after the user returns to work.
            # Re-read the entire state, including any price, before proceeding.
            stalled = None
            continue
        short_hand = fast_hand and not retry_direction and _hand_repeat(event, s, key)
        event = {
            "seq": keys + 1,
            **({"goal": goal, "kiss_used": kiss_used} if goal != "standard" else {}),
            **({"calm_rank": request["calm_rank"]} if "calm_rank" in request else {}),
            **({"blessing_rank": request["blessing_rank"]} if "blessing_rank" in request else {}),
            **({"bell_rank": request["bell_rank"]} if "bell_rank" in request else {}),
            "pacing": PACING_VERSION if paced else None,
            "fast_hand": short_hand,
            "engine_id": frame["engine_id"],
            "strategy_id": strategy_id,
            "reset_used": reset_used,
            "stimulant_used": stimulant_used,
            "utc": _utc(),
            "run": folder.name,
            "pid": getattr(game, "pid", None),
            "before": s,
            "policy": policy,
            "transformed": view.get("transformed", []),
            "forced": view.get("forced"),
            **({"partial_table": True} if view.get("partial_table") else {}),
            **({"takeover_untracked_pick": True} if view.get("takeover_untracked_pick") else {}),
            "decision": d,
            "key": key,
            "probe": probe or pair_probe,
            "inspection_probe": bool(inspection_probe),
            "verify_navigation": bool(request.get("verify_target_focus") and not s.get("coin") and (
                (d["action"] == "target" and (d.get("card") != "查验" or request.get("resume_safe_pick")))
                or (d["action"] == "pick" and "slots" in d and not d.get("pair_step"))
            )),
            "verify_coin": bool(request.get("verify_target_focus") and d["action"] == "use"
                                and d.get("card") == "天堂地狱"),
            "coin_probe": coin_probe,
            "prior_flip": prior_flip,
            "coin_moves": event.get("coin_moves", 0) + 1 if coin_probe else 0,
            "verify_pick": bool(verify_pick and not retry_selection),
            "verify_target": bool(request.get("verify_target_focus") and key == "ok"
                                  and d["action"] == "target" and not s.get("coin")
                                  and not retry_selection),
            "cup_probe": bool(cup_probe),
            "verify_single": bool(request.get("verify_target_focus") and d["action"] == "pick"
                                  and "slots" not in d and s["phases"] == ["SelectGlassPlayer"]),
            "refocus": reason == "refocus_pair",
            "verify_row": bool(request.get("verify_target_focus") and d.get("pair_step") == 2),
            "refocus_count": (
                event.get("refocus_count", 0) + int(reason == "refocus_pair")
                if event and d.get("pair_step") == 2 and key != "ok" else 0
            ),
            "focus_retries": event.get("focus_retries", 0) + 1 if recover else 0,
            "retry": event.get("retry", 0) + 1 if reason == "retry_pair" or retry_direction else 0,
            "budget": budget,
            "paid": paid,
            "drinks": deck,
            "state": frame["state"],
            "options": frame["options"],
            "factors": frame["factors"],
            "assumptions": frame["assumptions"],
            "elapsed": round(time.monotonic() - started, 3),
        }
        logging = time.monotonic()
        with (folder / "events.jsonl").open("a", encoding="utf8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        sending = time.monotonic()
        sent_at = _utc()
        quick = short_hand or (
            key in ("left", "right") and not event["retry"] and not event["probe"]
            and not s.get("targeting") and s["phases"] == ["DrawCard"])
        send_key(key, expected_pid=getattr(game, "pid", None), fast_nav=quick)
        sent = time.monotonic()
        keys += 1
        probes += int(probe)
        stalled = None
        if key == "ok":
            bell_slot = None
            if d["action"] == "use" and d.get("card") == "重置一饮":
                reset_used = True
            if d["action"] == "use" and d.get("card") == "兴奋剂":
                stimulant_used = True
            if d["action"] == "pick" and "slots" in d:
                first_cup = None if d.get("pair_step") == 2 else d
            if d["action"] == "mulligan":
                budget -= s["reroll_cost"]
                paid |= s["reroll_cost"] > 0
            if (d["action"] == "use" and "slot" in d) or d["action"] == "target":
                pending = d
            if d["action"] == "use" and d["card"] in FORCED:
                forced = d["card"]
        publishing = time.monotonic()
        emit({**frame, "decision": d, "key": key, "source": "live", "battle_id": battle_id,
              "strategy_id": strategy_id})
        if hud:
            hud.set_hint(f"第 {turn} 回合 · {d['title']}  {d.get('reason', '')}"[:64])
        _record_time(folder, {
            "seq": keys, "utc": sent_at, "elapsed_ms": _ms(started, sending),
            "engine_id": frame["engine_id"],
            "input_status": observation.get("input_status"),
            "plan_reused": reused,
            "strategy_id": strategy_id,
            "turn": turn, "phase": frame["state"]["phase"], "action": d["action"],
            "title": d["title"], "key": key, "reason": reason,
            "pacing": event["pacing"], "fast_hand": short_hand,
            "fast_hand_fallback": paced and not fast_hand,
            "nav_guard_ms": round(nav_guard * 1000) if nav_guard is not None else None,
            "skipped": skipped,
            "menu_ms": observation.get("menu_ms"),
            "observe_start_ms": _ms(started, watching),
            "ready_ms": observation.get("ready_ms"), "observe_ms": _ms(watching, observed),
            "memory_ready_ms": observation.get("memory_ready_ms"),
            "input_guard_ms": _ms(decided, gate_end),
            "decide_ms": _ms(observed, decided), "check_ms": _ms(gate_end, logging),
            "log_ms": _ms(logging, sending), "send_ms": _ms(sending, sent),
            "publish_ms": _ms(publishing, time.monotonic()),
        })
        skipped = []
        before = s

    _record_time(folder, {
        "stop": reason, "elapsed_ms": _ms(started, time.monotonic()), "utc": _utc(),
        "observe_ms": _ms(watching, observed), "ready_ms": observation.get("ready_ms"),
        "menu_ms": observation.get("menu_ms"),
        "skipped": skipped,
    })
    outcome = None
    if reason == "settlement":
        if s["player_bust"]:
            outcome = "draw" if s["opponent_bust"] else "loss"
        elif s["opponent_bust"]:
            outcome = "win"
    if hud:
        hud.set_hint(f"常规模式已暂停 · {pause['reason'] if pause else reason}")
    if s["turn"] != turn or reason == "round_changed":
        deck, transformed, forced = [], [], None
        reset_used = stimulant_used = paid = False
    if reason not in ("certain_loss", "limit"):
        view = decision_view(s)
        frame = report(view, deck, budget=budget, paid=paid)
    end_frame = {
        **frame,
        "decision": pause,
        "key": None,
        "source": "live",
        "stop": reason,
        "outcome": outcome,
        "battle_id": battle_id,
    }
    if battle_id is None:
        emit(end_frame)
    return {
        **({"_end_frame": end_frame} if battle_id is not None else {}),
        **(
            {"reason": pause["reason"], "forced": view.get("forced"), "transformed": transformed}
            if pause
            else {}
        ),
        "stop": reason,
        "keys": keys,
        "engine_id": frame["engine_id"],
        "strategy_id": strategy_id,
        "last": event["decision"] if event else None,
        "remaining_budget": budget,
        "policy": policy,
        "spent": request.get("budget", 0) - budget,
        "drinks": deck,
        "outcome": outcome,
        "after": s,
    }


def run(request):
    from .analysis import report
    from .desktop import KEYS, observe, send_key
    from .runtime import Runtime

    if not isinstance(request, dict) or request.get("mode", "fair") != "fair" or "cheat" in request:
        raise ValueError("自动对局只支持常规模式")
    policy = policy_fields(request)
    name = request.get("id")
    if not isinstance(name, str) or not name.isalnum():
        raise ValueError("无效步骤编号")
    if type(request.get("limit", 60)) is not int or not 1 <= request.get("limit", 60) <= 1200:
        raise ValueError("limit 需为 1 到 1200")
    if type(request.get("budget", 0)) is not int or request.get("budget", 0) < 0:
        raise ValueError("budget 需为非负整数")
    folder = ROOT / ".artifacts/battle" / name
    with closing(Runtime()) as game:
        before = _read(game)
        if "expected_pid" in request and request["expected_pid"] != game.pid:
            raise ValueError("自动驾驶进程已变化")
        if "expected_checkpoint" in request and (request["expected_checkpoint"] != before
                                                  or request.get("expected_pid") != game.pid):
            raise ValueError("停止后游戏状态已变，不能恢复")
        if "expected_resume_state" in request and (
            request["expected_resume_state"] != before or "expected_pid" not in request
            or before["phases"] != ["SelectGlassPlayer"] or before.get("targeting")
            or type(request.get("expected_resume_slot")) is not int
            or request["expected_resume_slot"] not in range(3)
            or any(k in request for k in ("forced", "resume_rules", "resume_pair", "resume_target"))
        ):
            raise ValueError("无法核对单杯接续局面")
        if "expected_round" in request or "expected_level" in request:
            level = request.get("expected_level", 3)
            if type(level) is not int or level not in range(1, 6) or level != before["level"]:
                raise ValueError("关卡已经变化，请重新检测")
        if "expected_round" in request and (
            request["expected_round"] != before["round"]
            or ("takeover_previous" not in request and (
                before["turn"] != 1 or before["phases"] != ["PlayDrinkToBoard"]))
        ):
            raise ValueError("新场次与首回合酒单不匹配")
        if "takeover_previous" in request:
            prior = request["takeover_previous"]
            if (not request.get("resume_safe_pick") or before["level"] != 5
                    or request.get("expected_checkpoint") != before
                    or (prior is not None and (not isinstance(prior, str) or not prior.isalnum()
                                              or prior != name[:-1] + chr(ord(name[-1])-1)))):
                raise ValueError("接管记录无效")
        folder.mkdir(exist_ok=False, parents=True)
        action = request.get("action", "look")
        if action in ("auto", "drive"):
            from . import archive
            from .cursor import background_cursor
            from .feed import emit, publisher

            if "takeover_previous" in request:
                battle_id = archive.link_takeover(
                    folder, dict(before, pid=game.pid), folder.parent / prior if prior else None,
                    partial=request.get("takeover_partial", True))
            else:
                battle_id = archive.session_id(folder, before)
            if action == "auto":
                request["limit"] = 1
            with publisher(), background_cursor(
                getattr(game, "pid", None), request.get("protect_cursor", True),
                mode=request.get("cursor_mode", "continuous"),
            ) as cursor:
                if request.get("hud"):
                    with closing(Store(request["hud"])) as store:
                        decision = drive(
                            game, folder, request, store, before=before, battle_id=battle_id
                        )
                else:
                    decision = drive(game, folder, request, before=before, battle_id=battle_id)
            decision["cursor_restores"] = cursor["restored"]
        elif action == "plan":
            budget = request.get("budget", 0)
            decision = report({**before, **policy}, request.get("drinks", []), budget=budget)["decision"]
        elif action in KEYS:
            decision = None
            if STOP.exists():
                raise ValueError("STOP 已存在，已取消输入")
            send_key(action, expected_pid=game.pid)
        elif action == "look":
            decision = None
        else:
            raise ValueError("未知动作")
        if action in ("drive", "auto"):
            after = decision.pop("after")
            end_frame = decision.pop("_end_frame")
        else:
            time.sleep(request.get("wait", 0.35))
            after = _read(game)
        log = {"before": before, "decision": decision, "action": action, "after": after}
        (folder / "event.json").write_text(json.dumps(log, ensure_ascii=False), encoding="utf-8")
        if action in ("drive", "auto"):
            # Publish only after the archive is ready for an immediate panel refresh.
            archived = archive.finalize(folder)
            if archived:
                end_frame["battle_id"] = archived
                if decision["stop"] in ("stopped", "certain_loss"):
                    end_frame["stop"] = "paused"
                decision["battle_id"] = archived
            emit(end_frame)
        try:
            if request.get("screenshots", True):
                observe(folder / "frame", delay=0.25)
        except (OSError, RuntimeError, ValueError, ImportError) as exc:
            log["capture_error"] = str(exc)
        return {
            "folder": str(folder),
            "decision": decision,
            "after": after,
            "capture_error": log.get("capture_error"),
        }
