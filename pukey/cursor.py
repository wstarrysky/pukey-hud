"""Keep background Unreal keyboard navigation from leaving the pointer on a widget."""

import ctypes
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from ctypes import byref, wintypes

from .desktop import game_window

IDLE_MS = 2500
MOUSE_QUIET = 0.8
_guard = ContextVar("pilot_pointer", default=None)


class _PointerActivity:
    """Track motion separately from typing. Never retain a desktop cursor trail."""

    def __init__(self, pid, mode):
        self.pid = pid
        self.mode = mode
        self.changed = time.monotonic()
        self.observed = None
        self.checked = self.changed
        self.sent = None

    def update(self, sample, held, now):
        old = self.observed
        if (not sample or not old or held or old[0] != sample[0]
                or old[2:] != sample[2:] or now - self.checked > 0.1):
            self.changed = now
            self.sent = None
        self.observed = sample
        self.checked = now

    def ready(self, sample, now):
        if self.mode == "continuous":
            return True
        old = self.observed
        return (sample and old and old[0] == sample[0] and old[2:] == sample[2:]
                and now - self.checked < 0.1 and now - self.changed >= MOUSE_QUIET)


    def allow_restore(self, new, now):
        old = self.observed
        return (self.sent is not None and 0 <= now - self.sent < 0.18
                and now - self.checked < 0.03 and now - self.changed >= MOUSE_QUIET
                and new and old and new[:2] == old[:2]
                and max(abs(old[2] - new[2]), abs(old[3] - new[3])) >= 120)


def note_key(pid):
    activity = _guard.get()
    if activity is not None and activity.pid == pid:
        activity.sent = time.monotonic()


class _Input(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]


def _dragging(user):
    return any(user.GetAsyncKeyState(button) & 0x8000 for button in (1, 2, 4, 5, 6))


def _idle(user, clock, minimum=IDLE_MS):
    stamp = _Input(ctypes.sizeof(_Input), 0)
    if not user.GetLastInputInfo(byref(stamp)) or _dragging(user):
        return False
    age = (clock.GetTickCount() - stamp.tick) & 0xFFFFFFFF
    return minimum <= age < 0x80000000


def _input_status(user, clock, pid, *, continuous=False):
    """Gate on the actual foreground process, not system-wide typing."""
    hwnd = user.GetForegroundWindow()
    owner = wintypes.DWORD()
    if not hwnd or not user.GetWindowThreadProcessId(wintypes.HWND(hwnd), byref(owner)):
        return "unknown"
    if not owner.value or user.GetForegroundWindow() != hwnd:
        return "unknown"
    if _dragging(user) and not (continuous and owner.value != pid):
        return "mouse_down"
    if owner.value == pid:
        return "game_idle" if _idle(user, clock) else "game_busy"
    return "background_idle" if _idle(user, clock) else "background_active"


def wait_for_idle(pid, stop, *, telemetry=None):
    """In continuous mode, background input never blocks game navigation."""
    if not pid or not hasattr(ctypes, "windll"):
        return 0
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    clock = ctypes.windll.kernel32
    start = time.monotonic()
    waited = False
    activity = _guard.get()
    while True:
        if stop.exists():
            return None
        status = _input_status(user, clock, pid, continuous=bool(
            activity and activity.mode == "continuous" and activity.pid == pid
        ))
        if activity is not None and status.startswith("background"):
            if activity.mode == "idle" and status == "background_active":
                status = "desktop_active"
            elif not activity.ready(_sample(user, activity.hwnd), time.monotonic()):
                status = "mouse_active"
        if telemetry is not None:
            telemetry["input_status"] = status
            if status not in ("background_active", "background_idle", "game_idle"):
                telemetry.setdefault("yield_reason", status)
        if status in ("background_active", "background_idle", "game_idle"):
            break
        waited = True
        time.sleep(0.04)
    return round(1000 * (time.monotonic() - start), 3) if waited else 0


def _sample(user, hwnd):
    point = wintypes.POINT()
    stamp = _Input(ctypes.sizeof(_Input), 0)
    foreground = user.GetForegroundWindow()
    if not foreground or foreground == hwnd or not user.GetLastInputInfo(byref(stamp)):
        return None
    tick = stamp.tick
    if not user.GetCursorPos(byref(point)) or not user.GetLastInputInfo(byref(stamp)):
        return None
    if tick != stamp.tick or user.GetForegroundWindow() != foreground:
        return None
    return (foreground, tick, point.x, point.y)


def _restore(user, hwnd, pid, old, new, *, recent=False):
    # SetCursorPos doesn't advance the last-input tick. Physical mouse motion
    # does. Never restore across real input, focus changes or an uncertain read.
    if not old or not new or old[:2] != new[:2] or old == new:
        return False
    x, y = new[2:]
    # Multiple physical moves can share a Windows input tick. Never correct
    # ordinary short moves during active desktop use.
    if recent and max(abs(x - old[2]), abs(y - old[3])) < 240:
        return False
    bounds = wintypes.RECT()
    owner = wintypes.DWORD()
    if (
        not user.GetWindowThreadProcessId(wintypes.HWND(hwnd), byref(owner))
        or owner.value != pid
    ):
        return False
    if user.IsIconic(wintypes.HWND(hwnd)) or not user.GetWindowRect(
        wintypes.HWND(hwnd), byref(bounds)
    ):
        return False
    if not (bounds.left <= x < bounds.right and bounds.top <= y < bounds.bottom):
        return False
    if _dragging(user) or _sample(user, hwnd) != new:
        return False
    return bool(user.SetCursorPos(*old[2:]))


@contextmanager
def background_cursor(pid, enabled=True, *, mode="continuous"):
    if mode not in ("continuous", "mouse", "idle"):
        raise ValueError("cursor_mode 只支持 continuous、mouse 或 idle")
    stats = {"restored": 0}
    if not pid or not hasattr(ctypes, "windll"):
        yield stats
        return
    user, hwnd = game_window()
    user.GetForegroundWindow.restype = wintypes.HWND
    stop = threading.Event()
    activity = _PointerActivity(pid, mode)
    activity.hwnd = hwnd

    def watch():
        user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        while not stop.is_set():
            new = _sample(user, hwnd)
            old = activity.observed
            now = time.monotonic()
            held = _dragging(user)
            if (enabled and not held and activity.allow_restore(new, now)
                    and _restore(user, hwnd, pid, old, new)):
                activity.sent = None
                actual = _sample(user, hwnd)
                if actual == old:
                    stats["restored"] += 1
                new = actual
            activity.update(new, held, now)
            time.sleep(0.002)

    worker = threading.Thread(target=watch, name="background-cursor", daemon=True)
    worker.start()
    token = _guard.set(activity)
    try:
        yield stats
    finally:
        _guard.reset(token)
        stop.set()
        worker.join()
