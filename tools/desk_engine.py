"""One UTF-8 request per desktop worker. Only play and challenge can issue input."""

import ctypes as c
import hashlib
import io
import json
import sqlite3
import sys
from contextlib import closing, contextmanager, nullcontext, redirect_stdout
from ctypes import wintypes as w
from pathlib import Path

from pukey import archive, cursor, desktop, feed, pilot, runtime, strategy_pack
from tools import streak

GAME_HASH = "aae6cb98ba6a8cc109ca9708174995a997b34c9e2d7ad2c29d2068f2975ae1b7"
MAX_REQUEST = strategy_pack.MAX_BYTES + 4096


@contextmanager
def _bind(module, **values):
    """Adapt the CLI's process-local defaults for one request, never across threads."""
    original = {k: getattr(module, k) for k in values}
    try:
        vars(module).update(values)
        yield
    finally:
        vars(module).update(original)


def _image(*, allow_minimized=False):
    # Derive the Steam library from the actual game window, never a request path.
    user, hwnd = desktop.game_window(allow_minimized=True) if allow_minimized else desktop.game_window()
    pid = w.DWORD()
    if not user.GetWindowThreadProcessId(w.HWND(hwnd), c.byref(pid)) or not pid.value:
        raise ValueError("无法确定游戏进程")
    api = c.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.restype = w.HANDLE
    handle = w.HANDLE(api.OpenProcess(0x1000, False, pid))
    if not handle:
        raise ValueError("无法核对游戏路径，请检查游戏与助手的运行权限")
    try:
        path = c.create_unicode_buffer(32768)
        if not api.QueryFullProcessImageNameW(handle, 0, path, c.byref(w.DWORD(len(path)))):
            raise ValueError("无法读取游戏路径")
        image = Path(path.value)
    finally:
        api.CloseHandle(handle)
    suffix = Path(*runtime.GAME.parts[-4:])
    if not image.match(str(suffix)) or image.stat().st_size != 151385088:
        raise ValueError("游戏目录或版本不匹配")
    with image.open("rb") as exe:
        if hashlib.file_digest(exe, "sha256").hexdigest() != GAME_HASH:
            raise ValueError("此游戏版本尚未验证，请更新助手")
    return image


def _probe():
    with closing(runtime.Runtime()) as game:
        s = pilot._read(game)
        n = s["round"]
        level = s["level"]
        stage = "挑战模式" if level == 5 else f"主线 {level}"
        offer = n > 0 and streak.confirmed_offer(s, n, level)
        # The recorded walk to the counter is only proven after the two-key
        # sequence. Never apply it to an unfamiliar map or a story choice.
        loop = streak.loop_ready(s)
        won = streak.loop_win(s)
        if offer:
            message = f"{stage} · 第 {n} 场首轮酒单已就绪"
            if not loop:
                message += "。本场结束后停留在结算页。"
        elif won:
            message = f"{stage} · 第 {n} 场胜利，可继续同关对战。推进剧情请先手动探索。"
        elif level in range(1, 6):
            message = f"{stage} · 请进入首轮酒单，再检测游戏。剧情选项需手动操作。"
        else:
            message = "当前关卡尚未识别，请进入第一回合的酒单后再检测。"
        return {
            "level": level, "from_win": won, "loop": bool(loop and (offer or won)),
            "pid": game.pid, "round": n, "phase": "+".join(s["phases"]),
            "ready": bool(offer or won), "next_round": n + int(won),
            "lives": s["lives"], "player_max": s["player_max"], "coins": s["coins"],
            "message": message,
        }


def _verify(data):
    text = strategy_pack._encode(data)
    if len(text.encode("utf8")) > strategy_pack.MAX_BYTES:
        raise ValueError("策略卡超过 128 KiB")
    card = strategy_pack._decode(text)
    return card, strategy_pack._checks(card["params"])


def _progress(root, n, turn, message, **fields):
    # A viewer holding an old file open must never interrupt a match.
    tmp = root / "progress.tmp"
    try:
        record = {"round": n, "turn": turn, "message": message, **fields}
        tmp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf8")
        tmp.replace(root / "progress.json")
    except OSError:
        pass


@contextmanager
def _session(root, n, budget, card, goal="standard"):
    """Keep the existing replay, timing and bounded recovery flows in-process."""
    output = root / "reports"
    output.mkdir(parents=True, exist_ok=True)
    (root / "examples").mkdir(exist_ok=True)
    with (output / f"card-{n}.json").open("x", encoding="utf8") as dest:
        dest.write(strategy_pack._encode(card))
    stop = root / "STOP"
    emit = feed.emit

    def publish(frame):
        result = emit(frame)
        title = (frame.get("decision") or {}).get("title")
        if title:
            _progress(root, n, frame["state"]["turn"], title)
        return result

    def segment(number, request):
        request["goal"] = goal
        # Mutate the first request only so streak.recovery sees the original
        # budget ceiling. Continuations carry their own remaining balance.
        if "expected_round" in request:
            request["budget"] = budget
        if stop.exists():
            raise ValueError("STOP")
        with (output / (request["id"] + ".json")).open("x", encoding="utf8") as dest:
            json.dump(request, dest, ensure_ascii=False)
        streak.log("start", round=number, run=request["id"])
        status = pilot.run(request)["decision"]
        streak.log("stop", round=number, run=request["id"], stop=status["stop"],
                   outcome=status["outcome"], remaining=status["remaining_budget"],
                   engine=status["engine_id"])
        return status

    with (
        _bind(pilot, ROOT=root, STOP=stop),
        _bind(archive, ROOT=root / ".local/battles"),
        _bind(feed, PATH=root / ".local/panel.sqlite", emit=publish),
        _bind(strategy_pack, active_policy=lambda: (card["id"], card["params"].copy())),
        _bind(streak, ROOT=root, STOP=stop, BATTLES=root / ".artifacts/battle",
              OUTPUT=output, segment_run=segment),
        redirect_stdout(io.StringIO()),
    ):
        _progress(root, n, 0, "准备进入对局")
        yield


class _Demo:
    """A synthetic one-turn table without any game process, real keys or cursor."""

    pid = 0

    def __init__(self):
        self.state = {
            "mode": "fair", "level": 3, "round": 1, "turn": 1, "lives": 3,
            "player": 5, "player_max": 49, "opponent": 77, "opponent_max": 78,
            "player_bust": False, "opponent_bust": False, "coins": 500, "gauge": 0,
            "rules": [], "suggestion": None, "partner": None, "discard": None,
            "marked": [], "cursor": None, "hand": [], "targeting": None, "coin": False,
            "phases": ["PlayDrinkToBoard"], "focus": "NavButtonRight",
            "deck": [1, 1, 1], "reroll_cost": 30, "cups": [],
        }

    def close(self):
        pass

    def snapshot(self):
        return self.state

    def send(self, key, **kwargs):
        if self.state["phases"] == ["PlayDrinkToBoard"] and key == "ok":
            cups = [{"known": False, "alcohol": None, "focus": i == 1} for i in range(3)]
            self.state = dict(self.state, phases=["SelectGlassPlayer"], focus=None,
                              deck=[], reroll_cost=None, cups=cups)
        elif self.state["phases"] == ["SelectGlassPlayer"] and key in ("left", "right"):
            target = 0 if key == "left" else 2
            cups = [dict(cup, focus=i == target) for i, cup in enumerate(self.state["cups"])]
            self.state = dict(self.state, cups=cups)
        elif self.state["phases"] == ["SelectGlassPlayer"] and key == "ok":
            self.state = dict(self.state, phases=["BustBartender"], player=6,
                              opponent=78, opponent_bust=True)
        else:
            raise ValueError("离线演示遇到意外操作")


def _demo(root, card):
    # A separate directory prevents synthetic data from entering live aggregates.
    root = root / "demo"
    root.mkdir(parents=True, exist_ok=False)
    game = _Demo()
    with (
        _session(root, 1, 0, card),
        _bind(runtime, Runtime=lambda: game),
        _bind(desktop, send_key=game.send),
        _bind(cursor, wait_for_idle=lambda *a, **k: 0,
              background_cursor=lambda *a, **k: nullcontext({"restored": 0})),
    ):
        status = streak.segment_run(1, {
            "id": "real1a", "action": "drive", "follow_strategy": True, "limit": 8,
            "verify_target_focus": True, "screenshots": False, "expected_pid": 0,
            "expected_round": 1,
        })
        if status["outcome"] != "win":
            raise ValueError("离线演示未完成")
        return {**streak.save(1), "demo": True}


def dispatch(command, root, data):
    if not isinstance(data, dict):
        raise TypeError("请求必须是 JSON 对象")
    if command == "updates" and set(data) == {"version"}:
        from tools.updates import check_release
        return {"message": check_release(data["version"])}
    if command == "challenge":
        from tools.desk_challenge import run

        return run(root, data)
    if command == "resume_probe" and not data:
        from tools.desk_challenge import resume_probe

        return resume_probe(root)
    if command == "verify":
        card, checks = _verify(data)
        return {"id": card["id"], "checks": checks}
    if command == "probe" and not data:
        with _bind(runtime, GAME=_image()):
            return _probe()
    if command == "demo" and set(data) == {"card"}:
        return _demo(root, _verify(data["card"])[0])
    if command != "play" or set(data) - {"goal"} != {"pid", "level", "round", "budget", "card", "from_win"}:
        raise ValueError("未知命令或请求字段不匹配")
    pid, n, budget = data["pid"], data["round"], data["budget"]
    level = data["level"]
    goal = data.get("goal", "standard")
    if goal not in ("standard", "advance", "kiss") or (goal == "kiss" and level != 3):
        raise ValueError("目标与当前关卡不匹配")
    if (type(level) is not int or level not in range(1, 6) or type(data["from_win"]) is not bool
            or type(pid) is not int or pid <= 0 or type(n) is not int or n <= 0
            or type(budget) is not int or not 0 <= budget <= 500):
        raise ValueError("进程、场次无效或单场预算超出 0 至 500")
    stop = root / "STOP"
    try:
        if stop.exists():
            return {"level": level, "round": n, "outcome": "stopped"}
        card, _ = _verify(data["card"])
        with _bind(runtime, GAME=_image()):
            state = _probe()
            if (not state["ready"] or state["pid"] != pid or state["next_round"] != n
                    or state["level"] != level or state["from_win"] != data["from_win"]):
                raise ValueError("进程、关卡或起始画面有变化，请重新检测")
            with _session(root, n, budget, card, goal):
                return streak.play(n, pid, level, from_win=state["from_win"])
    except ValueError as error:
        if stop.exists():
            return {"level": level, "round": n, "outcome": "stopped"}
        raise ValueError(f"本场已中止，请检查游戏与对局记录。{error}") from error


def main():
    try:
        if len(sys.argv) != 3:
            raise ValueError("需要命令和批次数据目录")
        line = sys.stdin.buffer.readline(MAX_REQUEST + 1)
        if len(line) > MAX_REQUEST:
            raise ValueError("请求过大")
        data = json.loads(line.decode("utf-8-sig"), object_pairs_hook=strategy_pack._unique)
        if sys.argv[1] == "watch" and isinstance(data, dict) and set(data) == {"card"}:
            from tools.desk_watch import serve

            serve(Path(sys.argv[2]).resolve(), _verify(data["card"])[0])
            return
        if sys.argv[1] == "panel" and data == {}:
            from tools.desk_panel import serve

            serve(Path(sys.argv[2]).resolve())
            return
        result = dispatch(sys.argv[1], Path(sys.argv[2]).resolve(), data)
        response = {"ok": True, **result}
    except (ValueError, TypeError, OSError, RuntimeError, LookupError, sqlite3.Error, ArithmeticError) as error:
        response = {"ok": False, "error": f"助手无法完成请求。{str(error)[:400]}"}
    sys.stdout.buffer.write((json.dumps(response, ensure_ascii=False) + "\n").encode("utf8"))


if __name__ == "__main__":
    main()
