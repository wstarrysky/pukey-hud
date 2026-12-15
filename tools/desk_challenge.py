"""Desktop-owned fair series. Only the Rust host starts a new worker."""

import json
import math
import time
import traceback
from contextlib import closing, redirect_stdout
from datetime import datetime, timezone

from pukey import archive, desktop, feed, pilot, runtime
from tools import fair99, road99, road_lobby, streak
from tools.desk_engine import _bind, _image, _progress, _verify
from tools.road_lobby import dialogue, focus
from tools.streak import check

SERIES = "full02"
RESULTS = ("WB_SoulTrickResult_C", "WB_SoulResult_C")


def _write(path, item):
    with path.open("a", encoding="utf8") as stream:
        stream.write(json.dumps(item, ensure_ascii=False) + "\n")


def _elapsed(start):
    return round((time.monotonic() - start) * 1000)


def _offer_labels(view):
    """The default focus can be either choice. Other yes/no dialogs are not offers."""
    if view.get("active") != "WB_Choise_C" or focus(view) not in ("喝下", "不喝"):
        return None
    rows = view["widgets"]
    if not any(w["widget"] == "WB_Choise_C" and set(w["texts"]) == {"不喝", "喝下"} for w in rows):
        return None
    labels = [w["texts"] for w in rows if w["widget"] == "WB_CommonDialogue_ForSearch_C"]
    if len(labels) == 1 and len(labels[0]) >= 2 and "之魂" in labels[0][0]:
        return labels[0]
    return None


class QuickLobby(fair99.FairLobby):
    def finish(self):
        self.progress("已胜利 · 处理结算对话")
        return super().finish()

    def activate_lobby(self, user, hwnd):
        """If focus was refused, activate only a verified visible game client in free roam."""
        import ctypes
        from ctypes import wintypes as w

        from pukey.cursor import _dragging

        start = time.monotonic()
        if self.state()["phases"] or self.visible()["active"] or _dragging(user):
            return False
        window, rect = w.HWND(hwnd), w.RECT()
        user.WindowFromPoint.restype = w.HWND
        if not user.GetClientRect(window, ctypes.byref(rect)):
            return False
        if user.GetForegroundWindow() == hwnd:
            return False
        for x, y in ((.15, .25), (.85, .25), (.15, .75), (.85, .75)):
            pt = w.POINT(round(rect.right*x), round(rect.bottom*y))
            if not user.ClientToScreen(window, ctypes.byref(pt)) or user.WindowFromPoint(pt) != hwnd:
                continue
            if _dragging(user) or road_lobby.STOP.exists():
                return False
            if not user.SetCursorPos(pt.x, pt.y):
                return False
            actual, owner = w.POINT(), w.DWORD()
            if (not user.GetCursorPos(ctypes.byref(actual)) or (actual.x, actual.y) != (pt.x, pt.y)
                    or user.WindowFromPoint(actual) != hwnd or _dragging(user)
                    or not user.GetWindowThreadProcessId(window, ctypes.byref(owner))
                    or owner.value != self.pid or road_lobby.STOP.exists()):
                return False
            if user.GetForegroundWindow() != hwnd:
                user.mouse_event(0x0002 | 0x0004, 0, 0, 0, 0)
            time.sleep(.18)
            self.timing("activation", start, focused=user.GetForegroundWindow() == hwnd)
            return True
        return False

    def visible(self):
        for _ in range(16):
            check(not road_lobby.STOP.exists(), "STOP")
            try:
                v = self.ui.stable(.025)
                if v["stable"]:
                    return v
            except ValueError as exc:
                if str(exc) not in ("界面正在切换", "视口正在切换", "界面挂载已变化"):
                    raise
            time.sleep(.02)
        raise ValueError("界面未稳定")

    def until(self, test, message, timeout=6):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            v = self.visible()
            if test(v):
                return v
            time.sleep(.035)
        raise ValueError(message)

    def progress(self, text):
        _progress(road_lobby.ROOT.parent, self.n, 0, text)

    def timing(self, part, start, **extra):
        _write(road_lobby.ROOT / "lobby-timing.jsonl", dict(
            utc=datetime.now(timezone.utc).isoformat(), number=self.n, part=part,
            elapsed_ms=_elapsed(start), **extra))

    def face_wall(self, yaw):
        self.progress("转向墙画" if yaw == 90 else "转向盔甲和吧台")
        start = time.monotonic()
        super().face_wall(yaw)
        self.timing("turn", start, yaw=yaw)

    def walk(self, points, *, heading=-90):
        start = time.monotonic()
        self.progress("移动中 · " + str(points[-1]) if points else "核对当前站位")
        self.until(lambda v: not v["active"], "移动前仍在菜单中")
        check(not self.state()["phases"], "移动前仍在对局中")
        presses = 0

        def position():
            s = self.explore.observe()
            check(not road_lobby.STOP.exists() and s["level"] == 5 and s["round"] == self.n
                  and 92 < s["xyz"][2] < 100 and abs(s["yaw"] - heading) < 5, "移动时视角或位置变化")
            return s

        def axis():
            x, y, _ = pos["xyz"]
            a = math.radians(pos["yaw"])
            c, d = math.cos(a), math.sin(a)
            return (tx-x)*c + (ty-y)*d, (ty-y)*c - (tx-x)*d

        # Returning from the victory screen can briefly expose the new round
        # before its exploration camera and pawn are both ready. Only poll here.
        while True:
            try:
                position()
                break
            except (ValueError, OSError):
                if _elapsed(start) >= 8000 or road_lobby.STOP.exists() or self.state()["phases"]:
                    raise
                time.sleep(.12)
        for tx, ty in points:
            stale = 0
            for _ in range(42):
                pos = position()
                f, r = axis()
                idx = 0 if abs(f) > abs(r) else 1
                gap = (f, r)[idx]
                if abs(gap) < 5:
                    break
                key = (("up", "down"), ("right", "left"))[idx][gap < 0]
                origin = pos["xyz"][:2]

                def hold(gap=gap, idx=idx):
                    nonlocal pos
                    end = time.monotonic() + min(.72, abs(gap) / 125)
                    while time.monotonic() < end:
                        time.sleep(.009)
                        pos = position()
                        distance = axis()[idx] * (1 if gap > 0 else -1)
                        if distance <= (9 if abs(gap) > 24 else 4):
                            break

                desktop.send_key(key, expected_pid=self.pid, hold=hold)
                presses += 1
                time.sleep(.05)
                stale = stale + 1 if math.dist(origin, position()["xyz"][:2]) < 1 else 0
                if stale:
                    time.sleep(.16)
                check(stale < 10, f"路线受阻，目标 {tx},{ty}，起点 {origin}")
            else:
                raise ValueError("站位未对准")
        time.sleep(.09)
        self.timing("walk", start, points=points, presses=presses)
        return position()

    def inspect(self, points, *, heading=-90):
        start = time.monotonic()
        self.pending_offer = None
        labels = _offer_labels(self.visible())
        if labels:
            pos = self.explore.observe()
            check(pos["level"] == 5 and pos["round"] == self.n and not self.state()["phases"]
                  and abs(pos["yaw"] - heading) < 5 and 92 < pos["xyz"][2] < 100
                  and math.dist(pos["xyz"][:2], points[-1]) <= 14,
                  "当前灵魂报价与预期站位不符")
            self.pending_offer = labels
            self.progress(f"接续报价 · {labels[0]}")
            return labels
        s = self.walk(points, heading=heading)
        if not s["prompt_visible"]:
            time.sleep(.12)
            if not self.explore.observe()["prompt_visible"]:
                return []
        v = self.visible()
        check(any(w["widget"] == "WB_InteractInputButton_C" and w["texts"] == ["查看"]
                  for w in v["widgets"]), "未确认查看提示")
        self.key("talk", .15)
        self.until(dialogue, "未出现灵魂对话")
        self.key("ok", .10)
        v = self.until(_offer_labels, "未收到灵魂报价")
        self.timing("inspect_with_walk", start, points=points)
        self.pending_offer = _offer_labels(v)
        return self.pending_offer

    def soul(self, name, *, site=None):
        start = time.monotonic()
        v = self.visible()
        labels = _offer_labels(v)
        check(labels and labels == self.pending_offer, "未确认灵魂选项或报价变化")
        before = self.state()["coins"]
        if name:
            check(name == labels[0] and before >= 50, "报价或余额变化")
        target = "喝下" if name else "不喝"
        if focus(v) != target:
            self.key("right" if name else "left", .06)
            confirm = self.until(lambda x: focus(x) == target, "未选中" + target)
        else:
            confirm = self.visible()
        check(_offer_labels(confirm) == labels and focus(confirm) == target
              and self.state()["coins"] == before, "确认前报价、焦点或余额变化")
        self.pending_offer = None
        if not name:
            self.key("ok", .15)
            self.until(lambda v: not v["active"], "等待返回酒吧")
            road_lobby.record("declined", number=self.n, soul=labels[0], site=site)
            return
        self.progress(f"{site} · 购买{name}")
        self.key("ok", .08)
        end = time.monotonic() + 8
        while (coins := self.state()["coins"]) == before and time.monotonic() < end:
            time.sleep(.035)
        check(before - coins == 50, "扣款未确认，禁止重买")
        debit = _elapsed(start)
        road_lobby.record("soul", number=self.n, site=site, soul=name, coins_before=before, coins=coins)
        self.finish_purchase(self.until(
            lambda v: dialogue(v) or v["active"] in RESULTS, "未见购买结果", 10))
        self.timing("purchase", start, site=site, soul=name, debit_ms=debit)

    def finish_purchase(self, v):
        check(dialogue(v) or v["active"] in RESULTS, "不能确认购买结果")
        if dialogue(v):
            self.key("ok", .15)
        v = self.until(lambda v: v["active"] in RESULTS, "未收到升级提示", 10)
        for _ in range(5):
            check(v["active"] in RESULTS, "购买结果页已变化，未确认其他菜单")
            if focus(v) == "OK":
                self.key("ok", .15)
                self.until(lambda x: not x["active"] and not dialogue(x), "升级提示未关闭")
                return
            if v["active"] == "WB_SoulTrickResult_C":
                self.key("down", .13)
            else:
                time.sleep(.08)
            v = self.visible()
        raise ValueError("升级确认未就绪")

    def before_wall_return(self, receipt, view):
        if receipt["event"] == "soul" and (dialogue(view) or view["active"] in RESULTS):
            self.finish_purchase(view)
        else:
            super().before_wall_return(receipt, view)


def _resume_step(root, s):
    check(s["level"] == 5 and s["mode"] == "fair", "请先进入挑战模式")
    n = s["round"]
    status = fair99.progress(SERIES)
    if n in status["won"] and s["opponent_bust"] and not s["player_bust"] and "BustBartender" in s["phases"]:
        check(n < 99, "挑战已完成")
        return "victory"
    check(status["next_unverified"] == n, "当前场次与连续实打记录不符")
    series = root / SERIES
    if not s["phases"]:
        path = series / "challenge.jsonl"
        rows = [json.loads(line) for line in path.read_bytes().splitlines()] if path.exists() else []
        current = [r for r in rows if r.get("number", r.get("round")) == n]
        if not current:
            return "lobby"
        if (current[-1].get("site") in ("留声机", "左画", "右画", "盔甲")
                and current[-1]["event"] in ("soul", "no_offer", "declined")):
            return "wall_return"
        raise ValueError("采购尚未确认，请先回到本场首轮酒单再恢复，避免重复购买")
    if (series / "l5-01" / "reports" / f"card-{n}.json").is_file():
        return "continue"
    check(streak.confirmed_offer(s, n, 5), "请先进入本场首轮酒单")
    return "offer"


def resume_probe(root):
    with (_bind(runtime, GAME=_image()), _bind(fair99, ROOT=root), closing(runtime.Runtime()) as game):
        s = pilot._read(game)
        return {"pid": game.pid, "round": s["round"], "step": _resume_step(root, s)}


def hud_fields(frame):
    state = frame.get("state") or {}
    fields = {k: state[k] for k in ("player", "player_max", "opponent", "opponent_max", "phase",
                                     "coins", "lives", "drinks", "known") if k in state}
    decision = frame.get("decision") or {}
    top = next(iter(frame.get("options") or []), {})
    if decision.get("action") and all(top.get(k) == decision.get(k)
                                      for k in ("action", "card", "slot", "slots", "index")):
        fields.update({k: top[k] for k in ("win", "loss") if top.get(k) is not None})
    return fields


def publish_path(root, frame):
    """Use the very same public frame as the driver; never run a second solver."""
    state = frame.get("state")
    if (not isinstance(state, dict) or frame.get("source") != "live"
            or frame.get("mode", "fair") != "fair" or "cheat" in frame
            or state.get("mode", "fair") != "fair" or "cheat" in state):
        return
    try:
        tmp = root / "decision.tmp"
        tmp.write_text(json.dumps(frame, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                       encoding="utf8")
        tmp.replace(root / "decision.json")
    except (OSError, ValueError, TypeError):
        # The display is a disposable snapshot, not the archive or an action gate.
        return


def run(root, data):
    check(set(data) == {"pid", "round", "step", "card", "budget"}, "挑战参数不匹配")
    pid, n, step, budget = (data[k] for k in ("pid", "round", "step", "budget"))
    check(type(pid) is int and pid > 0 and type(n) is int and 1 <= n <= 99
          and type(budget) is int and 0 <= budget <= 2400, "挑战参数无效")
    stop = root / "STOP"
    check(not stop.exists(), "STOP")
    card, _ = _verify(data["card"])
    check(card["params"].get("attack") and card["params"].get("rescue_calm"), "需要强攻保护卡")
    root.mkdir(exist_ok=True, parents=True)
    local = root / ".local"
    local.mkdir(exist_ok=True)
    emit, play = feed.emit, road99.play

    def publish(frame):
        result = emit(frame)
        publish_path(root, result)
        state = frame.get("state") or {}
        _progress(root, state.get("round", n), state.get("turn", 0),
                  (frame.get("decision") or {}).get("title") or frame.get("stop") or "等待下一帧",
                  **hud_fields(frame))
        return result

    def match(*args, **kwargs):
        result = play(*args, **kwargs, resume_safe_pick=True)
        _write(root / "results.jsonl", {"round": result["round"], "strategy": card["id"], "result": result})
        return result

    _progress(root, n, 0, "核对游戏与全实打记录")
    with (_bind(runtime, GAME=_image()), _bind(fair99, ROOT=root, FairLobby=QuickLobby),
          _bind(road99, PROJECT=root, attack_card=lambda: card, play=match),
          _bind(archive, ROOT=local / "battles"), _bind(feed, PATH=local / "panel.sqlite", emit=publish),
          _bind(pilot, STOP=stop), _bind(streak, STOP=stop), _bind(road_lobby, STOP=stop),
          (root / "driver.log").open("a", encoding="utf8", buffering=1) as log, redirect_stdout(log)):
        with closing(runtime.Runtime()) as game:
            s = pilot._read(game)
            check(game.pid == pid and s["level"] == 5 and s["round"] == n, "挑战位置已改变")
        if step == "continue":
            step = _resume_step(root, s)
        if not (root / "batch.json").exists():
            (root / "batch.json").write_text(json.dumps({
                "name": "挑战全实打 · 强进攻", "level": 5, "first": n, "goal": "advance", "budget": budget,
                "created": datetime.now().astimezone().isoformat(), "strategy": card["id"]}), encoding="utf8")
        try:
            progress = fair99.run(SERIES, pid, n, step=step, budget=budget)
        except Exception as exc:
            traceback.print_exc(file=log)
            if not stop.exists():
                # A long-lived worker may have advanced well past its launch round.
                try:
                    latest = json.loads((root / "progress.json").read_bytes())
                except (OSError, ValueError):
                    latest = {}
                _progress(root, latest.get("round", n), latest.get("turn", 0), str(exc))
                raise
            return {"message": "已手动停止", "won": fair99.progress(SERIES)["won"]}
    return {"message": f"全实打已胜 {len(progress['won'])} 场，查看归档了解结算", "won": progress["won"]}
