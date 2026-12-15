"""Verified, keyboard-only interactions between real challenge matches."""
import json
import math
import time
from contextlib import ExitStack
from datetime import datetime, timezone

from pukey.desktop import send_key
from pukey.pilot import STOP, _read
from pukey.runtime import Runtime
from tools.explore_public import Explore
from tools.road99 import ROOT
from tools.streak import check, confirmed_offer
from tools.visible_prompts import Visible


def record(kind, **details):
    ROOT.mkdir(exist_ok=True, parents=True)
    item = {"utc": datetime.now(timezone.utc).isoformat(), "event": kind, **details}
    line = json.dumps(item, ensure_ascii=False)
    with (ROOT / "challenge.jsonl").open("a", encoding="utf8") as f:
        f.write(line + "\n")
    print(line, flush=True)


def focus(view):
    return (view.get("focus") or {}).get("text") if view.get("stable") else None


def dialogue(view):
    if (view.get("active") or not view.get("stable")
            or [w["widget"] for w in view["widgets"]] != ["WB_SharedDialogue_C"]):
        return None
    return "".join(view["widgets"][0]["texts"]) or None


class Lobby(ExitStack):
    def __init__(self, pid, number):
        super().__init__()
        self.pid = pid
        self.n = number
        self.runtime = Runtime()
        self.callback(self.runtime.close)
        self.ui = Visible()
        self.callback(self.ui.close)
        self.explore = Explore()
        self.callback(self.explore.close)
        check(all(p.pid == pid for p in (self.ui, self.runtime, self.explore)), "游戏进程已变")

    def state(self):
        s = _read(self.runtime)
        check(s["level"] == 5 and s["round"] == self.n and not STOP.exists(), "挑战进度已变")
        return s

    def key(self, key, wait=.38):
        self.state()
        send_key(key, expected_pid=self.pid)
        time.sleep(wait)

    def visible(self):
        for _ in range(6):
            try:
                view = self.ui.stable()
            except ValueError as exc:
                if str(exc) != "界面正在切换":
                    raise
                time.sleep(.12)
                continue
            if view["stable"]:
                return view
        raise ValueError("过场尚未稳定")

    def finish(self):
        check(self.n < 99, "保留最终结算")
        # A press can finish the typewriter effect without advancing a line.
        # Count consecutive presses on this line only. Never reuse a dialogue
        # retry on the upgrade button, a purchase, or another menu.
        delays = (1.85, 2.2, 3, 4, 6)
        previous, presses, lines = None, 0, 0
        start = changed = time.monotonic()
        while time.monotonic() - start < 180 and time.monotonic() - changed < 45:
            s = self.state()
            check(s["opponent_bust"] and not s["player_bust"] and "BustBartender" in s["phases"],
                  "没有确认单独获胜")
            view = self.visible()
            if view["active"] == "WB_LevelUpOk_C" and focus(view) == "OK":
                if self.visible() != view:
                    continue
                self.key("ok", 4.2)
                # Confirm the actual advance. A slow loading screen never
                # authorizes another OK or movement in the next lobby.
                deadline = time.monotonic() + 16
                while time.monotonic() < deadline:
                    check(not STOP.exists(), "STOP")
                    after = _read(self.runtime)
                    check(after["level"] == 5 and after["round"] in (self.n, self.n + 1),
                          "升级后挑战进度异常")
                    if after["round"] == self.n + 1 and not after["phases"]:
                        break
                    time.sleep(.2)
                else:
                    raise ValueError("已发送升级确认，未读到下一场酒吧，未重复确认")
                self.n += 1
                result = self.status()
                record("victory", number=self.n - 1, turn=s["turn"], player=s["player"],
                       cap=s["player_max"], opponent=s["opponent"], target=s["opponent_max"],
                       coins=s["coins"], lives=s["lives"], dialogue_lines=lines)
                return result
            message = dialogue(view)
            if not message or view.get("focus"):
                time.sleep(.3)
                continue
            if message != previous:
                previous, presses = message, 0
                lines += 1
                changed = time.monotonic()
            if presses >= len(delays):
                raise ValueError("胜利对话连续确认后仍未推进，已停止重试")
            time.sleep(.12)
            if self.visible() != view:
                continue
            self.key("ok", delays[presses])
            presses += 1
            record("victory_dialogue", number=self.n, line=lines, attempt=presses)
        raise ValueError("胜利过场未出现可确认的升级按钮")

    def status(self):
        s = self.state()
        return {k: s[k] for k in ("round", "player_max", "coins", "lives", "phases")}

    def rematch(self):
        """A draw goes straight to another first offer, without a lobby or level-up."""
        prev = self.state()
        check("BustBoth" in prev["phases"] and prev["opponent_bust"] and prev["player_bust"],
              "没有确认同归")
        seen = set()
        for _ in range(40):
            s = self.state()
            if confirmed_offer(s, self.n, 5):
                check(s["lives"] == prev["lives"], "重赛备用生命变化")
                record("rematch", **self.status())
                return
            message = dialogue(self.visible())
            if message and message not in seen and len(seen) < 5 and "BustBoth" in s["phases"]:
                seen.add(message)
                self.key("ok", 1.7)
            else:
                time.sleep(.4)
        raise ValueError("重赛未进入同一场首单")

    def activate_lobby(self, user, hwnd):
        """Only the interactive desktop challenge worker can request a viewport click."""
        return False

    def face_wall(self, yaw):
        """Turn between the two verified lobby headings. Read back each movement."""
        import ctypes
        from ctypes import wintypes

        from pukey.cursor import _dragging
        from pukey.desktop import game_window

        check(yaw in (-90, 90) and not self.state()["phases"] and not self.visible()["active"],
              "只允许在酒吧内转身")
        user, hwnd = game_window()
        window = wintypes.HWND(hwnd)
        user.GetForegroundWindow.restype = wintypes.HWND
        owner = wintypes.DWORD()
        check(user.GetWindowThreadProcessId(window, ctypes.byref(owner)) and owner.value == self.pid,
              "转身前游戏进程已变")
        previous = None
        attempts = 0
        clicked = False
        deadline = time.monotonic() + 90
        try:
            while attempts < 18 and time.monotonic() < deadline:
                s = self.explore.observe()
                check(s["level"] == 5 and s["round"] == self.n and not STOP.exists(),
                      "转身时酒吧状态已变")
                delta = (yaw - s["yaw"] + 180) % 360 - 180
                if abs(delta) < 1 and abs(s["pitch"]) < 1:
                    return
                if _dragging(user):
                    time.sleep(.15)
                    continue
                foreground = user.GetForegroundWindow()
                if foreground != hwnd:
                    # Windows can temporarily decline activation. Don't count
                    # a refused request as a turn or send a move to another app.
                    previous = foreground
                    if not user.SetForegroundWindow(window):
                        user.SwitchToThisWindow(window, True)
                    time.sleep(.18)
                    if user.GetForegroundWindow() != hwnd and not clicked:
                        clicked = self.activate_lobby(user, hwnd)
                    if user.GetForegroundWindow() != hwnd:
                        time.sleep(1.5)
                    continue
                dx = round(max(-840, min(840, delta / .1575)))
                dy = round(max(-200, min(200, s["pitch"] / .1575)))
                if user.GetForegroundWindow() == hwnd and not _dragging(user):
                    user.mouse_event(1, dx, dy, 0, 0)
                    attempts += 1
                time.sleep(.10)
            raise ValueError("未对准墙画，停止移动")
        finally:
            if previous and previous != hwnd and user.GetForegroundWindow() == hwnd:
                user.SetForegroundWindow(wintypes.HWND(previous))
                time.sleep(.25)

    def walk(self, points, *, heading=-90):
        check(not self.visible()["active"], "仍在菜单中")
        for tx, ty in points:
            stale, last = 0, None
            for _ in range(150):
                pos = self.explore.observe()
                check(pos["level"] == 5 and pos["round"] == self.n, "非当前挑战酒吧")
                x, y, z = pos["xyz"]
                check(92 < z < 100 and abs(pos["yaw"] - heading) < 5, "不是预期酒吧视角")
                c, d = math.cos(math.radians(pos["yaw"])), math.sin(math.radians(pos["yaw"]))
                f, r = (tx - x) * c + (ty - y) * d, (ty - y) * c - (tx - x) * d
                if max(abs(f), abs(r)) < 5:
                    break
                stale = stale + 1 if last and math.dist(last, (x, y)) < 1 else 0
                check(stale < 6 and not self.state()["phases"], "移动受阻")
                last = (x, y)
                key = ("up" if f > 0 else "down") if abs(f) > abs(r) else ("right" if r > 0 else "left")
                self.key(key, .035)
            else:
                raise ValueError("未抵达目标站位")
        time.sleep(.24)
        return self.explore.observe()

    def bar(self):
        s = self.walk([(0, 5), (0, -55)])
        check(s["prompt_visible"] and s["prompt_verb"] == "交谈", "未抵达吧台")
        self.key("talk", 1.7)
        check(dialogue(self.visible()), "未出现交谈")
        self.key("ok", 1)
        return self.visible()

    def menu(self, name):
        for _ in range(7):
            v = self.visible()
            check(v["active"] == "WB_ChoiseSimple_C", "未收到预期选择菜单")
            labels = next(w["texts"] for w in v["widgets"] if w["widget"] == v["active"])
            check(labels.count(name) == 1 and labels.count(focus(v)) == 1, "选项或焦点不匹配")
            delta = labels.index(name) - labels.index(focus(v))
            if delta == 0:
                self.key("ok", 1.35)
                return
            self.key("up" if delta < 0 else "down")
        raise ValueError("菜单未定位")

    def enter(self, skip=0):
        check(skip in (0, 5, 10) and self.n + skip <= 99, "挑战跨度无效")
        start = self.n
        coins = self.state()["coins"]
        price = 80 * skip
        check(coins >= price, "跳场余额不足")
        self.menu(f"挑战{skip}轮后的对局（{price}硬币）" if skip else "挑战下一轮")
        for _ in range(30):
            s = _read(self.runtime)
            check(s["level"] == 5 and s["round"] in (start, start + skip)
                  and not STOP.exists(), "挑战跳转与预期不符")
            if confirmed_offer(s, start + skip, 5):
                if skip:
                    check(s["coins"] == coins - price, "跳场费用变化")
                    self.n = start + skip
                    record("skip", number=start, entered=self.n, cost=price,
                           coins_before=coins, coins=s["coins"])
                return self.status()
            time.sleep(.25)
        raise ValueError("未进入首单")

    def soul(self, name, *, site=None):
        v = self.visible()
        labels = next((w["texts"] for w in v["widgets"] if w["widget"] == "WB_CommonDialogue_ForSearch_C"), [])
        check(focus(v) == "不喝" and labels, "未显示灵魂")
        before = self.state()["coins"]
        if not name:
            self.key("ok", 1.35)
            record("declined", number=self.n, soul=labels[0], site=site)
            return
        check(labels[0] == name and before >= 50, "灵魂不符")
        self.key("right")
        check(focus(self.visible()) == "喝下" and self.state()["coins"] == before, "灵魂确认未就绪")
        self.key("ok", 3.5)
        record("soul", number=self.n, site=site, soul=name, coins_before=before, coins=self.state()["coins"])
        check(before - self.state()["coins"] == 50, "价格变化")
        for _ in range(14):
            v = self.visible()
            if dialogue(v):
                self.key("ok", 2.8)
                break
            time.sleep(.25)
        for _ in range(10):
            v = self.visible()
            if v["active"] in ("WB_SoulTrickResult_C", "WB_SoulResult_C"):
                if focus(v) == "OK":
                    self.key("ok", 1.6)
                    return
                if v["active"] == "WB_SoulTrickResult_C":
                    self.key("down")
                    continue
            time.sleep(.35)
        raise ValueError("复核购买结果")

    def inspect(self, points, *, heading=-90):
        s = self.walk(points, heading=heading)
        if not s["prompt_visible"]:
            return []
        v = self.visible()
        check(any(w["widget"] == "WB_InteractInputButton_C" and w["texts"] == ["查看"]
                  for w in v["widgets"]), "不是查看提示")
        self.key("talk", 1.45)
        check(dialogue(self.visible()), "等待灵魂对话")
        self.key("ok", 1)
        v = self.visible()
        check(focus(v) == "不喝", "等待灵魂选项")
        return next(w["texts"] for w in v["widgets"] if w["widget"] == "WB_CommonDialogue_ForSearch_C")
