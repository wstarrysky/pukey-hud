from pathlib import Path


def capture(output: Path, *, width=None) -> dict:
    import ctypes
    from ctypes import wintypes
    from threading import Event

    if not hasattr(ctypes, "WinDLL"):
        raise ValueError("游戏截图仅支持 Windows")
    import cv2
    from windows_capture import WindowsCapture

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowW.restype = wintypes.HWND
    user.IsIconic.argtypes = [wintypes.HWND]
    window = user.FindWindowW("UnrealWindow", "酒鬼女神的酒诡")
    if not window or user.IsIconic(window):
        raise ValueError("请先打开并还原简体中文版游戏窗口")
    if output.suffix.lower() != ".png":
        raise ValueError("截图需要 .png 路径")
    source = WindowsCapture(window_hwnd=window, cursor_capture=False)
    ready = Event()
    frame = None

    @source.event
    def on_frame_arrived(image, control):
        nonlocal frame
        frame = image.frame_buffer[:, :, :3].copy()
        control.stop()
        ready.set()

    @source.event
    def on_closed():
        ready.set()

    try:
        session = source.start_free_threaded()
    except Exception as exc:
        raise RuntimeError(f"无法捕获游戏窗口，检查窗口状态与桌面权限。{exc}") from exc
    if not ready.wait(5):
        session.stop()
        raise ValueError("游戏窗口截图超时")
    session.wait()
    if frame is None or frame.max() < 12:
        raise ValueError("未捕获有效画面，请切换到窗口或无边框模式再试")
    if width:
        frame = cv2.resize(
            frame,
            (width, round(width * frame.shape[0] / frame.shape[1])),
            interpolation=cv2.INTER_AREA,
        )
    ok, data = cv2.imencode(".png", frame)
    if not ok:
        raise ValueError("图片编码失败")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as file:
        file.write(data)
    return {"image": str(output.resolve()), "size": [frame.shape[1], frame.shape[0]]}
