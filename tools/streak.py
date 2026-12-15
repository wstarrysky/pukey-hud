"""Fair battles. Only the verified level-three lobby route may press keys between games."""

import argparse
import json
import subprocess
import sys
import time
from contextlib import closing
from copy import deepcopy
from datetime import datetime, timezone

from pukey import archive
from pukey.combo import policy_fields
from pukey.cursor import background_cursor, wait_for_idle
from pukey.desktop import send_key
from pukey.pilot import ROOT, STOP, _read, _resume_rules, _resume_selection, choose_key
from pukey.runtime import Runtime
from tools.action_timing import segment, summarize
from tools.export_battle import export

BATTLES = ROOT / ".artifacts" / "battle"
OUTPUT = ROOT / ".artifacts" / "series20"
RUN_SUFFIXES = "abcdef"


def _segments(initial):
    if initial.get("resume_safe_pick") and initial.get("expected_level") == 5:
        return "abcdefghijklmnopqrstuvwxyz"
    return RUN_SUFFIXES


def log(kind, **data):
    entry = dict(utc=datetime.now(timezone.utc).isoformat(), event=kind, **data)
    line = json.dumps(entry, ensure_ascii=False)
    with (OUTPUT / "loop.jsonl").open("a", encoding="utf8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def confirmed_offer(s, n, level=3):
    return (
        type(level) is int and level in range(1, 6)
        and s["level"] == level and s["mode"] == "fair"
        and s["round"] == n
        and s["turn"] == 1
        and s["phases"] == ["PlayDrinkToBoard"]
        and len(s["deck"]) == 3
        and s["focus"] in ("NavButtonLeft", "NavButtonRight")
        and type(s["reroll_cost"]) is int
        and s["lives"] >= 0
        and not s["player_bust"]
        and not s["opponent_bust"]
    )


def loop_ready(s):
    """The automated return to the bar is calibrated only after the key sequence."""
    return s["mode"] == "fair" and s["level"] == 3 and s["round"] >= 4 and s["lives"] > 0


def loop_win(s):
    return (
        loop_ready(s)
        and s["opponent_bust"] and not s["player_bust"]
        and "BustBartender" in s["phases"]
        and set(s["phases"]) <= {"BustBartender", "Cheer", "SelectedGlassBoth"}
    )


def transition(s, n):
    """Only progress a confirmed victory, then the immediately following lobby."""
    check(
        loop_ready(s),
        "unexpected game mode",
    )
    if s["round"] == n:
        if confirmed_offer(s, n):
            return "ready"
        if not s["phases"] and not s["opponent"] and not s["player_bust"]:
            return "lobby"
        return "wait"
    check(
        s["round"] == n - 1 and s["opponent_bust"] and not s["player_bust"],
        "unexpected settlement",
    )
    if loop_win(s):
        return "won"
    check("BustBartender" not in s["phases"], "unrecognized victory prompt")
    return "wait"


def enter(game, n):
    def read():
        check(not STOP.exists(), "STOP")
        return transition(_read(game), n)

    def press(phase, key, delay):
        check(wait_for_idle(game.pid, STOP) is not None, "STOP")
        if read() != phase:
            return False
        send_key(key, expected_pid=game.pid)
        log("between", round=n, phase=phase, key=key)
        time.sleep(delay)
        return True

    if read() == "ready":
        return
    with background_cursor(game.pid, mode="continuous"):
        start = time.monotonic()
        taps = 0
        while time.monotonic() - start < 70:
            phase = read()
            if phase == "ready":
                return
            if phase == "won" and taps < 8 and time.monotonic() - start > 5:
                taps += int(press(phase, "ok", 2.8))
            elif phase == "lobby":
                break
            else:
                time.sleep(0.3)
        check(read() == "lobby", "no confirmed lobby")
        time.sleep(3)
        # The level-three counter is directly ahead after the win screen.
        for key, delay in [("up", 0.03)] * 9 + [
            ("talk", 1.7),
            ("ok", 1.2),
            ("ok", 1.6),
            ("ok", 3.2),
        ]:
            if not press("lobby", key, delay):
                break
        for _ in range(40):
            if read() == "ready":
                return
            time.sleep(0.3)
        raise ValueError("no new offer")


def save(n, level=3):
    folders = sorted(BATTLES.glob(f"real{n}[a-z]"))
    dest_report = OUTPUT / f"fair-{n}.jsonl"
    if len(folders) > 1 and dest_report.exists():
        last = json.loads(dest_report.read_bytes().splitlines()[-1])
        if last.get("stop") == "paused":
            dest_report = OUTPUT / f"fair-{n}-{folders[-1].name}.jsonl"
    info = export(folders[-1], dest_report)
    check(info["round"] == n and info["level"] == level, "archive mismatch")
    data = dest_report.read_bytes()
    dest = ROOT / ("partial" if info.get("incomplete") else "examples") / f"fair-battle-{n}.jsonl"
    if info["outcome"] != "paused":
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            with dest.open("xb") as f:
                f.write(data)
        check(dest.read_bytes() == data, "existing replay differs")
    runs = [segment(f) for f in folders]
    summary = summarize(runs)
    (OUTPUT / f"timing-{n}.json").write_text(
        json.dumps(
            {"summary": summary, "segments": runs}, ensure_ascii=False, indent=2
        ),
        encoding="utf8",
    )
    log("archive", **info, keys=summary["steps"], segments=len(folders))
    return info


def _single_navigation(source, events, status, current, *, bell=False):
    """Prove that the last OK opened single selection and no cup was confirmed."""
    saved = archive._read(source)
    last = events[-1]
    plan = last.get("decision") or {}
    if (
        status["stop"] != "waiting_for_input"
        or saved.get("action") != "drive"
        or saved.get("decision") != status
        or saved.get("after") != current
        or status.get("last") != plan
        or plan.get("action") != "pick"
        or type(plan.get("slot")) is not int
        or plan["slot"] not in range(3)
        or any(k in plan for k in ("slots", "pair_step", "opponent_slot", "card"))
        or current.get("coin")
        or current.get("targeting")
        or current.get("lives", 0) <= 0
        or len(current.get("cups", [])) != 3
        or archive._public(current, current["level"], current["round"]) is None
        or not choose_key(current, plan)
        or len(status.get("drinks", [])) != 3
        or not status.get("strategy_id")
        or not status.get("engine_id")
        or status["policy"] != policy_fields(status["policy"])
        or status.get("keys") != len(events)
    ):
        return False
    confirmed = next(
        (i for i in reversed(range(len(events))) if events[i]["key"] == "ok"), None
    )
    if confirmed is None or any(
        e["key"] == "ok"
        and e["before"]["turn"] == current["turn"]
        and e["before"]["phases"] == ["SelectGlassPlayer"]
        for e in events
    ):
        return False
    if bell and (current["level"] != 5 or current.get("focus") or current.get("cursor") is not None
                 or sum(bool(c.get("focus")) for c in current["cups"]) != 1
                 or choose_key(current, plan) not in ("left", "right")
                 or not any(o.get("action") == "pick" and o.get("slot") == plan["slot"]
                            and o.get("loss") == o.get("draw") == 0 for o in last.get("options", []))):
        return False
    # Check the final contiguous sequence against the send log, including
    # focus probes that intentionally moved opposite to the suggested key.
    timing = segment(source)
    if (
        len(timing["steps"]) != len(events)
        or timing["end"].get("stop") != status["stop"]
    ):
        return False
    for i in range(confirmed, len(events)):
        row = events[i]
        step = timing["steps"][i]
        before = row["before"]
        opening = i == confirmed
        if (
            step["clock"] != "send"
            or step["seq"] != i + 1
            or row.get("seq") != i + 1
            or row.get("run") != source.name
            or row.get("pid") != last["pid"]
            or row.get("budget") != status["remaining_budget"]
            or row.get("drinks") != status["drinks"]
            or any(
                row.get(k) != status[k] for k in ("strategy_id", "engine_id", "policy")
            )
            or any(
                type(row.get(k)) is not bool or row[k] != last.get(k)
                for k in ("reset_used", "stimulant_used")
            )
            or "forced" not in row
            or row["forced"] != ("错乱之钟" if bell and not opening else None)
            or row.get("transformed") != []
            or bool(row.get("prior_flip")) != (bell and bool(last.get("prior_flip")))
            or row.get("paid")
            or "cheat" in row
            or (not (opening and bell) and row["decision"] != plan)
            or len(before.get("cups", [])) != 3
            or before["phases"]
            != (["SelectTrickCard"] if opening else ["SelectGlassPlayer"])
        ):
            return False
        # Only the hand cursor and visible cup focus can change during navigation.
        aligned = {
            **before,
            "phases": current["phases"],
            "focus": current["focus"],
            "cursor": current["cursor"],
            "cups": [
                {**c, "focus": now["focus"]}
                for c, now in zip(before["cups"], current["cups"])
            ],
        }
        if opening and bell:
            # full02/17: the last OK consumed the bell, not a drink. Prove
            # the exact card removal before accepting subsequent directions.
            use, index = row["decision"], before.get("cursor")
            hand = before["hand"]
            if (use.get("action") != "use" or use.get("card") != "错乱之钟"
                    or type(index) is not int or not 0 <= index < len(hand)
                    or not hand[index] or hand[index].get("id") != 5
                    or before.get("focus") != "card:5" or choose_key(before, use) != "ok"):
                return False
            aligned["hand"] = hand[:index] + hand[index+1:]
        if aligned != current:
            return False
        expected = choose_key(before, row["decision"])
        if opening:
            if expected != "ok":
                return False
        elif (
            row["key"] not in ("left", "right")
            or not row.get("verify_single")
            or expected not in ("left", "right")
            or (expected != row["key"] and step.get("reason") != "recover_focus")
        ):
            return False
    return True


def _stalled_pick(source, events, status, s):
    """A stalled single pick may only resume with navigation, never a blind OK."""
    saved = archive._read(source)
    last = events[-1]
    before = last["before"]
    d = last["decision"]
    if (status["stop"] != "waiting_for_input" or saved.get("decision") != status
            or saved.get("after") != s or saved.get("action") != "drive"
            or status.get("last") != d or d.get("action") != "pick"
            or last.get("key") not in ("ok", "left", "right") or not last.get("verify_single")
            or any(k in d for k in ("slots", "card", "opponent_slot", "pair_step"))
            or last.get("forced") or last.get("paid") or last.get("transformed")
            or last.get("prior_flip") or s.get("coin") or s.get("targeting") or s.get("focus")
            or s["level"] != 5 or s["phases"] != ["SelectGlassPlayer"]
            or len(s["cups"]) != 3 or len(before["cups"]) != 3 or any(c["known"] for c in s["cups"])
            or status["drinks"] != last["drinks"] or len(last["drinks"]) != 3
            or last.get("policy") != status["policy"] or status["keys"] != len(events)
            or dict(before, cups=[dict(c, focus=s["cups"][i]["focus"])
                                  for i, c in enumerate(before["cups"])]) != s
            or choose_key(s, d) not in ("left", "right")):
        return False
    return (last["key"] != "ok" or choose_key(before, d) == "ok") and any(
        o.get("action") == "pick" and o.get("slot") == d["slot"] and o.get("loss") == o.get("draw") == 0
        for o in last.get("options", []))


def manual_checkpoint(source, initial, status, s, pid):
    """Explicit desktop resume after STOP. Never repeat a pending confirmation."""
    saved = archive._read(source)
    n = initial["expected_round"]
    if (STOP.exists() or initial.get("expected_pid") != pid or not initial.get("resume_safe_pick")
            or source.name[:-1] != f"real{n}" or source.name[-1] not in _segments(initial)[:-1]
            or s["mode"] != "fair" or s["level"] != 5 or s["round"] != n
            or saved.get("after") != s or saved.get("decision") != status
            or status["stop"] != "stopped" or not 0 <= status["remaining_budget"] <= initial["budget"]
            or s.get("targeting") or s.get("coin") or s["player_bust"] or s["opponent_bust"]):
        return None
    last = next(reversed(list(archive._events(source))), None)
    if not last or last.get("pid") != pid or last.get("policy") != status["policy"]:
        return None
    new_offer = s["phases"] == ["PlayDrinkToBoard"] and len(s["deck"]) == 3 and (
        s["turn"] == last["before"]["turn"] + 1 or last["before"]["phases"] == ["SuggestChangeRules"])
    if not new_offer and (
        last.get("key") not in ("left", "right", "up", "down")
        or last.get("transformed") or last.get("forced") or last.get("paid")
        or s["phases"] not in (["PlayDrinkToBoard"], ["SelectTrickCard"],
                               ["SelectGlassPlayer"], ["DrawCard"], ["SuggestChangeRules"])
        or _same_board(last["before"]) != _same_board(s)
    ):
        return None
    req = dict(initial, **status["policy"], id=f"real{n}"+chr(ord(source.name[-1])+1),
               budget=status["remaining_budget"], drinks=s["deck"] or status["drinks"],
               expected_checkpoint=deepcopy(s), reset_used=not new_offer and last.get("reset_used", False),
               stimulant_used=not new_offer and last.get("stimulant_used", False))
    req.pop("expected_round")
    for key in ("takeover_previous", "takeover_partial", "takeover_paid", "takeover_target",
                "takeover_untracked_pick", "takeover_transformed", "takeover_second", "forced", "turn"):
        req.pop(key, None)
    return req


def _same_board(s):
    return dict(s, focus=None, cursor=None, cups=[dict(c, focus=False) for c in s["cups"]])


def recovery(n, pid, initial, previous, status, s):
    """Build a single checked continuation. No second purchase or replay of a card."""
    if (
        STOP.exists()
        or status["stop"] not in ("waiting_for_input", "no_decision", "round_changed")
        or s["level"] != initial.get("expected_level", 3)
        or s["round"] != n
        or s["mode"] != "fair"
        or initial.get("expected_pid") != pid
        or initial.get("expected_round") != n
        or any(
            k in initial
            for k in ("forced", "resume_pair", "resume_target", "resume_rules")
        )
        or previous[:-1] != f"real{n}"
        or previous[-1] not in _segments(initial)[:-1]
        or type(status.get("remaining_budget")) is not int
        or not 0 <= status["remaining_budget"] <= initial["budget"]
    ):
        return None
    source = BATTLES / previous
    events = list(archive._events(source))
    evt = events[-1] if events else {}
    if (
        evt.get("pid") != pid
        or evt["before"]["turn"] != s["turn"]
        or evt["budget"] != status["remaining_budget"]
    ):
        return None
    if status["stop"] == "round_changed":
        saved = archive._read(source)
        if (not initial.get("resume_safe_pick") or saved.get("decision") != status
                or not archive._draw_to_rules(saved, s) or evt.get("key") != "ok"
                or evt["before"].get("level") != 5 or evt["before"].get("round") != n
                or evt["decision"].get("action") != "pick" or evt.get("policy") != status["policy"]
                or status.get("keys") != len(events) or status.get("last") != evt["decision"]):
            return None
        kind = "expected_checkpoint"
    elif s["phases"] == ["SuggestChangeRules"]:
        kind = "resume_rules"
    elif s.get("targeting"):
        if initial.get("resume_safe_pick"):
            # An intent in events.jsonl is not evidence of a completed send.
            timing = segment(source)
            if (status.get("keys") != len(events) or status.get("last") != evt.get("decision")
                    or timing["end"].get("stop") != status["stop"]
                    or len(timing["steps"]) != len(events)
                    or any(t["clock"] != "send" or t["seq"] != i
                           for i, t in enumerate(timing["steps"], 1) if t["turn"] == s["turn"])):
                return None
        kind = "resume_target"
    elif initial.get("resume_safe_pick") and _stalled_pick(source, events, status, s):
        kind = "expected_resume_state"
    elif s["phases"] == ["SelectGlassPlayer"] and evt.get("key") in ("left", "right"):
        if "slots" in evt.get("decision", {}):
            kind = "resume_pair"
        elif (initial.get("resume_safe_pick") and initial.get("verify_target_focus")
              and evt.get("forced") == "错乱之钟"
              and evt.get("bell_rank") == initial.get("bell_rank")
              and _single_navigation(source, events, status, s, bell=True)):
            kind = "expected_checkpoint"
        elif _single_navigation(source, events, status, s):
            kind = "expected_resume_state"
        else:
            return None
    else:
        return None
    name = previous[:-1] + chr(ord(previous[-1]) + 1)
    req = {
        **initial,
        **status["policy"],
        "id": name,
        kind: deepcopy(s) if kind in ("expected_resume_state", "expected_checkpoint") else previous,
        "budget": status["remaining_budget"],
        "drinks": status["drinks"],
        "reset_used": evt.get("reset_used", False),
        "stimulant_used": evt.get("stimulant_used", False),
    }
    req.pop("expected_round")
    for key in ("takeover_previous", "takeover_partial", "takeover_paid", "expected_checkpoint",
                "takeover_target", "takeover_untracked_pick", "takeover_transformed", "takeover_second"):
        req.pop(key, None)
    if kind == "expected_checkpoint":
        req["expected_checkpoint"] = deepcopy(s)
    if evt.get("goal"):
        req.update(goal=evt["goal"], kiss_used=bool(evt.get("kiss_used")))
    if kind == "expected_resume_state":
        req["expected_resume_slot"] = status["last"]["slot"]
    if kind == "resume_target" and initial.get("resume_safe_pick"):
        req["expected_checkpoint"] = deepcopy(s)
    if kind == "expected_checkpoint" and s["phases"] == ["SelectGlassPlayer"]:
        req.update(forced="错乱之钟", turn=s["turn"], bell_slot=status["last"]["slot"],
                   prior_flip=bool(evt.get("prior_flip")))
    # The pilot rechecks the same invariants against a fresh snapshot on start.
    if kind == "resume_rules":
        _resume_rules(BATTLES / name, req, s, req["budget"], pid)
    elif kind in ("resume_target", "resume_pair"):
        _resume_selection(BATTLES / name, req, s, req["drinks"], req["budget"])
    return req


def _rejection_reason(source, pid, initial, status, current):
    """Explain a failed check using recorded evidence only. Never grant a resume."""
    if STOP.exists():
        return "仍有停止请求"
    if pid != initial.get("expected_pid"):
        return "游戏进程已更换"
    if (current["level"], current["round"]) != (initial.get("expected_level", 3), initial["expected_round"]):
        return "关卡或场次已变化"
    if source.name[-1] == _segments(initial)[-1]:
        return "本场已达到恢复次数上限"
    saved = archive._read(source)
    previous = saved.get("after")
    if not previous or saved.get("decision") != status:
        return "缺少完整的停止记录"
    if previous.get("turn") != current["turn"]:
        return "已进入其他回合"
    if previous != current:
        if _same_board(previous) == _same_board(current):
            return "操作焦点已变化"
        return "公开局面已变化"
    rows = list(archive._events(source))
    if not rows or status.get("keys") != len(rows):
        return "按键记录不完整"
    last = rows[-1]
    if last.get("pid") != pid or last.get("policy") != status.get("policy"):
        return "上次操作的进程或策略已变化"
    if last.get("budget") != status.get("remaining_budget"):
        return "上次操作与剩余预算不一致"
    trace = segment(source)["steps"]
    if len(trace) != len(rows) or any(t["clock"] != "send" for t in trace
                                     if t["turn"] == current["turn"]):
        return "缺少本回合按键发送记录，无法确认是否已操作"
    if current["phases"] == ["SelectGlassPlayer"]:
        if any(t["turn"] == current["turn"] and t["action"] == "pick" and t["key"] == "ok"
               and r["before"]["phases"] == current["phases"] for t, r in zip(trace, rows)):
            return "选杯确认键已发送，未核实结果，避免重复确认"
        if sum(bool(c.get("focus")) for c in current["cups"]) != 1:
            return "未定位到唯一的选杯焦点"
        if last.get("forced") == "错乱之钟":
            if last.get("bell_rank") != initial.get("bell_rank"):
                return "错乱之钟等级与断点不一致"
            return "无法核实出钟后的手牌与选杯路径"
        return "无法核实上次选杯的目标和移动记录"
    if current.get("coin"):
        return "抛币结果尚未核实"
    if last.get("key") == "ok":
        return "上次确认键已发送，未核实操作结果"
    return "当前阶段缺少可安全接续的操作记录"


def require_recovery(n, pid, initial, previous, status, current, *, manual=False):
    source = BATTLES / previous
    if manual and status["stop"] == "stopped":
        request = manual_checkpoint(source, initial, status, current, pid)
    else:
        request = recovery(n, pid, initial, previous, status, current)
    if not request:
        try:
            reason = _rejection_reason(source, pid, initial, status, current)
        except (OSError, KeyError, TypeError, ValueError):
            reason = "未能核对本场操作记录"
        raise ValueError(f"{reason}，本次未发送输入")
    return request


def play(n, pid, level=3, *, from_win=True, takeover=None):
    check(not any(BATTLES.glob(f"real{n}[a-z]")), "battle exists")
    with closing(Runtime()) as game:
        check(game.pid == pid, "game process changed")
        if from_win:
            check(level == 3 and n > 4, "unverified lobby route")
            enter(game, n)
        if takeover is None:
            check(confirmed_offer(_read(game), n, level), "offer changed")
        else:
            check(level == 5 and _read(game) == takeover, "接管局面已变化")
    request = {
        "id": f"real{n}a",
        "action": "drive",
        "cursor_mode": "continuous",
        "limit": 900,
        "budget": 500,
        "follow_strategy": True,
        "hud": str(ROOT / ".local" / "turns.sqlite"),
        "screenshots": False,
        "offer_probes": 2,
        "finish_safe_offer": True,
        "verify_target_focus": True,
        "expected_pid": pid,
        "expected_level": level,
        "expected_round": n,
    }
    if takeover is not None:
        from tools.takeover import boundary, table_context
        phase = boundary(takeover)
        request.update(expected_checkpoint=deepcopy(takeover), takeover_previous=None,
                       takeover_partial=True, drinks=takeover["deck"],
                       takeover_paid=phase in ("PlayDrinkToBoard", "SuggestChangeRules")
                                      and takeover["reroll_cost"] > 0)
        if phase in ("SelectTrickCard", "SelectGlassPlayer"):
            request.update(table_context(takeover))
    return drive_segments(n, pid, level, request, request)


def _retry_target(status, s, request):
    from pukey.pilot import TARGETS
    d = status.get("last") or {}
    return (request.get("resume_safe_pick") and request.get("verify_target_focus")
            and s.get("level") == 5 and status.get("stop") == "waiting_for_input"
            and s.get("targeting") == TARGETS["查验"] and not s.get("coin")
            and d.get("action") == "target" and d.get("card") == "查验")


def drive_segments(n, pid, level, request, current):
    resumed = {}
    for _ in _segments(request):
        status = segment_run(n, current)
        if status["stop"] in ("settlement", "certain_loss"):
            return save(n, level)
        check(
            status["stop"] in ("waiting_for_input", "no_decision")
            or (level == 5 and request.get("resume_safe_pick") and status["stop"] == "round_changed"),
            "inspect driver stop",
        )
        with closing(Runtime()) as game:
            check(game.pid == pid, "game process changed")
            s = _read(game)
            attempts = resumed.get(s["turn"], 0)
            if attempts:
                check(attempts < 4 and _retry_target(status, s, request),
                      "本回合多次停顿，未能安全接续")
                # Re-read after a short cooldown. Never repeat a card, a purchase or a drink.
                log("refocus", round=n, turn=s["turn"], attempt=attempts + 1)
                for _ in range(5 * attempts):
                    check(not STOP.exists(), "STOP")
                    time.sleep(.10)
                fresh = _read(game)
                check(_same_board(s) == _same_board(fresh), "重试期间局面已变")
                s = fresh
            resumed[s["turn"]] = attempts + 1
            if (s.get("coin") and s.get("targeting") and status["stop"] == "waiting_for_input"
                    and (status.get("last") or {}).get("card") == "天堂地狱"):
                # A stale toss can outlive a direction probe (challenge 56).
                # Wait only for the indicator. recovery still checks the full
                # action history, target, turn, funds and latest public board.
                for _ in range(12):
                    time.sleep(.4)
                    game.invalidate_objects()
                    updated = _read(game)
                    if updated != s:
                        check(updated == dict(s, coin=False), "board changed during coin check")
                        s = updated
                        break
            current = require_recovery(n, pid, request, current["id"], status, s)
    raise ValueError("segment limit reached")


def segment_run(n, request):
    path = OUTPUT / (request["id"] + ".json")
    path.write_text(json.dumps(request, ensure_ascii=False), encoding="utf8")
    log("start", round=n, run=request["id"])
    # New interpreter each battle so solver upgrades only load at a boundary.
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "pukey", "pilot", str(path)],
        cwd=ROOT,
        capture_output=True,
        encoding="utf8",
        check=False,
    )
    check(result.returncode == 0, (result.stderr + result.stdout)[-500:])
    status = json.loads(result.stdout)["decision"]
    log(
        "stop",
        round=n,
        run=request["id"],
        stop=status["stop"],
        outcome=status["outcome"],
        remaining=status["remaining_budget"],
        engine=status["engine_id"],
    )
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=int, required=True)
    parser.add_argument("--last", type=int, required=True)
    parser.add_argument("--pid", type=int, required=True)
    args = parser.parse_args()
    OUTPUT.mkdir(exist_ok=True, parents=True)
    check(0 < args.first <= args.last < args.first + 30, "invalid range")
    previous = next((b for b in archive.battles() if len(b["id"]) == 32), None)
    check(
        previous
        and previous["level"] == 3
        and previous["round"] == args.first - 1
        and previous["outcome"] == "win",
        "no preceding victory",
    )
    for n in range(args.first, args.last + 1):
        if play(n, args.pid)["outcome"] != "win":
            break


if __name__ == "__main__":
    main()
