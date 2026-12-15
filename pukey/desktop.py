import ctypes
import time
from ctypes import byref, wintypes
from pathlib import Path

from .capture import capture


def game_window(*, allow_minimized=False):
    if not hasattr(ctypes, "windll"):
        raise ValueError("实时对局仅支持 Windows")
    user = ctypes.windll.user32
    user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
    user.FindWindowW.restype = wintypes.HWND
    game = user.FindWindowW("UnrealWindow", "酒鬼女神的酒诡")
    if not game or (not allow_minimized and user.IsIconic(wintypes.HWND(game))):
        raise ValueError("找不到游戏，请还原简体中文版窗口")
    return user, game


def pointer(user, game, point, hover):
    hwnd = wintypes.HWND(game)
    rect = wintypes.RECT()
    if not user.GetClientRect(hwnd, byref(rect)):
        raise ValueError("无法确定游戏位置")
    x, y = point
    if (
        not (0 <= x < 960 and 0 <= y < 540)
        or abs(rect.right / max(1, rect.bottom) - 16 / 9) > 0.015
    ):
        raise ValueError("需要 16:9 游戏客户区和 960×540 范围内的坐标")
    pos = round(x * rect.right / 960) | (round(y * rect.bottom / 540) << 16)
    for code, flags in [(512, 0)] if hover else [(512, 0), (513, 1), (514, 0)]:
        if not user.PostMessageW(hwnd, code, flags, pos):
            raise OSError("无法向游戏窗口投递鼠标事件")
        time.sleep(0.1)


def observe(folder: Path, point=None, hover=False, delay=0.4):
    if not 0.2 <= delay <= 30:
        raise ValueError("等待时间应为 0.2 至 30 秒")
    user, game = game_window()
    folder.mkdir(parents=True, exist_ok=False)
    if point:
        pointer(user, game, point, hover)
    time.sleep(delay)
    return capture(folder / "after.png", width=960)


KEYS = {"left": 65, "right": 68, "up": 87, "down": 83, "ok": 13, "escape": 27, "talk": 69}


def send_key(key, *, expected_pid=None, fast_nav=False, hold=None):
    if hold is not None and key not in ("up", "down", "left", "right"):
        raise ValueError("仅移动键可按住")
    user, window = game_window()
    if expected_pid is not None:
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(wintypes.HWND(window), byref(pid))
        if not pid.value or pid.value != expected_pid:
            raise ValueError("游戏窗口进程已改变，取消输入")
    vk = KEYS[key]
    pos = 1 | (user.MapVirtualKeyW(vk, 0) << 16)
    from .cursor import note_key

    note_key(expected_pid)
    if not user.PostMessageW(wintypes.HWND(window), 256, vk, pos):
        raise OSError("游戏窗口未接收输入")
    try:
        if hold is None:
            time.sleep(0.018 if fast_nav and key in ("left", "right") else 0.06)
        else:
            hold()
    finally:
        if not user.PostMessageW(wintypes.HWND(window), 257, vk, pos | 0xC0000000):
            raise OSError("游戏窗口未接收松键")
